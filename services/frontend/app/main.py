"""
Frontend Service - FastAPI Application Entry Point.

Serves Jinja2 templates with HTMX and Alpine.js for interactivity.
Acts as gateway to backend microservices.
"""

import sys
from pathlib import Path

# Add shared module to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "shared"))

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from .routes import calendar, api_proxy

# Create FastAPI application
app = FastAPI(
    title="CRM Calendar Frontend",
    description="Web frontend for CRM Calendar application",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url=None
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
static_path = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_path), name="static")

# Configure templates
templates_path = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=templates_path)


# ==============================================================================
# Root Routes
# ==============================================================================

@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """
    Redirect to calendar page (main page).
    """
    return templates.TemplateResponse(
        "pages/calendar.html",
        {"request": request, "title": "Calendar"}
    )


@app.get("/health")
async def health_check() -> dict:
    """Health check endpoint for load balancer."""
    return {"status": "healthy", "service": "frontend"}


# Include routers
app.include_router(calendar.router)
app.include_router(api_proxy.router, prefix="/api")


# ==============================================================================
# Startup Events
# ==============================================================================

@app.on_event("startup")
async def startup_event() -> None:
    """Application startup handler."""
    print("Frontend Service started successfully")


@app.on_event("shutdown")
async def shutdown_event() -> None:
    """Application shutdown handler."""
    print("Frontend Service shutting down")
