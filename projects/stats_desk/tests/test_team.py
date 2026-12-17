"""The investigation, end to end, with scripted agents: the real lead and analyst code, code's
checks, the real analysis server (in-process) on the test release, the real governor, meter and
trace. No tokens.

Analysts run at the same time, so their model calls interleave in no fixed order. The scripted
model therefore answers each agent from its own script, picked by who is asking.
"""

import json
import re

import pytest
from stubs import call, calls, plan, say

from stats_desk.agents.agent import Stopped
from stats_desk.agents.lead import MAX_ANALYSTS, Investigation, investigate, profile_list
from stats_desk.analysis.client import connect
from stats_desk.analysis.server import create
from stats_desk.core import llm, meter
from stats_desk.core.governor import Governor
from stats_desk.core.tools import ToolError


class Routed:
    """Replies from one script per agent: 'lead', 'analyst <task>', 'task check' (the task
    check's grouping call; without a script it finds no groups, so every task goes through) and
    'task indicators' (a task's indicator boxes; without a script none is ticked, so the task's
    words choose its tables)."""

    def __init__(self, scripts):
        self.scripts = scripts
        self.asked = []

    async def create(self, **request):
        from stats_desk.agents.choosing import GROUP_INSTRUCTIONS, TASK_INSTRUCTIONS
        from stats_desk.agents.grouping import INSTRUCTIONS
        messages = request["messages"]
        system, users = messages[0]["content"], [m["content"] for m in messages if m["role"] == "user"]
        if system == GROUP_INSTRUCTIONS:                # a question's groups of indicators: every one
            self.asked.append(("question groups", request))
            return call("groups", ticked=request["tools"][0]["function"]["parameters"]["properties"]["ticked"]["items"]["enum"]), {}
        if system == INSTRUCTIONS:
            self.asked.append(("task check", request))
            script = self.scripts.get("task check")
            return (script.pop(0) if script else call("groups", groups=[])), {}
        if system == TASK_INSTRUCTIONS:
            self.asked.append(("task indicators", request))
            script = self.scripts.get("task indicators")
            return (script.pop(0) if script else call("indicators", ticked=[])), {}
        if system.startswith(("You are the lead", "You write the brief")):     # planning, then the brief step
            key = "lead"
        elif system.startswith("You correct a brief"):                        # the brief's repair call
            key = "rewrite"
        else:
            key = "analyst " + next(u for u in users if u.startswith("Task from the lead: "))[20:]
        self.asked.append((key, request))
        step = self.scripts[key].pop(0)
        return (step(request) if callable(step) else step), {}


def result_id(request, kind):
    """The id of the analysis result of this kind that the agent has seen."""
    tool = next(m["content"] for m in request["messages"]
                if m["role"] == "tool" and m["content"].startswith(f"result {kind}-"))
    return tool.split("\n")[0].removeprefix("result ")


def a_figure(analyses, rid) -> str:
    """A figure a result shows (no period), for a brief that must give one of each result it rests on."""
    from stats_desk.agents.lead import figures_in
    from stats_desk.analysis.client import NUMBER
    body = analyses.results[rid].partition("\n")[2]
    shown = figures_in(body)                    # its periods and age groups aside
    return [n for n in NUMBER.findall(body) if abs(float(n.replace(",", ""))) in shown][-1]


def findings_by_task(request):
    """{task: finding id} from the findings the lead has seen: ask_analysts' results while it
    plans, the brief step's context when it writes the brief."""
    return {m.group(2): m.group(1) for msg in request["messages"] if msg["role"] in ("tool", "user")
            for m in re.finditer(r"^(f\d+) -- task: (.*)$", msg["content"] or "", re.M)}


@pytest.fixture
def routed():
    holder = {}

    def install(scripts):
        holder["model"] = Routed(scripts)
        holder["previous"] = llm.set_backend(holder["model"])
        holder["governor"] = llm.set_governor(Governor(limits={}))
        return holder["model"]
    yield install
    if "model" in holder:
        llm.set_backend(holder["previous"])
        llm.set_governor(holder["governor"])


GAP = "compare urban young women's and men's unemployment"
CHANGE = "how did unemployment change since 2024"


async def test_an_investigation_runs_from_question_to_checked_brief(release_path, routed):
    def brief(request):
        ids = findings_by_task(request)
        return call("json", answer="Among urban 15-29 year olds, women's unemployment is 18.9% against "
                    "men's 11.8% in 2025 (usual status), a gap of 7.1 points; in villages it is 0.4.",
                    findings=[ids[GAP]], set_aside=[ids[CHANGE]], ruled_out="A fall since 2024: -0.1 points, within rounding.",
                    cannot_tell="Why the gap exists.")

    model = routed({
        "lead": [calls(("profile", {"names": ["UR_annual_2025"]})),
                 calls(("ask_analysts", plan(GAP, CHANGE))), calls(("ask_analysts", plan())), brief],
        f"analyst {GAP}": [
            call("gap", table="ur_annual", field="gender", a="female", b="male", across="sector",
                 where={"age": "15-29 years"}),
            lambda r: call("json", claim="Young urban women's unemployment is 7.1 points above young urban "
                           "men's; in villages the gap is 0.4.", results=[result_id(r, "gap")])],
        f"analyst {CHANGE}": [
            call("change", table="ur_annual"),
            lambda r: call("json", claim="Unemployment fell from 3.2 to 3.0.", results=[result_id(r, "change")]),
            lambda r: call("json", claim="Unemployment went from 3.2% in 2024 to 3.1% in 2025 (-0.1 points).",
                           results=[result_id(r, "change")])],
    })
    async with connect(server=create(release_path)) as analyses:
        brief_, run = await investigate(analyses, "Why do young women in cities struggle to find work?")

    assert brief_.stopped is None, brief_.stopped
    assert "18.9%" in brief_.answer and [f.task for f in brief_.findings] == [GAP]
    # every turn must be a tool call: a live run lost its brief to a lead writing it as text;
    # the lead's first two are fixed: read profiles, then hand out tasks (span tests); then its
    # own choice (done: no tasks); the brief step's one call must be the hand-in
    lead_asked = [r for key, r in model.asked if key == "lead"]
    lead_choices = [r.get("tool_choice") for r in lead_asked]
    assert [c if isinstance(c, str) else c["function"]["name"] for c in lead_choices] == \
        ["profile", "ask_analysts", "required", "json"]
    assert {r.get("tool_choice") for key, r in model.asked if key != "lead"} == {"required"}
    # planning calls carry no hand-in form; the brief step's carries nothing else
    assert all("json" not in [t["function"]["name"] for t in r["tools"]] for r in lead_asked[:3])
    assert [t["function"]["name"] for t in lead_asked[3]["tools"]] == ["json"]
    # the analyst's invented 3.0 was refused, with the number named, and fixed
    change_id = next(k for k, f in run.findings.items() if f.task == CHANGE)
    assert "These numbers are not in the results you cited: 3.0" in json.dumps(run.transcripts[f"analyst {change_id}"])
    # planning, the lead read each finding's claim and warnings, no figures; the profile cut to two lines
    planning = lead_asked[2]
    finding = next(m["content"] for m in planning["messages"] if m["role"] == "tool" and "-- task:" in m["content"])
    assert "claim: Young urban women's unemployment is 7.1 points" in finding and "18.9 vs 11.8" not in finding
    profile = next(m["content"] for m in planning["messages"] if m["role"] == "tool" and m["content"].startswith("result profile-"))
    assert profile.endswith("[earlier result, shortened]") and profile.count("\n") == 1
    # the brief step read each in full: the claim, the figures written by code, the reruns, warnings
    finding = next(m["content"] for m in lead_asked[3]["messages"] if m["role"] == "user" and "-- task:" in m["content"])
    assert "claim: Young urban women's unemployment is 7.1 points" in finding
    assert "urban 18.9 vs 11.8 = +7.1" in finding                     # the figures, from the result itself
    assert "rerun by code in the other period and on the other measure" in finding and "in 2024:" in finding
    assert "warnings from code: none" in finding
    assert not any(m.get("content", "").startswith("result profile-") for m in lead_asked[3]["messages"])
    # the trace: each agent's calls under it, code's reruns recorded as code's
    paths = {c["path"] for c in brief_.trace["model calls"]}
    assert {"lead", "lead > ask_analysts > analyst f1", "lead > ask_analysts > analyst f2"} <= paths
    assert any(t["tool"] == "recheck" and t["by"] == "code" for t in brief_.trace["tools"])
    assert brief_.trace["outcome"] == "brief"


async def test_the_lead_is_first_shown_the_profiles_by_name_and_table_only(release_path):
    async with connect(server=create(release_path)) as analyses:
        listed = profile_list(await analyses.call("tables"))
    # its table is its name's start, not said again
    assert "- UR_annual_2025: unemployment rate (UR), annual; periods 2024 to 2025" in listed
    assert "headline" not in listed                                  # names, not the profiles


async def test_the_lead_cannot_ask_for_more_tasks_than_the_limit_or_the_budget(release_path, monkeypatch):
    """More tasks than can be given out: the first given, the rest kept as later tasks (eval Q1
    and Q2, 2026-12-08: refused, each lead spent a call sending its plan again)."""
    given = []

    async def task(self, fid, task, ticked=None):
        given.append(task)
        return f"{fid} -- task: {task}"

    async def unchecked(self, tasks, ticked=()):
        return None
    monkeypatch.setattr(Investigation, "_task", task)
    monkeypatch.setattr(Investigation, "check_tasks", unchecked)
    from stats_desk.agents.lead import DONE
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        # all tasks used: planning is done, not refused (a refusal cost a lead call each time)
        run.findings = {f"f{i}": None for i in range(1, MAX_ANALYSTS + 1)}
        with meter.metered() as run.usage:
            assert await run.ask_analysts(**plan("one more")) == DONE and run.done and given == []
        run.findings, run.done = {}, False
        with meter.metered() as run.usage:
            # no findings yet: an empty plan can't be done, the brief is written from findings
            with pytest.raises(ToolError, match="There are no findings yet"):
                await run.ask_analysts(**plan())
            meter.record("m", 30_000, 0, 1.0)                        # 30k spent: 60k - 5k - 30k pays for 1
            out = await run.ask_analysts(**plan("a", "b", "c", later=["d"]))
        assert given == ["a"] and out.startswith("Given out: your first 1 task (the token budget left pays for 1)")
        assert run.record.plan[-1]["later"] == ["b", "c", "d"] and "- b\n- c\n- d" in out and not run.done
        # the first call keeps a task back, to follow up on what the first round finds
        run.findings, given[:] = {}, []
        with meter.metered() as run.usage:
            out = await run.ask_analysts(**plan("a", "b", "c", "d"))
        assert given == ["a", "b", "c"] and "(in your first call, keeping room" in out
        # a round after which no task can follow (here the last of 4): done there, no planning call
        # to find out
        run.findings, given[:] = {f"f{i}": None for i in range(1, MAX_ANALYSTS)}, []
        with meter.metered() as run.usage:
            out = await run.ask_analysts(**plan("a", "b"))
        assert given == ["a"] and out.endswith(DONE) and run.done and "later tasks" not in out
        assert out.startswith("Given out: your first 1 task (4 in all per question); the rest can't be given.")
        # with findings, an empty plan is done
        run.done = False
        with meter.metered() as run.usage:
            run.findings = {"f1": object()}
            monkeypatch.setattr(Investigation, "_citable", lambda self: {"f1": object()})
            assert await run.ask_analysts(**plan()) == DONE and run.done


async def test_the_plan_is_kept_and_its_later_tasks_come_back_with_the_findings(release_path, routed):
    """The lead plans like an analyst: what first, what next depending on it."""
    routed({"lead": [calls(("profile", {"names": ["UR_annual_2025"]})),
                     calls(("ask_analysts", plan(GAP, later=["Check the gap by state, if it is large (waits for: the gap)"]))),
                     calls(("ask_analysts", plan())),
                     call("json", answer="I could not establish it.", findings=[], set_aside=["f1"], cannot_tell="Why.")],
            f"analyst {GAP}": [call("gap", table="ur_annual", field="gender", a="female", b="male"),
                               lambda r: call("json", claim="Women's unemployment is above men's.",
                                              results=[result_id(r, "gap")])]})
    async with connect(server=create(release_path)) as analyses:
        _, run = await investigate(analyses, "Do women find work harder than men?")
    assert run.record.plan == [{"approach": "Test what the question asks, then follow up.", "tasks": {"f1": GAP},
                                "later": ["Check the gap by state, if it is large (waits for: the gap)"]}]
    came_back = next(m["content"] for m in run.transcripts["lead"] if m["role"] == "tool" and "-- task:" in m["content"])
    assert came_back.endswith("Or hand in the brief if the question is answered.") and "Your plan's later tasks:" in came_back


async def test_the_lead_plans_from_what_is_published_together(release_path):
    """The list of profiles says which fields MoSPI splits together (span tests: without it 2
    of 3 plans asked for young people by education, which isn't published; and the lead read
    every profile to find which table holds the question's groups), which measure a split is
    limited to (span test: a lead's task asked for education on CWS), and what the groups mean
    (live run: "cities" taken to be unpublished). Said once for tables split alike."""
    async with connect(server=create(release_path)) as analyses:
        listed = profile_list(await analyses.call("tables"))
    assert "sector urban = towns and cities" in listed
    together = next(line for line in listed.split("\n") if line.startswith("published together: "))
    assert together.startswith("published together: ur_annual, wpr_annual: age group")
    # the test release has CWS only in its totals: every split is on PS+SS only
    assert "education: only by gender, sector (ages 15 years and above, measure PS+SS only)" in together
    assert "age group 15-29 years: only by gender, sector, state (measure PS+SS only)" in together
    assert together.count("education: only by") == 1
    monthly = next(line for line in listed.split("\n") if line.startswith("- UR_monthly_"))
    assert "measure CWS;" in monthly


async def test_a_task_whose_group_isnt_published_together_is_refused_and_a_comparison_isnt(release_path, model):
    """The same names, put together two ways: one group (religion x state isn't published) or
    two groups set against each other (both are). The grouping call reads which; code asks the
    server. A reply that can't be read refuses nothing."""
    one = "Find the UR for Muslim women in Kerala for 2025."
    two = "Compare the UR of Muslim women with that of women in Kerala for 2025."
    model.steps += [call("groups", groups=[{"religion": "Islam", "gender": "female", "state": "Kerala"}]),
                    call("groups", groups=[{"religion": "Islam", "gender": "female"}, {"gender": "female", "state": "Kerala"}]),
                    say("no idea")]
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        run.tables = await analyses.call("tables")
        before = set(analyses.results)
        with pytest.raises(ToolError, match=r"task 1: Islam \(religion\), female \(gender\), Kerala \(state\) as one group: "
                                            r"ur_annual: gender x religion x state is not published together.*"
                                            "the nearest groups that are published, each on its own"):
            await run.check_tasks([one])
        await run.check_tasks([two])
        await run.check_tasks([one])                     # unreadable reply: let through
        assert set(analyses.results) == before           # the probes are not kept as results
    assert "Kerala" in model.requests[0]["messages"][1]["content"]
    # a task naming one field only needs no call
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        run.tables = await analyses.call("tables")
        await run.check_tasks(["Find the UR in Kerala and Tamil Nadu for 2025."])
    assert len(model.requests) == 3


async def test_the_lead_is_told_up_front_which_of_the_questions_groups_arent_published(release_path, model):
    """Before the lead's first call: the question's groups, read by the same small call, checked
    with the server, and the nearest published ones for any that aren't, in the lead's context.
    Nothing is said, and no call made, when the question names one field only."""
    model.steps += [call("groups", groups=[{"religion": "Islam", "gender": "female", "state": "Kerala"}])]
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "Is unemployment higher among Muslim women in Kerala?")
        run.tables = await analyses.call("tables")
        before = set(analyses.results)
        await run.read_question()
        assert set(analyses.results) == before              # the probes are not kept as results
        note = run.question_note
        assert note.startswith("The question's groups, as code checked them with the server:")
        assert ("- Islam (religion), female (gender), Kerala (state): not published together. The nearest that are, "
                "each on its own: female (gender), Kerala (state); Islam (religion), female (gender)") in note
        assert note in run.context() and run._refused_as_unpublished()      # its refusal is the brief's evidence
        # one field only: no call, no note
        other = Investigation(analyses, "Is unemployment higher among women than men?")
        other.tables = run.tables
        await other.read_question()
        assert other.question_note == "" and len(model.requests) == 1


async def test_a_task_naming_a_setting_its_groups_arent_published_on_is_caught(release_path):
    """Span test: told which measure each split is on, a lead still asked for graduates on CWS and
    all ages. Code asks the server, no tokens, and the probes are not kept as results."""
    from stats_desk.agents.lead import unpublished_settings
    async with connect(server=create(release_path)) as analyses:
        tables = await analyses.call("tables")
        found = await unpublished_settings(analyses, tables, "Find the UR for 7.graduate on CWS, all ages, for 2025")
        assert found.startswith("7.graduate (education) on measure CWS and age All ages isn't published together in ur_annual")
        assert "the nearest that is: measure PS+SS, age 15 years and above" in found
        assert await unpublished_settings(analyses, tables, "Find the UR for 7.graduate for 2025") is None
        assert await unpublished_settings(analyses, tables, "Find the UR for graduates on PS+SS, 2025") is None
        assert not [i for i in analyses.results if not i.startswith("tables")]


async def test_the_task_checks_refusal_names_the_settings_the_task_named(release_path):
    """Its wording comes from the task's own settings, not from a dataset's (it named "the
    measure or age group" whatever the task said)."""
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        run.tables = await analyses.call("tables")
        with pytest.raises(ToolError, match="without the age group the question doesn't ask about"):
            await run.check_tasks(["Find the UR for 7.graduate, age 15-29 years, for 2025"])
        with pytest.raises(ToolError, match="without the measure or age group the question"):
            await run.check_tasks(["Find the UR for 7.graduate on CWS, all ages, for 2025"])


async def test_the_eval_weak_spots_are_caught_by_code(release_path):
    """The eval's misses, each now a check: a link true by definition said even when
    the brief cites another finding (Q5); an outlier named with an odd space (Q7); a month MoSPI
    skipped (Q2); "fell" against a trend's "no clear trend" (Q2). (Q1's two lookups for one
    comparison are headed off in `value`'s description instead.)"""
    from stats_desk.agents.analyst import Finding
    from stats_desk.agents.checks import flags, outliers_in
    from stats_desk.agents.lead import BriefForm, Rewrite
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        rel = await analyses.call("relate", x_table="ur_annual", y_table="wpr_annual")
        cmp = await analyses.call("compare", table="ur_annual", by="state")
        ser = await analyses.call("series", table="ur_monthly")
        trd = await analyses.call("trend", table="ur_monthly")
        rid = lambda text: text.split("\n")[0].removeprefix("result ")
        linked = Finding("f1", "t", "They go together.", [rid(rel)])
        linked.flags = flags(analyses, linked)
        ranks = Finding("f2", "t", "Top and bottom states match.", [rid(cmp)])
        run.findings = {"f1": linked, "f2": ranks}
        with pytest.raises(Rewrite, match="true by definition: WPR is computed from LFPR and UR"):
            run._check_brief(BriefForm(answer="Yes: states rank the same on both.", findings=["f2"], cannot_tell="Why."))
        analyses.results["compare-0a0a0a"] = ("result compare-0a0a0a\n36 groups; statistical outliers (possibly "
                                              "small samples): Andaman & Nicobar Islands 16.4")
        assert outliers_in(analyses.results["compare-0a0a0a"]) == ["Andaman & Nicobar Islands"]
        odd = "Andaman & Nicobar Islands"                       # gpt-oss's narrow no-break space
        ranks = Finding("f2", "t", "Top and bottom states match.", [rid(cmp), "compare-0a0a0a"])
        run.findings = {"f2": ranks}
        with pytest.raises(Rewrite, match="statistical outlier"):
            run._check_brief(BriefForm(answer=f"It is highest in {odd}.", findings=["f2"], cannot_tell="Why."))
        monthly = Finding("f3", "t", "It fell over the months.", [rid(ser), rid(trd)])
        run.findings = {"f3": monthly}
        with pytest.raises(Rewrite, match="The monthly figures skip July 2025, August 2025"):
            run._check_brief(BriefForm(answer="It stayed about the same.", findings=["f3"], cannot_tell="Why."))
        assert any("no clear trend" in w and "'fell'" in w for w in flags(analyses, monthly)) == \
            ("no clear trend" in trd)
        run.findings = {"f1": Finding("f1", "Find GVA by sub-activity", "c", [rid(cmp)]), "f2": ranks}
        total = re.search(r"total \([^)\n]*\): ([\d.]+)", cmp).group(1)
        assert run._check_brief(BriefForm(answer=f"It is highest in Delhi (f2), {a_figure(analyses, rid(cmp))}, against "
                                                 f"{total} for all of India; {a_figure(analyses, 'compare-0a0a0a')}.",
                                          findings=["f2"],
                                          set_aside=["f1"], cannot_tell="Why.",
                                          ruled_out="The look at GVA by sub-activity gave no split."))


async def test_a_brief_saying_something_isnt_published_needs_a_refusal_behind_it(release_path):
    """Live run: "unemployment by gender for urban areas is not published" -- it is; nobody had
    asked. An unproven claim goes to the repair call (a refusal to the lead looped in the eval)."""
    from stats_desk.agents.analyst import Finding
    from stats_desk.agents.lead import BriefForm, Rewrite
    async with connect(server=create(release_path)) as analyses:
        text = await analyses.call("value", table="ur_annual")
        rid = text.split("\n")[0].removeprefix("result ")
        run = Investigation(analyses, "q")
        run.findings = {"f1": Finding("f1", "t", "c", [rid])}
        run.transcripts["analyst f1"] = [{"role": "tool", "kind": "ok", "content": text}]
        brief = BriefForm(answer=f"It is published overall, {a_figure(analyses, rid)}%; it isn’t published by gender for cities.",
                          findings=["f1"], cannot_tell="Why.")
        with pytest.raises(Rewrite, match="isn't published.*nothing in this question shows.*Take that claim out"):
            run._check_brief(brief)
        # an honest cannot_tell is not such a claim (eval: "the figures do not provide the reasons why")
        honest = BriefForm(answer=f"It is published overall, {a_figure(analyses, rid)}%.", findings=["f1"],
                           cannot_tell="The figures do not provide the reasons why.")
        assert run._check_brief(honest) is honest
        # "published only for <another age group>" says it IS published, there: no evidence (eval Q8)
        run.transcripts["analyst f1"].append({"role": "tool", "kind": "refused",
                                              "content": "ur_annual: this split is published only for age 15 years and above"})
        with pytest.raises(Rewrite):
            run._check_brief(brief)
        run.transcripts["analyst f1"].pop()
        # once a request was refused as not published, saying so is backed
        run.transcripts["analyst f1"].append({"role": "tool", "kind": "refused",
                                              "content": "ur_annual: gender x religion x state is not published together"})
        assert run._check_brief(brief) is brief
        # so is a result listing what wasn't published (the eval's Q2: "March 2026 is not published")
        run.transcripts["analyst f1"].pop()
        series = await analyses.call("series", table="ur_monthly")
        assert "not published: " in series and run._check_brief(brief) is brief


async def test_the_groups_a_question_asked_for_together_are_probed_as_one_combination(release_path, release):
    """The eval's Q4: Muslim women in all of India, and all women in one state, were asked for
    one by one because the combination isn't published; code asks the server about the
    combination itself, and its refusal backs the brief's "not published"."""
    async with connect(server=create(release_path)) as analyses:
        await analyses.call("value", table="ur_annual", where={"gender": "female", "religion": "Islam"})
        state = next(s for s in release.tables["ur_annual"].values["state"] if s != "All India")
        try:
            await analyses.call("value", table="ur_annual", where={"gender": "female", "state": state})
        except ToolError:
            pass
        run = Investigation(analyses, "q")
        await run._probe_combination()
    assert "not published together" in run.probed_unpublished and run._refused_as_unpublished()


async def test_a_task_that_came_back_empty_says_nothing_about_what_is_published(release_path):
    """Live run: three analysts stopped, and the lead wrote that unemployment by
    education isn't published -- its own profile showed 11.2% for graduates."""
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        run.transcripts["analyst f1"] = [
            {"role": "tool", "kind": "refused", "content": "ur_annual: this split is published only for age 15 years and above"},
            {"role": "tool", "kind": "ok", "content": "result value-123456\n..."}]
        said = run._unfinished("f1", Stopped(agent="analyst f1", reason="reached its token budget of 12,000"))
    assert "says nothing about whether the figures are published" in said
    assert "- ur_annual: this split is published only for age 15 years and above" in said and "value-123456" not in said
    assert "give the task again" in said


async def test_the_brief_step_is_told_to_use_or_rule_out_each_of_the_questions_findings(release_path):
    """Final eval (2026-12-10): 3 of 8 briefs cited one finding and said nothing of another."""
    from stats_desk.agents.analyst import Finding
    from stats_desk.agents.lead import each_finding_note
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        run.findings = {"f1": Finding("f1", "t", "c", []),
                        "f2": Stopped(agent="analyst f2", reason="reached its token budget"),
                        "f3": Finding("f3", "t", "c", [])}
        run.record.tasks = {"f2": "Find the rate for women in Kerala."}
        context = run.brief_context()
    assert "f2 (task: Find the rate for women in Kerala): the analyst could not finish" in context
    assert "f1 and f3 were each asked for to answer this question. Use each one" in context   # not the empty f2
    assert "goes in set_aside, with why in ruled_out" in context
    assert each_finding_note(["f1"]) == "" and each_finding_note(["f1", "f2", "f3"]).startswith("f1, f2 and f3 were")


async def test_every_finding_is_used_or_set_aside_and_a_used_one_gives_each_result_and_noted_total(release_path):
    """Final eval: 3 of 8 briefs said nothing of a finding (Q8's gap by state, Q12's and Q13's
    widening gaps), and code's noted totals reached the brief 1 of 5 times; asked by notes only."""
    from stats_desk.agents.analyst import Finding, total_notes
    from stats_desk.agents.lead import BriefForm, Rewrite
    async with connect(server=create(release_path)) as analyses:
        rid = lambda text: text.split("\n")[0].removeprefix("result ")
        cmp = rid(await analyses.call("compare", table="ur_annual", by="state", where={"gender": "female"}))
        val = rid(await analyses.call("value", table="ur_annual", where={"gender": "male"}))
        run = Investigation(analyses, "q")
        claim = "Delhi has the lowest participation of women."              # no total: code notes it
        states = Finding("f1", "women by state", claim, [cmp], flags=total_notes(analyses, [cmp], claim))
        men = Finding("f2", "men's figure", f"Men's unemployment is {a_figure(analyses, val)}%.", [val])
        run.findings = {"f1": states, "f2": men}
        total = re.search(r"total \([^)\n]*\): ([\d.]+)", analyses.results[cmp]).group(1)
        top = a_figure(analyses, cmp)
        brief = lambda answer, **kw: BriefForm(answer=answer, cannot_tell="Why.", **{"findings": ["f1"], **kw})
        # a finding neither used nor set aside: its task and figures go to the repair call
        with pytest.raises(Rewrite, match=r"f2 is in neither findings nor set_aside\. Its task: men's figure\. Its claim: Men's"):
            run._check_brief(brief(f"It is {top}, against {total} for all of India."))
        with pytest.raises(Rewrite, match="f2 is in both findings and set_aside"):
            run._check_brief(brief(f"It is {top}, against {total}.", findings=["f1", "f2"], set_aside=["f2"]))
        with pytest.raises(ToolError, match="There is no finding f9"):
            run._check_brief(brief(f"It is {top}, against {total}.", set_aside=["f9"]))
        # used, but one of its results gives the answer nothing (years aren't figures)
        with pytest.raises(Rewrite, match=rf"f2 is in findings, but the answer gives none of the figures of its result {val}"):
            run._check_brief(brief(f"It is {top} in 2025.", findings=["f1", "f2"]))
        # the total code noted, left out
        with pytest.raises(Rewrite, match=rf"gives groups from {cmp} but not the total beside them: total \(All India\): {re.escape(total)}\. Give"):
            run._check_brief(brief(f"It is {top}.", set_aside=["f2"]))
        # each used, or set aside: it passes
        ok = brief(f"It is {top}, against {total} for all of India.", set_aside=["f2"],
                   ruled_out="Men's figure doesn't bear on women's.")
        assert run._check_brief(ok) is ok
        # every problem in one repair call (saved briefs had up to 5 at once)
        with pytest.raises(Rewrite) as several:
            run._check_brief(brief(f"It is {top}."))
        assert "f2 is in neither" in str(several.value) and "not the total beside them" in str(several.value)
        # a list of tables cited as a result has no figure to give (saved run Q4)
        listed = rid(await analyses.call("tables"))
        run.findings = {"f1": Finding("f1", "what is published", "It is published.", [listed])}
        assert run._check_brief(brief("It is published."))
        # a cut-short analyst's finding has no note of a total: none asked for (final eval Q11)
        run.findings = {"f1": Finding("f1", "women by state", "no claim: the analyst was stopped", [cmp])}
        assert run._check_brief(brief(f"It is {top}."))
        # a total the claim gave is no noted total: not asked again
        run.findings = {"f1": Finding("f1", "women by state", f"Delhi is lowest; all of India {total}.", [cmp])}
        assert run._check_brief(brief(f"It is {top}."))


async def test_a_brief_leaving_a_finding_out_is_fixed_by_the_repair_call(release_path, routed):
    """Not sent back to the brief step: the small repair call gets the brief, the finding's task and
    figures, and hands back a brief that uses it or sets it aside."""
    def brief(request):
        ids = findings_by_task(request)
        return call("json", answer="Among urban 15-29 year olds, women's unemployment is 18.9% against "
                    "men's 11.8% in 2025 (usual status), a gap of 7.1 points; in villages it is 0.4.",
                    findings=[ids[GAP]], cannot_tell="Why the gap exists.")

    def repaired(request):
        asked = request["messages"][1]["content"]
        assert "is in neither findings nor set_aside" in asked and "Its task: " + CHANGE in asked
        fixed = json.loads(asked.split("The brief:\n", 1)[1].split("\n\nThe check said:", 1)[0])
        return call("json", **{**fixed, "set_aside": [re.search(r"(f\d) is in neither", asked).group(1)],
                               "ruled_out": "Unemployment overall barely moved since 2024."})

    model = routed({
        "lead": [calls(("profile", {"names": ["UR_annual_2025"]})),
                 calls(("ask_analysts", plan(GAP, CHANGE))), calls(("ask_analysts", plan())), brief],
        "rewrite": [repaired],
        f"analyst {GAP}": [
            call("gap", table="ur_annual", field="gender", a="female", b="male", across="sector",
                 where={"age": "15-29 years"}),
            lambda r: call("json", claim="Young urban women's unemployment is 7.1 points above young urban "
                           "men's; in villages the gap is 0.4.", results=[result_id(r, "gap")])],
        f"analyst {CHANGE}": [
            call("change", table="ur_annual"),
            lambda r: call("json", claim="Unemployment went from 3.2% in 2024 to 3.1% in 2025 (-0.1 points).",
                           results=[result_id(r, "change")])],
    })
    async with connect(server=create(release_path)) as analyses:
        brief_, run = await investigate(analyses, "Why do young women in cities struggle to find work?")
    assert brief_.stopped is None and not brief_.by_code
    assert [f.task for f in brief_.findings] == [GAP] and run.record.brief["set_aside"] == ["f2"]
    assert brief_.ruled_out == "Unemployment overall barely moved since 2024."
    assert [k for k, _ in model.asked].count("lead") == 4          # no second brief step: the repair call fixed it


async def test_a_brief_number_from_nowhere_and_an_empty_answer_are_refused(release_path, routed):
    task = "find the unemployment rate"
    routed({"lead": [calls(("ask_analysts", plan())),            # done before any finding: refused
                     calls(("ask_analysts", plan(task))), calls(("ask_analysts", plan())),
                     call("json", answer="Unemployment is 4.2%.", findings=[], cannot_tell="Why."),
                     call("json", answer="", findings=[], cannot_tell="Why."),
                     call("json", answer="I could not establish the rate.", findings=[]),
                     call("json", answer="I could not establish the rate.", findings=[], set_aside=["f1"],
                          cannot_tell="The rate.")],
            f"analyst {task}": [call("json", claim="The task can't be done from these tables.", results=[])]})
    async with connect(server=create(release_path)) as analyses:
        brief, run = await investigate(analyses, "What is unemployment?")
    assert "There are no findings yet" in json.dumps(run.transcripts["lead"])
    lead = json.dumps(run.transcripts["lead: brief"])
    assert "These numbers are not in the results you cited: 4.2" in lead     # a number from nowhere
    assert "The answer is empty" in lead
    assert "cannot_tell: Field required" in lead                    # it must be filled in
    assert brief.answer == "I could not establish the rate." and not brief.by_code


async def test_a_brief_the_brief_step_cant_hand_in_is_written_by_code(release_path, routed):
    """7 of 39 eval questions ended with no brief, 4 with every finding in hand (2026-12-08):
    a question with findings always ends with one."""
    routed({"lead": [calls(("ask_analysts", plan(GAP))), calls(("ask_analysts", plan())),
                     *[call("json", answer="Unemployment is 4.2%.", findings=["f1"], cannot_tell="Why.")] * 4],
            f"analyst {GAP}": [call("gap", table="ur_annual", field="gender", a="female", b="male", across="sector",
                                    where={"age": "15-29 years"}),
                               lambda r: call("json", claim="Young urban women's unemployment is 18.9% against 11.8% "
                                              "for young urban men.", results=[result_id(r, "gap")])]})
    async with connect(server=create(release_path)) as analyses:
        brief, run = await investigate(analyses, "Why do young women in cities struggle to find work?")
    assert brief.by_code and brief.stopped is None and brief.trace["outcome"] == "brief by code"
    assert brief.answer.startswith("The desk couldn't write a brief weighing these findings")
    assert "Young urban women's unemployment is 18.9% against 11.8% for young urban men." in brief.answer
    assert [f.id for f in brief.findings] == ["f1"] and run.record.brief["by_code"]


async def test_code_flags_what_it_can_see_before_the_lead_judges(release_path):
    from stats_desk.agents.analyst import Finding
    from stats_desk.agents.checks import flags
    async with connect(server=create(release_path)) as analyses:
        value = analyses.tool("value").function
        young_urban = (await value(table="ur_annual", where={"age": "15-29 years", "gender": "female",
                                                             "sector": "urban"})).split("\n")[0][7:]
        all_women = (await value(table="ur_annual", where={"gender": "female"})).split("\n")[0][7:]
        finding = Finding("f1", "t", "Young urban women: 18.9% against 3.1% for all women, because of jobs.",
                          [young_urban, all_women])
        found = flags(analyses, finding)
    assert any("differ in age, sector: not like with like" in f for f in found)
    assert any("'because'" in f for f in found)


def test_a_long_result_is_written_short_for_the_lead():
    from stats_desk.agents.analyst import compact
    states = ", ".join(f"S{i} {i}" for i in range(36))
    text = (f"result compare-aaaaaa\nUR, annual, 2025 | by state\ntotal (All India): 3.1\n"
            f"highest first: {states}\n36 groups; lowest S0 0, highest S35 35")
    short = compact(text)
    assert short.startswith("UR, annual, 2025") and "total (All India): 3.1" in short
    assert "highest first: S0 0, S1 1, S2 2, ... 30 more ..., S33 33, S34 34, S35 35" in short


async def test_an_analyst_gets_only_the_tables_of_the_indicator_its_task_names(release_path):
    from stats_desk.agents.analyst import tables_for
    from stats_desk.core.llm import count_tokens
    async with connect(server=create(release_path)) as analyses:
        tables = await analyses.call("tables")
    unemployment = tables_for(tables, "How did unemployment of young women change since 2024?")
    assert "ur_annual:" in unemployment and "wpr_annual:" not in unemployment and "profiles:" not in unemployment
    # a long list as a count (the analyses match the name); a short one spelled out
    assert "state values: 37, All India the total; name one as the task does" in unemployment
    assert "Kerala" not in unemployment and "education values: 1.not literate" in unemployment
    # "unemployed" is not "employed": only the unemployment tables
    assert "wpr_annual:" not in tables_for(tables, "Which groups are most often unemployed?")
    assert "wpr_annual:" in tables_for(tables, "How many women are employed in cities?")
    # a task naming no indicator gets every table
    anything = tables_for(tables, "Compare rural and urban women in 2025.")
    assert all(f"{t}_annual:" in anything for t in ("ur", "wpr"))     # the test release has no lfpr table
    assert count_tokens(unemployment) < count_tokens(anything)


def test_a_rerun_that_reverses_or_halves_is_said_outright_and_a_smaller_one_is_left_to_the_lead():
    from stats_desk.agents.checks import held as held_with_advice

    def held(*args):          # the facts; each warning ends with what to do, checked once below
        return [re.sub(r"; (the finding doesn't hold there, so say so|say it is weaker there)$", "", w)
                for w in held_with_advice(*args)]
    result = ("result gap-aaaaaa\nunemployment rate (UR), annual, 2025 | usual status (PS+SS) | by gender\n"
              "overall: female 8.4, male 5.3; female minus male = +3.1 points")

    def rerun(year_gap, measure_line):
        return (f"result recheck-bbbbbb\nin 2024:\nUR, 2024 | by gender\n"
                f"overall: female 1, male 1; female minus male = {year_gap} points\n"
                f"on current weekly status (CWS):\n{measure_line}")
    refused = "ur_annual: this split is published only for measure PS+SS"
    assert held("gap", result, rerun("-1.7", refused)) == [
        "reversed in 2024: female minus male was +3.1 points in the finding (2025, usual status (PS+SS)), -1.7 points in 2024"]
    assert held("gap", result, rerun("+1.2", refused)) == [
        "half as large or less in 2024: female minus male was +3.1 points in the finding (2025, usual status (PS+SS)), +1.2 points in 2024"]
    assert held("gap", result, rerun("+2.0", refused)) == []          # smaller, same way: the lead's call
    smaller_on_cws = "UR, CWS | by gender\noverall: female 1, male 1; female minus male = +0.5 points"
    assert held("gap", result, rerun("+2.9", smaller_on_cws)) == [
        "half as large or less on current weekly status (CWS): female minus male was +3.1 points in the finding "
        "(2025, usual status (PS+SS)), +0.5 points on current weekly status (CWS)"]
    assert held("value", "result value-cccccc\nvalue: 3.1%", rerun("-1.7", refused)) == []    # no direction
    assert held_with_advice("gap", result, rerun("-1.7", refused))[0].endswith("the finding doesn't hold there, so say so")


def _finding(analyses, fid, claim, result_ids, flags=()):
    from stats_desk.agents.analyst import Finding
    return Finding(fid, "t", claim, list(result_ids), flags=list(flags))


async def test_a_brief_cannot_rest_on_a_link_true_by_definition_or_name_an_outlier_silently(release_path):
    from stats_desk.agents.checks import check
    from stats_desk.agents.lead import BriefForm
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        rel = (await analyses.call("relate", x_table="ur_annual", y_table="wpr_annual")).split("\n")[0][7:]
        built = await check(analyses, _finding(analyses, "f1", "They go together.", [rel]))
        assert any("TRUE BY DEFINITION" in w for w in built.flags)
        run.findings = {"f1": built}
        with pytest.raises(ToolError, match="f1 is a correlation true by definition"):
            run._check_brief(BriefForm(answer="They go together.", findings=["f1"], cannot_tell="why"))
        # the same link reported as true by definition, not as a finding: fine
        run._check_brief(BriefForm(answer="The two move together by definition.", findings=[], set_aside=["f1"],
                                   cannot_tell="why"))

        cmp = (await analyses.call("compare", table="ur_annual", by="state", where={"gender": "female"})).split("\n")[0][7:]
        run.findings = {"f2": _finding(analyses, "f2", "Chandigarh is highest.", [cmp])}
        named = "Chandigarh has the highest unemployment among women."
        from stats_desk.agents.checks import outliers_in
        outlier = outliers_in(analyses.results[cmp])
        if outlier:                       # the trimmed test data may set a different state apart
            named = f"{outlier[0]} has the highest unemployment among women."
            with pytest.raises(ToolError, match="set apart as a statistical outlier"):
                run._check_brief(BriefForm(answer=named, findings=["f2"], cannot_tell="why"))
            total = re.search(r"total \([^)\n]*\): ([\d.]+)", analyses.results[cmp]).group(1)
            run._check_brief(BriefForm(answer=named + f" Its figure, {a_figure(analyses, cmp)}, may rest on a small "
                                       f"sample; for all of India, {total}.",
                                             findings=["f2"], cannot_tell="why"))


def test_a_correlation_says_how_strong_it_is_and_a_small_one_is_no_link():
    from stats_desk.analysis.compute import strength
    assert strength(-0.19, 36).startswith("no clear link")              # the span test's "associated"
    assert strength(0.51, 36) == "a moderate link: across states the two tend to go the same way"
    assert strength(-0.8, 36) == "a strong link: across states the two tend to go opposite ways"


def test_cause_words_that_deny_a_cause_or_give_a_statistical_reason_are_not_claims():
    from stats_desk.agents.checks import cause_claims
    # the four sentences of the span tests' briefs the word match flagged
    assert cause_claims("These figures show the gap, but the data cannot explain why this is the case.") == []
    assert cause_claims("They move together by definition, not because higher participation causes more work.") == []
    assert cause_claims("This state is flagged as a statistical outlier due to its small sample size;") == []
    assert cause_claims("A degree is associated with it, but the figures show a correlation, not a causal effect.") == []
    # and real claims still are
    assert cause_claims("Women are unemployed because of a lack of jobs.") == ["because"]
    assert cause_claims("A degree causes unemployment.") == ["causes"]


async def test_a_brief_before_any_task_is_sent_back_to_give_tasks(release_path):
    from stats_desk.agents.lead import BriefForm
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        with pytest.raises(ToolError, match="no findings yet.*Give the analysts their tasks first"):
            run._check_brief(BriefForm(answer="It was 5.0% in September.", findings=[], cannot_tell="why"))


async def test_the_brief_says_which_tables_periods_and_measures_its_figures_come_from(release_path):
    from stats_desk.agents.lead import figures_from
    async with connect(server=create(release_path)) as analyses:
        annual = await analyses.call("value", table="ur_annual")
        cws = await analyses.call("value", table="ur_annual", where={"measure": "CWS"})
        monthly = await analyses.call("series", table="ur_monthly")
        linked = await analyses.call("relate", x_table="ur_annual", y_table="wpr_annual")
    assert figures_from([annual, cws, monthly, linked]) == [
        "unemployment rate (UR), annual, 2025, usual status (PS+SS)",
        "unemployment rate (UR), annual, 2025, current weekly status (CWS)",
        "unemployment rate (UR), monthly, 2025-04 to 2026-04, current weekly status (CWS)",
        "worker population ratio (WPR), annual, 2025, usual status (PS+SS)"]

async def test_a_brief_its_own_words_can_fix_is_fixed_by_a_small_call_with_just_the_brief(release_path, model):
    from stats_desk.agents.analyst import Finding
    from stats_desk.agents.lead import BriefForm
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        annual = (await analyses.call("value", table="ur_annual")).split("\n")[0][7:]
        run.findings = {"f1": Finding("f1", "t", "c", [annual])}
        model.steps += [call("json", answer="Unemployment was 3.1% in 2025.", findings=["f1"],
                             cannot_tell="Why it is at that level.")]
        fixed = await run._build_brief(BriefForm(answer="Unemployment was 3.1% in 2025.", findings=["f1"],
                                                 cannot_tell=""))
    assert fixed.cannot_tell == "Why it is at that level."
    sent = model.requests[0]["messages"]
    assert len(sent) == 2 and sum(len(m["content"]) for m in sent) < 1500          # just the brief and the fix
    assert "cannot_tell is empty" in sent[1]["content"]                             # what to fix
    assert "Profiles you can read" not in sent[1]["content"] and "-- task:" not in sent[1]["content"]


async def test_a_repair_that_still_fails_goes_back_to_the_lead(release_path, model):
    from stats_desk.agents.analyst import Finding
    from stats_desk.agents.lead import BriefForm
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        annual = (await analyses.call("value", table="ur_annual")).split("\n")[0][7:]
        run.findings = {"f1": Finding("f1", "t", "c", [annual])}
        unfixed = dict(answer="Unemployment was 3.1% in 2025.", findings=["f1"], cannot_tell="")
        model.steps += [call("json", **unfixed), call("json", **unfixed)]
        with pytest.raises(ToolError, match="cannot_tell is empty"):
            await run._build_brief(BriefForm(**unfixed))


async def two_findings(analyses, total_noted=False):
    """An investigation with two findings and a third task that came back empty; the figures a brief gives."""
    from stats_desk.agents.analyst import Finding, total_notes
    rid = lambda text: text.split("\n")[0].removeprefix("result ")
    cmp = rid(await analyses.call("compare", table="ur_annual", by="state", where={"gender": "female"}))
    val = rid(await analyses.call("value", table="ur_annual", where={"gender": "male"}))
    run = Investigation(analyses, "q")
    claim = "Delhi has the lowest participation of women."
    run.findings = {"f1": Finding("f1", "women by state", claim, [cmp],
                                  flags=total_notes(analyses, [cmp], claim) if total_noted else []),
                    "f2": Finding("f2", "men's figure", "c", [val]),
                    "f3": Stopped(agent="analyst f3", reason="reached its token budget")}
    run.record.tasks = {"f1": "women by state", "f2": "men's figure", "f3": "Find the rate for women in Kerala."}
    total = re.search(r"total \([^)\n]*\): ([\d.]+)", analyses.results[cmp]).group(1)
    return run, a_figure(analyses, cmp), total, a_figure(analyses, val)


async def test_a_finding_id_the_repair_drops_is_put_back(release_path, model):
    """Live span run (2026-12-17, Q5): asked for two totals, the repair gave them and emptied set_aside."""
    from stats_desk.agents.lead import BriefForm
    async with connect(server=create(release_path)) as analyses:
        run, top, total, men = await two_findings(analyses, total_noted=True)
        whole = f"It is {top}, against {total} for all of India."
        model.steps += [call("json", answer=whole, findings=["f1"], set_aside=[], cannot_tell="Why.")]
        fixed = await run._build_brief(BriefForm(answer=f"It is {top}.", findings=["f1"], set_aside=["f2"], cannot_tell="Why."))
        assert fixed.answer == whole and (fixed.findings, fixed.set_aside) == (["f1"], ["f2"])
        # dropped from findings: back there, unless the check said it may move; then it is set aside
        model.steps += [call("json", answer=whole, findings=[], set_aside=["f2"], cannot_tell="Why.")]
        fixed = await run._build_brief(BriefForm(answer=f"It is {top}.", findings=["f1"], set_aside=["f2"], cannot_tell="Why."))
        assert (fixed.findings, fixed.set_aside) == (["f1"], ["f2"])
        run, top, _, _ = await two_findings(analyses)             # men's figure is the women's total: left out here
        model.steps += [call("json", answer=f"It is {top}.", findings=["f1"], cannot_tell="Why.")]
        fixed = await run._build_brief(BriefForm(answer=f"It is {top}.", findings=["f1", "f2"], cannot_tell="Why."))
        assert (fixed.findings, fixed.set_aside) == (["f1"], ["f2"])
    assert len(model.requests) == 3


async def test_code_puts_ids_in_words_and_leaves_out_empty_tasks_without_a_repair(release_path, model):
    """Live span run (2026-12-17): asked to take "Finding f1" out, the repair took out why f1 was
    ruled out; a brief listing an empty task was refused whole."""
    from stats_desk.agents.lead import BriefForm
    async with connect(server=create(release_path)) as analyses:
        run, top, total, men = await two_findings(analyses, total_noted=True)
        fixed = await run._build_brief(BriefForm(
            answer=f"It is {top}【f1】, against {total} for all of India (f1).", findings=["f1"], set_aside=["f2", "f3"],
            ruled_out="Finding f2 is on men, so it doesn't bear on women. f3 was excluded.", cannot_tell="Why."))
        assert fixed.answer == f"It is {top}, against {total} for all of India."
        assert fixed.ruled_out == ("One finding is on men, so it doesn't bear on women. "
                                   "A task that came back with no result was excluded.")
        assert (fixed.findings, fixed.set_aside) == (["f1"], ["f2"]) and not model.requests
        # an id that never was is still refused
        with pytest.raises(ToolError, match="There is no finding f9"):
            await run._build_brief(BriefForm(answer="It is.", findings=["f9"], cannot_tell="Why."))


def test_a_finding_id_in_a_sentence_is_put_in_words():
    from stats_desk.agents.lead import ids_in_words
    assert ids_in_words("No other findings were relevant; f1 was excluded.") == \
        "No other findings were relevant; one finding was excluded."
    assert ids_in_words("Finding f1, which covers a longer span, is set aside; f1 ends in 2024.") == \
        "One finding, which covers a longer span, is set aside; that finding ends in 2024."
    assert ids_in_words("f1 and f2 differ. The finding f2 is newer.") == \
        "One finding and another finding differ. The second finding is newer."
    assert ids_in_words("It rose 0.4 points (finding f1).") == "It rose 0.4 points."
    assert ids_in_words("Every finding holds; the task is done.") == "Every finding holds; the task is done."
    assert ids_in_words("") == ""


async def test_a_brief_with_only_something_left_out_is_kept_when_its_repairs_fail(release_path, model):
    from stats_desk.agents.lead import BriefForm
    async with connect(server=create(release_path)) as analyses:
        run, top, total, men = await two_findings(analyses)
        partial = dict(answer=f"It is {top}.", findings=["f1"], cannot_tell="Why.")
        # two repairs that change nothing
        model.steps += [call("json", **partial), call("json", **partial)]
        assert (await run._build_brief(BriefForm(**partial))).model_dump() == BriefForm(**partial).model_dump()
        # a repair that brings in a number from nowhere: the brief before it
        model.steps += [call("json", **{**partial, "answer": f"It is {top}; men's is 77.7."})]
        assert (await run._build_brief(BriefForm(**partial))).answer == partial["answer"]
        # any other fault still goes back to the brief writer
        bad = {**partial, "cannot_tell": ""}
        model.steps += [call("json", **bad), call("json", **bad)]
        with pytest.raises(ToolError, match="cannot_tell is empty"):
            await run._build_brief(BriefForm(**bad))
        with pytest.raises(ToolError, match="not in the results you cited: 77.7"):
            await run._build_brief(BriefForm(**{**partial, "answer": "It is 77.7."}))
    assert len(model.requests) == 5


async def test_a_brief_mixing_measures_or_annual_with_monthly_says_so_in_its_answer(release_path):
    """The first live question: "fell 0.4 (annual, usual status)... However, the
    monthly series shows a rising trend (weekly status)", as if they disagreed. Code adds the
    note; same-measure annual findings get none."""
    from stats_desk.agents.analyst import Finding
    from stats_desk.agents.lead import not_comparable
    async with connect(server=create(release_path)) as analyses:
        change = (await analyses.call("change", table="ur_annual")).split("\n")[0].removeprefix("result ")
        monthly = (await analyses.call("series", table="ur_monthly")).split("\n")[0].removeprefix("result ")
        compare = (await analyses.call("compare", table="ur_annual", by="gender")).split("\n")[0].removeprefix("result ")
        results = analyses.results
    f1, f2, f3 = Finding("f1", "t", "c", [change]), Finding("f2", "t", "c", [monthly]), Finding("f3", "t", "c", [compare])
    note = not_comparable([f1, f2], results)
    assert note.startswith("Note: the annual figures (") and "usual status (PS+SS)" in note
    assert "and the monthly figures (" in note and "current weekly status (CWS)" in note
    assert note.endswith("are not directly comparable: different measures and periods.")
    assert "f1" not in note and "f2" not in note            # figures named by what they are, not by id
    assert not_comparable([f1, f3], results) == ""          # both annual, both usual status
    assert not_comparable([f2], results) == ""              # one finding: nothing to compare


def test_finding_ids_are_left_out_of_what_the_reader_sees():
    from stats_desk.agents.lead import without_ids
    assert without_ids("It fell 0.4 points (f1). However, it rose (f2), and (f1, e2) agree [f3].") == \
        "It fell 0.4 points. However, it rose, and agree."
    assert without_ids("Rates differ (see f1 and f2); fifteen (15) states.") == "Rates differ; fifteen (15) states."


def test_result_ids_are_left_out_of_what_the_reader_sees_and_words_like_them_kept():
    from stats_desk.agents.lead import without_ids
    # final eval Q10, as written: a non-breaking hyphen in the id
    assert without_ids("The 2025‑10 figures (recheck‑67d24a) show a different pattern.") == \
        "The 2025‑10 figures show a different pattern."
    assert without_ids("Food rose most (f1, compare-01996a); as value-5833b8 shows, 11.2%.") == \
        "Food rose most; as shows, 11.2%."
    assert without_ids("a two-decade high, a cafe-facade") == "a two-decade high, a cafe-facade"


async def test_the_leads_profile_reply_has_the_room_its_call_keeps_for_two_profiles(release_path):
    """Cut at the 1,500 tokens every result had, no profile over it came back whole, and Q1's eval run
    got 3 of the 5 profiles it asked for; the lead call's budget keeps 2 x PROFILE_READ for them."""
    from stats_desk.agents.lead import PROFILE_READ
    from stats_desk.core.runtime import Act
    async with connect(server=create(release_path)) as analyses:
        run = Investigation(analyses, "q")
        act = next(c for c in run.lead().runtime().loop if isinstance(c, Act))
    assert act.result_tokens == {"profile": 2 * PROFILE_READ} and act.max_result_tokens == 1500
