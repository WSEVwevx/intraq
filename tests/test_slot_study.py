"""Backtesting at any half-hour (gexpro/slot_study.py, studies/level_reaction/slots_v1.json): every count by hand."""
import hashlib
import json
import unittest
from datetime import date, timedelta

from gexsys import marketcal
from gexpro import reaction_lab as L
from gexpro import slot_study as S

DAY = date(2026, 12, 16)
RULES = L.definition()[0]["rules"]


def bars(path):
    """[minute, high, low, close] from a list of closes, each bar 1 point wide around its close."""
    return [[m, c + 1, c - 1, c] for m, c in enumerate(path)]


def session(path, prev_close=90.0, ratio=1.0, market="NQ", open_=100.0):
    return {"session": DAY.isoformat(), "market": market, "ratio": ratio, "open": open_, "prev_close": prev_close,
            "em": 100.0, "bars": bars(path), "levels": {}, "roll_week": False, "regime": "POSITIVE", "plan": {},
            "has_paste": True, "close_min": len(path)}


def row(levels, em=100.0, rebuilt=True):
    return {"slot": "x", "rebuilt": rebuilt,
            "calc": {"em": {"daily_points": em}, "levels": [{"name": n, "index": v} for n, v in levels.items()]}}


def at(minute):
    return marketcal.rth_open_dt(DAY) + timedelta(minutes=minute)


class Slots(unittest.TestCase):
    def test_a_full_day_has_eleven_half_hours_and_an_early_close_five(self):
        self.assertEqual([S.label(t) for t in S.slot_times(DAY)],
                         ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00"])
        self.assertEqual([S.label(t) for t in S.slot_times(date(2026, 11, 27))], ["10:00", "10:30", "11:00", "11:30", "12:00"])


class Input(unittest.TestCase):
    def test_the_row_levels_and_move_are_mapped_with_the_930_ratio_and_the_price_is_the_minute_before(self):
        s = session([100.0] * 60 + [120.0] * 330, ratio=1.01)
        x, why = S.slot_input(s, row({"call_wall": 200.0, "put_wall": 50.0, "gamma_flip": 1.0}), 60)
        self.assertIsNone(why)
        self.assertEqual(x["levels"], {"CW": 200.0 * 1.01, "PW": 50.0 * 1.01})      # only the study's names
        self.assertAlmostEqual(x["em"], 101.0)
        self.assertEqual(x["open"], 100.0)                                         # minute 59's close, not minute 60's
        self.assertEqual(x["open_930"], 100.0)
        self.assertEqual(x["bars"][0][0], 60)
        self.assertEqual(x["reached"], (99.0, 101.0))
        self.assertTrue(x["rebuilt"])

    def test_no_row_no_recent_minute_or_no_move_skips_the_session_and_says_why(self):
        s = session([100.0] * 390)
        self.assertEqual(S.slot_input(s, None, 60), (None, "no ledger row with a calculation at the slot"))
        old = dict(s, bars=[b for b in s["bars"] if not 55 <= b[0] < 60])            # newest minute before: 54, 6 old
        self.assertIsNone(S.slot_input(old, row({"call_wall": 200.0}), 60)[0])
        fine = dict(s, bars=[b for b in s["bars"] if not 56 <= b[0] < 60])           # 55: 5 old, allowed
        self.assertIsNotNone(S.slot_input(fine, row({"call_wall": 200.0}), 60)[0])
        self.assertEqual(S.slot_input(s, row({"call_wall": 200.0}, em=None), 60)[1], "the row has no expected move")


class Classify(unittest.TestCase):
    def x(self, path, levels, minute=60, prev_close=90.0):
        x, _ = S.slot_input(session(path, prev_close=prev_close), row(levels), minute)
        return x

    def test_at_the_slot_price_reached_earlier_and_gapped_through_are_set_aside(self):
        path = [100.0 + m * 0.5 for m in range(60)] + [130.0] * 330               # 100 -> 129.5 by 10:29
        x = self.x(path, {"call_wall": 132.0})                                      # tol 5: within tol of 129.5
        self.assertEqual(S.classify_slot(x["levels"]["CW"], x, RULES), {"cat": "at_open"})
        self.assertEqual(S.classify_slot(110.0, x, RULES), {"cat": "reached_before"})   # traded at 10:05
        self.assertEqual(S.classify_slot(92.0, x, RULES), {"cat": "reached_before"})    # below the range, in the 90 -> 100 gap
        self.assertEqual(S.classify_slot(150.0, x, RULES)["cat"], "untouched")
        self.assertEqual(S.classify_slot(80.0, x, RULES)["cat"], "untouched")       # below the gap and the range
        self.assertEqual(S.classify_slot(110.0, dict(x, prev_close=None), RULES), {"cat": "no_prior_close"})

    def test_a_later_touch_uses_v2s_outcome_rules_from_the_slot(self):
        up = [100.0] * 60 + [100.0 + (m - 60) for m in range(60, 80)] + [119.0 - 3 * (m - 80) for m in range(80, 90)] + [90.0] * 300
        x = self.x(up, {"call_wall": 120.0})                                        # touched at 79 (high 120), then falls
        got = S.classify_slot(x["levels"]["CW"], x, RULES)
        self.assertEqual((got["cat"], got["outcome"]), ("touch", "reject"))
        brk = [100.0] * 60 + [100.0 + (m - 60) for m in range(60, 90)] + [130.0] * 300
        got = S.classify_slot(120.0, self.x(brk, {"call_wall": 120.0}), RULES)
        self.assertEqual((got["cat"], got["outcome"]), ("touch", "break"))
        x = self.x(brk, {"call_wall": 120.0})
        self.assertEqual(L.classify(120.0, dict(x, prev_close=x["open"]), RULES), got)   # v2's own rules, unchanged


class Run(unittest.TestCase):
    def test_counts_per_slot_market_and_type_and_what_was_left_out(self):
        path = [100.0] * 390
        ss = [session(path), session(path, market="ES")]
        rows = {("NQ", S.label(at(60))): row({"call_wall": 150.0, "put_wall": 100.0})}
        got = S.run(ss, lambda d, m, t: rows.get((m, S.label(t))), reps=200)
        self.assertEqual(got["definition_sha256"], S.definition()[1])
        self.assertEqual(len(got["slots"]), 11)
        ten = got["slots"][1]
        self.assertEqual((ten["slot"], ten["sessions"]), ("10:30", 1))
        self.assertEqual(ten["by_market"], {"NQ": {"sessions": 1, "rebuilt": 1, "roll_week": 0}})
        self.assertEqual(ten["skipped"], ["2026-12-16_ES: no ledger row with a calculation at the slot"])
        cells = {r["type"]: r["all"] for r in ten["table"]}
        self.assertEqual(cells["CW"]["categories"]["untouched"], 1)
        self.assertEqual(cells["PW"]["categories"]["at_open"], 1)
        self.assertTrue(cells["CW"]["small"])
        self.assertEqual(got["slots"][0]["sessions"], 0)
        self.assertEqual(got["verdict"]["NQ"]["text"], "not enough data: no cell has 20 touches yet")

    def test_bh_runs_across_every_tested_cell_of_a_market(self):
        res = {"slots": [{"slot": "10:00", "table": [
                    {"market": "NQ", "type": "CW", "all": {"p_value": 0.001, "interval": [0.05, 0.2], "difference": 0.1}},
                    {"market": "NQ", "type": "PW", "all": {"p_value": 0.04, "interval": [-0.3, -0.01], "difference": -0.2}}]},
                {"slot": "10:30", "table": [
                    {"market": "NQ", "type": "CW", "all": {"p_value": 0.5, "interval": [-0.1, 0.1]}},
                    {"market": "NQ", "type": "ZG", "all": {"small": True}}]}]}
        v = S.verdict(res)["NQ"]
        # m = 3 tested: 0.001 <= 0.1/3 and 0.04 <= 0.2/3 survive; 0.5 does not
        self.assertEqual(v["tested"], 3)
        self.assertEqual(v["edges"], ["from 10:00 CW: more rejections than random levels",
                                      "from 10:00 PW: fewer rejections than random levels"])
        self.assertTrue(v["text"].startswith("evidence: from 10:00 CW"))


class Audit(unittest.TestCase):
    def test_l18_passes_the_study_and_catches_a_price_read_after_the_slot(self):
        import sys
        import tempfile
        from pathlib import Path
        from unittest import mock
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "stress"))
        import lookahead_audit as A
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "NQ-TRADIER" / f"{DAY.isoformat()}.jsonl"
            f.parent.mkdir()
            r = dict(row({"call_wall": 150.0}), slot=at(60).isoformat())
            f.write_text(json.dumps(r) + "\n", encoding="utf-8")
            ss = [session([100.0 + m * 0.1 for m in range(390)])]
            self.assertEqual(A.audit_slots([], Path(tmp), ss), [])
            self.assertEqual(A.audit_slots(["L13 NQ-TRADIER/2026-12-16: a row after its slot"], Path(tmp), ss)[0][:3], "L18")
            real = S.slot_input

            def leaky(s, rw, minute):
                x, why = real(s, rw, minute)
                return (dict(x, open=s["bars"][-1][3]) if x else x), why             # the close, read at the half-hour
            with mock.patch.object(S, "slot_input", leaky):
                self.assertEqual(len(A.audit_slots([], Path(tmp), ss)), 1)


class Definition(unittest.TestCase):
    def test_v2_is_named_by_its_hash_and_unchanged(self):
        d, _ = S.definition()
        self.assertEqual(d["rules_from"]["sha256"], hashlib.sha256(L.DEFINITION.read_bytes()).hexdigest())
        self.assertEqual((d["study"], d["version"]), ("level_reaction_slots", 1))
        self.assertIn("Benjamini-Hochberg at q = 0.10", d["verdict_rule"])
        self.assertEqual(S.Q, 0.10)
        self.assertEqual(json.loads(S.DEFINITION.read_bytes()), d)

    def test_the_cache_key_reads_only_the_studys_rows(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "NQ-TRADIER" / f"{DAY.isoformat()}.jsonl"
            f.parent.mkdir()
            f.write_text(json.dumps(dict(row({"call_wall": 150.0}), slot=at(60).isoformat())) + "\n", encoding="utf-8")
            k = S.rows_key(Path(tmp), [f"{DAY.isoformat()}_NQ"])
            with f.open("a", encoding="utf-8") as fh:                      # an evening row: same key
                fh.write(json.dumps(dict(row({"call_wall": 1.0}), slot=at(60 * 9).isoformat())) + "\n")
            self.assertEqual(S.rows_key(Path(tmp), [f"{DAY.isoformat()}_NQ"]), k)
            with f.open("a", encoding="utf-8") as fh:                      # a 10:00 row: a new key
                fh.write(json.dumps(dict(row({"call_wall": 1.0}), slot=at(30).isoformat())) + "\n")
            self.assertNotEqual(S.rows_key(Path(tmp), [f"{DAY.isoformat()}_NQ"]), k)

    def test_a_half_hour_edge_reaches_the_headline_verdict(self):
        from gexpro import studies
        out = {"markets": {"NQ": {"verdict": {"edge": [], "text": "no proven edge yet (9 sessions)"}},
                           "ES": {"verdict": {"edge": [], "text": "no proven edge yet (9 sessions)"}}},
               "slots": {"verdict": {"NQ": {"edges": ["from 11:00 PW: fewer rejections than random levels"]},
                                     "ES": {"edges": []}}}}
        studies.with_slot_edges(out)
        self.assertEqual(out["markets"]["NQ"]["verdict"]["edge"], ["level from 11:00 PW: fewer rejections than random levels"])
        self.assertEqual(out["markets"]["NQ"]["verdict"]["text"], "evidence: level from 11:00 PW: fewer rejections than random levels")
        self.assertEqual(out["markets"]["ES"]["verdict"]["text"], "no proven edge yet (9 sessions)")
        self.assertEqual(studies.with_slot_edges({"markets": {}}), {"markets": {}})          # the main series: no slots

    def test_the_studies_payload_names_the_definition(self):
        from gexpro import studies
        self.assertIn("level_reaction_slots", studies.DEFS)
        self.assertIn("slot_study.py", studies.CODE)


if __name__ == "__main__":
    unittest.main()
