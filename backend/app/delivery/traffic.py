"""Traffic state management and time-of-day background congestion model."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
from sqlalchemy.orm import Session

from app.delivery.config import TRAFFIC_MULTIPLIERS
from app.delivery.models import RoadSegment
from app.delivery.roadnet import CityRoadGraph


def time_of_day_peak_factor(minute_of_day: float) -> float:
    """Return baseline background congestion multiplier for minute of day [0..1440]."""
    m = minute_of_day % 1440.0
    # Morning peak 08:30-10:30 (510-630)
    if 510.0 <= m <= 630.0:
        return 1.25
    # Lunch peak 12:30-14:00 (750-840)
    if 750.0 <= m <= 840.0:
        return 1.18
    # Evening peak 18:00-21:00 (1080-1260)
    if 1080.0 <= m <= 1260.0:
        return 1.35
    return 1.0


def apply_segment_status(
    graph: CityRoadGraph,
    segment_ids: list[int],
    road_status: str,
    traffic_multiplier: float | None = None,
    db: Session | None = None,
) -> list[int]:
    """Update segment traffic status in memory (and DB when provided)."""
    is_blocked = road_status == "blocked"
    mult = (
        1.0
        if is_blocked
        else float(
            traffic_multiplier
            if traffic_multiplier is not None
            else TRAFFIC_MULTIPLIERS.get(road_status, 1.0)
        )
    )
    updated: list[int] = []
    for sid in segment_ids:
        if sid not in graph.segments:
            continue
        graph.update_segment(
            sid,
            road_status=road_status,
            traffic_multiplier=mult,
            is_blocked=is_blocked,
        )
        updated.append(sid)

    if db is not None and updated:
        now = datetime.now(timezone.utc)
        rows = db.query(RoadSegment).filter(RoadSegment.segment_id.in_(updated)).all()
        for r in rows:
            r.road_status = road_status
            r.traffic_multiplier = mult
            r.is_blocked = is_blocked
            r.updated_at = now
        db.commit()
    return updated


def apply_background_congestion(
    graph: CityRoadGraph,
    minute_of_day: float,
    rng: np.random.Generator,
    disrupted_segments: set[int] | None = None,
) -> None:
    """Apply reproducible time-of-day background traffic without touching disrupted segments."""
    disrupted = disrupted_segments or set()
    peak = time_of_day_peak_factor(minute_of_day)
    changed = False
    for sid, seg in graph.segments.items():
        if sid in disrupted or seg.is_blocked:
            continue
        if seg.road_type == "arterial":
            jitter = float(rng.uniform(0.95, 1.12)) if peak > 1.0 else 1.0
            new_mult = max(1.0, round(peak * jitter, 3))
            status = "moderate" if new_mult >= 1.25 else "normal"
        else:
            new_mult = max(1.0, round(1.0 + (peak - 1.0) * 0.4, 3))
            status = "normal"
        if abs(seg.traffic_multiplier - new_mult) > 0.05 or seg.road_status != status:
            seg.traffic_multiplier = new_mult
            seg.road_status = status
            changed = True
    if changed:
        graph._rebuild_graph()
        graph.traffic_version += 1
