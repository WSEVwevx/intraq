"""Heatmap columns keep the futures mapping saved with their snapshot (14 Dec 2026, Phase 3.2 check of the columns
against the snapshots: every value matched in index points, but the page mapped every past column with the newest
factor, which put a zero gamma of the morning some points from where it was). CLAUDE.md: never a later ratio."""
import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexsys import heatmap
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()


def snap(asof, fm):
    s = {"asof": asof, "status": "OK", "provider": "TRADIER", "heat": {"base": 19500.0, "w": 25.0, "v": [1.0, -2.0]},
         "zero_gamma": {"price": 20130.0}, "call_wall": {"price": 20500.0}, "put_wall": {"price": 19800.0}}
    if fm is not None:
        s["futures_map"] = fm
    return s


class InTheData(unittest.TestCase):
    def test_each_column_carries_its_own_map(self):
        with tempfile.TemporaryDirectory() as d:
            day = Path(d) / "20261214"; day.mkdir()
            (day / "144100_0.json").write_text(json.dumps(snap("2026-12-14T14:41:00+00:00", {"factor": 1.0021, "offset": 0.0})))
            (day / "200000_0.json").write_text(json.dumps(snap("2026-12-14T20:00:00+00:00", {"factor": 1.0011, "offset": 0.0})))
            (day / "200500_0.json").write_text(json.dumps(snap("2026-12-14T20:05:00+00:00", None)))      # none saved
            (day / "201000_0.json").write_text(json.dumps(snap("2026-12-14T20:10:00+00:00", {"factor": None})))
            cols = heatmap.columns_from(Path(d), datetime(2026, 12, 14, tzinfo=timezone.utc))
        self.assertEqual([(c.get("f"), c.get("o")) for c in cols], [(1.0021, 0.0), (1.0011, 0.0), (None, None), (None, None)])


    def test_a_column_in_the_expiring_contracts_prices_gets_the_charts_contracts(self):
        """11 to 18 Dec 2026: the levels stayed in December's prices while the candles beside them were March's, 1% higher."""
        words = "carry-model fair value for %s (r 4.00%%, dividend 0.70%%) - measured basis unavailable; market price differs by a few points"
        with tempfile.TemporaryDirectory() as d:
            day = Path(d) / "NQ-T" / "20261217"; day.mkdir(parents=True)
            save = lambda name, asof, f, m: (day / f"{name}_0.json").write_text(json.dumps(snap(asof, {"factor": f, "offset": 0.0, "futures_ref_mode": m})))
            save("154500", "2026-12-17T15:45:00+00:00", 1.0002, words % "NQZ6")
            save("154900", "2026-12-17T15:49:00+00:00", 1.0111, words % "NQH7")                       # the chart's contract, by the model: its own
            save("155500", "2026-12-17T15:55:00+00:00", 1.0107, "measured NQH27.CME / ^NDX basis (15-minute median to Dec 17, 10:45 AM ET)")
            t = datetime(2026, 12, 17, 15, 50, tzinfo=timezone.utc).timestamp()
            w = SimpleNamespace(cfg=SimpleNamespace(market="NQ", source="NDX"), key="NQ-T", store=SimpleNamespace(root=Path(d)),
                                result={"summary": {"asof": "2026-12-28T10:00:00+00:00"}, "mapped": {"mapping": {"factor": 1.0096, "offset": 0.0}}})
            cols = heatmap.build(w, "15m", candles=[[t - 900, 1, 1, 1, 1], [t, 1, 1, 1, 1]])["columns"]
        # by hand: paid for on 18 and on 29 Dec, 11 days of 4%, less 11 days of 0.7% dividends: 1.0096 x e^(0.033 x 11 / 365) = 1.010605
        self.assertAlmostEqual(cols[0]["f"], 1.010605, places=5)
        self.assertEqual([c["f"] for c in cols[1:]], [1.0111, 1.0107])

    def test_before_the_roll_the_expiring_contract_is_the_charts(self):
        mode = {"futures_ref_mode": "carry-model fair value for ESZ6 (r 4.00%)"}
        at = lambda *x: heatmap._elsewhere(mode, datetime(2026, 12, *x, tzinfo=timezone.utc))
        self.assertEqual([at(9, 21, 59), at(9, 22, 0), at(18, 14, 0)], [False, True, True])            # the 5 PM ET halt on the 9th
        self.assertFalse(heatmap._elsewhere({}, datetime(2026, 12, 17, tzinfo=timezone.utc)))


def piece(start, end="\n}"):
    return start + JS.split(start, 1)[1].split(end, 1)[0] + end


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OnThePage(unittest.TestCase):
    def run_js(self, expr):
        js = (piece("const futPx = ", ";\n") + piece("const colMap = ", ";\n") + piece("function colFut(") + "\nconst CK_FRESH_S = 900;\n" + piece("const ckZg = ", ";\n") + piece("function ckRegimeLine(") + "\n"
              + piece("function ckAt(") + "\n"
              + piece("function hmSteady(") + "\n" + piece("function hmLevelRuns(") + "\n"
              + piece("function ckSavedLevels(") + f"\nconsole.log(JSON.stringify({expr}));")
        return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_a_column_with_its_map_uses_it(self):
        # independent, made-up prices: 20130 x 1.0021 = 20172.273 -> 20172.25 (tick); with the file's 1.0011: 20152.143 -> 20152.25
        self.assertEqual(self.run_js('colFut({zg: 20130, f: 1.0021, o: 0}, "zg", 1.0011, 0)'), 20172.25)
        self.assertEqual(self.run_js('colFut({zg: 20130}, "zg", 1.0011, 0)'), 20152.25)                  # older column
        self.assertEqual(self.run_js('colFut({zg: 100, f: 2, o: -5}, "zg", 1, 0)'), 195.0)
        self.assertIsNone(self.run_js('colFut({zg: null, f: 2}, "zg", 1, 0)'))
        self.assertEqual(self.run_js('ckSavedLevels({zg: 20130, cw: 20500, pw: 19800, f: 1.0021, o: 0}, 1.0011, 0)'),
                         {"ZG": 20172.25, "CW": 20543.0, "PW": 19841.5})

    def test_the_regime_line_uses_each_columns_map(self):
        # close 110 at the column's time, zg 50 mapped x2 - 5 = 95 by its own map, sigma 10: 1.5 (the file's map would give 6.0)
        got = self.run_js('ckRegimeLine([[1000, 0, 0, 0, 100], [1060, 0, 0, 0, 110]], [{t: 1125, zg: 50, f: 2, o: -5}], 1, 0, 10, 60, 0, 1e9)')
        self.assertEqual(got, [[1125, 1.5]])

    def test_every_saved_zero_gamma_counts_not_only_the_columns(self):
        """Until 30 Dec 2026 the Cockpit counted price's crossings of zero gamma from the columns, 5 or 6 minutes apart, and missed those in between."""
        t0, price = 1_800_000_000, [100, 100, 90, 110, 90, 90, 90]
        with mock.patch.object(heatmap, "columns_from", lambda *a, **k: [{"t": t0 + 60 * i, "zg": 50, "base": 0, "w": 1, "v": [1], "f": 2.0, "o": 0.0} for i in range(1400)]):
            w = SimpleNamespace(cfg=SimpleNamespace(market="NQ", source="OCC"), store=SimpleNamespace(root=Path(".")), key="NQ-OCC", result=None)
            bars = [[t0 + 60 * i - 60, 0, 0, 0, price[i % 7]] for i in range(1400)]
            one, five = heatmap.build(w, "1m", candles=bars), heatmap.build(w, "5m", candles=bars)
        self.assertEqual((len(one["zg"]), one["zg"][0], len(one["columns"]) <= heatmap.MAX_COLUMNS, "zg" in five), (1400, [t0, 100.0], True, False))
        hm = {"candles": bars[:14], "zg": one["zg"][:14], "columns": one["columns"][:7], "factor": 1, "offset": 0}
        run = lambda h: self.run_js(f"ckRegimeLine(({h}).candles, ckZg({h}), 1, 0, 10, 60, 0, 1e12)")
        self.assertEqual([round(x[1]) for x in run(json.dumps(hm))], [0, 0, -1, 1, -1, -1, -1] * 2)
        past = run(f"ckAt({json.dumps(hm)}, {t0 + 180})")                                       # a replay knows none of the later ones
        self.assertEqual([x[0] for x in past], [t0 + 60 * i for i in range(4)])
        few = run(json.dumps({k: v for k, v in hm.items() if k != "zg"}))                       # few enough: the columns are all of them
        self.assertEqual([x[0] for x in few], [c["t"] for c in one["columns"][:7] if c["t"] <= t0 + 60 * 13])

    def test_a_wall_stays_one_run_while_the_basis_drifts(self):
        # the review's case: the call wall at one index strike all day while the factor moves; 12 equal-price bars were needed
        # to draw it, and the drifting futures price broke every run. Runs are keyed by the strike now.
        cols = [{"_bar": i, "cw": 20500, "f": 1.0021 - i * 0.00004, "o": 0} for i in range(14)]
        got = self.run_js("hmLevelRuns(" + json.dumps(cols) + ', "cw", 1, 0)')
        self.assertEqual({r[3] for r in got}, {20500})                                  # one strike: one run
        self.assertEqual(got[0][2], round(20500 * 1.0021 * 4) / 4)                        # each column at its own map
        self.assertEqual(got[13][2], round(20500 * (1.0021 - 13 * 0.00004) * 4) / 4)
        self.assertEqual([r[:2] for r in got[:2]], [[0, 1], [1, 2]]); self.assertIsNone(got[13][1])

    def test_every_place_that_draws_a_column_level(self):
        for s in ('hm._lv[k] = hmLevelRuns(C, k, hm.factor, hm.offset)', 'p: colFut(lastCol, k, hm.factor, hm.offset)',
                  'colFut(col, "zg", hm.factor, hm.offset)', 'colFut(c, "zg", factor, offset)', 'run.key === key'):
            self.assertTrue(s in JS, s)
        self.assertFalse("c[k] * hm.factor" in JS or "lastCol[k] * hm.factor" in JS or "col.zg * hm.factor" in JS)


if __name__ == "__main__":
    unittest.main()
