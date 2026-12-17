"""The lead, and one investigation from question to brief.

The lead directs; it never runs an analysis (chapter 6's supervisor with agents as tools). It
works in two steps, each its own conversation:

  planning   it reads the profiles that bear on the question, forms hypotheses, and gives them
             to analysts with `ask_analysts`, which runs one analyst per task at the same time.
             Each finding gets code's checks (checks.py: reruns in the other period and on the
             other measure, warnings); the lead reads its claim and warnings and decides: more
             tasks, or done (`ask_analysts` with no tasks).
  the brief  one small conversation: the question, the plan, every finding in full (figures,
             reruns, warnings), and the brief's instructions; it must hand in the brief, whose
             numbers are checked like everyone else's (`write_brief`).

Split on 2026-12-08: 7 of 39 eval questions had ended with no brief, each stopped by another rule
(an error repeated, an answer written as text, a call repeated, the budget spent on replies Groq
rejected, ~1 call in 8), 4 of them with every finding in hand. A question with findings now
always ends with a brief: when the brief step can't hand one in either, code writes it from the
findings' claims (`code_brief`), marked as code's.

What the planning lead is shown, call by call:
  first      the question and the list of profiles, each with the table it comes from
  then       the profiles it asked for
  once findings arrive   the profiles cut to two lines each (they were needed to form the
             hypotheses, not after: on live run 3 six profiles rode along in every call, 26k
             tokens of a 49k question); each finding as the analyst's claim and code's warnings
  at a follow-up         also the earlier question, from its record (follow_up_context): its
             brief, and its findings as e1, e2... with their figures, citable like its own

Everything lives in the question's record (record.py): tasks, findings, results, each agent's
messages, the brief. It is what is saved, after each finding and at the end.

Limits, in code: at most MAX_ANALYSTS tasks, and a token budget for the whole question. The
planning lead's runtime counts every token spent under it, its analysts' included (the meter
follows the task); BRIEF_RESERVE of the question's budget is kept for the brief step, and
`ask_analysts` gives out only the tasks the rest can pay for.
"""

import asyncio
import itertools
import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

from .. import config
from ..analysis.analyses import NOTE
from ..analysis import periods
from ..analysis.data import MEASURES, TOTAL, value_list
from ..analysis.periods import ANNUAL, FREQUENCIES
from ..analysis.periods import NAMES as FREQUENCY_NAMES
from ..core import events, llm, meter, trace
from ..core.tools import Registry, Tool, ToolError
from ..datasets import CATALOG, WORDS, Words, words_for
from . import plan
from .agent import FORM, Agent, Stopped, answer, form_tool, work
from .analyst import BUDGET as ANALYST_BUDGET
from ..analysis.client import AGE, NUMBER, RESULT_ID
from .analyst import (INDICATORS, JOIN_NOTE, SAYS_JOIN, TOTAL_NOTE, Finding, check_numbers, compact, named_indicators,
                      run_analyst, tables_for, unsaid_totals, ways_to_say)
from .checks import check, outliers_in
from .choosing import datasets_for, groups_for, indicators_for, named_by_words
from .grouping import groups_in
from .record import Record, now

# a brief saying something isn't published (matched on plain()), and the server's refusals that say so
# only words that say MoSPI doesn't publish something (eval: "the figures do not provide the
# reasons why", an honest cannot_tell, was read as such a claim, and the brief refused)
UNPUBLISHED = re.compile(r"\b(?:not|never) (?:been )?published\b|\bunpublished\b"
                         r"|\b(?:isn't|aren't|wasn't|weren't|is not|are not|was not|were not) published\b"
                         r"|\b(?:doesn't|does not|don't|do not|didn't|did not) publish\b|\bno published\b")
# not "published only for <another age group or measure>": that says it IS published, for that
# (eval: taken as evidence, it let "MoSPI doesn't publish unemployment by education" through)
# relate's "X has no states" (or items, months...): the points' names the descriptions give
_POINTS = "|".join(sorted({re.escape(d["plural"]) for d in CATALOG.dimensions.values() if d.get("plural")}))
PUBLISHED_REFUSAL = re.compile(rf"not published|nothing published|has no (?:field|period|{_POINTS})|no \w+ '")
DEFINITION_WORDS = ("by definition", "built in", "computed from", "mechanical", "by construction", "follows from")
# periods not published, as series, trend and average list them ("not published, left out: ...")
PERIOD = "|".join(f.shape for f in FREQUENCIES)
SKIPPED = re.compile(rf"not published(?:, left out)?: ((?:(?:{PERIOD})(?:, )?)+)")
SKIPPED_ONE = re.compile(rf"\b(?:{PERIOD})\b")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")


def month_name(period: str, freq=None) -> str:
    """"2026-03" -> "march 2026", as plain() reads a brief; a quarter "q3 2025"; a year as it is.
    `freq`: the frequency of the table it comes from, when known ("2011-12" is a month and a
    split year); otherwise read from its shape."""
    freq = freq or periods.of(period)
    if freq is periods.MONTHLY:
        return f"{MONTHS[int(period[5:7]) - 1]} {period[:4]}"
    return f"q{period[-1]} {period[:4]}" if freq is periods.QUARTERLY else period


# words that say a figure is shaky, for a brief naming a state set apart as an outlier
OUTLIER_WORDS = ("outlier", "small sample", "unreliable", "caution", "noisy", "small number")   # matched on plain()
REWRITES = 2       # small repair calls per hand-in before the problem goes back to the lead

REWRITE = ("You correct a brief so that it passes a check. Change only what the check asks, adding only the "
           "words the fix needs: no explanations or definitions of your own. Keep every number, the ids in "
           f"findings and set_aside and every claim as they are, and add no number but those the check gives. Reply by calling `{FORM}` with the corrected brief, "
           "all fields.")


def plain(text):
    """Text as the checks read it: "usual‑status" (a non-breaking hyphen) and "PS + SS" as "usual
    status" and "ps+ss", the forms gpt-oss writes the measure in."""
    text = (text or "").lower().replace("‑", " ").replace("‐", " ").replace("-", " ").replace(" ", " ")
    # every kind of space as one (eval: "Andaman &" + a narrow no-break space +
    # "Nicobar" slipped past the outlier check); \s takes the narrow and no-break spaces too
    text = re.sub(r"\s+", " ", text).replace("’", "'")              # and a curly apostrophe as '
    return re.sub(r"\s*\+\s*", "+", text)


class Rewrite(ToolError):
    """A problem with a brief that its own words can fix, without the findings: fixed by a small
    repair call before it would ever go back to the lead.

    `may_move`: ids the repair may take out of `findings`; any other id it drops is put back.
    `only_unused`: the brief's one fault is a finding, result or noted total it leaves out, so it
    is kept if the repairs fail."""

    def __init__(self, message, may_move=(), only_unused=False):
        super().__init__(message)
        self.may_move, self.only_unused = set(may_move), only_unused

LEAD_REPLY = 500           # tokens a lead call may write, reasoning included (tests/test_check.py budgets it):
                           # its longest reply in 310 calls was 548 (2026-12-08); at 1,500 its list of
                           # profiles had ~850 tokens left. A try that gives nothing usable goes up to
LEAD_MORE = (1000, 1500)   # these, in turn, as far as the call has room (user: 1,500 only as a last resort)
PROFILE_READ = 1_700       # tokens a profile may take; the lead reads two at once (tests/test_check.py holds
                           # every profile to it; the largest, CPI's price index, was 1,628 on 2026-12-01)
MAX_ANALYSTS = 4
FIRST_ROUND = 3            # tasks in the first ask_analysts call: a live run spent all 4 at
                           # once, three failed, and nothing was left to give them out again
QUESTION_BUDGET = 60_000
TASK_RESERVE = ANALYST_BUDGET   # an analyst's budget; code's checks spend no tokens
BRIEF_RESERVE = 5_000      # kept for the brief step (write_brief), ~2k a try: a refused brief can be handed
                           # in again. 12k (two whole lead calls) left eval Q1's third task unpaid (2026-12-09)
BRIEF_REPLY, BRIEF_MORE = 800, (1200, 1600)    # a brief's reply allowance, reasoning included, and its retries'
DONE = "Planning is done: the brief is written next, from the findings."

ACROSS, ACROSS_PLURAL = CATALOG.across, CATALOG.across_plural


def lead_persona(w: Words) -> str:
    """The lead's instructions, in the words of the datasets the desk answers from (datasets.Words):
    PLFS alone reads as it always did."""
    return f"""You are the lead analyst at a desk that answers questions about {w.about}.

You direct; you never run analyses yourself, and the brief is written after you, from the findings. Every reply is a tool call: profile or ask_analysts. Never reply in prose.
1. Read the profiles that bear on the question; a profile's name starts with its table's. Ask for all of them in one profile call. A profile says what code found striking in its table's latest release.
2. From them, pick what bears on the question and turn it into 2-3 hypotheses: possible answers the figures can test. A profile only points: every number in the answer must come from an analyst's finding, even when a profile seems to answer the question.
3. Give the hypotheses to analysts with ask_analysts, all in one call, one task each. Say what to find out, not how: the analyst chooses the analysis, and doesn't see the profiles, so name every group exactly as the profiles write it. Ask only for combinations the list of profiles says are published together; when the question's groups are not, ask for the nearest ones that are, each on its own, and say in the brief that the combination itself isn't published: the nearest figures stand in for it, they don't answer it. Never piece a combination together from two published ones.
   Analysts can:
   - look up figures; rank the groups of a field; take the gap between groups and whether it widened or narrowed since a year (or a month) earlier
   - over time: the change since the previous year or month; the months described (peaks, dips, streaks); an average over a stretch of months; whether it is rising, falling or has no clear trend
   - whether two figures go together: across {w.across_plural}, across the groups of any field with 10 or more, or over time; and find which split shows the biggest differences
   - do each of these for any groups a task names: every group of a field (e.g. {w.examples['every_group']}), a few of one field (e.g. {w.examples['few_groups']}), or groups that differ in more than one way (e.g. {w.examples['differ_groups']}), always with the total
   They cannot: average across groups, {w.cannot}, test statistical significance, or give a combination {w.publisher} doesn't publish.
4. Each finding comes back as the analyst's claim and code's warnings; its figures go to the brief. Go on with your plan: give the later tasks as the findings now make them look, drop the ones they make unnecessary, and add one only if something that matters for the answer is still open (could an overall figure hide the opposite pattern within its groups; are the groups compared alike in all but one way). A task that came back empty can be given again. At most {MAX_ANALYSTS} tasks in all.
5. When the findings answer the question, or more tasks are unlikely to change the answer, call ask_analysts with no tasks: the brief is then written from the findings. If the figures can't settle the question, the brief says so."""


def brief_persona(w: Words) -> str:
    """The brief step's instructions (Investigation.write_brief): what the planning lead's used
    to say at its step 4's judging and step 5, read once, by the call that writes the brief."""
    return f"""You write the brief that answers a question about {w.about}, from the findings analysts handed in. You see the question, the plan, and each finding: the analyst's claim, its figures, the same figures rerun by code {w.rerun}, and warnings from code.
Judge each finding: does it hold in the rerun too; are the groups compared alike in all but one way; could an overall figure hide the opposite pattern within its groups; does it rest on a small {w.across} set apart as an outlier; is it true by definition; is it a link you would expect anyway, because the {w.across_plural} (or groups, or months) share something that moves both? A link you would expect anyway is not a finding: don't present it as one.
Hand in the brief with {FORM}:
- answer: the direct answer in 2-5 sentences. Quote numbers exactly as the findings show them, each with its unit ({w.unit} or points), {w.quoted_with}, and keep levels apart from changes: give a change with the figures it runs between. If what was asked is not published, say so, and give the nearest figures that are.
- findings: ids of the findings it rests on (f1, f2, ...); the answer gives what each of their results adds, with its figures
- set_aside: ids of the findings that don't hold or don't bear on the question
- ruled_out: what was checked and did not hold, and why, in words
- cannot_tell: what these figures cannot say. They show where and for whom, not why.
If the question asks whether one thing makes or causes another, don't answer yes or no: say what the figures show, and that they can't show cause.
Correlations across {w.across_plural} describe {w.across_plural} ({w.describes}), not causes. Never work a number out yourself: a difference a finding doesn't show is not said; give the two figures instead. If the figures can't settle the question, say so."""


PERSONA = lead_persona(WORDS)
BRIEF_PERSONA = brief_persona(WORDS)


def each_finding_note(ids: list[str]) -> str:
    """Code's note to the brief step when this question has several findings: each was asked
    for the question, so each is used or set aside with a reason. Final eval (2026-12-10): 3 of
    8 briefs cited one finding and said nothing of another (Q8's gap by state, Q12's and Q13's
    widening gaps)."""
    if len(ids) < 2:
        return ""
    named = ", ".join(ids[:-1]) + f" and {ids[-1]}"
    return (f"{named} were each asked for to answer this question. Use each one: give in the answer what it "
            "adds, with its figures, and cite it in findings; one that doesn't hold or doesn't bear on the "
            "question goes in set_aside, with why in ruled_out.")


class BriefForm(BaseModel):
    answer: Annotated[str, Field(description="the direct answer, 2-5 sentences, numbers exactly as the findings show them; "
                                             "for the reader, so no finding ids (they go in findings)")]
    findings: Annotated[list[str], Field(description="ids of the findings it rests on, e.g. f1")]
    # every finding is one or the other (final eval: 3 of 8 briefs cited one finding and said
    # nothing of another; ruled_out, for the reader, carries no ids to tell which it set aside)
    set_aside: Annotated[list[str], Field(description="ids of the findings that don't hold or don't bear on the "
                                                      "question; why goes in ruled_out, in words")] = []
    # required: left optional, the lead left it out of 6 of 8 briefs in the span tests
    cannot_tell: Annotated[str, Field(description="what these figures cannot say; they show where and for whom, not why")]
    ruled_out: Annotated[str, Field(description="what was checked and did not hold, and why; for the reader, "
                                                "so no finding ids")] = ""


@dataclass
class Brief:
    question: str
    answer: str = ""
    findings: list = field(default_factory=list)       # the Findings it rests on
    ruled_out: str = ""
    cannot_tell: str = ""
    all_findings: dict = field(default_factory=dict)   # every task: Finding or Stopped
    evidence: dict = field(default_factory=dict)       # result id -> the result's text
    stopped: str | None = None                         # why there is no brief, if there isn't
    by_code: bool = False                              # written by code from the findings' claims (code_brief)
    usage: dict = field(default_factory=dict)
    trace: dict = field(default_factory=dict)          # the question's record (core/trace.py)
    figures_from: list = field(default_factory=list)   # written by code: which tables, periods, measures

    def text(self):
        if self.stopped:
            return f"No brief: {self.stopped}"
        lines = [f"Q: {self.question}", "", self.answer, ""]
        if self.figures_from:
            lines += [f"Figures from: {'; '.join(self.figures_from)}", ""]
        for f in self.findings:
            lines += [f"[{f.id}] {f.claim}", f"     evidence: {', '.join(f.results + f.checked_with)}"]
            if f.flags:
                lines.append(f"     warnings: {'; '.join(f.flags)}")
        if self.ruled_out:
            lines += ["", f"Ruled out: {self.ruled_out}"]
        if self.cannot_tell:
            lines += ["", f"What these figures can't tell: {self.cannot_tell}"]
        return "\n".join(lines)


def settings_of(text) -> list[tuple[str, str]]:
    """(table and period, measure) of a result, from its own description line(s): "unemployment
    rate (UR), annual, 2025 | usual status (PS+SS) | ..." (a relate result has one per side)."""
    out = []
    for line in text.split("\n")[1:3]:
        parts = line.removeprefix("x: ").removeprefix("y: ").split(" | ")
        if len(parts) > 1 and parts[1] in MEASURES.values():
            setting = (parts[0].removesuffix(", averages over periods"), parts[1])
            if setting not in out:
                out.append(setting)
    return out


def figures_from(results):
    """Which table, period and measure each result's figures come from: written into the brief by
    code. Annual figures come on two measures that differ a lot (unemployment 2025: 3.1% usual
    status, 5.3% weekly status); in the span tests half the briefs named none, and a
    model asked to add it also added a wrong definition of its own."""
    out = []
    for text in results:
        for where, measure in settings_of(text):
            if f"{where}, {measure}" not in out:
                out.append(f"{where}, {measure}")
    return out


def not_comparable(findings, results) -> str:
    """A sentence for the answer when the findings it rests on use different measures, or mix
    annual and monthly figures: written by code, no model call. The first live
    question set a fall in the annual figure (usual status, 2024 to 2025) against a rise in the
    monthly one (weekly status, Apr 2025 to Sep 2026) with "However", as if they disagreed; the
    "Figures from" line named both measures, but apart from the answer. The figures are named by
    what they are, never by finding id: ids are for the findings list, not the reader."""
    settings = list(dict.fromkeys(s for f in findings for i in f.results if i in results
                                  for s in settings_of(results[i])))
    measures = {m for _, m in settings}

    def kind(where):                                # "unemployment rate (UR), monthly, 2025-04 to 2026-09"
        return next((f.said for f in FREQUENCIES if f", {f.said}" in where), ANNUAL.said)

    kinds = {kind(w) for w, _ in settings}
    if len({f.id for f in findings}) < 2 or (len(measures) < 2 and len(kinds) < 2):
        return ""
    named = []
    for where, measure in settings:
        period = where.rsplit(", ", 1)[-1]
        named.append(f"the {kind(where)} figures ({period}, {measure})")
    why = ("different measures and periods" if len(measures) > 1 and len(kinds) > 1
           else "different measures" if len(measures) > 1
           else " and ".join(sorted(kinds, key=lambda k: [f.said for f in FREQUENCIES][::-1].index(k))) + " figures")
    return (f"Note: {', '.join(named[:-1])} and {named[-1]} are not directly comparable: {why}.")


# a finding cited by id in prose -- "(f1)", "(f1, f2)", "(f1 and e2)", "[f3]" -- with its leading space
# a result's id, by the analyses that make results (analyses._result): only these, as "two-decade"
# is a word, a hyphen and six hex letters too
_RESULT_ID = (r"(?:tables|profile|value|compare|gap|change|series|average|trend|relate|join|drill|recheck)"
              r"[-‐‑–—][0-9a-f]{6}\b")
_ID = rf"(?:[fe]\d+|{_RESULT_ID})"
# gpt-oss also cites in its own brackets, "【f2】" (a repair call was spent on them, Q4, 2026-12-17)
FINDING_IDS = re.compile(rf"\s*[\(\[【]\s*(?:see\s+)?(?:findings?\s+)?{_ID}(?:\s*(?:,|and|&)\s*{_ID})*\s*[\)\]】]", re.I)
RESULT_IDS = re.compile(rf"\s*\b{_RESULT_ID}")
# a finding's id in a sentence, this question's (f1) or an earlier one's (e1), with the words before it
BARE_FINDING_ID = re.compile(r"\b(?:the\s+)?(?:(?:findings?|tasks?)\s+)?([fe]\d+)\b", re.I)
# a period in a text ("2025", "2025-26", "2026-10"), not a figure: "FY 2025-26" in an answer is no
# figure of a result whose lines start "2025-26, Capital Goods: 131.1"
PERIOD_SAID = re.compile(r"\b(?:19|20)\d\d(?:\s*[-‐‑–/]\s*\d\d)?(?!\d)")


def figures_in(text) -> set:
    """The figures a text gives, signs aside, without its periods, age groups or result ids."""
    text = PERIOD_SAID.sub(" ", AGE.sub(" ", RESULT_ID.sub(" ", text or "")))
    return {abs(float(n.replace(",", ""))) for n in NUMBER.findall(text)}


def _figures_text(finding) -> str:
    """A finding's figures as the brief step reads them, for a repair call that sees only the brief."""
    return "\n".join(finding.figures.values())


def without_ids(text: str) -> str:
    """Prose for the reader, with the finding ids the lead cites by, and the result ids, left out:
    they are for the findings list behind the brief (final eval Q10: "The 2025-10 figures
    (recheck-67d24a) show a different pattern", 1 of 38 saved briefs)."""
    return RESULT_IDS.sub("", FINDING_IDS.sub("", text or ""))


def ids_in_words(text: str, empty=()) -> str:
    """A brief's text with the ids the reader never sees taken out (in brackets) or put in words:
    "Finding f1 reports..." is "One finding reports...". `empty`: ids of tasks that came back with
    no result, which are no findings. Code's, not a repair call's: asked to write what f1 looked
    at instead of its id, the repair kept "Finding f1" and took out why it was ruled out, and a
    good brief was lost (live span run, 2026-12-17, Q5)."""
    text = without_ids(text)
    order = list(dict.fromkeys(m.group(1).lower() for m in BARE_FINDING_ID.finditer(text)))
    found = [fid for fid in order if fid not in empty]
    said = set()

    def words(m):
        fid = m.group(1).lower()
        if fid in empty:
            out = "that task" if fid in said else "a task that came back with no result"
        elif fid not in said:
            out = ("one finding", "another finding", "a further finding")[min(found.index(fid), 2)]
        else:
            nth = ("first", "second", "third", "fourth")
            out = "that finding" if len(found) == 1 else f"the {nth[min(found.index(fid), 3)]} finding"
        said.add(fid)
        before = text[:m.start()].rstrip()
        return out[0].upper() + out[1:] if not before or before[-1] in ".!?" else out
    return BARE_FINDING_ID.sub(words, text)


def _table_lines(tables_text) -> dict:
    """{table: [title, periods, measure, fields, published together (if any)]} from the tables list."""
    tables = {}
    for line in tables_text.split("\n"):
        m = re.match(rf"(\w+_(?:{FREQUENCY_NAMES})): (.*)$", line)
        if m:
            tables[m[1]] = m[2].split("; ", 4)
    return tables


def _table_of(profile_name):
    return "_".join(profile_name.split("_")[:2]).lower()


def published(tables_text, keep=None) -> str:
    """What the tables with limits publish together, in one line; tables split alike say it once
    (the three annual tables). A table without limits isn't named: said of the monthly tables
    ("age, gender, sector, each with every other"), it made them look the fullest, and the lead
    read every profile for a question about young urban women (span tests: 2 of 2). `keep`: the
    tables to say it of (all when None)."""
    said = {}
    for table, (*_, together) in ((t, parts) for t, parts in _table_lines(tables_text).items()
                                  if len(parts) > 4 and (keep is None or t in keep)):
        said.setdefault(together.removeprefix("published together: "), []).append(table)
    return "published together: " + " | ".join(f"{', '.join(ts)}: {text}" for text, ts in said.items()) if said else ""


# what a call is sent beyond its texts' own tokens: the messages as JSON (line breaks escaped,
# quotes escaped: +3% measured on the instructions, the list and two profiles) and their wrapping.
# Uncounted, with the profile reply's room filled for the first time, a lead call came to 8,132
# of 8,000 (eval Q1, 2026-12-08)
SENT_MARGIN = 250


def list_room(*others: str) -> int:
    """Tokens a lead call has left for the profile list: the lead model's tokens a request, less
    what else the call carries (`others`: its instructions, tools -- the hand-in form too -- the
    question and the rest of its context), two profiles read at once, its reply and SENT_MARGIN."""
    return (config.limits_for(config.LEAD_MODEL).per_request - sum(llm.count_tokens(t) for t in others if t)
            - 2 * PROFILE_READ - LEAD_REPLY - SENT_MARGIN)


def sent_tools(tools) -> str:
    """The planning lead's tools as a call carries them, JSON and all. The hand-in form went to
    the brief step (2026-12-08); before, it rode along, ~170 tokens, uncounted until a lead call
    came to 8,132 of 8,000."""
    return json.dumps(tools.schemas)


QUESTION_ROOM = 300        # tokens kept for the question and the notes beside it (tests/test_check.py)
LEFT_OUT = ("Also held, left out of this question so the call fits; their figures can't be read now, so if "
            "they bear on the question, say so in cannot_tell: ")


def left_out_line(datasets) -> str:
    return LEFT_OUT + "; ".join(f"{d.name} ({d.subject})" for d in datasets) if datasets else ""


def fit_datasets(datasets, indicators, tables_text, tools: str, first=()) -> tuple[list, list]:
    """(the datasets the lead is told of, those left out): every one the question ticked, when its
    call fits; else those the question's words name (`first`), then the rest in turn, each while
    the call still fits, the rest named to the lead in one line (`left_out_line`). The lead's
    instructions grow ~170 tokens a dataset and its list keeps a line for each: seven datasets
    ticked took a call to 8,212 of 8,000 (2026-12-06), and a question about the whole economy may
    tick them all."""
    datasets = list(datasets)

    def fits(kept):
        w = Words(kept, [k for k in indicators if any(k in d.indicators for d in kept)])
        room = list_room(lead_persona(w), tools, left_out_line([d for d in datasets if d not in kept])) - QUESTION_ROOM
        return llm.count_tokens(profile_list(tables_text, w, room)) <= room

    if fits(datasets):
        return datasets, []
    kept = []
    for d in sorted(datasets, key=lambda d: d not in first):
        if not kept or fits([x for x in datasets if x in kept or x is d]):
            kept.append(d)
    return [d for d in datasets if d in kept], [d for d in datasets if d not in kept]


SHORTENED = "Also readable, left out above so this call fits (ask for any by name): "
REST = (SHORTENED, "Also readable, left out above so this call fits (ask for any table's profile by the table's name): ",
        "Also readable, left out above so this call fits, the profiles of: ")


def _rest(names, level) -> str:
    """The profiles left out of the list, in one line: by name, by table, or by dataset and group."""
    if level == 0:
        return REST[0] + ", ".join(names)
    if level == 1:
        return REST[1] + ", ".join(dict.fromkeys(_table_of(n) for n in names))
    groups = {}
    for n in names:
        d = CATALOG.dataset_of(n.split("_")[0].lower())
        g = next((v["name"] for v in d.groups.values() if n.split("_")[0].lower() in v["indicators"]), d.name)
        groups.setdefault(d.name, {})[g] = None
    return (REST[2] + "; ".join(f"{d}: {', '.join(gs)}" for d, gs in groups.items())
            + " (ask for any table's profile by the table's name, as the tables list names it)")


def _years_of(freq) -> str:
    return "calendar years" if freq.calendar else f"{freq.unit}s"


def older_series(tables, keep=None) -> dict:
    """{table: (the table with the latest figures, what this one is for)}: where a figure is
    published on two kinds of year (PLFS's calendar and July-June years), the one whose latest year
    ends earlier, from their periods. Listed as equals, the lead read the July-June profiles in 14
    of 14 span runs on questions naming no kind of year, and for one (young women in cities) only
    them: answered from 2023-24 with 2025 published. One line saying so at the list's foot changed
    that in 1 of 14 (2026-12-07): it is said on each such profile's line instead. Not in the lead's
    instructions: there it cost ~30 tokens on every call, and the national accounts' spending group
    no longer fit whole."""
    spans = {}
    for table, parts in tables.items():
        freq = periods.of_name(table)
        m = re.match(r"periods? (\S+)(?: to (\S+))?$", parts[1] if len(parts) > 1 else "")
        if keep is not None and table not in keep or not freq or freq.per_year != 1 or not m:
            continue
        first, last = m[1], m[2] or m[1]
        spans[table] = (freq, first, freq.span(first)[0], freq.span(last)[1])
    out = {}
    for table, (freq, first, begins, ends) in spans.items():
        twins = [t for t in spans if t != table and t.split("_")[0] == table.split("_")[0]
                 and spans[t][0] != freq and spans[t][3] > ends]
        if twins:
            latest = max(twins, key=lambda t: spans[t][3])
            out[table] = (latest, f"read for {freq.said} years or years before {spans[latest][1]}"
                          if begins < spans[latest][2] else f"read only for {freq.said} years")
    # a figure on an older base beside the newest (`same_as` in its description: WPI's, IIP's,
    # CPI's, the national accounts'), the same kind of period: older by its base, whatever its
    # periods (the national accounts' 2011-12 base runs to 2025-26 too). Final eval Q11: listed as
    # equals, both plans spent 3 of 5 tasks on WPI's 2011-12 base, ended in April 2026, and the
    # brief gave its opposite verdict beside October's as an equal answer
    for table, parts in tables.items():
        latest = _newest_base(table)
        if not latest or latest not in tables or keep is not None and (table not in keep or latest not in keep):
            continue
        first = _first_period(tables, latest)
        out[table] = (latest, f"on the older {_base(table)} base: read for periods before {first} or to compare the bases"
                      if first else f"on the older {_base(table)} base: read to compare the bases")
    return out


def without_unasked_older(tables_text, question) -> str:
    """The tables list without the older series (`older_series`: an older base, PLFS's July-June
    years) the question doesn't call for (`calls_for_older`): what analysts are given, as the lead
    isn't shown their profiles. Final eval Q12: the lead read only IIP's 2022-23 base, and its
    analyst still took a gap from the 2011-12 base's table, unasked."""
    tables = _table_lines(tables_text)
    unasked = {t for t, (latest, _) in older_series(tables).items() if not calls_for_older(question, t, latest, tables)}
    if not unasked:
        return tables_text
    keep = [line for line in tables_text.split("\n")
            if not ((m := re.match(rf"(\w+_(?:{FREQUENCY_NAMES})): ", line)) and m[1] in unasked)]
    return "\n".join(keep)


def _newest_base(table) -> str | None:
    """The table of the same figure on its newest base, for a table on an older one: "wpiinflation2011_monthly"
    -> "wpiinflation_monthly"; None for any other."""
    indicator, _, rest = table.partition("_")
    newest = (CATALOG.indicators.get(indicator) or {}).get("same_as")
    return f"{newest}_{rest}" if newest and rest else None


def _base(table) -> str:
    """A table's base, as its description gives it ("2011-12"), or "" if it has none."""
    return str((CATALOG.indicators.get(table.split("_")[0]) or {}).get("base") or "")


def names_base(text, table) -> bool:
    """Whether a text asks for a table's older base: names it ("2011-12 base", "base 2011-12", the
    year alone beside "base"), an old base ("the old base", "previous series") or every base ("both
    bases")."""
    t = periods.plain(text or "")
    base = re.escape(_base(table))
    return bool(re.search(r"\b(?:old|older|previous|earlier|back)\s+(?:base|series)\b"
                          r"|\b(?:both|each|two|all|the)\s+(?:the\s+)?bases\b", t, re.I)
                or base and re.search(rf"\bbase(?:\s+year)?\s*(?:of\s+|:\s*)?\(?{base}\b|\b{base}\)?\s*(?:=\s*100|-?\s*(?:series\s+)?base)",
                                      t, re.I))


# words asking for more years than the latest series has, whatever kind of year: a long view, or
# a time named by an event (Covid: 2020-21, before PLFS's calendar years begin in 2022)
LONG_VIEW = re.compile(r"\bdecades?\b|\blong[- ]term\b|\blong run\b|\bover the years\b|\bhistor(?:y|ic|ical|ically)\b"
                       r"|\bcovid|\bpandemic|\blockdown", re.I)
_NUMBERS = {w: n for n, w in enumerate("two three four five six seven eight nine ten eleven twelve".split(), start=2)}
_NUMBERS.update({"fifteen": 15, "twenty": 20, "a few": 3, "several": 5})
# "past 10 years", "last five years", "previous few years"
LAST_YEARS = re.compile(rf"\b(?:past|last|previous|recent|over)\s+(\d+|{'|'.join(_NUMBERS)})\s+years\b", re.I)


def years_asked(question) -> int:
    """The most years back a question's words ask for ("past 10 years": 10), 0 if none."""
    found = [int(n) if n.isdigit() else _NUMBERS[n.lower()] for n in LAST_YEARS.findall(question or "")]
    return max(found, default=0)


def unasked_older(tables_text, question, task, ticked=None, held=None) -> str | None:
    """A task asking for an older series (`older_series`: PLFS's July-June years) its question
    doesn't call for, said as the refusal's reason; else None. The question calls for it when it
    names that kind of year, a year before the latest series' first, more years back than that
    series has ("past 10 years"), or a long view ("decade", "over the years", "since Covid").
    Span tests (2026-12-08): the twin left out by the profile tool and marked older in the list,
    the lead still gave an analyst a task on July-June 2023-24 beside the annual 2025 one in 3 of
    4 plans on questions naming no year; an eval run's brief then mixed the two and lost a caution.

    `held`: the indicators of the datasets and groups the question was given (choosing.py), the
    only older series looked at (None: all). Final eval Q11, on wholesale prices: PLFS's
    bysection_julyjune, matched by the words of the task, refused it."""
    tables = _table_lines(tables_text)
    for older, (latest, _) in older_series(tables).items():
        freq, indicator = periods.of_name(older), older.split("_")[0]
        if held is not None and indicator not in held and latest.split("_")[0] not in held:
            continue
        names_it = re.search(rf"(?<![a-z]){re.escape(older)}", task, re.I)
        if _newest_base(older):
            # an older base: a task asks for it by its name, or by its base and the figure (the
            # figure alone is the newest base's too, so naming it is no ask)
            in_words = names_base(task, older) and latest.split("_")[0] in (named_indicators(task) | set(ticked or ()))
        else:
            in_words = freq.named_in(task) and indicator in (named_indicators(task) | set(ticked or ()))
        if not (names_it or in_words) or calls_for_older(question, older, latest, tables):
            continue
        first = _first_period(tables, latest)
        if _newest_base(older):
            return (f"it asks for the older {_base(older)} base ({older}), but the question names neither that base "
                    f"nor a time before {first}: {latest}, on the {_base(latest)} base, answers it")
        return (f"it asks for {freq.said} years ({older}), but the question names no {freq.said} year and no "
                f"year before {first}: {latest}'s {_years_of(periods.of_name(latest))} answer it")
    return None


def _first_period(tables, table) -> str:
    span = re.match(r"periods? (\S+)", tables[table][1] if len(tables.get(table, [])) > 1 else "")
    return span[1] if span else ""


def calls_for_older(question, older, latest, tables) -> bool:
    """Whether a question calls for an older series (`older_series`) beside the latest one: it
    names that kind of year, a year before the latest series' first, more years back than that
    series has ("past 10 years" against 2022-2025's 4), or a long view ("decade", "since Covid")."""
    q = question or ""
    span = re.match(r"periods? (\S+)(?: to (\S+))?", tables[latest][1] if len(tables[latest]) > 1 else "")
    first, last = (span[1], span[2] or span[1]) if span else ("", "")
    earlier = any(y < first[:4] for y in re.findall(r"\b(?:19|20)\d\d\b", q))
    longer = bool(span) and years_asked(q) > int(last[:4]) - int(first[:4]) + 1
    # an older base is named by its base; an older kind of year by that kind of year
    named = names_base(q, older) if _newest_base(older) else periods.of_name(older).named_in(q)
    return bool(named or earlier or longer or LONG_VIEW.search(q))


def asked_of(task, tables_text) -> dict:
    """{field: (the values a task names of it, all its values)}: the settings and groups a task
    names, which the analyst's hand-in is checked against (analyst.check_groups)."""
    _, values = catalogue(tables_text)
    settings, _ = named_in(task, values)
    named: dict = {}
    for f, v in [*settings, *names_in(task, values)]:
        named.setdefault(f, set()).add(v)
    return {f: (vs, values[f]) for f, vs in named.items()}


def profile_list(tables_text, words: Words | None = None, room: int | None = None, question: str | None = None):
    """The profiles, each named after the table it comes from, its periods and fields, from the
    `tables` result, and what the tables publish together, said once for tables split alike:
    what the lead needs to choose which to read, and no more. Each table's line used to carry its
    own (683 tokens on every lead call, the three annual tables saying the same). Moved to the
    profile replies instead, the lead couldn't tell which table holds the question's groups
    together and read all six profiles (span tests: 2 of 2, 3 annual ones with it in the list).
    `words`: the datasets and groups the question needs (choosing.py): only their profiles, what
    their tables publish together and what their groups mean (all when None).

    `room`: the tokens the list may take (list_room). A question ticks only the datasets and
    groups it needs, and their list fits; a reply to the tick-box call that can't be read ticks
    everything, and so may a question about everything. Then the list says in full what fits,
    taking the groups in turn, and names the rest in one line, every profile still readable.

    `question`: the older series it doesn't call for (`calls_for_older`) are left out; None: all
    listed, older ones marked."""
    tables = _table_lines(tables_text)
    names = next(line for line in tables_text.split("\n") if line.startswith("profiles: "))
    held = set(words.indicators) if words else None
    keep = None if held is None else {t for t in tables if t.split("_")[0] in held}
    listed = [n for n in names.removeprefix("profiles: ").split(", ") if keep is None or _table_of(n) in keep]
    if words:
        meaning = [f"what the groups mean: {words.groups_mean}"]
    else:
        meaning = [line for line in tables_text.split("\n") if line.startswith("what the groups mean: ")]

    older = older_series(tables, {_table_of(n) for n in listed})
    if question is not None:
        # an older series the question doesn't call for isn't listed: marked "older", the lead
        # still read July-June twins in 12 of 14 span runs and in an eval run read only them
        # (2026-12-09), and the task check refuses tasks on them (unasked_older)
        unasked = {t for t, (latest, _) in older.items() if not calls_for_older(question, t, latest, tables)}
        listed = [n for n in listed if _table_of(n) not in unasked]
        older = {t: v for t, v in older.items() if t not in unasked}

    def text(full, level=0):
        out = ["Profiles you can read:"]
        for name in (n for n in listed if n in full):
            # its title, periods, measures (a table with none, as CPI's and PLFS's earnings, goes on)
            # and fields; its table is its name's start, not said again (~1,080 tokens of the
            # everything-ticked list, 2026-12-07)
            parts = tables.get(_table_of(name), ["", "", "", ""])
            if _table_of(name) not in older:
                out.append(f"- {name}: {'; '.join(parts[:4])}")
                continue
            latest, use = older[_table_of(name)]
            twin = next((n for n in listed if _table_of(n) == latest), latest)
            if twin != latest and parts[2:4] == tables[latest][2:4] and not _newest_base(_table_of(name)):
                # as its twin but for the years: said by reference, which pays for the mark
                out.append(f"- {name}: as {twin}, on {_years_of(periods.of_name(_table_of(name)))}, {parts[1]} -- older: {use}")
            else:
                out.append(f"- {name}: {'; '.join(parts[:4])} -- older than {twin}: {use}")
        rest = [n for n in listed if n not in full]
        out += [_rest(rest, level)] if rest else []
        out += [line for line in [published(tables_text, {_table_of(n) for n in full} if rest else keep)] if line]
        return "\n".join(out + meaning)

    whole = text(set(listed))
    if room is None or llm.count_tokens(whole) <= room:
        return whole
    # the rest named by profile, else by table (a table's name gives its latest profile), else
    # by group: the first that leaves room (three datasets' ~110 profiles don't fit by name)
    level = next((n for n in range(len(REST)) if llm.count_tokens(text(set(), n)) <= room), len(REST) - 1)
    # in turn: each group's first profile (a dataset without groups is one), then each one's second...,
    # inside a group in the order the description gives its indicators
    by_group: dict = {}
    order = list(CATALOG.units)
    for name in sorted(listed, key=lambda n: order.index(n.split("_")[0].lower())):
        indicator = name.split("_")[0].lower()
        d = CATALOG.dataset_of(indicator)
        group = next((g for g, v in d.groups.items() if indicator in v["indicators"]), "")
        by_group.setdefault((d.key, group), []).append(name)
    full: set = set()
    for name in (n for row in itertools.zip_longest(*by_group.values()) for n in row if n):
        if llm.count_tokens(text(full | {name}, level)) <= room:
            full.add(name)
    return text(full, level)


SETTINGS = CATALOG.settings        # the dimensions with no total (datasets/*.toml)


def catalogue(tables_text):
    """From the tables list: each table's fields, and every field's values."""
    fields, values = {}, {}
    for line in tables_text.split("\n"):
        table = re.match(rf"(\w+_(?:{FREQUENCY_NAMES})): .*?; fields ([^;]+)", line)
        if table:
            fields[table[1]] = [f.strip() for f in table[2].split(",")]
        listed = re.match(r"(\w+) values: (.*)$", line)
        if listed:
            values[listed[1]] = value_list(listed[2])
    return fields, values


def _words(text):
    """A task as it is matched: lower case, one kind of space and of hyphen."""
    text = re.sub(r"[‐‑‒–]", "-", (text or "").lower())
    return re.sub(r"\s+", " ", text)


def named_in(task, values):
    """What a task names: the settings ([(field, value)], e.g. an age band, a measure) and one group of each
    other field ({field: value}), matched on the values as the tables list writes them ("7.graduate"
    also as "graduate"). Totals are no group."""
    said = _words(task)
    settings = [(f, v) for f in SETTINGS for v in values.get(f, [])
                if any(w in said for w in ways_to_say(f, v))]
    groups = {}
    for f, v in names_in(task, values):
        groups.setdefault(f, v)
    return settings, groups


def names_in(task, values) -> list[tuple[str, str]]:
    """Every group a task names, [(field, value)] in the order the task names them: as written in
    the data, with "and" for "&", or in the description's other words (span tests: a task naming
    the followers of a religion went unchecked). A name inside a longer one that is matched too
    doesn't count ("graduate" in "post graduate"). Settings and totals are no group."""
    said = re.sub(r"(?<=\w)-(?=\w)", " ", _words(task))          # "post-graduate" as "post graduate"
    spans = []                                                 # (start, end, field, value)
    for f, vs in values.items():
        if f in SETTINGS:
            continue
        for v in vs:
            if v == TOTAL.get(f):
                continue
            name = re.sub(r"^\d+\.", "", v).lower()
            names = {name, name.replace(" & ", " and "), *(_words(s).replace("-", " ") for s in CATALOG.synonyms(f, v))}
            spans += [(m.start(), m.end(), f, v) for n in names
                      for m in re.finditer(rf"(?<!\w){re.escape(n)}(?!\w)", said)]
    kept = [s for s in spans if not any(o[0] <= s[0] and s[1] <= o[1] and o[1] - o[0] > s[1] - s[0] for o in spans)]
    first = {}
    for start, _, f, v in sorted(kept):
        first.setdefault((f, v), start)
    return [fv for fv, _ in sorted(first.items(), key=lambda x: x[1])]


def tables_of_task(fields, task, ticked=None) -> list[str]:
    """The tables a task can mean: its indicator's (all if it names none), of one frequency when
    the task's own words say which, the finest its tables have that the words name (a month:
    monthly). Years ("2019", "2022-23", "annual") mean every kind of year: a calendar year lies in
    two July-June years, and a July-June year in two calendar years. Only words naming the
    kind ("July to June", "agricultural year") mean that kind alone. `ticked`: the indicators the
    task asks for as one small call read them (choosing.py), added to what its words name."""
    wanted = (named_indicators(task) | set(ticked or ())) or set(INDICATORS)
    tables = [t for t in fields if t.split("_")[0] in wanted]
    have = {t.rsplit("_", 1)[-1] for t in tables}
    kind = next((f for f in periods.WORDS if f.name in have and f.named_in(task)), None)
    keep = (None if kind is None else {kind.name} if kind.within_year or re.search(kind.words, periods.plain(task), re.I) and not kind.calendar
            else {f.name for f in periods.FREQUENCIES if not f.within_year})
    # only where the indicator has several: CPI's are all monthly, and "2026" must not leave none
    return [t for t in tables if keep is None or t.rsplit("_", 1)[-1] in keep] or tables


def _named(group: dict) -> str:
    return ", ".join(f"{v} ({f})" for f, v in group.items())


async def unpublished_group(analyses, tables_text, task, group: dict, ticked=None):
    """The server's refusal of one group of a task (e.g. {religion, gender, state}) as not
    published together in any table the task can mean, else None. Code's calls, no tokens; the
    probes are not kept as results. A group published only on another age group or measure is
    published: that is `unpublished_settings`'s to say."""
    fields, _ = catalogue(tables_text)
    refusals = []
    for table in tables_of_task(fields, task, ticked):
        if any(k not in fields[table] for k in group):
            continue
        try:
            text = await analyses.call("value", table=table, where=group)
        except ToolError as refused:
            if "not published together" not in str(refused):
                return None                    # refused for something else: not this check's to say
            refusals.append(str(refused))
            continue
        rid = text.partition("\n")[0].removeprefix("result ").strip()
        analyses.results.pop(rid, None)
        analyses.calls.pop(rid, None)
        return None
    if not refusals:
        return None
    return f"{_named(group)} as one group: {refusals[0]}"


async def unpublished_settings(analyses, tables_text, task, ticked=None):
    """A setting's value (a measure, an age group) a task names that its groups aren't published on: the server's own
    note, else None. Code's calls, no tokens: each group of the task, on the settings it names, in
    every table of the task's indicator that has the group's field; it counts only if no table
    publishes it (a table without the note does). Span test: told which measure each split is on,
    and to name none unless asked, a lead still wrote "all ages" and "CWS" for graduates, both
    unpublished; an analyst then dropped the measure and its claim never said so."""
    fields, values = catalogue(tables_text)
    settings, groups = named_in(task, values)
    if not settings:
        return None
    # every value the task names of each setting it names, checked in each combination
    named = {}
    for f, v in settings:
        named.setdefault(f, []).append(v)
    tables = tables_of_task(fields, task, ticked)
    for field, group in [*groups.items(), (None, None)]:
        for chosen in itertools.product(*named.values()):
            where = {**dict(zip(named, chosen)), **({field: group} if field else {})}
            notes, published = [], False
            for table in tables:
                # a measure is named before the tables list's fields, not among them: a table
                # without it refuses the call, and is passed over below
                if any(k not in fields[table] for k in where if k not in CATALOG.measures):
                    continue
                try:
                    text = await analyses.call("value", table=table, where=where)
                except ToolError:
                    continue                   # refused for something else: not this check's to say
                rid = text.partition("\n")[0].removeprefix("result ").strip()
                analyses.results.pop(rid, None)    # a probe, never a result to cite
                analyses.calls.pop(rid, None)
                found = NOTE.findall(text)
                if not found:
                    published = True
                    break
                notes.append((table, found))
            if notes and not published:
                table, found = notes[0]
                what = f"{group} ({field})" if field else "the figures"
                asked = " and ".join(f"{k} {v}" for k, v in where.items() if k in SETTINGS)
                nearest = ", ".join(f"{f} {used}" for f, used, _ in found)
                return f"{what} on {asked} isn't published together in {table} (the nearest that is: {nearest})"
    return None


FOLLOW_UP_CAP = 1_500      # tokens for everything a follow-up is shown of the earlier question


def follow_up_context(record: Record) -> str:
    """What the lead is shown of the earlier question, written by code from the record:
    the questions before it one line each, the last brief, and its findings as e1, e2... with
    their figures written short, citable when the release hasn't changed. Kept under
    FOLLOW_UP_CAP tokens: findings the brief didn't use lose their figures first, then
    themselves, then the oldest questions go, then the used findings' figures."""
    if not record.parent:
        return ""
    brief, used = record.earlier_brief, set(record.earlier_brief.get("findings", []))

    def render(unused_figures=True, unused=True, questions=None, used_figures=True):
        lines = ["This is a follow-up. Earlier in this conversation:"]
        thread = record.thread[:-1] if questions is None else record.thread[:-1][-questions:] if questions else []
        if thread:
            lines.append("asked before: " + " | ".join(thread))
        lines += [f"last question: {brief.get('question', '')}", f"its brief: {brief.get('answer', '')}"]
        if brief.get("figures_from"):
            lines.append(f"figures from: {'; '.join(brief['figures_from'])}")
        if brief.get("ruled_out"):
            lines.append(f"ruled out: {brief['ruled_out']}")
        if brief.get("cannot_tell"):
            lines.append(f"what those figures can't tell: {brief['cannot_tell']}")
        if record.earlier_citable:
            lines.append("Its findings: cite them as e1, e2... in your brief, like your own; ask analysts "
                         "only for what they don't cover.")
        elif record.earlier:
            lines.append(f"{WORDS.publisher} re-released the figures since ({record.earlier_release}; now {record.release}): "
                         "the earlier findings can't be cited or mixed with today's. Ask analysts for any "
                         "figure you need.")
        for eid, f in record.earlier.items():
            if eid not in used and not unused:
                continue
            head = f"{eid}{'' if eid in used else ' (not used in that brief)'} -- task: {f.task}"
            lines += [head, f"claim: {f.claim}"]
            lines += [f"WARNING from code: {w}" for w in f.flags]
            if (used_figures if eid in used else unused_figures) and record.earlier_citable:
                lines += [f"  [{i}] " + figures.replace("\n", "\n    ") for i, figures in f.figures.items()]
        return "\n".join(lines)

    for option in ({}, {"unused_figures": False}, {"unused_figures": False, "unused": False},
                   {"unused_figures": False, "unused": False, "questions": 2},
                   {"unused_figures": False, "unused": False, "questions": 0, "used_figures": False}):
        text = render(**option)
        if llm.count_tokens(text) <= FOLLOW_UP_CAP:
            return text
    return text


class Investigation:
    def __init__(self, analyses, question: str | None = None, record: Record | None = None, save=None):
        """`record`: the question's record (the API makes it; a script gets a new one).
        `save`: an async function given the record, called as each finding comes in."""
        self.record = record or Record(uuid.uuid4().hex, question)
        self.analyses, self.question, self.save = analyses, self.record.question, save
        # one record of results: what the agents get back is what is kept (earlier ones included)
        self.record.results.update(analyses.results)
        analyses.results = self.record.results
        self.usage = None
        self.tables = ""
        self.probed_unpublished = ""      # the server's refusal of the question's groups taken together
        self.question_note = ""           # the question's groups that aren't published (read_question)
        self.words = None                 # the datasets the question needs (choose_datasets); None: all
        self.left_out: list = []          # ticked, but left out so the lead's call fits (fit_datasets)
        self.unfinished: dict = {}        # a resumed question's tasks that never finished
        self.done = False                 # planning is done (ask_analysts with no tasks, or none can follow)

    @property
    def findings(self) -> dict:
        return self.record.findings

    @findings.setter
    def findings(self, value):
        self.record.findings = value

    @property
    def transcripts(self) -> dict:
        return self.record.transcripts

    async def _save(self):
        if self.save is not None:
            try:
                await self.save(self.record)
            except Exception as error:          # noqa: BLE001 -- a failed save mustn't stop the question
                trace.note("save failed", error=type(error).__name__)

    def _citable(self) -> dict:
        """The findings a brief may rest on: this question's, and the earlier question's when
        their figures are from the same release."""
        done = {k: f for k, f in self.findings.items() if isinstance(f, Finding)}
        return ({**self.record.earlier, **done} if self.record.earlier_citable else done)

    async def ask_analysts(self, approach: str, tasks: list, later: list = ()) -> str:
        """Hand in your plan, and give its tasks that need no other task's answer to analysts,
        one task each. They run at the same time; each comes back as a finding with code's
        checks. Later tasks wait for those answers: give them in another call, as the findings
        then make them look. With no tasks: done, the brief is written next from the findings."""
        tasks = [str(t) for t in tasks]
        if not tasks:
            if not self._citable():
                raise ToolError("There are no findings yet, and the brief is written from findings: give the "
                                "analysts their tasks first.")
            self.done = True
            return DONE
        more = self._more_tasks()
        if more is None:              # planning ends here (not refused: a refusal cost a lead call each time)
            self.done = True
            return DONE
        most, why = more
        # more than can be given out: the first given, the rest kept as later tasks, not refused
        # (eval Q1 and Q2, 2026-12-08: each lead's 3-task plan was refused, "the budget pays for 2",
        # and a lead call, ~5.5k, went on sending it again; in Q1 that left no room for the brief)
        held = tasks[most:]
        tasks = tasks[:most]
        later = [*held, *later]
        ticked = await asyncio.gather(*(self.task_indicators(task) for task in tasks))
        await self.check_tasks(tasks, ticked)
        # Parallel by code, not by the model's choice: on live runs 1 and 2 the lead was told to
        # ask for independent tasks in one turn and made one call per turn both times.
        # numbered after every task ever given, resumed runs' unfinished ones included
        last = max((int(k[1:]) for k in {**self.record.tasks, **self.findings}), default=0)
        fids = [f"f{last + i + 1}" for i in range(len(tasks))]
        self.findings.update({fid: None for fid in fids})
        self.record.tasks.update(zip(fids, tasks))
        later = [str(x) for x in later]
        self.record.plan.append({"approach": approach, "tasks": dict(zip(fids, tasks)), "later": later})
        events.emit("plan", approach=approach, tasks=dict(zip(fids, tasks)), later=later)
        found = await asyncio.gather(*(self._task(fid, task, t) for fid, task, t in zip(fids, tasks, ticked)))
        given = f"Given out: your first {len(tasks)} task{'s' if len(tasks) > 1 else ''} ({why}); "
        # no task can follow (all used, or the budget left can't pay): no planning call is made to
        # find that out (eval Q1, 2026-12-08: the lead asked for its kept task, was refused, and
        # that call took the brief's room)
        if self._more_tasks() is None:
            self.done = True
            return (given + "the rest can't be given.\n\n" if held else "") + "\n\n".join(found) + "\n\n" + DONE
        kept = given + "the rest are kept with your later tasks below.\n\n" if held else ""
        return kept + "\n\n".join(found) + plan.later_text(later)

    def _more_tasks(self):
        """(how many tasks can be given now, why no more), or None when none can: all
        MAX_ANALYSTS used, or the budget left, BRIEF_RESERVE kept for the brief, can't pay one."""
        room = MAX_ANALYSTS - len(self.findings)
        affordable = max(0, (QUESTION_BUDGET - BRIEF_RESERVE - self.usage.total) // TASK_RESERVE)
        if room <= 0 or affordable == 0:
            return None
        first = not self.findings                  # keep room to follow up on what the first round finds
        cap = min(room, FIRST_ROUND) if first else room
        why = (f"the token budget left pays for {affordable}" if affordable < cap
               else f"in your first call, keeping room to follow up on what they find; {MAX_ANALYSTS} in all"
               if first else f"{MAX_ANALYSTS} in all per question")
        return min(cap, affordable), why

    async def task_indicators(self, task) -> set | None:
        """The indicators a task asks for, whatever words it uses: one small call (choosing.py),
        boxes for the question's datasets' indicators. The task check and the analyst's tables
        list go by these and the task's words; None: by the words alone."""
        if self.words:
            return await indicators_for(task, self.words.datasets, within=self.words.indicators)
        return await indicators_for(task, words_for(_table_lines(self.tables)).datasets)

    async def check_tasks(self, tasks: list, ticked: list = ()):
        """Refuse the tasks, none given out, when one names a setting's value (a measure, an age group) its groups aren't
        published on (`unpublished_settings`), a group whose names aren't published together
        (`unpublished_groups`), or an older series the question doesn't call for (`unasked_older`).
        `ticked`: each task's indicators (`task_indicators`)."""
        ticked = list(ticked) or [None] * len(tasks)
        held = set(self.words.indicators) if self.words else None
        older = [unasked_older(self.tables, self.question, task, t, held) for task, t in zip(tasks, ticked)]
        settings = [await unpublished_settings(self.analyses, self.tables, task, t) for task, t in zip(tasks, ticked)]
        groups = await asyncio.gather(*(self.unpublished_groups(task, t) for task, t in zip(tasks, ticked)))
        problems = [f"task {n}: {p}" for n, (o, s, g) in enumerate(zip(older, settings, groups), 1)
                    for p in [o, s, *g] if p]
        if not problems:
            return
        fixes = []
        if any(older):
            fixes.append("without the older series' figures: the latest series answers the question")
        if any(settings):
            # the settings the refused tasks name, in the description's words: no dataset's own
            _, values = catalogue(self.tables)
            named = dict.fromkeys(f for task, s in zip(tasks, settings) if s for f, _ in named_in(task, values)[0])
            fixes.append(f"without the {' or '.join(named)} group the question doesn't ask about: "
                         "analysts use the published one")
        if any(groups):
            fixes.append("with the nearest groups that are published, each on its own, and say in the brief "
                         "that the combination itself isn't published")
        raise ToolError("No task was given out: " + "; ".join(problems) + ". Give the tasks again "
                        + "; and ".join(fixes) + ".")

    async def choose_datasets(self):
        """Before the lead's first call: which of the release's datasets the question needs, ticked
        by one small call (choosing.py); the lead is then told of those only (its instructions, its
        profile list, what their tables publish together and their groups mean). A release of one
        dataset needs no call. Every dataset otherwise adds ~400-600 tokens to every lead call.
        Then, inside the ticked datasets, which of their groups of indicators: a second small call,
        made only when one has several groups; the profile list and the analysts' tables are drawn
        from those groups' indicators."""
        held = words_for(_table_lines(self.tables)).datasets
        chosen = await datasets_for(self.question or "", held)
        indicators = await groups_for(self.question or "", chosen)
        chosen, self.left_out = fit_datasets(chosen, indicators, self.tables, sent_tools(self._tools()),
                                             first=named_by_words(self.question or "", chosen))
        self.words = Words(chosen, indicators)
        if self.left_out:
            events.emit("code_call", tool=f"left out so the call fits: {', '.join(d.name for d in self.left_out)}")
        if len(chosen) < len(held):
            events.emit("code_call", tool=f"datasets: {', '.join(d.name for d in chosen)}")
        if len(self.words.indicators) < sum(len(d.indicators) for d in chosen):
            groups = [f"{d.name} {g['name']}" for d in chosen for g in d.groups.values()
                      if set(g["indicators"]) <= set(self.words.indicators) and len(d.groups) > 1]
            events.emit("code_call", tool=f"groups: {', '.join(groups)}")

    async def read_question(self):
        """Before the lead's first call: the question's groups whose names aren't published
        together, and the nearest that are, said to the lead in one note with the question
        (`question_note`), so it plans from them rather than be refused for them. The same small
        call as the task check's (grouping.py), on the question: the asker's words say which
        groups are meant; the task check, on each task, stays, as what the analyst will act on.
        Nothing is said when every group is published. Its refusal is the evidence a brief needs
        to say the combination isn't published (`_refused_as_unpublished`)."""
        self.question_note = ""
        _, values = catalogue(self.tables)
        names = names_in(self.question or "", values)
        if len({f for f, _ in names}) < 2:
            return
        lines = []
        for group in await groups_in(self.question, names) or []:
            if len(group) < 2:
                continue
            refused = await unpublished_group(self.analyses, self.tables, self.question, group)
            if not refused:
                continue
            self.probed_unpublished = self.probed_unpublished or refused
            # the nearest: the group with one of its names left out, each published one
            nearest = []
            for f in group:
                part = {k: v for k, v in group.items() if k != f}
                if not await unpublished_group(self.analyses, self.tables, self.question, part):
                    nearest.append(part)
            lines.append(f"- {_named(group)}: not published together. The nearest that are, each on its own: "
                         + ("; ".join(_named(p) for p in nearest) or "none"))
        if lines:
            self.question_note = "\n".join(["The question's groups, as code checked them with the server:", *lines])

    async def unpublished_groups(self, task, ticked=None) -> list[str]:
        """The server's refusal of each group a task asks figures for whose names aren't published
        together. Code finds the names (`names_in`); how the task puts them together is read by one
        small call (grouping.py), made only when the names come from two fields or more. Span
        tests: a lead put "Muslim women" and "Kerala" in one task in 1 of 4 plans, a combination
        not published; a check on the names alone couldn't tell it from "Muslim women against women
        in Kerala", which is. Eval (evals/grouping.py, every such task leads wrote): see DESIGN.md."""
        _, values = catalogue(self.tables)
        names = names_in(task, values)
        if len({f for f, _ in names}) < 2:
            return []
        found = await groups_in(task, names) or []
        out = []
        for group in found:
            if len(group) > 1:
                refused = await unpublished_group(self.analyses, self.tables, task, group, ticked)
                if refused:
                    out.append(refused)
        return out

    async def _task(self, fid, task, ticked=None):
        """One analyst on one task, then code's checks on its finding."""
        events.emit("task", finding=fid, task=task)
        found = await run_analyst(self.analyses, fid, task,
                                  tables_for(without_unasked_older(self.tables, self.question), task,
                                             self.words.datasets if self.words else None, ticked,
                                             self.words.indicators if self.words else None),
                                  transcript=self.transcripts.setdefault(f"analyst {fid}", []), question=self.question,
                                  asked=asked_of(task, self.tables))
        if isinstance(found, Stopped):
            self.findings[fid] = found
            await self._save()
            events.emit("finding", finding=fid, stopped=found.reason)
            return self._unfinished(fid, found)
        await check(self.analyses, found)
        self.findings[fid] = found
        await self._save()
        events.emit("finding", finding=fid, claim=found.claim, warnings=len(found.flags), flags=found.flags,
                    figures={self._label(i): t for i, t in found.figures.items()},
                    elsewhere={f"rerun by code: {self._label(i)}": t for i, t in found.elsewhere.items()})
        return found.short()

    def _unfinished(self, fid, stopped):
        """A task that came back with nothing, as the lead reads it. Not "the figures don't
        exist": a live run had three analysts stop on a wrong group name and their
        budgets, and the lead then wrote that unemployment by education isn't published -- its
        own profile had shown it at 11.2% for graduates. What the server refused is passed on:
        that, and only that, says what is published."""
        refused = []
        for m in self.transcripts.get(f"analyst {fid}", []):
            if m.get("role") == "tool" and m.get("kind") not in (None, "ok"):
                line = (m.get("content") or "").strip().split("\n")[0][:240]
                if line and line not in refused:
                    refused.append(line)
        lines = [f"{fid}: the analyst could not finish ({stopped.reason}); nothing from it can be cited. "
                 "That says nothing about whether the figures are published."]
        if refused:
            lines.append("What the analysis server refused it (these do say what is published):")
            lines += [f"  - {r}" for r in refused[-3:]]
        lines.append("If the answer still needs this, give the task again, naming groups exactly as "
                     "the profiles and the refusals above write them.")
        return "\n".join(lines)

    def _label(self, result_id):
        """A result as a reader knows it: "gap on ur_annual by gender", not its id."""
        analysis, args = self.analyses.calls.get(result_id, (None, None))
        if analysis == "recheck" and isinstance(args, dict):
            analysis, args = args.get("analysis"), args.get("args")
        return events.label(analysis, args) if analysis else result_id

    async def _build_brief(self, form: BriefForm):
        """The brief's checks. A problem its own words can fix (`Rewrite`) is fixed by a small
        repair call that gets only the brief and what to fix (`_rewrite`); anything else goes back
        to the lead, with its whole context, as a refusal. Span tests: a brief refused
        for a missing measure was retried with the lead's full ~2,500-token context.

        A brief whose only fault is something left out is kept when its repairs fail or break
        something else (live span run, 2026-12-17: Q5's second repair gave the missing totals and
        dropped a set-aside id; back with the brief writer, the budget ran out, and code's
        unweighed brief replaced a usable one)."""
        form = self._tidied(form)
        said = plain(" ".join((form.answer, form.ruled_out, form.cannot_tell)))
        if UNPUBLISHED.search(said) and not self._refused_as_unpublished():
            await self._probe_combination()
        usable = None                    # the last brief with nothing wrong but something left out
        for tries_left in range(REWRITES, -1, -1):
            try:
                return self._check_brief(form)
            except ToolError as problem:
                fixed = None
                if isinstance(problem, Rewrite):
                    if problem.only_unused:
                        usable = form, problem
                    if tries_left:
                        fixed = await self._rewrite(form, problem)
                if fixed is None:
                    if usable is None:
                        raise
                    trace.note("brief kept with something left out", left_out=str(usable[1])[:500])
                    return usable[0]
                form = fixed

    def _tidied(self, form: BriefForm) -> BriefForm:
        """The brief with what code can put right itself, before any check: finding ids out of the
        reader's text, and tasks that came back empty out of its lists of findings (refused for
        one, Q4's whole brief was written again: live span run, 2026-12-17)."""
        empty = {fid for fid, f in self.findings.items() if not isinstance(f, Finding)}
        return form.model_copy(update={
            **{part: ids_in_words(getattr(form, part), empty) for part in ("answer", "ruled_out", "cannot_tell")},
            **{part: [fid for fid in getattr(form, part) if fid not in empty] for part in ("findings", "set_aside")}})

    async def _rewrite(self, form: BriefForm, problem):
        """One small call: the brief, what the check said, and the facts that fix it. Nothing else."""
        from ..core.runtime import parse_call
        from .agent import form_tool
        messages = [{"role": "system", "content": REWRITE},
                    {"role": "user", "content": f"The brief:\n{form.model_dump_json(indent=1)}\n\nThe check said: {problem}"}]
        schema = form_tool(BriefForm, []).schema
        with trace.span("lead: rewrite brief", input=str(problem)):
            try:
                reply = await llm.complete(config.LEAD_MODEL, messages, tools=[schema], max_tokens=1200,
                                           reasoning_effort="low", tool_choice="required")
                args = (json.loads(reply.tool_calls[0].arguments) if reply.tool_calls
                        else (parse_call(reply.content) or (None, None))[1])
            except llm.BadRequestError as e:          # a hand-in under the wrong name, as in Think
                args = (parse_call(llm.failed_generation(e)) or (None, None))[1]
            except ValueError:
                args = None
        try:
            fixed = BriefForm(**args) if isinstance(args, dict) else None
        except ValidationError:
            return None
        if fixed is not None:            # an id the repair dropped, put back where it was
            fixed = self._tidied(fixed)
            for fid in dict.fromkeys([*form.findings, *form.set_aside]):
                if fid not in fixed.findings and fid not in fixed.set_aside:
                    used = fid in form.findings and fid not in getattr(problem, "may_move", ())
                    (fixed.findings if used else fixed.set_aside).append(fid)
                    trace.note("finding id put back after a repair", finding=fid)
        return fixed

    def _check_brief(self, form: BriefForm):
        if not form.answer.strip():
            raise ToolError("The answer is empty. Say what the figures show; if what was asked is not "
                            "published, say so and give the nearest figures that are.")
        done = self._citable()
        # span tests: on a trend question the lead twice wrote its brief straight from
        # the monthly profile, before giving any task; say what to do, not only what's wrong
        if not done and any(ch.isdigit() for ch in form.answer) and not self.findings:
            raise ToolError("You have no findings yet, and the numbers in a brief must come from findings. "
                            "Give the analysts their tasks first, with ask_analysts.")
        for fid in [*form.findings, *form.set_aside]:
            if fid not in done:
                raise ToolError(f"There is no finding {fid}. Findings: {', '.join(done) or 'none'}.")
        for fid in form.findings:
            # the span tests: shown this warning, the lead answered "Yes, they move
            # together very closely" -- a link true by definition is not a finding to rest on
            built = next((w for w in done[fid].flags if "TRUE BY DEFINITION" in w), None)
            if built:
                raise Rewrite(f"{fid} is a correlation true by definition ({built}): it is not a finding. "
                              f"Move {fid} from findings to set_aside, and say in the answer that the link holds by definition.",
                              may_move=[fid])
        if not form.cannot_tell.strip():
            raise Rewrite("cannot_tell is empty: say what these figures cannot tell. They show where and for "
                          "whom, not why.")
        # live run: the lead wrote that unemployment by gender in cities isn't
        # published -- it is -- having never asked; only the analysis server's refusal knows
        said_unpublished = UNPUBLISHED.search(plain(" ".join((form.answer, form.ruled_out, form.cannot_tell))))
        if said_unpublished and not self._refused_as_unpublished():
            # a wording fix by the small repair call, not a refusal to the lead: in the eval the
            # lead sent the same brief back until the run was stopped with none
            raise Rewrite(
                f"The brief says something isn't published (\"{said_unpublished.group(0)}\"), but nothing in this "
                "question shows that it isn't. Take that claim out, and say only what the findings show.")
        # only the findings' results and code's reruns of them: on live run 3 profiles were allowed
        # too, and three invented numbers passed because they happened to be in some profile
        cited = [i for f in done.values() for i in f.results + f.checked_with]
        check_numbers(self.analyses, cited, form.answer, form.ruled_out, form.cannot_tell)
        said = plain(" ".join((form.answer, form.ruled_out, form.cannot_tell)))
        # (which measure the figures are on is written into the brief by code: `figures_from`)
        # a state set apart as an outlier, named without saying so (span tests: "Andaman & Nicobar
        # recorded the highest... 16.4%", the warning passed over)
        for name in dict.fromkeys(n for i in cited for n in outliers_in(self.analyses.results.get(i, ""))):
            if plain(name) in plain(form.answer) and not any(w in said for w in OUTLIER_WORDS):
                raise Rewrite(f"The answer names {name}, which code set apart as a statistical outlier. "
                              "Say that its figure may rest on a small sample.")
        # a link true by definition, shown by any finding, is said, whichever findings the brief
        # cites (eval: barred from citing the flagged correlation, the lead cited top-
        # and bottom-3 state lists showing the same link, and answered "Yes")
        built = next((w for f in done.values() for w in f.flags if "TRUE BY DEFINITION" in w), None)
        if built and not any(w in said for w in DEFINITION_WORDS):
            why = built.split("TRUE BY DEFINITION (", 1)[-1].rsplit("): it is not", 1)[0]
            raise Rewrite(f"Code found this link true by definition: {why}. "
                          f"Say in the answer that it holds by definition, so it is not a finding about {ACROSS_PLURAL}.")
        # months MoSPI didn't publish, inside the figures the brief rests on (eval:
        # every result said "not published: 2026-03"; the brief didn't)
        rests_on = [i for fid in form.findings if fid in done for i in done[fid].results]
        # each skipped period with its table's frequency (a result's call names the table)
        skipped = sorted({(m, self._freq_of(i)) for i in rests_on for m in SKIPPED.findall(self.analyses.results.get(i, ""))
                          for m in SKIPPED_ONE.findall(m)}, key=lambda mf: mf[0])
        if skipped and not any(m in said or month_name(m, f) in said for m, f in skipped):
            first, freq = skipped[0]
            raise Rewrite(f"The {(freq or periods.of(first)).said} figures skip "
                          f"{', '.join(month_name(m, f).title() for m, f in skipped)}: "
                          f"{WORDS.publisher} didn't publish it. Say so in the answer.")
        # figures from both sides of a change of base (CPI's 2024 base holds the 2012 base's
        # figures, rescaled, before 2025): the answer says so, as the finding's claim must
        joins = sorted({y for i in rests_on for y in JOIN_NOTE.findall(self.analyses.results.get(i, ""))})
        if joins and not SAYS_JOIN.search(form.answer):
            raise Rewrite(f"The figures the answer rests on sit on both sides of {', '.join(joins)}, where "
                          f"{WORDS.publisher} changed the list of items and weights: say so in the answer, "
                          "and that part of the difference can come from that change, not from prices.")
        self._check_each_finding_used(form, done)
        return form

    def _check_each_finding_used(self, form: BriefForm, done: dict):
        """Every finding of this question is used or set aside, and a used one is used whole: each
        of its results gives the answer a figure, and each total code noted is given. Asked only
        by notes before, the brief writer left them out (final eval: 3 of 8 briefs said nothing
        of a finding; code's noted totals reached the brief 1 of 5 times, today's re-runs 0 of 2)."""
        own = [fid for fid, f in self.findings.items() if isinstance(f, Finding) and fid in done]
        said, problems = figures_in(form.answer), []
        only_unused, may_move = True, []
        for fid in own:
            if fid in form.findings and fid in form.set_aside:
                problems.append(f"{fid} is in both findings and set_aside: keep it in one.")
                only_unused = False
            elif fid not in form.findings and fid not in form.set_aside:
                f = done[fid]
                claim = "" if f.claim.startswith("no claim:") else f" Its claim: {f.claim}"
                problems.append(f"{fid} is in neither findings nor set_aside. Its task: {f.task.rstrip('.')}.{claim} Its figures:\n"
                                f"{_figures_text(f)}\nIf it holds and bears on the question, give in the answer what "
                                f"it adds, with its figures, and add {fid} to findings; if not, add {fid} to set_aside "
                                "and say in ruled_out, in words, why.")
        for fid in form.findings:
            f = done[fid]
            for rid in f.results:
                shown = figures_in(self.analyses.results.get(rid, "").partition("\n")[2])
                # a list of tables or a profile is no analysis: nothing of it has to be given
                if shown and not shown & said and not rid.startswith(("tables-", "profile-")):
                    may_move.append(fid)
                    problems.append(f"{fid} is in findings, but the answer gives none of the figures of its result "
                                    f"{rid}:\n{f.figures.get(rid) or compact(self.analyses.results[rid])}\n"
                                    f"Give in the answer what this result adds, with its figures; if nothing of {fid} "
                                    f"bears on the question, move {fid} to set_aside and say why in ruled_out.")
            # only a total code noted: a cut-short analyst's finding has no claim, so no such note
            noted = [w for w in f.flags if w.startswith(TOTAL_NOTE)]
            for rid, line in unsaid_totals(self.analyses, f.results, form.answer):
                if any(rid in w for w in noted):
                    problems.append(f"The answer gives groups from {rid} but not the total beside them: "
                                    f"{line.removesuffix(f' ({rid})')}. Give this total in the answer, as what "
                                    "the groups stand against.")
        # all in one repair call: saved briefs had up to 5 at once, and a hand-in gets REWRITES calls
        if problems:
            raise Rewrite("\n\n".join(problems), may_move=may_move, only_unused=only_unused)

    def _refused_as_unpublished(self) -> bool:
        """Whether this question has the server's word that something isn't published: a request
        refused as not published, or a result saying so (a series lists the months MoSPI didn't
        publish, "not published: 2026-03"; the eval's Q2 expects the brief to say it)."""
        refused = any(m.get("role") == "tool" and m.get("kind") not in (None, "ok")
                      and PUBLISHED_REFUSAL.search(m.get("content") or "")
                      for messages in self.transcripts.values() for m in messages)
        return (refused or bool(self.probed_unpublished)
                or any("not published" in text for text in self.analyses.results.values()))

    async def _probe_combination(self):
        """Ask the server, once, whether the groups this question's analyses asked for, taken
        together, are published: e.g. religion=Islam from one finding and state=Kerala from
        another (the eval's Q4: the lead knew from the tables list that the combination isn't
        published, planned the nearest figures, and was refused for saying so without proof).
        Code's own call: no tokens. Its refusal, if it is one, is the evidence."""
        merged: dict = {}
        for name, args in list(self.analyses.calls.values()):
            if name == "recheck" or not isinstance(args, dict) or not args.get("table"):
                continue
            if not isinstance(args.get("where") or {}, dict):
                continue                # several groups, each set on its own: not one combination
            where = merged.setdefault(args["table"], {})
            for k, v in (args.get("where") or {}).items():
                if k != "period" and k not in CATALOG.measures and v is not None and not isinstance(v, list):
                    where.setdefault(k, v)
        for table, where in merged.items():
            if len(where) < 2:
                continue
            try:
                await self.analyses.call("value", table=table, where=where)
            except ToolError as refused:
                if PUBLISHED_REFUSAL.search(str(refused)):
                    self.probed_unpublished = str(refused)
                    return

    def lead(self) -> Agent:
        """The planning lead as this investigation runs it (the span tests run its steps one at a
        time). Its budget leaves BRIEF_RESERVE for the brief step."""
        return Agent("lead", self._persona(), tools=self._tools(),
                     model=config.LEAD_MODEL, max_tokens=LEAD_REPLY, more_tokens=LEAD_MORE, max_tool_calls=12,
                     budget=QUESTION_BUDGET - BRIEF_RESERVE, answer_on_stop=False,
                     tool_timeout=900, shorten=("profile",), keep_recent=1, choose=self._next_step,
                     # the room the call's budget keeps for two profiles (tests/test_check.py): cut
                     # at the 1,500 every result had, no profile over it ever came back whole, and
                     # Q1's eval run got 3 of the 5 it asked for (2026-12-07)
                     result_tokens={"profile": 2 * PROFILE_READ},
                     when_stuck=("Act on it with a tool call. With no findings yet, give tasks with ask_analysts, "
                                 "including any check of what is published; once the findings answer the question, "
                                 "call ask_analysts with no tasks."))

    def brief_writer(self, budget=BRIEF_RESERVE) -> Agent:
        """The brief step's agent: no tools but the form, named on every try (Groq then refuses
        any reply that isn't the brief, and the runtime recovers one written under another name)."""
        return Agent("lead: brief", brief_persona(self.words) if self.words else BRIEF_PERSONA, tools=Registry(),
                     model=config.LEAD_MODEL, max_tokens=BRIEF_REPLY, more_tokens=BRIEF_MORE, max_tool_calls=4,
                     budget=budget, answer_on_stop=False, form_build=self._build_brief,
                     choose=lambda conversation: (FORM, True),
                     when_stuck=f"Hand in the brief now with {FORM}, from the findings above.")

    def brief_context(self) -> str:
        """What the brief step is shown before the question: an earlier question's brief and
        findings at a follow-up, what code found unpublished among the question's groups, the
        plan, and every finding in full (figures, reruns, warnings); tasks that came back empty
        are said as such."""
        lines = [follow_up_context(self.record), left_out_line(self.left_out), self.question_note]
        approaches = [p["approach"] for p in self.record.plan if p.get("approach")]
        if approaches:
            lines.append("The plan: " + " ".join(approaches))
        done = [f.text() for f in self.findings.values() if isinstance(f, Finding)]
        if done:
            lines.append("The findings:\n\n" + "\n\n".join(done))
        lines.append(each_finding_note([k for k, f in self.findings.items() if isinstance(f, Finding)]))
        # with the task's words: told only "f1", a brief wrote "f1" to the reader (Q4, 2026-12-17)
        tasks = self.record.tasks
        empty = [f"{fid}{f' (task: {tasks[fid].rstrip('.')})' if fid in tasks else ''}: the analyst could not finish "
                 f"({f.reason}); nothing from it can be cited, and that says nothing about whether the figures are "
                 "published." for fid, f in self.findings.items() if isinstance(f, Stopped)]
        if empty:
            lines.append("\n".join(empty))
        return "\n\n".join(p for p in lines if p)

    async def write_brief(self):
        """The brief, from the findings: one small conversation that must hand it in (its own
        budget: what the question has left, at least BRIEF_RESERVE); if that can't, code's
        (`code_brief`). Returns (BriefForm, by code), or (None, False) when there are no findings
        to write it from."""
        if not self._citable():
            return None, False
        budget = max(BRIEF_RESERVE, QUESTION_BUDGET - self.usage.total)
        form = await answer(self.brief_writer(budget), self.question, BriefForm, context=self.brief_context(),
                            transcript=self.transcripts.setdefault("lead: brief", []))
        if isinstance(form, Stopped):
            trace.note("brief written by code", stopped=form.reason)
            return self.code_brief(form.reason), True
        return form, False

    def code_brief(self, why="") -> BriefForm:
        """The brief code writes when the brief step couldn't hand one in: each finding's claim,
        checked when the analyst handed it in; a finding code handed in for a cut-short analyst
        gives its figures' lines instead. Said to be code's, not a weighing of the findings."""
        done = self._citable()
        said = []
        for fid, f in done.items():
            if f.claim.startswith("no claim:"):
                rows = [line.strip() for text in f.figures.values() for line in text.split("\n")[1:4] if line.strip()]
                said.append(f"{f.task}: {'; '.join(rows)}.")
            else:
                said.append(f.claim.rstrip(".") + ".")
        answer_ = ("The desk couldn't write a brief weighing these findings" + (f" ({why})" if why else "")
                   + "; what the analysts found: " + " ".join(said))
        return BriefForm(answer=answer_, findings=list(done), ruled_out="",
                         cannot_tell="These figures show where and for whom, not why; they were not weighed "
                                     "against each other in a written brief.")

    def _freq_of(self, result_id):
        """The frequency of the table a result was read from (its call's `table`), or None."""
        _, args = self.analyses.calls.get(result_id, (None, {}))
        table = args.get("table") or args.get("x_table") if isinstance(args, dict) else None
        return periods.of_name(table) if table else None

    def _persona(self) -> str:
        return lead_persona(self.words) if self.words else PERSONA

    def _tools(self) -> Registry:
        return Registry([self.analyses.tool("profile"), Tool(self.ask_analysts, name="ask_analysts", args=plan.Plan)])

    def _next_step(self, conversation) -> str | None:
        """The lead's fixed first steps: read profiles, then hand out tasks; after that, its own
        choice. Not in a follow-up whose earlier findings can be cited (they may answer it)."""
        if self.findings or self.record.earlier_citable:
            return None
        read = any(m.get("role") == "tool" and m.get("name") == "profile" and m.get("kind") in (None, "ok")
                   for m in conversation.messages)
        return "ask_analysts" if read else "profile"

    def context(self):
        """What the lead is shown before the question: the profiles by name and table, for a
        follow-up what code writes of the earlier question, and for a resumed question what it
        had found before it stopped -- all from the record. The profile list takes what room the
        rest leaves in the call (profile_list)."""
        rest = [left_out_line(self.left_out), self.question_note, follow_up_context(self.record), self.resume_context()]
        room = list_room(self._persona(), sent_tools(self._tools()), self.question or "", *rest)
        return "\n\n".join(p for p in [profile_list(self.tables, self.words, room, self.question or ""), *rest] if p)

    def resume_context(self) -> str:
        if not self.unfinished and not self.record.resumes:
            return ""
        lines = ["You were answering this question and had to stop partway. Carry on from what you "
                 "have: don't ask again for what these findings already show."]
        done = [f for f in self.findings.values() if isinstance(f, Finding)]
        lines += [f.short() for f in done] or ["No finding had come back yet."]
        if self.unfinished:
            lines.append("Tasks that didn't finish (give them again if you still need them):")
            lines += [f"- {task}" for task in self.unfinished.values()]
        return "\n\n".join(lines)

    def _prepare_resume(self):
        """A question carried on from its record: keep its findings, take out the tasks that
        never finished (they are listed for the lead instead), and keep the lead's earlier
        messages under their own name -- the new run starts a fresh conversation from the record
        rather than replaying a half-done one."""
        record = self.record
        self.unfinished = {fid: record.tasks.get(fid, "") for fid, f in record.findings.items()
                           if not isinstance(f, Finding)}
        for fid in self.unfinished:
            del record.findings[fid]
        if "lead" in record.transcripts:
            runs = sum(1 for k in record.transcripts if k.startswith("lead"))
            record.transcripts[f"lead, run {runs}"] = record.transcripts.pop("lead")

    async def run(self) -> Brief:
        events.emit("code_call", tool="tables")
        self.tables = await self.analyses.call("tables")
        brief = Brief(self.question)
        record = self.record
        self.unfinished = {}
        if record.resumes:
            self._prepare_resume()
        try:
            with meter.metered() as usage:
                self.usage = usage
                await self.choose_datasets()          # inside the meter: these calls are the question's
                await self.read_question()
                self.done = False
                stopped = await work(self.lead(), self.question, lambda: self.done, context=self.context(),
                                     transcript=self.transcripts.setdefault("lead", []))
                if stopped:
                    trace.note("planning stopped", reason=stopped)
                result, brief.by_code = await self.write_brief()
        finally:                    # also when stopped halfway: the record keeps what was spent
            record.usage = usage.summary()
            record.spent += usage.total
        brief.usage = record.usage
        brief.all_findings = dict(self.findings)
        record.finished = now()
        if result is None:
            brief.stopped = record.stopped = stopped or "no findings to write a brief from"
            record.status = "no brief"
            return brief
        cited = self._citable()
        brief.answer, brief.ruled_out, brief.cannot_tell = (without_ids(result.answer), without_ids(result.ruled_out),
                                                            without_ids(result.cannot_tell))
        brief.findings = [cited[f] for f in result.findings]
        used = {i for f in brief.findings for i in f.results + f.checked_with}
        brief.evidence = {i: self.analyses.results[i] for i in used}
        rests_on = brief.findings or [f for f in self.findings.values() if isinstance(f, Finding)]
        brief.figures_from = figures_from(self.analyses.results[i] for f in rests_on for i in f.results)
        note = not_comparable(brief.findings, self.analyses.results)
        if note:
            brief.answer = f"{brief.answer.rstrip()} {note}"
        record.brief = {"answer": brief.answer, "findings": list(result.findings), "set_aside": list(result.set_aside),
                        "ruled_out": brief.ruled_out,
                        "cannot_tell": brief.cannot_tell, "figures_from": brief.figures_from, "by_code": brief.by_code}
        record.status = "done"
        return brief


async def investigate(analyses, question=None, via="script", session=None, tags=(), record=None,
                      save=None) -> tuple[Brief, Investigation]:
    """One question, traced (core/trace.py): `brief.trace` is its trace. `record`, `save`: see
    Investigation (the API passes both; a script needs neither)."""
    investigation = Investigation(analyses, question, record=record, save=save)
    question = investigation.question
    with trace.Trace(question, via=via, session=session or investigation.record.conversation, tags=tags) as recorded:
        try:
            brief = await investigation.run()
        except Exception as error:
            recorded.finish("error", error=error)
            raise
        recorded.finish("no brief" if brief.stopped else "brief by code" if brief.by_code else "brief",
                        brief=None if brief.stopped else brief.text(),
                        stopped=brief.stopped)
    brief.trace = recorded.record
    return brief, investigation
