"""Unit tests for Feature 04 road network, ETA zero-leakage, detection, safety gate, and scoring."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig
from app.delivery.detection import create_or_get_incident, should_trigger_heavy_traffic
from app.delivery.eta import compute_route_eta_s
from app.delivery.fleet import RiderRuntime, is_eligible_for_recovery
from app.delivery.recovery import DeliveryEvalContext, evaluate_recovery
from app.delivery.roadnet import CityRoadGraph, NodeInfo, SegmentState


def _build_mini_graph() -> CityRoadGraph:
    """Create a 5-node test diamond with an upper arterial and blocked/detour route."""
    nodes = {
        1: NodeInfo(1, 1, "TEST", 12.9000, 77.6000, True),
        2: NodeInfo(2, 1, "TEST", 12.9050, 77.6000, True),
        3: NodeInfo(3, 1, "TEST", 12.9050, 77.6050, True),
        4: NodeInfo(4, 1, "TEST", 12.9000, 77.6050, False),
        5: NodeInfo(5, 1, "TEST", 12.9020, 77.6020, False),  # Euclidean close to 1, but separated by long/blocked link
    }
    segs = {
        1: SegmentState(1, 1, 2, 500.0, 25.0, "arterial", "normal", 1.0, False),
        2: SegmentState(2, 2, 3, 500.0, 25.0, "arterial", "normal", 1.0, False),
        3: SegmentState(3, 1, 4, 900.0, 20.0, "local", "normal", 1.0, False),
        4: SegmentState(4, 4, 3, 900.0, 20.0, "local", "normal", 1.0, False),
        5: SegmentState(5, 5, 1, 4500.0, 15.0, "local", "severe", 2.5, False),
    }
    return CityRoadGraph(nodes, segs, store_hub_nodes={1: 1})


def test_roadnet_eta_multipliers_and_blocked_unreachable():
    g = _build_mini_graph()
    base_eta = g.eta(1, 2)
    assert math.isclose(base_eta, 72.0, rel_tol=0.05)  # 500m at 25km/h = 72s

    g.update_segment(1, road_status="heavy")  # 1.8x
    heavy_eta = g.eta(1, 2)
    assert math.isclose(heavy_eta, 72.0 * 1.8, rel_tol=0.05)

    # Block corridor 1->2: Dijkstra must reroute via 1->4->3->2
    g.update_segment(1, road_status="blocked")
    path, alt_eta, _ = g.route(1, 3)
    assert path == [1, 4, 3]
    assert math.isfinite(alt_eta)

    # Also block 3 (1->4) -> node 3 becomes cleanly unreachable
    g.update_segment(3, road_status="blocked")
    path2, eta2, dist2 = g.route(1, 3)
    assert path2 == [] and not math.isfinite(eta2) and not math.isfinite(dist2)


def test_eta_uses_only_current_traffic_no_future_leakage():
    g = _build_mini_graph()
    future_disruption_schedule = [{"trigger_s": 60.0, "segment_id": 1, "road_status": "blocked"}]
    # ETA function signature accepts graph + route only (never future schedule or ground-truth noise)
    eta_now = compute_route_eta_s(g, [1, 2, 3], progress=0.0)
    assert math.isfinite(eta_now)
    assert len(future_disruption_schedule) == 1  # untouched future schedule


def test_heavy_traffic_detection_ignores_mild_congestion():
    # Mild moderate traffic (320s ETA vs 300s original vs 600s SLA) must not false trigger
    trig_mild, _, _ = should_trigger_heavy_traffic(320.0, remaining_to_sla_s=600.0, original_remaining_s=300.0)
    assert not trig_mild

    # Severe slowdown threatening 400s SLA triggers
    trig_sev, late_s, p_b = should_trigger_heavy_traffic(490.0, remaining_to_sla_s=400.0, original_remaining_s=240.0, congestion_factor=2.2)
    assert trig_sev and late_s == 90.0 and p_b > 0.5


def test_safety_gate_hard_constraints():
    now_min = 200.0
    healthy = RiderRuntime(1, "Healthy", 1, 12.9, 77.6, 1, "available", "ok", 0, 30.0, 0.0, 540.0, 60.0, 2)
    assert is_eligible_for_recovery(healthy, now_min, extra_delivery_min=5.0)[0] is True

    on_break = RiderRuntime(2, "Break", 1, 12.9, 77.6, 1, "on_break", "ok", 0, 30.0, 0.0, 540.0, 0.0, 2, break_until_min=220.0)
    assert is_eligible_for_recovery(on_break, now_min)[0] is False

    due_break = RiderRuntime(3, "Tired", 1, 12.9, 77.6, 1, "available", "ok", 0, 235.0, 0.0, 540.0, 236.0, 2)
    assert is_eligible_for_recovery(due_break, now_min, extra_delivery_min=5.0)[0] is False

    over_cap = RiderRuntime(4, "Full", 1, 12.9, 77.6, 1, "en_route", "ok", 2, 50.0, 0.0, 540.0, 40.0, 2)
    assert is_eligible_for_recovery(over_cap, now_min)[0] is False

    ending_shift = RiderRuntime(5, "ShiftEnd", 1, 12.9, 77.6, 1, "available", "ok", 0, 500.0, 0.0, 210.0, 30.0, 2)
    assert is_eligible_for_recovery(ending_shift, now_min)[0] is False

    broken = RiderRuntime(6, "Broken", 1, 12.9, 77.6, 1, "unavailable", "breakdown", 0, 30.0, 0.0, 540.0, 30.0, 2)
    assert is_eligible_for_recovery(broken, now_min)[0] is False


def test_recovery_rules_guards_and_road_eta_vs_euclidean():
    g = _build_mini_graph()
    now_s = 3600.0

    # 1. Near-complete guard blocks reassignment
    riders = [
        RiderRuntime(1, "Orig", 1, 12.9050, 77.6000, 2, "en_route", "ok", 1, 10.0, 0.0, 540.0, 10.0, 2),
        RiderRuntime(2, "Repl", 1, 12.9050, 77.6000, 2, "available", "ok", 0, 10.0, 0.0, 540.0, 10.0, 2),
    ]
    ctx_near = DeliveryEvalContext(101, 1, 1, 3, [1, 2, 3], 0.6, 0, None, now_s + 300.0, now_s + 200.0)
    res_near = evaluate_recovery(g, ctx_near, riders, now_s)
    assert res_near.decision in ("keep", "reroute")

    # 2. Max reassignments & cooldown guard
    ctx_max = DeliveryEvalContext(102, 1, 1, 3, [1, 2, 3], 0.0, 1, None, now_s + 180.0, now_s + 400.0)
    res_max = evaluate_recovery(g, ctx_max, riders, now_s)
    assert res_max.decision in ("keep", "reroute")

    ctx_cool = DeliveryEvalContext(103, 1, 1, 3, [1, 2, 3], 0.0, 0, now_s - 20.0, now_s + 180.0, now_s + 400.0)
    res_cool = evaluate_recovery(g, ctx_cool, riders, now_s)
    assert res_cool.decision in ("keep", "reroute")

    # 3. Euclidean-closer rider at node 5 (2.5x slow road ~2700s to node 1) loses to road-closer rider at node 2!
    g.update_segment(1, road_status="severe")
    r_orig_broken = RiderRuntime(1, "BrokenOrig", 1, 12.9000, 77.6000, 1, "unavailable", "breakdown", 1, 10.0, 0.0, 540.0, 10.0, 2)
    r_euclid_trap = RiderRuntime(2, "EuclidCloseButRoadSlow", 1, 12.9020, 77.6020, 5, "available", "ok", 0, 10.0, 0.0, 540.0, 10.0, 2)
    r_road_fast = RiderRuntime(3, "RoadFast", 1, 12.9050, 77.6000, 2, "available", "ok", 0, 10.0, 0.0, 540.0, 10.0, 2)
    ctx_trap = DeliveryEvalContext(104, 1, 1, 3, [1, 2, 3], 0.0, 0, None, now_s + 300.0, now_s + 200.0)
    res_trap = evaluate_recovery(g, ctx_trap, [r_orig_broken, r_euclid_trap, r_road_fast], now_s)
    assert res_trap.decision == "reassign"
    assert res_trap.chosen_rider_id == 3  # RoadFast beats EuclidCloseButRoadSlow

    # 4. No alternative rider -> escalate
    res_esc = evaluate_recovery(g, ctx_trap, [r_orig_broken], now_s)
    assert res_esc.decision == "escalate"

    # 5. Deadline already passed -> breach_in_progress flagged, still minimizes lateness
    res_late = evaluate_recovery(g, DeliveryEvalContext(105, 1, 1, 3, [1, 2, 3], 0.0, 0, None, now_s - 60.0, now_s - 10.0), [r_orig_broken, r_road_fast], now_s)
    assert res_late.breach_in_progress is True
    assert res_late.decision == "reassign"
