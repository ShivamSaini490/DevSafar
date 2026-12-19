import logging
from datetime import datetime
from email.message import EmailMessage
from typing import Protocol

import aiosmtplib

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import redact_exception_message
from app.services.email_templates import password_reset_email, welcome_email

logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    async def send_welcome_email(
        self, *, recipient: str, name: str, created_at: datetime
    ) -> None: ...

    async def send_password_reset_otp(
        self, *, recipient: str, code: str, expires_at: datetime
    ) -> None: ...

    async def send_email_change_otp(
        self, *, recipient: str, code: str, expires_at: datetime
    ) -> None: ...


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def send_welcome_email(self, *, recipient: str, name: str, created_at: datetime) -> None:
        template = welcome_email(name, created_at)
        await self._send(recipient, template.subject, template.text, template.html)

    async def send_password_reset_otp(
        self, *, recipient: str, code: str, expires_at: datetime
    ) -> None:
        template = password_reset_email(code, expires_at)
        await self._send(recipient, template.subject, template.text, template.html)

    async def send_email_change_otp(
        self, *, recipient: str, code: str, expires_at: datetime
    ) -> None:
        await self._send(
            recipient,
            "Confirm your new DevSafar email",
            f"{code}\nExpires at: {expires_at.isoformat()}\n"
            "Ignore this email if you did not request this change.",
        )

    async def _send(self, recipient: str, subject: str, text: str, html: str | None = None) -> None:
        settings = self.settings
        if not settings.smtp_host or not settings.smtp_from_email:
            raise AppError(503, "email_unavailable", "Email delivery is not configured.")
        message = EmailMessage()
        message["From"] = settings.smtp_from_email
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(text)
        if html is not None:
            message.add_alternative(html, subtype="html")
        await aiosmtplib.send(
            message,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username,
            password=settings.smtp_password.get_secret_value() if settings.smtp_password else None,
            use_tls=settings.smtp_use_implicit_tls,
            start_tls=settings.smtp_start_tls,
            timeout=settings.smtp_timeout_seconds,
        )


class DevelopmentOtpEmailFallback:
    async def send_welcome_email(self, *, recipient: str, name: str, created_at: datetime) -> None:
        logger.info("Welcome email skipped")

    async def send_password_reset_otp(
        self, *, recipient: str, code: str, expires_at: datetime
    ) -> None:
        del recipient, code, expires_at
        logger.info("OTP email skipped")

    async def send_email_change_otp(
        self, *, recipient: str, code: str, expires_at: datetime
    ) -> None:
        del recipient, code, expires_at
        logger.info("Email change OTP skipped")


def build_email_sender(settings: Settings) -> EmailSender:
    if settings.smtp_host and settings.smtp_from_email:
        return SmtpEmailSender(settings)
    if settings.environment == "development" and settings.dev_otp_email_fallback_enabled:
        return DevelopmentOtpEmailFallback()
    return SmtpEmailSender(settings)


async def send_welcome_email_safely(
    sender: EmailSender, *, recipient: str, name: str, created_at: datetime, request_id: str
) -> None:
    try:
        await sender.send_welcome_email(recipient=recipient, name=name, created_at=created_at)
    except Exception as exc:
        # SMTP exceptions may contain customer data or credentials.
        logger.warning(
            "Welcome email delivery failed",
            extra={"error_type": type(exc).__name__, "request_id": request_id},
        )


async def send_password_reset_otp_safely(
    sender: EmailSender,
    *,
    recipient: str,
    code: str,
    expires_at: datetime,
    request_id: str,
    settings: Settings,
) -> None:
    """Deliver an OTP after the response without exposing delivery failures publicly."""
    try:
        await sender.send_password_reset_otp(
            recipient=recipient,
            code=code,
            expires_at=expires_at,
        )
    except Exception as exc:
        logger.warning(
            "OTP email delivery failed",
            extra={
                "error_type": type(exc).__name__,
                "request_id": request_id,
                "error_message": redact_exception_message(
                    exc,
                    secret_values=(
                        *settings.redaction_secret_values(),
                        recipient,
                        code,
                    ),
                ),
            },
        )


async def send_email_change_otp_safely(
    sender: EmailSender,
    *,
    recipient: str,
    code: str,
    expires_at: datetime,
    request_id: str,
    settings: Settings,
) -> None:
    try:
        await sender.send_email_change_otp(
            recipient=recipient,
            code=code,
            expires_at=expires_at,
        )
    except Exception as exc:
        logger.warning(
            "Email change OTP delivery failed",
            extra={
                "error_type": type(exc).__name__,
                "request_id": request_id,
                "error_message": redact_exception_message(
                    exc,
                    secret_values=(
                        *settings.redaction_secret_values(),
                        recipient,
                        code,
                    ),
                ),
            },
        )
