import { useMemo, useState } from 'react';
import type { Batch, DarkStore, Order } from '../../types';

const BATCH_COLORS = [
  '#10b981', // emerald
  '#3b82f6', // blue
  '#f59e0b', // amber
  '#a855f7', // purple
  '#ec4899', // pink
  '#14b8a6', // teal
];

interface Props {
  darkStore: DarkStore | null;
  orders: Order[];
  batches: Batch[];
  selectedBatchId: string | null;
  onSelectBatch: (id: string) => void;
}

export function ClusterMap({
  darkStore,
  orders,
  batches,
  selectedBatchId,
  onSelectBatch,
}: Props) {
  const [viewMode, setViewMode] = useState<'batched' | 'unbatched'>('batched');
  const [hoveredOrder, setHoveredOrder] = useState<Order | null>(null);

  const colorByBatchId = useMemo(() => {
    const map = new Map<string, string>();
    batches.forEach((b, idx) => {
      if (b.strategy === 'EXPRESS_SOLO') {
        map.set(b.id, '#ef4444');
      } else {
        map.set(b.id, BATCH_COLORS[idx % BATCH_COLORS.length]);
      }
    });
    return map;
  }, [batches]);

  const projection = useMemo(() => {
    const points = [
      ...(darkStore ? [{ lat: darkStore.lat, lng: darkStore.lng }] : []),
      ...orders.map((o) => ({ lat: o.address.lat, lng: o.address.lng })),
    ];
    if (points.length === 0) {
      return { project: () => ({ x: 300, y: 200 }) };
    }
    const minLat = Math.min(...points.map((p) => p.lat));
    const maxLat = Math.max(...points.map((p) => p.lat));
    const minLng = Math.min(...points.map((p) => p.lng));
    const maxLng = Math.max(...points.map((p) => p.lng));

    const padLat = Math.max((maxLat - minLat) * 0.18, 0.002);
    const padLng = Math.max((maxLng - minLng) * 0.18, 0.002);

    const w = 640;
    const h = 400;
    const latSpan = maxLat - minLat + padLat * 2;
    const lngSpan = maxLng - minLng + padLng * 2;

    return {
      project: (lat: number, lng: number) => ({
        x: ((lng - (minLng - padLng)) / lngSpan) * w,
        y: h - ((lat - (minLat - padLat)) / latSpan) * h,
      }),
    };
  }, [darkStore, orders]);

  if (!darkStore) return null;
  const storePos = projection.project(darkStore.lat, darkStore.lng);

  return (
    <div className="panel map-panel">
      <div className="panel-header">
        <div>
          <h2>Cluster &amp; Route Map</h2>
          <p className="panel-sub">{darkStore.name}</p>
        </div>
        <div className="segmented-toggle">
          <button
            className={viewMode === 'unbatched' ? 'active' : ''}
            onClick={() => setViewMode('unbatched')}
          >
            Unbatched (Solo)
          </button>
          <button
            className={viewMode === 'batched' ? 'active' : ''}
            onClick={() => setViewMode('batched')}
          >
            Batched (Optimized)
          </button>
        </div>
      </div>

      <div className="map-container">
        <svg viewBox="0 0 640 400" className="cluster-svg">
          {/* Subtle coordinate grid */}
          <defs>
            <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
              <path
                d="M 40 0 L 0 0 0 40"
                fill="none"
                stroke="rgba(148,163,184,0.12)"
                strokeWidth="1"
              />
            </pattern>
          </defs>
          <rect width="640" height="400" fill="url(#grid)" />

          {/* Routes */}
          {viewMode === 'unbatched'
            ? orders.map((order) => {
                const pos = projection.project(order.address.lat, order.address.lng);
                return (
                  <line
                    key={`solo-${order.id}`}
                    x1={storePos.x}
                    y1={storePos.y}
                    x2={pos.x}
                    y2={pos.y}
                    stroke="#64748b"
                    strokeWidth="1.75"
                    strokeDasharray="5 5"
                    opacity="0.7"
                  />
                );
              })
            : batches.map((batch) => {
                const color = colorByBatchId.get(batch.id) ?? '#3b82f6';
                const isSelected = selectedBatchId === batch.id;
                const stopPoints = batch.stops.map((s) => projection.project(s.lat, s.lng));
                const pathPoints = [storePos, ...stopPoints, storePos]
                  .map((p) => `${p.x},${p.y}`)
                  .join(' ');
                return (
                  <polyline
                    key={`route-${batch.id}`}
                    points={pathPoints}
                    fill="none"
                    stroke={color}
                    strokeWidth={isSelected ? 3.5 : 2.2}
                    strokeLinejoin="round"
                    strokeDasharray={batch.strategy === 'EXPRESS_SOLO' ? '6 4' : undefined}
                    opacity={selectedBatchId && !isSelected ? 0.25 : 0.9}
                    style={{ cursor: 'pointer' }}
                    onClick={() => onSelectBatch(batch.id)}
                  />
                );
              })}

          {/* Order pins */}
          {orders.map((order) => {
            const pos = projection.project(order.address.lat, order.address.lng);
            const batchColor = order.batchId
              ? colorByBatchId.get(order.batchId) ?? '#3b82f6'
              : '#94a3b8';
            const isPriority = order.deliveryOption === 'PRIORITY';
            const isSelected = order.batchId && order.batchId === selectedBatchId;

            return (
              <g
                key={order.id}
                transform={`translate(${pos.x}, ${pos.y})`}
                onMouseEnter={() => setHoveredOrder(order)}
                onMouseLeave={() => setHoveredOrder(null)}
                onClick={() => order.batchId && onSelectBatch(order.batchId)}
                style={{ cursor: order.batchId ? 'pointer' : 'default' }}
              >
                {isSelected && (
                  <circle r="13" fill="none" stroke={batchColor} strokeWidth="2" opacity="0.55" />
                )}
                <circle
                  r={isPriority ? 8 : 6.5}
                  fill={viewMode === 'unbatched' ? '#475569' : batchColor}
                  stroke="#0f172a"
                  strokeWidth="2"
                />
                {order.deliveryOption === 'GATE_PICKUP' && (
                  <circle r="2.2" fill="#ffffff" />
                )}
              </g>
            );
          })}

          {/* Dark Store hub */}
          <g transform={`translate(${storePos.x}, ${storePos.y})`}>
            <circle r="18" fill="rgba(59, 130, 246, 0.2)" />
            <rect
              x="-10"
              y="-10"
              width="20"
              height="20"
              rx="5"
              fill="#2563eb"
              stroke="#e2e8f0"
              strokeWidth="2"
            />
            <text
              y="26"
              textAnchor="middle"
              fill="#e2e8f0"
              fontSize="11"
              fontWeight="600"
            >
              DARK STORE
            </text>
          </g>
        </svg>

        {hoveredOrder && (
          <div className="map-tooltip">
            <strong>
              {hoveredOrder.id} · {hoveredOrder.customerName}
            </strong>
            <div>{hoveredOrder.address.society ?? hoveredOrder.address.raw}</div>
            <div className="tooltip-meta">
              <span>{hoveredOrder.deliveryOption}</span>
              <span>{hoveredOrder.totalWeightKg} kg</span>
              {hoveredOrder.gatePickupCode && (
                <span>Gate Code: {hoveredOrder.gatePickupCode}</span>
              )}
            </div>
          </div>
        )}
      </div>

      <div className="map-legend">
        <span>
          <i className="dot" style={{ background: '#10b981' }} /> Same Society / Cluster Batch
        </span>
        <span>
          <i className="dot" style={{ background: '#ef4444' }} /> Express Solo (Priority)
        </span>
        <span>
          <i className="dot dot-gate" /> Gate Pickup Stop
        </span>
        <span>
          <i className="dot" style={{ background: '#94a3b8' }} /> Pending Order
        </span>
      </div>
    </div>
  );
}
