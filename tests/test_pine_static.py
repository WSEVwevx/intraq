"""Static checks on the Pine script (no TradingView compiler is available here).

Catches the classes of mistakes that broke or warned before:
  * a function called before it is defined (Pine requires definition first)
  * a variable or parameter shadowing a Pine built-in (the `second` warning)
  * an input declared but never used, or unbalanced brackets
  * a payload key the script reads that the service never emits (silent "n/a" on the chart)
"""
import math
import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from gexsys.export import pine_payload

PINE = (Path(__file__).resolve().parent.parent / "pine" / "nq_es_gex_levels.pine").read_text(encoding="utf-8")
CODE = "\n".join(l.split("//")[0] if not l.strip().startswith("//") else "" for l in PINE.splitlines())
NO_STRINGS = re.sub(r'"(?:[^"\\]|\\.)*"', '""', CODE)
BUILTINS = {"ta", "math", "str", "array", "map", "color", "line", "label", "box", "table", "request", "timeframe", "syminfo", "barstate", "open", "high", "low", "close", "volume", "time", "time_close", "year", "month", "weekofyear", "dayofmonth",
            "dayofweek", "hour", "minute", "second", "na", "bar_index", "last_bar_index", "timenow", "hl2", "hlc3",
            "ohlc4", "hlcc4", "location", "shape", "size", "color", "line", "label", "box", "table", "array", "map",
            "math", "str", "ta", "request", "input", "timeframe", "syminfo", "barstate", "session", "strategy", "display"}


class TestPineStatic(unittest.TestCase):
    def test_version_and_header(self):
        self.assertIn("//@version=6", PINE)
        self.assertRegex(PINE, r"indicator\(\"")

    def test_every_string_closes_on_its_own_line(self):
        # Pine strings cannot span lines (CE10017): a raw line break inside one must be written as \n
        for i, l in enumerate(PINE.splitlines(), 1):
            rest = re.sub(r'"(?:[^"\\]|\\.)*"', "S", l).split("//")[0]
            self.assertNotIn('"', rest, f"line {i}: a string is not closed on its line")

    def test_brackets_balanced(self):
        for o, c in ("()", "[]"):
            self.assertEqual(NO_STRINGS.count(o), NO_STRINGS.count(c), f"unbalanced {o}{c}")

    def test_functions_defined_before_use(self):
        lines = NO_STRINGS.splitlines()
        defs = {}
        for i, l in enumerate(lines):
            m = re.match(r"^([A-Za-z_]\w*)\(([^)]*)\)\s*=>", l)
            if m:
                defs.setdefault(m.group(1), i)
        self.assertGreater(len(defs), 15)
        for name, at in defs.items():
            for i, l in enumerate(lines[:at]):
                if re.search(rf"(?<![\w.]){name}\(", l):
                    self.fail(f"{name}() used on line {i + 1} before its definition on line {at + 1}")

    def test_no_builtin_shadowing(self):
        depth = 0                                   # open brackets carried from earlier lines = argument continuation
        for i, l in enumerate(NO_STRINGS.splitlines(), 1):
            if depth == 0:
                m = re.match(r"^([A-Za-z_]\w*)\(([^)]*)\)\s*=>", l)
                params = [p.split("=")[0].split()[-1] for p in m.group(2).split(",") if p.strip()] if m else []
                decl = re.match(r"^\s*(?:var\s+)?(?:float|int|bool|string|color|label|line|box|table)?\s*([A-Za-z_]\w*)\s*(?::)?=(?!=)", l)
                for n in params + ([decl.group(1)] if decl else []):
                    self.assertNotIn(n, BUILTINS, f"line {i}: '{n}' shadows a Pine built-in")
            depth += l.count("(") + l.count("[") - l.count(")") - l.count("]")

    def test_inputs_stay_out_of_the_status_line(self):
        # TradingView prints every input's value next to the indicator's name unless it opts out;
        # a fresh chart should show just "INTRAQ", not a row of line-style glyphs
        calls = re.findall(r"(?<![\w.])input\.\w+\(", PINE)
        self.assertEqual(len(calls), PINE.count("display = display.none"), "an input is missing display = display.none")

    def test_text_sizes_are_builtin_constants(self):
        # a number as a label / table text size broke the TradingView compile once; only size.* is known to work
        self.assertNotRegex(CODE, r"(?<![\w.])(?:size|text_size)\s*=\s*\d")
        self.assertNotRegex(CODE, r"(?:lSz|tSz)\s*=.*\?\s*\d")

    def test_only_reviewed_builtins_and_arguments(self):
        # every built-in call and named argument here has been checked against the Pine v6 reference; a new one
        # (or a typo, or a v5 leftover like transp / when) must be checked there too before it joins the list
        inp = {"active", "display", "group", "inline", "tooltip"}
        known = {
            "array.clear": set(), "array.from": set(), "array.get": set(), "array.includes": set(), "array.indexof": set(), "array.median": set(), "array.min": set(),
            "array.pop": set(), "array.push": set(), "array.set": set(), "array.shift": set(), "array.size": set(), "array.sort": set(), "array.sort_indices": set(), "box.delete": set(), "label.delete": set(), "line.delete": set(),
            "box.new": {"bgcolor", "border_color", "border_width", "extend", "xloc"},
            "color.new": set(), "color.r": set(), "color.g": set(), "color.b": set(), "label.set_text": set(),
            "input.bool": inp, "input.color": inp, "input.float": inp | {"maxval", "minval", "step"},
            "input.int": inp | {"maxval", "minval", "step"}, "input.string": inp | {"options"}, "input.text_area": {"display", "group", "tooltip"},
            "label.new": {"color", "size", "style", "text_font_family", "textalign", "textcolor", "tooltip", "xloc"},
            "line.new": {"color", "extend", "style", "width", "xloc"},
            "map.contains": set(), "map.get": set(), "map.put": set(),
            "math.abs": set(), "math.ceil": set(), "math.floor": set(), "math.max": set(), "math.min": set(), "math.round": set(), "math.round_to_mintick": set(),
            "request.security": {"gaps", "ignore_invalid_symbol", "lookahead"}, "request.security_lower_tf": {"ignore_invalid_symbol"},
            "str.contains": set(), "str.format_time": set(), "str.length": set(), "str.pos": set(), "str.repeat": set(), "str.replace_all": set(), "str.split": set(), "str.startswith": set(),
            "str.substring": set(), "str.tonumber": set(), "str.tostring": set(), "str.trim": set(), "str.upper": set(),
            "ta.cross": set(), "ta.highest": set(), "ta.lowest": set(), "timeframe.change": set(), "timeframe.in_seconds": set(),
            "table.cell": {"bgcolor", "text_color", "text_font_family", "text_halign", "text_size", "tooltip"}, "table.clear": set(),
            "table.new": {"bgcolor", "border_width", "frame_color", "frame_width"},
        }
        for m in re.finditer(r"(?<![\w.])((?:array|box|color|input|label|line|map|math|request|str|ta|table|timeframe)\.\w+)\(", NO_STRINGS):
            name = m.group(1)
            self.assertIn(name, known, f"{name}() is not on the reviewed list: check it in the Pine v6 reference, then add it")
            depth, j = 1, m.end()
            while depth:
                depth += NO_STRINGS[j] in "([" and 1 or 0
                depth -= NO_STRINGS[j] in ")]" and 1 or 0
                j += 1
            d, top = 0, ""
            for ch in NO_STRINGS[m.end():j - 1]:
                d += ch in "([" and 1 or 0
                d -= ch in ")]" and 1 or 0
                top += ch if d == 0 else " "
            for arg in re.findall(r"(?:^|,)\s*(\w+)\s*=(?!=)", top):
                self.assertIn(arg, known[name], f"{name}(): '{arg} =' is not an argument it takes")

    def test_mapping_ratio_is_a_session_median(self):
        # stress test C1 (2026-11-10): one minute's futures / index ratio moved an NQ level 10 points (95th pct) from
        # minute to minute; the median of the last 15 matched minutes, restarted each session, is the fix
        self.assertIn("MAP_N = 15", CODE)
        self.assertIn("float f = array.size(bR) > 0 ? array.median(bR) : na", CODE)
        self.assertIn("float o = array.size(bD) > 0 ? array.median(bD) : na", CODE)
        self.assertIn("[lfA, loA, ltA] = useMedian(bTA, bRA, bDA, hdA)", CODE)
        self.assertIn("[lfB0, loB0, ltB0] = useMedian(bTB, bRB, bDB, hdB)", CODE)
        self.assertIn("> 3600000", CODE)
        # 23 Dec 2026: until the session has its 15 minutes the last one's median stands (as gexsys/basis.median_ratio),
        # unless the chart rolled: the next contract sits 0.65% or more away
        self.assertIn("array.set(hold, 0, array.median(bR))", CODE)
        self.assertIn("bool keep = array.size(bR) < MAP_N and not na(f) and not na(h) and math.abs(f / h - 1) <= 0.004", CODE)
        self.assertNotIn("matchPair", CODE)

    def test_a_newer_paste_brings_the_new_sessions_ratio(self):
        # 24 Dec 2026: the last session's ratio leaves out the interest to the next one (6 to 13 NQ points on Fridays);
        # the paste's own ratio holds it (gexsys/basis.settle_carry). Only while the chart has no 15 minutes of the new
        # session (its newest minute is over an hour old), only from a paste newer than that minute, never on bars long
        # before the paste, never another contract's
        own = next(x for x in CODE.splitlines() if x.strip().startswith("bool own = "))
        for part in ("time - lt > 3600000", "s.ts > lt", "time >= s.ts - 57600000", "math.abs(s.fac / lf - 1) <= 0.004", 's.mapm == "ratio"'):
            self.assertIn(part, own)
        self.assertIn("(own ? s.fac : lf)", CODE)
        self.assertIn("array.set(hold, 2, array.get(bT, n - 1))", CODE)
        self.assertIn("keep ? array.get(hold, 2) : t]", CODE)
        for h in ("hdA", "hdB"):
            self.assertIn(f"var {h} = array.new<float>(3)", CODE)

    def test_continuation_lines_are_not_block_indented(self):
        # Pine reads a line indented by a multiple of 4 as a new statement in a block; a wrapped line must use
        # another indent (5 here), and a block line a multiple of 4
        depth, cont = 0, False
        for i, l in enumerate(NO_STRINGS.splitlines(), 1):
            if l.strip():
                ind = len(l) - len(l.lstrip(" "))
                wrapped = depth > 0 or cont or l.lstrip()[:1] in "+:?"
                if wrapped:
                    self.assertNotEqual(ind % 4, 0, f"line {i}: a wrapped line indented by a multiple of 4 spaces")
                else:
                    self.assertEqual(ind % 4, 0, f"line {i}: a statement indented by {ind} spaces")
                s = l.rstrip()
                cont = s.endswith((",", "?", ":", "+", "-", "*", "/", " and", " or", "=")) and not s.endswith("=>")
            depth += l.count("(") + l.count("[") - l.count(")") - l.count("]")

    def test_functions_only_reassign_their_own_locals(self):
        # Pine rejects := on a function's parameter or on a global variable from inside a function
        lines = NO_STRINGS.splitlines()
        i = 0
        while i < len(lines):
            m = re.match(r"^([A-Za-z_]\w*)\(([^)]*)\)\s*=>\s*$", lines[i])
            if not m:
                i += 1
                continue
            params = {p.split("=")[0].split()[-1] for p in m.group(2).split(",") if p.strip()}
            local, j = set(), i + 1
            while j < len(lines) and (not lines[j].strip() or lines[j].startswith(" ")):
                l = lines[j]
                for d in re.findall(r"^\s+(?:var\s+)?(?:float|int|bool|string|color|label|line|box|table|array<\w+>|\w+)?\s*([A-Za-z_]\w*)\s*=(?!=)", l):
                    local.add(d)
                local |= set(re.findall(r"^\s+for\s+\[?\s*(\w+)", l)) | set(re.findall(r"^\s+for\s+\[\s*\w+\s*,\s*(\w+)", l))
                local |= {v.strip() for t in re.findall(r"^\s+\[([^\]]+)\]\s*=", l) for v in t.split(",")}
                for tgt in re.findall(r"(?<![\w.])([A-Za-z_]\w*)\s*:=", l):
                    self.assertNotIn(tgt, params, f"line {j + 1}: {m.group(1)}() assigns its parameter '{tgt}'")
                    self.assertIn(tgt, local, f"line {j + 1}: {m.group(1)}() assigns '{tgt}', which is not its own local variable")
                j += 1
            i = j

    def test_settings_rows_have_one_title(self):
        # TradingView warns (CW10026) when two inputs on one inline row both have a title
        rows = {}
        for l in PINE.splitlines():
            m = re.match(r'^\w+\s*=\s*input\.(\w+)\((.*)inline = "(\w+)"', l)
            if m:
                args = re.findall(r'"(?:[^"\\]|\\.)*"', m.group(2).split("options")[0])
                title = args[1] if m.group(1) == "string" else args[0] if args else '""'
                rows.setdefault(m.group(3), []).append(title)
        for key, titles in rows.items():
            self.assertLessEqual(sum(t != '""' for t in titles), 1, f'inline row "{key}" has several titles: {titles}')

    def test_every_input_is_used(self):
        for name in re.findall(r"^([A-Za-z_]\w*)\s*=\s*input\.", NO_STRINGS, re.M):
            uses = len(re.findall(rf"(?<![\w.]){name}(?!\w)", NO_STRINGS))
            self.assertGreater(uses, 1, f"input '{name}' is declared but never used")

    def test_info_panel_table_is_big_enough(self):
        rows = int(re.search(r"table\.new\(tPos, 3, (\d+)", PINE).group(1))
        cleared = int(re.search(r"table\.clear\(tab, 0, 0, 2, (\d+)\)", PINE).group(1))
        longest = max(len(re.findall(r'"(\w+)"', a)) for a in re.findall(r"array\.from\(([^)]*)\)", PINE.split("rowKeys =")[1].split("rowName(")[0]))
        self.assertGreaterEqual(rows, longest + 1, "info panel needs a header row plus one row per item")
        self.assertEqual(cleared, rows - 1, "table.clear must cover every row")
        # every row key the panel shows has a name and a value case
        keys = {k for a in re.findall(r"array\.from\(([^)]*)\)", PINE.split("rowKeys =")[1].split("rowName(")[0])
                for k in re.findall(r'"(\w+)"', a)}
        names = set(re.findall(r'^\s+"(\w+)"\s+=>', PINE.split("rowName(")[1].split("valOf(")[0], re.M))
        self.assertFalse(keys - names, f"panel rows without a name: {keys - names}")

    def test_colours_are_the_website_s(self):
        # one visual system: each default colour, and its light-chart shade, is the website's token for that level
        import re as _re
        css = (Path(__file__).resolve().parent.parent / "dashboard" / "assets" / "terminal.css").read_text(encoding="utf-8")
        dark = dict(_re.findall(r"--(\w+):(#[0-9a-fA-F]{6})", css.split(":root{")[1].split("}")[0]))
        light = dict(_re.findall(r"--(\w+):(#[0-9a-fA-F]{6})", css.split(':root[data-theme="light"]{')[1].split("}")[0]))
        for var, token in (("cZG", "zg"), ("cPos", "pos"), ("cNeg", "neg"), ("cAG", "ag"), ("cVol", "vol"), ("cOI", "oi"), ("cMP", "mp"), ("cEM", "em")):
            m = _re.search(rf"^{var}\s*=\s*themed\(\w+, (#[0-9a-fA-F]{{6}}), (#[0-9a-fA-F]{{6}})\)", PINE, _re.M)
            self.assertIsNotNone(m, f"{var} is not themed")
            self.assertEqual((m.group(1).lower(), m.group(2).lower()), (dark[token].lower(), light[token].lower()), f"{var} differs from the website's --{token}")
            self.assertRegex(PINE, rf"input\.color\({m.group(1)}, ", f"{var}'s input default is not its dark colour")

    def test_view_presets_and_no_repeats(self):
        self.assertIn('view     = input.string("By weight", "View", options = ["By weight", "Minimal", "Standard", "Full"], group = G1', PINE)
        for gone in ("compact", "emFill", "regimeBg", "nConc", "minOpac"):         # replaced by the view, or repeats of another element
            self.assertNotRegex(CODE, rf"(?<![\w.]){gone}(?!\w)", f"'{gone}' is back")
        self.assertIn("max_lines_count = 500, max_labels_count = 500, max_boxes_count = 500", PINE)
        self.assertNotIn("line.set_color", CODE)                                    # strength is the tag's bar, not line opacity too

    def test_line_styles_mean_one_thing(self):
        # dotted = where a level stood earlier; dashed = an estimate (the flips and the IV bands); everything else solid
        dashed = [l for l in CODE.splitlines() if "line.style_dashed" in l and "lnStyle(string" not in l and "s ==" not in l]
        self.assertEqual(len(dashed), 3, dashed)
        self.assertIn("zero gamma", dashed[0])                                      # the first expiry's flip
        self.assertTrue(all("IV range" in l for l in dashed[1:]), dashed)            # By weight's IV range; its other lines take the style set for them
        self.assertIn("width = math.max(widthOf(r.share), r.w), style = r.st))", CODE)
        self.assertEqual(CODE.count("style = line.style_dotted"), 4)                # 9:30 open marks, past sessions, backtest days, earlier 9:30 levels
        for name in ("styMax", "styVol", "styOI", "styMP", "styRank", "sty0"):
            self.assertRegex(PINE, rf'{name} = "────"', f"{name} should be solid")
        self.assertRegex(PINE, r'styEM = "╌╌╌╌"')

    def test_payload_keys_match_the_service(self):
        read = set(re.findall(r'(?:strOf|numOf)\(m, "(\w+)"\)', PINE))
        summary = {"asof": "2026-10-20T15:00:00+00:00", "etf": "QQQ", "ref_price": 1.0, "ref_quality": "DL", "positioning": "conventional",
                   "unit": "usd_per_1pct", "net": 1.0, "regime": "POSITIVE", "status": "OK", "zero_gamma_status": "ESTIMATE",
                   "basket": ["2026-10-20"], "concentrations": [{"price": 1.0, "sign": "+", "share": 0.1}],
                   "zero_gamma": {"price": 1.0}, "call_wall": {"price": 1.0}, "put_wall": {"price": 1.0},
                   "max_positive": {"price": 1.0}, "max_negative": {"price": 1.0}, "abs_gamma": {"price": 1.0},
                   "ranked": {"call": [{"price": 1.0, "share": 0.1}], "put": [], "abs": []},
                   "expected_move": {"one_sigma_points": 1.0},
                   "extras": {"nearest": {"label": "0DTE", "expiration": "2026-10-20", "zero_gamma": {"price": 1.0}, "call_wall": {"price": 1.0}, "put_wall": {"price": 1.0},
                                          "ranked": {"call": [{"price": 1.0, "share": 0.1}], "put": [], "abs": []},
                                          "ranked_etf": {"call": [{"price": 1.0, "share": 0.1}], "put": [], "abs": []}, "etf_share": 0.6},
                              "vol_call": {"price": 1.0}, "vol_put": {"price": 1.0}, "oi_call": {"price": 1.0}, "oi_put": {"price": 1.0},
                              "max_pain": [{"expiration": "2026-10-20", "price": 1.0}],
                              "expected_move": {"anchor": 1.0, "daily_points": 1.0, "weekly_points": 1.0, "weekly_expiry": "2026-10-23",
                                                "monthly_points": 1.0, "monthly_expiry": "2026-11-20", "daily_iv": 0.2, "daily_method": "variance to the next session's expiration",
                                                "variance_from": "2026-10-20T07:30:00+00:00", "weekly_iv": 0.2, "monthly_iv": 0.2},
                              "greeks": {"vanna_usd_per_vol_pt": 1.0, "charm_usd_per_day": 1.0},
                              "profile": {"base": 1.0, "width": 1.0, "values": [1]}}}
        emitted = {kv.split("=", 1)[0] for kv in pine_payload(summary, "NQ", "NDX", "ratio", provider="OCC",
                                                               delta={"zero_gamma": 1.0, "prev_regime": "POSITIVE"}).split(";")[1:] if "=" in kv}
        # fields the service adds on every refresh (gexsys/service.py, add_tokens): open levels, reaction stats,
        # past sessions' levels (the call may span several lines)
        svc = (Path(__file__).resolve().parent.parent / "gexsys" / "service.py").read_text(encoding="utf-8")
        start = svc.index("add_tokens(r[")
        call = svc[start:svc.index("})", start)]
        emitted |= set(re.findall(r'"(\w+)": [^,}]*_token\(', call))
        # the 9:30 backtest pastes (gexpro/context.py, open_paste) add the bt mark too
        ctx = (Path(__file__).resolve().parent.parent / "gexpro" / "context.py").read_text(encoding="utf-8")
        start = ctx.index("export.add_tokens(p, {")
        emitted |= set(re.findall(r'"(\w+)":', ctx[start:ctx.index("})", start)]))
        # the week paste of the Backtesting page (trackrecord/weeks.py) adds W
        from trackrecord.weeks import week_paste
        emitted |= {kv.split("=", 1)[0] for kv in week_paste(["GEX1;mkt=NQ;bt=20261102;zg=1;R=C1:1;END"]).split(";")[1:] if "=" in kv}
        missing = read - emitted
        self.assertFalse(missing, f"Pine reads keys the service never sends: {sorted(missing)}")
        # a script pasted into TradingView stays as it is until its owner replaces it: what the one of 24 Dec 2026 reads is still
        # sent, but for L, which it parsed and never drew
        older = set("prov mkt src etf kind tv map fac off ts ref q oi gk model unit netb reg st zg zgs cw pw mp mn em bk dzg preg x0 z0 c0 p0 vc vp oc op xp "
                    "ema emd emf emw emx emm emmx ivd ivw ivm P ag vxm chm R R0 R0e g0e x0d S O H bt W nx".split())
        self.assertFalse(older - emitted, f"an older script reads keys that are gone: {sorted(older - emitted)}")
        self.assertEqual(read - older, {"HO", "fo", "HV"})
        # and an older paste, without those two, leaves them empty: no earlier levels, the chart's own ratio
        self.assertRegex(PINE, r'string ho = ""')
        self.assertRegex(PINE, r"float  fo = na")


class TestAlertFixes(unittest.TestCase):
    """7 Dec 2026 review: stale levels alerted as current, a jumping level read as a cross, alerts silenced by
    display settings, open lines against another ranking, a second provider pasted twice."""

    def test_stale_levels_raise_only_the_stale_alert(self):
        # each alert names its one level, the side price is now on and the price: never "a wall (call X / put Y)"
        for text in ('" crossed " + (close > wl ? "above" : "below") + " the " + (xCW ? "call" : "put") + " wall " + ps(wl)',
                     '" crossed " + (close > zgF ? "above" : "below") + " estimated zero gamma " + ps(zgF)', '" ticks of " + an + " (price "'):
            self.assertIn(text, CODE)
        self.assertNotIn("a GEX wall (call", CODE)
        for name in ("crossedMajor", "crossedZG", "approaching"):
            line = next(l for l in CODE.splitlines() if l.startswith(name))
            self.assertIn("not anyStale", line, name)
        for flag in ("alRank", "alZone", "alBand"):
            self.assertRegex(CODE, rf"if {flag} and not anyStale")
        self.assertLess(CODE.index("anyStale     ="), CODE.index("crossedMajor ="))

    def test_a_level_that_jumps_is_not_a_cross(self):
        for x in ("cw", "pw", "zg"):
            self.assertRegex(CODE, rf"x{x.upper()} = ta\.cross\(close, {x}F\) and math\.abs\({x}F - nz\({x}F\[1\], {x}F\)\) <= jumpTol")

    def test_the_words_claim_nothing_the_record_does_not_show(self):
        """The site dropped these on 23 Dec 2026; the script said them for longer."""
        for w in ("magnet", "Balanced", "Calming", "Amplifying", "dampen", "speed up", "often breaks", "held often",
                  "reaction zone", "strong confluence", "reduced hedging", "take over"):
            self.assertNotIn(w, PINE)

    def test_the_tag_shows_stale_and_the_source(self):
        self.assertIn("array.push(tgName, short + tag)", CODE)

    def test_alert_levels_do_not_depend_on_what_is_drawn(self):
        self.assertIn("if rks != \"\"", PINE)
        self.assertNotIn("if showRank and rks", CODE)
        self.assertEqual(CODE.count("true, showRank)"), 3)
        self.assertNotIn("if showEM and not na(s.ema)", CODE)
        self.assertEqual(CODE.count("if firstSrc and sane(rp)"), 3)

    def test_open_lines_only_against_the_first_expiry_ranking(self):
        self.assertIn("if so.opn != \"\" and soFirst and not soEtf", PINE)

    def test_one_far_strike_never_blanks_the_chart(self):
        """22 Dec 2026, NQ: a far -GEX strike, hidden by default, turned a good paste into BLOCKED."""
        body = CODE[CODE.index("slotOK("):CODE.index("okA = slotOK")]
        self.assertEqual(body.count("sane("), 1)
        self.assertIn("sane(mapP(na(s.ref) ? s.zg : s.ref, f, o))", body)

    def test_a_zone_never_crosses_the_flip(self):
        self.assertIn("if not na(cx) and (na(zFlip) or c1 > zFlip)", CODE)
        self.assertIn("if not na(px) and (na(zFlip) or p1 < zFlip)", CODE)

    def test_stale_needs_a_newer_paste_and_touches_need_price(self):
        self.assertIn("(a > staleMin and (na(s.nx) or timenow >= s.nx))", CODE)
        alerts = CODE[CODE.index("if alRank and"):CODE.index("if alStale and")]
        self.assertNotIn("high >=", alerts)
        self.assertEqual(alerts.count("math.abs(close - v) <= tolA"), 2)

    def test_a_part_day_move_says_from_when(self):
        from gexsys.export import part_day_from
        em = {"daily_method": "variance to the next session's expiration", "variance_from": "2026-12-23T08:30:05+00:00"}
        self.assertEqual(part_day_from(em).isoformat(), "2026-12-23T08:30:05+00:00")                      # ES, 3:30 AM ET
        self.assertIsNone(part_day_from(dict(em, variance_from="2026-12-22T21:00:03+00:00")))             # NQ, from the close
        self.assertIsNone(part_day_from(dict(em, daily_method="forward variance between session expirations")))
        self.assertIsNone(part_day_from({}))

    def test_a_week_paste_ranks_like_the_live_one(self):
        from trackrecord.weeks import day_entry
        self.assertEqual(day_entry("GEX1;bt=20261222;zg=1;cw=2;pw=3;ag=4;R=C27600.00:7,P27360.00:3;R0=C27860.00:9,P27300.00:4;END"),
                         "20261222:1:2:3:4:27860.00:27300.00")

    def test_a_cut_off_paste_loses_its_last_field(self):
        # "cw=29900" cut to "cw=299" is another price, "C29500:41.0" cut to "C29500:4" another share: the field is dropped, the panel says so
        self.assertIn('bool whole = str.trim(array.get(toks, array.size(toks) - 1)) == "END"', CODE)
        self.assertIn("if not na(p) and p > 0 and (whole or i < array.size(toks) - 1)", CODE)
        self.assertIn("complete = whole)", CODE)

    def test_the_second_provider_keeps_its_newest_paste(self):
        self.assertIn("else if s.prov == sB.prov and nz(s.ts) > nz(sB.ts)", CODE)


def _py(e):
    """a Pine expression as a Python one: only the ternary is written differently"""
    depth = inner = 0
    ask = None
    for i, c in enumerate(e):
        depth += (c in "([") - (c in ")]")
        if depth == 0 and c == "?":
            inner += ask is not None
            ask = i if ask is None else ask
        elif depth == 0 and c == ":" and ask is not None:
            if not inner:
                return f"({_py(e[ask + 1:i])} if {_py(e[:ask])} else {_py(e[i + 1:])})"
            inner -= 1
    out, start, args = "", 0, []
    for i, c in enumerate(e):                                # no ternary out here: look inside each bracket, argument by argument
        depth += (c in "([") - (c in ")]")
        if c in "([" and depth == 1:
            out, start, args = out + e[start:i + 1], i + 1, []
        elif c == "," and depth == 1 or c in ")]" and depth == 0:
            args.append(_py(e[start:i]))
            out, start = (out, i + 1) if c == "," else (out + ", ".join(args), i)
    return (out + e[start:]).strip()


def pine_fn(name, **known):
    """one of the script's short functions, taken from its text and run here"""
    params, body = re.search(rf"^{name}\(([^)]*)\) =>\n((?:    .*\n)+)", CODE, re.M).groups()
    known = {"math": SimpleNamespace(max=max, min=min, ceil=math.ceil, floor=math.floor, round=lambda x: math.floor(x + 0.5)), "na": lambda x: x is None,
             "str": SimpleNamespace(repeat=lambda s, n: s * n, length=len, tostring=str), "size": SimpleNamespace(tiny="tiny", small="small", normal="normal", large="large"), **known}

    def run(*args):
        v = {**known, **dict(zip([p.split()[-1] for p in params.split(",")], args))}
        for l in body.splitlines():
            var, e = re.match(r"\s*(?:(?:float|int|bool|string) (\w+) = )?(.*)", l).groups()
            r = eval(_py(e), v)
            if var:
                v[var] = r
        return r
    return run


class TestHeaviestLine(unittest.TestCase):
    """28 Dec 2026: the script says what price did at the heaviest line by the rule of the level watch (gexpro/visits.py)."""

    def rule(self):
        """visit() of the script, as Python: its own lines, with the signs of Pine exchanged."""
        body = CODE[CODE.index("visit(Came v,"):]
        out = ["def visit(v, t, hi, lo, p, em, counts):"]
        for l in body.splitlines()[1:]:
            if not l.startswith("    "):
                break
            pad, x = re.match(r"(\s*)(.*)", re.sub(r"^(\s*)(?:bool|float|int) ", r"\1", l)).groups()
            if m := re.match(r"(else if|if) (.*)", x):
                out.append(f"{pad}{'elif' if m[1] == 'else if' else 'if'} {_py(m[2])}:")
            elif m := re.match(r"([\w.]+) :?= (.*)", x):
                out.append(f"{pad}{m[1]} = {_py(m[2])}")
        known = {}
        exec("\n".join(out).replace("true", "True").replace("false", "False"), known)
        return known["visit"]

    def test_the_same_visits_as_the_level_watch(self):
        import random
        from gexpro import visits as V
        visit, rng, seen = self.rule(), random.Random(28), 0
        for _ in range(60):
            p, em, x, bars, t = 1000.0, 100.0, 1000.0 + rng.uniform(-40, 40), [], 0
            for _ in range(500):
                t += 60 * (20 if rng.random() < .004 else 1)
                a, x = x, x + rng.gauss(0, 4) + .02 * (p - x)
                bars.append([t, a, max(a, x) + rng.random(), min(a, x) - rng.random(), x])
            w = V.Watch()
            v, mine = SimpleNamespace(way=0, last=0, side=0, at=0, end=0, st="", p=None, em=None), []
            for i, b in enumerate(bars):
                w.minute(b, None if i < 30 else (0, em, [(p, p)]))
                was = v.at
                visit(v, 1000 * b[0], b[2], b[3], p, em, i >= 30)
                if v.at != was:
                    mine.append(None)
                if mine:
                    mine[-1] = (v.at // 1000, v.side, v.st, v.end // 1000 if v.st in ("turned", "through") else None)
            theirs = [(x["at"], x["side"], x["ended"] or "open", x["end"] if x["ended"] in ("turned", "through") else None) for x in w.visits]
            self.assertEqual(mine, theirs)
            seen += len(mine)
        self.assertGreater(seen, 200)

    def test_its_row_and_its_alerts(self):
        self.assertIn('joinRow(mapP(hvK, f, o), says("HV", "heaviest line")', CODE)
        for cond in ("if alHeavy and not anyStale and hvReached\n", "if alHeavy and not anyStale and hvDecided\n", "alertcondition(hvReached and not anyStale", "alertcondition(hvDecided and not anyStale"):
            self.assertIn(cond, CODE)
        self.assertIn("[time, close, high, low]", CODE)                                  # its minutes come with the request there was: no second one


class TestByWeight(unittest.TestCase):
    """The main look: a level as heavy as its share of the modeled gamma."""
    PART = CODE[CODE.index('TZ = "America/New_York"'):CODE.index("if barstate.islast\n    clearAll()")]
    FILL = PART[PART.index("fillRows("):PART.index("widthOf(")]
    DRAW = PART[PART.index("drawRows("):PART.index("thinTxt(")]
    EARLY = PART[PART.index("frozenOr("):]
    CORNERS = CODE[CODE.index("CORNER = 40"):CODE.index("varip int lastAp")]

    def test_the_first_settings_are_few(self):
        first = re.findall(r'^(\w+)\s*= input\.\w+\((.*?), (?:"([^"]*)"|minval).*?group = G1', PINE, re.M)
        self.assertEqual([(n, d) for n, d, _ in first], [("payload", '""'), ("mapMode", '"Live reference"'), ("view", '"By weight"'), ("early", "true"), ("earlyN", "3"),
                                                         ("extras", "false"), ("onScreen", "170"), ("showHv", "true")])
        self.assertIn('earlyN = input.int(3, "", minval = 0, maxval = 5, inline = "e9"', PINE)
        # TradingView keeps a chart's settings by their place in the file: new ones come after all the old
        names = re.findall(r"^(\w+)\s*= input\.", PINE, re.M)
        self.assertEqual(names[-7:], ["manualTxt", "early", "earlyN", "extras", "onScreen", "showHv", "alHeavy"])
        self.assertRegex(PINE, r"alHeavy = input\.bool\(false")                      # no message nobody asked for
        # and nothing that would fight the look is on by default
        for off in ("showProf", "showVol", "showOI", "showMP", "showMax", "extras"):
            self.assertRegex(PINE, rf"{off}\s*= input\.bool\(false")

    def test_a_setting_that_does_nothing_is_greyed_out(self):
        rows = re.findall(r"^(\w+)\s*= (input\..*(?:\n {5}.*)*)", PINE, re.M)
        act = {n: m.group(1) for n, l in rows if (m := re.search(r"active = ([\w ]+)[,)]", re.sub(r'"(?:[^"\\]|\\.)*"', '""', l)))}
        tags = "isStd or isFull"
        self.assertEqual(act, {"wZGPick": "not isWt", "wCWPick": "not isWt", "wPWPick": "not isWt", "wAGPick": "not isWt",               # the share is the width
                               "zoneShade": tags, "showOpen": tags, "prevDays": tags, "tabDetail": tags,
                               "early": "isWt", "earlyN": "isWt and early", "extras": "isWt", "onScreen": "isWt", "showHv": "isWt",
                               "mpCount": "showMP", "profWidth": "showProf", "profOffset": "showProf", "profOpac": "showProf"})
        # where each of the four is used, the other views are out. What the alerts read in every view is never greyed out: Ab1, the IV bands
        for use in ("if zoneShade and not isMin", "if showOpen and not isMin and not isWt", "pastN = isFull ? prevDays : isMin or isWt ? 0 : ", 'var rowKeys = isMin or tabDetail == "Minimal"'):
            self.assertIn(use, CODE)
        self.assertIn("    if isWt\n", CODE)
        self.assertIn("    else if tagMode\n        renderTags()", CODE)                              # the zones are drawn with the tags, never in By weight

    def test_the_lines_setting_works_here_too(self):
        self.assertIn('extent   = input.string("Set by the view", "Lines", options = ["Set by the view", "Across the chart, end at price", "From session open", "Full chart", "Right of price"]', PINE)
        self.assertIn('int t0 = extent == "Right of price" ? time : extent == "From session open" ? sessStartTime : not own ? firstTime : t930 ', CODE)
        self.assertIn("line.new(stub ? bar_index : t0, r.p, stub ? xEnd : time + 2 * barMs, r.p, xloc = stub ? xloc.bar_index : xloc.bar_time", self.DRAW)
        # the other views draw their default as they did before it had this name
        self.assertIn('toPrice = extent == "Set by the view" or extent == "Across the chart, end at price"', CODE)

    def test_short_names(self):
        names = re.findall(r'says\((?:x0 \+ )?"([^"]+)", (?:\(d0 \? "0DTE" : "first-expiry"\) \+ )?"([^"]+)"\)', self.FILL)
        self.assertEqual(len(names), 17, names)
        self.assertEqual(dict((b.strip(), a.strip()) for a, b in names)["zero gamma"], "ZG")
        self.assertTrue(all(len(a) < len(b) for a, b in names), names)
        self.assertEqual(pine_fn("says", lblMode="Short")("CW", "call wall"), "CW")
        self.assertEqual(pine_fn("says", lblMode="Tags + hover info")("CW", "call wall"), "call wall")

    def test_the_share_is_in_the_line(self):
        width = pine_fn("widthOf")
        for share, px in ((100, 15), (50, 8), (40, 6), (30, 5), (25, 4), (20, 3), (16, 2), (12, 2), (10, 2), (9.7, 1), (7, 1), (4, 1), (1, 1), (0, 1), (None, 1)):
            self.assertEqual(width(share), px, f"{share}%")

    def test_the_share_is_in_the_size_of_the_price(self):
        for label, small in (("Small", "small"), ("Normal", "normal")):
            size = pine_fn("sizeOf", lblSize=label, lSz=small)
            for share, s in ((60, "large"), (25, "large"), (24.9, "normal"), (10, "normal"), (9.9, small), (1, small)):
                self.assertEqual(size(share), s, f"{share}% at {label}")
        tiny = pine_fn("sizeOf", lblSize="Tiny", lSz="tiny")
        self.assertEqual([tiny(x) for x in (60, 20, 5)], ["normal", "small", "tiny"])

    def test_the_share_is_in_the_bar_and_the_number(self):
        bar, pct = pine_fn("barOf"), pine_fn("pctOf")
        for share, full, half, text in ((100, 33, 1, "100%"), (61.2, 20, 1, "61%"), (17.2, 5, 1, "17%"), (11.8, 4, 0, "12%"), (4.4, 1, 1, " 4%"), (2.5, 1, 0, " 3%"), (0.6, 0, 1, " 1%"), (0.4, 0, 1, "<1%")):
            self.assertEqual(bar(share, 40), "█" * full + "▌" * half, f"{share}%")
            self.assertEqual(pct(share), text)
        # with 90% at one level near the close, the longest bar still ends left of the price scale and the others keep their part of it
        self.assertEqual([len(bar(x, 90)) for x in (90, 45, 9, 1)], [15, 8, 2, 1])
        # whatever the leader holds, no bar is over 15 blocks, and up to 45% a block is 3% as before
        for top in range(1, 101):
            for share in range(0, top + 1):
                n = max(1, math.floor(share / 1.5 + 0.5))
                self.assertLessEqual(len(bar(share, top)), 15, f"{share}% beside {top}%")
                if top <= 45:
                    self.assertEqual(bar(share, top), "█" * (n // 2) + "▌" * (n % 2), f"{share}% beside {top}%")

    def test_a_price_is_rounded_to_the_tick_and_then_to_the_point(self):
        # as futPx of the pages (dashboard/js/core.js), whose whole points are made of its ticks: 26,000.40 is 26,000.50, so 26,001
        pine = SimpleNamespace(round=lambda x: math.floor(x + 0.5), round_to_mintick=lambda x: math.floor(x * 4 + 0.5) / 4)
        whole, five, exact = (pine_fn("mapP", math=pine, roundStep=s) for s in (1.0, 5.0, 0.0))
        for index, tick, point in ((26000.40, 26000.5, 26001), (26000.38, 26000.5, 26001), (26000.37, 26000.25, 26000), (26000.62, 26000.5, 26001), (26000.0, 26000.0, 26000)):
            self.assertEqual((exact(index, 1.0, 0.0), whole(index, 1.0, 0.0)), (tick, point), index)
        self.assertEqual(five(26002.40, 1.0, 0.0), 26005)
        for i in range(4000):
            index, factor = 25000 + i * 0.37, 1 + (i % 97) / 9000
            site = math.floor(round(index, 2) * factor * 4 + 0.5) / 4
            self.assertEqual(whole(round(index, 2), factor, 0.0), math.floor(site + 0.5), (index, factor))

    def test_a_name_starts_past_its_price(self):
        # both are labels at one spot, the name padded with spaces: in letters of its own size it must clear the price
        pt, name = pine_fn("ptOf"), pine_fn("nameSz", size=SimpleNamespace(large="large", normal="normal"))
        gap = pine_fn("gapOf", ptOf=pt, nameSz=name)
        for size in ("tiny", "small", "normal", "large"):
            for price in ("1", "7,045.5", "29,900", "29,900.25"):
                self.assertGreater(gap(price, size) * pt(name(size)), len(price) * pt(size), f"{price} at {size}")

    def test_a_bar_ends_before_the_price_scale_whatever_the_name(self):
        # the guide asks for 75 bars of room and the words start 16 bars on: 59 bars of 6 px, and a letter of the Small size is 6 px wide
        text = SimpleNamespace(repeat=lambda s, n: s * n, length=len, tostring=str, replace_all=lambda s, a, b: s.replace(a, b), substring=lambda s, a, b: s[a:b])
        bar, visits = pine_fn("barOf"), ("", "turned 2:10 PM", "through 12:45 PM", "reached 10:05 AM")
        names = ("C1", "C1, call wall", "C1, put wall, P2", "Call wall, C2", "C1, heaviest line", "C1, call wall, 0DTE flip", "C1, call wall, heaviest line",
                 "C1, call wall, zero gamma, 0DTE flip, heaviest line, absolute gamma, 0DTE call wall")
        for label, pt in (("Tiny", 7), ("Small", 10), ("Normal", 12)):
            known = {"ptOf": pine_fn("ptOf"), "lSz": label.lower(), "str": text, "ROOM": 58}
            known["nameSz"] = pine_fn("nameSz")
            known["gapOf"] = pine_fn("gapOf", **known)
            known["inLetters"] = pine_fn("inLetters", **known)
            for f in ("lastCol", "fitName", "colOf", "barTop"):
                known[f] = pine_fn(f, **known)
            fit, col, room = known["fitName"], known["colOf"], known["lastCol"](0)
            size = pine_fn("sizeOf", lblSize=label, lSz=label.lower())
            px = lambda c, blocks: (c + 5 + blocks) * pt * 0.6
            for top in (12, 30, 45, 98):
                blocks = len(bar(top, top))
                for price in ("29,900", "29,900.25"):
                    for share in {top, top / 2, 1}:
                        for mark in ("", " (12/23)"):
                            for name in names:
                                for did in visits if "heaviest" in name else ("",):
                                    full, big = name.replace("heaviest line", "heaviest line, " + did) if did else name, size(share)
                                    lab = fit(full, did, mark, price, big, blocks)
                                    says = f"{label} {price} {share}% beside {top}%: {full}{mark} -> {lab}"
                                    at = col(price, len(lab), big)
                                    longest = len(bar(top, known["barTop"](top, top, blocks, room - at)))
                                    self.assertLessEqual(px(at, longest), 59 * 6, says)
                                    self.assertGreaterEqual(longest, min(blocks, 5), says)
                                    self.assertTrue(lab.endswith(mark) and lab[:2] in (name[:2], "CW"), says)
                                    if px(col(price, len(full + mark), big), blocks) <= 57 * 6:
                                        self.assertEqual((lab, longest), (full + mark, blocks), says)  # what fits is as before
            if label == "Small":
                said = lambda name, did, top: fit(name, did, "", "29,900", size(top), len(bar(top, top)))
                self.assertEqual(said("C1, call wall", "", 98), "C1, call wall")
                self.assertEqual(said("C1, heaviest line, turned 2:10 PM", "turned 2:10 PM", 30), "C1, heaviest line")
                self.assertEqual(said("C1, call wall, 0DTE flip", "", 98), "C1, CW, 0D ZG")
                self.assertEqual(said("C1, call wall, heaviest line, turned 12:45 PM", "turned 12:45 PM", 98), "C1, CW, HV")
        self.assertEqual([known["barTop"](60, 60, 15, 15), known["barTop"](60, 20, 5, 9)], [60, 60])   # room enough: measured by the largest share
        self.assertIn("int blocks = str.length(barOf(shown, most))", self.DRAW)                    # a longer bar that is only in a corner takes no room here
        self.assertIn("ROOM = 74 - math.min(16, math.max(lblX, 7))", CODE)                         # 58 at the offset of 16, more at a smaller one
        self.assertEqual(CODE.count("barOf(r.share, array.get(gTop, 0))"), 2)                      # the corners' bars by the same measure
        self.assertIn("r.lab, cInk", self.DRAW)
        self.assertIn('r.tip := px + "  " + r.name', self.DRAW)                                    # the hover text keeps the whole name

    def test_a_level_with_next_to_nothing_is_named_not_drawn(self):
        self.assertIn("THIN = 0.05", CODE)                                                         # the website's rule
        self.assertIn("if sh >= top * THIN\n                joinRow(", self.FILL)                   # a line only from there on
        # every other one joins the line that stands at its price, so a wall says how little it holds, or else goes in the list
        self.assertIn("if sh < top * THIN and not na(p)\n            if nearIdx(rowP, p) >= 0\n                joinRow(p, k, cZG, sh, ", self.FILL)
        self.assertIn("else\n                array.push(thinN, k)", self.FILL)
        self.assertGreater(self.FILL.index("if sh < top * THIN and not na(p)"), self.FILL.index('"largest -GEX"'))                       # so after all the others
        self.assertIn('(n == 1 ? "%, not drawn" : "% each, not drawn")', self.PART)
        self.assertIn("foot := thinTxt()", self.CORNERS)
        self.assertIn("said(tFoot, 0, b, foot", self.CORNERS)
        self.assertIn("for [i, p] in thinP", self.DRAW)                                             # and a tick at its price

    def test_crossings_are_dashed_without_a_bar(self):
        calls = [l for l in self.FILL.splitlines() if "joinRow(mapP(" in l]
        for name, style, glyph in (("zero gamma", "styZG", "╌╌╌╌"), ("0DTE flip", "styZG", "╌╌╌╌"), ("call wall", "styCW", "────"), ("put wall", "styPW", "────"), ("absolute gamma", "styAG", "────")):
            l = next(x for x in calls if f'"{name}"' in x)
            self.assertRegex(l, rf"c(?:ZG|Pos|Neg|AG), na, na, lnStyle\({style}\), ", name)          # no share: no bar, no percentage; and the style set for it
            self.assertIn(f'{style} = input.string("{glyph}"', PINE)
        self.assertIn("joinRow(array.get(kP, j), k, c, sh, c, line.style_solid, 20", self.FILL)
        self.assertEqual(self.DRAW.count("if not na(r.share)"), 1)                                 # the percentage and the bar

    def test_no_level_is_hidden_silently(self):
        # on the screen: its line and its words. Off it: named in a corner, drawn or not. A crossing that does not exist: said
        self.assertIn("bool drawn = sane(r.p) and (r.out == 0 or math.abs(r.p - close) <= farDist)", self.DRAW)
        self.assertIn("r.out := r.p > viewHi ? 1 : r.p < viewLo ? -1 : 0", self.DRAW)
        self.assertIn('if r.out != 0 and lblMode != "Off" and n < CORNER', self.CORNERS)
        # only a level the corner names goes without words at its line: where a chart that shows twice the bars has the corner's rows
        above, below = (re.search(rf"^view{s} = seen{s} [+-] (0\.\d+) \* seenR", CODE, re.M).group(1) for s in ("Hi", "Lo"))
        tall = f"{1 + float(above) + float(below):.2f}"
        self.assertIn(f"r.words := r.out == 0 or (r.out > 0 ? r.p < wideHi + ({above} - {tall} * upTo) * wide : r.p > wideLo - ({below} - {tall} * downTo) * wide)", self.DRAW)
        self.assertIn('if drawn and r.words and lblMode != "Off"', self.DRAW)
        self.assertIn("table t = r.out > 0 ? tTop : tFoot", self.CORNERS)
        self.assertIn('"no " + none + " near price"', self.CORNERS)
        self.assertIn("named without a line", self.DRAW)
        # more rows than every level and band there is, and the tables hold them with the words above and below
        self.assertGreater(int(re.search(r"CORNER = (\d+)", CODE).group(1)), 14 + 4 + 13)
        self.assertEqual(self.CORNERS.count("2, CORNER + 3)"), 2)
        self.assertEqual(self.CORNERS.count("0, 0, 1, CORNER + 2)"), 2)

    def test_old_levels_and_a_newer_paste_are_said(self):
        for words in ('" (old)"', '" are old, copy a new paste"', '", a new paste is ready"', '"backtest, levels of "', '"levels without a time"', '", cut off: copy it again"'):
            self.assertIn(words, CODE)
        self.assertNotIn("lblD(", self.PART + self.CORNERS)                                         # never how far a level is from price

    def test_the_other_views_are_as_they_were(self):
        self.assertIn("bool keep = show and not isWt and (not isMin or", CODE)                      # nothing of theirs is drawn in this one
        self.assertIn("if showTab and not isWt and barstate.islast", CODE)
        self.assertIn("if isWt and (okA or okB)\n        fillRows(", CODE)                          # and nothing of this one in theirs
        self.assertIn("var table tTop  = isWt ? ", CODE)

    def test_earlier_930_levels(self):
        line = next(l for l in self.EARLY.splitlines() if "line.new(" in l)
        self.assertIn("color.new(col, T_EARLIER), width = 1, style = line.style_dotted", line)
        self.assertIn("textcolor = cClear, size = size.small, tooltip = tip", self.EARLY)          # no words, only on hover
        self.assertIn('", 9:30 AM ET\\n" + cap(array.get(ln, j)) + "  " + fmtPx(p)', self.EARLY)   # the day, the name, the price
        self.assertIn("earlyLine(math.max(t1, firstTime), math.min(t2, time), p,", self.EARLY)     # across its own session's bars only
        self.assertIn("if i < earlyN and array.size(e) == 7", self.EARLY)
        self.assertIn("math.abs(frozen / own - 1) <= 0.004", self.EARLY)                            # the ratio frozen at that open, unless the chart is another contract
        self.assertIn('bool zero = str.startswith(v, "z")', self.EARLY)                             # a plan without a flip brings its zero gamma
        self.assertIn("if early and not timeframe.isdwm", CODE)
        # the script reads the seven parts gexsys/session.plans_token writes, in its order
        from datetime import date
        from gexsys.session import plans_token
        day = {"map": {"factor": 1.0084}, "C1": 1.0, "P1": 2.0, "CW": 3.0, "PW": 4.0, "flip": None, "ZG": 5.0}
        parts = plans_token([(date(2026, 12, 23), day)]).split(":")
        self.assertEqual((parts[0], float(parts[1]), parts[2:]), ("20261223", 1.0084, ["1", "2", "3", "4", "z5"]))
        self.assertIn('k == 2 ? "C1" : k == 3 ? "P1" : k == 4 ? "call wall" : k == 5 ? "put wall" : zero ? "zero gamma" : "0DTE flip"', self.EARLY)


if __name__ == "__main__":
    unittest.main()
