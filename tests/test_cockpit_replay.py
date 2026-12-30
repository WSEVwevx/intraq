"""The Cockpit's replay slider: nothing after the slider's time is drawn or used, and every level is the one the
newest snapshot saved by then had (gexsys/session.py levels_at, route /api/levels-at; dashboard/js/cockpit-replay.js)."""
import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexsys import component, session
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
T0 = datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)          # 10:00 AM ET


def snap(folder: Path, t: datetime, zg: float, status="OK", factor=1.0005):
    s = {"asof": t.isoformat(), "status": status, "regime": "NEGATIVE" if zg > 100 else "POSITIVE",
         "zero_gamma": {"price": zg}, "call_wall": {"price": zg + 200}, "put_wall": {"price": zg - 200},
         "extras": {"nearest": {"zero_gamma": {"price": zg + 5}, "ranked": {"call": [{"price": zg + 250}, {"price": zg + 275}],
                                                                             "put": [{"price": zg - 250}], "abs": [{"price": zg + 10}]}},
                    "expected_move": {"daily_points": 100.0}},
         "futures_map": {"factor": factor, "offset": 1.0}}
    f = folder / t.strftime("%Y%m%d") / t.strftime("%H%M%S_%f.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(s), encoding="utf-8")
    return s


class OldContract(unittest.TestCase):
    def test_levels_saved_in_the_expiring_contracts_prices_are_index_prices_and_say_so(self):
        """11 to 18 Dec 2026: the app had rolled to March, and the mapping saved with a calculation was still December's."""
        for words, factor, old in (("carry-model fair value for NQZ6 (r 4.00%)", 1.0002, True), ("measured NQ=F / ^NDX basis", 1.0002, True),
                                   ("measured NQH27.CME / ^NDX basis", 1.0110, False)):
            with self.subTest(words), tempfile.TemporaryDirectory() as d:
                folder = Path(d) / "NQ-TRADIER"
                s = snap(folder, T0, 20000.0)
                s["futures_map"] = {"factor": factor, "offset": 0.0, "futures_ref_mode": words}
                next(folder.glob("*/*.json")).write_text(json.dumps(s), encoding="utf-8")
                w = SimpleNamespace(store=SimpleNamespace(root=Path(d)), key="NQ-TRADIER")
                code, got = component.GexComponent._levels_at(SimpleNamespace(_worker=lambda q: w), {"t": [str(T0.timestamp() + 60)]})
                self.assertEqual((code, got["space"], got["levels"]["ZG"]), (200, "index", 20000.0) if old else (200, "futures", 20220.0))
                # the Cockpit prints it after "levels unavailable: ", so it may not promise prices there
                self.assertEqual(got.get("note"), "the levels of that time were saved in the prices of the futures contract before the roll" if old else None)

    def test_yahoos_continuous_contract_is_told_by_its_ratio(self):
        """The mappings of 11 to 14 Dec 2026 say NQ=F, which was still December then. By hand, 4% less 0.7% dividends: to 18 Dec 7 days
        e^(0.033 x 7 / 365) = 1.00063, to 19 Mar 98 days 1.00890."""
        def old(f, d=11, m="NQ=F / ^NDX"):
            s = {"asof": f"2026-12-{d:02}T22:14:00+00:00", "futures_map": {"factor": f, "futures_ref_mode": f"measured {m} basis (15-minute median)"}}
            return component._own_contract(s) is not s
        self.assertEqual([old(1.0006), old(1.0089), old(1.0112)], [True, False, False])
        self.assertEqual([old(1.0008, 8), old(1.0089, 8)], [False, True])                              # before the roll December is right
        self.assertEqual([old(1.0005, m="ES=F / ^GSPC"), old(1.0073, m="ES=F / ^GSPC")], [True, False])
        self.assertFalse(old(None))


class LevelsAt(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.f = Path(self.tmp.name) / "NQ-TRADIER"
        self.a = snap(self.f, T0, 20000.0)
        self.b = snap(self.f, T0 + timedelta(minutes=2), 20100.0, factor=1.001)
        self.c = snap(self.f, T0 + timedelta(minutes=4), 20200.0)
        snap(self.f, T0 + timedelta(minutes=3), 1.0, status="UNAVAILABLE")

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_levels_at_a_past_time_are_that_snapshots(self):
        got = session.levels_at(self.f, T0 + timedelta(minutes=3, seconds=59))    # b, not the unavailable one, not c
        self.assertEqual(got["asof"], self.b["asof"])
        want = {k: round((v * 1.001 + 1.0) * 4) / 4 for k, v in session.key_levels(self.b).items() if k != "regime"}
        self.assertEqual(got["levels"], want)
        self.assertEqual(set(got["levels"]), {"ZG", "CW", "PW", "C1", "C2", "P1", "Ab1", "flip"})
        self.assertEqual((got["regime"], got["space"], got["sigma"], got["shares"]), ("NEGATIVE", "futures", 100.0 * 1.001, {}))      # saved without shares: none made up

    def test_the_weaker_ranks_that_get_a_line_come_with_them(self):
        rk = lambda *xs: [{"price": p, "value": 1.0, "share": s} for p, s in xs]
        t = T0 + timedelta(minutes=6)
        s = snap(self.f, t, 20300.0)
        s["extras"]["nearest"]["ranked"] = {"call": rk((20500, .3), (20600, .2), (20700, .1), (20800, .0144)), "put": rk((20100, .1), (20000, .08), (19900, .015)), "abs": []}
        next((self.f / t.strftime("%Y%m%d")).glob(t.strftime("%H%M%S_*.json"))).write_text(json.dumps(s), encoding="utf-8")
        self.assertEqual(session.levels_at(self.f, t)["shares"], {"C1": 30.0, "C2": 20.0, "C3": 10.0, "P1": 10.0, "P2": 8.0, "P3": 1.5})      # how heavy each one was, for the By weight view
        got = session.levels_at(self.f, t)["levels"]
        self.assertEqual({k: v for k, v in got.items() if k[0] in "CP" and k[1:].isdigit()},
                         {k: round((p * 1.0005 + 1.0) * 4) / 4 for k, p in {"C1": 20500, "C2": 20600, "C3": 20700, "P1": 20100, "P2": 20000, "P3": 19900}.items()})      # C4 holds under a twentieth of C1

    def test_never_a_snapshot_after_the_time(self):
        self.assertEqual(session.levels_at(self.f, T0 + timedelta(minutes=2))["asof"], self.b["asof"])     # at it: yes
        self.assertEqual(session.levels_at(self.f, T0 + timedelta(minutes=2) - timedelta(microseconds=1))["asof"],
                         self.a["asof"])
        self.assertIsNone(session.levels_at(self.f, T0 - timedelta(seconds=1)))
        self.assertIsNone(session.levels_at(self.f, T0 + timedelta(hours=31)))                           # 30 h window

    def test_no_futures_mapping_says_index(self):
        f = Path(self.tmp.name) / "ES-TRADIER"
        s = snap(f, T0, 6000.0)
        p = next(f.rglob("*.json"))
        s.pop("futures_map")
        p.write_text(json.dumps(s), encoding="utf-8")
        got = session.levels_at(f, T0)
        self.assertEqual((got["space"], got["levels"]["ZG"], got["sigma"]), ("index", 6000.0, 100.0))

    def test_later_day_folders_are_not_read(self):
        snap(self.f, T0 + timedelta(days=3), 1.0)
        with mock.patch.object(session.LIGHT, "get", wraps=session.LIGHT.get) as rd:
            session.levels_at(self.f, T0 + timedelta(minutes=5))
        self.assertTrue(all(Path(c.args[0]).parent.name <= "20261217" for c in rd.call_args_list))
        self.assertIn("20261216", {Path(c.args[0]).parent.name for c in rd.call_args_list})

    def test_the_route(self):
        w = SimpleNamespace(store=SimpleNamespace(root=self.f.parent), key="NQ-TRADIER")
        stub = SimpleNamespace(_worker=lambda q: w)
        code, got = component.GexComponent._levels_at(stub, {"market": ["NQ"], "t": [str((T0 + timedelta(minutes=5)).timestamp())]})
        self.assertEqual((code, got["asof"]), (200, self.c["asof"]))
        code, got = component.GexComponent._levels_at(stub, {"market": ["NQ"], "t": [str((T0 - timedelta(hours=1)).timestamp())]})
        self.assertIn("unavailable", got)
        self.assertEqual(component.GexComponent._levels_at(stub, {"t": ["x"]})[0], 400)
        self.assertEqual(component.GexComponent._levels_at(SimpleNamespace(_worker=lambda q: None), {"t": ["1"]})[0], 404)


def piece(start, end="\n}"):
    return start + JS.split(start, 1)[1].split(end, 1)[0] + end


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NothingAfterTheSlider(unittest.TestCase):
    SRC = "let ckHm = null; const CKC = {chart: null};\n" + piece("function ckAt(") + "\n" + piece("function ckRange(")

    def run_js(self, expr, hm):
        js = self.SRC + f"\nckHm = {json.dumps(hm)};\nconsole.log(JSON.stringify({expr}));"
        return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)

    HM = {"candles": [[1000 + 60 * i, 100 + i, 101 + i + (50 if i == 7 else 0), 99 + i - (50 if i == 8 else 0), 100.5 + i]
                      for i in range(10)],
          "columns": [{"t": 1030 + 120 * i, "zg": 1.0} for i in range(5)], "_key": "NQ"}

    def test_no_point_after_the_slider(self):
        for t in (1000, 1059, 1060, 1300, 1450, 1630):
            v = self.run_js(f"ckAt(ckHm, {t})", self.HM)
            self.assertTrue(all(c[0] + 60 <= t for c in v["candles"]), t)          # bars closed by then
            self.assertTrue(all(c["t"] <= t for c in v["columns"]), t)             # snapshots saved by then
            self.assertEqual(v["_replay"], t)

    def test_the_axis_never_scales_to_a_later_bar(self):
        r = self.run_js("ckRange(1480)", self.HM)                                    # bars 0-7 closed; bar 7's spike counts
        self.assertEqual(r["priceRange"], {"minValue": 99, "maxValue": 158})
        r = self.run_js("ckRange(1420)", self.HM)                                    # bar 7 (1420-1480) not closed yet
        self.assertEqual(r["priceRange"], {"minValue": 99, "maxValue": 107})
        self.assertIsNone(self.run_js("ckRange(1000)", self.HM))

    def fetch_js(self, answer):
        """ckRpWant against a stand-in fetch: what the replay keeps, and whether a second render asks again."""
        js = ("let STATIC = false, market = \"NQ\", ckReplay = 1200, ckDrag = false, page = \"x\", calls = 0;\n"
              "const offline = () => \"Can't reach the INTRAQ service\";\n"
              f"const fetch = async () => {{ calls++; {answer} }};\n" + piece("let ckRpLv = null, ckRpTimer = 0;", "\n}") + "\n" + piece("function ckRpWant(") + "\n"
              "(async () => { ckRpWant(1200); await new Promise(r => setTimeout(r, 30)); const first = {...ckRpLv};"
              " ckRpWant(1200); await new Promise(r => setTimeout(r, 30));"
              " console.log(JSON.stringify({first, calls})); })();")
        return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_the_fetch_says_unavailable_and_why(self):
        ok = self.fetch_js('return {json: async () => ({asof: "x", levels: {ZG: 1}, space: "futures"})};')
        self.assertEqual((ok["first"]["levels"], ok["first"]["retry"], ok["calls"]), ({"ZG": 1}, 0, 1))   # kept: asked once
        idx = self.fetch_js('return {json: async () => ({asof: "x", levels: {ZG: 1}, space: "index"})};')
        self.assertEqual(idx["first"]["unavailable"], "the snapshot saved by then has no futures mapping")
        self.assertNotIn("levels", idx["first"])
        err = self.fetch_js('return {json: async () => ({error: "unknown market"})};')
        self.assertEqual(err["first"]["unavailable"], "unknown market")
        self.assertGreater(err["first"]["retry"], 0)
        self.assertEqual(err["calls"], 1)                    # not asked again at once (no request loop); after 15 s
        off = self.fetch_js('throw new Error("down");')
        self.assertEqual(off["first"]["unavailable"], "Can't reach the INTRAQ service")

    def test_the_curtain_is_opaque_and_the_hover_stops_at_the_slider(self):
        curtain = piece("class ReplayCurtain {", "\n}\n")
        self.assertIn("globalAlpha = 1; ctx.fillRect(X, 0, W - X, H)", curtain)
        self.assertNotRegex(curtain, r"globalAlpha = \.\d")
        hover = piece("  function hmHover(p){", "\n  }")
        self.assertIn("until != null && p.time + (parseInt(hm.tf, 10) || 1) * 60 > until", hover)      # a bar counts from its own end
        self.assertRegex(JS, r"until: \(\) => ckReplay, est: ckEst, key: \(\) => market\}\);")
        # live again: the library's own range (an undefined option would leave the replay's limit in place)
        self.assertIn("autoscaleInfoProvider: own => ckReplay == null ? own() : ckRange(ckReplay)", JS)
        self.assertNotIn("autoscaleInfoProvider: ckReplay == null ? undefined", JS)
        self.assertIn('ckRpLv.levels && ckRpLv.space === "futures"', JS)                    # index levels never drawn
        self.assertIn("asof = Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof)", JS)            # since when a level has stood there: by the reading on screen
        self.assertIn("CKC.vwSeries.applyOptions({autoscaleInfoProvider: own => ckReplay == null ? own() : null})", JS)
        self.assertEqual(JS.count("get vwSeries(){ return hmVw; }"), 1)                # not the vwap(on) toggle

    def test_the_hover_says_which_candles_hold_minutes_of_the_live_feed(self):
        # the free candles leave out 11:59 PM to 12:08 AM ET (29 Dec 2026): a candle made of such minutes alone is not "in part" from the feed
        line = piece("    const step = (parseInt(hm.tf, 10)", ': "";')
        js = "const livePx = {}, CK_OFF = {}, market = 'NQ', out = {}, T = 1798520340;\n" + \
             "for(const [tf, from] of [['1m', 0], ['1m', 60], ['1m', 660], ['2m', -60], ['2m', 60], ['5m', -240], ['5m', 60], ['5m', 360], ['5m', 660], ['15m', 60]]){\n" + \
             "  const hm = {tf, own: Array.from({length: 10}, (x, i) => T + 60 * i)}, p = {time: T + from};\n" + line + \
             "\n  out[tf + ' ' + from] = /in part from the live feed/.test(est) ? 'part' : /from the live feed/.test(est) ? 'all' : est; }\n" + \
             "{ const hm = {tf: '5m'}, p = {time: T};\n" + line + "\n  out.old = est; }\nconsole.log(JSON.stringify(out));"
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"1m 0": "all", "1m 60": "all", "1m 660": "", "2m -60": "part", "2m 60": "all", "5m -240": "part",
                                                "5m 60": "all", "5m 360": "part", "5m 660": "", "15m 60": "part", "old": ""})


if __name__ == "__main__":
    unittest.main()
