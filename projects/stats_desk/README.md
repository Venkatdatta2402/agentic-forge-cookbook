# Stats Desk

> Ask a question about India in plain English. A team of AI agents answers it from the government's
> published statistics, and code checks every number before you see it.

![Python](https://img.shields.io/badge/python-3.13-blue)
![Datasets](https://img.shields.io/badge/datasets-7-orange)
![Figures](https://img.shields.io/badge/published%20figures-1%2C041%2C634-orange)
![Model](https://img.shields.io/badge/model-gpt--oss--120b%20on%20Groq-555)

India's statistics ministry (MoSPI) publishes jobs, prices, GDP, industry and household spending as
thousands of tables. Finding the right one, reading it correctly and not comparing two things that
can't be compared is slow work for a person, and a chatbot asked the same question can make numbers
up.

Stats Desk splits the work. **The AI decides what to look at. Ordinary code does every calculation
and checks what the AI wrote.** Every number in an answer has to be in a published table, or worked out
from one by code; if it isn't, the answer is sent back.

**Contents:** [One question, start to finish](#one-question-start-to-finish) ·
[What you can ask](#what-you-can-ask) · [How it works](#how-it-works) ·
[What keeps the answers honest](#what-keeps-the-answers-honest) · [Quick start](#quick-start) ·
[How well it works](#how-well-it-works) · [Project layout](#project-layout) ·
[More documents](#more-documents)

---

## One question, start to finish

**"Are graduates more likely to be unemployed than others?"** This is a real run. The picture shows
it 1 minute 40 seconds in, with three analysts at work:

![A question being answered: the lead at the top, three analysts below it, the analysis server at the bottom, and a live log on the right](docs/run.png)

1. **The right data is picked.** Small AI calls choose the jobs survey out of seven datasets, and
   the unemployment rate out of its indicators.
2. **The lead plans.** It reads a short summary of the unemployment figures and hands out three
   tasks: graduates against other education levels, how that changed since last year, and how it
   differs by state.
3. **Three analysts work at the same time.** Each picks analyses ("the gap between these two
   groups") and code computes them from the published tables.
4. **Code catches a mistake.** Analyst 2 wrote two numbers it had worked out itself, 1.7 and 0.1.
   Neither was in the results it cited, so code sent the finding back (the red text in the log).
5. **Code checks the findings.** It repeats each analysis for the year before, and warns that the
   first finding left out the figure for everyone, 3.1%. (Analyst 2 later used up its token allowance,
   so code handed in its figures without a conclusion.)
6. **The brief is written**, with that 3.1% now in it:

> **Yes.** In the latest annual PLFS (2025, usual status PS+SS) the unemployment rate for graduates is
> 11.2% overall, compared with 3.1% for the whole population and far lower rates for lower education
> levels (e.g., 0.3% for not-literate, 0.6% for primary, 1.6% for middle, 2.1% for secondary, 4.7% for
> higher-secondary and 6.9% for diploma/certificate). The gap is especially large for women (17.4% for
> female graduates vs 9% for male graduates).
>
> **What these figures cannot tell:** These figures show the prevalence of unemployment among different
> education groups, but they cannot explain why graduates have higher unemployment; they do not
> indicate causal factors.
>
> **Figures from:** unemployment rate (UR), annual, 2025, usual status (PS+SS)

It took 2 minutes 39 seconds, most of it spent waiting for the free AI tier's limit of 8,000 tokens a
minute. It used 52,474 tokens: free on that tier, about $0.009 if paid for.

## What you can ask

| Dataset | What it covers | Period held | Try |
|---|---|---|---|
| **PLFS** | jobs: unemployment, participation, earnings, kinds of work | 2017-18 to November 2026 | *Where in India are women least likely to be in the labour force?* |
| **CPI** | consumer prices | to October 2026 | *Which states have the highest inflation now?* |
| **CPIALRL** | prices for farm and rural labourers | to October 2026 | *Which prices have risen most for rural labourers in the past year?* |
| **WPI** | wholesale prices | to October 2026 | *Is wholesale inflation rising or falling?* |
| **IIP** | industrial production | 2012-13 to October 2026 | *How fast is industrial production growing?* |
| **NAS** | GDP, national income, state economies | 1950-51 to September 2026 | *Which states have the highest income per head?* |
| **HCES** | what households spend | 2022-23 and 2023-24 | *How much more do people in cities spend than people in villages?* |

You can then ask a follow-up ("is it the same in rural areas?"), which starts from what was already
found.

**What it won't do:**

- **Say why.** The tables show where and for whom, not causes. Every answer says what it can't tell.
- **Forecast, or fill a gap.** If MoSPI didn't publish a month, the answer says so.
- **Answer from general knowledge.** Outside these seven datasets, it has no figures to answer with.

## How it works

```mermaid
flowchart TB
    M["MoSPI<br/>official statistics"] -->|daily job, no AI| R[("Release files<br/>133 tables and a short<br/>profile of each")]
    Q["Your question"] --> P["Pick the datasets<br/>and indicators"]
    P --> L["Lead<br/>reads profiles, plans tasks"]
    L -->|one task each| A["Analysts<br/>up to 4 a question, run in parallel"]
    A <-->|choose an analysis,<br/>get figures back| S["Analysis server<br/>code computes"]
    R --> S
    A --> C["Code checks<br/>repeats each analysis, adds warnings"]
    C -->|more to find out| L
    C -->|enough| B["Brief writer"]
    B --> K{"Every number<br/>backed by a result?"}
    K -->|no: fix it| B
    K -->|yes| O["Your answer, with<br/>the figures behind it"]
```

There are two halves, and they meet only at the release files:

- **Before any question** a daily job with no AI downloads what's new from MoSPI, checks it, and
  stores it. For each table it also writes a **profile**: a short summary of what stands out (highest,
  lowest, biggest gaps, what changed).
- **For each question** the lead reads the profiles that matter and directs up to four analysts. The
  agents never contact MoSPI and never see raw rows, only the results of analyses.

The analysis server is an [MCP](https://modelcontextprotocol.io) server with 12 read-only analyses.
The agents, their loop and the checks are written from scratch with no agent framework, using the
ideas built up in [this repo's chapters](../../README.md).

[DESIGN.md](DESIGN.md) explains each part and why it was built that way.

## What keeps the answers honest

| What could go wrong | What code does about it |
|---|---|
| A number is made up | Every number in a finding or an answer must be in a result it cites, or it is sent back |
| An AI does arithmetic | Not accepted: differences, averages and trends come from the analysis server |
| Figures that can't be compared are compared | Mixing survey measures, or yearly and monthly figures, adds a note to the answer; crossing a change of base year must be said |
| A pattern holds in one year only | Each analysis is repeated for another period where there is one, and a result that reverses gets a warning |
| A tiny state looks like the worst one | Statistical outliers are set apart, and an answer that names one must say so |
| Two things move together only because one is calculated from the other | Marked "true by definition", and can't be presented as a finding |
| "Not published" is claimed wrongly | Accepted only if the analysis server really refused that combination |
| The AI can't finish the answer | Code writes a plain one from the findings, and marks it as code's |

## Quick start

You need [uv](https://docs.astral.sh/uv/) and, to ask questions, a free
[Groq key](https://console.groq.com/keys). The data is in the repository (about 300 MB), so there is
nothing else to download.

```bash
cd projects/stats_desk
uv sync
uv run pytest -q          # offline: no key, no tokens
```

**On the web page** (you watch the agents work, as in the picture above):

```bash
uv run uvicorn stats_desk.api.app:app --port 8080
```

Open <http://localhost:8080>, choose **My Groq key**, paste your key and ask. The key is used for that
question only, and is never saved or logged. Keep the page open until the answer is ready: closing it
stops the question.

**In the terminal**: copy `.env.example` to `.env`, set `GROQ_API_KEY`, then:

```bash
uv run python scripts/ask.py "How much more do people in cities spend than people in villages?"
```

**What to expect:** a question uses roughly 20,000 to 55,000 tokens and takes one to three minutes or
more. Groq's free tier allows 200,000 tokens a day, so about four questions.

**To keep your answers after a restart**, set `STATS_DESK_STORE=file` before starting the page
(PowerShell: `$env:STATS_DESK_STORE = "file"`). Each answer then reopens at its own link, where
**Replay how it ran** plays the agents' work back, using no tokens. Every other setting is explained in
[.env.example](.env.example).

## How well it works

The final test was 8 questions, 7 of them never used while building. They were chosen to include
traps, such as a question that assumes something false. Full report:
[runs_2026-12-10_final.md](evals/reports/runs_2026-12-10_final.md).

| | Result |
|---|---|
| Questions that got an answer | 8 of 8 (a first test a month earlier: 2 of 5, on other questions) |
| Conclusion, marked by hand | **5 right, 3 partly right, 0 wrong** |
| Answers containing a number not in any result | **0 of 8** |
| The right dataset and indicators picked | 8 of 8 (2 also picked a dataset they didn't need) |
| Traps handled | 12 of 13 |
| Key figures from the answer key included | 7 of 15 |
| Average cost | 42,977 tokens: free, or about $0.0075 if paid for |

**How to read this.** Each question was run once, so this is a sample and not a success rate. The
weak spot is completeness: answers were mostly right but often left out a useful figure, such as how
a gap had changed since last year. The worst case was the question about the economy since Covid,
which stopped at 2023-24 and didn't mention that the base year had changed. The step that writes the
answer was tightened after this test; that step was then tested on its own, but the full set of
questions hasn't been run again.

## Project layout

```
stats_desk/
├── src/stats_desk/
│   ├── datasets/    one description file per dataset, and how to add another
│   ├── release/     download from MoSPI, check, store, write profiles (no AI)
│   ├── analysis/    the analysis server: 12 analyses over the stored tables
│   ├── agents/      the lead, the analysts, the checks, the brief
│   ├── core/        model calls, the agent loop, rate limits, tracing
│   └── api/         the web page and API, keys, saved answers
├── scripts/         ask a question; run the data job; draft a new dataset
├── evals/           test questions, saved runs, scoring, reports
├── data/            raw downloads, release files, profiles as readable text
└── tests/           449 offline tests
```

## More documents

- [DESIGN.md](DESIGN.md): the architecture, and the reason and evidence for each design choice.
- [Adding a dataset](src/stats_desk/datasets/README.md): MoSPI serves 34 datasets and this holds
  seven. Two of the seven needed only a description file and no code.
- [NOTES.md](NOTES.md): the full working notes from the build.

The figures are MoSPI's. This is an independent project and not an official MoSPI service.
