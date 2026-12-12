"""SQLAlchemy models for Feature 04 (f04_* prefixed to avoid collisions)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.delivery.config import (
    DELIVERY_STATUSES,
    HANDOVER_STATUSES,
    INCIDENT_SEVERITIES,
    INCIDENT_STATUSES,
    INCIDENT_TYPES,
    RECOVERY_DECISIONS,
    RIDER_AVAILABILITY_STATUSES,
    RIDER_OPERATIONAL_STATUSES,
    ROAD_STATUSES,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _in_clause(col: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{col} IN ({quoted})"


class RoadNode(Base):
    __tablename__ = "f04_road_nodes"
    __table_args__ = (Index("ix_f04_road_nodes_store", "dark_store_id"),)

    node_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dark_store_id: Mapped[int | None] = mapped_column(
        ForeignKey("dark_stores.id", ondelete="SET NULL"), nullable=True
    )
    zone_code: Mapped[str] = mapped_column(String(32), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    is_arterial_junction: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class RoadSegment(Base):
    __tablename__ = "f04_road_segments"
    __table_args__ = (
        CheckConstraint(_in_clause("road_status", ROAD_STATUSES), name="ck_f04_seg_status"),
        CheckConstraint("length_m > 0", name="ck_f04_seg_length_pos"),
        CheckConstraint("base_speed_kmph > 0", name="ck_f04_seg_speed_pos"),
        CheckConstraint("traffic_multiplier >= 1.0", name="ck_f04_seg_mult_ge_1"),
        Index("ix_f04_road_segments_nodes", "from_node", "to_node"),
        Index("ix_f04_road_segments_status", "road_status", "is_blocked"),
    )

    segment_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    from_node: Mapped[int] = mapped_column(
        ForeignKey("f04_road_nodes.node_id", ondelete="CASCADE"), nullable=False
    )
    to_node: Mapped[int] = mapped_column(
        ForeignKey("f04_road_nodes.node_id", ondelete="CASCADE"), nullable=False
    )
    length_m: Mapped[float] = mapped_column(Float, nullable=False)
    base_speed_kmph: Mapped[float] = mapped_column(Float, nullable=False)
    road_type: Mapped[str] = mapped_column(String(16), default="local", nullable=False)
    road_status: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    traffic_multiplier: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class CustomerLocation(Base):
    __tablename__ = "f04_customer_locations"
    __table_args__ = (
        Index("ix_f04_customer_loc_store", "dark_store_id"),
        Index("ix_f04_customer_loc_node", "node_id"),
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), primary_key=True
    )
    dark_store_id: Mapped[int] = mapped_column(
        ForeignKey("dark_stores.id", ondelete="RESTRICT"), nullable=False
    )
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    node_id: Mapped[int] = mapped_column(
        ForeignKey("f04_road_nodes.node_id", ondelete="RESTRICT"), nullable=False
    )


class Rider(Base):
    __tablename__ = "f04_riders"
    __table_args__ = (
        CheckConstraint(
            _in_clause("availability_status", RIDER_AVAILABILITY_STATUSES),
            name="ck_f04_rider_avail_status",
        ),
        CheckConstraint(
            _in_clause("operational_status", RIDER_OPERATIONAL_STATUSES),
            name="ck_f04_rider_op_status",
        ),
        CheckConstraint("active_order_count >= 0", name="ck_f04_rider_active_nonneg"),
        CheckConstraint("max_active_orders >= 1", name="ck_f04_rider_max_orders_pos"),
        Index("ix_f04_riders_store", "home_store_id"),
        Index("ix_f04_riders_status", "availability_status", "operational_status"),
    )

    rider_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    home_store_id: Mapped[int] = mapped_column(
        ForeignKey("dark_stores.id", ondelete="RESTRICT"), nullable=False
    )
    current_lat: Mapped[float] = mapped_column(Float, nullable=False)
    current_lon: Mapped[float] = mapped_column(Float, nullable=False)
    current_node_id: Mapped[int | None] = mapped_column(
        ForeignKey("f04_road_nodes.node_id", ondelete="SET NULL"), nullable=True
    )
    availability_status: Mapped[str] = mapped_column(
        String(24), default="available", nullable=False
    )
    operational_status: Mapped[str] = mapped_column(String(16), default="ok", nullable=False)
    active_order_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    workload_minutes: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    shift_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    shift_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ride_minutes_since_break: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_active_orders: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    home_store = relationship("DarkStore")


class Delivery(Base):
    __tablename__ = "f04_deliveries"
    __table_args__ = (
        CheckConstraint(_in_clause("delivery_status", DELIVERY_STATUSES), name="ck_f04_del_status"),
        CheckConstraint("version >= 1", name="ck_f04_del_version_pos"),
        CheckConstraint("reassignment_count >= 0", name="ck_f04_del_reassign_nonneg"),
        Index(
            "ix_f04_deliveries_active_order_uq",
            "order_id",
            unique=True,
            sqlite_where=text("delivery_status NOT IN ('delivered', 'failed')"),
            postgresql_where=text("delivery_status NOT IN ('delivered', 'failed')"),
        ),
        Index("ix_f04_deliveries_order_id", "order_id"),
        Index("ix_f04_deliveries_assigned_rider", "assigned_rider_id"),
        Index("ix_f04_deliveries_custody_rider", "custody_rider_id"),
        Index("ix_f04_deliveries_status", "delivery_status", "dark_store_id"),
    )

    delivery_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    dark_store_id: Mapped[int] = mapped_column(
        ForeignKey("dark_stores.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_rider_id: Mapped[int | None] = mapped_column(
        ForeignKey("f04_riders.rider_id", ondelete="SET NULL"), nullable=True
    )
    custody_rider_id: Mapped[int | None] = mapped_column(
        ForeignKey("f04_riders.rider_id", ondelete="SET NULL"), nullable=True
    )
    delivery_status: Mapped[str] = mapped_column(String(24), default="packed", nullable=False)
    packed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    promised_delivery_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    original_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_route: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    reassignment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_decision_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    order = relationship("Order")
    dark_store = relationship("DarkStore")
    assigned_rider = relationship("Rider", foreign_keys=[assigned_rider_id])
    custody_rider = relationship("Rider", foreign_keys=[custody_rider_id])


class DeliveryIncident(Base):
    __tablename__ = "f04_delivery_incidents"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_f04_incident_dedupe_key"),
        CheckConstraint(_in_clause("incident_type", INCIDENT_TYPES), name="ck_f04_inc_type"),
        CheckConstraint(_in_clause("severity", INCIDENT_SEVERITIES), name="ck_f04_inc_sev"),
        CheckConstraint(_in_clause("incident_status", INCIDENT_STATUSES), name="ck_f04_inc_status"),
        Index("ix_f04_incidents_status", "incident_status"),
        Index("ix_f04_incidents_rider", "rider_id"),
    )

    incident_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    incident_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    rider_id: Mapped[int | None] = mapped_column(
        ForeignKey("f04_riders.rider_id", ondelete="SET NULL"), nullable=True
    )
    segment_ids: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    location: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    trigger_source: Mapped[str] = mapped_column(String(32), default="event_bus", nullable=False)
    detection_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    incident_status: Mapped[str] = mapped_column(String(24), default="open", nullable=False)

    affected_orders = relationship(
        "IncidentAffectedOrder", back_populates="incident", cascade="all, delete-orphan"
    )


class IncidentAffectedOrder(Base):
    __tablename__ = "f04_incident_affected_orders"
    __table_args__ = (
        UniqueConstraint("incident_id", "order_id", name="uq_f04_inc_affected_order"),
        Index("ix_f04_inc_affected_order_id", "order_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("f04_delivery_incidents.incident_id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    delivery_id: Mapped[int] = mapped_column(
        ForeignKey("f04_deliveries.delivery_id", ondelete="CASCADE"), nullable=False
    )
    impact_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)

    incident = relationship("DeliveryIncident", back_populates="affected_orders")


class RecoveryDecision(Base):
    __tablename__ = "f04_recovery_decisions"
    __table_args__ = (
        CheckConstraint(_in_clause("decision", RECOVERY_DECISIONS), name="ck_f04_rec_decision"),
        Index("ix_f04_rec_decisions_order", "order_id"),
        Index("ix_f04_rec_decisions_incident", "incident_id"),
        Index("ix_f04_rec_decisions_decided_at", "decided_at"),
    )

    decision_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("f04_delivery_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    original_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    best_alternative_eta: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expected_improvement_s: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    candidates_json: Mapped[list | dict] = mapped_column(JSON, default=list, nullable=False)
    chosen_rider_id: Mapped[int | None] = mapped_column(
        ForeignKey("f04_riders.rider_id", ondelete="SET NULL"), nullable=True
    )
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    config_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    decision_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


class ReassignmentHistory(Base):
    __tablename__ = "f04_reassignment_history"
    __table_args__ = (
        CheckConstraint(_in_clause("handover_status", HANDOVER_STATUSES), name="ck_f04_rh_status"),
        Index("ix_f04_reassignment_order", "order_id"),
    )

    reassignment_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    previous_rider_id: Mapped[int | None] = mapped_column(
        ForeignKey("f04_riders.rider_id", ondelete="SET NULL"), nullable=True
    )
    new_rider_id: Mapped[int] = mapped_column(
        ForeignKey("f04_riders.rider_id", ondelete="RESTRICT"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    original_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revised_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expected_improvement: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    handover_location: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    handover_status: Mapped[str] = mapped_column(String(24), default="proposed", nullable=False)
    reassigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class HandoverEvent(Base):
    __tablename__ = "f04_handover_events"
    __table_args__ = (
        CheckConstraint(_in_clause("status", HANDOVER_STATUSES), name="ck_f04_handover_status"),
        Index(
            "ix_f04_handover_active_order_uq",
            "order_id",
            unique=True,
            sqlite_where=text("status NOT IN ('completed', 'aborted')"),
            postgresql_where=text("status NOT IN ('completed', 'aborted')"),
        ),
        Index("ix_f04_handover_order_id", "order_id"),
        Index("ix_f04_handover_status", "status"),
    )

    handover_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    original_rider_id: Mapped[int] = mapped_column(
        ForeignKey("f04_riders.rider_id", ondelete="RESTRICT"), nullable=False
    )
    replacement_rider_id: Mapped[int] = mapped_column(
        ForeignKey("f04_riders.rider_id", ondelete="RESTRICT"), nullable=False
    )
    handover_node_id: Mapped[int] = mapped_column(
        ForeignKey("f04_road_nodes.node_id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), default="proposed", nullable=False)
    original_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    replacement_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    abort_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class EtaLog(Base):
    __tablename__ = "f04_eta_logs"
    __table_args__ = (Index("ix_f04_eta_logs_order", "order_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    predicted_eta: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    traffic_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_disrupted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    mode: Mapped[str] = mapped_column(String(24), default="live", nullable=False)
