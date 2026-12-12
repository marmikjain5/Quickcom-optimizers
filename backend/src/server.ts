import cors from 'cors';
import express from 'express';
import { createSeedOrders, SEED_DARK_STORE, SEED_RIDERS } from './data/seed.js';
import { DomainEventBus } from './events/event-bus.js';
import { createApiRouter } from './features/order-batching/routes.js';
import { OrderBatchingService } from './features/order-batching/service.js';
import {
  InMemoryBatchRepository,
  InMemoryDarkStoreRepository,
  InMemoryOrderRepository,
  InMemoryRiderRepository,
} from './repositories/in-memory.js';

const app = express();
app.use(cors());
app.use(express.json());

const eventBus = new DomainEventBus();
const orderRepo = new InMemoryOrderRepository();
const batchRepo = new InMemoryBatchRepository();
const riderRepo = new InMemoryRiderRepository();
const darkStoreRepo = new InMemoryDarkStoreRepository();
const batchingService = new OrderBatchingService(
  orderRepo,
  batchRepo,
  riderRepo,
  darkStoreRepo,
  eventBus
);

function resetDemoData(): void {
  orderRepo.clear();
  batchRepo.clear();
  riderRepo.clear();
  darkStoreRepo.clear();
  batchingService.resetCounters();

  darkStoreRepo.save({ ...SEED_DARK_STORE });
  for (const rider of SEED_RIDERS) {
    riderRepo.save({ ...rider });
  }
  orderRepo.saveMany(createSeedOrders());
}

// Seed initial demo dataset on boot
resetDemoData();

// Simple console logger for cross-feature events
eventBus.on('BATCH_CREATED', ({ batch }) => {
  console.log(
    `[event] BATCH_CREATED ${batch.id} strategy=${batch.strategy} orders=${batch.orderIds.length} saved=${batch.distanceSavedMeters}m`
  );
});
eventBus.on('BATCH_ASSIGNED', ({ batch, rider }) => {
  console.log(`[event] BATCH_ASSIGNED ${batch.id} -> ${rider.name} (${rider.id})`);
});
eventBus.on('BATCH_REASSIGNED', ({ batch, previousRiderId, newRider, reason }) => {
  console.log(
    `[event] BATCH_REASSIGNED ${batch.id} ${previousRiderId ?? 'none'} -> ${newRider.id} (${reason})`
  );
});
eventBus.on('BATCH_SPLIT', ({ originalBatch, newBatch, movedOrderIds }) => {
  console.log(
    `[event] BATCH_SPLIT ${originalBatch.id} -> ${newBatch.id} moved=[${movedOrderIds.join(', ')}]`
  );
});

app.use(
  '/api/v1',
  createApiRouter({
    orderRepo,
    batchRepo,
    riderRepo,
    darkStoreRepo,
    batchingService,
    resetDemoData,
  })
);

const PORT = Number(process.env.PORT ?? 4000);
app.listen(PORT, () => {
  console.log(`QuickCom Optimizers API listening on http://localhost:${PORT}`);
});
