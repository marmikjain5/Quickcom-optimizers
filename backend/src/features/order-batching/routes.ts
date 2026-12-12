import { Router } from 'express';
import { z } from 'zod';
import type {
  BatchRepository,
  DarkStoreRepository,
  OrderRepository,
  RiderRepository,
} from '../../repositories/interfaces.js';
import type { OrderBatchingService } from './service.js';

const createOrderSchema = z.object({
  customerName: z.string().min(1),
  darkStoreId: z.string().min(1),
  address: z.object({
    raw: z.string().min(1),
    society: z.string().optional(),
    block: z.string().optional(),
    floor: z.string().optional(),
    flat: z.string().optional(),
    landmark: z.string().optional(),
    lat: z.number().min(-90).max(90),
    lng: z.number().min(-180).max(180),
  }),
  items: z
    .array(
      z.object({
        sku: z.string().min(1),
        name: z.string().min(1),
        qty: z.number().int().positive(),
        weightKg: z.number().positive(),
      })
    )
    .min(1),
  deliveryOption: z.enum(['STANDARD', 'PRIORITY', 'GATE_PICKUP']).optional(),
  gatePickupCode: z.string().optional(),
  source: z.enum(['LIVE', 'PREDICTED_REORDER']).optional(),
});

const updateConfigSchema = z.object({
  maxRadiusMeters: z.number().min(100).max(5000).optional(),
  maxOrdersPerBatch: z.number().int().min(2).max(10).optional(),
  maxWeightKg: z.number().min(1).max(30).optional(),
  maxWaitMinutes: z.number().min(1).max(30).optional(),
  maxDetourRatio: z.number().min(1.0).max(3.0).optional(),
  averageSpeedKmh: z.number().min(5).max(60).optional(),
  stopServiceTimeMin: z.number().min(0.5).max(15).optional(),
  gateStopServiceTimeMin: z.number().min(0.5).max(10).optional(),
});

const statusSchema = z.object({
  status: z.enum([
    'FORMING',
    'READY',
    'ASSIGNED',
    'IN_TRANSIT',
    'AT_RISK',
    'DISRUPTED',
    'COMPLETED',
    'CANCELLED',
  ]),
});

export interface ApiDeps {
  orderRepo: OrderRepository;
  batchRepo: BatchRepository;
  riderRepo: RiderRepository;
  darkStoreRepo: DarkStoreRepository;
  batchingService: OrderBatchingService;
  resetDemoData: () => void;
}

export function createApiRouter(deps: ApiDeps): Router {
  const router = Router();

  router.get('/health', (_req, res) => {
    res.json({ status: 'ok', service: 'quickcom-optimizers', feature: 'order-batching' });
  });

  router.get('/dark-stores', (_req, res) => {
    res.json(deps.darkStoreRepo.findAll());
  });

  router.get('/orders', (req, res) => {
    const status = req.query.status as string | undefined;
    const darkStoreId = req.query.darkStoreId as string | undefined;
    res.json(
      deps.orderRepo.findAll({
        status: status as any,
        darkStoreId,
      })
    );
  });

  router.get('/orders/:id', (req, res) => {
    const order = deps.orderRepo.findById(req.params.id);
    if (!order) {
      res.status(404).json({ error: 'Order not found' });
      return;
    }
    res.json(order);
  });

  router.post('/orders', (req, res) => {
    const parsed = createOrderSchema.safeParse(req.body);
    if (!parsed.success) {
      res.status(400).json({ error: 'Invalid order payload', details: parsed.error.flatten() });
      return;
    }
    try {
      const order = deps.batchingService.createOrder(parsed.data);
      res.status(201).json(order);
    } catch (err) {
      res.status(400).json({ error: (err as Error).message });
    }
  });

  router.get('/riders', (req, res) => {
    const darkStoreId = req.query.darkStoreId as string | undefined;
    res.json(deps.riderRepo.findAll(darkStoreId));
  });

  // --- Feature 1: Order Batching Routes ---
  router.get('/batching/config', (_req, res) => {
    res.json(deps.batchingService.getConfig());
  });

  router.put('/batching/config', (req, res) => {
    const parsed = updateConfigSchema.safeParse(req.body);
    if (!parsed.success) {
      res.status(400).json({ error: 'Invalid config', details: parsed.error.flatten() });
      return;
    }
    res.json(deps.batchingService.updateConfig(parsed.data));
  });

  router.post('/batching/run', (req, res) => {
    const { darkStoreId, dryRun } = req.body ?? {};
    const result = deps.batchingService.runBatching({ darkStoreId, dryRun: Boolean(dryRun) });
    res.json(result);
  });

  router.get('/batching/batches', (req, res) => {
    const darkStoreId = req.query.darkStoreId as string | undefined;
    res.json(deps.batchRepo.findAll(darkStoreId));
  });

  router.get('/batching/batches/:id', (req, res) => {
    const batch = deps.batchRepo.findById(req.params.id);
    if (!batch) {
      res.status(404).json({ error: 'Batch not found' });
      return;
    }
    res.json(batch);
  });

  router.post('/batching/batches/:id/assign', (req, res) => {
    try {
      const result = deps.batchingService.assignRider(req.params.id, req.body?.riderId);
      res.json(result);
    } catch (err) {
      res.status(400).json({ error: (err as Error).message });
    }
  });

  router.post('/batching/batches/:id/reassign', (req, res) => {
    try {
      const result = deps.batchingService.reassignBatch(
        req.params.id,
        req.body?.riderId,
        req.body?.reason
      );
      res.json(result);
    } catch (err) {
      res.status(400).json({ error: (err as Error).message });
    }
  });

  router.post('/batching/batches/:id/split', (req, res) => {
    const orderIds = req.body?.orderIds;
    if (!Array.isArray(orderIds) || orderIds.length === 0) {
      res.status(400).json({ error: 'orderIds array is required' });
      return;
    }
    try {
      const result = deps.batchingService.splitBatch(req.params.id, orderIds, req.body?.reason);
      res.json(result);
    } catch (err) {
      res.status(400).json({ error: (err as Error).message });
    }
  });

  router.patch('/batching/batches/:id/status', (req, res) => {
    const parsed = statusSchema.safeParse(req.body);
    if (!parsed.success) {
      res.status(400).json({ error: 'Invalid status', details: parsed.error.flatten() });
      return;
    }
    try {
      const batch = deps.batchingService.updateBatchStatus(req.params.id, parsed.data.status);
      res.json(batch);
    } catch (err) {
      res.status(400).json({ error: (err as Error).message });
    }
  });

  router.get('/batching/metrics', (req, res) => {
    const darkStoreId = req.query.darkStoreId as string | undefined;
    res.json(deps.batchingService.getMetrics(darkStoreId));
  });

  router.post('/demo/reset', (_req, res) => {
    deps.resetDemoData();
    res.json({
      ok: true,
      orders: deps.orderRepo.findAll().length,
      riders: deps.riderRepo.findAll().length,
      metrics: deps.batchingService.getMetrics(),
    });
  });

  return router;
}
