"""Rider fleet management, initial dispatch, and hard safety constraints."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig
from app.delivery.models import Rider
from app.delivery.roadnet import CityRoadGraph
from app.models.core import DarkStore

_SYNTHETIC_FIRST = [
    "Aarav", "Vikram", "Rohan", "Karthik", "Arjun", "Siddharth", "Manoj", "Deepak",
    "Nikhil", "Pranav", "Rahul", "Suresh", "Kiran", "Harish", "Vivek", "Ganesh",
    "Rajesh", "Tarun", "Anand", "Pavan",
]
_SYNTHETIC_LAST = [
    "Sharma", "Nair", "Patel", "Reddy", "Kumar", "Verma", "Rao", "Iyer",
    "Joshi", "Menon", "Das", "Singh", "Kulkarni", "Gupta", "Bhat", "Mehta",
]


@dataclass
class RiderRuntime:
    rider_id: int
    name: str
    home_store_id: int
    current_lat: float
    current_lon: float
    current_node_id: int
    availability_status: str = "available"
    operational_status: str = "ok"
    active_order_count: int = 0
    workload_minutes: float = 0.0
    shift_start_min: float = 0.0
    shift_end_min: float = 540.0
    ride_minutes_since_break: float = 0.0
    max_active_orders: int = 2
    free_at_min: float = 0.0
    break_until_min: float = -1.0


def is_eligible_for_recovery(
    rider: RiderRuntime | Rider,
    now_value: float | datetime,
    extra_delivery_min: float = 0.0,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> tuple[bool, str | None]:
    """Single source of truth HARD safety gate before any assignment or reassignment."""
    if rider.operational_status != "ok":
        return False, f"operational_status={rider.operational_status}"

    if rider.availability_status in ("unavailable", "on_break", "offline", "completing_existing"):
        return False, f"availability_status={rider.availability_status}"

    if rider.active_order_count + 1 > min(rider.max_active_orders, config.max_active_orders):
        return False, "workload_cap_reached"

    # Compute shift remaining in minutes (works with both float sim minutes and datetime objects)
    if isinstance(rider, RiderRuntime) and isinstance(now_value, (int, float)):
        if rider.break_until_min > float(now_value):
            return False, "on_mandatory_break"
        shift_rem = rider.shift_end_min - float(now_value)
    else:
        now_dt = now_value if isinstance(now_value, datetime) else datetime.now(timezone.utc)
        shift_end = getattr(rider, "shift_end", None)
        if shift_end is None:
            shift_rem = config.max_shift_minutes
        else:
            if shift_end.tzinfo is None:
                shift_end = shift_end.replace(tzinfo=timezone.utc)
            if now_dt.tzinfo is None:
                now_dt = now_dt.replace(tzinfo=timezone.utc)
            shift_rem = (shift_end - now_dt).total_seconds() / 60.0

    required_shift = max(config.min_shift_remaining_for_reassign_min, extra_delivery_min + 5.0)
    if shift_rem < required_shift:
        return False, "insufficient_shift_time"

    projected_ride = rider.ride_minutes_since_break + max(0.0, extra_delivery_min)
    if projected_ride > (config.break_after_minutes - config.break_buffer_min):
        return False, "mandatory_break_due"

    return True, None


def enforce_mandatory_break(
    rider: RiderRuntime,
    now_min: float,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> bool:
    """Place idle rider onto mandatory 30m break if >= 240m riding since last break."""
    if rider.active_order_count == 0 and rider.ride_minutes_since_break >= config.break_after_minutes:
        rider.availability_status = "on_break"
        rider.break_until_min = now_min + config.break_duration_minutes
        rider.free_at_min = max(rider.free_at_min, rider.break_until_min)
        rider.ride_minutes_since_break = 0.0
        return True
    if rider.availability_status == "on_break" and now_min >= rider.break_until_min > 0:
        rider.availability_status = "available"
        rider.break_until_min = -1.0
    return False


def select_initial_rider(
    riders: list[RiderRuntime],
    store_id: int,
    now_min: float,
    config: DeliveryConfig = DEFAULT_CONFIG,
    allowed_store_ids: set[int] | None = None,
) -> RiderRuntime | None:
    """Shared baseline initial dispatch: home store (or same-city store) eligible by safety gate."""
    for r in riders:
        enforce_mandatory_break(r, now_min, config)

    candidates = [
        r
        for r in riders
        if r.home_store_id == store_id
        and is_eligible_for_recovery(r, now_min, extra_delivery_min=8.0, config=config)[0]
    ]
    if not candidates and allowed_store_ids:
        candidates = [
            r
            for r in riders
            if r.home_store_id in allowed_store_ids
            and is_eligible_for_recovery(r, now_min, extra_delivery_min=8.0, config=config)[0]
        ]
    if not candidates:
        return None
    candidates.sort(
        key=lambda r: (
            0 if r.home_store_id == store_id else 1,
            r.active_order_count,
            r.free_at_min,
            r.workload_minutes,
            r.rider_id,
        )
    )
    return candidates[0]


def seed_rider_fleet(
    db: Session,
    graph: CityRoadGraph,
    config: DeliveryConfig = DEFAULT_CONFIG,
    total_riders: int | None = None,
    reset: bool = False,
) -> list[Rider]:
    """Deterministically seed riders spread evenly across dark stores."""
    existing = db.execute(select(Rider).order_by(Rider.rider_id.asc())).scalars().all()
    if existing and not reset:
        return list(existing)
    if reset:
        db.execute(delete(Rider))
        db.flush()

    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
    if not stores:
        raise RuntimeError("No dark_stores found when seeding riders.")

    count = total_riders or config.total_riders_normal
    now = datetime.now(timezone.utc)
    day_start = datetime(now.year, now.month, now.day, 6, 0, tzinfo=timezone.utc)

    created: list[Rider] = []
    for idx in range(count):
        store = stores[idx % len(stores)]
        hub_node = graph.store_hub_nodes.get(store.id) or graph.nearest_node(
            store.latitude, store.longitude, dark_store_id=store.id
        )
        n_lat, n_lon = graph.node_coords(hub_node)
        first = _SYNTHETIC_FIRST[idx % len(_SYNTHETIC_FIRST)]
        last = _SYNTHETIC_LAST[(idx * 3 + 1) % len(_SYNTHETIC_LAST)]
        # Stagger shifts (morning, mid, evening) — each max 9h (540m)
        wave = (idx // len(stores)) % 3
        shift_offset_h = (0, 5, 8)[wave]
        shift_start = day_start + timedelta(hours=shift_offset_h)
        shift_end = shift_start + timedelta(minutes=config.max_shift_minutes)

        r = Rider(
            name=f"{first} {last} #{idx + 1:02d}",
            home_store_id=store.id,
            current_lat=n_lat,
            current_lon=n_lon,
            current_node_id=hub_node,
            availability_status="available",
            operational_status="ok",
            active_order_count=0,
            workload_minutes=0.0,
            shift_start=shift_start,
            shift_end=shift_end,
            ride_minutes_since_break=0.0,
            max_active_orders=config.max_active_orders,
        )
        db.add(r)
        created.append(r)

    db.commit()
    return db.execute(select(Rider).order_by(Rider.rider_id.asc())).scalars().all()
