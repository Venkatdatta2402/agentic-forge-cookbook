"""PLFS's source: its downloaded rows (data/raw/plfs) as clean tables. Only what is PLFS's own is
here; storing them, their cards and the release line are every dataset's (release/store.py).

Cleaning, each step from a rule verified on the data (release/cells.py has the evidence):
  - readable column names (datasets/plfs.toml [source] columns): state, gender, sector, age,
    education, religion, social, measure, value
  - empty religion/social/education -> 'all' (empty and 'all' carried the same value 18 of 18)
  - empty age -> the band the empty-age tables cover, worked out from their totals
    (`unstated_age_band`)
  - the same total published in several tables (the 3.1% headline appeared three times) becomes
    one row; two copies that disagree stop the build
  - annual 'PLFS 2025' -> year 2025; monthly gets year, month and a period date; a July-June
    year stays as MoSPI writes it, "2023-24"
  - the monthly series' measure, which MoSPI doesn't say, worked out from the numbers
    (`infer_monthly_measure`)
"""

import re
from datetime import date
from pathlib import Path

from ...analysis.data import MEASURES
from ...analysis.periods import JULY_JUNE, TIME
from ...analysis.periods import MONTH_NAMES as MONTHS
from ...datasets import DATASETS
from ..cells import Cells, guard
from ..store import StoreError, Table
from ..update import Job, Raw, newer, year_order

PLFS = DATASETS["plfs"]
MCP_NAME = PLFS.source["mcp"]                       # the dataset's name at MoSPI
ANNUAL, MONTHLY = PLFS.source["frequencies"]["annual"], PLFS.source["frequencies"]["monthly"]
# MoSPI's year type for July-June years: asked of its annual frequency with this filter
JULY_JUNE_TYPE = PLFS.source["year_types"]["julyjune"]
FREQUENCY = {ANNUAL: "annual", MONTHLY: "monthly"}
KINDS = ("annual", "monthly", JULY_JUNE.name)        # its tables: calendar years, months, July-June years
RENAME = PLFS.source["columns"]
ANNUAL_COLUMNS = PLFS.tables["annual"]["columns"]
MONTHLY_COLUMNS = PLFS.tables["monthly"]["columns"]
JULY_JUNE_COLUMNS = PLFS.tables[JULY_JUNE.name]["columns"]
TIME_COLUMNS = TIME
(MEASURE,) = PLFS.measures                           # PLFS's own: one measure
BAND = "age"                                         # the band whose rows can come without one (education's)
# its indicators by our key ("ur"), in MoSPI's code order (datasets/plfs.toml): a download, a
# table and a profile are named by the key; MoSPI's code can differ by kind of year (`code_of`)
_BY_CODE = sorted(PLFS.indicators.items(), key=lambda kv: kv[1]["code"])
NAMES = {k: i["name"] for k, i in _BY_CODE}
SHORT = {k: k.upper() for k, _ in _BY_CODE}
# the tables each indicator has (its description's `tables`): the rates annual, July-June and
# monthly; earnings annual and quarterly (MoSPI's July-June years give them by quarter only)
TABLES_OF = {k: tuple(i["tables"]) for k, i in _BY_CODE}
PROBE = PLFS.source["probe"]                         # all indicators are released together
PROBE_CODE = PLFS.indicators[PROBE]["code"]


def code_of(key, kind) -> int:
    """MoSPI's code for an indicator's kind of year (annual, julyjune, monthly): its `code`, or
    its `codes` for that kind (the job conditions are filed under another code in calendar years)."""
    i = PLFS.indicators[key]
    return i.get("codes", {}).get(kind, i["code"])


def filters_of(key, kind) -> dict:
    """The filters an indicator's download of a kind of year needs beside the code (its `filters`)."""
    return dict(PLFS.indicators[key].get("filters", {}).get(kind, {}))
# the columns of an indicator's table of a frequency: the frequency's (datasets/plfs.toml
# [tables]), or its time columns and the indicator's own `fields` (earnings: state, gender,
# sector), which may differ by kind of year ({annual = [...], julyjune = [...]})
def columns_of(key, kind) -> list:
    own = PLFS.indicators[key].get("fields")
    own = own.get(kind) if isinstance(own, dict) else own
    time = [c for c in PLFS.tables[kind]["columns"] if c in TIME]
    return time + own if own else PLFS.tables[kind]["columns"]


def share_of(key, kind) -> str | None:
    """The field an indicator's table shares workers among (role "share"), or None (a rate)."""
    return next((c for c in columns_of(key, kind) if c in PLFS.shares), None)
COPY_TOLERANCE = 0.5     # points; beyond rounding, two copies disagreeing is a real mismatch


# ---- what is downloaded, and what is new at MoSPI (release/update.py fetches and keeps it)
#
# One download per (indicator, frequency, year): MoSPI serves a year as one table, so a new
# month means its year's monthly tables again, a new year its tables for the first time; the
# 1.9 MB annual tables are fetched once. Kept: every calendar year, every monthly one and every
# July-June year (its annual frequency, with the July-June year type: "2023-24").


def kind_of(year) -> str:
    """Which of PLFS's tables an annual year MoSPI lists belongs to: "PLFS 2025" a calendar year,
    "2023-24" a July-June year (both come in the same list)."""
    return JULY_JUNE.name if JULY_JUNE.fits(year) else "annual"


def job(key, freq, year, why="") -> Job:
    """One download: an indicator (our key) in one year, named by the key ("UR_f1_2023-24")."""
    kind = _kind(freq, year)
    july_june = kind == JULY_JUNE.name
    return Job(f"{SHORT[key]}_f{freq}_{year.replace(' ', '')}",
               {"indicator_code": code_of(key, kind), "frequency_code": freq, "year": year,
                **({"year_type_code": JULY_JUNE_TYPE} if july_june else {}), **filters_of(key, kind)},
               f"{SHORT[key]} {year} ({JULY_JUNE.said if july_june else FREQUENCY[freq]})", why)


class Stored:
    """data/raw/plfs as PLFS's build reads it: the years of each kind of table (annual, monthly,
    julyjune), newest first, and the rows of each (indicator key, kind, year). The indicator is
    read from the download's name, as `job` names it: one MoSPI code can hold two of ours."""

    def __init__(self, raw: Raw):
        self.rows = {}
        for name, f in raw.filters.items():
            key = name.split("_f", 1)[0].lower()
            self.rows[(key, _kind(f["frequency_code"], f["year"]), f["year"])] = raw.rows[name]
        self.years = {kind: sorted({y for (_, k, y) in self.rows if k == kind}, key=year_order, reverse=True)
                      for kind in KINDS}

    @classmethod
    def read(cls, folder: Path) -> "Stored":
        return cls(Raw.read(folder))


def _annual_years(listed):
    """MoSPI's annual years, as (calendar years, July-June years), each newest first."""
    return ([y for y in listed if kind_of(y) == "annual"], [y for y in listed if kind_of(y) == JULY_JUNE.name])


def wants(code, kind) -> bool:
    """Whether an indicator is downloaded for a kind of year (annual, julyjune, monthly): its
    July-June years make its July-June table, or its quarterly one."""
    return kind in TABLES_OF[code] or (kind == JULY_JUNE.name and "quarterly" in TABLES_OF[code])


def _kind(freq, year) -> str:
    return "monthly" if freq == MONTHLY else kind_of(year)


async def jobs(mospi) -> list[Job]:
    """A first download: every calendar and July-June year and the newest two monthly years MoSPI
    lists (its metadata, two small requests), for every indicator that has them."""
    calendar, july_june = _annual_years(await mospi.years(MCP_NAME, indicator_code=PROBE_CODE, frequency_code=ANNUAL))
    monthly = await mospi.years(MCP_NAME, indicator_code=PROBE_CODE, frequency_code=MONTHLY)
    years = [(ANNUAL, y) for y in calendar + july_june] + [(MONTHLY, y) for y in monthly[:2]]
    return [job(code, freq, y) for freq, y in years for code in SHORT if wants(code, _kind(freq, y))]


async def check(mospi, raw: Raw) -> list[Job]:
    """What is new at MoSPI since data/raw/plfs, in three small requests whatever the answer:
      1. the annual years MoSPI lists (its metadata, newest first: "PLFS 2025", "PLFS 2024"...,
         then the July-June years "2023-24"...); a calendar year listed above our newest is new,
         whatever it's called, and so is a July-June year above our newest, once we keep any
      2. the monthly years it lists ("2026", "2025"): likewise
      3. how many rows our newest monthly year has now: more than we keep means a new month (the
         metadata's months are pooled across years, so they can't show it)
    Each is fetched for every indicator that has it."""
    stored = Stored(raw)
    calendar, july_june = _annual_years(await mospi.years(MCP_NAME, indicator_code=PROBE_CODE, frequency_code=ANNUAL))
    new = [(ANNUAL, y, f"new annual year {y}") for y in newer(calendar, stored.years["annual"])]
    if stored.years[JULY_JUNE.name]:
        new += [(ANNUAL, y, f"new {JULY_JUNE.unit} {y}") for y in newer(july_june, stored.years[JULY_JUNE.name])]
    listed = await mospi.years(MCP_NAME, indicator_code=PROBE_CODE, frequency_code=MONTHLY)
    new += [(MONTHLY, y, f"new monthly year {y}") for y in newer(listed, stored.years["monthly"])]
    if stored.years["monthly"]:
        latest = stored.years["monthly"][0]
        have = len(stored.rows.get((PROBE, "monthly", latest), []))
        now = await mospi.count(MCP_NAME, {"indicator_code": PROBE_CODE, "frequency_code": MONTHLY, "year": latest})
        if now > have:
            new.append((MONTHLY, latest, f"monthly {latest}: {now - have} more rows than we keep (a new month)"))
    return [job(code, freq, y, why) for freq, y, why in new for code in SHORT if wants(code, _kind(freq, y))]


def _year(text):
    digits = "".join(ch for ch in str(text) if ch.isdigit())
    return int(digits[:4]) if len(digits) >= 4 else None


def cells(rows, pinned=None) -> Cells:
    return Cells(rows, PLFS, pinned)


def _july_june(text):
    """MoSPI's July-June year as stored: "2023-24", as it writes it; anything else stops the build."""
    if not JULY_JUNE.fits(text):
        raise StoreError(f"a July-June year written '{text}', not as '2023-24'")
    return text


def clean_annual(rows, unstated_age, columns=ANNUAL_COLUMNS):
    """Raw rows of one indicator, one period a year (any years, both measures) -> (unique clean
    rows, notes). `columns`: the table's (calendar years: ANNUAL_COLUMNS; July-June years:
    JULY_JUNE_COLUMNS, the year kept as "2023-24").

    A combination can be published in several tables. Measured on PLFS: 339 combinations appear
    twice per indicator-year; copies agree except a few between the main table and the
    education table (LFPR 2025: 4, by 0.1-0.3; WPR 2025: 2; none in UR or 2024). The table that
    states its age range wins over the education table (whose age is only inferred); each
    difference is reported in the card; a difference above COPY_TOLERANCE stops the build.
    """
    time = columns[0]
    when = _july_june if time == JULY_JUNE.column else _year
    seen, rank, differ = {}, {}, []
    for raw in rows:
        r = {RENAME[k]: v for k, v in raw.items() if k in RENAME}
        try:
            value = float(raw["value"])
        except (TypeError, ValueError, KeyError):
            continue
        row = {time: when(r.get("year"))}
        for c in columns:
            if c in TIME_COLUMNS:
                continue
            row[c] = r.get(c)
            if not row[c] and None in PLFS.total_values.get(c, ()):         # an empty religion is "all"
                row[c] = PLFS.totals[c]
        if BAND in columns:                               # earnings have no age
            row[BAND] = row[BAND] or unstated_age
            if row[BAND] is None:
                raise StoreError(f"rows without an {BAND}, and no band could be worked out for them")
        key = tuple(row[c] for c in columns)
        stated = 0 if r.get(BAND) is None else 1          # a table that states its age wins
        if key in seen:
            gap = abs(seen[key] - value)
            if gap > COPY_TOLERANCE:
                raise StoreError(f"two published copies of {dict(zip(columns, key))} differ by "
                                 f"{gap:.2f} points ({seen[key]} and {value})")
            if gap > 1e-9:
                differ.append(gap)
            if stated <= rank[key]:
                continue
        seen[key], rank[key] = value, stated
    notes = []
    if differ:
        notes.append(f"{len(differ)} combinations are published in both the main table and the "
                     f"education table with values {min(differ):.1f}-{max(differ):.1f} points apart; "
                     "the main table's value (age stated) is stored")
    return [{**dict(zip(columns, k)), "value": v} for k, v in seen.items()], notes


BREAKDOWNS = PLFS.source["breakdowns"]          # the distribution of workers' breakdown columns (MoSPI's)


def _text(value):
    """MoSPI's spelling as stored: no stray or doubled spaces ("total ", "electricity and  water"),
    a space before a bracket ("49-53( transport)"), an apostrophe where it sent an unreadable
    character ("employer�s households"), and a comma for a semicolon inside a name ("E_Water
    supply; sewerage, ..."): the tables list puts "; " between values that have commas."""
    if not isinstance(value, str):
        return value
    value = value.replace("�", "'").replace(";", ",")
    value = re.sub(r"\(\s+", "(", re.sub(r"(?<=\w)\(", " (", value))
    return " ".join(value.split())


def _is_all(value) -> bool:
    return value is None or _text(value).lower() == "all"


def clean_shares(rows, key, columns):
    """Raw rows of a share of workers (one breakdown of MoSPI's distribution of workers, any
    years, either kind) -> (unique clean rows, notes). Kept: the rows of the share's groups (its
    "all", 100 by definition, isn't a group). A row giving a breakdown the table doesn't hold
    stops the build. Rows MoSPI publishes without the label that tells them apart -- several
    values under one set of labels; July-June years give status in employment on usual status
    12 times over, by an industry left blank -- are dropped, and the card says so."""
    rename = {**RENAME, **PLFS.indicators[key].get("rename", {})}
    time = columns[0]
    when = _july_june if time == JULY_JUNE.column else _year
    share = next(c for c in columns if c in PLFS.shares)
    found = {}
    for raw in rows:
        try:
            value = float(raw["value"])
        except (TypeError, ValueError, KeyError):
            continue
        r = {rename[k]: _text(v) for k, v in raw.items() if k in rename}
        if _is_all(r.get(share)):
            continue
        stray = [b for b in BREAKDOWNS if rename.get(b) not in columns and not _is_all(raw.get(b))]
        if stray:
            raise StoreError(f"{key}: a row giving {', '.join(stray)}, which its table doesn't hold: {raw}")
        row = {time: when(r.get("year"))}
        for c in columns[1:]:
            row[c] = r.get(c)
            if row[c] is None and None in PLFS.total_values.get(c, ()):
                row[c] = PLFS.totals[c]
            if row[c] is None:
                raise StoreError(f"{key}: a row with no {c}: {raw}")
        found.setdefault(tuple(row[c] for c in columns), []).append(value)
    blank = {k: v for k, v in found.items() if max(v) - min(v) > 1e-9}
    notes = []
    if blank:
        n = sum(len(v) for v in blank.values())
        notes.append(f"{n} figures dropped: {PLFS.publisher} publishes them several to one set of labels "
                     f"({max(len(v) for v in blank.values())} values each), with the breakdown that tells them "
                     "apart left blank")
    kept = [{**dict(zip(columns, k)), "value": v[0]} for k, v in found.items() if k not in blank]
    # a group whose every share is 0.0 had no one in the sample (Chandigarh's rural people, 2024-25):
    # its shares can't add to 100, and none of them is a zero
    others = [c for c in columns if c != share]
    groups = {}
    for r in kept:
        groups.setdefault(tuple(r[c] for c in others), []).append(r["value"])
    empty = [k for k, v in groups.items() if len(v) > 1 and not any(v)]
    if empty:
        notes.append(f"{len(empty)} group{'s' if len(empty) > 1 else ''} published with every {share} at 0.0 dropped, "
                     "each a group with no one in the sample: "
                     + "; ".join(", ".join(str(x) for x, c in zip(k, others) if x not in PLFS.total_values.get(c, ()))
                                 for k in empty))
        gone = set(empty)
        kept = [r for r in kept if tuple(r[c] for c in others) not in gone]
    kept, wrong = contradicted(kept, columns)
    return kept, notes + wrong


CONTRADICTED = 5        # groups a table may lose this way; more is a wrongly read total: the build stops


def contradicted(rows, columns, tolerance=None) -> tuple[list, list]:
    """(rows kept, notes): a few published figures that contradict each other -- a total outside
    its own parts by more than the rounding of both (Jammu & Kashmir's urban workers in "others",
    2025: 0.9% of everyone, but 0.2% of men and 0.1% of women) -- dropped together, each named on
    the card: which of them is wrong can't be told. More than CONTRADICTED groups is no slip: a
    total read wrongly stops the build, as the store's check would."""
    tolerance = 2 * (PLFS.source["rounding"] if tolerance is None else tolerance)
    drop, said = set(), []
    for field, totals in PLFS.total_values.items():
        if field not in columns:
            continue
        groups = {}
        for i, r in enumerate(rows):
            key = tuple(r[c] for c in columns if c != field)
            groups.setdefault(key, {"total": [], "parts": []})["total" if r[field] in totals else "parts"].append(i)
        for key, g in groups.items():
            if not g["total"] or len(g["parts"]) < 2:
                continue
            parts = [rows[i]["value"] for i in g["parts"]]
            total = rows[g["total"][0]]["value"]
            if not min(parts) - tolerance <= total <= max(parts) + tolerance:
                drop |= {*g["total"], *g["parts"]}
                said.append(", ".join(f"{rows[i][field]} {rows[i]['value']:g}" for i in g["total"] + g["parts"])
                            + " (" + ", ".join(str(x) for x, c in zip(key, (c for c in columns if c != field))
                                               if x not in PLFS.total_values.get(c, ())) + ")")
    if len(said) > CONTRADICTED:
        raise StoreError(f"{len(said)} totals outside their parts, e.g. {said[0]}: a total read wrongly?")
    notes = [f"{len(drop)} figures dropped that contradict each other (a total outside its own parts), as published: "
             + "; ".join(said)] if said else []
    return [r for i, r in enumerate(rows) if i not in drop], notes


def clean_monthly(rows, measure):
    seen = {}
    for raw in rows:
        try:
            value = float(raw["value"])
        except (TypeError, ValueError, KeyError):
            continue
        r = {RENAME[k]: v for k, v in raw.items() if k in RENAME}
        year, month = _year(r.get("year")), MONTHS.get(str(r.get("month")))
        row = {"year": year, "month": month, "period": date(year, month, 1),
               **{c: r.get(c) for c in MONTHLY_COLUMNS if c not in TIME_COLUMNS}, MEASURE: measure}
        key = tuple(row[c] for c in MONTHLY_COLUMNS)
        if key in seen and abs(seen[key] - value) > 1e-9:
            raise StoreError(f"two published copies of {dict(zip(MONTHLY_COLUMNS, key))} disagree")
        seen[key] = value
    return [{**dict(zip(MONTHLY_COLUMNS, k)), "value": v} for k, v in seen.items()]


def unstated_age_band(cells_by_indicator: dict, tolerance=0.05):
    """Which age band do the tables that leave age empty cover? Decided from the numbers.

    For each indicator, the empty-age table's own total (every field at its total) is compared
    with the main table's figure for each age band; a band matches when the two are equal. One
    indicator can be ambiguous (UR 2025: 15+ and All ages are both 3.1%), so the answer is the
    band that matches in EVERY indicator -- or None, and the profile keeps saying "no age range".
    Measured 2026-11-09: LFPR 59.3 = 15+ (All ages 44.9, 15-59 63.3); WPR 57.4 = 15+.
    """
    candidates = None
    evidence = {}
    for name, c in cells_by_indicator.items():
        if BAND not in c.fields:
            continue
        bands = {b: c.get(**{BAND: b}) for b in c.levels(BAND)}
        unstated = None
        # the age-less table's own total: every field at its total, the band not stated
        if any(None in c.totals[f] for f in c.totals if f in c.fields):
            key = tuple((f, "TOTAL" if f in c.totals else None) for f in c.fields)
            values = c._index.get(key)
            if values:
                unstated = values[0]
        if unstated is None:
            continue
        matching = {b for b, v in bands.items() if v is not None and abs(v - unstated) <= tolerance}
        evidence[name] = {"unstated_total": unstated, "bands": bands, "matching": sorted(matching)}
        candidates = matching if candidates is None else candidates & matching
    band = next(iter(candidates)) if candidates and len(candidates) == 1 else None
    return band, evidence


def infer_monthly_measure(monthly_headlines: dict, annual_headlines: dict, year):
    """Which measure the monthly series uses -- MoSPI's API doesn't say, and its definition text
    for UR is a copy of the LFPR definition, so the text can't be trusted for this. The monthly
    headlines of `year` are compared with that year's annual figure on each measure; the nearer
    one wins. Returns (measure code, how it was inferred)."""
    values = [v for v in monthly_headlines.values() if v is not None]
    mean = sum(values) / len(values)          # only to locate the series; never reported as a rate
    nearest = min(annual_headlines, key=lambda m: abs(annual_headlines[m] - mean))
    return nearest, (f"the {len(values)} monthly headlines of {year} sit around {mean:.1f}%; the annual "
                     f"{year} figure is " + ", ".join(f"{v:g}% on {MEASURES.get(m, m)}"
                                                      for m, v in annual_headlines.items())
                     + "; the monthly series matches the nearer one (inferred from the numbers, "
                       "not stated by MoSPI)")


def clean_quarterly(rows, columns):
    """Raw rows of one indicator by quarter of its July-June years ("2023-24", "Jul-Sep") -> clean
    rows by calendar quarter (2023, 3): a quarter is the same months whichever year names it."""
    seen = {}
    for raw in rows:
        try:
            value = float(raw["value"])
        except (TypeError, ValueError, KeyError):
            continue
        r = {RENAME[k]: v for k, v in raw.items() if k in RENAME}
        try:
            year, quarter = JULY_JUNE.quarter_in(_july_june(r.get("year")), r.get("quarter"))
        except ValueError:
            raise StoreError(f"a quarter written '{r.get('quarter')}' in {r.get('year')}, not as 'Jul-Sep'") from None
        row = {"year": year, "quarter": quarter, **{c: r.get(c) for c in columns if c not in TIME_COLUMNS}}
        key = tuple(row[c] for c in columns)
        if key in seen and abs(seen[key] - value) > 1e-9:
            raise StoreError(f"two published copies of {dict(zip(columns, key))} disagree")
        seen[key] = value
    return [{**dict(zip(columns, k)), "value": v} for k, v in seen.items()]


def unsampled(rows, columns, tolerance=None) -> tuple[list, list]:
    """(rows kept, notes): a figure published as 0.0 that puts its own group's total outside its
    parts is a group with no one in the sample, not a zero, and is dropped, said on the card. Seen
    once (2026-12-01): LFPR 2022-23, Chandigarh, rural men not literate, 0.0, where all genders
    were 27.6 and rural + urban 71.5. A 0.0 its totals don't contradict (an unemployment rate of
    0 in a small group) stays."""
    tolerance = PLFS.source["rounding"] if tolerance is None else tolerance
    drop = set()
    for field, totals in PLFS.total_values.items():
        if field not in columns:
            continue
        groups = {}
        for i, r in enumerate(rows):
            key = tuple(r[c] for c in columns if c != field)
            groups.setdefault(key, {"total": [], "parts": []})["total" if r[field] in totals else "parts"].append(i)
        for g in groups.values():
            if not g["total"] or len(g["parts"]) < 2:
                continue
            values = [rows[i]["value"] for i in g["parts"]]
            total = rows[g["total"][0]]["value"]
            if not min(values) - tolerance <= total <= max(values) + tolerance:
                drop |= {i for i in g["parts"] if rows[i]["value"] == 0.0}
    gone = [rows[i] for i in sorted(drop)]
    notes = [f"{len(gone)} figure{'s' if len(gone) > 1 else ''} published as 0.0 dropped, each a group with no "
             "one in the sample (its own totals show it is no zero): "
             + "; ".join(", ".join(str(r[c]) for c in columns if r[c] not in PLFS.total_values.get(c, ())) for r in gone)] if gone else []
    return [r for i, r in enumerate(rows) if i not in drop], notes


def _code(name) -> str:
    """A table's indicator key: ur_annual's "ur"."""
    return name.split("_")[0]


def _noted(name, notes) -> list:
    """A table's notes, and its indicator's own (its description's `note`)."""
    own = PLFS.indicators[name.split("_")[0]].get("note")
    return [*notes, own] if own else list(notes)


def tables(annual: dict, monthly: dict, unstated_age, july_june: dict | None = None,
           quarterly: dict | None = None) -> list[Table]:
    """annual: {table: (title, raw rows of all years)}; monthly: {table: (title, raw rows, measure,
    how the measure was inferred)}; july_june: {table: (title, raw rows of all its years)}, whose
    rows always state their age; quarterly: {table: (title, raw rows of its July-June years, by
    quarter)}. Each table's columns are its indicator's (`columns_of`). A download with a field the
    description doesn't map stops the build (cells.guard); the totals are checked by the store,
    as for every dataset."""
    out = []
    missing_in = PLFS.dimensions[BAND]["missing_in"]
    for kind, given in (("annual", annual), (JULY_JUNE.name, july_june or {})):
        for name, (title, rows) in list(given.items()):
            if share_of(_code(name), kind):
                guard(rows, cells(rows))
                columns = columns_of(_code(name), kind)
                cleaned, notes = clean_shares(rows, _code(name), columns)
                out.append(Table(name, title, columns, cleaned, _noted(name, notes)))
    for name, (title, rows) in annual.items():
        if share_of(_code(name), "annual"):
            continue
        guard(rows, cells(rows))
        columns = columns_of(_code(name), "annual")
        aged = BAND in columns
        cleaned, notes = clean_annual(rows, unstated_age if aged else None, columns)
        cleaned, dropped = unsampled(cleaned, columns)
        notes += dropped
        if unstated_age and aged and missing_in in columns:
            notes.insert(0, f"{missing_in} rows give no {BAND} in {PLFS.publisher}'s table; stored as "
                            f"'{unstated_age}', the band their totals match")
        out.append(Table(name, title, columns, cleaned, _noted(name, notes)))
    for name, (title, rows) in (july_june or {}).items():
        if share_of(_code(name), JULY_JUNE.name):
            continue
        guard(rows, cells(rows))
        columns = columns_of(_code(name), JULY_JUNE.name)
        cleaned, notes = clean_annual(rows, None, columns)
        cleaned, dropped = unsampled(cleaned, columns)
        out.append(Table(name, title, columns, cleaned, _noted(name, notes + dropped)))
    for name, (title, rows) in (quarterly or {}).items():
        guard(rows, cells(rows))
        columns = columns_of(_code(name), "quarterly")
        out.append(Table(name, title, columns, clean_quarterly(rows, columns), _noted(name, [])))
    for name, (title, rows, used, how) in monthly.items():
        guard(rows, cells(rows))
        out.append(Table(name, title, MONTHLY_COLUMNS, clean_monthly(rows, used), [f"{MEASURE} {used}: {how}"]))
    return out


def build(raw: Path):
    """PLFS's tables from data/raw/plfs, and what its profiles must say (the band the age-less
    tables cover, how the monthly measure was found). The years come from what data/raw holds (the
    daily job adds new ones): every year kept, of each kind (no July-June table until one is
    downloaded)."""
    from . import Built
    stored = Stored.read(raw)
    years = stored.years["annual"]                  # newest first
    monthly_years = tuple(reversed(stored.years["monthly"]))
    july_june_years = tuple(reversed(stored.years[JULY_JUNE.name]))
    log = [f"annual {', '.join(reversed(years))}; monthly {', '.join(monthly_years)}"
           + (f"; {JULY_JUNE.said} {', '.join(july_june_years)}" if july_june_years else "")]

    def having(kind):
        return [code for code in SHORT if kind in TABLES_OF[code]]
    annual_rows = {code: {y: stored.rows[(code, "annual", y)] for y in years} for code in having("annual")}
    monthly_rows = {code: {y: stored.rows[(code, "monthly", y)] for y in monthly_years} for code in having("monthly")}

    def by_july_june_year(code):
        return [row for y in july_june_years for row in stored.rows[(code, JULY_JUNE.name, y)]]
    july_june = {f"{SHORT[code].lower()}_{JULY_JUNE.name}": (f"{NAMES[code]}, {JULY_JUNE.said} years", by_july_june_year(code))
                 for code in having(JULY_JUNE.name) if july_june_years}
    quarterly = {f"{SHORT[code].lower()}_quarterly": (f"{NAMES[code]}, quarterly", by_july_june_year(code))
                 for code in having("quarterly") if july_june_years}

    # the band the age-less (education) rows cover, worked out in every year: one band for all, or
    # the build stops (stored as one band, it must be the same band every year)
    default = PLFS.defaults[MEASURE]
    aged = {c: r for c, r in annual_rows.items() if BAND in columns_of(c, "annual")}
    bands = {}
    for y in years:
        bands[y], evidence = unstated_age_band({SHORT[c]: cells(r[y], pinned={MEASURE: default, "year": y})
                                                for c, r in aged.items()})
        log.append(f"{y}: tables without an age cover {bands[y]} ("
                   + "; ".join(f"{k} {v['unstated_total']:g} matches {v['matching']}" for k, v in evidence.items()) + ")")
    if len(set(bands.values())) > 1:
        raise StoreError(f"the age-less rows match different age bands in different years: {bands}")
    band = bands[years[0]]
    monthly, notes = {}, {}
    for code, r in monthly_rows.items():
        # the monthly measure is inferred against an annual year both series have; MoSPI labels
        # an annual year "PLFS 2025", a monthly one "2025"
        label = f"{PLFS.source['mcp']} {{}}".format
        first = next(y for y in reversed(monthly_years) if label(y) in annual_rows[code])
        headlines = {m: cells(r[first], pinned={"year": first, "month": m}).get() for m in MONTHS}
        annual = {m: cells(annual_rows[code][label(first)], pinned={MEASURE: m, "year": label(first)}).get()
                  for m in PLFS.dimensions[MEASURE]["names"]}          # its own measures, not every dataset's
        measure, how = infer_monthly_measure(headlines, annual, first)
        name = f"{SHORT[code].lower()}_monthly"
        monthly[name] = (f"{NAMES[code]}, monthly", [row for y in monthly_years for row in r[y]], measure, how)
        notes[name] = f"{MEASURES[measure]} -- {how}"
    stored_tables = tables({f"{SHORT[c].lower()}_annual": (f"{NAMES[c]}, annual", [row for y in years for row in r[y]])
                            for c, r in annual_rows.items()}, monthly, band, july_june, quarterly)
    return Built(stored_tables, notes=profile_notes(stored_tables, band, notes), log=log)


def profile_notes(stored_tables, unstated_age, measures=None) -> dict:
    """{table: [line]}: what PLFS's profiles must say that only its source knows. The tables whose
    rows give no age (education's) were read as the band their totals match; the monthly
    series' measure, which MoSPI doesn't state, was worked out from the numbers (`measures`:
    {table: how})."""
    missing_in = PLFS.dimensions[BAND]["missing_in"]
    notes = {}
    for t in stored_tables:
        if unstated_age and missing_in in t.columns:
            notes[t.name] = [f"{missing_in} figures: {PLFS.publisher}'s table gives no {BAND}; they match the "
                             f"{unstated_age} figures, so they are read as that band"]
    for name, how in (measures or {}).items():
        notes.setdefault(name, []).append(f"{MEASURE}: {how}")
    for t in stored_tables:                       # an indicator's own line (its description's `note`)
        own = PLFS.indicators[t.name.split("_")[0]].get("note")
        if own:
            notes.setdefault(t.name, []).append(own)
    return notes
