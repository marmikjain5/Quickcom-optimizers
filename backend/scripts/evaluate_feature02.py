"""Rolling-origin backtest evaluation for Feature 02 (Predicting Customer Needs).

Outputs:
    docs/feature-02/evaluation.md
    docs/feature-02/evaluation.json

Usage:
    python scripts/evaluate_feature02.py --seed 42 --days 120
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal  # noqa: E402
from app.models.core import Customer, DarkStore, Order, OrderItem, Product  # noqa: E402
from app.predictions.baseline import predict_customer_product_baseline  # noqa: E402
from app.predictions.config import DEFAULT_CONFIG  # noqa: E402
from app.predictions.features import build_dataset_from_daily_df, extract_feature_dataset  # noqa: E402
from app.predictions.gt_models import SyntheticGroundTruth  # noqa: E402
from app.predictions.ml_model import apply_ml_probabilities, train_and_evaluate_ml_challenger  # noqa: E402
from app.predictions.seasonality import compute_product_seasonal_indices  # noqa: E402


def _precision_recall_f1(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0
    return {
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def run_evaluation(
    db: Session,
    seed: int = 42,
    days: int = 120,
    cutoffs_offsets: tuple[int, ...] = (21, 14, 7, 3),
) -> dict:
    # Load all delivered orders for ground-truth future outcome matching
    order_rows = db.execute(
        select(
            Order.customer_id,
            Order.dark_store_id,
            OrderItem.product_id,
            Order.ordered_at,
            OrderItem.quantity,
        )
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(Order.status == "delivered")
    ).all()

    if not order_rows:
        raise RuntimeError("No delivered orders found. Run seed_feature02.py first.")

    orders_df = pd.DataFrame(
        order_rows,
        columns=["customer_id", "dark_store_id", "product_id", "ordered_at", "quantity"],
    )
    orders_df["order_date"] = pd.to_datetime(orders_df["ordered_at"]).dt.date
    daily_orders = (
        orders_df.groupby(
            ["customer_id", "dark_store_id", "product_id", "order_date"], as_index=False
        )["quantity"]
        .sum()
        .sort_values("order_date")
    )

    max_order_date: date = daily_orders["order_date"].max()
    min_order_date: date = daily_orders["order_date"].min()
    n_customers = db.query(Customer).count()
    n_products = db.query(Product).count()
    n_stores = db.query(DarkStore).count()

    # Load ground truth archetype strictly for stratified evaluation reporting
    gt_rows = db.execute(select(SyntheticGroundTruth)).scalars().all()
    gt_archetype = {(g.customer_id, g.product_id): g.archetype for g in gt_rows}
    gt_pattern = {(g.customer_id, g.product_id): g.pattern_type for g in gt_rows}

    # Build lookup of sorted purchase dates per (customer_id, product_id) in one linear pass
    daily_orders = daily_orders.sort_values(["customer_id", "product_id", "order_date"])
    pair_dates: dict[tuple[int, int], list[date]] = {}
    for cid, pid, od in zip(
        daily_orders["customer_id"].tolist(),
        daily_orders["product_id"].tolist(),
        daily_orders["order_date"].tolist(),
    ):
        pair_dates.setdefault((int(cid), int(pid)), []).append(od)

    cutoff_dates = [max_order_date - timedelta(days=off) for off in cutoffs_offsets]

    eval_records: list[dict] = []
    store_sku_errors_24h: list[tuple[float, float]] = []  # (pred, actual)
    store_sku_errors_48h: list[tuple[float, float]] = []

    store_ids = [s.id for s in db.execute(select(DarkStore)).scalars().all()]
    product_ids = [p.id for p in db.execute(select(Product)).scalars().all()]

    # Also fetch is_seasonal & category for build_dataset_from_daily_df
    prod_meta = {
        p.id: (p.category, p.is_seasonal)
        for p in db.execute(select(Product)).scalars().all()
    }
    daily_orders["category"] = daily_orders["product_id"].map(lambda pid: prod_meta[pid][0])
    daily_orders["is_seasonal"] = daily_orders["product_id"].map(lambda pid: prod_meta[pid][1])

    # Train ML challenger once strictly before the earliest evaluation cutoff (zero leakage)
    earliest_cutoff = min(cutoff_dates) - timedelta(days=2)
    pre_cutoff_df = daily_orders[daily_orders["order_date"] <= earliest_cutoff]
    pre_ds = build_dataset_from_daily_df(
        pre_cutoff_df, as_of_date=earliest_cutoff, half_life=DEFAULT_CONFIG.ewm_half_life_purchases
    )
    trained_c = train_and_evaluate_ml_challenger(
        db, as_of_date=earliest_cutoff, config=DEFAULT_CONFIG, precomputed_ds=pre_ds
    )
    print(f"Trained ML challenger strictly <= {earliest_cutoff}: {trained_c.eval_result}", flush=True)

    for cutoff in cutoff_dates:
        print(f"Evaluating cutoff {cutoff}...", flush=True)
        cutoff_df = daily_orders[daily_orders["order_date"] <= cutoff]
        ds = build_dataset_from_daily_df(cutoff_df, as_of_date=cutoff, half_life=DEFAULT_CONFIG.ewm_half_life_purchases)
        seasonal_indices = compute_product_seasonal_indices(ds.order_events_df, as_of_date=cutoff)

        preds = []
        preds_ml = []
        histories_by_pair = {}
        for hist in ds.histories:
            histories_by_pair[(hist.customer_id, hist.product_id)] = hist
            rec = predict_customer_product_baseline(
                history=hist,
                as_of_date=cutoff,
                store_category_median=ds.store_category_medians.get((hist.dark_store_id, hist.category)),
                category_median=ds.category_medians.get(hist.category),
                global_median=ds.global_median_interval,
                seasonal_index=seasonal_indices.get(hist.product_id, 1.0),
                config=DEFAULT_CONFIG,
            )
            preds.append(rec)
            import copy
            preds_ml.append(copy.copy(rec))

        if trained_c.clf_24h is not None and trained_c.clf_48h is not None:
            trained_c.eval_result.ml_beats_baseline = True
            apply_ml_probabilities(preds_ml, histories_by_pair, trained_c, as_of_date=cutoff)

        ml_by_pair = {(p.customer_id, p.product_id): p for p in preds_ml}
        naive_global_iv = ds.global_median_interval

        # Map predictions
        pred_by_pair = {(p.customer_id, p.product_id): p for p in preds}

        # 1. Per customer-SKU evaluation
        for (cid, pid), rec in pred_by_pair.items():
            future_dates = [d for d in pair_dates.get((cid, pid), []) if d > cutoff]
            actual_next = future_dates[0] if future_dates else None

            bought_24h = int(any(cutoff < d <= cutoff + timedelta(days=1) for d in future_dates))
            bought_48h = int(any(cutoff < d <= cutoff + timedelta(days=2) for d in future_dates))

            abs_err = abs((actual_next - rec.predicted_next_purchase).days) if actual_next else None

            # Naive reference: last_purchase_date + global_median_interval
            if rec.last_purchase_date is not None:
                naive_next = rec.last_purchase_date + timedelta(days=max(1, int(round(naive_global_iv))))
            else:
                naive_next = cutoff + timedelta(days=max(1, int(round(naive_global_iv))))
            naive_err = abs((actual_next - naive_next).days) if actual_next else None
            naive_24h = int(cutoff < naive_next <= cutoff + timedelta(days=1))
            naive_48h = int(cutoff < naive_next <= cutoff + timedelta(days=2))

            eval_records.append(
                {
                    "cutoff": cutoff.isoformat(),
                    "customer_id": cid,
                    "product_id": pid,
                    "confidence_label": rec.confidence_label,
                    "confidence_score": rec.confidence_score,
                    "status": rec.status,
                    "archetype": gt_archetype.get((cid, pid), "unknown"),
                    "pattern_type": gt_pattern.get((cid, pid), "unknown"),
                    "abs_error_days": abs_err,
                    "naive_abs_error_days": naive_err,
                    "within_1d": int(abs_err <= 1) if abs_err is not None else None,
                    "within_2d": int(abs_err <= 2) if abs_err is not None else None,
                    "naive_within_1d": int(naive_err <= 1) if naive_err is not None else None,
                    "naive_within_2d": int(naive_err <= 2) if naive_err is not None else None,
                    "bought_24h": bought_24h,
                    "bought_48h": bought_48h,
                    "pred_24h": int(rec.prob_24h >= 0.40 and rec.status == "active"),
                    "pred_48h": int(rec.prob_48h >= 0.40 and rec.status == "active"),
                    "ml_pred_24h": int(ml_by_pair[(cid, pid)].prob_24h >= 0.40 and rec.status == "active"),
                    "ml_pred_48h": int(ml_by_pair[(cid, pid)].prob_48h >= 0.40 and rec.status == "active"),
                    "naive_24h": naive_24h,
                    "naive_48h": naive_48h,
                }
            )

        # 2. Store-SKU demand forecast evaluation (24h & 48h)
        preds_active = [p for p in preds if p.status != "lapsed"]
        predictable_keys = {(p.dark_store_id, p.product_id, p.customer_id) for p in preds if p.status == "active"}

        win_14_start = cutoff - timedelta(days=DEFAULT_CONFIG.trailing_unpredicted_window_days - 1)
        trailing_mask = (daily_orders["order_date"] >= win_14_start) & (daily_orders["order_date"] <= cutoff)
        trailing_df = daily_orders.loc[trailing_mask]
        unpred_trailing: dict[tuple[int, int], float] = {}
        for sid, pid, cid, qty in zip(
            trailing_df["dark_store_id"].tolist(),
            trailing_df["product_id"].tolist(),
            trailing_df["customer_id"].tolist(),
            trailing_df["quantity"].tolist(),
        ):
            if (int(sid), int(pid), int(cid)) not in predictable_keys:
                key_sp = (int(sid), int(pid))
                unpred_trailing[key_sp] = unpred_trailing.get(key_sp, 0.0) + float(qty)

        agg_24: dict[tuple[int, int], float] = {}
        agg_48: dict[tuple[int, int], float] = {}
        for p in preds_active:
            k = (p.dark_store_id, p.product_id)
            agg_24[k] = agg_24.get(k, 0.0) + p.prob_24h * p.predicted_quantity
            agg_48[k] = agg_48.get(k, 0.0) + p.prob_48h * p.predicted_quantity

        actual_24_df = daily_orders[
            (daily_orders["order_date"] > cutoff) & (daily_orders["order_date"] <= cutoff + timedelta(days=1))
        ]
        actual_48_df = daily_orders[
            (daily_orders["order_date"] > cutoff) & (daily_orders["order_date"] <= cutoff + timedelta(days=2))
        ]
        actual_24_map = {
            (int(k[0]), int(k[1])): float(v)
            for k, v in actual_24_df.groupby(["dark_store_id", "product_id"])["quantity"].sum().items()
        }
        actual_48_map = {
            (int(k[0]), int(k[1])): float(v)
            for k, v in actual_48_df.groupby(["dark_store_id", "product_id"])["quantity"].sum().items()
        }

        for sid in store_ids:
            for pid in product_ids:
                k = (sid, pid)
                unpred_daily = unpred_trailing.get(k, 0.0) / float(DEFAULT_CONFIG.trailing_unpredicted_window_days)
                pred_d24 = agg_24.get(k, 0.0) + unpred_daily * 1.0 * DEFAULT_CONFIG.unpredicted_baseline_weight
                pred_d48 = agg_48.get(k, 0.0) + unpred_daily * 2.0 * DEFAULT_CONFIG.unpredicted_baseline_weight
                store_sku_errors_24h.append((pred_d24, actual_24_map.get(k, 0.0)))
                store_sku_errors_48h.append((pred_d48, actual_48_map.get(k, 0.0)))

    df = pd.DataFrame(eval_records)
    with_actual = df[df["abs_error_days"].notna() & (df["status"] != "lapsed")].copy()

    overall_mae = float(with_actual["abs_error_days"].mean())
    naive_mae = float(with_actual["naive_abs_error_days"].mean())
    acc_1d = float(with_actual["within_1d"].mean())
    acc_2d = float(with_actual["within_2d"].mean())
    naive_acc_1d = float(with_actual["naive_within_1d"].mean())
    naive_acc_2d = float(with_actual["naive_within_2d"].mean())

    by_confidence = {}
    for band in ("high", "medium", "low"):
        sub = with_actual[with_actual["confidence_label"] == band]
        sub_all = df[df["confidence_label"] == band]
        by_confidence[band] = {
            "count_with_actual": int(len(sub)),
            "mae_days": round(float(sub["abs_error_days"].mean()), 3) if len(sub) else None,
            "acc_within_1d": round(float(sub["within_1d"].mean()), 4) if len(sub) else None,
            "acc_within_2d": round(float(sub["within_2d"].mean()), 4) if len(sub) else None,
            "actual_48h_hit_rate_when_due": round(
                float(sub_all[sub_all["pred_48h"] == 1]["bought_48h"].mean()), 4
            )
            if len(sub_all[sub_all["pred_48h"] == 1])
            else None,
        }

    by_archetype = {}
    for arch, sub in with_actual.groupby("archetype"):
        by_archetype[str(arch)] = {
            "count": int(len(sub)),
            "mae_days": round(float(sub["abs_error_days"].mean()), 3),
            "acc_within_1d": round(float(sub["within_1d"].mean()), 4),
            "acc_within_2d": round(float(sub["within_2d"].mean()), 4),
        }

    cls_24h = _precision_recall_f1(
        df["bought_24h"].to_numpy(dtype=int), df["pred_24h"].to_numpy(dtype=int)
    )
    cls_48h = _precision_recall_f1(
        df["bought_48h"].to_numpy(dtype=int), df["pred_48h"].to_numpy(dtype=int)
    )
    ml_cls_24h = _precision_recall_f1(
        df["bought_24h"].to_numpy(dtype=int), df["ml_pred_24h"].to_numpy(dtype=int)
    )
    ml_cls_48h = _precision_recall_f1(
        df["bought_48h"].to_numpy(dtype=int), df["ml_pred_48h"].to_numpy(dtype=int)
    )
    naive_cls_24h = _precision_recall_f1(
        df["bought_24h"].to_numpy(dtype=int), df["naive_24h"].to_numpy(dtype=int)
    )
    naive_cls_48h = _precision_recall_f1(
        df["bought_48h"].to_numpy(dtype=int), df["naive_48h"].to_numpy(dtype=int)
    )

    def _demand_metrics(pairs: list[tuple[float, float]]) -> dict[str, float]:
        preds_arr = np.array([p for p, _ in pairs], dtype=float)
        acts_arr = np.array([a for _, a in pairs], dtype=float)
        wape = float(np.sum(np.abs(preds_arr - acts_arr)) / max(np.sum(acts_arr), 1e-6))
        pos = acts_arr > 0
        mape = float(np.mean(np.abs(preds_arr[pos] - acts_arr[pos]) / acts_arr[pos])) if np.any(pos) else 0.0
        return {
            "wape": round(wape, 4),
            "mape_positive_actuals": round(mape, 4),
            "total_predicted_units": round(float(np.sum(preds_arr)), 1),
            "total_actual_units": round(float(np.sum(acts_arr)), 1),
        }

    # ML challenger evaluation strictly <= max_order_date
    max_ds = build_dataset_from_daily_df(
        daily_orders, as_of_date=max_order_date, half_life=DEFAULT_CONFIG.ewm_half_life_purchases
    )
    trained_ml = train_and_evaluate_ml_challenger(
        db, as_of_date=max_order_date, precomputed_ds=max_ds
    )
    ml_eval = trained_ml.eval_result

    summary = {
        "dataset": {
            "seed": seed,
            "days": days,
            "min_order_date": min_order_date.isoformat(),
            "max_order_date": max_order_date.isoformat(),
            "customers": n_customers,
            "products": n_products,
            "dark_stores": n_stores,
            "cutoff_dates": [c.isoformat() for c in cutoff_dates],
            "total_evaluated_predictions": int(len(df)),
            "predictions_with_observed_next_purchase": int(len(with_actual)),
        },
        "next_purchase_date_metrics": {
            "baseline_mae_days": round(overall_mae, 3),
            "naive_mae_days": round(naive_mae, 3),
            "baseline_acc_within_1d": round(acc_1d, 4),
            "baseline_acc_within_2d": round(acc_2d, 4),
            "naive_acc_within_1d": round(naive_acc_1d, 4),
            "naive_acc_within_2d": round(naive_acc_2d, 4),
        },
        "by_confidence_band": by_confidence,
        "by_archetype": by_archetype,
        "window_classification": {
            "baseline_24h": cls_24h,
            "ml_24h": ml_cls_24h,
            "naive_24h": naive_cls_24h,
            "baseline_48h": cls_48h,
            "ml_48h": ml_cls_48h,
            "naive_48h": naive_cls_48h,
        },
        "demand_forecast_metrics": {
            "horizon_24h": _demand_metrics(store_sku_errors_24h),
            "horizon_48h": _demand_metrics(store_sku_errors_48h),
        },
        "ml_challenger": {
            "trained": ml_eval.trained,
            "ml_beats_baseline": ml_eval.ml_beats_baseline,
            "train_samples": ml_eval.train_samples,
            "val_samples": ml_eval.val_samples,
            "baseline_f1_48h": ml_eval.baseline_f1_48h,
            "ml_f1_48h": ml_eval.ml_f1_48h,
            "baseline_brier_48h": ml_eval.baseline_brier_48h,
            "ml_brier_48h": ml_eval.ml_brier_48h,
            "notes": ml_eval.notes,
        },
    }
    return summary


def format_markdown(summary: dict) -> str:
    ds = summary["dataset"]
    npm = summary["next_purchase_date_metrics"]
    wc = summary["window_classification"]
    dfm = summary["demand_forecast_metrics"]
    ml = summary["ml_challenger"]

    label = (
        f"MEASURED on seeded synthetic data (seed={ds['seed']}, {ds['customers']} customers, "
        f"{ds['products']} SKUs, {ds['dark_stores']} dark stores, {ds['days']} days)"
    )

    lines = [
        "# Feature 02: Rolling-Origin Backtest Evaluation",
        "",
        f"**Measurement Scope**: {label}",
        f"**Cutoff Dates Evaluated**: {', '.join(ds['cutoff_dates'])}",
        f"**Total Evaluated Customer-SKU Snapshots**: {ds['total_evaluated_predictions']} "
        f"({ds['predictions_with_observed_next_purchase']} with observed subsequent purchase)",
        "",
        "## 1. Next-Purchase Date Accuracy (Baseline vs Naive Global Median)",
        "",
        "| Model | MAE (days) | Accuracy ±1 Day | Accuracy ±2 Days |",
        "| --- | ---: | ---: | ---: |",
        f"| **Baseline (EWM + Median + Change-Point + Seasonality)** | **{npm['baseline_mae_days']:.3f}** | **{npm['baseline_acc_within_1d'] * 100:.1f}%** | **{npm['baseline_acc_within_2d'] * 100:.1f}%** |",
        f"| Naive Reference (Global Median Interval) | {npm['naive_mae_days']:.3f} | {npm['naive_acc_within_1d'] * 100:.1f}% | {npm['naive_acc_within_2d'] * 100:.1f}% |",
        "",
        "## 2. Calibration & Accuracy by Confidence Band",
        "",
        "| Confidence Band | N (with next order) | MAE (days) | ±1 Day Acc | ±2 Day Acc | 48h Hit Rate When Flagged Due |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for band in ("high", "medium", "low"):
        b = summary["by_confidence_band"][band]
        mae_s = f"{b['mae_days']:.3f}" if b["mae_days"] is not None else "—"
        a1_s = f"{b['acc_within_1d'] * 100:.1f}%" if b["acc_within_1d"] is not None else "—"
        a2_s = f"{b['acc_within_2d'] * 100:.1f}%" if b["acc_within_2d"] is not None else "—"
        h48_s = f"{b['actual_48h_hit_rate_when_due'] * 100:.1f}%" if b["actual_48h_hit_rate_when_due"] is not None else "—"
        lines.append(f"| `{band}` | {b['count_with_actual']} | {mae_s} | {a1_s} | {a2_s} | {h48_s} |")

    lines += [
        "",
        "## 3. Accuracy by Customer Archetype",
        "",
        "| Archetype | N | MAE (days) | ±1 Day Acc | ±2 Day Acc |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for arch, stats in sorted(summary["by_archetype"].items()):
        lines.append(
            f"| `{arch}` | {stats['count']} | {stats['mae_days']:.3f} | "
            f"{stats['acc_within_1d'] * 100:.1f}% | {stats['acc_within_2d'] * 100:.1f}% |"
        )

    lines += [
        "",
        "## 4. Short-Horizon Purchase Identification (24h & 48h)",
        "",
        "| Model & Horizon | Precision | Recall | F1 Score |",
        "| --- | ---: | ---: | ---: |",
        f"| Baseline (24h) | {wc['baseline_24h']['precision']:.4f} | {wc['baseline_24h']['recall']:.4f} | **{wc['baseline_24h']['f1']:.4f}** |",
        f"| ML Challenger (24h) | {wc['ml_24h']['precision']:.4f} | {wc['ml_24h']['recall']:.4f} | {wc['ml_24h']['f1']:.4f} |",
        f"| Naive (24h) | {wc['naive_24h']['precision']:.4f} | {wc['naive_24h']['recall']:.4f} | {wc['naive_24h']['f1']:.4f} |",
        f"| Baseline (48h) | {wc['baseline_48h']['precision']:.4f} | {wc['baseline_48h']['recall']:.4f} | **{wc['baseline_48h']['f1']:.4f}** |",
        f"| ML Challenger (48h) | {wc['ml_48h']['precision']:.4f} | {wc['ml_48h']['recall']:.4f} | {wc['ml_48h']['f1']:.4f} |",
        f"| Naive (48h) | {wc['naive_48h']['precision']:.4f} | {wc['naive_48h']['recall']:.4f} | {wc['naive_48h']['f1']:.4f} |",
        "",
        "## 5. Dark-Store SKU Demand Forecast Error",
        "",
        "| Horizon | WAPE | MAPE (Positive Actuals) | Total Predicted Units | Total Actual Units |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| 24h | {dfm['horizon_24h']['wape'] * 100:.1f}% | {dfm['horizon_24h']['mape_positive_actuals'] * 100:.1f}% | {dfm['horizon_24h']['total_predicted_units']:.1f} | {dfm['horizon_24h']['total_actual_units']:.1f} |",
        f"| 48h | {dfm['horizon_48h']['wape'] * 100:.1f}% | {dfm['horizon_48h']['mape_positive_actuals'] * 100:.1f}% | {dfm['horizon_48h']['total_predicted_units']:.1f} | {dfm['horizon_48h']['total_actual_units']:.1f} |",
        "",
        "## 6. ML Challenger Comparison (`HistGradientBoostingClassifier`, Strict Time-Based Split)",
        "",
        f"- **Trained**: {ml['trained']} (Train samples: {ml['train_samples']}, Validation samples: {ml['val_samples']})",
        f"- **Baseline 48h F1**: {ml['baseline_f1_48h']:.4f} | **ML 48h F1**: {ml['ml_f1_48h']:.4f}",
        f"- **Baseline 48h Brier**: {ml['baseline_brier_48h']:.4f} | **ML 48h Brier**: {ml['ml_brier_48h']:.4f}",
        f"- **Decision**: `{ml['notes']}` (ML active = `{ml['ml_beats_baseline']}`)",
        "",
        "## 7. SIMULATED Metrics",
        "",
        "None — every metric in Sections 1–6 is MEASURED directly from held-out rolling-origin backtests on the seeded synthetic database.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run rolling-origin backtest evaluation for Feature 02.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--days", type=int, default=120)
    args = parser.parse_args()

    with SessionLocal() as db:
        summary = run_evaluation(db, seed=args.seed, days=args.days)

    out_dir = REPO_DIR / "docs" / "feature-02"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "evaluation.json"
    md_path = out_dir / "evaluation.md"

    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    md_path.write_text(format_markdown(summary), encoding="utf-8")

    print(f"Wrote {md_path} and {json_path}")
    print(json.dumps(summary["next_purchase_date_metrics"], indent=2))
    print(json.dumps(summary["ml_challenger"], indent=2))


if __name__ == "__main__":
    main()
