# Feature 04 Scenario Benchmark Results (MEASURED on Simulated Operations)

> **Honest Simulation Disclosure**: All metrics below are **MEASURED** inside the offline reproducible discrete-event simulator driven by the Feature 02 causal `sim_world` order stream (`~2,130` orders/day normal, `~3,190` multi-disruption demand surge across 5 dark stores & 3,600 real seeded customers). Simulated performance validates algorithmic dispatch/recovery behavior and trade-offs; it is not real-world telemetry.

## 1. Shared Cost Model & Simulator Noise Floor (Strict Parity Across All Modes)

- **Lognormal Travel-Time Noise Floor**: Per-segment real travel time is `expected_known_time * lognormal(mu=-0.02, sigma=0.14)` (~14% stochastic speed variation, unseen by ETA & recovery engines; baseline theoretical ETA error floor `~0.24–0.35 min` on a 3–5 min route).
- **Canonical Fleet (`SHARED_CONFIG`)**: `40` riders normal (`8/store`), `30` riders shortage (`6/store`), max `9h` staggered shifts `(0.0, 180.0, 380.0, 380.0)` min from 07:00 AM open, max `25 km/h` speed, max `2` concurrent orders, mandatory `30m` break after `240m` riding.

| Parameter | Value (INR) | Applied To |
|---|---|---|
| Base Delivery Cost | Rs. 20.00 | All orders in all modes |
| Rider Distance Rate | Rs. 5.00 / km | Actual rider km (incl. handover detours) |
| Safe Handover Ops Overhead | Rs. 10.00 | Completed handovers (`proposed`) |
| Escalation Ops Cost | Rs. 35.00 | Escalated orders |
| Operator Manual Rescue | Rs. 45.00 | Manual rescue after stall (`baseline` / `reroute_only`) |
| SLA Breach Penalty (>10 min) | Rs. 15.00 | All breached or failed orders |

## 2. 520 Concurrent Active Orders & 60-Order Simultaneous Burst Latency Benchmark

- **Scale Tested**: `520` real persisted `f04_deliveries` rows across `5` dark stores (`60` simultaneous disrupted orders prioritized and recovered).
- **Initial Dispatch Decision Latency (520 orders, DB flush)**: Mean `0.491 ms`, P95 `0.739 ms`, Max `2.435 ms` per order.
- **Compute-Only Recovery Decision Latency (60-order burst)**: Mean `1.556 ms`, P95 `2.114 ms`, Max `2.655 ms` per order (`95.34 ms` burst wall).
- **Persisted End-to-End Recovery + Atomic Handover Commit (60-order burst, SQLite WAL + CAS)**: `60/60` handovers persisted; Mean **`32.319 ms`**, P95 **`73.019 ms`**, Max **`115.852 ms`** per order (`1939.23 ms` total burst wall).
- **PS Target (< 2,000 ms/order end-to-end)**: **PASS**

## 3. Held-Out Seeds Results (Seeds: [300, 301, 302, 303, 304, 305, 306, 307, 308, 309], Rescue Delay: 15.0 min)

| Scenario | Mode | Avg Time (m) | P90 (m) | On-Time % | Cost/Order (INR) | Recov % | Reassign / Reroute / Escal (per order) | Viol / Dup |
|---|---|---:|---:|---:|---:|---:|---|---:|
| normal | baseline | 5.63 ± 0.10 [5.46..5.76] | 7.50 | 99.2% ± 0.2 | 26.79 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| normal | reroute_only | 5.63 ± 0.10 [5.46..5.76] | 7.50 | 99.2% ± 0.2 | 26.79 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| normal | proposed | 5.63 ± 0.10 [5.46..5.76] | 7.50 | 99.2% ± 0.2 | 26.79 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| heavy_traffic | baseline | 6.38 ± 0.79 [5.60..8.18] | 7.78 | 98.3% ± 0.8 | 26.97 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| heavy_traffic | reroute_only | 6.03 ± 0.49 [5.60..7.36] | 7.75 | 98.7% ± 0.5 | 26.88 | 0.0% | 0.0000 / 0.0030 / 0.0000 | 0 / 0 |
| heavy_traffic | proposed | 5.99 ± 0.41 [5.60..7.01] | 7.74 | 98.7% ± 0.4 | 26.90 | 14.1% | 0.0000 / 0.0030 / 0.0000 | 0 / 0 |
| vehicle_breakdown | baseline | 6.04 ± 0.16 [5.76..6.32] | 7.83 | 96.5% ± 1.0 | 28.18 | 0.0% | 0.0000 / 0.0000 / 0.0120 | 0 / 0 |
| vehicle_breakdown | reroute_only | 6.04 ± 0.16 [5.76..6.32] | 7.83 | 96.5% ± 1.0 | 28.18 | 0.0% | 0.0000 / 0.0000 / 0.0120 | 0 / 0 |
| vehicle_breakdown | proposed | 5.84 ± 0.13 [5.54..6.04] | 7.76 | 97.6% ± 0.7 | 27.28 | 97.0% | 0.0130 / 0.0000 / 0.0020 | 0 / 0 |
| road_closure | baseline | 5.93 ± 0.66 [5.48..7.86] | 7.66 | 98.8% ± 0.8 | 26.99 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| road_closure | reroute_only | 5.91 ± 0.70 [5.49..7.98] | 7.66 | 98.9% ± 0.7 | 26.95 | 0.0% | 0.0000 / 0.0020 / 0.0000 | 0 / 0 |
| road_closure | proposed | 5.71 ± 0.12 [5.51..5.95] | 7.64 | 99.0% ± 0.3 | 27.20 | 14.0% | 0.0000 / 0.0020 / 0.0070 | 0 / 0 |
| rider_shortage | baseline | 45.72 ± 4.51 [39.81..54.45] | 199.16 | 76.9% ± 1.9 | 29.21 | 0.0% | 0.0000 / 0.0000 / 0.0020 | 0 / 0 |
| rider_shortage | reroute_only | 45.72 ± 4.51 [39.81..54.45] | 199.16 | 76.9% ± 1.9 | 29.21 | 0.0% | 0.0000 / 0.0000 / 0.0020 | 0 / 0 |
| rider_shortage | proposed | 42.51 ± 2.77 [38.10..46.92] | 191.86 | 79.5% ± 1.2 | 28.77 | 100.0% | 0.0030 / 0.0000 / 0.0010 | 0 / 0 |
| multi_disruption | baseline | 91.08 ± 4.09 [80.24..95.11] | 281.76 | 50.3% ± 1.6 | 32.45 | 0.0% | 0.0000 / 0.0000 / 0.0050 | 0 / 0 |
| multi_disruption | reroute_only | 92.02 ± 4.83 [79.58..96.75] | 281.96 | 50.5% ± 1.6 | 32.47 | 0.0% | 0.0000 / 0.0060 / 0.0060 | 0 / 0 |
| multi_disruption | proposed | 91.09 ± 2.97 [85.13..95.34] | 281.87 | 51.2% ± 1.2 | 32.54 | 29.3% | 0.0070 / 0.0090 / 0.0160 | 0 / 0 |

### ETA Accuracy Breakdown: (a) At Order Placement vs (b) At Dispatch/Update (<2.0 min target)

| Scenario | Mode | Placement MAE All / Undisp / Disr (m) | Dispatch MAE All / Undisp / Disr (m) | Placement <2m | Dispatch <2m |
|---|---|---:|---:|:---:|:---:|
| normal | baseline | 0.33 / 0.33 / 0.00 | 0.25 / 0.25 / 0.00 | PASS | PASS |
| normal | reroute_only | 0.33 / 0.33 / 0.00 | 0.25 / 0.25 / 0.00 | PASS | PASS |
| normal | proposed | 0.33 / 0.33 / 0.00 | 0.25 / 0.25 / 0.00 | PASS | PASS |
| heavy_traffic | baseline | 0.39 / 0.39 / 0.00 | 0.26 / 0.26 / 0.00 | PASS | PASS |
| heavy_traffic | reroute_only | 0.36 / 0.35 / 1.25 | 0.26 / 0.26 / 0.47 | PASS | PASS |
| heavy_traffic | proposed | 0.37 / 0.35 / 1.25 | 0.26 / 0.26 / 0.53 | PASS | PASS |
| vehicle_breakdown | baseline | 0.69 / 0.47 / 18.18 | 0.48 / 0.26 / 17.33 | PASS | PASS |
| vehicle_breakdown | reroute_only | 0.69 / 0.47 / 18.18 | 0.48 / 0.26 / 17.33 | PASS | PASS |
| vehicle_breakdown | proposed | 0.50 / 0.45 / 4.66 | 0.34 / 0.26 / 3.52 | PASS | PASS |
| road_closure | baseline | 0.39 / 0.39 / 0.00 | 0.27 / 0.27 / 0.00 | PASS | PASS |
| road_closure | reroute_only | 0.36 / 0.36 / 0.98 | 0.27 / 0.27 / 0.37 | PASS | PASS |
| road_closure | proposed | 0.37 / 0.36 / 1.12 | 0.27 / 0.27 / 0.62 | PASS | PASS |
| rider_shortage | baseline | 2.07 / 1.86 / 44.61 | 0.50 / 0.32 / 37.78 | FAIL | PASS |
| rider_shortage | reroute_only | 2.07 / 1.86 / 44.61 | 0.50 / 0.32 / 37.78 | FAIL | PASS |
| rider_shortage | proposed | 1.23 / 1.23 / 0.00 | 0.33 / 0.33 / 0.00 | PASS | PASS |
| multi_disruption | baseline | 3.29 / 2.81 / 36.38 | 0.84 / 0.39 / 31.84 | FAIL | PASS |
| multi_disruption | reroute_only | 4.05 / 3.59 / 11.33 | 0.85 / 0.39 / 7.37 | FAIL | PASS |
| multi_disruption | proposed | 2.78 / 2.70 / 3.91 | 0.54 / 0.39 / 2.17 | FAIL | PASS |

### Fleet Saturation & Queue Diagnostics

| Scenario | Mode | Fleet | Utilisation % | Queue Wait (m) | Queue Share % | Orders / Sched Rider-Hr | Orders / Active Rider-Hr |
|---|---|---:|---:|---:|---:|---:|---:|
| normal | baseline | 40 | 38.8% | 0.38 | 6.7% | 5.86 | 15.10 |
| normal | reroute_only | 40 | 38.8% | 0.38 | 6.7% | 5.86 | 15.10 |
| normal | proposed | 40 | 38.8% | 0.38 | 6.7% | 5.86 | 15.10 |
| heavy_traffic | baseline | 40 | 40.3% | 0.98 | 14.3% | 5.86 | 14.55 |
| heavy_traffic | reroute_only | 40 | 40.2% | 0.64 | 10.1% | 5.86 | 14.58 |
| heavy_traffic | proposed | 40 | 40.2% | 0.60 | 9.6% | 5.86 | 14.56 |
| vehicle_breakdown | baseline | 40 | 39.0% | 0.54 | 8.9% | 5.86 | 15.01 |
| vehicle_breakdown | reroute_only | 40 | 39.0% | 0.54 | 8.9% | 5.86 | 15.01 |
| vehicle_breakdown | proposed | 40 | 39.3% | 0.51 | 8.8% | 5.86 | 14.92 |
| road_closure | baseline | 40 | 39.6% | 0.60 | 9.3% | 5.86 | 14.80 |
| road_closure | reroute_only | 40 | 39.5% | 0.60 | 9.2% | 5.86 | 14.85 |
| road_closure | proposed | 40 | 39.5% | 0.39 | 6.7% | 5.86 | 14.81 |
| rider_shortage | baseline | 30 | 42.6% | 41.01 | 89.6% | 7.81 | 18.35 |
| rider_shortage | reroute_only | 30 | 42.6% | 41.01 | 89.6% | 7.81 | 18.35 |
| rider_shortage | proposed | 30 | 42.8% | 37.92 | 89.2% | 7.81 | 18.25 |
| multi_disruption | baseline | 40 | 42.3% | 86.60 | 95.1% | 8.88 | 20.99 |
| multi_disruption | reroute_only | 40 | 42.5% | 87.53 | 95.1% | 8.88 | 20.91 |
| multi_disruption | proposed | 40 | 42.9% | 86.83 | 95.3% | 8.88 | 20.71 |

### PS Target Scorecard vs Baseline (Mean Across Seeds)

| Scenario | Deliv Time Delta % | On-Time Rel Gain % | Cost Delta % | Time/OT Target (>=15% or >=20%) | Cost <= Base | Dispatch ETA < 2m | Placement ETA < 2m | Safety=0 | Overall PS |
|---|---:|---:|---:|:---:|:---:|:---:|:---:|:---:|:---:|
| normal | -0.00% | +0.00% | +0.00% | FAIL | PASS | PASS | PASS | PASS | **FAIL** |
| heavy_traffic | -6.14% | +0.46% | -0.25% | FAIL | PASS | PASS | PASS | PASS | **FAIL** |
| vehicle_breakdown | -3.23% | +1.13% | -3.21% | FAIL | PASS | PASS | PASS | PASS | **FAIL** |
| road_closure | -3.73% | +0.26% | +0.77% | FAIL | FAIL | PASS | PASS | PASS | **FAIL** |
| rider_shortage | -7.03% | +3.36% | -1.50% | FAIL | PASS | PASS | PASS | PASS | **FAIL** |
| multi_disruption | +0.01% | +1.81% | +0.28% | FAIL | FAIL | PASS | FAIL | PASS | **FAIL** |

## 4. Development Seeds Results (Seeds: [42, 43, 44, 45, 46, 47, 48, 49, 50, 51], Rescue Delay: 15.0 min)

| Scenario | Mode | Avg Time (m) | P90 (m) | On-Time % | Cost/Order (INR) | Recov % | Reassign / Reroute / Escal (per order) | Viol / Dup |
|---|---|---:|---:|---:|---:|---:|---|---:|
| normal | baseline | 5.60 ± 0.14 [5.37..5.85] | 7.51 | 99.3% ± 0.3 | 26.79 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| normal | reroute_only | 5.60 ± 0.14 [5.37..5.85] | 7.51 | 99.3% ± 0.3 | 26.79 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| normal | proposed | 5.60 ± 0.14 [5.37..5.85] | 7.51 | 99.3% ± 0.3 | 26.79 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| heavy_traffic | baseline | 5.83 ± 0.20 [5.51..6.19] | 7.70 | 99.0% ± 0.3 | 26.81 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| heavy_traffic | reroute_only | 5.88 ± 0.21 [5.51..6.26] | 7.71 | 98.9% ± 0.4 | 26.82 | 0.0% | 0.0000 / 0.0020 / 0.0000 | 0 / 0 |
| heavy_traffic | proposed | 5.84 ± 0.21 [5.55..6.28] | 7.71 | 99.0% ± 0.4 | 26.81 | 8.9% | 0.0000 / 0.0010 / 0.0000 | 0 / 0 |
| vehicle_breakdown | baseline | 6.10 ± 0.33 [5.61..6.84] | 7.85 | 96.3% ± 0.9 | 28.29 | 0.0% | 0.0000 / 0.0000 / 0.0120 | 0 / 0 |
| vehicle_breakdown | reroute_only | 6.10 ± 0.33 [5.61..6.84] | 7.85 | 96.3% ± 0.9 | 28.29 | 0.0% | 0.0000 / 0.0000 / 0.0120 | 0 / 0 |
| vehicle_breakdown | proposed | 5.80 ± 0.22 [5.44..6.34] | 7.72 | 97.7% ± 0.7 | 27.26 | 97.8% | 0.0130 / 0.0000 / 0.0010 | 0 / 0 |
| road_closure | baseline | 5.75 ± 0.28 [5.48..6.49] | 7.64 | 99.1% ± 0.4 | 26.92 | 100.0% | 0.0000 / 0.0000 / 0.0000 | 0 / 0 |
| road_closure | reroute_only | 5.66 ± 0.13 [5.48..5.91] | 7.62 | 99.2% ± 0.3 | 26.90 | 0.0% | 0.0000 / 0.0030 / 0.0000 | 0 / 0 |
| road_closure | proposed | 5.66 ± 0.12 [5.48..5.91] | 7.62 | 99.2% ± 0.3 | 27.06 | 19.1% | 0.0000 / 0.0030 / 0.0040 | 0 / 0 |
| rider_shortage | baseline | 44.04 ± 2.39 [40.83..49.77] | 192.90 | 77.2% ± 1.7 | 29.21 | 0.0% | 0.0000 / 0.0000 / 0.0020 | 0 / 0 |
| rider_shortage | reroute_only | 44.04 ± 2.39 [40.83..49.77] | 192.90 | 77.2% ± 1.7 | 29.21 | 0.0% | 0.0000 / 0.0000 / 0.0020 | 0 / 0 |
| rider_shortage | proposed | 41.46 ± 3.94 [37.88..51.25] | 185.99 | 79.2% ± 1.3 | 28.87 | 100.0% | 0.0030 / 0.0000 / 0.0020 | 0 / 0 |
| multi_disruption | baseline | 88.17 ± 4.36 [79.25..94.30] | 277.64 | 51.2% ± 2.2 | 32.35 | 0.0% | 0.0000 / 0.0000 / 0.0050 | 0 / 0 |
| multi_disruption | reroute_only | 88.83 ± 4.85 [78.56..95.79] | 278.45 | 51.1% ± 2.5 | 32.38 | 0.0% | 0.0000 / 0.0060 / 0.0050 | 0 / 0 |
| multi_disruption | proposed | 88.67 ± 3.49 [83.69..93.68] | 277.75 | 51.3% ± 1.6 | 32.69 | 30.7% | 0.0070 / 0.0100 / 0.0200 | 0 / 0 |

### ETA Accuracy Breakdown: (a) At Order Placement vs (b) At Dispatch/Update (<2.0 min target)

| Scenario | Mode | Placement MAE All / Undisp / Disr (m) | Dispatch MAE All / Undisp / Disr (m) | Placement <2m | Dispatch <2m |
|---|---|---:|---:|:---:|:---:|
| normal | baseline | 0.34 / 0.34 / 0.00 | 0.24 / 0.24 / 0.00 | PASS | PASS |
| normal | reroute_only | 0.34 / 0.34 / 0.00 | 0.24 / 0.24 / 0.00 | PASS | PASS |
| normal | proposed | 0.34 / 0.34 / 0.00 | 0.24 / 0.24 / 0.00 | PASS | PASS |
| heavy_traffic | baseline | 0.34 / 0.34 / 0.00 | 0.26 / 0.26 / 0.00 | PASS | PASS |
| heavy_traffic | reroute_only | 0.35 / 0.34 / 0.85 | 0.26 / 0.25 / 0.40 | PASS | PASS |
| heavy_traffic | proposed | 0.35 / 0.34 / 0.84 | 0.26 / 0.25 / 0.41 | PASS | PASS |
| vehicle_breakdown | baseline | 0.74 / 0.52 / 17.83 | 0.47 / 0.26 / 16.82 | PASS | PASS |
| vehicle_breakdown | reroute_only | 0.74 / 0.52 / 17.83 | 0.47 / 0.26 / 16.82 | PASS | PASS |
| vehicle_breakdown | proposed | 0.52 / 0.48 / 3.63 | 0.32 / 0.26 / 2.92 | PASS | PASS |
| road_closure | baseline | 0.36 / 0.36 / 0.00 | 0.26 / 0.26 / 0.00 | PASS | PASS |
| road_closure | reroute_only | 0.35 / 0.34 / 1.44 | 0.26 / 0.25 / 0.50 | PASS | PASS |
| road_closure | proposed | 0.35 / 0.33 / 1.47 | 0.26 / 0.26 / 0.64 | PASS | PASS |
| rider_shortage | baseline | 2.76 / 2.54 / 44.31 | 0.51 / 0.32 / 36.85 | FAIL | PASS |
| rider_shortage | reroute_only | 2.76 / 2.54 / 44.31 | 0.51 / 0.32 / 36.85 | FAIL | PASS |
| rider_shortage | proposed | 1.64 / 1.64 / 0.00 | 0.34 / 0.34 / 0.00 | PASS | PASS |
| multi_disruption | baseline | 3.80 / 3.31 / 35.92 | 0.87 / 0.41 / 31.12 | FAIL | PASS |
| multi_disruption | reroute_only | 3.53 / 3.05 / 11.70 | 0.91 / 0.41 / 8.24 | FAIL | PASS |
| multi_disruption | proposed | 3.59 / 3.53 / 4.52 | 0.55 / 0.42 / 2.09 | FAIL | PASS |

### Fleet Saturation & Queue Diagnostics

| Scenario | Mode | Fleet | Utilisation % | Queue Wait (m) | Queue Share % | Orders / Sched Rider-Hr | Orders / Active Rider-Hr |
|---|---|---:|---:|---:|---:|---:|---:|
| normal | baseline | 40 | 38.9% | 0.34 | 5.9% | 5.85 | 15.06 |
| normal | reroute_only | 40 | 38.9% | 0.34 | 5.9% | 5.85 | 15.06 |
| normal | proposed | 40 | 38.9% | 0.34 | 5.9% | 5.85 | 15.06 |
| heavy_traffic | baseline | 40 | 40.0% | 0.46 | 7.8% | 5.85 | 14.63 |
| heavy_traffic | reroute_only | 40 | 40.1% | 0.50 | 8.3% | 5.85 | 14.61 |
| heavy_traffic | proposed | 40 | 40.0% | 0.47 | 7.8% | 5.85 | 14.62 |
| vehicle_breakdown | baseline | 40 | 39.3% | 0.57 | 9.2% | 5.85 | 14.90 |
| vehicle_breakdown | reroute_only | 40 | 39.3% | 0.57 | 9.2% | 5.85 | 14.90 |
| vehicle_breakdown | proposed | 40 | 39.3% | 0.48 | 8.1% | 5.85 | 14.89 |
| road_closure | baseline | 40 | 39.6% | 0.42 | 7.1% | 5.85 | 14.80 |
| road_closure | reroute_only | 40 | 39.5% | 0.34 | 5.9% | 5.85 | 14.82 |
| road_closure | proposed | 40 | 39.5% | 0.34 | 5.9% | 5.85 | 14.81 |
| rider_shortage | baseline | 30 | 42.9% | 39.29 | 89.2% | 7.80 | 18.22 |
| rider_shortage | reroute_only | 30 | 42.9% | 39.29 | 89.2% | 7.80 | 18.22 |
| rider_shortage | proposed | 30 | 43.3% | 36.83 | 88.7% | 7.80 | 18.04 |
| multi_disruption | baseline | 40 | 42.2% | 83.68 | 94.9% | 8.87 | 21.04 |
| multi_disruption | reroute_only | 40 | 42.1% | 84.35 | 94.9% | 8.87 | 21.05 |
| multi_disruption | proposed | 40 | 43.2% | 84.37 | 95.1% | 8.87 | 20.53 |

### PS Target Scorecard vs Baseline (Mean Across Seeds)

| Scenario | Deliv Time Delta % | On-Time Rel Gain % | Cost Delta % | Time/OT Target (>=15% or >=20%) | Cost <= Base | Dispatch ETA < 2m | Placement ETA < 2m | Safety=0 | Overall PS |
|---|---:|---:|---:|:---:|:---:|:---:|:---:|:---:|:---:|
| normal | -0.00% | +0.00% | +0.00% | FAIL | PASS | PASS | PASS | PASS | **FAIL** |
| heavy_traffic | +0.14% | +0.04% | +0.00% | FAIL | FAIL | PASS | PASS | PASS | **FAIL** |
| vehicle_breakdown | -4.89% | +1.43% | -3.64% | FAIL | PASS | PASS | PASS | PASS | **FAIL** |
| road_closure | -1.46% | +0.05% | +0.52% | FAIL | FAIL | PASS | PASS | PASS | **FAIL** |
| rider_shortage | -5.87% | +2.64% | -1.15% | FAIL | PASS | PASS | PASS | PASS | **FAIL** |
| multi_disruption | +0.56% | +0.11% | +1.06% | FAIL | FAIL | PASS | FAIL | PASS | **FAIL** |

## 5. Breakdown Rescue Delay Sensitivity on Held-Out Seeds `300–309` (`vehicle_breakdown`)

| Rescue Delay | Baseline Avg (m) | Proposed Avg (m) | Deliv Delta % | Baseline On-Time % | Proposed On-Time % | On-Time Gain % | Baseline Cost (INR) | Proposed Cost (INR) | Cost Delta % | PS Pass |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| 5 min | 6.02 ± 0.27 | 5.84 ± 0.13 | -2.89% | 96.6% | 97.6% | +1.12% | 28.17 | 27.28 | -3.17% | **FAIL** |
| 15 min | 6.04 ± 0.16 | 5.84 ± 0.13 | -3.23% | 96.5% | 97.6% | +1.13% | 28.18 | 27.28 | -3.21% | **FAIL** |
| 30 min | 6.21 ± 0.15 | 5.84 ± 0.13 | -5.83% | 96.5% | 97.6% | +1.22% | 28.11 | 27.28 | -2.94% | **FAIL** |
