"""Rule-based CV parser (French and English CVs).

It only copies information that is literally present in the CV text, and it never
infers qualifications.
"""

import re
from dataclasses import dataclass, field

from app.services.job_matching.skills import category_of, extract_skills, get_skill
from app.services.text_utils import detect_language, strip_accents

SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "summary": (
        "profil",
        "profile",
        "resume",
        "summary",
        "about me",
        "a propos",
        "objectif",
        "objective",
        "professional summary",
        "profil professionnel",
        "presentation",
    ),
    "skills": (
        "competences",
        "competences techniques",
        "skills",
        "technical skills",
        "hard skills",
        "compétences cles",
        "tech stack",
        "technologies",
        "savoir-faire",
        "outils et technologies",
    ),
    "experience": (
        "experience",
        "experiences",
        "experience professionnelle",
        "experiences professionnelles",
        "work experience",
        "professional experience",
        "employment",
        "stages",
        "internships",
        "parcours professionnel",
        "work history",
    ),
    "education": (
        "formation",
        "formations",
        "education",
        "etudes",
        "academic background",
        "diplomes",
        "parcours academique",
        "cursus",
    ),
    "projects": (
        "projets",
        "projects",
        "projets academiques",
        "projets personnels",
        "realisations",
        "academic projects",
        "personal projects",
        "projets selectionnes",
        "selected projects",
    ),
    "certifications": (
        "certifications",
        "certification",
        "certificats",
        "licenses certifications",
        "licences et certifications",
        "certificates",
    ),
    "languages": ("langues", "languages", "langues et centres d interet", "languages and interests"),
    "interests": ("centres d interet", "loisirs", "interests", "hobbies", "activites"),
}

LANGUAGE_NAMES = {
    "arabe": "Arabic",
    "arabic": "Arabic",
    "darija": "Arabic (Darija)",
    "francais": "French",
    "french": "French",
    "anglais": "English",
    "english": "English",
    "espagnol": "Spanish",
    "spanish": "Spanish",
    "allemand": "German",
    "german": "German",
    "italien": "Italian",
    "italian": "Italian",
    "amazigh": "Amazigh",
    "tamazight": "Amazigh",
    "berbere": "Amazigh",
    "portugais": "Portuguese",
    "portuguese": "Portuguese",
    "chinois": "Chinese",
    "chinese": "Chinese",
    "turc": "Turkish",
    "turkish": "Turkish",
}

MOROCCAN_CITIES = (
    "Casablanca",
    "Rabat",
    "Marrakech",
    "Marrakesh",
    "Tanger",
    "Tangier",
    "Agadir",
    "Fès",
    "Fes",
    "Fez",
    "Meknès",
    "Meknes",
    "Kenitra",
    "Kénitra",
    "Oujda",
    "Safi",
    "Tétouan",
    "Tetouan",
    "El Jadida",
    "Mohammedia",
    "Béni Mellal",
    "Beni Mellal",
    "Nador",
    "Laâyoune",
    "Laayoune",
    "Khouribga",
    "Settat",
    "Salé",
    "Sale",
    "Essaouira",
    "Ouarzazate",
    "Benguerir",
    "Taza",
    "Errachidia",
    "Dakhla",
    "Temara",
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+|00)?\d[\d\s.\-()]{7,16}\d")
YEAR_RE = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")
ONGOING_RE = re.compile(r"(?i)\b(en cours|present|présent|aujourd'?hui|current|now|actuel|ongoing)\b")
URL_RE = re.compile(r"(?i)\b(?:https?://)?(?:www\.)?(github\.com|linkedin\.com/in|gitlab\.com)/[\w\-./]+")


@dataclass
class ParsedCV:
    full_name: str = ""
    headline: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[str] = field(default_factory=list)
    summary: str = ""
    skills: list[dict] = field(default_factory=list)  # {"name", "category"}
    experience: list[dict] = field(default_factory=list)
    education: list[dict] = field(default_factory=list)
    projects: list[dict] = field(default_factory=list)
    certifications: list[dict] = field(default_factory=list)
    languages: list[dict] = field(default_factory=list)
    interests: list[str] = field(default_factory=list)
    years_experience: float = 0.0
    education_level: int = 0
    is_student: bool = False
    language: str = "en"

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def _key(line: str) -> str:
    text = strip_accents(line.lower()).replace("’", " ").replace("'", " ")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]+", " ", text)).strip()


def _section_of(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 45 or stripped.endswith((".", ",")):
        return None
    key = _key(stripped)
    for section, aliases in SECTION_ALIASES.items():
        for alias in aliases:
            alias_key = _key(alias)
            if key == alias_key or (
                key.startswith(alias_key + " ") and len(key) <= len(alias_key) + 25 and ":" not in stripped
            ):
                return section
    return None


def split_sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    header: list[str] = []
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        section = _section_of(line)
        if section:
            current = section
            sections.setdefault(section, [])
            continue
        if current is None:
            header.append(line)
        else:
            sections[current].append(line)
    return header, sections


def _clean_bracket(value: str) -> str:
    return value.strip().strip("[]").strip()


def _parse_header(header: list[str], text: str, cv: ParsedCV) -> None:
    email = EMAIL_RE.search(text)
    cv.email = email.group(0) if email else ""
    for line in header + text.splitlines()[:15]:
        for candidate in PHONE_RE.findall(line):
            digits = re.sub(r"\D", "", candidate)
            if 9 <= len(digits) <= 14 and not YEAR_RE.fullmatch(candidate.strip()):
                cv.phone = candidate.strip()
                break
        if cv.phone:
            break
    cv.links = sorted({m.group(0) for m in URL_RE.finditer(text)})

    for line in header[:4]:
        cleaned = re.sub(r"[^A-Za-zÀ-ÿ' \-]", "", line).strip()
        words = cleaned.split()
        if 2 <= len(words) <= 5 and not EMAIL_RE.search(line) and len(cleaned) <= 60:
            cv.full_name = " ".join(w.capitalize() if w.isupper() else w for w in words)
            idx = header.index(line)
            if idx + 1 < len(header) and not EMAIL_RE.search(header[idx + 1]) and not PHONE_RE.search(header[idx + 1]):
                cv.headline = header[idx + 1].strip()
            break

    # Location: bracketed "City, Country" or a known Moroccan city in the header.
    header_text = " ".join(header)
    for match in re.finditer(r"\[([^\]]+)\]", header_text):
        value = match.group(1)
        if "," in value and not EMAIL_RE.search(value) and not re.search(r"\d{5,}", value):
            cv.location = value.strip()
            break
    if not cv.location:
        for city in MOROCCAN_CITIES:
            if re.search(rf"\b{re.escape(city)}\b", header_text, re.I):
                cv.location = f"{city}, Morocco"
                break


def _years(line: str) -> list[int]:
    return [int(y) for y in YEAR_RE.findall(line)]


def _split_entries(lines: list[str]) -> list[list[str]]:
    """Group lines into entries. A new entry starts on a line containing a year,
    or on a title-like line (no trailing period) following a description line."""
    entries: list[list[str]] = []
    for line in lines:
        starts_new = bool(_years(line)) or ONGOING_RE.search(line) is not None
        if not entries:
            entries.append([line])
            continue
        prev = entries[-1][-1]
        title_like = not line.rstrip().endswith((".", ",", ";")) and len(line) < 110
        if starts_new and not _years(prev) or (title_like and prev.rstrip().endswith(".") and len(entries[-1]) > 1):
            entries.append([line])
        else:
            entries[-1].append(line)
    return entries


def _date_span(line: str) -> tuple[int | None, int | None, bool]:
    years = _years(line)
    ongoing = ONGOING_RE.search(line) is not None
    if not years:
        return None, None, ongoing
    start = years[0]
    end = years[1] if len(years) > 1 else (None if ongoing else years[0])
    return start, end, ongoing


def _strip_dates(line: str) -> str:
    line = YEAR_RE.sub("", line)
    line = ONGOING_RE.sub("", line)
    return re.sub(r"[\s–\-—/|,]+$", "", re.sub(r"\s{2,}", " ", line)).strip(" –-—|")


_LEVEL_PATTERNS = [
    (8, r"doctorat|ph\.?d|doctorate"),
    (5, r"master|ing[ée]nieur|engineer(ing)? degree|bac\s*\+\s*5|msc|mba|cycle d.ing"),
    (3, r"licence|bachelor|bac\s*\+\s*3|bsc|license"),
    (2, r"\bdut\b|\bbts\b|deug|bac\s*\+\s*2|technicien sp[ée]cialis[ée]|associate degree|deust"),
    (0, r"baccalaur[ée]at|high school|lyc[ée]e"),
]
_YEAR_OF_STUDY = re.compile(
    r"(?i)\b(premi[eè]re|1[eè]re|deuxi[eè]me|2[eè]me|troisi[eè]me|3[eè]me|first|second|third)\s+(ann[ée]e|year)"
)
_ORDINAL = {
    "premiere": 1,
    "1ere": 1,
    "first": 1,
    "deuxieme": 2,
    "2eme": 2,
    "second": 2,
    "troisieme": 3,
    "3eme": 3,
    "third": 3,
}


def _parse_education(lines: list[str]) -> tuple[list[dict], int, bool]:
    entries = []
    level = 0
    student = False
    for group in _split_entries(lines):
        start, end, ongoing = _date_span(group[0])
        institution = _strip_dates(group[0])
        degree = group[1].rstrip(".") if len(group) > 1 else ""
        joined = strip_accents(" ".join(group).lower())
        entry_level = 0
        for lvl, pattern in _LEVEL_PATTERNS:
            if re.search(pattern, joined):
                entry_level = lvl
                break
        year_match = _YEAR_OF_STUDY.search(strip_accents(" ".join(group)))
        if ongoing:
            student = True
            if year_match:
                n = _ORDINAL.get(strip_accents(year_match.group(1).lower()), 1)
                level = max(level, n - 1)
        elif entry_level:
            level = max(level, entry_level)
        entries.append(
            {
                "institution": institution,
                "degree": degree,
                "details": " ".join(group[2:]).strip(),
                "start_year": start,
                "end_year": end,
                "in_progress": ongoing,
            }
        )
    return entries, level, student


def _parse_experience(lines: list[str]) -> tuple[list[dict], float]:
    entries = []
    total = 0.0
    for group in _split_entries(lines):
        start, end, ongoing = _date_span(group[0])
        header = _strip_dates(group[0])
        role, _, company = header.partition(" — ") if " — " in header else header.partition(" - ")
        if start:
            from datetime import date

            total += max(0.25, ((end or date.today().year) - start) or 0.25)
        description = " ".join(group[1:])
        entries.append(
            {
                "title": role.strip(),
                "company": company.strip(),
                "description": description,
                "start_year": start,
                "end_year": end,
                "current": ongoing,
                "technologies": extract_skills(description),
            }
        )
    return entries, round(total, 1)


def _parse_titled_items(lines: list[str]) -> list[dict]:
    """Projects / certifications: title line followed by description lines ending with '.'."""
    items: list[dict] = []
    for group in _split_entries(lines):
        title = group[0].strip()
        name, _, subtitle = title.partition(" — ") if " — " in title else (title, "", "")
        body = " ".join(group[1:])
        tech_match = re.search(r"(?i)(technologies|technos?|stack|tools|outils)\s*:\s*(.+)$", body)
        technologies: list[str] = []
        if tech_match:
            technologies = [t.strip(" .") for t in re.split(r"[,;]", tech_match.group(2)) if t.strip(" .")]
            body = body[: tech_match.start()].strip()
        items.append(
            {
                "name": name.strip(),
                "subtitle": subtitle.strip(),
                "description": body.strip(),
                "technologies": technologies,
            }
        )
    return items


def _parse_languages(text_block: str) -> list[dict]:
    langs: list[dict] = []
    for part in re.split(r"[|,;•\n]", text_block):
        cleaned = strip_accents(part.lower())
        for key, name in LANGUAGE_NAMES.items():
            if re.search(rf"\b{key}\b", cleaned):
                level_match = re.search(r"\(([^)]+)\)|[:\-–]\s*(.+)$", part)
                level = (level_match.group(1) or level_match.group(2)).strip() if level_match else ""
                if name not in {l["language"] for l in langs}:
                    langs.append({"language": name, "level": level, "cefr": _cefr(level)})
                break
    return langs


def _cefr(level: str) -> str:
    lvl = strip_accents(level.lower())
    explicit = re.search(r"\b([abc][12])\b", lvl)
    if explicit:
        return explicit.group(1).upper()
    if re.search(r"maternelle|native|mother", lvl):
        return "native"
    if re.search(r"bilingue|bilingual|courant|fluent|tres bon|excellent|advanced|avance", lvl):
        return "C1"
    if re.search(r"bon|good|professional|professionnel|intermediaire avance", lvl):
        return "B2"
    if re.search(r"intermediaire|intermediate|moyen", lvl):
        return "B1"
    if re.search(r"notion|basic|debutant|beginner|scolaire|elementary", lvl):
        return "A2"
    return ""


def _parse_skills(lines: list[str]) -> list[str]:
    found: list[str] = []
    for line in lines:
        items = [i.strip(" .") for i in re.split(r"[,;|•]", line) if i.strip(" .")]
        for item in items:
            canon = extract_skills(item, strict=False)
            if canon:
                found.extend(canon)
            elif len(items) >= 2 and 1 <= len(item.split()) <= 3 and len(item) <= 30 and not item.endswith(":"):
                found.append(item)
    return found


def parse_cv_text(text: str) -> ParsedCV:
    cv = ParsedCV(language=detect_language(text))
    header, sections = split_sections(text)
    _parse_header(header, text, cv)

    cv.summary = " ".join(sections.get("summary", [])).strip()

    # Inline "Langues : ..." / "Centres d'intérêt : ..." lines may sit in any section.
    lang_lines, interest_lines = [], []
    for name in list(sections):
        kept = []
        for line in sections[name]:
            k = _key(line.split(":")[0]) if ":" in line else ""
            if k in ("langues", "languages", "langue"):
                lang_lines.append(line.split(":", 1)[1])
            elif k in ("centres d interet", "interets", "interests", "hobbies", "loisirs"):
                interest_lines.append(line.split(":", 1)[1])
            else:
                kept.append(line)
        sections[name] = kept
    if not lang_lines and sections.get("languages"):
        lang_lines = sections["languages"]
    cv.languages = _parse_languages("\n".join(lang_lines))
    interests_text = " ".join(interest_lines) or " ".join(sections.get("interests", []))
    cv.interests = [i.strip(" .") for i in re.split(r"[,;|]| et | and ", interests_text) if i.strip(" .")]

    cv.education, cv.education_level, cv.is_student = _parse_education(sections.get("education", []))
    cv.experience, cv.years_experience = _parse_experience(sections.get("experience", []))
    cv.projects = _parse_titled_items(sections.get("projects", []))
    cv.certifications = [
        {"name": c["name"] + (f" — {c['subtitle']}" if c["subtitle"] else ""), "description": c["description"]}
        for c in _parse_titled_items(sections.get("certifications", []))
    ]

    skill_names = _parse_skills(sections.get("skills", []))
    for project in cv.projects:
        skill_names.extend(s for t in project["technologies"] for s in extract_skills(t, strict=False))
    for exp in cv.experience:
        skill_names.extend(exp["technologies"])
    skill_names.extend(extract_skills(text, strict=True))
    seen: set[str] = set()
    for name in skill_names:
        canon = get_skill(name).name if get_skill(name) else name
        key = canon.lower()
        if key not in seen:
            seen.add(key)
            cv.skills.append({"name": canon, "category": category_of(canon)})
    return cv
