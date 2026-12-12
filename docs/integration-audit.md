# Phase 13 Integration Audit Report (Features 02 & 04)

Audit completed on `feature/samarth` after hardening Features 02 and 04 onto a canonical shared configuration (`backend/app/shared_config.py`) and verifying combined end-to-end execution (`backend/app/combined_sim.py`).

| # | Audit Area | Status | Evidence & Notes |
|---|---|---|---|
| 1 | Fresh setup from scratch | **PASS** | Temporary clean DB verified `alembic upgrade head` (`a7f4cac0ee20`) -> `seed_feature02.py --seed 42 --days 30 --reset` -> `seed_feature04.py --seed 42 --reset` -> exit `0` (`FRESH_E2E_SEED_AUDIT_OK`). |
| 2 | Backend APIs (43 OpenAPI routes) | **PASS** | Enumerated all 43 FastAPI routes; verified valid, `404`, `409`, and `422` contracts (`test_feature02_api.py`, `test_feature04_api_concurrency.py`, ASGI checks). |
| 3 | DB schema, constraints & Alembic | **PASS** | Verified FKs, `CHECK` constraints, `dedupe_key`, partial unique indexes (`ix_f04_deliveries_active_order_uq`, `ix_f04_handover_active_order_uq`), and full `upgrade -> downgrade -> upgrade` round-trip (`TEMP_MIGRATION_CYCLE_OK`). Core tables untouched. |
| 4 | Frontend build, proxy & UI audit | **PARTIAL** | `npx tsc --noEmit` & `npm run build` pass (`0` errors). Static mock/hardcoded grep found `0` hits; Feature 02 UI & docs relabeled cleanly (`Full-Day Dispatch Loop (ms)`). Live proxy (`/operations`, `/api/network`, `/api/delivery-sim/live/*`) verified `200 OK`. **Visual screenshot gap**: Chrome remote debugging (`DevToolsActivePort` missing) and `playwright` unavailable; see [manual_qa_checklist.md](feature-04/manual_qa_checklist.md). |
| 5 | Feature 02 end-to-end | **PASS** | 14 Feature 02 tests pass; `run_scenarios_feature02.py --seed 100 --num-seeds 10` regenerated cleanly with `Full-Day Dispatch Loop (ms)` clarity. |
| 6 | Feature 04 end-to-end | **PASS** | Live disruption -> dedupe -> road-ETA evaluation -> hard safety gate -> atomic CAS handover -> customer ETA update -> audit trail verified; normal-day false-trigger & baseline rescue zombie defects fixed. |
| 7 | Cross-feature shared world & combined run | **PASS** | Unified `SHARED_CONFIG` (`backend/app/shared_config.py`: `SLA=10m`, `pick_pack=1.4m`, `speed_cap=25km/h`, `40/30` riders, unified INR cost model) consumed by both simulators. Combined flow (`backend/app/combined_sim.py`: Feature 02 stock/overflow outcomes -> Feature 04 delivery/recovery) benchmarked on held-out seeds `300–309` (see Section 2 below). |
| 8 | Edge cases & concurrency | **PASS** | Tested: no alt rider -> escalate; road ETA vs Euclidean trap; near-complete guard; max reassignments & cooldown; deadline passed (`breach_in_progress`); competing orders; 20 concurrent threads (1 winner, 19 rejected); mid-tx rollback; unavailable mid-handover abort; blocked/unreachable segments. |
| 9 | Other feature modules | **N/A** | Only Feature 02 (`app/predictions/`) and Feature 04 (`app/delivery/`) exist in `backend/app/`; Features 01, 03, 05, 06 are unimplemented team slots and could not be verified. |
| 10 | Complete tests & honest KPIs | **PASS** | Full pytest suite & frontend build pass after final edits; all PS failures plain-stated without parameter manipulation. |

---

## Combined End-to-End Run: Feature 02 + Feature 04 (`docs/combined_scenario_results.json`)

**MEASURED** on **held-out seeds `300–309`** (`SIMULATED` city operations using `SHARED_CONFIG`: `40` normal / `30` disruption 9h-shifted riders, 1,200-node `25 km/h` road network, and unified delivery + km + replenishment + holding + wastage + handover/rescue/SLA-penalty cost model):

| Scenario | Mode | Avg Deliv (m) | On-Time % | Stockout % | Cost/Order (INR) | Placement / Dispatch MAE (m) | Queue Wait Share % | Util % | Viol / Dup |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `normal` | `BASELINE` | 14.13 | 86.0% | 3.43% | 40.46 | 0.90 / 0.30 | 57.7% | 42.6% | 0 / 0 |
| `normal` | `STORE_PROACTIVE + REROUTE_ONLY` | 5.75 | 98.4% | 0.43% | 38.05 | 0.35 / 0.25 | 7.4% | 39.5% | 0 / 0 |
| `normal` | `FULL_SYSTEM` | 5.75 | 98.4% | 0.43% | 38.08 | 0.35 / 0.25 | 7.4% | 39.5% | 0 / 0 |
| `demand_surge` | `BASELINE` | 103.09 | 47.4% | 5.31% | 42.52 | 2.59 / 0.38 | 95.8% | 44.1% | 0 / 0 |
| `demand_surge` | `STORE_PROACTIVE + REROUTE_ONLY` | 89.75 | 52.5% | 2.20% | 41.12 | 1.92 / 0.37 | 95.3% | 42.7% | 0 / 0 |
| `demand_surge` | `FULL_SYSTEM` | 89.03 | 52.8% | 2.31% | 41.39 | 2.44 / 0.38 | 95.2% | 42.8% | 0 / 0 |
| `disruption` | `BASELINE` | 33.08 | 66.5% | 6.96% | 45.64 | 3.26 / 0.70 | 79.6% | 44.0% | 0 / 0 |
| `disruption` | `STORE_PROACTIVE + REROUTE_ONLY` | 10.88 | 86.5% | 2.46% | 41.91 | 1.21 / 0.57 | 42.3% | 41.9% | 0 / 0 |
| `disruption` | `FULL_SYSTEM` | 11.09 | 86.5% | 2.44% | 41.31 | 1.14 / 0.46 | 44.3% | 42.0% | 0 / 0 |
| `surge_and_disruption` | `BASELINE` | 124.36 | 37.7% | 9.35% | 45.61 | 7.42 / 0.97 | 96.2% | 45.0% | 0 / 0 |
| `surge_and_disruption` | `STORE_PROACTIVE + REROUTE_ONLY` | 102.25 | 45.6% | 4.00% | 42.97 | 3.39 / 0.94 | 95.5% | 42.9% | 0 / 0 |
| `surge_and_disruption` | `FULL_SYSTEM` | 102.54 | 46.0% | 4.08% | 43.11 | 3.43 / 0.59 | 95.7% | 43.5% | 0 / 0 |

### Combined PS Target Scorecard (`FULL_SYSTEM` vs `BASELINE`) & Feature Attribution

| Scenario | Δ Delivery Time | Δ On-Time (Rel) | Δ Cost / Order | PS Target (`>=15%` time or `>=20%` OT, `Cost <= Base`) | Attribution: Feature 02 vs Feature 04 |
|---|---:|---:|---:|:---:|---|
| `normal` | **-59.30%** | +14.44% | **-5.89%** | **PASS** | Driven by Feature 02 eliminating overflow transfer delays (`112 -> 14` reroutes). |
| `demand_surge` | -13.64% | +11.31% | **-2.65%** | **FAIL** | F02 cuts stockouts (`5.31% -> 2.31%`), F04 trims residual congestion (`-0.81%`); peak queue hits 95.2% share. |
| `disruption` | **-66.48%** | **+30.18%** | **-9.48%** | **PASS** | F02 eliminates overflow stalls (`223 -> 79`), F04 cuts broken-rider MAE (`0.70m -> 0.46m`) & extra `-1.42%` cost over proactive+reroute. |
| `surge_and_disruption` | **-17.55%** | **+22.02%** | **-5.47%** | **PASS** | F02 pre-stocking cuts overflow queue collapse; F04 trims disrupted dispatch MAE (`0.97m -> 0.59m`) & lifts on-time `+0.88%`. |
