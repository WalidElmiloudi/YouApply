import httpx
from sqlalchemy import select

from app.models import HRContact, JobOffer, JobSource
from app.services.company_research.service import get_or_create_company, infer_website, research_company
from app.services.contact_discovery.service import (
    best_contact,
    classify_application_method,
    classify_email,
    contacts_from_offer,
    contacts_from_website,
    extract_emails,
)
from app.services.email_generator.generator import build_llm_email, generate_email, validate_grounding
from app.services.email_generator.language import select_language
from app.services.job_discovery.http import PoliteHttpClient


def _job(db, **kw) -> JobOffer:
    source = db.scalar(select(JobSource)) or JobSource(key="t", name="T", kind="api")
    db.add(source)
    db.flush()
    company = get_or_create_company(db, kw.pop("company", "Acme"), kw.pop("website", None))
    job = JobOffer(
        source_id=source.id,
        external_id=str(kw.get("title")),
        fingerprint="x",
        company_id=company.id,
        company_name=company.name,
        url=kw.pop("url", "https://jobs.example.org/1"),
        title=kw.pop("title", "Data Scientist"),
        description=kw.pop("description", ""),
        **kw,
    )
    job.company = company
    db.add(job)
    db.flush()
    return job


def test_email_extraction_and_classification():
    text = "Envoyez votre CV à recrutement@acme.ma ou rh@acme.ma. noreply@acme.ma privacy@acme.ma logo@2x.png"
    assert extract_emails(text) == ["recrutement@acme.ma", "rh@acme.ma"]
    assert classify_email("recrutement@acme.ma") == "recruitment"
    assert classify_email("rh@acme.ma") == "hr"
    assert classify_email("careers@acme.com") == "careers"
    assert classify_email("jane.doe@acme.com") == "recruiter"


def test_contacts_from_offer_have_provenance(db):
    job = _job(db, description="Candidatures : jobs@acme.ma", website="https://acme.ma")
    contacts = contacts_from_offer(db, job, job.company)
    assert contacts[0].email == "jobs@acme.ma"
    assert contacts[0].verification_status == "published_in_offer"
    assert contacts[0].source_url == job.url and contacts[0].retrieved_at


def test_mismatched_domain_is_flagged_and_not_used(db):
    job = _job(db, description="Send CV to hr@other-company.com", website="https://acme.ma")
    contacts_from_offer(db, job, job.company)
    assert job.company.contacts[0].verification_status == "domain_mismatch"
    assert best_contact(job.company, job) is None


def test_website_crawl_keeps_only_role_addresses_on_company_domain(db):
    pages = {
        "/contact": '<a href="mailto:recrutement@acme.ma">x</a> john.smith@acme.ma sales@acme.ma',
        "/careers": "Écrivez à careers@acme.ma ou à partner@gmail.com",
    }

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        return httpx.Response(200, text=pages.get(request.url.path, "<html></html>"))

    http = PoliteHttpClient(transport=httpx.MockTransport(handler), min_delay=0)
    company = get_or_create_company(db, "Acme", "https://acme.ma")
    found = {c.email for c in contacts_from_website(db, company, http)}
    assert found == {"recrutement@acme.ma", "careers@acme.ma"}  # no personal, sales or third-party addresses
    assert all(c.verification_status == "verified_official" for c in company.contacts)


def test_no_contact_means_not_found(db):
    job = _job(db, description="Apply on our portal.")
    contacts_from_offer(db, job, job.company)
    assert best_contact(job.company, job) is None


def test_website_inferred_from_apply_url_not_job_board(db):
    company = get_or_create_company(db, "Zeta")
    infer_website(company, "https://remotive.com/remote-jobs/x", "")
    assert company.website is None
    infer_website(company, "https://careers.zeta.io/jobs/1", "")
    assert company.domain == "careers.zeta.io"


def test_company_research_reads_official_site(db):
    html = (
        '<html><head><meta name="description" content="Zeta builds logistics software for Africa.">'
        '</head><a href="https://www.linkedin.com/company/zeta">in</a></html>'
    )
    http = PoliteHttpClient(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, text="User-agent: *\nAllow: /" if r.url.path == "/robots.txt" else html)
        ),
        min_delay=0,
    )
    company = get_or_create_company(db, "Zeta", "https://zeta.io")
    research_company(db, company, http)
    assert company.summary.startswith("Zeta builds") and company.info_source_url.startswith("https://zeta.io")
    assert company.linkedin_url.endswith("/company/zeta")


def test_application_method_classification(db):
    assert (
        classify_application_method(_job(db, title="a", description="Envoyez votre CV à rh@acme.ma"), None)
        == "direct_email"
    )
    assert (
        classify_application_method(_job(db, title="b", apply_url="https://boards.greenhouse.io/acme/1"), None)
        == "career_portal"
    )
    j = _job(db, title="c", apply_url="https://www.linkedin.com/jobs/view/1", description="Easy Apply")
    assert classify_application_method(j, None) == "linkedin_easy_apply"
    assert (
        classify_application_method(_job(db, title="d", apply_url="https://www.rekrute.com/offre-1"), None)
        == "external_platform"
    )


def test_language_selection_rules(db):
    fr_job = _job(db, title="Dev", country="Morocco", language="fr")
    en_ma_job = _job(db, title="Dev2", country="Morocco", language="en")
    de_job = _job(db, title="Dev3", country="Germany", language="de", remote_scope="worldwide")
    ar_job = _job(db, title="Dev4", country="Morocco", language="ar")
    langs = [{"language": "French"}, {"language": "English"}, {"language": "Arabic"}]
    assert select_language(fr_job, None, langs)[0] == "fr"
    assert select_language(en_ma_job, None, langs)[0] == "en"
    assert select_language(de_job, None, langs)[0] == "en"
    assert select_language(ar_job, None, langs, ["fr", "en", "ar"])[0] == "ar"
    assert select_language(ar_job, None, langs, ["fr", "en"])[0] == "fr"
    assert select_language(fr_job, None, langs, manual="en")[0] == "en"
    recipient = HRContact(
        email="hr@x.com", contact_type="hr", source_url="u", verification_status="verified_official", language_hint="en"
    )
    assert select_language(fr_job, recipient, langs)[0] == "en"


class _Profile:
    """Minimal stand-in for CandidateProfile."""

    def __init__(self):
        from app.models import CandidateSkill

        self.user_id = 1
        self.full_name, self.phone, self.email, self.links = "Yasmine Benali", "+212 600000000", "y@example.com", []
        self.headline, self.summary = "AI developer", ""
        self.education = [
            {"institution": "ENI Exemple", "degree": "Troisième année — Cycle ingénieur", "in_progress": True}
        ]
        self.experience, self.certifications, self.languages = [], [], [{"language": "French"}, {"language": "English"}]
        self.projects = [
            {
                "name": "Chatbot RAG",
                "subtitle": "",
                "description": "Assistant documentaire.",
                "technologies": ["Python", "FastAPI", "PyTorch"],
            }
        ]
        self.skills = [
            CandidateSkill(name=n, normalized_name=n.lower(), category="x")
            for n in ("Python", "FastAPI", "PyTorch", "SQL")
        ]


def test_template_emails_are_grounded_and_personalised(db):
    profile = _Profile()
    job1 = _job(
        db, title="Stage IA", company="Alpha", description="Python, PyTorch, FastAPI", employment_type="internship"
    )
    job2 = _job(db, title="Backend Developer", company="Beta", description="Python, SQL, Kubernetes, Java")
    e1 = generate_email(profile, job1, job1.company, None, None, "fr", True, None)
    e2 = generate_email(profile, job2, job2.company, None, None, "en", False, None)
    assert "Alpha" in e1.body and "Stage IA" in e1.subject and "lettre de motivation" in e1.body.lower()
    assert "Beta" in e2.body and e2.language == "en"
    assert "Kubernetes" not in e2.body and "Java" not in e2.body.replace("JavaScript", "")
    assert e1.body != e2.body
    assert validate_grounding(e1.body, profile, job1) == []
    assert "Yasmine Benali" in e1.body


def test_regenerated_variants_differ(db):
    profile = _Profile()
    job = _job(db, title="Data Engineer", company="Gamma", description="Python, SQL")
    bodies = {
        generate_email(profile, job, job.company, None, None, "en", False, None, variant=v).body for v in range(6)
    }
    assert len(bodies) > 1


class _LLM:
    name = "fake"

    def __init__(self, body):
        self.body = body

    def complete_json(self, *a, **k):
        return {"subject": "Application", "body": self.body}


def test_llm_email_with_invented_skill_is_rejected(db):
    profile = _Profile()
    job = _job(db, title="ML Engineer", company="Delta", description="Python")
    assert (
        build_llm_email(
            _LLM("I have 5 years of Kubernetes and Rust experience."),
            profile,
            job,
            job.company,
            None,
            None,
            "en",
            False,
        )
        is None
    )
    ok = build_llm_email(
        _LLM("Dear team, I build Python and FastAPI services. Best regards, Yasmine Benali"),
        profile,
        job,
        job.company,
        None,
        None,
        "en",
        False,
    )
    assert ok is not None and ok.generator == "llm"


def test_french_templates_are_gender_neutral(db):
    """The candidate's gender is unknown: French e-mails must not use gendered adjectives."""
    profile = _Profile()
    job = _job(db, title="Stage Data", company="Omega", description="Python, SQL", employment_type="internship")
    for variant in range(8):
        body = generate_email(profile, job, job.company, None, None, "fr", True, None, variant=variant).body
        for word in ("Étudiant ", "étudiant ", "heureux", "ravi ", "motivé ", "passionné "):
            assert word not in body, (variant, word)
        assert "à ENI" not in body and "à École" not in body


def test_smtp_credentials_are_normalised():
    from app.services.email_sender.smtp import normalize_credentials

    assert normalize_credentials("smtp.gmail.com", "me@gmail.com", "w", "abcd efgh ijkl mnop") == (
        "me@gmail.com",
        "abcdefghijklmnop",
    )
    assert normalize_credentials("mail.example.ma", "me@example.ma", "", " secret pass ") == (
        "me@example.ma",
        "secret pass",
    )
    assert normalize_credentials("mail.example.ma", "me@example.ma", "login42", "x") == ("login42", "x")


def test_smtp_disconnect_during_login_explains_the_username(monkeypatch):
    import smtplib

    import pytest

    from app.services.email_sender.base import OutgoingEmail, SendError
    from app.services.email_sender.smtp import SMTPSender

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def starttls(self, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, u, p):
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    msg = OutgoingEmail(sender_email="me@gmail.com", sender_name="Me", to="me@gmail.com", subject="t", body="b")
    with pytest.raises(SendError, match="full e-mail address"):
        SMTPSender("smtp.gmail.com", 587, "w", "x").send(msg)
