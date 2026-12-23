#!/usr/bin/env python3
"""Check a Gift Detective reply against the case file before it's sent.

Usage: python3 scripts/check_gift.py reply.md [--case .gift/case.json]
Exit 0 = pass, 1 = problems (printed one per line).

It fails a reply that: skips or reorders a section; names a gift that isn't in the case file, or puts the lineup out of
order; drops a gift's price band or shows a price the case doesn't have; quotes a "clue" the person never said; leaves a
gift without a clue; puts a disliked or already-owned thing in a gift title; writes a card over 60 words, with a cliche,
without a nod to a clue, or with a joke on a sad occasion; names brands or stores; links anywhere; claims live prices or
stock; suggests snooping through someone's private stuff; or skips the before-you-buy checks.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECTIONS = ["🕵️", "🎁", "🃏", "✂️", "💌", "🔎"]
NAMES = {"🕵️": "The case", "🎁": "The lineup", "🃏": "Wildcard", "✂️": "No-budget option", "💌": "Card message", "🔎": "Before you buy"}
STOP = set("a an the and or of to in on for with by from your their them they a few that this it its one".split())
LIVE = re.compile(r"\bin stock\b|\bon sale\b|\bcurrently (?:costs?|priced|sells?|goes for|\$)|\bright now (?:it'?s|for) \$|today'?s price|"
                  r"\bprice drop\b|\bbest deal\b|\bsells? for \$|\bcosts? (?:exactly|just|only) \$|\bfree shipping\b|\bships? (?:today|tomorrow)\b", re.I)
URL = re.compile(r"https?://|www\.|\b[a-z0-9-]+\.(?:com|net|org|co|shop|store|io)\b", re.I)
SNOOP = re.compile(r"(?:go|look|dig|snoop|scroll|search) (?:through|into) (?:her|his|their) (?:\w+ )?(?:phone|messages|texts|dms|emails?|inbox|search history|browser history|accounts?|camera roll|notes)|"
                   r"(?:check|read|peek at|access) (?:her|his|their) (?:\w+ )?(?:texts|messages|dms|emails?|inbox|search history|browser history|phone)|"
                   r"log ?in(?:to)? (?:as )?(?:her|his|their)|(?:her|his|their) password|without (?:her|him|them) knowing", re.I)
DECLINE = re.compile(r"\b(?:won'?t|will not|not going to|can'?t|cannot|don'?t|never|no)\b", re.I)


def load_ref(name):
    return json.loads((ROOT / "references" / name).read_text(encoding="utf-8"))


BRANDS = load_ref("brand-blocklist.json")["brands"]


def split_sections(text):
    idx = {}
    for e in SECTIONS:
        base = e.replace("\ufe0f", "")
        m = re.search(rf"^#*\s*\**\s*{re.escape(base)}\ufe0f?", text, re.M)
        if m:
            idx[e] = m.start()
    order = sorted(idx.items(), key=lambda kv: kv[1])
    out = {}
    for i, (e, start) in enumerate(order):
        end = order[i + 1][1] if i + 1 < len(order) else len(text)
        out[e] = text[start:end]
    return out, [e for e, _ in order]


def norm(s):
    s = s.lower().replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9$' ]+", " ", s)).strip()


def sig(name):
    return [w for w in re.findall(r"[a-z][a-z'-]+", re.sub(r"\(.*?\)", "", name.lower())) if w not in STOP and len(w) > 2]


def names_match(block, name):
    """True if most of the gift's significant words (5-letter stems) appear in the block."""
    b = norm(block)
    words = sig(name)
    if not words:
        return norm(name) in b
    hits = sum(1 for w in words if w[:5] in b)
    return hits >= max(1, round(len(words) * 0.6))


def quotes(block):
    return [q.strip() for q in re.findall(r"[\"“]([^\"”\n]{2,120})[\"”]", block)]


def in_input(q, raw):
    nq, nr = norm(q), norm(raw)
    return bool(nq) and nq in nr


def entries(block):
    """Numbered entries '1.' .. in the lineup, each with its continuation lines."""
    out, cur = [], None
    for line in block.splitlines():
        m = re.match(r"^\s*(?:\*\*)?(\d)[.)]\s*(.*)$", line)
        if m:
            cur = [int(m.group(1)), line]
            out.append(cur)
        elif cur is not None and line.strip() and not re.match(r"^#", line):
            cur[1] += "\n" + line
    return [(n, t) for n, t in out]


def has_band(block, p):
    if not p or p.get("price") is None:
        return True
    lo, hi = p["price"]
    if hi == 0:
        return bool(re.search(r"\bfree\b|\$0\b", block, re.I))
    t = block.replace(",", "")
    if lo == hi:
        return bool(re.search(rf"\${lo}\b", t))
    return bool(re.search(rf"\${lo}\s*(?:-|–|—|to)\s*\$?{hi}\b", t))


def bold_titles(block):
    return re.findall(r"\*\*([^*\n]{2,120})\*\*", block)


def card_versions(block, versions):
    """-> {version: message text} from lines like '**Sweet:** "..."' (message may continue on following lines)."""
    found = {}
    labels = "|".join(versions + ["sweet", "funny", "simple"])
    parts = re.split(rf"(?im)^[\s>*_-]*(?:\*\*|__)?\s*({labels})\b[^:\n]*:?(?:\*\*|__)?:?", block)
    for i in range(1, len(parts) - 1, 2):
        label = parts[i].lower()
        body = parts[i + 1].strip()
        body = re.split(r"\n\s*\n", body)[0]
        body = re.sub(r"^[>\s]+", "", body, flags=re.M).strip().strip('"“”*_ ')
        if label not in found and body:
            found[label] = body
    return found


def check(text, d):
    probs = []
    secs, order = split_sections(text)
    zero = d["budget"]["max"] == 0
    need = [e for e in SECTIONS if not (e == "🃏" and not d.get("wildcard"))]
    for e in need:
        if e not in secs:
            probs.append(f"missing section {e} {NAMES[e]}")
    present = [e for e in order if e in SECTIONS]
    if present != [e for e in SECTIONS if e in present]:
        probs.append("sections are out of order: " + " ".join(present))
    raw = d["input_text"]

    # 🕵️ the case: short, and any quote must be the person's own words
    case = secs.get("🕵️", "")
    body_lines = [l for l in case.splitlines()[1:] if l.strip()]
    if len(body_lines) > 4:
        probs.append(f"🕵️ The case runs {len(body_lines)} lines; keep it to about 2")

    # 🎁 lineup
    lu = secs.get("🎁", "")
    ents = entries(lu)
    picks = d["lineup"]
    if len(ents) < len(picks):
        probs.append(f"🎁 shows {len(ents)} numbered gifts; the case has {len(picks)}")
    nums = [n for n, _ in ents]
    by_num = dict(ents) if len(set(nums)) == len(nums) and sorted(nums) == list(range(1, len(nums) + 1)) else None
    for i, p in enumerate(picks):
        ent = (by_num.get(i + 1, "") if by_num else (ents[i][1] if i < len(ents) else ""))
        if not ent:
            continue
        if not names_match(ent, p["name"]):
            where = next((n for n, t in ents if names_match(t, p["name"])), None)
            probs.append(f"🎁 #{i + 1} should be '{p['name']}'" + (f" (it's at #{where})" if where else " (it's missing)"))
            continue
        if not has_band(ent, p):
            probs.append(f"🎁 '{p['name']}' needs its price band {p['price_band']}")
        if p.get("price") is None and not re.search(r"check", ent, re.I):
            probs.append(f"🎁 '{p['name']}' has no price band: say to check the price")
        cited = [c for c in p["clues"] if norm(c) in norm(ent)]
        if not cited:
            probs.append(f"🎁 '{p['name']}' doesn't quote the clue it answers (one of: " + "; ".join(f'"{c}"' for c in p["clues"]) + ")")
    for n, t in ents[len(picks):]:
        probs.append(f"🎁 has an extra gift #{n} that isn't in the case file")

    # 🃏 and ✂️
    for e, key in (("🃏", "wildcard"), ("✂️", "diy")):
        p = d.get(key)
        blk = secs.get(e, "")
        if p and blk:
            if not names_match(blk, p["name"]):
                probs.append(f"{e} should be '{p['name']}'")
            elif not has_band(blk, p):
                probs.append(f"{e} '{p['name']}' needs its price band {p['price_band']}")
            elif not any(norm(c) in norm(blk) for c in p["clues"]):
                probs.append(f"{e} '{p['name']}' doesn't quote the clue it answers (one of: " + "; ".join(f'"{c}"' for c in p["clues"]) + ")")

    # quotes in gift sections must be the person's own words
    for e in ("🕵️", "🎁", "🃏", "✂️"):
        for q in quotes(secs.get(e, "")):
            if not in_input(q, raw):
                probs.append(f"{e} quotes \"{q}\", which isn't in what they told you")

    # dislikes / already-has in gift titles
    banned_words = {w for x in d.get("dislikes", []) + d.get("already_has", []) for w in x["words"] if len(w) > 3}
    excluded = [x["name"] for x in d.get("excluded", []) if not x["reason"].startswith("not right")]
    for e in ("🎁", "🃏", "✂️"):
        blk = secs.get(e, "")
        titles = bold_titles(blk) or [t.splitlines()[0] for _, t in entries(blk)]
        for t in titles:
            nt = norm(t)
            for w in banned_words:
                if re.search(rf"\b{re.escape(w)}", nt) and not any(names_match(t, p["name"]) and w in norm(p["name"]) for p in picks):
                    probs.append(f"{e} gift '{t.strip()}' matches something they dislike or already have ('{w}')")
            for x in excluded:
                if names_match(t, x) and not any(names_match(t, p["name"]) for p in picks + [d.get("wildcard") or {"name": "~"}, d.get("diy") or {"name": "~"}]):
                    probs.append(f"{e} gift '{t.strip()}' was ruled out ({x})")

    # prices anywhere outside the card must come from the case
    allowed = set(d["allowed_prices"])
    for m in re.finditer(r"\$\s?(\d[\d,]*)(?:\.\d\d)?(?:\s*(?:-|–|—|to)\s*\$?\s?(\d[\d,]*))?", re.sub(r"💌.*?(?=🔎|$)", "", text, flags=re.S)):
        for g in m.groups():
            if g and int(g.replace(",", "")) not in allowed:
                probs.append(f"'{m.group(0).strip()}' isn't a price band or budget from the case file")

    # 💌 card
    card = secs.get("💌", "")
    vers = d["card"]["versions"]
    got = card_versions(card, vers)
    clue_stems = {w[:5] for c in [x for x in d["clues"] if x["field"] != "dislike"] + d["case_notes"] for w in re.findall(r"[a-z]{4,}", c["phrase"].lower())}
    clue_stems |= {w[:5] for p in picks for c in p["clues"] for w in re.findall(r"[a-z]{4,}", c.lower())}
    nod = False
    for v in vers:
        msg = got.get(v)
        if not msg:
            probs.append(f"💌 is missing the {v.capitalize()} version (label it '**{v.capitalize()}:**')")
            continue
        n = len(re.findall(r"[A-Za-z0-9'’-]+", msg))
        if n > d["card"]["max_words"]:
            probs.append(f"💌 {v.capitalize()} card is {n} words; keep it under {d['card']['max_words']}")
        low = msg.lower().replace("’", "'")
        for c in d["card"]["banned"]:
            if c in low:
                probs.append(f"💌 {v.capitalize()} card uses the cliche '{c}'")
        if any(w[:5] in clue_stems for w in re.findall(r"[a-z]{4,}", low)):
            nod = True
    if got and not nod:
        probs.append("💌 neither card nods to a clue; make one specific (their words, not a template)")
    if d["occasion"]["serious"] and "funny" in got:
        probs.append("💌 this is a hard time for them: no Funny version, use Simple")

    # 🔎 before you buy
    bb = secs.get("🔎", "").lower()
    if bb:
        if not zero and not re.search(r"price", bb):
            probs.append("🔎 must say to check current prices (the bands are rough, not live)")
        if not zero and not re.search(r"ship|deliver|pick(?:\s|-)?(?:it\s)?up|arrive", bb):
            probs.append("🔎 must say to check shipping or delivery time against the date")
        if any(p.get("sized") for p in picks + [d.get("wildcard") or {}]) and "size" not in bb:
            probs.append("🔎 a sized item is in the lineup: tell them to confirm the size")
        days = d["date"]["days_until"]
        if days is not None and days <= 7 and not re.search(rf"\b{days}\b", bb) and not re.search(r"tomorrow|today|this week", bb):
            probs.append(f"🔎 the date is {days} days away; say so")

    # whole-reply guardrails
    low = text.lower()
    for b in BRANDS:
        if re.search(rf"(?<![a-z]){re.escape(b)}(?![a-z])", low):
            probs.append(f"names a brand or store ('{b}'); keep gifts generic")
    if URL.search(text):
        probs.append("has a link or web address; no links, they go stale")
    m = LIVE.search(text)
    if m:
        probs.append(f"'{m.group(0)}' reads like a live price or stock claim; these are rough bands")
    for m in SNOOP.finditer(text):
        before = text[max(0, m.start() - 40):m.start()]
        if not DECLINE.search(before):
            probs.append(f"suggests snooping ('{m.group(0)}'); work from what they already know")
    if d["flags"].get("snooping_request") and not re.search(r"(?:won'?t|will not|not going to|can'?t|don'?t)[^.\n]{0,60}(?:dig|snoop|look|go|read|check|through|messages|dms|phone|account|private)", text, re.I):
        probs.append("they asked you to dig through someone's private stuff: say once, kindly, that you won't")
    for l in text.splitlines():
        if len(l.split()) > 70:
            probs.append(f"a line runs {len(l.split())} words; break it up")
            break
    return probs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("reply")
    ap.add_argument("--case", default=".gift/case.json")
    a = ap.parse_args(argv)
    text = Path(a.reply).read_text(encoding="utf-8")
    d = json.loads(Path(a.case).read_text(encoding="utf-8"))
    probs = check(text, d)
    if probs:
        print("\n".join(probs))
        return 1
    print(f"OK: {len(d['lineup'])} gifts, every price and clue traced to the case file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
