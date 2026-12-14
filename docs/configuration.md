# Configuration

All settings come from environment variables (or `.env`). See `.env.example` for the full list.

## Core

| Variable | Default | Notes |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` refuses to start with the default `SECRET_KEY`. |
| `SECRET_KEY` | — | Signs JWTs. Required in production. |
| `ENCRYPTION_KEY` | derived from `SECRET_KEY` | Fernet key for OAuth tokens, SMTP passwords, API keys and webhooks. Set it explicitly and back it up: losing it makes the stored secrets unreadable. |
| `DATABASE_URL` | SQLite file | `postgresql+psycopg://…` in Docker. |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker and result backend. |
| `DATA_DIR` | `./data` | CVs, generated letters, Excel exports, demo outbox. |
| `DEMO_MODE` | `true` | Sample jobs and mock sender. |
| `RUN_TASKS_INLINE` | `false` | Run discovery without Celery (development). |
| `DISCOVERY_INTERVAL_HOURS` | `6` | Beat schedule for discovery. |
| `FRONTEND_URL` | `http://localhost:5173` | OAuth callbacks redirect here. |
| `PUBLIC_API_URL` | `http://localhost:8000` | Used to build OAuth redirect URIs. |
| `CORS_ORIGINS` | localhost | Comma-separated. |

## Crawling politeness

| Variable | Default |
|---|---|
| `HTTP_USER_AGENT` | `AIJobHunter/1.0 (+self-hosted job search assistant)` |
| `HTTP_MIN_DELAY_SECONDS` | `2` (minimum delay between requests to the same host) |

## AI provider (optional)

The system is fully functional with `LLM_PROVIDER=heuristic` (rules and templates, offline). Each user can
override the provider in **Settings → AI provider**; their key is stored encrypted.

| Provider | Variables |
|---|---|
| `anthropic` | `LLM_API_KEY` (or `ANTHROPIC_API_KEY`), `LLM_MODEL` (default `claude-opus-5-5`) |
| `openai_compatible` | `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` (OpenAI, Ollama, Groq, Mistral…) |

Every AI output is checked against the CV and the job text. Skills, employers or certifications that do not
appear there are discarded, and an e-mail that mentions an unowned skill is rejected for the template version.

## E-mail

* Per-user sending accounts are configured in the UI (Gmail, Outlook, SMTP). See [email_integration.md](email_integration.md).
* `SMTP_*` here is only the **system** mailbox used for notification e-mails to users.

## Notifications

`TELEGRAM_BOT_TOKEN` enables Telegram. Each user enters their own chat id. Discord uses a per-user webhook URL.

## Extra job sources

| Variable | Example |
|---|---|
| `GREENHOUSE_BOARDS` | `acme,another-company` (board tokens from `boards.greenhouse.io/<token>`) |
| `LEVER_BOARDS` | `acme` (from `jobs.lever.co/<company>`) |
| `EXTRA_RSS_FEEDS` | `https://example.com/jobs.rss` |

Lists accept comma-separated values or a JSON array.

## Per-user settings (UI)

Preferences (fields, seniority, countries, cities, exclusions, matching weights, languages), sending mode,
daily limit, company cool-down, notification thresholds and channels, and data retention are stored per user.
