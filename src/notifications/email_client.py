#Responsible for sending asynchronous email messages via SMTP

import logging
from email.message import EmailMessage

import aiosmtplib

from src.core.config import settings

logger = logging.getLogger(__name__)

async def send_email(to_email: str, subject: str, body: str) -> None:
    if not settings.smtp_host:
        logger.info("SMTP not configured. Skipping email to %s | Subject: %s | Body: %s", to_email, subject, body)
        return

    message = EmailMessage()
    message["From"] = settings.smtp_from_email
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)

    try:
        await aiosmtplib.send(
            message,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_user or None,
            password=settings.smtp_password or None,
            start_tls=settings.smtp_use_tls,
            timeout=10,
        )
    except Exception:
        logger.exception("Failed to send email to %s with subject '%s'.", to_email, subject)