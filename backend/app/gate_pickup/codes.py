"""Society gate-pickup verification codes.

Lifecycle::

    GENERATED -> SENT -> PARCEL_AT_GATE -> COLLECTED
                                       \\-> EXPIRED (not collected within the expiry window)
                                       \\-> LOCKED  (too many wrong codes; flagged for ops)
    any active state -> CANCELLED (order cancelled, or guard desk closed -> doorstep fallback)

Rules:
- ``code_length`` digits (4-6), numeric, leading zeros allowed.
- ``simulation`` mode: codes come from a seeded RNG so runs are reproducible.
  ``production`` mode: codes come from :mod:`secrets` (CSPRNG).
- Codes are unique among *active* codes at the same society gate and bound to
  ``order_id + society_id``; a code entered at the wrong society never matches.
- Codes are stored as an HMAC digest. The raw code is kept (and shown) only in
  simulation/demo mode; production mode never stores or logs it.
- A rider reassignment (breakdown / disruption) keeps the same code: custody changes,
  the customer's code does not.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import random
import secrets
from dataclasses import dataclass, field
from enum import Enum

from app.gate_pickup.config import DEFAULT_GATE_PICKUP_CONFIG, GatePickupConfig

logger = logging.getLogger(__name__)

HMAC_KEY_ENV_VAR = "GATE_CODE_HMAC_KEY"


class CodeStatus(str, Enum):
    GENERATED = "GENERATED"
    SENT = "SENT"
    PARCEL_AT_GATE = "PARCEL_AT_GATE"
    COLLECTED = "COLLECTED"
    EXPIRED = "EXPIRED"
    LOCKED = "LOCKED"
    CANCELLED = "CANCELLED"


ACTIVE_STATUSES = frozenset({CodeStatus.GENERATED, CodeStatus.SENT, CodeStatus.PARCEL_AT_GATE})
TERMINAL_STATUSES = frozenset(
    {CodeStatus.COLLECTED, CodeStatus.EXPIRED, CodeStatus.LOCKED, CodeStatus.CANCELLED}
)


class CodeError(Exception):
    """Invalid code operation (unknown order, wrong state, exhausted code space)."""


@dataclass
class CodeRecord:
    order_id: str
    society_id: str
    code_digest: str
    status: CodeStatus
    created_at_min: float
    code_plain: str | None = None  # simulation/demo mode only
    sent_at_min: float | None = None
    at_gate_at_min: float | None = None
    expires_at_min: float | None = None
    collected_at_min: float | None = None
    failed_attempts: int = 0
    ops_flagged: bool = False
    custody_rider_id: int | None = None
    cancel_reason: str | None = None
    history: list[tuple[float, str]] = field(default_factory=list)

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    status: CodeStatus
    reason: str
    attempts_left: int


class VerificationCodeService:
    """In-memory verification code registry for one simulated day or demo session."""

    def __init__(
        self,
        config: GatePickupConfig = DEFAULT_GATE_PICKUP_CONFIG,
        *,
        seed: int | None = None,
        hmac_key: bytes | None = None,
    ) -> None:
        if not 4 <= config.code_length <= 6:
            raise ValueError("code_length must be between 4 and 6 digits")
        self.config = config
        self.mode = config.code_mode
        if self.mode == "simulation":
            # Deterministic: same seed -> same codes, run after run.
            self._rng: random.Random | None = random.Random(0 if seed is None else seed)
        else:
            self._rng = None
        key = hmac_key or os.environ.get(HMAC_KEY_ENV_VAR, "").encode() or secrets.token_bytes(32)
        self._key = key
        self._records: dict[str, CodeRecord] = {}
        # society_id -> {code_digest: order_id} for active codes (uniqueness per gate)
        self._active_by_gate: dict[str, dict[str, str]] = {}

    # ------------------------------------------------------------------ helpers
    def _digest(self, society_id: str, code: str) -> str:
        msg = f"{society_id}:{code}".encode()
        return hmac.new(self._key, msg, hashlib.sha256).hexdigest()

    def _draw_code(self) -> str:
        upper = 10**self.config.code_length
        n = self._rng.randrange(upper) if self._rng is not None else secrets.randbelow(upper)
        return str(n).zfill(self.config.code_length)

    def _set_status(self, rec: CodeRecord, status: CodeStatus, now_min: float) -> None:
        rec.status = status
        rec.history.append((round(now_min, 3), status.value))
        if status not in ACTIVE_STATUSES:
            self._active_by_gate.get(rec.society_id, {}).pop(rec.code_digest, None)

    def display_code(self, rec: CodeRecord) -> str:
        """What may be shown/logged: raw code in simulation mode, a digest prefix otherwise."""
        if self.mode == "simulation" and rec.code_plain is not None:
            return rec.code_plain
        return f"hash:{rec.code_digest[:10]}"

    def get(self, order_id: str) -> CodeRecord:
        rec = self._records.get(order_id)
        if rec is None:
            raise CodeError(f"No verification code for order {order_id}")
        return rec

    def has(self, order_id: str) -> bool:
        return order_id in self._records

    # ------------------------------------------------------------------ lifecycle
    def issue(self, order_id: str, society_id: str, now_min: float) -> tuple[CodeRecord, str]:
        """Generate a code bound to (order_id, society_id). Returns (record, raw_code).

        The raw code is returned once so it can be "sent" to the customer; in production mode
        it is not retained anywhere else.
        """
        existing = self._records.get(order_id)
        if existing is not None and existing.is_active:
            raise CodeError(f"Order {order_id} already has an active code")

        gate = self._active_by_gate.setdefault(society_id, {})
        space = 10**self.config.code_length
        if len(gate) >= space // 2:
            raise CodeError(f"Code space exhausted at gate {society_id}")
        while True:
            code = self._draw_code()
            digest = self._digest(society_id, code)
            if digest not in gate:
                break

        rec = CodeRecord(
            order_id=order_id,
            society_id=society_id,
            code_digest=digest,
            status=CodeStatus.GENERATED,
            created_at_min=now_min,
            code_plain=code if self.mode == "simulation" else None,
        )
        rec.history.append((round(now_min, 3), CodeStatus.GENERATED.value))
        gate[digest] = order_id
        self._records[order_id] = rec
        logger.debug("gate code issued order=%s society=%s code=%s", order_id, society_id, self.display_code(rec))
        return rec, code

    def mark_sent(self, order_id: str, now_min: float) -> CodeRecord:
        """Simulated customer notification (SMS/push) delivered."""
        rec = self.get(order_id)
        if rec.status != CodeStatus.GENERATED:
            raise CodeError(f"Cannot send code in state {rec.status.value}")
        rec.sent_at_min = now_min
        self._set_status(rec, CodeStatus.SENT, now_min)
        return rec

    def assign_custody(self, order_id: str, rider_id: int | None) -> CodeRecord:
        """Rider (re)assignment. The code itself never changes on reassignment."""
        rec = self.get(order_id)
        rec.custody_rider_id = rider_id
        return rec

    def mark_parcel_at_gate(self, order_id: str, now_min: float) -> CodeRecord:
        rec = self.get(order_id)
        if rec.status not in (CodeStatus.GENERATED, CodeStatus.SENT):
            raise CodeError(f"Cannot hand parcel to guard in state {rec.status.value}")
        rec.at_gate_at_min = now_min
        rec.expires_at_min = now_min + self.config.code_expiry_min
        self._set_status(rec, CodeStatus.PARCEL_AT_GATE, now_min)
        return rec

    def cancel(self, order_id: str, now_min: float, reason: str) -> CodeRecord:
        rec = self.get(order_id)
        if rec.is_active:
            rec.cancel_reason = reason
            self._set_status(rec, CodeStatus.CANCELLED, now_min)
        return rec

    def _expire_if_due(self, rec: CodeRecord, now_min: float) -> bool:
        if (
            rec.status == CodeStatus.PARCEL_AT_GATE
            and rec.expires_at_min is not None
            and now_min >= rec.expires_at_min
        ):
            rec.ops_flagged = True  # parcel uncollected at the gate: ops must retrieve it
            self._set_status(rec, CodeStatus.EXPIRED, now_min)
            return True
        return False

    def expire_due(self, now_min: float) -> list[CodeRecord]:
        expired = []
        for rec in self._records.values():
            if self._expire_if_due(rec, now_min):
                expired.append(rec)
        return expired

    def verify(self, order_id: str, society_id: str, entered_code: str, now_min: float) -> VerifyResult:
        """Guard checks the code the customer presents for a specific parcel."""
        max_attempts = self.config.code_max_failed_attempts
        rec = self._records.get(order_id)
        if rec is None:
            return VerifyResult(False, CodeStatus.CANCELLED, "unknown_order", 0)

        self._expire_if_due(rec, now_min)
        left = max(0, max_attempts - rec.failed_attempts)
        if rec.status in TERMINAL_STATUSES:
            return VerifyResult(False, rec.status, f"code_{rec.status.value.lower()}", left)
        if rec.status != CodeStatus.PARCEL_AT_GATE:
            return VerifyResult(False, rec.status, "parcel_not_at_gate", left)

        entered = (entered_code or "").strip()
        match = (
            society_id == rec.society_id
            and entered.isdigit()
            and len(entered) == self.config.code_length
            and hmac.compare_digest(self._digest(society_id, entered), rec.code_digest)
        )
        if match:
            rec.collected_at_min = now_min
            self._set_status(rec, CodeStatus.COLLECTED, now_min)
            return VerifyResult(True, rec.status, "collected", left)

        rec.failed_attempts += 1
        left = max(0, max_attempts - rec.failed_attempts)
        if rec.failed_attempts >= max_attempts:
            rec.ops_flagged = True
            self._set_status(rec, CodeStatus.LOCKED, now_min)
            logger.warning("gate code locked order=%s society=%s", order_id, society_id)
            return VerifyResult(False, rec.status, "locked_too_many_attempts", 0)
        return VerifyResult(False, rec.status, "wrong_code", left)

    # ------------------------------------------------------------------ reporting
    def records(self) -> list[CodeRecord]:
        return list(self._records.values())

    def active_codes(self, society_id: str | None = None) -> list[CodeRecord]:
        return [
            r
            for r in self._records.values()
            if r.is_active and (society_id is None or r.society_id == society_id)
        ]

    def status_counts(self) -> dict[str, int]:
        counts = {s.value: 0 for s in CodeStatus}
        for r in self._records.values():
            counts[r.status.value] += 1
        return counts

    def to_public_dict(self, rec: CodeRecord) -> dict:
        return {
            "order_id": rec.order_id,
            "society_id": rec.society_id,
            "status": rec.status.value,
            "code": self.display_code(rec),
            "failed_attempts": rec.failed_attempts,
            "ops_flagged": rec.ops_flagged,
            "custody_rider_id": rec.custody_rider_id,
            "created_at_min": rec.created_at_min,
            "at_gate_at_min": rec.at_gate_at_min,
            "expires_at_min": rec.expires_at_min,
            "collected_at_min": rec.collected_at_min,
            "cancel_reason": rec.cancel_reason,
        }
