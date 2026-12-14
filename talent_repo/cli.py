"""Command line: python -m talent_repo <build|validate|stats|search|show|collect|sql>."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from . import exports, pipeline


def _cmd_build(args) -> int:
    result = pipeline.build()
    paths = exports.write_all(result, Path(args.out))
    print(f"{len(result.people)} people from {sum(result.inputs.values())} input records "
          f"({result.merged} merged, {len(result.rejected)} rejected, {result.suppressed} suppressed, "
          f"{len(result.warnings)} warnings)")
    for kind, path in paths.items():
        print(f"  {kind:9} {path}")
    return 0


def _cmd_validate(args) -> int:
    result = pipeline.build()
    for origin, reason in result.rejected:
        print(f"REJECTED  {origin}: {reason}")
    for origin, name, warning in result.warnings:
        print(f"warning   {origin} — {name}: {warning}")
    print(f"{len(result.people)} valid people, {len(result.rejected)} rejected, {len(result.warnings)} warnings")
    return 1 if result.rejected else 0


def _cmd_stats(args) -> int:
    stats = pipeline.summarise(pipeline.build().people)
    if args.json:
        print(json.dumps(stats, indent=2))
        return 0
    print(f"Total people: {stats['total']}")
    for title, key in [("Company", "by_company"), ("Role family", "by_role_family"), ("Country", "by_country"),
                       ("Vessel type", "by_vessel_type"), ("India connection", "by_india_connection")]:
        print(f"\n{title}")
        for value, count in stats[key].items():
            print(f"  {count:5}  {value}")
    return 0


def _matches(person: dict, args) -> bool:
    def contains(haystack, needle):
        return needle.lower() in (haystack or "").lower()

    if args.company and not contains(person["current_company"], args.company):
        return False
    if args.role and not (contains(person["role_family"], args.role) or contains(person["current_title"], args.role)):
        return False
    if args.vessel and not any(contains(v, args.vessel) for v in person["vessel_types"]):
        return False
    if args.city and not contains(person["office_city"], args.city):
        return False
    if args.country and not contains(person["office_country"], args.country):
        return False
    if args.india and person["india_connection"]["status"] not in args.india.split(","):
        return False
    if args.min_exp is not None and (person["total_experience_years"] or 0) < args.min_exp:
        return False
    past = person["previous_companies"] + person.get("companies_in_bio", [])
    if args.worked_at and not any(contains(c, args.worked_at) for c in past):
        return False
    if args.text:
        blob = json.dumps(person, ensure_ascii=False).lower()
        if not all(word.lower() in blob for word in args.text):
            return False
    return True


def _cmd_search(args) -> int:
    people = [p for p in pipeline.build().people if _matches(p, args)]
    if args.json:
        print(json.dumps(people, indent=1, ensure_ascii=False))
        return 0
    for p in people:
        exp = f"{p['total_experience_years']} yrs" if p["total_experience_years"] is not None else "exp n/a"
        place = ", ".join(x for x in (p["office_city"], p["office_country"]) if x) or "location n/a"
        print(f"{p['full_name']}  —  {p['current_title'] or 'title n/a'}, {p['current_company']}")
        print(f"    {place} · {exp} · {', '.join(p['vessel_types']) or 'vessel types n/a'} · "
              f"India: {p['india_connection']['status']} · confidence {p['confidence']} · id {p['id']}")
    print(f"\n{len(people)} match(es)")
    return 0


def _cmd_show(args) -> int:
    for person in pipeline.build().people:
        if person["id"] == args.id or args.id.lower() in person["full_name"].lower():
            print(json.dumps(person, indent=2, ensure_ascii=False))
            return 0
    print(f"No person matches {args.id!r}", file=sys.stderr)
    return 1


def _cmd_collect(args) -> int:
    from . import collect

    sites = args.sites or list(collect.SITES)
    unknown = [site for site in sites if site not in collect.SITES]
    if unknown:
        print(f"Unknown site(s): {', '.join(unknown)}. Known: {', '.join(collect.SITES)}", file=sys.stderr)
        return 1
    fetcher = collect.Fetcher()
    for site in sites:
        print(f"{site}:")
        path = collect.collect(site, fetcher)
        if path:
            print(f"  wrote {path}")
    print("Now run: python -m talent_repo build")
    return 0


def _cmd_sql(args) -> int:
    db_path = Path(args.db)
    if not db_path.exists():
        print(f"{db_path} not found — run `python -m talent_repo build` first", file=sys.stderr)
        return 1
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cursor = db.execute(args.query)
    if cursor.description:
        print("\t".join(col[0] for col in cursor.description))
    for row in cursor:
        print("\t".join("" if value is None else str(value) for value in row))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="talent_repo", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="rebuild exports/ from data/raw and data/imports")
    build.add_argument("--out", default=str(pipeline.EXPORTS_DIR))
    build.set_defaults(func=_cmd_build)

    validate = sub.add_parser("validate", help="check every input record; non-zero exit if any is rejected")
    validate.set_defaults(func=_cmd_validate)

    stats = sub.add_parser("stats", help="headline counts")
    stats.add_argument("--json", action="store_true")
    stats.set_defaults(func=_cmd_stats)

    search = sub.add_parser("search", help="filter people")
    search.add_argument("text", nargs="*", help="free-text words (all must appear anywhere in the record)")
    search.add_argument("--company")
    search.add_argument("--role", help="matches role family or title, e.g. 'technical sup', 'vetting'")
    search.add_argument("--vessel", help="e.g. LNG, chemical, bulk")
    search.add_argument("--city")
    search.add_argument("--country")
    search.add_argument("--india", help="comma list of confirmed,likely,unverified")
    search.add_argument("--min-exp", type=float, help="minimum total experience in years")
    search.add_argument("--worked-at", help="past employer (career history, or named in the bio) contains this text")
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=_cmd_search)

    show = sub.add_parser("show", help="print one full record by id or name")
    show.add_argument("id")
    show.set_defaults(func=_cmd_show)

    collect = sub.add_parser("collect", help="re-read company team pages into data/raw/site_<name>.json")
    collect.add_argument("sites", nargs="*", help="site names (default: all configured)")
    collect.set_defaults(func=_cmd_collect)

    sql = sub.add_parser("sql", help="run a read-only SQL query against exports/talent.db")
    sql.add_argument("query")
    sql.add_argument("--db", default=str(pipeline.EXPORTS_DIR / "talent.db"))
    sql.set_defaults(func=_cmd_sql)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
