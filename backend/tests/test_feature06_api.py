"""Feature 06 API: feature flag gating, demo guard-desk code flow, results endpoint."""

from __future__ import annotations

import pytest

from app.gate_pickup import router as gp_router


@pytest.fixture()
def flag_on(monkeypatch):
    monkeypatch.setenv("ENABLE_PRIORITY_GATE_PICKUP", "1")
    gp_router.demo_codes.reset()
    yield
    gp_router.demo_codes.reset()


def test_status_reports_flag(client, monkeypatch):
    monkeypatch.delenv("ENABLE_PRIORITY_GATE_PICKUP", raising=False)
    assert client.get("/api/gate-pickup/status").json()["enabled"] is False
    monkeypatch.setenv("ENABLE_PRIORITY_GATE_PICKUP", "true")
    body = client.get("/api/gate-pickup/status").json()
    assert body["enabled"] is True and body["code_length"] == 4


def test_code_endpoints_refused_when_flag_off(client, monkeypatch):
    monkeypatch.setenv("ENABLE_PRIORITY_GATE_PICKUP", "0")
    r = client.post("/api/gate-pickup/codes/issue", json={"order_id": "O1", "society_id": "S1"})
    assert r.status_code == 403


def test_guard_desk_flow_collect(client, flag_on):
    r = client.post("/api/gate-pickup/codes/issue", json={"order_id": "O1", "society_id": "S1"})
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "SENT"
    code = body["notification"]["code"]
    assert client.post("/api/gate-pickup/codes/verify", json={"order_id": "O1", "society_id": "S1", "code": code}).json()["reason"] == "parcel_not_at_gate"
    assert client.post("/api/gate-pickup/codes/O1/at-gate").json()["status"] == "PARCEL_AT_GATE"
    ok = client.post("/api/gate-pickup/codes/verify", json={"order_id": "O1", "society_id": "S1", "code": code}).json()
    assert ok["ok"] and ok["status"] == "COLLECTED"
    listing = client.get("/api/gate-pickup/codes").json()
    assert listing["status_counts"]["COLLECTED"] == 1


def test_guard_desk_lockout(client, flag_on):
    code = client.post("/api/gate-pickup/codes/issue", json={"order_id": "O2", "society_id": "S9"}).json()["notification"]["code"]
    client.post("/api/gate-pickup/codes/O2/at-gate")
    wrong = str((int(code) + 1) % 10_000).zfill(4)
    results = [client.post("/api/gate-pickup/codes/verify", json={"order_id": "O2", "society_id": "S9", "code": wrong}).json() for _ in range(3)]
    assert [r["attempts_left"] for r in results] == [2, 1, 0]
    assert results[-1]["status"] == "LOCKED"
    assert client.get("/api/gate-pickup/codes").json()["codes"][0]["ops_flagged"] is True


def test_duplicate_issue_conflict(client, flag_on):
    client.post("/api/gate-pickup/codes/issue", json={"order_id": "O3", "society_id": "S1"})
    assert client.post("/api/gate-pickup/codes/issue", json={"order_id": "O3", "society_id": "S1"}).status_code == 409


def test_results_endpoint(client, tmp_path, monkeypatch):
    monkeypatch.setattr(gp_router, "RESULTS_PATH", tmp_path / "missing.json")
    assert client.get("/api/gate-pickup/results").status_code == 404
    p = tmp_path / "res.json"
    p.write_text('{"summary": {"normal": {}}, "raw_runs": [1, 2]}', encoding="utf-8")
    monkeypatch.setattr(gp_router, "RESULTS_PATH", p)
    body = client.get("/api/gate-pickup/results").json()
    assert "summary" in body and "raw_runs" not in body
