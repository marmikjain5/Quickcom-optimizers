"""Offline synthetic city-zone road network, speed capping, and cached Dijkstra routing."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import networkx as nx
import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig, TRAFFIC_MULTIPLIERS
from app.delivery.models import CustomerLocation, RoadNode, RoadSegment
from app.models.core import Customer, DarkStore


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


@dataclass
class NodeInfo:
    node_id: int
    dark_store_id: int | None
    zone_code: str
    lat: float
    lon: float
    is_arterial_junction: bool = False


@dataclass
class SegmentState:
    segment_id: int
    from_node: int
    to_node: int
    length_m: float
    base_speed_kmph: float
    road_type: str = "local"
    road_status: str = "normal"
    traffic_multiplier: float = 1.0
    is_blocked: bool = False

    def travel_time_s(self, speed_cap_kmph: float) -> float:
        if self.is_blocked or self.road_status == "blocked":
            return math.inf
        eff_speed_kmph = min(self.base_speed_kmph, speed_cap_kmph)
        speed_mps = max(0.5, eff_speed_kmph * 1000.0 / 3600.0)
        return (self.length_m / speed_mps) * max(1.0, self.traffic_multiplier)


class CityRoadGraph:
    """In-memory road network with traffic-versioned shortest-path tree caching."""

    def __init__(
        self,
        nodes: dict[int, NodeInfo],
        segments: dict[int, SegmentState],
        store_hub_nodes: dict[int, int] | None = None,
        config: DeliveryConfig = DEFAULT_CONFIG,
    ) -> None:
        self.nodes = nodes
        self.segments = segments
        self.config = config
        self.store_hub_nodes = store_hub_nodes or {}
        self.traffic_version: int = 1
        self._pair_to_seg: dict[tuple[int, int], int] = {}
        self._graph = nx.Graph()
        self._tree_cache: dict[int, tuple[dict[int, float], dict[int, list[int]]]] = {}
        self._rev_dist_cache: dict[int, dict[int, float]] = {}
        self._rebuild_graph()

    def _rebuild_graph(self) -> None:
        self._graph.clear()
        self._pair_to_seg.clear()
        for nid, n in self.nodes.items():
            self._graph.add_node(nid, lat=n.lat, lon=n.lon, dark_store_id=n.dark_store_id)
        for seg in self.segments.values():
            self._pair_to_seg[(seg.from_node, seg.to_node)] = seg.segment_id
            self._pair_to_seg[(seg.to_node, seg.from_node)] = seg.segment_id
            w = seg.travel_time_s(self.config.max_rider_speed_kmph)
            if math.isfinite(w):
                self._graph.add_edge(
                    seg.from_node,
                    seg.to_node,
                    segment_id=seg.segment_id,
                    weight=w,
                    length_m=seg.length_m,
                )
        self._tree_cache.clear()
        self._rev_dist_cache.clear()

    def bump_traffic_version(self) -> int:
        self.traffic_version += 1
        self._tree_cache.clear()
        self._rev_dist_cache.clear()
        return self.traffic_version

    def update_segment(
        self,
        segment_id: int,
        *,
        road_status: str | None = None,
        traffic_multiplier: float | None = None,
        is_blocked: bool | None = None,
    ) -> SegmentState:
        seg = self.segments[segment_id]
        if road_status is not None:
            seg.road_status = road_status
            if road_status == "blocked":
                seg.is_blocked = True
            elif is_blocked is None:
                seg.is_blocked = False
            if traffic_multiplier is None and road_status in TRAFFIC_MULTIPLIERS:
                seg.traffic_multiplier = TRAFFIC_MULTIPLIERS[road_status]
        if traffic_multiplier is not None:
            seg.traffic_multiplier = max(1.0, float(traffic_multiplier))
        if is_blocked is not None:
            seg.is_blocked = bool(is_blocked)
            if seg.is_blocked:
                seg.road_status = "blocked"
            elif seg.road_status == "blocked":
                seg.road_status = "normal"
                if traffic_multiplier is None:
                    seg.traffic_multiplier = 1.0

        w = seg.travel_time_s(self.config.max_rider_speed_kmph)
        if math.isfinite(w):
            self._graph.add_edge(
                seg.from_node,
                seg.to_node,
                segment_id=seg.segment_id,
                weight=w,
                length_m=seg.length_m,
            )
        elif self._graph.has_edge(seg.from_node, seg.to_node):
            self._graph.remove_edge(seg.from_node, seg.to_node)
        self.bump_traffic_version()
        return seg

    def reset_all_traffic(self) -> None:
        for seg in self.segments.values():
            seg.road_status = "normal"
            seg.traffic_multiplier = 1.0
            seg.is_blocked = False
        self._rebuild_graph()
        self.traffic_version += 1

    def clone(self) -> "CityRoadGraph":
        nodes_copy = {
            nid: NodeInfo(
                node_id=n.node_id,
                dark_store_id=n.dark_store_id,
                zone_code=n.zone_code,
                lat=n.lat,
                lon=n.lon,
                is_arterial_junction=n.is_arterial_junction,
            )
            for nid, n in self.nodes.items()
        }
        segs_copy = {
            sid: SegmentState(
                segment_id=s.segment_id,
                from_node=s.from_node,
                to_node=s.to_node,
                length_m=s.length_m,
                base_speed_kmph=s.base_speed_kmph,
                road_type=s.road_type,
                road_status=s.road_status,
                traffic_multiplier=s.traffic_multiplier,
                is_blocked=s.is_blocked,
            )
            for sid, s in self.segments.items()
        }
        return CityRoadGraph(nodes_copy, segs_copy, dict(self.store_hub_nodes), self.config)

    def _get_source_tree(self, source_node: int) -> tuple[dict[int, float], dict[int, list[int]]]:
        cached = self._tree_cache.get(source_node)
        if cached is not None:
            return cached
        if source_node not in self._graph:
            return {}, {}
        dists, paths = nx.single_source_dijkstra(self._graph, source_node, weight="weight")
        if len(self._tree_cache) > 512:
            self._tree_cache.clear()
        self._tree_cache[source_node] = (dists, paths)
        return dists, paths

    def eta(self, from_node: int, to_node: int, t: float | None = None) -> float:
        """Shortest-path road travel time in seconds under current known traffic."""
        if from_node == to_node:
            return 0.0
        dists, _ = self._get_source_tree(from_node)
        return float(dists.get(to_node, math.inf))

    def route(
        self, from_node: int, to_node: int, t: float | None = None
    ) -> tuple[list[int], float, float]:
        """Return (node_path, travel_time_s, length_m). Returns ([], inf, inf) if unreachable."""
        if from_node == to_node:
            return [from_node], 0.0, 0.0
        dists, paths = self._get_source_tree(from_node)
        if to_node not in dists:
            return [], math.inf, math.inf
        path = paths[to_node]
        length_m = 0.0
        for u, v in zip(path[:-1], path[1:]):
            seg_id = self._pair_to_seg.get((u, v))
            if seg_id is not None:
                length_m += self.segments[seg_id].length_m
        return list(path), float(dists[to_node]), length_m

    def multi_source_eta(
        self, candidates: Sequence[int], target: int, t: float | None = None
    ) -> dict[int, float]:
        """Exact shortest-path ETAs (seconds) from each candidate node to target."""
        if target not in self._graph:
            return {c: math.inf for c in candidates}
        dists = self._rev_dist_cache.get(target)
        if dists is None:
            dists = nx.single_source_dijkstra_path_length(self._graph, target, weight="weight")
            if len(self._rev_dist_cache) > 512:
                self._rev_dist_cache.clear()
            self._rev_dist_cache[target] = dists
        return {c: float(dists.get(c, math.inf)) for c in candidates}

    def route_segments(self, path: Sequence[int]) -> list[int]:
        seg_ids: list[int] = []
        for u, v in zip(path[:-1], path[1:]):
            sid = self._pair_to_seg.get((u, v))
            if sid is not None:
                seg_ids.append(sid)
        return seg_ids

    def segment_between(self, u: int, v: int) -> int | None:
        return self._pair_to_seg.get((u, v))

    def node_coords(self, node_id: int) -> tuple[float, float]:
        n = self.nodes[node_id]
        return n.lat, n.lon

    def nearest_node(
        self, lat: float, lon: float, dark_store_id: int | None = None
    ) -> int:
        best_id = -1
        best_d = math.inf
        for nid, n in self.nodes.items():
            if dark_store_id is not None and n.dark_store_id != dark_store_id:
                continue
            d = (n.lat - lat) ** 2 + (n.lon - lon) ** 2
            if d < best_d:
                best_d = d
                best_id = nid
        if best_id == -1 and dark_store_id is not None:
            return self.nearest_node(lat, lon, dark_store_id=None)
        return best_id

    def shortlist_nodes(
        self,
        node_ids: Sequence[int],
        target_node: int,
        k: int = 8,
    ) -> list[int]:
        if target_node not in self.nodes:
            return []
        t_lat, t_lon = self.nodes[target_node].lat, self.nodes[target_node].lon
        scored = [
            ((self.nodes[nid].lat - t_lat) ** 2 + (self.nodes[nid].lon - t_lon) ** 2, nid)
            for nid in set(node_ids)
            if nid in self.nodes
        ]
        scored.sort(key=lambda x: x[0])
        return [nid for _, nid in scored[:k]]


def build_and_seed_road_network(
    db: Session,
    seed: int = 42,
    config: DeliveryConfig = DEFAULT_CONFIG,
    reset: bool = False,
) -> CityRoadGraph:
    """Create deterministic perturbed street grids per dark store + customer locations."""
    existing_nodes = db.execute(select(RoadNode.node_id).limit(1)).scalar_one_or_none()
    if existing_nodes is not None and not reset:
        return load_road_graph_from_db(db, config=config)

    if reset:
        db.execute(delete(CustomerLocation))
        db.execute(delete(RoadSegment))
        db.execute(delete(RoadNode))
        db.flush()

    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
    if not stores:
        raise RuntimeError("No dark_stores found. Seed Feature 02 core data first.")

    rng = np.random.default_rng(seed + 404)
    rows, cols = config.grid_rows, config.grid_cols
    spacing_m = config.grid_spacing_m
    arterial_rows = {3, 7, 11}
    arterial_cols = {4, 8, 12}

    node_rows: list[RoadNode] = []
    zone_grid_refs: dict[int, list[list[RoadNode]]] = {}
    store_by_id = {s.id: s for s in stores}

    for store in stores:
        lat_per_m = 1.0 / 111_320.0
        lon_per_m = 1.0 / (111_320.0 * max(0.3, math.cos(math.radians(store.latitude))))
        grid: list[list[RoadNode]] = []
        center_r, center_c = rows // 2, cols // 2
        for r in range(rows):
            row_nodes: list[RoadNode] = []
            for c in range(cols):
                is_hub = r == center_r and c == center_c
                jitter_r = 0.0 if is_hub else float(rng.uniform(-0.18, 0.18))
                jitter_c = 0.0 if is_hub else float(rng.uniform(-0.18, 0.18))
                dy_m = (r - center_r + jitter_r) * spacing_m
                dx_m = (c - center_c + jitter_c) * spacing_m
                lat = store.latitude + dy_m * lat_per_m
                lon = store.longitude + dx_m * lon_per_m
                is_art = (r in arterial_rows) or (c in arterial_cols)
                rn = RoadNode(
                    dark_store_id=store.id,
                    zone_code=store.code,
                    lat=round(lat, 6),
                    lon=round(lon, 6),
                    is_arterial_junction=is_art,
                )
                db.add(rn)
                node_rows.append(rn)
                row_nodes.append(rn)
            grid.append(row_nodes)
        zone_grid_refs[store.id] = grid

    db.flush()  # Populate node_id PKs

    seg_rows: list[RoadSegment] = []

    def _add_seg(n1: RoadNode, n2: RoadNode, road_type: str, base_speed: float) -> None:
        dist_m = max(40.0, haversine_m(n1.lat, n1.lon, n2.lat, n2.lon))
        seg = RoadSegment(
            from_node=n1.node_id,
            to_node=n2.node_id,
            length_m=round(dist_m, 2),
            base_speed_kmph=base_speed,
            road_type=road_type,
            road_status="normal",
            traffic_multiplier=1.0,
            is_blocked=False,
        )
        db.add(seg)
        seg_rows.append(seg)

    for store in stores:
        grid = zone_grid_refs[store.id]
        for r in range(rows):
            for c in range(cols):
                cur = grid[r][c]
                if c + 1 < cols:
                    is_art = r in arterial_rows
                    _add_seg(
                        cur,
                        grid[r][c + 1],
                        "arterial" if is_art else "local",
                        config.arterial_speed_kmph if is_art else config.local_speed_kmph,
                    )
                if r + 1 < rows:
                    is_art = c in arterial_cols
                    _add_seg(
                        cur,
                        grid[r + 1][c],
                        "arterial" if is_art else "local",
                        config.arterial_speed_kmph if is_art else config.local_speed_kmph,
                    )
                # Diagonal shortcuts at select arterial intersections for realistic route diversity
                if r in arterial_rows and c in arterial_cols and r + 1 < rows and c + 1 < cols:
                    _add_seg(cur, grid[r + 1][c + 1], "arterial", config.arterial_speed_kmph)

    # Connect stores in the same metropolitan area (e.g. BLR-KOR <-> BLR-IND) via arterial bridges
    for i in range(len(stores)):
        for j in range(i + 1, len(stores)):
            s1, s2 = stores[i], stores[j]
            if haversine_m(s1.latitude, s1.longitude, s2.latitude, s2.longitude) <= 15_000.0:
                g1, g2 = zone_grid_refs[s1.id], zone_grid_refs[s2.id]
                _add_seg(g1[7][-1], g2[7][0], "arterial", config.arterial_speed_kmph)
                _add_seg(g1[3][-1], g2[3][0], "arterial", config.arterial_speed_kmph)
                _add_seg(g1[11][-1], g2[11][0], "arterial", config.arterial_speed_kmph)

    db.flush()

    # Deterministic customer locations snapped to zone road nodes
    customers = db.execute(select(Customer).order_by(Customer.id.asc())).scalars().all()
    for cust in customers:
        grid = zone_grid_refs.get(cust.primary_dark_store_id)
        if grid is None:
            store_id = stores[0].id
            grid = zone_grid_refs[store_id]
        else:
            store_id = cust.primary_dark_store_id
        # Avoid central hub (store itself) so deliveries traverse actual segments
        while True:
            rr = int(rng.integers(0, rows))
            cc = int(rng.integers(0, cols))
            if not (rr == rows // 2 and cc == cols // 2):
                break
        node = grid[rr][cc]
        db.add(
            CustomerLocation(
                customer_id=cust.id,
                dark_store_id=store_id,
                lat=node.lat,
                lon=node.lon,
                node_id=node.node_id,
            )
        )

    db.commit()
    return load_road_graph_from_db(db, config=config)


def load_road_graph_from_db(
    db: Session,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> CityRoadGraph:
    node_objs = db.execute(select(RoadNode).order_by(RoadNode.node_id.asc())).scalars().all()
    seg_objs = db.execute(select(RoadSegment).order_by(RoadSegment.segment_id.asc())).scalars().all()
    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()

    nodes = {
        n.node_id: NodeInfo(
            node_id=n.node_id,
            dark_store_id=n.dark_store_id,
            zone_code=n.zone_code,
            lat=n.lat,
            lon=n.lon,
            is_arterial_junction=n.is_arterial_junction,
        )
        for n in node_objs
    }
    segments = {
        s.segment_id: SegmentState(
            segment_id=s.segment_id,
            from_node=s.from_node,
            to_node=s.to_node,
            length_m=s.length_m,
            base_speed_kmph=s.base_speed_kmph,
            road_type=s.road_type,
            road_status=s.road_status,
            traffic_multiplier=s.traffic_multiplier,
            is_blocked=s.is_blocked,
        )
        for s in seg_objs
    }

    graph = CityRoadGraph(nodes, segments, config=config)
    for st in stores:
        graph.store_hub_nodes[st.id] = graph.nearest_node(
            st.latitude, st.longitude, dark_store_id=st.id
        )
    return graph
