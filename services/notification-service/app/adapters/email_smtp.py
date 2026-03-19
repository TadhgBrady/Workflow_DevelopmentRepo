"""Email adapter — sends via async SMTP.

Uses ``aiosmtplib`` for non-blocking SMTP delivery with TLS support.
"""

import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import aiosmtplib

from ..schemas import SendResult
from .base import MessageAdapter

logger = logging.getLogger(__name__)


class EmailSmtpAdapter(MessageAdapter):
    """Sends email via SMTP (async).

    Config keys:
        smtp_host: SMTP server hostname
        smtp_port: SMTP server port (587 for TLS, 1025 for Mailhog)
        smtp_username: Login username (empty string to skip auth)
        smtp_password: Login password
        from_email: Sender email address
        from_name: Sender display name
        use_tls: Whether to use STARTTLS (bool)
    """

    def __init__(self, config: dict) -> None:
        self.host = config.get("smtp_host", "localhost")
        self.port = int(config.get("smtp_port", 587))
        self.username = config.get("smtp_username", "")
        self.password = config.get("smtp_password", "")
        self.from_email = config.get("from_email", "noreply@example.com")
        self.from_name = config.get("from_name", "CRM Calendar")
        self.use_tls = config.get("use_tls", False)

    async def send(
        self,
        to: str,
        subject: str | None,
        body: str,
        template_vars: dict | None = None,
        template_name: str | None = None,
    ) -> SendResult:
        if (
            not to
            or "@" not in to
            or len(to) < 5
            or to.startswith("@")
            or to.endswith("@")
        ):
            return SendResult(
                success=False,
                action="failed",
                error=f"Invalid email address: {to}",
            )

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject or "Notification"
        msg["From"] = f"{self.from_name} <{self.from_email}>"
        msg["To"] = to

        # Plain-text fallback
        msg.attach(MIMEText(body, "plain"))
        # HTML version (body is expected to contain HTML when templates are used)
        msg.attach(MIMEText(body, "html"))

        try:
            smtp = aiosmtplib.SMTP(
                hostname=self.host,
                port=self.port,
                use_tls=False,  # We use STARTTLS below if configured
            )
            await smtp.connect()
            if self.use_tls:
                await smtp.starttls()
            if self.username:
                await smtp.login(self.username, self.password)

            await smtp.send_message(msg)
            await smtp.quit()

            # Extract message ID from SMTP response
            message_id = msg.get("Message-ID", "")

            logger.info("Email sent to %s (message_id=%s)", to, message_id)
            return SendResult(
                success=True,
                action="sent",
                message_id=message_id,
            )
        except (aiosmtplib.SMTPException, OSError) as exc:
            logger.error("SMTP send failed to %s: %s", to, exc)
            return SendResult(
                success=False,
                action="failed",
                error=str(exc),
            )

    def get_channel_name(self) -> str:
        return "email"
