# Stats Desk: working notes

The notes kept while building, in the order things were decided: measurements, what was tried and
dropped, and what each dataset taught (3.4). Parts describe earlier versions and are kept as they
were written. For the system as it is now, read [DESIGN.md](DESIGN.md); to use it,
[README.md](README.md).

> An AI analyst for India's official statistics. When MoSPI publishes new data, code builds a
> **profile** of it: where it's high, where it's low, which gaps change across which groups,
> what moves together, what changed. When someone asks a question, a team of agents reads the
> profiles, picks the patterns that bear on it, forms hypotheses, tests them with drill-downs,
> has a skeptic try to break each finding, and writes a brief, with every number traceable to
> a published MoSPI figure.

Status: **profiles built and tested; investigation layer being rebuilt on top of them.**
Section 12 says what exists and what doesn't. Numbers marked *measured* come from runs on the
live services; numbers marked *estimate* do not yet.

---

## 1. The idea, as one trace

```
MoSPI publishes PLFS for a new month/year
  └─ code (no AI): fetch every published table → PROFILE (stats, interactions, correlations,
                    changes, data checks) → ~600 tokens per indicator for the agents

A user asks: "Why are young women in cities struggling to find work?"
  LEAD reads the unemployment and participation profiles and picks what bears on it:
     · urban youth unemployment: women 18.9%, men 11.8% (2025, usual status)
     · the women-minus-men gap is +7.1 in cities, +0.4 in villages      (an interaction)
     · women's participation 40.0% vs men's 79.1%
  LEAD forms hypotheses, e.g.
     H1 "the gap is about education: more young urban women are graduates, and graduates
         have higher unemployment"  → drill: unemployment by education x gender, urban
     H2 "it's seasonal or a one-year blip"  → check the monthly series and 2024
  ANALYSTS carry out the lead's tasks, several at once when independent (code computes)
  SKEPTIC tries to break each finding: another measure? a small group? true by definition?
          a cause read into a correlation?
  LEAD writes the BRIEF: findings with their evidence tables, what was ruled out, what the
       data can't tell
```

The figures in this trace are real (profiles of 2025, measured). The hypotheses are examples
of what the lead would form; their answers are not known until it runs.

**Who decides what:**

| Who | Decides |
|---|---|
| Code (profiles) | nothing: computes every published combination the same way for every release |
| Lead | which patterns matter for this question, which hypotheses to test, in what order, when to stop |
| Analysts | how to carry out the lead's task: which tables, which splits, which analysis |
| Skeptic | what could make a finding wrong, and whether it survives |
| Code (gate) | whether each number in the brief is backed by a published figure |

---

## 2. The data: what we verified about MoSPI

All verified with live calls (2026-11-07 to 11-09), mostly on PLFS (the labour force survey).

| Fact | Evidence |
|---|---|
| MoSPI's official MCP server `mcp.mospi.gov.in/mcp`: no sign-in, 4 tools, 31 datasets | connected with the repo's MCP client |
| Rows are **published estimates**, not records: no IDs, one row per combination of fields | every row unique by its fields; 0 duplicates |
| Filters **select stored rows**; nothing is computed per request | leaving gender out returns male, female AND person; unpublished combinations (monthly by state) don't exist |
| Monthly PLFS is a **complete grid** (month x age x gender x sector) | 216 of 216 combinations |
| Annual PLFS is **several published tables**, 0.4% of the full grid | religion and social group only at All India, never with each other or education |
| Totals are rows: `person`, `rural + urban`, `All India`, `all` (empty = `all`) | each lies between its parts in **100%** of groups (e.g. gender 1,598/1,598) |
| **No total**: weekly status (CWS vs PS+SS are two measures), year, month | CWS >= PS+SS in 638 of 660 pairs: different measures, never mixed |
| Age bands overlap (15-29 inside 15+ inside All ages) | 15+ and All ages differ by <= 0.2 points for UR |
| Education tables leave age empty; they cover **15+** | their total equals the 15+ figure (LFPR 59.3 = 15+, not 44.9 All ages) |
| Monthly PLFS uses the **weekly measure (CWS)** | 2025 monthly UR averages 5.2%; annual CWS 5.3%, PS+SS 3.1% |
| MoSPI's definition text is unreliable | the UR definition is a copy of the LFPR definition |
| Rates can't be averaged into totals | women 26.6 + men 16.4 don't average to the real 19.0 (urban youth, Sept 2026) |
| Paging: 100 rows a page works, 1,000 is refused | live calls |
| **Rate limit, unpublished**: 429s after ~150 quick page requests | profile fetch failed on page 42 of its 3rd table; paced at 0.4 s/page it ran clean |
| Errors arrive as success (`is_error=False`, an `"error"` field inside) | live calls |
| Raw responses are large: list_datasets 5.7k tokens, CPI metadata 29.5k | measured |

---

## 3. Layer 1: the profile (code only, per release)

### 3.1 Fetching

**One unfiltered fetch per indicator per period.** MoSPI returns every published combination,
from the finest cells to the All-India total, so every split (one field, two fields, any mix)
is then a lookup on our side, not another fetch.

| | Rows | Pages | Time (*measured*) |
|---|---|---|---|
| PLFS annual, one indicator, one year | 5,490 | ~55 | ~40 s |
| PLFS monthly, one indicator, one year | 216-243 | 3 | ~1 s |
| A full PLFS release (3 indicators; this and last period) | ~34,000 | ~340 | ~4 min |

Paced one page at a time (0.4 s apart); a 429 is waited out (5, 15, 45 s) and never cached.

### 3.2 Order of the build, and reading a figure

1. **Checks on the raw download** (the source module, `release/sources/<key>.py`): the shape is
   the known one (the guard), which age band the age-less tables cover, which measure the
   monthly series uses.
2. **The stored tables and their cards** (`release/store.py`), after every total of every
   dataset is checked to lie between its parts (since 2026-11-28; before, PLFS's raw rows only).
3. **The profiles, from the stored tables** (`release/build.py`), with the same calculations
   the agents' tools use (`analysis/compute.py`): the profile is those analyses run at the
   default settings, with the most striking results kept. One copy of each rule, so a profile
   and a drill-down can't disagree (decided 2026-11-10; before, the profile had its own copy,
   and a rule fixed in one place had to be fixed in the other).

Reading a figure: a request names some fields; every other field with a total is at its total,
and MoSPI's own row for that combination is returned. Nothing is computed from other rows.

### 3.3 What a profile contains

| Part | What | How |
|---|---|---|
| headline | MoSPI's total; on both measures where both exist | lookup |
| one-way | every group of every field with a total, vs the total | lookups; spread, median, outliers |
| interactions | how a gap (women-men, urban-rural, youth-all) changes across another field | differences of published cells; ranked without statistical outliers, which are named |
| correlations across states | within an indicator (women vs men...) and between indicators | ordinary and rank side by side; when they disagree, the states driving it are named |
| changes | vs the previous release | lookups in both |
| monthly | series, gaps in it, vs last month, vs same month last year, swings | lookups |
| monthly, over time (2026-11-13) | the series' trend, latest streak, latest month against its own history; groups with a clear trend or a 3+ month streak | the `trend` and `series` tools' own rules (`compute.trend_verdict`, `streak`, `against_history`), so the profile and an analyst never disagree |
| striking | top 3 of each kind, ranked within the kind by its own measure | code |

Not in profiles (left to the lead's hypotheses and the analysts): `average`, `drill`, the
3-month averages, and anything below the top level (e.g. gaps among young people in villages).

The data checks (totals between parts, copies that disagree, the measure inferred) are in each
table's card, where they describe the table, not in the profile.

What agents read is a text version, **~550-650 tokens per indicator** (*measured*); the monthly
ones ~730-780 since the over-time lines (2026-11-13).

### 3.4 Rules: what's generic and what's written for PLFS

| | Generic, re-checked every build | Written for PLFS |
|---|---|---|
| lookups, outliers, correlations, ranking | ✓ | |
| monthly measure | inferred from the numbers each build | |
| age range of empty-age tables | inferred from the numbers each build (must match in every indicator) | |
| which values are totals | the between-parts test runs every build | candidate names (`person`, `rural + urban`...) |
| which gaps to compute | | women-men, urban-rural, youth-all |
| correlations that are true by definition | | WPR = LFPR x (1 - UR/100); 15-29 inside 15+ |

**The guard:** if a total fails the between-parts test, an unknown field appears, or a field
loses its total row, the build **stops and reports what changed**; the previous profile stays in
use. A release that changes shape can't produce a quietly wrong profile.

**"Written for PLFS" now lives in one file: `src/stats_desk/datasets/plfs.toml`** (Phase 1 of
the dataset redesign, 2026-11-25). Before, PLFS facts were spread through the code (column
names, totals, defaults, the measure's names, which indicator a task means, the true-by-definition
identity, that `relate` works across states) and the prompts (the lead's opening line, the
examples, "only rates are published"). Now the code and the instructions take every one of them
from the description, as in a semantic layer (SDMX's data structure definitions; dbt's,
Cube's or Cortex Analyst's semantic models): dimensions with their totals, defaults, names and
synonyms; the indicators and the words that name them; identities; how MoSPI's columns map onto
ours; the profiles' contrasts; and the examples the instructions show. What is published together
is still worked out from the stored rows, as SDMX's "actual constraints" are. Tool descriptions
are templates (`$across_plural`, `$ex_gap`...) filled in when the server registers them.

Checked to change nothing: every prompt, tool description and schema, the tables list, the
profiles, the release rebuilt from data/raw (every row and card), 123 saved analysis calls
replayed and the task check on 174 saved tasks: 512 entries, byte-identical before and after.

Still PLFS-shaped, for Phase 3 (a second dataset) to settle: exactly two settings, a measure and
an overlapping band (`role` in the file); one dimension to correlate across; rates in %; annual
and monthly tables; MoSPI's own per-dataset selectors in `release/mospi.py`; the web page's text.

**Phase 5: data of other shapes** (agreed 2026-11-30, not started). Phase 4's way of adding a
dataset (`datasets/README.md`, `_template.toml`) fits data shaped like PLFS's and CPI's: rates
or indices, annual, monthly or quarterly on calendar years, a handful of indicators. MoSPI has 33
datasets (`list_datasets`, 2026-11-30); most are other shapes, and PLFS itself has 5 more
indicators than we hold (annual 4: % distribution of workers by industry; 6-8: average
earnings in Rs from regular wage, casual and self-employment, with quarters in agricultural
years "2024-25"; quarterly 1-4: the bulletin's tables) and history before 2024.

Order: PROBE FIRST, then build only what the probed shapes need. Each dataset (or family) is
probed at MoSPI (`get_indicators`, `get_metadata`, a few `get_data` pages: columns, years,
sizes, units) before any shared change is designed, and each shared piece is built with the
first dataset that needs it, checked byte-identical for PLFS and CPI as in Phase 4 except
where a change is meant. Suggested first: PLFS's own remaining indicators (they test kinds,
agricultural years and quarterly tables on data already half-described), then the price
indices (WPI, CPIALRL: closest to CPI), output indices (IIP, ISP, SPPI), NAS, the survey rounds;
compilations (GENDER, ENVSTATS) last or never, if their figures are copies of other surveys'.

The shared pieces, from MoSPI's own descriptions (not yet probed; confirm or drop after probing):
1. **Indicator kind** (`kind`: rate, share, index, amount, count) in the description. The
   totals check follows it (rates and averages: a total lies between its parts; shares: they
   add to 100; amounts and counts: the parts sum to the total); so do the agents' rules (never
   add rates; amounts can be added) and the analyses (a gap or correlation across states of an
   amount mostly measures state size: per-head figures or a warning). PLFS's and CPI's say rate
   or index: unchanged.
2. **Financial and agricultural years** ("2024-25", month 1 = April or July) in
   `analysis/periods.py`. Quarters are already there (Phase 4 step 1), never yet stored from
   real data.
3. **The lead budget check** (`tests/test_check.py`): budget the 3 largest datasets ticked, not
   every one (measured 2026-11-30: 1 ticked ~6,600 tokens, 2: 7,114, 3: ~7,650, 4: ~8,200 of
   8,000). A 4th ticked dataset is named to the lead without its profiles (the user's call to
   confirm). Needed when a third dataset is added.
4. **One profile-list line per shape**: tables sharing fields and periods listed as one line
   naming their indicators, not a line each (~60-80 tokens a table; ASI's 57 indicators would be
   ~3,500 alone and break a lead call with one dataset ticked). Decide: for every shape (PLFS's
   three annual tables merge: their list changes, re-check with a lead span test), or only for
   shapes of many tables (10+), leaving PLFS and CPI as they are. Needed with the first big
   dataset (ASI, GENDER, ENVSTATS).
5. **Field names that clash**: a field whose meaning differs from another dataset's gets its own
   name (NAS's, ASI's, ISP's economic "sector" against PLFS's and CPI's rural/urban).
6. **A generic source module** for a dataset with no quirks, driven by its description (which
   jobs to fetch, MoSPI's columns to ours); PLFS and CPI keep theirs.
7. **Copies of figures** across datasets (GENDER republishes PLFS's rates): a rule, e.g. the
   original survey only.
8. **Indicator text at scale** (~700 indicators need `name`, `means`, `words`): drafts written
   by code from MoSPI's metadata, reviewed by the user.

**PLFS probed 2026-11-30** (scratchpad phase5/probe_plfs*.py, raw answers in phase5/plfs/; no
Groq tokens). Rows per year (we hold calendar 2024-25 of indicators 1-3, annual + monthly):

| What | Years | Rows | Shape |
|---|---|---|---|
| 1-3 LFPR/WPR/UR, calendar | PLFS 2022, 2023 (not held) | 5,508 a year each | as held |
| 1-3, agricultural years | 2017-18 to 2023-24 (Jul-Jun; needs `year_type_code=1`) | ~5,139 | breakdowns combined (religion x age x state...), unlike calendar's separate tables |
| 4 distribution of workers, calendar | 2022-2025 | ~24k a year | shares (`all` = 100.0) by broad industry, status, enterprise type/size, industry section (22), NIC (758 codes, All India), NCO (188 codes, no names); `employee_contract` rows are % of regular employees, overlapping |
| 4, agricultural years | 2017-18 to 2023-24 | ~13.8k | combined breakdowns |
| 5 employment conditions (not in get_indicators) | agricultural years only; in calendar years the same figures are filed under 4 (`employee_contract`, 1,332 a year, by state) | 1,332 | % of regular employees with no written contract / no paid leave / no social security / none of the three: overlapping, not shares |
| 6-8 earnings (Rs: salaried a month, casual a day, self-employed 30 days) | calendar 2022-25: one figure a year; agricultural: 4 quarters a year, no annual | 333 / 1,332 | state x gender x sector; averages (a total between its parts) |
| quarterly bulletin 1-4 | 2018-2026, quarters "Jan-Mar" etc. | 621-1,863 | urban only to 2024, all sectors from 2025; 22 states; ages 15-29, 15+, all; no measure column (CWS, as the monthly) |

All of it: ~416k rows, ~145 MB stored as today (~350 bytes a row; git compresses), ~4,200 pages
of 100: an hour or two at MoSPI's pace. Most of indicator 4's rows are NIC/NCO detail.
What the probe settles about the shared pieces: `kind` is needed (shares, Rs averages), and
can differ inside one indicator (4's `employee_contract`); agricultural years are needed for
the history before 2022 and for earnings' quarters; quarters labelled by months, inside an
agricultural year; PLFS alone would grow from 6 tables to ~20, ~+1,100 tokens of profile list,
which puts PLFS + CPI over a lead call's 8,000 (7,114 now): the profile list piece (4) is
needed with PLFS's own tables, not only with a big dataset.

**Indicator 4 by breakdown, calendar years** (probe part 3, 2026-11-30, phase5/plfs/kinds.json;
PLFS 2025, rows with states): broad industry (primary/secondary/tertiary) 1,331, CWS; status
(own-account, helper, regular, casual) 4,644; enterprise type (9) 2,997, PS+SS; industry section
(21, A-T) 6,930; `employee_contract` 1,332, PS+SS (the job conditions, as above). The rest of
the ~24k a year is NIC (758 codes) and NCO (177 codes) detail, All India only. One indicator
mixes measures (CWS for some breakdowns, PS+SS for others).

**Added section by section (user, 2026-11-30)**: a section (a `[groups]` group) comes in whole,
every figure and breakdown it names, so its line of what it holds is true and no question lands
on half of one. PLFS's, each complete over calendar 2022-2025: job rates (1-3: held, plus 2022-23);
earnings (6-8, ~4k rows); job conditions (the `employee_contract` figures, ~5.3k rows); kinds
of work (4's broad breakdowns above, ~64k rows). Detailed industries and occupations (NIC, NCO;
All India only, NCO without names) would be a section of its own, later or never. Years are
not sections: the agricultural-year series and the quarterly bulletin extend the sections
above when they come.

**The plan, revised after the probe (agreed 2026-11-30).** The goal stays every MoSPI dataset
worth asking about; what doesn't scale is adding each by hand (days each, mostly mechanical:
reading MoSPI, turning rows into tables). In order:
1. **Two-level choosing** (first; needed even for PLFS's own new tables). The question ticks
   datasets (as now); inside a ticked dataset of several indicator groups, it ticks groups
   (`[groups]` in the description: a name and a line of what each holds; each indicator names
   its `group`). The lead is told of the ticked groups' profiles only, so context no longer
   grows with what the release holds, only with what a question needs. A dataset of one group
   needs no second call. The per-task indicator call stays: its boxes come from the ticked
   groups, not every indicator of a ticked dataset.
2. **The engine pieces the probe confirmed**: indicator `kind`; agricultural/financial years;
   quarters labelled by months; the lead budget check on the largest datasets/groups ticked.
3. **A generic importer**: code drafts a dataset's description and tables from MoSPI's
   metadata and a sample of rows (fields from columns, totals found in the data, kind from unit
   and rows, year types from how years are written, `means` from MoSPI's definitions); a
   dataset's quirks are a short override, not a module. The user reviews the draft, its
   profiles and span cases. Proved first on PLFS's tables we don't hold and on WPI.
4. **Waves, by what people ask**: jobs and prices (have); growth (NAS, IIP, ISP); wholesale and
   rural prices (WPI, CPIALRL); living standards (HCES, NFHS, NSS78); education (UDISE, AISHE);
   the rest, some never. A dataset not imported yet is said not to be covered.
Step 1 BUILT 2026-11-30: `Dataset.groups` (from `[groups]`; none: the dataset is one group),
`Words(datasets, indicators)` carries the ticked groups' indicators, `choosing.groups_for` (one
call for every ticked dataset of several groups, the dataset call's rule; a misread gives every
group), the lead's profile list, the per-task boxes (`within`) and the analysts' fallback tables
drawn from those indicators. Byte-identical for PLFS and CPI (755 of 755: neither has groups).
Tested on PLFS's description given two made-up groups (tests/test_choosing.py). Not yet live:
no real description has groups until PLFS's new tables come; its groups' live check then.
The per-task indicator call stays (asked by the user): the groups decide what the lead can plan
with, for the whole question; a task's boxes narrow one analyst's tables list, which is in its
context on every call (~3-7 a task). With PLFS's tables at ~20, a ticked group of ~12 tables
against a task's ~2-3 indicators is ~700 tokens on each of those calls, against one ~500-token
call. Its boxes are now the ticked groups' indicators only, so they stay few in a big dataset.

**July-June years BUILT 2026-12-01** (step 2's first piece, chosen first by the user so that
each PLFS section comes in with all its years at once). A year from July to June is a frequency
of its own (`periods.JULY_JUNE`: tables `<indicator>_julyjune`, time column `july_june`, periods
"2023-24" as MoSPI and readers write them, a "July-June year" in sentences). Decided:
- **Its own series, never lined up with a calendar year.** It overlaps two calendar years, so
  join on year or period refuses a calendar table beside a July-June one, saying how each one's
  years run. Relate over time already refused different frequencies. Profiles correlate across
  states only tables of the same kind of year (otherwise "UR and UR" would pair PLFS 2025 with
  2023-24).
- **Read as people write it**: "2023-2024" and "2023/24" are 2023-24; "2023" alone is refused,
  with the years stored (it could be 2022-23 or 2023-24). A task's words "2022-23", "July to
  June" and "agricultural year" route it to the July-June table, before months or years.
- **Shape**: a split year's second year follows its first, so "2025-10" stays a month. Left
  open (periods.py's docstring): a split year from 2000-01 to 2011-12 reads like a month (NAS
  starts at 2011-12). When a dataset has such years, code holding a table must ask its frequency.
- **PLFS's source**: MoSPI lists both kinds of year in one list ("PLFS 2025", "2023-24"), told
  apart by shape. A July-June download carries `year_type_code=1` ([source] `year_types`). The
  first download (`jobs`) takes every July-June year. The daily check looks for a newer one only
  once one is kept, so it never starts the ~38 MB download by itself. No July-June table is
  built until one is downloaded.
- **Checked**: byte-identical for PLFS and CPI (755 of 755; only the build date differs);
  tests/test_julyjune.py on a real slice (UR, 2020-21 to 2023-24, every state, both measures,
  ages 15+: 2,658 rows, totals between parts). 260 passed.
- **Step 8 revised**: the template lists `julyjune` and `year_types`. The README says how a
  non-January year is described, that a series' daily check starts only once some of it is
  kept, to size and agree a download before fetching it, and that a new shape gets its own test
  file on a real slice.
**A figure in two kinds of year: one rule for every tool (agreed with the user, 2026-12-01).**
Calendar and July-June years of one figure are two series that overlap in time, never one line.
CPI's price index is one line across its base change only because MoSPI published that joined
series itself (its back series). PLFS publishes no joined series, and joining calendar and
July-June years would count six months twice at uneven spacing. The rule (analyses.py,
`in_series`, which the server and code's rechecks run every call through, beside `nearest`):
- **A. A named period goes to the series it is written in.** "2022-23" asked of ur_annual is
  answered from ur_julyjune, with a note under the result's id; "2025" asked of ur_julyjune
  goes to ur_annual. That covers change asked for an older period than the newest series holds.
  A year neither holds as written, which two July-June years overlap ("2022"), is refused,
  naming both, by `Table.no_period`: code can't choose. Periods of both kinds in one call are
  refused. (For one moment, rule D below answers instead.)
- **B. One moment, no period named** (value, compare, gap, drill, change, relate across
  states): the table asked, at its latest. The newest series is the calendar one, and the
  release line says what each covers. No code.
- **C. Over all of time** (series, trend, with no start, end or period): each series apart,
  one after the other; trend then says whether they agree, on the total or group by group. A
  series too short for a line is said so ("not compared: only ur_julyjune has a line").
- **Routing** (`lead.tables_of_task`, user's correction): words for years, written either way
  ("2019", "2022-23", "annual"), give a task every kind of year's tables, since a calendar year
  lies in two July-June years. Words naming the kind ("July to June", "agricultural year") give
  that kind alone.
- **Told to agents** only when a release holds such a figure: series' and trend's descriptions
  are filled from the release (`told_of_series`), word for word as before otherwise. An answer
  citing both series also gets the note code already writes when figures mix frequencies
  (lead.figures_from).
- **Unchanged:** average (always one stretch, so one series); join (already refuses lining the
  two up); relate over time (already refuses two frequencies).
Tested in tests/test_julyjune.py on the real slice, and on stand-in calendar years that agree
and that differ. Byte-identical 755/755.

**Years asked in a kind not published: rules D and E (user, 2026-12-02).** Before, "2023-24"
asked of a calendar table was refused (once quietly read as 2023), and so was "2023" asked of a
table kept only in April-March years (GDP). The user asked for an answer instead, the years of
the published kind, and no average of them. The average was checked against figures PLFS
publishes all three of: women's participation was 41.3% in 2023 and 40.3% in 2024, but 41.7% in
July-June 2023-24, outside both (likewise everyone's participation, the worker ratio and women's
unemployment).
- **Which kind a year is.** "2023-24" is written alike by July-June and April-March years, so
  unemployment for FY 2023-24 was answered with PLFS's July-June 2023-24 (sharing 9 of its
  months), unsaid, and GDP for an agricultural year with the financial year. Now:
  - A period can name its kind: "FY 2023-24", "FY24" (ending 2024), "April-March 2023-24",
    "July-June 2023-24", "agricultural year 2023-24" (`periods.read`). A table refuses a kind
    not its own, saying so (and "FY 2023-24" no longer comes out as "no period FY 2").
  - Code writes the kind the words name into each analyst call (`analyst.in_kind`,
    `periods.tag`, `periods.words_kind`): the task's words first, else the question's; none
    when they name both. Monthly and quarterly tables' periods are left alone.
  - A bare split year is the figure's own split kind (PLFS's July to June); on a figure with
    none (PLFS earnings, calendar only), unknown, and the note says the question doesn't say.
  - FINANCIAL's words now also take "April to March" (as JULY_JUNE's take "July to June").
- **D. One moment** (value, compare, gap, drill, change; relate, x and y apart): a year no series
  publishes as asked gets the years sharing the most months with it, each its own result, with
  the months each shares. When a series' nearest published year shares fewer months than
  another's, it is named, not given. Unknown kind: both calendar years it overlaps. Examples:
  - unemployment 2024-25 (July-June years stop at 2023-24): calendar 2024 and 2025, 6 months each;
  - unemployment FY 2023-24: calendar 2023 and July-June 2023-24, 9 months each;
  - unemployment FY 2024-25: calendar 2024 (9); July-June 2023-24 shares 3, named, not given;
  - GDP 2023: financial 2023-24 (9; 2022-23 shares 3); GDP agricultural 2023-24: FY 2023-24 (9).
  
  Notes under the id: what isn't published with each series' years; the years given and months
  shared; that none is the figure asked, nor an average of them. Nothing overlapping published:
  refused as before.
- **E. Years of two kinds in one call, never mixed: side by side** (the user's point: rule C and
  join already do this). A list of years (value): each from its own series, "no difference is
  taken across them". A trend or average from one kind to the other, or in a kind the figure
  isn't published in (GDP "2015" to "2024"): each series over its own years wholly inside the
  stretch's months, one after the other; trend then says whether they agree. This replaces the
  "years of two kinds" refusal, which stays only for lists of custom groups.
- **Still refused:** a stretch in the kind published but from a year that series lacks (named:
  the other series' overlapping years); relate over time and join lining up across kinds (one
  can't be lined up with the other). Monthly and quarterly tables are untouched (a financial year
  of monthly prices is a separate question). A D or E result's recheck is refused, so its
  finding isn't rechecked.
- **Wording:** a calendar table's refusal of "2023-24" called it "a July-June year"; it now says
  "a split year (July to June or April to March)".
- **Where:** analyses.py `in_series` runs `_one_moment` (D), `_stretches` and `_listed_years` (E),
  then rules A-C (`_in_series`); `_resolve`, `_side_by_side`. periods.py: `read`, `words_kind`,
  `tag`, `overlapping` (months shared), `inside`, `months_text`.
- Tests: test_julyjune (D every analysis, a named FY, E), test_nas (GDP 2024, an agricultural
  year, a calendar stretch), test_earnings (unknown kind, FY), test_periods (reading, tagging,
  months shared). 308 passed. Not live-checked: whether the lead's tasks keep the question's
  "FY" words is untested with a model (the question's words are the fallback either way).

**PLFS sections added 2026-12-01** (user: in order of what people ask; whole sections, every year):
- **Job rates, every year.** LFPR, WPR and UR: calendar 2022-2025 (the build keeps every
  calendar year now) and July-June 2017-18 to 2023-24. 27 downloads, ~141k rows. The
  age-band rule for education's rows is checked in every year (one band in all, or the build
  stops). The totals check stopped the first build on one figure: LFPR 0.0 for Chandigarh's
  rural men not literate, 2022-23, whose own totals were 27.6 (all genders) and 71.5 (rural +
  urban). That is a group with no one in the sample. A 0.0 that its own totals contradict is
  dropped and said on the card (`plfs.unsampled`); a 0.0 its totals allow stays. July-June
  years list 39 states (Dadra & Nagar Haveli and Daman & Diu apart before 2020).
- **Earnings** (`salary`, `casualwage`, `selfemployed`, group `earnings`). Averages in rupees,
  by state, gender and sector; workers counted by current weekly status. Calendar years give
  one figure a year (`*_annual`). July-June years give quarters only, stored as calendar
  quarters 2017-Q3 to 2024-Q2 (`*_quarterly`; `JULY_JUNE.quarter_in`). The kind-of-figure
  piece: `Table.fmt/val/diff/per/scatter` write an amount "₹19,300", a difference "+₹1,200",
  never "points", everywhere: analyses, profiles, `Spread.text`, `against_history`, relate's
  pairs. The number check reads "₹19,300" as one number. The recheck reader finds a rupee gap.
  The lead's units line lists "₹ for an amount in rupees". Rates and indexes byte-identical
  (729 of 729 agent-facing entries on the committed release).
- **Job conditions** (`conditions`, group `conditions`). The % of regular employees with no
  written contract, no paid leave, no social security, or none of the three. MoSPI code 5 in
  July-June years, code 4's `employee_contract` breakdown in calendar years (`codes`,
  `filters`). Its four conditions overlap, so `condition` is a band (default: no written
  contract), never ranked. Annual and July-June: the two-series rule applies.
- **Shared changes on the way:**
  - PLFS's source keys downloads by our indicator (one MoSPI code can hold two of ours), with
    the same files and an identical fingerprint after the change.
  - Each indicator says its `tables`, `fields`, `value_note`, `note`.
  - A July-June year asked of a calendar table is refused, never read as its first year
    (earnings have quarters, not July-June years, so the two-series rule didn't step in).
  - The lead's profile list no longer assumes every table has a measure: an earnings line
    crashed it.
  - PLFS has its first real groups (rates, earnings, conditions), so a PLFS question makes one
    more small call (~340 tokens) when it ticks groups.
- **Size:** data/raw/plfs from 12 to 83 downloads, 75.7 MB.
- **Not live-checked:** no model tokens spent today. The group tick, the indicator boxes for the
  new indicators and rupee answers want span cases and an evals/choosing run.
- **Budget:** the old check measured a lead call with every dataset and group ticked: 7,838 of
  8,000 (7,114 before today), as if Kinds of work could not come in. But a question ticks only
  what it needs (user: "we have choosing exactly to avoid that"). Measured on the real release:
  a jobs question 5,479 tokens, pay 5,490, all of PLFS 6,259, jobs and prices 7,445. Everything
  is ticked only when the tick-box reply can't be read (the fallback shows all, so nothing is
  wrongly hidden) or a question asks about everything. With 30-odd datasets that can never
  fit, so the check, not the design, was out of date.

**The lead call fits by construction (BUILT 2026-12-01, agreed with the user).** The profile
list takes the room the rest of the call leaves: the model's tokens a request less the
instructions, tools, question, the rest of the context, two profiles read and the reply
(`lead.list_room`). When it would not fit, it describes what fits, taking the groups in turn
(each group's first profile, then each one's second, in the description's indicator order),
and names the rest in one line; the lead can read any of them by name (`lead.profile_list`).
A list that fits is byte-identical to before. `tests/test_check.py` now checks: every profile
at most `lead.PROFILE_READ` (1,700; the largest is CPI's price index, 1,628); a lead call fits
8,000 for everything ticked, each dataset and each group; and one group (or a dataset without
groups) is listed whole. On the real release, with everything ticked, 17 of 21 profiles keep
their line and 4 are named only; every group alone and each dataset whole fit with nothing left out.
Tests: 272 passed.

**Kinds of work, added 2026-12-01** (group `work`; user chose: every labelled figure, both kinds
of year). MoSPI's indicator 4, the distribution of workers, one breakdown a download. Six
indicators, each a share of workers in %:
- **`byindustry`**: primary, secondary, tertiary (CWS). Both kinds of year.
- **`bystatus`**: own-account and employers, helpers, all self-employed, regular, casual.
  - Calendar years: CWS and PS+SS by state, and PS+SS by 11 industry groups for All India.
  - July-June years: for All India on CWS only; states on both.
- **`byenterprise`**: enterprise type. Calendar years only.
- **`bysize`**: enterprise size, among each enterprise type. July-June years only, All India.
- **`bysection`**: the 21 NIC sections. Both kinds of year.
- **`byoccupation`**: the NCO divisions. July-June years only, All India.

Size: 52 downloads, ~107k rows, 68 MB (data/raw/plfs is now 144 MB).

- **Unlabelled rows.** In every July-June year, MoSPI gives status in employment for All India
  on usual status 12 times over, with the industry left blank. All 3,780 such figures are
  dropped (`clean_shares`) and the card says so. Nothing is guessed from the order.
- **Shares, a new shape** (shared code):
  - **Description:** a field with `role = "share"` has no total and no default. MoSPI's "all"
    (100 by definition) isn't stored.
  - **Analyses:** no change was needed. A request that doesn't name a group is refused, listing
    them (`Table.settings`, as for any field without a total or default). Compare, relate and
    the others go across it as any field. Shares aren't settings, so the lead's checks treat
    their groups as groups.
  - **Build check** (`cells.verify_shares`): in every group of the other fields, the parts add
    to 100 within each part's rounding. Groups inside another (`parts_of`) are left out. On
    CWS, own-account workers and helpers add to 54.0 against all self-employed's 55.2; all
    self-employed, regular and casual make 100. A group lacking a part MoSPI didn't publish is
    named on the card, never filled in.
  - **Profiles** (`build._share_profile`): the whole split at the totals, on a measure that has
    it, and each group's change since the previous year. Then the most striking results, each
    naming its group. No correlations across states: a share is one part of a split.
- **Between-parts check: rounding on both sides** (`cells.verify_totals`). A total and its parts
  are each rounded, so the tolerance is now twice `rounding` (Lakshadweep's women: 57.8 rural,
  57.8 urban, 57.7 in all, 2024). Nothing that passed before changes.
- **Published slips, each dropped and named on its card:**
  - groups with every share 0.0 (Chandigarh's rural people, 2024-25);
  - figures contradicting each other beyond rounding, at most 5 groups a table, else the build
    stops (`plfs.contradicted`): Jammu & Kashmir urban 2025, "others" and two NIC sections.
- **MoSPI's spellings tidied in these tables only:** "total ", doubled spaces, "49-53(
  transport)", "employer's" sent as an unreadable character, and a ";" inside a section's
  name (the tables list puts "; " between values that have commas).
- **Checked:**
  - All 17 existing PLFS tables, cards and profiles are identical to the release before.
  - New profiles run 537-884 tokens.
  - A question ticking `work` alone is 7,278 tokens, its list whole. All of PLFS ticked at
    once is shortened (fits by construction).
  - tests/test_kinds.py (11 tests, on fixtures/plfs_kinds_all_india.json); 283 passed.
- **Not live-checked:** no span cases yet for these tables; the group tick and indicator boxes
  for them are untested with a model.

**Periods read by the table, not the shape (2026-12-01, user: "fix the periods clash first").**
"2011-12" is both December 2011 and a split year. The series, trend, streak and
missing-periods helpers now take the table's frequency (`compute.streak(values, freq)`,
`trend_line`, `periods.missing`). The brief check reads a skipped period's frequency from its
result's table (`periods.of_name`, `lead.month_name(period, freq)`). Shape alone (`periods.of`)
is left for text with no table behind it. Both releases byte-identical.

**National accounts (NAS) added 2026-12-01** (user chose: all of it, i.e. GDP and growth, by
industry, spending, income and saving, states; the latest estimate of each year; the two bases as
two series, newest by default). 97 downloads, ~35k rows, 12 MB; 79 tables.
- **What MoSPI holds** (probed: scratchpad phase5/nas):
  - 33 indicators, years April to March ("2025-26"), annual and quarterly (national only).
  - Each row carries current and constant prices.
  - Two bases that disagree for the same years: 2022-23 (2022-23 on) and 2011-12 (2011-12 on,
    plus MoSPI's back series from 1950-51).
  - Several estimates a year. States are on the 2011-12 base only, annual, with no All India row.
- **Description** (`datasets/nas.toml`):
  - One indicator a base: `gdp` and `gdp2011` (`same_as`, `base`), with the back series as a
    `join` at 2011-12.
  - `prices` is a measure: constant (the default) or current.
  - Fields `activity` (industry) > `sub_activity`, `institutional_sector`, `state` (conformed
    with PLFS).
  - Six groups, so each lists whole in a lead call.
- **New shared pieces:**
  - The financial year (`periods.FINANCIAL`, tables `<key>_fy`); its quarters stored as calendar
    quarters (`quarter_of`).
  - `"₹ crore"` (`Table.money` and its formatters).
  - Amounts (`kind = "amount"`, `cells.verify_sums`): parts add up to the total, a grouping's
    parts counted only where the grouping isn't there. The back series isn't sum-checked
    (carried over figure by figure: agriculture 1974-75, parts 546,806, total 492,879). The
    tolerance is rounding or 0.01% of the total (MoSPI's own sums are 3-7 crore off on ~13
    million).
  - A total not published (`totals_not_published`; `Table.required`): a request names a state or
    goes across them; compare, relate and change write no total line (`_has_total`).
  - Profiles split by a required field (`_share_profile`, now any required field): states listed
    with their change since last year and their correlations; amounts list no gap from the total.
  - A grouping is ranked when its parts aren't in the table (`data.contains_others`): GVA growth's
    "Trade, Hotels, Transport..." was left unranked though its parts weren't published apart.
  - The lead's list, when even the names of what's left out don't fit (three datasets, ~110
    profiles with everything ticked): it names them by table, else by group. The profile tool
    takes a table's name for its latest profile.
  - `across_join` reads split years ("1950-51") as well as months.
- **Source** (`release/sources/nas.py`):
  - One estimate a year: the latest that has the year's total and gives each figure one value.
    GVA growth 2012-13 and 2013-14 (old base) aren't stored, because MoSPI's only estimate gives
    14 and 26 figures several values (crops 2013-14: 4.2, 5.3, 5.4).
  - ₹ lakh is stored as ₹ crore. Copies a rounding apart are one figure (the back series gives
    GVA's total twice).
  - "1999-2000" is read as 1999-00; a GDI row with the year "1999" is dropped.
  - The daily check compares GDP's rows on each base and GSDP's, since MoSPI revises the 2022-23
    base in place; a change fetches that base again.
- **Other datasets:**
  - PLFS's monthly measure is now worked out from its own measures (it tried NAS's "constant").
  - CPI's example state is now Rajasthan, not Gujarat, an answer to a NAS span case.
  - Everything else PLFS's and CPI's agents are told is identical, and so are their cards and
    profiles.
- **Checked:**
  - tests/test_nas.py (9 tests, on fixtures/nas_slice.json); 303 passed.
  - Span cases N1-N3 written, not run.
  - Lead call per NAS group: 7,124-7,917 of 8,000.
- **Not live-checked.**

**Industrial production (IIP) and wholesale prices (WPI) added 2026-12-02** (user chose: IIP whole;
WPI down to its 953 commodities; WPI inflation worked out from the index and said so; the 2022-23
and 2011-12 bases as two series, newest by default; older bases later). Described by hand (no
importer yet). IIP 4 downloads, 7,984 rows, 1.6 MB, 8 tables; WPI 19 downloads, 195,752 rows, 53 MB,
4 tables.
- **What MoSPI holds** (probed: scratchpad phase5/iip_wpi; every probed row read first):
  - IIP: index and growth rate a row, monthly and in April-March years. 2022-23 base from April
    2023 (43 lines), 2011-12 base April 2012 to March 2026 (33). `get_metadata`'s parameters omit
    the 2022-23 base, which works. A row's `type` says whether its category is a sector (with
    an industry inside it) or a use; the two splits of the general index are never crossed.
  - WPI: an index only, monthly, All India; no inflation rate published. 2022-23 base from April
    2023, 2011-12 base April 2012 to April 2026. Five levels, most commodities skipping the fourth;
    the 2011-12 base names its levels otherwise and writes sentence case; a "Food Index" overlaps
    two major groups; seasonal fruit and vegetables have months with no index (160 on the newer base).
- **Description:** `datasets/iip.toml` (fields `branch` > `sub_branch`, and `use_category`, each
  totalled at "General"); `datasets/wpi.toml` (`major_group` > `commodity_group` > `sub_group` >
  `sub_sub_group` > `commodity`; `[source] levels` maps MoSPI's group and item, since CPI has a
  `group` and an `item` of its own). No `[groups]`: each lists whole in a lead call (IIP 7,388,
  WPI 6,957 of 8,000).
- **Inflation worked out** (`wpi.inflation`): index / the same month a year earlier, to two
  decimals, where both are published; its cards and profiles say so, and that the index is the
  revised one (2025: 2 of 5 months equal to the headline remembered, 3 off by 0.06-0.19). Every
  total of it lies between its parts at a 0.15 allowance (3,689/3,689 commodity groups, newer base).
- **New shared pieces:**
  - `Catalog` refuses two datasets describing a field's `within` differently. Before, WPI's group
    inside its major group would quietly have taken CPI's group out of its division.
  - A hierarchy's named value finds its parents from its own row (`Table.parents_of`), not level
    by level, so a skipped level works (WPI's milk under its sub-group). CPI's answers are the same.
  - The store refuses a figure that isn't a number, and a table with no rows. This found a bug from
    2026-12-01: MoSPI writes "nan" for national accounts' constant prices of disposable income,
    saving and transfers (2011-12 base), stored as 41 NaN figures; three NAS profiles headlined
    "₹nan crore". Now not stored: those tables hold current prices only.
- **Daily checks:** IIP compares the newer base's monthly rows (MoSPI replaces a quick estimate in
  place); WPI counts the newest year's rows and, with a new month, fetches that year and the one
  before (MoSPI revises a month two months on). The 2011-12 bases have ended.
- **Checked:** every IIP and WPI total between its parts (e.g. WPI 2011-12 base, 20,111/20,111
  commodity groups); profiles 213-1,020 tokens. PLFS's and CPI's releases identical to the
  morning's; NAS's too, but for the NaN rows dropped. What PLFS, CPI and NAS agents are told:
  identical (20/20 each). tests/test_iip.py (6), tests/test_wpi.py (7); 340 passed.
- **Span cases** P1-P2 (IIP), W1-W2 (WPI); pick cases IP1, WP1; indicator cases N9-N12. Not run.
- **Not live-checked.**
- **Not taken:** the profile of a hierarchy skips its middle levels (CPI's rule), so WPI's profile
  goes from major group to commodity; analysts still compare by `commodity_group`.

**The importer, first part: drafting a description (BUILT 2026-12-03, user: "start the importer,
test it on IIP and WPI first").** `release/importer.py`, `scripts/import_dataset.py`:
- `probe <MCP>` (live, MoSPI only): the listing, `get_indicators`, `get_metadata`, and one whole
  period of rows per base and frequency (the newest), saved as `data/probes/<key>.json`.
- `draft <key>`: the description as `data/drafts/<key>.toml`, each `REVIEW` and a list of what a
  person decides; beside a hand-written description, every structural fact compared.
- Worked out from the rows, never from MoSPI's prose alone: required filters (MoSPI's required,
  plus base and frequency whenever there are several); bases (listed anywhere: IIP's parameters
  omit the 2022-23 base it serves); kinds of table; figures (all-number columns), their units
  (from their names) and rounding (from their decimals); a split column (IIP's `type`: a field per
  split, each totalled at the whole); a hierarchy (each column inside the last earlier one giving
  each value one parent, an empty one counting: a skipped level); the top total (the childless
  value named as the dataset, or General/All/Total/Overall); groupings (a value whose name is a
  whole-word part of two siblings' with the same parents; a childless top value); older bases'
  column names and the total's spelling; field names another dataset has; rows with no figure; an
  index with no rate.
- **Against the hand-written descriptions:** IIP 24 of 24 facts, WPI 32 of 32, from the saved
  probes and again from a live probe (all four bases). Only the field names differ (a person's).
  A first run had WPI 30 of 32: commodities without a sub-sub-group were taken as siblings across
  every sub-group, and "Wine" matched "Twines": siblings now share every level above, and names
  match as words.
- **What this does not show:** the rules were written while reading these two, so matching them
  shows the drafter does what they needed, not that it generalises. The test of that is a dataset
  drafted before anyone describes it by hand.
- tests/test_importer.py (8); 348 passed.

**The importer learns indicator codes (2026-12-03, user: "teach it indicator codes").** Most of
MoSPI's datasets list indicators by code (PLFS, NAS, HCES...). Probed first: `get_indicators`
across 12 of them keeps the list in six places (a list under `data`, `data.indicator`,
`indicators`, PLFS's `indicators_by_frequency` grouped by frequency code), its names under
`name`, `description` or `label`; a coded dataset's `get_metadata` refuses without a code.
- **Probe:** per indicator, its metadata; every base and frequency (other selectors at their
  first value, said); each kind of year the metadata lists (PLFS's agricultural years, and the
  quarters of its earnings inside them, appear only with `year_type_code`); each breakdown a
  request left empty in every row, asked again with every code the metadata lists for it (PLFS's
  distribution of workers). The latest period's rows, or all when there are few.
- **Draft:** per indicator, its unit from the rows (₹ crore; ₹ lakh to convert; "-" none) or its
  name ("in per cent", "Rs."); its fields; kinds of table (a split year is July-June when its rows
  say agriculture year, April-March when they say financial or MoSPI's text names only that, else
  April-March to check); its rounding where it differs. Two figures a row sharing a word
  (current_price, constant_price) are one measure; a column blank throughout beside them is that
  measure published once. A field's total found among its values, or said to be missing. Codes
  MoSPI's notes name that its list lacks (PLFS's 5). Each review point said once, naming its
  indicators.
- **Against the hand-written** (`compare_coded`, code by code: unit, kinds of table, fields read
  through the hand-written's renames, bases; a third answer where MoSPI publishes more than was
  taken): NAS 135 of 135. PLFS 25 of 31, and 5 where MoSPI publishes more (its quarterly bulletin,
  NIC detail: not taken, a choice); the one miss is code 5, absent from MoSPI's list, named from
  its notes. IIP and WPI still 24/24 and 32/32.
- **First drafted cold: HCES** (household spending). Units right (₹, %, none for the Gini), a
  breakdown each, rounding per indicator. For review: rural and urban with no combined figure, an
  imputation setting (with/without), item categories with no total, kilograms (a unit the desk
  can't write), and "2023-24" whose months nothing in the rows says (HCES's run August to July).
- Mistakes found on the way, each fixed: HCES's `indicator_code` parameter lists the names as its
  values, and the probe took it for a selector (every sample was indicator 1); the unit reader
  stripped "₹"; "-" for a blank made a figure look like a field; PLFS's metadata sends its lists
  as a JSON string or an object.
- tests/test_importer.py (13, on live probes trimmed to fixtures); 353 passed.
- **Not yet:** the second part, a generic source turning a reviewed description's rows into
  tables; settings' roles (measure or band), shares, and prose stay a person's.

**The importer, second part: a generic source, proved on HCES (BUILT 2026-12-03, user: "go ahead
with the generic source, start with HCES").** HCES (household consumption, 2022-23 and 2023-24)
is the first dataset with no source module: `datasets/hces.toml`, reviewed from the cold draft,
built by `release/sources/generic.py`. `sources.source(key)` takes `sources/<key>.py` when it
exists, else `Generic(DATASETS[key])`.
- **The generic source** reads `[source]` (columns, other_columns, units, blanks, conform,
  copies, frequencies) and each indicator's code, filters, rename, base and
  totals_not_published. Jobs: one download a code, every year in it. The daily check counts each
  download's rows and fetches one whose count changed. Tables of one period a year (any kind) or
  months. Stops on what the description doesn't say: an unnamed column, a breakdown the indicator
  doesn't hold, a unit not the indicator's, a figure that is no number, a year not of its kind,
  disagreeing copies of a row.
- **MoSPI's copied rows.** HCES's food and non-food totals match its MPCE everywhere but six
  states' 2022-23 rural item spending (with imputation and without), each a copy of the state
  six places before it alphabetically (Goa's is Andhra Pradesh's...). The source finds a group
  publishing the same figures as another throughout (five or more, more than two different,
  differing in a field that isn't a measure: with and without imputation may agree). The
  description names the wrong one in `[source] copies`; it is dropped and the card says so. An
  unnamed copy stops the build; a named one that no longer repeats is kept, and the log says it.
- **Shared pieces HCES needed** (all existing output byte-identical; each desk's agent text the
  same with HCES loaded):
  - `AUGUST_JULY` (`augjuly`, column `aug_july`): HCES's survey year, from MoSPI's
    [press note](https://mospi.gov.in/sites/default/files/press_release/HCES_Report202324_Press_Note_30012025.pdf)
    and PIB's [factsheet](https://www.pib.gov.in/FactsheetDetails.aspx?Id=149091). Nothing in the
    rows says it. Rules D and E unchanged: FY 2023-24 gets 2023-24 (8 months shared), calendar
    2023 gets 2022-23 (7).
  - `Table.places`: a figure published to more than two decimals keeps them (the Gini's 0.237,
    a change of -0.030); kg as a unit ("9.352 kg").
  - `adds_up` on a dimension: its parts are sum-checked (cereals), the others between-checked
    (All India an average of states).
  - Tables needing several fields named (sector and item category): the profile splits by the
    field with most groups at each value of the others; correlations across states are taken at
    each value of a required field (`_pins`), never a state's rural and urban as two points.
  - The refusal says why: "say which sector (rural, urban); no rural + urban figure is published".
- **The importer** now knows kg, keeps HCES's imputation (one value in two indicators, a field of
  the rest), and compares renames per indicator. The cold draft against the reviewed
  description: 30 of 39 facts, the 9 misses the survey months it flagged. NAS 135/135, PLFS
  25/31 (+5 more), IIP and WPI unchanged.
- **Release:** 9 downloads, 26,492 rows; 9 tables; profiles 346-1,184 tokens. Lead calls: every
  dataset ticked 8,000 (shortened, as before); HCES ticked 7,244; one of its groups ~6,950.
- tests/test_hces.py (11, on a slice of real rows: All India and four states); 374 passed.
- **Span tests (live, 2026-12-03):** H2, H3 2/2; H1 3/4 (once it listed every state with
  `value` and ranked them itself, leaving two out: 1 of 16 ranking runs so far, no fix). HP1 first
  ran on a list cut to group names: the span harness never ticked datasets (written when two
  fitted); `evals/spans.py` now ticks datasets and groups as `Investigation.run` does. Then 1/2: the
  groups call ticked "spending" only for "how much of it goes on food", as no `holds` line said
  food. **The tick-box calls read `holds` only, never the rows:** HCES's, CPI's (all 12 divisions)
  and NAS's (all 11 industries) lines now name the categories people ask by; the importer's draft
  lists each field's top categories (a long field's subtotals) beside `holds`. HP1 then 2/2.
  User: a complete list isn't steering ("we are just adding what's to be added"); leaving answers
  out made NAS read as if it had no electricity figures. So a `holds` list names a field's
  categories in full or by a few examples free of answers; answer terms a complete list names are
  in leak.json's `in_complete_lists`, looked for with the `holds` lines taken out (still refused
  anywhere else).

**CPIALRL, the second dataset through the importer (BUILT 2026-12-06, user: "go with CPIALRL,
NFHS, UDISE").** Consumer prices for agricultural and rural labourers, no module.
- **Tick-box calls as a list of keys** (user: "yes to all"). One true-or-false property per box came
  back `{}` once there were ~50 boxes; now one `ticked` array of the boxes' keys, labels in the
  message. Re-run: choosing 14/14 (one extra tick, WPI beside CPI); indicators 22/24, every reply
  read, 12.8 indicators shown a task against 83.5 by the words. The two misses: "vegetables cost
  more than a year before" ticked HCES's spending by item, not CPI's inflation (its label doesn't
  say it is by item); "making of machinery speeding up" ticked investment (GFCF names machinery),
  not IIP's growth (its label doesn't say by industry). Both with every dataset's boxes, as on a
  question that ticked them all.
- **What the description holds** (user's rulings): agricultural and rural labourers are a field that
  must be named (no figure for both; their gap is fine); both bases, the 1986-87 base index only,
  its missing inflation said, none worked out.
- **Generic source keys:** `[source.figures]` (a grid of figure columns melted to one figure a row),
  `zero_is_blank`, `base_filter`, `not_published` (figures written as numbers but not published,
  each named with why, said on the card, the build saying when one is gone), an indicator's `code`
  as a list, `figure`, `months_in` ("2019-2020", January = January 2020).
- **MoSPI's slips found and named:** Delhi's agricultural labourers' index 0.00 every month (102
  figures); Delhi's rural labourers' general inflation "0", June-October 2025 (groups 1-6%);
  Assam's agricultural labourers' 1986-87 index, October-December 2021, ~1,240 between 1,018 and
  1,026 (rural labourers flat; the group download gives ~1,030). Two first-month misses of 0.05
  points (Uttarakhand, Goa) settled by the inflation's `rounding` 0.025.
- **Shared fix:** `gap` on a field whose total isn't published (HCES's rural against urban, CPIALRL's
  two kinds of labourers) was refused ("say which sector"): it read the settings before naming
  the gap's own field.
- **Importer:** the cold draft missed the grid (it asked "one indicator each?"), the two codes, both
  bases, the base filter, the split-year months and the zero index. Taught each; the re-probed
  draft now matches every structural fact of the reviewed description (13/13), and says MoSPI has
  more: the 1986-87 base's groups (code 2). HCES, NAS, PLFS, IIP, WPI drafts unchanged.
- **Found on re-probing:** the 1986-87 base has groups after all (37,220 rows: 20 states, no All
  India, July 1999 to May 2025). User: take them. Held, the food group as MoSPI names it ("food").
  Their own "General Index" differs from code 1's in 23 months and lacks August-December 2022: not
  used (`[source] repeats`). Eight typed slips named (a jump of 8%+ for one month and back, the
  other kind of labourers' index flat; Assam miscellaneous 9,909 between 896 and 912); every
  general index lies between its groups (12,427 of 12,427). Manipur's May and June 2020 alike in
  every group: a month repeating the one before is no longer a "copy" (generic `copied`).
  MoSPI's `null` figures now read as blanks (the first null ever picked).
- **Release:** 4 downloads, ~47k MoSPI rows (11 MB raw); 3 tables; tests/test_cpialrl.py (10, on a
  slice of real rows; now 12), span cases L1-L3 and LP1, leak term `tripura`, `beverages` in its
  complete list. The importer's draft now matches all 15 structural facts.
- **The worst-case lead call** (every dataset ticked) reached 8,212 of 8,000. User chose: a
  tick-box reply that can't be read, or ticks none, is asked again, then the question's words
  decide (`choosing.datasets_for`); "every dataset" only when the words name none. And, since a
  broad question can tick all seven (not covered by that choice; said to the user): the lead is
  told of the datasets that fit, the question's words' first, the rest named in one line
  (`lead.fit_datasets`). All seven ticked: five fit, 7,969 of 8,000; HCES and CPIALRL named.
- **Indicator boxes say what each is broken down by** (user: yes), from the description's fields
  (a field's `plural` where it has one: "by sectors, industries, use-based categories"). Eval:
  23/24 (was 22/24), none ticked none (was 3), ~3,440 tokens a call (was ~2,930); "vegetables cost"
  now ticks CPI inflation; "making of machinery speeding up" still ticks investment (one run
  each).
- **Span tests (live, 2026-12-07):** LP1 2/2; L1 2/2 right, but it listed states with `value` and
  ranked them itself; L3 2/2 (`value` on two months). L2 0/2 handed in by the analyst: the gap
  read "widened (+0.0 points)" for 0.32 to 0.36, and both runs went silent after it. Two shared
  fixes (user: "yes to both"): a difference is written to the figures' own decimals
  (`Table.decimals`, from the stored values, 1-3; "unchanged" only when it rounds to 0), and
  `value` lists 10+ groups of one field highest first, saying so. L2 re-run: 1 of 2 handed in
  (with +0.04 and +0.06, right); the other replied with no tool call and repeated `gap` (stopped,
  handed in by code). That empty reply is no gap or L2 matter: 19 of 60 saved analyst runs had one
  (after `value` 4/17, `compare` 4/8, `join` 4/9, `gap` 4/15); most recover.
- **No-tool replies looked at** (user: "look at the no-tool replies first"). Of 20 in the saved
  runs, 17 came right after a result, where the next move is handing in, and Groq kept none of
  what was written (no `failed_generation`), so the analyst got only "call one of your tools":
  it then ran the same analysis again (stopped for it, 6) or failed every try (12); 3 handed in.
  Fix (user: yes), in the runtime for every agent: such a reply is asked again once with no tool
  required, any text it writes handed back with the next move (`when_stuck`) and kept in the
  span record ("wrote instead of a tool"). And an optional field may be sent null: the schemas
  had dropped the null to save tokens, and Groq refused 13 calls for `"by": null` (about 50
  tokens more an analyst call; the lead's unchanged). Span tests: L2 2/2 handed in by the
  analyst (each hit the no-tool reply once; asked again, one handed in at once, one replied empty
  and then handed in: no text, so not answers written as text, as I had guessed); H1 2/2, no
  no-tool reply, both `value` by state, now ranked by `value` itself (Sikkim, Chandigarh, Goa;
  right). User: `value` fits H1 and L1 too (their `fits` now `compare`, `value`), as for L3.
- **Eval re-run started (2026-12-07, runs_2026-12-07_after_cpialrl):** Q3 on GROQ_API_KEY; Q1, Q2,
  Q4 on the two free keys (`--free-keys` in collect_runs.py and spans.py: each call on the key
  with most room, as a lone free question in the app; waiting per question 190-210 s, was
  520-700). Q4 now 2/2 with a brief (was no brief); Q2 right ("no clear rise") but no levels, 0/2;
  Q1 a brief on July-June 2023-24 figures, 0/3. Scorer: `trend` and `average` counted as analyses.
- **The lead and July-June years.** The pick span (Q1-Q8, two runs each): the lead read July-June
  profiles on questions naming no kind of year in 14 of 14, Q1 only them (2 of 2). A line at the
  list's foot saying which holds the latest: 13 of 14. User chose to mark each July-June line
  ("as UR_annual_2025, on July-June years, periods 2017-18 to 2023-24 -- older: read for July-June
  years or years before 2022"; `lead.older_series`), and to drop "from table x --" (a profile's
  name starts with its table's): the list 1,435 -> 1,248 tokens for Q1's groups, 8,555 -> 7,480
  with everything ticked. Then Q1 read the 2025 profiles 2 of 2, but the twin still 12 of 14, and
  a profile reply was cut at 1,500 tokens (every tool result's room): Q1's eval run got 3 of the
  5 it asked for. User: (1) the lead's profile reply gets the room its call keeps for it,
  2 x PROFILE_READ (`Agent.result_tokens`); the 1,500 had cut every profile over it since the
  room was first kept; (2) an older twin asked for beside the latest is left out and said
  ("UR_julyjune_2023-24 left out: older than UR_annual_2025; ask for it alone for July-June years
  or years before 2022", `analyses.older_twins`); asked alone, it is read. Replayed on the 16 last
  pick requests (no tokens): every needed profile whole, none cut. The instructions' line about
  it was tried and taken out: +30 tokens a call, and NAS spending no longer fit whole.
- **The lead call's size, counted as sent (2026-12-08).** With the profile reply's room filled for
  the first time, eval Q1 crashed: a lead call of 8,132 of 8,000. The room the lead and
  tests/test_check.py count left out the hand-in form's schema (~170 tokens; `answer` adds it)
  and the messages' JSON (+3%): now counted (`lead.sent_tools`, `SENT_MARGIN` 250). Counted so,
  the list had ~850 tokens and NAS spending no longer fit whole. The lead's reply allowance,
  counted whether used or not: 1,500, its longest reply in 310 calls 548. User: 500, a try that
  gives nothing usable goes to 1,000, then 1,500 only as a last resort, each no more than the call
  has room for (`Think(more_tokens=...)`, `lead.LEAD_MORE`). Q1 re-run: a brief, 2/3 points (was
  0/3), on the 2025 figures; it asked for the four July-June twins, got the four annual profiles
  whole and the twins left out; longest lead reply 300, no allowance raised; 52.5k tokens.
- **Eval pass 1's two misses, checked by code (2026-12-08).** Span tests: (1) with the twin left
  out, the lead still gave a task on July-June 2023-24 beside the annual one in 3 of 4 plans (Q3,
  Q7: questions naming no year); (2) asked for ages 15+, an analyst read All ages, 1 of 2 (A16, eval
  Q6's task). User: both checked by code. (1) The task check refuses a task on an older series the
  question doesn't call for (`lead.unasked_older`): it does when it names that kind of year, a year
  before the latest series' first (2022), more years back than that series has ("past 10 years"),
  or a long view ("decade", "over the years", "since Covid"; the user's point: people ask so). (2)
  The hand-in check refuses a cited result on another group than the task names, of any field the
  task names a value of (`analyst.check_groups`, the task's groups by `lead.asked_of`); totals pass,
  and a result the server noted as the nearest published is `check_settings`'s. Refused once: handed
  in again on it, said in the claim, it passes. Replayed on every saved eval run (no tokens): 3 of
  63 hand-ins refused, each a real miss (Q6's All ages; Q3 on 18 and 19 Nov, PS+SS read and
  labelled CWS); 4 tasks refused, each a July-June task on a question naming no year. Span re-run:
  3 of 4 plans refused and rewritten without it; the fourth went unseen, written "July‑June 2023‑24"
  with non-breaking hyphens: every reading of a kind of year now takes any hyphen
  (`periods.plain`). A16 1 of 2 fixed after the refusal; the other spent its budget on a reply
  Groq rejected, and code's hand-in now warns the lead its figures are on another group.
- **Eval pass 2 started, then the brief made its own step (2026-12-08).** Q1 ended with no brief
  twice, its findings in hand (18.9 vs 11.8, 23.2 vs 60.9): a brief refused for a gap the lead
  worked out itself, then replies Groq rejected until the budget ran out. Fixes tried first, each
  run then broke elsewhere: plans longer than the budget pays for given out in part, the rest kept
  as later tasks (each lead had spent a call sending its plan again); BRIEF_RESERVE 6k -> 12k; the
  brief's line "give a change with the figures it runs between" (Q2 gave changes, no levels, in
  both passes). Counted over every saved run (39 questions, 470 calls): Groq rejected 1 call in 8
  (18% of tokens), and 7 questions ended with no brief, each stopped by another rule, 4 with every
  finding in hand. User: stop patching the instances. Now (user's design; follow-ups see claims,
  an empty plan is done): planning and the brief are two conversations. Planning (`work`, no form)
  carries no brief instructions, no hand-in form, and each finding as its claim and warnings only
  (`Finding.short`); it ends when the lead sends no tasks, when no task can follow (all 4 used, or
  the budget left pays for none: said with the findings, no call made to find out), or when it is
  stopped. The brief step (`write_brief`) is one small conversation: the question, the plan and
  every finding in full, the form named on every try, its budget what the question has left, at
  least 12k; if it can't hand in, code writes the brief from the findings' claims, said to be
  code's ("brief by code" in the trace). An empty plan before any finding is refused. Measured on
  today's Q1: a brief-step call ~2.0k (a lead call was ~5.5k); a planning call after findings
  ~1.3k smaller (instructions 1,110 -> 850, tools 617 -> 456, findings 1,214 -> 179).
- **The brief step measured; points read beside the answers; totals said by code (2026-12-09).**
  Q1 with the brief step: a brief on its first try, 2/3, 35.6k tokens, but its third task unpaid
  at a 12k reserve: BRIEF_RESERVE 12k -> 5k. At 5k: 1/3, 48.7k; the lead read six July-June
  profiles, listed though the question named no year, and the task check refused the tasks it
  wrote from them. The profile list now leaves out an older twin the question doesn't call for
  (`profile_list(question=)`, the task check's own test `calls_for_older`). Re-run (Q1, Q2 on the
  free keys, `runs_2026-12-09_levels_profiles`): both fixes held (the lead's list had no older
  twins; Q2 gave the figures its change runs between, 5% in January 2026 to 4.9% in October), yet
  0/3 and 0/2. A point is made only by every one of its numbers in the brief, so a right answer
  without the key's figures makes none (Q2 compared January with October, the key a year
  earlier). score.py now shows a hand-marked **conclusion** column beside the points (marks file,
  `"conclusion": {"mark", "why"}`): Q1 partly (no comparison with young men), Q2 right. No brief
  in either run, nor in the three before, had a number no result shows. Comparison groups, counted
  over every saved run: Q1's tasks asked for young men in 11 of 12 runs (the latest the only miss:
  left to chance, no rule), Q8 everyone 4 of 5, Q6 men 3 of 3; Q3 0 of 4: the all-India total
  (40%) was in every by-state result, and no claim or brief gave it. Tried in turn: a PERSONA line
  (give a cited split's total in the claim; kept: A17, Q3's task, 3 of 3; A2, A3 0 of 2); a
  send-back once (3 of 3 rewritten with it, but A3, its rewrite rejected by Groq, then ran out of
  budget with no claim; a fallback was built for that, then dropped with the send-back); brief
  span, the total reaching the brief: in the claim 2 of 3, as code's note alone 1 of 2
  (`Q3-note`). User: code's note, no send-back (`analyst.total_notes`, on the hand-in, no model
  call): "the claim doesn't give the total its result shows: total (All India): 40 (...)". Only a
  split's total ("total (All India)", "total (all)"); groups picked by name show theirs as "the
  rest at their totals" and stand against each other (5 of the 16 saved claims flagged before
  were women against men). Noted on 11 of 54 saved findings (Q3, Q5, Q7, Q8). The repeat rule
  stays as it is (user): a call refused is told why, and the same call sent again is stopped.
- **The final eval designed; old runs marked by its rubrics (2026-12-09/10).** User: one run per
  question, 8 questions: Q8 the only PLFS one, Q9-Q15 held out (one per other dataset, Q15 across
  two), each with a right/partly/wrong rubric written before any run; conclusions hand-marked by
  Claude, then code's measures. Each run is saved to the file store too (`collect_runs`), so the
  app opens and replays it (`/?brief=<id>`). score.py's report opens with a summary, seen in
  development apart from held out: briefs, conclusions, numbers in no result, traps, points,
  tokens and cost a question, Groq errors, code's notes on a total and how many of those totals
  reached the brief. Q1-Q7 got rubrics (user-approved), and the 35 briefs of the 43 saved PLFS
  runs were marked against them, each beside its own run's results (not blind:
  `marks_runs_<file>.json`): 24 right, 9 partly, 2 wrong; November 15/4/2 of 21 briefs from 27
  runs, December 9/5/0 of 14 from 16. Weak spots that recur: Q3 Delhi without the all-India
  figure (3 of 4), Q7 the outlier unflagged (2 of 3). No brief in any run had a number no result
  shows. Rubrics changed after reading the briefs, said to the user: Q2's March is the trap
  check's alone; Q1 partly for comparing on an older year's figures. Kept (user, asked whether
  wanted, having not been asked for): an empty plan before any finding is refused; the brief
  line "never work a number out yourself".

Not done: agents querying MoSPI live for datasets not imported (CPI's metadata alone is ~29.5k
tokens against 8,000 a request; and every number must come from stored, checked tables).

After probing and adding each differently shaped table or dataset (the user's instruction),
step 8 is revised from what was observed, as part of the same work: the shapes, units and year
formats MoSPI gave, what its descriptions said, and which steps turned out wrong, missing or
slower than written, in the template and in every step of the README, the probing step
included. Step 8's files change with these: `_template.toml` gains each new key (`kind`, the new
frequencies, the generic source's keys; `tests/test_check.py` fails until it does);
`datasets/README.md` gains a line per piece (step 2: choosing `kind` and naming a clashing
field; step 3: a quirk-free dataset uses the generic source; step 5: "the 3 largest datasets
ticked"). Its eight steps stay; the per-dataset work stays (probing, the agents' text, span
cases and leak terms, live checks).

**Phase 4: a dataset is a description and a source, nothing else** (planned 2026-11-27). Adding
CPI showed where the engine is still PLFS's: the agents and analyses read the descriptions, but
the release side doesn't. What still assumes one dataset (≈60 places read `DATASET`, i.e. PLFS):

| Part | State | What is PLFS's |
|---|---|---|
| agents (lead, analyst, checks) | mostly general | ~10 places: the publisher, the age and measure settings in one lead rule |
| analyses | mostly general | examples and wording from PLFS's file |
| storing tables (`store.py`, `cells.py`) | PLFS only | its annual layout and cell rules; CPI got its own module (`release/cpi.py`) |
| profiles (`build.py`) | half | the annual profile assumes a measure and an age band |
| fetching, daily update | one copy per dataset | PLFS: fetch_release_data, build_release, update_release; CPI: fetch_cpi, build_cpi; only PLFS checked daily |
| time | hard-wired | a table is annual or monthly (a yes/no); a quarterly dataset (GDP) has nowhere to go |
| settings | hard-wired | exactly two, a measure and an overlapping band (`role`), named so in a lead rule; CPI has none, so it fits; GDP's current or constant prices would not |
| MoSPI's selectors | one file for all | per-dataset request options in `release/mospi.py` |
| web page | PLFS's | its title from PLFS's file |
| evals | PLFS's | golden questions and the leak test's banned terms |

What a dataset is to be: (a) its description file (`datasets/<key>.toml`): tables, fields,
totals, synonyms, units, words, joins, same-figure links, outlier rule, examples; (b) one small
source module with two jobs, what to ask MoSPI for and how its raw rows become clean rows
(renames, conformed names, quirks such as CPI's "X-Overall"); (c) a slice of real rows for tests
and two span cases. Everything else general. The steps:

1. **Time as data** (first: everything else touches it): each table's frequency (annual,
   quarterly, monthly) from the description and its columns, with what a period looks like,
   its unit word, the period before and a year before; no yes/no for monthly.
2. **One release builder, symmetric**: the general parts of `store.py` and `cells.py` (storing
   clean rows as tables, cards, the release line, the test that a total lies between its parts)
   shared; each dataset's quirks in its own source module of the same shape, `sources/plfs.py`
   (unstated ages, how its totals are found) as `sources/cpi.py` (conformed names, "X-Overall",
   two bases), with MoSPI's request options for it (out of `mospi.py`). Neither dataset special.
3. **Settings as a list**: a dataset's settings (fields with no total that every figure states)
   listed in its description, each with its own properties (overlapping values, never ranked;
   a default); code and wording name the settings of the tables a task is about, and a dataset
   with none never meets the rule (today: exactly a measure and an age band, named so in the
   lead's task-check refusal).
4. **One profile writer**, each section written when the table has what it needs (settings, a
   hierarchy, states).
5. **One command and one daily job for all datasets** (`release.py fetch|build|update
   --dataset <key>`), the daily check looping over the descriptions.
6. **The last singular-dataset uses** read from the combined description: the agents' wording,
   the web page's title; relate refusing cleanly for a dataset with no states.
7. **A check every dataset must pass before any quota is spent**: it loads, shared fields
   agree, it builds from its slice, profiles under a token limit, every tool description fills,
   the leak test with the dataset's own banned terms, its span cases present.
8. **A template and a checklist**: `datasets/_template.toml` with comments, and the steps of
   adding one (explore MoSPI's tool, description and source, fetch and build offline, the check,
   read the profiles, two span cases run twice).
   DONE 2026-11-30: `datasets/_template.toml` (every key either description uses, marked
   REQUIRED or OPTIONAL, with who reads it: agents, code or the source alone) and
   `datasets/README.md` (eight steps: probe MoSPI, description, source, fetch and build, tests,
   snapshot, live checks, write-up). Kept true by `tests/test_check.py`: the template names
   every key any description uses (79 now) and loads; every description in the folder is in
   `DATASETS`. The one list of datasets stays explicit (`DATASETS`), not found from the folder:
   its order says whose examples a several-dataset desk shows. test_profile's per-dataset test
   now runs for every dataset in it, not a written list.

Checked as in Phase 1: PLFS's and CPI's prompts, tool descriptions, results and profiles
byte-identical before and after each step; no model calls. The check (scratchpad
phase4/baseline.py): both datasets' prompts, tool descriptions and schemas, the tables list and
every table's card, all profiles, 251 saved tasks through the task check and tables_for, 195
analysis calls (the eval runs', every analyst call in the span runs, and fixed calls covering
time in every shape and the join), and both releases rebuilt from data/raw: 755 entries; taken
twice, identical.

- **Step 1 done (2026-11-27): time as data** (`analysis/periods.py`). A table's frequency comes
  from its columns (`month`: monthly, `quarter`: quarterly, neither: annual); each frequency
  says how its periods are written ("2025", "2025-Q3", "2025-10"), its unit word, the next
  period and a year earlier, which part of a year a period is, what in a task's words names
  it, and whether a series is smoothed (3 months). The yes/no `Table.monthly` is gone from
  every module: the previous period and a year earlier, missing periods, streaks, the trend
  line, 3-month averages, the join's year mode ("one month of each year", or a quarter), the
  recheck's other period, profile names, the task check's choice of tables, the brief's check
  that skipped periods are said. Byte-identical (755 of 755). Storing a quarterly table (a
  `quarter` column) is step 2's.
- **Step 2 done (2026-11-27): one release builder, symmetric.** `release/store.py` stores any
  dataset's clean tables (`store.Table`): the tables, time columns typed from the frequency,
  the cards in the dataset's own terms, the release line, and the check that names shared with
  the dataset it is conformed to are that dataset's (`[source] conform_to = "plfs"` and
  `[source.own_values]` in cpi.toml; the check now covers every shared field, sectors too, not
  states alone). `release/cells.py` (the raw-row checks: shape, totals between parts) takes the
  dataset. Each dataset's quirks are its source's, one shape: `release/sources/<key>.py` with
  `build(raw) -> Built` (its tables, what its profiles need, a log). `sources/plfs.py`: copies in
  two tables, unstated ages, the monthly measure inferred, MoSPI's year labels (from store.py,
  cells.py, build.py and scripts/build_release.py); `sources/cpi.py`: two bases, MoSPI's
  spellings, "X-Overall" (was release/cpi.py), its card's "2025 has an index but no inflation"
  now worked out from the rows. `release/builder.py`: `build(key)` for any dataset;
  `scripts/build_release.py [plfs|cpi]` replaces build_cpi.py. One deliberate change: every
  release line names its dataset ("PLFS annual 2025 ...", as CPI's already did). Checked: of
  755 entries 255 changed, every one the release line (in every tables list) or relate's
  unpaired states; both releases rebuilt from data/raw with the same fingerprints.
  Fetching and the daily check are step 5's.
- **The between-parts check for every dataset (2026-11-28, the user's yes).** It ran on PLFS's
  raw rows only (one year, usual status); now `store.check_totals` runs it on every table's
  clean rows before the old file is replaced, every period and measure apart, so no dataset's
  build can skip it. A field with nothing to compare (one state) is no failure. The allowance
  is the description's `rounding` (how far rounding alone moves a figure): `[source]` 0.05 for
  both, CPI's 2012-base inflation 0.15. Measured: on the full CPI history 9 totals of ~9,900
  lay 0.05-0.06 outside (only the first and latest months had been checked); that inflation is
  worked out from MoSPI's one-decimal indices (26,463 of 26,473 equal to that), whose rounding
  moves it by up to 0.14 points, so rounding, not a wrong total. The 2024 base holds at 0.05.
  PLFS's counts on the cards changed (gender 1,598 -> 3,416): both years and measures now, and
  an education-table row (no age) and its 15+ copy are one group once cleaned, not two (filling
  the empty age alone takes 1,598 to 1,488). The download-shape guard (unknown fields) stays
  PLFS's raw-row check, now on the monthly rows too. The CPI test slice skips the check (5 of
  36 states, a few items per class: a total can lie outside the parts kept). Checked: of 755
  entries 16 changed, 14 only the cards' totals line, 2 the release's build date; fingerprints
  962dfe and 1c1399 unchanged.
- **Step 3 done (2026-11-28): settings as a list.** A setting (a field with no total) has a
  kind, its `role`: "measure" (different measures, never mixed; a finding rechecked on the
  others) or "band" (overlapping values, never ranked), any number of each in a dataset, or
  none (CPI). `Dataset.measures` / `.bands` and the catalogue's replace the one `measure` and one
  `band`, and two datasets may now have different ones (a field shared by two keeps one role in
  both). Every general rule reads the lists: a table's settings (`Table.measures`, `.bands`),
  what is published together and why a split isn't (per band value, per measure limit, any
  number of each), its description line, the tables list, the recheck on each other value of
  each measure, `nearest`, the true-by-definition bands, the profiles' first lines, the task
  check (every combination of the settings a task names). Wording: the lead's instructions
  and the finding's header say "and on the other measure", and a figure is quoted with its
  measure, only when a dataset has one (`Words.rerun`, `.quoted_with`); the task check's
  refusal names the settings the refused tasks named ("without the age group ...", before
  always "the measure or age group"). PLFS's own source names its one measure and band
  itself. Checked: 755 entries, one changed, the deliberate one: CPI's recheck says "no other
  period is stored", not "period or measure"; the refusal's wording is tested (no saved task
  named one setting alone). Tests: any number of each kind; one field with two roles refused.
- **Step 4 done (2026-11-28): one profile writer.** `build.profile(t, correlations, notes)`
  for every table of every dataset (it was `annual_text`, written for PLFS, and `monthly_text`).
  Every table: its title and latest period, each setting it offers a choice of at its default
  (a measure with one value, PLFS's monthly CWS, is no choice: the source's note names it), the
  headline in its own unit, the other measure, the source's notes. Then a series (several
  periods a year) gets the over-time sections, a table of one period a year the previous year
  and the most striking of each kind; correlations across states only for a table with states;
  a hierarchy's middle levels left out in both. What only a source knows now reaches the
  profiles one general way, `Built.notes` ({table: [line]}): PLFS's band of the age-less rows
  and its monthly measure (`sources/plfs.profile_notes`), before two PLFS-only arguments
  (`unstated_age`, `measure_notes`). No "%" written in (the table's unit), no "everyone" (its
  dataset's), no PLFS `DATASET` in build.py. Checked: 755 entries, 11 changed, each the same
  lines reordered: the education note in PLFS's three annual profiles moved from the end to
  after the headline lines, as a source's notes now sit; token counts unchanged. Test: a table
  of one period a year without states gets no correlations, and no setting it has no choice of.
- **Step 5 done (2026-11-28): one command and one daily job for all datasets.**
  `scripts/release.py update | check | fetch | build [--dataset <key>]` replaces four scripts
  (fetch_release_data, build_release, update_release for PLFS; fetch_cpi). What's shared
  (`release/update.py`): a download is a `Job` (a name, get_data's filters, a label), kept as
  data/raw/<key>/<name>.json, `{dataset, each filter, rows}` (PLFS's files' shape, so its
  committed files stay as they are; CPI's local files rewritten to it once, rows untouched);
  fetching, comparing, revisions in REVISIONS.md, a first download kept job by job. Each
  source says the rest: `jobs(mospi)` (its first download; PLFS's newest two years of each
  frequency from MoSPI's metadata, no years written in) and `check(mospi, raw)` (what's new).
  PLFS's check moved from update.py into sources/plfs.py unchanged; CPI has one of its own (two
  requests, verified live). MoSPI's required selectors are each description's `[source]
  required` (out of mospi.py). The datasets run in build order (CPI after PLFS, whose names it
  is conformed to); the workflow's later steps run unless cancelled, so one dataset's failure
  doesn't hold back another's update. Checked: 755 of 755 identical, fingerprints unchanged;
  `check` run live: both "nothing new" (as expected: November's figures come mid-December).
  Open for the user: commit data/raw/cpi (24 MB) so the daily job can update CPI.
- **Step 6 done (2026-11-28): the last single-dataset uses.** `DATASET` (PLFS) is gone from
  the agents, the analyses' wording, the analysis server and the web app: the publisher,
  "states" and the examples come from the combined description (`WORDS`, `CATALOG`; the
  examples stay the first dataset's, PLFS's, as `Words` already said: they show how to ask).
  Left on PLFS's own: `DEFAULTS_RULE` and `MEANINGS`, the eval's leak test's inputs (step 7).
  The web page is filled from the datasets the release holds (each description's `[web]`:
  survey, topic, what to ask about, example questions; `api/app.page_words`): PLFS alone
  reads as the page always did (tested), both read "India's labour statistics and consumer
  prices", with CPI's two example questions beside PLFS's three. Fixed on the way: the header
  said "MoSPI PLFS PLFS annual 2025 ..." (the release line names its dataset since step 2) and
  kept CPI's "· data 1c1399" (only the last fingerprint was cut). relate on a table without
  states names the tables that have them (it said "the annual and monthly tables", wrong once
  CPI's monthly ones had states and PLFS's monthly ones none), or says no table has them (it
  said "(the  tables)"). Checked: 755 of 755 identical. CPI has no `[examples]` of its own: a
  CPI-only desk couldn't fill its tool descriptions; step 7's per-dataset check is to catch it.
- **Step 7 done (2026-11-30): one check every dataset passes before any quota**
  (`tests/test_check.py`, run for each description in datasets/; no tokens, no MoSPI): its
  description has everything read from it; it loads beside the others; its source has build,
  jobs and check; every instruction and tool description fills from it alone and with the
  others; nothing an agent is told outside the data names an eval question, a span task, or an
  answer (`evals/data/leak.json`: each dataset's own terms, whole words and plurals; checked for
  each dataset alone and all together, replacing the PLFS-only leak test); a slice of it is
  built and profiled in the tests; every profile, the slice's and the real release's, within
  2,000 tokens (a lead call must fit Groq's 8,000 a request: measured instructions 1,041,
  profile list 842, reply 1,500, so two profiles fit; CPI's largest 1,628); at least two
  analyst span cases of its own. CPI's terms are its span cases' answers read off the release
  (onion, garlic, ginger, lemon; Puducherry, Tamil Nadu, Telangana, Mizoram; Lakshadweep, Goa,
  Karnataka, Manipur, Assam). What the check found and was fixed: CPI had no `[examples]` (a
  CPI-only desk couldn't fill its tool descriptions; now in CPI's groups, Gujarat and Health,
  none an answer), and `Words` asked one dataset for its one unit (CPI has % and an index).
  The tables list's examples and a refusal's example now come from the tables' own dataset
  (with PLFS, PLFS's as before); `DEFAULTS_RULE` and `MEANINGS`, PLFS's constants for the old
  leak test, are gone. Checked by planting faults: an A13 answer in CPI's examples and a
  missing example were both caught. 755 of 755 identical.
- **The datasets a question needs, ticked (2026-11-30, the user's design).** Every dataset added
  ~400-600 tokens to every lead call (measured: PLFS ~600, CPI ~400: profile lines, published
  together, its words in the instructions); a lead call must fit 8,000 a request, so about three
  or four more datasets would have broken it, and each costs ~3-6k tokens a question even when
  not asked about. Now one small call before the lead (`agents/choosing.py`, gpt-oss-120b): the
  question and a tick-box per dataset, each labelled with its own description line; the reply
  is true or false per box, nothing written (the user's point). Ticked: a dataset the question
  asks about, or whose figures could bear on the answer (a cause, effect or link to check:
  several can be ticked). A reply that can't be read, or ticks none, gives every dataset; one
  dataset needs no call. The lead is told of the ticked ones only: its instructions, its
  profile list, what their tables publish together and their groups mean. Datasets, not
  profiles, ticked: inside a dataset the lead plans from the whole list (annual or monthly,
  which table has states, what's published together); ticking profiles would hand that to a
  one-shot call that sees titles only. The task check keeps its word filter: a dataset its
  words miss is let through, never refused. The check (`tests/test_check.py`) now budgets the
  worst case instead of 2,000 a profile: every dataset ticked, the lead's tools, its two
  largest profiles, its reply and the question within 8,000; real release: 7,114 (instructions
  1,041, list 842, tools 366, profiles 3,065, reply 1,500, question 300). Live
  (`evals/choosing.py`, the 11 span "pick" cases twice, gpt-oss-120b): 22 of 22 ticked exactly
  the needed datasets (18 PLFS, 4 CPI), no extra ticks, every reply read, ~375 tokens a call.
  Not yet tested: a question needing both, or a link (no pick case is one).
  The analysts' tables (the user's choice, option c of three): the indicators the task's words
  name, plus every table of a ticked dataset the task names no indicator of. The words alone
  never hid a table an analyst used on saved runs (0 of 91 tasks, 62 distinct; only 2 used both
  datasets), but a task naming one dataset's indicator in its words and another's in other words
  hid the second ("unemployment with food prices": prices; "jobless rate with price
  inflation": unemployment). Every table of every ticked dataset would have cost +~390 tokens
  an analyst call on a PLFS question (median 670 -> 1,058); this costs nothing on one dataset's.
  Left: two indicators of one dataset, one worded off its list ("unemployment ... the share of
  people who have jobs": the worker ratio hidden). Closed the same day (the user's call): one
  more tick-box call per task (`choosing.indicators_for`, gpt-oss-120b), a box per indicator of
  the question's datasets, labelled "<dataset>: <indicator name>"; an indicator on another base
  (`same_as`) has no box and comes with its own. Ticked from the task, not the question: the
  lead may set a task on an indicator the question never pointed to, which ticks from the
  question would have hidden. The analyst's tables and the task check's tables go by the ticks
  plus the words; a reply not read, or none ticked, falls back to option c. One box in all needs
  no call. Cost: one ~380-token call per task, run before the task check, the tasks' calls side
  by side. Live (`evals/indicators.py`, data/indicators.json: 12 saved tasks with what their
  analysts used, 8 new naming an indicator off its list; boxes for both datasets; twice): 38 of
  40 showed what was needed, every reply read, 2.2 indicators shown a task against 5.7 by option
  c. Option c missed N1 both times ("people who have jobs"), the ticks didn't. The ticks missed
  S8 both times: a follow-up naming no indicator in any words ("the same monthly series"), where
  the model guessed UR and option c showed everything. N3 ("graduates with a job"): nothing
  ticked both times, so everything shown: safe, but WPR wasn't recognised from its name alone.
  Two fixes (the user's yes): the instructions say a task that doesn't say which indicator, in
  any words, ticks none (then every one is shown); each indicator's box carries a line of what
  it measures (`means` in the description, official definitions, not the tasks' wording). Re-run
  (`runs/indicators_2026-11-30.jsonl`; first run `_first`): 40 of 40 showed what was needed;
  S8 ticked none both times; N3 still none both times (safe; why not WPR isn't in the reply);
  2.5 indicators shown a task; ~494 tokens a call (the labels added ~115). Tests answer the boxes unticked unless they script them
  (`stubs.Scripted`, `test_team.Routed`), so the words choose there as before.
- **relate across any field, or over time (2026-11-29, the user's call).** relate's points were
  the states alone (one `across` field, the same in every dataset, refused otherwise). Now
  `across`: any field with 10 or more groups (a table's settings excepted), or "period" (each
  period both tables have is a point; like periods only). States stay the default (a
  dataset's `across = true`, now optional), so every earlier call reads the same. The user's
  reasoning, agreed after I argued otherwise: over time, as across states, the levels are
  correlated; a shared cause (prices rising together) is a real link, not an artefact, and
  the same caveats hold (describes the points, not causes; a link expected anyway is no
  finding). I had proposed correlating month-to-month changes instead (measured: of 63,190
  pairs of CPI items over 22 months, 57% had |r| > 0.7 on levels, 8% on changes); dropped:
  changes are mostly each month's own noise, which hides real links. The points are named
  from the description (`plural`: states, items, sub-classes; a field without one "<field>
  groups"; periods by their unit, "months"); over 40 points only the 5 highest and lowest x
  are listed; the recheck skips "another period" for a correlation over every period; a
  refusal says which points a table can take. The lead's instructions say analysts can
  relate across any field with 10+ groups or over time, and the "link expected anyway" check
  names months too. Real data: monthly UR vs LFPR, 18 months, r = -0.91; inflation vs index
  across CPI's 358 items flagged built in. Cost: +41 tokens on relate's description per
  analyst call. Checked: 195 replayed calls identical; changed only relate's description and
  schema, and the lead's instructions.
- **relate built on join's pairing** (`compute.line_up`, used by join, relate and the
  profiles' correlations): identical, then one deliberate change, relate naming the states
  only one side has (before, dropped unsaid): of 195 replayed calls one changed, the relate
  across datasets ("not in y (ur_annual): Dadra & Nagar Haveli; Daman & Diu").

**Phase 3: CPI, the second dataset** (2026-11-26; stages 1-3 of 4 done). Probed at MoSPI first
(no model calls): two bases with different lists of items and weights, 2024 (current: Jan 2025
on, inflation from 2026) and 2012 (to Dec 2025); each row an index and inflation; the 2024
base's items a five-level hierarchy (13 divisions > 43 groups > 92 classes > 162 sub-classes >
358 items), each name under one parent; all of it 1.5M rows, and get_data can't ask for one
level, so fetched: All India at every level, the general index in every state, and the 2012
base's general index by state and groups All India (~75k rows). MoSPI's defaults that would
have fetched the wrong table: base year 2012, series Current; All India is state 1, not the 99
its help says (both refused before sending, `REQUIRED_IN_DATA`).
- **The engine reads one description of every dataset** (`datasets.CATALOG`): a field means
  the same in each dataset that has it, so state and sector are written as PLFS writes them
  (four states, and Rural/Urban/Combined, mapped in `cpi.toml`); loading refuses two datasets
  that describe one field differently. Each table carries its unit (an index has none: "value:
  110.05") and its own settings (CPI has no measure or age band). One file per dataset
  (plfs.duckdb, cpi.duckdb), each built by its own job; the server attaches the folder and reads
  them as one release. With CPI loaded, every PLFS output byte-identical (638 entries).
- **A hierarchy is nested fields**, an empty level "all": an item named alone gets its parents
  from the rows ("onion" -> Food and beverages > Food > Vegetables... > Onion); a level compared
  with its parents left out is each in its own, with the one overall total. Said once in what is
  published together ("division > group > class > sub_class > item: only by sector"); profiles
  show its top and finest levels only (the middle ones repeated the same movers: 1.7k -> 1.4k tokens).
- **The two bases are separate tables, joined only where MoSPI joins them.** Its "back series"
  of the 2024 base (2013-2024, general index, All India) turned out to be the 2012 base's figures
  rescaled to 2024 = 100: inflation identical in all 390 months, each sector's index divided by
  one factor (1.88-1.92). Kept, as statistics offices publish a linked series across a change of
  base, and a result whose periods sit on both sides of 2025 gets a note from code
  (`analyses.across_join`, the `join` in `cpi.toml`), as does the profile.
- The 2012 base keeps the two territories merged in 2020 (Dadra & Nagar Haveli; Daman & Diu)
  apart: kept as its own (`own_states`); the build stops on any other state PLFS doesn't name.
- **Stage 4: the agents' words for two datasets** (`datasets.Words`): the lead's and analysts'
  instructions and the tool descriptions are written from the datasets the desk answers from,
  each named, with what each can't give, its units and what a correlation across states
  describes; of PLFS alone they read as before (checked: identical), so with CPI only those two
  instructions changed (4 of 638 entries). What the groups mean, and the defaults, come from the
  release's own tables. An analyst's tables list keeps only the fields of its task's tables (a
  CPI task isn't shown PLFS's ages). A field whose values hold commas is listed with "; " between
  them (split on commas, CPI's 359 items read as 474, and the task check read "tur" as an item).
  The server reads the release folder by default; the image carries both files.
- **Results across the change of base, said:** an analyst's claim citing a result with the note
  must say so, and so must a brief (span test: "6.09% versus 6.21%" for October 2026 against
  October 2024, the note passed over; with the check, the claim was sent back and said so, 2 of
  the 2 runs that handed in). The refusal for asking a period of an analysis that takes none now
  names value with a list of periods (told only of series and change, an analyst repeated the
  refused call until stopped, 2 of 4); an id cited under the wrong kind with its own code is read.
- Span tests (2026-11-26, two runs each): pick on "Is inflation rising?" and "Which items push
  food prices up?" found the inflation profile 4 of 4; the lead's tasks on them passed code's
  checks 4 of 4; analysts on food items 2 of 2, states and towns against villages 2 of 2 (15-18k
  tokens: 72 figures asked at once and refused before the gap across states), across 2025 see
  above. Groq's daily limit for 120b stopped the last run.
- **Tables side by side, at question time (`join`)**, not a joined table in the release nor a
  profile per pair of tables (their number grows with every pair; most pairs no question asks
  for). 2-4 tables, any datasets, lined up on any fields they all have (state, sector) and on
  time: period for monthly with monthly or annual with annual; year for annual with monthly,
  the monthly table at one month of each year, which the analyst names (e.g. December). A
  survey year against a code-made average of 12 months was turned down: a figure MoSPI
  doesn't publish. Rows only some tables have are listed, not dropped (relate drops them),
  over time only inside the stretch every table covers; at most 40 rows. Each table's
  period is named, and when they differ the result says so; the note on the change of base
  applies to it as to any result. ~320 tokens of tool on every analyst call. relate keeps its
  own pairing for now. Found by it: CPI's 2024 base has no inflation for 2025 (MoSPI
  publishes 2025's on the 2012 base only).
- Span tests of join (2026-11-27, A14 towns month by month, A15 states' 2025 unemployment
  with December 2025 inflation; two runs each). First round 1 of 4 handed in; each failure a
  class, fixed in general: `by "month"` (both A14 runs, the refused call resent unchanged)
  read as period when every table is monthly; a missing period's refusal listed 142 months
  (~700 tokens) and said nothing of the 2012 base's table, so one analyst answered "not
  published" -- stored periods are now written as runs, and a table of the same figure on
  another base (`same_as` in cpi.toml) that has the period is named; an id written with a
  non-breaking hyphen ("join‑7475f9") is read as an id. Then 4 of 4 handed in, each with join
  (A14 one call, ~7-9k tokens; A15 found the 2012 base from the refusal, ~11-15k). One A15
  claim named the second lowest state as the lowest, read off 37 rows: join now writes each
  column's lowest and highest as compare does; then the claim's extremes were right.
- Small-sample outliers by each table's own dataset (`Table.small_groups`): the catalogue
  merged them by field name, so PLFS's rule would apply to CPI's states whatever cpi.toml says.
- Not done: CPI's profiles are 1.3-1.6k tokens, twice PLFS's; whether CPI's states should be set
  apart as outliers at all (they are now: Kerala's 9.49% in December 2025).

**Phase 2: what each call carries no longer grows with every value and table** (2026-11-25).
Tokens per call, measured with no model call:

| | before | after |
|---|---|---|
| lead's list of profiles (every lead call) | 683 | 479 |
| analyst's tables list (every analyst call) | 709 | 615 |

- **Long value lists are matched, not shown.** A field with more than 12 values (the 37 states;
  CPI's items later) is given to analysts as a count. The server matches what they write
  (`Table._check`): the description's synonyms (a religion's followers for the religion, "women"
  for female, "cities" for urban, old state names), "and" for "&", a misspelling close to one
  value only; on a miss the refusal lists the closest values first. This is how semantic layers
  handle fields with many values (Cortex Analyst's synonyms and value search). The lead's task
  check matches the same synonyms, so a task naming "Muslim women" on CWS is now caught; before,
  only "Islam" was. Span tests (2 each): an analyst asked about "Muslim" and "Hindu" women, and
  one about "Jammu and Kashmir", "Tamil Nadu" and "Orissa", each handed in on the right groups
  (4 of 4), with no refused name.
- **What is published together is said once for tables split alike** (the three annual tables
  repeated it, ~165 tokens each), and only for tables with limits. Two tries that didn't work,
  both span-tested. Moving it into the profile replies: the lead read all six profiles, Q8 in 3
  of 4 picks while the list said it would come with them, and Q1 in 2 of 2 after that line went
  (2 of 2 read only the annual three on the old list): it couldn't tell which table held the
  question's groups together. Saying of the monthly tables that every field goes with every
  other made them look the fullest: Q1 read all six, 2 of 2. As built: pick Q1 and Q8 without
  all six, 4 of 4; tasks Q4 and retask R1 pass code's task check, 4 of 4 (tasks Q1 and Q8, 4 of
  4, on the list before its monthly entry went).
- No lookup tools were added: each use would be a model call (~3k tokens), more than the lists
  it replaces.
- **A task asking for a group whose names aren't published together is refused** (Q4's lead put
  Muslim women and Kerala in one task in 1 of 4 span plans on 2026-11-25, and in 1 of 5 eval
  runs; given it, an analyst said so, 2 of 2, at ~11k tokens, and in the first eval passed off the
  all-India figure as Kerala's). Code finds the names (`names_in`; a name inside a longer one
  doesn't count, so "post graduate" is not also "graduate"), but not how the sentence puts them
  together: "Muslim women in Kerala" is one group, "Muslim women against women in Kerala" two.
  One small call (`agents/grouping.py`, gpt-oss-20b, ~430 tokens) reads that, only for tasks
  naming two fields or more (61 of the 207 tasks leads have written); code then asks the server
  whether each group is published (no tokens). A reply it can't read, or a failed call, lets the
  task through: a misread must never block a valid task.
  Measured on every such task leads wrote, labelled by hand, plus 6 written to set the same
  names together and apart (`evals/grouping.py`, 67 cases): what the reply looks like mattered
  most. A list of names was read two ways (one group, or one field's names): 117 and then 106 of
  134 right, 2 valid tasks refused. Each group as an object, one value per field from the names
  found: 61 of 67 right, none refused wrongly, none missed; with the groups read past a stray
  quote that made Groq refuse 4 replies, 62 of 67 on the same replies scored offline. The rest
  give fewer combinations than meant ("women and men in Nagaland" as women, men, Nagaland), never
  a wrong one. Retask span R2 (the lead's plan with that task, refused): the lead gave published
  groups instead, 2 of 2.
  Which names go together is left to the model: a rule in code joining names the reply left
  apart (female, male and Nagaland each alone as female and male in Nagaland) fixed the 2 saved
  replies it applied to, but it reads the reply's shape, not the sentence, and with several
  fields split at once it would guess, and could refuse a valid task. Dropped.
- **The lead is told up front which of the question's groups aren't published** (`Investigation.
  read_question`): the same call, on the question, before the lead's first call; for a group
  that isn't published together, code finds the nearest that are (one name left out at a time,
  asked of the server), and the lead gets one note with the question. Nothing is said when every
  group is published. The question's words are the asker's meaning; the task check stays, on
  each task, as what the analyst will act on. Its refusal is also the evidence a brief needs to
  say the combination isn't published.
- **The call runs on gpt-oss-120b.** 15 harder cases added (H: several fields split at once,
  several values of one field, names that apply to some groups only; 4 not published), 82 in all.
  120b, 2 runs: 162 of 164 groups right, every hard case (30 of 30), no valid task refused, none
  missed, no reply refused by Groq, ~440 tokens a call; its 2 misses are tasks whose label is
  arguable ("and others"; "by gender (male and female combined)"). 20b at low effort had had
  ~85-90% on the 67 easier cases, up to 2 valid tasks refused. 20b at medium effort was not run.
  On the same model as the agents, a free question's calls may be spread over the desk's free
  keys by room in their minute (QuestionKeys.pick), as the agents' are.
- Span tests with the up-front note (2026-11-26): tasks Q4, 4 of 4 asked for the nearest
  published groups (women in Kerala; Muslim women in all of India), none for the combination
  (1 of 4 the day before, without the note), none refused by code. Pick and tasks on Q1 and Q8,
  2 each: as before (needed profiles, not all six; tasks pass code's checks). Tokens: ~370 for
  the question's call, ~480 for each task naming two fields or more (Q1's plan: ~1.3k more).
- An analyst's hand-in cites result ids read by their shape (`Analyses.cited_ids`), however
  written: in saved runs all 12 ids refused as unknown were real ones written as "result
  value-760a28", 8 of them two to an entry. A made-up id is still refused. The lead's brief cites
  finding ids the same strict way as before: its 9 refusals in saved runs were real mistakes
  (a profile cited as a finding, a finding that didn't exist).

### 3.5 Honesty rules built into the text

- Correlations across states describe **states**: people's chances there, not why. "A woman
  looking for work in a high-participation state is more likely to be unemployed" is a fair
  reading; "participation causes unemployment" is not.
- Correlations true by definition are listed as **not findings**.
- Across states, statistical outliers (the small territories, surveyed with small samples) are
  set apart and named, never headlined. In other fields a far-off group is a real, large group
  and a finding, so it stays in: setting outliers apart everywhere had ranked "women minus men
  across education" without its graduate groups (+8.4, +10.6) and dropped it from the profile.
- Every figure names its measure; the two weekly-status measures are never mixed.

### 3.6 The release job (built 2026-11-14)

**GitHub Actions, daily at 19:00 India time, free, no tokens**
(`.github/workflows/stats-desk-release.yml`, `scripts/release.py update`, `release/update.py`;
every dataset since 2026-11-28, each on its own: one failing fails the run, another's new
figures are still tested, committed and deployed):

- **The raw downloads live in the repository** (`data/raw/plfs`, 11.4 MB; user's choice
  2026-11-14), so the job fetches only what's new and builds from the rest. A new month changes
  three ~50 KB monthly files; a new annual year adds ~6 MB once a year. `data/raw/cpi` (24 MB,
  30 files) is not committed yet: until it is, CPI's daily check fails loudly (no downloads
  kept) rather than read as nothing new.
- **CPI's check: two small requests** (measured live 2026-11-28): the row count of our newest
  2024-base All India year (20,040 at MoSPI, 20,040 kept; more = a new month) and of the year
  after (2027: "No Data Found", read as 0). Either fetches that year's All India rows again and
  the states' general index. The 2012 base (ended Dec 2025) and the back series don't change.
- **PLFS's check: three small requests**, measured 2026-11-14: the annual years and the monthly
  years MoSPI lists in its metadata (newest first: a year newer than ours is new, whatever
  MoSPI calls it), and the row count of our newest monthly year (more rows = a new month;
  the metadata's months are pooled across years, so they can't show it). "No Data Found" means
  not published; an outage raises, never reads as "nothing new".
- **What's new is fetched for all three indicators**: a new month = that year's monthly table
  again (MoSPI serves a year as one table); a new year = its tables for the first time.
- **Revisions: MoSPI's figure wins, and it's logged** (user, 2026-11-14: MoSPI's figures are
  the official ones). MoSPI publishes no revision policy we could find; re-downloading the 2025
  and 2026 monthly unemployment tables on 2026-11-14 matched all 459 rows saved on 11-09
  (nothing had been released in between, so that proves little). A re-fetched table replaces
  ours whole; every figure it changed or dropped goes to `data/raw/REVISIONS.md` (date, table,
  row, old -> new) and is counted in the commit message. The release label now ends with a
  fingerprint of every figure ("... monthly to 2026-09 · data 311908"; the same on every build
  of the same figures), so a correction changes it even with no new period, and a follow-up to
  an older brief gets the "re-released, don't mix" warning. Revisions are seen when a table is
  fetched again: a year's monthly table with each new month; annual tables only when their year
  first appears.
- Then: rebuild (the build reads its years from `data/raw`, so a new year needs no code
  change; same profiles byte for byte when nothing changed), offline tests, commit the data as
  github-actions[bot], and start the deploy workflow (a GITHUB_TOKEN push doesn't trigger it).
- GitHub pauses scheduled workflows in a repository with no activity for 60 days.

Still to check: MoSPI's data licence.

---

## 4. Layer 2: the investigation (agents, per question)

### 4.1 The team

| Agent | Model | Job |
|---|---|---|
| **Lead** (principal analyst) | gpt-oss-120b | reads the profiles relevant to the question, finds the patterns that bear on it, forms hypotheses, directs the analysts, decides whether to go on and how, writes the brief. **Does not run analyses itself** |
| **Analyst** (one general kind, several instances) | gpt-oss-120b | carries out one task the lead directs (e.g. "test whether the urban gender gap holds for graduates"), using the analysis MCP server; reports back with a form |
| ~~Skeptic~~ | -- | removed 2026-11-11: code's checks (`agents/checks.py`) rerun every cited analysis in the other period and on the other measure and add warnings (unlike groups compared, outlier states, true by definition, cause words); the lead reads them with the finding and judges it, since it decides what to do next anyway |

No subject-specialist analysts (decided 2026-11-09): with every table stored and described by
code (section 5), what made analysts different -- their own datasets, codes and notebooks -- is
gone. One analyst kind does all tasks. All on 120b: on day 1 gpt-oss-20b failed the analyst
workflow **4 of 4**; 120b followed it **5 of 5** (*measured*).

### 4.2 Orchestration

- **The lead directs, the analysts execute** (chapter 6's supervisor with agents as tools):
  `ask_analysts(tasks)` is a tool of the lead's; each task starts an analyst instance that sees
  only its task (chapter 2: a branch gets its goal, not the parent's conversation). The lead
  says what to find out, not how: the analyst chooses the analysis.
- **Independent tasks run in parallel, by code**: `ask_analysts` takes a list and runs one
  analyst per task at the same time. First it was `ask_analyst(task)`, with the lead told to
  call it several times in one turn; on live runs 1 and 2 gpt-oss-120b made one call per turn
  both times, so parallelism can't be left to the model's choice. `profile` likewise takes
  several names.
- **Parallel, within one budget**: all instances spend from the asking user's Groq key (8,000
  tokens a minute on the free tier), so two at once each run at about half speed. The gain is mostly small, separate contexts, not
  time. Each instance gets a share of the question's token budget (chapter 2's reserved budget).
- **The skeptic is fired by code** on every finding, not left to the lead's choice (chapter 6:
  agents skip optional steps): each task runs the analyst, then the skeptic on its finding, and
  the lead gets the finding with its verdict.
- **Code gathers the skeptic's evidence; the skeptic judges** (decided 2026-11-10). On live runs
  1-2 a skeptic with tools re-fetched figures it had been shown or re-ran the analyst's own
  analysis in other words; it caught nothing (it missed run 1's comparison of young urban women
  with all women) and cost ~45% of a question's tokens. Its checks are mostly mechanical, so
  code runs them: `recheck` reruns each cited analysis in the other period and on the other
  measure, and `flags` names figures compared that differ in more than one field, outlier states
  named in the finding, correlations true by definition, and cause words. The skeptic reads it
  all and gives its verdict in one call with no tools.
- **Limits** (built, `agents/lead.py`): at most 4 analyst tasks per question; one token budget
  for the whole question (60k), because the lead's runtime counts every token spent under it,
  its analysts' and skeptics' included (the meter follows the task); `ask_analysts` refuses
  tasks the budget can no longer pay for, keeping enough for the brief. Per agent: analyst 12k,
  skeptic 6k. Chapter 2's loop detection. A limit stops the next model call, never the carrying
  out of a decision already made (live run 2 lost a skeptic's verdict that way).
- **What each agent sees** (chapter 5): the lead gets the question and the list of profiles and
  reads the profiles it picks; an analyst gets its task and the tables list with every field's
  exact values (620 tokens: a misspelt group costs a refused call); the skeptic gets the finding,
  the results it cites, code's reruns and flags. When to use which analysis is in each tool's
  description, where the model reads it when choosing, not in the agents' instructions.

### 4.3 How the agents compute: an analysis MCP server, run by code

Agents choose **what** to compute; code computes it. The analyses are our own **MCP server**
(chapter 7), read-only over the release file; the analysts and the skeptic connect to it.
MoSPI's MCP server is used only by the release job. Built (`src/stats_desk/analysis/`):

| Tool | What it answers | Example |
|---|---|---|
| `tables` | what's stored; with a name, that table's card | |
| `profile` | a profile's text | |
| `value` | one published figure | urban women 15-29, UR 2025: 18.9 |
| `compare` | every group of a field vs the total, ranked; spread; outliers (states only) | UR by education: graduates 11.2 highest |
| `gap` | a minus b, overall and across another field's groups; where it reverses | women minus men across sector: urban +7.1, rural +0.4 |
| `change` | vs the previous year; monthly: vs the previous month and a year earlier; per group with `by` | UR 2024 3.2 -> 2025 3.1 |
| `series` | one figure over every period; months not published; low, high, largest move | |
| `average` | one figure averaged over a stretch of months, optionally against another stretch; labelled "an average of the monthly rates, not a published figure" | UR Jan-Jun 2026 5.22 vs Jul-Sep 5.03 |
| `trend` | the straight line through one figure's months, against the usual scatter around it: no clear trend / slightly rising / rising; never "significant" (MoSPI gives no margins of error) | UR 2025-04 to 2026-09: -0.2 along the line, scatter 0.3: no clear trend |
| `relate` | across states: ordinary and rank correlation, the states driving a disagreement, BUILT IN when true by definition | LFPR vs WPR r = 0.99: built in |
| `drill` | where to split next: each unset field, how much its groups differ, widest first | UR: education 10.9 points, state 9.1, sector 2.4 |
| `recheck` | the same analysis in the other period and on the other measure; run by code for the skeptic, not offered to analysts | UR headline: 2024 3.2, CWS 5.3 |

How a request reads the data: it names some fields in `where`; every other field with a total is
at its total; age (15+), measure (PS+SS) and period (the latest) get a stated default. Every
result says which figures it is ("UR, annual, 2025 | usual status (PS+SS) | age 15 years and
above | gender = female"). An unpublished combination is refused with what *is* published
("religion x state is not published together. Published together: education x gender x sector
x state; gender x religion x sector; ..."); a wrong value with the valid ones.

Rules in every analysis, in code: only fields with a total are left out of a request; never
average or add rates; groups that contain others ("9.secondary & above") and overlapping fields
(age bands, the two measures) shown but never ranked; months not published are named, never
filled; correlations say they describe states, not causes. **No free SQL** (decided 2026-11-09):
what the menu can't compute, the agent says it can't answer yet, and the menu gets a new analysis.
Not built, because the stored data can't support them yet: real terms (needs wages and CPI),
trends over years (2 annual periods until history goes back to 2017-18), shares (need head
counts; MoSPI publishes rates). Averaging (changed 2026-11-12, user's call after the span tests
showed the lead asking for moving averages): never across groups -- women's and men's rates don't
average to everyone's -- but over months of one figure, labelled, since the labour force barely
changes size month to month. `series` also gives the latest 3-month average against the 3
months before. The two new tools cost the analysts' tool schemas 1,237 -> 1,620 tokens a call.

How a call ends is kept apart on the wire (`_meta` kind): answered; **refused** (the message
says what to do); **broken** (a bug: logged, and kept out of the conversation). Arguments are
checked on our side against the server's schema, because the server silently drops an argument
it doesn't know (measured: `wher` instead of `where` was answered as if absent).

One server process per question, shared by all its agents; tool schemas cost **1,068 tokens**
per call (*measured*; the defaults are said once in `tables`, not in each parameter, which saved
280).

### 4.3b What changed after the first eval (2026-11-11)

The 5 baseline runs ended with no brief 3 times. In order of damage, and what was done:
- gpt-oss called tools named "json" or "commentary" 9 times, with a complete hand-in as the
  arguments; Groq rejected each. The hand-in tool is now named `json`, and a rejected call whose
  arguments fit exactly one tool is made as that tool (`Think._recover`); a hand-in written as
  text is read as the form, with the same checks (3 tries).
- The lead read all 6 profiles, then the budget couldn't pay for its tasks. It now first sees the
  profiles by name and table only, and once findings arrive the profiles shrink to two lines.
  A budget refusal says how many tasks it can pay for.
- An empty brief was accepted; it is now refused.
- The hand-in is one sentence plus result ids, and the lead reads the figures written short by
  code from the results (`analyst.compact`), the reruns and the warnings.
- The brief's numbers must be in the findings' results or code's reruns, not the profiles.
- First-call prompts, *estimated*: lead 1,309 tokens (profile list 322), analyst 2,492.

### 4.3c What changed after the first live question on the page (2026-11-17)

"Why is unemployment so high among educated young people in India?" ran on the real app
(2026-11-14): 49k tokens, 5.5 minutes, no brief. The lead gave 4 tasks at once; two analysts
asked for education "graduate" (MoSPI writes "7.graduate"), were refused, repeated it and were
stopped; one ran out of budget looking figures up one by one; the lead then wrote that
unemployment by education isn't published (its profile showed 11.2% for graduates), as text,
three times, refused each time for a "29" that was only part of "ages 15-29". Fixed:

- **Group names** (`analysis/data.py`): a value matching a published one without its number
  ("graduate" -> "7.graduate") is that one; one that could still be several is refused naming them.
- **Age groups aren't figures** (`analysis/client.py` AGE): "ages 15-29", "15+", "aged 15 and
  above" are left out of the number check.
- **A task that came back empty** (`lead._unfinished`): says it proves nothing about what is
  published, passes on what the server refused (which does), and that the task can be given again.
- **The lead plans** (`agents/plan.py`, user's request): `ask_analysts(approach, tasks, later)`:
  its approach in a sentence or two, the tasks that need no other task's answer (at most 3 in
  the first call, FIRST_ROUND, keeping one to follow up with), and later tasks that wait for an
  answer, each saying which. The later tasks come back to it with the findings, to give as the
  findings make them look or drop. How to plan -- explore as an analyst would (where it is high
  or low and for whom, how it has moved, what moves with it; for a "why", where the problem
  concentrates first, then what goes with it there; tasks that tell competing explanations
  apart) -- is in the plan's field descriptions, read while writing it: in the instructions, the
  same words had the lead skip planning and write its brief from the profiles in 5 of 6 span
  runs (2026-11-18). From a longer prompt the user brought, the instructions took six short
  rules: an overall figure can hide the opposite within groups; the nearest published figures
  stand in for an unpublished combination, they don't answer it; never piece a combination
  together from two published ones; stop when more tasks are unlikely to change the answer;
  keep levels apart from changes. Not taken: its length (~2,500 tokens a call against ~900),
  rules code already enforces, and a JSON-only answer that would break the brief form.
- **The lead's first steps are fixed by code** (`Investigation._next_step`, the API's
  `tool_choice` naming the tool): read profiles, then ask_analysts, before it may hand in; free
  after the first finding, and in a follow-up whose earlier findings can be cited. Where a
  profile already shows the answer (Q2 always, Q5 mostly), the lead wrote its brief from it in 8
  of 12 span runs whatever the instructions said. Groq checks a named call after generating it,
  so a model set on the brief is refused, not steered: the tool is named for one try, the call
  is never rescued as another tool (it was, as the brief), and the next try is the model's own.
  Tasks name groups
  as the profiles write them; the list of profiles says, per table, which fields MoSPI publishes
  together (`Table.combinations`, by code: age groups 15-29 and 15-59 only by gender, sector,
  state; education only for ages 15+; religion and social group never by state). Span tests
  (E1): groups named as published 3/3 (0/3 live); the unpublished combination asked for in 1 of
  3 (2 of 3 without the list).
- **Tried and dropped the same day: tasks as structured fields** checked by code against the
  published combinations, with every allowed group listed in the tool's definition. gpt-oss-120b
  invented field names ("id", "action", "measure1"); Groq refused 5 calls against the schema
  (~4k tokens each); a call that fitted wrote the groups in the sentence and left their fields
  empty, so the check checked nothing. Listing the allowed values in the analysts' own tools was
  measured, not built: +2,700 to +4,700 tokens on every analyst call (the 10 tools' definitions
  are 1,711 now), too much for a key with 8,000 a minute. Also tried: hiding the brief form until
  a finding was in -- the model called it anyway, Groq refused it as "not in request.tools", and
  after 4 tries the turn failed.
- **One answer per group** (user: "two lines on a chart" was an example, for every analysis
  where it means something): `series`, `trend`, `average` and `relate` take `by` -- one line,
  average or correlation per group of a field side by side, and for two groups their gap and how
  it moved (or whether the lines crossed). `compare`, `change` and `gap`'s `across` already did.
- **Groups are chosen the same way in every analysis** (said once, in the rule the tables list
  ends with): `by` a field is every group of it and the total; a list for that field in `where`
  is only those groups and the total; several fields set in `where` pick one combination; `where`
  a list of settings is several groups each set on its own (e.g. rural women in one state, and
  urban women), with the total on what they share. `value`, `change`, `series`, `trend` and
  `average` put them side by side (for two, their difference, saying when they differ in more
  than one field: not like with like); `compare`, `gap`, `drill` and `relate` run within each. `gap`
  takes several groups against one (`a` a list, or `"*"` for every group), each with its earlier
  gaps. Before, `gap` took two groups only: an eval lead asked for graduates and post-graduates
  against everyone in two years, and its analyst needed two gaps and two lookups.
- **Every agent turn is a tool call** (Think `require_tool`: the API's `tool_choice: "required"`):
  told to "just write the answer in plain text", gpt-oss-120b called the tool 3 of 3 times
  (measured). Reading a text reply as the form stays as the backstop. Brief spans Q1, Q2: handed
  in at the first try.
- **Free questions borrow the idle free key** (`llm.QuestionKeys.pick`, user's request): each call
  goes on whichever free key has more room in its minute, while no other question holds the
  other key; checked every 20 s, so a key another question takes is given back within that.

**Two full questions on the real app (2026-11-18)**, "In cities, is the gap between women's and
men's unemployment narrowing or widening?". First run: the lead took "cities" to be unpublished,
answered for all India and said urban-by-gender isn't published (it is); an analyst wrote prose
three times and spent its budget on no analysis. Fixed, and the second run asked for urban
figures, read both profiles, used the two-line `series`, and gave a failed task out again:
- the tables list says what groups mean (`MEANINGS`: urban = towns and cities; no single city);
- a brief saying something "isn't published" is refused unless an analysis in this question was
  refused as unpublished (`_refused_as_unpublished`);
- both prompts: every reply is a tool call, never prose; an analyst runs the closest analysis
  when none does all of a task; the lead never hands in before analysts have reported. Prose
  that slips through gets its own words back with that next move (`when_stuck`), not Groq's
  "issue the call again", which had the analyst repeat itself;
- `gap` gives the same gap a period earlier (and a year earlier, monthly): widened, narrowed or
  reversed, in one analysis;
- two lines over time (`trend` with `by`) say whether their gap is widening or narrowing from
  the straight line through every month against its usual scatter, never from two months
  (`series` describes and gives no verdict, user: series describes, trend judges): the second run's brief called a gap "widening" that swung between 2.1 and 3.8
  points (its line: +0.01 a month against 0.5 of scatter, no clear trend).

**Eval rerun (2026-11-18, `evals/reports/runs_2026-11-18_after_fixes.md`)** against the 11 Nov
baseline, Q1-Q5: briefs 5/5 (was 2/5), points 6/11 (2/11), measure named 5/5 (1/5), wasted
analyses 1 (7), tasks stopped 1 (3), tokens per delivered brief ~33k (~78k); Groq errors 13 (7),
mostly tool calls written as text and recovered (the report now counts those apart). Q6-Q8: 3/3
briefs. Its misses, each traced in the saved runs and fixed:
- Q5 (true by definition): barred from citing the flagged correlation, the lead cited state
  rankings showing the same link. Now any finding flagged true by definition must be said.
- Q7 (outlier): gpt-oss wrote "Andaman &" + a narrow no-break space + "Nicobar"; checks now
  compare text with every kind of space as one (`plain`, checks `_spaced`).
- Q2 (a skipped month, and "fell"): a brief resting on monthly figures that skip a month must
  say so; a claim of rising or falling against a trend's "no clear trend" is flagged to the lead.
- Q1 (six single lookups instead of `gap`): headed off in the tool descriptions, not refused at
  hand-in (that would cost more calls, user). All descriptions were rewritten to one shape: the
  question the tool answers, what it returns, what each setting does, and what to use instead
  (series: the path month by month; trend: the direction; change: two points in time). 1,888
  tokens for the analysts' 10 tools (1,829 before).

**Eval after the second fixes (`evals/reports/runs_2026-11-19_second_fixes.md`, on the free keys).**
Q5 and Q7 now pass their traps; Q1, Q4 and Q8 gave no brief, each traced and fixed:
- the "not published" check matched honest wording ("the figures do not provide the reasons
  why") and demanded a refusal the lead couldn't give for a combination it knew from the tables
  list; refused, the lead resent the same brief until the run stopped with none. Now: only words
  that claim MoSPI doesn't publish something count; code probes the groups the question's
  analyses asked for, taken together, once (`_probe_combination`, no tokens); an unproven claim
  goes to the repair call, so it can't loop;
- told "published only for age 15 years and above", an analyst reported the figures by
  education "not published", and the brief said so, wrongly. The server now answers on the
  nearest published age group or measure, saying so in the result's last line
  (`analyses.nearest`), and "published only for…" no longer counts as evidence of "not published";
- three analysts made no model call for 15 minutes: a Groq request that never answered, waited
  out under the SDK's default 600 s a try. Requests now time out at 60 s (`REQUEST_TIMEOUT`);
- the per-group `trend` didn't list the months MoSPI skipped, so the brief couldn't be held to
  saying so; it does now. A claim saying there is no clear trend is no longer flagged for
  "rising or falling".

Rerun of the three that gave no brief: Q1 2/3 points, Q4 2/2, Q8 a brief but 0/1. Q8's analyst
made five single lookups at ~3k tokens a call, reached its 12,000 and was stopped, its figures
lost. Rather than nudge it after the waste, `value` takes lists (several groups and periods in
one call, with the field's total; at most 24 figures): the call the model reaches for, made
cheap. Code's rerun on the other measure is never moved back to the first measure by `nearest`:
that is the rerun's point.

An analyst stopped before it hands in (its budget, a loop, replies Groq keeps rejecting) has its
results handed in by code: the figures, a claim saying there is none, and a warning that it was
cut short. Tried first and dropped: forcing the hand-in as its next call once about one call of
budget was left. In a span test the model, its task not done, called another analysis instead,
Groq rejected each try, and each was paid in full: 28k tokens on a 12k budget. Stopping at a
limit is how agent frameworks end a run (LangChain's "force", the OpenAI Agents SDK's turn
limit); a claim is the one thing code can't write. Alongside: a step whose tries are all
rejected ends the agent instead of crashing the question; retries within a step stop at the
budget; Groq's "could not be parsed" (half a thought sent as the reply) gets the model's own
words back, as "did not call a tool" did. Already handled, measured on the saved runs: 5 of the
7 rejected analyst calls were rescued by the runtime (a `null` for an optional setting, a
hand-in written as text), so they cost no extra call.

Several groups and the nearest published setting (span test A7: the lead's task said "all
ages", education is published for 15 years and above only). One group refused for that is
answered by `nearest` on the published age, with a note. Several at once had each refusal
caught on its own line as "not published for these settings", so `nearest` never saw it and the
analyst reported no figures. Now, every group refused: the call is refused as for one group (and
`nearest` answers it); some: each of their lines says why. The analyst is told a note means the
figures answer the task on the nearest setting. And `value` takes lists inside a group (each
group over two years: the model's own call, refused before).

The note is put first, under the result's id, and a hand-in is checked against it. Span tests
(A7, 2 runs with the note last, 2 with it first): 4 of 4 analysts used the PS+SS figures and
never said they weren't the CWS asked; where the note sat made no difference. Now code refuses a
claim that doesn't name the setting a cited result's note gives (`check_settings`, next to the
number check): "PS+SS" or "usual status", "15 years and above" or "15+". It costs a call only
when the claim leaves it out.

Settings in the lead's tasks. 31 of the 47 distinct tasks in the saved runs named a measure or
age group, most where the question asked for neither (A7's task, from a question about degrees,
said "all ages" and "CWS"). Two causes. The lead was never told what an analyst uses when a
task names none, so it spelled settings out. And the "published together" line gave
education's age limit but no measure limits, which annual tables have on four splits:
education, religion, social group and the age groups 15-29 and 15-59 are on PS+SS only. Now that
line gives each split's measure limit too, e.g. "education: only by gender, sector, state (ages
15 years and above, measure PS+SS only)", and the lead is told to name a measure, age group or
period only when the question asks about one, with the standard ones the analysts use
otherwise.

Tasks span (Q3, Q4, Q8, twice each) after that: the lead still named a measure in 6 of 6 (12 of
12 over both span runs; the sentence telling it not to was then taken out, code does the job), mostly
the published PS+SS, which does no harm; 1 of 6 asked for graduates on "all ages" and CWS. So
code checks each task in `ask_analysts` (`unpublished_settings`): the groups a task names
(matched on the values as the tables list writes them) on the measure and age group it names,
asked of the server, no tokens, in every table of its indicator (annual or monthly, when the task
says which). A task none of them publishes is refused before any analyst starts, with the
server's nearest setting: "7.graduate (education) on measure CWS and age All ages isn't
published together in ur_annual (the nearest that is: measure PS+SS, age 15 years and above)".
Run over the 47 saved tasks: none refused. It doesn't catch a group written in other words than
the tables list's ("Muslim" for Islam); the analyst's note and claim check stay for those.

Group names, every field: "total" (or "overall") is any field's total, whatever its name
(person, rural + urban, All India, all); a value of another field put under this one is refused
saying whose it is ("'All ages' is a value of age, not of education; its total is 'all'").

### 4.4 Handing in findings

Day 1 showed a nested form (a list of findings, each with six fields) failing as a tool call
2-3 times per run. Findings are now handed in flat: the analysis results the analyst used are
referenced by id, and a short summary. Code checks that **every number in the summary is in
those results** and refuses with the missing number otherwise (built: `Analyses.unbacked`).
Ids are a hash of the request, so the same request always gets the same id, and only ids some
agent of this question was actually given can be cited. A number the analyst worked out itself
is refused on purpose: `gap`, `change` and `relate` compute the differences. Not checked yet:
that a number is cited with the right group and period ("18.9" quoted for men instead of
women); added if live runs show it happening.

The skeptic's verdict ("holds", "holds with a caveat", "does not hold") is checked the same way:
the numbers in its reason must be in the finding's results or in results it ran itself.

### 4.5 The brief

The lead hands in: the answer (2-5 sentences), the findings it rests on, what was ruled out,
what the figures can't tell. Code refuses a brief that rests on a finding that did not hold, or
quotes a number that isn't in the findings' results or the profiles the lead read. The brief
carries each finding with its verdict and the full text of every result it rests on.

Written by code, no model call: **Figures from** (2026-11-12: which table, period and measure
each figure comes from), and a **not-comparable note** in the answer itself (2026-11-14) when
the findings it rests on use different measures or mix annual and monthly figures, e.g. "Note:
the annual figures (2025, usual status (PS+SS)) and the monthly figures (2025-04 to 2026-09,
current weekly status (CWS)) are not directly comparable: different measures and periods." The
first live question had set those two against each other with "However".

**No finding ids in what the reader sees** (user, 2026-11-14): f1, e2... are for the findings
list behind the brief. Code strips "(f1)", "(f1, f2)", "[e3]" from the answer, ruled-out and
can't-tell texts once the brief has passed its checks (`lead.without_ids`), and the form tells
the lead the answer is for the reader.

---

## 5. Memory (chapter 4)

| What | Kind | Written by | Lives |
|---|---|---|---|
| **Release tables**: every published row of each stored indicator, cleaned (readable values, totals normalised, duplicates of a total merged) | facts per release | the release job | one DuckDB file per release, inside the Docker image; opened read-only |
| **Table cards**: columns, totals, fields with no total, combinations that exist, periods, measure | semantic | code, from the tables | in the DuckDB file; served by the MCP `tables` tool |
| Profiles | facts per release | code | files in the image |
| **Question records** (`agents/record.py`, 2026-11-13): one per question, everything about it: tasks, every finding (or why it stopped), every analysis result, each agent's own messages, the brief, usage | episodic | code: at the start, after each finding, at the end | Cosmos DB (in memory locally) |
| **Follow-up context**: written by code from the earlier record (below) | view of a record | code, when a follow-up starts | not stored: rebuilt from the record |

**Agents never call MoSPI** (decided 2026-11-09). Questions are answered only from the stored
tables, all from one release, so profiles and drill-downs always agree; a question outside them
is "not covered yet", and coverage grows by adding indicators to the release job. The notebooks
and "fetches that worked" (day 1) existed to help agents call MoSPI, so they go.

**Stored now:** PLFS unemployment, participation and worker share; annual 2024 and 2025,
monthly 2025 and 2026. Back to 2017-18 once everything works.

No model writes to anything a later run trusts.

**One record per question** (decided 2026-11-13; the standard shape: LangGraph's state with a
checkpointer, Google ADK's session, the OpenAI Agents SDK's sessions). Everything about a question
lives in one object, which is what is saved, and every model call's context is a view of it built
by code. Not one chat shared by all agents: each agent's own messages are kept inside the record,
since an analyst paying for the lead's chat on every call would waste tokens. The first API
version kept findings, results and transcripts in separate objects and saved a brief assembled
from some of them at the end, which left a follow-up too little to cite.

Size (*measured* on the last three saved runs, old system): 49-59k tokens SPENT per question
(every call re-sends instructions, tools and history), but only 9-12k tokens of messages and
2-6k of results WRITTEN: the record is ~15-20k tokens, ~80 KB, under Cosmos DB's 2 MB an item.

**Follow-ups** ("and what about women?" after a question about youth unemployment): code writes
the lead's opening from the earlier record (`lead.follow_up_context`):
- earlier questions in the conversation, one line each; the last brief (answer, figures from,
  ruled out, what it can't tell);
- the last question's findings as e1, e2... (this question's are f1, f2... again): task, claim,
  warnings, figures written short; the ones its brief didn't use marked so;
- their results loaded back into this question's results, so the brief can cite e1 and quote its
  numbers through the same number check, without asking analysts again. If MoSPI re-released the
  figures in between, they are not loaded and the lead is told not to mix them;
- at most 1,500 tokens: past that, unused findings lose their figures, then themselves, then the
  older questions go, then the used findings' figures.
Not shown: the stored messages (~10k tokens, where Groq takes 8k a call); kept for reading back,
evals, and a better context builder later. Analysts still see only their task.
Records live in the store (Cosmos DB), not in memory, because the host shuts an idle machine down; a
follow-up 20 minutes later must still find its question.

---

## 6. Context engineering (chapter 5)

| Mechanism | Effect (*measured*) |
|---|---|
| Profiles instead of raw tables | ~550-650 tokens per indicator, built from ~5,500 rows |
| Table cards instead of exploring a table | ~420-510 tokens per table: columns, totals, what's published |
| Rows stay in the release file; agents get analysis results | no agent ever reads raw rows (on day 1 a model shown 5 of 8 rows invented the other 3) |
| Old intermediate results shortened in the history (`shorten`); results carrying reported numbers never | day 1: prompts held at 1.8-2.4k instead of growing to 3.7k |
| Tool schemas trimmed | day 1: 837 -> 611 tokens |

Day-1 mechanisms for agents that called MoSPI (compacting its responses, notebook pages) went
with that design; their measurements are in the archive.

---

## 7. Models, limits and cost

- Groq free tier per model: **8,000 tokens a minute, 200,000 a day (rolling 24 h), 8,000 per
  request**. Groq's minute limit **refills continuously** (133 tokens/s), and Groq charges what a
  call uses, not `max_tokens` (*measured*).
- **Users bring their own Groq key** (decided 2026-11-10). Each user's limits are Groq's on
  their own account, so the app keeps no per-user or app-wide daily counts. Keys are never
  stored or logged: sent with each request over HTTPS, held in memory while that question runs,
  and checked first with Groq's model list (no tokens), so a mistyped key fails in a second.
- The governor: a refilling bucket **per key and model** (built 2026-11-12: the key in use is
  set for one question by `llm.using_key`; the governor knows it only as a hash); reservations of
  prompt + a typical reply; refused before sending if a request could never fit. It cut one
  analyst run from 425 s to 78 s. A user's bucket takes its size from Groq's
  `x-ratelimit-limit-tokens` header, so a key on a paid plan isn't held to the free tier's 8,000 a
  minute, and counts no day (Groq's 429 says when it's spent). The server's own key (scripts,
  evals) keeps the free tier's daily count.
- **A token budget per question** stays: it protects the user's own quota from a runaway loop.
  If Groq says the key's daily allowance is spent, the question stops and says so.
- Day 1 analyst runs: 16-30k tokens each (*measured*), most of it rediscovering MoSPI's codes
  and rejected forms; the release file and flat hand-ins remove both. An investigation is
  *estimated* at 30-50k tokens: **about 4-6 investigations a day per free-tier key** on 120b. To
  be measured, then this line updated.

---

## 8. Serving

- **API** (built 2026-11-12, `src/stats_desk/api/`): FastAPI, all async.
  - `POST /questions` {question, follow_up_of?} with the key in the `X-Groq-Key` header streams
    server-sent events: `started` (the brief's link, at once), `step` (one per agent event, from
    `api/progress.py`: who (lead, f1..., code, desk), what (thinking / thought with its tokens /
    waiting on Groq's minute / an analysis call and its result, refused or not / a task handed
    out / a finding in, with its figures and code's reruns / code's recheck), and a plain line
    for a reader or none: "Analyst 1 started: ...", "Analyst 1: gap on ur_annual, female against
    male (15-29 years)", "The lead is writing the brief"; finding ids stay out of the lines (user,
    2026-11-14)), then `brief`, `paused` or `failed` (said in plain words).
  - **The page** (built 2026-11-14, `api/web/index.html`, served at `/`; `/?brief=<id>` opens a
    saved brief): a question box with a short intro and the free/own-key choice (`GET /free`: the
    visitor's free questions left); the run as it happens -- the steps (profiles, tasks, analysts,
    code checks, brief), counters (time, model calls, analyses, tokens, findings), an
    orchestration map (lead, analysts, code checks, the analysis server's 12 analyses, with dots
    for each hand-off, call and result), a timeline per agent and a live log; then the brief: the
    answer, the findings it rests on with their figures and code's reruns, what the figures can't
    tell, a follow-up box and the link. Plain HTML and JavaScript, no build step: the stream is
    read with `fetch` (a POST, so not `EventSource`). Mocked first with a replayed example run and
    agreed with the user before it was wired up.
  - **Replaying a saved run** (2026-12-09, for a demo that doesn't hang on Groq's free tier):
    every step the page is shown is also kept in the record (`steps`: each with its second into
    the run; a carried-on run's go on after the first part's). `GET /briefs/{id}/steps` returns
    them; a saved brief that has steps shows "Replay how it ran", which feeds them to the same
    `onStep` the live stream uses, at their own pace with any gap over a second cut to one (the
    clock skips the cut, so it and the timeline show the run's own seconds), the brief last.
    Runs from before have no steps and no button. Kept over a restart only by a store on disk
    or in Azure: `STATS_DESK_STORE=file` (below) for local demos.
  - The question runs in a task of its own, its record saved at the start, after each finding
    and at the end. **Closing the page stops it** (decided 2026-11-13): a serverless host keeps a
    machine only while requests are open, so a question left running after its stream closed
    would be cut off. What it found is saved, status "stopped". A comment line every
    15 s keeps the stream open and notices a closed page.
  - `GET /briefs/{id}` (by link; "running" with the findings so far while it runs), `/examples`,
    `/profiles`, `/profiles/{name}`, `/health`: no key, no tokens.
  - Refused before anything runs: a key Groq refuses or that can't use the models (401, checked
    with Groq's model list, no tokens); a second question on the same key while one runs, on any
    machine (409: a lease in the store); more than `STATS_DESK_MAX_RUNNING` (10, to measure)
    questions on one machine (503, Retry-After).
  - **Free questions** (decided 2026-11-13, user): with no key, a question runs on one of the
    desk's own keys (`STATS_DESK_FREE_GROQ_KEYS`, each on a different Groq organisation, since
    limits are per organisation), one not busy with another question.
    - Per visitor: `STATS_DESK_FREE_PER_VISITOR_PER_DAY` (3, new questions and follow-ups
      together), by a hash of their address, never the address, kept in the store so every
      machine agrees. No fixed number of questions per key.
    - Which key: the free keys are used by the desk alone (user, 2026-11-13), so the desk counts
      each one's tokens over the last 24 hours itself (every model call adds to an hourly slot in
      the store; 25 slots summed: up to an hour too much, never too little). A question starts on
      the key with the most left, never on one under `STATS_DESK_FREE_MIN_LEFT` (20,000). Groq's
      replies can't tell us: they show the minute's remainder only. `/health` shows each free
      key's tokens left.
    - Calls Groq rejects (malformed tool calls, a few a question with gpt-oss) are charged but
      come with no token count (*measured* 2026-11-13: the error body holds message, code and
      the rejected text only; two rejected calls cost 447 and 567 of the minute's tokens with
      max_tokens 300 and 1,000, so what was written is charged, not the allowance). They go on
      the count as an estimate: that call's full context + the larger of the visible rejected
      text (counted exactly) and a typical reply for the agent (analyst 200, lead 300: above 9
      in 10 saved replies, which were 117 and 192-264; rejected calls ran longer).
    - Backstop: a key that runs dry mid-question anyway (Groq's "daily limit") is marked spent
      until Groq's Retry-After (every machine skips it), and the question carries on on the other
      free key at once (`llm.QuestionKeys`: the first analyst to hit the limit switches, the
      others retry on the new key). Not yet seen live: that Groq's message says "per day" and
      sends Retry-After (1 hour assumed if not).
    - With no free key left the question **pauses**: saved, and the visitor is told; their
      choice to carry it on with their own key (`POST /briefs/{id}/resume`) or leave it.
    - Worst case for abuse: the free questions run out for the day; the keys are free-tier, so
      nothing is charged. A VPN gets round the per-visitor count.
  - **Carrying a question on** (`POST /briefs/{id}/resume`; paused, or its page closed; at most
    3 times): a fresh lead conversation built from the record -- its findings so far, the tasks
    that didn't finish (listed, to give again if needed); new tasks numbered after the old ones;
    the earlier run's lead messages kept under their own name. A free question paused because the
    desk's keys ran dry doesn't count against the visitor again; one stopped by closing the page
    does. A question that ran on the user's own key needs that key to carry on.
  - Several machines can run side by side: what they must agree on (key leases, free counts,
    records) is in the store; each machine has its own governor buckets, which is right because
    one key runs one question at a time.
  - A question streams for ~5-6 min: the host must not cut a request off by its length (see the
    host, below).
  - `scripts/publish_brief.py <id> [--off]` makes a brief a public example.
- **The analyses**: one shared analysis server per machine (2026-11-13), MCP over HTTP on the
  loopback, started with the app and restarted if it dies; each question opens its own
  connection and keeps its own results. Replaced one stdio child per question (the desktop-app
  pattern: a Python and DuckDB process per question). Scripts and evals still start their own.
- **Who sees what** (decided 2026-11-10): a few chosen briefs are public examples, so a visitor
  without a Groq key sees the product working; any other brief opens only by its link.
- **Web page**: to the user's details (pending).
- **Async**: analyst instances in parallel; MoSPI fetched one page at a time by the release job; DuckDB in a worker thread; one event loop for many users.
- **Guarding our own server**: a cap on questions running at once on each machine (in memory).
- **Docker** (from step 3, decided 2026-11-10; `Dockerfile` written 2026-11-12; built and run
  2026-11-13: 437 MB, non-root user `desk`, no `.env` inside, both servers up in ~7 s, health
  check healthy, the pages and the 401 for a keyless question as expected; the first build found
  a bug -- `COPY --chmod=444` gave the folders it created 444 too, so the app couldn't reach the
  release file -- fixed by creating them first). Locally: `docker run -p 18080:8080 stats-desk`
  (port 8080 is taken on the dev machine). The same image is tested and rebuilt by the release
  job and served by Azure Container Apps. Two stages (install with uv's lock file, then a slim
  runtime), non-root, release file read-only, health check, one worker. `.dockerignore` keeps
  every `.env` out of the image.
- **Store** (`api/store.py`): Azure Cosmos DB when `STATS_DESK_STORE=cosmos`; on disk when
  `STATS_DESK_STORE=file` (2026-12-09: local runs kept over a restart, for replaying; a JSON
  file per brief and one for the counts, blocks and usage, each written whole then swapped in;
  leases in memory, so a dead process's lease holds no key); in memory otherwise (tests, local
  runs). Question records (the whole record as one JSON field, so the database
  indexes a handful of fields, not every message), key leases, daily visitor counts, free keys'
  hourly token counts, spent-key blocks. Never a key or an address. Every store passes the same
  checks (`tests/test_store_contract.py`; on Cosmos 2026-11-14, 7/7, including four claims of one
  key at once -- one wins -- and counts written at once adding up).
- Settings: `.env.example` lists every variable.
- **Host: Azure** (decided 2026-11-14). Google Cloud was the plan, but its billing sign-up
  refused the account with OR_BACR2_59 (Google's own check, after the card's ₹2 test charge
  went through; Google's forums show the same code across accounts and cards, no fix but its
  billing support). Azure's free account went through. Everything in resource group
  `stats-desk`, Central India (Pune):
  - **Azure Container Apps** (Cloud Run's counterpart): scales to zero; free each month 180,000
    vCPU-seconds, 360,000 GiB-seconds, 2 million requests. Its front end ends a request after 240 s
    of SILENCE: the stream's comment every 15 s should keep it open -- to confirm on the first
    deploy (only a third party's lab says so).
  - **Azure Cosmos DB, free tier** (one account per subscription, chosen at creation, for the
    life of the account): account `statsdesk60c821`, database `stats_desk` at a FIXED 1,000 RU/s
    (the free amount; never autoscale), shared by containers `briefs`, `leases`, `counters`,
    `blocks`, `usage` (partitioned by `id`). Signed in to by identity (no password): the app's
    managed identity on Azure, `az login` locally, each with the "Cosmos DB Built-in Data
    Contributor" role on the account.
  - **The image on GitHub Container Registry**, not Azure Container Registry (which has no free
    tier, ~₹400 a month).
  - **Deployed 2026-11-14**: Container App `stats-desk` in environment `stats-desk-env` (no paid
    logs), https://stats-desk.kindrock-535a71d1.centralindia.azurecontainerapps.io, image
    `ghcr.io/venkatdatta2402/stats-desk:2026-11-14` (public). 0.5 CPU / 1 GB, 0 to 1 replica,
    scales to zero 300 s after the last request (user kept 5 min: people read and think between
    questions). Its system identity has the Cosmos data role; the free Groq keys and Langfuse
    keys are secrets on the app. Woke from zero and answered in 5 s; reads Cosmos by identity.
  - **What it can cost** (2026-11-14): only Container Apps, billed while awake. One question ≈ 6
    min answering + 5 min idle ≈ 330 vCPU-s and 660 GiB-s, so the free grant covers ~500 questions
    a month run alone (more when they overlap), or ~1,000 page wakes. Cosmos can't cost (fixed at
    the free 1,000 RU/s; over it, requests wait, not bill); egress (100 GB free), identity, image,
    budget: free. Worst case, something keeping it awake all month: ~₹2,500-3,000 (third-party
    per-second prices, approximate).
  - **At once** (current settings): up to 10 questions on the one machine (`STATS_DESK_MAX_RUNNING`),
    at most 2 of them free (one per free key).
  - **Long streams** (*measured* 2026-11-14, a temporary test app in the same environment, then
    deleted): a silent stream was cut at 241 s; one with a comment every 15 s ran its full 330 s.
    So the cutoff is real, and the app's comments are what let a long question finish.
  - **How many fit** (*measured* 2026-11-14): the image in Docker limited to 0.5 CPU / 1 GB as on
    Azure, against a stand-in for Groq (2-6 s a reply, the real agents, analysis server and
    checks; `STATS_DESK_GROQ_BASE_URL` points the app at it): every question finished at 1, 2, 5,
    10, 15, 20 and 30 at once, in ~80 s each (as fast as one alone). Memory 245 MB idle, 272 MB
    at 10, 352 MB at 30; CPU reached the 0.5 limit from 15 on without slowing anything (the
    questions mostly wait on the model). Live, with Langfuse and Cosmos, one question peaked at
    391 MB, so the real figures run higher. The limit is the keys, not the machine: one question
    per key, two free keys.
  - **First live question** (2026-11-14, free, "Is unemployment among young people rising?"):
    brief in 120 s, 22,609 tokens, 9 model calls, 2 tasks; the stream's 15 s comments arrived
    on time; record saved in Cosmos; the free key's own count went down by exactly 22,609; the
    visitor count keyed by the caller's own address (X-Forwarded-For's last entry is right on
    Container Apps). Azure's metrics: CPU peak 0.048 of 0.5 cores, memory peak 391 MB of 1 GB
    (app + shared analysis server, one question). Quality: the brief set the annual figure (usual status, 2024 to 2025, fell
    0.4) against the monthly one (weekly status, Apr 2025 to Sep 2026, rising) as a
    contradiction, without saying they are different measures and periods.
  - **Cost guard** (user, 2026-11-14): the hard limits above, and a **₹1 monthly budget** on the
    subscription (`stats-desk-budget`): at 100%, one email to the owner and the action group
    `stop-stats-desk`, which runs Logic App `stop-stats-desk` (its identity is Contributor on the
    app only) calling Container Apps' stop action. Tested by firing the Logic App by hand: the
    app stopped, the site went 404; started again with the `start` action. Free grants never show
    as cost, so ₹1 means "the first rupee of real charges". Azure's cost figures lag 8-24 h: a
    few rupees of overrun is possible.
  - The free account's ₹19,045 credit ends 14 Dec 2026: it must be upgraded to pay-as-you-go
    before then, or Azure switches the subscription off (the always-free amounts apply only after
    upgrading).
- **Storage, all free**: release tables and profiles inside the Docker image (rebuilt by the
  release job); Cosmos DB free tier for records, leases and counts.
- **No Redis** (decided 2026-11-10). Every job it could do here is done already: follow-ups and
  saved briefs by the store (read once when a follow-up starts, written as a question goes:
  Redis's speed saves milliseconds on a question that takes minutes, and briefs must be kept
  permanently anyway); limits by Groq on each user's key; the per-minute bucket in memory, right
  because one key runs one question at a time.

---

## 9. Safety and honesty rules (enforced in code)

1. No number without a published cell behind it.
2. Never mix measures (CWS / PS+SS), base years or overlapping age bands.
3. Never average or add rates; MoSPI's total rows are the totals.
4. Only fields with a total can be dropped from a split.
5. Gaps are said, never filled.
6. Correlations describe states, not causes; built-in ones are not findings.
7. Small or outlying groups are flagged, never headlined.
8. A release with a new shape stops the profile build.

---

## 10. Testing and evaluation

- **Offline, no tokens** (63 tests): governor, agent loop and tools (on a scripted model), the
  MoSPI client (paging, errors returned as success, rate limits, breaker), profiles and the
  release file (real 2025/2024 PLFS numbers in a trimmed fixture), the guard, every analysis,
  the server over MCP (in-process, and as a child process on the real release file), the
  hand-in number check.
- **Live**: every run saved before anything judges it.
- **Observability** (built 2026-11-11, `core/trace.py`, from ask-the-cookbook's traces.py): one
  record per question of every model call (agent, tokens, seconds, seconds waiting for Groq's
  minute limit, Groq's error) and every analysis run (by an agent or by code, arguments, result
  id or refusal, seconds), how it ended, totals and cost if paid. Kept with the run, a log line
  without the question's text, and Langfuse (this project's own; on only when its keys are set;
  never able to break a run). In Langfuse each question is a tree: the lead, its ask_analysts
  call, under it each analyst and its calls.
- **Evaluation** (built 2026-11-11, `evals/`; no model judge: the numbers are checkable by code).
  8 questions (`evals/data/golden.json`): a gap, a trend, a comparison across states, a
  combination MoSPI doesn't publish, and 4 traps (a link true by definition, a pattern that held
  one year only, a top figure from a small-sample outlier, a question asking for a cause). Every
  answer-key number comes from an analysis call, and a test reruns them on the release file;
  another test keeps the questions and their answers out of every prompt and tool description.
  Q1 is the question the agents were tuned on (live runs 1-3): not a clean test.
  - outcome, by code: a brief or not; answer-key points made (their numbers in the brief); the
    measure named; the traps' checks; numbers in no result; numbers only in a profile; cause words
  - path, by code: reference steps covered by the first result holding their numbers; precision
    over the analyses the agents chose; wasted analyses; findings built from chained single
    figures; the lead's tasks listed for marking by hand (hypothesis or lookup)
  - cost, from the trace: tokens by agent, calls, seconds, waiting, Groq's errors, tasks stopped
    or refused
  - `python -m evals.collect_runs` (spends ~40-60k a question; resumable across days) then
    `python -m evals.score evals/runs/<file>.jsonl` (free) -> `evals/reports/<file>.md`
  - Not measured: reliability (one run per question on the free tier).

---

## 11. Layout

Code is grouped by the job it does; everything the code produces lives under `data/`.

```
projects/stats_desk/
├── pyproject.toml, uv.lock          own dependencies (uv)
├── DESIGN.md                        this file
├── src/stats_desk/
│   ├── config.py
│   ├── core/       used by the agents: AI calls (llm), governor (Groq limits), meter,
│   │               events, tools, agent loop (runtime)
│   ├── release/    the release job: MoSPI client (mospi), lookups and totals (cells),
│   │               statistics (stats), profiles (build), the release file (store)
│   ├── analysis/   the analysis MCP server: reading requests (data), the calculations
│   │               shared with the profiles (compute), the tools' answers (analyses),
│   │               the server, the agents' side of it (client)
│   ├── agents/     Agent, forms, answer (agent); analyst; code's checks (checks); the
│   │               question's record (record); lead, investigation, follow-ups (lead)
│   └── api/        the web layer (app); questions: starting, running, keys, carrying on
│                   (desk); the machine's analysis server (analysis_server); records, key
│                   leases, visitor counts, key usage (store); progress lines (progress)
├── scripts/        release (update | check | fetch | build, every dataset or --dataset), ask (one live question)
├── runs/           saved live runs: brief, transcripts, results, usage
├── data/
│   ├── raw/        downloads from MoSPI (not committed)
│   ├── release/    plfs.duckdb: the stored tables, their cards, the profiles
│   └── profiles/   the profiles as text, for reading and diffing in git
└── tests/          offline tests; a trimmed copy of real PLFS as fixture
```

## 12. Status and build order

| Done | |
|---|---|
| Async core: model client, governor, meter, runtime, tools | ✓ |
| MoSPI client for the release job (paging, pacing, errors, rate limits) | ✓ |
| Profile engine for PLFS (UR, LFPR, WPR; annual and monthly) | ✓ built from live data |
| Release file `data/release/plfs.duckdb`: 6 cleaned tables, a card each, the profiles (2.6 MB, built in seconds) | ✓ |
| Analysis MCP server: 9 analyses, refusals that say what's published, results by id, hand-in number check | ✓ |
| Profiles built from the stored tables with the tools' own calculations (one copy of each rule) | ✓ |
| Offline tests for all of the above | ✓ 63 pass |

| To build, in order | Tokens |
|---|---|
| 1. ~~Analysis MCP server~~ done 2026-11-10 | 0 |
| 2. Lead, general analyst (parallel instances), skeptic; the brief | live tests ~50-100k |
| 3. ~~API with SSE, user's Groq key, governor per key; brief store; Dockerfile~~ written 2026-11-12; ~~one record per question, follow-ups from it, free questions on the desk's keys, shared analysis server, several machines~~ 2026-11-13; image built and run 2026-11-14; host moved to Azure, Cosmos DB store passing its checks live (132 tests + 7 live) | 0 |
| 4. Azure Container Apps deploy (image on GitHub Container Registry, managed identity, cost guard), release job on GitHub Actions | 0 |
| 5. Evaluation set and runs | ~200k, spread over days |
| 6. History back to 2017-18; more datasets (CPI first); web page | — |

Removed 2026-11-09 (archived outside the repo, in _archive/stats_desk_day1): the day-1 subject
analysts and their MoSPI tools, notebooks, "fetches that worked", free SQL and its hand-in form,
the per-question DuckDB sandbox, the day-1 live-run script, recorded responses and runs.

## 13. Open decisions

1. Web page details.
2. A free "what's new" page straight from the profiles, with no AI?
3. Which datasets after PLFS (CPI suggested first, for real wages).
