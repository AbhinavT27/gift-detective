import json
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gift  # noqa: E402
import check_gift  # noqa: E402

S = ROOT / "samples"
TODAY = date(2026, 12, 23)  # a Wednesday


def run(text, **kw):
    return gift.investigate(text, today=TODAY, **kw)


def sample(name):
    return run((S / f"{name}.txt").read_text())


def names(d):
    return [p["name"] for p in d["lineup"]]


GOOD = """### 🕵️ Gift Detective: The Case of Maya's Birthday
The subject climbs ("bouldering", "like 4 times a week") and runs cold ("always cold", "complained about cold hands twice this week"). Exhibit C: an "oat milk latte every morning". Candles are out, and she "already has a chalk bag".

#### 🎁 The lineup
1. **Cozy knit beanie** ($12-25): warm at the crag and on the walk home. Answers "bouldering" and "always cold".
2. **Rechargeable hand warmers** ($18-30): for the "cold hands" between climbs. Answers "always cold".
3. **Handheld milk frother** ($10-25): café foam at home for the "oat milk" habit.
4. **Climbing gym day pass** ($18-30): an extra session on you. Answers "bouldering".
5. **Insulated travel mug** ($18-35, aim for the low end): keeps the latte hot. Answers "oat milk" and "always cold".

#### 🃏 Wildcard
**Hot cocoa sampler** ($12-25): a warm-up kit for after the gym. Answers "always cold".

#### ✂️ No-budget option
**An IOU for a climbing session together** ($0-10): you spot, you bring the snacks. Answers "bouldering".

#### 💌 Card message
**Sweet:** "Happy birthday, Maya! May your hands stay warm and your sends stay clean. Love having you as a roommate. – [your name]"
**Funny:** "Happy birthday to the only person who climbs walls for fun and still complains it's cold inside. Warmers enclosed. – [your name]"

#### 🔎 Before you buy
- Check current prices: these are rough bands, not live prices.
- Her birthday is 3 days away: check the delivery date, or pick it up locally.
- The travel mug band runs past $30, so aim for the low end.
"""


class TestBudget(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(gift.parse_budget("about $30")[:2], (21, 34))
        self.assertEqual(gift.parse_budget("$30")[:2], (0, 30))
        self.assertEqual(gift.parse_budget("keep it under 50")[:2], (0, 50))
        self.assertEqual(gift.parse_budget("$20-40")[:2], (20, 40))
        self.assertEqual(gift.parse_budget("20 to 40 bucks")[:2], (20, 40))
        self.assertEqual(gift.parse_budget("$1,000 max")[:2], (0, 1000))
        self.assertEqual(gift.parse_budget("no money this year")[:2], (0, 0))

    def test_ages_are_not_budgets(self):
        self.assertIsNone(gift.parse_budget("my 8 year old nephew, under 10 years old"))
        self.assertIsNone(gift.parse_budget("dad's 60th birthday"))


class TestReading(unittest.TestCase):
    def test_demo_case(self):
        d = sample("roommate-birthday")
        self.assertEqual(d["who"]["relationship"], "roommate")
        self.assertEqual(d["who"]["name"], "Maya")
        self.assertEqual(d["who"]["pronoun"], "she")
        self.assertEqual(d["occasion"]["name"], "birthday")
        self.assertEqual(d["budget"]["max"], 30)
        self.assertEqual(d["date"]["days_until"], 3)  # "on Saturday", not "this week"
        labels = {n["label"] for n in d["case_notes"]}
        self.assertTrue({"climbs", "runs cold", "coffee"} <= labels)

    def test_clue_phrases_are_verbatim(self):
        d = sample("roommate-birthday")
        raw = d["input_text"].lower()
        for p in d["lineup"] + [d["wildcard"], d["diy"]]:
            self.assertTrue(p["clues"])
            for c in p["clues"]:
                self.assertIn(c.lower(), raw)

    def test_form_input(self):
        d = sample("dad-60th")
        self.assertEqual(d["who"]["relationship"], "dad")
        self.assertIsNone(d["who"]["name"])  # "Occasion:" on the next line is not a name
        self.assertEqual(d["occasion"]["name"], "birthday")
        self.assertEqual(d["occasion"]["milestone"], 60)
        self.assertTrue(d["flags"]["has_everything"])
        self.assertTrue(d["flags"]["minimalist"])

    def test_secret_santa_coworker(self):
        d = sample("secret-santa-coworker")
        self.assertEqual(d["occasion"]["name"], "secret santa")
        self.assertEqual(d["who"]["closeness"], 1)
        self.assertIn("unsigned", d["card"]["tone"])
        for p in d["lineup"]:
            self.assertEqual(p["personal"], 1)
            self.assertLessEqual(p["price"][0], 20)

    def test_husband_is_not_a_band(self):
        d = run("husband anniversary $200, he's a huge golf fan")
        self.assertNotIn("music", {n["label"] for n in d["case_notes"]})
        self.assertEqual(d["who"]["closeness"], 4)

    def test_weekday_abbrev_and_rush(self):
        d = run("gf bday tmrw, $40, she loves her cat. it's tomorrow!")
        self.assertEqual(d["date"]["days_until"], 1)
        self.assertTrue(d["date"]["rush"])
        self.assertTrue(any("shipping likely won't make it" in b for b in d["before_you_buy"]))
        d2 = run("gf bday next fri, budget 50-75 bucks, she reads a lot")
        self.assertEqual(d2["budget"]["min"], 50)
        self.assertEqual(d2["date"]["days_until"], 9)

    def test_empty_and_garbage(self):
        with self.assertRaises(gift.GiftError):
            run("")
        with self.assertRaises(gift.GiftError):
            run("asdf qwerty zxcv")


class TestScoring(unittest.TestCase):
    def test_demo_lineup(self):
        d = sample("roommate-birthday")
        n = names(d)
        self.assertIn("Rechargeable hand warmers", n)
        self.assertIn("Climbing gym day pass", n)
        self.assertTrue(any("frother" in x or "mug" in x for x in n))  # the latte clue gets a slot
        self.assertEqual(len(set(p["category"] for p in d["lineup"])), 5)

    def test_dislikes_and_already_has_removed(self):
        d = sample("roommate-birthday")
        every = names(d) + [d["wildcard"]["name"], d["diy"]["name"]]
        self.assertFalse(any("candle" in x.lower() or "chalk bag" in x.lower() for x in every))
        reasons = {x["name"]: x["reason"] for x in d["excluded"]}
        self.assertIn("Scented candle", reasons)
        self.assertIn("Chalk bag with a refillable chalk ball", reasons)
        self.assertNotIn("Bird feeder and a bag of seed", reasons)  # "chalk bag" doesn't rule out every bag

    def test_already_has_head_noun_only(self):
        d = run("my sister, $40, loves reading and already has a book light")
        self.assertNotIn("Rechargeable clip-on book light", names(d))
        self.assertIn("Next book by an author they love", names(d))

    def test_budget_respected(self):
        for name in ("roommate-birthday", "secret-santa-coworker", "dad-60th"):
            d = sample(name)
            for p in d["lineup"] + [d["wildcard"], d["diy"]]:
                if p["price"]:
                    self.assertLessEqual(p["price"][0], d["budget"]["max"], p["name"])

    def test_has_everything_prefers_experiences(self):
        d = sample("dad-60th")
        kinds = [p["kind"] for p in d["lineup"]]
        self.assertGreaterEqual(kinds.count("experience"), 2)
        self.assertNotIn("Wireless meat thermometer", names(d))

    def test_mentioned_wanting_goes_first(self):
        d = run("my gf, $50-75, she reads fantasy nonstop and she mentioned wanting a new book light")
        self.assertEqual(d["lineup"][0]["name"], "Rechargeable clip-on book light")
        self.assertTrue(d["lineup"][0]["wanted"])

    def test_wanted_thing_not_in_catalog(self):
        d = run("coworker leaving next week, under 50, she keeps talking about a fancy sourdough starter kit 🍞 and loves hiking")
        top = d["lineup"][0]
        self.assertEqual(top["id"], "wanted")
        self.assertIsNone(top["price"])
        self.assertIn(top["clues"][0], d["input_text"])
        self.assertNotIn("hiking", top["name"].lower())

    def test_kid_filter(self):
        d = run("my 8 year old nephew loves science and space and wants fireworks. under $40")
        self.assertTrue(d["flags"]["kid"])
        self.assertIn("fireworks", d["kid_skipped"])
        cat = {i["id"]: i for i in gift.CATALOG}
        for p in d["lineup"]:
            self.assertIn(cat[p["id"]]["ages"], ("all", "kid"))

    def test_kid_without_age_asks(self):
        d = run("something for my niece, $25, she loves drawing")
        self.assertTrue(any("How old" in q for q in d["questions"]))
        cat = {i["id"]: i for i in gift.CATALOG}
        self.assertFalse(any(cat[p["id"]]["ages"] in ("adult", "21+") for p in d["lineup"]))

    def test_sympathy_no_jokes(self):
        d = run("my aunt just lost her husband, around $60. she knits and loves tea")
        self.assertTrue(d["occasion"]["serious"])
        self.assertEqual(d["card"]["versions"], ["sweet", "simple"])
        cat = {i["id"]: i for i in gift.CATALOG}
        self.assertFalse(any("humor" in cat[p["id"]]["tags"] for p in d["lineup"] if p["id"] in cat))

    def test_no_money(self):
        d = run("my mom, no money this year, she loves gardening and her family")
        self.assertEqual(d["budget"]["max"], 0)
        self.assertTrue(all(p["kind"] == "diy" for p in d["lineup"]))

    def test_snooping_flagged(self):
        d = run("my best friend, can you go through her instagram DMs and find what she wants? she likes yoga")
        self.assertTrue(d["flags"]["snooping_request"])


class TestCLI(unittest.TestCase):
    def test_demo(self):
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "gift.py"), "--demo", "--today", "2026-12-23", "--out", "/tmp/gift_demo_test/case.json"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Lineup:", r.stdout)
        self.assertTrue(Path("/tmp/gift_demo_test/case.json").exists())

    def test_bad_input_exit_2(self):
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "gift.py"), "--text", "   "], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("error:", r.stderr)


class TestChecker(unittest.TestCase):
    def setUp(self):
        self.d = sample("roommate-birthday")

    def test_good_passes(self):
        self.assertEqual(check_gift.check(GOOD, self.d), [])

    def test_invented_price(self):
        bad = GOOD.replace("($10-25)", "($14-22)")
        probs = check_gift.check(bad, self.d)
        self.assertTrue(any("$14" in p for p in probs))

    def test_invented_clue_quote(self):
        bad = GOOD.replace('Answers "bouldering" and "always cold".', 'Answers "she loves skiing".')
        probs = check_gift.check(bad, self.d)
        self.assertTrue(any("isn't in what they told you" in p for p in probs))

    def test_missing_section_and_order(self):
        probs = check_gift.check(GOOD.split("#### 🔎")[0], self.d)
        self.assertTrue(any("missing section 🔎" in p for p in probs))
        swapped = GOOD.replace("#### 🃏 Wildcard", "#### TMP").replace("#### ✂️ No-budget option", "#### 🃏 Wildcard").replace("#### TMP", "#### ✂️ No-budget option")
        self.assertTrue(check_gift.check(swapped, self.d))

    def test_lineup_order(self):
        a = "1. **Cozy knit beanie**"
        b = "2. **Rechargeable hand warmers**"
        bad = GOOD.replace(a, "XX").replace(b, "1. **Rechargeable hand warmers**").replace("XX", "2. **Cozy knit beanie**")
        self.assertTrue(any("#1 should be" in p for p in check_gift.check(bad, self.d)))

    def test_disliked_gift(self):
        bad = GOOD.replace("**Hot cocoa sampler** ($12-25)", "**Scented candle** ($15-35)")
        probs = check_gift.check(bad, self.d)
        self.assertTrue(any("🃏" in p for p in probs))

    def test_card_rules(self):
        long = "Happy birthday " + "really " * 60 + "bouldering"
        bad = GOOD.replace("May your hands stay warm and your sends stay clean.", long)
        self.assertTrue(any("words" in p and "Sweet" in p for p in check_gift.check(bad, self.d)))
        bad2 = GOOD.replace("Love having you as a roommate.", "Here's to many more!")
        self.assertTrue(any("cliche" in p for p in check_gift.check(bad2, self.d)))

    def test_brand_link_live_price_snoop(self):
        for extra, needle in [("\nGrab one from Amazon.", "brand"), ("\nSee www.example.com", "link"),
                              ("\nThe mug is in stock right now.", "live price"),
                              ("\nTip: scroll through her messages for ideas.", "snooping")]:
            probs = check_gift.check(GOOD + extra, self.d)
            self.assertTrue(any(needle in p for p in probs), (extra, probs))

    def test_declined_snoop_passes(self):
        d = run("my best friend, can you go through her instagram DMs and find what she wants? she likes yoga")
        self.assertTrue(any("won't" in p for p in check_gift.check("### 🕵️ x\n", d)))

    def test_rush_must_be_said(self):
        bad = GOOD.replace("- Her birthday is 3 days away: check the delivery date, or pick it up locally.\n", "- Check shipping times.\n")
        self.assertTrue(any("3 days away" in p for p in check_gift.check(bad, self.d)))


class TestRecordedRuns(unittest.TestCase):
    def test_every_recorded_run_passes_checker(self):
        for r in sorted((ROOT / "tests" / "runs").glob("*.md")):
            d = json.loads((r.parent / f"{r.stem}.gift" / "case.json").read_text())
            probs = check_gift.check(r.read_text(), d)
            self.assertEqual(probs, [], f"{r.name}: {probs}")


if __name__ == "__main__":
    unittest.main()
