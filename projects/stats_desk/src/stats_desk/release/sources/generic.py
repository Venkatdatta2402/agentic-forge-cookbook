"""The generic source: a dataset's rows as clean tables from its description alone, with no module
of its own (plan step 3, part 2; DESIGN.md §3.4). A dataset whose description the importer drafted
and a person reviewed (release/importer.py, datasets/README.md) is built by this; a dataset with
quirks no description says (PLFS's unstated ages, NAS's several estimates a year, WPI's worked-out
inflation) keeps a module of its own, release/sources/<key>.py, which `sources.source` prefers.

What it reads from the description, nothing else:

  [source] mcp, columns      MoSPI's dataset, and its columns as our fields; `other_columns`: those
                             that are no field (indicator, unit)
  [source] units             MoSPI's unit -> ours: each row's must be its indicator's (a table
                             turning to ₹ lakh stops the build)
  [source] blanks            how MoSPI writes a figure it doesn't publish ("-", "nan"): not stored,
                             counted on the card
  [source.conform.<field>]   MoSPI's spellings -> ours; an empty value is the field's total where
                             the field says `empty_is_total`
  [source] copies            groups whose rows are known copies of another group's (below)
  each indicator             `code` (a list: one download each, their rows one table: CPIALRL's
                             general index, code 1, is the total of its groups, code 2), `tables`
                             (kinds of year), `fields`, `filters` (per kind), `rename` (its own
                             column names), `base` (filtered as `[source] base_filter`, default
                             base_year), `totals_not_published`, `figure` (below), `months_in`
                             (below)
  [source] frequencies       a kind of table -> MoSPI's value of `frequency_filter` (default
                             "frequency"), when one indicator comes in several
  [source.figures]           several figures a row (CPIALRL: index_al, index_rl, inflation_al,
                             inflation_rl): each column -> the figure it is and its fields' values
                             ({ figure = "index", labourers = "agricultural labourers" }); an
                             indicator takes the columns of its `figure`, a row each
  [source] zero_is_blank     figures MoSPI writes as 0 when it doesn't publish them (an index of 0:
                             CPIALRL's Delhi, agricultural labourers): blank, and so is every
                             figure of those fields' values on that row (its inflation, "0")
  `months_in`                months whose year is written as a split year of this kind ("julyjune":
                             CPIALRL's 1986-87 base, "2019-2020 January" is January 2020)
  [source] not_published     figures MoSPI writes that can't be right, each named once found
                             ({ table, where, why }; a value of `where` may be a list): not stored,
                             said on the card (CPIALRL: Delhi's rural labourers' general inflation,
                             June-October 2025, "0" while every group rose 1-6%; typed slips such as
                             Assam's 9,909 between 896 and 912). A named one no longer there is said
                             by the build
  [source] repeats           rows of one code repeating a figure another code is the download for
                             ({ code, base?, where, why }, `where` on MoSPI's columns): not used, said on
                             the card (CPIALRL's group download gives a general index of its own,
                             differing from the general download's in 23 months)

One download a code (and base and kind, where those are filtered): its every row, all years.
Kinds of table: one period a year, any kind (calendar years, July-June, April-March,
August-July: `periods.FREQUENCIES`), and months. Quarters of a split year are a hand-written
source's (NAS's and PLFS's are stored as calendar quarters, each its own way).

What stops the build, each a thing a description must then say:
  - a column the description doesn't name, or a value in a field the indicator's table doesn't
    hold (MoSPI added a breakdown)
  - a unit not the indicator's, a figure that is no number nor a blank, a year not of its kind
  - two copies of one row that disagree
  - copied blocks: two groups publishing the same figures throughout (five or more, not all
    alike) that differ in a field other than a measure (with and without imputation can be the
    same where nothing was imputed). HCES's 2022-23 rural spending by item, without imputation,
    gives Goa, Gujarat, Haryana, Himachal Pradesh, Jharkhand and Karnataka the figures of Andhra
    Pradesh, Arunachal Pradesh, Assam, Bihar, Chhattisgarh and Delhi (their food and non-food
    totals add to the other state's MPCE, not their own). Which of a pair is wrong can't be told
    from the rows: the description names it (`copies`), and it is dropped, said on the card. A
    named copy that no longer is one (MoSPI corrected it) is kept, and the build says so.
"""

import math
from collections import defaultdict
from pathlib import Path

from ...analysis.periods import FREQUENCIES, MONTH_NAMES
from ..store import StoreError, Table
from ..update import Job, Raw

KINDS = {f.name: f for f in FREQUENCIES}


ZERO = "(zero)"                # a figure `zero_is_blank` says isn't one: counted apart from blanks


def _in_words(where) -> str:
    """A `where` of named figures as a reader says it: its values, then its months ("June-October
    2025", "May 2022")."""
    import calendar
    parts = [str(v) for k, v in where.items() if k not in ("year", "month")]
    months = where.get("month")
    if months is not None:
        ms = months if isinstance(months, list) else [months]
        name = lambda m: calendar.month_name[int(m)]
        run = all(int(b) == int(a) + 1 for a, b in zip(ms, ms[1:]))
        said = (f"{name(ms[0])}-{name(ms[-1])}" if run and len(ms) > 1 else ", ".join(map(name, ms)))
        parts.append(f"{said} {where['year']}" if "year" in where else said)
    elif "year" in where:
        parts.append(str(where["year"]))
    return ", ".join(parts)


def _zero(v) -> bool:
    try:
        return float(str(v).replace(",", "")) == 0
    except ValueError:
        return False
BLOCK = 5               # a copied block: at least this many figures, more than two of them different


class Generic:
    __doc__ = __doc__

    def __init__(self, dataset):
        self.ds = dataset
        self.mcp = dataset.source["mcp"]
        self.columns = dataset.source.get("columns", {})
        self.known = set(self.columns) | set(dataset.source.get("other_columns", [])) | {"value"}
        self.units = dataset.source.get("units", {})
        self.blanks = {str(b).strip().lower() for b in dataset.source.get("blanks", [])} | {"", "nan"}
        self.conform = dataset.source.get("conform", {})
        self.figures = dataset.source.get("figures", {})
        self.known |= set(self.figures)
        self.zero_blank = set(dataset.source.get("zero_is_blank", []))

    # ---------------------------------------------------------------- downloads

    def _filters(self, key, kind) -> dict:
        i = self.ds.indicators[key]
        own = i.get("filters", {})
        own = own.get(kind, {}) if any(isinstance(v, dict) for v in own.values()) else own
        base = {self.ds.source.get("base_filter", "base_year"): i["base"]} if i.get("base") else {}
        out = {"indicator_code": str(i["code"]), **base, **own}
        freqs = self.ds.source.get("frequencies", {})
        if kind in freqs:
            out[self.ds.source.get("frequency_filter", "frequency")] = freqs[kind]
        return {k: str(v) for k, v in out.items()}

    def _jobs(self) -> dict:
        """{job name: (Job, [(indicator key, kind)])}: one download for every indicator and kind
        whose filters are the same (one code's every kind of table, unless its kinds are filtered);
        an indicator of several codes, one download a code."""
        out = {}
        for key, i in self.ds.indicators.items():
            for kind in i["tables"]:
                for code in (i["code"] if isinstance(i["code"], list) else [i["code"]]):
                    filters = {**self._filters(key, kind), "indicator_code": str(code)}
                    name = "I" + "_".join(str(v).replace(",", "-") for k, v in filters.items())
                    job, used = out.setdefault(name, (Job(name, filters, f"{self.ds.name} {key} ({kind})"), []))
                    used.append((key, kind))
        return out

    async def jobs(self, mospi) -> list[Job]:
        """A first download: one request (all its pages) per indicator code."""
        return [job for job, _ in self._jobs().values()]

    async def check(self, mospi, raw: Raw) -> list[Job]:
        """What is new at MoSPI: each download's row count, one small request each; a download
        whose count changed (a new year, a new group) is fetched again whole. A figure revised in
        place, the count unchanged, is seen at the next whole fetch."""
        new = []
        for name, (job, _) in self._jobs().items():
            have = len(raw.rows.get(name) or [])
            now = await mospi.count(self.mcp, job.filters)
            if now and now != have:
                new.append(Job(job.name, job.filters, job.label, f"{name}: MoSPI has {now:,} rows, we keep {have:,}"))
        return new

    # ---------------------------------------------------------------- tables

    def _when(self, raw, freq, name, months_in=None) -> dict:
        year = raw.get("year")
        if freq.part == "month":
            month = MONTH_NAMES.get(str(raw.get("month")).strip())
            if months_in and month is not None:
                split = KINDS[months_in]
                period = split.normal(str(year).strip())
                if not split.fits(period):
                    raise StoreError(f"{name}: a year written {year!r}, not as a {split.unit}")
                year = int(period[:4]) + (month < split.starts)      # "2019-2020" January: 2020
            if month is None or not str(year).strip().isdigit():
                raise StoreError(f"{name}: a month not written as a month: {raw}")
            from datetime import date
            return {"year": int(year), "month": month, "period": date(int(year), month, 1)}
        if freq.part:
            raise StoreError(f"{name}: {freq.name} tables need a source of their own (release/sources/)")
        period = freq.normal(str(year).strip())
        if not freq.fits(period):
            raise StoreError(f"{name}: a year written {year!r}, not as a {freq.unit}")
        return {freq.column: int(period) if freq.calendar else period}

    def _value(self, field, v, name, raw):
        """A field's value as stored: stripped, spelt as we spell it; empty, its total where an
        empty value is its total."""
        text = "" if v is None else str(v).strip()
        if not text:
            d = self.ds.dimensions.get(field, {})
            if d.get("empty_is_total"):
                return d["total"]
            raise StoreError(f"{name}: a row with no {field}: {raw}")
        return self.conform.get(field, {}).get(text, text)

    def _melt(self, rows, figure) -> list:
        """Rows of several figures (`[source.figures]`) as rows of this indicator's one, each with
        its fields' values; a figure 0 where `zero_is_blank` says so is blank with every figure of
        its fields' values on that row."""
        if not self.figures:
            return rows
        mine = {c: spec for c, spec in self.figures.items() if spec["figure"] == figure}
        if not mine:
            raise StoreError(f"{self.ds.key}: no column of [source.figures] is figure {figure!r}")
        where = lambda spec: tuple(sorted((k, v) for k, v in spec.items() if k != "figure"))
        out = []
        for raw in rows:
            rest = {c: v for c, v in raw.items() if c not in self.figures}
            unpublished = {where(spec) for c, spec in self.figures.items() if spec["figure"] in self.zero_blank
                           and _zero(raw.get(c))}
            for c, spec in mine.items():
                if c in raw:
                    blank = where(spec) in unpublished
                    out.append({**rest, **dict(where(spec)), "value": ZERO if blank else raw[c]})
        return out

    def clean(self, rows, key, kind) -> tuple[list, list]:
        """(clean rows, notes for its card) of one indicator's table of a kind."""
        i, freq = self.ds.indicators[key], KINDS[kind]
        name = f"{key}_{kind}"
        rows = self._melt(rows, i.get("figure"))
        fields = i["fields"][kind] if isinstance(i["fields"], dict) else i["fields"]
        rename = {**self.columns, **i.get("rename", {}), **{f: f for spec in self.figures.values() for f in spec
                                                             if f != "figure"}}
        time = {c for c, f in rename.items() if f in ("year", "month", freq.column)}
        unknown = sorted({c for r in rows for c in r} - self.known - set(rename))
        if unknown:
            raise StoreError(f"{name}: columns the description doesn't name: {', '.join(unknown)}; "
                             f"add each to [source] columns or other_columns in datasets/{self.ds.key}.toml")
        units = {str(r.get("unit")).strip() for r in rows if r.get("unit") not in (None, "")}
        wrong = sorted(u for u in units if self.units.get(u, u) != i["unit"])
        if wrong:
            raise StoreError(f"{name}: rows in {', '.join(map(repr, wrong))}, not {i['unit']!r} ([source] units)")
        columns = [*({"monthly": ["year", "month", "period"]}.get(kind) or [freq.column]), *fields]
        seen, blank, odd, zeros = {}, 0, set(), 0
        for raw in rows:
            text = str("" if raw.get("value") is None else raw["value"]).strip()     # MoSPI's null: empty
            if raw.get("value") == ZERO:
                zeros += 1
                continue
            if text.lower() in self.blanks:
                blank += 1
                odd.add(text or "empty")
                continue
            try:
                value = float(text.replace(",", ""))
            except ValueError:
                raise StoreError(f"{name}: a figure that is no number nor a blank ([source] blanks): {raw}") from None
            if not math.isfinite(value):
                raise StoreError(f"{name}: a figure that isn't finite: {raw}")
            row = self._when(raw, freq, name, i.get("months_in"))
            for c, f in rename.items():
                if c in time or c not in raw:
                    continue
                if f in fields:
                    row[f] = self._value(f, raw[c], name, raw)
                elif str(raw[c] or "").strip():
                    raise StoreError(f"{name}: a row giving {c} ({raw[c]!r}), which its table doesn't hold: {raw}")
            # a field a download hasn't as a column at all, whose empty value is its total (CPIALRL's
            # general index, code 1, has no group column: it is the groups' total)
            for f in fields:
                if f not in row and self.ds.dimensions.get(f, {}).get("empty_is_total") \
                        and not any(c in raw for c, g in rename.items() if g == f):
                    row[f] = self.ds.dimensions[f]["total"]
            missing = [f for f in fields if f not in row]
            if missing:
                raise StoreError(f"{name}: rows without {', '.join(missing)}: {raw}")
            k = tuple(row[c] for c in columns)
            if k in seen and abs(seen[k] - value) > 1e-9:
                raise StoreError(f"{name}: two published copies of {dict(zip(columns, k))} disagree ({seen[k]} and {value})")
            seen[k] = value
        out = [{**dict(zip(columns, k)), "value": v} for k, v in seen.items()]
        notes = []
        if blank:
            notes.append(f"{blank} figure{'s' if blank > 1 else ''} MoSPI leaves blank ({', '.join(sorted(map(repr, odd)))}): "
                         "not published, not stored")
        if zeros:
            said = " or ".join(sorted(self.zero_blank))
            notes.append(f"{zeros} figure{'s' if zeros > 1 else ''} MoSPI writes where its {said} is 0 (an {said} is "
                         f"never 0): not published, not stored")
        return out, notes

    def copied(self, name, rows, columns) -> list[tuple[dict, dict]]:
        """[(a group, another publishing the same block of figures)]: each a dict of the columns
        but one, the block that column's groups make. Groups differing only in a measure aren't
        copies (a figure with and without imputation is the same where nothing was imputed), nor
        groups differing only in time: an index can stay the same a month (CPIALRL's Manipur, May
        and June 2020, every group alike: prices carried forward in the lockdown, not mislabelled)."""
        measures = set(self.ds.measures) | {"year", "month", "period"} | {k.column for k in KINDS.values()}
        out = []
        for inner in columns:
            blocks = defaultdict(list)
            for r in rows:
                blocks[tuple((c, r[c]) for c in columns if c != inner)].append((str(r[inner]), r["value"]))
            same = defaultdict(list)
            for k, figures in blocks.items():
                if len(figures) >= BLOCK and len({v for _, v in figures}) > 2:
                    same[tuple(sorted(figures))].append(dict(k))
            for groups in same.values():
                for n, a in enumerate(groups):
                    for b in groups[n + 1:]:
                        if any(a[c] != b[c] for c in a if c not in measures):
                            out.append((a, b))
        return out

    def _drop_copies(self, name, rows, columns) -> tuple[list, list, list]:
        """(rows kept, notes, log): each copied block the description names dropped; one it
        doesn't name stops the build."""
        named = [c for c in self.ds.source.get("copies", []) if c["table"] == name]
        found = self.copied(name, rows, columns)
        hit = lambda where, group: all(str(group.get(c)) == str(v) for c, v in where.items())
        drop, notes, log, used = [], [], [], set()
        for a, b in found:
            which = [(n, c) for n, c in enumerate(named) for g in (a, b) if hit(c["where"], g)]
            if not which:
                differ = {c: (a[c], b[c]) for c in a if a[c] != b[c]}
                raise StoreError(
                    f"{name}: two groups publish the same figures throughout, {a} and {b} (differing in "
                    f"{differ}): MoSPI's rows are mislabelled. Find which is wrong (its figures against another "
                    f"table's) and name it in [source] copies of datasets/{self.ds.key}.toml: "
                    f"{{ table = \"{name}\", where = {{...}}, same_as = \"...\" }}")
            for n, c in which:
                used.add(n)
                drop.append(c["where"])
        for n, c in enumerate(named):
            if n not in used:
                log.append(f"{name}: {c['where']} no longer repeats {c['same_as']}'s figures (corrected by MoSPI?): "
                           "kept; take it out of [source] copies")
        kept = [r for r in rows if not any(all(str(r.get(k)) == str(v) for k, v in w.items()) for w in drop)]
        for n in sorted(used):
            c = named[n]
            notes.append(f"not stored: {', '.join(f'{v}' for v in c['where'].values())}: MoSPI's rows repeat "
                         f"{c['same_as']}'s figures ({c.get('why', 'mislabelled')})")
        return kept, notes, log

    def _repeats(self, job, rows) -> tuple[list, list, list]:
        """(rows kept, card lines, log): a download's rows `[source] repeats` names for its code (and
        base, when it names one), left out."""
        base = str(job.filters.get(self.ds.source.get("base_filter", "base_year")))
        named = [r for r in self.ds.source.get("repeats", []) if str(r["code"]) == str(job.filters.get("indicator_code"))
                 and str(r.get("base", base)) == base]
        if not named:
            return rows, [], []
        hit = lambda row, where: all(str(row.get(k)) == str(v) for k, v in where.items())
        out = [row for row in rows if not any(hit(row, r["where"]) for r in named)]
        said, log = [], []
        for r in named:
            n = sum(1 for row in rows if hit(row, r["where"]))
            what = ", ".join(f"{k} {v}" for k, v in r["where"].items())
            if n:
                said.append(f"not used, {n} rows of MoSPI's code {r['code']} ({what}): {r['why']}")
            else:
                log.append(f"{job.name}: no rows of {what} any more: take it out of [source] repeats")
        return out, said, log

    def _not_published(self, name, rows) -> tuple[list, list, list]:
        """(rows kept, notes, log): the figures `[source] not_published` names for this table."""
        named = [c for c in self.ds.source.get("not_published", []) if c["table"] == name]
        if not named:
            return rows, [], []
        hit = lambda r, where: all(str(r.get(k)) in ({str(x) for x in v} if isinstance(v, list) else {str(v)})
                                   for k, v in where.items())
        kept, notes, log = [], [], []
        gone = defaultdict(int)
        for r in rows:
            n = next((n for n, c in enumerate(named) if hit(r, c["where"])), None)
            if n is None:
                kept.append(r)
            else:
                gone[n] += 1
        # one line a reason: the figures it names, each in words ("Delhi, rural labourers, general
        # index, June-October 2025")
        by_why = defaultdict(list)
        for n, c in enumerate(named):
            if gone[n]:
                by_why[c["why"]].append((gone[n], _in_words(c["where"])))
            else:
                log.append(f"{name}: no figure of {_in_words(c['where'])} any more (corrected by MoSPI?): "
                           "take it out of [source] not_published")
        for why, found in by_why.items():
            count = sum(k for k, _ in found)
            notes.append(f"not stored, {count} figure{'s' if count > 1 else ''} MoSPI writes that can't be right "
                         f"({'; '.join(w for _, w in found)}): {why}")
        return kept, notes, log

    def tables(self, raw: dict, slice_=False) -> tuple[list[Table], dict, list]:
        """{job name: rows} -> (tables, {table: [line its profile must say]}, log). `slice_`: only
        the indicators whose downloads are there (the tests' slice); a build needs all."""
        out, notes, log = [], {}, []
        rows_of, missing, repeated = defaultdict(list), set(), defaultdict(list)
        for job_name, (job, used) in self._jobs().items():
            rows = raw.get(job_name)
            if rows is None:
                if slice_:
                    missing |= set(used)
                    continue
                raise StoreError(f"{self.ds.key}: no download {job_name} ({job.label}); "
                                 f"run release.py fetch --dataset {self.ds.key}")
            rows, said, gone = self._repeats(job, rows)
            log += gone
            for use in used:
                rows_of[use] += rows
                repeated[use] += said
        for key, kind in rows_of:
            if (key, kind) in missing:
                continue
            i, name = self.ds.indicators[key], f"{key}_{kind}"
            cleaned, said = self.clean(rows_of[(key, kind)], key, kind)
            cleaned, unpublished, gone = self._not_published(name, cleaned)
            said, log = [*said, *repeated[(key, kind)], *unpublished], log + gone
            columns = [c for c in cleaned[0] if c != "value"] if cleaned else []
            cleaned, dropped, found = self._drop_copies(name, cleaned, columns)
            log += found
            lines = [*dropped, *(f"no {self.ds.totals[f]} figure published ({f}): name one, or compare across them"
                                 for f in i.get("totals_not_published", []))]
            freq = KINDS[kind]
            title = f"{i['name']}, {freq.said} years" if freq.per_year == 1 and not freq.calendar else f"{i['name']}, {freq.name}"
            base = [f"{i['base']} base"] if i.get("base") else []
            out.append(Table(name, title, columns, cleaned, [*base, *said, *lines]))
            notes[name] = lines
        return out, notes, log

    def read_raw(self, folder: Path) -> dict:
        return Raw.read(folder).rows

    def build(self, raw: Path):
        from . import Built
        stored, notes, log = self.tables(self.read_raw(raw))
        return Built(stored, notes=notes, log=[f"{len(stored)} tables (generic source)", *log])
