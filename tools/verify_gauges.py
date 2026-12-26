"""The Cockpit gauges recounted from the app's live answer with independent code (upgrade plan 3.6):
python tools/verify_gauges.py [--url http://127.0.0.1:8765]

Shares only the raw input with the page: each market's newest calculation in /api/all (result.summary, the totals the
gauges read, and result.mapped for the price and zero gamma). The page's own code (ckGauges, the banner's ckZgText and the num /
money formatters, cut from the page's code, dashboard/js, and run in node) is fed the same input; this file computes each gauge
again from the definition and compares:
  zg     zero gamma as a whole price, and which side of it the price is on (the banner's words, no arc)
  pc     put / call gamma = |put_total| / call_total; the arc fills pc / 2; "neg" when above 1
  near   the nearest DTE bucket's |abs| / gross, as a percent with one decimal
  hedge  net, in $ billions with 2 decimals at or above $1B (else $ millions); the arc fills |net| / gross
Tolerance, fixed before running: text equal; arc fractions within 1e-12. The page takes its price from the newest
1-minute candle; this check uses the calculation's own futures reference price for both sides, so it tests the
formula and its formatting, not the candle. Prints ALL MATCH, each mismatch, or SKIP when the app or node is absent.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gexpro.site import page_js  # noqa: E402

TOL = 1e-12


def page_code() -> str:
    js = page_js()
    lines = [ln for ln in js.splitlines() if ln.startswith(("const num = ", "const money = ", "const ckSg = ", "const ckZgText = "))]
    start = "function ckGauges("
    body = start + js.split(start, 1)[1].split("\n}", 1)[0] + "\n}"
    return "\n".join([*lines, body])


def page_gauges(s: dict, price, zg) -> list:
    src = page_code() + "\nconsole.log(JSON.stringify([{key: 'zg', text: ckZgText(" + json.dumps(price) + ", " + json.dumps(zg) + ").join(' | '), frac: 0, tone: ''}, ...ckGauges(" + json.dumps(s) + ")]));"
    out = subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout
    return json.loads(out)


def fmt(x: float, d: int) -> str:
    """en-US grouping and d decimals, as toLocaleString does in node and the app's browser: the shortest decimal
    form of the double (1.005 stays 1.005, not 1.00499...), a tie away from zero (1.005 -> 1.01, 2.5 -> 3)."""
    from decimal import ROUND_HALF_UP, Decimal
    q = Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
    return f"{q:,.{d}f}"


def expected(s: dict, price, zg) -> dict:
    out = {}
    if zg is None:
        out["zg"] = ("- | unavailable", 0.0, "")
    else:
        side = "no price to compare" if price is None else f"price is {'at' if price == zg else 'above' if price > zg else 'below'} it"
        out["zg"] = (f"{fmt(zg, 0)} | {side}", 0.0, "")
    c, p = s.get("call_total"), s.get("put_total")
    if c is not None and c > 0 and p is not None:
        pc = abs(p) / c
        out["pc"] = (fmt(pc, 2), min(1.0, pc / 2), "neg" if pc > 1 else "pos")
    else:
        out["pc"] = ("-", 0.0, "")
    b, g = s.get("by_dte_bucket") or {}, s.get("gross")
    first = next(iter(b), None)
    if first is not None and g is not None and g > 0:
        sh = abs(b[first]["abs"]) / g
        out["near"] = (fmt(sh * 100, 1) + "%", sh, "zg")
    else:
        out["near"] = ("-", 0.0, "zg")
    n = s.get("net")
    if n is None:
        out["hedge"] = ("-", 0.0, "")
    else:
        a = abs(n)
        txt = ("-" if n < 0 else "+") + "$" + (fmt(a / 1e9, 2) + "B" if a >= 1e9 else fmt(a / 1e6, 0) + "M")
        out["hedge"] = (txt, a / g if g is not None and g > 0 else 0.0, "pos" if n >= 0 else "neg")
    return out


def price_and_zg(m: dict) -> tuple:
    ref = m.get("futures_equiv_of_ref") or m.get("ref_price")
    zg = m.get("zero_gamma")
    zg = zg.get("price") if isinstance(zg, dict) else zg
    return ref, zg


def check(workers: list) -> list[str]:
    bad = []
    for w in workers:
        r = w.get("result") or {}
        s, m = r.get("summary"), r.get("mapped") or r.get("summary")
        if not s:
            continue
        price, zg = price_and_zg(m)
        got = {g["key"]: g for g in page_gauges(s, price, zg)}
        for k, (text, frac, tone) in expected(s, price, zg).items():
            g = got.get(k)
            if g is None:
                bad.append(f"{w['market']} {k}: the page made no such gauge")
                continue
            if g["text"] != text or abs(g["frac"] - frac) > TOL or g["tone"] != tone:
                bad.append(f"{w['market']} {k}: page {g['text']!r} {g['frac']} {g['tone']} vs recount {text!r} {frac} {tone}")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    a = ap.parse_args(argv)
    if not shutil.which("node"):
        print("SKIP: node is not installed")
        return 0
    try:
        with urllib.request.urlopen(a.url + "/api/all", timeout=20) as f:
            workers = json.load(f).get("workers") or []
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"SKIP: the app does not answer at {a.url} ({getattr(e, 'reason', e)})")
        return 0
    n = sum(1 for w in workers if (w.get("result") or {}).get("summary"))
    bad = check(workers)
    for b in bad:
        print("MISMATCH", b)
    print(f"{n} market(s), {4 * n} gauges: " + ("ALL MATCH" if not bad else f"{len(bad)} MISMATCH"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
