from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

OrderStatus = Literal[
    "PENDING",
    "BATCHED",
    "ASSIGNED",
    "IN_TRANSIT",
    "DELIVERED",
    "CANCELLED",
]
DeliveryOption = Literal["STANDARD", "PRIORITY", "GATE_PICKUP"]
OrderSource = Literal["LIVE", "PREDICTED_REORDER"]
RiderStatus = Literal["AVAILABLE", "ASSIGNED", "IN_TRANSIT", "OFFLINE"]
VehicleType = Literal["EV_BIKE", "SCOOTER", "BICYCLE"]
BatchStatus = Literal[
    "FORMING",
    "READY",
    "ASSIGNED",
    "IN_TRANSIT",
    "AT_RISK",
    "DISRUPTED",
    "COMPLETED",
    "CANCELLED",
]
BatchStrategy = Literal["SAME_SOCIETY", "SPATIAL_CLUSTER", "EXPRESS_SOLO", "HYBRID"]
StopType = Literal["DOORSTEP", "SOCIETY_GATE"]
HandoffStatus = Literal["PENDING", "PHOTO_VERIFIED", "DELIVERED"]


class StructuredAddress(BaseModel):
    raw: str
    society: Optional[str] = None
    block: Optional[str] = None
    floor: Optional[str] = None
    flat: Optional[str] = None
    landmark: Optional[str] = None
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class PhotoEvidence(BaseModel):
    photoUrl: str
    barcode: str
    verified: bool
    capturedAt: str


class OrderItem(BaseModel):
    sku: str
    name: str
    qty: int = Field(gt=0)
    weightKg: float = Field(gt=0)
    photoEvidence: Optional[PhotoEvidence] = None


class Order(BaseModel):
    id: str
    customerName: str
    darkStoreId: str
    address: StructuredAddress
    items: list[OrderItem]
    totalWeightKg: float
    deliveryOption: DeliveryOption = "STANDARD"
    gatePickupCode: Optional[str] = None
    source: OrderSource = "LIVE"
    status: OrderStatus = "PENDING"
    batchId: Optional[str] = None
    createdAt: str


class CreateOrderRequest(BaseModel):
    customerName: str = Field(min_length=1)
    darkStoreId: str = Field(min_length=1)
    address: StructuredAddress
    items: list[OrderItem] = Field(min_length=1)
    deliveryOption: Optional[DeliveryOption] = "STANDARD"
    gatePickupCode: Optional[str] = None
    source: Optional[OrderSource] = "LIVE"


class Rider(BaseModel):
    id: str
    name: str
    darkStoreId: str
    vehicleType: VehicleType
    maxWeightKg: float
    maxOrders: int
    status: RiderStatus
    lat: float
    lng: float
    activeBatchId: Optional[str] = None


class DarkStore(BaseModel):
    id: str
    name: str
    area: str
    lat: float
    lng: float


class BatchStop(BaseModel):
    sequence: int
    type: StopType
    society: Optional[str] = None
    label: str
    lat: float
    lng: float
    orderIds: list[str]
    handoffStatus: HandoffStatus = "PENDING"
    distanceFromPrevMeters: int
    estimatedArrivalMin: float


class Batch(BaseModel):
    id: str
    darkStoreId: str
    status: BatchStatus
    orderIds: list[str]
    stops: list[BatchStop]
    assignedRiderId: Optional[str] = None
    strategy: BatchStrategy
    totalWeightKg: float
    individualDistanceMeters: int
    batchedDistanceMeters: int
    distanceSavedMeters: int
    estimatedDurationMin: float
    createdAt: str
    updatedAt: str


class BatchingConfig(BaseModel):
    maxRadiusMeters: int = Field(default=650, ge=100, le=5000)
    maxOrdersPerBatch: int = Field(default=4, ge=2, le=10)
    maxWeightKg: float = Field(default=12.0, ge=1, le=30)
    maxWaitMinutes: int = Field(default=6, ge=1, le=30)
    maxDetourRatio: float = Field(default=1.35, ge=1.0, le=3.0)
    averageSpeedKmh: float = Field(default=22.0, ge=5, le=60)
    stopServiceTimeMin: float = Field(default=2.5, ge=0.5, le=15)
    gateStopServiceTimeMin: float = Field(default=1.0, ge=0.5, le=10)


class BatchingConfigUpdate(BaseModel):
    maxRadiusMeters: Optional[int] = Field(default=None, ge=100, le=5000)
    maxOrdersPerBatch: Optional[int] = Field(default=None, ge=2, le=10)
    maxWeightKg: Optional[float] = Field(default=None, ge=1, le=30)
    maxWaitMinutes: Optional[int] = Field(default=None, ge=1, le=30)
    maxDetourRatio: Optional[float] = Field(default=None, ge=1.0, le=3.0)
    averageSpeedKmh: Optional[float] = Field(default=None, ge=5, le=60)
    stopServiceTimeMin: Optional[float] = Field(default=None, ge=0.5, le=15)
    gateStopServiceTimeMin: Optional[float] = Field(default=None, ge=0.5, le=10)


class BatchingMetrics(BaseModel):
    totalOrders: int
    pendingOrders: int
    batchedOrders: int
    totalBatches: int
    expressSoloBatches: int
    combinedBatches: int
    ridersRequiredBaseline: int
    ridersRequiredBatched: int
    ridersSaved: int
    totalIndividualDistanceKm: float
    totalBatchedDistanceKm: float
    distanceSavedKm: float
    distanceSavedPercent: float
    avgOrdersPerBatch: float
    consolidatedGateStops: int


class RunBatchingRequest(BaseModel):
    darkStoreId: Optional[str] = None
    dryRun: bool = False


class AssignRiderRequest(BaseModel):
    riderId: Optional[str] = None


class ReassignRiderRequest(BaseModel):
    riderId: Optional[str] = None
    reason: str = "REASSIGNED"


class SplitBatchRequest(BaseModel):
    orderIds: list[str] = Field(min_length=1)
    reason: str = "DISRUPTION_SPLIT"


class UpdateBatchStatusRequest(BaseModel):
    status: BatchStatus
