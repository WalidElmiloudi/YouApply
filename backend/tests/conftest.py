"""Shared fixtures. Environment is configured before the app is imported."""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ajh-tests-"))
os.environ.update(
    DATABASE_URL=f"sqlite:///{_TMP / 'test.db'}",
    DATA_DIR=str(_TMP / "data"),
    DEMO_MODE="true",
    RUN_TASKS_INLINE="true",
    ENVIRONMENT="test",
    SECRET_KEY="test-secret-key-for-unit-tests-only-1234",
    LLM_PROVIDER="heuristic",
    SMTP_HOST="",
    TELEGRAM_BOT_TOKEN="",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.config import settings  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.services.email_sender import factory as sender_factory  # noqa: E402
from app.services.email_sender.mock import MockSender  # noqa: E402
from tests.samples import SAMPLE_CV_TEXT_FR, make_docx_cv, make_pdf_cv  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    from app.api import auth as auth_routes

    auth_routes._attempts.clear()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    settings.ensure_dirs()
    yield
    sender_factory.set_sender_override(None)


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def mock_sender(tmp_path):
    sender = MockSender(outbox=tmp_path / "outbox")
    sender_factory.set_sender_override(sender)
    return sender


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def register(client, email: str = "candidate@example.com", password: str = "s3cretpass") -> dict:
    client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": "Test User"})
    token = client.post("/api/v1/auth/login", data={"username": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth(client):
    return register(client)


@pytest.fixture
def cv_pdf() -> bytes:
    return make_pdf_cv(SAMPLE_CV_TEXT_FR)


@pytest.fixture
def cv_docx() -> bytes:
    return make_docx_cv(SAMPLE_CV_TEXT_FR)


@pytest.fixture
def onboarded(client, auth, cv_pdf):
    """A user with a parsed CV and demo jobs discovered and matched."""
    r = client.post("/api/v1/profile/cv", files={"file": ("cv.pdf", cv_pdf, "application/pdf")}, headers=auth)
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/discovery/run?sync=true", headers=auth)
    assert r.status_code == 200, r.text
    return auth
