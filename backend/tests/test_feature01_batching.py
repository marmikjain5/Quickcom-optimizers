from __future__ import annotations

import pytest

from app.batching.engine import compute_metrics, plan_batches
from app.batching.geo import haversine_distance_meters, normalize_society_key
from app.batching.schemas import BatchingConfig, BatchingConfigUpdate
from app.batching.seed import SEED_DARK_STORE, create_seed_orders
from app.batching.service import OrderBatchingService


def test_haversine_distance_reasonable():
    dist = haversine_distance_meters(12.9395, 77.7442, 12.9482, 77.7524)
    assert 1100 < dist < 1500


def test_normalize_society_key():
    assert (
        normalize_society_key("Prestige  Lakeside-Habitat!")
        == "prestige lakeside habitat"
    )


def test_plan_batches_groups_societies_isolates_priority_and_clusters_spatial():
    orders = create_seed_orders()
    seq = 0

    def next_id() -> str:
        nonlocal seq
        seq += 1
        return f"BAT-{seq}"

    batches = plan_batches(orders, SEED_DARK_STORE, BatchingConfig(), next_id)
    assert len(batches) == 4

    priority = next(b for b in batches if "ORD-1005" in b.orderIds)
    assert priority.strategy == "EXPRESS_SOLO"
    assert priority.orderIds == ["ORD-1005"]

    prestige = next(b for b in batches if "ORD-1001" in b.orderIds)
    assert prestige.strategy == "SAME_SOCIETY"
    assert len(prestige.orderIds) == 4

    gate_stop = next((s for s in prestige.stops if s.type == "SOCIETY_GATE"), None)
    assert gate_stop is not None
    assert len(gate_stop.orderIds) == 2

    sobha = next(b for b in batches if "ORD-1006" in b.orderIds)
    assert sobha.strategy == "SAME_SOCIETY"
    assert len(sobha.orderIds) == 3

    spatial = next(b for b in batches if "ORD-1009" in b.orderIds)
    assert spatial.strategy == "SPATIAL_CLUSTER"
    assert len(spatial.orderIds) == 3

    metrics = compute_metrics(orders, batches)
    assert metrics.ridersRequiredBaseline == 11
    assert metrics.ridersRequiredBatched == 4
    assert metrics.ridersSaved == 7
    assert metrics.distanceSavedPercent > 50


def test_respects_max_orders_per_batch():
    orders = [
        o
        for o in create_seed_orders()
        if o.id in {"ORD-1001", "ORD-1002", "ORD-1003", "ORD-1004"}
    ]
    seq = 0

    def next_id() -> str:
        nonlocal seq
        seq += 1
        return f"BAT-{seq}"

    batches = plan_batches(
        orders, SEED_DARK_STORE, BatchingConfig(maxOrdersPerBatch=2), next_id
    )
    assert len(batches) == 2
    assert all(len(b.orderIds) <= 2 for b in batches)


def test_service_dry_run_assign_split_reassign_and_events():
    service = OrderBatchingService()
    events: list[str] = []
    for ev in ("BATCH_CREATED", "BATCH_ASSIGNED", "BATCH_SPLIT", "BATCH_REASSIGNED"):
        service.on(ev, lambda _payload, name=ev: events.append(name))

    preview, dry_run, _ = service.run_batching(dry_run=True)
    assert dry_run is True
    assert len(preview) == 4
    assert len(service.list_batches()) == 0
    assert len(service.list_orders(status="PENDING")) == 11

    created, dry_run, _ = service.run_batching(dry_run=False)
    assert dry_run is False
    prestige = next(b for b in created if "ORD-1001" in b.orderIds)

    _, rider = service.assign_rider(prestige.id)
    assert rider is not None

    original, new_batch = service.split_batch(prestige.id, ["ORD-1004"], "HEAVY_ORDER_SPLIT")
    assert len(original.orderIds) == 3
    assert len(new_batch.orderIds) == 1

    _, new_rider, _ = service.reassign_batch(prestige.id, reason="RIDER_BREAKDOWN")
    assert new_rider is not None

    assert set(events) == {
        "BATCH_CREATED",
        "BATCH_ASSIGNED",
        "BATCH_SPLIT",
        "BATCH_REASSIGNED",
    }


def test_service_dispatch_guard_hook():
    service = OrderBatchingService()
    service.register_dispatch_guard(
        lambda _b, _o: (False, "Missing pre-delivery product photo verification")
    )
    created, _, _ = service.run_batching()
    batch = created[0]
    service.assign_rider(batch.id)

    with pytest.raises(ValueError, match="photo verification"):
        service.update_batch_status(batch.id, "IN_TRANSIT")


def test_update_config_partial():
    service = OrderBatchingService()
    updated = service.update_config(BatchingConfigUpdate(maxRadiusMeters=900))
    assert updated.maxRadiusMeters == 900
    assert updated.maxOrdersPerBatch == 4
