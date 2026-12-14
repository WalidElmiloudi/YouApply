import pytest

from app.services.job_discovery.location import (
    Eligibility,
    check_eligibility,
    classify_location,
    detect_employment_type,
    detect_seniority,
)
from app.services.job_matching.analyzer import analyze_rules
from app.services.job_matching.scorer import CandidateSnapshot, PreferenceSnapshot, categorize, score_match


@pytest.mark.parametrize(
    "location,remote,description,scope,eligible",
    [
        ("Worldwide", True, "", "worldwide", True),
        ("Casablanca, Morocco", None, "", "morocco", True),
        ("Rabat (Hybride)", None, "", "morocco", True),
        ("Remote - Europe", True, "", "region", False),
        ("US Only", True, "", "country", False),
        ("Remote", True, "You must be based in the EU.", "region", False),
        ("Remote, EMEA", True, "", "region", True),
        ("Remote, Africa", True, "", "region", True),
        ("Anywhere", True, "Core hours UTC-8 to UTC-5", "worldwide", False),
        ("Berlin, Germany", False, "", "onsite", False),
        ("Remote", True, "", "unknown", None),
        ("Télétravail - Maroc", None, "", "morocco", True),
    ],
)
def test_remote_scope_and_eligibility(location, remote, description, scope, eligible):
    info = classify_location(location, "Engineer", description, remote)
    assert info.remote_scope == scope
    assert check_eligibility(info, "Morocco").eligible is eligible


def test_remote_is_not_automatically_worldwide():
    info = classify_location("Remote", "Developer", "Remote position. US citizens only.", True)
    assert check_eligibility(info, "Morocco").eligible is False


def test_seniority_and_employment_type():
    assert detect_seniority("Stage PFE Data Science") == "internship"
    assert detect_seniority("Senior Backend Engineer") == "senior"
    assert detect_seniority("Junior Python Developer") == "junior"
    assert detect_employment_type("Stagiaire IA") == "internship"
    assert detect_employment_type("Developer", "CDI temps plein") == "full_time"
    assert detect_employment_type("Developer", "Mission freelance de 3 mois") == "freelance"


def test_analyzer_required_vs_preferred_and_languages():
    a = analyze_rules(
        "Junior ML Engineer",
        "Requirements:\n• Python, pandas, SQL\n• 2+ years of experience\n"
        "• Master's degree\n• English required; French is a plus\nNice to have: AWS, Airflow",
    )
    assert {"Python", "pandas", "SQL"} <= set(a["required_skills"])
    assert {"AWS", "Airflow"} <= set(a["preferred_skills"])
    assert a["years_min"] == 2 and a["education_level"] == 5
    assert a["languages_required"] == ["English"] and a["languages_preferred"] == ["French"]


def _cand(**kw):
    base = dict(
        skills={"Python", "pandas", "scikit-learn", "FastAPI", "SQL", "Docker"},
        years_experience=0,
        education_level=2,
        is_student=True,
        languages={"French": "C1", "English": "B2", "Arabic": "native"},
        headline="AI developer",
        text="Python machine learning FastAPI pandas",
        projects=[],
        experience=[],
    )
    base.update(kw)
    return CandidateSnapshot(**base)


def _prefs(**kw):
    base = dict(
        weights={},
        fields=["Machine Learning", "Data Science"],
        keywords=["python"],
        seniority_levels=["internship", "junior", "entry"],
        work_arrangements=["onsite", "hybrid", "remote"],
        employment_types=[],
        local_cities=[],
        excluded_keywords=[],
        excluded_companies=[],
    )
    base.update(kw)
    return PreferenceSnapshot(**base)


def _score(analysis, eligibility=Eligibility(True, "Worldwide remote"), cand=None, prefs=None, **job):
    defaults = dict(
        title="Junior Machine Learning Engineer",
        description="ML role",
        company_name="Acme",
        seniority="junior",
        work_arrangement="remote",
        employment_type="full_time",
        city=None,
    )
    defaults.update(job)
    return score_match(
        analysis=analysis, eligibility=eligibility, cand=cand or _cand(), prefs=prefs or _prefs(), **defaults
    )


BASE = {
    "required_skills": ["Python", "pandas", "scikit-learn", "SQL"],
    "preferred_skills": ["AWS"],
    "years_min": None,
    "education_level": None,
    "languages_required": ["English"],
    "languages_preferred": [],
}


def test_good_fit_scores_high_and_explains():
    result = _score(BASE)
    assert result.score >= 85 and result.category == "excellent"
    assert {"Python", "pandas", "scikit-learn", "SQL"} <= set(result.matching_skills)
    assert result.missing_skills == ["AWS"]
    assert "Worldwide remote" in result.explanation
    assert result.recommendation.startswith("Apply")


def test_missing_one_preferred_skill_does_not_reject():
    result = _score({**BASE, "preferred_skills": ["Kubernetes"]})
    assert result.category in ("excellent", "good")


def test_ineligible_location_caps_score():
    result = _score(BASE, Eligibility(False, "Remote restricted to eu"))
    assert result.score <= 40 and not result.eligible
    assert result.recommendation.startswith("Skip")


def test_senior_role_and_experience_gap_lower_score():
    result = _score({**BASE, "years_min": 7}, seniority="senior", title="Senior Data Scientist")
    assert result.score < 70
    assert any("years" in w for w in result.weaknesses)


def test_related_skills_count_partially():
    result = _score({**BASE, "required_skills": ["Flask"]})
    assert any("related" in s for s in result.matching_skills)


def test_weights_are_configurable():
    analysis = {**BASE, "required_skills": ["Rust", "Go"]}
    default = _score(analysis).score
    skills_heavy = _score(
        analysis,
        prefs=_prefs(
            weights={"skills": 90, "experience": 2, "education": 2, "title": 2, "location": 2, "languages": 2}
        ),
    ).score
    assert skills_heavy < default


def test_exclusions_apply():
    result = _score(BASE, prefs=_prefs(excluded_companies=["Acme"]))
    assert result.score <= 10


@pytest.mark.parametrize(
    "score,cat", [(90, "excellent"), (85, "excellent"), (70, "good"), (55, "potential"), (54.9, "low")]
)
def test_categories(score, cat):
    assert categorize(score) == cat


def test_senior_role_never_ranks_good_for_junior_profile():
    result = _score({**BASE, "years_min": 5}, seniority="senior", title="Senior Machine Learning Engineer")
    assert result.score <= 60 and result.recommendation.startswith("Probably too senior")


def test_off_field_job_without_skills_is_low():
    analysis = {**BASE, "required_skills": [], "preferred_skills": []}
    result = _score(analysis, title="Réceptionniste hôtel", description="Accueil des clients, réservations.")
    assert result.category == "low"


def test_skill_named_in_title_weighs_more():
    analysis = {**BASE, "required_skills": ["Ruby", "Python", "SQL", "Git"]}
    in_title = _score(analysis, title="Backend Engineer (Ruby)").breakdown["skills"]["score"]
    not_in_title = _score(analysis, title="Backend Engineer").breakdown["skills"]["score"]
    assert in_title < not_in_title


def test_south_africa_is_not_the_africa_region():
    info = classify_location("Egypt, South Africa", "Python Tutor", "", True)
    assert check_eligibility(info, "Morocco").eligible is False
    assert check_eligibility(classify_location("Remote, Africa", "Dev", "", True), "Morocco").eligible is True


def test_nordics_and_executive_titles():
    assert check_eligibility(classify_location("Nordics", "Sales Specialist", "", True), "Morocco").eligible is False
    assert detect_seniority("CTO & Co-Founder") == "senior"


def test_missing_core_technology_caps_score():
    analysis = {**BASE, "required_skills": ["Ruby", "Python", "SQL", "pandas"]}
    result = _score(analysis, title="Backend Engineer (Ruby)")
    assert result.score <= 65 and any("Ruby" in w for w in result.weaknesses)


def test_region_in_title_and_sales_roles():
    info = classify_location("Anywhere in the World", "Lakebase Sales Specialist, Nordics", "", True)
    assert check_eligibility(info, "Morocco").eligible is False
    result = _score({**BASE, "required_skills": ["SQL"]}, title="Sales Specialist")
    assert result.score <= 50
