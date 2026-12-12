# Feature 04 Integration Guide (`backend/app/delivery/`, `frontend/src/features/delivery/`)

This guide explains how **Feature 04: Automatically Handling Delivery Problems** plugs into the shared **HyperSpeed Quick Commerce** application shell alongside Feature 02 without colliding with teammates' modules.

## 1. Shared App Shell Files Modified (Minimal Edits Only)

| Shared File | Exact Integration Change |
|---|---|
| `backend/app/main.py` | Imported `delivery_router` (`from app.delivery.router import router as delivery_router`) and called `app.include_router(delivery_router)`. Updated FastAPI `version="0.4.0"`. |
| `backend/alembic/env.py` | Imported `app.delivery.models` (`# noqa: F401`) so Alembic discovers all `f04_*` tables. |
| `backend/requirements.txt` | Added `networkx>=3.2`. |
| `frontend/package.json` & `package-lock.json` | Installed `leaflet@^1.9.4`, `react-leaflet@^4.2.1`, `@types/leaflet@^1.9.14` (compatible with React 18.3). |
| `frontend/vite.config.ts` | Added `/ws` WebSocket proxy (`target: "ws://127.0.0.1:8000", ws: true`) for dev and preview servers. |
| `frontend/src/index.css` | Added `@import "leaflet/dist/leaflet.css";`. |
| `frontend/src/App.tsx` | Mounted `<Route path="operations" element={<OperationsDashboardPage />} />`. |
| `frontend/src/components/Layout.tsx` | Added the `"Delivery Recovery"` nav item linking to `/operations`. |
| `frontend/src/pages/HomePage.tsx` | Marked Feature 04 live and added a launch link to `/operations`. |

## 2. Database & Alembic Revision Chain

- Current Alembic chain (single linear head, zero merges needed):
  - `ddeec779e607` (`init_core_and_feature02_tables`) -> `a7f4cac0ee20` (`add_feature04_delivery_tables`)
- All Feature 04 tables are strictly prefixed with `f04_` (`f04_road_nodes`, `f04_road_segments`, `f04_customer_locations`, `f04_riders`, `f04_deliveries`, `f04_delivery_incidents`, `f04_incident_affected_orders`, `f04_recovery_decisions`, `f04_reassignment_history`, `f04_handover_events`, `f04_eta_logs`).
- **Core tables untouched**: `dark_stores`, `customers`, `products`, `inventory`, `orders`, `order_items`, `carts` were never altered or dropped. Customer geographic coordinates live in `f04_customer_locations` with a FK to `customers.id`.
- **Conflict mitigation with teammates**: If another branch creates its own `riders` or `deliveries` tables without the `f04_` prefix, Feature 04's `f04_*` namespace guarantees zero SQL table name collisions. Simply update `alembic` `down_revision` via `alembic merge heads` if a teammate pushes a parallel revision off `ddeec779e607`.

## 3. Shared World Alignment Between Features 02 & 04

- Feature 04 directly reuses `app.sim_world.generate_causal_sim_day_orders`, ensuring both features operate on the identical 5 dark stores, 3,600 real customers, and daily order stream (`~1,850` normal orders/day, `~3,100+` demand-surge orders/day).
- Cost & SLA alignment: `sla_minutes = 10.0`, `pick_pack_minutes = 1.4`, `base_delivery_cost_inr = 20.0`, and `cost_per_km_inr = 5.0` match `app.predictions.simulator`. Feature 04 adds road-network speeds (`max 25 km/h`), physical street segments (`175 m` grid spacing, `1,200` nodes across the 5 dark-store zones), rider shift/break safety limits, and handover/rescue operations costs.
