# Person record schema

Every person in the repository is one JSON object. Files under `data/raw/` and
`data/people/` are JSON arrays of these objects. Unknown values are `null`
(or `[]` for lists) — never guessed.

| Field | Type | Notes |
|---|---|---|
| `full_name` | string | As published by the source. |
| `current_company` | string | Canonical name from `data/companies.json`. |
| `current_title` | string | Job title as published. |
| `department` | enum | `Technical`, `Marine/HSEQ`, `Operations`, `Crewing/Manning`, `Commercial/Chartering`, `Newbuilding/Projects`, `Purchasing/Procurement`, `Finance/Accounts`, `IT/Digital`, `HR/Training`, `Legal/Insurance/Claims`, `Management/Leadership`, `Other` |
| `seniority` | enum | `C-suite/Director`, `Head/GM`, `Manager`, `Superintendent`, `Executive/Officer`, `Unknown` |
| `office_city` | string\|null | City where the person works. |
| `office_country` | string\|null | Country where the person works. |
| `vessel_types` | string[] | From: `Oil Tanker`, `Product Tanker`, `Chemical Tanker`, `LNG Carrier`, `LPG Carrier`, `Bulk Carrier`, `Container`, `Car Carrier`, `Offshore`, `General Cargo`, `Other`. Only when the source says so. |
| `responsibility` | string\|null | Fleet / work profile in one or two sentences (fleet size, vessel group, functions handled). |
| `total_experience_years` | number\|null | Total industry experience, as of `as_of`. |
| `sea_experience_years` | number\|null | Years sailing. |
| `shore_experience_years` | number\|null | Years in office roles. |
| `experience_note` | string\|null | How the numbers were derived (e.g. "bio says 26 yrs at sea, ashore since 2014"). |
| `sea_rank` | string\|null | Highest rank held at sea (`Master`, `Chief Engineer`, `Chief Officer`, `Second Engineer`, ...). |
| `career_history` | object[] | `{company, title, start_year, end_year, note}`; `end_year: null` = current. |
| `education` | string[] | Institutes / degrees (e.g. "DMET Kolkata — B.E. Marine Engineering"). |
| `certifications` | string[] | CoC, MBA, lead-auditor, etc. |
| `india_connection` | object | `{status, evidence}`; `status` is `confirmed` (source states Indian nationality, or person is based in India / Indian CoC / Indian maritime institute), `likely` (strong indirect evidence stated in a source), or `unverified`. **Never inferred from a name alone.** |
| `profile_summary` | string | 1–3 factual sentences. |
| `linkedin_url` | string\|null | Public profile URL, only if it surfaced in a public search result. |
| `sources` | object[] | `{url, type, accessed}`; `type` is `company_website`, `press`, `conference`, `linkedin_public`, `registry`, `other`. At least one is required. |
| `confidence` | enum | `high` (company page / press release), `medium` (single secondary source), `low` (snippet only, may be stale). |
| `as_of` | string | ISO date the record was last checked. |

## Fields added by the build

`python -m talent_repo build` adds these to each exported record; they are
never typed in by hand.

| Field | Meaning |
|---|---|
| `role_family` | Coarse grouping of the title (technical, marine/HSEQ, crewing, …). |
| `previous_companies` | Employers from `career_history` other than the current one. |
| `companies_in_bio` | Other shipping companies the record's own text names (summary, experience note, career notes). A mention is **not** proof of employment — a bio can name a client or a pool partner — so read the summary before relying on it. |
| `possible_duplicates` | Other records that may be the same person under a different spelling. |

## What is deliberately *not* collected

Personal phone numbers, personal e-mail addresses, home addresses, date of
birth / age, family details, religion, caste, health, photographs, salary.
Only professional information that the person or their employer has made
public is recorded. See `docs/DATA_GOVERNANCE.md`.
