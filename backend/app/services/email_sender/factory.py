"""Pick the sender implementation for an e-mail account."""

from app.core.security import decrypt_secret
from app.models import EmailAccount
from app.services.email_sender.api_senders import GmailSender, OutlookSender
from app.services.email_sender.mock import MockSender
from app.services.email_sender.smtp import SMTPSender

_override = None  # tests inject a sender here


def set_sender_override(sender) -> None:
    global _override
    _override = sender


def sender_for(account: EmailAccount):
    if _override is not None:
        return _override
    if account.provider == "gmail":
        return GmailSender(account)
    if account.provider == "outlook":
        return OutlookSender(account)
    if account.provider == "smtp":
        return SMTPSender(
            account.smtp_host or "",
            account.smtp_port or 587,
            account.smtp_username,
            decrypt_secret(account.secret_encrypted),
            account.smtp_use_tls,
        )
    return MockSender()
