# QuickCom Optimizers

HyperSpeed Quick Commerce optimization platform.

## Implemented on `feature/vivek`

### Proposal 1: Combining Nearby Orders (Order Batching Engine)
- **Isolated backend module:** `backend/src/features/order-batching/`
- **Isolated frontend module:** `frontend/src/features/order-batching/`
- **Two-phase batching engine:**
  1. `PRIORITY` orders bypass batching and dispatch as `EXPRESS_SOLO`.
  2. **Same Society clustering** via normalized `StructuredAddress.society`.
  3. **Spatial Haversine radius clustering** fallback for independent houses / singletons.
- **Constraints:** Max orders/batch, max weight (kg), max detour ratio, SLA wait guard.
- **Route optimization:** Nearest-neighbor sequencing with intra-society `gate → block → floor` tie-breaking.
- **Gate Pickup collapse:** Multiple `GATE_PICKUP` orders in the same society merge into one `SOCIETY_GATE` stop.

## Integration Hooks for Proposals 2–6

- **Proposal 2 (Predicting Customer Needs):** `Order.source` (`LIVE | PREDICTED_REORDER`) + `ORDER_CREATED` / `BATCH_CREATED` events.
- **Proposal 3 (Product Photos Before Delivery):** `OrderItem.photoEvidence?`, `BatchStop.handoffStatus`, and `batchingService.registerDispatchGuard(...)`.
- **Proposal 4 (Delivery Problems):** `AT_RISK` / `DISRUPTED` batch statuses + `POST /api/v1/batching/batches/:id/reassign` & `/split`.
- **Proposal 5 (Easier Rider Addresses):** Canonical `StructuredAddress` (`society`, `block`, `floor`, `flat`, `landmark`, `lat`, `lng`).
- **Proposal 6 (Priority & Gate Pickup):** `Order.deliveryOption` (`STANDARD | PRIORITY | GATE_PICKUP`) & `gatePickupCode`.

## Quick Start

```powershell
# Install workspace dependencies
npm install

# Run unit tests
npm test

# Terminal 1: Start Express API (http://localhost:4000)
npm run dev:backend

# Terminal 2: Start React + Vite dashboard (http://localhost:5173)
npm run dev:frontend

# Production build & typecheck
npm run build
```

## Key API Endpoints (`/api/v1`)
- `GET /health`
- `GET /dark-stores`
- `GET /orders` · `POST /orders`
- `GET /riders`
- `GET /batching/config` · `PUT /batching/config`
- `POST /batching/run` (`{ dryRun?: boolean }`)
- `GET /batching/batches`
- `POST /batching/batches/:id/assign`
- `POST /batching/batches/:id/reassign`
- `POST /batching/batches/:id/split`
- `PATCH /batching/batches/:id/status`
- `GET /batching/metrics`
- `POST /demo/reset`
