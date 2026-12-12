from __future__ import annotations

import time
from datetime import date, datetime, timezone

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.predictions.baseline import PredictionRecord, predict_customer_product_baseline
from app.predictions.config import DEFAULT_CONFIG, PredictionConfig
from app.predictions.features import extract_feature_dataset
from app.predictions.ml_model import apply_ml_probabilities, train_and_evaluate_ml_challenger
from app.predictions.models import PurchasePrediction
from app.predictions.seasonality import compute_product_seasonal_indices


class PredictionService:
    """Orchestrates purchase pattern analysis and idempotent DB persistence."""

    @staticmethod
    def compute_predictions(
        db: Session,
        as_of_date: date | None = None,
        customer_ids: list[int] | None = None,
        use_ml_if_better: bool = True,
        config: PredictionConfig = DEFAULT_CONFIG,
    ) -> list[PredictionRecord]:
        """Pure in-memory computation as of `as_of_date` (no DB writes, no future leakage)."""
        target_date = as_of_date or date.today()
        dataset = extract_feature_dataset(
            db,
            as_of_date=target_date,
            customer_ids=customer_ids,
            half_life=config.ewm_half_life_purchases,
        )
        if not dataset.histories:
            return []

        seasonal_indices = compute_product_seasonal_indices(
            dataset.order_events_df,
            as_of_date=target_date,
        )

        records: list[PredictionRecord] = []
        histories_by_pair = {}
        for hist in dataset.histories:
            histories_by_pair[(hist.customer_id, hist.product_id)] = hist
            sc_med = dataset.store_category_medians.get((hist.dark_store_id, hist.category))
            cat_med = dataset.category_medians.get(hist.category)
            s_idx = seasonal_indices.get(hist.product_id, 1.0)
            rec = predict_customer_product_baseline(
                history=hist,
                as_of_date=target_date,
                store_category_median=sc_med,
                category_median=cat_med,
                global_median=dataset.global_median_interval,
                seasonal_index=s_idx,
                config=config,
            )
            records.append(rec)

        if use_ml_if_better:
            trained = train_and_evaluate_ml_challenger(db, as_of_date=target_date, config=config)
            if trained.eval_result.ml_beats_baseline:
                records = apply_ml_probabilities(
                    records, histories_by_pair, trained, as_of_date=target_date, config=config
                )

        return records

    @staticmethod
    def generate(
        db: Session,
        as_of_date: date | None = None,
        customer_ids: list[int] | None = None,
        config: PredictionConfig = DEFAULT_CONFIG,
    ) -> dict[str, int | float | str]:
        """Idempotently compute and upsert purchase_predictions for all or selected customers."""
        t0 = time.perf_counter()
        target_date = as_of_date or date.today()
        records = PredictionService.compute_predictions(
            db, as_of_date=target_date, customer_ids=customer_ids, config=config
        )

        # Fetch existing predictions for upsert
        existing_stmt = select(PurchasePrediction)
        if customer_ids is not None:
            existing_stmt = existing_stmt.where(PurchasePrediction.customer_id.in_(customer_ids))
        existing_rows = db.execute(existing_stmt).scalars().all()
        existing_map = {(r.customer_id, r.product_id): r for r in existing_rows}

        seen_keys: set[tuple[int, int]] = set()
        new_mappings: list[dict] = []
        created = 0
        updated = 0
        now_utc = datetime.now(timezone.utc)

        for rec in records:
            key = (rec.customer_id, rec.product_id)
            seen_keys.add(key)
            row = existing_map.get(key)
            if row is None:
                new_mappings.append(
                    {
                        "customer_id": rec.customer_id,
                        "product_id": rec.product_id,
                        "dark_store_id": rec.dark_store_id,
                        "last_purchase_date": rec.last_purchase_date,
                        "predicted_next_purchase": rec.predicted_next_purchase,
                        "window_start_date": rec.window_start_date,
                        "window_end_date": rec.window_end_date,
                        "average_interval_days": rec.average_interval_days,
                        "interval_std_days": rec.interval_std_days,
                        "purchase_count": rec.purchase_count,
                        "confidence_score": rec.confidence_score,
                        "confidence_label": rec.confidence_label,
                        "predicted_quantity": rec.predicted_quantity,
                        "prob_24h": rec.prob_24h,
                        "prob_48h": rec.prob_48h,
                        "status": rec.status,
                        "method": rec.method,
                        "explanation": rec.explanation,
                        "explanation_json": rec.explanation_json,
                        "model_version": rec.model_version,
                        "as_of_date": rec.as_of_date,
                        "created_at": now_utc,
                        "updated_at": now_utc,
                    }
                )
                created += 1
            else:
                row.dark_store_id = rec.dark_store_id
                row.last_purchase_date = rec.last_purchase_date
                row.predicted_next_purchase = rec.predicted_next_purchase
                row.window_start_date = rec.window_start_date
                row.window_end_date = rec.window_end_date
                row.average_interval_days = rec.average_interval_days
                row.interval_std_days = rec.interval_std_days
                row.purchase_count = rec.purchase_count
                row.confidence_score = rec.confidence_score
                row.confidence_label = rec.confidence_label
                row.predicted_quantity = rec.predicted_quantity
                row.prob_24h = rec.prob_24h
                row.prob_48h = rec.prob_48h
                row.status = rec.status
                row.method = rec.method
                row.explanation = rec.explanation
                row.explanation_json = rec.explanation_json
                row.model_version = rec.model_version
                row.as_of_date = rec.as_of_date
                row.updated_at = now_utc
                updated += 1

        for k in range(0, len(new_mappings), 2000):
            db.execute(insert(PurchasePrediction), new_mappings[k : k + 2000])

        # Remove predictions that no longer exist as of target_date
        stale_ids = [
            r.prediction_id for key, r in existing_map.items() if key not in seen_keys
        ]
        for k in range(0, len(stale_ids), 500):
            db.execute(
                delete(PurchasePrediction).where(
                    PurchasePrediction.prediction_id.in_(stale_ids[k : k + 500])
                )
            )

        db.commit()
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "total_predictions": len(records),
            "created": created,
            "updated": updated,
            "deleted_stale": len(stale_ids),
            "as_of_date": target_date.isoformat(),
            "duration_ms": duration_ms,
        }
