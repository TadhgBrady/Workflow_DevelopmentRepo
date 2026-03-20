"""Tests for the background scheduler logic.

These tests mock Redis and verify lock behaviour, loop structure, and
graceful cancellation without needing a live Redis instance.
"""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.logic.scheduler import (
    POLL_INTERVAL,
    SCHEDULER_LOCK_KEY,
    SCHEDULER_LOCK_TTL,
    _process_reminders,
    _process_retries,
    scheduler_loop,
)


class TestSchedulerConstants:
    """Verify the scheduler is configured correctly."""

    def test_lock_ttl_exceeds_poll(self):
        assert SCHEDULER_LOCK_TTL > POLL_INTERVAL

    def test_lock_key_format(self):
        assert "notification" in SCHEDULER_LOCK_KEY


class TestProcessReminders:
    """Tests for _process_reminders stub."""

    @pytest.mark.asyncio
    async def test_process_reminders_runs_without_error(self):
        mock_redis = AsyncMock()
        await _process_reminders(mock_redis)  # should not raise


class TestProcessRetries:
    """Tests for _process_retries."""

    @pytest.mark.asyncio
    async def test_process_retries_no_retryable_is_noop(self):
        """When there are no retryable notifications, nothing happens."""
        mock_redis = AsyncMock()
        mock_session = AsyncMock()

        with patch("app.logic.scheduler.AsyncSessionLocal") as mock_factory:
            mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_factory.return_value.__aexit__ = AsyncMock(return_value=False)
            with patch(
                "app.logic.scheduler.get_retryable_notifications",
                new_callable=AsyncMock,
                return_value=[],
            ) as mock_get:
                await _process_retries(mock_redis)
                mock_get.assert_awaited_once_with(mock_session)

    @pytest.mark.asyncio
    async def test_process_retries_sends_and_marks_sent(self):
        """A retryable notification should be re-sent and marked sent on success."""
        mock_redis = AsyncMock()
        mock_session = AsyncMock()

        # Fake notification log entry
        mock_log = AsyncMock()
        mock_log.id = 1
        mock_log.channel = "whatsapp"
        mock_log.recipient = "+353831234567"
        mock_log.message_body = "Test retry"
        mock_log.retry_count = 1

        mock_result = AsyncMock()
        mock_result.success = True
        mock_result.message_id = "retry_id_123"

        with patch("app.logic.scheduler.AsyncSessionLocal") as mock_factory:
            mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_factory.return_value.__aexit__ = AsyncMock(return_value=False)
            with patch(
                "app.logic.scheduler.get_retryable_notifications",
                new_callable=AsyncMock,
                return_value=[mock_log],
            ):
                with patch(
                    "app.logic.scheduler.get_adapter"
                ) as mock_get_adapter:
                    mock_adapter = AsyncMock()
                    mock_adapter.send.return_value = mock_result
                    mock_get_adapter.return_value = mock_adapter
                    with patch(
                        "app.logic.scheduler.mark_sent",
                        new_callable=AsyncMock,
                    ) as mock_mark_sent:
                        await _process_retries(mock_redis)
                        mock_mark_sent.assert_awaited_once_with(
                            mock_session, mock_log, "retry_id_123"
                        )

    @pytest.mark.asyncio
    async def test_process_retries_marks_failed_on_failure(self):
        """A failed retry should be marked failed."""
        mock_redis = AsyncMock()
        mock_session = AsyncMock()

        mock_log = AsyncMock()
        mock_log.id = 2
        mock_log.channel = "email"
        mock_log.recipient = "user@example.com"
        mock_log.message_body = "Test retry"
        mock_log.retry_count = 0

        mock_result = AsyncMock()
        mock_result.success = False
        mock_result.error = "SMTP timeout"

        with patch("app.logic.scheduler.AsyncSessionLocal") as mock_factory:
            mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_factory.return_value.__aexit__ = AsyncMock(return_value=False)
            with patch(
                "app.logic.scheduler.get_retryable_notifications",
                new_callable=AsyncMock,
                return_value=[mock_log],
            ):
                with patch("app.logic.scheduler.get_adapter") as mock_get_adapter:
                    mock_adapter = AsyncMock()
                    mock_adapter.send.return_value = mock_result
                    mock_get_adapter.return_value = mock_adapter
                    with patch(
                        "app.logic.scheduler.mark_failed",
                        new_callable=AsyncMock,
                    ) as mock_mark_failed:
                        with patch("app.logic.scheduler.app_settings") as mock_settings:
                            mock_settings.smtp_host = "localhost"
                            mock_settings.smtp_port = 1025
                            mock_settings.smtp_username = ""
                            mock_settings.smtp_password = ""
                            mock_settings.smtp_from_email = "test@example.com"
                            mock_settings.smtp_from_name = "CRM"
                            mock_settings.smtp_use_tls = False
                            await _process_retries(mock_redis)
                            mock_mark_failed.assert_awaited_once()


class TestSchedulerLoop:
    """Tests for scheduler_loop() behaviour."""

    @pytest.mark.asyncio
    async def test_acquires_lock_and_processes(self):
        """When lock IS acquired, _process_* functions should run."""
        mock_redis = AsyncMock()
        mock_redis.set.return_value = True  # lock acquired
        mock_redis.delete = AsyncMock()

        with patch("app.logic.scheduler.get_redis", return_value=mock_redis):
            with patch(
                "app.logic.scheduler._process_reminders", new_callable=AsyncMock
            ) as mock_rem:
                with patch(
                    "app.logic.scheduler._process_retries", new_callable=AsyncMock
                ) as mock_ret:
                    with patch(
                        "app.logic.scheduler.asyncio.sleep", new_callable=AsyncMock
                    ) as mock_sleep:
                        # Cancel after first iteration
                        call_count = 0

                        async def controlled_sleep(seconds):
                            nonlocal call_count
                            call_count += 1
                            if call_count >= 2:
                                raise asyncio.CancelledError()

                        mock_sleep.side_effect = controlled_sleep

                        await scheduler_loop()

                        mock_rem.assert_awaited_once()
                        mock_ret.assert_awaited_once()
                        mock_redis.delete.assert_awaited_once_with(SCHEDULER_LOCK_KEY)

    @pytest.mark.asyncio
    async def test_skips_when_lock_not_acquired(self):
        """When lock is NOT acquired, processing should be skipped."""
        mock_redis = AsyncMock()
        mock_redis.set.return_value = False  # lock NOT acquired

        with patch("app.logic.scheduler.get_redis", return_value=mock_redis):
            with patch(
                "app.logic.scheduler._process_reminders", new_callable=AsyncMock
            ) as mock_rem:
                with patch(
                    "app.logic.scheduler._process_retries", new_callable=AsyncMock
                ) as mock_ret:
                    with patch(
                        "app.logic.scheduler.asyncio.sleep", new_callable=AsyncMock
                    ) as mock_sleep:
                        call_count = 0

                        async def controlled_sleep(seconds):
                            nonlocal call_count
                            call_count += 1
                            if call_count >= 2:
                                raise asyncio.CancelledError()

                        mock_sleep.side_effect = controlled_sleep

                        await scheduler_loop()

                        mock_rem.assert_not_awaited()
                        mock_ret.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_handles_redis_connection_error(self):
        """Redis errors should be caught, not crash the loop."""
        import redis.asyncio as aioredis

        mock_redis = AsyncMock()
        mock_redis.set.side_effect = aioredis.RedisError("Connection lost")

        with patch("app.logic.scheduler.get_redis", return_value=mock_redis):
            with patch(
                "app.logic.scheduler.asyncio.sleep", new_callable=AsyncMock
            ) as mock_sleep:
                call_count = 0

                async def controlled_sleep(seconds):
                    nonlocal call_count
                    call_count += 1
                    if call_count >= 2:
                        raise asyncio.CancelledError()

                mock_sleep.side_effect = controlled_sleep

                # Should not raise — error is caught internally
                await scheduler_loop()

    @pytest.mark.asyncio
    async def test_exception_in_processing_releases_lock(self):
        """If _process_reminders raises, lock should still be released."""
        mock_redis = AsyncMock()
        mock_redis.set.return_value = True
        mock_redis.delete = AsyncMock()

        with patch("app.logic.scheduler.get_redis", return_value=mock_redis):
            with patch(
                "app.logic.scheduler._process_reminders",
                side_effect=RuntimeError("boom"),
            ):
                with patch(
                    "app.logic.scheduler.asyncio.sleep", new_callable=AsyncMock
                ) as mock_sleep:
                    call_count = 0

                    async def controlled_sleep(seconds):
                        nonlocal call_count
                        call_count += 1
                        if call_count >= 2:
                            raise asyncio.CancelledError()

                    mock_sleep.side_effect = controlled_sleep

                    await scheduler_loop()

                    # Lock MUST be released even after an error
                    mock_redis.delete.assert_awaited_with(SCHEDULER_LOCK_KEY)
