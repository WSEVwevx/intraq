// The level watch in the page: what price did at the heavy lines, and at the levels with a name. The app counts it by one rule (gexpro/visits.py) and answers in one
// place, /api/level-watch. Only this file asks there, and every sentence about it is written here: the Cockpit's row, Director's finish lines, the alert, Pro strategies
// and Quant can't say two things about one minute.

// ---------- the words, from one answer (nothing of the page's state in here: tests/test_watch_page.py runs them in node)
// Dated facts only: "reached", "turned", "through", each with its minute. "At the line now" would be wrong in six minutes of ten.
const lwT = s => `${tmET(s * 1000)} ET`;
const lwDay = iso => expDay(etDay(new Date(iso)));                  // the day an expiration ends on, "Fri Jan 15"
const lwNear = (x, a, b) => Math.abs(a - b) < x.band || drSame(a, b);      // two strikes of one place
const lwN = (n, one, many = one + "s") => `${num(n, 0)} ${n === 1 ? one : many}`;
const lwVisit = x => x && x.heaviest && x.heaviest.visit != null ? x.visits[x.heaviest.visit] : null;      // the newest visit to the place of the heaviest line
const lwLine = x => x && x.heaviest && x.lines.find(l => l.title) || null;
const lwDid = (v, t = lwT) => !v.ended ? `reached ${t(v.at)}` : v.ended === "cut" ? `no price after ${t(v.end + 60)}` : `${v.ended} ${t(v.end)}`;
const lwPart = p => p >= .995 ? "all" : `${Math.round(p * 100)}%`;
// when most of the line ends. brief: for a row or an alert, and only when it is half of it or more
function lwEnds(line, x, brief){
  const e = line && line.made && line.made.ends; if(!e) return "";
  const day = lwEndDay(e[0], x);
  if(brief) return e[1] < .5 ? "" : `${lwPart(e[1])} of it ends ${day}`;
  return `${e[1] < .5 ? `Several expiries; the largest part, ${lwPart(e[1])}, ends` : `${e[1] === 1 ? "All" : lwPart(e[1]) === "all" ? "Nearly all" : lwPart(e[1])} of it ends`} ${day} at ${etTime(e[0])} ET`;
}
// the same in three words, for the head of a card and for a table
const lwEndsHead = (line, x) => { const e = line.made.ends; return e[1] < .5 ? "Several expiries" : `${lwPart(e[1])} ends ${lwEndDay(e[0], x)}`; };
const lwEndsCell = (line, x) => { const e = line.made && line.made.ends; return !e ? "-" : e[1] < .5 ? "several days" : `${lwEndDay(e[0], x)}, ${lwPart(e[1])}`; };
const lwEndDay = (iso, x) => x.asof && etDay(new Date(iso)) === etDay(new Date(x.asof * 1000)) ? "today" : lwDay(iso);
// which line has the name once the next options have expired
function lwAfter(x){
  const a = x.after, h = x.heaviest; if(!a || !h) return "";
  const when = `After ${lwT(Date.parse(a.at) / 1000)}`;
  return !a.heaviest ? `${when} no line of weight is left` : lwNear(x, a.heaviest.strike, h.strike) ? `${when} it stays the heaviest, with ${wtPct(100 * a.heaviest.share)}`
    : `${when} ${num(a.heaviest.price, 0)} is the heaviest, with ${wtPct(100 * a.heaviest.share)}`;
}
// the name stays until another line has been a tenth heavier for 10 minutes: meanwhile that one can have the larger share, and the card says which (29 Dec 2026: "the
// heaviest line" stood over a table with a heavier one, and only the help said why). Nothing watched, nothing passes on: no word then
function lwMore(x){
  const h = !x.stopped && x.heaviest, b = h && x.lines.filter(l => !(l.across && l.across.cancels)).reduce((a, l) => !a || l.share > a.share ? l : a, null);
  return b && !lwNear(x, b.strike, h.strike) && b.share > h.share && wtPct(100 * b.share) !== wtPct(100 * h.share) ? `${num(b.price, 0)} holds more now, ${wtPct(100 * b.share)}: it takes the name once it has been a tenth heavier for 10 minutes` : "";
}
// the second line of the Cockpit's row, 41 characters at most. joined: a level with a name stands at that price, and the row is its row
function lwRow(x, joined){
  const s = x.stopped, v = lwVisit(x);
  if(s && s.since && s.why !== "over" && s.why !== "closed") return `${s.why === "levels" ? "not watched" : "no price"} since ${lwT(s.since)}`;
  const by = lwBy(lwLine(x));
  return [joined ? "heaviest line" : v && by || "all expiries", v ? lwDid(v) : by || lwEnds(lwLine(x), x, true)].filter(Boolean).join(" · ");
}
const lwLast = (x, line) => x.visits.findLast(v => lwNear(x, v.strike, line.strike));      // the newest visit to a line's place
// how much of the day was watched: the minutes with a price and levels, of those since the futures reopened
const lwSeen = x => !x.asof || x.asof <= x.from ? null : Math.min(1, x.watched[0] / ((x.asof - x.from) / 60));
function lwStop(x){
  const s = x.stopped; if(!s) return "";
  return s.why === "over" ? "This futures day is over. The next one starts when the futures reopen." : s.why === "closed" ? `The futures are closed${s.since ? ` since ${lwT(s.since)}` : ""}.` : s.why === "price" ? s.since ? `No price since ${lwT(s.since)}. A visit after that is not seen.` : "No price yet."
    : s.since ? `Not watched since ${lwT(s.since)}: the newest levels are from ${lwT(x.levels_at)}.` : "Not watched yet: no levels from this futures day.";
}
const lwTh = n => ["", "first", "second", "third", "fourth", "fifth", "sixth"][n] || `${n}th`;
// what price did at the place of the heaviest line, for the card of that name: {title, lines}
function lwStory(x){
  const v = lwVisit(x), stop = lwStop(x), end = x.stopped && x.stopped.why === "over"; if(!x.heaviest) return {title: "-", lines: [stop].filter(Boolean)};
  if(!v) return {title: "Not reached", lines: [(lwSeen(x) ?? 0) >= .95 ? "Price has not come to it since the futures reopened." : "Price has not come to it in the minutes watched.", stop].filter(Boolean)};
  const from = `from ${v.from}${v.n ? `, the ${lwTh(v.n)} time that day as a heavy line` : ""}`, mins = Math.round((v.end - v.at) / 60);
  if(!v.ended) return {title: `Reached ${lwT(v.at)}`, lines: [`${drUp(from)}. ${end ? "Not decided by the end of the day." : "Not decided yet."}`, `Counts as turned at ${num(v.turned, 0)}, as through at ${num(v.through, 0)}.`, stop].filter(Boolean)};
  if(v.ended === "cut") return {title: "Not decided", lines: [`Reached ${lwT(v.at)}, ${from}. No price after ${lwT(v.end + 60)}.`, stop].filter(Boolean)};
  return {title: `${v.ended === "turned" ? "Turned" : "Went through"} ${lwT(v.end)}`, lines: [mins ? `Reached ${lwT(v.at)}, ${lwN(mins, "minute")} before, ${from}.` : `Reached and passed in one minute, ${from}.`, stop].filter(Boolean)};
}
// every visit of the day, the newest first
const lwLog = x => [...x.visits].reverse().map(v => ({...v, time: tmET(v.at * 1000), did: v.ended ? lwDid(v, s => etTime(s * 1000)) : x.stopped && x.stopped.why === "over" ? "not decided by the end" : "not decided yet"}));
function lwCount(x){
  const n = w => x.visits.filter(v => v.ended === w).length, rest = x.visits.length - n("turned") - n("through");
  return !x.visits.length ? "Price came to none of them yet." : `${lwN(x.visits.length, "visit")}: ${n("turned")} turned, ${n("through")} through${rest ? `, ${rest} not decided` : ""}`;
}
// who sold a line, for the few where a fund says so in its own daily list (gexpro/holders.py). The list's date goes with the name wherever there is room for it
const lwFund = line => (line && line.made && line.made.holder) || null;
const lwBy = line => (h => h ? `${h.did} by ${h.fund}` : "")(lwFund(line));
function lwSold(line){
  const h = lwFund(line), t = h && line.made.top[0]; if(!h) return null;
  return {title: `${drUp(lwBy(line))}: ${num(h.n, 0)} of the ${num(h.open, 0)} ${t[0]} ${line.side === "call" ? "calls" : "puts"} at ${num(t[2], 0)}`, list: `its list of ${expDay(h.list)}`,
    text: `${lwPart(h.part)} of the line. Ends ${lwDay(t[1])}${h.back ? "; the fund buys back the day before" : ""}. Its list of ${expDay(h.list)}. ${h.fits ? "Fits the model" : "The other way round than the model assumes"}.`};
}
// what a line hangs on, a sentence each: only what the saved open interest says. top: [root, settles, strike, calls, puts, part, came]
function lwMade(line){
  const m = line && line.made, t = m && m.top[0]; if(!t) return [];
  const [root, at, k, calls, puts, , came] = t, big = Math.max(calls, puts), kind = calls >= puts ? "calls" : "puts", out = [];
  if(Math.min(calls, puts) > big / 2) out.push(`Its largest contract holds both: ${num(calls, 0)} calls and ${num(puts, 0)} puts at ${root} ${num(k, 0)}, ending ${lwDay(at)}.`);
  else if(m.mostly && !m.holder) out.push(`Mostly one contract: ${num(big, 0)} ${root} ${kind} at ${num(k, 0)}, ending ${lwDay(at)}.`);
  if((out.length || m.holder) && came) out.push(lwCame(came));
  const c = line.across; if(c && c.cancels) out.push(`A ${line.side === "call" ? "put" : "call"} line of ${wtPct(100 * c.share)} stands at the same place: they cancel, so it is not watched.`);
  return out;
}
const lwCame = c => c.kind === "one" ? `Open interest rose by ${num(c.n, 0)} on ${expDay(c.on)}.${c.like.length ? ` The same number came at ${c.like.map(([, k]) => num(k, 0)).join(" and ")} that day: probably one spread.` : ""}`
  : c.kind === "old" ? `${num(c.n, 0)} of them were open before ${expDay(c.since)}, when this record starts.` : "They came over several sessions.";
// the short form of a table
const lwCameTxt = c => !c ? "-" : c.kind === "one" ? expDay(c.on) : c.kind === "old" ? `before ${expDay(c.since)}` : "several days";
const lwTrial = t => !t ? "" : t.error ? "The trial's files cannot be read (Data health says why)" : t.result ? `Trial over. ${t.says}` : t.last ? `On trial: ${t.have} of ${t.need} visits` : `The trial starts ${expDay(t.from)}`;
const lwLook = t => { const l = t && t.look_back; const of = ([a, b]) => `${a} of ${b}`, pc = ([a, b]) => `${Math.round(100 * a / b)}%`; return !l ? "" : `Look back, ${l.days} days: price turned at ${of(l.heavy)} first visits to a heavy line (${pc(l.heavy)}) and at ${of(l.ordinary)} to other prices (${pc(l.ordinary)}).`; };
// each time the name passed on that day, for What changed. A hop to the strike beside it is the same place
const LW_WHY = {expired: "its options expired", gone: "the one before is no heavy line any more", heavier: "a tenth heavier for 10 minutes"};
const lwPassed = x => (x.names || []).flatMap((n, i, all) => !i || n.why === "beside" ? [] : [{t: n.since * 1000, frm: all[i - 1].price, to: n.price, why: LW_WHY[n.why] || ""}]);
// where a line stood while it had the name: [from when (epoch s), its price], the first and each change of the futures ratio's
const lwPath = n => n.path || [[n.since, n.price]];
// the futures trade in quarters, so a line's price is one, as every other level's is (futPx): until 29 Dec 2026 one of .46 read a point lower here than in the bar on top
const lwTicks = x => { const at = p => p == null ? p : Math.round(p * 4) / 4, q = o => o && {...o, price: at(o.price), ...(o.path ? {path: o.path.map(([t, p]) => [t, at(p)])} : {})};
  return {...x, heaviest: q(x.heaviest), after: x.after && {...x.after, heaviest: q(x.after.heaviest)}, ...Object.fromEntries(["lines", "visits", "tests", "names"].filter(k => x[k]).map(k => [k, x[k].map(q)]))}; };
// the answer as it stood at an earlier time t (epoch s), for the Cockpit's replay: a visit once it had begun, its end once that was known, the name of then. What the
// lines were made of is not kept, nor how the watch stood
function lwAt(x, t){
  const cut = v => { const known = v.ended && (v.ended === "cut" ? v.end + 16 * 60 : v.end) < t; return known ? v : {...v, ended: null, end: null, far: null}; };
  const visits = x.visits.filter(v => v.at < t).map(cut), n = (x.names || []).findLast(n => n.since <= t), i = n ? visits.findLastIndex(v => lwNear(x, v.strike, n.strike)) : -1, p = n && lwPath(n).findLast(p => p[0] <= t), price = p ? p[1] : n && n.price;      // null: no line had the name just then
  return {...x, asof: t, live: false, stopped: null, next: [], lines: [], after: null, visits, tests: x.tests.filter(v => v.at < t).map(cut), names: (x.names || []).filter(n => n.since <= t),
    heaviest: price == null ? null : {strike: n.strike, price, since: n.since, side: n.side, share: n.share, after: null, visit: i < 0 ? null : i}};
}
// what the alert says of an answer: the visits that began at the heaviest line, each place and side once a night and once a session, and how one of those
// ended, without a sound. Only what the live feed decided, two minutes old at most. now: ms; seen: what was told before {key: when}; rth: is that time in the session
function lwAlerts(x, now, seen, rth){
  const out = [], fresh = s => now / 1000 - s <= 180; if(!x.live) return out;
  for(const v of x.visits) if(v.title){
    const m = x.market, part = `${m}|${x.day}|${rth(v.at * 1000) ? "session" : "night"}|${v.from}|`, of = `heavy|${part}`, over = `heavyend|${part}`, px = num(v.price, 0), both = v.ended === "through" && v.end === v.at;
    const told = Object.keys(seen).find(k => k.startsWith(of) && lwNear(x, +k.slice(of.length), v.strike)), mine = told && Math.abs(seen[told] / 1000 - v.at) < 360;      // the pop-up of this visit, not of an earlier one there
    if(fresh(v.at)) out.push({kind: "heavy", key: of + v.strike, of, v: v.strike, band: x.band, px: v.price, m, title: `${m} ${both ? "went through" : "reached"} ${px}`,
      line: [both ? `The heaviest line of all expiries, reached and passed at ${lwT(v.at)}.` : `The heaviest line of all expiries, from ${v.from}, ${lwT(v.at)}.`, (e => e && drUp(e) + ".")(lwEnds(x.lines.find(l => lwNear(x, l.strike, v.strike) && l.title), x, true)), lwLook(x.trial)].filter(Boolean).join(" ")});
    if((v.ended === "turned" || v.ended === "through") && !both && fresh(v.end) && mine) out.push({kind: "heavy", key: over + v.strike, of: over, v: v.strike, band: x.band, px: v.price, m, quiet: true,
      title: `${m} ${v.ended === "turned" ? "turned at" : "went through"} ${px}`, line: `${lwT(v.end)}, ${lwN(Math.round((v.end - v.at) / 60), "minute")} after it was reached.`});
  }
  return out;
}

// ---------- asking for it
// why the last answer failed, to stand in a sentence: offline() begins it with "Unavailable: " and ends it with a full stop
const lwBad = g => (g.bad || "").replace(/^Unavailable: /, "").replace(/\.+$/, "");
// {market, or market + day: {x: the newest answer, at: when it came (ms), px: the live price then, n: how many came, none: this PC has no full chain, bad: why the last one failed}}
let lwGot = {};
const lwBusy = {};                                           // the questions under way
const lwOf = (m = market, day = "") => (lwGot[m + day] || {}).x || null;
const lwWait = m => !STATIC && !lwGot[m] && performance.now() < 3000;      // just opened, and its first answer still on the way: what it fills keeps its place
const lwFeed = m => { const p = ckLive(m); return p && p.own ? p.price : null; };      // an estimate never decides, so it is no reason to ask
const lwLoad = (m = market, day = "") => STATIC ? null : lwBusy[m + day] || (lwBusy[m + day] = lwAsk(m, day).finally(() => { delete lwBusy[m + day]; lwShown(m); }));
// a past session's, once; after a failure again in a quarter of a minute
function lwPast(m, day){ const g = lwGot[m + day]; if(!g || g.bad && Date.now() - g.at > 15e3) lwLoad(m, day); }
async function lwAsk(m, day){
  const key = m + day, had = lwGot[key] || {};
  try {
    const r = await fetchFresh(`/api/level-watch?market=${m}${day ? "&day=" + day : ""}`), none = r.status === 404;
    lwGot[key] = none ? {none, at: Date.now()} : {x: lwTicks(await okJson(r)), at: Date.now(), px: lwFeed(m), n: (had.n || 0) + 1};
  } catch(e){ lwGot[key] = {...had, at: Date.now(), bad: offline(e)}; }
}
// a page that shows it opens: what is here already at once, then the newest
const lwOpen = () => { lwShown(market); return Promise.all(lwBoth().map(m => lwLoad(m))); };
// the page asks when it opens, 6 s after a minute has ended (the app waits 5 for its last trades), and at once when price passes a price at which something changes
function lwDue(g, now, px){
  if(!g) return true;
  if(now - g.at < (g.bad && !g.x ? 3000 : 1000)) return false;
  if(g.bad && !g.x) return true;                             // the app has just started: its first answer is seconds away
  if(now >= (Math.floor((g.at - 6000) / 60e3) + 1) * 60e3 + 6000) return true;
  return !!g.x && px != null && g.px != null && g.x.next.some(p => (g.px - p) * (px - p) <= 0 && g.px !== px);
}
const lwBoth = () => EMBED ? [market] : [market, market === "NQ" ? "ES" : "NQ"];      // the other market too, so that a switch waits for nothing; a tile has one
const lwWants = () => !EMBED && alOn("heavy") || ["cockpit", "strategies", "quant"].includes(page) && !document.hidden ? lwBoth() : [];
function lwTurn(){ if(!STATIC && data) for(const m of lwWants()) if(lwDue(lwGot[m], Date.now(), lwFeed(m))) lwLoad(m); }
// a new answer goes to whatever shows it
function lwShown(m){
  if(!data) return;
  if(m === market && page === "cockpit") renderCockpit();
  if(m === market && page === "strategies") renderStrategies();
  if(m === market && page === "quant") qtTrial();
  if(m === market) settle();
  alertsTurn();
}
