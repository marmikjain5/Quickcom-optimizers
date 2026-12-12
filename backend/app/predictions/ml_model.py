from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import brier_score_loss, f1_score
from sqlalchemy.orm import Session

from app.predictions.baseline import PredictionRecord, predict_customer_product_baseline
from app.predictions.config import DEFAULT_CONFIG, PredictionConfig
from app.predictions.features import build_dataset_from_daily_df, extract_feature_dataset
from app.predictions.seasonality import compute_product_seasonal_indices


@dataclass
class MLChallengerEvaluation:
    trained: bool
    ml_beats_baseline: bool
    train_samples: int
    val_samples: int
    baseline_f1_48h: float
    ml_f1_48h: float
    baseline_brier_48h: float
    ml_brier_48h: float
    baseline_f1_24h: float
    ml_f1_24h: float
    notes: str


FEATURE_COLUMNS = [
    "purchase_count",
    "days_since_last",
    "mean_interval",
    "median_interval",
    "std_interval",
    "cv_interval",
    "ewm_interval",
    "elapsed_ratio",
    "recent_qty",
    "freq_per_30d",
    "seasonal_index",
    "is_seasonal",
    "day_of_week",
    "dark_store_id",
    "category_code",
]


def _build_snapshot_rows(
    db: Session,
    snapshot_dates: list[date],
    all_orders_df: pd.DataFrame,
    category_map: dict[str, int],
    sample_customer_ids: list[int] | None = None,
    config: PredictionConfig = DEFAULT_CONFIG,
) -> pd.DataFrame:
    """Build supervised feature + label rows strictly from orders <= snapshot_date."""
    records: list[dict] = []
    if all_orders_df.empty:
        return pd.DataFrame()

    sampled_orders_df = (
        all_orders_df[all_orders_df["customer_id"].isin(sample_customer_ids)]
        if sample_customer_ids is not None
        else all_orders_df
    )
    for snap in snapshot_dates:
        snap_df = sampled_orders_df[sampled_orders_df["order_date"] <= snap]
        ds = build_dataset_from_daily_df(
            snap_df,
            as_of_date=snap,
            customer_ids=sample_customer_ids,
            half_life=config.ewm_half_life_purchases,
        )
        if not ds.histories:
            continue
        seasonal_map = compute_product_seasonal_indices(ds.order_events_df, as_of_date=snap)

        w24_end = snap + timedelta(days=1)
        w48_end = snap + timedelta(days=2)
        m24 = (all_orders_df["order_date"] > snap) & (all_orders_df["order_date"] <= w24_end)
        m48 = (all_orders_df["order_date"] > snap) & (all_orders_df["order_date"] <= w48_end)

        bought_24 = set(
            zip(all_orders_df.loc[m24, "customer_id"].tolist(), all_orders_df.loc[m24, "product_id"].tolist())
        )
        bought_48 = set(
            zip(all_orders_df.loc[m48, "customer_id"].tolist(), all_orders_df.loc[m48, "product_id"].tolist())
        )

        for h in ds.histories:
            if h.purchase_count < 3:
                continue
            s_idx = seasonal_map.get(h.product_id, 1.0)
            pred = predict_customer_product_baseline(
                h,
                as_of_date=snap,
                store_category_median=ds.store_category_medians.get((h.dark_store_id, h.category)),
                category_median=ds.category_medians.get(h.category),
                global_median=ds.global_median_interval,
                seasonal_index=s_idx,
                config=config,
            )
            if pred.status != "active":
                continue
            records.append(
                {
                    "snapshot_date": snap,
                    "customer_id": h.customer_id,
                    "product_id": h.product_id,
                    "purchase_count": h.purchase_count,
                    "days_since_last": h.days_since_last,
                    "mean_interval": h.mean_interval,
                    "median_interval": h.median_interval,
                    "std_interval": h.std_interval,
                    "cv_interval": h.cv_interval,
                    "ewm_interval": h.recency_weighted_interval,
                    "elapsed_ratio": h.days_since_last / max(pred.average_interval_days, 1.0),
                    "recent_qty": h.recent_weighted_quantity,
                    "freq_per_30d": h.frequency_per_30d,
                    "seasonal_index": s_idx,
                    "is_seasonal": int(h.is_seasonal),
                    "day_of_week": snap.weekday(),
                    "dark_store_id": h.dark_store_id,
                    "category_code": category_map.get(h.category, 0),
                    "baseline_prob_24h": pred.prob_24h,
                    "baseline_prob_48h": pred.prob_48h,
                    "target_24h": int((h.customer_id, h.product_id) in bought_24),
                    "target_48h": int((h.customer_id, h.product_id) in bought_48),
                }
            )

    return pd.DataFrame(records)


@dataclass
class TrainedMLChallenger:
    eval_result: MLChallengerEvaluation
    clf_24h: HistGradientBoostingClassifier | None
    clf_48h: HistGradientBoostingClassifier | None
    category_map: dict[str, int]


def train_and_evaluate_ml_challenger(
    db: Session,
    as_of_date: date,
    config: PredictionConfig = DEFAULT_CONFIG,
    precomputed_ds=None,
) -> TrainedMLChallenger:
    """
    Train 24h and 48h HistGradientBoostingClassifier models on a strict time-based split
    strictly <= as_of_date, and compare against baseline on held-out validation snapshots.
    """
    full_ds = (
        precomputed_ds
        if precomputed_ds is not None
        else extract_feature_dataset(db, as_of_date=as_of_date, half_life=config.ewm_half_life_purchases)
    )
    if full_ds.order_events_df.empty:
        return TrainedMLChallenger(
            eval_result=MLChallengerEvaluation(
                trained=False,
                ml_beats_baseline=False,
                train_samples=0,
                val_samples=0,
                baseline_f1_48h=0.0,
                ml_f1_48h=0.0,
                baseline_brier_48h=1.0,
                ml_brier_48h=1.0,
                baseline_f1_24h=0.0,
                ml_f1_24h=0.0,
                notes="No order history available.",
            ),
            clf_24h=None,
            clf_48h=None,
            category_map={},
        )

    min_date = full_ds.order_events_df["order_date"].min()
    span_days = (as_of_date - min_date).days
    if span_days < 45:
        return TrainedMLChallenger(
            eval_result=MLChallengerEvaluation(
                trained=False,
                ml_beats_baseline=False,
                train_samples=0,
                val_samples=0,
                baseline_f1_48h=0.0,
                ml_f1_48h=0.0,
                baseline_brier_48h=1.0,
                ml_brier_48h=1.0,
                baseline_f1_24h=0.0,
                ml_f1_24h=0.0,
                notes="Insufficient history span (<45 days) for time-based ML split.",
            ),
            clf_24h=None,
            clf_48h=None,
            category_map={},
        )

    categories = sorted(full_ds.order_events_df["category"].unique().tolist())
    category_map = {cat: idx for idx, cat in enumerate(categories)}

    all_cids = sorted(full_ds.order_events_df["customer_id"].unique().tolist())
    sample_cids = all_cids[:600] if len(all_cids) > 600 else None

    train_snaps = [as_of_date - timedelta(days=d) for d in (35, 28, 21)]
    val_snaps = [as_of_date - timedelta(days=d) for d in (14, 7)]

    train_df = _build_snapshot_rows(
        db, train_snaps, full_ds.order_events_df, category_map, sample_customer_ids=sample_cids, config=config
    )
    val_df = _build_snapshot_rows(
        db, val_snaps, full_ds.order_events_df, category_map, sample_customer_ids=sample_cids, config=config
    )

    if (
        len(train_df) < 50
        or len(val_df) < 30
        or train_df["target_48h"].nunique() < 2
        or train_df["target_24h"].nunique() < 2
    ):
        return TrainedMLChallenger(
            eval_result=MLChallengerEvaluation(
                trained=False,
                ml_beats_baseline=False,
                train_samples=len(train_df),
                val_samples=len(val_df),
                baseline_f1_48h=0.0,
                ml_f1_48h=0.0,
                baseline_brier_48h=1.0,
                ml_brier_48h=1.0,
                baseline_f1_24h=0.0,
                ml_f1_24h=0.0,
                notes="Insufficient positive/negative samples for ML training.",
            ),
            clf_24h=None,
            clf_48h=None,
            category_map=category_map,
        )

    clf_24 = HistGradientBoostingClassifier(
        max_depth=4, learning_rate=0.05, max_iter=120, min_samples_leaf=20, random_state=42
    )
    clf_48 = HistGradientBoostingClassifier(
        max_depth=4, learning_rate=0.05, max_iter=120, min_samples_leaf=20, random_state=42
    )
    clf_24.fit(train_df[FEATURE_COLUMNS], train_df["target_24h"])
    clf_48.fit(train_df[FEATURE_COLUMNS], train_df["target_48h"])

    ml_p24 = clf_24.predict_proba(val_df[FEATURE_COLUMNS])[:, 1]
    ml_p48 = clf_48.predict_proba(val_df[FEATURE_COLUMNS])[:, 1]
    base_p24 = val_df["baseline_prob_24h"].to_numpy(dtype=float)
    base_p48 = val_df["baseline_prob_48h"].to_numpy(dtype=float)
    y24 = val_df["target_24h"].to_numpy(dtype=int)
    y48 = val_df["target_48h"].to_numpy(dtype=int)

    base_f1_24 = float(f1_score(y24, (base_p24 >= 0.40).astype(int), zero_division=0))
    ml_f1_24 = float(f1_score(y24, (ml_p24 >= 0.40).astype(int), zero_division=0))
    base_f1_48 = float(f1_score(y48, (base_p48 >= 0.40).astype(int), zero_division=0))
    ml_f1_48 = float(f1_score(y48, (ml_p48 >= 0.40).astype(int), zero_division=0))

    base_brier_48 = float(brier_score_loss(y48, np.clip(base_p48, 0.0, 1.0)))
    ml_brier_48 = float(brier_score_loss(y48, np.clip(ml_p48, 0.0, 1.0)))

    beats = (ml_f1_48 >= base_f1_48 + config.ml_activation_margin) and (ml_brier_48 <= base_brier_48)
    note = (
        "ML challenger outperformed baseline on validation F1 and Brier score."
        if beats
        else "Baseline retained as active method (ML challenger did not beat baseline on primary validation metrics)."
    )

    return TrainedMLChallenger(
        eval_result=MLChallengerEvaluation(
            trained=True,
            ml_beats_baseline=beats,
            train_samples=len(train_df),
            val_samples=len(val_df),
            baseline_f1_48h=round(base_f1_48, 4),
            ml_f1_48h=round(ml_f1_48, 4),
            baseline_brier_48h=round(base_brier_48, 4),
            ml_brier_48h=round(ml_brier_48, 4),
            baseline_f1_24h=round(base_f1_24, 4),
            ml_f1_24h=round(ml_f1_24, 4),
            notes=note,
        ),
        clf_24h=clf_24,
        clf_48h=clf_48,
        category_map=category_map,
    )


def apply_ml_probabilities(
    records: list[PredictionRecord],
    histories_by_pair: dict[tuple[int, int], object],
    trained: TrainedMLChallenger,
    as_of_date: date,
    config: PredictionConfig = DEFAULT_CONFIG,
) -> list[PredictionRecord]:
    """Enhance active predictions with calibrated ML probabilities when ML beats baseline."""
    if not trained.eval_result.ml_beats_baseline or trained.clf_24h is None or trained.clf_48h is None:
        return records

    active_indices: list[int] = []
    rows: list[dict] = []
    for idx, rec in enumerate(records):
        if rec.status != "active" or rec.purchase_count < 3:
            continue
        h = histories_by_pair.get((rec.customer_id, rec.product_id))
        if h is None:
            continue
        active_indices.append(idx)
        rows.append(
            {
                "purchase_count": h.purchase_count,
                "days_since_last": h.days_since_last,
                "mean_interval": h.mean_interval,
                "median_interval": h.median_interval,
                "std_interval": h.std_interval,
                "cv_interval": h.cv_interval,
                "ewm_interval": h.recency_weighted_interval,
                "elapsed_ratio": h.days_since_last / max(rec.average_interval_days, 1.0),
                "recent_qty": h.recent_weighted_quantity,
                "freq_per_30d": h.frequency_per_30d,
                "seasonal_index": rec.explanation_json.get("seasonal_index", 1.0),
                "is_seasonal": int(h.is_seasonal),
                "day_of_week": as_of_date.weekday(),
                "dark_store_id": h.dark_store_id,
                "category_code": trained.category_map.get(h.category, 0),
            }
        )

    if not rows:
        return records

    feat_df = pd.DataFrame(rows)[FEATURE_COLUMNS]
    p24_arr = trained.clf_24h.predict_proba(feat_df)[:, 1]
    p48_arr = trained.clf_48h.predict_proba(feat_df)[:, 1]

    for pos, rec_idx in enumerate(active_indices):
        rec = records[rec_idx]
        p24 = float(np.clip(p24_arr[pos], 0.0, 0.98))
        p48 = float(max(p24, np.clip(p48_arr[pos], 0.0, 0.98)))
        rec.prob_24h = round(p24, 4)
        rec.prob_48h = round(p48, 4)
        rec.method = "ml"
        rec.model_version = config.ml_model_version

    return records
