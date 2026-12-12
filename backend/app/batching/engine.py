from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Callable, Optional

from app.batching.geo import (
    compute_centroid,
    haversine_distance_meters,
    normalize_society_key,
)
from app.batching.schemas import (
    Batch,
    BatchingConfig,
    BatchingMetrics,
    BatchStop,
    BatchStrategy,
    DarkStore,
    Order,
)


def _format_order_label(order: Order) -> str:
    addr = order.address
    if addr.society:
        parts = [addr.society]
        if addr.block:
            parts.append(f"Blk {addr.block}")
        if addr.floor:
            parts.append(f"Fl {addr.floor}")
        if addr.flat:
            parts.append(f"Flat {addr.flat}")
        return " · ".join(parts)
    return f"{addr.raw[:45]}..." if len(addr.raw) > 48 else addr.raw


def _parse_floor_number(floor: Optional[str]) -> int:
    if not floor:
        return 10**9
    digits = re.sub(r"\D", "", floor)
    return int(digits) if digits else 10**9


def build_optimized_stops(
    orders: list[Order], dark_store: DarkStore, config: BatchingConfig
) -> tuple[list[BatchStop], int, float]:
    """Order stops via Nearest-Neighbor from dark store with gate-pickup collapsing."""
    gate_groups: dict[str, list[Order]] = defaultdict(list)
    doorstep_orders: list[Order] = []

    for order in orders:
        soc_key = normalize_society_key(order.address.society)
        if order.deliveryOption == "GATE_PICKUP" and soc_key:
            gate_groups[soc_key].append(order)
        else:
            doorstep_orders.append(order)

    pending_stops: list[dict] = []

    for group in gate_groups.values():
        c_lat, c_lng = compute_centroid([(o.address.lat, o.address.lng) for o in group])
        soc_name = group[0].address.society or "Society"
        noun = "order" if len(group) == 1 else "orders"
        pending_stops.append(
            {
                "type": "SOCIETY_GATE",
                "society": soc_name,
                "block": "GATE",
                "floor": "0",
                "label": f"{soc_name} · Security Gate ({len(group)} {noun})",
                "lat": c_lat,
                "lng": c_lng,
                "orderIds": [o.id for o in group],
            }
        )

    for order in doorstep_orders:
        pending_stops.append(
            {
                "type": "DOORSTEP",
                "society": order.address.society,
                "block": order.address.block,
                "floor": order.address.floor,
                "label": _format_order_label(order),
                "lat": order.address.lat,
                "lng": order.address.lng,
                "orderIds": [order.id],
            }
        )

    ordered: list[BatchStop] = []
    remaining = list(pending_stops)
    cur_lat, cur_lng = dark_store.lat, dark_store.lng
    cumulative_dist = 0
    cumulative_min = 0.0
    meters_per_min = (config.averageSpeedKmh * 1000.0) / 60.0

    while remaining:
        def sort_key(stop: dict) -> tuple:
            dist = haversine_distance_meters(cur_lat, cur_lng, stop["lat"], stop["lng"])
            return (dist, stop["lat"], stop["lng"])

        remaining.sort(key=sort_key)

        # Intra-society tie-breaking within 120m: gate -> block -> floor
        first = remaining[0]
        first_dist = haversine_distance_meters(cur_lat, cur_lng, first["lat"], first["lng"])
        first_soc = normalize_society_key(first.get("society"))
        if first_soc:
            close_same_soc = [
                s
                for s in remaining
                if normalize_society_key(s.get("society")) == first_soc
                and abs(haversine_distance_meters(cur_lat, cur_lng, s["lat"], s["lng"]) - first_dist)
                <= 120
            ]
            if len(close_same_soc) > 1:
                close_same_soc.sort(
                    key=lambda s: (
                        0 if s["type"] == "SOCIETY_GATE" else 1,
                        s.get("block") or "",
                        _parse_floor_number(s.get("floor")),
                    )
                )
                nxt = close_same_soc[0]
                remaining.remove(nxt)
            else:
                nxt = remaining.pop(0)
        else:
            nxt = remaining.pop(0)

        dist_from_prev = haversine_distance_meters(cur_lat, cur_lng, nxt["lat"], nxt["lng"])
        travel_min = dist_from_prev / meters_per_min
        service_min = (
            config.gateStopServiceTimeMin
            if nxt["type"] == "SOCIETY_GATE"
            else config.stopServiceTimeMin
        )
        cumulative_dist += dist_from_prev
        cumulative_min += travel_min + service_min

        ordered.append(
            BatchStop(
                sequence=len(ordered) + 1,
                type=nxt["type"],
                society=nxt.get("society"),
                label=nxt["label"],
                lat=nxt["lat"],
                lng=nxt["lng"],
                orderIds=nxt["orderIds"],
                handoffStatus="PENDING",
                distanceFromPrevMeters=dist_from_prev,
                estimatedArrivalMin=round(cumulative_min, 1),
            )
        )
        cur_lat, cur_lng = nxt["lat"], nxt["lng"]

    # Return leg back to dark store for fair round-trip comparison
    return_leg = haversine_distance_meters(cur_lat, cur_lng, dark_store.lat, dark_store.lng)
    cumulative_dist += return_leg
    cumulative_min += return_leg / meters_per_min

    return ordered, cumulative_dist, round(cumulative_min, 1)


def compute_individual_round_trip_meters(orders: list[Order], dark_store: DarkStore) -> int:
    total = 0
    for order in orders:
        one_way = haversine_distance_meters(
            dark_store.lat, dark_store.lng, order.address.lat, order.address.lng
        )
        total += one_way * 2
    return total


def _pack_capacity_chunks(orders: list[Order], config: BatchingConfig) -> list[list[Order]]:
    sorted_orders = sorted(orders, key=lambda o: o.createdAt)
    chunks: list[list[Order]] = []
    current: list[Order] = []
    current_weight = 0.0

    for order in sorted_orders:
        exceeds_count = len(current) >= config.maxOrdersPerBatch
        exceeds_weight = current and (current_weight + order.totalWeightKg > config.maxWeightKg)
        if exceeds_count or exceeds_weight:
            chunks.append(current)
            current = [order]
            current_weight = order.totalWeightKg
        else:
            current.append(order)
            current_weight += order.totalWeightKg

    if current:
        chunks.append(current)
    return chunks


def build_batch_entity(
    batch_id: str,
    orders: list[Order],
    dark_store: DarkStore,
    strategy: BatchStrategy,
    config: BatchingConfig,
    now_iso: Optional[str] = None,
) -> Batch:
    ts = now_iso or datetime.now(timezone.utc).isoformat()
    stops, total_dist, est_duration = build_optimized_stops(orders, dark_store, config)
    indiv_dist = compute_individual_round_trip_meters(orders, dark_store)
    saved_dist = max(0, indiv_dist - total_dist)
    total_weight = round(sum(o.totalWeightKg for o in orders), 2)

    return Batch(
        id=batch_id,
        darkStoreId=dark_store.id,
        status="READY",
        orderIds=[o.id for o in orders],
        stops=stops,
        strategy=strategy,
        totalWeightKg=total_weight,
        individualDistanceMeters=indiv_dist,
        batchedDistanceMeters=total_dist,
        distanceSavedMeters=saved_dist,
        estimatedDurationMin=est_duration,
        createdAt=ts,
        updatedAt=ts,
    )


def plan_batches(
    pending_orders: list[Order],
    dark_store: DarkStore,
    config: BatchingConfig,
    generate_batch_id: Callable[[], str],
) -> list[Batch]:
    """Two-phase clustering: PRIORITY solo -> exact society -> spatial Haversine fallback."""
    eligible = [
        o for o in pending_orders if o.status == "PENDING" and o.darkStoreId == dark_store.id
    ]
    if not eligible:
        return []

    now_iso = datetime.now(timezone.utc).isoformat()
    batches: list[Batch] = []

    # 0. Priority orders dispatch solo immediately
    for order in eligible:
        if order.deliveryOption == "PRIORITY":
            batches.append(
                build_batch_entity(
                    generate_batch_id(), [order], dark_store, "EXPRESS_SOLO", config, now_iso
                )
            )

    standard_pool = [o for o in eligible if o.deliveryOption != "PRIORITY"]

    # Phase 1: Exact normalized society clustering
    society_buckets: dict[str, list[Order]] = defaultdict(list)
    unassigned: list[Order] = []
    for order in standard_pool:
        key = normalize_society_key(order.address.society)
        if key:
            society_buckets[key].append(order)
        else:
            unassigned.append(order)

    for bucket in society_buckets.values():
        if len(bucket) == 1:
            unassigned.append(bucket[0])
            continue
        for chunk in _pack_capacity_chunks(bucket, config):
            if len(chunk) == 1:
                unassigned.append(chunk[0])
            else:
                batches.append(
                    build_batch_entity(
                        generate_batch_id(), chunk, dark_store, "SAME_SOCIETY", config, now_iso
                    )
                )

    # Phase 2: Spatial radius clustering for remaining orders
    remaining = sorted(unassigned, key=lambda o: o.createdAt)
    while remaining:
        seed = remaining.pop(0)
        cluster = [seed]
        cluster_weight = seed.totalWeightKg

        i = 0
        while i < len(remaining) and len(cluster) < config.maxOrdersPerBatch:
            candidate = remaining[i]
            c_lat, c_lng = compute_centroid([(o.address.lat, o.address.lng) for o in cluster])
            dist = haversine_distance_meters(c_lat, c_lng, candidate.address.lat, candidate.address.lng)
            fits_radius = dist <= config.maxRadiusMeters
            fits_weight = (cluster_weight + candidate.totalWeightKg) <= config.maxWeightKg

            if fits_radius and fits_weight:
                trial = [*cluster, candidate]
                baseline = compute_individual_round_trip_meters(trial, dark_store)
                _, trial_dist, _ = build_optimized_stops(trial, dark_store, config)
                if trial_dist <= baseline * config.maxDetourRatio:
                    cluster.append(candidate)
                    cluster_weight += candidate.totalWeightKg
                    remaining.pop(i)
                    continue
            i += 1

        societies = {
            k for k in (normalize_society_key(o.address.society) for o in cluster) if k is not None
        }
        strategy: BatchStrategy = (
            "SPATIAL_CLUSTER" if len(cluster) == 1 or not societies else "HYBRID"
        )
        batches.append(
            build_batch_entity(generate_batch_id(), cluster, dark_store, strategy, config, now_iso)
        )

    return batches


def compute_metrics(all_orders: list[Order], all_batches: list[Batch]) -> BatchingMetrics:
    active_orders = [o for o in all_orders if o.status != "CANCELLED"]
    pending_orders = sum(1 for o in active_orders if o.status == "PENDING")
    batched_orders = sum(1 for o in active_orders if o.batchId is not None)
    active_batches = [b for b in all_batches if b.status != "CANCELLED"]

    total_indiv_m = sum(b.individualDistanceMeters for b in active_batches)
    total_batch_m = sum(b.batchedDistanceMeters for b in active_batches)
    saved_m = max(0, total_indiv_m - total_batch_m)

    riders_baseline = sum(len(b.orderIds) for b in active_batches)
    riders_batched = len(active_batches)
    riders_saved = max(0, riders_baseline - riders_batched)

    gate_stops = sum(
        1 for b in active_batches for st in b.stops if st.type == "SOCIETY_GATE"
    )

    return BatchingMetrics(
        totalOrders=len(active_orders),
        pendingOrders=pending_orders,
        batchedOrders=batched_orders,
        totalBatches=len(active_batches),
        expressSoloBatches=sum(1 for b in active_batches if b.strategy == "EXPRESS_SOLO"),
        combinedBatches=sum(1 for b in active_batches if len(b.orderIds) > 1),
        ridersRequiredBaseline=riders_baseline,
        ridersRequiredBatched=riders_batched,
        ridersSaved=riders_saved,
        totalIndividualDistanceKm=round(total_indiv_m / 1000.0, 2),
        totalBatchedDistanceKm=round(total_batch_m / 1000.0, 2),
        distanceSavedKm=round(saved_m / 1000.0, 2),
        distanceSavedPercent=round((saved_m / total_indiv_m) * 100.0, 1) if total_indiv_m > 0 else 0.0,
        avgOrdersPerBatch=round(riders_baseline / riders_batched, 2) if riders_batched > 0 else 0.0,
        consolidatedGateStops=gate_stops,
    )
