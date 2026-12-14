"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import applications, auth, jobs, misc, profile
from app.api import settings as settings_routes
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.logging import configure_logging


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    settings.ensure_dirs()
    if settings.database_url.startswith("sqlite"):
        import app.models  # noqa: F401 - register tables

        Base.metadata.create_all(engine)  # local dev; PostgreSQL uses Alembic migrations
    if settings.is_production and settings.secret_key.startswith("change-me"):
        raise RuntimeError("SECRET_KEY must be set in production")
    with SessionLocal() as db:
        from app.services.job_discovery.service import sync_sources

        sync_sources(db)
        db.commit()
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Discover jobs, match them to your CV, prepare personalised applications and track everything.",
    lifespan=lifespan,
    docs_url="/docs",
    openapi_url=f"{settings.api_prefix}/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
)

for module in (auth, profile, jobs, applications, settings_routes, misc):
    app.include_router(module.router, prefix=settings.api_prefix)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.get("/health", tags=["health"])
def health() -> dict:
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok", "demo_mode": settings.demo_mode}


@app.get(f"{settings.api_prefix}/config", tags=["health"])
def public_config() -> dict:
    return {"app_name": settings.app_name, "demo_mode": settings.demo_mode, "api_prefix": settings.api_prefix}
