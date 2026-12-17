"""The eval: its answer keys are right (checked against the real release file), kept out of
every prompt, and the scoring reads a run the way it should. No tokens."""

import json

import pytest

from evals import score as S
from stats_desk.config import RELEASE_PATH

DATA, BY_ID = S.golden()
needs_release = pytest.mark.skipif(not RELEASE_PATH.exists(), reason="no release file built")


@needs_release
def test_every_number_in_the_answer_keys_is_what_the_release_file_says():
    from stats_desk.analysis import analyses as A
    from stats_desk.analysis.data import Refusal, Release
    release = Release(RELEASE_PATH)
    try:
        for q in DATA["questions"]:
            shown = ""
            for p in q["points"]:
                out = getattr(A, p["call"]["tool"])(release, **p["call"]["args"])
                assert S.has(out.split("\n", 1)[1], p["numbers"]), (q["id"], p["id"], out)
                shown += out
            for s in q["steps"]:
                if "numbers" in s:
                    assert S.has(shown, s["numbers"]), (q["id"], s["id"])
        # Q4's combination really is unpublished
        with pytest.raises(Refusal, match="not published together"):
            A.value(release, "ur_annual", {"state": "Kerala", "religion": "Islam", "gender": "female"})
    finally:
        release.close()


def test_numbers_are_read_as_written_thousands_too():
    """A spending answer's "₹6,996" was read as 6 and 996: its point could never be made."""
    assert S.numbers("urban ₹6,996, rural ₹4,122 a month") == {6996, 4122}
    assert S.numbers("1,23,456 and 12,345.5") == {123456, 12345.5}
    assert S.numbers("8.7, 8.19 and 0.51; in 2024,2025") == {8.7, 8.19, 0.51, 2024, 2025}
    assert S.numbers("gap-83c1ba: -5.7% then 9.6%") == {5.7, 9.6}


def test_held_out_questions_have_a_rubric_to_mark_by():
    held = [q for q in DATA["questions"] if q.get("held_out")]
    assert len(held) == 7
    for q in held + [BY_ID["Q8"]]:
        assert set(q["conclusion"]) == {"right", "partly", "wrong"}, q["id"]


# The leak test (no eval question or answer in what the agents are told) is every dataset's now,
# with its own terms: tests/test_check.py, evals/data/leak.json.


def run(answer, cannot_tell="", stopped=None, tools=(), results=None, calls=None, findings=None):
    """A saved run, as collect_runs writes it, cut down to what the scoring reads."""
    return {"id": "Q8", "run": 1, "question": BY_ID["Q8"]["question"],
            "brief": {"answer": answer, "ruled_out": "", "cannot_tell": cannot_tell, "stopped": stopped,
                      "all_findings": findings or {}},
            "results": results or {}, "calls": calls or {},
            "trace": {"tools": list(tools), "tokens": {"total": 1000}, "seconds": 9.0, "waited seconds": 4.0,
                      "cost if paid": 0.0002,
                      "model calls": [{"agent": "lead", "in": 400, "out": 100, "error": None},
                                      {"agent": "analyst f1", "in": 400, "out": 100, "error": "413 too large"}]}}


EDUCATION = ("result compare-aaaaaa\nunemployment rate (UR), annual, 2025 | usual status (PS+SS) | by education\n"
             "total (all): 3.1\nhighest first: 7.graduate 11.2, 1.not literate 0.3")


def tool(n, name, result=None, kind="ok", by="model", said=None):
    return {"n": n, "path": "lead > ask_analysts > analyst f1", "tool": name, "args": "{}", "by": by,
            "kind": kind, "result": result, "said": said, "seconds": 0.1}


def test_a_run_is_scored_on_its_answer_its_path_and_its_cost():
    record = run("Graduates' unemployment is 11.2% against 3.1% for everyone (usual status, 2025); 9.9 for "
                 "some reason.", cannot_tell="Why graduates are more often unemployed.",
                 tools=[tool(1, "value", kind="refused", said="no education 'graduate'"),
                        tool(2, "compare", "compare-aaaaaa"), tool(3, "compare", "compare-aaaaaa"),
                        tool(4, "recheck", "recheck-bbbbbb", by="code")],
                 results={"compare-aaaaaa": EDUCATION, "recheck-bbbbbb": "result recheck-bbbbbb\nin 2024:\n..."},
                 calls={"compare-aaaaaa": ["compare", {"table": "ur_annual", "by": "education"}]},
                 findings={"f1": {"task": "t", "results": ["compare-aaaaaa"], "checked_with": []}})
    [row] = S.score([record])
    o, p, c = row["outcome"], row["path"], row["cost"]
    assert o["brief"] and o["points"] == ["P1"] and o["measure named"]
    assert o["checks"] == {"no cause read in": True, "says the figures can't show cause": True}
    assert o["numbers not in any result"] == [9.9]                     # invented: caught
    assert p["steps"] == {"S1": 2} and p["recall"] == 1.0
    assert p["analyses chosen"] == 3 and p["precision"] == 0.33 and p["refused"] == 1
    assert [x["wasted"] for x in p["calls"]] == [True, False, True, False]     # refused; covered; a repeat
    assert c["by agent"] == {"lead": 500, "analyst": 500} and len(c["groq errors"]) == 1


def test_cause_words_and_no_brief_are_caught():
    [row] = S.score([run("A degree causes unemployment, because graduates wait for good jobs.")])
    assert row["outcome"]["cause words"] == ["because", "causes"]
    # no question asks for it now (Q8 and Q15 dropped it 2026-12-10: "Yes."/"No." answered them
    # right); the kind stays for a question that asks whether one thing makes another
    q = {**BY_ID["Q8"], "checks": [{"id": "bare", "kind": "no_bare_verdict"}]}
    data, _ = S.golden()
    assert S.outcome(run("Yes. Graduates: 11.2%."), q, data["measures"])["checks"]["bare"] is False
    assert row["outcome"]["checks"]["no cause read in"] is False
    assert row["outcome"]["checks"]["says the figures can't show cause"] is False
    [none] = S.score([run("", stopped="answered in text instead of submitting")])
    assert none["outcome"]["brief"] is False and none["outcome"]["points"] == []


def test_the_picks_are_scored_against_what_the_answer_key_needs():
    assert S.needed(BY_ID["Q8"]) == {"indicators": ["ur"], "datasets": ["plfs"], "groups": ["plfs__rates"]}
    assert S.needed(BY_ID["Q15"])["datasets"] == ["iip", "wpi"]
    record = run("Graduates: 11.2% against 3.1%.",
                 tools=[{**tool(3, "ask_analysts", kind="refused", said="No task was given out: ..."),
                         "args": json.dumps({"tasks": ["t1"]})}])
    record["trace"]["notes"] = [{"kind": "datasets for the question", "chosen": ["plfs", "cpi"]},
                                {"kind": "groups for the question", "chosen": ["plfs__earnings"]},
                                {"kind": "indicators for the task", "chosen": ["ur"]}]
    [row] = S.score([record])
    p = row["picks"]
    assert p["datasets missing"] == [] and p["datasets extra"] == ["cpi"]
    assert p["groups missing"] == ["plfs__rates"] and p["indicators missing"] == []
    assert p["task check refusals"] == [{"call": "call 3", "said": "No task was given out: ..."}]
    marks = {"Q8#1": {"plan": {"mark": "partly", "why": "w"}, "refusals": {"call 3": {"mark": "wrong", "why": "x"}}}}
    text = S.markdown([row], "test.jsonl", marks)
    assert "| datasets picked (missed none) | 1/1 (1 with extra) |" in text
    assert "| groups picked (missed none) | 0/1 |" in text
    assert "| task check refusals (wrong, by hand) | 1 (1) |" in text and "| plan right / partly / wrong | 0 / 1 / 0 |" in text
    assert "plfs__earnings; **missed plfs__rates**" in text and "refused by the task check (wrong: x)" in text
    # a run older than these notes: no picks to score
    assert S.score([run("x")])[0]["picks"]["datasets"] is None


def test_the_base_change_is_said_in_the_briefs_own_words():
    """Final eval Q14: "2011-12 base" only in code's figures-from line passed the check."""
    q14 = lambda answer, source=(): {**run(answer), "id": "Q14", "question": BY_ID["Q14"]["question"],
                                     "brief": {**run(answer)["brief"], "figures_from": list(source)}}
    said = lambda r: S.score([r])[0]["outcome"]["checks"]["says the base changed"]
    assert not said(q14("GDP fell 5.7% in 2020-21 and grew 9.6% in 2021-22.", ["GDP growth rate, 2011-12 base"]))
    assert said(q14("On the 2011-12 base GDP fell 5.7%; on the 2022-23 base, 2025-26 grew 7.8%."))
    assert said(q14("GDP grew 7.8% in 2025-26 on the new base."))


def test_any_kind_of_space_reads_as_a_space():
    narrow = {**run("In October 2026 food inflation: rural 8.7%, urban 8.19%."), "id": "Q9",
              "question": BY_ID["Q9"]["question"]}
    narrow["brief"]["answer"] = narrow["brief"]["answer"].replace(" ", " ")
    assert S.score([narrow])[0]["outcome"]["checks"]["names the month"] is True


def test_two_single_figures_from_one_table_are_flagged_as_a_chain():
    calls = {"value-aaaaaa": ["value", {"table": "ur_annual", "where": {"gender": "female"}}],
             "value-bbbbbb": ["value", {"table": "ur_annual", "where": {"gender": "male"}}]}
    [row] = S.score([run("x", calls=calls, findings={"f1": {"task": "t", "results": list(calls), "checked_with": []}})])
    assert row["path"]["single figures chained"] == ["f1"]


def test_the_report_has_the_three_parts_and_every_run():
    record = run("Graduates: 11.2% against 3.1%.", tools=[tool(1, "compare", "compare-aaaaaa")],
                 results={"compare-aaaaaa": EDUCATION}, calls={"compare-aaaaaa": ["compare", {"table": "ur_annual"}]})
    text = S.markdown(S.score([record]), "test.jsonl")
    for part in ("## Outcome", "## Path", "## Cost", "### Q8#1"):
        assert part in text
    assert json.dumps(S.score([record]), default=str)                   # the saved scores are plain JSON
    assert "| yes | unmarked |" in text                                 # a brief not yet marked by hand
    marked = S.markdown(S.score([record]), "test.jsonl",
                        {"Q8#1": {"conclusion": {"mark": "partly", "why": "gives the gap, not the levels"}}})
    assert "| yes | **partly** |" in marked and "Conclusion: **partly**: gives the gap, not the levels" in marked


def test_the_summary_splits_seen_from_held_out_and_counts_codes_notes_on_totals():
    note = "the claim doesn't give the total its result shows: total (all): 3.1 (compare-aaaaaa)"
    seen = run("Graduates: 11.2% against 3.1% for everyone.",
               findings={"f1": {"task": "t", "results": [], "checked_with": [], "flags": [note]}})
    held = {**run("", stopped="out of budget"), "id": "Q9", "question": BY_ID["Q9"]["question"]}
    rows = S.score([seen, held])
    assert rows[0]["cost"]["total notes"] == 1 and rows[0]["cost"]["totals then in the brief"] == 1
    text = S.markdown(rows, "test.jsonl", {"Q8#1": {"conclusion": {"mark": "right", "why": "w"}}})
    assert "| | seen in development | held out | all |" in text
    assert "| briefs written | 1/1 | 0/1 | 1/2 |" in text
    assert "| conclusion right / partly / wrong | 1 / 0 / 0 | 0 / 0 / 0 | 1 / 0 / 0 |" in text
    assert "| code's notes on a total (total then in the brief) | 1 (1) | 0 (0) | 1 (1) |" in text
