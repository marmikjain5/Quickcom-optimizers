"""Multi-seed scenario runner and PS KPI comparison helper for Feature 04."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig
from app.delivery.models import CustomerLocation
from app.delivery.roadnet import load_road_graph_from_db
from app.delivery.sim import MODES, SCENARIOS, SimMode, benchmark_500_concurrent_decision_latency, run_single_simulation
from app.models.core import Order
from app.sim_world import generate_causal_sim_day_orders


KPI_KEYS = (
    "fleet_size",
    "avg_delivery_time_min",
    "p90_delivery_time_min",
    "avg_queue_wait_min",
    "queue_wait_share_pct",
    "on_time_rate_pct",
    "sla_breach_count",
    "cost_per_order_inr",
    "at_risk_recovered_pct",
    "reassignment_success_rate_pct",
    "reassignments_per_order",
    "reroutes_per_order",
    "escalations_per_order",
    "avg_eta_improvement_s",
    "rider_utilization_pct",
    "orders_per_rider_hour",
    "orders_per_active_rider_hour",
    "rider_workload_gini",
    "safety_violations",
    "duplicate_assignments",
    "eta_mae_placement_min",
    "eta_mae_placement_undisrupted_min",
    "eta_mae_placement_disrupted_min",
    "eta_mae_dispatch_min",
    "eta_mae_dispatch_undisrupted_min",
    "eta_mae_dispatch_disrupted_min",
    "eta_mae_min",
    "eta_mae_undisrupted_min",
    "eta_mae_disrupted_min",
    "detection_time_mean_ms",
    "decision_time_mean_ms",
    "decision_time_p95_ms",
    "decision_time_max_ms",
)


def _stats(vals: list[float]) -> dict[str, float]:
    arr = np.array(vals, dtype=float)
    return {
        "mean": round(float(np.mean(arr)), 3),
        "std": round(float(np.std(arr)), 3),
        "min": round(float(np.min(arr)), 3),
        "max": round(float(np.max(arr)), 3),
    }


def evaluate_ps_targets(base: dict, prop: dict) -> dict:
    """Evaluate PS targets honestly on absolute/mean KPIs."""
    dt_reduction_pct = (
        100.0 * (base["avg_delivery_time_min"] - prop["avg_delivery_time_min"]) / max(1e-6, base["avg_delivery_time_min"])
    )
    ot_gain_rel_pct = (
        100.0 * (prop["on_time_rate_pct"] - base["on_time_rate_pct"]) / max(1e-6, base["on_time_rate_pct"])
        if base["on_time_rate_pct"] > 0
        else 0.0
    )
    ot_gain_pp = prop["on_time_rate_pct"] - base["on_time_rate_pct"]
    cost_delta_pct = (
        100.0 * (prop["cost_per_order_inr"] - base["cost_per_order_inr"]) / max(1e-6, base["cost_per_order_inr"])
    )

    delivery_or_ontime_pass = (dt_reduction_pct >= 15.0) or (ot_gain_rel_pct >= 20.0)
    cost_not_higher_pass = prop["cost_per_order_inr"] <= base["cost_per_order_inr"]
    eta_mae_pass = prop["eta_mae_min"] < 2.0
    safety_pass = prop["safety_violations"] == 0 and prop["duplicate_assignments"] == 0

    return {
        "delivery_time_reduction_pct": round(dt_reduction_pct, 2),
        "on_time_relative_gain_pct": round(ot_gain_rel_pct, 2),
        "on_time_pp_gain": round(ot_gain_pp, 2),
        "cost_delta_pct": round(cost_delta_pct, 2),
        "delivery_or_ontime_pass": delivery_or_ontime_pass,
        "cost_not_higher_pass": cost_not_higher_pass,
        "eta_mae_under_2min_pass": eta_mae_pass,
        "zero_violations_pass": safety_pass,
        "overall_ps_kpi_pass": bool(delivery_or_ontime_pass and cost_not_higher_pass and safety_pass),
    }


def run_scenario_matrix(
    db: Session,
    *,
    scenarios: Sequence[str] = SCENARIOS,
    modes: Sequence[SimMode] = MODES,
    seeds: Sequence[int] = (42,),
    rescue_delay_minutes: float = 15.0,
) -> dict:
    """Run all requested (scenario, mode, seed) triples and summarize mean/std/min/max."""
    graph = load_road_graph_from_db(db)
    clocs = db.execute(select(CustomerLocation)).scalars().all()
    customer_nodes = {c.customer_id: c.node_id for c in clocs}

    max_dt = db.execute(select(func.max(Order.ordered_at))).scalar_one_or_none()
    as_of_date = max_dt.date() if max_dt is not None else date.today()

    cfg = DeliveryConfig(baseline_rescue_delay_s=rescue_delay_minutes * 60.0)

    raw_runs: list[dict] = []
    # Cache order streams per (seed, world_scenario) for speed and exact parity
    order_streams: dict[tuple[int, str], list] = {}

    for seed in seeds:
        for sc in scenarios:
            world_sc = "demand_surge" if sc == "multi_disruption" else "normal"
            if (seed, world_sc) not in order_streams:
                order_streams[(seed, world_sc)] = generate_causal_sim_day_orders(
                    db, seed=seed, scenario=world_sc, as_of_date=as_of_date, history_days=120
                )
            stream = order_streams[(seed, world_sc)]
            for mode in modes:
                res = run_single_simulation(
                    db,
                    seed=seed,
                    scenario=sc,
                    mode=mode,
                    config=cfg,
                    graph=graph,
                    customer_nodes=customer_nodes,
                    orders_cache=stream,
                )
                raw_runs.append(res)

    summary: dict[str, dict] = {}
    for sc in scenarios:
        sc_block: dict[str, dict] = {"modes": {}, "ps_vs_baseline": {}}
        for mode in modes:
            rows = [r for r in raw_runs if r["scenario"] == sc and r["mode"] == mode]
            if not rows:
                continue
            sc_block["modes"][mode] = {
                k: _stats([float(r[k]) for r in rows]) for k in KPI_KEYS
            }
        if "baseline" in sc_block["modes"] and "proposed" in sc_block["modes"]:
            base_means = {k: sc_block["modes"]["baseline"][k]["mean"] for k in KPI_KEYS}
            prop_means = {k: sc_block["modes"]["proposed"][k]["mean"] for k in KPI_KEYS}
            sc_block["ps_vs_baseline"] = evaluate_ps_targets(base_means, prop_means)
        if "baseline" in sc_block["modes"] and "reroute_only" in sc_block["modes"]:
            base_means = {k: sc_block["modes"]["baseline"][k]["mean"] for k in KPI_KEYS}
            rer_means = {k: sc_block["modes"]["reroute_only"][k]["mean"] for k in KPI_KEYS}
            sc_block["reroute_vs_baseline"] = evaluate_ps_targets(base_means, rer_means)
        summary[sc] = sc_block

    return {
        "seeds": list(seeds),
        "rescue_delay_minutes": rescue_delay_minutes,
        "scenarios": list(scenarios),
        "modes": list(modes),
        "raw_runs": raw_runs,
        "summary": summary,
    }
