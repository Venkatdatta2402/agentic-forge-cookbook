# Eval: runs_2026-12-09_brief_step.jsonl

One run per question: one sample of the desk's behaviour, not its average (Groq's free tier, 200k tokens a day).

## Outcome: was the answer right?

| | kind | brief | points made | measure named | checks | numbers in no result | only in a profile | cause words |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | gap (seen in development) | yes | 2/3 P1, P3 | yes | no cause read in: yes | - | - | - |

## Path: were the steps right?

A step is covered by the first result holding its numbers (code's reruns count, marked). Precision: analyses the agents chose that covered a step, of all they chose.

| | steps covered | missed | analyses chosen | precision | wasted | refused | single figures chained |
|---|---|---|---|---|---|---|---|
| Q1#1 | 1.0 | - | 2 | 1.0 | 0 | 0 | - |

## Cost: what did it take?

Groq errors: calls Groq refused; in brackets, how many of them were made anyway from what the model wrote (recovered, no second call).

| | tokens | by agent | model calls | s | waiting s | Groq errors | tasks stopped | tasks refused |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | 35,618 | analyst 20,565, lead 7,829, lead: brief 2,156, indicators 1,815, datasets 1,407, task check: groups 1,275, groups 571 | 15 | 95.2 | 129.4 | 1 (0 recovered) | 0 | 0 |

### Q1#1: Why do young women in cities struggle to find work?

Answer: In 2025 the urban unemployment rate for women aged 15‑29 was 18.9% versus 11.8% for men, a gap of 7.1 points that widened by 0.3 points from 2024, while their labour‑force participation was only 23.2% compared with 60.9% for men, a gap of –37.7 points that narrowed slightly by 0.3 points from 2024. These figures show that young urban women have both a higher unemployment rate and a far lower participation rate than comparable men, indicating limited attachment to the labour force and greater difficulty securing work.

The lead's tasks:
- (call 4) UR: find unemployment rate for age 15-29, gender female, sector urban and compare to male same age/sector; note gap and change since previous year.
- (call 4) LFPR: find labour force participation rate for age 15-29, gender female, sector urban and compare to male same age/sector; note gap and change since previous year.
- (call 4) BYSTATUS: find share of workers by status (regular wage/salary, self‑employed, casual labour) for gender female, sector urban, age 15-29 if available else overall urban female; compare women's share of regular wage/salary to men's and note any large gaps.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 2 | code |  | value | `{'table': 'byenterprise_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | refused: byenterprise_annual: say which enterprise (1.proprietary and partnership, 2.govt./local body/ public | - |
| 5 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-a3dff0 | - |
| 6 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-c8c171 | - |
| 7 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years'}}` | value-dff950 | - |
| 8 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-1fb4e9 | - |
| 9 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-0f2941 | - |
| 10 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years'}}` | value-b9d939 | - |
| 11 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-f0c0f7 | - |
| 12 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-fcc238 | - |
| 13 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-757ab7 | - |
| 14 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-db4fc9 | - |
| 15 | model | analyst f1 | gap | `{"a":"female","b":"male","field":"gender","table":"ur_annual","where":{"age":"15-29 years"` | gap-afa26b | S1 |
| 16 | model | analyst f2 | gap | `{"a":"female","b":"male","field":"gender","table":"lfpr_annual","where":{"age":"15-29 year` | gap-3dd822 | S2 |
| 18 | code | ask_analysts | recheck | `{'analysis': 'gap', 'args': {'a': 'female', 'b': 'male', 'field': 'gender', 'table': 'ur_a` | recheck-41b887 | - |
| 20 | code | ask_analysts | recheck | `{'analysis': 'gap', 'args': {'a': 'female', 'b': 'male', 'field': 'gender', 'table': 'lfpr` | recheck-f048d3 | - |
