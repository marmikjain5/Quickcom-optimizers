"""CLI: Feature 06 comparison - baseline vs proposed (no #6) vs proposed + #6 on identical seeds.

Writes docs/feature-06/scenario_results.{json,csv,md} and adds a "feature06" block to
docs/combined_scenario_results.json (other features' blocks are left untouched).

    python scripts/run_scenarios_feature06.py                    # seeds 300-309, both scenarios
    python scripts/run_scenarios_feature06.py --num-seeds 2 --scenario surge_and_disruption
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal  # noqa: E402
from app.gate_pickup.benchmark import benchmark_decision_latency, run_f06_comparison, write_outputs  # noqa: E402
from app.gate_pickup.sim import F06_SCENARIOS  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Feature 06 three-way scenario comparison")
    parser.add_argument("--seed-start", type=int, default=300)
    parser.add_argument("--num-seeds", type=int, default=10)
    parser.add_argument("--scenario", choices=("all", *F06_SCENARIOS), default="all")
    parser.add_argument("--no-merge-combined", action="store_true", help="Do not touch docs/combined_scenario_results.json")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[2]
    scenarios = F06_SCENARIOS if args.scenario == "all" else (args.scenario,)
    seeds = tuple(range(args.seed_start, args.seed_start + args.num_seeds))

    db = SessionLocal()
    try:
        result = run_f06_comparison(db, seeds=seeds, scenarios=scenarios, progress=True)
        latency = benchmark_decision_latency(db, active_orders=520, seed=seeds[0])
    finally:
        db.close()

    combined = None if args.no_merge_combined else repo_root / "docs" / "combined_scenario_results.json"
    paths = write_outputs(result, latency, repo_root / "docs" / "feature-06", combined)
    for sc in scenarios:
        s = result["summary"][sc]
        b, p, f = (s["modes"][m] for m in ("baseline", "proposed", "proposed_f06"))
        e = s["f06_vs_baseline"]
        print(
            f"[{sc}] BASE={b['avg_delivery_time_min']['mean']:.2f}m/{b['on_time_rate_pct']['mean']:.1f}%/Rs.{b['cost_per_order_inr']['mean']:.2f} | "
            f"PROP={p['avg_delivery_time_min']['mean']:.2f}m/{p['on_time_rate_pct']['mean']:.1f}%/Rs.{p['cost_per_order_inr']['mean']:.2f} | "
            f"PROP+06={f['avg_delivery_time_min']['mean']:.2f}m/{f['on_time_rate_pct']['mean']:.1f}%/Rs.{f['cost_per_order_inr']['mean']:.2f} | "
            f"06_vs_BASE dt={-e['delivery_time_reduction_pct']:+.1f}% ot={e['on_time_relative_gain_pct']:+.1f}% PS={e['overall_ps_kpi_pass']}"
        )
    print(f"Decision latency @520 active: {latency}")
    for k, v in paths.items():
        print(f"wrote {k}: {v}")


if __name__ == "__main__":
    main()
