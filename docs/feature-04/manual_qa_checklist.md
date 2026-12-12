# Feature 04 Manual Browser QA Checklist

Because headless Chrome DevTools (`DevToolsActivePort`) and Playwright were not installed in this environment, live browser screenshots could not be captured automatically. All API routes, Vite proxying (`/api`, `/ws`), live simulation progression, and React TypeScript builds were verified automatically; follow this quick checklist to visually confirm the UI in Chrome:

1. **Start servers (2 terminals)**:
   - Terminal 1: `cd backend; uvicorn app.main:app --host 127.0.0.1 --port 8000`
   - Terminal 2: `cd frontend; npm run dev`
2. **Open `http://127.0.0.1:5173/`**:
   - Confirm Feature 02 and Feature 04 cards both show `Live`, and nav bar displays `Platform Home`, `Needs & Demand Dashboard`, `Customer Reminders`, and `Delivery Recovery`.
   - Visit `/predictions` and `/predictions/reminders` to verify Feature 02 views load with zero errors.
3. **Open `http://127.0.0.1:5173/operations`**:
   - **Map**: Confirm the offline Leaflet city-zone street grid renders (colored routes, blue/green riders, dark store pin) even with `Optional OSM Tiles` unchecked. Toggle `Optional OSM Tiles` on/off to verify tile overlay.
   - **WebSocket badge**: Confirm header displays `Live WS Connected` (green) or falls back cleanly to `Polling Fallback`.
   - **Store filter & At-Risk toggle**: Switch between Dark Stores (`BLR-KOR`, `BLR-IND`, `MUM-BAN`, etc.) and verify active deliveries, rider markers, and map viewport pan to the selected city zone.
   - **Evaluate & Handover**: Select an active order row, click **Evaluate**, inspect ranked candidates + score components + reason text, then click **Execute Handover** and verify `Reassignments` count and custody rider update immediately.
   - **Manual Disruption Injection & Live Sim**: Click **Start Live** (or **Vehicle Breakdown** / **Heavy Traffic Jam**) and confirm incidents populate in the Disruptions table and terminal timeline shows `ORDER PACKED -> RIDER A ASSIGNED -> DISRUPTION -> HANDOVER -> ORDER DELIVERED`.
   - **Scenario Comparison**: Click **Run Comparison** and verify the Recharts grouped bars (`On-Time Rate %`, `Avg Delivery Time`) and PS scorecard table update from the backend.
   - **DevTools Check**: Open F12 -> Console & Network tabs and verify zero uncaught errors and zero failed requests.
