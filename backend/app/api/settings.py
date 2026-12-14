"""Automation, notification, LLM and e-mail account settings."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.core.config import settings as app_settings
from app.core.database import utcnow
from app.core.deps import DB, CurrentUser
from app.core.security import encrypt_secret
from app.models import EmailAccount, User
from app.schemas.common import AutomationIn, AutomationOut, EmailAccountOut, LLMSettingsIO, SMTPAccountIn
from app.services.email_sender import oauth
from app.services.email_sender.base import OutgoingEmail, SendError
from app.services.email_sender.factory import sender_for
from app.services.email_sender.smtp import normalize_credentials
from app.services.profile_service import ensure_user_defaults

router = APIRouter(tags=["settings"])


def _automation_out(user: User) -> AutomationOut:
    a = user.automation
    out = AutomationOut.model_validate(a)
    out.discord_configured = bool(a.discord_webhook_encrypted)
    return out


@router.get("/settings/automation", response_model=AutomationOut)
def get_automation(user: CurrentUser, db: DB):
    ensure_user_defaults(db, user)
    db.commit()
    db.refresh(user)
    return _automation_out(user)


@router.put("/settings/automation", response_model=AutomationOut)
def update_automation(payload: AutomationIn, user: CurrentUser, db: DB):
    ensure_user_defaults(db, user)
    db.refresh(user)
    a = user.automation
    data = payload.model_dump(exclude_unset=True)
    confirm = data.pop("confirm_auto_send", False)
    if data.get("send_mode") == "auto" and a.send_mode != "auto":
        if not confirm:
            raise HTTPException(422, "Approved automation mode requires explicit confirmation (confirm_auto_send=true)")
        a.auto_send_consent_at = utcnow()
    if data.get("send_mode") in ("draft", "approval"):
        a.auto_send_consent_at = None  # leaving auto mode withdraws consent
    if "discord_webhook_url" in data:
        url = data.pop("discord_webhook_url")
        if url and not url.startswith("https://discord.com/api/webhooks/"):
            raise HTTPException(422, "Invalid Discord webhook URL")
        a.discord_webhook_encrypted = encrypt_secret(url) if url else None
    for key, value in data.items():
        setattr(a, key, value)
    db.commit()
    return _automation_out(user)


@router.get("/settings/llm", response_model=LLMSettingsIO)
def get_llm(user: CurrentUser, db: DB):
    ensure_user_defaults(db, user)
    db.commit()
    db.refresh(user)
    a = user.automation
    return LLMSettingsIO(
        provider=a.llm_provider or app_settings.llm_provider,
        model=a.llm_model,
        base_url=a.llm_base_url,
        api_key_set=bool(a.llm_api_key_encrypted),
    )


@router.put("/settings/llm", response_model=LLMSettingsIO)
def update_llm(payload: LLMSettingsIO, user: CurrentUser, db: DB):
    ensure_user_defaults(db, user)
    db.refresh(user)
    a = user.automation
    a.llm_provider, a.llm_model, a.llm_base_url = payload.provider, payload.model or None, payload.base_url or None
    if payload.api_key is not None:
        a.llm_api_key_encrypted = encrypt_secret(payload.api_key) if payload.api_key else None
    db.commit()
    return LLMSettingsIO(
        provider=a.llm_provider, model=a.llm_model, base_url=a.llm_base_url, api_key_set=bool(a.llm_api_key_encrypted)
    )


# --- E-mail accounts ----------------------------------------------------------
@router.get("/email-accounts", response_model=list[EmailAccountOut])
def list_accounts(user: CurrentUser, db: DB):
    if app_settings.demo_mode:  # the simulated mailbox exists from the start in demo mode
        from app.services.applications import default_account

        default_account(db, user)
        db.commit()
    return list(db.scalars(select(EmailAccount).where(EmailAccount.user_id == user.id)))


@router.get("/email-accounts/providers")
def providers(user: CurrentUser) -> dict:
    return {
        "gmail": bool(app_settings.google_client_id),
        "outlook": bool(app_settings.microsoft_client_id),
        "smtp": True,
        "mock": app_settings.demo_mode,
    }


def _make_default(db, user: User, account: EmailAccount) -> None:
    for other in db.scalars(select(EmailAccount).where(EmailAccount.user_id == user.id)):
        other.is_default = other.id == account.id


@router.post("/email-accounts/smtp", response_model=EmailAccountOut, status_code=201)
def add_smtp(payload: SMTPAccountIn, user: CurrentUser, db: DB):
    account = db.scalar(
        select(EmailAccount).where(
            EmailAccount.user_id == user.id,
            EmailAccount.provider == "smtp",
            EmailAccount.email_address == payload.email_address,
        )
    )
    if account is None:
        account = EmailAccount(user_id=user.id, provider="smtp", email_address=payload.email_address)
        db.add(account)
    account.display_name = payload.display_name
    account.smtp_host, account.smtp_port = payload.smtp_host, payload.smtp_port
    username, password = normalize_credentials(
        payload.smtp_host, payload.email_address, payload.smtp_username, payload.smtp_password
    )
    account.smtp_host = payload.smtp_host.strip()
    account.smtp_username, account.smtp_use_tls = username, payload.smtp_use_tls
    account.secret_encrypted = encrypt_secret(password)
    account.status = "connected"
    db.flush()
    _make_default(db, user, account)
    db.commit()
    return account


@router.post("/email-accounts/mock", response_model=EmailAccountOut, status_code=201)
def add_mock(user: CurrentUser, db: DB):
    if not app_settings.demo_mode:
        raise HTTPException(403, "The demo outbox is only available in demo mode")
    account = db.scalar(select(EmailAccount).where(EmailAccount.user_id == user.id, EmailAccount.provider == "mock"))
    if account is None:
        account = EmailAccount(user_id=user.id, provider="mock", email_address=user.email, display_name=user.full_name)
        db.add(account)
        db.flush()
    _make_default(db, user, account)
    db.commit()
    return account


@router.get("/email-accounts/oauth/{provider}/start")
def oauth_start(provider: str, user: CurrentUser) -> dict:
    if provider not in oauth.PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    try:
        return {"authorization_url": oauth.authorization_url(provider, user.id)}
    except oauth.OAuthError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/email-accounts/oauth/{provider}/callback", include_in_schema=False)
def oauth_callback(provider: str, db: DB, code: str | None = None, state: str | None = None, error: str | None = None):
    target = f"{app_settings.frontend_url}/settings?tab=email"
    if error or not code or not state or provider not in oauth.PROVIDERS:
        return RedirectResponse(f"{target}&oauth=error")
    try:
        user_id = oauth.parse_state(state, provider)
        token, encrypted, expires = oauth.exchange_code(provider, code)
        address = oauth.fetch_account_email(provider, token["access_token"])
    except (oauth.OAuthError, KeyError, ValueError):
        return RedirectResponse(f"{target}&oauth=error")
    user = db.get(User, user_id)
    if user is None:
        return RedirectResponse(f"{target}&oauth=error")
    account = db.scalar(
        select(EmailAccount).where(
            EmailAccount.user_id == user.id, EmailAccount.provider == provider, EmailAccount.email_address == address
        )
    )
    if account is None:
        account = EmailAccount(user_id=user.id, provider=provider, email_address=address, display_name=user.full_name)
        db.add(account)
    account.secret_encrypted, account.token_expires_at, account.status = encrypted, expires, "connected"
    db.flush()
    _make_default(db, user, account)
    db.commit()
    return RedirectResponse(f"{target}&oauth=connected")


@router.post("/email-accounts/{account_id}/default", response_model=EmailAccountOut)
def set_default(account_id: int, user: CurrentUser, db: DB):
    account = db.get(EmailAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(404, "Account not found")
    _make_default(db, user, account)
    db.commit()
    return account


@router.post("/email-accounts/{account_id}/test")
def test_account(account_id: int, user: CurrentUser, db: DB) -> dict:
    """Send a test message to yourself (never to a third party)."""
    account = db.get(EmailAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(404, "Account not found")
    try:
        result = sender_for(account).send(
            OutgoingEmail(
                sender_email=account.email_address,
                sender_name=account.display_name or user.full_name,
                to=account.email_address,
                subject="AI Job Hunter — test e-mail",
                body="Your e-mail account is connected correctly.",
            )
        )
    except SendError as exc:
        account.status = "error"
        db.commit()
        raise HTTPException(400, f"Test failed: {exc}") from exc
    db.commit()
    return {"ok": True, "message_id": result.message_id}


@router.delete("/email-accounts/{account_id}", status_code=204)
def delete_account(account_id: int, user: CurrentUser, db: DB) -> None:
    account = db.get(EmailAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(404, "Account not found")
    db.delete(account)
    db.commit()
