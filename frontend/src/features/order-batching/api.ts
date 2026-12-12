import { apiFetch } from "../../api/client";
import type {
  Batch,
  BatchingConfig,
  BatchingMetrics,
  BatchStatus,
  DarkStore,
  DeliveryOption,
  Order,
  Rider,
} from "../../types";

const BASE = "/api/v1";

export const batchingApi = {
  getDarkStores: () => apiFetch<DarkStore[]>(`${BASE}/dark-stores`),
  getOrders: () => apiFetch<Order[]>(`${BASE}/orders`),
  getRiders: () => apiFetch<Rider[]>(`${BASE}/riders`),
  getBatches: () => apiFetch<Batch[]>(`${BASE}/batching/batches`),
  getMetrics: () => apiFetch<BatchingMetrics>(`${BASE}/batching/metrics`),
  getConfig: () => apiFetch<BatchingConfig>(`${BASE}/batching/config`),
  updateConfig: (partial: Partial<BatchingConfig>) =>
    apiFetch<BatchingConfig>(`${BASE}/batching/config`, {
      method: "PUT",
      body: JSON.stringify(partial),
    }),
  runBatching: (dryRun = false) =>
    apiFetch<{ createdBatches: Batch[]; dryRun: boolean; metrics: BatchingMetrics }>(
      `${BASE}/batching/run`,
      { method: "POST", body: JSON.stringify({ dryRun }) }
    ),
  assignRider: (batchId: string, riderId?: string) =>
    apiFetch<{ batch: Batch; rider: Rider }>(`${BASE}/batching/batches/${batchId}/assign`, {
      method: "POST",
      body: JSON.stringify({ riderId }),
    }),
  updateBatchStatus: (batchId: string, status: BatchStatus) =>
    apiFetch<Batch>(`${BASE}/batching/batches/${batchId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  createOrder: (payload: {
    customerName: string;
    darkStoreId: string;
    address: Order["address"];
    items: Order["items"];
    deliveryOption: DeliveryOption;
  }) =>
    apiFetch<Order>(`${BASE}/orders`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  resetDemo: () => apiFetch(`${BASE}/demo/reset`, { method: "POST" }),
};
