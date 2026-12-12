# Feature 04: Automatic Delivery-Problem Handling

Feature 04 equipments **HyperSpeed Quick Commerce** with live delivery monitoring, deduplicated disruption detection, road-network ETA re-estimation, multi-factor recovery scoring (`KEEP`, `REROUTE`, `REASSIGN`, `HANDOVER_ALT`, `ESCALATE`), atomic compare-and-swap handover execution, hard rider safety gating, and a real-time React + Leaflet dashboard (`/operations`).

---

## 1. Architecture & Event Flow

```mermaid
flowchart LR
    T["Traffic / Segment Change\nor Rider Breakdown"] --> EB["In-Process EventBus\n& 15s Safety Sweep"]
    EB -->|"Segment-to-Route Index"| DET["Disruption Detector\n(Dedupe Key)"]
    DET --> DBInc[("f04_delivery_incidents")]
    DET --> PRI["Priority Queue\n(Most At-Risk First)"]
    PRI --> ENG["Recovery Engine\n(Known Traffic Only)"]
    ENG --> GATE["Hard Safety Gate\nBreak/Shift/Cap <= 2"]
    GATE -->|"Keep / Reroute"| UPD["Update Delivery Route & ETA"]
    GATE -->|"Reassign / Handover Alt"| HSM["Handover State Machine\nCAS version + Ordered RLock"]
    HSM --> HIST[("f04_handover_events\nf04_reassignment_history")]
    ENG --> AUD[("f04_recovery_decisions")]
    UPD --> WS["/ws/operations WebSocket\n+ Polling Fallback"]
    HSM --> WS
```

---

## 2. Shared Configuration, Fleet Justification & Simulator Noise Floor

- **Canonical Shared Config (`backend/app/shared_config.py`)**: `DeliveryConfig` inherits `sla_minutes = 10.0`, `pick_pack_minutes = 1.4`, `max_rider_speed_kmph = 25.0`, canonical fleet (`40` normal / `30` shortage riders, `9h` staggered shifts, mandatory `30m` break after `240m` riding, max `2` active orders), and the shared INR cost model (`base=20`, `km=5`, `handover=10`, `escalation=35`, `rescue=45`, `sla_breach=15`). Note: Feature 02 standalone retains `70/50` unshifted riders to isolate inventory stockouts; combined integration (`backend/app/combined_sim.py`) evaluates Features 02 + 04 together on the `40/30` shifted fleet.
- **Fleet Size Justification (`40` normal / `30` shortage)**: Across a `15h` day (`~2,130` normal orders across 5 stores), `40` shifted riders yield `~38.8%` full-day utilization (`~5.86` orders/scheduled-rider-hr), clearing morning/afternoon troughs while keeping peak load bounded (`queue_wait_share = 6.7%`). Compressing fleet to `30` (`rider_shortage`) or doubling peak evening orders (`multi_disruption` `+60%` 2h surge) pushes evening peak utilization to `100%` (even with `2x` batching and `4h` mandatory breaks), explaining why daily means jump to `42.5–45.7 min` (`89.2%–89.6%` queue wait share) and `91.1 min` (`95.1%–95.3%` queue wait share) even though `15h` average utilization reads `42–43%`.
- **Lognormal Travel-Time Noise Floor**: Every road segment realization multiplies known speed-capped travel time by unseen `lognormal(mu=-0.02, sigma=0.14)` (~14% stochastic spread), imposing a physical `~0.24–0.35 min` irreducible MAE floor on undisrupted ETAs.

---

## 3. Core Algorithms, ETA Definitions & Defect Hardening

### Two Explicit ETA MAE Definitions
1. **ETA Issued at Order Placement (`created_min`)**: `created_min + pick_pack (1.4m) + myopic_queue_wait_est + store_hub -> customer ETA` using **only current traffic & queue state at placement** (no future order/disruption knowledge). Disrupted & post-placement surge queues inflate this naturally.
2. **ETA Issued at Dispatch & Route Updates (`dispatch_min` / reroute / handover)**: Remaining road-network travel time along the assigned route under current known traffic.

### Hardened Defects Fixed Without Parameter Tuning
- **Zombie Rider Bug on Baseline/Reroute Rescue**: Fixed `orig_r.availability_status` remaining stuck `"unavailable"` when `orig_r.active_order_count` dropped to `0` after disruption expiry or rescue (`sim.py`). Eliminated artificial `39 min` baseline rescue spikes.
- **Routine Peak False-Trigger Defect (`normal` scenario)**: `should_trigger_heavy_traffic` (`detection.py`) now requires `congestion_factor >= 1.45` so routine moderate background traffic (`1.0–1.35x`) never spawns false handovers (`0.0000` reassignments/reroutes/escalations and exact `+0.00%` cost delta in `normal`).
- **End-to-End Persisted Latency**: `benchmark_500_concurrent_decision_latency` (`sim.py`) now builds an isolated SQLite WAL database with `520` real active `f04_deliveries` rows and times both compute-only and full persisted handover commits across a `60`-order simultaneous disruption burst.

---

## 4. MEASURED Held-Out Results (`seeds 300–309`, `scenario_results.md`)

> All values below are **MEASURED** in the offline reproducible simulator driven by the `sim_world` causal order stream (`~2,130` orders normal, `~3,190` surge); simulated metrics validate algorithm logic, not real-world road performance.

### Operational KPIs & Activity Counts (`15 min` Baseline Rescue)

| Scenario | Mode | Fleet | Avg Time (m) | On-Time % | Cost/Order (INR) | Reassign / Reroute / Escal | Queue Wait Share % | Util % | Viol / Dup |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|
| `normal` | `baseline` | 40 | 5.63 ± 0.10 | 99.2% | 26.79 | 0.000 / 0.000 / 0.000 | 6.7% | 38.8% | 0 / 0 |
| `normal` | `proposed` | 40 | 5.63 ± 0.10 | 99.2% | 26.79 | 0.000 / 0.000 / 0.000 | 6.7% | 38.8% | 0 / 0 |
| `heavy_traffic` | `baseline` | 40 | 6.38 ± 0.79 | 98.3% | 26.97 | 0.000 / 0.000 / 0.000 | 14.3% | 40.3% | 0 / 0 |
| `heavy_traffic` | `reroute_only` | 40 | 6.03 ± 0.49 | 98.7% | 26.88 | 0.000 / 0.003 / 0.000 | 10.1% | 40.2% | 0 / 0 |
| `heavy_traffic` | `proposed` | 40 | 5.99 ± 0.41 | 98.7% | 26.90 | 0.000 / 0.003 / 0.000 | 9.6% | 40.2% | 0 / 0 |
| `vehicle_breakdown` | `baseline` | 40 | 6.04 ± 0.16 | 96.5% | 28.18 | 0.000 / 0.000 / 0.012 | 8.9% | 39.0% | 0 / 0 |
| `vehicle_breakdown` | `proposed` | 40 | 5.84 ± 0.13 | 97.6% | 27.28 | 0.013 / 0.000 / 0.002 | 8.8% | 39.3% | 0 / 0 |
| `road_closure` | `baseline` | 40 | 5.93 ± 0.66 | 98.8% | 26.99 | 0.000 / 0.000 / 0.000 | 9.3% | 39.6% | 0 / 0 |
| `road_closure` | `reroute_only` | 40 | 5.91 ± 0.70 | 98.9% | 26.95 | 0.000 / 0.002 / 0.000 | 9.2% | 39.5% | 0 / 0 |
| `road_closure` | `proposed` | 40 | 5.71 ± 0.12 | 99.0% | 27.20 | 0.000 / 0.002 / 0.007 | 6.7% | 39.5% | 0 / 0 |
| `rider_shortage` | `baseline` | 30 | 45.72 ± 4.51 | 76.9% | 29.21 | 0.000 / 0.000 / 0.002 | 89.6% | 42.6% | 0 / 0 |
| `rider_shortage` | `proposed` | 30 | 42.51 ± 2.77 | 79.5% | 28.77 | 0.003 / 0.000 / 0.001 | 89.2% | 42.8% | 0 / 0 |
| `multi_disruption` | `baseline` | 40 | 91.08 ± 4.09 | 50.3% | 32.45 | 0.000 / 0.000 / 0.005 | 95.1% | 42.3% | 0 / 0 |
| `multi_disruption` | `reroute_only` | 40 | 92.02 ± 4.83 | 50.5% | 32.47 | 0.000 / 0.006 / 0.006 | 95.1% | 42.5% | 0 / 0 |
| `multi_disruption` | `proposed` | 40 | 91.09 ± 2.97 | 51.2% | 32.54 | 0.007 / 0.009 / 0.016 | 95.3% | 42.9% | 0 / 0 |

### ETA MAE (Placement vs Dispatch) & Latency Summary
- **Dispatch ETA MAE**: **PASSES `< 2.0m` across all 6 scenarios** (`0.25m`–`0.54m` proposed; disrupted cohort `0.53m` traffic, `3.52m` breakdown vs `17.33m` baseline, `2.17m` multi vs `31.84m` baseline).
- **Placement ETA MAE**: PASSES `< 2.0m` on `normal` (`0.33m`), `heavy_traffic` (`0.37m`), `vehicle_breakdown` (`0.50m`), `road_closure` (`0.37m`), `rider_shortage proposed` (`1.23m`); **FAILS `< 2.0m`** on `multi_disruption` (`2.78m` proposed, `3.29m` baseline) & `rider_shortage baseline/reroute_only` (`2.07m`) because post-placement peak arrivals cannot be predicted at placement.
- **Breakdown Rescue Sensitivity (`seeds 300–309`)**:
  - `5 min`: `-2.89%` time, `-3.17%` cost (**FAIL** PS `-15%`)
  - `15 min`: `-3.23%` time, `-3.21%` cost (**FAIL** PS `-15%`)
  - `30 min`: `-5.83%` time, `-2.94%` cost (**FAIL** PS `-15%`)
  *Honest Assessment*: Feature 04 standalone fails the all-day `-15%` time threshold across all scenarios (`-0.00%` to `-7.03%`) because disruptions hit a small slice of riders while `89–95%` of `rider_shortage`/`multi_disruption` delay comes from pickup queue saturation — where **Feature 02 + Feature 04 combined** achieves the `-17.6%` to `-66.5%` PS passes (see [docs/integration-audit.md](../integration-audit.md)).
- **520 Concurrent Active Orders / 60-Order Burst Latency (SQLite WAL)**:
  - Initial Dispatch (`520` orders): `0.491 ms` mean / `0.739 ms` P95 / `2.435 ms` max
  - Compute-Only Recovery (`60` burst): `1.556 ms` mean / `2.114 ms` P95 / `2.655 ms` max (`95.34 ms` wall)
  - Persisted E2E Recovery + Audit + Atomic CAS Handover (`60/60` handovers committed): **`32.319 ms` mean / `73.019 ms` P95 / `115.852 ms` max** (`1,939.23 ms` wall) — **PASS** `< 2,000 ms/order`.

---

## 5. Judge Rerun Commands

```powershell
cd backend
python -m alembic upgrade head
python scripts/seed_feature04.py --seed 42 --reset
python scripts/run_scenarios_feature04.py --full-eval
python scripts/run_combined_eval.py
python -m pytest -v
```
