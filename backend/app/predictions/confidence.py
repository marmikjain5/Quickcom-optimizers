from __future__ import annotations

import math
from dataclasses import dataclass

from app.predictions.config import DEFAULT_CONFIG, PredictionConfig


@dataclass(frozen=True)
class ConfidenceResult:
    score: float
    label: str
    components: dict[str, float]


def compute_confidence(
    purchase_count: int,
    cv_interval: float,
    days_since_last: int,
    expected_interval: float,
    changepoint_ratio: float,
    is_lapsed: bool,
    config: PredictionConfig = DEFAULT_CONFIG,
) -> ConfidenceResult:
    """
    Transparent, deterministic 4-factor confidence scorer in [0, 1].
    Factors:
      - history_depth: saturating function of purchase_count
      - consistency: 1 - normalized interval CV
      - recency: decays when elapsed days exceed expected interval
      - stability: penalizes abrupt recent frequency shifts
    """
    if purchase_count <= 1:
        depth = 0.15 if purchase_count == 1 else 0.0
        consistency = 0.25
        recency = 0.50
        stability = 0.50
        raw = (
            config.weight_history_depth * depth
            + config.weight_consistency * consistency
            + config.weight_recency * recency
            + config.weight_stability * stability
        )
        score = min(raw, config.low_history_confidence_cap)
    elif purchase_count == 2:
        depth = 1.0 - math.exp(-1.0 / config.history_saturation_k)
        consistency = 0.55
        overdue = max(0.0, (days_since_last - expected_interval) / max(expected_interval, 1.0))
        recency = math.exp(-overdue)
        stability = 0.70
        raw = (
            config.weight_history_depth * depth
            + config.weight_consistency * consistency
            + config.weight_recency * recency
            + config.weight_stability * stability
        )
        score = min(raw, config.two_purchase_confidence_cap)
    else:
        depth = 1.0 - math.exp(-max(0, purchase_count - 1) / config.history_saturation_k)
        consistency = max(0.0, 1.0 - min(cv_interval, 1.0))
        overdue = max(0.0, (days_since_last - expected_interval) / max(expected_interval, 1.0))
        recency = math.exp(-0.85 * overdue)
        stability = max(0.0, 1.0 - min(changepoint_ratio, 1.0))
        score = (
            config.weight_history_depth * depth
            + config.weight_consistency * consistency
            + config.weight_recency * recency
            + config.weight_stability * stability
        )

    if is_lapsed:
        score = min(score * config.lapse_confidence_decay, 0.20)

    score = round(max(0.0, min(1.0, score)), 4)

    if score >= config.confidence_high_threshold:
        label = "high"
    elif score >= config.confidence_medium_threshold:
        label = "medium"
    else:
        label = "low"

    return ConfidenceResult(
        score=score,
        label=label,
        components={
            "history_depth": round(depth, 3),
            "consistency": round(consistency, 3),
            "recency": round(recency, 3),
            "stability": round(stability, 3),
        },
    )
