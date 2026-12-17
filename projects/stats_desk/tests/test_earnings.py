"""PLFS's earnings and job conditions: amounts in rupees written as rupees everywhere, quarters of
July-June years stored as calendar quarters, one indicator under two MoSPI codes, a published 0.0
that its own totals contradict dropped and said, and numbers with thousands read as one. Built from
an All India slice of the real downloads (fixtures/plfs_earnings_conditions_all_india.json). No tokens."""

import json
from pathlib import Path

import pytest

from stats_desk.analysis import analyses as A
from stats_desk.analysis.periods import JULY_JUNE
from stats_desk.analysis.data import Release
from stats_desk.datasets import DATASETS
from stats_desk.release.build import build_profiles
from stats_desk.release.sources import plfs
from stats_desk.release.store import add_profiles, write

RAW = json.loads((Path(__file__).parent / "fixtures" / "plfs_earnings_conditions_all_india.json").read_text(encoding="utf-8"))


def rows(*names):
    return [r for n in names for r in RAW[n]]


@pytest.fixture(scope="module")
def paid(tmp_path_factory):
    path = tmp_path_factory.mktemp("earnings") / "plfs.duckdb"
    tables = plfs.tables(
        annual={"salary_annual": ("average monthly earnings from regular wage/salaried work, annual",
                                  rows("SALARY_f1_PLFS2025", "SALARY_f1_PLFS2024")),
                "conditions_annual": ("employment conditions of regular wage/salaried employees, annual",
                                      rows("CONDITIONS_f1_PLFS2025", "CONDITIONS_f1_PLFS2024"))},
        monthly={}, unstated_age=None,
        july_june={"conditions_julyjune": ("employment conditions of regular wage/salaried employees, July-June years",
                                           rows("CONDITIONS_f1_2023-24", "CONDITIONS_f1_2022-23"))},
        quarterly={"salary_quarterly": ("average monthly earnings from regular wage/salaried work, quarterly",
                                        rows("SALARY_f1_2022-23", "SALARY_f1_2023-24"))})
    write(path, DATASETS["plfs"], tables)           # totals checked, as every build
    release = Release(path)
    profiles = build_profiles(release, plfs.profile_notes(tables, None))
    release.close()
    add_profiles(path, profiles)
    release = Release(path)
    yield release
    release.close()


def test_a_quarter_of_a_july_june_year_is_a_calendar_quarter():
    assert [JULY_JUNE.quarter_in("2023-24", m) for m in ("Jul-Sep", "Oct-Dec", "Jan-Mar", "Apr-Jun")] == [
        (2023, 3), (2023, 4), (2024, 1), (2024, 2)]
    with pytest.raises(ValueError):
        JULY_JUNE.quarter_in("2023-24", "Aug-Oct")


def test_amounts_are_written_in_rupees_never_points(paid):
    t = paid.tables["salary_annual"]
    assert (t.fmt(22699.4), t.val(22699.4), t.diff(-5863.4), t.diff(1244.2, False)) == ("₹22,699", "₹22,699", "-₹5,863", "+₹1,244")
    gap = A.gap(paid, "salary_annual", "gender", "female", "male")
    assert "female minus male = -₹5,863" in gap and "points" not in gap
    trend = A.trend(paid, "salary_quarterly", by="gender")
    assert "a quarter" in trend and "₹" in trend and " points" not in trend.replace(A.NO_MARGINS, "")
    assert A.value(paid, "salary_annual").endswith("value: ₹22,699")
    card = paid.cards["salary_annual"]
    assert "value: a published average in rupees, not adjusted for prices" in card
    assert "note: workers counted by their current weekly status (CWS)" in card
    profile = paid.profiles["SALARY_annual_2025"]
    assert "headline (All India, everyone): ₹22,699" in profile and "workers counted by their current weekly status" in profile
    # a rate's still reads as before
    assert "points" in A.gap(paid, "conditions_annual", "gender", "female", "male")


def test_quarters_of_july_june_years_are_stored_by_calendar_quarter(paid):
    t = paid.tables["salary_quarterly"]
    assert t.periods == ["2022-Q3", "2022-Q4", "2023-Q1", "2023-Q2", "2023-Q3", "2023-Q4", "2024-Q1", "2024-Q2"]
    assert "source: MoSPI PLFS, quarters of the July-June (agricultural) years" in paid.cards["salary_quarterly"]
    # a July-June year asked of a calendar table is never read as its first year: refused, and
    # asked as every call runs, the calendar year it overlaps that is published (2024), said so
    with pytest.raises(A.Refusal, match="salary_annual has no period 2023-24: that is a split year"):
        A.value(paid, "salary_annual", where={"period": "2023-24"})
    # the figure has no split years: which kind 2023-24 is can't be told, said so
    out = A.in_series(paid, A.value, {"table": "salary_annual", "where": {"period": "2023-24"}})
    assert ("the calendar years it overlaps, read either way (the question doesn't say whether it runs July to June, "
            "April to March or August to July): salary_annual 2024 (2023 isn't published)") in out and ", annual, 2024 | " in out
    # named, the year sharing the most months: April-March 2024-25 is mostly 2024
    out = A.in_series(paid, A.value, {"table": "salary_annual", "where": {"period": "FY 2024-25"}})
    assert "salary_annual 2024 (shares 9 months, April to December 2024) (2025 shares 3)" in out


def test_job_conditions_are_one_indicator_under_two_mospi_codes(paid):
    annual, july_june = plfs.job("conditions", plfs.ANNUAL, "PLFS 2025"), plfs.job("conditions", plfs.ANNUAL, "2023-24")
    assert annual.filters == {"indicator_code": 4, "frequency_code": 1, "year": "PLFS 2025", "employee_contract_code": "1,2,3,4"}
    assert july_june.filters == {"indicator_code": 5, "frequency_code": 1, "year": "2023-24", "year_type_code": 1}
    assert annual.name == "CONDITIONS_f1_PLFS2025"
    # its four conditions overlap: a band, at its default unless named, never ranked
    t = paid.tables["conditions_annual"]
    assert t.bands == ["condition"] and t.values["condition"][0] == "1.with no written job contract"
    assert ", 2025 | condition 1.with no written job contract | " in A.value(paid, "conditions_annual")
    assert "condition 2.not eligible for paid leave" in A.value(paid, "conditions_annual", where={"condition": "no paid leave"})
    # in both kinds of year: each series apart over all of time
    assert "2 series of this figure" in A.in_series(paid, A.series, {"table": "conditions_annual"})


def test_a_zero_its_own_totals_contradict_is_dropped_and_said():
    cols = ["year", "state", "gender", "sector"]
    rows_ = [{"year": 2025, "state": "X", "gender": g, "sector": "rural", "value": v}
             for g, v in (("male", 0.0), ("female", 23.1), ("person", 27.6))]
    kept, notes = plfs.unsampled(rows_, cols)
    assert [r["gender"] for r in kept] == ["female", "person"]
    assert notes == ["1 figure published as 0.0 dropped, each a group with no one in the sample (its own totals "
                     "show it is no zero): 2025, X, male, rural"]
    # a zero the totals don't contradict stays (an unemployment rate of 0 in a small group)
    fine = [{**r, "value": v} for r, v in zip(rows_, (0.0, 0.4, 0.2))]
    assert plfs.unsampled(fine, cols) == (fine, [])


def test_numbers_with_thousands_are_read_as_one():
    from stats_desk.analysis.client import NUMBER
    assert NUMBER.findall("₹19,300 a month, 19300, -₹5,863, 3.1%, 2024, 2025") == ["19,300", "19300", "5,863", "3.1", "2024", "2025"]


def test_a_rupee_gap_that_reverses_on_a_rerun_is_said():
    from stats_desk.agents.checks import held
    finding = ("result gap-abc123\nsalary | 2025 | everyone\noverall: female ₹18,353, male ₹24,217; "
               "female minus male = -₹5,863")
    rerun = "result recheck-def456\nin 2024:\noverall: female ₹20,000, male ₹19,000; female minus male = +₹1,000"
    said = held("gap", finding, rerun)
    assert said and said[0].startswith("reversed in 2024: female minus male was -₹5,863 in the finding") and "+₹1,000" in said[0]
