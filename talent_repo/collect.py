"""Collect staff listings from company websites into research batches.

Rules this collector keeps to:

* It reads only pages the company itself publishes about its staff.
* It identifies itself as a script (no browser impersonation), obeys
  robots.txt and waits between requests.
* If a site answers with a bot challenge, a login wall or an error, the page
  is reported as blocked and skipped. Nothing here tries to get past one.
* LinkedIn is never fetched.

Usage: python -m talent_repo collect [site ...]   (see SITES for names)
"""

from __future__ import annotations

import json
from functools import lru_cache
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlparse

from . import bio as biolib
from .normalize import infer_seniority, normalize_place, role_family

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_DIR = ROOT / "data" / "snapshots"
RAW_DIR = ROOT / "data" / "raw"
OVERRIDES_FILE = ROOT / "data" / "collect_overrides.json"

USER_AGENT = "team-page-reader/0.1 (script; reads public staff pages; obeys robots.txt)"
DEFAULT_DELAY = 3.0
_CHALLENGE = re.compile(r"just a moment|checking your browser|attention required|verify you are human|captcha", re.I)
_REFUSED_HOSTS = ("linkedin.com",)

_FAMILY_DEPARTMENT = {
    "Technical Superintendent / Vessel Manager": "Technical",
    "Fleet / Technical Manager": "Technical",
    "Electrical / Automation Superintendent": "Technical",
    "Marine Superintendent / Manager": "Marine/HSEQ",
    "HSEQ / DPA": "Marine/HSEQ",
    "Vetting": "Marine/HSEQ",
    "Crewing / Marine HR": "Crewing/Manning",
    "Training": "HR/Training",
    "HR / Admin": "HR/Training",
    "Operations": "Operations",
    "Commercial / Chartering": "Commercial/Chartering",
    "Newbuilding / Projects / Dry-dock": "Newbuilding/Projects",
    "Purchasing / Procurement": "Purchasing/Procurement",
    "Finance / Accounts": "Finance/Accounts",
    "IT / Digital": "IT/Digital",
    "Insurance / Claims / Legal": "Legal/Insurance/Claims",
    "Leadership": "Management/Leadership",
}

_INDIA_EVIDENCE = re.compile(
    r"\b(DMET|MERI\b|Marine Engineering (?:and )?Research Institute|T\.?S\.? ?(?:Chanakya|Rajendra|Dufferin|Jawahar)|"
    r"LBS College|Indian Maritime University|\bIMU\b|Tolani|IIT\b|IIM\b|Indian Navy|Indian national|"
    r"(?:University|College) of (?:Mumbai|Madras|Delhi|Calcutta|Kerala|Pune)|"
    r"Mumbai|Chennai|Kochi|Cochin|Kolkata|Delhi|Pune|Bangalore|Hyderabad|Visakhapatnam|Goa|Kerala|\bIndia\b)\b", re.I)


class Blocked(Exception):
    """The site refused the request or asked for a browser check. Do not retry around it."""


@dataclass
class Card:
    """One person as a company page presents them."""
    name: str
    title: str | None
    bio: str
    office_city: str | None
    office_country: str | None
    url: str
    section: str | None = None


@dataclass
class Fetcher:
    delay: float = DEFAULT_DELAY
    snapshot_dir: Path = SNAPSHOT_DIR
    _robots: dict = field(default_factory=dict)
    _last: dict = field(default_factory=dict)
    _session: object = None

    def _http(self):
        if self._session is None:
            import requests
            self._session = requests.Session()
            self._session.headers["User-Agent"] = USER_AGENT
        return self._session

    def _rules(self, url: str):
        parts = urlparse(url)
        host = f"{parts.scheme}://{parts.netloc}"
        if host not in self._robots:
            parser = robotparser.RobotFileParser()
            try:
                response = self._http().get(f"{host}/robots.txt", timeout=30)
                parser.parse(response.text.splitlines() if response.status_code == 200 else [])
            except Exception:
                parser.parse([])
            self._robots[host] = parser
        return host, self._robots[host]

    def _request(self, url: str):
        if any(refused in urlparse(url).netloc for refused in _REFUSED_HOSTS):
            raise Blocked(f"{url}: this collector does not fetch LinkedIn")
        host, rules = self._rules(url)
        if not rules.can_fetch(USER_AGENT, url):
            raise Blocked(f"{url}: disallowed by robots.txt")
        wait = max(self.delay, float(rules.crawl_delay(USER_AGENT) or 0))
        elapsed = time.monotonic() - self._last.get(host, 0)
        if elapsed < wait:
            time.sleep(wait - elapsed)
        response = self._http().get(url, timeout=120)
        self._last[host] = time.monotonic()
        if response.status_code in (401, 403, 429, 503):
            raise Blocked(f"{url}: HTTP {response.status_code} / bot check — skipped")
        if response.status_code != 200:
            raise Blocked(f"{url}: HTTP {response.status_code}")
        return response

    def get(self, url: str) -> str:
        response = self._request(url)
        if "charset" not in response.headers.get("content-type", "").lower():
            response.encoding = response.apparent_encoding
        html = response.text
        if len(html) < 20000 and _CHALLENGE.search(html[:3000]):
            raise Blocked(f"{url}: bot check page — skipped")
        self._snapshot(url, html)
        return html

    def get_bytes(self, url: str) -> bytes:
        """For PDFs. Not snapshotted: newsletters run to tens of megabytes."""
        return self._request(url).content

    def _snapshot(self, url: str, html: str) -> None:
        parts = urlparse(url)
        path = self.snapshot_dir / parts.netloc / (re.sub(r"[^A-Za-z0-9._-]+", "_", parts.path.strip("/")) or "index")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_suffix(".html").write_text(html, encoding="utf-8")


# --------------------------------------------------------------------------
# Site extractors: html -> cards
# --------------------------------------------------------------------------

_SYNERGY_COUNTRIES = {
    "india": "India", "singapore": "Singapore", "copenhagen": "Denmark", "dubai": "United Arab Emirates",
    "germany": "Germany", "hongkong": "Hong Kong", "philippines": "Philippines", "usa": "United States",
    "indonesia": "Indonesia", "saudi-arabia": "Saudi Arabia", "australia": "Australia",
}
_SYNERGY_DEFAULT_CITY = {"singapore": "Singapore", "copenhagen": "Copenhagen", "dubai": "Dubai",
                         "germany": "Hamburg", "hongkong": "Hong Kong"}


def synergy_team(html: str, url: str) -> list[Card]:
    """Synergy "Meet the team" pages: Elementor tabs (one per city) holding person cards."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    slug = urlparse(url).path.strip("/").split("/")[-1]
    country = _SYNERGY_COUNTRIES.get(slug)
    tabs = {button["aria-controls"]: button.get_text(" ", strip=True)
            for button in soup.select("[aria-controls^=e-n-tab-content]")}
    found = []
    for box in soup.select(".team-text-parent-container"):
        card = box.parent
        headings = [h.get_text(" ", strip=True) for h in card.select(".elementor-heading-title")]
        texts = [re.sub(r"\s+", " ", t.get_text(" ", strip=True)).strip()
                 for t in card.select(".elementor-widget-text-editor")]
        texts = [t for t in texts if t]
        if not headings or not headings[0]:
            continue
        section = next((tabs.get(a.get("id")) for a in card.parents if a.get("id", "").startswith("e-n-tab-content")), None)
        found.append((headings, texts, section))

    # Some cards carry leftover copies of another person's bio from the page
    # template. A person's own bio is the text shared with the fewest other cards.
    seen_in = Counter(text for _, texts, _ in found for text in set(texts))
    cards = []
    for headings, texts, section in found:
        text = min(reversed(texts), key=lambda t: seen_in[t]) if texts else ""
        # Only the India page uses its tabs for cities; elsewhere they name legal entities.
        city = section if slug == "india" and section not in (None, "MOL") else None
        cards.append(Card(
            name=headings[0],
            title=headings[1] if len(headings) > 1 else None,
            bio=text,
            office_city=city or _SYNERGY_DEFAULT_CITY.get(slug),
            office_country=country,
            url=url,
            section=section,
        ))
    return cards


_BSM_PLACES = [
    (r"\bIndia\b", "Mumbai", "India"), (r"Singapore", "Singapore", "Singapore"), (r"Hong Kong", "Hong Kong", "Hong Kong"),
    (r"Cyprus", "Limassol", "Cyprus"), (r"Deutschland|Germany", "Hamburg", "Germany"), (r"Hellas|Greece", None, "Greece"),
    (r"China", None, "China"), (r"British Isles|\bUK\b", None, "United Kingdom"), (r"Mexico", None, "Mexico"),
    (r"Poland", None, "Poland"), (r"Philippines", None, "Philippines"),
]


def bsm_management(html: str, url: str) -> list[Card]:
    """BSM "Our management": board, group directors and ship-management-centre directors."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    cards = []
    for wrapper in soup.select(".team-member-wrapper"):
        name = wrapper.select_one(".team-member-name")
        title = wrapper.select_one(".team-member-position")
        if not name:
            continue
        button = wrapper.select_one("button[data-open^=team-member-]:not([data-open*=contact])")
        modal = soup.find(id=button["data-open"]) if button else None
        text = modal.select_one(".richtext-container").get_text(" ", strip=True) if modal and modal.select_one(".richtext-container") else ""
        title_text = title.get_text(" ", strip=True) if title else None
        panel = next((a.get("id") for a in wrapper.parents if "tabs-panel" in (a.get("class") or [])), None)
        if panel == "group-directors" and title_text and "director" not in title_text.lower():
            title_text = f"Group Director – {title_text}"  # this tab prints only the function
        city = country = None
        if panel == "ship-management-centre-directors":
            city, country = next(((c, k) for pattern, c, k in _BSM_PLACES if re.search(pattern, title_text or "")), (None, None))
        cards.append(Card(name=name.get_text(" ", strip=True), title=title_text, bio=re.sub(r"\s+", " ", text).strip(),
                          office_city=city, office_country=country, url=url, section=panel))
    return cards


def bsm_contacts(html: str, url: str) -> list[Card]:
    """BSM "Contact us": the named head of each India office and crew service centre.

    Offices elsewhere are left out (their managing directors are on the management
    page). The training foundation's faculty page lists no location.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    cards = []
    for wrapper in soup.select(".contact-person-wrapper"):
        name, title = wrapper.select_one(".contact-name"), wrapper.select_one(".member-position")
        office = wrapper.find_parent(class_="contact-details-wrapper")
        if not name or not title or not office:
            continue
        office_text = office.get_text("\n", strip=True)
        if not re.search(r"\bIndia\b", office_text):
            continue
        name_text = name.get_text(" ", strip=True).split(",")[0].strip()
        title_text = re.sub(r"\s+", " ", title.get_text(" ", strip=True))
        heading = re.match(r"[^\n]*\(([^)]+)\)", office_text)
        in_title = re.search(r"\(India-([^)]+)\)", title_text)
        city = (in_title.group(1) if in_title else heading.group(1) if heading else None)
        if city in (None, "India"):
            city = "Mumbai" if "Mumbai" in office_text else None
        if not in_title and heading and "(" not in title_text:
            title_text = f"{title_text}, {office_text.splitlines()[0].replace('BSM ', '')}"
        cards.append(Card(name=name_text, title=title_text, bio="", office_city=city, office_country="India",
                          url=url, section="contacts"))
    if "training-foundation" in url:
        for wrapper in soup.select(".team-member-wrapper"):
            name, title = wrapper.select_one(".team-member-name"), wrapper.select_one(".team-member-position")
            if name and title and "visiting" not in title.get_text().lower():
                cards.append(Card(name=re.sub(r"^Captain\b", "Capt.", name.get_text(" ", strip=True)),
                                  title=f"{title.get_text(' ', strip=True)}, BSM Training Foundation", bio="",
                                  office_city=None, office_country=None, url=url, section="training"))
    return cards


def esm_about(html: str, url: str) -> list[Card]:
    """ESM "About us" department pages: a card per person with name, bold title and bio."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    in_india = "hr_india" in url
    cards = []
    for card in soup.select(".card"):
        name, body = card.select_one(".card-title"), card.select_one(".card-text")
        if not name or not body or not name.get_text(strip=True):
            continue
        # The name heading sometimes carries the title on a second line.
        parts = [part for part in name.get_text("\n", strip=True).split("\n") if part.strip()]
        person, heading_title = parts[0], " ".join(parts[1:]) or None
        strong = body.find("strong")
        title = heading_title or (strong.get_text(" ", strip=True) if strong else None)
        text = body.get_text(" ", strip=True)
        if title and text.startswith(title):
            text = text[len(title):]
        cards.append(Card(name=re.sub(r"\s+", " ", person), title=title,
                          bio=re.sub(r"\s+", " ", text).strip(),
                          office_city=None, office_country="India" if in_india else None, url=url))
    return cards


def anglo_eastern_leadership(html: str, url: str) -> list[Card]:
    """Anglo-Eastern executive committee: name and position only, no bios."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    cards, seen = [], set()
    for item in soup.select(".ae-executive-team--item"):
        name = item.select_one(".ae-executive-team--full-name")
        position = item.select_one(".ae-executive-team--position")
        if not name or name.get_text(strip=True) in seen:
            continue
        seen.add(name.get_text(strip=True))
        cards.append(Card(name=name.get_text(" ", strip=True), title=position.get_text(" ", strip=True) if position else None,
                          bio="", office_city=None, office_country=None, url=url))
    return cards


def fleet_profile(html: str, url: str) -> list[Card]:
    """Fleet Management: one page per person (leadership pages and "meet our people" interviews)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find("h1")
    if not heading:
        return []
    name = heading.get_text(" ", strip=True)
    title, paragraphs = None, []
    for element in heading.find_all_next(["p", "div"]):
        text = element.get_text(" ", strip=True)
        if text.startswith("Back to"):
            break
        if element.name == "div" and element.find(["div", "p"]):
            continue
        classes = " ".join(element.get("class", []))
        if title is None and text and ("text-color-black" in classes or "text-size-large" in classes) and text != name:
            title = text
        elif element.name == "p" and text and "heading-style" not in classes:
            paragraphs.append(text)
    if not title and not paragraphs:
        return []
    return [Card(name=re.sub(r"^Captain\s+", "Capt. ", name), title=title, bio=" ".join(paragraphs),
                 office_city=None, office_country=None, url=url)]


def sitemap_urls(sitemaps: str | list[str], pattern: str):
    """A SITES "urls" entry that is read from the site's own sitemap(s) at collection time."""
    def resolve(fetcher: Fetcher) -> list[str]:
        found = []
        for sitemap in ([sitemaps] if isinstance(sitemaps, str) else sitemaps):
            found += [loc for loc in re.findall(r"<loc>(.*?)</loc>", fetcher.get(sitemap)) if re.search(pattern, loc)]
        return found
    return resolve


def bsm_articles(min_id: int = 350):
    """BSM media-centre articles linked from its listing pages; ids below min_id predate late 2023."""
    def resolve(fetcher: Fetcher) -> list[str]:
        found = {}
        for listing in ("bsm-highlights/", "press-releases/", "articles/", ""):
            try:
                html = fetcher.get("https://www.bs-shipmanagement.com/media-centre/" + listing)
            except Blocked:
                continue
            for path, number in re.findall(r'href="(?:https://www\.bs-shipmanagement\.com)?(/media-centre/article/(\d+)/[^"]*)"', html):
                if int(number) >= min_id:
                    found[int(number)] = "https://www.bs-shipmanagement.com" + path
        return [found[number] for number in sorted(found, reverse=True)]
    return resolve


# --------------------------------------------------------------------------
# Newsletter mining: bylines and captions that give a name with a shore title
# --------------------------------------------------------------------------

_HON = r"(?:Mr|Ms|Mrs|Capt|Dr|Er|Prof)\.?"
_PERSON = r"[A-Z][A-Za-z’'.-]+(?:\s+[A-Z][A-Za-z’'.-]*){0,4}"
_SHORE_ROLE = (r"(?:Manager|Superintendent|Director|Executive|Head|Faculty|Principal|Dean|Controller|Coordinator|"
               r"Analyst|Officer|President|Counsel|Accountant|DPA|CSO|(?:Co-)?C[EOFTIC]O)")
_TITLE_WORD = r"(?:[A-Z][A-Za-z&/]*|and|of|&)"
_SHORE_TITLE = (rf"(?:[A-Z][A-Za-z&/,.\- ]{{0,60}}?)??\b{_SHORE_ROLE}\b"
                rf"(?:\s*[,–-]\s*{_TITLE_WORD}(?:\s+{_TITLE_WORD}){{0,4}})?")
_BYLINE_END = rf"(?=[,.;\n]|\s{{2,}}|\s+(?:&|and)\s+{_HON}\s|$)"
_HONORIFIC_INSIDE = re.compile(rf"\s*(?:,|&|and)?\s*\b{_HON}\s+[A-Z].*$")
_SEA_RANK = re.compile(r"\b(Chief Engineer|Chief Officer|First Officer|Second|Third|Fourth|Junior|Master|Cadet|Bosun|Deck Officer|"
                       r"Electrical Officer|Electro|Trainee|Gas Engineer|Pumpman|Oiler|Cook)\b")
_BYLINE_PATTERNS = [
    re.compile(rf"\bBy\s+({_HON}\s*{_PERSON}|{_PERSON}),\s+({_SHORE_TITLE}){_BYLINE_END}", re.M),
    re.compile(rf"\b({_HON}\s*{_PERSON})\s+\(({_SHORE_TITLE})\)"),
    re.compile(rf"\b({_HON}\s*{_PERSON}),\s+({_SHORE_TITLE}){_BYLINE_END}", re.M),
]


def mine_bylines(text: str) -> list[tuple[str, str]]:
    """(name, title) pairs from "By Mr. A B, Technical Manager" / "Ms. C D (Assistant Manager, HSEQA)".

    Deliberately narrow: a title must be attached to the name by a byline,
    brackets or a comma, and sea ranks are skipped, so crew lists are ignored.
    """
    text = re.sub(r"[ \t]{2,}", "  ", text)
    found: dict[str, str] = {}
    for pattern in _BYLINE_PATTERNS:
        for match in pattern.finditer(text):
            name = re.sub(r"\s+", " ", match.group(1)).strip()
            name = re.sub(r"\.\s+(?=[A-Z]\.)", ".", name)  # "S. P. Singh" -> "S.P. Singh"
            name = re.sub(rf"^({_HON[3:-4]})\.?\s*(?=[A-Z])", r"\1. ", name)  # "Mr.S.P. Singh" -> "Mr. S.P. Singh"
            title = re.sub(r"\s+", " ", match.group(2))
            title = _HONORIFIC_INSIDE.sub("", title).strip(" ,.–-&")  # the next person's name ran on
            title = re.sub(r"(?:[,\s]+(?:The|and|Mr|Ms|Mrs|Capt|Dr))+$", "", title)  # "…, and Mr" / "…, The"
            if not re.search(rf"\b{_SHORE_ROLE}\b", title) or _SEA_RANK.search(title) or len(name.split()) < 2:
                continue
            found.setdefault(name, title)
    return list(found.items())


# A department after a comma belongs to the title: "General Manager, QHSE".
_FUNCTION = (r"(?:QHSE|HSEQA?|HSSEQ|Technical|Marine(?: HR| Safety| Operations| Assurance)?|Crewing|"
             r"Crew(?: Management| Operations)?|Operations|Commercial|Tankers?|Dry(?: Bulk| Cargo)?(?: Operations)?|"
             r"Containers?|Fleet Personnel(?: Department)?|FPD|Procurement|Insurance|Finance|Accounts|IT|Newbuilding|"
             r"New Building|Training|Sustainability|Business Development|Manning|Safety|Quality|HR|Human Resources|"
             r"Legal|Compliance|Vetting|LNG|Gas|Projects|Fleet Care|Wellbeing|ESG)")
_FREE_NAME = (r"(?:(?:Captain|Capt|Mr|Ms|Mrs|Dr)\.?\s+)?[A-Z][a-z’'-]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-z’'-]+){1,2}")
_FREE_TITLE = (rf"(?:[A-Z][A-Za-z&/\- ]{{0,40}}?)??\b{_SHORE_ROLE}\b(?:\s+{_SHORE_ROLE}\b)*"
               r"(?:\s+(?:of|for|–|-)\s+[A-Z][A-Za-z&]+(?:\s+(?:[A-Z&][A-Za-z&]*|and|of)){0,4})?"
               rf"(?:,\s+{_FUNCTION}(?:\s+(?:&|and)\s+{_FUNCTION})?(?![A-Za-z]))?"
               r"(?:\s*\((?:[A-Z][A-Za-z ]+)\))?")
_NOT_A_NAME = re.compile(
    r"(?:By|As|In|Contact|Outlook|Group|Seminar|Panellists|Eastern[’']s|Conference|Event|Forum|Training|Operations|Compliance|Quotes|With|For|"
    r"Chairman|President|Director|Manager|Singapore|Athens|Norway|Cyprus|Bahrain|Shanghai|Kong|Mumbai|Manila|Dubai|"
    r"India|Greece|Japan|London|Hamburg|Limassol|Zhanjiang)\s")
_AE = r"Anglo-?\s?Eastern|AE[A-Z]{0,3}\b"


@lru_cache(maxsize=None)
def _mention_patterns(publisher: str):
    own_before = rf"(?:our|(?:{publisher})(?:’s|'s)?)\s+"
    return (
        [re.compile(rf"\b({_FREE_NAME}),\s+({own_before})?({_FREE_TITLE})"),
         re.compile(rf"\b({_FREE_NAME})\s+\(()({_FREE_TITLE})(?=[,)])")],
        re.compile(rf"^[,)]?\s*(?:at|of|with|for)?\s*(?:[Tt]he\s+)?(?:{publisher}|our\b)"),
        re.compile(rf"\s+(?:of|at|for)\s+(?:[Tt]he\s+)?(?:{publisher}).*$"),
    )


def mine_mentions(text: str, publisher: str = _AE) -> list[tuple[str, str, bool]]:
    """(name, title, own_staff) from running prose: "Asha Rao, our Fleet Manager" / "Asha Rao (Fleet Manager)".

    Looser than mine_bylines (no honorific needed), so a magazine's guests and
    clients match too. own_staff is True only when the sentence itself ties the
    person to the publisher ("our …", "… at Anglo-Eastern"); the rest need a
    reviewed {"keep": true} override before they are recorded. publisher is a
    regex for the names the company goes by in its own text.
    """
    patterns, own_after, own_in_title = _mention_patterns(publisher)
    flat = re.sub(r"\s+", " ", text)
    found: dict[str, tuple[str, bool]] = {}
    for pattern in patterns:
        for match in pattern.finditer(flat):
            name, own, title = match.group(1), match.group(2), match.group(3).strip(" ,–-")
            while _NOT_A_NAME.match(name) and len(name.split()) > 2:  # a heading or place ran into the name
                name = name.split(" ", 1)[1]
            name = re.sub(r"^(Capt|Mr|Ms|Mrs|Dr)\.?\s+", r"\1. ", re.sub(r"^Captain\s+", "Capt. ", name))
            if _SEA_RANK.search(re.sub(r"Cadet (?=Recruitment|Training|Programme)", "", title)) or _SEA_RANK.search(name):
                continue
            # The title pattern stops at a hyphen, so "… of Anglo-Eastern" is cut to "… of Anglo".
            in_title = own_in_title.search(title + flat[match.end():match.end() + 25])
            in_title = in_title if in_title and in_title.start() < len(title) else None
            own_staff = bool(own) or bool(in_title) or bool(own_after.match(flat[match.end():match.end() + 40]))
            if in_title:
                title = title[:in_title.start()]
            if name not in found or (own_staff and not found[name][1]):
                found[name] = (title, own_staff)
    return [(name, title, own_staff) for name, (title, own_staff) in found.items()]


def html_to_text(html: str) -> str:
    """Article text without navigation, scripts or footer."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "form"]):
        tag.decompose()
    whole = soup.get_text("\n", strip=True)
    for tag in ("main", "article"):
        part = soup.find(tag)
        text = part.get_text("\n", strip=True) if part else ""
        if len(text) > 0.4 * len(whole):  # some sites wrap only a teaser in <article>
            return text
    return whole


def pdf_to_text(data: bytes, layout: bool = True) -> str:
    import shutil
    import subprocess
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".pdf") as handle:
        handle.write(data)
        handle.flush()
        if shutil.which("pdftotext"):
            args = ["pdftotext", "-layout"] if layout else ["pdftotext"]  # without -layout: reading order
            return subprocess.run([*args, handle.name, "-"], capture_output=True, text=True,
                                  errors="replace", check=False).stdout
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(handle.name).pages)


_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _override(overrides: dict, company: str, name: str) -> dict:
    """The reviewed entry for a name, with or without its honorific."""
    bare = re.sub(r"^(?:Capt|Mr|Ms|Mrs|Dr)\.\s+", "", name)
    return overrides.get(f"{company}|{name}") or overrides.get(f"{company}|{bare}") or {}


def monthly_issues(url_template: str, months: int) -> list[tuple[str, list[str]]]:
    """(label, candidate URLs) for the last N months of a newsletter named like jul26.pdf / Jul26.pdf."""
    today = date.today()
    index = today.year * 12 + today.month - 1
    issues = []
    for back in range(months):
        year, month = (index - back) // 12, (index - back) % 12
        stems = (f"{_MONTHS[month]}{year % 100:02d}", f"{_MONTHS[month].capitalize()}{year % 100:02d}")
        issues.append((f"{_MONTHS[month].capitalize()} {year}", [url_template.format(issue=stem) for stem in stems]))
    return issues


_MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
                "november", "december"]
_ARTICLE_DATE = re.compile(r"\b(?:(\d{1,2})\s+([A-Z][a-z]{2,8})\.?,?\s+(20\d\d)|([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),\s+(20\d\d))\b")


def article_date(text: str) -> date | None:
    """The publication date printed at the top of an article, if there is one."""
    head = text[:500]  # further down, dates belong to the story or to links to other articles
    published = re.search(r"Published:?\s*", head)
    for match in _ARTICLE_DATE.finditer(head, published.end() if published else 0):
        day, month, year = (match.group(1), match.group(2), match.group(3)) if match.group(1) else (
            match.group(5), match.group(4), match.group(6))
        number = next((i for i, name in enumerate(_MONTH_NAMES, 1) if name.startswith(month.lower()[:3])), None)
        if number:
            try:
                return date(int(year), number, int(day))
            except ValueError:
                continue
    return None


def _known_names(company: str, raw_dir: Path, skip: Path) -> set[str]:
    """Name keys already on file for a company from other batches."""
    from .normalize import name_key

    known = set()
    for path in raw_dir.glob("*.json"):
        if path == skip:
            continue
        for record in json.loads(path.read_text(encoding="utf-8")):
            if record.get("current_company") == company:
                known.add(name_key(record.get("full_name", "")))
    return known


def collect_newsletters(company: str, issues: list[tuple[str, list[str]]], fetcher: Fetcher, out_path: Path,
                        log=print, prose: bool = False, publisher: str = _AE,
                        where: str = "the company’s own publication of {label}",
                        known: set[str] = frozenset(), article_max_age: int | None = None,
                        undated: str | None = None) -> Path | None:
    """Mine newsletter PDFs (newest first); keep each person's most recent mention.

    prose=False reads bylines and captions (mine_bylines). prose=True reads
    names in running text (mine_mentions) and records a person only when the
    sentence ties them to the company or a reviewed override says "keep".
    """
    today = date.today().isoformat()
    overrides = load_overrides()
    people: dict[str, dict] = {}
    seen_on: dict[str, date | None] = {}
    for label, urls in issues:
        text = None
        for url in urls:
            parts = urlparse(url)
            cache = fetcher.snapshot_dir / parts.netloc / (Path(parts.path).name + (".flow.txt" if prose else ".txt"))
            if cache.exists():
                text = cache.read_text(encoding="utf-8")
                break
            try:
                data = fetcher.get_bytes(url)
            except Blocked:
                continue
            if data.startswith(b"%PDF"):
                text = pdf_to_text(data, layout=not prose)
            elif prose and b"<html" in data[:3000].lower():
                text = html_to_text(data.decode("utf-8", "replace"))
            if text is not None:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(text, encoding="utf-8")
                break
        if text is None:
            log(f"  no issue  {label}")
            continue
        source, published = where.format(label=label), None
        if undated:  # web articles on a site that prints no date on the article itself
            source = undated
        elif article_max_age is not None:  # web articles: date each one, leave out the old ones
            published = article_date(text)
            if published and published.year < date.today().year - article_max_age:
                continue
            source = (f"a news article on the company’s website dated {published:%B %Y}" if published
                      else "an undated news article on the company’s website")
        if prose:
            mentions = mine_mentions(text, publisher)
            pairs = [(name, title) for name, title, own_staff in mentions
                     if own_staff or _override(overrides, company, name).get("keep")]
            for name, title, own_staff in mentions:
                from .normalize import name_key
                if not own_staff and not _override(overrides, company, name) and name_key(name) not in known:
                    log(f"         review  {name} | {title}")
        else:
            pairs = mine_bylines(text)
        log(f"  {len(pairs):4} people  {label}  {url}")
        for name, title in pairs:
            from .normalize import name_key
            key = name_key(name)
            override = _override(overrides, company, name)
            if override.get("skip"):
                continue
            if key in people and not (published and (seen_on.get(key) or date.max) < published):
                continue  # issues come newest first; articles come in any order, so the later date wins
            seen_on[key] = published
            title = override.get("current_title", title)
            family = role_family(title)
            in_india = override.get("office_country") == "India"
            people[key] = {
                "full_name": override.get("full_name", name), "current_company": company, "current_title": title,
                "department": _FAMILY_DEPARTMENT.get(family, "Other"), "seniority": infer_seniority(title),
                "office_city": override.get("office_city"), "office_country": override.get("office_country"),
                "vessel_types": [], "responsibility": None,
                "total_experience_years": None, "sea_experience_years": None, "shore_experience_years": None,
                "experience_note": None, "sea_rank": "Master" if name.startswith("Capt") else None,
                "career_history": [], "education": [], "certifications": [],
                "india_connection": (
                    {"status": "confirmed", "evidence": f"Placed at the company's India office by {source}"}
                    if in_india else {"status": "unverified", "evidence": None}),
                "profile_summary": f"Named with the title “{title}” in {source}. "
                                   "The title is as printed there and may have changed since.",
                "linkedin_url": None,
                "sources": [{"url": url, "type": "company_website", "accessed": today}],
                "confidence": "medium", "as_of": today,
            }
    if not people:
        return None
    out_path.write_text(json.dumps(list(people.values()), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return out_path


SITES = {
    "synergy": {
        "company": "Synergy Marine Group",
        "extract": synergy_team,
        "urls": [f"https://www.synergymarinegroup.com/about/meet-the-team/{slug}/" for slug in _SYNERGY_COUNTRIES],
    },
    "bsm": {
        "company": "Bernhard Schulte Shipmanagement",
        "extract": bsm_management,
        "urls": ["https://www.bs-shipmanagement.com/about-us/management/"],
    },
    "bsm_contacts": {
        "company": "Bernhard Schulte Shipmanagement",
        "extract": bsm_contacts,
        "urls": ["https://www.bs-shipmanagement.com/contact-us/",
                 "https://www.bs-shipmanagement.com/training-foundation/our-faculty/"],
    },
    "anglo_eastern": {
        "company": "Anglo-Eastern",
        "extract": anglo_eastern_leadership,
        "urls": ["https://www.angloeastern.com/about-us/leadership/"],
    },
    "esm": {
        "company": "Executive Ship Management",
        "extract": esm_about,
        "urls": [f"https://www.executiveship.com/{page}.html" for page in (
            "aboutus", "aboutus1", "aboutus_leadership2", "aboutus_technical", "aboutus_HSEQA",
            "aboutus_operation", "aboutus_hr_sg", "aboutus_hr_india", "aboutus_finance")],
    },
    "fleet": {
        "company": "Fleet Management Limited",
        "extract": fleet_profile,
        "urls": sitemap_urls("https://www.fleetship.com/sitemap.xml", r"/(?:leaderships|careers/people)/"),
    },
    "synergy_news": {
        "company": "Synergy Marine Group",
        "publisher": r"Synergy",
        "articles": sitemap_urls([f"https://www.synergymarinegroup.com/post-sitemap{n}.xml" for n in ("", "2", "3")],
                                 r"\.com/(?:press-release|news-archive|blog)/"),
    },
    "anglo_eastern_news": {
        "company": "Anglo-Eastern",
        "publisher": _AE,
        "articles": sitemap_urls("https://www.angloeastern.com/post-sitemap.xml", r"/news-and-insights/"),
    },
    "bsm_news": {
        "company": "Bernhard Schulte Shipmanagement",
        "publisher": r"BSM\b|Bernhard Schulte|Schulte Group",
        "articles": bsm_articles(),
        "undated": "a news article on the company’s website (published since late 2023; the page itself is undated)",
    },
    "fleet_news": {
        "company": "Fleet Management Limited",
        "publisher": r"Fleet Management|Fleet\b|FML\b|Caravel",
        "articles": sitemap_urls("https://www.fleetship.com/sitemap.xml", r"/(?:news|insights)/"),
    },
    "anglo_eastern_magazine": {
        # LeaderShip, the quarterly magazine; add each new issue's PDF link here (newest first).
        "company": "Anglo-Eastern",
        "prose": True,
        "issues": [
            ("Jun 2026", ["https://assets.angloeastern.com/assets/2026/05/AEUG26107-leadership-42-260514-double.pdf"]),
            ("Mar 2026", ["https://assets.angloeastern.com/assets/2026/02/AE-LeaderShip-March-2026_Issue-41.pdf"]),
            ("Jun 2025", ["https://assets.angloeastern.com/assets/2025/05/ae-leadership-june-2025.pdf"]),
            ("Mar 2025", ["https://assets.angloeastern.com/assets/2025/03/ae-leadership-mar-2025.pdf"]),
        ],
    },
    "esm_newsletters": {
        "company": "Executive Ship Management",
        "newsletter": "https://www.executiveship.com/newsletter_pdf/{issue}.pdf",
        "months": 36,
    },
}


# --------------------------------------------------------------------------
# cards -> records
# --------------------------------------------------------------------------

def load_overrides(path: Path = OVERRIDES_FILE) -> dict:
    """Manual corrections keyed by "<company>|<name>" (see docs/SOURCING_PLAYBOOK.md)."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def card_to_record(card: Card, company: str, overrides: dict | None = None, today: str | None = None) -> dict | None:
    """Build a record from a card; None when an override says to skip the card."""
    today = today or date.today().isoformat()
    override = (overrides or {}).get(f"{company}|{card.name}", {})
    if override.get("skip"):
        return None
    title = override.get("current_title") or card.title or biolib.extract_title(card.bio, card.name)
    experience = biolib.extract_experience(card.bio)
    joined = biolib.extract_join_year(card.bio)
    city, country = normalize_place(card.office_city, card.office_country)
    family = role_family(title)
    summary = biolib.professional_summary(card.bio) or (
        f"Listed as {title} on the company's website." if title else "")

    if country == "India":
        india = {"status": "confirmed", "evidence": f"Listed on the company's India page ({city or 'city not stated'})"}
    else:
        hit = _INDIA_EVIDENCE.search(card.bio)
        sentence = next((s for s in re.split(r"(?<=[.!?])\s+", card.bio) if hit and hit.group(0) in s), None)
        india = ({"status": "likely", "evidence": f"Company bio mentions {hit.group(0)}: “{sentence[:200]}”"}
                 if hit else {"status": "unverified", "evidence": None})

    record = {
        "full_name": card.name,
        "current_company": company,
        "current_title": title,
        "department": _FAMILY_DEPARTMENT.get(family, "Other"),
        "seniority": infer_seniority(title),
        "office_city": city,
        "office_country": country,
        "vessel_types": biolib.extract_vessel_types(card.bio),
        "responsibility": summary.split(". ")[0][:300] if not title else None,
        "total_experience_years": experience.get("total"),
        "sea_experience_years": experience.get("sea"),
        "shore_experience_years": None,
        "experience_note": experience.get("note"),
        "sea_rank": biolib.extract_sea_rank(card.name, card.bio),
        "career_history": ([{"company": company, "title": None, "start_year": joined, "end_year": None,
                             "note": "Joining year stated in company bio"}] if joined else []),
        "education": [],
        "certifications": [],
        "india_connection": india,
        "profile_summary": summary,
        "linkedin_url": None,
        "sources": [{"url": card.url, "type": "company_website", "accessed": today}],
        "confidence": "high",
        "as_of": today,
    }
    if card.section == "MOL":
        record["responsibility"] = (record["responsibility"] or "") + " Listed under the MOL team on the India page."
        record["responsibility"] = record["responsibility"].strip()
    record.update({k: v for k, v in override.items() if k != "current_title"})
    if "department" not in override and family in ("Other", "Unclassified", "Leadership"):
        record["department"] = _FAMILY_DEPARTMENT.get(role_family(title, None), record["department"])
    if record["current_title"]:
        record["responsibility"] = override.get("responsibility")
    return record


def collect(site: str, fetcher: Fetcher | None = None, out_dir: Path = RAW_DIR, log=print) -> Path | None:
    config = SITES[site]
    fetcher = fetcher or Fetcher()
    if "articles" in config:
        try:
            issues = [(url.rstrip("/").rsplit("/", 1)[-1][:60], [url]) for url in config["articles"](fetcher)]
        except Blocked as blocked:
            log(f"  blocked  {blocked}")
            return None
        out_path = out_dir / f"site_{site}.json"
        return collect_newsletters(config["company"], issues, fetcher, out_path, log, prose=True,
                                   publisher=config["publisher"], article_max_age=config.get("max_age_years", 3),
                                   undated=config.get("undated"),
                                   known=_known_names(config["company"], out_dir, out_path))
    if "newsletter" in config or "issues" in config:
        issues = config.get("issues") or monthly_issues(config["newsletter"], config.get("months", 12))
        return collect_newsletters(config["company"], issues, fetcher, out_dir / f"site_{site}.json", log,
                                   prose=config.get("prose", False))
    overrides = load_overrides()
    records, seen = [], set()
    try:
        urls = config["urls"](fetcher) if callable(config["urls"]) else config["urls"]
    except Blocked as blocked:
        log(f"  blocked  {blocked}")
        return None
    for url in urls:
        try:
            html = fetcher.get(url)
        except Blocked as blocked:
            log(f"  blocked  {blocked}")
            continue
        cards = config["extract"](html, url)
        log(f"  {len(cards):4} people  {url}")
        for card in cards:
            # "<company>|<name>@<country>" targets one listing of a person who is on two pages.
            scoped = overrides.get(f"{config['company']}|{card.name}@{card.office_country}")
            if (scoped or {}).get("skip") or card.name.lower() in seen:
                continue
            record = card_to_record(card, config["company"], overrides)
            if record:
                seen.add(card.name.lower())
                records.append(record)
    if not records:
        log(f"  nothing collected for {site}; existing batch left untouched")
        return None
    path = out_dir / f"site_{site}.json"
    path.write_text(json.dumps(records, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
