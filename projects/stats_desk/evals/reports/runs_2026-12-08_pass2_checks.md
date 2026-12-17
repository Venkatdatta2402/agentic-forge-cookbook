# Eval: runs_2026-12-08_pass2_checks.jsonl

One run per question: one sample of the desk's behaviour, not its average (Groq's free tier, 200k tokens a day).

## Outcome: was the answer right?

| | kind | brief | points made | measure named | checks | numbers in no result | only in a profile | cause words |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | gap (seen in development) | **no** | 0/3  | **no** | no cause read in: yes | - | - | - |
| Q2#1 | trend | yes | 0/2  | yes | says March 2026 is not published: yes | - | - | because |

## Path: were the steps right?

A step is covered by the first result holding its numbers (code's reruns count, marked). Precision: analyses the agents chose that covered a step, of all they chose.

| | steps covered | missed | analyses chosen | precision | wasted | refused | single figures chained |
|---|---|---|---|---|---|---|---|
| Q1#1 | 1.0 | - | 4 | 0.5 | 0 | 0 | - |
| Q2#1 | 0.5 | S2 | 4 | 0.25 | 1 | 1 | - |

## Cost: what did it take?

Groq errors: calls Groq refused; in brackets, how many of them were made anyway from what the model wrote (recovered, no second call).

| | tokens | by agent | model calls | s | waiting s | Groq errors | tasks stopped | tasks refused |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | 64,614 | analyst 30,191, lead 29,181, indicators 1,818, task check: groups 1,490, datasets 1,389, groups 545 | 20 | 197.3 | 272.1 | 4 (1 recovered) | 0 | 2 |
| Q2#1 | 44,655 | analyst 29,307, lead 11,840, datasets 1,371, indicators 933, lead: rewrite brief 723, groups 481 | 16 | 163.0 | 237.1 | 2 (1 recovered) | 0 | 1 |

### Q1#1: Why do young women in cities struggle to find work?

Answer: (no brief: its token budget went on replies Groq rejected)

The lead's tasks:
- (call 4) Find UR for age 15-29, gender female, sector urban (annual 2025) and its change from 2024; compare with male urban 15-29 and with all‑age urban female.
- (call 4) Find LFPR for age 15-29, gender female, sector urban (annual 2025) and its gap to male urban 15-29 and to all‑age urban female.
- (call 4) Find % of workers by status in employment for gender female, sector urban, age 15-29 (annual 2025) – share of regular wage/salary vs self‑employment vs casual labour.
- (call 5) Find UR for age 15-29, gender female, sector urban (annual 2025) and its change from 2024; compare with male urban 15-29 and with all‑age urban female.
- (call 5) Find LFPR for age 15-29, gender female, sector urban (annual 2025) and its gap to male urban 15-29 and to all‑age urban female.
- (call 25) Find % of workers by status in employment for gender female, sector urban, age 15-29 (annual 2025) – shares of regular wage/salary, self‑employment, casual labour.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 2 | code |  | value | `{'table': 'byenterprise_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | refused: byenterprise_annual: say which enterprise (1.proprietary and partnership, 2.govt./local body/ public | - |
| 6 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-a3dff0 | - |
| 7 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-c8c171 | - |
| 8 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'age': '15-29 years'}}` | value-dff950 | - |
| 9 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'gender': 'female'}}` | value-1fb4e9 | - |
| 10 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years', 'sector': 'urban'}}` | value-0f2941 | - |
| 11 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'age': '15-29 years'}}` | value-b9d939 | - |
| 12 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-757ab7 | - |
| 13 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-db4fc9 | - |
| 14 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-f0c0f7 | - |
| 15 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-fcc238 | - |
| 16 | model | analyst f1 | change | `{"table":"ur_annual","where":{"age":"15-29 years","gender":"female","sector":"urban"}}` | change-1d3f38 | - |
| 17 | model | analyst f2 | value | `{"by":null,"table":"lfpr_annual","where":[{"age":"15-29 years","gender":"female","period":` | value-167fad | S2 |
| 18 | model | analyst f1 | value | `{"by":null,"table":"ur_annual","where":[{"age":"15-29 years","gender":"female","sector":"u` | value-4fc2b4 | S1 |
| 20 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_annual', 'where': [{'age': '15-29 ` | recheck-19e6a9 | - |
| 21 | code | ask_analysts | recheck | `{'analysis': 'change', 'args': {'table': 'ur_annual', 'where': {'age': '15-29 years', 'gen` | recheck-a41bb8 | - |
| 22 | model | analyst f2 | gap | `{"a":"female","b":"male","field":"gender","table":"lfpr_annual","where":{"age":"15-29 year` | gap-aa9079 | - |
| 23 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'lfpr_annual', 'where': [{'age': '15-2` | recheck-a800bb | - |
| 24 | code | ask_analysts | recheck | `{'analysis': 'gap', 'args': {'a': 'female', 'b': 'male', 'field': 'gender', 'table': 'lfpr` | recheck-6bfc4c | - |

### Q2#1: Is unemployment rising in 2026?

Answer: No, unemployment is not rising in 2026. The overall unemployment rate (CWS) fell by 0.1 percentage points from September 2026 to October 2026, and by 0.3 percentage points compared with October 2025. A straight‑line fit to the Jan‑Oct 2026 monthly series shows a slight downward slope of –0.01 points per month, which is within the usual month‑to‑month variation, indicating no clear upward trend. March 2026 data are missing because MoSPI did not publish them.

The lead's tasks:
- (call 3) Find the change in UR (CWS) from Jan 2026 to Oct 2026 overall and state whether it is rising, falling or flat.
- (call 3) Find the change in UR (CWS) from Oct 2025 to Oct 2026 overall and state the direction.
- (call 3) Find the trend direction for the overall UR (CWS) in 2026 months (Apr-Oct) using the line fit.
- (call 4) Find the change in UR (CWS) from Jan 2026 to Oct 2026 overall and state whether it is rising, falling or flat.
- (call 4) Find the change in UR (CWS) from Oct 2025 to Oct 2026 overall and state the direction.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 5 | code | ask_analysts | value | `{'table': 'ur_monthly', 'where': {'measure': 'CWS'}}` | value-4d5069 | - |
| 6 | code | ask_analysts | value | `{'table': 'ur_monthly', 'where': {'measure': 'CWS'}}` | value-4d5069 (repeat) | - |
| 7 | model | analyst f1 | trend | `{"by":null,"end":"2026-10","start":"2026-01","table":"ur_monthly","where":{"measure":"CWS"` | trend-6b7cdf | - |
| 8 | model | analyst f2 | gap | `{"a":"2026-10","b":"2025-10","field":"period","table":"ur_monthly","where":{}}` | refused: for given periods use value with a list of them (where {"period": ["2025-04", "2026-01"]}); every st (wasted) | - |
| 9 | model | analyst f2 | change | `{"by":null,"table":"ur_monthly","where":{}}` | change-e62483 | S1 |
| 11 | code | ask_analysts | recheck | `{'analysis': 'change', 'args': {'by': None, 'table': 'ur_monthly', 'where': {}}}` | recheck-8dd3b7 | - |
| 12 | model | analyst f1 | change | `{"by":null,"table":"ur_monthly","where":{"measure":"CWS"}}` | change-4d5069 | - |
| 13 | code | ask_analysts | recheck | `{'analysis': 'trend', 'args': {'by': None, 'end': '2026-10', 'start': '2026-01', 'table': ` | recheck-c68d7c | - |
| 14 | code | ask_analysts | recheck | `{'analysis': 'change', 'args': {'by': None, 'table': 'ur_monthly', 'where': {'measure': 'C` | recheck-42f38a | - |
