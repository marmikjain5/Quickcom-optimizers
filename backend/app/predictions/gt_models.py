from sqlalchemy import Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SyntheticGroundTruth(Base):
    """
    Evaluation-only ground truth from synthetic data generation.
    NEVER imported or queried by the Feature 02 prediction, reminder, or forecast engines.
    """

    __tablename__ = "f02_synthetic_ground_truth"
    __table_args__ = (
        UniqueConstraint("customer_id", "product_id", name="uq_f02_gt_customer_product"),
        Index("ix_f02_gt_pattern", "pattern_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    archetype: Mapped[str] = mapped_column(String(64), nullable=False)
    pattern_type: Mapped[str] = mapped_column(String(64), nullable=False)
    true_base_interval_days: Mapped[float | None] = mapped_column(Float, nullable=True)
    true_second_interval_days: Mapped[float | None] = mapped_column(Float, nullable=True)
    freq_shift_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    churn_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    true_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)


class SeedRegistry(Base):
    """Tracks IDs created by seed_feature02.py so --reset never touches other features' rows."""

    __tablename__ = "f02_seed_registry"
    __table_args__ = (
        UniqueConstraint("entity_type", "entity_id", name="uq_f02_seed_entity"),
        Index("ix_f02_seed_entity_type", "entity_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
