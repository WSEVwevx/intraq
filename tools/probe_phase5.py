"""Phase 5 News sources (upgrade plan v2): raw samples fetched from GitHub's servers, for the owner to see before any
code. Research only, on branch probe-phase5; never merged. Prints status, size and the rows each item would use."""
import csv
import io
import json
import os
import re
import sys
import urllib.request
from datetime import date, timedelta

if os.environ.get("GITHUB_ACTIONS") != "true":
    sys.exit("probe_phase5 runs on GitHub only")

BROWSER = {"User-Agent": "Mozilla/5.0 (INTRAQ source probe)", "Accept": "*/*"}
HONEST = {"User-Agent": "Mozilla/5.0 (INTRAQ market dashboard)", "Accept": "application/json"}   # = feeds.drivers.HONEST


def get(name, url, headers=BROWSER):
    print(f"==== {name}: {url}")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
            body = r.read()
            print("status", r.status, "type", r.headers.get("Content-Type"), "bytes", len(body))
            return body
    except Exception as e:
        print("FAILED", type(e).__name__, e)
        return None


Y = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=5d&interval=1d"
for s in ("^VIX9D", "^VIX", "^VIX3M", "^VVIX"):
    b = get("Yahoo " + s, Y.format(s.replace("^", "%5E")))
    if b:
        r = json.loads(b)["chart"]["result"][0]
        m = r["meta"]
        print("meta", {k: m.get(k) for k in ("symbol", "regularMarketPrice", "regularMarketTime", "chartPreviousClose",
                                              "exchangeTimezoneName", "dataGranularity")})
        print("closes", list(zip(r.get("timestamp", [])[-3:], r["indicators"]["quote"][0]["close"][-3:])))

for d in ("2026-12-10", "2026-12-11", "2026-12-18", "2026-12-19", "2026-12-22", "2026-12-23", "2026-12-24"):
    b = get("Nasdaq economic events " + d, f"https://api.nasdaq.com/api/calendar/economicevents?date={d}", HONEST)
    if b:
        rows = ((json.loads(b).get("data") or {}).get("rows")) or []
        us = [r for r in rows if r.get("country") == "United States"]
        print("rows", len(rows), "US", len(us), "keys", sorted(rows[0]) if rows else None)
        for r in us:
            print("  ", json.dumps({k: r.get(k) for k in ("gmt", "eventName", "actual", "consensus", "previous")}))

b = get("TreasuryDirect auctioned 200 days", "https://www.treasurydirect.gov/TA_WS/securities/auctioned?format=json&days=200")
if b:
    rows = json.loads(b)
    print("rows", len(rows))
    for r in rows:
        if r["securityType"] != "Bill":
            print("  ", r["securityType"], r["securityTerm"], r["originalSecurityTerm"], r["competitiveAuctionCloseDate"][:10],
                  r["competitiveAuctionCloseTime"], "btc", r["bidToCoverRatio"], "hy", r["highYield"], "aahy",
                  r["allottedAtHighYieldPercentage"], "tips", r.get("tips"), "frn", r.get("floatingRate"),
                  "upd", r["updatedTimestamp"])
b = get("TreasuryDirect upcoming", "https://www.treasurydirect.gov/TA_WS/securities/upcoming?format=json")
if b:
    for r in json.loads(b):
        print("  ", r["securityType"], r["securityTerm"], r["competitiveAuctionCloseDate"][:10], r["competitiveAuctionCloseTime"],
              "amt", r["offeringAmount"], "reopening", r["reopening"], "tips", r.get("tips"), "frn", r.get("floatingRate"))

b = get("NY Fed reverse repo", "https://markets.newyorkfed.org/api/rp/reverserepo/all/results/lastTwoWeeks.json")
if b:
    for r in json.loads(b)["repo"]["operations"][:3]:
        print("  ", r["operationDate"], r["term"], r["totalAmtAccepted"], r["acceptedCpty"], r["lastUpdated"])
ago = (date.today() - timedelta(days=14)).isoformat()
b = get("Treasury DTS operating cash", "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/"
        f"operating_cash_balance?filter=record_date:gte:{ago}&sort=-record_date&page[size]=12")
if b:
    for r in json.loads(b)["data"]:
        print("  ", r["record_date"], r["account_type"], "open_today_bal", r["open_today_bal"])
b = get("FRED WALCL", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=WALCL")
if b:
    print("  last rows", list(csv.reader(io.StringIO(b.decode())))[-4:])

for n, u in (("Fed speeches RSS", "https://www.federalreserve.gov/feeds/speeches.xml"),
             ("Fed monetary policy RSS", "https://www.federalreserve.gov/feeds/press_monetary.xml")):
    b = get(n, u)
    if b:
        for it in re.findall(r"<item>(.*?)</item>", b.decode("utf-8-sig", "replace"), re.S)[:4]:
            t = re.search(r"<title>(.*?)</title>", it, re.S)
            p = re.search(r"<pubDate>(.*?)</pubDate>", it, re.S)
            print("  ", t and t.group(1).strip(), "|", p and p.group(1))
b = get("Fed FOMC calendar", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
if b:
    h = b.decode("utf-8-sig", "replace")
    for y in ("2026", "2027"):
        i = h.find(f"{y} FOMC Meetings")
        j = h.find("FOMC Meetings", i + 20)
        seg = h[i:j if j > 0 else None]
        print("  ", y, re.findall(r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?fomc-meeting__date[^>]*>([^<]+)<', seg, re.S))
