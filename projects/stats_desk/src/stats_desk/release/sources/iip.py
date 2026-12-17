"""IIP's source: MoSPI's index of industrial production (data/raw/iip) as clean tables, one per
figure, base and frequency. Only what is IIP's own is here; storing them and their cards are every
dataset's (release/store.py).

  iip_monthly, iip_fy                  the index, 2022-23 = 100 (April 2023 on), monthly and in
                                       April-March years
  iipgrowth_monthly, iipgrowth_fy      its growth rate, % on the same month (or year) a year earlier
  iip2011_*, iipgrowth2011_*           the 2011-12 base (April 2012 to March 2026)

Cleaning, each from what the rows showed (probed 2026-12-02, scratchpad phase5/iip_wpi):
  - a row's `type` says which split it is: Sectoral rows give `branch` (MoSPI's category) and
    `sub_branch` (sub_category; empty: the branch's own total), Use-based rows `use_category`,
    the General row the whole index; the other split's field is at its total ("General")
  - each row's two figures, index and growth_rate, go to their own tables; a row without one
    isn't stored, and two copies of one row that disagree stop the build
"""

import json
import math
from datetime import date
from pathlib import Path

from ...analysis.periods import FINANCIAL, MONTH_NAMES as MONTHS
from ...datasets import CATALOG, DATASETS
from ..store import StoreError, Table
from ..update import Job, Raw

IIP = DATASETS["iip"]
MCP = IIP.source["mcp"]
FREQUENCY = IIP.source["frequencies"]               # monthly -> "Monthly", fy -> "Annually"
TYPES = IIP.source["types"]                         # MoSPI's row type -> the field its category is
FIGURE = {"iip": "index", "iipgrowth": "growth_rate", "iip2011": "index", "iipgrowth2011": "growth_rate"}
SPLITS = ("branch", "sub_branch", "use_category")


def name_of(base, kind) -> str:
    """A download's name: "b2022_monthly"."""
    return f"b{base[:4]}_{kind}"


def job(base, kind, why="") -> Job:
    return Job(name_of(base, kind), {"base_year": base, "frequency": FREQUENCY[kind], "type": "All"},
               f"IIP {base} base, {kind}", why)


def _bases() -> list:
    return list(dict.fromkeys(i["base"] for i in IIP.indicators.values()))


async def jobs(mospi) -> list[Job]:
    """A first download: each base, monthly and in April-March years (every year in one request:
    1,849 rows for the 2022-23 base's months, 5,544 for the 2011-12 base's)."""
    return [job(base, kind) for base in _bases() for kind in FREQUENCY]


# MoSPI revises a month's index in place (a quick estimate, then its revisions), so the newest
# base's monthly rows are compared, not counted; the 2011-12 base ended in March 2026
NEWEST = "2022-23"


async def check(mospi, raw: Raw) -> list[Job]:
    """What is new at MoSPI since data/raw/iip: the newest base's monthly rows, compared row for
    row with what we keep (one download of ~20 pages). A change fetches both of that base's
    downloads (a new month, or a revision; its April-March year moves with it)."""
    name = name_of(NEWEST, "monthly")
    if name not in raw.rows:
        return []
    now = await mospi.data(MCP, job(NEWEST, "monthly").filters)
    if _fingerprint(now) == _fingerprint(raw.rows[name]):
        return []
    why = f"{name}: MoSPI's rows changed (a new month or a revision)"
    return [job(NEWEST, kind, why) for kind in FREQUENCY]


def _fingerprint(rows) -> set:
    return {json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows}


def _number(text):
    """A figure, or None for a blank (MoSPI writes "nan" for one in national accounts)."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _split(raw) -> dict:
    """A row's split: its category in the field its type names, the rest at their totals."""
    kind = raw.get("type")
    if kind not in TYPES:
        raise StoreError(f"an IIP row of a type the description doesn't name ({kind!r}): {raw}")
    out = {f: CATALOG.totals[f] for f in SPLITS}
    category, sub = str(raw.get("category") or "").strip(), str(raw.get("sub_category") or "").strip()
    field = TYPES[kind]
    if not field:
        if category != "General" or sub:
            raise StoreError(f"a General IIP row naming a category: {raw}")
        return out
    out[field] = category
    if sub:
        if field != "branch":
            raise StoreError(f"a {kind} IIP row with a sub-category: {raw}")
        out["sub_branch"] = sub
    return out


def clean(raw_rows, key, kind) -> list:
    """The clean rows of one indicator's table of a kind (monthly or fy)."""
    columns = IIP.tables[kind]["columns"]
    seen = {}
    for raw in raw_rows:
        value = _number(raw.get(FIGURE[key]))
        if value is None:
            continue
        if kind == "monthly":
            year, month = int(raw["year"]), MONTHS[raw["month"]]
            when = {"year": year, "month": month, "period": date(year, month, 1)}
        else:
            fy = FINANCIAL.normal(raw.get("year"))
            if not FINANCIAL.fits(fy):
                raise StoreError(f"an IIP April-March year written {raw.get('year')!r}")
            when = {"fy": fy}
        row = {**when, **_split(raw)}
        k = tuple(row[c] for c in columns)
        if k in seen and abs(seen[k] - value) > 1e-9:
            raise StoreError(f"two published copies of {dict(zip(columns, k))} disagree ({seen[k]} and {value})")
        seen[k] = value
    return [{**dict(zip(columns, k)), "value": v} for k, v in seen.items()]


def read_raw(folder: Path) -> dict:
    """{(base, kind): rows} from the downloads."""
    raw = Raw.read(folder)
    kinds = {v: k for k, v in FREQUENCY.items()}
    return {(f["base_year"], kinds[f["frequency"]]): raw.rows[name] for name, f in raw.filters.items()}


def tables(raw: dict, slice_=False) -> list[Table]:
    """{(base, kind): rows} -> the eight tables. `slice_`: only those whose downloads are there."""
    out = []
    for key, i in IIP.indicators.items():
        for kind in i["tables"]:
            rows = raw.get((i["base"], kind))
            if rows is None and slice_:
                continue
            if rows is None:
                raise StoreError(f"{key}_{kind}: no download of IIP's {i['base']} base ({kind}); "
                                 "run release.py fetch --dataset iip")
            title = i["name"] + (", monthly" if kind == "monthly" else ", April-March years")
            notes = [f"{i['base']} base: MoSPI's list of industries and weights of that base"]
            out.append(Table(f"{key}_{kind}", title, IIP.tables[kind]["columns"], clean(rows, key, kind), notes))
    return out


def build(raw: Path):
    from . import Built
    stored = tables(read_raw(raw))
    return Built(stored, log=[f"{len(stored)} tables"])
