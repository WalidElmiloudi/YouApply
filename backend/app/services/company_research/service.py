"""Company records and public company information (official website only, with provenance)."""

import json
import logging
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import Company
from app.services.text_utils import clean_whitespace, normalize_key, summarize

logger = logging.getLogger(__name__)

NON_COMPANY_HOSTS = (
    "greenhouse.io",
    "lever.co",
    "workday",
    "myworkdayjobs.com",
    "smartrecruiters.com",
    "teamtailor.com",
    "recruitee.com",
    "bamboohr.com",
    "ashbyhq.com",
    "workable.com",
    "jobvite.com",
    "icims.com",
    "successfactors",
    "taleo.net",
    "remotive.com",
    "remoteok.com",
    "himalayas.app",
    "weworkremotely.com",
    "arbeitnow.com",
    "linkedin.com",
    "indeed.",
    "glassdoor.",
    "wellfound.com",
    "rekrute.com",
    "emploi.ma",
    "dreamjob.ma",
    "marocannonces.com",
    "anapec.org",
    "anapec.ma",
    "google.com",
    "forms.gle",
    "typeform.com",
    "welcometothejungle.com",
    "jooble",
    "bit.ly",
    "lnkd.in",
)
FREE_MAIL = (
    "gmail.com",
    "yahoo.",
    "hotmail.",
    "outlook.",
    "live.",
    "icloud.com",
    "proton",
    "aol.com",
    "gmx.",
    "menara.ma",
    "mail.com",
    "yandex.",
)
OFFLINE_TLDS = (".example", ".test", ".invalid", ".localhost")


def domain_of(url_or_email: str | None) -> str | None:
    if not url_or_email:
        return None
    if "@" in url_or_email and "://" not in url_or_email:
        host = url_or_email.rsplit("@", 1)[1]
    else:
        host = urlparse(url_or_email if "://" in url_or_email else f"https://{url_or_email}").netloc
    host = host.lower().split(":")[0]
    return host.removeprefix("www.") or None


def is_company_domain(domain: str | None) -> bool:
    return (
        bool(domain)
        and not any(h in domain for h in NON_COMPANY_HOSTS)
        and not any(domain.startswith(f) or f in domain for f in FREE_MAIL)
    )


def same_org(domain_a: str | None, domain_b: str | None) -> bool:
    if not domain_a or not domain_b:
        return False

    def root(d: str) -> str:
        parts = d.split(".")
        if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "gov", "ac"):
            return ".".join(parts[-3:])
        return ".".join(parts[-2:])

    return root(domain_a) == root(domain_b)


def get_or_create_company(db: Session, name: str, website: str | None = None, logo: str | None = None) -> Company:
    key = normalize_key(name) or "unknown"
    company = db.scalar(select(Company).where(Company.normalized_name == key))
    if company is None:
        company = Company(name=name.strip() or "Unknown company", normalized_name=key)
        db.add(company)
    if website and not company.website and is_company_domain(domain_of(website)):
        company.website = website if "://" in website else f"https://{website}"
        company.domain = domain_of(website)
    if logo and not company.logo_url:
        company.logo_url = logo
    db.flush()
    return company


def infer_website(company: Company, apply_url: str | None, description: str) -> None:
    """Fill website/domain from the apply URL or published e-mail domains, never by guessing."""
    if company.website:
        return
    domain = domain_of(apply_url)
    if is_company_domain(domain):
        company.website, company.domain = f"https://{domain}", domain
        company.info_source_url = apply_url
        return
    for email in re.findall(r"[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})", description or ""):
        if is_company_domain(email.lower()):
            company.website, company.domain = f"https://{email.lower()}", email.lower()
            return


def is_offline_domain(domain: str | None) -> bool:
    return not domain or domain.endswith(OFFLINE_TLDS)


def research_company(db: Session, company: Company, http, max_age_days: int = 30) -> Company:
    """Read public information from the company's own website (robots.txt respected)."""
    if not company.website or is_offline_domain(company.domain):
        return company
    if company.researched_at and (utcnow() - company.researched_at).days < max_age_days:
        return company
    company.researched_at = utcnow()
    try:
        response = http.get(company.website)
    except Exception as exc:  # noqa: BLE001 - research is best effort
        logger.info("Company research skipped for %s: %s", company.domain, type(exc).__name__)
        db.flush()
        return company
    soup = BeautifulSoup(response.text, "html.parser")
    meta = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
    description = clean_whitespace(meta.get("content", "")) if meta else ""
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        nodes = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for node in nodes:
            if not isinstance(node, dict) or node.get("@type") not in ("Organization", "Corporation", "LocalBusiness"):
                continue
            description = description or str(node.get("description") or "")
            employees = node.get("numberOfEmployees")
            if isinstance(employees, dict):
                employees = employees.get("value") or f"{employees.get('minValue', '')}-{employees.get('maxValue', '')}"
            if employees and not company.size:
                company.size = str(employees)[:60]
            address = node.get("address")
            if isinstance(address, dict) and not company.headquarters:
                company.headquarters = (
                    ", ".join(str(address[k]) for k in ("addressLocality", "addressCountry") if address.get(k)) or None
                )
            if node.get("industry") and not company.industry:
                company.industry = str(node["industry"])[:200]
    link = soup.find("a", href=re.compile(r"linkedin\.com/company/"))
    if link and not company.linkedin_url:
        company.linkedin_url = link["href"][:300]
    if description:
        company.description = description[:2000]
        company.summary = summarize(description, 300)
        company.info_source_url = str(response.url)
    db.flush()
    return company
