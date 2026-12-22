"""The VIX curve: 9-day, 30-day and 3-month implied volatility, and VVIX (the vol of VIX).

Yahoo's chart API, delayed; every value keeps its own time. A ratio of a shorter to a longer one above 1 is "inverted"
(the near term is priced as the riskier part), otherwise "normal". There are no other bands. VVIX is a level only.
"""
from __future__ import annotations

import json
import math
import urllib.parse
from datetime import datetime, timezone
from typing import Callable, Optional

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"
SYMBOLS = (("9D", "^VIX9D"), ("30D", "^VIX"), ("3M", "^VIX3M"), ("VVIX", "^VVIX"))
SAME_S = 15 * 60                     # values further apart than this are not one moment


def parse(raw: bytes) -> dict:
    m = json.loads(raw)["chart"]["result"][0]["meta"]
    v, t = float(m["regularMarketPrice"]), int(m["regularMarketTime"])
    if not math.isfinite(v) or v <= 0 or t <= 0:
        raise ValueError(f"no usable value ({v}, {t})")
    return {"value": v, "time": datetime.fromtimestamp(t, timezone.utc).isoformat()}


def fetch(read: Callable[[str], bytes], prev: Optional[dict]) -> dict:
    """{"values": {key: {"value", "time"}}, "failed": [keys]}: an index that did not answer keeps its last value and its
    own time, and is named."""
    values, failed, why = dict((prev or {}).get("values") or {}), [], None
    for key, sym in SYMBOLS:
        try:
            values[key] = parse(read(URL.format(sym=urllib.parse.quote(sym))))
        except Exception as e:                          # noqa: BLE001
            failed.append(key)
            why = e
    if len(failed) == len(SYMBOLS):
        raise ValueError(f"no index answered ({type(why).__name__}: {why})")
    return {"values": values, "failed": failed}


def curve(data: Optional[dict]) -> Optional[dict]:
    v = (data or {}).get("values") or {}
    if not v:
        return None

    def ratio(a: str, b: str) -> Optional[dict]:
        if a not in v or b not in v:
            return None
        r = v[a]["value"] / v[b]["value"]
        return {"ratio": round(r, 4), "state": "inverted" if r > 1 else "normal"}
    times = [datetime.fromisoformat(x["time"]) for x in v.values()]
    return {"values": {k: v.get(k) for k, _ in SYMBOLS}, "r_9d_30d": ratio("9D", "30D"), "r_30d_3m": ratio("30D", "3M"),
            "asof": max(times).isoformat(), "same_minute": (max(times) - min(times)).total_seconds() <= SAME_S,
            "failed": (data or {}).get("failed") or []}
