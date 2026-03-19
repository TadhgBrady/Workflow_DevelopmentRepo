import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "shared"))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from common.exceptions import BaseServiceException
from common.redis import close_redis

from .api.routes import router
from .api.webhooks import router as webhook_router
from .logic.scheduler import scheduler_loop
from .service_client import close_http_client, init_http_client

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Notification Service",
    description="Manages WhatsApp and email notifications for the CRM Calendar platform.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_scheduler_task: asyncio.Task | None = None


@app.exception_handler(BaseServiceException)
async def service_exception_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "code": exc.code, "details": exc.details},
    )


@app.on_event("startup")
async def startup_event():
    global _scheduler_task
    await init_http_client()
    _scheduler_task = asyncio.create_task(scheduler_loop())
    logger.info("Notification Service started — scheduler running")


@app.on_event("shutdown")
async def shutdown_event():
    global _scheduler_task
    if _scheduler_task and not _scheduler_task.done():
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass
    await close_http_client()
    await close_redis()
    logger.info("Notification Service shut down")


app.include_router(router)
app.include_router(webhook_router)


@app.get("/")
async def root():
    return {"service": "notification-service", "version": "1.0.0", "status": "running"}


@app.get("/api/v1/health")
async def health():
    return {"status": "healthy", "service": "notification-service"}
