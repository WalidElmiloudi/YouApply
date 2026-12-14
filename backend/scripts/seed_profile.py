"""Create (or reuse) an account and load a local CV as its initial profile.

    cd backend
    python -m scripts.seed_profile --email you@example.com --password 'choose-one' --cv ~/Downloads/my_cv.pdf

The CV is copied into the git-ignored data directory. Nothing is sent anywhere: parsing is local unless an AI
provider is configured, and job discovery only runs if you pass --discover.
"""

import argparse
import sys
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import User
from app.services.cv_parser.extraction import CVFileError
from app.services.profile_service import ensure_user_defaults, process_uploaded_cv


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", help="required when the account does not exist yet")
    parser.add_argument("--name", default="")
    parser.add_argument("--cv", required=True, type=Path)
    parser.add_argument("--discover", action="store_true", help="run discovery + matching afterwards")
    args = parser.parse_args()

    if not args.cv.is_file():
        print(f"CV not found: {args.cv}", file=sys.stderr)
        return 1
    settings.ensure_dirs()
    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(engine)

    with SessionLocal() as db:
        email = args.email.strip().lower()
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            if not args.password or len(args.password) < 8:
                print("--password (8+ characters) is required to create the account", file=sys.stderr)
                return 1
            user = User(email=email, hashed_password=hash_password(args.password), full_name=args.name)
            db.add(user)
            db.flush()
            print(f"Created account {email}")
        ensure_user_defaults(db, user)
        try:
            profile = process_uploaded_cv(db, user, args.cv.name, args.cv.read_bytes())
        except CVFileError as exc:
            db.rollback()
            print(f"Could not read the CV: {exc}", file=sys.stderr)
            return 1
        db.commit()
        print(f"Profile: {profile.full_name} — {profile.headline}")
        print(
            f"  {len(profile.skills)} skills, {len(profile.education)} education entries, "
            f"{len(profile.projects)} projects, languages: {', '.join(l['language'] for l in profile.languages)}"
        )
        print("Review it in the dashboard (Profile & CV) before preparing applications.")

        if args.discover:
            from app.services.pipeline import run_cycle

            discovery, reports = run_cycle(db)
            mine = next((r for r in reports if r.user_id == user.id), None)
            print(f"Discovery: {discovery.created} new jobs; {mine.new_matches if mine else 0} matches for you")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
