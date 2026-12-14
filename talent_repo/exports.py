"""Write the built repository to JSON, CSV, Excel, SQLite, an HTML explorer and a build report."""

from __future__ import annotations

import csv
import json
import sqlite3
from datetime import date
from pathlib import Path

from .pipeline import BuildResult, summarise

TEMPLATE = Path(__file__).resolve().parent / "explorer_template.html"

FLAT_COLUMNS = [
    ("id", "ID"),
    ("full_name", "Name"),
    ("current_company", "Company"),
    ("current_title", "Title"),
    ("role_family", "Role family"),
    ("department", "Department"),
    ("seniority", "Seniority"),
    ("office_city", "City"),
    ("office_country", "Country"),
    ("vessel_types", "Vessel types"),
    ("responsibility", "Work profile / fleet"),
    ("total_experience_years", "Total exp (yrs)"),
    ("sea_experience_years", "Sea exp (yrs)"),
    ("shore_experience_years", "Shore exp (yrs)"),
    ("experience_note", "Experience note"),
    ("sea_rank", "Sea rank"),
    ("previous_companies", "Previous companies"),
    ("companies_in_bio", "Other companies named in bio"),
    ("career_history", "Career history"),
    ("education", "Education"),
    ("certifications", "Certifications"),
    ("india_status", "India connection"),
    ("india_evidence", "India evidence"),
    ("profile_summary", "Profile summary"),
    ("linkedin_url", "LinkedIn URL"),
    ("source_urls", "Sources"),
    ("confidence", "Confidence"),
    ("as_of", "As of"),
]


def _years(job: dict) -> str:
    start, end = job.get("start_year"), job.get("end_year")
    if start and end:
        return f"{start}-{end}"
    if start:
        return f"{start}-"
    if end:
        return f"-{end}"
    return ""


def career_text(person: dict) -> str:
    parts = []
    for job in person["career_history"]:
        bits = [job.get("company") or "?", job.get("title") or ""]
        years = _years(job)
        if years:
            bits.append(years)
        parts.append(" | ".join(bit for bit in bits if bit))
    return "; ".join(parts)


def flatten(person: dict) -> dict:
    row = dict(person)
    row["vessel_types"] = "; ".join(person["vessel_types"])
    row["previous_companies"] = "; ".join(person["previous_companies"])
    row["companies_in_bio"] = "; ".join(person.get("companies_in_bio", []))
    row["career_history"] = career_text(person)
    row["education"] = "; ".join(person["education"])
    row["certifications"] = "; ".join(person["certifications"])
    row["india_status"] = person["india_connection"]["status"]
    row["india_evidence"] = person["india_connection"]["evidence"]
    row["source_urls"] = " ; ".join(src["url"] for src in person["sources"])
    return row


def write_json(people: list[dict], path: Path) -> None:
    path.write_text(json.dumps(people, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def write_csv(people: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([label for _, label in FLAT_COLUMNS])
        for person in people:
            row = flatten(person)
            writer.writerow([row.get(key) if row.get(key) is not None else "" for key, _ in FLAT_COLUMNS])


def write_xlsx(people: list[dict], path: Path) -> bool:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        return False

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F3A5F")

    def style(sheet, widths):
        for cell in sheet[1]:
            cell.font, cell.fill = header_font, header_fill
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.freeze_panes = "C2" if sheet.title == "People" else "A2"
        if sheet.max_row > 1:
            sheet.auto_filter.ref = sheet.dimensions

    book = Workbook()
    sheet = book.active
    sheet.title = "People"
    sheet.append([label for _, label in FLAT_COLUMNS])
    for person in people:
        row = flatten(person)
        sheet.append([row.get(key) for key, _ in FLAT_COLUMNS])
    widths = {"Name": 26, "Company": 26, "Title": 34, "Role family": 28, "Work profile / fleet": 50,
              "Career history": 60, "Profile summary": 70, "Sources": 60, "India evidence": 40,
              "Experience note": 40, "Previous companies": 34, "Education": 36, "LinkedIn URL": 36}
    style(sheet, [widths.get(label, 16) for _, label in FLAT_COLUMNS])

    career = book.create_sheet("Career history")
    career.append(["ID", "Name", "Current company", "Company", "Title", "Start year", "End year", "Note"])
    for person in people:
        for job in person["career_history"]:
            career.append([person["id"], person["full_name"], person["current_company"], job.get("company"),
                           job.get("title"), job.get("start_year"), job.get("end_year"), job.get("note")])
    style(career, [28, 26, 26, 30, 34, 11, 11, 50])

    sources = book.create_sheet("Sources")
    sources.append(["ID", "Name", "Company", "Source type", "URL", "Accessed"])
    for person in people:
        for src in person["sources"]:
            sources.append([person["id"], person["full_name"], person["current_company"],
                            src["type"], src["url"], src.get("accessed")])
    style(sources, [28, 26, 26, 18, 90, 12])

    summary = book.create_sheet("Summary")
    stats = summarise(people)
    summary.append(["Metric", "Value", "Count"])
    summary.append(["Total people", "", stats["total"]])
    summary.append(["Built on", date.today().isoformat(), ""])
    for label, key in [("Company", "by_company"), ("Role family", "by_role_family"), ("Department", "by_department"),
                       ("Seniority", "by_seniority"), ("Country", "by_country"), ("Vessel type", "by_vessel_type"),
                       ("India connection", "by_india_connection"), ("Confidence", "by_confidence")]:
        for value, count in stats[key].items():
            summary.append([label, value, count])
    style(summary, [22, 44, 10])

    book.save(path)
    return True


def write_sqlite(people: list[dict], path: Path) -> None:
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE people (
            id TEXT PRIMARY KEY, full_name TEXT NOT NULL, current_company TEXT NOT NULL, current_title TEXT,
            role_family TEXT, department TEXT, seniority TEXT, office_city TEXT, office_country TEXT,
            based_in_india INTEGER, responsibility TEXT, total_experience_years REAL, sea_experience_years REAL,
            shore_experience_years REAL, experience_band TEXT, experience_note TEXT, sea_rank TEXT,
            india_status TEXT, india_evidence TEXT, profile_summary TEXT, linkedin_url TEXT,
            confidence TEXT, as_of TEXT, target_company INTEGER
        );
        CREATE TABLE vessel_types (person_id TEXT REFERENCES people(id), vessel_type TEXT);
        CREATE TABLE career_history (person_id TEXT REFERENCES people(id), seq INTEGER, company TEXT, title TEXT,
                                     start_year INTEGER, end_year INTEGER, note TEXT);
        CREATE TABLE education (person_id TEXT REFERENCES people(id), entry TEXT);
        CREATE TABLE certifications (person_id TEXT REFERENCES people(id), entry TEXT);
        CREATE TABLE sources (person_id TEXT REFERENCES people(id), url TEXT, type TEXT, accessed TEXT);
        CREATE VIRTUAL TABLE people_fts USING fts5(id UNINDEXED, full_name, current_company, current_title,
                                                   responsibility, profile_summary, career, education);
        CREATE INDEX idx_people_company ON people(current_company);
        CREATE INDEX idx_people_role ON people(role_family);
        CREATE INDEX idx_vessel ON vessel_types(vessel_type);
        CREATE INDEX idx_career_company ON career_history(company);
        """
    )
    for p in people:
        db.execute(
            "INSERT INTO people VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p["id"], p["full_name"], p["current_company"], p["current_title"], p["role_family"], p["department"],
             p["seniority"], p["office_city"], p["office_country"], int(p["based_in_india"]), p["responsibility"],
             p["total_experience_years"], p["sea_experience_years"], p["shore_experience_years"],
             p["experience_band"], p["experience_note"], p["sea_rank"], p["india_connection"]["status"],
             p["india_connection"]["evidence"], p["profile_summary"], p["linkedin_url"], p["confidence"],
             p["as_of"], int(p["target_company"])),
        )
        db.executemany("INSERT INTO vessel_types VALUES (?,?)", [(p["id"], v) for v in p["vessel_types"]])
        db.executemany(
            "INSERT INTO career_history VALUES (?,?,?,?,?,?,?)",
            [(p["id"], i, j.get("company"), j.get("title"), j.get("start_year"), j.get("end_year"), j.get("note"))
             for i, j in enumerate(p["career_history"])],
        )
        db.executemany("INSERT INTO education VALUES (?,?)", [(p["id"], e) for e in p["education"]])
        db.executemany("INSERT INTO certifications VALUES (?,?)", [(p["id"], c) for c in p["certifications"]])
        db.executemany("INSERT INTO sources VALUES (?,?,?,?)",
                       [(p["id"], s["url"], s["type"], s.get("accessed")) for s in p["sources"]])
        db.execute(
            "INSERT INTO people_fts VALUES (?,?,?,?,?,?,?,?)",
            (p["id"], p["full_name"], p["current_company"], p["current_title"], p["responsibility"],
             p["profile_summary"], career_text(p), "; ".join(p["education"] + p["certifications"])),
        )
    db.commit()
    db.close()


def write_explorer(people: list[dict], path: Path) -> None:
    payload = json.dumps(people, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8")
    html = html.replace("/*__DATA__*/[]", payload).replace("__BUILT_ON__", date.today().isoformat())
    path.write_text(html, encoding="utf-8")


def write_report(result: BuildResult, path: Path) -> None:
    stats = summarise(result.people)
    lines = [
        "# Build report",
        "",
        f"Built on {date.today().isoformat()}. **{stats['total']} people** from "
        f"{sum(result.inputs.values())} input records "
        f"({result.merged} merged as duplicates, {len(result.rejected)} rejected, {result.suppressed} suppressed).",
        "",
        "## Coverage",
        "",
        f"- With total experience in years: {stats['with_experience_years']}",
        f"- With career history: {stats['with_career_history']}",
        f"- With a public LinkedIn URL: {stats['with_linkedin_url']}",
        "",
    ]

    def table(title, counts, limit=None):
        lines.extend([f"## {title}", "", f"| {title.replace('By ', '').capitalize()} | People |", "|---|---:|"])
        for value, count in list(counts.items())[:limit]:
            lines.append(f"| {value} | {count} |")
        lines.append("")

    table("By company", stats["by_company"])
    table("By role family", stats["by_role_family"])
    table("By country", stats["by_country"])
    table("By city", stats["by_city"], limit=20)
    table("By vessel type", stats["by_vessel_type"])
    table("By India connection", stats["by_india_connection"])
    table("By confidence", stats["by_confidence"])

    lines.extend(["## Input files", "", "| File | Records |", "|---|---:|"])
    lines.extend(f"| {origin} | {count} |" for origin, count in sorted(result.inputs.items()))
    lines.append("")

    if result.possible_duplicates:
        lines.extend(["## Possible duplicates to review", "",
                      "Same company, where one record has only a first name or the names differ only by a middle "
                      "name or word order. If they are one person, add the pair to `data/aliases.json` and rebuild.", ""])
        lines.extend(f"- {company}: **{a}** vs **{b}**" for company, a, b in result.possible_duplicates)
        lines.append("")
    if result.cross_company:
        lines.extend(["## Same name at more than one company", "",
                      "Either two different people or someone who has moved — check which record is current.", ""])
        lines.extend(f"- {name.title()}: {', '.join(companies)}" for name, companies in result.cross_company)
        lines.append("")
    if result.rejected:
        lines.extend(["## Rejected records", ""])
        lines.extend(f"- `{origin}`: {reason}" for origin, reason in result.rejected)
        lines.append("")
    if result.warnings:
        lines.extend(["## Warnings", ""])
        lines.extend(f"- `{origin}` — {name}: {warning}" for origin, name, warning in result.warnings)
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_all(result: BuildResult, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out_dir / "people.json",
        "csv": out_dir / "talent_repository.csv",
        "xlsx": out_dir / "talent_repository.xlsx",
        "sqlite": out_dir / "talent.db",
        "explorer": out_dir / "talent_explorer.html",
        "report": out_dir / "build_report.md",
    }
    write_json(result.people, paths["json"])
    write_csv(result.people, paths["csv"])
    if not write_xlsx(result.people, paths["xlsx"]):
        del paths["xlsx"]
    write_sqlite(result.people, paths["sqlite"])
    write_explorer(result.people, paths["explorer"])
    write_report(result, paths["report"])
    return paths
