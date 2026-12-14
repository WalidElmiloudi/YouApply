import io
import zipfile

import pytest

from app.services.cv_parser.extraction import CVFileError, detect_kind, extract_text
from app.services.cv_parser.pipeline import enrich_with_llm, process_cv_text
from app.services.cv_parser.rules import parse_cv_text
from tests.samples import SAMPLE_CV_TEXT_EN, SAMPLE_CV_TEXT_FR, make_docx_cv, make_pdf_cv


def test_parse_french_cv_sections():
    cv = parse_cv_text(SAMPLE_CV_TEXT_FR)
    assert cv.full_name == "Yasmine Benali"
    assert cv.email == "yasmine.benali@example.com"
    assert cv.phone.replace(" ", "") == "+212600000000"
    assert cv.location == "Rabat, Maroc"
    assert cv.language == "fr"
    names = {s["name"] for s in cv.skills}
    assert {"Python", "FastAPI", "Django", "PyTorch", "scikit-learn", "Docker", "REST API"} <= names
    assert cv.is_student
    assert cv.education[0]["in_progress"] is True
    assert cv.projects[0]["name"] == "Chatbot RAG"
    assert "FastAPI" in cv.projects[0]["technologies"]
    assert cv.certifications[0]["name"] == "AWS Cloud Practitioner"
    langs = {l["language"]: l["cefr"] for l in cv.languages}
    assert langs == {"Arabic": "native", "French": "C1", "English": "B2"}
    assert cv.experience and cv.experience[0]["company"] == "Société Exemple"


def test_parse_english_cv_experience_years():
    cv = parse_cv_text(SAMPLE_CV_TEXT_EN)
    assert cv.full_name == "John Doe"
    assert cv.years_experience == pytest.approx(4.0)
    assert cv.education_level == 3
    assert {"Python", "Django", "Kubernetes"} <= {s["name"] for s in cv.skills}
    assert {l["language"] for l in cv.languages} == {"English", "Spanish"}


def test_never_invents_skills():
    cv = parse_cv_text(SAMPLE_CV_TEXT_FR)
    names = {s["name"].lower() for s in cv.skills}
    for absent in ("kubernetes", "react", "java", "tensorflow"):
        assert absent not in names


def test_pdf_and_docx_extraction():
    kind, text = extract_text("cv.pdf", make_pdf_cv(SAMPLE_CV_TEXT_FR))
    assert kind == "pdf" and "Yasmine" in text.title()
    kind, text = extract_text("cv.docx", make_docx_cv(SAMPLE_CV_TEXT_FR))
    assert kind == "docx" and "FastAPI" in text


@pytest.mark.parametrize(
    "name,data",
    [
        ("cv.pdf", b"not a pdf at all"),
        ("cv.docx", b"%PDF-1.4 pretending"),
        ("cv.exe", b"MZ..."),
        ("cv.txt", b"plain"),
    ],
)
def test_rejects_invalid_files(name, data):
    with pytest.raises(CVFileError):
        detect_kind(name, data)


def test_rejects_macro_docx():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("word/document.xml", "<xml/>")
        z.writestr("word/vbaProject.bin", "evil")
    with pytest.raises(CVFileError, match="Macro"):
        detect_kind("cv.docx", buffer.getvalue())


class FakeLLM:
    name = "fake"

    def __init__(self, payload):
        self.payload = payload

    def complete_json(self, *args, **kwargs):
        return self.payload

    def complete_text(self, *args, **kwargs):
        return None

    def embed(self, texts):
        return None


def test_llm_enrichment_drops_hallucinated_facts():
    parsed = parse_cv_text(SAMPLE_CV_TEXT_FR)
    llm = FakeLLM(
        {
            "full_name": "",
            "headline": "",
            "location": "",
            "summary": "",
            "skills": ["Kubernetes", "Jupyter Notebook", "Rust"],
            "experience": [
                {
                    "title": "CTO",
                    "company": "Google",
                    "description": "",
                    "start_year": 2020,
                    "end_year": None,
                    "current": True,
                }
            ],
            "certifications": ["Google Cloud Architect", "AWS Cloud Practitioner"],
        }
    )
    enriched, method = enrich_with_llm(parsed, SAMPLE_CV_TEXT_FR, llm)
    names = {s["name"] for s in enriched.skills}
    assert "Kubernetes" not in names and "Rust" not in names
    assert "Jupyter" in names
    assert all(e["company"] != "Google" for e in enriched.experience)
    assert [c["name"] for c in enriched.certifications] == ["AWS Cloud Practitioner"]
    assert method == "rules+llm"


def test_pipeline_without_llm_uses_rules():
    _, method = process_cv_text(SAMPLE_CV_TEXT_FR, None)
    assert method == "rules"


def test_ensure_user_defaults_is_idempotent(db):
    from app.core.security import hash_password
    from app.models import User
    from app.services.profile_service import ensure_user_defaults

    user = User(email="idem@example.com", hashed_password=hash_password("password-123"), full_name="I")
    db.add(user)
    db.flush()
    ensure_user_defaults(db, user)
    ensure_user_defaults(db, user)  # used to insert a second profile row
    db.commit()
    assert user.profile.email == "idem@example.com" and user.preferences and user.automation
