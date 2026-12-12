from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import Cart, CartItem, Customer, Inventory, Product
from app.predictions.config import DEFAULT_CONFIG, PredictionConfig
from app.predictions.models import PurchasePrediction, Reminder, ReminderPreference


class ReminderError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def compute_availability(inv: Inventory | None, config: PredictionConfig = DEFAULT_CONFIG) -> tuple[str, int]:
    """Return (availability_status, net_available_units) for a store-product inventory row."""
    if inv is None:
        return "out_of_stock", 0
    available = max(0, int(inv.on_hand) - int(inv.reserved))
    if available <= 0:
        return "out_of_stock", 0
    if available <= int(inv.safety_stock * config.low_stock_threshold_multiplier):
        return "low_stock", available
    return "in_stock", available


def _build_reminder_message(product_name: str, predicted_date: date, as_of_date: date) -> str:
    days_diff = (predicted_date - as_of_date).days
    if days_diff <= 0:
        return (
            f"You're running low on {product_name}! Based on your previous purchases, "
            "you may need it today."
        )
    if days_diff == 1:
        return (
            f"Heads up! Based on your purchase rhythm, you may need {product_name} tomorrow."
        )
    return f"Upcoming restock: you typically reorder {product_name} around {predicted_date.isoformat()}."


class ReminderService:
    """Handles reminder generation, preferences, state transitions, and confirmed cart additions."""

    @staticmethod
    def _resurface_snoozed(db: Session, as_of_date: date, customer_id: int | None = None) -> int:
        stmt = select(Reminder).where(
            Reminder.status == "snoozed",
            Reminder.snoozed_until.is_not(None),
            Reminder.snoozed_until <= as_of_date,
        )
        if customer_id is not None:
            stmt = stmt.where(Reminder.customer_id == customer_id)
        rows = db.execute(stmt).scalars().all()
        now_utc = datetime.now(timezone.utc)
        for r in rows:
            r.status = "pending"
            r.snoozed_until = None
            r.updated_at = now_utc
        if rows:
            db.flush()
        return len(rows)

    @staticmethod
    def generate(
        db: Session,
        as_of_date: date | None = None,
        customer_ids: list[int] | None = None,
        config: PredictionConfig = DEFAULT_CONFIG,
    ) -> dict[str, int]:
        target_date = as_of_date or date.today()
        resurfaced = ReminderService._resurface_snoozed(db, target_date)

        # Load preferences
        pref_stmt = select(ReminderPreference)
        if customer_ids is not None:
            pref_stmt = pref_stmt.where(ReminderPreference.customer_id.in_(customer_ids))
        prefs = db.execute(pref_stmt).scalars().all()
        global_prefs: dict[int, ReminderPreference] = {}
        prod_prefs: dict[tuple[int, int], ReminderPreference] = {}
        for p in prefs:
            if p.product_id is None:
                global_prefs[p.customer_id] = p
            else:
                prod_prefs[(p.customer_id, p.product_id)] = p

        # Load candidate predictions within lead window [-1d, +lead_days]
        min_pred_date = target_date - timedelta(days=1)
        max_pred_date = target_date + timedelta(days=config.reminder_lead_days)

        pred_stmt = (
            select(PurchasePrediction, Product, Inventory)
            .join(Product, Product.id == PurchasePrediction.product_id)
            .outerjoin(
                Inventory,
                (Inventory.dark_store_id == PurchasePrediction.dark_store_id)
                & (Inventory.product_id == PurchasePrediction.product_id),
            )
            .where(PurchasePrediction.status == "active")
            .where(PurchasePrediction.confidence_score >= config.reminder_min_confidence)
            .where(PurchasePrediction.predicted_next_purchase >= min_pred_date)
            .where(PurchasePrediction.predicted_next_purchase <= max_pred_date)
        )
        if customer_ids is not None:
            pred_stmt = pred_stmt.where(PurchasePrediction.customer_id.in_(customer_ids))

        candidates = db.execute(pred_stmt).all()

        # Existing reminders for idempotency
        existing_stmt = select(Reminder)
        if customer_ids is not None:
            existing_stmt = existing_stmt.where(Reminder.customer_id.in_(customer_ids))
        existing_reminders = db.execute(existing_stmt).scalars().all()
        by_pred_date = {(r.prediction_id, r.scheduled_date): r for r in existing_reminders}
        active_by_pair: dict[tuple[int, int], Reminder] = {}
        for r in existing_reminders:
            if r.status in ("pending", "shown", "snoozed", "converted", "dismissed") and (
                abs((target_date - r.scheduled_date).days) <= 2
            ):
                active_by_pair[(r.customer_id, r.product_id)] = r

        created = 0
        skipped_disabled = 0
        skipped_existing = 0

        for pred, prod, _inv in candidates:
            g_pref = global_prefs.get(pred.customer_id)
            p_pref = prod_prefs.get((pred.customer_id, pred.product_id))
            if (g_pref and not g_pref.reminders_enabled) or (p_pref and not p_pref.reminders_enabled):
                skipped_disabled += 1
                continue

            scheduled_date = max(target_date, pred.predicted_next_purchase)
            if (pred.prediction_id, scheduled_date) in by_pred_date or (
                pred.customer_id,
                pred.product_id,
            ) in active_by_pair:
                skipped_existing += 1
                continue

            suggested_qty = (
                p_pref.quantity_override
                if (p_pref and p_pref.quantity_override is not None)
                else (
                    g_pref.quantity_override
                    if (g_pref and g_pref.quantity_override is not None)
                    else pred.predicted_quantity
                )
            )
            msg = _build_reminder_message(prod.name, pred.predicted_next_purchase, target_date)
            rem = Reminder(
                customer_id=pred.customer_id,
                product_id=pred.product_id,
                prediction_id=pred.prediction_id,
                scheduled_date=scheduled_date,
                status="pending",
                snoozed_until=None,
                suggested_quantity=max(1, int(suggested_qty)),
                message=msg,
            )
            db.add(rem)
            by_pred_date[(pred.prediction_id, scheduled_date)] = rem
            active_by_pair[(pred.customer_id, pred.product_id)] = rem
            created += 1

        db.commit()
        return {
            "created": created,
            "resurfaced": resurfaced,
            "skipped_disabled": skipped_disabled,
            "skipped_existing": skipped_existing,
        }

    @staticmethod
    def list_customer_reminders(
        db: Session,
        customer_id: int,
        as_of_date: date | None = None,
        include_inactive: bool = False,
        config: PredictionConfig = DEFAULT_CONFIG,
    ) -> list[dict]:
        cust = db.get(Customer, customer_id)
        if cust is None:
            raise ReminderError(404, f"Customer {customer_id} not found.")

        target_date = as_of_date or date.today()
        resurfaced = ReminderService._resurface_snoozed(db, target_date, customer_id=customer_id)
        if resurfaced:
            db.commit()

        stmt = (
            select(Reminder, PurchasePrediction, Product, Inventory)
            .join(PurchasePrediction, PurchasePrediction.prediction_id == Reminder.prediction_id)
            .join(Product, Product.id == Reminder.product_id)
            .outerjoin(
                Inventory,
                (Inventory.dark_store_id == cust.primary_dark_store_id)
                & (Inventory.product_id == Reminder.product_id),
            )
            .where(Reminder.customer_id == customer_id)
        )
        if not include_inactive:
            stmt = stmt.where(Reminder.status.in_(["pending", "shown", "snoozed"]))

        stmt = stmt.order_by(Reminder.scheduled_date.asc(), Reminder.reminder_id.asc())
        rows = db.execute(stmt).all()

        results: list[dict] = []
        for rem, pred, prod, inv in rows:
            avail_status, net_avail = compute_availability(inv, config=config)
            results.append(
                {
                    "reminder_id": rem.reminder_id,
                    "customer_id": rem.customer_id,
                    "product_id": rem.product_id,
                    "prediction_id": rem.prediction_id,
                    "product_name": prod.name,
                    "sku": prod.sku,
                    "category": prod.category,
                    "unit": prod.unit,
                    "price_inr": prod.price_inr,
                    "image_url": prod.image_url,
                    "last_purchase_date": pred.last_purchase_date,
                    "predicted_next_purchase": pred.predicted_next_purchase,
                    "scheduled_date": rem.scheduled_date,
                    "confidence_score": pred.confidence_score,
                    "confidence_label": pred.confidence_label,
                    "suggested_quantity": rem.suggested_quantity,
                    "availability_status": avail_status,
                    "available_units": net_avail,
                    "status": rem.status,
                    "snoozed_until": rem.snoozed_until,
                    "message": rem.message,
                    "explanation": pred.explanation,
                }
            )
        return results

    @staticmethod
    def _get_reminder_or_404(db: Session, reminder_id: int) -> Reminder:
        rem = db.get(Reminder, reminder_id)
        if rem is None:
            raise ReminderError(404, f"Reminder {reminder_id} not found.")
        return rem

    @staticmethod
    def snooze(
        db: Session,
        reminder_id: int,
        days: int | None = None,
        snoozed_until: date | None = None,
        as_of_date: date | None = None,
    ) -> Reminder:
        rem = ReminderService._get_reminder_or_404(db, reminder_id)
        if rem.status == "converted":
            raise ReminderError(409, "Cannot snooze a reminder already converted to cart.")
        base = as_of_date or date.today()
        if snoozed_until is not None:
            until = snoozed_until
        else:
            delta = days if days is not None else 1
            if delta < 1:
                raise ReminderError(422, "Snooze days must be >= 1.")
            until = base + timedelta(days=delta)

        rem.status = "snoozed"
        rem.snoozed_until = until
        rem.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(rem)
        return rem

    @staticmethod
    def dismiss(db: Session, reminder_id: int) -> Reminder:
        rem = ReminderService._get_reminder_or_404(db, reminder_id)
        if rem.status == "converted":
            raise ReminderError(409, "Cannot dismiss a reminder already converted to cart.")
        rem.status = "dismissed"
        rem.snoozed_until = None
        rem.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(rem)
        return rem

    @staticmethod
    def disable_product_reminders(db: Session, reminder_id: int) -> Reminder:
        rem = ReminderService._get_reminder_or_404(db, reminder_id)
        pref = db.execute(
            select(ReminderPreference).where(
                ReminderPreference.customer_id == rem.customer_id,
                ReminderPreference.product_id == rem.product_id,
            )
        ).scalar_one_or_none()
        now_utc = datetime.now(timezone.utc)
        if pref is None:
            pref = ReminderPreference(
                customer_id=rem.customer_id,
                product_id=rem.product_id,
                reminders_enabled=False,
            )
            db.add(pref)
        else:
            pref.reminders_enabled = False
            pref.updated_at = now_utc

        if rem.status != "converted":
            rem.status = "dismissed"
            rem.snoozed_until = None
            rem.updated_at = now_utc
        db.commit()
        db.refresh(rem)
        return rem

    @staticmethod
    def update_suggested_quantity(db: Session, reminder_id: int, quantity: int) -> Reminder:
        if quantity < 1 or quantity > 50:
            raise ReminderError(422, "Quantity must be between 1 and 50.")
        rem = ReminderService._get_reminder_or_404(db, reminder_id)
        now_utc = datetime.now(timezone.utc)
        rem.suggested_quantity = quantity
        rem.updated_at = now_utc

        pref = db.execute(
            select(ReminderPreference).where(
                ReminderPreference.customer_id == rem.customer_id,
                ReminderPreference.product_id == rem.product_id,
            )
        ).scalar_one_or_none()
        if pref is None:
            pref = ReminderPreference(
                customer_id=rem.customer_id,
                product_id=rem.product_id,
                reminders_enabled=True,
                quantity_override=quantity,
            )
            db.add(pref)
        else:
            pref.quantity_override = quantity
            pref.updated_at = now_utc

        db.commit()
        db.refresh(rem)
        return rem

    @staticmethod
    def add_predicted_to_cart(
        db: Session,
        customer_id: int,
        product_id: int,
        quantity: int,
        confirmed: bool,
        reminder_id: int | None = None,
    ) -> dict:
        if not confirmed:
            raise ReminderError(
                422,
                "Explicit customer confirmation (confirmed=true) is required. Predictions never auto-order.",
            )
        if quantity < 1:
            raise ReminderError(422, "Quantity must be >= 1.")

        cust = db.get(Customer, customer_id)
        if cust is None:
            raise ReminderError(404, f"Customer {customer_id} not found.")
        prod = db.get(Product, product_id)
        if prod is None:
            raise ReminderError(404, f"Product {product_id} not found.")

        inv = db.execute(
            select(Inventory).where(
                Inventory.dark_store_id == cust.primary_dark_store_id,
                Inventory.product_id == product_id,
            )
        ).scalar_one_or_none()
        avail_status, net_avail = compute_availability(inv)
        if avail_status == "out_of_stock" or net_avail <= 0:
            raise ReminderError(409, f"{prod.name} is currently out of stock at your dark store.")
        if quantity > net_avail:
            raise ReminderError(
                409,
                f"Requested {quantity} units of {prod.name}, but only {net_avail} available.",
            )

        # Find or create active cart (never creates an Order or charges customer)
        cart = db.execute(
            select(Cart).where(
                Cart.customer_id == customer_id,
                Cart.dark_store_id == cust.primary_dark_store_id,
                Cart.status == "active",
            )
        ).scalar_one_or_none()
        now_utc = datetime.now(timezone.utc)
        if cart is None:
            cart = Cart(
                customer_id=customer_id,
                dark_store_id=cust.primary_dark_store_id,
                status="active",
            )
            db.add(cart)
            db.flush()

        cart_item = db.execute(
            select(CartItem).where(
                CartItem.cart_id == cart.id,
                CartItem.product_id == product_id,
            )
        ).scalar_one_or_none()
        if cart_item is None:
            cart_item = CartItem(
                cart_id=cart.id,
                product_id=product_id,
                quantity=quantity,
                source="predicted_reminder",
            )
            db.add(cart_item)
        else:
            cart_item.quantity += quantity
            cart_item.source = "predicted_reminder"
            cart_item.added_at = now_utc
        cart.updated_at = now_utc

        # Mark reminder converted
        if reminder_id is not None:
            rem = ReminderService._get_reminder_or_404(db, reminder_id)
            if rem.customer_id != customer_id or rem.product_id != product_id:
                raise ReminderError(422, "Reminder does not match customer_id and product_id.")
            rem.status = "converted"
            rem.updated_at = now_utc
        else:
            open_rems = db.execute(
                select(Reminder).where(
                    Reminder.customer_id == customer_id,
                    Reminder.product_id == product_id,
                    Reminder.status.in_(["pending", "shown", "snoozed"]),
                )
            ).scalars().all()
            for r in open_rems:
                r.status = "converted"
                r.updated_at = now_utc

        db.commit()
        db.refresh(cart)
        return {
            "cart_id": cart.id,
            "customer_id": customer_id,
            "dark_store_id": cust.primary_dark_store_id,
            "product_id": product_id,
            "product_name": prod.name,
            "quantity_added": quantity,
            "cart_item_total_quantity": cart_item.quantity,
            "order_created": False,
            "message": f"Added {quantity} x {prod.name} to cart (customer-confirmed, no order placed).",
        }
