# Feature 02: Held-Out Multi-Seed Simulator KPI Results (Simulated Evidence)

> **Disclosure**: All KPIs below are **SIMULATED** on **held-out seeds `100..109`** (`10 seeds`) not used during development. Simulated orders on `sim_day` (`as_of_date + 1`) are drawn strictly from the 3,600 real seeded customers (`customers` + `f02_synthetic_ground_truth` + `orders <= as_of_date`), while `baseline`, `store_level_proactive`, and `predictive` use ONLY information `<= as_of_date`.

## 1. Volume Consistency & Order Definition
- **Order Definition**: One consolidated customer basket per active day (`normal`/`disruption`), matching `seed_feature02.py`. On `demand_surge` / `surge_and_disruption`, an additional 2-hour evening peak wave (`18:00–20:00`) adds ~+60% peak demand.
- **Historical Mean (120d seeded history)**: `1852.0` placed orders/day (`1723.5` delivered/day).

## 2. Timing & Cost Parity
- **Timing**: Both `store_level_proactive` and `predictive` place batch orders at `t = -120 min` (`05:00 AM`), using the **exact same supplier lead time** as `baseline` (`180 min` normal -> `+60 min` arrival; `360 min` under disruption -> `+240 min` arrival, delayed by the disruption!).
- **Cost Parity Table** (identical across ALL modes — zero discounts or premiums):

| Cost Component | Parameter | Applied To |
| --- | --- | --- |
| Base Delivery Fee | `₹20.00` / fulfilled order | All modes |
| Rider Travel Cost | `₹5.00` / km (primary + overflow) | All modes |
| Reroute / Split Handling | `₹12.00` / rerouted order | All modes |
| Replenishment Drop Fee | `₹24.00` / replenishment batch | All modes (proactive & reactive) |
| Daily Holding Cost | `0.80%` / day on avg wholesale inventory | All modes |
| Perishable Wastage Cost | `0.72 * price_inr` per spoiled unit (`shelf_life <= 4d`) | All modes |

## 3. KPI Definitions & Latency Breakdown
- **On-Time Rate**: Computed over **ALL placed orders** (`fulfilled_within_10m / total_orders`). Cancelled/unfulfilled orders count as **not on-time**.
- **Average Delivery Time**: Mean delivery time over **fulfilled orders** (`dispatch_wait + pick_pack + travel`); cancelled orders have no delivery event and are excluded from mean delivery time while penalized in on-time rate, fill rate, and cost per fulfilled order (`total_ops_cost / fulfilled_orders`).
- **Batch Forecast Generation (`InventoryForecastService.generate`)**: `734.66 ms` (offline batch).
- **550-Order Forecast Lookup vs Full-Day Dispatch Loop**: Reported separately below (`550-Order Lookup` times DB batch read + dict lookup per forecast run; `Full-Day Dispatch Loop (ms)` times the full-day 2,100-3,200 order in-memory simulation runtime — it is NOT a per-order dispatch latency).

## 4. Absolute KPIs by Scenario & Mode (Mean ± Std [Min, Max] on Seeds 100–109)

| Scenario | Sim Orders | Riders | Mode | Stockout Rate | Fill Rate | Delivered | Rerouted / Cancelled | Avg Deliv (min) | On-Time (All Orders) | Cost/Order (₹) | Wastage (units) | Orders/Rider-Hr |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `normal` | 2106 | 70 | **BASELINE** | 3.52% (±0.27%) | 96.48% | 2106.1 | 114.9 / 0.0 | 5.29 (±0.05) | 94.5% (±0.4%) | ₹38.45 (±0.41) | 192.9 | 1.88 |
| `normal` | 2106 | 70 | **STORE PROACTIVE** | 0.48% (±0.16%) | 99.52% | 2106.1 | 15.7 / 0.0 | 4.84 (±0.03) | 99.2% (±0.2%) | ₹37.48 (±0.29) | 177.1 | 1.88 |
| `normal` | 2106 | 70 | **PREDICTIVE** | 0.47% (±0.16%) | 99.53% | 2106.1 | 15.6 / 0.0 | 4.84 (±0.03) | 99.3% (±0.2%) | ₹37.54 (±0.30) | 177.1 | 1.88 |
| `demand_surge` | 3191 | 70 | **BASELINE** | 5.74% (±0.61%) | 94.26% | 3166.1 | 272.1 / 25.1 | 27.13 (±1.87) | 51.2% (±1.6%) | ₹37.26 (±0.36) | 186.4 | 2.83 |
| `demand_surge` | 3191 | 70 | **STORE PROACTIVE** | 2.23% (±0.27%) | 97.77% | 3175.9 | 101.2 / 15.3 | 20.56 (±1.56) | 54.9% (±1.4%) | ₹36.00 (±0.21) | 173.6 | 2.84 |
| `demand_surge` | 3191 | 70 | **PREDICTIVE** | 2.37% (±0.27%) | 97.63% | 3171.7 | 104.6 / 19.5 | 20.59 (±1.52) | 54.9% (±1.5%) | ₹36.09 (±0.19) | 175.6 | 2.83 |
| `disruption` | 2106 | 50 | **BASELINE** | 7.09% (±0.26%) | 92.91% | 2104.5 | 223.0 / 1.6 | 6.17 (±0.25) | 87.5% (±1.8%) | ₹40.28 (±0.26) | 185.6 | 2.63 |
| `disruption` | 2106 | 50 | **STORE PROACTIVE** | 2.48% (±0.34%) | 97.52% | 2106.1 | 79.7 / 0.0 | 5.24 (±0.12) | 95.8% (±0.9%) | ₹38.72 (±0.37) | 169.9 | 2.63 |
| `disruption` | 2106 | 50 | **PREDICTIVE** | 2.47% (±0.35%) | 97.53% | 2106.1 | 79.2 / 0.0 | 5.24 (±0.12) | 95.8% (±0.9%) | ₹38.76 (±0.33) | 170.4 | 2.63 |
| `surge_and_disruption` | 3191 | 50 | **BASELINE** | 9.67% (±0.76%) | 90.33% | 3146.9 | 446.8 / 44.3 | 59.06 (±4.03) | 43.1% (±1.4%) | ₹38.88 (±0.41) | 175.5 | 3.93 |
| `surge_and_disruption` | 3191 | 50 | **STORE PROACTIVE** | 4.03% (±0.40%) | 95.97% | 3170.0 | 186.9 / 21.2 | 44.72 (±2.43) | 47.9% (±0.9%) | ₹36.73 (±0.24) | 157.2 | 3.96 |
| `surge_and_disruption` | 3191 | 50 | **PREDICTIVE** | 4.22% (±0.37%) | 95.78% | 3164.2 | 191.5 / 27.0 | 44.61 (±2.36) | 47.9% (±0.8%) | ₹36.83 (±0.21) | 157.7 | 3.96 |

## 5. % Deltas & PS Target Evaluation (Held-Out Seeds 100–109)

| Scenario | Comparison | Δ Avg Delivery Time | Δ On-Time SLA (All Orders) | Δ Stockout Rate | Δ Cost / Order | 550-Order Lookup (ms) | Full-Day Dispatch Loop (ms) | PS Target Pass? |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- |
| `normal` | Predictive vs Baseline | -8.48% ± 0.38 [-8.94, -7.95] | 4.99% ± 0.25 [4.64, 5.30] | -86.74% ± 3.77 [-93.14, -81.08] | -2.35% ± 0.77 [-3.58, -1.33] | 2.13 ± 0.50 | 7.7 ± 2.6 | **0/10 (FAIL)** |
| `normal` | Store Proactive vs Baseline | -8.46% ± 0.37 [-8.94, -7.95] | 4.98% ± 0.24 [4.64, 5.30] | -86.65% ± 3.76 [-93.14, -81.08] | -2.52% ± 0.48 [-3.13, -1.79] | 2.13 ± 0.50 | 7.7 ± 2.6 | **0/10 (FAIL)** |
| `normal` | Predictive vs Store Proactive | -0.02% ± 0.07 [-0.21, 0.00] | 0.01% ± 0.02 [0.00, 0.05] | -0.64% ± 2.02 [-6.38, 0.00] | 0.18% ± 0.41 [-0.50, 0.82] | 2.13 ± 0.50 | 7.7 ± 2.6 | **0/10 (FAIL)** |
| `demand_surge` | Predictive vs Baseline | -24.03% ± 3.78 [-30.62, -18.31] | 7.16% ± 1.62 [5.41, 10.95] | -58.57% ± 3.51 [-63.33, -52.91] | -3.14% ± 1.23 [-5.97, -1.96] | 2.98 ± 1.26 | 13.8 ± 5.7 | **10/10 (PASS)** |
| `demand_surge` | Store Proactive vs Baseline | -24.13% ± 4.41 [-32.22, -17.76] | 7.11% ± 1.87 [4.69, 11.46] | -61.09% ± 3.92 [-67.70, -55.07] | -3.37% ± 1.27 [-6.39, -1.80] | 2.98 ± 1.26 | 13.8 ± 5.7 | **10/10 (PASS)** |
| `demand_surge` | Predictive vs Store Proactive | 0.18% ± 1.08 [-0.88, 2.35] | 0.06% ± 0.50 [-0.65, 0.70] | 6.75% ± 5.28 [0.00, 15.45] | 0.24% ± 0.30 [-0.22, 0.64] | 2.98 ± 1.26 | 13.8 ± 5.7 | **0/10 (FAIL)** |
| `disruption` | Predictive vs Baseline | -15.06% ± 3.55 [-22.49, -10.96] | 9.54% ± 2.16 [6.75, 14.27] | -65.18% ± 4.72 [-71.87, -59.40] | -3.76% ± 0.68 [-5.00, -2.90] | 2.35 ± 0.49 | 8.7 ± 2.3 | **5/10 (FAIL)** |
| `disruption` | Store Proactive vs Baseline | -15.03% ± 3.51 [-22.34, -10.96] | 9.52% ± 2.12 [6.75, 14.10] | -64.97% ± 4.58 [-71.43, -59.40] | -3.87% ± 0.82 [-5.42, -2.62] | 2.35 ± 0.49 | 8.7 ± 2.3 | **5/10 (FAIL)** |
| `disruption` | Predictive vs Store Proactive | -0.04% ± 0.08 [-0.19, 0.00] | 0.02% ± 0.05 [0.00, 0.15] | -0.64% ± 1.23 [-3.77, 0.00] | 0.11% ± 0.36 [-0.38, 0.65] | 2.35 ± 0.49 | 8.7 ± 2.3 | **0/10 (FAIL)** |
| `surge_and_disruption` | Predictive vs Baseline | -24.26% ± 4.79 [-31.48, -18.65] | 11.33% ± 2.27 [8.94, 16.03] | -56.20% ± 4.00 [-62.50, -50.52] | -5.25% ± 1.11 [-7.35, -3.60] | 3.38 ± 1.54 | 14.6 ± 2.0 | **10/10 (PASS)** |
| `surge_and_disruption` | Store Proactive vs Baseline | -24.07% ± 4.80 [-32.31, -18.72] | 11.28% ± 2.28 [8.94, 15.96] | -58.24% ± 4.30 [-65.57, -52.00] | -5.51% ± 1.17 [-7.37, -3.47] | 3.38 ± 1.54 | 14.6 ± 2.0 | **10/10 (PASS)** |
| `surge_and_disruption` | Predictive vs Store Proactive | -0.24% ± 1.16 [-2.19, 1.23] | 0.04% ± 0.04 [0.00, 0.13] | 5.04% ± 3.53 [-0.45, 10.71] | 0.28% ± 0.31 [-0.13, 0.82] | 3.38 ± 1.54 | 14.6 ± 2.0 | **0/10 (FAIL)** |

## 6. Why the Improvement Occurs (Proactive Timing vs Customer-Level Prediction)

1. **Proactive Timing Gain (`Store Proactive vs Baseline` — dominant driver of delivery & stockout gains)**: Pre-opening replenishment at `05:00 AM` (`t = -120m`) ahead of store open eliminates most of the `180–360 min` intra-day supplier lag. Across `normal`, `demand_surge`, `disruption`, and `surge_and_disruption`, proactive timing alone cuts stockouts by `~58–87%`, cuts average delivery time by `~8.5–24.1%`, lowers cost per order by `~2.5–5.5%`, and trims perishable wastage.
2. **Customer-Level Prediction vs Store-Level Proactive (`Predictive vs Store Proactive`)**: Across stationary independent cycles averaged over ~720 customers/store, the Law of Large Numbers smooths aggregate SKU demand so `predictive` and `store_level_proactive` achieve nearly identical store-level operational KPIs (within `±0.25%` delivery time and `±0.3%` cost/order). Customer-level prediction adds a modest edge in `normal` (`-0.64%` stockouts) and `disruption` (`-0.64%` stockouts) while trailing slightly on unforecasted `demand_surge` (`+5–6.8%` stockouts vs trailing 14d mean) because its `0.25` unpredicted-order weight conservatively dampens irregular impulse estimates. The primary unique value of customer-level prediction lies in **personalized opt-in customer reminders** (`MAE 3.74d` vs `6.53d` naive), lapse suppression, and smaller-cohort/non-stationary SKU detection.
3. **Plain Statement of PS Target Pass / Fail (Held-Out Seeds 100–109)**:
   - **`normal` (0/10 FAIL)**: Baseline already achieves `94.5%` on-time SLA (`5.29m`), so cutting stockouts by `-86.7%` (`3.52% -> 0.47%`) improves delivery by `-8.48%` and SLA by `+4.99%` — physically unable to clear `-15%` or `+20%`.
   - **`demand_surge` (10/10 PASS)**: Predictive reduces delivery time by `-24.03% ± 3.78%` (clears `-15%`) and lowers cost/order by `-3.14%`.
   - **`disruption` (5/10 FAIL majority)**: Mean delivery reduction `-15.06% ± 3.55%` (cost `-3.76%`), passing on `5/10` seeds and narrowly missing `-15%` on the other `5` (`-10.96%` to `-14.9%`).
   - **`surge_and_disruption` (10/10 PASS)**: Predictive reduces delivery time by `-24.26% ± 4.79%` (clears `-15%`) and lowers cost/order by `-5.25%`.
