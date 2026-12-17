"""A dataset's raw rows, and the checks run on them before anything is stored: the same for every
dataset whose description maps the source's columns onto ours ([source] columns).

MoSPI's rows are published estimates, one per combination of fields (verified 2026-11-09 on
PLFS unemployment: no IDs, nothing computed on request). Reading them after they're stored is
analysis/data.py's job; this module only checks a download: that every total lies between its
parts (`verify_totals`) and that the shape is the known one (`guard`). The field rules are each
dataset's description's; for PLFS each was checked against the numbers rather than assumed:

  field        total             verified how
  gender       person            between male and female in 1,830 of 1,830 groups
  sector       rural + urban     between rural and urban in 1,818 of 1,818
  state        All India         between the lowest and highest state in 144 of 144
  religion,    all (or empty)    between their groups in every group; empty == 'all' (18 of 18)
  social,
  education
  age          no total          overlapping bands (15-29 inside 15+ inside All ages); default 15+
  measure      no total          CWS and PS+SS are two measures; pinned per profile, always stated
  year, month  no total          pinned to the period profiled

(Counted on PLFS's raw download, 2025, usual status. The store now runs the check on every
dataset's clean rows, every period and measure: an education-table row with no age and its copy
with age 15+ are then one group, not two, so the counts on the cards differ from these.)

The store (release/store.py) repeats the between-parts check on every table of every build, so
a new release (or another dataset) can't quietly break a rule.
"""

from collections import defaultdict


class Cells:
    """Raw rows of one table, indexed by their fields (ours, from the dataset's column map)."""

    def __init__(self, rows, dataset, pinned=None):
        """`rows`: raw MoSPI rows. `pinned`: values for the fields with no total, e.g.
        {"measure": "PS+SS", "year": "PLFS 2025"}; rows with other values are left out."""
        self.dataset = dataset
        self.rename = dataset.source["columns"]
        self.totals = dataset.total_values
        # a field without a total: its default, when a lookup doesn't name it (PLFS: age 15+)
        self.defaults = {f: v for f, v in dataset.defaults.items() if f in dataset.settings}
        self.pinned = dict(pinned or {})
        self.rows = []
        for raw in rows:
            row = {self.rename[k]: v for k, v in raw.items() if k in self.rename}
            if any(row.get(f) != v for f, v in self.pinned.items()):
                continue
            try:
                row["value"] = float(raw["value"])
            except (TypeError, ValueError, KeyError):
                continue
            self.rows.append(row)
        self.fields = [f for f in self.rename.values()
                       if f not in self.pinned and len({r.get(f) for r in self.rows}) > 1]
        self._index = defaultdict(list)
        for r in self.rows:
            self._index[self._key(r)].append(r["value"])

    def is_total(self, field, value):
        return field in self.totals and value in self.totals[field]

    def _key(self, row):
        return tuple((f, "TOTAL" if self.is_total(f, row.get(f)) else row.get(f)) for f in self.fields)

    def levels(self, field):
        """The non-total values of a field, in the order MoSPI lists them."""
        seen = []
        for r in self.rows:
            v = r.get(field)
            if v not in seen and not self.is_total(field, v) and v is not None:
                seen.append(v)
        return seen

    def get(self, **split):
        """The published value for this combination, or None. Unnamed fields are at their total
        (or default). Copies of one combination in several tables are the source's to reconcile."""
        want = {f: "TOTAL" if f in self.totals else self.defaults.get(f) for f in self.fields}
        for f, v in split.items():
            want[f] = "TOTAL" if self.is_total(f, v) else v
        values = self._index.get(tuple((f, want[f]) for f in self.fields))
        return values[0] if values else None


class ProfileShapeError(Exception):
    """The data no longer has the shape the rules were written for. The build stops instead of
    publishing quietly wrong tables and profiles; the previous release stays in use."""


class Rows(Cells):
    """A table's clean rows, already in our column names, as a source hands them to the store:
    what every dataset's totals are checked on (`totals_problems`)."""

    def __init__(self, rows, columns, dataset):
        self.dataset, self.rows = dataset, rows
        self.totals = {f: v for f, v in dataset.total_values.items() if f in columns}
        self.fields = [c for c in columns if len({r[c] for r in rows}) > 1]


def guard(raw_rows, cells: Cells):
    """Stop the build if the download has fields the dataset's description doesn't map; the
    totals themselves are checked on the clean rows, for every dataset (`totals_problems`)."""
    source = cells.dataset.source
    known = set(source["columns"]) | set(source.get("other_columns", []))
    unknown = sorted({k for r in raw_rows for k in r} - known)
    if unknown:
        raise ProfileShapeError(f"fields the profile rules don't know: {', '.join(unknown)}")


def totals_problems(cells: Cells, tolerance, kind=None, unpublished=()):
    """(checks, problems): every total between its parts -- or, for an amount (`kind`
    "amount": national accounts' ₹ crore), its parts adding up to it -- give or take `tolerance`
    (what rounding can do), and a total row wherever a field with a total is split, except the
    fields whose total the source doesn't publish (`unpublished`: its states, with no All India
    row). Any problem stops the build."""
    if unpublished:
        cells.totals = {f: v for f, v in cells.totals.items() if f not in unpublished}
    # summed: every field of an amount; else a field whose own parts add up (`adds_up`: cereals to all
    # cereals, while All India is an average of the states)
    summed = {f for f in cells.totals if kind == "amount" or cells.dataset.dimensions.get(f, {}).get("adds_up")}
    checks = {**verify_totals(cells, tolerance, skip=summed), **verify_sums(cells, tolerance, only=summed)}
    problems = [f"the parts of {field} don't add up to its total in {check['groups'] - check['inside']} of "
                f"{check['groups']} groups (e.g. {check['worst']})" if check.get("sum") else
                f"the total of {field} is outside its parts in {check['groups'] - check['inside']} of {check['groups']} groups"
                for field, check in checks.items() if not check["holds"]]
    for field, check in verify_shares(cells, tolerance).items():
        checks[field] = check
        if not check["holds"]:
            problems.append(f"the {field} shares don't add to {SHARE_TOTAL:g} in {check['groups'] - check['inside']} "
                            f"of {check['groups']} groups (e.g. {check['worst']})")
    for field in cells.totals:
        if field in cells.fields and not any(cells.is_total(field, r.get(field)) for r in cells.rows):
            problems.append(f"no total row for {field} (expected one of {sorted(map(str, cells.totals[field]))})")
    return checks, problems


def _counted(dataset, field, groups) -> list:
    """The groups of a field that add up to its total: a group inside another (the description's
    `parts_of`) only when that other isn't among them (MoSPI's trade, hotels and transport is
    trade plus transport; some tables give the two alone)."""
    inside = {p: whole for whole, ps in dataset.dimensions.get(field, {}).get("parts_of", {}).items() for p in ps}
    return [g for g in groups if inside.get(g) not in groups]


SUM_SHARE = 1e-4          # of the total: what MoSPI's rounding of its finer detail moves a sum by
                          # (GVA 2011-12 base: 3-7 crore on ~13 million, 0.00005%)


def verify_sums(cells: Cells, tolerance=0.5, only=None) -> dict:
    """For each field with a total, of an amount (or `only` these): in how many groups of the
    other fields do its parts add up to its total row, give or take `tolerance` a figure (each was
    rounded) or SUM_SHARE of the total, whichever is more?"""
    results = {}
    for field in (f for f in cells.totals if f in cells.fields and (only is None or f in only)):
        others = [f for f in cells.fields if f != field]
        groups = defaultdict(lambda: {"total": None, "parts": {}})
        for r in cells.rows:
            g = groups[tuple(r.get(f) for f in others)]
            if cells.is_total(field, r.get(field)):
                g["total"] = r["value"]
            else:
                g["parts"][r.get(field)] = r["value"]
        checked = inside = 0
        worst = (0.0, "")
        for key, g in groups.items():
            if g["total"] is None or len(g["parts"]) < 2:
                continue
            checked += 1
            parts = [g["parts"][p] for p in _counted(cells.dataset, field, list(g["parts"]))]
            off = abs(sum(parts) - g["total"])
            if off <= max(tolerance * (len(parts) + 1), SUM_SHARE * abs(g["total"])) + 1e-9:
                inside += 1
            elif off > worst[0]:
                worst = (off, f"{', '.join(map(str, key))}: parts {sum(parts):,.2f}, total {g['total']:,.2f}")
        results[field] = {"groups": checked, "inside": inside, "holds": inside == checked, "worst": worst[1], "sum": True}
    return results


SHARE_TOTAL = 100.0


def verify_shares(cells: Cells, tolerance=0.05) -> dict:
    """For each share field (a dataset's role "share": PLFS's workers by industry): in how many
    groups of the other fields do its parts add to 100, give or take `tolerance` a part (each was
    rounded)? Groups inside another (the description's `parts_of`: PLFS's own-account workers and
    helpers, inside all self-employed) aren't counted. A group lacking one of the field's groups
    (a figure the source didn't publish: PLFS's Andhra Pradesh, 2025, secondary sector) can't add
    up: it is counted apart, as `incomplete`, never filled in."""
    results = {}
    shares = getattr(cells.dataset, "shares", ())
    for field in (f for f in shares if f in cells.fields):
        inner = {p for ps in cells.dataset.dimensions[field].get("parts_of", {}).values() for p in ps}
        others = [f for f in cells.fields if f != field]
        groups = defaultdict(dict)
        for r in cells.rows:
            if r.get(field) not in inner:
                groups[tuple(r.get(f) for f in others)][r.get(field)] = r["value"]
        every = {v for parts in groups.values() for v in parts}
        checked = inside = 0
        worst, incomplete = (0.0, ""), []
        for key, parts in groups.items():
            if len(parts) < 2:
                continue
            off = abs(sum(parts.values()) - SHARE_TOTAL)
            if off <= tolerance * len(parts) + 1e-9:
                checked += 1
                inside += 1
            elif set(parts) < every:
                incomplete.append(f"{', '.join(map(str, key))} (no {', '.join(sorted(map(str, every - set(parts))))})")
            else:
                checked += 1
                if off > worst[0]:
                    worst = (off, f"{', '.join(map(str, key))}: {sum(parts.values()):.1f}")
        results[field] = {"groups": checked, "inside": inside, "holds": inside == checked, "worst": worst[1],
                          "share": True, "incomplete": incomplete}
    return results


def verify_totals(cells: Cells, tolerance=0.05, skip=()):
    """For each field with a total (but `skip`, checked by sum): in how many groups does the total
    lie between its parts? `tolerance`: what rounding can move one figure. A total and its parts
    are each rounded, so they may sit twice that apart (PLFS: Lakshadweep's women 57.8 rural and
    57.8 urban, 57.7 in all, 2024)."""
    tolerance = 2 * tolerance
    results = {}
    for field in cells.totals:
        if field not in cells.fields or field in skip:
            continue
        others = [f for f in cells.fields if f != field]
        groups = defaultdict(lambda: {"total": [], "parts": []})
        for r in cells.rows:
            key = tuple(("T" if cells.is_total(f, r.get(f)) else r.get(f)) for f in others)
            groups[key]["total" if cells.is_total(field, r.get(field)) else "parts"].append(r["value"])
        checked = inside = 0
        for g in groups.values():
            if g["total"] and len(g["parts"]) >= 2:
                checked += 1
                lo, hi = min(g["parts"]), max(g["parts"])
                inside += all(lo - tolerance <= t <= hi + tolerance for t in g["total"])
        # no group with the total and two parts: nothing to check (a table with one state), not a failure
        results[field] = {"groups": checked, "inside": inside, "holds": inside == checked}
    return results
