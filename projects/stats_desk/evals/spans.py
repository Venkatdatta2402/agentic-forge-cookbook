"""SPENDS TOKENS (a little). Each step of the desk tested on its own: a fixed input, only that
step run live, its output checked by code. A whole question costs 30-50k tokens and a failure
in it could be any step's; a step costs one to a few model calls, a failure points at the step,
and a step can be run several times to see whether it behaves the same way.

    pick       the lead's first call: which profiles it asks for, given the question and the
               list of profiles. Checked: the needed ones, not all six
    tasks      the lead's next call: its plan (agents/plan.py), given the profiles it needed.
               Checked: it hands out tasks, at most FIRST_ROUND now, none pointing the analyst at
               a profile; how many later tasks it planned; each listed for marking by hand as a
               hypothesis or a lookup; whether code's task check refuses them, and if so the
               lead's second plan
    retask     the lead's reply to code refusing a fixed plan (one a lead really wrote) for a
               measure or age group not published for its groups. Checked: it gives the tasks
               again, and code passes them
    analyst    one analyst on one task, in full. Checked: it handed in, used an analysis that
               fits the task, didn't chain single figures, how many analyses and refusals
    brief      the lead from the point its findings came back, given fixed findings with code's
               reruns and warnings (the traps among them), through its real hand-in loop
               (refusals handed back, up to 3 tries). Checked: a brief handed in, whether the
               first try passed the checks, and the eval's checks on it (golden.json: points, traps)
    rebrief    the brief step again, from where a saved run's planning ended: all its findings
               (cut-short ones too), their warnings, the plan, what the server refused, the tokens
               left. Checked: as `brief`, and each repair call: what it was asked, whether the
               brief then passes. `brief`'s cases are simpler than a run's end: the total code
               notes was given 9 of 9 times there, 0 of 2 in real runs (2026-12-12)

Fixed inputs: data/spans.json and the eval questions. Every step runs inside a trace (Langfuse,
environment "span"). Results go to runs/spans_<date>.jsonl and reports/spans_<date>.md.

    python -m evals.spans [pick tasks analyst brief rebrief] [--only Q2,Q5,A1] [--repeat N] [--free-keys]

`--free-keys`: on the desk's free keys, both at once, as collect_runs.py does.
"""

import asyncio
import json
import os
import re
import sys
import time
import uuid
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPANS = ("pick", "tasks", "retask", "analyst", "brief", "rebrief")


def cases():
    return json.loads((HERE / "data" / "spans.json").read_text(encoding="utf-8"))


def _decision_calls(decision):
    return [(c["name"], json.loads(c["arguments"] or "{}")) for c in decision.get("calls", [])] \
        if decision.get("type") == "tool_calls" else []


def _call(name, args, result, kind="ok"):
    """A call and its result, as they sit in an agent's conversation."""
    cid = f"span_{uuid.uuid4().hex[:8]}"
    return [{"role": "decision", "type": "tool_calls", "reasoning": "", "applied": True,
             "calls": [{"id": cid, "name": name, "arguments": json.dumps(args, ensure_ascii=False)}]},
            {"role": "tool", "tool_call_id": cid, "name": name, "kind": kind, "content": result}]


async def _current(analyses, names):
    """Profile names as the release now has them: a monthly profile is named for its latest month,
    so spans.json writes it without one ("UR_monthly")."""
    tables = await analyses.call("tables")
    have = next(line for line in tables.split("\n") if line.startswith("profiles: ")).removeprefix("profiles: ").split(", ")
    return [n if n in have else next((p for p in have if p.startswith("_".join(n.split("_")[:2]) + "_")), n)
            for n in names]


async def _profiles(analyses, names):
    """The lead's profile call and its reply."""
    return _call("profile", {"names": names}, await analyses.call("profile", names=names))


async def _lead_turn(analyses, question, history):
    """One call of the planning lead, as the investigation would make it at that point."""
    from stats_desk.agents.lead import Investigation
    from stats_desk.core import trace
    from stats_desk.core.runtime import Conversation, Think
    run = Investigation(analyses, question)
    run.tables = await analyses.call("tables")
    # as Investigation.run: the question's datasets and groups ticked first, the lead told of those
    # (without it, six datasets' list is cut to group names and the lead asks for those)
    await run.choose_datasets()
    await run.read_question()
    lead = run.lead()
    think = Think(lead.tools, lead.model, lead.max_tokens, lead.reasoning_effort,
                  shorten=lead.shorten, keep_recent=lead.keep_recent, require_tool=True, choose=lead.choose,
                  when_stuck=lead.when_stuck, more_tokens=lead.more_tokens)
    conversation = Conversation(system=lead.persona, messages=[
        {"role": "user", "content": run.context()}, {"role": "user", "content": question}, *history])
    with trace.span("lead"):
        decision = await think.run(conversation)
    return decision, None, run


async def pick(analyses, case, question):
    decision, _, _ = await _lead_turn(analyses, question, [])
    calls = _decision_calls(decision)
    names = [n for name, args in calls if name == "profile" for n in args.get("names", [])]
    # what the lead would be shown: the profile tool's reply, cut to the lead's room for it (no tokens)
    from stats_desk.agents.lead import PROFILE_READ
    from stats_desk.core.tools import ToolError, truncate
    try:
        reply, cut = truncate(await analyses.call("profile", names=names), 2 * PROFILE_READ) if names else ("", False)
    except ToolError as e:
        reply, cut = str(e), False
    kept = [n for n in names if f"{n} left out" not in reply]
    # in the order asked; when cut, the last one in the reply is partial
    whole = kept[:reply.count("PROFILE ") - (1 if cut else 0)]
    return {"decided": [name for name, _ in calls] or ["wrote text"], "said": decision.get("content"), "profiles": names,
            "shown": whole, "left out": [n for n in names if f"{n} left out" in reply],
            "checks": {"asked for profiles": bool(names),
                       "has the needed ones": set(case["needed"]) <= set(names),
                       # the needed ones in the reply, whole: not left out as older, not cut off
                       "shown the needed ones": set(case["needed"]) <= set(whole),
                       "not all six": len(set(names)) < 6,
                       # July-June years only where wanted: an eval run read only July-June 2023-24
                       # profiles for Q1, beside the annual 2025 ones (2026-12-07)
                       "no July-June unasked": any("julyjune" in n.lower() for n in case["needed"])
                                               or not any("julyjune" in n.lower() for n in names),
                       "extra": sorted(set(names) - set(case["needed"]))}}


def _no_julyjune(case, tasks) -> bool:
    return (any("julyjune" in n.lower() for n in case["needed"])
            or not any(re.search(r"july.?june|julyjune", t, re.I) for t in tasks))


async def tasks(analyses, case, question):
    """The lead's plan; and when code's task check refuses it (a measure or age group its groups
    aren't published on), the refusal handed back as ask_analysts would, and the lead's second
    plan. No analyst runs."""
    from stats_desk.agents.lead import FIRST_ROUND
    from stats_desk.core.tools import ToolError
    # the profiles as the lead asks for them (`asked`: e.g. a July-June twin beside the annual one,
    # left out by the profile tool), else the ones it needs
    history = await _profiles(analyses, await _current(analyses, case.get("asked") or case["needed"]))
    decision, _, run = await _lead_turn(analyses, question, history)
    calls = _decision_calls(decision)
    asked = [args for name, args in calls if name == "ask_analysts"]
    given = [str(t) for args in asked for t in args.get("tasks", [])]
    later = [str(t) for args in asked for t in args.get("later", [])]
    named = {"names groups as published": any(n in t for n in case["names"] for t in given)} if case.get("names") else {}
    refused, again, again_refused = None, [], None
    if given:
        try:
            await run.check_tasks(given)
        except ToolError as e:
            refused = str(e)
    if refused:
        decision2, _, _ = await _lead_turn(analyses, question, history + _call("ask_analysts", asked[0], refused, "refused"))
        asked2 = [args for name, args in _decision_calls(decision2) if name == "ask_analysts"]
        again = [str(t) for args in asked2 for t in args.get("tasks", [])]
        if again:
            try:
                await run.check_tasks(again)
            except ToolError as e:
                again_refused = str(e)
    return {"decided": [name for name, _ in calls] or ["wrote text"], "said": decision.get("content"), "tasks": given,
            "approach": [args.get("approach") for args in asked], "later": later,
            "refused by code": refused, "tasks again": again, "refused again": again_refused,
            "checks": {"handed out tasks": bool(given),
                       "within the first round": 0 < len(given) <= FIRST_ROUND, **named,
                       "planned later tasks": len(later),
                       "none points at a profile": not any("profile" in t.lower() for t in given),
                       # eval Q7 (2026-12-08): the twin left out, the lead asked an analyst for its figures
                       "no July-June task unasked": _no_julyjune(case, given + later),
                       # what analysts would get: the plan code let through, after a refusal its second
                       "none given out unasked": _no_julyjune(case, (again if refused else given) + later)
                                                 and not (refused and again_refused),
                       "no unpublished setting": not refused,
                       "rewrote after the refusal": (bool(again) and not again_refused) if refused else None}}


async def retask(analyses, case, question):
    """The lead's reply to code refusing its plan: the conversation as it stands after the lead
    sent a fixed plan (spans.json, a plan a lead really wrote) and code's task check refused it,
    the refusal written by that check now. Checked: it gives the tasks again, and code passes them."""
    from stats_desk.core.tools import ToolError
    history = await _profiles(analyses, case["needed"])
    from stats_desk.agents.lead import Investigation
    run = Investigation(analyses, question)
    run.tables = await analyses.call("tables")
    try:
        await run.check_tasks(case["plan"]["tasks"])
        raise RuntimeError(f"{case['id']}: code no longer refuses this plan; the case needs another")
    except ToolError as e:
        refused = str(e)
    decision, _, _ = await _lead_turn(analyses, question, history + _call("ask_analysts", case["plan"], refused, "refused"))
    calls = _decision_calls(decision)
    asked = [args for name, args in calls if name == "ask_analysts"]
    again = [str(t) for args in asked for t in args.get("tasks", [])]
    again_refused = None
    if again:
        try:
            await run.check_tasks(again)
        except ToolError as e:
            again_refused = str(e)
    return {"decided": [name for name, _ in calls] or ["wrote text"], "said": decision.get("content"),
            "refused by code": refused, "tasks": again, "approach": [args.get("approach") for args in asked],
            "refused again": again_refused,
            "checks": {"gave the tasks again": bool(again), "code passes them": bool(again) and not again_refused,
                       "same number of tasks": len(again) == len(case["plan"]["tasks"])}}


async def analyst(analyses, case, question=None):
    from evals import score as S
    from stats_desk.agents.analyst import Finding, run_analyst, tables_for
    from stats_desk.agents.lead import asked_of
    transcript = []
    tables = await analyses.call("tables")
    before = set(analyses.results)
    found = await run_analyst(analyses, "f1", case["task"], tables_for(tables, case["task"]), transcript=transcript,
                              asked=asked_of(case["task"], tables))
    used = [c["name"] for m in transcript if m.get("role") == "decision" and m.get("type") == "tool_calls"
            for c in m["calls"] if c["name"] != "json"]
    refused = sum(1 for m in transcript if m.get("role") == "tool" and m.get("kind") not in (None, "ok"))
    cited = found.results if isinstance(found, Finding) else []
    values = [analyses.calls[i][1].get("table") for i in cited if analyses.calls.get(i, ("",))[0] == "value"]
    # what it called and what came back, so a failed run can be read without its trace
    steps = [{"call": c["name"], "args": c["arguments"]} for m in transcript
             if m.get("role") == "decision" and m.get("type") == "tool_calls" for c in m["calls"]]
    replies = [{"kind": m.get("kind"), "content": (m.get("content") or "")[:600]} for m in transcript if m.get("role") == "tool"]
    # a cited result's total line ("total (All India): 40"): its figures, for the claim to give
    totals = [S.numbers(line.split(":", 1)[1]) for i in cited for line in analyses.results.get(i, "").splitlines()
              if line.strip().startswith("total (") and ":" in line]
    claimed = S.numbers(getattr(found, "claim", "") or "")
    return {"claim": getattr(found, "claim", None), "stopped": getattr(found, "reason", None), "used": used,
            "steps": steps, "replies": replies,
            "new results": len(set(analyses.results) - before),
            "checks": {"handed in": isinstance(found, Finding) and not found.claim.startswith("no claim:"),
                       "handed in by code": isinstance(found, Finding) and found.claim.startswith("no claim:"),
                       "used an analysis that fits": any(u in case["fits"] for u in used),
                       "no chained single figures": not any(values.count(t) >= 2 for t in set(values)),
                       # the age band the task asks, on every result cited (eval Q6: All ages read for 15+)
                       **({"on the age asked": bool(cited) and all(f"| age {case['age']} |" in analyses.results.get(i, "")
                                                                   for i in cited)} if case.get("age") else {}),
                       # eval Q3: every run's by-state result showed the all-India total, no claim gave it
                       **({"gives the total": any(t & claimed for t in totals)} if totals else {}),
                       "analyses": len(used), "refused": refused}}


async def brief(analyses, case, question):
    from stats_desk.agents.agent import answer
    from stats_desk.agents.analyst import Finding, compact, total_notes
    from stats_desk.agents.checks import check
    from stats_desk.agents.lead import BriefForm, Investigation
    findings = []
    for n, spec in enumerate(case["findings"], 1):
        ids = []
        for c in spec["calls"]:
            text = await analyses.call(c["tool"], **c["args"])
            ids.append(text.split("\n")[0].removeprefix("result "))
        # as an analyst's hand-in brings it: code's note on a total the claim leaves out
        finding = Finding(f"f{n}", spec["task"], spec["claim"], ids,
                          figures={i: compact(analyses.results[i]) for i in ids},
                          flags=total_notes(analyses, ids, spec["claim"]))
        findings.append(await check(analyses, finding))
    # the real brief step from here (Investigation.write_brief): the question, the plan and the
    # findings in full; refusals handed back, up to its budget's tries
    run = Investigation(analyses, question)
    run.tables = await analyses.call("tables")
    await run.choose_datasets()
    await run.read_question()
    run.findings = {f.id: f for f in findings}
    run.record.plan = [{"approach": "Test what the question asks.", "tasks": {f.id: f.task for f in findings}, "later": []}]
    transcript = []
    result = await answer(run.brief_writer(), question, BriefForm, context=run.brief_context(), transcript=transcript)
    return brief_row(analyses, findings, result, transcript, case)


def brief_row(analyses, findings, result, transcript, case):
    """What the brief step handed in (`result`: the form, or Stopped), checked."""
    from evals import score as S
    from stats_desk.agents.lead import BriefForm, figures_from, not_comparable, without_ids
    handed = result.model_dump() if isinstance(result, BriefForm) else None
    # each finding cited, or named in ruled_out, before code strips the ids (final eval: 3 of 8
    # briefs cited one finding and said nothing of another)
    used = (sum(f.id in handed["findings"] or f.id in handed.get("set_aside", [])
                or bool(re.search(rf"\b{f.id}\b", handed["ruled_out"] or "")) for f in findings) if handed else 0)
    if handed is not None:              # as Investigation.run writes it into the brief
        rests_on = [f for f in findings if f.id in handed["findings"]] or findings
        handed["figures_from"] = figures_from(analyses.results[i] for f in rests_on for i in f.results)
        for part in ("answer", "ruled_out", "cannot_tell"):
            handed[part] = without_ids(handed[part])
        note = not_comparable([f for f in findings if f.id in handed["findings"]], analyses.results)
        if note:
            handed["answer"] = f"{handed['answer'].rstrip()} {note}"
    refusals = [f"{m['kind']}: {m['content'][:300]}" for m in transcript
                if m.get("role") == "tool" and m.get("kind") not in (None, "ok")]
    _, golden = S.golden()
    record = {"brief": {**(handed or {}), "stopped": None if handed else result.reason}, "results": analyses.results}
    outcome = S.outcome(record, golden[case.get("question_of", case["id"])], S.golden()[0]["measures"])
    # each total code's note gave, found in the brief (final eval: 1 of 5 notes' totals reached it)
    noted = [m.group(1) for f in findings for w in f.flags if w.startswith("the claim doesn't give the total")
             if (m := S.TOTAL_FIGURES.search(w))]
    said = S.numbers(S.brief_text(handed or {}))
    # each finding's own figures (its claim's numbers no other claim has, years aside) in the brief
    def figures(text):           # its numbers, years and spans of years ("2022-23") aside
        return S.numbers(re.sub(r"\b(?:19|20)\d\d(?:\s*[-‐‑–/]\s*\d\d(?!\d))?", " ", text))
    claimed = [figures(f.claim) for f in findings]
    own = [c - set().union(*(o for j, o in enumerate(claimed) if j != i)) for i, c in enumerate(claimed)]
    gave_each = sum(bool(o & figures(S.brief_text(handed or {}))) for o in own if o)
    gave_totals ={"gives the noted totals": f"{sum(bool(S.numbers(t) & said) for t in noted)}/{len(noted)}"} if noted else {}
    called = [c["name"] for m in transcript[2:] if m.get("role") == "decision"
              for c in m.get("calls", [])]
    return {"brief": handed, "stopped": None if handed else result.reason, "refusals": refusals, "called": called,
            "warnings shown": [w for f in findings for w in f.flags],
            "checks": {"handed in a brief": handed is not None, "first try passed": not refusals,
                       "refused": len(refusals), "points": f"{len(outcome['points'])}/{outcome['of']}",
                       **outcome["checks"], **gave_totals,
                       **({"uses or rules out each finding": f"{used}/{len(findings)}",
                           "gives each finding's own figures": f"{gave_each}/{sum(bool(o) for o in own)}"}
                          if len(findings) > 1 else {}),
                       "measure named": outcome["measure named"],
                       "cause words": outcome["cause words"]}}


def saved_run(case):
    """The run a rebrief case starts from: {"run": a file of runs/, "n": its run number (1)}."""
    from evals import score as S
    qid = case.get("question_of", case["id"])
    return next(r for r in S.load(HERE / "runs" / case["run"]) if r["id"] == qid and r["run"] == case.get("n", 1))


async def rebuilt(analyses, saved):
    """The investigation as it stood when the saved run's planning ended. From the run: the
    analysts' claims and what they cite, the plan, every agent's messages, the datasets picked,
    the tokens spent. Written again by today's code, no tokens: each result (the run's own calls,
    sent again), its short figures, the reruns and the warnings, as the desk would give them now."""
    from types import SimpleNamespace

    from stats_desk.agents.agent import Stopped
    from stats_desk.agents.analyst import Finding, compact, total_notes
    from stats_desk.agents.checks import check
    from stats_desk.agents.lead import LEFT_OUT, Investigation
    from stats_desk.core.tools import ToolError
    from stats_desk.datasets import DATASETS, Words

    def unusable(why):
        return RuntimeError(f"{saved['id']} run {saved['run']}: {why}; the case needs another run")

    run = Investigation(analyses, saved["question"])
    run.tables = await analyses.call("tables")
    ids = {}                                     # a result's id then -> its id now
    for old, (name, args) in saved["calls"].items():
        if name != "recheck":                    # code's reruns: `check` makes them below
            try:
                ids[old] = (await analyses.call(name, **args)).split("\n")[0].removeprefix("result ").strip()
            except ToolError as e:
                raise unusable(f"{name} is refused now ({e})") from e
    for fid, f in saved["brief"]["all_findings"].items():
        if f is None:
            raise unusable(f"{fid} never came back")
        if "claim" not in f:
            run.findings[fid] = Stopped(**f)
            continue
        cited = [ids[i] for i in f["results"]]
        cut_short = f["claim"].startswith("no claim:")
        if not cut_short and (gone := analyses.unbacked(f["claim"], cited)):
            raise unusable(f"{fid}'s claim gives {', '.join(gone)}, which its results no longer show")
        # what an analyst's hand-in brings: code's notes on its total; a cut-short one's, as saved
        finding = Finding(fid, f["task"], f["claim"], cited, figures={i: compact(analyses.results[i]) for i in cited},
                          flags=[w for w in f["flags"] if w.startswith(("the analyst was cut short", "figures on another group"))]
                          if cut_short else total_notes(analyses, cited, f["claim"]))
        run.findings[fid] = await check(analyses, finding)
    # a stopped task's words too, from its analyst's messages: the brief's checks name them
    said = "Task from the lead: "
    run.record.tasks = {fid: f.task if isinstance(f, Finding) else
                        next(m["content"].removeprefix(said) for m in saved["transcripts"][f"analyst {fid}"]
                             if m.get("role") == "user" and m["content"].startswith(said))
                        for fid, f in run.findings.items()}
    run.transcripts.update({k: m for k, m in saved["transcripts"].items() if k != "lead: brief"})
    lead = saved["transcripts"]["lead"]
    # every plan but a refused one; the call that ended planning has no reply in the messages
    refused = {m["tool_call_id"] for m in lead if m.get("role") == "tool" and m.get("kind") not in (None, "ok")}
    asked = [json.loads(c["arguments"]) for m in lead if m.get("type") == "tool_calls" for c in m["calls"]
             if c["name"] == "ask_analysts" and c["id"] not in refused]
    run.record.plan = [a for a in asked if a.get("tasks")]
    # what code told the lead before its first call: the question's groups that aren't published
    told = lead[0]["content"]
    if LEFT_OUT in told:
        raise unusable("datasets were left out of its call, which isn't rebuilt")
    run.question_note = next((p for p in told.split("\n\n") if p.startswith("The question's groups, as code checked")), "")
    run.probed_unpublished = run.question_note
    picked = next((n["chosen"] for n in saved["trace"]["notes"]
                   if n["kind"].startswith("datasets for the question") and "chosen" in n), None)
    if not picked:
        raise unusable("it doesn't say which datasets were picked")
    run.words = Words([d for key, d in DATASETS.items() if key in picked])
    run.usage = SimpleNamespace(total=sum((c["in"] or 0) + (c["out"] or 0) for c in saved["trace"]["model calls"]
                                          if c["agent"] != "lead: brief"))
    return run


async def rebrief(analyses, case, question):
    from stats_desk.agents.agent import Stopped
    from stats_desk.core.tools import ToolError
    saved = saved_run(case)
    if saved["question"] != question:
        raise RuntimeError(f"{case['id']}: the run answered another question: {saved['question']}")
    run = await rebuilt(analyses, saved)
    repair, repairs = run._rewrite, []

    async def watched(form, problem):
        """The real repair call, kept: the brief before and after, and what the checks say then."""
        fixed, left = await repair(form, problem), None
        try:
            if fixed is not None:
                run._check_brief(fixed)
        except ToolError as e:
            left = str(e)
        repairs.append({"asked": str(problem), "before": form.model_dump(), "after": fixed and fixed.model_dump(),
                        "still wrong": left})
        return fixed

    run._rewrite = watched
    form, by_code = await run.write_brief()
    if form is None:
        raise RuntimeError(f"{case['id']}: the run has no findings to write a brief from")
    transcript = run.transcripts["lead: brief"]
    findings = [f for f in run.findings.values() if not isinstance(f, Stopped)]
    result = Stopped(agent="lead: brief", reason=f"code wrote it: {form.answer[:200]}") if by_code else form
    row = brief_row(analyses, findings, result, transcript, case)
    worked = sum(r["after"] is not None and r["still wrong"] is None for r in repairs)
    return {**row, "repairs": repairs,
            "checks": {**row["checks"], "repair calls": len(repairs),
                       **({"repairs that passed": f"{worked}/{len(repairs)}"} if repairs else {})}}


STEPS = {"pick": pick, "tasks": tasks, "retask": retask, "analyst": analyst, "brief": brief, "rebrief": rebrief}


async def run_case(span, case, question, free=None):
    from evals.collect_runs import on_keys
    from stats_desk.analysis.client import connect
    from stats_desk.core import meter, trace
    began = time.monotonic()
    async with on_keys(free), connect() as analyses:
        if case.get("needed"):
            case = {**case, "needed": await _current(analyses, case["needed"])}
        with meter.metered() as usage, trace.Trace(f"span {span}: {case['id']}", via="span",
                                                   tags=[span, case["id"]]) as recorded:
            out = await STEPS[span](analyses, case, question)
    calls = [{k: c.get(k) for k in ("agent", "in", "out", "decided", "finish")} for c in recorded.record["model calls"]]
    return {**out, "tokens": usage.total, "model calls": len(usage.calls), "calls": calls,
            "groq errors": [c.error for c in usage.rejected],
            "wrote instead of a tool": [n["text"] for n in recorded.record.get("notes", [])
                                        if n["kind"] == "wrote instead of a tool"],
            "seconds": round(time.monotonic() - began, 1)}


def markdown(rows):
    lines = [f"# Span tests, {date.today().isoformat()}", ""]
    for span in SPANS:
        mine = [r for r in rows if r["span"] == span]
        if not mine:
            continue
        lines += [f"## {span}", "", "| case | rep | checks | tokens | output |", "|---|---|---|---|---|"]
        for r in mine:
            checks = "; ".join(f"{k}: {'yes' if v is True else '**no**' if v is False else v}"
                               for k, v in r["checks"].items() if v not in (None, [], ""))
            output = (r.get("profiles") or r.get("tasks") or r.get("claim") or (r.get("brief") or {}).get("answer")
                      or r.get("stopped") or r.get("decided"))
            lines.append(f"| {r['id']} | {r['rep']} | {checks} | {r['tokens']:,} | {str(output)[:400]} |")
        lines.append("")
    return "\n".join(lines)


def main(argv):
    os.environ.setdefault("LANGFUSE_TRACING_ENVIRONMENT", "span")
    from evals import score as S
    from stats_desk.core import trace
    from stats_desk.core.governor import DailyLimitReached
    from evals.collect_runs import _daily_limit, free_keys
    free = free_keys(argv)
    wanted = [a for a in argv if a in SPANS] or list(SPANS)
    only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
    repeat = int(argv[argv.index("--repeat") + 1]) if "--repeat" in argv else 1
    data, (_, golden) = cases(), S.golden()
    out = HERE / "runs" / f"spans_{date.today().isoformat()}.jsonl"
    out.parent.mkdir(exist_ok=True)
    rows = []
    for span in wanted:
        for case in data["analyst" if span == "analyst" else span if span in data else "pick"]:
            if only and case["id"] not in only:
                continue
            for rep in range(1, repeat + 1):
                qid = case.get("question_of", case["id"])
                question = golden[qid]["question"] if qid in golden else case.get("question")
                try:
                    row = {"span": span, "id": case["id"], "rep": rep,
                           **asyncio.run(run_case(span, case, question, free))}
                except BaseException as error:
                    if _daily_limit(error, DailyLimitReached) is None:
                        raise
                    print(f"{span} {case['id']}: Groq's daily limit; stopping. Saved so far: {out}")
                    trace.flush()
                    return 1
                rows.append(row)
                with out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
                print(f"{span} {case['id']} #{rep}: {row['tokens']:,} tokens, "
                      + ", ".join(f"{k}={v}" for k, v in row["checks"].items() if isinstance(v, bool)), flush=True)
                trace.flush()
    report = HERE / "reports" / f"spans_{date.today().isoformat()}.md"
    report.write_text(markdown(rows), encoding="utf-8")
    print(f"report: {report}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
