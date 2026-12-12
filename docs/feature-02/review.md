# Feature 02: Self-Review Report

**Branch**: `feature/samarth`  
**Audit Method**: `git status -uall`, `git status --ignored -s`, `git diff --stat`, AST/regex static audits, `pytest -v` (14 tests), rolling-origin backtest (`evaluate_feature02.py` on 3,600 customers), 3-mode held-out simulator (`run_scenarios_feature02.py` on seeds `100..109`), TypeScript/Vite build, and live HTTP probes.

---

## 1. Spec & Audit Checklist

| Requirement | Status | Evidence / File Path |
| --- | --- | --- |
| **1. Repo Check** (explicitly document empty starter repo) | **PASS** | `docs/feature-02/recon.md` Section 1 confirms empty starter repo (`README.md`, `.gitignore` only; no existing backend/frontend/simulator). |
| **2. Scale, Volume Parity & Causality** (3,600+ customers, sim_day from real customers, zero ground-truth/sim-day leakage) | **PASS** | `seed_feature02.py` (3,600 customers, 222,241 orders, 1,852.0 placed/day historical mean); `app/sim_world.py` draws `sim_day` (`~2,106` normal orders/day as all 3,600 customers are active by day 121); `test_anti_leakage...` + `test_predictive_mode_does_not_access_ground_truth_or_sim_day_orders`. |
| **3. Timing Fairness & Stronger Control** (`store_level_proactive`, identical lead times, disruption delays proactive arrivals) | **PASS** | `app/predictions/simulator.py`: `store_level_proactive` & `predictive` order at `t = -120m` (`05:00 AM`) with identical `180m` normal / `360m` disruption lead time (`+240m` arrival under disruption). |
| **4. KPI Definitions & Cost Parity** (all-order SLA, absolute KPIs, identical cost params across all modes) | **PASS** | `on_time_sla_rate` divides by `total_orders` (cancelled = not on-time); `RESTOCK_DROP_FEE_INR = ₹24` and all delivery/holding/wastage rates apply identically across all 3 modes. |
| **5. Surge Visibility** (surge/disruption flags never reach PredictionService or InventoryForecastService) | **PASS** | Verified in code & `test_surge_and_disruption_flags_never_reach_prediction_or_forecast_services`. |
| **6. Held-Out Seeds (100–109) & Honest PS Reporting** | **PASS** | `docs/feature-02/scenario_results.md` & `.json` report mean, std, min, max across seeds `100..109`; `demand_surge` and `surge_and_disruption` PASS (`10/10`), `disruption` (`5/10` FAIL majority), `normal` (`0/10` FAIL). |
| **7. Latency Wording** (separate batch gen, 550-order forecast lookup, dispatch loop) | **PASS** | Reports batch gen (`1,164.84 ms`), 550-order lookup (`2.62–2.74 ms`), and simulated dispatch loop (`10.0–14.0 ms`) separately. |
| **8. Integration Docs & .gitignore Audit** | **PASS** | `docs/feature-02/INTEGRATION.md` written; `.gitignore` + `backend/.gitignore` exclude `*.db`, `node_modules`, `__pycache__`, `.venv`, `.pytest_cache`, `dist`. |
| **9. Hard Rules (no git writes, no hardcoded charts, no auto-order, no real stock mutation)** | **PASS** | `git diff --stat` empty; static grep 0 hardcoded chart mocks; `add_predicted_to_cart` requires `confirmed=true` and creates 0 `Order` rows; simulator non-mutating. |

---

## 2. Known Limitations
1. **Proactive Timing vs Customer-Level Prediction**: On stationary independent customer cycles across 720 customers/store, `store_level_proactive` and `predictive` achieve nearly identical store-level operational KPIs (`±0.25%` delivery time), showing that pre-opening timing drives most of the store-level gain while customer-level prediction uniquely powers personalized opt-in reminders (`MAE 3.74d` vs `6.53d` naive) and lapse detection.
2. **Browser Screenshot Verification**: Automated Chrome DevTools screenshot capture (`DevToolsActivePort`) was unavailable on the host browser; `tsc -b && vite build` and live FastAPI/Vite HTTP serving were verified directly.
3. **ML 24h Recall Trade-off**: `HistGradientBoostingClassifier` clears the activation gate on 48h F1 (`0.6406` vs `0.6231`) and Brier (`0.1200` vs `0.1471`), while Baseline retains higher 24h F1 (`0.4504` vs `0.3692` at fixed `0.40` threshold).
