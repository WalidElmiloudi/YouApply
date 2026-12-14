"""Canonical skill taxonomy with FR/EN synonyms.

Used to normalise CV skills and to detect required skills in job descriptions without
an LLM. Extend SKILLS to support new technologies; matching is word-boundary based.
"""

import re
from dataclasses import dataclass

from app.services.text_utils import strip_accents


@dataclass(frozen=True)
class Skill:
    name: str
    category: str
    aliases: tuple[str, ...] = ()
    related: tuple[str, ...] = ()  # canonical names counted as partial matches


_S = Skill
SKILLS: tuple[Skill, ...] = (
    # Languages
    _S("Python", "language", ("python3",)),
    _S("Java", "language", (), ("Kotlin",)),
    _S("JavaScript", "language", ("js", "ecmascript", "es6"), ("TypeScript",)),
    _S("TypeScript", "language", ("ts",), ("JavaScript",)),
    _S("PHP", "language"),
    _S("C", "language", ("langage c", "c language")),
    _S("C++", "language", ("cpp",)),
    _S("C#", "language", ("csharp", ".net c#")),
    _S("Go", "language", ("golang",)),
    _S("Rust", "language"),
    _S("Kotlin", "language"),
    _S("Ruby", "language"),
    _S("R", "language", ("r language", "langage r")),
    _S("SQL", "language", ("t-sql", "pl/sql", "plsql")),
    _S("HTML", "language", ("html5",)),
    _S("CSS", "language", ("css3",)),
    _S("Bash", "language", ("shell scripting", "shell")),
    # Backend
    _S("FastAPI", "backend", ("fast api",), ("Flask", "Django")),
    _S("Django", "backend", (), ("FastAPI", "Flask")),
    _S("Flask", "backend", (), ("FastAPI", "Django")),
    _S("Laravel", "backend", (), ("Symfony",)),
    _S("Symfony", "backend", (), ("Laravel",)),
    _S("Spring Boot", "backend", ("spring", "springboot"), ()),
    _S("Node.js", "backend", ("nodejs", "node js", "node"), ("Express",)),
    _S("Express", "backend", ("express.js", "expressjs"), ("Node.js",)),
    _S("NestJS", "backend", ("nest.js",), ("Node.js",)),
    _S(".NET", "backend", ("dotnet", "asp.net", ".net core")),
    _S("REST API", "backend", ("rest", "restful", "api rest", "apis rest", "rest apis", "restful api")),
    _S("GraphQL", "backend"),
    _S("Microservices", "backend", ("microservice", "micro-services", "microservices architecture")),
    _S("OOP", "backend", ("object-oriented programming", "programmation orientée objet", "poo", "object oriented")),
    _S("MVC", "backend", ("architecture mvc", "model-view-controller")),
    # Frontend
    _S("React", "frontend", ("react.js", "reactjs"), ("Next.js", "Vue.js", "Angular")),
    _S("Next.js", "frontend", ("nextjs",), ("React",)),
    _S("Angular", "frontend", ("angularjs",), ("React", "Vue.js")),
    _S("Vue.js", "frontend", ("vue", "vuejs"), ("React", "Angular")),
    _S("Tailwind CSS", "frontend", ("tailwind", "tailwindcss"), ("CSS",)),
    _S("Bootstrap", "frontend"),
    # Data / AI
    _S(
        "Machine Learning",
        "ai",
        ("ml", "apprentissage automatique", "machine-learning"),
        ("Deep Learning", "Data Science"),
    ),
    _S(
        "Deep Learning",
        "ai",
        ("dl", "apprentissage profond", "réseaux de neurones", "neural networks", "neural network"),
        ("Machine Learning",),
    ),
    _S("NLP", "ai", ("natural language processing", "traitement du langage naturel", "tal"), ("LLM",)),
    _S(
        "Computer Vision", "ai", ("vision par ordinateur", "image processing", "traitement d'images"), ("CNN", "OpenCV")
    ),
    _S("CNN", "ai", ("convolutional neural network", "convolutional neural networks"), ("Computer Vision",)),
    _S(
        "LLM",
        "ai",
        ("large language models", "large language model", "llms", "genai", "generative ai", "ia générative"),
        ("NLP",),
    ),
    _S("RAG", "ai", ("retrieval augmented generation", "retrieval-augmented generation"), ("LLM",)),
    _S("LangChain", "ai", (), ("LLM",)),
    _S("TensorFlow", "ai", ("tensorflow/keras", "tf"), ("Keras", "PyTorch")),
    _S("Keras", "ai", (), ("TensorFlow",)),
    _S("PyTorch", "ai", ("torch",), ("TensorFlow",)),
    _S("scikit-learn", "ai", ("sklearn", "scikit learn"), ("Machine Learning",)),
    _S("YOLO", "ai", ("yolov5", "yolov8", "yolov11"), ("Computer Vision",)),
    _S("OpenCV", "ai", ("cv2",), ("Computer Vision",)),
    _S("Hugging Face", "ai", ("huggingface", "transformers"), ("NLP", "LLM")),
    _S("Data Science", "data", ("data scientist", "science des données"), ("Machine Learning",)),
    _S("Data Analysis", "data", ("data analytics", "analyse de données", "data analyst"), ("Data Science",)),
    _S("pandas", "data", (), ("NumPy",)),
    _S("NumPy", "data", (), ("pandas",)),
    _S("Matplotlib", "data", (), ("Seaborn",)),
    _S("Seaborn", "data", (), ("Matplotlib",)),
    _S("Power BI", "data", ("powerbi",), ("Tableau",)),
    _S("Tableau", "data", (), ("Power BI",)),
    _S("Spark", "data", ("apache spark", "pyspark")),
    _S("Airflow", "data", ("apache airflow",)),
    _S("ETL", "data", ("elt",)),
    _S("Statistics", "data", ("statistiques", "statistical analysis")),
    _S("MLflow", "mlops", (), ("MLOps",)),
    _S("MLOps", "mlops", ("ml ops",), ("MLflow",)),
    _S("Streamlit", "data"),
    # Databases
    _S("PostgreSQL", "database", ("postgres", "postgresql", "psql"), ("MySQL", "SQL")),
    _S("MySQL", "database", ("mariadb",), ("PostgreSQL", "SQL")),
    _S("MongoDB", "database", ("mongo",)),
    _S("Redis", "database"),
    _S("Oracle", "database", ("oracle db",)),
    _S("SQL Server", "database", ("mssql", "microsoft sql server")),
    _S("Elasticsearch", "database", ("elastic search",)),
    # DevOps / tools
    _S("Docker", "devops", ("docker compose", "docker-compose"), ("Kubernetes",)),
    _S("Kubernetes", "devops", ("k8s",), ("Docker",)),
    _S("Git", "tool", ("github", "gitlab", "bitbucket")),
    _S("CI/CD", "devops", ("ci cd", "github actions", "gitlab ci", "jenkins")),
    _S("Linux", "devops", ("unix", "ubuntu")),
    _S("AWS", "cloud", ("amazon web services",), ("Azure", "GCP")),
    _S("Azure", "cloud", ("microsoft azure",), ("AWS", "GCP")),
    _S("GCP", "cloud", ("google cloud", "google cloud platform"), ("AWS", "Azure")),
    _S("Postman", "tool"),
    _S("Jupyter", "tool", ("jupyter notebook", "jupyter notebooks")),
    _S("Jira", "tool"),
    _S("Trello", "tool"),
    _S("Figma", "tool"),
    _S("Agile", "method", ("scrum", "kanban", "méthodes agiles", "agile methodology")),
    _S("Unit Testing", "method", ("pytest", "junit", "tests unitaires", "unit tests", "tdd")),
    _S("ServiceNow", "tool"),
)

_BY_NAME = {s.name.lower(): s for s in SKILLS}


def _norm(text: str) -> str:
    return strip_accents(text.lower())


def _pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(_norm(term))
    return re.compile(rf"(?<![a-z0-9+#]){escaped}(?![a-z0-9+#])")


# Very short or ambiguous aliases are only accepted when they appear in a skills context.
_AMBIGUOUS = {
    "c",
    "r",
    "go",
    "ml",
    "dl",
    "ts",
    "js",
    "tf",
    "tal",
    "poo",
    "node",
    "shell",
    "rest",
    "vue",
    "spring",
    "mongo",
}
_PATTERNS: list[tuple[Skill, str, re.Pattern[str]]] = []
for _skill in SKILLS:
    for _term in (_skill.name, *_skill.aliases):
        _PATTERNS.append((_skill, _term, _pattern(_term)))


def get_skill(name: str) -> Skill | None:
    key = name.strip().lower()
    if key in _BY_NAME:
        return _BY_NAME[key]
    norm = _norm(name.strip())
    for skill, term, _ in _PATTERNS:
        if _norm(term) == norm:
            return skill
    return None


def canonical_name(name: str) -> str:
    skill = get_skill(name)
    return skill.name if skill else name.strip()


def category_of(name: str) -> str:
    skill = get_skill(name)
    return skill.category if skill else "other"


def extract_skills(text: str, strict: bool = True) -> list[str]:
    """Return canonical skill names found in text (ordered by first occurrence).

    With strict=True, ambiguous short aliases (C, R, Go, ML...) are only matched when written
    in a list-like context (next to a comma, slash, pipe, colon or parenthesis).
    """
    norm = _norm(text)
    found: dict[str, int] = {}
    for skill, term, pattern in _PATTERNS:
        for m in pattern.finditer(norm):
            if strict and _norm(term) in _AMBIGUOUS:
                window = norm[max(0, m.start() - 2) : m.end() + 2]
                if not re.search(r"[,/|:;()•\-]", window):
                    continue
                if _norm(term) == "go" and re.search(r"\bgo\b\s*(to|on|ahead|live)", norm[m.start() : m.end() + 8]):
                    continue
            found.setdefault(skill.name, m.start())
            break
    return [name for name, _ in sorted(found.items(), key=lambda kv: kv[1])]


def related_skills(name: str) -> set[str]:
    skill = get_skill(name)
    if not skill:
        return set()
    rel = set(skill.related)
    rel.update(s.name for s in SKILLS if skill.name in s.related)
    return rel
