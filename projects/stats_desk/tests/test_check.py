"""The check every dataset must pass before any quota is spent on it (no tokens, no MoSPI): run
for each description in datasets/, so a new dataset is checked the moment its file is there.

  - its description says everything code and the instructions read from it
  - it loads beside the others: a field they share is described the same (datasets.Catalog)
  - its source module has the three parts every source has (build, jobs, check)
  - every instruction and tool description fills from it alone, and with the others
  - nothing an agent is told outside the data names an answer to its eval or span questions
    (evals/data/leak.json: its own terms), nor any eval question or span task
  - a slice of its real rows is built and profiled in the tests (conftest.py)
  - a lead call still fits Groq's tokens a request with every dataset ticked and its two
    largest profiles read (`lead_call`): on the tests' release, and the real one when built
  - it has span cases of its own (evals/data/spans.json): two analyst tasks at least
"""

import json
import re
from pathlib import Path

import pytest

from stats_desk.agents import analyst, lead, plan
from stats_desk.analysis.analyses import ANALYSES, defaults_rule, meanings
from stats_desk.config import RELEASE_PATH, Limits
from stats_desk.core.llm import count_tokens
from stats_desk.datasets import CATALOG, DATASETS, WORDS, Catalog, Words
from stats_desk.release.sources import source

EVALS = Path(__file__).parents[1] / "evals" / "data"
LEAK = json.loads((EVALS / "leak.json").read_text(encoding="utf-8"))
SPANS = json.loads((EVALS / "spans.json").read_text(encoding="utf-8"))
GOLDEN = json.loads((EVALS / "golden.json").read_text(encoding="utf-8"))
KEYS = list(DATASETS)

# A lead call must fit Groq's tokens a request (config.Limits.per_request, 8,000): the worst case,
# every dataset ticked (agents/choosing.py), with its tools, its two largest profiles read at once,
# its reply allowance and room for the question. Every dataset added grows it; this says when it
# no longer fits (it used to be a fixed 2,000 a profile, right only for the list of the day).
QUESTION_ROOM = 300


def lead_call(release) -> dict:
    """The tokens of a lead call reading its two largest profiles, every dataset ticked."""
    from stats_desk.analysis.analyses import profile, tables
    from stats_desk.analysis.server import description
    from stats_desk.datasets import words_for
    listing = tables(release)
    sizes = sorted(count_tokens(t) for t in release.profiles.values())
    return {"instructions": count_tokens(lead.lead_persona(words_for(release.tables.values()))),
            "profile list": count_tokens(lead.profile_list(listing)),
            "tools": count_tokens(description(release, profile) + json.dumps(plan.Plan.model_json_schema())
                                  + lead.Investigation.ask_analysts.__doc__),
            "two largest profiles": sum(sizes[-2:]), "reply": lead.LEAD_REPLY, "question": QUESTION_ROOM}

# what a description must give (datasets/__init__.py, the instructions, the web page, the release)
NEEDS = ("key", "name", "publisher", "subject", "holds", "value_note", "cannot", "groups_mean", "describes",
         "describes_in", "web", "source", "tables", "indicators", "dimensions", "examples")
NEEDS_SOURCE = ("mcp", "rounding", "required")
NEEDS_WEB = ("survey", "topic", "asks", "questions")
NEEDS_INDICATOR = ("code", "unit", "name", "means", "words")
# every example a tool description, the defaults rule or the lead's instructions takes
EXAMPLES = set(DATASETS["plfs"].examples)


def told(w: Words) -> str:
    """Everything an agent reads that isn't the data, for a desk answering from these datasets:
    the instructions, the tools' descriptions, the plan's schema, the groups' meanings, the
    defaults rule and every example."""
    dims = {f for d in w.datasets for f in d.dimensions}
    return " ".join([lead.lead_persona(w), analyst.analyst_persona(w), lead.Investigation.ask_analysts.__doc__,
                     json.dumps(plan.Plan.model_json_schema()), meanings(words=w), defaults_rule(dims, w.examples),
                     json.dumps(w.examples), *(w.fill(f.__doc__, annual_years=2) for f in ANALYSES)]).lower()


DESKS = {**{key: Words([DATASETS[key]]) for key in KEYS}, "all": WORDS}


@pytest.mark.parametrize("key", KEYS)
def test_its_description_says_everything_read_from_it(key):
    d = DATASETS[key].data
    assert not [k for k in NEEDS if k not in d], key
    assert not [k for k in NEEDS_SOURCE if k not in d["source"]], key
    assert not [k for k in NEEDS_WEB if k not in d["web"]] and d["web"]["questions"], key
    for name, i in d["indicators"].items():
        assert not [k for k in NEEDS_INDICATOR if k not in i], (key, name)
    assert set(d["examples"]) >= EXAMPLES, (key, sorted(EXAMPLES - set(d["examples"])))
    assert d["tables"] and all("columns" in t and "source" in t for t in d["tables"].values()), key


@pytest.mark.parametrize("key", KEYS)
def test_it_loads_beside_the_others(key):
    others = [DATASETS[k] for k in KEYS if k != key]
    Catalog([DATASETS[key], *others])                   # refuses a shared field described two ways


@pytest.mark.parametrize("key", KEYS)
def test_its_source_has_what_every_source_has(key):
    module = source(key)
    assert all(callable(getattr(module, part, None)) for part in ("build", "jobs", "check")), key


@pytest.mark.parametrize("desk", list(DESKS))
def test_every_instruction_and_tool_description_fills(desk):
    text = told(DESKS[desk])                             # a $name or example it lacks raises here
    assert "$" not in re.sub(r"\$\d", "", text), desk


@pytest.mark.parametrize("desk", list(DESKS))
def test_nothing_agents_are_told_answers_a_test_question(desk):
    text = told(DESKS[desk])
    questions = [q["question"] for q in GOLDEN["questions"]]
    questions += [c.get("task") or c.get("question") or "" for kind in ("pick", "analyst") for c in SPANS[kind]]
    leaked = [q for q in questions if q and q.lower() in text]
    terms = [t for key in KEYS for t in LEAK[key]["terms"]]
    named = [t for t in terms if re.search(rf"\b{re.escape(t)}(?:s|es)?\b", text)]
    assert not leaked and not named, (desk, leaked, named)


@pytest.mark.parametrize("key", KEYS)
def test_it_has_terms_kept_out_of_what_agents_are_told(key):
    assert key in LEAK and LEAK[key]["terms"] and LEAK[key]["from"], key


@pytest.mark.parametrize("key", KEYS)
def test_a_slice_of_it_is_built_and_profiled(key, both):
    tables = [t for t in both.tables.values() if CATALOG.dataset_of(t.indicator).key == key]
    assert tables, f"no slice of {key} in the tests' release (tests/conftest.py)"
    for t in tables:
        assert f"{t.indicator.upper()}_{t.freq.name}_{t.periods[-1]}" in both.profiles, (key, t.name)


def test_a_lead_call_fits_with_every_dataset_ticked_on_the_tests_release(both):
    parts = lead_call(both)
    assert sum(parts.values()) <= Limits().per_request, parts


@pytest.mark.skipif(not RELEASE_PATH.exists(), reason="no release built")
def test_a_lead_call_fits_with_every_dataset_ticked_on_the_real_release():
    from stats_desk.analysis.data import Release
    release = Release(RELEASE_PATH)
    try:
        parts = lead_call(release)
    finally:
        release.close()
    assert sum(parts.values()) <= Limits().per_request, parts


@pytest.mark.parametrize("key", KEYS)
def test_it_has_span_cases_of_its_own(key):
    words = re.compile("|".join(DATASETS[key].words.values()), re.I)
    tasks = [c["task"] for c in SPANS["analyst"] if words.search(c["task"])]
    assert len(tasks) >= 2, (key, tasks)
