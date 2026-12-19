"""Candidate second sources for the Screener's earnings dates (upgrade plan Phase 5, owner's decision 4 at STOP 2):
does each answer from GitHub's servers, free and without a key, and do its dates agree with Nasdaq.com's calendar?
Prints the HTTP status, the time taken, a raw sample, and one row per stock with every source's next date.
Runs ONLY on GitHub (.github/workflows/probe.yml): research, nothing is kept. This PC never asks api.nasdaq.com.
Not listed: sources behind a bot check (Zacks, EarningsWhispers, MarketBeat) and ones that need a key or a login
token (Yahoo's quote endpoint answers 401 without one)."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

if os.environ.get("GITHUB_ACTIONS") != "true":
    sys.exit("probe_earnings runs on GitHub only")

NY = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (INTRAQ source probe)", "Accept": "*/*"}
# the Screener's stocks on 19 Dec 2026 (the top 15 of each index), plus NFLX and COST; BRK-B as Yahoo writes it
SYMS = ["AAPL", "AMD", "AMZN", "ASML", "AVGO", "BRK-B", "CSCO", "GOOG", "GOOGL", "JPM", "LLY", "META", "MSFT", "MU",
        "NVDA", "SPCX", "TSLA", "WMT", "NFLX", "COST"]
dot = lambda s: s.replace("-", ".")                     # BRK.B at TradingView, CNBC and Robinhood
NASDAQ = "https://api.nasdaq.com/api/calendar/earnings?date={d}"
TV = "https://scanner.tradingview.com/america/scan"
CNBC = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols={s}&requestMethod=itv"
        "&noform=1&partnerId=2&fund=1&exthrs=1&output=json&events=1")
RH = "https://api.robinhood.com/marketdata/earnings/?symbol={s}"
PAGES = [("Finviz quote page (HTML, one per stock)", "https://finviz.com/quote.ashx?t=AAPL"),
         ("Stockanalysis stock page (HTML, one per stock)", "https://stockanalysis.com/stocks/aapl/"),
         ("Yahoo earnings calendar page (HTML)", "https://finance.yahoo.com/calendar/earnings?symbol=AAPL")]


def fetch(url, body=None):
    h = dict(UA)
    data = None
    if body is not None:
        data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
    t = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace"), time.time() - t
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300], time.time() - t
    except Exception as e:
        return None, f"{type(e).__name__}: {e}", time.time() - t


def head(name, url, st, body, dt):
    print(f"==== {name}: {url[:140]}\nstatus {st} in {dt:.1f}s, {len(body)} chars\n{body[:500]}")


rows = {s: {} for s in SYMS}

# 0. Why does Nasdaq.com time out from GitHub for the app (probe_sources, 18-19 Dec) and not for this probe? The same
#    request with each header set, interleaved, three rounds; the app's own header dicts are imported, not copied.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from feeds import drivers, weekinfo  # noqa: E402
HEADER_SETS = [("app: feeds.weekinfo.UA (Chrome)", weekinfo.UA), ("app: feeds.drivers.UA (Chrome)", drivers.UA),
               ("short UA + Accept */*", UA), ("short UA + Accept application/json", {**UA, "Accept": "application/json"}),
               ("Chrome UA + Accept */*", {"User-Agent": weekinfo.UA["User-Agent"], "Accept": "*/*"}),
               ("short UA alone", {"User-Agent": UA["User-Agent"]})]
probe_day = (today + timedelta(days=(7 - today.weekday()) % 7 or 7)).isoformat()      # next Monday
print(f"==== Nasdaq.com headers test, {NASDAQ.format(d=probe_day)}")
for rnd in range(3):
    for name, hdr in HEADER_SETS:
        t = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(NASDAQ.format(d=probe_day), headers=hdr), timeout=20) as r:
                res = f"status {r.status}, {len(r.read())} bytes"
        except Exception as e:
            res = f"FAILED {type(e).__name__}: {e}"
        print(f"round {rnd + 1}  {name:38} {time.time() - t:5.1f}s  {res}   headers={sorted(hdr)}")

# 1. Nasdaq.com (the source in use): every weekday of the next 75 days, the stocks above that it lists
today = date.today()
days = [today + timedelta(days=i) for i in range(76) if (today + timedelta(days=i)).weekday() < 5]
ok = fail = 0
with ThreadPoolExecutor(6) as ex:                       # six at a time: a 30 s timeout each still ends in minutes
    answers = list(ex.map(lambda d: fetch(NASDAQ.format(d=d.isoformat())), days))
for i, (d, (st, body, dt)) in enumerate(zip(days, answers)):
    if i == 0:
        head("Nasdaq.com earnings calendar (in use)", NASDAQ.format(d=d.isoformat()), st, body, dt)
    if st != 200:
        fail += 1
        continue
    ok += 1
    for r in (json.loads(body).get("data") or {}).get("rows") or []:
        s = (r.get("symbol") or "").replace(".", "-")
        if s in rows:
            rows[s]["nasdaq"] = f'{d.isoformat()} {r.get("time")}'
print(f"Nasdaq.com: {ok} days answered, {fail} failed, of {len(days)}")

# 2. TradingView's public screener endpoint: one POST for every stock
cols = ["name", "exchange", "earnings_release_next_date", "earnings_release_next_time", "earnings_publication_type_next_fq"]
body = {"filter": [{"left": "name", "operation": "in_range", "right": [dot(s) for s in SYMS]},
                   {"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]}],
        "markets": ["america"], "columns": cols, "range": [0, 100]}
st, raw, dt = fetch(TV, body)
head("TradingView screener (POST)", TV, st, raw, dt)
if st == 200:
    for r in json.loads(raw).get("data") or []:
        d = dict(zip(cols, r["d"]))
        s = d["name"].replace(".", "-")
        if s in rows and d.get("earnings_release_next_date"):
            at = datetime.fromtimestamp(d["earnings_release_next_date"], NY)
            rows[s]["tv"] = f'{at:%Y-%m-%d %H:%M} t{d.get("earnings_release_next_time")} p{d.get("earnings_publication_type_next_fq")}'

# 3. CNBC's quote service: one GET for every stock, "(est)" marks an estimate, B/A before or after the session
url = CNBC.format(s="%7C".join(dot(s) for s in SYMS))
st, raw, dt = fetch(url)
head("CNBC quote service", url, st, raw, dt)
if st == 200:
    for q in json.loads(raw)["FormattedQuoteResult"]["FormattedQuote"]:
        e = q.get("EventData") or {}
        s = q.get("symbol", "").replace(".", "-")
        if s in rows and e.get("next_earnings_date"):
            rows[s]["cnbc"] = f'{e["next_earnings_date"]} {e.get("announce_time")}'

# 4. Robinhood's public earnings list: one GET per stock, "verified" marks a confirmed date
times = []
with ThreadPoolExecutor(6) as ex:
    answers = list(ex.map(lambda s: fetch(RH.format(s=dot(s))), SYMS))
for i, (s, (st, raw, dt)) in enumerate(zip(SYMS, answers)):
    url = RH.format(s=dot(s))
    times.append(dt)
    if i == 0:
        head("Robinhood earnings list", url, st, raw, dt)
    if st != 200:
        rows[s]["rh"] = f"HTTP {st}"
        continue
    up = [e for e in json.loads(raw).get("results") or [] if (e.get("report") or {}).get("date", "") >= today.isoformat()]
    if up:
        r = up[0]["report"]
        rows[s]["rh"] = f'{r["date"]} {r.get("timing")} verified={r.get("verified")}'
print(f"Robinhood: {len(SYMS)} requests, slowest {max(times):.1f}s")

for name, url in PAGES:
    st, raw, dt = fetch(url)
    print(f"==== {name}: status {st} in {dt:.1f}s, {len(raw)} chars, 'Earnings' in page: {'Earnings' in raw}")

print("\n==== next earnings date by source (ET)")
for s in SYMS:
    r = rows[s]
    print(f'{s:6} nasdaq={r.get("nasdaq", "-"):32} tv={r.get("tv", "-"):26} cnbc={r.get("cnbc", "-"):18} rh={r.get("rh", "-")}')
