"""National accounts (NAS): the shapes it brought. April-March years and their quarters, amounts in
₹ crore whose parts add up to their total, current and constant prices as a measure, two bases
with the older joined to MoSPI's back series, states with no All India figure, and the latest of
several estimates. On the tests' release (conftest: fixtures/nas_slice.json, real rows). No tokens."""

import pytest

from stats_desk.analysis import analyses as A
from stats_desk.analysis.data import Refusal
from stats_desk.datasets import DATASETS
from stats_desk.release.sources import nas
from stats_desk.release.store import StoreError, Table, check_totals

NAS = DATASETS["nas"]


def test_april_march_years_and_their_quarters(both):
    assert both.tables["gdp_fy"].periods == ["2022-23", "2023-24", "2024-25", "2025-26"]
    # Q1 of 2022-23 (April to June 2022) is 2022's second quarter
    assert both.tables["gdp_quarterly"].periods[0] == "2022-Q2"
    with pytest.raises(Refusal, match="that is a calendar year, and this table's years run April to March"):
        A.value(both, "gdp_fy", where={"period": "2024"})
    # asked as every call runs: the financial year sharing the most months with it, said so
    out = A.in_series(both, A.value, {"table": "gdp_fy", "where": {"period": "2024"}})
    assert ("the year sharing the most months with it: gdp_fy 2024-25 (shares 9 months, April to December 2024) "
            "(2023-24 shares 3). It isn't the figure for 2024") in out
    assert "April-March years, 2024-25 | " in out and "April-March years, 2023-24 | " not in out
    # an agricultural year asked of GDP is never read as the financial year written alike
    out = A.in_series(both, A.value, {"table": "gdp_fy", "where": {"period": "July-June 2023-24"}})
    assert "2023-24 (July to June) isn't published" in out and "gdp_fy 2023-24 (shares 9 months, July 2023 to March 2024)" in out
    with pytest.raises(Refusal, match=r"gdp_fy has no period 2023-24 \(July to June\): this table's years run April to March"):
        A.value(both, "gdp_fy", where={"period": "agricultural year 2023-24"})
    # a calendar stretch: the financial years wholly inside it
    out = A.in_series(both, A.trend, {"table": "gdp2011_fy", "start": "2006", "end": "2010"})
    assert "note: below, gdp2011_fy over its years wholly inside January 2006 to December 2010" in out
    assert "from 2006-07 to 2009-10 (4 periods)" in out and "not compared" not in out


def test_amounts_in_crore_at_constant_prices_unless_asked(both):
    out = A.value(both, "gdp_fy", where={"period": "2025-26"})
    assert "at constant prices (real)" in out and out.endswith("value: ₹32,470,100 crore")
    assert A.value(both, "gdp_fy", where={"period": "2025-26", "prices": "nominal"}).endswith("value: ₹34,536,796 crore")
    assert both.tables["gdp_fy"].diff(-1200) == "-₹1,200 crore"
    card = both.cards["gdp_fy"]
    assert "estimates (MoSPI's latest of each year): 2022-23 to 2023-24 Final Estimates" in card


def test_a_year_before_the_new_base_is_named_on_the_older_one(both):
    with pytest.raises(Refusal, match="gdp2011_fy \\(the same figure on another base\\) has 2015-16"):
        A.value(both, "gdp_fy", where={"period": "2015-16"})
    # the older base runs on into MoSPI's back series, and a result across it says so
    out = A.across_join(both, {"table": "gdp2011_fy"}, A.series(both, "gdp2011_fy"))
    assert "2005-06" in out and "note: across 2011, figures before 2011-12 are MoSPI's back series" in out


def test_states_have_no_all_india_figure(both):
    with pytest.raises(Refusal, match="gsdp_fy: say which state"):
        A.value(both, "gsdp_fy")
    out = A.compare(both, "pcnsdp_fy", by="state")
    assert "highest first:" in out and "total" not in out.split("highest first")[0].split("\n")[-1]
    assert "no All India figure published" in both.cards["gsdp_fy"]


def test_an_amounts_parts_add_up_to_its_total(both):
    assert "the parts add up to each total: activity" in both.cards["gva_fy"]
    rows = [{"fy": "2025-26", "prices": "constant", "activity": a, "value": v}
            for a, v in (("total", 100.0), ("Construction", 60.0), ("Manufacturing", 30.0))]
    with pytest.raises(StoreError, match="the parts of activity don't add up to its total"):
        check_totals(NAS, Table("gva_fy", "t", ["fy", "prices", "activity"], rows))
    rows[2]["value"] = 40.0
    assert check_totals(NAS, Table("gva_fy", "t", ["fy", "prices", "activity"], rows)).startswith("the parts add up")


def test_a_grouping_is_ranked_when_its_parts_arent_there(both):
    out = A.compare(both, "gva_quarterly", by="activity")
    assert "not ranked" not in out and "Trade, Hotels, Transport" in out.split("highest first:")[1]


def test_the_latest_estimate_of_a_year_and_mospis_spellings():
    def row(year, revision, value, **more):
        return {"year": year, "revision": revision, "current_price": str(value), "constant_price": None,
                "unit": "₹ Crore", **more}
    rows = [row("2023-24", "First Advance Estimates", 100), row("2023-24", "First Revised Estimates", 110),
            row("1999-2000", None, 50), row("1999", "First Advance Estimates", 9)]
    kept, notes, estimate = nas.clean(rows, "gdp2011", "fy")
    assert {r["fy"]: r["value"] for r in kept} == {"2023-24": 110.0, "1999-00": 50.0}
    assert estimate == {"2023-24": "First Revised Estimates"}
    assert "1 row with a year not written as a financial year dropped (1999)" in notes
    # one estimate giving a figure two values: which is newest can't be told, the one before kept
    rows = [row("2013-14", "Third Revised Estimates", 7), row("2013-14", "Additional Revision", 8),
            row("2013-14", "Additional Revision", 12)]
    kept, notes, _ = nas.clean(rows, "gdp2011", "fy")
    assert [r["value"] for r in kept] == [7.0] and "the estimate before it is kept" in notes[0]
    # two copies a rounding apart are one figure (the back series gives GVA's total twice)
    rows[2]["current_price"] = "8.6"
    assert [r["value"] for r in nas.clean(rows, "gdp2011", "fy")[0]] == [8.0]
    # ₹ lakh stored as ₹ crore
    lakh = [{**row("2023-24", "Final Estimates", 250000), "unit": "₹ Lakh"}]
    assert nas.clean(lakh, "taxes", "fy")[0][0]["value"] == 2500.0


def test_a_profile_is_read_by_its_tables_name(both):
    assert A.profile(both, ["gdp_fy"]).split("\n", 1)[1] == A.profile(both, ["GDP_fy_2025-26"]).split("\n", 1)[1]


def test_the_daily_check_compares_gdps_rows_and_fetches_that_base_again():
    import asyncio
    from stats_desk.release.update import Raw
    kept = {"I5_2022_current_annual": [{"year": "2025-26", "current_price": "1"}],
            "I5_2022_current_quarterly": [{"year": "2025-26", "quarter": "Q1", "current_price": "1"}]}
    raw = Raw("unused", filters={n: {} for n in kept}, rows=dict(kept))

    class Mospi:
        def __init__(self, changed):
            self.changed = changed

        async def data(self, dataset, filters, **_):
            name = nas.name_of(filters["indicator_code"], filters["base_year"], filters["series"],
                               "fy" if filters["frequency_code"] == "Annually" else "quarterly")
            rows = kept[name]
            return [{**rows[0], "current_price": "2"}] if self.changed and name.endswith("annual") else rows

    assert asyncio.run(nas.check(Mospi(False), raw)) == []
    jobs = asyncio.run(nas.check(Mospi(True), raw))
    names = {j.name for j in jobs}
    assert "I5_2022_current_annual" in names and "I1_2022_current_quarterly" in names        # the whole base
    assert not any(n.startswith("I23_") or "_2011_" in n for n in names)                     # not the states', nor 2011-12's
    assert jobs[0].why.startswith("I5_2022_current_annual: MoSPI's rows changed")
