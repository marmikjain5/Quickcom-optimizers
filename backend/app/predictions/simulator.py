"""Causal discrete-event city-zone simulator for Feature 02 Problem-Statement KPIs.

- Uses app.sim_world to draw the simulated day's orders directly from real seeded
  customers and prior orders <= as_of_date, strictly isolated from the engine.
- Compares 3 modes on identical seed, order stream, riders, road model, dispatch,
  cost parameters, and supplier lead times:
    1. baseline: reactive reorder-point only (trailing_14d_daily * lead_time + safety_stock)
    2. store_level_proactive: pre-opening batch replenishment at t=-120m using
       trailing store-SKU average * day-of-week factor (no customer-level predictions)
    3. predictive: pre-opening batch replenishment at t=-120m using Feature 02
       InventoryForecast (customer-level hazard aggregation)
- Never mutates real DB Inventory or creates real Orders.
"""

from __future__ import annotations

import heapq
import math
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.core import DarkStore, Inventory, Order, OrderItem, Product
from app.predictions.inventory_forecast import compute_store_sku_forecast_metrics
from app.predictions.models import InventoryForecast
from app.shared_config import SHARED_CONFIG
from app.sim_world import SimOrder, generate_causal_sim_day_orders


SCENARIOS = ("normal", "demand_surge", "disruption", "surge_and_disruption")
MODES = ("baseline", "store_level_proactive", "predictive")

SLA_MINUTES = SHARED_CONFIG.sla_minutes
RIDER_SPEED_KM_PER_MIN = 24.0 / 60.0  # Haversine nominal speed (Feature 04 caps road speed at SHARED_CONFIG.max_rider_speed_kmph)
PICK_PACK_BASE_MIN = SHARED_CONFIG.pick_pack_minutes
HANDOVER_MIN = 1.0
PROACTIVE_ORDER_MINUTE = SHARED_CONFIG.proactive_order_minute
NORMAL_LEAD_TIME_MIN = SHARED_CONFIG.normal_lead_time_min
DISRUPTION_LEAD_TIME_MIN = SHARED_CONFIG.disruption_lead_time_min
BASE_RIDERS_PER_STORE = 14  # Feature 02 standalone constant pool (5 * 14 = 70); see combined_sim for shared 40-rider shifted fleet
DISRUPTION_RIDERS_PER_STORE = 10  # Feature 02 standalone disruption pool (5 * 10 = 50)

# Strict cost parity imported from SHARED_CONFIG (no mode-specific discounts or premiums)
BASE_DELIVERY_COST_INR = SHARED_CONFIG.base_delivery_cost_inr
COST_PER_KM_INR = SHARED_CONFIG.cost_per_km_inr
RESTOCK_DROP_FEE_INR = SHARED_CONFIG.restock_drop_fee_inr
STOCKOUT_SPLIT_PENALTY_INR = SHARED_CONFIG.stockout_split_penalty_inr
HOLDING_COST_RATE_PER_DAY = SHARED_CONFIG.holding_cost_rate_per_day
WHOLESALE_COST_RATIO = SHARED_CONFIG.wholesale_cost_ratio


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


@dataclass
class ModeKPIs:
    mode: str
    total_orders: int
    fulfilled_orders: int
    rerouted_orders: int
    cancelled_stockout_orders: int
    total_order_lines: int
    stockout_lines: int
    stockout_rate: float
    item_fill_rate: float
    avg_delivery_time_min: float
    p95_delivery_time_min: float
    on_time_sla_rate: float
    reroute_delay_portion_min: float
    orders_per_rider_hour: float
    replenishment_batches: int
    replenished_units: int
    wastage_units: int
    wastage_cost_inr: float
    holding_cost_inr: float
    replenishment_cost_inr: float
    delivery_cost_inr: float
    cost_per_order_inr: float
    dispatch_loop_ms: float


def _build_city_overflow_neighbors(stores: list[DarkStore]) -> dict[int, list[tuple[int, float]]]:
    neighbors: dict[int, list[tuple[int, float]]] = {}
    for s1 in stores:
        cands: list[tuple[int, float]] = []
        for s2 in stores:
            if s1.id == s2.id:
                continue
            if s1.city == s2.city:
                dist = max(2.6, min(5.5, _haversine_km(s1.latitude, s1.longitude, s2.latitude, s2.longitude)))
            else:
                dist = 3.8
            cands.append((s2.id, round(dist, 2)))
        cands.sort(key=lambda x: x[1])
        neighbors[s1.id] = cands
    return neighbors


def _load_engine_context(db: Session, as_of_date: date | None = None) -> dict:
    """
    Load strictly non-ground-truth operational tables <= as_of_date.
    Computes trailing 14-day store-SKU demand and 56-day day-of-week factors
    for fair Baseline ROP and the store_level_proactive control.
    """
    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
    products = db.execute(select(Product).order_by(Product.id.asc())).scalars().all()
    inv_rows = db.execute(select(Inventory)).scalars().all()

    if as_of_date is None:
        fc_date = db.execute(select(func.max(InventoryForecast.forecast_date))).scalar_one()
        if fc_date is None:
            max_ord = db.execute(select(func.max(Order.ordered_at)).where(Order.status == "delivered")).scalar_one()
            fc_date = max_ord.date() if max_ord else date.today()
        target_date = fc_date
    else:
        target_date = as_of_date

    cutoff_dt = datetime.combine(target_date, datetime.max.time(), tzinfo=timezone.utc)

    # Historical volume stats <= target_date
    hist_bounds = db.execute(
        select(func.min(Order.ordered_at), func.max(Order.ordered_at), func.count(Order.id))
        .where(Order.ordered_at <= cutoff_dt)
    ).one()
    min_hist_dt, max_hist_dt, total_hist_orders = hist_bounds
    delivered_hist_orders = db.execute(
        select(func.count(Order.id)).where(Order.status == "delivered", Order.ordered_at <= cutoff_dt)
    ).scalar_one()
    hist_span_days = (
        max(1, (max_hist_dt.date() - min_hist_dt.date()).days + 1)
        if (min_hist_dt and max_hist_dt)
        else 1
    )

    fc_rows = db.execute(
        select(InventoryForecast).where(
            InventoryForecast.forecast_date == target_date,
            InventoryForecast.horizon_hours == 24,
        )
    ).scalars().all()

    win_14_start = datetime.combine(target_date - timedelta(days=13), datetime.min.time(), tzinfo=timezone.utc)
    emp_rows = db.execute(
        select(Order.dark_store_id, OrderItem.product_id, func.sum(OrderItem.quantity))
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(
            Order.status == "delivered",
            Order.ordered_at >= win_14_start,
            Order.ordered_at <= cutoff_dt,
        )
        .group_by(Order.dark_store_id, OrderItem.product_id)
    ).all()
    trailing_14d = {(int(s), int(p)): float(q) for s, p, q in emp_rows}

    # 56-day day-of-week factors for store_level_proactive control
    sim_day = target_date + timedelta(days=1)
    sim_dow = sim_day.weekday()
    win_56_start = datetime.combine(target_date - timedelta(days=55), datetime.min.time(), tzinfo=timezone.utc)
    dow_rows = db.execute(
        select(Order.dark_store_id, OrderItem.product_id, Order.ordered_at, OrderItem.quantity)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(
            Order.status == "delivered",
            Order.ordered_at >= win_56_start,
            Order.ordered_at <= cutoff_dt,
        )
    ).all()

    all_56_qty: dict[tuple[int, int], float] = {}
    dow_56_qty: dict[tuple[int, int], float] = {}
    for sid, pid, odt, qty in dow_rows:
        k = (int(sid), int(pid))
        all_56_qty[k] = all_56_qty.get(k, 0.0) + float(qty)
        if odt.weekday() == sim_dow:
            dow_56_qty[k] = dow_56_qty.get(k, 0.0) + float(qty)

    # 8 Mondays/Tuesdays/... in 56 days -> dow_avg = dow_56_qty / 8, overall_avg = all_56_qty / 56
    store_dow_factors: dict[tuple[int, int], float] = {}
    for k, tot in all_56_qty.items():
        if tot >= 8.0:
            overall_daily = tot / 56.0
            dow_daily = dow_56_qty.get(k, 0.0) / 8.0
            ratio = dow_daily / max(overall_daily, 1e-6)
            store_dow_factors[k] = round(float(max(0.70, min(1.40, ratio))), 3)
        else:
            store_dow_factors[k] = 1.0

    return {
        "as_of_date": target_date,
        "history_days": hist_span_days,
        "historical_mean_placed_orders_per_day": round(total_hist_orders / hist_span_days, 2),
        "historical_mean_delivered_orders_per_day": round(delivered_hist_orders / hist_span_days, 2),
        "stores": stores,
        "products": products,
        "inventory": inv_rows,
        "forecasts": fc_rows,
        "trailing_14d_units": trailing_14d,
        "store_dow_factors": store_dow_factors,
    }


def _compute_store_level_proactive_rec(
    sid: int,
    prod: Product,
    inv: Inventory | None,
    trailing_14d_units: dict[tuple[int, int], float],
    store_dow_factors: dict[tuple[int, int], float],
) -> int:
    """
    Stronger control: trailing store-SKU average * day-of-week factor,
    using the exact same safety-stock, incoming, wastage, and pack-size rules.
    """
    trailing_daily = trailing_14d_units.get((sid, prod.id), 0.0) / 14.0
    dow_mult = store_dow_factors.get((sid, prod.id), 1.0)
    expected_demand = trailing_daily * dow_mult

    on_hand = inv.on_hand if inv else 0
    reserved = inv.reserved if inv else 0
    safety = inv.safety_stock if inv else 5
    incoming_total = inv.incoming if inv else 0
    incoming_eta = inv.incoming_eta_hours if inv else None
    incoming_arriving = (
        incoming_total
        if (incoming_total > 0 and incoming_eta is not None and incoming_eta <= 24)
        else 0
    )
    expiry_days = inv.expiry_days_remaining if inv else prod.shelf_life_days
    net_sellable = max(0, on_hand - reserved)
    expected_wastage = 0.0
    if expiry_days is not None and expiry_days <= 1 and net_sellable > 0:
        excess = max(0.0, float(net_sellable) - expected_demand)
        expected_wastage = min(excess, float(net_sellable) * 0.50)

    metrics = compute_store_sku_forecast_metrics(
        predicted_demand=expected_demand,
        demand_variance=max(0.0, expected_demand),
        on_hand=on_hand,
        reserved=reserved,
        incoming_arriving=incoming_arriving,
        expected_wastage=expected_wastage,
        safety_stock=safety,
        pack_size=prod.pack_size,
    )
    return int(metrics["recommended_replenishment"])


def _simulate_mode(
    mode: str,
    orders: list[SimOrder],
    ctx: dict,
    scenario: str,
    collect_routed_orders: list[tuple[SimOrder, float]] | None = None,
) -> ModeKPIs:
    """
    Execute identical order stream through one of:
      - baseline (reactive ROP only)
      - store_level_proactive (proactive pre-opening order from trailing store-SKU * DoW)
      - predictive (proactive pre-opening order from Feature 02 InventoryForecast)
    All modes use identical supplier lead times (180m normal / 360m disruption) and
    identical cost parameters.
    """
    t_dispatch_start = time.perf_counter()

    stores: list[DarkStore] = ctx["stores"]
    products: list[Product] = ctx["products"]
    inv_rows: list[Inventory] = ctx["inventory"]
    forecasts: list[InventoryForecast] = ctx["forecasts"]
    trailing_14d: dict[tuple[int, int], float] = ctx["trailing_14d_units"]
    store_dow_factors: dict[tuple[int, int], float] = ctx["store_dow_factors"]

    prod_map = {p.id: p for p in products}
    inv_map = {(inv.dark_store_id, inv.product_id): inv for inv in inv_rows}
    fc_map = {(f.dark_store_id, f.product_id): f for f in forecasts}
    neighbors = _build_city_overflow_neighbors(stores)

    is_disruption = scenario in ("disruption", "surge_and_disruption")
    lead_time_min = DISRUPTION_LEAD_TIME_MIN if is_disruption else NORMAL_LEAD_TIME_MIN
    riders_per_store = DISRUPTION_RIDERS_PER_STORE if is_disruption else BASE_RIDERS_PER_STORE

    sim_stock: dict[tuple[int, int], int] = {}
    initial_stock_snapshot: dict[tuple[int, int], int] = {}
    sim_rop: dict[tuple[int, int], int] = {}
    pending_arrivals: dict[tuple[int, int], list[tuple[float, int]]] = {}
    in_transit_qty: dict[tuple[int, int], int] = {}

    replenishment_batches = 0
    replenished_units = 0
    replenishment_cost = 0.0

    for s in stores:
        for p in products:
            inv = inv_map.get((s.id, p.id))
            fc = fc_map.get((s.id, p.id))
            opening = max(0, (inv.on_hand - inv.reserved) if inv else 0)
            safety = inv.safety_stock if inv else p.pack_size

            # Fair reactive reorder point: trailing daily demand * lead_time + safety_stock
            trailing_daily = trailing_14d.get((s.id, p.id), 0.0) / 14.0
            rop = int(math.ceil(trailing_daily * (lead_time_min / 960.0))) + safety

            arrivals: list[tuple[float, int]] = []
            transit = 0
            if inv and inv.incoming > 0 and inv.incoming_eta_hours is not None:
                eta_min = float(inv.incoming_eta_hours) * 60.0
                if eta_min <= 960.0:
                    arrivals.append((eta_min, int(inv.incoming)))
                    transit += int(inv.incoming)

            # Proactive batch replenishment placed at t = PROACTIVE_ORDER_MINUTE (-120m = 05:00 AM),
            # subject to the EXACT SAME supplier lead_time_min (180m normal -> +60m arrival;
            # 360m disruption -> +240m arrival, delayed by the disruption!).
            proactive_qty = 0
            if mode == "predictive" and fc is not None:
                proactive_qty = int(fc.recommended_replenishment)
            elif mode == "store_level_proactive":
                proactive_qty = _compute_store_level_proactive_rec(
                    s.id, p, inv, trailing_14d, store_dow_factors
                )

            if proactive_qty > 0:
                arrival_min = PROACTIVE_ORDER_MINUTE + lead_time_min
                arrivals.append((arrival_min, proactive_qty))
                transit += proactive_qty
                replenishment_batches += 1
                replenished_units += proactive_qty
                replenishment_cost += RESTOCK_DROP_FEE_INR

            arrivals.sort(key=lambda x: x[0])
            sim_stock[(s.id, p.id)] = opening
            initial_stock_snapshot[(s.id, p.id)] = opening
            sim_rop[(s.id, p.id)] = rop
            pending_arrivals[(s.id, p.id)] = arrivals
            in_transit_qty[(s.id, p.id)] = transit

    rider_heaps: dict[int, list[float]] = {
        s.id: [0.0 for _ in range(riders_per_store)] for s in stores
    }
    for h in rider_heaps.values():
        heapq.heapify(h)

    delivery_times: list[float] = []
    reroute_delays: list[float] = []
    fulfilled_orders = 0
    rerouted_orders = 0
    cancelled_stockout_orders = 0
    total_order_lines = 0
    stockout_lines = 0
    delivery_cost_total = 0.0

    def _flush_arrivals(sid: int, pid: int, now_min: float) -> None:
        arr = pending_arrivals[(sid, pid)]
        while arr and arr[0][0] <= now_min:
            _, q = arr.pop(0)
            sim_stock[(sid, pid)] += q
            in_transit_qty[(sid, pid)] = max(0, in_transit_qty[(sid, pid)] - q)

    def _maybe_trigger_reactive_reorder(sid: int, pid: int, now_min: float) -> None:
        nonlocal replenishment_batches, replenished_units, replenishment_cost
        key = (sid, pid)
        net_pos = sim_stock[key] + in_transit_qty[key]
        if net_pos <= sim_rop[key]:
            pack = max(1, prod_map[pid].pack_size)
            deficit = max(pack, (sim_rop[key] + pack) - net_pos)
            order_qty = int(math.ceil(deficit / pack) * pack)
            pending_arrivals[key].append((now_min + lead_time_min, order_qty))
            pending_arrivals[key].sort(key=lambda x: x[0])
            in_transit_qty[key] += order_qty
            replenishment_batches += 1
            replenished_units += order_qty
            replenishment_cost += RESTOCK_DROP_FEE_INR

    for order in orders:
        now = order.created_min
        sid = order.dark_store_id
        total_order_lines += len(order.lines)

        for pid, _ in order.lines:
            _flush_arrivals(sid, pid, now)

        primary_missing = [
            (pid, qty) for pid, qty in order.lines if sim_stock[(sid, pid)] < qty
        ]

        assigned_store_id = sid
        extra_km = 0.0
        extra_delay_min = 0.0

        if primary_missing:
            stockout_lines += len(primary_missing)
            for pid, _ in primary_missing:
                _maybe_trigger_reactive_reorder(sid, pid, now)

            reroute_found = False
            for nbr_id, nbr_dist_km in neighbors[sid]:
                for pid, _ in order.lines:
                    _flush_arrivals(nbr_id, pid, now)
                if all(sim_stock[(nbr_id, pid)] >= qty for pid, qty in order.lines):
                    assigned_store_id = nbr_id
                    extra_km = nbr_dist_km
                    extra_delay_min = nbr_dist_km / RIDER_SPEED_KM_PER_MIN
                    reroute_found = True
                    break

            if not reroute_found:
                cancelled_stockout_orders += 1
                continue

        for pid, qty in order.lines:
            sim_stock[(assigned_store_id, pid)] -= qty
            _maybe_trigger_reactive_reorder(assigned_store_id, pid, now)

        if collect_routed_orders is not None:
            collect_routed_orders.append(
                (
                    SimOrder(
                        order_idx=order.order_idx,
                        customer_id=order.customer_id,
                        created_min=order.created_min,
                        dark_store_id=assigned_store_id,
                        distance_km=order.distance_km + extra_km,
                        lines=order.lines,
                    ),
                    extra_km,
                )
            )

        heap = rider_heaps[assigned_store_id]
        rider_free_at = heapq.heappop(heap)
        dispatch_wait = max(0.0, rider_free_at - now)
        pick_pack = PICK_PACK_BASE_MIN + 0.15 * len(order.lines)
        one_way_travel = (order.distance_km / RIDER_SPEED_KM_PER_MIN) + extra_delay_min
        total_deliv = dispatch_wait + pick_pack + one_way_travel
        round_trip = pick_pack + 2.0 * one_way_travel + HANDOVER_MIN
        heapq.heappush(heap, now + dispatch_wait + round_trip)

        delivery_times.append(total_deliv)
        if extra_delay_min > 0:
            rerouted_orders += 1
            reroute_delays.append(extra_delay_min)

        fulfilled_orders += 1
        split_fee = STOCKOUT_SPLIT_PENALTY_INR if extra_km > 0 else 0.0
        delivery_cost_total += (
            BASE_DELIVERY_COST_INR + COST_PER_KM_INR * (order.distance_km + extra_km) + split_fee
        )

    dispatch_loop_ms = round((time.perf_counter() - t_dispatch_start) * 1000.0, 2)

    sku_actual_daily: dict[tuple[int, int], float] = {}
    for o in orders:
        for pid, qty in o.lines:
            sku_actual_daily[(o.dark_store_id, pid)] = sku_actual_daily.get((o.dark_store_id, pid), 0.0) + qty

    holding_cost_total = 0.0
    wastage_units = 0
    wastage_cost = 0.0

    for s in stores:
        for p in products:
            key = (s.id, p.id)
            # Flush remaining arrivals up to end of day so holding & wastage include all received units
            _flush_arrivals(s.id, p.id, 960.0)
            avg_units = 0.5 * (initial_stock_snapshot[key] + max(0, sim_stock[key]))
            unit_wholesale = p.price_inr * WHOLESALE_COST_RATIO
            holding_cost_total += avg_units * unit_wholesale * HOLDING_COST_RATE_PER_DAY

            if p.shelf_life_days <= 4:
                leftover = max(0, sim_stock[key])
                expected_next = sku_actual_daily.get(key, 0.0)
                excess = max(0, int(round(leftover - expected_next * 0.60)))
                if excess > 0:
                    spoil_units = max(0, int(round(excess * 0.25)))
                    wastage_units += spoil_units
                    wastage_cost += spoil_units * unit_wholesale

    n_total = len(orders)
    avg_deliv = float(np.mean(delivery_times)) if delivery_times else 0.0
    p95_deliv = float(np.percentile(delivery_times, 95)) if delivery_times else 0.0
    # On-time rate computed over ALL placed orders (cancelled/unfulfilled count as NOT on-time!)
    on_time_count = sum(1 for dt in delivery_times if dt <= SLA_MINUTES)
    on_time_rate = on_time_count / max(n_total, 1)

    avg_reroute_portion = (sum(reroute_delays) / len(delivery_times)) if delivery_times else 0.0
    rider_hours = len(stores) * riders_per_store * 16.0
    orders_per_rider_hr = fulfilled_orders / max(rider_hours, 1.0)

    stockout_rate = stockout_lines / max(total_order_lines, 1)
    fill_rate = 1.0 - stockout_rate
    total_ops_cost = delivery_cost_total + replenishment_cost + holding_cost_total + wastage_cost
    cost_per_order = total_ops_cost / max(fulfilled_orders, 1)

    return ModeKPIs(
        mode=mode,
        total_orders=n_total,
        fulfilled_orders=fulfilled_orders,
        rerouted_orders=rerouted_orders,
        cancelled_stockout_orders=cancelled_stockout_orders,
        total_order_lines=total_order_lines,
        stockout_lines=stockout_lines,
        stockout_rate=round(stockout_rate, 4),
        item_fill_rate=round(fill_rate, 4),
        avg_delivery_time_min=round(avg_deliv, 2),
        p95_delivery_time_min=round(p95_deliv, 2),
        on_time_sla_rate=round(on_time_rate, 4),
        reroute_delay_portion_min=round(avg_reroute_portion, 2),
        orders_per_rider_hour=round(orders_per_rider_hr, 2),
        replenishment_batches=replenishment_batches,
        replenished_units=replenished_units,
        wastage_units=wastage_units,
        wastage_cost_inr=round(wastage_cost, 2),
        holding_cost_inr=round(holding_cost_total, 2),
        replenishment_cost_inr=round(replenishment_cost, 2),
        delivery_cost_inr=round(delivery_cost_total, 2),
        cost_per_order_inr=round(cost_per_order, 2),
        dispatch_loop_ms=dispatch_loop_ms,
    )


def measure_forecast_lookup_latency(
    db: Session,
    as_of_date: date | None = None,
    n_concurrent_orders: int = 550,
) -> dict[str, float | int | bool]:
    """
    Measure ONLY DB forecast batch read + in-memory lookup latency across 550 concurrent
    order line placements (distinct from rider dispatch timing).
    """
    t0 = time.perf_counter()
    target_date = as_of_date or db.execute(select(func.max(InventoryForecast.forecast_date))).scalar_one()
    fc_rows = []
    if target_date is not None:
        fc_rows = db.execute(
            select(
                InventoryForecast.dark_store_id,
                InventoryForecast.product_id,
                InventoryForecast.recommended_replenishment,
                InventoryForecast.risk_level,
            ).where(
                InventoryForecast.forecast_date == target_date,
                InventoryForecast.horizon_hours == 24,
            )
        ).all()
    fc_lookup = {(int(s), int(p)): (int(r), str(rl)) for s, p, r, rl in fc_rows}
    db_fetch_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    keys = list(fc_lookup.keys())
    decisions = 0
    if keys:
        for i in range(n_concurrent_orders):
            _ = fc_lookup[keys[i % len(keys)]]
            decisions += 1
    lookup_eval_ms = (time.perf_counter() - t1) * 1000.0
    total_ms = db_fetch_ms + lookup_eval_ms

    return {
        "concurrent_orders_evaluated": decisions,
        "db_fetch_ms": round(db_fetch_ms, 2),
        "lookup_eval_ms": round(lookup_eval_ms, 2),
        "forecast_lookup_total_ms": round(total_ms, 2),
        "under_2000ms_target": total_ms < 2000.0,
    }


def _pct_delta(new_v: float, old_v: float) -> float:
    if abs(old_v) < 1e-9:
        return 0.0
    return round(((new_v - old_v) / old_v) * 100.0, 2)


def _compute_deltas(new_res: ModeKPIs, ref_res: ModeKPIs) -> dict:
    deliv_pct = _pct_delta(new_res.avg_delivery_time_min, ref_res.avg_delivery_time_min)
    sla_pct = _pct_delta(new_res.on_time_sla_rate, ref_res.on_time_sla_rate)
    cost_pct = _pct_delta(new_res.cost_per_order_inr, ref_res.cost_per_order_inr)
    stockout_pct = _pct_delta(new_res.stockout_rate, ref_res.stockout_rate)
    meets_speed_or_sla = (deliv_pct <= -15.0) or (sla_pct >= 20.0)
    meets_cost_guardrail = cost_pct <= 0.0
    return {
        "avg_delivery_time_pct_change": deliv_pct,
        "on_time_sla_pct_change": sla_pct,
        "stockout_rate_pct_change": stockout_pct,
        "cost_per_order_pct_change": cost_pct,
        "meets_delivery_or_sla_target": meets_speed_or_sla,
        "meets_cost_guardrail": meets_cost_guardrail,
        "meets_overall_ps_target": meets_speed_or_sla and meets_cost_guardrail,
    }


def run_scenario_comparison(
    db: Session,
    seed: int = 100,
    scenario: str = "normal",
    mode: str = "all",
    as_of_date: date | None = None,
) -> dict:
    if scenario not in SCENARIOS:
        raise ValueError(f"Unsupported scenario '{scenario}'. Expected one of {SCENARIOS}.")
    if mode not in (*MODES, "both", "all"):
        raise ValueError("mode must be 'baseline', 'store_level_proactive', 'predictive', 'both', or 'all'.")

    ctx = _load_engine_context(db, as_of_date=as_of_date)
    if not ctx["stores"] or not ctx["products"]:
        raise RuntimeError("Database has no stores or products. Seed Feature 02 data first.")

    orders = generate_causal_sim_day_orders(
        db,
        seed=seed,
        scenario=scenario,
        as_of_date=ctx["as_of_date"],
        history_days=ctx["history_days"],
    )
    latency_info = measure_forecast_lookup_latency(db, as_of_date=ctx["as_of_date"], n_concurrent_orders=550)

    run_modes = (
        list(MODES)
        if mode == "all"
        else (["baseline", "predictive"] if mode == "both" else [mode])
    )

    mode_results = {m: _simulate_mode(m, orders, ctx, scenario) for m in run_modes}
    baseline_res = mode_results.get("baseline")
    proactive_res = mode_results.get("store_level_proactive")
    predictive_res = mode_results.get("predictive")

    deltas = _compute_deltas(predictive_res, baseline_res) if (predictive_res and baseline_res) else None
    deltas_vs_proactive = (
        _compute_deltas(predictive_res, proactive_res) if (predictive_res and proactive_res) else None
    )
    proactive_vs_baseline = (
        _compute_deltas(proactive_res, baseline_res) if (proactive_res and baseline_res) else None
    )

    return {
        "seed": seed,
        "as_of_date": ctx["as_of_date"].isoformat(),
        "historical_mean_placed_orders_per_day": ctx["historical_mean_placed_orders_per_day"],
        "historical_mean_delivered_orders_per_day": ctx["historical_mean_delivered_orders_per_day"],
        "scenario": scenario,
        "stores": len(ctx["stores"]),
        "skus": len(ctx["products"]),
        "riders": len(ctx["stores"])
        * (
            DISRUPTION_RIDERS_PER_STORE
            if scenario in ("disruption", "surge_and_disruption")
            else BASE_RIDERS_PER_STORE
        ),
        "simulated_orders": len(orders),
        "unique_customers_ordering": len({o.customer_id for o in orders}),
        "latency": latency_info,
        "baseline": baseline_res.__dict__ if baseline_res else None,
        "store_level_proactive": proactive_res.__dict__ if proactive_res else None,
        "predictive": predictive_res.__dict__ if predictive_res else None,
        "deltas": deltas,
        "deltas_vs_store_level_proactive": deltas_vs_proactive,
        "proactive_vs_baseline": proactive_vs_baseline,
    }


def _agg_stats(values: list[float]) -> dict[str, float]:
    arr = np.array(values, dtype=float)
    return {
        "mean": round(float(np.mean(arr)), 4),
        "std": round(float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0, 4),
        "min": round(float(np.min(arr)), 4),
        "max": round(float(np.max(arr)), 4),
    }


def run_multi_seed_scenario(
    db: Session,
    seeds: list[int],
    scenario: str,
    mode: str = "all",
    as_of_date: date | None = None,
) -> dict:
    """Run a scenario across multiple held-out seeds and aggregate mean, std, min, max."""
    runs = [
        run_scenario_comparison(db, seed=s, scenario=scenario, mode=mode, as_of_date=as_of_date)
        for s in seeds
    ]

    def _collect_mode(key: str) -> dict[str, dict[str, float]] | None:
        items = [r[key] for r in runs if r.get(key) is not None]
        if not items:
            return None
        numeric_fields = [
            "total_orders",
            "fulfilled_orders",
            "rerouted_orders",
            "cancelled_stockout_orders",
            "stockout_rate",
            "item_fill_rate",
            "avg_delivery_time_min",
            "p95_delivery_time_min",
            "on_time_sla_rate",
            "orders_per_rider_hour",
            "replenishment_batches",
            "replenished_units",
            "wastage_units",
            "wastage_cost_inr",
            "holding_cost_inr",
            "replenishment_cost_inr",
            "cost_per_order_inr",
            "dispatch_loop_ms",
        ]
        return {f: _agg_stats([float(it[f]) for it in items]) for f in numeric_fields}

    def _collect_deltas(key: str) -> tuple[dict | None, int]:
        items = [r[key] for r in runs if r.get(key) is not None]
        if not items:
            return None, 0
        fields = [
            "avg_delivery_time_pct_change",
            "on_time_sla_pct_change",
            "stockout_rate_pct_change",
            "cost_per_order_pct_change",
        ]
        stats = {f: _agg_stats([float(d[f]) for d in items]) for f in fields}
        passes = sum(1 for d in items if d["meets_overall_ps_target"])
        return stats, passes

    delta_stats, pass_count = _collect_deltas("deltas")
    delta_vs_proactive_stats, pass_vs_proactive = _collect_deltas("deltas_vs_store_level_proactive")
    proactive_vs_baseline_stats, proactive_pass_count = _collect_deltas("proactive_vs_baseline")

    lat_ms = _agg_stats([float(r["latency"]["forecast_lookup_total_ms"]) for r in runs])

    return {
        "scenario": scenario,
        "seeds": seeds,
        "num_seeds": len(seeds),
        "historical_mean_placed_orders_per_day": runs[0]["historical_mean_placed_orders_per_day"],
        "historical_mean_delivered_orders_per_day": runs[0]["historical_mean_delivered_orders_per_day"],
        "stores": runs[0]["stores"],
        "skus": runs[0]["skus"],
        "riders": runs[0]["riders"],
        "simulated_orders_stats": _agg_stats([float(r["simulated_orders"]) for r in runs]),
        "unique_customers_stats": _agg_stats([float(r["unique_customers_ordering"]) for r in runs]),
        "forecast_lookup_550_orders_ms": lat_ms,
        "baseline_stats": _collect_mode("baseline"),
        "store_level_proactive_stats": _collect_mode("store_level_proactive"),
        "predictive_stats": _collect_mode("predictive"),
        "delta_stats": delta_stats,
        "delta_vs_proactive_stats": delta_vs_proactive_stats,
        "proactive_vs_baseline_stats": proactive_vs_baseline_stats,
        "ps_target_pass_count": pass_count,
        "ps_target_pass_rate": round(pass_count / max(len(seeds), 1), 4),
        "meets_ps_target_majority": pass_count > len(seeds) / 2.0,
        "proactive_ps_target_pass_count": proactive_pass_count,
        "predictive_beats_proactive_pass_count": pass_vs_proactive,
        "per_seed_runs": runs,
    }
