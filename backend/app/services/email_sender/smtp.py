"""SMTP sender (STARTTLS on 587, implicit TLS on 465)."""

import re
import smtplib
import ssl

from app.services.email_sender.base import OutgoingEmail, SendError, SendResult, build_mime

# Providers whose SMTP login is always the full e-mail address, and whose app passwords are shown with spaces.
ADDRESS_LOGIN_HOSTS = (
    "smtp.gmail.com",
    "smtp.googlemail.com",
    "smtp.office365.com",
    "smtp-mail.outlook.com",
    "smtp.mail.yahoo.com",
    "smtp.mail.me.com",
)


def normalize_credentials(host: str, email_address: str, username: str | None, password: str | None) -> tuple[str, str]:
    """Fix the usual mistakes: empty or partial username, app password pasted with spaces."""
    host = (host or "").strip().lower()
    username = (username or "").strip()
    password = (password or "").strip()
    if not username or (host in ADDRESS_LOGIN_HOSTS and "@" not in username):
        username = email_address.strip()
    if host in ("smtp.gmail.com", "smtp.googlemail.com"):
        password = re.sub(r"\s+", "", password)  # "abcd efgh ijkl mnop" → "abcdefghijklmnop"
    return username, password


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
        stage = "connect"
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
                    stage = "login"
                    server.login(self.username, self.password or "")
                stage = "send"
                server.send_message(mime)
        except smtplib.SMTPAuthenticationError as exc:
            raise SendError(
                "Login refused: check the username (your full e-mail address) and the password "
                "(Gmail and Outlook need an app password)",
                retryable=False,
            ) from exc
        except smtplib.SMTPServerDisconnected as exc:
            if stage == "login":  # Gmail drops the connection for an unknown username instead of answering
                raise SendError(
                    "The server closed the connection during login: the username must be your full e-mail address",
                    retryable=False,
                ) from exc
            raise SendError(f"The SMTP server closed the connection ({stage})") from exc
        except smtplib.SMTPRecipientsRefused as exc:
            raise SendError("Recipient address refused", retryable=False) from exc
        except (smtplib.SMTPException, OSError) as exc:
            if stage == "connect":
                raise SendError(
                    f"Cannot reach {self.host}:{self.port} ({type(exc).__name__}): check host and port"
                ) from exc
            raise SendError(f"SMTP error during {stage}: {type(exc).__name__}") from exc
        return SendResult(message_id=mime["Message-ID"].strip("<>"), provider=self.provider)
