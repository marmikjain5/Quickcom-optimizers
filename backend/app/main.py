from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.batching.router import router as batching_router
from app.core.config import settings
from app.delivery.router import router as delivery_router
from app.gate_pickup.router import router as gate_pickup_router
from app.predictions.router import router as predictions_router

app = FastAPI(
    title=settings.app_name,
    version="0.5.0",
    description="HyperSpeed Quick Commerce Platform — Features 01, 02 & 04",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["Platform"])
def health_check():
    return {"status": "ok", "service": settings.app_name}


app.include_router(batching_router)
app.include_router(predictions_router, prefix=settings.api_prefix)
app.include_router(delivery_router)
app.include_router(gate_pickup_router)  # Feature 06 (behind ENABLE_PRIORITY_GATE_PICKUP)
