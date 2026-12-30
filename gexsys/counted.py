"""The 5-minute futures candles the reaction counts are made on (gexsys/service.py _stats, session.reaction_stats): the ones this PC has kept,
the free source's newest over them, and where that is late or has a hole, candles made of this PC's own live feed."""
from __future__ import annotations

import json
import logging
import statistics
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from . import atomic
from .heatmap import _fetch, contract_bars, kept_bars, merge_bars
from .own_minutes import BESIDE

log = logging.getLogger("gexsys.counted")
UNSENT_S = 900         # a candle Yahoo has not sent this long after its end is made of the feed's minutes: its own come about 11 minutes late
OWN_DAYS = 13          # and kept this long: a day more than the counts go back
_OWN = threading.Lock()                      # a market's workers count at the same time (own_bars)


def own_bars(root: Path, market: str) -> Path:
    """The candles made of this PC's own feed because Yahoo had not sent them: [open time, open, high, low, close, 0, when it was made, when
    Yahoo's own was there and took its place or None]. The feed's prices stay on this PC, and so does this file."""
    return Path(root) / "quant" / f"own-bars-{market}.json"


def made_bars(minutes: list, bar_s: int = 300) -> list:
    """The candles of which the feed heard every minute from its start to its end; without a volume."""
    bars: dict = {}
    for m in minutes:
        if m[5]:
            bars.setdefault(m[0] - m[0] % bar_s, []).append(m)
    return [[t, b[0][1], max(m[2] for m in b), min(m[3] for m in b), b[-1][4], 0] for t, b in sorted(bars.items()) if len(b) == bar_s // 60]


def _with_own(root: Path, market: str, bars: list, feed: Callable[[str, float], list], now: datetime) -> list:
    """The candles, with those Yahoo has not sent UNSENT_S after their end made of the feed's minutes: the last ones before midnight ET come
    hours late, one after it never does, and on 30 Dec 2026 none came for hours, so the touches of an afternoon were in no count. Only
    while the feed's closes are those of Yahoo's to within BESIDE. What was made is kept with its times: a count can be made again
    from the candles it had (tools/verify_greeks.py as_of)."""
    path, have, at = own_bars(root, market), {b[0]: b for b in bars}, now.timestamp()
    try:
        made = made_bars(feed(market, at - 2 * 86400))
    except Exception as e:                   # noqa: BLE001 - the counts go on with the others
        log.info("reaction counts %s: no candles of the feed (%s: %s)", market, type(e).__name__, e)
        made = []
    beside = [abs(b[4] / have[b[0]][4] - 1) for b in made if b[0] in have][-12:]
    if beside and statistics.median(beside) > BESIDE:
        made = []
    with _OWN:
        try:
            was = {b[0]: b for b in json.loads(path.read_text(encoding="utf-8"))}
        except (OSError, ValueError):
            was = {}
        own = {t: [*b[:7], b[7] or (round(at, 3) if t in have else None)] for t, b in was.items() if t >= at - OWN_DAYS * 86400}
        own |= {b[0]: [*b, round(at, 3), None] for b in made if b[0] not in have and b[0] not in own and b[0] + 300 + UNSENT_S <= at}
        if own != was:
            try:
                atomic.write_text(path, json.dumps([own[t] for t in sorted(own)]))
            except OSError as e:
                log.info("reaction counts %s: the feed's candles are not kept (%s)", market, e)
    return sorted(bars + [b[:6] for t, b in own.items() if t not in have])


def counted_bars(root: Path, market: str, now: datetime, fetch=_fetch, feed: Optional[Callable[[str, float], list]] = None) -> list:
    """The 5-minute candles the reaction counts are made on (service.py _stats): the kept ones with the source's answer of now over them.
    The answer alone goes back five dates, and in the first hours of 29 Dec 2026 it lacked the evening's last hour: the call wall's
    touches there were in no count. Without a kept file (the hosted build) a month is asked for (contract_bars). feed(market, since): this
    PC's own minutes, for the candles the source is late with (_with_own)."""
    try:
        held = json.loads(kept_bars(root, market).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        held = []
    try:
        bars = merge_bars(held, contract_bars(market, "5m", held, now, fetch), now.timestamp())
    except Exception as e:                   # noqa: BLE001 - the kept ones still serve
        if not held:
            raise
        log.info("reaction counts %s: the kept candles alone (%s: %s)", market, type(e).__name__, e)
        bars = held
    return _with_own(root, market, bars, feed, now) if feed else bars
