from dataclasses import dataclass


@dataclass(frozen=True)
class PredictionConfig:
    """Central configuration constants for Feature 02 prediction, reminders, and forecasts."""

    model_version: str = "f02-baseline-v1.0"
    ml_model_version: str = "f02-hgb-v1.0"

    # Interval estimation
    ewm_half_life_purchases: float = 3.0
    ewm_blend_weight: float = 0.65  # 65% EWM, 35% median
    outlier_mad_z_threshold: float = 3.0
    min_intervals_for_outlier_filter: int = 4
    changepoint_recent_n: int = 3
    changepoint_ratio_threshold: float = 0.30
    changepoint_recent_weight: float = 0.85
    min_window_half_width_days: float = 0.5

    # Confidence weights (must sum to 1.0)
    weight_history_depth: float = 0.30
    weight_consistency: float = 0.30
    weight_recency: float = 0.25
    weight_stability: float = 0.15
    history_saturation_k: float = 4.0

    # Confidence thresholds & fallback caps
    confidence_high_threshold: float = 0.70
    confidence_medium_threshold: float = 0.40
    two_purchase_confidence_cap: float = 0.35
    low_history_confidence_cap: float = 0.20
    default_fallback_interval_days: float = 14.0

    # Lapse detection
    lapse_interval_multiplier: float = 2.5
    lapse_min_days_over_window: float = 3.0
    lapse_confidence_decay: float = 0.15

    # Reminders
    reminder_lead_days: int = 1  # today or tomorrow (0..1 days ahead)
    reminder_min_confidence: float = 0.40
    low_stock_threshold_multiplier: float = 1.0  # <= safety_stock -> low_stock

    # Inventory forecasting
    trailing_unpredicted_window_days: int = 14
    unpredicted_baseline_weight: float = 0.25
    wastage_horizon_fraction_max: float = 0.50

    # ML challenger
    ml_activation_margin: float = 0.01  # Must beat baseline F1/MAE cleanly to take active slot


DEFAULT_CONFIG = PredictionConfig()
