"""
Auth Service — FastAPI Application Entry Point.

Configures and starts the authentication service responsible for
login, JWT issuance, token refresh / revocation, and multi-tenant
access-control primitives.
"""

import sys
from pathlib import Path

# Add shared module to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "shared"))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from common.exceptions import BaseServiceException
from common.redis import close_redis

from .api.routes import close_http_client, init_http_client, limiter, router

# Create FastAPI application
app = FastAPI(
    title="Auth Service",
    description=(
        "Authentication and authorisation service for the CRM Calendar "
        "platform.  Issues JWT access tokens, manages refresh tokens, "
        "and enforces multi-tenant isolation."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SlowAPIMiddleware)


# ==============================================================================
# Exception Handlers
# ==============================================================================


@app.exception_handler(BaseServiceException)
async def service_exception_handler(
    request: Request,
    exc: BaseServiceException,
) -> JSONResponse:
    """
    Convert custom service exceptions into structured JSON responses.
    """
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
    """
    Application startup handler.

    Schema is managed by Alembic via the migration-runner container.
    """
    await init_http_client()
    print("Auth Service started successfully")


@app.on_event("shutdown")
async def shutdown_event() -> None:
    """Application shutdown handler — close Redis and HTTP connections."""
    await close_http_client()
    await close_redis()
    print("Auth Service shutting down")


# Include routers
app.include_router(router)


# Root endpoint
@app.get("/")
async def root() -> dict:
    """Root endpoint returning service information."""
    return {
        "service": "auth-service",
        "version": "1.0.0",
        "status": "running",
    }
