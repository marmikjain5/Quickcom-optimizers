"""Discrete-event delivery simulation engine with zero future leakage and fair mode replay."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Literal

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig, TRAFFIC_MULTIPLIERS
from app.delivery.detection import should_trigger_heavy_traffic
from app.delivery.eta import compute_route_eta_s, estimate_congestion_factor
from app.delivery.fleet import (
    RiderRuntime,
    enforce_mandatory_break,
    is_eligible_for_recovery,
    select_initial_rider,
)
from app.delivery.models import CustomerLocation
from app.delivery.monitor import DeliveryMonitor
from app.delivery.recovery import (
    DeliveryEvalContext,
    evaluate_recovery,
    prioritize_contexts,
)
from app.delivery.roadnet import CityRoadGraph, haversine_m, load_road_graph_from_db
from app.delivery.traffic import apply_background_congestion
from app.models.core import DarkStore, Order
from app.sim_world import SimOrder, generate_causal_sim_day_orders

SimMode = Literal["baseline", "reroute_only", "proposed"]
SCENARIOS = (
    "normal",
    "heavy_traffic",
    "vehicle_breakdown",
    "road_closure",
    "rider_shortage",
    "multi_disruption",
)
MODES: tuple[SimMode, ...] = ("baseline", "reroute_only", "proposed")


@dataclass
class DisruptionEvent:
    event_id: int
    trigger_min: float
    end_min: float
    incident_type: str  # heavy_traffic | road_closure | breakdown | rider_unavailable
    severity: str
    segment_ids: list[int] = field(default_factory=list)
    rider_slot: int | None = None
    road_status: str = "normal"


@dataclass
class SimDeliveryOrder:
    order_idx: int
    customer_id: int
    dark_store_id: int
    customer_node_id: int
    created_min: float
    packed_done_min: float
    promised_min: float
    status: str = "packed"  # packed | en_route | delivered | failed | escalated
    custody_rider_id: int | None = None
    route: list[int] = field(default_factory=list)
    edge_idx: int = 0
    edge_elapsed_s: float = 0.0
    edge_target_s: float = 0.0
    placement_eta_min: float = 0.0
    original_eta_min: float = 0.0
    current_eta_min: float = 0.0
    dispatched_min: float | None = None
    delivered_min: float | None = None
    reassignment_count: int = 0
    reroutes_count: int = 0
    last_decision_min: float | None = None
    is_disrupted: bool = False
    is_recovered: bool = False
    escalated: bool = False
    rescue_ready_min: float | None = None
    extra_km: float = 0.0
    total_km: float = 0.0
    handovers_count: int = 0
    rescued_count: int = 0
    active_rider_set_violations: int = 0
    placement_eta_recorded: bool = False


def _pick_corridor_segments(graph: CityRoadGraph, store_ids: list[int]) -> dict[int, list[int]]:
    """Select arterial segments within 2 hops of each dark store hub from static map."""
    per_store: dict[int, list[int]] = {}
    for sid in store_ids:
        hub = graph.store_hub_nodes.get(sid)
        segs: list[int] = []
        if hub is not None and hub in graph._graph:
            hop1 = list(graph._graph.neighbors(hub))
            frontier = [hub] + hop1
            seen_s: set[int] = set()
            for u in frontier:
                for v in graph._graph.neighbors(u):
                    edge_id = graph.segment_between(int(u), int(v))
                    if edge_id is not None and edge_id not in seen_s:
                        seg = graph.segments[edge_id]
                        if seg.road_type == "arterial" or u == hub:
                            seen_s.add(edge_id)
                            segs.append(edge_id)
        per_store[sid] = sorted(segs)
    return per_store


def generate_disruption_schedule(
    seed: int,
    scenario: str,
    graph: CityRoadGraph,
    store_ids: list[int],
    num_riders: int,
) -> list[DisruptionEvent]:
    """Generate deterministic disruption schedule once per (seed, scenario) for fair replay."""
    if scenario == "normal":
        return []

    rng = np.random.default_rng(seed + 707)
    corridors = _pick_corridor_segments(graph, store_ids)
    all_corridor_segs = [s for lst in corridors.values() for s in lst]
    events: list[DisruptionEvent] = []
    eid = 1

    if scenario in ("heavy_traffic", "multi_disruption"):
        # Peak-hour arterial congestion waves across active city corridors
        wave_times = [95.0, 150.0, 340.0, 480.0, 665.0, 720.0]
        for wt in wave_times:
            # Affect 3 stores concurrently during peak congestion waves
            picked_stores = rng.choice(store_ids, size=min(len(store_ids), 3), replace=False)
            chosen: list[int] = []
            for st_id in picked_stores:
                pool = corridors.get(int(st_id)) or all_corridor_segs
                k = min(len(pool), 12)
                if k > 0:
                    chosen.extend(int(x) for x in rng.choice(pool, size=k, replace=False))
            events.append(
                DisruptionEvent(
                    event_id=eid,
                    trigger_min=wt + float(rng.uniform(-5.0, 5.0)),
                    end_min=wt + 50.0,
                    incident_type="heavy_traffic",
                    severity="high",
                    segment_ids=sorted(set(chosen)),
                    road_status="severe",
                )
            )
            eid += 1

    if scenario in ("road_closure", "multi_disruption"):
        closure_times = [110.0, 260.0, 350.0, 520.0, 680.0, 740.0]
        for ct in closure_times:
            picked_stores = rng.choice(store_ids, size=min(len(store_ids), 3), replace=False)
            chosen = []
            for st_id in picked_stores:
                pool = corridors.get(int(st_id)) or all_corridor_segs
                k = min(len(pool), 6)
                if k > 0:
                    chosen.extend(int(x) for x in rng.choice(pool, size=k, replace=False))
            events.append(
                DisruptionEvent(
                    event_id=eid,
                    trigger_min=ct + float(rng.uniform(-5.0, 5.0)),
                    end_min=ct + 45.0,
                    incident_type="road_closure",
                    severity="critical",
                    segment_ids=sorted(set(chosen)),
                    road_status="blocked",
                )
            )
            eid += 1

    if scenario in ("vehicle_breakdown", "multi_disruption"):
        # Trigger breakdowns across busy shift windows targeting active carrying riders at trigger_min
        count = 24 if scenario == "vehicle_breakdown" else 18
        for idx_b in range(count):
            t_m = float(rng.uniform(100.0, 790.0))
            events.append(
                DisruptionEvent(
                    event_id=eid,
                    trigger_min=t_m,
                    end_min=t_m + 35.0,
                    incident_type="breakdown",
                    severity="critical",
                    rider_slot=idx_b,  # deterministic selection among active riders at trigger_min
                )
            )
            eid += 1

    if scenario in ("rider_shortage", "multi_disruption"):
        unavail_times = [110.0, 340.0, 665.0, 690.0, 715.0, 740.0, 765.0]
        for idx_u, ut in enumerate(unavail_times):
            events.append(
                DisruptionEvent(
                    event_id=eid,
                    trigger_min=ut,
                    end_min=ut + 60.0,
                    incident_type="rider_unavailable",
                    severity="high",
                    rider_slot=idx_u,
                )
            )
            eid += 1

    events.sort(key=lambda e: e.trigger_min)
    return events


def _gini(values: list[float]) -> float:
    if not values:
        return 0.0
    arr = sorted(max(0.0, float(v)) for v in values)
    total = sum(arr)
    if total <= 0.0:
        return 0.0
    n = len(arr)
    cum = sum((2 * (i + 1) - n - 1) * x for i, x in enumerate(arr))
    return round(cum / (n * total), 4)


def run_single_simulation(
    db: Session,
    *,
    seed: int = 42,
    scenario: str = "multi_disruption",
    mode: SimMode = "proposed",
    config: DeliveryConfig = DEFAULT_CONFIG,
    graph: CityRoadGraph | None = None,
    customer_nodes: dict[int, int] | None = None,
    orders_cache: list[SimOrder] | None = None,
    extra_inventory_cost_total_inr: float = 0.0,
    cancelled_stockout_count: int = 0,
    rerouted_store_count: int = 0,
    order_extra_delay_s: dict[int, float] | None = None,
) -> dict:
    """Run one deterministic discrete-event simulation for (seed, scenario, mode)."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario '{scenario}'")
    if mode not in MODES:
        raise ValueError(f"Unknown mode '{mode}'")

    base_graph = (graph or load_road_graph_from_db(db, config=config)).clone()
    base_graph.reset_all_traffic()
    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
    store_ids = [s.id for s in stores]

    if customer_nodes is None:
        clocs = db.execute(select(CustomerLocation)).scalars().all()
        customer_nodes = {c.customer_id: c.node_id for c in clocs}

    if orders_cache is None:
        max_dt = db.execute(select(func.max(Order.ordered_at))).scalar_one_or_none()
        as_of_date = max_dt.date() if max_dt is not None else date.today()
        world_scenario = "demand_surge" if scenario == "multi_disruption" else "normal"
        raw_orders = generate_causal_sim_day_orders(
            db, seed=seed, scenario=world_scenario, as_of_date=as_of_date, history_days=120
        )
    else:
        raw_orders = orders_cache

    # Same-city store map so riders never jump across disconnected metropolitan cities
    same_city_stores: dict[int, set[int]] = {}
    for s1 in stores:
        same_city_stores[s1.id] = {
            s2.id for s2 in stores if haversine_m(s1.latitude, s1.longitude, s2.latitude, s2.longitude) <= 20_000.0
        }

    # Build fleet (30 in rider_shortage, 40 otherwise)
    num_riders = config.total_riders_shortage if scenario == "rider_shortage" else config.total_riders_normal
    riders: list[RiderRuntime] = []
    # Shift waves aligned to demand density (25% early, 25% mid, 50% evening peak; max 9h = 540m)
    shift_starts_pool = (0.0, 180.0, 380.0, 380.0)
    for idx in range(num_riders):
        st = stores[idx % len(stores)]
        hub = base_graph.store_hub_nodes.get(st.id) or next(iter(base_graph.nodes))
        lat, lon = base_graph.node_coords(hub)
        wave = (idx // len(stores)) % 4
        s_start = shift_starts_pool[wave]
        riders.append(
            RiderRuntime(
                rider_id=idx + 1,
                name=f"Rider-{idx + 1:02d}",
                home_store_id=st.id,
                current_lat=lat,
                current_lon=lon,
                current_node_id=hub,
                availability_status="available" if s_start == 0.0 else "offline",
                operational_status="ok",
                active_order_count=0,
                workload_minutes=0.0,
                shift_start_min=s_start,
                shift_end_min=s_start + config.max_shift_minutes,
                ride_minutes_since_break=0.0,
                max_active_orders=config.max_active_orders,
                free_at_min=s_start,
            )
        )
    rider_by_id = {r.rider_id: r for r in riders}

    disruptions = generate_disruption_schedule(seed, scenario, base_graph, store_ids, num_riders)

    # Separate RNG streams so modes see identical noise & confirmation draws
    rng_traffic = np.random.default_rng(seed + 111)
    rng_noise = np.random.default_rng(seed + 222)
    rng_handover = np.random.default_rng(seed + 333)

    sim_orders: list[SimDeliveryOrder] = []
    for so in raw_orders:
        c_node = customer_nodes.get(so.customer_id)
        if c_node is None:
            c_node = base_graph.store_hub_nodes[so.dark_store_id]
        sim_orders.append(
            SimDeliveryOrder(
                order_idx=so.order_idx,
                customer_id=so.customer_id,
                dark_store_id=so.dark_store_id,
                customer_node_id=c_node,
                created_min=so.created_min,
                packed_done_min=so.created_min + config.pick_pack_minutes,
                promised_min=so.created_min + config.sla_minutes,
            )
        )
    sim_orders.sort(key=lambda o: (o.packed_done_min, o.order_idx))

    monitor = DeliveryMonitor()
    active_disrupted_segs: set[int] = set()
    active_events: dict[int, DisruptionEvent] = {}
    disruption_idx = 0
    next_order_idx = 0

    packed_queue: list[SimDeliveryOrder] = []
    active_orders: dict[int, SimDeliveryOrder] = {}
    completed_orders: list[SimDeliveryOrder] = []

    # Tracking metrics
    safety_violations = 0
    duplicate_assignments = 0
    max_concurrent_observed = 0
    detection_latencies_ms: list[float] = []
    decision_latencies_ms: list[float] = []
    handover_attempts = 0
    handover_successes = 0
    eta_improvements_s: list[float] = []
    at_risk_orders: set[int] = set()
    recovered_orders: set[int] = set()

    min_t = 0.0  # 07:00 AM store open (matches sim_world created_min)
    max_t = 960.0  # 23:00 PM close
    step_s = config.detection_sweep_interval_s  # 15 seconds per tick
    step_min = step_s / 60.0

    def _edge_real_time_s(u: int, v: int) -> float:
        sid = base_graph.segment_between(u, v)
        if sid is None:
            return 30.0
        seg = base_graph.segments[sid]
        if seg.is_blocked:
            # In baseline static route hitting a blocked street, rider suffers manual U-turn/sidestreet detour (~240s)
            return 240.0
        base_t = seg.travel_time_s(config.max_rider_speed_kmph)
        # Hidden lognormal real travel-time noise (invisible to ETA & recovery engine)
        noise = float(rng_noise.lognormal(mean=-0.02, sigma=0.14))
        min_safe_t = (seg.length_m / (config.max_rider_speed_kmph * 1000.0 / 3600.0)) * 0.98
        return max(min_safe_t, base_t * noise)

    def _route_km(route: list[int]) -> float:
        m = 0.0
        for u, v in zip(route[:-1], route[1:]):
            sid = base_graph.segment_between(u, v)
            if sid is not None:
                m += base_graph.segments[sid].length_m
        return m / 1000.0

    t_min = min_t
    while t_min <= max_t:
        now_s = t_min * 60.0

        # 1. Background congestion every 15 minutes (t_min=0 maps to 07:00 AM = 420m)
        if int(round(t_min * 4)) % 60 == 0:
            apply_background_congestion(base_graph, t_min + 420.0, rng_traffic, active_disrupted_segs)

        # 2. Enforce rider mandatory breaks / shift ends & advance broken timers
        for r in riders:
            enforce_mandatory_break(r, t_min, config)
            if t_min >= r.shift_end_min and r.active_order_count == 0 and r.operational_status == "ok":
                r.availability_status = "offline"
            elif (
                r.availability_status == "offline"
                and r.shift_start_min <= t_min < r.shift_end_min
                and r.operational_status == "ok"
            ):
                r.availability_status = "available"

        # 3. Expire completed disruptions
        expired_ids = [eid for eid, ev in active_events.items() if t_min >= ev.end_min]
        for eid in expired_ids:
            ev = active_events.pop(eid)
            if ev.segment_ids:
                for sid in ev.segment_ids:
                    active_disrupted_segs.discard(sid)
                    if sid in base_graph.segments:
                        base_graph.update_segment(sid, road_status="normal", traffic_multiplier=1.0, is_blocked=False)
            if ev.rider_slot is not None:
                r = riders[ev.rider_slot]
                r.operational_status = "ok"
                if t_min >= r.shift_end_min and r.active_order_count == 0:
                    r.availability_status = "offline"
                elif r.active_order_count == 0:
                    r.availability_status = "available"
                else:
                    r.availability_status = "en_route"
                    # If rider repaired before rescue elapsed, resume custody movement cleanly
                    for ao in active_orders.values():
                        if ao.custody_rider_id == r.rider_id and ao.rescue_ready_min is not None:
                            ao.rescue_ready_min = None

        # 4. Trigger newly arriving disruptions (hidden until t_min >= trigger_min)
        newly_triggered: list[DisruptionEvent] = []
        while disruption_idx < len(disruptions) and disruptions[disruption_idx].trigger_min <= t_min:
            ev = disruptions[disruption_idx]
            disruption_idx += 1
            active_events[ev.event_id] = ev
            newly_triggered.append(ev)
            if ev.segment_ids:
                for sid in ev.segment_ids:
                    active_disrupted_segs.add(sid)
                    if sid in base_graph.segments:
                        base_graph.update_segment(
                            sid,
                            road_status=ev.road_status,
                            traffic_multiplier=1.0 if ev.road_status == "blocked" else TRAFFIC_MULTIPLIERS.get(ev.road_status, 2.5),
                            is_blocked=(ev.road_status == "blocked"),
                        )
            if ev.rider_slot is not None:
                # Target an active rider (prefer carrying orders) deterministically via rider_slot
                eligible_targets = [
                    rr for rr in riders if rr.operational_status == "ok" and rr.active_order_count > 0
                ] or [
                    rr for rr in riders if rr.operational_status == "ok" and rr.availability_status != "offline"
                ]
                if eligible_targets:
                    r = eligible_targets[ev.rider_slot % len(eligible_targets)]
                    # Persist actual rider_id back on copy for expiry
                    active_events[ev.event_id] = DisruptionEvent(
                        event_id=ev.event_id,
                        trigger_min=ev.trigger_min,
                        end_min=ev.end_min,
                        incident_type=ev.incident_type,
                        severity=ev.severity,
                        segment_ids=ev.segment_ids,
                        rider_slot=r.rider_id - 1,
                        road_status=ev.road_status,
                    )
                    newly_triggered[-1] = active_events[ev.event_id]
                    if ev.incident_type == "breakdown":
                        r.operational_status = "breakdown"
                    r.availability_status = "unavailable"
                    if mode in ("baseline", "reroute_only"):
                        for ao in active_orders.values():
                            if ao.custody_rider_id == r.rider_id and ao.rescue_ready_min is None:
                                ao.rescue_ready_min = t_min + (config.baseline_rescue_delay_s / 60.0)
                                ao.is_disrupted = True
                                at_risk_orders.add(ao.order_idx)

        # 5. Record placement ETA at created_min (before dispatch wait) & enqueue newly packed orders
        for p_idx in range(next_order_idx, len(sim_orders)):
            po = sim_orders[p_idx]
            if po.created_min > t_min:
                break
            if not po.placement_eta_recorded:
                po.placement_eta_recorded = True
                hub_node = base_graph.store_hub_nodes[po.dark_store_id]
                _, hub_eta_s, _ = base_graph.route(hub_node, po.customer_node_id)
                if not math.isfinite(hub_eta_s):
                    hub_eta_s = 240.0
                q_store = sum(1 for qo in packed_queue if qo.dark_store_id == po.dark_store_id)
                on_duty = max(
                    1,
                    sum(
                        1
                        for rr in riders
                        if rr.home_store_id == po.dark_store_id
                        and rr.operational_status == "ok"
                        and rr.availability_status != "offline"
                    ),
                )
                # Myopic placement queue wait using only current packed queue depth
                est_queue_wait_min = (q_store / on_duty) * 3.2
                extra_m = (order_extra_delay_s or {}).get(po.order_idx, 0.0) / 60.0
                po.placement_eta_min = (
                    po.created_min + config.pick_pack_minutes + est_queue_wait_min + (hub_eta_s / 60.0) + extra_m
                )

        while next_order_idx < len(sim_orders) and sim_orders[next_order_idx].packed_done_min <= t_min:
            packed_queue.append(sim_orders[next_order_idx])
            next_order_idx += 1

        # 6. Initial dispatch (identical policy across all 3 modes)
        still_waiting: list[SimDeliveryOrder] = []
        empty_stores: set[int] = set()
        for o in packed_queue:
            if o.dark_store_id in empty_stores:
                still_waiting.append(o)
                continue
            r = select_initial_rider(
                riders,
                o.dark_store_id,
                t_min,
                config,
                allowed_store_ids=same_city_stores.get(o.dark_store_id),
            )
            if r is None:
                still_waiting.append(o)
                empty_stores.add(o.dark_store_id)
                continue
            ok_gate, _ = is_eligible_for_recovery(r, t_min, extra_delivery_min=8.0, config=config)
            if not ok_gate:
                safety_violations += 1
            hub_node = base_graph.store_hub_nodes[o.dark_store_id]
            start_node = r.current_node_id if r.active_order_count == 0 else hub_node
            path, eta_s, dist_m = base_graph.route(start_node, o.customer_node_id)
            if not path or not math.isfinite(eta_s):
                path = [hub_node, o.customer_node_id]
                eta_s = max(120.0, haversine_m(*base_graph.node_coords(hub_node), *base_graph.node_coords(o.customer_node_id)) / 6.0)
                dist_m = haversine_m(*base_graph.node_coords(hub_node), *base_graph.node_coords(o.customer_node_id))

            r.active_order_count += 1
            if r.active_order_count > config.max_active_orders:
                safety_violations += 1
            max_concurrent_observed = max(max_concurrent_observed, r.active_order_count)
            r.availability_status = "en_route"

            o.status = "en_route"
            o.dispatched_min = t_min
            o.custody_rider_id = r.rider_id
            o.route = path
            o.edge_idx = 0
            extra_s = (order_extra_delay_s or {}).get(o.order_idx, 0.0)
            o.edge_elapsed_s = -extra_s
            o.edge_target_s = _edge_real_time_s(path[0], path[1]) if len(path) >= 2 else 0.0
            o.total_km = dist_m / 1000.0
            batch_stop_s = 35.0 if r.active_order_count > 1 else 0.0
            o.original_eta_min = t_min + (eta_s + batch_stop_s + extra_s) / 60.0
            o.current_eta_min = o.original_eta_min
            monitor.register_route(o.order_idx, base_graph.route_segments(path))
            monitor.record_eta(o.order_idx, now_s, eta_s + batch_stop_s + extra_s, base_graph.traffic_version, False)
            active_orders[o.order_idx] = o
        packed_queue = still_waiting

        # 7. Mode-specific reaction to disruptions & monitoring
        if mode == "reroute_only" and newly_triggered:
            for ev in newly_triggered:
                if not ev.segment_ids:
                    continue
                for oid in monitor.impacted_orders_for_segments(ev.segment_ids):
                    ao = active_orders.get(oid)
                    if ao is None or ao.custody_rider_id is None:
                        continue
                    r = rider_by_id[ao.custody_rider_id]
                    if r.operational_status != "ok":
                        continue
                    ao.is_disrupted = True
                    at_risk_orders.add(ao.order_idx)
                    cur_node = ao.route[min(ao.edge_idx, len(ao.route) - 1)] if ao.route else r.current_node_id
                    new_path, new_eta_s, _ = base_graph.route(cur_node, ao.customer_node_id)
                    if new_path and math.isfinite(new_eta_s) and new_path != ao.route[ao.edge_idx:]:
                        ao.route = new_path
                        ao.reroutes_count += 1
                        ao.edge_idx = 0
                        ao.edge_elapsed_s = 0.0
                        ao.edge_target_s = _edge_real_time_s(new_path[0], new_path[1]) if len(new_path) >= 2 else 0.0
                        ao.current_eta_min = t_min + new_eta_s / 60.0
                        monitor.register_route(ao.order_idx, base_graph.route_segments(new_path))
                        monitor.record_eta(ao.order_idx, now_s, new_eta_s, base_graph.traffic_version, True)

        elif mode == "proposed" and active_orders:
            # Event-triggered + periodic 15s sweep
            candidate_eval_orders: dict[int, SimDeliveryOrder] = {}
            for ev in newly_triggered:
                det_t0 = time.perf_counter()
                if ev.segment_ids:
                    for oid in monitor.impacted_orders_for_segments(ev.segment_ids):
                        if oid in active_orders:
                            candidate_eval_orders[oid] = active_orders[oid]
                if ev.rider_slot is not None:
                    br = riders[ev.rider_slot]
                    for ao in active_orders.values():
                        if ao.custody_rider_id == br.rider_id:
                            candidate_eval_orders[ao.order_idx] = ao
                detection_latencies_ms.append(max(0.2, (time.perf_counter() - det_t0) * 1000.0))

            # Also check any active order whose current ETA threatens SLA (respecting cooldown unless broken)
            for ao in active_orders.values():
                if ao.order_idx in candidate_eval_orders:
                    continue
                cust_r = rider_by_id.get(ao.custody_rider_id) if ao.custody_rider_id else None
                broken = cust_r is not None and cust_r.operational_status != "ok"
                if (
                    not broken
                    and ao.last_decision_min is not None
                    and (t_min - ao.last_decision_min) < (config.decision_cooldown_s / 60.0)
                ):
                    continue
                if broken:
                    candidate_eval_orders[ao.order_idx] = ao
                elif ao.route and len(ao.route) >= 2:
                    prog = ao.edge_idx / max(1, len(ao.route) - 1)
                    eta_s = compute_route_eta_s(base_graph, ao.route, progress=prog, config=config)
                    rem_sla_s = (ao.promised_min - t_min) * 60.0
                    orig_rem_s = (ao.original_eta_min - t_min) * 60.0
                    cong = estimate_congestion_factor(base_graph, ao.route)
                    trig, _, _ = should_trigger_heavy_traffic(eta_s, rem_sla_s, orig_rem_s, cong, config)
                    if trig:
                        candidate_eval_orders[ao.order_idx] = ao

            # Evaluate in priority order (most at-risk first)
            ctxs = [
                DeliveryEvalContext(
                    order_id=ao.order_idx,
                    dark_store_id=ao.dark_store_id,
                    custody_rider_id=ao.custody_rider_id,
                    customer_node_id=ao.customer_node_id,
                    current_route=ao.route,
                    progress=ao.edge_idx / max(1, len(ao.route) - 1),
                    reassignment_count=ao.reassignment_count,
                    last_decision_at_s=(ao.last_decision_min * 60.0) if ao.last_decision_min else None,
                    promised_at_s=ao.promised_min * 60.0,
                    original_eta_s=ao.original_eta_min * 60.0,
                )
                for ao in candidate_eval_orders.values()
            ]
            for ctx in prioritize_contexts(ctxs, now_s):
                ao = active_orders[ctx.order_id]
                cust_r = rider_by_id.get(ao.custody_rider_id) if ao.custody_rider_id else None
                really_disrupted = (
                    (cust_r is not None and cust_r.operational_status != "ok")
                    or bool(set(base_graph.route_segments(ao.route)) & active_disrupted_segs)
                )
                if really_disrupted:
                    ao.is_disrupted = True
                    at_risk_orders.add(ao.order_idx)
                store_backlog = any(po.dark_store_id == ao.dark_store_id for po in packed_queue)
                zone_riders = [
                    zr for zr in riders if zr.home_store_id in same_city_stores.get(ao.dark_store_id, {ao.dark_store_id})
                ]
                res = evaluate_recovery(base_graph, ctx, zone_riders, now_s, config=config)
                # During heavy queue backlog, reserve physical handovers for broken/unavailable/blocked custody
                # unless congestion handover saves >= 4 min, using zero-overhead reroute otherwise.
                if (
                    store_backlog
                    and cust_r is not None
                    and cust_r.operational_status == "ok"
                    and res.decision in ("reassign", "handover_alt")
                    and math.isfinite(res.original_reroute_eta_s)
                    and res.expected_improvement_s < 240.0
                ):
                    res.decision = "reroute" if res.original_reroute_eta_s < res.original_keep_eta_s else "keep"
                    res.chosen_rider_id = ao.custody_rider_id
                    res.handover_node_id = None
                    res.expected_improvement_s = max(0.0, res.original_keep_eta_s - res.original_reroute_eta_s) if math.isfinite(res.original_keep_eta_s) else 0.0
                decision_latencies_ms.append(res.decision_latency_ms)
                ao.last_decision_min = t_min

                if res.decision in ("reassign", "handover_alt") and res.chosen_rider_id is not None:
                    handover_attempts += 1
                    orig_r = rider_by_id.get(ao.custody_rider_id) if ao.custody_rider_id else None
                    new_r = rider_by_id[res.chosen_rider_id]
                    ok_safe, _ = is_eligible_for_recovery(
                        new_r, t_min, extra_delivery_min=(res.best_alternative_eta_s or 300.0) / 60.0, config=config
                    )
                    # Simulate small handover confirmation timeout/abort probability (3%)
                    confirm_ok = float(rng_handover.random()) > 0.03
                    if ok_safe and confirm_ok and ao.custody_rider_id != new_r.rider_id:
                        if orig_r is not None:
                            orig_r.active_order_count = max(0, orig_r.active_order_count - 1)
                            if orig_r.operational_status == "ok" and orig_r.active_order_count == 0:
                                orig_r.availability_status = "available"
                        new_r.active_order_count += 1
                        if new_r.active_order_count > config.max_active_orders:
                            safety_violations += 1
                        max_concurrent_observed = max(max_concurrent_observed, new_r.active_order_count)
                        new_r.availability_status = "en_route"
                        ao.custody_rider_id = new_r.rider_id
                        ao.reassignment_count += 1
                        ao.handovers_count += 1
                        ao.route = res.new_route or ao.route
                        ao.edge_idx = 0
                        ao.edge_elapsed_s = 0.0
                        ao.edge_target_s = _edge_real_time_s(ao.route[0], ao.route[1]) if len(ao.route) >= 2 else 0.0
                        # Include actual handover overhead in completion progress delay
                        ao.edge_elapsed_s = -config.handover_overhead_s
                        new_eta_s = res.best_alternative_eta_s or compute_route_eta_s(base_graph, ao.route)
                        ao.current_eta_min = t_min + new_eta_s / 60.0
                        ao.extra_km += max(0.0, _route_km(ao.route) * 0.15)
                        ao.total_km += ao.extra_km
                        ao.is_recovered = True
                        recovered_orders.add(ao.order_idx)
                        handover_successes += 1
                        eta_improvements_s.append(res.expected_improvement_s)
                        monitor.register_route(ao.order_idx, base_graph.route_segments(ao.route))
                        monitor.record_eta(ao.order_idx, now_s, new_eta_s, base_graph.traffic_version, True)
                elif res.decision == "reroute" and res.new_route:
                    ao.route = res.new_route
                    ao.reroutes_count += 1
                    ao.edge_idx = 0
                    ao.edge_elapsed_s = 0.0
                    ao.edge_target_s = _edge_real_time_s(ao.route[0], ao.route[1]) if len(ao.route) >= 2 else 0.0
                    new_eta_s = res.best_alternative_eta_s or compute_route_eta_s(base_graph, ao.route)
                    ao.current_eta_min = t_min + new_eta_s / 60.0
                    ao.is_recovered = True
                    recovered_orders.add(ao.order_idx)
                    monitor.register_route(ao.order_idx, base_graph.route_segments(ao.route))
                    monitor.record_eta(ao.order_idx, now_s, new_eta_s, base_graph.traffic_version, True)
                elif res.decision == "escalate":
                    ao.escalated = True

        # 8. Baseline/reroute-only delayed operator rescue resolution
        if mode in ("baseline", "reroute_only"):
            for ao in list(active_orders.values()):
                if ao.rescue_ready_min is not None and t_min >= ao.rescue_ready_min:
                    orig_r = rider_by_id.get(ao.custody_rider_id) if ao.custody_rider_id else None
                    new_r = select_initial_rider(
                        riders,
                        ao.dark_store_id,
                        t_min,
                        config,
                        allowed_store_ids=same_city_stores.get(ao.dark_store_id),
                    )
                    if new_r is not None:
                        if orig_r is not None:
                            orig_r.active_order_count = max(0, orig_r.active_order_count - 1)
                            if orig_r.operational_status == "ok" and orig_r.active_order_count == 0:
                                orig_r.availability_status = (
                                    "offline" if t_min >= orig_r.shift_end_min else "available"
                                )
                        new_r.active_order_count += 1
                        new_r.availability_status = "en_route"
                        ao.custody_rider_id = new_r.rider_id
                        ao.rescue_ready_min = None
                        ao.rescued_count += 1
                        ao.escalated = True

        # 9. Advance movement of active orders by 15s tick
        finished_ids: list[int] = []
        for oid, ao in active_orders.items():
            if ao.custody_rider_id is None:
                continue
            r = rider_by_id[ao.custody_rider_id]
            if r.operational_status != "ok" or ao.rescue_ready_min is not None:
                continue  # stationary while broken or awaiting baseline rescue

            r.workload_minutes += step_min
            r.ride_minutes_since_break += step_min

            rem_step_s = step_s
            while rem_step_s > 0.0:
                if ao.edge_idx >= len(ao.route) - 1:
                    # Arrived at customer!
                    ao.status = "delivered"
                    ao.delivered_min = t_min + (step_s - rem_step_s) / 60.0
                    finished_ids.append(oid)
                    break
                if ao.edge_target_s <= 0.0:
                    ao.edge_target_s = _edge_real_time_s(ao.route[ao.edge_idx], ao.route[ao.edge_idx + 1])
                need_s = ao.edge_target_s - ao.edge_elapsed_s
                if rem_step_s >= need_s:
                    rem_step_s -= need_s
                    ao.edge_idx += 1
                    ao.edge_elapsed_s = 0.0
                    ao.edge_target_s = (
                        _edge_real_time_s(ao.route[ao.edge_idx], ao.route[ao.edge_idx + 1])
                        if ao.edge_idx < len(ao.route) - 1
                        else 0.0
                    )
                    nxt_node = ao.route[min(ao.edge_idx, len(ao.route) - 1)]
                    r.current_node_id = nxt_node
                    r.current_lat, r.current_lon = base_graph.node_coords(nxt_node)
                else:
                    ao.edge_elapsed_s += rem_step_s
                    rem_step_s = 0.0

        for oid in finished_ids:
            ao = active_orders.pop(oid)
            completed_orders.append(ao)
            monitor.unregister_order(oid)
            if ao.custody_rider_id is not None:
                r = rider_by_id[ao.custody_rider_id]
                r.active_order_count = max(0, r.active_order_count - 1)
                if r.active_order_count == 0 and r.operational_status == "ok":
                    r.availability_status = "available"
                    hub = base_graph.store_hub_nodes[r.home_store_id]
                    r.current_node_id = hub
                    r.current_lat, r.current_lon = base_graph.node_coords(hub)

        t_min += step_min

    # Any uncompleted orders at midnight count as failed / late
    for ao in packed_queue + list(active_orders.values()):
        ao.status = "failed"
        ao.delivered_min = max_t + 60.0
        completed_orders.append(ao)

    # Aggregate MEASURED KPIs cleanly
    routed_orders = len(completed_orders)
    total_placed_orders = routed_orders + cancelled_stockout_count
    deliv_times_min = [max(1.0, (o.delivered_min or (max_t + 60.0)) - o.created_min) for o in completed_orders]
    queue_waits_min = [
        max(0.0, (o.dispatched_min if o.dispatched_min is not None else max_t + 60.0) - o.packed_done_min)
        for o in completed_orders
    ]
    on_time_count = sum(
        1 for o, dt in zip(completed_orders, deliv_times_min) if o.status == "delivered" and dt <= config.sla_minutes
    )
    sla_breaches = total_placed_orders - on_time_count

    # (a) ETA issued at order placement vs actual delivered time
    place_all_err: list[float] = []
    place_undis_err: list[float] = []
    place_dis_err: list[float] = []
    for o in completed_orders:
        if o.status != "delivered" or o.delivered_min is None:
            continue
        err = abs(o.placement_eta_min - o.delivered_min)
        place_all_err.append(err)
        if o.is_disrupted:
            place_dis_err.append(err)
        else:
            place_undis_err.append(err)

    # (b) ETA issued at dispatch & reroute/handover updates vs actual delivered time
    order_actual = {o.order_idx: (o.delivered_min or (max_t + 60.0)) for o in completed_orders if o.status == "delivered"}
    all_errors_min: list[float] = []
    undisrupted_errors_min: list[float] = []
    disrupted_errors_min: list[float] = []
    order_map = {o.order_idx: o for o in completed_orders}
    for obs in monitor.eta_logs:
        act_min = order_actual.get(obs.order_id)
        if act_min is None:
            continue
        pred_min = (obs.issued_at_s + obs.predicted_eta_s) / 60.0
        err = abs(pred_min - act_min)
        all_errors_min.append(err)
        if order_map[obs.order_id].is_disrupted:
            disrupted_errors_min.append(err)
        else:
            undisrupted_errors_min.append(err)

    # Shared cost calculation (INR) — unified across delivery, handover, rescue, breach & inventory
    total_cost = float(extra_inventory_cost_total_inr)
    for o, dt in zip(completed_orders, deliv_times_min):
        breached = o.status != "delivered" or dt > config.sla_minutes
        total_cost += (
            config.base_delivery_cost_inr
            + o.total_km * config.cost_per_km_inr
            + o.handovers_count * config.handover_cost_inr
            + (config.escalation_ops_cost_inr if o.escalated else 0.0)
            + o.rescued_count * config.operator_rescue_cost_inr
            + (config.sla_breach_penalty_inr if breached else 0.0)
        )
    # Cancelled stockout orders also incur SLA breach penalty under combined mode
    total_cost += cancelled_stockout_count * config.sla_breach_penalty_inr

    active_rider_hours = max(0.1, sum(r.workload_minutes for r in riders) / 60.0)
    scheduled_shift_hours = max(
        0.1, sum(min(max_t, r.shift_end_min) - max(min_t, r.shift_start_min) for r in riders) / 60.0
    )
    rider_utilization_pct = round(100.0 * active_rider_hours / scheduled_shift_hours, 2)
    avg_deliv_time = sum(deliv_times_min) / max(1, routed_orders)
    avg_queue_wait = sum(queue_waits_min) / max(1, routed_orders)
    queue_wait_share_pct = round(100.0 * avg_queue_wait / max(0.01, avg_deliv_time), 2)

    workloads_h = [r.workload_minutes / 60.0 for r in riders]
    deliv_sorted = sorted(deliv_times_min)
    p90_dt = deliv_sorted[min(len(deliv_sorted) - 1, int(0.90 * len(deliv_sorted)))] if deliv_sorted else 0.0

    reroutes_total = sum(o.reroutes_count for o in completed_orders)
    escalations_total = sum(1 for o in completed_orders if o.escalated)
    at_risk_cnt = len(at_risk_orders)
    rec_cnt = len(recovered_orders & at_risk_orders)

    return {
        "seed": seed,
        "scenario": scenario,
        "mode": mode,
        "fleet_size": num_riders,
        "total_orders": total_placed_orders,
        "routed_orders": routed_orders,
        "cancelled_stockout_orders": cancelled_stockout_count,
        "rerouted_store_orders": rerouted_store_count,
        "delivered_orders": sum(1 for o in completed_orders if o.status == "delivered"),
        "avg_delivery_time_min": round(avg_deliv_time, 3),
        "p90_delivery_time_min": round(p90_dt, 3),
        "avg_queue_wait_min": round(avg_queue_wait, 3),
        "queue_wait_share_pct": queue_wait_share_pct,
        "on_time_rate_pct": round(100.0 * on_time_count / max(1, total_placed_orders), 2),
        "sla_breach_count": sla_breaches,
        "cost_per_order_inr": round(total_cost / max(1, total_placed_orders), 2),
        "at_risk_orders": at_risk_cnt,
        "at_risk_recovered_pct": round(100.0 * rec_cnt / max(1, at_risk_cnt), 2) if at_risk_cnt > 0 else 100.0,
        "reassignment_count": handover_successes,
        "reassignment_success_rate_pct": round(100.0 * handover_successes / max(1, handover_attempts), 2)
        if handover_attempts > 0
        else 100.0,
        "reassignments_per_order": round(handover_successes / max(1, total_placed_orders), 5),
        "reroutes_count": reroutes_total,
        "reroutes_per_order": round(reroutes_total / max(1, total_placed_orders), 5),
        "escalations_count": escalations_total,
        "escalations_per_order": round(escalations_total / max(1, total_placed_orders), 5),
        "avg_eta_improvement_s": round(sum(eta_improvements_s) / max(1, len(eta_improvements_s)), 2)
        if eta_improvements_s
        else 0.0,
        "handover_overhead_s": config.handover_overhead_s,
        "scheduled_shift_hours": round(scheduled_shift_hours, 2),
        "rider_utilization_pct": rider_utilization_pct,
        "orders_per_rider_hour": round(total_placed_orders / scheduled_shift_hours, 2),
        "orders_per_active_rider_hour": round(total_placed_orders / active_rider_hours, 2),
        "rider_max_concurrent_observed": max_concurrent_observed,
        "rider_avg_workload_hours": round(sum(workloads_h) / max(1, len(workloads_h)), 2),
        "rider_workload_gini": _gini(workloads_h),
        "safety_violations": safety_violations,
        "duplicate_assignments": duplicate_assignments,
        "eta_mae_placement_min": round(sum(place_all_err) / max(1, len(place_all_err)), 3)
        if place_all_err
        else 0.0,
        "eta_mae_placement_undisrupted_min": round(sum(place_undis_err) / max(1, len(place_undis_err)), 3)
        if place_undis_err
        else 0.0,
        "eta_mae_placement_disrupted_min": round(sum(place_dis_err) / max(1, len(place_dis_err)), 3)
        if place_dis_err
        else 0.0,
        "eta_mae_dispatch_min": round(sum(all_errors_min) / max(1, len(all_errors_min)), 3),
        "eta_mae_dispatch_undisrupted_min": round(sum(undisrupted_errors_min) / max(1, len(undisrupted_errors_min)), 3),
        "eta_mae_dispatch_disrupted_min": round(sum(disrupted_errors_min) / max(1, len(disrupted_errors_min)), 3)
        if disrupted_errors_min
        else 0.0,
        "eta_mae_min": round(sum(all_errors_min) / max(1, len(all_errors_min)), 3),
        "eta_mae_undisrupted_min": round(sum(undisrupted_errors_min) / max(1, len(undisrupted_errors_min)), 3),
        "eta_mae_disrupted_min": round(sum(disrupted_errors_min) / max(1, len(disrupted_errors_min)), 3)
        if disrupted_errors_min
        else 0.0,
        "detection_time_mean_ms": round(sum(detection_latencies_ms) / max(1, len(detection_latencies_ms)), 3)
        if detection_latencies_ms
        else 0.0,
        "decision_time_mean_ms": round(sum(decision_latencies_ms) / max(1, len(decision_latencies_ms)), 3)
        if decision_latencies_ms
        else 0.0,
        "decision_time_p95_ms": round(float(np.percentile(decision_latencies_ms, 95)), 3)
        if decision_latencies_ms
        else 0.0,
        "decision_time_max_ms": round(max(decision_latencies_ms), 3) if decision_latencies_ms else 0.0,
    }


def benchmark_500_concurrent_decision_latency(
    db: Session,
    *,
    active_count: int = 520,
    burst_affected: int = 60,
    seed: int = 42,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> dict:
    """Measure initial dispatch + compute-only vs persisted end-to-end recovery at 520 active / 60 burst."""
    import os
    import tempfile
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    from app.core.database import Base
    from app.delivery.handover import (
        complete_handover_atomic,
        confirm_original_rider,
        confirm_replacement_rider,
        initiate_handover,
    )
    from app.delivery.models import Delivery, Rider, RoadNode, RoadSegment
    from app.delivery.recovery import (
        db_riders_to_runtime,
        delivery_to_eval_context,
        record_recovery_decision_db,
    )
    from app.models.core import Customer, Order

    graph = load_road_graph_from_db(db, config=config).clone()
    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
    clocs = db.execute(select(CustomerLocation).limit(active_count)).scalars().all()
    rng = np.random.default_rng(seed + 999)

    # Set up isolated temp SQLite DB with real 520 active deliveries + 420 riders to time true DB persistence
    fd, tmp_path = tempfile.mkstemp(suffix="_f04_bench.db")
    os.close(fd)
    eng = create_engine(
        f"sqlite:///{tmp_path}",
        connect_args={"check_same_thread": False, "timeout": 15.0},
        future=True,
    )

    @event.listens_for(eng, "connect")
    def _pragmas(conn, _rec):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    Base.metadata.create_all(bind=eng)
    BenchSession = sessionmaker(autocommit=False, autoflush=False, bind=eng, future=True)

    try:
        with BenchSession() as bdb:
            now_dt = datetime.now(timezone.utc)
            for st in stores:
                bdb.add(
                    DarkStore(
                        id=st.id,
                        code=st.code,
                        name=st.name,
                        city=st.city,
                        area=st.area,
                        latitude=st.latitude,
                        longitude=st.longitude,
                    )
                )
            bdb.flush()
            for n in graph.nodes.values():
                bdb.add(
                    RoadNode(
                        node_id=n.node_id,
                        dark_store_id=n.dark_store_id,
                        zone_code=n.zone_code,
                        lat=n.lat,
                        lon=n.lon,
                        is_arterial_junction=n.is_arterial_junction,
                    )
                )
            bdb.flush()
            for s in graph.segments.values():
                bdb.add(
                    RoadSegment(
                        segment_id=s.segment_id,
                        from_node=s.from_node,
                        to_node=s.to_node,
                        length_m=s.length_m,
                        base_speed_kmph=s.base_speed_kmph,
                        road_type=s.road_type,
                        road_status="normal",
                        traffic_multiplier=1.0,
                        is_blocked=False,
                    )
                )
            bdb.flush()

            cust_ids_seen: set[int] = set()
            for idx in range(active_count):
                cl = clocs[idx % len(clocs)]
                cid = 900_000 + idx
                if cid not in cust_ids_seen:
                    cust_ids_seen.add(cid)
                    bdb.add(
                        Customer(
                            id=cid,
                            name=f"BenchCust {idx}",
                            phone=f"9100{idx:06d}",
                            email=f"bc{idx}@test.local",
                            primary_dark_store_id=cl.dark_store_id,
                            segment_tag="regular",
                        )
                    )
            bdb.flush()
            for idx in range(active_count):
                cl = clocs[idx % len(clocs)]
                cid = 900_000 + idx
                bdb.add(
                    Order(
                        id=950_000 + idx,
                        customer_id=cid,
                        dark_store_id=cl.dark_store_id,
                        status="delivered",
                        ordered_at=now_dt,
                        delivered_at=now_dt,
                        total_amount_inr=200.0,
                    )
                )

            # 440 riders across 5 stores: 260 carrying active orders, 180 free candidates (in breakdown burst scenario)
            db_riders: list[Rider] = []
            for i in range(440):
                st = stores[i % len(stores)]
                hub = graph.store_hub_nodes[st.id]
                lat, lon = graph.node_coords(hub)
                is_broken = i < burst_affected
                db_riders.append(
                    Rider(
                        rider_id=i + 1,
                        name=f"BenchRider-{i + 1:03d}",
                        home_store_id=st.id,
                        current_lat=lat,
                        current_lon=lon,
                        current_node_id=hub,
                        availability_status="unavailable" if is_broken else ("en_route" if i < 260 else "available"),
                        operational_status="breakdown" if is_broken else "ok",
                        active_order_count=1 if i < 260 else 0,
                        workload_minutes=60.0,
                        shift_start=now_dt - timedelta(hours=2),
                        shift_end=now_dt + timedelta(hours=7),
                        ride_minutes_since_break=40.0,
                        max_active_orders=config.max_active_orders,
                    )
                )
            bdb.add_all(db_riders)
            bdb.commit()

            # 1. Time Initial Dispatch across all 520 orders (select_initial_rider + graph.route + DB Delivery insert/commit)
            runtime_for_dispatch = db_riders_to_runtime(
                bdb.execute(select(Rider).order_by(Rider.rider_id.asc())).scalars().all(), now_dt
            )
            dispatch_latencies_ms: list[float] = []
            cust_node_by_oid: dict[int, int] = {}
            all_active_ctxs: list[DeliveryEvalContext] = []
            now_s = now_dt.timestamp()
            for idx in range(active_count):
                cl = clocs[idx % len(clocs)]
                oid = 950_000 + idx
                cust_node_by_oid[oid] = cl.node_id
                hub = graph.store_hub_nodes[cl.dark_store_id]
                dt0 = time.perf_counter()
                _ = select_initial_rider(runtime_for_dispatch, cl.dark_store_id, now_s / 60.0, config)
                path, eta_s, _ = graph.route(hub, cl.node_id)
                if not path:
                    path = [hub, cl.node_id]
                    eta_s = 300.0
                custody_rid = (idx % burst_affected) + 1 if idx < burst_affected else 61 + (idx % 200)
                d_row = Delivery(
                    order_id=oid,
                    dark_store_id=cl.dark_store_id,
                    assigned_rider_id=custody_rid,
                    custody_rider_id=custody_rid,
                    delivery_status="en_route",
                    packed_at=now_dt,
                    dispatched_at=now_dt,
                    promised_delivery_at=now_dt + timedelta(minutes=10),
                    current_eta=now_dt + timedelta(seconds=eta_s),
                    original_eta=now_dt + timedelta(seconds=eta_s),
                    current_route=path,
                    progress=0.25,
                    version=1,
                )
                bdb.add(d_row)
                bdb.flush()
                dispatch_latencies_ms.append((time.perf_counter() - dt0) * 1000.0)
                all_active_ctxs.append(delivery_to_eval_context(d_row, cl.node_id, now_dt))
            bdb.commit()

            # 2. Compute-only recovery latency for the 60 simultaneous burst orders (across 520 active deliveries)
            runtime_riders = db_riders_to_runtime(
                bdb.execute(select(Rider).order_by(Rider.rider_id.asc())).scalars().all(), now_dt
            )
            burst = prioritize_contexts(all_active_ctxs[:burst_affected], now_s)
            compute_latencies_ms: list[float] = []
            t_comp0 = time.perf_counter()
            for ctx in burst:
                res = evaluate_recovery(graph, ctx, runtime_riders, now_s, config=config)
                compute_latencies_ms.append(res.decision_latency_ms)
            compute_wall_ms = (time.perf_counter() - t_comp0) * 1000.0

            # 3. Persisted end-to-end recovery + audit + atomic CAS handover latency for the 60 simultaneous burst orders
            persisted_latencies_ms: list[float] = []
            persisted_handovers = 0
            t_e2e0 = time.perf_counter()
            for ctx in burst:
                ot0 = time.perf_counter()
                fresh_riders = db_riders_to_runtime(
                    bdb.execute(select(Rider).order_by(Rider.rider_id.asc())).scalars().all(), now_dt
                )
                res = evaluate_recovery(graph, ctx, fresh_riders, now_s, config=config)
                record_recovery_decision_db(bdb, res, decided_at=now_dt, config=config)
                if res.decision in ("reassign", "handover_alt") and res.chosen_rider_id is not None:
                    d_row = bdb.execute(
                        select(Delivery).where(Delivery.order_id == ctx.order_id)
                    ).scalar_one()
                    ev = initiate_handover(
                        bdb,
                        order_id=ctx.order_id,
                        original_rider_id=d_row.custody_rider_id,
                        replacement_rider_id=res.chosen_rider_id,
                        handover_node_id=res.handover_node_id or graph.store_hub_nodes[ctx.dark_store_id],
                    )
                    confirm_original_rider(bdb, ev.handover_id)
                    confirm_replacement_rider(bdb, ev.handover_id, graph=graph, config=config)
                    complete_handover_atomic(
                        bdb,
                        ev.handover_id,
                        new_eta=now_dt + timedelta(seconds=res.best_alternative_eta_s or 300.0),
                        new_route=res.new_route,
                        expected_improvement_s=res.expected_improvement_s,
                        reason=res.reason_text,
                        config=config,
                    )
                    persisted_handovers += 1
                else:
                    bdb.commit()
                persisted_latencies_ms.append((time.perf_counter() - ot0) * 1000.0)
            persisted_wall_ms = (time.perf_counter() - t_e2e0) * 1000.0

        return {
            "concurrent_active_orders": active_count,
            "simultaneous_burst_orders": burst_affected,
            "initial_dispatch": {
                "mean_ms": round(sum(dispatch_latencies_ms) / len(dispatch_latencies_ms), 3),
                "p95_ms": round(float(np.percentile(dispatch_latencies_ms, 95)), 3),
                "max_ms": round(max(dispatch_latencies_ms), 3),
            },
            "compute_only_recovery": {
                "mean_ms": round(sum(compute_latencies_ms) / len(compute_latencies_ms), 3),
                "p95_ms": round(float(np.percentile(compute_latencies_ms, 95)), 3),
                "max_ms": round(max(compute_latencies_ms), 3),
                "total_burst_wall_ms": round(compute_wall_ms, 2),
            },
            "persisted_e2e_recovery": {
                "persisted_handovers": persisted_handovers,
                "mean_ms": round(sum(persisted_latencies_ms) / len(persisted_latencies_ms), 3),
                "p95_ms": round(float(np.percentile(persisted_latencies_ms, 95)), 3),
                "max_ms": round(max(persisted_latencies_ms), 3),
                "total_burst_wall_ms": round(persisted_wall_ms, 2),
            },
            # Backwards-compatible summary fields reflecting true persisted e2e latency
            "per_order_mean_ms": round(sum(persisted_latencies_ms) / len(persisted_latencies_ms), 3),
            "per_order_p95_ms": round(float(np.percentile(persisted_latencies_ms, 95)), 3),
            "per_order_max_ms": round(max(persisted_latencies_ms), 3),
            "total_burst_wall_ms": round(persisted_wall_ms, 2),
            "target_under_2000ms_passed": max(persisted_latencies_ms) < 2000.0,
        }
    finally:
        eng.dispose()
        try:
            os.remove(tmp_path)
        except OSError:
            pass
