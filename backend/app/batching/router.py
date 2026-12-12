from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.batching.schemas import (
    AssignRiderRequest,
    Batch,
    BatchingConfig,
    BatchingConfigUpdate,
    BatchingMetrics,
    CreateOrderRequest,
    DarkStore,
    Order,
    OrderStatus,
    ReassignRiderRequest,
    Rider,
    RunBatchingRequest,
    SplitBatchRequest,
    UpdateBatchStatusRequest,
)
from app.batching.service import batching_service

router = APIRouter(prefix="/api/v1", tags=["Feature 01 - Order Batching"])


@router.get("/health")
def batching_health() -> dict:
    return {"status": "ok", "service": "quickcom-optimizers", "feature": "order-batching"}


@router.get("/dark-stores", response_model=list[DarkStore])
def list_dark_stores() -> list[DarkStore]:
    return batching_service.list_dark_stores()


@router.get("/orders", response_model=list[Order])
def list_orders(
    status: Optional[OrderStatus] = Query(default=None),
    darkStoreId: Optional[str] = Query(default=None),
) -> list[Order]:
    return batching_service.list_orders(status=status, dark_store_id=darkStoreId)


@router.get("/orders/{order_id}", response_model=Order)
def get_order(order_id: str) -> Order:
    order = batching_service.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("/orders", response_model=Order, status_code=201)
def create_order(payload: CreateOrderRequest) -> Order:
    try:
        return batching_service.create_order(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/riders", response_model=list[Rider])
def list_riders(darkStoreId: Optional[str] = Query(default=None)) -> list[Rider]:
    return batching_service.list_riders(dark_store_id=darkStoreId)


@router.get("/batching/config", response_model=BatchingConfig)
def get_config() -> BatchingConfig:
    return batching_service.get_config()


@router.put("/batching/config", response_model=BatchingConfig)
def update_config(payload: BatchingConfigUpdate) -> BatchingConfig:
    return batching_service.update_config(payload)


@router.post("/batching/run")
def run_batching(payload: Optional[RunBatchingRequest] = None) -> dict:
    req = payload or RunBatchingRequest()
    created, dry_run, metrics = batching_service.run_batching(
        dark_store_id=req.darkStoreId, dry_run=req.dryRun
    )
    return {
        "createdBatches": [b.model_dump() for b in created],
        "dryRun": dry_run,
        "metrics": metrics.model_dump(),
    }


@router.get("/batching/batches", response_model=list[Batch])
def list_batches(darkStoreId: Optional[str] = Query(default=None)) -> list[Batch]:
    return batching_service.list_batches(dark_store_id=darkStoreId)


@router.get("/batching/batches/{batch_id}", response_model=Batch)
def get_batch(batch_id: str) -> Batch:
    batch = batching_service.get_batch(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    return batch


@router.post("/batching/batches/{batch_id}/assign")
def assign_rider(batch_id: str, payload: Optional[AssignRiderRequest] = None) -> dict:
    req = payload or AssignRiderRequest()
    try:
        batch, rider = batching_service.assign_rider(batch_id, req.riderId)
        return {"batch": batch.model_dump(), "rider": rider.model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/batching/batches/{batch_id}/reassign")
def reassign_batch(batch_id: str, payload: Optional[ReassignRiderRequest] = None) -> dict:
    req = payload or ReassignRiderRequest()
    try:
        batch, new_rider, previous_rider_id = batching_service.reassign_batch(
            batch_id, req.riderId, req.reason
        )
        return {
            "batch": batch.model_dump(),
            "newRider": new_rider.model_dump(),
            "previousRiderId": previous_rider_id,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/batching/batches/{batch_id}/split")
def split_batch(batch_id: str, payload: SplitBatchRequest) -> dict:
    try:
        original, new_batch = batching_service.split_batch(
            batch_id, payload.orderIds, payload.reason
        )
        return {
            "originalBatch": original.model_dump(),
            "newBatch": new_batch.model_dump(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/batching/batches/{batch_id}/status", response_model=Batch)
def update_batch_status(batch_id: str, payload: UpdateBatchStatusRequest) -> Batch:
    try:
        return batching_service.update_batch_status(batch_id, payload.status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/batching/metrics", response_model=BatchingMetrics)
def get_metrics(darkStoreId: Optional[str] = Query(default=None)) -> BatchingMetrics:
    return batching_service.get_metrics(dark_store_id=darkStoreId)


@router.post("/demo/reset")
def reset_demo() -> dict:
    batching_service.reset_demo()
    return {
        "ok": True,
        "orders": len(batching_service.list_orders()),
        "riders": len(batching_service.list_riders()),
        "metrics": batching_service.get_metrics().model_dump(),
    }
