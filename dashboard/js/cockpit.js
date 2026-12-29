// The Cockpit, the start page: the session on one screen, its gauges, the field, the chart, the timeline and the day's replay.

// ---------- Cockpit: one screen for the session. Every number is one the engine already computes, except the regime line
// (ckRegimeLine: its own test and an independent recount). Levels, σ and the plan come from the latest calculation; price
// is the newest of three, with its source and time (ckNewest): that calculation's own, the 1-minute candle, the quote.
const CK_TOUCH = 0.01, CK_MOVE = 0.25, CK_HZ = 15;   // the track record's first-touch rule (trackrecord/reactions.py TOUCH, MOVE) at 15 minutes
const CK_FAR = 2;                                   // a level beyond 2σ dims
const CK_FRESH_S = 180;                             // a candle that closed over 3 minutes before a snapshot is too old to plot against it
                                                    // (candles come about 10 minutes late: the point waits for its own)
// σ to zero gamma at each saved snapshot: (close of the last candle that had closed by the snapshot − that snapshot's ZG in
// futures) ÷ today's σ. candles [[open time s, o, h, l, c]], tfS their length; columns [{t, zg (index)}], only from..to
function ckRegimeLine(candles, columns, factor, offset, sigma, tfS, from, to){
  if(!(sigma > 0) || !candles.length) return [];
  const out = []; let i = -1;
  for(const c of [...columns].sort((a, b) => a.t - b.t)){
    if(c.zg == null || c.t < from || c.t > to) continue;
    while(i + 1 < candles.length && candles[i + 1][0] + tfS <= c.t) i++;
    if(i < 0 || c.t - (candles[i][0] + tfS) > CK_FRESH_S) continue;
    out.push([c.t, (candles[i][4] - colFut(c, "zg", factor, offset)) / sigma]);   // its own map
  }
  return out;
}
// the first touch of each level after the cash open, on 1-minute futures bars [[minute after the open, high, low, close]]
// (the rule of trackrecord/reactions.py react): a level above the open is tested from below, the first bar within 1% of σ
// touches it; 15 minutes later a close past it by a quarter of the 15-minute move (σ × √(15 / session minutes)) is a break,
// back by as much a bounce, else a stall. "pending" until that minute has a bar; not judged when it would run past the close.
function ckTouches(bars, open, levels, sigma, closeMin){
  const out = {}, tol = CK_TOUCH * sigma, th = CK_MOVE * sigma * Math.sqrt(CK_HZ / closeMin);
  if(!bars.length || !(sigma > 0)) return out;
  const lastM = bars[bars.length - 1][0];
  for(const [name, L] of levels){
    if(L == null || Math.abs(L - open) <= tol) continue;
    const side = L > open ? 1 : -1, k = bars.findIndex(b => side > 0 ? b[1] >= L - tol : b[2] <= L + tol);
    if(k < 0) continue;
    const t0 = bars[k][0], r = out[name] = {minute: t0, side, out: null, broke: null};
    if(t0 + CK_HZ >= closeMin) continue;
    if(lastM < t0 + CK_HZ){ r.out = "pending"; continue; }
    const prior = bars.filter(b => b[0] <= t0 + CK_HZ), through = (prior[prior.length - 1][3] - L) * side;
    r.out = through >= th ? "break" : through <= -th ? "bounce" : "stall";
    if(r.out === "break") r.broke = t0 + CK_HZ;
  }
  return out;
}
// the open's levels and their first touches, for the ladder of the levels now: a name keeps its touch only while its level is still
// where it was at the open (within 3% of σ, the basis' drift). A level that moved, or tomorrow's expiry after the close, was
// never touched at that time: the ladder said "C2: broke 9:54 AM" of a level first computed that evening (21 Dec 2026)
function ckKept(touches, open, now, sigma){
  const out = {}, was = Object.fromEntries(open);
  for(const [name, L] of now) if(touches[name] && L != null && was[name] != null && Math.abs(L - was[name]) <= 0.03 * sigma) out[name] = touches[name];
  return out;
}
// the Cockpit's levels, the highest first: one list for the chart, the ladder, the map and the next level each way (until 28 Dec 2026 the ladder told levels
// two points apart that the chart and TradingView draw as one). Each row of ckWeight with its state. k: {lv, shares, price, sigma, flip, tests: what price did at the
// levels by the level watch's rule (watch.js), or null: then the open's first touches count}. over: since when price is past it (ms)
function ckRows(k, touches = {}, open = 0){
  return ckWeight(k.lv, k.shares, k.price, k.flip).map(r => {
    const pts = k.price == null ? null : r.p - k.price, sig = pts != null && k.sigma > 0 ? pts / k.sigma : null, v = k.tests && k.tests.findLast(v => drSame(v.price, r.p)), t = k.tests ? null : r.names.map(n => touches[n]).find(x => x && x.broke != null);
    const over = v && v.ended === "through" ? v.end * 1000 : t ? open + t.broke * 60000 : null;
    return {...r, name: r.names.join(" · "), pts, sig, over, state: over != null ? "broken" : sig != null && Math.abs(sig) > CK_FAR ? "dim" : "",
      weak: r.names.every(n => (r.share == null ? CK_RANK : /^[CP][1-9]$/).test(n)) && !wtSize(r.share)};      // small type: a rank with under a tenth, as on the chart
  });
}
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
const ckSg = (x, d) => x == null || !isFinite(x) ? "-" : (x > 0 ? "+" : x < 0 ? "−" : "") + num(Math.abs(x), d);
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
  let got = null; livePxBusy = now;
  try { got = (await okJson(await fetchFresh("/api/live-price" + liveSince()))).markets || {}; } catch(e){}
  livePxBusy = 0; if(lineOn()) return;                       // the line spoke meanwhile, and knows better
  livePx = got || {}; if(!got) livePxNext = Date.now() + 30000;
  else { livePxT = Date.now(); if(!Object.values(got).some(x => x.price != null)) livePxNext = livePxT + 10000; liveClock(); }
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
  livePx = lineJoin(livePx, msg); liveClock();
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
// quiet second, whose price is only old, moves nothing
function liveClock(){
  const ages = Object.values(livePx).filter(x => x.way === "feed" && x.price != null).map(x => livePxT - x.t * 1000);
  if(ages.length){ liveOff = Math.min(...ages, liveOff == null ? 3000 : liveOff + .02 * Math.min(1000, livePxT - liveOffT)); liveOffT = livePxT; }
}
// the time left until a candle of `min` minutes closes, "00:42"; "" without a live price, and once the futures have shut: their last price stays
// live for two minutes, but no candle follows
function ckLeft(min){
  const now = Date.now() - liveOff; if(!ckLive(market) || ["CLOSED", "HOLIDAY"].includes(stateAt(now))) return "";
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
function estBars(h){
  const x = livePx[market], step = (parseInt(h.tf, 10) || 1) * 60, end = hmReach(h), out = [];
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
const ckEst = h => ckReplay != null || !h || h._key !== market ? [] : estBars(h);
const ckPxTxt = (m, q) => num(q.price, q.live && !q.own && m !== "ES" ? 0 : 2);      // an estimate within a point (NQ) or a tick (ES)
const ckAtTxt = q => q.live ? new Date(q.t).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit", second: "2-digit"}) : tmET(q.t);
let ckHm = null, ckHmBad = null, ckView = null, ckWeights = [], ckPulseT = null;          // ckView: ckHm, or ckHm as it stood at the replay time; ckWeights: the chart's levels (ckWeight)
// the price chart's candle size and Director's (owner, 28 Dec 2026), each this browser's own choice. The page's touches, timeline and prices stay on the minutes
const CK_TF = ["1m", "2m", "3m", "5m", "15m"], DR_TF = ["1m", "5m"];
const tfKept = (key, all) => { const t = store.get(key); return all.includes(t) ? t : all[0]; };
const tfMark = (id, t) => [...$(id).children].forEach(b => b.setAttribute("aria-selected", String(b.dataset.k === t)));
let ckTf, drTf, ckBars = null;
const ckStep = () => parseInt(ckTf, 10) * 60;
// what the chart draws: the 1-minute data itself, or its candles of the chosen size, made once for each answer
function ckShown(){
  if(!ckHm || ckTf === "1m") return ckHm;
  return ckBars && ckBars._of === ckHm && ckBars.tf === ckTf ? ckBars : ckBars = hmGroup(ckHm, parseInt(ckTf, 10));
}
// of the view that shows; a size Director does not have opens the price chart
function ckSetTf(t){
  const film = ckOn() && DR_TF.includes(t), view = film ? "director" : "chart";
  if(film) store.set("gex.drtf", drTf = t); else store.set("gex.cktf", ckTf = t);
  tfMark("ckTfs", ckTf); tfMark("drTfs", drTf); CKC.reset();
  if(page !== "cockpit" || ckScreen !== view) ckSetView(view); else if(data) renderCockpit();
}
for(const id of ["ckTfs", "drTfs"]) $(id).onclick = e => { const b = e.target.closest("button"); if(b) ckSetTf(b.dataset.k); };
// as stored: at the start, and in a window of its own (Director popped out, a Sandbox tile) when the page's choice changes
function ckTfRead(){
  ckTf = tfKept("gex.cktf", CK_TF); drTf = tfKept("gex.drtf", DR_TF);
  tfMark("ckTfs", ckTf); tfMark("drTfs", drTf);
}
ckTfRead();
// the countdowns, on the page that shows
const ckClocks = () => page === "heatmap" ? HMC.clock() : page === "cockpit" && ({director: drCount, telescope: teClock}[ckScreen] || CKC.clock)();
const ckUrl = () => STATIC ? `data/heatmap-${market}-1m.json` : `/api/heatmap?market=${encodeURIComponent(market)}&tf=1m`;
const CKC = heatChart($("ckChart"), $("ckTip"), $("ckMsg"), {data: () => ckShown(), span: () => "today", showLv: () => false, showVw: () => true, heat: () => false,   // a clean chart (owner, 9 Dec 2026)
  weight: () => ckWeights, tell: q => ckTell(q), now: (px, end) => ckTagPx(px, end), redraw: () => renderCockpit(), until: () => ckReplay, est: ckEst, key: () => market});
let ckAsked = null;          // the market whose chart is on its way: opening the page asked for it twice
async function loadCockpit(){
  ckAsked = market;
  try { await ckFetch(); } finally { if(ckAsked === market) ckAsked = null; }
}
async function ckFetch(){
  if(ckScreen === "chart" && !(await needCharts())){ ckHmBad = market; $("ckMsg").textContent = LC_FAIL; $("ckMsg").hidden = false; if(data) renderCockpit(); return; }
  const want = market;
  if(ckHm && ckHm._key !== want) CKC.hold();
  if(ckHm && ckHm._key !== want) ckReplay = null;   // a replay belongs to the market it was started on
  try { const got = await okJson(await fetchFresh(ckUrl())); if(want !== market) return; ckHm = got; ckHm._key = want; ckHmBad = null; }
  catch(e){ if(want === market) ckHmBad = want; $("ckMsg").textContent = "Chart: " + offline(e); $("ckMsg").hidden = false; }
  if(want === market && data){ renderCockpit(); renderTicker(); }
}
// the quote tape's futures last, or null
function ckQuote(m){
  const q = quotes && (quotes.quotes || []).find(x => x.label === m && x.kind === "future" && !x.stale && x.price != null);
  return q ? {price: q.price, t: Date.parse(q.time), src: "Yahoo quote, delayed"} : null;
}
// the newest 1-minute close on hand for the market, or null
const ckBar = (H, m) => { const c = H && H._key === m && H.candles.length ? H.candles[H.candles.length - 1] : null, L = c && H.last;
  return c && (L && L[0] >= c[0] + 60 ? {price: L[1], t: L[0] * 1000, src: "Yahoo's last trade, delayed"} : {price: c[4], t: (c[0] + 60) * 1000, src: "Yahoo 1-min bar, delayed"}); };
// a market's price now, one for every place that shows it: the bar on top, the Cockpit, mission control, the level alerts.
// 24 Dec 2026, 1:19 PM ET: the bar on top had the price of a calculation 16 minutes old, the Cockpit a newer one
const ckNowPx = (m, r) => ckNewest([ckBar(ckHm, m), ckQuote(m), r && ckPassPrice(r, ckPhase(Date.now(), data.calendar, r.summary.asof).key), ckLive(m)]);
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
// everything the cockpit shows, from the latest calculation and the 1-minute data: null fields are "unavailable"
function ckState(){
  const w = curW(), r = w && w.result, s = r && r.summary, M = r && (r.mapped || s), S = r && r.session;
  const em = M && (M.extras || {}).expected_move || {}, sigma = em.daily_points_fut ?? em.daily_points ?? null;
  const H = ckView || ckHm;
  // in a replay: every level of the newest snapshot this PC saved by then (/api/levels-at, with that snapshot's own
  // mapping and σ); the public site keeps only zero gamma and the walls for past times (the heatmap's columns)
  // (futures prices only: a snapshot saved without a futures mapping has index levels, which the chart can't show)
  // while a new minute's answer loads, an answer already had stays (no ladder collapsing to three levels at every step
  // of a drag: owner, 18 Dec 2026): the newest snapshot among them saved by the new minute, never a later one (ckRpHeld)
  const exact = ckReplay != null && ckRpLv && ckRpLv.t === ckReplay && ckRpLv.market === market;
  const held = ckReplay != null && !exact ? ckRpHeld(ckRpSeen, ckReplay, market, Date.now()) : null;
  if(held) ckRpLv = held;
  const rpHeld = !!held, rpOk = rpHeld || (exact && ckRpLv.levels && ckRpLv.space === "futures");
  const rpOld = rpOk ? ckRpOld(Date.parse(ckRpLv.asof), ckReplay * 1000) : "";
  const lv = rpOk ? {regime: ckRpLv.regime, ...ckRpLv.levels} : ckReplay != null && H ? ckSavedLevels(H.columns[H.columns.length - 1], H.factor, H.offset) : {...(S && S.levels), ...ckRanks(M)}, zg = lv.ZG ?? (ckReplay != null ? null : pickP(M && M.zero_gamma));
  const why = !w ? "no calculation for " + market : !r ? (w.health && w.health.last_error ? "the options source failed: see Data health" : "the first calculation has not finished")
    : s.status === "UNAVAILABLE" ? "the last calculation was unavailable: see Data health" : "";
  const ph = ckPhase(Date.now(), data && data.calendar, s && s.asof);
  const px = (ckReplay == null ? ckNowPx(market, r) : ckBar(H, market)) || {price: null, t: null};
  const shares = rpOk ? ckRpLv.shares || {} : ckReplay == null ? levelShares(M) : {};
  // the heaviest line of all expiries and what price did at the lines (watch.js): of the replayed time in a replay; in the session the tests since the open count, before it the night's
  const lw = lwOf(market), hx = !lw ? null : ckReplay == null ? lw : ckReplay > lw.from ? lwAt(lw, ckReplay) : null, o = ph.open ? Date.parse(ph.open) / 1000 : 0, tests = hx && hx.tests.filter(v => !(o >= hx.from && hx.asof >= o) || v.at >= o);
  if(hx && hx.heaviest) lv.heavy = hx.heaviest.price;
  return {w, s, M, S, lv, shares, hx, tests, win: rpOk ? "" : emWindow(em), sigma: rpOk && ckRpLv.sigma != null ? ckRpLv.sigma : sigma, zg, why, rpOk, rpHeld, rpOld, price: px.price, priceT: px.t, priceSrc: px.src, pricePass: !!px.pass, live: !!px.live, own: !!px.own,
    ph, flip: ckReplay != null ? flipName(ckReplay * 1000) : flipName(Date.now(), ((M && M.extras) || {}).nearest)};
}
// the first expiry's weaker ranks (C3 to C7, P3 to P7) by name, those that hold a twentieth of the strongest's modeled gamma or more: the ones the
// TradingView indicator gives a line, by the same rule (thinLevels). 28 Dec 2026, the owner with both charts side by side: P3, P4 and P6 were missing here
const CK_RANK = /^[CP][3-9]$/, ckRanks = M => Object.fromEntries(rankedLevels(M).filter(([n]) => CK_RANK.test(n)));
// the levels drawn: the nine watched ones, then the weaker ranks. flip: what the first expiry's flip is called now (flipName)
function ckLevels(lv, flip = "0DTE flip"){ return [["CW", lv.CW], ["C1", lv.C1], ["C2", lv.C2], ["ZG", lv.ZG], [flip, lv.flip], ["P1", lv.P1], ["P2", lv.P2], ["PW", lv.PW], ["Ab1", lv.Ab1], ...Object.entries(lv).filter(([n]) => CK_RANK.test(n))]; }
// the levels by weight, one row for each price, joined as the TradingView indicator joins them: in its order each level joins the nearest row within 0.03% of
// the price; the first at a price gives the price and the colour, the first with a share the bar. One with under a twentieth of the strongest's share gets
// no line. Ab1 has a row only where nothing else stands: the indicator leaves it out. The heaviest line of all expiries (lv.heavy) comes last: its share is
// of another whole, so it brings none, and at a level's price it is that level's row (heavy)
const CK_ORDER = ["C1", "P1", "CW", "PW", "ZG", "C2", "P2", "flip", "C3", "C4", "C5", "C6", "C7", "P3", "P4", "P5", "P6", "P7"], CK_WORDS = {CW: "call wall", PW: "put wall", ZG: "zero gamma"}, CK_HEAVY = "Heaviest line";
function ckWeight(lv, shares, price, flip = "0DTE flip"){
  const rows = [], tol = 3e-4 * (price || 0), top = Math.max(0, ...Object.values(shares || {})), thin = n => (shares || {})[n] < THIN * top, tone = n => n[0] === "C" ? "--pos" : n[0] === "P" ? "--neg" : n === "Ab1" ? "--ag" : n === "heavy" ? "--ink2" : "--zg";
  for(const n of [...CK_ORDER.filter(n => !thin(n)), ...Object.keys(shares || {}).filter(thin), "Ab1", "heavy"]){
    const p = lv[n], share = (shares || {})[n] ?? null, name = n === "flip" ? flip : n === "heavy" ? CK_HEAVY : n; if(p == null || !isFinite(p)) continue;
    const at = rows.filter(r => Math.abs(r.p - p) <= tol).sort((a, b) => Math.abs(a.p - p) - Math.abs(b.p - p))[0];
    if(!at) rows.push({p, names: [name], css: tone(n), tone: tone(n), share, dash: n === "ZG" || n === "flip", ...(n === "heavy" ? {heavy: true} : {})});
    else if(n === "heavy") at.heavy = true;
    else if(n !== "Ab1"){ at.names.push(name); if(at.share == null && share != null) Object.assign(at, {share, tone: tone(n)}); }
  }
  const say = (r, words) => { const t = r.names.map(n => words ? CK_WORDS[n] || n : n === flip ? "flip" : n).join(", "); return t[0].toUpperCase() + t.slice(1); };
  return rows.sort((a, b) => b.p - a.p).map(r => ({...r, says: r.names[0] === CK_HEAVY ? [CK_HEAVY, "Heaviest"] : [say(r, true), say(r, false)], ...(r.names.every(thin) ? {line: false} : {})}));
}
// what stands behind a level, a sentence each, for the pointer: its share, what a wall or a crossing is, since when a level has stood there, its band
function ckFacts(k, r, bands){
  const near = ((k.M && k.M.extras) || {}).nearest || {}, since = ckRowSince(r, k), today = ckReplay == null && near.label === "0DTE";
  const hv = r.heavy && k.hx && k.hx.heaviest, by = hv && lwSold(lwLine(k.hx));
  return [hv && `The heaviest line of all expiries${hv.share == null ? "" : `: ${wtPct(100 * hv.share)} of their modeled net gamma, strikes beside it included`}.`, by && `${by.title}, ${by.list}.`, r.share != null && `${wtPct(r.share)} of ${today ? "the modeled net gamma that expires today" : "the first expiry's modeled net gamma"}, strikes nearby included.`,
    r.names.includes("CW") && "Call wall: the strike above price with the most call gamma, all expiries.", r.names.includes("PW") && "Put wall: the strike below price with the most put gamma, all expiries.",
    r.names.includes("ZG") && "Zero gamma: where the modeled gamma of all expiries changes sign, an estimate.", r.names.some(n => /flip$/i.test(n)) && `${k.flip}: where the first expiry's modeled gamma changes sign, an estimate.`,
    r.names[0] === CK_HEAVY ? `It has the name since ${since ? `${tmET(since)} ET` : "before the futures reopened"}.` : since === null ? "A level has stood here since before the futures reopened." : since ? `A level has stood here since ${tmET(since)} ET.` : "", ckBandTip(bands, r, k.sigma)].filter(Boolean);
}
const ckTell = q => { if(q.fold) return `Outside the picture: ${q.fold.map(f => `<b>${num(f.p, 0)}</b> ${esc(f.says[0])}${f.share == null ? "" : " " + wtPct(f.share)}`).join(", ")}`; if(!q.names) return ""; const k = ckState(); return `<b>${num(q.p, 2)}</b> · ${esc(q.says[0])}<br><span class="c-ink3">${ckFacts(k, q, ckReplay == null ? ckBandsOf(k) : null).map(esc).join("<br>")}</span>`; };
// since when a level has stood at price p without a break (ms), from the day's own readings; null: before the futures reopened, undefined: not known yet
function ckSince(p, k){
  const D = drGot[market], asof = Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof); if(!D || !D.steps) return drBad ? null : undefined;
  const t = ckReplay != null ? ckReplay * 1000 : Date.now(), s = drSince(D.steps, p, t); return s == null ? Math.min(t, asof) : s <= D.a ? null : s;
}
// a line that is only the heaviest one: since when it has the name
const ckRowSince = (r, k) => r.names[0] !== CK_HEAVY ? ckSince(r.p, k) : k.hx.heaviest.since <= k.hx.from ? null : k.hx.heaviest.since * 1000;
// the replay's levels: fetched for the slider's minute (at most one request in flight per pause while dragging)
let ckRpLv = null, ckRpTimer = 0;
// the answers had, by market and minute, for CK_RP_KEEP_MS (a cloud capture pulled later can add a snapshot to a past
// minute); a minute seen again is shown at once, without a request
const ckRpSeen = new Map(), CK_RP_KEEP_MS = 10 * 60 * 1000, CK_RP_MAX = 600;
// the answer to show while minute t (unix s) loads: of those had for market mk, with futures levels, the newest snapshot
// saved by t (never a snapshot saved after t: no look-ahead); null when there is none
// a replay snapshot older, at the slider's minute, than the loosest limit any writer of levels has then (the cloud
// captures': every 15 minutes in the session; the answer does not say who saved it): "5 h 29 min old: over its
// 35-minute limit overnight", else "". The PC asleep or a pass that saved nothing leaves such a hole
function ckRpOld(asofMs, tMs, d = data){
  const F = d && d.freshness, lv = F && F.levels && (F.levels.cloud || F.levels.pc);
  return lv ? overAge(asofMs, "levels", tMs, {...d, freshness: {...F, levels: {pc: lv, hosted: lv}}}) : "";
}
function ckRpHeld(seen, t, mk, now){
  let best = null;
  for(const a of seen.values()){
    if(a.market !== mk || !a.levels || a.space !== "futures" || !a.asof || now - a.got > CK_RP_KEEP_MS) continue;
    const at = Date.parse(a.asof);
    if(at <= t * 1000 && (!best || at > Date.parse(best.asof))) best = a;
  }
  return best;
}
function ckRpWant(t){
  if(STATIC || t == null || (ckRpLv && ckRpLv.t === t && ckRpLv.market === market && !(ckRpLv.retry && Date.now() > ckRpLv.retry))) return;
  const mk = market, had = ckRpSeen.get(mk + "|" + t);
  if(had && Date.now() - had.got <= CK_RP_KEEP_MS){ ckRpLv = had; return; }
  clearTimeout(ckRpTimer);
  ckRpTimer = setTimeout(async () => {
    let got, failed = false;
    try { got = await (await fetch(`/api/levels-at?market=${encodeURIComponent(mk)}&t=${t}`)).json(); }
    catch(e){ got = {unavailable: offline(e)}; failed = true; }
    if(!got.levels && !got.unavailable){ got = {unavailable: got.error || "no answer from this PC"}; failed = true; }
    else if(got.levels && got.space !== "futures") got = {unavailable: got.note || "the snapshot saved by then has no futures mapping"};
    // a failure is shown, and asked again at a render 15 s later (an answer, even "unavailable", is kept for the minute)
    const a = {...got, t, market: mk, got: Date.now(), retry: failed ? Date.now() + 15000 : 0};
    if(!failed){ ckRpSeen.set(mk + "|" + t, a); if(ckRpSeen.size > CK_RP_MAX) ckRpSeen.delete(ckRpSeen.keys().next().value); }
    if(ckReplay !== t || market !== mk) return;
    ckRpLv = a;
    if(page === "cockpit") renderCockpit();
  }, ckDrag ? 150 : 0);
}
// replay: the 1-minute data as it stood at t (unix s): only candles that had closed and snapshots saved by then
function ckAt(hm, t, tfS = 60){
  return {...hm, candles: hm.candles.filter(c => c[0] + tfS <= t), last: null, columns: hm.columns.filter(c => c.t <= t),
    _key: hm._key, _cols: null, _times: null, _starts: null, _days: null, _atlas: null, _atlasKey: null, _replay: t, missing: (hm.missing || []).filter(x => x[1] <= t)};
}
// the levels a past moment can show: only zero gamma and the walls are saved with each snapshot (in futures)
function ckSavedLevels(col, factor, offset){
  return col ? {ZG: colFut(col, "zg", factor, offset), CW: colFut(col, "cw", factor, offset), PW: colFut(col, "pw", factor, offset)} : {};
}
// zero gamma as a price and the side of it the price is on, never a distance: the price is delayed (owner, 24 Dec 2026).
// Recounted by tools/verify_gauges.py
const ckZgText = (price, zg) => zg == null ? ["-", "unavailable"] : [num(zg, 0), price == null ? "no price to compare" : `price is ${price > zg ? "above" : price < zg ? "below" : "at"} it`];
// the gauges, from the latest calculation's own totals (unit: $ of dealer gamma per 1% move)
function ckGauges(s){
  const g = [];
  const pc = s.call_total > 0 && s.put_total != null ? Math.abs(s.put_total) / s.call_total : null;
  g.push({key: "pc", label: "Put / call gamma", text: pc == null ? "-" : num(pc, 2), frac: pc == null ? 0 : Math.min(1, pc / 2), tone: pc == null ? "" : pc > 1 ? "neg" : "pos",
    note: pc == null ? "unavailable" : (pc > 1 ? "put" : "call") + " gamma larger, all expiries"});
  const b = s.by_dte_bucket || {}, k0 = Object.keys(b)[0], sh = k0 && s.gross > 0 ? Math.abs(b[k0].abs) / s.gross : null;
  g.push({key: "near", label: (k0 || "Nearest") + " share", text: sh == null ? "-" : num(sh * 100, 1) + "%", frac: sh || 0, tone: "zg",
    note: sh == null ? "unavailable" : "of all gamma"});
  const hf = s.net != null && s.gross > 0 ? Math.abs(s.net) / s.gross : null;
  g.push({key: "hedge", label: "Net gamma", text: s.net == null ? "-" : money(s.net), frac: hf || 0, tone: s.net == null ? "" : s.net >= 0 ? "pos" : "neg",
    note: s.net == null ? "unavailable" : `per 1% move: modeled dealers ${s.net >= 0 ? "long" : "short"} gamma`});
  return g;
}
function ckGaugeHtml(g, asof){
  return `<div class="ck-g"><span class="eyebrow">${esc(g.label)}</span><div class="ck-gv"><svg class="ck-arc" viewBox="0 0 64 36" aria-hidden="true">
    <path d="M4 32a28 28 0 0 1 56 0" class="trk" pathLength="100"/><path d="M4 32a28 28 0 0 1 56 0" class="fil ${g.tone}" pathLength="100" stroke-dasharray="${(g.frac * 100).toFixed(0)} 100"/></svg>
    <b class="ck-gn">${esc(g.text)}</b></div><span class="ck-tag">${esc(g.note)}${asof ? ` · as of ${esc(asof)} ET` : ""}</span></div>`;
}
let vixCk = null, vixCkAsked = false;
function ckVixGauge(){                                   // the hosted site only: data/vix-spx.json (owner, 8 Dec 2026)
  if(!STATIC) return "";
  if(!vixCkAsked){ vixCkAsked = true; fetchFresh(API.vixspx).then(r => r.json()).then(j => { vixCk = j; if(page === "cockpit") renderCockpit(); }).catch(() => { vixCk = {unavailable: offline()}; }); }
  const st = vixCk && vixCk.stats;
  if(!st) return `<div class="ck-g"><span class="eyebrow">VIX, 5-year percentile</span><span class="ck-tag">${vixCk && vixCk.unavailable ? "unavailable: " + esc(vixCk.unavailable) : "loading"}</span></div>`;
  return ckGaugeHtml({label: "VIX, 5-year percentile", text: num(st.vix_pct, 1) + "th", frac: st.vix_pct / 100, tone: st.vix_pct >= 50 ? "neg" : "pos",
    note: `VIX ${num(st.vix_last, 2)} · n ${vixCk.n} days`}, dayName(st.vix_last_date));
}
// the session ribbon: events, first touches and zero-gamma crossings from the session start to now; drag to replay
let ckReplay = null, ckMode = "", ckRpEnd = null;
// the chart's place: Director (director.js), the price chart or Telescope (telescope.js), by the three buttons along the card's edge or V, one after the other.
// This browser remembers it
const CK_VIEWS = [["director", "Director"], ["chart", "Price chart"], ["telescope", "Telescope"]], ckViewOf = v => CK_VIEWS.some(x => x[0] === v) ? v : "director";
let ckScreen = EMBED ? {"cockpit.director": "director", "cockpit.telescope": "telescope"}[EMBED.card] || "chart" : ckViewOf(store.get("gex.ck.screen", "director"));
const ckOn = () => ckScreen === "director";
const ckMark = () => { $("cockpitView").classList.toggle("ck-film", ckOn()); $("cockpitView").classList.toggle("ck-tele", ckScreen === "telescope"); };
ckMark();
document.querySelectorAll(".ck-chart").forEach(c => { c.insertAdjacentHTML("beforeend", `<div class="ck-swap" role="tablist" aria-orientation="vertical" aria-label="The chart's place">${CK_VIEWS.map(([v, name]) => `<button type="button" role="tab" data-v="${v}" aria-selected="${v === c.dataset.v}" title="${name} (V: the next view)">${name}</button>`).join("")}</div>`);
  c.querySelectorAll(".ck-swap button").forEach(b => b.onclick = () => { if(b.dataset.v !== ckScreen) ckSetView(b.dataset.v); }); });
function ckSetView(v = CK_VIEWS[(CK_VIEWS.findIndex(x => x[0] === ckScreen) + 1) % CK_VIEWS.length][0]){
  const held = document.activeElement && !!document.activeElement.closest(".ck-swap");
  store.set("gex.ck.screen", ckScreen = v); ckMark(); if(page !== "cockpit") return setPage("cockpit");
  drFree(); CKC.reset(); if(data) renderCockpit(); if(v === "chart") loadCockpit(); settle();      // the chart's library loads now, on the first time
  if(held) document.querySelector(`.ck-chart[data-v="${v}"] .ck-swap [data-v="${v}"]`).focus();
}
// where the ribbon and the replay slider end (unix s): now while the futures trade; while they are shut (CLOSED or
// HOLIDAY, marketcal's states) the newest 1-minute bar's end, so the range stops growing after the halt. Over a weekend
// it grew to "now", and the thumb of a replay crept left (owner, 19 Dec 2026)
function ckRibEnd(nowS, state, lastBarS){
  return (state === "CLOSED" || state === "HOLIDAY") && lastBarS != null ? Math.min(nowS, lastBarS + 60) : nowS;
}
// what a mark on the timeline is worth: the walls, zero gamma and the regime tall, the ranked levels short
const CK_TALL = {CW: 1, PW: 1, ZG: 1, regime: 1};
const ckHr = t => (ckHr.f || (ckHr.f = new Intl.DateTimeFormat("en-US", {...ET, hour: "numeric"}))).format(new Date(t * 1000));
// the day's shape: the high and the low of every few minutes (some 300 steps across), as one closed outline in a 1000 x 100 box;
// {d, y: price -> 0..100}
function ckShape(bars, from, to){
  const B = new Map(), st = Math.max(1, Math.ceil((to - from) / 18000)) * 60;
  for(const c of bars){ const t = Math.floor(c[0] / st) * st, b = B.get(t); if(!b) B.set(t, [c[2], c[3]]); else { b[0] = Math.max(b[0], c[2]); b[1] = Math.min(b[1], c[3]); } }
  const xs = [...B].sort((a, b) => a[0] - b[0]);
  if(xs.length < 2) return null;
  const hi = Math.max(...xs.map(x => x[1][0])), lo = Math.min(...xs.map(x => x[1][1])), y = p => 96 - (p - lo) / Math.max(1e-9, hi - lo) * 92;
  const X = t => ((Math.min(to, t + st / 2) - from) / (to - from) * 1000).toFixed(1), out = []; let part = [];
  xs.forEach((x, i) => { if(i && x[0] - xs[i - 1][0] > 900){ out.push(part); part = []; } part.push(x); }); out.push(part);      // no bars, no outline
  return {y, d: out.filter(p => p.length > 1).map(p => "M" + p.map(([t, b]) => `${X(t)} ${y(b[0]).toFixed(1)}`).join("L") + "L" + p.slice().reverse().map(([t, b]) => `${X(t)} ${(y(b[1]) + 0.8).toFixed(1)}`).join("L") + "Z").join("")};
}
function ckRibbon(from, to, now, events, touches, openIso, line, loading, day = {}){       // to: the cash close when it is ahead, so coming releases show
  if(loading) return `<div class="ck-tl" role="status"><span class="ck-tag">loading the 1-minute bars</span></div>`;
  if(from == null || !(to > from)) return `<div class="expl">Timeline unavailable: no session start in the loaded candles.</div>`;
  const X = t => ((t - from) / (to - from) * 100).toFixed(2) + "%", o = openIso ? Date.parse(openIso) / 1000 : null;
  const ev = events.filter(e => { const t = Date.parse(e.time) / 1000; return t >= from && t <= to; });
  // what price did at the levels: every visit of the day (watch.js), or on a copy without that the first touches since the open. [names, time, how it ended, price, visit]
  const at0 = Object.fromEntries(day.open || []), tc = day.tests ? day.tests.filter(v => v.at >= from && v.at <= to).map(v => [v.names.map(n => n === "flip" ? flipName(v.at * 1000) : n).join(" · "), v.at, {through: "break", turned: "bounce"}[v.ended], v.price, v])
    : Object.entries(touches).filter(() => o != null).map(([n, r]) => [n, o + r.minute * 60, r.out, at0[n]]);
  const fl = line.filter((x, i) => i && Math.sign(x[1]) !== Math.sign(line[i - 1][1]) && x[1] !== 0);
  const mk = (t, cls, label, style = "") => `<button type="button" class="ck-mk ${cls}" data-t="${t}" style="left:${X(t)}${style}" aria-label="${esc(label)}" title="${esc(label)}"></button>`;
  const S = ckShape(day.bars || [], from, to), c1 = day.close ? Date.parse(day.close) / 1000 : null;
  const nm = {ZG: "zero gamma", CW: "call wall", PW: "put wall", regime: "the regime"}, moves = (day.moves || []).map(c => [Date.parse(c.t) / 1000, c]).filter(x => x[0] >= from && x[0] <= to);
  // which side of zero gamma the price was on, from reading to reading (none for longer than an hour: left empty)
  const seg = []; line.forEach((x, i) => { const s = x[1] >= 0 ? "pos" : "neg", e = Math.min(to, i + 1 < line.length ? line[i + 1][0] : x[0] + 60), l = seg[seg.length - 1];
    if(e <= x[0] || e - x[0] > 3600) return; if(l && l[2] === s && l[1] === x[0]) l[1] = e; else seg.push([x[0], e, s]); });
  const hrs = []; for(let t = Math.ceil(from / 3600) * 3600; t < to; t += 3600) hrs.push(t);
  const every = Math.max(1, Math.ceil(hrs.length / 12));
  // what was counted: each kind there is with its number, the kinds there are none of in one breath
  const kinds = [!day.noEv && [ev.length, "high-impact release", "s"], !day.noTc && (day.tests ? [tc.length, "visit", "s", " to a level"] : [tc.length, "first touch", "es", " (delayed 1-minute bars)"]), line.length > 1 && [fl.length, "zero-gamma crossing", "s"], !day.over && [moves.length, "level move", "s"]].filter(Boolean);
  const none = new Intl.ListFormat("en-GB", {type: "disjunction"}).format(kinds.filter(x => !x[0]).map(x => x[1]));
  return `<div class="ck-tl" role="group" aria-label="Session timeline"><div class="ck-tn"><span>Price</span><span>Levels moved</span><span>Side of zero gamma</span></div>
    <div class="ck-tb" data-a="${from}" data-b="${to}"><div class="ck-t1">${o != null && o < to ? `<i class="cash" style="left:${X(Math.max(from, o))};width:calc(${X(Math.min(to, c1 || to))} - ${X(Math.max(from, o))})"></i>` : ""}
        ${S ? `<svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true"><path d="${S.d}"/></svg>` : ""}
        ${ev.map(e => mk(Date.parse(e.time) / 1000, "ev", `${tmET(Date.parse(e.time))} ET ${e.title}`)).join("")}
        ${tc.map(([n, t, out, p, v]) => mk(t, "tc " + (out || ""), v ? `${n} ${num(p, 0)} reached from ${v.from} ${tmET(t * 1000)} ET${v.ended ? `, ${lwDid(v)}` : ""}` : `${tmET(t * 1000)} ET first touch of ${n} ${p != null ? num(p, 0) : ""}${out ? ": " + out : ""}`, S && p != null ? `;top:${Math.min(96, Math.max(4, S.y(p))).toFixed(1)}%` : "")).join("")}</div>
      <div class="ck-t2">${moves.map(([t, c]) => mk(t, `mv ${CK_TALL[c.what] ? "tall " : ""}${/^C/.test(c.what) ? "pos" : /^P/.test(c.what) ? "neg" : ""}`, `${tmET(t * 1000)} ET ${c.what === "flip" ? flipName(t * 1000) : nm[c.what] || c.what} ${chgPair(c)}${whyShort(c) ? ": " + whyShort(c) : ""}`)).join("")}${day.over ? `<span class="ck-tag">listed for the current session only</span>` : ""}</div>
      <div class="ck-t3">${seg.map(s => `<i class="${s[2]}" style="left:${X(s[0])};width:calc(${X(s[1])} - ${X(s[0])})"></i>`).join("")}${fl.map(x => mk(x[0], "rg", `${tmET(x[0] * 1000)} ET price crossed zero gamma (${x[1] > 0 ? "above" : "below"})`)).join("")}</div>
      ${now < to ? `<i class="ahead" style="left:${X(now)}"></i>` : ""}<i class="ph${ckReplay == null ? " live" : ""}" id="ckPh" style="left:${X(ckReplay ?? Math.min(now, to))}"></i>
      <input type="range" id="ckRp" style="width:calc(${X(Math.min(now, to))} + 14px)" min="${from}" max="${Math.floor(now)}" step="60" value="${ckReplay ?? Math.floor(now)}" aria-label="Replay the session: drag to a time; arrow keys step a minute, Shift 15 minutes">
      <div class="ck-hrs" aria-hidden="true">${hrs.filter((t, i) => i % every === 0 && (o == null || Math.abs(t - o) > (to - from) * 0.035)).map(t => `<span style="left:${X(t)}">${esc(ckHr(t))}</span>`).join("")}${o != null && o > from && o < to ? `<span class="o" style="left:min(${X(o)},calc(100% - 3.6em))">${esc(tmET(o * 1000).replace(/^[A-Z][a-z]+ (\d+ )?/, ""))} open</span>` : ""}</div></div></div>
    <div class="ck-rib-ctl"><span class="ck-rpt" id="ckRpT">${ckReplay == null ? "" : esc(tmET(ckReplay * 1000)) + " ET"}</span><button class="btn ghost${ckReplay == null ? " ck-off" : ""}" id="ckLive">Back to live</button>
      <span class="ck-tag">${[day.name ? `<b>${esc(day.name)}</b>` : "", esc(day.noEv || ""), esc(day.noTc || ""), line.length < 2 ? "zero-gamma crossings unavailable: fewer than two readings" : "",
        ...kinds.filter(x => x[0]).map(([n, what, s, how = ""]) => `${n} ${what}${n === 1 ? "" : s}${how}`), none && `no ${none}`].filter(Boolean).join(" · ")}</span></div>`;
}
let ckRpRaf = 0;
function ckWire(){
  document.querySelectorAll(".ck-mk").forEach(g => g.onclick = () => { const t = Number(g.dataset.t), ch = CKC.chart; if(ckScreen !== "chart") drTo(Math.min(Date.now() - 1, t * 1000 + 120e3)); else if(ch) CKC.mine(), ch.timeScale().setVisibleRange({from: t - 60 * ckStep(), to: t + 60 * ckStep()}); });
  // the slider is kept while in use (renderCockpit skips rebuilding the ribbon): rebuilt under the pointer, it dropped
  // the drag after one step, so it only jumped on click (owner, 11 Dec 2026). One render per frame while dragging.
  const rp = $("ckRp"); if(rp){
    // while dragging only the thumb and its time label move; the full redraw waits for a pause or the release, so
    // the drag stays smooth (a whole Cockpit render per step made it stutter: owner, 11 Dec 2026)
    // each frame of a drag re-renders the cards and moves the chart's curtain (no chart rebuild, no zoom change)
    const full = () => { cancelAnimationFrame(ckRpRaf); ckRpRaf = 0; ckDrag = false; if(ckReplay == null) CKC.reset(); renderCockpit(); };
    rp.oninput = () => { drFree(); ckReplay = Number(rp.value) >= Number(rp.max) - 60 ? null : Number(rp.value);
      // the button keeps its space: showing or hiding it resized the slider under the pointer at the live end
      const lv = $("ckLive"); if(lv) lv.classList.toggle("ck-off", ckReplay == null);
      const tl = $("ckRpT"); if(tl) tl.textContent = ckReplay == null ? "" : tmET(ckReplay * 1000) + " ET";
      const ph = $("ckPh"); if(ph){ const d = ph.parentNode.dataset; ph.style.left = ((rp.value - d.a) / (d.b - d.a) * 100).toFixed(3) + "%"; ph.classList.toggle("live", ckReplay == null); }
      $("ckTip").classList.remove("on");
      if(!ckRpRaf) ckRpRaf = requestAnimationFrame(() => { ckRpRaf = 0; ckDrag = true; renderCockpit(); ckDrag = false; }); };
    rp.onchange = full;
    rp.onblur = () => renderCockpit();
    // ← → step a minute (the slider's own step); Shift steps 15 minutes; End is live
    rp.onkeydown = e => { if(!e.shiftKey || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
      e.preventDefault(); rp.value = Math.max(+rp.min, Math.min(+rp.max, +rp.value + (e.key === "ArrowRight" ? 900 : -900))); rp.oninput(); full(); };
  }
  const lv = $("ckLive"); if(lv) lv.onclick = () => { drFree(); ckReplay = null; CKC.reset(); renderCockpit(); };   // back to the latest candles
}
// what changed since S.since (the futures' 6 PM ET), newest first (the engine's session.changes)
// A level that goes back to where it was and forth again is one line, at its newest move, with how often and since when: a
// wall can go between the same two strikes several times in an hour (24 Dec 2026)
function chgFold(ch){
  const back = (a, b) => typeof a === "string" || typeof b === "string" ? a === b : Math.abs(a - b) <= 2e-4 * Math.abs(b);   // the mapping moves a strike's price by less than a point
  const last = {}, out = [];
  [...ch].sort((a, b) => Date.parse(a.t) - Date.parse(b.t)).forEach(c => {
    const r = last[c.what];
    if(r && back(c.frm, r.to) && back(c.to, r.frm)) out[r.i] = last[c.what] = {...c, i: r.i, n: r.n + 1, first: r.first};
    else out.push(last[c.what] = {...c, i: out.length, n: 1, first: c.t});
  });
  return out.sort((a, b) => Date.parse(b.t) - Date.parse(a.t));
}
const chgTimes = c => c.n > 1 || c.since ? ` <span class="chg-n">${c.n > 1 ? c.n + "× " : ""}since ${esc(tmET(Date.parse(c.n > 1 ? c.first : c.since)))}</span>` : "";      // since: a crossing that took several readings
const chgOnce = c => c.what === "ZG" || c.what === "flip" ? "not confirmed yet" : "one reading, not confirmed";       // a crossing has to hold for 5 minutes, a strike for two readings
const chgPair = c => c.what === "regime" ? esc(regWord(c.frm)) + " → " + esc(regWord(c.to)) : num(c.frm, 0) + " → " + num(c.to, 0);
function ckChanges(S){
  const nm = {C1: "C1", C2: "C2", P1: "P1", P2: "P2", Ab1: "Ab1", flip: flipName(Date.now()), ZG: "Zero gamma", CW: "Call wall", PW: "Put wall", regime: "Regime", heavy: "Heaviest"};
  const when = noCash() ? wdTime : tmET, name = c => c.what === "flip" ? flipName(Date.parse(c.t)) : nm[c.what] || c.what;      // a Saturday's move says so
  const early = S && S.at && S.since && S.at < Date.parse(S.since);      // a replayed time before the list begins: it cannot say what moved then
  const ch = chgFold(S && S.changes || []), un = S && S.unconfirmed || [], at = [];
  for(const c of [...un.map(c => ({...c, one: true})), ...ch]) at.length && at[at.length - 1][0].t === c.t ? at[at.length - 1].push(c) : at.push([c]);
  const row = c => `<div class="ck-chg${c.one ? " dim" : ""}"${whyText(c) ? ` title="${esc(whyText(c))}"` : ""}><b class="${/^C/.test(c.what) ? "c-pos" : /^P/.test(c.what) ? "c-neg" : ""}">${esc(name(c))}</b><span class="m">${chgPair(c)}</span>`;
  return at.map(g => { const say = g.map(c => c.one ? chgOnce(c) : c.says ?? whyShort(c));
    return `<div class="ck-cg"><span class="ck-ct m">${esc(when(Date.parse(g[0].t))).replace(/^([A-Z][a-z]{2}) (?=\d+:)/, "$1 <br>")}</span><div>${g.map((c, i) => row(c)       // moves in a row for the same reason say it once
      + (say[i] && say[i + 1] !== say[i] || c.n > 1 || c.since ? `<span class="ck-cw">${say[i + 1] !== say[i] ? esc(say[i]) : ""}${chgTimes(c)}</span>` : "") + "</div>").join("")}</div></div>`; }).join("")
    + (ch.some(c => c.what !== "regime" && c.what !== "heavy" && !whyShort(c)) ? `<div class="chg-why-na">Where a move shows no reason, the app had just started or had no earlier value to compare with.</div>` : "")
    + (at.length ? "" : early ? `<div class="expl">Level moves are listed from ${esc(wdTime(Date.parse(S.since)))} ET on: none for the time shown.</div>`
      : `<div class="expl">No level has moved and held for two readings${esc(sinceTxt(S) || " since the session start")}.${shutTxt() ? " " + esc(shutTxt()) : ""}</div>`)
    + chgSteps(S, nm);
}
function ckSetMode(m){
  ckMode = ckMode === m ? "" : m;
  if(ckMode === "mc" && innerWidth < 1366){ ckMode = ""; toast("Mission control needs a window 1366 px or wider"); }
  const v = $("cockpitView"); v.classList.toggle("ck-focus", ckMode === "focus"); v.classList.toggle("ck-mc", ckMode === "mc");
  if(page !== "cockpit") setPage("cockpit"); else renderCockpit();
}
// one line of a ladder: the names, the bar and the share that the chart draws the level by, the price. more: the heaviest line's second line
function ckRowHtml(r, tip = "", cls = "", more = ""){
  return `<div class="ck-row ${r.state}${r.weak ? " weak" : ""}${cls}"${tip ? ` title="${esc(tip)}"` : ""}><span class="ck-n">${ckNames(r)}</span><span class="ck-mid2">${r.share == null ? "" : `<svg class="ck-bar" viewBox="0 0 100 4" preserveAspectRatio="none"><rect width="${Math.max(2, Math.min(100, 2 * r.share)).toFixed(1)}" height="4" class="${r.tone.slice(2)}"/></svg>`}</span><span class="ck-sh">${r.share == null ? "" : wtPct(r.share)}</span><b class="ck-p">${num(r.p, 0)}</b>${more ? `<span class="ck-hv">${esc(more)}</span>` : ""}</div>`;
}
const ckHeavy = (r, x) => r.heavy && x ? lwRow(x, r.names[0] !== CK_HEAVY) : "";
// mission control: NQ and ES side by side, each with its regime and the nearest levels
function ckMission(){
  return ["NQ", "ES"].map(m => {
    const w = data && (data.workers.find(x => x.market === m && x.result)), r = w && w.result;
    if(!r) return `<div class="ck-mcm"><h2>${m}</h2><div class="expl">Unavailable: no calculation for ${m}.</div></div>`;
    const M = r.mapped || r.summary, em = (M.extras || {}).expected_move || {}, sg = em.daily_points_fut ?? em.daily_points, x = lwOf(m), lv = {...(r.session && r.session.levels), ...ckRanks(M), heavy: x && x.heaviest ? x.heaviest.price : null};
    const q = ckNowPx(m, r), px = q ? q.price : M.futures_equiv_of_ref ?? M.ref_price;
    const rows = ckRows({lv, shares: levelShares(M), price: px, sigma: sg, flip: flipName(Date.now(), (M.extras || {}).nearest)}).sort((a, b) => Math.abs(a.pts) - Math.abs(b.pts)).slice(0, 5).sort((a, b) => b.p - a.p);
    return `<div class="ck-mcm"><h2>${m} <span class="ck-tag">${q ? `<span data-pxs="${m}">${esc(q.src)}</span> · <span data-pxt="${m}">${esc(ckAtTxt(q))}</span> ET` : "reference price"}</span></h2>
      <div class="ck-mcn"><b class="ck-big" data-px="${m}">${q ? ckPxTxt(m, q) : num(px, 2)}</b><b class="ck-big ${{POSITIVE: "pos", NEGATIVE: "neg"}[lv.regime || M.regime] || "dim"}">${{POSITIVE: "+γ", NEGATIVE: "−γ"}[lv.regime || M.regime] || "<small>No clear regime</small>"}</b></div>
      ${rows.map(r => ckRowHtml(r, "", "", ckHeavy(r, x))).join("")}
      <span class="ck-tag">levels as of ${esc(tmET(Date.parse(r.summary.asof)))} ET${emWindow(em) ? " · σ " + emWindow(em) : ""}</span></div>`;
  }).join("");
}

// the charm clock (gexsys/clock.py): one column per later time today; prices in this market's units (mapped)
function ckClock(c, replay){
  if(replay) return `<div class="expl">The clock shows the latest calculation; it is not saved for past times.</div>`;
  if(!c) return `<div class="expl">Unavailable: this calculation has no clock yet (the engine computes it from the next snapshot after a restart).</div>`;
  if(c.status !== "ok") return `<div class="expl">Unavailable: ${esc(c.reason || "no clock")}.</div>`;
  const H = c.horizons, pct = x => { if(x == null) return "-"; const r = Math.round(x * 100); return (r > 0 ? "+" : r < 0 ? "−" : "") + Math.abs(r) + "%"; };   // never "−0%"
  // levels on the same strike have the same strength change: one row per strike, its names joined
  const byK = {}; Object.keys(c.levels_at || {}).filter(n => H.some(h => h.levels[n] != null)).forEach(n => (byK[c.levels_at[n]] = byK[c.levels_at[n]] || []).push(n));
  const names = Object.entries(byK).sort((x, y) => y[0] - x[0]).map(([, ns]) => ns);
  const row = (lab, f, cls = "") => `<tr class="${cls}"><th>${lab}</th>${H.map(h => `<td>${f(h)}</td>`).join("")}</tr>`;
  return `<div class="ck-clkw"><table class="ck-clkt"><thead><tr><th>as of ${esc(tmET(Date.parse(c.asof)))} ET</th>${H.map(h => `<th>${esc(tmET(Date.parse(h.t)))}</th>`).join("")}</tr></thead><tbody>`
    + row("Zero gamma", h => num(h.zero_gamma, 0), "lead")
    + row("Call wall", h => num(h.call_wall, 0)) + row("Put wall", h => num(h.put_wall, 0))
    + names.map(ns => row(`${esc(ns.join(" · "))} <i>${num(c.levels_at[ns[0]], 0)}</i>`, h => { const v = h.levels[ns[0]]; return `<span class="${v > 0.05 ? "pos" : v < -0.05 ? "neg" : ""}">${pct(v)}</span>`; })).join("")
    // the hedge flow, + = demand (dealers' purchases): the engine's number is their delta change, the opposite sign, so
    // the clock read -$88M in red beside a positive charm flow on Levels and Bias for the same hour (sweep, 14 Dec 2026)
    + row(`<span title="Modeled dealers' hedge flow from time decay alone: + is demand (their purchases), − is supply (their sales)">Charm flow / h</span>`, h => { const f = h.flow_per_hour == null ? null : -h.flow_per_hour; return `<span class="${f >= 0 ? "pos" : "neg"}">${money(f)}</span>`; })
    + `</tbody></table></div><div class="ck-clkf">${c.pin_candidate != null ? `Pin candidate <b>${num(c.pin_candidate, 0)}</b> · ` : ""}${H[0].contracts.toLocaleString()} contracts in the first column</div>`;
}

// the level bands (gexsys/bands.py): the 80% range of each level when open interest, IV and the ETF ratio move
const CK_BAND_KEY = {"0DTE flip": "flip", Flip: "flip"}, CK_GROUP = {oi: "OI", iv: "IV", ratio: "ETF ratio"};
function ckBandsOf(k){
  const w = curW(), b = w && w.result && w.result.bands;
  return b && b.status === "ok" && b.units === "futures" && k.s && b.chain === k.s.chain ? b : null;
}
function ckBandFor(bands, r){
  if(!bands) return null;
  for(const n of r.names){ const v = bands.levels[CK_BAND_KEY[n] || n]; if(v) return v; }
  return null;
}
// in words, for the pointer (28 Dec 2026: a line of it under every level, and a stripe of it on the chart, were too much to read); "" without one
function ckBandTip(bands, r, sigma){
  const v = ckBandFor(bands, r);
  if(!v) return "";
  const wide = sigma > 0 && v.p90 - v.p10 > 0.5 * sigma, by = Object.entries(v.width_by_group || {});
  const tip = `80% band ${num(v.p10, 0)}–${num(v.p90, 0)}${wide ? ", a wide one," : ""} from ${bands.draws} draws (model) · as of ${tmET(Date.parse(bands.asof))} ET${v.most ? ` · ${CK_GROUP[v.most] || v.most} moves it most` : ""} · width when only one input moves: `
    + (by.length ? by.map(([g, x]) => `${CK_GROUP[g] || g} ${num(x, 0)} pts`).join(", ") : "none")
    + Object.entries(bands.groups || {}).filter(([, g]) => !g.on).map(([n, g]) => ` · ${CK_GROUP[n] || n} not drawn: ${g.why}`).join("")
    + ckBandHeld(bands.groups && bands.groups.iv);
  // the whole band to one side of its level: every draw moved it that way, mostly the open interest a session adds near the price
  const out = v.point == null ? "" : v.point < v.p10 - 0.01 ? "↑" : v.point > v.p90 + 0.01 ? "↓" : "";
  const side = out ? ` · the level sits ${out === "↑" ? "below" : "above"} its own band: ${v.most === "oi" ? "on past sessions open interest near the price grew during the day, and today's shows only tomorrow, so this level may lag" : "the inputs that can move it all move it that way"}` : "";
  const nc = v.no_crossing ? ` · no crossing in ${Math.round(v.no_crossing * 100)}% of draws` : "";
  return tip + side + nc + ".";
}
// the share of gamma whose IV the bands held (bands-v3: no strike of its expiry has a quote to draw it from)
function ckBandHeld(iv){
  if(!iv || !iv.on || iv.held_share == null) return "";
  const p = x => `${Math.round(100 * x)}%`;
  return ` · IV held (not drawn) for ${p(iv.held_share)} of the gamma` + (iv.held_share_nearest != null ? `, ${p(iv.held_share_nearest)} of the nearest expiry's` : "");
}

// the replay curtain: covers the chart right of the replay time, with a line at that time
class ReplayCurtain {
  constructor(){ this.t = null; this._view = {zOrder: () => "top", renderer: () => ({draw: x => this.draw(x)})}; }
  attached(p){ this.chart = p.chart; this.series = p.series; this.requestUpdate = p.requestUpdate; }
  detached(){ this.series = null; }
  updateAllViews(){}
  paneViews(){ return [this._view]; }
  draw(target){
    const hm = ckShown();
    if(this.t == null || !this.chart || !hm || !hm._times || !hm._times.length) return;
    const ts = this.chart.timeScale(), i = ckBarAt(this.t), bar = ts.options().barSpacing || 6, xb = ts.logicalToCoordinate(i);   // whole bars only: half-bar positions read 0
    const x = xb == null ? null : xb - bar / 2, open = ckForming(this.t);
    if(x == null) return;
    target.useBitmapCoordinateSpace(sc => {
      const ctx = sc.context, hr = sc.horizontalPixelRatio, W = sc.bitmapSize.width, H = sc.bitmapSize.height, X = Math.max(0, Math.round(x * hr));
      if(X >= W) return;
      ctx.fillStyle = chBg(); ctx.globalAlpha = 1; ctx.fillRect(X, 0, W - X, H);      // opaque: no candle after it shows
      const now = open && hm._times[i] === open[0];                                    // but the one still open then, as it stood
      if(now){
        const vr = sc.verticalPixelRatio, y = p => Math.round(this.series.priceToCoordinate(p) * vr), w = Math.max(1, Math.round(bar * .8 * hr)), mid = Math.round(xb * hr), line = Math.max(1, Math.floor(hr));
        ctx.fillStyle = open[4] >= open[1] ? chUp() : chDn();
        ctx.fillRect(mid - Math.floor(line / 2), y(open[2]), line, Math.max(1, y(open[3]) - y(open[2])));
        ctx.fillRect(mid - Math.floor(w / 2), Math.min(y(open[1]), y(open[4])), w, Math.max(1, Math.abs(y(open[1]) - y(open[4]))));
      }
      ctx.globalAlpha = 1; ctx.fillStyle = lcVar("--zg"); ctx.fillRect(X + (now ? Math.round(bar * hr) : 0), 0, Math.max(1, Math.round(hr)), H);
    });
  }
}
let ckCurtain = null, ckDrag = false;
// the price range of the bars closed by the replay time t that are in view: the axis never scales to a later bar
function ckRange(t){
  const ts = CKC.chart && CKC.chart.timeScale(), r = ts && ts.getVisibleRange();
  let lo = Infinity, hi = -Infinity;
  for(const c of (ckHm && ckHm.candles) || []){
    if(c[0] + 60 > t) break;
    if(r && (c[0] < r.from || c[0] >= r.to + ckStep())) continue;
    if(c[3] < lo) lo = c[3]; if(c[2] > hi) hi = c[2];
  }
  return hi >= lo ? {priceRange: {minValue: lo, maxValue: hi}} : null;
}
function ckBarAt(t){                                   // the first bar that ends after time t
  const T = ckShown()._times, step = ckStep(); let lo = 0, hi = T.length;
  while(lo < hi){ const m = (lo + hi) >> 1; if(T[m] + step <= t) lo = m + 1; else hi = m; }
  return lo;
}
// the candle that was still open at time t, from the minutes that had closed by then; null on a candle's own edge, and always at 1 minute
function ckForming(t){
  const from = Math.floor(t / ckStep()) * ckStep(), cs = ckHm.candles.filter(c => c[0] >= from && c[0] + 60 <= t);
  return cs.length ? [from, cs[0][1], Math.max(...cs.map(c => c[2])), Math.min(...cs.map(c => c[3])), cs[cs.length - 1][4]] : null;
}
function ckCurtainAt(t){
  const se = CKC.series;
  if(!se) return;
  if(!ckCurtain || ckCurtain.series !== se){ ckCurtain = new ReplayCurtain(); CKC.under(ckCurtain); }
  ckCurtain.t = t;
  // keep the replay time in view: a time left of the chart's window scrolls it, the zoom stays
  const ts = CKC.chart && CKC.chart.timeScale(), r = ts && ts.getVisibleLogicalRange();
  if(t != null && r && ckHm && ckShown()._times && ckShown()._times.length){
    const i = ckBarAt(t), w = r.to - r.from;
    if(i < r.from + w * 0.1 || i > r.to - w * 0.1) ts.setVisibleLogicalRange({from: i - w * 0.7, to: i + w * 0.3});
  }
  if(ckCurtain.requestUpdate) ckCurtain.requestUpdate();
}

// the replay slider stays under the pointer (owner, 18 Dec 2026: it moved while dragging). Cards above it changed height
// (the replay badge, the gauges' note) and cards below it too, which moved the page's scroll near its end. So: during a
// replay the page and the gauges keep at least their live heights, and after each render the scroll is moved by however
// far the slider moved, while the slider is in use or a replay is on
let ckFrozen = false;
function ckFreeze(on){
  // the browser's own scroll anchoring is off meanwhile: it moved the page after this correction (11 px at a time)
  // held: the page, the gauges and the block above the slider (ladder, chart, gauges)
  const v = $("cockpitView"), sc = v.closest("main"), held = [v, $("ckGau"), v.querySelector(".ck-main")].filter(Boolean);
  if(on && !ckFrozen){ ckFrozen = true; held.forEach(e => e.style.minHeight = e.offsetHeight + "px"); if(sc) sc.classList.add("ck-noanchor"); }
  else if(!on && ckFrozen){ ckFrozen = false; held.forEach(e => e.style.minHeight = ""); if(sc) sc.classList.remove("ck-noanchor"); }
}
function renderCockpit(){
  const rp = $("ckRp"), keep = rp && (ckReplay != null || document.activeElement === rp), y0 = keep ? rp.getBoundingClientRect().top : 0;
  ckFreeze(ckReplay != null);
  ckRender(); if(ckOn()) drRender(ckState()); teRender(ckState());
  ghoDraw();                                                  // today against the sessions before (ghosts.js)
  // while frozen the block above the slider only grows: the scroll follows a growth, but nothing can follow a shrink at
  // the page's top (900 px wide it went 1416 to 1306 px in a replay: owner, 19 Dec 2026), so it keeps its tallest height
  const m = ckFrozen && $("cockpitView").querySelector(".ck-main"); if(m) m.style.minHeight = m.offsetHeight + "px";
  const rp2 = $("ckRp"), sc = rp2 && rp2.closest("main");
  if(keep && rp2 && sc){
    const d = rp2.getBoundingClientRect().top - y0; if(Math.abs(d) >= 0.5) sc.scrollTop += d;
    // at the page's end there may be no room left to scroll: the frozen page grows by what is missing, then scrolls
    const left = rp2.getBoundingClientRect().top - y0, v = $("cockpitView");
    if(left >= 0.5 && ckFrozen){ v.style.minHeight = (parseFloat(v.style.minHeight) || v.offsetHeight) + Math.ceil(left) + "px"; sc.scrollTop += left; }
  }
}
// the day's expected range: the session's one move either side of the close it is priced from, and a warning when price is outside it.
// A replayed time has its own σ but no saved centre, so it shows the size alone
function ckRangeHtml(k){
  const em = k.M && (k.M.extras || {}).expected_move || {}, c = em.anchor_fut ?? em.anchor, d = k.sigma, live = ckReplay == null && c != null;
  if(d == null) return `<div class="ck-ro"><span class="eyebrow">Expected range</span><b class="ck-big dim">-</b><span class="ck-tag">unavailable: no expected move in this calculation</span></div>`;
  const z = live && k.price != null ? (k.price - c) / d : null;
  return `<div class="ck-ro"><span class="eyebrow">Expected range${k.win ? "" : " today"}</span><b class="ck-big">${live ? `${num(c - d, 0)}–${num(c + d, 0)}` : "±" + num(d, 0)}</b><span class="ck-tag">${live ? `±${num(d, 0)}${em.anchor_label ? " from the " + esc(em.anchor_label) : ""}` : ""}${k.win ? " · " + esc(k.win) : ""}${
    z != null && Math.abs(z) > 1 ? ` · <b class="c-warn">price is outside it</b>` : ""}</span></div>`;
}
// ---------- if price goes there: the small curve beside the regime (owner, 28 Dec 2026). At each price it is what the modeled gamma of every contract would add up
// to if price stood there and nothing else had changed (result.profile, as the field on Levels draws it). Over the line hedging would lean against moves, under it follow them
let ckGoNow = null, ckGoAt = null, ckGoPx = null;            // the curve on the screen, the price pointed at, the live price
// {q: [[price, net]], lo, hi}: 2.5 expected moves either side of the calculation's own price, more when the price or zero gamma lies further out (with a full move behind zero gamma, to see
// what comes there); in steps of half a move, so a tick moves nothing
function ckGo(r, zg, price, sigma){
  const g = r && r.mapped && r.mapped.mapping, f = g ? g.factor : 1, o = g && g.offset || 0, q = ((r && r.profile) || []).filter(x => isFinite(x.net)).map(x => [x.price * f + o, x.net]);
  if(q.length < 2 || !(sigma > 0) || !q.some(x => x[1])) return null;
  const a = q[0][0], b = q[q.length - 1][0], c = (a + b) / 2, h = sigma / 2, far = d => h * Math.max(5, ...[[zg, 2], [price, 1]].filter(([p]) => p != null && p > a && p < b).map(([p, more]) => Math.ceil((p - c) * d / h) + more));
  return {q, lo: Math.max(a, c - far(-1)), hi: Math.min(b, c + far(1))};
}
// the curve inside the frame, in stretches of one sign, each closed at the price where it changes
function ckGoRuns(G){
  const P = [[G.lo, fieldAt(G.q, G.lo)], ...G.q.filter(x => x[0] > G.lo && x[0] < G.hi), [G.hi, fieldAt(G.q, G.hi)]], out = [];
  P.forEach(([p, v], i) => { const s = v < 0 ? -1 : 1, was = out[out.length - 1]; if(was && was.s === s) return was.pts.push([p, v]);
    if(!was) return out.push({s, pts: [[p, v]]}); const [a, b] = P[i - 1], z = [a + (p - a) * b / (b - v), 0]; was.pts.push(z); out.push({s, pts: [z, [p, v]]}); });
  return out;
}
// what the model says at price t, and the levels price would meet on the way there from px, the nearest first
function ckGoSay(G, t, px, rows){
  const v = fieldAt(G.q, t), near = [0.9985, 1.0015].map(x => fieldAt(G.q, t * x)); if(v == null) return "";      // within 0.15% of zero gamma the engine calls no regime either
  const way = px == null ? [] : rows.filter(r => r.p > Math.min(px, t) && r.p < Math.max(px, t)).sort((a, b) => Math.abs(a.p - px) - Math.abs(b.p - px)).map(r => r.names[0]);
  return `At ${num(t, 0)} hedging ${near[0] != null && near[1] != null && near[0] < 0 !== near[1] < 0 ? "changes sign" : v < 0 ? "follows moves" : "leans against moves"}: ${money(v)} per 1%${way.length ? ` · past ${way.slice(0, 4).join(", ")}${way.length > 4 ? ` and ${way.length - 4} more` : ""}` : ""}`;
}
function ckGoFill(){
  const el = $("ckGo"), G = ckGoNow; if(!el || !G) return;
  const W = el.clientWidth || 240, H = el.clientHeight || 56, y1 = H - 15, runs = ckGoRuns(G), all = runs.flatMap(r => r.pts.map(x => x[1])), top = Math.max(0, ...all), bot = Math.min(0, ...all);
  const X = p => (p - G.lo) / (G.hi - G.lo) * W, Y = v => 3 + (top - v) / (top - bot) * (y1 - 6), y0 = Y(0), at = x => `${X(x[0]).toFixed(1)} ${Y(x[1]).toFixed(1)}`, step = niceStep((G.hi - G.lo) / (W / 44)), ticks = [];
  for(let t = Math.ceil(G.lo / step) * step; t <= G.hi; t += step) if(X(t) > 20 && X(t) < W - 20) ticks.push(t);      // a price whole inside, also in the widest letters
  Object.assign(G, {W, X, Y, y1});
  // a word in the first and the last stretch, when wide enough, at the picture's edge: inside where the stretch is deep enough for it, else over it
  const word = (r, i) => { const w = r.s < 0 ? "follows" : "leans", left = i === 0 && runs.length > 1, wide = X(r.pts[r.pts.length - 1][0]) - X(r.pts[0][0]); if(i && i < runs.length - 1 || wide < 48) return "";
    const under = r.pts.filter(x => left ? X(x[0]) < 48 : X(x[0]) > W - 36).map(x => Y(x[1])), deep = Math.min(...under.map(y => Math.abs(y - y0))) >= 13, y = r.s < 0 ? deep ? y0 + 10 : y0 - 4 : deep ? y0 - 3 : Math.min(...under) - 4;
    return `<text class="w ${r.s < 0 ? "neg" : "pos"}" x="${left ? 2 : W - 2}" y="${Math.max(9, y).toFixed(1)}" text-anchor="${left ? "start" : "end"}">${w}</text>`; };
  el.innerHTML = `<svg width="${W}" height="${H}" aria-hidden="true">${runs.map(r => `<path class="a ${r.s < 0 ? "neg" : "pos"}" d="M${X(r.pts[0][0]).toFixed(1)} ${y0.toFixed(1)}L${r.pts.map(at).join("L")}L${X(r.pts[r.pts.length - 1][0]).toFixed(1)} ${y0.toFixed(1)}Z"/><path class="c ${r.s < 0 ? "neg" : "pos"}" d="M${r.pts.map(at).join("L")}"/>`).join("")}`
    + `<path class="z" d="M0 ${y0.toFixed(1)}H${W}"/>${runs.map(word).join("")}${ticks.map(t => `<text x="${X(t).toFixed(1)}" y="${H - 4}" text-anchor="middle">${num(t, 0)}</text>`).join("")}<g class="n"><path d="M0 0V${y1}"/><circle r="3.5"/></g><g class="t" hidden><path d="M0 0V${y1}"/><circle r="3.5"/></g></svg>`;
  ckGoMove(ckGoPx);
}
// the price's own mark, and the one of the price pointed at with what is said there
function ckGoMove(px){
  const el = $("ckGo"), G = ckGoNow; ckGoPx = px; if(!el || !G || !G.X) return;
  const put = (g, p) => { const v = p == null ? null : fieldAt(G.q, p), on = v != null && p >= G.lo && p <= G.hi; g.toggleAttribute("hidden", !on); if(on){ g.setAttribute("transform", `translate(${G.X(p).toFixed(1)} 0)`); g.lastChild.setAttribute("cy", G.Y(v).toFixed(1)); } };
  put(el.querySelector(".n"), px); put(el.querySelector(".t"), ckGoAt);
  const say = $("ckGoSay"), was = $("ckGoWas"), on = ckGoAt != null, t = on ? ckGoSay(G, ckGoAt, px, G.rows) : ""; say.textContent = t; say.hidden = !on; was.hidden = on;
  const now = on ? ckGoAt : px; if(now != null){ el.setAttribute("aria-valuenow", Math.round(now)); el.setAttribute("aria-valuetext", t || ckGoSay(G, now, null, [])); }
}
// its place grew or shrank after it was drawn (letters that load late, a tile pulled wider): drawn again
const ckNewFit = () => { const n = $("ckNew"); if(n) n.classList.toggle("cut", n.scrollHeight > n.clientHeight + 4); };      // the newest line of What changed: "…" when a move has no room
const ckGoSee = new ResizeObserver(() => { ckNewFit(); const el = $("ckGo"); if(ckGoNow && el && el.clientWidth && Math.abs(el.clientWidth - ckGoNow.W) > 1) ckGoFill(); });
// the pointer reads the curve; with the keys (IF in the search bar, or Tab) the arrows walk along it, Shift five steps at once, Escape ends it
let ckGoKeys = false;                                        // the price pointed at came from the keys: the mouse elsewhere leaves it alone
const ckGoTo = (p, keys = false) => { const G = ckGoNow; ckGoAt = p == null || !G ? null : Math.min(G.hi, Math.max(G.lo, p)); ckGoKeys = keys && ckGoAt != null; ckGoMove(ckGoPx); };
document.addEventListener("pointermove", e => { if(ckGoAt != null && !ckGoKeys && !(e.target.closest && e.target.closest("#ckGo"))) ckGoTo(null); });      // a banner drawn anew under the pointer gets no "leave"
function ckGoWire(){
  const el = $("ckGo"), G = ckGoNow; if(!el || !G) return;
  ckGoSee.disconnect(); ckGoSee.observe(el);
  el.onpointermove = e => { const r = el.getBoundingClientRect(); ckGoTo(G.lo + (e.clientX - r.left) / r.width * (G.hi - G.lo)); };
  el.onpointerleave = () => { if(!ckGoKeys) ckGoTo(null); }; el.onblur = () => ckGoTo(null);
  el.onkeydown = e => { const d = {ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1}[e.key], end = e.key === "Escape" && ckGoAt != null; if(!d && !end) return; e.preventDefault(); e.stopPropagation();
    if(end) ckGoTo(null); else ckGoTo((ckGoAt ?? ckGoPx) + d * (market === "NQ" ? 10 : 2.5) * (e.shiftKey ? 5 : 1), true); };
}
const CK_ETF = {NQ: "QQQ", ES: "SPY"};
function ckLiveTip(m){
  const x = livePx[m] || {};
  if(x.way === "feed") return (x.k === 1 ? `Live: ${m} from a futures feed, to the second, a tick or two from the exchange's own print (95 of 100 closing prices within ${m === "ES" ? "0.5" : "1.25"} points).`
    : `Live estimate: a futures feed that still has the ${m} contract expiring next, converted to the new one by the newest free minutes of both.`) + (x.credit ? ` ${x.credit}, this PC only.` : "");
  return `Live estimate: ${CK_ETF[m]}'s live price, scaled to ${m} by the newest free ${m} minutes (about 10 minutes old). While there are none: the price ${m === "NQ" ? "NDX" : "SPX"} options gave the latest calculation, moved by ${CK_ETF[m]}. Seconds old; Data health says how far it was from ${m}'s own bars.`;
}
// between two drawings only the price's own texts, its mark on the map and the last candle change: nothing else is drawn again,
// unless the price is now on the other side of a level, zero gamma or the expected range's edge, a level turned near, or the price comes from elsewhere (ckSide):
// on 28 Dec 2026 a live price stood over "Yahoo 1-min bar, delayed" until the next minute's drawing
const ckSide = k => { const rows = ckRows(k), em = k.M && (k.M.extras || {}).expected_move || {}, c = em.anchor_fut ?? em.anchor; return [...rows.map(r => r.p), k.zg, ...(c != null && k.sigma ? [c - k.sigma, c + k.sigma] : [])].filter(p => p != null && p <= k.price).length + rows.map(r => r.state).join() + k.priceSrc; };
let ckSideWas = null, ckSideAt = 0, ckTickAt = 0, ckTickT = 0, ckRoomAt = 0, ckLiveWas = [];      // ckLiveWas: the markets with a live price at the last look
// a new price: the candle sets out for it at once, the words change at most ten times a second, always to the newest
function ckSoon(){
  if(document.hidden || TILE && TILE.shown && !TILE.shown()) return;
  const chart = page === "heatmap" ? HMC : page === "cockpit" && ckReplay == null && ckScreen === "chart" ? CKC : null; if(chart) chart.grow(); else teGrow();
  if(!ckTickT) ckTickT = setTimeout(ckTick, Math.max(0, ckTickAt + 100 - performance.now()));
}
document.addEventListener("visibilitychange", ckSoon);      // a window that comes back shows the price of now at once, not with the next trade
function ckTick(){
  clearTimeout(ckTickT); ckTickT = 0; ckTickAt = performance.now();
  if(document.hidden || !data) return;
  const put = (id, sel, x) => $(id).querySelectorAll(sel).forEach(e => { if(e.textContent !== x) e.textContent = x; });
  const show = (id, m, q) => { put(id, `[data-px="${m}"]`, ckPxTxt(m, q)); put(id, `[data-pxt="${m}"]`, ckAtTxt(q)); if(q.src) put(id, `[data-pxs="${m}"]`, q.src); };
  const both = id => ["NQ", "ES"].forEach(m => { const q = ckLive(m); if(q) show(id, m, q); });
  const on = ["NQ", "ES"].filter(ckLive), lost = ckLiveWas.some(m => !on.includes(m)); ckLiveWas = on; if(lost){ renderTicker(); renderTape(); }      // live no more: the last live price stood on there, up to half a minute
  both("ticker"); tapeTick();                                 // on every page
  if(page === "heatmap"){ HMC.grow(); if(hm && hm._more){ hm._more = false; renderHeatmap(); } return; }      // a new candle: the ground behind it too
  if(page === "levels" || page === "ladder"){ if(lost) return render(); both(page + "View"); return page === "levels" ? lvMove() : ldMove(); }
  if(page === "strategies"){ if(lost) return renderStrategies(); both("strategiesView"); return stTick(); }
  if(page !== "cockpit" || ckReplay != null) return;
  if(ckMode === "mc") return lost ? renderCockpit() : both("cockpitView");
  const k = ckState(); if(k.why || !k.live && (k.price == null || ckSideWas === ckSide(k))) return;
  const h = ckShown(); if(ckScreen === "chart") CKC.grow(); if(h && h._first){ h._first = false; return renderCockpit(); }      // the first estimated candle: the chart's line says so
  const m = ckRoomNow; if((ckSideWas !== ckSide(k) || m && (k.price < m.lo || k.price > m.hi)) && (!k.live || ckTickAt - ckSideAt >= 1000 || !String(ckSideWas).endsWith(k.priceSrc))) return renderCockpit();      // once a second at most: price can step over a level and back at each trade. Where it comes from is said at once
  show("cockpitView", market, {price: k.price, t: k.priceT, live: true, own: k.own}); if(ckOn()) drRender(k, false); teRender(k, false);
  if(m){ Object.assign(m, {price: k.price, t: k.priceT}); if(ckTickAt - ckRoomAt >= 900){ ckRoomFill(); ckGoMove(k.price); } else ckRoomMove(); }      // the map as a whole once a second: what the pointer reads there goes with it
}
// the minutes' bar times and session starts, all that the page itself reads of them; what the chart draws is prepared as it is drawn
const ckPrep = h => { h._times = h.candles.map(c => c[0]); const s = hmSessions(h._times); h._starts = s.starts; h._days = s.days; h._opens = s.opens; };
function ckRender(){
  ckView = ckHm && ckReplay != null ? ckAt(ckHm, ckReplay) : ckHm;
  ckRpWant(ckReplay);
  const k = ckState(), ph = k.ph;
  if(k.why){ ["ckBan", "ckLad", "ckPlan"].forEach(id => $(id).innerHTML = `<div class="expl">Unavailable: ${esc(k.why)}.</div>`); return; }
  const asof = tmET(Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof)), dayOld = ph.old && ckReplay == null ? ` (${esc(ph.old)})` : "";
  const sz = k.price != null && k.zg != null && k.sigma ? (k.price - k.zg) / k.sigma : null, zgNow = ckZgText(k.price, k.zg);
  const reg = ckReplay != null ? (k.rpOk ? k.lv.regime : "") : k.lv.regime || k.M.regime, R = {POSITIVE: ["+γ", "positive gamma", "pos"], NEGATIVE: ["−γ", "negative gamma", "neg"]}[reg] || (ckReplay != null ? ["", STATIC ? "regime not saved for past times" : reg ? "No clear regime" : "regime loading", "dim"] : ["", "No clear regime", "dim"]);
  // the touches of the open's levels, on today's 1-minute bars from the cash open, in minutes after it: all of them on the
  // ribbon (they happened), and beside a ladder level only while it still stands there (ckKept)
  let touches = {}, kept = {}, tNote = ph.open ? `first touches of the ${tmET(Date.parse(ph.open))} levels` : "first touches after the open";
  const cs = ckView && ckView._key === market ? ckView.candles : [];
  // once the futures reopen at 6 PM ET the calculation counts from there: that day's plan and its touches are the Alpha Ledger's
  const sinceMs = k.S && k.S.since ? Date.parse(k.S.since) : 0; let counted = false;
  if(k.tests) tNote = "";                                   // the level watch has seen every test, by the heavy lines' own rule
  else if(ph.open && sinceMs > Date.parse(ph.open)) tNote = "first touches after the open";
  else if(ph.open && (ph.key === "rth" || ph.key === "post")){
    const o = Date.parse(ph.open) / 1000, cm = (Date.parse(ph.close) - Date.parse(ph.open)) / 60000;
    const day = cs.filter(c => c[0] >= o && (c[0] - o) / 60 < cm), bars = day.map(c => [Math.floor((c[0] - o) / 60), c[2], c[3], c[4]]);
    const at0 = k.S && k.S.open ? ckLevels(k.S.open) : null;
    if(!(ckHm && ckHm._key === market) && ckHmBad !== market) tNote = "first touches loading";
    else if(!at0) tNote = `first touches unavailable: no levels saved at the ${tmET(Date.parse(ph.open))} open`;
    else if(bars.length && bars[0][0] === 0) { touches = ckTouches(bars, day[0][1], at0, k.sigma, cm); kept = ckKept(touches, at0, ckLevels(k.lv, k.flip), k.sigma); counted = true; }
    else tNote = "first touches unavailable: no 1-minute bar at the open";
  }
  const every = ckRows(k, kept, Date.parse(ph.open)); let rows = every;      // the next level each way: of every level drawn, not of focus's three
  ckSideWas = k.price != null ? ckSide(k) : null; ckSideAt = performance.now();
  if(ckMode === "focus" && k.price != null) rows = rows.filter(r => r.pts != null).sort((a, b) => Math.abs(a.pts) - Math.abs(b.pts)).slice(0, 3).sort((a, b) => b.p - a.p);
  const ev = (news && news.events || []).find(e => e.country === "USD" && e.impact === "High" && Date.parse(e.time) > Date.now());
  const cd = ev ? (m => m >= 1440 ? `${Math.floor(m / 1440)}d ${Math.floor(m % 1440 / 60)}h` : `${Math.floor(m / 60)}h ${m % 60}m`)(Math.round((Date.parse(ev.time) - Date.now()) / 60000)) : null;
  // the banner: regime, σ to ZG, price, the state, the next high-impact US release; then the room to the next level
  // each way. The session's trading and zero-gamma crossings count from the current futures session's start, found in the
  // candles (hmSessions), not a fixed time
  const ok = ckView && ckView._key === market && ckView.candles.length, wait = !(ckHm && ckHm._key === market) && ckHmBad !== market;
  if(ok && !ckView._starts) ckPrep(ckView);
  const from = ok && ckView._starts && ckView._starts.length ? ckView._times[ckView._starts[ckView._starts.length - 1]] : null;
  const line = ok && from != null ? ckRegimeLine(ckView.candles, ckView.columns, ckView.factor, ckView.offset, k.sigma, 60, from, Date.now() / 1000) : [];
  if(k.pricePass && sz != null && line.length && k.priceT / 1000 > line[line.length - 1][0]) line.push([k.priceT / 1000, sz]);      // the reading beside it
  ckGoNow = ckReplay == null ? ckGo(k.w.result, k.zg, k.price, k.sigma) : null; ckGoPx = k.price; if(ckGoNow) ckGoNow.rows = every;
  if(!ckGoNow || ckGoAt < ckGoNow.lo || ckGoAt > ckGoNow.hi) ckGoAt = null; const goHeld = document.activeElement && document.activeElement.id === "ckGo" && [ckGoAt, ckGoKeys];      // the other market, or a past time
  $("ckBan").innerHTML = `<div class="ck-nums"><div class="ck-ro ck-reg"><span class="eyebrow">Regime (model)</span><b class="ck-big ${R[2]}">${R[0]} ${R[1]}</b>${ckGoNow
      ? `<div class="ck-go" id="ckGo" role="slider" tabindex="0" aria-label="If price goes there: the modeled hedging at each price" aria-valuemin="${Math.round(ckGoNow.lo)}" aria-valuemax="${Math.round(ckGoNow.hi)}"></div>`
      : `<div class="ck-go off">${ckReplay != null ? "This curve is not saved for past times." : "No curve in this calculation."}</div>`}<span class="ck-tag"><span id="ckGoWas">${ckReplay == null && regWhy(k.s.regime_vote, k.s.etf) ? esc(regWhy(k.s.regime_vote, k.s.etf)) + " · " : ""}as of ${esc(asof)} ET${dayOld}</span><span id="ckGoSay" hidden></span></span></div>
    <div class="ck-ro"><span class="eyebrow">Zero gamma</span><b class="ck-big">${zgNow[0]}</b><span class="ck-tag">${zgNow[1]}</span></div>
    ${ckRangeHtml(k)}
    <div class="ck-ro"><span class="eyebrow">${esc(market)} futures</span><b class="ck-big" data-px="${market}">${k.price != null ? ckPxTxt(market, k) : "-"}</b><span class="ck-tag"${k.live ? ` title="${esc(ckLiveTip(market))}"` : ""}>${k.priceT ? `${esc(k.priceSrc)} · <span data-pxt="${market}">${esc(ckAtTxt({t: k.priceT, live: k.live}))}</span> ET` : "unavailable: the 1-minute bars have not loaded"}</span></div>
    <div class="ck-ro ck-ses"><span class="eyebrow">Session</span><b class="ck-mid">${esc(ph.label)}</b>${ph.early && ph.key !== "post" ? `<span class="ck-tag c-warn">Early close today, ${esc(ph.early)} ET</span>` : ""}${ph.roll ? `<span class="ck-tag c-warn">Roll week: two contracts trade</span>` : ""}</div>
    <div class="ck-ro ck-ev"><span class="eyebrow" title="High-impact US releases">Next big US news</span><b class="ck-big ${ev ? "c-warn" : "dim"}">${cd || (news && news.fetched_at ? "none ahead" : "unavailable")}</b><span class="ck-tag">${ev ? `${esc(ev.title)} · ${esc(tmET(Date.parse(ev.time)))} ET` : news && news.fetched_at ? "in the loaded calendar" : "calendar unavailable"}</span></div></div>
    ${ckRoomHtml(every, k, line, from, wait)}`;
  ckRoomFill();
  ckGoFill(); ckGoWire(); if(goHeld && $("ckGo")){ $("ckGo").focus({preventScroll: true}); ckGoTo(...goHeld); }
  // the field ladder: the chart's levels as a list, each with the share it is drawn by
  const col = ckView && ckView.columns && ckView.columns[ckView.columns.length - 1];
  const gAt = p => col && ckView.factor ? col.v[Math.round(((p - ckView.offset) / ckView.factor - col.base) / col.w)] ?? 0 : 0;
  const pcol = ckView && ckView.columns && ckView.columns[ckView.columns.length - 2], fresh = col && ckReplay == null && col.t !== ckPulseT && ckPulseT != null && !REDUCED;
  const gPrev = p => pcol ? pcol.v[Math.round(((p - ckView.offset) / ckView.factor - pcol.base) / pcol.w)] ?? 0 : 0;
  if(ckReplay == null) ckPulseT = col ? col.t : ckPulseT;
  const all = k.price != null ? [...rows, {price: true, p: k.price}].sort((a, b) => b.p - a.p) : rows;
  const thin = ckReplay == null ? thinLevels(k.M) : {};     // the latest pass only: a replay has no strengths
  const bands = ckReplay == null ? ckBandsOf(k) : null;      // the bands are the latest pass only, never a past time
  if(!lwWait(market)) $("ckLad").innerHTML = all.map(r => {
    if(r.price) return `<div class="ck-row ck-px"><span class="ck-n">${esc(market)}</span><span class="ck-d">${k.priceT ? `<span data-pxt="${market}">${esc(ckAtTxt({t: k.priceT, live: k.live}))}</span>` : ""}</span><b class="ck-p" data-px="${market}">${ckPxTxt(market, k)}</b></div>`;
    const g = gAt(r.p), grew = fresh && Math.abs(g) > Math.abs(gPrev(r.p)) * 1.1 && Math.abs(g) > 0, few = r.names.every(n => thin[n]);
    const tip = [...(r.over != null ? [`Price went through it at ${tmET(r.over)} ET.`] : []), ...ckFacts(k, r, bands), ...(few ? r.names.map(n => thinTip(n, thin[n])) : []), ...(grew ? ["Its gamma grew since the reading before."] : [])];
    return ckRowHtml(r, tip.join("\n"), grew ? " moved" : "", ckHeavy(r, k.hx));
  }).join("") || `<div class="expl">No levels in this reading.</div>`;
  $("ckLadSub").classList.toggle("c-warn", ckReplay != null && !!k.rpOld);
  $("ckLadSub").textContent = ckReplay != null ? `replay at ${tmET(ckReplay * 1000)} ET · ${k.rpOk ? `${k.rpHeld ? "loading; meanwhile the " : ""}levels of the snapshot saved ${asof} ET, ${k.rpOld ? k.rpOld + "; nothing was saved in between" : Math.round((ckReplay * 1000 - Date.parse(ckRpLv.asof)) / 60000) + " min before"}`
      : STATIC ? "zero gamma and the walls only: the public site keeps no other levels for past times"
      : ckRpLv && ckRpLv.t === ckReplay && ckRpLv.market === market && ckRpLv.unavailable ? "levels unavailable: " + ckRpLv.unavailable : "loading the levels saved by then"}` : `as of ${asof} ET${ph.old ? ` (${ph.old})` : ph.key === "pre" || !tNote || /^first touches of/.test(tNote) ? "" : ` · ${tNote}`}`;
  $("ckLadSub").title = ckReplay == null && ph.key !== "pre" && tNote ? `${tNote}, from delayed 1-minute bars` : "";
  // the plan: frozen at the open (the one the track record grades), else the pre-open reading
  const fr = ph.plan === "frozen" && k.S.open, P = fr ? k.S.open : k.lv, F = P.flip ?? P.ZG ?? k.lv.ZG, here = planHere(k.price, P.C1, P.P1, F);
  const p0 = x => x == null ? "-" : num(x, 0);
  // the outer zones' edges are C1 and P1, or the flip when C1 sits below it (P1 above it), as the Levels plan has them:
  // "Below P1" with P1 above the flip overlapped the flip-C1 zone (sweep, 14 Dec 2026); zero gamma is named as itself
  const [hiE, loE] = planEdges(P.C1, P.P1, F), fl = P.flip != null ? "Flip" : "ZG", g0 = P.flip != null ? zoneGamma(fr ? "0DTE flip" : k.flip) : "";
  const zones = [[P.C1 != null, "above", `Above ${hiE === P.C1 ? "C1" : fl} ${p0(hiE)}`, outerZone(`positive ${g0}gamma`, "C1", P.C1, hiE, F)],
    [P.C1 != null && F != null && P.C1 > F, "upper", `${fl} ${p0(F)} – C1 ${p0(P.C1)}`, `positive ${g0}gamma: modeled hedging leans against moves`],
    [P.P1 != null && F != null && P.P1 < F, "lower", `P1 ${p0(P.P1)} – ${fl} ${p0(F)}`, `negative ${g0}gamma: modeled hedging follows moves`],
    [P.P1 != null, "below", `Below ${loE === P.P1 ? "P1" : fl} ${p0(loE)}`, outerZone(`negative ${g0}gamma`, "P1", P.P1, loE, F)]].filter(z => z[0]);
  $("ckPlan").innerHTML = `<div class="head"><h2>${ph.old ? `Plan from ${esc(ph.old)}` : fr ? "Plan · frozen at the open" : ph.plan === "pre" ? `Plan · ${esc(ph.label.split(" · ")[1] || "")}` : "Plan"}</h2>
      <span class="sub">${fr ? `calculated ${tmET(Date.parse(k.S.open.asof))} ET, graded in the Alpha Ledger` : `latest reading, ${asof} ET`}</span></div>
    <div class="ck-zones">${zones.map(z => `<div class="${z[1] === here ? "here" : ""}"><b>${esc(z[2])}</b><span>${esc(z[3])}${z[1] === here ? ` · <em>price ${ph.key === "post" || ph.old ? "was" : "is"} here</em>` : ""}</span></div>`).join("") || `<div class="expl">No zones: this reading has no C1 / P1.</div>`}</div>`;
  // replay badge, gauges, the ribbon, what changed, mission control
  $("ckBadge").hidden = ckReplay == null; if(ckReplay != null) $("ckBadge").textContent = `REPLAY · ${tmET(ckReplay * 1000)} ET`;
  $("ckGau").innerHTML = ckReplay != null ? `<div class="expl">Gauges show the latest calculation; they are not saved for past times.</div>`
    : ckGauges(k.s).map(g => ckGaugeHtml(g)).join("") + ckVixGauge();
  $("ckGauSub").textContent = ckReplay == null ? `as of ${asof} ET${ph.old ? ` (${ph.old})` : ""}` : "";
  let fullFrom = null;                                     // the ribbon spans the whole session so far, even during a replay
  if(ckHm && ckHm._key === market && ckHm.candles.length){ if(!ckHm._starts) ckPrep(ckHm); fullFrom = ckHm._times[ckHm._starts[ckHm._starts.length - 1]]; }
  // whose session it is: one that began the evening before is the next day's. On a weekend or a holiday it is the last one that traded, and
  // this calculation holds neither its touches nor its level moves (26 Dec 2026: Thursday's price, unnamed, with "0 first touches")
  const rDay = fullFrom == null ? null : etDay(new Date((fullFrom + 6 * 3600) * 1000)), dS = rDay && calDay(rDay), over = fullFrom != null && sinceMs / 1000 > fullFrom + 60;
  const ev0 = ((news && news.events) || [])[0], noEv = noCal() ? "calendar unavailable" : !news ? "calendar loading" : ev0 && rDay && etDay(new Date(ev0.time)) > rDay ? "its releases are no longer in the calendar" : "";
  const lw = lwOf(market), tests = lw && fullFrom != null && lw.from < fullFrom + 3600 && lw.to > fullFrom ? lw.tests : null;      // of the session on the timeline
  const noTc = counted || tests ? "" : over ? "first touches: Alpha Ledger, Past levels" : ph.key === "unknown" ? "first touches unavailable: session times unavailable"
    : !dS ? "no cash session, so no first touches" : Date.now() < Date.parse(dS.open) ? `first touches count from the ${etTime(dS.open)} open` : tNote;
  // the ribbon and the slider end at ckRibEnd; during a replay at the end they had when it started, so the thumb stays put
  const end = ckReplay != null && ckRpEnd != null ? ckRpEnd
    : (ckRpEnd = ckRibEnd(Date.now() / 1000, stateAt(Date.now()), ckHm && ckHm._key === market && ckHm.candles.length ? ckHm.candles[ckHm.candles.length - 1][0] : null));
  if(document.activeElement !== $("ckRp")) $("ckRib").innerHTML = ckRibbon(fullFrom, Math.max(end, ph.close ? Date.parse(ph.close) / 1000 : 0), end, (news && news.events || []).filter(e => e.country === "USD" && e.impact === "High"), touches, dS && dS.open, line, wait,
    {bars: ckHm && ckHm._key === market && fullFrom != null ? ckHm.candles.filter(c => c[0] >= fullFrom) : [], open: k.S && k.S.open ? ckLevels(k.S.open) : [], close: dS && dS.close, moves: k.S && chgFold(k.S.changes || []),
      name: rDay && dayName(rDay), over, noEv, noTc, tests});
  ckWire();
  const chg = ckReplay != null && k.S ? {changes: (k.S.changes || []).filter(c => Date.parse(c.t) / 1000 <= ckReplay), since: k.S.since, at: ckReplay * 1000} : k.S;
  $("ckChg").innerHTML = ckChanges(chg && k.hx ? {...chg, changes: [...(chg.changes || []), ...lwPassed(k.hx).map(n => ({t: new Date(n.t).toISOString(), what: "heavy", frm: n.frm, to: n.to, says: n.why}))]} : chg);
  // its newest line stands in the first screen too: the card is under the chart. The time, the moves and how often each went back and forth; the reasons are in the
  // card and in the line's own hover. "Not confirmed" comes before the moves there, so it is never the part without room
  const first = $("ckChg").firstElementChild, nw = $("ckNew"), at1 = first.querySelector(".ck-ct"); nw.innerHTML = `<span class="eyebrow">What changed</span>${at1 ? first.innerHTML : first.outerHTML}`;
  nw.title = at1 ? [at1.textContent, ...[...first.querySelectorAll(".ck-chg")].map(c => [...c.children].map(e => e.textContent).join(" "))].join("\n") : first.textContent;
  if(at1) nw.querySelector(".ck-ct").after(...nw.querySelectorAll(".dim .ck-cw"));
  nw.querySelectorAll(".ck-chg .ck-cw").forEach(e => { const n = e.querySelector(".chg-n"), x = n && /^\d+×/.exec(n.textContent); if(x) e.replaceWith(Object.assign(document.createElement("span"), {className: "ck-x", textContent: x[0]})); else e.remove(); });
  ckNewFit(); ckGoSee.observe(nw);
  $("ckClk").innerHTML = ckClock(ckReplay != null ? null : k.M && k.M.clock, ckReplay != null);
  if(ckMode === "mc") $("ckMc").innerHTML = ckMission();
  // the chart. Its line says what the candles are and whose levels these are; holes in the candles and the snapshots behind the hover stand in its own hover
  const est = ckEst(ckShown()), drawn = ckView && ckView._key === market && ckView.candles.length;
  $("ckChSub").textContent = drawn ? timesWhole(ckChartSays(k, asof, est)) : "";
  $("ckChSub").title = drawn ? ckChartTitle(est, ckTf) : "";
  if(!ckOn()) ckWeights = rows.map(r => ({...r, css: lcVar(r.css), tone: lcVar(r.tone), since: ckRowSince(r, k)}));      // the ladder's own rows: in focus its three
  if(ckHm && ckHm._key === market && window.LightweightCharts && ckScreen === "chart"){
    if(!ckHm.candles.length && !ckHm.columns.length){ $("ckMsg").textContent = "No candles or GEX history yet."; $("ckMsg").hidden = false; return; }
    // the chart keeps the whole day's data and its zoom; a replay only moves the curtain over what came after it, so
    // dragging the ribbon redraws nothing heavy (owner, 11 Dec 2026: the chart lagged and jumped while dragging)
    const h = ckShown(); if(!ckDrag || !h._cols) hmPrep(h, ckEst(h));
    if(!ckDrag){ $("ckMsg").hidden = true; CKC.draw(); CKC.update(); }
    CKC.clock();
    const se = CKC.series;
    ckCurtainAt(ckReplay);
    // on a past time no later bar sets the price axis (the provider reads the replay
    // time when the chart asks; the library ignores an undefined option, so it is never unset, it returns its own range live)
    se.applyOptions({autoscaleInfoProvider: own => ckReplay == null ? own() : ckRange(ckReplay)});
    if(CKC.vwSeries) CKC.vwSeries.applyOptions({autoscaleInfoProvider: own => ckReplay == null ? own() : null});
    drLoad(); CKC.update();                                  // the day's readings: since when each level has stood there
  }
}
// the chart's line: how live its candles are, and the time of the levels. "delayed" and an old time are said where they are so
const ckChartTitle = (est, size) => timesWhole(`${hmAsOf(ckView, "1m", ckReplay == null, liveTail(est), size)}. A level's line starts when it came to stand at that price; its width, the percentage and the bar are its share of the first expiry's modeled net gamma.`);
function ckChartSays(k, asof, est, size = ckTf){
  const c = ckView.candles.at(-1), at = tmET(Math.max(c[0], ckView.last ? ckView.last[0] : 0) * 1000), n = est.filter(x => !x[5]).length, old = ckReplay == null ? overAge(Date.parse(k.s.asof), "levels") : k.rpOld;
  const cs = ckReplay != null ? `to ${tmET(ckReplay * 1000)} ET` : !est.length ? `delayed, last ${at} ET${(x => x ? ` (${x})` : "")(overAge((c[0] + 60) * 1000, "candles"))}` : n ? "live, partly estimated (faded)" : "live";
  return `${size} candles, ${cs} · levels of ${asof} ET${old ? ` (${old})` : ""}`;
}
// the next level each way by price, and a price map of today. A price within the first-touch
// distance of a level is at it, so the next one each way counts. The map spans today's expected range (one move each way
// of the price without one), what has traded and the next levels within two moves
function ckRoom(rows, price, sigma, range, traded){
  const tol = CK_TOUCH * sigma, lv = rows.filter(r => r.pts != null).sort((a, b) => a.p - b.p);
  const up = lv.filter(r => r.pts > tol), dn = lv.filter(r => r.pts < -tol).reverse(), at = lv.filter(r => Math.abs(r.pts) <= tol);
  const xs = [price, ...(range || [price - sigma, price + sigma]), ...(traded || []), ...[up[0], dn[0]].filter(r => r && Math.abs(r.pts) <= CK_FAR * sigma).map(r => r.p)];
  const lo = Math.min(...xs), hi = Math.max(...xs), m = (hi - lo) * 0.03;
  // drawn: the watched levels and the ones its tiles name; the weaker ranks beyond those would crowd it
  const told = new Set([...up.slice(0, 2), ...dn.slice(0, 2), ...at]);
  return {up, dn, at, lo: lo - m, hi: hi + m, marks: lv.filter(r => r.p >= lo && r.p <= hi && (told.has(r) || r.names.some(n => !CK_RANK.test(n)))).map(r => r.names[0] === CK_HEAVY ? {...r, name: "Heaviest", names: ["Heaviest"]} : r)};
}
// where each level's name goes on a map `width` pixels wide: over the bar, else under it (always when the price's line at
// pxX would cross it), else it joins the nearest name before it. marks come lowest price first; [{x (px, the middle), row, rows}]
function ckPlace(marks, lo, hi, width, wide, pxX){
  const out = [], end = [-1e9, -1e9], last = [null, null];
  for(const r of marks){
    const w = wide(r), x = Math.min(width - w / 2, Math.max(w / 2, (r.p - lo) / (hi - lo) * width));
    const row = x - w / 2 >= end[0] && !(Math.abs(x - pxX) < w / 2) ? 0 : x - w / 2 >= end[1] ? 1 : -1;
    if(row < 0){                                          // the joined name is wider: it moves right and pushes the next one on
      const o = !last[0] || last[1] && last[1].x > last[0].x ? last[1] : last[0]; o.rows.push(r);
      const j = wide({name: o.rows.map(q => q.name).join(" · "), p: r.p});
      o.x = Math.max(o.left + j / 2, Math.min(width - j / 2, Math.max(o.x, j / 2))); end[o.row] = o.x + j / 2; continue; }
    out.push(last[row] = {x, row, rows: [r], left: Math.max(0, end[row])}); end[row] = x + w / 2;
  }
  return out;
}
// the stretch of the session no candle covers (24 Dec 2026: Yahoo's ended at 11:58 PM ET), in words; "" when there is none
function ckHole(real, est){
  if(!real.length) return "";
  const end = real[real.length - 1][0] + 60, at = t => esc(tmET(t * 1000));
  if(est.length) return est[0][0] - end > 180 ? `, but no candles from ${at(end)} to ${at(est[0][0])} ET` : "";
  return ckReplay == null && overAge(end * 1000, "candles") ? `, but no candles after ${at(end)} ET` : "";
}
const ckNames = r => r.names.map(n => `<b class="${/^C/.test(n) ? "c-pos" : /^P/.test(n) ? "c-neg" : ""}">${esc(n)}</b>`).join(" · ");
let ckRoomNow = null;
// the field: one snapshot's modeled net gamma by price, the heat map's own rows (each mapped with the ratio saved with it), cut to
// lo..hi. {bars: [{a, b: its edges, v: $M per 1% move}], max: the largest, sign ignored}
function ckField(col, factor, offset, lo, hi){
  const f = col && col.f || factor, o = col && col.f ? col.o || 0 : offset || 0, bars = [];
  if(!col || !f) return {bars, max: 0};
  col.v.forEach((v, j) => { const c = (col.base + j * col.w) * f + o, h = col.w * f / 2; if(v && c + h > lo && c - h < hi) bars.push({j, a: Math.max(lo, c - h), b: Math.min(hi, c + h), v}); });
  return {bars, max: Math.max(0, ...bars.map(x => Math.abs(x.v)))};
}
// drawn on one canvas kept across renders, so a new snapshot glides from the heights shown to its own (--t-slow, 0 with reduced
// motion); while the replay slider is dragged each frame is its own snapshot and nothing glides
const ckFld = {cv: null, key: "", h: new Map(), raf: 0};
function ckFieldDraw(el, m){
  const F = m.field, cv = ckFld.cv || (ckFld.cv = Object.assign(document.createElement("canvas"), {className: "fld"}));
  cancelAnimationFrame(ckFld.raf); el.prepend(cv);
  const W = el.clientWidth || 800, HT = cv.clientHeight || 60, R = window.devicePixelRatio || 1, g = cv.getContext("2d");
  cv.width = Math.round(W * R); cv.height = Math.round(HT * R);
  const X = p => (p - m.lo) / (m.hi - m.lo) * W, tone = {pos: cssVar("--pos"), neg: cssVar("--neg")}, a = (c, x) => c + Math.round(x * 255).toString(16).padStart(2, "0");
  const to = new Map(F.bars.map(b => [b.j, b.v / F.max])), key = market + "|" + F.id, was = ckFld.key === key ? new Map(ckFld.h) : to, ms = ckDrag ? 0 : parseFloat(cssVar("--t-slow")) || 0;
  ckFld.key = key; ckFld.h = to;
  const paint = q => { g.setTransform(R, 0, 0, R, 0, 0); g.clearRect(0, 0, W, HT);
    for(const b of F.bars){
      const h0 = was.get(b.j) || 0, h = h0 + (to.get(b.j) - h0) * q, x0 = X(b.a), w = X(b.b) - x0, gap = w > 8 ? 3 : 1, y = HT - Math.max(1.5, Math.abs(h) * (HT - 2)), c = tone[h < 0 ? "neg" : "pos"];
      const mid = (b.a + b.b) / 2, k = !m.range || mid >= m.range[0] && mid <= m.range[1] ? 1 : 0.42;          // what lies outside the expected range steps back
      const gr = g.createLinearGradient(0, y, 0, HT); gr.addColorStop(0, a(c, 0.75 * k)); gr.addColorStop(1, a(c, 0.12 * k));
      g.fillStyle = gr; g.fillRect(x0 + gap / 2, y, w - gap, HT - y); g.fillStyle = a(c, k); g.fillRect(x0 + gap / 2, y, w - gap, 1.5);
    } };
  if(!ms || [...to].every(([j, h]) => Math.abs((was.get(j) || 0) - h) < 0.002)) return paint(1);
  const t0 = performance.now(), step = t => { const q = Math.min(1, Math.max(0, (t - t0) / ms)); paint(1 - (1 - q) ** 3); if(q < 1) ckFld.raf = requestAnimationFrame(step); };
  paint(0); ckFld.raf = requestAnimationFrame(step);
}
function ckRoomHtml(rows, k, line, from, loading){
  ckRoomNow = null;
  const foot = say => `${say}<div class="ck-new" id="ckNew"></div>`;
  if(k.price == null || !k.sigma) return `<div class="ck-wide expl">Next levels unavailable: ${k.price == null ? "no price yet" : "no expected move in this calculation"}.</div>${foot("")}`;
  const em = k.M && (k.M.extras || {}).expected_move || {}, c = ckReplay == null ? em.anchor_fut ?? em.anchor : null, range = c != null ? [c - k.sigma, c + k.sigma] : null;
  const real = from != null && !loading ? ckView.candles.filter(x => x[0] >= from) : [], est = real.length ? ckEst(ckHm) : [], cs = [...real, ...est];
  const hole = ckHole(real, est);
  const traded = cs.length ? [Math.min(...cs.map(x => x[3])), Math.max(...cs.map(x => x[2]))] : null;
  const m = ckRoomNow = {...ckRoom(rows, k.price, k.sigma, range, traded), price: k.price, t: k.priceT, range, traded, zg: k.zg};
  const V = ckView && ckView._key === market ? ckView : null, col = V && V.columns[V.columns.length - 1];
  m.field = {...ckField(col, V && V.factor, V && V.offset, m.lo, m.hi), t: col ? col.t : null, id: col ? col.w : 0};
  const thin = ckReplay == null ? thinLevels(k.M) : {}, weak = r => r.names.every(n => thin[n]) ? ` · <span title="${esc(r.names.map(n => thinTip(n, thin[n])).join(" "))}">thin</span>` : "";
  const side = (xs, word) => { const [a, b] = xs;
    return `<div class="ck-ro ck-side ${word}"><span class="eyebrow" title="${ckReplay == null ? "Of the levels on the chart: the list on Levels, Levels near price" : "The levels saved for this time"}">Next level ${word}</span><b class="ck-big${a ? "" : " dim"}">${a ? num(a.p, 0) : "none"}</b><span class="ck-tag">${
      a ? ckNames(a) + weak(a) : `every ${ckReplay == null ? "" : "saved "}level is ${word === "above" ? "below" : "above"} the price`}</span><span class="ck-tag"${b ? ` title="then ${num(b.p, 0)} · ${esc(b.name)}"` : ""}>${b ? `then ${num(b.p, 0)} · ${ckNames(b)}${weak(b)}` : a ? "then none" : "&nbsp;"}</span></div>`; };      // three lines always: both prices stand on one line
  const flips = line.filter((x, i) => i && Math.sign(x[1]) !== Math.sign(line[i - 1][1]) && x[1] !== 0), since = from != null ? `since ${esc(tmET(from * 1000))} ET` : "";
  const say = [m.field.max > 0 ? `<span><i class="sw ck-sw-f"></i>modeled gamma</span>` : "",
    range ? `<span><i class="sw ck-sw-em"></i>expected range</span>` : "",
    loading ? "<span>loading the 1-minute bars</span>" : traded ? `<span><i class="sw ck-sw-tr"></i>traded ${num(traded[0], 0)}–${num(traded[1], 0)} ${since}${hole}</span>` : "<span>traded range unavailable: no 1-minute bars</span>",
    loading ? "" : line.length < 2 ? "<span>zero-gamma crossings unavailable: fewer than two readings</span>"
      : flips.length ? `<span title="${line.length} readings">crossed zero gamma ${flips.length}×, last ${esc(tmET(flips[flips.length - 1][0] * 1000))} ET</span>` : ""];
  const tell = r => r ? `${r.name} ${num(r.p, 0)}` : "none";
  return `<div class="ck-wide ck-room">${side(m.dn, "below")}<div class="ck-map" id="ckMap" role="img" aria-label="${esc(`${market} ${num(k.price, 0)}. Next level above: ${tell(m.up[0])}. Next level below: ${tell(m.dn[0])}.`)}"></div>${side(m.up, "above")}</div>${foot(`<div class="ck-tag ck-say">${say.join("")}</div>`)}`;
}
// where the price stands on the map, px, what is said of it and where, never cut at an edge
function ckRoomPx(m){
  const txt = `${market} ${num(m.price, 0)}${m.t ? ` · ${tmET(m.t)}` : ""}${m.at.length ? ` · at ${m.at.map(r => r.name).join(" · ")}` : ""}`, half = txt.length * m.fs * 0.33 + 4, x = (m.price - m.lo) / (m.hi - m.lo) * m.W;
  return {txt, x, at: Math.min(m.W - half, Math.max(half, x))};
}
function ckRoomMove(){
  const el = $("ckMap"), m = ckRoomNow, line = el && el.querySelector(".px"), name = el && el.querySelector(".pn"); if(!m || !m.W || !line || !name) return;
  const q = ckRoomPx(m); line.style.left = q.x.toFixed(1) + "px"; name.style.left = q.at.toFixed(1) + "px"; if(name.textContent !== q.txt) name.textContent = q.txt;
}
// the map is drawn at its real width, so its names never overlap
function ckRoomFill(){
  const el = $("ckMap"), m = ckRoomNow;
  if(!el || !m) return;
  const W = el.clientWidth || 800, X = p => ((p - m.lo) / (m.hi - m.lo) * 100).toFixed(2) + "%", w = (a, b) => ((b - a) / (m.hi - m.lo) * 100).toFixed(2) + "%";
  const fs = parseFloat(getComputedStyle(el).fontSize) || 11, wide = r => Math.max(r.name.length, num(r.p, 0).length) * fs * 0.66 + 10;
  const tone = r => r.names.some(n => /^C/.test(n)) ? "pos" : r.names.some(n => /^P/.test(n)) ? "neg" : r.names[0] === "Heaviest" ? "hv" : "zg";
  Object.assign(m, {W, fs}); ckRoomAt = performance.now(); const {txt: px, x: at, at: pxX} = ckRoomPx(m);
  // the ground: blue where the price would be above zero gamma, orange below it
  const z = m.zg == null ? null : Math.min(m.hi, Math.max(m.lo, m.zg));
  el.innerHTML = `${z == null ? `<i class="bed"></i>` : `<i class="bed neg" style="width:${w(m.lo, z)}"></i><i class="bed pos" style="left:${X(z)};width:${w(z, m.hi)}"></i>`}${m.range ? `<i class="em" style="left:${X(m.range[0])};width:${w(...m.range)}"></i>` : ""}${m.traded ? `<i class="tr" style="left:${X(m.traded[0])};width:${w(...m.traded)}"></i>` : ""}`
    + m.marks.map(r => `<i class="lv ${tone(r)}" style="left:${X(r.p)}"></i>`).join("")
    + ckPlace(m.marks, m.lo, m.hi, W, wide, at).map(o => { const a = o.rows[0], b = o.rows[o.rows.length - 1];
      return `<span class="nm r${o.row}" style="left:${o.x.toFixed(1)}px">${o.rows.map(ckNames).join(" · ")}<br>${num(a.p, 0)}${b !== a ? "–" + num(b.p, 0) : ""}</span>`; }).join("")
    + `<i class="px" style="left:${X(m.price)}"></i><span class="pn" style="left:${pxX.toFixed(1)}px">${esc(px)}</span><i class="cur" hidden></i><span class="rd" hidden></span>`;
  if(m.field.max > 0) ckFieldDraw(el, m);
  // the pointer reads one bar: its prices and its gamma, in the corner kept free for it
  const cur = el.querySelector(".cur"), rd = el.querySelector(".rd");
  el.onpointermove = e => { const r = el.getBoundingClientRect(), p = m.lo + (e.clientX - r.left) / r.width * (m.hi - m.lo), b = m.field.bars.find(x => p >= x.a && p < x.b);
    cur.hidden = rd.hidden = !b; if(!b) return;
    cur.style.left = X(p); rd.classList.toggle("r", pxX < W / 2); rd.textContent = `${num(b.a, 0)}–${num(b.b, 0)}: ${money(b.v * 1e6)} of modeled gamma per 1%`; };
  el.onpointerleave = () => { cur.hidden = rd.hidden = true; };
}
