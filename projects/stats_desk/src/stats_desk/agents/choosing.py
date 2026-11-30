"""What a question and its tasks need, read by small tick-box calls: the model writes nothing but
true or false per box, each box labelled from the datasets' descriptions.

Which datasets a question needs: one call before the lead starts, so the lead is shown only those
datasets' profiles and words. Every dataset otherwise adds ~400-600 tokens to every lead call
(measured 2026-11-30: its profile lines, what it publishes together, its words in the lead's
instructions), and a lead call must fit 8,000 tokens with two profiles in it. A dataset is ticked
when the question asks about its figures, or when they could bear on the answer (a cause, an
effect, a link the answer should check): unemployment asked about can tick prices too. Made only
when the release holds more than one dataset. A reply that can't be read, or ticks none, gives
every dataset: a misread must never hide one from the lead.

Which indicators a task needs: one call per task, before the task check and the analyst, so the
analyst is shown those indicators' tables. The descriptions' word lists find an indicator only in
the words listed: "unemployment, and how many people have jobs" found unemployment and hid the
worker ratio. Ticked from the task, not the question: the lead may set a task on an indicator the
question never pointed to. A box per indicator of the question's datasets; an indicator that is
another's figures on another base (`same_as`) has no box and comes with that one.
"""

import json

from .. import config
from ..core import llm, meter, trace

INSTRUCTIONS = (
    "A question about India's official statistics. You get the question and a box for each dataset the "
    "desk answers from, with what the dataset holds. Tick a dataset if the question asks about its "
    "figures, or if its figures could bear on the answer: a possible cause, effect or link the answer "
    "should check. Leave the others unticked. Reply by calling `datasets`.")

TASK_INSTRUCTIONS = (
    "A task given to an analyst of India's official statistics. You get the task and a box for each "
    "indicator the analyst can look up, with its dataset and what it measures. Tick each indicator whose "
    "figures the task asks for, whatever words the task uses for it. Leave the others unticked. If the "
    "task doesn't say which indicator it wants, in any words, tick none: the analyst is then shown them "
    "all. Reply by calling `indicators`.")


def schema(datasets) -> dict:
    """One tick-box per dataset, labelled with its own line."""
    return _boxes("datasets", "tick the datasets the question needs",
                  {d.key: f"{d.name}: {d.subject}; {d.holds}" for d in datasets})


def indicator_boxes(datasets) -> dict:
    """One box per indicator of these datasets, labelled with its dataset, name and what it
    measures (live: "graduates with a job" was not read as the worker ratio from its name alone);
    none for an indicator that is another's figures on another base (it comes with that one)."""
    return {k: f"{d.name}: {i['name']}: {i['means']}" for d in datasets for k, i in d.indicators.items()
            if not i.get("same_as")}


def _boxes(name, description, boxes: dict) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "additionalProperties": False, "required": list(boxes),
                       "properties": {k: {"type": "boolean", "description": label} for k, label in boxes.items()}}}}


async def _ticked(instructions, text, tool, span, actor, keep) -> list | None:
    """The boxes ticked in one call's reply, in the tool's order; None when the call fails, the
    reply can't be read or ticks none."""
    messages = [{"role": "system", "content": instructions}, {"role": "user", "content": text}]
    from ..core.runtime import parse_call
    with trace.span(span, input=text), meter.acting_as(actor):
        try:
            reply = await llm.complete(config.GROUPING_MODEL, messages, tools=[tool], max_tokens=1000,
                                       reasoning_effort=config.GROUPING_EFFORT, tool_choice="required")
            said = reply.tool_calls[0].arguments if reply.tool_calls else reply.content
        except llm.BadRequestError as e:
            said = llm.failed_generation(e)          # what Groq says was written: read the boxes from it
        except Exception as e:                   # noqa: BLE001 -- a limit, a timeout
            trace.note(f"{span}: the call failed", error=type(e).__name__)
            return None
        found = parse_call(said)
        ticks = found[1] if found else None
        if ticks is None:
            try:
                ticks = json.loads(said or "")
            except ValueError:
                ticks = None
    if keep is not None:
        keep.append(ticks)
    if not isinstance(ticks, dict):
        return None
    chosen = [k for k in tool["function"]["parameters"]["required"] if ticks.get(k) is True]
    trace.note(span, chosen=chosen or "none ticked")
    return chosen or None


async def datasets_for(question: str, datasets: list, keep: list | None = None) -> list:
    """The datasets this question needs, in the given order: those ticked, or every one when the
    reply can't be read or ticks none. One dataset needs no call. `keep`: the model's reply is
    appended to it (a span test saves it)."""
    datasets = list(datasets)
    if len(datasets) < 2:
        return datasets
    chosen = await _ticked(INSTRUCTIONS, f"Question: {question}", schema(datasets),
                           "datasets for the question", "lead > datasets", keep)
    return [d for d in datasets if d.key in chosen] if chosen else datasets


async def indicators_for(task: str, datasets: list, keep: list | None = None) -> set | None:
    """The indicators this task asks for: those ticked, with those on another base of each. None
    when the reply can't be read or ticks none: the caller then goes by the task's words. Datasets
    with one box in all need no call."""
    boxes = indicator_boxes(datasets)
    if len(boxes) < 2:
        chosen = list(boxes)
    else:
        chosen = await _ticked(TASK_INSTRUCTIONS, f"Task: {task}",
                               _boxes("indicators", "tick the indicators the task asks for", boxes),
                               "indicators for the task", "lead > task indicators", keep)
        if not chosen:
            return None
    return {k for d in datasets for k, i in d.indicators.items() if k in chosen or i.get("same_as") in chosen}
