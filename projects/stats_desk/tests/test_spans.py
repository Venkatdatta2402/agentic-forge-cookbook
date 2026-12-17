"""The span tests' own code, on a scripted model and the test release: each step is run as the
investigation would run it, and checked. No tokens."""

import json

import pytest
from stubs import call, calls, plan
from test_team import CHANGE, GAP, findings_by_task, result_id, routed  # noqa: F401 -- routed: a fixture

from evals import spans as SP
from stats_desk.analysis.client import connect
from stats_desk.analysis.server import create

Q8 = "Are graduates more likely to be unemployed than others?"


def no_groups():
    """The question's names sorted into groups (agents/grouping.py), before the lead's first call:
    Q8 names "graduates" and "others", a category in four fields; they are no group."""
    return call("groups", groups=[])


def lead(model):
    """The lead's first request: before it, as in a real run, the question's groups are ticked
    (the scripted model ticks every one) and its names sorted into groups."""
    from stats_desk.agents import grouping
    from stats_desk.agents.choosing import GROUP_INSTRUCTIONS
    return next(r for r in model.requests if r["messages"][0]["content"] not in (GROUP_INSTRUCTIONS, grouping.INSTRUCTIONS))


async def test_the_pick_step_is_the_leads_first_call_and_is_checked(release_path, model):
    model.steps += [no_groups(), calls(("profile", {"names": ["UR_annual_2025"]}))]
    async with connect(server=create(release_path)) as analyses:
        out = await SP.pick(analyses, {"id": "Q8", "needed": ["UR_annual_2025"]}, Q8)
    assert out["checks"]["has the needed ones"] and out["checks"]["not all six"] and out["checks"]["extra"] == []
    sent = lead(model)["messages"]
    assert "Profiles you can read:" in sent[1]["content"] and sent[2]["content"] == Q8   # as a real run sends it


async def test_the_tasks_step_starts_from_the_profiles_read(release_path, model):
    model.steps += [no_groups(), calls(("ask_analysts", plan(
        "Find unemployment of graduates in the UR_annual_2025 profile", "How does unemployment differ by education?",
        later=["Check the highest group by gender (waits for: which education group is highest)"])))]
    async with connect(server=create(release_path)) as analyses:
        out = await SP.tasks(analyses, {"id": "Q8", "needed": ["UR_annual_2025"]}, Q8)
    assert out["tasks"][1] == "How does unemployment differ by education?"
    assert out["checks"]["handed out tasks"] and out["checks"]["none points at a profile"] is False
    assert out["checks"]["planned later tasks"] == 1
    assert any(m["role"] == "tool" and "PROFILE unemployment rate" in m["content"]
               for m in lead(model)["messages"])


async def test_the_analyst_step_runs_one_analyst_on_one_task(release_path, model):
    model.steps += [call("compare", table="ur_annual", by="education"),
                    lambda r: call("json", claim="Graduates' unemployment is the highest, 11.2%, against 3.1% for all.",
                                   results=[next(m["content"] for m in r["messages"] if m["role"] == "tool")
                                            .split("\n")[0][7:]])]
    async with connect(server=create(release_path)) as analyses:
        out = await SP.analyst(analyses, {"id": "A9", "task": "How does unemployment differ by education?",
                                          "fits": ["compare"]})
    assert out["checks"]["handed in"] and out["checks"]["used an analysis that fits"]
    assert out["used"] == ["compare"] and out["checks"]["no chained single figures"]


async def test_the_brief_step_gets_fixed_findings_with_codes_checks_and_is_scored(release_path, model):
    case = next(c for c in SP.cases()["brief"] if c["id"] == "Q8")
    model.steps += [no_groups(), call("json", answer="Graduates' unemployment is 11.2% in 2025 (usual status), against 3.1% "
                         "for everyone.", findings=["f1"], cannot_tell="Whether a degree causes it.")]
    async with connect(server=create(release_path)) as analyses:
        out = await SP.brief(analyses, case, Q8)
    c = out["checks"]
    assert c["handed in a brief"] and c["first try passed"] and c["points"] == "1/1"
    assert c["no cause read in"] and c["says the figures can't show cause"] and c["measure named"]
    # the brief step: the findings in full, before the question; the hand-in named on the call
    asked = lead(model)
    assert asked["messages"][0]["content"].startswith("You write the brief")
    finding = next(m["content"] for m in asked["messages"] if m["role"] == "user" and "-- task:" in m["content"])
    assert "rerun by code" in finding and "claim: Graduates have the highest unemployment" in finding
    assert asked["tool_choice"]["function"]["name"] == "json" and len(asked["tools"]) == 1


async def test_a_brief_refused_on_the_first_try_is_handed_back_as_in_a_real_run(release_path, model):
    case = next(c for c in SP.cases()["brief"] if c["id"] == "Q8")
    model.steps += [no_groups(), call("json", answer="Graduates' unemployment is 12.5%.", findings=["f1"], cannot_tell="Why."),
                    call("json", answer="Graduates' unemployment is 11.2% (usual status).", findings=["f1"], cannot_tell="Why.")]
    async with connect(server=create(release_path)) as analyses:
        out = await SP.brief(analyses, case, Q8)
    assert out["checks"]["handed in a brief"] and out["checks"]["first try passed"] is False
    assert out["checks"]["refused"] == 1 and "12.5" in out["refusals"][0]


async def saved(release_path, routed, monkeypatch):  # noqa: F811
    """A run as collect_runs saves it, on the test release and a scripted model: two findings, its
    brief using one and setting the other aside. With it: its question, and a brief step's
    hand-in that says nothing of the second."""
    from evals import collect_runs
    from stats_desk.analysis import client
    question = "Why do young women in cities struggle to find work?"
    women = ("Among urban 15-29 year olds, women's unemployment is 18.9% against men's 11.8% in 2025 (usual status), "
             "a gap of 7.1 points; in villages it is 0.4.")

    def whole(request):
        ids = findings_by_task(request)
        return call("json", answer=women, findings=[ids[GAP]], set_aside=[ids[CHANGE]], ruled_out="A fall since 2024.",
                    cannot_tell="Why the gap exists.")
    routed({"lead": [calls(("profile", {"names": ["UR_annual_2025"]})), calls(("ask_analysts", plan(GAP, CHANGE))),
                     calls(("ask_analysts", plan())), whole],
            f"analyst {GAP}": [call("gap", table="ur_annual", field="gender", a="female", b="male", across="sector",
                                    where={"age": "15-29 years"}),
                               lambda r: call("json", claim="Young urban women's unemployment is 7.1 points above young "
                                              "urban men's; in villages the gap is 0.4.", results=[result_id(r, "gap")])],
            f"analyst {CHANGE}": [call("change", table="ur_annual"),
                                  lambda r: call("json", claim="Unemployment went from 3.2% in 2024 to 3.1% in 2025 (-0.1 "
                                                 "points).", results=[result_id(r, "change")])]})
    monkeypatch.setattr(client, "connect", lambda: connect(server=create(release_path)))
    record = json.loads(json.dumps({"id": "Q1", "run": 1, **await collect_runs.collect(question, "Q1")},
                                   default=collect_runs.plain))
    # one dataset is ticked without a call, and so without the note a release of several leaves
    record["trace"]["notes"] = [{"kind": "datasets for the question", "chosen": ["plfs"]}]

    def partial(request):                        # says nothing of the other finding
        return call("json", answer=women, findings=[findings_by_task(request)[GAP]], cannot_tell="Why the gap exists.")
    return record, question, partial


def repaired(**changes):
    def reply(request):
        brief = request["messages"][1]["content"].split("The brief:\n", 1)[1].split("\n\nThe check said:", 1)[0]
        return call("json", **{**json.loads(brief), **changes})
    return reply


async def test_a_saved_run_is_rebuilt_as_its_brief_step_saw_it(release_path, routed, monkeypatch):  # noqa: F811
    record, _, _ = await saved(release_path, routed, monkeypatch)
    async with connect(server=create(release_path)) as analyses:
        run = await SP.rebuilt(analyses, record)
        assert run.brief_context() == record["transcripts"]["lead: brief"][0]["content"]
        assert run.brief_writer().persona.startswith("You write the brief") and 0 < run.usage.total < record["trace"]["tokens"]["total"]
        # a stopped analyst's task comes from its messages: the brief's checks name it
        kept = record["brief"]["all_findings"]["f2"]
        record["brief"]["all_findings"]["f2"] = {"agent": "analyst f2", "reason": "budget", "said": ""}
        assert (await SP.rebuilt(analyses, record)).record.tasks == {"f1": GAP, "f2": CHANGE}
        record["brief"]["all_findings"]["f2"] = kept
        # figures the release no longer shows: said, not run on a state no desk would see
        record["brief"]["all_findings"]["f2"]["claim"] = "Unemployment went from 3.2% to 99.9%."
        with pytest.raises(RuntimeError, match=r"f2's claim gives 99\.9, which its results no longer show"):
            await SP.rebuilt(analyses, record)


async def test_the_rebrief_step_keeps_each_repair_call_and_whether_it_worked(release_path, routed, monkeypatch):  # noqa: F811
    record, question, partial = await saved(release_path, routed, monkeypatch)
    monkeypatch.setattr(SP, "saved_run", lambda case: record)
    case = {"id": "Q1-x", "question_of": "Q1"}
    # the first repair changes nothing, the second sets the finding aside
    model = routed({"lead": [partial], "rewrite": [repaired(), repaired(set_aside=["f2"], ruled_out="It barely moved.")]})
    async with connect(server=create(release_path)) as analyses:
        out = await SP.rebrief(analyses, case, question)
    assert [k for k, _ in model.asked] == ["lead", "rewrite", "rewrite"]            # no other step is run
    assert out["checks"]["handed in a brief"] and out["checks"]["first try passed"]
    assert out["checks"]["repair calls"] == 2 and out["checks"]["repairs that passed"] == "1/2"
    assert out["checks"]["uses or rules out each finding"] == "2/2"
    first, second = out["repairs"]
    assert "f2 is in neither" in first["asked"] and "f2 is in neither" in first["still wrong"]
    assert first["before"]["set_aside"] == [] and second["after"]["set_aside"] == ["f2"] and second["still wrong"] is None
    json.dumps(out)                                                  # saved as a line of runs/spans_<date>.jsonl
    # another question's run is refused before any call
    with pytest.raises(RuntimeError, match="answered another question"):
        await SP.rebrief(None, case, "Is unemployment rising?")


def test_every_rebrief_case_is_a_saved_run_of_its_question_with_several_findings():
    from evals import score as S
    _, golden = S.golden()
    for case in SP.cases()["rebrief"]:
        run, asked = SP.saved_run(case), golden[case["question_of"]]
        assert run["question"] == asked["question"] and not asked.get("held_out"), case["id"]
        assert sum("claim" in f for f in run["brief"]["all_findings"].values()) > 1, case["id"]


def test_the_span_cases_name_real_eval_questions_and_their_figures_hold():
    from evals import score as S
    _, golden = S.golden()
    data = SP.cases()
    # a case that brings its own question (from a live run, not the eval) is the exception; a
    # held-out question has none: it is never tuned on
    developed = {q for q, v in golden.items() if not v.get("held_out")}
    assert {c["id"] for c in data["pick"] if "question" not in c} == developed \
        == {c.get("question_of", c["id"]) for c in data["brief"]}             # a variant names its question
    assert not {c.get("question_of", c["id"]) for kind in ("pick", "brief", "rebrief", "retask") for c in data[kind]} \
        & (set(golden) - developed)
    assert all(c["question"].endswith("?") for c in data["pick"] if "question" in c)
    assert json.dumps(data)                                          # plain JSON
