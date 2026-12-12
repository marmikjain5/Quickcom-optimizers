from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.core import Cart, CartItem, Customer, DarkStore, Product
from app.predictions.features import extract_feature_dataset
from app.predictions.inventory_forecast import InventoryForecastService
from app.predictions.models import InventoryForecast, PurchasePrediction
from app.predictions.reminders import ReminderError, ReminderService
from app.predictions.simulator import SCENARIOS, run_multi_seed_scenario
from app.predictions.schemas import (
    AddPredictedToCartRequest,
    AddPredictedToCartResponse,
    CartItemOut,
    ConfidenceDistOut,
    CustomerCartResponse,
    CustomerRemindersResponse,
    DashboardOptionsResponse,
    DashboardOverviewResponse,
    FilterCustomerOption,
    FilterProductOption,
    FilterStoreOption,
    FrequencyBucketOut,
    GenerateForecastRequest,
    GenerateForecastResponse,
    GeneratePredictionsRequest,
    GeneratePredictionsResponse,
    GenerateRemindersRequest,
    IntervalBucket,
    InventoryForecastOut,
    PaginatedInventoryForecastResponse,
    PaginatedPredictionsResponse,
    PredictionItemOut,
    ProductPatternResponse,
    ReminderActionResponse,
    RunScenarioRequest,
    ScenarioRunResponse,
    SnoozeReminderRequest,
    UpdateReminderQuantityRequest,
)
from app.predictions.seasonality import compute_product_seasonal_indices
from app.predictions.service import PredictionService

router = APIRouter(tags=["Feature 02 - Predicting Customer Needs"])


def _to_prediction_out(
    pred: PurchasePrediction,
    cust: Customer,
    prod: Product,
    store: DarkStore,
) -> PredictionItemOut:
    return PredictionItemOut(
        prediction_id=pred.prediction_id,
        customer_id=pred.customer_id,
        customer_name=cust.name,
        product_id=pred.product_id,
        sku=prod.sku,
        product_name=prod.name,
        category=prod.category,
        unit=prod.unit,
        price_inr=prod.price_inr,
        image_url=prod.image_url,
        dark_store_id=pred.dark_store_id,
        dark_store_code=store.code,
        last_purchase_date=pred.last_purchase_date,
        predicted_next_purchase=pred.predicted_next_purchase,
        window_start_date=pred.window_start_date,
        window_end_date=pred.window_end_date,
        average_interval_days=pred.average_interval_days,
        interval_std_days=pred.interval_std_days,
        purchase_count=pred.purchase_count,
        confidence_score=pred.confidence_score,
        confidence_label=pred.confidence_label,
        predicted_quantity=pred.predicted_quantity,
        prob_24h=pred.prob_24h,
        prob_48h=pred.prob_48h,
        status=pred.status,
        method=pred.method,
        explanation=pred.explanation,
        model_version=pred.model_version,
        as_of_date=pred.as_of_date,
    )


def _to_forecast_out(
    fc: InventoryForecast,
    store: DarkStore,
    prod: Product,
) -> InventoryForecastOut:
    return InventoryForecastOut(
        forecast_id=fc.forecast_id,
        dark_store_id=fc.dark_store_id,
        dark_store_code=store.code,
        dark_store_name=store.name,
        product_id=fc.product_id,
        sku=prod.sku,
        product_name=prod.name,
        category=prod.category,
        pack_size=prod.pack_size,
        horizon_hours=fc.horizon_hours,
        predicted_demand=fc.predicted_demand,
        demand_lower=fc.demand_lower,
        demand_upper=fc.demand_upper,
        available_stock=fc.available_stock,
        reserved_stock=fc.reserved_stock,
        incoming_stock=fc.incoming_stock,
        expected_wastage=fc.expected_wastage,
        safety_stock=fc.safety_stock,
        projected_shortage=fc.projected_shortage,
        recommended_replenishment=fc.recommended_replenishment,
        risk_level=fc.risk_level,
        status=fc.status,
        forecast_date=fc.forecast_date,
        reason=fc.reason,
    )


@router.get("/predictions/customer/{customer_id}", response_model=PaginatedPredictionsResponse)
def get_customer_predictions(
    customer_id: int,
    category: str | None = None,
    sku: str | None = None,
    min_confidence: float | None = Query(default=None, ge=0.0, le=1.0),
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    cust = db.get(Customer, customer_id)
    if cust is None:
        raise HTTPException(status_code=404, detail=f"Customer {customer_id} not found.")

    base_stmt = (
        select(PurchasePrediction, Customer, Product, DarkStore)
        .join(Customer, Customer.id == PurchasePrediction.customer_id)
        .join(Product, Product.id == PurchasePrediction.product_id)
        .join(DarkStore, DarkStore.id == PurchasePrediction.dark_store_id)
        .where(PurchasePrediction.customer_id == customer_id)
    )
    if category:
        base_stmt = base_stmt.where(Product.category == category)
    if sku:
        base_stmt = base_stmt.where(Product.sku == sku)
    if min_confidence is not None:
        base_stmt = base_stmt.where(PurchasePrediction.confidence_score >= min_confidence)
    if status:
        base_stmt = base_stmt.where(PurchasePrediction.status == status)

    total = db.execute(select(func.count()).select_from(base_stmt.subquery())).scalar_one()
    rows = db.execute(
        base_stmt.order_by(PurchasePrediction.predicted_next_purchase.asc())
        .limit(limit)
        .offset(offset)
    ).all()

    return PaginatedPredictionsResponse(
        total=int(total),
        limit=limit,
        offset=offset,
        items=[_to_prediction_out(p, c, pr, s) for p, c, pr, s in rows],
    )


@router.get("/predictions/product/{product_id}", response_model=ProductPatternResponse)
def get_product_prediction_pattern(
    product_id: int,
    db: Session = Depends(get_db),
):
    prod = db.get(Product, product_id)
    if prod is None:
        raise HTTPException(status_code=404, detail=f"Product {product_id} not found.")

    preds = db.execute(
        select(PurchasePrediction).where(PurchasePrediction.product_id == product_id)
    ).scalars().all()

    active_preds = [p for p in preds if p.status == "active"]
    lapsed_count = sum(1 for p in preds if p.status == "lapsed")

    if preds:
        intervals = [p.average_interval_days for p in active_preds] or [p.average_interval_days for p in preds]
        sorted_iv = sorted(intervals)
        mid = len(sorted_iv) // 2
        median_iv = sorted_iv[mid] if len(sorted_iv) % 2 == 1 else (sorted_iv[mid - 1] + sorted_iv[mid]) / 2.0
        mean_iv = sum(intervals) / len(intervals)
        mean_freq_30d = 30.0 / max(mean_iv, 1.0)
    else:
        intervals = []
        median_iv = 0.0
        mean_iv = 0.0
        mean_freq_30d = 0.0

    # Seasonal index from order history
    as_of = max((p.as_of_date for p in preds), default=date.today())
    ds = extract_feature_dataset(db, as_of_date=as_of)
    seasonal_map = compute_product_seasonal_indices(ds.order_events_df, as_of_date=as_of)
    seasonal_idx = seasonal_map.get(product_id, 1.0)

    buckets = [
        ("1-3d", lambda x: 1.0 <= x <= 3.5),
        ("4-7d", lambda x: 3.5 < x <= 7.5),
        ("8-14d", lambda x: 7.5 < x <= 14.5),
        ("15-30d", lambda x: 14.5 < x <= 30.5),
        ("30d+", lambda x: x > 30.5),
    ]
    dist = [
        IntervalBucket(bucket=label, count=sum(1 for x in intervals if fn(x)))
        for label, fn in buckets
    ]

    return ProductPatternResponse(
        product_id=prod.id,
        sku=prod.sku,
        name=prod.name,
        category=prod.category,
        unit=prod.unit,
        pack_size=prod.pack_size,
        price_inr=prod.price_inr,
        is_seasonal=prod.is_seasonal,
        buyer_count=len(preds),
        active_buyer_count=len(active_preds),
        lapsed_buyer_count=lapsed_count,
        mean_interval_days=round(mean_iv, 2),
        median_interval_days=round(median_iv, 2),
        mean_frequency_per_30d=round(mean_freq_30d, 2),
        seasonal_index=seasonal_idx,
        interval_distribution=dist,
    )


@router.post("/predictions/generate", response_model=GeneratePredictionsResponse)
def generate_predictions(
    body: GeneratePredictionsRequest | None = None,
    db: Session = Depends(get_db),
):
    req = body or GeneratePredictionsRequest()
    if req.customer_id is not None and db.get(Customer, req.customer_id) is None:
        raise HTTPException(status_code=404, detail=f"Customer {req.customer_id} not found.")

    cids = [req.customer_id] if req.customer_id is not None else None
    result = PredictionService.generate(db, as_of_date=req.as_of_date, customer_ids=cids)

    rem_res = None
    if req.generate_reminders:
        rem_res = ReminderService.generate(db, as_of_date=req.as_of_date, customer_ids=cids)

    return GeneratePredictionsResponse(**result, reminders_result=rem_res)


@router.get("/predictions/upcoming", response_model=PaginatedPredictionsResponse)
def get_upcoming_predictions(
    dark_store_id: int | None = None,
    category: str | None = None,
    sku: str | None = None,
    customer_id: int | None = None,
    horizon_days: int = Query(default=7, ge=1, le=90),
    min_confidence: float | None = Query(default=None, ge=0.0, le=1.0),
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    latest_as_of = db.execute(select(func.max(PurchasePrediction.as_of_date))).scalar_one()
    anchor = latest_as_of or date.today()
    min_dt = anchor - timedelta(days=1)
    max_dt = anchor + timedelta(days=horizon_days)

    stmt = (
        select(PurchasePrediction, Customer, Product, DarkStore)
        .join(Customer, Customer.id == PurchasePrediction.customer_id)
        .join(Product, Product.id == PurchasePrediction.product_id)
        .join(DarkStore, DarkStore.id == PurchasePrediction.dark_store_id)
        .where(PurchasePrediction.predicted_next_purchase >= min_dt)
        .where(PurchasePrediction.predicted_next_purchase <= max_dt)
    )
    if dark_store_id is not None:
        stmt = stmt.where(PurchasePrediction.dark_store_id == dark_store_id)
    if category:
        stmt = stmt.where(Product.category == category)
    if sku:
        stmt = stmt.where(Product.sku == sku)
    if customer_id is not None:
        stmt = stmt.where(PurchasePrediction.customer_id == customer_id)
    if min_confidence is not None:
        stmt = stmt.where(PurchasePrediction.confidence_score >= min_confidence)
    if status:
        stmt = stmt.where(PurchasePrediction.status == status)
    else:
        stmt = stmt.where(PurchasePrediction.status != "lapsed")

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(
            PurchasePrediction.predicted_next_purchase.asc(),
            PurchasePrediction.confidence_score.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    return PaginatedPredictionsResponse(
        total=int(total),
        limit=limit,
        offset=offset,
        items=[_to_prediction_out(p, c, pr, s) for p, c, pr, s in rows],
    )


@router.post("/reminders/generate")
def generate_reminders(
    body: GenerateRemindersRequest | None = None,
    db: Session = Depends(get_db),
):
    req = body or GenerateRemindersRequest()
    if req.customer_id is not None and db.get(Customer, req.customer_id) is None:
        raise HTTPException(status_code=404, detail=f"Customer {req.customer_id} not found.")
    cids = [req.customer_id] if req.customer_id is not None else None
    return ReminderService.generate(db, as_of_date=req.as_of_date, customer_ids=cids)


@router.get("/reminders/{customer_id}", response_model=CustomerRemindersResponse)
def get_customer_reminders(
    customer_id: int,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
):
    cust = db.get(Customer, customer_id)
    if cust is None:
        raise HTTPException(status_code=404, detail=f"Customer {customer_id} not found.")
    store = db.get(DarkStore, cust.primary_dark_store_id)
    try:
        reminders = ReminderService.list_customer_reminders(
            db, customer_id=customer_id, include_inactive=include_inactive
        )
    except ReminderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    low_conf_rows = db.execute(
        select(PurchasePrediction, Customer, Product, DarkStore)
        .join(Customer, Customer.id == PurchasePrediction.customer_id)
        .join(Product, Product.id == PurchasePrediction.product_id)
        .join(DarkStore, DarkStore.id == PurchasePrediction.dark_store_id)
        .where(
            PurchasePrediction.customer_id == customer_id,
            PurchasePrediction.confidence_label == "low",
            PurchasePrediction.status != "lapsed",
        )
        .order_by(PurchasePrediction.predicted_next_purchase.asc())
        .limit(10)
    ).all()

    return CustomerRemindersResponse(
        customer_id=cust.id,
        customer_name=cust.name,
        dark_store_id=cust.primary_dark_store_id,
        dark_store_name=store.name if store else "",
        reminders=reminders,
        low_confidence_items=[_to_prediction_out(p, c, pr, s) for p, c, pr, s in low_conf_rows],
    )


@router.post("/reminders/{reminder_id}/snooze", response_model=ReminderActionResponse)
def snooze_reminder(
    reminder_id: int,
    body: SnoozeReminderRequest | None = None,
    db: Session = Depends(get_db),
):
    req = body or SnoozeReminderRequest()
    try:
        rem = ReminderService.snooze(
            db, reminder_id=reminder_id, days=req.days, snoozed_until=req.snoozed_until
        )
    except ReminderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return ReminderActionResponse(
        reminder_id=rem.reminder_id,
        status=rem.status,
        snoozed_until=rem.snoozed_until,
        suggested_quantity=rem.suggested_quantity,
        updated_at=rem.updated_at,
    )


@router.post("/reminders/{reminder_id}/dismiss", response_model=ReminderActionResponse)
def dismiss_reminder(reminder_id: int, db: Session = Depends(get_db)):
    try:
        rem = ReminderService.dismiss(db, reminder_id=reminder_id)
    except ReminderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return ReminderActionResponse(
        reminder_id=rem.reminder_id,
        status=rem.status,
        snoozed_until=rem.snoozed_until,
        suggested_quantity=rem.suggested_quantity,
        updated_at=rem.updated_at,
    )


@router.post("/reminders/{reminder_id}/disable", response_model=ReminderActionResponse)
def disable_reminder(reminder_id: int, db: Session = Depends(get_db)):
    try:
        rem = ReminderService.disable_product_reminders(db, reminder_id=reminder_id)
    except ReminderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return ReminderActionResponse(
        reminder_id=rem.reminder_id,
        status=rem.status,
        snoozed_until=rem.snoozed_until,
        suggested_quantity=rem.suggested_quantity,
        updated_at=rem.updated_at,
    )


@router.patch("/reminders/{reminder_id}/quantity", response_model=ReminderActionResponse)
def update_reminder_quantity(
    reminder_id: int,
    body: UpdateReminderQuantityRequest,
    db: Session = Depends(get_db),
):
    try:
        rem = ReminderService.update_suggested_quantity(db, reminder_id=reminder_id, quantity=body.quantity)
    except ReminderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return ReminderActionResponse(
        reminder_id=rem.reminder_id,
        status=rem.status,
        snoozed_until=rem.snoozed_until,
        suggested_quantity=rem.suggested_quantity,
        updated_at=rem.updated_at,
    )


@router.post("/cart/add-predicted", response_model=AddPredictedToCartResponse)
def add_predicted_to_cart(body: AddPredictedToCartRequest, db: Session = Depends(get_db)):
    try:
        result = ReminderService.add_predicted_to_cart(
            db,
            customer_id=body.customer_id,
            product_id=body.product_id,
            quantity=body.quantity,
            confirmed=body.confirmed,
            reminder_id=body.reminder_id,
        )
    except ReminderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return AddPredictedToCartResponse(**result)


@router.get("/cart/{customer_id}", response_model=CustomerCartResponse)
def get_customer_cart(customer_id: int, db: Session = Depends(get_db)):
    cust = db.get(Customer, customer_id)
    if cust is None:
        raise HTTPException(status_code=404, detail=f"Customer {customer_id} not found.")
    cart = db.execute(
        select(Cart).where(Cart.customer_id == customer_id, Cart.status == "active")
    ).scalar_one_or_none()
    if cart is None:
        return CustomerCartResponse(
            cart_id=None,
            customer_id=customer_id,
            dark_store_id=cust.primary_dark_store_id,
            items=[],
            total_items=0,
            subtotal_inr=0.0,
        )
    rows = db.execute(
        select(CartItem, Product)
        .join(Product, Product.id == CartItem.product_id)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.added_at.desc())
    ).all()
    items = [
        CartItemOut(
            product_id=prod.id,
            sku=prod.sku,
            product_name=prod.name,
            unit=prod.unit,
            price_inr=prod.price_inr,
            quantity=ci.quantity,
            source=ci.source,
            line_total_inr=round(prod.price_inr * ci.quantity, 2),
        )
        for ci, prod in rows
    ]
    return CustomerCartResponse(
        cart_id=cart.id,
        customer_id=customer_id,
        dark_store_id=cart.dark_store_id,
        items=items,
        total_items=sum(i.quantity for i in items),
        subtotal_inr=round(sum(i.line_total_inr for i in items), 2),
    )


@router.get("/inventory/forecast/{dark_store_id}", response_model=PaginatedInventoryForecastResponse)
def get_inventory_forecast(
    dark_store_id: int,
    horizon: int = Query(default=24, description="Horizon in hours: 24 or 48"),
    category: str | None = None,
    sku: str | None = None,
    risk_level: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    if horizon not in (24, 48):
        raise HTTPException(status_code=422, detail="horizon must be 24 or 48.")
    store = db.get(DarkStore, dark_store_id)
    if store is None:
        raise HTTPException(status_code=404, detail=f"Dark store {dark_store_id} not found.")

    latest_date = db.execute(
        select(func.max(InventoryForecast.forecast_date)).where(
            InventoryForecast.dark_store_id == dark_store_id,
            InventoryForecast.horizon_hours == horizon,
        )
    ).scalar_one()
    if latest_date is None:
        return PaginatedInventoryForecastResponse(total=0, limit=limit, offset=offset, items=[])

    stmt = (
        select(InventoryForecast, DarkStore, Product)
        .join(DarkStore, DarkStore.id == InventoryForecast.dark_store_id)
        .join(Product, Product.id == InventoryForecast.product_id)
        .where(
            InventoryForecast.dark_store_id == dark_store_id,
            InventoryForecast.horizon_hours == horizon,
            InventoryForecast.forecast_date == latest_date,
        )
    )
    if category:
        stmt = stmt.where(Product.category == category)
    if sku:
        stmt = stmt.where(Product.sku == sku)
    if risk_level:
        stmt = stmt.where(InventoryForecast.risk_level == risk_level)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(
            InventoryForecast.projected_shortage.desc(),
            InventoryForecast.predicted_demand.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    return PaginatedInventoryForecastResponse(
        total=int(total),
        limit=limit,
        offset=offset,
        items=[_to_forecast_out(fc, st, pr) for fc, st, pr in rows],
    )


@router.post("/inventory/forecast/generate", response_model=GenerateForecastResponse)
def generate_inventory_forecasts(
    body: GenerateForecastRequest | None = None,
    db: Session = Depends(get_db),
):
    req = body or GenerateForecastRequest()
    if req.dark_store_id is not None and db.get(DarkStore, req.dark_store_id) is None:
        raise HTTPException(status_code=404, detail=f"Dark store {req.dark_store_id} not found.")
    result = InventoryForecastService.generate(
        db, as_of_date=req.as_of_date, dark_store_id=req.dark_store_id
    )
    return GenerateForecastResponse(**result)


@router.get("/predictions/dashboard/options", response_model=DashboardOptionsResponse)
def get_dashboard_options(db: Session = Depends(get_db)):
    stores = db.execute(select(DarkStore).order_by(DarkStore.id.asc())).scalars().all()
    customers = db.execute(select(Customer).order_by(Customer.id.asc())).scalars().all()
    products = db.execute(select(Product).order_by(Product.category.asc(), Product.name.asc())).scalars().all()
    categories = sorted({p.category for p in products})

    return DashboardOptionsResponse(
        dark_stores=[
            FilterStoreOption(id=s.id, code=s.code, name=s.name, city=s.city) for s in stores
        ],
        customers=[
            FilterCustomerOption(
                id=c.id,
                name=c.name,
                primary_dark_store_id=c.primary_dark_store_id,
                segment_tag=c.segment_tag,
            )
            for c in customers
        ],
        categories=categories,
        products=[
            FilterProductOption(
                id=p.id,
                sku=p.sku,
                name=p.name,
                category=p.category,
                is_seasonal=p.is_seasonal,
            )
            for p in products
        ],
    )


@router.get("/predictions/dashboard/overview", response_model=DashboardOverviewResponse)
def get_dashboard_overview(
    customer_id: int | None = None,
    dark_store_id: int | None = None,
    category: str | None = None,
    sku: str | None = None,
    horizon_hours: int = Query(default=24),
    horizon_days: int = Query(default=7, ge=1, le=90),
    db: Session = Depends(get_db),
):
    if horizon_hours not in (24, 48):
        raise HTTPException(status_code=422, detail="horizon_hours must be 24 or 48.")

    # Filtered predictions
    pred_stmt = (
        select(PurchasePrediction, Product)
        .join(Product, Product.id == PurchasePrediction.product_id)
    )
    if customer_id is not None:
        pred_stmt = pred_stmt.where(PurchasePrediction.customer_id == customer_id)
    if dark_store_id is not None:
        pred_stmt = pred_stmt.where(PurchasePrediction.dark_store_id == dark_store_id)
    if category:
        pred_stmt = pred_stmt.where(Product.category == category)
    if sku:
        pred_stmt = pred_stmt.where(Product.sku == sku)

    pred_rows = db.execute(pred_stmt).all()
    total_preds = len(pred_rows)
    active_preds = [p for p, _ in pred_rows if p.status == "active"]
    lapsed_preds = [p for p, _ in pred_rows if p.status == "lapsed"]

    latest_as_of = max((p.as_of_date for p, _ in pred_rows), default=date.today())
    upcoming_cutoff = latest_as_of + timedelta(days=horizon_days)
    upcoming_count = sum(
        1
        for p, _ in pred_rows
        if p.status != "lapsed" and (latest_as_of - timedelta(days=1)) <= p.predicted_next_purchase <= upcoming_cutoff
    )

    # Category frequency aggregation
    cat_agg: dict[str, list[float]] = {}
    conf_counts = {"high": 0, "medium": 0, "low": 0}
    for p, pr in pred_rows:
        conf_counts[p.confidence_label] = conf_counts.get(p.confidence_label, 0) + 1
        if p.status != "lapsed":
            cat_agg.setdefault(pr.category, []).append(p.average_interval_days)

    freq_dist = [
        FrequencyBucketOut(
            category=cat,
            avg_interval_days=round(sum(ivs) / len(ivs), 2),
            avg_freq_per_30d=round(30.0 / max(sum(ivs) / len(ivs), 1.0), 2),
            prediction_count=len(ivs),
        )
        for cat, ivs in sorted(cat_agg.items())
    ]

    conf_dist = [
        ConfidenceDistOut(label=lbl, count=conf_counts.get(lbl, 0))
        for lbl in ("high", "medium", "low")
    ]

    # Inventory forecasts
    latest_fc_date = db.execute(
        select(func.max(InventoryForecast.forecast_date)).where(
            InventoryForecast.horizon_hours == horizon_hours
        )
    ).scalar_one()

    fc_items: list[InventoryForecastOut] = []
    if latest_fc_date is not None:
        fc_stmt = (
            select(InventoryForecast, DarkStore, Product)
            .join(DarkStore, DarkStore.id == InventoryForecast.dark_store_id)
            .join(Product, Product.id == InventoryForecast.product_id)
            .where(
                InventoryForecast.horizon_hours == horizon_hours,
                InventoryForecast.forecast_date == latest_fc_date,
            )
        )
        if dark_store_id is not None:
            fc_stmt = fc_stmt.where(InventoryForecast.dark_store_id == dark_store_id)
        if category:
            fc_stmt = fc_stmt.where(Product.category == category)
        if sku:
            fc_stmt = fc_stmt.where(Product.sku == sku)

        fc_rows = db.execute(
            fc_stmt.order_by(
                InventoryForecast.projected_shortage.desc(),
                InventoryForecast.predicted_demand.desc(),
            )
        ).all()
        fc_items = [_to_forecast_out(fc, st, pr) for fc, st, pr in fc_rows]

    low_stock_items = [x for x in fc_items if x.risk_level in ("critical", "watch")]
    replenishment_items = [x for x in fc_items if x.recommended_replenishment > 0]

    avg_conf = (
        round(sum(p.confidence_score for p, _ in pred_rows) / total_preds, 3)
        if total_preds > 0
        else 0.0
    )

    return DashboardOverviewResponse(
        kpis={
            "total_predictions": total_preds,
            "active_predictions": len(active_preds),
            "lapsed_predictions": len(lapsed_preds),
            "upcoming_in_horizon": upcoming_count,
            "avg_confidence": avg_conf,
            "critical_skus": sum(1 for x in fc_items if x.risk_level == "critical"),
            "watch_skus": sum(1 for x in fc_items if x.risk_level == "watch"),
            "total_recommended_units": sum(x.recommended_replenishment for x in replenishment_items),
        },
        product_frequency_distribution=freq_dist,
        confidence_distribution=conf_dist,
        demand_vs_stock=fc_items[:20],
        low_stock_predictions=low_stock_items[:30],
        recommended_replenishments=replenishment_items[:30],
    )


_LAST_SCENARIO_CACHE: dict | None = None
_SCENARIO_JSON_PATH = Path(__file__).resolve().parents[3] / "docs" / "feature-02" / "scenario_results.json"


@router.post("/predictions/scenarios/run", response_model=ScenarioRunResponse)
def run_simulator_scenarios(
    body: RunScenarioRequest | None = None,
    db: Session = Depends(get_db),
):
    global _LAST_SCENARIO_CACHE
    req = body or RunScenarioRequest()
    selected = list(SCENARIOS) if req.scenario == "all" else [req.scenario]
    seeds = [req.seed + i for i in range(req.num_seeds)]
    try:
        fc_res = InventoryForecastService.generate(db)
        results = [
            run_multi_seed_scenario(
                db,
                seeds=seeds,
                scenario=sc,
                mode=req.mode,
            )
            for sc in selected
        ]
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    payload = {
        "base_seed": req.seed,
        "seeds": seeds,
        "num_seeds": req.num_seeds,
        "mode": req.mode,
        "batch_forecast_generation_ms": fc_res["duration_ms"],
        "scenarios": results,
    }
    _LAST_SCENARIO_CACHE = payload
    return ScenarioRunResponse(**payload)


@router.get("/predictions/scenarios/latest", response_model=ScenarioRunResponse)
def get_latest_simulator_scenarios(db: Session = Depends(get_db)):
    if _LAST_SCENARIO_CACHE is not None:
        return ScenarioRunResponse(**_LAST_SCENARIO_CACHE)
    if _SCENARIO_JSON_PATH.exists():
        data = json.loads(_SCENARIO_JSON_PATH.read_text(encoding="utf-8"))
        return ScenarioRunResponse(**data)
    return run_simulator_scenarios(RunScenarioRequest(), db=db)
