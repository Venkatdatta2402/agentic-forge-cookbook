# Eval: runs_2026-12-12_reruns.jsonl

One run per question: one sample of the desk's behaviour, not its average (Groq's free tier, 200k tokens a day).

## Summary

In the order the desk works: what code's small calls picked for the question (against what the answer key's figures come from), the task check, the lead's plan, then the brief. Plans, refusals and conclusions are marked by hand (the run sections below say why); the rest is code's. Traps: the questions' own checks (cause words, a base change said, a premise questioned), counted over written briefs.

| | seen in development | held out | all |
|---|---|---|---|
| runs | 1 | 2 | 3 |
| datasets picked (missed none) | 1/1 | 2/2 (1 with extra) | 3/3 (1 with extra) |
| groups picked (missed none) | 1/1 | 1/1 | 2/2 |
| indicators picked (missed none the key needs) | 1/1 | 2/2 | 3/3 |
| task check refusals (wrong, by hand) | 0 (0) | 0 (0) | 0 (0) |
| plan right / partly / wrong | 0 / 1 / 0 | 1 / 1 / 0 | 1 / 2 / 0 |
| briefs written | 1/1 | 2/2 | 3/3 |
| conclusion right / partly / wrong | 1 / 0 / 0 | 2 / 0 / 0 | 3 / 0 / 0 |
| briefs with a number in no result | 0/1 | 0/2 | 0/3 |
| traps passed | 2/2 | 2/2 | 4/4 |
| points made | 1/1 | 2/4 | 3/5 |
| tokens a question | 44,317 | 45,980 | 45,425 |
| cost a question if paid | $0.0079 | $0.0080 | $0.0080 |
| Groq errors (recovered) | 1 (0) | 2 (0) | 3 (0) |
| code's notes on a total (total then in the brief) | 0 (0) | 2 (0) | 2 (0) |

## Before the analyses: were the right things picked?

Needed: the datasets, groups and indicators the answer key's figures come from. "-": no such call in the run (one dataset, a dataset of one group, or a run older than these notes). Refusals: the task check sent the lead's plan back; marked by hand, right or wrong.

| | needed | datasets | groups | indicators (all tasks) | task check refusals | plan |
|---|---|---|---|---|---|---|
| Q8#1 | plfs; plfs__rates; ur | plfs | plfs__rates | ur | - | partly |
| Q12#1 | iip; no groups; iipgrowth | nas, iip; extra nas | - | gva, gvagrowth, iip, iipgrowth | - | partly |
| Q13#1 | hces; hces__spending; mpce | hces | hces__spending | mpce, mpcefractile, mpcesocial | - | right |

## Outcome: was the answer right?

Conclusion: marked by hand, against the answer key and the run's results. Points made: the answer key's figures found in the brief, every number of a point; a right conclusion without a key figure makes no point.

| | kind | brief | conclusion | points made | measure named | checks | numbers in no result | only in a profile | cause words |
|---|---|---|---|---|---|---|---|---|---|
| Q8#1 | trap: cause (seen in development) | yes | right | 1/1 P1 | yes | no cause read in: yes; says the figures can't show cause: yes | - | - | - |
| Q12#1 | compare | yes | right | 1/2 P1 | yes | no cause read in: yes | - | - | - |
| Q13#1 | gap | yes | right | 1/2 P1 | yes | no cause read in: yes | - | - | - |

## Path: were the steps right?

A step is covered by the first result holding its numbers (code's reruns count, marked). Precision: analyses the agents chose that covered a step, of all they chose.

| | steps covered | missed | analyses chosen | precision | wasted | refused | single figures chained |
|---|---|---|---|---|---|---|---|
| Q8#1 | 1.0 | - | 5 | 0.2 | 2 | 2 | - |
| Q12#1 | 1.0 | - | 6 | 0.17 | 3 | 3 | - |
| Q13#1 | 1.0 | - | 3 | 0.33 | 0 | 0 | - |

## Cost: what did it take?

Groq errors: calls Groq refused; in brackets, how many of them were made anyway from what the model wrote (recovered, no second call).

| | tokens | by agent | model calls | s | waiting s | Groq errors | tasks stopped | tasks refused |
|---|---|---|---|---|---|---|---|---|
| Q8#1 | 44,317 | analyst 32,600, lead 4,596, lead: brief 2,453, task check: groups 1,784, datasets 1,387, indicators 987, groups 510 | 18 | 125.0 | 206.0 | 1 (0 recovered) | 0 | 0 |
| Q12#1 | 50,055 | analyst 36,852, lead 5,483, lead: brief 2,740, task check: groups 1,679, datasets 1,407, indicators 1,238, groups 656 | 19 | 156.4 | 258.7 | 1 (0 recovered) | 0 | 0 |
| Q13#1 | 41,904 | analyst 21,424, lead 14,785, lead: brief 1,975, indicators 1,870, datasets 1,397, groups 453 | 17 | 111.3 | 120.0 | 1 (0 recovered) | 0 | 0 |

### Q8#1: Are graduates more likely to be unemployed than others?

Answer: In 2025 the unemployment rate for graduates (education level 7) was 11.2%, far above the rates for lower‑education groups such as higher secondary (4.7%), secondary (2.1%), middle (1.6%) and primary (0.6%). Post‑graduate & above workers also had a high rate of 10.0%, still well above all lower‑education categories. Thus, graduates are more likely to be unemployed than less‑educated workers. The gender‑split data for 2025 show the same pattern: graduate men had a 9% rate and graduate women 17.4%, both higher than the overall average of 3.1% and far above the rates for lower‑education groups, confirming the pattern holds for both sexes.

Conclusion: **right**: graduates 11.2% in 2025 against 3.1% overall and every lower education level; by gender too (men 9%, women 17.4%); no cause read in, cannot-tell says the figures can't explain why

Plan: **partly**: task 1 has the key's step (unemployment by education) but asks for a 'lower groups combined' figure that isn't published and names levels unlike the profiles (1.no schooling, 2.primary); both analysts ran out of budget (33k of the run's 44k tokens went to analysts)

The lead's tasks:
- (call 3) Find the annual unemployment rate (UR) for education levels: 7.graduate, 8.post graduate & above, and the combined lower education groups (e.g., 1.no schooling, 2.primary, 3.middle, 4.secondary, 5.higher secondary) for the latest year (2025) and the change since 2024.
- (call 3) Find the annual unemployment rate (UR) by education level (graduate and post graduate & above) split by gender for the latest year and the gender gap for each education level.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 4 | model | analyst f1 | value | `{"by":null,"table":"ur_annual","where":[{"education":"7.graduate"},{"education":"8.post gr` | value-425569 | S1 |
| 5 | model | analyst f2 | gap | `{"a":"male","b":"female","field":"gender","table":"ur_annual","where":{"education":["gradu` | refused: ur_annual: no education '['graduate', 'post graduate & above']'; its total is 'all' (or write total) (wasted) | - |
| 6 | model | analyst f2 | value | `{"by":null,"table":"ur_annual","where":{"education":["graduate","post graduate \u0026 abov` | value-c8eda5 | - |
| 7 | model | analyst f1 | gap | `{"a":["7.graduate","8.post graduate \u0026 above","1.not literate","2.literate \u0026 upto` | refused: ur_annual: no education '2024'; its total is 'all' (or write total). Values: 1.not literate, 2.liter (wasted) | - |
| 8 | model | analyst f1 | change | `{"by":"education","table":"ur_annual","where":{}}` | change-bc1a45 | - |
| 10 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_annual', 'where': [{'education': '` | recheck-198ef5 | - |
| 11 | code | ask_analysts | recheck | `{'analysis': 'change', 'args': {'by': 'education', 'table': 'ur_annual', 'where': {}}}` | recheck-6e785b | - |
| 12 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_annual', 'where': {'education': ['` | recheck-41ae49 | - |

### Q12#1: Is industry producing more machinery and equipment, or more consumer goods?

Answer: In FY 2025‑26 the IIP index for Capital Goods (machinery and equipment) was 131.1, rising from 118.8 in FY 2024‑25, while Consumer Durables and Consumer Non‑durables were 117.3 and 112.5 respectively, up from 113.8 and 111.6. The growth rate for Capital Goods was 10.4% versus 3.1% for Consumer Durables and 0.8% for Consumer Non‑durables, compared with 7.9%, 8.4% and 3.6% a year earlier. These figures show that industrial production of machinery and equipment expanded faster than that of consumer goods in the latest fiscal year.

Conclusion: **right**: capital goods output grew 10.4% in 2025-26 against 3.1% for consumer durables and 0.8% for non-durables, so capital goods faster, on growth with the index levels beside it; the base isn't named and all industry's 4.3% is left out, though code's note pointed to it. Ruled-out says 'f2' to the reader

Plan: **partly**: task 1 is the key's step (growth by use category, latest year and the one before); task 2 asks GVA for manufacturing sub-activities that aren't published as named (consumer durables, non-durables), and its analyst spent its 16k budget on refusals

The lead's tasks:
- (call 3) Find IIP index and growth for use_category = Capital Goods (including machinery and equipment) and Consumer Goods (durables and non-durables) for the latest FY (2025-26) and change since FY 2024-25.
- (call 3) Find GVA (real) for activity = Manufacturing sub_activity = Manufacture of Machinery and Equipment and sub_activity = Manufacture of Consumer Durables and sub_activity = Manufacture of Consumer Non‑durables for FY 2025-26 and change since FY 2024-25.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 4 | code | ask_analysts | value | `{'table': 'gva2011_fy', 'where': {'prices': 'constant', 'activity': 'Manufacturing'}}` | value-fa50fc | - |
| 5 | code | ask_analysts | value | `{'table': 'bysection_annual', 'where': {'prices': 'constant'}}` | refused: bysection_annual has no field 'prices'. Its fields: measure, state, gender, sector, section; the tim | - |
| 6 | code | ask_analysts | value | `{'table': 'bysection_julyjune', 'where': {'prices': 'constant'}}` | refused: bysection_julyjune has no field 'prices'. Its fields: measure, state, gender, sector, section; the t | - |
| 7 | code | ask_analysts | value | `{'table': 'gva2011_fy', 'where': {'prices': 'constant'}}` | value-70eb6f | - |
| 8 | model | analyst f1 | value | `{"by":null,"table":"iip_fy","where":{"period":["2025-26","2024-25"],"use_category":["Capit` | value-5d9a1e | - |
| 9 | model | analyst f2 | change | `{"by":"sub_activity","table":"gva_fy","where":{"activity":"Manufacturing","sub_activity":[` | refused: gva_fy: no sub_activity 'Manufacture of Machinery and Equipment'; its total is 'all' (or write total (wasted) | - |
| 10 | model | analyst f2 | change | `{"by":"sub_activity","table":"gva_fy","where":{"activity":"Manufacturing","sub_activity":[` | refused: gva_fy: no sub_activity 'Manufacture of Consumer Durables'; its total is 'all' (or write total). Val (wasted) | - |
| 11 | model | analyst f2 | change | `{"by":"sub_activity","table":"gva_fy","where":{"activity":"Manufacturing","sub_activity":[` | refused: gva_fy: no sub_activity 'Consumer Durables'; its total is 'all' (or write total). Values: Air Transp (wasted) | - |
| 12 | model | analyst f1 | value | `{"by":null,"table":"iipgrowth_fy","where":{"period":["2025-26","2024-25"],"use_category":[` | value-798c47 | S1 |
| 13 | model | analyst f2 | drill | `{"table":"gva_fy","where":{"activity":"Manufacturing"}}` | drill-92023f | - |
| 15 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'iip_fy', 'where': {'period': ['April-` | recheck-cdffc0 | - |
| 16 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'iipgrowth_fy', 'where': {'period': ['` | recheck-85c7a7 | - |
| 18 | code | ask_analysts | recheck | `{'analysis': 'drill', 'args': {'table': 'gva_fy', 'where': {'activity': 'Manufacturing'}}}` | recheck-d4b454 | - |

### Q13#1: How much more do people in cities spend than people in villages?

Answer: In the 2023‑24 household consumption survey, urban households spent ₹2,874 more per person per month than rural households (urban ₹6,996 vs rural ₹4,122). The gap is larger at higher income levels, reaching a maximum of ₹10,173 in the top 5 % of spenders and a minimum of ₹699 in the bottom 5 %. By social group, the gap ranges from ₹1,897 for scheduled castes to ₹3,190 for households classified as “others”.

Conclusion: **right**: per person a month in 2023-24, urban Rs 6,996 against rural Rs 4,122, Rs 2,874 more, on MoSPI's headline series; leaves out that the gap widened from Rs 2,686 in 2022-23, though f1's result showed it; calls the spending classes 'income levels'

Plan: **right**: urban against rural MPCE in 2023-24: the key's step; the gaps by spending class and social group go beyond the question; the change since 2022-23 wasn't asked, though f1's result showed it

The lead's tasks:
- (call 3) Find the overall MPCE difference (urban minus rural) for 2023-24 (without imputation).
- (call 3) Find the MPCE gap (urban minus rural) by fractile class for 2023-24 and note which fractile has the largest and smallest gap.
- (call 3) Find the MPCE gap (urban minus rural) by social group for 2023-24 and note which social group has the largest and smallest gap.
- (call 12) Find the MPCE gap (urban minus rural) by social group for 2023-24 (without imputation) and note which social group has the largest and smallest gap.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 4 | code | ask_analysts | value | `{'table': 'mpce_augjuly', 'where': {'imputation': 'without imputation', 'sector': 'urban'}` | value-a99376 | - |
| 5 | code | ask_analysts | value | `{'table': 'mpce_augjuly', 'where': {'imputation': 'without imputation'}}` | refused: mpce_augjuly: say which sector (rural, urban); no rural + urban figure is published | - |
| 6 | model | analyst f1 | gap | `{"a":"urban","b":"rural","field":"sector","table":"mpce_augjuly","where":{"imputation":"wi` | gap-8667c3 | S1 |
| 7 | model | analyst f2 | gap | `{"a":"urban","across":"fractile","b":"rural","field":"sector","table":"mpcefractile_augjul` | gap-320fcc | - |
| 9 | code | ask_analysts | recheck | `{'analysis': 'gap', 'args': {'a': 'urban', 'b': 'rural', 'field': 'sector', 'table': 'mpce` | refused: mpce_augjuly: say which sector (rural, urban); no rural + urban figure is published | - |
| 11 | code | ask_analysts | recheck | `{'analysis': 'gap', 'args': {'a': 'urban', 'across': 'fractile', 'b': 'rural', 'field': 's` | refused: mpcefractile_augjuly: say which sector (rural, urban); no rural + urban figure is published | - |
| 13 | code | ask_analysts | value | `{'table': 'mpce_augjuly', 'where': {'imputation': 'without imputation', 'sector': 'urban'}` | value-a99376 (repeat) | - |
| 14 | code | ask_analysts | value | `{'table': 'mpce_augjuly', 'where': {'imputation': 'without imputation'}}` | refused: mpce_augjuly: say which sector (rural, urban); no rural + urban figure is published | - |
| 15 | code | ask_analysts | value | `{'table': 'mpcesocial_augjuly', 'where': {'imputation': 'without imputation'}}` | refused: mpcesocial_augjuly: say which sector (rural, urban); no rural + urban figure is published | - |
| 16 | model | analyst f3 | gap | `{"a":"urban","across":"social","b":"rural","field":"sector","table":"mpcesocial_augjuly","` | gap-f86da7 | - |
| 18 | code | ask_analysts | recheck | `{'analysis': 'gap', 'args': {'a': 'urban', 'across': 'social', 'b': 'rural', 'field': 'sec` | refused: mpcesocial_augjuly: say which sector (rural, urban); no rural + urban figure is published | - |
