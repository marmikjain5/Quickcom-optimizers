from __future__ import annotations

import ast
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import CartItem, Customer, DarkStore, Inventory, Order, OrderItem, Product
from app.predictions.inventory_forecast import (
    InventoryForecastService,
    compute_store_sku_forecast_metrics,
)
from app.predictions.models import InventoryForecast, PurchasePrediction, Reminder
from app.predictions.reminders import ReminderError, ReminderService
from app.predictions.service import PredictionService


def _make_base_entities(db: Session):
    store = DarkStore(
        code="TST-01",
        name="Test Hub",
        city="Bengaluru",
        area="Koramangala",
        latitude=12.93,
        longitude=77.62,
    )
    db.add(store)
    db.flush()

    cust = Customer(
        name="Test Customer",
        phone="+919999000001",
        email="test1@example.test",
        primary_dark_store_id=store.id,
    )
    db.add(cust)
    db.flush()

    milk = Product(
        sku="TST-MILK",
        name="Amul Milk 500ml",
        category="dairy",
        unit="500ml",
        pack_size=12,
        price_inr=28.0,
        is_seasonal=False,
        shelf_life_days=3,
    )
    eggs = Product(
        sku="TST-EGGS",
        name="Farm Eggs 12pk",
        category="eggs_protein",
        unit="12 pcs",
        pack_size=10,
        price_inr=102.0,
        is_seasonal=False,
        shelf_life_days=14,
    )
    bread = Product(
        sku="TST-BREAD",
        name="Brown Bread",
        category="bakery",
        unit="400g",
        pack_size=8,
        price_inr=50.0,
        is_seasonal=False,
        shelf_life_days=4,
    )
    icecream = Product(
        sku="TST-ICECREAM",
        name="Mango Ice Cream",
        category="seasonal",
        unit="750ml",
        pack_size=6,
        price_inr=195.0,
        is_seasonal=True,
        shelf_life_days=90,
    )
    db.add_all([milk, eggs, bread, icecream])
    db.flush()
    return store, cust, milk, eggs, bread, icecream


def _add_order(
    db: Session,
    customer_id: int,
    dark_store_id: int,
    product_id: int,
    order_date: date,
    qty: int = 1,
    status: str = "delivered",
    price: float = 50.0,
):
    dt = datetime.combine(order_date, time(9, 0), tzinfo=timezone.utc)
    o = Order(
        customer_id=customer_id,
        dark_store_id=dark_store_id,
        status=status,
        ordered_at=dt,
        delivered_at=dt if status == "delivered" else None,
        total_amount_inr=price * qty,
    )
    db.add(o)
    db.flush()
    db.add(OrderItem(order_id=o.id, product_id=product_id, quantity=qty, unit_price_inr=price))


def test_1_regular_purchase_prediction(db_session: Session):
    store, cust, milk, _, _, _ = _make_base_entities(db_session)
    anchor = date(2026, 12, 12)
    # 8 purchases strictly every 3 days ending 2 days ago (Dec 10) -> next Dec 13
    for k in range(8):
        d = anchor - timedelta(days=2 + (7 - k) * 3)
        _add_order(db_session, cust.id, store.id, milk.id, d, qty=2, price=28.0)
    # Also add a cancelled order yesterday that MUST be ignored
    _add_order(db_session, cust.id, store.id, milk.id, anchor - timedelta(days=1), qty=5, status="cancelled")
    db_session.commit()

    PredictionService.generate(db_session, as_of_date=anchor)
    pred = db_session.execute(
        select(PurchasePrediction).where(
            PurchasePrediction.customer_id == cust.id,
            PurchasePrediction.product_id == milk.id,
        )
    ).scalar_one()

    assert pred.purchase_count == 8
    assert pred.last_purchase_date == anchor - timedelta(days=2)
    assert abs(pred.average_interval_days - 3.0) <= 0.3
    assert abs((pred.predicted_next_purchase - (anchor + timedelta(days=1))).days) <= 1
    assert pred.confidence_score >= 0.70
    assert pred.confidence_label == "high"
    assert pred.predicted_quantity == 2
    assert pred.status == "active"


def test_2_irregular_purchase_prediction(db_session: Session):
    store, cust, _, eggs, _, _ = _make_base_entities(db_session)
    anchor = date(2026, 12, 12)
    # Irregular intervals: 2, 14, 4, 18, 3, 12 days
    offsets = [55, 53, 39, 35, 17, 14, 2]
    for off in offsets:
        _add_order(db_session, cust.id, store.id, eggs.id, anchor - timedelta(days=off), qty=1)
    db_session.commit()

    PredictionService.generate(db_session, as_of_date=anchor)
    pred = db_session.execute(
        select(PurchasePrediction).where(
            PurchasePrediction.customer_id == cust.id,
            PurchasePrediction.product_id == eggs.id,
        )
    ).scalar_one()

    assert pred.status == "active"
    assert pred.interval_std_days >= 3.0
    assert (pred.window_end_date - pred.window_start_date).days >= 6
    assert pred.confidence_score < 0.70


def test_3_new_customer_insufficient_history_fallback_and_no_reminder(db_session: Session):
    store, cust_new, milk, _, _, _ = _make_base_entities(db_session)
    # Create an established customer so store-category cohort median exists
    cust_old = Customer(
        name="Cohort Peer",
        phone="+919999000002",
        email="peer@example.test",
        primary_dark_store_id=store.id,
    )
    db_session.add(cust_old)
    db_session.flush()

    anchor = date(2026, 12, 12)
    for k in range(6):
        _add_order(db_session, cust_old.id, store.id, milk.id, anchor - timedelta(days=k * 4), qty=1)
    # New customer bought milk only once yesterday
    _add_order(db_session, cust_new.id, store.id, milk.id, anchor - timedelta(days=1), qty=1)
    db_session.add(
        Inventory(dark_store_id=store.id, product_id=milk.id, on_hand=50, reserved=0, incoming=0, safety_stock=5)
    )
    db_session.commit()

    PredictionService.generate(db_session, as_of_date=anchor)
    ReminderService.generate(db_session, as_of_date=anchor)

    pred = db_session.execute(
        select(PurchasePrediction).where(
            PurchasePrediction.customer_id == cust_new.id,
            PurchasePrediction.product_id == milk.id,
        )
    ).scalar_one()

    assert pred.status == "insufficient_data"
    assert pred.method == "fallback"
    assert pred.confidence_score <= 0.20
    assert pred.confidence_label == "low"
    assert abs(pred.average_interval_days - 4.0) <= 0.5

    rems = db_session.execute(
        select(Reminder).where(Reminder.customer_id == cust_new.id)
    ).scalars().all()
    assert len(rems) == 0


def test_4_lapsed_customer_suppresses_reminders_and_demand(db_session: Session):
    store, cust, milk, _, _, _ = _make_base_entities(db_session)
    anchor = date(2026, 12, 12)
    # Bought every 3 days from 90 days ago until 50 days ago, then stopped!
    for day_ago in range(90, 49, -3):
        _add_order(db_session, cust.id, store.id, milk.id, anchor - timedelta(days=day_ago), qty=2)
    db_session.add(
        Inventory(dark_store_id=store.id, product_id=milk.id, on_hand=50, reserved=0, incoming=0, safety_stock=5)
    )
    db_session.commit()

    PredictionService.generate(db_session, as_of_date=anchor)
    ReminderService.generate(db_session, as_of_date=anchor)
    InventoryForecastService.generate(db_session, as_of_date=anchor, dark_store_id=store.id)

    pred = db_session.execute(
        select(PurchasePrediction).where(
            PurchasePrediction.customer_id == cust.id,
            PurchasePrediction.product_id == milk.id,
        )
    ).scalar_one()
    assert pred.status == "lapsed"
    assert pred.prob_24h == 0.0
    assert pred.prob_48h == 0.0
    assert pred.confidence_label == "low"

    rems = db_session.execute(select(Reminder).where(Reminder.customer_id == cust.id)).scalars().all()
    assert len(rems) == 0

    fc = db_session.execute(
        select(InventoryForecast).where(
            InventoryForecast.dark_store_id == store.id,
            InventoryForecast.product_id == milk.id,
            InventoryForecast.horizon_hours == 24,
        )
    ).scalar_one()
    assert fc.predicted_demand == 0.0


def test_5_seasonal_product_multiplier_in_season_vs_off_season(db_session: Session):
    store, cust, _, _, _, icecream = _make_base_entities(db_session)
    # Add 2 peer customers so product-level seasonal curve is clear
    peers = [
        Customer(
            name=f"Peer {i}",
            phone=f"+91999900010{i}",
            email=f"p{i}@example.test",
            primary_dark_store_id=store.id,
        )
        for i in range(2)
    ]
    db_session.add_all(peers)
    db_session.flush()

    anchor = date(2026, 12, 12)
    # Customer has steady 6-day purchases for icecream
    for day_ago in range(72, 0, -6):
        _add_order(db_session, cust.id, store.id, icecream.id, anchor - timedelta(days=day_ago), qty=1)

    # Peers surge heavily in the most recent 10 days (peak season)
    for p in peers:
        for d_ago in [65, 50, 35, 11, 9, 7, 5, 3, 2, 1]:
            _add_order(db_session, p.id, store.id, icecream.id, anchor - timedelta(days=d_ago), qty=2)
    db_session.commit()

    in_season_preds = PredictionService.compute_predictions(
        db_session, as_of_date=anchor, customer_ids=[cust.id]
    )
    in_pred = in_season_preds[0]

    # Off-season cutoff (at day_ago=25, before the surge)
    off_anchor = anchor - timedelta(days=25)
    off_season_preds = PredictionService.compute_predictions(
        db_session, as_of_date=off_anchor, customer_ids=[cust.id]
    )
    off_pred = off_season_preds[0]

    assert in_pred.explanation_json["seasonal_index"] > 1.15
    assert off_pred.explanation_json["seasonal_index"] < in_pred.explanation_json["seasonal_index"]
    assert in_pred.average_interval_days < off_pred.average_interval_days


def test_6_dark_store_shortage_spec_examples_and_stock_components():
    # Milk: demand 150 vs 180 stock -> ok, 0 replenishment
    milk_fc = compute_store_sku_forecast_metrics(
        predicted_demand=150.0,
        demand_variance=100.0,
        on_hand=180,
        reserved=0,
        incoming_arriving=0,
        expected_wastage=0.0,
        safety_stock=10,
        pack_size=12,
    )
    assert milk_fc["risk_level"] == "ok"
    assert milk_fc["projected_shortage"] == 0.0
    assert milk_fc["recommended_replenishment"] == 0

    # Eggs: demand 120 vs 80 stock -> critical shortage with pack-size rounding
    eggs_fc = compute_store_sku_forecast_metrics(
        predicted_demand=120.0,
        demand_variance=64.0,
        on_hand=80,
        reserved=0,
        incoming_arriving=0,
        expected_wastage=0.0,
        safety_stock=10,
        pack_size=12,
    )
    assert eggs_fc["risk_level"] == "critical"
    assert eggs_fc["projected_shortage"] == 50.0  # 120 + 10 - 80
    assert eggs_fc["recommended_replenishment"] == 60  # ceil(50 / 12) * 12

    # Bread: demand 90 vs 110 stock -> ok
    bread_fc = compute_store_sku_forecast_metrics(
        predicted_demand=90.0,
        demand_variance=49.0,
        on_hand=110,
        reserved=0,
        incoming_arriving=0,
        expected_wastage=0.0,
        safety_stock=10,
        pack_size=8,
    )
    assert bread_fc["risk_level"] == "ok"
    assert bread_fc["recommended_replenishment"] == 0

    # Watch state + reserved, incoming, wastage check:
    # net = 100 - 15 + 20 - 5 = 100; demand=92, safety=15 -> 92 <= 100 < 107 -> watch
    watch_fc = compute_store_sku_forecast_metrics(
        predicted_demand=92.0,
        demand_variance=25.0,
        on_hand=100,
        reserved=15,
        incoming_arriving=20,
        expected_wastage=5.0,
        safety_stock=15,
        pack_size=10,
    )
    assert watch_fc["risk_level"] == "watch"
    assert watch_fc["projected_shortage"] == 7.0
    assert watch_fc["recommended_replenishment"] == 10


def test_7_reminder_generation_idempotent_and_respects_disable(db_session: Session):
    store, cust, milk, _, _, _ = _make_base_entities(db_session)
    anchor = date(2026, 12, 12)
    # Due today (last purchase 3 days ago, 3d interval)
    for k in range(6):
        _add_order(db_session, cust.id, store.id, milk.id, anchor - timedelta(days=3 + k * 3), qty=1)
    db_session.add(
        Inventory(dark_store_id=store.id, product_id=milk.id, on_hand=30, reserved=0, incoming=0, safety_stock=5)
    )
    db_session.commit()

    PredictionService.generate(db_session, as_of_date=anchor)
    res1 = ReminderService.generate(db_session, as_of_date=anchor)
    res2 = ReminderService.generate(db_session, as_of_date=anchor)

    assert res1["created"] == 1
    assert res2["created"] == 0  # idempotent

    rem = db_session.execute(select(Reminder).where(Reminder.customer_id == cust.id)).scalar_one()
    ReminderService.disable_product_reminders(db_session, rem.reminder_id)

    # Clear reminder row to verify preference blocks re-creation
    db_session.delete(rem)
    db_session.commit()
    res3 = ReminderService.generate(db_session, as_of_date=anchor)
    assert res3["created"] == 0
    assert res3["skipped_disabled"] == 1


def test_8_snooze_resurface_and_dismiss(db_session: Session):
    store, cust, milk, _, _, _ = _make_base_entities(db_session)
    anchor = date(2026, 12, 12)
    for k in range(6):
        _add_order(db_session, cust.id, store.id, milk.id, anchor - timedelta(days=3 + k * 3), qty=1)
    db_session.add(
        Inventory(dark_store_id=store.id, product_id=milk.id, on_hand=30, reserved=0, incoming=0, safety_stock=5)
    )
    db_session.commit()

    PredictionService.generate(db_session, as_of_date=anchor)
    ReminderService.generate(db_session, as_of_date=anchor)
    rem = db_session.execute(select(Reminder)).scalar_one()

    snoozed = ReminderService.snooze(db_session, rem.reminder_id, days=2, as_of_date=anchor)
    assert snoozed.status == "snoozed"
    assert snoozed.snoozed_until == anchor + timedelta(days=2)

    # Before snoozed_until -> remains snoozed
    before_list = ReminderService.list_customer_reminders(
        db_session, cust.id, as_of_date=anchor + timedelta(days=1)
    )
    assert before_list[0]["status"] == "snoozed"

    # On/after snoozed_until -> resurfaces to pending
    after_list = ReminderService.list_customer_reminders(
        db_session, cust.id, as_of_date=anchor + timedelta(days=2)
    )
    assert after_list[0]["status"] == "pending"

    dismissed = ReminderService.dismiss(db_session, rem.reminder_id)
    assert dismissed.status == "dismissed"
    active_after_dismiss = ReminderService.list_customer_reminders(
        db_session, cust.id, as_of_date=anchor + timedelta(days=2)
    )
    assert len(active_after_dismiss) == 0


def test_9_add_to_cart_confirmation_stock_and_no_order_created(db_session: Session):
    store, cust, milk, eggs, _, _ = _make_base_entities(db_session)
    anchor = date(2026, 12, 12)
    for k in range(6):
        _add_order(db_session, cust.id, store.id, milk.id, anchor - timedelta(days=3 + k * 3), qty=1)
    db_session.add(
        Inventory(dark_store_id=store.id, product_id=milk.id, on_hand=10, reserved=2, incoming=0, safety_stock=2)
    )
    db_session.add(
        Inventory(dark_store_id=store.id, product_id=eggs.id, on_hand=2, reserved=2, incoming=0, safety_stock=2)
    )
    db_session.commit()

    orders_before = db_session.execute(select(Order)).scalars().all()

    PredictionService.generate(db_session, as_of_date=anchor)
    ReminderService.generate(db_session, as_of_date=anchor)
    rem = db_session.execute(select(Reminder)).scalar_one()

    # Unconfirmed must fail
    with pytest.raises(ReminderError) as exc_unconf:
        ReminderService.add_predicted_to_cart(
            db_session, cust.id, milk.id, quantity=2, confirmed=False, reminder_id=rem.reminder_id
        )
    assert exc_unconf.value.status_code == 422

    # Out of stock must fail
    with pytest.raises(ReminderError) as exc_oos:
        ReminderService.add_predicted_to_cart(
            db_session, cust.id, eggs.id, quantity=1, confirmed=True
        )
    assert exc_oos.value.status_code == 409

    # Valid confirmed add succeeds, converts reminder, creates CartItem, creates NO Order
    res = ReminderService.add_predicted_to_cart(
        db_session, cust.id, milk.id, quantity=2, confirmed=True, reminder_id=rem.reminder_id
    )
    assert res["order_created"] is False
    assert res["quantity_added"] == 2

    db_session.refresh(rem)
    assert rem.status == "converted"

    cart_items = db_session.execute(select(CartItem)).scalars().all()
    assert len(cart_items) == 1
    assert cart_items[0].source == "predicted_reminder"

    orders_after = db_session.execute(select(Order)).scalars().all()
    assert len(orders_after) == len(orders_before)


def test_anti_leakage_no_ground_truth_imports_and_as_of_date_isolation(db_session: Session):
    # 1. Static check: no production prediction file imports gt_models or SyntheticGroundTruth
    pred_dir = Path(__file__).resolve().parents[1] / "app" / "predictions"
    for py_file in pred_dir.glob("*.py"):
        if py_file.name == "gt_models.py":
            continue
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert "gt_models" not in node.module, f"{py_file.name} must not import gt_models"
            if isinstance(node, ast.Name):
                assert node.id != "SyntheticGroundTruth", f"{py_file.name} references ground truth"
        assert "f02_synthetic_ground_truth" not in source

    # 2. Temporal isolation: future orders after as_of_date must not affect predictions
    store, cust, milk, _, _, _ = _make_base_entities(db_session)
    cutoff = date(2026, 12, 1)
    for k in range(5):
        _add_order(db_session, cust.id, store.id, milk.id, cutoff - timedelta(days=k * 5), qty=1)
    # Add future orders after cutoff with completely different qty & cadence
    _add_order(db_session, cust.id, store.id, milk.id, cutoff + timedelta(days=1), qty=9)
    _add_order(db_session, cust.id, store.id, milk.id, cutoff + timedelta(days=2), qty=9)
    db_session.commit()

    recs = PredictionService.compute_predictions(db_session, as_of_date=cutoff, customer_ids=[cust.id])
    assert len(recs) == 1
    assert recs[0].purchase_count == 5
    assert recs[0].last_purchase_date == cutoff
    assert recs[0].predicted_quantity == 1
