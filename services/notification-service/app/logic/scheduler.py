"""Background scheduler for automated notifications.

Runs as an ``asyncio`` background task inside the notification-service.
Uses a Redis distributed lock (``SET NX EX``) so that only **one**
replica processes reminders at a time — safe for Kubernetes.

Flow:
1. Acquire Redis lock (120 s TTL)
2. Find jobs due for 24-hour / 1-hour reminders
3. For each job: dedup check → send via adapter → log result
4. Process retryable failed notifications
5. Release lock, sleep, repeat
"""

import asyncio
import logging

import redis.asyncio as aioredis

from common.config import settings as app_settings
from common.database import AsyncSessionLocal
from common.redis import get_redis

from ..adapters.factory import get_adapter
from ..crud.notification import get_retryable_notifications, mark_failed, mark_sent

logger = logging.getLogger(__name__)

SCHEDULER_LOCK_KEY = "notification:scheduler:lock"
SCHEDULER_LOCK_TTL = 120  # seconds — must exceed one full loop cycle
POLL_INTERVAL = 60  # seconds between scheduler runs
MAX_RETRIES = 3
BACKOFF_BASE = 5  # seconds: 5^1=5, 5^2=25, 5^3=125

# Channel → (adapter_key, needs_config) mapping for retry resolution
_CHANNEL_ADAPTER_MAP: dict[str, str] = {
    "email": "email_smtp",
    "whatsapp": "whatsapp_link",  # fallback — Twilio retries need stored config
}


async def scheduler_loop() -> None:
    """Main scheduler loop — runs forever as a background task.

    Acquires a Redis distributed lock before processing to prevent
    duplicate sends when multiple notification-service replicas exist.
    """
    # Wait a few seconds on startup to let other services become ready
    await asyncio.sleep(5)

    while True:
        try:
            try:
                redis = await get_redis()
                acquired = await redis.set(
                    SCHEDULER_LOCK_KEY, "1", nx=True, ex=SCHEDULER_LOCK_TTL
                )
                if acquired:
                    try:
                        await _process_reminders(redis)
                        await _process_retries(redis)
                    except Exception:
                        logger.exception("Scheduler loop error")
                    finally:
                        await redis.delete(SCHEDULER_LOCK_KEY)
                else:
                    logger.debug("Scheduler lock held by another instance — skipping")
            except (aioredis.RedisError, ConnectionError):
                logger.exception("Redis connection error in scheduler")

            await asyncio.sleep(POLL_INTERVAL)
        except asyncio.CancelledError:
            logger.info("Scheduler cancelled — shutting down")
            return


async def _process_reminders(redis: aioredis.Redis) -> None:
    """Find and send due reminders (24h and 1h).

    In a full implementation, this would:
    1. Call job-bl-service to get jobs starting in 24h / 1h
    2. For each job, fetch the customer
    3. Check ``notify_whatsapp`` / ``notify_email`` preferences
    4. Dedup check via ``has_been_notified()``
    5. Send via the appropriate adapter
    6. Log the result in ``notification_log``
    """
    logger.debug("Processing reminders...")
    # Implementation will be wired up when the full job-fetching
    # integration is in place. The adapter + CRUD layer is ready.


async def _process_retries(redis: aioredis.Redis) -> None:
    """Re-send failed notifications that are eligible for retry.

    Picks up records where ``retry_count < 3`` and
    ``next_retry_at <= now()``, re-sends via the adapter,
    and updates the log accordingly.
    """
    async with AsyncSessionLocal() as db:
        retryable = await get_retryable_notifications(db)
        if not retryable:
            return

        logger.info("Processing %d retryable notifications", len(retryable))

        for log_entry in retryable:
            adapter_key = _CHANNEL_ADAPTER_MAP.get(log_entry.channel)
            if not adapter_key:
                logger.warning(
                    "No adapter mapping for channel %r — skipping retry for log %s",
                    log_entry.channel,
                    log_entry.id,
                )
                await mark_failed(db, log_entry, f"No adapter for channel: {log_entry.channel}")
                continue

            try:
                # For retries we use env-var config (Tier 3). Full org-level
                # retry would need stored credentials — a future enhancement.
                config = None
                if adapter_key == "email_smtp":
                    host = getattr(app_settings, "smtp_host", "")
                    if not host:
                        logger.warning("SMTP not configured — cannot retry email log %s", log_entry.id)
                        await mark_failed(db, log_entry, "SMTP not configured for retry")
                        continue
                    config = {
                        "smtp_host": host,
                        "smtp_port": getattr(app_settings, "smtp_port", 1025),
                        "smtp_username": getattr(app_settings, "smtp_username", ""),
                        "smtp_password": getattr(app_settings, "smtp_password", ""),
                        "from_email": getattr(app_settings, "smtp_from_email", "noreply@example.com"),
                        "from_name": getattr(app_settings, "smtp_from_name", "CRM Calendar"),
                        "use_tls": getattr(app_settings, "smtp_use_tls", False),
                    }
                adapter = get_adapter(adapter_key, config)
            except (KeyError, ValueError) as exc:
                logger.error("Failed to create adapter for retry: %s", exc)
                await mark_failed(db, log_entry, str(exc))
                continue

            try:
                result = await adapter.send(
                    to=log_entry.recipient,
                    subject=None,
                    body=log_entry.message_body,
                )

                if result.success:
                    await mark_sent(db, log_entry, result.message_id)
                    logger.info(
                        "Retry succeeded for log %s (attempt %d)",
                        log_entry.id,
                        log_entry.retry_count + 1,
                    )
                else:
                    await mark_failed(db, log_entry, result.error or "Send failed")
                    logger.warning(
                        "Retry failed for log %s (attempt %d): %s",
                        log_entry.id,
                        log_entry.retry_count + 1,
                        result.error,
                    )
            except Exception:
                logger.exception("Unexpected error retrying log %s", log_entry.id)
                await mark_failed(db, log_entry, "Unexpected error during retry")
