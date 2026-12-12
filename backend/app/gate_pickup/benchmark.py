"""Feature 06 comparison runner: baseline vs proposed (without #6) vs proposed + #6.

Same seeds, same order stream, same disruptions and same customer draws in every mode. Results
are aggregated across seeds (mean/std/min/max) and scored with the team's shared PS-target check
(:func:`app.delivery.scenarios.evaluate_ps_targets`).
"""

from __future__ import annotations

import csv
import json
import time
from dataclasses import replace
from pathlib import Path
from typing import Sequence

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery.models import CustomerLocation
from app.delivery.roadnet import load_road_graph_from_db
from app.delivery.scenarios import evaluate_ps_targets
from app.gate_pickup.batching_adapter import BatchCandidate, StoreLocation, group_orders
from app.gate_pickup.config import GatePickupConfig, load_config
from app.gate_pickup.priority import PriorityOption, decide_priority_dispatch
from app.gate_pickup.sim import F06_MODES, F06_SCENARIOS, load_world, run_f06_simulation
from app.gate_pickup.stops import TripOrder, plan_trip

# Wall-clock timings legitimately differ between runs; everything else must be bit-identical.
TIMING_KEYS = ("decision_time_mean_ms", "decision_time_p95_ms", "decision_time_max_ms")

SUMMARY_KEYS = (
    "avg_delivery_time_min",
    "p90_delivery_time_min",
    "on_time_rate_pct",
    "cost_per_order_inr",
    "cost_per_order_net_of_priority_fee_inr",
    "priority_fee_revenue_inr",
    "orders_per_rider_hour",
    "orders_per_busy_rider_hour",
    "rider_utilization_pct",
    "avg_orders_per_trip",
    "avg_stops_per_trip",
    "gate_stops",
    "gate_parcels_per_stop",
    "rider_minutes_saved_by_gate_handover",
    "customer_gate_collect_wait_avg_min",
    "priority_share_pct",
    "priority_declined_cap",
    "priority_dedicated_trips",
    "failed_orders",
    "eta_mae_min",
    "decision_time_mean_ms",
    "decision_time_max_ms",
    "max_concurrent_active_orders",
    "safety_violations",
    "duplicate_assignments",
    "max_rider_speed_kmph",
    "max_ride_minutes_since_break",
    "gate_codes_ops_flagged",
)
CLASS_KEYS = ("normal", "priority", "gate_pickup")


def strip_timing(result: dict) -> dict:
    return {k: v for k, v in result.items() if k not in TIMING_KEYS}


def _stats(vals: list[float]) -> dict:
    arr = np.asarray(vals, dtype=float)
    return {
        "mean": round(float(arr.mean()), 3),
        "std": round(float(arr.std()), 3),
        "min": round(float(arr.min()), 3),
        "max": round(float(arr.max()), 3),
    }


def sla_breaches_avoided(proposed: dict, with_f06: dict) -> dict:
    """Order-level comparison on identical orders: what did Feature 06 change?"""
    a, b = proposed["order_outcomes"], with_f06["order_outcomes"]
    common = set(a) & set(b)
    prio = [i for i in common if b[i]["class"] == "priority"]
    return {
        "priority_orders": len(prio),
        "priority_breaches_avoided": sum(1 for i in prio if b[i]["on_time"] and not a[i]["on_time"]),
        "priority_new_breaches": sum(1 for i in prio if a[i]["on_time"] and not b[i]["on_time"]),
        "all_orders_breaches_avoided": sum(1 for i in common if b[i]["on_time"] and not a[i]["on_time"]),
        "all_orders_new_breaches": sum(1 for i in common if a[i]["on_time"] and not b[i]["on_time"]),
    }


def run_f06_comparison(
    db: Session,
    *,
    seeds: Sequence[int] = tuple(range(300, 310)),
    scenarios: Sequence[str] = F06_SCENARIOS,
    config: GatePickupConfig | None = None,
    progress: bool = False,
) -> dict:
    # The comparison always needs the flag ON for the proposed_f06 arm; the other arms ignore it.
    cfg = replace(config or load_config(), enabled=True)
    graph = load_road_graph_from_db(db)
    customer_nodes = {c.customer_id: c.node_id for c in db.execute(select(CustomerLocation)).scalars().all()}

    raw_runs: list[dict] = []
    breach_rows: list[dict] = []
    for sc in scenarios:
        for seed in seeds:
            world = load_world(db, seed=seed, scenario=sc, config=cfg, graph=graph, customer_nodes=customer_nodes)
            by_mode = {}
            for mode in F06_MODES:
                t0 = time.perf_counter()
                res = run_f06_simulation(None, mode=mode, config=cfg, world=world, include_order_outcomes=True)
                res["wall_time_s"] = round(time.perf_counter() - t0, 2)
                by_mode[mode] = res
                if progress:
                    print(
                        f"[{sc} seed={seed} {mode}] avg={res['avg_delivery_time_min']:.2f}m "
                        f"ot={res['on_time_rate_pct']:.1f}% cost=Rs.{res['cost_per_order_inr']:.2f} "
                        f"({res['wall_time_s']}s)",
                        flush=True,
                    )
            breach_rows.append({"scenario": sc, "seed": seed, **sla_breaches_avoided(by_mode["proposed"], by_mode["proposed_f06"])})
            for res in by_mode.values():
                res.pop("order_outcomes", None)
                raw_runs.append(res)

    summary: dict[str, dict] = {}
    for sc in scenarios:
        block: dict = {"modes": {}}
        for mode in F06_MODES:
            rows = [r for r in raw_runs if r["scenario"] == sc and r["mode"] == mode]
            m = {k: _stats([r[k] for r in rows]) for k in SUMMARY_KEYS}
            m["delivery_by_class"] = {
                c: {k: _stats([r["delivery_by_class"][c][k] for r in rows]) for k in ("count", "avg_min", "p90_min", "on_time_pct")}
                for c in CLASS_KEYS
            }
            block["modes"][mode] = m
        means = {mode: {k: block["modes"][mode][k]["mean"] for k in SUMMARY_KEYS} for mode in F06_MODES}
        block["proposed_vs_baseline"] = evaluate_ps_targets(means["baseline"], means["proposed"])
        block["f06_vs_baseline"] = evaluate_ps_targets(means["baseline"], means["proposed_f06"])
        block["f06_vs_proposed"] = evaluate_ps_targets(means["proposed"], means["proposed_f06"])
        rows = [b for b in breach_rows if b["scenario"] == sc]
        block["sla_breaches_avoided_by_f06"] = {
            k: _stats([b[k] for b in rows]) for k in rows[0] if k not in ("scenario", "seed")
        }
        summary[sc] = block

    return {
        "feature": "06_priority_gate_pickup",
        "seeds": list(seeds),
        "scenarios": list(scenarios),
        "modes": list(F06_MODES),
        "config": _config_dict(cfg),
        "summary": summary,
        "sla_breaches_avoided_by_seed": breach_rows,
        "raw_runs": raw_runs,
    }


def _config_dict(cfg: GatePickupConfig) -> dict:
    out = {}
    for k, v in cfg.__dict__.items():
        if hasattr(v, "low") and hasattr(v, "high"):
            out[k] = {"low": v.low, "high": v.high}
        elif isinstance(v, tuple):
            out[k] = list(v)
        else:
            out[k] = v
    return out


def benchmark_decision_latency(
    db: Session | None = None,
    *,
    active_orders: int = 520,
    seed: int = 42,
    config: GatePickupConfig | None = None,
    world=None,
) -> dict:
    """Per-order decision latency with ``active_orders`` concurrently queued at one store.

    Times exactly the Feature 06 dispatch decision path for each order: priority option evaluation +
    batching-engine grouping over the planner window + trip planning with merged gate stops.
    """
    cfg = replace(config or load_config(), enabled=True)
    if world is None:
        world = load_world(db, seed=seed, scenario="surge_and_disruption", config=cfg)
    g = world.graph
    store_id = world.stores[0].id
    hub = g.store_hub_nodes[store_id]
    store = StoreLocation(store_id, *g.node_coords(hub))
    pool = [o for o in world.raw_orders]
    queue = []
    for i in range(active_orders):
        so = pool[i % len(pool)]
        node = world.customer_nodes.get(so.customer_id, hub)
        soc = world.societies.for_node(node)
        queue.append((i, so.created_min, node, soc))

    lat_ms: list[float] = []
    for i, created, node, soc in queue:
        t0 = time.perf_counter()
        opts = [
            PriorityOption("FIRST_IN_BATCH", 1, created + 8.0, 4.0, True, True),
            PriorityOption("DEDICATED", 2, created + 7.0, 35.0, True, True),
        ]
        decide_priority_dispatch(promised_min=created + 10.0, options=opts, sla_breach_penalty_inr=15.0, config=cfg)
        window = queue[i : i + cfg.planner_queue_window] or queue[:1]
        cands = [
            BatchCandidate(j, c, *g.node_coords(n), s.society_id if s else None, 1.5, bool(s and s.offers_gate_pickup))
            for j, c, n, s in window
        ]
        groups = group_orders(cands, store, cfg)
        grp = next((gg for gg in groups if i in gg), [i])
        trip = [
            TripOrder(j, queue[j][2], queue[j][3].society_id if queue[j][3] else None,
                      queue[j][3].gate_node_id if queue[j][3] else None, bool(queue[j][3] and queue[j][3].offers_gate_pickup),
                      j == i, 4.5, 4.5, 1.0)
            for j in grp
        ]
        plan_trip(trip, start_node=hub, end_node=hub, start_min=created, graph=g, config=cfg)
        lat_ms.append((time.perf_counter() - t0) * 1000.0)

    return {
        "active_orders": active_orders,
        "mean_ms": round(float(np.mean(lat_ms)), 3),
        "p95_ms": round(float(np.percentile(lat_ms, 95)), 3),
        "max_ms": round(float(np.max(lat_ms)), 3),
        "target_ms": 2000.0,
        "pass": bool(np.max(lat_ms) < 2000.0),
    }


# ----------------------------------------------------------------------------- export
MODE_LABEL = {"baseline": "BASELINE", "proposed": "PROPOSED (no #6)", "proposed_f06": "PROPOSED + #6"}


def write_outputs(result: dict, latency: dict, out_dir: Path, combined_json: Path | None = None) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {**result, "decision_latency_benchmark": latency}
    paths = {"json": out_dir / "scenario_results.json", "csv": out_dir / "scenario_results.csv", "md": out_dir / "scenario_results.md"}
    paths["json"].write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # CSV: one row per (scenario, mode) with mean KPIs, flattened per class
    with paths["csv"].open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        cls_cols = [f"{c}_{k}" for c in CLASS_KEYS for k in ("avg_min", "p90_min", "on_time_pct")]
        w.writerow(["scenario", "mode", *SUMMARY_KEYS, *cls_cols])
        for sc, block in result["summary"].items():
            for mode, m in block["modes"].items():
                cls_vals = [m["delivery_by_class"][c][k]["mean"] for c in CLASS_KEYS for k in ("avg_min", "p90_min", "on_time_pct")]
                w.writerow([sc, mode, *[m[k]["mean"] for k in SUMMARY_KEYS], *cls_vals])

    paths["md"].write_text(render_markdown(result, latency), encoding="utf-8")

    if combined_json is not None and combined_json.exists():
        # Add (never overwrite other features') a top-level "feature06" block to the shared results file.
        data = json.loads(combined_json.read_text(encoding="utf-8"))
        data["feature06"] = {
            "seeds": result["seeds"],
            "scenarios": result["scenarios"],
            "modes": result["modes"],
            "summary": result["summary"],
            "decision_latency_benchmark": latency,
            "source": "backend/scripts/run_scenarios_feature06.py",
        }
        combined_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
        paths["combined"] = combined_json
    return paths


def render_markdown(result: dict, latency: dict) -> str:
    seeds = result["seeds"]
    lines = [
        "# Feature 06 - Priority Delivery & Society Gate Pickup: scenario results",
        "",
        f"MEASURED in the reproducible Feature 06 simulator on seeds `{seeds[0]}-{seeds[-1]}` "
        f"({len(seeds)} seeds; mean +/- std across seeds). Regenerate with "
        f"`python scripts/run_scenarios_feature06.py --seed-start {seeds[0]} --num-seeds {len(seeds)}`.",
        "",
    ]
    for sc, block in result["summary"].items():
        lines += [f"## Scenario `{sc}`", ""]
        lines += [
            "| KPI | " + " | ".join(MODE_LABEL[m] for m in result["modes"]) + " |",
            "|---|" + "---:|" * len(result["modes"]),
        ]

        def row(label, key, fmt="{:.2f}", std=True, block=block, lines=lines):
            cells = []
            for mode in result["modes"]:
                s = block["modes"][mode][key]
                cells.append(fmt.format(s["mean"]) + (f" +/- {s['std']:.2f}" if std else ""))
            lines.append(f"| {label} | " + " | ".join(cells) + " |")

        def crow(label, cls, key, fmt="{:.2f}", block=block, lines=lines):
            cells = []
            for mode in result["modes"]:
                s = block["modes"][mode]["delivery_by_class"][cls]
                cells.append(fmt.format(s[key]["mean"]) if s["count"]["mean"] > 0 else "-")
            lines.append(f"| {label} | " + " | ".join(cells) + " |")

        row("Avg delivery time (min)", "avg_delivery_time_min")
        row("P90 delivery time (min)", "p90_delivery_time_min")
        row("On-time within 10-min SLA (%)", "on_time_rate_pct")
        crow("  Avg / normal orders (min)", "normal", "avg_min")
        crow("  Avg / priority orders (min)", "priority", "avg_min")
        crow("  Avg / gate-pickup orders (min)", "gate_pickup", "avg_min")
        crow("  P90 / priority orders (min)", "priority", "p90_min")
        crow("  P90 / gate-pickup orders (min)", "gate_pickup", "p90_min")
        crow("  On-time / priority orders (%)", "priority", "on_time_pct")
        crow("  On-time / gate-pickup orders (%)", "gate_pickup", "on_time_pct")
        row("Cost per order, gross (INR)", "cost_per_order_inr")
        row("Cost per order, net of priority fee (INR)", "cost_per_order_net_of_priority_fee_inr")
        row("Orders per scheduled rider-hour", "orders_per_rider_hour", std=False)
        row("Orders per busy rider-hour (riding + handover)", "orders_per_busy_rider_hour")
        row("Rider utilisation (%)", "rider_utilization_pct")
        row("Avg orders per trip", "avg_orders_per_trip")
        row("Avg stops per trip", "avg_stops_per_trip")
        row("Gate handover stops per day", "gate_stops", "{:.0f}", std=False)
        row("Parcels per gate stop", "gate_parcels_per_stop", std=False)
        row("Rider minutes saved by gate handovers", "rider_minutes_saved_by_gate_handover", "{:.0f}")
        row("Customer gate collection wait (min, not rider time)", "customer_gate_collect_wait_avg_min")
        row("Priority share of orders (%)", "priority_share_pct")
        row("Priority requests declined by cap", "priority_declined_cap", "{:.1f}", std=False)
        row("Undelivered by 01:00 (failed)", "failed_orders", "{:.1f}")
        row("Dispatch ETA MAE (min)", "eta_mae_min")
        row("Max concurrent active orders", "max_concurrent_active_orders", "{:.0f}", std=False)
        row("Safety violations / duplicate assignments", "safety_violations", "{:.0f}", std=False)
        row("Max rider speed (km/h, cap 25)", "max_rider_speed_kmph", std=False)
        row("Max ride minutes since break (limit 240)", "max_ride_minutes_since_break", "{:.0f}", std=False)
        sb = block["sla_breaches_avoided_by_f06"]
        lines += [
            "",
            f"**SLA breaches avoided by #6 (order-level, vs proposed on identical orders, mean per day):** "
            f"priority orders {sb['priority_breaches_avoided']['mean']:.1f} avoided / "
            f"{sb['priority_new_breaches']['mean']:.1f} new; all orders "
            f"{sb['all_orders_breaches_avoided']['mean']:.1f} avoided / {sb['all_orders_new_breaches']['mean']:.1f} new.",
            "",
            "| Comparison | Delta delivery time | Delta on-time (rel) | Delta cost/order | PS target (>=15% time or >=20% on-time, cost <= base, 0 violations) |",
            "|---|---:|---:|---:|:---:|",
        ]
        for key, label in (("f06_vs_baseline", "Proposed + #6 vs baseline"), ("proposed_vs_baseline", "Proposed (no #6) vs baseline"), ("f06_vs_proposed", "Proposed + #6 vs proposed (no #6)")):
            e = block[key]
            lines.append(
                f"| {label} | {-e['delivery_time_reduction_pct']:+.2f}% | {e['on_time_relative_gain_pct']:+.2f}% | "
                f"{e['cost_delta_pct']:+.2f}% | {'PASS' if e['overall_ps_kpi_pass'] else 'FAIL'} |"
            )
        lines.append("")
    lines += [
        "## Decision latency",
        "",
        f"{latency['active_orders']} concurrently queued orders at one store; per-order Feature 06 decision "
        f"(priority options + batching engine + gate-merged trip plan): mean {latency['mean_ms']} ms, "
        f"P95 {latency['p95_ms']} ms, max {latency['max_ms']} ms (target < 2000 ms: "
        f"{'PASS' if latency['pass'] else 'FAIL'}).",
        "",
    ]
    return "\n".join(lines)
