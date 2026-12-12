"""FastAPI router and WebSocket endpoints for Feature 04 delivery problem handling."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.delivery.eta import compute_route_eta_s
from app.delivery.handover import (
    HandoverAbortedError,
    HandoverConflictError,
    HandoverError,
    abort_handover,
    complete_handover_atomic,
    confirm_original_rider,
    confirm_replacement_rider,
)
from app.delivery.models import (
    CustomerLocation,
    Delivery,
    DeliveryIncident,
    HandoverEvent,
    IncidentAffectedOrder,
    ReassignmentHistory,
    RecoveryDecision,
    Rider,
    RoadNode,
    RoadSegment,
)
from app.delivery.schemas import (
    ActiveDeliveryOut,
    CandidateScoreOut,
    ConfirmHandoverRequest,
    EvaluateReassignmentOut,
    HandoverOut,
    IncidentCreateRequest,
    IncidentOut,
    LiveSimStartRequest,
    NetworkOut,
    NetworkSegmentOut,
    ReassignRequest,
    ReassignmentHistoryOut,
    RecoveryAnalyticsOut,
    RecoveryDecisionOut,
    RiderOut,
    ScenarioRunRequest,
    SegmentStatusRequest,
)
from app.delivery.service import (
    evaluate_order_reassignment_db,
    execute_reassignment_db,
    get_cached_graph,
    get_latest_scenario_results,
    live_sim_manager,
    run_and_cache_scenario,
    trigger_incident_and_recover_db,
)
from app.delivery.traffic import apply_segment_status
from app.delivery.ws import ws_manager
from app.models.core import Customer, DarkStore, Order

router = APIRouter(tags=["Feature 04 - Delivery Recovery"])


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


@router.get("/api/riders", response_model=list[RiderOut])
def list_riders(
    store_id: Optional[int] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    stores = {s.id: s.code for s in db.execute(select(DarkStore)).scalars().all()}
    stmt = select(Rider).order_by(Rider.rider_id.asc())
    if store_id is not None:
        stmt = stmt.where(Rider.home_store_id == store_id)
    if status is not None:
        stmt = stmt.where(Rider.availability_status == status)
    riders = db.execute(stmt).scalars().all()
    return [
        RiderOut(
            rider_id=r.rider_id,
            name=r.name,
            home_store_id=r.home_store_id,
            home_store_code=stores.get(r.home_store_id),
            current_lat=r.current_lat,
            current_lon=r.current_lon,
            current_node_id=r.current_node_id,
            availability_status=r.availability_status,
            operational_status=r.operational_status,
            active_order_count=r.active_order_count,
            workload_minutes=round(r.workload_minutes, 2),
            shift_start=r.shift_start,
            shift_end=r.shift_end,
            ride_minutes_since_break=round(r.ride_minutes_since_break, 2),
            max_active_orders=r.max_active_orders,
        )
        for r in riders
    ]


@router.get("/api/riders/{rider_id}", response_model=RiderOut)
def get_rider(rider_id: int, db: Session = Depends(get_db)):
    r = db.get(Rider, rider_id)
    if r is None:
        raise HTTPException(status_code=404, detail=f"Rider {rider_id} not found")
    st = db.get(DarkStore, r.home_store_id)
    return RiderOut(
        rider_id=r.rider_id,
        name=r.name,
        home_store_id=r.home_store_id,
        home_store_code=st.code if st else None,
        current_lat=r.current_lat,
        current_lon=r.current_lon,
        current_node_id=r.current_node_id,
        availability_status=r.availability_status,
        operational_status=r.operational_status,
        active_order_count=r.active_order_count,
        workload_minutes=round(r.workload_minutes, 2),
        shift_start=r.shift_start,
        shift_end=r.shift_end,
        ride_minutes_since_break=round(r.ride_minutes_since_break, 2),
        max_active_orders=r.max_active_orders,
    )


@router.get("/api/deliveries/active", response_model=list[ActiveDeliveryOut])
def list_active_deliveries(
    store: Optional[int] = Query(default=None),
    status: Optional[str] = Query(default=None),
    at_risk: Optional[bool] = Query(default=None),
    db: Session = Depends(get_db),
):
    graph = get_cached_graph(db)
    now = datetime.now(timezone.utc)
    stores = {s.id: s.code for s in db.execute(select(DarkStore)).scalars().all()}
    riders = {r.rider_id: r for r in db.execute(select(Rider)).scalars().all()}
    clocs = {c.customer_id: c for c in db.execute(select(CustomerLocation)).scalars().all()}

    stmt = select(Delivery).where(Delivery.delivery_status.notin_(("delivered", "failed")))
    if store is not None:
        stmt = stmt.where(Delivery.dark_store_id == store)
    if status is not None:
        stmt = stmt.where(Delivery.delivery_status == status)
    deliveries = db.execute(stmt.order_by(Delivery.promised_delivery_at.asc())).scalars().all()

    out: list[ActiveDeliveryOut] = []
    for d in deliveries:
        order = db.get(Order, d.order_id)
        cust = db.get(Customer, order.customer_id) if order else None
        cl = clocs.get(order.customer_id) if order else None
        route = list(d.current_route or [])
        route_coords = [
            [graph.nodes[nid].lat, graph.nodes[nid].lon]
            for nid in route
            if nid in graph.nodes
        ]
        eta_dt = _as_utc(d.current_eta)
        prom_dt = _as_utc(d.promised_delivery_at)
        eta_rem = (eta_dt - now).total_seconds() if eta_dt else None
        sla_rem = (prom_dt - now).total_seconds() if prom_dt else None
        rider_broken = (
            d.custody_rider_id is not None
            and riders.get(d.custody_rider_id) is not None
            and riders[d.custody_rider_id].operational_status != "ok"
        )
        risk = bool(
            rider_broken
            or d.delivery_status == "escalated"
            or (eta_rem is not None and sla_rem is not None and eta_rem > sla_rem)
        )
        if at_risk is not None and risk != at_risk:
            continue

        out.append(
            ActiveDeliveryOut(
                delivery_id=d.delivery_id,
                order_id=d.order_id,
                customer_id=order.customer_id if order else None,
                customer_name=cust.name if cust else None,
                dark_store_id=d.dark_store_id,
                store_code=stores.get(d.dark_store_id),
                assigned_rider_id=d.assigned_rider_id,
                custody_rider_id=d.custody_rider_id,
                custody_rider_name=riders[d.custody_rider_id].name
                if d.custody_rider_id in riders
                else None,
                delivery_status=d.delivery_status,
                packed_at=d.packed_at,
                dispatched_at=d.dispatched_at,
                promised_delivery_at=d.promised_delivery_at,
                current_eta=d.current_eta,
                original_eta=d.original_eta,
                eta_seconds_remaining=round(eta_rem, 1) if eta_rem is not None else None,
                sla_seconds_remaining=round(sla_rem, 1) if sla_rem is not None else None,
                is_at_risk=risk,
                current_route=route,
                route_coords=route_coords,
                customer_lat=cl.lat if cl else None,
                customer_lon=cl.lon if cl else None,
                progress=round(d.progress, 3),
                version=d.version,
                reassignment_count=d.reassignment_count,
            )
        )
    return out


@router.get("/api/incidents", response_model=list[IncidentOut])
def list_incidents(
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(DeliveryIncident).order_by(DeliveryIncident.incident_id.desc())
    if status:
        stmt = stmt.where(DeliveryIncident.incident_status == status)
    incs = db.execute(stmt.limit(100)).scalars().all()
    return [
        IncidentOut(
            incident_id=i.incident_id,
            dedupe_key=i.dedupe_key,
            incident_type=i.incident_type,
            severity=i.severity,
            rider_id=i.rider_id,
            segment_ids=list(i.segment_ids or []),
            location=dict(i.location or {}),
            trigger_source=i.trigger_source,
            detection_latency_ms=i.detection_latency_ms,
            detected_at=i.detected_at,
            occurred_at=i.occurred_at,
            resolved_at=i.resolved_at,
            incident_status=i.incident_status,
            affected_order_ids=[a.order_id for a in i.affected_orders],
        )
        for i in incs
    ]


@router.post("/api/incidents/create", response_model=dict)
def create_incident(payload: IncidentCreateRequest, db: Session = Depends(get_db)):
    try:
        inc, decisions = trigger_incident_and_recover_db(
            db,
            incident_type=payload.incident_type,
            rider_id=payload.rider_id,
            segment_ids=payload.segment_ids,
            severity=payload.severity,
            road_status=payload.road_status,
            auto_recover=payload.auto_recover,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if inc is None:
        return {
            "incident": None,
            "decisions_count": 0,
            "message": "No active deliveries were pushed into SLA risk on the selected segments.",
        }

    return {
        "incident": IncidentOut(
            incident_id=inc.incident_id,
            dedupe_key=inc.dedupe_key,
            incident_type=inc.incident_type,
            severity=inc.severity,
            rider_id=inc.rider_id,
            segment_ids=list(inc.segment_ids or []),
            location=dict(inc.location or {}),
            trigger_source=inc.trigger_source,
            detection_latency_ms=inc.detection_latency_ms,
            detected_at=inc.detected_at,
            occurred_at=inc.occurred_at,
            resolved_at=inc.resolved_at,
            incident_status=inc.incident_status,
            affected_order_ids=[a.order_id for a in inc.affected_orders],
        ),
        "decisions_count": len(decisions),
    }


@router.post("/api/incidents/{incident_id}/resolve", response_model=IncidentOut)
def resolve_incident(incident_id: int, db: Session = Depends(get_db)):
    inc = db.get(DeliveryIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    graph = get_cached_graph(db)
    now = datetime.now(timezone.utc)
    if inc.segment_ids:
        apply_segment_status(graph, list(inc.segment_ids), "normal", db=db)
    if inc.rider_id is not None:
        r = db.get(Rider, inc.rider_id)
        if r is not None:
            r.operational_status = "ok"
            if r.active_order_count == 0:
                r.availability_status = "available"
    inc.incident_status = "resolved"
    inc.resolved_at = now
    db.commit()
    db.refresh(inc)
    return IncidentOut(
        incident_id=inc.incident_id,
        dedupe_key=inc.dedupe_key,
        incident_type=inc.incident_type,
        severity=inc.severity,
        rider_id=inc.rider_id,
        segment_ids=list(inc.segment_ids or []),
        location=dict(inc.location or {}),
        trigger_source=inc.trigger_source,
        detection_latency_ms=inc.detection_latency_ms,
        detected_at=inc.detected_at,
        occurred_at=inc.occurred_at,
        resolved_at=inc.resolved_at,
        incident_status=inc.incident_status,
        affected_order_ids=[a.order_id for a in inc.affected_orders],
    )


@router.post("/api/deliveries/{order_id}/evaluate-reassignment", response_model=EvaluateReassignmentOut)
def evaluate_reassignment(order_id: int, db: Session = Depends(get_db)):
    try:
        _, res = evaluate_order_reassignment_db(db, order_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return EvaluateReassignmentOut(
        order_id=res.order_id,
        decision=res.decision,
        chosen_rider_id=res.chosen_rider_id,
        handover_node_id=res.handover_node_id,
        new_route=res.new_route,
        original_keep_eta_s=round(res.original_keep_eta_s, 2)
        if math.isfinite(res.original_keep_eta_s)
        else None,
        original_reroute_eta_s=round(res.original_reroute_eta_s, 2)
        if math.isfinite(res.original_reroute_eta_s)
        else None,
        best_alternative_eta_s=round(res.best_alternative_eta_s, 2)
        if res.best_alternative_eta_s is not None and math.isfinite(res.best_alternative_eta_s)
        else None,
        expected_improvement_s=round(res.expected_improvement_s, 2),
        reason_text=res.reason_text,
        decision_latency_ms=res.decision_latency_ms,
        breach_in_progress=res.breach_in_progress,
        candidates=[CandidateScoreOut(**c.to_dict()) for c in res.candidates],
    )


@router.post("/api/deliveries/{order_id}/reassign", response_model=HandoverOut)
def reassign_delivery(order_id: int, payload: ReassignRequest, db: Session = Depends(get_db)):
    try:
        ev, updated_del, _ = execute_reassignment_db(
            db,
            order_id,
            replacement_rider_id=payload.replacement_rider_id,
            handover_node_id=payload.handover_node_id,
            incident_id=payload.incident_id,
            override_escalated=payload.override_escalated,
            reason_override=payload.reason,
            auto_complete_handover=True,
        )
    except HandoverConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (HandoverAbortedError, HandoverError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return HandoverOut(
        handover_id=ev.handover_id,
        order_id=ev.order_id,
        original_rider_id=ev.original_rider_id,
        replacement_rider_id=ev.replacement_rider_id,
        handover_node_id=ev.handover_node_id,
        status=ev.status,
        original_confirmed_at=ev.original_confirmed_at,
        replacement_confirmed_at=ev.replacement_confirmed_at,
        completed_at=ev.completed_at,
        abort_reason=ev.abort_reason,
        updated_custody_rider_id=updated_del.custody_rider_id,
        updated_eta=updated_del.current_eta,
        delivery_status=updated_del.delivery_status,
    )


@router.post("/api/deliveries/{order_id}/confirm-handover", response_model=HandoverOut)
def confirm_handover(order_id: int, payload: ConfirmHandoverRequest, db: Session = Depends(get_db)):
    graph = get_cached_graph(db)
    ev: HandoverEvent | None
    if payload.handover_id is not None:
        ev = db.get(HandoverEvent, payload.handover_id)
    else:
        ev = db.execute(
            select(HandoverEvent)
            .where(HandoverEvent.order_id == order_id)
            .order_by(HandoverEvent.handover_id.desc())
            .limit(1)
        ).scalar_one_or_none()
    if ev is None or ev.order_id != order_id:
        raise HTTPException(status_code=404, detail=f"Handover for order {order_id} not found")

    try:
        if payload.actor == "abort":
            ev = abort_handover(db, ev.handover_id, payload.abort_reason or "Aborted by operator")
        elif payload.actor == "original":
            ev = confirm_original_rider(db, ev.handover_id)
        elif payload.actor == "replacement":
            ev = confirm_replacement_rider(db, ev.handover_id, graph=graph)
        else:
            confirm_original_rider(db, ev.handover_id)
            confirm_replacement_rider(db, ev.handover_id, graph=graph)
            ev, d = complete_handover_atomic(db, ev.handover_id)
            return HandoverOut(
                handover_id=ev.handover_id,
                order_id=ev.order_id,
                original_rider_id=ev.original_rider_id,
                replacement_rider_id=ev.replacement_rider_id,
                handover_node_id=ev.handover_node_id,
                status=ev.status,
                original_confirmed_at=ev.original_confirmed_at,
                replacement_confirmed_at=ev.replacement_confirmed_at,
                completed_at=ev.completed_at,
                abort_reason=ev.abort_reason,
                updated_custody_rider_id=d.custody_rider_id,
                updated_eta=d.current_eta,
                delivery_status=d.delivery_status,
            )
    except (HandoverConflictError, HandoverAbortedError, HandoverError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return HandoverOut(
        handover_id=ev.handover_id,
        order_id=ev.order_id,
        original_rider_id=ev.original_rider_id,
        replacement_rider_id=ev.replacement_rider_id,
        handover_node_id=ev.handover_node_id,
        status=ev.status,
        original_confirmed_at=ev.original_confirmed_at,
        replacement_confirmed_at=ev.replacement_confirmed_at,
        completed_at=ev.completed_at,
        abort_reason=ev.abort_reason,
    )


@router.get("/api/reassignments/history", response_model=list[ReassignmentHistoryOut])
def list_reassignment_history(db: Session = Depends(get_db)):
    rows = db.execute(
        select(ReassignmentHistory).order_by(ReassignmentHistory.reassignment_id.desc()).limit(100)
    ).scalars().all()
    return [
        ReassignmentHistoryOut(
            reassignment_id=r.reassignment_id,
            order_id=r.order_id,
            previous_rider_id=r.previous_rider_id,
            new_rider_id=r.new_rider_id,
            reason=r.reason,
            original_eta=r.original_eta,
            revised_eta=r.revised_eta,
            expected_improvement=r.expected_improvement,
            handover_location=r.handover_location,
            handover_status=r.handover_status,
            reassigned_at=r.reassigned_at,
        )
        for r in rows
    ]


@router.get("/api/decisions", response_model=list[RecoveryDecisionOut])
def list_recovery_decisions(
    order_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(RecoveryDecision).order_by(RecoveryDecision.decision_id.desc())
    if order_id is not None:
        stmt = stmt.where(RecoveryDecision.order_id == order_id)
    rows = db.execute(stmt.limit(150)).scalars().all()
    return [
        RecoveryDecisionOut(
            decision_id=d.decision_id,
            incident_id=d.incident_id,
            order_id=d.order_id,
            decided_at=d.decided_at,
            decision=d.decision,
            original_eta=d.original_eta,
            best_alternative_eta=d.best_alternative_eta,
            expected_improvement_s=d.expected_improvement_s,
            candidates_json=d.candidates_json,
            chosen_rider_id=d.chosen_rider_id,
            reason_text=d.reason_text,
            decision_latency_ms=d.decision_latency_ms,
        )
        for d in rows
    ]


@router.get("/api/analytics/recovery", response_model=RecoveryAnalyticsOut)
def get_recovery_analytics(db: Session = Depends(get_db)):
    incs = db.execute(select(DeliveryIncident)).scalars().all()
    affected = db.execute(select(IncidentAffectedOrder)).scalars().all()
    decs = db.execute(select(RecoveryDecision)).scalars().all()
    reass = db.execute(
        select(ReassignmentHistory).where(ReassignmentHistory.handover_status == "completed")
    ).scalars().all()
    deliveries = db.execute(select(Delivery)).scalars().all()
    riders = db.execute(select(Rider).order_by(Rider.rider_id.asc())).scalars().all()

    open_cnt = sum(1 for i in incs if i.incident_status in ("open", "recovering", "escalated"))
    aff_cnt = len(affected)
    rec_cnt = sum(1 for a in affected if a.impact_status == "recovered")
    now = datetime.now(timezone.utc)
    sla_breaches = sum(
        1
        for d in deliveries
        if (
            (d.delivered_at and _as_utc(d.delivered_at) > _as_utc(d.promised_delivery_at))
            or (
                d.delivery_status not in ("delivered", "failed")
                and d.current_eta
                and _as_utc(d.current_eta) > _as_utc(d.promised_delivery_at)
            )
            or d.delivery_status == "failed"
        )
    )
    det_lats = [i.detection_latency_ms for i in incs]
    dec_lats = [d.decision_latency_ms for d in decs]
    imps = [d.expected_improvement_s for d in decs if d.expected_improvement_s > 0]
    breakdown: dict[str, int] = {}
    for d in decs:
        breakdown[d.decision] = breakdown.get(d.decision, 0) + 1

    return RecoveryAnalyticsOut(
        total_disruptions=len(incs),
        open_incidents=open_cnt,
        orders_affected=aff_cnt,
        orders_recovered=rec_cnt,
        recovery_rate_pct=round(100.0 * rec_cnt / max(1, aff_cnt), 2) if aff_cnt > 0 else 100.0,
        sla_breaches=sla_breaches,
        avg_detection_latency_ms=round(sum(det_lats) / max(1, len(det_lats)), 2) if det_lats else 0.0,
        avg_decision_latency_ms=round(sum(dec_lats) / max(1, len(dec_lats)), 2) if dec_lats else 0.0,
        avg_eta_improvement_s=round(sum(imps) / max(1, len(imps)), 2) if imps else 0.0,
        total_reassignments=len(reass),
        active_deliveries_count=sum(
            1 for d in deliveries if d.delivery_status not in ("delivered", "failed")
        ),
        escalated_count=sum(1 for d in deliveries if d.delivery_status == "escalated"),
        rider_workloads=[
            {
                "rider_id": r.rider_id,
                "name": r.name,
                "store_id": r.home_store_id,
                "active_orders": r.active_order_count,
                "workload_minutes": round(r.workload_minutes, 1),
                "operational_status": r.operational_status,
                "availability_status": r.availability_status,
            }
            for r in riders
        ],
        decision_breakdown=breakdown,
    )


@router.get("/api/network", response_model=NetworkOut)
def get_network(store_id: Optional[int] = Query(default=None), db: Session = Depends(get_db)):
    graph = get_cached_graph(db)
    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
    nodes_out = []
    allowed_nodes: set[int] = set()
    for n in graph.nodes.values():
        if store_id is not None and n.dark_store_id != store_id:
            continue
        allowed_nodes.add(n.node_id)
        nodes_out.append(
            {
                "node_id": n.node_id,
                "dark_store_id": n.dark_store_id,
                "lat": n.lat,
                "lon": n.lon,
                "is_arterial_junction": n.is_arterial_junction,
            }
        )
    segs_out: list[NetworkSegmentOut] = []
    for s in graph.segments.values():
        if store_id is not None and (s.from_node not in allowed_nodes or s.to_node not in allowed_nodes):
            continue
        n1, n2 = graph.nodes[s.from_node], graph.nodes[s.to_node]
        segs_out.append(
            NetworkSegmentOut(
                segment_id=s.segment_id,
                from_node=s.from_node,
                to_node=s.to_node,
                from_lat=n1.lat,
                from_lon=n1.lon,
                to_lat=n2.lat,
                to_lon=n2.lon,
                length_m=s.length_m,
                base_speed_kmph=s.base_speed_kmph,
                road_type=s.road_type,
                road_status=s.road_status,
                traffic_multiplier=s.traffic_multiplier,
                is_blocked=s.is_blocked,
            )
        )
    return NetworkOut(
        stores=[
            {
                "id": st.id,
                "code": st.code,
                "name": st.name,
                "city": st.city,
                "lat": st.latitude,
                "lon": st.longitude,
                "hub_node_id": graph.store_hub_nodes.get(st.id),
            }
            for st in stores
        ],
        nodes=nodes_out,
        segments=segs_out,
        traffic_version=graph.traffic_version,
    )


@router.post("/api/network/segments/{segment_id}/status", response_model=NetworkSegmentOut)
def update_segment_status(
    segment_id: int,
    payload: SegmentStatusRequest,
    db: Session = Depends(get_db),
):
    graph = get_cached_graph(db)
    if segment_id not in graph.segments:
        raise HTTPException(status_code=404, detail=f"Segment {segment_id} not found")
    apply_segment_status(
        graph,
        [segment_id],
        payload.road_status,
        traffic_multiplier=payload.traffic_multiplier,
        db=db,
    )
    ws_manager.broadcast_sync(
        "segment_changed",
        {"segment_ids": [segment_id], "road_status": payload.road_status},
    )
    s = graph.segments[segment_id]
    n1, n2 = graph.nodes[s.from_node], graph.nodes[s.to_node]
    return NetworkSegmentOut(
        segment_id=s.segment_id,
        from_node=s.from_node,
        to_node=s.to_node,
        from_lat=n1.lat,
        from_lon=n1.lon,
        to_lat=n2.lat,
        to_lon=n2.lon,
        length_m=s.length_m,
        base_speed_kmph=s.base_speed_kmph,
        road_type=s.road_type,
        road_status=s.road_status,
        traffic_multiplier=s.traffic_multiplier,
        is_blocked=s.is_blocked,
    )


@router.post("/api/delivery-sim/live/start")
def start_live_sim(payload: LiveSimStartRequest):
    return live_sim_manager.start(
        scenario=payload.scenario, seed=payload.seed, speed_factor=payload.speed_factor
    )


@router.post("/api/delivery-sim/live/pause")
def pause_live_sim():
    return live_sim_manager.pause()


@router.post("/api/delivery-sim/live/stop")
def stop_live_sim():
    return live_sim_manager.stop()


@router.get("/api/delivery-sim/live/state")
def get_live_sim_state():
    return live_sim_manager.state_dict()


@router.post("/api/delivery-sim/scenarios/run")
def run_scenarios_endpoint(payload: ScenarioRunRequest, db: Session = Depends(get_db)):
    return run_and_cache_scenario(
        db,
        scenario=payload.scenario,
        seed=payload.seed,
        modes=payload.modes,
        rescue_delay_minutes=payload.rescue_delay_minutes,
    )


@router.get("/api/delivery-sim/scenarios/latest")
def get_latest_scenarios_endpoint(db: Session = Depends(get_db)):
    return get_latest_scenario_results(db)


@router.websocket("/ws/operations")
async def operations_websocket(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
