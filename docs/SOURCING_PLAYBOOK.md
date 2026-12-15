# Sourcing playbook

How the repository is filled, in order of data quality.

## 1. Company-published pages (best)

Team pages, leadership pages and in-house newsletters name office staff with
titles and often short bios. The collector reads them directly:

```bash
python -m talent_repo collect
```

```bash
python -m talent_repo build
```

Reading every source in one go takes about an hour, because the collector
waits between requests to each site. Pages already read are kept in
`data/snapshots/`, so a re-run of one source (`python -m talent_repo collect
fleet`) is quick. Run it from an environment whose network allows the company
sites; the build itself needs no network.

| Collector | Reads | Yields |
|---|---|---|
| `synergy` | "Meet the team" pages for 11 countries | ~100 people with bios: fleet, technical and marine managers, DPAs, crewing, training |
| `bsm` | "Our management" page | Board, group directors, managing directors of each ship management centre |
| `bsm_contacts` | "Contact us" and training-foundation faculty pages | Named head of each India office and crew service centre (Mumbai, Chennai, Kochi, Kolkata, Delhi, Patna, Goa); training foundation staff |
| `anglo_eastern` | "Leadership" page | Executive committee: name and position only |
| `fleet` | Leadership pages and "meet our people" interviews listed in the site map | Board, executive committee and product directors with bios; staff interviews |
| `fleet_news`, `synergy_news`, `bsm_news`, `anglo_eastern_news` | News and insight articles on each company's site | Managers quoted or named with a title: crewing, QHSE, technical, training |
| `anglo_eastern_magazine` | LeaderShip magazine PDFs (issue links listed in `collect.py`) | Fleet directors and managers, vessel managers, Marine HR, QHSE and training staff named in articles |
| `esm` | "About us" department pages | Directors of technical, marine assurance, vetting, HR and crew |
| `esm_newsletters` | Monthly newsletter PDFs, last 36 months | Office staff named in bylines and captions with a shore title |

How it behaves (`talent_repo/collect.py`):

- It announces itself as a script, obeys `robots.txt` and waits between requests.
- A page that answers with a bot check, a login wall or an error is reported
  as *blocked* and skipped. Nothing tries to get past it. At the time of
  writing `torm.com`, `osmthome.com` and `vgrouplimited.com` answer this way.
  (`fleetship.com/leadership` shows no people in its HTML, but each leader has
  a page of their own listed in the site map, which is what `fleet` reads.)
- It never fetches LinkedIn.
- Bios are parsed only for what they state (years, joining year, vessel
  types, rank). Sentences about hobbies and family are left out.
- `data/collect_overrides.json` holds reviewed corrections, keyed
  `"<company>|<name as printed>"`: a title the prose parser got wrong, a
  department, or `{"skip": true}`. Titles ending "(as described)" are role
  descriptions taken from the bio where the page prints no title.
  Add `@<country>` to the key to target one listing of a person who appears
  on two pages.
- Magazine and news articles also name clients and guests, so those readers
  record a person only when the sentence ties them to the company ("our
  Fleet Manager", "… at Anglo-Eastern") or the overrides file says
  `{"keep": true}`. Each run prints the names still waiting for that decision
  as `review`; answer each with `keep` or `skip`. News articles are dated
  from the line at the top of the article, articles more than three years old
  are left out, and each person keeps their most recent mention.
- Newsletter mining is deliberately narrow: it keeps a name only when a shore
  title is attached to it by a byline, brackets or a comma. Review the output
  after each run — guests from other companies and columns that run together
  in the PDF still slip through — and record each correction in the overrides
  file so it survives the next run.

To add a company, write an extractor that turns its page into `Card`s and
register it in `SITES`. Sources worth adding next:

| Company | Source |
|---|---|
| Anglo-Eastern | Each new "LeaderShip" issue: add its PDF link to `anglo_eastern_magazine` in `collect.py`; issues before March 2025 are not linked as PDFs on the site |
| Executive Ship Management | "Samundra Spirit" magazine (training institute faculty) |
| Fleet Management | Fleet News PDFs, if a public index is found (`training.fleetship.com/fleetnews/` returned 404) |
| MOL | "Hello MOLMI" newsletter |
| Wallem / OSM Thome | "True North" and Thome newsletters |
| Maersk Tankers, Eastern Pacific, Seaspan, K Line, MSC, Columbia | No coverage from company sites yet; their hosts are not on the cloud environment's allowed list |

Looked at and left out: Scorpio's "meet the team" posts profile seafarers, not
office staff; BSM's ship management centre pages name only the managing
director already on its management page; Wilhelmsen's contact pages are sales
contacts.

## 2. Trade press, conferences, industry bodies

Appointment news (Splash247, TradeWinds, Seatrade Maritime, Marine Insight,
Maritime Gateway, Sea and Coast, Marex Media), speaker bios (INMARCO,
CrewConnect, Inmex SMM), and committee lists of IME(I), CMMI, FOSMA, MASSA
and INSA, which give a name, title and employer.

These are worked by hand (or by a research assistant), not by a collector:
read the page, write records that follow `docs/SCHEMA.md` into a new file
under `data/raw/`, then rebuild. To read a page politely from the command
line:

```bash
python -m talent_repo read https://splash247.com/?s=ship+management
```

```bash
python -m talent_repo read --links https://marexmedia.com/sitemap.xml
```

It obeys robots.txt, waits between requests, and refuses LinkedIn and
contact-data sites. The files named `r2_*`, `r3_*` and `r4_*` in `data/raw/`
were made this way in December 2026: `r2` from search results and company
publications, `r3` from a close reading of the company articles the collectors
had cached, `r4` from trade-press and conference pages. Records whose page
could not be opened are marked `low` and say so in the summary.

`r4_appointments.json` also holds Hafnia's staff directory
(https://hafnia.com/contact/), which lists technical, marine, HSEQ, crewing,
operations and purchasing staff by office. Only the Mumbai, Singapore and
Dubai offices were kept; re-read the page to refresh it. Where a trade-press
report shows that someone has moved, the old record is skipped in
`data/collect_overrides.json` and the new one is kept.

The cloud environment `talent-repository` allows the company sites plus
marexmedia.com, new.marexmedia.com, indiaseatradenews.com, informaconnect.com,
splash247.com, www.marineinsight.com, safety4sea.com, forums.capitallink.com,
www.shipmanagementinternational.com, hafnia.com, www.logisticsinsider.in and
cms.bhandarkarpublications.com. Other sites need adding there first.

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
employer names) and India offices. "ASM" in the original brief means
Anglo-Eastern Ship Management (confirmed).

## Link preview image

The picture that email and Teams show for the published link is
`docs/preview.jpg` (1200 × 630). Its design is `talent_repo/preview_card.html`;
to change it, edit that file, open it in a browser at 1200 × 630 and save a
screenshot over `docs/preview.jpg`. The preview tags are in the head of
`talent_repo/explorer_template.html`; if the site moves to another address,
change the two URLs there.
