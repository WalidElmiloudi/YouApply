"""Re-run location / seniority / employment classification on stored jobs, then re-score every user.

Use after upgrading the classification or scoring rules:

    docker compose exec backend python -m scripts.reclassify_jobs
    # or locally: cd backend && python -m scripts.reclassify_jobs

No network access is needed for the reclassification itself. Re-scoring may call the configured LLM
for promising jobs that were not analysed by it yet.
"""

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import JobOffer, User
from app.services.job_discovery.location import classify_location, detect_employment_type, detect_seniority
from app.services.job_matching.service import match_jobs_for_user


def reclassify(job: JobOffer) -> None:
    loc = classify_location(
        job.location_raw or "",
        job.title,
        job.description or "",
        True if job.work_arrangement == "remote" else None,
        None,
        job.timezone_requirement,
    )
    job.city, job.country = loc.city, loc.country
    job.work_arrangement, job.remote_scope = loc.work_arrangement, loc.remote_scope
    job.eligible_regions = loc.eligible_regions
    job.eligibility_notes = "; ".join(loc.notes)
    job.seniority = detect_seniority(job.title, job.description or "")
    if job.employment_type in (None, "unknown", "internship"):
        job.employment_type = detect_employment_type(job.title, job.description or "")
    job.analysis = {}  # re-analysed (rules first, LLM for promising jobs)


def main() -> int:
    with SessionLocal() as db:
        jobs = list(db.scalars(select(JobOffer)))
        for job in jobs:
            reclassify(job)
        db.commit()
        print(f"Reclassified {len(jobs)} jobs")
        for user in db.scalars(select(User)):
            match_jobs_for_user(db, user, rematch=True)
            db.commit()
            print(f"Re-scored jobs for user #{user.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
