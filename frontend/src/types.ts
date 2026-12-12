export type OrderStatus =
  | 'PENDING'
  | 'BATCHED'
  | 'ASSIGNED'
  | 'IN_TRANSIT'
  | 'DELIVERED'
  | 'CANCELLED';

export type DeliveryOption = 'STANDARD' | 'PRIORITY' | 'GATE_PICKUP';
export type OrderSource = 'LIVE' | 'PREDICTED_REORDER';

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
}

export interface Order {
  id: string;
  customerName: string;
  darkStoreId: string;
  address: StructuredAddress;
  items: OrderItem[];
  totalWeightKg: number;
  deliveryOption: DeliveryOption;
  gatePickupCode?: string;
  source: OrderSource;
  status: OrderStatus;
  batchId?: string;
  createdAt: string;
}

export interface DarkStore {
  id: string;
  name: string;
  area: string;
  lat: number;
  lng: number;
}

export interface Rider {
  id: string;
  name: string;
  darkStoreId: string;
  vehicleType: 'EV_BIKE' | 'SCOOTER' | 'BICYCLE';
  maxWeightKg: number;
  maxOrders: number;
  status: 'AVAILABLE' | 'ASSIGNED' | 'IN_TRANSIT' | 'OFFLINE';
  lat: number;
  lng: number;
  activeBatchId?: string;
}

export type BatchStatus =
  | 'FORMING'
  | 'READY'
  | 'ASSIGNED'
  | 'IN_TRANSIT'
  | 'AT_RISK'
  | 'DISRUPTED'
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
  individualDistanceMeters: number;
  batchedDistanceMeters: number;
  distanceSavedMeters: number;
  estimatedDurationMin: number;
  createdAt: string;
  updatedAt: string;
}

export interface BatchingConfig {
  maxRadiusMeters: number;
  maxOrdersPerBatch: number;
  maxWeightKg: number;
  maxWaitMinutes: number;
  maxDetourRatio: number;
  averageSpeedKmh: number;
  stopServiceTimeMin: number;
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
