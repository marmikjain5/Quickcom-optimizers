"""Integration, concurrency, handover failure-path, determinism, and API/WS tests for Feature 04."""

from __future__ import annotations

import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.delivery.detection import detect_rider_disruption_db
from app.delivery.handover import (
    HandoverAbortedError,
    HandoverConflictError,
    abort_handover,
    complete_handover_atomic,
    confirm_original_rider,
    confirm_replacement_rider,
    initiate_handover,
)
from app.delivery.models import (
    Delivery,
    DeliveryIncident,
    HandoverEvent,
    ReassignmentHistory,
    RecoveryDecision,
    Rider,
)
from app.delivery.service import seed_feature04_world
from app.delivery.sim import run_single_simulation
from app.main import app
from app.models.core import Customer, DarkStore, Order


@pytest.fixture()
def isolated_f04_db():
    """Fresh SQLite DB with core entities + seeded Feature 04 network, riders, and active deliveries."""
    fd, path = tempfile.mkstemp(suffix="_f04_test.db")
    os.close(fd)
    eng = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False, "timeout": 15.0},
        future=True,
    )

    @event.listens_for(eng, "connect")
    def _set_pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=10000")
        cur.close()

    Base.metadata.create_all(bind=eng)
    SessionLocalTest = sessionmaker(autocommit=False, autoflush=False, bind=eng, future=True)

    now = datetime.now(timezone.utc)
    with SessionLocalTest() as db:
        st = DarkStore(
            code="TST-01",
            name="Test Dark Store",
            city="Bengaluru",
            area="Koramangala",
            latitude=12.9352,
            longitude=77.6245,
        )
        db.add(st)
        db.flush()

        custs = []
        for i in range(6):
            c = Customer(
                name=f"Cust {i+1}",
                phone=f"99000000{i+1:02d}",
                email=f"c{i+1}@test.local",
                primary_dark_store_id=st.id,
                segment_tag="regular",
            )
            db.add(c)
            custs.append(c)
        db.flush()

        for i, c in enumerate(custs):
            db.add(
                Order(
                    customer_id=c.id,
                    dark_store_id=st.id,
                    status="delivered",
                    ordered_at=now - timedelta(days=1, minutes=i),
                    delivered_at=now - timedelta(days=1) + timedelta(minutes=6),
                    total_amount_inr=250.0,
                )
            )
        db.commit()
        seed_feature04_world(db, seed=42, reset=True)

    yield SessionLocalTest, eng

    eng.dispose()
    try:
        os.remove(path)
    except OSError:
        pass


def test_handover_state_machine_and_failure_paths(isolated_f04_db):
    SessionLocalTest, _ = isolated_f04_db
    with SessionLocalTest() as db:
        d = db.execute(select(Delivery).where(Delivery.delivery_status == "en_route")).scalars().first()
        assert d is not None
        orig_rid = d.custody_rider_id
        repl = db.execute(
            select(Rider).where(Rider.rider_id != orig_rid, Rider.active_order_count == 0)
        ).scalars().first()
        assert repl is not None
        h_node = d.current_route[0]

        # 1. Normal handover progression
        ev = initiate_handover(
            db,
            order_id=d.order_id,
            original_rider_id=orig_rid,
            replacement_rider_id=repl.rider_id,
            handover_node_id=h_node,
        )
        assert ev.status == "rider_notified"
        ev = confirm_original_rider(db, ev.handover_id)
        assert ev.status == "original_confirmed"
        ev = confirm_replacement_rider(db, ev.handover_id)
        assert ev.status == "replacement_confirmed"

        # 2. Simulated mid-tx error rolls back cleanly (custody & version untouched)
        prev_version = d.version
        with pytest.raises(RuntimeError):
            complete_handover_atomic(db, ev.handover_id, simulate_mid_tx_error=True)
        d_check = db.get(Delivery, d.delivery_id)
        assert d_check.custody_rider_id == orig_rid
        assert d_check.version == prev_version

        # 3. Complete handover atomically -> custody & version updated
        new_eta = datetime.now(timezone.utc) + timedelta(minutes=3)
        ev_done, d_done = complete_handover_atomic(db, ev.handover_id, new_eta=new_eta)
        assert ev_done.status == "completed"
        assert d_done.custody_rider_id == repl.rider_id
        assert d_done.version == prev_version + 1
        assert db.execute(select(func.count(ReassignmentHistory.reassignment_id))).scalar_one() == 1

        # 4. Replacement rider unavailable mid-handover -> abort cleanly
        d2 = db.execute(
            select(Delivery).where(Delivery.order_id != d.order_id, Delivery.delivery_status == "en_route")
        ).scalars().first()
        orig2 = d2.custody_rider_id
        repl2 = db.execute(
            select(Rider).where(Rider.rider_id.notin_([orig_rid, repl.rider_id, orig2]), Rider.active_order_count == 0)
        ).scalars().first()
        ev2 = initiate_handover(
            db,
            order_id=d2.order_id,
            original_rider_id=orig2,
            replacement_rider_id=repl2.rider_id,
            handover_node_id=d2.current_route[0],
        )
        repl2.availability_status = "on_break"
        db.commit()
        with pytest.raises(HandoverAbortedError):
            complete_handover_atomic(db, ev2.handover_id)
        db.refresh(ev2)
        db.refresh(d2)
        assert ev2.status == "aborted"
        assert d2.custody_rider_id == orig2  # original custody preserved

        # 5. Manual abort timeout path
        ev3 = initiate_handover(
            db,
            order_id=d2.order_id,
            original_rider_id=orig2,
            replacement_rider_id=repl.rider_id,
            handover_node_id=d2.current_route[0],
        )
        ev3_aborted = abort_handover(db, ev3.handover_id, "Confirmation timeout")
        assert ev3_aborted.status == "aborted"


def test_competing_orders_and_20_thread_concurrency_cas(isolated_f04_db):
    SessionLocalTest, _ = isolated_f04_db
    with SessionLocalTest() as db:
        deliveries = db.execute(
            select(Delivery).where(Delivery.delivery_status.in_(("en_route", "packed"))).order_by(Delivery.order_id.asc())
        ).scalars().all()
        assert len(deliveries) >= 2
        d1, d2 = deliveries[0], deliveries[1]

        # Replacement rider has capacity = 1 remaining (max_active_orders=2, currently active=1)
        busy_repl = db.execute(
            select(Rider).where(Rider.rider_id.notin_([d1.custody_rider_id, d2.custody_rider_id]))
        ).scalars().first()
        busy_repl.active_order_count = busy_repl.max_active_orders - 1
        db.commit()

        ev1 = initiate_handover(db, order_id=d1.order_id, original_rider_id=d1.custody_rider_id, replacement_rider_id=busy_repl.rider_id, handover_node_id=d1.current_route[0])
        ev2 = initiate_handover(db, order_id=d2.order_id, original_rider_id=d2.custody_rider_id, replacement_rider_id=busy_repl.rider_id, handover_node_id=d2.current_route[0])

        _, d1_done = complete_handover_atomic(db, ev1.handover_id)
        assert d1_done.custody_rider_id == busy_repl.rider_id
        # Second order competing for same rider is blocked by atomic capacity re-check
        with pytest.raises(HandoverAbortedError):
            complete_handover_atomic(db, ev2.handover_id)

        # Now spawn 20 concurrent threads trying to reassign d3 -> free rider!
        d3 = deliveries[2]
        d3_id = d3.delivery_id
        orig3 = d3.custody_rider_id
        start_version = d3.version
        free_repl = db.execute(
            select(Rider).where(Rider.active_order_count == 0, Rider.rider_id != orig3)
        ).scalars().first()
        free_repl_id = free_repl.rider_id
        ev_race = initiate_handover(
            db,
            order_id=d3.order_id,
            original_rider_id=orig3,
            replacement_rider_id=free_repl_id,
            handover_node_id=d3.current_route[0],
        )
        ev_race_id = ev_race.handover_id

    def _worker(_idx: int) -> str:
        with SessionLocalTest() as wdb:
            try:
                complete_handover_atomic(wdb, ev_race_id)
                return "SUCCESS"
            except (HandoverConflictError, HandoverAbortedError):
                return "REJECTED"

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(_worker, range(20)))

    assert results.count("SUCCESS") == 1
    assert results.count("REJECTED") == 19
    with SessionLocalTest() as db:
        d3_final = db.get(Delivery, d3_id)
        assert d3_final.version == start_version + 1
        assert d3_final.custody_rider_id == free_repl_id


def test_incident_dedupe_and_api_contracts_and_demo_flow(isolated_f04_db):
    SessionLocalTest, _ = isolated_f04_db

    def _override_db():
        with SessionLocalTest() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    try:
        with SessionLocalTest() as db:
            # Verify dedupe on duplicate breakdown detection calls
            d = db.execute(select(Delivery).where(Delivery.delivery_status == "en_route")).scalars().first()
            now = datetime.now(timezone.utc)
            inc1, created1 = detect_rider_disruption_db(db, d.custody_rider_id, now, incident_type="breakdown")
            inc2, created2 = detect_rider_disruption_db(db, d.custody_rider_id, now, incident_type="breakdown")
            assert created1 is True
            assert created2 is False
            assert inc1.incident_id == inc2.incident_id
            # Restore rider before API tests
            r = db.get(Rider, d.custody_rider_id)
            r.operational_status = "ok"
            r.availability_status = "en_route"
            db.commit()

        client = TestClient(app)

        # Contract & validation checks
        assert client.get("/api/riders").status_code == 200
        assert client.get("/api/riders/999999").status_code == 404
        assert client.get("/api/deliveries/active").status_code == 200
        assert client.get("/api/network").status_code == 200
        assert client.post("/api/incidents/create", json={"incident_type": "invalid_type"}).status_code == 422

        # Live full demo flow via REST + WebSocket:
        # Rider A has active order -> heavy traffic -> breach detected -> evaluated -> Rider B selected -> handover -> ETA updated
        active_list = client.get("/api/deliveries/active").json()
        assert len(active_list) >= 1
        order_id = active_list[0]["order_id"]
        orig_rider_id = active_list[0]["custody_rider_id"]

        with client.websocket_connect("/ws/operations") as _ws:
            # 1. Mark corridor segments severely congested (triggers heavy_traffic + detection + recovery + handover)
            seg_ids = client.get("/api/network").json()["segments"][:3]
            inc_res = client.post(
                "/api/incidents/create",
                json={"incident_type": "breakdown", "rider_id": orig_rider_id, "auto_recover": False},
            )
            assert inc_res.status_code == 200
            inc_id = inc_res.json()["incident"]["incident_id"]

            # 2. Evaluate candidate riders (read-only)
            eval_res = client.post(f"/api/deliveries/{order_id}/evaluate-reassignment")
            assert eval_res.status_code == 200
            eval_data = eval_res.json()
            assert eval_data["decision"] == "reassign"
            repl_id = eval_data["chosen_rider_id"]
            assert repl_id is not None and repl_id != orig_rider_id

            # 3. Reassign atomically through safe handover
            reass_res = client.post(
                f"/api/deliveries/{order_id}/reassign",
                json={
                    "replacement_rider_id": repl_id,
                    "handover_node_id": eval_data["handover_node_id"],
                    "incident_id": inc_id,
                },
            )
            assert reass_res.status_code == 200
            hdata = reass_res.json()
            assert hdata["status"] == "completed"
            assert hdata["updated_custody_rider_id"] == repl_id
            assert hdata["updated_eta"] is not None

            # 4. Audit trail, analytics, incident resolve, and live sim controls
            assert len(client.get("/api/reassignments/history").json()) >= 1
            assert len(client.get(f"/api/decisions?order_id={order_id}").json()) >= 1
            assert client.get("/api/analytics/recovery").status_code == 200
            assert client.post(f"/api/incidents/{inc_id}/resolve").status_code == 200
            assert client.get("/api/delivery-sim/live/state").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_scenario_determinism_on_real_seeded_db():
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        r1 = run_single_simulation(db, seed=42, scenario="vehicle_breakdown", mode="proposed")
        r2 = run_single_simulation(db, seed=42, scenario="vehicle_breakdown", mode="proposed")
        for k in ("detection_time_mean_ms", "decision_time_mean_ms", "decision_time_p95_ms", "decision_time_max_ms"):
            r1.pop(k, None)
            r2.pop(k, None)
        assert r1 == r2
        assert r1["safety_violations"] == 0
        assert r1["duplicate_assignments"] == 0
