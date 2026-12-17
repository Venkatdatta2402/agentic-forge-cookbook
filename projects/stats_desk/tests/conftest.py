import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
os.environ["STATS_DESK_LANGFUSE"] = "off"       # the project's .env has real keys: tests send nothing

from stats_desk.analysis.data import Release  # noqa: E402
from stats_desk.config import Limits  # noqa: E402
from stats_desk.core import llm  # noqa: E402
from stats_desk.core.governor import Governor  # noqa: E402
from stats_desk.datasets import DATASETS  # noqa: E402
from stats_desk.release.build import build_profiles  # noqa: E402
from stats_desk.release.sources import plfs as plfs_source  # noqa: E402
from stats_desk.release.store import add_profiles, write  # noqa: E402

# real PLFS unemployment rows: a trimmed copy of the 2025 and 2024 annual tables
REAL = json.loads((Path(__file__).parent / "fixtures" / "plfs_ur_annual_trimmed.json").read_text(encoding="utf-8"))
# a small made-up monthly table: a gap in 2025 (July-December) and 2026 (March), like MoSPI's
MONTHLY = {("2025", "April"): 5.1, ("2025", "May"): 5.6, ("2025", "June"): 5.0,
           ("2026", "January"): 5.0, ("2026", "February"): 5.1, ("2026", "April"): 5.2}


def monthly_rows():
    return [{"year": y, "month": m, "AgeGroup": "15 years and above", "gender": g, "sector": "rural + urban",
             "value": str(round(v + d, 1))} for (y, m), v in MONTHLY.items()
            for g, d in (("person", 0), ("female", 0.4), ("male", -0.2))]


@pytest.fixture(scope="session")
def release_path(tmp_path_factory):
    """A release file built from the real rows, a stand-in second indicator (for the WPR rule)
    and the made-up monthly table."""
    path = tmp_path_factory.mktemp("release") / "plfs.duckdb"
    rows = REAL["2025"] + REAL["2024"]
    # any order-reversing change keeps every total between its parts
    wpr = [{**r, "value": str(round(100 - float(r["value"]), 1))} for r in rows]
    tables = plfs_source.tables(
        annual={"ur_annual": ("unemployment rate (UR), annual", rows),
                "wpr_annual": ("worker population ratio (WPR), annual", wpr)},
        monthly={"ur_monthly": ("unemployment rate (UR), monthly", monthly_rows(), "CWS", "test")},
        unstated_age="15 years and above")
    write(path, DATASETS["plfs"], tables)
    release = Release(path)
    profiles = build_profiles(release, plfs_source.profile_notes(tables, "15 years and above"))
    release.close()
    add_profiles(path, profiles)
    return path


@pytest.fixture(scope="session")
def release(release_path):
    r = Release(release_path)
    yield r
    r.close()


# real CPI rows: a slice of every download (data/raw/cpi), All India for September and October
# 2026 (and 2025: index only) on the general index and food, down to onion, tomato and rice
CPI_RAW = json.loads((Path(__file__).parent / "fixtures" / "cpi_trimmed.json").read_text(encoding="utf-8"))
# real national accounts rows: GDP and its growth on both bases (annual, quarterly, back series
# from 2005-06), GVA by industry on the 2022-23 base, GSDP and per-head NSDP for six states
NAS_RAW = json.loads((Path(__file__).parent / "fixtures" / "nas_slice.json").read_text(encoding="utf-8"))
# real industrial production rows: both bases' April-March years, and their months from mid-2025
IIP_RAW = json.loads((Path(__file__).parent / "fixtures" / "iip_slice.json").read_text(encoding="utf-8"))
# real wholesale price rows: September and October 2025-26 (2022-23 base), March and April
# 2025-26 (2011-12 base); every major group and group, and food articles down to the commodity
WPI_RAW = json.loads((Path(__file__).parent / "fixtures" / "wpi_slice.json").read_text(encoding="utf-8"))
# real household consumption rows: every download (both survey years, rural and urban, with and
# without imputation), All India and four states: Goa and Andhra Pradesh (MoSPI's copied 2022-23
# rural item spending: Goa's repeats Andhra Pradesh's), Sikkim (the highest spending), Ladakh (blanks)
HCES_RAW = json.loads((Path(__file__).parent / "fixtures" / "hces_slice.json").read_text(encoding="utf-8"))
# real labourers' price rows: All India, Odisha, Punjab, Delhi (its agricultural labourers' index
# 0.00, not published; its rural labourers' general inflation "0" June-October 2025, named not
# published) and Goa (2019 base only), June-October 2025 and September-October 2026; on the
# 1986-87 base, five months of 2019-20 and 2024-25 (July-June years), and Assam September 2021 to
# January 2022 (its agricultural labourers' October-December figures named not published)
CPIALRL_RAW = json.loads((Path(__file__).parent / "fixtures" / "cpialrl_slice.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def releases_path(tmp_path_factory, release_path):
    """A release folder as the server reads it: the PLFS test file and a CPI one built from the
    slice, with its profiles."""
    import shutil
    from stats_desk.release.sources import cpi
    folder = tmp_path_factory.mktemp("releases")
    shutil.copy(release_path, folder / "plfs.duckdb")
    path = folder / "cpi.duckdb"
    raw = {"2024": CPI_RAW["all_india"] + CPI_RAW["general_states"] + CPI_RAW["back_general"],
           "2012": CPI_RAW["b2012_states"] + CPI_RAW["b2012_all_india"]}
    # its states and sectors checked against the PLFS file beside it, as the build does. Not its
    # totals: a slice keeps 5 of 36 states and a few items per class, so All India or a class can
    # lie outside the parts kept (it lies inside them all in the full download, checked on every
    # build; the check itself: test_profile.py)
    from stats_desk.release import store
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(store, "check_totals", lambda dataset, t: "")
        write(path, DATASETS["cpi"], cpi.tables(raw), reference=folder / "plfs.duckdb")
    r = Release(path)
    profiles = build_profiles(r)
    r.close()
    add_profiles(path, profiles)
    # national accounts: a slice of the downloads (fixtures/nas_slice.json), its totals checked
    from stats_desk.release.sources import nas
    raw = {(int(d["filters"]["indicator_code"]), d["filters"]["base_year"], d["filters"]["series"],
            "fy" if d["filters"]["frequency_code"] == "Annually" else "quarterly"): d["rows"] for d in NAS_RAW.values()}
    stored, notes = nas.tables(raw, slice_=True)
    path = folder / "nas.duckdb"
    write(path, DATASETS["nas"], stored, reference=folder / "plfs.duckdb")
    r = Release(path)
    profiles = build_profiles(r, notes)
    r.close()
    add_profiles(path, profiles)
    # industrial production: every row from mid-2025 (fixtures/iip_slice.json), its totals checked
    from stats_desk.release.sources import iip
    raw = {(d["filters"]["base_year"], "monthly" if d["filters"]["frequency"] == "Monthly" else "fy"): d["rows"]
           for d in IIP_RAW.values()}
    path = folder / "iip.duckdb"
    write(path, DATASETS["iip"], iip.tables(raw))
    r = Release(path)
    profiles = build_profiles(r)
    r.close()
    add_profiles(path, profiles)
    # wholesale prices: two months of two years on each base, the major groups, groups and the
    # whole food articles subtree (fixtures/wpi_slice.json), its totals checked
    from stats_desk.release.sources import wpi
    raw = {}
    for d in WPI_RAW.values():
        raw.setdefault(d["filters"]["base_year"], []).extend(d["rows"])
    stored, notes = wpi.tables(raw)
    path = folder / "wpi.duckdb"
    write(path, DATASETS["wpi"], stored)
    r = Release(path)
    profiles = build_profiles(r, notes)
    r.close()
    add_profiles(path, profiles)
    # household consumption: no source module, built from its description by the generic source
    # (fixtures/hces_slice.json), its shares, sums, copies and every total but the states' checked
    # (four states needn't bracket All India; all 36 do, checked on every build)
    from stats_desk.release.sources import source
    stored, notes, _ = source("hces").tables({name: d["rows"] for name, d in HCES_RAW.items()})
    path = folder / "hces.duckdb"
    checked = store.totals_problems

    def all_but_states(cells, *args, **kwargs):
        cells.totals = {f: v for f, v in cells.totals.items() if f != "state"}
        return checked(cells, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(store, "totals_problems", all_but_states)
        write(path, DATASETS["hces"], stored, reference=folder / "plfs.duckdb")
    r = Release(path)
    profiles = build_profiles(r, notes)
    r.close()
    add_profiles(path, profiles)
    # prices for farm and rural labourers: also built by the generic source (fixtures/
    # cpialrl_slice.json), its groups' totals checked, not the states'
    stored, notes, _ = source("cpialrl").tables({name: d["rows"] for name, d in CPIALRL_RAW.items()})
    path = folder / "cpialrl.duckdb"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(store, "totals_problems", all_but_states)
        write(path, DATASETS["cpialrl"], stored, reference=folder / "plfs.duckdb")
    r = Release(path)
    profiles = build_profiles(r, notes)
    r.close()
    add_profiles(path, profiles)
    return folder


@pytest.fixture(scope="session")
def both(releases_path):
    r = Release(releases_path)
    yield r
    r.close()

@pytest.fixture
def model():
    """Install a scripted model and a fresh governor for one test; restore both afterwards."""
    from stubs import Scripted

    scripted = Scripted()
    previous = llm.set_backend(scripted)
    previous_gov = llm.set_governor(Governor(limits={}))
    yield scripted
    llm.set_backend(previous)
    llm.set_governor(previous_gov)


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def small_limits():
    return Limits(tpm=1000, tpd=3000, per_request=800)
