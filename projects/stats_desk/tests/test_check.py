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

# A lead call must fit Groq's tokens a request (config.Limits.per_request, 8,000): its instructions,
# tools, the list of the profiles of what the question ticked (agents/choosing.py), two profiles
# read at once (each held to lead.PROFILE_READ), its reply allowance and room for the question.
# The list takes the room the rest leaves (lead.list_room): with everything ticked (a tick-box
# reply that can't be read, a question about everything) it names what doesn't fit in one line,
# and when even that can't fit, the datasets are held to what fits, the rest named
# (lead.fit_datasets). What a question normally ticks -- one dataset, one of its groups -- must
# fit whole.
QUESTION_ROOM = lead.QUESTION_ROOM


def tools_text(release) -> str:
    from stats_desk.analysis.analyses import profile
    from stats_desk.analysis.server import description
    # the planning lead's tools as a call carries them; the hand-in form is the brief step's now
    # (when a call carried it uncounted, a lead call came to 8,132 of 8,000)
    return (description(release, profile) + json.dumps(plan.Plan.model_json_schema())
            + lead.Investigation.ask_analysts.__doc__)


def lead_call(release, words=None, left_out=()) -> dict:
    """The tokens of a lead call reading two profiles, for a question ticking `words` (everything
    when None; `left_out` the datasets left out so it fits), and whether its list had to leave
    lines out."""
    from stats_desk.analysis.analyses import tables
    from stats_desk.datasets import words_for
    words = words or words_for(release.tables.values())
    persona, tools, line = lead.lead_persona(words), tools_text(release), lead.left_out_line(left_out)
    listed = lead.profile_list(tables(release), words, lead.list_room(persona, tools, line) - QUESTION_ROOM)
    return {"instructions": count_tokens(persona), "profile list": count_tokens(listed), "tools": count_tokens(tools),
            "left out": count_tokens(line) if line else 0,
            "two profiles": 2 * lead.PROFILE_READ, "reply": lead.LEAD_REPLY, "question": QUESTION_ROOM, "sent margin": lead.SENT_MARGIN,
            "shortened": any(r in listed for r in lead.REST)}


def ticked_sets(release):
    """What questions tick: {name: (words, must the list fit whole, left out)}. One group of a
    dataset (one dataset without groups) is what a question normally ticks; a dataset whole, or
    everything, may need the list shortened, and everything the datasets held to what fits."""
    from stats_desk.analysis.analyses import tables
    from stats_desk.datasets import words_for
    held = words_for(release.tables.values()).datasets
    kept, left = lead.fit_datasets(held, [k for d in held for k in d.indicators], tables(release), tools_text(release))
    out = {"everything": (Words(kept), False, left)}
    for d in held:
        out[d.key] = (Words([d]), len(d.groups) < 2, [])
        for g, group in (d.groups.items() if len(d.groups) > 1 else []):
            out[f"{d.key}: {g}"] = (Words([d], group["indicators"]), True, [])
    return out


def check_lead_calls(release):
    sizes = {n: count_tokens(t) for n, t in release.profiles.items()}
    assert max(sizes.values()) <= lead.PROFILE_READ, max(sizes.items(), key=lambda kv: kv[1])
    for name, (words, whole, left) in ticked_sets(release).items():
        parts = lead_call(release, words, left)
        shortened = parts.pop("shortened")
        assert sum(parts.values()) <= Limits().per_request, (name, parts)
        assert not (whole and shortened), (name, parts)
        assert not (whole and left), (name, left)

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
    return " ".join([lead.lead_persona(w), lead.brief_persona(w), analyst.analyst_persona(w),
                     lead.Investigation.ask_analysts.__doc__,
                     json.dumps(plan.Plan.model_json_schema()), meanings(words=w), defaults_rule(dims, w.examples),
                     json.dumps(w.examples), *(w.fill(f.__doc__, trend_tables="", both_series="") for f in ANALYSES)]).lower()


DESKS = {**{key: Words([DATASETS[key]]) for key in KEYS}, "all": WORDS}


DESCRIPTIONS = Path(__file__).parents[1] / "src" / "stats_desk" / "datasets"


def keys_of(d: dict) -> set:
    """The keys a description uses: its own, its tables', indicators', dimensions', identities'
    and contrasts' (any name: "*"), and its web, source and examples ones."""
    out = set()
    for k, v in d.items():
        out.add(k)
        if k in ("web", "source", "examples"):
            out |= {f"{k}.{x}" for x in v}
        elif k in ("tables", "indicators", "dimensions"):
            out |= {f"{k}.*.{x}" for item in v.values() for x in item}
        elif k in ("identities", "contrasts"):
            out |= {f"{k}[].{x}" for item in v for x in item}
    return out


def test_every_description_in_the_folder_is_a_dataset():
    files = {p.stem for p in DESCRIPTIONS.glob("*.toml") if not p.stem.startswith("_")}
    assert files == set(DATASETS), "add the key to DATASETS (datasets/__init__.py)"


def test_the_template_names_every_key_a_description_uses_and_loads():
    import tomllib

    from stats_desk.datasets import Dataset
    template = tomllib.loads((DESCRIPTIONS / "_template.toml").read_text(encoding="utf-8"))
    Dataset(template)
    used = set().union(*(keys_of(DATASETS[k].data) for k in KEYS))
    assert not used - keys_of(template), sorted(used - keys_of(template))
    assert set(template["examples"]) >= EXAMPLES and not [k for k in NEEDS if k not in template]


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
    found = lambda t, text: re.search(rf"\b{re.escape(t)}(?:s|es)?\b", text)
    # a term a dataset's `holds` lines name in a complete list of a field's categories
    # (leak.json `in_complete_lists`): looked for with those lines taken out, so it is still
    # refused in an example, a meaning, an instruction or any other line
    listed = {t: [h.lower() for key in KEYS if t in LEAK[key].get("in_complete_lists", [])
                  for h in [DATASETS[key].holds, *(g["holds"] for g in DATASETS[key].groups.values())]]
              for t in terms}
    named = [t for t in terms if found(t, text) and found(t, _without(text, listed[t]))]
    assert not leaked and not named, (desk, leaked, named)


def _without(text, lines):
    for line in lines:
        text = text.replace(line, " ")
    return text


def test_a_term_allowed_in_a_complete_list_is_named_there_only():
    # NAS's industries are listed in full in its holds lines; an example naming one is still refused
    text = told(DESKS["nas"])
    assert re.search(r"\belectricity\b", text)
    assert not re.search(r"\belectricity\b", _without(text, [DATASETS["nas"].holds.lower()]))
    # every allowed term is some dataset's answer term (nothing allowed that the check never refused)
    every = {t for key in KEYS for t in LEAK[key]["terms"]}
    assert {t for key in KEYS for t in LEAK[key].get("in_complete_lists", [])} <= every


@pytest.mark.parametrize("key", KEYS)
def test_it_has_terms_kept_out_of_what_agents_are_told(key):
    assert key in LEAK and LEAK[key]["terms"] and LEAK[key]["from"], key


@pytest.mark.parametrize("key", KEYS)
def test_a_slice_of_it_is_built_and_profiled(key, both):
    tables = [t for t in both.tables.values() if CATALOG.dataset_of(t.indicator).key == key]
    assert tables, f"no slice of {key} in the tests' release (tests/conftest.py)"
    for t in tables:
        assert f"{t.indicator.upper()}_{t.freq.name}_{t.periods[-1]}" in both.profiles, (key, t.name)


def test_a_lead_call_fits_whatever_is_ticked_on_the_tests_release(both):
    check_lead_calls(both)


@pytest.mark.skipif(not RELEASE_PATH.exists(), reason="no release built")
def test_a_lead_call_fits_whatever_is_ticked_on_the_real_release():
    from stats_desk.analysis.data import Release
    release = Release(RELEASE_PATH)
    try:
        check_lead_calls(release)
    finally:
        release.close()


def test_a_list_too_long_for_the_call_names_the_rest_and_says_what_fits(both):
    from stats_desk.analysis.analyses import tables
    listing = tables(both)
    whole = lead.profile_list(listing, WORDS)
    assert lead.profile_list(listing, WORDS, room=count_tokens(whole)) == whole      # fits: as it always was
    room = count_tokens(whole) * 3 // 4
    short = lead.profile_list(listing, WORDS, room=room)
    assert count_tokens(short) <= room and lead.SHORTENED in short
    named = [n for n in both.profiles if n in short]
    assert sorted(named) == sorted(both.profiles), "every profile still named"
    full = [line.split(":")[0].removeprefix("- ") for line in short.split("\n") if line.startswith("- ")]
    assert {CATALOG.dataset_of(n.split("_")[0].lower()).key for n in full} == set(KEYS), "each dataset keeps a line"


@pytest.mark.parametrize("key", KEYS)
def test_it_has_span_cases_of_its_own(key):
    words = re.compile("|".join(DATASETS[key].words.values()), re.I)
    tasks = [c["task"] for c in SPANS["analyst"] if words.search(c["task"])]
    assert len(tasks) >= 2, (key, tasks)
