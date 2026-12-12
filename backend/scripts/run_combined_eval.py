"""CLI runner for combined Feature 02 + Feature 04 evaluation (held-out seeds 300-309)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.combined_sim import run_combined_benchmark
from app.core.database import SessionLocal


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    out_json = repo_root / "docs" / "combined_scenario_results.json"

    db = SessionLocal()
    try:
        res = run_combined_benchmark(db, seeds=tuple(range(300, 310)))
        out_json.write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(f"Combined benchmark saved to {out_json}")
        for sc in res["scenarios"]:
            s = res["summary"][sc]
            b = s["modes"]["baseline"]
            pr = s["modes"]["store_proactive_reroute"]
            f = s["modes"]["full_system"]
            d_full = s["full_vs_baseline"]
            d_inc = s["full_vs_proactive_reroute"]
            print(
                f"[{sc}] BASE={b['avg_delivery_time_min']['mean']:.2f}m ({b['on_time_rate_pct']['mean']:.1f}%, Rs.{b['cost_per_order_inr']['mean']:.2f}, SO={b['f02_stockout_rate_pct']['mean']:.2f}%) | "
                f"PRO+RER={pr['avg_delivery_time_min']['mean']:.2f}m ({pr['on_time_rate_pct']['mean']:.1f}%, Rs.{pr['cost_per_order_inr']['mean']:.2f}, SO={pr['f02_stockout_rate_pct']['mean']:.2f}%) | "
                f"FULL={f['avg_delivery_time_min']['mean']:.2f}m ({f['on_time_rate_pct']['mean']:.1f}%, Rs.{f['cost_per_order_inr']['mean']:.2f}, SO={f['f02_stockout_rate_pct']['mean']:.2f}%) | "
                f"FULL_VS_BASE: dt=-{d_full['delivery_time_reduction_pct']}% cost={d_full['cost_delta_pct']:+.2f}% PS={d_full['overall_ps_kpi_pass']} | "
                f"FULL_VS_PRO+RER: dt=-{d_inc['delivery_time_reduction_pct']}%"
            )
    finally:
        db.close()


if __name__ == "__main__":
    main()
