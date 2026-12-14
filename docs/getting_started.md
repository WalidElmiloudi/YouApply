# Getting started: what you need to provide

This guide tells you **exactly what you have to give the app**, where to get each thing, and how to use it day to day.
For the technical reference behind each step, follow the links.

---

## At a glance

| # | What | Needed for | Required? | Where it goes |
|---|---|---|---|---|
| 1 | Three secrets (`SECRET_KEY`, `ENCRYPTION_KEY`, `POSTGRES_PASSWORD`) | Running the app safely | **Yes** | `.env` |
| 2 | Your CV (PDF or DOCX) | Matching and writing applications | **Yes** | Dashboard → Profile & CV |
| 3 | Review of the extracted profile | Correct applications | **Yes** | Dashboard → Profile & CV |
| 4 | `DEMO_MODE=false` | Real jobs and real sending | Yes, for real use | `.env` |
| 5 | A sending mailbox (Gmail, Outlook or SMTP) | Sending applications | Yes, for e-mail applications | `.env` + Dashboard → Settings |
| 6 | An AI API key (Claude or OpenAI-compatible) | Better CV parsing and writing | Optional | Dashboard → Settings → AI provider |
| 7 | Telegram bot token and chat id | Telegram alerts | Optional | `.env` + Settings → Notifications |
| 8 | Discord webhook URL | Discord alerts | Optional | Settings → Notifications |
| 9 | Greenhouse / Lever company board names | More employers to watch | Optional | `.env` |
| 10 | System SMTP account | E-mail alerts sent to you | Optional | `.env` |
| 11 | A domain + HTTPS | Using it from another device | Optional | your reverse proxy |

**Nothing else is needed.** You never have to provide HR e-mails, company information or job lists: the app finds
them, and when it cannot find a public HR address it says "Not found" rather than guessing.

---

## Step 0 — Try it in demo mode (5 minutes, nothing to provide)

```bash
git clone https://github.com/WalidElmiloudi/YouApply.git && cd YouApply
cp .env.example .env
docker compose up -d --build
```

Open <http://localhost:8080> (or the `FRONTEND_PORT` you set), create an account, and upload your CV.
Demo mode uses 12 fictional jobs on `.example` domains, and "sent" e-mails go to a local folder. **Nothing leaves your machine.**

> If port 8080 or 8000 is already used, set `FRONTEND_PORT` / `BACKEND_PORT` in `.env`, and update `FRONTEND_URL`
> to match (for example `FRONTEND_URL=http://localhost:8081`).

---

## Step 1 — Secrets in `.env` (required)

Generate each value once and paste it into `.env`:

```bash
# SECRET_KEY: signs your login sessions
python3 -c "import secrets; print(secrets.token_urlsafe(48))"

# ENCRYPTION_KEY: encrypts mailbox tokens, passwords and API keys stored in the database
python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"

# POSTGRES_PASSWORD: any long random string
python3 -c "import secrets; print(secrets.token_urlsafe(18))"
```

If you also keep a `DATABASE_URL` line, use the same password in it. Docker Compose builds the URL
automatically from `POSTGRES_PASSWORD`.

**Keep a copy of `ENCRYPTION_KEY` somewhere safe** (a password manager). If you lose it, connected mailboxes and saved
API keys become unreadable, and you must reconnect them. Never commit `.env`; it is already git-ignored.

Apply the changes with `docker compose up -d`.

---

## Step 2 — Your CV and profile (required)

1. **Profile & CV → Choose file**: upload a text-based PDF or a DOCX, up to 8 MB. A scanned image cannot be read.
2. Check every section and correct it: name, headline, contact details, skills, education, experience, projects,
   languages (with level) and certifications.
3. Click **Confirm profile**.

Why this matters: applications are written **only** from this profile. A skill missing here is never mentioned. A
wrong skill here *would* be mentioned, so remove anything you cannot defend in an interview.

**Job preferences** (same page, second tab) are pre-filled with:
* internships, PFE, junior and entry level;
* AI, ML, data and Python/backend/full-stack;
* all Moroccan cities, plus worldwide remote jobs open to Morocco;
* French and English applications.

Change them if needed. Add `ar` to *Application languages* if you want Arabic letters for Arabic offers.

*Running without Docker?* You can load the CV from the command line instead:
`cd backend && python -m scripts.seed_profile --email you@example.com --password '…' --cv /path/to/cv.pdf`

---

## Step 3 — Switch to real mode

In `.env`:

```
DEMO_MODE=false
```

Then `docker compose up -d`. From now on, the app reads real job sources every 6 hours and sends through your
real mailbox.

> Demo jobs and demo applications created earlier stay in the database. To start from a clean slate, run
> `docker compose down -v` **before** switching. This deletes *all* data, including your account; you then re-register and re-upload your CV.

---

## Step 4 — A mailbox to send from (required to send e-mails)

Choose **one**. SMTP is the quickest; Gmail and Outlook OAuth avoid storing a password.

### Option A — SMTP with an app password (simplest, about 5 minutes)

For Gmail:
1. Turn on 2-Step Verification for your Google account.
2. Go to <https://myaccount.google.com/apppasswords>, create an app password named "AI Job Hunter", and copy the 16 characters.
3. Dashboard → **Settings → E-mail accounts → + SMTP**:
   host `smtp.gmail.com`, port `587`, username = your Gmail address, password = the app password.
4. Click **Send test to myself** and check your inbox.

Outlook.com: `smtp-mail.outlook.com`, port 587. Yahoo: `smtp.mail.yahoo.com`, port 587.

### Option B — Gmail via OAuth (about 15 minutes)

You create your own small Google app once. You need to provide **`GOOGLE_CLIENT_ID`** and **`GOOGLE_CLIENT_SECRET`**:
1. <https://console.cloud.google.com/>: create a project and enable the **Gmail API**.
2. **OAuth consent screen**: choose *External*, keep it in *Testing*, and add **your own address as a test user**.
3. **Credentials → OAuth client ID → Web application**. Set the redirect URI to
   `http://localhost:8000/api/v1/email-accounts/oauth/gmail/callback`. The `localhost:8000` part must equal `PUBLIC_API_URL`.
4. Put the id and secret in `.env`, run `docker compose up -d`, then use **Settings → E-mail accounts → Connect Gmail**.

### Option C — Outlook / Microsoft 365 via OAuth

You need to provide **`MICROSOFT_CLIENT_ID`** and **`MICROSOFT_CLIENT_SECRET`**. They come from an app registration at
<https://entra.microsoft.com/>:
* redirect URI: `…/api/v1/email-accounts/oauth/outlook/callback`;
* delegated permissions: `Mail.Send`, `User.Read`, `offline_access`.

Full walkthrough: [email_integration.md](email_integration.md).

---

## Optional extras

### AI provider: Claude (better parsing and writing)

**What you provide:** one Anthropic API key, from <https://console.anthropic.com/> → *API keys*. Billing is per use.

Put it in **one** of these places. Never paste it into a chat or commit it.
* **Dashboard → Settings → AI provider** → *Anthropic Claude* → paste the key → Save. The key is stored encrypted and
  applies to your account only. **(Recommended.)**
* or `.env`: `LLM_PROVIDER=anthropic`, `LLM_MODEL=claude-opus-5-5`, `LLM_API_KEY=sk-ant-…`, then `docker compose up -d`.
  This becomes the default for every account.

What Claude is used for, and how cost is kept low:
* **CV parsing**: one call per CV upload. Anything Claude returns that is not in your CV is discarded.
* **Job analysis**: every job is first scored with rules. Claude is called **only for eligible jobs scoring 50 or more**,
  once per job, and then the job is re-scored. Out of ~300 jobs a day, typically a few dozen calls.
* **Application e-mails**: one call per prepared draft. If the e-mail mentions a skill you do not have, it is
  replaced by the template version.

If the key is missing or invalid, everything keeps working with the rule-based engine. The logs then show
`Anthropic request failed`.

### Other AI providers
**Settings → AI provider → OpenAI-compatible**: base URL, model and key (OpenAI, Groq or Mistral). A local Ollama server works too, at
  `http://host.docker.internal:11434/v1` when running in Docker.

Keys are stored encrypted. Every AI answer is checked against your CV, and invented skills are thrown away.
Usage is billed by the provider.

### Telegram alerts
1. Message **@BotFather** → `/newbot` → copy the token into `.env` as `TELEGRAM_BOT_TOKEN`, then run `docker compose up -d`.
2. Send any message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `"chat":{"id": …}`.
3. **Settings → Notifications**: paste the chat id, tick *telegram*, then click **Send a test**.

### Discord alerts
In your server: **Server settings → Integrations → Webhooks → New webhook → Copy URL**. Paste it under
**Settings → Notifications**, then tick *discord*.

### E-mail alerts to yourself
Fill `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` and `SMTP_FROM` in `.env`; an app password works here
too. Then set the notification e-mail in **Settings → Notifications** and tick *email*. This is separate from the
mailbox applications are sent from.

### More employers (Greenhouse / Lever)
Many companies host their careers page on these platforms. Look at the careers page URL:
* `boards.greenhouse.io/acme` → add `acme` to `GREENHOUSE_BOARDS`
* `jobs.lever.co/acme` → add `acme` to `LEVER_BOARDS`

Separate several values with commas, for example `GREENHOUSE_BOARDS=acme,another`. Other job feeds go in `EXTRA_RSS_FEEDS`.

### Jobs from LinkedIn, Indeed, Rekrute…
These sites cannot be collected automatically (their terms forbid it). When you see an interesting offer there,
use **Jobs → Import job**: paste the link and the description. It is scored like any other job.

---

## Daily use

1. **Dashboard**: see new matches, drafts waiting for you, and your pipeline.
2. **Jobs**: open the top matches and read *Why this score*. Save, dismiss or add notes.
3. **Applications → Awaiting approval**: for each draft, read it, edit or **Regenerate** if needed, then click
   **Approve & send**. For career-portal offers, apply on the site, then click **I applied**.
4. After sending: record replies, interviews and results on each application (the follow-up date defaults to +7 days).
5. **Settings → Export & privacy → Download workbook** gives `AI_Job_Applications.xlsx`. You can edit the Notes and
   status columns, then use **Upload edited workbook**; your edits are kept on every regeneration.

### Sending modes (Settings → Sending & automation)
* **Approval required** (default): nothing is sent until you click Approve.
* **Drafts only**: never sends.
* **Automatic within rules**: sends strong matches on its own, but only with a public HR e-mail, within your daily
  limit, and never twice to the same company within the cool-down. It asks for explicit consent first.
* **Pause all sending**: stops everything immediately.

Start with *Approval required* for a few weeks before considering automatic mode.

---

## Running the server

| Task | Command |
|---|---|
| Start / apply `.env` changes | `docker compose up -d` |
| Stop | `docker compose stop` |
| Status and health | `docker compose ps` |
| Logs | `docker compose logs -f backend worker` |
| Update to the latest code | `git pull && docker compose up -d --build` (migrations run automatically) |
| Run a job search now | Dashboard → **Find new jobs** |

### Projects from GitHub
**Profile & CV → Projects from GitHub** → enter your username → **Scan**. Only your public, non-fork repositories
are read, through GitHub's official API. For each repository the scan collects:
* **Technologies** backed by the code: GitHub's language statistics, topics, `requirements.txt`, and the `import` lines
  of a notebook. Tools mentioned only in a README are listed separately and are never added as skills.
* **CV matches**: a repository that matches a CV project (`BrainScan_V2` ↔ "BrainScan AI") adds its link and
  technologies to that project instead of creating a duplicate.
* **Descriptions** come from GitHub. Repositories without one are flagged; add a description in your profile after
  importing.

Tick the repositories, confirm the account is yours, then click **Import**. Jobs are re-scored automatically.
GitHub allows 60 anonymous requests per hour, and about 50 are used per scan. To scan more often, add a token
(no scopes needed) as `GITHUB_TOKEN` in `.env`.

### Apply now (one click)
On a job page, **Apply now** does everything for offers that publish an HR e-mail:
1. It writes the e-mail and generates the tailored CV and the cover letter.
2. It shows one confirmation (from, to, subject, text, attachments).
3. **Send application** sends it from your own mailbox. Clicking it is your approval.

Tick *"Next time, send as soon as I click Apply now"* to skip the confirmation. The safeguards still apply: no
duplicate applications, a company cooldown, the daily limit, opted-out contacts are never e-mailed, and the pause
switch. Use **Prepare a draft to edit first** to rewrite before sending.

For offers applied to on a website, the same button opens the employer's page and prepares your documents. You upload
them and submit, then click **I applied**.

### Tailored CV per offer
For each prepared application, a one-page PDF CV is generated from your profile:
* **Selected and ordered:** the skills the offer asks for come first, then related ones, and the most relevant
  projects are kept (2 to 4). Unrelated projects and skills are left out.
* **Kept in full:** education, experience and languages.
* **Never added:** nothing is written that isn't in your profile, and nothing is reworded.

It is attached instead of your original file. **Applications** → **Tailored CV (PDF)** shows it before you approve.
Turn this off in **Settings → Sending** (*Tailor the CV to each offer*).

**Offers applied to on a website** (the "external platform" method, most remote job boards): the app does not fill in
or submit forms on other sites. Their terms usually forbid it, and many use CAPTCHAs. Click **Prepare tailored CV + cover letter**
to get the tailored CV and the cover letter, then submit them on the site and click **I applied**.

### After an upgrade: re-score stored jobs
When classification or scoring rules change, re-apply them to jobs already in the database:
```bash
docker compose exec backend python -m scripts.reclassify_jobs
```

### Backups
Back up three things: the database, the files volume, and your `.env` (especially `ENCRYPTION_KEY`).

```bash
docker compose exec -T postgres pg_dump -U jobhunter jobhunter > backup_$(date +%F).sql
docker run --rm -v youapply_app_data:/data -v "$PWD":/backup alpine tar czf /backup/files_$(date +%F).tgz -C /data .
```

The volume name is `<folder>_app_data`. Run `docker volume ls` to check it.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| A service is not *healthy* | `docker compose logs <service>` |
| "port is already allocated" | Change `FRONTEND_PORT` / `BACKEND_PORT` in `.env` |
| CV upload: "could not read" | Export the CV again as a text PDF (not a scan) or as DOCX |
| Few Moroccan offers | Automated Moroccan sources are limited (Dreamjob.ma RSS). Add employers' Greenhouse/Lever boards, and use **Import job** for Rekrute, LinkedIn and others |
| No e-mail drafts prepared | Normal when offers are applied to through a website (most remote boards). Drafts are prepared only when an offer publishes an HR e-mail |
| No jobs in real mode | Check **Settings → Job sources** for errors; widen preferences (keywords, max age) |
| Applications are not sent | Is a mailbox connected? Is sending paused? Was the application approved? Has the daily limit been reached? |
| "Connect Gmail" is missing | `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` are not set; restart after adding them |
| OAuth "redirect_uri_mismatch" | The redirect URI in Google or Microsoft must exactly match `PUBLIC_API_URL` + `/api/v1/email-accounts/oauth/<gmail or outlook>/callback` |
| Saved keys stopped working | `ENCRYPTION_KEY` changed; restore it or reconnect the accounts |

More: [installation.md](installation.md) · [configuration.md](configuration.md) · [user_guide.md](user_guide.md) ·
[job_sources.md](job_sources.md) · [security.md](security.md)
