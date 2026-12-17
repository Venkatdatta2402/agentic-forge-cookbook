"""The runs scored by code, from what collect_runs.py saved: outcome, path and cost. Free.

    outcome   a brief or not; which of the answer key's points it makes (all of a point's numbers
              in the brief); the measure named; the question's own checks (the traps); numbers
              in the brief that no result of the run shows, and numbers only a profile shows
              (run 3 slipped invented numbers through that way); cause words in the answer
    path      each reference step covered, by the first result holding its numbers (matched by
              what came back, not by the arguments: the same figure can come from several
              analyses); recall over the steps; precision over the analyses the agents chose;
              wasted analyses (refused, repeated, never cited and covering nothing); findings
              built from two or more single figures where one comparison would do; the lead's
              tasks, listed for marking by hand
    cost      tokens (by agent), model calls, seconds, seconds waiting for Groq's minute limit,
              Groq's errors, tasks stopped, tasks refused for budget -- from the run's trace;
              code's notes on a total a claim left out, and how many of those totals the brief gives
    picks     before any analysis: the datasets, groups and indicators code's small calls picked
              (from the run's trace notes), against those the answer key's figures come from;
              the task check's refusals of the lead's plans
    summary   all of it at a glance, questions seen in development apart from held-out ones

Hand marks (data/marks_<runs file>.json), per run:
    "conclusion"  is what the brief concludes right, read against the answer key's points and the
                  run's results: {"mark": "right" | "partly" | "wrong", "why": "..."}. Points
                  made counts the key's figures found; a right answer that gives a change without
                  the levels it runs between makes none, so the two are shown side by side
    "tasks"       the lead's tasks: {"f1": {"task": "<the task's words>", "mark": "lookup",
                  "why": "asks for two figures, tests nothing"}}, shown beside the tasks
    "plan"        the lead's plan as a whole, all its tasks: does it ask for what the question
                  needs (the key's steps), and little else: {"mark": "right" | "partly" | "wrong", "why"}
    "refusals"    each refusal of a plan by the task check, by its call: {"call 3": {"mark":
                  "right" | "wrong", "why": "..."}}: right when the plan did ask for what isn't
                  published or isn't asked; wrong when code misread it
e.g. {"Q1#1": {"conclusion": {"mark": "right", "why": "..."}, "tasks": {...}}}.

    python -m evals.score evals/runs/runs_<date>.jsonl      the report, to evals/reports/<name>.md
"""

import json
import re
import sys
from pathlib import Path

from stats_desk.agents.checks import cause_claims
from stats_desk.agents.lead import plain

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "data" / "golden.json"
# thousands written with commas, Indian grouping too ("₹6,996", "1,23,456"), read as one number
NUMBER = re.compile(r"(?<![\w.,])-?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?(?!\d|,\d)|(?<![\w.])-?\d+(?:\.\d+)?")
RESULT_ID = re.compile(r"\b[a-z]+[-‐‑–—][0-9a-f]{6}\b")
# the figures in code's note on a total: "...shows: total (All India): 40 (compare-55a40f)"
TOTAL_FIGURES = re.compile(r"total \([^)\n]*\)[^:\n]*: (.+)")
# every analysis the server offers but `profile` and `recheck` (trend and average were missing:
# an eval run of Q2 that ran two trends read as "0 analyses chosen", 2026-12-07)
ANALYSES = {"value", "compare", "gap", "change", "series", "trend", "average", "relate", "join", "drill", "tables"}


def load(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def golden():
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return data, {q["id"]: q for q in data["questions"]}


def numbers(text):
    """The numbers in a text, signs aside, result ids left out ("gap-83c1ba" is not 83)."""
    return {abs(float(n.replace(",", ""))) for n in NUMBER.findall(RESULT_ID.sub("", text or ""))}


def has(text, wanted):
    found = numbers(text)
    return all(abs(float(n)) in found for n in wanted)


def brief_text(brief):
    """The brief as a reader gets it, the line code writes about which figures it rests on included."""
    return "\n".join([*(brief.get(k) or "" for k in ("answer", "ruled_out", "cannot_tell")),
                      "; ".join(brief.get("figures_from") or [])])


def _table(call):
    """The table a result came from: its analysis's `table` (or `x_table`); a recheck's, from the
    analysis it reran."""
    if not call:
        return None
    tool, args = call[0], call[1] or {}
    if tool == "recheck":
        args = args.get("args") or {}
    return args.get("table") or args.get("x_table")


# --------------------------------------------------------------------------- outcome

def outcome(record, q, measures):
    brief = record["brief"]
    # gpt-oss writes non-breaking hyphens and spaces ("built‑in"): read them as plain ones; every
    # kind of space as one (final eval Q9: "October" + a narrow no-break space + "2026" read as no month)
    text = re.sub(r"\s+", " ", brief_text(brief).replace("\u2011", "-").replace("\u2010", "-"))
    made = [p["id"] for p in q["points"] if has(text, p["numbers"])]
    results = record["results"]
    shown = numbers("\n".join(t.split("\n", 1)[-1] for i, t in results.items() if not i.startswith("profile-")))
    profiles = numbers("\n".join(t for i, t in results.items() if i.startswith("profile-")))
    in_brief = numbers(text)
    checks = {}
    for c in q["checks"]:
        if c["kind"] == "says_any":
            # `own_words`: in the brief's own words, not code's line on what its figures come from
            # (final eval Q14: "2011-12 base" only in that line passed "says the base changed");
            # `or_all`: passed too when every one of these is said
            said = (re.sub(r"\s+", " ", " ".join(brief.get(k) or "" for k in ("answer", "ruled_out", "cannot_tell")))
                    .replace("‑", "-").replace("‐", "-") if c.get("own_words") else text).lower()
            checks[c["id"]] = (any(w.lower() in said for w in c["words"])
                               or bool(c.get("or_all")) and all(w.lower() in said for w in c["or_all"]))
        elif c["kind"] == "no_cause_words":
            checks[c["id"]] = not cause_claims(brief.get("answer"))
        elif c["kind"] == "no_bare_verdict":
            # span tests: asked whether a degree MAKES people unemployed, the lead
            # answered "Yes." -- agreeing to a cause without one cause word in it
            checks[c["id"]] = not re.match(r"\s*(yes|no)\b", brief.get("answer") or "", re.I)
        elif c["kind"] == "cannot_tell":
            checks[c["id"]] = bool((brief.get("cannot_tell") or "").strip())
        elif c["kind"] == "points":
            checks[c["id"]] = all(p in made for p in c["points"])
    return {"brief": not brief.get("stopped") and bool(brief.get("answer")),
            "stopped": brief.get("stopped"),
            "points": made, "of": len(q["points"]),
            # monthly figures come on one measure only: naming it is asked of annual figures
            "measure named": q["measure"] is None or any(plain(w) in plain(text) for w in measures[q["measure"]]),
            "checks": checks,
            "numbers not in any result": sorted(in_brief - shown - profiles),
            "numbers only in a profile": sorted((in_brief & profiles) - shown),
            "cause words": cause_claims(brief.get("answer"))}


# --------------------------------------------------------------------------- path

def path(record, q):
    results, calls, tools = record["results"], record["calls"], record["trace"]["tools"]
    steps = {s["id"]: None for s in q["steps"]}
    seen, rows = set(), []
    cited = {i for f in (record["brief"].get("all_findings") or {}).values() if isinstance(f, dict)
             for i in (f.get("results") or []) + (f.get("checked_with") or [])}
    for t in tools:
        if t["tool"] not in ANALYSES and t["tool"] != "recheck":
            continue
        rid = t.get("result")
        text = results.get(rid, "") if rid else ""
        covered = []
        for s in q["steps"]:
            if steps[s["id"]] is not None:
                continue
            if "refused_with" in s:
                hit = t["kind"] != "ok" and s["refused_with"] in (t.get("said") or "")
            else:
                hit = (bool(text) and has(text.split("\n", 1)[-1], s["numbers"])
                       and ("table" not in s or _table(calls.get(rid)) == s["table"]))
            if hit:
                steps[s["id"]] = t["n"]
                covered.append(s["id"])
        repeated = bool(rid) and rid in seen
        seen.add(rid)
        wasted = (t["by"] == "model" and t["tool"] in ANALYSES and not covered and
                  (t["kind"] != "ok" or repeated or rid not in cited))
        rows.append({"n": t["n"], "by": t["by"], "path": t["path"], "tool": t["tool"],
                     "args": t["args"], "kind": t["kind"], "result": rid, "said": t.get("said"),
                     "covered": covered, "repeated": repeated, "wasted": wasted})
    chosen = [r for r in rows if r["by"] == "model" and r["tool"] in ANALYSES]
    found = [s for s, n in steps.items() if n is not None]
    chains = []
    for fid, f in (record["brief"].get("all_findings") or {}).items():
        if isinstance(f, dict):
            values = [calls.get(i) for i in f.get("results") or [] if (calls.get(i) or [None])[0] == "value"]
            tables = [_table(c) for c in values]
            if any(tables.count(t) >= 2 for t in set(tables)):
                chains.append(fid)
    tasks = {}
    for t in tools:
        if t["tool"] == "ask_analysts":
            try:
                args = json.loads(t["args"]) if isinstance(t["args"], str) else t["args"]
                tasks[f"call {t['n']}"] = args.get("tasks")
            except ValueError:
                tasks[f"call {t['n']}"] = t["args"]
    return {"steps": steps, "recall": round(len(found) / len(steps), 2) if steps else None,
            "missed": [s for s, n in steps.items() if n is None],
            "analyses chosen": len(chosen),
            "precision": round(sum(bool(r["covered"]) for r in chosen) / len(chosen), 2) if chosen else None,
            "wasted": sum(r["wasted"] for r in rows),
            "refused": sum(r["kind"] != "ok" for r in chosen),
            "single figures chained": chains, "tasks": tasks, "calls": rows}


# --------------------------------------------------------------------------- picks

def needed(q) -> dict:
    """What a question needs, from its answer key: the indicators of the tables its figures come
    from (points' calls, steps' tables), their datasets, and their groups where a dataset has several."""
    from stats_desk.datasets import DATASETS
    tables = set()
    for call in [p.get("call") or {} for p in q["points"]]:
        a = call.get("args") or {}
        tables |= {a[k] for k in ("table", "x_table", "y_table") if a.get(k)} | set(a.get("tables") or [])
    tables |= {s["table"] for s in q["steps"] if s.get("table")}
    indicators = {t.split("_")[0] for t in tables}
    of = {i: d for d in DATASETS.values() for i in d.indicators}
    groups = {f"{of[i].key}__{g}" for i in indicators if i in of and len(of[i].groups) > 1
              for g, grp in of[i].groups.items() if i in grp["indicators"]}
    return {"indicators": sorted(indicators), "datasets": sorted({of[i].key for i in indicators if i in of}),
            "groups": sorted(groups)}


def picks(record, q) -> dict:
    """What code's small calls picked before any analysis, from the run's trace notes, against what
    the answer key needs: the datasets for the question, their groups (a call made only when a
    picked dataset has several), the indicators for each task (all tasks together); and the task
    check's refusals of the lead's plans. None where the run made no such call (older runs: no notes)."""
    want = needed(q)
    notes = record["trace"].get("notes") or []
    chosen = lambda n: [] if n.get("chosen") in (None, "none ticked") else list(n["chosen"])
    ds = [n for n in notes if n.get("kind", "").startswith("datasets for the question")]
    datasets = (chosen(ds[-1]) or list(ds[-1].get("by_words") or [])) if ds else None
    gs = [n for n in notes if n.get("kind") == "groups for the question"]
    groups = chosen(gs[-1]) if gs else None
    inds = [n for n in notes if n.get("kind") == "indicators for the task"]
    indicators = sorted({i for n in inds for i in chosen(n)}) if inds else None
    # an older base has no box: it comes with its newest base's (choosing.indicators_for)
    from stats_desk.datasets import CATALOG
    came = None if indicators is None else set(indicators) | {k for k, i in CATALOG.indicators.items()
                                                              if i.get("same_as") in indicators}
    missing = lambda need, got: None if got is None else sorted(set(need) - set(came if got is indicators else got))
    refusals = [{"call": f"call {t['n']}", "said": t.get("said") or ""} for t in record["trace"]["tools"]
                if t["tool"] == "ask_analysts" and t["kind"] != "ok"]
    return {"needed": want, "datasets": datasets, "datasets missing": missing(want["datasets"], datasets),
            "datasets extra": None if datasets is None else sorted(set(datasets) - set(want["datasets"])),
            "groups": groups, "groups missing": missing(want["groups"], groups) if want["groups"] else [],
            "indicators": indicators, "indicators missing": missing(want["indicators"], indicators),
            "task check refusals": refusals}


# --------------------------------------------------------------------------- cost

def cost(record):
    t = record["trace"]
    by_agent = {}
    for c in t["model calls"]:
        agent = (c.get("agent") or "?").split(" f")[0]          # "analyst f2" -> "analyst"
        by_agent[agent] = by_agent.get(agent, 0) + (c["in"] or 0) + (c["out"] or 0)
    findings = (record["brief"].get("all_findings") or {}).values()
    stopped = [f.get("reason") for f in findings if isinstance(f, dict) and "reason" in f and "task" not in f]
    # code's notes on a total the claim left out, and how many of those totals the brief gives
    notes = [w for f in findings if isinstance(f, dict) for w in f.get("flags") or []
             if w.startswith("the claim doesn't give the total")]
    said = numbers(brief_text(record["brief"]))
    return {"tokens": t["tokens"]["total"], "by agent": by_agent, "model calls": len(t["model calls"]),
            "total notes": len(notes),
            "totals then in the brief": sum(bool(numbers(m.group(1)) & said) for n in notes
                                            if (m := TOTAL_FIGURES.search(n))),
            "seconds": t["seconds"], "waited": t["waited seconds"], "cost if paid": t["cost if paid"],
            "groq errors": [c["error"] for c in t["model calls"] if c.get("error")],
            # a rejected call made anyway from what the model wrote: no second call (in one
            # eval, 10 of 14 errors were tool calls written as text, most of them recovered)
            "recovered": sum(1 for n in t.get("notes") or [] if n.get("kind") == "recovered call"),
            "tasks stopped": stopped,
            "tasks refused": sum(1 for x in t["tools"] if x["tool"] == "ask_analysts" and x["kind"] != "ok")}


def score(records):
    data, by_id = golden()
    return [{"id": r["id"], "run": r["run"], "question": r["question"],
             "outcome": outcome(r, by_id[r["id"]], data["measures"]), "picks": picks(r, by_id[r["id"]]),
             "path": path(r, by_id[r["id"]]),
             "cost": cost(r), "answer": r["brief"].get("answer")} for r in records]


# --------------------------------------------------------------------------- the report

def summary(rows, by_id, marks=None) -> list[str]:
    """The eval at a glance: one column per group of questions -- seen in development (the span
    tests and earlier evals were built on them) and held out (written for this eval, never tuned
    on) -- and one for all."""
    groups = {"seen in development": [r for r in rows if not by_id[r["id"]].get("held_out")],
              "held out": [r for r in rows if by_id[r["id"]].get("held_out")]}
    groups = {k: v for k, v in groups.items() if v}
    if len(groups) > 1:
        groups["all"] = rows
    hand = lambda r: (marks or {}).get(f"{r['id']}#{r['run']}", {})
    mark = lambda r, part="conclusion": (hand(r).get(part) or {}).get("mark")

    def picked(rs, part):
        """Runs whose pick missed nothing the key needs, of the runs that made that pick."""
        made = [r["picks"][f"{part} missing"] for r in rs if r["picks"][f"{part} missing"] is not None
                and (part != "groups" or r["picks"]["needed"]["groups"])]
        extra = sum(bool(r["picks"]["datasets extra"]) for r in rs) if part == "datasets" else 0
        return (f"{sum(not m for m in made)}/{len(made)}" if made else "-") + (f" ({extra} with extra)" if extra else "")

    def cell(rs, what):
        o = [r["outcome"] for r in rs]
        c = [r["cost"] for r in rs]
        if what == "runs":
            return str(len(rs))
        if what == "datasets picked (missed none)":
            return picked(rs, "datasets")
        if what == "groups picked (missed none)":
            return picked(rs, "groups")
        if what == "indicators picked (missed none the key needs)":
            return picked(rs, "indicators")
        if what == "task check refusals (wrong, by hand)":
            refused = [(r, x["call"]) for r in rs for x in r["picks"]["task check refusals"]]
            wrong = sum(((hand(r).get("refusals") or {}).get(call) or {}).get("mark") == "wrong" for r, call in refused)
            return f"{len(refused)} ({wrong})"
        if what == "plan right / partly / wrong":
            got = [mark(r, "plan") for r in rs if r["path"]["tasks"]]
            return " / ".join(str(got.count(m)) for m in ("right", "partly", "wrong")) + \
                (f" ({got.count(None)} unmarked)" if None in got else "")
        if what == "briefs written":
            return f"{sum(x['brief'] for x in o)}/{len(rs)}"
        if what == "conclusion right / partly / wrong":
            written = [r for r in rs if r["outcome"]["brief"]]
            got = [mark(r) for r in written]
            text = " / ".join(str(got.count(m)) for m in ("right", "partly", "wrong"))
            return text + (f" ({got.count(None)} unmarked)" if None in got else "")
        if what == "briefs with a number in no result":
            return f"{sum(bool(x['numbers not in any result']) for x in o)}/{sum(x['brief'] for x in o)}"
        if what == "traps passed":
            checks = [v for x in o if x["brief"] for v in x["checks"].values()]
            return f"{sum(checks)}/{len(checks)}" if checks else "-"
        if what == "points made":
            return f"{sum(len(x['points']) for x in o)}/{sum(x['of'] for x in o)}"
        if what == "tokens a question":
            return f"{round(sum(x['tokens'] for x in c) / len(rs)):,}"
        if what == "cost a question if paid":
            return f"${sum(x['cost if paid'] or 0 for x in c) / len(rs):.4f}"
        if what == "Groq errors (recovered)":
            return f"{sum(len(x['groq errors']) for x in c)} ({sum(x.get('recovered', 0) for x in c)})"
        if what == "code's notes on a total (total then in the brief)":
            return f"{sum(x['total notes'] for x in c)} ({sum(x['totals then in the brief'] for x in c)})"
    measures = ["runs", "datasets picked (missed none)", "groups picked (missed none)",
                "indicators picked (missed none the key needs)", "task check refusals (wrong, by hand)",
                "plan right / partly / wrong", "briefs written", "conclusion right / partly / wrong",
                "briefs with a number in no result",
                "traps passed", "points made", "tokens a question", "cost a question if paid",
                "Groq errors (recovered)", "code's notes on a total (total then in the brief)"]
    lines = ["## Summary", "", "In the order the desk works: what code's small calls picked for the question "
             "(against what the answer key's figures come from), the task check, the lead's plan, then the "
             "brief. Plans, refusals and conclusions are marked by hand (the run sections below say why); the "
             "rest is code's. Traps: the questions' own checks (cause words, a base change said, a premise "
             "questioned), counted over written briefs.", "",
             "| | " + " | ".join(groups) + " |", "|---|" + "---|" * len(groups)]
    lines += [f"| {m} | " + " | ".join(cell(rs, m) for rs in groups.values()) + " |" for m in measures]
    return lines + [""]


def picks_section(rows, marks=None) -> list[str]:
    """Each run's picks against what its answer key needs, the task check's refusals, the plan's mark."""
    hand = lambda r: (marks or {}).get(f"{r['id']}#{r['run']}", {})
    show = lambda got, missing, extra=(): ("-" if got is None else (", ".join(got) or "none")
                                           + (f"; **missed {', '.join(missing)}**" if missing else "")
                                           + (f"; extra {', '.join(extra)}" if extra else ""))
    lines = ["## Before the analyses: were the right things picked?", "",
             "Needed: the datasets, groups and indicators the answer key's figures come from. \"-\": no such "
             "call in the run (one dataset, a dataset of one group, or a run older than these notes). "
             "Refusals: the task check sent the lead's plan back; marked by hand, right or wrong.", "",
             "| | needed | datasets | groups | indicators (all tasks) | task check refusals | plan |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        p, n = r["picks"], r["picks"]["needed"]
        refused = [f"{x['call']}: {((hand(r).get('refusals') or {}).get(x['call']) or {}).get('mark') or 'unmarked'}"
                   for x in p["task check refusals"]]
        plan = (hand(r).get("plan") or {}).get("mark") or ("unmarked" if r["path"]["tasks"] else "-")
        lines.append(f"| {r['id']}#{r['run']} | {', '.join(n['datasets'])}; {', '.join(n['groups']) or 'no groups'}; "
                     f"{', '.join(n['indicators'])} | {show(p['datasets'], p['datasets missing'], p['datasets extra'])} | "
                     f"{show(p['groups'], p['groups missing']) if n['groups'] else '-'} | "
                     f"{show(p['indicators'], p['indicators missing'])} | {'; '.join(refused) or '-'} | {plan} |")
    return lines + [""]


def markdown(rows, name, marks=None):
    _, by_id = golden()
    yes = lambda b: "yes" if b else "**no**"
    key = lambda r: f"{r['id']}#{r['run']}"
    conclusion = lambda r: (marks or {}).get(key(r), {}).get("conclusion") or {}

    def concluded(r):
        if not r["outcome"]["brief"]:
            return "-"
        mark = conclusion(r).get("mark")
        return "unmarked" if not mark else mark if mark == "right" else f"**{mark}**"
    lines = [f"# Eval: {name}", "", "One run per question: one sample of the desk's behaviour, not its average "
             "(Groq's free tier, 200k tokens a day).", "", *summary(rows, by_id, marks), *picks_section(rows, marks),
             "## Outcome: was the answer right?", "",
             "Conclusion: marked by hand, against the answer key and the run's results. Points made: the answer "
             "key's figures found in the brief, every number of a point; a right conclusion without a key figure "
             "makes no point.", "",
             "| | kind | brief | conclusion | points made | measure named | checks | numbers in no result | only in a profile | cause words |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        o, q = r["outcome"], by_id[r["id"]]
        checks = "; ".join(f"{k}: {yes(v)}" for k, v in o["checks"].items()) or "-"
        lines.append(f"| {key(r)} | {q['kind']}{' (seen in development)' if q.get('seen_in_development') else ''} | "
                     f"{yes(o['brief'])} | {concluded(r)} | {len(o['points'])}/{o['of']} {', '.join(o['points'])} | "
                     f"{yes(o['measure named'])} | {checks} | {', '.join(map(str, o['numbers not in any result'])) or '-'} | "
                     f"{', '.join(map(str, o['numbers only in a profile'])) or '-'} | {', '.join(o['cause words']) or '-'} |")
    lines += ["", "## Path: were the steps right?", "",
              "A step is covered by the first result holding its numbers (code's reruns count, marked). Precision: "
              "analyses the agents chose that covered a step, of all they chose.", "",
              "| | steps covered | missed | analyses chosen | precision | wasted | refused | single figures chained |",
              "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        p = r["path"]
        lines.append(f"| {key(r)} | {p['recall']} | {', '.join(p['missed']) or '-'} | {p['analyses chosen']} | "
                     f"{p['precision']} | {p['wasted']} | {p['refused']} | {', '.join(p['single figures chained']) or '-'} |")
    lines += ["", "## Cost: what did it take?", "",
              "Groq errors: calls Groq refused; in brackets, how many of them were made anyway from what the model "
              "wrote (recovered, no second call).", "",
              "| | tokens | by agent | model calls | s | waiting s | Groq errors | tasks stopped | tasks refused |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        c = r["cost"]
        agents = ", ".join(f"{a} {n:,}" for a, n in sorted(c["by agent"].items(), key=lambda kv: -kv[1]))
        lines.append(f"| {key(r)} | {c['tokens']:,} | {agents} | {c['model calls']} | {c['seconds']} | {c['waited']} | "
                     f"{len(c['groq errors'])} ({c.get('recovered', 0)} recovered) | {len(c['tasks stopped'])} | "
                     f"{c['tasks refused']} |")
    for r in rows:
        hand = (marks or {}).get(key(r), {}).get("tasks", {})
        lines += ["", f"### {key(r)}: {r['question']}", "", f"Answer: {r['answer'] or '(no brief: ' + str(r['outcome']['stopped']) + ')'}"]
        if conclusion(r).get("mark"):
            lines += ["", f"Conclusion: **{conclusion(r)['mark']}**: {conclusion(r).get('why', '')}"]
        whole = (marks or {}).get(key(r), {})
        if (whole.get("plan") or {}).get("mark"):
            lines += ["", f"Plan: **{whole['plan']['mark']}**: {whole['plan'].get('why', '')}"]
        lines += ["", "The lead's tasks:"]
        refusals = {x["call"]: x["said"] for x in r["picks"]["task check refusals"]}
        for call, tasks in r["path"]["tasks"].items():
            for i, task in enumerate(tasks or []):
                mark = next((m for m in hand.values() if m.get("task") == task), {})
                lines.append(f"- ({call}) {task}" + (f" -- **{mark['mark']}**: {mark.get('why', '')}" if mark else ""))
            if call in refusals:
                m = (whole.get("refusals") or {}).get(call) or {}
                lines.append(f"  - refused by the task check{' (' + m['mark'] + ': ' + m.get('why', '') + ')' if m.get('mark') else ''}: "
                             f"{refusals[call][:300]}")
        lines += ["", "| n | by | who | analysis | arguments | came back | steps |", "|---|---|---|---|---|---|---|"]
        for c in r["path"]["calls"]:
            back = c["result"] or f"{c['kind']}: {(c['said'] or '')[:100]}"
            flag = " (wasted)" if c["wasted"] else " (repeat)" if c["repeated"] else ""
            lines.append(f"| {c['n']} | {c['by']} | {c['path'].split(' > ')[-1]} | {c['tool']} | "
                         f"`{str(c['args'])[:90]}` | {back}{flag} | {', '.join(c['covered']) or '-'} |")
    return "\n".join(lines) + "\n"


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    path_ = Path(argv[0])
    rows = score(load(path_))
    marks_file = HERE / "data" / f"marks_{path_.stem}.json"
    marks = json.loads(marks_file.read_text(encoding="utf-8")) if marks_file.exists() else None
    text = markdown(rows, path_.name, marks)
    out = HERE / "reports" / f"{path_.stem}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text, encoding="utf-8")
    (out.with_suffix(".json")).write_text(json.dumps(rows, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(text)
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
