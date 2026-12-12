import { useCallback, useEffect, useMemo, useState } from 'react';
import { Eye, Layers, Plus, RefreshCw, Zap } from 'lucide-react';
import { api } from './api/client';
import { AddOrderModal } from './features/order-batching/AddOrderModal';
import { BatchList } from './features/order-batching/BatchList';
import { ClusterMap } from './features/order-batching/ClusterMap';
import { ConfigPanel } from './features/order-batching/ConfigPanel';
import { MetricsBar } from './features/order-batching/MetricsBar';
import type {
  Batch,
  BatchingConfig,
  BatchingMetrics,
  DarkStore,
  Order,
  Rider,
} from './types';

export function App() {
  const [darkStore, setDarkStore] = useState<DarkStore | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [riders, setRiders] = useState<Rider[]>([]);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [metrics, setMetrics] = useState<BatchingMetrics | null>(null);
  const [config, setConfig] = useState<BatchingConfig | null>(null);
  const [selectedBatchId, setSelectedBatchId] = useState<string | null>(null);
  const [showAddModal, setShowAddModal] = useState(false);
  const [previewMode, setPreviewMode] = useState(false);
  const [banner, setBanner] = useState<{ type: 'info' | 'error'; text: string } | null>(null);
  const [loading, setLoading] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      const [stores, o, r, b, m, c] = await Promise.all([
        api.getDarkStores(),
        api.getOrders(),
        api.getRiders(),
        api.getBatches(),
        api.getMetrics(),
        api.getConfig(),
      ]);
      setDarkStore(stores[0] ?? null);
      setOrders(o);
      setRiders(r);
      setBatches(b);
      setMetrics(m);
      setConfig(c);
      setPreviewMode(false);
    } catch (err) {
      setBanner({ type: 'error', text: (err as Error).message });
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const ordersById = useMemo(() => {
    const map = new Map<string, Order>();
    for (const order of orders) map.set(order.id, order);
    return map;
  }, [orders]);

  const showNotice = (text: string, type: 'info' | 'error' = 'info') => {
    setBanner({ type, text });
    window.setTimeout(() => setBanner(null), 4000);
  };

  const handleRunBatching = async (dryRun: boolean) => {
    setLoading(true);
    try {
      const res = await api.runBatching(dryRun);
      if (dryRun) {
        setBatches(res.createdBatches);
        setMetrics(res.metrics);
        setPreviewMode(true);
        showNotice(
          `Dry-run preview: ${res.createdBatches.length} batches would save ${res.metrics.ridersSaved} riders and ${res.metrics.distanceSavedPercent}% distance.`
        );
      } else {
        await loadAll();
        showNotice(
          `Created ${res.createdBatches.length} batches — ${res.metrics.ridersSaved} riders saved (${res.metrics.distanceSavedKm.toFixed(2)} km shorter).`
        );
      }
    } catch (err) {
      showNotice((err as Error).message, 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleConfigChange = async (partial: Partial<BatchingConfig>) => {
    if (!config) return;
    const optimistic = { ...config, ...partial };
    setConfig(optimistic);
    try {
      const updated = await api.updateConfig(partial);
      setConfig(updated);
    } catch (err) {
      showNotice((err as Error).message, 'error');
    }
  };

  const handleAssignRider = async (batchId: string, riderId?: string) => {
    try {
      const { rider } = await api.assignRider(batchId, riderId);
      await loadAll();
      showNotice(`Assigned ${rider.name} to ${batchId}`);
    } catch (err) {
      showNotice((err as Error).message, 'error');
    }
  };

  const handleAdvanceStatus = async (batchId: string, status: Batch['status']) => {
    try {
      await api.updateBatchStatus(batchId, status);
      await loadAll();
      showNotice(`${batchId} moved to ${status}`);
    } catch (err) {
      showNotice((err as Error).message, 'error');
    }
  };

  const handleReset = async () => {
    setLoading(true);
    try {
      await api.resetDemo();
      setSelectedBatchId(null);
      await loadAll();
      showNotice('Demo dataset reset to fresh pending orders.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-badge">
            <Layers size={18} />
          </div>
          <div>
            <h1>QuickCom Optimizers</h1>
            <span className="brand-sub">Proposal 1 · Combining Nearby Orders (feature/vivek)</span>
          </div>
        </div>

        <div className="topbar-actions">
          <button className="btn btn-secondary" onClick={() => setShowAddModal(true)}>
            <Plus size={15} /> Add Order
          </button>
          <button
            className="btn btn-secondary"
            disabled={loading}
            onClick={() => handleRunBatching(true)}
          >
            <Eye size={15} /> Dry-Run Preview
          </button>
          <button
            className="btn btn-primary"
            disabled={loading}
            onClick={() => handleRunBatching(false)}
          >
            <Zap size={15} /> Run Auto-Batch
          </button>
          <button className="btn btn-ghost" disabled={loading} onClick={handleReset} title="Reset demo">
            <RefreshCw size={15} />
          </button>
        </div>
      </header>

      <main className="main-content">
        {banner && (
          <div className={`banner banner-${banner.type}`}>{banner.text}</div>
        )}
        {previewMode && (
          <div className="banner banner-preview">
            Viewing <strong>Dry-Run Preview</strong> — no orders have been modified yet. Click{' '}
            <strong>Run Auto-Batch</strong> to commit these batches.
          </div>
        )}

        <MetricsBar metrics={metrics} />

        <div className="workspace-grid">
          <div className="left-col">
            <ClusterMap
              darkStore={darkStore}
              orders={orders}
              batches={batches}
              selectedBatchId={selectedBatchId}
              onSelectBatch={setSelectedBatchId}
            />
            <ConfigPanel config={config} onChange={handleConfigChange} />
          </div>

          <div className="right-col">
            <div className="section-title-row">
              <h2>Formed Batches ({batches.length})</h2>
              <span className="available-riders">
                {riders.filter((r) => r.status === 'AVAILABLE').length}/{riders.length} riders available
              </span>
            </div>
            <BatchList
              batches={batches}
              ordersById={ordersById}
              riders={riders}
              selectedBatchId={selectedBatchId}
              onSelectBatch={setSelectedBatchId}
              onAssignRider={handleAssignRider}
              onAdvanceStatus={handleAdvanceStatus}
            />
          </div>
        </div>
      </main>

      {showAddModal && darkStore && (
        <AddOrderModal
          darkStoreId={darkStore.id}
          onClose={() => setShowAddModal(false)}
          onSubmit={async (payload) => {
            const created = await api.createOrder(payload);
            await loadAll();
            showNotice(`Added ${created.id} for ${created.customerName} (${created.deliveryOption})`);
          }}
        />
      )}
    </div>
  );
}
export default App;
