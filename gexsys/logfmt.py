"""One log line format for every entry point, stamped in UTC with its zone (CLAUDE.md: store UTC, display ET).

Found 1 Dec 2026: the lines carried the PC's local time with no zone. This PC runs on Central time, so a 17:01 ET
event read as "16:01" and misled a diagnosis by an hour."""
from __future__ import annotations

import json
import logging
import time

from .providers.base import without_logins


class UtcFormatter(logging.Formatter):
    converter = time.gmtime

    def format(self, record) -> str:
        """One JSON object a line. Until 23 Dec 2026 the text was pasted in as it was: a quote in an alert, or an error's
        trace on the lines below, left more than half of the log unreadable as JSON."""
        out = {"t": self.formatTime(record), "lvl": record.levelname, "log": record.name, "msg": without_logins(record.getMessage())}
        if record.exc_info:
            out["exc"] = without_logins(self.formatException(record.exc_info))
        return json.dumps(out, ensure_ascii=False, separators=(",", ":"))

    def formatTime(self, record, datefmt=None) -> str:     # noqa: N802 - logging's own name
        del datefmt                                         # logging passes it; this format is fixed (UTC, ms, Z)
        return time.strftime("%Y-%m-%dT%H:%M:%S", self.converter(record.created)) + f".{int(record.msecs):03d}Z"


def basic(level: int) -> None:
    """logging.basicConfig with the UTC format on its handler."""
    logging.basicConfig(level=level)
    for h in logging.getLogger().handlers:
        h.setFormatter(UtcFormatter())
