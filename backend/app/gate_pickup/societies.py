"""Seeded society world model on top of the shared Feature 04 road network.

Each dark-store zone's road nodes are tiled into square blocks of ``society_block_m``.
Every block is a residential society/colony with per-society attributes:

- ``is_gated``          gated community with a single security gate
- ``has_guard_desk``    guard desk that can accept parcels (only meaningful when gated)
- ``gate_node_id``      road node of the main gate (node closest to the block centroid)
- ``avg_walk_min``      average in-society walk (gate -> tower -> lift -> door) used to scale
                        doorstep handover time
- ``desk_closed``       optional daily closure window (lunch) when the desk cannot accept parcels

Attributes are drawn from a dedicated RNG stream so the same seed always yields the same world.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from app.delivery.roadnet import CityRoadGraph
from app.gate_pickup.config import DEFAULT_GATE_PICKUP_CONFIG, GatePickupConfig


@dataclass(frozen=True)
class Society:
    society_id: str
    dark_store_id: int
    name: str
    is_gated: bool
    has_guard_desk: bool
    gate_node_id: int
    gate_lat: float
    gate_lon: float
    avg_walk_min: float
    desk_closed_from_min: float | None = None
    desk_closed_to_min: float | None = None

    def desk_open_at(self, t_min: float) -> bool:
        if not (self.is_gated and self.has_guard_desk):
            return False
        if self.desk_closed_from_min is None or self.desk_closed_to_min is None:
            return True
        return not (self.desk_closed_from_min <= t_min < self.desk_closed_to_min)

    @property
    def offers_gate_pickup(self) -> bool:
        return self.is_gated and self.has_guard_desk

    def to_dict(self) -> dict:
        return {
            "society_id": self.society_id,
            "dark_store_id": self.dark_store_id,
            "name": self.name,
            "is_gated": self.is_gated,
            "has_guard_desk": self.has_guard_desk,
            "gate_node_id": self.gate_node_id,
            "gate_lat": self.gate_lat,
            "gate_lon": self.gate_lon,
            "avg_walk_min": self.avg_walk_min,
            "desk_closed_from_min": self.desk_closed_from_min,
            "desk_closed_to_min": self.desk_closed_to_min,
        }


@dataclass
class SocietyWorld:
    societies: dict[str, Society]
    node_to_society: dict[int, str]

    def for_node(self, node_id: int) -> Society | None:
        sid = self.node_to_society.get(node_id)
        return self.societies.get(sid) if sid else None


_SOCIETY_NAMES = (
    "Prestige", "Brigade", "Sobha", "Purva", "Godrej", "Mantri", "Salarpuria", "Embassy",
    "Shriram", "Lodha", "Hiranandani", "DLF", "Raheja", "My Home", "Aparna", "Ozone",
)
_SOCIETY_SUFFIX = (
    "Heights", "Gardens", "Residency", "Enclave", "Palms", "Meadows", "Towers", "Greens",
)


def build_society_world(
    graph: CityRoadGraph,
    seed: int,
    config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG,
) -> SocietyWorld:
    """Tile each store zone into societies with deterministic attributes."""
    rng = np.random.default_rng(seed + 606)
    by_store: dict[int, list] = {}
    for node in graph.nodes.values():
        by_store.setdefault(int(node.dark_store_id), []).append(node)

    societies: dict[str, Society] = {}
    node_to_society: dict[int, str] = {}
    block = config.society_block_m

    for store_id in sorted(by_store):
        nodes = sorted(by_store[store_id], key=lambda n: n.node_id)
        lat0 = min(n.lat for n in nodes)
        lon0 = min(n.lon for n in nodes)
        m_per_deg_lat = 111_320.0
        m_per_deg_lon = 111_320.0 * math.cos(math.radians(lat0))

        cells: dict[tuple[int, int], list] = {}
        for n in nodes:
            bx = int(((n.lon - lon0) * m_per_deg_lon) // block)
            by = int(((n.lat - lat0) * m_per_deg_lat) // block)
            cells.setdefault((bx, by), []).append(n)

        for idx, key in enumerate(sorted(cells)):
            members = cells[key]
            c_lat = sum(n.lat for n in members) / len(members)
            c_lon = sum(n.lon for n in members) / len(members)
            gate = min(members, key=lambda n: ((n.lat - c_lat) ** 2 + (n.lon - c_lon) ** 2, n.node_id))

            is_gated = bool(rng.random() < config.gated_society_prob)
            has_desk = bool(is_gated and rng.random() < config.guard_desk_prob)
            closed = bool(has_desk and rng.random() < config.desk_closure_prob)
            walk = float(
                np.clip(rng.lognormal(math.log(config.in_society_walk_median_min), 0.35), 0.8, 5.0)
            )
            sid = f"S{store_id}-{key[0]:02d}{key[1]:02d}"
            name = (
                f"{_SOCIETY_NAMES[(store_id * 7 + idx) % len(_SOCIETY_NAMES)]} "
                f"{_SOCIETY_SUFFIX[(idx * 3 + store_id) % len(_SOCIETY_SUFFIX)]} {idx + 1}"
            )
            societies[sid] = Society(
                society_id=sid,
                dark_store_id=store_id,
                name=name,
                is_gated=is_gated,
                has_guard_desk=has_desk,
                gate_node_id=int(gate.node_id),
                gate_lat=float(gate.lat),
                gate_lon=float(gate.lon),
                avg_walk_min=round(walk, 2),
                desk_closed_from_min=config.desk_closure_window[0] if closed else None,
                desk_closed_to_min=config.desk_closure_window[1] if closed else None,
            )
            for n in members:
                node_to_society[int(n.node_id)] = sid

    return SocietyWorld(societies=societies, node_to_society=node_to_society)
