from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from scripts.seed_feature02 import seed_feature02


def test_api_end_to_end_contracts(client: TestClient, db_session: Session):
    # Health check
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # Seed small deterministic dataset (45 days, 150 customers -> fast for API test)
    seed_feature02(db_session, seed=7, days=45, customers_count=150, end_date=date.today(), reset=True)

    # Generate predictions + reminders via API
    gen_pred = client.post("/api/predictions/generate", json={"generate_reminders": True})
    assert gen_pred.status_code == 200
    gen_data = gen_pred.json()
    assert gen_data["total_predictions"] > 0
    assert "duration_ms" in gen_data

    # Idempotent re-run updates rather than duplicates
    gen_pred_2 = client.post("/api/predictions/generate", json={"generate_reminders": True})
    assert gen_pred_2.status_code == 200
    assert gen_pred_2.json()["total_predictions"] == gen_data["total_predictions"]

    # Generate forecasts
    gen_fc = client.post("/api/inventory/forecast/generate", json={})
    assert gen_fc.status_code == 200
    assert gen_fc.json()["total_forecasts"] > 0

    # Dashboard options
    opts = client.get("/api/predictions/dashboard/options")
    assert opts.status_code == 200
    opts_json = opts.json()
    assert len(opts_json["dark_stores"]) == 5
    assert len(opts_json["customers"]) == 150
    assert len(opts_json["categories"]) >= 8

    cust_id = opts_json["customers"][0]["id"]
    store_id = opts_json["dark_stores"][0]["id"]
    prod_id = opts_json["products"][0]["id"]

    # Customer predictions + filters + 404
    c_preds = client.get(f"/api/predictions/customer/{cust_id}")
    assert c_preds.status_code == 200
    assert c_preds.json()["total"] >= 1
    assert client.get("/api/predictions/customer/999999").status_code == 404

    # Product pattern + 404
    p_pat = client.get(f"/api/predictions/product/{prod_id}")
    assert p_pat.status_code == 200
    assert "interval_distribution" in p_pat.json()
    assert client.get("/api/predictions/product/999999").status_code == 404

    # Upcoming predictions
    up = client.get(f"/api/predictions/upcoming?dark_store_id={store_id}&horizon_days=7")
    assert up.status_code == 200
    assert "items" in up.json()

    # Inventory forecast + horizon validation + 404
    fc_res = client.get(f"/api/inventory/forecast/{store_id}?horizon=24")
    assert fc_res.status_code == 200
    assert fc_res.json()["total"] == 120
    assert client.get(f"/api/inventory/forecast/{store_id}?horizon=72").status_code == 422
    assert client.get("/api/inventory/forecast/999999?horizon=24").status_code == 404

    # Dashboard overview
    ov = client.get(f"/api/predictions/dashboard/overview?dark_store_id={store_id}&horizon_hours=24")
    assert ov.status_code == 200
    ov_json = ov.json()
    assert "kpis" in ov_json
    assert "product_frequency_distribution" in ov_json
    assert "confidence_distribution" in ov_json

    # Reminders endpoints + actions + cart confirmation
    # Find a customer with at least 1 reminder
    target_rem = None
    for c in opts_json["customers"][:30]:
        r_resp = client.get(f"/api/reminders/{c['id']}")
        assert r_resp.status_code == 200
        rems = r_resp.json()["reminders"]
        if rems:
            for r in rems:
                if r["availability_status"] != "out_of_stock":
                    target_rem = r
                    break
        if target_rem:
            break

    assert target_rem is not None
    rid = target_rem["reminder_id"]

    # Update quantity
    patch_q = client.patch(f"/api/reminders/{rid}/quantity", json={"quantity": 2})
    assert patch_q.status_code == 200
    assert patch_q.json()["suggested_quantity"] == 2

    # Snooze
    snz = client.post(f"/api/reminders/{rid}/snooze", json={"days": 2})
    assert snz.status_code == 200
    assert snz.json()["status"] == "snoozed"

    # Unconfirmed cart add fails 422
    bad_cart = client.post(
        "/api/cart/add-predicted",
        json={
            "customer_id": target_rem["customer_id"],
            "product_id": target_rem["product_id"],
            "quantity": 1,
            "reminder_id": rid,
            "confirmed": False,
        },
    )
    assert bad_cart.status_code == 422

    # Confirmed cart add succeeds and sets order_created=False
    ok_cart = client.post(
        "/api/cart/add-predicted",
        json={
            "customer_id": target_rem["customer_id"],
            "product_id": target_rem["product_id"],
            "quantity": 1,
            "reminder_id": rid,
            "confirmed": True,
        },
    )
    assert ok_cart.status_code == 200
    assert ok_cart.json()["order_created"] is False

    # Snoozing already converted reminder returns 409 Conflict
    conflict_snz = client.post(f"/api/reminders/{rid}/snooze", json={"days": 1})
    assert conflict_snz.status_code == 409

    # Cart GET reflects added item
    cart_get = client.get(f"/api/cart/{target_rem['customer_id']}")
    assert cart_get.status_code == 200
    assert cart_get.json()["total_items"] >= 1
