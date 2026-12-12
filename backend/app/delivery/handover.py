"""Safe handover state machine and atomic compare-and-swap custody transfer."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig
from app.delivery.fleet import is_eligible_for_recovery
from app.delivery.models import (
    Delivery,
    HandoverEvent,
    ReassignmentHistory,
    Rider,
    RoadNode,
)
from app.delivery.roadnet import CityRoadGraph


class HandoverError(Exception):
    """Base handover exception."""


class HandoverConflictError(HandoverError):
    """Raised on CAS version conflict or concurrent active handover violation."""


class HandoverAbortedError(HandoverError):
    """Raised when safety/availability fails mid-handover and handover must abort."""


_LOCK_GUARD = threading.Lock()
_ENTITY_LOCKS: dict[tuple[str, int], threading.RLock] = {}


def _get_lock(kind: str, entity_id: int) -> threading.RLock:
    key = (kind, int(entity_id))
    with _LOCK_GUARD:
        lk = _ENTITY_LOCKS.get(key)
        if lk is None:
            lk = threading.RLock()
            _ENTITY_LOCKS[key] = lk
        return lk


@contextmanager
def ordered_custody_locks(order_id: int, *rider_ids: int | None):
    """Acquire order lock then sorted rider locks in canonical ascending order (deadlock-free)."""
    locks = [_get_lock("order", order_id)]
    for rid in sorted({int(r) for r in rider_ids if r is not None}):
        locks.append(_get_lock("rider", rid))
    for lk in locks:
        lk.acquire()
    try:
        yield
    finally:
        for lk in reversed(locks):
            lk.release()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def initiate_handover(
    db: Session,
    *,
    order_id: int,
    original_rider_id: int,
    replacement_rider_id: int,
    handover_node_id: int,
    notify_immediately: bool = True,
) -> HandoverEvent:
    """Create a handover event (partial unique index prevents 2 active handovers per order)."""
    with ordered_custody_locks(order_id, original_rider_id, replacement_rider_id):
        delivery = db.execute(
            select(Delivery).where(
                Delivery.order_id == order_id,
                Delivery.delivery_status.notin_(("delivered", "failed")),
            )
        ).scalar_one_or_none()
        if delivery is None:
            raise HandoverError(f"Active delivery for order {order_id} not found")
        if delivery.custody_rider_id != original_rider_id:
            raise HandoverConflictError(
                f"Order {order_id} custody is rider {delivery.custody_rider_id}, not {original_rider_id}"
            )

        node = db.get(RoadNode, handover_node_id)
        if node is None:
            raise HandoverAbortedError(f"Handover node {handover_node_id} does not exist")

        existing_active = db.execute(
            select(HandoverEvent).where(
                HandoverEvent.order_id == order_id,
                HandoverEvent.status.notin_(("completed", "aborted")),
            )
        ).scalar_one_or_none()
        if existing_active is not None:
            raise HandoverConflictError(
                f"Order {order_id} already has active handover {existing_active.handover_id}"
            )

        ev = HandoverEvent(
            order_id=order_id,
            original_rider_id=original_rider_id,
            replacement_rider_id=replacement_rider_id,
            handover_node_id=handover_node_id,
            status="rider_notified" if notify_immediately else "proposed",
        )
        delivery.delivery_status = "at_handover"
        delivery.updated_at = _utcnow()
        db.add(ev)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HandoverConflictError("Concurrent active handover detected") from exc
        db.refresh(ev)
        return ev


def notify_riders(db: Session, handover_id: int) -> HandoverEvent:
    ev = db.get(HandoverEvent, handover_id)
    if ev is None:
        raise HandoverError(f"Handover {handover_id} not found")
    if ev.status in ("completed", "aborted"):
        raise HandoverConflictError(f"Handover {handover_id} is terminal ({ev.status})")
    if ev.status == "proposed":
        ev.status = "rider_notified"
        ev.updated_at = _utcnow()
        db.commit()
        db.refresh(ev)
    return ev


def confirm_original_rider(db: Session, handover_id: int) -> HandoverEvent:
    ev = db.get(HandoverEvent, handover_id)
    if ev is None:
        raise HandoverError(f"Handover {handover_id} not found")
    if ev.status in ("completed", "aborted"):
        raise HandoverConflictError(f"Handover {handover_id} already {ev.status}")
    now = _utcnow()
    ev.original_confirmed_at = ev.original_confirmed_at or now
    if ev.replacement_confirmed_at is not None:
        ev.status = "replacement_confirmed"
    else:
        ev.status = "original_confirmed"
    ev.updated_at = now
    db.commit()
    db.refresh(ev)
    return ev


def confirm_replacement_rider(
    db: Session,
    handover_id: int,
    *,
    graph: CityRoadGraph | None = None,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> HandoverEvent:
    ev = db.get(HandoverEvent, handover_id)
    if ev is None:
        raise HandoverError(f"Handover {handover_id} not found")
    if ev.status in ("completed", "aborted"):
        raise HandoverConflictError(f"Handover {handover_id} already {ev.status}")

    # Validate handover segment accessibility if graph is provided
    if graph is not None:
        h_node = ev.handover_node_id
        adj_open = any(
            not graph.segments[graph.segment_between(h_node, int(nbr))].is_blocked
            for nbr in (graph._graph.neighbors(h_node) if h_node in graph._graph else [])
            if graph.segment_between(h_node, int(nbr)) in graph.segments
        )
        if not adj_open:
            abort_handover(db, handover_id, "Handover node inaccessible (all incident segments blocked)")
            raise HandoverAbortedError("Handover node inaccessible")

    now = _utcnow()
    ev.replacement_confirmed_at = ev.replacement_confirmed_at or now
    ev.status = "replacement_confirmed"
    ev.updated_at = now
    db.commit()
    db.refresh(ev)
    return ev


def abort_handover(
    db: Session,
    handover_id: int,
    reason: str,
    *,
    escalate_delivery: bool = False,
) -> HandoverEvent:
    ev = db.get(HandoverEvent, handover_id)
    if ev is None:
        raise HandoverError(f"Handover {handover_id} not found")
    with ordered_custody_locks(ev.order_id, ev.original_rider_id, ev.replacement_rider_id):
        now = _utcnow()
        ev = db.get(HandoverEvent, handover_id)
        if ev.status == "completed":
            raise HandoverConflictError("Cannot abort a completed handover")
        ev.status = "aborted"
        ev.abort_reason = reason
        ev.updated_at = now

        delivery = db.execute(
            select(Delivery).where(
                Delivery.order_id == ev.order_id,
                Delivery.delivery_status.notin_(("delivered", "failed")),
            )
        ).scalar_one_or_none()
        if delivery is not None and delivery.delivery_status == "at_handover":
            delivery.delivery_status = "escalated" if escalate_delivery else "en_route"
            delivery.updated_at = now

        db.add(
            ReassignmentHistory(
                order_id=ev.order_id,
                previous_rider_id=ev.original_rider_id,
                new_rider_id=ev.replacement_rider_id,
                reason=f"ABORTED: {reason}",
                original_eta=delivery.current_eta if delivery else None,
                revised_eta=delivery.current_eta if delivery else None,
                expected_improvement=0.0,
                handover_location={"node_id": ev.handover_node_id},
                handover_status="aborted",
                reassigned_at=now,
            )
        )
        db.commit()
        db.refresh(ev)
        return ev


def complete_handover_atomic(
    db: Session,
    handover_id: int,
    *,
    new_eta: datetime | None = None,
    new_route: list[int] | None = None,
    expected_improvement_s: float = 0.0,
    reason: str = "Safe handover completed",
    config: DeliveryConfig = DEFAULT_CONFIG,
    simulate_mid_tx_error: bool = False,
) -> tuple[HandoverEvent, Delivery]:
    """Atomically verify eligibility & transfer custody using CAS on deliveries.version."""
    ev_peek = db.get(HandoverEvent, handover_id)
    if ev_peek is None:
        raise HandoverError(f"Handover {handover_id} not found")

    order_id = ev_peek.order_id
    orig_id = ev_peek.original_rider_id
    repl_id = ev_peek.replacement_rider_id

    with ordered_custody_locks(order_id, orig_id, repl_id):
        try:
            # Ensure fresh read + SQLite immediate lock when outside transaction
            if db.bind is not None and db.bind.dialect.name == "sqlite" and not db.in_transaction():
                db.execute(text("BEGIN IMMEDIATE"))

            ev = db.execute(
                select(HandoverEvent).where(HandoverEvent.handover_id == handover_id)
            ).scalar_one_or_none()
            if ev is None:
                raise HandoverError(f"Handover {handover_id} not found")
            if ev.status == "aborted":
                raise HandoverAbortedError(ev.abort_reason or "Handover already aborted")
            if ev.status == "completed":
                raise HandoverConflictError("Handover already completed")

            delivery = db.execute(
                select(Delivery).where(
                    Delivery.order_id == order_id,
                    Delivery.delivery_status.notin_(("delivered", "failed")),
                )
            ).scalar_one_or_none()
            if delivery is None:
                raise HandoverError(f"Active delivery for order {order_id} not found")

            repl_rider = db.get(Rider, repl_id)
            orig_rider = db.get(Rider, orig_id)
            if repl_rider is None:
                raise HandoverAbortedError(f"Replacement rider {repl_id} missing")

            now = _utcnow()
            ok, fail_reason = is_eligible_for_recovery(repl_rider, now, config=config)
            if not ok:
                db.rollback()
                abort_handover(db, handover_id, f"Replacement rider ineligible mid-handover: {fail_reason}")
                raise HandoverAbortedError(f"Replacement rider ineligible: {fail_reason}")

            h_node = db.get(RoadNode, ev.handover_node_id)
            prev_eta = delivery.current_eta
            expected_version = delivery.version

            cas_stmt = (
                update(Delivery)
                .where(
                    Delivery.delivery_id == delivery.delivery_id,
                    Delivery.order_id == order_id,
                    Delivery.custody_rider_id == orig_id,
                    Delivery.version == expected_version,
                )
                .values(
                    assigned_rider_id=repl_id,
                    custody_rider_id=repl_id,
                    delivery_status="en_route",
                    version=expected_version + 1,
                    reassignment_count=delivery.reassignment_count + 1,
                    current_eta=new_eta if new_eta is not None else delivery.current_eta,
                    current_route=new_route if new_route is not None else delivery.current_route,
                    last_decision_at=now,
                    updated_at=now,
                )
            )
            res = db.execute(cas_stmt)
            if res.rowcount != 1:
                db.rollback()
                raise HandoverConflictError(
                    f"CAS conflict on delivery {delivery.delivery_id} (expected version={expected_version}, custody={orig_id})"
                )

            if simulate_mid_tx_error:
                raise RuntimeError("Simulated mid-transaction failure during handover")

            # Transfer rider workload counts inside the SAME transaction
            if orig_rider is not None:
                orig_rider.active_order_count = max(0, orig_rider.active_order_count - 1)
                if orig_rider.operational_status == "ok" and orig_rider.active_order_count == 0:
                    orig_rider.availability_status = "available"
                orig_rider.updated_at = now

            repl_rider.active_order_count = repl_rider.active_order_count + 1
            repl_rider.availability_status = "en_route"
            repl_rider.updated_at = now

            ev.original_confirmed_at = ev.original_confirmed_at or now
            ev.replacement_confirmed_at = ev.replacement_confirmed_at or now
            ev.status = "completed"
            ev.completed_at = now
            ev.updated_at = now

            db.add(
                ReassignmentHistory(
                    order_id=order_id,
                    previous_rider_id=orig_id,
                    new_rider_id=repl_id,
                    reason=reason,
                    original_eta=prev_eta,
                    revised_eta=new_eta if new_eta is not None else prev_eta,
                    expected_improvement=round(expected_improvement_s, 2),
                    handover_location={
                        "node_id": ev.handover_node_id,
                        "lat": h_node.lat if h_node else None,
                        "lon": h_node.lon if h_node else None,
                    },
                    handover_status="completed",
                    reassigned_at=now,
                )
            )

            db.commit()
            db.expire_all()
            ev_out = db.get(HandoverEvent, handover_id)
            del_out = db.get(Delivery, delivery.delivery_id)
            return ev_out, del_out
        except OperationalError as exc:
            db.rollback()
            raise HandoverConflictError(f"Database busy/lock conflict: {exc}") from exc
        except Exception:
            db.rollback()
            raise
