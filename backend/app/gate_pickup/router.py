"""FastAPI routes for Feature 06 (Priority Delivery & Society Gate Pickup).

- ``GET  /api/gate-pickup/status``           feature flag + key configuration
- ``GET  /api/gate-pickup/results``          latest 3-way comparison (docs/feature-06/scenario_results.json)
- ``POST /api/gate-pickup/replay``           replay one seeded day with 15-min snapshots for the live panel
- ``GET  /api/gate-pickup/codes``            demo guard-desk code registry
- ``POST /api/gate-pickup/codes/issue``      issue + "send" a code for an order at a society gate
- ``POST /api/gate-pickup/codes/{order_id}/at-gate``   rider hands parcel to the guard
- ``POST /api/gate-pickup/codes/verify``     guard enters the code the customer presents

Everything is simulated: no payments, real riders or hardware. The demo code endpoints and the
Feature 06 arm of the replay only run when ``ENABLE_PRIORITY_GATE_PICKUP`` is on.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.gate_pickup.codes import CodeError, VerificationCodeService
from app.gate_pickup.config import FLAG_ENV_VAR, load_config
from app.gate_pickup.sim import F06_SCENARIOS, load_world, run_f06_simulation

router = APIRouter(prefix="/api/gate-pickup", tags=["Feature 06 - Priority & Gate Pickup"])

REPO_ROOT = Path(__file__).resolve().parents[3]
RESULTS_PATH = REPO_ROOT / "docs" / "feature-06" / "scenario_results.json"


class ReplayRequest(BaseModel):
    seed: int = Field(default=300, ge=0, le=10_000)
    scenario: Literal["normal", "surge_and_disruption"] = "surge_and_disruption"
    store_id: int | None = None


class IssueCodeRequest(BaseModel):
    order_id: str = Field(min_length=1, max_length=64)
    society_id: str = Field(min_length=1, max_length=64)


class VerifyCodeRequest(BaseModel):
    order_id: str = Field(min_length=1, max_length=64)
    society_id: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=12)


# ------------------------------------------------------------------ demo code registry
class _DemoRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._svc: VerificationCodeService | None = None
        self._t0 = time.monotonic()

    def service(self) -> VerificationCodeService:
        with self._lock:
            if self._svc is None:
                self._svc = VerificationCodeService(load_config(), seed=None)
            return self._svc

    def now_min(self) -> float:
        return (time.monotonic() - self._t0) / 60.0

    def reset(self) -> None:
        with self._lock:
            self._svc = None
            self._t0 = time.monotonic()


demo_codes = _DemoRegistry()
_replay_cache: dict[tuple, dict] = {}
_replay_lock = threading.Lock()


def _require_flag() -> None:
    if not load_config().enabled:
        raise HTTPException(
            status_code=403,
            detail=f"Feature 06 is disabled. Start the backend with {FLAG_ENV_VAR}=1 to enable it.",
        )


@router.get("/status")
def status() -> dict:
    cfg = load_config()
    return {
        "feature": "06_priority_gate_pickup",
        "flag_env_var": FLAG_ENV_VAR,
        "enabled": cfg.enabled,
        "code_mode": cfg.code_mode,
        "code_length": cfg.code_length,
        "code_expiry_min": cfg.code_expiry_min,
        "code_max_failed_attempts": cfg.code_max_failed_attempts,
        "priority_fee_inr": cfg.priority_fee_inr,
        "priority_cap_pct": cfg.priority_cap_pct,
        "priority_cap_window_min": cfg.priority_cap_window_min,
        "doorstep_handover_min": [cfg.doorstep_handover.low, cfg.doorstep_handover.high],
        "gate_handover_min": [cfg.gate_handover.low, cfg.gate_handover.high],
        "scenarios": list(F06_SCENARIOS),
        "results_available": RESULTS_PATH.exists(),
    }


@router.get("/results")
def results() -> dict:
    if not RESULTS_PATH.exists():
        raise HTTPException(status_code=404, detail="No results yet. Run backend/scripts/run_scenarios_feature06.py")
    data = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    data.pop("raw_runs", None)
    return data


@router.post("/replay")
def replay(req: ReplayRequest, db: Session = Depends(get_db)) -> dict:
    cfg = load_config()
    key = (req.seed, req.scenario, cfg.enabled)
    with _replay_lock:
        cached = _replay_cache.get(key)
        if cached is None:
            world = load_world(db, seed=req.seed, scenario=req.scenario, config=replace(cfg, enabled=True))
            mode = "proposed_f06" if cfg.enabled else "proposed"
            res = run_f06_simulation(None, mode=mode, config=cfg, world=world, capture_snapshots=True)
            res["societies"] = [s.to_dict() for s in world.societies.societies.values()]
            res["stores"] = [
                {"store_id": s.id, "name": s.name, "lat": s.latitude, "lon": s.longitude} for s in world.stores
            ]
            if len(_replay_cache) > 8:
                _replay_cache.clear()
            _replay_cache[key] = res
            cached = res
    if req.store_id is None:
        return cached
    out = dict(cached)
    out["societies"] = [s for s in cached["societies"] if s["dark_store_id"] == req.store_id]
    out["snapshots"] = [
        {
            **snap,
            "gates_with_parcels": [g for g in snap["gates_with_parcels"] if g["store_id"] == req.store_id],
            "priority_orders_active": [p for p in snap["priority_orders_active"] if p["store_id"] == req.store_id],
            "recent_codes": [c for c in snap["recent_codes"] if c["store_id"] == req.store_id],
            "code_status_counts": snap["code_status_counts_by_store"].get(
                str(req.store_id), {k: 0 for k in snap["code_status_counts"]}
            ),
        }
        for snap in cached["snapshots"]
    ]
    return out


@router.get("/codes")
def list_codes() -> dict:
    _require_flag()
    svc = demo_codes.service()
    svc.expire_due(demo_codes.now_min())
    return {
        "mode": svc.mode,
        "status_counts": svc.status_counts(),
        "codes": [svc.to_public_dict(r) for r in svc.records()],
    }


@router.post("/codes/issue", status_code=201)
def issue_code(req: IssueCodeRequest) -> dict:
    _require_flag()
    svc = demo_codes.service()
    now = demo_codes.now_min()
    try:
        rec, raw = svc.issue(req.order_id, req.society_id, now)
        svc.mark_sent(req.order_id, now)  # simulated customer notification
    except CodeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    out = svc.to_public_dict(rec)
    # Simulated SMS to the customer. In production mode the raw code is only in this notification.
    out["notification"] = {"channel": "simulated_sms", "to_order": req.order_id, "code": raw}
    return out


@router.post("/codes/{order_id}/at-gate")
def parcel_at_gate(order_id: str) -> dict:
    _require_flag()
    svc = demo_codes.service()
    try:
        rec = svc.mark_parcel_at_gate(order_id, demo_codes.now_min())
    except CodeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return svc.to_public_dict(rec)


@router.post("/codes/verify")
def verify_code(req: VerifyCodeRequest) -> dict:
    _require_flag()
    svc = demo_codes.service()
    res = svc.verify(req.order_id, req.society_id, req.code, demo_codes.now_min())
    return {"ok": res.ok, "status": res.status.value, "reason": res.reason, "attempts_left": res.attempts_left}
