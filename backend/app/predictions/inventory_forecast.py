from __future__ import annotations

import math
import time
from datetime import date, datetime, time as dt_time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.core import DarkStore, Inventory, Order, OrderItem, Product
from app.predictions.config import DEFAULT_CONFIG, PredictionConfig
from app.predictions.models import InventoryForecast, PurchasePrediction


def compute_store_sku_forecast_metrics(
    predicted_demand: float,
    demand_variance: float,
    on_hand: int,
    reserved: int,
    incoming_arriving: int,
    expected_wastage: float,
    safety_stock: int,
    pack_size: int,
) -> dict:
    """
    Pure, deterministic inventory risk & replenishment calculator.
    Verifiable with controlled unit-test inputs (milk/eggs/bread scenarios).
    """
    std = math.sqrt(max(0.0, demand_variance))
    demand_lower = round(max(0.0, predicted_demand - 1.28 * std), 2)
    demand_upper = round(predicted_demand + 1.28 * std, 2)

    net_position = float(on_hand) - float(reserved) + float(incoming_arriving) - float(expected_wastage)
    projected_shortage = max(0.0, predicted_demand + float(safety_stock) - net_position)

    safe_pack = max(1, int(pack_size))
    if projected_shortage > 0:
        recommended_replenishment = int(math.ceil(projected_shortage / safe_pack) * safe_pack)
    else:
        recommended_replenishment = 0

    if net_position < predicted_demand:
        risk_level = "critical"
    elif net_position < predicted_demand + float(safety_stock):
        risk_level = "watch"
    else:
        risk_level = "ok"

    reason = (
        f"Demand {predicted_demand:.1f} ({demand_lower:.1f}-{demand_upper:.1f}) + "
        f"safety {safety_stock} vs net {net_position:.1f} "
        f"(on_hand {on_hand} - reserved {reserved} + incoming {incoming_arriving} "
        f"- wastage {expected_wastage:.1f}); "
        f"shortage {projected_shortage:.1f}, pack {safe_pack} -> rec {recommended_replenishment}"
    )

    return {
        "predicted_demand": round(predicted_demand, 2),
        "demand_lower": demand_lower,
        "demand_upper": demand_upper,
        "available_stock": int(on_hand),
        "reserved_stock": int(reserved),
        "incoming_stock": int(incoming_arriving),
        "expected_wastage": round(expected_wastage, 2),
        "safety_stock": int(safety_stock),
        "projected_shortage": round(projected_shortage, 2),
        "recommended_replenishment": recommended_replenishment,
        "risk_level": risk_level,
        "reason": reason,
    }


class InventoryForecastService:
    """Rolls up customer predictions into dark-store SKU demand forecasts and replenishment recs."""

    @staticmethod
    def generate(
        db: Session,
        as_of_date: date | None = None,
        dark_store_id: int | None = None,
        horizons: tuple[int, ...] = (24, 48),
        config: PredictionConfig = DEFAULT_CONFIG,
    ) -> dict[str, int | float | str]:
        t0 = time.perf_counter()
        target_date = as_of_date or date.today()

        # Load stores & products
        store_stmt = select(DarkStore)
        if dark_store_id is not None:
            store_stmt = store_stmt.where(DarkStore.id == dark_store_id)
        stores = db.execute(store_stmt).scalars().all()
        store_ids = [s.id for s in stores]
        if not store_ids:
            return {"generated": 0, "as_of_date": target_date.isoformat(), "duration_ms": 0.0}

        products = {p.id: p for p in db.execute(select(Product)).scalars().all()}
        inv_rows = db.execute(
            select(Inventory).where(Inventory.dark_store_id.in_(store_ids))
        ).scalars().all()
        inv_map = {(inv.dark_store_id, inv.product_id): inv for inv in inv_rows}

        # Load predictions (lapsed predictions contribute 0 demand!)
        pred_rows = db.execute(
            select(PurchasePrediction).where(
                PurchasePrediction.dark_store_id.in_(store_ids),
                PurchasePrediction.status != "lapsed",
            )
        ).scalars().all()

        # Group predictions by (store_id, product_id)
        preds_by_key: dict[tuple[int, int], list[PurchasePrediction]] = {}
        predictable_customers_by_key: dict[tuple[int, int], set[int]] = {}
        for pr in pred_rows:
            key = (pr.dark_store_id, pr.product_id)
            preds_by_key.setdefault(key, []).append(pr)
            if pr.status == "active":
                predictable_customers_by_key.setdefault(key, set()).add(pr.customer_id)

        # Compute trailing unpredicted delivered order baseline per (store_id, product_id)
        win_start = datetime.combine(
            target_date - timedelta(days=config.trailing_unpredicted_window_days - 1),
            dt_time.min,
            tzinfo=timezone.utc,
        )
        win_end = datetime.combine(target_date, dt_time(23, 59, 59, 999999), tzinfo=timezone.utc)
        trailing_rows = db.execute(
            select(
                Order.dark_store_id,
                OrderItem.product_id,
                Order.customer_id,
                func.sum(OrderItem.quantity),
            )
            .join(OrderItem, OrderItem.order_id == Order.id)
            .where(
                Order.dark_store_id.in_(store_ids),
                Order.status == "delivered",
                Order.ordered_at >= win_start,
                Order.ordered_at <= win_end,
            )
            .group_by(Order.dark_store_id, OrderItem.product_id, Order.customer_id)
        ).all()

        unpredicted_trailing_qty: dict[tuple[int, int], float] = {}
        for sid, pid, cid, qty_sum in trailing_rows:
            key = (int(sid), int(pid))
            if cid not in predictable_customers_by_key.get(key, set()):
                unpredicted_trailing_qty[key] = unpredicted_trailing_qty.get(key, 0.0) + float(qty_sum)

        # Fetch existing forecasts for idempotent upsert
        existing_rows = db.execute(
            select(InventoryForecast).where(
                InventoryForecast.dark_store_id.in_(store_ids),
                InventoryForecast.forecast_date == target_date,
                InventoryForecast.horizon_hours.in_(list(horizons)),
            )
        ).scalars().all()
        existing_map = {
            (r.dark_store_id, r.product_id, r.horizon_hours, r.forecast_date): r
            for r in existing_rows
        }

        created = 0
        updated = 0
        critical_count = 0
        watch_count = 0

        for sid in store_ids:
            for pid, prod in products.items():
                inv = inv_map.get((sid, pid))
                on_hand = inv.on_hand if inv else 0
                reserved = inv.reserved if inv else 0
                safety_stock = inv.safety_stock if inv else 5
                incoming_total = inv.incoming if inv else 0
                incoming_eta = inv.incoming_eta_hours if inv else None
                expiry_days = inv.expiry_days_remaining if inv else prod.shelf_life_days

                key = (sid, pid)
                sku_preds = preds_by_key.get(key, [])
                unpred_daily = (
                    unpredicted_trailing_qty.get(key, 0.0)
                    / float(config.trailing_unpredicted_window_days)
                )

                for horizon_h in horizons:
                    horizon_days = horizon_h / 24.0
                    expected_from_preds = 0.0
                    demand_var = 0.0
                    for pr in sku_preds:
                        p = pr.prob_24h if horizon_h == 24 else pr.prob_48h
                        q = float(pr.predicted_quantity)
                        expected_from_preds += p * q
                        demand_var += p * (1.0 - p) * (q ** 2)

                    unpred_term = unpred_daily * horizon_days * config.unpredicted_baseline_weight
                    total_demand = expected_from_preds + unpred_term
                    total_var = demand_var + 0.25 * unpred_term

                    incoming_arriving = (
                        incoming_total
                        if (incoming_total > 0 and incoming_eta is not None and incoming_eta <= horizon_h)
                        else 0
                    )

                    # Expected wastage if perishable stock expires within the horizon
                    expected_wastage = 0.0
                    net_sellable_now = max(0, on_hand - reserved)
                    if expiry_days is not None and expiry_days <= math.ceil(horizon_days) and net_sellable_now > 0:
                        excess = max(0.0, float(net_sellable_now) - total_demand)
                        expected_wastage = min(
                            excess,
                            float(net_sellable_now) * config.wastage_horizon_fraction_max,
                        )

                    metrics = compute_store_sku_forecast_metrics(
                        predicted_demand=total_demand,
                        demand_variance=total_var,
                        on_hand=on_hand,
                        reserved=reserved,
                        incoming_arriving=incoming_arriving,
                        expected_wastage=expected_wastage,
                        safety_stock=safety_stock,
                        pack_size=prod.pack_size,
                    )

                    if metrics["risk_level"] == "critical":
                        critical_count += 1
                    elif metrics["risk_level"] == "watch":
                        watch_count += 1

                    fkey = (sid, pid, horizon_h, target_date)
                    row = existing_map.get(fkey)
                    if row is None:
                        row = InventoryForecast(
                            dark_store_id=sid,
                            product_id=pid,
                            horizon_hours=horizon_h,
                            forecast_date=target_date,
                            status="recommended",
                            **metrics,
                        )
                        db.add(row)
                        created += 1
                    else:
                        for attr, val in metrics.items():
                            setattr(row, attr, val)
                        row.status = "recommended"
                        updated += 1

        db.commit()
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "total_forecasts": created + updated,
            "created": created,
            "updated": updated,
            "critical_count": critical_count,
            "watch_count": watch_count,
            "as_of_date": target_date.isoformat(),
            "duration_ms": duration_ms,
        }
