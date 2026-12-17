"""What a question and its tasks need, read by small tick-box calls: the model is given a list of
choices, each labelled from the datasets' descriptions, and writes back the keys of those it
ticks ({"ticked": ["ur", "wpr"]}), nothing else. A true-or-false property per box, as first built,
came back empty ({}) every time once there were ~50 boxes (gpt-oss-120b, 2026-12-03: every task
of evals/indicators.py with every dataset's indicators); a list of keys, the labels in the message,
read right. A reply in the old form (a true or false per box) is still read.

Which datasets a question needs: one call before the lead starts, so the lead is shown only those
datasets' profiles and words. Every dataset otherwise adds ~400-600 tokens to every lead call
(measured 2026-11-30: its profile lines, what it publishes together, its words in the lead's
instructions), and a lead call must fit 8,000 tokens with two profiles in it. A dataset is ticked
when the question asks about its figures, or when they could bear on the answer (a cause, an
effect, a link the answer should check): unemployment asked about can tick prices too. Made only
when the release holds more than one dataset. A reply that can't be read, or ticks none, is asked
for once more; then the datasets the question's words name (their indicators' `words`), and only
when it names none, every dataset. Every dataset was the first rule ("a misread must never hide
one"); with seven datasets the lead's instructions alone took 2,186 tokens and the call 8,212 of
8,000 (2026-12-06, user's choice). What the lead is then shown is held to what fits
(lead.fit_datasets), the rest named to it.

Which groups of indicators a question needs, inside the datasets ticked: one call, made only when
one of them has several groups (`[groups]` in its description), ticked by the same rule. The
lead is then told of those groups' profiles only: context grows with what a question needs, not
with what a dataset holds (PLFS's tables at MoSPI would be ~20 of them, ~+1,100 tokens a lead call).

Which indicators a task needs: one call per task, before the task check and the analyst, so the
analyst is shown those indicators' tables. The descriptions' word lists find an indicator only in
the words listed: "unemployment, and how many people have jobs" found unemployment and hid the
worker ratio. Ticked from the task, not the question: the lead may set a task on an indicator the
question never pointed to. A box per indicator of the question's datasets; an indicator that is
another's figures on another base (`same_as`) has no box and comes with that one.
"""

import json
import re

from .. import config
from ..core import llm, meter, trace

INSTRUCTIONS = (
    "A question about India's official statistics. You get the question and a list of the datasets the "
    "desk answers from, each with what it holds. Tick a dataset if the question asks about its figures, "
    "or if its figures could bear on the answer: a possible cause, effect or link the answer should check. "
    "Leave the others unticked. Reply by calling `datasets` with the keys of those you tick.")

GROUP_INSTRUCTIONS = (
    "A question about India's official statistics. You get the question and a list of the groups of "
    "indicators in the datasets chosen for it, each with what it holds. Tick a group if the question asks "
    "about its figures, or if its figures could bear on the answer: a possible cause, effect or link the "
    "answer should check. Leave the others unticked. Reply by calling `groups` with the keys of those "
    "you tick.")

TASK_INSTRUCTIONS = (
    "A task given to an analyst of India's official statistics. You get the task and a list of the "
    "indicators the analyst can look up, each with its dataset and what it measures. Tick each indicator "
    "whose figures the task asks for, whatever words the task uses for it. Leave the others unticked. If "
    "the task doesn't say which indicator it wants, in any words, tick none (an empty list): the analyst "
    "is then shown them all. Reply by calling `indicators` with the keys of those you tick.")


def schema(datasets) -> dict:
    """One tick-box per dataset, labelled with its own line."""
    return _boxes("datasets", "tick the datasets the question needs",
                  {d.key: f"{d.name}: {d.subject}; {d.holds}" for d in datasets})


def group_boxes(datasets) -> dict:
    """One box per group of each dataset that has several (`[groups]` in its description),
    labelled with the dataset, the group's name and what it holds."""
    return {f"{d.key}__{g}": f"{d.name}: {grp['name']}: {grp['holds']}"
            for d in datasets if len(d.groups) > 1 for g, grp in d.groups.items()}


def indicator_boxes(datasets, within=None) -> dict:
    """One box per indicator of these datasets (of `within` only, when given: the groups the
    question ticked), labelled with its dataset, name, what it measures (live: "graduates with a
    job" was not read as the worker ratio from its name alone) and what it is broken down by
    (2026-12-06: "how much more did vegetables cost" ticked household spending by item, as CPI
    inflation's label never said it goes down to items); none for an indicator that is another's
    figures on another base (it comes with that one)."""
    return {k: f"{d.name}: {i['name']}: {i['means']}" + (f"; by {', '.join(by)}" if (by := breakdowns(d, i)) else "")
            for d in datasets for k, i in d.indicators.items()
            if not i.get("same_as") and (within is None or k in within)}


def breakdowns(dataset, indicator) -> list[str]:
    """The fields an indicator's figures are split by, in its description's words (a field's
    `plural` where it has one: IIP's sub_branch is "industries"): its own `fields`, else its
    tables' columns; time and measures (never a breakdown) left out."""
    fields = indicator.get("fields")
    if fields is None:
        fields = [c for t in indicator.get("tables") or list(dataset.tables) for c in dataset.tables[t]["columns"]]
    elif isinstance(fields, dict):
        fields = [c for v in fields.values() for c in v]
    return [dataset.dimensions[f].get("plural") or f.replace("_", " ") for f in dict.fromkeys(fields)
            if f in dataset.dimensions and f not in dataset.measures]


def _boxes(name, description, boxes: dict) -> dict:
    """The tool: one list, `ticked`, of the boxes' keys; their labels go in the message (`listed`)."""
    return {"type": "function", "function": {
        "name": name, "description": description, "boxes": boxes,
        "parameters": {"type": "object", "additionalProperties": False, "required": ["ticked"],
                       "properties": {"ticked": {"type": "array", "items": {"type": "string", "enum": list(boxes)},
                                                 "description": "the keys of those ticked; an empty list ticks none"}}}}}


def keys(tool) -> list:
    """A tick-box tool's choices, in order."""
    return tool["function"]["parameters"]["properties"]["ticked"]["items"]["enum"]


def listed(tool) -> str:
    """The choices as the message lists them: a line each, its key and label."""
    return "\n".join(f"- {k}: {label}" for k, label in tool["function"]["boxes"].items())


def _read(ticks, choices) -> list | None:
    """The keys a reply ticks, in the choices' order: {"ticked": [...]}, or a true or false per
    box (the first form); None when it is neither."""
    if not isinstance(ticks, dict):
        return None
    if isinstance(ticks.get("ticked"), list):
        said = {str(k) for k in ticks["ticked"]}
    elif ticks and all(isinstance(v, bool) or v is None or isinstance(v, str) for v in ticks.values()) and "ticked" not in ticks:
        said = {k for k, v in ticks.items() if v is True}
    else:
        return None
    return [k for k in choices if k in said]


async def _ticked(instructions, text, tool, span, actor, keep) -> list | None:
    """The boxes ticked in one call's reply, in the tool's order; None when the call fails, the
    reply can't be read or ticks none."""
    sent = {**tool, "function": {k: v for k, v in tool["function"].items() if k != "boxes"}}
    plural = tool["function"]["name"]
    messages = [{"role": "system", "content": instructions},
                {"role": "user", "content": f"{text}\n\nThe {plural} (key: what it is):\n{listed(tool)}"}]
    from ..core.runtime import parse_call
    with trace.span(span, input=text), meter.acting_as(actor):
        try:
            reply = await llm.complete(config.GROUPING_MODEL, messages, tools=[sent], max_tokens=1000,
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
    chosen = _read(ticks, keys(tool))
    if chosen is None:
        return None
    trace.note(span, chosen=chosen or "none ticked")
    return chosen or None


async def datasets_for(question: str, datasets: list, keep: list | None = None) -> list:
    """The datasets this question needs, in the given order: those ticked; when the reply can't be
    read or ticks none, those ticked when asked once more; then those the question's words name;
    then every one. One dataset needs no call. `keep`: the model's replies are appended to it (a
    span test saves them)."""
    datasets = list(datasets)
    if len(datasets) < 2:
        return datasets
    for span in ("datasets for the question", "datasets for the question, asked again"):
        chosen = await _ticked(INSTRUCTIONS, f"Question: {question}", schema(datasets), span, "lead > datasets", keep)
        if chosen:
            return [d for d in datasets if d.key in chosen]
    named = named_by_words(question, datasets)
    trace.note("datasets for the question", by_words=[d.key for d in named] or "none: every dataset")
    return named or datasets


def named_by_words(text: str, datasets: list) -> list:
    """The datasets whose indicators the text names in their descriptions' `words`, in order."""
    return [d for d in datasets if any(re.search(w, text or "", re.I) for w in d.words.values())]


async def groups_for(question: str, datasets: list, keep: list | None = None) -> list:
    """The indicators this question needs, of these (ticked) datasets, in their order: every one
    of a dataset of one group; of a dataset of several, those of the groups ticked. One call for
    all of them, made only when a dataset has several groups. A reply that can't be read, or ticks
    none, gives every group: a misread must never hide one from the lead."""
    every = [k for d in datasets for k in d.indicators]
    boxes = group_boxes(datasets)
    if not boxes:
        return every
    chosen = await _ticked(GROUP_INSTRUCTIONS, f"Question: {question}",
                           _boxes("groups", "tick the groups of indicators the question needs", boxes),
                           "groups for the question", "lead > groups", keep) or list(boxes)
    picked = {k for d in datasets for g, grp in d.groups.items()
              if len(d.groups) < 2 or f"{d.key}__{g}" in chosen for k in grp["indicators"]}
    return [k for k in every if k in picked]


async def indicators_for(task: str, datasets: list, keep: list | None = None, within=None) -> set | None:
    """The indicators this task asks for: those ticked, with those on another base of each. None
    when the reply can't be read or ticks none: the caller then goes by the task's words. Datasets
    with one box in all need no call. `within`: the indicators of the groups the question ticked;
    only those get boxes."""
    boxes = indicator_boxes(datasets, within)
    if len(boxes) < 2:
        chosen = list(boxes)                     # one box in all: it is the one asked about
    else:
        chosen = await _ticked(TASK_INSTRUCTIONS, f"Task: {task}",
                               _boxes("indicators", "tick the indicators the task asks for", boxes),
                               "indicators for the task", "lead > task indicators", keep)
        if not chosen:
            return None
    return {k for d in datasets for k, i in d.indicators.items() if k in chosen or i.get("same_as") in chosen}
