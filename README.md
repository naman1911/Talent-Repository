# GE Shipping — Talent Repository

A private map of shore-based (office) professionals at ship managers and
owners — Synergy, Fleet Management, BSM, ESM, Anglo-Eastern, TORM and others —
so that GE Shipping's HR team has a ready data source when it needs to scout
talent. The focus is Indian professionals, in India and in hubs such as
Singapore and Dubai.

Each person record holds: employer, title, role family, office, vessel types
handled, work profile, years of experience (sea / shore), last sea rank,
career history, education and certificates, the evidence for an India
connection, and the public source the information came from.

## Use it

| I want to… | Open |
|---|---|
| Browse, filter and shortlist people | `exports/talent_explorer.html` (download and open in a browser; works offline) |
| Open the same explorer from a link | `docs/index.html`, served by GitHub Pages; every `build` refreshes it. The link is public — see `docs/DATA_GOVERNANCE.md` |
| Work in Excel | `exports/talent_repository.xlsx` (People, Career history, Sources, Summary sheets) |
| See what the repository covers and what needs review | `exports/build_report.md` |
| Query it | `python -m talent_repo search …` or `python -m talent_repo sql "…"` |

```bash
python -m talent_repo search --role "technical sup" --vessel LNG --india confirmed
```

```bash
python -m talent_repo search --company Synergy --city Chennai --min-exp 15
python -m talent_repo search --worked-at "great eastern"   # career history or named in bio
```

```bash
python -m talent_repo sql "SELECT current_company, count(*) FROM people GROUP BY 1 ORDER BY 2 DESC"
```

## Add or correct data

All inputs live under `data/`; everything in `exports/` is generated.

1. **Recruiter CSV** — copy `data/imports/TEMPLATE.csv`, fill it in (or drop in
   a LinkedIn Recruiter / Sales Navigator export unchanged; common column
   names are recognised) and save it in `data/imports/`.
2. **Company websites** — `python -m talent_repo collect` re-reads the team
   pages, newsletters, magazines and news articles it knows (Synergy, Fleet, BSM,
   ESM, Anglo-Eastern) into
   `data/raw/site_*.json`. Run it from a network that can reach those sites.
3. **Research batch** — a JSON array of records following `docs/SCHEMA.md`,
   saved in `data/raw/`.
4. **Rebuild**:

```bash
python -m talent_repo build
```

The build validates every record, rejects any without a source URL or a role,
strips contact details, normalises company names (`data/companies.json`),
merges duplicates, and rewrites the exports. `exports/build_report.md` lists
rejected records, possible duplicates and people who appear at two companies.

When the report lists two spellings of one person ("Niladri Pal" /
"Niladri Shekhar Pal"), add the pair to `data/aliases.json` and rebuild; the
two records then merge.

To remove someone, see *Removal requests* in `docs/DATA_GOVERNANCE.md`.

## How to read a record

- **Confidence** — `high`: company page or press release. `medium`: one
  secondary source. `low`: a search-result snippet that may be out of date.
  Verify low-confidence records before approaching anyone.
- **India connection** — `confirmed` / `likely` / `unverified`, with the
  evidence quoted. It is never inferred from a name.
- **Role family** — derived from the title so that "TSI", "Vessel Manager" and
  "Technical Superintendent" can be filtered together.
- **As of** — the date the record was last checked. People move; treat
  anything older than a year as a lead to re-verify.

## Layout

```
data/companies.json      target companies, aliases, offices, team-page URLs
data/raw/*.json          research batches; site_*.json come from the collector
data/collect_overrides.json  reviewed corrections applied by the collector
data/imports/*.csv       recruiter and LinkedIn Recruiter imports
data/suppressions.json   people who must not be held
data/aliases.json        reviewed "these two spellings are one person" decisions
talent_repo/             pipeline: schema, normalisation, collector, build, exports, CLI
exports/                 generated: explorer, Excel, CSV, JSON, report
docs/                    schema, data governance, sourcing playbook
tests/                   pytest suite
```

Requires Python 3.10+. `pip install -r requirements.txt` adds Excel export,
the website collector's dependencies and the test runner; building and
searching use only the standard library.

```bash
python -m pytest -q
```

## Read before using

- `docs/DATA_GOVERNANCE.md` — what may be collected, the LinkedIn position,
  nationality, legal points to confirm, removal requests.
- `docs/SOURCING_PLAYBOOK.md` — where the data comes from, how to grow it,
  and the list of open leads.
