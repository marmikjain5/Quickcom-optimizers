"""Core Feature 04 Recovery Decision Engine (shared by live API and simulator)."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Iterable, Sequence

from sqlalchemy.orm import Session

from app.delivery.config import DEFAULT_CONFIG, DeliveryConfig
from app.delivery.eta import (
    breach_probability,
    compute_route_eta_s,
    current_node_on_route,
    estimate_congestion_factor,
)
from app.delivery.fleet import RiderRuntime, is_eligible_for_recovery
from app.delivery.models import Delivery, DeliveryIncident, RecoveryDecision, Rider
from app.delivery.roadnet import CityRoadGraph, haversine_m


@dataclass
class DeliveryEvalContext:
    order_id: int
    dark_store_id: int
    custody_rider_id: int | None
    customer_node_id: int
    current_route: list[int]
    progress: float
    reassignment_count: int
    last_decision_at_s: float | None
    promised_at_s: float
    original_eta_s: float
    rider_commitment_delay_s: dict[int, float] = field(default_factory=dict)


@dataclass
class CandidateEval:
    rider_id: int
    rider_name: str
    handover_node_id: int
    t_orig_to_handover_s: float
    t_repl_to_handover_s: float
    t_handover_to_customer_s: float
    post_handover_eta_s: float
    expected_improvement_s: float
    extra_rider_km: float
    delay_imposed_s: float
    p_breach: float
    eligible: bool
    ineligible_reason: str | None
    score_breakdown: dict[str, float]
    total_score: float
    is_alternative_handover: bool = False

    def to_dict(self) -> dict:
        return {
            "rider_id": self.rider_id,
            "rider_name": self.rider_name,
            "handover_node_id": self.handover_node_id,
            "t_orig_to_handover_s": round(self.t_orig_to_handover_s, 2)
            if math.isfinite(self.t_orig_to_handover_s)
            else None,
            "t_repl_to_handover_s": round(self.t_repl_to_handover_s, 2)
            if math.isfinite(self.t_repl_to_handover_s)
            else None,
            "t_handover_to_customer_s": round(self.t_handover_to_customer_s, 2)
            if math.isfinite(self.t_handover_to_customer_s)
            else None,
            "post_handover_eta_s": round(self.post_handover_eta_s, 2)
            if math.isfinite(self.post_handover_eta_s)
            else None,
            "expected_improvement_s": round(self.expected_improvement_s, 2),
            "extra_rider_km": round(self.extra_rider_km, 3),
            "delay_imposed_s": round(self.delay_imposed_s, 2),
            "p_breach": round(self.p_breach, 4),
            "eligible": self.eligible,
            "ineligible_reason": self.ineligible_reason,
            "score_breakdown": {k: round(v, 3) for k, v in self.score_breakdown.items()},
            "total_score": round(self.total_score, 3) if math.isfinite(self.total_score) else None,
            "is_alternative_handover": self.is_alternative_handover,
        }


@dataclass
class RecoveryResult:
    order_id: int
    decision: str  # keep | reroute | reassign | handover_alt | escalate
    chosen_rider_id: int | None
    handover_node_id: int | None
    new_route: list[int]
    original_keep_eta_s: float
    original_reroute_eta_s: float
    best_alternative_eta_s: float | None
    expected_improvement_s: float
    reason_text: str
    decision_latency_ms: float
    breach_in_progress: bool
    candidates: list[CandidateEval]


def _candidate_rendezvous_nodes(
    graph: CityRoadGraph,
    orig_node: int,
    customer_node: int,
    current_route: Sequence[int],
    progress: float,
    orig_stationary: bool,
) -> list[int]:
    if orig_stationary:
        return [orig_node]

    candidates: list[int] = [orig_node]
    if current_route and len(current_route) >= 2:
        start_idx = min(len(current_route) - 1, max(0, int(progress * (len(current_route) - 1))))
        rem_nodes = [int(n) for n in current_route[start_idx : len(current_route) - 1]]
        for nid in rem_nodes[:4]:
            if nid not in candidates and nid != customer_node:
                candidates.append(nid)

    # Also add non-blocked neighbor junctions of orig_node for alternative handover retries
    if orig_node in graph._graph:
        for nbr in list(graph._graph.neighbors(orig_node))[:4]:
            if nbr not in candidates and nbr != customer_node:
                candidates.append(int(nbr))
    return candidates[:6]


def evaluate_recovery(
    graph: CityRoadGraph,
    ctx: DeliveryEvalContext,
    riders: Sequence[RiderRuntime],
    now_s: float,
    *,
    excluded_rider_ids: set[int] | None = None,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> RecoveryResult:
    """Evaluate keep vs reroute vs reassign/handover_alt vs escalate using KNOWN state only."""
    t0 = time.perf_counter()
    excluded = excluded_rider_ids or set()
    rider_by_id = {r.rider_id: r for r in riders}
    orig_rider = rider_by_id.get(ctx.custody_rider_id) if ctx.custody_rider_id else None

    orig_node = (
        orig_rider.current_node_id
        if (orig_rider is not None and orig_rider.current_node_id is not None)
        else (current_node_on_route(ctx.current_route, ctx.progress) or graph.store_hub_nodes.get(ctx.dark_store_id))
    )
    if orig_node is None:
        orig_node = next(iter(graph.nodes))

    orig_stationary = (
        orig_rider is None
        or orig_rider.operational_status != "ok"
        or orig_rider.availability_status in ("unavailable", "offline", "on_break")
    )

    remaining_to_sla_s = ctx.promised_at_s - now_s
    breach_in_progress = remaining_to_sla_s < 0.0
    breach_prefix = "SLA breach in progress (minimising lateness): " if breach_in_progress else ""

    if orig_stationary:
        orig_keep_eta_s = math.inf
        orig_reroute_path: list[int] = []
        orig_reroute_eta_s = math.inf
    else:
        orig_keep_eta_s = compute_route_eta_s(graph, ctx.current_route, ctx.progress, config=config)
        orig_reroute_path, orig_reroute_eta_s, _ = graph.route(orig_node, ctx.customer_node_id)

    best_orig_eta_s = (
        min(orig_keep_eta_s, orig_reroute_eta_s)
        if not orig_stationary
        else math.inf
    )
    orig_cong = estimate_congestion_factor(graph, orig_reroute_path or ctx.current_route)
    best_orig_p_breach = breach_probability(best_orig_eta_s, remaining_to_sla_s, orig_cong)
    best_orig_score = (
        config.w_time * best_orig_eta_s + config.w_breach * best_orig_p_breach * config.breach_penalty
        if math.isfinite(best_orig_eta_s)
        else math.inf
    )

    # Guard checks: near-complete, max_reassignments, or cooldown hysteresis (when orig is healthy)
    cooldown_active = (
        ctx.last_decision_at_s is not None and (now_s - ctx.last_decision_at_s) < config.decision_cooldown_s
    )
    can_attempt_reassign = True
    reassign_block_reason = ""
    if not orig_stationary:
        if math.isfinite(best_orig_eta_s) and best_orig_eta_s <= config.near_complete_s:
            can_attempt_reassign = False
            reassign_block_reason = (
                f"original rider within {best_orig_eta_s:.0f}s (<={config.near_complete_s:.0f}s near-complete guard)"
            )
        elif ctx.reassignment_count >= config.max_reassignments:
            can_attempt_reassign = False
            reassign_block_reason = f"max reassignments ({config.max_reassignments}) reached"
        elif cooldown_active:
            can_attempt_reassign = False
            reassign_block_reason = "decision cooldown active (anti ping-pong hysteresis)"

    # Candidate shortlist & exact road evaluations
    cand_evals: list[CandidateEval] = []
    if can_attempt_reassign:
        # Filter first by safety gate & store/exclusion
        eligible_pool: list[RiderRuntime] = []
        for r in riders:
            if r.rider_id == ctx.custody_rider_id or r.rider_id in excluded:
                continue
            ok, reason = is_eligible_for_recovery(r, now_s / 60.0, extra_delivery_min=4.0, config=config)
            if not ok:
                cand_evals.append(
                    CandidateEval(
                        rider_id=r.rider_id,
                        rider_name=r.name,
                        handover_node_id=orig_node,
                        t_orig_to_handover_s=math.inf,
                        t_repl_to_handover_s=math.inf,
                        t_handover_to_customer_s=math.inf,
                        post_handover_eta_s=math.inf,
                        expected_improvement_s=0.0,
                        extra_rider_km=0.0,
                        delay_imposed_s=0.0,
                        p_breach=1.0,
                        eligible=False,
                        ineligible_reason=reason,
                        score_breakdown={},
                        total_score=math.inf,
                    )
                )
                continue
            eligible_pool.append(r)

        # Shortlist K nearest eligible riders to the handover zone (Euclidean pre-filter)
        o_lat, o_lon = graph.node_coords(orig_node)
        eligible_pool.sort(
            key=lambda r: (
                0 if r.home_store_id == ctx.dark_store_id else 1,
                haversine_m(r.current_lat, r.current_lon, o_lat, o_lon),
            )
        )
        shortlisted = eligible_pool[: config.candidate_shortlist_k]

        rendezvous_nodes = _candidate_rendezvous_nodes(
            graph, orig_node, ctx.customer_node_id, ctx.current_route, ctx.progress, orig_stationary
        )
        h_to_cust_etas = graph.multi_source_eta(rendezvous_nodes, ctx.customer_node_id)

        for r in shortlisted:
            best_h_eval: CandidateEval | None = None
            primary_h = rendezvous_nodes[0] if rendezvous_nodes else orig_node
            for h_idx, h_node in enumerate(rendezvous_nodes):
                t_h_cust = h_to_cust_etas.get(h_node, math.inf)
                if not math.isfinite(t_h_cust):
                    continue
                t_orig_h = 0.0 if orig_stationary else graph.eta(orig_node, h_node)
                if not math.isfinite(t_orig_h):
                    continue
                t_repl_travel_h = graph.eta(r.current_node_id, h_node)
                if not math.isfinite(t_repl_travel_h):
                    continue

                delay_imposed_s = ctx.rider_commitment_delay_s.get(r.rider_id, 0.0)
                if delay_imposed_s > config.displacement_tolerance_s:
                    continue

                t_repl_h = t_repl_travel_h + delay_imposed_s
                t_new = max(t_orig_h, t_repl_h) + config.handover_overhead_s + t_h_cust

                # Verify full safety with actual projected trip duration
                ok_full, reason_full = is_eligible_for_recovery(
                    r, now_s / 60.0, extra_delivery_min=t_new / 60.0, config=config
                )
                if not ok_full:
                    continue

                # Extra km relative to direct customer distance
                r_lat, r_lon = graph.node_coords(r.current_node_id)
                h_lat, h_lon = graph.node_coords(h_node)
                c_lat, c_lon = graph.node_coords(ctx.customer_node_id)
                extra_km = max(0.0, (haversine_m(r_lat, r_lon, h_lat, h_lon) + haversine_m(h_lat, h_lon, c_lat, c_lon) - haversine_m(o_lat, o_lon, c_lat, c_lon)) / 1000.0)

                reference_eta = (
                    best_orig_eta_s
                    if math.isfinite(best_orig_eta_s)
                    else (config.baseline_rescue_delay_s + t_h_cust)
                )
                imp_s = reference_eta - t_new

                p_b = breach_probability(t_new, remaining_to_sla_s, 1.05)
                c_time = config.w_time * t_new
                c_breach = config.w_breach * p_b * config.breach_penalty
                c_handover = config.w_handover * config.handover_cost_weight
                c_work = config.w_workload * (r.active_order_count / max(1, r.max_active_orders))
                c_displace = config.w_displace * delay_imposed_s
                c_travel = config.w_travel * extra_km
                total_score = c_time + c_breach + c_handover + c_work + c_displace + c_travel

                ce = CandidateEval(
                    rider_id=r.rider_id,
                    rider_name=r.name,
                    handover_node_id=h_node,
                    t_orig_to_handover_s=t_orig_h,
                    t_repl_to_handover_s=t_repl_h,
                    t_handover_to_customer_s=t_h_cust,
                    post_handover_eta_s=t_new,
                    expected_improvement_s=imp_s,
                    extra_rider_km=extra_km,
                    delay_imposed_s=delay_imposed_s,
                    p_breach=p_b,
                    eligible=True,
                    ineligible_reason=None,
                    score_breakdown={
                        "time": c_time,
                        "breach": c_breach,
                        "handover": c_handover,
                        "workload": c_work,
                        "displace": c_displace,
                        "travel": c_travel,
                    },
                    total_score=total_score,
                    is_alternative_handover=(h_idx > 0 and h_node != primary_h),
                )
                if best_h_eval is None or ce.total_score < best_h_eval.total_score:
                    best_h_eval = ce

            if best_h_eval is not None:
                cand_evals.append(best_h_eval)
            else:
                cand_evals.append(
                    CandidateEval(
                        rider_id=r.rider_id,
                        rider_name=r.name,
                        handover_node_id=primary_h,
                        t_orig_to_handover_s=math.inf,
                        t_repl_to_handover_s=math.inf,
                        t_handover_to_customer_s=math.inf,
                        post_handover_eta_s=math.inf,
                        expected_improvement_s=0.0,
                        extra_rider_km=0.0,
                        delay_imposed_s=0.0,
                        p_breach=1.0,
                        eligible=False,
                        ineligible_reason="handover_unreachable_or_displacement",
                        score_breakdown={},
                        total_score=math.inf,
                    )
                )

    feasible = [c for c in cand_evals if c.eligible and math.isfinite(c.total_score)]
    feasible.sort(key=lambda c: c.total_score)

    best_cand = feasible[0] if feasible else None

    # Decision selection hierarchy
    decision = "keep"
    chosen_rider_id = ctx.custody_rider_id
    handover_node_id: int | None = None
    new_route = list(ctx.current_route)
    best_alt_eta_s: float | None = None
    exp_imp_s = 0.0
    reason_text = ""

    # 1. Check if reassignment meets rules and outperforms best original route
    reassign_allowed = False
    if best_cand is not None:
        if orig_stationary or not math.isfinite(best_orig_eta_s):
            # Broken/unavailable/blocked rider: any finite feasible rescue wins over indefinite wait/escalate
            reassign_allowed = True
        else:
            min_pct_s = config.min_improvement_pct * best_orig_eta_s
            if (
                best_cand.expected_improvement_s >= config.min_improvement_s
                and best_cand.expected_improvement_s >= min_pct_s
                and best_cand.total_score < best_orig_score
            ):
                reassign_allowed = True

    if reassign_allowed and best_cand is not None:
        decision = "handover_alt" if best_cand.is_alternative_handover else "reassign"
        chosen_rider_id = best_cand.rider_id
        handover_node_id = best_cand.handover_node_id
        cand_path, _, _ = graph.route(handover_node_id, ctx.customer_node_id)
        new_route = cand_path or list(ctx.current_route)
        best_alt_eta_s = best_cand.post_handover_eta_s
        exp_imp_s = best_cand.expected_improvement_s
        reason_text = (
            f"{breach_prefix}{best_cand.rider_name} can deliver {exp_imp_s / 60.0:.1f} min earlier "
            f"via handover at node {handover_node_id} (ETA {best_alt_eta_s / 60.0:.1f} min, "
            f"workload {rider_by_id[chosen_rider_id].active_order_count}/{rider_by_id[chosen_rider_id].max_active_orders})"
        )
    else:
        # Compare REROUTE vs KEEP vs ESCALATE
        if orig_stationary:
            decision = "escalate"
            chosen_rider_id = ctx.custody_rider_id
            reason_text = (
                f"{breach_prefix}Original rider #{ctx.custody_rider_id} unavailable/breakdown and no eligible "
                f"replacement rider could reach handover node {orig_node}; escalated to ops."
            )
        elif not math.isfinite(orig_reroute_eta_s) and not math.isfinite(orig_keep_eta_s):
            decision = "escalate"
            chosen_rider_id = ctx.custody_rider_id
            reason_text = f"{breach_prefix}All road routes to customer node {ctx.customer_node_id} blocked; escalated."
        elif not math.isfinite(orig_keep_eta_s) or (
            math.isfinite(orig_reroute_eta_s)
            and (orig_keep_eta_s - orig_reroute_eta_s) >= 5.0
            and orig_reroute_path
        ):
            decision = "reroute"
            chosen_rider_id = ctx.custody_rider_id
            new_route = orig_reroute_path
            best_alt_eta_s = orig_reroute_eta_s
            exp_imp_s = (
                max(0.0, orig_keep_eta_s - orig_reroute_eta_s)
                if math.isfinite(orig_keep_eta_s)
                else 0.0
            )
            reason_text = (
                f"{breach_prefix}Keeping Rider #{chosen_rider_id} on faster alternate road path "
                f"(new ETA {orig_reroute_eta_s / 60.0:.1f} min"
                + (f", {reassign_block_reason})" if reassign_block_reason else "; handover not warranted)")
            )
        elif breach_in_progress and (best_cand is None or not can_attempt_reassign):
            decision = "escalate"
            chosen_rider_id = ctx.custody_rider_id
            best_alt_eta_s = best_orig_eta_s if math.isfinite(best_orig_eta_s) else None
            reason_text = (
                f"{breach_prefix}Deadline passed with no faster recovery option; escalated for priority monitoring."
            )
        else:
            decision = "keep"
            chosen_rider_id = ctx.custody_rider_id
            best_alt_eta_s = best_orig_eta_s
            extra_note = f" ({reassign_block_reason})" if reassign_block_reason else ""
            reason_text = (
                f"{breach_prefix}Keeping original Rider #{chosen_rider_id} on current route "
                f"(ETA {best_orig_eta_s / 60.0:.1f} min){extra_note}."
            )

    latency_ms = (time.perf_counter() - t0) * 1000.0
    # Return top ranked candidates (all feasible first, then top few ineligible for UI explainability)
    ranked = sorted(
        cand_evals,
        key=lambda c: (0 if c.eligible else 1, c.total_score if math.isfinite(c.total_score) else 1e9, c.rider_id),
    )[:10]

    return RecoveryResult(
        order_id=ctx.order_id,
        decision=decision,
        chosen_rider_id=chosen_rider_id,
        handover_node_id=handover_node_id,
        new_route=new_route,
        original_keep_eta_s=orig_keep_eta_s,
        original_reroute_eta_s=orig_reroute_eta_s,
        best_alternative_eta_s=best_alt_eta_s,
        expected_improvement_s=exp_imp_s,
        reason_text=reason_text,
        decision_latency_ms=round(latency_ms, 3),
        breach_in_progress=breach_in_progress,
        candidates=ranked,
    )


def record_recovery_decision_db(
    db: Session,
    result: RecoveryResult,
    *,
    incident_id: int | None = None,
    decided_at: datetime | None = None,
    config: DeliveryConfig = DEFAULT_CONFIG,
) -> RecoveryDecision:
    now = decided_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    orig_eta_dt = (
        now + timedelta(seconds=result.original_keep_eta_s)
        if math.isfinite(result.original_keep_eta_s)
        else None
    )
    alt_eta_dt = (
        now + timedelta(seconds=result.best_alternative_eta_s)
        if result.best_alternative_eta_s is not None and math.isfinite(result.best_alternative_eta_s)
        else None
    )
    row = RecoveryDecision(
        incident_id=incident_id,
        order_id=result.order_id,
        decided_at=now,
        decision=result.decision,
        original_eta=orig_eta_dt,
        best_alternative_eta=alt_eta_dt,
        expected_improvement_s=round(result.expected_improvement_s, 2),
        candidates_json=[c.to_dict() for c in result.candidates],
        chosen_rider_id=result.chosen_rider_id,
        reason_text=result.reason_text,
        config_snapshot=config.to_dict(),
        decision_latency_ms=result.decision_latency_ms,
    )
    db.add(row)
    db.flush()
    return row


def prioritize_contexts(
    contexts: Iterable[DeliveryEvalContext],
    now_s: float,
) -> list[DeliveryEvalContext]:
    """Sort affected orders most-at-risk first for simultaneous incidents."""
    return sorted(
        contexts,
        key=lambda c: (
            c.promised_at_s - max(now_s, c.original_eta_s),
            c.promised_at_s,
            c.order_id,
        ),
    )


def delivery_to_eval_context(
    delivery: Delivery,
    customer_node_id: int,
    now_dt: datetime,
) -> DeliveryEvalContext:
    def _secs(dt: datetime | None, default_s: float = 0.0) -> float:
        if dt is None:
            return default_s
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()

    now_utc = now_dt if now_dt.tzinfo else now_dt.replace(tzinfo=timezone.utc)
    return DeliveryEvalContext(
        order_id=delivery.order_id,
        dark_store_id=delivery.dark_store_id,
        custody_rider_id=delivery.custody_rider_id,
        customer_node_id=customer_node_id,
        current_route=list(delivery.current_route or []),
        progress=delivery.progress,
        reassignment_count=delivery.reassignment_count,
        last_decision_at_s=_secs(delivery.last_decision_at) if delivery.last_decision_at else None,
        promised_at_s=_secs(delivery.promised_delivery_at),
        original_eta_s=_secs(delivery.original_eta, now_utc.timestamp() + 300.0),
    )


def db_riders_to_runtime(riders: Sequence[Rider], now_dt: datetime) -> list[RiderRuntime]:
    now_utc = now_dt if now_dt.tzinfo else now_dt.replace(tzinfo=timezone.utc)
    now_min = now_utc.timestamp() / 60.0
    out: list[RiderRuntime] = []
    for r in riders:
        s_end = r.shift_end.replace(tzinfo=timezone.utc) if r.shift_end.tzinfo is None else r.shift_end
        s_start = (
            r.shift_start.replace(tzinfo=timezone.utc) if r.shift_start.tzinfo is None else r.shift_start
        )
        out.append(
            RiderRuntime(
                rider_id=r.rider_id,
                name=r.name,
                home_store_id=r.home_store_id,
                current_lat=r.current_lat,
                current_lon=r.current_lon,
                current_node_id=r.current_node_id or 1,
                availability_status=r.availability_status,
                operational_status=r.operational_status,
                active_order_count=r.active_order_count,
                workload_minutes=r.workload_minutes,
                shift_start_min=s_start.timestamp() / 60.0,
                shift_end_min=s_end.timestamp() / 60.0,
                ride_minutes_since_break=r.ride_minutes_since_break,
                max_active_orders=r.max_active_orders,
                free_at_min=now_min,
            )
        )
    return out
