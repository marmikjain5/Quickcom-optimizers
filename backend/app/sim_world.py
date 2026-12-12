"""Causal simulated-day order stream generator (evaluation/simulation world only).

Reads f02_synthetic_ground_truth + historical delivered orders <= as_of_date
to draw real customers' orders for sim_day (= as_of_date + 1 day).

Order definition parity with seed_feature02.py:
- On normal / disruption days, each active customer places at most one consolidated
  basket on sim_day across all triggered latent renewal SKUs (plus the matching
  daily one-off probability ~0.65 / 120), yielding ~1,750-1,950 orders/day
  consistent with the 120-day historical mean (~1,852 placed / ~1,722 delivered).
- On demand_surge / surge_and_disruption, an additional 2-hour evening peak wave
  (18:00-20:00) is generated from the same customer pool across snacks, beverages,
  seasonal, and dairy SKUs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.core import Customer, Order, OrderItem, Product
from app.predictions.gt_models import SyntheticGroundTruth


@dataclass
class SimOrder:
    order_idx: int
    customer_id: int
    created_min: float
    dark_store_id: int
    distance_km: float
    lines: list[tuple[int, int]]


def _norm_cdf(x: float, mu: float, sigma: float) -> float:
    z = (x - mu) / max(sigma, 1e-4)
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def generate_causal_sim_day_orders(
    db: Session,
    seed: int,
    scenario: str,
    as_of_date: date,
    history_days: int = 120,
) -> list[SimOrder]:
    """
    Draw sim_day (= as_of_date + 1 day) orders causally from real seeded customers'
    latent ground-truth process + their last delivered purchase <= as_of_date.
    """
    rng = np.random.default_rng(seed)
    sim_day = as_of_date + timedelta(days=1)
    cutoff_dt = datetime.combine(as_of_date, datetime.max.time(), tzinfo=timezone.utc)

    customers = db.execute(select(Customer).order_by(Customer.id.asc())).scalars().all()
    products = {p.id: p for p in db.execute(select(Product)).scalars().all()}
    cust_store = {c.id: c.primary_dark_store_id for c in customers}
    gt_rows = db.execute(select(SyntheticGroundTruth)).scalars().all()

    last_rows = db.execute(
        select(Order.customer_id, OrderItem.product_id, func.max(Order.ordered_at))
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(Order.status == "delivered", Order.ordered_at <= cutoff_dt)
        .group_by(Order.customer_id, OrderItem.product_id)
    ).all()
    last_date_map = {(int(c), int(p)): dt.date() for c, p, dt in last_rows if dt is not None}

    is_surge = scenario in ("demand_surge", "surge_and_disruption")
    jitter_by_pattern = {
        "regular": 0.14,
        "irregular": 0.50,
        "seasonal": 0.22,
        "low_history": 0.25,
        "freq_shift": 0.20,
    }

    # Base daily baskets keyed by (customer_id, basket_slot=0 for base day, 1 for surge evening wave)
    customer_baskets: dict[tuple[int, int], list[tuple[int, int]]] = {}
    prod_ids_by_cat: dict[str, list[int]] = {}
    for p in products.values():
        prod_ids_by_cat.setdefault(p.category, []).append(p.id)
    all_pids = np.array(list(products.keys()), dtype=int)

    # 1. Latent customer-SKU renewal draws from ground truth (1 consolidated basket per customer)
    for gt in gt_rows:
        if gt.pattern_type in ("churned", "one_off") or gt.true_base_interval_days is None:
            continue
        prod = products.get(gt.product_id)
        if prod is None:
            continue

        mu = float(gt.true_second_interval_days or gt.true_base_interval_days)
        if prod.is_seasonal:
            phase = (prod.id % 4) * (math.pi / 3.0)
            mult = 1.10 + 0.55 * math.sin(2.0 * math.pi + phase)
            mu = max(2.0, mu / mult)

        last_dt = last_date_map.get((gt.customer_id, gt.product_id))
        if last_dt is None:
            # New customer with no prior purchase of this SKU yet
            p_buy = 0.04
        else:
            elapsed = max(1, (sim_day - last_dt).days)
            sigma = max(0.35, mu * jitter_by_pattern.get(gt.pattern_type, 0.22))
            c_low = _norm_cdf(elapsed - 0.5, mu, sigma)
            c_high = _norm_cdf(elapsed + 0.5, mu, sigma)
            p_buy = min(0.95, max(0.0, (c_high - c_low) / max(0.05, 1.0 - c_low)))

        if rng.random() < p_buy:
            qty = max(1, int(gt.true_quantity or 1))
            if qty == 1 and prod.price_inr < 100 and rng.random() < 0.25:
                qty = 2
            customer_baskets.setdefault((gt.customer_id, 0), []).append((gt.product_id, qty))

    # 2. Matching daily one-off impulse purchases (~0.65 / history_days per customer, matching seed_feature02.py)
    one_off_daily_prob = 0.65 / max(1, history_days)
    for cust in customers:
        if rng.random() < one_off_daily_prob:
            pid = int(rng.choice(all_pids))
            customer_baskets.setdefault((cust.id, 0), []).append((pid, 1))

    # 3. Demand surge: +60% spike concentrated in 2-hour evening peak (18:00-20:00, minutes 660..780)
    if is_surge:
        surge_cats = ("snacks", "beverages", "seasonal", "dairy")
        surge_pids = np.array([pid for c in surge_cats for pid in prod_ids_by_cat.get(c, [])], dtype=int)
        # ~30% of customers place an evening peak surge order -> +~1,080 orders (~+60% over base ~1,800)
        for cust in customers:
            if rng.random() < 0.30:
                n_items = int(rng.choice([1, 2, 3], p=[0.35, 0.45, 0.20]))
                chosen = rng.choice(surge_pids, size=min(n_items, len(surge_pids)), replace=False)
                customer_baskets[(cust.id, 1)] = [
                    (int(pid), int(rng.choice([1, 2], p=[0.75, 0.25]))) for pid in chosen
                ]

    # Materialize timestamped SimOrder objects (07:00-22:00 = 0..900 min for base, 660..780 for surge wave)
    raw_orders: list[tuple[float, int, int, float, list[tuple[int, int]]]] = []
    for (cid, slot), lines in customer_baskets.items():
        merged: dict[int, int] = {}
        for pid, q in lines:
            merged[pid] = merged.get(pid, 0) + q
        clean_lines = list(merged.items())

        if slot == 1:
            minute = float(rng.uniform(660.0, 780.0))
        else:
            minute = float(rng.uniform(0.0, 900.0))

        dist = float(np.clip(rng.normal(1.25, 0.35), 0.5, 2.3))
        raw_orders.append((minute, cid, cust_store[cid], dist, clean_lines))

    raw_orders.sort(key=lambda x: x[0])
    return [
        SimOrder(
            order_idx=idx,
            customer_id=cid,
            created_min=round(m, 3),
            dark_store_id=sid,
            distance_km=round(d, 3),
            lines=lines,
        )
        for idx, (m, cid, sid, d, lines) in enumerate(raw_orders)
    ]
