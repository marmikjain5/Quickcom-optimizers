# Feature 04: Automatically Handling Delivery Problems — Repository Recon & Integration Plan

## 1. Existing Platform Architecture
- **Workspace**: `c:\Users\ACER\CodeRed\Quickcom-optimizers` (branch `feature/samarth`)
- **Backend Shell**:
  - Entry point: `backend/app/main.py` (FastAPI `0.2.0`, CORS middleware, `/health`, mounts `predictions_router` at `/api`).
  - Config & DB: `backend/app/core/config.py` (`Settings`, SQLite default `backend/hyperspeed.db`), `backend/app/core/database.py` (`Base`, `engine`, `SessionLocal`, `get_db`, SQLite `PRAGMA foreign_keys=ON`).
  - Core models (`backend/app/models/core.py`):
    - `DarkStore` (`dark_stores`): `id`, `code`, `name`, `city`, `area`, `latitude`, `longitude`, `is_active`, `created_at`
    - `Customer` (`customers`): `id`, `name`, `phone`, `email`, `primary_dark_store_id`, `segment_tag`, `created_at` (no `lat`/`lon` columns on `customers`; Feature 04 will store deterministic customer coordinates in a `f04_customer_locations` / delivery table without altering `customers`).
    - `Order` (`orders`): `id`, `customer_id`, `dark_store_id`, `status`, `ordered_at`, `delivered_at`, `total_amount_inr`
    - Plus `Product`, `Inventory`, `OrderItem`, `Cart`, `CartItem`.
  - Migrations: Alembic (`backend/alembic/env.py`) currently at single head `ddeec779e607` (`init_core_and_feature02_tables`).
- **Existing Feature 02 Reuse**:
  - `backend/app/sim_world.py`: `generate_causal_sim_day_orders(db, seed, scenario, as_of_date, history_days)` produces deterministic `SimOrder` baskets from the 3,600 seeded customers across the 5 dark stores.
  - `backend/app/predictions/simulator.py`: Defines `SLA_MINUTES = 10.0`, `BASE_RIDERS_PER_STORE = 14`, `DISRUPTION_RIDERS_PER_STORE = 10`, `BASE_DELIVERY_COST_INR = 20.0`, `COST_PER_KM_INR = 5.0`. Feature 04 reuses the exact same `sim_world` order stream, 5 dark stores, and shared cost constants (`₹20` base + `₹5/km`) while adding Feature 04 handover/escalation cost terms identically across all Feature 04 modes.
- **Collision Check (Rider / Delivery / Incident / Road models)**:
  - Verified no `Rider`, `Delivery`, `Incident`, `RoadNode`, `RoadSegment`, `Handover`, or `RecoveryDecision` models or `/api/deliveries`, `/api/riders`, `/api/incidents`, `/ws/operations` routes exist anywhere in the repo.
  - Only Feature 02 (`app/predictions/`) exists; Features 01, 03, 05, 06 are not present.
- **Frontend Shell**:
  - React `18.3.1` + Vite `6.0.5` + TypeScript `5.7.2` + Tailwind v4 + Recharts `2.15.0` + `lucide-react` + `react-router-dom` v7.
  - Navigation registered in `frontend/src/components/Layout.tsx`, routes in `frontend/src/App.tsx`, typed fetch wrapper in `frontend/src/api/client.ts`.
  - Proxy in `frontend/vite.config.ts` forwards `/api` and `/health` to `http://127.0.0.1:8000` (needs `/ws` with `ws: true` added for WebSocket `/ws/operations`).
  - Needs `leaflet` + `react-leaflet@^4.2.1` + `@types/leaflet` installed for the offline-capable operations map.
- **Test & Run Setup**:
  - `pytest` (`python -m pytest -v` from `backend/`), 14 existing Feature 02 tests passing.
  - Python packages installed: `networkx 3.6.1`, `scipy`, `numpy`, `pandas`, `sqlalchemy`, `alembic`, `fastapi`, `uvicorn`, `websockets`.

## 2. Feature 04 Integration Plan
- **Namespace**:
  - Backend module: `backend/app/delivery/` (`config.py`, `models.py`, `roadnet.py`, `traffic.py`, `fleet.py`, `eta.py`, `monitor.py`, `detection.py`, `recovery.py`, `handover.py`, `sim.py`, `scenarios.py`, `schemas.py`, `router.py`, `ws.py`).
  - Database tables (prefixed `f04_` to avoid colliding with any future teammates' tables, chained via a single new Alembic revision on `ddeec779e607`):
    - `f04_road_nodes`, `f04_road_segments`, `f04_customer_locations`, `f04_riders`, `f04_deliveries`, `f04_delivery_incidents`, `f04_incident_affected_orders`, `f04_recovery_decisions`, `f04_reassignment_history`, `f04_handover_events`.
  - Scripts & tests: `backend/scripts/seed_feature04.py`, `backend/scripts/run_scenarios_feature04.py`, `backend/tests/test_feature04_*.py`.
  - Frontend: `frontend/src/features/delivery/` (`types.ts`, `api.ts`, `components/`, `pages/OperationsDashboardPage.tsx`) mounted at `/operations`.
- **Minimal Shared File Edits**:
  1. `backend/app/main.py` — include `delivery_router` (and WebSocket `/ws/operations`).
  2. `backend/alembic/env.py` — import `app.delivery.models` for Alembic metadata discovery.
  3. `backend/requirements.txt` — add `networkx>=3.2`.
  4. `frontend/package.json` — add `leaflet`, `react-leaflet@^4.2.1`, `@types/leaflet`.
  5. `frontend/vite.config.ts` — add `/ws` WebSocket proxy (`ws: true`).
  6. `frontend/src/App.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/pages/HomePage.tsx` — register `/operations` route & nav link and mark Feature 04 active.
