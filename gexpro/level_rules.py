"""The register of rules: every rule that says what price did at a level. Look here first when two pages count the same level
differently, or before writing another rule.

The rules differ because their questions differ: where the day closed, what the first hour did, whether a trade there would have
been right. None is a mistake of another. This file judges nothing and imports nothing: it only says, for each rule

  words      what it asks, as a trader would say it. "Move" is the expected move of the day, frozen with the plan
  fn         "file:function", the one place it is decided
  decided    the day the rule was fixed; its numbers have not changed since
  version    its written definition in studies/ and since when the code follows it; None: the code alone is the rule
  constants  its numbers by the names they have in that file. "name()": numbers written inside that function; "rules.": in the definition
  prices     what is held against the level, and how the level is brought to those prices
  kind       one of KINDS
  used_by    {file: what it does with the answer}. A new file that calls the rule has to be named here
  copies     {"file:function": why it exists}. "Recount" is a check that must share no code; every other one gives the same answer

tests/test_level_rules.py holds all of it against the code: the names, the numbers, who calls what, eight made-up days with each
rule's answer, and the copies. It finds a file that calls a rule's function without being named here. It cannot find a rule written
out by hand in another file: whoever writes one adds it here.

Not in here: where a level is and when it moves (gexsys/steady.py keeps a wall or a name until another is clearly stronger); alerts,
which only say that price is at a level now (dashboard/js/alerts.js, the TradingView indicator); trades made on top of a rule
(gexpro/rules.py on "hour", gexpro/heavy_trial.py on "visit").
"""
from __future__ import annotations

KINDS = {
    "graded": "decided after the close and saved with the session; a corrected price adds a correction, the saved grade stays",
    "registered": "written down in studies/ before its sessions; a change needs a new version",
    "live": "decided minute by minute while the futures trade",
    "shown": "counted again from saved prices for each answer; nothing of it is saved as a grade",
}

INDEX_DAY = "the index's high, low and close of the cash session; the level in index points"
AT_PLAN = "at the futures / index ratio frozen with the plan"

RULES = {
    "close": {
        "words": "A wall was touched when the session came within 5% of the move of it. It held when the session closed on its near side, "
                 "or on it. A wall that price was already past when the plan was made is not counted.",
        "fn": "trackrecord/score.py:_wall", "decided": "2026-10-23", "version": None,
        "constants": {"TOUCH": 0.05},
        "prices": INDEX_DAY,
        "kind": "graded",
        "used_by": {
            "trackrecord/component.py": "grades the hosted record and, through its subclasses, the Tradier and OCC ones after the close",
            "trackrecord/occ_series.py": "grades the days of the OCC estimate that were filled in later",
            "trackrecord/joined.py": "Alpha Ledger: counts the grades, live and rebuilt sessions apart",
            "trackrecord/tradier_series.py": "Alpha Ledger: Tradier against the OCC estimate",
            "briefings/morning.py": "NY AM brief: how often walls held in sessions of this regime",
            "gexpro/level_days.py": "the record of a level and day, beside the other rules' answers: the sentence on Quant, Director and the Edge tests that leads from this count to theirs",
            "dashboard/js/ledger.js": "Alpha Ledger: walls held at the close, and the session log",
            "dashboard/js/levels.js": "Past levels: held, broke or not reached",
        },
        "copies": {
            "gexpro/flow_study.py:wall_outcomes": "the dealer-sign test (studies/positioning_v2.json) asks it from 11:00 AM ET on; a running "
                                                  "test keeps its code. It does not ask on which side of price the wall stood",
            "trackrecord/backtest.py:level_table": "the same question for plain prices over years of index days, as shares of the move: "
                                                   "what any price scores",
            "trackrecord/backtest.py:wall_baseline": "looks up in that table the plain price as far away as each touched wall",
            "trackrecord/wall_slip.py:level_table": "the touch only, for the plain prices of the rule \"slip\"",
            "tools/verify_alpha.py:my_counts": "recount of Alpha Ledger's headline",
            "tools/verify_edge.py:chains_against": "recount of Tradier against the OCC estimate",
        },
    },
    "crossed": {
        "words": "Zero gamma was traded through when it lay between the session's low and high. A gap over it at the open does not count.",
        "fn": "trackrecord/score.py:grade", "decided": "2026-10-23", "version": None,
        "constants": {},
        "prices": INDEX_DAY,
        "kind": "graded",
        "used_by": {
            "trackrecord/component.py": "grades the hosted record and, through its subclasses, the Tradier and OCC ones after the close",
            "trackrecord/occ_series.py": "grades the days of the OCC estimate that were filled in later",
            "trackrecord/joined.py": "Alpha Ledger: counts the grades",
            "gexpro/level_days.py": "the record of a level and day, beside the other rules' answers: what the check of the pages reads",
            "dashboard/js/ledger.js": "Alpha Ledger: how often zero gamma was traded through",
        },
        "copies": {},
    },
    "first": {
        "words": "The first time after the 9:30 open that price comes within 1% of the move of a level, from the side the open was on. Then "
                 "where price stands 5, 15 and 60 minutes later: back by a quarter of the move usual in that time is a bounce, past the "
                 "level by as much a break, else a stall. A level at the open has no side and is left out.",
        "fn": "trackrecord/reactions.py:react", "decided": "2026-11-09", "version": None,
        "constants": {"TOUCH": 0.01, "MOVE": 0.25, "HORIZONS": (5, 15, 60)},
        "prices": f"the futures' 1-minute highs and lows for the touch, closes for the rest; the level {AT_PLAN} (plans before "
                  "28 Dec 2026: at the ratio of the first 9:30 prices)",
        "kind": "shown",
        "used_by": {
            "trackrecord/component.py": "the hosted record's reactions",
            "trackrecord/joined.py": "Alpha Ledger's reactions, and each day's levels with their first touch",
            "gexpro/level_days.py": "the record of a level and day, beside the other rules' answers: what the check of the pages reads",
            "dashboard/js/ledger.js": "Alpha Ledger: levels against random strikes, and what each day's levels did 15 minutes after their first touch",
            "dashboard/js/director.js": "Director's record: Bounced, 60 min later",
        },
        "copies": {
            "dashboard/js/cockpit-ladder.js:ckTouches": "the rule \"page\": the page needs it before the session's minutes are saved",
            "tools/verify_alpha.py:my_touch": "recount",
        },
    },
    "page": {
        "words": "The rule \"first\" at 15 minutes, on the page while the session runs: the first touch, then bounce, break or stall, and "
                 "\"pending\" until 15 minutes are over.",
        "fn": "dashboard/js/cockpit-ladder.js:ckTouches", "decided": "2026-12-09", "version": None,
        "constants": {"CK_TOUCH": 0.01, "CK_MOVE": 0.25, "CK_HZ": 15},
        "prices": "the futures' 1-minute candles on the page; the levels of the open in futures prices",
        "kind": "live",
        "used_by": {"dashboard/js/cockpit-ladder.js": "the rule itself",
                    "dashboard/js/cockpit.js": "Cockpit's day and level list, only where the level watch (\"visit\") has no answer"},
        "copies": {},
    },
    "slip": {
        "words": "The touch of the rule \"close\". The wall held when the session never went more than 5% of the move past it, wherever it "
                 "closed.",
        "fn": "trackrecord/wall_slip.py:through", "decided": "2026-12-23", "version": "studies/wall_slip/v1.json",
        "constants": {"SLIP": 0.05},
        "prices": INDEX_DAY,
        "kind": "registered",
        "used_by": {
            "trackrecord/joined.py": "Alpha Ledger: the second reading of the graded walls",
            "trackrecord/backtest.py": "what plain prices score under it",
            "dashboard/js/ledger.js": "Alpha Ledger: walls held to within 5% of the expected move, and the hover in the session log",
        },
        "copies": {"tools/verify_alpha.py:my_slips": "recount"},
    },
    "hour": {
        "words": "The first time after the 9:30 open that price comes within 5% of the move of a level. It turned (\"reject\") when price "
                 "gets back by four times that before a minute closes 5% past the level; such a close first is a break; neither within 60 "
                 "minutes a stall. A level that price jumped over before the open is not counted, and of levels at one price only one is.",
        "fn": "gexpro/reaction_lab.py:classify", "decided": "2026-11-18", "version": "studies/level_reaction/v2.json",
        "constants": {"tol_of()": (2, 0.05), "classify()": (60,), "rules.k": 4, "rules.tick": {"NQ": 0.25, "ES": 0.25}},
        "prices": "the futures' 1-minute highs, lows and closes; the level at the ratio of the first 9:30 prices",
        "kind": "registered",
        "used_by": {
            "gexpro/studies.py": "Alpha Ledger, Edge tests: each level type against random levels",
            "gexpro/slot_study.py": "the same from a later half hour on; a level already reached that day is left out",
            "gexpro/splits.py": "the same by volatility, news and expiry days",
            "gexpro/rules.py": "the tested trading rule goes in at this touch",
            "gexpro/level_days.py": "the record of a level and day, beside the other rules' answers: why its count of a wall differs from the grade's",
            "gexsys/quant/edge.py": "Quant, Edge lab: the rows of the two walls",
            "dashboard/js/ledger.js": "Alpha Ledger, Edge tests: the tables",
            "dashboard/js/levels.js": "Levels: the badge beside a level",
            "dashboard/js/quant.js": "Quant, Edge lab",
        },
        "copies": {"tools/verify_edge.py:judge": "recount"},
    },
    "expiry_hour": {
        "words": "The first time after the 9:30 open that price comes within 1% of the move of one of the first expiry's three heaviest call "
                 "or put strikes. It held when price went no more than 5% of the move past it in the 60 minutes after. With less than 60 "
                 "minutes to the close the touch is late and not counted.",
        "fn": "gexpro/registered.py:reach", "decided": "2026-12-24", "version": "studies/first_expiry_levels/v2.json",
        "constants": {"FE_TOUCH": 0.01, "FE_SLIP": 0.05, "FE_HOLD": 60},
        "prices": f"the futures' 1-minute highs and lows; the level {AT_PLAN}",
        "kind": "registered",
        "used_by": {
            "gexpro/studies.py": "Alpha Ledger, Edge tests: a running test, counts only until it has its minimum",
            "dashboard/js/ledger.js": "Alpha Ledger, Edge tests: the running tests",
        },
        "copies": {"tools/verify_registered.py:react": "recount"},
    },
    "overshoot": {
        "words": "How far price runs past a level in the 30 minutes from its first touch (within 2% of the move) in a half hour, against a "
                 "price as far away on the other side. A distance, no held or broke.",
        "fn": "gexpro/registered.py:lo_past", "decided": "2026-12-24", "version": "studies/level_overshoot/v1.json",
        "constants": {"LO_NEAR": 0.02, "LO_ROOM": 30, "lo_past()": (30,)},
        "prices": f"the futures' 1-minute highs and lows {AT_PLAN}; the levels of the calculation at each half hour",
        "kind": "registered",
        "used_by": {
            "gexpro/studies.py": "Alpha Ledger, Edge tests: a running test, counts only until it has its minimum",
            "dashboard/js/ledger.js": "Alpha Ledger, Edge tests: the running tests",
        },
        "copies": {"tools/verify_registered.py:runs_past": "recount"},
    },
    "visit": {
        "words": "Price came to a line when it gets within 1% of the move of it after a whole minute 10% or more away. It turned when a "
                 "later minute gets back by 25%, it went through when one goes more than 5% past it; both in one minute is through. Day and "
                 "night, as often as it happens.",
        "fn": "gexpro/visits.py:decided", "decided": "2026-12-28", "version": "studies/heavy_lines/v2.json",
        "constants": {"FAR": 0.10, "AT": 0.01, "BACK": 0.25, "PAST": 0.05, "OLD_S": 2400, "HOLE": 15},
        "prices": "the futures' 1-minute highs and lows, live ones first; the lines of the newest calculation known then, at its own ratio",
        "kind": "live",
        "used_by": {
            "gexpro/level_watch.py": "the level watch: the heavy lines and the levels with a name, minute by minute",
            "gexpro/heavy_trial.py": "the running test of the heavy lines: first visits only, against ordinary prices",
            "gexpro/level_bubbles.py": "the level bubbles: takes the level watch's visits as they are and counts what traded and what waited there meanwhile",
            "dashboard/js/watch.js": "the level watch's words, and the alerts for the heaviest line",
            "dashboard/js/director.js": "Director: how a visit ended, and Visits since the reopen",
            "dashboard/js/cockpit.js": "Cockpit: visits on the day, and which levels are broken",
        },
        "copies": {"tools/verify_heavy.py:ending": "recount"},
    },
    "twelve_days": {
        "words": "Every touch of a level name in the last 12 days, day and night: a 5-minute candle within 0.02% of the level, at least 6 "
                 "candles after the one before. It held when none of the next 12 candles, one hour, closed more than 0.05% past it.",
        "fn": "gexsys/session.py:reaction_stats", "decided": "2026-10-29", "version": None,
        "constants": {"tol_pct": 0.0002, "break_pct": 0.0005, "horizon": 12, "gap": 6},
        "prices": "the futures' 5-minute candles; each level at the ratio saved with its calculation (since 23 Dec 2026)",
        "kind": "shown",
        "used_by": {
            "gexsys/service.py": "counts them, once an hour at most, and writes them into the paste",
            "dashboard/js/director.js": "Director: \"held for an hour at ... touches\"",
            "pine/nq_es_gex_levels.pine": "the TradingView indicator: the hover of a level",
        },
        "copies": {"tools/verify_greeks.py:reactions": "recount"},
    },
    "day": {
        "words": "A level was touched when it lay between the plan's price and the furthest the session went, a gap over it at the open "
                 "included. Coming near is not enough. It held when the session closed on the plan's side; a close on the level is not held.",
        "fn": "gexsys/quant/odds.py:reached", "decided": "2026-12-12", "version": "studies/quant/v2.json",
        "constants": {},
        "prices": INDEX_DAY + "; during the session the index once a minute",
        "kind": "shown",
        "used_by": {
            "gexsys/quant/day.py": "Quant, Levels through the day: touched from each half hour on",
            "gexsys/quant/trials.py": "the same with the measured day's clock, for its running test",
            "gexpro/quant.py": "Quant: makes the panels from the graded sessions",
            "gexpro/level_days.py": "the record of a level and day: touched and held for the model",
            "dashboard/js/quant.js": "Quant, Level odds: how often each level was touched and held",
            "dashboard/js/director.js": "Director's record: held at the close, if touched",
        },
        "copies": {"tools/verify_quant.py:main": "recount"},
    },
    "reach": {
        "words": "The share of similar past sessions, by the volatility index, that went at least as far from their open as this level is "
                 "away. A level closer than 15% of a day's usual move gets no odds. A chance before the open, no result.",
        "fn": "trackrecord/reach.py:share", "decided": "2026-12-21", "version": None,
        "constants": {"NEAR": 0.15, "MIN_SESSIONS": 500, "START": "2017-01-01"},
        "prices": "the index's daily open, high and low since 2017, each in its own day's usual move (VXN for NQ, VIX for ES)",
        "kind": "shown",
        "used_by": {
            "trackrecord/component.py": "keeps the history",
            "gexpro/components.py": "hands the odds to the briefs",
            "briefings/morning.py": "NY AM brief: the odds beside each key level, less 5% of the move for the touch",
            "dashboard/js/briefings.js": "Briefings: the same",
        },
        "copies": {"tools/verify_track.py:counted": "recount"},
    },
    "brief": {
        "words": "A key level of the NY AM brief was reached when the session's range came within 5% of the move of it, from either side. A "
                 "wall held when the session then closed on the side price was on in the brief, or on the wall; a wall that near to that price "
                 "is not judged.",
        "fn": "briefings/morning.py:grade", "decided": "2026-11-14", "version": None,
        "constants": {"TOUCH": 0.05},
        "prices": INDEX_DAY + ", taken back from the brief's futures price at the brief's own ratio",
        "kind": "graded",
        "used_by": {
            "briefings/component.py": "grades each brief once after the close",
            "dashboard/js/briefings.js": "Briefings: how the briefs did",
        },
        "copies": {},
    },
}
