"""Normalisation helpers: company names, person keys, role families, merging duplicates."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPANIES_FILE = ROOT / "data" / "companies.json"

_HONORIFICS = r"^(?:capt(?:ain)?|mr|mrs|ms|dr|er|engr?|ch\.? ?engr?|c/e|cdr|cmde|commodore|prof|shri|sri|smt)\.?\s+"
_POST_NOMINALS = r",?\s+(?:fni|afni|mni|fimare|fie|ceng|mba|phd|extra master|master mariner|fics|mics)\.?$"

# Ordered: first match wins. Patterns are matched against the lower-cased title.
ROLE_FAMILIES = [
    ("Vetting", r"vetting|\bsire\b|oil major"),
    ("HSEQ / DPA", r"hs+eq|qhse|qshe|\bhse\b|\bsqe\b|\blpsq\b|\bdpa\b|designated person|safety|quality|compliance|\bism\b|\bcso\b|security officer|loss prevention|audit"),
    ("Electrical / Automation Superintendent", r"electrical super|eto super|electro.?technical super|automation"),
    ("Newbuilding / Projects / Dry-dock", r"new ?build|dry.?dock|site (?:team|manager|office)|retrofit|conversion|plan approval|project"),
    ("Technical Superintendent / Vessel Manager", r"tech(?:nical)?\.?\s*sup(?:erintendent|t|dt)|\btsi\b|vessel manager|ship manager|asst\.? (?:tech|vessel)|assistant (?:technical|vessel)|engineering superintendent|technical executive|technical officer|technical assistant|technical co-?ordinator"),
    ("Fleet / Technical Manager", r"(?:director|head|manager)\s*[,–—-]\s*(?:of\s+)?(?:technical|fleet management)|fleet (?:group |team |technical )?(?:manager|director|head)|head of fleet|fleet head|technical (?:manager|director|head)|head of technical|(?:gm|general manager).{0,20}technical|technical.{0,20}(?:gm|general manager)|fleet superintendent|group manager|team manager|(?:director|head|manager)\s*(?:[,–—-]|of|\()\s*ship ?management\b"),
    ("Crewing / Marine HR", r"crew|manning|workforce|marine hr|marine human|fleet personnel|personnel|seafarer|talent acquisition|recruit"),
    ("Marine Superintendent / Manager", r"(?:director|head|manager)\s*[,–—-]?\s*(?:of\s+)?marine\b|marine sup|marine manager|marine director|head of marine|port captain|nautical|cargo sup|marine operations|marine advisor|marine executive|marine standards"),
    ("Training", r"training|faculty|instructor|principal|academy|lecturer|simulator|cadet|learning"),
    ("Operations", r"operation|operator|\bops\b|voyage|bunker|disponent|performance|post.?fixture|port agency|logistics"),
    ("Commercial / Chartering", r"charter|commercial|business development|broker|sales|marketing|client|customer|pool manager"),
    ("Purchasing / Procurement", r"purchas|procure|supply chain|buyer|stores|spares"),
    ("Insurance / Claims / Legal", r"insurance|claims|legal|counsel|p&i|\bfd&d\b"),
    ("Finance / Accounts", r"financ|account|\bcfo\b|controller|treasury|payroll|tax"),
    ("IT / Digital", r"\bit\b|digital|software|data|technology|\bcto\b|\bcio\b|systems|cyber|innovation|decarboni[sz]ation|sustainab|energy efficiency|green"),
    ("HR / Admin", r"\bhr\b|human resource|people|admin|office manager|culture"),
    ("Leadership", r"\bceo\b|\bcoo\b|chief|managing director|\bmd\b|president|chairman|founder|owner|partner|director|country head|general manager|\bgm\b|head of|vice president|\bvp\b"),
]

_SENIORITY_RULES = [
    ("C-suite/Director", r"\bceo\b|\bcoo\b|\bcfo\b|\bcto\b|\bcio\b|chief|managing director|\bmd\b|president|chairman|founder|director|partner"),
    ("Head/GM", r"head|general manager|\bgm\b|\bdgm\b|\bagm\b|principal|country manager"),
    ("Manager", r"manager|lead|\bdpa\b|designated person"),
    ("Superintendent", r"sup(?:erintendent|t|dt)|port captain|\btsi\b"),
    ("Executive/Officer", r"executive|officer|assistant|co-?ordinator|analyst|engineer|associate|trainee|buyer|operator|specialist|faculty|instructor"),
]


def strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", strip_accents(text).lower()).strip("-")


def name_key(full_name: str) -> str:
    """Lower-cased name without honorifics, post-nominals or punctuation."""
    text = strip_accents(full_name).lower().strip()
    previous = None
    while previous != text:
        previous = text
        text = re.sub(_HONORIFICS, "", text)
        text = re.sub(_POST_NOMINALS, "", text)
    text = re.sub(r"\(.*?\)", " ", text)
    text = re.sub(r"[^a-z ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _company_key(name: str) -> str:
    text = strip_accents(name).lower()
    text = re.sub(r"\b(pvt|private|pte|ltd|limited|llc|inc|co|corp|corporation|plc|a/s|gmbh)\b\.?", " ", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


_COUNTRY_ALIASES = {
    "hong kong sar": "Hong Kong", "hong kong sar, china": "Hong Kong", "hong kong, china": "Hong Kong",
    "hksar": "Hong Kong", "uae": "United Arab Emirates", "u.a.e.": "United Arab Emirates",
    "dubai": "United Arab Emirates", "uk": "United Kingdom", "u.k.": "United Kingdom",
    "great britain": "United Kingdom", "england": "United Kingdom", "scotland": "United Kingdom",
    "usa": "United States", "us": "United States", "u.s.a.": "United States",
    "united states of america": "United States", "the philippines": "Philippines",
    "the netherlands": "Netherlands", "bharat": "India", "republic of india": "India",
}

_CITY_ALIASES = {
    "cochin": "Kochi", "bombay": "Mumbai", "madras": "Chennai", "calcutta": "Kolkata", "gurgaon": "Gurugram",
    "new delhi": "Delhi", "bengaluru": "Bangalore", "trivandrum": "Thiruvananthapuram",
    "limassol, cyprus": "Limassol", "hong kong sar": "Hong Kong",
}

_CITY_COUNTRY = {
    "Mumbai": "India", "Navi Mumbai": "India", "Chennai": "India", "Kochi": "India", "Delhi": "India",
    "Gurugram": "India", "Noida": "India", "Kolkata": "India", "Pune": "India", "Karjat": "India",
    "Lonavala": "India", "Chandigarh": "India", "Bangalore": "India", "Visakhapatnam": "India", "Goa": "India",
    "Singapore": "Singapore", "Hong Kong": "Hong Kong", "Dubai": "United Arab Emirates",
    "Abu Dhabi": "United Arab Emirates", "Limassol": "Cyprus", "Hamburg": "Germany", "Copenhagen": "Denmark",
    "Manila": "Philippines", "Jakarta": "Indonesia", "London": "United Kingdom", "Glasgow": "United Kingdom",
    "Athens": "Greece", "Piraeus": "Greece", "Tokyo": "Japan", "Antwerp": "Belgium", "Monaco": "Monaco",
    "Houston": "United States",
}


def normalize_place(city: str | None, country: str | None) -> tuple[str | None, str | None]:
    """Tidy spelling variants and fill the country when the city makes it certain."""
    if city:
        city = _CITY_ALIASES.get(city.strip().lower(), city.strip())
    if country:
        country = _COUNTRY_ALIASES.get(country.strip().lower(), country.strip())
    if city and not country:
        country = _CITY_COUNTRY.get(city)
    if city and country and city.lower() == country.lower() and city not in ("Singapore", "Hong Kong", "Monaco"):
        city = None
    return city, country


class CompanyRegistry:
    def __init__(self, companies: list[dict]):
        self.companies = companies
        self.by_name = {c["name"]: c for c in companies}
        self._lookup = {}
        for company in companies:
            for alias in [company["name"], *company.get("aliases", [])]:
                self._lookup.setdefault(_company_key(alias), company["name"])

    @classmethod
    def load(cls, path: Path = COMPANIES_FILE) -> "CompanyRegistry":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def canonical(self, name: str | None) -> str | None:
        """Canonical name for a known company, else the cleaned input."""
        if not name:
            return name
        key = _company_key(name)
        if key in self._lookup:
            return self._lookup[key]
        # "Synergy Marine Group (Chennai)" / "BSM India – Mumbai SMC" style variants.
        matches = [
            (len(alias_key), canonical)
            for alias_key, canonical in self._lookup.items()
            if len(alias_key) >= 6 and re.search(rf"\b{re.escape(alias_key)}\b", key)
        ]
        return max(matches)[1] if matches else name.strip()

    def is_target(self, name: str | None) -> bool:
        return bool(name) and name in self.by_name


_DEPARTMENT_FAMILY = {
    "Marine/HSEQ": "Marine Superintendent / Manager",
    "Crewing/Manning": "Crewing / Marine HR",
    "Operations": "Operations",
    "Commercial/Chartering": "Commercial / Chartering",
    "Newbuilding/Projects": "Newbuilding / Projects / Dry-dock",
    "Purchasing/Procurement": "Purchasing / Procurement",
    "Finance/Accounts": "Finance / Accounts",
    "IT/Digital": "IT / Digital",
    "HR/Training": "HR / Admin",
    "Legal/Insurance/Claims": "Insurance / Claims / Legal",
}


def role_family(title: str | None, department: str | None = None) -> str:
    """Bucket a job title; the department breaks ties for generic titles.

    "Director, Technical" or a bare "Superintendent" say little on their own,
    so when the title only yields Leadership/Other the department decides.
    """
    text = (title or "").lower()
    family = "Unclassified"
    if text:
        family = "Other"
        for candidate, pattern in ROLE_FAMILIES:
            if re.search(pattern, text):
                family = candidate
                break
    if family in ("Leadership", "Other", "Unclassified") and department:
        if department == "Technical":
            senior = re.search(r"director|head|manager|chief|president", text)
            hands_on = re.search(r"sup(?:erintendent|t|dt)|engineer|executive|assistant", text)
            return "Technical Superintendent / Vessel Manager" if hands_on and not senior else "Fleet / Technical Manager"
        if department in _DEPARTMENT_FAMILY:
            return _DEPARTMENT_FAMILY[department]
        if department == "Management/Leadership" and family != "Other":
            return "Leadership"
    return family


def infer_seniority(title: str | None) -> str:
    text = (title or "").lower()
    # "Deputy/Assistant Manager" is still a manager; "Director" inside
    # "Fleet Director" is a director.
    for seniority, pattern in _SENIORITY_RULES:
        if re.search(pattern, text):
            return seniority
    return "Unknown"


def person_id(full_name: str, company: str) -> str:
    digest = hashlib.sha1(f"{name_key(full_name)}|{company.lower()}".encode()).hexdigest()[:8]
    return f"{slugify(name_key(full_name))[:40]}-{digest}"


_CONF_RANK = {"high": 3, "medium": 2, "low": 1}
_INDIA_RANK = {"confirmed": 3, "likely": 2, "unverified": 1}


def merge_records(a: dict, b: dict) -> dict:
    """Merge two records for the same person at the same company.

    The higher-confidence (then more recently checked) record wins field
    conflicts; lists and sources are unioned.
    """
    def rank(rec):
        return (_CONF_RANK.get(rec.get("confidence"), 0), rec.get("as_of") or "")

    primary, secondary = (a, b) if rank(a) >= rank(b) else (b, a)
    merged = dict(primary)

    for field, value in secondary.items():
        if field in ("sources", "career_history", "vessel_types", "education", "certifications", "india_connection"):
            continue
        if merged.get(field) in (None, "", [], "Unknown", "Other") and value not in (None, "", []):
            merged[field] = value

    # Prefer the longer form of the name ("Abhishek Kumar" over "Abhishek").
    if len(name_key(secondary["full_name"])) > len(name_key(primary["full_name"])):
        merged["full_name"] = secondary["full_name"]

    for field in ("vessel_types", "education", "certifications"):
        seen, combined = set(), []
        for item in [*primary.get(field, []), *secondary.get(field, [])]:
            if item.lower() not in seen:
                seen.add(item.lower())
                combined.append(item)
        merged[field] = combined

    seen, sources = set(), []
    for src in [*primary.get("sources", []), *secondary.get("sources", [])]:
        if src["url"] not in seen:
            seen.add(src["url"])
            sources.append(src)
    merged["sources"] = sources

    seen, career = set(), []
    for job in [*primary.get("career_history", []), *secondary.get("career_history", [])]:
        key = ((job.get("company") or "").lower(), (job.get("title") or "").lower(), job.get("start_year"))
        if key not in seen:
            seen.add(key)
            career.append(job)
    merged["career_history"] = career

    ia, ib = primary.get("india_connection", {}), secondary.get("india_connection", {})
    merged["india_connection"] = ia if _INDIA_RANK.get(ia.get("status"), 0) >= _INDIA_RANK.get(ib.get("status"), 0) else ib
    return merged
