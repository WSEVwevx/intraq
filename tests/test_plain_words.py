"""What the page may not say (23 Dec 2026). A level's effect on price is a model, and the record has not shown one yet, so
no text says a level holds, slows or pulls price. Also: the one place that said more than the numbers do."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
LIB = (ROOT / "dashboard" / "assets" / "library.js").read_text(encoding="utf-8")
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
PY = "\n".join(p.read_text(encoding="utf-8") for p in [ROOT / "gexsys" / "bias.py", *(ROOT / "briefings").glob("*.py")])


class Claims(unittest.TestCase):
    def test_no_text_says_what_a_level_does_to_price(self):
        for claim in (r"acts? (?:like|as) (?:a )?(?:magnet|support|resistance)", r"often (?:a magnet|resistance|support)",
                      r"rallies tend to", r"tends? to (?:slow|stall|calm|dampen|amplify|pin)", r"moves get calmer",
                      r"hedging (?:dampens|amplifies|slows|adds to)", r"(?:resistance|support) tendency",
                      r"dealers are (?:buying|selling)\b"):
            for name, text in (("app.js", JS), ("library.js", LIB), ("index.html", HTML), ("python", PY)):
                hit = re.search(claim, text, re.I)
                self.assertIsNone(hit, f"{name}: {hit and text[max(0, hit.start() - 60):hit.end() + 40]!r}")

    def test_the_bias_page_leads_with_the_type_of_day_and_its_record(self):
        body = JS.split("function renderBias(w){", 1)[1].split("function drawReplay", 1)[0]
        self.assertIn('<div class="regime"><span style="color:${clear ? side : near ? regInk(reg) : "var(--ink3)"}">${esc(dayWord)}</span></div>', body)
        self.assertIn("No proven record yet.", body)
        self.assertIn("biasRecord()", body)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ExpectedMoveWindow(unittest.TestCase):
    """Overnight the ES expected move counts only from the time of its quotes to the next close, while NQ's covers the whole
    day. The tile showed both as one thing."""
    def run_js(self, em):
        src = "const emWindow = " + JS.split("const emWindow = ", 1)[1].split("\nconst bandNote", 1)[0]
        return subprocess.run(["node", "-e", f"{src}\nconsole.log(emWindow({json.dumps(em)}))"], capture_output=True,
                              encoding="utf-8", check=True).stdout.strip()

    def test_in_the_session_the_move_names_the_session_it_is_priced_from(self):
        em = {"daily_method": "forward variance between session expirations", "daily_iv_expiry": "2026-12-24"}
        self.assertEqual(self.run_js(em), "priced from Thu's session")
        self.assertEqual(self.run_js(dict(em, daily_method="forward variance between session expirations, per session over 2 sessions",
                                          daily_iv_expiry="2026-12-28")), "priced from Mon's session")
        self.assertEqual(self.run_js({"daily_method": em["daily_method"]}), "")

    def test_a_part_of_the_day_says_from_when(self):
        m = "variance to the next close"
        self.assertEqual(self.run_js({"daily_method": m, "variance_from": "2026-12-23T06:19:00Z"}), "counts only from 1:19 AM")
        self.assertEqual(self.run_js({"daily_method": m, "variance_from": "2026-12-22T21:00:00Z"}), "")       # from the close: whole
        self.assertEqual(self.run_js({"daily_method": "ATM straddle", "variance_from": "2026-12-23T06:19:00Z"}), "")
        self.assertEqual(self.run_js({"daily_method": m}), "")
        self.assertEqual(self.run_js(None), "")


class QuantSessionMove(unittest.TestCase):
    def test_the_move_names_the_price_it_counts_from(self):
        self.assertIn('pts from ${num(mF.p(mv.ref), 0)} vs ±${num(mF.d(mv.em), 0)}`', JS)                    # futures points, as on the Cockpit
        self.assertIn('${esc(Q.index)} pts from ${num(mv.ref, 0)} vs ±${num(mv.em, 0)}`', JS)               # without that day's ratio: named index points
        self.assertIn('${mv.record === "one move" ? ", as on the Cockpit" : ` in the', JS)


class DataHealthFolds(unittest.TestCase):
    def test_only_what_is_well_is_folded(self):
        self.assertEqual(JS.count("return hlFold("), JS.count('if(r.status === "ok") return hlFold(') + JS.count("if(ok) return hlFold("))
        self.assertEqual(JS.count("return hlFold("), 2)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TheDayOfTheMove(unittest.TestCase):
    """24 Dec 2026, after the early close: "Expected move today ±248 · last close · Mon's session"."""

    def words(self, now, day, week, kind="close_v1"):
        src = "const emDay = " + JS.split("const emDay = ", 1)[1].split('"next week" : "this week"; };', 1)[0] + '"next week" : "this week"; };'
        em = json.dumps({"daily_def": kind, "daily_iv_expiry": day, "weekly_expiry": week})
        clock = f"const RD = Date; globalThis.Date = class extends RD {{ constructor(...a){{ super(...(a.length ? a : [{json.dumps(now)}])); }} }};"
        return subprocess.run(["node", "-e", f"{clock}\n{src}\nconsole.log(emDay({em}) + '|' + emWeek({em}))"], capture_output=True,
                              encoding="utf-8", check=True).stdout.strip()

    def test_it_is_named_for_its_own_session_and_week(self):
        for now, day, week, want in (("2026-12-24T15:00:00Z", "2026-12-24", "2026-12-24", "today|this week"),      # in the session
                                     ("2026-12-24T19:20:00Z", "2026-12-28", "2026-12-31", "Mon|next week"),        # after the close
                                     ("2026-12-28T00:30:00Z", "2026-12-28", "2026-12-31", "Mon|this week"),        # Sunday evening in New York
                                     ("2026-12-28T14:00:00Z", "2026-12-28", "2026-12-31", "today|this week"),
                                     ("2026-12-29T02:00:00Z", "2026-12-29", "2026-12-31", "Tue|this week")):       # Monday night
            self.assertEqual(self.words(now, day, week), want, now)
        self.assertEqual(self.words("2026-12-24T19:20:00Z", "2026-12-28", "2026-12-31", "older rule"), "today|next week")

    def test_the_next_paste_names_its_day(self):
        self.assertIn('esc(slotTxt(h.next_publish_et))', JS)          # Christmas Eve: "6:00 PM ET" was Sunday's

    def test_no_card_says_today_on_its_own(self):
        self.assertNotRegex(JS, r"Expected (move|high|low) (today|this week)[\"`,]")


if __name__ == "__main__":
    unittest.main()
