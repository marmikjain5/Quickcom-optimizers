import type {
  Batch,
  BatchingConfig,
  BatchingMetrics,
  BatchStatus,
  DeliveryOption,
  Order,
  OrderItem,
  OrderSource,
  Rider,
  StructuredAddress,
} from '../../domain/types.js';
import type { DomainEventBus } from '../../events/event-bus.js';
import type {
  BatchRepository,
  DarkStoreRepository,
  OrderRepository,
  RiderRepository,
} from '../../repositories/interfaces.js';
import {
  buildBatchEntity,
  computeMetrics,
  DEFAULT_BATCHING_CONFIG,
  planBatches,
} from './batching-engine.js';
import { haversineDistanceMeters } from './geo.js';

export type DispatchGuard = (batch: Batch, orders: Order[]) => { allowed: boolean; reason?: string };

export interface CreateOrderInput {
  customerName: string;
  darkStoreId: string;
  address: StructuredAddress;
  items: OrderItem[];
  deliveryOption?: DeliveryOption;
  gatePickupCode?: string;
  source?: OrderSource;
}

export class OrderBatchingService {
  private config: BatchingConfig = { ...DEFAULT_BATCHING_CONFIG };
  private batchCounter = 1;
  private orderCounter = 2000;
  private dispatchGuards: DispatchGuard[] = [];

  constructor(
    private readonly orderRepo: OrderRepository,
    private readonly batchRepo: BatchRepository,
    private readonly riderRepo: RiderRepository,
    private readonly darkStoreRepo: DarkStoreRepository,
    private readonly eventBus: DomainEventBus
  ) {}

  /**
   * Proposal 3 integration hook:
   * Allows photo verification module to block dispatch until all items are verified.
   */
  registerDispatchGuard(guard: DispatchGuard): void {
    this.dispatchGuards.push(guard);
  }

  getConfig(): BatchingConfig {
    return { ...this.config };
  }

  updateConfig(partial: Partial<BatchingConfig>): BatchingConfig {
    this.config = { ...this.config, ...partial };
    return this.getConfig();
  }

  createOrder(input: CreateOrderInput): Order {
    const store = this.darkStoreRepo.findById(input.darkStoreId);
    if (!store) {
      throw new Error(`Dark store ${input.darkStoreId} not found`);
    }

    const totalWeightKg =
      Math.round(input.items.reduce((s, item) => s + item.weightKg * item.qty, 0) * 100) / 100;

    const deliveryOption: DeliveryOption = input.deliveryOption ?? 'STANDARD';
    const gatePickupCode =
      deliveryOption === 'GATE_PICKUP'
        ? input.gatePickupCode ?? String(Math.floor(1000 + Math.random() * 9000))
        : undefined;

    const order: Order = {
      id: `ORD-${this.orderCounter++}`,
      customerName: input.customerName,
      darkStoreId: input.darkStoreId,
      address: input.address,
      items: input.items,
      totalWeightKg,
      deliveryOption,
      gatePickupCode,
      source: input.source ?? 'LIVE',
      status: 'PENDING',
      createdAt: new Date().toISOString(),
    };

    this.orderRepo.save(order);
    this.eventBus.emit('ORDER_CREATED', { order });
    return order;
  }

  runBatching(options: { darkStoreId?: string; dryRun?: boolean } = {}): {
    createdBatches: Batch[];
    dryRun: boolean;
    metrics: BatchingMetrics;
  } {
    const stores = options.darkStoreId
      ? [this.darkStoreRepo.findById(options.darkStoreId)].filter((s): s is NonNullable<typeof s> => Boolean(s))
      : this.darkStoreRepo.findAll();

    const dryRun = Boolean(options.dryRun);
    const createdBatches: Batch[] = [];
    let previewCounter = this.batchCounter;

    for (const store of stores) {
      const pendingOrders = this.orderRepo.findAll({
        status: 'PENDING',
        darkStoreId: store.id,
      });
      if (pendingOrders.length === 0) continue;

      const planned = planBatches(pendingOrders, store, this.config, () => {
        const num = dryRun ? previewCounter++ : this.batchCounter++;
        return `BAT-${String(num).padStart(3, '0')}`;
      });

      if (!dryRun) {
        for (const batch of planned) {
          this.batchRepo.save(batch);
          for (const orderId of batch.orderIds) {
            const order = this.orderRepo.findById(orderId);
            if (order) {
              this.orderRepo.save({ ...order, status: 'BATCHED', batchId: batch.id });
            }
          }
          this.eventBus.emit('BATCH_CREATED', { batch });
        }
      }
      createdBatches.push(...planned);
    }

    const allOrders = this.orderRepo.findAll();
    const existingBatches = this.batchRepo.findAll();
    const metrics = dryRun
      ? computeMetrics(
          allOrders,
          [...existingBatches, ...createdBatches]
        )
      : computeMetrics(allOrders, existingBatches);

    return { createdBatches, dryRun, metrics };
  }

  assignRider(batchId: string, riderId?: string): { batch: Batch; rider: Rider } {
    const batch = this.batchRepo.findById(batchId);
    if (!batch) throw new Error(`Batch ${batchId} not found`);

    const store = this.darkStoreRepo.findById(batch.darkStoreId);
    if (!store) throw new Error(`Dark store ${batch.darkStoreId} not found`);

    let rider: Rider | undefined;
    if (riderId) {
      rider = this.riderRepo.findById(riderId);
      if (!rider) throw new Error(`Rider ${riderId} not found`);
      if (rider.status !== 'AVAILABLE' && rider.activeBatchId !== batch.id) {
        throw new Error(`Rider ${rider.name} is currently ${rider.status}`);
      }
    } else {
      const candidates = this.riderRepo
        .findAll(batch.darkStoreId)
        .filter(
          (r) =>
            r.status === 'AVAILABLE' &&
            r.maxWeightKg >= batch.totalWeightKg &&
            r.maxOrders >= batch.orderIds.length
        )
        .sort((a, b) => {
          const distA = haversineDistanceMeters({ lat: a.lat, lng: a.lng }, { lat: store.lat, lng: store.lng });
          const distB = haversineDistanceMeters({ lat: b.lat, lng: b.lng }, { lat: store.lat, lng: store.lng });
          return distA - distB;
        });

      rider = candidates[0];
      if (!rider) {
        throw new Error(`No available rider with capacity for batch ${batchId}`);
      }
    }

    // Release previous rider if batch was already assigned
    if (batch.assignedRiderId && batch.assignedRiderId !== rider.id) {
      const prevRider = this.riderRepo.findById(batch.assignedRiderId);
      if (prevRider) {
        this.riderRepo.save({ ...prevRider, status: 'AVAILABLE', activeBatchId: undefined });
      }
    }

    const updatedRider: Rider = { ...rider, status: 'ASSIGNED', activeBatchId: batch.id };
    this.riderRepo.save(updatedRider);

    const updatedBatch: Batch = {
      ...batch,
      assignedRiderId: rider.id,
      status: 'ASSIGNED',
      updatedAt: new Date().toISOString(),
    };
    this.batchRepo.save(updatedBatch);

    for (const orderId of updatedBatch.orderIds) {
      const order = this.orderRepo.findById(orderId);
      if (order) {
        this.orderRepo.save({ ...order, status: 'ASSIGNED' });
      }
    }

    this.eventBus.emit('BATCH_ASSIGNED', { batch: updatedBatch, rider: updatedRider });
    return { batch: updatedBatch, rider: updatedRider };
  }

  /**
   * Proposal 4 integration hook:
   * Reassign an active/disrupted batch to another rider.
   */
  reassignBatch(batchId: string, newRiderId?: string, reason = 'REASSIGNED'): {
    batch: Batch;
    newRider: Rider;
    previousRiderId?: string;
  } {
    const existing = this.batchRepo.findById(batchId);
    if (!existing) throw new Error(`Batch ${batchId} not found`);
    const previousRiderId = existing.assignedRiderId;

    if (previousRiderId) {
      const prev = this.riderRepo.findById(previousRiderId);
      if (prev) {
        this.riderRepo.save({ ...prev, status: 'AVAILABLE', activeBatchId: undefined });
      }
    }

    const { batch, rider } = this.assignRider(batchId, newRiderId);
    this.eventBus.emit('BATCH_REASSIGNED', {
      batch,
      previousRiderId,
      newRider: rider,
      reason,
    });
    return { batch, newRider: rider, previousRiderId };
  }

  /**
   * Proposal 4 integration hook:
   * Split selected orders out of an existing batch into a new independent batch.
   */
  splitBatch(batchId: string, orderIdsToMove: string[], reason = 'DISRUPTION_SPLIT'): {
    originalBatch: Batch;
    newBatch: Batch;
  } {
    const batch = this.batchRepo.findById(batchId);
    if (!batch) throw new Error(`Batch ${batchId} not found`);
    const store = this.darkStoreRepo.findById(batch.darkStoreId);
    if (!store) throw new Error(`Dark store ${batch.darkStoreId} not found`);

    const moveSet = new Set(orderIdsToMove);
    const remainingIds = batch.orderIds.filter((id) => !moveSet.has(id));
    const movedIds = batch.orderIds.filter((id) => moveSet.has(id));

    if (movedIds.length === 0 || remainingIds.length === 0) {
      throw new Error('Split must leave at least 1 order in both the original and new batch');
    }

    const remainingOrders = this.orderRepo.findByIds(remainingIds);
    const movedOrders = this.orderRepo.findByIds(movedIds);
    const nowIso = new Date().toISOString();

    const updatedOriginal = {
      ...buildBatchEntity(batch.id, remainingOrders, store, batch.strategy, this.config, batch.createdAt),
      status: batch.status,
      assignedRiderId: batch.assignedRiderId,
      updatedAt: nowIso,
    };

    const newBatchId = `BAT-${String(this.batchCounter++).padStart(3, '0')}`;
    const newBatch = buildBatchEntity(newBatchId, movedOrders, store, 'HYBRID', this.config, nowIso);

    this.batchRepo.save(updatedOriginal);
    this.batchRepo.save(newBatch);

    for (const orderId of movedIds) {
      const order = this.orderRepo.findById(orderId);
      if (order) {
        this.orderRepo.save({ ...order, status: 'BATCHED', batchId: newBatch.id });
      }
    }

    this.eventBus.emit('BATCH_SPLIT', {
      originalBatch: updatedOriginal,
      newBatch,
      movedOrderIds: movedIds,
      reason,
    });

    return { originalBatch: updatedOriginal, newBatch };
  }

  updateBatchStatus(batchId: string, newStatus: BatchStatus): Batch {
    const batch = this.batchRepo.findById(batchId);
    if (!batch) throw new Error(`Batch ${batchId} not found`);

    if (newStatus === 'IN_TRANSIT') {
      const orders = this.orderRepo.findByIds(batch.orderIds);
      for (const guard of this.dispatchGuards) {
        const check = guard(batch, orders);
        if (!check.allowed) {
          throw new Error(check.reason ?? 'Dispatch blocked by guard');
        }
      }
    }

    const previousStatus = batch.status;
    const updated: Batch = { ...batch, status: newStatus, updatedAt: new Date().toISOString() };
    this.batchRepo.save(updated);

    if (newStatus === 'IN_TRANSIT' || newStatus === 'COMPLETED') {
      const orderStatus = newStatus === 'IN_TRANSIT' ? 'IN_TRANSIT' : 'DELIVERED';
      for (const orderId of updated.orderIds) {
        const order = this.orderRepo.findById(orderId);
        if (order) this.orderRepo.save({ ...order, status: orderStatus });
      }
      if (updated.assignedRiderId) {
        const rider = this.riderRepo.findById(updated.assignedRiderId);
        if (rider) {
          this.riderRepo.save({
            ...rider,
            status: newStatus === 'COMPLETED' ? 'AVAILABLE' : 'IN_TRANSIT',
            activeBatchId: newStatus === 'COMPLETED' ? undefined : updated.id,
          });
        }
      }
    }

    this.eventBus.emit('BATCH_STATUS_CHANGED', {
      batch: updated,
      previousStatus,
      newStatus,
    });
    return updated;
  }

  getMetrics(darkStoreId?: string): BatchingMetrics {
    const orders = this.orderRepo.findAll(darkStoreId ? { darkStoreId } : undefined);
    const batches = this.batchRepo.findAll(darkStoreId);
    return computeMetrics(orders, batches);
  }

  resetCounters(): void {
    this.batchCounter = 1;
    this.orderCounter = 2000;
  }
}
