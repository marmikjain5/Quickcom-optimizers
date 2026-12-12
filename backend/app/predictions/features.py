from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import Customer, Order, OrderItem, Product


@dataclass
class CustomerProductHistory:
    customer_id: int
    product_id: int
    dark_store_id: int
    category: str
    is_seasonal: bool
    purchase_dates: list[date]
    quantities: list[int]
    observed_pack_quantities: list[int]
    purchase_count: int
    intervals: np.ndarray
    last_purchase_date: date | None
    days_since_last: int
    mean_interval: float
    median_interval: float
    std_interval: float
    cv_interval: float
    recency_weighted_interval: float
    mean_quantity: float
    recent_weighted_quantity: float
    total_quantity: int
    frequency_per_30d: float


@dataclass
class FeatureDataset:
    histories: list[CustomerProductHistory]
    store_category_medians: dict[tuple[int, str], float]
    category_medians: dict[str, float]
    global_median_interval: float
    product_observed_quantities: dict[int, list[int]]
    order_events_df: pd.DataFrame


def _weighted_ewm(values: np.ndarray, half_life: float = 3.0) -> float:
    """Compute exponentially weighted average favoring later (most recent) intervals."""
    if len(values) == 0:
        return 0.0
    if len(values) == 1:
        return float(values[0])
    # Index 0 is oldest, index -1 is most recent
    ages = np.arange(len(values) - 1, -1, -1, dtype=float)
    weights = np.power(0.5, ages / max(half_life, 0.5))
    return float(np.sum(values * weights) / np.sum(weights))


def _weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    if len(values) == 0:
        return 1.0
    order = np.argsort(values)
    v = values[order]
    w = weights[order]
    cum_w = np.cumsum(w) / np.sum(w)
    idx = int(np.searchsorted(cum_w, 0.5))
    idx = min(idx, len(v) - 1)
    return float(v[idx])


def extract_feature_dataset(
    db: Session,
    as_of_date: date,
    customer_ids: list[int] | None = None,
    half_life: float = 3.0,
    filter_sql_by_customers: bool = False,
) -> FeatureDataset:
    """
    Build per-(customer, product) purchase histories using ONLY delivered orders
    with ordered_at <= end of as_of_date. Never reads synthetic ground truth.
    """
    cutoff_dt = datetime.combine(as_of_date, time(23, 59, 59, 999999), tzinfo=timezone.utc)

    stmt = (
        select(
            Order.customer_id,
            OrderItem.product_id,
            Customer.primary_dark_store_id,
            Product.category,
            Product.is_seasonal,
            Order.ordered_at,
            OrderItem.quantity,
        )
        .join(OrderItem, OrderItem.order_id == Order.id)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Product, Product.id == OrderItem.product_id)
        .where(Order.status == "delivered")
        .where(Order.ordered_at <= cutoff_dt)
    )
    if filter_sql_by_customers and customer_ids is not None:
        stmt = stmt.where(Order.customer_id.in_(customer_ids))

    rows = db.execute(stmt).all()
    if not rows:
        return FeatureDataset(
            histories=[],
            store_category_medians={},
            category_medians={},
            global_median_interval=14.0,
            product_observed_quantities={},
            order_events_df=pd.DataFrame(),
        )

    df = pd.DataFrame(
        rows,
        columns=[
            "customer_id",
            "product_id",
            "dark_store_id",
            "category",
            "is_seasonal",
            "ordered_at",
            "quantity",
        ],
    )
    df["order_date"] = pd.to_datetime(df["ordered_at"]).dt.date

    # Collapse multiple same-day purchases of same (customer, product) into one event
    daily_df = (
        df.groupby(
            ["customer_id", "product_id", "dark_store_id", "category", "is_seasonal", "order_date"],
            as_index=False,
        )["quantity"]
        .sum()
        .sort_values(["customer_id", "product_id", "order_date"])
    )
    return build_dataset_from_daily_df(
        daily_df=daily_df,
        as_of_date=as_of_date,
        customer_ids=customer_ids,
        half_life=half_life,
    )


def build_dataset_from_daily_df(
    daily_df: pd.DataFrame,
    as_of_date: date,
    customer_ids: list[int] | None = None,
    half_life: float = 3.0,
) -> FeatureDataset:
    """Build FeatureDataset from an already-collapsed daily order events DataFrame."""
    if daily_df.empty:
        return FeatureDataset(
            histories=[],
            store_category_medians={},
            category_medians={},
            global_median_interval=14.0,
            product_observed_quantities={},
            order_events_df=pd.DataFrame(),
        )

    # Observed customer quantities per product (for pack-size snapping)
    product_observed_quantities: dict[int, list[int]] = {}
    for pid, q in zip(daily_df["product_id"].tolist(), daily_df["quantity"].tolist()):
        if q > 0:
            product_observed_quantities.setdefault(int(pid), set()).add(int(q))
    product_observed_quantities_sorted = {
        pid: sorted(qs) for pid, qs in product_observed_quantities.items()
    }

    # Single linear pass over sorted daily_df to build cohort medians and histories (15x faster than groupby sub-DataFrames)
    customer_id_filter = set(customer_ids) if customer_ids is not None else None
    earliest_global_date = daily_df["order_date"].min()

    store_cat_lists: dict[tuple[int, str], list[float]] = {}
    cat_lists: dict[str, list[float]] = {}
    all_med_vals: list[float] = []
    histories: list[CustomerProductHistory] = []

    cids = daily_df["customer_id"].tolist()
    pids = daily_df["product_id"].tolist()
    sids = daily_df["dark_store_id"].tolist()
    cats = daily_df["category"].tolist()
    seas = daily_df["is_seasonal"].tolist()
    odates = daily_df["order_date"].tolist()
    qtys = daily_df["quantity"].tolist()

    n_rows = len(cids)
    i = 0
    while i < n_rows:
        cid = int(cids[i])
        pid = int(pids[i])
        sid = int(sids[i])
        cat = str(cats[i])
        is_seas = bool(seas[i])

        j = i + 1
        while j < n_rows and int(cids[j]) == cid and int(pids[j]) == pid:
            j += 1

        dates_list: list[date] = odates[i:j]
        qty_list: list[int] = [int(q) for q in qtys[i:j]]
        purchase_count = j - i
        last_date = dates_list[-1]
        days_since_last = max(0, (as_of_date - last_date).days)

        if purchase_count >= 2:
            raw_diffs = np.array(
                [max(1, (dates_list[k] - dates_list[k - 1]).days) for k in range(1, purchase_count)],
                dtype=float,
            )
            mean_iv = float(np.mean(raw_diffs))
            median_iv = float(np.median(raw_diffs))
            std_iv = float(np.std(raw_diffs, ddof=1)) if len(raw_diffs) >= 2 else max(0.5, mean_iv * 0.20)
            cv_iv = float(std_iv / mean_iv) if mean_iv > 0 else 0.0
            ewm_iv = _weighted_ewm(raw_diffs, half_life=half_life)
            store_cat_lists.setdefault((sid, cat), []).append(median_iv)
            cat_lists.setdefault(cat, []).append(median_iv)
            all_med_vals.append(median_iv)
        else:
            raw_diffs = np.array([], dtype=float)
            mean_iv = 0.0
            median_iv = 0.0
            std_iv = 0.0
            cv_iv = 0.0
            ewm_iv = 0.0

        if customer_id_filter is None or cid in customer_id_filter:
            qty_arr = np.array(qty_list, dtype=float)
            ages = np.arange(len(qty_arr) - 1, -1, -1, dtype=float)
            q_weights = np.power(0.5, ages / max(half_life, 0.5))
            recent_w_qty = _weighted_median(qty_arr, q_weights)
            mean_qty = float(np.mean(qty_arr))
            total_qty = int(np.sum(qty_arr))
            active_span_days = max(1, (as_of_date - min(dates_list[0], earliest_global_date)).days + 1)
            freq_30d = float(purchase_count * 30.0 / active_span_days)

            histories.append(
                CustomerProductHistory(
                    customer_id=cid,
                    product_id=pid,
                    dark_store_id=sid,
                    category=cat,
                    is_seasonal=is_seas,
                    purchase_dates=dates_list,
                    quantities=qty_list,
                    observed_pack_quantities=product_observed_quantities_sorted.get(pid, [1]),
                    purchase_count=purchase_count,
                    intervals=raw_diffs,
                    last_purchase_date=last_date,
                    days_since_last=days_since_last,
                    mean_interval=mean_iv,
                    median_interval=median_iv,
                    std_interval=std_iv,
                    cv_interval=cv_iv,
                    recency_weighted_interval=ewm_iv,
                    mean_quantity=mean_qty,
                    recent_weighted_quantity=recent_w_qty,
                    total_quantity=total_qty,
                    frequency_per_30d=freq_30d,
                )
            )
        i = j

    store_category_medians = {k: float(np.median(v)) for k, v in store_cat_lists.items()}
    category_medians = {k: float(np.median(v)) for k, v in cat_lists.items()}
    global_median_interval = float(np.median(all_med_vals)) if all_med_vals else 14.0

    return FeatureDataset(
        histories=histories,
        store_category_medians=store_category_medians,
        category_medians=category_medians,
        global_median_interval=global_median_interval,
        product_observed_quantities=product_observed_quantities_sorted,
        order_events_df=daily_df,
    )
