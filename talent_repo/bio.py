"""Turn a company-written staff bio into structured fields.

Company team pages describe people in prose ("Damanjeet has 26 years of
seagoing experience on bulk carriers and is currently Synergy's Marine
Manager..."). These helpers pull out only what the text states: years of
experience, joining year, vessel types, sea rank and — when no title is
printed separately — the job title. Nothing is guessed; a field the bio does
not state stays empty.
"""

from __future__ import annotations

import re

_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
}
_NUM = r"(\d{1,2}|" + "|".join(_NUMBER_WORDS) + r")(?:[- ](one|two|three|four|five|six|seven|eight|nine))?"

_SEA_WORDS = r"sea|seagoing|sea-going|sailing|seafaring|sailed|command|on ?board|afloat|shipboard"

_VESSEL_KEYWORDS = [
    ("LNG Carrier", r"\bLNG\b"),
    ("LPG Carrier", r"\bLPG\b|\bVLGC\b|gas carriers?|gas tankers?"),
    ("Chemical Tanker", r"chemical"),
    ("Product Tanker", r"product tankers?|\bMR tankers?\b|\bLR[12]\b"),
    ("Oil Tanker", r"oil tankers?|crude|\bVLCCs?\b|suezmax|aframax|(?<!chemical )(?<!product )(?<!gas )\btankers?\b"),
    ("Bulk Carrier", r"bulk|capesize|panamax|supramax|dry fleet|dry cargo"),
    ("Container", r"container"),
    ("Car Carrier", r"car carriers?|PCTC|\bPCC\b|ro-?ro|vehicle carriers?"),
    ("Offshore", r"offshore|\bOSV\b|\bAHTS\b|FPSO|\bFSRU\b"),
]

# Sentences about private life are not professional information and are left
# out of the stored summary.
_PERSONAL = re.compile(
    r"\b(enjoys?|loves?|likes? to|likes|hobb(?:y|ies)|passion(?:ate)? (?:for|about) (?:music|sport|travel|cook|photo|read)|"
    r"spare time|free time|leisure|relax(?:es|ing)?|unwind|outside (?:of )?work|off duty|weekends?|"
    r"daughters?|sons?|wife|husband|famil(?:y|ies)|kids|children|avid|fan of|film|movies?|music|cricket|football|"
    r"trekking|hiking|cycling|running|karaoke|gaming|cooking|gardening|photography|travell?ing|yoga|badminton|golf)\b",
    re.I,
)

_ROLE_NOUN = (r"(?:Manager|Superintendent|Director|Officer|Head|President|Controller|Person Ashore|Lead|"
              r"Executive|Engineer|Advisor|Adviser|Coordinator|Analyst|Accountant|Counsel|Principal|Trainer|Instructor)")
_TITLE = re.compile(
    r"((?:(?:[A-Z][A-Za-z&/’'.-]*|of|and|for|the|–|—|-|,)\s+){0,7}?" + _ROLE_NOUN +
    r"(?:\s*(?:–|—|-|of|for|,)\s*(?:[A-Z][A-Za-z&/’'-]*(?:\s+(?:and|of|&)\s+|\s+)?){1,5})?)"
)
_HEAD_OF = re.compile(r"(Head\s*(?:–|—|-|of)\s*(?:the\s+)?(?:[A-Z][A-Za-z&/’'-]*(?:\s+(?:and|of|&)\s+|\s+)?){1,5})")
_LEADING_NOISE = re.compile(
    r"^(?:(?:As|Presently|Currently|Now|Today|A|An|The|Our|Its|His|Her|He|She|And|Being|With|Since|In|At|Synergy(?:’s|'s)?|"
    r"MOL|Group(?=’s|'s)|is|was|a|an|the|of|and|for|–|—|-|,)\s+)+"
)


def _to_number(word: str, unit: str | None = None) -> int:
    value = int(word) if word.isdigit() else _NUMBER_WORDS[word.lower()]
    if unit:
        value += _NUMBER_WORDS[unit.lower()]
    return value


def extract_experience(bio: str) -> dict:
    """Return {total, sea, note} years stated in the bio (missing keys are absent)."""
    found: dict = {}
    notes = []
    for match in re.finditer(_NUM + r"\s+decades?\b([^.;]{0,60})", bio, re.I):
        years = _to_number(match.group(1), match.group(2)) * 10
        kind = "sea" if re.search(_SEA_WORDS, match.group(3), re.I) else "total"
        found.setdefault(kind, years)
        notes.append(match.group(0).strip())
    for match in re.finditer(_NUM + r"\s*\+?\s*years?(?:’|')?\s*(?:of\s+)?([^.;]{0,60})", bio, re.I):
        years = _to_number(match.group(1), match.group(2))
        tail = match.group(3)
        if years > 55:
            continue
        if re.search(r"^(?:old\b|ago\b|later\b|after\b|before\b)", tail, re.I):
            continue
        on_ships = re.search(r"\bon\s+(?:\w+[\s,/-]+){0,6}?(?:vessels?|ships?|tankers?|carriers?|bulkers?|containers?|LNGs?)\b", tail, re.I)
        if on_ships or re.search(_SEA_WORDS, tail, re.I) or re.search(rf"(?:{_SEA_WORDS})\W+(?:\w+\W+){{0,4}}$", bio[:match.start()], re.I):
            found.setdefault("sea", years)
            notes.append(match.group(0).strip())
        elif re.search(r"experience|maritime|industry|shipping|career|expertise|marine", tail, re.I):
            found.setdefault("total", years)
            notes.append(match.group(0).strip())
    if "total" in found and "sea" in found and found["sea"] > found["total"]:
        found["total"] = None
    if notes:
        found["note"] = "Bio states: " + "; ".join(f"“{n[:90].rstrip(' ,')}”" for n in notes[:3])
    return {k: v for k, v in found.items() if v is not None}


def extract_join_year(bio: str) -> int | None:
    """Year the person joined their current company, when the bio says so."""
    year = r"((?:19|20)\d\d)\b"
    patterns = [
        r"\b(?:joined|joining)\b(?![^.]{0,40}\bas a sailing)[^.]{0,70}?\bin\s+(?:\w+\s+)?" + year,
        r"\bbegan (?:his|her|their) career (?:with|at) [^.]{0,40}?\bin\s+" + year,
        r"\b(?:been (?:a )?part of|been with|working with|with (?:the )?(?:company|group))\b[^.]{0,40}?\bsince\s+" + year,
    ]
    for pattern in patterns:
        match = re.search(pattern, bio, re.I)
        if match:
            return int(match.group(1))
    return None


def extract_vessel_types(text: str) -> list[str]:
    return [vessel for vessel, pattern in _VESSEL_KEYWORDS if re.search(pattern, text, re.I)]


def extract_sea_rank(name: str, bio: str) -> str | None:
    if re.search(r"master mariner|\bas (?:a )?master\b|\bcommand(?:ed|ing)?\b|command experience", bio, re.I):
        return "Master"
    if re.search(r"chief engineer", bio, re.I):
        return "Chief Engineer"
    if re.match(r"\s*capt(?:ain)?\b\.?", name, re.I):
        return "Master"
    for rank in ("Chief Officer", "Second Engineer", "Marine Engineer"):
        if re.search(rank, bio, re.I):
            return rank
    return None


_PAST_ROLE_LEAD = re.compile(
    r"(?:join(?:ed|ing)|began|started|career|previously|formerly|earlier|prior|appointed|served|worked|"
    r"through the ranks|from|including|roles? (?:of|as)|rose|risen)[^.]{0,45}$", re.I)


def extract_title(bio: str, name: str = "") -> str | None:
    """Best-effort current job title from prose; None when the bio does not name one."""
    name_words = {w.lower().strip(".") for w in re.split(r"[\s.]+", name) if len(w) > 2}
    candidates = []
    for pattern in (_HEAD_OF, _TITLE):
        for match in pattern.finditer(bio):
            title = _LEADING_NOISE.sub("", match.group(1).strip(" ,–—-"))
            words = title.split()
            # "General Manager, Natarajan" — the trailing word is the person, not the role.
            while words and (words[-1].lower().strip(",.’'s") in name_words or words[-1] in (",", "–", "—", "-", "of", "for", "and")):
                words.pop()
            title = re.sub(r"\s+", " ", " ".join(words)).strip(" ,–—-")
            if len(title) < 6 or not re.search(_ROLE_NOUN + r"|Head", title):
                continue
            if re.fullmatch(r"(?:(?:Chief|Second|Third|Fourth|Marine|Mechanical|Electrical)\s+)?(?:Engineer|Officer)", title):
                continue  # a sea rank or a qualification, not a shore title
            if len(title.split()) == 1 and title != "Superintendent":
                continue  # a bare "Manager" says nothing
            if _PAST_ROLE_LEAD.search(bio[max(0, match.start() - 60):match.start(1)]):
                continue  # "joined as a Technical Superintendent" is where they started
            candidates.append((match.start(), title))
    if not candidates:
        return None
    # A role introduced with "now / currently / presently / is" beats one merely mentioned.
    for start, title in sorted(candidates):
        if re.search(r"(?:now|currently|presently|today|\bis)\b[^.]{0,30}$", bio[max(0, start - 40):start + 3], re.I):
            return title
    return sorted(candidates)[0][1]


def professional_summary(bio: str, limit: int = 1500) -> str:
    """The bio minus sentences about hobbies and family, trimmed to a few sentences."""
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z“\"])", bio.strip())
    # Place of birth is not recorded: drop an opening "Born in X," clause, and any other sentence about birth.
    sentences = [re.sub(r"^Born (?:and (?:raised|brought up) )?in [^,]+,\s*(\w)", lambda m: m.group(1).upper(), s)
                 for s in sentences]
    kept = [s for s in sentences if not _PERSONAL.search(s) and not re.search(r"\bborn\b", s, re.I)]
    out = ""
    for sentence in kept:
        if out and len(out) + len(sentence) > limit:
            break
        out = (out + " " + sentence).strip()
    return out
