# Eval: runs_2026-12-09_brief_step_5k.jsonl

One run per question: one sample of the desk's behaviour, not its average (Groq's free tier, 200k tokens a day).

## Outcome: was the answer right?

| | kind | brief | points made | measure named | checks | numbers in no result | only in a profile | cause words |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | gap (seen in development) | yes | 1/3 P3 | yes | no cause read in: yes | - | - | - |

## Path: were the steps right?

A step is covered by the first result holding its numbers (code's reruns count, marked). Precision: analyses the agents chose that covered a step, of all they chose.

| | steps covered | missed | analyses chosen | precision | wasted | refused | single figures chained |
|---|---|---|---|---|---|---|---|
| Q1#1 | 0.5 | S1 | 3 | 0.33 | 2 | 2 | - |

## Cost: what did it take?

Groq errors: calls Groq refused; in brackets, how many of them were made anyway from what the model wrote (recovered, no second call).

| | tokens | by agent | model calls | s | waiting s | Groq errors | tasks stopped | tasks refused |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | 48,698 | analyst 26,797, lead 12,094, indicators 3,662, task check: groups 2,536, lead: brief 1,663, datasets 1,401, groups 545 | 21 | 134.8 | 164.9 | 3 (0 recovered) | 1 | 1 |

### Q1#1: Why do young women in cities struggle to find work?

Answer: The data show that in 2025 the labour‑force participation rate of urban women aged 15‑29 is only 23.2%, compared with 60.9% for urban men of the same age and 22.2% for urban women of all ages; the rate for young women fell slightly from 23.3% in 2024. This stark gap indicates that young women are far less likely to be actively seeking work or employed in cities than their male peers, and only marginally more likely to participate than older urban women.

The lead's tasks:
- (call 4) UR_julyjune_2023-24: find UR for urban women age 15-29 and compare to urban men same age and to urban women all ages; note gap and change since previous year.
- (call 4) LFPR_julyjune_2023-24: find LFPR for urban women age 15-29 and compare to urban men same age and to urban women all ages; note gap and change since previous year.
- (call 4) BYSTATUS_julyjune_2023-24: find share of urban women age 15-29 in each employment status (regular wage/salary, self‑employed, casual labour) and compare to urban men same age; identify which status dominates.
- (call 21) UR_annual_2025: find UR for urban women age 15-29 and compare to urban men age 15-29 and to urban women all ages; note gaps and change since previous year.
- (call 21) LFPR_annual_2025: find LFPR for urban women age 15-29 and compare to urban men age 15-29 and to urban women all ages; note gaps and change since previous year.
- (call 21) BYSTATUS_annual_2025: find share of urban women age 15-29 in each employment status (regular wage/salary, self‑employed, casual labour) and compare to urban men age 15-29; identify dominant status.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 2 | code |  | value | `{'table': 'byenterprise_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | refused: byenterprise_annual: say which enterprise (1.proprietary and partnership, 2.govt./local body/ public | - |
| 5 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-c8c171 | - |
| 6 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': 'All ages', 'sector': 'urban'}}` | value-bfe419 | - |
| 7 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-a3dff0 | - |
| 8 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': 'All ages', 'gender': 'female'}}` | value-eb549d | - |
| 9 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years'}}` | value-dff950 | - |
| 10 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': 'All ages'}}` | value-7a240f | - |
| 11 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-0f2941 | - |
| 12 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': 'All ages', 'sector': 'urban'}}` | value-f53065 | - |
| 13 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-1fb4e9 | - |
| 14 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': 'All ages', 'gender': 'female'}}` | value-4e4dda | - |
| 15 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years'}}` | value-b9d939 | - |
| 16 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': 'All ages'}}` | value-05a102 | - |
| 17 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-f0c0f7 | - |
| 18 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-fcc238 | - |
| 19 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-757ab7 | - |
| 20 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-db4fc9 | - |
| 22 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-c8c171 (repeat) | - |
| 23 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': 'All ages', 'sector': 'urban'}}` | value-bfe419 (repeat) | - |
| 24 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-a3dff0 (repeat) | - |
| 25 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': 'All ages', 'gender': 'female'}}` | value-eb549d (repeat) | - |
| 26 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years'}}` | value-dff950 (repeat) | - |
| 27 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': 'All ages'}}` | value-7a240f (repeat) | - |
| 28 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-0f2941 (repeat) | - |
| 29 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': 'All ages', 'sector': 'urban'}}` | value-f53065 (repeat) | - |
| 30 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-1fb4e9 (repeat) | - |
| 31 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': 'All ages', 'gender': 'female'}}` | value-4e4dda (repeat) | - |
| 32 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years'}}` | value-b9d939 (repeat) | - |
| 33 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': 'All ages'}}` | value-05a102 (repeat) | - |
| 34 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-757ab7 (repeat) | - |
| 35 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-f0c0f7 (repeat) | - |
| 36 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-db4fc9 (repeat) | - |
| 37 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-fcc238 (repeat) | - |
| 38 | model | analyst f1 | gap | `{"a":["urban women 15-29","urban women all ages"],"across":null,"b":"urban men 15-29","fie` | refused: ur_annual: no gender 'urban men 15-29'; its total is 'person' (or write total). Values: female, male (wasted) | - |
| 39 | model | analyst f2 | value | `{"by":null,"table":"lfpr_annual","where":[{"age":"15-29 years","gender":"female","sector":` | value-4c1bc8 | S2 |
| 40 | model | analyst f1 | gap | `{"a":"urban women 15-29","b":"urban men 15-29","field":"gender","table":"ur_annual","where` | refused: ur_annual: no gender 'urban men 15-29'; its total is 'person' (or write total). Values: female, male (wasted) | - |
| 41 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'lfpr_annual', 'where': [{'age': '15-2` | recheck-cc1800 | - |
