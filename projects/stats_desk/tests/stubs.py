"""A scripted model, so the real loop, tools and governor run with no tokens spent."""

import json
from itertools import count

from stats_desk.core.llm import Reply, ToolCall

_ids = count(1)


def call(name, **arguments):
    """One tool call, as the model would emit it."""
    return Reply(None, [ToolCall(f"call_{next(_ids)}", name, json.dumps(arguments))],
                 "tool_calls", 300, 40)


def calls(*pairs):
    """Several tool calls in one turn: calls(("ask_a", {...}), ("ask_b", {...}))."""
    return Reply(None, [ToolCall(f"call_{next(_ids)}", n, json.dumps(a)) for n, a in pairs],
                 "tool_calls", 300, 60)


def plan(*tasks, later=(), approach="Test what the question asks, then follow up."):
    """ask_analysts' arguments (agents/plan.py)."""
    return {"approach": approach, "tasks": list(tasks), **({"later": list(later)} if later else {})}


def say(text):
    return Reply(text, [], "stop", 300, 40)


def _tool(request):
    tools = request.get("tools") or []
    return tools[0]["function"]["name"] if len(tools) == 1 else None


def _called(step):
    return step.tool_calls[0].name if not callable(step) and step.tool_calls else None


class Scripted:
    """Replies in order. A step may be a function of the request, to answer from what it saw.

    A task's indicator boxes (agents/choosing.py, one call per task) are answered unticked unless
    the next step is that call: unticked, the task's words choose, as before the call existed, so
    a test about something else needn't script one per task. `self.requests` keeps them too."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests = []

    async def create(self, **request):
        self.requests.append(request)
        if _tool(request) == "indicators" and not (self.steps and _called(self.steps[0]) == "indicators"):
            return call("indicators", ticked=[]), {}
        # a question's groups of indicators (not the task check's "groups"), unless the script
        # says: every group ticked
        # (a "groups" step with a `groups` list is the other call of that name: a question's or
        # task's names sorted into groups, agents/grouping.py)
        from stats_desk.agents.choosing import GROUP_INSTRUCTIONS
        if (_tool(request) == "groups" and request["messages"][0]["content"] == GROUP_INSTRUCTIONS
                and not (self.steps and _called(self.steps[0]) == "groups"
                         and "groups" not in json.loads(self.steps[0].tool_calls[0].arguments or "{}"))):
            return call("groups", ticked=request["tools"][0]["function"]["parameters"]["properties"]["ticked"]["items"]["enum"]), {}
        if not self.steps:
            raise AssertionError("the model was called more times than the script allows")
        step = self.steps.pop(0)
        reply = step(request) if callable(step) else step
        return reply, {}

    def last_tool_result(self, request=None):
        request = request or self.requests[-1]
        return next(m["content"] for m in reversed(request["messages"]) if m["role"] == "tool")
