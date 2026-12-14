"""Choose the application language from job, recipient and candidate context."""

from app.models import HRContact, JobOffer

SUPPORTED = ("fr", "en", "ar")
_LANG_NAMES = {"fr": "French", "en": "English", "ar": "Arabic"}


def is_morocco_job(job: JobOffer) -> bool:
    return job.country == "Morocco" or job.remote_scope == "morocco" or job.city is not None


def candidate_speaks(languages: list[dict], code: str) -> bool:
    name = _LANG_NAMES[code]
    return any(l.get("language", "").startswith(name) for l in languages or [])


def select_language(
    job: JobOffer,
    contact: HRContact | None,
    candidate_languages: list[dict],
    allowed: list[str] | None = None,
    manual: str | None = None,
) -> tuple[str, str]:
    """Return (language_code, reason)."""
    if manual in SUPPORTED:
        return manual, "Selected manually"
    allowed = [a for a in (allowed or list(SUPPORTED)) if a in SUPPORTED] or list(SUPPORTED)
    job_lang = job.language if job.language in SUPPORTED else "en"
    recipient = contact.language_hint if contact and contact.language_hint in SUPPORTED else None

    if is_morocco_job(job):
        if recipient == "en" or job_lang == "en":
            choice, reason = "en", "Moroccan offer written in English"
        elif (recipient == "ar" or job_lang == "ar") and candidate_speaks(candidate_languages, "ar"):
            choice, reason = "ar", "Recipient communicates in Arabic"
        else:
            choice, reason = "fr", "French is the default for professional applications in Morocco"
    else:
        choice = recipient or job_lang
        reason = "Recipient's published communication language" if recipient else "Language of the job advertisement"

    if choice not in allowed or not (
        choice == "ar" or candidate_speaks(candidate_languages, choice) or not candidate_languages
    ):
        fallback = "fr" if is_morocco_job(job) and "fr" in allowed else "en"
        if fallback != choice:
            return fallback, f"{reason}; switched to {_LANG_NAMES[fallback]} (your application languages)"
    return choice, reason
