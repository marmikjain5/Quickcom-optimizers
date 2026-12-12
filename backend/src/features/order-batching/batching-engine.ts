import type {
  Batch,
  BatchingConfig,
  BatchingMetrics,
  BatchStop,
  BatchStrategy,
  DarkStore,
  Order,
} from '../../domain/types.js';
import { computeCentroid, haversineDistanceMeters, normalizeSocietyKey } from './geo.js';

export const DEFAULT_BATCHING_CONFIG: BatchingConfig = {
  maxRadiusMeters: 650,
  maxOrdersPerBatch: 4,
  maxWeightKg: 12,
  maxWaitMinutes: 6,
  maxDetourRatio: 1.35,
  averageSpeedKmh: 22,
  stopServiceTimeMin: 2.5,
  gateStopServiceTimeMin: 1.0,
};

function formatOrderLabel(order: Order): string {
  const { society, block, floor, flat, raw } = order.address;
  if (society) {
    const parts = [society];
    if (block) parts.push(`Blk ${block}`);
    if (floor) parts.push(`Fl ${floor}`);
    if (flat) parts.push(`Flat ${flat}`);
    return parts.join(' · ');
  }
  return raw.length > 48 ? `${raw.slice(0, 45)}...` : raw;
}

function parseFloorNumber(floor?: string): number {
  if (!floor) return Number.MAX_SAFE_INTEGER;
  const parsed = Number.parseInt(floor.replace(/\D/g, ''), 10);
  return Number.isNaN(parsed) ? Number.MAX_SAFE_INTEGER : parsed;
}

/**
 * Builds optimized stops for a group of orders starting from the dark store.
 * - Multiple GATE_PICKUP orders in the same society collapse into a single SOCIETY_GATE stop.
 * - Ordering uses Nearest-Neighbor from the dark store, with intra-society tie-breaking by block -> floor.
 */
export function buildOptimizedStops(
  orders: Order[],
  darkStore: DarkStore,
  config: BatchingConfig
): { stops: BatchStop[]; totalDistanceMeters: number; estimatedDurationMin: number } {
  const gateGroups = new Map<string, Order[]>();
  const doorstepOrders: Order[] = [];

  for (const order of orders) {
    const socKey = normalizeSocietyKey(order.address.society);
    if (order.deliveryOption === 'GATE_PICKUP' && socKey) {
      const existing = gateGroups.get(socKey) ?? [];
      existing.push(order);
      gateGroups.set(socKey, existing);
    } else {
      doorstepOrders.push(order);
    }
  }

  interface PendingStop {
    type: 'DOORSTEP' | 'SOCIETY_GATE';
    society?: string;
    block?: string;
    floor?: string;
    label: string;
    lat: number;
    lng: number;
    orderIds: string[];
  }

  const pendingStops: PendingStop[] = [];

  // Collapsed gate pickup stops (one stop per society)
  for (const [, group] of gateGroups) {
    const centroid = computeCentroid(group.map((o) => ({ lat: o.address.lat, lng: o.address.lng })));
    const socName = group[0].address.society ?? 'Society';
    pendingStops.push({
      type: 'SOCIETY_GATE',
      society: socName,
      block: 'GATE',
      floor: '0',
      label: `${socName} · Security Gate (${group.length} ${group.length === 1 ? 'order' : 'orders'})`,
      lat: centroid.lat,
      lng: centroid.lng,
      orderIds: group.map((o) => o.id),
    });
  }

  // Regular doorstep stops
  for (const order of doorstepOrders) {
    pendingStops.push({
      type: 'DOORSTEP',
      society: order.address.society,
      block: order.address.block,
      floor: order.address.floor,
      label: formatOrderLabel(order),
      lat: order.address.lat,
      lng: order.address.lng,
      orderIds: [order.id],
    });
  }

  // Nearest-neighbor ordering with intra-society block -> floor tie-breaking
  const ordered: BatchStop[] = [];
  const remaining = [...pendingStops];
  let currentLat = darkStore.lat;
  let currentLng = darkStore.lng;
  let cumulativeDistanceMeters = 0;
  let cumulativeTimeMin = 0;
  const metersPerMin = (config.averageSpeedKmh * 1000) / 60;

  while (remaining.length > 0) {
    remaining.sort((a, b) => {
      const distA = haversineDistanceMeters({ lat: currentLat, lng: currentLng }, { lat: a.lat, lng: a.lng });
      const distB = haversineDistanceMeters({ lat: currentLat, lng: currentLng }, { lat: b.lat, lng: b.lng });

      // If within 120m of each other in the same society, sort neatly by gate -> block -> floor
      if (
        Math.abs(distA - distB) <= 120 &&
        a.society &&
        b.society &&
        normalizeSocietyKey(a.society) === normalizeSocietyKey(b.society)
      ) {
        if (a.type !== b.type) return a.type === 'SOCIETY_GATE' ? -1 : 1;
        const blockCmp = (a.block ?? '').localeCompare(b.block ?? '');
        if (blockCmp !== 0) return blockCmp;
        return parseFloorNumber(a.floor) - parseFloorNumber(b.floor);
      }
      return distA - distB;
    });

    const next = remaining.shift()!;
    const distFromPrev = haversineDistanceMeters(
      { lat: currentLat, lng: currentLng },
      { lat: next.lat, lng: next.lng }
    );
    const travelMin = distFromPrev / metersPerMin;
    const serviceMin =
      next.type === 'SOCIETY_GATE' ? config.gateStopServiceTimeMin : config.stopServiceTimeMin;

    cumulativeDistanceMeters += distFromPrev;
    cumulativeTimeMin += travelMin + serviceMin;

    ordered.push({
      sequence: ordered.length + 1,
      type: next.type,
      society: next.society,
      label: next.label,
      lat: next.lat,
      lng: next.lng,
      orderIds: next.orderIds,
      handoffStatus: 'PENDING',
      distanceFromPrevMeters: distFromPrev,
      estimatedArrivalMin: Math.round(cumulativeTimeMin * 10) / 10,
    });

    currentLat = next.lat;
    currentLng = next.lng;
  }

  // Return leg back to the dark store for fair round-trip comparison
  const returnLegMeters = haversineDistanceMeters(
    { lat: currentLat, lng: currentLng },
    { lat: darkStore.lat, lng: darkStore.lng }
  );
  cumulativeDistanceMeters += returnLegMeters;
  cumulativeTimeMin += returnLegMeters / metersPerMin;

  return {
    stops: ordered,
    totalDistanceMeters: cumulativeDistanceMeters,
    estimatedDurationMin: Math.round(cumulativeTimeMin * 10) / 10,
  };
}

/** Calculates baseline unbatched distance (separate round trip per order). */
export function computeIndividualRoundTripMeters(orders: Order[], darkStore: DarkStore): number {
  return orders.reduce((sum, order) => {
    const oneWay = haversineDistanceMeters(
      { lat: darkStore.lat, lng: darkStore.lng },
      { lat: order.address.lat, lng: order.address.lng }
    );
    return sum + oneWay * 2;
  }, 0);
}

/** Splits an ordered list of candidate orders into batches respecting maxOrders & maxWeightKg. */
function packIntoCapacityChunks(orders: Order[], config: BatchingConfig): Order[][] {
  // Sort oldest first so SLA-waiting orders are grouped together first
  const sorted = [...orders].sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  const chunks: Order[][] = [];
  let current: Order[] = [];
  let currentWeight = 0;

  for (const order of sorted) {
    const exceedsCount = current.length >= config.maxOrdersPerBatch;
    const exceedsWeight = current.length > 0 && currentWeight + order.totalWeightKg > config.maxWeightKg;

    if (exceedsCount || exceedsWeight) {
      chunks.push(current);
      current = [order];
      currentWeight = order.totalWeightKg;
    } else {
      current.push(order);
      currentWeight += order.totalWeightKg;
    }
  }

  if (current.length > 0) {
    chunks.push(current);
  }
  return chunks;
}

/** Creates a Batch entity from a group of orders with optimized stops and savings metrics. */
export function buildBatchEntity(
  id: string,
  orders: Order[],
  darkStore: DarkStore,
  strategy: BatchStrategy,
  config: BatchingConfig,
  nowIso: string = new Date().toISOString()
): Batch {
  const { stops, totalDistanceMeters, estimatedDurationMin } = buildOptimizedStops(
    orders,
    darkStore,
    config
  );
  const individualDistanceMeters = computeIndividualRoundTripMeters(orders, darkStore);
  const distanceSavedMeters = Math.max(0, individualDistanceMeters - totalDistanceMeters);
  const totalWeightKg = Math.round(orders.reduce((s, o) => s + o.totalWeightKg, 0) * 100) / 100;

  return {
    id,
    darkStoreId: darkStore.id,
    status: 'READY',
    orderIds: orders.map((o) => o.id),
    stops,
    strategy,
    totalWeightKg,
    individualDistanceMeters,
    batchedDistanceMeters: totalDistanceMeters,
    distanceSavedMeters,
    estimatedDurationMin,
    createdAt: nowIso,
    updatedAt: nowIso,
  };
}

/**
 * Pure two-phase order batching engine:
 *  - Priority orders bypass waiting and form EXPRESS_SOLO batches.
 *  - Phase 1: Exact normalized society matching (via StructuredAddress).
 *  - Phase 2: Spatial Haversine radius clustering for non-society orders & singletons.
 */
export function planBatches(
  pendingOrders: Order[],
  darkStore: DarkStore,
  config: BatchingConfig,
  generateBatchId: () => string
): Batch[] {
  const eligible = pendingOrders.filter(
    (o) => o.status === 'PENDING' && o.darkStoreId === darkStore.id
  );
  if (eligible.length === 0) return [];

  const nowIso = new Date().toISOString();
  const batches: Batch[] = [];

  // 0. Priority orders dispatch immediately as EXPRESS_SOLO
  const priorityOrders = eligible.filter((o) => o.deliveryOption === 'PRIORITY');
  for (const order of priorityOrders) {
    batches.push(buildBatchEntity(generateBatchId(), [order], darkStore, 'EXPRESS_SOLO', config, nowIso));
  }

  // Remaining STANDARD & GATE_PICKUP orders
  const standardPool = eligible.filter((o) => o.deliveryOption !== 'PRIORITY');

  // Phase 1: Group by normalized society name
  const societyBuckets = new Map<string, Order[]>();
  const unassigned: Order[] = [];

  for (const order of standardPool) {
    const key = normalizeSocietyKey(order.address.society);
    if (key) {
      const bucket = societyBuckets.get(key) ?? [];
      bucket.push(order);
      societyBuckets.set(key, bucket);
    } else {
      unassigned.push(order);
    }
  }

  for (const [, bucket] of societyBuckets) {
    if (bucket.length === 1) {
      // Let singletons try spatial clustering with nearby orders
      unassigned.push(bucket[0]);
      continue;
    }

    const chunks = packIntoCapacityChunks(bucket, config);
    for (const chunk of chunks) {
      if (chunk.length === 1) {
        unassigned.push(chunk[0]);
      } else {
        batches.push(
          buildBatchEntity(generateBatchId(), chunk, darkStore, 'SAME_SOCIETY', config, nowIso)
        );
      }
    }
  }

  // Phase 2: Spatial radius clustering for remaining orders
  const remaining = [...unassigned].sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  while (remaining.length > 0) {
    const seed = remaining.shift()!;
    const cluster: Order[] = [seed];
    let clusterWeight = seed.totalWeightKg;

    let i = 0;
    while (i < remaining.length && cluster.length < config.maxOrdersPerBatch) {
      const candidate = remaining[i];
      const centroid = computeCentroid(
        cluster.map((o) => ({ lat: o.address.lat, lng: o.address.lng }))
      );
      const dist = haversineDistanceMeters(centroid, {
        lat: candidate.address.lat,
        lng: candidate.address.lng,
      });

      const fitsRadius = dist <= config.maxRadiusMeters;
      const fitsWeight = clusterWeight + candidate.totalWeightKg <= config.maxWeightKg;

      if (fitsRadius && fitsWeight) {
        // Check detour ratio fairness before accepting
        const trialOrders = [...cluster, candidate];
        const baseline = computeIndividualRoundTripMeters(trialOrders, darkStore);
        const { totalDistanceMeters } = buildOptimizedStops(trialOrders, darkStore, config);
        const maxAllowed = baseline * config.maxDetourRatio;

        if (totalDistanceMeters <= maxAllowed) {
          cluster.push(candidate);
          clusterWeight += candidate.totalWeightKg;
          remaining.splice(i, 1);
          continue;
        }
      }
      i += 1;
    }

    const societies = new Set(
      cluster.map((o) => normalizeSocietyKey(o.address.society)).filter(Boolean)
    );
    const strategy: BatchStrategy =
      cluster.length === 1
        ? 'SPATIAL_CLUSTER'
        : societies.size >= 1
          ? 'HYBRID'
          : 'SPATIAL_CLUSTER';

    batches.push(buildBatchEntity(generateBatchId(), cluster, darkStore, strategy, config, nowIso));
  }

  return batches;
}

/** Computes aggregate KPI metrics across all orders and batches. */
export function computeMetrics(allOrders: Order[], allBatches: Batch[]): BatchingMetrics {
  const activeOrders = allOrders.filter((o) => o.status !== 'CANCELLED');
  const pendingOrders = activeOrders.filter((o) => o.status === 'PENDING').length;
  const batchedOrders = activeOrders.filter((o) => o.batchId).length;
  const activeBatches = allBatches.filter((b) => b.status !== 'CANCELLED');

  const totalIndividualMeters = activeBatches.reduce(
    (s, b) => s + b.individualDistanceMeters,
    0
  );
  const totalBatchedMeters = activeBatches.reduce((s, b) => s + b.batchedDistanceMeters, 0);
  const savedMeters = Math.max(0, totalIndividualMeters - totalBatchedMeters);

  const ridersRequiredBaseline = activeBatches.reduce((s, b) => s + b.orderIds.length, 0);
  const ridersRequiredBatched = activeBatches.length;
  const ridersSaved = Math.max(0, ridersRequiredBaseline - ridersRequiredBatched);

  const consolidatedGateStops = activeBatches.reduce(
    (s, b) => s + b.stops.filter((st) => st.type === 'SOCIETY_GATE').length,
    0
  );

  return {
    totalOrders: activeOrders.length,
    pendingOrders,
    batchedOrders,
    totalBatches: activeBatches.length,
    expressSoloBatches: activeBatches.filter((b) => b.strategy === 'EXPRESS_SOLO').length,
    combinedBatches: activeBatches.filter((b) => b.orderIds.length > 1).length,
    ridersRequiredBaseline,
    ridersRequiredBatched,
    ridersSaved,
    totalIndividualDistanceKm: Math.round((totalIndividualMeters / 1000) * 100) / 100,
    totalBatchedDistanceKm: Math.round((totalBatchedMeters / 1000) * 100) / 100,
    distanceSavedKm: Math.round((savedMeters / 1000) * 100) / 100,
    distanceSavedPercent:
      totalIndividualMeters > 0
        ? Math.round((savedMeters / totalIndividualMeters) * 1000) / 10
        : 0,
    avgOrdersPerBatch:
      activeBatches.length > 0
        ? Math.round((ridersRequiredBaseline / activeBatches.length) * 100) / 100
        : 0,
    consolidatedGateStops,
  };
}
