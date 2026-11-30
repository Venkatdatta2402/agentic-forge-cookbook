"""Which datasets a question needs: one tick-box per dataset, read by a small call before the lead
starts; the lead is told of the ticked ones only. A scripted model: no tokens."""

from stubs import call, say

from stats_desk.agents.choosing import datasets_for
from stats_desk.agents.lead import Investigation, lead_persona, profile_list
from stats_desk.analysis.client import connect
from stats_desk.analysis.server import create
from stats_desk.datasets import DATASETS

BOTH = [DATASETS["plfs"], DATASETS["cpi"]]


async def test_the_reply_is_a_box_per_dataset_and_the_ticked_ones_are_kept(model):
    model.steps += [call("datasets", plfs=False, cpi=True), call("datasets", plfs=True, cpi=True)]
    assert [d.key for d in await datasets_for("Is inflation rising?", BOTH)] == ["cpi"]
    # a question about one can tick the other too, for a cause or link to check
    assert [d.key for d in await datasets_for("Is unemployment rising because of prices?", BOTH)] == ["plfs", "cpi"]
    boxes = model.requests[0]["tools"][0]["function"]["parameters"]
    assert boxes["required"] == ["plfs", "cpi"] and all(b["type"] == "boolean" for b in boxes["properties"].values())
    assert boxes["properties"]["cpi"]["description"].startswith("CPI: India's official consumer prices; ")
    assert "cause, effect or link" in model.requests[0]["messages"][0]["content"]


async def test_a_misread_never_hides_a_dataset(model):
    model.steps += [call("datasets", plfs=False, cpi=False), say("both, I think"), call("datasets", cpi="yes")]
    for _ in range(3):                    # none ticked; a reply in prose; a box not true or false
        assert await datasets_for("What about jobs and prices?", BOTH) == BOTH


async def test_one_dataset_needs_no_call(model):
    assert await datasets_for("Is unemployment rising?", [DATASETS["plfs"]]) == [DATASETS["plfs"]]
    assert model.requests == []


async def test_an_analyst_sees_every_table_of_a_ticked_dataset_its_task_names_no_indicator_of(releases_path):
    """A task's words name indicators from lists; one named in other words was hidden. With the
    question's datasets, every table of one the task names none of is shown."""
    from stats_desk.agents.analyst import TABLE_LINE, tables_for
    async with connect(server=create(releases_path)) as analyses:
        listing = await analyses.call("tables")

    def shown(task, datasets=None):
        return {f"{m[1]}_{m[2]}" for line in tables_for(listing, task, datasets).split("\n")
                if (m := TABLE_LINE.match(line))}

    cpi = {"inflation_monthly", "priceindex_monthly", "inflation2012_monthly", "priceindex2012_monthly"}
    for task in ("Compare unemployment with food prices across states in 2025",
                 "Which states had the fastest rise in prices, and how many people there are in work?"):
        assert not shown(task) & cpi                      # the words alone hid prices
        assert shown(task, BOTH) >= cpi                    # ticked, none of CPI's named: every CPI table
    jobless = "Did the jobless rate move with price inflation in 2026?"
    assert "ur_annual" not in shown(jobless) and "ur_annual" in shown(jobless, BOTH)
    # a one-dataset question costs nothing more: only what the task names
    assert shown("How did unemployment change since 2024?", [DATASETS["plfs"]]) == {"ur_annual", "ur_monthly"}
    # what the task names counts even outside the ticked datasets
    assert "ur_annual" in shown("Is unemployment linked to inflation?", [DATASETS["cpi"]])


async def test_a_tasks_indicators_are_ticked_and_one_on_another_base_comes_with_its_own(model):
    from stats_desk.agents.choosing import TASK_INSTRUCTIONS, indicators_for
    model.steps += [call("indicators", lfpr=False, wpr=True, ur=True, inflation=True, priceindex=False)]
    got = await indicators_for("Compare unemployment with how many people have jobs, and with food prices", BOTH)
    assert got == {"wpr", "ur", "inflation", "inflation2012"}
    boxes = model.requests[0]["tools"][0]["function"]["parameters"]
    # a box per indicator, labelled with its dataset and name; none for one on another base
    assert boxes["required"] == ["lfpr", "wpr", "ur", "inflation", "priceindex"]
    assert boxes["properties"]["wpr"]["description"] == ("PLFS: worker population ratio (WPR): "
                                                         "the % of the population who are employed")
    assert model.requests[0]["messages"][0]["content"] == TASK_INSTRUCTIONS


async def test_a_task_whose_boxes_cant_be_read_goes_by_its_words(model):
    from stats_desk.agents.choosing import indicators_for
    model.steps += [call("indicators", lfpr=False, wpr=False, ur=False), say("unemployment")]
    for _ in range(2):                    # none ticked; a reply in prose
        assert await indicators_for("How did unemployment change?", [DATASETS["plfs"]]) is None


async def test_a_task_naming_an_indicator_in_other_words_gets_its_tables(model, releases_path, monkeypatch):
    """The words lists found "unemployment" and hid the worker ratio, said as "people who have
    jobs"; the task's boxes, ticked, show both to the analyst."""
    from stats_desk.agents import lead
    from stats_desk.agents.analyst import TABLE_LINE
    seen = {}

    class Seen(Exception):
        pass

    async def analyst(analyses, fid, task, tables_text, transcript=None):
        seen[task] = {f"{m[1]}_{m[2]}" for line in tables_text.split("\n") if (m := TABLE_LINE.match(line))}
        raise Seen
    monkeypatch.setattr(lead, "run_analyst", analyst)
    task = "Compare unemployment by state in 2025 with the share of people who have jobs"
    async with connect(server=create(releases_path)) as analyses:
        run = Investigation(analyses, "Do states with more unemployment have fewer people in work?")
        run.tables = await analyses.call("tables")
        run.usage = type("Usage", (), {"total": 0})()
        for ticks in ({"lfpr": False, "wpr": False, "ur": False}, {"lfpr": False, "wpr": True, "ur": True}):
            boxes = {**dict.fromkeys(("inflation", "priceindex"), False), **ticks}
            model.steps.append(call("indicators", **boxes))
            run.findings.clear()
            try:
                await run.ask_analysts("one task", [task])
            except Seen:
                pass
            shown = seen.pop(task)
            if ticks["wpr"]:
                assert {"ur_annual", "wpr_annual"} <= shown and "lfpr_annual" not in shown
            else:
                assert "ur_annual" in shown and "wpr_annual" not in shown        # the words alone: hidden


async def test_the_lead_is_told_of_the_ticked_datasets_only(model, releases_path):
    model.steps += [call("datasets", plfs=False, cpi=True)]
    async with connect(server=create(releases_path)) as analyses:
        run = Investigation(analyses, "Is inflation rising?")
        run.tables = await analyses.call("tables")
        everything = profile_list(run.tables)
        await run.choose_datasets()
        told = profile_list(run.tables, run.words)
    assert [d.key for d in run.words.datasets] == ["cpi"]
    assert "UR_annual_2025" in everything and "UR_annual_2025" not in told and "INFLATION_monthly" in told
    assert "towns and cities" not in told.split("what the groups mean: ")[1]      # PLFS's meanings gone
    assert "PLFS" not in lead_persona(run.words) and "CPI" in lead_persona(run.words)
    assert len(told) < len(everything)
