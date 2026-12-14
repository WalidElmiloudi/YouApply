"""SMTP sender (STARTTLS on 587, implicit TLS on 465)."""

import smtplib
import ssl

from app.services.email_sender.base import OutgoingEmail, SendError, SendResult, build_mime


class SMTPSender:
    provider = "smtp"

    def __init__(
        self,
        host: str,
        port: int,
        username: str | None,
        password: str | None,
        use_tls: bool = True,
        timeout: float = 30.0,
    ) -> None:
        self.host, self.port, self.username, self.password = host, port, username, password
        self.use_tls, self.timeout = use_tls, timeout

    def send(self, message: OutgoingEmail) -> SendResult:
        mime = build_mime(message)
        context = ssl.create_default_context()
        try:
            if self.port == 465:
                server = smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout, context=context)
            else:
                server = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
                if self.use_tls:
                    server.starttls(context=context)
            with server:
                if self.username:
                    server.login(self.username, self.password or "")
                server.send_message(mime)
        except smtplib.SMTPAuthenticationError as exc:
            raise SendError("SMTP authentication failed", retryable=False) from exc
        except smtplib.SMTPRecipientsRefused as exc:
            raise SendError("Recipient address refused", retryable=False) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise SendError(f"SMTP error: {type(exc).__name__}") from exc
        return SendResult(message_id=mime["Message-ID"].strip("<>"), provider=self.provider)
