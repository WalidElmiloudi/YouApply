# Installation

Two ways to run AI Job Hunter: **Docker Compose** (recommended, the full stack) or **local development** (SQLite, no Redis needed).

## 1. Docker Compose

Requirements: Docker 24+ with the Compose plugin.

```bash
git clone https://github.com/WalidElmiloudi/YouApply.git
cd YouApply
cp .env.example .env
```

Edit `.env` and set at least:

| Variable | How to generate |
|---|---|
| `SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `POSTGRES_PASSWORD` | any strong password (keep `DATABASE_URL` consistent if you set it) |

Then:

```bash
docker compose up -d --build
docker compose ps          # every service should become "healthy"
```

| URL | What |
|---|---|
| http://localhost:8080 | Dashboard (`FRONTEND_PORT`) |
| http://localhost:8000/api/v1/docs | API documentation (`BACKEND_PORT`) |

Services: `postgres`, `redis`, `backend` (runs `alembic upgrade head` on start), `worker` (Celery),
`scheduler` (Celery beat), and `frontend` (nginx serving the SPA and proxying `/api`).
Ports are bound to `127.0.0.1` only. Put a TLS reverse proxy (Caddy, Traefik, nginx) in front for remote access.

Uploaded CVs, generated letters and the Excel workbook live in the `app_data` volume (`/data`).

### Demo mode

`DEMO_MODE=true` (the default) uses 12 clearly-labelled sample jobs and a local outbox, so **no real e-mail is
ever sent**. Switch to `DEMO_MODE=false` to read real job sources and to send through connected accounts.

## 2. Local development

Requirements: Python 3.12, Node 20+.

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
RUN_TASKS_INLINE=true uvicorn app.main:app --reload     # SQLite at backend/data/app.db, tables auto-created

# Frontend (second terminal)
cd frontend
npm install
npm run dev                                              # http://localhost:5173, proxies /api to :8000
```

With `RUN_TASKS_INLINE=true` discovery runs inside the API process, so Redis and Celery are not needed.
To try the scheduler locally, start Redis and run:

```bash
celery -A app.tasks.celery_app worker --loglevel=INFO
celery -A app.tasks.celery_app beat --loglevel=INFO
```

### Tests and lint

```bash
cd backend
pytest -q              # all integrations are mocked; no network, no real e-mail
ruff check app tests
cd ../frontend && npm run typecheck
```

### Loading your own CV as the initial profile

```bash
cd backend
python -m scripts.seed_profile --email you@example.com --password 'choose-one' --cv /path/to/your_cv.pdf
```

The CV is copied into the git-ignored `data/` directory. Never commit it.

## Database migrations

```bash
cd backend
alembic upgrade head                                   # apply
alembic revision --autogenerate -m "describe change"   # after editing models
```
