"""Disruption detection and deduplication (traffic, closure, breakdown, shortage)."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig
from app.delivery.eta import breach_probability, compute_route_eta_s, estimate_congestion_factor
from app.delivery.models import (
    Delivery,
    DeliveryIncident,
    IncidentAffectedOrder,
    Rider,
)
from app.delivery.roadnet import CityRoadGraph


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def build_dedupe_key(
    incident_type: str,
    target_key: str,
    occurred_at: datetime,
    bucket_s: int = DEFAULT_CONFIG.incident_dedupe_bucket_s,
) -> str:
    ts = int(_as_utc(occurred_at).timestamp())
    bucket = ts // max(1, bucket_s)
    return f"{incident_type}:{target_key}:{bucket}"


def _severity_from_impact(num_orders: int, max_lateness_s: float, incident_type: str) -> str:
    if incident_type in ("breakdown", "road_closure") and num_orders >= 2:
        return "critical"
    if not math.isfinite(max_lateness_s) or max_lateness_s >= 300.0 or num_orders >= 5:
        return "critical"
    if max_lateness_s >= 150.0 or num_orders >= 2 or incident_type == "breakdown":
        return "high"
    if max_lateness_s >= 60.0 or num_orders == 1:
        return "medium"
    return "low"


def create_or_get_incident(
    db: Session,
    *,
    incident_type: str,
    target_key: str,
    affected_deliveries: list[Delivery],
    severity: str,
    occurred_at: datetime,
    detected_at: datetime | None = None,
    rider_id: int | None = None,
    segment_ids: list[int] | None = None,
    location: dict | None = None,
    trigger_source: str = "event_bus",
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[DeliveryIncident, bool]:
    """Create a deduplicated incident row and link affected orders."""
    occ = _as_utc(occurred_at)
    det = _as_utc(detected_at or occ)
    dkey = build_dedupe_key(incident_type, target_key, occ, bucket_s=config.incident_dedupe_bucket_s)

    existing = db.execute(
        select(DeliveryIncident).where(DeliveryIncident.dedupe_key == dkey)
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False

    latency_ms = max(0.0, (det - occ).total_seconds() * 1000.0)
    inc = DeliveryIncident(
        dedupe_key=dkey,
        incident_type=incident_type,
        severity=severity,
        rider_id=rider_id,
        segment_ids=segment_ids or [],
        location=location or {},
        trigger_source=trigger_source,
        detection_latency_ms=round(latency_ms, 3),
        detected_at=det,
        occurred_at=occ,
        incident_status="open",
    )
    db.add(inc)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.execute(
            select(DeliveryIncident).where(DeliveryIncident.dedupe_key == dkey)
        ).scalar_one()
        return existing, False

    for d in affected_deliveries:
        db.add(
            IncidentAffectedOrder(
                incident_id=inc.incident_id,
                order_id=d.order_id,
                delivery_id=d.delivery_id,
                impact_status="pending",
            )
        )
    db.commit()
    db.refresh(inc)
    return inc, True


def should_trigger_heavy_traffic(
    predicted_eta_s: float,
    remaining_to_sla_s: float,
    original_remaining_s: float,
    congestion_factor: float = 1.0,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[bool, float, float]:
    """Return (triggered, lateness_s, breach_prob).

    Ignores routine mild/moderate background traffic (congestion_factor < 1.45)
    so non-disrupted peak hours do not false-trigger incident handovers.
    """
    if not math.isfinite(predicted_eta_s):
        return True, math.inf, 1.0
    lateness_s = predicted_eta_s - remaining_to_sla_s
    delay_vs_orig_s = predicted_eta_s - original_remaining_s
    p_breach = breach_probability(predicted_eta_s, remaining_to_sla_s, congestion_factor)
    triggered = (
        congestion_factor >= 1.45
        and (lateness_s >= config.lateness_trigger_s or p_breach >= config.breach_prob_trigger)
        and delay_vs_orig_s >= 30.0
    )
    return triggered, lateness_s, p_breach


def detect_heavy_traffic_db(
    db: Session,
    graph: CityRoadGraph,
    segment_ids: list[int],
    now: datetime,
    trigger_source: str = "event_bus",
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[DeliveryIncident | None, bool]:
    """Detect heavy traffic incident across active deliveries traversing segment_ids."""
    now_utc = _as_utc(now)
    seg_set = set(segment_ids)
    active = db.execute(
        select(Delivery).where(
            Delivery.delivery_status.in_(("assigned", "en_route", "at_handover"))
        )
    ).scalars().all()

    impacted: list[Delivery] = []
    max_lateness = 0.0
    for d in active:
        route = d.current_route or []
        route_segs = set(graph.route_segments(route))
        if seg_set and not (route_segs & seg_set):
            continue
        eta_s = compute_route_eta_s(graph, route, progress=d.progress, config=config)
        rem_sla_s = (_as_utc(d.promised_delivery_at) - now_utc).total_seconds()
        orig_rem_s = (
            (_as_utc(d.original_eta) - now_utc).total_seconds()
            if d.original_eta is not None
            else rem_sla_s
        )
        cong = estimate_congestion_factor(graph, route)
        triggered, lateness_s, _ = should_trigger_heavy_traffic(
            eta_s, rem_sla_s, orig_rem_s, cong, config=config
        )
        if triggered:
            impacted.append(d)
            max_lateness = max(max_lateness, lateness_s)

    if not impacted:
        return None, False

    first_seg = graph.segments.get(segment_ids[0]) if segment_ids else None
    loc = {}
    if first_seg and first_seg.from_node in graph.nodes:
        n = graph.nodes[first_seg.from_node]
        loc = {"lat": n.lat, "lon": n.lon, "node_id": n.node_id}

    target_key = ",".join(str(s) for s in sorted(segment_ids)[:6])
    severity = _severity_from_impact(len(impacted), max_lateness, "heavy_traffic")
    return create_or_get_incident(
        db,
        incident_type="heavy_traffic",
        target_key=target_key or "network",
        affected_deliveries=impacted,
        severity=severity,
        occurred_at=now_utc,
        segment_ids=segment_ids,
        location=loc,
        trigger_source=trigger_source,
        config=config,
    )


def detect_road_closure_db(
    db: Session,
    graph: CityRoadGraph,
    segment_ids: list[int],
    now: datetime,
    incident_type: str = "road_closure",
    trigger_source: str = "event_bus",
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[DeliveryIncident | None, bool]:
    now_utc = _as_utc(now)
    seg_set = set(segment_ids)
    active = db.execute(
        select(Delivery).where(Delivery.delivery_status.in_(("assigned", "en_route")))
    ).scalars().all()

    impacted = [
        d for d in active if set(graph.route_segments(d.current_route or [])) & seg_set
    ]
    if not impacted:
        return None, False

    loc = {}
    if segment_ids and segment_ids[0] in graph.segments:
        n = graph.nodes[graph.segments[segment_ids[0]].from_node]
        loc = {"lat": n.lat, "lon": n.lon, "node_id": n.node_id}

    target_key = ",".join(str(s) for s in sorted(segment_ids)[:6])
    severity = _severity_from_impact(len(impacted), math.inf, incident_type)
    return create_or_get_incident(
        db,
        incident_type=incident_type,
        target_key=target_key,
        affected_deliveries=impacted,
        severity=severity,
        occurred_at=now_utc,
        segment_ids=segment_ids,
        location=loc,
        trigger_source=trigger_source,
        config=config,
    )


def detect_rider_disruption_db(
    db: Session,
    rider_id: int,
    now: datetime,
    incident_type: str = "breakdown",
    trigger_source: str = "event_bus",
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[DeliveryIncident, bool]:
    """Mark rider broken/unavailable, freeze location, and capture orders in custody."""
    now_utc = _as_utc(now)
    rider = db.get(Rider, rider_id)
    if rider is None:
        raise ValueError(f"Rider {rider_id} not found")

    if incident_type == "breakdown":
        rider.operational_status = "breakdown"
        rider.availability_status = "unavailable"
    else:
        rider.availability_status = "unavailable"
    rider.updated_at = now_utc

    in_custody = db.execute(
        select(Delivery).where(
            Delivery.custody_rider_id == rider_id,
            Delivery.delivery_status.in_(("assigned", "en_route", "at_handover")),
        )
    ).scalars().all()

    loc = {"lat": rider.current_lat, "lon": rider.current_lon, "node_id": rider.current_node_id}
    severity = _severity_from_impact(len(in_custody), 300.0, incident_type)
    return create_or_get_incident(
        db,
        incident_type=incident_type,
        target_key=f"rider:{rider_id}",
        affected_deliveries=list(in_custody),
        severity=severity,
        occurred_at=now_utc,
        rider_id=rider_id,
        location=loc,
        trigger_source=trigger_source,
        config=config,
    )
