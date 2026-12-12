"""Configuration constants for Feature 04 delivery monitoring, recovery, and simulation."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from app.shared_config import SHARED_CONFIG


TRAFFIC_MULTIPLIERS: dict[str, float] = {
    "normal": 1.0,
    "moderate": 1.3,
    "heavy": 1.8,
    "severe": 2.5,
    "restricted": 2.0,
    "construction": 2.2,
}

ROAD_STATUSES = (
    "normal",
    "moderate",
    "heavy",
    "severe",
    "restricted",
    "construction",
    "blocked",
)

RIDER_AVAILABILITY_STATUSES = (
    "available",
    "assigned",
    "en_route",
    "delivering",
    "completing_existing",
    "unavailable",
    "on_break",
    "offline",
)

RIDER_OPERATIONAL_STATUSES = ("ok", "breakdown", "blocked")

DELIVERY_STATUSES = (
    "packed",
    "assigned",
    "en_route",
    "at_handover",
    "delivered",
    "failed",
    "escalated",
)

INCIDENT_TYPES = (
    "heavy_traffic",
    "road_closure",
    "construction",
    "breakdown",
    "rider_unavailable",
    "rider_shortage",
)

INCIDENT_SEVERITIES = ("low", "medium", "high", "critical")

INCIDENT_STATUSES = (
    "open",
    "recovering",
    "recovered",
    "partially_recovered",
    "escalated",
    "resolved",
)

RECOVERY_DECISIONS = ("keep", "reroute", "reassign", "handover_alt", "escalate")

HANDOVER_STATUSES = (
    "proposed",
    "rider_notified",
    "original_confirmed",
    "replacement_confirmed",
    "completed",
    "aborted",
)


@dataclass(frozen=True)
class DeliveryConfig:
    # Alignment with SharedWorldConfig (Feature 02 & Feature 04 parity)
    sla_minutes: float = SHARED_CONFIG.sla_minutes
    pick_pack_minutes: float = SHARED_CONFIG.pick_pack_minutes

    # Road & speed safety cap
    max_rider_speed_kmph: float = SHARED_CONFIG.max_rider_speed_kmph
    arterial_speed_kmph: float = 28.0  # capped to max_rider_speed_kmph
    local_speed_kmph: float = 20.0
    grid_rows: int = 15
    grid_cols: int = 16  # 15 * 16 = 240 nodes per store zone (1,200 total)
    grid_spacing_m: float = 175.0

    # Rider fleet & safety constraints (HARD constraints, never a score term)
    total_riders_normal: int = SHARED_CONFIG.total_riders_normal
    total_riders_shortage: int = SHARED_CONFIG.total_riders_shortage
    max_shift_minutes: float = SHARED_CONFIG.max_shift_minutes
    break_after_minutes: float = SHARED_CONFIG.break_after_minutes
    break_duration_minutes: float = SHARED_CONFIG.break_duration_minutes
    max_active_orders: int = SHARED_CONFIG.max_active_orders
    min_shift_remaining_for_reassign_min: float = 20.0
    break_buffer_min: float = 10.0

    # Monitoring & detection
    detection_sweep_interval_s: float = 15.0
    lateness_trigger_s: float = 45.0
    breach_prob_trigger: float = 0.35
    incident_dedupe_bucket_s: int = 120

    # Recovery engine parameters
    candidate_shortlist_k: int = 8
    handover_overhead_s: float = 45.0
    min_improvement_s: float = 120.0
    min_improvement_pct: float = 0.15
    near_complete_s: float = 120.0
    max_reassignments: int = 1
    decision_cooldown_s: float = 90.0
    displacement_tolerance_s: float = 120.0
    handover_confirm_timeout_s: float = 90.0

    # Multi-factor recovery score weights (lower is better)
    w_time: float = 1.0
    w_breach: float = 1.0
    breach_penalty: float = 300.0
    w_handover: float = 1.0
    handover_cost_weight: float = 30.0
    w_workload: float = 25.0
    w_displace: float = 1.5
    w_travel: float = 12.0

    # Shared cost model across BASELINE, REROUTE_ONLY, PROPOSED, and COMBINED (INR)
    base_delivery_cost_inr: float = SHARED_CONFIG.base_delivery_cost_inr
    cost_per_km_inr: float = SHARED_CONFIG.cost_per_km_inr
    handover_cost_inr: float = SHARED_CONFIG.handover_cost_inr
    escalation_ops_cost_inr: float = SHARED_CONFIG.escalation_ops_cost_inr
    operator_rescue_cost_inr: float = SHARED_CONFIG.operator_rescue_cost_inr
    sla_breach_penalty_inr: float = SHARED_CONFIG.sla_breach_penalty_inr

    # Baseline rescue delay for broken/unavailable rider custody orders (seconds)
    baseline_rescue_delay_s: float = 900.0  # 15 minutes default (sensitivity: 5/15/30 min)

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


DEFAULT_CONFIG = DeliveryConfig()
