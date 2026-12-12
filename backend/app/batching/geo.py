from __future__ import annotations

import math
import re
from typing import Optional, Sequence

EARTH_RADIUS_METERS = 6_371_000.0


def haversine_distance_meters(
    lat1: float, lng1: float, lat2: float, lng2: float
) -> int:
    """Great-circle distance in meters using the Haversine formula."""
    d_lat = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    r_lat1 = math.radians(lat1)
    r_lat2 = math.radians(lat2)

    sin_lat = math.sin(d_lat / 2.0)
    sin_lng = math.sin(d_lng / 2.0)
    h = sin_lat * sin_lat + math.cos(r_lat1) * math.cos(r_lat2) * sin_lng * sin_lng
    c = 2.0 * math.atan2(math.sqrt(h), math.sqrt(max(0.0, 1.0 - h)))
    return int(round(EARTH_RADIUS_METERS * c))


def compute_centroid(points: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """Geographic centroid for a sequence of (lat, lng) points."""
    if not points:
        return (0.0, 0.0)
    lat = sum(p[0] for p in points) / len(points)
    lng = sum(p[1] for p in points) / len(points)
    return (lat, lng)


def normalize_society_key(society: Optional[str]) -> Optional[str]:
    """Normalize a society name across casing and punctuation."""
    if not society:
        return None
    cleaned = re.sub(r"[^a-z0-9]+", " ", society.lower()).strip()
    return cleaned or None
