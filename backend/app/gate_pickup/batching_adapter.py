"""Clean interface between the Feature 06 simulator and Proposal #1's batching engine.

``group_orders`` asks :func:`app.batching.engine.plan_batches` (same-society clustering, then
spatial radius clustering with weight/size/detour limits) which queued orders should share a trip.
Priority is handled by Feature 06 itself, so every order is passed to the engine as a batchable
order (``STANDARD`` / ``GATE_PICKUP``) - Proposal #1's own "priority always rides solo" rule is
replaced by the SLA/cost-aware decision in :mod:`app.gate_pickup.priority`.

If the batching module is unavailable (e.g. on a branch without Proposal #1), a minimal
same-society stub keeps Feature 06 testable on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.gate_pickup.config import DEFAULT_GATE_PICKUP_CONFIG, GatePickupConfig

try:  # Proposal #1 (order batching) engine
    from app.batching.engine import plan_batches as _plan_batches
    from app.batching.schemas import BatchingConfig as _BatchingConfig
    from app.batching.schemas import DarkStore as _BDarkStore
    from app.batching.schemas import Order as _BOrder
    from app.batching.schemas import OrderItem as _BOrderItem
    from app.batching.schemas import StructuredAddress as _BAddress

    BATCHING_ENGINE_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised only on branches without Proposal #1
    BATCHING_ENGINE_AVAILABLE = False

_EPOCH = datetime(2026, 1, 1, 7, 0, tzinfo=timezone.utc)


@dataclass(frozen=True)
class BatchCandidate:
    order_idx: int
    created_min: float
    lat: float
    lon: float
    society_id: str | None
    weight_kg: float
    gate_pickup: bool = False


@dataclass(frozen=True)
class StoreLocation:
    store_id: int
    lat: float
    lon: float


def _stub_same_society(cands: list[BatchCandidate], config: GatePickupConfig) -> list[list[int]]:
    groups: list[list[int]] = []
    by_soc: dict[str, list[BatchCandidate]] = {}
    singles: list[BatchCandidate] = []
    for c in sorted(cands, key=lambda c: (c.created_min, c.order_idx)):
        if c.society_id:
            by_soc.setdefault(c.society_id, []).append(c)
        else:
            singles.append(c)
    for sid in sorted(by_soc):
        cur: list[int] = []
        w = 0.0
        for c in by_soc[sid]:
            if cur and (len(cur) >= config.max_orders_per_trip or w + c.weight_kg > config.max_trip_weight_kg):
                groups.append(cur)
                cur, w = [], 0.0
            cur.append(c.order_idx)
            w += c.weight_kg
        if cur:
            groups.append(cur)
    groups.extend([c.order_idx] for c in singles)
    return groups


def group_orders(
    cands: list[BatchCandidate],
    store: StoreLocation,
    config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG,
) -> list[list[int]]:
    """Return groups of order indices that should share a trip (each group <= trip limits)."""
    if not cands:
        return []
    if len(cands) == 1:
        return [[cands[0].order_idx]]
    if not BATCHING_ENGINE_AVAILABLE:
        return _stub_same_society(cands, config)

    bcfg = _BatchingConfig(
        maxOrdersPerBatch=max(2, config.max_orders_per_trip),
        maxWeightKg=config.max_trip_weight_kg,
    )
    bstore = _BDarkStore(id=str(store.store_id), name=str(store.store_id), area="sim", lat=store.lat, lng=store.lon)
    border = []
    for c in cands:
        border.append(
            _BOrder(
                id=str(c.order_idx),
                customerName=f"C{c.order_idx}",
                darkStoreId=str(store.store_id),
                address=_BAddress(raw=c.society_id or "street", society=c.society_id, lat=c.lat, lng=c.lon),
                items=[_BOrderItem(sku="SIM", name="sim", qty=1, weightKg=max(0.01, c.weight_kg))],
                totalWeightKg=max(0.01, c.weight_kg),
                deliveryOption="GATE_PICKUP" if c.gate_pickup else "STANDARD",
                createdAt=(_EPOCH + timedelta(minutes=c.created_min)).isoformat(),
            )
        )
    counter = iter(range(1, 1_000_000))
    batches = _plan_batches(border, bstore, bcfg, lambda: f"B{next(counter)}")
    return [[int(oid) for oid in b.orderIds] for b in batches]
