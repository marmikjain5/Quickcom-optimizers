import { useEffect, useMemo, useState } from 'react';
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, Tooltip, useMap } from 'react-leaflet';
import L from 'leaflet';
import type { Batch, DarkStore, Order } from '../../types';

const BATCH_COLORS = ['#222026', '#FC3708', '#5A5A62', '#8B8D92', '#111827', '#E02F05'];
interface Props { darkStore: DarkStore | null; orders: Order[]; batches: Batch[]; selectedBatchId: string | null; onSelectBatch: (id: string) => void }

function FitNetwork({ darkStore, orders }: { darkStore: DarkStore; orders: Order[] }) {
  const map = useMap();
  useEffect(() => {
    const points: L.LatLngExpression[] = [[darkStore.lat, darkStore.lng], ...orders.map(o => [o.address.lat, o.address.lng] as [number, number])];
    if (points.length === 1) map.setView(points[0], 14);
    else map.fitBounds(L.latLngBounds(points), { padding: [28, 28], maxZoom: 15 });
  }, [darkStore, orders, map]);
  return null;
}

const storeIcon = L.divIcon({ className: 'batch-store-marker', html: '<span>DS</span>', iconSize: [34, 34], iconAnchor: [17, 17] });

export function ClusterMap({ darkStore, orders, batches, selectedBatchId, onSelectBatch }: Props) {
  const [viewMode, setViewMode] = useState<'batched' | 'unbatched'>('batched');
  const colorByBatchId = useMemo(() => new Map(batches.map((b, i) => [b.id, b.strategy === 'EXPRESS_SOLO' ? '#FC3708' : BATCH_COLORS[i % BATCH_COLORS.length]])), [batches]);
  if (!darkStore) return null;

  return <div className="panel map-panel">
    <div className="panel-header"><div><h2>Cluster &amp; Route Map</h2><p className="panel-sub">{darkStore.name} · OpenStreetMap</p></div>
      <div className="segmented-toggle"><button className={viewMode === 'unbatched' ? 'active' : ''} onClick={() => setViewMode('unbatched')}>Unbatched (Solo)</button><button className={viewMode === 'batched' ? 'active' : ''} onClick={() => setViewMode('batched')}>Batched (Optimized)</button></div>
    </div>
    <div className="map-container leaflet-batching-map"><MapContainer center={[darkStore.lat, darkStore.lng]} zoom={13} scrollWheelZoom className="batch-leaflet"><FitNetwork darkStore={darkStore} orders={orders}/>
      <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      {viewMode === 'unbatched' ? orders.map(order => <Polyline key={`solo-${order.id}`} positions={[[darkStore.lat, darkStore.lng], [order.address.lat, order.address.lng]]} pathOptions={{ color: '#64748b', weight: 2, dashArray: '5 6', opacity: .65 }}/>) : batches.map(batch => {
        const color = colorByBatchId.get(batch.id) ?? '#222026'; const selected = selectedBatchId === batch.id;
        return <Polyline key={`route-${batch.id}`} positions={[[darkStore.lat, darkStore.lng], ...batch.stops.map(stop => [stop.lat, stop.lng] as [number, number]), [darkStore.lat, darkStore.lng]]} pathOptions={{ color, weight: selected ? 5 : 3, opacity: selectedBatchId && !selected ? .22 : .82, dashArray: batch.strategy === 'EXPRESS_SOLO' ? '7 6' : undefined }} eventHandlers={{ click: () => onSelectBatch(batch.id) }}/>;
      })}
      <Marker position={[darkStore.lat, darkStore.lng]} icon={storeIcon}><Tooltip direction="top">Dark store · {darkStore.name}</Tooltip><Popup><strong>Dark store</strong><br/>{darkStore.name}</Popup></Marker>
      {orders.map(order => {
        const color = order.batchId ? colorByBatchId.get(order.batchId) ?? '#222026' : '#94a3b8'; const priority = order.deliveryOption === 'PRIORITY';
        return <CircleMarker key={order.id} center={[order.address.lat, order.address.lng]} radius={priority ? 9 : 7} pathOptions={{ color: '#fff', weight: 2, fillColor: viewMode === 'unbatched' ? '#64748b' : color, fillOpacity: 1 }} eventHandlers={{ click: () => order.batchId && onSelectBatch(order.batchId) }}>
          <Tooltip direction="top" sticky><strong>{order.id} · {order.customerName}</strong><br/>{order.address.society ?? order.address.raw}</Tooltip>
          <Popup><strong>{order.id} · {order.customerName}</strong><br/>{order.address.society ?? order.address.raw}<br/>{order.deliveryOption} · {order.totalWeightKg} kg{order.gatePickupCode && <><br/>Gate code: {order.gatePickupCode}</>}</Popup>
        </CircleMarker>;
      })}
    </MapContainer></div>
    <div className="map-legend"><span><i className="dot" style={{ background: '#222026' }}/>Same Society / Cluster Batch</span><span><i className="dot" style={{ background: '#FC3708' }}/>Express Solo (Priority)</span><span><i className="dot dot-gate"/>Gate Pickup Stop</span><span><i className="dot" style={{ background: '#94a3b8' }}/>Pending Order</span></div>
  </div>;
}
