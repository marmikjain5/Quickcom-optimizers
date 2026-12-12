"""Canonical shared platform configuration used across Feature 02 and Feature 04.

Holds the unified SLA, pick/pack timing, speed safety cap, fleet & shift parameters,
and single cost model (delivery + km + replenishment + holding + wastage + handover).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SharedWorldConfig:
    # Delivery & service promises
    sla_minutes: float = 10.0
    pick_pack_minutes: float = 1.4

    # Fleet & shift safety limits (canonical 40 normal / 30 shortage across 5 stores)
    total_riders_normal: int = 40
    total_riders_shortage: int = 30
    max_shift_minutes: float = 540.0  # 9 hours max
    shift_starts_pool: tuple[float, ...] = (0.0, 180.0, 380.0, 380.0)
    break_after_minutes: float = 240.0  # mandatory 30m break after 4h riding
    break_duration_minutes: float = 30.0
    max_active_orders: int = 2
    max_rider_speed_kmph: float = 25.0  # hard urban speed cap

    # Feature 02 inventory supplier lead times
    proactive_order_minute: float = -120.0  # 05:00 AM pre-opening
    normal_lead_time_min: float = 180.0
    disruption_lead_time_min: float = 360.0

    # ONE unified cost model (INR, strict parity across all modes)
    base_delivery_cost_inr: float = 20.0
    cost_per_km_inr: float = 5.0
    restock_drop_fee_inr: float = 24.0
    stockout_split_penalty_inr: float = 12.0
    holding_cost_rate_per_day: float = 0.008
    wholesale_cost_ratio: float = 0.72
    handover_cost_inr: float = 10.0
    escalation_ops_cost_inr: float = 35.0
    operator_rescue_cost_inr: float = 45.0
    sla_breach_penalty_inr: float = 15.0


SHARED_CONFIG = SharedWorldConfig()
