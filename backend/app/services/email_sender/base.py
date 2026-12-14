"""Outgoing message model, MIME building and the sender interface."""

import mimetypes
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from typing import Protocol


@dataclass
class Attachment:
    path: Path
    filename: str


@dataclass
class OutgoingEmail:
    sender_email: str
    sender_name: str
    to: str
    subject: str
    body: str
    attachments: list[Attachment] = field(default_factory=list)
    reply_to: str | None = None


@dataclass
class SendResult:
    message_id: str
    provider: str


class SendError(RuntimeError):
    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class EmailSender(Protocol):
    provider: str

    def send(self, message: OutgoingEmail) -> SendResult: ...


def build_mime(message: OutgoingEmail) -> EmailMessage:
    mime = EmailMessage()
    mime["From"] = formataddr((message.sender_name, message.sender_email))
    mime["To"] = message.to
    mime["Subject"] = message.subject
    domain = message.sender_email.split("@")[-1] if "@" in message.sender_email else "localhost"
    mime["Message-ID"] = make_msgid(domain=domain)
    if message.reply_to:
        mime["Reply-To"] = message.reply_to
    mime.set_content(message.body)
    for attachment in message.attachments:
        ctype, _ = mimetypes.guess_type(attachment.filename)
        maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
        mime.add_attachment(
            attachment.path.read_bytes(), maintype=maintype, subtype=subtype, filename=attachment.filename
        )
    return mime
