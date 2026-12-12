# Feature 06 - Priority Delivery & Society Gate Pickup: scenario results

MEASURED in the reproducible Feature 06 simulator on seeds `300-309` (10 seeds; mean +/- std across seeds). Regenerate with `python scripts/run_scenarios_feature06.py --seed-start 300 --num-seeds 10`.

## Scenario `normal`

| KPI | BASELINE | PROPOSED (no #6) | PROPOSED + #6 |
|---|---:|---:|---:|
| Avg delivery time (min) | 10.26 +/- 0.55 | 9.93 +/- 0.55 | 8.84 +/- 0.39 |
| P90 delivery time (min) | 15.60 +/- 1.26 | 14.18 +/- 0.74 | 12.87 +/- 0.70 |
| On-time within 10-min SLA (%) | 60.87 +/- 5.12 | 62.74 +/- 4.74 | 72.16 +/- 3.73 |
|   Avg / normal orders (min) | 10.26 | 9.93 | 9.24 |
|   Avg / priority orders (min) | - | - | 8.97 |
|   Avg / gate-pickup orders (min) | - | - | 6.97 |
|   P90 / priority orders (min) | - | - | 12.24 |
|   P90 / gate-pickup orders (min) | - | - | 9.40 |
|   On-time / priority orders (%) | - | - | 67.98 |
|   On-time / gate-pickup orders (%) | - | - | 92.20 |
| Cost per order, gross (INR) | 38.51 +/- 0.73 | 38.27 +/- 0.65 | 37.04 +/- 0.54 |
| Cost per order, net of priority fee (INR) | 38.51 +/- 0.73 | 38.27 +/- 0.65 | 35.96 +/- 0.49 |
| Orders per scheduled rider-hour | 1.95 | 1.95 | 1.95 |
| Orders per busy rider-hour (riding + handover) | 5.59 +/- 0.11 | 5.57 +/- 0.10 | 5.90 +/- 0.09 |
| Rider utilisation (%) | 34.85 +/- 0.81 | 34.93 +/- 0.78 | 33.01 +/- 0.66 |
| Avg orders per trip | 1.11 +/- 0.01 | 1.04 +/- 0.01 | 1.03 +/- 0.01 |
| Avg stops per trip | 1.11 +/- 0.01 | 1.04 +/- 0.01 | 1.03 +/- 0.01 |
| Gate handover stops per day | 0 | 0 | 356 |
| Parcels per gate stop | 0.00 | 0.00 | 1.00 |
| Rider minutes saved by gate handovers | 0 +/- 0.00 | 0 +/- 0.00 | 1332 +/- 164.62 |
| Customer gate collection wait (min, not rider time) | 0.00 +/- 0.00 | 0.00 +/- 0.00 | 13.44 +/- 0.47 |
| Priority share of orders (%) | 0.00 +/- 0.00 | 0.00 +/- 0.00 | 4.30 +/- 0.35 |
| Priority requests declined by cap | 0.0 | 0.0 | 32.2 |
| Undelivered by 01:00 (failed) | 0.2 +/- 0.60 | 0.8 +/- 2.40 | 0.2 +/- 0.60 |
| Dispatch ETA MAE (min) | 0.72 +/- 0.04 | 0.71 +/- 0.04 | 0.63 +/- 0.02 |
| Max concurrent active orders | 47 | 46 | 40 |
| Safety violations / duplicate assignments | 0 | 0 | 0 |
| Max rider speed (km/h, cap 25) | 25.00 | 25.00 | 25.00 |
| Max ride minutes since break (limit 240) | 230 | 230 | 228 |

**SLA breaches avoided by #6 (order-level, vs proposed on identical orders, mean per day):** priority orders 6.2 avoided / 3.7 new; all orders 257.3 avoided / 59.5 new.

| Comparison | Delta delivery time | Delta on-time (rel) | Delta cost/order | PS target (>=15% time or >=20% on-time, cost <= base, 0 violations) |
|---|---:|---:|---:|:---:|
| Proposed + #6 vs baseline | -13.85% | +18.55% | -3.82% | FAIL |
| Proposed (no #6) vs baseline | -3.24% | +3.08% | -0.62% | FAIL |
| Proposed + #6 vs proposed (no #6) | -10.97% | +15.01% | -3.22% | FAIL |

## Scenario `surge_and_disruption`

| KPI | BASELINE | PROPOSED (no #6) | PROPOSED + #6 |
|---|---:|---:|---:|
| Avg delivery time (min) | 81.26 +/- 5.03 | 37.16 +/- 4.71 | 28.24 +/- 2.72 |
| P90 delivery time (min) | 290.72 +/- 17.69 | 93.91 +/- 9.16 | 78.10 +/- 6.54 |
| On-time within 10-min SLA (%) | 29.23 +/- 2.36 | 30.22 +/- 2.42 | 36.51 +/- 2.29 |
|   Avg / normal orders (min) | 81.26 | 37.16 | 29.51 |
|   Avg / priority orders (min) | - | - | 12.94 |
|   Avg / gate-pickup orders (min) | - | - | 27.82 |
|   P90 / priority orders (min) | - | - | 21.82 |
|   P90 / gate-pickup orders (min) | - | - | 78.50 |
|   On-time / priority orders (%) | - | - | 40.67 |
|   On-time / gate-pickup orders (%) | - | - | 47.24 |
| Cost per order, gross (INR) | 41.91 +/- 0.22 | 40.17 +/- 0.26 | 39.54 +/- 0.30 |
| Cost per order, net of priority fee (INR) | 41.91 +/- 0.22 | 40.17 +/- 0.26 | 38.03 +/- 0.28 |
| Orders per scheduled rider-hour | 2.95 | 2.95 | 2.95 |
| Orders per busy rider-hour (riding + handover) | 6.24 +/- 0.06 | 6.34 +/- 0.10 | 6.64 +/- 0.08 |
| Rider utilisation (%) | 47.23 +/- 0.64 | 46.50 +/- 0.89 | 44.39 +/- 0.78 |
| Avg orders per trip | 1.35 +/- 0.01 | 1.45 +/- 0.01 | 1.43 +/- 0.01 |
| Avg stops per trip | 1.35 +/- 0.01 | 1.45 +/- 0.01 | 1.40 +/- 0.02 |
| Gate handover stops per day | 0 | 0 | 461 |
| Parcels per gate stop | 0.00 | 0.00 | 1.13 |
| Rider minutes saved by gate handovers | 0 +/- 0.00 | 0 +/- 0.00 | 2034 +/- 301.50 |
| Customer gate collection wait (min, not rider time) | 0.00 +/- 0.00 | 0.00 +/- 0.00 | 14.02 +/- 0.57 |
| Priority share of orders (%) | 0.00 +/- 0.00 | 0.00 +/- 0.00 | 6.05 +/- 0.28 |
| Priority requests declined by cap | 0.0 | 0.0 | 49.9 |
| Undelivered by 01:00 (failed) | 437.9 +/- 46.53 | 42.8 +/- 29.18 | 4.9 +/- 9.08 |
| Dispatch ETA MAE (min) | 0.83 +/- 0.05 | 0.82 +/- 0.04 | 0.75 +/- 0.04 |
| Max concurrent active orders | 831 | 653 | 565 |
| Safety violations / duplicate assignments | 0 | 0 | 0 |
| Max rider speed (km/h, cap 25) | 25.00 | 25.00 | 25.00 |
| Max ride minutes since break (limit 240) | 232 | 232 | 232 |

**SLA breaches avoided by #6 (order-level, vs proposed on identical orders, mean per day):** priority orders 37.2 avoided / 3.1 new; all orders 262.2 avoided / 62.3 new.

| Comparison | Delta delivery time | Delta on-time (rel) | Delta cost/order | PS target (>=15% time or >=20% on-time, cost <= base, 0 violations) |
|---|---:|---:|---:|:---:|
| Proposed + #6 vs baseline | -65.25% | +24.88% | -5.64% | PASS |
| Proposed (no #6) vs baseline | -54.27% | +3.37% | -4.14% | PASS |
| Proposed + #6 vs proposed (no #6) | -24.02% | +20.80% | -1.57% | PASS |

## Decision latency

520 concurrently queued orders at one store; per-order Feature 06 decision (priority options + batching engine + gate-merged trip plan): mean 2.026 ms, P95 3.87 ms, max 11.814 ms (target < 2000 ms: PASS).
