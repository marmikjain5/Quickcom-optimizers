from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.batching.router import router as batching_router
from app.address_intelligence import router as address_intelligence_router
from app.core.config import settings
from app.delivery.router import router as delivery_router
from app.gate_pickup.router import router as gate_pickup_router
from app.predictions.router import router as predictions_router

app = FastAPI(
    title=settings.app_name,
    version="0.6.0",
    description="HyperSpeed Quick Commerce Platform — Features 01, 02, 04 & 06",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.api_route("/health", methods=["GET", "HEAD"], tags=["Platform"])
def health_check():
    return {"status": "ok", "service": settings.app_name}


app.include_router(batching_router)
app.include_router(address_intelligence_router)
app.include_router(predictions_router, prefix=settings.api_prefix)
app.include_router(delivery_router)
app.include_router(gate_pickup_router)  # Feature 06 (behind ENABLE_PRIORITY_GATE_PICKUP)

# Serve built frontend bundle when present (single-URL production deploys on Render)
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith(("api/", "ws/")):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and FRONTEND_DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
