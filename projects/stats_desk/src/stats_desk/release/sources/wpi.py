"""WPI's source: MoSPI's wholesale price index (data/raw/wpi) as clean tables, one per figure and
base. Only what is WPI's own is here; storing them and their cards are every dataset's
(release/store.py).

  wpi_monthly                  the index, 2022-23 = 100: April 2023 on
  wpiinflation_monthly         inflation worked out from it: % on the same month a year earlier
  wpi2011_monthly, wpiinflation2011_monthly    the 2011-12 base: April 2012 to April 2026

Cleaning, each from what the rows showed (probed 2026-12-02, scratchpad phase5/iip_wpi):
  - the 2011-12 base's level names (majorgroup, subgroup, sub_subgroup) as the 2022-23 base's,
    and the levels as our fields (`levels`: MoSPI's group and item are commodity_group and
    commodity, CPI having its own group and item); an empty level as "all", so a commodity right
    under its sub-group has sub_sub_group "all" (most do)
  - the whole index spelt one way ("Wholesale price index" on the 2011-12 base), and the Food Index
  - a commodity with no index in a month (seasonal fruit and vegetables) not stored, counted on the card
  - inflation: (index / the same month's a year earlier - 1) x 100, to two decimals, where both
    are published. MoSPI publishes none; the official rate is worked out the same way
"""

import math
from datetime import date
from pathlib import Path

from ...analysis.periods import MONTH_NAMES as MONTHS
from ...datasets import CATALOG, DATASETS
from ..store import StoreError, Table
from ..update import Job, Raw

WPI = DATASETS["wpi"]
MCP = WPI.source["mcp"]
RENAME = WPI.source["columns"]                      # the 2011-12 base's level names -> the 2022-23 base's
LEVELS = WPI.source["levels"]                       # MoSPI's level -> our field
CONFORM = WPI.source["conform"]
COLUMNS = WPI.tables["monthly"]["columns"]
FIELDS = [c for c in COLUMNS if c not in ("year", "month", "period")]
KNOWN = {"base_year", "year", "month", "index_value", *RENAME, *LEVELS}
INDEX = {"2022-23": "wpi", "2011-12": "wpi2011"}            # each base's index, and its inflation:
INFLATION = {"wpi": "wpiinflation", "wpi2011": "wpiinflation2011"}
FIRST = {"2022-23": 2023, "2011-12": 2012}                 # the calendar year each base starts in
NEWEST = "2022-23"


def name_of(base, year) -> str:
    """A download's name: "b2022_2025"."""
    return f"b{base[:4]}_{year}"


def job(base, year, why="") -> Job:
    return Job(name_of(base, year), {"base_year": base, "year": str(year)}, f"WPI {base} base, {year}", why)


async def jobs(mospi) -> list[Job]:
    """A first download: each base, a calendar year a request (13,644 rows a year on the 2022-23
    base, every commodity; 10,428 on the 2011-12 base), from its first year to the newest MoSPI has."""
    out = []
    for base, first in FIRST.items():
        year = first
        while await mospi.count(MCP, job(base, year).filters):
            out.append(job(base, year))
            year += 1
    return out


async def check(mospi, raw: Raw) -> list[Job]:
    """What is new at MoSPI since data/raw/wpi, in two small requests whatever the answer: how many
    rows the newest base's latest year has now (more than we keep: a new month), and whether the
    year after it has any. Either fetches that year again and the one before: MoSPI revises a
    month's index two months on, with a new month, and January's revises November's. The 2011-12
    base ended in April 2026."""
    years = sorted(int(n.rsplit("_", 1)[1]) for n in raw.rows if n.startswith(name_of(NEWEST, "")))
    if not years:
        return []
    latest = years[-1]
    have, now = len(raw.rows[name_of(NEWEST, latest)]), await mospi.count(MCP, job(NEWEST, latest).filters)
    new = []
    if now > have:
        new.append(latest)
    if await mospi.count(MCP, job(NEWEST, latest + 1).filters):
        new.append(latest + 1)
    if not new:
        return []
    why = f"{latest}: {now - have} more rows than we keep (a new month)" if now > have else f"new year {latest + 1}"
    return [job(NEWEST, y, why) for y in sorted({*new, max(new) - 1}) if y >= FIRST[NEWEST]]


def _number(text):
    """A figure, or None for a blank (MoSPI writes "nan" for one in national accounts)."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _row(raw) -> dict:
    unknown = set(raw) - KNOWN
    if unknown:
        raise StoreError(f"a WPI row with columns the description doesn't name ({', '.join(sorted(unknown))}): {raw}")
    year, month = int(raw["year"]), MONTHS[raw["month"]]
    row = {"year": year, "month": month, "period": date(year, month, 1)}
    named = {RENAME.get(k, k): v for k, v in raw.items()}
    for level, field in LEVELS.items():
        value = str(named.get(level) or "").strip()
        row[field] = CONFORM.get(field, {}).get(value, value) if value else CATALOG.totals[field]
    return row


def clean(raw_rows) -> tuple[list, int]:
    """(clean index rows, how many rows had no index) for one base's downloads."""
    seen, blank = {}, 0
    for raw in raw_rows:
        value = _number(raw.get("index_value"))
        if value is None:
            blank += 1
            continue
        row = _row(raw)
        k = tuple(row[c] for c in COLUMNS)
        if k in seen and abs(seen[k] - value) > 1e-9:
            raise StoreError(f"two published copies of {dict(zip(COLUMNS, k))} disagree ({seen[k]} and {value})")
        seen[k] = value
    return [{**dict(zip(COLUMNS, k)), "value": v} for k, v in seen.items()], blank


def inflation(rows) -> list:
    """Each figure's % change on the same month a year earlier, where both months are published."""
    index = {(r["year"], r["month"], *(r[f] for f in FIELDS)): r["value"] for r in rows}
    out = []
    for r in rows:
        before = index.get((r["year"] - 1, r["month"], *(r[f] for f in FIELDS)))
        if before:
            out.append({**r, "value": round((r["value"] / before - 1) * 100, 2)})
    return out


def read_raw(folder: Path) -> dict:
    """{base: raw rows} from the downloads."""
    raw = Raw.read(folder)
    out = {}
    for name, f in raw.filters.items():
        out.setdefault(f["base_year"], []).extend(raw.rows[name])
    return out


def tables(raw: dict) -> tuple[list[Table], dict]:
    """{base: raw rows} -> (the four tables, {table: [line its profile must say]})."""
    out, notes = [], {}
    for base, rows in raw.items():
        if base not in INDEX:
            raise StoreError(f"a WPI download of a base the description doesn't hold: {base}")
        index, blank = clean(rows)
        key = INDEX[base]
        said = [f"{base} base: MoSPI's list of commodities and weights of that base"]
        if blank:
            said.append(f"{blank:,} commodity-months with no index published (seasonal fruit and vegetables "
                        "out of season): not stored")
        out.append(Table(f"{key}_monthly", WPI.indicators[key]["name"] + ", monthly", COLUMNS, index, said))
        rate = INFLATION[key]
        own = WPI.indicators[rate]["note"]
        out.append(Table(f"{rate}_monthly", WPI.indicators[rate]["name"] + ", monthly", COLUMNS, inflation(index),
                         [*said, own]))
        notes[f"{rate}_monthly"] = [own]
    return out, notes


def build(raw: Path):
    from . import Built
    stored, notes = tables(read_raw(raw))
    return Built(stored, notes=notes, log=[f"{len(stored)} tables"])
