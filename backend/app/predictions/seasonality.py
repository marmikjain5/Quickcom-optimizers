from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd


def compute_product_seasonal_indices(
    order_events_df: pd.DataFrame,
    as_of_date: date,
    min_weekly_cv: float = 0.30,
) -> dict[int, float]:
    """
    Compute product-level seasonal demand multipliers strictly from aggregate
    product-level historical orders <= as_of_date (never per-customer).

    Returns {product_id: multiplier} where >1.0 indicates peak season (shorter intervals,
    higher demand) and <1.0 indicates off-season.
    """
    if order_events_df.empty:
        return {}

    df = order_events_df.copy()
    df["order_date_dt"] = pd.to_datetime(df["order_date"])
    min_dt = df["order_date_dt"].min().date()
    total_days = max(1, (as_of_date - min_dt).days + 1)

    if total_days < 21:
        return {int(pid): 1.0 for pid in df["product_id"].unique()}

    recent_start = as_of_date - timedelta(days=13)  # trailing 2-week window

    indices: dict[int, float] = {}
    for pid, grp in df.groupby("product_id"):
        is_flagged_seasonal = bool(grp["is_seasonal"].iloc[0])
        # Build weekly demand series
        grp = grp.copy()
        grp["week_bucket"] = ((pd.Timestamp(as_of_date) - grp["order_date_dt"]).dt.days // 7)
        max_weeks = max(1, total_days // 7)
        weekly_counts = (
            grp.groupby("week_bucket")["quantity"].sum().reindex(range(max_weeks), fill_value=0.0).to_numpy(dtype=float)
        )

        if len(weekly_counts) < 3 or np.mean(weekly_counts) <= 0:
            indices[int(pid)] = 1.0
            continue

        weekly_cv = float(np.std(weekly_counts) / max(np.mean(weekly_counts), 1e-6))
        if not is_flagged_seasonal and weekly_cv < min_weekly_cv:
            indices[int(pid)] = 1.0
            continue

        recent_qty = float(grp[grp["order_date"] >= recent_start]["quantity"].sum())
        recent_daily = recent_qty / 14.0
        long_run_daily = float(grp["quantity"].sum()) / float(total_days)

        if long_run_daily <= 0:
            indices[int(pid)] = 1.0
            continue

        raw_mult = recent_daily / long_run_daily
        # Smooth shrinkage toward 1.0 to avoid noisy spikes on sparse SKUs
        smoothed = 0.70 * raw_mult + 0.30 * 1.0
        indices[int(pid)] = round(float(np.clip(smoothed, 0.55, 1.80)), 3)

    return indices
