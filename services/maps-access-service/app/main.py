"""
Maps Access Service — FastAPI Application Entry Point.

Wraps the Google Maps / Geocoding API for internal use by
BL services.  No authentication — this is an access-layer
service, unreachable from outside the Docker network
(no NGINX upstream).

Port: 8009
"""

import sys
from pathlib import Path

# Add shared module to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "shared"))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from common.exceptions import BaseServiceException

from .api.routes import router

# Create FastAPI application
app = FastAPI(
    title="Maps Access Service",
    description=(
        "Internal access-layer service that wraps the Google Maps "
        "Geocoding API.  Called by BL services (job-bl, customer-bl) "
        "to resolve addresses ↔ coordinates.  Not exposed externally."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Configure CORS (internal only, but kept for test clients)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==============================================================================
# Exception Handlers
# ==============================================================================


@app.exception_handler(BaseServiceException)
async def service_exception_handler(
    request: Request,
    exc: BaseServiceException,
) -> JSONResponse:
    """Convert custom service exceptions into structured JSON responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.message,
            "code": exc.code,
            "details": exc.details,
        },
    )


# ==============================================================================
# Startup / Shutdown Events
# ==============================================================================


@app.on_event("startup")
async def startup_event() -> None:
    """Application startup handler."""
    print("Maps Access Service started successfully")


@app.on_event("shutdown")
async def shutdown_event() -> None:
    """Application shutdown handler."""
    print("Maps Access Service shutting down")


# Include routers
app.include_router(router)


# Root endpoint
@app.get("/")
async def root() -> dict:
    """Root endpoint returning service information."""
    return {
        "service": "maps-access-service",
        "version": "1.0.0",
        "status": "running",
    }
