# Sourcing playbook

How the repository is filled, in order of data quality.

## 1. Company-published pages (best)

Team pages, leadership pages, press releases and in-house magazines name
office staff with titles and often short bios. Known rich sources:

| Company | Source |
|---|---|
| Synergy Marine Group | "Meet the team" pages per office (`/about/meet-the-team/<office>/`): India, Chennai, Mumbai, Pune, Cochin, Singapore, Dubai, Philippines, Indonesia, Saudi Arabia, Germany, Copenhagen, USA, Hong Kong; "Fog Horn" newsletter |
| Fleet Management | `fleetship.com` Board, Executive Committee, `/leaderships/*`, `/careers/people/*`; Fleet News PDFs at `training.fleetship.com/fleetnews/` |
| BSM | Location pages per ship management centre; "BSM Highlights" magazine |
| Executive Ship Management | "About Us" team pages; monthly newsletter PDFs `executiveship.com/newsletter_pdf/<mon><yy>.pdf`; "Samundra Spirit" |
| Anglo-Eastern | "LeaderShip" quarterly magazine PDFs (`assets.angloeastern.com`); AEMA faculty pages (`aema.edu.in`) |
| TORM | Annual report management pages; careers stories |
| Scorpio | "Meet our Shorestaff" posts |
| MOL | "Hello MOLMI" newsletter |
| Wallem / OSM Thome | "True North" and Thome newsletters |

## 2. Trade press, conferences, industry bodies

Appointment news (Splash247, TradeWinds, Seatrade Maritime, Marine Insight,
Maritime Gateway, Sea and Coast, Marex Media), speaker bios (INMARCO,
CrewConnect, Inmex SMM), and committee lists of IME(I), CMMI, FOSMA, MASSA
and INSA, which give a name, title and employer.

## 3. LinkedIn — through Recruiter, not scraping

The bulk of superintendent-level profiles are only on LinkedIn. Use a
LinkedIn Recruiter seat (or Sales Navigator), run the searches below, export
the project to CSV and save it in `data/imports/`. See
`docs/DATA_GOVERNANCE.md` for why nothing here scrapes LinkedIn.

Search strings to start from (current company + title, then filter by
location India / Singapore / UAE):

```
("technical superintendent" OR "vessel manager" OR "TSI") AND ("Synergy Marine" OR "Synergy Maritime")
("fleet manager" OR "fleet group manager" OR "technical manager") AND "Fleet Management Limited"
("marine superintendent" OR "port captain" OR "DPA") AND "Bernhard Schulte Shipmanagement"
("vetting" OR "HSEQ" OR "QHSE") AND ("Anglo-Eastern" OR "Executive Ship Management")
("crewing manager" OR "fleet personnel" OR "marine HR") AND ("TORM" OR "Scorpio" OR "MSC Shipmanagement")
```

Add vessel-type keywords (`LNG`, `LPG`, `VLCC`, `chemical tanker`, `bulk`)
and institute keywords (`DMET`, `MERI`, `"T.S. Chanakya"`, `IMU`, `Tolani`)
to narrow down.

## 4. Public search results (leads only)

A public search for `"Technical Superintendent" "Synergy Marine" Chennai`
shows names, headlines and locations. These are recorded with
`confidence: low` and should be verified before use.

## Refresh cycle

- Quarterly: re-read the company pages in section 1 and re-run the build.
- Before any approach: re-verify the person's current role.
- Yearly: review records whose `as_of` is more than 12 months old.

## Target companies

`data/companies.json` lists the companies, their aliases (used to normalise
employer names) and India offices. "ASM" in the original brief was taken to
mean Anglo-Eastern Ship Management — correct the file if another company was
meant.
