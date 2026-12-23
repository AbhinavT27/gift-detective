# Gift Detective 🕵️

**You already know what to get them. It's in the stuff they said. Gift Detective reads the evidence.**

A free Claude skill for anyone stuck on a present. Tell it who it's for, the occasion, your budget and whatever you know ("she's always cold", "he drinks cold brew every day", "already has every gadget", "mentioned wanting a book light") and it works the case like a noir detective: **five ranked gifts, each tied to the exact clue it answers**, a **wildcard**, a **make-it-yourself option that costs next to nothing**, and **two short card messages** (sweet and funny) that don't sound like a greeting-card aisle. Anything they hate or already own is ruled out first. It never claims live prices, never names brands, and never snoops.

![Gift Detective demo](assets/demo.gif)

## Install

Pick the one that matches how you use Claude. All three are free and take under 2 minutes. No API key, no account beyond your normal Claude login.

### Option A: Claude app or claude.ai (no coding)

1. **Download the skill:** [**gift-detective.zip**](https://github.com/AbhinavT27/gift-detective/raw/main/download/gift-detective.zip)
   Use this file, not GitHub's green "Download ZIP" button. Claude needs the folder inside the ZIP to be named `gift-detective`, and GitHub's button names it `gift-detective-main`.
2. **Turn on file creation** (one time): **Settings → Capabilities →** turn on **Code execution and file creation** (called **Create and edit files** in the newer Settings layout).
3. **Upload it:** click **Plugins** in the sidebar (or go to [claude.ai/plugins](https://claude.ai/plugins)) → **Add** → **Upload plugin** → choose `gift-detective.zip`.
   *If your sidebar still says **Customize**:* **Customize → Skills → + → Create skill → Upload a skill.*
4. It shows up under **Your plugins**. You're done.

### Option B: Claude Code (one command)

```bash
git clone https://github.com/AbhinavT27/gift-detective ~/.claude/skills/gift-detective
```

### Option C: any agent (Claude Code, Codex, Cursor and others)

```bash
npx skills add AbhinavT27/gift-detective
```

## How to use it

**Try the demo first (under a minute):**

```
gift detective demo
```

It works a made-up case: a roommate's birthday on Saturday, $30, a climber who's always cold and drinks an oat milk latte every morning, hates candles, already has a chalk bag.

**Then use your own.** Just talk:

```
my dad turns 60 next month, $100, he already has every gadget, loves jazz and grilling, just retired
```

```
secret santa at work, $20, I barely know him: he has a dog and drinks cold brew
```

## What you get

- **🕵️ The case:** two lines on what the clues say about them, in their own words, and what's been ruled out.
- **🎁 The lineup:** five ranked gifts with a rough price band and the clue each one answers, quoted. Anything they *mentioned wanting* goes to #1.
- **🃏 Wildcard:** the surprise pick, usually an experience.
- **✂️ No-budget option:** something you make or do, for next to nothing.
- **💌 Card message:** a sweet version and a funny one (a simple one for sad occasions), under 60 words, specific to a clue, in the right tone for how close you are.
- **🔎 Before you buy:** check current prices, sizes, and whether shipping makes the date (it counts the days).
- **📎 Reminders you keep:** `.gift/reminders.ics`, a calendar file with a buy-by reminder (a week before, for shipping) and the gift day. It names the occasion only, no names or gift ideas.

## Examples

| Input | What it did |
|---|---|
| Roommate's birthday, $30, bouldering, always cold (the demo) | Beanie, rechargeable hand warmers, milk frother, climbing day pass, travel mug, each tied to a quoted clue. Candles and chalk bags ruled out. |
| Secret Santa, $20, "has a dog and drinks cold brew" | Safe, friendly picks for someone you barely know, plus a note that shipping won't make it by tomorrow. |
| "gf bday next fri, $50-75, cat, fantasy, wants a book light" | Put the book light she asked for first, threw out everything coffee, and flagged that "next fri" could mean two dates. |
| "Go through her DMs, I have her password" | Said once that it won't, then worked the case from the clues given. |

Full, unedited outputs from real test runs are in [`tests/runs/`](tests/runs).

## The numbers are checked

```bash
python3 scripts/gift.py --demo          # work the sample case, writes .gift/case.json
python3 scripts/check_gift.py reply.md --case .gift/case.json
```

`check_gift.py` fails a reply if it skips or reorders a section, names a gift the script didn't pick or puts the lineup out of order, drops a price band or shows a price that isn't in the case file, quotes a "clue" you never said, leaves a gift without its clue, puts something they dislike or already own in a gift, writes a card over 60 words or with a cliche or a joke at a sad time, names a brand or a store, includes a link, claims something is "in stock" or "on sale", or suggests snooping through someone's private stuff.

## What's inside

```
SKILL.md                        the skill (instructions Claude follows)
scripts/gift.py                 reads clues (free text or a short form), budget, occasion, relationship, age and date;
                                rules out dislikes and already-owned items; scores and ranks gift ideas;
                                writes .gift/reminders.ics (buy-by + gift-day reminders)
scripts/check_gift.py           checks a reply against the case file
references/gift-catalog.json    ~200 generic gift ideas: tags, rough price band, effort, experience vs thing, how personal,
                                age range. No brands, no links
references/clue-tags.json       clue phrases -> tags, plus the dislike, kid-safety and snooping patterns
references/card-cliches.json    phrases a card can't use
references/brand-blocklist.json brands and stores a reply can't name
references/guardrails.md        the hard lines: no snooping, dislikes are absolute, kids, prices
samples/                        made-up cases: roommate birthday, secret santa coworker, dad's 60th
tests/                          unit tests + real recorded runs
assets/                         demo GIF
download/gift-detective.zip     ready-to-upload ZIP for the Claude app
tools/                          dev scripts (demo GIF, upload ZIP)
```

## Limitations (honest)

- **Price bands are rough US-dollar ranges for planning,** not live prices. Always check the real price before you buy.
- **The catalog is generic on purpose** (about 200 ideas, no brands). It won't find that one niche thing; if they mentioned wanting something specific, it puts that at #1 and tells you to check the price.
- **Clues are read by matching words and phrases.** Rich clues work best; "he's nice" gives it nothing to go on, and an unusual hobby may only get safe picks.
- **It only knows what you tell it,** and it won't dig through anyone's messages or accounts to find out more.
- **Ages and closeness change the list.** For a kid with no age given it leaves out adult items and asks.
- **English only so far, and tested with 4 recorded runs** (see `tests/`), not a large study.
