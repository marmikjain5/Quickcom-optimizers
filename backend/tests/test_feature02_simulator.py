from __future__ import annotations

import ast
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import Customer, Inventory, Order, OrderItem, Product
from app.predictions.inventory_forecast import InventoryForecastService
from app.predictions.models import InventoryForecast
from app.predictions.service import PredictionService
from app.predictions.simulator import run_multi_seed_scenario, run_scenario_comparison
from scripts.seed_feature02 import seed_feature02


def test_simulator_reproducible_non_mutating_and_fast_latency(
    client: TestClient, db_session: Session
):
    anchor = date.today()
    seed_feature02(db_session, seed=11, days=45, customers_count=300, end_date=anchor, reset=True)
    PredictionService.generate(db_session, as_of_date=anchor)
    InventoryForecastService.generate(db_session, as_of_date=anchor)

    inv_before = [(r.id, r.on_hand, r.reserved) for r in db_session.execute(select(Inventory)).scalars().all()]
    orders_before = db_session.query(Order).count()

    res1 = run_scenario_comparison(
        db_session, seed=42, scenario="disruption", mode="both", as_of_date=anchor
    )
    res2 = run_scenario_comparison(
        db_session, seed=42, scenario="disruption", mode="both", as_of_date=anchor
    )

    assert res1["simulated_orders"] == res2["simulated_orders"]
    # Ignore dispatch_loop_ms wall-clock jitter in equality check
    b1, b2 = dict(res1["baseline"]), dict(res2["baseline"])
    p1, p2 = dict(res1["predictive"]), dict(res2["predictive"])
    b1.pop("dispatch_loop_ms")
    b2.pop("dispatch_loop_ms")
    p1.pop("dispatch_loop_ms")
    p2.pop("dispatch_loop_ms")
    assert b1 == b2
    assert p1 == p2
    assert res1["latency"]["concurrent_orders_evaluated"] == 550
    assert res1["latency"]["under_2000ms_target"] is True
    assert res1["predictive"]["stockout_rate"] <= res1["baseline"]["stockout_rate"]

    # Real DB inventory & orders must never be mutated by simulator
    inv_after = [(r.id, r.on_hand, r.reserved) for r in db_session.execute(select(Inventory)).scalars().all()]
    assert inv_after == inv_before
    assert db_session.query(Order).count() == orders_before

    # Multi-seed API endpoints (held-out seed=100, 2 seeds, all 3 modes)
    api_run = client.post(
        "/api/predictions/scenarios/run",
        json={"seed": 100, "num_seeds": 2, "scenario": "disruption", "mode": "all"},
    )
    assert api_run.status_code == 200
    body = api_run.json()
    assert body["num_seeds"] == 2
    assert len(body["scenarios"]) == 1
    assert body["scenarios"][0]["store_level_proactive_stats"] is not None

    api_latest = client.get("/api/predictions/scenarios/latest")
    assert api_latest.status_code == 200
    assert api_latest.json()["base_seed"] == 100


def test_surge_and_disruption_flags_never_reach_prediction_or_forecast_services(db_session: Session):
    """Verify PredictionService and InventoryForecastService accept no surge/disruption flags
    and produce identical forecasts regardless of which scenario is evaluated."""
    import inspect

    pred_sig = inspect.signature(PredictionService.generate)
    fc_sig = inspect.signature(InventoryForecastService.generate)
    for param_name in pred_sig.parameters:
        assert "surge" not in param_name.lower()
        assert "disruption" not in param_name.lower()
        assert "scenario" not in param_name.lower()
    for param_name in fc_sig.parameters:
        assert "surge" not in param_name.lower()
        assert "disruption" not in param_name.lower()
        assert "scenario" not in param_name.lower()

    for mod_file in ("service.py", "inventory_forecast.py", "baseline.py", "features.py"):
        src = (Path(__file__).resolve().parents[1] / "app" / "predictions" / mod_file).read_text(
            encoding="utf-8"
        )
        assert "demand_surge" not in src
        assert "surge_and_disruption" not in src

    anchor = date.today()
    seed_feature02(db_session, seed=23, days=45, customers_count=120, end_date=anchor, reset=True)
    PredictionService.generate(db_session, as_of_date=anchor)
    InventoryForecastService.generate(db_session, as_of_date=anchor)

    fc_snapshot = [
        (f.dark_store_id, f.product_id, f.predicted_demand, f.recommended_replenishment)
        for f in db_session.execute(
            select(InventoryForecast)
            .where(InventoryForecast.forecast_date == anchor, InventoryForecast.horizon_hours == 24)
            .order_by(InventoryForecast.dark_store_id, InventoryForecast.product_id)
        ).scalars().all()
    ]

    # Running normal vs demand_surge vs surge_and_disruption must leave InventoryForecast untouched
    run_scenario_comparison(db_session, seed=100, scenario="normal", mode="all", as_of_date=anchor)
    run_scenario_comparison(db_session, seed=100, scenario="demand_surge", mode="all", as_of_date=anchor)
    run_scenario_comparison(db_session, seed=100, scenario="surge_and_disruption", mode="all", as_of_date=anchor)

    fc_after = [
        (f.dark_store_id, f.product_id, f.predicted_demand, f.recommended_replenishment)
        for f in db_session.execute(
            select(InventoryForecast)
            .where(InventoryForecast.forecast_date == anchor, InventoryForecast.horizon_hours == 24)
            .order_by(InventoryForecast.dark_store_id, InventoryForecast.product_id)
        ).scalars().all()
    ]
    assert fc_after == fc_snapshot


def test_predictive_mode_does_not_access_ground_truth_or_sim_day_orders(db_session: Session):
    # 1. Static isolation check: _load_engine_context & _simulate_mode in simulator.py never reference SyntheticGroundTruth
    sim_path = Path(__file__).resolve().parents[1] / "app" / "predictions" / "simulator.py"
    tree = ast.parse(sim_path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in ("_load_engine_context", "_simulate_mode"):
            src_seg = ast.get_source_segment(sim_path.read_text(encoding="utf-8"), node) or ""
            assert "SyntheticGroundTruth" not in src_seg
            assert "f02_synthetic_ground_truth" not in src_seg

    # 2. Causal future-order isolation: adding massive orders on sim_day (= anchor + 1d)
    #    must NOT change PredictionService or InventoryForecastService outputs generated as_of anchor.
    anchor = date(2026, 12, 11)
    sim_day = anchor + timedelta(days=1)
    seed_feature02(db_session, seed=19, days=45, customers_count=120, end_date=anchor, reset=True)

    PredictionService.generate(db_session, as_of_date=anchor)
    InventoryForecastService.generate(db_session, as_of_date=anchor)
    fc_before = [
        (f.dark_store_id, f.product_id, f.predicted_demand, f.recommended_replenishment)
        for f in db_session.execute(
            select(InventoryForecast)
            .where(InventoryForecast.forecast_date == anchor, InventoryForecast.horizon_hours == 24)
            .order_by(InventoryForecast.dark_store_id, InventoryForecast.product_id)
        ).scalars().all()
    ]

    # Inject huge future sim_day orders
    cust = db_session.execute(select(Customer).limit(1)).scalar_one()
    prod = db_session.execute(select(Product).limit(1)).scalar_one()
    future_dt = datetime.combine(sim_day, time(18, 0), tzinfo=timezone.utc)
    future_order = Order(
        customer_id=cust.id,
        dark_store_id=cust.primary_dark_store_id,
        status="delivered",
        ordered_at=future_dt,
        delivered_at=future_dt,
        total_amount_inr=9999.0,
    )
    db_session.add(future_order)
    db_session.flush()
    db_session.add(
        OrderItem(order_id=future_order.id, product_id=prod.id, quantity=500, unit_price_inr=prod.price_inr)
    )
    db_session.commit()

    # Re-run as_of anchor: must remain byte-identical!
    PredictionService.generate(db_session, as_of_date=anchor)
    InventoryForecastService.generate(db_session, as_of_date=anchor)
    fc_after = [
        (f.dark_store_id, f.product_id, f.predicted_demand, f.recommended_replenishment)
        for f in db_session.execute(
            select(InventoryForecast)
            .where(InventoryForecast.forecast_date == anchor, InventoryForecast.horizon_hours == 24)
            .order_by(InventoryForecast.dark_store_id, InventoryForecast.product_id)
        ).scalars().all()
    ]
    assert fc_after == fc_before
