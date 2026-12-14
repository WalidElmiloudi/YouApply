# Job sources

AI Job Hunter collects offers only through **official APIs, public feeds, and public pages that robots.txt allows**,
at a polite rate (at least `HTTP_MIN_DELAY_SECONDS` between requests to a host, responses cached). It never
bypasses CAPTCHAs, logins, paywalls or anti-bot protections, and it never invents offers. Every job keeps its
original URL, and each source's attribution is shown next to its jobs.

## Built-in sources

| Key | Source | Method | Coverage | Terms we follow |
|---|---|---|---|---|
| `remotive` | Remotive | Public JSON API | Worldwide remote | Attribution and a link back to the offer; **at most ~4 requests a day**; jobs are not republished to collect sign-ups. Remotive's robots.txt disallows `/api/*` for crawlers, but the API is documented for this use. Disable the source if you disagree with that reading. |
| `remoteok` | Remote OK | Public JSON API | Worldwide remote | Attribution and a link back to Remote OK required. |
| `himalayas` | Himalayas | Public JSON API (`/jobs/api/search`) | Remote, with structured country and time-zone restrictions | Attribution, link back. |
| `arbeitnow` | Arbeitnow | Public JSON API | Remote offers only (the rest are mostly in Germany) | Attribution. |
| `weworkremotely` | We Work Remotely | Public RSS | Remote | Link back. |
| `dreamjob` | Dreamjob.ma | Official RSS feed (`/feed/`) | Morocco | Only items that look like job posts ("… recrute …") are kept. Articles are ignored. |
| `greenhouse` | Greenhouse boards | Official Job Board API | Companies listed in `GREENHOUSE_BOARDS` | Public endpoint for job boards. |
| `lever` | Lever postings | Official Postings API | Companies listed in `LEVER_BOARDS` | Public endpoint for postings. |
| `custom_rss` | Any RSS feed | RSS | `EXTRA_RSS_FEEDS` | Your responsibility. |
| `manual` | Any URL / pasted text | schema.org `JobPosting` when robots allows, otherwise pasted text | Any | — |
| `demo` | Sample data | Local file | 12 fictional offers on `.example` domains | Demo mode only. |

The Greenhouse and Lever APIs are excellent for Moroccan and remote-friendly employers: add the board tokens of companies you care about.

## Sources that are *not* scraped

| Site | Why | Use instead |
|---|---|---|
| LinkedIn, Indeed, Glassdoor | Terms forbid automated collection, plus anti-bot protections | **Import job**: paste the link and description |
| Rekrute.com | robots.txt has no `User-agent: *` section and only allows named search-engine crawlers | Manual import |
| MarocAnnonces | robots.txt disallows all agents | Manual import |
| Emploi.ma | Its robots.txt carries a Content-Signal (`ai-train=no, use=reference`). We chose not to integrate it automatically. | Manual import |
| ANAPEC | No public feed or API found | Manual import |

Manual import tries to read structured `JobPosting` data from the page **only when robots.txt allows it**.
Otherwise it uses only the text you paste.

## Remote eligibility

"Remote" never automatically means "open to Morocco". Each offer is classified as one of:

* **worldwide**: "anywhere", "worldwide", "global";
* **region**: EMEA, Africa or MENA include Morocco; EU, Europe, LATAM, APAC or North America do not;
* **country**: e.g. "US only", "must be authorised to work in Canada";
* **morocco**: located in or open to Morocco;
* **unknown**: remote but unclear (scored with a warning and never auto-sent).

Time-zone windows ("UTC-5 to UTC-3", "overlap with PST") are compared with Morocco (UTC+1). Restrictions found
in the description override optimistic titles. Ineligible offers are capped at a score of 40 and marked **Not eligible**.

## Adding a source

1. Create `backend/app/services/job_discovery/sources/<name>.py` implementing `JobSourceAdapter`
   (`key`, `name`, `kind`, `attribution`, `terms_url`, `fetch(query, http) -> list[NormalizedJob]`).
2. Use the supplied `PoliteHttpClient` (robots.txt, throttling, caching). Set `respect_robots=False` only for a
   documented API whose terms you have read.
3. Register it in `registry.py`, and add a test with `httpx.MockTransport` in `tests/test_discovery.py`.
4. Document its terms in this file.
