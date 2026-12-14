"""Build the repository: inputs → cleaned, de-duplicated people → exports."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import importers
from .normalize import (
    CompanyRegistry,
    infer_seniority,
    merge_records,
    name_key,
    normalize_place,
    person_id,
    role_family,
)
from .schema import ValidationError, clean_record

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
IMPORTS_DIR = ROOT / "data" / "imports"
SUPPRESSIONS_FILE = ROOT / "data" / "suppressions.json"
ALIASES_FILE = ROOT / "data" / "aliases.json"
EXPORTS_DIR = ROOT / "exports"



@dataclass
class BuildResult:
    people: list[dict]
    rejected: list[tuple[str, str]] = field(default_factory=list)      # (origin, reason)
    warnings: list[tuple[str, str, str]] = field(default_factory=list)  # (origin, name, warning)
    merged: int = 0
    suppressed: int = 0
    possible_duplicates: list[tuple[str, str, str]] = field(default_factory=list)  # (company, name a, name b)
    cross_company: list[tuple[str, list[str]]] = field(default_factory=list)       # (name, companies)
    inputs: Counter = field(default_factory=Counter)


def experience_band(years) -> str | None:
    if years is None:
        return None
    if years < 5:
        return "0-5"
    if years < 10:
        return "5-10"
    if years < 15:
        return "10-15"
    if years < 20:
        return "15-20"
    if years < 30:
        return "20-30"
    return "30+"


def _dedupe_key(record: dict) -> tuple:
    key = name_key(record["full_name"])
    if " " not in key:
        # A lone first name is not unique within a company; only merge when
        # the office and title also agree.
        return (record["current_company"], key, (record.get("office_city") or "").lower(),
                (record.get("current_title") or "").lower())
    return (record["current_company"], key)


# Employers that bios mention but that are not target companies in data/companies.json.
_OTHER_EMPLOYERS = {
    "The Great Eastern Shipping Company": ["Great Eastern Shipping", "GE Shipping", "GESCO"],
    "Shipping Corporation of India": ["Shipping Corporation of India", "SCI"],
    "Maersk": ["Maersk", "A.P. Moller"],
    "Chevron Shipping": ["Chevron Shipping"],
    "MISC": ["MISC", "AET Tankers"],
    "Barber Ship Management": ["Barber Ship Management", "Barber International"],
    "Teekay": ["Teekay"],
    "BW Group": ["BW Group", "BW Fleet Management", "BW LPG", "BW Shipping"],
    "Hafnia": ["Hafnia"],
    "Univan": ["Univan"],
    "Mitsui O.S.K. Lines": ["Mitsui O.S.K.", "Mitsui OSK"],
    "Essar Shipping": ["Essar Shipping"],
    "Varun Shipping": ["Varun Shipping"],
    "Mercator": ["Mercator Lines"],
    "Tolani Shipping": ["Tolani Shipping"],
    "Chellaram": ["Chellaram"],
    "Dynacom": ["Dynacom"],
    "Stolt": ["Stolt Tankers", "Stolt-Nielsen"],
    "Odfjell": ["Odfjell"],
    "Shell": ["Shell Shipping", "Shell International", "STASCO"],
    "Indian Navy": ["Indian Navy"],
}


def _mention_pattern(alias: str) -> re.Pattern:
    # Case-sensitive: "fleet management" in running text is not the company.
    body = r"[\s-]+".join(re.escape(part) for part in re.split(r"[\s-]+", alias))
    return re.compile(rf"(?<![A-Za-z]){body}(?![A-Za-z])")


_GENERIC_ALIASES = {"Fleet Management", "Fleet", "Executive", "Elegant", "Columbia"}


def companies_in_bio(record: dict, registry: CompanyRegistry) -> list[str]:
    """Other employers the record's own text names (summary, experience note, career notes).

    A mention is not proof of employment - a bio may name a client - so this is
    kept apart from previous_companies, which comes from stated career history.
    """
    text = " ".join(filter(None, [
        record.get("profile_summary"), record.get("experience_note"), record.get("responsibility"),
        *[job.get("note") for job in record["career_history"]],
        *[job.get("title") for job in record["career_history"]],
    ]))
    names = {company["name"]: [company["name"], *company.get("aliases", [])] for company in registry.companies}
    names.update(_OTHER_EMPLOYERS)
    # Blank out the current employer's own names first, so a joint venture such
    # as "MOL Synergy" is not read as a mention of the partner.
    for alias in sorted(names.get(record["current_company"], []), key=len, reverse=True):
        text = _mention_pattern(alias).sub(" ", text)
    found = set()
    for company, aliases in names.items():
        if company == record["current_company"] or company in record["previous_companies"]:
            continue
        if any(len(alias) >= 3 and alias not in _GENERIC_ALIASES and _mention_pattern(alias).search(text)
               for alias in aliases):
            found.add(company)
    return sorted(found)


def _load_aliases(path: Path, registry: CompanyRegistry) -> dict[tuple[str, str], str]:
    """Reviewed "these two spellings are one person" decisions.

    data/aliases.json maps "<company>|<name as it appears>" to the name the
    record should be filed under, so both inputs merge into one person.
    """
    if not path.exists():
        return {}
    aliases = {}
    for key, target in json.loads(path.read_text(encoding="utf-8")).items():
        if key.startswith("_"):
            continue
        company, _, name = key.rpartition("|")
        aliases[(registry.canonical(company), name_key(name))] = target
    return aliases


def _load_suppressions(path: Path) -> set[tuple[str, str]]:
    if not path.exists():
        return set()
    entries = json.loads(path.read_text(encoding="utf-8"))
    return {(name_key(e["full_name"]), (e.get("company") or "*").lower()) for e in entries}


def build(raw_dir: Path = RAW_DIR, imports_dir: Path = IMPORTS_DIR,
          suppressions_file: Path = SUPPRESSIONS_FILE, registry: CompanyRegistry | None = None,
          aliases_file: Path = ALIASES_FILE) -> BuildResult:
    registry = registry or CompanyRegistry.load()
    suppressions = _load_suppressions(suppressions_file)
    aliases = _load_aliases(aliases_file, registry)
    result = BuildResult(people=[])
    by_key: dict[tuple, dict] = {}

    for origin, raw in importers.load_all(raw_dir, imports_dir):
        result.inputs[origin] += 1
        try:
            record, warnings = clean_record(raw)
        except ValidationError as exc:
            result.rejected.append((origin, str(exc)))
            continue
        record["current_company"] = registry.canonical(record["current_company"])
        for job in record["career_history"]:
            job["company"] = registry.canonical(job["company"])

        alias = aliases.get((record["current_company"], name_key(record["full_name"])))
        if alias:
            record["full_name"] = alias
        key = name_key(record["full_name"])
        if not key:
            result.rejected.append((origin, f"{record['full_name']!r}: name has no letters"))
            continue
        if not record["current_title"] and not record["responsibility"]:
            # A name with no role tells a recruiter nothing and cannot be
            # confirmed as shore staff; keep it out until someone adds the role.
            result.rejected.append((origin, f"{record['full_name']}: no title or role description"))
            continue
        record["office_city"], record["office_country"] = normalize_place(
            record["office_city"], record["office_country"])
        if (key, record["current_company"].lower()) in suppressions or (key, "*") in suppressions:
            result.suppressed += 1
            continue
        if record["seniority"] == "Unknown":
            record["seniority"] = infer_seniority(record["current_title"] or record["responsibility"])
        for warning in warnings:
            result.warnings.append((origin, record["full_name"], warning))

        dedupe_key = _dedupe_key(record)
        if dedupe_key in by_key:
            by_key[dedupe_key] = merge_records(by_key[dedupe_key], record)
            result.merged += 1
        else:
            by_key[dedupe_key] = record

    result.merged += _fold_first_name_records(by_key)

    for record in by_key.values():
        record["id"] = person_id(
            record["full_name"] + (record.get("office_city") or "" if " " not in name_key(record["full_name"]) else ""),
            record["current_company"],
        )
        record["role_family"] = role_family(record["current_title"] or record["responsibility"], record["department"])
        record["experience_band"] = experience_band(record["total_experience_years"])
        record["target_company"] = registry.is_target(record["current_company"])
        record["based_in_india"] = record.get("office_country") == "India"
        record["previous_companies"] = sorted({
            job["company"] for job in record["career_history"]
            if job.get("company") and job["company"] != record["current_company"]
        })
        record["companies_in_bio"] = companies_in_bio(record, registry)
        result.people.append(record)

    # Keep ids unique even if two distinct people collide.
    seen_ids = Counter()
    for record in result.people:
        seen_ids[record["id"]] += 1
        if seen_ids[record["id"]] > 1:
            record["id"] = f"{record['id']}-{seen_ids[record['id']]}"

    result.people.sort(key=lambda r: (r["current_company"], name_key(r["full_name"])))
    _flag_possible_duplicates(result)
    return result


def _title_key(title: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def _fold_first_name_records(by_key: dict[tuple, dict]) -> int:
    """Merge "Shireesh" into "Shireesh Lall" when company, office and title all agree.

    Company team pages often print first names only, while another source
    gives the full name. Only an unambiguous match is merged; anything else
    is left for the possible-duplicates list in the build report.
    """
    folded = 0
    for key, single in [(k, r) for k, r in by_key.items() if " " not in name_key(r["full_name"])]:
        first = name_key(single["full_name"])
        matches = [
            (k, r) for k, r in by_key.items()
            if r["current_company"] == single["current_company"]
            and " " in name_key(r["full_name"])
            and name_key(r["full_name"]).split()[0] == first
            and _title_key(r["current_title"]) == _title_key(single["current_title"]) != ""
            and (r.get("office_city") or "") == (single.get("office_city") or "")
            and (r.get("office_country") or "") == (single.get("office_country") or "")
        ]
        if len(matches) == 1:
            full_key, full = matches[0]
            by_key[full_key] = merge_records(full, single)
            del by_key[key]
            folded += 1

    # The same lone name with the same title, where one source gives the
    # office and the other does not, is one person seen twice.
    singles = defaultdict(list)
    for key, record in by_key.items():
        if " " not in name_key(record["full_name"]) and _title_key(record["current_title"]):
            singles[(record["current_company"], name_key(record["full_name"]),
                     _title_key(record["current_title"]))].append(key)
    for keys in singles.values():
        cities = {(by_key[k].get("office_city") or "") for k in keys}
        if len(keys) == 2 and "" in cities:
            placed, unplaced = sorted(keys, key=lambda k: not by_key[k].get("office_city"))
            by_key[placed] = merge_records(by_key[placed], by_key[unplaced])
            del by_key[unplaced]
            folded += 1
    return folded


def _flag_possible_duplicates(result: BuildResult) -> None:
    by_company = defaultdict(list)
    by_name = defaultdict(set)
    for record in result.people:
        by_company[record["current_company"]].append(record)
        key = name_key(record["full_name"])
        if " " in key:
            by_name[key].add(record["current_company"])

    for company, records in by_company.items():
        singles = [r for r in records if " " not in name_key(r["full_name"])]
        fulls = [r for r in records if " " in name_key(r["full_name"])]
        for single in singles:
            first = name_key(single["full_name"])
            for full in fulls:
                same_city = (single.get("office_city") or "").lower() == (full.get("office_city") or "").lower()
                if name_key(full["full_name"]).split()[0] == first and same_city:
                    result.possible_duplicates.append((company, single["full_name"], full["full_name"]))

        # Full names that share a company and differ only by word order or by
        # a middle name ("Niladri Pal" / "Niladri Shekhar Pal").
        tokens = [(r, {t for t in name_key(r["full_name"]).split() if len(t) > 1}) for r in fulls]
        for i, (a, a_tokens) in enumerate(tokens):
            for b, b_tokens in tokens[i + 1:]:
                common = a_tokens & b_tokens
                if len(common) >= 2 and common in (a_tokens, b_tokens):
                    result.possible_duplicates.append((company, a["full_name"], b["full_name"]))

    result.cross_company = sorted((name, sorted(companies)) for name, companies in by_name.items() if len(companies) > 1)


def summarise(people: list[dict]) -> dict:
    def count(getter):
        counter = Counter()
        for person in people:
            value = getter(person)
            for item in (value if isinstance(value, list) else [value]):
                if item:
                    counter[item] += 1
        return dict(counter.most_common())

    return {
        "total": len(people),
        "by_company": count(lambda p: p["current_company"]),
        "by_department": count(lambda p: p["department"]),
        "by_role_family": count(lambda p: p["role_family"]),
        "by_seniority": count(lambda p: p["seniority"]),
        "by_country": count(lambda p: p.get("office_country") or "Unknown"),
        "by_city": count(lambda p: p.get("office_city") or "Unknown"),
        "by_vessel_type": count(lambda p: p["vessel_types"]),
        "by_india_connection": count(lambda p: p["india_connection"]["status"]),
        "by_confidence": count(lambda p: p["confidence"]),
        "with_experience_years": sum(1 for p in people if p["total_experience_years"] is not None),
        "with_career_history": sum(1 for p in people if p["career_history"]),
        "with_linkedin_url": sum(1 for p in people if p["linkedin_url"]),
    }
