# Stats Desk: design

How the system is built, and why it is built that way. For what it does and how to run it, start with
the [README](README.md). For the measurements and dead ends behind these decisions, see
[NOTES.md](NOTES.md).

**Contents:** [1 The idea](#1-the-idea) · [2 The system in one picture](#2-the-system-in-one-picture) ·
[3 The data](#3-the-data-prepared-before-any-question) · [4 The analysis server](#4-the-analysis-server) ·
[5 A question, step by step](#5-a-question-step-by-step) · [6 The checks](#6-the-checks) ·
[7 Tokens and limits](#7-tokens-and-limits) · [8 Serving](#8-serving) ·
[9 Design choices](#9-design-choices-and-the-evidence-for-them) · [10 Testing](#10-testing-and-evaluation) ·
[11 Known limits](#11-known-limits) · [12 Where to find it](#12-where-to-find-it-in-the-code)

---

## 1. The idea

Official statistics are hard to answer questions from, for three reasons:

- **There are too many tables.** The seven datasets held here make 133 tables and about a million
  figures. No model can read them all for one question.
- **They are easy to misread.** The same survey publishes unemployment on two measures (3.1% and 5.3%
  for the same year). Education is published for ages 15 and above only. Price indices change their
  base year.
- **A fluent wrong answer looks the same as a right one.** A language model will happily subtract two
  rates wrongly, or fill in a month that was never published.

One rule follows from this, and it shapes everything else:

> **The model decides. Code computes and checks.**

| Who | Decides or does |
|---|---|
| **Code, before any question** | downloads, cleans and checks the tables; writes a profile of each |
| **Lead** (AI) | which patterns matter for this question, what to find out, when there is enough |
| **Analysts** (AI) | which analysis answers their one task, and one sentence on what it shows |
| **Analysis server** (code) | every figure, difference, average, rank and trend |
| **Checks** (code) | whether each number is backed, whether a finding holds elsewhere, what to warn about |
| **Brief writer** (AI) | how the findings answer the question, and what they can't tell |

Words used below:

| Word | Meaning |
|---|---|
| **Release file** | one dataset's cleaned tables, in one read-only DuckDB file |
| **Profile** | a short text, written by code, of what stands out in a table |
| **Task / finding** | what the lead asks an analyst / what comes back: one sentence, and the results it rests on |
| **Result** | the output of one analysis, kept under an id such as `gap-59ba0a` |
| **Brief** | the final answer, with its findings and figures |

## 2. The system in one picture

```mermaid
flowchart TB
    subgraph before["Before any question: no AI, no tokens"]
        MO["MoSPI's official<br/>MCP server"] --> J["Release job<br/>daily, GitHub Actions"]
        D["Dataset descriptions<br/>datasets/*.toml"] --> J
        J --> RF[("Release files<br/>tables, cards, profiles")]
    end

    subgraph each["For each question"]
        UI["Web page / API"] --> PK["Pick datasets, groups<br/>small AI calls"]
        PK --> LE["Lead<br/>plans, then judges findings"]
        LE -->|"tasks, in parallel"| AN["Analysts<br/>one task each"]
        AN --> CH["Code checks<br/>rerun and warn"]
        CH -->|claim and warnings| LE
        LE -->|planning done| BW["Brief writer"]
        BW --> BR["Brief"]
    end

    AS["Analysis server<br/>MCP, read-only, 12 analyses"]
    RF --> AS
    AN <--> AS
    CH <--> AS
    BW -.->|its numbers are checked<br/>against the saved results| AS
    BR --> ST[("Store<br/>one record per question")]
```

The two halves share only the release files. So answering never depends on MoSPI being up, and if a
download fails a check, the last good release stays in use.

## 3. The data, prepared before any question

### What MoSPI's data is like

MoSPI publishes through its own MCP server, with no sign-in. Four facts about it shaped the design:

- **Each row is already an estimate** (a rate, an index, an amount) for one combination of fields, not a
  survey response. Rates can't be averaged into a total, because groups differ in size. MoSPI's own
  total rows have to be used.
- **Only some combinations are published.** Unemployment by religion exists, and by state, but not by
  religion and state together.
- **Its errors can look like successes**, its definitions are sometimes wrong, and it limits how fast
  you can ask.
- **Datasets differ**: calendar, July–June, August–July and April–March years; rates, indices, shares and
  rupee amounts; two or more base years side by side.

### One description per dataset

Everything particular to a dataset is in one file, such as
[`cpi.toml`](src/stats_desk/datasets/cpi.toml): its fields and totals, its indicators with their units
and meanings, the words people use for them, what can't be compared, and example questions. The same file
drives the download, the checks, the analyses, the agents' instructions and the web page. This is usually
called a *semantic layer*.

Rows with quirks that a description can't express get a small source module. Five of the seven datasets
have one; HCES and CPIALRL need none.
[Adding a dataset](src/stats_desk/datasets/README.md) has the steps, including a tool that drafts the
description from MoSPI's own metadata.

### The build

1. **Fetch** what's new. A few small requests per dataset show whether anything is.
2. **Clean** it into tables with one spelling per state, sector and so on, across datasets.
3. **Check** it. Each total must lie between its parts, and shares must add to 100. An unknown field or
   name stops the build.
4. **Store** each table with a **card**: its values, totals, and which fields are published together, all
   worked out from the rows themselves.
5. **Profile** each table, using the same code the agents' analyses use, so the two can't disagree.

If MoSPI revises a figure, its new figure replaces ours and the change is logged in
`data/raw/REVISIONS.md`. Each release carries a fingerprint of all its figures (`data 0e1473`), so a
saved answer can always be tied to the exact data it came from.

### What a profile looks like

```
PROFILE cereals consumed per person (kg), August-July years, 2023-24
by sector (all households): rural 9.352 kg, urban 8.022 kg
by cereal (All India), sector = rural: Rice 5.065 kg, Wheat 3.92 kg, Coarse Grains 0.353 kg, ...
since 2022-23, by sector: rural -0.261, urban -0.025
```

A profile is typically about 400 tokens, whether its table has a hundred rows or a hundred thousand. It
tells the lead where to look. It is never evidence: a number in an answer must come from an analysis.

## 4. The analysis server

The agents' only way to a figure is a fixed menu of analyses, served over MCP and read-only:

| Analysis | Answers |
|---|---|
| `tables`, `profile` | what is held; what stands out in it |
| `value` | one or more published figures |
| `compare` | every group of a field, ranked, against the total |
| `gap` | one group minus another, here and across a third field, and whether it widened |
| `change` | against the previous period and a year earlier |
| `series`, `average`, `trend` | one figure over time: described, averaged over a stretch, or judged rising, falling or no clear trend |
| `relate` | whether two figures move together, for example across states |
| `join` | figures from different tables or datasets, side by side |
| `drill` | which split shows the biggest differences |

A thirteenth tool, `recheck`, repeats an analysis for another period or measure. Only code calls it.

Each result says exactly what it is, in its first line:

```
unemployment rate (UR), annual, 2025 | usual status (PS+SS) | age 15 years and above | everyone, All India
```

**Refusals teach.** A request for something unpublished is refused with what *is* published ("published
together: education x gender x sector x state; …"). If only an age group or measure is off, the nearest
published one is used, with a note that the analyst must repeat in its finding.

**Mistakes and bugs are kept apart.** The model's mistakes come back to it as advice. A bug in our own
code is logged and never shown to the model as if it were a fact about the data.

## 5. A question, step by step

```mermaid
sequenceDiagram
    participant U as You
    participant C as Code
    participant L as Lead
    participant A as Analysts
    participant S as Analysis server
    participant B as Brief writer

    U->>C: question
    C->>C: pick datasets and indicator groups (small AI calls)
    C->>L: question and a list of relevant profiles
    L->>S: read profiles
    L->>C: plan: approach, tasks now, tasks for later
    C->>C: is every task's combination published?
    par each task
        C->>A: one task and the tables it needs
        A->>S: analyses
        A->>C: finding: one sentence and result ids
        C->>S: rerun in another period or measure
    end
    C->>L: claims and warnings
    Note over L,A: more tasks, or done
    C->>B: question, plan, every finding in full
    B->>C: brief
    C->>C: check it, with small repairs if needed
    C->>U: answer, findings, figures, what it can't tell
```

1. **Pick.** The model ticks the datasets that could bear on the question, and then the groups of
   indicators inside them. The lead is shown only those.
2. **Plan.** The lead must read profiles first, then give a plan: its approach in a sentence or two,
   up to three tasks that can run now, and tasks that depend on their answers. Tasks are plain sentences.
3. **Check the plan.** Code looks up the groups each task names. If they aren't published together, the
   task is refused with the nearest thing that is, before an analyst spends anything on it.
4. **Investigate.** One analyst runs per task, all at once. Each sees only its own task and the tables
   for it. It hands in one sentence and the ids of its results. Code adds the figures.
5. **Check the findings.** Code reruns each analysis and attaches warnings ([section 6](#6-the-checks)).
6. **Decide.** The lead reads claims and warnings, then gives more tasks (four at most in all) or stops.
7. **Write.** A separate, small conversation writes the brief from all the findings. Each one must be
   used, or set aside with a reason.
8. **Finish.** Code adds which table, period and measure the figures are from, and a note if they can't
   be compared directly.

**It always ends.** An analyst that runs out of tokens has its figures handed in by code, marked as cut
short. If the brief writer can't produce a brief that passes, code writes a plain one from the findings
and marks it. Only a question with no findings at all ends without a brief, or one that is stopped because
the page was closed or the key's daily allowance ran out, and those can be resumed.

**Everything is in one record:** tasks, findings, results, each agent's messages, the brief, and what it
cost. It is saved as the question runs, so it can be resumed, followed up or inspected later.
A follow-up starts from the earlier findings, and can cite them without looking them up again.

## 6. The checks

The checks are code. They cost no tokens and can't be skipped by a model.

| When | Check | If it fails |
|---|---|---|
| Plan handed in | The groups a task names are published together | The task is refused, with the nearest that is |
| Finding handed in | Every number in the sentence is in the results it cites | Sent back, naming the numbers |
| | It names the age group or measure if the nearest one was used | Sent back |
| Finding accepted | Does the result hold in another period, and on the other measure? | Warning if it reverses or halves |
| | Groups differing in more than one way; small-state outliers; links true by definition; words claiming a cause; a missing total | Warning to the lead and brief writer |
| Brief handed in | Every number is in a finding's results or its reruns | Back to the writer |
| | Every finding is used or set aside, and noted totals are given | Repair |
| | Outliers, missing months and a change of base year are mentioned; links true by definition are called that | Repair |
| | "Not published" is said only if the server refused it | Repair |

A **repair** is a small extra call that sees only the brief and the problem, at most twice. That is
cheaper than asking the writer again with everything in view.

**What the number check doesn't do:** it proves that a number exists in the cited results, not that the
sentence around it is right. "18.9%" given for men instead of women would pass. The labels code writes
next to each figure make this easier to spot, but don't prevent it.

## 7. Tokens and limits

The system was built for Groq's free tier: 8,000 tokens a minute, 8,000 in one request and 200,000 a day
for each organisation. The request limit matters most. The lead's instructions, its tools, the list of
profiles and two open profiles must all fit in 8,000.

| Budget | Tokens |
|---|---|
| One question | 60,000, of which 5,000 is kept for the brief |
| One analyst | 16,000 |
| One follow-up's memory of the earlier question | 1,500 |

What keeps context small:

- **Only what the question needs.** Picking datasets and indicators first means a call grows with the
  question, not with the amount of data held.
- **No raw rows.** Agents see results and profiles only.
- **Things leave when they're finished with.** Profiles shrink to two lines once findings arrive.
- **Separate conversations.** An analyst never carries the lead's messages, and the brief writer starts
  fresh.

A test ([`test_check.py`](tests/test_check.py)) adds up the largest lead call for the datasets held, so a
new dataset that would overflow it fails before any tokens are spent.

**The governor** ([`governor.py`](src/stats_desk/core/governor.py)) makes calls wait for room instead of
failing. It treats Groq's limit as a bucket that refills steadily, with one bucket per key and model.

## 8. Serving

A FastAPI app serves the page and the API, and starts one analysis server that all its questions share.

| Request | Does |
|---|---|
| `POST /questions` | runs a question, sending each step as it happens (server-sent events) |
| `POST /briefs/{id}/resume` | carries on a question that stopped |
| `GET /briefs/{id}`, `/briefs/{id}/steps` | a saved answer, and the steps it took |
| `GET /profiles`, `/examples`, `/free`, `/health` | free to call: no key, no tokens |

**Keys.** A visitor brings their own Groq key, which is held in memory for that question and never stored
or logged. The site can also offer a few free questions a day on keys of its own. Visitors are counted by
a hash of their address, and the address isn't kept. One question runs per key at a time.

**Stopping.** Closing the page stops the question. The host only keeps a machine alive while a request is
open, so a question left running would be cut off anyway. What it found is saved and can be resumed.

**Storage.** Three interchangeable stores pass the same tests: memory (the default), files on disk, and
Azure Cosmos DB. A saved answer opens only by its unguessable link, unless marked as a public example.

**Hosting.** The design target is Azure Container Apps, which shuts down to nothing when idle, with
Cosmos DB's free tier. The release files are read-only inside the Docker image. Pushing to `main` runs
the tests, builds the image and deploys it. The daily data job does the same when MoSPI publishes
something new.

**Tracing.** Every model call and analysis is recorded with its tokens, time and any error, and sent to
Langfuse if its keys are set.

## 9. Design choices, and the evidence for them

The token and pass counts below come from this project's own runs. Most are small samples, enough to
choose between two options but not to state a general rate.

### The data

**Store the data instead of letting agents call MoSPI.**
*Why:* a live call is slow and limited, returns large pages, and can return an error that looks like a
success. *Evidence:* in the first version, agents called MoSPI and used 16,000–30,000 tokens on one task,
mostly working out its codes. *Cost:* only stored datasets can be answered from.

**A fixed menu of analyses, not free SQL.**
*Why:* SQL would let a model average rates or mix measures and get a believable number. In a fixed menu
those rules live in code. *Cost:* a question needing a new kind of calculation needs a new analysis.

**Code-written profiles to start from.**
*Why:* the lead needs to know what's interesting without reading the table. Because code writes them, they
cost no tokens, and the same data always gives the same text.

**One description file per dataset.**
*Why:* facts about the first dataset had spread through the code and prompts. *Evidence:* moving them into
one file changed no output (512 saved outputs were byte-identical), and later datasets reused everything.

### The agents

**A lead with analysts, instead of one agent.**
*Why:* each analyst has a small, clean context, and a question can be split into independent parts.
*Cost:* on a free key it is hardly faster, since all of them share one allowance per minute.

**Analysts are identical, not specialists.**
*Why:* with every table described the same way, a "jobs analyst" and a "prices analyst" would differ only
in which tables they are shown, and code already chooses that.

**Code runs tasks in parallel, not the model.**
*Evidence:* told to call analysts several times in one turn, the model made one call at a time in both
test runs. Now it hands over a list, and code starts them together.

**Code checks instead of a "skeptic" agent.**
*Evidence:* an AI reviewer caught nothing in the first two runs and used about 45% of the tokens. Code now
does the mechanical part of that job, and the lead and brief writer do the judging.

**Plans in plain sentences, not structured fields.**
*Evidence:* asked for a field per group, the model invented field names (Groq rejected 5 calls), or filled
in the sentence and left the fields empty, so the check had nothing to check. Plain-sentence tasks
worked 3 times out of 3. Code reads the group names out of the sentence instead.

**A separate step to write the brief.**
*Evidence:* 7 of 39 test runs had ended with no answer, 4 of them with every finding already in hand. The
planning conversation had hit some limit first. In the final test, 8 of 8 gave an answer.

**The larger model, gpt-oss-120b, throughout.**
*Evidence:* the smaller gpt-oss-20b failed the analyst's workflow 4 times out of 4, and 120b followed it 5
out of 5. On sorting out which groups a sentence means, 120b got 162 of 164 right.

### Running it

**A refilling bucket for the rate limit.**
*Evidence:* the first version treated the limit as a fixed 60-second window, and one analyst run spent 415
of its 425 seconds waiting. Groq actually returns tokens continuously. Modelling that cut the run to 78
seconds.

**One record per question.**
*Why:* separate objects for findings, results and messages left follow-ups with too little to build on.
With one record, every agent's context is a view of it, built by code.

**No Redis or other cache.**
*Why:* a question takes minutes, so saving milliseconds doesn't matter, and answers need permanent storage
anyway.

**No agent framework.**
*Why:* this project is part of a [cookbook](../../README.md) that builds these pieces by hand to understand
them. It also let the loop handle this model's quirks directly, such as calling a tool by the wrong name
with the right contents.

## 10. Testing and evaluation

| Level | What | Cost |
|---|---|---|
| **Offline tests** | 449, with a scripted model and real published figures | free; run on every deploy |
| **Step tests** (`evals/spans.py`) | one step run live from a fixed starting point | a few thousand tokens (2,000–7,000 for the brief) |
| **Full runs** (`evals/collect_runs.py`) | a whole question | about 43,000 tokens |

A step test points at the step that failed, and can be repeated. A full run can't do either cheaply, so
full runs are kept for measuring and not for debugging.

The question set has 15 questions. Q1–Q8 were used while building, and Q9–Q15 were held out. They cover
gaps, trends, comparisons, something not published, and traps: a link true by definition, a one-year
pattern, a small-state outlier, a cause that can't be shown, a change of base year and a false premise.

**Scoring** is by code where possible: were the answer key's figures given, are all numbers backed, was
the trap handled, what did it cost. Whether the plan and the conclusion were right is marked by hand with
a written reason. No AI judge is used. Tests rerun the answer key against the data, and also make sure the
test questions haven't leaked into any prompt.

The results are in the [README](README.md#how-well-it-works), and every report is in
[`evals/reports/`](evals/reports/).

## 11. Known limits

- **Small test sample.** Each question in the final test was run once. How often the same question gets the
  same quality of answer hasn't been measured.
- **Answers leave things out.** In the final test they included 7 of 15 key figures. Checks added since
  then require every finding to be used or set aside, but no full test has been run with them.
- **Analysts sometimes run out of tokens**, usually by looking figures up one at a time. Their figures
  are kept, but without a conclusion.
- **A right number can carry a wrong label** ([section 6](#6-the-checks)).
- **No measure of uncertainty.** The data held has no margins of error, so the system can't say whether a
  small difference is meaningful. `trend` compares movement with the usual month-to-month scatter, and
  never says "significant".
- **Tuned to one model.** Budgets and recovery steps fit gpt-oss-120b on Groq's free tier. Another model
  would need the step tests run again.
- **Seven of MoSPI's 34 datasets.**

## 12. Where to find it in the code

| To understand | Read |
|---|---|
| The whole question, start to finish | [`agents/lead.py`](src/stats_desk/agents/lead.py): `Investigation.run` |
| What an analyst sees and hands in | [`agents/analyst.py`](src/stats_desk/agents/analyst.py) |
| Picking datasets and indicators | [`agents/choosing.py`](src/stats_desk/agents/choosing.py) |
| Reruns and warnings | [`agents/checks.py`](src/stats_desk/agents/checks.py) |
| The checks on the brief | [`agents/lead.py`](src/stats_desk/agents/lead.py): `_check_brief` |
| The saved record | [`agents/record.py`](src/stats_desk/agents/record.py) |
| The analyses, and the server | [`analysis/analyses.py`](src/stats_desk/analysis/analyses.py), [`analysis/server.py`](src/stats_desk/analysis/server.py) |
| The number check | [`analysis/client.py`](src/stats_desk/analysis/client.py) |
| The agent loop | [`core/runtime.py`](src/stats_desk/core/runtime.py) |
| Rate limits | [`core/governor.py`](src/stats_desk/core/governor.py) |
| Building a release | [`release/builder.py`](src/stats_desk/release/builder.py), [`release/store.py`](src/stats_desk/release/store.py) |
| The daily job | [`release/update.py`](src/stats_desk/release/update.py), [`scripts/release.py`](scripts/release.py) |
| Keys, running and stopping questions | [`api/desk.py`](src/stats_desk/api/desk.py) |
| Settings | [`config.py`](src/stats_desk/config.py), [`.env.example`](.env.example) |
