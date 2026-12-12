"""Idempotent CLI to seed Feature 04 road network, customer locations, riders, and active deliveries."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal
from app.delivery.service import seed_feature04_world


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Feature 04 delivery operations world")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        counts = seed_feature04_world(db, seed=args.seed, reset=args.reset)
        print(f"Feature 04 seeded (seed={args.seed}, reset={args.reset}): {counts}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
