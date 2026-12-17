import asyncio
import time

from pydantic import BaseModel

from stats_desk.agents.agent import Agent, Stopped, answer
from stats_desk.core import meter
from stats_desk.core.runtime import Act, AsyncRuntime, Conversation, Observe, Think
from stats_desk.core.tools import Registry, Tool, ToolError, invoke
from stubs import call, calls, say


def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b


async def refuse(x: str) -> str:
    raise ToolError(f"no such thing as {x}")


async def crash() -> str:
    raise KeyError("GROQ_API_KEY")


async def test_invoke_sorts_every_ending_into_a_kind():
    assert (await invoke(Tool(add), {"a": 1, "b": 2})).content == "3"
    assert (await invoke(Tool(add), {"a": 1, "b": 2, "c": 3})).kind == "bad_arguments"
    assert (await invoke(Tool(refuse), {"x": "narnia"})).kind == "refused"
    broken = await invoke(Tool(crash), {})
    assert broken.kind == "broken"
    assert "GROQ_API_KEY" not in broken.as_seen          # ours to fix, not the model's to read


def loop(tools, **kw):
    reg = Registry(tools)
    return AsyncRuntime([Think(reg, "m"), Act(reg), Observe()], **kw)


async def test_tool_then_answer(model):
    model.steps += [call("add", a=2, b=3), lambda req: say(f"It is {model.last_tool_result(req)}.")]
    convo = Conversation(system="s", messages=[{"role": "user", "content": "2+3?"}])
    await loop([Tool(add)]).run(convo)
    assert convo.messages[-1]["content"] == "It is 5."
    # history went back to the model in the native shape: assistant tool_calls, then tool
    sent = model.requests[1]["messages"]
    assert sent[-2]["tool_calls"][0]["function"]["name"] == "add"
    assert sent[-1]["role"] == "tool"


def test_old_discovery_results_are_shortened_but_numbers_never_are():
    from stats_desk.core.runtime import history
    msgs = [{"role": "user", "content": "q"}]
    for i, (name, content) in enumerate([("fetch", "table t (8 rows)\ncolumns...\nrows..."),
                                         ("sql", "2 rows\nmonth | value\nJan | 16.0"),
                                         ("fetch", "table u (3 rows)\nmore"),
                                         ("sql", "1 row\nx\n1")]):
        msgs.append({"role": "decision", "type": "tool_calls", "calls": [
            {"id": f"c{i}", "name": name, "arguments": "{}"}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "name": name, "content": content})
    out = [m["content"] for m in history(Conversation(messages=msgs), shorten=("fetch",)) if m["role"] == "tool"]
    assert out[0] == "table t (8 rows)\ncolumns...  [earlier result, shortened]"
    assert out[1] == "2 rows\nmonth | value\nJan | 16.0"           # sql: the numbers stay
    assert out[2] == "table u (3 rows)\nmore"                      # recent: kept whole


async def test_two_calls_in_one_turn_run_concurrently(model):
    async def slow(name: str) -> str:
        await asyncio.sleep(0.3)
        return name

    model.steps += [calls(("slow", {"name": "a"}), ("slow", {"name": "b"})), say("done")]
    convo = Conversation(messages=[{"role": "user", "content": "go"}])
    started = time.monotonic()
    await loop([Tool(slow)]).run(convo)
    assert time.monotonic() - started < 0.55          # two 0.3 s calls, overlapping
    assert [m["content"] for m in convo.messages if m["role"] == "tool"] == ["a", "b"]


async def test_repeated_identical_call_stops_and_answers_from_results(model):
    model.steps += [call("add", a=1, b=1), call("add", a=1, b=1),
                    say("From the results: 2.")]           # finish(), no tools offered
    convo = Conversation(messages=[{"role": "user", "content": "1+1"}])
    await loop([Tool(add)]).run(convo)
    assert "identical" in convo.stopped
    assert convo.messages[-1]["content"] == "From the results: 2."
    assert "tools" not in model.requests[-1]


async def test_a_form_filling_agent_gets_no_prose_answer_when_stopped(model):
    # live run 5: the prose written at a budget stop invented 4 of 16 values
    model.steps += [call("add", a=1, b=1), call("add", a=1, b=1)]      # no step for finish()
    convo = Conversation(messages=[{"role": "user", "content": "1+1"}])
    await loop([Tool(add)], answer_on_stop=False).run(convo)
    assert convo.messages[-1]["content"].startswith("Stopping:")
    assert len(model.requests) == 2


async def test_low_budget_tells_the_model_to_finish(model):
    model.steps += [call("add", a=1, b=2), say("3")]
    convo = Conversation(messages=[{"role": "user", "content": "1+2"}])
    await loop([Tool(add)], max_tokens=4_200).run(convo)
    assert "Finish now" in model.requests[1]["messages"][0]["content"]
    assert "Finish now" not in model.requests[0]["messages"][0]["content"]


async def test_token_budget_stops_the_run(model):
    model.steps += [call("add", a=1, b=2), call("add", a=3, b=4), say("3 and 7")]
    convo = Conversation(messages=[{"role": "user", "content": "sums"}])
    await loop([Tool(add)], max_tokens=600).run(convo)      # each stub call costs 340
    assert "token budget" in convo.stopped


async def test_usage_is_attributed_to_the_agent(model):
    model.steps += [say("hi")]
    with meter.metered() as usage, meter.acting_as("labour"):
        await loop([]).run(Conversation(messages=[{"role": "user", "content": "x"}]))
    assert usage.by("agent") == {"labour": 340}


class Form(BaseModel):
    total: int


async def test_agent_finishes_by_submitting_its_form(model):
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m")
    model.steps += [call("add", a=2, b=2), call("json", total=4)]
    result = await answer(agent, "2+2", Form)
    assert result == Form(total=4)


async def test_prose_instead_of_the_form_gets_one_reminder(model):
    agent = Agent("calc", "You add.", model="m")
    model.steps += [say("The total is 4."), call("json", total=4)]
    assert await answer(agent, "2+2", Form) == Form(total=4)


async def test_an_agent_that_never_hands_in_comes_back_as_stopped(model):
    agent = Agent("calc", "You add.", model="m")
    model.steps += [say("4"), say("4"), say("4")]                 # three tries, then it stops
    result = await answer(agent, "2+2", Form)
    assert isinstance(result, Stopped) and len(model.requests) == 3


async def test_a_submit_decided_on_the_call_that_crosses_the_budget_still_counts(model):
    # live run 2: a skeptic's verdict was thrown away because its hand-in call crossed the budget
    agent = Agent("calc", "You add.", model="m", budget=300)       # one stub call costs 340
    model.steps += [call("json", total=4)]
    assert await answer(agent, "2+2", Form) == Form(total=4)


def rejected(generated):
    """Groq's 400 for a malformed tool call, carrying what the model generated."""
    import httpx
    from openai import BadRequestError

    def step(request):
        raise BadRequestError("tool call validation failed", response=httpx.Response(
            400, request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")),
            body={"error": {"code": "tool_use_failed", "message": "attempted to call tool which was not in request.tools",
                            "failed_generation": generated}})
    return step


async def test_a_hand_in_made_under_the_wrong_name_is_made_as_the_right_tool(model):
    # baseline runs: gpt-oss called 'json' or 'commentary' 9 times with a full hand-in
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m")
    model.steps += [rejected('{"name": "commentary", "arguments": {"total": 4}}')]
    assert await answer(agent, "2+2", Form) == Form(total=4)
    assert len(model.requests) == 1                                  # no second model call needed


async def test_a_rejected_call_whose_contents_fit_no_tool_gets_the_real_names(model):
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m")
    model.steps += [rejected('{"name": "commentary", "arguments": We cannot answer that from the tables}'),
                    call("json", total=4)]
    assert await answer(agent, "2+2", Form) == Form(total=4)
    told = model.requests[1]["messages"][-1]["content"]
    assert "Your tools are exactly: `add`, `json`" in told


async def test_a_step_named_by_code_is_asked_for_once_then_left_to_the_model(model):
    """The lead's fixed steps: code names the tool for one try. A model set on
    another tool is refused by Groq, and that call is not rescued as the other tool (span tests:
    it was, as the brief); the next try is the model's own choice, told which tool to call."""
    def must_add(conversation):
        return None if any(m.get("role") == "tool" for m in conversation.messages) else "add"
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m", choose=must_add)
    model.steps += [rejected('{"name": "json", "arguments": {"total": 4}}'),          # fits json, not add
                    call("add", a=2, b=2), call("json", total=4)]
    assert await answer(agent, "2+2", Form) == Form(total=4)
    first, second, third = (r.get("tool_choice") for r in model.requests)
    assert first == {"type": "function", "function": {"name": "add"}} and second == third == "required"
    assert model.requests[1]["messages"][-1]["content"].endswith("Call `add` now.")


async def test_prose_where_a_tool_call_was_required_gets_its_own_words_back_and_the_next_move(model):
    """Live run: an analyst retried on Groq's "issue the call again" wrote "this
    cannot be computed with a single tool" three times, and spent its budget on no analysis."""
    import httpx
    from openai import BadRequestError

    def prose(request):
        raise BadRequestError("Tool choice is required, but model did not call a tool", response=httpx.Response(
            400, request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")),
            body={"error": {"code": "tool_use_failed", "message": "Tool choice is required, but model did not call a tool",
                            "failed_generation": "This cannot be computed with a single tool."}})
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m", when_stuck="Run the closest analysis now.")
    model.steps += [prose, call("json", total=4)]
    assert await answer(agent, "2+2", Form) == Form(total=4)
    told = model.requests[1]["messages"][-1]["content"]
    assert told == "You wrote this instead of calling a tool:\nThis cannot be computed with a single tool.\n\nRun the closest analysis now."


async def test_a_reply_calling_no_tool_that_groq_keeps_nothing_of_is_asked_again_with_no_tool_required(model):
    """Every no-tool reply in the saved span runs came back with nothing kept (20 of 20), 17 right
    after a result; told only "call one of your tools", an analyst ran the same analysis again
    (stopped for it) or failed every try. Asked again with no tool required, what it writes comes
    back, and goes back to it with the next move, as when Groq keeps it."""
    import httpx
    from openai import BadRequestError

    from stats_desk.core import trace

    def unseen(request):
        raise BadRequestError("Tool choice is required, but model did not call a tool", response=httpx.Response(
            400, request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")),
            body={"error": {"code": "tool_use_failed", "message": "Tool choice is required, but model did not call a tool"}})
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m", when_stuck="Hand in with json now.")
    model.steps += [call("add", a=2, b=2), unseen, say("2 and 2 make 4."), call("json", total=4)]
    with trace.Trace("t") as recorded:
        assert await answer(agent, "2+2", Form) == Form(total=4)
    required, again, told = model.requests[1:]
    assert required["tool_choice"] == "required" and "tool_choice" not in again
    assert again["messages"] == required["messages"]               # the same conversation, asked again
    assert told["tool_choice"] == "required"
    assert told["messages"][-1]["content"] == ("You wrote this instead of calling a tool:\n2 and 2 make 4.\n\n"
                                               "Hand in with json now.")
    assert [n["text"] for n in recorded.record["notes"] if n["kind"] == "wrote instead of a tool"] == ["2 and 2 make 4."]
    # once a step: unseen again, the tries after are the usual ones
    model.steps += [call("add", a=1, b=1), unseen, unseen, call("json", total=2)]
    before = len(model.requests)
    assert await answer(agent, "1+1", Form) == Form(total=2)
    assert [r.get("tool_choice") for r in model.requests[before + 1:]] == ["required", None, "required"]


def test_an_optional_field_may_be_sent_null():
    """Groq checks a call against the schema it was sent: 13 calls in the saved span runs refused
    for `"by": null` ("expected string, but got null"), the null taken out of the schema to save
    tokens."""
    from stats_desk.core.tools import SchemaArgs

    def look(table: str, by: str | None = None) -> str:
        """Look a figure up."""
        return table
    served = SchemaArgs({"type": "object", "required": ["table"], "properties": {
        "table": {"type": "string"}, "by": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None},
        "where": {"anyOf": [{"type": "object"}, {"type": "array"}, {"type": "null"}], "default": None}}})
    for t in (Tool(look), Tool(look, name="served", args=served)):
        sent = t.schema["function"]["parameters"]["properties"]
        assert sent["by"] == {"type": ["string", "null"]} and sent["table"] == {"type": "string"}
        assert t.validate({"table": "ur", "by": None})["by"] is None
    assert sent["where"] == {"anyOf": [{"type": "object"}, {"type": "array"}, {"type": "null"}]}


def test_an_analyst_stopped_before_handing_in_has_its_results_handed_in_by_code():
    """Span test: code forced an out-of-budget analyst to hand in, the model called another
    analysis 3 times instead, each rejected and paid for. Now code hands in what it found."""
    from types import SimpleNamespace

    from stats_desk.agents.analyst import Finding, handed_in_by_code
    analyses = SimpleNamespace(results={"value-123456": "result value-123456\nUR, 2025 | everyone\nvalue: 3.1%"})
    transcript = [{"role": "tool", "kind": "ok", "content": "result value-123456\nUR, 2025 | everyone\nvalue: 3.1%"},
                  {"role": "tool", "kind": "refused", "content": "no education 'All ages'"}]
    stopped = Stopped(agent="analyst f1", reason="reached its token budget of 12,000")
    found = handed_in_by_code(analyses, "f1", "the task", transcript, stopped)
    assert isinstance(found, Finding) and found.results == ["value-123456"]
    assert found.claim.startswith("no claim: the analyst was stopped (reached its token budget")
    assert found.figures == {"value-123456": "UR, 2025 | everyone\nvalue: 3.1%"} and "cut short" in found.flags[0]
    # nothing found: nothing to hand in
    assert handed_in_by_code(analyses, "f1", "the task", transcript[1:], stopped) is stopped
    # a list of the tables is no figure
    analyses.results["tables-abcdef"] = "result tables-abcdef\nrelease: ..."
    only_tables = [{"role": "tool", "kind": "ok", "content": "result tables-abcdef\nrelease: ..."}]
    assert handed_in_by_code(analyses, "f1", "the task", only_tables, stopped) is stopped


def test_a_hand_in_must_say_when_its_figures_are_on_another_setting_than_asked():
    """Span tests: 4 of 4 analysts used figures on PS+SS and never said so, the task asking CWS."""
    from types import SimpleNamespace

    import pytest

    from stats_desk.agents.analyst import check_settings
    from stats_desk.core.tools import ToolError
    analyses = SimpleNamespace(results={
        "gap-123456": "result gap-123456\nnote: these figures are for measure PS+SS, not CWS as asked "
                      "(CWS isn't published for this)\nnote: these figures are for age 15 years and above, "
                      "not all ages as asked (all ages isn't published for this)\nUR, 2025 | ...",
        "value-abcdef": "result value-abcdef\nUR, 2025 | everyone\nvalue: 3.1%"})
    with pytest.raises(ToolError) as refused:
        check_settings(analyses, ["gap-123456"], "UR is 11.2% against 3.1% overall.")
    assert "measure PS+SS, not CWS" in str(refused.value) and "age 15 years and above" in str(refused.value)
    with pytest.raises(ToolError) as refused:      # one of the two said
        check_settings(analyses, ["gap-123456"], "On usual status, UR is 11.2% against 3.1%.")
    assert "measure" not in str(refused.value) and "age 15" in str(refused.value)
    check_settings(analyses, ["gap-123456"], "On PS+SS, ages 15+, UR is 11.2% against 3.1%.")
    check_settings(analyses, ["gap-123456"], "For persons 15 and above, usual status: 11.2%.")
    check_settings(analyses, ["value-abcdef"], "UR is 3.1%.")       # no note, nothing to say


def test_a_hand_in_on_another_group_than_the_task_names_is_sent_back_once():
    """Eval Q6 (2026-12-08): asked for ages 15+, an analyst read All ages (8.3% for 8.4%)."""
    from types import SimpleNamespace

    import pytest

    from stats_desk.agents.analyst import check_groups
    from stats_desk.core.tools import ToolError
    ages = ["15 years and above", "15-29 years", "15-59 years", "All ages"]
    asked = {"age": ({"15 years and above"}, ages), "measure": ({"PS+SS"}, ["PS+SS", "CWS"]),
             "gender": ({"female", "male"}, ["female", "male", "person"]),
             "state": ({"Nagaland"}, ["Nagaland", "Kerala", "All India"])}
    analyses = SimpleNamespace(results={
        "value-all": "result value-all\nUR, annual, 2025 | usual status (PS+SS) | age All ages | state = Nagaland | by gender\n"
                     "All ages, female, PS+SS, Nagaland: 8.3%\nAll ages, male, PS+SS, Nagaland: 5.3%",
        "value-15": "result value-15\nUR, annual, 2025 | usual status (PS+SS) | age 15 years and above | state = Nagaland "
                    "| by gender\n15 years and above, female, PS+SS, Nagaland: 8.4%",
        "value-india": "result value-india\nUR, annual, 2025 | usual status (PS+SS) | age 15 years and above | "
                       "everyone, All India\nvalue: 3.2%",
        "value-kerala": "result value-kerala\nUR, annual, 2025 | usual status (PS+SS) | age 15 years and above | "
                        "state = Kerala, gender = female\nvalue: 11.2%",
        "value-noted": "result value-noted\nnote: these figures are for age All ages, not 15 years and above as asked\n"
                       "UR | age All ages | state = Nagaland, gender = female\nvalue: 8.3%"})
    told = set()
    check_groups(analyses, ["value-15", "value-india"], asked, "8.4% against 3.2% nationally.", told)   # a total passes
    check_groups(analyses, ["value-noted"], asked, "8.3% (All ages).", told)       # the server's note: check_settings's
    with pytest.raises(ToolError) as refused:
        check_groups(analyses, ["value-all"], asked, "Women (All ages): 8.3%.", told)
    assert "age All ages, not 15 years and above as the task asks (value-all)" in str(refused.value)
    with pytest.raises(ToolError) as refused:            # a state the task doesn't name; "male" isn't in "female"
        check_groups(analyses, ["value-kerala"], asked, "Kerala's women: 11.2%.", set())
    assert "state Kerala, not Nagaland" in str(refused.value) and "gender" not in str(refused.value)
    # handed in again on the same group, said in the claim: it may be all that's published
    check_groups(analyses, ["value-all"], asked, "Women (All ages): 8.3%.", told)
    with pytest.raises(ToolError):                       # again, but not said
        check_groups(analyses, ["value-all"], asked, "Women: 8.3%.", told)
    check_groups(analyses, ["value-all"], None, "Women: 8.3%.", set())            # nothing asked, nothing checked
    # cut short before fixing it (span test: its budget went on a reply Groq rejected): code's
    # hand-in tells the lead
    from stats_desk.agents.agent import Stopped
    from stats_desk.agents.analyst import handed_in_by_code
    transcript = [{"role": "tool", "kind": "ok", "content": analyses.results["value-all"]}]
    found = handed_in_by_code(analyses, "f1", "the task", transcript, Stopped(agent="analyst f1", reason="budget"), asked)
    assert found.flags[1] == ("figures on another group than the task names: age All ages, not 15 years and above "
                              "as the task asks (value-all); say so wherever they're used")


def test_a_claim_on_a_split_without_its_total_gets_codes_note():
    """Eval Q3: every run's by-state result showed the all-India 40%, no claim gave it."""
    from types import SimpleNamespace

    from stats_desk.agents.analyst import total_notes
    analyses = SimpleNamespace(results={
        "compare-states": "result compare-states\nLFPR, annual, 2025 | gender = female | by state\n"
                          "lowest first: Delhi 13.1; Bihar 24.7; ... 30 more ...; Sikkim 66.7\n  total (All India): 40",
        "change-states": "result change-states\nUR, annual | by state\nprevious year (2024 -> 2025): Bihar 41.1 -> 54.2 (+13.1)\n"
                         "  total (All India): 19.3 -> 18.9 (-0.4)",
        "value-picked": "result value-picked\nUR, annual, 2025 | age 15-29 years\nfemale, urban: 18.9%\nmale, urban: 11.8%\n"
                        "total (15-29 years, the rest at their totals): 9.9%"})
    assert total_notes(analyses, ["compare-states"], "Delhi is lowest at 13.1%.") == [
        "the claim doesn't give the total its result shows: total (All India): 40 (compare-states). "
        "In the brief, give this total beside the groups the claim names, as what they stand against."]
    assert total_notes(analyses, ["compare-states"], "Delhi is lowest at 13.1%, against 40% for India.") == []
    assert total_notes(analyses, ["change-states"], "Bihar rose most, +13.1; India's fell, 19.3 to 18.9.") == []
    # groups picked by name stand against each other: no note for their total
    assert total_notes(analyses, ["value-picked"], "Young urban women 18.9%, men 11.8%.") == []


async def test_a_hand_in_without_its_total_is_taken_at_once_with_the_note(release_path, model):
    """No send-back for it (span test A3, 2026-12-09: sent back, its rewrite rejected by Groq, the
    analyst ran out of budget with no claim): taken as written, code's note on it."""
    from stubs import call

    from stats_desk.agents.analyst import TOTAL_TO_DO, Finding, run_analyst
    from stats_desk.analysis.client import connect
    from stats_desk.analysis.server import create
    claim = "The worker population ratio rose most in one state and fell most in another."
    model.steps += [
        call("change", table="wpr_annual", by="state"),
        lambda r: call("json", claim=claim, results=[next(m["content"] for m in r["messages"] if m["role"] == "tool")
                                                      .split("\n")[0][7:]])]           # no third step: none needed
    async with connect(server=create(release_path)) as analyses:
        found = await run_analyst(analyses, "f1", "Which states saw the biggest change in the worker population ratio?",
                                  await analyses.call("tables"))
    assert isinstance(found, Finding) and found.claim == claim and found.results[0].startswith("change-")
    assert found.flags == [f"the claim doesn't give the total its result shows: total (All India): "
                           f"{found.figures[found.results[0]].split('total (All India): ')[1].splitlines()[0]} "
                           f"({found.results[0]}). {TOTAL_TO_DO}"]


def test_the_groups_a_task_names_are_read_from_the_tables_list():
    from stats_desk.agents.lead import asked_of
    tables = ("tables:\nur_annual: UR, annual; periods 2022 to 2025; measure PS+SS, CWS; fields age, gender, state\n"
              "measure values: PS+SS, CWS\nage values: 15 years and above, 15-29 years, All ages\n"
              "gender values: female, male, person\nstate values: Nagaland, Kerala, All India")
    asked = asked_of("UR for women and men in Nagaland, measure PS+SS, ages 15+.", tables)
    assert {f: v for f, (v, _) in asked.items()} == {"measure": {"PS+SS"}, "age": {"15 years and above"},
                                                     "gender": {"female", "male"}, "state": {"Nagaland"}}
    assert asked["age"][1] == ["15 years and above", "15-29 years", "All ages"]


async def test_a_step_with_no_usable_reply_ends_the_agent_instead_of_crashing(model):
    """Span test: an analyst's 4 rejected tries raised out of the whole question."""
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m", answer_on_stop=False)
    model.steps += [rejected("We cannot answer that")] * 4
    result = await answer(agent, "2+2", Form)
    assert isinstance(result, Stopped) and result.reason.startswith("no usable reply")


async def test_retries_stop_at_the_budget(model):
    """Every try is paid in full: an analyst's 4 rejected tries cost 17k on a 12k budget."""
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m", answer_on_stop=False, budget=50)
    model.steps += [rejected("We cannot answer that")] * 4
    result = await answer(agent, "2+2", Form)
    assert isinstance(result, Stopped) and "rejected" in result.reason and len(model.requests) == 1


async def test_half_a_thought_sent_as_the_reply_gets_its_own_words_back_too(model):
    """Groq calls it "could not be parsed", not "did not call a tool": an eval analyst sent "We have
    change result. Need claim." and got the generic message."""
    import httpx
    from openai import BadRequestError

    def note(request):
        raise BadRequestError("Parsing failed", response=httpx.Response(
            400, request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")),
            body={"error": {"code": "output_parse_failed",
                            "message": "Parsing failed. The model generated output that could not be parsed.",
                            "failed_generation": "We have change result. Need claim."}})
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m", when_stuck="Hand in now.")
    model.steps += [note, call("json", total=4)]
    assert await answer(agent, "2+2", Form) == Form(total=4)
    assert model.requests[1]["messages"][-1]["content"].startswith(
        "You wrote this instead of calling a tool:\nWe have change result. Need claim.")


async def test_a_step_code_insists_on_stays_named_after_a_refused_try(model):
    """An eval analyst out of budget, told to hand in, wrote another analysis; Groq refused it, and
    the next try, left to the model, was another analysis that stopped it with its figures lost."""
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m", choose=lambda c: ("json", True))
    model.steps += [rejected('{"name": "add", "arguments": {"a": 2, "b": 2}}'), call("json", total=4)]
    assert await answer(agent, "2+2", Form) == Form(total=4)
    assert [r["tool_choice"] for r in model.requests] == [{"type": "function", "function": {"name": "json"}}] * 2


async def test_a_hand_in_written_as_text_is_read_as_the_form_with_the_same_checks(model):
    async def at_most_ten(form):
        if form.total > 10:
            raise ToolError("total must be at most 10")
        return form
    agent = Agent("calc", "You add.", model="m", form_build=at_most_ten)
    model.steps += [say('```json\n{"total": 40}\n```'), say('{"total": 4}')]
    assert await answer(agent, "2+2", Form) == Form(total=4)
    assert "read as your hand-in, and refused: total must be at most 10" in model.requests[1]["messages"][-1]["content"]


async def test_a_try_that_gives_nothing_asks_for_more_tokens_up_to_the_calls_room(model, monkeypatch):
    """The lead asks for 500 tokens (its longest reply in 310 calls: 548) and goes to 1,000, then
    1,500, only after a try that gave nothing: an allowance is counted in the call whether used or not."""
    from stats_desk import config
    from stats_desk.core.llm import Reply
    agent = Agent("calc", "You add.", tools=Registry([Tool(add)]), model="m", max_tokens=500, more_tokens=(1000, 1500))
    empty = lambda request: Reply(content="", finish_reason="length")
    model.steps += [empty, empty, call("json", total=4)]
    assert await answer(agent, "2+2", Form) == Form(total=4)
    assert [r["max_tokens"] for r in model.requests] == [500, 1000, 1500]
    # never past the call's room, never under the first allowance
    monkeypatch.setattr(config, "limits_for", lambda m: config.Limits(per_request=1_200))
    model.steps += [empty, call("json", total=4)]
    before = len(model.requests)
    assert await answer(agent, "2+2", Form) == Form(total=4)
    sent = [r["max_tokens"] for r in model.requests[before:]]
    assert sent[0] == 500 and 500 <= sent[1] < 1000
