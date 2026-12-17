"""The analysis tools: what an agent can ask of the release file. The agent chooses what to
compute; compute.py computes it (the same code the profiles are built with), and this module
says the answer, or why it can't be given.

Every answer starts with `result <id>`. The id is a hash of the request, so the same request
always gets the same id. Analysts hand in findings by these ids, and code checks every number
they report against the results they cite (client.py).

Rules kept by every analysis:
  - a figure is MoSPI's published row (data.py); rates are never averaged or added across
    groups; an average over months of one figure (average, series) is said to be one
  - a trend is a straight line set against the usual month-to-month move, never called
    significant: MoSPI's data carries no margins of error
  - only fields with a total can be left out of a request; the settings (each dataset's list:
    PLFS's measure and age, CPI's none) and the period always have a stated value
  - groups containing other groups (education "9.secondary & above") and settings' values,
    which overlap (bands) or differ in kind (measures), are shown, never ranked
  - across states, statistical outliers (the small territories) are set apart and named, never
    headlined; in other fields a far-off group is a finding, so it stays in
  - correlations across states describe states, not causes; those true by definition say so
"""

import hashlib
import itertools
import json
import re
from typing import Annotated

from pydantic import WithJsonSchema

from ..datasets import CATALOG, WORDS, words_for
from . import compute, periods
from .compute import num, pts, spread
from .periods import ANNUAL, FREQUENCIES
from .data import (BAND_FIELDS, CONTAINS, contains_others, DEFAULTS, MEASURE_FIELDS, MEASURES, SHOWN, SIDE_BY_SIDE, TIME, TOTAL,
                   Refusal)

# the dimension relate correlates across (state), and what such a correlation describes
ACROSS, ACROSS_PLURAL = CATALOG.across, CATALOG.across_plural
PUBLISHER = WORDS.publisher
NO_MARGINS = f"not a test of statistical significance: {PUBLISHER}'s data carries no margins of error"


def describes(*tables) -> str:
    """What a correlation across states describes, in the words of the tables' datasets:
    people's chances in them (PLFS), prices in them (CPI)."""
    return f"this describes {ACROSS_PLURAL} ({words_for(tables).describes_in}), not causes"

# The defaults are said once, in tables() and the analyst's instructions: repeated in each of the
# 8 parameters that take a `where`, they cost ~360 tokens on every call an analyst makes.
_EX = WORDS.examples        # the first dataset's (PLFS's): they show how to ask (datasets.Words)


def examples_of(*tables) -> dict:
    """The examples for these tables, in their datasets' groups (several: the first's)."""
    return words_for(tables).examples


def defaults_rule(fields=None, examples=_EX) -> str:
    """How groups are chosen, and the totals and defaults of the release's own fields (all the
    datasets' when not given): a release without CPI's tables doesn't list CPI's totals.
    `examples`: those of the release's datasets."""
    totals = [v for f, v in TOTAL.items() if fields is None or f in fields]
    defaults = sorted((f, d) for f, d in DEFAULTS.items() if fields is None or f in fields)
    return "\n".join([
        "choosing groups, the same in every analysis (the total always comes with them):",
        f"- one group: set its fields in where, e.g. {json.dumps(examples['one_group'])}",
        f'- every group of a field: by, e.g. by "{examples["by"]}"',
        f"- some groups of one field: a list as that field's value, e.g. where {json.dumps(examples['some_groups'])}",
        f"- groups that differ in more than one field: where a list of groups, e.g. {json.dumps(examples['several_groups'])}",
        f"fields not set are at their total ({', '.join(dict.fromkeys(totals))}; for any field, total works "
        f"too); " + "".join(f"{f} is {d}, " if f in BAND_FIELDS else f"{f} {d}, " for f, d in defaults)
        + "period the latest, unless set"])


# Sent with 11 parameters on every analyst call: the groups are explained once, in the tables
# list, so this only points there (Pydantic's own schema for the type and an explanation here
# were 68 tokens each, ~450 a call)
Where = Annotated[dict | list[dict] | None,
                  WithJsonSchema({"type": ["object", "array", "null"],
                                  "description": 'the groups: see "choosing groups" in the tables list'})]
def meanings(release=None, words=None) -> str:
    """What the groups mean, for the datasets the release's tables come from (or `words`'): what
    a question's words are in the tables (live run: the lead took "cities" to be unpublished,
    though urban by gender is in both the annual and the monthly tables)."""
    w = words or words_for(release.tables.values())
    return f"what the groups mean: {w.groups_mean}"


def _result(kind, args, lines):
    clean = {k: v for k, v in args.items() if v not in (None, {}, "")}
    digest = hashlib.sha1(json.dumps(clean, sort_keys=True).encode()).hexdigest()[:6]
    return "\n".join([f"result {kind}-{digest}", *lines])


def _unranked(f, named, fmt=num):
    return [f"not ranked: {k} {fmt(x)} ({CONTAINS[f][k]})" for k, x in named.items() if contains_others(f, k, named)]


def _has_total(t, f) -> bool:
    """Whether a field has a total in this table: not a share's, nor one its source doesn't
    publish (national accounts' states)."""
    return f in TOTAL and f not in t.required


def _field(t, f, where, role):
    if f in TIME:
        # span test: told only of series and change, an analyst comparing two given months repeated
        # the refused call until stopped (1 of 2); value takes the months themselves
        raise Refusal("for given periods use value with a list of them (where {\"period\": [\"2025-04\", \"2026-01\"]}); every stored period: series; against the previous period or a year earlier: change")
    if f not in t.fields:
        raise Refusal(f"{t.name} has no field '{f}'. Its fields: {', '.join(t.fields)}")
    if where and f in where:
        raise Refusal(f"'{f}' is the field {role} and also set in where; leave it out of where")


# ---------------------------------------------------------------- what's stored

def tables(release, name: str | None = None) -> str:
    """What is stored, what is published together, and how to choose groups? With a table name:
    its card, every value of every field, its totals, and which fields are published together.
    Use it when a call is refused as not published, to see what is."""
    if name:
        if name not in release.cards:
            raise Refusal(f"no table '{name}'. Tables: {', '.join(release.cards)}")
        return _result("tables", {"name": name}, [release.cards[name]])
    lines = [f"release: {release.released}"]
    # measures named per table: live run 1's skeptic asked the monthly table for PS+SS, which only
    # the annual tables have
    lines += [f"{t.name}: {t.title}; periods {t.periods[0]} to {t.periods[-1]}; "
              + "".join(f"{m} {' or '.join(t.values[m])}; " for m in t.measures)
              + f"fields {', '.join(f for f in t.fields if f not in t.measures)}"
              + (f"; published together: {t.combinations()}" if t.combinations() else "")
              for t in release.tables.values()]
    lines.append("profiles: " + ", ".join(release.profiles))
    lines.append(meanings(release))
    lines.append(defaults_rule({f for t in release.tables.values() for f in t.fields},
                               examples_of(*release.tables.values())))
    # the exact spelling of every group, once: a wrong guess ("graduate") costs a refused call
    values = {}
    for t in release.tables.values():
        for f in t.fields:
            values.setdefault(f, [])
            values[f] += [v for v in t.values[f] if v not in values[f]]
    # "; " between values when one has a comma of its own (CPI's "Paan, tobacco and intoxicants")
    lines += [f"{f} values: {('; ' if any(', ' in str(v) for v in vs) else ', ').join(map(str, vs))}"
              for f, vs in values.items()]
    return _result("tables", {}, lines)


def profile(release, names: list[str]) -> str:
    """What code found striking in the latest release of one or more indicators: the largest
    gaps from the total, the gaps that change most across another field, correlations across
    $across_plural, the biggest changes. Ask for every profile you need at once."""
    # a table's name is its latest profile (a lead shown groups, not every profile's name, asks so)
    latest = {name: f"{t.indicator.upper()}_{t.freq.name}_{t.periods[-1]}" for name, t in release.tables.items()}
    names = [n if n in release.profiles else latest.get(str(n).lower(), n) for n in names or []]
    unknown = [n for n in names if n not in release.profiles]
    if unknown or not names:
        raise Refusal(f"no profile {', '.join(unknown) or 'named'}. Profiles: {', '.join(release.profiles)}")
    older = older_twins(release, names)
    kept = [n for n in names if n not in older]
    said = [f"{n} left out: older than {latest}; ask for it alone {use}" for n, (latest, use) in older.items()]
    return _result("profile", {"names": names}, ["\n\n".join([release.profiles[n] for n in kept] + said)])


def older_twins(release, names) -> dict:
    """{profile: (its twin with the latest figures, when to ask for it)}: of the profiles asked for
    at once, those of a figure also asked for on another kind of year whose figures end later
    (PLFS's July-June years beside its calendar years). Marked "older" in its list, the lead still
    read the July-June twin beside the annual profile in 12 of 14 span runs on questions naming no
    kind of year, and the reply, cut to its room, then lost the next figure's profile (Q1's eval
    run: 3 of the 5 asked for, 2026-12-07). Asked for alone, it is read: a question on July-June
    years or on the longer series gets it with one more call."""
    held = {}
    for n in names:
        t = release.tables.get("_".join(n.split("_")[:2]).lower())
        if t is not None and t.freq.per_year == 1 and t.periods:
            first, last = str(t.periods[0]), str(t.periods[-1])
            held[n] = (t, first, t.freq.span(first)[0], t.freq.span(last)[1])
    out = {}
    for n, (t, first, begins, ends) in held.items():
        later = [m for m, (u, *_, e) in held.items() if u.indicator == t.indicator and u.freq != t.freq and e > ends]
        if later:
            latest = max(later, key=lambda m: held[m][3])
            out[n] = (latest, f"for {t.freq.said} years or years before {held[latest][1]}" if begins < held[latest][2]
                      else f"for {t.freq.said} years")
    return out


# ---------------------------------------------------------------- one figure, one field

MAX_LOOKUPS = 40       # every state (36) of one figure fits


def value(release, table: str, where: Where = None, by: str | None = None) -> str:
    """What are the figures? The published figures for every group asked for, all in one call,
    with the total; for two groups, their difference. Never look groups up one call at a time.
    Only here can a list go in several fields at once, periods too, and inside a group of a list
    of groups: where $ex_value_lists gives four
    figures. For how a gap moved, use gap; to rank, compare."""
    t = release.table(table)
    args_where = where
    groups = _custom(t, where, by=by, lists=True)
    if groups:
        return _value_groups(t, groups, {"table": table, "where": where})
    if by:
        _field(t, by, where, "listed")
        where = {**(where or {}), by: [g for g in t.values[by] if g != TOTAL.get(by)]}
    lists = {k: v for k, v in (where or {}).items() if isinstance(v, list)}
    if not lists:
        s = t.settings(where)
        return _result("value", {"table": table, "where": where}, [t.describe(s), f"value: {t.fmt(t.value(s))}"])
    return _values(t, table, where, lists, {"table": table, "where": args_where, "by": by})


def _value_groups(t, groups, args):
    """value for groups each set on its own: one line each, the total on what they share, and for
    two the difference (saying when they differ in more than one field)."""
    common, differ = _common(groups), _differ(groups)
    spans = bool(set(differ) & set(TIME))
    lines = [t.describe(t.settings(common, vary=[f for f in differ if f not in TIME]),
                        [f for f in differ if f not in TIME], period="periods as listed" if spans else None)]
    got, refusals = {}, []
    for label, w in groups:
        try:
            got[label] = t.value(t.settings(w))
            lines.append(f"{label}: {t.fmt(got[label])}")
        except Refusal as refused:
            refusals.append(refused)
            lines.append(f"{label}: not published ({_why(refused)})")
    if not got:
        raise refusals[0]               # none of them: one refusal (and nearest() may step in)
    # the total on what the groups share, in each period they cover
    shared = {k: v for k, v in common.items() if k not in TIME}
    periods = sorted({str(w[k]) for _, w in groups for k in w if k in TIME}) if spans else [None]
    for p in periods:
        try:
            value_ = t.value(t.settings({**shared, **({"period": p} if p else common)}))
            lines.append(f"{_total_of(t, shared)}{', ' + p if p else ''}: {t.fmt(value_)}")
        except Refusal:
            pass
    if len(got) == 2 == len(groups):
        (a, va), (b, vb) = got.items()
        lines.append(f"{a} minus {b} = {t.diff(va - vb)}" + (f"; {_not_like(groups)}" if _not_like(groups) else ""))
    return _result("value", args, lines)


RANKED_FROM = 10          # groups of one field `value` lists highest first


def _values(t, table, where, lists, args):
    """value with lists: every combination of the listed groups (and periods), one line each."""
    if any(not v for v in lists.values()):
        raise Refusal("a list in where is empty: give at least one group")
    combos = list(itertools.product(*lists.values()))
    if len(combos) > MAX_LOOKUPS:
        raise Refusal(f"{len(combos)} figures at once is too many (at most {MAX_LOOKUPS}); for every group of a "
                      "field ranked use compare, over time series")
    fixed = {k: v for k, v in where.items() if k not in lists}
    fields = [k for k in lists if k not in TIME]
    periods = [str(p) for p in lists.get("period", lists.get("year", []))]
    base = t.settings(fixed, vary=fields)
    # many groups of one field: highest first, so a top read off the list is code's ranking (span
    # L1, 2 of 2: an analyst ranked 33 states listed alphabetically itself; H1 once left two out)
    ranked = len(lists) == 1 and len(fields) == 1 and len(combos) >= RANKED_FROM
    lines = [t.describe(base, fields, period=", ".join(periods) or None) + (", highest first" if ranked else "")]
    refusals, found, missing = [], [], []
    for combo in combos:
        asked = dict(zip(lists, combo))
        try:
            s = t.settings({**fixed, **asked})
            label = ", ".join(str(s.period if k in TIME else s.values[k]) for k in lists)
            figure = t.value(s)
            found.append((figure, f"{label}: {t.fmt(figure)}"))
        except Refusal as refused:
            refusals.append(refused)
            why = re.search(r"(published only for .+|not published.*)$", str(refused))
            found.append((None, f"{', '.join(str(v) for v in combo)}: not published"
                                + (f" ({why[0]})" if why and why[0] != "not published" else "")))
    if len(refusals) == len(combos):
        raise refusals[0]               # none of them: one refusal (and nearest() may step in)
    if ranked:
        found = sorted((x for x in found if x[0] is not None), key=lambda x: -x[0]) + [x for x in found if x[0] is None]
    lines += [line for _, line in found]
    # the total for comparison, when one field's groups were listed
    if len(fields) == 1 and _has_total(t, fields[0]):
        f = fields[0]
        for p in periods or [None]:
            try:
                s = t.settings({**fixed, f: TOTAL[f], **({"period": p} if p else {})})
                lines.append(f"{_total(f)}{', ' + s.period if p else ''}: {t.fmt(t.value(s))}")
            except Refusal:
                pass
    return _result("value", args, lines)


def _listed(t, where, by=None):
    """(where without its list, the field compared, the chosen groups or None). The same way of
    asking for groups in every analysis: `by` a field is every group of it, with the total; a list
    for a field in `where` is only those groups (and the total); several fields set in `where`
    pick one combination, e.g. a state, a religion and a gender."""
    where = dict(where or {})
    lists = [k for k, v in where.items() if isinstance(v, list)]
    if not lists:
        return where, by, None
    if set(lists) & set(TIME):
        raise Refusal("for several periods use series, trend or average (or value, which takes a list of periods)")
    if len(lists) > 1 or (by and lists != [by]):
        raise Refusal("list the groups of one field only, the one compared" + (f" ({by})" if by else "")
                      + "; for figures of several fields at once use value")
    f = lists[0]
    return where, f, [t._check(f, g) for g in where.pop(f)]


MAX_GROUPS = 8


def _custom(t, where, periods=True, by=None, lists=False):
    """[(label, settings)] when `where` is a list of groups each set on its own (e.g. rural
    women in one state, and urban men of one religion), else None. The label is the group's
    values, e.g. "Odisha, rural". `lists` (value): a list inside a group gives each of its values,
    e.g. a group over two years is two figures (span test: the model asked for three groups,
    each over 2024 and 2025, and was refused)."""
    if not isinstance(where, list):
        return None
    if by:
        raise Refusal("give by or a list of groups, not both")
    if not 2 <= len(where) <= MAX_GROUPS and not (lists and len(where) == 1):
        raise Refusal(f"give 2 to {MAX_GROUPS} groups in the list")
    one = json.dumps(examples_of(t)["group_in_list"])        # in this table's own groups
    if any(not isinstance(w, dict) for w in where):
        raise Refusal(f"each group in the list is one set of settings, e.g. {one}")
    expanded = []
    for w in where:
        inside = {k: v for k, v in w.items() if isinstance(v, list)}
        if inside and not lists:
            raise Refusal("each group in the list is one set of settings with no lists inside (only value "
                          f"takes them), e.g. {one}")
        expanded += [{**w, **dict(zip(inside, combo))} for combo in itertools.product(*inside.values())]
    if len(expanded) > MAX_LOOKUPS:
        raise Refusal(f"{len(expanded)} figures at once is too many (at most {MAX_LOOKUPS})")
    out = []
    for w in expanded:
        if not periods and set(w) & set(TIME):
            raise Refusal("this analysis covers the periods itself; leave the period out of every group")
        s = t.settings(w)
        out.append((", ".join(str(s.period) if k in TIME else str(s.values[k]) for k in w) or t.everyone, w))
    if len({label for label, _ in out}) < len(out):
        raise Refusal("two groups in the list are the same")
    return out


def _common(groups) -> dict:
    """The settings every group shares: the total of the groups is taken on these."""
    first, *rest = [w for _, w in groups]
    return {k: v for k, v in first.items() if all(str(w.get(k)) == str(v) for w in rest)}


def _differ(groups) -> list:
    ws = [w for _, w in groups]
    return sorted({k for w in ws for k in w if any(str(o.get(k)) != str(w[k]) for o in ws)})


def _total_of(t, common) -> str:
    named = ", ".join(str(t._check(k, v)) for k, v in common.items() if k not in TIME)
    return f"total ({named}, the rest at their totals)" if named else f"total ({t.everyone})"


def _not_like(groups) -> str:
    differ = [f for f in _differ(groups) if f not in TIME]
    return f"they differ in {', '.join(differ)}: not like with like" if len(differ) > 1 else ""


def _within(analysis, release, groups, kwargs, key="where", also=None) -> list:
    """The analysis within each custom group, one block each (compare, gap, drill, relate)."""
    lines, refusals = [], []
    for label, w in groups:
        try:
            extra = {also: {**(kwargs.get(also) or {}), **w}} if also else {}
            text = analysis(release, **{**kwargs, key: w, **extra})
        except Refusal as refused:
            refusals.append(refused)
            lines.append(f"{label}: not published ({_why(refused)})")
            continue
        lines.append(f"within {label}:")
        lines += ["  " + line for line in text.split("\n")[1:]]
    if len(refusals) == len(groups):
        raise refusals[0]                # as for one group: nearest() may answer on the nearest published
    return lines


def _why(refused) -> str:
    """A refusal's reason, for one group's line among others: what is published instead, e.g.
    "published only for age 15 years and above" (span test: "not published for these settings",
    with no reason, left an analyst reporting the figures don't exist)."""
    text = str(refused)
    found = re.search(r"published only for .+", text)
    return found[0] if found else text.split(": ", 1)[-1]


def _keep(groups: dict, chosen) -> dict:
    return groups if chosen is None else {k: v for k, v in groups.items() if k in chosen}


def _total(by) -> str:
    return f"total ({TOTAL[by]})"


def compare(release, table: str, by: str, where: Where = None) -> str:
    """Which groups are high or low? The groups of one field (`by`, e.g. $ex_by) ranked highest
    first, with the total; `where` fixes the rest (e.g. $ex_compare_where). Groups that differ in
    more than one field (where a list of groups): a ranking within each. Small $across_plural that are
    statistical outliers are set apart."""
    t = release.table(table)
    args = {"table": table, "by": by, "where": where}
    groups = _custom(t, where)
    if groups:
        return _result("compare", args, _within(compare, release, groups, {"table": table, "by": by}))
    where, by, chosen = _listed(t, where, by)
    _field(t, by, where, "compared")
    s = t.settings(where, vary=[by])
    groups = _keep(t.groups(s, by), chosen)
    if len(groups) < (1 if chosen else 2):
        raise Refusal(t.missing(s, [by]))
    lines = [t.describe(s, [by])]
    if _has_total(t, by):
        lines.append(f"{_total(by)}: {t.val(t.value(s.with_(**{by: TOTAL[by]})))}")
    if by in SIDE_BY_SIDE:
        lines.append(", ".join(f"{k} {t.val(x)}" for k, x in groups.items()))
        lines.append(f"side by side, not ranked: {SIDE_BY_SIDE[by]}")
        return _result("compare", args, lines)
    sp = spread(by, groups, t)
    rankable = sp.rankable if sp else {k: x for k, x in groups.items() if not contains_others(by, k, groups)}
    lines.append("highest first: " + ", ".join(
        f"{k} {t.val(x)}" for k, x in sorted(rankable.items(), key=lambda kv: -kv[1])))
    lines += _unranked(by, groups)
    if sp and len(sp.rankable) >= 3:
        lines.append(sp.text(t.val, t.scatter))
    return _result("compare", args, lines)


# ---------------------------------------------------------------- gaps and interactions

def _moved(before, now, decimals=6) -> str:
    """How a gap went from `before` to `now`: widened, narrowed, reversed or unchanged -- unchanged
    when the change rounds to 0 at the figures' `decimals` (never "widened (+0.00 points)")."""
    if before * now < 0 and min(abs(before), abs(now)) >= 0.05:
        return "reversed"
    moved = round(abs(now) - abs(before), decimals)
    return "widened" if moved > 0 else "narrowed" if moved < 0 else "unchanged"


def gap(release, table: str, field: str, a: str | list[str], b: str, across: str | None = None,
        where: Where = None) -> str:
    """How far apart are groups, and is the gap growing? a minus b for groups of one field
    ($ex_gap), everything else the same, and the same gap a year
    (or a month) earlier: widened, narrowed or reversed. `a` a list: each against b; `a` "*":
    every group against b (b may be the total). `across` another field: the gap within each of
    its groups (one a only). Groups that differ in more than one field (where a list of groups):
    the gap within each. It computes every difference: never subtract numbers yourself."""
    t = release.table(table)
    groups = _custom(t, where)
    if groups:
        return _result("gap", {"table": table, "field": field, "a": a, "b": b, "across": across, "where": where},
                       _within(gap, release, groups, {"table": table, "field": field, "a": a, "b": b, "across": across}))
    _field(t, field, where, "of the gap")
    b = t._check(field, b)
    if a == "*":
        a_list = [g for g in t.values[field] if g not in (b, TOTAL.get(field))]
    else:
        a_list = [t._check(field, g) for g in (a if isinstance(a, list) else [a])]
    if b in a_list or not a_list:
        raise Refusal("a and b are the same group" if a_list else "give at least one group as a")
    if across and len(a_list) > 1:
        raise Refusal("across takes one pair: one group as a")
    where = dict(where or {})
    # read at b: the gap's own field needs no total (HCES's rural and urban, with no figure for both)
    s = t.settings({**where, field: b})
    vb = t.value(s.with_(**{field: b}))
    lines = [t.describe(t.settings(where, vary=[field]), [field])]
    refusals = []
    for one in a_list:
        try:
            va = t.value(s.with_(**{field: one}))
        except Refusal as refused:
            refusals.append(refused)
            lines.append(f"{one}: not published ({_why(refused)})")
            continue
        lines.append(f"{'overall: ' if len(a_list) == 1 else ''}{one} {t.val(va)}, {b} {t.val(vb)}; "
                     f"{one} minus {b} = {t.diff(va - vb)}")
        # the same gap earlier: "is it narrowing?" in one analysis (live run: an
        # analyst needed two calls, and another wrote that it couldn't be done with one)
        for label, p in compute.earlier(t, s.period):
            before = [t.rows(s.with_(period=p, **{field: g})) for g in (one, b)]
            if not all(before):
                lines.append(f"  {label} ({p}): not published for these settings")
                continue
            pa, pb = before[0][0]["value"], before[1][0]["value"]
            lines.append(f"  {label} ({p}): {one} {t.val(pa)}, {b} {t.val(pb)}; {one} minus {b} = {t.diff(pa - pb)}; "
                         f"since then the gap {_moved(pa - pb, va - vb, t.decimals)} ({t.diff((va - vb) - (pa - pb))})")
    if len(refusals) == len(a_list):
        raise refusals[0]                # as for one group: nearest() may answer on the nearest published
    a = a_list[0] if len(a_list) == 1 else a
    if across:
        va = t.value(s.with_(**{field: a}))
        _field(t, across, where, "across")
        if across == field:
            raise Refusal("across must be a different field from the gap's")
        pairs = compute.gaps_across(t, s, field, a, b, across)
        if len(pairs) < 2:
            raise Refusal(t.missing(t.settings({**where, field: a}, vary=[across]), [across]))
        gaps = {k: x - y for k, (x, y) in pairs.items()}
        lines.append(f"across {across}, widest first: " + "; ".join(
            f"{k} {t.val(pairs[k][0])} vs {t.val(pairs[k][1])} = {t.diff(g, False)}"
            for k, g in sorted(gaps.items(), key=lambda kv: -kv[1])))
        if across in SIDE_BY_SIDE:
            lines.append(f"not ranked: {SIDE_BY_SIDE[across]}")
        elif len(gaps) >= 3:
            lines.append(spread(across, gaps, t).text(lambda x: t.diff(x, False), t.scatter))
        overall = va - vb
        reversed_ = [k for k, g in gaps.items() if g * overall < 0 and abs(g) >= 0.05]
        if abs(overall) >= 0.05 and reversed_:
            lines.append(f"the gap is the other way round in: {', '.join(reversed_)}")
    return _result("gap", {"table": table, "field": field, "a": a, "b": b, "across": across,
                           "where": where}, lines)


# ---------------------------------------------------------------- time

def change(release, table: str, where: Where = None, by: str | None = None) -> str:
    """How much did it move since the previous year (annual tables), or the previous month and a
    year earlier (monthly)? In points. Several groups: side by side with the total; for two, how
    their gap moved. Two points in time only: rising or falling over many months is trend."""
    t = release.table(table)
    args = {"table": table, "where": where, "by": by}
    custom = _custom(t, where, periods=False, by=by)
    if custom:
        return _change_groups(t, custom, args)
    where, by, chosen = _listed(t, where, by)
    if by:
        _field(t, by, where, "compared")
    s = t.settings(where, vary=[by] if by else [])
    refs = compute.earlier(t, s.period)
    if not refs:
        raise Refusal(f"no period stored before {s.period} in {table} (stored: {t.stored()})")
    if not (_keep(t.groups(s, by), chosen) if by else t.rows(s)):
        raise Refusal(t.missing(s, [by] if by else []))
    lines = [t.describe(s, [by] if by else [])]
    for label, p in refs:
        if not by:
            now, before = t.rows(s)[0]["value"], t.rows(s.with_(period=p))
            lines.append(f"{label}: {p} {t.val(before[0]['value'])} -> {s.period} {t.val(now)}, "
                         f"{t.diff(now - before[0]['value'])}" if before
                         else f"{label}: {p} not published for these settings")
            continue
        pairs = _keep(compute.changes(t, s, by, p), chosen)
        diffs = {k: now - before for k, (before, now) in pairs.items()}
        lines.append(f"{label} ({p} -> {s.period}), rose most first: " + "; ".join(
            f"{k} {t.val(pairs[k][0])} -> {t.val(pairs[k][1])} ({t.diff(d, False)})"
            for k, d in sorted(diffs.items(), key=lambda kv: -kv[1])))
        if _has_total(t, by):
            try:
                total = [t.value(s.with_(**{by: TOTAL[by]}, **({"period": q} if q else {}))) for q in (p, None)]
                lines.append(f"  {_total(by)}: {t.val(total[0])} -> {t.val(total[1])} ({t.diff(total[1] - total[0], False)})")
            except Refusal:
                pass
        sp = spread(by, diffs, t) if len(diffs) >= 3 and by not in SIDE_BY_SIDE else None
        if sp:
            lines.append("  changes: " + sp.text(lambda x: t.diff(x, False), t.scatter))
    return _result("change", args, lines)


def _change_groups(t, custom, args):
    """change for groups each set on its own, the total on what they share, and for two how the
    gap between them moved."""
    groups, head, _, notes = _lines(t, None, None, custom=custom)
    now = t.periods[-1]
    refs = compute.earlier(t, now)
    if not refs:
        raise Refusal(f"no period stored before {now} in {t.name}")
    lines = [head(None), *notes]
    for label, p in refs:
        moved = {g: (v[p], v[now]) for g, v in groups.items() if p in v and now in v}
        lines.append(f"{label} ({p} -> {now}): " + "; ".join(
            f"{g} {t.val(b)} -> {t.val(a)} ({t.diff(a - b, False)})" for g, (b, a) in moved.items()) if moved
            else f"{label} ({p} -> {now}): not published for these groups")
        two = [g for g in moved if not _is_total(g)]
        if len(two) == 2 == len(custom):
            (x0, x1), (y0, y1) = moved[two[0]], moved[two[1]]
            lines.append(f"  {two[0]} minus {two[1]}: {t.diff(x0 - y0, False)} -> {t.diff(x1 - y1)}, "
                         f"the gap {_moved(x0 - y0, x1 - y1, t.decimals)}")
    return _result("change", args, lines)


def _by_period(t, s, by=None, chosen=None) -> dict:
    """{group: {period: value}} over every stored period, the chosen groups only (all if None),
    then the total; one group (None) without `by`."""
    if not by:
        return {None: {r["period"]: r["value"] for r in t.rows(s, all_periods=True)}}
    out, total = {}, {}
    for r in t.rows(s, vary=[by], all_periods=True):
        if r[by] == TOTAL.get(by):
            total[r["period"]] = r["value"]
        elif chosen is None or r[by] in chosen:
            out.setdefault(r[by], {})[r["period"]] = r["value"]
    if out and total:
        out[_total(by)] = total
    return out


def _lines(t, s, by, chosen=None, custom=None):
    """The groups an analysis over time draws, one line each: (groups {name: {period: value}},
    head(period) -> its first line, what a group is called, notes under the head). From `by`
    (with `chosen`), or from custom groups each set on its own, with the total on what they share."""
    if not custom:
        groups = _by_period(t, s, by, chosen)
        if not groups:
            raise Refusal(t.missing(s, [by]))
        return groups, lambda period: t.describe(s, [by], period=period), by, []
    common, differ = _common(custom), [f for f in _differ(custom) if f not in TIME]
    groups, notes = {}, []
    for label, w in custom:
        values = {r["period"]: r["value"] for r in t.rows(t.settings(w), all_periods=True)}
        if values:
            groups[label] = values
        else:
            notes.append(f"{label}: not published ({_why(t.missing(t.settings(w)))})")
    if not groups:
        raise Refusal(t.missing(t.settings(custom[0][1])))
    total = {r["period"]: r["value"] for r in t.rows(t.settings(common), all_periods=True)}
    if total:
        groups[_total_of(t, common)] = total
    if _not_like(custom):
        notes.append("the groups: " + _not_like(custom))
    base = t.settings(common, vary=differ)
    return groups, lambda period: t.describe(base, differ, period=period), "group", notes


def _is_total(g) -> bool:
    return str(g).startswith("total (")


def _gap_between(lines: dict) -> tuple | None:
    """For exactly two groups (the total aside): (a, b, {period: a minus b}) over the periods both
    have."""
    lines = {g: v for g, v in lines.items() if not _is_total(g)}
    if len(lines) != 2:
        return None
    (a, va), (b, vb) = lines.items()
    return a, b, {p: va[p] - vb[p] for p in va if p in vb}


def _gap_direction(a, b, d: dict, unit, t=None) -> list[str]:
    """Whether the gap between two lines is widening or narrowing, judged on the straight line
    through all its periods against how far they usually sit from it -- never on two end points
    (live run: a gap swinging between 2.1 and 3.8 points was called "widening" from
    April 2025's 2.9 against September 2026's 3.2). `t`: the table, whose figures say how a
    difference is written (points, or rupees); points without it."""
    diff = t.diff if t else (lambda x, word=True: f"{pts(x)} points" if word else pts(x))
    first, last = list(d)[0], list(d)[-1]
    out = [f"{a} minus {b} from {first} to {last}: {diff(d[first], False)} -> {diff(d[last])} "
           f"({diff(d[last] - d[first], False)}), but compare the line below, not two months"]
    if len(d) < 4:
        return out
    line = compute.trend_line(d, t.freq if t else compute.periods.of(first))
    verdict = compute.trend_verdict(line)
    if verdict != "no clear trend":
        size = sum(d.values()) / len(d)                  # which way is "wider" depends on the gap's sign
        wider = (line["per"] > 0) == (size > 0)
        verdict = ("slightly " if verdict.startswith("slightly") else "") + ("widening" if wider else "narrowing")
    per = t.per if t else (lambda x: f"{x:+.2f} points")
    scatter = t.scatter if t else (lambda x: f"{x:.1f} points")
    out.append(f"the gap's straight line: {per(round(line['per'], 2) + 0.0)} a {unit}; its {unit}s usually sit "
               f"{scatter(line['scatter'])} from the line: {verdict}")
    return out


def series(release, table: str, where: Where = None, by: str | None = None) -> str:
    """What happened period by period? Descriptive statistics, no verdict on direction: every
    value, months not published, lowest and highest, the biggest move, the latest streak, how the
    latest compares with the past, 3-month averages. For peaks, dips, seasonality or a one-off
    blip.$both_series Several groups: side by side with the total; for two, their gap each period. Rising or
    falling overall is trend."""
    t = release.table(table)
    args = {"table": table, "where": where, "by": by}
    custom = _custom(t, where, periods=False, by=by)
    if custom:
        return _series_by(t, _lines(t, None, None, custom=custom), args)
    if where and ({"period", "year"} & set(where)):
        raise Refusal("series covers every stored period; leave the period out of where")
    where, by, chosen = _listed(t, where, by)
    if by:
        _field(t, by, where, "compared")
        s = t.settings(where, vary=[by])
        return _series_by(t, _lines(t, s, by, chosen), args)
    s = t.settings(where)
    values = {r["period"]: r["value"] for r in t.rows(s, all_periods=True)}
    if not values:
        raise Refusal(t.missing(s))
    order = list(values)
    lines = [t.describe(s, period=f"{order[0]} to {order[-1]}"),
             "values: " + ", ".join(f"{p} {t.val(x)}" for p, x in values.items())]
    if compute.missing(order, t.freq):
        lines.append("not published: " + ", ".join(compute.missing(order, t.freq)))
    lo, hi = min(values, key=values.get), max(values, key=values.get)
    lines.append(f"lowest {t.val(values[lo])} ({lo}), highest {t.val(values[hi])} ({hi})")
    if len(order) > 2:
        moves = [(values[q] - values[p], p, q) for p, q in zip(order, order[1:])]
        d, p, q = max(moves, key=lambda m: abs(m[0]))
        lines.append(f"largest move between published periods: {p} -> {q} {t.diff(d)}")
    run = compute.streak(values, t.freq)
    if run and run["moves"] >= 2:
        lines.append(f"latest streak: {run['direction']} {run['moves']} {t.freq.unit}s "
                     f"in a row ({run['from']} to {order[-1]})")
    history = compute.against_history(values, t.val)
    lines.append(f"latest ({order[-1]}, {t.val(values[order[-1]])}): "
                 + (history or f"the same as {order[-2]}" if len(order) > 1 else "the only period"))
    n = t.freq.window           # periods averaged to smooth the series, for a frequency that has one
    if n:
        windows = [order[i:i + n] for i in range(len(order) - n + 1)
                   if t.freq.step(order[i + n - 1]) - t.freq.step(order[i]) == n - 1]       # n periods in a row
        if len(windows) >= 2:
            last, before = windows[-1], next((w for w in reversed(windows) if t.freq.step(w[-1]) <= t.freq.step(windows[-1][0]) - 1), None)
            avg = lambda w: sum(values[p] for p in w) / n
            unit, name = t.freq.unit, t.freq.name
            line = f"{n}-{unit} average (of the {name} rates, not a published figure): {last[0]} to {last[-1]} {t.val(avg(last))}"
            if before:
                line += f"; the {n} {unit}s before, {before[0]} to {before[-1]}, {t.val(avg(before))}"
            lines.append(line)
    return _result("series", {"table": table, "where": where}, lines)


def _series_by(t, drawn, args):
    groups, head, _, notes = drawn
    order = sorted({p for v in groups.values() for p in v})
    lines = [head(f"{order[0]} to {order[-1]}"), *notes]
    for g, values in groups.items():
        periods = list(values)
        lo, hi = min(values, key=values.get), max(values, key=values.get)
        history = compute.against_history(values, t.val)
        lines.append(f"{g}: " + ", ".join(f"{p} {t.val(x)}" for p, x in values.items()))
        lines.append(f"  {g}: lowest {t.val(values[lo])} ({lo}), highest {t.val(values[hi])} ({hi}), latest "
                     f"{periods[-1]} {t.val(values[periods[-1]])}" + (f", {history}" if history else ""))
    if compute.missing(order, t.freq):
        lines.append("not published: " + ", ".join(compute.missing(order, t.freq)))
    gap = _gap_between(groups)
    if gap:
        a, b, d = gap
        wide, narrow = max(d, key=lambda p: abs(d[p])), min(d, key=lambda p: abs(d[p]))
        lines.append(f"{a} minus {b}: " + ", ".join(f"{p} {t.diff(x, False)}" for p, x in d.items()))
        lines.append(f"  widest {t.diff(d[wide])} ({wide}), narrowest {t.diff(d[narrow], False)} ({narrow})")
        # no verdict on whether it is widening here: series describes, trend judges
    return _result("series", args, lines)


def _stretch(t, values, start, end, name):
    """The published periods from `start` to `end`, and the ones not published between them."""
    for p in (start, end):
        if p not in t.periods:
            raise Refusal(t.no_period(p))
    if end < start:
        raise Refusal(f"{name}: {start} comes after {end}")
    held = {p: x for p, x in values.items() if start <= p <= end}
    if len(held) < 2:
        raise Refusal(f"{name}: fewer than 2 published periods from {start} to {end}")
    gaps = compute.missing([start, *held, end], t.freq)
    return held, gaps


def average(release, table: str, start: str, end: str, where: Where = None,
            vs_start: str | None = None, vs_end: str | None = None, by: str | None = None) -> str:
    """What was the level over a stretch of months? The average from `start` to `end` (e.g.
    2026-01 to 2026-06); with `vs_start` and `vs_end`, against another stretch. Several groups:
    one average each, with the total; for two, their gap. An average of a group's own monthly
    rates, not a published figure: never use it to combine groups ($ex_average_groups)."""
    t = release.table(table)
    if (vs_start is None) != (vs_end is None):
        raise Refusal("give both vs_start and vs_end, or neither")
    args = {"table": table, "start": start, "end": end, "where": where, "vs_start": vs_start, "vs_end": vs_end}
    stretches = [(start, end)] + ([(vs_start, vs_end)] if vs_start else [])
    custom = _custom(t, where, periods=False, by=by)
    if custom:
        return _average_by(t, _lines(t, None, None, custom=custom), stretches, {**args, "by": by})
    if where and ({"period", "year"} & set(where)):
        raise Refusal("the periods are set by start and end; leave the period out of where")
    where, by, chosen = _listed(t, where, by)
    if by:
        _field(t, by, where, "compared")
        return _average_by(t, _lines(t, t.settings(where, vary=[by]), by, chosen), stretches, {**args, "by": by})
    s = t.settings(where)
    values = {r["period"]: r["value"] for r in t.rows(s, all_periods=True)}
    if not values:
        raise Refusal(t.missing(s))
    lines = [t.describe(s, period="averages over periods")]
    means = []
    for a, b in stretches:
        held, gaps = _stretch(t, values, a, b, "average")
        means.append(sum(held.values()) / len(held))
        lines.append(f"average {a} to {b}: {t.val(means[-1])} ({len(held)} periods"
                     + (f"; not published, left out: {', '.join(gaps)}" if gaps else "") + ")")
    if len(means) == 2:
        lines.append(f"{start} to {end} minus {vs_start} to {vs_end}: {t.diff(means[0] - means[1])}")
    lines.append("an average of the monthly rates for one group, not a published figure")
    return _result("average", args, lines)


def _average_by(t, drawn, stretches, args):
    groups, head, _, notes = drawn
    lines = [head("averages over periods"), *notes]
    means = {}                                  # group -> [average of each stretch]
    for g, values in groups.items():
        parts = []
        for a, b in stretches:
            held, gaps = _stretch(t, values, a, b, "average")
            means.setdefault(g, []).append(sum(held.values()) / len(held))
            parts.append(f"{a} to {b} {t.val(means[g][-1])}" + (f" (not published, left out: {', '.join(gaps)})" if gaps else ""))
        line = f"{g}: " + "; ".join(parts)
        if len(stretches) == 2:
            line += f"; difference {t.diff(means[g][0] - means[g][1])}"
        lines.append(line)
    gap = _gap_between({g: dict(enumerate(m)) for g, m in means.items()})
    if gap:
        a, b, d = gap
        lines.append(f"{a} minus {b}: " + "; ".join(f"{x} to {y} {t.diff(d[i])}" for i, (x, y) in enumerate(stretches)))
    lines.append("averages of the monthly rates for each group, not published figures")
    return _result("average", args, lines)


def trend(release, table: str, where: Where = None, start: str | None = None, end: str | None = None,
          by: str | None = None) -> str:
    """Is it rising or falling overall? A straight line through the months (`start` to `end`, or
    all) and a verdict: rising, falling or no clear trend, judged against how far the months
    usually sit from the line. $trend_tables
    Several groups: one line each, with the total; for two, whether their gap is widening. Not a
    test of statistical significance: $publisher publishes no margins of error."""
    args, lines, _ = _trend(release.table(table), where, start, end, by)
    return _result("trend", args, lines)


def told_of_series(tables) -> dict:
    """What series' and trend's descriptions say of the release's kinds of year ($both_series,
    $trend_tables): as before when no figure is held in a year other than the calendar's; else
    that such a figure gets each series apart (`in_series`)."""
    years = next((len(t.periods) for t in tables if t.freq is ANNUAL), 0)
    split = next((t for t in tables if not t.freq.within_year and not t.freq.calendar), None)
    if split is None:
        return {"both_series": "", "trend_tables": f"Monthly tables only: the annual ones hold {years} years, so use change."}
    both = (f"A figure held in both annual and {split.freq.said} years gets each series apart, never one across "
            "both: they overlap in time.")
    return {"both_series": f" {both}",
            "trend_tables": f"Monthly tables, and the {split.freq.said} ones ({split.periods[0]} to "
                            f"{split.periods[-1]}). {both} The annual ones alone hold {years} years, so use change."}


def _trend(t, where, start, end, by):
    """One table's trend: (the result's args, its lines, {group, or None for one line: verdict})."""
    table = t.name
    args = {"table": table, "where": where, "start": start, "end": end, "by": by}
    custom = _custom(t, where, periods=False, by=by)
    if custom:
        return args, *_trend_by(t, _lines(t, None, None, custom=custom), start, end)
    if where and ({"period", "year"} & set(where)):
        raise Refusal("the periods are set by start and end; leave the period out of where")
    where, by, chosen = _listed(t, where, by)
    if by:
        _field(t, by, where, "compared")
        return {**args, "by": by}, *_trend_by(t, _lines(t, t.settings(where, vary=[by]), by, chosen), start, end)
    s = t.settings(where)
    values = {r["period"]: r["value"] for r in t.rows(s, all_periods=True)}
    if not values:
        raise Refusal(t.missing(s))
    asked = start, end
    start, end = start or t.periods[0], end or t.periods[-1]
    held, gaps = _stretch(t, values, start, end, "trend")
    if len(held) < 4:
        raise Refusal(f"a trend needs at least 4 published periods; {start} to {end} has {len(held)}" + _few(t))
    start, end, gaps = _held_span(t, held, asked)
    first, last = list(held)[0], list(held)[-1]
    line = compute.trend_line(held, t.freq)
    unit = t.freq.unit
    over, scatter = line["over"], line["scatter"]
    lines = [t.describe(s, period=f"{start} to {end}"),
             f"straight line: {t.per(line['per'])} a {unit}, {t.diff(over)} from {first} to {last}"
             + (f" ({len(held)} periods; not published: {', '.join(gaps)})" if gaps else f" ({len(held)} periods)"),
             f"{_ends(t, held)} (levels; the line, not these two, says the direction)",
             f"the {unit}s usually sit {t.scatter(scatter)} from the line"]
    verdict = compute.trend_verdict(line)
    if verdict == "no clear trend":
        lines.append(f"{verdict}: the change along the line is no larger than the usual scatter around it")
    elif verdict.startswith("slightly"):
        lines.append(f"{verdict}: the change along the line is larger than the usual scatter, but less than twice it")
    else:
        lines.append(f"{verdict}: the change along the line is more than twice the usual scatter around it")
    lines.append(NO_MARGINS)
    return {"table": table, "where": where, "start": start, "end": end}, lines, {None: verdict}


def _held_span(t, held: dict, asked: tuple, published=None) -> tuple:
    """A trend's stretch as said: the start and end asked for, or where its figures begin and end
    when none was asked -- not the table's first and last periods, which another series of the
    table may set (CPI food by sector: "+5.80 points from 2014-01" for a line from 2026-01).
    Returns (start, end, the periods not published between them)."""
    order = sorted(published or held, key=t.freq.step)
    start, end = asked[0] or order[0], asked[1] or order[-1]
    gaps = compute.missing([start, *order, end], t.freq)
    return start, end, [start] * (start not in order) + gaps + [end] * (end not in order and end != start)


def _ends(t, held: dict) -> str:
    """The first and last published values of a trend's stretch: the line gives only the change,
    so a brief had no levels to give (final eval Q15, 2026-12-10: industrial growth "+4.7 points",
    never where it started or ended)."""
    first, last = list(held)[0], list(held)[-1]
    return f"at its ends: {t.val(held[first])} in {first}, {t.val(held[last])} in {last}"


def _few(t) -> str:
    """Why a table with one period a year has too few for a trend: change is the analysis."""
    return "" if t.freq.within_year else f": the {t.freq.said} tables hold {len(t.periods)} {t.freq.unit}s, so use change"


def _trend_by(t, drawn, start, end):
    """Several groups' lines: (lines, {group: verdict})."""
    groups, head, noun, notes = drawn
    asked = start, end
    start, end = start or t.periods[0], end or t.periods[-1]
    for p in (start, end):
        if p not in t.periods:
            raise Refusal(t.no_period(p))
    unit = t.freq.unit
    fits, short = {}, []
    for g, values in groups.items():
        held = {p: x for p, x in values.items() if start <= p <= end}
        if len(held) >= 4:
            fits[g] = (compute.trend_line(held, t.freq), held)
        else:
            short.append(str(g))
    if not fits:
        raise Refusal(f"a trend needs at least 4 published periods for a group; {start} to {end} has fewer" + _few(t))
    # the months MoSPI skipped inside the stretch, as the one-figure trend says them (eval: a
    # brief resting on this result never said March 2026 wasn't published)
    start, end, gaps = _held_span(t, None, asked, {p for _, held in fits.values() for p in held})
    lines = [head(f"{start} to {end}"), *notes, f"one straight line per {noun}, steepest rise first:"]
    if gaps:
        lines.append("not published: " + ", ".join(gaps))
    # the total after the groups, not ranked among them; each line from its own first to last period
    for g, (line, held) in sorted(fits.items(), key=lambda kv: (_is_total(kv[0]), -kv[1][0]["per"])):
        lines.append(f"  {g}: {t.per(line['per'])} a {unit}, {t.diff(line['over'])} from {list(held)[0]} to {list(held)[-1]}; "
                     f"{compute.trend_verdict(line)} (its {unit}s usually sit {t.scatter(line['scatter'])} from the line); "
                     f"{_ends(t, held)}")
    if short:
        lines.append(f"  fewer than 4 published periods, no line: {', '.join(short)}")
    gap = _gap_between({g: held for g, (_, held) in fits.items()})
    if gap:
        a, b, d = gap
        first, last = list(d)[0], list(d)[-1]
        if d[first] * d[last] < 0 and min(abs(d[first]), abs(d[last])) >= 0.05:
            lines.append(f"the lines crossed: {a} minus {b} was {t.diff(d[first], False)} in {first}, {t.diff(d[last], False)} in {last}")
        lines += _gap_direction(a, b, d, unit, t)
    lines.append(NO_MARGINS)
    return lines, {g: compute.trend_verdict(line) for g, (line, _) in fits.items()}


# ---------------------------------------------------------------- across states, any field, or time

OVER_TIME, MIN_POINTS = compute.PERIOD, compute.MIN_POINTS     # relate's `across` "period"


def _enough(t) -> list:
    """What relate can take as its points in this table: every field with at least MIN_POINTS
    groups (not a setting: its values are measures or overlapping bands), and the period when
    the table holds that many periods."""
    fields = [f for f in t.fields if f not in (*t.measures, *t.bands)
              and len([v for v in t.values[f] if v != TOTAL.get(f)]) >= MIN_POINTS]
    return fields + ([OVER_TIME] if len(t.periods) >= MIN_POINTS else [])


def _sides(release, x_table, y_table, x_where, y_where, across=ACROSS):
    tx, ty = release.table(x_table), release.table(y_table or x_table)
    if across == OVER_TIME and tx.freq is not ty.freq:
        raise Refusal(f"relate over time pairs like periods: {tx.name} is {tx.freq.said}, {ty.name} "
                      f"{ty.freq.said}; take two tables of one frequency (join puts them side by side)")
    sides = []
    for name, where in ((x_table, x_where), (y_table or x_table, y_where)):
        t = release.table(name)
        plural = compute.points(across, t)
        if across == OVER_TIME:
            if where and {"period", "year"} & set(where):
                raise Refusal("relate over time takes every period both tables have; leave period out of where")
            s = t.settings(where)
            if len(t.rows(s, all_periods=True)) < 2:
                raise Refusal(t.missing(s))
        else:
            if across not in t.fields:
                having = [u.name for u in release.tables.values() if across in u.fields]
                # the tables that have them, by name (span-test refusals name what to use instead);
                # a release without any (a dataset with no states) says that, not an empty list
                raise Refusal(f"{name} has no {plural}; relate works across {plural}"
                              + (f" (tables with them: {', '.join(having)})" if having
                                 else f", and no table here has {plural}")
                              + (f"; or give across: {', '.join(_enough(t))}" if _enough(t) else ""))
            if across != ACROSS and across not in _enough(t):
                n = len([v for v in t.values[across] if v != TOTAL.get(across)])
                raise Refusal(f"{name}: {across} has {n} groups; a correlation needs {MIN_POINTS} or more points"
                              + (f"; across can be: {', '.join(_enough(t))}" if _enough(t) else ""))
            if where and across in where:
                raise Refusal(f"relate compares {plural}; leave {across} out of where")
            s = t.settings(where, vary=[across])
            if len(t.groups(s, across)) < 2:
                raise Refusal(t.missing(s, [across]))
        sides.append((t, s))
    (tx, sx), (ty, sy) = sides
    if tx is ty and sx.values == sy.values and (across == OVER_TIME or sx.period == sy.period):
        raise Refusal("x and y are the same figures; set y_where (or y_table) to something else")
    return tx, sx, ty, sy


def _pairs(c, plural, both, tx=None, ty=None) -> str:
    """Each point's two figures; of more than MAX_LOOKUPS points (CPI's 358 items), the 5 with the
    highest x and the 5 with the lowest. `tx`, `ty`: the tables, whose figures say how each is
    written (an amount "₹30,531", quoted so)."""
    fx, fy = (tx.val if tx else num), (ty.val if ty else num)
    shown = both
    head = f"{plural} (x, y): "
    if len(both) > MAX_LOOKUPS:
        order = sorted(both, key=lambda k: -c["x"][k])
        shown = order[:5] + ["..."] + order[-5:]
        head = f"{plural} (x, y), the 5 highest and lowest x of {len(both)}: "
    return head + "; ".join(k if k == "..." else f"{k} {fx(c['x'][k])}, {fy(c['y'][k])}" for k in shown)


def relate(release, x_table: str, y_table: str | None = None, x_where: Where = None,
           y_where: Where = None, by: str | None = None, across: str | None = None) -> str:
    """Do two figures go together across $across_plural? E.g. $ex_relate, each with its own `x_where` and `y_where`: the correlation,
    the points that drive it, and whether the link is true by definition. `across`: the points,
    $across_plural unless set: any field with 10 or more groups, or "period" (each period both
    tables have is a point). Several groups (`by`, or the groups in x_where): a correlation within
    each, with the total; each group's settings apply to both figures. Describes the points
    ($across_plural: $describes), not causes."""
    args = {"x_table": x_table, "y_table": y_table, "x_where": x_where, "y_where": y_where, "across": across}
    groups = _custom(release.table(x_table), x_where)
    if groups:
        # like `by`: each group's settings apply to both figures
        if by or isinstance(y_where, list):
            raise Refusal("give the list of groups in x_where only (each applies to both figures), and no by")
        return _result("relate", args, _within(relate, release, groups,
                                               {"x_table": x_table, "y_table": y_table, "y_where": y_where,
                                                "across": across},
                                               key="x_where", also="y_where"))
    across = across or ACROSS
    x_where, by, cx = _listed(release.table(x_table), x_where, by)
    y_where, by, cy = _listed(release.table(y_table or x_table), y_where, by)
    if cx and cy and set(cx) != set(cy):
        raise Refusal("list the same groups in x_where and y_where, or in one of them only")
    if by:
        return _relate_by(release, x_table, y_table, x_where, y_where, by, cx or cy, {**args, "by": by}, across)
    tx, sx, ty, sy = _sides(release, x_table, y_table, x_where, y_where, across)
    plural = compute.points(across, tx)
    c = compute.relate(tx, sx, ty, sy, across)
    both = sorted(set(c["x"]) & set(c["y"]))
    if across == OVER_TIME:                 # the stretch both have, not each side's latest period
        span = f"{both[0]} to {both[-1]}" if both else None
        lines = [f"x: {tx.describe(sx, period=span)}", f"y: {ty.describe(sy, period=span)}"]
    else:
        lines = [f"x: {tx.describe(sx, [across])}", f"y: {ty.describe(sy, [across])}"]
    # the points left out of the pairing, said as join says them (before, dropped unsaid: the
    # 2012 base's two old territories, and states one survey doesn't cover)
    unpaired = [f"not in {side} ({t.name}): " + "; ".join(map(str, c[f"only_{other}"]))
                for side, other, t in (("x", "y", tx), ("y", "x", ty)) if c[f"only_{other}"]]
    if c.get("too_few"):
        lines.append(f"only {c['n']} {plural} have both figures: too few for a correlation ({MIN_POINTS} needed)")
        return _result("relate", args, lines + unpaired)
    if c.get("pearson") is None or c.get("spearman") is None:
        lines.append(f"one of the two doesn't vary across {plural}: no correlation")
        return _result("relate", args, lines)
    lines.append(f"{c['n']} {plural}: ordinary correlation r = {c['pearson']:.2f}, "
                 f"rank correlation rho = {c['spearman']:.2f}")
    lines += unpaired
    lines.append(compute.strength(c["pearson"], c["n"], plural))
    if c["agree"]:
        lines.append("the two agree")
    else:
        lines.append(f"they disagree: a few {plural} pull the ordinary one; r without each: " + ", ".join(
            f"{m['name']} {m['pearson_without']:.2f}" for m in c["most_influential"]))
    if c["built_in"]:
        lines.append(f"BUILT IN, not a finding: {c['built_in']}")
    lines.append(describes(tx, ty) if across == ACROSS else f"this describes {'these ' if across == OVER_TIME else ''}{plural}, not causes")
    lines.append(_pairs(c, plural, both, tx, ty))
    return _result("relate", args, lines)


def _relate_by(release, x_table, y_table, x_where, y_where, by, chosen, args, across=ACROSS):
    """relate within each group of `by` (the chosen ones, if listed) and the total: one
    correlation per group, the points' figures left out (relate without `by` lists them)."""
    tx = release.table(x_table)
    ty = release.table(y_table or x_table)
    plural = compute.points(across, tx)
    if by == across:
        raise Refusal(f"relate compares {plural} already; give by another field, e.g. {examples_of(tx)['relate_by']}")
    for t, where in ((tx, x_where), (ty, y_where)):
        _field(t, by, where, "compared")
    groups = [g for g in tx.values[by] if g != TOTAL.get(by) and g in ty.values[by]
              and (chosen is None or g in chosen)]
    if _has_total(tx, by) and _has_total(ty, by):
        groups.append(TOTAL[by])
    vary = [by] if across == OVER_TIME else [across, by]
    lines = [f"x: {tx.describe(tx.settings(x_where, vary=vary), vary)}",
             f"y: {ty.describe(ty.settings(y_where, vary=vary), vary)}"]
    done, refusals = 0, []
    for g in groups:
        name = _total(by) if g == TOTAL.get(by) else g
        try:
            gx, sx, gy, sy = _sides(release, x_table, y_table, {**(x_where or {}), by: g}, {**(y_where or {}), by: g},
                                    across)
        except Refusal as e:
            refusals.append(e)
            lines.append(f"{name}: not published ({_why(e)})")
            continue
        c = compute.relate(gx, sx, gy, sy, across)
        if c.get("too_few") or c.get("pearson") is None or c.get("spearman") is None:
            lines.append(f"{name}: too few {plural} with both figures, or no variation: no correlation")
            continue
        done += 1
        lines.append(f"{name}: {c['n']} {plural}, r = {c['pearson']:.2f}, rho = {c['spearman']:.2f}; "
                     f"{compute.strength(c['pearson'], c['n'], plural)}"
                     + ("" if c["agree"] else f"; the two disagree: a few {plural} pull r")
                     + (f"; BUILT IN, not a finding: {c['built_in']}" if c["built_in"] else ""))
    if refusals and len(refusals) == len(groups):
        raise refusals[0]                # as for one group: nearest() may answer on the nearest published
    if not done:
        raise Refusal(f"no group of {by} has both figures for enough {plural}")
    lines.append(describes(release.table(x_table), release.table(y_table or x_table)) if across == ACROSS
                 else f"this describes {'these ' if across == OVER_TIME else ''}{plural}, not causes")
    return _result("relate", args, lines)


# ---------------------------------------------------------------- tables side by side

MAX_SIDES = 4
JOIN_TIME = ("period", "year")
JoinWhere = Annotated[dict | None, WithJsonSchema(
    {"type": ["object", "null"], "description": "settings for every table; a list as a by field's value keeps those groups only"})]
EachSettings = Annotated[list[dict] | None, WithJsonSchema(
    {"type": ["array", "null"], "description": "each table's own settings, in the order of tables"})]
# the schemas Pydantic writes for these (anyOf, titles) cost ~100 tokens on every analyst call
Fields = Annotated[str | list[str], WithJsonSchema({"type": ["string", "array"]})]
Text = Annotated[str | None, WithJsonSchema({"type": ["string", "null"]})]


def join(release, tables: list[str], by: Fields, where: JoinWhere = None,
         each_where: EachSettings = None, start: Text = None, end: Text = None) -> str:
    """Figures from 2 to 4 tables side by side, one row per group they share. `by`: the fields
    to line up on, any the tables all have, and period (monthly with monthly, annual with annual)
    or year (a monthly table then needs one month of each year in each_where, e.g. {"month":
    12}); `start` and `end` narrow the periods. Rows only some tables have are listed apart.
    Whether two figures go together across $across_plural is relate."""
    by = [by] if isinstance(by, str) else list(by or [])
    args = {"tables": tables, "by": by, "where": where, "each_where": each_where, "start": start, "end": end}
    if not 2 <= len(tables or []) <= MAX_SIDES:
        raise Refusal(f"give 2 to {MAX_SIDES} tables")
    if not by:
        raise Refusal("give by: the fields to line up on")
    if isinstance(where, list):
        raise Refusal("where here is one set of settings for every table; each table's own go in each_where")
    each = list(each_where or [])
    if len(each) > len(tables) or any(not isinstance(w, dict) for w in each):
        raise Refusal("each_where is one set of settings per table, in the order of tables")
    each += [{}] * (len(tables) - len(each))
    sides = [release.table(name) for name in tables]
    # "month" (or "quarter") for every period, when every table is published so (span test: both
    # runs wrote by "month", and each sent the refused call again unchanged until stopped)
    freqs = sorted({t.freq for t in sides}, key=lambda f: (f.per_year, f.starts))
    if len(freqs) == 1 and freqs[0].part in by:
        by = ["period" if f == freqs[0].part else f for f in by]
    time = [f for f in by if f in JOIN_TIME]
    fields = [f for f in by if f not in JOIN_TIME]
    if len(time) > 1:
        raise Refusal("line up on period or on year, not both")
    # a July-June year overlaps two calendar years: no year or period is in both
    if time and len({f.starts for f in freqs}) > 1:
        raise Refusal("; ".join(f"{', '.join(t.name for t in sides if t.freq == f)}: years run {f.months}" for f in freqs)
                      + f"; no {time[0]} is in both. Give each table its own period in each_where and line up on "
                        "another field")
    within = [f for f in freqs if f.within_year]
    pick = " and ".join(f"one {f.unit} of each year in each_where for the {f.said} tables "
                        f'(e.g. {{"{f.part}": {f.per_year}}})' for f in within)
    part = next((f for f in by if f in TIME and f not in JOIN_TIME), None)
    if part:
        raise Refusal(f'a {part} of the year is not in every table: give by "year"' + (f", with {pick}" if pick else ""))
    if time == ["period"] and len(freqs) > 1:
        raise Refusal("; ".join(f"{', '.join(t.name for t in sides if t.freq == f)}: {f.unit}s" for f in freqs)
                      + f"; no period is in both. Line up on year, with {pick}, or give each its own period in "
                      "each_where and line up on another field")
    if (start or end) and not time:
        raise Refusal("start and end narrow the periods lined up on: give by period or year, or set each "
                      "table's period in where or each_where")
    shared = dict(where or {})
    chosen = {}
    for f in list(shared):
        if isinstance(shared[f], list):
            if f not in fields:
                raise Refusal(f"a list in where is the groups to keep of a field lined up on; {f} is not in by")
            chosen[f] = shared.pop(f)
        elif f in by:
            raise Refusal(f"'{f}' is lined up on and also set in where: list the groups to keep instead")
    columns, keys = [], []
    for letter, t, own in zip("ABCD", sides, each):
        for f in fields:
            if f not in t.fields:
                common = [g for g in sides[0].fields if all(g in u.fields for u in sides)]
                raise Refusal(f"{t.name} has no field '{f}'. Fields the tables all have: "
                              f"{', '.join(common + list(JOIN_TIME)) if common else ', '.join(JOIN_TIME)}")
        w = {**shared, **own}
        for k in w:
            if k not in t.fields and k not in TIME:
                raise Refusal(f"{t.name} has no field '{k}'. Its fields: {', '.join(t.fields)}; give a table's "
                              "own settings in each_where")
        # one part of each year (a month, a quarter), for lining a table up on year
        given = {k: w.pop(k) for k in [k for k in w if k in TIME and k not in JOIN_TIME]}
        for k in given:
            if time != ["year"]:
                raise Refusal(f"{t.name}: {k} picks one {k} of each year when lining up on year; for one {k} "
                              'set period, e.g. {"period": "2025-12"}')
            if k != t.freq.part and k in own:
                raise Refusal(f"{t.name} is {t.freq.said}: it has no {k}s")
        chosen_part = given.get(t.freq.part) if t.freq.part else None     # another frequency's part is for its tables
        if time and {"period", "year"} & set(w):
            raise Refusal(f"{t.name}: the periods are lined up on; leave the period out of where (start and end narrow them)")
        if time == ["year"] and t.freq.within_year and chosen_part is None:
            f = t.freq
            raise Refusal(f"{t.name} is {f.said}: say which {f.unit} of each year to line up on year, in each_where "
                          f'(e.g. {{"{f.part}": {f.per_year}}}); a year holds {f.per_year} of its {f.unit}s')
        mm = None
        if chosen_part is not None:
            mm = t.freq.part_value(chosen_part)
            if mm is None:
                raise Refusal(f"{t.name}: {t.freq.part} {chosen_part!r} is not a {t.freq.unit}; give 1 to {t.freq.per_year}")
        s = t.settings(w, vary=fields)
        keep = {f: {t._check(f, g) for g in groups} for f, groups in chosen.items()}
        got = {}
        for r in t.rows(s, vary=fields, all_periods=bool(time)):
            if any(r[f] not in groups for f, groups in keep.items()):
                continue
            period = r["period"]
            if mm and t.freq.part_of(period) != mm:
                continue
            at = period[:4] if time == ["year"] and t.freq.calendar else period     # a July-June year is its period
            if time and (start and at < str(start)[:len(at)] or end and at > str(end)[:len(at)]):
                continue
            got[tuple(at if f in JOIN_TIME else r[f] for f in by)] = (r["value"], period)
        if not got:
            raise Refusal(t.missing(s, fields))
        columns.append((letter, t, s, got))
        keys.append(got)
    both, _ = compute.line_up(keys)
    if not both:
        raise Refusal(f"no {' x '.join(by)} in all the tables: " + "; ".join(
            f"{letter} has {', '.join(' '.join(map(str, k)) for k in list(got)[:5])}{', ...' if len(got) > 5 else ''}"
            for letter, _, _, got in columns))
    if len(both) > MAX_LOOKUPS:
        raise Refusal(f"{len(both)} rows at once is too many (at most {MAX_LOOKUPS}): narrow with start and end, "
                      "a list of the groups to keep in where, or fewer fields in by")

    def order(k):           # periods in order, then groups by name, a field's total last
        return tuple((0, v) if f in JOIN_TIME else (v == TOTAL.get(f), str(v)) for f, v in zip(by, k))

    both.sort(key=order)
    lines = []
    for letter, t, s, got in columns:
        used = sorted({got[k][1] for k in both})
        period = used[0] if len(used) == 1 else (f"{used[0]} to {used[-1]}" if time == ["period"] else ", ".join(used))
        lines.append(f"{letter}: {t.name}: {t.describe(s, fields, period=period)}")
    lines.append(f"by {', '.join(by)}: {', '.join(letter for letter, *_ in columns)}")
    for k in both:
        lines.append(f"{', '.join(map(str, k))}: " + ", ".join(
            f"{letter} {t.fmt(got[k][0])}" for letter, t, _, got in columns))
    # each column's lowest and highest, small territories set apart, as compare writes them (span
    # test: read off 37 rows by the model, one claim named the second lowest as the lowest, and
    # both headlined a territory's 10% that compare sets apart as a statistical outlier)
    if len(by) == 1 and by[0] not in SIDE_BY_SIDE:
        for letter, t, _, got in columns:
            named = {k[0]: got[k][0] for k in both if k[0] != TOTAL.get(by[0])}
            sp = spread(by[0], named, t) if len(named) >= 3 else None
            if sp:
                lines.append(f"{letter}: {sp.text(t.val, t.scatter)}")
    # rows only some tables have; over time, only inside the stretch every table covers (a table
    # from 2014 against one from 2025 is not 130 missing months), a period missing for every group
    # said once ("2026-03")
    at = by.index(time[0]) if time else None
    if time:
        # each table's stretch, as the rows are keyed: years when lining up on year
        cut = (lambda p: str(p)[:4]) if time == ["year"] and freqs[0].calendar else freqs[0].normal
        first = max([cut(t.periods[0]) for t in sides] + ([cut(start)] if start else []))
        last = min([cut(t.periods[-1]) for t in sides] + ([cut(end)] if end else []))
    _, lacks = compute.line_up(keys, within=(lambda k: first <= k[at] <= last) if time else None)
    every = set(both).union(*lacks)             # the groups counted: those of the stretch every table covers
    for (letter, t, _, got), lacking in zip(columns, lacks):
        lacking = sorted(lacking, key=order)
        names = []
        for k in lacking:
            if time and fields and all(o in lacking for o in every if o[at] == k[at]):
                if k[at] not in names:
                    names.append(k[at])
            else:
                names.append(", ".join(map(str, k)))
        if names:
            lines.append(f"not in {letter} ({t.name}): " + "; ".join(names[:SHOWN])
                         + (f"; {len(names) - SHOWN} more" if len(names) > SHOWN else ""))
    periods = {letter: sorted({got[k][1] for k in both}) for letter, _, _, got in columns}
    if not time and len({tuple(p) for p in periods.values()}) > 1:
        lines.append("note: the tables are for different periods (" + ", ".join(
            f"{letter} {', '.join(p)}" for letter, p in periods.items()) + "): side by side, not one moment")
    return _result("join", args, lines)


# ---------------------------------------------------------------- where to look next

def drill(release, table: str, where: Where = None) -> str:
    """Which field matters most? When you don't know where to look: for every field not set in
    `where`, how far apart its groups are, widest first; then compare or gap on that field.
    Groups that differ in more than one field (where a list of groups): the same within each."""
    t = release.table(table)
    groups = _custom(t, where)
    if groups:
        return _result("drill", {"table": table, "where": where}, _within(drill, release, groups, {"table": table}))
    s = t.settings(where)
    headline = t.value(s)
    found, closed = [], []
    for f in t.fields:
        if f not in TOTAL or f in s.named:
            continue
        sp = spread(f, t.groups(s, f), t)
        if sp is None:
            closed.append(f)
        else:
            found.append((sp.width, f"  {f}: {sp.text(t.val, t.scatter)}"))
    lines = [t.describe(s), f"value: {t.val(headline)}"]
    if found:
        lines.append("split next by, groups differing most first:")
        lines += [text for _, text in sorted(found, key=lambda x: -x[0])]
    if closed:
        lines.append("not published split with these settings: " + ", ".join(closed))
    return _result("drill", {"table": table, "where": where}, lines)


# ---------------------------------------------------------------- does it hold elsewhere?

def _other_period(t, period):
    """The period to recheck against: a year earlier (several periods a year), or the other
    stored year."""
    if t.freq.within_year:
        year_ago = t.freq.year_ago(period)
        return year_ago if year_ago in t.periods else None
    i = t.periods.index(period)
    return t.periods[i - 1] if i > 0 else (t.periods[i + 1] if i + 1 < len(t.periods) else None)


def _variants(release, analysis, args):
    """(label, changed args): the same request in the other period and on each other value of the
    table's measures (none for a table without one)."""
    keys = ["where"] if "table" in args else ["x_where", "y_where"]
    first = release.table(args.get("table") or args["x_table"])
    given = args.get(keys[0]) or {}
    wheres = given if isinstance(given, list) else [given]          # several groups: the first's settings
    # a value with lists (several groups or periods at once): the setting from its single values
    s = first.settings({k: v for k, v in wheres[0].items() if not isinstance(v, list)})
    spans_periods = any(isinstance(w.get("period"), list) or isinstance(w.get("year"), list)
                        or ({"period", "year"} & set(w) and isinstance(given, list)) for w in wheres)
    over_time = analysis in ("series", "change", "average", "trend") or args.get("across") == OVER_TIME
    if not over_time and not spans_periods:   # these span periods
        other = _other_period(first, s.period)
        if other:
            yield f"in {other}", {**args, **{k: _set(args.get(k), period=other) for k in keys}}
    for m in first.measures:
        for other in [v for v in first.values[m] if v != s.values[m]]:
            yield f"on {MEASURES.get(other, other)}", {**args, **{k: _set(args.get(k), **{m: other}) for k in keys}}


def _set(where, **settings):
    """`where` with these settings, in every group when it is a list of groups."""
    if isinstance(where, list):
        return [{**w, **settings} for w in where]
    return {**(where or {}), **settings}


_SETTINGS = "|".join(map(re.escape, (*BAND_FIELDS, *MEASURE_FIELDS))) or r"(?!)"     # no settings: matches nothing
ONLY_FOR = re.compile(rf"^(\w+): .*published only for ({_SETTINGS}) (.+)$")
# the note `nearest` puts under a result's id; the analyst's hand-in is checked against it
NOTE = re.compile(rf"^note: these figures are for ({_SETTINGS}) (.+?), not (.+?) as asked", re.M)
WHERES = (("where", "table"), ("x_where", "x_table"), ("y_where", "y_table"))
# a month ("2024-12") or a split year ("1950-51"), as a result writes it: each compared as text with
# a join's period of the table's own kind
PERIOD = re.compile(r"\b((?:19|20)\d\d-\d\d)\b")


def across_join(release, kwargs: dict, text: str) -> str:
    """A result whose periods sit on both sides of a table's join -- where its list of items and
    weights changes (CPI's 2024 base holds the 2012 base's figures, rescaled, before 2025) --
    with the dataset's note on it, as its last line. Read from the periods the result itself
    names: every analysis writes the ones it used (a series every month, a change both ends)."""
    periods = set(PERIOD.findall(text))
    notes = []
    joined = kwargs.get("tables") if isinstance(kwargs.get("tables"), list) else []
    for name in [kwargs.get(k) for k in ("table", "x_table", "y_table")] + joined:
        join = CATALOG.indicators.get(str(name).split("_")[0], {}).get("join") if name else None
        if join and any(p < join["at"] for p in periods) and any(p >= join["at"] for p in periods):
            note = f"note: across {join['at'][:4]}, {join['note']}"
            if note not in notes:
                notes.append(note)
    return "\n".join([text, *notes])


def nearest(release, analysis, kwargs: dict, tries=2, allow=(*BAND_FIELDS, *MEASURE_FIELDS)) -> str:
    """The analysis, or, when what was asked is published only for another value of a setting (an
    age group, a measure), the same analysis on the nearest one that is, saying so in its last
    line. `allow`: the settings it may move. An eval run: told
    "this split is published only for age 15 years and above", an analyst reported that the
    figures by education "are not published", and the brief said MoSPI doesn't publish them."""
    try:
        return analysis(release, **kwargs)
    except Refusal as refused:
        found = ONLY_FOR.match(str(refused))
        if not found or tries == 0 or found[2] not in allow:
            raise
        table, field, offered = found[1], found[2], [v.strip() for v in found[3].split(", ")]
        used = DEFAULTS[field] if DEFAULTS[field] in offered else offered[0]
        changed, asked = dict(kwargs), None
        for where_key, table_key in WHERES:
            this = kwargs.get(table_key) or (kwargs.get("x_table") if where_key == "y_where" else None)
            if this == table and where_key in analysis.__code__.co_varnames:
                given = kwargs.get(where_key) or {}
                first = given[0] if isinstance(given, list) and given and isinstance(given[0], dict) else given
                asked = asked or (first.get(field, DEFAULTS[field]) if isinstance(first, dict) else None)
                changed[where_key] = _set(given, **{field: used})
        if asked is None or asked == used:
            raise
        text = nearest(release, analysis, changed, tries - 1, allow)
        # first, under the id: at the end, two span-test analysts used the figures and wrote
        # claims that never said they were for another age group and measure than asked
        head, _, rest = text.partition("\n")
        return (f"{head}\nnote: these figures are for {field} {used}, not {asked} as asked "
                f"({asked} isn't published for this)\n{rest}")


# ---------------------------------------------------------------- a figure in two kinds of year
#
# A figure can be published in calendar years and in July-June years: two tables (ur_annual,
# ur_julyjune), two series that overlap in time, never one line (MoSPI publishes no joined one).
# One rule for every analysis (user, 2026-12-01), applied to every call here rather than in each:
#   A. a period named goes to the series it is written in: "2019-20" asked of ur_annual is
#      answered from ur_julyjune, said so; "2019", which two July-June years overlap, is refused
#      naming both (data.Table.no_period)
#   B. one moment, no period named: the table asked, at its latest (the newest series is the
#      calendar one; the release line says what each covers)
#   C. over all of time (series, trend; no start, end or period): each series apart, and for
#      trend whether they agree
#   D. one moment (value, compare, gap, drill, change; relate, each side) in a year no table of the
#      figure publishes as asked ("2024-25" of PLFS's unemployment, whose July-June years stop at
#      2023-24; "2023" of GDP, kept in April-March years only; "FY 2023-24" of unemployment, never
#      published April to March): from each series, its year sharing the most months with the one
#      asked (both, when two share as many), each its own figure with the months it shares, never
#      averaged (user, 2026-12-02). PLFS publishes calendar 2023 and 2024 and the July-June
#      2023-24: women's participation was 41.3%, 40.3% and 41.7%, outside both
#   E. years of two kinds in one call (a list of them; a trend or average from one kind to the
#      other), or a stretch in a kind not published: each series over its own years inside the
#      stretch, side by side, never one line or one difference across them (user, 2026-12-02)
#
# Which kind a year is: named in it ("FY 2023-24", "July-June 2023-24": periods.read; code writes
# the kind a task's or question's words name into the analysts' calls, agents/analyst.py), else
# its table's kind, and a bare "2023-24" the figure's own split kind (PLFS's July to June). A figure
# in one kind of year only is a series of one: rules D and E apply to it as to any.

ALL_OF_TIME = ("series", "trend")       # the analyses rule C applies to
ONE_MOMENT = ("value", "compare", "gap", "drill", "change", "relate")       # rule D's
STRETCHES = (("start", "end"), ("vs_start", "vs_end"))                      # rule E's, in trend and average
_PERIOD_KEYS = tuple(dict.fromkeys(("period", "year", *(f.column for f in FREQUENCIES))))
UNKNOWN = "split"       # a bare split year on a figure with no split series: any kind (periods.SPLIT)


def _written_by(u, v) -> bool:
    """Whether a period as asked is one of table u's kind: named so, or written so."""
    kind, text = periods.read(v)
    return u.freq is kind if kind else u.freq.written(text)


def _kind_of(period, sides) -> tuple:
    """(the kind of year a period asked of a figure is, the period as that kind writes it): the kind
    it names; calendar for "2023"; for a bare "2023-24", the figure's split kind, or UNKNOWN when it
    has none (or two). (None, period) when it is no year (a month, a quarter)."""
    kind, text = periods.read(period)
    if kind:
        return kind, text
    if ANNUAL.written(text):
        return ANNUAL, text
    split = [f for f in periods.SPLIT if f.written(text)]
    if not split:
        return None, text
    own = {u.freq for u in sides if u.freq in periods.SPLIT}
    return (own.pop() if len(own) == 1 else UNKNOWN), split[0].normal(text)


def _holder(sides, kind, text):
    """The series publishing a year as asked, or None."""
    return next((u for u in sides if (u.freq is kind if kind != UNKNOWN else u.freq in periods.SPLIT)
                 and text in u.periods), None)


def _span(kind, text) -> tuple:
    """The months a year asked covers; a split year of unknown kind, only the months both kinds
    share (July to March), so a stretch from it holds no year it might not."""
    if kind == UNKNOWN:
        spans = [f.span(text) for f in periods.SPLIT]
        return max(a for a, _ in spans), min(b for _, b in spans)
    return kind.span(text)


def _said(kind, text) -> str:
    return text if kind in (ANNUAL, UNKNOWN) else f"{text} ({kind.months})"


def _runs(sides) -> str:
    return "; ".join(f"{u.name}'s run {u.freq.months} ({u.stored()})" for u in sides)


def _resolve(sides, period) -> tuple | None:
    """Rule D for one year asked of a figure: None when a series publishes it as asked (or it is no
    year); else ([(table, period)] to answer it with, [notes])."""
    kind, text = _kind_of(period, sides)
    if kind is None or _holder(sides, kind, text):
        return None
    said, picks, parts, closest = _said(kind, text), [], [], []
    for u in sides:
        if u.freq is kind or (kind == UNKNOWN and not u.freq.calendar):
            continue
        if kind == UNKNOWN:              # the calendar years it overlaps, read either way
            both = (text[:4], str(int(text[:4]) + 1))
            chosen = [p for p in both if p in u.periods]
            gone = [p for p in both if p not in u.periods]
            if chosen:
                parts.append(f"{u.name} {' and '.join(chosen)}" + (f" ({', '.join(gone)} isn't published)" if gone else ""))
            picks += [(u, p) for p in chosen]
            continue
        over = periods.overlapping(kind.span(text), u.freq)
        held = [(p, m) for p, m in over if p in u.periods]
        if not held:
            continue
        best = max(m for _, m in held)
        chosen = [(p, m) for p, m in held if m == best]
        a = kind.span(text)
        words = [f"{p} (shares {m} months, {periods.months_text(max(a[0], u.freq.span(p)[0]), min(a[1], u.freq.span(p)[1]))})"
                 for p, m in chosen]
        # the others: a published one sharing fewer months, one sharing as many or more not published
        rest = [f"{p} shares {m}" + ("" if p in u.periods else " but isn't published") for p, m in over
                if (p, m) not in chosen and (p in u.periods or m >= best)]
        closest.append((best, u, chosen, f"{u.name} {' and '.join(words)}" + (f" ({'; '.join(rest)})" if rest else "")))
    # only the closest: a series whose nearest published year shares fewer months than another's is
    # named, not given (FY 2024-25 is mostly calendar 2024; PLFS's July-June years stop at 2023-24,
    # which shares only April to June 2024)
    top = max((best for best, *_ in closest), default=0)
    for best, u, chosen, part in closest:
        if best == top:
            parts.append(part)
            picks += [(u, p) for p, _ in chosen]
    dropped = [f"{u.name}'s nearest published, {' and '.join(p for p, _ in chosen)}, shares only {best} (not given)"
               for best, u, chosen, _ in closest if best < top]
    if not picks:
        return None
    many = len(picks) > 1
    kinds = [f.months for f in periods.SPLIT]
    which = ("the calendar years it overlaps, read either way (the question doesn't say whether it runs "
             f"{', '.join(kinds[:-1])} or {kinds[-1]})" if kind == UNKNOWN
             else "the year sharing the most months with it" + (" from each series" if len(parts) > 1 else "")
             if not many or len(parts) > 1 else "the years sharing the most months with it")
    notes = [f"note: {said} isn't published for {sides[0].name}'s figure; its years: {_runs(sides)}",
             f"note: below, {which}: {'; '.join(parts + dropped)}. "
             + (f"{'Neither' if len(picks) == 2 else 'None'} is the figure for {said}, nor is an average of them: "
                "that figure can lie outside them all" if many else f"It isn't the figure for {said}")]
    return picks, notes


def _asked(kwargs) -> list:
    """[(table key, [periods asked of it])]: in its where (a value, a list, or a list of groups)
    and, for `table`, start and end."""
    out = []
    for where_key, table_key in WHERES:
        given = kwargs.get(where_key)
        values = []
        for w in given if isinstance(given, list) else [given]:
            if isinstance(w, dict):
                for k in _PERIOD_KEYS:
                    v = w.get(k)
                    values += v if isinstance(v, list) else [] if v is None else [v]
        if table_key == "table":
            values += [kwargs[k] for k in ("start", "end", "vs_start", "vs_end") if kwargs.get(k)]
        out.append((table_key, [str(v) for v in values]))
    return out


def _to_series(release, kwargs) -> tuple[dict, list]:
    """Rule A: each table whose periods asked are written as another series' moved to that
    series' table, with a note for each."""
    changed, notes = dict(kwargs), []
    for table_key, values in _asked(kwargs):
        name = kwargs.get(table_key) or (kwargs.get("x_table") if table_key == "y_table" else None)
        if not values or name not in release.tables or not release.tables[name].other_years:
            continue
        t = release.tables[name]
        kinds = {next((u for u in (t, *t.other_years) if _written_by(u, v)), None) for v in values}
        if kinds <= {t, None}:
            continue
        if len(kinds - {None}) > 1:
            raise Refusal(f"{', '.join(values)}: years of two kinds ({' and '.join(u.freq.months for u in kinds if u)}), "
                          "which overlap in time; ask one kind at a time")
        u = next(iter(kinds - {None}))
        if table_key == "x_table" and not kwargs.get("y_table"):
            changed["y_table"] = name                   # y was x's table: it stays where it was
        changed[table_key] = u.name
        notes.append(f"note: {', '.join(values)} {'is a' if len(values) == 1 else 'are'} {u.freq.unit}"
                     f"{'' if len(values) == 1 else 's'}, so these figures are from {u.name}, not {name} as asked")
    return changed, notes


def _direction(verdict) -> str:
    return "rising" if "rising" in verdict else "falling" if "falling" in verdict else "no clear trend"


def _agreement(verdicts: dict) -> list:
    """Whether two series' trends agree: on the total, or group by group ({series: {group, or
    None for the total: verdict}})."""
    names = list(verdicts)
    if len(names) < 2:
        return [f"not compared: only {names[0]} has a line"] if names else []
    out = []
    a = names[0]
    for b in names[1:]:
        common = [g for g in verdicts[a] if g in verdicts[b]]
        same = [g for g in common if _direction(verdicts[a][g]) == _direction(verdicts[b][g])]
        differ = [g for g in common if g not in same]
        if common == [None]:
            out.append(f"{a} and {b} " + (f"agree: both {_direction(verdicts[a][None])}" if same
                                          else f"differ: {a} {verdicts[a][None]}, {b} {verdicts[b][None]}"))
            continue
        if same:
            out.append(f"{a} and {b} agree for: " + "; ".join(f"{g} ({_direction(verdicts[a][g])})" for g in same))
        if differ:
            out.append(f"{a} and {b} differ for: " + "; ".join(
                f"{g} ({a} {verdicts[a][g]}, {b} {verdicts[b][g]})" for g in differ))
    return out


def _each_series(release, analysis, kwargs, allow) -> str | None:
    """Rule C: series or trend over all of time on a figure held in two kinds of year: each
    series' own result, one after the other, and for trend whether they agree. None when the
    rule doesn't apply."""
    name = kwargs.get("table")
    if analysis.__name__ not in ALL_OF_TIME or name not in release.tables:
        return None
    t = release.tables[name]
    if not t.other_years or any(kwargs.get(k) for k in ("start", "end")) or any(v for _, v in _asked(kwargs)):
        return None
    sides = [t, *t.other_years]
    lines, verdicts, _ = _side_by_side(release, analysis, [(u.name, {**kwargs, "table": u.name}) for u in sides],
                                       allow, nearest)
    lines = [f"{len(sides)} series of this figure, each apart, never one across them (they overlap in time): "
             + "; ".join(f"{u.name}, years {u.freq.months}" for u in sides), *lines]
    if analysis.__name__ == "trend":
        lines += [*_agreement(verdicts), NO_MARGINS]
    return _result(analysis.__name__, {**kwargs, "series": [u.name for u in sides]}, lines)


def _side_by_side(release, analysis, runs, allow, run) -> tuple:
    """Each of [(label, call)] run on its own by `run`: (their result lines one after the other,
    then those refused, each said; trend's verdicts by table; whether a result said there are no
    margins of error). Refused when none answers."""
    parts, refused, verdicts, margins = [], [], {}, False
    for label, kw in runs:
        try:
            text = run(release, analysis, kw, allow=allow)
        except Refusal as e:
            refused.append(f"{label}: {e}")
            continue
        margins = margins or NO_MARGINS in text.split("\n")
        parts += [line for line in text.split("\n")[1:] if line != NO_MARGINS]
        if analysis.__name__ == "trend" and kw.get("table") in release.tables:
            try:
                verdicts[kw["table"]] = _trend(release.tables[kw["table"]], kw.get("where"), kw.get("start"),
                                               kw.get("end"), kw.get("by"))[2]
            except Refusal:
                pass
    if not parts:
        raise Refusal("; ".join(refused))
    return parts + refused, verdicts, margins


def _ending(analysis, lines, verdicts, margins, sides=2) -> list:
    """A side-by-side result's last lines: for trend, whether the series agree (when there are
    two) and that there are no margins of error; else that, when a result said it."""
    if analysis.__name__ == "trend":
        return [*lines, *(_agreement(verdicts) if sides > 1 else []), NO_MARGINS]
    return [*lines, NO_MARGINS] if margins else lines


def _series_of(release, name) -> list:
    t = release.tables[name]
    return [t, *t.other_years]


def _period_asked(where) -> tuple:
    """The one period a where names, and the where without it; (None, where) when it names none
    or several."""
    if not isinstance(where, dict):
        return None, where
    keys = [k for k in _PERIOD_KEYS if where.get(k) not in (None, "")]
    if len(keys) != 1 or isinstance(where[keys[0]], list):
        return None, where
    return str(where[keys[0]]).strip(), {k: v for k, v in where.items() if k != keys[0]}


def _one_moment(release, analysis, kwargs, allow) -> str | None:
    """Rule D: each where (relate's x and y apart) asking a year its figure doesn't publish as
    asked, answered from each series' year sharing the most months with it, every combination its
    own result, one after the other. None when the rule doesn't apply."""
    if analysis.__name__ not in ONE_MOMENT:
        return None
    takes = analysis.__code__.co_varnames[:analysis.__code__.co_argcount]
    options, notes, base = [], [], dict(kwargs)
    for where_key, table_key in WHERES:
        name = kwargs.get(table_key) or (kwargs.get("x_table") if table_key == "y_table" else None)
        period, rest = _period_asked(kwargs.get(where_key))
        if where_key not in takes or period is None or name not in release.tables or release.tables[name].freq.within_year:
            continue
        resolved = _resolve(_series_of(release, name), period)
        if resolved is None:
            continue
        picks, lines = resolved
        side = "" if table_key == "table" else f"{where_key[0]}: "
        notes += [f"note: {side}{line.removeprefix('note: ')}" for line in lines]
        if table_key == "x_table" and not kwargs.get("y_table"):
            base["y_table"] = name                      # y was x's table: it stays where it was
        options.append([(f"{u.name} {p}", {table_key: u.name, where_key: {**rest, "period": p}}) for u, p in picks])
    if not options:
        return None
    runs = [(", ".join(label for label, _ in combo), {**base, **{k: v for _, o in combo for k, v in o.items()}})
            for combo in itertools.product(*options)]
    lines, verdicts, margins = _side_by_side(release, analysis, runs, allow, _in_series)
    return _result(analysis.__name__, {**kwargs, "overlapping": [label for label, _ in runs]},
                   _ending(analysis, notes + lines, verdicts, margins))


def _stretches(release, analysis, kwargs, allow) -> str | None:
    """Rule E for trend and average: a stretch from one kind of year to the other, or in a kind
    the figure doesn't publish: each series over its own years wholly inside the stretch's months.
    None when the rule doesn't apply (one series publishes the kind asked: it answers, or refuses
    a year it lacks)."""
    name = kwargs.get("table")
    if analysis.__name__ not in ("trend", "average") or name not in release.tables or release.tables[name].freq.within_year:
        return None
    sides = _series_of(release, name)
    given = [(s, e) for s, e in STRETCHES if kwargs.get(s) or kwargs.get(e)]
    ends = {k: _kind_of(kwargs[k], sides) for pair in given for k in pair if kwargs.get(k)}
    if not ends or any(kind is None for kind, _ in ends.values()):
        return None
    kinds = {kind for kind, _ in ends.values()}
    if len(kinds) == 1 and next(iter(kinds)) in {u.freq for u in sides}:
        return None
    stretches = [((_span(*ends[s])[0] if s in ends else None), (_span(*ends[e])[1] if e in ends else None))
                 for s, e in given]
    runs, missing = [], []
    for u in sides:
        kw = {**kwargs, "table": u.name}
        for (s, e), (a, b) in zip(given, stretches):
            held = periods.inside((a if a is not None else -1, b if b is not None else 10 ** 6), u.freq, u.periods)
            if not held:
                missing.append(f"{u.name}: none of its years lies wholly inside {_months(a, b)}")
                break
            kw.update({s: held[0]} if s in ends else {}, **({e: held[-1]} if e in ends else {}))
        else:
            runs.append((u.name, kw))
    asked = " and ".join(_said_stretch(ends, s, e) for s, e in given)
    two = len(kinds) > 1
    notes = [f"note: {asked}: {'years of two kinds' if two else 'not a kind of year this figure is published in'}; "
             f"its years: {_runs(sides)}",
             f"note: below, {'each series' if len(sides) > 1 else name} over {'its own' if len(sides) > 1 else 'its'} "
             f"years wholly inside {' and '.join(_months(a, b) for a, b in stretches)}"
             + (", side by side, never one line across them" if len(sides) > 1 else "")]
    if not runs:
        raise Refusal("; ".join(notes + missing).replace("note: ", ""))
    lines, verdicts, margins = _side_by_side(release, analysis, runs, allow, nearest)
    return _result(analysis.__name__, {**kwargs, "series": [label for label, _ in runs]},
                   _ending(analysis, notes + lines + missing, verdicts, margins, len(sides)))


def _months(a, b) -> str:
    if a is None:
        return f"up to {periods.months_text(b, b)}"
    if b is None:
        return f"from {periods.months_text(a, a)}"
    return periods.months_text(a, b)


def _said_stretch(ends, s, e) -> str:
    if s in ends and e in ends:
        return f"{_said(*ends[s])} to {_said(*ends[e])}"
    return f"from {_said(*ends[s])}" if s in ends else f"up to {_said(*ends[e])}"


def _listed_years(release, analysis, kwargs, allow) -> str | None:
    """Rule E for value's list of years: each year from the series publishing it as asked, or by
    rule D from the years sharing the most months with it; each series' figures apart, side by
    side, no difference taken across them. None when one series answers the whole list."""
    name, where = kwargs.get("table"), kwargs.get("where")
    if analysis.__name__ != "value" or not isinstance(where, dict) or name not in release.tables \
            or release.tables[name].freq.within_year:
        return None
    keys = [k for k in _PERIOD_KEYS if isinstance(where.get(k), list)]
    if len(keys) != 1:
        return None
    sides, rest = _series_of(release, name), {k: v for k, v in where.items() if k != keys[0]}
    per_side, notes = {}, []
    for v in where[keys[0]]:
        kind, text = _kind_of(v, sides)
        if kind is None:
            return None
        u = _holder(sides, kind, text)
        if u:
            per_side.setdefault(u.name, []).append(text)
            continue
        resolved = _resolve(sides, v)
        if resolved is None:
            notes.append(f"note: {_said(kind, text)}: not published, nor any year sharing months with it")
            continue
        notes += resolved[1]
        for u, p in resolved[0]:
            per_side.setdefault(u.name, []).append(p)
    if len(per_side) <= 1 and not notes:
        return None
    if len(per_side) > 1:
        notes.append(f"note: the years asked are of {len(per_side)} kinds: each series' figures below, side by side; "
                     "no difference is taken across them")
    runs = [(u, {**kwargs, "table": u, "where": {**rest, "period": ps[0] if len(ps) == 1 else list(dict.fromkeys(ps))}})
            for u, ps in per_side.items()]
    if not runs:
        raise Refusal("; ".join(notes).replace("note: ", ""))
    lines, verdicts, margins = _side_by_side(release, analysis, runs, allow, nearest)
    return _result(analysis.__name__, {**kwargs, "series": list(per_side)}, _ending(analysis, notes + lines, verdicts, margins))


def in_series(release, analysis, kwargs: dict, allow=(*BAND_FIELDS, *MEASURE_FIELDS)) -> str:
    """Every analysis call, by the rules for a figure's kinds of year (above), and otherwise as
    `nearest` runs it."""
    return (_one_moment(release, analysis, kwargs, allow) or _stretches(release, analysis, kwargs, allow)
            or _listed_years(release, analysis, kwargs, allow) or _in_series(release, analysis, kwargs, allow))


def _in_series(release, analysis, kwargs: dict, allow=(*BAND_FIELDS, *MEASURE_FIELDS)) -> str:
    """Rules A to C, then `nearest`."""
    changed, notes = _to_series(release, kwargs)
    text = _each_series(release, analysis, changed, allow) or nearest(release, analysis, changed, allow=allow)
    if notes:
        head, _, rest = text.partition("\n")
        text = "\n".join([head, *notes, rest])
    return text


def recheck(release, analysis: str, args: dict) -> str:
    """The same analysis in the other period and on the other measure, to see whether a finding
    holds there. Run by code on every finding (agents/checks.py), not offered to the analysts."""
    if analysis not in RECHECKABLE:
        raise Refusal(f"can't recheck {analysis}; only {', '.join(RECHECKABLE)}")
    lines = []
    for label, changed in _variants(release, analysis, args):
        try:
            # the rerun on the other measure may not be moved back to the first one: that is its point
            allow = BAND_FIELDS if label.startswith("on ") else (*BAND_FIELDS, *MEASURE_FIELDS)
            lines.append(f"{label}:\n" + in_series(release, RECHECKABLE[analysis], changed, allow=allow).split("\n", 1)[1])
        except Refusal as e:
            lines.append(f"{label}: {e}")
    measures = release.table(args.get("table") or args["x_table"]).measures if lines == [] else []
    return _result("recheck", {"analysis": analysis, "args": args},
                   lines or [f"nothing to recheck: no other {' or '.join(['period', *measures])} is stored for this"])


RECHECKABLE = {f.__name__: f for f in (value, compare, gap, change, series, average, trend, relate, drill)}
ANALYSES = [tables, profile, value, compare, gap, change, series, average, trend, relate, join, drill, recheck]
