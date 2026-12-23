#!/usr/bin/env python3
"""Build assets/demo.gif from the real demo run (samples/roommate-birthday.txt -> tests/runs/demo.md). Needs Pillow.

Frame 1 is the clues as the person typed them, then the case, the lineup, the wildcard + free option, and the card,
each cut straight from tests/runs/demo.md (nothing retyped).
"""
import re
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, PAD = 900, 560, 26
BG, INK, HEAD, ACC, MUTED = (250, 247, 240), (32, 30, 28), (58, 44, 36), (150, 92, 40), (118, 112, 104)
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
f, fb, fh, fs, fq = (ImageFont.truetype(SANS, 17), ImageFont.truetype(BOLD, 17), ImageFont.truetype(BOLD, 24),
                     ImageFont.truetype(SANS, 14), ImageFont.truetype(SERIF, 18))
PILL = "Gift Detective  |  clues in, gifts that fit out"
FOOT = "Made-up sample data. Real run of the skill."


def clean(s):
    s = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u2702]", "", s)
    return s.replace("**", "").replace("*", "").replace("`", "").replace("#", "").strip()


def base(title):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([PAD - 8, 8, W - PAD + 8, 46], radius=18, fill=HEAD)
    d.text((PAD + 8, 16), PILL, font=fb, fill=(255, 255, 255))
    if title:
        d.text((PAD, 62), title, font=fh, fill=ACC)
    return im, d


def text_frame(title, lines, wrap=82):
    im, d = base(title)
    y = 104
    for color, font, text in lines:
        for part in textwrap.wrap(clean(text), wrap) or [""]:
            if y > H - 52:
                break
            d.text((PAD, y), part, font=font, fill=color)
            y += 23
        y += 6
    d.text((PAD, H - 30), FOOT, font=fs, fill=MUTED)
    return im


def section(run, emoji):
    m = re.search(rf"^#+\s*{re.escape(emoji)}\uFE0F?.*?$(.*?)(?=^#+\s|\Z)", run, re.S | re.M)
    return m.group(1).strip() if m else ""


def main():
    run = (ROOT / "tests" / "runs" / "demo.md").read_text(encoding="utf-8")
    clues = (ROOT / "samples" / "roommate-birthday.txt").read_text(encoding="utf-8").strip()
    frames, dur = [], []
    frames.append(text_frame("The client walks in...", [(INK, fq, clues)], wrap=74)); dur.append(5200)
    title = next((l for l in run.splitlines() if "🕵" in l), "The case")
    case = run.split(title, 1)[1].split("####", 1)[0].strip()
    frames.append(text_frame(clean(title)[:60], [(INK, f, l) for l in case.splitlines() if l.strip()])); dur.append(5200)
    lineup = [l for l in section(run, "🎁").splitlines() if re.match(r"^\s*\d[.)]", l)]
    frames.append(text_frame("The lineup", [(ACC if i == 0 else INK, fb if i == 0 else f, l) for i, l in enumerate(lineup)])); dur.append(8000)
    wild, diy = section(run, "🃏"), section(run, "✂️")
    frames.append(text_frame("Wildcard + no-budget option", [(INK, f, wild), (MUTED, fs, ""), (INK, f, diy)])); dur.append(5600)
    card = [l for l in section(run, "💌").splitlines() if l.strip()]
    frames.append(text_frame("The card", [(INK, fq if i else fq, l) for i, l in enumerate(card)] +
                             [(MUTED, fs, "Prices are rough bands: it tells you to check current prices and shipping.")], wrap=74)); dur.append(6500)
    out = ROOT / "assets" / "demo.gif"
    out.parent.mkdir(exist_ok=True)
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=dur, loop=0, optimize=True)
    frames[2].save(ROOT / "assets" / "demo-lineup-frame.png")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
