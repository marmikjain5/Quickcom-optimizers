"""Feature 04 delivery service: DB state orchestration, live runner, and scenario cache."""

from __future__ import annotations

import json
import math
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig, TRAFFIC_MULTIPLIERS
from app.delivery.detection import (
    detect_heavy_traffic_db,
    detect_rider_disruption_db,
    detect_road_closure_db,
)
from app.delivery.eta import compute_route_eta_s, current_node_on_route
from app.delivery.fleet import is_eligible_for_recovery, seed_rider_fleet
from app.delivery.handover import (
    HandoverAbortedError,
    HandoverConflictError,
    HandoverError,
    abort_handover,
    complete_handover_atomic,
    confirm_original_rider,
    confirm_replacement_rider,
    initiate_handover,
)
from app.delivery.models import (
    CustomerLocation,
    Delivery,
    DeliveryIncident,
    EtaLog,
    HandoverEvent,
    IncidentAffectedOrder,
    ReassignmentHistory,
    RecoveryDecision,
    Rider,
    RoadNode,
    RoadSegment,
)
from app.delivery.recovery import (
    DeliveryEvalContext,
    RecoveryResult,
    db_riders_to_runtime,
    delivery_to_eval_context,
    evaluate_recovery,
    prioritize_contexts,
    record_recovery_decision_db,
)
from app.delivery.roadnet import CityRoadGraph, build_and_seed_road_network, load_road_graph_from_db
from app.delivery.scenarios import run_scenario_matrix
from app.delivery.traffic import apply_segment_status
from app.delivery.ws import ws_manager
from app.models.core import Customer, DarkStore, Order

_SCENARIO_CACHE_PATH = (
    Path(__file__).resolve().parents[3] / "docs" / "feature-04" / "scenario_results.json"
)

_GRAPH_LOCK = threading.Lock()
_CACHED_GRAPH: CityRoadGraph | None = None
_LATEST_SCENARIO_RESULT: dict[str, Any] | None = None


def get_cached_graph(db: Session, *, refresh: bool = False) -> CityRoadGraph:
    global _CACHED_GRAPH
    with _GRAPH_LOCK:
        if _CACHED_GRAPH is None or refresh:
            _CACHED_GRAPH = load_road_graph_from_db(db)
        return _CACHED_GRAPH


def invalidate_graph_cache() -> None:
    global _CACHED_GRAPH
    with _GRAPH_LOCK:
        _CACHED_GRAPH = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def seed_feature04_world(
    db: Session,
    *,
    seed: int = 42,
    reset: bool = False,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> dict[str, int]:
    """Seed road network, customer locations, 40 riders, and an initial batch of active deliveries."""
    if reset:
        for model in (
            EtaLog,
            HandoverEvent,
            ReassignmentHistory,
            RecoveryDecision,
            IncidentAffectedOrder,
            DeliveryIncident,
            Delivery,
        ):
            db.execute(delete(model))
        db.commit()

    graph = build_and_seed_road_network(db, seed=seed, config=config, reset=reset)
    invalidate_graph_cache()
    riders = seed_rider_fleet(db, graph, config=config, reset=reset)

    existing_active = db.execute(
        select(func.count(Delivery.delivery_id)).where(
            Delivery.delivery_status.notin_(("delivered", "failed"))
        )
    ).scalar_one()

    created_deliveries = 0
    if existing_active == 0:
        now = _utcnow()
        stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
        # Reset riders cleanly to available at home hub
        for r in riders:
            hub = graph.store_hub_nodes.get(r.home_store_id)
            if hub is not None:
                nlat, nlon = graph.node_coords(hub)
                r.current_node_id = hub
                r.current_lat = nlat
                r.current_lon = nlon
            r.availability_status = "available"
            r.operational_status = "ok"
            r.active_order_count = 0
            r.workload_minutes = 0.0
            r.ride_minutes_since_break = 20.0
            r.shift_start = now - timedelta(hours=2)
            r.shift_end = now + timedelta(hours=7)

        # Pick 3 active orders per dark store (15 total), leaving plenty of free riders as candidates
        clocs = {
            c.customer_id: c
            for c in db.execute(select(CustomerLocation)).scalars().all()
        }
        riders_by_store: dict[int, list[Rider]] = {}
        for r in riders:
            riders_by_store.setdefault(r.home_store_id, []).append(r)

        for st in stores:
            recent_orders = (
                db.execute(
                    select(Order)
                    .where(Order.dark_store_id == st.id, Order.status == "delivered")
                    .order_by(Order.id.desc())
                    .limit(4)
                )
                .scalars()
                .all()
            )
            store_riders = riders_by_store.get(st.id, [])
            hub_node = graph.store_hub_nodes[st.id]
            for idx, order in enumerate(recent_orders[:3]):
                cl = clocs.get(order.customer_id)
                if cl is None or idx >= len(store_riders):
                    continue
                rider = store_riders[idx]
                path, eta_s, _ = graph.route(hub_node, cl.node_id)
                if not path or not math.isfinite(eta_s) or len(path) < 3:
                    continue
                prog = 0.25 if idx == 0 else (0.15 if idx == 1 else 0.0)
                cur_n = current_node_on_route(path, prog) or hub_node
                clat, clon = graph.node_coords(cur_n)
                rider.current_node_id = cur_n
                rider.current_lat = clat
                rider.current_lon = clon
                rider.active_order_count = 1
                rider.availability_status = "en_route"

                packed_at = now - timedelta(minutes=5 + idx)
                dispatched_at = packed_at + timedelta(minutes=1)
                promised_at = packed_at + timedelta(minutes=config.sla_minutes)
                rem_eta_s = compute_route_eta_s(graph, path, progress=prog, config=config)
                full_eta_dt = now + timedelta(seconds=rem_eta_s)

                db.add(
                    Delivery(
                        order_id=order.id,
                        dark_store_id=st.id,
                        assigned_rider_id=rider.rider_id,
                        custody_rider_id=rider.rider_id,
                        delivery_status="en_route" if idx < 2 else "packed",
                        packed_at=packed_at,
                        dispatched_at=dispatched_at,
                        promised_delivery_at=promised_at,
                        current_eta=full_eta_dt,
                        original_eta=full_eta_dt,
                        current_route=path,
                        progress=prog,
                        version=1,
                        reassignment_count=0,
                    )
                )
                created_deliveries += 1
        db.commit()

    return {
        "road_nodes": db.execute(select(func.count(RoadNode.node_id))).scalar_one(),
        "road_segments": db.execute(select(func.count(RoadSegment.segment_id))).scalar_one(),
        "riders": db.execute(select(func.count(Rider.rider_id))).scalar_one(),
        "active_deliveries": db.execute(
            select(func.count(Delivery.delivery_id)).where(
                Delivery.delivery_status.notin_(("delivered", "failed"))
            )
        ).scalar_one(),
        "created_deliveries": created_deliveries,
    }


def evaluate_order_reassignment_db(
    db: Session,
    order_id: int,
    *,
    excluded_rider_ids: set[int] | None = None,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[Delivery, RecoveryResult]:
    graph = get_cached_graph(db)
    delivery = db.execute(
        select(Delivery).where(
            Delivery.order_id == order_id,
            Delivery.delivery_status.notin_(("delivered", "failed")),
        )
    ).scalar_one_or_none()
    if delivery is None:
        raise ValueError(f"Active delivery for order {order_id} not found")

    order = db.get(Order, order_id)
    cl = db.get(CustomerLocation, order.customer_id) if order else None
    cust_node = cl.node_id if cl else graph.store_hub_nodes[delivery.dark_store_id]

    now = _utcnow()
    riders = db.execute(select(Rider).order_by(Rider.rider_id.asc())).scalars().all()
    runtime_riders = db_riders_to_runtime(riders, now)
    ctx = delivery_to_eval_context(delivery, cust_node, now)
    res = evaluate_recovery(
        graph,
        ctx,
        runtime_riders,
        now.timestamp(),
        excluded_rider_ids=excluded_rider_ids,
        config=config,
    )
    return delivery, res


def execute_reassignment_db(
    db: Session,
    order_id: int,
    *,
    replacement_rider_id: int | None = None,
    handover_node_id: int | None = None,
    incident_id: int | None = None,
    override_escalated: bool = False,
    reason_override: str | None = None,
    auto_complete_handover: bool = True,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[HandoverEvent, Delivery, RecoveryResult]:
    delivery, res = evaluate_order_reassignment_db(db, order_id, config=config)

    if delivery.delivery_status == "escalated" and not override_escalated and replacement_rider_id is None:
        raise HandoverConflictError("Delivery is escalated; set override_escalated=true or specify replacement rider")

    target_rider_id = replacement_rider_id or res.chosen_rider_id
    if target_rider_id is None or target_rider_id == delivery.custody_rider_id:
        if replacement_rider_id is None and res.decision in ("keep", "reroute"):
            raise HandoverConflictError(
                f"Recovery engine recommends '{res.decision}', not reassignment: {res.reason_text}"
            )
        raise HandoverAbortedError("No eligible replacement rider available")

    orig_rider_id = delivery.custody_rider_id
    if orig_rider_id is None:
        raise HandoverError("Delivery has no custody rider to hand over from")

    graph = get_cached_graph(db)
    order = db.get(Order, order_id)
    cl = db.get(CustomerLocation, order.customer_id) if order else None
    cust_node = cl.node_id if cl else graph.store_hub_nodes[delivery.dark_store_id]

    h_node = handover_node_id or res.handover_node_id
    if h_node is None:
        h_node = current_node_on_route(delivery.current_route or [], delivery.progress) or graph.store_hub_nodes[delivery.dark_store_id]

    # Recompute route & updated customer ETA from handover node
    new_route, eta_h_cust, _ = graph.route(h_node, cust_node)
    if not new_route or not math.isfinite(eta_h_cust):
        raise HandoverAbortedError(f"Customer unreachable from handover node {h_node}")

    new_eta_s = res.best_alternative_eta_s or (eta_h_cust + config.handover_overhead_s)
    now = _utcnow()
    new_eta_dt = now + timedelta(seconds=new_eta_s)

    record_recovery_decision_db(db, res, incident_id=incident_id, decided_at=now, config=config)

    ev = initiate_handover(
        db,
        order_id=order_id,
        original_rider_id=orig_rider_id,
        replacement_rider_id=target_rider_id,
        handover_node_id=h_node,
        notify_immediately=True,
    )
    ws_manager.broadcast_sync(
        "handover_state_changed",
        {
            "handover_id": ev.handover_id,
            "order_id": order_id,
            "status": ev.status,
            "original_rider_id": orig_rider_id,
            "replacement_rider_id": target_rider_id,
            "handover_node_id": h_node,
        },
    )

    if auto_complete_handover:
        confirm_original_rider(db, ev.handover_id)
        confirm_replacement_rider(db, ev.handover_id, graph=graph, config=config)
        ev, updated_del = complete_handover_atomic(
            db,
            ev.handover_id,
            new_eta=new_eta_dt,
            new_route=new_route,
            expected_improvement_s=res.expected_improvement_s,
            reason=reason_override or res.reason_text,
            config=config,
        )
        db.add(
            EtaLog(
                order_id=order_id,
                issued_at=now,
                predicted_eta=new_eta_dt,
                traffic_version=graph.traffic_version,
                is_disrupted=True,
                mode="live",
            )
        )
        if incident_id is not None:
            inc = db.get(DeliveryIncident, incident_id)
            if inc is not None:
                inc.incident_status = "recovered"
            aff = db.execute(
                select(IncidentAffectedOrder).where(
                    IncidentAffectedOrder.incident_id == incident_id,
                    IncidentAffectedOrder.order_id == order_id,
                )
            ).scalar_one_or_none()
            if aff is not None:
                aff.impact_status = "recovered"
        db.commit()

        ws_manager.broadcast_sync(
            "handover_state_changed",
            {
                "handover_id": ev.handover_id,
                "order_id": order_id,
                "status": ev.status,
                "custody_rider_id": updated_del.custody_rider_id,
            },
        )
        ws_manager.broadcast_sync(
            "delivery_updated",
            {
                "order_id": order_id,
                "delivery_status": updated_del.delivery_status,
                "custody_rider_id": updated_del.custody_rider_id,
                "current_eta": updated_del.current_eta.isoformat() if updated_del.current_eta else None,
            },
        )
        return ev, updated_del, res

    return ev, delivery, res


def trigger_incident_and_recover_db(
    db: Session,
    *,
    incident_type: str,
    rider_id: int | None = None,
    segment_ids: list[int] | None = None,
    severity: str | None = None,
    road_status: str | None = None,
    auto_recover: bool = True,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[DeliveryIncident | None, list[RecoveryDecision]]:
    """Create incident, broadcast WS event, and optionally run recovery + atomic handover."""
    graph = get_cached_graph(db)
    now = _utcnow()
    segs = list(segment_ids or [])
    decisions_made: list[RecoveryDecision] = []

    inc: DeliveryIncident | None = None
    if incident_type in ("heavy_traffic", "road_closure", "construction"):
        if not segs:
            # Auto-pick active segments along an en_route delivery so simulated incidents always hit real deliveries
            first_del = db.execute(
                select(Delivery).where(Delivery.delivery_status.in_(("assigned", "en_route"))).limit(1)
            ).scalar_one_or_none()
            if first_del and first_del.current_route:
                route_segs = graph.route_segments(first_del.current_route)
                segs = route_segs[: min(len(route_segs), 3)]
        target_status = road_status or (
            "blocked" if incident_type == "road_closure" else ("construction" if incident_type == "construction" else "severe")
        )
        apply_segment_status(graph, segs, target_status, db=db)
        ws_manager.broadcast_sync(
            "segment_changed",
            {"segment_ids": segs, "road_status": target_status},
        )
        if incident_type == "heavy_traffic":
            inc, _ = detect_heavy_traffic_db(db, graph, segs, now, trigger_source="manual", config=config)
        else:
            inc, _ = detect_road_closure_db(
                db, graph, segs, now, incident_type=incident_type, trigger_source="manual", config=config
            )
    else:
        target_rid = rider_id
        if target_rid is None:
            busy_del = db.execute(
                select(Delivery).where(Delivery.delivery_status.in_(("assigned", "en_route"))).limit(1)
            ).scalar_one_or_none()
            target_rid = busy_del.custody_rider_id if busy_del else None
        if target_rid is None:
            raise ValueError("No active rider available for disruption")
        inc, _ = detect_rider_disruption_db(
            db, target_rid, now, incident_type=incident_type, trigger_source="manual", config=config
        )
        ws_manager.broadcast_sync(
            "rider_moved",
            {"rider_id": target_rid, "operational_status": incident_type},
        )

    if inc is None:
        return None, []

    if severity:
        inc.severity = severity
        db.commit()

    ws_manager.broadcast_sync(
        "incident_created",
        {
            "incident_id": inc.incident_id,
            "incident_type": inc.incident_type,
            "severity": inc.severity,
            "affected_order_ids": [a.order_id for a in inc.affected_orders],
        },
    )

    if auto_recover and inc.affected_orders:
        order_ids = [a.order_id for a in inc.affected_orders]
        any_recovered = False
        any_escalated = False
        for oid in order_ids:
            d, res = evaluate_order_reassignment_db(db, oid, config=config)
            dec_row = record_recovery_decision_db(db, res, incident_id=inc.incident_id, decided_at=now, config=config)
            decisions_made.append(dec_row)
            ws_manager.broadcast_sync(
                "decision_made",
                {
                    "order_id": oid,
                    "decision": res.decision,
                    "chosen_rider_id": res.chosen_rider_id,
                    "reason": res.reason_text,
                },
            )
            if res.decision in ("reassign", "handover_alt") and res.chosen_rider_id is not None:
                try:
                    execute_reassignment_db(
                        db,
                        oid,
                        replacement_rider_id=res.chosen_rider_id,
                        handover_node_id=res.handover_node_id,
                        incident_id=inc.incident_id,
                        auto_complete_handover=True,
                        config=config,
                    )
                    any_recovered = True
                except HandoverError:
                    any_escalated = True
            elif res.decision == "reroute" and res.new_route:
                d.current_route = res.new_route
                eta_s = res.best_alternative_eta_s or compute_route_eta_s(graph, res.new_route)
                d.current_eta = now + timedelta(seconds=eta_s)
                d.last_decision_at = now
                d.version += 1
                any_recovered = True
            elif res.decision == "escalate":
                d.delivery_status = "escalated"
                any_escalated = True

        inc.incident_status = (
            "recovered"
            if any_recovered and not any_escalated
            else ("partially_recovered" if any_recovered else ("escalated" if any_escalated else "open"))
        )
        db.commit()

    return inc, decisions_made


class LiveSimManager:
    """Thread-managed background live simulation stepping DB deliveries + WebSocket events."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop_flag = False
        self.status: str = "idle"
        self.scenario: str = "heavy_traffic"
        self.seed: int = 42
        self.speed_factor: float = 10.0
        self.tick_count: int = 0
        self.events_feed: list[dict[str, Any]] = []
        self._demo_step: int = 0
        self._demo_order_id: int | None = None
        self._demo_rider_a_id: int | None = None
        self._demo_incident_id: int | None = None

    def _log_event(self, stage: str, detail: str) -> None:
        entry = {
            "stage": stage,
            "detail": detail,
            "timestamp": _utcnow().isoformat(),
        }
        self.events_feed.append(entry)
        if len(self.events_feed) > 50:
            self.events_feed = self.events_feed[-50:]

    def state_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "scenario": self.scenario,
            "seed": self.seed,
            "speed_factor": self.speed_factor,
            "tick_count": self.tick_count,
            "demo_order_id": self._demo_order_id,
            "events_feed": list(self.events_feed),
        }

    def start(self, scenario: str = "heavy_traffic", seed: int = 42, speed_factor: float = 10.0) -> dict[str, Any]:
        with self._lock:
            self._stop_flag = True
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

        with self._lock:
            self._stop_flag = False
            self.status = "running"
            self.scenario = scenario
            self.seed = seed
            self.speed_factor = speed_factor
            self.tick_count = 0
            self._demo_step = 0
            self.events_feed = []

            # Reset world cleanly to a fresh packed/assigned live state
            db = SessionLocal()
            try:
                seed_feature04_world(db, seed=seed, reset=True)
                first_del = db.execute(
                    select(Delivery).where(Delivery.delivery_status == "en_route").order_by(Delivery.delivery_id.asc()).limit(1)
                ).scalar_one_or_none()
                if first_del:
                    self._demo_order_id = first_del.order_id
                    self._demo_rider_a_id = first_del.custody_rider_id
                    self._log_event(
                        "ORDER PACKED -> RIDER A ASSIGNED",
                        f"Order #{first_del.order_id} packed and assigned to Rider #{first_del.custody_rider_id}.",
                    )
            finally:
                db.close()

            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
            return self.state_dict()

    def pause(self) -> dict[str, Any]:
        with self._lock:
            if self.status == "running":
                self.status = "paused"
            elif self.status == "paused":
                self.status = "running"
            return self.state_dict()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_flag = True
            self.status = "stopped"
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        return self.state_dict()

    def _run_loop(self) -> None:
        while not self._stop_flag:
            time.sleep(max(0.25, 1.5 / max(1.0, self.speed_factor / 5.0)))
            if self._stop_flag:
                break
            if self.status == "paused":
                continue

            db = SessionLocal()
            try:
                self.tick_count += 1
                self._step_live(db)
            except Exception as exc:
                self._log_event("SIM_ERROR", str(exc))
            finally:
                db.close()

    def _step_live(self, db: Session) -> None:
        graph = get_cached_graph(db)
        now = _utcnow()

        # Execute scripted demo milestones deterministically on early ticks
        if self._demo_order_id is not None and self.scenario != "normal":
            if self.tick_count == 2:
                d = db.execute(select(Delivery).where(Delivery.order_id == self._demo_order_id)).scalar_one_or_none()
                if d and d.current_route:
                    segs = graph.route_segments(d.current_route)[:3]
                    inc_type = (
                        "road_closure"
                        if self.scenario == "road_closure"
                        else ("breakdown" if self.scenario == "vehicle_breakdown" else "heavy_traffic")
                    )
                    self._log_event(
                        f"RIDER A HITS {inc_type.upper()}",
                        f"Injecting {inc_type} impacting Order #{self._demo_order_id} (Rider #{self._demo_rider_a_id}).",
                    )
                    inc, decs = trigger_incident_and_recover_db(
                        db,
                        incident_type=inc_type,
                        rider_id=self._demo_rider_a_id if inc_type == "breakdown" else None,
                        segment_ids=segs,
                        auto_recover=True,
                    )
                    if inc:
                        self._demo_incident_id = inc.incident_id
                        self._log_event(
                            "DISRUPTION DETECTED -> CANDIDATES EVALUATED -> HANDOVER",
                            decs[0].reason_text if decs else f"Incident #{inc.incident_id} handled ({inc.incident_status}).",
                        )

        # Advance active deliveries along routes
        active = db.execute(
            select(Delivery).where(Delivery.delivery_status.in_(("packed", "assigned", "en_route")))
        ).scalars().all()
        for d in active:
            if d.delivery_status == "packed":
                d.delivery_status = "en_route"
                continue
            d.progress = min(1.0, d.progress + 0.14)
            route = d.current_route or []
            n_id = current_node_on_route(route, d.progress)
            if n_id is not None and d.custody_rider_id is not None:
                rider = db.get(Rider, d.custody_rider_id)
                if rider and rider.operational_status == "ok":
                    nlat, nlon = graph.node_coords(n_id)
                    rider.current_node_id = n_id
                    rider.current_lat = nlat
                    rider.current_lon = nlon
                    rider.workload_minutes += 0.5
                    rider.ride_minutes_since_break += 0.5
            if d.progress >= 1.0:
                d.delivery_status = "delivered"
                d.delivered_at = now
                if d.custody_rider_id is not None:
                    rider = db.get(Rider, d.custody_rider_id)
                    if rider:
                        rider.active_order_count = max(0, rider.active_order_count - 1)
                        if rider.active_order_count == 0 and rider.operational_status == "ok":
                            rider.availability_status = "available"
                if d.order_id == self._demo_order_id:
                    self._log_event(
                        "ORDER DELIVERED",
                        f"Order #{d.order_id} delivered by Rider #{d.custody_rider_id}.",
                    )
            else:
                rem_s = compute_route_eta_s(graph, route, progress=d.progress)
                if math.isfinite(rem_s):
                    d.current_eta = now + timedelta(seconds=rem_s)
        db.commit()
        ws_manager.broadcast_sync(
            "kpi_tick",
            {"tick": self.tick_count, "active_count": len(active), "status": self.status},
        )


live_sim_manager = LiveSimManager()


def get_latest_scenario_results(db: Session) -> dict[str, Any]:
    global _LATEST_SCENARIO_RESULT
    if _LATEST_SCENARIO_RESULT is not None:
        return _LATEST_SCENARIO_RESULT
    if _SCENARIO_CACHE_PATH.exists():
        try:
            _LATEST_SCENARIO_RESULT = json.loads(_SCENARIO_CACHE_PATH.read_text(encoding="utf-8"))
            return _LATEST_SCENARIO_RESULT
        except Exception:
            pass
    # Run lightweight 1-seed multi_disruption comparison on demand if file not yet written
    _LATEST_SCENARIO_RESULT = run_scenario_matrix(
        db, scenarios=("multi_disruption",), modes=("baseline", "reroute_only", "proposed"), seeds=(42,)
    )
    return _LATEST_SCENARIO_RESULT


def run_and_cache_scenario(
    db: Session,
    *,
    scenario: str = "multi_disruption",
    seed: int = 42,
    modes: list[str] | None = None,
    rescue_delay_minutes: float = 15.0,
) -> dict[str, Any]:
    global _LATEST_SCENARIO_RESULT
    target_scenarios = (
        ("normal", "heavy_traffic", "vehicle_breakdown", "road_closure", "rider_shortage", "multi_disruption")
        if scenario == "all"
        else (scenario,)
    )
    res = run_scenario_matrix(
        db,
        scenarios=target_scenarios,
        modes=tuple(modes or ["baseline", "reroute_only", "proposed"]),
        seeds=(seed,),
        rescue_delay_minutes=rescue_delay_minutes,
    )
    _LATEST_SCENARIO_RESULT = res
    return res
