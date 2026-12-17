"""The importer (release/importer.py): a description drafted from a probe of MoSPI, checked fact
by fact against the two written by hand from the same probes, IIP and WPI (fixtures/probe_*.json:
MoSPI's listing, indicators and metadata, and one whole period of rows per base and frequency).

The drafter's rules were written while reading these two: matching them shows it does what they
needed, not that it generalises. A dataset drafted before it is described by hand is that test."""

import json
import tomllib
from pathlib import Path

import pytest

from stats_desk.datasets import DATASETS
from stats_desk.release import importer

FIXTURES = Path(__file__).parent / "fixtures"


def probe(key):
    return json.loads((FIXTURES / f"probe_{key}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module", params=["iip", "wpi"])
def drafted(request):
    return request.param, importer.draft(probe(request.param))


def test_every_structural_fact_is_the_hand_written_ones(drafted):
    key, d = drafted
    differ = [(fact, mine, theirs) for fact, same, mine, theirs in importer.compare(d, DATASETS[key]) if same is False]
    assert differ == [], differ


def test_the_draft_file_loads_as_the_draft(drafted):
    _, d = drafted
    assert tomllib.loads(importer.to_toml(d)) == d.description


def test_what_a_person_must_decide_is_said(drafted):
    key, d = drafted
    said = "\n".join(d.review)
    assert "bases listed but not sampled: 2004-05, 1993-94" in said
    if key == "iip":
        assert "`type` says which split a row is (Sectoral, Use-based category; General the whole)" in said
        assert "'Electricity' looks like a grouping of Non-Renewable Electricity, Renewable Electricity" in said
    else:
        assert "field 'group' is cpi's" in said and "field 'item' is cpi's" in said
        assert "an index with no rate beside it" in said
        assert "5 sampled rows have no index_value" in said
        assert "'Food Index' has nothing under it" in said
        assert "grouping" not in said            # no false groupings among 953 commodities


def test_a_bases_parameters_leaving_out_a_base_it_serves():
    # IIP's api_params list 2011-12, 2004-05, 1993-94; its indicator list names 2022-23 too
    d = importer.draft(probe("iip"))
    assert d.facts["bases"] == ["2022-23", "2011-12", "2004-05", "1993-94"]
    assert d.description["indicators"]["iip"]["base"] == "2022-23"
    assert d.description["indicators"]["iip2011"]["same_as"] == "iip"


# ---- datasets of indicator codes: NAS and PLFS against their hand-written descriptions, and HCES,
# drafted before anyone described it (fixtures/probe_{nas,plfs,hces}.json: live probes, each sample
# trimmed to rows keeping every value of every column; each drafts as its full probe did)

def test_indicators_are_found_however_mospi_lists_them():
    plain = {"data": [{"indicator_code": 1, "description": "MPCE", "definition": "spending a head"}]}
    nested = {"data": {"indicator": [{"indicator_code": 5, "name": "GDP"}], "base_year": [{"base_year": "2022-23"}]}}
    grouped = {"indicators_by_frequency": {"frequency_code_1_Annual": [{"indicator_code": 3, "description": "UR"}],
                                           "frequency_code_3_Monthly": [{"indicator_code": 3, "description": "UR"}]}}
    assert importer.coded(plain) == [{"code": 1, "name": "MPCE", "definition": "spending a head", "filters": {}}]
    assert importer.coded(nested)[0]["name"] == "GDP"
    assert [i["filters"] for i in importer.coded(grouped)] == [{"frequency_code": "1"}, {"frequency_code": "3"}]
    assert importer.coded({"data": [{"label": "2022-23"}]}) == []          # WPI: bases, not indicators


def test_units_from_the_rows_or_the_indicators_name():
    assert importer._unit({"₹ Crore"}, "GDP") == ("₹ crore", None)
    assert importer._unit({"₹ Lakh"}, "taxes")[0] == "₹ crore" and "÷ 100" in importer._unit({"₹ Lakh"}, "")[1]
    assert importer._unit({"-"}, "Gini Coefficient") == ("", None)
    assert importer._unit(set(), "LFPR (Labour Force Participation Rate, in per cent)") == ("%", None)
    assert importer._unit(set(), "Average salary earnings (Rs.)") == ("₹", None)
    assert importer._unit({"Kg."}, "quantity") == ("kg", None)
    assert importer._unit({"Tonnes"}, "quantity")[0] == importer.REVIEW          # one the desk can't write yet


def facts(key):
    d = importer.draft(probe(key))
    return d, importer.compare_coded(d, DATASETS[key])


def test_national_accounts_every_fact_as_written_by_hand():
    d, rows = facts("nas")
    assert [r for r in rows if r[1] is not True] == []
    assert len(rows) == 137                       # (base filter and figures: the same, none)
    said = "\n".join(d.review)
    assert "prices: figures constant, current on one row: a measure" in said
    assert "constant_price blank in every row: published for the other measure only -- indicators 18, 19, 20" in said
    assert "₹ lakh: store in ₹ crore (÷ 100)" in said and "state: no total among its 34 values" in said


def test_plfs_as_written_by_hand_but_what_mospi_lists_and_publishes_beyond_it():
    d, rows = facts("plfs")
    differ = [r[0] for r in rows if r[1] is False]
    more = [r[0] for r in rows if r[1] == importer.MORE]
    # code 5 isn't in MoSPI's list of indicators: only its notes name it, and the draft says so
    assert differ == ["codes"]
    assert "MoSPI's notes name indicators its list leaves out: 5 (Employment conditions)" in "\n".join(d.review)
    # MoSPI's quarterly bulletin and NIC detail, not taken by hand (a choice)
    assert more == ["code 1: kinds of table", "code 2: kinds of table", "code 3: kinds of table",
                    "code 4: kinds of table", "code 4: fields"]
    # agricultural years and the quarters inside them found by asking for each year type
    assert set(d.description["indicators"]["plfs6frequencycode1"]["tables"]) == {"annual", "quarterly"}
    assert "julyjune" in d.description["indicators"]["plfs3frequencycode1"]["tables"]


def test_a_dataset_drafted_before_anyone_described_it():
    d = importer.draft(probe("hces"))
    ind = d.description["indicators"]
    assert sorted(ind) == [f"hces{i}" for i in range(1, 10)]
    assert {k: i["unit"] for k, i in ind.items()} == {"hces1": "₹", "hces2": "₹", "hces3": "₹", "hces4": "%",
                                                     "hces5": "kg", "hces6": "₹", "hces7": "₹", "hces8": "₹", "hces9": ""}
    # imputation, one value in the fractile table, kept: it is a field of the other indicators
    assert ind["hces2"]["fields"] == ["state", "sector", "mpce_fractile_classes", "imputation_type"]
    assert ind["hces4"]["rounding"] == 0.005 and d.description["source"]["rounding"] == 0.5
    said = "\n".join(d.review)
    # what it can't tell, said: no rural + urban figure, an imputation setting, the survey year's months
    assert "sector: no total among its 2 values (Rural, Urban...)" in said
    assert "imputation_type: no total among its 2 values" in said
    assert "years written like '2023-24', their months not said: read as April-March -- check" in said
    assert tomllib.loads(importer.to_toml(d)) == d.description


def test_the_categories_a_holds_line_should_name_are_listed_beside_it():
    # the tick-box calls read `holds` only: a long field by its subtotals, a short one whole, states not
    said = next(r for r in importer.draft(probe("hces")).review if r.startswith("holds"))
    assert "item_category: Food Total, Non-Food Total (and 29 more)" in said and "cereal: Coarse Grains, Other Cereals, Rice, Wheat" in said
    assert "Andhra Pradesh" not in said
    wpi = next(r for r in importer.draft(probe("wpi")).review if r.startswith("holds"))
    assert wpi.endswith("major_group: Food Index, Fuel & Power, Manufactured Products, Primary Articles")


def test_the_cold_draft_against_hces_as_reviewed():
    # HCES was described from this draft (datasets/hces.toml): every structural fact the same but
    # the one it flagged -- its survey years run August to July, said nowhere in MoSPI's rows
    d, rows = facts("hces")
    differ = [r[0] for r in rows if r[1] is not True]
    assert differ == [f"code {c}: kinds of table" for c in range(1, 10)]
    assert {tuple(r[2]) for r in rows if r[1] is False} == {("fy",)} and len(rows) == 41


def test_a_field_name_another_dataset_has_is_drafted_apart():
    d = importer.draft(probe("wpi"))
    dims = d.description["dimensions"]
    assert "group" not in dims and dims["sub_group"]["within"] == "wpi_group"
    # without CPI beside it, MoSPI's names stand
    alone = importer.draft(probe("wpi"), others=[])
    assert "group" in alone.description["dimensions"] and "levels" not in alone.description["source"]


def test_the_cold_draft_against_cpialrl_as_reviewed():
    # CPIALRL (probed 2026-12-06) was described from its draft: a grid of figures (an index and its
    # inflation, for agricultural and rural labourers), its general index and groups in two codes,
    # two bases asked as base_year_code, the older's months written in July-June years, and
    # Delhi's agricultural labourers' index 0 -- each drafted or flagged, every fact as reviewed
    d, rows = facts("cpialrl")
    assert [r for r in rows if r[1] is not True] == [] and len(rows) == 15
    src = d.description["source"]
    assert src["base_filter"] == "base_year_code"
    assert src["figures"]["inflation_rl"] == {"figure": "inflation", importer.GRID_FIELD: "rl"}
    ind = d.description["indicators"]
    assert {k: (i["code"], i["figure"], i.get("base"), i["unit"], i.get("months_in")) for k, i in ind.items()} == {
        "cpialrl1index": ([1, 2], "index", "2019", "", None),
        "cpialrl1inflation": ([1, 2], "inflation", "2019", "%", None),
        "cpialrl1index1986": ([1, 2], "index", "1986-1987", "", "julyjune")}
    assert ind["cpialrl1index1986"]["same_as"] == "cpialrl1index"
    assert d.description["dimensions"]["group"] == {"total": "general index", "empty_is_total": True}
    said = "\n".join(d.review)
    assert "index_al is 0 in every row of state Delhi: MoSPI's blank? (zero_is_blank" in said
    assert "inflation not published on the 1986-1987 base" in said
    assert "blank in every row: published for the other measure only" not in said
    assert tomllib.loads(importer.to_toml(d)) == d.description
