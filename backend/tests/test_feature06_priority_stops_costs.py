"""Feature 06: priority cap + dispatch decision, gate-stop merging/sequencing, cost accounting."""

from __future__ import annotations

import math

import pytest

from app.delivery.config import DEFAULT_CONFIG
from app.gate_pickup.config import GatePickupConfig
from app.gate_pickup.costs import OrderCostInput, order_cost_inr, summarize_costs
from app.gate_pickup.priority import PriorityCapTracker, PriorityOption, decide_priority_dispatch
from app.gate_pickup.stops import DOORSTEP, SOCIETY_GATE, TripOrder, plan_trip

CFG = GatePickupConfig(enabled=True)


# ----------------------------------------------------------------------------- priority cap
def test_cap_limits_priority_share_per_store_window():
    cap = PriorityCapTracker(GatePickupConfig(priority_cap_pct=10.0, priority_cap_min_orders=2, priority_cap_window_min=60))
    accepted = [cap.try_accept(1, t * 0.5, wants_priority=True) for t in range(40)]
    # 40 requests in 20 minutes: at most max(2, 10% of window) are accepted
    assert sum(accepted) <= 4
    assert sum(accepted) >= 2
    # Other store is unaffected
    assert cap.try_accept(2, 20.0, True)


def test_cap_window_rolls_forward():
    cap = PriorityCapTracker(GatePickupConfig(priority_cap_pct=0.0, priority_cap_min_orders=1, priority_cap_window_min=60))
    assert cap.try_accept(1, 0.0, True)
    assert not cap.try_accept(1, 30.0, True)
    assert cap.try_accept(1, 61.0, True)


def test_non_priority_orders_count_in_denominator():
    cap = PriorityCapTracker(GatePickupConfig(priority_cap_pct=10.0, priority_cap_min_orders=0))
    for i in range(29):
        cap.try_accept(1, i * 0.1, False)
    assert cap.allowed_now(1, 3.0) == 3


# ----------------------------------------------------------------------------- priority decision
def _opt(kind, eta, cost, safe=True, now=True, rid=1):
    return PriorityOption(kind, rid, eta, cost, safe, now)


def test_first_in_batch_preferred_when_it_meets_sla():
    dec = decide_priority_dispatch(
        promised_min=10.0,
        options=[_opt("FIRST_IN_BATCH", 7.0, 4.0), _opt("DEDICATED", 6.0, 40.0, rid=9)],
        sla_breach_penalty_inr=15.0,
        config=CFG,
    )
    assert dec.action == "FIRST_IN_BATCH" and dec.reason == "cheapest_option_meeting_sla"


def test_dedicated_rider_when_waiting_for_batch_breaches_sla():
    dec = decide_priority_dispatch(
        promised_min=10.0,
        options=[_opt("FIRST_IN_BATCH", 16.0, 4.0, now=False), _opt("DEDICATED", 8.0, 30.0, rid=9)],
        sla_breach_penalty_inr=15.0,
        config=CFG,
    )
    assert dec.action == "DEDICATED" and dec.rider_id == 9


def test_dedicated_rejected_when_too_expensive():
    dec = decide_priority_dispatch(
        promised_min=10.0,
        options=[_opt("FIRST_IN_BATCH", 16.0, 4.0, now=False), _opt("DEDICATED", 12.0, 200.0, rid=9)],
        sla_breach_penalty_inr=15.0,
        config=CFG,
    )
    assert dec.action == "WAIT_FIRST_IN_QUEUE"


def test_unsafe_rider_never_used():
    dec = decide_priority_dispatch(
        promised_min=10.0,
        options=[_opt("DEDICATED", 5.0, 10.0, safe=False, rid=9)],
        sla_breach_penalty_inr=15.0,
        config=CFG,
    )
    assert dec.action == "WAIT_FIRST_IN_QUEUE" and dec.rider_id is None


def test_no_options_waits_at_head_of_queue():
    dec = decide_priority_dispatch(promised_min=10.0, options=[], sla_breach_penalty_inr=15.0, config=CFG)
    assert dec.action == "WAIT_FIRST_IN_QUEUE" and math.isinf(dec.predicted_delivery_min)


# ----------------------------------------------------------------------------- stops
class LineGraph:
    """Nodes on a line, 100 m apart; 10 s per 100 m (36 km/h known speed for easy maths)."""

    def route(self, u, v, t=None):
        dist = abs(u - v) * 100.0
        return [u, v], dist / 10.0, dist


def _o(idx, node, soc=None, gate=False, prio=False, door=4.0, gate_min=1.0):
    return TripOrder(idx, node, soc, 50 if soc else None, gate, prio, door, door, gate_min)


def test_gate_orders_same_society_merge_into_one_stop():
    orders = [_o(1, 51, "S1", gate=True), _o(2, 52, "S1", gate=True), _o(3, 53, "S1", gate=True), _o(4, 10)]
    plan = plan_trip(orders, start_node=0, end_node=0, start_min=0.0, graph=LineGraph(), config=CFG, speed_cap_kmph=1e9)
    gate_stops = [s for s in plan.stops if s.kind == SOCIETY_GATE]
    assert len(gate_stops) == 1 and sorted(gate_stops[0].order_idxs) == [1, 2, 3]
    assert gate_stops[0].node_id == 50
    assert gate_stops[0].service_min == pytest.approx(1.0 + 2 * CFG.gate_extra_parcel_min)
    assert plan.gate_minutes_saved == pytest.approx(12.0 - 1.5)
    assert len(plan.stops) == 2


def test_single_order_society_still_gets_gate_pickup():
    plan = plan_trip([_o(1, 51, "S1", gate=True)], start_node=0, end_node=0, start_min=0.0, graph=LineGraph(), config=CFG, speed_cap_kmph=1e9)
    assert [s.kind for s in plan.stops] == [SOCIETY_GATE]
    assert plan.stops[0].service_min == pytest.approx(1.0)


def test_priority_stop_is_first_drop_even_if_farther():
    orders = [_o(1, 5), _o(2, 40, prio=True), _o(3, 6)]
    plan = plan_trip(orders, start_node=0, end_node=0, start_min=0.0, graph=LineGraph(), config=CFG, speed_cap_kmph=1e9)
    assert plan.stops[0].order_idxs == [2]
    no_prio = plan_trip(orders, start_node=0, end_node=0, start_min=0.0, graph=LineGraph(), config=CFG, speed_cap_kmph=1e9, priority_first=False)
    assert no_prio.stops[0].order_idxs == [1]


def test_guard_desk_closed_falls_back_to_doorstep():
    orders = [_o(1, 51, "S1", gate=True), _o(2, 52, "S1", gate=True)]
    plan = plan_trip(orders, start_node=0, end_node=0, start_min=0.0, graph=LineGraph(), config=CFG, speed_cap_kmph=1e9, gate_open=lambda s, t: False)
    assert sorted(plan.fallback_order_idxs) == [1, 2]
    assert all(s.kind == DOORSTEP for s in plan.stops) and len(plan.stops) == 2


def test_speed_cap_respected_even_with_fast_noise():
    orders = [_o(1, 30), _o(2, 60)]
    plan = plan_trip(orders, start_node=0, end_node=0, start_min=0.0, graph=LineGraph(), config=CFG, speed_cap_kmph=25.0, noise=lambda: 0.3)
    assert plan.max_speed_kmph <= 25.0 + 1e-9


def test_planned_vs_actual_timeline_and_return_leg():
    plan = plan_trip([_o(1, 60, door=5.0)], start_node=0, end_node=0, start_min=100.0, graph=LineGraph(), config=CFG, speed_cap_kmph=1e9)
    s = plan.stops[0]
    assert s.arrival_min == pytest.approx(110.0)  # 6000 m at 10 m/s = 10 min
    assert s.done_min == pytest.approx(s.arrival_min + 5.0)
    assert plan.return_min == pytest.approx(s.done_min + (s.arrival_min - 100.0))
    assert plan.total_km == pytest.approx(12.0)


# ----------------------------------------------------------------------------- costs
def test_order_cost_shared_model():
    dc = DEFAULT_CONFIG
    base = order_cost_inr(OrderCostInput(km=2.0, on_time=True), dc, CFG)
    assert base == pytest.approx(dc.base_delivery_cost_inr + 2.0 * dc.cost_per_km_inr)
    late = order_cost_inr(OrderCostInput(km=2.0, on_time=False), dc, CFG)
    assert late - base == pytest.approx(dc.sla_breach_penalty_inr)
    rescued = order_cost_inr(OrderCostInput(km=2.0, on_time=True, rescues=1, escalated=True), dc, CFG)
    assert rescued - base == pytest.approx(dc.operator_rescue_cost_inr + dc.escalation_ops_cost_inr)


def test_priority_fee_reported_as_revenue_gross_and_net():
    served = [
        OrderCostInput(km=1.0, on_time=True, is_priority=True),
        OrderCostInput(km=1.0, on_time=True),
    ]
    summ = summarize_costs(served, dc=DEFAULT_CONFIG, config=CFG)
    assert summ.priority_revenue_inr == pytest.approx(CFG.priority_fee_inr)
    assert summ.cost_per_order_inr - summ.cost_per_order_net_inr == pytest.approx(CFG.priority_fee_inr / 2)


def test_ops_flagged_codes_and_unattributed_km_are_costed():
    served = [OrderCostInput(km=1.0, on_time=True)]
    a = summarize_costs(served, dc=DEFAULT_CONFIG, config=CFG)
    b = summarize_costs(served, unattributed_km=2.0, ops_flagged_codes=1, dc=DEFAULT_CONFIG, config=CFG)
    assert b.total_cost_inr - a.total_cost_inr == pytest.approx(2.0 * DEFAULT_CONFIG.cost_per_km_inr + CFG.locked_code_ops_cost_inr)
