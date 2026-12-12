import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { createSeedOrders, SEED_DARK_STORE, SEED_RIDERS } from '../../../data/seed.js';
import { DomainEventBus } from '../../../events/event-bus.js';
import {
  InMemoryBatchRepository,
  InMemoryDarkStoreRepository,
  InMemoryOrderRepository,
  InMemoryRiderRepository,
} from '../../../repositories/in-memory.js';
import {
  computeMetrics,
  DEFAULT_BATCHING_CONFIG,
  planBatches,
} from '../batching-engine.js';
import { haversineDistanceMeters, normalizeSocietyKey } from '../geo.js';
import { OrderBatchingService } from '../service.js';

function makeService() {
  const eventBus = new DomainEventBus();
  const orderRepo = new InMemoryOrderRepository();
  const batchRepo = new InMemoryBatchRepository();
  const riderRepo = new InMemoryRiderRepository();
  const darkStoreRepo = new InMemoryDarkStoreRepository();

  darkStoreRepo.save({ ...SEED_DARK_STORE });
  for (const r of SEED_RIDERS) riderRepo.save({ ...r });
  orderRepo.saveMany(createSeedOrders());

  const service = new OrderBatchingService(
    orderRepo,
    batchRepo,
    riderRepo,
    darkStoreRepo,
    eventBus
  );
  return { service, eventBus, orderRepo, batchRepo, riderRepo };
}

describe('geo helpers', () => {
  it('computes reasonable haversine distance in meters', () => {
    const dist = haversineDistanceMeters(
      { lat: 12.9395, lng: 77.7442 },
      { lat: 12.9482, lng: 77.7524 }
    );
    assert.ok(dist > 1100 && dist < 1500, `Expected ~1.3km, got ${dist}m`);
  });

  it('normalizes society names reliably', () => {
    assert.equal(
      normalizeSocietyKey('Prestige  Lakeside-Habitat!'),
      'prestige lakeside habitat'
    );
  });
});

describe('planBatches (Feature 1 core engine)', () => {
  it('groups same-society orders, isolates PRIORITY orders, and clusters nearby addresses', () => {
    const orders = createSeedOrders();
    let seq = 1;
    const batches = planBatches(
      orders,
      SEED_DARK_STORE,
      DEFAULT_BATCHING_CONFIG,
      () => `BAT-${seq++}`
    );

    // Expect:
    // - 1 EXPRESS_SOLO batch (ORD-1005 PRIORITY)
    // - 1 SAME_SOCIETY batch for Prestige Lakeside Habitat (4 orders)
    // - 1 SAME_SOCIETY batch for Sobha Dream Acres (3 orders)
    // - 1 SPATIAL_CLUSTER batch for Balagere independent houses (3 orders)
    assert.equal(batches.length, 4);

    const priorityBatch = batches.find((b) => b.orderIds.includes('ORD-1005'));
    assert.ok(priorityBatch);
    assert.equal(priorityBatch.strategy, 'EXPRESS_SOLO');
    assert.equal(priorityBatch.orderIds.length, 1);

    const prestigeBatch = batches.find((b) => b.orderIds.includes('ORD-1001'));
    assert.ok(prestigeBatch);
    assert.equal(prestigeBatch.strategy, 'SAME_SOCIETY');
    assert.equal(prestigeBatch.orderIds.length, 4);

    // Verify Proposal 6 gate pickup stop collapse: ORD-1002 & ORD-1003 share 1 SOCIETY_GATE stop
    const gateStop = prestigeBatch.stops.find((s) => s.type === 'SOCIETY_GATE');
    assert.ok(gateStop, 'Expected a collapsed SOCIETY_GATE stop');
    assert.equal(gateStop.orderIds.length, 2);

    const sobhaBatch = batches.find((b) => b.orderIds.includes('ORD-1006'));
    assert.ok(sobhaBatch);
    assert.equal(sobhaBatch.strategy, 'SAME_SOCIETY');
    assert.equal(sobhaBatch.orderIds.length, 3);

    const spatialBatch = batches.find((b) => b.orderIds.includes('ORD-1009'));
    assert.ok(spatialBatch);
    assert.equal(spatialBatch.strategy, 'SPATIAL_CLUSTER');
    assert.equal(spatialBatch.orderIds.length, 3);

    // Verify measurable savings
    const metrics = computeMetrics(orders, batches);
    assert.equal(metrics.ridersRequiredBaseline, 11);
    assert.equal(metrics.ridersRequiredBatched, 4);
    assert.equal(metrics.ridersSaved, 7);
    assert.ok(metrics.distanceSavedPercent > 50, `Expected >50% savings, got ${metrics.distanceSavedPercent}%`);
  });

  it('respects maxWeightKg and maxOrdersPerBatch constraints', () => {
    const orders = createSeedOrders().filter((o) =>
      ['ORD-1001', 'ORD-1002', 'ORD-1003', 'ORD-1004'].includes(o.id)
    );
    let seq = 1;
    const batches = planBatches(
      orders,
      SEED_DARK_STORE,
      { ...DEFAULT_BATCHING_CONFIG, maxOrdersPerBatch: 2 },
      () => `BAT-${seq++}`
    );

    assert.equal(batches.length, 2);
    for (const batch of batches) {
      assert.ok(batch.orderIds.length <= 2);
    }
  });
});

describe('OrderBatchingService integration hooks', () => {
  it('supports dry-run preview without mutating orders', () => {
    const { service, orderRepo, batchRepo } = makeService();
    const preview = service.runBatching({ dryRun: true });
    assert.equal(preview.dryRun, true);
    assert.equal(preview.createdBatches.length, 4);
    assert.equal(batchRepo.findAll().length, 0);
    assert.equal(orderRepo.findAll({ status: 'PENDING' }).length, 11);
  });

  it('assigns, splits, and reassigns batches while emitting domain events', () => {
    const { service, eventBus } = makeService();
    const events: string[] = [];
    eventBus.on('BATCH_CREATED', () => events.push('BATCH_CREATED'));
    eventBus.on('BATCH_ASSIGNED', () => events.push('BATCH_ASSIGNED'));
    eventBus.on('BATCH_SPLIT', () => events.push('BATCH_SPLIT'));
    eventBus.on('BATCH_REASSIGNED', () => events.push('BATCH_REASSIGNED'));

    const { createdBatches } = service.runBatching();
    const prestige = createdBatches.find((b) => b.orderIds.includes('ORD-1001'))!;
    assert.ok(prestige);

    const { rider } = service.assignRider(prestige.id);
    assert.ok(rider);

    const { originalBatch, newBatch } = service.splitBatch(
      prestige.id,
      ['ORD-1004'],
      'HEAVY_ORDER_SPLIT'
    );
    assert.equal(originalBatch.orderIds.length, 3);
    assert.equal(newBatch.orderIds.length, 1);

    const { newRider } = service.reassignBatch(prestige.id, undefined, 'RIDER_BREAKDOWN');
    assert.ok(newRider);

    assert.ok(events.includes('BATCH_CREATED'));
    assert.ok(events.includes('BATCH_ASSIGNED'));
    assert.ok(events.includes('BATCH_SPLIT'));
    assert.ok(events.includes('BATCH_REASSIGNED'));
  });

  it('enforces pluggable Proposal 3 photo dispatch guards', () => {
    const { service } = makeService();
    service.registerDispatchGuard(() => ({
      allowed: false,
      reason: 'Missing pre-delivery product photo verification',
    }));

    const { createdBatches } = service.runBatching();
    const batch = createdBatches[0];
    service.assignRider(batch.id);

    assert.throws(
      () => service.updateBatchStatus(batch.id, 'IN_TRANSIT'),
      /photo verification/i
    );
  });
});
