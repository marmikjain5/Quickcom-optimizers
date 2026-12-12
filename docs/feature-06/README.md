# Feature 06: Priority Delivery & Society Gate Pickup

When several orders from the same gated society ride with one rider, each customer gets two
optional choices:

- **Priority delivery**: the customer pays a fee (simulated, no payments) and their order is either
  the **first drop** of the next trip, or gets a **dedicated rider** when waiting for a batch would
  breach the SLA. The choice compares predicted delivery time and marginal cost. A per-store cap stops
  priority from wrecking batching.
- **Society gate pickup**: the rider's stop ends at the security gate. All gate-pickup parcels for one
  society become **one handover stop** (about 0.5–1.5 min instead of 3–6 min per doorstep). The guard
  releases each parcel against a per-order **verification code**.

Everything is simulated: no real payments, riders or hardware. The feature is additive (module
`backend/app/gate_pickup/`, panel in `/operations`) and sits behind `ENABLE_PRIORITY_GATE_PICKUP`.

Full results: [scenario_results.md](scenario_results.md) (also `.json` / `.csv`, and the `feature06`
block in `docs/combined_scenario_results.json`).

---

## 1. Architecture

```mermaid
flowchart LR
    SW["sim_world.py order stream (evening surge)"] --> SIM["gate_pickup/sim.py (15 s ticks, trips)"]
    RN["Feature 04 road graph + traffic + multi_disruption schedule + rain"] --> SIM
    SOC["societies.py (gated, guard desk, gate node, walk time)"] --> SIM
    SIM --> CH["Customer choices (priority / gate pickup)"]
    CH --> CAP["priority.py PriorityCapTracker"]
    CH --> CODES["codes.py VerificationCodeService"]
    SIM --> BA["batching_adapter.py -> Proposal #1 plan_batches"]
    SIM --> DEC["priority.py decide_priority_dispatch (first-in-batch vs dedicated)"]
    DEC --> SAFE["Feature 04 hard safety gate (shift, break, workload)"]
    BA --> STOPS["stops.py plan_trip (merged gate stops, priority first, speed cap)"]
    STOPS --> COST["costs.py (shared INR model + fee revenue)"]
    SIM --> BM["benchmark.py (3 modes x seeds, PS check)"]
    BM --> OUT["docs/feature-06/*.json|csv|md + combined_scenario_results.json"]
    SIM --> API["router.py /api/gate-pickup/*"] --> UI["GatePickupPanel in /operations"]
```

| File | Responsibility |
|---|---|
| `config.py` | Feature flag and every tunable (fee, cap, distributions, code rules, fleet) |
| `codes.py` | Code lifecycle `GENERATED → SENT → PARCEL_AT_GATE → COLLECTED / EXPIRED / LOCKED` (+ `CANCELLED`) |
| `priority.py` | Rolling per-store cap; SLA/cost-aware first-in-batch vs dedicated decision |
| `stops.py` | Trip planner: one `SOCIETY_GATE` stop per society, priority-first drops, desk-closed fallback, planned vs actual timeline |
| `batching_adapter.py` | Clean interface onto Proposal #1 `plan_batches`; same-society stub if #1 is absent |
| `societies.py` | Seeded society world on the shared road network |
| `costs.py` | Shared cost model, ops cost for flagged codes, priority fee revenue (gross and net) |
| `sim.py` | Full-day simulator, three modes on identical inputs |
| `benchmark.py` | Multi-seed comparison, PS-target scoring, SLA breaches avoided, latency benchmark, exports |
| `router.py` | REST API (status, results, replay, demo guard-desk codes) |

## 2. The three modes (same seed means same orders, disruptions and customer draws)

| Mode | Dispatch | Last 50 m | Disruption recovery |
|---|---|---|---|
| `baseline` | First available home rider, FIFO, up to 2 orders (shared `max_active_orders`) | Doorstep for all | Manual rescue after 15 min (Feature 04 baseline) |
| `proposed` | Proposal #1 batching engine (same society, then spatial; ≤ 4 orders, 12 kg, detour ≤ 1.35×) | Doorstep for all | Immediate rescue + handover |
| `proposed_f06` | `proposed` + priority (cap, first drop / dedicated) + gate pickup (merged stops, codes) | Gate handover for opted-in orders | Immediate rescue; **codes stay valid** |

`proposed_f06` with the flag off runs exactly like `proposed` (asserted in the tests).

## 3. Design decisions

- **A trip-based simulator, separate from Feature 04's simulator.** The Feature 04 simulator moves
  each order independently: no doorstep time, and riders are back at the store the instant an order
  is delivered. Feature 06 is about the last 50 metres and merged stops, so this simulator models
  ordered trips: travel, handover time at each stop, then the ride back to the store. It *reuses*
  the team's order stream, road graph, traffic model, disruption schedule, safety gate and cost
  model, so it stays comparable. Feature 04's simulator and results are untouched.
- **Fleet: 24 riders per store (120 in total).** With physical doorstep and return times, the
  shared 40-rider fleet cannot keep up even on a normal day (the backlog never drains), so all
  three modes get the same larger fleet, with 9-hour shifts staggered towards the evening.
  This is a world assumption, not something tuned for this feature.
- **Common random numbers.** Doorstep and gate times, collection time, wrong-code behaviour,
  customer choices and cancellations are drawn once per order. Every mode sees the same draws, so
  differences come from policy, not luck.
- **Priority decision.** Options are priced as predicted delivery time and marginal cost
  (km plus an extra trip). The planner takes the cheapest option that meets `SLA − buffer`. If none
  does, it takes the fastest one, but only if it saves ≥ 2 min and its extra cost is covered by the
  fee plus the SLA penalty it avoids. Unsafe riders are never options; with no safe option the order
  waits at the head of the queue and is re-evaluated every tick.
- **Safety.** Every trip, rescue and resumed trip passes Feature 04's hard safety gate for shift
  remaining and the break limit. Travel is floored at the 25 km/h cap. Idle riders within 15 min of
  the break limit take their mandatory break early. Without that, they sit idle but ineligible:
  this is a gap between the gate's 230-minute threshold and the 240-minute break trigger, which
  Feature 04's simulator also has.
- **Gate pickup is offered** only for non-priority orders in gated societies whose guard desk is open
  when the order is placed. A desk that has closed by the time the rider arrives falls back to a doorstep drop,
  and the code is cancelled. A society with a single order still gets gate pickup (shorter
  handover, but no batching benefit).
- **Customer collection time** (lognormal, median 10 min) is reported separately and never counts as
  rider time. A gate-pickup delivery counts as complete for the SLA when the parcel is with the guard.

## 4. Verification codes

- 4–6 digits (`code_length`), numeric, leading zeros allowed.
- `simulation` mode: seeded RNG (reproducible). `production` mode: `secrets` (CSPRNG).
- Unique among *active* codes at the same gate; bound to `order_id + society_id`. A code typed at the
  wrong gate never matches.
- Stored as an HMAC-SHA256 digest (key from `GATE_CODE_HMAC_KEY`, else a random per-process key). The raw code
  is kept and shown only in simulation/demo mode; production mode stores, logs and returns only
  `hash:<prefix>` (the raw code appears only once, in the simulated notification).
- Expires `code_expiry_min` (120) after the parcel reaches the gate; then it is flagged for ops.
- `code_max_failed_attempts` (3) wrong entries, then `LOCKED` and flagged for ops. A check before the
  parcel reaches the gate does not use up an attempt.
- Rider reassignment (breakdown or disruption) changes custody only; the customer's code stays the same.

## 5. Configuration (`backend/app/gate_pickup/config.py`)

| Setting | Default | Meaning |
|---|---|---|
| `ENABLE_PRIORITY_GATE_PICKUP` (env) | off | Feature flag (`1/true/yes/on`) |
| `GATE_CODE_MODE` (env) | `simulation` | `production` switches to CSPRNG codes, hash-only display |
| `GATE_CODE_HMAC_KEY` (env) | random | HMAC key for code digests (never commit it) |
| `priority_fee_inr` | 25 | Simulated fee, booked as revenue |
| `priority_cap_pct` / `priority_cap_window_min` / `priority_cap_min_orders` | 10% / 60 min / 2 | Rolling per-store priority cap |
| `priority_base_prob`, `priority_peak_multiplier`, `priority_urgent_multiplier`, `urgent_categories` | 5%, ×2, ×3, personal care/pharmacy/baby care | Customer opt-in for priority |
| `dedicated_min_saving_min`, `sla_buffer_min` | 2.0, 1.0 | Priority decision thresholds |
| `gate_pickup_prob` | 35% | Opt-in for gate pickup when offered |
| `doorstep_handover`, `open_street_handover`, `gate_handover`, `gate_extra_parcel_min` | 3–6, 1–2, 0.5–1.5, +0.25 min | Last-50-metres rider time |
| `collect_median_min`, `never_collect_prob`, `wrong_code_once_prob`, `wrong_code_lockout_prob` | 10, 1.5%, 5%, 0.4% | Customer collection behaviour |
| `society_block_m`, `gated_society_prob`, `guard_desk_prob`, `desk_closure_prob` | 525 m, 60%, 85%, 10% | Society world |
| `code_length`, `code_expiry_min`, `code_max_failed_attempts` | 4, 120, 3 | Code rules |
| `max_orders_per_trip`, `max_trip_weight_kg` | 4, 12 kg | Proposal #1 trip limits |
| `riders_per_store`, `shift_starts_pool`, `rain_window`, `rain_travel_multiplier` | 24, staggered, 17:00–19:00, ×1.35 | World / disruption |

## 6. How to run

```bash
cd backend
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python -m alembic upgrade head
python scripts/seed_feature02.py --seed 42 --days 120 --customers 3600 --reset
python scripts/seed_feature04.py --seed 42 --reset

# 3-way comparison, seeds 300-309, both scenarios (about 2.5 min); writes docs/feature-06/*
python scripts/run_scenarios_feature06.py --seed-start 300 --num-seeds 10

# Tests
python -m pytest tests/test_feature06_*.py -q

# Dashboard: backend with the flag on, then the frontend; open http://localhost:5173/operations
ENABLE_PRIORITY_GATE_PICKUP=1 python -m uvicorn app.main:app --port 8000
cd ../frontend && npm ci && npm run dev
```

Scenarios: `normal` (normal day order stream, no disruptions) and `surge_and_disruption` (the
18:00–20:00 demand surge, plus rain from 17:00 to 19:00, plus Feature 04's `multi_disruption`
schedule: congestion waves, road closures, rider breakdowns and rider unavailability).

## 7. Results (seeds 300–309, mean)

| Scenario | Mode | Avg (min) | P90 (min) | On-time % | Cost/order (₹) | Net of fee (₹) |
|---|---|---:|---:|---:|---:|---:|
| normal | baseline | 10.26 | 15.60 | 60.9 | 38.51 | 38.51 |
| normal | proposed (no #6) | 9.93 | 14.18 | 62.7 | 38.27 | 38.27 |
| normal | proposed + #6 | **8.84** | **12.87** | **72.2** | **37.04** | **35.96** |
| surge + disruption | baseline | 81.26 | 290.72 | 29.2 | 41.91 | 41.91 |
| surge + disruption | proposed (no #6) | 37.16 | 93.91 | 30.2 | 40.17 | 40.17 |
| surge + disruption | proposed + #6 | **28.24** | **78.10** | **36.5** | **39.54** | **38.03** |

Against the PS target (≥ 15% faster or ≥ 20% more on-time, cost no higher, 0 violations):
- **surge + disruption: PASS** (−65.3% delivery time, +24.9% on-time, −5.6% cost vs baseline).
  #6 on its own versus proposed: −24.0% delivery time, +20.8% on-time.
- **normal: FAIL**, narrowly (−13.9% delivery time, +18.6% on-time, −3.8% cost vs baseline).

All modes: 0 safety violations, 0 duplicate assignments, top speed 25.0 km/h, ≤ 232 riding minutes
since the last break (limit 240), dispatch ETA MAE ≤ 0.83 min, and the per-order decision takes
at most about 12 ms with 520 orders queued at one store (target: under 2 seconds).

### Why it improves
1. **Fewer doorstep minutes.** Each gate handover replaces a 3–6 min in-society walk with
   0.5–1.5 min. That frees about 1,300 (normal) to about 2,000 (surge) rider-minutes per day, so
   riders are back at the store sooner and the queue shrinks.
2. **Merged gate stops.** Several gate-pickup parcels for one society are one stop (1.13 parcels
   per gate stop at peak), cutting stops per trip.
3. **SLA-critical orders pulled forward.** Priority orders go to the head of the queue and are the first
   drop. At peak they average 12.9 min against 29.5 min for normal orders, and #6 avoids about 37
   priority SLA breaches per day while causing about 3, comparing the same orders.
4. **Cost.** Fewer breaches (₹15 penalty each) and shorter queues lower gross cost per order. The
   priority fee lowers net cost further, so the fee more than covers the extra rider effort.

## 8. Known limitations and next steps

- **Dedicated riders almost never win** in this world. Only stores 1 and 2 share a city, about
  5 km apart, so a waiting home rider is always faster than a borrowed one. The decision is
  unit-tested; adding returning-rider recall or in-zone express reserves would let it fire.
- **No batching hold.** Trips leave as soon as a rider is free, which keeps off-peak orders fast
  but gives few multi-order trips off-peak (≈ 1.03 orders per trip on a normal day).
- **Fleet differs from Feature 04's 40-rider shared fleet**; this world is physically different
  (see design decisions), so Feature 06 numbers are not directly comparable to Feature 04's tables.
- **Assumptions are not field-calibrated**: opt-in rates, handover times and collection times are
  assumptions; desk closure is a single daily window.
- **In-memory only**: the code registry and replay cache are not persisted. There is no
  Alembic migration, because nothing is stored in the database yet.
