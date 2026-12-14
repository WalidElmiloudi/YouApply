"""Public recruitment-contact discovery with provenance. Never guesses addresses.

Sources, in priority order:
1. E-mail addresses published in the job offer itself.
2. Role-based addresses (careers@, rh@, recrutement@...) published on the company's own website.
Personal-looking addresses are kept only when the employer published them in the offer.
"""

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import Company, HRContact, JobOffer
from app.services.company_research.service import FREE_MAIL, domain_of, is_offline_domain, same_org
from app.services.text_utils import detect_language

logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}(?![\w-])")
EXCLUDED_LOCAL = re.compile(
    r"^(no-?reply|do-?not-?reply|privacy|dpo|gdpr|rgpd|abuse|webmaster|postmaster|sales|ventes|support|"
    r"billing|facturation|press|presse|media|unsubscribe|security|legal|investor|ir)\b",
    re.I,
)
TYPE_PATTERNS = [
    ("hr", re.compile(r"^(hr|rh|drh|humanresources|human\.resources|ressources\.?humaines|people)\b", re.I)),
    ("recruitment", re.compile(r"(recrut|recruit|talent|hiring|embauche|staffing)", re.I)),
    ("careers", re.compile(r"(career|carriere|jobs?|emplois?|stages?|internships?|candidat|apply|cv)", re.I)),
    ("general", re.compile(r"^(contact|info|hello|bonjour|admin|office|accueil)\b", re.I)),
]
ROLE_TYPES = {"hr", "recruitment", "careers"}
CANDIDATE_PATHS = (
    "",
    "contact",
    "contactez-nous",
    "careers",
    "carrieres",
    "recrutement",
    "jobs",
    "nous-rejoindre",
    "join-us",
    "rejoignez-nous",
    "emploi",
)
TYPE_RANK = {"recruitment": 0, "hr": 1, "careers": 2, "recruiter": 3, "general": 4}
VERIFICATION_RANK = {"verified_official": 0, "published_in_offer": 1, "unverified": 2, "domain_mismatch": 3}


def classify_email(email: str) -> str:
    local = email.split("@", 1)[0]
    for contact_type, pattern in TYPE_PATTERNS:
        if pattern.search(local):
            return contact_type
    if re.fullmatch(r"[a-z]+[._-][a-z]+\d*", local, re.I):
        return "recruiter"  # firstname.lastname
    return "general"


def extract_emails(text: str) -> list[str]:
    seen: list[str] = []
    for raw in EMAIL_RE.findall(text or ""):
        email = raw.strip(".").lower()
        if EXCLUDED_LOCAL.search(email.split("@")[0]) or email.endswith((".png", ".jpg", ".gif", ".webp", ".svg")):
            continue
        if email not in seen:
            seen.append(email)
    return seen


def _upsert(
    db: Session,
    company: Company,
    email: str,
    contact_type: str,
    source_url: str,
    verification: str,
    language_hint: str | None = None,
) -> HRContact:
    contact = db.scalar(select(HRContact).where(HRContact.company_id == company.id, HRContact.email == email))
    if contact is None:
        contact = HRContact(
            company_id=company.id,
            email=email,
            contact_type=contact_type,
            source_url=source_url,
            verification_status=verification,
            retrieved_at=utcnow(),
            language_hint=language_hint,
        )
        db.add(contact)
    elif VERIFICATION_RANK[verification] < VERIFICATION_RANK.get(contact.verification_status, 9):
        contact.verification_status, contact.source_url, contact.retrieved_at = verification, source_url, utcnow()
    db.flush()
    return contact


def contacts_from_offer(db: Session, job: JobOffer, company: Company) -> list[HRContact]:
    found = []
    language = detect_language(job.description)
    for email in extract_emails(job.description):
        domain = domain_of(email)
        if company.domain and not same_org(domain, company.domain) and not any(f in domain for f in FREE_MAIL):
            verification = "domain_mismatch"
        else:
            verification = "published_in_offer"
        found.append(
            _upsert(db, company, email, classify_email(email), job.url or job.apply_url or "", verification, language)
        )
    return found


def contacts_from_website(db: Session, company: Company, http, max_pages: int = 5) -> list[HRContact]:
    if not company.website or is_offline_domain(company.domain):
        return []
    found: list[HRContact] = []
    pages = 0
    for path in CANDIDATE_PATHS:
        if pages >= max_pages:
            break
        url = urljoin(company.website.rstrip("/") + "/", path)
        try:
            response = http.get(url)
        except Exception:  # noqa: BLE001 - missing pages and robots.txt refusals are expected
            continue
        pages += 1
        soup = BeautifulSoup(response.text, "html.parser")
        text = (
            soup.get_text(" ")
            + " "
            + " ".join(
                a["href"][7:].split("?")[0]
                for a in soup.find_all("a", href=True)
                if a["href"].lower().startswith("mailto:")
            )
        )
        language = detect_language(text)
        for email in extract_emails(text):
            contact_type = classify_email(email)
            if not same_org(domain_of(email), company.domain) or contact_type not in ROLE_TYPES | {"general"}:
                continue  # only role-based addresses of the company's own domain
            found.append(_upsert(db, company, email, contact_type, str(response.url), "verified_official", language))
    return found


def discover_contacts(db: Session, job: JobOffer, http=None) -> list[HRContact]:
    company = job.company
    if company is None:
        return []
    contacts = contacts_from_offer(db, job, company)
    if http is not None and not any(c.contact_type in ROLE_TYPES for c in company.contacts):
        contacts += contacts_from_website(db, company, http)
    return contacts


def best_contact(company: Company | None, job: JobOffer | None = None) -> HRContact | None:
    """Best usable contact: published in this offer first, then verified role-based addresses."""
    if company is None:
        return None
    usable = [c for c in company.contacts if not c.opted_out and c.verification_status != "domain_mismatch"]
    if not usable:
        return None
    in_offer = {e for e in extract_emails(job.description)} if job else set()
    return sorted(
        usable,
        key=lambda c: (
            c.email not in in_offer,
            VERIFICATION_RANK.get(c.verification_status, 9),
            TYPE_RANK.get(c.contact_type, 9),
        ),
    )[0]


ATS_HOSTS = (
    "greenhouse.io",
    "lever.co",
    "myworkdayjobs.com",
    "workday",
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
    "breezy.hr",
    "personio",
)
PLATFORM_HOSTS = (
    "remotive.com",
    "remoteok.com",
    "himalayas.app",
    "weworkremotely.com",
    "arbeitnow.com",
    "rekrute.com",
    "emploi.ma",
    "dreamjob.ma",
    "indeed.",
    "glassdoor.",
    "wellfound.com",
    "marocannonces.com",
    "anapec",
    "welcometothejungle.com",
)
_APPLY_BY_EMAIL = re.compile(
    r"(envoy|adress|transmet|send|email|e-mail|mail|postul|apply|applica|candidature|cv|contact|" r"أرسل|سيرتك)", re.I
)


def classify_application_method(job: JobOffer, company: Company | None) -> str:
    description = job.description or ""
    for email in extract_emails(description):
        idx = description.lower().find(email)
        if idx >= 0 and _APPLY_BY_EMAIL.search(description[max(0, idx - 160) : idx]):
            return "direct_email"
    host = domain_of(job.apply_url or job.url) or ""
    if "linkedin.com" in host:
        return (
            "linkedin_easy_apply"
            if re.search(r"easy apply|candidature simplifi", description, re.I)
            else "external_platform"
        )
    if any(h in host for h in ATS_HOSTS):
        return "career_portal"
    if company and company.domain and same_org(host, company.domain):
        return "career_portal"
    if re.search(r"formulaire|contact form|application form|google form", description, re.I):
        return "contact_form"
    if any(h in host for h in PLATFORM_HOSTS):
        return "external_platform"
    return "other"
