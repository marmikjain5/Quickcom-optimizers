"""Trip planning: merged society-gate stops, priority-first drop sequence, last-50-metres timing.

A trip leaves ``start_node`` at ``start_min``, visits its stops and returns to ``end_node``.

- Doorstep orders are one stop each (rider walks in, takes the lift, waits at the door).
- Gate-pickup orders of the same society collapse into ONE ``SOCIETY_GATE`` stop at the gate
  node: one short handover to the guard (+ a small per-extra-parcel time) instead of several
  doorstep walks.
- Stops holding a priority order are visited first; the rest follow nearest-neighbour order on
  known road ETAs.
- If a guard desk is closed when the rider reaches it, those orders fall back to doorstep drops.

Two timelines are produced: ``planned`` (known traffic, mean handover times; this is the ETA
issued at dispatch) and ``actual`` (hidden travel noise, sampled handover times). Actual travel is
floored at the speed-capped minimum so riders never exceed the safety speed limit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Protocol

from app.gate_pickup.config import DEFAULT_GATE_PICKUP_CONFIG, GatePickupConfig

DOORSTEP = "DOORSTEP"
SOCIETY_GATE = "SOCIETY_GATE"


class RoutingGraph(Protocol):
    def route(self, from_node: int, to_node: int, t: float | None = None) -> tuple[list[int], float, float]: ...


@dataclass
class TripOrder:
    order_idx: int
    node_id: int
    society_id: str | None
    gate_node_id: int | None
    gate_pickup: bool
    priority: bool
    doorstep_min: float  # sampled rider handover time if dropped at the door
    doorstep_mean_min: float  # planning mean for the same
    gate_min: float  # sampled base gate handover time
    weight_kg: float = 0.5


@dataclass
class TripStop:
    seq: int
    kind: str
    node_id: int
    society_id: str | None
    order_idxs: list[int]
    km_from_prev: float
    planned_arrival_min: float
    planned_done_min: float
    arrival_min: float
    done_min: float
    service_min: float
    doorstep_equiv_min: float  # rider minutes these orders would have needed at the door


@dataclass
class TripPlan:
    start_min: float
    start_node: int
    end_node: int
    stops: list[TripStop]
    planned_return_min: float
    return_min: float
    total_km: float
    max_speed_kmph: float
    fallback_order_idxs: list[int] = field(default_factory=list)

    @property
    def order_delivered_min(self) -> dict[int, float]:
        return {oi: s.done_min for s in self.stops for oi in s.order_idxs}

    @property
    def order_planned_min(self) -> dict[int, float]:
        return {oi: s.planned_done_min for s in self.stops for oi in s.order_idxs}

    @property
    def rider_minutes(self) -> float:
        return self.return_min - self.start_min

    @property
    def gate_minutes_saved(self) -> float:
        return sum(
            max(0.0, s.doorstep_equiv_min - s.service_min) for s in self.stops if s.kind == SOCIETY_GATE
        )


@dataclass
class _PendingStop:
    kind: str
    node_id: int
    society_id: str | None
    orders: list[TripOrder]

    @property
    def priority(self) -> bool:
        return any(o.priority for o in self.orders)


def _leg(graph: RoutingGraph, u: int, v: int) -> tuple[float, float]:
    """(eta_s, length_m) on known traffic; robust to unreachable pairs."""
    if u == v:
        return 0.0, 0.0
    _, eta_s, length_m = graph.route(u, v)
    if not math.isfinite(eta_s) or not math.isfinite(length_m):
        return 240.0, 1000.0
    return float(eta_s), float(length_m)


def group_into_stops(orders: list[TripOrder]) -> list[_PendingStop]:
    """One SOCIETY_GATE stop per society for gate-pickup orders; one DOORSTEP stop per other order."""
    gate_groups: dict[str, list[TripOrder]] = {}
    stops: list[_PendingStop] = []
    for o in sorted(orders, key=lambda x: x.order_idx):
        if o.gate_pickup and o.society_id is not None and o.gate_node_id is not None:
            gate_groups.setdefault(o.society_id, []).append(o)
        else:
            stops.append(_PendingStop(DOORSTEP, o.node_id, o.society_id, [o]))
    for sid in sorted(gate_groups):
        grp = gate_groups[sid]
        stops.append(_PendingStop(SOCIETY_GATE, int(grp[0].gate_node_id), sid, grp))
    return stops


def plan_trip(
    orders: list[TripOrder],
    *,
    start_node: int,
    end_node: int,
    start_min: float,
    graph: RoutingGraph,
    config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG,
    speed_cap_kmph: float = 25.0,
    gate_open: Callable[[str, float], bool] | None = None,
    travel_factor: Callable[[float], float] | None = None,
    noise: Callable[[], float] | None = None,
    priority_first: bool = True,
) -> TripPlan:
    gate_open = gate_open or (lambda _sid, _t: True)
    travel_factor = travel_factor or (lambda _t: 1.0)
    noise = noise or (lambda: 1.0)
    cap_mps = speed_cap_kmph * 1000.0 / 3600.0

    remaining = group_into_stops(orders)
    cur = start_node
    t_plan = t_act = start_min
    total_m = 0.0
    max_speed = 0.0
    stops: list[TripStop] = []
    fallback: list[int] = []

    def _travel(u: int, v: int, t_p: float, t_a: float) -> tuple[float, float, float]:
        nonlocal max_speed
        eta_s, length_m = _leg(graph, u, v)
        planned_s = eta_s * travel_factor(t_p)
        min_safe_s = length_m / cap_mps if length_m > 0 else 0.0  # never faster than the cap
        actual_s = max(min_safe_s, eta_s * noise() * travel_factor(t_a)) if eta_s > 0 else 0.0
        if actual_s > 0:
            max_speed = max(max_speed, (length_m / actual_s) * 3.6)
        return planned_s / 60.0, actual_s / 60.0, length_m

    while remaining:
        pool = [s for s in remaining if s.priority] if priority_first else []
        pool = pool or remaining
        nxt = min(pool, key=lambda s: (_leg(graph, cur, s.node_id)[0], s.orders[0].order_idx))
        remaining.remove(nxt)

        p_min, a_min, length_m = _travel(cur, nxt.node_id, t_plan, t_act)
        arr_plan, arr_act = t_plan + p_min, t_act + a_min

        if nxt.kind == SOCIETY_GATE and not gate_open(nxt.society_id or "", arr_act):
            # Guard desk closed on arrival: fall back to doorstep drops (rider is already at the gate).
            for o in nxt.orders:
                fallback.append(o.order_idx)
                remaining.append(_PendingStop(DOORSTEP, o.node_id, o.society_id, [o]))
            # Rider moved to the gate; continue from there.
            total_m += length_m
            cur, t_plan, t_act = nxt.node_id, arr_plan, arr_act
            continue

        if nxt.kind == SOCIETY_GATE:
            extra = config.gate_extra_parcel_min * (len(nxt.orders) - 1)
            svc_act = nxt.orders[0].gate_min + extra
            svc_plan = config.gate_handover.mean() + extra
            equiv = sum(o.doorstep_min for o in nxt.orders)
        else:
            o = nxt.orders[0]
            svc_act, svc_plan, equiv = o.doorstep_min, o.doorstep_mean_min, o.doorstep_min

        total_m += length_m
        stops.append(
            TripStop(
                seq=len(stops) + 1,
                kind=nxt.kind,
                node_id=nxt.node_id,
                society_id=nxt.society_id,
                order_idxs=[o.order_idx for o in nxt.orders],
                km_from_prev=round(length_m / 1000.0, 4),
                planned_arrival_min=arr_plan,
                planned_done_min=arr_plan + svc_plan,
                arrival_min=arr_act,
                done_min=arr_act + svc_act,
                service_min=svc_act,
                doorstep_equiv_min=equiv,
            )
        )
        cur, t_plan, t_act = nxt.node_id, arr_plan + svc_plan, arr_act + svc_act

    p_min, a_min, length_m = _travel(cur, end_node, t_plan, t_act)
    total_m += length_m
    return TripPlan(
        start_min=start_min,
        start_node=start_node,
        end_node=end_node,
        stops=stops,
        planned_return_min=t_plan + p_min,
        return_min=t_act + a_min,
        total_km=total_m / 1000.0,
        max_speed_kmph=max_speed,
        fallback_order_idxs=fallback,
    )
