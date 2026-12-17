# Adding a dataset

A dataset is its **description** (`datasets/<key>.toml`: what it holds, its fields and
indicators, the words agents read) and, only when its rows have quirks a description can't say,
a **source module** (`release/sources/<key>.py`: how MoSPI's rows become clean tables). Without
one, the generic source builds it from the description alone (`release/sources/generic.py`).
Everything else is shared and needs no change: storing, the totals check, cards, profiles, the
analyses, the agents' instructions, the web page, the daily release job and its workflow. Worked
examples: HCES and CPIALRL (`hces.toml`, `cpialrl.toml`, no module: drafted by the importer,
reviewed, built generically);
PLFS (`plfs.toml`, `sources/plfs.py`) and CPI (`cpi.toml`, `sources/cpi.py`); for a financial
year and amounts, NAS; for two splits of one index, IIP; for a deep hierarchy and a rate worked
out from an index, WPI.

## Datasets: held and next

MoSPI's MCP server serves 34 datasets (`list_datasets`, 2026-12-03). The desk holds seven:

| Held | What |
|---|---|
| PLFS | jobs: labour force rates, earnings, job conditions, kinds of work |
| CPI | consumer prices |
| NAS | national accounts: GDP, its parts, national income, states' economies |
| IIP | industrial production |
| WPI | wholesale prices |
| HCES | household consumption spending (the first drafted by the importer, built with no module) |
| CPIALRL | consumer prices for agricultural and rural labourers (the second; its draft matched the reviewed description fact for fact once the importer learnt what the first draft missed) |

Next, each drafted cold by the importer (`scripts/import_dataset.py`), reviewed, and built by the
generic source; what a draft gets wrong is fixed in the importer before the next:

1. **NFHS**: family health (fertility, mortality, nutrition, family planning). Survey rounds, not
   years.
2. **UDISE+**: school education (schools, enrolment, teachers). Mostly counts, and many
   indicators.

Then by what people ask: higher education (AISHE), living conditions (NSS78), services output
(ISP), time use (TUS), the informal sector (ASUSE), trade and payments (RBI). Compilations of
other surveys' figures (GENDER, ENVSTATS) last or never. A question on a dataset not held is
answered as outside what the desk covers: agents are told only what the held datasets hold.

Steps 1-6 spend no tokens. Steps 7-8 do: ask before running them.

## 1. Probe MoSPI

Find out at MoSPI's MCP server what the dataset is: its name, the filters `get_data` needs (and which
ones it quietly defaults when left out), its indicator codes, its columns, its frequencies, and how
far back it goes. Write what you find at the top of the description, as `cpi.toml` does.
`release/mospi.py` is the client.

Start with the importer (`release/importer.py`):

```
.venv\Scripts\python.exe scripts\import_dataset.py probe <MCP name>
.venv\Scripts\python.exe scripts\import_dataset.py draft <key>
```

It drafts the description's structure from one whole period of rows per base and frequency:
filters, bases, kinds of table, figures and units, fields, splits, hierarchy, totals, groupings,
renames. A dataset of indicator codes is probed indicator by indicator, each kind of year and each
breakdown its metadata lists. Everything it can't decide is marked `REVIEW` and listed. Read the
rows yourself too: the checks below are what it was built from.

What probing PLFS's other tables taught (2026-11-30). Check each of these for every table:

- **Read `get_metadata`'s `parameter_notes` and `api_params` in full, not just
  `get_indicators`.** PLFS's indicator 5 is in the notes only.
- **Count rows for every year, not one.** `get_data` without a year quietly gives the latest
  year only.
  - A year can also need a second filter: PLFS's agricultural years return 0 rows unless
    `year_type_code=1` is passed too. A zero count means "find out why", not "no data".
- **Look for more than one kind of year.** PLFS publishes calendar years ("PLFS 2025") and
  agricultural years (July to June, "2023-24"). They overlap in time and are separate series.
  - Quarters can be labelled by months ("Jan-Mar"), and inside an agricultural year.
- **Find out whether breakdowns are one table or several.** PLFS's calendar years keep each
  breakdown as a separate table (pass one breakdown filter at a time). Its agricultural years
  keep them together, so they can be combined.
- **Coverage changes over time.** The quarterly bulletin is urban only before 2025 and covers 22
  states, not 36.
- **Units and kinds per indicator, and per breakdown.**
  - Rates in %, shares that add to 100 (an `all` row of 100.0), average amounts in ₹.
  - One indicator can mix kinds: PLFS's "distribution of workers" holds shares by industry,
    and, under `employee_contract`, % of regular employees without a contract, whose
    categories overlap.
- **Read what each breakdown measures, not only the indicator's name.** PLFS files its job
  conditions (% of regular employees with no written contract, and so on) as an indicator of
  their own in agricultural years, but in calendar years under "distribution of workers", as a
  breakdown. One indicator can also use a different measure per breakdown (CWS for some, PS+SS
  for others). Fetch a page of each breakdown and look at its rows.
- **One figure can sit under different codes by kind of year.** PLFS's job conditions are
  indicator 5 in July-June years, and indicator 4's `employee_contract` breakdown in calendar
  years. Describe it as one indicator with `codes` and `filters` per kind of year.
- **Expect 0.0 where a group had no one in the sample.** PLFS published LFPR 0.0 for rural men
  not literate in Chandigarh, 2022-23, whose own totals were 27.6 and 71.5. The totals check
  stops the build on such a figure. Find the group, and drop a 0.0 only when its own totals
  prove it isn't a zero, saying so on the card (`sources/plfs.py`, `unsampled`).
- **Plan the description's groups from the probe, and add a group whole.** Every figure and
  breakdown a group's line names comes in together; detail too big or too rough to take now
  becomes a group of its own for later, not a hole in one.
- **Codes and spellings.** Some codes come without names (NCO divisions "111"). Others encode
  their level by width or leading spaces (NIC "  01", " 011", "0111"). Expect stray spaces
  ("total "), typos ("49-53( transport)"), and one group spelt two ways in two fields.
- **Look for rows that can't be told apart.** PLFS's July-June years give status in employment
  for All India 12 times over, with the industry that separates them left blank (every year).
  Group a page's rows by every label: several values under one set of labels is a breakdown
  left blank. Those rows are dropped and said on the card; a label is never guessed from the
  order.
- **Add up a share's parts in the probe.** Find the groups that are inside another, and check
  which ones add to 100. On PLFS's current weekly status, own-account workers and helpers don't
  add up to "all self-employed" (54.0 against 55.2); all self-employed, regular and casual do.
- **Expect a few figures that contradict each other.** Among ~100k shares: groups published as
  all 0.0 (Chandigarh's rural people), a group missing one part (Andhra Pradesh, secondary
  sector, 2025), and a total outside its own parts (Jammu & Kashmir's urban workers in
  "others": 0.9% of everyone, 0.2% of men, 0.1% of women).
- **Look for several estimates of one period** (national accounts: first advance, second
  advance, provisional, revised..., final). Find the order MoSPI's codes give them, and keep one
  estimate a period: a total from a newer estimate than its parts doesn't add up to them. Check
  for one estimate giving a figure several values; which is newest can't be told.
- **Check every column a figure is in.** NAS rows carry two figures each (current and constant
  prices), in different units by indicator (₹ crore, ₹ lakh, ₹, %), and write the same total two
  ways ("Total Gross Value Added", "Total Gross Saving"; and an unlabelled copy a rounding apart).
  Its back series writes 1999-2000 where the rest write 1999-00, and one row has the year "1999".
- **Find which totals aren't published.** NAS's state tables have no All India row.
- **Size each download before fetching it:** rows × ~350 bytes for a narrow table; a row with
  many empty columns takes more on disk (PLFS's distribution of workers: ~640 bytes, 68 MB for
  107k rows). Pages of 100 are paced by MoSPI's limits.
- **Try every base MoSPI lists, even one its parameters leave out.** IIP's `get_indicators` lists
  a 2022-23 base that `get_metadata`'s `api_params` omit, and `get_data` serves it. Bases of one
  index overlap and disagree (IIP 2025-26: 117.7 and 158.9).
- **Find out what is published and what isn't.** WPI is an index only, with no inflation rate
  (CPI and IIP publish theirs). A rate worked out from the index is said so on its card; check it
  against official figures (WPI: off by up to 0.2 points where MoSPI has since revised the index).
- **Look for a column saying which split a row is.** IIP's `type` (Sectoral, Use-based, General)
  says whether its category is a sector or a use: two splits of one index, never crossed.
- **Compare each base's level names and spellings.** WPI's 2011-12 base names its levels
  `majorgroup` and `subgroup` (the 2022-23 base: `major_group`, `sub_group`) and writes
  "Wholesale price index" in sentence case. A hierarchy can skip a level (most WPI commodities
  sit right under their sub-group).
- **Check every name has one parent at each level**, and which names repeat across levels (WPI's
  Milk is a sub-group and a commodity).
- **Expect a month without a figure for seasonal items** (WPI's mango and litchi out of season).
- **Find out how MoSPI revises.** IIP replaces a month's quick estimate in place; WPI revises a
  month two months on. A daily check that only counts rows misses a revision: compare the rows,
  or fetch again what a revision can reach.
- **Find which months a "2023-24" covers.** Nothing in HCES's rows says; its press notes do:
  August to July, a survey year, neither financial nor agricultural (`augjuly`). The importer
  reads such a year as April-March and flags it: settle it from MoSPI's reports, not the rows.
- **Check figures that should agree across indicators.** HCES's food and non-food totals add up to
  its MPCE (another indicator) everywhere but six states in one year. Their rows were copies of
  the states six places before them alphabetically. The build finds a group repeating another's
  block of figures, but only a cross-check tells which of the two is wrong.
- **A breakdown can differ by another field.** HCES's household types are split by agriculture and
  non-agriculture in rural areas only. Nothing to describe: the card's "split together" says it.
- **Look for a measure on some indicators only, and a total never published.** HCES gives most
  figures with and without imputation, but its fractile classes and quantities without only; and
  rural and urban figures, never both together.
- **Look at every unit and blank.** HCES writes quantities in "Kg.", a coefficient with no unit
  ("-"), and a blank figure as "-". Its Gini coefficient has three decimals, kept whole from the
  indicator's `rounding` (0.0005).
- **A row can carry a grid of figures.** CPIALRL's rows give `index_al`, `index_rl`,
  `inflation_al`, `inflation_rl`: two figures (an index and its inflation) for two groups
  (agricultural and rural labourers). Each figure is an indicator (`figure`), the groups a field
  (`[source.figures]`). The importer drafts this and asks what the groups stand for.
- **Two codes can be one indicator.** CPIALRL's code 1 is the general index, code 2 its groups, with
  no group column in code 1: `code = [1, 2]`, and the group field's `empty_is_total`.
- **A base can be asked by another filter's name.** CPIALRL's is `base_year_code` (MoSPI refuses
  `base_year`): `[source] base_filter`. And try each base with each code: probing too little
  made it look as if the 1986-87 base had no groups. It has them, for 20 states.
- **Months can be written inside split years.** CPIALRL's 1986-87 base writes "2019-2020",
  January, for January 2020 (its 2019 base writes calendar years). Check against a figure whose
  month you know, then set the indicator's `months_in`.
- **Look for a 0 that isn't one.** CPIALRL writes Delhi's agricultural labourers' index as 0.00 in
  every month, with an inflation beside it: `[source] zero_is_blank`. It also writes Delhi's rural
  labourers' general inflation as "0" for five months while the index and every group moved. The
  totals check stops on that; name such figures in `[source] not_published`, each with why.
- **Look for a jump that comes straight back.** CPIALRL's Assam index (1986-87 base) went 1,018,
  then 1,223 to 1,251 for three months, then 1,026, while its rural labourers' stayed flat and
  MoSPI's group download gave about 1,030. No check catches this (its groups range widely). List
  every series' month-on-month changes over ~8% and read the ones that come back.
- **Compare a figure two downloads both give.** CPIALRL's groups download repeats the general index,
  differing from the general download's in 23 months (most by 1 point; Assam above; and Andhra
  Pradesh's January 2004 written "0.35"). Take the figure from the download made for it, and name
  the copy in `[source] repeats`.
- **Tell a slip from a price change by a second series.** A real change moves agricultural and
  rural labourers' indices together; a typed slip hits one (CPIALRL's 1986-87 groups: 153 monthly
  moves over 8%, 8 of them slips, Meghalaya's clothing in 2000 a swing in both, kept).
- **A month can repeat the month before.** CPIALRL's Manipur, May and June 2020, every group the
  same (prices carried forward in the lockdown). The copy check leaves time out: only groups
  differing in a field are copies.
- **MoSPI's empty figure can be `null`.** Read as empty, counted on the card as a blank.

## 2. Write the description

Copy `_template.toml` to `<key>.toml` and fill it in. The template marks each key as REQUIRED or
OPTIONAL and says who reads it. Then:

- **Register it.** Add the key to `DATASETS` in `datasets/__init__.py`. Order matters in one place:
  the first dataset's examples are the ones shown to a desk answering from several datasets. A
  dataset conformed to another is built after it whatever the order.
- **Shared fields.** A field another dataset has (state, sector) must say the same `total`,
  `role`, `default`, `plural` and `within`; `Catalog` refuses the files otherwise. Spell its values
  the other dataset's way, with `[source.conform.<field>]`. A field whose name another dataset
  uses for something else gets a name of its own: WPI's group and item are `commodity_group` and
  `commodity` (`[source] levels`), as CPI has a `group` inside its division.
- **Indicators of different shapes in one dataset.** Each indicator can say which tables it has
  (`tables`), its fields when fewer than its table's (`fields`), its own card line (`value_note`,
  `note`) and its unit.
  - `"₹"` makes every analysis, profile and check write it as rupees: "₹19,300", a difference
    "+₹1,200", never "points".
  - A quarter named by months inside a July-June year ("Jul-Sep" of 2023-24) is stored as the
    calendar quarter (2023-Q3): `JULY_JUNE.quarter_in`.
  - **Shares** (groups adding to 100, as PLFS's workers by industry): the field gets
    `role = "share"`, no total and no default. MoSPI's "all" row, 100 by definition, isn't
    stored, so a request names a group (or is refused, naming them) or goes across them. The
    build checks that the parts add to 100 in every group. List the groups inside another under
    `parts_of`, and in `contains` for the agents. A share's profile gives the whole split and each
    group's change at the totals, then the most striking results, each naming its group.
  - A field that is the share in one table and a group in another (PLFS's enterprise type) takes
    two names: the indicator's `rename` maps MoSPI's column for that table only.
  - `fields` can differ by kind of year (`{annual = [...], julyjune = [...]}`) when one kind
    publishes a breakdown the other doesn't.
  - **Amounts whose parts add up** (national accounts' GVA by industry): `kind = "amount"`. The
    build checks the parts add up to the total (within rounding, or 0.01% of the total); a
    grouping's parts count only where the grouping isn't there (`parts_of`). A back series
    joined to the base (`join`) isn't sum-checked before it: MoSPI carries it over figure by
    figure. Profiles list no "gap from the total" for an amount.
  - `"₹ crore"` as a unit writes "₹34,536,796 crore". Convert other scales (₹ lakh) to one unit in
    the source.
  - **A total the source doesn't publish** (NAS's states): `totals_not_published = ["state"]`.
    Its tables need no total row, and a request names a state or goes across them.
  - **Several bases**: one indicator a base (`gdp`, `gdp2011` with `same_as = "gdp"` and `base`),
    as CPI's. A period one lacks is named in the other.
  - **Two splits of one index** (IIP by sector, or by use): two fields, each with the index as its
    total, and each row at the total of the other. The card then says they aren't split together.
    `[source] types` maps the column saying which split a row is.
  - **A rate worked out from an index** (WPI's inflation): its own indicator and table, built in
    the source; its `note` says it is worked out and from what, on its cards and profiles.
  - **A hierarchy that skips a level**: an empty level is stored as its total ("all"), and a
    named value's parents are read from its own rows, so nothing more is needed.
  - **A field whose parts add up, in a table of averages** (HCES's cereals: rice + wheat + ... =
    all cereals, while All India is an average of the states): `adds_up = true` on the field.
    That field is checked by its sum, the others by "the total lies between its parts".
  - **No total for two fields at once** (HCES's item spending: no rural + urban, no all items):
    both in `totals_not_published`. A request names a group of each; the profile is split by the
    field with most groups, once at each value of the other.
  - `"kg"` as a unit writes "9.352 kg", a difference "-0.261 kg". A figure published to more than
    two decimals (its `rounding` below 0.005) keeps them: a Gini of 0.237, a change of -0.030.
- **Agent-facing text** (`holds`, `means`, `groups_mean`, `[examples]` and the rest): plain words,
  official definitions, and never an eval question's or span case's groups or wording.
- **`holds` names the categories people ask by.** The calls that tick a question's datasets and
  groups read the `holds` lines only, never the rows. HCES's items group said "each item
  category", not food, and a question on food spending missed it once in two (span case HP1). Say
  "by division (food, housing and fuel...)", not "by division". The importer's draft lists each
  field's top categories (a long field's subtotals) beside `holds`. A list that names a span
  case's answer names every category of its field (NAS's industries, CPI's divisions), so none
  stands out; a few examples ("cereal, milk, fuel...") never name one.
- **Years that don't start in January.** A year from July to June is a table of its own kind,
  `julyjune` (`[tables.julyjune]`, time column `july_june`, periods kept as written: "2023-24").
  It is never lined up with a calendar year, because it overlaps two of them. A financial year
  (April to March) is `fy` (`periods.FINANCIAL`, column `fy`); its quarters are stored as
  calendar quarters (`FINANCIAL.quarter_of`: Q1 of 2025-26 is 2025-Q2). Code holding a table asks
  its frequency, never a period's shape: "2011-12" is both a month and a split year. A filter
  MoSPI needs before it returns such years goes in `[source]` (PLFS: `year_types`). An indicator
  published in both kinds of year has two tables (`ur_annual`, `ur_julyjune`), which are two
  series, never one line. Every tool then follows one rule, with nothing to add per dataset
  (DESIGN.md §3.4, `analyses.in_series`): a named period goes to the series it is written in;
  one moment goes to the newest; all of time gives each series apart; a year asked in a kind
  that isn't published gets the years sharing the most months with it, each its own figure,
  never averaged; years of two kinds in one call are given side by side. "2023-24" is written
  alike by July-June and April-March years: the kind is read from the words ("FY", "agricultural
  year"), so a new split kind needs its words in `periods.py`. Join one into a single
  timeline only when MoSPI publishes it joined (a back series, as CPI's 2012 base rescaled),
  and describe it with `join`.
- **Groups of indicators.** If the dataset has many indicators or tables, put them in
  `[groups]`, so a question ticks the ones it needs and the lead isn't shown the whole
  dataset. Group what a question asks about together, not one group per indicator, and keep
  indicators that are computed from each other (`[[identities]]`) in one group. A dataset of a
  few tables needs no groups.

## 3. Write the source module, or don't

A dataset whose description says everything needs no module. The generic source
(`release/sources/generic.py`) reads its `[source]` keys:
- `columns` and `other_columns`;
- `units`, MoSPI's unit mapped to ours;
- `blanks`;
- `conform`;
- `copies`, `not_published` and `repeats`;
- `figures` (a grid of figure columns), `zero_is_blank` and `base_filter`;
- each indicator's `code` (one, or a list), `figure`, `months_in`, `filters`, `rename`, `base`
  and `totals_not_published`.

It downloads one request a code (all its years), checks each day by counting each download's rows,
and builds tables of one period a year (any kind) or months. It stops the build on what the
description doesn't say:
- a column it doesn't name, or a breakdown an indicator doesn't hold;
- a unit not the indicator's, a figure that is no number, a year not of its kind;
- copies of one row that disagree;
- a group repeating another's figures, until `copies` names which is wrong.

It says in the build's log when a figure `copies` or `not_published` names is no longer there
(MoSPI corrected it): take it out.

Write a module only for what a description can't say: quarters inside a split year, several
estimates of one period (NAS), two figures on a row, a rate worked out from an index (WPI),
unstated ages (PLFS). `sources.source(key)` takes the module when there is one.

`release/sources/<key>.py` has three parts:

- `jobs(mospi) -> [Job]` lists the downloads that make up the whole dataset.
- `check(mospi, raw) -> [Job]` returns the jobs with something new at MoSPI, in a few small
  requests (the daily job runs it). A series is checked only once some of it is kept: otherwise
  the daily job would start a large first download by itself (PLFS's July-June years).
- `build(raw) -> Built` turns the kept downloads into clean `release/store.Table`s, plus any
  lines a table's profile must say.

The downloads are kept as `{dataset, **filters, rows}` files (`release/update.Raw`). Only this
dataset's quirks belong here, such as renamed values, several bases, or rows to drop. Anything
two datasets would both need belongs in shared code.

## 4. Download and build

Size the download first (rows × ~350 bytes, kept in the repository) and agree it before fetching.

```
.venv\Scripts\python.exe scripts\release.py fetch --dataset <key>
.venv\Scripts\python.exe scripts\release.py build --dataset <key>
```

The build stops when something is wrong: an unknown column, a total outside its parts by more
than the rounding of both (twice `rounding`), a share's parts not adding to 100, a conformed
value the other dataset doesn't have, a figure that isn't a number (MoSPI writes "nan" for one it
doesn't publish, which `float()` reads as a number: return None for it in the source), or a table
with no rows. With the generic source, also a group publishing the same figures as another
throughout. Find which one is wrong against another table's figures, then name it in
`[source] copies` (HCES: six states' 2022-23 rural item spending, each another state's). A figure
written as a number but plainly not one (a total outside its parts because MoSPI wrote "0") is
named in `[source] not_published`, with why (CPIALRL: Delhi's rural labourers' general inflation,
June-October 2025). Read the rows around a figure before naming it: two small misses in CPIALRL
(0.05 points, in the 2019 base's first months) were rounding, settled by the indicator's own
`rounding`.

A big dataset downloads for a while: WPI's 196k rows took about 50 minutes of paced pages. Start
it in the background and build the small parts meanwhile. A slice built from the probe's own
rows catches most mistakes before the download. When it stops, list every group that failed before
writing a rule. PLFS's failures were each a few published slips, each handled in its source
module and said on the card: `unsampled`, `contradicted`, and all-zero groups in
`clean_shares`. A rule that drops figures stops the build when it would drop more than a few. Read the printed cards and
`data/profiles/<key>/*.md`. A profile should read well and stay small: the check in step 5
holds each to 1,700 tokens. Commit `data/raw/<key>` with the release: the
daily job's `check` fails loudly until the downloads are in the repository.

## 5. Tests

- **A slice of real rows.** Put a slice of the downloads in `tests/fixtures/` and build it
  into the tests' release folder in `tests/conftest.py` (`releases_path`), as CPI's is; with the
  generic source, `source(key).tables({job name: rows})` (HCES's). A slice of a few states can't
  bracket All India: set aside that one check, not the others (HCES's `all_but_states`).
- **Leak terms.** Add the groups and words its eval answers turn on to `evals/data/leak.json`
  under its key. Nothing an agent is told outside the data may name them.
- **Span cases.** Add at least two analyst tasks to `evals/data/spans.json`, and "pick" cases
  for its questions.

Then run `.venv\Scripts\python.exe -m pytest -q`. `tests/test_check.py` checks every dataset:

- its description is complete and loads beside the others;
- its source has the three parts;
- every instruction fills from it alone and together with the others;
- nothing agents are told names its leak terms;
- its slice builds and profiles;
- it has span cases;
- a lead call fits Groq's 8,000 tokens a request whatever a question ticks, on the real release
  too once it is built; and the profiles of one group (or of a dataset without groups) are
  listed whole, with nothing left out.

The lead is shown the profiles of what a question ticked (`agents/choosing.py`). The list takes
the room the rest of the call leaves (`lead.list_room`); when everything is ticked, it describes
what fits and names the rest in one line (`lead.profile_list`). Each dataset ticked also adds ~170
tokens to the lead's instructions, so many ticked can't fit even with the list cut short (seven
took the call to 8,212 of 8,000): the datasets are then held to what fits, those the question's
words name first, the rest named to the lead in one line (`lead.fit_datasets`; with all seven
ticked, five fit). A tick-box reply that can't be read is asked for again, then the question's
words decide; never "every dataset" by default. So adding a dataset never breaks the call, but
the more there are, the more a broad question leaves out. What can fail:

- **A profile over `lead.PROFILE_READ` (1,700 tokens).** The lead reads two at once. Shorten the
  profile (fewer lines in `release/build.py` for that shape); don't raise the limit.
- **One group's list doesn't fit whole.** The group is too big for a question: split it in
  `[groups]`. A dataset with two bases has two tables a figure (and a quarterly table each): plan
  groups of a few indicators (NAS: six groups; consumption and investment, the largest, 7,917
  of 8,000).

The tests' release holds a slice of every dataset (`tests/conftest.py`). A source module whose
`tables()` needs every download takes a flag to build what a slice holds (`nas.tables(raw,
slice_=True)`).

An example in one dataset's description must not name another dataset's answer: NAS's leak terms
moved CPI's example state from Gujarat to Rajasthan. Its `holds` and `groups_mean` are told too.
`holds` lists a field's categories in full or by a few examples, and examples never name an
answer: a complete list singles none out, and the tick-box calls need it (they read `holds`,
never the rows). Each answer term a complete list names goes in that dataset's
`in_complete_lists` in `evals/data/leak.json` (NAS: electricity, utility, hotels; CPI: beverages,
electricity): the check then looks for it with the `holds` lines taken out, so it is still refused
anywhere else. `contains` appears only in results, so it may name anything.

A test that lists a dataset's indicators, settings or model calls changes when one is added
(tests/test_choosing.py, test_datasets.py, test_api.py). Update it to the new list; don't
loosen it.

A shape no dataset had before (a new kind of year, a new unit, shares) gets its own test file on
a real slice, as `tests/test_julyjune.py` and `tests/test_kinds.py`: written and read, stored,
analysed, and routed to. Keep the slice under ~600 KB (two genders and two sectors are enough).

When the new tables are built, compare every existing table, card and profile with the release
before the change (copy `data/release/<key>.duckdb` first): they should be identical, and only
the fingerprint should change.

## 6. Re-check the snapshot

If adding the dataset changed shared code, save what agents are told for each existing dataset
before and after the change, and compare. `told(Words([...]))` in `tests/test_check.py` gives
it: instructions, tool descriptions, meanings and examples. An existing dataset's text should
change only where you meant it to.

## 7. Live checks (spend tokens)

Ask first, and run each case twice.

- `python -m evals.choosing`: is the dataset ticked for its questions, and left unticked for others'?
- `python -m evals.indicators`: are its indicators ticked from tasks that name them in other words?
  Add cases to `evals/data/indicators.json`.
- Its span cases (`evals/spans.py`), single steps only.

## 8. Write it up

Add an entry to DESIGN.md §3.4 covering what was particular to this dataset, any change to
shared code and why, and the live results.

Then revise this README and `_template.toml` from what the dataset taught: new keys, a shape,
unit or year format not covered here, something worth probing for in step 1, and any step that
turned out wrong, missing or slower than written. The next dataset starts from what this one
found.
