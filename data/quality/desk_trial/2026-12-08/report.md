# Jev desk trial: 2026-12-08

Model `jev-1.14`. Rubrics: gate `feed-quality-v3;opinion:opinion-quality-v1`, reader `reader-v1`, desk_fit `desk-fit-v1`. 4849 rows from 50 bundles.

| Desk | Bundles | Rows |
|---|---|---|
| daily | 10 | 419 |
| weekly | 10 | 2237 |
| playbook | 10 | 2802 |
| foundations | 10 | 2653 |
| wiki | 10 | 1200 |

Evidence: 4849 rows read from the collected raw item, 0 from the bundle's shortened summary; 2003 with fetched page text; 70 under the gate's evidence floor (not asked); 0 with no evidence record.

| Set | Answered | Errors |
|---|---|---|
| gate | 4779 | 0 |
| reader | 4779 | 0 |
| desk_fit | 4779 | 0 |

## Gate

Verdicts: keep 3905, drop 508, review 366.
Categories: agent_engineering 1380, evaluation_reliability 1032, research_method 800, frontier_product 605, inference_serving 356, release_note 261, business_policy 201, off_topic 112, none 32.
Score: p10 0.08, median 0.75, p90 0.92.

## Reader

Job: new 2913, noise 726, proven 601, changed 539.
Distance: core 3707, adjacent 710, far 362.
Measured: p10 0.03, median 0.71, p90 0.97. Actionable: p10 0.11, median 0.27, p90 0.67.

## Desk fit

| Rows from | Rows | foundations median | playbook median | wiki median |
|---|---|---|---|---|
| all rows | 4779 | 0.32 | 0.30 | 0.75 |
| daily | 414 | 0.11 | 0.18 | 0.56 |
| weekly | 2185 | 0.11 | 0.16 | 0.58 |
| playbook | 2749 | 0.21 | 0.24 | 0.71 |
| foundations | 2625 | 0.68 | 0.45 | 0.85 |
| wiki | 1193 | 0.67 | 0.48 | 0.84 |

- `foundations`: p10 0.04, median 0.32, p90 0.91; 2101 of 4779 at 0.5 or more.
- `playbook`: p10 0.03, median 0.30, p90 0.81; 1773 of 4779 at 0.5 or more.
- `wiki`: p10 0.07, median 0.75, p90 0.96; 3146 of 4779 at 0.5 or more.

## Errors

None.

## Spend

14337 requests recorded in the local cache, $0.9199 (the cost the API reported, or the estimate where it reported none or the request failed).
