"""Priority delivery: per-store rolling cap and SLA/cost-aware dispatch decision.

Two ways to honour a priority order (proposal brief, section 3A):

(a) ``FIRST_IN_BATCH``  - the order jumps to the head of its store queue and is the *first drop*
                          of the next trip leaving the store (shares the trip, cheap).
(b) ``DEDICATED``       - the nearest free, safety-eligible rider (e.g. idle at a same-city store)
                          is sent for this order alone (fast when the home store has no free rider,
                          but costs a deadhead + a separate trip).

The choice compares predicted delivery time against the SLA and the marginal cost of each option.
If no option is safe (shift/break/workload limits), the order is never forced onto a rider: it waits
at the head of the queue (``WAIT_FIRST_IN_QUEUE``) and is re-evaluated on the next tick.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Literal

from app.gate_pickup.config import DEFAULT_GATE_PICKUP_CONFIG, GatePickupConfig

OptionKind = Literal["FIRST_IN_BATCH", "DEDICATED"]
DecisionAction = Literal["FIRST_IN_BATCH", "DEDICATED", "WAIT_FIRST_IN_QUEUE"]


class PriorityCapTracker:
    """Rolling-window cap: priority orders may be at most ``priority_cap_pct`` of a store's orders.

    ``priority_cap_min_orders`` always allows a handful per window so quiet hours are not starved.
    """

    def __init__(self, config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG) -> None:
        self.config = config
        self._orders: dict[int, deque[tuple[float, bool]]] = {}

    def _window(self, store_id: int, now_min: float) -> deque[tuple[float, bool]]:
        dq = self._orders.setdefault(store_id, deque())
        horizon = now_min - self.config.priority_cap_window_min
        while dq and dq[0][0] < horizon:
            dq.popleft()
        return dq

    def allowed_now(self, store_id: int, now_min: float) -> int:
        dq = self._window(store_id, now_min)
        total_incl_new = len(dq) + 1
        return max(
            self.config.priority_cap_min_orders,
            int(math.floor(total_incl_new * self.config.priority_cap_pct / 100.0)),
        )

    def priority_in_window(self, store_id: int, now_min: float) -> int:
        return sum(1 for _, p in self._window(store_id, now_min) if p)

    def try_accept(self, store_id: int, now_min: float, wants_priority: bool) -> bool:
        """Record an order; returns True iff it is accepted as priority."""
        accepted = False
        if wants_priority:
            accepted = self.priority_in_window(store_id, now_min) < self.allowed_now(store_id, now_min)
        self._window(store_id, now_min).append((now_min, accepted))
        return accepted


@dataclass(frozen=True)
class PriorityOption:
    kind: OptionKind
    rider_id: int | None
    predicted_delivery_min: float
    marginal_cost_inr: float
    safe: bool
    dispatch_now: bool
    note: str = ""


@dataclass(frozen=True)
class PriorityDecision:
    action: DecisionAction
    rider_id: int | None
    predicted_delivery_min: float
    marginal_cost_inr: float
    reason: str


def decide_priority_dispatch(
    *,
    promised_min: float,
    options: list[PriorityOption],
    sla_breach_penalty_inr: float,
    config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG,
) -> PriorityDecision:
    """Pick the cheapest option that keeps the SLA; otherwise the fastest worthwhile one.

    1. Discard unsafe options (they would break shift, break or workload limits).
    2. If any safe option meets ``promised_min - sla_buffer_min``: take the cheapest of those
       (ties -> earliest). First-in-batch normally wins here because it shares a trip.
    3. Otherwise take the fastest safe option if it saves at least ``dedicated_min_saving_min``
       versus the cheapest one and its extra cost is covered by the fee plus the SLA penalty it
       avoids; else the cheapest.
    4. No safe option -> wait at the head of the queue (never force an unsafe assignment).
    """
    safe = [o for o in options if o.safe and math.isfinite(o.predicted_delivery_min)]
    if not safe:
        return PriorityDecision("WAIT_FIRST_IN_QUEUE", None, math.inf, 0.0, "no_safe_option")

    target = promised_min - config.sla_buffer_min
    meeting = [o for o in safe if o.predicted_delivery_min <= target]
    if meeting:
        best = min(meeting, key=lambda o: (o.marginal_cost_inr, o.predicted_delivery_min))
        reason = "cheapest_option_meeting_sla"
    else:
        cheapest = min(safe, key=lambda o: (o.marginal_cost_inr, o.predicted_delivery_min))
        fastest = min(safe, key=lambda o: (o.predicted_delivery_min, o.marginal_cost_inr))
        saving = cheapest.predicted_delivery_min - fastest.predicted_delivery_min
        extra_cost = fastest.marginal_cost_inr - cheapest.marginal_cost_inr
        avoids_breach = fastest.predicted_delivery_min <= promised_min < cheapest.predicted_delivery_min
        budget = config.priority_fee_inr + (sla_breach_penalty_inr if avoids_breach else 0.0)
        if fastest is not cheapest and saving >= config.dedicated_min_saving_min and extra_cost <= budget:
            best = fastest
            reason = "fastest_option_worth_extra_cost"
        else:
            best = cheapest
            reason = "sla_unreachable_cheapest_option"

    if best.kind == "FIRST_IN_BATCH" and not best.dispatch_now:
        # Next home rider is still out: hold at head of queue; re-evaluated every tick.
        return PriorityDecision(
            "WAIT_FIRST_IN_QUEUE", best.rider_id, best.predicted_delivery_min, best.marginal_cost_inr, reason
        )
    return PriorityDecision(best.kind, best.rider_id, best.predicted_delivery_min, best.marginal_cost_inr, reason)
