# Feature 02: Predicting Customer Needs — Documentation & Judge Rerun Guide

## 1. Overview
Feature 02 learns each customer's repeat-purchase rhythm from historical delivered orders, predicts **when** they will need each SKU next (with confidence and human-readable explanations), triggers **opt-in reminders** (never auto-ordering), and rolls those purchase probabilities up into **24h and 48h dark-store demand forecasts** and pack-rounded replenishment recommendations.

See [INTEGRATION.md](INTEGRATION.md) for merging Feature 02 into a shared multi-feature platform, and [scenario_results.md](scenario_results.md) / [evaluation.md](evaluation.md) for full benchmark tables.

---

## 2. Architecture & Data Flow

```mermaid
flowchart LR
    O["Delivered Orders (<= as_of_date)"] --> FE["features.py (Same-day collapse, Intervals, Cohort Medians)"]
    FE --> SE["seasonality.py (Product Seasonal Multiplier)"]
    FE --> BL["baseline.py + confidence.py + lapse.py"]
    SE --> BL
    BL --> ML["ml_model.py (Time-Split HGB Challenger)"]
    ML --> PP[("purchase_predictions")]
    PP --> REM["reminders.py -> reminders & reminder_preferences"]
    REM --> CART["POST /api/cart/add-predicted (confirmed=true -> cart_items only)"]
    PP --> FC["inventory_forecast.py -> inventory_forecasts (24h/48h)"]
    INV[("inventory (on_hand, reserved, incoming, safety_stock)")] --> FC
    FC --> SIM["simulator.py (Baseline ROP vs Store Proactive vs Predictive)"]
    SW["app/sim_world.py (Causal sim_day orders from customers + ground truth)"] --> SIM
    PP --> API["FastAPI Router (/api/...)"]
    FC --> API
    REM --> API
    SIM --> API
    API --> UI["React + Vite + Recharts Dashboard (/predictions & /predictions/reminders)"]
```

---

## 3. Core Algorithms & Formulas

### 3.1 Robust Interval Estimation (`baseline.py`)
1. **Cancelled Order Exclusion & Same-Day Collapse**: Only `status == "delivered"` orders with `ordered_at <= as_of_date` are read. Same-day repeat lines for `(customer_id, product_id)` are summed into one purchase event.
2. **Outlier Filtering**: For `N >= 4` intervals, remove extreme gaps via Modified Z-score (`|x - median| / (1.4826 * MAD) > 3.0`, with `1.5 * IQR` fallback when `MAD == 0`).
3. **EWM + Median Blend**: Exponentially weighted mean with half-life `3.0` purchases blended `65% EWM + 35% median`.
4. **Change-Point Adaptation**: If the last 3 intervals differ from prior intervals by `>= 30%`, weight recent EWM at `85%` + long-run median at `15%`.
5. **Seasonality Adjustment**: Divide estimated interval by product-level seasonal index (`clamped [0.55, 1.80]`), derived from aggregate SKU weekly velocity variance.
6. **Conditional Horizon Probability**: Using Normal CDF centered at `mu = adj_interval`, `sigma = max(0.5, std)`:
   $$P(t_0 < T \le t_0 + h \mid T > t_0) = \frac{\Phi(t_0 + h + 0.25) - \Phi(\max(0, t_0 - 0.25))}{\max(0.02, 1 - \Phi(\max(0, t_0 - 0.25)))}$$

### 3.2 Transparent Confidence Formula (`confidence.py`)
$$\text{confidence} = 0.30 \cdot \text{history\_depth} + 0.30 \cdot \text{consistency} + 0.25 \cdot \text{recency} + 0.15 \cdot \text{stability}$$
- Labels: `high` ($\ge 0.70$), `medium` ($0.40 - 0.70$), `low` ($< 0.40$).
- `0–1 purchases`: Store-category cohort median fallback, `status = "insufficient_data"`, confidence capped at `0.20`, reminders suppressed.
- `2 purchases`: Single interval fallback, confidence capped at `0.35`, reminders suppressed.
- **Lapsed**: `days_since_last > max(2.5 * interval, interval + max(3.0, 2.5 * std))` -> `status = "lapsed"`, `prob_24h = prob_48h = 0`, reminders & demand suppressed.

### 3.3 Dark-Store Demand & Replenishment (`inventory_forecast.py`)
- $\text{Predicted Demand}_h = \sum_{c \in \text{store}} P_h(c, s) \cdot q_{c,s} + 0.25 \cdot \text{trailing\_unpredicted\_daily} \cdot \frac{h}{24}$
- $\text{Net Position} = \text{on\_hand} - \text{reserved} + \text{incoming}_{\le h} - \text{expected\_wastage}$
- $\text{Projected Shortage} = \max(0, \text{Predicted Demand} + \text{safety\_stock} - \text{Net Position})$
- $\text{Recommended Replenishment} = \lceil \text{Projected Shortage} / \text{pack\_size} \rceil \times \text{pack\_size}$ (`status = "recommended"`).

---

## 4. Phase 12 Simulator Fairness, Controls & Why Improvement Occurs

### 4.1 Volume Consistency & Timing Fairness
- **Order Definition**: One consolidated customer basket per active day (`normal`/`disruption`), matching `seed_feature02.py`. Historical mean across 120 days is `1,852.0` placed orders/day (`1,723.5` delivered/day); `sim_day` (`as_of_date + 1`) averages `2,106.1` orders on `normal`/`disruption` (higher by ~13.7% because the ~10% new customers who began in days `102–114` are all active by day `121`) and `3,191.2` orders on `demand_surge` (`+60%` 2-hour evening peak).
- **Timing Parity**: Both `store_level_proactive` and `predictive` place batch orders at `t = -120 min` (`05:00 AM`) using ONLY data `<= as_of_date`, and wait the **identical** supplier lead time as `baseline` (`180 min` normal -> `+60 min` arrival; `360 min` under disruption -> `+240 min` arrival, delayed by the disruption).

### 4.2 Shared Config, Remaining Differences & Cost Parity (`backend/app/shared_config.py`)
Both `app/predictions/simulator.py` and Feature 04 (`app/delivery/config.py`) import `SHARED_CONFIG` from `backend/app/shared_config.py` for canonical SLA (`10.0 min`), pick/pack (`1.4 min`), lead times (`180 / 360 min`), and unified INR cost constants. Remaining deliberate difference between standalone runners:
- **Standalone Feature 02 Simulator (`app/predictions/simulator.py`)**: Models `70` normal / `50` disruption unshifted constant-availability riders (`14` / `10` per store) with Haversine `24 km/h` travel so inventory stockout replenishment effects remain isolated from road-network shift saturation. Full-day `dispatch_loop_ms` (`5.6–8.3 ms`) is labeled **Full-Day Dispatch Loop (ms)** (timing all 2,100–3,200 daily orders, NOT per-order dispatch latency); **550-Order Forecast Lookup** (`1.57–1.73 ms`) measures DB forecast lookup speed separately.
- **Combined World Runner (`app/combined_sim.py`)**: Feeds Feature 02 per-order store/stockout outcomes into Feature 04's canonical `40` normal / `30` shortage 9h-shifted fleet on the 1,200-node road network (`25 km/h` cap). See [docs/integration-audit.md](../integration-audit.md) for measured combined results.

| Cost Component | Parameter | Applied To |
| --- | --- | --- |
| Base Delivery Fee | `₹20.00` / fulfilled order | `baseline`, `store_level_proactive`, `predictive` |
| Rider Travel Cost | `₹5.00` / km (primary + overflow) | `baseline`, `store_level_proactive`, `predictive` |
| Reroute / Split Handling | `₹12.00` / rerouted order | `baseline`, `store_level_proactive`, `predictive` |
| Replenishment Drop Fee | `₹24.00` / replenishment batch | `baseline`, `store_level_proactive`, `predictive` |
| Daily Holding Cost | `0.80%` / day on avg wholesale stock | `baseline`, `store_level_proactive`, `predictive` |
| Perishable Wastage Cost | `0.72 * price_inr` per spoiled unit (`<= 4d`) | `baseline`, `store_level_proactive`, `predictive` |

### 4.3 Why the Improvement Occurs (`Baseline` vs `Store Proactive` vs `Predictive`)
Evaluated on **held-out seeds `100..109`** across all 3 modes:
1. **Proactive Timing Dominates Store-Level Operational Gains**: Ordering at `05:00 AM` (`t = -120m`) instead of waiting for intra-day ROP breaches eliminates most supplier lead-time stockouts. `store_level_proactive` (trailing store-SKU avg × day-of-week) and `predictive` both reduce stockouts by `56–87%`, cut average delivery time by `8.5–24.3%`, lower cost/order by `2.4–5.5%`, and reduce perishable wastage vs reactive `baseline`.
2. **Customer-Level Prediction vs Store-Level Proactive**: Across stationary independent cycles averaged over ~720 customers/store, aggregate SKU demand is smooth enough that `predictive` and `store_level_proactive` perform within `±0.25%` delivery time and `±0.3%` cost/order of each other (`predictive` trims stockouts slightly in `normal`/`disruption`, while trailing 14d store averages slightly edge out `predictive`'s `0.25` unpredicted-order dampening during an unannounced `demand_surge`). Customer-level modeling's distinct contribution is powering **personalized opt-in reminders** (`MAE 3.74d` vs `6.53d` naive), **lapse suppression**, and **cohort-level cold-start fallbacks** that store-level averages cannot provide.
3. **PS Targets (Held-Out Seeds 100–109)**:
   - `demand_surge`: **10/10 PASS** (`-24.03%` delivery time, `-3.14%` cost/order)
   - `surge_and_disruption`: **10/10 PASS** (`-24.26%` delivery time, `-5.25%` cost/order)
   - `disruption`: **5/10 PASS (FAIL majority)** (`-15.06% ± 3.55%` delivery time sits right on the `-15%` threshold; `-3.76%` cost/order)
   - `normal`: **0/10 FAIL** (Baseline already hits `94.5%` SLA at `5.29m`, leaving insufficient headroom for `-15%` or `+20%`)

---

## 5. Judge Rerun (Exact Reproducible Commands)

Run from repository root (`Quickcom-optimizers/`):

```powershell
# 1. Fresh DB -> Migrate -> Deterministic Seed (seed=42, 120 days, 3600 customers)
cd backend
Remove-Item -Force hyperspeed.db -ErrorAction SilentlyContinue
python -m alembic upgrade head
python scripts/seed_feature02.py --seed 42 --days 120 --customers 3600 --reset

# 2. Run Full Automated Test Suite (14 tests)
python -m pytest -v

# 3. Run Rolling-Origin Backtest Evaluation -> docs/feature-02/evaluation.md & .json
python scripts/evaluate_feature02.py --seed 42 --days 120

# 4. Generate Predictions, Reminders, and 24h/48h Dark-Store Forecasts in DB
python -c "from app.core.database import SessionLocal; from app.predictions.service import PredictionService; from app.predictions.reminders import ReminderService; from app.predictions.inventory_forecast import InventoryForecastService; db=SessionLocal(); print(PredictionService.generate(db)); print(ReminderService.generate(db)); print(InventoryForecastService.generate(db)); db.close()"

# 5. Run Held-Out Multi-Seed Simulator (seeds 100..109, all 3 modes & 4 scenarios)
python scripts/run_scenarios_feature02.py --seed 100 --num-seeds 10 --scenario all --mode all
```

### Start Live Backend & Frontend
```powershell
# Terminal 1 (from backend/)
python -m uvicorn app.main:app --reload --port 8000

# Terminal 2 (from frontend/)
npm install
npm run dev -- --port 5173
```
Open `http://127.0.0.1:5173/predictions` and `http://127.0.0.1:5173/predictions/reminders`.

---

## 6. `.gitignore` & Ignored Artifacts Verification
- Root `.gitignore` excludes `node_modules/`, `dist/`, `.env`.
- `backend/.gitignore` excludes `*.db`, `*.sqlite`, `*.sqlite3`, `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `.venv/`, `.env`.
- Confirmed ignored artifacts present on disk (none tracked by git): `backend/hyperspeed.db`, `backend/.pytest_cache/`, `backend/**/__pycache__/`, `frontend/dist/`, `frontend/node_modules/`. No `.venv/` directory exists in the workspace.
