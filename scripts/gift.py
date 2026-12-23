#!/usr/bin/env python3
"""Work a gift case: clues about a person + budget + occasion -> a ranked lineup, a wildcard and a no-money option.

Usage:
  python3 scripts/gift.py case.txt                       # writes .gift/case.json, prints a digest
  python3 scripts/gift.py case.txt --budget '$20-40' --occasion birthday --date 2026-12-30
  echo "my dad, 60th, $100, likes jazz" | python3 scripts/gift.py -
  python3 scripts/gift.py --demo

Input is free text ("my roommate's birthday, $30, she's into bouldering and always cold") or a short form,
one field per line (any of these, in any order):
  Who: / Relationship: / Occasion: / Date: / Budget: / Age: / Likes: / Dislikes: / Already has: /
  Recent life events: / They mentioned wanting:

Every clue keeps the exact phrase it came from. Gifts are scored from references/gift-catalog.json (generic ideas,
rough price bands, no brands) by how many clues they answer, budget fit, how close the giver is to the person, and the
occasion. Dislikes and "already has" items are removed before scoring. Prices are rough bands, never live prices.
"""
import argparse
import datetime as _dt
import hashlib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"
DEMO_TODAY = "2026-12-23"  # --demo always runs on this date (a Wednesday: Maya's Saturday birthday is 3 days out)
SHIP_BUFFER_DAYS = 7  # the "leave room for shipping" days used in Before you buy

STOP = set("""a an the and or of to in on for with by is are be as at that this it its from into each every all any some not no
she he they her him his them their hers theirs i me my we our you your really very so just also too lot lots likes like loves love
into big huge kind sort thing things stuff one has have had got own owns always never more most much anything something
everything that's pls please lol new fancy nice good allergy allergies allergic""".split())

RELATIONSHIPS = [
    # (pattern, relationship, closeness 1-4, group)
    (r"secret santa", "secret santa", 1, "work"),
    (r"white elephant|yankee swap", "white elephant", 1, "group"),
    (r"\bboss\b|manager|supervisor", "boss", 1, "work"),
    (r"co-?workers?|colleagues?|work friend|someone (?:i|we) work with|desk mate|teammate at work", "coworker", 1, "work"),
    (r"\bteacher\b|professor|coach\b|tutor\b", "teacher", 1, "acquaintance"),
    (r"neighbou?r|mail carrier|landlord|acquaintance", "acquaintance", 1, "acquaintance"),
    (r"girlfriend|boyfriend|\bgf\b|\bbf\b|\bwife\b|wifey|husband|hubby|fianc[ée]e?|spouse|\bpartner\b|\bbae\b|significant other", "partner", 4, "partner"),
    (r"\bmom\b|\bmum\b|mother|\bmama\b", "mom", 3, "parent"),
    (r"\bdad\b|father|\bpapa\b", "dad", 3, "parent"),
    (r"grandma|grandpa|grandmother|grandfather|nana\b|abuela|abuelo|grandparent", "grandparent", 3, "grandparent"),
    (r"best friend|\bbff\b|bestie", "best friend", 3, "friend"),
    (r"\bsister\b|\bbrother\b|sibling", "sibling", 3, "family"),
    (r"\bson\b|daughter|\bkid\b|\bchild\b|niece|nephew|grandkid|grandson|granddaughter|godchild|goddaughter|godson|toddler", "kid", 3, "kid"),
    (r"roommate|room-mate|flatmate|housemate|suitemate", "roommate", 2, "friend"),
    (r"in-laws?|mother-in-law|father-in-law|sister-in-law|brother-in-law", "in-law", 2, "family"),
    (r"\baunt\b|\buncle\b|cousin", "relative", 2, "family"),
    (r"\bfriend\b|buddy|\bpal\b", "friend", 2, "friend"),
]
OCCASIONS = [
    (r"secret santa", "secret santa", False),
    (r"white elephant|yankee swap", "white elephant", False),
    (r"sympathy|condolence|passed away|funeral|grieving|lost (?:her|his|their) (?:mom|dad|mother|father|husband|wife|partner|dog|cat|pet)", "sympathy", True),
    (r"get well|surgery|in the hospital|recovering|feeling sick|chemo", "get well", True),
    (r"baby shower", "baby shower", False),
    (r"housewarming|house-warming|new (?:apartment|house|home|place)|just moved", "housewarming", False),
    (r"birthday|\bbday\b|b-day", "birthday", False),
    (r"retirement|retiring|retires? (?:next|this|in|on)", "retirement", False),
    (r"graduat\w*", "graduation", False),
    (r"wedding|getting married", "wedding", False),
    (r"anniversary", "anniversary", False),
    (r"valentine", "valentine's day", False),
    (r"mother'?s day", "mother's day", False),
    (r"father'?s day", "father's day", False),
    (r"christmas|xmas|holiday gift|holidays\b", "holidays", False),
    (r"hanukkah|chanukah", "hanukkah", False),
    (r"diwali|\beid\b|lunar new year", "holiday", False),
    (r"thank[- ]?you|thanks for|to thank", "thank you", False),
    (r"farewell|going away|\bleaving\b|last day|moving away", "farewell", False),
    (r"new job|promotion|promoted", "new job", False),
    (r"\bturn(?:s|ing) \d+|\b\d+(?:st|nd|rd|th)\b(?! of)", "birthday", False),
]
OCCASION_TAGS = {"housewarming": ["new-home", "hosting"], "baby shower": ["new-baby"], "retirement": ["retirement"],
                 "graduation": ["student", "travel", "work"], "new job": ["work", "office"], "farewell": ["office", "travel"],
                 "get well": ["cozy", "warmth", "self-care", "reading", "puzzles"], "sympathy": ["cozy", "warmth", "self-care"],
                 "thank you": ["sweets", "coffee", "snacks"], "white elephant": ["humor", "snacks"]}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
FORM_FIELDS = {
    "who": "who", "for": "who", "recipient": "who", "relationship": "who", "person": "who",
    "occasion": "occasion", "event": "occasion", "date": "date", "when": "date",
    "budget": "budget", "price": "budget", "spend": "budget", "age": "age",
    "likes": "likes", "interests": "likes", "hobbies": "likes", "into": "likes", "clues": "likes", "notes": "likes", "about": "likes",
    "dislikes": "dislikes", "hates": "dislikes", "avoid": "dislikes", "allergies": "dislikes", "no": "dislikes",
    "already has": "has", "has": "has", "owns": "has",
    "recent life events": "events", "life events": "events", "recent events": "events", "news": "events", "events": "events",
    "they mentioned wanting": "wants", "mentioned wanting": "wants", "wants": "wants", "wishlist": "wants", "wish list": "wants",
}
CLOSENESS_TONE = {
    1: "Friendly and light. Nothing personal or inside-jokey. Sign with your full name.",
    2: "Warm and casual. One specific nod to a clue. Sign with your first name.",
    3: "Warm and personal. A shared memory or a nickname is welcome.",
    4: "Personal, can be romantic. Specific beats grand.",
}


INTENSE = r"keeps saying|wants to get (?:back )?into|super into|obsessed|nonstop|non-stop|really into|lives for|loves|is all about|every (?:day|morning|night|weekend)|\d+ times a week|all the time|constantly|huge \w+ fan|big \w+ fan"
CUSTOM = re.compile(r"custom|personali[sz]ed|engraved|printed with|made from their own|printed photo book|loaded with|star map", re.I)


class GiftError(ValueError):
    pass


def load_json(name):
    return json.loads((REF / name).read_text(encoding="utf-8"))


CATALOG = load_json("gift-catalog.json")["items"]
CLUES = load_json("clue-tags.json")
CLICHES = load_json("card-cliches.json")["banned"]


# ---------- small helpers ----------

def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9$' -]+", " ", s.lower().replace("’", "'"))).strip()


def sing(w):
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def content_words(s):
    return [sing(w) for w in re.findall(r"[a-z][a-z'-]+", s.lower()) if w not in STOP and len(w) > 2]


def money(s):
    return int(round(float(s.replace(",", ""))))


def band(lo, hi):
    return "free" if hi == 0 else (f"${lo}" if lo == hi else f"${lo}-{hi}")


# ---------- reading the case ----------

def split_form(text):
    """Return {field: text} if the input looks like a form (2+ 'Field: value' lines), else None."""
    fields, hits = {}, 0
    last = None
    for line in text.splitlines():
        m = re.match(r"^\s*[-*]?\s*([A-Za-z' ]{2,28}?)\s*[:=]\s*(.*)$", line)
        key = FORM_FIELDS.get(m.group(1).strip().lower()) if m else None
        if key:
            hits += 1
            fields[key] = (fields.get(key, "") + " ; " + m.group(2).strip()).strip(" ;")
            last = key
        elif line.strip() and last:
            fields[last] += " ; " + line.strip()
        elif line.strip():
            fields["likes"] = (fields.get("likes", "") + " ; " + line.strip()).strip(" ;")
    return fields if hits >= 2 else None


def parse_budget(text):
    """-> (min, max, phrase, currency) or None. Handles $30, under 50, $20-40, 20 to 40 bucks, around $100, no budget."""
    t = text.replace("–", "-").replace("—", "-")
    cur = "$"
    m = re.search(r"[£€]", t)
    if m:
        cur = m.group(0)
    sym = r"[$£€]"
    if re.search(r"\b(?:no money|broke|zero budget|no budget|\$0\b|can'?t spend anything|free gift|for free)\b", t, re.I):
        m = re.search(r"no money|broke|zero budget|no budget|\$0|can'?t spend anything|free gift|for free", t, re.I)
        return 0, 0, m.group(0), cur
    num = r"(\d[\d,]*(?:\.\d\d)?)(?![\d,])"
    unitctx = r"(?:\s*(?:dollars|bucks|usd|pounds|euros|budget|max|tops|or less|ish))"
    pats = [
        (rf"{sym}\s*{num}\s*(?:-|to|and)\s*{sym}?\s*{num}", "range"),
        (rf"(?:between\s+)?{num}\s*(?:-|to|and)\s*{num}{unitctx}", "range"),
        (rf"budget(?: is| of|:)?\s*(?:about |around |roughly )?{sym}?\s*{num}\s*(?:-|to)\s*{sym}?\s*{num}", "range"),
        (rf"(?:under|below|less than|max(?:imum)?(?: of)?|up to|no more than|at most|cap(?:ped)? (?:at|of)|limit(?: of| is)?|<)\s*{sym}?\s*{num}(?!\s*(?:years|yrs|yo\b|people|minutes|mins|miles|%|th|st|nd|rd))", "max"),
        (rf"(?:around|about|roughly|~|approx\.?(?:imately)?)\s*{sym}\s*{num}", "around"),
        (rf"(?:around|about|roughly|~)\s*{num}{unitctx}", "around"),
        (rf"budget(?: is| of|:)?\s*(?:about |around |roughly )?{sym}?\s*{num}", "max"),
        (rf"{sym}\s*{num}", "max"),
        (rf"{num}{unitctx}", "max"),
    ]
    for p, kind in pats:
        m = re.search(p, t, re.I)
        if not m:
            continue
        vals = [money(g) for g in m.groups() if g]
        if kind == "range" and len(vals) == 2:
            lo, hi = sorted(vals)
            return lo, hi, m.group(0).strip(), cur
        v = vals[0]
        if kind == "around":
            return int(v * 0.7), int(round(v * 1.15)), m.group(0).strip(), cur
        return 0, v, m.group(0).strip(), cur
    return None


def parse_age(text, occasion):
    t = text.lower()
    for p in [r"(\d{1,3})[- ]?(?:year|yr)s?[- ]?old", r"\bturn(?:s|ing) (\d{1,3})\b", r"\bage[d:]?\s*(\d{1,3})\b", r"\b(\d{1,3})\s*(?:yo|y/o)\b",
              r"\b(\d{1,3})(?:st|nd|rd|th)(?: birthday| bday| b-day)?\b", r"^\s*(\d{1,3})\s*$"]:
        m = re.search(p, t, re.M)
        if m:
            a = int(m.group(1))
            if 0 < a < 111 and not (p.startswith(r"\b(\d{1,3})(?:st") and re.search(r"(?:dec|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov)\w*\s+" + m.group(1), t)):
                return a, m.group(0).strip()
    if re.search(r"\btoddler\b", t):
        return 2, "toddler"
    if re.search(r"\bteen(?:ager)?\b", t):
        return 15, "teen"
    return None, None


def parse_date(text, today, occasion):
    t = text.lower()
    m = re.search(r"\bin (\d{1,2}|a|one|two|three|four|five|six|seven) (day|week)s?\b", t)
    if m:
        n = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}.get(m.group(1)) or int(m.group(1))
        return today + timedelta(days=n * (7 if m.group(2) == "week" else 1)), m.group(0)
    m = re.search(r"\btomorrow\b", t)
    if m:
        return today + timedelta(days=1), "tomorrow"
    m = re.search(r"\b(?:is|it'?s|for|party|dinner|birthday|bday)\s+(?:today|tonight)\b", t)
    if m:
        return today, m.group(0)
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!\s*(?:years?|yo))", t) or \
        re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t)
    if m:
        a, b = m.groups()
        mon, day = (MONTHS[a], int(b)) if a in MONTHS else (MONTHS[b], int(a))
        d = _future(today, mon, day)
        if d:
            return d, m.group(0)
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m:
        try:
            return date(*map(int, m.groups())), m.group(0)
        except ValueError:
            pass
    m = re.search(r"\b(\d{1,2})/(\d{1,2})\b(?!/\d)", t)
    if m and 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(2)) <= 31:
        d = _future(today, int(m.group(1)), int(m.group(2)))
        if d:
            return d, m.group(0)
    m = re.search(r"\b(?:on |this |next |by )?(mon|tue|wed|thu|fri|sat|sun)(?:day|s|sday|nesday|rsday|urday|r|rs)?\b", t)
    if m:
        wd = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].index(m.group(1))
        d = today + timedelta(days=(wd - today.weekday()) % 7 or 7)
        if m.group(0).startswith("next") and (d - today).days < 7:
            d += timedelta(days=7)
        return d, m.group(0).strip()
    m = re.search(r"\b(this weekend|next weekend|next week)\b", t)
    if m:
        if m.group(1) == "next week":
            return today + timedelta(days=7), m.group(1)
        sat = today + timedelta(days=(5 - today.weekday()) % 7)
        if m.group(1).startswith("next"):
            sat += timedelta(days=7)
        return sat, m.group(1)
    if occasion in ("holidays",) and today.month == 12 and today.day <= 25:
        return date(today.year, 12, 25), "Christmas (Dec 25)"
    if occasion == "valentine's day":
        return _future(today, 2, 14), "Valentine's Day (Feb 14)"
    return None, None


def _future(today, mon, day):
    try:
        d = date(today.year, mon, day)
    except ValueError:
        return None
    return d if d >= today else date(today.year + 1, mon, day)


def find_relationship(text):
    t = text.lower()
    best = None
    for p, rel, close, group in RELATIONSHIPS:
        m = re.search(p, t)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), rel, close, group, m.group(0))
    if not best:
        return {"relationship": None, "closeness": 2, "group": "unknown", "phrase": None}
    _, rel, close, group, phrase = best
    if re.search(r"barely know|don'?t (?:really )?know (?:him|her|them)|hardly know|never (?:really )?talked|met (?:once|twice)", t):
        close = 1
    if rel == "secret santa":
        m = re.search(r"co-?worker|colleague|work", t)
        group = "work" if m else "group"
    return {"relationship": rel, "closeness": close, "group": group, "phrase": phrase}


def find_name(text, rel_phrase):
    if not rel_phrase:
        return None
    m = re.search(re.escape(rel_phrase) + r"(?:'s)?,?[ \t]+([A-Z][a-z]{1,15})\b(?!\s*:)", text, re.I)
    if m and m.group(1)[0].isupper() and m.group(1).lower() not in STOP | {"birthday", "christmas", "secret", "for", "who", "is", "turns", "turning"} | set(FORM_FIELDS):
        return m.group(1)
    return None


def find_pronoun(text):
    t = " " + text.lower() + " "
    counts = {"she": len(re.findall(r"\b(?:she|her|hers|she's)\b", t)), "he": len(re.findall(r"\b(?:he|him|his|he's)\b", t)),
              "they": len(re.findall(r"\b(?:they|them|their|they're)\b", t))}
    best = max(counts, key=counts.get)
    return best if counts[best] else None


def clauses(text):
    parts = re.split(r"[.;!?\n]+|,\s*(?=(?:and |but )?(?:she|he|they|hates|loves|likes|has|owns|already|mentioned|always|is|just|no |not |doesn|isn|recently|keeps|wants)\b)|\bbut\b", text, flags=re.I)
    return [p.strip(" ,-") for p in parts if p and p.strip(" ,-")]


PET_TAGS = {"pets", "dog", "cat"}
NOT_PET_NAMES = {"she", "he", "they", "and", "but", "is", "who", "i", "the", "her", "his", "their", "also", "plus", "which", "so",
                 "because", "for", "since", "who's", "that"}
GENRES = (r"(?:fantasy|sci-?fi|science fiction|romance|mystery|mysteries|thrillers?|horror|manga|comics|graphic novels|poetry|"
          r"history|biograph(?:y|ies)|ya|classics|memoirs?)")
HOBBY_LEAD = re.compile(
    r"(?:(?:she|he|they)\s+(?:keeps saying|said|mentioned|has been saying|told me|keeps talking about)\s+(?:(?:she|he|they)\s+)?)?"
    r"(?:wants?|wanted|would love|has been wanting|been wanting|always wanted|has always wanted|has been meaning|been meaning)\s+to\s+"
    r"(?:get (?:back )?into|take up|learn(?: how to)?|try|start|get better at|pick up|get back to)\s+(?:[a-z'-]+\s+)?$")
MODIFIER_WORDS = {"film", "analog", "street", "wildlife", "landscape", "portrait", "food", "specialty", "craft", "indoor",
                  "outdoor", "trail", "road"}


def widen(cl, low, s, e, tags):
    """Grow a clue to the words that make it specific: 'her dog Biscuit', 'reads fantasy novels',
    'she keeps saying she wants to get back into film photography'. -> (s, e, pet name or None)."""
    pet = None
    if set(tags) & PET_TAGS:
        m = re.match(r"(?:\s+(?:named|called))?,?\s+([A-Z][a-z]{1,15})\b(?!')", cl[e:])
        if m and m.group(1).lower() not in STOP | NOT_PET_NAMES and not re.match(r"\s*:", cl[e + m.end():]):
            pet, e = m.group(1), e + m.end()
        m = re.search(r"\b(?:her|his|their|my|our)\s+(?:(?:little|old|new|senior|rescue|sweet|beloved|two|three)\s+)?$", low[:s])
        if m:
            s = m.start()
    if "reading" in tags:
        m = re.match(rf"\s+{GENRES}(?:\s+(?:novels?|books?|series))?\b", low[e:])
        if m:
            e += m.end()
        m = re.search(rf"\b{GENRES}\s+$", low[:s])
        if m:
            s = m.start()
    m = HOBBY_LEAD.search(low[:s])
    if m:
        s = m.start()
    return s, e, pet


def extract_clues(text, field="auto"):
    """-> list of {phrase, field, tags, label, clause, pet?}. field: like / dislike / has / event / auto."""
    out = []
    for cl in clauses(text):
        taken = []
        low = cl.lower()
        for c in CLUES["clues"]:
            for m in re.finditer(c["pattern"], low):
                s, e = m.span()
                if any(s < te and e > ts for ts, te, _ in taken):
                    continue
                # a modifier right before another clue belongs to it: "film photography" is photography, not movies
                nxt = next((k for k, (ts, te, _) in enumerate(taken) if ts == e + 1 and low[e] == " "), None)
                if nxt is not None and low[s:e] in MODIFIER_WORDS:
                    ts, te, idx = taken[nxt]
                    taken[nxt] = (s, te, idx)
                    out[idx]["phrase"] = cl[s:te]
                    continue
                ws, we, pet = widen(cl, low, s, e, c["tags"])
                if not any(ws < te and we > ts for ts, te, _ in taken):
                    s, e = ws, we
                else:
                    pet = None
                taken.append((s, e, len(out)))
                f = field
                before = low[max(0, s - 32):s]
                if f == "auto":
                    if re.search(CLUES["negators"] + r"[\w\s'-]{0,22}$", before) and not c["tags"][0] in ("no-alcohol", "minimalist", "has-everything"):
                        f = "dislike"
                    elif re.search(r"already (?:has|have|owns|got)|just (?:got|bought)|has (?:a|an) new\b[\w\s'-]{0,22}$", before):
                        f = "has"
                    else:
                        f = "like"
                out.append({"phrase": cl[s:e], "field": f, "tags": c["tags"], "label": c["label"], "clause": cl})
                if pet:
                    out[-1]["pet"] = pet
    return out


def extract_dislikes(text):
    """Objects of 'hates X', 'no more X', 'allergic to X' -> phrases + content words."""
    res = []
    for cl in clauses(text):
        for m in re.finditer(r"\b(?:hates?|dislikes?|doesn'?t (?:like|want|need|drink|eat)|does not (?:like|want|need)|not (?:into|a fan of|big on)|isn'?t (?:into|a fan of|big on)|can'?t stand|no more|enough|allergic to|avoids?|please no|nothing with|nothing that'?s)\s+([^,;.]+)", cl, re.I):
            obj = re.split(r"\b(?:and (?:she|he|they|loves|likes)|but|because|since)\b", m.group(1), flags=re.I)[0].strip()
            words = [w for w in content_words(obj) if len(w) > 2][:5]
            if words:
                res.append({"phrase": m.group(0).strip(), "words": words})
    return res


def extract_has(text):
    res = []
    for cl in clauses(text):
        for m in re.finditer(r"\b(?:already (?:has|have|owns|got)|just (?:got|bought)|has (?:a|an) new|owns (?:a|an))\s+([^,;.]+)", cl, re.I):
            obj = re.split(r"\b(?:and (?:she|he|they)|but|because)\b", m.group(1), flags=re.I)[0].strip()
            words = content_words(obj)
            if words and not re.search(r"every|everything|all the", obj, re.I):
                res.append({"phrase": m.group(0).strip(), "words": words})
    return res


WANT_RX = re.compile(
    r"(?:(?:she|he|they)\s+(?:mentioned|said|keeps saying|told me|has been saying)(?:\s+(?:she|he|they))?\s+(?:wants?|wanted|wanting|would love|needs?|needed)\s+(?:to (?:get|try|have|do)\s+)?"
    r"|(?:mentioned|keeps talking about|has been eyeing|been eyeing|has been wanting|been wanting|always wanted|has always wanted|on (?:her|his|their) (?:wish ?list|list)(?: is)?:?|wish ?list(?: has| is)?:?|keeps looking at|wants to try|would love(?: to have)?|needs a new)\s+(?:wanting\s+|to (?:get|try|have|do)\s+)?)"
    r"(?:a |an |some |the |new )?([^,;.!\n]{2,60})", re.I)


def extract_wants(text):
    res = []
    for m in WANT_RX.finditer(text):
        before = text[max(0, m.start() - 3):m.start()]
        if re.search(r"\bI\s*$", before):
            continue
        obj = m.group(1)
        cut = re.search(r"\s+(?:and (?:she|he|they|loves?|likes?|is|has|always|also|keeps)|but|because|for (?:her|his|their)|so|which|that)\b|[^\w\s'&/-]", obj, re.I)
        if cut:
            obj = obj[:cut.start()]
        obj = obj.strip(" '\"")
        hobby = re.sub(r"^(?:back into|into|back to)\s+", "", obj, flags=re.I)
        if hobby != obj:  # "wants to get back into film photography" is an interest (a clue), not a thing to buy
            if extract_clues(hobby):
                continue
            obj = hobby
        if content_words(obj):
            end = m.start(1) + m.group(1).find(obj) + len(obj)
            res.append({"phrase": text[m.start():end].strip(), "object": obj, "words": content_words(obj)})
    return res


# ---------- scoring ----------

def age_ok(item, age, kid):
    a = item["ages"]
    if age is not None:
        if age < 13:
            return a in ("all", "kid")
        if age < 18:
            return a in ("all", "teen+")
        if age < 21:
            return a != "kid" and a != "21+"
        return a != "kid"
    if kid:
        return a in ("all", "kid", "teen+")
    return a != "kid"


def item_text(item):
    return norm(item["name"] + " " + " ".join(item["keys"]))


def hits_words(item, words):
    blob = " ".join(sing(w) for w in item_text(item).split())
    return [w for w in words if len(w) > 2 and re.search(rf"\b{re.escape(w)}", blob)]


def has_match(item, h):
    obj = " ".join(sing(w) for w in norm(h["phrase"]).split())
    key_hit = False
    for k in item["keys"]:
        ks = " ".join(sing(w) for w in norm(k).split())
        if " " in ks:
            key_hit = key_hit or bool(re.search(rf"\b{re.escape(ks)}\b", obj))
        else:
            key_hit = key_hit or any(re.search(rf"\b{re.escape(ks)}$", part.strip()) for part in re.split(r",| and | or ", obj))
    hw = hits_words(item, h["words"])
    return key_hit or (hw and len(hw) >= len(set(h["words"])))


def investigate(text, budget=None, occasion=None, relationship=None, age=None, when=None, today=None):
    raw = (text or "").strip()
    if not raw:
        raise GiftError("the case file is empty. Tell me who it's for, the occasion, a budget and a few things about them")
    if today is None:
        raise GiftError("no date to work from: pass today (the CLI uses --today, a fixed date in --demo, or the computer's date)")
    form = split_form(raw)
    full = raw
    extra = " ".join(x for x in [budget and f"budget {budget}", occasion, relationship, age and f"age {age}", when] if x)
    scan = full + ("\n" + extra if extra else "")

    # who / occasion / budget / age / date
    who = find_relationship((form or {}).get("who", "") + " " + (relationship or "") + " " + scan)
    who["name"] = find_name(scan, who["phrase"])
    who["pronoun"] = find_pronoun(raw)
    occ, occ_phrase, serious = None, None, False
    src = ((form or {}).get("occasion", "") + " " + (occasion or "")).strip()
    for text_ in ([src] if src else []) + [scan]:
        for p, name, ser in OCCASIONS:
            m = re.search(p, text_, re.I)
            if m:
                occ, occ_phrase, serious = name, m.group(0), ser
                break
        if occ:
            break
    if who["relationship"] in ("secret santa", "white elephant"):
        occ, occ_phrase = who["relationship"], who["phrase"]
        inner = find_relationship(re.sub(r"secret santa|white elephant|yankee swap", " ", scan, flags=re.I))
        if inner["relationship"]:
            who.update({k: inner[k] for k in ("relationship", "group")})
            who["closeness"] = min(who["closeness"], inner["closeness"])
            who["phrase"] = who["phrase"]
        else:
            who["relationship"] = "coworker" if who["group"] == "work" else "gift exchange"
    b = parse_budget(budget) if budget else None
    b = b or parse_budget((form or {}).get("budget", "")) or parse_budget(scan)
    age_v, age_phrase = (int(age), f"age {age}") if age and str(age).isdigit() else parse_age((form or {}).get("age", "") + " " + scan, occ)
    kid = who["group"] == "kid" or (age_v is not None and age_v < 13)
    if who["group"] == "kid" and age_v is not None and age_v >= 18:
        kid = False
    milestone = age_v if (occ == "birthday" and age_v and (age_v % 10 == 0 or age_v in (16, 18, 21))) else None
    ev_date, date_phrase = parse_date(((form or {}).get("date", "") + " " + (when or "")).strip() or scan, today, occ)
    if not ev_date and (form or {}).get("date"):
        ev_date, date_phrase = parse_date(scan, today, occ)

    # clues
    clues = []
    if form:
        for key, fld in (("likes", "like"), ("who", "like"), ("events", "event"), ("dislikes", "dislike"), ("has", "has"), ("wants", "like"), ("occasion", "like")):
            if form.get(key):
                for c in extract_clues(form[key], "auto" if fld == "like" else fld):
                    if key == "events" and c["field"] == "like":
                        c["field"] = "event"
                    clues.append(c)
        dislikes = extract_dislikes(form.get("likes", "")) + [{"phrase": p.strip(), "words": content_words(p)} for p in re.split(r"[;,]| and ", form.get("dislikes", "")) if content_words(p)]
        has = extract_has(form.get("likes", "")) + [{"phrase": p.strip(), "words": content_words(p)} for p in re.split(r"[;,]| and ", form.get("has", "")) if content_words(p) and not re.search(r"every|everything", p, re.I)]
        wants = extract_wants(form.get("likes", "")) + [{"phrase": p.strip(), "object": p.strip(), "words": content_words(p)} for p in re.split(r"[;,]", form.get("wants", "")) if content_words(p)]
    else:
        clues = extract_clues(raw)
        dislikes, has, wants = extract_dislikes(raw), extract_has(raw), extract_wants(raw)
    for d in dislikes:  # tags from dislike phrases
        for c in extract_clues(d["phrase"], "dislike"):
            if c["phrase"].lower() not in [x["phrase"].lower() for x in clues if x["field"] == "dislike"]:
                clues.append(c)
    for c in clues:
        if c["field"] == "like" and re.search(r"retir|new (?:apartment|house|home|job|place)|moved|baby|pregnan|graduat|promot", c["phrase"], re.I):
            c["field"] = "event"
    if form and re.search(r"\bevery(?:thing| gadget| tool)?\b|all the", form.get("has", ""), re.I):
        clues = [c for c in clues if not (c["field"] == "has" and re.search(r"\bevery|all the", c["clause"], re.I))]
        clues.append({"phrase": re.search(r"[^;,]*\bevery[^;,]*|[^;,]*all the[^;,]*", form["has"], re.I).group(0).strip(), "field": "has",
                      "tags": ["has-everything"], "label": "has everything", "clause": form["has"]})
    flags = {"has_everything": any("has-everything" in c["tags"] for c in clues),
             "minimalist": any("minimalist" in c["tags"] for c in clues),
             "no_alcohol": any("no-alcohol" in c["tags"] for c in clues) or bool(re.search(r"doesn'?t drink|sober|no alcohol", raw, re.I)),
             "vegan": any("vegan" in c["tags"] for c in clues),
             "snooping_request": bool(re.search(CLUES["snooping"], raw, re.I)),
             "kid": kid, "serious": serious, "budget_assumed": b is None}
    kid_skipped = []
    if kid:
        for m in re.finditer(CLUES["unsafe_for_kids"], raw, re.I):
            kid_skipped.append(m.group(0))
        wants = [w for w in wants if not re.search(CLUES["unsafe_for_kids"], w["object"], re.I)]
    like_clues = [c for c in clues if c["field"] in ("like", "event", "has") and not set(c["tags"]) & {"has-everything", "minimalist", "no-alcohol", "vegan"}]
    dislike_tags = {t for c in clues if c["field"] == "dislike" for t in c["tags"]}
    dislike_words = sorted({w for d in dislikes for w in d["words"]})
    if not like_clues and not wants:
        if not (who["relationship"] or occ):
            raise GiftError("no clues to work with. Tell me who it's for and 2-3 things they like, do, or said lately")

    if b is None:
        bmin, bmax, bphrase, cur = 0, 50, None, "$"
    else:
        bmin, bmax, bphrase, cur = b
    close = who["closeness"]
    context = []  # relationship/occasion phrases a safe pick can cite
    for ph in (who["phrase"], occ_phrase):
        if ph and ph.lower() not in [x.lower() for x in context]:
            context.append(ph)
    m = re.search(r"barely know \w+|don'?t (?:really )?know \w+|hardly know \w+", raw, re.I)
    if m:
        context.append(m.group(0))

    early_days = (ev_date - today).days if ev_date else None
    groups = {}
    for c in like_clues:
        g = groups.setdefault(c["label"], {"phrases": [], "clauses": [], "tags": c["tags"], "base": 0})
        if c["phrase"].lower() not in [x.lower() for x in g["phrases"]]:
            g["phrases"].append(c["phrase"])
            g["clauses"].append(c["clause"].lower())
        base = {"like": 3.0, "event": 2.5, "has": 1.5}[c["field"]]
        if c["field"] == "like" and re.search(INTENSE, c["clause"], re.I):
            base *= 1.3
        g["base"] = max(g["base"], base)

    # filter + score
    excluded, scored = [], []
    for it in CATALOG:
        reason = None
        tags = set(it["tags"])
        lo, hi = it["price"]
        if not age_ok(it, age_v, kid):
            reason = "not right for their age" if (age_v is not None or kid) else None
            if not reason:
                continue
        elif tags & dislike_tags:
            bad = next(c for c in clues if c["field"] == "dislike" and set(c["tags"]) & tags)
            reason = f"dislike: '{bad['phrase']}'"
        elif hits_words(it, dislike_words):
            reason = f"dislike: '{next(d['phrase'] for d in dislikes if hits_words(it, d['words']))}'"
        elif any(has_match(it, h) for h in has):
            reason = f"already has: '{next(h['phrase'] for h in has if has_match(it, h))}'"
        elif "alcohol" in tags and (flags["no_alcohol"] or (close == 1 and not tags & {t for c in like_clues for t in c["tags"]})):
            reason = "alcohol: they don't drink" if flags["no_alcohol"] else None
            if not reason:
                continue
        elif serious and "humor" in tags:
            reason = "no jokes for a hard time"
        elif "new-baby" in tags and not (occ in ("baby shower",) or any("new-baby" in c["tags"] for c in like_clues)):
            continue
        elif "meat" in tags and flags["vegan"]:
            reason = "they don't eat meat"
        elif lo > bmax:
            continue
        if reason:
            excluded.append({"name": it["name"], "reason": reason})
            continue
        matched, score, primary = [], 0.0, None
        for lab, g in groups.items():
            prim = g["tags"][0] in tags
            sec = bool(tags & set(g["tags"][1:]))
            if prim or sec:
                pos = it["tags"].index(g["tags"][0]) if prim else 9
                w = g["base"] * ((1.0 if pos < 2 else 0.8 if pos < 3 else 0.55) if prim else 0.35)
                phrase = g["phrases"][0]
                name_words = [x for x in content_words(re.sub(r"\(.*?\)", "", it["name"])) if len(x) > 3]
                for ph, cl in zip(g["phrases"], g["clauses"]):
                    if any(re.search(rf"\b{re.escape(x)}", cl) for x in name_words):
                        phrase, w = ph, w + 0.8
                        break
                matched.append({"phrase": phrase, "label": lab, "w": w, "strong": prim})
                score += w
        for mb in matched:  # a specific clue (fantasy: fantasy+reading) already covers the broad one (reads): don't count reading twice
            if any(ma is not mb and ma["strong"] and groups[mb["label"]]["tags"][0] in groups[ma["label"]]["tags"][1:] for ma in matched):
                score -= mb["w"] * 0.7
                mb["w"] *= 0.3
        want_hit = None
        if matched:
            primary = max(matched, key=lambda x: x["w"])["phrase"]
        occ_bonus = 1.5 if (occ and (occ in it["occasions"] or tags & set(OCCASION_TAGS.get(occ, [])))) else 0
        if milestone and it["personal"] >= 2:
            occ_bonus += 0.5
        score += occ_bonus
        if flags["has_everything"]:
            score += 2 if it["kind"] in ("experience", "consumable") else 0
            score -= 3 if "gadget" in tags else 0
        if flags["minimalist"]:
            score += 1.5 if it["kind"] in ("experience", "consumable") else 0
            score -= 2 if "decor" in tags else 0
        if close == 1:
            score -= {1: 0, 2: 2.5, 3: 6}[it["personal"]] + (2 if it.get("sized") else 0)
            score += 1 if it.get("safe") else 0
        elif close == 4:
            score += {1: 0, 2: 0.8, 3: 1.5}[it["personal"]] + (0.8 if it["kind"] == "experience" else 0)
        elif close == 3:
            score += {1: 0, 2: 0.5, 3: 0.8}[it["personal"]]
        if early_days is not None and early_days <= 7 and CUSTOM.search(it["name"]):
            score -= 3
        if kid and "decor" in tags:
            score -= 2.5
        if serious and it["kind"] == "experience":
            score -= 4
        fit = "in budget" if hi <= bmax else ("free or nearly free" if it["kind"] == "diy" and lo <= 5 else "low end fits")
        score += 0.6 if (hi <= bmax and hi >= max(bmin, bmax * 0.45)) else (0.2 if hi <= bmax else -1.0 * min(1.0, (hi - bmax) / max(bmax, 1)))
        if bmin and hi < bmin * 0.6:
            score -= 1
        scored.append({"item": it, "score": round(score, 2), "matched": matched, "primary": primary, "fit": fit, "want": want_hit})

    for wnt in wants:
        def want_fit(x):
            hw = hits_words(x["item"], wnt["words"])
            obj = norm(wnt["object"])
            key_hit = any((" " in k and k in obj) or k == obj or k + "s" == obj for k in x["item"]["keys"])
            full = len(hw) >= len(set(wnt["words"]))
            return (key_hit or full, len(hw))
        cands = [x for x in scored if want_fit(x)[0] and (x["item"]["kind"] != "diy" or zero_budget)]
        if cands:
            best = max(cands, key=lambda x: (want_fit(x)[1], x["score"]))
            best["want"] = wnt
            best["score"] += 20
            best["matched"].insert(0, {"phrase": wnt["phrase"], "label": "wanted", "w": 20, "strong": True})

    def pick(entry, rank=None, why_prefix=None):
        it = entry["item"]
        ms = sorted(entry["matched"], key=lambda m: (not m["strong"], -m["w"]))
        cl = [m["phrase"] for m in ms][:3] or ([occ_phrase] if occ and occ in it["occasions"] else list(context[:1]))
        return {"rank": rank, "id": it["id"], "name": it["name"], "price": it["price"], "price_band": band(*it["price"]),
                "kind": it["kind"], "effort": it["effort"], "personal": it["personal"], "sized": bool(it.get("sized")),
                "clues": cl, "fit": entry["fit"] if any(m["strong"] for m in entry["matched"]) else (entry["fit"] + ", safe pick"), "score": entry["score"],
                "wanted": bool(entry["want"]), "category": it["category"]}

    regular = [s for s in scored if s["item"]["kind"] != "diy"]
    diy = [s for s in scored if s["item"]["kind"] == "diy"]
    zero_budget = bmax < 10
    def is_safe(x):
        it = x["item"]
        if kid:
            return it["ages"] == "kid"
        if occ and occ in it["occasions"]:
            return True
        if close >= 3 and "sentimental" in it["tags"]:
            return True
        return bool(it.get("safe"))
    pool = [x for x in (diy if zero_budget else regular)
            if x["want"] or any(m["strong"] for m in x["matched"]) or is_safe(x) or zero_budget]
    lineup, cats, used_labels = [], set(), {}

    def adjusted(x):
        if x["want"]:
            return 1000 + x["score"]
        base = x["score"] - sum(m["w"] for m in x["matched"])
        cover = sum(m["w"] * (0.7 ** used_labels.get(m["label"], 0)) for m in x["matched"])
        return base + cover + (0 if any(m["strong"] for m in x["matched"]) else -4)

    while len(lineup) < 5:
        cands = [x for x in pool if x not in lineup and x["item"]["category"] not in cats]
        if not cands:
            break
        best = max(cands, key=adjusted)
        lineup.append(best)
        cats.add(best["item"]["category"])
        strong = [m for m in best["matched"] if m["strong"]] or best["matched"]
        for m in strong:
            used_labels[m["label"]] = used_labels.get(m["label"], 0) + 1 / len(strong)
    custom_want = None
    for wnt in wants:
        if not any(s["want"] is wnt for s in lineup):
            custom_want = {"rank": 1, "id": "wanted", "name": wnt["object"][:1].upper() + wnt["object"][1:], "price": None,
                           "price_band": "check the price", "kind": "thing", "effort": "low", "personal": 2, "sized": False,
                           "clues": [wnt["phrase"]], "fit": "price unknown: check it fits the budget", "score": 99, "wanted": True,
                           "category": "wanted"}
            break
    lineup_picks = [pick(s, i + 1) for i, s in enumerate(lineup)]
    if custom_want:
        lineup_picks = [custom_want] + lineup_picks[:4]
        for i, p in enumerate(lineup_picks):
            p["rank"] = i + 1
    used = {p["id"] for p in lineup_picks}
    rest = [s for s in regular if s["item"]["id"] not in used and s["item"]["category"] not in cats
            and (any(m["strong"] for m in s["matched"]) or (occ and occ in s["item"]["occasions"]))]
    wild = sorted(rest, key=lambda s: (not (occ and occ in s["item"]["occasions"]), not (s["item"]["kind"] == "experience" or s["item"].get("wildcard")),
                                       s["item"]["kind"] != "consumable", -s["score"]))
    if zero_budget:
        wild = sorted([s for s in diy if s["item"]["id"] not in used], key=lambda s: (not any(m["strong"] for m in s["matched"]), -s["score"]))
    wildcard = pick(wild[0]) if wild else None
    if wildcard is None and not zero_budget:
        rest2 = [s for s in regular if s["item"]["id"] not in used and s["item"]["category"] not in cats and is_safe(s)]
        wildcard = pick(max(rest2, key=lambda s: s["score"])) if rest2 else None
    used |= {wildcard["id"]} if wildcard else set()
    diy_pool = [s for s in diy if s["item"]["id"] not in used]
    eff_rank = {"low": 0, "medium": 1, "high": 2}
    diy_best = sorted(diy_pool, key=lambda s: (not any(m["strong"] for m in s["matched"]),
                                               0 if any(m["strong"] for m in s["matched"]) else eff_rank[s["item"]["effort"]],
                                               -(s["score"] - (3 if s["item"]["personal"] == 3 and close == 1 else 0))))
    diy_pick = pick(diy_best[0]) if diy_best else None
    if not lineup_picks:
        raise GiftError("nothing in the catalog fits those clues inside that budget. Try a bigger budget or more clues")

    # case notes, card, before-you-buy
    notes, seen = [], set()
    for c in like_clues:
        if c["label"] not in seen:
            seen.add(c["label"])
            notes.append({"label": c["label"], "phrase": c["phrase"], "field": c["field"]})
    hooks = [n["phrase"] for n in notes[:3]] or context[:1]
    versions = ["sweet", "simple"] if serious else ["sweet", "funny"]
    tone = "Gentle and short. No jokes." if serious else CLOSENESS_TONE[close]
    if occ in ("secret santa", "white elephant"):
        tone += (" Secret santa: leave it unsigned (or sign 'Your Secret Santa') unless your group reveals names." if occ == "secret santa"
                 else " Gift exchange: a funny one-liner on the tag is plenty; it may not even get a card.")
    days = (ev_date - today).days if ev_date else None
    bb = (["Nothing here needs a store: give yourself an evening to make it, and maybe a few dollars for a jar, frame or card."] if zero_budget
          else ["Check current prices before you buy: these are rough bands, not live prices."])
    if days is not None:
        if days <= 2:
            bb.append(f"The {occ or 'day'} is {days} day{'s' if days != 1 else ''} away: shipping likely won't make it. Pick it up in a store, go with an experience, or give a printed IOU.")
        elif days <= 7:
            bb.append(f"It's {days} days away: check the delivery date before you order, or pick it up locally.")
        elif days <= 30:
            bb.append(f"You have {days} days: order within about {days - SHIP_BUFFER_DAYS} days to leave room for shipping.")
        else:
            bb.append(f"It's {days} days away, so shipping isn't a worry yet.")
    elif not zero_budget:
        bb.append("Check shipping time against the date you need it.")
    if today.month in (11, 12) and occ in ("holidays", "secret santa", "white elephant", "hanukkah") and not zero_budget:
        bb.append("December shipping runs slow; leave extra days.")
    if any(CUSTOM.search(p.get("name", "")) and p.get("kind") != "diy" for p in lineup_picks + [wildcard or {}]):
        bb.append("Custom or engraved items take extra days to make: check the turnaround before you order.")
    if any(p.get("sized") for p in lineup_picks + [wildcard or {}]):
        bb.append("A sized item is in the lineup: confirm their size, or get a gift receipt.")
    if any(p.get("id") == "wanted" for p in lineup_picks):
        bb.append("The thing they asked for has no price band here: check it fits the budget.")
    if any("houseplant" in (p.get("id") or "") for p in lineup_picks + [wildcard or {}]) and any("pets" in c["tags"] for c in like_clues):
        bb.append("They have a pet: pick a pet-safe plant.")
    if not zero_budget and any(p.get("fit", "").startswith("low end") for p in lineup_picks + [wildcard or {}]):
        bb.append("Some bands run past the budget: aim for the low end.")
    questions = []
    if who["group"] == "kid" and age_v is None:
        questions.append("How old are they? Age changes the list; adult-only ideas were left out.")
    if b is None:
        questions.append("No budget given: showing ideas up to $50. What's the real number?")
    if not like_clues and not wants:
        questions.append("No clues about them yet: these are safe picks. One thing they like would sharpen the whole list.")
    allowed = sorted({x for p in lineup_picks + [wildcard, diy_pick] if p and p["price"] for x in p["price"]} | {bmin, bmax} |
                     {money(x) for x in re.findall(r"[$£€]\s*(\d[\d,]*)", raw)})

    rel_word = who["phrase"].lower() if who["phrase"] and who["relationship"] not in ("secret santa", "white elephant", "coworker", "gift exchange") else who["relationship"]
    if who["relationship"] in ("coworker",) and occ in ("secret santa", "white elephant"):
        rel_word = f"{occ} coworker"
    label = who["name"] or ((f"the {occ}" if rel_word == "gift exchange" else f"your {rel_word}") if rel_word else "them")
    return {
        "version": 1, "today": today.isoformat(), "input_text": raw, "form": bool(form),
        "who": {**who, "age": age_v, "age_phrase": age_phrase, "label": label},
        "occasion": {"name": occ, "phrase": occ_phrase, "serious": serious, "milestone": milestone},
        "budget": {"min": bmin, "max": bmax, "phrase": bphrase, "assumed": b is None, "currency": cur},
        "date": {"phrase": date_phrase, "date": ev_date.isoformat() if ev_date else None, "days_until": days,
                 "rush": days is not None and days <= 2},
        "clues": [{k: c[k] for k in ("phrase", "field", "tags", "label")} for c in clues],
        "pets": [{"kind": c["label"], "name": c["pet"], "phrase": c["phrase"]} for c in clues if c.get("pet")],
        "context": context, "dislikes": dislikes, "already_has": has, "wants": [{k: w[k] for k in ("phrase", "object")} for w in wants],
        "flags": flags, "kid_skipped": kid_skipped, "case_notes": notes,
        "lineup": lineup_picks, "wildcard": wildcard, "diy": diy_pick,
        "excluded": excluded[:40],
        "card": {"tone": tone, "versions": versions, "hooks": hooks, "max_words": 60, "banned": CLICHES,
                 "name": who["name"], "pronoun": who["pronoun"]},
        "before_you_buy": bb, "questions": questions, "allowed_prices": allowed,
    }


# ---------- calendar (.ics) export: RFC 5545, stdlib only ----------

def _ics_esc(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\n", "\\n")


def _ics_fold(line):
    """Fold lines longer than 75 octets (continuation lines start with one space)."""
    if len(line.encode("utf-8")) <= 75:
        return line
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > (75 if not out else 74):
            out.append(cur)
            cur, size = "", 0
        cur += ch
        size += n
    out.append(cur)
    return "\r\n ".join(out)


def write_ics(path, events, skill, stamp):
    """events: [{summary, start (date or datetime), end?, description?, rrule?}]. stamp: the run's date (DTSTAMP)."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//AbhinavT27//{skill}//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    for ev in events:
        start = ev["start"]
        key = f"{ev['summary']}|{start.isoformat()}|{ev.get('description', '')}"
        lines += ["BEGIN:VEVENT", f"UID:{hashlib.sha1(key.encode('utf-8')).hexdigest()[:20]}@{skill}", f"DTSTAMP:{stamp:%Y%m%d}T000000Z"]
        if isinstance(start, _dt.datetime):
            end = ev.get("end") or start + timedelta(hours=1)
            lines += [f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}"]
        else:
            end = ev.get("end") or start + timedelta(days=1)
            lines += [f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{end:%Y%m%d}"]
        lines.append("SUMMARY:" + _ics_esc(ev["summary"]))
        if ev.get("description"):
            lines.append("DESCRIPTION:" + _ics_esc(ev["description"]))
        if ev.get("rrule"):
            lines.append("RRULE:" + ev["rrule"])
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    Path(path).write_bytes(("\r\n".join(_ics_fold(l) for l in lines) + "\r\n").encode("utf-8"))
    return Path(path)


def write_reminders(d, folder):
    """.gift/reminders.ics: one all-day event on the buy-by date (occasion minus the shipping buffer, never before today)
    and one on the occasion. Summaries name the occasion only: no names, clues or gift ideas, in case the calendar is shared."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    today = date.fromisoformat(d["today"])
    events = []
    if d["date"]["date"]:
        day = date.fromisoformat(d["date"]["date"])
        occ = d["occasion"]["name"] or "gift day"
        buy_by = max(today, day - timedelta(days=SHIP_BUFFER_DAYS))
        if buy_by < day:
            events.append({"summary": f"Buy the {occ} gift (buy-by date)", "start": buy_by,
                           "description": f"Order or pick up the gift today to have it by {day:%a %b} {day.day}. "
                                          "Gift Detective prices are rough bands: check the current price before you buy."})
        events.append({"summary": f"{occ[:1].upper() + occ[1:]}: gift day", "start": day,
                       "description": "The gift and card from your Gift Detective case are due today."})
    return write_ics(folder / "reminders.ics", events, "gift-detective", today)


def digest(d):
    w, o, b = d["who"], d["occasion"], d["budget"]
    head = f"Case: {w['label']}" + (f", {o['name']}" if o["name"] else "") + (f" ({o['milestone']})" if o["milestone"] else "")
    head += (", no-money case ($0)" if b["max"] == 0 else f", budget {'$' + str(b['min']) + '-' if b['min'] else 'up to $'}{b['max']}" + (" (assumed)" if b["assumed"] else ""))
    if d["date"]["days_until"] is not None:
        head += f", {d['date']['days_until']} days out"
    L = [head, f"Closeness {w['closeness']}/4" + (f", pronoun from clues: {w['pronoun']}" if w["pronoun"] else "") + (f", age {w['age']}" if w["age"] else "")]
    if d["case_notes"]:
        L.append("Clues: " + "; ".join(f"\"{n['phrase']}\" -> {n['label']}" for n in d["case_notes"]))
    neg = [c for c in d["clues"] if c["field"] == "dislike"] + d["dislikes"]
    if neg or d["already_has"]:
        L.append("Ruled out: " + "; ".join(sorted({f"\"{x['phrase']}\"" for x in neg + d["already_has"]})))
    flg = [k for k, v in d["flags"].items() if v and k not in ("budget_assumed",)]
    if flg:
        L.append("Flags: " + ", ".join(flg))
    L.append("Lineup:")
    for p in d["lineup"]:
        L.append(f"  {p['rank']}. {p['name']}  {p['price_band']}  [{p['fit']}]  <- " + ", ".join(f"\"{c}\"" for c in p["clues"]))
    if d["wildcard"]:
        p = d["wildcard"]
        L.append(f"Wildcard: {p['name']}  {p['price_band']}  <- " + ", ".join(f"\"{c}\"" for c in p["clues"]))
    if d["diy"]:
        p = d["diy"]
        L.append(f"No-budget: {p['name']}  {p['price_band']}  <- " + ", ".join(f"\"{c}\"" for c in p["clues"]))
    c = d["card"]
    L.append(f"Card: {' + '.join(c['versions'])}; tone: {c['tone']} Hook: " + ", ".join(f"\"{h}\"" for h in c["hooks"]))
    L.append("Before you buy: " + " ".join(d["before_you_buy"]))
    if d["kid_skipped"]:
        L.append("Skipped for a kid: " + ", ".join(d["kid_skipped"]))
    for q in d["questions"]:
        L.append("Ask: " + q)
    return "\n".join(L)


def system_today():
    """The computer's date: only used when neither --today nor --demo gives one."""
    return date.today()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("case", nargs="?", help="a text file with the clues, or - for stdin")
    ap.add_argument("--text", help="the clues as one string instead of a file")
    ap.add_argument("--budget")
    ap.add_argument("--occasion")
    ap.add_argument("--relationship")
    ap.add_argument("--age")
    ap.add_argument("--date", help="when the gift is needed (YYYY-MM-DD, 'Dec 30', 'in 3 days')")
    ap.add_argument("--today", help="pretend today is YYYY-MM-DD (for tests)")
    ap.add_argument("--out", default=".gift/case.json")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.demo or (not a.case and not a.text):
            text = (ROOT / "samples" / "roommate-birthday.txt").read_text(encoding="utf-8")
        elif a.text:
            text = a.text
        elif a.case == "-":
            text = sys.stdin.read()
        else:
            text = Path(a.case).read_text(encoding="utf-8")
        today = date.fromisoformat(a.today) if a.today else (date.fromisoformat(DEMO_TODAY) if (a.demo or (not a.case and not a.text)) else system_today())
        d = investigate(text, a.budget, a.occasion, a.relationship, a.age, a.date, today)
    except FileNotFoundError as e:
        print(f"error: no file at {e.filename}", file=sys.stderr)
        return 2
    except GiftError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    print(digest(d))
    print(f"Saved {out}")
    ics = write_reminders(d, out.parent)
    n = ics.read_bytes().count(b"BEGIN:VEVENT")
    print(f"Export: {ics} ({'buy-by and gift-day reminders' if n == 2 else 'gift-day reminder' if n == 1 else 'no date found, so no reminders yet'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
