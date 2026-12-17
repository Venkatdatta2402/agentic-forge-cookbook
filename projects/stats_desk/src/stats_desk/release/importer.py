"""The importer: a dataset's description drafted from what MoSPI says of it and a sample of its
rows, for a person to review (plan step 3, DESIGN.md §3.4). No model calls, no tokens.

    probe(mospi, mcp)        live: the listing, get_indicators, get_metadata, and one whole
                             period of rows per base and frequency (saved as data/probes/<key>.json)
    draft(probe)             what the probe shows, as a description (the dict a <key>.toml loads
                             as) and the list of what a person must decide or check
    to_toml(draft)           the draft as a file, each review point beside the key it is about
    compare(draft, dataset)  each structural fact of the draft beside a hand-written description's

What it works out, each from the rows, never from MoSPI's prose alone (which disagrees with
itself: IIP's parameters leave out the 2022-23 base its indicator list names, and serve it):

  - the filters a download needs: MoSPI's required ones, and the base and frequency whenever
    there are several (MoSPI quietly picks one)
  - the bases (listed anywhere), and which were sampled; the frequencies, from the frequency
    parameter or the rows' time columns, an "Annually" read by financial_year being April-March
  - the figures: every column whose values are all numbers, with its unit from its name
    ("growth", "rate", "inflation": %; "index": none) and rounding from its decimals
  - the fields, and how they hang together:
      a split column (IIP's `type`): few values, each owning its own categories, one of them
        the whole (General): a field per split, each totalled at the whole
      a hierarchy (WPI's five levels): each column inside the last earlier one that gives every
        one of its values one parent (an empty parent counting as one), so a skipped level is
        an empty one, stored as "all"; the top level's total is the childless value named as the
        dataset is, or General, All, Total, Overall
      groupings: a value whose name is inside two of its siblings' ("Electricity" beside
        "Renewable Electricity"), and a top-level value with nothing under it besides the total
        (WPI's Food Index): `contains`, to review
  - the older bases' column names and the total's spelling (WPI's `majorgroup`, "Wholesale price
    index"), as renames and conforms
  - field names another dataset already uses (WPI's group and item are CPI's): renamed, to review
  - rows with no figure (WPI's seasonal fruit), and an index with no rate beside it (WPI): said

What it can't: the prose agents read (`means`, `holds`, examples free of eval answers), which
bases and how deep to take (the user's choice), and whether to work a rate out.

A dataset listing its indicators by code (PLFS, NAS, HCES and most of MoSPI's) is probed indicator
by indicator (2026-12-03): wherever its list sits (`coded`), each indicator's metadata, every base
and frequency, each kind of year its metadata lists (PLFS's agricultural years appear only when
asked for), and each breakdown a first request left empty, asked for with every code listed. Its
draft (`_draft_coded`) gives each indicator its unit (the rows' unit column, else its name: "in
per cent", "Rs."), fields, kinds of table and rounding; two figures on a row (NAS's current and
constant prices) as one measure; a field's total found among its values, or said to be missing
(a setting, or a total not published); and what MoSPI's notes name that its list lacks. A column
with one value in an indicator's rows is kept when it is a field of another indicator (HCES's
imputation: its fractile table is without imputation only); kilograms are a unit ("Kg." -> kg).

A reviewed draft needs no module of its own: the generic source (`sources/generic.py`) builds its
tables from the description alone (HCES, 2026-12-03).
"""

import itertools
import json
import re
from collections import Counter, defaultdict

from ..datasets import DATASETS

REVIEW = "REVIEW"
SKIP_PARAMS = {"Format", "limit", "page", "user_query"}
TIME_COLUMNS = {"year", "month", "quarter", "financial_year", "month_code"}
TOTAL_WORDS = {"general", "all", "total", "overall"}
# MoSPI's frequency values -> ours, an annual one by what its year parameter is
FREQUENCIES = {"Monthly": "monthly", "Quarterly": "quarterly"}
TIME_OF = {"monthly": ["year", "month", "period"], "quarterly": ["year", "quarter"], "fy": ["fy"], "annual": ["year"],
           "julyjune": ["july_june"], "augjuly": ["aug_july"]}


# ---------------------------------------------------------------- a live probe

def coded(indicators) -> list[dict]:
    """The indicators a dataset lists by code, wherever its answer keeps them (a list under
    `data`, `data.indicator`, `indicators`, or PLFS's `indicators_by_frequency`), each as
    {code, name, definition, filters}: `filters`, what the group it is listed under selects
    (PLFS's "frequency_code_1_Annual" -> frequency_code 1). [] for a dataset without codes."""
    out = []

    def walk(node, filters):
        if isinstance(node, list):
            for x in node:
                if isinstance(x, dict) and "indicator_code" in x:
                    name = next((str(x[k]).strip() for k in ("name", "description", "label") if x.get(k)), "")
                    out.append({"code": x["indicator_code"], "name": name,
                                "definition": str(x.get("definition") or "").strip(), "filters": dict(filters)})
                else:
                    walk(x, filters)
        elif isinstance(node, dict):
            for k, v in node.items():
                found = re.match(r"([a-z_]+_code)_(\d+)", str(k))
                walk(v, {**filters, found[1]: found[2]} if found else filters)

    walk(indicators, {})
    return out


async def _sample(mospi, mcp, filters, params, out, label=""):
    """One sample: the rows of the latest period these filters give (all of them when they are
    few), appended to `out`; nothing when MoSPI refuses the combination."""
    from .mospi import MospiError
    try:
        first = await mospi._page(mcp, filters, 1)
    except MospiError:
        return
    rows = first.get("data") or []
    total = int((first.get("meta_data") or {}).get("totalRecords") or len(rows))
    if not rows:
        return
    period = {}
    if total > SAMPLE_ALL:
        newest = rows[0]
        if "month" in newest and "month_code" in params:
            period = {"year": str(newest["year"]), "month_code": str(_month_number(newest["month"]))}
        elif "financial_year" in params:
            period = {"financial_year": str(newest["year"])}
        elif "year" in params and newest.get("year") is not None:
            period = {"year": str(newest["year"])}
    try:
        got = await mospi.data(mcp, {**filters, **period}, max_rows=SAMPLE_MAX)
    except MospiError:
        got = rows                                  # too many even for one period: the first page
    out["samples"].append({"filters": {**filters, **period}, "rows": got, **({"indicator": label} if label else {})})


def _year_shape(year) -> str:
    """How a year is written: "2025" -> "dddd", "2024-2025" -> "dddd-dddd"."""
    return re.sub(r"\d", "d", str(year or "").strip())


SAMPLE_ALL = 1_500          # rows fetched whole; beyond, the latest period's
SAMPLE_MAX = 5_000


async def probe(mospi, mcp: str) -> dict:
    """What the drafter reads, fetched: MoSPI's listing of the dataset, its indicators and
    metadata, and rows: for a dataset listing indicators by code, each indicator's metadata and,
    for each base and frequency, its latest period's rows; else, for each base and frequency,
    one whole period of rows (the newest)."""
    from .mospi import MospiError
    listed = (await mospi._call("list_datasets", {})).get("datasets", {}).get(mcp, {})
    indicators = await mospi._call("get_indicators", {"dataset": mcp})
    codes = coded(indicators)
    try:
        metadata = await mospi._call("get_metadata", {"dataset": mcp})
    except MospiError:
        if not codes:
            raise
        metadata = {}                               # a coded dataset's metadata is per indicator
    params = _params(metadata)
    out = {"mcp": mcp, "listing": listed, "indicators": indicators, "metadata": metadata, "samples": []}
    if codes:
        out["indicator_metadata"] = {}
        for i in codes:
            key = str(i["code"]) + "".join(f"_{k}{v}" for k, v in i["filters"].items())
            try:
                meta = await mospi._call("get_metadata", {"dataset": mcp, "indicator_code": i["code"], **i["filters"]})
            except Exception:  # noqa: BLE001 -- a refusal says something too: kept as it is
                meta = {}
            out["indicator_metadata"][key] = meta
            p = {**params, **_params(meta)}
            # (HCES lists its indicators' names as indicator_code's allowed values: never a selector)
            selectors = {n: x["schema"]["enum"] for n, x in p.items() if x.get("required") and n not in SKIP_PARAMS
                         and n != "indicator_code" and n not in i["filters"] and (x.get("schema") or {}).get("enum")}
            # every base and frequency; any other selector at its first value (said in review); and
            # each kind of year the metadata lists (PLFS: calendar, and agricultural years, which
            # a request without year_type_code never gives)
            choices = [[(n, v) for v in vs] if n in ("base_year", "frequency", "frequency_code") else [(n, vs[0])]
                       for n, vs in selectors.items()]
            lists = _filter_values(meta)
            types = [x.get("year_type_code") for x in lists.get("year_type") or []
                     if isinstance(x, dict) and x.get("year_type_code") is not None]
            choices.append([("year_type_code", t) for t in types] or [None])
            # bases listed among the metadata's values, not as a required filter (CPIALRL: 2019 and
            # 1986-1987, asked as base_year_code): each sampled
            base_filter = next((n for n in ("base_year", "base_year_code") if n in p), None)
            listed_bases = [x.get("base_year") for x in lists.get("base_year") or [] if isinstance(x, dict)]
            if base_filter and base_filter not in selectors and len(listed_bases) > 1:
                choices.append([(base_filter, b) for b in listed_bases if b])
            for combo in itertools.product(*choices):
                filters = {"indicator_code": i["code"], **i["filters"], **dict(c for c in combo if c)}
                before = len(out["samples"])
                await _sample(mospi, mcp, filters, p, out, key)
                if len(out["samples"]) == before:
                    continue
                # a breakdown left empty unless asked for (PLFS's distribution of workers: one at a
                # time), asked for with every code the metadata lists for it
                rows = out["samples"][-1]["rows"]
                for c in dict.fromkeys(c for r in rows[:1] for c in r):
                    codes = [x.get(f"{c}_code") for x in lists.get(c) or [] if isinstance(x, dict)]
                    if all(_empty(r.get(c)) for r in rows) and f"{c}_code" in p and codes:
                        await _sample(mospi, mcp, {**filters, f"{c}_code": ",".join(map(str, codes))}, p, out, key)
            # years written another way than any sampled (CPIALRL: "2025", and "2024-2025" before):
            # the latest of each way, sampled too
            seen = {_year_shape(r.get("year")) for s in out["samples"] if s.get("indicator") == key for r in s["rows"]}
            years = [str(x.get("year")) for x in lists.get("year") or [] if isinstance(x, dict) and x.get("year")]
            for shape in dict.fromkeys(_year_shape(y) for y in years):
                if shape not in seen:
                    latest = max((y for y in years if _year_shape(y) == shape), key=lambda y: y[:4])
                    await _sample(mospi, mcp, {"indicator_code": i["code"], **i["filters"], "year": latest}, p, out, key)
        return out
    defaults = {p["name"]: p["schema"]["default"] for p in metadata.get("api_params", [])
                if p.get("required") and "default" in p.get("schema", {}) and p["name"] not in SKIP_PARAMS
                and p["name"] not in ("base_year", "frequency")}
    for base in _bases(indicators, metadata):
        for frequency in params.get("frequency", {}).get("schema", {}).get("enum") or [None]:
            filters = {"base_year": base, **({"frequency": frequency} if frequency else {}), **defaults}
            first = await mospi._page(mcp, filters, 1)
            rows = first.get("data") or []
            if not rows:
                continue
            newest = rows[0]
            period = {}
            if "month" in newest and "month_code" in params:
                period = {"year": str(newest["year"]), "month_code": str(_month_number(newest["month"]))}
            elif "financial_year" in params and frequency != "Monthly" and len(rows) >= 100:
                period = {"financial_year": str(newest["year"])}
            out["samples"].append({"filters": {**filters, **period}, "rows": await mospi.data(mcp, {**filters, **period})})
    return out


def _filter_values(meta) -> dict:
    """The lists of values a metadata answer gives (`filter_values` or `data`; PLFS sends them as a
    JSON string inside `filter_values.data`)."""
    fv = (meta or {}).get("filter_values") or (meta or {}).get("data") or {}
    if isinstance(fv, dict) and isinstance(fv.get("data"), str):
        try:
            fv = json.loads(fv["data"])
        except ValueError:
            return {}
    elif isinstance(fv, dict) and isinstance(fv.get("data"), dict):
        fv = fv["data"]
    return fv if isinstance(fv, dict) else {}


def _month_number(name) -> int:
    from ..analysis.periods import MONTH_NAMES
    return MONTH_NAMES[name]


# ---------------------------------------------------------------- reading a probe

def _params(metadata) -> dict:
    return {p["name"]: p for p in metadata.get("api_params", [])}


def _bases(indicators, metadata) -> list:
    """Every base MoSPI names anywhere, newest first."""
    found = set()
    data = indicators.get("data")
    for x in (data.get("base_year", []) if isinstance(data, dict) else data or []):
        if isinstance(x, dict):
            found.add(x.get("base_year") or x.get("label"))
    found |= set(_params(metadata).get("base_year", {}).get("schema", {}).get("enum", []))
    return sorted((b for b in found if b), key=lambda b: b[:4], reverse=True)


def _number(text) -> float | None:
    try:
        value = float(str(text).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return value if value == value and abs(value) != float("inf") else None


def _bare(name) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _slug(text) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")


def _empty(v) -> bool:
    return v is None or str(v).strip() == ""


class Draft:
    def __init__(self, description: dict, review: list, facts: dict):
        self.description, self.review, self.facts = description, review, facts


def draft(p: dict, others=None) -> Draft:
    """A probe as a description, with what to review. `others`: the datasets whose field names
    it must not take (every described dataset but this one, by default)."""
    mcp = p["mcp"]
    key = mcp.lower()
    others = [d for d in (others if others is not None else DATASETS.values()) if d.key != key]
    if coded(p["indicators"]):
        return _draft_coded(p, key, others)
    params = _params(p["metadata"])
    review = []
    bases = _bases(p["indicators"], p["metadata"])
    samples = p["samples"]
    sampled = list(dict.fromkeys(s["filters"]["base_year"] for s in samples if s["rows"]))
    if set(bases) - set(sampled):
        review.append(f"bases listed but not sampled: {', '.join(b for b in bases if b not in sampled)}; "
                      f"the draft holds {', '.join(sampled)} -- which to take is a decision")
    elif len(sampled) > 1:
        review.append(f"{len(sampled)} bases, {', '.join(sampled)}, each its own series (they disagree where they "
                      "overlap): the draft holds them all -- which to take is a decision")

    # ---- required filters and frequencies
    required = [n for n, x in params.items() if x.get("required") and n not in SKIP_PARAMS]
    if len(bases) > 1 and "base_year" not in required:
        required.insert(0, "base_year")             # MoSPI picks a base when none is named
    freq_param = params.get("frequency", {}).get("schema", {}).get("enum", [])
    if len(freq_param) > 1 and "frequency" not in required:
        required.append("frequency")
    frequencies = {}
    for value in freq_param:
        if value in FREQUENCIES:
            frequencies[FREQUENCIES[value]] = value
        elif value == "Annually":
            frequencies["fy" if "financial_year" in params else "annual"] = value
    kind_of = {v: k for k, v in frequencies.items()}

    # ---- columns: each base's spelling of them as the newest base's
    newest = sampled[0]
    canonical = {}
    for s in samples:
        if s["filters"]["base_year"] == newest:
            for r in s["rows"][:1]:
                canonical.update({_bare(c): c for c in r})
    renames = {}
    for s in samples:
        for r in s["rows"][:1]:
            for c in r:
                if _bare(c) in canonical and canonical[_bare(c)] != c:
                    renames[c] = canonical[_bare(c)]
    rows_of = defaultdict(list)                     # base -> rows, columns as the newest base's
    kinds_of = defaultdict(set)
    for s in samples:
        b = s["filters"]["base_year"]
        kind = kind_of.get(s["filters"].get("frequency"), "monthly" if any("month" in r for r in s["rows"][:1]) else "annual")
        kinds_of[b].add(kind)
        rows_of[b] += [{renames.get(c, c): v for c, v in r.items()} for r in s["rows"]]
    if not frequencies:
        frequencies = {k: None for k in sorted({k for ks in kinds_of.values() for k in ks})}
    columns = [c for c in (rows_of[newest][0] if rows_of[newest] else {}) if c not in ("base_year",)]

    # ---- the figures: every column whose values are all numbers (blanks aside)
    figures, blanks, decimals = [], Counter(), 0
    for c in columns:
        if c in TIME_COLUMNS:
            continue
        values = [r.get(c) for b in sampled for r in rows_of[b]]
        given = [v for v in values if not _empty(v) and str(v).lower() != "nan"]
        if given and all(_number(v) is not None for v in given):
            figures.append(c)
            blanks[c] = len(values) - len(given)
            decimals = max(decimals, *(len(str(v).split(".")[1]) if "." in str(v) else 0 for v in given))
    fields = [c for c in columns if c not in figures and c not in TIME_COLUMNS]
    rounding = round(0.5 * 10 ** -decimals, 6)

    # ---- how the fields hang together, read on the newest base
    rows = rows_of[newest]
    name_words = {_bare(p["listing"].get("name", "")), *TOTAL_WORDS}
    dims, split_of, structure = {}, {}, []
    split = _split_column(rows, fields, name_words)
    if split:
        column, category, whole, owned = split
        # a column filled in one split only: a level inside that split's categories
        child_of = {}
        for f in fields:
            if f not in (column, category):
                where = {r.get(column) for r in rows if not _empty(r.get(f))}
                if len(where) == 1:
                    child_of[next(iter(where))] = f
        for t in owned:
            name = _slug(t)
            dims[name] = {"total": whole}
            structure.append((name, None))
            split_of[name] = (column, t, category)
            child = child_of.get(t)
            if child:
                sub = f"{name}_{_slug(child)}"
                dims[sub] = {"total": "all", "empty_is_total": True, "within": name}
                structure.append((sub, name))
                split_of[sub] = (column, t, child)
        review.append(f"`{column}` says which split a row is ({', '.join(owned)}; {whole} the whole): a field "
                      f"per split, each totalled at {whole}, never crossed -- name the fields")
    else:
        parents = _hierarchy(rows, fields)
        for f in fields:
            structure.append((f, parents.get(f)))
        top = [f for f in fields if f not in parents]
        for f in fields:
            if f in parents:
                dims[f] = {"total": "all", "empty_is_total": True, "within": parents[f]}
            else:
                total = _top_total(rows, f, fields, name_words)
                dims[f] = {"total": total or REVIEW}
                if not total:
                    review.append(f"{f}: no total found among its values")
        for f in top:
            childless = [v for v in {r.get(f) for r in rows} if not _empty(v) and v != dims[f]["total"]
                         and all(all(_empty(r.get(g)) for g in fields if g != f) for r in rows if r.get(f) == v)]
            for v in childless:
                dims[f].setdefault("contains", {})[v] = REVIEW
                review.append(f"{f} '{v}' has nothing under it: a separate index overlapping others? (`contains`)")
    # groupings: a value whose name is inside two of its siblings' names
    column_of = lambda name: split_of.get(name, (None, None, name))[2]
    parent_of = dict(structure)

    def ancestry(f):
        out = []
        while parent_of.get(f):
            f = parent_of[f]
            out.append(f)
        return out

    for f, parent in structure:
        # siblings share every level above (a skipped level is empty for all of them: WPI's
        # commodities with no sub-sub-group are siblings within their sub-group only)
        siblings = defaultdict(set)
        for r in rows:
            v = r.get(column_of(f))
            if not _empty(v) and (f not in split_of or r.get(split_of[f][0]) == split_of[f][1]):
                siblings[tuple(r.get(column_of(a)) for a in ancestry(f))].add(str(v).strip())
        for group in siblings.values():
            for v in group:
                word = re.compile(rf"(?<![\w]){re.escape(v)}(?![\w])", re.I)
                inside = [w for w in group if w != v and word.search(w)]
                if len(inside) >= 2:
                    dims[f].setdefault("contains", {})[v] = f"contains {' and '.join(sorted(inside))}"
                    review.append(f"{f} '{v}' looks like a grouping of {', '.join(sorted(inside))} (`contains`)")
    # what `holds` should name: each top level's values
    point = _categories({f: {str(r.get(column_of(f))).strip() for r in rows if not _empty(r.get(column_of(f)))
                             and (f not in split_of or r.get(split_of[f][0]) == split_of[f][1])}
                         for f, parent in structure if parent is None},
                        {f: d.get("total") for f, d in dims.items()})
    if point:
        review.append(point)

    # ---- names another dataset uses for something else
    taken = {f: d.key for d in others for f in d.dimensions}
    renamed = {f: f"{key}_{f}" for f in dims if f in taken}
    for f, new in renamed.items():
        review.append(f"field '{f}' is {taken[f]}'s: drafted as '{new}' -- name it")
    levels = {column_of(f): renamed.get(f, f) for f in dims} if not split else {}
    dims = {renamed.get(f, f): {**d, **({"within": renamed.get(d["within"], d["within"])} if "within" in d else {})}
            for f, d in dims.items()}
    split_of = {renamed.get(f, f): s for f, s in split_of.items()}
    structure = [(renamed.get(n, n), renamed.get(p_, p_) if p_ else None) for n, p_ in structure]
    # ---- the total and groupings spelt otherwise on older bases
    conform = defaultdict(dict)
    for name, d in dims.items():
        source = split_of.get(name, (None, None, {v: k for k, v in levels.items()}.get(name, name)))[2]
        if name in split_of:
            source = split_of[name][2]
        named = [d.get("total"), *d.get("contains", {})]
        for b in sampled[1:]:
            for v in {r.get(source) for r in rows_of[b]}:
                match = next((n for n in named if n and not _empty(v) and v != n and str(v).lower() == n.lower()), None)
                if match:
                    conform[name][v] = match

    # ---- the figures as indicators, one per base
    indicators, unit_of = {}, {}
    for c in figures:
        low = c.lower()
        unit_of[c] = "%" if re.search(r"growth|rate|inflation|percent|share", low) else "" if "index" in low else REVIEW
        if unit_of[c] == REVIEW:
            review.append(f"{c}: its unit can't be told from its name")
    for b in sampled:
        for c in figures:
            suffix = "" if re.fullmatch(r"index(_value)?|value", c.lower()) else re.sub(r"_?rate$", "", _slug(c))
            k = f"{key}{suffix}{'' if b == newest else b[:4]}"
            i = {"code": len(indicators) + 1, "base": b, "tables": sorted(kinds_of[b], key=list(TIME_OF).index),
                 "unit": unit_of[c], "name": f"{p['listing'].get('name', mcp)}, {c.replace('_', ' ')}, {b} base",
                 "means": REVIEW, "words": REVIEW}
            if b != newest:
                i["same_as"] = f"{key}{suffix}"
            indicators[k] = i
    if figures and all(u != "%" for u in unit_of.values()):
        review.append("an index with no rate beside it: MoSPI publishes no % change -- work one out (said so), or not?")
    for c, n in blanks.items():
        if n:
            review.append(f"{n} sampled rows have no {c}: not stored -- why (seasonal? not compiled?), said on the card")

    tables = {kind: {"columns": TIME_OF[kind] + [n for n, _ in structure],
                     "source": f"MoSPI {mcp}, {kind}"} for kind in sorted({k for ks in kinds_of.values() for k in ks},
                                                                    key=list(TIME_OF).index)}
    source = {"mcp": mcp, "required": required, "rounding": rounding}
    if any(frequencies.values()):
        source["frequencies"] = frequencies
    if renames:
        source["columns"] = renames
    if split:
        source["types"] = {t: n for n, (_, t, f) in split_of.items() if f == split[1]} | {split[2]: ""}
    if any(levels.get(s) != s for s in levels):
        source["levels"] = levels
    if conform:
        source["conform"] = dict(conform)
    listing = p["listing"]
    description = {
        "key": key, "name": mcp, "publisher": "MoSPI", "subject": REVIEW, "holds": REVIEW,
        "value_note": "a published index or rate; never add or average rows -- use the total rows",
        "cannot": REVIEW, "groups_mean": REVIEW, "describes": REVIEW, "describes_in": REVIEW,
        "web": {"survey": listing.get("name", mcp), "topic": REVIEW, "asks": REVIEW, "questions": [REVIEW]},
        "source": source, "tables": tables, "indicators": indicators, "dimensions": dims,
    }
    facts = {"bases": bases, "sampled": sampled, "figures": figures, "structure": structure, "split": split,
             "blanks": dict(blanks), "listing": listing.get("description", "")}
    return Draft(description, review, facts)


def _split_column(rows, fields, name_words):
    """(column, its categories' column, the whole, [the splits]) when one column says which split
    a row is: a few values, each owning its own categories, one of them the whole; else None."""
    for t in fields:
        values = [v for v in dict.fromkeys(r.get(t) for r in rows) if not _empty(v)]
        if not 2 <= len(values) <= 6:
            continue
        for c in fields:
            if c == t:
                continue
            owner = defaultdict(set)
            for r in rows:
                if not _empty(r.get(c)):
                    owner[r[c]].add(r[t])
            if not owner or any(len(o) > 1 for o in owner.values()):
                continue
            owned = defaultdict(set)
            for v, o in owner.items():
                owned[next(iter(o))].add(v)
            whole = [v for v in values if len(owned[v]) == 1 and _bare(next(iter(owned[v]))) in name_words | {_bare(v)}]
            if len(whole) == 1 and len(values) >= 3:
                return t, c, next(iter(owned[whole[0]])), [v for v in values if v != whole[0]]
    return None


def _hierarchy(rows, fields) -> dict:
    """{field: the field it sits inside}: the last earlier column giving each of its values one
    parent (an empty parent counting as one value: a skipped level)."""
    parents = {}
    for i, b in enumerate(fields):
        for a in reversed(fields[:i]):
            seen = defaultdict(set)
            for r in rows:
                if not _empty(r.get(b)):
                    seen[r[b]].add(None if _empty(r.get(a)) else r[a])
            if seen and all(len(s) == 1 for s in seen.values()) and any(None not in s for s in seen.values()):
                parents[b] = a
                break
    return parents


def _top_total(rows, f, fields, name_words):
    """The top level's total: a value with nothing under it, named as the dataset is, or General,
    All, Total, Overall."""
    for v in dict.fromkeys(r.get(f) for r in rows):
        if _empty(v) or _bare(v) not in name_words:
            continue
        if all(all(_empty(r.get(g)) for g in fields if g != f) for r in rows if r.get(f) == v):
            return v
    return None


# ---------------------------------------------------------------- a dataset of indicator codes

META_COLUMNS = {"indicator", "unit", "frequency", "year_type", "base_year", "series", "revision", "viz"}
MORE = "more"               # a comparison's third answer: MoSPI publishes more than was taken by hand
TOTAL_VALUES = {"allindia", "all", "total", "person", "ruralurban", "combined", "general", "overall"}
UNITS = {"%": "%", "₹": "₹", "rs": "₹", "₹crore": "₹ crore", "rscrore": "₹ crore", "": ""}


CATEGORIES_LISTED = 20      # a field of more values is named by its subtotals, if any


def _categories(values: dict, totals: dict) -> str | None:
    """A review point beside `holds`: the tick-box calls that pick a question's datasets and groups
    read the `holds` lines only, never the rows, so those lines name the categories people ask by.
    HCES's said "each item category" and not food: a question on food spending missed the group
    holding it (span case HP1, 1 of 2). Each field's values (its total left out); a longer field by
    its subtotals (a name ending in "total": HCES's "Food Total"; NFHS's "Total Fertility Rate" is
    none), else not at all (states: "by state" says it)."""
    parts = []
    for f, vs in values.items():
        vs = sorted((v for v in vs if v != totals.get(f)), key=str)
        subtotals = [v for v in vs if re.search(r"\btotal\W*$", v, re.I)]
        if 1 < len(vs) <= CATEGORIES_LISTED:
            parts.append(f"{f}: {', '.join(vs)}")
        elif subtotals:
            parts.append(f"{f}: {', '.join(subtotals)} (and {len(vs) - len(subtotals)} more)")
    if not parts:
        return None
    return ("holds, and each group's holds: the tick-box calls see these lines, never the rows -- name the "
            "categories people ask by (never a span case's answer: leak.json): " + "; ".join(parts))


def _is_total(value) -> bool:
    """A total's name: All India, Total..., or one with its word in brackets (NFHS's "Rural + Urban
    (Combined)")."""
    text = str(value).strip()
    outside, inside = re.sub(r"[(].*?[)]", "", text), re.findall(r"[(](.*?)[)]", text)
    return (any(_bare(t) in TOTAL_VALUES for t in (text, outside, *inside))
            or text.lower().startswith("total "))


def _kind(rows, said="") -> tuple[str, str | None]:
    """(the kind of table rows make, what to review about it, or None). A split year ("2023-24")
    is July-June where its rows say agricultural year, April-March where they say financial; else
    by what MoSPI's own text about the dataset (`said`) names, one kind only; else April-March, to
    check (HCES's survey years run August to July, said nowhere in its rows)."""
    if any(not _empty(r.get("month")) for r in rows):
        return "monthly", None
    if any(not _empty(r.get("quarter")) for r in rows):
        return "quarterly", None
    years = {str(r.get("year")) for r in rows if not _empty(r.get("year"))}
    split = [y for y in years if re.fullmatch(r"\d{4}-\d{2}", y)]
    if not split:
        return "annual", ("years written like 'PLFS 2025': read as calendar years"
                          if any(not y.isdigit() for y in years) else None)
    types = " ".join(str(r.get("year_type") or "") for r in rows).lower()
    if "agri" in types:
        return "julyjune", None
    if "financ" in types or "fiscal" in types:
        return "fy", None
    said = said.lower()
    fin, agri = bool(re.search(r"financial|fiscal|april", said)), bool(re.search(r"agricultur|july", said))
    if fin and not agri:
        return "fy", None
    if agri and not fin:
        return "julyjune", None
    return "fy", "years written like '2023-24', their months not said: read as April-March -- check (a survey year can run otherwise)"


def _unit(raw_units, name) -> tuple[str, str | None]:
    """(our unit, what to review or None), from the rows' unit column, else the indicator's name."""
    units = {re.sub(r"[\s.]", "", str(u).lower()) for u in raw_units}
    if len(units) > 1:
        return REVIEW, f"several units {sorted(raw_units)}"
    u = next(iter(units), None)
    if u is not None:
        if u in ("%", "percent", "per cent"):
            return "%", None
        if u in ("₹", "rs", "rupees", "inr"):
            return "₹", None
        if u in ("₹crore", "rscrore", "crore"):
            return "₹ crore", None
        if u in ("₹lakh", "rslakh", "lakh"):
            return "₹ crore", "₹ lakh: store in ₹ crore (÷ 100)"
        if u in ("kg", "kgs", "kilogram", "kilograms"):
            return "kg", None
        if u in ("-", "", "index", "ratio"):
            return "", None
        return REVIEW, f"unit {sorted(raw_units)[0]!r}: not one the desk writes yet"
    n = name.lower()
    if re.search(r"per ?cent|%|\brate\b|ratio\b|\binflation\b|\bgrowth\b", n):
        return "%", None
    if re.search(r"\brs\b|rs\.|₹|rupee|wage|earning|salary", n):
        return "₹", None
    if "index" in n:
        return "", None
    return REVIEW, "no unit given, none in its name"


GRID_FIELD = "figures_for"      # the drafted name of the field a grid of figures is for


def _base_of(sample) -> str | None:
    """The base a sample is on: its filter (base_year, or base_year_code), else its rows' one base."""
    f = sample["filters"]
    if f.get("base_year") or f.get("base_year_code"):
        return str(f.get("base_year") or f.get("base_year_code"))
    got = {str(r.get("base_year")).strip() for r in sample["rows"] if not _empty(r.get("base_year"))}
    return got.pop() if len(got) == 1 else None


def _grid(figures) -> dict:
    """{column: {"figure": its figure, GRID_FIELD: its group}} when the figure columns are every
    figure for every group, named "<figure>_<group>" (index_al, index_rl, inflation_al,
    inflation_rl); else {}."""
    parts = [c.split("_", 1) for c in figures]
    if not all(len(x) == 2 for x in parts):
        return {}
    firsts, seconds = {x[0] for x in parts}, {x[1] for x in parts}
    if len(firsts) < 2 or len(seconds) < 2 or len(parts) != len(firsts) * len(seconds):
        return {}
    return {c: {"figure": a, GRID_FIELD: b} for c, (a, b) in zip(figures, parts)}


def _total_and_groups(per, label_of) -> dict:
    """{a code's label: (another's label, the field)}: two codes of the same figures, the other's
    rows by one field more (CPIALRL: 1 the general index, 2 its groups by `group`) -- the first's
    rows are that field's total. Only where the first's name says it is everything ("General
    Index"): HCES's MPCE and MPCE by household type are two indicators, kept apart."""
    out = {}
    for a, i in per.items():
        if not re.search(r"\b(general|overall|all|total|headline|combined)\b", label_of[a]["name"], re.I):
            continue
        for b, j in per.items():
            if a == b or i["figures"] != j["figures"] or i["kinds"] != j["kinds"] or b in out                     or a in {g for g, _ in out.values()}:
                continue
            fa, fb = (set(x for v in k["fields"].values() for x in v) for k in (i, j))
            if fa < fb and len(fb - fa) == 1:
                out[a] = (b, (fb - fa).pop())
    return out


def _draft_coded(p, key, others) -> Draft:
    mcp, review = p["mcp"], []
    listing = coded(p["indicators"])
    label_of = {str(i["code"]) + "".join(f"_{k}{v}" for k, v in i["filters"].items()): i for i in listing}
    params = {}
    for m in [p.get("metadata") or {}, *(p.get("indicator_metadata") or {}).values()]:
        params.update(_params(m or {}))
    bases = sorted({b for s in p["samples"] if (b := _base_of(s))}, key=lambda b: b[:4], reverse=True)
    newest = bases[0] if bases else None
    # the base asked by another name (CPIALRL: base_year_code; MoSPI refuses base_year)
    base_filter = next((n for s in p["samples"] for n in ("base_year_code",) if s["filters"].get(n)), None)

    said = " ".join([str(p["listing"].get("description", "")), str(p["indicators"].get("_note", "")),
                     *(str((m or {}).get("parameter_notes", "")) for m in (p.get("indicator_metadata") or {}).values())])
    notes = defaultdict(list)                       # a review point -> the indicators it is about

    # ---- each indicator: its figures, fields and kinds of table, from its samples
    per, values, empties = {}, defaultdict(set), Counter()
    unasked, filled = defaultdict(set), defaultdict(set)    # breakdowns empty in a sample; given in one
    for s in p["samples"]:
        rows, label = s["rows"], s.get("indicator")
        if not rows or label not in label_of:
            continue
        cols = list(dict.fromkeys(c for r in rows for c in r))
        blank = lambda v: _empty(v) or str(v).strip().lower() in ("nan", "-", "na", "n.a.", "..")
        given = lambda c: [r.get(c) for r in rows if not blank(r.get(c))]
        figures = [c for c in cols if c not in TIME_COLUMNS | META_COLUMNS and given(c)
                   and all(_number(v) is not None for v in given(c))]
        # a column blank throughout beside a figure sharing its name's word (NAS's constant_price,
        # "nan" where MoSPI publishes current prices only) is that figure's pair, not a field
        empty_pairs = [c for c in cols if c not in figures and not given(c) and any(
            set(c.split("_")) & set(f.split("_")) for f in figures)]
        for c in empty_pairs:
            notes[f"{c} blank in every row: published for the other measure only"].append(label)
        figures += empty_pairs
        fields = [c for c in cols if c not in TIME_COLUMNS | META_COLUMNS and c not in figures and given(c)
                  and len({str(r.get(c)) for r in rows}) > 1]
        single = [c for c in cols if c not in TIME_COLUMNS | META_COLUMNS and c not in figures and c not in fields
                  and given(c) and len({str(r.get(c)) for r in rows}) == 1]
        for f in fields:
            values[f] |= {str(r.get(f)).strip() for r in rows if not _empty(r.get(f))}
            empties[f] += sum(1 for r in rows if _empty(r.get(f)))
        # a column empty in every row, with a filter of its name: a breakdown this request didn't ask for
        for c in cols:
            if c not in META_COLUMNS and all(_empty(r.get(c)) for r in rows) and f"{c}_code" in params:
                unasked[label].add(c)
            elif any(not _empty(r.get(c)) for r in rows):
                filled[label].add(c)
        kind, note = _kind(rows, said)
        if note:
            notes[note].append(label)
        units = {str(r.get("unit")).strip() for r in rows if not _empty(r.get("unit"))}
        i = per.setdefault(label, {"kinds": [], "fields": {}, "figures": set(), "units": set(), "bases": set(),
                                   "decimals": 0, "single": {}, "months_in": {}, "given": defaultdict(set)})
        base = _base_of(s)
        i["given"][base] |= {c for c in figures if given(c)}
        # months written inside split years (CPIALRL's 1986-87 base: "2024-2025", December)
        if kind == "monthly" and any(re.fullmatch(r"\d{4}-\d{2,4}", str(r.get("year") or "").strip()) for r in rows):
            i["months_in"][base] = "julyjune"
            notes["months written in split years ('2024-2025', December): read as July-June years (months_in) "
                  "-- check against a month known"].append(label)
        # a figure 0 in every row of a group, and not elsewhere: MoSPI's blank (CPIALRL: Delhi's
        # agricultural labourers' index, 0.00 every month)
        for c in figures:
            for f in fields:
                at = defaultdict(list)
                for r in rows:
                    if not blank(r.get(c)):
                        at[str(r.get(f)).strip()].append(_number(r.get(c)))
                zero = sorted(v for v, xs in at.items() if xs and all(x == 0 for x in xs))
                if zero and len(zero) < len(at):
                    notes[f"{c} is 0 in every row of {f} {', '.join(zero)}: MoSPI's blank? (zero_is_blank: it and "
                          "the figures beside it not stored)"].append(label)
        i["single"].setdefault(kind, set()).update(single)
        i["decimals"] = max(i["decimals"], *(len(str(v).split(".")[1]) if "." in str(v) else 0
                                             for c in figures for v in given(c)), 0)
        if kind not in i["kinds"]:
            i["kinds"].append(kind)
        i["fields"].setdefault(kind, [])
        i["fields"][kind] = list(dict.fromkeys(i["fields"][kind] + fields))
        i["figures"] |= set(figures)
        i["units"] |= units
        if base:
            i["bases"].add(base)
    # a column with one value in an indicator's rows that is a field of another (HCES's imputation:
    # its fractile and quantity tables are without imputation only): kept, a setting at one value
    varied = {f for i in per.values() for fs in i["fields"].values() for f in fs}
    for label, i in per.items():
        for kind, cs in i.pop("single").items():
            i["fields"][kind] = list(dict.fromkeys(i["fields"][kind] + [c for c in cs if c in varied]))
    for note in [n for n in notes if n.endswith(" blank in every row: published for the other measure only")]:
        c = note.split(" ", 1)[0]
        notes[note] = [label for label in notes[note] if not any(c in g for g in per[label]["given"].values())]
        if not notes[note]:
            del notes[note]
    for label, cs in unasked.items():
        for c in sorted(cs - filled[label]):
            notes[f"breakdown {c} not sampled (empty unless {c}_code is given): a table of its own?"].append(label)
    unsampled = [label for label in label_of if label not in per]
    if unsampled:
        review.append(f"indicators with no rows sampled (MoSPI refused, or needs a filter): {', '.join(unsampled)}")
    # "indicators 1=LFPR, ..., 5=Employment conditions" in MoSPI's notes: a code its list lacks
    have = {int(i["code"]) for i in label_of.values()}
    absent = dict.fromkeys(f"{c} ({n.strip()})" for m in re.finditer(r"indicators?\b([^.]*)", said)
                           for c, n in re.findall(r"\b(\d{1,2})\s*=\s*([A-Za-z][^,;=]*?)(?=,|;|$|\s+\d{1,2}\s*=)", m[1])
                           if int(c) not in have and int(c) < max(have, default=0))
    if absent:
        review.append(f"MoSPI's notes name indicators its list leaves out: {', '.join(dict.fromkeys(absent))} -- probe them by code")
    others_sampled = {n: x["schema"]["enum"][1:] for n, x in params.items()
                      if x.get("required") and n not in SKIP_PARAMS and n not in ("indicator_code", "base_year", "frequency", "frequency_code")
                      and len((x.get("schema") or {}).get("enum") or []) > 1}
    for n, rest in others_sampled.items():
        review.append(f"{n}: only its first value sampled; also {', '.join(map(str, rest))} -- what are they?")

    # ---- several figure columns a row: one measure (NAS's current_price, constant_price)
    measures, grid = {}, {}
    for label, i in per.items():
        if len(i["figures"]) > 1:
            words = [set(f.split("_")) for f in i["figures"]]
            shared = set.intersection(*words)
            cells = _grid(i["figures"])
            if cells and not shared:
                # figures x groups (CPIALRL: index and inflation, for al and rl): an indicator per
                # figure, the groups a field ([source.figures])
                grid.update(cells)
                i["grid"] = sorted({c["figure"] for c in cells.values()})
                for kind in i["fields"]:
                    i["fields"][kind] = [*i["fields"][kind], GRID_FIELD]
            elif shared:
                name = sorted(shared)[0] + "s"
                measures[name] = sorted(f.replace(f"_{sorted(shared)[0]}", "") for f in i["figures"])
                for kind in i["fields"]:
                    i["fields"][kind] = [name, *i["fields"][kind]]
                i["measure"] = name
            else:
                review.append(f"indicator {label}: figures {sorted(i['figures'])} a row, no word shared -- one indicator each?")

    # ---- the fields: each one's total among its values, or none
    dims = {}
    for name, vs in measures.items():
        dims[name] = {"role": "measure", "default": vs[0], "no_total": REVIEW, "side_by_side": REVIEW}
        review.append(f"{name}: figures {', '.join(vs)} on one row: a measure, never mixed -- which is the default?")
    if grid:
        figures = sorted({c["figure"] for c in grid.values()})
        groups = sorted({c[GRID_FIELD] for c in grid.values()})
        dims[GRID_FIELD] = {"total": REVIEW}
        review.append(f"figures {', '.join(sorted(grid))} a row: {', '.join(figures)} each its own indicator (`figure`), "
                      f"for {', '.join(groups)}: the groups of a field, drafted '{GRID_FIELD}' -- name it and its values "
                      "(what do they stand for?); a total of them, or none published (totals_not_published)?")
    taken = {f: d.key for d in others for f in d.dimensions}
    for f in values:
        total = next((v for v in sorted(values[f]) if _is_total(v)), None)
        d = {"total": total or (REVIEW if not empties[f] else "all")}
        if empties[f]:
            d["empty_is_total"] = True
        if not total and not empties[f]:
            review.append(f"{f}: no total among its {len(values[f])} values ({', '.join(sorted(values[f])[:4])}...): "
                          "a setting (a measure or band, with a default), or a total not published?")
        if f in taken:
            review.append(f"field '{f}' is {taken[f]}'s too: the same meaning and values (conform), or a name apart?")
        dims[f] = d
    point = _categories(values, {f: d.get("total") for f, d in dims.items()})
    if point:
        review.append(point)

    # ---- the indicators, one per code and base
    indicators, kinds_all = {}, []
    rounding_of = {label: round(0.5 * 10 ** -i["decimals"], 6) for label, i in per.items()}
    rounding = Counter(rounding_of.values()).most_common(1)[0][0] if rounding_of else 0.05
    joined = _total_and_groups(per, label_of)
    for total, (groups, f) in joined.items():
        name = label_of[total]["name"]
        dims.setdefault(f, {})
        dims[f].update({"total": name.lower(), "empty_is_total": True})
        review.append(f"codes {label_of[total]['code']} ({name}) and {label_of[groups]['code']} "
                      f"({label_of[groups]['name']}): the same figures, the second by {f} as well -- one indicator of "
                      f"both codes, the first's rows {f}'s total '{name.lower()}'? (check it lies between the groups)")
    for label, i in per.items():
        if label in {g for g, _ in joined.values()}:
            continue
        meta = label_of[label]
        codes = [meta["code"], label_of[joined[label][0]]["code"]] if label in joined else meta["code"]
        if label in joined:
            i = {**i, "fields": per[joined[label][0]]["fields"], "bases": i["bases"] | per[joined[label][0]]["bases"]}
        unit, note = _unit(i["units"], meta["name"])
        if note:
            notes[note].append(label)
        for b in sorted(i["bases"], key=lambda b: b[:4], reverse=True) or [None]:
            for figure in i.get("grid") or [None]:
                if figure and not any(c.startswith(f"{figure}_") for c in i["given"].get(b, ())):
                    notes[f"{figure} not published on the {b} base"].append(label)
                    continue
                k = f"{key}{label.replace('_', '')}{figure or ''}{'' if b in (None, newest) else b[:4]}"
                kinds = sorted(i["kinds"], key=list(TIME_OF).index)
                kinds_all += kinds
                fields = {kd: i["fields"][kd] for kd in kinds}
                entry = {"code": codes, "tables": kinds,
                         "fields": fields if len({tuple(v) for v in fields.values()}) > 1 else fields[kinds[0]],
                         "unit": unit if not figure else _unit(set(), figure)[0],
                         "name": meta["name"] + (f": {figure}" if figure else ""),
                         "means": meta["definition"] or REVIEW, "words": REVIEW}
                if figure:
                    entry["figure"] = figure
                if i["months_in"].get(b):
                    entry["months_in"] = i["months_in"][b]
                if meta["filters"]:
                    entry["filters"] = meta["filters"]
                if rounding_of[label] != rounding:
                    entry["rounding"] = rounding_of[label]
                if b:
                    entry["base"] = b
                    if b != newest:
                        entry["same_as"] = f"{key}{label.replace('_', '')}{figure or ''}"
                indicators[k] = entry
    if len(bases) > 1:
        review.append(f"{len(bases)} bases, {', '.join(bases)}, each its own series: which to take is a decision")
    kinds_all = sorted(set(kinds_all), key=list(TIME_OF).index)
    tables = {kd: {"columns": TIME_OF[kd] + list(dict.fromkeys(f for i in per.values() for f in i["fields"].get(kd, []))),
                   "source": f"MoSPI {mcp}, {kd}"} for kd in kinds_all}
    required = [n for n, x in params.items() if x.get("required") and n not in SKIP_PARAMS and n != "indicator_code"]
    # each point once, naming its indicators
    for note, labels in notes.items():
        labels = list(dict.fromkeys(labels))
        review.append(f"{note} -- indicator{'s' if len(labels) > 1 else ''} {', '.join(labels)}")
    description = {
        "key": key, "name": mcp, "publisher": "MoSPI", "subject": REVIEW, "holds": REVIEW,
        "value_note": REVIEW, "cannot": REVIEW, "groups_mean": REVIEW, "describes": REVIEW, "describes_in": REVIEW,
        "web": {"survey": p["listing"].get("name", mcp), "topic": REVIEW, "asks": REVIEW, "questions": [REVIEW]},
        "source": {"mcp": mcp, "required": required, "rounding": rounding,
                   **({"base_filter": base_filter} if base_filter else {}),
                   **({"figures": grid} if grid else {})},
        "tables": tables, "indicators": indicators, "dimensions": dims,
    }
    facts = {"bases": bases, "sampled": bases, "per": per, "labels": label_of, "measures": measures,
             "blanks": {}, "listing": p["listing"].get("description", "")}
    return Draft(description, review, facts)


def compare_coded(d: Draft, hand) -> list[tuple]:
    """[(fact, same?, the draft's, the hand-written's)] for a dataset of indicator codes, code by
    code: unit, kinds of table, fields (MoSPI's columns read through the hand-written's renames),
    bases. Fields' names are the hand-written's where it renames MoSPI's."""
    out = []
    rename = hand.source.get("columns", {})
    codes_of = lambda i: [*(i["code"] if isinstance(i["code"], list) else [i["code"]]), *i.get("codes", {}).values()]
    by_code = defaultdict(list)
    for k, i in hand.indicators.items():
        for c in set(codes_of(i)):
            by_code[int(c)].append(i)
    mine = defaultdict(list)
    for i in d.description["indicators"].values():
        for c in set(codes_of(i)):
            mine[int(c)].append(i)
    # the field a grid of figures is for, as the hand-written names it
    theirs = {f for spec in hand.source.get("figures", {}).values() for f in spec if f != "figure"}
    rename = {**rename, **({GRID_FIELD: theirs.pop()} if len(theirs) == 1 else {})}
    for name in ("base_filter", "figures"):
        a, b = d.description["source"].get(name), hand.source.get(name)
        if name == "figures":
            a = {c: x["figure"] for c, x in (a or {}).items()}
            b = {c: x["figure"] for c, x in (b or {}).items()}
        out.append((name.replace("_", " "), a == b, a, b))
    out.append(("required filters", sorted(d.description["source"]["required"]) == sorted(hand.source.get("required", [])),
                sorted(d.description["source"]["required"]), sorted(hand.source.get("required", []))))
    out.append(("rounding", d.description["source"]["rounding"] == hand.source.get("rounding"),
                d.description["source"]["rounding"], hand.source.get("rounding")))
    out.append(("codes", sorted(mine) == sorted(by_code), sorted(mine), sorted(by_code)))

    def norm_unit(u):
        return {"₹ crore": "₹ crore"}.get(u, u)

    def fields_of(i):
        f = i.get("fields") or []
        return set(f if isinstance(f, list) else [x for v in f.values() for x in v])

    def state(drafted, written):
        """True the same; MORE where MoSPI publishes more than was taken (a choice); else False."""
        return True if drafted == written else MORE if drafted > written else False

    for code in sorted(set(mine) & set(by_code)):
        h, m = by_code[code], mine[code]
        out.append((f"code {code}: unit", {norm_unit(i["unit"]) for i in m} == {i["unit"] for i in h},
                    sorted({i["unit"] for i in m}), sorted({i["unit"] for i in h})))
        kinds = {k for i in m for k in i["tables"]}, {k for i in h for k in i["tables"]}
        out.append((f"code {code}: kinds of table", state(*kinds), sorted(kinds[0]), sorted(kinds[1])))
        # MoSPI's columns as the hand-written names them, and as an indicator renames one for itself
        # (PLFS's enterprise type, the share in one table and kept as itself in another; HCES's item
        # category, the share): MoSPI's name stays only where a table of the code keeps it
        own = {k: v for i in h for k, v in i.get("rename", {}).items()}
        drafted = {rename.get(f, f) for i in m for f in fields_of(i)}
        drafted |= {own[f] for f in drafted if f in own}
        written = {f for i in h for f in fields_of(i)} or set(
            c for t in hand.tables.values() for c in t["columns"] if c not in {c for cs in TIME_OF.values() for c in cs})
        drafted -= {f for f in own if f not in written}
        out.append((f"code {code}: fields", state(drafted, written), sorted(drafted), sorted(written)))
        bases = {str(i.get("base")) for i in m}, {str(i.get("base")) for i in h}
        out.append((f"code {code}: bases", state(*bases), sorted(bases[0]), sorted(bases[1])))
        split = {i.get("months_in") for i in m} - {None}, {i.get("months_in") for i in h} - {None}
        if any(split):
            # (a base MoSPI publishes and the description does not take: more at MoSPI, as its base)
            more = bases[0] > bases[1] and split[0] > split[1]
            out.append((f"code {code}: months in split years", True if split[0] == split[1] else MORE if more else False,
                        sorted(split[0]), sorted(split[1])))
    return out


# ---------------------------------------------------------------- writing it out

def _value(v) -> str:
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_value(x)}" for k, x in v.items()) + " }"
    raise TypeError(type(v))


def _key(k) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", str(k)) else json.dumps(str(k), ensure_ascii=False)


def to_toml(d: Draft) -> str:
    """The draft as a description file: what to review first, as comments, then its keys."""
    desc = d.description
    lines = ["# DRAFT by release/importer.py: review every REVIEW and each point below before it is used.",
             *(f"#   - {r}" for r in d.review), ""]
    for k, v in desc.items():
        if not isinstance(v, dict):
            lines.append(f"{k} = {_value(v)}")
    for section in ("web", "source"):
        lines += ["", f"[{section}]"]
        nested = {k: v for k, v in desc[section].items() if isinstance(v, dict) and all(isinstance(x, dict) for x in v.values())}
        lines += [f"{k} = {_value(v)}" for k, v in desc[section].items() if k not in nested]
        for k, v in nested.items():
            for sub, x in v.items():
                lines += ["", f"[{section}.{k}.{_key(sub)}]", *(f"{_key(a)} = {_value(b)}" for a, b in x.items())]
    for group in ("tables", "indicators", "dimensions"):
        for name, x in desc[group].items():
            lines += ["", f"[{group}.{_key(name)}]", *(f"{_key(a)} = {_value(b)}" for a, b in x.items())]
    lines += ["", "# [examples]: REVIEW -- in this dataset's groups, never an eval or span case's answer"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- against a hand-written description

def compare(d: Draft, hand) -> list[tuple]:
    """[(fact, same?, the draft's, the hand-written's)]: each structural fact, fields matched by
    position (names are a person's choice, and reported apart)."""
    desc, out = d.description, []

    def fact(name, mine, theirs):
        out.append((name, mine == theirs, mine, theirs))

    hs, ds = hand.source, desc["source"]
    fact("required filters", sorted(ds["required"]), sorted(hs.get("required", [])))
    fact("rounding", ds["rounding"], hs.get("rounding"))
    fact("kinds of table", sorted(desc["tables"]), sorted(hand.tables))
    hand_bases = sorted({i["base"] for i in hand.indicators.values()}, reverse=True)
    fact("bases (the hand-written's taken)", [b for b in d.facts["sampled"] if b in hand_bases], hand_bases)
    mine = sorted((i["base"], i["unit"], bool(i.get("same_as"))) for i in desc["indicators"].values()
                  if i["base"] in hand_bases)
    published = sorted((i["base"], i["unit"], bool(i.get("same_as"))) for k, i in hand.indicators.items()
                       if not i.get("note"))         # a figure worked out from another isn't MoSPI's
    fact("indicators published (base, unit, older base)", mine, published)
    fact("a rate to work out flagged", any("no rate beside it" in r for r in d.review),
         any(i.get("note") for i in hand.indicators.values()))
    hd, dd = list(hand.dimensions), list(desc["dimensions"])
    fact("number of fields", len(dd), len(hd))
    position = dict(zip(dd, hd))
    for a, b in position.items():
        x, y = desc["dimensions"][a], hand.dimensions[b]
        fact(f"field {b}: total", x.get("total"), y.get("total"))
        fact(f"field {b}: an empty value is its total", bool(x.get("empty_is_total")), bool(y.get("empty_is_total")))
        fact(f"field {b}: inside", position.get(x.get("within")) if x.get("within") else None, y.get("within"))
        fact(f"field {b}: groupings", sorted(x.get("contains", {})), sorted(y.get("contains", {})))
    fact("fields named apart from another dataset's", sorted(k for k, v in ds.get("levels", {}).items() if k != v),
         sorted(k for k, v in hs.get("levels", {}).items() if k != v))
    fact("older bases' column names", ds.get("columns", {}), hs.get("columns", {}))
    fact("spellings conformed", {f: sorted(v) for f, v in ds.get("conform", {}).items()},
         {position_of(position, f): sorted(v) for f, v in hs.get("conform", {}).items()})
    fact("split column (its splits)", sorted(ds.get("types", {})), sorted(hs.get("types", {})))
    from .sources import source
    said = "seasonal" in (source(hand.key).__doc__ or "")
    fact("rows without a figure noticed", any(n for n in d.facts["blanks"].values()), said)
    out.append(("field names (a person's)", None, dd, hd))
    return out


def position_of(position, hand_field):
    return next((a for a, b in position.items() if b == hand_field), hand_field)
