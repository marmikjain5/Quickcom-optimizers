"""Pydantic request and response schemas for Feature 04 delivery operations APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RiderOut(BaseModel):
    rider_id: int
    name: str
    home_store_id: int
    home_store_code: str | None = None
    current_lat: float
    current_lon: float
    current_node_id: int | None
    availability_status: str
    operational_status: str
    active_order_count: int
    workload_minutes: float
    shift_start: datetime
    shift_end: datetime
    ride_minutes_since_break: float
    max_active_orders: int


class ActiveDeliveryOut(BaseModel):
    delivery_id: int
    order_id: int
    customer_id: int | None = None
    customer_name: str | None = None
    dark_store_id: int
    store_code: str | None = None
    assigned_rider_id: int | None
    custody_rider_id: int | None
    custody_rider_name: str | None = None
    delivery_status: str
    packed_at: datetime
    dispatched_at: datetime | None
    promised_delivery_at: datetime
    current_eta: datetime | None
    original_eta: datetime | None
    eta_seconds_remaining: float | None = None
    sla_seconds_remaining: float | None = None
    is_at_risk: bool = False
    current_route: list[int]
    route_coords: list[list[float]] = Field(default_factory=list)
    customer_lat: float | None = None
    customer_lon: float | None = None
    progress: float
    version: int
    reassignment_count: int


class IncidentCreateRequest(BaseModel):
    incident_type: str = Field(
        ...,
        pattern="^(heavy_traffic|road_closure|construction|breakdown|rider_unavailable|rider_shortage)$",
    )
    rider_id: int | None = None
    segment_ids: list[int] = Field(default_factory=list)
    severity: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    duration_minutes: float = Field(default=15.0, ge=1.0, le=240.0)
    road_status: str | None = Field(
        default=None,
        pattern="^(moderate|heavy|severe|restricted|construction|blocked)$",
    )
    auto_recover: bool = True


class IncidentOut(BaseModel):
    incident_id: int
    dedupe_key: str
    incident_type: str
    severity: str
    rider_id: int | None
    segment_ids: list[int]
    location: dict[str, Any]
    trigger_source: str
    detection_latency_ms: float
    detected_at: datetime
    occurred_at: datetime
    resolved_at: datetime | None
    incident_status: str
    affected_order_ids: list[int] = Field(default_factory=list)


class CandidateScoreOut(BaseModel):
    rider_id: int
    rider_name: str
    handover_node_id: int
    t_orig_to_handover_s: float | None
    t_repl_to_handover_s: float | None
    t_handover_to_customer_s: float | None
    post_handover_eta_s: float | None
    expected_improvement_s: float
    extra_rider_km: float
    delay_imposed_s: float
    p_breach: float
    eligible: bool
    ineligible_reason: str | None
    score_breakdown: dict[str, float]
    total_score: float | None
    is_alternative_handover: bool


class EvaluateReassignmentOut(BaseModel):
    order_id: int
    decision: str
    chosen_rider_id: int | None
    handover_node_id: int | None
    new_route: list[int]
    original_keep_eta_s: float | None
    original_reroute_eta_s: float | None
    best_alternative_eta_s: float | None
    expected_improvement_s: float
    reason_text: str
    decision_latency_ms: float
    breach_in_progress: bool
    candidates: list[CandidateScoreOut]


class ReassignRequest(BaseModel):
    replacement_rider_id: int | None = None
    handover_node_id: int | None = None
    incident_id: int | None = None
    override_escalated: bool = False
    reason: str | None = None


class ConfirmHandoverRequest(BaseModel):
    handover_id: int | None = None
    actor: str = Field(default="both", pattern="^(original|replacement|both|abort)$")
    abort_reason: str | None = None


class HandoverOut(BaseModel):
    handover_id: int
    order_id: int
    original_rider_id: int
    replacement_rider_id: int
    handover_node_id: int
    status: str
    original_confirmed_at: datetime | None
    replacement_confirmed_at: datetime | None
    completed_at: datetime | None
    abort_reason: str | None
    updated_custody_rider_id: int | None = None
    updated_eta: datetime | None = None
    delivery_status: str | None = None


class ReassignmentHistoryOut(BaseModel):
    reassignment_id: int
    order_id: int
    previous_rider_id: int | None
    new_rider_id: int
    reason: str
    original_eta: datetime | None
    revised_eta: datetime | None
    expected_improvement: float
    handover_location: dict[str, Any] | None
    handover_status: str
    reassigned_at: datetime


class RecoveryDecisionOut(BaseModel):
    decision_id: int
    incident_id: int | None
    order_id: int
    decided_at: datetime
    decision: str
    original_eta: datetime | None
    best_alternative_eta: datetime | None
    expected_improvement_s: float
    candidates_json: list[dict[str, Any]] | dict[str, Any]
    chosen_rider_id: int | None
    reason_text: str
    decision_latency_ms: float


class RecoveryAnalyticsOut(BaseModel):
    total_disruptions: int
    open_incidents: int
    orders_affected: int
    orders_recovered: int
    recovery_rate_pct: float
    sla_breaches: int
    avg_detection_latency_ms: float
    avg_decision_latency_ms: float
    avg_eta_improvement_s: float
    total_reassignments: int
    active_deliveries_count: int
    escalated_count: int
    rider_workloads: list[dict[str, Any]]
    decision_breakdown: dict[str, int]


class SegmentStatusRequest(BaseModel):
    road_status: str = Field(
        ...,
        pattern="^(normal|moderate|heavy|severe|restricted|construction|blocked)$",
    )
    traffic_multiplier: float | None = Field(default=None, ge=1.0, le=10.0)


class NetworkSegmentOut(BaseModel):
    segment_id: int
    from_node: int
    to_node: int
    from_lat: float
    from_lon: float
    to_lat: float
    to_lon: float
    length_m: float
    base_speed_kmph: float
    road_type: str
    road_status: str
    traffic_multiplier: float
    is_blocked: bool


class NetworkOut(BaseModel):
    stores: list[dict[str, Any]]
    nodes: list[dict[str, Any]]
    segments: list[NetworkSegmentOut]
    traffic_version: int


class LiveSimStartRequest(BaseModel):
    scenario: str = Field(
        default="heavy_traffic",
        pattern="^(normal|heavy_traffic|vehicle_breakdown|road_closure|rider_shortage|multi_disruption|demo)$",
    )
    seed: int = 42
    speed_factor: float = Field(default=10.0, ge=1.0, le=120.0)


class ScenarioRunRequest(BaseModel):
    scenario: str = Field(
        default="multi_disruption",
        pattern="^(all|normal|heavy_traffic|vehicle_breakdown|road_closure|rider_shortage|multi_disruption)$",
    )
    seed: int = 42
    modes: list[str] = Field(default_factory=lambda: ["baseline", "reroute_only", "proposed"])
    rescue_delay_minutes: float = Field(default=15.0, ge=1.0, le=60.0)
