from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PurchasePrediction(Base):
    __tablename__ = "purchase_predictions"
    __table_args__ = (
        UniqueConstraint("customer_id", "product_id", name="uq_purchase_predictions_customer_product"),
        Index("ix_purchase_predictions_customer_id", "customer_id"),
        Index("ix_purchase_predictions_product_id", "product_id"),
        Index("ix_purchase_predictions_next_date", "predicted_next_purchase"),
        Index("ix_purchase_predictions_store_status", "dark_store_id", "status"),
    )

    prediction_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    dark_store_id: Mapped[int] = mapped_column(
        ForeignKey("dark_stores.id", ondelete="RESTRICT"), nullable=False
    )
    last_purchase_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    predicted_next_purchase: Mapped[date] = mapped_column(Date, nullable=False)
    window_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    window_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    average_interval_days: Mapped[float] = mapped_column(Float, nullable=False)
    interval_std_days: Mapped[float] = mapped_column(Float, nullable=False)
    purchase_count: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_label: Mapped[str] = mapped_column(String(16), nullable=False)
    predicted_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    prob_24h: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    prob_48h: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    customer = relationship("Customer")
    product = relationship("Product")
    dark_store = relationship("DarkStore")


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        UniqueConstraint("prediction_id", "scheduled_date", name="uq_reminders_prediction_scheduled"),
        Index("ix_reminders_customer_status", "customer_id", "status"),
        Index("ix_reminders_product_id", "product_id"),
        Index("ix_reminders_scheduled_date", "scheduled_date"),
    )

    reminder_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    prediction_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_predictions.prediction_id", ondelete="CASCADE"), nullable=False
    )
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    snoozed_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    suggested_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    customer = relationship("Customer")
    product = relationship("Product")
    prediction = relationship("PurchasePrediction")


class ReminderPreference(Base):
    __tablename__ = "reminder_preferences"
    __table_args__ = (
        UniqueConstraint("customer_id", "product_id", name="uq_reminder_pref_customer_product"),
        Index(
            "ix_reminder_pref_global_unique",
            "customer_id",
            unique=True,
            sqlite_where=text("product_id IS NULL"),
            postgresql_where=text("product_id IS NULL"),
        ),
        Index("ix_reminder_pref_customer_id", "customer_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=True
    )
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    quantity_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class InventoryForecast(Base):
    __tablename__ = "inventory_forecasts"
    __table_args__ = (
        UniqueConstraint(
            "dark_store_id",
            "product_id",
            "horizon_hours",
            "forecast_date",
            name="uq_inventory_forecasts_key",
        ),
        Index("ix_inventory_forecasts_store_prod_horizon", "dark_store_id", "product_id", "horizon_hours"),
        Index("ix_inventory_forecasts_date_risk", "forecast_date", "risk_level"),
    )

    forecast_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dark_store_id: Mapped[int] = mapped_column(
        ForeignKey("dark_stores.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    horizon_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_demand: Mapped[float] = mapped_column(Float, nullable=False)
    demand_lower: Mapped[float] = mapped_column(Float, nullable=False)
    demand_upper: Mapped[float] = mapped_column(Float, nullable=False)
    available_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    incoming_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    expected_wastage: Mapped[float] = mapped_column(Float, nullable=False)
    safety_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    projected_shortage: Mapped[float] = mapped_column(Float, nullable=False)
    recommended_replenishment: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="recommended", nullable=False)
    forecast_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    dark_store = relationship("DarkStore")
    product = relationship("Product")
