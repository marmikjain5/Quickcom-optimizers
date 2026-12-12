# Feature 02: Rolling-Origin Backtest Evaluation

**Measurement Scope**: MEASURED on seeded synthetic data (seed=42, 3600 customers, 120 SKUs, 5 dark stores, 120 days)
**Cutoff Dates Evaluated**: 2026-11-21, 2026-11-28, 2026-12-05, 2026-12-09
**Total Evaluated Customer-SKU Snapshots**: 103963 (57944 with observed subsequent purchase)

## 1. Next-Purchase Date Accuracy (Baseline vs Naive Global Median)

| Model | MAE (days) | Accuracy ±1 Day | Accuracy ±2 Days |
| --- | ---: | ---: | ---: |
| **Baseline (EWM + Median + Change-Point + Seasonality)** | **3.737** | **51.1%** | **61.9%** |
| Naive Reference (Global Median Interval) | 6.527 | 18.9% | 33.8% |

## 2. Calibration & Accuracy by Confidence Band

| Confidence Band | N (with next order) | MAE (days) | ±1 Day Acc | ±2 Day Acc | 48h Hit Rate When Flagged Due |
| --- | ---: | ---: | ---: | ---: | ---: |
| `high` | 49838 | 2.506 | 57.6% | 69.0% | 60.5% |
| `medium` | 6166 | 9.180 | 10.5% | 17.9% | 31.9% |
| `low` | 1940 | 18.052 | 12.5% | 20.1% | 5.6% |

## 3. Accuracy by Customer Archetype

| Archetype | N | MAE (days) | ±1 Day Acc | ±2 Day Acc |
| --- | ---: | ---: | ---: | ---: |
| `bachelor_small_household` | 5829 | 3.376 | 53.5% | 65.1% |
| `daily_milk_household` | 14813 | 2.542 | 60.6% | 72.0% |
| `impulse_snack_buyer` | 6184 | 7.700 | 18.3% | 29.3% |
| `large_family` | 8430 | 3.305 | 51.6% | 63.4% |
| `monthly_essentials_stocker` | 4781 | 7.602 | 29.3% | 42.2% |
| `occasional_low_activity` | 397 | 3.113 | 30.5% | 48.6% |
| `weekly_grocery_planner` | 17510 | 2.634 | 59.9% | 68.8% |

## 4. Short-Horizon Purchase Identification (24h & 48h)

| Model & Horizon | Precision | Recall | F1 Score |
| --- | ---: | ---: | ---: |
| Baseline (24h) | 0.4170 | 0.4895 | **0.4504** |
| ML Challenger (24h) | 0.6467 | 0.2583 | 0.3692 |
| Naive (24h) | 0.1400 | 0.0459 | 0.0691 |
| Baseline (48h) | 0.5655 | 0.6349 | **0.5982** |
| ML Challenger (48h) | 0.6710 | 0.5410 | 0.5990 |
| Naive (48h) | 0.2806 | 0.1045 | 0.1522 |

## 5. Dark-Store SKU Demand Forecast Error

| Horizon | WAPE | MAPE (Positive Actuals) | Total Predicted Units | Total Actual Units |
| --- | ---: | ---: | ---: | ---: |
| 24h | 36.5% | 58.4% | 15996.6 | 13729.0 |
| 48h | 22.4% | 43.8% | 27137.3 | 27560.0 |

## 6. ML Challenger Comparison (`HistGradientBoostingClassifier`, Strict Time-Based Split)

- **Trained**: True (Train samples: 11186, Validation samples: 7643)
- **Baseline 48h F1**: 0.6231 | **ML 48h F1**: 0.6406
- **Baseline 48h Brier**: 0.1471 | **ML 48h Brier**: 0.1200
- **Decision**: `ML challenger outperformed baseline on validation F1 and Brier score.` (ML active = `True`)

## 7. SIMULATED Metrics

None — every metric in Sections 1–6 is MEASURED directly from held-out rolling-origin backtests on the seeded synthetic database.
