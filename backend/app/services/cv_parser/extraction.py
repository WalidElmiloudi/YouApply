"""Safe text extraction from uploaded CV files (PDF, DOCX)."""

import io
import logging
import re
import zipfile

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"
ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class CVFileError(ValueError):
    """Raised for invalid, unsafe or unreadable CV files."""


def detect_kind(filename: str, data: bytes) -> str:
    """Return 'pdf' or 'docx' after checking extension AND magic bytes."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        if not data.startswith(PDF_MAGIC):
            raise CVFileError("File extension is .pdf but content is not a PDF")
        return "pdf"
    if lower.endswith(".docx"):
        if not data.startswith(ZIP_MAGIC):
            raise CVFileError("File extension is .docx but content is not a DOCX archive")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = archive.namelist()
                if "word/document.xml" not in names:
                    raise CVFileError("DOCX archive has no word/document.xml")
                if any(n.startswith("word/vbaProject") for n in names):
                    raise CVFileError("Macro-enabled documents are not accepted")
                total = sum(info.file_size for info in archive.infolist())
                if total > 100 * 1024 * 1024:
                    raise CVFileError("DOCX archive expands to an unsafe size")
        except zipfile.BadZipFile as exc:
            raise CVFileError("Corrupted DOCX file") from exc
        return "docx"
    raise CVFileError("Only PDF and DOCX files are supported")


def _fix_pdf_text(text: str) -> str:
    text = re.sub(r"\(cid:\d+\)", " ", text)
    return text.replace(" ", " ")


def extract_pdf_text(data: bytes) -> str:
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > 30:
                raise CVFileError("CV has too many pages (max 30)")
            text = "\n".join((page.extract_text(x_tolerance=1.5) or "") for page in pdf.pages)
        if text.strip():
            return _fix_pdf_text(text)
    except CVFileError:
        raise
    except Exception:  # noqa: BLE001 - fall back to pypdf
        logger.info("pdfplumber failed, falling back to pypdf")
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise CVFileError("Encrypted PDFs are not supported")
        return _fix_pdf_text("\n".join(page.extract_text() or "" for page in reader.pages[:30]))
    except CVFileError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CVFileError("Could not read PDF") from exc


def extract_docx_text(data: bytes) -> str:
    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise CVFileError("Could not read DOCX") from exc
    lines = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells if cell.text.strip()))
    return "\n".join(lines)


def extract_text(filename: str, data: bytes) -> tuple[str, str]:
    """Return (kind, text)."""
    kind = detect_kind(filename, data)
    text = extract_pdf_text(data) if kind == "pdf" else extract_docx_text(data)
    if len(text.strip()) < 30:
        raise CVFileError("No readable text found (scanned CVs need OCR, which is not supported yet)")
    return kind, text
