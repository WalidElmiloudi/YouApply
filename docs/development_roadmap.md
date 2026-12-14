# Development Roadmap & Checklist

Status legend: ✅ done · 🟡 partial / limited · ⏳ planned

## Phase 1 — Foundation
- ✅ Repository layout, `.gitignore`, `.env.example`, licence
- ✅ FastAPI app, settings, SQLAlchemy, Alembic migration
- ✅ Docker Compose: postgres, redis, backend, worker, scheduler, frontend (health checks)
- ✅ Authentication: register, login (JWT), bcrypt, current-user dependency

## Phase 2 — Candidate management
- ✅ CV upload (PDF/DOCX), magic-byte + size validation, random storage names
- ✅ Text extraction (pypdf, python-docx), FR/EN section parser
- ✅ Optional LLM enrichment, with unsupported skills removed
- ✅ Profile editor API + UI, skills table
- ✅ Job preferences (Morocco + worldwide remote defaults)

## Phase 3 — Job discovery
- ✅ Adapter interface + registry (adding a source = one file)
- ✅ Remotive, RemoteOK, Himalayas, Arbeitnow, We Work Remotely (RSS), Dreamjob.ma (RSS),
  generic RSS, Greenhouse boards, Lever boards, manual import, demo source
- ✅ robots.txt-aware polite HTTP client with rate limiting and caching
- ✅ Location/remote-scope eligibility classifier
- ✅ Normalisation + de-duplication (source id + fingerprint)
- ✅ Scheduled discovery (Celery beat)
- 🟡 Rekrute, Emploi.ma, MarocAnnonces, LinkedIn, Indeed, Glassdoor, Wellfound: no permitted
  automated access → manual import by URL/text (see job_sources.md)

## Phase 4 — Matching
- ✅ Skill taxonomy with synonyms (FR/EN)
- ✅ Requirement analysis (skills, years, education, seniority, languages)
- ✅ Weighted, configurable scoring + classification + explanation
- ✅ Optional semantic similarity (provider embeddings or local TF-IDF cosine)

## Phase 5 — Company & contacts
- ✅ Company records, website/domain resolution from apply URLs and job text
- ✅ Public email discovery (job text, official site contact/careers pages, same domain only)
- ✅ Provenance: source URL, verification status, retrieval date; "Not found" otherwise
- ✅ Application method classification

## Phase 6 — Applications
- ✅ Language selection (FR default for Morocco, job/recipient language detection)
- ✅ FR/EN/AR email generation (template engine + LLM), varied and personalised
- ✅ Cover-letter PDF (reportlab)
- ✅ Gmail OAuth, Microsoft Graph OAuth, SMTP, mock sender
- ✅ Draft / approval / approved-automation modes, daily limits, company cool-down,
  retries, event log, opt-out switch

## Phase 7 — Notifications & Excel
- ✅ In-app, email, Telegram, Discord channels; immediate + daily digest; daily caps
- ✅ `AI_Job_Applications.xlsx` with two sheets, two-way sync preserving manual edits
- ✅ CSV export

## Phase 8 — Dashboard
- ✅ Dashboard KPIs, opportunities (filters + details), profile, applications, contacts,
  settings, notifications

## Phase 9 — Production readiness
- ✅ Test suite: 97 backend tests, all integrations mocked, no real e-mail
- ✅ Docker Compose stack verified: Postgres migration, Celery worker and beat, nginx proxy, health checks
- ✅ Per-source call budgets (e.g. Remotive at most one call every 6 hours)
- ✅ Seed script to load a local CV as the initial profile (`scripts/seed_profile.py`)
- ✅ Docs: installation, configuration, user guide, sources, email, security
- ⏳ Rate-limit login endpoint with Redis (currently in-process)
- ⏳ Refresh tokens / token revocation list
- ⏳ Reply detection (read inbox for responses via Gmail/Graph APIs)
- ⏳ More Moroccan employer Greenhouse/Lever boards in the default catalogue
- ⏳ i18n of the dashboard UI (FR/AR)
- ⏳ Frontend unit tests (the UI flow is currently verified end-to-end with a headless browser)
- ⏳ Optional grammatical-gender setting for French letters (templates are gender-neutral today)
