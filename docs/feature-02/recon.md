# Feature 02: Predicting Customer Needs — Repository Recon & Integration Plan

## 1. Current Repository State
- **Workspace**: `c:\Users\ACER\CodeRed\Quickcom-optimizers`
- **Git Branch**: `feature/samarth` (HEAD `8312904 Initial commit`)
- **Existing Files**:
  - `.gitignore` (Node/JS/Vite/env standard ignores; Python/DB artifacts should be noted or kept clean)
  - `README.md` (`# Quickcom-optimizers`)
- **Finding**: No backend, frontend, database schema, migration setup, or seed scripts exist yet in the repository. Teammates working on Features 01, 03, 04, 05, and 06 have not committed code to this branch yet.

## 2. Available Local Runtimes & Packages
- **Python**: `3.14.0` (`C:\Python314\python.exe`, default) and `3.13` (`C:\Program Files\Python313\python.exe`)
  - Preinstalled in Python 3.14: `fastapi 0.123.7`, `uvicorn 0.38.0`, `pydantic 2.12.5`, `pydantic-settings 2.15.0`, `pandas 2.3.3`, `numpy 2.3.5`, `scipy 1.16.3`, `scikit-learn 1.7.2`, `xgboost 3.2.0`, `pytest 9.0.2`, `httpx 0.28.1`, `aiosqlite 0.22.1`.
  - To install (in `.venv` or project env): `sqlalchemy`, `alembic` (and `pytest-asyncio` if needed; sync SQLAlchemy + FastAPI works cleanly without async ORM complexity).
- **Node.js**: `v24.11.1`, `npm 11.6.2` (no `pnpm` or `uv`).

## 3. Target Architecture & Stack Choices
Because the repo is a clean starter, we establish a minimal, idiomatic, single-stack platform designed so teammates can easily add Features 01, 03, 04, 05, and 06 without structural conflicts:

- **Backend**: Python 3.14 + **FastAPI** + **Pydantic v2** + **SQLAlchemy 2.0** + **Alembic**
  - Entry point: `backend/app/main.py`
  - Config & env handling: `backend/app/core/config.py` (`pydantic-settings`, defaults to SQLite `backend/hyperspeed.db` via `DATABASE_URL`, easily swappable to Postgres).
  - Database session & Base: `backend/app/core/database.py`
  - Router layout: core health/meta routes in `backend/app/api/`, Feature 02 routes isolated in `backend/app/predictions/router.py` mounted under `/api/...`.
- **Database & Existing/Shared Models** (`backend/app/models/core.py`):
  Since no core tables exist yet, we define clean, standard core quick-commerce models that any feature can reuse:
  - `dark_stores` (`DarkStore`): `id`, `name`, `code`, `city`, `area`, `latitude`, `longitude`, `is_active`, `created_at`
  - `customers` (`Customer`): `id`, `name`, `phone`, `email`, `primary_dark_store_id` (FK -> `dark_stores.id`), `archetype_label` (display/segment tag optional, nullable — never leaks ground truth), `created_at`
  - `products` (`Product`): `id`, `sku`, `name`, `category`, `unit`, `pack_size`, `price_inr`, `image_url`, `is_seasonal`, `shelf_life_days`, `created_at`
  - `inventory` (`Inventory`): `id`, `dark_store_id` (FK), `product_id` (FK), `on_hand`, `reserved`, `incoming`, `incoming_eta`, `safety_stock`, `expiry_days_remaining`, `updated_at`, `UNIQUE(dark_store_id, product_id)`
  - `orders` (`Order`): `id`, `customer_id` (FK), `dark_store_id` (FK), `status` (`delivered` / `cancelled` / `pending`), `ordered_at`, `delivered_at`, `total_amount_inr`
  - `order_items` (`OrderItem`): `id`, `order_id` (FK), `product_id` (FK), `quantity`, `unit_price_inr`
  - `carts` (`Cart`) & `cart_items` (`CartItem`): minimal persistent cart model (`id`, `customer_id`, `dark_store_id`, `status`, `created_at`, `updated_at`; `cart_items`: `id`, `cart_id`, `product_id`, `quantity`, `source`, `added_at`). Adding predicted items inserts into `cart_items` only when `confirmed: true` — it **never** creates an `Order` or charges the customer.
- **Feature 02 Tables** (`backend/app/predictions/models.py`):
  No `reminders`, `forecasts`, or `predictions` tables exist in the repo yet, so we use the clean spec names (and `f02_` prefix for Feature-02-only synthetic ground truth):
  - `purchase_predictions` (latest prediction per `(customer_id, product_id)` with `UNIQUE(customer_id, product_id)` and full upsert idempotency)
  - `reminders`
  - `reminder_preferences`
  - `inventory_forecasts`
  - `f02_synthetic_ground_truth` (isolated evaluation-only table; prediction engine never imports or queries it)
- **Migrations**: Alembic in `backend/alembic/` with initial migration creating core + Feature 02 tables cleanly on a fresh DB.
- **Seed Pipeline**: `backend/scripts/seed_feature02.py` (supports `--seed 42 --days 120 --reset`, where `--reset` removes only Feature 02 data + Feature 02 seeded records tagged or tracked safely without touching unrelated future data).
- **Frontend**: **React 18 + Vite + TypeScript + Tailwind CSS + Recharts + Lucide React** in `frontend/`:
  - Routing: `react-router-dom` with `/` (Platform Overview / feature launcher), `/predictions` (Operations & Analytics Dashboard), `/predictions/reminders` (Customer Reminders & Cart Preview) — all Feature 02 pages under `frontend/src/features/predictions/` and nav items cleanly registered in `frontend/src/components/Layout.tsx`.
  - API client pattern: typed Axios/fetch wrapper in `frontend/src/api/client.ts` and Feature 02 queries in `frontend/src/features/predictions/api.ts`.
  - Chart library: **Recharts** (pure React, responsive, clean tooltips, no external paid APIs).
- **Tests**: `pytest` in `backend/tests/` (unit tests + API contract tests + anti-leakage tests + rolling-origin evaluation verification).
- **How the App is Started**:
  - Backend: `uvicorn app.main:app --reload --port 8000` (from `backend/`)
  - Frontend: `npm run dev -- --port 5173` (from `frontend/`, proxying `/api` to `http://127.0.0.1:8000`)

## 4. Integration & Collision-Avoidance Plan
- **Shared files to create once and keep minimal**:
  - `backend/app/main.py` (FastAPI app + router registration)
  - `backend/app/core/config.py`, `backend/app/core/database.py`
  - `backend/app/models/core.py` (shared core quick-commerce tables)
  - `backend/alembic/` (single migration chain)
  - `frontend/src/App.tsx`, `frontend/src/components/Layout.tsx` (nav registration)
- **Feature 02 isolated files**:
  - `backend/app/predictions/` (`models.py`, `schemas.py`, `features.py`, `baseline.py`, `confidence.py`, `seasonality.py`, `lapse.py`, `ml_model.py`, `reminders.py`, `inventory_forecast.py`, `service.py`, `router.py`)
  - `backend/scripts/seed_feature02.py`, `backend/scripts/evaluate_feature02.py`
  - `backend/tests/test_feature02_*.py`
  - `frontend/src/features/predictions/` (components, hooks, types, API client, pages)
  - `docs/feature-02/` (`recon.md`, `evaluation.md`, `evaluation.json`, `review.md`, `README.md`)

## 5. Assumptions
1. **Greenfield Repository**: Because only `.gitignore` and `README.md` exist on `feature/samarth`, scaffolding the base FastAPI + React/Vite app and shared core models (`dark_stores`, `customers`, `products`, `inventory`, `orders`, `order_items`, `carts`) is necessary so Feature 02 runs end to end. Other teammates' features (01, 03, 04, 05, 06) are NOT implemented; only clean extension points are left for them.
2. **Database**: SQLite (`hyperspeed.db`) is used by default for zero-config local/hackathon execution, via SQLAlchemy 2.0 + Alembic with PostgreSQL-compatible types/constraints so switching `DATABASE_URL` works seamlessly.
3. **Authentication / User Context**: No auth system exists yet; customer-facing reminder views and APIs accept `customer_id` directly (with a customer switcher in the UI), ready to hook into any future JWT/session dependency.
4. **ML Challenger**: `lightgbm` is not installed in the local Python environment, whereas `scikit-learn 1.7.2` (`HistGradientBoostingClassifier` / `HistGradientBoostingRegressor`) and `xgboost 3.2.0` are installed. Per Phase 3.5 ("Use LightGBM (or scikit-learn gradient boosting if LightGBM is unavailable)"), we use scikit-learn's `HistGradientBoostingClassifier` as the ML challenger.
5. **Currency & Context**: All prices are in INR (`₹`), with realistic Indian quick-commerce SKUs (Amul Taaza Milk, Mother Dairy Curd, Country Eggs, Harvest Gold Bread, Aashirvaad Atta, Fortune Sunflower Oil, Surf Excel, Lay's, Thums Up, Kwality Wall's Ice Cream, etc.) across Bengaluru/Mumbai/Delhi-NCR style dark stores.
6. **Product Images**: Generated/served locally as crisp SVG data-URI or static category/product SVG assets under `frontend/public/images/products/` or backend static assets so zero external network calls are required.
