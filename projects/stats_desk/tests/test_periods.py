"""Time as data (analysis/periods.py): every frequency's periods written, stepped and told apart
the same way, so a quarterly dataset needs nothing new."""

import pytest

from stats_desk.analysis import periods as P


@pytest.mark.parametrize("f, period, next_, year_ago", [
    (P.MONTHLY, "2025-12", "2026-01", "2024-12"),
    (P.QUARTERLY, "2025-Q4", "2026-Q1", "2024-Q4"),
    (P.ANNUAL, "2025", "2026", None),
])
def test_each_frequency_steps_through_its_own_periods(f, period, next_, year_ago):
    assert P.of(period) is f
    assert f.next(period) == next_ and f.year_ago(period) == year_ago
    assert f.label(f.step(period)) == period
    assert f.step(next_) - f.step(period) == 1


def test_frequency_from_columns_and_from_words():
    assert P.of_columns(["year", "month", "period", "value"]) is P.MONTHLY
    assert P.of_columns(["year", "quarter", "period", "value"]) is P.QUARTERLY
    assert P.of_columns(["year", "state", "value"]) is P.ANNUAL
    assert P.of_words("inflation in October 2026") is P.MONTHLY
    assert P.of_words("GDP growth in Q3 of 2025") is P.QUARTERLY
    assert P.of_words("unemployment in 2025") is P.ANNUAL
    assert P.of_words("unemployment of women") is None


def test_missing_periods_and_a_period_as_asked():
    assert P.missing(["2025-11", "2026-02"], P.MONTHLY) == ["2025-12", "2026-01"]
    assert P.missing(["2025-Q3", "2026-Q2"], P.QUARTERLY) == ["2025-Q4", "2026-Q1"]
    assert P.missing(["2022", "2025"], P.ANNUAL) == ["2023", "2024"]
    assert P.MONTHLY.normal("2025-10-01") == "2025-10" and P.ANNUAL.normal("2025-10") == "2025"
    assert P.QUARTERLY.normal("2025q3") == "2025-Q3"
    assert P.MONTHLY.part_value("Dec") == "12" and P.MONTHLY.part_value(3) == "03" and P.MONTHLY.part_value(13) is None
    assert P.QUARTERLY.part_value("Q2") == "2" and P.QUARTERLY.part_of("2025-Q2") == "2"


def test_a_split_year_that_looks_like_a_month_is_read_by_its_tables_frequency():
    """"2011-12" is December 2011 and the year 2011-12: code holding a table asks its frequency,
    so a series of split years from 2009-10 runs as years, not months."""
    from stats_desk.agents.lead import month_name
    from stats_desk.analysis.compute import streak, trend_line
    J = P.JULY_JUNE
    years = {"2009-10": 1.0, "2010-11": 1.5, "2011-12": 2.0, "2012-13": 2.6}
    assert J.fits("2011-12") and P.of("2011-12") is P.MONTHLY          # its shape alone can't tell
    assert P.missing(["2010-11", "2012-13"], J) == ["2011-12"]
    assert P.missing(["2010-11", "2012-13"], P.MONTHLY) != ["2011-12"]
    assert streak(years, J) == {"direction": "rose", "moves": 3, "from": "2009-10"}
    assert trend_line(years, J)["per"] == pytest.approx(0.53, abs=0.01)      # a year apart, not a month
    assert P.of_name("gdp_julyjune") is J and P.of_name("ur_monthly") is P.MONTHLY and P.of_name("x") is None
    assert month_name("2011-12", J) == "2011-12" and month_name("2011-12") == "december 2011"


def test_a_financial_year_runs_april_to_march_and_is_a_series_of_its_own():
    F = P.FINANCIAL
    assert F.months == "April to March" and F.normal("2025-2026") == "2025-26" and F.next("2011-12") == "2012-13"
    assert [F.quarter_of("2025-26", n) for n in (1, 2, 3, 4)] == [(2025, 2), (2025, 3), (2025, 4), (2026, 1)]
    assert F.span("2025-26") == (2025 * 12 + 3, 2025 * 12 + 14)          # April 2025 to March 2026
    assert P.of_columns(["fy", "industry"]) is F and P.of_name("gdp_fy") is F
    assert P.missing(["2009-10", "2012-13"], F) == ["2010-11", "2011-12"]
    assert F.named_in("GDP in the financial year 2024-25") and F.named_in("growth in FY25")
    assert not F.written("2025") and F.written("2025-26")
    # the years of one kind sharing months with a year of another, and how many each shares
    J, A = P.JULY_JUNE, P.ANNUAL
    assert P.overlapping(A.span("2023"), F) == [("2022-23", 3), ("2023-24", 9)]
    assert P.overlapping(A.span("2023"), J) == [("2022-23", 6), ("2023-24", 6)]
    assert P.overlapping(F.span("2023-24"), A) == [("2023", 9), ("2024", 3)]
    assert P.overlapping(F.span("2023-24"), J) == [("2022-23", 3), ("2023-24", 9)]
    assert P.months_text(*F.span("2023-24")) == "April 2023 to March 2024" and P.months_text(2023 * 12 + 3, 2023 * 12 + 11) == "April to December 2023"
    assert P.inside((J.span("2019-20")[0], A.span("2025")[1]), A, ["2019", "2020", "2025"]) == ["2020", "2025"]


def test_a_year_naming_its_kind_is_read_as_that_kind():
    """"2023-24" is written alike by July-June and April-March years: only words tell them apart."""
    F, J = P.FINANCIAL, P.JULY_JUNE
    for asked in ("FY 2023-24", "FY24", "FY2024", "fy 2023-2024", "April-March 2023-24", "financial year 2023-24"):
        assert P.read(asked) == (F, "2023-24"), asked
    for asked in ("July-June 2023-24", "agricultural year 2023-24", "2023-24 (July to June)"):
        assert P.read(asked) == (J, "2023-24"), asked
    assert P.read("2023-24") == (None, "2023-24") and P.read("2023") == (None, "2023")
    # the words of a task, then its question's: one kind named, or none
    assert P.words_kind("unemployment in 2023-24", "What was unemployment in FY 2023-24?") is F
    assert P.words_kind("GDP in the agricultural year 2023-24", "FY24") is J
    assert P.words_kind("UR in 2023-24", "the fiscal year 2023-24 or the agricultural year?") is None
    # written into a call's bare split years, never a monthly table's
    args = {"table": "ur_annual", "where": {"period": ["2023-24", "2025"], "gender": "female"}, "start": "2022-23"}
    assert P.tag(args, F) == {"table": "ur_annual", "where": {"period": ["April-March 2023-24", "2025"], "gender": "female"},
                              "start": "April-March 2022-23"}
    assert P.tag({"table": "inflation_monthly", "where": {"period": "2011-12"}}, F)["where"] == {"period": "2011-12"}
    assert P.tag(args, None) is args


def test_an_analysts_calls_carry_the_kind_of_year_its_words_name():
    import asyncio
    from stats_desk.agents.analyst import in_kind
    from stats_desk.core.tools import Tool
    seen = []

    async def value(table: str, where: dict | None = None) -> str:
        seen.append(where)
        return "ok"

    tool = Tool(value)
    assert in_kind(tool, None) is tool
    asyncio.run(in_kind(tool, P.FINANCIAL).function(table="ur_annual", where={"period": "2023-24"}))
    assert seen == [{"period": "April-March 2023-24"}]
