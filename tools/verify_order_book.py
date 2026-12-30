"""Independent recount of level 2: the orders beside the price in Director, from moomoo's answer as it came.

  python tools/verify_order_book.py [--url http://127.0.0.1:8765]

It asks the running app for each market's book with the answer it is made of, and counts again with code of its own (nothing imported from the
product): the best prices, the middle, how far both exchanges are known, and the shares at each price. Exact, to the share and the cent.
SKIP without the app, without a moomoo login, or while the exchanges show no orders.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from decimal import Decimal

OWN = {"NASDAQ": "Nasdaq", "ARCA": "NYSE Arca"}


def differences(got: dict) -> list:
    """What of the page's book is not what its raw answer says, a line each."""
    venues = {}
    for b in got["raw"][0]["books"]:
        if len(b.get("bid_list") or []) < 2 or len(b.get("ask_list") or []) < 2:
            continue
        own, sent = b.get("exchange_data_time_ms"), b.get("server_send_to_client_time_ms") or got["got"] * 1000
        if own and sent - own > 30_000 or got["got"] * 1000 - sent > 120_000:
            continue
        venues[b["exchange"]] = b
    if set(venues) & set(OWN):
        venues = {k: v for k, v in venues.items() if k in OWN}
    if not venues:
        return ["the answer has no order depth, the page shows some"] if got["rows"] else []
    price = lambda r: Decimal(str(r["price"])).quantize(Decimal("0.0001"))
    far = {"bid_list": [], "ask_list": []}
    best = {"bid_list": [], "ask_list": []}
    for b in venues.values():
        for side, near, end in (("bid_list", max, min), ("ask_list", min, max)):
            ps = [price(r) for r in b[side]]
            best[side].append(near(ps))
            far[side].append(end(ps))
    bid, ask = max(best["bid_list"]), min(best["ask_list"])
    lo, hi = max(far["bid_list"]), min(far["ask_list"])
    shares = {}
    for b in venues.values():
        for side, sign in (("bid_list", 1), ("ask_list", -1)):
            for r in b[side]:
                if lo <= price(r) <= hi:
                    key = sign, price(r)
                    shares[key] = shares.get(key, 0) + Decimal(str(r["volume"])) / 10 ** int(b.get("order_volume_precision") or 0)
    out = []
    say = lambda name, mine, theirs: out.append(f"{name}: recounted {mine}, shown {theirs}")
    near = lambda a, b: b is not None and abs(float(a) - float(b)) < 1e-6
    for name, mine in (("best bid", bid), ("best ask", ask), ("middle", (bid + ask) / 2)):
        shown = got[{"best bid": "bid", "best ask": "ask", "middle": "mid"}[name]]
        if not near(mine, shown):
            say(name, mine, shown)
    if not (near(lo, got["reach"][0]) and near(hi, got["reach"][1])):
        say("reach", [str(lo), str(hi)], got["reach"])
    if sorted(OWN.get(v, v) for v in venues) != sorted(got["venues"]):
        say("exchanges", sorted(venues), got["venues"])
    theirs = {(s, Decimal(str(p)).quantize(Decimal("0.0001"))): n for s, p, n in got["rows"]}
    wrong = [k for k in shares.keys() | theirs.keys() if abs(float(shares.get(k, 0)) - theirs.get(k, 0)) > 0.5]
    if wrong or len(theirs) != len(got["rows"]):
        say("shares", f"{len(shares)} prices", f"{len(got['rows'])}, {len(wrong)} of them different")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    a = ap.parse_args()
    bad = seen = 0
    for m in ("NQ", "ES"):
        try:
            for left in (2, 1, 0):                 # a page that asks at the same moment gets the answer, this one a moment later
                with urllib.request.urlopen(f"{a.url}/api/order-book?market={m}&raw=1", timeout=20) as r:
                    got = json.load(r)
                if got.get("rows") or got.get("shut") or not got.get("on") or not left:
                    break
                time.sleep(1.2)
        except (OSError, ValueError) as e:
            print(f"SKIP the app does not answer ({type(e).__name__})")
            return 0
        if not got.get("on"):
            print("SKIP no moomoo login on this PC: Settings, Level 2")
            return 0
        if not got.get("rows"):
            print(f"{m}: nothing to count now ({got.get('why')})")
            continue
        seen += 1
        diff = differences(got)
        bad += len(diff)
        print(f"{m}: {len(got['rows'])} prices of {got['symbol']} from {' and '.join(got['venues'])}: " + ("MATCH" if not diff else "MISMATCH"))
        for line in diff:
            print("   " + line)
    if not seen:
        print("SKIP the exchanges show no orders now")
        return 0
    print("ALL MATCH" if not bad else f"{bad} MISMATCH")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
