"""Wholesale prices (WPI): the shapes it brought. An index whose inflation rate MoSPI doesn't
publish (worked out here, said so), a five-level hierarchy that skips a level, level names of its
own beside CPI's, two bases spelt differently, and seasonal months with no index. On the tests'
release (conftest: fixtures/wpi_slice.json, real rows). No tokens."""

import asyncio

import pytest

from stats_desk.analysis import analyses as A
from stats_desk.analysis.data import Refusal
from stats_desk.datasets import DATASETS, Catalog
from stats_desk.release.sources import wpi
from stats_desk.release.update import Raw


def test_inflation_is_worked_out_from_the_index_and_said_so(both):
    index = [{"year": y, "month": 10, "period": None, **{f: "all" for f in wpi.FIELDS},
              "major_group": "Wholesale Price Index", "value": v} for y, v in ((2025, 100.9), (2026, 113.3))]
    assert [r["value"] for r in wpi.inflation(index)] == [12.29]
    out = A.value(both, "wpiinflation_monthly", where={"period": "2026-10"})
    assert out.endswith("value: 12.29%")
    assert "worked out from MoSPI's index" in both.cards["wpiinflation_monthly"]
    assert "worked out from MoSPI's index" in both.profiles["WPIINFLATION_monthly_2026-10"]
    # a month with no year before it on this base: no inflation, only the index
    assert both.tables["wpiinflation_monthly"].periods == ["2026-09", "2026-10"]


def test_a_commodity_is_found_however_many_levels_it_skips(both):
    # milk sits right under its sub-group; tomato inside vegetables, inside fruits & vegetables
    milk = A.value(both, "wpi_monthly", where={"commodity": "Milk", "period": "2026-10"})
    assert "commodity_group = Food Articles, sub_group = Milk, commodity = Milk" in milk
    tomato = A.value(both, "wpi_monthly", where={"commodity": "Tomato", "period": "2026-10"})
    assert "sub_group = Fruits & Vegetables, sub_sub_group = Vegetables, commodity = Tomato" in tomato
    # every commodity checked against its own parent, whichever level that is
    assert "each total lies between its parts: major_group" in both.cards["wpi_monthly"]


def test_the_food_index_is_shown_not_ranked_among_the_major_groups(both):
    out = A.compare(both, "wpi_monthly", by="major_group", where={"period": "2026-10"})
    assert "not ranked: Food Index" in out and "Food Index" not in out.split("highest first:")[1].split("\n")[0]


def test_seasonal_months_without_an_index_are_counted_not_stored(both):
    assert "21 commodity-months with no index published (seasonal" in both.cards["wpi_monthly"]
    with pytest.raises(Refusal):
        A.value(both, "wpi_monthly", where={"commodity": "Litchi", "period": "2025-10"})


def test_the_older_base_is_spelt_as_the_newer(both):
    assert "Wholesale Price Index" in both.tables["wpi2011_monthly"].values["major_group"]
    assert "Food Index" in both.tables["wpi2011_monthly"].values["major_group"]
    assert A.value(both, "wpi2011_monthly", where={"period": "2026-04"}).endswith("value: 167")


def test_its_levels_never_rewire_cpis():
    # CPI's group sits inside its division; a dataset describing `group` inside another field is refused
    clash = DATASETS["wpi"].data | {"dimensions": {**DATASETS["wpi"].dimensions,
                                                   "group": {"total": "all", "empty_is_total": True, "plural": "groups",
                                                             "within": "major_group"}}}
    from stats_desk.datasets import Dataset
    with pytest.raises(ValueError, match="field 'group' is described differently by cpi and wpi: within"):
        Catalog([DATASETS["cpi"], Dataset(clash)])


def test_the_daily_check_counts_the_newest_year_and_fetches_it_with_the_year_before():
    kept = {"b2022_2025": [{}] * 3, "b2022_2026": [{}] * 2, "b2011_2026": [{}]}
    raw = Raw("unused", filters={n: {} for n in kept}, rows=dict(kept))

    class Mospi:
        def __init__(self, now, next_year=0):
            self.now, self.next_year = now, next_year

        async def count(self, dataset, filters):
            assert filters["base_year"] == "2022-23"
            return self.now if filters["year"] == "2026" else self.next_year

    assert asyncio.run(wpi.check(Mospi(2), raw)) == []
    assert [j.name for j in asyncio.run(wpi.check(Mospi(3), raw))] == ["b2022_2025", "b2022_2026"]
    assert [j.name for j in asyncio.run(wpi.check(Mospi(2, 1), raw))] == ["b2022_2026", "b2022_2027"]
