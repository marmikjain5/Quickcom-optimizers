"""In-process pub/sub event bus, segment-to-route index, and live delivery monitor."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable


@dataclass
class EtaObservation:
    order_id: int
    issued_at_s: float
    predicted_eta_s: float
    traffic_version: int
    is_disrupted: bool


class EventBus:
    """Lightweight synchronous in-process pub/sub event bus."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[[str, dict[str, Any]], None]]] = defaultdict(list)

    def subscribe(
        self, event_type: str, handler: Callable[[str, dict[str, Any]], None]
    ) -> None:
        self._subscribers[event_type].append(handler)

    def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        for handler in self._subscribers.get(event_type, ()):
            handler(event_type, payload)
        for handler in self._subscribers.get("*", ()):
            handler(event_type, payload)


class DeliveryMonitor:
    """Maintains segment-to-route reverse index and ETA observation logs."""

    def __init__(self, event_bus: EventBus | None = None) -> None:
        self.bus = event_bus or EventBus()
        self.segment_to_orders: dict[int, set[int]] = defaultdict(set)
        self.order_to_segments: dict[int, list[int]] = {}
        self.eta_logs: list[EtaObservation] = []
        self.last_sweep_s: float = 0.0

    def register_route(self, order_id: int, segment_ids: list[int]) -> None:
        old = self.order_to_segments.pop(order_id, [])
        for sid in old:
            orders = self.segment_to_orders.get(sid)
            if orders is not None:
                orders.discard(order_id)
                if not orders:
                    self.segment_to_orders.pop(sid, None)
        self.order_to_segments[order_id] = list(segment_ids)
        for sid in segment_ids:
            self.segment_to_orders[sid].add(order_id)

    def unregister_order(self, order_id: int) -> None:
        old = self.order_to_segments.pop(order_id, [])
        for sid in old:
            orders = self.segment_to_orders.get(sid)
            if orders is not None:
                orders.discard(order_id)
                if not orders:
                    self.segment_to_orders.pop(sid, None)

    def impacted_orders_for_segments(self, segment_ids: list[int]) -> list[int]:
        impacted: set[int] = set()
        for sid in segment_ids:
            impacted.update(self.segment_to_orders.get(sid, ()))
        return sorted(impacted)

    def record_eta(
        self,
        order_id: int,
        issued_at_s: float,
        predicted_eta_s: float,
        traffic_version: int,
        is_disrupted: bool,
    ) -> None:
        self.eta_logs.append(
            EtaObservation(
                order_id=order_id,
                issued_at_s=issued_at_s,
                predicted_eta_s=predicted_eta_s,
                traffic_version=traffic_version,
                is_disrupted=is_disrupted,
            )
        )

    def emit_traffic_change(
        self,
        segment_ids: list[int],
        road_status: str,
        occurred_at: datetime | None = None,
    ) -> list[int]:
        impacted = self.impacted_orders_for_segments(segment_ids)
        self.bus.emit(
            "traffic_changed",
            {
                "segment_ids": segment_ids,
                "road_status": road_status,
                "impacted_order_ids": impacted,
                "occurred_at": (occurred_at or datetime.now(timezone.utc)).isoformat(),
            },
        )
        return impacted

    def emit_rider_status_change(
        self,
        rider_id: int,
        operational_status: str,
        occurred_at: datetime | None = None,
    ) -> None:
        self.bus.emit(
            "rider_status_changed",
            {
                "rider_id": rider_id,
                "operational_status": operational_status,
                "occurred_at": (occurred_at or datetime.now(timezone.utc)).isoformat(),
            },
        )
