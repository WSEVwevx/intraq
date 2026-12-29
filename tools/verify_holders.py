"""Independent recount of who sold a heavy line: a few funds publish every day which options they hold, and INTRAQ names a fund when it holds the
contract that makes most of a line. Written from the definition alone, without a look at the engine's code (feeds/holdings.py, gexpro/holders.py,
gexsys/heavy.py); the engine is called to compare with and nowhere else.

    python tools/verify_holders.py [--base DIR]

  made-up cases    random lines and random fund lists, written byte by byte in both sites' formats: this file's own reader and own rule against
                   feeds.holdings.parse and gexpro.holders.named, every field but "back"; files that are no list of the fund at all; and each
                   condition of the rule must have been the deciding one, and met exactly on its edge, at least 20 times
  contracts        NQ and ES, the newest saved Tradier calculation with heavy lines whose raw chain is on this PC: the largest contract of each
                   of the ten lines, its part and its open interest, counted again from the raw chain
  names            the newest readable list of each fund on this PC and those ten lines: which fund this file names, and which the engine does

Shared with the engine: the raw inputs, the raw store's reader and the calendar (gexsys/marketcal.py). The chain is priced by
tools/verify_tradier.py, which has no code of the engine either. Tolerances, fixed before the first run: a contract's part within 0.005 (another
largest contract is right only when this file's own two parts are that close too, and a part that close to one half may be named or not), its
open interest exact, the share of a line within 0.005 on this PC's data and to its 4 decimals in the made-up cases, everything else exact. Two
funds with equally many contracts: either one is right, the definition does not say which.
No request to any site, nothing written. Real numbers are printed only when something differs. The last line is ALL MATCH (exit 0) or DIFFERENT
(exit 1, the first differences above it). Without this PC's data folder only the made-up cases have something to count."""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import os
import random
import re
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gexsys import marketcal as mc  # noqa: E402
from tools import verify_tradier as raw_chain  # noqa: E402

UTC = timezone.utc
NEOS, GLOBAL_X = ("QQQI", "SPYI", "QQQH", "CSHI"), ("QYLD", "XYLD")
NEOS_HEAD = ("Date,Account,StockTicker,Cusip,SecurityName,Shares,Price,MarketValue,Weightings,NetAssets,SharesOutstanding,CreationUnits,"
             "MoneyMarketFlag").split(",")
GLOBAL_X_HEAD = "% of Net Assets,Ticker,Name,SEDOL,Market Price ($),Shares Held,Market Value ($)".split(",")
NAME = {"QYLD": "Global X Nasdaq 100 Covered Call ETF", "XYLD": "Global X S&P 500 Covered Call ETF"}      # line 1 of the list, capitals aside
CASES, LEAST = 3000, 20
TOL_PART = 0.005
CONDITIONS = ("part under one half", "list too old", "list dated too late", "less than half of the open interest", "more than the open interest")


# ---- a fund's list ------------------------------------------------------------------------------------------------------------------------
def day_of(text, form):
    return datetime.strptime(text.strip(), form).date()


def whole(text):
    try:
        n = Decimal(text.replace(",", "").strip())
    except InvalidOperation:
        raise ValueError(f"not a number of contracts: {text!r}") from None
    if n != int(n):
        raise ValueError(f"not a whole number of contracts: {text!r}")
    return int(n)


def read_neos(fund, rows):
    if not rows or [x.strip() for x in rows[0]] != NEOS_HEAD:
        raise ValueError("not the header of a NEOS list")
    held, days, accounts = [], set(), set()
    for row in rows[1:]:
        x = dict(zip(NEOS_HEAD, row))
        days.add(day_of(x["Date"], "%m/%d/%Y"))
        accounts.add(x["Account"].strip())
        m = re.fullmatch(r"([A-Z0-9 ]{6})(\d{6})([CP])(\d{8})", x["StockTicker"].rstrip())
        if m:
            held.append(((m[1].strip(), day_of(m[2], "%y%m%d"), m[3], int(m[4]) / 1000), whole(x["Shares"])))
    if len(days) != 1 or accounts != {fund}:
        raise ValueError(f"not one list of {fund}")
    return days.pop(), held


def read_global_x(fund, rows):
    said = re.fullmatch(r"Fund Holdings Data as of (\d\d/\d\d/\d{4})", ",".join(rows[1]).strip()) if len(rows) > 2 else None
    if not said or [x.strip() for x in rows[2]] != GLOBAL_X_HEAD or ",".join(rows[0]).strip().casefold() != NAME[fund].casefold():
        raise ValueError(f"not a list of {fund}")
    held, holdings = [], [r for r in rows[3:] if len(r) == len(GLOBAL_X_HEAD)]                   # a notice at the end is no holding
    if not holdings:
        raise ValueError("a list without a holding")
    for row in holdings:
        m = re.fullmatch(r"([A-Z0-9]+) US (\d\d/\d\d/\d\d) ([CP])(\d+(?:\.\d+)?)", row[2].strip())
        if m:
            held.append(((m[1], day_of(m[2], "%m/%d/%y"), m[3], float(m[4])), whole(row[5])))
    return day_of(said[1], "%m/%d/%Y"), held


def together(pairs):
    """{option: contracts}, the rows of the same option added up; none left is not held."""
    out = Counter()
    for option, n in pairs:
        out[option] += n
    return {k: n for k, n in out.items() if n}


def read_list(fund, raw):
    """(the list's date, {(root, settles, C or P, strike): contracts}), ValueError when it is no list of that fund."""
    rows = [r for r in csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")) if r]
    day, held = read_neos(fund, rows) if fund in NEOS else read_global_x(fund, rows)
    return day, together(held)


# ---- the rule -----------------------------------------------------------------------------------------------------------------------------
def trading_day(d, n):
    """The nth trading day after d, before it when n is under zero."""
    while n:
        d += timedelta(days=1 if n > 0 else -1)
        n -= mc.is_trading_day(d) * (1 if n > 0 else -1)
    return d


def judge(row, side, lists, d):
    """{fund: (its contracts, the conditions that fail)} for every fund that holds a line's largest contract."""
    root, settles, strike, calls, puts, part = row
    option = root, datetime.fromisoformat(settles).astimezone(mc.NY).date(), "C" if side == "call" else "P", float(strike)
    there, oldest, newest, out = calls if side == "call" else puts, trading_day(d, -2), trading_day(d, 1), {}
    for fund, (day, held) in lists.items():
        n = held.get(option, 0)
        if n:
            fails = (part < 0.5, day < oldest, day > newest, 2 * abs(n) < there, abs(n) > there)
            out[fund] = n, [c for c, f in zip(CONDITIONS, fails) if f]
    return out


def names(row, side, lists, d):
    """What may be said about the line: one answer, more only when funds hold equally many, none when no fund is named."""
    good = {f: n for f, (n, fails) in judge(row, side, lists, d).items() if not fails}
    most, there = max(map(abs, good.values()), default=0), row[3] if side == "call" else row[4]
    return [{"fund": f, "by": "NEOS" if f in NEOS else "Global X", "did": "sold" if n < 0 else "bought", "n": abs(n), "open": there,
             "part": row[5] * abs(n) / there, "list": lists[f][0].isoformat(), "fits": (n < 0) == (side == "call")}
            for f, n in good.items() if abs(n) == most]


def same_name(mine, theirs, tol):
    """Is the engine's answer one of mine? Its share of the line is within tol, every other field the same."""
    if theirs is None or not mine:
        return theirs is None and not mine
    said = {k: v for k, v in theirs.items() if k != "back"}
    return any(said.keys() == x.keys() and abs(said["part"] - x["part"]) <= tol and all(said[k] == x[k] for k in x if k != "part") for x in mine)


def engine_list(fund, raw):
    """(the engine's own answer, the same in read_list's form)."""
    from feeds import holdings
    x = holdings.parse(fund, raw)
    return x, (date.fromisoformat(x["day"]), together(((r, date.fromisoformat(e), cp, float(k)), n) for r, e, cp, k, n in x["options"]))


# ---- made-up cases ------------------------------------------------------------------------------------------------------------------------
def some_trading_day(rng, first, last):
    while True:
        d = first + timedelta(days=rng.randint(0, (last - first).days))
        if mc.is_trading_day(d):
            return d


def number(rng, n):
    text = f"{n:,}" if rng.random() < 0.7 else str(n)
    return text + rng.choice(("", ".00"))


def plain(strike):
    return f"{strike:.3f}".rstrip("0").rstrip(".")


def written(rng, fund, day, held):
    """The bytes of a list: the options held among other holdings, as the fund's site writes them."""
    others = rng.sample(("ACME CORP", "WIDGETS & SONS, INC., CLASS A", "Cash&Other", "TREASURY BILL 04/18/30", "XYZ US EQUITY", 'THE "BIG" CO',
                         "FIRST MONEY FUND"), rng.randint(0 if held else 1, 5))
    lines, rows = [None] * len(others) + list(held), []
    rng.shuffle(lines)
    for x in lines:
        price, value = f"{rng.uniform(0.01, 900):.2f}", f"{rng.uniform(-9e6, 9e6):,.2f}"
        if x is None:
            name, code, n = others.pop(), rng.choice(("ACME", "WDGT", "XYZ", "", "C", "912000AA1")), f"{rng.uniform(0, 1e6):,.2f}"
        else:
            (root, e, cp, k), n = x
            name = f"{root} US {e:%m/%d/%y} {cp}{plain(k)}"
            code, n = f"{root:<6}{e:%y%m%d}{cp}{round(k * 1000):08d}", number(rng, n)
        if fund in NEOS:
            rows.append([f"{day:%m/%d/%Y}", fund, code, "", name, n, price, value, "1.23%", "1,234,567.00", "100,000", "4", rng.choice(("", "Y"))])
        else:
            rows.append(["1.23", rng.choice(("", "ABC")), name, "", price, n, value])
    if fund in NEOS:
        rows.insert(0, NEOS_HEAD)
    else:
        rows.insert(0, GLOBAL_X_HEAD)
    end, text = rng.choice(("\r\n", "\n")), io.StringIO(newline="")
    csv.writer(text, lineterminator=end, quoting=rng.choice((csv.QUOTE_MINIMAL, csv.QUOTE_ALL))).writerows(rows)
    out = text.getvalue()
    if fund in GLOBAL_X:
        out = f"{NAME[fund]}{end}Fund Holdings Data as of {day:%m/%d/%Y}{end}{out}"
        if rng.random() < 0.6:
            out += rng.choice(("", end)) + f'"Holdings are subject to change, without notice."{rng.choice(("", end))}'
    return (b"\xef\xbb\xbf" if rng.random() < 0.3 else b"") + out.encode()


def some_number(rng, there):
    """How many of a contract with `there` open a fund holds: on an edge of the rule, near it, or anywhere."""
    half = (there + 1) // 2
    n = rng.choice((half, half, half - 1, there, there, there + 1, rng.randint(half, there), rng.randint(half, there), rng.randint(half, there),
                    rng.randint(0, half), rng.randint(there, 3 * there + 2)))
    return n * rng.choice((-1, -1, 1))


def rows_of(rng, option, n):
    """The rows a list has of one option: mostly one, else two or three that add up to n."""
    cuts = [rng.randint(-9, abs(n) + 9) for _ in range(rng.choice((0, 0, 0, 1, 2)))]
    return [(option, x) for x in (*cuts, n - sum(cuts))]


def close_by(rng, option):
    """Options that are not the contract, but nearly."""
    root, e, cp, k = option
    other = {"SPX": "SPXW", "SPXW": "SPX", "NDX": "NDXP", "NDXP": "NDX", "SPY": "SPYX", "QQQ": "QQQX"}.get(root, "XY")
    near = [(other, e, cp, k), (root, e + timedelta(days=1), cp, k), (root, e - timedelta(days=1), cp, k), (root, e, "P" if cp == "C" else "C", k),
            (root, e, cp, k + 5), (root, e, cp, k + 0.5), (root, e, cp, k * 10 if k < 9999 else k / 10),
            (root, e.replace(year=e.year + 1, day=min(e.day, 28)), cp, k)]
    return rng.sample(near, rng.randint(0, 4))


def some_day(rng, d):
    """The date of a list for the futures day d: on an edge of what counts, or a few days about it, weekends and holidays too."""
    oldest, newest, one = trading_day(d, -2), trading_day(d, 1), timedelta(days=1)
    return rng.choice((d, oldest, newest, trading_day(d, -1), trading_day(d, -3), trading_day(d, 2), oldest - one, newest + one, d + one,
                       oldest + rng.randint(0, (newest - oldest).days) * one, oldest + rng.randint(0, (newest - oldest).days) * one,
                       d + rng.randint(-9, 8) * one))


def some_case(rng):
    """(the largest contract's row, side, {fund: (list's date, [(option, contracts)])}, futures day)."""
    d = some_trading_day(rng, date(2027, 1, 4), date(2031, 12, 1))
    root, side = rng.choice(("SPX", "SPXW", "NDX", "NDXP", "SPY", "QQQ", "XYZ")), rng.choice(("call", "put"))
    e = some_trading_day(rng, d, d + timedelta(days=45))
    strike = float(rng.choice((rng.randint(20, 9000) * 5, rng.randint(200, 1900) / 2, rng.randint(50, 900))))
    settles = mc.option_expiry_time(e, root).astimezone(UTC)
    if rng.random() < 0.1:                                        # an evening in New York is the next day in UTC: the New York date counts
        settles = datetime(e.year, e.month, e.day, 1, tzinfo=UTC) + timedelta(days=1)
    there = rng.choice((rng.randint(1, 9), rng.randint(10, 2000), rng.randint(2000, 90000)))
    other = rng.choice((0, rng.randint(1, 60000)))
    part = rng.choice((0.4999, 0.5, 0.5, 0.5001, 1.0, round(rng.uniform(0.05, 1), 4), *(round(rng.uniform(0.5, 1), 4) for _ in range(8))))
    row = [root, settles.isoformat(), strike, *((there, other) if side == "call" else (other, there)), part]
    option, lists = (root, e, "C" if side == "call" else "P", strike), {}
    for fund in rng.sample(NEOS + GLOBAL_X, rng.choice((0, 1, 1, 1, 2, 3, 6))):
        held = rows_of(rng, option, some_number(rng, there)) if rng.random() < 0.85 else []
        for x in close_by(rng, option):
            held += rows_of(rng, x, rng.randint((there + 1) // 2, there) * rng.choice((-1, 1)))
        lists[fund] = some_day(rng, d), held
    return row, side, lists, d


def on_edges(row, side, day, n, d):
    """The edges of the rule this list stands on."""
    there = row[3] if side == "call" else row[4]
    return [k for k, yes in {"part 0.5": row[5] == 0.5, "half of the open interest": 2 * abs(n) == there, "one under half": 0 < there - 2 * abs(n) <= 2,
                             "all of it": abs(n) == there, "one more than all": abs(n) == there + 1,
                             "the second trading day before": day == trading_day(d, -2),
                             "the third": day == trading_day(d, -3), "the day itself": day == d, "the next trading day": day == trading_day(d, 1),
                             "the one after it": day == trading_day(d, 2), "a day without trading": not mc.is_trading_day(day)}.items() if yes]


def refused(rng):
    """(what it is, fund, bytes) of files that are no list of that fund."""
    day, option = date(2030, 3, 4), ("XYZ", date(2030, 4, 19), "C", 125.0)
    neos, gx = (written(random.Random(rng.random()), f, day, [(option, -100)]) for f in ("QQQI", "QYLD"))
    for fund, own, other in (("QQQI", neos, gx), ("QYLD", gx, neos)):
        lines = own.splitlines(keepends=True)
        yield from (("an empty file", fund, b""), ("a web page", fund, b"<!DOCTYPE html>\n<html><body>Just a moment...</body></html>\n"),
                    ("the other site's format", fund, other), ("a list without its first line", fund, b"".join(lines[1:])),
                    ("an impossible date", fund, own.replace(b"03/04/2030", b"13/45/2030")),
                    ("a list without its date", fund, own.replace(b"03/04/2030", b"")))
    yield "another fund's list", "SPYI", neos
    yield "another fund's list", "XYLD", gx
    yield "a list without a holding", "QQQI", ",".join(NEOS_HEAD).encode() + b"\r\n"
    yield "a list without a holding", "QYLD", f"{NAME['QYLD']}\nFund Holdings Data as of 03/04/2030\n{','.join(GLOBAL_X_HEAD)}\n".encode()


def no_lists(bad, rng):
    count = 0
    for what, fund, raw in (x for _ in range(5) for x in refused(rng)):
        count += 1
        for who, reader in (("recount", read_list), ("app", engine_list)):
            try:
                reader(fund, raw)
                bad.append(f"{what} for {fund}: the {who} reads it")
            except ValueError:
                pass
            except Exception as e:                                                               # the definition says ValueError
                bad.append(f"{what} for {fund}: the {who} stops with {type(e).__name__}: {e}")
    return count


def made_up(bad):
    from gexpro import holders
    rng, tally, alone, edges, read = random.Random(20261229), Counter(), Counter(), Counter(), 0
    for i in range(CASES):
        row, side, lists, d = some_case(rng)
        mine, theirs = {}, {}
        for fund, (day, held) in lists.items():
            raw, read = written(rng, fund, day, held), read + 1
            mine[fund] = read_list(fund, raw)
            if mine[fund] != (day, together(held)):
                bad.append(f"case {i}, {fund}: this file's own reader is wrong: {mine[fund]}, written {day} {together(held)}")
            try:
                theirs[fund], same = engine_list(fund, raw)
                if same != mine[fund]:
                    bad.append(f"case {i}, the list of {fund}: recount {mine[fund]}, app {same}")
            except Exception as e:
                bad.append(f"case {i}, the list of {fund}: the app stops with {type(e).__name__}: {e}")
        judged, may = judge(row, side, mine, d), names(row, side, mine, d)
        try:
            said = holders.named(list(row), side, theirs, d)
            if not same_name(may, said, 0.00005 + 1e-9) or (said and round(said["part"], 4) != said["part"]):
                dates = {f: str(x[0]) for f, x in mine.items()}
                bad.append(f"case {i}, {row} {side} on {d}, {judged}, lists of {dates}: recount {may}, app {said}")
        except Exception as e:
            bad.append(f"case {i}, {row} {side} on {d}: the app stops with {type(e).__name__}: {e}")
        for fund, (n, fails) in judged.items():
            alone.update(fails if len(fails) == 1 else ())
            edges.update(on_edges(row, side, mine[fund][0], n, d) if len(fails) < 2 else ())
        every = {f for _, fails in judged.values() for f in fails}
        why = "no list" if not lists else "in no list" if not judged else every.pop() if len(every) == 1 else "for several reasons"
        tally["named" if may else why] += 1
        tally["equally many"] += len(may) > 1
        tally["fits"] += bool(may) and may[0]["fits"]
    few = {k: n for k, n in (*((c, alone[c]) for c in CONDITIONS), *edges.items(), ("named", tally["named"])) if n < LEAST}
    if few:
        bad.append(f"the made-up cases do not test enough: {few}")
    show = lambda c: ", ".join(f"{k} {n}" for k, n in c.most_common())
    equal, fits = tally.pop("equally many"), tally.pop("fits")
    return (f"{CASES} lines, {read} lists read, {no_lists(bad, rng)} files that are no list\n  named {tally.pop('named')} ({fits} fit the model, "
            f"{equal} with two funds equal), not named {tally.total()}: {show(tally)}\n"
            f"  one condition alone decided about a list: {show(alone)}\n  lists exactly on an edge: {show(edges)}\n ")


# ---- the contracts, from the raw chain ----------------------------------------------------------------------------------------------------
def saved_with_lines(folder):
    """The saved calculations with heavy lines from this PC's own chains, newest first."""
    for day in sorted((x for x in folder.iterdir() if x.name.isdigit()), reverse=True):
        for f in sorted(day.glob("*.json"), reverse=True):
            text = "" if f.name.endswith(".chain.json") else f.read_text(encoding="utf-8")
            s = json.loads(text) if '"heavy"' in text else {}
            h = s.get("heavy") or {}
            if (h.get("call") or h.get("put")) and s.get("provider") == "TRADIER" and s.get("capture") != "cloud":
                yield s


def calls_from(folder, start):
    """verify_tradier's calls_of for the answers saved from start on alone: a whole day has tens of thousands."""
    out, first = [], f"{start.astimezone(mc.NY):%H%M%S}" if start else ""
    for name in sorted(x for x in os.listdir(folder) if x.endswith(".gz") and x >= first):
        with gzip.open(folder / name) as f:
            h = json.loads(f.readline())
        out.append((datetime.fromisoformat(h["fetched_at"]), h["path"], h.get("params") or {}, name, h.get("status", 200) == 200))
    return out


def raw_calls(base, m, s):
    """(the raw folder, its calls) when it has the quotes and every chain the calculation was made from, else None."""
    index, _, etf = raw_chain.MARKETS[m]
    asof = datetime.fromisoformat(s["asof"])
    folder, midnight = base / "tradier_raw" / index / f"{asof.astimezone(mc.NY):%Y%m%d}", asof.astimezone(mc.NY).replace(hour=0, minute=0, second=0)
    if not folder.is_dir():
        return None
    f = s.get("forward") or {}
    used = {(sym, datetime.fromisoformat(x["expiry"]).astimezone(mc.NY).date().isoformat())
            for k, sym in (("fits", index), ("etf_fits", etf)) for x in f.get(k) or []}
    start = asof - timedelta(hours=2)
    for start in (start, None) if start > midnight else (None,):
        heads = calls_from(folder, start)
        quotes, chains = raw_chain.pass_files(folder, asof, heads)
        when = {name: t for t, _, _, name, _ in heads}
        # a far expiry is held from an earlier pass, whose own quotes must be among the calls too: hence the ten minutes
        if quotes and used <= chains.keys() and (start is None or all(when[n] >= start + timedelta(minutes=10) for n in chains.values() if n)):
            return folder, heads
    return None


def contracts_of(folder, heads, m, s):
    """(every option of the calculation with its volatility and forward, the reference price, the index strikes listed, the open interest as listed),
    as verify_tradier prices them. It returns totals only, so the options are taken where it hands them to its own move_left."""
    asof, got = datetime.fromisoformat(s["asof"]), {"open": {}}
    rows_of_chain, move_left = raw_chain.option_rows, raw_chain.move_left

    def rows(folder, chains, sym, roots, t):
        out = rows_of_chain(folder, chains, sym, roots, t)
        if t == asof:
            got["open"].update({(x["root"], x["exp"], x["k0"], x["call"]): x["oi"] for x in out[0]})
            if sym == raw_chain.MARKETS[m][0]:
                got["listed"] = sorted(out[1])
        return out

    def move(use, ref, t):
        got.update(use=use, ref=ref)
        return move_left(use, ref, t)
    with mock.patch.multiple(raw_chain, option_rows=rows, move_left=move, calls_of=lambda _: heads):
        raw_chain.recount_forward(folder, m, asof, s)
    return got["use"], got["ref"], got["listed"], got["open"]


def modeled(x, ref):
    """The modeled gamma of one option in dollars for 1%: calls count up, puts down."""
    c, sv = x["fit"]["c"], x["iv"] * math.sqrt(x["t"])
    f = c * ref
    d1 = math.log(f / x["k"]) / sv + sv / 2
    gamma = x["fit"]["df"] * c * c * math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi) / (f * sv)
    return (1 if x["call"] else -1) * x["oi"] * x["m"] * gamma * ref * ref / 100


def places(use, listed):
    """{index strike: the options that stand at it}: an ETF's at the nearest listed one, within three quarters of the usual step, else at its own price."""
    steps, out = sorted(b - a for a, b in zip(listed, listed[1:])), {}
    for x in use:
        near = min(listed, key=lambda z: abs(z - x["k"])) if x["k"] != x["k0"] else x["k"]
        out.setdefault(round(near if abs(near - x["k"]) <= 0.75 * steps[len(steps) // 2] else x["k"], 2), []).append(x)
    return out


def parts_of(at, strikes, side, ref):
    """{(root, settles, strike): its part of the line's own side}: calls and puts together first, then those with the line's sign."""
    nets = Counter()
    for k in {round(k, 2) for k in strikes}:
        for x in at.get(k, ()):
            nets[x["root"], x["exp"], x["k0"]] += modeled(x, ref)
    own = {k: abs(v) for k, v in nets.items() if v and (v > 0) == (side == "call")}
    return {k: v / math.fsum(own.values()) for k, v in own.items()}


def contracts(bad, base, found):
    """Fills found with [(market, side, place, the largest contract as recounted, as saved, the futures day)] for the names after it."""
    says = []
    for m in ("NQ", "ES"):
        folder, tried = base / "snapshots" / f"{m}-TRADIER", 0
        for s in saved_with_lines(folder) if folder.is_dir() else ():
            raw, tried = raw_calls(base, m, s), tried + 1
            if raw or tried == 10:
                break
        else:
            raw = None
        if not raw:
            says.append(f"{m}: no calculation with heavy lines whose raw chain is here")
            continue
        use, ref, listed, there = contracts_of(*raw, m, s)
        at, d, n, close, furthest = places(use, listed), mc.shown_day(datetime.fromisoformat(s["asof"])), 0, 0, 0.0
        for side, i, line in ((side, i, x) for side in ("call", "put") for i, x in enumerate(s["heavy"][side])):
            who, app = f"{m} {side} line {i + 1} at {line['price']} of {s['asof']}", line["top"][0]
            parts, n = parts_of(at, line["strikes"], side, ref), n + 1
            theirs = app[0], datetime.fromisoformat(app[1]), float(app[2])
            best = max(parts, key=parts.get, default=None)
            if best is None or theirs not in parts or parts[best] - parts[theirs] > TOL_PART:
                bad.append(f"{who}: the largest contract: recount {best and (*best, parts[best])}, app {app}")
                continue
            close, furthest = close + (theirs != best), max(furthest, abs(parts[theirs] - app[5]))
            counts = [there.get((*theirs, call), 0) for call in (True, False)]
            if abs(parts[theirs] - app[5]) > TOL_PART:
                bad.append(f"{who}: the part of {theirs}: recount {parts[theirs]:.4f}, app {app[5]}")
            if counts[side == "put"] != app[3 + (side == "put")]:
                bad.append(f"{who}: the open interest of {theirs}: recount {counts}, app {app[3:5]}")
            found.append((who, side, [theirs[0], theirs[1].isoformat(), theirs[2], *counts, parts[theirs]], app, d))
        says.append(f"{m} {n} lines of the calculation of {s['asof'][:19]}Z from {len(use):,} contracts, parts at most {furthest:.4f} apart"
                    + (f", {close} with two largest too close to tell" if close else ""))
    return "; ".join(says)


# ---- the names, from the funds' own lists -------------------------------------------------------------------------------------------------
def newest_list(folder):
    """(file name, bytes, read_list's answer) of the newest list of a fund that can be read, else None."""
    for f in sorted(folder.glob("*.csv"), reverse=True) if folder.is_dir() else ():
        raw = f.read_bytes()
        try:
            return f.name, raw, read_list(folder.name, raw)
        except ValueError:
            pass
    return None


def fund_names(bad, base, found):
    from gexpro import holders
    folder = base / "fund_lists"
    if not folder.is_dir():
        return "no fund_lists folder on this machine yet: the contracts alone were compared"
    state = json.loads((folder / "state.json").read_text(encoding="utf-8")) if (folder / "state.json").exists() else {}
    mine, theirs, named = {}, {}, 0
    for fund in NEOS + GLOBAL_X:
        got = newest_list(folder / fund)
        if not got:
            if (state.get(fund) or {}).get("file"):
                bad.append(f"{fund}: the app read {state[fund]['file']}, the recount no list")
            continue
        name, raw, mine[fund] = got
        theirs[fund], same = engine_list(fund, raw)
        if same != mine[fund]:
            off = sorted(set(same[1].items()) ^ set(mine[fund][1].items()), key=str)
            bad.append(f"{fund} {name}: dated {mine[fund][0]}, app {same[0]}; {len(off)} options differ, the first {off[:3]}")
        said = state.get(fund) or {}
        if state and (said.get("file"), said.get("day")) != (name, mine[fund][0].isoformat()):
            bad.append(f"{fund}: the newest readable list is {name} of {mine[fund][0]}, state.json says {said.get('file')} of {said.get('day')}")
    for who, side, row, app, d in found:
        may, said = names(row, side, mine, d), holders.named(app, side, theirs, d)
        edge = abs(row[5] - 0.5) <= TOL_PART
        if not (same_name(may, said, TOL_PART) or edge and (said is None or same_name(names([*row[:5], 0.5], side, mine, d), said, 2 * TOL_PART))):
            bad.append(f"{who}: recount {may}, app {said}")
        named += bool(may)
    options = sum(len(x[1]) for x in mine.values())
    return f"{len(mine)} of {len(NEOS + GLOBAL_X)} funds' lists with {options} options read, {len(found)} lines, {named} with a name"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, default=Path(f"//localhost/C$/Users/{os.environ.get('USERNAME', '')}/AppData/Local/gexsys"))
    base, bad, found = ap.parse_args().base, [], []
    parts = [("made-up cases", made_up, ())]
    if base.is_dir():
        parts += [("contracts", contracts, (base, found)), ("names", fund_names, (base, found))]
    else:
        print("no data folder on this machine: the made-up cases alone")
    for tag, part, more in parts:
        n, t = len(bad), time.time()
        try:
            says = part(bad, *more)
        except Exception as e:                                                                   # one that stops is a difference too
            says = "stopped"
            bad.append(f"{tag}: {type(e).__name__}: {e}")
        print(f"{tag}: {says}: {len(bad) - n} different ({time.time() - t:.0f} s)", flush=True)
    print(*bad[:12], f"DIFFERENT: {len(bad)} in all, the first {min(12, len(bad))} above" if bad else "ALL MATCH", sep="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
