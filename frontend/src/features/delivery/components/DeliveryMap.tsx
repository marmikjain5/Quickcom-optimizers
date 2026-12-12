import React, { useEffect, useState } from "react";
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer, useMap } from "react-leaflet";
import { Layers } from "lucide-react";
import type { ActiveDelivery, CandidateScore, NetworkData, Rider } from "../types";

interface DeliveryMapProps {
  network: NetworkData | null;
  riders: Rider[];
  deliveries: ActiveDelivery[];
  selectedStoreId: number | null;
  selectedOrderId: number | null;
  candidates?: CandidateScore[];
  onSelectOrder: (orderId: number) => void;
}

const SEGMENT_COLORS: Record<string, { color: string; weight: number; dashArray?: string }> = {
  normal: { color: "#cbd5e1", weight: 1.5 },
  moderate: { color: "#facc15", weight: 2.5 },
  heavy: { color: "#f97316", weight: 3.5 },
  severe: { color: "#ef4444", weight: 4.5 },
  restricted: { color: "#dc2626", weight: 3.5, dashArray: "6 4" },
  construction: { color: "#d97706", weight: 3.5, dashArray: "4 4" },
  blocked: { color: "#111827", weight: 4.5, dashArray: "5 5" },
};

const RIDER_COLORS: Record<string, string> = {
  available: "#10b981",
  assigned: "#3b82f6",
  en_route: "#2563eb",
  delivering: "#0284c7",
  completing_existing: "#6366f1",
  on_break: "#f59e0b",
  unavailable: "#ef4444",
  offline: "#94a3b8",
};

const MapCenterUpdater: React.FC<{ center: [number, number] }> = ({ center }) => {
  const map = useMap();
  useEffect(() => {
    map.setView(center, 14, { animate: true });
  }, [center, map]);
  return null;
};

export const DeliveryMap: React.FC<DeliveryMapProps> = ({
  network,
  riders,
  deliveries,
  selectedStoreId,
  selectedOrderId,
  candidates = [],
  onSelectOrder,
}) => {
  const [showOsmTiles, setShowOsmTiles] = useState(false);

  if (!network || network.stores.length === 0) {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">
        Road network loading or empty. Seed Feature 04 to inspect live city-zone geometry.
      </div>
    );
  }

  const activeStore =
    network.stores.find((s) => s.id === selectedStoreId) || network.stores[0];
  const center: [number, number] = [activeStore.lat, activeStore.lon];
  const candidateIds = new Set(
    candidates.filter((c) => c.eligible).map((c) => c.rider_id)
  );

  // Filter map entities cleanly to the focused city zone (or BLR shared zones) for clarity & speed
  const visibleStoreIds = new Set(
    network.stores
      .filter((s) => s.city === activeStore.city || s.id === activeStore.id)
      .map((s) => s.id)
  );
  const visibleNodeIds = new Set(
    network.nodes
      .filter((n) => n.dark_store_id !== null && visibleStoreIds.has(n.dark_store_id))
      .map((n) => n.node_id)
  );
  const visibleSegments = network.segments.filter(
    (s) => visibleNodeIds.has(s.from_node) || visibleNodeIds.has(s.to_node)
  );

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-slate-50">
        <div>
          <h3 className="font-semibold text-slate-900 text-sm">
            Live Delivery Road Network ({activeStore.code} · {activeStore.city})
          </h3>
          <p className="text-xs text-slate-500">
            Offline city-zone graph (Traffic v{network.traffic_version}) ·{" "}
            {visibleSegments.length} segments · Click any route or marker
          </p>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <label className="inline-flex items-center gap-1.5 cursor-pointer text-slate-700 font-medium">
            <input
              type="checkbox"
              checked={showOsmTiles}
              onChange={(e) => setShowOsmTiles(e.target.checked)}
              className="rounded border-slate-300 text-indigo-600"
            />
            <Layers className="w-3.5 h-3.5 text-slate-500" />
            Optional OSM Tiles
          </label>
          <span className="inline-flex items-center gap-1 text-emerald-700">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 inline-block" /> Free
          </span>
          <span className="inline-flex items-center gap-1 text-blue-700">
            <span className="w-2.5 h-2.5 rounded-full bg-blue-600 inline-block" /> En Route
          </span>
          <span className="inline-flex items-center gap-1 text-red-700">
            <span className="w-2.5 h-2.5 rounded-full bg-red-600 inline-block" /> Disrupted/Risk
          </span>
          <span className="inline-flex items-center gap-1 text-amber-700">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" /> Candidate
          </span>
        </div>
      </div>

      <div className="h-[420px] w-full relative bg-slate-100">
        <MapContainer
          center={center}
          zoom={14}
          scrollWheelZoom={true}
          className="h-full w-full"
          style={{ background: "#f8fafc" }}
        >
          <MapCenterUpdater center={center} />
          {showOsmTiles && (
            <TileLayer
              attribution="&copy; OpenStreetMap contributors"
              url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
            />
          )}

          {/* Road network segments with traffic status color */}
          {visibleSegments.map((seg) => {
            const style = SEGMENT_COLORS[seg.road_status] || SEGMENT_COLORS.normal;
            return (
              <Polyline
                key={`seg-${seg.segment_id}`}
                positions={[
                  [seg.from_lat, seg.from_lon],
                  [seg.to_lat, seg.to_lon],
                ]}
                pathOptions={{
                  color: style.color,
                  weight: style.weight,
                  dashArray: style.dashArray,
                  opacity: seg.road_status === "normal" ? 0.6 : 0.92,
                }}
              >
                <Popup>
                  <div className="text-xs space-y-0.5">
                    <div className="font-semibold">Segment #{seg.segment_id}</div>
                    <div>Type: {seg.road_type} · {seg.length_m}m</div>
                    <div>Status: {seg.road_status} ({seg.traffic_multiplier}x)</div>
                  </div>
                </Popup>
              </Polyline>
            );
          })}

          {/* Active delivery routes */}
          {deliveries
            .filter((d) => visibleStoreIds.has(d.dark_store_id) && d.route_coords.length >= 2)
            .map((d) => {
              const isSelected = d.order_id === selectedOrderId;
              const routeColor = d.is_at_risk ? "#ef4444" : isSelected ? "#4f46e5" : "#0ea5e9";
              return (
                <Polyline
                  key={`route-${d.delivery_id}`}
                  positions={d.route_coords as [number, number][]}
                  pathOptions={{
                    color: routeColor,
                    weight: isSelected ? 5 : 3,
                    opacity: 0.9,
                  }}
                  eventHandlers={{
                    click: () => onSelectOrder(d.order_id),
                  }}
                />
              );
            })}

          {/* Dark stores */}
          {network.stores
            .filter((s) => visibleStoreIds.has(s.id))
            .map((st) => (
              <CircleMarker
                key={`store-${st.id}`}
                center={[st.lat, st.lon]}
                radius={9}
                pathOptions={{
                  color: "#312e81",
                  fillColor: "#4f46e5",
                  fillOpacity: 0.95,
                  weight: 2,
                }}
              >
                <Popup>
                  <div className="text-xs">
                    <div className="font-bold">{st.name} ({st.code})</div>
                    <div>{st.city} · Dark Store Hub</div>
                  </div>
                </Popup>
              </CircleMarker>
            ))}

          {/* Active delivery customer pins */}
          {deliveries
            .filter(
              (d) =>
                visibleStoreIds.has(d.dark_store_id) &&
                d.customer_lat !== null &&
                d.customer_lon !== null
            )
            .map((d) => (
              <CircleMarker
                key={`cust-${d.order_id}`}
                center={[d.customer_lat!, d.customer_lon!]}
                radius={d.is_at_risk ? 7 : 5}
                pathOptions={{
                  color: d.is_at_risk ? "#991b1b" : "#065f46",
                  fillColor: d.is_at_risk ? "#f87171" : "#34d399",
                  fillOpacity: 0.9,
                  weight: 2,
                }}
                eventHandlers={{
                  click: () => onSelectOrder(d.order_id),
                }}
              >
                <Popup>
                  <div className="text-xs space-y-0.5">
                    <div className="font-bold">Order #{d.order_id} ({d.delivery_status})</div>
                    <div>Customer: {d.customer_name || `#${d.customer_id}`}</div>
                    <div>Custody: {d.custody_rider_name || "Unassigned"}</div>
                    <div>At Risk: {d.is_at_risk ? "YES" : "No"}</div>
                  </div>
                </Popup>
              </CircleMarker>
            ))}

          {/* Riders */}
          {riders
            .filter((r) => visibleStoreIds.has(r.home_store_id))
            .map((r) => {
              const isCand = candidateIds.has(r.rider_id);
              const fill =
                r.operational_status !== "ok"
                  ? "#dc2626"
                  : isCand
                  ? "#f59e0b"
                  : RIDER_COLORS[r.availability_status] || "#64748b";
              return (
                <CircleMarker
                  key={`rider-${r.rider_id}`}
                  center={[r.current_lat, r.current_lon]}
                  radius={isCand ? 8 : 6}
                  pathOptions={{
                    color: isCand ? "#78350f" : "#0f172a",
                    fillColor: fill,
                    fillOpacity: 0.95,
                    weight: isCand ? 3 : 1.5,
                  }}
                >
                  <Popup>
                    <div className="text-xs space-y-0.5">
                      <div className="font-bold">{r.name}</div>
                      <div>
                        Status: {r.availability_status} / {r.operational_status}
                      </div>
                      <div>
                        Active orders: {r.active_order_count}/{r.max_active_orders}
                      </div>
                      <div>Workload: {r.workload_minutes.toFixed(1)} min</div>
                    </div>
                  </Popup>
                </CircleMarker>
              );
            })}
        </MapContainer>
      </div>
    </div>
  );
};
