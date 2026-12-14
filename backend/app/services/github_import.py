"""Import projects from the candidate's own public GitHub repositories (official REST API).

Only facts GitHub reports are used: repository name, description, topics, languages and the README text.
Forks are skipped because they are other people's work. The user chooses which repositories become
profile projects, and confirms the account is theirs.
"""

import base64
import logging
import re
from dataclasses import asdict, dataclass, field

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import CandidateProfile, CandidateSkill
from app.services.job_discovery.http import PoliteHttpClient
from app.services.job_matching.skills import canonical_name, category_of, extract_skills, get_skill
from app.services.text_utils import html_to_text, summarize

logger = logging.getLogger(__name__)

API = "https://api.github.com"
USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
MAX_REPOS = 20  # repositories listed per preview
# GitHub linguist names that differ from the skill taxonomy, or are not skills.
MAX_DEEP = 10  # repositories whose README / requirements / notebook are read (anonymous limit: 60 requests/h)
LANGUAGE_ALIASES = {
    "Jupyter Notebook": "Jupyter",
    "Vue": "Vue.js",
    "Shell": "Bash",
    "Dockerfile": "Docker",
    "Blade": "Laravel",
}
IGNORED_LANGUAGES = {"Makefile", "Procfile", "Batchfile", "Roff", "Smarty", "Mako", "Jinja", "Less", "SCSS", "Hack"}
# Python import / package names → skill names (only what the code actually imports or declares).
PY_MODULES = {
    "sklearn": "scikit-learn",
    "scikit-learn": "scikit-learn",
    "torch": "PyTorch",
    "tensorflow": "TensorFlow",
    "keras": "Keras",
    "pandas": "pandas",
    "numpy": "NumPy",
    "matplotlib": "Matplotlib",
    "seaborn": "Seaborn",
    "plotly": "Plotly",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "cv2": "OpenCV",
    "opencv-python": "OpenCV",
    "transformers": "Hugging Face",
    "langchain": "LangChain",
    "streamlit": "Streamlit",
    "flask": "Flask",
    "fastapi": "FastAPI",
    "django": "Django",
    "nltk": "NLTK",
    "spacy": "spaCy",
    "airflow": "Airflow",
    "pyspark": "PySpark",
    "sqlalchemy": "SQLAlchemy",
    "psycopg2": "PostgreSQL",
    "pymongo": "MongoDB",
    "mlflow": "MLflow",
    "openai": "OpenAI API",
    "anthropic": "Claude API",
    "requests": "",
    "scipy": "SciPy",
    "statsmodels": "statsmodels",
}
_IMPORT_RE = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][\w]*)", re.M)


class GitHubError(Exception):
    pass


@dataclass
class RepoCandidate:
    name: str
    url: str
    description: str
    technologies: list[str]
    topics: list[str]
    stars: int
    pushed_at: str | None
    already_in_profile: bool = False
    matches_project: str | None = None  # CV project this repository corresponds to
    readme_skills: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def github_username_from_links(links: list[str]) -> str | None:
    for link in links or []:
        m = re.search(r"github\.com/([A-Za-z0-9-]+)/?$", link.strip().rstrip("/"))
        if m and m.group(1).lower() not in {"orgs", "settings", "topics"}:
            return m.group(1)
    return None


def _headers(accept: str = "application/vnd.github+json") -> dict:
    headers = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return headers


def _get(http: PoliteHttpClient, url: str, params: dict | None = None, accept: str | None = None) -> httpx.Response:
    try:
        return http.get(
            url, params=params, respect_robots=False, headers=_headers(accept or "application/vnd.github+json")
        )
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code == 404:
            raise GitHubError("GitHub user or repository not found") from exc
        if code in (403, 429):
            raise GitHubError("GitHub rate limit reached; try again later or set GITHUB_TOKEN") from exc
        raise GitHubError(f"GitHub API error {code}") from exc
    except httpx.HTTPError as exc:
        raise GitHubError("GitHub is unreachable") from exc


def _technologies(languages: dict[str, int], topics: list[str], readme: str) -> tuple[list[str], list[str]]:
    """Technologies backed by GitHub data: languages (by size), topics and README mentions."""
    techs: list[str] = []
    total = sum(languages.values()) or 1
    for lang, size in sorted(languages.items(), key=lambda kv: -kv[1]):
        if lang in IGNORED_LANGUAGES or size / total < 0.03:
            continue
        name = LANGUAGE_ALIASES.get(lang, lang)
        skill = get_skill(name)
        techs.append(skill.name if skill else name)
    for topic in topics:
        for skill in extract_skills(topic.replace("-", " "), strict=True):
            if skill not in techs:
                techs.append(skill)
    readme_skills = [s for s in extract_skills(readme[:20000], strict=True) if s not in techs]
    return techs, readme_skills


def _skills_from_modules(modules: list[str]) -> list[str]:
    out: list[str] = []
    for mod in modules:
        name = PY_MODULES.get(mod.lower())
        if not name:
            continue
        skill = get_skill(name)
        label = skill.name if skill else name
        if label not in out:
            out.append(label)
    return out


def _code_evidence(http: PoliteHttpClient, owner: str, repo: str) -> tuple[list[str], str]:
    """(technologies imported or declared in the code, first notebook markdown text)."""
    try:
        listing = _get(http, f"{API}/repos/{owner}/{repo}/contents").json()
    except GitHubError:
        return [], ""
    if not isinstance(listing, list):
        return [], ""
    files = {item["name"]: item for item in listing if item.get("type") == "file"}
    if "requirements.txt" in files:
        try:
            raw = http.get(files["requirements.txt"]["download_url"], respect_robots=False).text
        except Exception:
            raw = ""
        modules = [re.split(r"[<>=\[;~ ]", line.strip())[0] for line in raw.splitlines() if line.strip()]
        return _skills_from_modules([m for m in modules if m and not m.startswith("#")]), ""
    notebooks = [f for name, f in files.items() if name.endswith(".ipynb") and (f.get("size") or 0) < 3_000_000]
    if not notebooks:
        return [], ""
    try:
        nb = http.get(notebooks[0]["download_url"], respect_robots=False).json()
    except Exception:
        return [], ""
    code, markdown = [], ""
    for cell in nb.get("cells", []):
        text = "".join(cell.get("source") or [])
        if cell.get("cell_type") == "code":
            code.append(text)
        elif cell.get("cell_type") == "markdown" and not markdown and len(text.strip()) > 40:
            markdown = text
    modules = _IMPORT_RE.findall("\n".join(code))
    return _skills_from_modules(modules), markdown


def _readme(http: PoliteHttpClient, owner: str, repo: str) -> str:
    try:
        data = _get(http, f"{API}/repos/{owner}/{repo}/readme").json()
    except GitHubError:
        return ""
    if data.get("encoding") != "base64":
        return ""
    try:
        raw = base64.b64decode(data.get("content", "")).decode("utf-8", errors="replace")
    except ValueError:
        return ""
    # Drop code blocks, badges and markdown syntax before reading.
    raw = re.sub(r"```.*?```", " ", raw, flags=re.S)
    raw = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", raw)
    raw = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", raw)
    return html_to_text(raw)


def _readme_summary(readme: str) -> str:
    lines = [
        line.strip(" #*-")
        for line in readme.splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "|", "<", "```")) and len(line.strip()) > 30
    ]
    return summarize(" ".join(lines[:6]), 260) if lines else ""


def _stems(name: str) -> set[str]:
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    words = re.split(r"[^A-Za-z0-9]+", words.lower())
    stop = {"v1", "v2", "v3", "ai", "app", "project", "the", "and", "model", "system", "mini"}
    return {w[:6] for w in words if len(w) > 1 and w not in stop and not w.isdigit()}


def match_profile_project(repo_name: str, projects: list[dict]) -> str | None:
    """Name of the CV project this repository most likely is (e.g. 'BrainScan_V2' ↔ 'BrainScan AI')."""
    compact = re.sub(r"(v\d+|[^a-z0-9])", "", repo_name.lower())
    repo_stems = _stems(repo_name)
    for project in projects:
        name = project.get("name") or ""
        if (project.get("url") or "").rstrip("/").lower().endswith("/" + repo_name.lower()):
            return name
        other = re.sub(r"(v\d+|[^a-z0-9])", "", name.lower())
        if len(compact) >= 5 and len(other) >= 5 and (other.startswith(compact) or compact.startswith(other)):
            return name
        if len(repo_stems & _stems(name)) >= 2:
            return name
    return None


def fetch_repositories(
    username: str, profile: CandidateProfile | None = None, http: PoliteHttpClient | None = None
) -> list[RepoCandidate]:
    username = username.strip().lstrip("@")
    if not USERNAME_RE.match(username):
        raise GitHubError("Invalid GitHub username")
    own_http = http is None
    http = http or PoliteHttpClient(min_delay=0.2)
    try:
        repos = _get(http, f"{API}/users/{username}/repos", params={"per_page": 100, "sort": "pushed", "type": "owner"})
        items = [r for r in repos.json() if not r.get("fork") and not r.get("archived") and not r.get("private")]
        items.sort(key=lambda r: (r.get("stargazers_count", 0), r.get("pushed_at") or ""), reverse=True)
        out: list[RepoCandidate] = []
        deep_left = MAX_DEEP
        limited = False
        for repo in items[:MAX_REPOS]:
            # Fallback when rate-limited: the primary language from the listing itself.
            languages = {repo["language"]: 1} if repo.get("language") else {}
            if not limited:
                try:
                    languages = _get(http, f"{API}/repos/{username}/{repo['name']}/languages").json() or languages
                except GitHubError:
                    limited, deep_left = True, 0
            topics = list(repo.get("topics") or [])
            readme, code_skills, notebook_text = "", [], ""
            # Deeper reads only for a few repositories: keeps one preview within the anonymous rate limit.
            if deep_left > 0:
                deep_left -= 1
                try:
                    readme = _readme(http, username, repo["name"])
                    code_skills, notebook_text = _code_evidence(http, username, repo["name"])
                except GitHubError:
                    deep_left = 0  # rate limited: keep what we have
            techs, readme_skills = _technologies(languages, topics, readme)
            techs += [t for t in code_skills if t not in techs]
            readme_skills = [t for t in readme_skills if t not in techs]
            description = (
                (repo.get("description") or "").strip()
                or _readme_summary(readme)
                or _readme_summary(html_to_text(notebook_text))
            )
            url = repo.get("html_url") or f"https://github.com/{username}/{repo['name']}"
            out.append(
                RepoCandidate(
                    name=repo["name"],
                    url=url,
                    description=description[:400],
                    technologies=techs[:12],
                    topics=topics[:10],
                    stars=int(repo.get("stargazers_count") or 0),
                    pushed_at=repo.get("pushed_at"),
                    readme_skills=readme_skills[:10],
                )
            )
        mark_existing(out, profile.projects if profile else [])
        return out
    finally:
        if own_http:
            http.close()


def mark_existing(candidates: list[RepoCandidate], projects: list[dict]) -> None:
    for c in candidates:
        c.matches_project = match_profile_project(c.name, projects or [])
        linked = any((p.get("url") or "").rstrip("/").lower() == c.url.rstrip("/").lower() for p in projects or [])
        c.already_in_profile = linked


def _pretty(name: str) -> str:
    """'smart-doc_assistant' → 'Smart Doc Assistant' (keeps names that already have capitals)."""
    if any(c.isupper() for c in name):
        return name.replace("-", " ").replace("_", " ")
    return " ".join(w.capitalize() for w in re.split(r"[-_]+", name) if w)


def import_repositories(
    db: Session, profile: CandidateProfile, candidates: list[RepoCandidate], selected: list[str], add_skills: bool
) -> tuple[int, list[str]]:
    """Add selected repositories as projects (source='github'), or link them to the matching CV project.
    Returns (projects added or linked, skills added)."""
    wanted = {s.lower() for s in selected}
    projects = [dict(p) for p in profile.projects or []]  # copies, so the JSON column change is detected
    added = 0
    new_skills: list[str] = []
    owned = {s.normalized_name for s in profile.skills}
    for repo in candidates:
        if repo.name.lower() not in wanted or repo.already_in_profile:
            continue
        existing = next((p for p in projects if repo.matches_project and p.get("name") == repo.matches_project), None)
        if existing is not None:
            # Same project as one in the CV: add the link and code-backed technologies, keep the CV wording.
            existing["url"] = repo.url
            existing["technologies"] = list(dict.fromkeys(list(existing.get("technologies") or []) + repo.technologies))
        else:
            projects.append(
                {
                    "name": _pretty(repo.name),
                    "subtitle": "",
                    "description": repo.description,
                    "technologies": repo.technologies,
                    "url": repo.url,
                    "source": "github",
                }
            )
        added += 1
        if add_skills:
            for tech in repo.technologies:  # languages, topics, imports: README mentions are not proof of use
                key = canonical_name(tech).lower()
                if key not in owned and get_skill(tech) is not None:
                    profile.skills.append(
                        CandidateSkill(
                            name=canonical_name(tech), normalized_name=key, category=category_of(tech), source="github"
                        )
                    )
                    owned.add(key)
                    new_skills.append(canonical_name(tech))
    profile.projects = projects
    links = list(profile.links or [])
    if candidates and not github_username_from_links(links):
        owner = candidates[0].url.split("github.com/")[-1].split("/")[0]
        links.append(f"github.com/{owner}")
        profile.links = links
    profile.reviewed = False  # new content: ask the user to look at the profile again
    db.flush()
    return added, new_skills
