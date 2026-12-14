# AI Job Hunter (YouApply)

A self-hosted assistant that finds relevant jobs, explains how well each one fits your CV, prepares personalised
applications, and **sends nothing without your approval**.

It is built for students and junior profiles in Morocco (internships, PFE, junior and entry-level roles) and for
worldwide remote roles that are actually open to Moroccan residents. It works for any profile: everything is
driven by your CV and preferences.

## Features

* **CV to profile**: PDF/DOCX parsing in French and English (skills, education, experience, projects, languages
  with CEFR levels, certifications), then an editable review step.
* **Job discovery** from official APIs and feeds: Remotive, Remote OK, Himalayas, Arbeitnow, We Work Remotely,
  Dreamjob.ma, Greenhouse and Lever boards, custom RSS, and manual import for everything else. It honours robots.txt
  and rate limits, and never bypasses protections. See [docs/job_sources.md](docs/job_sources.md).
* **Remote-eligibility checks**: "Remote" is never assumed to mean "open to Morocco". Region, country,
  work-authorisation and time-zone restrictions are detected.
* **Explainable matching (0–100)** with configurable weights: skills, experience, education, title, location
  and languages. Categories are Excellent (85+), Good (70–84), Potential (55–69) and Low.
* **Company research and HR contacts** from the offer or the official website only, each with source URL, date
  and verification status. Otherwise "Not found"; nothing is guessed.
* **Applications in French, English or Arabic**: a personalised e-mail plus a PDF cover letter, grounded in your
  CV. AI output that claims skills you do not have is rejected.
* **Sending through Gmail, Outlook (OAuth) or SMTP**, in draft-only, approval (default) or consented automatic
  mode, with a daily limit, company cool-down, duplicate prevention, retries, opt-out and a global pause.
* **Excel tracker** `AI_Job_Applications.xlsx` (Job Opportunities and Applications sheets) that **keeps your
  manual edits**, plus CSV export.
* **Notifications** in-app, by e-mail, Telegram or Discord, immediately or as a daily digest.
* **Dashboard** (React) with KPIs, filters, job details, a draft editor, contacts and settings.
* **Optional AI**: works fully offline with rules and templates, or with Claude or any OpenAI-compatible model.
* **Privacy**: encrypted tokens, per-user isolation, data export and account deletion.

## Quick start (Docker)

```bash
git clone https://github.com/WalidElmiloudi/YouApply.git && cd YouApply
cp .env.example .env        # set SECRET_KEY, ENCRYPTION_KEY, POSTGRES_PASSWORD
docker compose up -d --build
```

Open <http://localhost:8080>, create an account and upload your CV. The stack starts in **demo mode**: sample
jobs, and e-mails are written to a local outbox and never sent. Set `DEMO_MODE=false` for real use.

**Next: read [docs/getting_started.md](docs/getting_started.md).** It lists exactly what you need to provide
(secrets, CV, a mailbox, optional AI key and alerts), where to get each item, and how to use the app day to day.

Local development without Docker, tests and the seed script are covered in [docs/installation.md](docs/installation.md).

## Architecture

```
React + Vite + Tailwind (nginx) ──/api──▶ FastAPI ──▶ PostgreSQL
                                             │
                                             ├──▶ Redis ◀── Celery worker + beat (discovery, sending, digests, Excel)
                                             └──▶ data/ (CVs, letters, Excel, demo outbox)
```

| Path | Contents |
|---|---|
| `backend/app/services/cv_parser` | extraction (pdfplumber, python-docx) and rule-based parsing, with optional LLM enrichment |
| `backend/app/services/job_discovery` | polite HTTP client, source adapters, location and eligibility, dedupe |
| `backend/app/services/job_matching` | skill taxonomy, job analyser, weighted scorer |
| `backend/app/services/company_research`, `contact_discovery` | public company info and HR contacts with provenance |
| `backend/app/services/email_generator`, `email_sender` | grounded e-mails and cover letters; Gmail, Outlook, SMTP and mock senders |
| `backend/app/services/applications.py` | approval workflow and every sending guard |
| `backend/app/services/excel_export` | workbook with two-way sync |
| `backend/app/tasks` | Celery tasks and beat schedule |
| `frontend/src` | dashboard |

More detail is in [docs/architecture.md](docs/architecture.md).

## Documentation

* **[Getting started: what you need to provide](docs/getting_started.md)**
* [Installation](docs/installation.md)
* [Configuration](docs/configuration.md)
* [User guide](docs/user_guide.md)
* [Job sources & compliance](docs/job_sources.md)
* [E-mail integration (Gmail / Outlook / SMTP)](docs/email_integration.md)
* [Security](docs/security.md)
* [Architecture](docs/architecture.md)
* [Roadmap](docs/development_roadmap.md)

## Responsible use

This tool helps you apply **better**, not apply to everything. It never invents offers, companies, contacts or
qualifications, never sends without your authorisation, and respects each platform's terms. You remain
responsible for every application sent from your mailbox.

## License

MIT. See [LICENSE](LICENSE).
