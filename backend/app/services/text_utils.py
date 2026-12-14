"""Small text helpers shared by several services (HTML cleaning, language detection, hashing)."""

import hashlib
import html
import re
import unicodedata

from bs4 import BeautifulSoup

_WS = re.compile(r"[ \t\r\f\v]+")
_MULTI_NL = re.compile(r"\n{3,}")

_FR_WORDS = {
    "le",
    "la",
    "les",
    "des",
    "une",
    "un",
    "et",
    "pour",
    "avec",
    "nous",
    "vous",
    "dans",
    "sur",
    "est",
    "poste",
    "profil",
    "missions",
    "compétences",
    "expérience",
    "stage",
    "recherchons",
    "votre",
    "être",
    "du",
    "au",
    "aux",
    "en",
    "par",
    "ou",
    "qui",
    "que",
    "notre",
    "candidature",
}
_EN_WORDS = {
    "the",
    "and",
    "for",
    "with",
    "you",
    "we",
    "our",
    "are",
    "is",
    "to",
    "of",
    "in",
    "on",
    "your",
    "role",
    "experience",
    "skills",
    "team",
    "will",
    "be",
    "as",
    "an",
    "this",
    "job",
    "requirements",
}
_AR_RANGE = re.compile(r"[؀-ۿ]")


def html_to_text(value: str | None) -> str:
    """Convert HTML (or escaped HTML) into readable plain text."""
    if not value:
        return ""
    if "&lt;" in value and "<" not in value:
        value = html.unescape(value)
    if "<" not in value:
        return clean_whitespace(html.unescape(value))
    soup = BeautifulSoup(value, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    for br in soup.find_all(["br"]):
        br.replace_with("\n")
    for block in soup.find_all(["p", "li", "h1", "h2", "h3", "h4", "div", "tr"]):
        block.insert_after("\n")
    for li in soup.find_all("li"):
        li.insert_before("• ")
    return clean_whitespace(soup.get_text())


def clean_whitespace(text: str) -> str:
    lines = [_WS.sub(" ", line).strip() for line in text.splitlines()]
    return _MULTI_NL.sub("\n\n", "\n".join(lines)).strip()


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def normalize_key(text: str) -> str:
    """Lowercase, accent-free, alphanumeric-only key used for de-duplication."""
    text = strip_accents(text or "").lower()
    text = re.sub(r"\b(sarl|sa|sas|inc|ltd|llc|gmbh|corp|corporation|company|co|group|groupe)\b\.?", " ", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def fingerprint(*parts: str) -> str:
    return hashlib.sha256("|".join(normalize_key(p) for p in parts).encode()).hexdigest()


def detect_language(text: str) -> str:
    """Very small fr/en/ar detector based on script and stop-words. Returns 'fr', 'en' or 'ar'."""
    if not text:
        return "en"
    sample = text[:4000]
    arabic_chars = len(_AR_RANGE.findall(sample))
    letters = sum(c.isalpha() for c in sample) or 1
    if arabic_chars / letters > 0.3:
        return "ar"
    words = re.findall(r"[a-zàâçéèêëîïôûùüÿœæ']+", sample.lower())
    fr = sum(w in _FR_WORDS for w in words)
    en = sum(w in _EN_WORDS for w in words)
    return "fr" if fr > en else "en"


def summarize(text: str, max_chars: int = 400) -> str:
    """Extractive summary: first meaningful sentences up to max_chars."""
    text = clean_whitespace(text).replace("\n", " ")
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out = ""
    for sentence in sentences:
        if len(sentence) < 25:
            continue
        if len(out) + len(sentence) > max_chars:
            break
        out += sentence + " "
    return (out.strip() or text[:max_chars]).strip()


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#.]{2,}", strip_accents(text.lower()))
