"""Idempotent DB bootstrap for Render / Docker deploys.

Creates tables via Alembic migrations and seeds lightweight demo data
for Feature 02 (Predictions) and Feature 04 (Delivery Recovery) if empty.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func, select  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.delivery.service import seed_feature04_world  # noqa: E402
from app.models.core import Customer  # noqa: E402
from app.predictions.models import PurchasePrediction  # noqa: E402
from app.predictions.reminders import ReminderService  # noqa: E402
from app.predictions.service import PredictionService  # noqa: E402
from scripts.seed_feature02 import seed_feature02  # noqa: E402


def main() -> None:
    print("[init_db] Running Alembic migrations...")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        check=True,
    )

    with SessionLocal() as db:
        customer_count = db.scalar(select(func.count(Customer.id))) or 0
        if customer_count == 0:
            print("[init_db] Seeding Feature 02 (150 customers, 60 days)...")
            summary_f2 = seed_feature02(
                db,
                seed=42,
                days=60,
                customers_count=150,
                end_date=date.today(),
                reset=False,
            )
            print(f"[init_db] Feature 02 seeded: {summary_f2}")
        else:
            print(f"[init_db] Feature 02 already seeded ({customer_count} customers), skipping.")

        pred_count = db.scalar(select(func.count()).select_from(PurchasePrediction)) or 0
        if pred_count == 0:
            try:
                print("[init_db] Generating initial purchase predictions & reminders...")
                PredictionService.generate(db, as_of_date=date.today())
                ReminderService.generate(db, as_of_date=date.today())
                print("[init_db] Initial predictions & reminders generated.")
            except Exception as exc:
                print(f"[init_db] Warning: initial prediction generation skipped ({exc})")

        print("[init_db] Ensuring Feature 04 delivery world is seeded...")
        summary_f4 = seed_feature04_world(db, seed=42, reset=False)
        print(f"[init_db] Feature 04 ready: {summary_f4}")


if __name__ == "__main__":
    main()
