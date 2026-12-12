"""Current-traffic ETA calculation and SLA breach risk estimation (zero future leakage)."""

from __future__ import annotations

import math
from typing import Sequence

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig
from app.delivery.roadnet import CityRoadGraph


def norm_cdf(x: float, mu: float = 0.0, sigma: float = 1.0) -> float:
    z = (x - mu) / max(sigma, 1e-6)
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def current_node_on_route(route_nodes: Sequence[int], progress: float) -> int | None:
    if not route_nodes:
        return None
    if len(route_nodes) == 1:
        return int(route_nodes[0])
    clamped = min(1.0, max(0.0, progress))
    idx = min(len(route_nodes) - 1, int(round(clamped * (len(route_nodes) - 1))))
    return int(route_nodes[idx])


def compute_route_eta_s(
    graph: CityRoadGraph,
    route_nodes: Sequence[int],
    progress: float = 0.0,
    remaining_stop_delay_s: float = 0.0,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> float:
    """Compute remaining road ETA (seconds) from current progress under KNOWN traffic only."""
    if not route_nodes:
        return math.inf
    if len(route_nodes) == 1:
        return max(0.0, remaining_stop_delay_s)

    clamped = min(1.0, max(0.0, progress))
    total_edges = len(route_nodes) - 1
    exact_edge_pos = clamped * total_edges
    start_edge_idx = min(total_edges - 1, int(math.floor(exact_edge_pos)))
    frac_remaining_first = 1.0 - (exact_edge_pos - start_edge_idx) if start_edge_idx == int(exact_edge_pos) else 1.0

    eta_s = 0.0
    for edge_i in range(start_edge_idx, total_edges):
        u, v = int(route_nodes[edge_i]), int(route_nodes[edge_i + 1])
        sid = graph.segment_between(u, v)
        if sid is None:
            seg_t = graph.eta(u, v)
        else:
            seg_t = graph.segments[sid].travel_time_s(config.max_rider_speed_kmph)
        if not math.isfinite(seg_t):
            return math.inf
        weight = frac_remaining_first if edge_i == start_edge_idx else 1.0
        eta_s += seg_t * weight

    return eta_s + max(0.0, remaining_stop_delay_s)


def estimate_congestion_factor(graph: CityRoadGraph, route_nodes: Sequence[int]) -> float:
    if not route_nodes or len(route_nodes) < 2:
        return 1.0
    mults: list[float] = []
    for sid in graph.route_segments(route_nodes):
        seg = graph.segments.get(sid)
        if seg is not None:
            mults.append(2.5 if seg.is_blocked else seg.traffic_multiplier)
    return sum(mults) / len(mults) if mults else 1.0


def breach_probability(
    predicted_eta_s: float,
    remaining_to_sla_s: float,
    congestion_factor: float = 1.0,
) -> float:
    """P(actual_delivery_time > remaining_to_sla_s) with congestion-scaled uncertainty."""
    if not math.isfinite(predicted_eta_s):
        return 1.0
    sigma = max(40.0, 0.14 * max(predicted_eta_s, 60.0) * max(1.0, congestion_factor))
    # P(Normal(mu, sigma) > S) = 1 - Phi((S - mu) / sigma) = Phi((mu - S) / sigma)
    return min(1.0, max(0.0, norm_cdf(predicted_eta_s, mu=remaining_to_sla_s, sigma=sigma)))
