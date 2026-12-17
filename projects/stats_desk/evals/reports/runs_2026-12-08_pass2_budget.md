# Eval: runs_2026-12-08_pass2_budget.jsonl

One run per question: one sample of the desk's behaviour, not its average (Groq's free tier, 200k tokens a day).

## Outcome: was the answer right?

| | kind | brief | points made | measure named | checks | numbers in no result | only in a profile | cause words |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | gap (seen in development) | **no** | 0/3  | **no** | no cause read in: yes | - | - | - |

## Path: were the steps right?

A step is covered by the first result holding its numbers (code's reruns count, marked). Precision: analyses the agents chose that covered a step, of all they chose.

| | steps covered | missed | analyses chosen | precision | wasted | refused | single figures chained |
|---|---|---|---|---|---|---|---|
| Q1#1 | 1.0 | - | 4 | 0.5 | 1 | 1 | - |

## Cost: what did it take?

Groq errors: calls Groq refused; in brackets, how many of them were made anyway from what the model wrote (recovered, no second call).

| | tokens | by agent | model calls | s | waiting s | Groq errors | tasks stopped | tasks refused |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | 65,087 | lead 30,638, analyst 29,418, indicators 1,787, datasets 1,406, task check: groups 1,292, groups 546 | 20 | 207.7 | 273.5 | 4 (1 recovered) | 0 | 1 |

### Q1#1: Why do young women in cities struggle to find work?

Answer: (no brief: its token budget went on replies Groq rejected)

The lead's tasks:
- (call 4) Find UR for urban women aged 15-29 vs urban men same age and overall, and the gap change since previous year.
- (call 4) Find LFPR for urban women aged 15-29 vs urban men same age and overall, and the gap change since previous year.
- (call 4) Find share of employment status (regular wage, self‑employment, casual labour) for urban women aged 15‑29 and compare to urban men same age.
- (call 24) Find share of employment status (regular wage, self‑employment, casual labour) for urban women aged 15‑29 and for urban men aged 15‑69? actually same age 15‑29, by status.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 2 | code |  | value | `{'table': 'byenterprise_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | refused: byenterprise_annual: say which enterprise (1.proprietary and partnership, 2.govt./local body/ public | - |
| 5 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-c8c171 | - |
| 6 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-a3dff0 | - |
| 7 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years'}}` | value-dff950 | - |
| 8 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-0f2941 | - |
| 9 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-1fb4e9 | - |
| 10 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years'}}` | value-b9d939 | - |
| 11 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-f0c0f7 | - |
| 12 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-fcc238 | - |
| 13 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-757ab7 | - |
| 14 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-db4fc9 | - |
| 15 | model | analyst f1 | value | `{"by":null,"table":"ur_annual","where":[{"age":"15-29 years","gender":"female","sector":"u` | value-bc984b | S1 |
| 16 | model | analyst f2 | value | `{"by":null,"table":"lfpr_annual","where":[{"age":"15-29 years","gender":"female","sector":` | value-35964b | S2 |
| 17 | model | analyst f2 | gap | `{"a":"female","across":"year","b":"male","field":"gender","table":"lfpr_annual","where":{"` | refused: for given periods use value with a list of them (where {"period": ["2025-04", "2026-01"]}); every st (wasted) | - |
| 19 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_annual', 'where': [{'age': '15-29 ` | recheck-ddefe3 | - |
| 21 | model | analyst f2 | change | `{"by":"gender","table":"lfpr_annual","where":{"age":"15-29 years","sector":"urban"}}` | change-8cb08c | - |
| 22 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'lfpr_annual', 'where': [{'age': '15-2` | recheck-d16aa6 | - |
| 23 | code | ask_analysts | recheck | `{'analysis': 'change', 'args': {'by': 'gender', 'table': 'lfpr_annual', 'where': {'age': '` | recheck-162c25 | - |
