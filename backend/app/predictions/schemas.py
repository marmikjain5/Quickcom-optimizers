from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class GeneratePredictionsRequest(BaseModel):
    customer_id: int | None = Field(default=None, gt=0)
    as_of_date: date | None = None
    generate_reminders: bool = True


class GeneratePredictionsResponse(BaseModel):
    total_predictions: int
    created: int
    updated: int
    deleted_stale: int
    as_of_date: str
    duration_ms: float
    reminders_result: dict[str, int] | None = None


class PredictionItemOut(BaseModel):
    prediction_id: int
    customer_id: int
    customer_name: str
    product_id: int
    sku: str
    product_name: str
    category: str
    unit: str
    price_inr: float
    image_url: str | None = None
    dark_store_id: int
    dark_store_code: str
    last_purchase_date: date | None = None
    predicted_next_purchase: date
    window_start_date: date
    window_end_date: date
    average_interval_days: float
    interval_std_days: float
    purchase_count: int
    confidence_score: float
    confidence_label: Literal["high", "medium", "low"]
    predicted_quantity: int
    prob_24h: float
    prob_48h: float
    status: Literal["active", "lapsed", "insufficient_data"]
    method: str
    explanation: str
    model_version: str
    as_of_date: date


class PaginatedPredictionsResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[PredictionItemOut]


class IntervalBucket(BaseModel):
    bucket: str
    count: int


class ProductPatternResponse(BaseModel):
    product_id: int
    sku: str
    name: str
    category: str
    unit: str
    pack_size: int
    price_inr: float
    is_seasonal: bool
    buyer_count: int
    active_buyer_count: int
    lapsed_buyer_count: int
    mean_interval_days: float
    median_interval_days: float
    mean_frequency_per_30d: float
    seasonal_index: float
    interval_distribution: list[IntervalBucket]


class ReminderOut(BaseModel):
    reminder_id: int
    customer_id: int
    product_id: int
    prediction_id: int
    product_name: str
    sku: str
    category: str
    unit: str
    price_inr: float
    image_url: str | None = None
    last_purchase_date: date | None = None
    predicted_next_purchase: date
    scheduled_date: date
    confidence_score: float
    confidence_label: str
    suggested_quantity: int
    availability_status: Literal["in_stock", "low_stock", "out_of_stock"]
    available_units: int
    status: str
    snoozed_until: date | None = None
    message: str
    explanation: str


class CustomerRemindersResponse(BaseModel):
    customer_id: int
    customer_name: str
    dark_store_id: int
    dark_store_name: str
    reminders: list[ReminderOut]
    low_confidence_items: list[PredictionItemOut]


class GenerateRemindersRequest(BaseModel):
    customer_id: int | None = Field(default=None, gt=0)
    as_of_date: date | None = None


class SnoozeReminderRequest(BaseModel):
    days: int | None = Field(default=1, ge=1, le=30)
    snoozed_until: date | None = None


class UpdateReminderQuantityRequest(BaseModel):
    quantity: int = Field(ge=1, le=50)


class ReminderActionResponse(BaseModel):
    reminder_id: int
    status: str
    snoozed_until: date | None = None
    suggested_quantity: int
    updated_at: datetime


class AddPredictedToCartRequest(BaseModel):
    customer_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    quantity: int = Field(ge=1, le=50)
    confirmed: bool
    reminder_id: int | None = Field(default=None, gt=0)


class AddPredictedToCartResponse(BaseModel):
    cart_id: int
    customer_id: int
    dark_store_id: int
    product_id: int
    product_name: str
    quantity_added: int
    cart_item_total_quantity: int
    order_created: bool
    message: str


class CartItemOut(BaseModel):
    product_id: int
    sku: str
    product_name: str
    unit: str
    price_inr: float
    quantity: int
    source: str
    line_total_inr: float


class CustomerCartResponse(BaseModel):
    cart_id: int | None = None
    customer_id: int
    dark_store_id: int
    items: list[CartItemOut]
    total_items: int
    subtotal_inr: float


class GenerateForecastRequest(BaseModel):
    dark_store_id: int | None = Field(default=None, gt=0)
    as_of_date: date | None = None


class GenerateForecastResponse(BaseModel):
    total_forecasts: int
    created: int
    updated: int
    critical_count: int
    watch_count: int
    as_of_date: str
    duration_ms: float


class InventoryForecastOut(BaseModel):
    forecast_id: int
    dark_store_id: int
    dark_store_code: str
    dark_store_name: str
    product_id: int
    sku: str
    product_name: str
    category: str
    pack_size: int
    horizon_hours: int
    predicted_demand: float
    demand_lower: float
    demand_upper: float
    available_stock: int
    reserved_stock: int
    incoming_stock: int
    expected_wastage: float
    safety_stock: int
    projected_shortage: float
    recommended_replenishment: int
    risk_level: Literal["ok", "watch", "critical"]
    status: str
    forecast_date: date
    reason: str


class PaginatedInventoryForecastResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[InventoryForecastOut]


class FilterStoreOption(BaseModel):
    id: int
    code: str
    name: str
    city: str


class FilterCustomerOption(BaseModel):
    id: int
    name: str
    primary_dark_store_id: int
    segment_tag: str | None = None


class FilterProductOption(BaseModel):
    id: int
    sku: str
    name: str
    category: str
    is_seasonal: bool


class DashboardOptionsResponse(BaseModel):
    dark_stores: list[FilterStoreOption]
    customers: list[FilterCustomerOption]
    categories: list[str]
    products: list[FilterProductOption]


class FrequencyBucketOut(BaseModel):
    category: str
    avg_interval_days: float
    avg_freq_per_30d: float
    prediction_count: int


class ConfidenceDistOut(BaseModel):
    label: str
    count: int


class DashboardOverviewResponse(BaseModel):
    kpis: dict[str, int | float]
    product_frequency_distribution: list[FrequencyBucketOut]
    confidence_distribution: list[ConfidenceDistOut]
    demand_vs_stock: list[InventoryForecastOut]
    low_stock_predictions: list[InventoryForecastOut]
    recommended_replenishments: list[InventoryForecastOut]


class RunScenarioRequest(BaseModel):
    seed: int = Field(default=100, ge=1, le=1000000)
    num_seeds: int = Field(default=10, ge=1, le=20)
    scenario: Literal["all", "normal", "demand_surge", "disruption", "surge_and_disruption"] = "all"
    mode: Literal["baseline", "store_level_proactive", "predictive", "both", "all"] = "all"


class ScenarioRunResponse(BaseModel):
    base_seed: int
    seeds: list[int]
    num_seeds: int
    mode: str
    batch_forecast_generation_ms: float | None = None
    scenarios: list[dict]
