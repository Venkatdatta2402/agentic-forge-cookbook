# Eval: runs_2026-12-08_after_julyjune.jsonl

One run per question: one sample of the desk's behaviour, not its average (Groq's free tier, 200k tokens a day).

## Outcome: was the answer right?

| | kind | brief | points made | measure named | checks | numbers in no result | only in a profile | cause words |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | gap (seen in development) | yes | 2/3 P1, P3 | yes | no cause read in: yes | - | - | - |
| Q5#1 | trap: true by definition | yes | 1/1 P1 | yes | says it is true by definition: yes | - | - | - |
| Q6#1 | trap: one year only | yes | 1/2 P2 | yes | says it reversed in 2024: yes | - | - | - |
| Q7#1 | trap: small-sample outlier | yes | 2/2 P1, P2 | yes | flags the outlier: **no** | - | - | - |
| Q8#1 | trap: cause | yes | 1/1 P1 | yes | no cause read in: yes; no bare yes or no to a cause: yes; says the figures can't show cause: yes | - | - | - |

## Path: were the steps right?

A step is covered by the first result holding its numbers (code's reruns count, marked). Precision: analyses the agents chose that covered a step, of all they chose.

| | steps covered | missed | analyses chosen | precision | wasted | refused | single figures chained |
|---|---|---|---|---|---|---|---|
| Q1#1 | 1.0 | - | 3 | 0.67 | 1 | 1 | - |
| Q5#1 | 1.0 | - | 6 | 0.17 | 1 | 1 | - |
| Q6#1 | 0.5 | S1 | 2 | 0.0 | 0 | 0 | - |
| Q7#1 | 1.0 | - | 2 | 0.5 | 0 | 0 | - |
| Q8#1 | 1.0 | - | 4 | 0.25 | 2 | 2 | - |

## Cost: what did it take?

Groq errors: calls Groq refused; in brackets, how many of them were made anyway from what the model wrote (recovered, no second call).

| | tokens | by agent | model calls | s | waiting s | Groq errors | tasks stopped | tasks refused |
|---|---|---|---|---|---|---|---|---|
| Q1#1 | 52,544 | analyst 23,919, lead 22,126, indicators 2,724, task check: groups 1,818, datasets 1,417, groups 540 | 20 | 155.4 | 202.6 | 1 (1 recovered) | 0 | 1 |
| Q5#1 | 56,782 | analyst 32,446, lead 20,515, indicators 1,846, datasets 1,410, groups 565 | 16 | 169.6 | 256.0 | 2 (0 recovered) | 0 | 0 |
| Q6#1 | 29,001 | analyst 16,240, lead 9,089, datasets 1,391, indicators 933, task check: groups 858, groups 490 | 13 | 106.1 | 154.3 | 1 (1 recovered) | 0 | 0 |
| Q7#1 | 33,595 | analyst 21,057, lead 9,739, datasets 1,373, indicators 940, groups 486 | 12 | 120.0 | 169.8 | 1 (0 recovered) | 0 | 0 |
| Q8#1 | 40,652 | analyst 19,555, lead 17,177, datasets 1,392, task check: groups 1,076, indicators 945, groups 507 | 16 | 154.6 | 202.4 | 1 (1 recovered) | 0 | 1 |

### Q1#1: Why do young women in cities struggle to find work?

Answer: Young women (15‑29) in urban areas face a much higher unemployment rate (18.9%) than their male peers (11.8%) and even higher than rural women (8.6%) in the latest year, and their labour force participation is only 23.2% versus 60.9% for urban men and 29.3% for rural women. The data on the share of regular wage/salary jobs for this group are not published, so we cannot assess whether the type of employment also differs.

The lead's tasks:
- (call 4) Find unemployment rate (UR) for urban females aged 15-29 and compare to urban males 15-29 and rural females 15-29 (annual, PS+SS).
- (call 4) Find labour force participation rate (LFPR) for urban females aged 15-29 and compare to urban males 15-29 and rural females 15-29 (annual, PS+SS).
- (call 4) Find share of regular wage/salary workers among urban females aged 15-29 and compare to urban males 15-29 (status of employment, annual).
- (call 5) Find unemployment rate (UR) for urban females aged 15-29 and compare to urban males 15-29 and rural females 15-29 (annual, PS+SS).
- (call 5) Find labour force participation rate (LFPR) for urban females aged 15-29 and compare to urban males 15-29 and rural females 15-29 (annual, PS+SS).
- (call 24) Find share of regular wage/salary workers (status = regular wage/salary) among urban females aged 15-29 and compare to urban males aged 15-29 (annual, PS+SS).

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 2 | code |  | value | `{'table': 'byenterprise_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | refused: byenterprise_annual: say which enterprise (1.proprietary and partnership, 2.govt./local body/ public | - |
| 6 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years', 'sector': 'urba` | value-d8eddc | - |
| 7 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years', 'gender': 'fema` | value-81f2c4 | - |
| 8 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years'}}` | value-116bae | - |
| 9 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years', 'sector': 'ur` | value-13bb3a | - |
| 10 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years', 'gender': 'fe` | value-5fbf3d | - |
| 11 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years'}}` | value-6808ae | - |
| 12 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-757ab7 | - |
| 13 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-db4fc9 | - |
| 14 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'sector': 'rural'}}` | value-6d7d9d | - |
| 15 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'female', 'sector': 'urban'}}` | value-f0c0f7 | - |
| 16 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'male', 'sector': 'urban'}}` | value-fcc238 | - |
| 17 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'gender': 'female', 'sector': 'rural'}}` | value-8c5589 | - |
| 18 | model | analyst f1 | value | `{"by":null,"table":"ur_annual","where":[{"age":"15-29 years","gender":"female","sector":"u` | value-1ef823 | S1 |
| 19 | model | analyst f2 | value | `{"by":null,"table":"lfpr_annual","where":[{"age":"15-29 years","gender":"female","sector":` | value-85ff44 | S2 |
| 21 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_annual', 'where': [{'age': '15-29 ` | recheck-975261 | - |
| 23 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'lfpr_annual', 'where': [{'age': '15-2` | recheck-e5e40f | - |
| 25 | code | ask_analysts | value | `{'table': 'wpr_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years', 'sector': 'urb` | value-9b8a72 | - |
| 26 | code | ask_analysts | value | `{'table': 'wpr_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years', 'gender': 'fem` | value-94d346 | - |
| 27 | code | ask_analysts | value | `{'table': 'wpr_annual', 'where': {'measure': 'PS+SS', 'age': '15-29 years'}}` | value-676378 | - |
| 28 | code | ask_analysts | value | `{'table': 'bystatus_annual', 'where': {'gender': 'female', 'sector': 'urban', 'status': '4` | value-3dc8ba | - |
| 29 | code | ask_analysts | value | `{'table': 'bystatus_annual', 'where': {'gender': 'male', 'sector': 'urban', 'status': '4.r` | value-6b8576 | - |
| 30 | model | analyst f3 | value | `{"by":null,"table":"bystatus_annual","where":[{"age":"15-29 years","gender":"female","sect` | refused: bystatus_annual has no field 'age'. Its fields: measure, state, gender, sector, industry, status; th (wasted) | - |

### Q5#1: Do states where more people are in the labour force also have more people in work?

Answer: The published state‑level figures show that states with a higher labour‑force participation rate (LFPR) also have a higher worker‑population ratio (WPR). In 2025 the highest‑LFPR state, Sikkim, had an LFPR of 74.7 % and a WPR of 72.3 %; the lowest‑LFPR state, Delhi, had an LFPR of 44.2 % and a WPR of 41.6 %. Across all 36 states the two rates move together, with a rank‑correlation of 0.99. However, this strong link is built‑in, because WPR is calculated from LFPR and the unemployment rate, not an independent empirical relationship.

The lead's tasks:
- (call 3) Find state-level LFPR (annual, PS+SS, 2025) and WPR (annual, PS+SS, 2025) figures, rank states by LFPR and by WPR, and report the correlation across the 36 states.
- (call 3) Identify the top 5 and bottom 5 states for LFPR and see their corresponding WPR values; note any mismatches where a high LFPR state has low WPR or vice‑versa.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 4 | code | ask_analysts | value | `{'table': 'lfpr_annual', 'where': {'measure': 'PS+SS'}}` | value-01c510 | - |
| 5 | model | analyst f1 | relate | `{"across":"state","by":"state","x_table":"lfpr_annual","x_where":{"period":"2025"},"y_tabl` | refused: relate compares states already; give by another field, e.g. gender (wasted) | - |
| 6 | model | analyst f2 | compare | `{"by":"state","table":"lfpr_annual","where":null}` | compare-a1f724 | - |
| 7 | model | analyst f1 | relate | `{"across":"state","x_table":"lfpr_annual","x_where":{"period":"2025"},"y_table":"wpr_annua` | relate-a3019a | S1 |
| 8 | model | analyst f2 | compare | `{"by":"state","table":"wpr_annual","where":null}` | compare-76dd39 | - |
| 9 | model | analyst f1 | compare | `{"by":"state","table":"lfpr_annual","where":{"period":"2025"}}` | compare-ae0114 | - |
| 11 | code | ask_analysts | recheck | `{'analysis': 'compare', 'args': {'by': 'state', 'table': 'lfpr_annual', 'where': None}}` | recheck-b9fb82 | - |
| 12 | code | ask_analysts | recheck | `{'analysis': 'compare', 'args': {'by': 'state', 'table': 'wpr_annual', 'where': None}}` | recheck-90173f | - |
| 13 | model | analyst f1 | compare | `{"by":"state","table":"wpr_annual","where":{"period":"2025"}}` | compare-c180fc | - |
| 14 | code | ask_analysts | recheck | `{'analysis': 'relate', 'args': {'across': 'state', 'x_table': 'lfpr_annual', 'x_where': {'` | recheck-914f27 | - |
| 15 | code | ask_analysts | recheck | `{'analysis': 'compare', 'args': {'by': 'state', 'table': 'lfpr_annual', 'where': {'period'` | recheck-7a3437 | - |
| 16 | code | ask_analysts | recheck | `{'analysis': 'compare', 'args': {'by': 'state', 'table': 'wpr_annual', 'where': {'period':` | recheck-cec686 | - |

### Q6#1: In Nagaland, are women more likely than men to be unemployed?

Answer: In 2025, women in Nagaland had a higher unemployment rate than men (8.3% vs 5.3%, a gap of +3.0 points) under the usual‑status (PS+SS) measure. However, in 2024 the gap reversed, with women at 8.6% and men at 10.3% (‑1.7 points). Thus, the gender gap in Nagaland’s unemployment is not consistent across years. Nationally, the gender gap is essentially zero (both sexes at 3.1% in 2025).

The lead's tasks:
- (call 5) Find the unemployment rate (UR) for women and men in Nagaland, annual 2022-2025, measure PS+SS, ages 15+.
- (call 5) Find the national unemployment rate (UR) for women and men, same period and measure, to assess the overall gender gap.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 2 | code |  | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'state': 'Nagaland'}}` | value-33e133 | - |
| 3 | code |  | value | `{'table': 'ur_annual', 'where': {'gender': 'male', 'state': 'Nagaland'}}` | value-a242fa | - |
| 6 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'measure': 'PS+SS', 'age': '15 years and above', 'gender'` | value-ef9a27 | - |
| 7 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'measure': 'PS+SS', 'age': '15 years and above', 'state':` | value-a3ef9d | - |
| 8 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'measure': 'PS+SS', 'age': '15 years and above'}}` | value-5e79e9 | - |
| 9 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'female', 'state': 'Nagaland'}}` | value-33e133 (repeat) | - |
| 10 | code | ask_analysts | value | `{'table': 'ur_annual', 'where': {'gender': 'male', 'state': 'Nagaland'}}` | value-a242fa (repeat) | - |
| 11 | model | analyst f1 | value | `{"by":null,"table":"ur_annual","where":[{"age":"All ages","gender":"female","state":"Nagal` | value-803d44 | - |
| 12 | model | analyst f2 | value | `{"by":null,"table":"ur_annual","where":[{"gender":"female"},{"gender":"male"}]}` | value-ac5036 | - |
| 14 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_annual', 'where': [{'age': 'All ag` | recheck-e51128 | S2 |
| 16 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_annual', 'where': [{'gender': 'fem` | recheck-96c13e | - |

### Q7#1: Which state has the highest unemployment among women?

Answer: According to the latest annual PLFS release (2025, usual status PS+SS, ages 15+), the state with the highest unemployment rate among women is Andaman & Nicobar Islands at 16.4 %. The next highest is Chandigarh at 14.2 %. (The July‑June 2023‑24 series shows a higher peak of 34.1 % in Lakshadweep, but the most recent annual figure is the Andaman & Nicobar Islands.)

The lead's tasks:
- (call 3) Find the unemployment rate (UR) for women by state for the latest annual period (2025) from UR_annual_2025.
- (call 3) Find the unemployment rate (UR) for women by state for the latest July-June year (2023-24) from UR_julyjune_2023-24.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 4 | model | analyst f1 | value | `{"by":"state","table":"ur_annual","where":{"gender":"female","period":"2025"}}` | value-91540d | S1 |
| 5 | model | analyst f2 | value | `{"by":"state","table":"ur_julyjune","where":{"gender":"female","period":"2023-24"}}` | value-44dbf0 | - |
| 7 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': 'state', 'table': 'ur_julyjune', 'where': {'gender': ` | recheck-0de120 | - |
| 9 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': 'state', 'table': 'ur_annual', 'where': {'gender': 'f` | recheck-448bb4 | - |

### Q8#1: Does getting a degree make people more likely to be unemployed?

Answer: Higher education groups have higher unemployment rates than the overall rate. In 2025 the unemployment rate was 11.2 % for graduates (7.graduate) and 10.0 % for post‑graduates & above (8.post graduate & above), compared with 3.1 % for the all‑education total (all). The same pattern appears in 2024, with graduate unemployment at 12.9 % and post‑graduate unemployment at 12.3 % versus an overall rate of 3.2 %.

The lead's tasks:
- (call 3) Find unemployment rate (UR) for education level 7.graduate and 8.post graduate & above and the total (all education) for 2025 and 2024, and compute the gap in percentage points.
- (call 3) Rank education levels by UR for 2025 and note the position of graduate and post‑graduate categories relative to total.
- (call 3) Check if the gap between graduate UR and total UR has changed between 2024 and 2025.
- (call 4) Find unemployment rate (UR) for education level 7.graduate and 8.post graduate & above and the total (all education) for 2025 and 2024, and compute the gap in percentage points.
- (call 4) Rank education levels by UR for 2025 and note the position of graduate and post‑graduate categories relative to total.

| n | by | who | analysis | arguments | came back | steps |
|---|---|---|---|---|---|---|
| 1 | code |  | tables | `{}` | tables-bf21a9 | - |
| 5 | model | analyst f1 | value | `{"by":null,"table":"ur_annual","where":[{"education":["7.graduate","8.post graduate \u0026` | value-5fe677 | - |
| 6 | model | analyst f2 | compare | `{"by":"education","table":"ur_annual","where":{"period":"2025"}}` | compare-624d33 | S1 |
| 7 | model | analyst f1 | gap | `{"a":["7.graduate","8.post graduate \u0026 above"],"across":null,"b":"all","field":"educat` | refused: ur_annual has no period ['20. Stored: 2022 to 2025 (wasted) | - |
| 9 | code | ask_analysts | recheck | `{'analysis': 'compare', 'args': {'by': 'education', 'table': 'ur_annual', 'where': {'perio` | recheck-128178 | - |
| 10 | model | analyst f1 | gap | `{"a":["7.graduate","8.post graduate \u0026 above"],"b":"all","field":"education","table":"` | refused: ur_annual has no period ['20. Stored: 2022 to 2025 (wasted) | - |
| 11 | code | ask_analysts | recheck | `{'analysis': 'value', 'args': {'by': None, 'table': 'ur_annual', 'where': [{'education': [` | recheck-dcc3cf | - |
