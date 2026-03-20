"""Notification service API routes.

All endpoints (except the webhook) require JWT auth and are scoped
by ``owner_id`` for tenant isolation.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from common.auth import CurrentUser
from common.database import get_async_db

from ..adapters.factory import get_adapter
from ..crud.notification import (
    create_notification_log,
    get_notification_log,
)
from ..dependencies import get_current_user
from .. import service_client
from ..schemas import (
    MarkSentRequest,
    NotificationLogListResponse,
    NotificationLogResponse,
    SendResult,
    SendTestRequest,
    SendWelcomeRequest,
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
    request: Request,
    db: AsyncSession = Depends(get_async_db),
    user: CurrentUser = Depends(get_current_user),
):
    """Send a test notification (email or WhatsApp) to verify configuration."""
    if body.channel.value == "whatsapp":
        # Check if Tier 2 (Twilio) is enabled in platform settings
        auth_header = request.headers.get("authorization", "")
        token = auth_header.removeprefix("Bearer ").strip() if auth_header else ""

        wa_settings = await service_client.get_platform_settings_bulk(token, "whatsapp.")
        tier2_val = wa_settings.get("whatsapp.tier2_enabled")
        tier2_enabled = isinstance(tier2_val, dict) and tier2_val.get("enabled", False)

        if tier2_enabled:
            sid_val = wa_settings.get("whatsapp.twilio_account_sid", {})
            tok_val = wa_settings.get("whatsapp.twilio_auth_token", {})
            phone_val = wa_settings.get("whatsapp.twilio_phone_number", {})
            account_sid = sid_val.get("value", "") if isinstance(sid_val, dict) else ""
            auth_token = tok_val.get("value", "") if isinstance(tok_val, dict) else ""
            phone_number = phone_val.get("value", "") if isinstance(phone_val, dict) else ""

            if not all([account_sid, auth_token, phone_number]):
                raise HTTPException(
                    status_code=400,
                    detail="Twilio credentials not fully configured. "
                           "Please fill in Account SID, Auth Token, and Phone Number.",
                )
            logger.info("Sending test WhatsApp via Twilio (Tier 2) to %s", body.recipient)
            adapter = get_adapter("whatsapp_twilio", {
                "account_sid": account_sid,
                "auth_token": auth_token,
                "phone_number": phone_number,
            })
        else:
            logger.info("Tier 2 not enabled — using wa.me link for test")
            adapter = get_adapter("whatsapp_link")

        result = await adapter.send(
            to=body.recipient,
            subject=None,
            body="This is a test message from CRM Calendar notifications.",
        )
    elif body.channel.value == "email":
        # Read SMTP config from platform settings, falling back to env vars
        auth_header = request.headers.get("authorization", "")
        token = auth_header.removeprefix("Bearer ").strip() if auth_header else ""

        smtp_settings = await service_client.get_platform_settings_bulk(token, "smtp.")

        def _smtp_val(key, prop="value", default=""):
            val = smtp_settings.get(key, {})
            return val.get(prop, default) if isinstance(val, dict) else default

        smtp_enabled_val = smtp_settings.get("smtp.enabled", {})
        smtp_enabled = isinstance(smtp_enabled_val, dict) and smtp_enabled_val.get("enabled", False)

        from common.config import settings as app_settings

        if smtp_enabled and _smtp_val("smtp.host"):
            config = {
                "smtp_host": _smtp_val("smtp.host"),
                "smtp_port": int(_smtp_val("smtp.port", default=587)),
                "smtp_username": _smtp_val("smtp.username"),
                "smtp_password": _smtp_val("smtp.password"),
                "from_email": _smtp_val("smtp.from_email") or "noreply@example.com",
                "from_name": _smtp_val("smtp.from_name") or "CRM Calendar",
                "use_tls": isinstance(smtp_settings.get("smtp.use_tls", {}), dict)
                           and smtp_settings.get("smtp.use_tls", {}).get("enabled", False),
            }
            logger.info("Sending test email via platform SMTP settings to %s", body.recipient)
        else:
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
            logger.info("Sending test email via env SMTP settings to %s", body.recipient)
        adapter = get_adapter("email_smtp", config)
        result = await adapter.send(
            to=body.recipient,
            subject="Test Notification — CRM Calendar",
            body="<p>This is a test email from CRM Calendar notifications.</p>",
        )
    else:
        raise HTTPException(status_code=400, detail=f"Unknown channel: {body.channel}")

    # Log the test send — superadmin has no owner_id, use 0 as system marker
    await create_notification_log(
        db,
        owner_id=user.owner_id or 0,
        channel=body.channel.value,
        notification_type="test",
        status="sent" if result.success else "failed",
        recipient=body.recipient,
        message_body="Test notification",
        external_message_id=result.message_id,
    )

    return result


def _build_welcome_email(customer: dict, job: dict) -> str:
    """Build a welcome/confirmation HTML email body."""
    name = customer.get("first_name", "Customer")
    title = job.get("title", "your job")
    start = job.get("start_time", "")
    address = job.get("address", "")

    date_str = ""
    if start:
        try:
            from datetime import datetime

            dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
            date_str = dt.strftime("%A %d %B %Y at %H:%M")
        except (ValueError, AttributeError):
            date_str = str(start)

    lines = [
        f"<h2 style='color:#0d9488'>Job Confirmation</h2>",
        f"<p>Hi {name},</p>",
        f"<p>Thank you for choosing us! Here are the details of your upcoming job:</p>",
        f"<table style='border-collapse:collapse;margin:16px 0'>",
        f"<tr><td style='padding:6px 12px;font-weight:600'>Job</td><td style='padding:6px 12px'>{title}</td></tr>",
    ]
    if date_str:
        lines.append(
            f"<tr><td style='padding:6px 12px;font-weight:600'>Scheduled</td><td style='padding:6px 12px'>{date_str}</td></tr>"
        )
    if address:
        lines.append(
            f"<tr><td style='padding:6px 12px;font-weight:600'>Location</td><td style='padding:6px 12px'>{address}</td></tr>"
        )
    lines += [
        "</table>",
        "<p>If you have any questions, please don't hesitate to get in touch.</p>",
        "<p>Kind regards,<br><strong>The Team</strong></p>",
    ]
    return "\n".join(lines)


def _build_welcome_whatsapp(customer: dict, job: dict) -> str:
    """Build a plain-text WhatsApp welcome message."""
    name = customer.get("first_name", "Customer")
    title = job.get("title", "your job")
    start = job.get("start_time", "")
    address = job.get("address", "")

    date_str = ""
    if start:
        try:
            from datetime import datetime

            dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
            date_str = dt.strftime("%A %d %B %Y at %H:%M")
        except (ValueError, AttributeError):
            date_str = str(start)

    parts = [
        f"Hi {name}! 👋",
        f"Your job *{title}* has been booked.",
    ]
    if date_str:
        parts.append(f"📅 {date_str}")
    if address:
        parts.append(f"📍 {address}")
    parts.append("We'll be in touch with any updates. Thanks for choosing us!")
    return "\n".join(parts)


@router.post("/send-welcome", response_model=list[SendResult])
async def send_welcome_message(
    body: SendWelcomeRequest,
    request: Request,
    db: AsyncSession = Depends(get_async_db),
    user: CurrentUser = Depends(get_current_user),
):
    """Send a welcome/confirmation message to a customer after job creation.

    Sends via the channels requested (email and/or WhatsApp) using
    the customer's contact details and job information.
    """
    # Extract raw token from Authorization header for downstream calls
    auth_header = request.headers.get("authorization", "")
    token = auth_header.removeprefix("Bearer ").strip() if auth_header else ""

    customer = await service_client.get_customer(token, body.customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    job = await service_client.get_job(token, body.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    results: list[SendResult] = []

    # Fetch all platform settings we might need (smtp.* + whatsapp.*)
    platform_settings = await service_client.get_platform_settings_bulk(token, "smtp.")
    wa_settings = await service_client.get_platform_settings_bulk(token, "whatsapp.")

    def _ps_val(settings: dict, key: str, prop: str = "value", default=""):
        val = settings.get(key, {})
        return val.get(prop, default) if isinstance(val, dict) else default

    def _ps_bool(settings: dict, key: str, prop: str = "enabled") -> bool:
        val = settings.get(key, {})
        return isinstance(val, dict) and val.get(prop, False)

    # --- Email channel ---
    if body.send_email and customer.get("email"):
        smtp_enabled = _ps_bool(platform_settings, "smtp.enabled")

        if smtp_enabled and _ps_val(platform_settings, "smtp.host"):
            config = {
                "smtp_host": _ps_val(platform_settings, "smtp.host"),
                "smtp_port": int(_ps_val(platform_settings, "smtp.port", default=587)),
                "smtp_username": _ps_val(platform_settings, "smtp.username"),
                "smtp_password": _ps_val(platform_settings, "smtp.password"),
                "from_email": _ps_val(platform_settings, "smtp.from_email") or "noreply@example.com",
                "from_name": _ps_val(platform_settings, "smtp.from_name") or "CRM Calendar",
                "use_tls": _ps_bool(platform_settings, "smtp.use_tls"),
            }
        else:
            from common.config import settings as app_settings
            config = {
                "smtp_host": getattr(app_settings, "smtp_host", "localhost"),
                "smtp_port": getattr(app_settings, "smtp_port", 1025),
                "smtp_username": getattr(app_settings, "smtp_username", ""),
                "smtp_password": getattr(app_settings, "smtp_password", ""),
                "from_email": getattr(app_settings, "smtp_from_email", "noreply@example.com"),
                "from_name": getattr(app_settings, "smtp_from_name", "CRM Calendar"),
                "use_tls": getattr(app_settings, "smtp_use_tls", False),
            }

        adapter = get_adapter("email_smtp", config)
        html_body = _build_welcome_email(customer, job)
        result = await adapter.send(
            to=customer["email"],
            subject=f"Job Confirmation — {job.get('title', 'Your Job')}",
            body=html_body,
        )
        await create_notification_log(
            db,
            owner_id=user.owner_id,
            job_id=body.job_id,
            customer_id=body.customer_id,
            channel="email",
            notification_type="welcome",
            status="sent" if result.success else "failed",
            recipient=customer["email"],
            message_body="Welcome message — job confirmation email",
            external_message_id=result.message_id,
        )
        results.append(result)

    # --- WhatsApp channel ---
    if body.send_whatsapp and customer.get("phone"):
        tier2_enabled = _ps_bool(wa_settings, "whatsapp.tier2_enabled")

        if tier2_enabled:
            twilio_sid = _ps_val(wa_settings, "whatsapp.twilio_account_sid")
            twilio_token = _ps_val(wa_settings, "whatsapp.twilio_auth_token")
            twilio_phone = _ps_val(wa_settings, "whatsapp.twilio_phone_number")

            if twilio_sid and twilio_token and twilio_phone:
                wa_config = {
                    "account_sid": twilio_sid,
                    "auth_token": twilio_token,
                    "from_number": twilio_phone,
                }
                adapter = get_adapter("whatsapp_twilio", wa_config)
            else:
                adapter = get_adapter("whatsapp_link")
        else:
            adapter = get_adapter("whatsapp_link")

        wa_body = _build_welcome_whatsapp(customer, job)
        result = await adapter.send(
            to=customer["phone"],
            subject=None,
            body=wa_body,
        )
        await create_notification_log(
            db,
            owner_id=user.owner_id,
            job_id=body.job_id,
            customer_id=body.customer_id,
            channel="whatsapp",
            notification_type="welcome",
            status="sent" if result.success else "failed",
            recipient=customer["phone"],
            message_body="Welcome message — job confirmation WhatsApp",
            external_message_id=result.message_id,
        )
        results.append(result)

    return results
