# Eval: runs_2026-12-09_levels_profiles.jsonl

One run per question: one sample of the desk's behaviour, not its average (Groq's free tier, 200k tokens a day).

## Summary

Conclusions are marked by hand (the run sections below say why); the rest is code's. Traps: the questions' own checks (cause words, a bare yes or no, a base change said, a premise questioned), counted over written briefs.

| | seen in development |
|---|---|
| runs | 2 |
| briefs written | 2/2 |
| conclusion right / partly / wrong | 1 / 1 / 0 |
| briefs with a number in no result | 0/2 |
| traps passed | 2/2 |
| points made | 0/5 |
| tokens a question | 47,310 |
| cost a question if paid | $0.0082 |
| Groq errors (recovered) | 5 (1) |
| code's notes on a total (total then in the brief) | 0 (0) |

## Outcome: was the answer right?

Conclusion: marked by hand, against the answer key and the run's results. Points made: the answer key's figures found in the brief, every number of a point; a right conclusion without a key figure makes no point.

| | kind | brief | conclusion | points made | measure named | checks | numbers in no result | only in a profile | cause words |
|---|---|---|---|---|---|---|---|---|---|
| Q1#1 | gap (seen in development) | yes | **partly** | 0/3  | yes | no cause read in: yes | - | - | - |
| Q2#1 | trend | yes | right | 0/2  | yes | says March 2026 is not published: yes | - | - | - |

## Path: were the steps right?

A step is covered by the first result holding its numbers (code's reruns count, marked). Precision: analyses the agents chose that covered a step, of all they chose.

| | steps covered | missed | analyses chosen | precision | wasted | refused | single figures chained |
|---|---|---|---|---|---|---|---|
| Q1#1 | 0.5 | S1 | 4 | 0.25 | 1 | 0 | - |
| Q2#1 | 0.0 | S1, S2 | 3 | 0.0 | 1 | 1 | - |

## Cost: what did it take?

Groq errors: calls Groq refused; in brackets, how many of them were made anyway from what the model wrote (recovered, no second call).

| | tokens | by agent | model calls | s | waiting s | Groq errors | tasks stopped | tasks refused |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | 50,362 | analyst 26,380, lead 9,003, lead: brief 8,882, indicators 2,233, datasets 1,407, task check: groups 1,168, lead: rewrite brief 766, groups 523 | 19 | 139.8 | 174.9 | 2 (1 recovered) | 0 | 0 |
| Q2#1 | 44,258 | analyst 33,752, lead 5,406, lead: brief 1,589, datasets 1,388, indicators 932, lead: rewrite brief 682, groups 509 | 16 | 162.8 | 263.4 | 3 (0 recovered) | 0 | 0 |

### Q1#1: Why do young women in cities struggle to find work?

Answer: Among urban women aged 15‑29, the unemployment rate fell from 19.3% to 18.9% in 2025 (‑0.4 points) nationwide, while the labour‑force participation rate was 23.2% in 2025, down 0.1 point from 2024. State‑level variation is large, with Bihar’s LFPR as low as 10.1% and Andaman & Nicobar Islands as high as 55.3% (a figure that may rest on a small sample), indicating many young women are not in the labour force rather than facing widespread joblessness.

Conclusion: **partly**: right that young urban women's participation is very low (23.2%) and their unemployment high (18.9%); but nothing compares them with young men, so it can't show they struggle more, and 'not in the labour force rather than facing widespread joblessness' undersells an unemployment rate 7.1 points above young men's

The lead's tasks:
- (call 4) UR_annual: get unemployment rate for age 15-29, gender female, sector urban, overall India and top/bottom states; note change since previous year.
- (call 4) LFPR_annual: get labour force participation rate for age 15-29, gender female, sector urban, overall India and variation across states; note change since previous year.
- (call 4) BYOCCUPATION_julyjune_2023-24: get share of workers by occupation for gender female, sector urban; identify dominant occupations and any change since previous year.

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
| 11 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-757ab7 | - |
| 12 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-f0c0f7 | - |
| 13 | model | analyst f1 | change | `{"by":"state","table":"ur_annual","where":{"age":"15-29 years","gender":"female","sector":` | change-ac828e | - |
| 14 | model | analyst f2 | value | `{"by":null,"table":"lfpr_annual","where":{"age":"15-29 years","gender":"female","sector":"` | value-9d26b3 | S2 |
| 16 | code | ask_analysts | recheck | `{'analysis': 'change', 'args': {'by': 'state', 'table': 'ur_annual', 'where': {'age': '15-` | recheck-ccb8eb | - |
| 17 | model | analyst f2 | compare | `{"by":"state","table":"lfpr_annual","where":{"age":"15-29 years","gender":"female","sector` | compare-a61405 (wasted) | - |
| 18 | model | analyst f2 | change | `{"by":"state","table":"lfpr_annual","where":{"age":"15-29 years","gender":"female","sector` | change-a61405 | - |
| 20 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'lfpr_annual', 'where': {'age': '15-29` | recheck-eac12a | - |
| 21 | code | ask_analysts | recheck | `{'analysis': 'change', 'args': {'by': 'state', 'table': 'lfpr_annual', 'where': {'age': '1` | recheck-9cc7d4 | - |

### Q2#1: Is unemployment rising in 2026?

Answer: Unemployment is not rising in 2026. The overall monthly unemployment rate (UR, CWS) shows a flat trend of –0.01 points per month, a change of –0.2 points from April 2025 to October 2026, which is within the usual monthly scatter of 0.3 points, and the rate fell from 5% in January 2026 to 4.9% in October 2026. March 2026 data are not available because MoSPI did not publish them.

Conclusion: **right**: not rising: a flat trend (-0.01 points a month, within the usual 0.3 scatter), 5% in January 2026 to 4.9% in October; says March isn't published. Leaves out the key's year-on-year (5.2% to 4.9%) and the series' range, which back the same conclusion

The lead's tasks:
- (call 3) Find the overall monthly unemployment rate (UR, CWS) trend in 2026 across all months available and state whether it is rising, falling or flat.
- (call 3) Calculate the change in the overall monthly UR from January 2026 to October 2026 and state the magnitude.
- (call 3) Determine the trend for the 15-29 years age group in the monthly UR series for 2026 and indicate if it differs from the overall trend.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 4 | code | ask_analysts | value | `{'table': 'ur_monthly', 'where': {'measure': 'CWS'}}` | value-4d5069 | - |
| 5 | model | analyst f1 | trend | `{"by":null,"end":null,"start":null,"table":"ur_monthly","where":null}` | trend-ef6079 | - |
| 6 | model | analyst f2 | change | `{"by":null,"table":"ur_monthly","where":{"period":["2026-01","2026-10"]}}` | refused: for several periods use series, trend or average (or value, which takes a list of periods) (wasted) | - |
| 7 | model | analyst f2 | value | `{"by":null,"table":"ur_monthly","where":{"period":["2026-01","2026-10"]}}` | value-a1e779 | - |
| 9 | code | ask_analysts | recheck | `{'analysis': 'trend', 'args': {'by': None, 'end': None, 'start': None, 'table': 'ur_monthl` | recheck-30fb68 | - |
| 10 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_monthly', 'where': {'period': ['20` | recheck-0d6116 | - |
