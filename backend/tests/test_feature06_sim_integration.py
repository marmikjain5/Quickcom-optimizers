"""Feature 06 integration: full simulated day (5 dark stores, 120 riders, ~3,200 orders,
evening demand surge + rain + multi-disruption) with the feature off and on, reproducibility,
safety limits and decision latency at 500+ concurrent orders.

Seeds a temporary SQLite world with the team's own Feature 02 / Feature 04 seeders.
"""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.delivery.models  # noqa: F401  (register Feature 04 tables)
import app.models.core  # noqa: F401
import app.predictions.gt_models  # noqa: F401
import app.predictions.models  # noqa: F401
from app.core.database import Base
from app.delivery.service import seed_feature04_world
from app.gate_pickup.benchmark import benchmark_decision_latency, sla_breaches_avoided, strip_timing
from app.gate_pickup.config import GatePickupConfig
from app.gate_pickup.sim import load_world, run_f06_simulation

BACKEND_DIR = Path(__file__).resolve().parents[1]
SEED = 300
SCENARIO = "surge_and_disruption"


def _load_seed_feature02():
    spec = importlib.util.spec_from_file_location("seed_feature02", BACKEND_DIR / "scripts" / "seed_feature02.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.seed_feature02


@pytest.fixture(scope="module")
def world_db(tmp_path_factory) -> Session:
    db_file = tmp_path_factory.mktemp("f06") / "f06_world.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, class_=Session, autoflush=False)()
    _load_seed_feature02()(session, seed=42, days=120, customers_count=3600, end_date=date(2026, 12, 12), reset=True)
    seed_feature04_world(session, seed=42, reset=True)
    yield session
    session.close()
    engine.dispose()


@pytest.fixture(scope="module")
def cfg() -> GatePickupConfig:
    return GatePickupConfig(enabled=True)


@pytest.fixture(scope="module")
def world(world_db, cfg):
    return load_world(world_db, seed=SEED, scenario=SCENARIO, config=cfg)


@pytest.fixture(scope="module")
def runs(world, cfg):
    return {
        mode: run_f06_simulation(None, mode=mode, config=cfg, world=world, include_order_outcomes=True)
        for mode in ("baseline", "proposed", "proposed_f06")
    }


def test_world_meets_scale_requirements(world, runs, cfg):
    assert len(world.stores) >= 3
    assert runs["proposed_f06"]["fleet_size"] == len(world.stores) * cfg.riders_per_store >= 30
    assert len(world.raw_orders) >= 2000  # thousands of orders incl. the evening surge
    assert runs["baseline"]["rescues"] > 0  # breakdown / unavailability disruptions actually hit carrying riders


def test_feature_on_vs_off(runs):
    off, on = runs["proposed"], runs["proposed_f06"]
    assert not off["feature_flag_effective"] and on["feature_flag_effective"]
    assert off["priority_orders"] == 0 and off["gate_stops"] == 0
    assert on["priority_orders"] > 0 and on["gate_stops"] > 0
    assert on["rider_minutes_saved_by_gate_handover"] > 0
    assert on["avg_delivery_time_min"] < off["avg_delivery_time_min"]
    assert on["on_time_rate_pct"] > off["on_time_rate_pct"]
    assert on["cost_per_order_inr"] <= off["cost_per_order_inr"]
    assert on["priority_fee_revenue_inr"] > 0
    assert on["cost_per_order_net_of_priority_fee_inr"] < on["cost_per_order_inr"]
    # Priority orders are faster than normal orders on the same day
    assert on["delivery_by_class"]["priority"]["avg_min"] < on["delivery_by_class"]["normal"]["avg_min"]
    breaches = sla_breaches_avoided(off, on)
    assert breaches["priority_breaches_avoided"] > breaches["priority_new_breaches"]


def test_flag_off_makes_f06_mode_identical_to_proposed(world, cfg, runs):
    flag_off = run_f06_simulation(None, mode="proposed_f06", config=replace(cfg, enabled=False), world=world)
    assert flag_off["feature_flag_effective"] is False
    base = strip_timing({k: v for k, v in runs["proposed"].items() if k != "order_outcomes"})
    other = strip_timing(flag_off)
    base.pop("mode")
    other.pop("mode")
    assert base == other


def test_same_seed_reproducible(world_db, cfg, runs):
    fresh_world = load_world(world_db, seed=SEED, scenario=SCENARIO, config=cfg)
    again = run_f06_simulation(None, mode="proposed_f06", config=cfg, world=fresh_world, include_order_outcomes=True)
    assert strip_timing(again) == strip_timing(runs["proposed_f06"])


def test_different_seed_differs(world_db, cfg, runs):
    other_world = load_world(world_db, seed=SEED + 1, scenario=SCENARIO, config=cfg)
    other = run_f06_simulation(None, mode="proposed_f06", config=cfg, world=other_world)
    assert other["avg_delivery_time_min"] != runs["proposed_f06"]["avg_delivery_time_min"]


@pytest.mark.parametrize("mode", ["baseline", "proposed", "proposed_f06"])
def test_safety_limits_respected(runs, mode, cfg):
    r = runs[mode]
    assert r["safety_violations"] == 0
    assert r["duplicate_assignments"] == 0
    assert r["speed_violations"] == 0 and r["max_rider_speed_kmph"] <= 25.0 + 1e-6
    assert r["max_ride_minutes_since_break"] <= 240.0
    limit = cfg.baseline_max_orders_per_trip if mode == "baseline" else cfg.max_orders_per_trip
    assert r["max_orders_per_trip_observed"] <= limit


def test_gate_code_lifecycle_in_full_day(runs):
    codes = runs["proposed_f06"]["gate_codes"]
    assert codes["COLLECTED"] > 0
    assert codes["GENERATED"] == 0 and codes["SENT"] == 0 and codes["PARCEL_AT_GATE"] == 0  # all resolved by day end
    assert codes["EXPIRED"] + codes["LOCKED"] == runs["proposed_f06"]["gate_codes_ops_flagged"]
    assert runs["proposed_f06"]["customer_gate_collect_wait_avg_min"] > 0


def test_eta_and_decision_latency_targets(runs):
    for r in runs.values():
        assert r["eta_mae_min"] < 2.0
        assert r["decision_time_max_ms"] < 2000.0
    assert max(r["max_concurrent_active_orders"] for r in runs.values()) >= 500


def test_decision_latency_benchmark_520_active(world, cfg):
    lat = benchmark_decision_latency(active_orders=520, config=cfg, world=world)
    assert lat["pass"] and lat["max_ms"] < 2000.0


def test_gate_orders_reassigned_after_breakdown_keep_valid_codes(runs):
    r = runs["proposed_f06"]
    assert r["orders_reassigned_after_disruption"] > 0
    # Seed 300 has gate-pickup orders on riders that break down; after the rescue rider takes
    # custody the parcels are still collected with the code the customer already received.
    assert r["gate_orders_reassigned"] >= 1
    assert r["gate_orders_reassigned_collected"] == r["gate_orders_reassigned"]


def test_cancellations_mid_batch_including_priority(world_db, cfg):
    """Heavy cancellation stress: priority/batched orders cancelled while en route are dropped from
    the trip, the remaining stops are re-planned, no fee is booked and their codes are voided."""
    stress = replace(cfg, cancel_prob=0.25)
    w = load_world(world_db, seed=SEED, scenario=SCENARIO, config=stress)
    r = run_f06_simulation(None, mode="proposed_f06", config=stress, world=w)
    assert r["cancelled_en_route"] > 0
    assert r["cancelled_priority"] > 0
    assert r["priority_fee_revenue_inr"] == r["priority_orders"] * stress.priority_fee_inr
    assert r["duplicate_assignments"] == 0 and r["safety_violations"] == 0
    assert r["gate_codes"]["CANCELLED"] > 0
    assert r["served_orders"] + r["cancelled_orders"] == r["total_orders"]
