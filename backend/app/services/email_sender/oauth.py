"""OAuth 2.0 helpers for Gmail (Google) and Outlook (Microsoft identity platform)."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
import jwt

from app.core.config import settings
from app.core.security import decrypt_secret, encrypt_secret

PROVIDERS = {
    "gmail": {
        "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "scopes": [
            "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/gmail.compose",
            "openid",
            "email",
        ],
    },
    "outlook": {
        "auth_url": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
        "token_url": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
        "scopes": ["offline_access", "https://graph.microsoft.com/Mail.Send", "https://graph.microsoft.com/User.Read"],
    },
}


class OAuthError(RuntimeError):
    pass


def _client(provider: str) -> tuple[str, str]:
    if provider == "gmail":
        cid, secret = settings.google_client_id, settings.google_client_secret
    else:
        cid, secret = settings.microsoft_client_id, settings.microsoft_client_secret
    if not cid or not secret:
        raise OAuthError(f"{provider} OAuth is not configured on this server (see docs/email_integration.md)")
    return cid, secret


def redirect_uri(provider: str) -> str:
    return f"{settings.public_api_url}{settings.api_prefix}/email-accounts/oauth/{provider}/callback"


def _url(provider: str, key: str) -> str:
    return PROVIDERS[provider][key].format(tenant=settings.microsoft_tenant)


def authorization_url(provider: str, user_id: int) -> str:
    cid, _ = _client(provider)
    state = jwt.encode(
        {"uid": user_id, "p": provider, "exp": datetime.now(UTC) + timedelta(minutes=15)},
        settings.secret_key,
        algorithm="HS256",
    )
    params = {
        "client_id": cid,
        "redirect_uri": redirect_uri(provider),
        "response_type": "code",
        "scope": " ".join(PROVIDERS[provider]["scopes"]),
        "state": state,
    }
    if provider == "gmail":
        params.update(access_type="offline", prompt="consent", include_granted_scopes="true")
    return f"{_url(provider, 'auth_url')}?{urlencode(params)}"


def parse_state(state: str, provider: str) -> int:
    try:
        payload = jwt.decode(state, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise OAuthError("Invalid or expired OAuth state") from exc
    if payload.get("p") != provider:
        raise OAuthError("OAuth state/provider mismatch")
    return int(payload["uid"])


def _store(token: dict) -> tuple[str, datetime]:
    expires_at = datetime.now(UTC) + timedelta(seconds=int(token.get("expires_in", 3600)) - 60)
    return encrypt_secret(json.dumps(token)), expires_at


def exchange_code(provider: str, code: str, http: httpx.Client | None = None) -> tuple[dict, str, datetime]:
    cid, secret = _client(provider)
    client = http or httpx.Client(timeout=30)
    response = client.post(
        _url(provider, "token_url"),
        data={
            "client_id": cid,
            "client_secret": secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri(provider),
        },
    )
    if response.status_code >= 400:
        raise OAuthError("Token exchange failed")
    token = response.json()
    encrypted, expires = _store(token)
    return token, encrypted, expires


def fetch_account_email(provider: str, access_token: str, http: httpx.Client | None = None) -> str:
    client = http or httpx.Client(timeout=30)
    headers = {"Authorization": f"Bearer {access_token}"}
    if provider == "gmail":
        data = client.get("https://gmail.googleapis.com/gmail/v1/users/me/profile", headers=headers).json()
        return data["emailAddress"]
    data = client.get("https://graph.microsoft.com/v1.0/me", headers=headers).json()
    return data.get("mail") or data["userPrincipalName"]


def valid_access_token(account, http: httpx.Client | None = None) -> str:
    """Return a non-expired access token, refreshing (and re-encrypting) when needed."""
    token = json.loads(decrypt_secret(account.secret_encrypted) or "{}")
    if not token:
        raise OAuthError("Account has no stored token; reconnect it")
    expires = account.token_expires_at
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires and expires > datetime.now(UTC) and token.get("access_token"):
        return token["access_token"]
    if not token.get("refresh_token"):
        raise OAuthError("Token expired and no refresh token available; reconnect the account")
    cid, secret = _client(account.provider)
    client = http or httpx.Client(timeout=30)
    response = client.post(
        _url(account.provider, "token_url"),
        data={
            "client_id": cid,
            "client_secret": secret,
            "refresh_token": token["refresh_token"],
            "grant_type": "refresh_token",
        },
    )
    if response.status_code >= 400:
        raise OAuthError("Token refresh failed; reconnect the account")
    fresh = response.json()
    fresh.setdefault("refresh_token", token["refresh_token"])
    account.secret_encrypted, account.token_expires_at = _store(fresh)
    return fresh["access_token"]
