// New York time, the session's phase, how old a number is, and where it comes from: every "as of" on the site.

// ---------- New York time as text
const ET = {timeZone: "America/New_York"};
const dur = ms => { const m = Math.max(0, Math.round(ms/60000)); return m < 60 ? `${m}m` : m < 1440 ? `${Math.floor(m/60)}h ${m%60}m` : `${Math.floor(m/1440)}d ${Math.floor(m%1440/60)}h`; };
const etTime = iso => { const d = new Date(iso); return isNaN(d) ? "Invalid Date" : (etTime.f || (etTime.f = new Intl.DateTimeFormat("en-US", {...ET, hour:"numeric", minute:"2-digit"}))).format(d); };

// ---------- where a number comes from, in words

// a paste slot ("2026-11-19 16:30" ET): the time alone if it is today's, else with its day, so an old paste never reads as today's
// "16:30" -> "4:30 PM": every time a trader reads is 12-hour (owner, 7 Dec 2026)
const hm12 = s => { const [h, m] = s.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };
const slotTxt = slot => slot.slice(0, 10) === new Date().toLocaleDateString("en-CA", ET) ? `${hm12(slot.slice(11))} ET`
  : `${new Date(slot.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short", month: "short", day: "numeric"})}, ${hm12(slot.slice(11))} ET`;
// the time of the price every level is measured from (after the close it is the 16:00 print, not a live quote)
const refAt = t => t ? ` · ${new Date(t).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"})} ET` : "";
// which math made the numbers: one badge, the same everywhere (banner, key number), from the summary itself
// the data source as a trader reads it, never the engine's internal name (OCCLSE)
const provName = p => ({OCCLSE: "OCC", OCC: "OCC", TRADIER: "Tradier"})[p] || p;   // the status chip says "OCC + LSE" on the local app only (owner, 3 Dec 2026)
// today's live smile from LSE's trade stream (gexsys/livevol.py; this PC only): its newest trade, in ET
const liveVol = s => (s && s.smile && s.smile.live) || null;
// the stream went quiet: the newest trade is over 5 minutes older than the calculation it fed
const liveQuiet = s => { const lv = liveVol(s); return !!(lv && s.asof && Date.parse(s.asof) - Date.parse(lv.newest) > 5 * 60e3); };
const liveAt = lv => new Date(lv.newest).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit", second: "2-digit"});
const smileDay = s => s.smile && s.smile.session ? new Date(s.smile.session + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"}) : "previous session";
// how fresh the quotes are, in one wording everywhere: freshness is measured in the cash session only (V3)
const quoteWord = s => s && s.ref_quality === "RT" ? "real-time" : sessionPhase(new Date(), data && data.calendar).phase === "cash session" ? "not confirmed real-time" : "outside cash hours";
function srcText(s, short){
  if(!s) return "";
  const rb = s.rebuilt && s.rebuilt.built_at ? `Rebuilt ${new Date(s.rebuilt.built_at).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit"})} ET` : "";
  const lv = liveVol(s);
  const what = s.chain === "tradier" ? (short ? "Tradier · full chain" : `Tradier full chain (this PC) · quotes ${quoteWord(s)} · OCC OI (end of day)`)
    : lv ? (short ? "Estimate · OCC + live smile" : `Estimate · OCC OI (end of day) + LSE live smile (${liveAt(lv)} ET)`)
    : s.chain === "occ+lse" ? (short ? `Estimate · OCC + smile ${smileDay(s)}` : `Estimate · OCC OI (end of day) + LSE smile (${smileDay(s)})`)
    : s.backup ? (short ? "Estimate · OCC + VIX vols" : "Estimate · OCC OI (end of day) + VIX-family vols") : "";
  // what the removed banner said (owner, 3 Dec 2026): whether today's expiry is in the levels, and why not
  const z = !s.backup ? "" : lv ? (lv.zero_dte ? "0DTE in" : "0DTE out (too few trades yet)")
    : s.chain === "occ+lse" ? "0DTE out (yesterday's smile)" : "no 0DTE, top levels only (one vol per expiry)";
  return [what, z, rb].filter(Boolean).join(" · ");
}
// the full words on a wide screen, the short ones in a phone's narrow price column (one line instead of four)
const srcBadge = s => { const t = srcText(s); return t ? `<div class="src-badge" title="${esc(t)}"><span class="sb-long">${esc(t)}</span><span class="sb-short">${esc(srcText(s, true))}</span></div>` : ""; };

// ---------- clock and session state (New York)
// Times come only from the build's market calendar (gexsys/marketcal.py via data.calendar): the state changes and the
// cash sessions in UTC. Without them the page says the session is unknown instead of assuming 9:30 AM or 4:00 PM.
const etDay = d => isNaN(d) ? "Invalid Date" : (etDay.f || (etDay.f = new Intl.DateTimeFormat("en-CA", ET))).format(d);
function calState(d, cal){
  const st = (cal && cal.states) || [];
  if(!st.length || d < Date.parse(st[0][0])) return null;
  let i = 0; while(i + 1 < st.length && Date.parse(st[i + 1][0]) <= d) i++;
  // past the last change the export is too old to say (it covers 9 days)
  return i === st.length - 1 && d - Date.parse(st[i][0]) > 3 * 864e5 ? null : {state: st[i][1], next: st[i + 1] ? Date.parse(st[i + 1][0]) : null, then: st[i + 1] ? st[i + 1][1] : null};
}
function sessionPhase(d, cal){
  const ss = (cal && cal.sessions) || [], day = etDay(d), s = ss.find(x => x.date === day);
  if(!ss.length) return {phase: "session times unavailable"};
  if(!s){ const nx = ss.find(x => x.date > day); return {phase: "no cash session today", next: nx}; }
  const t = +d, o = Date.parse(s.open), c = Date.parse(s.close);
  return {phase: t < o ? "before the open" : t < c ? "cash session" : "after the close", session: s};
}
// the cash session a moment belongs to: the last one that opened at or before it (after its close, and before the next
// open, a reading still belongs to it); from data.calendar (marketcal). null when the calendar does not say.
function sessionOf(ms, cal){
  let best = null;
  for(const s of [...((cal && cal.past_sessions) || []), ...((cal && cal.sessions) || [])])
    if(Date.parse(s.open) <= ms && (!best || s.date > best.date)) best = s;
  return best;
}
// the futures session state at ms (data.calendar.states, from marketcal): RTH, ETH, CLOSED or HOLIDAY; null if unknown
function stateAt(ms, cal = data && data.calendar){ return stateSpan(ms, cal).state; }
// that state, when it began (ms) and the state before it
function stateSpan(ms, cal = data && data.calendar){
  let state = null, from = null, prev = null;
  for(const [t, s] of (cal && cal.states) || []){ const at = Date.parse(t); if(at > ms) break; prev = state; state = s; from = at; }
  return {state, from, prev};
}
const STATE_WORD = {RTH: "in the cash session", ETH: "overnight", CLOSED: "while the futures are shut", HOLIDAY: "on a holiday"};
// how old a number of this kind may be now (gexsys/freshness.py, data.freshness), in minutes; null: no limit applies
function ageLimit(kind, ms = Date.now(), d = data, st = stateAt(ms, d && d.calendar)){
  const F = d && d.freshness;
  if(!F || !st) return null;
  const t = kind === "levels" ? F.levels[STATIC ? "hosted" : "pc"] : F[kind];
  return t && t[st] != null ? t[st] : null;
}
// "42 min old: over its 35-minute limit overnight", or "" when within it (or no limit applies). Just after a change of
// state the new limit counts from the change, on top of the old state's (none: no limit yet): the first bars after the
// 6 PM reopen and the stock prices at the open arrive minutes later and are not behind
function overAge(atMs, kind, ms = Date.now(), d = data){
  const sp = stateSpan(ms, d && d.calendar), lim = ageLimit(kind, ms, d, sp.state), m = (ms - atMs) / 60000;
  if(lim == null || !isFinite(m) || m <= lim) return "";
  const since = sp.from == null ? Infinity : (ms - sp.from) / 60000;
  if(since < lim){ const was = sp.prev ? ageLimit(kind, ms, d, sp.prev) : null; if(was == null || m <= was + since) return ""; }
  return `${m < 120 ? Math.round(m) + " min" : dur(ms - atMs)} old: over its ${lim}-minute limit ${STATE_WORD[sp.state]}`;
}
// a plan not graded yet: before its close it waits for the close, after it for the grade (about an hour later)
const pendWord = date => { const c = data && data.calendar, s = [...((c && c.past_sessions) || []), ...((c && c.sessions) || [])].find(x => x.date === date);
  return s && Date.now() >= Date.parse(s.close) ? "closed, not graded yet" : "waiting for the close"; };
const dayName = iso => new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short", month: "short", day: "numeric"});
// an expiration, as a trader reads it ("Mon Dec 28"), never the engine's "12-28"
const expDay = iso => iso ? dayName(iso).replace(",", "") : "";
// the first expiration's name (extras.nearest): "0DTE" on its own day, else that day
const expName = n => !n || !n.label ? "" : /^next/.test(n.label) && n.expiration ? expDay(n.expiration) : n.label;
// a time with its weekday, also when it is today's ("Sat 10:40 AM"): on a day without a cash session a bare time reads as the last session's
const wdTime = ms => `${new Date(ms).toLocaleDateString("en-US", {...ET, weekday: "short"})} ${etTime(ms)}`;
const calDay = date => { const c = data && data.calendar; return [...((c && c.past_sessions) || []), ...((c && c.sessions) || [])].find(x => x.date === date); };
const noCash = () => sessionPhase(new Date(), data && data.calendar).phase === "no cash session today";
// the first expiry's flip is "0DTE" only while options expire that day: a cash session's day, until its close (marketcal's times). On a
// Saturday, a holiday or an evening the first expiry is another day's. n: the reading's own first expiry, which says it itself
const flipName = (ms, n) => { const s = n && n.label ? !/^next/.test(n.label) : (x => !!x && ms < Date.parse(x.close))(calDay(etDay(new Date(ms)))); return s ? "0DTE flip" : "Flip"; };
// "The futures are shut until Sun 6:00 PM ET." from the calendar's states, "" while they trade
function shutTxt(ms = Date.now()){
  const cal = data && data.calendar, shut = s => s === "CLOSED" || s === "HOLIDAY";
  if(!shut(stateAt(ms, cal))) return "";
  const nx = (cal.states || []).find(([t, s]) => Date.parse(t) > ms && !shut(s));
  return `The futures are shut${nx ? ` until ${wdTime(Date.parse(nx[0]))} ET` : ""}.`;
}
// whether the futures were shut at some moment between `ms` and now (the hour from 5 PM ET, a weekend, a holiday)
const shutSince = (ms, now = Date.now()) => ((data && data.calendar && data.calendar.states) || []).some(([t, s], i, all) => (s === "CLOSED" || s === "HOLIDAY")
  && Date.parse(t) <= now && (i + 1 === all.length || Date.parse(all[i + 1][0]) > ms));
// a quote of a market that trades around the clock (futures, the dollar index) whose change is nothing because Yahoo already measures it from
// this very price: its last close became the close before while it was shut. That is no change to show, not a flat day (26 Dec 2026: "+0.00%"
// on NQ, ES and gold after Christmas Eve's moves). The others are measured from the day before's close (feeds/quotes.py), so theirs is real
const noChange = q => !!q && q.change === 0 && shutSince(Date.parse(q.time));
// where a list of level changes begins. The engine counts from 6 PM ET of the evening before, on a holiday or a Saturday too: with the
// futures shut then, no session started (Christmas 2026: "since the session start")
const sinceTxt = S => !S || !S.since ? "" : ` since ${noCash() ? wdTime(Date.parse(S.since)) : tmET(Date.parse(S.since))} ET`;
// a time from before the current or most recent session: that session's day ("Fri, Nov 27"), else null. Never shown
// as today's: the page names the day and builds no present-tense sentence from it.
function oldDay(iso, nowMs = Date.now()){
  const cal = data && data.calendar, cur = sessionOf(nowMs, cal), t = Date.parse(iso || "");
  if(!cur || !isFinite(t)) return null;
  const s = sessionOf(t, cal);
  if(s) return s.date < cur.date ? dayName(s.date) : null;
  const first = (cal.past_sessions || [])[0];         // older than the calendar reaches: its own New York day
  return first && t < Date.parse(first.open) ? new Date(t).toLocaleDateString("en-US", {...ET, weekday: "short", month: "short", day: "numeric"}) : null;
}
// "YYYY-MM-DD HH:MM" in New York time, the format of the engine's next_publish_et
const etStampNow = () => { const p = {}; for(const x of new Intl.DateTimeFormat("en-US", {...ET, year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23"}).formatToParts(Date.now())) p[x.type] = x.value; return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`; };
function sessionLabel(d){
  const cal = (data && data.calendar) || {}, cs = calState(+d, cal);
  if(!data) return ["", ""];                          // the first answer is on its way: the time alone, not a warning
  if(!cs) return ["Session unknown", "warn"];
  if(cs.state === "RTH") return ["US cash open", "ok"];
  if(cs.state === "HOLIDAY") return ["Market holiday", "bad"];
  if(cs.state === "CLOSED") return cs.next && cs.next - d <= 3600e3 ? ["Daily break", "warn"] : ["Futures closed", "bad"];
  if(cs.then === "HOLIDAY") return ["Globex · holiday session", "warn"];     // a holiday morning: futures trade on to the halt
  const sp = sessionPhase(d, cal);
  if(sp.phase === "after the close" && cs.then === "CLOSED") return ["Globex · after the close", "warn"];   // until the futures' own stop
  const h = +d.toLocaleString("en-US", {...ET, hour: "numeric", hour12: false}) % 24;
  return [sp.phase === "before the open" && h >= 4 ? "Globex · Europe" : "Globex · Asia", "warn"];
}
function tickClock(){
  const d = new Date(), [lab, cls] = sessionLabel(d);
  $("clock").innerHTML = `<i class="dot dot-inl ${cls}"></i>${d.toLocaleTimeString("en-US", ET)} ET${lab && " · " + lab}`;
}
