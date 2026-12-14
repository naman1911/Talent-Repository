"""Record schema: enums, cleaning and validation for person records.

The human-readable description lives in docs/SCHEMA.md; keep the two in step.
"""

from __future__ import annotations

import re
from datetime import date

DEPARTMENTS = [
    "Technical",
    "Marine/HSEQ",
    "Operations",
    "Crewing/Manning",
    "Commercial/Chartering",
    "Newbuilding/Projects",
    "Purchasing/Procurement",
    "Finance/Accounts",
    "IT/Digital",
    "HR/Training",
    "Legal/Insurance/Claims",
    "Management/Leadership",
    "Other",
]

SENIORITIES = ["C-suite/Director", "Head/GM", "Manager", "Superintendent", "Executive/Officer", "Unknown"]

VESSEL_TYPES = [
    "Oil Tanker",
    "Product Tanker",
    "Chemical Tanker",
    "LNG Carrier",
    "LPG Carrier",
    "Bulk Carrier",
    "Container",
    "Car Carrier",
    "Offshore",
    "General Cargo",
    "Other",
]

INDIA_STATUSES = ["confirmed", "likely", "unverified"]
CONFIDENCES = ["high", "medium", "low"]
SOURCE_TYPES = ["company_website", "press", "conference", "linkedin_public", "registry", "manual", "other"]

# Fields we refuse to store (see docs/DATA_GOVERNANCE.md).
# Sites that sell or scrape personal contact data. Nothing here is accepted as a
# source: a record that rests only on one of them is not stored.
CONTACT_DATA_SITES = re.compile(
    r"(?:^|[/.])(?:rocketreach\.co|zoominfo\.com|datanyze\.com|contactout\.com|signalhire\.com|apollo\.io|lusha\.com|"
    r"leadiq\.com|easyleadz\.com|highperformr\.ai|village\.ai|cbinsights\.com|bold\.pro|adapt\.io|wiza\.co)(?:[/:]|$)", re.I)

FORBIDDEN_FIELDS = {
    "phone", "mobile", "personal_phone", "personal_email", "email", "home_address", "address",
    "dob", "date_of_birth", "age", "religion", "caste", "marital_status", "family", "photo",
    "photo_url", "salary", "passport", "aadhaar", "pan",
}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# A run of digits that looks like a phone number; year ranges ("1996-2007 (11 years)") are left alone.
_PHONE_RE = re.compile(r"(?<![\w/.-])(?!(?:19|20)\d\d\s*[-–]\s*(?:19|20)\d\d\b)\+?\d[\d\s().-]{7,}\d(?![\w/-])")


def _is_phone(text: str) -> bool:
    groups = re.findall(r"\d+", text)
    if all(re.fullmatch(r"(?:19|20)\d\d", group) for group in groups):
        return False  # "1989 (2026-1989" is arithmetic on years, not a number to call
    return sum(len(group) for group in groups) >= 9


def redact_contact_details(text: str) -> tuple[str, list[str]]:
    """Strip e-mail addresses and phone numbers out of free text."""
    found = []
    if _EMAIL_RE.search(text):
        found.append("e-mail address")
        text = _EMAIL_RE.sub("[redacted]", text)

    def _phone(match):
        if _is_phone(match.group()):
            found.append("phone number")
            return "[redacted]"
        return match.group()

    return _PHONE_RE.sub(_phone, text), found

_DEPT_SYNONYMS = {
    "technical": "Technical",
    "marine": "Marine/HSEQ",
    "hseq": "Marine/HSEQ",
    "qhse": "Marine/HSEQ",
    "marine/hseq": "Marine/HSEQ",
    "safety": "Marine/HSEQ",
    "operations": "Operations",
    "crewing": "Crewing/Manning",
    "manning": "Crewing/Manning",
    "crewing/manning": "Crewing/Manning",
    "commercial": "Commercial/Chartering",
    "chartering": "Commercial/Chartering",
    "commercial/chartering": "Commercial/Chartering",
    "newbuilding": "Newbuilding/Projects",
    "projects": "Newbuilding/Projects",
    "newbuilding/projects": "Newbuilding/Projects",
    "purchasing": "Purchasing/Procurement",
    "procurement": "Purchasing/Procurement",
    "purchasing/procurement": "Purchasing/Procurement",
    "finance": "Finance/Accounts",
    "accounts": "Finance/Accounts",
    "finance/accounts": "Finance/Accounts",
    "it": "IT/Digital",
    "digital": "IT/Digital",
    "it/digital": "IT/Digital",
    "hr": "HR/Training",
    "training": "HR/Training",
    "hr/training": "HR/Training",
    "legal": "Legal/Insurance/Claims",
    "insurance": "Legal/Insurance/Claims",
    "claims": "Legal/Insurance/Claims",
    "legal/insurance/claims": "Legal/Insurance/Claims",
    "management": "Management/Leadership",
    "leadership": "Management/Leadership",
    "management/leadership": "Management/Leadership",
    "other": "Other",
}

_VESSEL_SYNONYMS = [
    (r"\blng\b", "LNG Carrier"),
    (r"\blpg\b|\bvlgc\b|\bgas carrier", "LPG Carrier"),
    (r"chem", "Chemical Tanker"),
    (r"product|\bmr\b|\blr[12]\b|clean petroleum", "Product Tanker"),
    (r"oil|crude|\bvlcc\b|suezmax|aframax|^tankers?$", "Oil Tanker"),
    (r"bulk|capesize|panamax|supramax|handysize|\bdry\b", "Bulk Carrier"),
    (r"container|box ?ship|\bulcv\b", "Container"),
    (r"car carrier|pctc|\bpcc\b|ro-?ro|vehicle", "Car Carrier"),
    (r"offshore|\bosv\b|\bahts\b|\bpsv\b|rig|fpso|drill", "Offshore"),
    (r"general cargo|mpp|multi-?purpose|break ?bulk", "General Cargo"),
]


class ValidationError(Exception):
    """A record that cannot be accepted at all."""


def _clean_str(value):
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    value = re.sub(r"\s+", " ", value).strip()
    return value or None


def _clean_title(value):
    """Titles like "Not stated in source (...)" are placeholders, not titles."""
    text = _clean_str(value)
    if text and re.match(r"(?i)^(not (stated|shown|known|available)|unknown\b|n/?a$|none$|title (not|un))", text):
        return None
    return text


def _clean_number(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if value >= 0 else None
    match = re.search(r"\d+(?:\.\d+)?", str(value))
    if not match:
        return None
    number = float(match.group())
    return int(number) if number.is_integer() else number


def _clean_year(value):
    number = _clean_number(value)
    if number is None:
        return None
    year = int(number)
    return year if 1950 <= year <= date.today().year + 1 else None


def _as_list(value):
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, str):
        return [part for part in re.split(r"\s*;\s*", value) if part]
    return [value]


def normalize_department(value) -> tuple[str, bool]:
    """Return (department, was_recognised)."""
    text = (_clean_str(value) or "").lower()
    if not text:
        return "Other", False
    for dept in DEPARTMENTS:
        if text == dept.lower():
            return dept, True
    if text in _DEPT_SYNONYMS:
        return _DEPT_SYNONYMS[text], True
    for key, dept in _DEPT_SYNONYMS.items():
        if len(key) > 2 and key in text:
            return dept, True
    return "Other", False


def normalize_vessel_type(value) -> str | None:
    text = (_clean_str(value) or "").lower()
    if not text:
        return None
    for vessel in VESSEL_TYPES:
        if text == vessel.lower():
            return vessel
    for pattern, vessel in _VESSEL_SYNONYMS:
        if re.search(pattern, text):
            return vessel
    return "Other"


def _pick(value, allowed, default):
    text = (_clean_str(value) or "").lower()
    for option in allowed:
        if text == option.lower():
            return option
    return default


def _redact_record(node, path, hits):
    """Redact contact details from every free-text value, in place."""
    if isinstance(node, dict):
        for key, child in list(node.items()):
            if key in ("url", "linkedin_url", "accessed", "as_of"):
                continue
            where = f"{path}.{key}" if path else key
            if isinstance(child, str):
                node[key], found = redact_contact_details(child)
                hits.extend(f"redacted {kind} from {where}" for kind in found)
            else:
                _redact_record(child, where, hits)
    elif isinstance(node, list):
        for index, child in enumerate(node):
            where = f"{path}[{index}]"
            if isinstance(child, str):
                node[index], found = redact_contact_details(child)
                hits.extend(f"redacted {kind} from {where}" for kind in found)
            else:
                _redact_record(child, where, hits)


def clean_record(raw: dict) -> tuple[dict, list[str]]:
    """Coerce a raw record into schema shape.

    Returns (record, warnings). Raises ValidationError when the record has no
    usable name, company or source — those are never stored.
    """
    if not isinstance(raw, dict):
        raise ValidationError("record is not an object")
    warnings: list[str] = []

    forbidden = sorted(FORBIDDEN_FIELDS & {key.lower() for key in raw})
    if forbidden:
        warnings.append(f"dropped forbidden fields: {', '.join(forbidden)}")

    name = _clean_str(raw.get("full_name"))
    if name:
        # "Capt." and "Dr." say something about the person; "Mr./Ms." do not.
        name = re.sub(r"^(?:Mr|Ms|Mrs|Miss|Shri|Smt)\.?\s+(?=\S)", "", name)
    company = _clean_str(raw.get("current_company"))
    if not name:
        raise ValidationError("missing full_name")
    if not company:
        raise ValidationError(f"{name}: missing current_company")

    sources = []
    for src in _as_list(raw.get("sources")):
        if isinstance(src, str):
            src = {"url": src}
        if not isinstance(src, dict):
            continue
        url = _clean_str(src.get("url"))
        if not url or not re.match(r"https?://", url):
            continue
        if CONTACT_DATA_SITES.search(url.split("?")[0]):
            warnings.append(f"dropped contact-data site as a source: {url.split('/')[2]}")
            continue
        sources.append({
            "url": url,
            "type": _pick(src.get("type"), SOURCE_TYPES, "other"),
            "accessed": _clean_str(src.get("accessed")),
        })
    if not sources:
        raise ValidationError(f"{name}: no usable source URL — unsourced records are not stored")

    department, known = normalize_department(raw.get("department"))
    if not known and raw.get("department"):
        warnings.append(f"unknown department {raw.get('department')!r} → Other")

    vessel_types = []
    for item in _as_list(raw.get("vessel_types")):
        vessel = normalize_vessel_type(item)
        if vessel and vessel not in vessel_types:
            vessel_types.append(vessel)

    career = []
    for job in _as_list(raw.get("career_history")):
        if not isinstance(job, dict):
            continue
        entry = {
            "company": _clean_str(job.get("company")),
            "title": _clean_str(job.get("title")),
            "start_year": _clean_year(job.get("start_year")),
            "end_year": _clean_year(job.get("end_year")),
            "note": _clean_str(job.get("note")),
        }
        if entry["company"] or entry["title"]:
            career.append(entry)

    india = raw.get("india_connection")
    if isinstance(india, str):
        india = {"status": india}
    if not isinstance(india, dict):
        india = {}
    india_connection = {
        "status": _pick(india.get("status"), INDIA_STATUSES, "unverified"),
        "evidence": _clean_str(india.get("evidence")),
    }
    if india_connection["status"] != "unverified" and not india_connection["evidence"]:
        warnings.append("india_connection has no evidence → downgraded to unverified")
        india_connection["status"] = "unverified"

    linkedin = _clean_str(raw.get("linkedin_url"))
    if linkedin and "linkedin.com/" not in linkedin:
        warnings.append("linkedin_url is not a LinkedIn URL → dropped")
        linkedin = None

    record = {
        "full_name": name,
        "current_company": company,
        "current_title": _clean_title(raw.get("current_title")),
        "department": department,
        "seniority": _pick(raw.get("seniority"), SENIORITIES, "Unknown"),
        "office_city": _clean_str(raw.get("office_city")),
        "office_country": _clean_str(raw.get("office_country")),
        "vessel_types": vessel_types,
        "responsibility": _clean_str(raw.get("responsibility") or raw.get("fleet_or_responsibility")),
        "total_experience_years": _clean_number(raw.get("total_experience_years")),
        "sea_experience_years": _clean_number(raw.get("sea_experience_years")),
        "shore_experience_years": _clean_number(raw.get("shore_experience_years")),
        "experience_note": _clean_str(raw.get("experience_note")),
        "sea_rank": _clean_str(raw.get("sea_rank")),
        "career_history": career,
        "education": [s for s in (_clean_str(x) for x in _as_list(raw.get("education"))) if s],
        "certifications": [s for s in (_clean_str(x) for x in _as_list(raw.get("certifications"))) if s],
        "india_connection": india_connection,
        "profile_summary": _clean_str(raw.get("profile_summary")),
        "linkedin_url": linkedin,
        "sources": sources,
        "confidence": _pick(raw.get("confidence"), CONFIDENCES, "low"),
        "as_of": _clean_str(raw.get("as_of")),
    }

    for years_field in ("total_experience_years", "sea_experience_years", "shore_experience_years"):
        value = record[years_field]
        if value is not None and value > 60:
            warnings.append(f"{years_field}={value} is implausible → dropped")
            record[years_field] = None

    _redact_record(record, "", warnings)
    return record, warnings
