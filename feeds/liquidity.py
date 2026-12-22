"""Net liquidity: the Fed's balance sheet less the Treasury's cash account and the Fed's overnight reverse repo.

  WALCL   Fed total assets, $ millions, each Wednesday, out Thursday 4:30 PM ET (FRED; it refuses this PC, so the local app
          reads the hosted build's copy)
  TGA     the Treasury General Account's closing balance, $ millions, each business day, out the next one (Treasury DTS; the
          closing balance's own row keeps its figure in the column "open_today_bal")
  RRP     overnight reverse repo accepted, dollars, each business day at 1:15 PM ET (NY Fed)
  net     WALCL - TGA - RRP in $ billions, each term at its newest date and shown with it
  week    net minus the net of each term's value 7 days before its own date (the last one before that when that day has none)
"""
from __future__ import annotations

import csv
import io
import json
import math
from datetime import date, timedelta
from typing import Optional

WALCL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=WALCL"
RRP = "https://markets.newyorkfed.org/api/rp/reverserepo/all/results/lastTwoWeeks.json"
TGA = ("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/operating_cash_balance"
       "?filter=record_date:gte:{since}&sort=-record_date&page[size]=100")
TGA_ROW = "Treasury General Account (TGA) Closing Balance"
GAP = 4                              # a week-ago value may be this many days older than 7 (a long weekend), no more


def _series(rows: dict, what: str) -> list:
    out = [[d, v] for d, v in sorted(rows.items()) if math.isfinite(v)]
    if not out:
        raise ValueError(f"no {what} values")
    return out[-15:]


def parse_walcl(raw: bytes) -> list:
    rows = {}
    for r in csv.reader(io.StringIO(raw.decode("utf-8-sig"))):
        try:
            rows[date.fromisoformat(r[0]).isoformat()] = float(r[1]) / 1e3
        except (IndexError, ValueError):                # the header, and FRED's "." for no value
            continue
    return _series(rows, "WALCL")


def parse_tga(raw: bytes) -> list:
    rows = {}
    for r in json.loads(raw)["data"]:
        if r.get("account_type") == TGA_ROW:
            try:
                rows[date.fromisoformat(r["record_date"]).isoformat()] = float(r["open_today_bal"]) / 1e3
            except (KeyError, TypeError, ValueError):   # "null": not filled yet
                continue
    return _series(rows, "TGA closing balance")


def parse_rrp(raw: bytes) -> list:
    rows: dict = {}
    for r in json.loads(raw)["repo"]["operations"]:
        if r.get("operationType") == "Reverse Repo" and r.get("term") == "Overnight" and r.get("totalAmtAccepted") is not None:
            d = date.fromisoformat(r["operationDate"]).isoformat()
            rows[d] = rows.get(d, 0.0) + float(r["totalAmtAccepted"]) / 1e9
    return _series(rows, "reverse repo")


def _week_ago(series: list) -> Optional[list]:
    day = date.fromisoformat(series[-1][0]) - timedelta(days=7)
    back = [x for x in series if day - timedelta(days=GAP) <= date.fromisoformat(x[0]) <= day]
    return back[-1] if back else None


def net(walcl: Optional[list], tga: Optional[list], rrp: Optional[list]) -> dict:
    """{"terms": {key: {"value", "date", "prev", "prev_date"} or None}, "net", "change"} in $ billions. A missing term leaves
    net empty; a missing week-ago value leaves the change empty."""
    terms = {}
    for k, s in (("walcl", walcl), ("tga", tga), ("rrp", rrp)):
        p = _week_ago(s) if s else None
        terms[k] = {"value": round(s[-1][1], 3), "date": s[-1][0], "prev": round(p[1], 3) if p else None, "prev_date": p[0] if p else None} if s else None
    t, full = terms, all(terms.values())
    now = t["walcl"]["value"] - t["tga"]["value"] - t["rrp"]["value"] if full else None
    was = t["walcl"]["prev"] - t["tga"]["prev"] - t["rrp"]["prev"] if full and all(x["prev"] is not None for x in t.values()) else None
    return {"terms": terms, "net": None if now is None else round(now, 3), "change": None if was is None else round(now - was, 3)}
