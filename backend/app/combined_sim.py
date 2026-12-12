"""Combined Features 02 + 04 Simulation Orchestrator.

Per-order store assignment and stock-out/overflow outcomes come directly from
Feature 02's inventory simulation (`_simulate_mode`), and those resulting orders flow
through Feature 04's road-network + safety-gated delivery simulation under ONE shared
cost model (`SHARED_CONFIG`).

Compares identically on held-out seeds 300-309 across Feature 02 scenarios
(normal, demand_surge, disruption, surge_and_disruption):
  1. BASELINE: Feature 02 reactive ROP + Feature 04 static routing & 15m manual rescue.
  2. STORE_PROACTIVE+REROUTE_ONLY: Feature 02 store-level proactive + Feature 04 traffic rerouting.
  3. FULL_SYSTEM: Feature 02 predictive replenishment + Feature 04 full detection/recovery/handover.
"""

from __future__ import annotations

from datetime import date
from typing import Sequence

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG
from app.delivery.models import CustomerLocation
from app.delivery.roadnet import load_road_graph_from_db
from app.delivery.scenarios import evaluate_ps_targets
from app.delivery.sim import run_single_simulation
from app.models.core import Order
from app.predictions.inventory_forecast import InventoryForecastService
from app.predictions.simulator import _load_engine_context, _simulate_mode
from app.shared_config import SHARED_CONFIG
from app.sim_world import SimOrder, generate_causal_sim_day_orders

COMBINED_SCENARIOS = ("normal", "demand_surge", "disruption", "surge_and_disruption")
COMBINED_MODES = ("baseline", "store_proactive_reroute", "full_system")

# Map Feature 02 scenario -> Feature 04 road disruption scenario
_F02_TO_F04_SCENARIO = {
    "normal": "normal",
    "demand_surge": "heavy_traffic",
    "disruption": "vehicle_breakdown",
    "surge_and_disruption": "multi_disruption",
}


def run_combined_single(
    db: Session,
    *,
    seed: int,
    scenario: str,
    mode: str,
    sim_ctx: dict | None = None,
    graph=None,
    customer_nodes: dict[int, int] | None = None,
    orders_raw: list[SimOrder] | None = None,
) -> dict:
    """Execute one combined Feature 02 -> Feature 04 run under SHARED_CONFIG."""
    if scenario not in COMBINED_SCENARIOS:
        raise ValueError(f"Unknown scenario '{scenario}'")
    if mode not in COMBINED_MODES:
        raise ValueError(f"Unknown combined mode '{mode}'")

    max_dt = db.execute(select(func.max(Order.ordered_at))).scalar_one_or_none()
    as_of_date = max_dt.date() if max_dt is not None else date.today()

    if sim_ctx is None:
        sim_ctx = _load_engine_context(db, as_of_date)
    if graph is None:
        graph = load_road_graph_from_db(db)
    if customer_nodes is None:
        clocs = db.execute(select(CustomerLocation)).scalars().all()
        customer_nodes = {c.customer_id: c.node_id for c in clocs}
    if orders_raw is None:
        orders_raw = generate_causal_sim_day_orders(
            db, seed=seed, scenario=scenario, as_of_date=as_of_date, history_days=120
        )

    f02_mode = {
        "baseline": "baseline",
        "store_proactive_reroute": "store_level_proactive",
        "full_system": "predictive",
    }[mode]
    f04_mode = {
        "baseline": "baseline",
        "store_proactive_reroute": "reroute_only",
        "full_system": "proposed",
    }[mode]
    f04_scenario = _F02_TO_F04_SCENARIO[scenario]

    # Step 1: Feature 02 inventory & store-assignment outcomes
    orig_store_by_idx = {o.order_idx: o.dark_store_id for o in orders_raw}
    routed_pairs: list[tuple[SimOrder, float]] = []
    f02_kpi = _simulate_mode(
        f02_mode,
        orders_raw,
        sim_ctx,
        scenario,
        collect_routed_orders=routed_pairs,
    )
    # Keep customer's reachable road-zone dark_store_id for connected Dijkstra routing
    # when overflow pulled stock from an out-of-zone store, while applying full transfer delay & km cost.
    routed_orders: list[SimOrder] = []
    order_extra_delay_s: dict[int, float] = {}
    overflow_extra_km = 0.0
    for ro, ekm in routed_pairs:
        overflow_extra_km += ekm
        prim_sid = orig_store_by_idx[ro.order_idx]
        if ekm > 0.0:
            order_extra_delay_s[ro.order_idx] = (ekm / (24.0 / 60.0)) * 60.0
        routed_orders.append(
            SimOrder(
                order_idx=ro.order_idx,
                customer_id=ro.customer_id,
                created_min=ro.created_min,
                dark_store_id=prim_sid,
                distance_km=ro.distance_km,
                lines=ro.lines,
            )
        )

    # Inventory & split costs (excluding Feature 02's standalone Haversine delivery cost to prevent double counting)
    inventory_cost_inr = (
        f02_kpi.replenishment_cost_inr
        + f02_kpi.holding_cost_inr
        + f02_kpi.wastage_cost_inr
        + f02_kpi.rerouted_orders * SHARED_CONFIG.stockout_split_penalty_inr
        + overflow_extra_km * SHARED_CONFIG.cost_per_km_inr
    )

    # Step 2: Feature 04 road-network + safety-gated delivery simulation on Feature 02 routed orders
    f04_kpi = run_single_simulation(
        db,
        seed=seed,
        scenario=f04_scenario,
        mode=f04_mode,
        config=DEFAULT_CONFIG,
        graph=graph,
        customer_nodes=customer_nodes,
        orders_cache=routed_orders,
        extra_inventory_cost_total_inr=inventory_cost_inr,
        cancelled_stockout_count=f02_kpi.cancelled_stockout_orders,
        rerouted_store_count=f02_kpi.rerouted_orders,
        order_extra_delay_s=order_extra_delay_s,
    )

    return {
        **f04_kpi,
        "combined_scenario": scenario,
        "combined_mode": mode,
        "f02_stockout_rate_pct": round(f02_kpi.stockout_rate * 100.0, 2),
        "f02_item_fill_rate_pct": round(f02_kpi.item_fill_rate * 100.0, 2),
        "f02_wastage_units": f02_kpi.wastage_units,
        "f02_inventory_cost_inr": round(inventory_cost_inr, 2),
    }


def run_combined_benchmark(
    db: Session,
    *,
    scenarios: Sequence[str] = COMBINED_SCENARIOS,
    seeds: Sequence[int] = tuple(range(300, 310)),
) -> dict:
    """Run held-out multi-seed comparison: BASELINE vs STORE_PROACTIVE+REROUTE_ONLY vs FULL_SYSTEM."""
    max_dt = db.execute(select(func.max(Order.ordered_at))).scalar_one_or_none()
    as_of_date = max_dt.date() if max_dt is not None else date.today()
    InventoryForecastService.generate(db, as_of_date=as_of_date)
    sim_ctx = _load_engine_context(db, as_of_date)
    graph = load_road_graph_from_db(db)
    clocs = db.execute(select(CustomerLocation)).scalars().all()
    customer_nodes = {c.customer_id: c.node_id for c in clocs}

    raw_runs: list[dict] = []
    for seed in seeds:
        for sc in scenarios:
            orders_raw = generate_causal_sim_day_orders(
                db, seed=seed, scenario=sc, as_of_date=as_of_date, history_days=120
            )
            for mode in COMBINED_MODES:
                raw_runs.append(
                    run_combined_single(
                        db,
                        seed=seed,
                        scenario=sc,
                        mode=mode,
                        sim_ctx=sim_ctx,
                        graph=graph,
                        customer_nodes=customer_nodes,
                        orders_raw=orders_raw,
                    )
                )

    keys = (
        "avg_delivery_time_min",
        "on_time_rate_pct",
        "cost_per_order_inr",
        "f02_stockout_rate_pct",
        "f02_item_fill_rate_pct",
        "cancelled_stockout_orders",
        "rerouted_store_orders",
        "f02_wastage_units",
        "eta_mae_placement_min",
        "eta_mae_dispatch_min",
        "rider_utilization_pct",
        "queue_wait_share_pct",
        "orders_per_rider_hour",
        "safety_violations",
        "duplicate_assignments",
    )

    summary: dict[str, dict] = {}
    for sc in scenarios:
        sc_block: dict[str, dict] = {"modes": {}}
        for mode in COMBINED_MODES:
            rows = [r for r in raw_runs if r["combined_scenario"] == sc and r["combined_mode"] == mode]
            sc_block["modes"][mode] = {
                k: {
                    "mean": round(float(np.mean([r[k] for r in rows])), 3),
                    "std": round(float(np.std([r[k] for r in rows])), 3),
                    "min": round(float(np.min([r[k] for r in rows])), 3),
                    "max": round(float(np.max([r[k] for r in rows])), 3),
                }
                for k in keys
            }
        base_m = {k: sc_block["modes"]["baseline"][k]["mean"] for k in keys}
        base_m["eta_mae_min"] = base_m["eta_mae_dispatch_min"]
        pro_m = {k: sc_block["modes"]["store_proactive_reroute"][k]["mean"] for k in keys}
        pro_m["eta_mae_min"] = pro_m["eta_mae_dispatch_min"]
        full_m = {k: sc_block["modes"]["full_system"][k]["mean"] for k in keys}
        full_m["eta_mae_min"] = full_m["eta_mae_dispatch_min"]

        sc_block["proactive_reroute_vs_baseline"] = evaluate_ps_targets(base_m, pro_m)
        sc_block["full_vs_baseline"] = evaluate_ps_targets(base_m, full_m)
        sc_block["full_vs_proactive_reroute"] = evaluate_ps_targets(pro_m, full_m)
        summary[sc] = sc_block

    return {
        "seeds": list(seeds),
        "scenarios": list(scenarios),
        "modes": list(COMBINED_MODES),
        "raw_runs": raw_runs,
        "summary": summary,
    }
