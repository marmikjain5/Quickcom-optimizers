from __future__ import annotations

import random
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from app.batching.engine import build_batch_entity, compute_metrics, plan_batches
from app.batching.geo import haversine_distance_meters
from app.batching.schemas import (
    Batch,
    BatchingConfig,
    BatchingConfigUpdate,
    BatchingMetrics,
    BatchStatus,
    CreateOrderRequest,
    DarkStore,
    Order,
    OrderStatus,
    Rider,
)
from app.batching.seed import SEED_DARK_STORE, create_seed_orders, create_seed_riders

DispatchGuard = Callable[[Batch, list[Order]], tuple[bool, Optional[str]]]
EventHandler = Callable[[dict[str, Any]], None]


class OrderBatchingService:
    """In-memory orchestration service for Feature 01 (Order Batching)."""

    def __init__(self) -> None:
        self.config = BatchingConfig()
        self.dark_stores: dict[str, DarkStore] = {}
        self.orders: dict[str, Order] = {}
        self.riders: dict[str, Rider] = {}
        self.batches: dict[str, Batch] = {}
        self._batch_counter = 1
        self._order_counter = 2000
        self._dispatch_guards: list[DispatchGuard] = []
        self._listeners: dict[str, list[EventHandler]] = defaultdict(list)
        self.reset_demo()

    def on(self, event: str, handler: EventHandler) -> None:
        self._listeners[event].append(handler)

    def _emit(self, event: str, payload: dict[str, Any]) -> None:
        for handler in self._listeners.get(event, []):
            handler(payload)

    def register_dispatch_guard(self, guard: DispatchGuard) -> None:
        """Proposal 3 hook: block dispatch until product photos are verified."""
        self._dispatch_guards.append(guard)

    def reset_demo(self) -> None:
        self.dark_stores = {SEED_DARK_STORE.id: SEED_DARK_STORE.model_copy(deep=True)}
        self.riders = {r.id: r for r in create_seed_riders()}
        self.orders = {o.id: o for o in create_seed_orders()}
        self.batches = {}
        self._batch_counter = 1
        self._order_counter = 2000

    def list_dark_stores(self) -> list[DarkStore]:
        return list(self.dark_stores.values())

    def list_orders(
        self, status: Optional[OrderStatus] = None, dark_store_id: Optional[str] = None
    ) -> list[Order]:
        result = list(self.orders.values())
        if status:
            result = [o for o in result if o.status == status]
        if dark_store_id:
            result = [o for o in result if o.darkStoreId == dark_store_id]
        return sorted(result, key=lambda o: o.createdAt)

    def get_order(self, order_id: str) -> Optional[Order]:
        return self.orders.get(order_id)

    def create_order(self, req: CreateOrderRequest) -> Order:
        if req.darkStoreId not in self.dark_stores:
            raise ValueError(f"Dark store {req.darkStoreId} not found")

        total_weight = round(sum(item.weightKg * item.qty for item in req.items), 2)
        delivery_option = req.deliveryOption or "STANDARD"
        gate_code = (
            (req.gatePickupCode or str(random.randint(1000, 9999)))
            if delivery_option == "GATE_PICKUP"
            else None
        )
        order_id = f"ORD-{self._order_counter}"
        self._order_counter += 1

        order = Order(
            id=order_id,
            customerName=req.customerName,
            darkStoreId=req.darkStoreId,
            address=req.address,
            items=req.items,
            totalWeightKg=total_weight,
            deliveryOption=delivery_option,
            gatePickupCode=gate_code,
            source=req.source or "LIVE",
            status="PENDING",
            createdAt=datetime.now(timezone.utc).isoformat(),
        )
        self.orders[order.id] = order
        self._emit("ORDER_CREATED", {"order": order})
        return order

    def list_riders(self, dark_store_id: Optional[str] = None) -> list[Rider]:
        result = list(self.riders.values())
        if dark_store_id:
            result = [r for r in result if r.darkStoreId == dark_store_id]
        return result

    def get_config(self) -> BatchingConfig:
        return self.config.model_copy(deep=True)

    def update_config(self, update: BatchingConfigUpdate) -> BatchingConfig:
        data = self.config.model_dump()
        for key, value in update.model_dump(exclude_none=True).items():
            data[key] = value
        self.config = BatchingConfig(**data)
        return self.get_config()

    def list_batches(self, dark_store_id: Optional[str] = None) -> list[Batch]:
        result = list(self.batches.values())
        if dark_store_id:
            result = [b for b in result if b.darkStoreId == dark_store_id]
        return sorted(result, key=lambda b: b.createdAt, reverse=True)

    def get_batch(self, batch_id: str) -> Optional[Batch]:
        return self.batches.get(batch_id)

    def run_batching(
        self, dark_store_id: Optional[str] = None, dry_run: bool = False
    ) -> tuple[list[Batch], bool, BatchingMetrics]:
        if dark_store_id:
            store = self.dark_stores.get(dark_store_id)
            stores = [store] if store else []
        else:
            stores = list(self.dark_stores.values())

        created_batches: list[Batch] = []
        preview_counter = self._batch_counter

        def next_id() -> str:
            nonlocal preview_counter
            if dry_run:
                bid = f"BAT-{preview_counter:03d}"
                preview_counter += 1
                return bid
            bid = f"BAT-{self._batch_counter:03d}"
            self._batch_counter += 1
            return bid

        for store in stores:
            pending = self.list_orders(status="PENDING", dark_store_id=store.id)
            if not pending:
                continue
            planned = plan_batches(pending, store, self.config, next_id)
            if not dry_run:
                for batch in planned:
                    self.batches[batch.id] = batch
                    for oid in batch.orderIds:
                        order = self.orders.get(oid)
                        if order:
                            self.orders[oid] = order.model_copy(
                                update={"status": "BATCHED", "batchId": batch.id}
                            )
                    self._emit("BATCH_CREATED", {"batch": batch})
            created_batches.extend(planned)

        all_orders = list(self.orders.values())
        all_batches = (
            [*self.batches.values(), *created_batches]
            if dry_run
            else list(self.batches.values())
        )
        return created_batches, dry_run, compute_metrics(all_orders, all_batches)

    def assign_rider(
        self, batch_id: str, rider_id: Optional[str] = None
    ) -> tuple[Batch, Rider]:
        batch = self.batches.get(batch_id)
        if not batch:
            raise ValueError(f"Batch {batch_id} not found")
        store = self.dark_stores.get(batch.darkStoreId)
        if not store:
            raise ValueError(f"Dark store {batch.darkStoreId} not found")

        rider: Optional[Rider]
        if rider_id:
            rider = self.riders.get(rider_id)
            if not rider:
                raise ValueError(f"Rider {rider_id} not found")
            if rider.status != "AVAILABLE" and rider.activeBatchId != batch.id:
                raise ValueError(f"Rider {rider.name} is currently {rider.status}")
        else:
            candidates = [
                r
                for r in self.list_riders(batch.darkStoreId)
                if r.status == "AVAILABLE"
                and r.maxWeightKg >= batch.totalWeightKg
                and r.maxOrders >= len(batch.orderIds)
            ]
            candidates.sort(
                key=lambda r: haversine_distance_meters(r.lat, r.lng, store.lat, store.lng)
            )
            rider = candidates[0] if candidates else None
            if not rider:
                raise ValueError(f"No available rider with capacity for batch {batch_id}")

        if batch.assignedRiderId and batch.assignedRiderId != rider.id:
            prev = self.riders.get(batch.assignedRiderId)
            if prev:
                self.riders[prev.id] = prev.model_copy(
                    update={"status": "AVAILABLE", "activeBatchId": None}
                )

        updated_rider = rider.model_copy(
            update={"status": "ASSIGNED", "activeBatchId": batch.id}
        )
        self.riders[updated_rider.id] = updated_rider

        updated_batch = batch.model_copy(
            update={
                "assignedRiderId": updated_rider.id,
                "status": "ASSIGNED",
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }
        )
        self.batches[updated_batch.id] = updated_batch

        for oid in updated_batch.orderIds:
            order = self.orders.get(oid)
            if order:
                self.orders[oid] = order.model_copy(update={"status": "ASSIGNED"})

        self._emit("BATCH_ASSIGNED", {"batch": updated_batch, "rider": updated_rider})
        return updated_batch, updated_rider

    def reassign_batch(
        self, batch_id: str, new_rider_id: Optional[str] = None, reason: str = "REASSIGNED"
    ) -> tuple[Batch, Rider, Optional[str]]:
        existing = self.batches.get(batch_id)
        if not existing:
            raise ValueError(f"Batch {batch_id} not found")
        previous_rider_id = existing.assignedRiderId
        if previous_rider_id and previous_rider_id in self.riders:
            prev = self.riders[previous_rider_id]
            self.riders[previous_rider_id] = prev.model_copy(
                update={"status": "AVAILABLE", "activeBatchId": None}
            )
        batch, new_rider = self.assign_rider(batch_id, new_rider_id)
        self._emit(
            "BATCH_REASSIGNED",
            {
                "batch": batch,
                "previousRiderId": previous_rider_id,
                "newRider": new_rider,
                "reason": reason,
            },
        )
        return batch, new_rider, previous_rider_id

    def split_batch(
        self, batch_id: str, order_ids_to_move: list[str], reason: str = "DISRUPTION_SPLIT"
    ) -> tuple[Batch, Batch]:
        batch = self.batches.get(batch_id)
        if not batch:
            raise ValueError(f"Batch {batch_id} not found")
        store = self.dark_stores.get(batch.darkStoreId)
        if not store:
            raise ValueError(f"Dark store {batch.darkStoreId} not found")

        move_set = set(order_ids_to_move)
        remaining_ids = [oid for oid in batch.orderIds if oid not in move_set]
        moved_ids = [oid for oid in batch.orderIds if oid in move_set]
        if not moved_ids or not remaining_ids:
            raise ValueError("Split must leave at least 1 order in both original and new batch")

        remaining_orders = [self.orders[oid] for oid in remaining_ids if oid in self.orders]
        moved_orders = [self.orders[oid] for oid in moved_ids if oid in self.orders]
        now_iso = datetime.now(timezone.utc).isoformat()

        updated_original = build_batch_entity(
            batch.id, remaining_orders, store, batch.strategy, self.config, batch.createdAt
        ).model_copy(
            update={
                "status": batch.status,
                "assignedRiderId": batch.assignedRiderId,
                "updatedAt": now_iso,
            }
        )

        new_batch_id = f"BAT-{self._batch_counter:03d}"
        self._batch_counter += 1
        new_batch = build_batch_entity(
            new_batch_id, moved_orders, store, "HYBRID", self.config, now_iso
        )

        self.batches[updated_original.id] = updated_original
        self.batches[new_batch.id] = new_batch

        for oid in moved_ids:
            order = self.orders.get(oid)
            if order:
                self.orders[oid] = order.model_copy(
                    update={"status": "BATCHED", "batchId": new_batch.id}
                )

        self._emit(
            "BATCH_SPLIT",
            {
                "originalBatch": updated_original,
                "newBatch": new_batch,
                "movedOrderIds": moved_ids,
                "reason": reason,
            },
        )
        return updated_original, new_batch

    def update_batch_status(self, batch_id: str, new_status: BatchStatus) -> Batch:
        batch = self.batches.get(batch_id)
        if not batch:
            raise ValueError(f"Batch {batch_id} not found")

        if new_status == "IN_TRANSIT":
            orders = [self.orders[oid] for oid in batch.orderIds if oid in self.orders]
            for guard in self._dispatch_guards:
                allowed, reason = guard(batch, orders)
                if not allowed:
                    raise ValueError(reason or "Dispatch blocked by guard")

        prev_status = batch.status
        updated = batch.model_copy(
            update={
                "status": new_status,
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }
        )
        self.batches[updated.id] = updated

        if new_status in ("IN_TRANSIT", "COMPLETED"):
            order_status: OrderStatus = (
                "IN_TRANSIT" if new_status == "IN_TRANSIT" else "DELIVERED"
            )
            for oid in updated.orderIds:
                order = self.orders.get(oid)
                if order:
                    self.orders[oid] = order.model_copy(update={"status": order_status})
            if updated.assignedRiderId and updated.assignedRiderId in self.riders:
                rider = self.riders[updated.assignedRiderId]
                self.riders[rider.id] = rider.model_copy(
                    update={
                        "status": "AVAILABLE" if new_status == "COMPLETED" else "IN_TRANSIT",
                        "activeBatchId": None if new_status == "COMPLETED" else updated.id,
                    }
                )

        self._emit(
            "BATCH_STATUS_CHANGED",
            {
                "batch": updated,
                "previousStatus": prev_status,
                "newStatus": new_status,
            },
        )
        return updated

    def get_metrics(self, dark_store_id: Optional[str] = None) -> BatchingMetrics:
        return compute_metrics(
            self.list_orders(dark_store_id=dark_store_id),
            self.list_batches(dark_store_id=dark_store_id),
        )


batching_service = OrderBatchingService()
