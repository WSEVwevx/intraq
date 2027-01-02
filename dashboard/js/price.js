// The price now, the times and how both are written: the live price and its open line, the estimated candles, ckNowPx (one price
// for every place that shows it), pxRef and pxTxt, tmET, the time left in a candle. Every page uses these.

// which state the screen is in, from the market calendar only: before the open, the session, after the close, or a closed day
function ckPhase(nowMs, cal, asofIso){
  const ph = sessionPhase(new Date(nowMs), cal), old = oldDay(asofIso, nowMs), s = ph.session, at = x => tmET(Date.parse(x));
  if(ph.phase === "no cash session today") return {key: "closed", label: `Market closed today · next open ${ph.next ? dayName(ph.next.date) + " " + etTime(ph.next.open) + " ET" : "unavailable"}`, old, plan: "last"};
  if(!s) return {key: "unknown", label: "Session times unavailable", old, plan: "last"};
  if(ph.phase === "before the open") return {key: "pre", label: `Pre-open · the plan freezes at ${at(s.open)} ET`, old, plan: "pre", open: s.open, close: s.close, early: s.early ? at(s.close) : null, roll: s.roll_week};
  if(ph.phase === "cash session") return {key: "rth", label: `Cash session · until ${at(s.close)} ET`, old, plan: "frozen", open: s.open, close: s.close, early: s.early ? at(s.close) : null, roll: s.roll_week};
  return {key: "post", label: "After the close: today in review", old, plan: "frozen", open: s.open, close: s.close, early: s.early ? at(s.close) : null, roll: s.roll_week};
}
// a time on another New York day than today carries its day ("Fri 5:00 PM"; "Dec 4 5:00 PM" beyond six days): on a
// Sunday, Friday's last candle read as a bare "5:00 PM", later today (site sweep, 13 Dec 2026)
const tmET = ms => {
  const d = new Date(ms), t = isNaN(d) ? "Invalid Date" : (tmET.f || (tmET.f = new Intl.DateTimeFormat("en-US", {...ET, hour: "numeric", minute: "2-digit"}))).format(d);
  if(etDay(d) === etDay(new Date())) return t;
  const far = Math.abs(Date.now() - ms) > 6 * 864e5;
  return `${d.toLocaleDateString("en-US", far ? {...ET, month: "short", day: "numeric"} : {...ET, weekday: "short"})} ${t}`;
};
// the newest of the prices on hand, [{price, t (ms), src}]; at the same time the first one
const ckNewest = xs => xs.reduce((a, b) => b && b.price != null && b.t > 0 && (!a || b.t > a.t) ? b : a, null);
// the price a calculation was made at, in futures (its index price through the levels' own mapping). In the session it is
// minutes newer than Yahoo's candle: 23 Dec 2026, 9:40 AM, ES read "positive gamma" and below zero gamma at once, from a
// 9:31 candle, with the levels' own price above it. Only in the cash session: after the bell the index's
// time stamp runs on for over an hour while its price stands (gexsys/providers/tradier.py). NDX's price has no stamp of
// its own: read from live option quotes, it is as old as the calculation
const ckPassPrice = (r, phase) => phase !== "rth" ? null : {price: r.mapped && r.mapped.futures_equiv_of_ref, pass: true,
  t: Date.parse(r.summary.ref_time || ((r.summary.forward || {}).options_live ? r.summary.asof : "")),
  src: `${r.summary.options_source} in ${r.summary.market} prices`};
// the live price (gexpro/live_price.py, this PC only, whenever the futures trade): NQ's and ES's own feed (way "feed", since 28 Dec 2026);
// without it an estimate, QQQ (NQ) or SPY (ES) now on the futures' scale, on whole ticks as the futures print. Sent at each trade on an open
// line (lineOpen); without one asked every second; no answer: again after 30 s; no price in either market: after 10
let livePx = {}, livePxT = 0, livePxNext = 0, livePxBusy = 0, calcSeen = {};
const CK_OFF = {NQ: "mostly a tick, at times six", ES: "mostly a tick, at times two"};      // open, high, low or close: the largest of the four, in 95% of 1,170 minutes of 28 to 30 Dec 2026
let liveOff = null, liveOffT = 0;                            // how far this PC's clock runs ahead of the feed's, ms: the smallest age a live price came in with
const hmTickPx = p => Math.round(p * 4) / 4;                 // NQ and ES both move by 0.25
// how far the free prices reach (epoch s): the last bar's end or, while it is open, the end of the minute their last trade was in (h.last); 0 without a bar
function hmReach(h){
  const c = h.candles[h.candles.length - 1], step = (parseInt(h.tf, 10) || 1) * 60, at = h.last ? h.last[0] : 0;
  return !c ? 0 : at >= c[0] && at < c[0] + step ? (Math.floor(at / 60) + 1) * 60 : c[0] + step;
}
// only the estimated candles after the last free price on screen are asked for (none on screen: the last 20 minutes), and those of the five
// minutes before: the other market's free prices can end earlier, and after a switch to it one minute was missing (28 Dec 2026)
const liveSince = () => { const h = page === "heatmap" ? hm && hm._key === market + hmTf && hm : ckHm && ckHm._key === market && ckHm; return "?since=" + ((h && hmReach(h) || Math.floor(Date.now() / 1000) - 899) - 301); };
async function loadLivePx(){
  const now = Date.now(); lineOpen(); if(lineOn()) return;
  if(STATIC || !data || now < livePxNext || now - livePxBusy < 10000) return;      // one question at a time
  let got = null, lead = null; livePxBusy = now;
  try { const a = await okJson(await fetchFresh("/api/live-price" + liveSince())); got = a.markets || {}; lead = a.lead; } catch(e){}
  livePxBusy = 0; if(lineOn()) return;                       // the line spoke meanwhile, and knows better
  livePx = got || {}; if(!got) livePxNext = Date.now() + 30000;
  else { livePxT = Date.now(); if(!Object.values(got).some(x => x.price != null)) livePxNext = livePxT + 10000; liveClock(lead); }
  if(calcNew()) load();
}
// the open line (gexpro/live_line.py; the owner, 28 Dec 2026: "smoother, faster, more low latency"): the app sends the price at each trade, and nothing
// is asked while it speaks. Asked once a second, a trade was up to a second late here and three of four were never drawn. An app without the line, or
// a line that broke: the question goes on, and the line is tried again. A Sandbox tile hears its page's line
let lineWs = null, lineAt = 0, lineTry = 0, lineSaid = 0, lineLook = 0;      // its socket, when that last spoke or was opened, when to try again; when a message was last read, and the alerts
const lineEars = new Map(), lineOn = () => Date.now() - lineSaid < 3000;      // the tiles: {window: what hears a message}
function lineOpen(){
  const now = Date.now(); if(STATIC || TILE && TILE.live) return;
  if(lineWs && now - lineAt > 10000){ lineWs.close(); lineWs = null; }        // open and silent: the app hangs, or the PC slept
  if(lineWs || now < lineTry) return;
  const ws = lineWs = new WebSocket(`ws://${location.host}/api/live`); lineAt = now; lineTry = now + 10000;
  ws.onmessage = e => { if(lineWs === ws){ lineAt = Date.now(); lineTry = 0; lineTake(e.data); } };
  ws.onclose = () => { if(lineWs === ws){ lineWs = null; lineSaid = 0; } };      // the app ended: the question is asked again at once, and a price it can't give is not live
}
function lineTake(text){
  const msg = JSON.parse(text), now = Date.now(); if(!msg.markets && TILE && TILE.live && !Object.keys(livePx).length) return TILE.live(window, lineTake);      // a tile that opened while the line was silent: all prices first
  lineSaid = livePxT = now; livePxNext = 0;
  for(const [w, hear] of lineEars) try { if(w.closed) lineEars.delete(w); else hear(text); } catch(e){ lineEars.delete(w); }
  livePx = lineJoin(livePx, msg); liveClock(msg.lead);
  if(msg.markets && data && !(TILE && TILE.shown && !TILE.shown()) && calcNew()) load();      // a tile nobody sees reads it when it is seen again
  if(now - lineLook >= 1000){ lineLook = now; lwTurn(); alertsTurn(); }        // a window behind another one hears the line too: the alert comes with the trade
  if(msg.markets || msg.ticks) ckSoon();
}
// the prices on hand and one message: all of a market, with its candles from the minute `from` on; or what its last trade changed, the newest two
// (minutes without a trade can lie between those: their estimated candles stay)
function lineJoin(have, msg){
  const from = (cs, t, more) => [...(cs || []).filter(c => c[0] < t), ...more];
  if(msg.markets) return Object.fromEntries(Object.entries(msg.markets).map(([m, x]) => [m, x.candles ? {...x, candles: from((have[m] || {}).candles, msg.from, x.candles).slice(-240)} : x]));
  for(const [m, {price, t, candles}] of Object.entries(msg.ticks || {})) if(have[m]) Object.assign(have[m], {price, t}, candles.length ? {candles: [...(have[m].candles || []).filter(c => !candles.some(x => x[0] === c[0])), ...candles].sort((a, b) => a[0] - b[0])} : {});
  return have;
}
// a candle ends by the feed's clock, and this PC's can be up to 3 s ahead of it. The lead falls at once and rises by 20 ms a second, so that a
// quiet second, whose price is only old, moves nothing. lead: the app's own measure of it (s), better than what one page has heard: on 30 Dec 2026, 5.9 s ahead, a
// page that had just opened ended every candle 2 to 3 s early for its first minutes
function liveClock(lead){
  if(lead != null){ liveOff = lead * 1000; liveOffT = livePxT; }
  const ages = Object.values(livePx).filter(x => x.way === "feed" && x.price != null).map(x => livePxT - x.t * 1000);
  if(ages.length){ liveOff = Math.min(...ages, liveOff == null ? 3000 : liveOff + .02 * Math.min(1000, livePxT - liveOffT)); liveOffT = livePxT; }
}
// the time left until a candle of `min` minutes closes, "00:42"; "" without a live price, and once the futures have shut: their last price stays
// live for two minutes, but no candle follows
function ckLeft(min, m = market){
  const now = Date.now() - liveOff; if(!ckLive(m) || ["CLOSED", "HOLIDAY"].includes(stateAt(now))) return "";
  const s = min * 60, left = Math.ceil(s - now / 1000 % s);
  return [Math.floor(left / 60), left % 60].map(x => String(x).padStart(2, "0")).join(":");
}
// a calculation newer than the levels on screen: they are read at once, not at the next look every 20 s. Once for each
function calcNew(){
  let found = false;
  for(const [m, x] of Object.entries(livePx)){
    const w = data.workers.find(w => w.market === m && w.result);
    if(w && x.calc_at && x.calc_at !== calcSeen[m] && Date.parse(x.calc_at) > Date.parse(w.result.summary.asof)){ calcSeen[m] = x.calc_at; found = true; }
  }
  return found;
}
const CK_LIVE_MS = 20000;                                    // no answer for this long: the newest of the others is shown again
// own: the feed as it is; in a roll week it can be the contract before's, converted, and is then an estimate too
const ckLive = m => { const x = livePx[m], own = !!x && x.way === "feed" && x.k === 1; return x && x.price != null && Date.now() - livePxT < CK_LIVE_MS ? {price: hmTickPx(x.price), t: x.t * 1000, pass: true, live: true, own, src: own ? "live" : "live estimate"} : null; };
// the minutes the free candles do not reach yet, in the bars of the chart's own timeframe: a free bar that is still open goes on in the first of them.
// [] without. The sixth value: 1 when all of it is the futures' own, 0 when some of it is estimated the way the price is
function estBars(h, m = market){
  // the minute Yahoo's last trade is in can be half a one there: a candle that was whole shrank for a minute. The feed's, where it is whole, goes on top of it
  const x = livePx[m], step = (parseInt(h.tf, 10) || 1) * 60, L = (h._of || h).last, half = L ? Math.floor(L[0] / 60) * 60 : 0, out = [];
  const end = half && half === hmReach(h) - 60 && x && (x.candles || []).some(c => c[0] === half && c[5]) ? half : hmReach(h);
  const more = !end || !x || !x.candles || Date.now() - livePxT >= CK_LIVE_MS ? [] : x.candles.filter(c => c[0] >= end);
  if(!more.length) return [];
  const from = Math.floor(end / step) * step;
  for(const c of [...h.candles.slice(-1).filter(c => c[0] >= from).map(c => [...c.slice(0, 5), 1]), ...more]){
    const t = Math.floor(c[0] / step) * step, b = out[out.length - 1], [o, hi, lo, cl] = c.slice(1, 5).map(hmTickPx), own = c[5] ? 1 : 0;
    if(b && b[0] === t){ b[2] = Math.max(b[2], hi); b[3] = Math.min(b[3], lo); b[4] = cl; b[5] &= own; } else out.push([t, o, hi, lo, cl, own]);
  }
  return out;
}
// ... and how they came about, for the line over a chart
const liveTail = cs => { const n = cs.filter(c => !c[5]).length, etf = CK_ETF[market]; return !cs.length ? "" : !n ? ", then live" : n === cs.length ? `, then estimated from ${etf} (faded)` : `, then live, ${n} of ${cs.length} candles estimated from ${etf} (faded)`; };
// In a look back those that had closed by then: until 1 Jan 2027 none of them, so a step back of a few minutes in a live session took the last ten off the chart
const ckEst = h => !h || h._key !== market ? [] : ckReplay == null ? estBars(h) : estBars(h).filter(c => c[0] + 60 * (parseInt(h.tf, 10) || 1) <= ckReplay);
const ckPxTxt = (m, q) => num(q.price, q.live && !q.own && m !== "ES" ? 0 : 2);      // an estimate within a point (NQ) or a tick (ES)
const ckAtTxt = q => q.live ? new Date(q.t).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit", second: "2-digit"}) : tmET(q.t);
// the quote tape's futures last, or null
function ckQuote(m){
  const q = quotes && (quotes.quotes || []).find(x => x.label === m && x.kind === "future" && !x.stale && x.price != null);
  return q ? {price: q.price, t: Date.parse(q.time), src: "Yahoo quote, delayed"} : null;
}
// the newest 1-minute close on hand for the market, or null
const ckBar = (H, m) => { const c = H && H._key === m && H.candles.length ? H.candles[H.candles.length - 1] : null, L = c && H.last;
  return c && (L && L[0] >= c[0] + 60 ? {price: L[1], t: L[0] * 1000, src: "Yahoo's last trade, delayed"} : {price: c[4], t: (c[0] + 60) * 1000, src: "Yahoo 1-min bar, delayed"}); };
// ... and the one a look back stands at: the last minute that had closed by then, the live feed's where the free candles do not reach
const ckThen = (H, m) => { const e = ckEst(ckHm).at(-1); return e ? {price: e[4], t: (e[0] + 60) * 1000, src: e[5] ? "the live feed's 1-min bar" : `1-min bar estimated from ${CK_ETF[m]}`} : ckBar(H, m); };
// a market's price now, one for every place that shows it: the bar on top, the Cockpit, mission control, the level alerts.
// 24 Dec 2026, 1:19 PM ET: the bar on top had the price of a calculation 16 minutes old, the Cockpit a newer one
// The feed's own price is the newest there is: this PC's clock, which stamps NQ's calculation, can run ahead of the exchange's, which stamps a trade
const ckNowPx = (m, r) => (q => q && (livePx[m] || {}).way === "feed" ? q : null)(ckLive(m)) || ckNewest([ckBar(ckHm, m), ckQuote(m), r && ckPassPrice(r, ckPhase(Date.now(), data.calendar, r.summary.asof).key), ckLive(m)]);
// what a chart's tag says while its candles are delayed: the last one's close px, or the market's price now if that is newer than the candle's end (s)
const ckTagPx = (px, end) => { const w = curW(), q = ckNowPx(market, w && w.result); return q && q.price != null && q.t / 1000 > end ? q.price : px; };
// the price of the pages drawn from a calculation (Levels, Live table): the same one and, while there is none, the price that calculation was made at, the
// reference price (calc; also where the levels have no futures prices). The owner, 28 Dec 2026, 6:01 PM ET: they still showed the one of the close
const refT = s => s.ref_time || ((s.forward || {}).options_live ? s.asof : null);      // NDX's own has no stamp in the session: it is as old as the calculation
const pxRef = w => { const s = w.result.summary, L = w.result.mapped || s; return L.futures_equiv_of_ref ?? s.ref_price; };
function pxNow(w){
  const q = (w.result.mapped || /_FOP$/.test(w.source)) && ckNowPx(w.market, w.result);
  return q && (q.live || !q.pass) ? q : {price: pxRef(w), t: Date.parse(refT(w.result.summary)), calc: true};
}
// ... as text, and where it is from with its time: a trade changes the marked parts (ckTick)
const pxTxt = (w, q, tag = "span") => q.calc ? num(q.price) : `<${tag} data-px="${esc(w.market)}">${ckPxTxt(w.market, q)}</${tag}>`;
const pxFrom = (w, q) => q.calc ? refAt(refT(w.result.summary)) : ` · <span data-pxs="${esc(w.market)}">${esc(q.src)}</span> · <span data-pxt="${esc(w.market)}">${esc(q.live ? ckAtTxt(q) : refAt(q.t).slice(3, -3))}</span> ET`;
const pxHead = (w, q) => `${esc(w.market)} ${!q.calc ? "futures" : w.result.mapped ? "equiv. of " + esc(w.source) : esc(w.source)}${pxFrom(w, q)}`;
const CK_ETF = {NQ: "QQQ", ES: "SPY"};
function ckLiveTip(m){
  const x = livePx[m] || {};
  if(x.way === "feed") return (x.k === 1 ? `Live: ${m} from a futures feed, to the second, a tick or two from the exchange's own print (95 of 100 closing prices within ${m === "ES" ? "0.5" : "1.25"} points).`
    : `Live estimate: a futures feed that still has the ${m} contract expiring next, converted to the new one by the newest free minutes of both.`) + (x.credit ? ` ${x.credit}, this PC only.` : "");
  return `Live estimate: ${CK_ETF[m]}'s live price, scaled to ${m} by the newest free ${m} minutes (about 10 minutes old). While there are none: the price ${m === "NQ" ? "NDX" : "SPX"} options gave the latest calculation, moved by ${CK_ETF[m]}. Seconds old; Data health says how far it was from ${m}'s own bars.`;
}
