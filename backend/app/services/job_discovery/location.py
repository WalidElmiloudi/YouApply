"""Work-arrangement and remote-eligibility classification.

Distinguishes worldwide remote, regional remote (e.g. Europe only), single-country remote,
Morocco-based roles and on-site roles. It then decides, deterministically, whether a
candidate living in a given country is eligible.
"""

import re
from dataclasses import dataclass, field

from app.services.text_utils import strip_accents

MOROCCAN_CITIES = {
    "casablanca": "Casablanca",
    "rabat": "Rabat",
    "marrakech": "Marrakech",
    "marrakesh": "Marrakech",
    "tanger": "Tangier",
    "tangier": "Tangier",
    "tangiers": "Tangier",
    "agadir": "Agadir",
    "fes": "Fes",
    "fez": "Fes",
    "meknes": "Meknes",
    "kenitra": "Kenitra",
    "oujda": "Oujda",
    "safi": "Safi",
    "tetouan": "Tetouan",
    "el jadida": "El Jadida",
    "mohammedia": "Mohammedia",
    "beni mellal": "Beni Mellal",
    "nador": "Nador",
    "laayoune": "Laayoune",
    "khouribga": "Khouribga",
    "settat": "Settat",
    "sale": "Sale",
    "essaouira": "Essaouira",
    "ouarzazate": "Ouarzazate",
    "benguerir": "Benguerir",
    "ben guerir": "Benguerir",
    "temara": "Temara",
    "dakhla": "Dakhla",
    "berrechid": "Berrechid",
    "taza": "Taza",
    "errachidia": "Errachidia",
    "skhirat": "Skhirat",
    "bouskoura": "Bouskoura",
    "nouaceur": "Nouaceur",
}

COUNTRIES = {
    "morocco": "Morocco",
    "maroc": "Morocco",
    "المغرب": "Morocco",
    "united states": "United States",
    "usa": "United States",
    "u.s.": "United States",
    "us": "United States",
    "united kingdom": "United Kingdom",
    "uk": "United Kingdom",
    "england": "United Kingdom",
    "canada": "Canada",
    "germany": "Germany",
    "deutschland": "Germany",
    "allemagne": "Germany",
    "france": "France",
    "spain": "Spain",
    "espagne": "Spain",
    "portugal": "Portugal",
    "italy": "Italy",
    "italie": "Italy",
    "netherlands": "Netherlands",
    "pays-bas": "Netherlands",
    "belgium": "Belgium",
    "belgique": "Belgium",
    "switzerland": "Switzerland",
    "suisse": "Switzerland",
    "ireland": "Ireland",
    "poland": "Poland",
    "sweden": "Sweden",
    "denmark": "Denmark",
    "norway": "Norway",
    "finland": "Finland",
    "austria": "Austria",
    "romania": "Romania",
    "greece": "Greece",
    "czech republic": "Czechia",
    "india": "India",
    "brazil": "Brazil",
    "mexico": "Mexico",
    "argentina": "Argentina",
    "colombia": "Colombia",
    "australia": "Australia",
    "new zealand": "New Zealand",
    "japan": "Japan",
    "singapore": "Singapore",
    "philippines": "Philippines",
    "nigeria": "Nigeria",
    "kenya": "Kenya",
    "egypt": "Egypt",
    "south africa": "South Africa",
    "tunisia": "Tunisia",
    "tunisie": "Tunisia",
    "algeria": "Algeria",
    "algerie": "Algeria",
    "senegal": "Senegal",
    "uae": "United Arab Emirates",
    "united arab emirates": "United Arab Emirates",
    "dubai": "United Arab Emirates",
    "saudi arabia": "Saudi Arabia",
    "qatar": "Qatar",
    "turkey": "Turkey",
    "israel": "Israel",
    "ukraine": "Ukraine",
    "pakistan": "Pakistan",
}

# Region → (countries explicitly included). Only membership of the candidate's country matters.
REGIONS: dict[str, set[str]] = {
    "worldwide": {"*"},
    "anywhere": {"*"},
    "global": {"*"},
    "world": {"*"},
    "monde": {"*"},
    "emea": {
        "Morocco",
        "Tunisia",
        "Algeria",
        "Egypt",
        "South Africa",
        "Nigeria",
        "Kenya",
        "Senegal",
        "United Arab Emirates",
        "Saudi Arabia",
        "Qatar",
        "Turkey",
        "Israel",
        "EU",
        "United Kingdom",
    },
    "africa": {"Morocco", "Tunisia", "Algeria", "Egypt", "South Africa", "Nigeria", "Kenya", "Senegal"},
    "afrique": {"Morocco", "Tunisia", "Algeria", "Egypt", "South Africa", "Nigeria", "Kenya", "Senegal"},
    "mena": {"Morocco", "Tunisia", "Algeria", "Egypt", "United Arab Emirates", "Saudi Arabia", "Qatar"},
    "middle east": {"United Arab Emirates", "Saudi Arabia", "Qatar", "Israel", "Turkey"},
    "north africa": {"Morocco", "Tunisia", "Algeria", "Egypt"},
    "europe": {"EU", "United Kingdom", "Switzerland", "Norway"},
    "nordics": {"Sweden", "Norway", "Denmark", "Finland", "Iceland"},
    "nordic": {"Sweden", "Norway", "Denmark", "Finland", "Iceland"},
    "scandinavia": {"Sweden", "Norway", "Denmark"},
    "dach": {"Germany", "Austria", "Switzerland"},
    "benelux": {"Belgium", "Netherlands", "Luxembourg"},
    "eu": {"EU"},
    "european union": {"EU"},
    "eea": {"EU", "Norway"},
    "north america": {"United States", "Canada", "Mexico"},
    "americas": {"United States", "Canada", "Brazil"},
    "latam": {"Brazil", "Mexico", "Argentina", "Colombia"},
    "latin america": {"Brazil", "Mexico", "Argentina"},
    "apac": {"India", "Australia", "Japan", "Singapore", "Philippines"},
    "asia": {"India", "Japan", "Singapore"},
}

_REMOTE_RE = re.compile(
    r"\b(remote|remotely|teletravail|tele-travail|full[- ]remote|100 ?% remote|a distance|"
    r"work from home|wfh|distributed team|anywhere)\b"
)
_HYBRID_RE = re.compile(r"\b(hybrid|hybride)\b")
_ONSITE_RE = re.compile(r"\b(on[- ]site|onsite|sur site|presentiel|in[- ]office|office[- ]based)\b")
_RESTRICTION_RES = [
    re.compile(r"\b(must|should) (be )?(based|located|reside|living|live) in ([a-z ,&/]+?)(?:[.;)]|$| and | to )"),
    re.compile(r"\b([a-z ]+?) only\b"),
    re.compile(r"\b(?:authori[sz]ed|eligible|right) to work in (?:the )?([a-z ,&/]+?)(?:[.;)]|$| without| and)"),
    re.compile(r"\bwork authori[sz]ation (?:in|for) (?:the )?([a-z ,&/]+?)(?:[.;)]|$)"),
    # Bounded letters-only span: stops at punctuation, digits or a newline even when no terminator follows.
    re.compile(r"\bremote (?:in|within|from) (?:the )?([a-z ,&/]{2,60})"),
    re.compile(
        r"\b(?:open to|hiring in|hiring from|candidates (?:based )?in|applicants (?:based )?in)"
        r" (?:the )?([a-z ,&/]{2,60})"
    ),
    re.compile(r"\b(?:us|u\.s\.) citizens?(?:hip)?\b"),
    re.compile(r"\bsecurity clearance\b"),
]
_TZ_RE = re.compile(r"\b(?:utc|gmt)\s*([+\-−]\s*\d{1,2})(?:\s*(?:to|and|-|–)\s*(?:utc|gmt)?\s*([+\-−]\s*\d{1,2}))?")
_TZ_NAMED = {"cet": 1, "cest": 2, "est": -5, "edt": -4, "pst": -8, "pdt": -7, "cst": -6, "gmt": 0, "bst": 1, "ist": 5}
_TZ_OVERLAP_RE = re.compile(r"(\d)\s*(?:\+|or more)?\s*hours? (?:of )?overlap with ([a-z]{2,4})")
_SPONSOR_RE = re.compile(r"\b(visa sponsorship|relocation (package|support|assistance)|we sponsor|sponsor visas?)\b")

CANDIDATE_UTC_OFFSET = {"Morocco": 1}


@dataclass
class LocationInfo:
    work_arrangement: str = "unknown"  # onsite | hybrid | remote | unknown
    remote_scope: str = "unknown"  # worldwide | region | country | morocco | onsite | unknown
    city: str | None = None
    country: str | None = None
    eligible_regions: list[str] = field(default_factory=list)
    timezone_requirement: str | None = None
    tz_range: tuple[int, int] | None = None
    notes: list[str] = field(default_factory=list)
    authorization_required: str | None = None
    sponsorship: bool = False


def _norm(text: str) -> str:
    return strip_accents((text or "").lower()).replace("−", "-")


def _find_places(text: str) -> tuple[list[str], list[str], str | None]:
    """Return (countries, regions, moroccan_city) mentioned in text."""
    t = f" {_norm(text)} "
    countries, regions = [], []
    city = None
    for key, name in MOROCCAN_CITIES.items():
        if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])", t):
            city = name
            break
    for key, name in COUNTRIES.items():
        pattern = rf"(?<![a-z.]){re.escape(key)}(?![a-z])"
        if key in ("us",):
            pattern = r"(?<![a-z])us(?![a-z])(?=.*(only|based|citizen|time|resident|remote))|\(us\)|us-based|us only"
        if re.search(pattern, t) and name not in countries:
            countries.append(name)
    # Mask country names before looking for regions: "South Africa" must not read as the region "Africa".
    for key in sorted(COUNTRIES, key=len, reverse=True):
        if len(key) > 3:
            t = re.sub(rf"(?<![a-z]){re.escape(key)}(?![a-z])", " ", t)
    for key in REGIONS:
        if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])", t) and key not in regions:
            regions.append(key)
    if city and "Morocco" not in countries:
        countries.insert(0, "Morocco")
    return countries, regions, city


def _parse_timezone(text: str) -> tuple[str | None, tuple[int, int] | None]:
    t = _norm(text)
    match = _TZ_RE.search(t)
    if match:
        a = int(match.group(1).replace(" ", "").replace("−", "-"))
        b = int(match.group(2).replace(" ", "")) if match.group(2) else a
        lo, hi = sorted((a, b))
        if not match.group(2):
            lo, hi = a - 3, a + 3  # "UTC+2" ≈ within a few hours
        return match.group(0).upper(), (lo, hi)
    overlap = _TZ_OVERLAP_RE.search(t)
    if overlap and overlap.group(2) in _TZ_NAMED:
        hours = int(overlap.group(1))
        center = _TZ_NAMED[overlap.group(2)]
        spread = max(0, 8 - hours)
        return overlap.group(0), (center - spread, center + spread)
    for name, offset in _TZ_NAMED.items():
        if re.search(rf"\b{name}\b\s*(time ?zone|hours|business hours|working hours)", t):
            return f"{name.upper()} hours", (offset - 3, offset + 3)
    return None, None


def classify_location(
    location_raw: str,
    title: str = "",
    description: str = "",
    remote_hint: bool | None = None,
    restrictions: list[str] | None = None,
    timezone_hint: str | None = None,
) -> LocationInfo:
    info = LocationInfo()
    loc = _norm(location_raw)
    head = _norm(f"{title} {location_raw}")
    desc = _norm(description)[:6000]

    if _HYBRID_RE.search(head) or _HYBRID_RE.search(desc[:1500]):
        info.work_arrangement = "hybrid"
    elif remote_hint is True or _REMOTE_RE.search(head):
        info.work_arrangement = "remote"
    elif remote_hint is False or _ONSITE_RE.search(head):
        info.work_arrangement = "onsite"
    elif _REMOTE_RE.search(desc[:800]) and not loc:
        info.work_arrangement = "remote"
    elif loc and not _REMOTE_RE.search(loc):
        info.work_arrangement = "onsite"

    countries, regions, city = _find_places(location_raw)
    # Regions/countries written in the title ("Sales Specialist, Nordics", "Engineer (US)") restrict too.
    tc, tr, _ = _find_places(title)
    countries += [c for c in tc if c not in countries]
    regions += [r for r in tr if r not in regions]
    for r in restrictions or []:
        c2, r2, _ = _find_places(r)
        countries += [c for c in c2 if c not in countries]
        regions += [x for x in r2 if x not in regions]
    info.city = city
    info.country = countries[0] if len(countries) == 1 else ("Morocco" if city else None)

    # Restrictions written in the description ("must be based in the EU", "US only").
    desc_restrictions: list[str] = []
    for pattern in _RESTRICTION_RES:
        for m in pattern.finditer(desc):
            phrase = m.group(0)
            dc, dr, _ = _find_places(phrase)
            if dc or dr or "citizen" in phrase or "clearance" in phrase:
                desc_restrictions.append(phrase.strip())
                countries += [c for c in dc if c not in countries]
                regions += [x for x in dr if x not in regions and x not in ("worldwide", "anywhere", "global", "world")]
            if (
                "citizen" in phrase
                or "clearance" in phrase
                or "authori" in phrase
                or "right to work" in phrase
                or "eligible to work" in phrase
            ):
                info.authorization_required = phrase.strip()
    if desc_restrictions:
        info.notes.append("Restrictions mentioned: " + "; ".join(sorted(set(desc_restrictions))[:4]))

    tz_label, tz_range = _parse_timezone(f"{timezone_hint or ''} {location_raw} {description[:6000]}")
    info.timezone_requirement, info.tz_range = tz_label, tz_range
    info.sponsorship = bool(_SPONSOR_RE.search(desc))

    worldwide_words = {"worldwide", "anywhere", "global", "world", "monde"}
    specific_regions = [r for r in regions if r not in worldwide_words]
    if info.work_arrangement in ("onsite", "hybrid"):
        info.remote_scope = "morocco" if info.country == "Morocco" or city else "onsite"
        info.eligible_regions = [info.country] if info.country else []
    elif info.work_arrangement == "remote":
        if info.country == "Morocco" or (countries == ["Morocco"]) or (city and not specific_regions):
            info.remote_scope = "morocco"
            info.eligible_regions = ["Morocco"]
        elif specific_regions:
            info.remote_scope = "region"
            info.eligible_regions = (
                specific_regions
                + [c for c in countries if c != "Morocco"]
                + (["Morocco"] if "Morocco" in countries else [])
            )
        elif countries:
            info.remote_scope = "country"
            info.eligible_regions = countries
        elif any(w in regions for w in worldwide_words) or any(w in loc for w in worldwide_words):
            info.remote_scope = "worldwide"
            info.eligible_regions = ["worldwide"]
        else:
            info.remote_scope = "unknown"
    return info


@dataclass
class Eligibility:
    eligible: bool | None  # None = unknown
    reason: str


def check_eligibility(info: LocationInfo, candidate_country: str = "Morocco") -> Eligibility:
    """Deterministic eligibility of a candidate living in candidate_country."""
    cand = candidate_country
    auth = _norm(info.authorization_required or "")
    if auth and not re.search(_norm(cand), auth) and any(w in auth for w in ("citizen", "clearance")):
        return Eligibility(False, f"Requires {info.authorization_required}")
    if info.tz_range and cand in CANDIDATE_UTC_OFFSET:
        offset = CANDIDATE_UTC_OFFSET[cand]
        lo, hi = info.tz_range
        if not lo - 1 <= offset <= hi + 1:
            return Eligibility(False, f"Time-zone requirement ({info.timezone_requirement}) excludes UTC{offset:+d}")

    if info.work_arrangement in ("onsite", "hybrid"):
        if info.country == cand or (cand == "Morocco" and info.remote_scope == "morocco"):
            return Eligibility(True, f"{info.work_arrangement.capitalize()} role in {info.city or cand}")
        if info.country is None and info.remote_scope != "onsite":
            return Eligibility(None, "Location could not be determined")
        if info.sponsorship:
            return Eligibility(None, f"{info.work_arrangement.capitalize()} abroad; visa/relocation support mentioned")
        return Eligibility(
            False,
            f"{info.work_arrangement.capitalize()} role outside {cand}"
            + (f" ({info.country})" if info.country else ""),
        )
    if info.work_arrangement == "remote":
        if info.remote_scope == "worldwide":
            if info.authorization_required:
                return Eligibility(None, f"Worldwide remote but mentions: {info.authorization_required}")
            return Eligibility(True, "Worldwide remote")
        if info.remote_scope == "morocco":
            return Eligibility(True, f"Remote role based in {cand}")
        if info.remote_scope in ("region", "country"):
            for region in info.eligible_regions:
                members = REGIONS.get(region, {region})
                if cand in members or "*" in members:
                    return Eligibility(True, f"Remote within {region} (includes {cand})")
            listed = ", ".join(info.eligible_regions[:5])
            return Eligibility(False, f"Remote restricted to {listed}")
        return Eligibility(None, "Remote, but eligible countries are not stated")
    return Eligibility(None, "Work arrangement not stated")


_INTERN_RE = re.compile(
    r"\b(intern|internship|stage|stagiaire|pfe|projet de fin d.etudes|apprenti|alternance|trainee)\b"
)
_JUNIOR_RE = re.compile(r"\b(junior|jr\.?|entry[- ]level|graduate|debutant|jeune diplome|new grad|associate)\b")
_SENIOR_RE = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|head of|director|manager|architect|expert|confirme|"
    r"cto|cfo|coo|ceo|chief|vp|vice president|co-?founder|founder)\b"
)


def detect_seniority(title: str, description: str = "") -> str:
    t = _norm(title)
    if _INTERN_RE.search(t):
        return "internship"
    if _SENIOR_RE.search(t):
        return "senior"
    if _JUNIOR_RE.search(t):
        return "junior"
    if re.search(r"\b(mid|intermediate|confirm)", t):
        return "mid"
    d = _norm(description[:3000])
    # In descriptions only unambiguous phrases count: English "stage" ("DevOps stage") is not an internship.
    if re.search(
        r"\b(internship|stagiaire|pfe|projet de fin d.etudes|offre de stage|stage (pfe|de fin|d.ete|de \d))", d
    ):
        return "internship"
    if _JUNIOR_RE.search(d):
        return "junior"
    return "unknown"


def detect_employment_type(title: str, description: str = "", hint: str | None = None) -> str:
    text = _norm(f"{hint or ''} {title} {description[:3000]}")
    if _INTERN_RE.search(_norm(f"{hint or ''} {title}")) or re.search(r"\b(internship|stage pfe|stage de)\b", text):
        return "internship"
    if re.search(r"\b(freelance|freelancer|independant|contractor)\b", text):
        return "freelance"
    if re.search(r"\b(part[- ]time|temps partiel|mi-temps)\b", text):
        return "part_time"
    if re.search(r"\b(contract|cdd|fixed[- ]term|temporary)\b", _norm(f"{hint or ''} {title}")):
        return "contract"
    if re.search(r"\b(full[- ]time|full_time|cdi|temps plein|permanent)\b", text):
        return "full_time"
    return "unknown"
