"""National accounts' source: MoSPI's NAS rows (data/raw/nas) as clean tables, one per indicator,
base and frequency. Only what is NAS's own is here; storing them, their cards, the release line
and the check that its states are PLFS's are every dataset's (release/store.py).

  <key>_fy           April-March years ("2025-26"); the 2011-12 base's (<key>2011_fy) joined to
                     MoSPI's back series on that base before 2011-12 (1950-51 on)
  <key>_quarterly    their quarters, stored as calendar quarters (Q1 of 2025-26 is 2025-Q2)

Cleaning, each from what the rows showed (probed 2026-12-01, scratchpad phase5/nas):
  - each row's two figures, current_price and constant_price, as two rows of `prices`; a blank
    one (saving and consumption of capital at current prices only), or "nan" (the 2011-12 base's
    disposable income, saving and transfers at constant prices), not stored
  - several estimates of one year: the latest kept, by MoSPI's revision code (first advance ...
    final). Where MoSPI gives one estimate several values (GVA growth's "Additional Revision" for
    2013-14, three of them), it can't be told which is newest: the one before it is kept, said
  - MoSPI's totals ("Total Gross Value Added", "Total Gross Saving") as `total`; an empty
    breakdown as its total
  - ₹ lakh (taxes and subsidies on products, states' value added) as ₹ crore
  - a year not written as a financial year (one GDI row, "1999") dropped, said
"""

import json
import math
from pathlib import Path

from ...analysis.periods import FINANCIAL
from ...datasets import DATASETS
from ..store import StoreError, Table
from ..update import Job, Raw

NAS = DATASETS["nas"]
MCP = NAS.source["mcp"]
FREQUENCY = NAS.source["frequencies"]              # fy -> "Annually", quarterly -> "Quarterly"
RENAME = NAS.source["columns"]
BREAKDOWNS = ("industry", "subindustry", "institutional_sector", "state")
# MoSPI's revision codes, in the order its estimates are made (get_metadata, 2026-12-01)
REVISIONS = {"First Advance Estimates": 1, "Second Advance Estimates": 2, "Provisional Estimates": 3,
             "First Revised Estimates": 4, "Second Revised Estimates": 5, "Third Revised Estimates": 6,
             "Additional Revision": 7, "Final Estimates": 8}
LAKH = 100.0                                        # ₹ lakh in a ₹ crore
UNITS = {"₹ crore": {"₹ Crore": 1.0, "₹ Lakh": 1 / LAKH}, "₹": {"₹": 1.0, "Rs.": 1.0}, "%": {"%": 1.0}}
FIRST = "2011-12"                                   # where the 2011-12 base's own estimates start


def i_unpublished(key) -> list:
    """The fields whose total MoSPI doesn't publish for an indicator (its states: no All India)."""
    return NAS.indicators[key].get("totals_not_published", [])


def _base(key) -> str:
    return NAS.indicators[key]["base"]


def name_of(code, base, series, kind) -> str:
    """A download's name: "I5_2022_current_annual"."""
    return f"I{code}_{base[:4]}_{series.lower()}_{'annual' if kind == 'fy' else 'quarterly'}"


def job(code, base, series, kind, why="") -> Job:
    return Job(name_of(code, base, series, kind),
               {"indicator_code": str(code), "base_year": base, "series": series, "frequency_code": FREQUENCY[kind]},
               f"NAS {code}, {base} base, {series.lower()} series, {kind}", why)


def jobs_of(key) -> list[Job]:
    i = NAS.indicators[key]
    out = [job(i["code"], i["base"], "Current", kind) for kind in i["tables"]]
    return out + ([job(i["code"], i["base"], "Back", "fy")] if i.get("join") else [])


async def jobs(mospi) -> list[Job]:
    """A first download: every indicator on its base, each frequency it has, and its back series."""
    seen = {}
    for key in NAS.indicators:
        for j in jobs_of(key):
            seen.setdefault(j.name, j)
    return list(seen.values())


# what the daily check compares: GDP on each base, annual and quarterly, and GSDP (states). MoSPI
# replaces an estimate in place on the 2022-23 base (one row a year), so rows are compared, not counted
PROBES = [(5, "2022-23", "fy"), (5, "2022-23", "quarterly"), (5, "2011-12", "fy"), (23, "2011-12", "fy")]


async def check(mospi, raw: Raw) -> list[Job]:
    """What is new at MoSPI since data/raw/nas, in four small requests whatever the answer: GDP
    on each base (and its quarters) and GSDP, compared row for row with what we keep. A change
    fetches every download of that base, national or states' (a new estimate revises them all)."""
    new = []
    for code, base, kind in PROBES:
        name = name_of(code, base, "Current", kind)
        if name not in raw.rows:
            continue
        now = await mospi.data(MCP, job(code, base, "Current", kind).filters)
        if _fingerprint(now) != _fingerprint(raw.rows[name]):
            states = code >= 23
            why = f"{name}: MoSPI's rows changed (a new estimate or period)"
            new += [j for key in NAS.indicators if _base(key) == base and (NAS.indicators[key]["code"] >= 23) == states
                    for j in jobs_of(key) if j.name.endswith("_current_annual") or j.name.endswith("_quarterly")]
            new = [Job(j.name, j.filters, j.label, why) for j in new]
    return list({j.name: j for j in new}.values())


def _fingerprint(rows) -> set:
    return {json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows}


def _number(text):
    """A figure, or None for a blank: MoSPI writes "nan" for a figure it doesn't publish (constant
    prices of disposable income, saving and transfers on the 2011-12 base), which float() reads
    as a number (41 were stored as NaN until 2026-12-02)."""
    try:
        value = float(str(text).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _field_value(field, value):
    """A breakdown's value as stored: MoSPI's "Total Gross Value Added" (or any "Total ...") as the
    field's total, an empty one as its total."""
    total = NAS.totals.get(field)
    if value in (None, ""):
        return total
    return total if str(value).startswith("Total ") else str(value).strip()


def clean(raw_rows, key, kind) -> tuple[list, list, dict]:
    """(clean rows, notes, {year: estimate name}) for one indicator's table of a kind (fy or
    quarterly): its current series and, for the 2011-12 base, its back series before 2011-12."""
    i = NAS.indicators[key]
    fields = i["fields"][kind]
    time = ["fy"] if kind == "fy" else ["year", "quarter"]
    columns = [*time, *fields]
    scale = UNITS[i["unit"]]
    found, odd = {}, []
    for raw in raw_rows:
        year = FINANCIAL.normal(raw.get("year"))        # the back series writes "1999-2000"
        if not FINANCIAL.fits(year):
            odd.append(str(year))
            continue
        given = [b for b in BREAKDOWNS if raw.get(b) not in (None, "") and RENAME[b] not in fields]
        if given:
            raise StoreError(f"{key}_{kind}: a row giving {', '.join(given)}, which its table doesn't hold: {raw}")
        if raw.get("unit") not in scale:
            raise StoreError(f"{key}_{kind}: a row in {raw.get('unit')}, not {i['unit']}: {raw}")
        if kind == "fy":
            when = {"fy": year}
        else:
            y, q = FINANCIAL.quarter_of(year, str(raw.get("quarter", "")).lstrip("Qq"))
            when = {"year": y, "quarter": q}
        row = {**when, **{RENAME[b]: _field_value(RENAME[b], raw.get(b)) for b in BREAKDOWNS if RENAME[b] in fields}}
        rev = REVISIONS.get(raw.get("revision"), 0)
        # a row naming its breakdowns, over one leaving them empty (the back series gives GVA's
        # total twice, "Total Gross Value Added" and an empty one, a rounding apart)
        named = any(raw.get(b) not in (None, "") for b in BREAKDOWNS if RENAME[b] in fields)
        for prices, column in (("current", "current_price"), ("constant", "constant_price")):
            value = _number(raw.get(column))
            if value is None:
                continue
            k = tuple({**row, "prices": prices}[c] for c in columns)
            found.setdefault(k, []).append((rev, round(value * scale[raw["unit"]], 2), raw.get("revision"), named))
    # one estimate a period, every figure of it from that estimate (a total from a newer estimate
    # than its parts doesn't add up to them): the latest that has the period's total and gives
    # each figure one value
    period = lambda k: k[:len(time)]
    totals = [i for i, c in enumerate(columns) if c in NAS.totals and c not in i_unpublished(key)]
    by_period = {}
    for k, given in found.items():
        by_period.setdefault(period(k), {})[k] = given
    kept, unsure, partial, estimate = [], [], {}, {}
    # copies a rounding apart are one figure (each was rounded): the named one is kept
    near = 2 * i.get("rounding", NAS.source["rounding"]) + 1e-9
    several = lambda given, rev: (lambda vs: bool(vs) and max(vs) - min(vs) > near)([v for r, v, *_ in given if r == rev])
    for p, keys in by_period.items():
        revs = sorted({r for given in keys.values() for r, *_ in given}, reverse=True)
        whole = [k for k in keys if all(k[i] == NAS.totals[columns[i]] for i in totals)]
        with_total = [rev for rev in revs if not whole or any(r == rev for k in whole for r, *_ in keys[k])]
        # one figure, several values in an estimate: which is newest can't be told. The latest
        # estimate with none is kept; when every one has some, the period isn't stored (part of
        # it would leave totals beside only some of their parts)
        clear = [rev for rev in with_total if not any(several(given, rev) for given in keys.values())]
        if not with_total:
            continue
        if not clear:
            partial[str(p[0])] = sum(1 for given in keys.values() if several(given, with_total[0]))
            continue
        chosen = clear[0]
        if chosen != with_total[0]:
            unsure.append(str(p[0]))
        for k, given in keys.items():
            hit = sorted([(not named, v, n) for r, v, n, named in given if r == chosen])
            hit = [(v, n) for _, v, n in hit]
            if hit:
                kept.append({**dict(zip(columns, k)), "value": hit[0][0]})
                if kind == "fy" and hit[0][1]:
                    estimate[k[0]] = hit[0][1]
    notes = []
    if unsure:
        notes.append(f"{', '.join(sorted(set(unsure)))}: MoSPI gives some figures several values in its newest estimate "
                     "(which is newest can't be told), so the estimate before it is kept")
    if partial:
        notes.append(f"{', '.join(sorted(partial))} not stored: MoSPI's only estimate gives "
                     + ", ".join(f"{n}" for _, n in sorted(partial.items()))
                     + " of its figures several values each (which is newest can't be told)")
    if odd:
        notes.append(f"{len(odd)} row{'s' if len(odd) > 1 else ''} with a year not written as a financial year "
                     f"dropped ({', '.join(sorted(set(odd)))})")
    return kept, notes, estimate


def estimates_line(estimate: dict) -> str:
    """The estimate each year's figures are, in runs: "2022-23 to 2023-24 Final Estimates; 2024-25
    First Revised Estimates; 2025-26 Provisional Estimates"."""
    runs = []
    for year in sorted(estimate):
        if runs and runs[-1][2] == estimate[year] and FINANCIAL.next(runs[-1][1]) == year:
            runs[-1][1] = year
        else:
            runs.append([year, year, estimate[year]])
    return "estimates (MoSPI's latest of each year): " + "; ".join(
        f"{a}{'' if a == b else f' to {b}'} {name}" for a, b, name in runs)


def read_raw(folder: Path) -> dict:
    """{(code, base, series, kind): rows} from the downloads."""
    raw = Raw.read(folder)
    out = {}
    for name, f in raw.filters.items():
        kind = "fy" if f["frequency_code"] == "Annually" else "quarterly"
        out[(int(f["indicator_code"]), f["base_year"], f["series"], kind)] = raw.rows[name]
    return out


def tables(raw: dict, slice_=False) -> tuple[list[Table], dict]:
    """{(code, base, series, kind): rows} -> (tables, {table: [line its profile must say]}).
    `slice_`: only the indicators whose downloads are there (the tests' slice); a build needs all."""
    out, notes = [], {}
    for key, i in NAS.indicators.items():
        for kind in i["tables"]:
            current = raw.get((i["code"], i["base"], "Current", kind))
            if current is None and slice_:
                continue
            if current is None:
                raise StoreError(f"{key}_{kind}: no download of MoSPI's indicator {i['code']} ({i['base']} base, {kind}); "
                                 f"run release.py fetch --dataset nas")
            rows = list(current)
            said = [f"{i['base']} base"]
            if kind == "fy" and i.get("join"):
                first = min(r["year"] for r in current if FINANCIAL.fits(r.get("year")))
                back = [r for r in raw.get((i["code"], i["base"], "Back", "fy"), []) if r.get("year", "") < first]
                rows += back
                if back:
                    said.append(f"across {i['join']['at']}: {i['join']['note']}")
            cleaned, found, estimate = clean(rows, key, kind)
            columns = (["fy"] if kind == "fy" else ["year", "quarter"]) + i["fields"][kind]
            name = f"{key}_{kind}"
            lines = ([estimates_line(estimate)] if estimate else [])
            if i.get("totals_not_published"):
                lines.append(f"no {', '.join(NAS.totals[f] for f in i['totals_not_published'])} figure published: "
                             "name a state, or compare across them")
            title = i["name"] + (", April-March years" if kind == "fy" else ", quarterly")
            out.append(Table(name, title, columns, cleaned, [*said, *found, *lines]))
            notes[name] = lines
    return out, notes


def build(raw: Path):
    from . import Built
    stored, notes = tables(read_raw(raw))
    return Built(stored, notes=notes, log=[f"{len(stored)} tables"])
