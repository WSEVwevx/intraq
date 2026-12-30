// The candle chart that Heatmap and Cockpit share (heatChart), with its VWAP, bigger candles, sessions and colours, and what every
// drawn chart uses: the chart library (needCharts), theme colours (cssVar, lcVar), the box at the pointer (tipAt).

// a chart tooltip: shown (class "on") at x, y inside its chart; hidden by removing "on"
const tipAt = (el, x, y) => { el.classList.add("on"); Object.assign(el.style, {left: x + "px", top: y + "px"}); };
// beside the pointer, never over it, and all of it inside the picture: near the bottom its last lines were cut off (26 Dec 2026)
function tipBeside(tip, el, p, right = el.clientWidth){
  tipAt(tip, 8, 8); const w = tip.offsetWidth, h = tip.offsetHeight;      // shown first: only then has it a size
  tipAt(tip, p.x + w + 24 <= right ? p.x + 16 : Math.max(8, p.x - 16 - w), Math.max(8, Math.min(p.y - 60, el.clientHeight - h - 8)));
}
const cssVar = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
// any CSS colour (hex, rgb() or the OKLCH tokens) as [r, g, b]: painted on a 1-pixel canvas and read back, because
// getComputedStyle returns OKLCH as OKLCH and the chart library (lightweight-charts 4.2) cannot parse it
const RGB_PX = HEX_PX, RGB_OF = new Map();      // each colour once: a chart in motion asks at every frame
function rgbOf(c){
  if(!RGB_OF.has(c)){ RGB_PX.clearRect(0, 0, 1, 1); RGB_PX.fillStyle = "#000"; RGB_PX.fillStyle = c; RGB_PX.fillRect(0, 0, 1, 1); RGB_OF.set(c, [...RGB_PX.getImageData(0, 0, 1, 1).data.slice(0, 3)]); }
  return RGB_OF.get(c);
}
// a token for the chart library: always rgb()
const lcVar = n => `rgb(${rgbOf(cssVar(n)).join(",")})`;
// the chart library (164 KB) loads only when a chart opens, off the first screen's critical path (decision 001, C2)
let lcPending = null;
function needCharts(){
  if(window.LightweightCharts) return Promise.resolve(true);
  return lcPending = lcPending || new Promise(done => {
    const s = document.createElement("script");
    s.src = "assets/lightweight-charts-4.2.0.js";
    const fail = () => { lcPending = null; s.remove(); done(false); };   // a later try can load it again
    s.onload = () => window.LightweightCharts ? done(true) : fail();     // a 200 that is not the library (a Wi-Fi login page)
    s.onerror = fail;
    document.head.appendChild(s);
  });
}
const LC_FAIL = "The chart library could not load. Check your connection and refresh.";
// the card's "as of": the newest GEX snapshot and the newest candle in the file, not the time it was loaded
// live: say when the newest snapshot or bar is older than its limit (gexsys/freshness.py); not in a replay
function hmAsOf(h, tf, live = true, est = "", name = tf){      // name: the size of the candles made from these
  const s = h.columns[h.columns.length - 1], c = h.candles[h.candles.length - 1], n = h.columns.length;
  const tfS = (parseInt(tf, 10) || 1) * 60;                // a bar counts from its end: one still forming is not old
  const at = c && Math.max(c[0], h.last ? h.last[0] : 0);  // in a longer bar the last trade says how far they reach
  const sOld = live && s ? overAge(s.t * 1000, "levels") : "", cOld = live && c ? overAge((c[0] + tfS) * 1000, "candles") : "";
  return `${name} candles, ${h.feed_from ? `this PC's live feed from ${tmET(h.feed_from * 1000)} ET (the free source sends none)` : "delayed"}${c ? `, last ${tmET(at * 1000)} ET` : ""}${cOld ? ` (${cOld})` : ""}${est}${hmHoleTxt(h)}`
    + ` · ${n} GEX snapshot${n === 1 ? "" : "s"}${s ? `, latest ${tmET(s.t * 1000)} ET` : ""}${sOld ? ` (${sOld})` : ""}`;
}
// cash opens (9:30 AM ET, a marker each day) and where a futures session's bars start: the first one after 18:00 ET or after an
// hour's gap. days: only the starts with an 18:00 ET since the bar before; any other start follows a hole in the source's bars
function hmSessions(times){
  const opens = [], starts = [], days = [], ses = t => etDay(new Date((t + 21600) * 1000));      // the evening, from 6 PM ET, belongs to the next day's session
  times.forEach((t, i) => {
    const clock = t % 1800 ? "" : hmFmt.hm.format(new Date(t * 1000));          // New York is whole hours from UTC: 9:30 and 18:00 fall on a half-hour
    if(clock === "09:30"){ const q = Object.fromEntries(hmFmt.wd.formatToParts(new Date(t * 1000)).map(x => [x.type, x.value])); opens.push([t, `${q.weekday} ${q.month} ${q.day}`]); }
    if(i && clock !== "18:00" && t - times[i - 1] <= 3600) return;
    starts.push(i);
    if(!i || ses(t) !== ses(times[i - 1])) days.push(i);
  });
  return {opens, starts, days};
}
// "no candles Thu 12:00 AM to 9:30 AM": the newest stretch of the last two sessions that traded without a candle here (missing: gexsys/heatmap.py
// holes), for the chart's line of sources
function hmHoleTxt(h){
  const d = h._days || [], since = d.length ? h._times[d[Math.max(0, d.length - 2)]] : 0, x = (h.missing || []).filter(x => x[1] >= since).pop();
  if(!x) return "";
  const [a, b] = x.map(t => new Date(t * 1000)), wd = t => t.toLocaleDateString("en-US", {...ET, weekday: "short"});
  return `, no candles ${wd(a)} ${hmFmt.hm12.format(a)} to ${wd(a) === wd(b) ? "" : wd(b) + " "}${hmFmt.hm12.format(b)}`;
}
// the VWAP's name on the price axis: with its start when it begins after such a stretch, since it is not the session's then
function hmVwName(h, t = h._starts && h._starts.length ? h._times[h._starts[h._starts.length - 1]] : null){
  return "VWAP" + ((h.missing || []).some(x => x[1] === t) ? ` from ${hmFmt.hm12.format(new Date(t * 1000))}` : "");
}
// the futures VWAP from each session start (the 6:00 PM ET reopen, or the first bar after an hour's break): the running
// sum of typical price x volume over the running volume. A session's first bar is a break in the line, not a jump
// from the last session's value; bars before the session's first traded volume have no VWAP yet. The chart library draws
// straight across a bar without a value, so the segment that leaves the last one before the break is transparent
function hmVwap(candles, starts){
  const out = [], st = new Set(starts); let pv = 0, vol = 0;
  candles.forEach((c, i) => {
    if(st.has(i)){
      pv = 0; vol = 0;
      if(i > 0){ const last = out.findLast(o => o.value != null); if(last) last.color = "transparent"; out.push({time: c[0]}); }
    }
    const v = c[5] || 0;
    pv += (c[2] + c[3] + c[4]) / 3 * v; vol += v;
    if(vol > 0 && !(st.has(i) && i > 0)) out.push({time: c[0], value: Math.round(pv / vol * 100) / 100});
    else if(vol <= 0 && !(st.has(i) && i > 0)) out.push({time: c[0]});
  });
  return out;
}
// what the VWAP is made of: the candles, one without the exchange's volume with the contracts estimated for it (paid: gexsys/own_minutes.py volumes). Where Yahoo has
// stopped and this PC's own minutes go on (feed_from) without such an estimate, it ends
function hmPaid(h){
  if(h.feed_from && !h.vol_k) return h.candles.filter(c => c[0] < h.feed_from);
  const est = new Map(h.paid || []); return est.size ? h.candles.map(c => c[5] || !est.has(c[0]) ? c : [...c.slice(0, 5), est.get(c[0])]) : h.candles;
}
// ... and the live minutes after the last candle: what the feed heard, times what the exchange counted for each of it lately (vol_k). Until 30 Dec 2026 the line ended
// with the last candle, 11 minutes ago and up to 16 NQ points away. An estimated minute, and one of a feed whose share is not known, is not in it
const hmTail = h => { const x = livePx[market], end = hmReach(h); return !h.vol_k || !end || !x || !x.candles || Date.now() - livePxT >= CK_LIVE_MS ? [] : x.candles.filter(c => c[0] >= end && c[6] > 0).map(c => [...c.slice(0, 5), c[6] * h.vol_k]); };
// 1-minute data as candles of `min` minutes, on the clock's own marks (owner, 28 Dec 2026: 2, 3, 5 and 15 in the Cockpit). Put together on the page,
// every size is made of the same minutes and a change waits for nothing. last: how far the minutes reach, so that the live ones go on in the candle
// still open; _of: the data they are, whose VWAP is drawn
function hmGroup(h, min){
  const step = min * 60, candles = [], end = h.candles[h.candles.length - 1];
  for(const c of h.candles){
    const t = Math.floor(c[0] / step) * step, b = candles[candles.length - 1];
    if(b && b[0] === t){ b[2] = Math.max(b[2], c[2]); b[3] = Math.min(b[3], c[3]); b[4] = c[4]; b[5] += c[5] || 0; } else candles.push([t, c[1], c[2], c[3], c[4], c[5] || 0]);
  }
  const got = Object.fromEntries(Object.entries(h).filter(([k]) => k[0] !== "_"));      // what the server sent: the page's own notes on the minutes do not fit these
  return {...got, tf: min + "m", candles, last: end ? [hmReach(h) - 1, end[4]] : null, _key: h._key, _of: h, _times: candles.map(c => c[0])};
}
// a chart's VWAP. Of grouped candles it is the minutes' own, as it stood at the end of each: one line, whatever the size
function hmVwapOf(h, late = []){
  const of = h._of || h, step = (parseInt(h.tf, 10) || 1) * 60, all = late.length ? [...hmPaid(of), ...late] : hmPaid(of), at = new Map();
  for(const p of hmVwap(all, late.length ? hmSessions(all.map(c => c[0])).starts : of._starts || [0])){ const t = Math.floor(p.time / step) * step; at.set(t, {...p, time: t}); }
  return [...at.values()];
}
// ... by its minute, for the pictures that draw candles of their own (Director, Telescope): made again once a second while there is a live price
function hmVwMap(h){
  const late = ckReplay == null ? hmTail(h) : [], key = late.length ? Math.floor(Date.now() / 1000) : 0;
  if(!h._vw || h._vwKey !== key){ h._vwKey = key; h._vw = new Map(hmVwapOf(h, late).filter(x => x.value != null).map(x => [x.time, x.value])); }
  return h._vw;
}
window.__chartMark = chartSetMark; chartSetMark();     // set once lcVar exists (the theme is set earlier, in shell.js)
function hmColors(){
  const g = chartSet.grid, gl = a => ({visible: true, color: `rgba(${cssVar("--fg-rgb")},${a})`});
  return {layout: {background: {type: "solid", color: chBg()}, textColor: lcVar("--ink3"), fontFamily: cssVar("--mono"), fontSize: parseFloat(cssVar("--fs-xs")) || 10.5},
    grid: {vertLines: g === "lines" ? gl(.05) : {visible: false}, horzLines: g === "off" ? {visible: false} : gl(g === "lines" ? .06 : .035)},
    rightPriceScale: {borderColor: `rgba(${cssVar("--fg-rgb")},.1)`, entireTextOnly: true}, timeScale: {borderColor: `rgba(${cssVar("--fg-rgb")},.1)`, timeVisible: true, secondsVisible: false},
    crosshair: {mode: 0, vertLine: {color: `rgba(${cssVar("--fg-rgb")},.3)`}, horzLine: {color: `rgba(${cssVar("--fg-rgb")},.3)`}}};
}
// one heatmap chart in a box: the Heatmap tab and the Cockpit each own one, drawing the same data with their own settings
// cfg: data() the heatmap data it draws, span() "today" | "2d" | "all", showLv(), showVw(), optional heat() (false: no heat image), redraw() (the owner's full
// redraw after a real resize), optional weight() and tell(row): the By weight rows and what the hover says of one, and optional est(hm): the
// live candles after the last free one, the estimated ones drawn faded; grow() keeps them up to date between two draws; optional key():
// the data it is meant to show (default: the Heatmap tab's). A double click goes back to the chart's own view
// where the reader's own zoom stands on the new bars: a view that reached the last bar follows it, any other keeps its times.
// r {from, to} in bars; was, now: the times of the bars drawn before and now. null: it can't be placed
function hmKeep(r, was, now){
  if(!r || !was.length || !now.length) return null;
  const last = was.length - 1, i = Math.min(last, Math.max(0, Math.round(r.from))), j = now.findIndex(t => t >= was[i]);
  const by = r.to >= last ? now.length - 1 - last : j < 0 ? null : j - i;
  return by == null ? null : {from: r.from + by, to: r.to + by};
}
// the running candle on its way to where the last trade put it (owner, 28 Dec 2026: smoother). was: as drawn, to: as it is, [time, open, high, low, close, ...];
// k: how much of the way this frame goes, 1 for all of it; least: so near is there. A new candle sets out from its open. The wicks never show a price that did
// not trade, and it comes to rest on the very prices
function onWay(was, to, k, least){
  if(!was) return [...to];
  const [t, o, h, l, c] = to, [a, b, d] = was[0] === t ? was.slice(2, 5) : [o, o, o], go = (x, y) => Math.abs(y - x) <= least ? y : x + (y - x) * k, p = go(d, c);
  return [t, o, Math.max(go(a, h), o, p), Math.min(go(b, l), o, p), p, ...to.slice(5)];
}
const GLIDE_MS = 50, glideBy = ms => REDUCED ? 1 : 1 - Math.exp(-Math.max(0, Math.min(64, ms)) / GLIDE_MS), atRest = (a, b) => !!a && b.every((x, i) => x === a[i]);      // two thirds of the way in 50 ms, there in about 200
function heatChart(el, tip, msg, cfg){
  let hmChart = null, hmCandles = null, hmTags = null, hmLast = null, hmVwNow = null, hmPrim = null, hmMarket = null, hmVw = null, hmWait = null, hmWords = null, hmLayer = null;
  let hmOf = null, hmDrawn = null, hmDrawnT = [], hmUser = false;      // the data on the chart and its key, its bars' times, and whether the reader zoomed or moved it
  let hmSpanAt = null, hmAgain = 0, hmRaf = 0, hmRoom = 0;      // the chart's own view {from, n} in bars, how often it was set again since the last draw, and the timer below
  const hmMine = () => { const t0 = hmChart.timeScale().getVisibleLogicalRange();
    addEventListener("pointerup", () => setTimeout(() => { const t1 = hmChart.timeScale().getVisibleLogicalRange();
      if(t0 && t1 && (Math.abs(t1.from - t0.from) > .5 || Math.abs(t1.to - t0.to) > .5) || !hmCandles.priceScale().options().autoScale) hmUser = true; }, 0), {once: true}); };
  let hmReset = true;          // next draw starts at the latest candles with auto-scaled prices (open, market or timeframe change)
  // the plot's real width (the chart minus its price axis); the old 300 px floor overstated a phone's plot, and the
  // profile then took nearly half of it (final audit 2026-11-21: "2 days" squeezed on a 375 px phone)
  const hmPlotW = () => (hmChart && hmChart.timeScale().width()) || Math.max(100, el.clientWidth - 80);
  const hmGexW = () => { const p = hmPlotW(); return cfg.weight ? obGap() + wtRoom(p, hmChart.options().layout.fontSize) + 26 : Math.min(190, Math.round(p * (p < 400 ? 0.28 : 0.38))); };
  // where the candle that holds time t (s) begins, in pixels; past them all, where the last one ends
  const hmEdge = t => { const T = hmDrawnT, step = (parseInt((cfg.data() || {}).tf, 10) || 1) * 60; let lo = 0, hi = T.length; while(lo < hi){ const m = lo + hi >> 1; T[m] + step <= t ? lo = m + 1 : hi = m; }
    const x = T.length ? hmChart.timeScale().logicalToCoordinate(Math.min(lo, T.length - 1)) : null; return x == null ? null : x + (hmChart.timeScale().options().barSpacing || 6) / 2 * (lo < T.length ? -1 : 1); };
  // the scales the level bubbles and the orders beside the price are painted by (level-bubbles.js, order-book.js): the candles in the picture as boxes to keep clear of, made only
  // when the picture asks for new places (key)
  let hmBars = new Map(), hmVwAt = new Map();                // {time: the candle}, each as it was drawn last; {time: the VWAP}
  function hmScales(W, H){
    const hm = cfg.data(), T = hmDrawnT, ts = hmChart.timeScale(), r = ts.getVisibleLogicalRange(); if(!hm || hm._key !== hmDrawn || !r || !T.length || !hmWords) return null;
    const step = 60 * (parseInt(hm.tf, 10) || 1), bar = ts.options().barSpacing || 6, y = p => hmCandles.priceToCoordinate(p), until = cfg.until(), {x0, end} = hmWords.place(W), last = hmBars.get(T[T.length - 1]) || [], fs = hmChart.options().layout.fontSize;
    const x = t => { if(t < T[0]) return null; const e = hmEdge(t); let lo = 0, hi = T.length; while(lo < hi){ const m = lo + hi >> 1; T[m] <= t ? lo = m + 1 : hi = m; } return e == null ? null : t >= T[lo - 1] + step ? e : e + bar * (t - T[lo - 1]) / step; };
    const boxes = () => { const out = []; for(let i = Math.max(0, Math.floor(r.from)); i < T.length && i <= r.to; i++){ if(until != null && T[i] + step > until) break; const c = hmBars.get(T[i]), a = c && y(c[2]); if(a == null) continue;
      const X = ts.logicalToCoordinate(i), v = cfg.showVw() ? hmVwAt.get(T[i]) : null; out.push([X - bar * .35, a, bar * .7, y(c[3]) - a]); if(v != null) out.push([X - bar / 2, y(v) - 1, bar, 2]); } return out; };      // the VWAP too: it runs over the candles, and through a number
    return {view: "chart", x, y, left: 0, right: x0 - 20 - (until == null ? obGap() : 0), x0, end, W, H, top: 4, low: H - 4, u: Math.max(.8, Math.min(1.1, fs / 11)), until, boxes, bg: chBg(), price: hmLast && hmLast[4], key: [r.from, r.to, y(last[4] || 1), y((last[4] || 1) * 1.001), W, H, x0, T.length, last[2], last[3]].join(),
      levels: end != null && end <= x0 - 8 - obGap() ? cfg.weight().map(q => q.p) : null};      // moved into the past, the picture has no orders of now
  }
  const fade = c => `rgba(${rgbOf(c)},.75)`;                // plain enough to follow the forming candle, still not a free one's colour
  const estBar = (c, rose = chUp(), fell = chDn()) => { const up = c[4] >= c[1] ? rose : fell, col = c[5] ? up : fade(up); return {time: c[0], open: c[1], high: c[2], low: c[3], close: c[4], color: col, wickColor: col}; };
  // the chosen span, with room beside it for the profile: hmGexW() once the candles fill the rest of the width
  function frame(){
    clearTimeout(hmRoom);                         // run before this view is painted, it set the whole chart a candle aside (27 Dec 2026)
    const {from, n} = hmSpanAt, plot = hmPlotW(), bars = Math.max(1, n - from), gw = hmGexW();
    const ro2 = Math.max(16, Math.round(gw * bars / Math.max(100, plot - gw)));
    hmChart.timeScale().applyOptions({rightOffset: ro2});
    hmChart.timeScale().setVisibleLogicalRange({from, to: n + ro2});
  }
  // the candles after the last one drawn, each as it is; the running one glides
  function grow(){
    const hm = cfg.data(); if(!hmCandles || !cfg.est || !hm || hm._end == null || hm !== hmOf) return;
    const from = hm._end, more = cfg.est(hm).filter(c => c[0] >= from), run = more.at(-1); if(!run) return;
    for(const c of more){ if(c !== run) hmCandles.update(estBar(c)); if(hm._est == null){ hm._est = c[0]; hm._first = true; } hm._own = (hm._own || new Map()).set(c[0], c[5]); if(c[0] > hmDrawnT[hmDrawnT.length - 1]) hmDrawnT.push(c[0]); hmBars.set(c[0], c); }
    if(run[0] !== from){ hm._more = true; hmAt = [run[0], run[1], run[1], run[1], run[1], ...run.slice(5)]; hmCandles.update(estBar(hmAt)); }      // a new candle is on the chart at once, at its open: what stands beside the last one finds its place by it
    hmLast = run; hm._end = run[0];
    glideTo(run); vwGrow(hm, run[0] !== from);
  }
  let hmVwT = 0, hmVwEnd = 0;      // when the VWAP last went on (once a second is enough, and at each new candle), and its last bar
  const vwLast = p => { hmVwEnd = p ? p.time : 0; hmVwNow = p && p.value != null ? p : null; };      // a session's first bar has none yet
  function vwGrow(hm, now){
    if(!cfg.showVw() || !now && performance.now() - hmVwT < 1000) return; hmVwT = performance.now();
    const late = hmTail(hm._of || hm); if(!late.length) return;
    for(const p of hmVwapOf(hm, late).slice(-30)) if(p.time >= hmVwEnd && p.time <= hm._end){ hmVw.update(p); hmVwAt.set(p.time, p.value); vwLast(p); }
  }
  let hmAt = null, hmTo = null, hmGo = 0, hmThen = 0;       // the running candle as drawn and as it is, the frame asked for, and when the last one was
  function glideTo(c){ hmTo = c; if(!hmGo && !atRest(hmAt, c)){ hmThen = performance.now() - 16; hmGo = requestAnimationFrame(glide); } }
  function glide(now){
    hmGo = 0; if(!hmTo) return;
    const ms = now - hmThen, px = Math.abs(hmCandles.coordinateToPrice(1) - hmCandles.coordinateToPrice(0));      // px: what one pixel is worth
    if(ms > 11){ hmThen = now; hmAt = onWay(hmAt, hmTo, glideBy(ms), px > 0 ? px * .3 : 1); hmCandles.update(estBar(hmAt)); }      // sixty pictures a second are enough, on a faster screen too
    if(!atRest(hmAt, hmTo)) hmGo = requestAnimationFrame(glide);
  }
  // the time left until the last candle closes, under its price on the axis (owner, 28 Dec 2026): with a live price only, and while that candle is the
  // one running now
  let hmLeft = "";
  function clock(){
    const hm = cfg.data(), min = hm && parseInt(hm.tf, 10) || 1, past = cfg.until && cfg.until() != null;
    const t = !past && hm && hm._key === hmDrawn && hm._end + min * 120 > Date.now() / 1000 ? ckLeft(min) : "";
    if(hmTags && t !== hmLeft){ hmLeft = t; hmTags.requestUpdate(); }
  }
  // what stands on the axis: the live price, and where no By weight column names them the last snapshot's levels and VWAP. Nothing on a past time
  function tags(){
    const hm = cfg.data(); if(!hm || hm._key !== hmDrawn || cfg.until && cfg.until() != null) return [];
    // the last price in words, at the height the candle has reached: cream, up or down (owner, 28 Dec 2026). Without a live candle it is the page's own price where that
    // one is newer: after the 5 PM break the tag said the 4:58 candle's close and the Cockpit beside it the last trade of 4:59 (28 Dec 2026)
    const c = hmLast, px = c && hm._est == null && cfg.now ? cfg.now(c[4], hm._end + (parseInt(hm.tf, 10) || 1) * 60) : c && c[4];
    const lv = cfg.weight || !cfg.showLv() ? [] : hm._tags.map(t => ({p: t.p, name: t.k, css: t.col}));
    return [...lv, ...(hmVwNow && cfg.showVw() && !cfg.weight ? [{p: hmVwNow.value, name: hmVwName(hm._of || hm), css: chVw()}] : []), ...(c ? [{p: px, on: px === c[4] && hmAt && hmAt[0] === c[0] ? hmAt[4] : px, left: hmLeft, css: cssVar("--tag"), ink: cssVar("--tag-ink"), line: c[4] >= c[1] ? chUp() : chDn(), pin: true}] : [])];
  }
  // the By weight column's rows: the levels, and VWAP at the end of its own line
  function weights(){
    const hm = cfg.data(); if(!hm || hm._key !== hmDrawn) return [];
    return [...cfg.weight(), ...(hmVwNow && cfg.showVw() && cfg.until() == null ? [{p: hmVwNow.value, says: [hmVwName(hm._of || hm), "VWAP"], css: chVw(), share: null, line: false}] : [])];
  }
  function draw(){
  const LC = window.LightweightCharts, hm = cfg.data();
    el.classList.remove("hm-wait");
    const fresh = !hmChart;
    if(fresh){
      hmChart = LC.createChartEx(el, hmAxis(LC), Object.assign({autoSize: true, handleScale: {axisPressedMouseMove: true}, localization: {dateFormat: "dd MMM 'yy"}}, hmColors()));
      hmChart.applyOptions(hmTimeOpts());
      // two days of 1-minute bars (~2,700) must fit the width: below the library's default minimum bar spacing
      // (0.5 px) it ignores the requested range and falls back to its default zoom
      hmChart.applyOptions({timeScale: {minBarSpacing: 0.05}});
      // a real width change (window resize, phone rotation) re-frames the chosen span; the library alone keeps the old
      // bar spacing, so a wider window showed empty days on the left (sweep 2026-11-21)
      let hmW = el.clientWidth, hmRT = 0;
      new ResizeObserver(() => { const w = el.clientWidth;
        if(w >= 100 && Math.abs(w - hmW) > 40){ hmW = w; clearTimeout(hmRT); hmRT = setTimeout(() => { hmReset = true; cfg.redraw(); }, 200); } }).observe(el);
      hmCandles = hmChart.addCandlestickSeries({upColor: lcVar("--good"), downColor: lcVar("--bad"), borderVisible: false, wickUpColor: lcVar("--good"), wickDownColor: lcVar("--bad"),
        priceLineVisible: false, lastValueVisible: false});      // its line is drawn with its tag
      hmPrim = new HeatPrimitive(cfg); hmCandles.attachPrimitive(hmPrim);
      hmVw = hmChart.addLineSeries({lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false});
      hmCandles.attachPrimitive(hmTags = new AxisTags(tags));
      if(cfg.weight){ hmCandles.attachPrimitive(hmWords = new WeightRows(weights, hmEdge, () => cfg.until(), wtRoom, () => cfg.until() == null ? obGap() : 0)); hmPrim.column = W => hmWords.place(W).x0; }
      if(cfg.layer) hmCandles.attachPrimitive(hmLayer = cfg.layer(hmScales));      // over the levels' lines, under the candles
      hmChart.subscribeCrosshairMove(hmHover);
      // the library measures its box a frame late, and the price axis takes its width from labels drawn after the view was set: each cut the
      // day's first bars off, and the next refresh, 15 s later, moved the whole chart (26 Dec 2026). The view is set again at once
      hmChart.timeScale().subscribeSizeChange(() => { cancelAnimationFrame(hmRaf);
        hmRaf = requestAnimationFrame(() => { if(hmSpanAt && !hmUser && !hmReset && hmAgain++ < 5) frame(); }); });
      hmChart.timeScale().subscribeVisibleLogicalRangeChange(() => { clearTimeout(hmRoom); hmRoom = setTimeout(() => {
        const want = Math.max(16, Math.ceil(hmGexW() / (hmChart.timeScale().options().barSpacing || 6)));
        // only when the last candle is in view with too little room beside it: else a zoom into the morning jumped to now
        const room = hmChart.timeScale().scrollPosition();
        if(room >= 0 && want - room > 2) hmChart.timeScale().applyOptions({rightOffset: want}); }, 150); });
      el.addEventListener("wheel", () => { hmUser = true; }, {passive: true, capture: true});
      el.addEventListener("pointerdown", hmMine, true);
      el.addEventListener("dblclick", () => { hmReset = true; cfg.redraw(); });
      el.appendChild(tip); el.appendChild(msg);   // keep them above the chart's canvases
    } else { hmChart.applyOptions(hmColors()); hmChart.applyOptions(hmTimeOpts()); }
    hmCandles.applyOptions({upColor: chUp(), downColor: chDn(), wickUpColor: chUp(), wickDownColor: chDn()});
    // keep the reader's zoom only for a redraw of the same data's market and timeframe (a range picked while
    // another timeframe loads applies when that data arrives). Until 24 Dec 2026 the Cockpit's was lost at every redraw
    const est = cfg.est ? cfg.est(hm) : [], real = est.length ? hm.candles.filter(c => c[0] < est[0][0]) : hm.candles;      // a free bar still open goes on as an estimated one
    const times = [...real, ...est].map(c => c[0]), same = !hmReset && hmMarket === hm._key;
    hm._est = est.length ? est[0][0] : null; hm._own = new Map(est.map(c => [c[0], c[5]])); hm._first = hm._more = false;      // which of them are the futures' own; and nothing came since
    const run = est.at(-1) || null; if(!same || !run || !hmAt || hmAt[0] !== run[0] || hmAt[1] !== run[1]) hmAt = run && [...run];      // a candle on its way goes on from where it is
    if(!same) hmUser = false;
    const keep = same && hmUser ? hmKeep(hmChart.timeScale().getVisibleLogicalRange(), hmDrawnT, times) : null;
    // room right of the last candle for the latest profile: about 190 px (less on a phone), whatever the zoom
    if(!keep) hmChart.timeScale().applyOptions({rightOffset: Math.max(16, Math.ceil(hmGexW() / (hmChart.timeScale().options().barSpacing || 6)))});
    const rose = chUp(), fell = chDn(); hmCandles.setData([...real.map(c => ({time: c[0], open: c[1], high: c[2], low: c[3], close: c[4]})), ...est.map(c => estBar(c === run ? hmAt : c, rose, fell))]);
    if(run) glideTo(run); else hmTo = null;
    hmLast = est.at(-1) || real.at(-1) || null; hm._end = times[times.length - 1]; hmOf = hm; hmDrawn = hm._key; hmDrawnT = times; hmBars = new Map([...real, ...est].map(c => [c[0], c]));
    hmVw.applyOptions({color: chVw(), visible: cfg.showVw()});
    const vw = hmVwapOf(hm, est.length ? hmTail(hm._of || hm) : []); hmVw.setData(vw); hmVwAt = new Map(vw.map(p => [p.time, p.value])); vwLast(vw.at(-1));
    // level paths (steadied) as [from bar, to bar, price] per snapshot; today's values as axis labels only
    hm._lv = {};
    const C = hm._cols;
    for(const k of ["cw", "pw"]) hm._lv[k] = hmLevelRuns(C, k, hm.factor, hm.offset);
    const lastCol = hm.columns[hm.columns.length - 1];
    hm._tags = !lastCol ? [] : [["zg", "ZG", cssVar("--zg")], ["cw", "CW", cssVar("--pos")], ["pw", "PW", cssVar("--neg")]]
      .filter(([k]) => lastCol[k] != null).map(([k, title, col]) => ({k: title, p: colFut(lastCol, k, hm.factor, hm.offset), col}));
    if(keep) hmChart.timeScale().setVisibleLogicalRange(keep);
    else if(el.clientWidth < 100){                 // not laid out yet (a hidden tab): set the view once it has a size
      hmReset = true;
      // one waiting observer, however many redraws come while it is hidden (each used to add one, and showing the page
      // then ran one redraw per refresh missed: verify-all 3.2, 13 Dec 2026)
      if(!hmWait){ hmWait = new ResizeObserver(() => { if(el.clientWidth >= 100){ hmWait.disconnect(); hmWait = null; cfg.redraw(); } }); hmWait.observe(el); }
    } else {
      hmCandles.priceScale().applyOptions({autoScale: true}); hmReset = false;
      const n = times.length, st = hm._days || [0];
      // a session under 3 hours old (just after the 18:00 reopen) is too short to count as one of the days shown
      const young = st.length > 1 && n && hm._end - hm._times[st[st.length - 1]] < 3 * 3600 ? 1 : 0;
      // and never fewer than 36 candles: at 9 PM ET a session holds a dozen of 15 minutes, as wide as blocks
      const from = Math.max(0, Math.min(n - 36, (cfg.span() === "all" ? 0 : st[Math.max(0, st.length - (cfg.span() === "2d" ? 2 : 1) - young)] || 0) - 2));
      hmSpanAt = {from, n}; hmAgain = 0; frame();
    }
    if(hm._key === (cfg.key ? cfg.key() : market + hmTf)) hmMarket = hm._key;
  }
  const hmTipAt = p => tipBeside(tip, el, p);
  let hmTold = 0;
  function hmHover(p){
    const ms = performance.now(); if(p && p.point && !p.sourceEvent && ms - hmTold < 1000) return;      // the pointer rests and only the candle moves: once a second
    hmTold = ms;
    const hm = cfg.data(), until = cfg.until && cfg.until(), first = cfg.first && p && p.point && cfg.first(p.point), lv = !first && hmWords && hm && p && p.point && hmWords.at(p.point);
    if(first){ tip.innerHTML = first; hmTipAt(p.point); return; }
    if(lv && cfg.tell(lv)){ tip.innerHTML = cfg.tell(lv); hmTipAt(p.point); return; }
    // a replay: nothing after its time, not even the hover (a bar counts once it has closed by then)
    if(!p || !p.time || !p.point || !hm || (until != null && p.time + (parseInt(hm.tf, 10) || 1) * 60 > until)){ tip.classList.remove("on"); return; }
    const price = hmCandles.coordinateToPrice(p.point.y);
    let col = null; for(const c of hm.columns){ if(hmSnap(hm._bars, c.t) <= p.time) col = c; else break; }
    if(price == null || !col){ tip.classList.remove("on"); return; }
    if(p.time - col.t > HM_GAP_S){
      tip.innerHTML = `<b>${num(price, 2)}</b> · no GEX saved for this time<br><span class="c-ink3">the newest saved snapshot is ${esc(new Date(col.t * 1000).toLocaleString("en-US", {...ET, weekday: "short", hour: "numeric", minute: "2-digit"}))} ET</span>`;
      hmTipAt(p.point); return; }
    // the strike nearest the pointer that holds real gamma, or the band under it where the snapshot has only those
    const [cf, co] = colMap(col, hm.factor, hm.offset), at = (price - co) / cf;
    const j = col.k ? col.k.reduce((best, k, i) => Math.abs(k - at) < Math.abs(col.k[best] - at) ? i : best, 0) : Math.round((at - col.base) / col.w), v = (col.g || col.v)[j];
    const share = v == null ? 0 : Math.abs(v) / Math.max(1e-9, ...(col.g || col.v).map(Math.abs));
    const where = col.k ? ` at ${num(colFut({...col, s: col.k[j]}, "s", hm.factor, hm.offset), 2)} (strike ${num(col.k[j], 0)})` : "";
    const than = col.rel || v == null ? "" : share === 1 ? ", the strongest then" : `, ${share < .01 ? "under 1" : num(share * 100, 0)}% of the strongest then`;
    const when = new Date(col.t * 1000).toLocaleString("en-US", {...ET, weekday: "short", hour: "numeric", minute: "2-digit"});
    const from = col.src ? ` · ${esc(col.src)}` : "";        // the local heatmap names each column's source
    const held = !col.held ? "" : col.moved
      ? `<br><span class="c-ink3">options not trading: the close's open interest and vols, priced at the futures' price</span>`
      : `<br><span class="c-ink3">held from the last close: these options were not trading, so the levels stood still until they reopened</span>`;
    const step = (parseInt(hm.tf, 10) || 1) * 60, heard = (hm.own || []).filter(t => t >= p.time && t < p.time + step).length, est = hm._est != null && p.time >= hm._est ? `<br><span class="c-ink3">${hm._own && hm._own.get(p.time) ? `a live candle: ${CK_OFF[market] || ""} from the exchange's, whose own takes its place in about 10 minutes${(livePx[market] || {}).credit ? `. ${livePx[market].credit}` : ""}` : "an estimated candle: the free ones have not come this far yet"}</span>`
      : heard ? `<br><span class="c-ink3">${heard < step / 60 ? "in part " : ""}from the live feed, ${CK_OFF[market] || ""} from the exchange's: the free candles leave minutes out here${(livePx[market] || {}).credit ? `. ${livePx[market].credit}` : ""}</span>` : "";
    tip.innerHTML = `<b>${num(price, 2)}</b> · snapshot ${esc(when)} ET${from}${held}${est}<br>${v == null ? "outside the saved range" : col.rel ? `relative gamma ${signed(v, 0)} (older snapshot)` : `net GEX${where} <b class="${v >= 0 ? "c-pos" : "c-neg"}">${money(v * 1e6)}</b> per 1%${col.k ? "" : ` in this ${num(col.w, 0)}-point row`}${than}`}`
      + (cfg.weight ? "" : `<br><span class="c-ink3">ZG ${num(colFut(col, "zg", hm.factor, hm.offset), 0)} · CW ${num(colFut(col, "cw", hm.factor, hm.offset), 0)} · PW ${num(colFut(col, "pw", hm.factor, hm.offset), 0)}</span>`);
    hmTipAt(p.point);
  }
  return {draw, grow, clock, mine: () => { hmUser = true; }, update: () => hmPrim && hmPrim.requestUpdate && hmPrim.requestUpdate(), reset: () => { hmReset = true; },
    // another market's (or timeframe's) data is on its way: its chart must not stand beside the new one's numbers
    hold: () => { hmReset = true; hmMarket = null; el.classList.add("hm-wait"); if(msg.hidden){ msg.innerHTML = `<span class="skeleton sk-line">Loading the chart</span>`; msg.hidden = false; } },
    under: p => { hmCandles.attachPrimitive(p); for(const q of [hmTags, hmWords, hmLayer]) if(q){ hmCandles.detachPrimitive(q); hmCandles.attachPrimitive(q); } },      // drawn beneath the labels
    tags, layout: () => hmTags.layout(hmChart.paneSize().height), words: () => { const {width, height} = hmChart.paneSize(); return hmWords.layout(width, height); },
    get key(){ return hmMarket; }, get chart(){ return hmChart; }, get series(){ return hmCandles; }, get vwSeries(){ return hmVw; },
    vwap: on => { if(hmVw) hmVw.applyOptions({visible: on}); }};
}
