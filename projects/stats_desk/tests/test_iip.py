"""Industrial production (IIP): the shapes it brought. Two splits of one index never crossed (by
sector and industry, or by use), an index and its growth rate as two figures, monthly and in
April-March years, and two bases that overlap. On the tests' release (conftest:
fixtures/iip_slice.json, real rows). No tokens."""

import asyncio

import pytest

from stats_desk.analysis import analyses as A
from stats_desk.analysis.data import Refusal
from stats_desk.release.sources import iip
from stats_desk.release.store import StoreError
from stats_desk.release.update import Raw


def body(text):
    return text.split("\n", 1)[1]


def test_a_rows_type_says_which_split_it_is():
    row = {"year": "2025-26", "index": "1", "growth_rate": "1"}
    assert iip._split({**row, "type": "General", "category": "General", "sub_category": ""}) == {
        "branch": "General", "sub_branch": "all", "use_category": "General"}
    assert iip._split({**row, "type": "Sectoral", "category": "Manufacturing", "sub_category": ""})["branch"] == "Manufacturing"
    assert iip._split({**row, "type": "Use-based category", "category": "Capital Goods", "sub_category": ""}) == {
        "branch": "General", "sub_branch": "all", "use_category": "Capital Goods"}
    with pytest.raises(StoreError, match="a type the description doesn't name"):
        iip._split({**row, "type": "Regional", "category": "x"})


def test_the_two_splits_are_never_crossed(both):
    card = both.cards["iip_monthly"]
    assert "split together: branch x sub_branch; branch x use_category (NOT published)" in card
    with pytest.raises(Refusal):
        A.value(both, "iipgrowth_fy", where={"branch": "Manufacturing", "use_category": "Capital Goods"})
    # each is a split of the general index: its total is that index
    general = A.value(both, "iipgrowth_fy", where={"period": "2025-26"})
    assert general.endswith("value: 4.3%")
    assert "total (General): 4.3" in A.compare(both, "iipgrowth_fy", by="use_category", where={"period": "2025-26"})


def test_an_industry_is_found_inside_its_sector(both):
    out = A.value(both, "iipgrowth_fy", where={"sub_branch": "Manufacture of Furniture", "period": "2025-26"})
    assert "branch = Manufacturing, sub_branch = Manufacture of Furniture" in out and out.endswith("value: 10.3%")
    # the totals check on the industries within each sector
    assert "sub_branch 12/12" in both.cards["iip_fy"]


def test_the_index_and_its_growth_monthly_and_by_april_march_year(both):
    assert both.tables["iip_monthly"].periods[-1] == "2026-10" and both.tables["iip_fy"].periods == ["2023-24", "2024-25", "2025-26"]
    assert A.value(both, "iip_fy", where={"period": "2025-26"}).endswith("value: 117.7")
    # a calendar year asked of an April-March table: the year sharing the most months with it
    out = A.in_series(both, A.value, {"table": "iipgrowth_fy", "where": {"period": "2025"}})
    assert "iipgrowth_fy 2025-26 (shares 9 months, April to December 2025)" in out


def test_two_bases_overlap_and_disagree(both):
    newer = A.value(both, "iip_fy", where={"period": "2025-26"})
    older = A.value(both, "iip2011_fy", where={"period": "2025-26"})
    assert newer.endswith("117.7") and older.endswith("158.9")
    # a year before the newest base: named on the older one
    with pytest.raises(Refusal, match=r"iip2011_fy \(the same figure on another base\) has 2019-20"):
        A.value(both, "iip_fy", where={"period": "2019-20"})


def test_the_daily_check_compares_the_newest_bases_months():
    kept = {"b2022_monthly": [{"year": 2026, "month": "October", "index": "1"}],
            "b2022_fy": [], "b2011_monthly": [], "b2011_fy": []}
    raw = Raw("unused", filters={n: {} for n in kept}, rows=dict(kept))

    class Mospi:
        def __init__(self, changed):
            self.changed = changed

        async def data(self, dataset, filters, **_):
            assert filters == {"base_year": "2022-23", "frequency": "Monthly", "type": "All"}
            return [{**kept["b2022_monthly"][0], "index": "2" if self.changed else "1"}]

    assert asyncio.run(iip.check(Mospi(False), raw)) == []
    assert {j.name for j in asyncio.run(iip.check(Mospi(True), raw))} == {"b2022_monthly", "b2022_fy"}
