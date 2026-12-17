"""Profiles: what code finds striking in one release. Fixed code, no model, run when MoSPI
publishes. Built from the stored tables with the analysis tools' own calculations
(analysis/compute.py), so a profile and an agent's drill-down can never disagree: the profile is
those analyses run at the default settings, with the most striking results kept.

One writer for every table of every dataset (`profile`), each section written when the table
has what it needs:

  every table    its title and latest period; each setting it offers a choice of, at its
                 default (a measure by name, a band "unless stated"); the headline, every field
                 at its total, in its unit; the same on each other value of a measure (never
                 mix them); what its source found that its figures need said (`notes`: PLFS's
                 band of the age-less rows, its monthly measure worked out from the numbers)
  a series       (several periods a year: monthly, quarterly) the series, periods not published,
                 a change of base inside it, its trend, latest streak and latest period against
                 its own history (the trend and series tools' rules, so the lead sees a steady
                 rise without being asked); groups with a clear trend or a streak of 3+; changes
                 vs each earlier period; every group now; the widest gaps across another field;
                 the widest ranges over the series
  one period     (annual) the previous year, then the 3 most striking of each kind: gaps from
  a year         the total; gaps (women-men, urban-rural, youth-all) that change across another
                 field; correlations across states, within the indicator and between indicators,
                 those true by definition listed as not findings (a table with states); changes
                 since the previous year. Ranked within the kind by its own measure: a 19-point
                 gap, r = 0.41 and a 6.5-point change share no scale, and the first version's
                 single ranking put a correlation true by definition (LFPR vs WPR, r = 0.99) first.
  a hierarchy    only its top and finest levels: the ones between repeat the same movers

What agents read is the text: a few hundred tokens per indicator.
"""

import itertools

from ..analysis.compute import (against_history, changes, earlier, gaps_across, missing, num, pts,
                                relate, spread, streak, trend_line, trend_verdict)
from ..analysis.data import DEFAULTS, MEASURES, TOTAL
from ..datasets import CATALOG

# a gap is a difference between two groups of one field
CONTRASTS = {f: c for ds in CATALOG.datasets for f, c in ds.contrasts}     # every dataset's, a field's the same in each
ACROSS, ACROSS_PLURAL = CATALOG.across, CATALOG.across_plural
GAPS, INTERACTIONS = "largest gaps from the total", "gaps that change most across another field"
CORRELATIONS, CHANGES = f"strongest correlations across {ACROSS_PLURAL}", "biggest changes since last release"
PER_KIND = 3


def interactions(t, s):
    """For each contrast, how its gap changes across each other field."""
    out = []
    for field, (a, b, label) in CONTRASTS.items():
        if field not in t.fields:
            continue
        ra, rb = t.rows(s.with_(**{field: a})), t.rows(s.with_(**{field: b}))
        if not ra or not rb:
            continue
        for other in t.fields:
            if other == field or other in t.measures or other in t.shares:
                continue
            gaps = {k: x - y for k, (x, y) in gaps_across(t, s, field, a, b, other).items()}
            sp = spread(other, gaps, t)
            if sp:
                out.append({"label": label, "field": field, "across": other, "overall": ra[0]["value"] - rb[0]["value"],
                            "spread": sp})
    return out


def _interaction_text(it, t):
    sp = it["spread"]
    text = (f"The gap {it['label']} ({t.diff(it['overall'])} overall) varies across {it['across']}: "
            f"from {t.diff(sp.core[sp.lo], False)} ({sp.lo}) to {t.diff(sp.core[sp.hi], False)} ({sp.hi})")
    if sp.outliers:
        text += "; set apart as outliers (possibly small, noisy samples): " + "; ".join(
            f"{k} {t.diff(sp.named[k], False)}" for k in sp.outliers)
    return text


def _top(kinds):
    out = {}
    for kind, items in kinds.items():
        top = []
        for _, text in sorted(items, key=lambda i: -i[0]):
            if text not in top:
                top.append(text)
            if len(top) == PER_KIND:
                break
        if top:
            out[kind] = top
    return out


def _pins(t, skip=None) -> list[dict]:
    """The values a table's figures across states are taken at: one of each field it needs named
    other than the states (HCES's sector: no rural + urban figure, so rural apart from urban);
    [{}] when it needs none. `skip`: a field set otherwise (a contrast's)."""
    pinned = [f for f in t.required if f != ACROSS and f != skip]
    return [dict(zip(pinned, combo)) for combo in itertools.product(*(t.values[f] for f in pinned))]


def _correlations(tables):
    """{table name: [(x label, y label, relate result)]}: within each indicator (women vs men,
    urban vs rural, youth vs 15+) and between indicators, each point a state. A table needing a
    field named (HCES's sector) is related at each of its values, with one needing the same."""
    out = {t.name: [] for t in tables}
    across = lambda t, pin, free=(): t.settings(pin, vary=[f for f in t.required if f == ACROSS or f in free])
    said = lambda pin: "".join(f" {v}" for v in pin.values())
    for t in tables:
        for field, (a, b, _) in CONTRASTS.items():
            if field in t.fields:
                for pin in _pins(t, skip=field):
                    s = across(t, pin, free=(field,))
                    out[t.name].append((f"{t.indicator.upper()} {a}{said(pin)}", f"{t.indicator.upper()} {b}{said(pin)}",
                                        relate(t, s.with_(**{field: a}), t, s.with_(**{field: b}))))
    for i, tx in enumerate(tables):
        for ty in tables[i + 1:]:
            pins = _pins(tx)
            if pins != _pins(ty):
                continue                                # needing different fields named: no common points
            for pin in pins:
                entry = (f"{tx.indicator.upper()}{said(pin)}", f"{ty.indicator.upper()}{said(pin)}",
                         relate(tx, across(tx, pin), ty, across(ty, pin)))
                out[tx.name].append(entry)
                out[ty.name].append(entry)
    return out


def _said(t, s) -> list:
    """The settings the table offers a choice of, at the value its figures are on: a measure by
    its name, a band "unless stated" (["usual status (PS+SS)", "ages 15+ unless stated"]). One
    value only (PLFS's monthly measure) is no choice: the source's note says what it is."""
    out = [MEASURES.get(s.values[m], s.values[m]) for m in t.measures if len(t.values[m]) > 1]
    return out + [f"{b}s {CATALOG.dimensions[b].get('short', DEFAULTS[b])} unless stated"
                  for b in t.bands if len(t.values[b]) > 1]


def _fields(t) -> list:
    """The fields a profile goes through: not the measures (never mixed), and of a hierarchy only
    its top and finest levels (CPI's first profile named jewellery at its group, class,
    sub_class and item, 1.7k tokens)."""
    middle = {f for f in t.within if f in t.within.values()}
    return [f for f in t.fields if f not in t.measures and f not in middle]


def profile(t, correlations=(), notes=()) -> str:
    """The profile of one table, of any dataset (the module's docstring lists its sections).
    `correlations`: its relate results across states (`_correlations`), for a table with states;
    `notes`: lines its source asks the profile to say (sources/<key>.py, `Built.notes`)."""
    if t.required:
        return _share_profile(t, notes, correlations)
    s = t.settings()
    headline = t.value(s)
    series = t.freq.within_year
    everyone = CATALOG.dataset_of(t.indicator).everyone
    lines = [", ".join([f"PROFILE {t.title}, {'latest ' if series else ''}{s.period}", *_said(t, s)]),
             f"headline ({TOTAL[ACROSS]}, {everyone}): {t.fmt(headline)}"]
    for m in t.measures:
        for other in t.values[m]:
            rows = t.rows(s.with_(**{m: other})) if other != s.values[m] else []
            if rows:
                lines.append(f"on the other measure, {MEASURES.get(other, other)}: {t.fmt(rows[0]['value'])} "
                             "-- never mix the two")
    lines += list(notes)
    lines += _series(t, s, headline) if series else _latest(t, s, headline, correlations)
    return "\n".join(lines)


def _share_profile(t, notes=(), correlations=()) -> str:
    """The profile of a table whose field must be named (`Table.required`): a share of workers
    (its groups add to 100), or national accounts by state (no All India figure). The whole split
    at the totals, on each measure, then the most striking of each kind across its groups, each
    said with the group it is about ("status = 5.casual labour: state = Bihar: ..."). Several fields
    to name (HCES's spending shares: the item, and rural or urban, with no rural + urban figure):
    split by a share, else the one with most groups, once at each value of the others."""
    share = next((f for f in t.required if f in t.shares), None) or max(t.required, key=lambda f: len(t.values[f]))
    parts = t.values[share]
    pinned = [f for f in t.required if f != share]
    pins = [dict(zip(pinned, combo)) for combo in itertools.product(*(t.values[f] for f in pinned))]
    at_pin = lambda pin: "".join(f", {f} = {v}" for f, v in pin.items())
    s = t.settings({share: parts[0], **pins[0]})
    everyone = CATALOG.dataset_of(t.indicator).everyone
    split = lambda at: _listed({p: x for p in parts for x in [_at(t, at.with_(**{share: p}))] if x is not None},
                               lambda k, x: f"{k} {t.fmt(x)}")
    # on a measure that has the split at the totals (PLFS's July-June status: usual status by
    # state only)
    for m in t.measures:
        if not split(s):
            s = next((s.with_(**{m: v}) for v in t.values[m] if split(s.with_(**{m: v}))), s)
    head = (f"headline ({TOTAL[ACROSS]}, {everyone}), {share} adding to 100" if share in t.shares
            else f"by {share} ({everyone})")
    lines = [", ".join([f"PROFILE {t.title}, {s.period}", *_said(t, s)])]
    lines += [f"{head}{at_pin(pin)}: {split(s.with_(**pin))}" for pin in pins]
    # split by a field with no total published but not the states (HCES's sector: rural and urban
    # only): the table's own breakdowns at each part, which the states' gaps would outrank
    if share not in t.shares and share != ACROSS:
        for f in (f for f in _fields(t) if f in TOTAL and f not in (share, *pinned, ACROSS)):
            for pin in pins:
                for p in parts:
                    groups = t.groups(s.with_(**pin, **{share: p}), f)
                    if groups:
                        lines.append(f"by {f} ({TOTAL[ACROSS]}){at_pin(pin)}, {share} = {p}: "
                                     + _listed(groups, lambda k, x: f"{k} {t.fmt(x)}"))
    refs = earlier(t, s.period)
    for pin in (pins if refs else []):
        at = s.with_(**pin)
        moved = {p: (n - b) for p in parts for b, n in [(_at(t, at.with_(**{share: p}, period=refs[0][1])),
                                                         _at(t, at.with_(**{share: p})))] if b is not None and n is not None}
        if moved:
            lines.append((f"since {refs[0][1]} ({TOTAL[ACROSS]}, {everyone}{at_pin(pin)}): " if share in t.shares else
                          f"since {refs[0][1]}, by {share}{at_pin(pin)}: ")
                         + _listed(moved, lambda k, d: f"{k} {t.diff(d, False)}", by=abs))
    for m in t.measures:
        for other in t.values[m]:
            for pin in pins:
                at = s.with_(**pin, **{m: other})
                if other != s.values[m] and t.rows(at, vary=[share]):
                    lines.append(f"on the other measure, {MEASURES.get(other, other)}{at_pin(pin)}: {split(at)} "
                                 "-- never mix the two")
    lines += list(notes)
    kinds = {GAPS: [], INTERACTIONS: [], CORRELATIONS: [], CHANGES: []}
    built = []
    for pin in pins:
        for n, p in enumerate(parts):
            at = s.with_(**pin, **{share: p})
            headline = _at(t, at)
            if headline is None:
                continue
            # the fields the profile is split and pinned by aren't gone through again; correlations
            # across states (a table by state) once, not for each group
            found, true, _ = _striking(t, at, headline, correlations if not built and n == 0 and pin == pins[0] else (),
                                       said={**pin, share: p}, skip=(share, *pin))
            built = built or true
            for kind, items in found.items():
                kinds[kind] += items
    return "\n".join(lines + _written(t, kinds, built))


def _at(t, s):
    rows = t.rows(s)
    return rows[0]["value"] if rows else None


def _latest(t, s, headline, correlations) -> list:
    """A table of one period a year: the previous year, and the most striking of each kind."""
    lines = []
    refs = earlier(t, s.period)
    if refs:
        label, before = refs[0]
        rows = t.rows(s.with_(period=before))
        if rows:
            lines.append(f"{label} ({before}): {t.fmt(rows[0]['value'])}")
    kinds, built, _ = _striking(t, s, headline, correlations)
    return lines + _written(t, kinds, built)


def _striking(t, s, headline, correlations, prefix="", skip=(), said=None):
    """(kinds, built, refs): the striking results of each kind at settings `s`, each text after
    `prefix` (or the groups `said` it is at: "status = 5.casual labour: "), and the correlations
    true by definition. A gap between two groups of a field `said` is said without that field's
    group: urban minus rural is the same at rural and at urban."""
    said = said or {}
    prefix = prefix or "".join(f"{f} = {v}: " for f, v in said.items())
    refs = earlier(t, s.period)
    fields = [f for f in _fields(t) if f not in skip]      # `skip`: the fields a profile is split and pinned by
    kinds = {GAPS: [], INTERACTIONS: [], CORRELATIONS: [], CHANGES: []}
    for f in fields:
        # an amount's parts add up to its total: each lies below it, a gap that says nothing
        sp = spread(f, t.groups(s, f), t) if f in TOTAL and not t.adds_up(f) else None
        for k, x in (sp.rankable.items() if sp else ()):
            flag = " (statistical outlier: possibly a small, noisy sample)" if k in sp.outliers else ""
            kinds[GAPS].append((abs(x - headline), f"{prefix}{f} = {k}: {t.fmt(x)} vs {t.fmt(headline)} overall "
                                                   f"({t.diff(x - headline)}){flag}"))
    for it in interactions(t, s):
        before = "".join(f"{f} = {v}: " for f, v in said.items() if f != it["field"]) if said else prefix
        kinds[INTERACTIONS].append((it["spread"].width, before + _interaction_text(it, t)))
    built = []
    for x, y, c in correlations:
        if c.get("too_few") or c.get("pearson") is None:
            continue
        if c["built_in"]:
            built.append(f"{x} vs {y} r = {c['pearson']:.2f}, because {c['built_in']}")
            continue
        if abs(c["pearson"]) < 2 / c["n"] ** 0.5:      # this small often appears by chance: not striking
            continue
        note = ("" if c["agree"] else f" -- rank correlation {c['spearman']:.2f} disagrees; driven by "
                + ", ".join(c.get("driven_by") or [f"a few {ACROSS_PLURAL}"]))
        kinds[CORRELATIONS].append((abs(c["pearson"]) * (1 if c["agree"] else 0.5),
                                    f"{x} and {y}: r = {c['pearson']:.2f} over {c['n']} {ACROSS_PLURAL}{note}"))
    if refs:
        for f in fields:
            if f in TOTAL:
                for k, (b, n) in changes(t, s, f, refs[0][1]).items():
                    kinds[CHANGES].append((abs(n - b), f"{prefix}{f} = {k}: {t.diff(n - b)} since {refs[0][1]}"))
    return kinds, built, refs


def _written(t, kinds, built) -> list:
    """The most striking of each kind, the correlations true by definition, and what a
    correlation across states describes."""
    lines = []
    for kind, items in _top(kinds).items():
        lines.append(f"{kind}:")
        lines += [f"  - {text}" for text in items]
    if built:
        lines.append("not findings (true by definition): " + "; ".join(built))
    # a share's profile has none; a table by state with no total says it with its correlations
    if ACROSS in t.fields and not t.shares and (not t.required or built or kinds.get(CORRELATIONS)):
        describes = CATALOG.dataset_of(t.indicator).describes
        lines.append(f"Across-{ACROSS} correlations describe {ACROSS_PLURAL} ({describes}), not causes.")
    return lines


def _over_time(series, unit, t) -> list:
    """The series over time, with the trend and series tools' own rules: is it rising or falling
    along a straight line (judged against the periods' scatter around it), the streak the latest
    period ends, and the latest period against the series' own history. `unit`: month, quarter;
    `t`: the table, whose figures say how a difference is written."""
    order = list(series)
    if len(order) < 4:
        return []
    line = trend_line(series, t.freq)
    scatter = t.val(line["scatter"]) if t.money else f"{line['scatter']:.{t.places or 1}f}"
    lines = [f"trend {order[0]} to {order[-1]}: {trend_verdict(line)} ({t.diff(line['over'])} along a "
             f"straight line; the {unit}s usually sit {scatter} from it)"]
    run = streak(series, t.freq)
    if run and run["moves"] >= 2:
        lines.append(f"latest streak: {run['direction']} {run['moves']} {unit}s in a row ({run['from']} to {order[-1]})")
    history = against_history(series, t.val)
    if history:
        lines.append(f"latest ({order[-1]}): {history}")
    return lines


def _groups_over_time(t, s, fields) -> list:
    """Groups (one field at a time) with a clear trend, and groups on a streak of 3+ months: the
    PER_KIND most striking of each (a trend by its change along the line against its scatter)."""
    trends, streaks = [], []
    for f in fields:
        for level in t.groups(s, f):
            values = {r["period"]: r["value"] for r in t.rows(s.with_(**{f: level}), all_periods=True)}
            if len(values) < 4:
                continue
            line = trend_line(values, t.freq)
            verdict = trend_verdict(line)
            if verdict != "no clear trend":
                trends.append((abs(line["over"]) / max(line["scatter"], 1e-9),
                               f"{f} = {level}: {verdict} ({t.diff(line['over'], False)} along the line)"))
            run = streak(values, t.freq)
            if run and run["moves"] >= 3:
                streaks.append((run["moves"], f"{f} = {level}: {run['direction']} {run['moves']} {t.freq.unit}s in a row"))
    return [f"groups with a clear trend: " + ("; ".join(text for _, text in sorted(trends, key=lambda p: -p[0])[:PER_KIND])
                                              or "none"),
            f"groups on a streak of 3+ {t.freq.unit}s: " + ("; ".join(text for _, text in sorted(streaks, key=lambda p: -p[0])[:PER_KIND])
                                                    or "none")]


SHOWN, SERIES_SHOWN = 12, 24      # a field with more groups is cut to its ends; a series to its last months


def _listed(named: dict, fmt, by=None) -> str:
    """Every group, or a long field's highest and lowest PER_KIND (CPI's 358 items): a profile is
    a few hundred tokens."""
    if len(named) <= SHOWN:
        return ", ".join(fmt(k, x) for k, x in named.items())
    order = sorted(named, key=lambda k: by(named[k]) if by else named[k])
    ends = [*reversed(order[-PER_KIND:]), f"... {len(named) - 2 * PER_KIND} more ...", *reversed(order[:PER_KIND])]
    return ", ".join(k if k.startswith("... ") else fmt(k, named[k]) for k in ends)


def _series(t, s, headline) -> list:
    """A table of several periods a year: how it moves, and how its groups do."""
    lines = []
    series = {r["period"]: r["value"] for r in t.rows(s, all_periods=True)}
    shown = list(series)[-SERIES_SHOWN:]
    lines.append(("series: " if len(shown) == len(series) else f"series (from {list(series)[0]}; the last {len(shown)}): ")
                 + ", ".join(f"{p} {t.val(series[p])}" for p in shown))
    if missing(list(series), t.freq):
        lines.append("not published: " + ", ".join(missing(list(series), t.freq)))
    join = CATALOG.indicators.get(t.indicator, {}).get("join")
    if join and list(series)[0] < join["at"] <= list(series)[-1]:
        lines.append(f"note: across {join['at'][:4]}, {join['note']}")
    lines += _over_time(series, t.freq.unit, t)
    fields = _fields(t)
    lines += _groups_over_time(t, s, fields) if fields else []         # a series with no groups: none
    for label, before in earlier(t, s.period):
        lines.append(f"vs {label} ({before}): {t.fmt(series[before])} -> {t.fmt(headline)}")
        for f in fields:
            moved = changes(t, s, f, before)
            if moved:
                lines.append(f"  {f}: " + _listed({k: n - b for k, (b, n) in moved.items()},
                                                   lambda k, d: f"{k} {t.diff(d, False)}", by=abs))
    if fields:
        lines.append("groups now: " + "; ".join(
            f"{f}: " + _listed(t.groups(s, f), lambda k, x: f"{k} {t.val(x)}") for f in fields if t.groups(s, f)))
    for it in sorted((i for i in interactions(t, s) if i["across"] in fields), key=lambda i: -i["spread"].width)[:PER_KIND]:
        sp = it["spread"]
        lines.append(f"gap {it['label']} ({t.diff(it['overall'], False)}) across {it['across']}: "
                     + _listed(sp.named, lambda k, g: f"{k} {t.diff(g, False)}"))
    ranges = {}
    for f in fields:
        for level in t.groups(s, f):
            values = [r["value"] for r in t.rows(s.with_(**{f: level}), all_periods=True)]
            if len(values) >= 3:
                ranges[f"{f}={level}"] = max(values) - min(values)
    widest = sorted(ranges.items(), key=lambda kv: -kv[1])[:4]
    if widest:
        lines.append("widest range over the series: " + ", ".join(f"{k} {t.val(v) if t.money else f'{v:.{t.places or 1}f}'}" for k, v in widest))
    return lines


def build_profiles(release, notes=None) -> dict:
    """{profile name: text} for every stored table: those of one period a year first, then the
    series. `notes`: {table: [line]}, what each table's source asks its profile to say."""
    tables = list(release.tables.values())
    # correlations across states: among the tables of one period a year that have states, each kind
    # of year apart (a July-June year is not a calendar year)
    kinds = {}
    for t in tables:
        # not a share's: at its parts, a figure across states is one part of a split, never set
        # against a rate
        if not t.freq.within_year and ACROSS in t.fields and not t.shares:
            kinds.setdefault(t.freq, []).append(t)
    correlations = {name: c for same in kinds.values() for name, c in _correlations(same).items()}
    out = {}
    for t in sorted(tables, key=lambda t: t.freq.within_year):
        out[f"{t.indicator.upper()}_{t.freq.name}_{t.periods[-1]}"] = profile(
            t, correlations.get(t.name, ()), (notes or {}).get(t.name, ()))
    return out
