"""Mock sender: writes .eml files to the outbox instead of sending (demo mode and tests)."""

from pathlib import Path

from app.core.config import settings
from app.services.email_sender.base import OutgoingEmail, SendResult, build_mime


class MockSender:
    provider = "mock"

    def __init__(self, outbox: Path | None = None) -> None:
        self.outbox = outbox or settings.generated_dir / "outbox"
        self.sent: list[OutgoingEmail] = []

    def send(self, message: OutgoingEmail) -> SendResult:
        mime = build_mime(message)
        self.outbox.mkdir(parents=True, exist_ok=True)
        message_id = mime["Message-ID"].strip("<>")
        (self.outbox / f"{message_id.split('@')[0]}.eml").write_bytes(mime.as_bytes())
        self.sent.append(message)
        return SendResult(message_id=message_id, provider=self.provider)
