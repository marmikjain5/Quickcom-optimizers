"""Feature 06 trip-based discrete-time simulator (15 s ticks) for one seeded day.

Modes (same orders, same disruptions, same customer draws -> fair replay):

- ``baseline``      first-available home rider, FIFO, up to ``baseline_max_orders_per_trip``
                    orders (shared ``max_active_orders`` = 2), doorstep handover for everyone,
                    15-minute manual rescue on rider breakdown (Feature 04 baseline).
- ``proposed``      Proposal #1 batching engine (same-society + spatial, <= 4 orders, 12 kg,
                    detour cap) and Feature 04-style immediate rescue. Feature 06 OFF.
- ``proposed_f06``  ``proposed`` + Feature 06: priority delivery (fee, cap, SLA/cost-aware
                    first-in-batch vs dedicated rider) and society gate pickup (merged gate stops,
                    verification codes). Requires ``config.enabled`` (the feature flag); otherwise
                    it runs exactly like ``proposed``.

World reused from the team's shared simulation stack:
- orders: :func:`app.sim_world.generate_causal_sim_day_orders` (``demand_surge`` adds the
  18:00-20:00 evening surge)
- roads, background traffic, speed cap: Feature 04 road graph + traffic model
- disruptions: Feature 04 ``multi_disruption`` schedule (congestion waves, road closures,
  breakdowns, rider unavailability) plus an evening rain window that slows travel
- rider safety: Feature 04 hard safety gate (shift, mandatory break, workload) and break rules
- costs: the shared INR cost model (``SHARED_CONFIG``)

Unlike the Feature 04 simulator, riders here carry an ordered trip: they spend last-50-metres
handover time at every stop and ride back to the store, which is exactly the rider time
Feature 06 targets.
"""

from __future__ import annotations

import heapq
import math
import time
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG, TRAFFIC_MULTIPLIERS, DeliveryConfig
from app.delivery.fleet import RiderRuntime, enforce_mandatory_break, is_eligible_for_recovery
from app.delivery.models import CustomerLocation
from app.delivery.roadnet import CityRoadGraph, haversine_m, load_road_graph_from_db
from app.delivery.sim import DisruptionEvent, generate_disruption_schedule
from app.delivery.traffic import apply_background_congestion
from app.gate_pickup.batching_adapter import BatchCandidate, StoreLocation, group_orders
from app.gate_pickup.codes import CodeStatus, VerificationCodeService
from app.gate_pickup.config import DEFAULT_GATE_PICKUP_CONFIG, GatePickupConfig
from app.gate_pickup.costs import OrderCostInput, summarize_costs
from app.gate_pickup.priority import PriorityCapTracker, PriorityOption, decide_priority_dispatch
from app.gate_pickup.societies import SocietyWorld, build_society_world
from app.gate_pickup.stops import SOCIETY_GATE, TripOrder, TripPlan, plan_trip
from app.models.core import DarkStore, Order, Product
from app.sim_world import SimOrder, generate_causal_sim_day_orders

F06Mode = Literal["baseline", "proposed", "proposed_f06"]
F06_MODES: tuple[F06Mode, ...] = ("baseline", "proposed", "proposed_f06")
F06_SCENARIOS = ("normal", "surge_and_disruption")

DISPATCH_END_MIN = 960.0  # 23:00 store close (t=0 is 07:00)
HARD_END_MIN = 1080.0  # trips in progress may finish until 01:00
STEP_S = 15.0


# --------------------------------------------------------------------------- world
@dataclass
class F06World:
    """Everything that is identical across modes for one (seed, scenario)."""

    seed: int
    scenario: str
    graph: CityRoadGraph
    stores: list[DarkStore]
    customer_nodes: dict[int, int]
    raw_orders: list[SimOrder]
    product_category: dict[int, str]
    societies: SocietyWorld
    draws: dict[str, np.ndarray]


def load_world(
    db: Session,
    *,
    seed: int,
    scenario: str,
    config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG,
    graph: CityRoadGraph | None = None,
    customer_nodes: dict[int, int] | None = None,
) -> F06World:
    if scenario not in F06_SCENARIOS:
        raise ValueError(f"Unknown Feature 06 scenario '{scenario}'")
    graph = graph or load_road_graph_from_db(db)
    if customer_nodes is None:
        customer_nodes = {c.customer_id: c.node_id for c in db.execute(select(CustomerLocation)).scalars().all()}
    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
    max_dt = db.execute(select(func.max(Order.ordered_at))).scalar_one_or_none()
    as_of = max_dt.date() if max_dt is not None else date.today()
    world_sc = "demand_surge" if scenario == "surge_and_disruption" else "normal"
    raw = generate_causal_sim_day_orders(db, seed=seed, scenario=world_sc, as_of_date=as_of, history_days=120)
    cats = {p.id: p.category for p in db.execute(select(Product)).scalars().all()}
    societies = build_society_world(graph, seed, config)

    n = len(raw)
    rng = np.random.default_rng(seed + 505)
    # Common random numbers: every mode sees the same customer behaviour and handover draws.
    draws = {
        "doorstep_u": rng.random(n),
        "open_u": rng.random(n),
        "gate_u": rng.random(n),
        "collect_z": rng.standard_normal(n),
        "never_collect_u": rng.random(n),
        "wrong_code_u": rng.random(n),
        "priority_u": rng.random(n),
        "gate_choice_u": rng.random(n),
        "cancel_u": rng.random(n),
        "cancel_offset": rng.uniform(1.0, 8.0, n),
    }
    return F06World(seed, scenario, graph, list(stores), customer_nodes, raw, cats, societies, draws)


# --------------------------------------------------------------------------- runtime state
@dataclass
class F06Order:
    order_idx: int
    store_id: int
    node_id: int
    society_id: str | None
    gate_node_id: int | None
    created_min: float
    packed_min: float
    promised_min: float
    weight_kg: float
    urgent: bool
    doorstep_min: float
    doorstep_mean_min: float
    gate_min: float
    collect_min: float
    never_collects: bool
    wrong_attempts: int
    wants_priority: bool
    wants_gate: bool
    cancel_at_min: float | None
    is_priority: bool = False
    priority_declined: str | None = None
    priority_action: str | None = None
    gate_pickup: bool = False
    fallback_doorstep: bool = False
    status: str = "created"  # created|queued|en_route|delivered|cancelled|failed
    dispatched_min: float | None = None
    delivered_min: float | None = None
    planned_delivery_min: float | None = None
    rider_id: int | None = None
    km: float = 0.0
    handovers: int = 0
    rescued: int = 0
    escalated: bool = False
    reassigned: bool = False
    cancelled_while: str | None = None

    @property
    def order_id(self) -> str:
        return f"F06-{self.order_idx}"

    @property
    def klass(self) -> str:
        if self.is_priority:
            return "priority"
        if self.gate_pickup and not self.fallback_doorstep:
            return "gate_pickup"
        return "normal"


@dataclass
class ActiveTrip:
    trip_id: int
    rider_id: int
    store_id: int
    plan: TripPlan
    order_idxs: list[int]
    next_stop: int = 0
    extra_km: float = 0.0
    dedicated_priority: bool = False
    down_minutes: float = 0.0  # breakdown downtime inside the trip window (not riding time)

    def remaining_order_idxs(self) -> list[int]:
        return [oi for s in self.plan.stops[self.next_stop :] for oi in s.order_idxs]

    def current_node(self) -> int:
        if self.next_stop == 0:
            return self.plan.start_node
        return self.plan.stops[self.next_stop - 1].node_id

    def last_done_min(self) -> float:
        if self.next_stop == 0:
            return self.plan.start_min
        return self.plan.stops[self.next_stop - 1].done_min


@dataclass
class RiderState:
    rt: RiderRuntime
    trip: ActiveTrip | None = None
    down_until: float | None = None  # breakdown / unavailability end
    return_at: float | None = None  # back at store (after breakdown or borrowed trip)
    trips: int = 0


def _percentile(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    return float(np.percentile(vals, q))


# --------------------------------------------------------------------------- simulation
def run_f06_simulation(
    db: Session | None,
    *,
    seed: int = 42,
    scenario: str = "surge_and_disruption",
    mode: F06Mode = "proposed_f06",
    config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG,
    delivery_config: DeliveryConfig = DEFAULT_CONFIG,
    world: F06World | None = None,
    capture_snapshots: bool = False,
    snapshot_every_min: float = 15.0,
    include_order_outcomes: bool = False,
) -> dict:
    """Run one deterministic Feature 06 day and return KPIs (plus optional snapshots)."""
    if mode not in F06_MODES:
        raise ValueError(f"Unknown mode '{mode}'")
    if world is None:
        if db is None:
            raise ValueError("db or world is required")
        world = load_world(db, seed=seed, scenario=scenario, config=config)
    seed, scenario = world.seed, world.scenario
    f06_on = mode == "proposed_f06" and config.enabled
    batching_on = mode in ("proposed", "proposed_f06")
    recovery_on = mode in ("proposed", "proposed_f06")

    graph = world.graph.clone()
    graph.reset_all_traffic()
    stores = world.stores
    store_ids = [s.id for s in stores]
    hub = {sid: graph.store_hub_nodes[sid] for sid in store_ids}
    hub_loc = {sid: StoreLocation(sid, *graph.node_coords(hub[sid])) for sid in store_ids}
    same_city = {
        s1.id: {s2.id for s2 in stores if s2.id != s1.id and haversine_m(s1.latitude, s1.longitude, s2.latitude, s2.longitude) <= 20_000.0}
        for s1 in stores
    }
    soc_world = world.societies
    dc = delivery_config

    # ---- fleet -------------------------------------------------------------------------
    riders: list[RiderState] = []
    rid = 1
    for st in stores:
        for k in range(config.riders_per_store):
            s_start = config.shift_starts_pool[k % len(config.shift_starts_pool)]
            lat, lon = graph.node_coords(hub[st.id])
            riders.append(
                RiderState(
                    RiderRuntime(
                        rider_id=rid,
                        name=f"F06-Rider-{rid:03d}",
                        home_store_id=st.id,
                        current_lat=lat,
                        current_lon=lon,
                        current_node_id=hub[st.id],
                        availability_status="available" if s_start == 0.0 else "offline",
                        shift_start_min=s_start,
                        shift_end_min=s_start + dc.max_shift_minutes,
                        max_active_orders=config.max_orders_per_trip,
                        free_at_min=s_start,
                    )
                )
            )
            rid += 1
    rider_by_id = {r.rt.rider_id: r for r in riders}
    riders_by_store: dict[int, list[RiderState]] = {sid: [r for r in riders if r.rt.home_store_id == sid] for sid in store_ids}

    # Trip-level safety config: Feature 06 trips may carry up to max_orders_per_trip parcels
    # (Proposal #1's batch cap); the rest of the hard safety gate (shift, break) is unchanged.
    from dataclasses import replace as _dc_replace

    trip_safety_cfg = _dc_replace(dc, max_active_orders=max(config.max_orders_per_trip, dc.max_active_orders))

    # ---- disruptions --------------------------------------------------------------------
    if scenario == "surge_and_disruption":
        disruptions = generate_disruption_schedule(seed, "multi_disruption", graph, store_ids, len(riders))
    else:
        disruptions = []
    active_events: dict[int, DisruptionEvent] = {}
    disrupted_segs: set[int] = set()
    d_idx = 0
    rain_on = scenario == "surge_and_disruption"

    def travel_factor(t: float) -> float:
        if rain_on and config.rain_window[0] <= t < config.rain_window[1]:
            return config.rain_travel_multiplier
        return 1.0

    rng_traffic = np.random.default_rng(seed + 111)
    rng_noise = np.random.default_rng(seed + 222)

    def noise() -> float:
        return float(rng_noise.lognormal(mean=-0.02, sigma=0.14))

    def gate_open(society_id: str, t: float) -> bool:
        soc = soc_world.societies.get(society_id)
        return bool(soc and soc.desk_open_at(t))

    # ---- orders -------------------------------------------------------------------------
    d = world.draws
    orders: list[F06Order] = []
    for i, so in enumerate(world.raw_orders):
        node = world.customer_nodes.get(so.customer_id, hub[so.dark_store_id])
        soc = soc_world.for_node(node)
        cats = [world.product_category.get(pid, "") for pid, _ in so.lines]
        weight = sum(config.category_weight_kg.get(c, config.default_unit_weight_kg) * q for c, (_, q) in zip(cats, so.lines))
        urgent = any(c in config.urgent_categories for c in cats)
        if soc is not None and soc.is_gated:
            scale = float(np.clip(soc.avg_walk_min / config.in_society_walk_median_min, 0.6, 1.6))
            rng_d = config.doorstep_handover
            door = (rng_d.low + d["doorstep_u"][i] * (rng_d.high - rng_d.low)) * scale
            door_mean = rng_d.mean() * scale
        else:
            rng_o = config.open_street_handover
            door = rng_o.low + d["open_u"][i] * (rng_o.high - rng_o.low)
            door_mean = rng_o.mean()
        g = config.gate_handover
        peak = any(a <= so.created_min < b for a, b in config.peak_windows) or (
            rain_on and config.rain_window[0] <= so.created_min < config.rain_window[1]
        )
        p_prio = config.priority_base_prob * (config.priority_peak_multiplier if peak else 1.0) * (
            config.priority_urgent_multiplier if urgent else 1.0
        )
        wrong = 0
        if d["wrong_code_u"][i] < config.wrong_code_lockout_prob:
            wrong = config.code_max_failed_attempts
        elif d["wrong_code_u"][i] < config.wrong_code_lockout_prob + config.wrong_code_once_prob:
            wrong = 1
        orders.append(
            F06Order(
                order_idx=so.order_idx,
                store_id=so.dark_store_id,
                node_id=node,
                society_id=soc.society_id if soc else None,
                gate_node_id=soc.gate_node_id if soc else None,
                created_min=so.created_min,
                packed_min=so.created_min + dc.pick_pack_minutes,
                promised_min=so.created_min + dc.sla_minutes,
                weight_kg=max(0.1, weight),
                urgent=urgent,
                doorstep_min=float(door),
                doorstep_mean_min=float(door_mean),
                gate_min=float(g.low + d["gate_u"][i] * (g.high - g.low)),
                collect_min=float(math.exp(math.log(config.collect_median_min) + config.collect_sigma * d["collect_z"][i])),
                never_collects=bool(d["never_collect_u"][i] < config.never_collect_prob),
                wrong_attempts=wrong,
                wants_priority=bool(d["priority_u"][i] < min(0.9, p_prio)),
                wants_gate=bool(d["gate_choice_u"][i] < config.gate_pickup_prob),
                cancel_at_min=(so.created_min + float(d["cancel_offset"][i])) if d["cancel_u"][i] < config.cancel_prob else None,
            )
        )
    orders.sort(key=lambda o: (o.created_min, o.order_idx))
    by_idx = {o.order_idx: o for o in orders}
    cancel_queue = sorted((o.cancel_at_min, o.order_idx) for o in orders if o.cancel_at_min is not None)
    c_idx = 0

    codes = VerificationCodeService(config, seed=seed + 909)
    cap = PriorityCapTracker(config)
    queues: dict[int, list[F06Order]] = {sid: [] for sid in store_ids}
    created_ptr = 0
    packed_pending: list[tuple[float, int]] = []  # heap (packed_min, idx)
    trips: dict[int, ActiveTrip] = {}
    trip_counter = 0
    gate_events: list[tuple[float, int, str]] = []  # heap (time, idx, kind)
    pending_rescue: list[tuple[float, int, list[int], int]] = []  # (ready_min, broken_rider, orders, from_node)

    # ---- KPIs accumulators ----------------------------------------------------------------
    decision_ms_per_order: list[float] = []
    safety_violations = 0
    speed_violations = 0
    duplicate_assignments = 0
    workload_violations = 0
    max_speed = 0.0
    max_orders_trip = 0
    trip_sizes: list[int] = []
    trip_stops: list[int] = []
    gate_minutes_saved = 0.0
    gate_stops = 0
    gate_parcels = 0
    rescues = 0
    orphan_km = 0.0
    breaks_taken = 0
    priority_evaluations = 0
    max_ride_since_break = 0.0
    max_concurrent_active = 0
    snapshots: list[dict] = []
    next_snapshot = 0.0

    # ------------------------------------------------------------------ helpers
    def trip_orders(idxs: list[int]) -> list[TripOrder]:
        out = []
        for oi in idxs:
            o = by_idx[oi]
            out.append(
                TripOrder(
                    order_idx=oi,
                    node_id=o.node_id,
                    society_id=o.society_id,
                    gate_node_id=o.gate_node_id,
                    gate_pickup=o.gate_pickup and not o.fallback_doorstep,
                    priority=o.is_priority,
                    doorstep_min=o.doorstep_min,
                    doorstep_mean_min=o.doorstep_mean_min,
                    gate_min=o.gate_min,
                    weight_kg=o.weight_kg,
                )
            )
        return out

    def make_plan(idxs: list[int], start_node: int, end_node: int, start_min: float) -> TripPlan:
        return plan_trip(
            trip_orders(idxs),
            start_node=start_node,
            end_node=end_node,
            start_min=start_min,
            graph=graph,
            config=config,
            speed_cap_kmph=dc.max_rider_speed_kmph,
            gate_open=gate_open,
            travel_factor=travel_factor,
            noise=noise,
            priority_first=f06_on,
        )

    def start_trip(r: RiderState, idxs: list[int], plan: TripPlan, t: float, *, store_id: int, extra_km: float = 0.0, dedicated: bool = False) -> None:
        nonlocal trip_counter, max_speed, speed_violations, max_orders_trip, duplicate_assignments, workload_violations
        for other in trips.values():
            if set(idxs) & set(other.remaining_order_idxs()):
                duplicate_assignments += 1
        if len(idxs) > config.max_orders_per_trip:
            workload_violations += 1
        trip_counter += 1
        trip = ActiveTrip(trip_counter, r.rt.rider_id, store_id, plan, list(idxs), extra_km=extra_km, dedicated_priority=dedicated)
        trips[trip.trip_id] = trip
        r.trip = trip
        r.trips += 1
        r.rt.active_order_count = len(idxs)
        r.rt.availability_status = "en_route"
        max_orders_trip = max(max_orders_trip, len(idxs))
        max_speed = max(max_speed, plan.max_speed_kmph)
        if plan.max_speed_kmph > dc.max_rider_speed_kmph + 1e-6:
            speed_violations += 1
        for oi in idxs:
            o = by_idx[oi]
            if o.dispatched_min is None:
                o.dispatched_min = t
            o.status = "en_route"
            o.rider_id = r.rt.rider_id
            if codes.has(o.order_id):
                codes.assign_custody(o.order_id, r.rt.rider_id)
        for oi in plan.fallback_order_idxs:
            by_idx[oi].fallback_doorstep = True
        planned = plan.order_planned_min
        for oi in idxs:
            if oi in planned:
                by_idx[oi].planned_delivery_min = planned[oi]

    def finish_trip_accounting(trip: ActiveTrip) -> None:
        nonlocal gate_minutes_saved, gate_stops, gate_parcels, orphan_km
        km_total = trip.plan.total_km + trip.extra_km
        if not trip.order_idxs:
            orphan_km += km_total  # e.g. broken rider riding back empty: still a cost
            return
        share = km_total / len(trip.order_idxs)
        for oi in trip.order_idxs:
            by_idx[oi].km += share
        trip_sizes.append(len(trip.order_idxs))
        trip_stops.append(len(trip.plan.stops))
        for s in trip.plan.stops:
            if s.kind == SOCIETY_GATE:
                gate_stops += 1
                gate_parcels += len(s.order_idxs)
                gate_minutes_saved += max(0.0, s.doorstep_equiv_min - s.service_min)

    def eligible(r: RiderState, t: float, extra_min: float) -> bool:
        return is_eligible_for_recovery(r.rt, t, extra_delivery_min=extra_min, config=trip_safety_cfg)[0]

    def eligible_resume(r: RiderState, t: float, idxs: list[int], at_node: int, store_id: int) -> bool:
        probe = make_plan(idxs, at_node, hub[store_id], t)
        saved = r.rt.active_order_count, r.rt.availability_status
        r.rt.active_order_count, r.rt.availability_status = 0, "available"
        ok = eligible(r, t, probe.planned_return_min - t)
        r.rt.active_order_count, r.rt.availability_status = saved
        return ok

    def idle_riders(store_id: int, t: float) -> list[RiderState]:
        out = [
            r
            for r in riders_by_store[store_id]
            if r.trip is None and r.down_until is None and r.return_at is None and r.rt.operational_status == "ok"
            and r.rt.availability_status == "available"
        ]
        out.sort(key=lambda r: (r.rt.workload_minutes, r.rt.rider_id))
        return out

    def leg_minutes(u: int, v: int, t: float) -> tuple[float, float]:
        if u == v:
            return 0.0, 0.0
        _, eta_s, length_m = graph.route(u, v)
        if not math.isfinite(eta_s):
            return 4.0, 1.0
        return eta_s / 60.0 * travel_factor(t), length_m / 1000.0

    def replan_remaining(trip: ActiveTrip, keep_idxs: list[int], start_node: int, start_min: float, rider: RiderState) -> None:
        """Re-plan the not-yet-delivered part of a trip (cancellation / rescue)."""
        done_part = trip.plan.stops[: trip.next_stop]
        done_km = sum(s.km_from_prev for s in done_part)
        trip.extra_km += done_km
        new_plan = make_plan(keep_idxs, start_node, hub[rider.rt.home_store_id], start_min)
        trip.plan = new_plan
        trip.next_stop = 0
        delivered_already = [oi for s in done_part for oi in s.order_idxs]
        trip.order_idxs = delivered_already + [oi for oi in trip.order_idxs if oi in keep_idxs and oi not in delivered_already]
        planned = new_plan.order_planned_min
        for oi in keep_idxs:
            by_idx[oi].planned_delivery_min = planned.get(oi, by_idx[oi].planned_delivery_min)
        for oi in new_plan.fallback_order_idxs:
            by_idx[oi].fallback_doorstep = True

    def complete_stop(trip: ActiveTrip, stop_i: int) -> None:
        s = trip.plan.stops[stop_i]
        for oi in s.order_idxs:
            o = by_idx[oi]
            if o.status != "en_route":
                continue
            o.status = "delivered"
            o.delivered_min = s.done_min
            if s.kind == SOCIETY_GATE and codes.has(o.order_id):
                codes.mark_parcel_at_gate(o.order_id, s.done_min)
                if not o.never_collects:
                    heapq.heappush(gate_events, (s.done_min + o.collect_min, oi, "collect"))
            elif codes.has(o.order_id) and codes.get(o.order_id).is_active:
                codes.cancel(o.order_id, s.done_min, "desk_closed_doorstep_fallback")

    # ------------------------------------------------------------------ main loop
    t = 0.0
    step_min = STEP_S / 60.0
    while t <= HARD_END_MIN:
        # 1. Background traffic every 15 minutes
        if int(round(t * 4)) % 60 == 0 and t <= DISPATCH_END_MIN:
            apply_background_congestion(graph, t + 420.0, rng_traffic, disrupted_segs)

        # 2. Disruption expiry / triggers
        for eid in [e for e, ev in active_events.items() if t >= ev.end_min]:
            ev = active_events.pop(eid)
            for sid in ev.segment_ids:
                disrupted_segs.discard(sid)
                if sid in graph.segments:
                    graph.update_segment(sid, road_status="normal", traffic_multiplier=1.0, is_blocked=False)
        while d_idx < len(disruptions) and disruptions[d_idx].trigger_min <= t:
            ev = disruptions[d_idx]
            d_idx += 1
            active_events[ev.event_id] = ev
            for sid in ev.segment_ids:
                disrupted_segs.add(sid)
                if sid in graph.segments:
                    graph.update_segment(
                        sid,
                        road_status=ev.road_status,
                        traffic_multiplier=1.0 if ev.road_status == "blocked" else TRAFFIC_MULTIPLIERS.get(ev.road_status, 2.5),
                        is_blocked=(ev.road_status == "blocked"),
                    )
            if ev.rider_slot is not None:
                carrying = [r for r in riders if r.trip is not None and r.down_until is None and r.trip.remaining_order_idxs()]
                pool = carrying or [r for r in riders if r.down_until is None and r.rt.availability_status != "offline"]
                if pool:
                    victim = pool[ev.rider_slot % len(pool)]
                    victim.down_until = ev.end_min
                    victim.rt.operational_status = "breakdown" if ev.incident_type == "breakdown" else "ok"
                    victim.rt.availability_status = "unavailable"
                    if victim.trip is not None:
                        trip = victim.trip
                        # Stops already finished before the breakdown are delivered
                        while trip.next_stop < len(trip.plan.stops) and trip.plan.stops[trip.next_stop].done_min <= t:
                            complete_stop(trip, trip.next_stop)
                            trip.next_stop += 1
                        remaining = [oi for oi in trip.remaining_order_idxs() if by_idx[oi].status == "en_route"]
                        at_node = trip.current_node()
                        # Truncate the broken rider's trip; it rides back to its store once repaired.
                        trip.plan.stops = trip.plan.stops[: trip.next_stop]
                        trip.order_idxs = [oi for oi in trip.order_idxs if oi not in remaining]
                        back_min, back_km = leg_minutes(at_node, hub[victim.rt.home_store_id], ev.end_min)
                        trip.down_minutes += max(0.0, ev.end_min - max(t, trip.last_done_min()))
                        trip.plan.return_min = max(ev.end_min, t, trip.last_done_min()) + back_min
                        trip.extra_km += back_km
                        if remaining:
                            delay = 0.0 if recovery_on else dc.baseline_rescue_delay_s / 60.0
                            pending_rescue.append((t + delay, victim.rt.rider_id, remaining, at_node))
                            for oi in remaining:
                                o = by_idx[oi]
                                o.reassigned = True
                                if recovery_on:
                                    o.handovers += 1
                                else:
                                    o.rescued += 1
                                    o.escalated = True

        # 3. Riders: shifts, breaks, returns, repairs
        for r in riders:
            if r.down_until is not None and t >= r.down_until:
                r.down_until = None
                r.rt.operational_status = "ok"
                if r.trip is None:
                    r.return_at = t + leg_minutes(r.rt.current_node_id, hub[r.rt.home_store_id], t)[0]
            if r.trip is not None and r.down_until is None:
                trip = r.trip
                while trip.next_stop < len(trip.plan.stops) and trip.plan.stops[trip.next_stop].done_min <= t:
                    complete_stop(trip, trip.next_stop)
                    trip.next_stop += 1
                if trip.next_stop >= len(trip.plan.stops) and t >= trip.plan.return_min:
                    finish_trip_accounting(trip)
                    dur = max(0.0, trip.plan.return_min - trip.plan.start_min - trip.down_minutes)
                    r.rt.workload_minutes += dur
                    r.rt.ride_minutes_since_break += dur
                    max_ride_since_break = max(max_ride_since_break, r.rt.ride_minutes_since_break)
                    r.rt.active_order_count = 0
                    r.rt.current_node_id = hub[r.rt.home_store_id]
                    r.trip = None
                    trips.pop(trip.trip_id, None)
                    r.rt.availability_status = "available"
            if r.return_at is not None and t >= r.return_at:
                r.return_at = None
                r.rt.current_node_id = hub[r.rt.home_store_id]
                r.rt.availability_status = "available"
            if r.trip is None and r.down_until is None and r.return_at is None:
                early = dc.break_after_minutes - dc.break_buffer_min - config.early_break_margin_min
                if (
                    r.rt.availability_status == "available"
                    and r.rt.ride_minutes_since_break >= early
                    and t < r.rt.shift_end_min
                ):
                    # Too close to the break limit for a typical trip: take the mandatory break now
                    # instead of idling ineligible (keeps the break rule and avoids a dead fleet).
                    r.rt.ride_minutes_since_break = max(r.rt.ride_minutes_since_break, dc.break_after_minutes)
                    breaks_taken += 1
                elif r.rt.ride_minutes_since_break >= dc.break_after_minutes and r.rt.availability_status == "available":
                    breaks_taken += 1
                enforce_mandatory_break(r.rt, t, trip_safety_cfg)
                if t >= r.rt.shift_end_min:
                    r.rt.availability_status = "offline"
                elif (
                    r.rt.availability_status == "offline" and r.rt.shift_start_min <= t
                ) or r.rt.availability_status == "unavailable":
                    r.rt.availability_status = "available"

        # 4. Pending rescues (Feature 04-style immediate in proposed modes, 15-min manual in baseline)
        still_pending = []
        for ready, broken_id, idxs, at_node in pending_rescue:
            idxs = [oi for oi in idxs if by_idx[oi].status == "en_route"]
            if not idxs:
                continue
            if t < ready:
                still_pending.append((ready, broken_id, idxs, at_node))
                continue
            broken = rider_by_id[broken_id]
            store_id = broken.rt.home_store_id
            candidates = [r for r in idle_riders(store_id, t) if eligible(r, t, 25.0)]
            if candidates:
                new_r = candidates[0]
                reach_min, reach_km = leg_minutes(hub[store_id], at_node, t)
                start = t + reach_min + dc.handover_overhead_s / 60.0
                plan = make_plan(idxs, at_node, hub[store_id], start)
                start_trip(new_r, idxs, plan, t, store_id=store_id, extra_km=reach_km)
                rescues += 1
            elif broken.down_until is None and eligible_resume(broken, t, idxs, at_node, store_id):
                # Original rider repaired before any rescuer was free: it resumes the trip itself.
                plan = make_plan(idxs, at_node, hub[store_id], t)
                if broken.trip is not None:
                    finish_trip_accounting(broken.trip)
                    trips.pop(broken.trip.trip_id, None)
                    broken.trip = None
                broken.return_at = None
                start_trip(broken, idxs, plan, t, store_id=store_id)
            else:
                still_pending.append((ready, broken_id, idxs, at_node))
        pending_rescue = still_pending

        # 5. Cancellations (same draws in every mode)
        while c_idx < len(cancel_queue) and cancel_queue[c_idx][0] <= t:
            _, oi = cancel_queue[c_idx]
            c_idx += 1
            o = by_idx[oi]
            if o.status in ("delivered", "cancelled", "failed"):
                continue
            prev = o.status
            o.status = "cancelled"
            o.cancelled_while = prev
            if codes.has(o.order_id):
                codes.cancel(o.order_id, t, "order_cancelled")
            if prev == "queued":
                queues[o.store_id] = [q for q in queues[o.store_id] if q.order_idx != oi]
            elif prev == "en_route" and o.rider_id is not None:
                r = rider_by_id[o.rider_id]
                trip = r.trip
                if trip is not None and r.down_until is None and oi in trip.remaining_order_idxs():
                    while trip.next_stop < len(trip.plan.stops) and trip.plan.stops[trip.next_stop].done_min <= t:
                        complete_stop(trip, trip.next_stop)
                        trip.next_stop += 1
                    keep = [x for x in trip.remaining_order_idxs() if by_idx[x].status == "en_route"]
                    start_node = trip.current_node()
                    replan_remaining(trip, keep, start_node, max(t, trip.last_done_min()), r)

        # 6. New orders: customer choices, priority cap, gate codes
        while created_ptr < len(orders) and orders[created_ptr].created_min <= t:
            o = orders[created_ptr]
            created_ptr += 1
            if o.status == "cancelled":
                continue
            o.status = "created"
            if f06_on:
                o.is_priority = cap.try_accept(o.store_id, o.created_min, o.wants_priority)
                if o.wants_priority and not o.is_priority:
                    o.priority_declined = "cap_reached"
                soc = soc_world.societies.get(o.society_id) if o.society_id else None
                if (
                    not o.is_priority
                    and o.wants_gate
                    and soc is not None
                    and soc.offers_gate_pickup
                    and soc.desk_open_at(o.created_min)
                ):
                    o.gate_pickup = True
                    codes.issue(o.order_id, soc.society_id, o.created_min)
                    codes.mark_sent(o.order_id, o.created_min)  # simulated SMS/push notification
            heapq.heappush(packed_pending, (o.packed_min, o.order_idx))
        while packed_pending and packed_pending[0][0] <= t:
            _, oi = heapq.heappop(packed_pending)
            o = by_idx[oi]
            if o.status == "cancelled":
                continue
            o.status = "queued"
            queues[o.store_id].append(o)

        # 7. Dispatch
        if t <= DISPATCH_END_MIN:
            for sid in store_ids:
                q = queues[sid]
                if not q:
                    continue
                t0 = time.perf_counter()
                dispatched_here = 0
                free = idle_riders(sid, t)

                # 7a. Priority orders first (Feature 06)
                if f06_on:
                    for p in sorted([x for x in q if x.is_priority], key=lambda x: (x.created_min, x.order_idx)):
                        opts: list[PriorityOption] = []
                        to_p_min, to_p_km = leg_minutes(hub[sid], p.node_id, t)
                        svc = p.doorstep_mean_min
                        home_free = [r for r in free if eligible(r, t, 2 * to_p_min + svc + 2.0)]
                        if home_free:
                            opts.append(PriorityOption("FIRST_IN_BATCH", home_free[0].rt.rider_id, t + to_p_min + svc, to_p_km * dc.cost_per_km_inr, True, True))
                        else:
                            returns = [
                                r.trip.plan.planned_return_min
                                for r in riders_by_store[sid]
                                if r.trip is not None and r.down_until is None
                            ]
                            if returns:
                                nxt = max(t, min(returns))
                                opts.append(PriorityOption("FIRST_IN_BATCH", None, nxt + to_p_min + svc, to_p_km * dc.cost_per_km_inr, True, False))
                        for osid in sorted(same_city.get(sid, set())):
                            for br in idle_riders(osid, t):
                                dh_min, dh_km = leg_minutes(hub[osid], hub[sid], t)
                                back_min, back_km = leg_minutes(p.node_id, hub[osid], t)
                                trip_min = dh_min + to_p_min + svc + back_min
                                opts.append(
                                    PriorityOption(
                                        "DEDICATED",
                                        br.rt.rider_id,
                                        t + dh_min + to_p_min + svc,
                                        (dh_km + to_p_km + back_km) * dc.cost_per_km_inr + dc.base_delivery_cost_inr,
                                        eligible(br, t, trip_min),
                                        True,
                                    )
                                )
                                break  # nearest free rider per store is enough
                        dec = decide_priority_dispatch(
                            promised_min=p.promised_min,
                            options=opts,
                            sla_breach_penalty_inr=dc.sla_breach_penalty_inr,
                            config=config,
                        )
                        priority_evaluations += 1
                        if dec.action == "DEDICATED" and dec.rider_id is not None:
                            br = rider_by_id[dec.rider_id]
                            osid = br.rt.home_store_id
                            dh_min, dh_km = leg_minutes(hub[osid], hub[sid], t)
                            plan = make_plan([p.order_idx], hub[sid], hub[osid], t + dh_min)
                            if eligible(br, t, plan.planned_return_min - t):
                                q.remove(p)
                                p.priority_action = "DEDICATED"
                                start_trip(br, [p.order_idx], plan, t, store_id=sid, extra_km=dh_km, dedicated=True)
                                dispatched_here += 1
                        elif dec.action == "FIRST_IN_BATCH":
                            p.priority_action = p.priority_action or "FIRST_IN_BATCH"
                        else:
                            p.priority_action = p.priority_action or "WAIT_FIRST_IN_QUEUE"
                    free = idle_riders(sid, t)

                # 7b. Build trips for free riders
                while free and q:
                    if batching_on:
                        window = sorted(q, key=lambda x: (not x.is_priority, x.created_min, x.order_idx))[: config.planner_queue_window]
                        cands = [
                            BatchCandidate(
                                x.order_idx,
                                x.created_min,
                                *graph.node_coords(x.node_id),
                                x.society_id,
                                x.weight_kg,
                                x.gate_pickup,
                            )
                            for x in window
                        ]
                        groups = group_orders(cands, hub_loc[sid], config)
                        head = window[0].order_idx
                        group = next((g for g in groups if head in g), [head])
                    else:
                        fifo = sorted(q, key=lambda x: (x.packed_min, x.order_idx))
                        group, w = [], 0.0
                        for x in fifo:
                            if len(group) >= config.baseline_max_orders_per_trip:
                                break
                            if group and w + x.weight_kg > config.max_trip_weight_kg:
                                break
                            group.append(x.order_idx)
                            w += x.weight_kg
                    plan = make_plan(group, hub[sid], hub[sid], t)
                    trip_min = plan.planned_return_min - t
                    r = next((fr for fr in free if eligible(fr, t, trip_min)), None)
                    if r is None:
                        # No rider can take this trip within shift/break limits: try it solo next tick.
                        if len(group) > 1:
                            plan = make_plan(group[:1], hub[sid], hub[sid], t)
                            r = next((fr for fr in free if eligible(fr, t, plan.planned_return_min - t)), None)
                            group = group[:1]
                        if r is None:
                            break
                    start_trip(r, group, plan, t, store_id=sid)
                    gset = set(group)
                    q[:] = [x for x in q if x.order_idx not in gset]
                    free = [fr for fr in free if fr is not r]
                    dispatched_here += len(group)

                if dispatched_here:
                    per_order = (time.perf_counter() - t0) * 1000.0 / dispatched_here
                    decision_ms_per_order.extend([per_order] * dispatched_here)

        # 8. Gate collection events & code expiry
        while gate_events and gate_events[0][0] <= t:
            te, oi, _ = heapq.heappop(gate_events)
            o = by_idx[oi]
            rec = codes.get(o.order_id)
            if rec.status != CodeStatus.PARCEL_AT_GATE:
                continue
            for _ in range(o.wrong_attempts):
                bad = str((int(rec.code_plain or "0") + 1) % (10**config.code_length)).zfill(config.code_length)
                codes.verify(o.order_id, o.society_id or "", bad, te)
            if codes.get(o.order_id).status == CodeStatus.PARCEL_AT_GATE:
                codes.verify(o.order_id, o.society_id or "", rec.code_plain or "", te)
        codes.expire_due(t)

        # 9. Concurrency & snapshots
        if int(round(t * 4)) % 4 == 0:  # once per simulated minute is enough for the max
            active_now = sum(len(qq) for qq in queues.values()) + sum(
                len(tr.remaining_order_idxs()) for tr in trips.values()
            )
            max_concurrent_active = max(max_concurrent_active, active_now)
        if capture_snapshots and t >= next_snapshot and t <= DISPATCH_END_MIN:
            next_snapshot += snapshot_every_min
            snapshots.append(_snapshot(t, orders, codes, soc_world, graph, riders, active_now))

        if t > DISPATCH_END_MIN and not trips and not pending_rescue and not gate_events:
            break
        t += step_min

    # Anything still queued or en route at the hard end is a failed (late) order.
    for o in orders:
        if o.status in ("queued", "created", "en_route"):
            o.status = "failed"
            o.delivered_min = HARD_END_MIN + 60.0
    codes.expire_due(HARD_END_MIN + config.code_expiry_min + 1)

    return _aggregate(
        world=world,
        mode=mode,
        f06_on=f06_on,
        config=config,
        dc=dc,
        orders=orders,
        riders=riders,
        codes=codes,
        decision_ms=decision_ms_per_order,
        priority_evaluations=priority_evaluations,
        breaks_taken=breaks_taken,
        safety_violations=safety_violations + speed_violations + workload_violations
        + int(max_ride_since_break > dc.break_after_minutes),
        speed_violations=speed_violations,
        workload_violations=workload_violations,
        duplicate_assignments=duplicate_assignments,
        max_speed=max_speed,
        max_orders_trip=max_orders_trip,
        trip_sizes=trip_sizes,
        trip_stops=trip_stops,
        gate_minutes_saved=gate_minutes_saved,
        gate_stops=gate_stops,
        gate_parcels=gate_parcels,
        rescues=rescues,
        orphan_km=orphan_km,
        max_ride_since_break=max_ride_since_break,
        max_concurrent_active=max_concurrent_active,
        snapshots=snapshots if capture_snapshots else None,
        include_order_outcomes=include_order_outcomes,
    )


def _snapshot(t, orders, codes: VerificationCodeService, soc_world: SocietyWorld, graph, riders, active_now) -> dict:
    waiting: dict[str, int] = {}
    for rec in codes.active_codes():
        if rec.status == CodeStatus.PARCEL_AT_GATE:
            waiting[rec.society_id] = waiting.get(rec.society_id, 0) + 1
    gates = []
    for sid, n in sorted(waiting.items()):
        soc = soc_world.societies[sid]
        gates.append({"society_id": sid, "name": soc.name, "store_id": soc.dark_store_id, "lat": soc.gate_lat, "lon": soc.gate_lon, "parcels_waiting": n})
    prio = []
    for o in orders:
        if o.is_priority and o.status in ("queued", "en_route"):
            lat, lon = graph.node_coords(o.node_id)
            prio.append({"order_id": o.order_id, "store_id": o.store_id, "lat": lat, "lon": lon, "status": o.status, "action": o.priority_action})
    by_store_counts: dict[int, dict[str, int]] = {}
    by_store_recent: dict[int, list] = {}
    for rec in sorted(codes.records(), key=lambda r: -(r.at_gate_at_min or r.created_at_min)):
        st = soc_world.societies[rec.society_id].dark_store_id
        cnt = by_store_counts.setdefault(st, {s_.value: 0 for s_ in CodeStatus})
        cnt[rec.status.value] += 1
        lst = by_store_recent.setdefault(st, [])
        if len(lst) < 15:
            lst.append(rec)
    recent = [r for lst in by_store_recent.values() for r in lst]
    return {
        "t_min": round(t, 2),
        "clock": f"{7 + int(t // 60):02d}:{int(t % 60):02d}",
        "active_orders": active_now,
        "riders_on_trip": sum(1 for r in riders if r.trip is not None),
        "code_status_counts": codes.status_counts(),
        "gates_with_parcels": gates,
        "priority_orders_active": prio[:60],
        "code_status_counts_by_store": {str(k): v for k, v in sorted(by_store_counts.items())},
        "recent_codes": [
            {**codes.to_public_dict(r), "store_id": soc_world.societies[r.society_id].dark_store_id} for r in recent
        ],
    }


def _aggregate(
    *,
    world: F06World,
    mode: str,
    f06_on: bool,
    config: GatePickupConfig,
    dc: DeliveryConfig,
    orders: list[F06Order],
    riders: list[RiderState],
    codes: VerificationCodeService,
    decision_ms: list[float],
    priority_evaluations: int,
    breaks_taken: int,
    safety_violations: int,
    speed_violations: int,
    workload_violations: int,
    duplicate_assignments: int,
    max_speed: float,
    max_orders_trip: int,
    trip_sizes: list[int],
    trip_stops: list[int],
    gate_minutes_saved: float,
    gate_stops: int,
    gate_parcels: int,
    rescues: int,
    orphan_km: float,
    max_ride_since_break: float,
    max_concurrent_active: int,
    snapshots: list[dict] | None,
    include_order_outcomes: bool,
) -> dict:
    served = [o for o in orders if o.status != "cancelled"]
    cancelled = [o for o in orders if o.status == "cancelled"]
    n = max(1, len(served))
    dts = {o.order_idx: max(0.5, (o.delivered_min or HARD_END_MIN + 60.0) - o.created_min) for o in served}

    def on_time(o: F06Order) -> bool:
        return o.status == "delivered" and dts[o.order_idx] <= dc.sla_minutes

    def stats(sel: list[F06Order]) -> dict:
        vals = [dts[o.order_idx] for o in sel]
        return {
            "count": len(sel),
            "avg_min": round(float(np.mean(vals)), 3) if vals else 0.0,
            "p90_min": round(_percentile(vals, 90), 3) if vals else 0.0,
            "on_time_pct": round(100.0 * sum(1 for o in sel if on_time(o)) / max(1, len(sel)), 2),
        }

    by_class = {k: stats([o for o in served if o.klass == k]) for k in ("normal", "priority", "gate_pickup")}

    # Shared INR cost model (identical across modes) + Feature 06 extras
    code_counts = codes.status_counts()
    flagged = sum(1 for r in codes.records() if r.ops_flagged)
    priority_orders = [o for o in served if o.is_priority]
    costs = summarize_costs(
        [
            OrderCostInput(
                km=o.km,
                on_time=on_time(o),
                handovers=o.handovers,
                rescues=o.rescued,
                escalated=o.escalated,
                is_priority=o.is_priority,
                is_gate_pickup=o.klass == "gate_pickup",
            )
            for o in served
        ],
        unattributed_km=sum(o.km for o in cancelled) + orphan_km,
        ops_flagged_codes=flagged,
        dc=dc,
        config=config,
    )

    scheduled_h = max(
        0.1, sum(min(DISPATCH_END_MIN, r.rt.shift_end_min) - max(0.0, r.rt.shift_start_min) for r in riders) / 60.0
    )
    busy_h = sum(r.rt.workload_minutes for r in riders) / 60.0
    deliv = [o for o in served if o.status == "delivered"]
    eta_err = [abs(o.planned_delivery_min - o.delivered_min) for o in deliv if o.planned_delivery_min is not None]
    collected = [r for r in codes.records() if r.status == CodeStatus.COLLECTED and r.at_gate_at_min is not None]
    collect_waits = [r.collected_at_min - r.at_gate_at_min for r in collected]
    all_dts = list(dts.values())

    result = {
        "feature": "06_priority_gate_pickup",
        "seed": world.seed,
        "scenario": world.scenario,
        "mode": mode,
        "feature_flag_effective": f06_on,
        "fleet_size": len(riders),
        "stores": len(world.stores),
        "total_orders": len(orders),
        "served_orders": len(served),
        "cancelled_orders": len(cancelled),
        "delivered_orders": len(deliv),
        "failed_orders": sum(1 for o in served if o.status == "failed"),
        "avg_delivery_time_min": round(float(np.mean(all_dts)), 3) if all_dts else 0.0,
        "p90_delivery_time_min": round(_percentile(all_dts, 90), 3),
        "on_time_rate_pct": round(100.0 * sum(1 for o in served if on_time(o)) / n, 2),
        "sla_breach_count": sum(1 for o in served if not on_time(o)),
        "delivery_by_class": by_class,
        "cost_per_order_inr": costs.cost_per_order_inr,
        "cost_per_order_net_of_priority_fee_inr": costs.cost_per_order_net_inr,
        "priority_fee_revenue_inr": costs.priority_revenue_inr,
        "total_cost_inr": costs.total_cost_inr,
        "orders_per_rider_hour": round(len(served) / scheduled_h, 3),
        "orders_per_busy_rider_hour": round(len(served) / max(0.1, busy_h), 3),
        "rider_utilization_pct": round(100.0 * busy_h / scheduled_h, 2),
        "scheduled_rider_hours": round(scheduled_h, 2),
        "busy_rider_hours": round(busy_h, 2),
        "trips": len(trip_sizes),
        "avg_orders_per_trip": round(float(np.mean(trip_sizes)), 3) if trip_sizes else 0.0,
        "avg_stops_per_trip": round(float(np.mean(trip_stops)), 3) if trip_stops else 0.0,
        "max_orders_per_trip_observed": max_orders_trip,
        "gate_stops": gate_stops,
        "gate_parcels": gate_parcels,
        "gate_parcels_per_stop": round(gate_parcels / max(1, gate_stops), 3),
        "rider_minutes_saved_by_gate_handover": round(gate_minutes_saved, 1),
        "gate_doorstep_fallbacks": sum(1 for o in served if o.fallback_doorstep),
        "customer_gate_collect_wait_avg_min": round(float(np.mean(collect_waits)), 2) if collect_waits else 0.0,
        "customer_gate_collect_wait_p90_min": round(_percentile(collect_waits, 90), 2) if collect_waits else 0.0,
        "priority_requested": sum(1 for o in orders if o.wants_priority) if f06_on else 0,
        "priority_orders": len(priority_orders),
        "priority_share_pct": round(100.0 * len(priority_orders) / n, 2),
        "priority_declined_cap": sum(1 for o in orders if o.priority_declined == "cap_reached"),
        "priority_dedicated_trips": sum(1 for o in priority_orders if o.priority_action == "DEDICATED"),
        "priority_actions": {
            a: sum(1 for o in priority_orders if o.priority_action == a)
            for a in ("FIRST_IN_BATCH", "DEDICATED", "WAIT_FIRST_IN_QUEUE")
        },
        "priority_evaluations": priority_evaluations,
        "gate_codes": code_counts,
        "gate_codes_ops_flagged": flagged,
        "rescues": rescues,
        "orders_reassigned_after_disruption": sum(1 for o in served if o.reassigned),
        "gate_orders_reassigned": sum(1 for o in served if o.reassigned and o.gate_pickup),
        "gate_orders_reassigned_collected": sum(
            1
            for o in served
            if o.reassigned and o.gate_pickup and codes.has(o.order_id)
            and codes.get(o.order_id).status == CodeStatus.COLLECTED
        ),
        "cancelled_en_route": sum(1 for o in cancelled if o.cancelled_while == "en_route"),
        "cancelled_priority": sum(1 for o in cancelled if o.is_priority),
        "cancelled_priority_en_route": sum(1 for o in cancelled if o.is_priority and o.cancelled_while == "en_route"),
        "eta_mae_dispatch_min": round(float(np.mean(eta_err)), 3) if eta_err else 0.0,
        "eta_mae_min": round(float(np.mean(eta_err)), 3) if eta_err else 0.0,
        "decision_time_mean_ms": round(float(np.mean(decision_ms)), 4) if decision_ms else 0.0,
        "decision_time_p95_ms": round(_percentile(decision_ms, 95), 4) if decision_ms else 0.0,
        "decision_time_max_ms": round(max(decision_ms), 4) if decision_ms else 0.0,
        "max_concurrent_active_orders": max_concurrent_active,
        "safety_violations": safety_violations,
        "speed_violations": speed_violations,
        "workload_violations": workload_violations,
        "duplicate_assignments": duplicate_assignments,
        "max_rider_speed_kmph": round(max_speed, 2),
        "max_ride_minutes_since_break": round(max_ride_since_break, 1),
        "break_limit_violations": int(max_ride_since_break > dc.break_after_minutes),
        "breaks_taken": breaks_taken,
    }
    if include_order_outcomes:
        result["order_outcomes"] = {
            o.order_idx: {"class": o.klass, "delivery_min": round(dts[o.order_idx], 3), "on_time": on_time(o), "wants_priority": o.wants_priority}
            for o in served
        }
    if snapshots is not None:
        result["snapshots"] = snapshots
    return result
