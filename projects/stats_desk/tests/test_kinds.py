"""PLFS's kinds of work: shares of workers whose groups add to 100 (role "share"). Stored with no
total and no default, so a request names a group or goes across them; the build checks the parts
add to 100, leaving out groups inside another; rows MoSPI publishes with the label that tells them
apart left blank are dropped and said. Built from an All India slice of the probed rows
(fixtures/plfs_kinds_all_india.json: two genders, two sectors). No tokens."""

import json
from pathlib import Path

import pytest

from stats_desk.analysis import analyses as A
from stats_desk.analysis.data import Release
from stats_desk.datasets import DATASETS
from stats_desk.release.build import build_profiles
from stats_desk.release.sources import plfs
from stats_desk.release.store import StoreError, Table, add_profiles, check_totals, write

RAW = json.loads((Path(__file__).parent / "fixtures" / "plfs_kinds_all_india.json").read_text(encoding="utf-8"))
PLFS = DATASETS["plfs"]


def given(kind):
    return {name: (f"{plfs.NAMES[name.split('_')[0]]}, {kind}", rows) for name, rows in RAW.items()
            if name.endswith(kind)}


@pytest.fixture(scope="module")
def kinds(tmp_path_factory):
    path = tmp_path_factory.mktemp("kinds") / "plfs.duckdb"
    tables = plfs.tables(annual=given("annual"), monthly={}, unstated_age=None, july_june=given("julyjune"))
    write(path, PLFS, tables)                   # the totals and the shares checked, as every build
    release = Release(path)
    profiles = build_profiles(release, plfs.profile_notes(tables, None))
    release.close()
    add_profiles(path, profiles)
    release = Release(path)
    yield release
    release.close()


def test_a_share_has_no_total_and_its_groups_add_to_100(kinds):
    card = kinds.cards["bysection_annual"]
    assert "section: A_Agriculture" in card and "[no total: shares of workers adding to 100" in card
    assert "the section shares add to 100 in 4/4 groups" in card
    assert "the status shares add to 100" in kinds.cards["bystatus_annual"]       # 3, 4 and 5; not 1 and 2
    t = kinds.tables["bysection_annual"]
    assert t.shares == ["section"] and "All" not in t.values["section"]


def test_a_share_asked_without_its_group_is_refused_naming_them(kinds):
    with pytest.raises(A.Refusal, match=r"bystatus_annual: say which status \(1\.self-employed"):
        A.value(kinds, "bystatus_annual")
    assert A.value(kinds, "bystatus_annual", where={"status": "regular employees"}).endswith("value: 23.6%")
    assert "| status = 5.casual labour" in A.value(kinds, "bystatus_annual", where={"status": "casual workers"})


def test_a_share_is_compared_across_its_groups_a_subtotal_never_ranked_against_its_parts(kinds):
    out = A.compare(kinds, "bystatus_annual", by="status")
    assert "3.all self employed" in out and "4.regular wage/salary 23.6" in out
    assert "1.self-employed: own account worker, employer 40.5" in out
    assert "total" not in out.split("\n")[1]          # no total line: a share has none


def test_status_by_industry_is_published_for_all_india_on_usual_status_only(kinds):
    t = kinds.tables["bystatus_annual"]
    assert "45-99 (tertiary)" in t.values["industry"] and "35-39 (electricity and water supply)" in t.values["industry"]
    assert "49-53 (transport)" in t.values["industry"]           # MoSPI's "49-53( transport)"
    out = A.value(kinds, "bystatus_annual", where={"status": "casual", "industry": "41-43 (construction)"})
    assert out.endswith("value: 80.1%")
    with pytest.raises(A.Refusal):
        A.value(kinds, "bystatus_annual", where={"status": "casual", "industry": "41-43 (construction)", "measure": "CWS"})


def test_rows_published_without_the_label_that_tells_them_apart_are_dropped_and_said(kinds):
    card = kinds.cards["bystatus_julyjune"]
    assert "figures dropped: MoSPI publishes them several to one set of labels (12 values each)" in card
    t = kinds.tables["bystatus_julyjune"]
    assert t.values["measure"] == ["CWS"] and "industry" not in t.fields


def test_shares_that_dont_add_to_100_stop_the_build():
    rows = [{"year": 2025, "measure": "CWS", "state": "All India", "gender": "person", "sector": "rural + urban",
             "broad_industry": b, "value": v} for b, v in (("primary", 41.5), ("secondary", 25.3), ("tertiary", 30.0))]
    columns = ["year", "measure", "state", "gender", "sector", "broad_industry"]
    with pytest.raises(StoreError, match="the broad_industry shares don't add to 100 in 1 of 1 groups"):
        check_totals(PLFS, Table("byindustry_annual", "t", columns, rows))
    rows[2]["value"] = 33.2
    assert check_totals(PLFS, Table("byindustry_annual", "t", columns, rows)) == "the broad_industry shares add to 100 in 1/1 groups"


def test_a_row_giving_a_breakdown_its_table_doesnt_hold_stops_the_build():
    row = {**RAW["bysection_annual"][0], "nco_division": "NCO Division 2: PROFESSIONALS"}
    with pytest.raises(StoreError, match="a row giving nco_division"):
        plfs.clean_shares([row], "bysection", plfs.columns_of("bysection", "annual"))


def test_mospis_spellings_are_tidied():
    assert [plfs._text(v) for v in ("total ", "35-39 (electricity and  water supply)", "49-53( transport)",
                                    "7.employer�s households", "E_Water supply; sewerage")] == [
        "total", "35-39 (electricity and water supply)", "49-53 (transport)", "7.employer's households",
        "E_Water supply, sewerage"]


def test_every_group_of_a_share_reads_back_from_the_tables_list(kinds):
    from stats_desk.agents.lead import catalogue
    _, values = catalogue(A.tables(kinds))
    assert values["section"] == kinds.tables["bysection_julyjune"].values["section"]


def test_a_shares_profile_gives_the_whole_split_and_names_each_group(kinds):
    profile = kinds.profiles["BYSTATUS_annual_2025"]
    assert "headline (All India, everyone), status adding to 100: 1.self-employed" in profile
    assert "on the other measure, current weekly status (CWS):" in profile
    assert "status = 5.casual labour: industry = 41-43 (construction): 80.1%" in profile
    assert "correlations" not in profile


def test_a_share_in_both_kinds_of_year_is_two_series(kinds):
    out = A.in_series(kinds, A.series, {"table": "byindustry_annual", "where": {"broad_industry": "services"}})
    assert "2 series of this figure" in out
