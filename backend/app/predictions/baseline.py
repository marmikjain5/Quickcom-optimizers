from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from app.predictions.confidence import compute_confidence
from app.predictions.config import DEFAULT_CONFIG, PredictionConfig
from app.predictions.features import CustomerProductHistory, _weighted_ewm
from app.predictions.lapse import detect_lapse


@dataclass
class PredictionRecord:
    customer_id: int
    product_id: int
    dark_store_id: int
    last_purchase_date: date | None
    predicted_next_purchase: date
    window_start_date: date
    window_end_date: date
    average_interval_days: float
    interval_std_days: float
    purchase_count: int
    confidence_score: float
    confidence_label: str
    predicted_quantity: int
    prob_24h: float
    prob_48h: float
    status: str
    method: str
    explanation: str
    explanation_json: dict
    model_version: str
    as_of_date: date


def _norm_cdf(x: float, mu: float, sigma: float) -> float:
    z = (x - mu) / max(sigma, 1e-4)
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _filter_outlier_intervals(
    intervals: np.ndarray,
    config: PredictionConfig = DEFAULT_CONFIG,
) -> tuple[np.ndarray, int]:
    """Remove extreme outlier intervals using MAD (with IQR fallback) when N >= 4."""
    if len(intervals) < config.min_intervals_for_outlier_filter:
        return intervals, 0

    med = float(np.median(intervals))
    abs_dev = np.abs(intervals - med)
    mad = float(np.median(abs_dev))

    if mad > 1e-6:
        modified_z = 0.6745 * abs_dev / mad
        mask = modified_z <= config.outlier_mad_z_threshold
    else:
        q1, q3 = np.percentile(intervals, [25, 75])
        iqr = float(q3 - q1)
        if iqr <= 1e-6:
            return intervals, 0
        mask = (intervals >= q1 - 1.5 * iqr) & (intervals <= q3 + 1.5 * iqr)

    filtered = intervals[mask]
    if len(filtered) < 2:
        return intervals, 0
    return filtered, int(len(intervals) - len(filtered))


def _snap_quantity(weighted_qty: float, observed_quantities: list[int]) -> int:
    """Snap predicted quantity to closest observed customer pack/unit quantity."""
    if not observed_quantities:
        return max(1, int(round(weighted_qty)))
    best = min(observed_quantities, key=lambda q: (abs(q - weighted_qty), q))
    return max(1, int(best))


def _compute_conditional_prob(
    days_since_last: int,
    mu: float,
    sigma: float,
    horizon_days: float,
) -> float:
    """P(buy within next horizon_days | no purchase yet up to days_since_last)."""
    t0 = max(0.0, float(days_since_last))
    t_low = max(0.0, t0 - 0.25)
    t_high = t0 + horizon_days + 0.25
    cdf_low = _norm_cdf(t_low, mu, sigma)
    cdf_high = _norm_cdf(t_high, mu, sigma)
    survival = max(0.02, 1.0 - cdf_low)
    prob = (cdf_high - cdf_low) / survival
    return float(max(0.0, min(0.98, prob)))


def predict_customer_product_baseline(
    history: CustomerProductHistory,
    as_of_date: date,
    store_category_median: float | None,
    category_median: float | None,
    global_median: float,
    seasonal_index: float = 1.0,
    config: PredictionConfig = DEFAULT_CONFIG,
) -> PredictionRecord:
    """Compute a single (customer, product) baseline prediction strictly from past history."""
    fallback_iv = (
        store_category_median
        or category_median
        or global_median
        or config.default_fallback_interval_days
    )
    fallback_iv = max(1.0, float(fallback_iv))
    n = history.purchase_count
    pred_qty = _snap_quantity(history.recent_weighted_quantity, history.observed_pack_quantities)

    # Tier 0 / 1: 0 or 1 purchase -> cohort/category median fallback
    if n <= 1:
        adj_iv = max(1.0, fallback_iv / max(seasonal_index, 0.55))
        std_iv = max(1.0, adj_iv * 0.45)
        conf = compute_confidence(
            purchase_count=n,
            cv_interval=0.5,
            days_since_last=history.days_since_last,
            expected_interval=adj_iv,
            changepoint_ratio=0.0,
            is_lapsed=False,
            config=config,
        )
        base_date = history.last_purchase_date or as_of_date
        next_dt = base_date + timedelta(days=max(1, int(round(adj_iv))))
        half_w = max(config.min_window_half_width_days, std_iv)
        win_start = next_dt - timedelta(days=int(round(half_w)))
        win_end = next_dt + timedelta(days=int(round(half_w)))

        p24 = min(0.15, _compute_conditional_prob(history.days_since_last, adj_iv, std_iv, 1.0))
        p48 = min(0.25, max(p24, _compute_conditional_prob(history.days_since_last, adj_iv, std_iv, 2.0)))

        explanation = (
            f"{n} purchase; using store-category median ({adj_iv:.1f} days) — low confidence"
        )
        return PredictionRecord(
            customer_id=history.customer_id,
            product_id=history.product_id,
            dark_store_id=history.dark_store_id,
            last_purchase_date=history.last_purchase_date,
            predicted_next_purchase=next_dt,
            window_start_date=win_start,
            window_end_date=win_end,
            average_interval_days=round(adj_iv, 2),
            interval_std_days=round(std_iv, 2),
            purchase_count=n,
            confidence_score=conf.score,
            confidence_label=conf.label,
            predicted_quantity=pred_qty,
            prob_24h=round(p24, 4),
            prob_48h=round(p48, 4),
            status="insufficient_data",
            method="fallback",
            explanation=explanation,
            explanation_json={
                "tier": "cohort_fallback",
                "fallback_interval_days": round(fallback_iv, 2),
                "seasonal_index": seasonal_index,
                "confidence_components": conf.components,
            },
            model_version=config.model_version,
            as_of_date=as_of_date,
        )

    # Tier 2: exactly 2 purchases -> single interval, confidence capped at 0.35
    if n == 2:
        single_iv = max(1.0, float(history.intervals[-1]))
        adj_iv = max(1.0, single_iv / max(seasonal_index, 0.55))
        std_iv = max(1.0, adj_iv * 0.35)
        lapse = detect_lapse(n, history.days_since_last, adj_iv, std_iv, config=config)
        conf = compute_confidence(
            purchase_count=n,
            cv_interval=0.35,
            days_since_last=history.days_since_last,
            expected_interval=adj_iv,
            changepoint_ratio=0.0,
            is_lapsed=lapse.is_lapsed,
            config=config,
        )
        next_dt = (history.last_purchase_date or as_of_date) + timedelta(days=max(1, int(round(adj_iv))))
        half_w = max(config.min_window_half_width_days, std_iv)
        win_start = next_dt - timedelta(days=int(round(half_w)))
        win_end = next_dt + timedelta(days=int(round(half_w)))

        if lapse.is_lapsed:
            p24, p48 = 0.0, 0.0
            status = "lapsed"
            explanation = f"2 purchases ({single_iv:.0f}d apart), {lapse.reason} (lapsed)"
        else:
            p24 = min(0.35, _compute_conditional_prob(history.days_since_last, adj_iv, std_iv, 1.0))
            p48 = min(0.50, max(p24, _compute_conditional_prob(history.days_since_last, adj_iv, std_iv, 2.0)))
            status = "active"
            explanation = f"2 purchases ({single_iv:.0f}d apart), limited history — low confidence"

        return PredictionRecord(
            customer_id=history.customer_id,
            product_id=history.product_id,
            dark_store_id=history.dark_store_id,
            last_purchase_date=history.last_purchase_date,
            predicted_next_purchase=next_dt,
            window_start_date=win_start,
            window_end_date=win_end,
            average_interval_days=round(adj_iv, 2),
            interval_std_days=round(std_iv, 2),
            purchase_count=n,
            confidence_score=conf.score,
            confidence_label=conf.label,
            predicted_quantity=pred_qty,
            prob_24h=round(p24, 4),
            prob_48h=round(p48, 4),
            status=status,
            method="fallback",
            explanation=explanation,
            explanation_json={
                "tier": "two_purchase_fallback",
                "single_interval_days": round(single_iv, 2),
                "seasonal_index": seasonal_index,
                "confidence_components": conf.components,
                "is_lapsed": lapse.is_lapsed,
            },
            model_version=config.model_version,
            as_of_date=as_of_date,
        )

    # Full baseline (n >= 3 purchases)
    filtered_ivs, outliers_removed = _filter_outlier_intervals(history.intervals, config=config)
    ewm_iv = _weighted_ewm(filtered_ivs, half_life=config.ewm_half_life_purchases)
    med_iv = float(np.median(filtered_ivs))
    std_iv = float(np.std(filtered_ivs, ddof=1)) if len(filtered_ivs) >= 2 else max(0.5, med_iv * 0.2)
    std_iv = max(0.5, std_iv)

    # Simple change-point detection on recent 3 intervals vs earlier history
    changepoint_detected = False
    changepoint_ratio = 0.0
    if len(filtered_ivs) >= config.changepoint_recent_n + 2:
        recent_slice = filtered_ivs[-config.changepoint_recent_n :]
        prior_slice = filtered_ivs[: -config.changepoint_recent_n]
        recent_mean = float(np.mean(recent_slice))
        prior_mean = float(np.mean(prior_slice))
        if prior_mean > 0:
            changepoint_ratio = abs(recent_mean - prior_mean) / prior_mean
            if changepoint_ratio >= config.changepoint_ratio_threshold:
                changepoint_detected = True

    if changepoint_detected:
        recent_ewm = _weighted_ewm(
            filtered_ivs[-config.changepoint_recent_n :], half_life=1.5
        )
        raw_est_iv = (
            config.changepoint_recent_weight * recent_ewm
            + (1.0 - config.changepoint_recent_weight) * med_iv
        )
        recent_std = float(np.std(filtered_ivs[-config.changepoint_recent_n :], ddof=1))
        std_iv = max(0.5, 0.7 * recent_std + 0.3 * std_iv)
    else:
        raw_est_iv = config.ewm_blend_weight * ewm_iv + (1.0 - config.ewm_blend_weight) * med_iv

    # Apply product-level seasonal index
    adj_iv = max(1.0, raw_est_iv / max(seasonal_index, 0.55))
    cv_filtered = float(std_iv / max(raw_est_iv, 1e-6))

    lapse = detect_lapse(n, history.days_since_last, adj_iv, std_iv, config=config)
    conf = compute_confidence(
        purchase_count=n,
        cv_interval=cv_filtered,
        days_since_last=history.days_since_last,
        expected_interval=adj_iv,
        changepoint_ratio=changepoint_ratio,
        is_lapsed=lapse.is_lapsed,
        config=config,
    )

    next_dt = (history.last_purchase_date or as_of_date) + timedelta(days=max(1, int(round(adj_iv))))
    half_w = max(config.min_window_half_width_days, std_iv)
    win_start = next_dt - timedelta(days=int(round(half_w)))
    win_end = next_dt + timedelta(days=int(round(half_w)))

    if lapse.is_lapsed:
        p24 = 0.0
        p48 = 0.0
        status = "lapsed"
        explanation = f"{n} purchases, previously every {raw_est_iv:.1f}d; {lapse.reason} (lapsed)"
    else:
        p24 = _compute_conditional_prob(history.days_since_last, adj_iv, std_iv, 1.0)
        p48 = max(p24, _compute_conditional_prob(history.days_since_last, adj_iv, std_iv, 2.0))
        status = "active"
        if changepoint_detected:
            explanation = (
                f"{n} purchases, recent cadence shifted to ~{adj_iv:.1f} days "
                f"(prior avg {float(np.mean(filtered_ivs[:-config.changepoint_recent_n])):.1f}d)"
            )
        elif cv_filtered >= 0.40:
            explanation = f"{n} purchases, irregular spacing (avg {adj_iv:.1f} ± {std_iv:.1f} days)"
        else:
            explanation = f"{n} purchases, avg every {adj_iv:.1f} days, consistent"
        if seasonal_index != 1.0:
            explanation += f" (seasonal x{seasonal_index:.2f})"

    return PredictionRecord(
        customer_id=history.customer_id,
        product_id=history.product_id,
        dark_store_id=history.dark_store_id,
        last_purchase_date=history.last_purchase_date,
        predicted_next_purchase=next_dt,
        window_start_date=win_start,
        window_end_date=win_end,
        average_interval_days=round(adj_iv, 2),
        interval_std_days=round(std_iv, 2),
        purchase_count=n,
        confidence_score=conf.score,
        confidence_label=conf.label,
        predicted_quantity=pred_qty,
        prob_24h=round(p24, 4),
        prob_48h=round(p48, 4),
        status=status,
        method="baseline",
        explanation=explanation,
        explanation_json={
            "tier": "baseline",
            "ewm_interval": round(ewm_iv, 2),
            "median_interval": round(med_iv, 2),
            "outliers_removed": outliers_removed,
            "changepoint_detected": changepoint_detected,
            "changepoint_ratio": round(changepoint_ratio, 3),
            "seasonal_index": seasonal_index,
            "cv_filtered": round(cv_filtered, 3),
            "confidence_components": conf.components,
            "is_lapsed": lapse.is_lapsed,
        },
        model_version=config.model_version,
        as_of_date=as_of_date,
    )
