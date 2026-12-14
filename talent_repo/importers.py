"""Load person records from research batches (JSON) and manual / Recruiter imports (CSV).

CSV headers are matched loosely so that both the repository template
(data/imports/TEMPLATE.csv) and typical LinkedIn Recruiter / Sales Navigator
exports can be dropped into data/imports/ unchanged.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path

# canonical field -> accepted header spellings (lower-cased, punctuation stripped)
_HEADER_ALIASES = {
    "full_name": ["full name", "name", "candidate name", "candidate"],
    "first_name": ["first name", "firstname", "given name"],
    "last_name": ["last name", "lastname", "surname", "family name"],
    "current_company": ["current company", "company", "company name", "employer", "current employer", "organization"],
    "current_title": ["current title", "title", "job title", "position", "current position", "designation", "headline"],
    "department": ["department", "function", "dept"],
    "seniority": ["seniority", "level", "seniority level"],
    "office_city": ["office city", "city"],
    "office_country": ["office country", "country"],
    "location": ["location", "geo", "geography", "current location"],
    "vessel_types": ["vessel types", "vessel type", "ship types", "ship type", "fleet type"],
    "responsibility": ["responsibility", "work profile", "fleet", "fleet handled", "scope", "notes on role"],
    "total_experience_years": ["total experience years", "total experience", "experience years", "years of experience", "experience"],
    "sea_experience_years": ["sea experience years", "sea experience", "sea service", "years at sea"],
    "shore_experience_years": ["shore experience years", "shore experience", "office experience", "years ashore"],
    "experience_note": ["experience note"],
    "sea_rank": ["sea rank", "last rank", "rank", "last sea rank"],
    "career_history": ["career history", "previous companies", "past companies", "work history"],
    "education": ["education", "school", "schools", "institute", "college"],
    "certifications": ["certifications", "certificates", "coc", "qualifications"],
    "india_status": ["india connection", "india status", "india connection status", "indian"],
    "india_evidence": ["india evidence", "india connection evidence"],
    "profile_summary": ["profile summary", "summary", "notes", "about"],
    "linkedin_url": ["linkedin url", "linkedin", "profile url", "linkedin profile", "public profile url", "linkedin profile url"],
    "source_url": ["source url", "source", "sources", "url"],
    "source_type": ["source type"],
    "confidence": ["confidence"],
    "as_of": ["as of", "date checked", "last checked", "date"],
}

_HEADER_LOOKUP = {alias: field for field, aliases in _HEADER_ALIASES.items() for alias in aliases}


def _norm_header(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (header or "").lower()).strip()


def parse_career_history(text: str) -> list[dict]:
    """Parse "Company | Title | 2012-2018; Company | Title | 2018-" into entries."""
    jobs = []
    for chunk in re.split(r"\s*;\s*", text or ""):
        if not chunk.strip():
            continue
        parts = [part.strip() for part in chunk.split("|")]
        job = {"company": parts[0] or None, "title": None, "start_year": None, "end_year": None, "note": None}
        if len(parts) > 1:
            job["title"] = parts[1] or None
        if len(parts) > 2:
            years = re.findall(r"(?:19|20)\d\d", parts[2])
            if years:
                job["start_year"] = int(years[0])
            if len(years) > 1:
                job["end_year"] = int(years[1])
        if len(parts) > 3:
            job["note"] = parts[3] or None
        jobs.append(job)
    return jobs


def _row_to_record(row: dict, file_name: str) -> dict | None:
    data = {}
    for header, value in row.items():
        field = _HEADER_LOOKUP.get(_norm_header(header))
        if field and value and value.strip() and field not in data:
            data[field] = value.strip()
    if not data:
        return None

    name = data.get("full_name") or " ".join(p for p in (data.get("first_name"), data.get("last_name")) if p)
    city, country = data.get("office_city"), data.get("office_country")
    if data.get("location") and not (city or country):
        parts = [part.strip() for part in data["location"].split(",") if part.strip()]
        if len(parts) == 1:
            country = parts[0]
        elif parts:
            city, country = parts[0], parts[-1]

    sources = []
    for url in re.split(r"[;\s]+", data.get("source_url", "")):
        if url.startswith("http"):
            sources.append({"url": url, "type": data.get("source_type", "manual"), "accessed": data.get("as_of")})
    linkedin = data.get("linkedin_url")
    if linkedin and not sources:
        # A Recruiter / Sales Navigator export: the profile itself is the source.
        sources.append({"url": linkedin, "type": "linkedin_public", "accessed": data.get("as_of")})

    india = {"status": "unverified", "evidence": None}
    status = (data.get("india_status") or "").lower()
    if status in ("confirmed", "likely", "unverified"):
        india["status"] = status
    elif status in ("yes", "y", "true"):
        india["status"] = "confirmed"
    india["evidence"] = data.get("india_evidence")
    if india["status"] != "unverified" and not india["evidence"]:
        india["evidence"] = f"Marked '{data['india_status']}' by the recruiter who filed {file_name}"

    return {
        "full_name": name,
        "current_company": data.get("current_company"),
        "current_title": data.get("current_title"),
        "department": data.get("department"),
        "seniority": data.get("seniority"),
        "office_city": city,
        "office_country": country,
        "vessel_types": data.get("vessel_types"),
        "responsibility": data.get("responsibility"),
        "total_experience_years": data.get("total_experience_years"),
        "sea_experience_years": data.get("sea_experience_years"),
        "shore_experience_years": data.get("shore_experience_years"),
        "experience_note": data.get("experience_note"),
        "sea_rank": data.get("sea_rank"),
        "career_history": parse_career_history(data.get("career_history", "")),
        "education": data.get("education"),
        "certifications": data.get("certifications"),
        "india_connection": india,
        "profile_summary": data.get("profile_summary"),
        "linkedin_url": linkedin,
        "sources": sources,
        "confidence": data.get("confidence") or "medium",
        "as_of": data.get("as_of") or date.today().isoformat(),
    }


def load_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [rec for rec in (_row_to_record(row, path.name) for row in csv.DictReader(handle)) if rec]


def load_json(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("people") or data.get("records") or []
    return [item for item in data if isinstance(item, dict)]


def load_all(raw_dir: Path, imports_dir: Path) -> list[tuple[str, dict]]:
    """Return (origin file, raw record) pairs from every input file.

    Order matters when two records for one person have equal confidence: the
    first one read is kept as the base. Recruiter imports come first, then
    batches read directly from company sites (site_*.json), then research
    batches built from search results.
    """
    loaded = []
    for path in sorted(imports_dir.glob("*.csv")):
        if path.name.upper().startswith("TEMPLATE"):
            continue
        loaded.extend((f"imports/{path.name}", rec) for rec in load_csv(path))
    for path in sorted(raw_dir.glob("*.json"), key=lambda p: (not p.name.startswith("site_"), p.name)):
        loaded.extend((f"raw/{path.name}", rec) for rec in load_json(path))
    return loaded
