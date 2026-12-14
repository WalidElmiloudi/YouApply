# Architecture — AI Job Hunter

AI Job Hunter is a multi-user platform that discovers job offers, scores them against a
candidate's CV, researches the hiring company, prepares personalised applications and
tracks everything in a dashboard and an Excel workbook.

## 1. High-level view

```
┌──────────────┐   HTTPS/JSON   ┌────────────────────────────┐
│ React SPA    │ ─────────────▶ │ FastAPI (backend/app)      │
│ (frontend/)  │ ◀───────────── │  api/  → services/ → models│
└──────────────┘                └─────────┬──────────────────┘
                                          │ SQLAlchemy
                     ┌────────────────────┼──────────────────────┐
                     ▼                    ▼                      ▼
              ┌────────────┐      ┌──────────────┐       ┌──────────────┐
              │ PostgreSQL │      │ Redis        │◀──────│ Celery worker│
              └────────────┘      │ (broker)     │       │ + beat       │
                                  └──────────────┘       └──────┬───────┘
                                                                │ httpx
                               ┌────────────────────────────────┼──────────────────┐
                               ▼                ▼               ▼                  ▼
                        Job source APIs   Company websites   LLM provider   Gmail / Graph / SMTP
                        (Remotive, …)     (robots.txt-aware) (optional)     Telegram / Discord
```

* **API process** (`uvicorn app.main:app`) serves REST endpoints under `/api/v1`, OpenAPI docs
  at `/docs`, and health at `/health`.
* **Worker** (`celery -A app.tasks.celery_app worker`) runs discovery, matching, contact
  research, notifications, Excel synchronisation and approved email sending.
* **Scheduler** (`celery -A app.tasks.celery_app beat`) triggers the periodic tasks.
* The API can also run every pipeline synchronously (`POST /discovery/run?sync=true`), which
  keeps local development and demo mode working without Redis.

## 2. Backend layout

| Package | Responsibility |
|---|---|
| `app/core` | Settings, database session, security (bcrypt, JWT, Fernet), dependencies, logging with secret redaction |
| `app/models` | SQLAlchemy 2.0 ORM models (one module per aggregate) |
| `app/schemas` | Pydantic request/response models |
| `app/api` | Thin routers: validation, authorisation, delegation to services |
| `app/services/llm` | Provider-neutral LLM layer: `heuristic` (offline, default), `anthropic`, `openai_compatible` (OpenAI, Ollama, Groq, Mistral, …) |
| `app/services/cv_parser` | PDF/DOCX text extraction, rule-based section parser, optional LLM enrichment with anti-hallucination validation |
| `app/services/job_discovery` | Source adapter interface, registry, adapters, normalisation, location/remote eligibility, de-duplication |
| `app/services/job_matching` | Skill taxonomy, job requirement analysis, weighted scoring, explanations |
| `app/services/company_research` | Company record, website/domain resolution, public description |
| `app/services/contact_discovery` | Public recruitment emails from job text and the company's own site, with provenance |
| `app/services/email_generator` | Language selection, FR/EN/AR personalised emails, PDF cover letters |
| `app/services/email_sender` | Senders (Gmail OAuth, Microsoft Graph OAuth, SMTP, mock) and the approval / limits / retry workflow |
| `app/services/notifications` | In-app, email, Telegram, Discord channels; immediate and digest modes |
| `app/services/excel_export` | `AI_Job_Applications.xlsx` two-way sync and CSV export |
| `app/tasks` | Celery app and task wrappers around services |

Rule: routers never contain business logic, services never import FastAPI.

## 3. Data model

```
users 1─1 candidate_profiles 1─* candidate_skills
users 1─* cv_documents
users 1─1 job_preferences
users 1─1 automation_settings
users 1─* email_accounts            (secrets encrypted with Fernet)
job_sources 1─* job_offers *─1 companies 1─* hr_contacts
users 1─* job_matches *─1 job_offers           (unique user_id+job_id)
users 1─* applications *─1 job_offers          (unique user_id+job_id → no duplicate applications)
applications 1─* email_drafts
applications 1─* application_events            (audit trail)
users 1─* notifications
```

* Job offers and companies from public sources are **shared** (they are public data and this
  avoids re-fetching per user). Offers imported manually carry `owner_user_id` and are visible
  only to their owner.
* Everything personal (profile, CVs, matches, applications, contacts used, notifications,
  credentials) is keyed by `user_id`, and every query in the API is filtered by the
  authenticated user. Tests check this isolation explicitly.
* Every job keeps `source_id`, `url` and `apply_url`. Every company field and HR contact keeps a
  `source_url` and retrieval date.

## 4. Key flows

### Discovery
1. `DiscoveryService` builds a `SearchQuery` from all users' preferences.
2. Each enabled adapter (`JobSourceAdapter.fetch(query)`) returns `NormalizedJob` objects.
   Adapters use `PoliteHttpClient`: it checks robots.txt, applies a per-host delay and caches
   responses, and it does not attempt CAPTCHAs or log-ins.
3. `location.classify()` derives `work_arrangement`, `remote_scope` (`worldwide`, `region`,
   `country`, `morocco`, `onsite`, `unknown`), eligible countries and timezone constraints.
4. Jobs are de-duplicated by `(source, external_id)` and by a content fingerprint
   (normalised company + title + city), then upserted.

### Matching
`JobAnalyzer` extracts required/preferred skills, years of experience, education level,
seniority and languages (rules + optional LLM). `MatchScorer` computes six weighted components
(skills 35, experience 20, education 10, title 15, location 10, languages 10; weights are
configurable per user). Eligibility is a deterministic gate: when a job is not open to the
candidate's country, the score is capped and the match is flagged `eligible=false`. A single
missing preferred skill never rejects a job.

### Applications
`ApplicationService.prepare()` selects the language, generates the subject and body (the LLM if
configured, else the template engine), validates that every skill it claims is in the
candidate's profile, optionally renders a cover-letter PDF, and stores an `EmailDraft`.

The send modes are:

| Mode | Behaviour |
|---|---|
| `draft` | Drafts only. Sending requires a manual approve + send. |
| `approval` (default) | Drafts are `pending_approval` and the user is notified. Nothing is sent until the user approves. |
| `auto` | Requires an explicit consent timestamp and rules (minimum score, verified direct email only). Daily limits and company cool-downs still apply. |

The sender rejects any application without `approved_at`. Duplicate applications are prevented
by the unique `(user_id, job_id)` constraint and by a per-company cool-down.

### Excel
`ExcelSyncService` writes `data/exports/user_<id>/AI_Job_Applications.xlsx`. A hidden `_sync`
sheet stores the last values written for the user-editable columns. On each sync, values the
user changed in Excel are imported into the database first, so manual edits always take
precedence over generated data. The workbook is then regenerated with filters, frozen header
rows, conditional formatting on scores, hyperlinks and date formats.

## 5. LLM abstraction

```python
class LLMProvider(Protocol):
    def complete_text(self, system: str, prompt: str, max_tokens: int = ...) -> str | None
    def complete_json(self, system: str, prompt: str, schema: dict) -> dict | None
    def embed(self, texts: list[str]) -> list[list[float]] | None
```

* `heuristic` returns `None`, and callers fall back to deterministic logic. The platform is
  fully functional with no API key.
* `anthropic` uses the official `anthropic` SDK with JSON-schema structured outputs
  (default model `claude-opus-5-5`).
* `openai_compatible` calls any `/chat/completions` + `/embeddings` endpoint (OpenAI, Ollama,
  Groq, Mistral, LM Studio).
* Users choose a provider, model and key in Settings. Keys are encrypted at rest.
* All LLM output that becomes candidate-facing content is validated against the CV: skills and
  certifications not present in the profile are removed.

## 6. Security

bcrypt password hashing, short-lived JWT access tokens, and Fernet encryption (key derived
from `ENCRYPTION_KEY`) for OAuth tokens, SMTP passwords, LLM keys and webhook URLs. Uploads are
limited by type and size, checked by magic bytes and stored under random names. CORS has an
allow-list. Logs redact secrets. Users can delete their account and export their data.
See [security.md](security.md).

## 7. Deployment

`docker-compose.yml` runs `postgres`, `redis`, `backend` (runs migrations, then uvicorn),
`worker`, `scheduler` and `frontend` (nginx serving the built SPA and proxying `/api`). All
services have health checks. See [installation.md](installation.md).
