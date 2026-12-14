"""Delivery channels. Each returns None on success or an error string."""

import logging

import httpx

from app.core.config import settings
from app.core.security import decrypt_secret
from app.services.email_sender.base import OutgoingEmail, SendError

logger = logging.getLogger(__name__)
_http_override: httpx.Client | None = None


def _http() -> httpx.Client:
    return _http_override or httpx.Client(timeout=15)


def send_telegram(chat_id: str | None, text: str) -> str | None:
    if not settings.telegram_bot_token or not chat_id:
        return "Telegram is not configured"
    try:
        r = _http().post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True},
        )
        return None if r.status_code < 400 else f"Telegram error {r.status_code}"
    except httpx.HTTPError as exc:
        return f"Telegram unreachable: {type(exc).__name__}"


def send_discord(webhook_encrypted: str | None, text: str) -> str | None:
    url = decrypt_secret(webhook_encrypted)
    if not url or not url.startswith("https://discord.com/api/webhooks/"):
        return "Discord webhook is not configured"
    try:
        r = _http().post(url, json={"content": text[:1900]})
        return None if r.status_code < 400 else f"Discord error {r.status_code}"
    except httpx.HTTPError as exc:
        return f"Discord unreachable: {type(exc).__name__}"


def send_email_notification(db, user, subject: str, text: str) -> str | None:
    """Notification e-mails go to the user (never to third parties) via their account or system SMTP."""
    from app.services.applications import default_account
    from app.services.email_sender.factory import sender_for
    from app.services.email_sender.smtp import SMTPSender

    to = (user.automation.notification_email if user.automation else None) or user.email
    if settings.smtp_host:
        sender = SMTPSender(
            settings.smtp_host,
            settings.smtp_port,
            settings.smtp_username,
            settings.smtp_password,
            settings.smtp_use_tls,
        )
        from_addr = settings.smtp_from or settings.smtp_username
    else:
        account = default_account(db, user)
        if account is None:
            return "No e-mail account available for notifications"
        sender, from_addr = sender_for(account), account.email_address
    try:
        sender.send(
            OutgoingEmail(sender_email=from_addr, sender_name="AI Job Hunter", to=to, subject=subject, body=text)
        )
    except SendError as exc:
        return str(exc)
    return None
