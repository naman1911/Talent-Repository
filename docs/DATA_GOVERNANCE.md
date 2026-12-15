# Data governance

This repository holds personal data about named professionals. It is for
GE Shipping's internal recruitment planning only. It was built to be kept in a
private GitHub repository with access limited to the HR / talent-acquisition
team.

**Current state (December 2026):** the repository owner made the repository
public and switched on GitHub Pages from the `docs/` folder. That means the
explorer page (`docs/index.html`), every record in `data/raw/` and everything
in `exports/` can be read by anyone on the internet. The page asks search
engines not to index it, but that is a request, not access control. To take
it back down: Settings → Pages → Unpublish site, then Settings → General →
Change visibility → Private, and delete `docs/index.html` so the build stops
refreshing it. Copies already taken by others cannot be recalled.

## What is collected, and from where

Only professional information that the person or their employer has already
made public: name, employer, job title, office location, fleet and vessel
types handled, career history, professional qualifications, and a link to the
public page where it was found. Every record carries its source URL and the
date it was checked.

Sources used: company websites (team pages, press releases, newsletters),
trade press, conference speaker lists, company registries, and the text that
public search engines show for public profiles.

Sites that sell or scrape personal contact data (RocketReach, ZoomInfo,
Datanyze, ContactOut, SignalHire, Apollo, Lusha and the like) are **not**
accepted as sources. `talent_repo/schema.py` drops them, and a record that
rests only on such a site is rejected at build time.

When a company publication reports that someone has retired, left or died,
the record is removed (or skipped in `data/collect_overrides.json`) rather
than kept with an old title.

## What is never collected

Personal phone numbers, personal e-mail addresses, home addresses, date of
birth or age, family details, religion, caste, health, photographs, salary,
identity-document numbers. `talent_repo/schema.py` drops these fields and
redacts e-mail addresses and phone numbers found in free text.

## Nationality

The brief is to map Indian professionals, including those working in
Singapore, Dubai and elsewhere. The `india_connection` field records this
**only from stated evidence** — an office in India, an Indian maritime
institute, an Indian CoC, or a source that states nationality — and quotes
that evidence. It is never inferred from a person's name: that is guesswork,
it is frequently wrong, and it is the kind of profiling that anti-discrimination
rules are written to stop. People with no stated evidence are kept as
`unverified` for a recruiter to check.

Selecting candidates by nationality can itself be unlawful for roles based
outside India (for example under Singapore's fair-employment rules or UAE
labour law). Use the field to plan sourcing, and take legal advice before
using it as a hiring filter for overseas positions.

## LinkedIn

No tool in this repository logs in to LinkedIn or scrapes it. LinkedIn's user
agreement prohibits automated collection, accounts used for it are restricted
or closed, and it creates legal exposure for the company. The supported
routes are:

1. **LinkedIn Recruiter / Talent Insights / Sales Navigator** — search there,
   export the project or list to CSV, and drop the file into `data/imports/`.
2. **Manual entry** by a recruiter reading a profile, using
   `data/imports/TEMPLATE.csv`.
3. **Public search-engine results** (name, headline, location) as leads, which
   are recorded with `confidence: low` until verified.

## Legal points to confirm with counsel

This is a checklist, not legal advice.

- **India — DPDP Act 2023.** The exemption for publicly available data covers
  data the person made public themselves; data published by an employer may
  not fall under it. Confirm the lawful basis and notice obligations.
- **Singapore — PDPA.** There is a publicly-available-data exception and a
  business-contact-information exclusion; confirm they cover this use.
- **UAE — PDPL**, and **EU / UK — GDPR** for people based in Denmark, Germany,
  Cyprus, Greece or the UK (legitimate-interest assessment and the duty to
  inform people whose data was not collected from them).
- **Retention.** Re-verify or delete records not checked for 24 months
  (`as_of` shows the last check).

## Removal requests

If a person asks not to be held in the repository, add them to
`data/suppressions.json` and rebuild:

```json
[{"full_name": "Name As Recorded", "company": "Synergy Marine Group", "reason": "opt-out request", "date": "2026-12-14"}]
```

Use `"company": "*"` to suppress the name at every company. Also delete the
record from the file under `data/raw/` or `data/imports/` that introduced it.
