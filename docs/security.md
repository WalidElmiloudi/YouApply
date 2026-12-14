# Security & compliance

## Principles

1. **Never send without authorisation.** Every send requires `approved_at`, set either by you (Approve) or by an
   automatic rule you explicitly authorised (a timestamped consent, revoked when you leave automatic mode). The
   API returns `409` for unapproved sends. Tests assert this.
2. **Never invent.** No fabricated jobs, companies, contacts or qualifications:
   * jobs come only from real sources, each keeping its URL;
   * HR e-mails come only from the offer or the company's official website, with source URL, date and
     verification status; otherwise "Not found";
   * AI output is validated against the CV and job text; unsupported claims are dropped.
3. **Respect platforms.** robots.txt honoured, throttled requests, documented APIs within their terms, no
   CAPTCHA/login/paywall/anti-bot circumvention. See [job_sources.md](job_sources.md).
4. **No spam.** Daily limit (default 10, max 50), company/recipient cool-down (default 30 days), no duplicate
   applications (unique per user and job, plus cross-source fingerprinting), at most 3 attempts, opt-out per
   contact, global pause.

## Data protection

| Asset | Protection |
|---|---|
| Passwords | bcrypt |
| Sessions | JWT (HS256, 12 h expiry) signed with `SECRET_KEY` |
| OAuth tokens, SMTP passwords, AI keys, Discord webhooks | Fernet encryption at rest (`ENCRYPTION_KEY`), never returned by the API |
| CVs and generated files | stored under `DATA_DIR/uploads/user_<id>/` with random file names; served only to their owner |
| Logs | a redacting filter masks bearer tokens, passwords, API keys and other secrets |
| Multi-user isolation | every query is scoped to the authenticated user; manually imported jobs are private; tests cover cross-user access |

CV uploads are validated by magic bytes and size. DOCX files containing macros or abnormal compression ratios are
rejected. RSS is parsed with `defusedxml`.

The API sets `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`; nginx adds the same for the SPA.
Docker ports are bound to `127.0.0.1`; terminate TLS in a reverse proxy for remote access. The backend refuses to
start in `production` with the default `SECRET_KEY`.

Login attempts are rate-limited per e-mail and IP (in-process; a Redis-backed limiter is on the roadmap).

## Secrets in the repository

`.gitignore` excludes `.env`, `data/`, databases, PDFs and DOCX files. **Never commit** API keys, passwords,
CVs, OAuth tokens or personal information. `.env.example` contains placeholders only.

## Data retention and rights

* Old unmatched jobs and logs are purged after `data_retention_days` (default 365, per user).
* Users can export all their data (JSON) and delete their account, including files on disk.

## Reporting a vulnerability

Please open a private security advisory on the GitHub repository instead of a public issue.
