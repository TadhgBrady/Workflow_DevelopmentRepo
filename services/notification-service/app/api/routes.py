"""Notification service API routes.

All endpoints (except the webhook) require JWT auth and are scoped
by ``owner_id`` for tenant isolation.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from common.auth import CurrentUser
from common.database import get_async_db

from ..adapters.factory import get_adapter
from ..crud.notification import (
    create_notification_log,
    get_notification_log,
)
from ..dependencies import get_current_user
from ..schemas import (
    MarkSentRequest,
    NotificationLogListResponse,
    NotificationLogResponse,
    SendResult,
    SendTestRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


@router.get("/pending", response_model=dict)
async def list_pending_reminders(
    user: CurrentUser = Depends(get_current_user),
):
    """List jobs needing manual WhatsApp send (Tier 1 dashboard).

    In a full implementation this would query upcoming jobs and cross-check
    the notification log. Returns a placeholder structure for now.
    """
    return {"items": [], "total": 0}


@router.post("/{job_id}/mark-sent", response_model=NotificationLogResponse)
async def mark_notification_sent(
    job_id: int,
    body: MarkSentRequest,
    db: AsyncSession = Depends(get_async_db),
    user: CurrentUser = Depends(get_current_user),
):
    """Mark a Tier 1 notification as manually sent by the employee."""
    log = await create_notification_log(
        db,
        owner_id=user.owner_id,
        job_id=job_id,
        channel=body.channel.value,
        notification_type="manual",
        status="sent",
        recipient="manual",
        message_body="Manually marked as sent via Tier 1 click-to-chat",
    )
    return log


@router.get("/log", response_model=NotificationLogListResponse)
async def list_notification_log(
    db: AsyncSession = Depends(get_async_db),
    user: CurrentUser = Depends(get_current_user),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
):
    """Paginated notification history for the tenant."""
    items, total = await get_notification_log(
        db,
        owner_id=user.owner_id,
        page=page,
        per_page=per_page,
    )
    return NotificationLogListResponse(
        items=items,
        total=total,
        page=page,
        per_page=per_page,
    )


@router.post("/send-test", response_model=SendResult)
async def send_test_notification(
    body: SendTestRequest,
    db: AsyncSession = Depends(get_async_db),
    user: CurrentUser = Depends(get_current_user),
):
    """Send a test notification (email or WhatsApp) to verify configuration."""
    if body.channel.value == "whatsapp":
        adapter = get_adapter("whatsapp_link")
        result = await adapter.send(
            to=body.recipient,
            subject=None,
            body="This is a test message from CRM Calendar notifications.",
        )
    elif body.channel.value == "email":
        from common.config import settings as app_settings

        config = {
            "smtp_host": getattr(app_settings, "smtp_host", "localhost"),
            "smtp_port": getattr(app_settings, "smtp_port", 1025),
            "smtp_username": getattr(app_settings, "smtp_username", ""),
            "smtp_password": getattr(app_settings, "smtp_password", ""),
            "from_email": getattr(
                app_settings, "smtp_from_email", "noreply@example.com"
            ),
            "from_name": getattr(app_settings, "smtp_from_name", "CRM Calendar"),
            "use_tls": getattr(app_settings, "smtp_use_tls", False),
        }
        adapter = get_adapter("email_smtp", config)
        result = await adapter.send(
            to=body.recipient,
            subject="Test Notification — CRM Calendar",
            body="<p>This is a test email from CRM Calendar notifications.</p>",
        )
    else:
        raise HTTPException(status_code=400, detail=f"Unknown channel: {body.channel}")

    # Log the test send
    await create_notification_log(
        db,
        owner_id=user.owner_id,
        channel=body.channel.value,
        notification_type="test",
        status="sent" if result.success else "failed",
        recipient=body.recipient,
        message_body="Test notification",
        external_message_id=result.message_id,
    )

    return result
