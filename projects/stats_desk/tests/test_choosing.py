"""Which datasets a question needs: a list of the datasets, read by a small call before the lead
starts, the model writing back the keys of those it ticks; the lead is told of the ticked ones
only. A scripted model: no tokens."""

from stubs import call, say

from stats_desk.agents.choosing import datasets_for, keys
from stats_desk.agents.lead import Investigation, lead_persona, profile_list
from stats_desk.analysis.client import connect
from stats_desk.analysis.server import create
from stats_desk.datasets import DATASETS

BOTH = [DATASETS["plfs"], DATASETS["cpi"]]


async def test_the_reply_is_the_keys_ticked_and_those_are_kept(model):
    model.steps += [call("datasets", ticked=["cpi"]), call("datasets", ticked=["cpi", "plfs"])]
    assert [d.key for d in await datasets_for("Is inflation rising?", BOTH)] == ["cpi"]
    # a question about one can tick the other too, for a cause or link to check (kept in list order)
    assert [d.key for d in await datasets_for("Is unemployment rising because of prices?", BOTH)] == ["plfs", "cpi"]
    tool = model.requests[0]["tools"][0]["function"]
    # one list of keys, never a property per box (with ~50 boxes the model wrote nothing at all);
    # what each is, a line each in the message
    assert keys(model.requests[0]["tools"][0]) == ["plfs", "cpi"] and list(tool["parameters"]["properties"]) == ["ticked"]
    assert "boxes" not in tool
    sent = model.requests[0]["messages"][1]["content"]
    assert sent.startswith("Question: Is inflation rising?\n\nThe datasets (key: what it is):\n- plfs: PLFS: ")
    assert "\n- cpi: CPI: India's official consumer prices; " in sent
    assert "cause, effect or link" in model.requests[0]["messages"][0]["content"]
    # a reply in the first form, a true or false per box, is still read
    model.steps += [call("datasets", plfs=False, cpi=True)]
    assert [d.key for d in await datasets_for("Is inflation rising?", BOTH)] == ["cpi"]


async def test_a_misread_never_hides_a_dataset(model):
    model.steps += [call("datasets", ticked=[]), say("both, I think"), call("datasets", cpi="yes"),
                    call("datasets", ticked="cpi")]
    for _ in range(4):                    # none ticked; prose; a box not true or false; no list
        assert await datasets_for("What about jobs and prices?", BOTH) == BOTH


async def test_one_dataset_needs_no_call(model):
    assert await datasets_for("Is unemployment rising?", [DATASETS["plfs"]]) == [DATASETS["plfs"]]
    assert model.requests == []


async def test_an_analyst_sees_every_table_of_a_ticked_dataset_its_task_names_no_indicator_of(releases_path):
    """A task's words name indicators from lists; one named in other words was hidden. With the
    question's datasets, every table of one the task names none of is shown, and none of another."""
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
    # only the ticked datasets' tables, whatever else the task's words name
    assert "ur_annual" not in shown("Is unemployment linked to inflation?", [DATASETS["cpi"]])


async def test_a_tasks_indicators_are_ticked_and_one_on_another_base_comes_with_its_own(model):
    from stats_desk.agents.choosing import TASK_INSTRUCTIONS, indicators_for
    model.steps += [call("indicators", lfpr=False, wpr=True, ur=True, conditions=False, salary=False, casualwage=False,
                         selfemployed=False, byindustry=False, bystatus=False, byenterprise=False, bysize=False,
                         bysection=False, byoccupation=False, inflation=True, priceindex=False)]
    got = await indicators_for("Compare unemployment with how many people have jobs, and with food prices", BOTH)
    assert got == {"wpr", "ur", "inflation", "inflation2012"}
    # a choice per indicator, labelled with its dataset, name, meaning and breakdowns; none for one
    # on another base
    assert keys(model.requests[0]["tools"][0]) == [
        "lfpr", "wpr", "ur", "conditions", "salary", "casualwage", "selfemployed", "byindustry",
        "bystatus", "byenterprise", "bysize", "bysection", "byoccupation", "inflation", "priceindex"]
    assert ("\n- wpr: PLFS: worker population ratio (WPR): the % of the population who are employed; by states, "
            "gender, sector, age, education, religion, social\n" in model.requests[0]["messages"][1]["content"])
    assert model.requests[0]["messages"][0]["content"] == TASK_INSTRUCTIONS


async def test_a_task_whose_boxes_cant_be_read_goes_by_its_words(model):
    from stats_desk.agents.choosing import indicators_for
    model.steps += [call("indicators", ticked=[]), say("unemployment")]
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

    async def analyst(analyses, fid, task, tables_text, transcript=None, question=None, asked=None):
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


def grouped_plfs():
    """PLFS's rates in two made-up groups of indicators (the tests' release holds the rates)."""
    import copy

    from stats_desk.datasets import Dataset
    data = copy.deepcopy(DATASETS["plfs"].data)
    data["indicators"] = {k: i for k, i in data["indicators"].items() if k in ("lfpr", "wpr", "ur")}
    data["groups"] = {"participation": {"name": "participation", "holds": "who is in the labour force or working"},
                      "unemployment": {"name": "unemployment", "holds": "who is seeking work and has none"}}
    for k, i in data["indicators"].items():
        i["group"] = "unemployment" if k == "ur" else "participation"
    return Dataset(data)


async def test_a_dataset_of_one_group_needs_no_second_call(model):
    from stats_desk.agents.choosing import groups_for
    assert await groups_for("Is inflation rising?", [DATASETS["cpi"]]) == list(DATASETS["cpi"].indicators)
    assert model.requests == []
    assert list(DATASETS["cpi"].groups) == ["cpi"]            # no [groups]: the dataset is its one group
    # PLFS's own: its rates, and its earnings
    assert {g: x["indicators"] for g, x in DATASETS["plfs"].groups.items()} == {
        "rates": ["lfpr", "wpr", "ur"], "earnings": ["salary", "casualwage", "selfemployed"], "conditions": ["conditions"],
        "work": ["byindustry", "bystatus", "byenterprise", "bysize", "bysection", "byoccupation"]}


async def test_inside_a_dataset_of_several_groups_the_question_ticks_groups(model):
    from stats_desk.agents.choosing import GROUP_INSTRUCTIONS, groups_for
    plfs = grouped_plfs()
    model.steps += [call("groups", ticked=["plfs__unemployment"]), call("groups", ticked=[]), say("unemployment")]
    # CPI, of one group, comes whole without a box
    assert await groups_for("Is unemployment rising with prices?", [plfs, DATASETS["cpi"]]) == ["ur", *DATASETS["cpi"].indicators]
    assert keys(model.requests[0]["tools"][0]) == ["plfs__participation", "plfs__unemployment"]
    assert "\n- plfs__unemployment: PLFS: unemployment: who is seeking work and has none" in model.requests[0]["messages"][1]["content"]
    assert model.requests[0]["messages"][0]["content"] == GROUP_INSTRUCTIONS
    for _ in range(2):                    # none ticked; a reply in prose: every group
        assert await groups_for("And jobs?", [plfs]) == ["lfpr", "wpr", "ur"]


def test_a_description_with_groups_puts_every_indicator_in_one():
    import pytest

    from stats_desk.datasets import Dataset
    data = grouped_plfs().data
    data["indicators"]["ur"]["group"] = "jobless"
    with pytest.raises(ValueError, match="names no group"):
        Dataset(data)
    data["indicators"]["ur"]["group"] = "participation"
    with pytest.raises(ValueError, match="groups with no indicator"):
        Dataset(data)


async def test_the_lead_and_analysts_see_the_ticked_groups_only(model, releases_path, monkeypatch):
    from stats_desk.agents import lead
    from stats_desk.agents.analyst import TABLE_LINE, tables_for
    from stats_desk.datasets import Words
    plfs = grouped_plfs()
    monkeypatch.setattr(lead, "words_for", lambda tables: Words([plfs, DATASETS["cpi"]]))
    model.steps += [call("datasets", plfs=True, cpi=False),
                    call("groups", plfs__participation=True, plfs__unemployment=False)]
    async with connect(server=create(releases_path)) as analyses:
        run = Investigation(analyses, "Where are women least likely to be in the labour force?")
        run.tables = await analyses.call("tables")
        await run.choose_datasets()
        told = profile_list(run.tables, run.words)
        assert run.words.indicators == ["lfpr", "wpr"]
        assert "WPR_annual_2025" in told and "UR_annual_2025" not in told and "INFLATION" not in told
        # a task's boxes: the ticked groups' indicators only
        model.steps.append(call("indicators", ticked=["wpr"]))
        assert await run.task_indicators("How many women are in work, by state?") == {"wpr"}
        assert keys(model.requests[-1]["tools"][0]) == ["lfpr", "wpr"]
    # an unread task reply: the ticked groups' tables, not every table of the dataset
    shown = {m[1] for line in tables_for(run.tables, "By state, for women", run.words.datasets, None,
                                         run.words.indicators).split("\n") if (m := TABLE_LINE.match(line))}
    assert shown == {"wpr"}                 # the test release has wpr and ur annual; ur's group unticked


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
