#Responsible for initializing Firebase Admin SDK and sending mobile push notifications via Firebase Cloud Messaging

import asyncio
import logging
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, messaging

from src.core.config import settings

logger = logging.getLogger(__name__)
_firebase_initialized = False

def _ensure_firebase_initialized() -> bool:
    global _firebase_initialized

    if _firebase_initialized:
        return True

    cred_path = settings.firebase_credentials_path
    if not cred_path or not Path(cred_path).is_file():
        return False

    if not firebase_admin._apps:
        cred = credentials.Certificate(cred_path)
        firebase_admin.initialize_app(cred)

    _firebase_initialized = True

    return True

async def send_push(push_token: str | None, title: str, body: str, data: dict[str, str] | None = None) -> None:
    if not push_token:
        return

    if not _ensure_firebase_initialized():
        logger.info("Firebase not configured. Skipping push to token '%s...' | Title: %s | Body: %s", push_token[:12], title, body)
        return

    message = messaging.Message(
        notification=messaging.Notification(title=title, body=body),
        data=data or {},
        token=push_token,
    )

    try:
        await asyncio.to_thread(messaging.send, message)
    except Exception:
        logger.exception("Failed to send push notification with title '%s'.", title)