"""Household consumption (HCES): the first dataset with no source module, built from its
description by the generic source (release/sources/generic.py), and the shapes it brought: survey
years from August to July, rural and urban with no figure for both, a figure with and without
imputation, a breakdown whose parts add up while All India is an average, figures to three
decimals (a Gini coefficient) and in kg, and MoSPI's rows copied from one state to others. On the
tests' release (conftest: fixtures/hces_slice.json, real rows of All India and four states). No
tokens."""

import copy

import pytest

from stats_desk.analysis import analyses as A
from stats_desk.analysis.data import Refusal
from stats_desk.analysis.periods import AUGUST_JULY, kind_named, of_columns
from stats_desk.datasets import DATASETS, Dataset
from stats_desk.release.sources import generic, source
from stats_desk.release.store import StoreError

from conftest import HCES_RAW

RAW = {name: d["rows"] for name, d in HCES_RAW.items()}


def body(text):
    return text.split("\n", 1)[1]


def built(dataset=None, raw=None):
    return generic.Generic(dataset or DATASETS["hces"]).tables(raw or RAW)


def test_a_dataset_without_a_module_of_its_own_is_built_from_its_description():
    assert isinstance(source("hces"), generic.Generic)
    assert not isinstance(source("plfs"), generic.Generic)
    tables, notes, log = built()
    assert [t.name for t in tables] == [f"{k}_augjuly" for k in DATASETS["hces"].indicators]
    # one download a code, every year and breakdown in it
    jobs = generic.Generic(DATASETS["hces"])._jobs()
    assert [j.filters for j, _ in jobs.values()] == [{"indicator_code": str(c)} for c in range(1, 10)]
    share = next(t for t in tables if t.name == "itemshare_augjuly")
    assert share.columns == ["aug_july", "imputation", "state", "sector", "spent_on"]       # its own rename
    assert {r["sector"] for r in share.rows} == {"rural", "urban"}                           # spelt as PLFS's


def test_survey_years_run_august_to_july(both):
    t = both.tables["mpce_augjuly"]
    assert t.freq is AUGUST_JULY and t.periods == ["2022-23", "2023-24"]
    assert of_columns(["aug_july", "state"]) is AUGUST_JULY
    assert AUGUST_JULY.span("2023-24") == (2023 * 12 + 7, 2024 * 12 + 6)          # August 2023 to July 2024
    assert kind_named("August 2023 to July 2024") is AUGUST_JULY
    # a financial year asked: the survey year sharing most of its months, said
    out = A.in_series(both, A.value, {"table": "mpce_augjuly", "where": {"period": "FY 2023-24", "sector": "rural"}})
    assert "mpce_augjuly 2023-24 (shares 8 months, August 2023 to March 2024) (2022-23 shares 4)" in out
    assert out.endswith("value: ₹4,122")
    # a calendar year: the survey year holding most of it
    out = A.in_series(both, A.value, {"table": "mpce_augjuly", "where": {"period": "2023", "sector": "rural"}})
    assert "mpce_augjuly 2022-23 (shares 7 months, January to July 2023) (2023-24 shares 5)" in out


def test_rural_or_urban_must_be_named_none_is_published_for_both(both):
    with pytest.raises(Refusal, match=r"say which sector \(rural, urban\); no rural \+ urban figure is published"):
        A.value(both, "mpce_augjuly", where={"period": "2023-24"})
    assert body(A.value(both, "mpce_augjuly", where={"period": "2023-24", "sector": "urban"})).endswith("₹6,996")
    assert "no rural + urban figure published (sector): name one, or compare across them" in both.cards["gini_augjuly"]


def test_with_and_without_imputation_are_two_measures(both):
    without = A.value(both, "mpce_augjuly", where={"period": "2023-24", "sector": "rural"})
    imputed = A.value(both, "mpce_augjuly", where={"period": "2023-24", "sector": "rural", "imputation": "with imputation"})
    assert "without imputation (MoSPI's headline)" in without and without.endswith("₹4,122")
    assert imputed.endswith("₹4,247")
    # by fractile, without imputation only: no choice, nothing to say
    fractile = A.value(both, "mpcefractile_augjuly", where={"period": "2023-24", "sector": "rural", "fractile": "0-5"})
    assert fractile.endswith("₹1,677")


def test_a_coefficient_keeps_its_three_decimals_and_a_quantity_its_kg(both):
    gini = both.tables["gini_augjuly"]
    assert gini.places == 3 and gini.fmt(0.237) == "0.237" and gini.diff(-0.03) == "-0.030 points"
    out = A.change(both, "gini_augjuly", where={"sector": "urban"})
    assert "2022-23 0.314 -> 2023-24 0.284, -0.030 points" in out
    kg = both.tables["cerealqty_augjuly"]
    assert kg.fmt(9.352) == "9.352 kg" and kg.diff(-0.261) == "-0.261 kg" and kg.diff(-0.261, False) == "-0.261"
    # figures to two decimals or fewer are written as they always were
    assert both.tables["itemshare_augjuly"].places == 0 and both.tables["ur_annual"].fmt(3.15) == "3.15%"


def test_a_field_whose_parts_add_up_in_a_table_of_averages(both):
    # rice + wheat + coarse grains + other cereals = all cereals; All India an average of states
    card = both.cards["cerealqty_augjuly"]
    assert "the parts add up to each total: cereal" in card
    rows = copy.deepcopy(RAW)
    rows["I5"] = [{**r, "value": "99"} if r["cereal"] == "Total Cereals" and r["state"] == "Sikkim" else r for r in rows["I5"]]
    with pytest.raises(StoreError, match="the parts of cereal don't add up to its total"):
        from stats_desk.release.store import write
        write(":memory:", DATASETS["hces"], [t for t in built(raw=rows)[0] if t.name == "cerealqty_augjuly"])


def test_mospis_copied_rows_are_found_and_the_named_copy_dropped(both):
    # 2022-23, rural, without imputation: Goa's spending by item repeats Andhra Pradesh's
    tables, notes, _ = built()
    item = next(t for t in tables if t.name == "mpceitem_augjuly")
    at = lambda state, imp: [r for r in item.rows if r["aug_july"] == "2022-23" and r["state"] == state
                             and r["sector"] == "rural" and r["imputation"] == imp]
    # (Andhra Pradesh's 31 categories, one of them blank)
    assert at("Goa", "without imputation") == [] and len(at("Andhra Pradesh", "without imputation")) == 30
    assert at("Goa", "with imputation")                         # its other rows add up: kept
    assert any("not stored: 2022-23, Goa, rural, without imputation: MoSPI's rows repeat Andhra Pradesh's" in n
               for n in notes["mpceitem_augjuly"])
    # a copy nobody has named stops the build
    unnamed = Dataset({**DATASETS["hces"].data, "source": {**DATASETS["hces"].source, "copies": []}})
    with pytest.raises(StoreError, match="two groups publish the same figures throughout"):
        built(unnamed)
    # with and without imputation alike (nothing imputed) is no copy: a measure's values may agree
    plain = generic.Generic(DATASETS["hces"])
    rows = [{"aug_july": "2023-24", "imputation": m, "state": "x", "item_category": str(i), "value": float(i)}
            for m in ("without imputation", "with imputation") for i in range(6)]
    assert plain.copied("t", rows, ["aug_july", "imputation", "state", "item_category"]) == []


def test_a_named_copy_mospi_has_corrected_is_kept_and_said():
    rows = copy.deepcopy(RAW)
    rows["I3"] = [{**r, "value": str(float(r["value"]) + 1)} if r["state"] == "Goa" and r["year"] == "2022-23"
                  and r["sector"] == "Rural" and r["imputation_type"] == "Without Imputation" and r["value"] != "-" else r
                  for r in rows["I3"]]
    tables, _, log = built(raw=rows)
    item = next(t for t in tables if t.name == "mpceitem_augjuly")
    assert [r for r in item.rows if r["state"] == "Goa" and r["aug_july"] == "2022-23" and r["imputation"] == "without imputation"]
    assert any("no longer repeats Andhra Pradesh's figures" in line for line in log)


def test_what_the_description_doesnt_say_stops_the_build():
    for change, said in (({"extra_breakdown": "x"}, "columns the description doesn't name: extra_breakdown"),
                         ({"unit": "Kg."}, "rows in 'Kg.', not '₹'"),
                         ({"value": "n/a"}, "a figure that is no number nor a blank"),
                         ({"year": "2023"}, "a year written '2023', not as a August-July year")):
        rows = copy.deepcopy(RAW)
        rows["I1"][0] = {**rows["I1"][0], **change}
        with pytest.raises(StoreError, match=said):
            built(raw=rows)
    # a row giving a breakdown its indicator's table doesn't hold
    rows = copy.deepcopy(RAW)
    rows["I1"][0] = {**rows["I1"][0], "cereal": "Rice"}
    with pytest.raises(StoreError, match="a row giving cereal"):
        built(raw=rows)
    # blanks ("-") aren't stored, and the card counts them
    _, _, _ = built()
    assert "MoSPI leaves blank ('-'): not published, not stored" in next(
        n for t in built()[0] if t.name == "mpcesocial_augjuly" for n in t.notes if "blank" in n)


def test_a_profile_of_rural_and_urban_gives_its_own_breakdown_at_each(both):
    text = next(p for n, p in both.profiles.items() if n.startswith("MPCEHOUSEHOLD_"))
    assert "by sector (all households): rural ₹4,122, urban ₹6,996" in text
    assert "by household_type (All India), sector = rural: Self employed in agriculture ₹4,033" in text
    assert "by household_type (All India), sector = urban: Self employed ₹6,595" in text
    # the gap between rural and urban is said once, not at each of them
    assert text.count("The gap urban minus rural") == 1
    share = next(p for n, p in both.profiles.items() if n.startswith("ITEMSHARE_"))
    assert "spent_on adding to 100, sector = rural: Non-Food Total 52.96%, Food Total 47.04%" in share
    # correlations across states taken at rural, and at urban: never a state's two figures as one point
    from stats_desk.release.build import _pins
    assert _pins(both.tables["mpce_augjuly"]) == [{"sector": "rural"}, {"sector": "urban"}]
    assert _pins(both.tables["mpceitem_augjuly"], skip="sector") == [{"item_category": c} for c in
                                                                    both.tables["mpceitem_augjuly"].values["item_category"]]
    assert _pins(both.tables["ur_annual"]) == [{}]


def test_the_daily_check_fetches_a_download_whose_count_changed():
    import asyncio
    from pathlib import Path

    from stats_desk.release.update import Raw

    class Counts:
        """MoSPI as the check asks it: a count of rows; indicator 9 has a new survey year."""
        async def count(self, dataset, filters):
            return len(RAW[f"I{filters['indicator_code']}"]) + (148 if filters["indicator_code"] == "9" else 0)

    raw = Raw(Path("."), rows=dict(RAW))
    jobs = asyncio.run(source("hces").check(Counts(), raw))
    assert [(j.name, j.filters) for j in jobs] == [("I9", {"indicator_code": "9"})]
    assert jobs[0].why == f"I9: MoSPI has {len(RAW['I9']) + 148:,} rows, we keep {len(RAW['I9']):,}"
