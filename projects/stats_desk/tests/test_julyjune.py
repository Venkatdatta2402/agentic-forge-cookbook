"""Years from July to June (PLFS's agricultural years, "2023-24"): written, read, stored, analysed
and routed to as their own series, never lined up with a calendar year. Built from a slice of
the real rows (UR, 2020-21 to 2023-24, every state, gender and sector, ages 15+). No tokens."""

import json
from pathlib import Path

import pytest
from conftest import REAL

from stats_desk.analysis import analyses as A
from stats_desk.analysis import periods as P
from stats_desk.analysis.data import Refusal, Release
from stats_desk.datasets import DATASETS
from stats_desk.release import build
from stats_desk.release.sources import plfs
from stats_desk.release.store import StoreError, add_profiles, write
from stats_desk.release.update import Raw

J = P.JULY_JUNE
SLICE = json.loads((Path(__file__).parent / "fixtures" / "plfs_ur_julyjune_trimmed.json").read_text(encoding="utf-8"))


def body(text):
    return text.split("\n", 1)[1]


def test_a_july_june_year_is_written_as_people_write_it():
    assert J.label(2023) == "2023-24" and J.label(1999) == "1999-00"
    assert J.next("2022-23") == "2023-24" and J.year_ago("2023-24") is None
    assert {J.normal(x) for x in ("2023-24", "2023-2024", "2023/24", " 2023 – 24 ")} == {"2023-24"}
    assert J.normal("2023") == "2023" and J.normal("2023-25") == "2023-25"      # not one: refused as stored
    assert J.months == "July to June" and P.ANNUAL.months == "January to December"
    # told apart from the others by its shape: its second year follows its first
    assert [P.of(p) for p in ("2023-24", "2025-10", "2025", "2025-Q3")] == [J, P.MONTHLY, P.ANNUAL, P.QUARTERLY]
    assert P.missing(["2019-20", "2021-22"], J) == ["2020-21"]
    assert P.of_columns(["july_june", "state"]) is J and P.of_columns(["year", "state"]) is P.ANNUAL


def test_a_kind_of_year_is_read_whatever_hyphen_writes_it():
    """gpt-oss writes "July‑June 2023‑24" with non-breaking hyphens (U+2011)."""
    assert P.JULY_JUNE.named_in("the latest July‑June year") and P.JULY_JUNE.named_in("for 2023‑24")
    assert P.words_kind("FY 2023‑24") is P.FINANCIAL and P.read("July‑June 2023‑24") == (P.JULY_JUNE, "2023-24")
    assert P.JULY_JUNE.normal("2023‑24") == "2023-24"


def test_a_tasks_words_point_to_july_june_years_before_months_or_years():
    assert P.of_words("Unemployment by state in 2022-23") is J
    assert P.of_words("over the agricultural years") is J
    assert P.of_words("from July to June") is J
    assert P.of_words("in July 2025") is P.MONTHLY and P.of_words("since 2025-10") is P.MONTHLY
    assert P.of_words("in 2025") is P.ANNUAL
    from stats_desk.agents.lead import tables_of_task
    held = ["ur_annual", "ur_julyjune", "ur_monthly"]
    # years, written either way, are every kind of year: "2019" lies in two July-June years
    for task in ("Unemployment by state in 2019", "Unemployment by state in 2022-23", "Annual unemployment by state"):
        assert tables_of_task(held, task) == ["ur_annual", "ur_julyjune"]
    # words naming the kind: that kind alone
    assert tables_of_task(held, "Unemployment over the agricultural years") == ["ur_julyjune"]
    assert tables_of_task(held, "Unemployment in October 2025") == ["ur_monthly"]
    # no July-June table: the words don't leave the task without one
    assert tables_of_task(["ur_annual"], "Unemployment in 2022-23") == ["ur_annual"]


@pytest.fixture(scope="module")
def jj(tmp_path_factory):
    """A release with PLFS's calendar years (the test slice) and its July-June years, totals
    checked: every state is in both slices."""
    path = tmp_path_factory.mktemp("julyjune") / "plfs.duckdb"
    tables = plfs.tables(annual={"ur_annual": ("unemployment rate (UR), annual", REAL["2025"] + REAL["2024"])},
                         monthly={}, unstated_age="15 years and above",
                         july_june={"ur_julyjune": ("unemployment rate (UR), July-June years",
                                                    [r for y in sorted(SLICE) for r in SLICE[y]])})
    write(path, DATASETS["plfs"], tables)
    release = Release(path)
    profiles = build.build_profiles(release)
    release.close()
    add_profiles(path, profiles)
    release = Release(path)
    yield release
    release.close()


def test_a_july_june_table_is_its_own_series(jj):
    t = jj.tables["ur_julyjune"]
    assert t.freq is J and t.periods == ["2020-21", "2021-22", "2022-23", "2023-24"]
    assert "july_june" not in t.fields
    card = jj.cards["ur_julyjune"]
    assert "  july_june: 2020-21, 2021-22, 2022-23, 2023-24   [no total: one July-June year per row]" in card
    assert "source: MoSPI PLFS, July-June (agricultural) years" in card
    assert jj.released.startswith("PLFS annual 2025 (and 2024); July-June 2020-21 to 2023-24 · data ")


def test_a_period_is_asked_as_people_write_it(jj):
    asked = {body(A.value(jj, "ur_julyjune", where={"period": p})) for p in ("2022-23", "2022-2023", "2022/23")}
    assert asked == {body(A.value(jj, "ur_julyjune", where={"year": "2022-23"}))}
    assert asked.pop().startswith("unemployment rate (UR), July-June years, 2022-23 | ")
    with pytest.raises(Refusal, match="ur_julyjune has no period 2023: that is a calendar year, and this table's "
                                      "years run July to June. Stored: 2020-21 to 2023-24"):
        A.value(jj, "ur_julyjune", where={"period": "2023"})
    # and the other way: a July-June year asked of a calendar table is never read as its first year
    with pytest.raises(Refusal, match="ur_annual has no period 2023-24: that is a split year \\(July to June, "
                                      "April to March or August to July\\), and this table's years run January to December"):
        A.value(jj, "ur_annual", where={"period": "2023-24"})


def test_change_and_trend_go_july_june_year_by_july_june_year(jj):
    assert "previous July-June year (2022-23 -> 2023-24)" in A.change(jj, "ur_julyjune", by="gender")
    trend = A.trend(jj, "ur_julyjune")
    assert "points a July-June year, " in trend and "the July-June years usually sit" in trend


def test_a_july_june_year_is_never_lined_up_with_a_calendar_year(jj):
    for by, which in ((["year", "state"], "year"), ("period", "period")):
        with pytest.raises(Refusal, match=f"ur_annual: years run January to December; ur_julyjune: years run "
                                          f"July to June; no {which} is in both"):
            A.join(jj, ["ur_annual", "ur_julyjune"], by)
    with pytest.raises(Refusal, match="ur_annual is annual, ur_julyjune July-June"):
        A.relate(jj, "ur_annual", "ur_julyjune", across="period")
    # side by side on another field, each its own period, said so
    assert "note: the tables are for different periods (A 2025, B 2023-24)" in A.join(jj, ["ur_annual", "ur_julyjune"], "sector")
    # July-June years with July-June years: lined up year by year
    lined = A.join(jj, ["ur_julyjune", "ur_julyjune"], "year", each_where=[{}, {"measure": "CWS"}])
    assert "\n2020-21: A 4.2%, B 7.5%\n" in lined and "\n2023-24: A 3.2%, B 4.9%\n" in lined


def with_calendar_years(tmp_path, change):
    """A release with the July-June slice and four calendar years: the real 2024 and 2025, and
    2022-2023 made up from 2024, `change` points a year further back (a stand-in)."""
    made = [{**r, "year": f"PLFS {y}", "value": str(round(float(r["value"]) + change * (2024 - y), 1))}
            for y in (2022, 2023) for r in REAL["2024"] if r.get("value") not in (None, "")]
    path = tmp_path / "plfs.duckdb"
    write(path, DATASETS["plfs"], plfs.tables(
        annual={"ur_annual": ("unemployment rate (UR), annual", REAL["2025"] + REAL["2024"] + made)}, monthly={},
        unstated_age="15 years and above",
        july_june={"ur_julyjune": ("unemployment rate (UR), July-June years", [r for y in sorted(SLICE) for r in SLICE[y]])}))
    return Release(path)


def call(release, analysis, **kwargs):
    """An analysis as the server runs every call: by the rule for a figure in two kinds of year."""
    return A.in_series(release, analysis, kwargs)


HEAD = ("2 series of this figure, each apart, never one across them (they overlap in time): "
        "ur_annual, years January to December; ur_julyjune, years July to June")


def test_rule_c_a_trend_over_all_of_time_gives_each_series_its_line(jj, tmp_path):
    """Never one line across both (they overlap in time): each series' own, and whether they agree."""
    out = call(jj, A.trend, table="ur_annual")
    assert HEAD in out and "unemployment rate (UR), July-June years, 2020-21 to 2023-24 | " in out
    # two calendar years make no line: said, and nothing compared
    assert "ur_annual: a trend needs at least 4 published periods; 2024 to 2025 has 2" in out
    assert out.endswith("not compared: only ur_julyjune has a line\n" + A.NO_MARGINS)
    # asked from a start or end, the periods are one table's: that table alone
    assert "series of this figure" not in call(jj, A.trend, table="ur_julyjune", start="2020-21", end="2023-24")
    for change, said in ((0.3, "ur_annual and ur_julyjune agree: both falling"),
                         (-0.6, "ur_annual and ur_julyjune differ: ur_annual rising, ur_julyjune falling")):
        release = with_calendar_years(tmp_path, change)
        try:
            out = call(release, A.trend, table="ur_annual")
            assert "unemployment rate (UR), annual, 2022 to 2025 | " in out and said in out
            by = call(release, A.trend, table="ur_julyjune", by="gender")
            assert "ur_julyjune and ur_annual " + ("agree for: " if change > 0 else "differ for: ") in by
        finally:
            release.close()
            (tmp_path / "plfs.duckdb").unlink()


def test_rule_c_a_series_over_all_of_time_gives_each_series(jj):
    out = call(jj, A.series, table="ur_julyjune", where={"gender": "female"})
    assert out.split("\n")[1] == HEAD.replace("ur_annual, years January to December; ur_julyjune, years July to June",
                                              "ur_julyjune, years July to June; ur_annual, years January to December")
    assert "\nvalues: 2020-21 " in out and "\nvalues: 2024 " in out and "agree" not in out


def test_rule_a_a_period_goes_to_the_series_it_is_written_in(jj):
    # "2022-23" asked of the calendar table: answered from the July-June one, said under the id
    out = call(jj, A.change, table="ur_annual", where={"period": "2022-23"})
    lines = out.split("\n")
    assert lines[1] == "note: 2022-23 is a July-June year, so these figures are from ur_julyjune, not ur_annual as asked"
    assert out.endswith("\nprevious July-June year: 2021-22 4.1 -> 2022-23 3.2, -0.9 points")
    # and a calendar year asked of the July-June table, to the calendar one
    assert "these figures are from ur_annual, not ur_julyjune" in call(jj, A.value, table="ur_julyjune", where={"year": "2025"})
    # a stretch in the kind published, from a year that series lacks: refused, the overlapping
    # years of the other named (one moment is rule D's)
    with pytest.raises(Refusal, match=r"ur_annual has no period 2022\. Stored: 2024, 2025; ur_julyjune \(the same "
                                      r"figure, years July to June\) has 2021-22, 2022-23, which overlap it: name one"):
        call(jj, A.average, table="ur_annual", start="2022", end="2025")
    # one moment, no period named (rule B): the table asked, at its latest
    assert "these figures are from" not in call(jj, A.value, table="ur_annual") and ", 2025 | " in call(jj, A.value, table="ur_annual")
    # relate: x moved to the July-June table, y stays on the table it was
    related = call(jj, A.relate, x_table="ur_annual", x_where={"period": "2023-24"})
    assert "x: unemployment rate (UR), July-June years, 2023-24" in related and "y: unemployment rate (UR), annual, 2025" in related


def test_rule_d_one_moment_in_a_year_not_published_gives_those_sharing_most_months(jj):
    """Each its own figure, never averaged: PLFS's July-June 2023-24 lies outside its calendar
    2023 and 2024 (women's participation 41.7%; 41.3% and 40.3%)."""
    # a July-June year past the last published: the calendar years sharing 6 months each
    out = call(jj, A.value, table="ur_annual", where={"period": "2024-25", "gender": "female"})
    lines = out.split("\n")
    assert lines[1] == ("note: 2024-25 (July to June) isn't published for ur_annual's figure; its years: ur_annual's run "
                        "January to December (2024, 2025); ur_julyjune's run July to June (2020-21 to 2023-24)")
    assert lines[2] == ("note: below, the years sharing the most months with it: ur_annual 2024 (shares 6 months, July to "
                        "December 2024) and 2025 (shares 6 months, January to June 2025). Neither is the figure for "
                        "2024-25 (July to June), nor is an average of them: that figure can lie outside them all")
    assert ", annual, 2024 | " in lines[3] and ", annual, 2025 | " in lines[5]
    assert lines[4].startswith("value: ") and lines[6].startswith("value: ") and len(lines) == 7
    # a calendar year before the first published, by compare: the July-June years it overlaps
    out = call(jj, A.compare, table="ur_julyjune", by="gender", where={"year": "2021"})
    assert "ur_julyjune 2020-21 (shares 6 months, January to June 2021) and 2021-22 (shares 6 months, July to December 2021)" in out
    assert "July-June years, 2020-21 | " in out and "July-June years, 2021-22 | " in out
    # one of the two published: that one, the other said
    assert ("ur_annual 2025 (shares 6 months, July to December 2025) (2026 shares 6 but isn't published). It isn't the "
            "figure for 2025-26 (July to June)") in call(jj, A.value, table="ur_annual", where={"period": "2025-26"})
    # neither: refused as before
    with pytest.raises(Refusal, match="ur_julyjune has no period 2026-27"):
        call(jj, A.value, table="ur_annual", where={"period": "2026-27"})
    # published as asked: as before
    assert "isn't published" not in call(jj, A.value, table="ur_annual", where={"period": "2024"})


def test_rule_d_a_financial_year_named_gets_the_year_of_each_series_sharing_most(jj):
    """"FY 2023-24" is never read as the July-June 2023-24 written alike: each series' year
    sharing the most months with April 2023 to March 2024."""
    out = call(jj, A.value, table="ur_annual", where={"period": "FY 2024-25"})
    assert ("ur_annual 2024 (shares 9 months, April to December 2024) (2025 shares 3); ur_julyjune's nearest published, "
            "2023-24, shares only 3 (not given). It isn't the figure for 2024-25 (April to March)") in out
    assert "July-June years" not in out
    out = call(jj, A.value, table="ur_julyjune", where={"period": "FY 2023-24"})
    assert ("ur_julyjune 2023-24 (shares 9 months, July 2023 to March 2024) (2022-23 shares 3); ur_annual's nearest "
            "published, 2024, shares only 3 (not given)") in out


def test_rule_d_covers_every_analysis_of_one_moment(jj):
    for analysis, kwargs in ((A.gap, {"field": "gender", "a": "female", "b": "male"}), (A.change, {}),
                             (A.drill, {}), (A.compare, {"by": "sector"})):
        out = call(jj, analysis, table="ur_annual", where={"period": "2024-25"}, **kwargs)
        assert "note: below, the years sharing the most months with it: ur_annual 2024" in out, analysis.__name__
        # (the slice's calendar years start at 2024: no change into it, said in its line)
        assert ", annual, 2025 | " in out and (", annual, 2024 | " in out or "ur_annual 2024: no period stored before 2024" in out)
    # relate: each side apart, x and y said
    out = call(jj, A.relate, x_table="ur_annual", x_where={"period": "2024-25"}, y_where={"period": "2025", "gender": "female"})
    assert out.split("\n")[1].startswith("note: x: 2024-25 (July to June) isn't published")
    assert out.count("\nx: unemployment rate (UR), annual, ") == 2


def test_rule_e_years_of_two_kinds_side_by_side_never_one_line(jj):
    # a list: each from its own series, no difference across them
    out = call(jj, A.value, table="ur_annual", where={"period": ["2025", "2022-23"]})
    assert "note: the years asked are of 2 kinds: each series' figures below, side by side; no difference is taken" in out
    assert "annual, 2025 | " in out and "July-June years, 2022-23 | " in out and "minus" not in out
    # a trend from one kind to the other: each series over its own years inside the stretch
    out = call(jj, A.trend, table="ur_annual", start="2020-21", end="2025")
    assert ("note: below, each series over its own years wholly inside July 2020 to December 2025, side by side, never "
            "one line across them") in out
    assert "from 2020-21 to 2023-24 (4 periods)" in out and "ur_annual: a trend needs at least 4 published periods" in out


def test_descriptions_say_what_the_release_holds(jj, release):
    from stats_desk.analysis.server import description
    assert "Monthly tables only: the annual ones hold 2 years, so use change." in description(release, A.trend)
    assert "blip. Several groups" in description(release, A.series)
    both = "A figure held in both annual and July-June years gets each series apart, never one across both"
    assert f"Monthly tables, and the July-June ones (2020-21 to 2023-24). {both}" in description(jj, A.trend)
    assert f"blip. {both}" in description(jj, A.series)


def test_profiles_correlate_a_kind_of_year_with_its_own(jj, monkeypatch):
    assert jj.profiles["UR_julyjune_2023-24"].startswith(
        "PROFILE unemployment rate (UR), July-June years, 2023-24, usual status (PS+SS)\n")
    assert "previous July-June year (2022-23): 3.2%" in jj.profiles["UR_julyjune_2023-24"]
    asked = []
    real = build._correlations
    monkeypatch.setattr(build, "_correlations", lambda tables: asked.append([t.name for t in tables]) or real(tables))
    build.build_profiles(jj)
    assert sorted(asked) == [["ur_annual"], ["ur_julyjune"]]


def test_the_source_keeps_a_july_june_year_as_written_and_stops_on_another_spelling():
    rows = SLICE["2023-24"][:40]
    cleaned, _ = plfs.clean_annual(rows, None, plfs.JULY_JUNE_COLUMNS)
    assert {r["july_june"] for r in cleaned} == {"2023-24"}
    with pytest.raises(StoreError, match="a July-June year written '2023-2024'"):
        plfs.clean_annual([{**r, "year": "2023-2024"} for r in rows], None, plfs.JULY_JUNE_COLUMNS)


class Listed:
    """MoSPI's metadata as the source asks it: the years it lists, newest first."""
    ANNUAL = ["PLFS 2025", "PLFS 2024", "PLFS 2023", "PLFS 2022", "2023-24", "2022-23", "2021-22"]
    MONTHLY = ["2026", "2025"]

    async def years(self, dataset, indicator_code, frequency_code):
        return self.ANNUAL if frequency_code == plfs.ANNUAL else self.MONTHLY

    async def count(self, dataset, filters):
        return 0


def raw_of(*years) -> Raw:
    """data/raw/plfs holding these (frequency, year) downloads for every indicator."""
    raw = Raw(Path("unused"))
    for freq, year in years:
        for code in plfs.SHORT:
            j = plfs.job(code, freq, year)
            raw.filters[j.name], raw.rows[j.name] = dict(j.filters), []
    return raw


async def test_july_june_years_are_downloaded_with_their_year_type_and_checked_once_kept():
    first = await plfs.jobs(Listed())
    jj = [j for j in first if j.filters.get("year_type_code") == plfs.JULY_JUNE_TYPE]
    assert sorted({j.filters["year"] for j in jj}) == ["2021-22", "2022-23", "2023-24"]
    assert {j.filters["year"] for j in first if "year_type_code" not in j.filters} == {
        "PLFS 2025", "PLFS 2024", "PLFS 2023", "PLFS 2022", "2026", "2025"}
    assert "UR_f1_2023-24" in {j.name for j in jj} and next(j for j in jj if j.name == "UR_f1_2023-24").label == "UR 2023-24 (July-June)"
    held = [(plfs.ANNUAL, "PLFS 2025"), (plfs.ANNUAL, "PLFS 2024"), (plfs.MONTHLY, "2026")]
    # none kept yet: the daily check doesn't start on them by itself
    assert await plfs.check(Listed(), raw_of(*held)) == []
    # kept: a newer one is new
    stored = plfs.Stored(raw_of(*held, (plfs.ANNUAL, "2022-23")))
    assert stored.years == {"annual": ["PLFS 2025", "PLFS 2024"], "monthly": ["2026"], "julyjune": ["2022-23"]}
    new = await plfs.check(Listed(), raw_of(*held, (plfs.ANNUAL, "2022-23")))
    assert {(j.filters["year"], j.filters.get("year_type_code"), j.why) for j in new} == {("2023-24", 1, "new July-June year 2023-24")}


def test_the_lead_is_told_on_each_older_profile_which_holds_the_latest_figures():
    """Listed as equals, the lead read July-June profiles in 14 of 14 span runs on questions naming
    no kind of year, and once only them (2023-24, with 2025 published); a line saying so at the
    list's foot changed that in 1 of 14."""
    from stats_desk.agents.lead import older_series, profile_list
    tables = {"ur_annual": ["UR, annual", "periods 2022 to 2025", "measure CWS", "fields gender"],
              "ur_julyjune": ["UR, July-June years", "periods 2017-18 to 2023-24", "measure CWS", "fields gender"],
              "ur_monthly": ["UR, monthly", "periods 2025-04 to 2026-10", "measure CWS", "fields gender"],
              "bystatus_annual": ["by status, annual", "periods 2022 to 2025", "measure PS+SS", "fields status, industry"],
              "bystatus_julyjune": ["by status, July-June years", "periods 2017-18 to 2023-24", "measure PS+SS", "fields status"],
              "bysize_julyjune": ["by size", "periods 2017-18 to 2023-24", "measure PS+SS", "fields size"]}
    assert older_series(tables) == {"ur_julyjune": ("ur_annual", "read for July-June years or years before 2022"),
                                    "bystatus_julyjune": ("bystatus_annual", "read for July-June years or years before 2022")}
    text = "\n".join([f"{t}: {'; '.join(p)}" for t, p in tables.items()]
                     + ["profiles: UR_annual_2025, UR_julyjune_2023-24, UR_monthly_2026-10, BYSTATUS_annual_2025, "
                        "BYSTATUS_julyjune_2023-24, BYSIZE_julyjune_2023-24"])
    listed = profile_list(text).split("\n")
    # as its twin but for the years: said by reference; with other fields, in full, marked
    assert ("- UR_julyjune_2023-24: as UR_annual_2025, on July-June years, periods 2017-18 to 2023-24 -- older: "
            "read for July-June years or years before 2022") in listed
    assert ("- BYSTATUS_julyjune_2023-24: by status, July-June years; periods 2017-18 to 2023-24; measure PS+SS; "
            "fields status -- older than BYSTATUS_annual_2025: read for July-June years or years before 2022") in listed
    assert "- BYSIZE_julyjune_2023-24: by size; periods 2017-18 to 2023-24; measure PS+SS; fields size" in listed
    # one kind listed: nothing to say; an older series that doesn't reach back further is for its own years only
    assert older_series(tables, {"ur_julyjune", "ur_monthly"}) == {}
    # for a question that doesn't call for older years, the older twins aren't listed at all (an eval
    # run read only them, 2026-12-09); a series only in July-June years stays
    listed = profile_list(text, question="Why do young women in cities struggle to find work?")
    assert "UR_julyjune" not in listed and "BYSTATUS_julyjune" not in listed and "older" not in listed
    assert "- BYSIZE_julyjune_2023-24:" in listed and "- UR_annual_2025:" in listed
    for asked in ("How has unemployment changed over the past 10 years?", "Unemployment in 2019?",
                  "Unemployment in the agricultural year 2023-24?"):
        assert "- UR_julyjune_2023-24: as UR_annual_2025" in profile_list(text, question=asked), asked
    tables["ur_julyjune"][1] = "periods 2023-24"
    assert older_series(tables)["ur_julyjune"] == ("ur_annual", "read only for July-June years")


def test_a_task_on_the_older_series_is_refused_unless_the_question_calls_for_it():
    """Span tests (2026-12-08): the twin left out and marked older, the lead still gave a task on
    July-June 2023-24 beside the annual one in 3 of 4 plans on questions naming no year."""
    from stats_desk.agents.lead import unasked_older
    tables = ("ur_annual: unemployment rate (UR), annual; periods 2022 to 2025; measure CWS; fields gender\n"
              "ur_julyjune: unemployment rate (UR), July-June years; periods 2017-18 to 2023-24; measure CWS; fields gender\n"
              "ur_monthly: unemployment rate (UR), monthly; periods 2025-04 to 2026-10; measure CWS; fields gender\n"
              "lfpr_annual: labour force participation rate (LFPR), annual; periods 2022 to 2025; measure CWS; fields gender")
    question = "Which states have the highest unemployment for young women?"
    by_table = "Find the female UR by state in UR_julyjune_2023-24 (measure CWS)."
    by_words = "Find the female unemployment rate by state in the July-June 2023-24 series."
    for task in (by_table, by_words):
        why = unasked_older(tables, question, task)
        assert why == ("it asks for July-June years (ur_julyjune), but the question names no July-June year and "
                       "no year before 2022: ur_annual's calendar years answer it")
    # the question calls for it: its kind of year, a year before the latest series', a long view
    for asked in ("Unemployment in the agricultural year 2023-24?", "Unemployment for women in 2023-24?",
                  "How has unemployment changed since 2018?", "Unemployment over the last decade?",
                  "How did unemployment change in the past 10 years?", "Unemployment over the last five years?",
                  "How has unemployment moved over the years?", "Unemployment since the pandemic?",
                  "Is unemployment historically high now?"):
        assert unasked_older(tables, asked, by_words) is None, asked
    # inside the latest series (2022 to 2025, 4 years)
    for asked in ("Unemployment in 2023?", "How did unemployment change in the last 3 years?"):
        assert unasked_older(tables, asked, by_words) is not None, asked
    # as models write it, with non-breaking hyphens (span test: went unseen)
    assert unasked_older(tables, question, "Find the female UR by state for the latest July‑June year (2023‑24).")
    # another task: the latest series, or another indicator's split year
    assert unasked_older(tables, question, "Find the female UR by state, annual 2025.") is None
    assert unasked_older(tables, question, "Find the female LFPR in 2023-24.") is None


def test_an_older_base_is_left_out_and_refused_unless_the_question_calls_for_it():
    """Final eval Q11: WPI's 2011-12 base (ended April 2026) listed beside the 2022-23 one, both
    plans spent 3 of 5 tasks on it and the brief gave its opposite verdict as an equal answer."""
    from stats_desk.agents.lead import older_series, profile_list, unasked_older
    text = ("release: test\n"
            "wpiinflation_monthly: wholesale price inflation, monthly; periods 2024-04 to 2026-10; fields major_group\n"
            "wpiinflation2011_monthly: wholesale price inflation, 2011-12 base, monthly; periods 2012-04 to 2026-04; fields major_group\n"
            "gdpgrowth_fy: real GDP growth, financial years; periods 2023-24 to 2025-26; fields none\n"
            "gdpgrowth2011_fy: real GDP growth, 2011-12 base, financial years; periods 2012-13 to 2025-26; fields none\n"
            "profiles: WPIINFLATION_monthly_2026-10, WPIINFLATION2011_monthly_2026-04, GDPGROWTH_fy_2025-26, GDPGROWTH2011_fy_2025-26")
    from stats_desk.agents.lead import _table_lines
    older = older_series(_table_lines(text))
    assert older["wpiinflation2011_monthly"] == ("wpiinflation_monthly", "on the older 2011-12 base: read for "
                                                 "periods before 2024-04 or to compare the bases")
    # older by its base, though it runs as late (the national accounts' back series)
    assert older["gdpgrowth2011_fy"][0] == "gdpgrowth_fy"
    asked = "Are wholesale prices rising faster for raw materials or for manufactured goods?"
    listed = profile_list(text, question=asked)
    assert "WPIINFLATION2011" not in listed and "- WPIINFLATION_monthly_2026-10:" in listed
    # a question calling for it: a long view, a year before the newest base, the base named
    for calls in ("How has India's economy grown since Covid?", "Wholesale inflation in 2021?",
                  "Wholesale inflation on the 2011-12 base?"):
        assert "older 2011-12 base" in profile_list(text, question=calls), calls
    for task in ("Find primary articles' and manufactured products' inflation on the 2011-12 base.",
                 "Find the change in inflation for both bases.", "Use WPIINFLATION2011_monthly_2026-04."):
        why = unasked_older(text, asked, task, ["wpiinflation"])
        assert why.startswith("it asks for the older 2011-12 base (wpiinflation2011_monthly)"), task
    assert unasked_older(text, asked, "Find primary articles' inflation (2022-23 base), latest month.", ["wpiinflation"]) is None
    assert unasked_older(text, "How has India's economy grown since Covid?",
                         "Find real GDP growth from 2019-20 on the 2011-12 base.", ["gdpgrowth"]) is None


def test_analysts_are_not_given_the_older_series_the_question_does_not_call_for():
    """Final eval Q12: the lead read only IIP's 2022-23 base; its analyst took a gap from the
    2011-12 base's table, unasked."""
    from stats_desk.agents.lead import without_unasked_older
    text = ("release: test\n"
            "iipgrowth_monthly: industrial growth, monthly; periods 2023-04 to 2026-10; fields use_category\n"
            "iipgrowth2011_monthly: industrial growth, 2011-12 base, monthly; periods 2012-04 to 2026-03; fields use_category\n"
            "ur_annual: unemployment rate (UR), annual; periods 2022 to 2025; fields gender\n"
            "ur_julyjune: unemployment rate (UR), July-June years; periods 2017-18 to 2023-24; fields gender\n"
            "use_category values: capital goods, consumer durables")
    shown = without_unasked_older(text, "Is industry producing more machinery or more consumer goods?")
    assert "iipgrowth2011_monthly:" not in shown and "ur_julyjune:" not in shown
    assert "iipgrowth_monthly:" in shown and "ur_annual:" in shown and "use_category values:" in shown
    called = without_unasked_older(text, "How has industry grown since Covid?")
    assert "iipgrowth2011_monthly:" in called and "ur_julyjune:" in called


def test_an_index_base_year_is_no_july_june_year_and_other_datasets_older_series_are_not_looked_at():
    """Final eval Q11 (wholesale prices): "inflation (% YoY, 2022-23 base)" was read as a July-June
    year, and PLFS's bysection_julyjune, matched by the task's words, refused it twice: no brief."""
    from stats_desk.agents.lead import unasked_older
    for base in ("WPI inflation (2022-23 base)", "IIP growth, base 2011-12", "base year 2022-23", "CPIAL (1986-87=100)",
                 "GDP on the 2011-12 series base year", "the 2011‑12 base"):
        for kind in (P.JULY_JUNE, P.FINANCIAL, P.MONTHLY):
            assert not kind.named_in(base), (kind.name, base)
    # a period beside a base is still a period
    assert P.JULY_JUNE.named_in("unemployment in 2023-24 (2011-12 base)") and P.FINANCIAL.named_in("GDP in 2024-25")
    tables = ("ur_annual: unemployment rate (UR), annual; periods 2022 to 2025; measure CWS; fields gender\n"
              "ur_julyjune: unemployment rate (UR), July-June years; periods 2017-18 to 2023-24; measure CWS; fields gender\n"
              "wpiinflation_monthly: wholesale price inflation, monthly; periods 2023-05 to 2026-10; fields major_group")
    question = "Are wholesale prices rising faster for raw materials or manufactured goods?"
    task = "Find wholesale price inflation for 2023-24 and the unemployment rate it went with."
    assert unasked_older(tables, question, task, ["wpiinflation"]) is not None        # every dataset's series
    assert unasked_older(tables, question, task, ["wpiinflation"], {"wpiinflation"}) is None   # the question's only


def test_an_older_twin_asked_for_beside_the_latest_is_left_out_and_said(jj):
    """Marked "older" in its list, the lead still read the July-June twin beside the annual profile in
    12 of 14 span runs, and the reply, cut to its room, lost the next figure's profile."""
    annual, july_june = sorted(jj.profiles, key=lambda n: "julyjune" in n)
    out = A.profile(jj, [annual, july_june])
    assert out.count("PROFILE ") == 1 and "annual" in out.split("PROFILE ")[1].split("\n")[0]
    assert out.endswith(f"{july_june} left out: older than {annual}; ask for it alone "
                        "for July-June years or years before 2024")
    assert "July-June years" in A.profile(jj, [july_june]).split("\n")[1]       # alone, it is read
