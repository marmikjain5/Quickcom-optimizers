"""Cost accounting for Feature 06 on the shared INR cost model.

Per served order (identical rule in every mode, from ``SHARED_CONFIG`` via ``DeliveryConfig``):
``base + km * per_km + handovers * handover + escalation? + rescues * rescue + breach? * penalty``.

Feature 06 adds:
- ops cost for every gate code flagged for ops (LOCKED after wrong attempts, or EXPIRED parcels
  left at the gate),
- an optional per-parcel gate handover fee (default 0),
- priority fee REVENUE, reported separately so cost per order is shown both gross and net of the
  fee (does the fee pay for the extra rider cost?).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig
from app.gate_pickup.config import DEFAULT_GATE_PICKUP_CONFIG, GatePickupConfig


@dataclass(frozen=True)
class OrderCostInput:
    km: float
    on_time: bool
    handovers: int = 0
    rescues: int = 0
    escalated: bool = False
    is_priority: bool = False
    is_gate_pickup: bool = False


@dataclass(frozen=True)
class CostSummary:
    total_cost_inr: float
    priority_revenue_inr: float
    served_orders: int
    cost_per_order_inr: float
    cost_per_order_net_inr: float


def order_cost_inr(o: OrderCostInput, dc: DeliveryConfig = DEFAULT_CONFIG, config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG) -> float:
    return (
        dc.base_delivery_cost_inr
        + o.km * dc.cost_per_km_inr
        + o.handovers * dc.handover_cost_inr
        + (dc.escalation_ops_cost_inr if o.escalated else 0.0)
        + o.rescues * dc.operator_rescue_cost_inr
        + (0.0 if o.on_time else dc.sla_breach_penalty_inr)
        + (config.gate_handover_fee_inr if o.is_gate_pickup else 0.0)
    )


def summarize_costs(
    served: list[OrderCostInput],
    *,
    unattributed_km: float = 0.0,
    ops_flagged_codes: int = 0,
    dc: DeliveryConfig = DEFAULT_CONFIG,
    config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG,
) -> CostSummary:
    """``unattributed_km``: km ridden for cancelled orders or empty legs (still paid for)."""
    total = sum(order_cost_inr(o, dc, config) for o in served)
    total += unattributed_km * dc.cost_per_km_inr
    total += ops_flagged_codes * config.locked_code_ops_cost_inr
    revenue = sum(config.priority_fee_inr for o in served if o.is_priority)
    n = max(1, len(served))
    return CostSummary(
        total_cost_inr=round(total, 2),
        priority_revenue_inr=round(revenue, 2),
        served_orders=len(served),
        cost_per_order_inr=round(total / n, 2),
        cost_per_order_net_inr=round((total - revenue) / n, 2),
    )
