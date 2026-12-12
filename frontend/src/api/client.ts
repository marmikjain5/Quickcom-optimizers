import type {
  Batch,
  BatchingConfig,
  BatchingMetrics,
  BatchStatus,
  DarkStore,
  DeliveryOption,
  Order,
  Rider,
} from '../types';

const BASE = '/api/v1';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `Request failed (${res.status})`);
  }
  return res.json();
}

export const api = {
  getDarkStores: () => request<DarkStore[]>('/dark-stores'),
  getOrders: () => request<Order[]>('/orders'),
  getRiders: () => request<Rider[]>('/riders'),
  getBatches: () => request<Batch[]>('/batching/batches'),
  getMetrics: () => request<BatchingMetrics>('/batching/metrics'),
  getConfig: () => request<BatchingConfig>('/batching/config'),
  updateConfig: (partial: Partial<BatchingConfig>) =>
    request<BatchingConfig>('/batching/config', {
      method: 'PUT',
      body: JSON.stringify(partial),
    }),
  runBatching: (dryRun = false) =>
    request<{ createdBatches: Batch[]; dryRun: boolean; metrics: BatchingMetrics }>(
      '/batching/run',
      { method: 'POST', body: JSON.stringify({ dryRun }) }
    ),
  assignRider: (batchId: string, riderId?: string) =>
    request<{ batch: Batch; rider: Rider }>(`/batching/batches/${batchId}/assign`, {
      method: 'POST',
      body: JSON.stringify({ riderId }),
    }),
  updateBatchStatus: (batchId: string, status: BatchStatus) =>
    request<Batch>(`/batching/batches/${batchId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    }),
  createOrder: (payload: {
    customerName: string;
    darkStoreId: string;
    address: Order['address'];
    items: Order['items'];
    deliveryOption: DeliveryOption;
  }) =>
    request<Order>('/orders', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  resetDemo: () => request('/demo/reset', { method: 'POST' }),
};
