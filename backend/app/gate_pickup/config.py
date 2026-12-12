"""Feature 06 configuration: feature flag, priority fee/cap, handover distributions, code rules.

Every knob lives here so the simulator, API and tests read one source of truth. Values are
simulation assumptions (no real payments, riders or hardware) and are documented in
``docs/feature-06/README.md``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from typing import Literal

from app.shared_config import SHARED_CONFIG

CodeMode = Literal["simulation", "production"]

FLAG_ENV_VAR = "ENABLE_PRIORITY_GATE_PICKUP"


def flag_enabled_from_env(default: bool = False) -> bool:
    """Read the ``ENABLE_PRIORITY_GATE_PICKUP`` flag (1/true/yes/on => enabled)."""
    raw = os.environ.get(FLAG_ENV_VAR)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class UniformRange:
    """Inclusive uniform distribution in minutes."""

    low: float
    high: float

    def mean(self) -> float:
        return (self.low + self.high) / 2.0


@dataclass(frozen=True)
class GatePickupConfig:
    # ---- Feature flag -------------------------------------------------------------------
    enabled: bool = False

    # ---- Priority delivery ----------------------------------------------------------------
    priority_fee_inr: float = 25.0
    # Cap: at most this share of a store's orders in the rolling window may be priority.
    priority_cap_pct: float = 10.0
    priority_cap_window_min: float = 60.0
    # Small stores/early morning: always allow at least this many priority orders per window.
    priority_cap_min_orders: int = 2
    # Base probability a customer opts for priority; multiplied at peaks / for urgent items.
    priority_base_prob: float = 0.05
    priority_peak_multiplier: float = 2.0
    priority_urgent_multiplier: float = 3.0
    urgent_categories: tuple[str, ...] = ("personal_care", "pharmacy", "baby_care")
    # Peak windows (sim minutes from 07:00) where customers are more likely to pay for priority.
    peak_windows: tuple[tuple[float, float], ...] = ((660.0, 780.0),)
    # A dedicated rider is only used when it beats first-in-batch by at least this margin.
    dedicated_min_saving_min: float = 2.0
    # Keep this buffer (minutes) before the SLA when judging whether first-in-batch is safe.
    sla_buffer_min: float = 1.0

    # ---- Society gate pickup ------------------------------------------------------------------
    gate_pickup_prob: float = 0.35
    # Last-50-metres rider handover time per stop type.
    doorstep_handover: UniformRange = UniformRange(3.0, 6.0)  # walk-in, lift, door wait
    open_street_handover: UniformRange = UniformRange(1.0, 2.0)  # independent houses
    gate_handover: UniformRange = UniformRange(0.5, 1.5)  # parcel(s) to guard desk
    gate_extra_parcel_min: float = 0.25  # each additional parcel at the same gate stop
    # Customer walks down to collect: NOT rider time, reported separately.
    collect_median_min: float = 10.0
    collect_sigma: float = 0.8
    never_collect_prob: float = 0.015
    wrong_code_once_prob: float = 0.05
    wrong_code_lockout_prob: float = 0.004

    # ---- Society world model --------------------------------------------------------------------
    society_block_m: float = 525.0
    gated_society_prob: float = 0.6
    guard_desk_prob: float = 0.85
    desk_closure_prob: float = 0.10
    desk_closure_window: tuple[float, float] = (360.0, 420.0)  # 13:00-14:00 lunch break
    in_society_walk_median_min: float = 2.0

    # ---- Verification codes --------------------------------------------------------------------
    code_mode: CodeMode = "simulation"
    code_length: int = 4
    code_expiry_min: float = 120.0
    code_max_failed_attempts: int = 3

    # ---- Batching / trips (Proposal #1 limits reused) ---------------------------------------------
    max_orders_per_trip: int = 4
    max_trip_weight_kg: float = 12.0
    baseline_max_orders_per_trip: int = SHARED_CONFIG.max_active_orders
    planner_queue_window: int = 40
    default_unit_weight_kg: float = 0.6

    # ---- Fleet & world for the Feature 06 simulator --------------------------------------------
    # Fleet sized for a physical last-50-metres model (doorstep time + ride back to store).
    riders_per_store: int = 24
    shift_starts_pool: tuple[float, ...] = (
        0.0, 0.0, 60.0, 120.0, 180.0, 240.0, 300.0, 360.0, 390.0, 390.0, 420.0, 420.0,
    )
    # Idle riders this close to the break limit take their mandatory break early.
    early_break_margin_min: float = 15.0
    rain_window: tuple[float, float] = (600.0, 720.0)  # 17:00-19:00, overlaps evening surge
    rain_travel_multiplier: float = 1.35
    cancel_prob: float = 0.004

    # ---- Costs (shared INR model + Feature 06 extras) -------------------------------------------
    locked_code_ops_cost_inr: float = SHARED_CONFIG.escalation_ops_cost_inr
    gate_handover_fee_inr: float = 0.0

    category_weight_kg: dict[str, float] = field(
        default_factory=lambda: {
            "staples": 1.0,
            "beverages": 0.9,
            "dairy": 0.6,
            "produce": 0.7,
            "household_cleaning": 0.9,
            "eggs_protein": 0.6,
            "bakery": 0.4,
            "snacks": 0.25,
            "personal_care": 0.3,
            "seasonal": 0.4,
        }
    )

    def with_overrides(self, **kwargs) -> "GatePickupConfig":
        return replace(self, **kwargs)


CODE_MODE_ENV_VAR = "GATE_CODE_MODE"


def load_config(**overrides) -> GatePickupConfig:
    """Default config with the feature flag (and optional code mode) taken from the environment."""
    mode = os.environ.get(CODE_MODE_ENV_VAR, "simulation").strip().lower()
    cfg = GatePickupConfig(
        enabled=flag_enabled_from_env(),
        code_mode="production" if mode == "production" else "simulation",
    )
    return cfg.with_overrides(**overrides) if overrides else cfg


DEFAULT_GATE_PICKUP_CONFIG = GatePickupConfig()
