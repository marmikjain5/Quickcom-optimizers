"""Feature 06: gate-pickup verification code lifecycle, uniqueness, expiry, lockout, determinism."""

from __future__ import annotations

import pytest

from app.gate_pickup.codes import CodeError, CodeStatus, VerificationCodeService
from app.gate_pickup.config import GatePickupConfig


def _svc(seed: int = 7, **overrides) -> VerificationCodeService:
    return VerificationCodeService(GatePickupConfig(**overrides), seed=seed, hmac_key=b"test-key")


def _to_gate(svc: VerificationCodeService, order_id: str, society: str = "S1", t: float = 0.0) -> str:
    _, code = svc.issue(order_id, society, t)
    svc.mark_sent(order_id, t)
    svc.mark_parcel_at_gate(order_id, t + 5)
    return code


def test_full_lifecycle_generated_sent_at_gate_collected():
    svc = _svc()
    rec, code = svc.issue("O1", "S1", 0.0)
    assert rec.status == CodeStatus.GENERATED
    assert len(code) == 4 and code.isdigit()
    svc.mark_sent("O1", 0.1)
    svc.mark_parcel_at_gate("O1", 9.0)
    res = svc.verify("O1", "S1", code, 20.0)
    assert res.ok and res.status == CodeStatus.COLLECTED
    assert [s for _, s in svc.get("O1").history] == ["GENERATED", "SENT", "PARCEL_AT_GATE", "COLLECTED"]
    assert svc.get("O1").collected_at_min == 20.0


def test_codes_unique_among_active_codes_at_same_gate():
    svc = _svc(code_length=4)
    codes = [svc.issue(f"O{i}", "S1", 0.0)[1] for i in range(400)]
    assert len(set(codes)) == len(codes)
    # Same code may legitimately exist at a different gate; uniqueness is per gate.
    assert all(len(c) == 4 for c in codes)


def test_code_space_exhaustion_is_refused():
    svc = _svc(code_length=4)
    with pytest.raises(CodeError):
        for i in range(10_000):
            svc.issue(f"O{i}", "S1", 0.0)


def test_terminal_codes_free_their_slot():
    svc = _svc()
    _, code = svc.issue("O1", "S1", 0.0)
    svc.cancel("O1", 1.0, "order_cancelled")
    assert svc.get("O1").status == CodeStatus.CANCELLED
    assert svc.active_codes("S1") == []


def test_seeded_simulation_mode_is_deterministic():
    s1, s2, s3 = _svc(seed=42), _svc(seed=42), _svc(seed=43)
    a = [s1.issue(f"O{i}", "S1", 0.0)[1] for i in range(5)]
    b = [s2.issue(f"O{i}", "S1", 0.0)[1] for i in range(5)]
    c = [s3.issue(f"O{i}", "S1", 0.0)[1] for i in range(5)]
    assert a == b
    assert a != c


@pytest.mark.parametrize("length", [4, 5, 6])
def test_configurable_length(length):
    svc = _svc(code_length=length)
    _, code = svc.issue("O1", "S1", 0.0)
    assert len(code) == length and code.isdigit()


def test_invalid_length_rejected():
    with pytest.raises(ValueError):
        _svc(code_length=3)
    with pytest.raises(ValueError):
        _svc(code_length=7)


def test_production_mode_never_stores_raw_code():
    svc = VerificationCodeService(GatePickupConfig(code_mode="production"), hmac_key=b"k")
    rec, code = svc.issue("O1", "S1", 0.0)
    assert rec.code_plain is None
    assert code not in rec.code_digest
    shown = svc.display_code(rec)
    assert shown.startswith("hash:") and code not in shown
    assert svc.to_public_dict(rec)["code"].startswith("hash:")
    svc.mark_sent("O1", 0.0)
    svc.mark_parcel_at_gate("O1", 1.0)
    assert svc.verify("O1", "S1", code, 2.0).ok


def test_demo_mode_shows_raw_code():
    svc = _svc()
    rec, code = svc.issue("O1", "S1", 0.0)
    assert svc.display_code(rec) == code


def test_expiry_after_window_and_ops_flag():
    svc = _svc(code_expiry_min=120.0)
    code = _to_gate(svc, "O1", t=0.0)  # at gate at t=5
    assert svc.expire_due(124.9) == []
    res = svc.verify("O1", "S1", code, 125.0)
    assert not res.ok and res.status == CodeStatus.EXPIRED
    assert svc.get("O1").ops_flagged


def test_lockout_after_max_failed_attempts():
    svc = _svc(code_max_failed_attempts=3)
    code = _to_gate(svc, "O1")
    wrong = str((int(code) + 1) % 10_000).zfill(4)
    r1 = svc.verify("O1", "S1", wrong, 10.0)
    r2 = svc.verify("O1", "S1", wrong, 10.5)
    assert (r1.attempts_left, r2.attempts_left) == (2, 1)
    r3 = svc.verify("O1", "S1", wrong, 11.0)
    assert r3.status == CodeStatus.LOCKED and r3.attempts_left == 0
    assert svc.get("O1").ops_flagged
    # Even the right code is refused once locked.
    assert not svc.verify("O1", "S1", code, 12.0).ok


def test_code_bound_to_order_and_society():
    svc = _svc()
    code = _to_gate(svc, "O1", "S1")
    res = svc.verify("O1", "S2", code, 10.0)  # right code, wrong gate
    assert not res.ok and res.reason == "wrong_code"
    code2 = _to_gate(svc, "O2", "S1")
    assert code2 != code  # unique among active codes at the same gate
    assert not svc.verify("O2", "S1", code, 10.0).ok  # O1's code never releases O2's parcel


def test_verify_before_parcel_reaches_gate_does_not_burn_attempts():
    svc = _svc()
    _, code = svc.issue("O1", "S1", 0.0)
    svc.mark_sent("O1", 0.0)
    res = svc.verify("O1", "S1", code, 3.0)
    assert not res.ok and res.reason == "parcel_not_at_gate"
    assert svc.get("O1").failed_attempts == 0


def test_reassignment_keeps_code_valid():
    svc = _svc()
    _, code = svc.issue("O1", "S1", 0.0)
    svc.mark_sent("O1", 0.0)
    svc.assign_custody("O1", 11)
    digest_before = svc.get("O1").code_digest
    svc.assign_custody("O1", 27)  # rider breakdown -> rescue rider
    assert svc.get("O1").code_digest == digest_before
    assert svc.get("O1").custody_rider_id == 27
    svc.mark_parcel_at_gate("O1", 20.0)
    assert svc.verify("O1", "S1", code, 25.0).ok


def test_double_issue_for_active_order_refused():
    svc = _svc()
    svc.issue("O1", "S1", 0.0)
    with pytest.raises(CodeError):
        svc.issue("O1", "S1", 1.0)
