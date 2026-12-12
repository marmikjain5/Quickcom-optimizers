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

### Proposal 6: Priority Delivery & Society Gate Pickup (`feature/priority-gate-pickup`)
- **Backend module:** `backend/app/gate_pickup/` · **Dashboard panel:** bottom of `/operations` (`frontend/src/features/gate-pickup/`)
- **Feature flag:** `ENABLE_PRIORITY_GATE_PICKUP=1` (off by default; with it off nothing changes).
- **Priority delivery:** simulated fee (₹25) booked as revenue, a rolling per-store cap (10% per 60 min), and an SLA/cost-aware choice between first drop in the next batch and a dedicated rider. Riders who would break shift, break or workload limits are never used.
- **Society gate pickup:** gate-pickup parcels for one society become one short handover stop at the gate (0.5–1.5 min instead of 3–6 min per doorstep). Each parcel has a per-order verification code: seeded in simulation, CSPRNG plus hash-only in production, unique per gate, expiring, locked after 3 wrong attempts. The code stays valid if the order is moved to another rider.
- **Comparison (seeds 300–309):** baseline vs proposed (no #6) vs proposed + #6 on the same simulated day, with the evening surge, rain and Feature 04 disruptions. On the surge day, proposed + #6 is **65% faster** than the baseline, with **25% more orders on time** (relative) and **5.6% lower cost per order** (PS target PASS). Details and reproduction: [docs/feature-06/README.md](docs/feature-06/README.md).

```bash
cd backend && python scripts/run_scenarios_feature06.py --seed-start 300 --num-seeds 10   # writes docs/feature-06/*
python -m pytest tests/test_feature06_*.py -q
ENABLE_PRIORITY_GATE_PICKUP=1 python -m uvicorn app.main:app --port 8000                     # then npm run dev in frontend/
```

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

## Delivery Address Intelligence (Grok with Ollama fallback)

Address parsing uses the xAI API as its primary provider and automatically falls back to Ollama if the API key is absent or Grok cannot be reached / returns an invalid response. The API key stays on the backend and must be configured as a secret in the deployment environment; never add a real key to the frontend or commit it.

Backend environment variables (see [`backend/.env.example`](backend/.env.example)):

| Variable | Purpose | Default |
| --- | --- | --- |
| `XAI_API_KEY` | xAI API bearer key; enables Grok primary | unset |
| `GROK_MODEL` | Grok model used for parsing | `grok-4.7` |
| `GROK_BASE_URL` | xAI API base URL | `https://api.x.ai/v1` |
| `OLLAMA_URL` | Local Ollama endpoint for fallback | `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Local fallback model | `qwen2.5:1.5b` |

For local development, set these variables in the backend process environment (or load them from a local, untracked `.env` file), then start Ollama and pull `qwen2.5:1.5b` for fallback. In deployment, set `XAI_API_KEY` in the host's secret/environment settings. `GET /api/address-intelligence/status` reports provider configuration and fallback readiness; `POST /api/address-intelligence/parse` returns which provider handled the request.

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
