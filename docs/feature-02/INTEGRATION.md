# Feature 02: Integration Guide (Merging into a Shared Platform)

This guide explains how to integrate **Feature 02: Predicting Customer Needs** cleanly into a shared multi-feature repository (`Features 01–06`) without colliding with teammates' code, routes, or Alembic migrations.

---

## 1. File Ownership: App Shell vs Feature 02

### A. Minimal App Shell Files (Shared Platform)
If your team already has its own FastAPI + SQLAlchemy + React shell on `main`, **discard or adapt** these scaffold files and keep only the integration hooks in Section 2:
- `backend/app/main.py` — FastAPI entrypoint & CORS
- `backend/app/core/config.py` & `backend/app/core/database.py` — SQLAlchemy `Base`, `SessionLocal`, `get_db`, `DATABASE_URL`
- `backend/app/models/core.py` — Shared quick-commerce tables (`dark_stores`, `customers`, `products`, `inventory`, `orders`, `order_items`, `carts`, `cart_items`)
- `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/script.py.mako`
- `backend/alembic/versions/ddeec779e607_init_core_and_feature02_tables.py` — Initial combined migration (split instructions in Section 3)
- `frontend/package.json`, `frontend/vite.config.ts`, `frontend/tsconfig.json`, `frontend/index.html`, `frontend/src/index.css`, `frontend/src/main.tsx`
- `frontend/src/App.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/api/client.ts`, `frontend/src/pages/HomePage.tsx`

### B. Feature 02-Only Files (Drop-In Self-Contained Module)
Copy these directly into the shared repository:
- **Backend Engine & APIs**: `backend/app/predictions/` (`__init__.py`, `config.py`, `models.py`, `gt_models.py`, `features.py`, `seasonality.py`, `lapse.py`, `confidence.py`, `baseline.py`, `ml_model.py`, `service.py`, `reminders.py`, `inventory_forecast.py`, `simulator.py`, `schemas.py`, `router.py`)
- **Causal Simulator World**: `backend/app/sim_world.py`
- **Scripts & Tests**: `backend/scripts/seed_feature02.py`, `evaluate_feature02.py`, `run_scenarios_feature02.py`, `backend/tests/test_feature02_*.py`
- **Frontend Feature Module**: `frontend/src/features/predictions/` (`api.ts`, `types.ts`, `components/StatusBadges.tsx`, `pages/PredictionsDashboardPage.tsx`, `pages/CustomerRemindersPage.tsx`) + `frontend/public/products/*.svg`
- **Docs**: `docs/feature-02/`

---

## 2. Exact Registration Lines Needed in Shared Shell

### Backend Router (`backend/app/main.py`)
```python
from app.predictions.router import router as predictions_router

app.include_router(predictions_router, prefix=settings.api_prefix)  # mounts under /api
```

### Frontend Routes (`frontend/src/App.tsx`)
```tsx
import { PredictionsDashboardPage } from "./features/predictions/pages/PredictionsDashboardPage";
import { CustomerRemindersPage } from "./features/predictions/pages/CustomerRemindersPage";

// Inside <Route path="/" element={<Layout />}>
<Route path="predictions" element={<PredictionsDashboardPage />} />
<Route path="predictions/reminders" element={<CustomerRemindersPage />} />
```

### Frontend Navigation (`frontend/src/components/Layout.tsx`)
```tsx
import { BarChart3, BellRing } from "lucide-react";

const navItems = [
  // ...existing platform nav items
  { to: "/predictions", label: "Needs & Demand Dashboard", icon: BarChart3, end: true },
  { to: "/predictions/reminders", label: "Customer Reminders", icon: BellRing, end: false },
];
```

---

## 3. Splitting the Alembic Migration for an Existing Core Schema

If `main` already has an Alembic migration creating `dark_stores`, `customers`, `products`, `inventory`, `orders`, `order_items`, and `carts`:

1. **Do NOT run** `ddeec779e607_init_core_and_feature02_tables.py` as-is (it creates core tables too).
2. Instead, keep your team's core migration as `down_revision` and generate a **Feature 02-only revision**:
   - Ensure `backend/alembic/env.py` imports `app.predictions.models` and `app.predictions.gt_models`.
   - Run:
     ```powershell
     python -m alembic revision --autogenerate -m "add_feature02_prediction_tables"
     ```
   - Verify the generated `upgrade()` ONLY creates:
     - `purchase_predictions`
     - `reminders`
     - `reminder_preferences`
     - `inventory_forecasts`
     - `f02_synthetic_ground_truth`
     - `f02_seed_registry`
   - If two teammates created parallel heads on `main`, merge cleanly without deleting anyone's migration:
     ```powershell
     python -m alembic merge heads -m "merge_feature02_with_main"
     python -m alembic upgrade head
     ```
3. **Model Column Mapping Note**: Feature 02 assumes `customers.primary_dark_store_id`, `products.pack_size`, `products.is_seasonal`, `products.shelf_life_days`, `inventory.{on_hand, reserved, incoming, incoming_eta_hours, safety_stock, expiry_days_remaining}`, and `orders.status == 'delivered'`. If teammates' core tables use slightly different column names, adapt the attribute references in `features.py`, `reminders.py`, and `inventory_forecast.py` or add compatible columns via `op.add_column`.
