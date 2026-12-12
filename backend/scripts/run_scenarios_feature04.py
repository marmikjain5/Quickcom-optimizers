"""CLI scenario benchmark runner for Feature 04 (dev 42-51, held-out 300-309, sensitivity 300-309)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal
from app.delivery.config import DEFAULT_CONFIG
from app.delivery.scenarios import run_scenario_matrix
from app.delivery.service import seed_feature04_world
from app.delivery.sim import MODES, SCENARIOS, benchmark_500_concurrent_decision_latency


def _format_report_md(
    dev_matrix: dict,
    heldout_matrix: dict | None,
    sensitivity_runs: dict,
    scale_bench: dict,
) -> str:
    init_d = scale_bench.get("initial_dispatch", {})
    comp_d = scale_bench.get("compute_only_recovery", {})
    pers_d = scale_bench.get("persisted_e2e_recovery", {})

    lines: list[str] = [
        "# Feature 04 Scenario Benchmark Results (MEASURED on Simulated Operations)",
        "",
        "> **Honest Simulation Disclosure**: All metrics below are **MEASURED** inside the offline reproducible discrete-event simulator driven by the Feature 02 causal `sim_world` order stream (`~2,130` orders/day normal, `~3,190` multi-disruption demand surge across 5 dark stores & 3,600 real seeded customers). Simulated performance validates algorithmic dispatch/recovery behavior and trade-offs; it is not real-world telemetry.",
        "",
        "## 1. Shared Cost Model & Simulator Noise Floor (Strict Parity Across All Modes)",
        "",
        f"- **Lognormal Travel-Time Noise Floor**: Per-segment real travel time is `expected_known_time * lognormal(mu=-0.02, sigma=0.14)` (~14% stochastic speed variation, unseen by ETA & recovery engines; baseline theoretical ETA error floor `~0.24–0.35 min` on a 3–5 min route).",
        f"- **Canonical Fleet (`SHARED_CONFIG`)**: `{DEFAULT_CONFIG.total_riders_normal}` riders normal (`8/store`), `{DEFAULT_CONFIG.total_riders_shortage}` riders shortage (`6/store`), max `9h` staggered shifts `(0.0, 180.0, 380.0, 380.0)` min from 07:00 AM open, max `25 km/h` speed, max `2` concurrent orders, mandatory `30m` break after `240m` riding.",
        "",
        "| Parameter | Value (INR) | Applied To |",
        "|---|---|---|",
        f"| Base Delivery Cost | Rs. {DEFAULT_CONFIG.base_delivery_cost_inr:.2f} | All orders in all modes |",
        f"| Rider Distance Rate | Rs. {DEFAULT_CONFIG.cost_per_km_inr:.2f} / km | Actual rider km (incl. handover detours) |",
        f"| Safe Handover Ops Overhead | Rs. {DEFAULT_CONFIG.handover_cost_inr:.2f} | Completed handovers (`proposed`) |",
        f"| Escalation Ops Cost | Rs. {DEFAULT_CONFIG.escalation_ops_cost_inr:.2f} | Escalated orders |",
        f"| Operator Manual Rescue | Rs. {DEFAULT_CONFIG.operator_rescue_cost_inr:.2f} | Manual rescue after stall (`baseline` / `reroute_only`) |",
        f"| SLA Breach Penalty (>10 min) | Rs. {DEFAULT_CONFIG.sla_breach_penalty_inr:.2f} | All breached or failed orders |",
        "",
        "## 2. 520 Concurrent Active Orders & 60-Order Simultaneous Burst Latency Benchmark",
        "",
        f"- **Scale Tested**: `{scale_bench['concurrent_active_orders']}` real persisted `f04_deliveries` rows across `5` dark stores (`{scale_bench['simultaneous_burst_orders']}` simultaneous disrupted orders prioritized and recovered).",
        f"- **Initial Dispatch Decision Latency (520 orders, DB flush)**: Mean `{init_d.get('mean_ms', 0)} ms`, P95 `{init_d.get('p95_ms', 0)} ms`, Max `{init_d.get('max_ms', 0)} ms` per order.",
        f"- **Compute-Only Recovery Decision Latency (60-order burst)**: Mean `{comp_d.get('mean_ms', 0)} ms`, P95 `{comp_d.get('p95_ms', 0)} ms`, Max `{comp_d.get('max_ms', 0)} ms` per order (`{comp_d.get('total_burst_wall_ms', 0)} ms` burst wall).",
        f"- **Persisted End-to-End Recovery + Atomic Handover Commit (60-order burst, SQLite WAL + CAS)**: `{pers_d.get('persisted_handovers', 0)}/60` handovers persisted; Mean **`{pers_d.get('mean_ms', 0)} ms`**, P95 **`{pers_d.get('p95_ms', 0)} ms`**, Max **`{pers_d.get('max_ms', 0)} ms`** per order (`{pers_d.get('total_burst_wall_ms', 0)} ms` total burst wall).",
        f"- **PS Target (< 2,000 ms/order end-to-end)**: **{'PASS' if scale_bench['target_under_2000ms_passed'] else 'FAIL'}**",
        "",
    ]

    def _add_matrix_section(title: str, matrix: dict) -> None:
        lines.append(f"## {title} (Seeds: {matrix['seeds']}, Rescue Delay: {matrix['rescue_delay_minutes']} min)")
        lines.append("")
        lines.append(
            "| Scenario | Mode | Avg Time (m) | P90 (m) | On-Time % | Cost/Order (INR) | Recov % | Reassign / Reroute / Escal (per order) | Viol / Dup |"
        )
        lines.append("|---|---|---:|---:|---:|---:|---:|---|---:|")
        for sc in matrix["scenarios"]:
            sc_data = matrix["summary"].get(sc, {})
            for mode in matrix["modes"]:
                m = sc_data.get("modes", {}).get(mode)
                if not m:
                    continue
                lines.append(
                    f"| {sc} | {mode} | "
                    f"{m['avg_delivery_time_min']['mean']:.2f} ± {m['avg_delivery_time_min']['std']:.2f} "
                    f"[{m['avg_delivery_time_min']['min']:.2f}..{m['avg_delivery_time_min']['max']:.2f}] | "
                    f"{m['p90_delivery_time_min']['mean']:.2f} | "
                    f"{m['on_time_rate_pct']['mean']:.1f}% ± {m['on_time_rate_pct']['std']:.1f} | "
                    f"{m['cost_per_order_inr']['mean']:.2f} | "
                    f"{m['at_risk_recovered_pct']['mean']:.1f}% | "
                    f"{m['reassignments_per_order']['mean']:.4f} / {m['reroutes_per_order']['mean']:.4f} / {m['escalations_per_order']['mean']:.4f} | "
                    f"{int(m['safety_violations']['max'])} / {int(m['duplicate_assignments']['max'])} |"
                )
        lines.append("")
        lines.append("### ETA Accuracy Breakdown: (a) At Order Placement vs (b) At Dispatch/Update (<2.0 min target)")
        lines.append("")
        lines.append(
            "| Scenario | Mode | Placement MAE All / Undisp / Disr (m) | Dispatch MAE All / Undisp / Disr (m) | Placement <2m | Dispatch <2m |"
        )
        lines.append("|---|---|---:|---:|:---:|:---:|")
        for sc in matrix["scenarios"]:
            sc_data = matrix["summary"].get(sc, {})
            for mode in matrix["modes"]:
                m = sc_data.get("modes", {}).get(mode)
                if not m:
                    continue
                p_all = m["eta_mae_placement_min"]["mean"]
                d_all = m["eta_mae_dispatch_min"]["mean"]
                lines.append(
                    f"| {sc} | {mode} | "
                    f"{p_all:.2f} / {m['eta_mae_placement_undisrupted_min']['mean']:.2f} / {m['eta_mae_placement_disrupted_min']['mean']:.2f} | "
                    f"{d_all:.2f} / {m['eta_mae_dispatch_undisrupted_min']['mean']:.2f} / {m['eta_mae_dispatch_disrupted_min']['mean']:.2f} | "
                    f"{'PASS' if p_all < 2.0 else 'FAIL'} | {'PASS' if d_all < 2.0 else 'FAIL'} |"
                )
        lines.append("")
        lines.append("### Fleet Saturation & Queue Diagnostics")
        lines.append("")
        lines.append(
            "| Scenario | Mode | Fleet | Utilisation % | Queue Wait (m) | Queue Share % | Orders / Sched Rider-Hr | Orders / Active Rider-Hr |"
        )
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
        for sc in matrix["scenarios"]:
            sc_data = matrix["summary"].get(sc, {})
            for mode in matrix["modes"]:
                m = sc_data.get("modes", {}).get(mode)
                if not m:
                    continue
                lines.append(
                    f"| {sc} | {mode} | {int(m['fleet_size']['mean'])} | "
                    f"{m['rider_utilization_pct']['mean']:.1f}% | "
                    f"{m['avg_queue_wait_min']['mean']:.2f} | "
                    f"{m['queue_wait_share_pct']['mean']:.1f}% | "
                    f"{m['orders_per_rider_hour']['mean']:.2f} | "
                    f"{m['orders_per_active_rider_hour']['mean']:.2f} |"
                )
        lines.append("")
        lines.append("### PS Target Scorecard vs Baseline (Mean Across Seeds)")
        lines.append("")
        lines.append(
            "| Scenario | Deliv Time Delta % | On-Time Rel Gain % | Cost Delta % | Time/OT Target (>=15% or >=20%) | Cost <= Base | Dispatch ETA < 2m | Placement ETA < 2m | Safety=0 | Overall PS |"
        )
        lines.append("|---|---:|---:|---:|:---:|:---:|:---:|:---:|:---:|:---:|")
        for sc in matrix["scenarios"]:
            ps = matrix["summary"].get(sc, {}).get("ps_vs_baseline")
            pm = matrix["summary"].get(sc, {}).get("modes", {}).get("proposed")
            if not ps or not pm:
                continue
            p_eta_ok = pm["eta_mae_placement_min"]["mean"] < 2.0
            lines.append(
                f"| {sc} | "
                f"{-ps['delivery_time_reduction_pct']:+.2f}% | "
                f"{ps['on_time_relative_gain_pct']:+.2f}% | "
                f"{ps['cost_delta_pct']:+.2f}% | "
                f"{'PASS' if ps['delivery_or_ontime_pass'] else 'FAIL'} | "
                f"{'PASS' if ps['cost_not_higher_pass'] else 'FAIL'} | "
                f"{'PASS' if ps['eta_mae_under_2min_pass'] else 'FAIL'} | "
                f"{'PASS' if p_eta_ok else 'FAIL'} | "
                f"{'PASS' if ps['zero_violations_pass'] else 'FAIL'} | "
                f"**{'PASS' if ps['overall_ps_kpi_pass'] else 'FAIL'}** |"
            )
        lines.append("")

    if heldout_matrix is not None:
        _add_matrix_section("3. Held-Out Seeds Results", heldout_matrix)
        _add_matrix_section("4. Development Seeds Results", dev_matrix)
    else:
        _add_matrix_section("3. Scenario Benchmark Results", dev_matrix)

    if sensitivity_runs:
        lines.append("## 5. Breakdown Rescue Delay Sensitivity on Held-Out Seeds `300–309` (`vehicle_breakdown`)")
        lines.append("")
        lines.append(
            "| Rescue Delay | Baseline Avg (m) | Proposed Avg (m) | Deliv Delta % | Baseline On-Time % | Proposed On-Time % | On-Time Gain % | Baseline Cost (INR) | Proposed Cost (INR) | Cost Delta % | PS Pass |"
        )
        lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|")
        for delay_m, mat in sensitivity_runs.items():
            for sc in mat["scenarios"]:
                bm = mat["summary"][sc]["modes"]["baseline"]
                pm = mat["summary"][sc]["modes"]["proposed"]
                ps = mat["summary"][sc]["ps_vs_baseline"]
                lines.append(
                    f"| {delay_m} min | "
                    f"{bm['avg_delivery_time_min']['mean']:.2f} ± {bm['avg_delivery_time_min']['std']:.2f} | "
                    f"{pm['avg_delivery_time_min']['mean']:.2f} ± {pm['avg_delivery_time_min']['std']:.2f} | "
                    f"{-ps['delivery_time_reduction_pct']:+.2f}% | "
                    f"{bm['on_time_rate_pct']['mean']:.1f}% | {pm['on_time_rate_pct']['mean']:.1f}% | "
                    f"{ps['on_time_relative_gain_pct']:+.2f}% | "
                    f"{bm['cost_per_order_inr']['mean']:.2f} | {pm['cost_per_order_inr']['mean']:.2f} | "
                    f"{ps['cost_delta_pct']:+.2f}% | **{'PASS' if ps['overall_ps_kpi_pass'] else 'FAIL'}** |"
                )
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Feature 04 simulation scenarios")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scenario", type=str, default="all")
    parser.add_argument("--mode", type=str, default="all")
    parser.add_argument(
        "--full-eval",
        action="store_true",
        help="Run full dev (42-51) + held-out (300-309) + 10-seed breakdown sensitivity (5/15/30m)",
    )
    args = parser.parse_args()

    target_scenarios = SCENARIOS if args.scenario == "all" else (args.scenario,)
    target_modes = MODES if args.mode == "all" else (args.mode,)

    repo_root = Path(__file__).resolve().parents[2]
    docs_dir = repo_root / "docs" / "feature-04"
    docs_dir.mkdir(parents=True, exist_ok=True)

    db = SessionLocal()
    try:
        seed_feature04_world(db, seed=42, reset=False)
        scale_bench = benchmark_500_concurrent_decision_latency(db)

        if args.full_eval:
            dev_seeds = list(range(42, 52))
            heldout_seeds = list(range(300, 310))
            dev_matrix = run_scenario_matrix(
                db, scenarios=SCENARIOS, modes=MODES, seeds=dev_seeds, rescue_delay_minutes=15.0
            )
            heldout_matrix = run_scenario_matrix(
                db, scenarios=SCENARIOS, modes=MODES, seeds=heldout_seeds, rescue_delay_minutes=15.0
            )
            sens = {}
            for d_min in (5, 15, 30):
                sens[d_min] = run_scenario_matrix(
                    db,
                    scenarios=("vehicle_breakdown",),
                    modes=("baseline", "proposed"),
                    seeds=heldout_seeds,
                    rescue_delay_minutes=float(d_min),
                )
        else:
            dev_matrix = run_scenario_matrix(
                db, scenarios=target_scenarios, modes=target_modes, seeds=(args.seed,), rescue_delay_minutes=15.0
            )
            heldout_matrix = None
            sens = {}

        primary = heldout_matrix if heldout_matrix is not None else dev_matrix
        payload = {
            **primary,
            "dev_matrix": dev_matrix if heldout_matrix is not None else None,
            "sensitivity": sens,
            "scale_benchmark_500_orders": scale_bench,
        }
        (docs_dir / "scenario_results.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )
        md = _format_report_md(dev_matrix, heldout_matrix, sens, scale_bench)
        (docs_dir / "scenario_results.md").write_text(md, encoding="utf-8")

        print(f"Scenario results saved to {docs_dir / 'scenario_results.md'} and .json")
        print(f"520-order / 60-burst latency: {scale_bench}")
        for sc in primary["scenarios"]:
            ps = primary["summary"].get(sc, {}).get("ps_vs_baseline")
            if ps:
                print(
                    f"  [{sc}] dt_delta={-ps['delivery_time_reduction_pct']:+.2f}% | "
                    f"ot_gain={ps['on_time_relative_gain_pct']:+.2f}% | "
                    f"cost_delta={ps['cost_delta_pct']:+.2f}% | "
                    f"PS_PASS={ps['overall_ps_kpi_pass']}"
                )
    finally:
        db.close()


if __name__ == "__main__":
    main()
