"""Prices for agricultural and rural labourers (CPIALRL): the second dataset built by the generic
source from its description alone, drafted by the importer, and the shapes it brought: four
figures a row (an index and its inflation, for two kinds of labourers), an indicator in two codes
(the general index, and its groups), a base filtered by another name, months written in July-June
years, an index of 0 that is MoSPI's blank, and figures written as numbers that aren't published.
On the tests' release (conftest: fixtures/cpialrl_slice.json, real rows of All India and four
states). No tokens."""

import copy

import pytest

from stats_desk.analysis import analyses as A
from stats_desk.analysis.data import Refusal
from stats_desk.datasets import DATASETS, Dataset
from stats_desk.release.sources import generic, source
from stats_desk.release.store import StoreError

from conftest import CPIALRL_RAW

RAW = {name: d["rows"] for name, d in CPIALRL_RAW.items()}


def body(text):
    return text.split("\n", 1)[1]


def built(dataset=None, raw=None):
    return generic.Generic(dataset or DATASETS["cpialrl"]).tables(raw or RAW)


def table(tables, name):
    return next(t for t in tables if t.name == name)


def test_it_is_built_from_its_description_one_download_a_code_and_base():
    assert isinstance(source("cpialrl"), generic.Generic)
    jobs = generic.Generic(DATASETS["cpialrl"])._jobs()
    assert {n: j.filters for n, (j, _) in jobs.items()} == {
        "I1_2019": {"indicator_code": "1", "base_year_code": "2019"},
        "I2_2019": {"indicator_code": "2", "base_year_code": "2019"},
        "I1_1986-1987": {"indicator_code": "1", "base_year_code": "1986-1987"},
        "I2_1986-1987": {"indicator_code": "2", "base_year_code": "1986-1987"}}
    # the general index (code 1) and its groups (code 2): one table each figure, on each base
    assert jobs["I1_2019"][1] == jobs["I2_2019"][1] == [("labourindex", "monthly"), ("labourinflation", "monthly")]
    assert jobs["I1_1986-1987"][1] == jobs["I2_1986-1987"][1] == [("labourindex1986", "monthly")]
    tables, _, log = built()
    assert [t.name for t in tables] == ["labourindex_monthly", "labourinflation_monthly", "labourindex1986_monthly"]
    assert table(tables, "labourindex_monthly").columns == ["year", "month", "period", "state", "labourers", "item_group"]
    # only named slips the slice leaves out are said gone (the slice keeps Assam's)
    assert log and all("take it out of [source] not_published" in line and "Assam" not in line for line in log)


def test_a_row_of_four_figures_is_two_indicators_for_two_kinds_of_labourers(both):
    # MoSPI's row: Odisha, October 2026, general index: index_al 139.14, index_rl 139.40,
    # inflation_al 4.73, inflation_rl 4.84
    at = {"period": "2026-10", "state": "Odisha"}
    assert body(A.value(both, "labourindex_monthly", where={**at, "labourers": "agricultural labourers"})).endswith("139.14")
    assert body(A.value(both, "labourindex_monthly", where={**at, "labourers": "rural labourers"})).endswith("139.4")
    assert body(A.value(both, "labourinflation_monthly", where={**at, "labourers": "rural labourers"})).endswith("4.84%")
    # two indices on two populations: never one figure for both, but their gap is fine
    with pytest.raises(Refusal, match="say which labourers .* no agricultural and rural labourers combined figure"):
        A.value(both, "labourinflation_monthly", where=at)
    gap = A.gap(both, "labourinflation_monthly", field="labourers", a="agricultural labourers", b="rural labourers",
                where={"period": "2026-10"})
    assert "overall: agricultural labourers 7.3, rural labourers 6.94" in gap


def test_a_gap_on_a_field_without_a_published_total_needs_no_total(both):
    # the gap's own field is varied: HCES's rural and urban, with no figure for both, too
    out = A.gap(both, "mpce_augjuly", field="sector", a="urban", b="rural", where={"period": "2023-24"})
    assert "overall: urban ₹6,996, rural ₹4,122; urban minus rural = +₹2,874" in out


def test_the_general_index_is_its_groups_total(both):
    t = both.tables["labourinflation_monthly"]
    assert "general index" in t.values["item_group"]
    assert "each total lies between its parts: item_group" in both.cards["labourinflation_monthly"]
    out = A.compare(both, "labourinflation_monthly", by="item_group",
                    where={"period": "2026-10", "labourers": "agricultural labourers"})
    assert "total (general index): 7.3" in out


def test_an_index_of_zero_is_not_published_nor_the_figures_beside_it(both):
    # Delhi's agricultural labourers: index 0.00 every month; its inflation (2.07 in July 2025) with it
    tables, _, _ = built()
    for name in ("labourindex_monthly", "labourinflation_monthly"):
        t = table(tables, name)
        assert not [r for r in t.rows if r["state"] == "Delhi" and r["labourers"] == "agricultural labourers"]
        assert [r for r in t.rows if r["state"] == "Delhi" and r["labourers"] == "rural labourers"]
        assert "42 figures MoSPI writes where its index is 0 (an index is never 0): not published, not stored" in t.notes
    with pytest.raises(Refusal, match="nothing published"):
        A.value(both, "labourindex_monthly", where={"period": "2026-10", "state": "Delhi", "labourers": "agricultural labourers"})


def test_figures_written_but_not_published_are_named_dropped_and_said(both):
    # Delhi's rural labourers' general inflation "0", June-October 2025, its groups 1-6%
    t = table(built()[0], "labourinflation_monthly")
    delhi = lambda group: sorted((r["year"], r["month"]) for r in t.rows if r["state"] == "Delhi"
                                 and r["labourers"] == "rural labourers" and r["item_group"] == group)
    assert delhi("general index") == [(2026, 9), (2026, 10)]
    assert len(delhi("food and non-alcoholic beverages")) == 7
    assert ("5 figures MoSPI writes that can't be right (Delhi, rural labourers, general index, June-October 2025): "
            "written 0") in both.cards["labourinflation_monthly"]
    # unnamed, it is stored as 0 (and the build's totals check stops on it: a total outside its parts)
    unnamed = Dataset({**DATASETS["cpialrl"].data, "source": {**DATASETS["cpialrl"].source, "not_published": []}})
    tables, _, _ = built(unnamed)
    assert any(r["state"] == "Delhi" and r["value"] == 0 and r["item_group"] == "general index"
               for r in table(tables, "labourinflation_monthly").rows)
    # one MoSPI has corrected is said by the build
    rows = copy.deepcopy(RAW)
    rows["I1_2019"] = [r for r in rows["I1_2019"] if r["state"] != "Delhi"]
    rows["I2_2019"] = [r for r in rows["I2_2019"] if r["state"] != "Delhi"]
    _, _, log = built(raw=rows)
    assert any("no figure of Delhi, rural labourers, general index, June-October 2025 any more" in line for line in log)


def test_months_written_in_july_june_years_are_calendar_months(both):
    # the 1986-87 base: "2019-2020 July" is July 2019, "2019-2020 January" January 2020
    rows = {(r["year"], r["month"]): r["value"] for r in table(built()[0], "labourindex1986_monthly").rows
            if r["state"] == "All India" and r["labourers"] == "agricultural labourers"}
    assert rows[(2019, 7)] == 958 and rows[(2019, 12)] == 1014 and rows[(2020, 1)] == 1016 and rows[(2020, 6)] == 1018
    assert max(rows) == (2025, 5)
    # Assam's agricultural labourers, October-December 2021: about 1,240 between 1,018 and 1,026, named
    assam = {(r["year"], r["month"]) for r in table(built()[0], "labourindex1986_monthly").rows
             if r["state"] == "Assam" and r["labourers"] == "agricultural labourers" and r["item_group"] == "general index"}
    assert assam == {(2021, 9), (2022, 1)}
    assert "(Assam, agricultural labourers, general index, October-December 2021)" in both.cards["labourindex1986_monthly"]
    # a month on the old base, asked of the new one: pointed to the old
    with pytest.raises(Refusal, match="labourindex1986_monthly \\(the same figure on another base\\) has 2020-01"):
        A.in_series(both, A.value, {"table": "labourindex_monthly",
                                    "where": {"period": "2020-01", "labourers": "rural labourers"}})


def test_what_the_description_doesnt_say_stops_the_build():
    rows = copy.deepcopy(RAW)
    rows["I1_2019"][0] = {**rows["I1_2019"][0], "index_ul": "140.00"}
    with pytest.raises(StoreError, match="columns the description doesn't name: index_ul"):
        built(raw=rows)
    rows = copy.deepcopy(RAW)
    rows["I1_1986-1987"][0] = {**rows["I1_1986-1987"][0], "year": "2019"}
    with pytest.raises(StoreError, match="2019"):
        built(raw=rows)


def test_the_old_bases_groups_for_twenty_states_its_own_general_index_not_used(both):
    t = table(built()[0], "labourindex1986_monthly")
    at = lambda state, group, y, m: [r["value"] for r in t.rows if r["state"] == state and r["item_group"] == group
                                     and r["labourers"] == "agricultural labourers" and (r["year"], r["month"]) == (y, m)]
    # the food group is "food" on this base, as MoSPI names it; no All India figure for a group
    assert "food" in both.tables["labourindex1986_monthly"].values["item_group"]
    assert at("Odisha", "food", 2020, 1) and not at("All India", "food", 2020, 1)
    # the general index from the general download (code 1): the group download's copy is not used
    # (Assam, October 2021: code 1 wrote 1,223, named; code 2's copy 1,027 isn't taken in its place)
    assert at("Assam", "general index", 2021, 10) == []
    assert "not used, 26 rows of MoSPI's code 2 (group General Index)" in both.cards["labourindex1986_monthly"]
    # a typed slip: Assam's miscellaneous, May 2022, 9,909 between 896 and 912
    assert at("Assam", "miscellaneous", 2022, 5) == [] and at("Assam", "miscellaneous", 2022, 4) == [896.0]
    assert "(Assam, agricultural labourers, miscellaneous, May 2022): a jump of 8% or more" in both.cards["labourindex1986_monthly"]


def test_a_month_repeating_the_month_before_is_no_copy():
    # Manipur, May and June 2020: every group's index the same both months (prices carried forward)
    g = generic.Generic(DATASETS["cpialrl"])
    rows = [{"year": 2020, "month": m, "state": "Manipur", "item_group": str(i), "value": float(900 + i)}
            for m in (5, 6) for i in range(6)]
    assert g.copied("t", rows, ["year", "month", "state", "item_group"]) == []
    # the same block under two states still is
    rows = [{"year": 2020, "month": 5, "state": s, "item_group": str(i), "value": float(900 + i)}
            for s in ("Manipur", "Assam") for i in range(6)]
    assert g.copied("t", rows, ["year", "month", "state", "item_group"])


def test_a_difference_keeps_the_figures_decimals(both):
    # published to two decimals: a gap going from 0.32 to 0.36 is "+0.04", not "widened (+0.0)"
    out = A.gap(both, "labourinflation_monthly", field="labourers", a="agricultural labourers", b="rural labourers",
                where={"period": "2026-10"})
    assert "minus rural labourers = +0.36 points" in out and "since then the gap widened (+0.04 points)" in out
    # one decimal where the figures have one; a change rounding to nothing is no change
    assert both.tables["ur_annual"].decimals == 1 and A._moved(0.32, 0.3200000001, 2) == "unchanged"


def test_many_groups_looked_up_come_highest_first(both, monkeypatch):
    monkeypatch.setattr(A, "RANKED_FROM", 3)
    out = A.value(both, "labourinflation_monthly", by="state", where={"period": "2026-10", "labourers": "rural labourers"})
    assert "by state, highest first" in out
    assert out.index("Goa: 5.89%") < out.index("Odisha: 4.84%") < out.index("Punjab: 4.38%") < out.index("Delhi: 2.84%")
