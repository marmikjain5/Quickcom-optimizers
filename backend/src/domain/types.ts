export type OrderStatus =
  | 'PENDING'
  | 'BATCHED'
  | 'ASSIGNED'
  | 'IN_TRANSIT'
  | 'DELIVERED'
  | 'CANCELLED';

/** Proposal 6 integration: Priority Delivery & Society Gate Pickup */
export type DeliveryOption = 'STANDARD' | 'PRIORITY' | 'GATE_PICKUP';

/** Proposal 2 integration: Predicting Customer Needs */
export type OrderSource = 'LIVE' | 'PREDICTED_REORDER';

/** Proposal 5 integration: Structured address breakdown */
export interface StructuredAddress {
  raw: string;
  society?: string;
  block?: string;
  floor?: string;
  flat?: string;
  landmark?: string;
  lat: number;
  lng: number;
}

export interface OrderItem {
  sku: string;
  name: string;
  qty: number;
  weightKg: number;
  /** Proposal 3 integration: Pre-delivery product photo verification */
  photoEvidence?: {
    photoUrl: string;
    barcode: string;
    verified: boolean;
    capturedAt: string;
  };
}

export interface Order {
  id: string;
  customerName: string;
  darkStoreId: string;
  address: StructuredAddress;
  items: OrderItem[];
  totalWeightKg: number;
  deliveryOption: DeliveryOption;
  /** Proposal 6 integration: Security guard verification code */
  gatePickupCode?: string;
  /** Proposal 2 integration: Order origin */
  source: OrderSource;
  status: OrderStatus;
  batchId?: string;
  createdAt: string;
}

export type RiderStatus = 'AVAILABLE' | 'ASSIGNED' | 'IN_TRANSIT' | 'OFFLINE';

export interface Rider {
  id: string;
  name: string;
  darkStoreId: string;
  vehicleType: 'EV_BIKE' | 'SCOOTER' | 'BICYCLE';
  maxWeightKg: number;
  maxOrders: number;
  status: RiderStatus;
  lat: number;
  lng: number;
  activeBatchId?: string;
}

export interface DarkStore {
  id: string;
  name: string;
  area: string;
  lat: number;
  lng: number;
}

export type BatchStatus =
  | 'FORMING'
  | 'READY'
  | 'ASSIGNED'
  | 'IN_TRANSIT'
  | 'AT_RISK' // Proposal 4 integration
  | 'DISRUPTED' // Proposal 4 integration
  | 'COMPLETED'
  | 'CANCELLED';

export type BatchStrategy =
  | 'SAME_SOCIETY'
  | 'SPATIAL_CLUSTER'
  | 'EXPRESS_SOLO'
  | 'HYBRID';

export interface BatchStop {
  sequence: number;
  type: 'DOORSTEP' | 'SOCIETY_GATE';
  society?: string;
  label: string;
  lat: number;
  lng: number;
  orderIds: string[];
  /** Proposal 3 integration: Photo handoff readiness */
  handoffStatus: 'PENDING' | 'PHOTO_VERIFIED' | 'DELIVERED';
  distanceFromPrevMeters: number;
  estimatedArrivalMin: number;
}

export interface Batch {
  id: string;
  darkStoreId: string;
  status: BatchStatus;
  orderIds: string[];
  stops: BatchStop[];
  assignedRiderId?: string;
  strategy: BatchStrategy;
  totalWeightKg: number;
  /** Baseline distance if each order was delivered by a separate rider (round trip). */
  individualDistanceMeters: number;
  /** Optimized single-rider trip distance (round trip from dark store). */
  batchedDistanceMeters: number;
  distanceSavedMeters: number;
  estimatedDurationMin: number;
  createdAt: string;
  updatedAt: string;
}

export interface BatchingConfig {
  /** Spatial clustering radius when orders lack a matching society name. */
  maxRadiusMeters: number;
  /** Hard cap on orders in a single batch. */
  maxOrdersPerBatch: number;
  /** Hard cap on combined payload weight (kg). */
  maxWeightKg: number;
  /** SLA guard: max wait time in minutes before forcing dispatch. */
  maxWaitMinutes: number;
  /** Prevent unfair detours compared to direct round-trip distance. */
  maxDetourRatio: number;
  /** Urban rider average speed for ETA calculation. */
  averageSpeedKmh: number;
  /** Service time at a regular doorstep stop (minutes). */
  stopServiceTimeMin: number;
  /** Service time at a consolidated society gate stop (minutes). */
  gateStopServiceTimeMin: number;
}

export interface BatchingMetrics {
  totalOrders: number;
  pendingOrders: number;
  batchedOrders: number;
  totalBatches: number;
  expressSoloBatches: number;
  combinedBatches: number;
  ridersRequiredBaseline: number;
  ridersRequiredBatched: number;
  ridersSaved: number;
  totalIndividualDistanceKm: number;
  totalBatchedDistanceKm: number;
  distanceSavedKm: number;
  distanceSavedPercent: number;
  avgOrdersPerBatch: number;
  consolidatedGateStops: number;
}

export interface DomainEventMap {
  ORDER_CREATED: { order: Order };
  BATCH_CREATED: { batch: Batch };
  BATCH_ASSIGNED: { batch: Batch; rider: Rider };
  BATCH_REASSIGNED: { batch: Batch; previousRiderId?: string; newRider: Rider; reason: string };
  BATCH_SPLIT: { originalBatch: Batch; newBatch: Batch; movedOrderIds: string[]; reason: string };
  BATCH_STATUS_CHANGED: { batch: Batch; previousStatus: BatchStatus; newStatus: BatchStatus };
}
