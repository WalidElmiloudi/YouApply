"""Gmail API and Microsoft Graph senders (OAuth)."""

import base64

import httpx

from app.services.email_sender.base import OutgoingEmail, SendError, SendResult, build_mime
from app.services.email_sender.oauth import OAuthError, valid_access_token


class GmailSender:
    provider = "gmail"

    def __init__(self, account, http: httpx.Client | None = None) -> None:
        self.account, self.http = account, http or httpx.Client(timeout=60)

    def _raw(self, message: OutgoingEmail) -> str:
        return base64.urlsafe_b64encode(build_mime(message).as_bytes()).decode()

    def _token(self) -> str:
        try:
            return valid_access_token(self.account, self.http)
        except OAuthError as exc:
            raise SendError(str(exc), retryable=False) from exc

    def send(self, message: OutgoingEmail) -> SendResult:
        response = self.http.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={"Authorization": f"Bearer {self._token()}"},
            json={"raw": self._raw(message)},
        )
        if response.status_code >= 400:
            raise SendError(
                f"Gmail API error {response.status_code}",
                retryable=response.status_code >= 500 or response.status_code == 429,
            )
        return SendResult(message_id=response.json().get("id", ""), provider=self.provider)

    def save_draft(self, message: OutgoingEmail) -> str:
        response = self.http.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/drafts",
            headers={"Authorization": f"Bearer {self._token()}"},
            json={"message": {"raw": self._raw(message)}},
        )
        if response.status_code >= 400:
            raise SendError(f"Gmail API error {response.status_code}")
        return response.json().get("id", "")


class OutlookSender:
    provider = "outlook"

    def __init__(self, account, http: httpx.Client | None = None) -> None:
        self.account, self.http = account, http or httpx.Client(timeout=60)

    def send(self, message: OutgoingEmail) -> SendResult:
        try:
            token = valid_access_token(self.account, self.http)
        except OAuthError as exc:
            raise SendError(str(exc), retryable=False) from exc
        payload = {
            "message": {
                "subject": message.subject,
                "body": {"contentType": "Text", "content": message.body},
                "toRecipients": [{"emailAddress": {"address": message.to}}],
                "attachments": [
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "name": a.filename,
                        "contentBytes": base64.b64encode(a.path.read_bytes()).decode(),
                    }
                    for a in message.attachments
                ],
            },
            "saveToSentItems": True,
        }
        response = self.http.post(
            "https://graph.microsoft.com/v1.0/me/sendMail", headers={"Authorization": f"Bearer {token}"}, json=payload
        )
        if response.status_code >= 400:
            raise SendError(
                f"Microsoft Graph error {response.status_code}",
                retryable=response.status_code >= 500 or response.status_code == 429,
            )
        return SendResult(message_id=response.headers.get("request-id", ""), provider=self.provider)
