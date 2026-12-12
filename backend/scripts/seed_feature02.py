"""Deterministic synthetic data generator for Feature 02 (Predicting Customer Needs).

Usage:
    python scripts/seed_feature02.py --seed 42 --days 120 --reset
"""

from __future__ import annotations

import argparse
import math
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import numpy as np
from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal  # noqa: E402
from app.models.core import (  # noqa: E402
    Cart,
    Customer,
    DarkStore,
    Inventory,
    Order,
    OrderItem,
    Product,
)
from app.predictions.gt_models import SeedRegistry, SyntheticGroundTruth  # noqa: E402
from app.predictions.models import (  # noqa: E402
    InventoryForecast,
    PurchasePrediction,
    Reminder,
    ReminderPreference,
)


DARK_STORES = [
    ("BLR-KOR", "HyperSpeed Koramangala Hub", "Bengaluru", "Koramangala 4th Block", 12.9352, 77.6245),
    ("BLR-IND", "HyperSpeed Indiranagar Pod", "Bengaluru", "Indiranagar 100ft Rd", 12.9784, 77.6408),
    ("MUM-BAN", "HyperSpeed Bandra West Store", "Mumbai", "Bandra West Pali Hill", 19.0596, 72.8295),
    ("DEL-HKZ", "HyperSpeed Hauz Khas Depot", "New Delhi", "Hauz Khas Enclave", 28.5494, 77.2001),
    ("HYD-JUB", "HyperSpeed Jubilee Hills Pod", "Hyderabad", "Jubilee Hills Rd 36", 17.4326, 78.4071),
]

# 120 Indian quick-commerce SKUs across 10 categories
# Tuple: (sku, name, category, unit, pack_size, price_inr, is_seasonal, shelf_life_days, base_interval_days, qty_choices)
PRODUCT_CATALOG = [
    # Dairy (14)
    ("DAIRY-001", "Amul Taaza Toned Milk 500ml", "dairy", "500ml", 12, 28.0, False, 3, 2, [1, 2, 3]),
    ("DAIRY-002", "Amul Gold Full Cream Milk 1L", "dairy", "1L", 10, 68.0, False, 3, 3, [1, 2]),
    ("DAIRY-003", "Nandini GoodLife Milk 500ml", "dairy", "500ml", 12, 26.0, False, 7, 3, [1, 2, 4]),
    ("DAIRY-004", "Mother Dairy Classic Curd 400g", "dairy", "400g", 10, 38.0, False, 5, 4, [1, 2]),
    ("DAIRY-005", "Amul Masti Dahi 1kg", "dairy", "1kg", 6, 76.0, False, 6, 7, [1]),
    ("DAIRY-006", "Amul Salted Butter 100g", "dairy", "100g", 12, 60.0, False, 60, 14, [1, 2]),
    ("DAIRY-007", "Amul Malai Paneer 200g", "dairy", "200g", 10, 92.0, False, 7, 7, [1, 2]),
    ("DAIRY-008", "Epigamia Greek Yogurt Blueberry", "dairy", "90g", 12, 60.0, False, 10, 6, [1, 2]),
    ("DAIRY-009", "Amul Cheese Slices 200g", "dairy", "200g", 10, 140.0, False, 90, 18, [1]),
    ("DAIRY-010", "Mother Dairy Mishti Doi 400g", "dairy", "400g", 8, 55.0, False, 7, 10, [1, 2]),
    ("DAIRY-011", "Amul Fresh Cream 250ml", "dairy", "250ml", 12, 70.0, False, 45, 21, [1]),
    ("DAIRY-012", "Milky Mist Cheddar Block 200g", "dairy", "200g", 8, 165.0, False, 90, 22, [1]),
    ("DAIRY-013", "Yakult Probiotic Drink 5pk", "dairy", "5x65ml", 8, 90.0, False, 20, 7, [1, 2]),
    ("DAIRY-014", "Amul Buttermilk Spiced 200ml", "dairy", "200ml", 16, 15.0, False, 15, 5, [2, 4]),
    # Bakery (10)
    ("BAK-001", "Harvest Gold Brown Bread 400g", "bakery", "400g", 8, 50.0, False, 4, 4, [1, 2]),
    ("BAK-002", "Britannia 100% Whole Wheat Bread", "bakery", "400g", 8, 55.0, False, 4, 5, [1]),
    ("BAK-003", "Modern Milk Plus White Bread", "bakery", "400g", 8, 45.0, False, 4, 4, [1, 2]),
    ("BAK-004", "The Baker's Dozen Sourdough Loaf", "bakery", "350g", 6, 145.0, False, 4, 7, [1]),
    ("BAK-005", "La Americana Burger Buns 4pk", "bakery", "200g", 8, 45.0, False, 5, 12, [1, 2]),
    ("BAK-006", "English Oven Ladi Pav 6pk", "bakery", "250g", 10, 35.0, False, 4, 8, [1, 2]),
    ("BAK-007", "Britannia Milk Rusk 300g", "bakery", "300g", 10, 60.0, False, 60, 18, [1]),
    ("BAK-008", "iD Malabar Parota 5pk", "bakery", "400g", 8, 95.0, False, 6, 8, [1, 2]),
    ("BAK-009", "Bauli Moonfils Croissant Choco", "bakery", "47g", 16, 30.0, False, 45, 7, [1, 2]),
    ("BAK-010", "English Oven Multigrain Bread", "bakery", "400g", 8, 60.0, False, 4, 5, [1]),
    # Eggs & Protein (10)
    ("EGG-001", "Fresho Farm White Eggs 6pk", "eggs_protein", "6 pcs", 12, 54.0, False, 14, 5, [1, 2]),
    ("EGG-002", "Fresho Classic White Eggs 12pk", "eggs_protein", "12 pcs", 8, 102.0, False, 14, 7, [1, 2]),
    ("EGG-003", "Eggoz Nutra Brown Eggs 30pk", "eggs_protein", "30 pcs", 4, 285.0, False, 14, 14, [1]),
    ("EGG-004", "Licious Classic Chicken Breast 500g", "eggs_protein", "500g", 6, 269.0, False, 3, 7, [1, 2]),
    ("EGG-005", "Prasuma Pork Momos 24pcs", "eggs_protein", "450g", 6, 295.0, False, 60, 16, [1]),
    ("EGG-006", "Mooz Classic Firm Tofu 200g", "eggs_protein", "200g", 8, 85.0, False, 12, 9, [1, 2]),
    ("EGG-007", "Fortune Soya Chunks 200g", "eggs_protein", "200g", 12, 52.0, False, 180, 24, [1]),
    ("EGG-008", "iD Fresh Idli Dosa Batter 1kg", "eggs_protein", "1kg", 8, 92.0, False, 6, 6, [1, 2]),
    ("EGG-009", "Pintola High Protein Peanut Butter", "eggs_protein", "510g", 6, 299.0, False, 180, 28, [1]),
    ("EGG-010", "MuscleBlaze Whey Protein Sachet 5pk", "eggs_protein", "5x33g", 8, 420.0, False, 180, 15, [1]),
    # Produce (14)
    ("PRD-001", "Fresh Hybrid Tomatoes 500g", "produce", "500g", 15, 28.0, False, 4, 4, [1, 2]),
    ("PRD-002", "Nashik Red Onions 1kg", "produce", "1kg", 15, 48.0, False, 14, 7, [1, 2]),
    ("PRD-003", "Agra Potatoes 1kg", "produce", "1kg", 15, 38.0, False, 14, 7, [1, 2]),
    ("PRD-004", "Yelakki Bananas 500g", "produce", "500g", 12, 46.0, False, 3, 4, [1, 2]),
    ("PRD-005", "Robusta Bananas 6pcs", "produce", "6 pcs", 12, 42.0, False, 3, 4, [1, 2]),
    ("PRD-006", "Fresh Coriander Bunch 100g", "produce", "100g", 20, 18.0, False, 3, 4, [1]),
    ("PRD-007", "Baby Spinach Palak 250g", "produce", "250g", 12, 32.0, False, 3, 5, [1, 2]),
    ("PRD-008", "Royal Gala Apples 4pcs", "produce", "500g", 10, 165.0, False, 10, 8, [1, 2]),
    ("PRD-009", "Fresh Lemons 6pcs", "produce", "250g", 16, 30.0, False, 7, 7, [1]),
    ("PRD-010", "Green Capsicum 500g", "produce", "500g", 10, 44.0, False, 5, 6, [1]),
    ("PRD-011", "Green Chillies 100g", "produce", "100g", 20, 16.0, False, 6, 7, [1]),
    ("PRD-012", "Ginger Fresh 200g", "produce", "200g", 16, 34.0, False, 14, 10, [1]),
    ("PRD-013", "Garlic Peeled 200g", "produce", "200g", 12, 58.0, False, 14, 12, [1]),
    ("PRD-014", "Tender Cucumber 500g", "produce", "500g", 12, 28.0, False, 5, 5, [1, 2]),
    # Staples (14)
    ("STP-001", "Aashirvaad Whole Wheat Atta 5kg", "staples", "5kg", 4, 245.0, False, 120, 26, [1]),
    ("STP-002", "India Gate Basmati Rice 5kg", "staples", "5kg", 4, 495.0, False, 180, 32, [1]),
    ("STP-003", "Tata Sampann Toor Dal 1kg", "staples", "1kg", 10, 175.0, False, 180, 22, [1, 2]),
    ("STP-004", "Tata Sampann Moong Dal 1kg", "staples", "1kg", 10, 155.0, False, 180, 25, [1]),
    ("STP-005", "Fortune Sunlite Sunflower Oil 1L", "staples", "1L", 12, 142.0, False, 180, 18, [1, 2]),
    ("STP-006", "Fortune Kachi Ghani Mustard Oil 1L", "staples", "1L", 12, 168.0, False, 180, 24, [1]),
    ("STP-007", "Tata Salt Iodized 1kg", "staples", "1kg", 15, 28.0, False, 365, 35, [1]),
    ("STP-008", "Madhur Pure Sugar 1kg", "staples", "1kg", 12, 54.0, False, 365, 28, [1]),
    ("STP-009", "Quaker Oats 1kg", "staples", "1kg", 8, 189.0, False, 180, 24, [1]),
    ("STP-010", "Tata Sampann Poha 500g", "staples", "500g", 12, 48.0, False, 120, 18, [1, 2]),
    ("STP-011", "Saffola Gold Cooking Oil 1L", "staples", "1L", 12, 185.0, False, 180, 20, [1]),
    ("STP-012", "Maggi 2-Minute Noodles 6pk", "staples", "420g", 12, 84.0, False, 180, 12, [1, 2]),
    ("STP-013", "MTR Rava Idli Mix 500g", "staples", "500g", 10, 110.0, False, 180, 25, [1]),
    ("STP-014", "Tata Sampann Besan 500g", "staples", "500g", 12, 72.0, False, 120, 26, [1]),
    # Snacks (12)
    ("SNK-001", "Lay's India's Magic Masala 50g", "snacks", "50g", 24, 20.0, False, 90, 5, [1, 2, 3]),
    ("SNK-002", "Kurkure Masala Munch 75g", "snacks", "75g", 24, 20.0, False, 90, 6, [1, 2]),
    ("SNK-003", "Haldiram's Aloo Bhujia 200g", "snacks", "200g", 12, 58.0, False, 120, 10, [1, 2]),
    ("SNK-004", "Britannia Marie Gold 250g", "snacks", "250g", 16, 35.0, False, 120, 11, [1, 2]),
    ("SNK-005", "Sunfeast Dark Fantasy Choco Fills", "snacks", "150g", 12, 80.0, False, 120, 12, [1, 2]),
    ("SNK-006", "Farmley Roasted Makhana 70g", "snacks", "70g", 10, 125.0, False, 90, 10, [1]),
    ("SNK-007", "Cadbury Dairy Milk Silk 150g", "snacks", "150g", 12, 175.0, False, 180, 14, [1]),
    ("SNK-008", "Act II Butter Popcorn 90g", "snacks", "90g", 16, 35.0, False, 180, 11, [1, 2]),
    ("SNK-009", "Britannia Good Day Cashew 200g", "snacks", "200g", 14, 45.0, False, 120, 10, [1, 2]),
    ("SNK-010", "Bingo Mad Angles Achaari Masti", "snacks", "72g", 20, 20.0, False, 90, 7, [1, 2]),
    ("SNK-011", "Happilo California Almonds 200g", "snacks", "200g", 8, 235.0, False, 180, 24, [1]),
    ("SNK-012", "Paper Boat Chikki Peanut 120g", "snacks", "120g", 12, 50.0, False, 120, 14, [1]),
    # Beverages (12)
    ("BEV-001", "Tata Tea Gold 500g", "beverages", "500g", 8, 285.0, False, 240, 28, [1]),
    ("BEV-002", "Nescafe Classic Coffee Jar 90g", "beverages", "90g", 8, 310.0, False, 365, 30, [1]),
    ("BEV-003", "Red Bull Energy Drink 250ml", "beverages", "250ml", 24, 125.0, False, 180, 6, [1, 2]),
    ("BEV-004", "Coca-Cola Zero Sugar Can 300ml", "beverages", "300ml", 24, 40.0, False, 180, 5, [1, 2, 4]),
    ("BEV-005", "Tropicana 100% Orange Juice 1L", "beverages", "1L", 8, 135.0, False, 90, 9, [1, 2]),
    ("BEV-006", "Raw Pressery Coconut Water 200ml", "beverages", "200ml", 12, 55.0, False, 45, 5, [1, 2]),
    ("BEV-007", "Bisleri Mineral Water 1L", "beverages", "1L", 12, 20.0, False, 180, 4, [2, 4, 6]),
    ("BEV-008", "Bournvita Health Drink 500g", "beverages", "500g", 8, 245.0, False, 240, 30, [1]),
    ("BEV-009", "Lipton Green Tea Lemon 25 Bags", "beverages", "25 bags", 10, 165.0, False, 240, 24, [1]),
    ("BEV-010", "Storia Mango Milkshake 180ml", "beverages", "180ml", 16, 35.0, False, 90, 7, [1, 2]),
    ("BEV-011", "Sleepy Owl Cold Brew Pack", "beverages", "5 bags", 8, 220.0, False, 180, 14, [1]),
    ("BEV-012", "Real Mixed Fruit Juice 1L", "beverages", "1L", 8, 120.0, False, 90, 10, [1]),
    # Household & Cleaning (12)
    ("HHC-001", "Surf Excel Matic Liquid 1L", "household_cleaning", "1L", 8, 225.0, False, 365, 32, [1]),
    ("HHC-002", "Ariel Complete Detergent 1kg", "household_cleaning", "1kg", 8, 210.0, False, 365, 34, [1]),
    ("HHC-003", "Vim Dishwash Gel Lemon 750ml", "household_cleaning", "750ml", 10, 155.0, False, 365, 28, [1]),
    ("HHC-004", "Harpic Power Plus 1L", "household_cleaning", "1L", 10, 195.0, False, 365, 38, [1]),
    ("HHC-005", "Lizol Floor Cleaner Citrus 975ml", "household_cleaning", "975ml", 10, 198.0, False, 365, 35, [1]),
    ("HHC-006", "Dettol Liquid Handwash Refill 750ml", "household_cleaning", "750ml", 10, 115.0, False, 365, 26, [1]),
    ("HHC-007", "Origami Kitchen Towel 2 Rolls", "household_cleaning", "2 rolls", 12, 110.0, False, 365, 16, [1, 2]),
    ("HHC-008", "Scotch-Brite Scrub Pad 3pk", "household_cleaning", "3 pcs", 12, 95.0, False, 365, 35, [1]),
    ("HHC-009", "Shalimar Garbage Bags Medium 30pk", "household_cleaning", "30 pcs", 12, 85.0, False, 365, 22, [1]),
    ("HHC-010", "Colin Glass Cleaner Spray 500ml", "household_cleaning", "500ml", 10, 105.0, False, 365, 42, [1]),
    ("HHC-011", "Good Knight Gold Flash Refill", "household_cleaning", "45ml", 16, 82.0, False, 365, 30, [1]),
    ("HHC-012", "Odonil Bathroom Air Freshener", "household_cleaning", "75g", 16, 58.0, False, 365, 32, [1]),
    # Personal Care (10)
    ("PER-001", "Colgate Strong Teeth 200g", "personal_care", "200g", 12, 118.0, False, 365, 30, [1]),
    ("PER-002", "Dove Cream Beauty Bar 3x100g", "personal_care", "300g", 10, 195.0, False, 365, 28, [1]),
    ("PER-003", "Head & Shoulders Anti-Dandruff 340ml", "personal_care", "340ml", 8, 320.0, False, 365, 36, [1]),
    ("PER-004", "Nivea Soft Light Moisturizer 200ml", "personal_care", "200ml", 8, 290.0, False, 365, 38, [1]),
    ("PER-005", "Whisper Ultra Clean XL 15 Pads", "personal_care", "15 pcs", 10, 175.0, False, 365, 28, [1]),
    ("PER-006", "Gillette Mach3 Blades 4pk", "personal_care", "4 pcs", 8, 495.0, False, 365, 45, [1]),
    ("PER-007", "Cetaphil Gentle Skin Cleanser 125ml", "personal_care", "125ml", 8, 355.0, False, 365, 35, [1]),
    ("PER-008", "Parachute Coconut Hair Oil 300ml", "personal_care", "300ml", 10, 135.0, False, 365, 35, [1]),
    ("PER-009", "Himalaya Neem Face Wash 150ml", "personal_care", "150ml", 10, 175.0, False, 365, 32, [1]),
    ("PER-010", "Pears Pure & Gentle Shower Gel 250ml", "personal_care", "250ml", 8, 185.0, False, 365, 30, [1]),
    # Seasonal (12) - is_seasonal=True
    ("SEA-001", "Kwality Wall's Vanilla Ice Cream 700ml", "seasonal", "700ml", 6, 155.0, True, 90, 8, [1, 2]),
    ("SEA-002", "Amul Alphonso Mango Ice Cream 750ml", "seasonal", "750ml", 6, 195.0, True, 90, 9, [1]),
    ("SEA-003", "Magnum Almond Ice Cream Stick", "seasonal", "80ml", 12, 95.0, True, 90, 6, [1, 2]),
    ("SEA-004", "Thums Up Chilled Bottle 750ml", "seasonal", "750ml", 12, 45.0, True, 120, 5, [1, 2]),
    ("SEA-005", "Sprite Lime Refreshing 750ml", "seasonal", "750ml", 12, 45.0, True, 120, 6, [1, 2]),
    ("SEA-006", "Minimalist SPF 50 Sunscreen 50g", "seasonal", "50g", 8, 399.0, True, 365, 28, [1]),
    ("SEA-007", "Neutrogena Ultra Sheer SPF 50+", "seasonal", "88ml", 8, 599.0, True, 365, 32, [1]),
    ("SEA-008", "Glucon-D Tangy Orange 500g", "seasonal", "500g", 10, 165.0, True, 180, 18, [1]),
    ("SEA-009", "Rooh Afza Sharbat 750ml", "seasonal", "750ml", 8, 175.0, True, 240, 24, [1]),
    ("SEA-010", "Paper Boat Aamras Drink 250ml", "seasonal", "250ml", 16, 35.0, True, 90, 6, [1, 2]),
    ("SEA-011", "Vaseline Intensive Winter Lotion 400ml", "seasonal", "400ml", 8, 340.0, True, 365, 28, [1]),
    ("SEA-012", "Cadbury Hot Chocolate Powder 200g", "seasonal", "200g", 8, 185.0, True, 240, 20, [1]),
]

FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna", "Ishaan",
    "Ananya", "Diya", "Pari", "Saanvi", "Aadhya", "Kiara", "Myra", "Meera", "Riya", "Kavya",
    "Rohan", "Karthik", "Nikhil", "Siddharth", "Pranav", "Varun", "Manish", "Rahul", "Samarth", "Dev",
    "Priya", "Neha", "Sneha", "Pooja", "Shreya", "Tanvi", "Nandini", "Ishita", "Aarti", "Radhika",
]
LAST_NAMES = [
    "Sharma", "Verma", "Patel", "Reddy", "Nair", "Iyer", "Kulkarni", "Joshi", "Gupta", "Mehta",
    "Rao", "Singh", "Kapoor", "Malhotra", "Bhat", "Desai", "Chopra", "Menon", "Agarwal", "Banerjee",
]

ARCHETYPES = [
    "daily_milk_household",
    "weekly_grocery_planner",
    "monthly_essentials_stocker",
    "impulse_snack_buyer",
    "bachelor_small_household",
    "large_family",
    "occasional_low_activity",
]


def _seasonal_rate_multiplier(day_idx: int, total_days: int, product_idx: int) -> float:
    """Smooth seasonal curve across the history window (peak vs off-season ~2.4x swing)."""
    phase = (product_idx % 4) * (math.pi / 3.0)
    angle = 2.0 * math.pi * (day_idx / max(total_days, 1)) + phase
    # Maps [-1, 1] -> [0.55, 1.65] so seasonal demand clearly shifts across the window
    return 1.10 + 0.55 * math.sin(angle)


def _reset_feature02_data(db: Session) -> None:
    """Remove only Feature 02 tables and rows registered in f02_seed_registry."""
    db.execute(delete(Reminder))
    db.execute(delete(ReminderPreference))
    db.execute(delete(PurchasePrediction))
    db.execute(delete(InventoryForecast))
    db.execute(delete(SyntheticGroundTruth))

    registry_rows = db.execute(select(SeedRegistry)).scalars().all()
    by_type: dict[str, list[int]] = {}
    for r in registry_rows:
        by_type.setdefault(r.entity_type, []).append(r.entity_id)

    for entity_type, model_cls in [
        ("cart", Cart),
        ("order", Order),
        ("inventory", Inventory),
        ("customer", Customer),
        ("product", Product),
        ("dark_store", DarkStore),
    ]:
        ids = by_type.get(entity_type, [])
        for k in range(0, len(ids), 500):
            chunk = ids[k : k + 500]
            db.execute(delete(model_cls).where(model_cls.id.in_(chunk)))

    db.execute(delete(SeedRegistry))
    db.commit()


def _register_ids(db: Session, entity_type: str, ids: list[int]) -> None:
    if not ids:
        return
    rows = [{"entity_type": entity_type, "entity_id": eid} for eid in ids]
    for k in range(0, len(rows), 2000):
        db.execute(insert(SeedRegistry), rows[k : k + 2000])


def seed_feature02(
    db: Session,
    seed: int = 42,
    days: int = 120,
    customers_count: int = 3600,
    end_date: date | None = None,
    reset: bool = False,
) -> dict[str, int]:
    """Deterministically seed dark stores, customers, SKUs, orders, inventory, and eval ground truth."""
    if reset:
        _reset_feature02_data(db)

    existing_seed_count = db.execute(select(SeedRegistry.id).limit(1)).scalar_one_or_none()
    if existing_seed_count is not None:
        return {
            "dark_stores": 0,
            "products": 0,
            "customers": 0,
            "orders": 0,
            "inventory": 0,
            "ground_truth": 0,
            "skipped_already_seeded": 1,
        }

    rng = np.random.default_rng(seed)
    anchor_date = end_date or date.today()
    start_date = anchor_date - timedelta(days=days - 1)

    # 1. Dark stores
    stores: list[DarkStore] = []
    for code, name, city, area, lat, lon in DARK_STORES:
        store = DarkStore(
            code=code, name=name, city=city, area=area, latitude=lat, longitude=lon, is_active=True
        )
        db.add(store)
        stores.append(store)
    db.flush()
    _register_ids(db, "dark_store", [s.id for s in stores])

    # 2. Products (120 SKUs)
    products: list[Product] = []
    products_by_cat: dict[str, list[tuple[int, Product, int, list[int]]]] = {}
    for idx, row in enumerate(PRODUCT_CATALOG):
        sku, name, category, unit, pack_size, price_inr, is_seasonal, shelf_life, base_iv, qty_choices = row
        prod = Product(
            sku=sku,
            name=name,
            category=category,
            unit=unit,
            pack_size=pack_size,
            price_inr=price_inr,
            image_url=f"/products/{category}.svg",
            is_seasonal=is_seasonal,
            shelf_life_days=shelf_life,
        )
        db.add(prod)
        products.append(prod)
    db.flush()
    _register_ids(db, "product", [p.id for p in products])

    for idx, (prod, row) in enumerate(zip(products, PRODUCT_CATALOG)):
        _, _, category, _, _, _, _, _, base_iv, qty_choices = row
        products_by_cat.setdefault(category, []).append((idx, prod, base_iv, qty_choices))

    # 3. Customers (scalable across 7 archetypes)
    archetype_weights = [0.22, 0.22, 0.12, 0.14, 0.12, 0.10, 0.08]
    customers: list[Customer] = []
    cust_archetypes: list[str] = []
    new_cust_start = int(customers_count * 0.90)
    next_cust_id = (db.execute(select(func.coalesce(func.max(Customer.id), 0))).scalar_one() or 0) + 1
    cust_dicts: list[dict] = []
    now_utc = datetime.now(timezone.utc)

    for i in range(customers_count):
        fn = FIRST_NAMES[i % len(FIRST_NAMES)]
        ln = LAST_NAMES[(i * 7 + i // len(FIRST_NAMES)) % len(LAST_NAMES)]
        store = stores[i % len(stores)]
        archetype = str(rng.choice(ARCHETYPES, p=archetype_weights))
        if i >= new_cust_start:
            archetype = "occasional_low_activity"
        cid = next_cust_id + i
        cust_dicts.append(
            {
                "id": cid,
                "name": f"{fn} {ln}",
                "phone": f"+9198{cid:08d}",
                "email": f"user{cid:05d}.{fn.lower()}.{ln.lower()}@example.test",
                "primary_dark_store_id": store.id,
                "segment_tag": archetype,
                "created_at": now_utc,
            }
        )
        cust_archetypes.append(archetype)

    for k in range(0, len(cust_dicts), 2000):
        db.execute(insert(Customer), cust_dicts[k : k + 2000])
    db.flush()
    customers = db.execute(
        select(Customer).where(Customer.id >= next_cust_id).order_by(Customer.id.asc())
    ).scalars().all()
    _register_ids(db, "customer", [c.id for c in customers])

    # Helper to pick products for each archetype
    def _sample_cat_products(cat: str, count: int) -> list[tuple[int, Product, int, list[int]]]:
        pool = products_by_cat[cat]
        chosen_idx = rng.choice(len(pool), size=min(count, len(pool)), replace=False)
        return [pool[int(j)] for j in chosen_idx]

    # Track daily events: (customer_idx, day_idx) -> list of (product, qty)
    order_basket: dict[tuple[int, int], list[tuple[Product, int]]] = {}
    gt_dicts: list[dict] = []

    churn_limit = max(40, int(customers_count * 0.25))
    shift_limit = max(35, int(customers_count * 0.22))
    churn_assigned = 0
    freq_shift_assigned = 0

    for ci, (cust, archetype) in enumerate(zip(customers, cust_archetypes)):
        is_new_customer = ci >= new_cust_start
        history_start_day = int(rng.integers(days - 18, days - 6)) if is_new_customer else int(rng.integers(0, 12))

        selected: list[tuple[int, Product, int, list[int]]] = []
        if archetype == "daily_milk_household":
            selected += _sample_cat_products("dairy", 2)
            selected += _sample_cat_products("bakery", 1)
            selected += _sample_cat_products("produce", 2)
            selected += _sample_cat_products("eggs_protein", 1)
            selected += _sample_cat_products("staples", 1)
        elif archetype == "weekly_grocery_planner":
            selected += _sample_cat_products("dairy", 2)
            selected += _sample_cat_products("produce", 3)
            selected += _sample_cat_products("bakery", 1)
            selected += _sample_cat_products("eggs_protein", 1)
            selected += _sample_cat_products("snacks", 1)
            selected += _sample_cat_products("beverages", 1)
        elif archetype == "monthly_essentials_stocker":
            selected += _sample_cat_products("staples", 3)
            selected += _sample_cat_products("household_cleaning", 2)
            selected += _sample_cat_products("personal_care", 2)
            selected += _sample_cat_products("dairy", 1)
        elif archetype == "impulse_snack_buyer":
            selected += _sample_cat_products("snacks", 3)
            selected += _sample_cat_products("beverages", 2)
            selected += _sample_cat_products("seasonal", 2)
        elif archetype == "bachelor_small_household":
            selected += _sample_cat_products("dairy", 1)
            selected += _sample_cat_products("bakery", 1)
            selected += _sample_cat_products("eggs_protein", 1)
            selected += _sample_cat_products("snacks", 2)
            selected += _sample_cat_products("beverages", 1)
        elif archetype == "large_family":
            selected += _sample_cat_products("dairy", 2)
            selected += _sample_cat_products("produce", 3)
            selected += _sample_cat_products("eggs_protein", 2)
            selected += _sample_cat_products("staples", 2)
            selected += _sample_cat_products("household_cleaning", 1)
        else:  # occasional_low_activity
            selected += _sample_cat_products("dairy", 1)
            selected += _sample_cat_products("snacks", 1)
            selected += _sample_cat_products("seasonal", 1)

        # Deduplicate while preserving order
        seen_pids: set[int] = set()
        dedup_selected = []
        for item in selected:
            if item[1].id not in seen_pids:
                seen_pids.add(item[1].id)
                dedup_selected.append(item)

        for prod_idx, prod, cat_base_iv, qty_choices in dedup_selected:
            # Determine true base interval & pattern type
            if is_new_customer or archetype == "occasional_low_activity":
                pattern_type = "low_history"
                base_iv = float(max(3, cat_base_iv + rng.integers(-1, 4)))
                jitter_ratio = 0.25
            elif archetype == "impulse_snack_buyer":
                pattern_type = "irregular"
                base_iv = float(max(3, cat_base_iv + rng.uniform(-1.5, 4.0)))
                jitter_ratio = 0.55
            elif prod.is_seasonal:
                pattern_type = "seasonal"
                base_iv = float(max(3, cat_base_iv))
                jitter_ratio = 0.22
            else:
                # Mix of strongly regular and moderately irregular
                if rng.random() < 0.72:
                    pattern_type = "regular"
                    jitter_ratio = 0.12 if archetype != "large_family" else 0.14
                else:
                    pattern_type = "irregular"
                    jitter_ratio = 0.48

                # Adjust interval by archetype
                if archetype == "daily_milk_household" and prod.category == "dairy":
                    base_iv = float(rng.choice([2.0, 3.0]))
                elif archetype == "large_family":
                    base_iv = float(max(2.0, cat_base_iv * 0.75))
                elif archetype == "weekly_grocery_planner" and prod.category in ("produce", "dairy", "bakery"):
                    base_iv = float(rng.choice([5.0, 6.0, 7.0]))
                else:
                    base_iv = float(max(2.0, cat_base_iv * rng.uniform(0.85, 1.15)))

            second_iv: float | None = None
            freq_shift_day: int | None = None
            churn_day: int | None = None

            if not is_new_customer and pattern_type in ("regular", "irregular") and base_iv <= 14:
                churn_low = max(30, days // 2)
                churn_high = days - 38
                shift_low = max(30, days // 2)
                shift_high = days - 25
                if churn_assigned < churn_limit and churn_high > churn_low and rng.random() < 0.08:
                    pattern_type = "churned"
                    churn_day = int(rng.integers(churn_low, churn_high))
                    churn_assigned += 1
                elif freq_shift_assigned < shift_limit and shift_high > shift_low and rng.random() < 0.08:
                    pattern_type = "freq_shift"
                    freq_shift_day = int(rng.integers(shift_low, shift_high))
                    # Either speed up or slow down sharply
                    second_iv = round(base_iv * 0.5, 1) if base_iv >= 6 else round(base_iv * 2.2, 1)
                    second_iv = float(max(2.0, min(18.0, second_iv)))
                    freq_shift_assigned += 1

            # Typical quantity for customer-SKU
            if archetype == "large_family" and len(qty_choices) > 1:
                pref_qty = int(qty_choices[-1])
            else:
                pref_qty = int(qty_choices[0])

            # Simulate purchase dates
            curr_day = history_start_day + int(rng.integers(0, max(2, int(round(base_iv)))))
            purchase_days_count = 0
            max_purchases = 2 if pattern_type == "low_history" else 999

            while curr_day < days and purchase_days_count < max_purchases:
                if churn_day is not None and curr_day >= churn_day:
                    break

                # Occasional skipped cycle (for irregular / normal realism, never for strongly regular first 2)
                skip_prob = 0.18 if pattern_type == "irregular" else (0.04 if pattern_type == "regular" else 0.08)
                if purchase_days_count >= 2 and rng.random() < skip_prob:
                    step_iv = second_iv if (freq_shift_day is not None and curr_day >= freq_shift_day and second_iv) else base_iv
                    curr_day += max(1, int(round(step_iv)))
                    continue

                # Determine quantity variation
                if len(qty_choices) > 1 and rng.random() < 0.25:
                    qty = int(rng.choice(qty_choices))
                else:
                    qty = pref_qty

                order_basket.setdefault((ci, curr_day), []).append((prod, qty))
                purchase_days_count += 1

                # Advance to next purchase day
                active_iv = (
                    second_iv
                    if (freq_shift_day is not None and curr_day >= freq_shift_day and second_iv is not None)
                    else base_iv
                )
                if prod.is_seasonal:
                    mult = _seasonal_rate_multiplier(curr_day, days, prod_idx)
                    # Higher demand multiplier -> shorter interval
                    active_iv = max(2.0, active_iv / mult)

                noise = float(rng.normal(0.0, max(0.2, active_iv * jitter_ratio)))
                # Occasional early top-up for irregular buyers
                if pattern_type == "irregular" and rng.random() < 0.12:
                    next_step = max(1, int(round(active_iv * 0.45)))
                else:
                    next_step = max(1, int(round(active_iv + noise)))
                curr_day += next_step

            gt_dicts.append(
                {
                    "customer_id": cust.id,
                    "product_id": prod.id,
                    "archetype": archetype,
                    "pattern_type": pattern_type,
                    "true_base_interval_days": round(base_iv, 2),
                    "true_second_interval_days": round(second_iv, 2) if second_iv else None,
                    "freq_shift_day": freq_shift_day,
                    "churn_day": churn_day,
                    "true_quantity": pref_qty,
                    "seed": seed,
                }
            )

        # Add 0-1 one-off non-recurring purchases per customer
        if rng.random() < 0.65:
            one_off_prod = products[int(rng.integers(0, len(products)))]
            if one_off_prod.id not in seen_pids:
                one_off_day = int(rng.integers(history_start_day, days))
                order_basket.setdefault((ci, one_off_day), []).append((one_off_prod, 1))
                gt_dicts.append(
                    {
                        "customer_id": cust.id,
                        "product_id": one_off_prod.id,
                        "archetype": archetype,
                        "pattern_type": "one_off",
                        "true_base_interval_days": None,
                        "true_second_interval_days": None,
                        "freq_shift_day": None,
                        "churn_day": None,
                        "true_quantity": 1,
                        "seed": seed,
                    }
                )

    # 4. Materialize orders & order items via chunked Core inserts (~7% cancelled orders)
    next_order_id = (db.execute(select(func.coalesce(func.max(Order.id), 0))).scalar_one() or 0) + 1
    created_order_ids: list[int] = []
    order_dicts: list[dict] = []
    item_dicts: list[dict] = []
    store_sku_trailing_units: dict[tuple[int, int], float] = {}
    recent_cutoff_day = max(0, days - 30)

    for idx_o, ((ci, day_idx), basket_items) in enumerate(
        sorted(order_basket.items(), key=lambda x: (x[0][1], x[0][0]))
    ):
        cust = customers[ci]
        order_date = start_date + timedelta(days=day_idx)
        hour = int(rng.integers(7, 22))
        minute = int(rng.integers(0, 60))
        ordered_dt = datetime.combine(order_date, time(hour, minute, 0), tzinfo=timezone.utc)

        is_cancelled = rng.random() < 0.07
        status = "cancelled" if is_cancelled else "delivered"
        delivered_dt = None if is_cancelled else (ordered_dt + timedelta(minutes=int(rng.integers(9, 19))))

        merged: dict[int, tuple[Product, int]] = {}
        for prod, qty in basket_items:
            if prod.id in merged:
                merged[prod.id] = (prod, merged[prod.id][1] + qty)
            else:
                merged[prod.id] = (prod, qty)

        total_inr = sum(prod.price_inr * qty for prod, qty in merged.values())
        oid = next_order_id + idx_o
        created_order_ids.append(oid)
        order_dicts.append(
            {
                "id": oid,
                "customer_id": cust.id,
                "dark_store_id": cust.primary_dark_store_id,
                "status": status,
                "ordered_at": ordered_dt,
                "delivered_at": delivered_dt,
                "total_amount_inr": round(total_inr, 2),
            }
        )

        for prod, qty in merged.values():
            item_dicts.append(
                {
                    "order_id": oid,
                    "product_id": prod.id,
                    "quantity": qty,
                    "unit_price_inr": prod.price_inr,
                }
            )
            if not is_cancelled and day_idx >= recent_cutoff_day:
                key = (cust.primary_dark_store_id, prod.id)
                store_sku_trailing_units[key] = store_sku_trailing_units.get(key, 0.0) + qty

    for k in range(0, len(order_dicts), 5000):
        db.execute(insert(Order), order_dicts[k : k + 5000])
    for k in range(0, len(item_dicts), 10000):
        db.execute(insert(OrderItem), item_dicts[k : k + 10000])
    _register_ids(db, "order", created_order_ids)

    # 5. Ground truth rows (evaluation-only)
    for k in range(0, len(gt_dicts), 5000):
        db.execute(insert(SyntheticGroundTruth), gt_dicts[k : k + 5000])

    # 6. Inventory per (dark_store, product) derived from baseline historical demand
    trailing_span = max(1, days - recent_cutoff_day)
    inv_rows: list[Inventory] = []
    for store in stores:
        for prod in products:
            hist_units_30d = store_sku_trailing_units.get((store.id, prod.id), 0.0)
            daily_rate = max(1.0, hist_units_30d / trailing_span)
            safety_stock = max(prod.pack_size, int(round(daily_rate * 0.35)))

            roll = float(rng.random())
            if roll < 0.14:
                # Tight / critical shortage candidate (below 1-day demand)
                on_hand = max(0, int(round(daily_rate * float(rng.uniform(0.25, 0.60)))))
                reserved = min(on_hand, int(round(daily_rate * 0.08)))
                incoming = 0 if rng.random() < 0.6 else prod.pack_size
                incoming_eta = 72 if incoming > 0 else None
            elif roll < 0.28:
                # Watch / low-stock candidate
                on_hand = max(2, int(round(daily_rate * float(rng.uniform(0.70, 1.05)))))
                reserved = min(on_hand // 4, int(round(daily_rate * 0.08)))
                incoming = prod.pack_size if rng.random() < 0.4 else 0
                incoming_eta = 36 if incoming > 0 else None
            elif roll < 0.31:
                # Out of stock SKU for availability testing
                on_hand = 0
                reserved = 0
                incoming = prod.pack_size
                incoming_eta = 60
            else:
                # Healthy stock (realistic 1.3-2.1 days cover)
                on_hand = max(safety_stock + prod.pack_size, int(round(daily_rate * float(rng.uniform(1.30, 2.05)))))
                reserved = min(on_hand // 5, int(round(daily_rate * 0.10)))
                incoming = prod.pack_size if rng.random() < 0.25 else 0
                incoming_eta = int(rng.choice([12, 24, 36])) if incoming > 0 else None

            if prod.shelf_life_days <= 5 and rng.random() < 0.20:
                expiry_days = int(rng.choice([1, 2]))
            else:
                expiry_days = prod.shelf_life_days

            inv_rows.append(
                Inventory(
                    dark_store_id=store.id,
                    product_id=prod.id,
                    on_hand=on_hand,
                    reserved=reserved,
                    incoming=incoming,
                    incoming_eta_hours=incoming_eta,
                    safety_stock=safety_stock,
                    expiry_days_remaining=expiry_days,
                )
            )

    db.add_all(inv_rows)
    db.flush()
    _register_ids(db, "inventory", [inv.id for inv in inv_rows])
    db.commit()

    return {
        "dark_stores": len(stores),
        "products": len(products),
        "customers": len(customers),
        "orders": len(created_order_ids),
        "inventory": len(inv_rows),
        "ground_truth": len(gt_dicts),
        "skipped_already_seeded": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed synthetic quick-commerce data for Feature 02.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    parser.add_argument("--days", type=int, default=120, help="History window in days (default: 120)")
    parser.add_argument("--customers", type=int, default=3600, help="Number of customers (default: 3600)")
    parser.add_argument(
        "--end-date",
        type=str,
        default=None,
        help="End date YYYY-MM-DD (default: today)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Remove previously seeded Feature 02 data before seeding",
    )
    args = parser.parse_args()

    end_dt = date.fromisoformat(args.end_date) if args.end_date else date.today()
    with SessionLocal() as db:
        summary = seed_feature02(
            db,
            seed=args.seed,
            days=args.days,
            customers_count=args.customers,
            end_date=end_dt,
            reset=args.reset,
        )
    print(f"Seed complete (seed={args.seed}, days={args.days}, customers={args.customers}, end_date={end_dt}): {summary}")


if __name__ == "__main__":
    main()
