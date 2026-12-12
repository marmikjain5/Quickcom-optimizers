from __future__ import annotations

from dataclasses import dataclass

from app.predictions.config import DEFAULT_CONFIG, PredictionConfig


@dataclass(frozen=True)
class LapseResult:
    is_lapsed: bool
    lapse_ratio: float
    reason: str | None


def detect_lapse(
    purchase_count: int,
    days_since_last: int,
    expected_interval: float,
    interval_std: float,
    config: PredictionConfig = DEFAULT_CONFIG,
) -> LapseResult:
    """
    Detect whether a customer has stopped buying a SKU.
    Requires >= 2 prior purchases and elapsed days well beyond expected interval + std window.
    """
    if expected_interval <= 0:
        return LapseResult(is_lapsed=False, lapse_ratio=0.0, reason=None)

    ratio = days_since_last / expected_interval
    if purchase_count < 2:
        return LapseResult(is_lapsed=False, lapse_ratio=ratio, reason=None)

    threshold_days = max(
        expected_interval * config.lapse_interval_multiplier,
        expected_interval + max(config.lapse_min_days_over_window, 2.5 * max(interval_std, 1.0)),
    )

    if days_since_last > threshold_days:
        return LapseResult(
            is_lapsed=True,
            lapse_ratio=ratio,
            reason=f"no purchase in {days_since_last} days ({ratio:.1f}x expected {expected_interval:.1f}d interval)",
        )

    return LapseResult(is_lapsed=False, lapse_ratio=ratio, reason=None)
