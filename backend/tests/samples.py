"""Fictional sample CVs and jobs used by the tests (no real personal data)."""

import io

SAMPLE_CV_TEXT_FR = """YASMINE BENALI
Développeuse IA | Data Scientist Junior
+212 600000000 | yasmine.benali@example.com
[Rabat, Maroc] | github.com/yasmine-example
Profil
Étudiante en troisième année d'ingénierie informatique, passionnée par l'intelligence artificielle et le développement backend.
Compétences techniques
Langages : Python, SQL, JavaScript
Back-end : FastAPI, Django, API REST
IA et Data : Machine Learning, Deep Learning, PyTorch, scikit-learn, pandas, NumPy
Outils : Git, Docker, Jupyter Notebook
Expérience professionnelle
Stagiaire Data Science — Société Exemple 2024 – 2024
Analyse de données clients et création de modèles de prédiction avec Python et scikit-learn.
Projets
Chatbot RAG — Assistant documentaire
Assistant de questions-réponses sur des documents internes avec un pipeline RAG.
Technologies : Python, FastAPI, PyTorch, Docker.
Formation
École Nationale d'Ingénieurs Exemple 2022 – En cours
Troisième année — Cycle ingénieur en informatique.
Lycée Exemple 2021 – 2022
Baccalauréat — Sciences Mathématiques.
Certifications
AWS Cloud Practitioner
Certification d'introduction au cloud AWS.
Langues
Arabe (langue maternelle) | Français (courant) | Anglais (B2)
"""

SAMPLE_CV_TEXT_EN = """JOHN DOE
Backend Developer
+1 555 0100 | john.doe@example.org
Summary
Backend developer focused on Python services.
Skills
Python, Django, PostgreSQL, Docker, AWS, Kubernetes
Experience
Backend Engineer — Example Corp 2019 – 2023
Built REST APIs with Django and PostgreSQL.
Education
Example University 2015 – 2019
Bachelor of Science in Computer Science.
Languages
English (native), Spanish (intermediate)
"""


def make_pdf_cv(text: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    from app.services.email_generator.cover_letter import FONT_CANDIDATES

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    font = "Helvetica"
    from pathlib import Path

    for path in FONT_CANDIDATES["latin"]:
        if Path(path).exists():
            if "TestSans" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("TestSans", path))
            font = "TestSans"
            break
    pdf.setFont(font, 9)
    y = 800
    for line in text.splitlines():
        pdf.drawString(40, y, line)
        y -= 13
    pdf.save()
    return buffer.getvalue()


def make_docx_cv(text: str) -> bytes:
    import docx

    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
