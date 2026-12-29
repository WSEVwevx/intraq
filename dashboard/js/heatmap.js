// The Heatmap: futures candles over the gamma history. heatChart() is shared with the Cockpit's chart.

// ---------- GEX heatmap: futures candles (Lightweight Charts) with the gamma history painted underneath
let hm = null;            // the heatmap data, shared by every chart that draws it (Heatmap, Cockpit)
let hmSpan = store.get("gex.hmspan2", "2d");        // visible range: today's session, two sessions (default), or everything loaded
let hmTf = store.get("gex.hmtf", "5m"), hmOpacity = Number(store.get("gex.hmop", "50")), hmShowLv = store.get("gex.hmlv", "1") === "1", hmShowVw = store.get("gex.hmvw", "1") === "1";
const hmUrl = () => STATIC ? `data/heatmap-${market}-${hmTf}.json` : `/api/heatmap?market=${encodeURIComponent(market)}&tf=${hmTf}`;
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
// an answer under way is shared: opening the page asked for the same 528 KB twice (29 Dec 2026)
const hmAsk = {}, hmGet = url => hmAsk[url] = hmAsk[url] || fetchFresh(url).then(okJson).finally(() => { delete hmAsk[url]; });
let hmLate = 0, hmTries = 0;             // a chart that says "late" is the last one, its successor under way: asked for again, ten times at most
async function loadHeatmap(){
  if(!(await needCharts())){ $("hmMsg").textContent = LC_FAIL; $("hmMsg").hidden = false; return; }
  const want = market + hmTf;
  if(hm && hm._key !== want){ HMC.hold(); for(const id of ["hmSub", "hmNote", "hmScale"]) $(id).textContent = ""; }
  let got;
  try { got = await hmGet(hmUrl()); }
  catch(e){ $("hmMsg").textContent = offline(e); $("hmMsg").hidden = false; return; }
  if(want !== market + hmTf || hm === got) return;         // the market or timeframe changed while loading, or it is drawn already
  hm = got; hm._key = want;                                 // which market and timeframe this data is for
  clearTimeout(hmLate); hmTries = got.late ? hmTries + 1 : 0;
  if(got.late && hmTries <= 10) hmLate = setTimeout(() => { if(page === "heatmap") loadHeatmap(); }, 2000);
  renderHeatmap();
}
// a level's path through the snapshots without short flickers: median of 7, then a change only
// counts once it holds for two snapshots in a row (walls often hop between two strikes and back)
function hmSteady(vals){
  const med = vals.map((v, i) => { const w = vals.slice(Math.max(0, i - 3), i + 4).filter(x => x != null).sort((a, b) => a - b); return v == null || !w.length ? null : w[w.length >> 1]; });
  const out = []; let cur = null;
  med.forEach((v, i) => { if(cur == null || (v != null && v !== cur && med[i + 1] === v)) cur = v; out.push(v == null ? null : cur); });
  return out;
}
// New York time for the heatmap's axis and crosshair (the chart library would show UTC)
const hmFmt = {
  hm: new Intl.DateTimeFormat("en-US", {...ET, hour: "2-digit", minute: "2-digit", hourCycle: "h23"}),   // matching only ("09:30")
  hm12: new Intl.DateTimeFormat("en-US", {...ET, hour: "numeric", minute: "2-digit"}),                 // what the axis shows
  day: new Intl.DateTimeFormat("en-US", {...ET, month: "short", day: "numeric"}),                 // the axis' day marks (hmAxis: New York's midnights)
  full: new Intl.DateTimeFormat("en-US", {...ET, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}),
  wd: new Intl.DateTimeFormat("en-US", {...ET, weekday: "short", month: "short", day: "numeric"}),   // "Fri Dec 11 open", month-first
};
// a column's price k (index points) in futures with the mapping saved with its snapshot (gexsys/heatmap.py: f, o), never
// a later ratio; a column saved before that carries none and takes the file's (factor, offset)
const colMap = (c, factor, offset) => c.f != null ? [c.f, c.o || 0] : [factor, offset || 0];
function colFut(c, k, factor, offset){
  const v = c && c[k];
  if(v == null) return null;
  const [f, o] = colMap(c, factor, offset);
  return futPx(v, f, o);
}
// a wall's path, one [from bar, to bar, futures price, strike] per column: steadied in index points, so one strike stays
// one run while the basis drifts, and each column sits at its own map's price
function hmLevelRuns(C, k, factor, offset){
  const st = hmSteady(C.map(c => c[k] == null ? null : c[k]));
  return C.map((c, i) => [c._bar, C[i + 1] ? C[i + 1]._bar : null, st[i] == null ? null : colFut({...c, [k]: st[i]}, k, factor, offset), st[i]]);
}
// the card's "as of": the newest GEX snapshot and the newest candle in the file, not the time it was loaded
// live: say when the newest snapshot or bar is older than its limit (gexsys/freshness.py); not in a replay
function hmAsOf(h, tf, live = true, est = "", name = tf){      // name: the size of the candles made from these
  const s = h.columns[h.columns.length - 1], c = h.candles[h.candles.length - 1], n = h.columns.length;
  const tfS = (parseInt(tf, 10) || 1) * 60;                // a bar counts from its end: one still forming is not old
  const at = c && Math.max(c[0], h.last ? h.last[0] : 0);  // in a longer bar the last trade says how far they reach
  const sOld = live && s ? overAge(s.t * 1000, "levels") : "", cOld = live && c ? overAge((c[0] + tfS) * 1000, "candles") : "";
  return `${name} candles, delayed${c ? `, last ${tmET(at * 1000)} ET` : ""}${cOld ? ` (${cOld})` : ""}${est}${hmHoleTxt(h)}`
    + ` · ${n} GEX snapshot${n === 1 ? "" : "s"}${s ? `, latest ${tmET(s.t * 1000)} ET` : ""}${sOld ? ` (${sOld})` : ""}`;
}
function hmTimeOpts(){
  return {localization: {timeFormatter: t => hmFmt.full.format(new Date(t * 1000)) + " ET", priceFormatter: p => num(p, 2)},
    timeScale: {tickMarkFormatter: (t, type) => type < 3 ? hmFmt.day.format(new Date(t * 1000)) : hmFmt.hm12.format(new Date(t * 1000))}};
}
// The chart library counts days, and the hours it marks first, in UTC: "Dec 24" stood at 7 PM ET on the 23rd (26 Dec 2026). It asks this
// class how much each bar's time matters on the axis: the library's own weights (4.2.0), read off New York's clock
const HM_TICK = [[43200, 33], [21600, 32], [10800, 31], [3600, 30], [1800, 22], [300, 21], [60, 20], [1, 10]];      // a new 12, 6, 3, 1 hours, 30, 5, 1 minutes, second
const nyOff = t => { const h = Math.floor(t / 3600), d = new Date(h * 36e5), m = nyOff.m || (nyOff.m = new Map());      // New York less UTC, in seconds
  if(!m.has(h)) m.set(h, ((+hmFmt.hm.format(d).slice(0, 2) - d.getUTCHours() + 24) % 24 - 24) * 3600); return m.get(h); };
function hmTick(t, was){
  const a = new Date((t + nyOff(t)) * 1000), b = new Date((was + nyOff(was)) * 1000);
  if(a.getUTCFullYear() !== b.getUTCFullYear()) return 70;
  if(a.getUTCMonth() !== b.getUTCMonth()) return 60;
  if(a.getUTCDate() !== b.getUTCDate()) return 50;
  const x = HM_TICK.find(([s]) => Math.floor(a / 1000 / s) !== Math.floor(b / 1000 / s));
  return x ? x[1] : 0;
}
const hmAxis = LC => new (class extends LC.defaultHorzScaleBehavior() {
  fillWeightsForPoints(ps, from = 0){
    const n = ps.length, T = i => ps[i].originalTime;
    for(let i = Math.max(1, from); i < n; i++) ps[i].timeWeight = hmTick(T(i), T(i - 1));
    if(!from && n > 1) ps[0].timeWeight = hmTick(T(0), T(0) - Math.ceil((T(n - 1) - T(0)) / (n - 1)));      // the first bar: as if one more stood before it
  }
})();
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
// one column per candle: snapshots that fall in the same bar are averaged band by band (several 2 px
// slivers drawn on top of each other stacked their colour into stripes)
function hmPerBar(cols, times){
  const out = [];
  for(const c of cols){
    const bar = hmSnap(times, c.t), prev = out[out.length - 1];
    if(prev && prev._bar === bar && !!prev.rel === !!c.rel && !prev.k === !c.k && prev.w === c.w && prev.base === c.base && prev.v.length === c.v.length){
      prev._of.push(c); prev.v = prev.v.map((v, b) => v + (c.v[b] - v) / prev._of.length);   // running mean
      Object.assign(prev, {zg: c.zg, cw: c.cw, pw: c.pw, t: c.t});
    } else out.push({...c, v: c.v.slice(), _bar: bar, _of: [c]});
  }
  return out;
}
// each band averaged with the same price band in the snapshots around it (same kind only), so
// back-to-back snapshots that differ slightly don't paint as stripes; the tooltip keeps the raw values
const hmAlike = (c, o) => !!o.rel === !!c.rel && !o.k === !c.k && o.w === c.w;
function hmSmooth(cols, k = 3){
  return cols.map((c, i) => {
    const sum = new Map(), n = [];
    for(let j = Math.max(0, i - k); j <= Math.min(cols.length - 1, i + k); j++){
      const o = cols[j];
      if(!hmAlike(c, o)) continue;
      n.push(j);
      o.v.forEach((v, b) => { const key = Math.round((o.base + b * o.w) * 100); sum.set(key, (sum.get(key) || 0) + v); });
    }
    return {...c, v: c.v.map((_, b) => (sum.get(Math.round((c.base + b * c.w) * 100)) || 0) / n.length)};
  });
}
// the same for single strikes: the mean of several snapshots, strike by strike (one a snapshot leaves out counts 0 there)
function hmMean(cols){
  const sum = new Map();
  for(const c of cols) c.k.forEach((k, i) => sum.set(k, (sum.get(k) || 0) + c.g[i]));
  const k = [...sum.keys()].sort((a, b) => a - b);
  return {k, g: k.map(x => sum.get(x) / cols.length)};
}
// each column's strikes as they are drawn (null: it was saved with bands only): its own bar's mean, then with the bars around it.
// Only where the heat is painted: the Cockpit draws none
function hmStrikes(cols, k){
  const bar = cols.map(c => c.k ? hmMean(c._of) : null);
  return cols.map((c, i) => c.k ? hmMean(bar.slice(Math.max(0, i - k), i + k + 1).filter((_, j) => hmAlike(c, cols[Math.max(0, i - k) + j]))) : null);
}
// how strongly a strike is painted, 0 to 1: its net gamma as a share of the strongest one's AT THAT MOMENT. One scale for all days
// painted everything over one amount the same full blue; on 24 Dec 2026, a quiet half day with options expiring at 1 PM ET, that was
// every strike near the price: one block. Under 12% nothing is painted
const HM_FLOOR = 0.12, HM_LINE = 1.6;      // a thin line needs more ink than a row 40 points high to look as bright
const hmShare = (x, top) => { const s = Math.min(1, Math.abs(x) / top); return s <= HM_FLOOR ? 0 : ((s - HM_FLOOR) / (1 - HM_FLOOR)) ** 1.2; };
// the row of the heat image of one snapshot: signed strengths from the top price `hi` down, `px` futures points each. A strike is a line a
// quarter of a band high (10 points on NQ, 2.5 on ES) at its own price; a band is as high as it is, fading at its edges, so
// two strong ones side by side stay two. Each with the mapping saved with its snapshot, as the walls' lines are
function hmRow(c, strikes, row, hi, px, factor, offset){
  const [f, o] = colMap(c, factor, offset), list = strikes ? strikes.g : c.v, top = Math.max(1e-9, ...list.map(Math.abs));
  row.fill(0);
  if(strikes) strikes.k.forEach((k, i) => {
    const s = hmShare(strikes.g[i], top); if(!s) return;
    const half = c.w * f / 8, at = (hi - (k * f + o)) / px, from = Math.max(0, Math.round(at - half / px)), to = Math.min(row.length, Math.round(at + half / px));
    for(let r = from; r < to; r++){ const v = r === from || r === to - 1 ? .6 * s : s; if(v > Math.abs(row[r])) row[r] = strikes.g[i] < 0 ? -v : v; }
  });
  else for(let r = 0; r < row.length; r++){
    const at = ((hi - (r + .5) * px - o) / f - c.base) / c.w, b = Math.round(at), v = c.v[b]; if(v == null) continue;
    const d = Math.abs(at - b);
    row[r] = Math.sign(v) * hmShare(v, top) * (d > .2 ? 1 - .8 * ((d - .2) / .3) : 1);
  }
  return row;
}
// a candle more than 90 minutes after the newest saved snapshot has no GEX: it gets the hatched "no saved GEX" ground
// instead of an old snapshot's colour (the hosted build runs every few minutes while futures trade, hourly when closed)
const HM_GAP_S = 5400;
// the runs of candles with no saved GEX, as [first, last] candle indexes
function hmGaps(times, cols){
  const out = []; let ci = -1;
  for(let k = 0; k < times.length; k++){
    while(ci + 1 < cols.length && (cols[ci + 1]._bar == null || cols[ci + 1]._bar <= times[k])) ci++;
    if(ci < 0 || times[k] - cols[ci].t <= HM_GAP_S) continue;
    const last = out[out.length - 1];
    last && last[1] === k - 1 ? last[1] = k : out.push([k, k]);
  }
  return out;
}
// the runs of candles drawn from a snapshot whose options were not trading (NDX after the close), as [first, last,
// moved]: moved = the close's chain priced at the futures' price (it moves with them), else held at the close
function hmHeld(times, cols){
  const out = []; let ci = -1;
  for(let k = 0; k < times.length; k++){
    while(ci + 1 < cols.length && (cols[ci + 1]._bar == null || cols[ci + 1]._bar <= times[k])) ci++;
    if(ci < 0 || !cols[ci].held || times[k] - cols[ci].t > HM_GAP_S) continue;
    const last = out[out.length - 1], mv = !!cols[ci].moved;
    last && last[1] === k - 1 && last[2] === mv ? last[1] = k : out.push([k, k, mv]);
  }
  return out;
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
function hmVwapOf(h){
  if(!h._of) return hmVwap(h.candles, h._starts || [0]);
  const step = parseInt(h.tf, 10) * 60, at = new Map();
  for(const p of hmVwap(h._of.candles, h._of._starts || [0])){ const t = Math.floor(p.time / step) * step; at.set(t, {...p, time: t}); }
  return [...at.values()];
}
// the heat as one image over the whole chart: a pixel per candle across and 16 per band down. Each candle shows the latest snapshot
// at or before it
function hmAtlas(hm, pos, neg, maxA){
  const C = hm._cols, times = hm._bars, N = times.length;
  if(!C.length || !N) return null;
  const ws = {}; C.forEach(c => { const w = c.w * colMap(c, hm.factor, hm.offset)[0]; ws[w] = (ws[w] || 0) + 1; });
  const px = Number(Object.keys(ws).sort((a, b) => ws[b] - ws[a])[0]) / 16;        // the usual band, in futures points
  const edge = (c, b) => { const [f, o] = colMap(c, hm.factor, hm.offset); return (c.base + b * c.w) * f + o; };
  const hi = Math.max(...C.map(c => edge(c, c.v.length - .5))), H = Math.min(4000, Math.ceil((hi - Math.min(...C.map(c => edge(c, -.5)))) / px));
  const cv = document.createElement("canvas"); cv.width = N; cv.height = H;
  const g = cv.getContext("2d"), img = g.createImageData(N, H), d = img.data, row = new Float32Array(H), strikes = hmStrikes(C, hm._near);
  let ci = -1, done = -1;
  for(let k = 0; k < N; k++){
    while(ci + 1 < C.length && (C[ci + 1]._bar == null || C[ci + 1]._bar <= times[k])) ci++;
    if(ci < 0) continue;                                   // before the first snapshot: no heat
    if(times[k] - C[ci].t > HM_GAP_S) continue;            // no saved GEX this late: the hatched ground, not old colour
    if(done !== ci){ hmRow(C[ci], strikes[ci], row, hi, px, hm.factor, hm.offset); done = ci; }
    for(let r = 0; r < H; r++){
      const v = row[r]; if(!v) continue;
      const rgb = v > 0 ? pos : neg, q = (r * N + k) * 4;
      d[q] = rgb[0]; d[q + 1] = rgb[1]; d[q + 2] = rgb[2]; d[q + 3] = Math.round(Math.min(1, Math.abs(v) * maxA * (strikes[ci] ? HM_LINE : 1)) * 255);
    }
  }
  g.putImageData(img, 0, 0);
  return {cv, hi, lo: hi - H * px, N, H};                    // its top and bottom price
}
// bar time at or before t (columns snap to the candle they fall in)
function hmSnap(times, t){ let lo = 0, hi = times.length - 1; if(hi < 0 || t < times[0]) return null; while(lo < hi){ const m = (lo + hi + 1) >> 1; times[m] <= t ? lo = m : hi = m - 1; } return times[lo]; }
class HeatPrimitive {
  constructor(cfg){ this.cfg = cfg; this.says = []; const view = (z, draw) => ({zOrder: () => z, renderer: () => ({draw})}); this._views = [view("bottom", t => this.draw(t)), view("top", t => this.names(t))]; }
  attached(p){ this.chart = p.chart; this.series = p.series; this.requestUpdate = p.requestUpdate; }
  detached(){ this.chart = null; }
  updateAllViews(){}
  paneViews(){ return this._views; }
  // the names beside the bars, over the price's dotted line and on a plate of the chart's colour: with price at a level the line ran through that level's name
  names(target){
    if(this.says.length) target.useBitmapCoordinateSpace(({context: ctx}) => {
      ctx.save();
      for(const q of this.says){
        ctx.font = q.font; ctx.globalAlpha = 1; ctx.fillStyle = chBg(); ctx.fillRect(q.x - q.fs * .3, q.y - q.fs * .9, ctx.measureText(q.label).width + q.fs * .6, q.fs * 1.2);
        ctx.globalAlpha = q.weak ? .7 : 1; ctx.fillStyle = q.col; ctx.fillText(q.label, q.x, q.y);
      }
      ctx.restore();
    });
  }
  draw(target){
    const hm = this.cfg.data(); this.says = [];
    if(!this.chart || !hm || !hm._cols || !hm._cols.length) return;
    const ts = this.chart.timeScale(), times = hm._times, fac = hm.factor, off = hm.offset;
    const pos = rgbOf(cssVar("--pos")), neg = rgbOf(cssVar("--neg")), maxA = hmOpacity / 100;
    target.useBitmapCoordinateSpace(sc => {
      const ctx = sc.context, hr = sc.horizontalPixelRatio, vr = sc.verticalPixelRatio, W = sc.bitmapSize.width;
      // a snapshot before the first candle has no bar: it sits at the left edge
      const xOf = bt => bt == null ? 0 : ts.timeToCoordinate(bt);
      // the clear space right of the last candle holds the latest profile (the heat image ends at the last bar)
      const lastX = times.length ? ts.timeToCoordinate(hm._end ?? times[times.length - 1]) : null, bar = ts.options().barSpacing || 6;
      const key = [hmOpacity, pos, neg].join(), heat = !this.cfg.heat || this.cfg.heat();   // cfg.heat(): false draws no heat image
      if(heat && hm._atlasKey !== key){ hm._atlas = hmAtlas(hm, pos, neg, maxA); hm._atlasKey = key; }
      const A = heat ? hm._atlas : null;
      if(A){
        // first and last bar centres (the library returns 0 for half-bar positions), widened by half a bar
        const x0 = ts.logicalToCoordinate(0), xn = ts.logicalToCoordinate(A.N - 1), half = A.N > 1 ? (xn - x0) / (A.N - 1) / 2 : bar / 2;
        const xa = x0 == null ? null : x0 - half, xb = xn == null ? null : xn + half;
        const ya = this.series.priceToCoordinate(A.hi), yb = this.series.priceToCoordinate(A.lo);
        if(xa != null && xb != null && ya != null && yb != null){
          ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high";
          ctx.drawImage(A.cv, 0, 0, A.N, A.H, xa * hr, ya * vr, (xb - xa) * hr, (yb - ya) * vr);
        }
        // the stretches with no saved GEX: a hatched ground that says so, never an old snapshot's colour
        if(x0 != null && xn != null){
          const Hb = sc.bitmapSize.height, pc = document.createElement("canvas"), st = Math.max(6, Math.round(8 * hr));
          pc.width = pc.height = st;
          const pg = pc.getContext("2d"); pg.strokeStyle = `rgba(${cssVar("--fg-rgb")},.16)`; pg.lineWidth = Math.max(1, hr);
          pg.beginPath(); pg.moveTo(0, st); pg.lineTo(st, 0); pg.stroke();
          ctx.save(); ctx.fillStyle = ctx.createPattern(pc, "repeat");
          ctx.font = `600 ${Math.round((parseFloat(cssVar("--fs-xs")) || 10.5) * vr)}px ${cssVar("--mono") || "monospace"}`;
          for(const [k0, k1] of hm._gaps){
            const ga = (x0 + (xn - x0) * k0 / Math.max(1, A.N - 1) - half) * hr, gb = (x0 + (xn - x0) * k1 / Math.max(1, A.N - 1) + half) * hr;
            ctx.fillRect(ga, 0, gb - ga, Hb);
            const txt = ["no saved GEX", "no GEX"].find(s => gb - ga > ctx.measureText(s).width + 16 * hr);
            if(txt){
              ctx.fillStyle = `rgba(${cssVar("--fg-rgb")},.6)`; ctx.fillText(txt, ga + 8 * hr, Hb - 10 * vr); ctx.fillStyle = ctx.createPattern(pc, "repeat"); }
          }
          // the runs held from the close: a label at their start, where the gap label goes (right of the chart library's mark in the corner)
          ctx.fillStyle = `rgba(${cssVar("--fg-rgb")},.6)`;
          for(const [k0, k1, mv] of hm._held){
            const ga = Math.max(44 * hr, (x0 + (xn - x0) * k0 / Math.max(1, A.N - 1) - half) * hr), gb = (x0 + (xn - x0) * k1 / Math.max(1, A.N - 1) + half) * hr;
            const fit = (mv ? ["options closed: the close's chain at the futures' price", "options closed", "closed"]
                            : ["held from the close: these options were not trading", "held from the close", "held"])
              .find(s => gb - ga > ctx.measureText(s).width + 16 * hr);
            if(fit) ctx.fillText(fit, ga + 8 * hr, Hb - 10 * vr);
          }
          ctx.restore();
        }
      }
      // session markers: a faint line at each 9:30 AM ET cash open, with the day on top
      const Hpx = sc.bitmapSize.height, fs = Math.round((parseFloat(cssVar("--fs-xs")) || 10.5) * vr);
      ctx.font = `600 ${fs}px ${cssVar("--mono") || "monospace"}`;
      ctx.fillStyle = ctx.strokeStyle = `rgba(${cssVar("--fg-rgb")},.28)`;
      ctx.lineWidth = Math.max(1, Math.round(vr)); ctx.setLineDash([3 * hr, 4 * hr]);
      // a day's label is drawn only where it clears the previous one and the GEX label on the right (phones, 2 days)
      const gx0 = lastX == null ? null : lastX + bar * 2;        // where the GEX label goes, when it is drawn (below)
      const gexX = gx0 != null && hm._profile && !this.cfg.weight && W / hr - gx0 - 6 >= 50 ? gx0 * hr : Infinity;
      let labEnd = -Infinity;
      for(const [t, lbl] of hm._opens || []){
        const x = ts.timeToCoordinate(t); if(x == null) continue;
        const X = Math.round(x * hr) + .5;
        ctx.beginPath(); ctx.moveTo(X, fs + 6 * vr); ctx.lineTo(X, Hpx); ctx.stroke();
        const txt = lbl + " open", x0 = X + 4 * hr, x1 = x0 + ctx.measureText(txt).width;
        if(x0 >= 0 && x0 >= labEnd + 8 * hr && x1 <= gexX - 8 * hr){ ctx.fillText(txt, x0, fs + 2 * vr); labEnd = x1; }
      }
      ctx.setLineDash([]);
      // the latest GEX profile and today's key levels, in the space right of the last candle
      const px0 = lastX == null ? null : lastX + bar * 2, pw = px0 == null ? 0 : W / hr - px0 - 6;
      if(hm._profile && !this.cfg.weight && pw >= 50){
        // a bar a strike (a tenth of a band to each side), or a bar a band where the snapshot has only those
        const P = hm._profile, [pf, po] = colMap(P, fac, off), bars = P.k ? P.k.map((k, i) => [k, P.g[i]]) : P.v.map((v, j) => [P.base + j * P.w, v]), side = P.w * pf * (P.k ? .1 : .4);
        const mx = Math.max(1e-9, ...bars.map(b => Math.abs(b[1]))), len = pw * .5, lab = Math.round(fs + 5 * vr);   // no bar behind the label on top
        ctx.globalAlpha = .9;
        bars.forEach(([at, v]) => {
          if(!v) return;
          const p = at * pf + po, ya = this.series.priceToCoordinate(p + side), yb = this.series.priceToCoordinate(p - side);
          if(ya == null || yb == null) return;
          const rgb = v > 0 ? pos : neg;
          ctx.fillStyle = `rgba(${rgb[0]},${rgb[1]},${rgb[2]},.75)`;
          const y = Math.round(ya * vr), h = Math.max(1, Math.round((yb - ya) * vr)), cut = Math.max(0, lab - y);
          if(h > cut) ctx.fillRect(Math.round(px0 * hr), y + cut, Math.max(1, Math.round(Math.abs(v) / mx * len * hr)), h - cut);
        });
        ctx.globalAlpha = 1;
        ctx.fillStyle = `rgba(${cssVar("--fg-rgb")},.45)`;
        const pt = new Date(P.t * 1000);       // the profile's own time: after a source outage it is not "now"
        ctx.fillText(`GEX ${pt.toLocaleDateString("en-US", {...ET, weekday: "short"})} ${hmFmt.hm12.format(pt)}`, Math.round(px0 * hr), fs + 2 * vr);
        const low = Hpx - fs * 1.5 * (hm._tags || []).filter(t => this.series.priceToCoordinate(t.p) * vr > Hpx).length;      // clear of the names of what lies below the picture
        if(this.cfg.showLv()) for(const m of tagLayout((hm._marks || []).map(m => { const at = (this.series.priceToCoordinate(m.p) ?? -1) * vr; return {...m, own: at, at: at > Hpx ? -1 : Math.min(at, low)}; }), fs * 1.15, low)){
          const Y = Math.round(m.own) + .5;
          ctx.globalAlpha = m.weak ? .7 : 1; ctx.strokeStyle = m.col; ctx.fillStyle = m.col; ctx.lineWidth = Math.max(1, Math.round((m.weak ? 1 : 1.5) * vr));
          ctx.beginPath(); ctx.moveTo(Math.round(px0 * hr), Y); ctx.lineTo(Math.round((px0 + pw * .54) * hr), Y); ctx.stroke();
          this.says.push({label: m.label, col: m.col, weak: m.weak, font: ctx.font, fs, x: Math.round((px0 + pw * .56) * hr), y: m.y + fs * .35});
        }
        ctx.globalAlpha = 1;
      }
      // zero gamma and the walls outside the prices in view, named at the edge they are beyond (26 Dec 2026: both ES walls off the chart, unsaid)
      if(this.cfg.showLv()){
        const far = (hm._tags || []).map(t => ({...t, y: this.series.priceToCoordinate(t.p)})).filter(t => t.y != null && (t.y < 0 || t.y * vr > Hpx));
        ctx.globalAlpha = 1; ctx.textAlign = "right";
        for(const up of [true, false]) far.filter(t => t.y < 0 === up).sort((a, b) => up ? b.p - a.p : a.p - b.p).forEach((t, i) => {
          ctx.fillStyle = t.col; ctx.fillText(`${up ? "↑" : "↓"} ${t.k} ${num(t.p, 0)}`, W - 6 * hr, up ? fs * (2.8 + 1.5 * i) : Hpx - 8 * vr - fs * 1.5 * i); });
        ctx.textAlign = "left";
      }
      // walls: one solid line per stretch where the wall held for at least 12 bars (an hour on 5m); shorter
      // stays and zero gamma (an estimate that moves every snapshot) only show as axis labels
      if(!this.cfg.showLv() || !hm._lv) return;
      const MIN_BARS = 12;
      ctx.lineWidth = Math.max(1, Math.round(vr)); ctx.globalAlpha = .75;
      for(const [k, col] of [["cw", cssVar("--pos")], ["pw", cssVar("--neg")]]){
        ctx.strokeStyle = col;
        // a run is one strike (its index value); its pieces sit at each column's own futures price (a tick apart at most)
        let run = null;
        const flush = () => {
          if(run && run.n >= MIN_BARS){
            ctx.beginPath(); let on = false;
            for(const [a, b, v] of run.seg){
              const y = this.series.priceToCoordinate(v);
              if(y == null) continue;
              const Y = Math.round(y * vr) + .5;
              if(on) ctx.lineTo(Math.round(a * hr), Y); else { ctx.moveTo(Math.round(a * hr), Y); on = true; }
              ctx.lineTo(Math.round(b * hr), Y);
            }
            if(on) ctx.stroke();
          }
          run = null; };
        hm._lv[k].forEach(([x0t, x1t, v, key], i, all) => {
          const x0 = xOf(x0t), x1 = i === all.length - 1 ? W / hr : xOf(x1t);
          if(v == null || x0 == null){ flush(); return; }
          if(run && run.key === key){ run.seg.push([x0, x1 ?? x0, v]); run.n++; } else { flush(); run = {key, seg: [[x0, x1 ?? x0, v]], n: 1}; }
        });
        flush();
      }
      ctx.globalAlpha = 1;
    });
  }
}
window.__chartMark = chartSetMark; chartSetMark();     // set once lcVar exists (the theme is set earlier, in shell.js)
function hmColors(){
  const g = chartSet.grid, gl = a => ({visible: true, color: `rgba(${cssVar("--fg-rgb")},${a})`});
  return {layout: {background: {type: "solid", color: chBg()}, textColor: lcVar("--ink3"), fontFamily: cssVar("--mono"), fontSize: parseFloat(cssVar("--fs-xs")) || 10.5},
    grid: {vertLines: g === "lines" ? gl(.05) : {visible: false}, horzLines: g === "off" ? {visible: false} : gl(g === "lines" ? .06 : .035)},
    rightPriceScale: {borderColor: `rgba(${cssVar("--fg-rgb")},.1)`}, timeScale: {borderColor: `rgba(${cssVar("--fg-rgb")},.1)`, timeVisible: true, secondsVisible: false},
    crosshair: {mode: 0, vertLine: {color: `rgba(${cssVar("--fg-rgb")},.3)`}, horzLine: {color: `rgba(${cssVar("--fg-rgb")},.3)`}}};
}
// the derived fields of the heatmap data (bar times, smoothed columns, gaps, sessions, today's marks): computed once,
// read by every chart that draws it
// before each draw. est: the estimated candles that will follow the free ones, so each snapshot is painted behind the candle of its own time
// (until 28 Dec 2026 the ground ended at the last free candle, 10 minutes ago, with all newer snapshots averaged into it)
function hmPrep(hm, est = []){
  hm._times = hm.candles.map(c => c[0]);
  const was = hm._bars || []; hm._bars = est.length ? [...hm._times.filter(t => t < est[0][0]), ...est.map(c => c[0])] : hm._times;
  const tf = hm.tf || hmTf;                               // the data's own timeframe (the Cockpit draws 1m)
  hm._near = tf === "1m" ? 3 : tf === "5m" ? 2 : 1;        // bars to each side a column is averaged with
  // only when the snapshots or the bars are new: at every redraw it was a quarter of the Cockpit's 27 ms, and each held the moving candle up (28 Dec 2026)
  if(!hm._cols || hm._colsOf !== hm.columns || was.length !== hm._bars.length || !was.every((t, i) => t === hm._bars[i])){
    hm._cols = hmSmooth(hmPerBar(hm.columns, hm._bars), hm._near); hm._colsOf = hm.columns;
    hm._gaps = hmGaps(hm._bars, hm._cols);
    hm._held = hmHeld(hm._bars, hm._cols);
    hm._atlasKey = null;                                   // the heat image is rebuilt from these columns on the next draw
  }
  const ses = hmSessions(hm._times);
  hm._opens = ses.opens; hm._starts = ses.starts; hm._days = ses.days;
  hm._profile = [...hm.columns].reverse().find(c => !c.rel) || null;
  // today's key levels from the latest calculation: the first expiry's C / P / Ab (index + ETF, as the indicator ranks them) and its flip
  const wk = data && data.workers.find(x => x.market === market && x.result), nr = wk && ((wk.result.summary.extras || {}).nearest || {});
  const rk = nr && (nr.ranked || nr.ranked_etf);
  const fut = p => futPx(p, hm.factor, hm.offset), thin = rk ? thinLevels(wk.result.summary) : {};
  const side = (l, c, col) => (l || []).map((x, i) => ({p: fut(x.price), label: c + (i + 1), col: cssVar(col), weak: i > 1})).filter(m => !m.weak || !thin[m.label]);
  hm._marks = !rk ? [] : [
    ...side(rk.call, "C", "--pos"), ...side(rk.put, "P", "--neg"),
    ...(rk.abs || []).slice(0, 1).map(x => ({p: fut(x.price), label: "Ab1", col: cssVar("--ag")})),
    ...(nr.zero_gamma && nr.zero_gamma.price != null ? [{p: fut(nr.zero_gamma.price), label: flipName(Date.now(), nr) === "Flip" ? "Flip" : "0D flip", col: cssVar("--zg")}] : [])];
  // merge marks at the same price into one label (C1 · Ab1), the strongest first
  hm._marks = hm._marks.sort((a, b) => !!a.weak - !!b.weak).reduce((a, m) => { const o = a.find(x => Math.abs(x.p - m.p) < 0.5); if(o) o.label += " · " + m.label; else a.push({...m}); return a; }, []);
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
// where labels stand so that none touches the next, each as near to its own place as it can. at: those places from the top down; h: their height, or a list
// with each one's; lo, hi: the first and the last there is. Labels that would touch share the room about them evenly
function tagPlaces(at, h, lo, hi){
  const tall = i => Array.isArray(h) ? h[i] : h, by = []; at.forEach((_, i) => by.push(i ? by[i - 1] + (tall(i - 1) + tall(i)) / 2 : 0));
  const pools = [], end = hi - (by.at(-1) || 0);
  at.forEach((y, i) => { let p = [y - by[i], 1]; while(pools.length && pools.at(-1)[0] / pools.at(-1)[1] > p[0] / p[1]){ const q = pools.pop(); p = [p[0] + q[0], p[1] + q[1]]; } pools.push(p); });
  return pools.flatMap(([sum, n]) => Array(n).fill(sum / n)).map((z, i) => Math.max(lo, Math.min(end, z)) + by[i]);
}
// the labels of an axis H px high, each with its place y: the pinned one (the live price) at its own height, the others above and below it. under: how much
// lower the pinned one reaches, for the clock under the price. Those that find no room are left out, the weak ones first and the farthest first
function tagLayout(tags, h, H){
  const on = tags.filter(q => q.at >= 0 && q.at <= H).sort((a, b) => a.at - b.at), pin = on.find(q => q.pin), under = pin && pin.under || 0, P = pin ? Math.max(h / 2, Math.min(H - h / 2 - under, pin.at)) : null;
  const put = (list, lo, hi) => { const room = Math.max(0, Math.floor((hi - lo) / h + 1e-9) + 1), far = q => P == null ? 0 : Math.abs(q.at - P);
    const kept = new Set([...list].sort((a, b) => !!a.weak - !!b.weak || far(a) - far(b)).slice(0, room)), l = list.filter(q => kept.has(q)), y = tagPlaces(l.map(q => q.at), h, lo, hi); return l.map((q, i) => ({...q, y: y[i]})); };
  if(!pin) return put(on, h / 2, H - h / 2);
  return [...put(on.filter(q => q !== pin && q.at < pin.at), h / 2, P - h), {...pin, y: P}, ...put(on.filter(q => q !== pin && q.at >= pin.at), P + h + under, H - h / 2)];
}
// names and prices at the chart's right edge. The library's own labels make way from the middle of the axis outward: with a few levels about it the live
// price stood 24 px off its line (28 Dec 2026). Here it stands on its line (`line`: that one's colour) and the others make way, each with a short line from its own place. The time
// left in the candle stands under the price in the same label, as on TradingView (owner, 28 Dec 2026)
class AxisTags {
  constructor(tags){ const view = draw => ({zOrder: () => "top", renderer: () => ({draw})}); this.tags = tags; this._pane = [view(x => this.draw(x, true))]; this._axis = [view(x => this.draw(x, false))]; }
  attached(p){ this.chart = p.chart; this.series = p.series; this.requestUpdate = p.requestUpdate; }
  detached(){ this.series = null; }
  updateAllViews(){}
  paneViews(){ return this._pane; }
  priceAxisPaneViews(){ return this._axis; }
  layout(H){ const h = Math.round(this.chart.options().layout.fontSize * 1.5); return tagLayout(this.tags().map(q => ({...q, at: this.series.priceToCoordinate(q.on ?? q.p), under: q.left ? Math.round(h * .85) : 0})).filter(q => q.at != null), h, H).map(q => ({...q, h})); }
  draw(target, names){
    if(this.series) target.useMediaCoordinateSpace(({context: cx, mediaSize: {width: W, height: H}}) => {
      const {fontSize, fontFamily} = this.chart.options().layout, bg = chBg(); cx.save(); cx.font = `${fontSize}px ${fontFamily}`; cx.textBaseline = "middle"; cx.lineWidth = 1;
      for(const q of this.layout(H)){
        if(names && q.line){ const y = Math.round(q.at) + .5; cx.strokeStyle = q.line; cx.setLineDash([1, 1]); cx.beginPath(); cx.moveTo(0, y); cx.lineTo(W, y); cx.stroke(); cx.setLineDash([]); }
        const w = names ? q.name ? Math.ceil(cx.measureText(q.name).width) + 10 : 0 : W, x = W - w; if(!w) continue;
        if(names && Math.abs(q.y - q.at) > 1.5){ cx.strokeStyle = q.css; cx.beginPath(); cx.moveTo(x - 12, q.at); cx.lineTo(x, q.y); cx.stroke(); }
        const [r, g, b] = rgbOf(q.css); cx.fillStyle = q.weak ? bg : q.css; cx.fillRect(x, Math.round(q.y - q.h / 2), w, q.h + (names ? 0 : q.under));
        if(q.ink){ cx.globalAlpha = .4; cx.strokeStyle = q.ink; cx.strokeRect(x + .5, Math.round(q.y - q.h / 2) + .5, w - 1, q.h + q.under - 1); cx.globalAlpha = 1; }      // cream on a white axis needs an edge
        cx.font = `${q.ink ? "600 " : ""}${fontSize}px ${fontFamily}`;
        cx.fillStyle = q.ink || (q.weak ? q.css : .2 * r + .69 * g + .11 * b > 160 ? "#000" : "#fff"); cx.textAlign = names ? "center" : "left"; cx.fillText(names ? q.name : num(q.p, 2), names ? x + w / 2 : 10, q.y + .5);
        if(!names && q.left){ cx.globalAlpha = .85; cx.fillText(q.left, 10, q.y + (q.h + q.under) / 2); cx.globalAlpha = 1; }
      }
      cx.restore();
    });
  }
}
// The By weight view, as the TradingView indicator draws it (owner, 28 Dec 2026). A level is as heavy as its share of the modeled gamma: a pixel of line for
// every 6.5%, a larger price from 10% and from 25%. Its line runs from when a level came to stand at that price to the last candle, and beside the candles
// one column names every level once, the highest first: price, name, share and a bar of it. A level outside the picture stands at its edge with an arrow.
// A row: {p, says: [its names in words, in short], css, tone (the bar's), share (percent; null: it has none of its own), dash, since (ms; null: before the
// first candle; undefined: not known yet, so no line), line: false (it has none, or one already)}
const wtLine = share => share == null ? 1 : Math.max(1, Math.min(8, Math.round(share / 6.5))), wtSize = share => share >= 25 ? 2 : share >= 10 ? 1 : 0, wtPct = share => share < .5 ? "<1%" : Math.round(share) + "%";
const WT_TYPE = [1, 1.15, 1.5], WT_TALL = [1.5, 1.7, 2.1];      // the size of a row's price and the row's height, each in the chart's own type size
// the column's width beside a plot so many pixels wide, in steps, so that another name never moves the candles: whole, without the bars, or short names alone
const wtRoom = (plot, fs) => Math.round(fs * (plot >= 58 * fs ? 24 : plot >= 40 * fs ? 18 : 13));
// the rows of a column H px high, each with its place y. rows: the highest price first, `at` where its price is, outside the picture too. Of more than four
// beyond an edge three keep a row, the heavy ones first and then the nearest, and one line names the others (fold): with seven rows of them ES's column had
// pushed the levels in the picture off their own height. Those that find no room go: the lightest outside the picture first, then the lightest in it
function wtPlaces(rows, H, fs){
  let all = rows.map(q => ({...q, h: fs * WT_TALL[wtSize(q.share)], out: q.at < 0 ? 1 : q.at > H ? -1 : 0})); const worth = q => (q.out ? 0 : 1e3) + (q.share ?? 8), gone = new Set();
  for(const side of [1, -1]){
    const far = all.filter(q => q.out === side).sort((a, b) => side * (a.p - b.p)); if(far.length < 5) continue;
    const kept = new Set([...far].sort((a, b) => wtSize(b.share) - wtSize(a.share) || far.indexOf(a) - far.indexOf(b)).slice(0, 3)), fold = far.filter(q => !kept.has(q)), line = {fold, p: fold.at(-1).p, out: side, at: side > 0 ? -1 : H + 1, h: fs * 1.5, share: null};
    all = all.filter(q => !fold.includes(q)); side > 0 ? all.unshift(line) : all.push(line);
  }
  let need = all.reduce((a, q) => a + q.h, 0);
  for(const q of [...all].sort((a, b) => worth(a) - worth(b))){ if(need <= H) break; gone.add(q); need -= q.h; }
  const on = all.filter(q => !gone.has(q)); if(!on.length) return [];
  const y = tagPlaces(on.map(q => Math.max(0, Math.min(H, q.at))), on.map(q => q.h), on[0].h / 2, H - on.at(-1).h / 2); return on.map((q, i) => ({...q, y: y[i]}));
}
class WeightRows {
  // rows(): the levels; edge(t): where the candle of time t begins in the picture, or the last one ends; until(): the replay's time (s), or null; room: the column's width
  constructor(rows, edge, until, room = wtRoom){ const view = (z, draw) => ({zOrder: () => z, renderer: () => ({draw})}); Object.assign(this, {levels: rows, edge, until, room}); this._views = [view("bottom", x => this.draw(x, this.lines)), view("top", x => this.draw(x, this.words))]; }
  attached(p){ this.chart = p.chart; this.series = p.series; this.requestUpdate = p.requestUpdate; }
  detached(){ this.series = null; }
  updateAllViews(){}
  paneViews(){ return this._views; }
  // x0: where the column begins, x1: where the lines end. On a past time the column follows the curtain while there is room for it
  layout(W, H){
    const fs = this.chart.options().layout.fontSize, t = this.until(), end = this.edge(t ?? Infinity), room = this.room(W, fs), x0 = t != null && end != null ? Math.max(0, Math.min(W - room, end + 26)) : W - room;
    return {fs, room, x0, x1: Math.min((end ?? W) + 4, x0 - 20), rows: wtPlaces(this.levels().map(q => ({...q, at: this.series.priceToCoordinate(q.p)})).filter(q => q.at != null).sort((a, b) => b.p - a.p), H, fs)};
  }
  draw(target, paint){ if(this.series) target.useMediaCoordinateSpace(({context: cx, mediaSize: {width: W, height: H}}) => { cx.save(); paint.call(this, cx, this.layout(W, H), W); cx.restore(); }); }
  from(q, x1){ return q.line === false || q.out || q.since === undefined ? null : Math.min(x1 - 14, q.since == null ? -4 : Math.max(-4, this.edge(q.since / 1000) ?? -4)); }      // a level that has just come still shows how heavy it is
  lines(cx, {rows, x1}){
    for(const q of rows){
      const x = this.from(q, x1), w = wtLine(q.share), y = Math.round(q.at) + (w % 2 ? .5 : 0); if(x == null) continue;
      cx.strokeStyle = q.css; cx.globalAlpha = q.share >= 10 ? .8 : .62; cx.lineWidth = w; cx.setLineDash(q.dash ? [6, 5] : []); cx.beginPath(); cx.moveTo(x, y); cx.lineTo(x1, y); cx.stroke();
    }
  }
  words(cx, {rows, fs, room, x0, x1}){
    const type = this.chart.options().layout.fontFamily, font = i => { cx.font = `${i ? 600 : 400} ${fs * WT_TYPE[i]}px ${type}`; }, bg = chBg(), ink = lcVar("--ink"), ink3 = lcVar("--ink3"), bars = room >= 24 * fs - 1, shares = room >= 18 * fs - 1;
    const price = q => (q.out ? (q.out > 0 ? "\u2191 " : "\u2193 ") : "") + num(q.p, 0), xp = x0 + Math.max(0, ...rows.map(q => (font(wtSize(q.share)), cx.measureText(price(q)).width))), xb = x0 + room - 4 - 5 * fs, xs = bars ? xb - .6 * fs : x0 + room - 6, xn = xp + .8 * fs, last = shares ? xs - 2.8 * fs : x0 + room - 4;
    cx.textBaseline = "middle";
    for(const q of rows){
      const y = q.y + .5, size = wtSize(q.share); cx.globalAlpha = 1; cx.fillStyle = bg; cx.fillRect(x0 - 4, q.y - q.h / 2, room + 4, q.h);      // over the price's dotted line, and over candles moved under it
      if(q.fold){ const to = q.out > 0 ? "\u2191 " : "\u2193 "; font(0); cx.textAlign = "left"; cx.fillStyle = ink3; cx.fillText(wtFit([to + q.fold.map(f => `${f.says.at(-1)} ${num(f.p, 0)}`).join(" \u00b7 "), `${to}${q.fold.length} more, to ${num(q.p, 0)}`], s => cx.measureText(s).width, room - 4), x0, y); continue; }
      if(!q.out){ cx.strokeStyle = q.css; cx.globalAlpha = .5; cx.lineWidth = 1; cx.beginPath(); cx.moveTo(x1, Math.round(q.at) + .5); cx.lineTo(x0 - 9, Math.round(q.y) + .5); cx.lineTo(x0 - 4, Math.round(q.y) + .5); cx.stroke(); cx.globalAlpha = 1; }
      font(size); cx.textAlign = "right"; cx.fillStyle = q.css; cx.fillText(price(q), xp, y);
      font(Math.min(size, 1)); cx.textAlign = "left"; cx.fillStyle = size ? ink : lcVar("--ink2"); cx.fillText(wtFit(q.says, s => cx.measureText(s).width, last - xn), xn, y);
      if(q.share == null) continue;
      if(shares){ font(Math.min(size, 1)); cx.textAlign = "right"; cx.fillStyle = size ? ink : ink3; cx.fillText(wtPct(q.share), xs, y); }
      if(bars){ const h = Math.round(fs * [.5, .62, .8][size]); cx.globalAlpha = size ? 1 : .8; cx.fillStyle = q.tone; cx.fillRect(xb, Math.round(q.y - h / 2), Math.max(2, Math.round(Math.min(1, q.share / 50) * 5 * fs)), h); cx.globalAlpha = 1; }      // the whole width: half of all the gamma
    }
  }
  // the level under the pointer: its row in the column, or its line
  at(p){ const {width: W, height: H} = this.chart.paneSize(), {rows, x0, x1} = this.layout(W, H); return p.x >= x0 - 6 ? rows.find(q => Math.abs(p.y - q.y) <= q.h / 2) : rows.find(q => { const x = this.from(q, x1); return x != null && p.x >= x && p.x <= x1 && Math.abs(p.y - q.at) <= 5; }); }
}
// the longest way to say it that fits, or as much of the shortest as does
function wtFit(says, wide, room){ const s = says.find(s => wide(s) <= room); if(s != null) return s; let t = says.at(-1); while(t.length > 1 && wide(t + "\u2026") > room) t = t.slice(0, -1); return t.replace(/[ ,]+$/, "") + "\u2026"; }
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
  let hmChart = null, hmCandles = null, hmTags = null, hmLast = null, hmVwNow = null, hmPrim = null, hmMarket = null, hmVw = null, hmWait = null, hmWords = null;
  let hmOf = null, hmDrawn = null, hmDrawnT = [], hmUser = false;      // the data on the chart and its key, its bars' times, and whether the reader zoomed or moved it
  let hmSpanAt = null, hmAgain = 0, hmRaf = 0, hmRoom = 0;      // the chart's own view {from, n} in bars, how often it was set again since the last draw, and the timer below
  const hmMine = () => { const t0 = hmChart.timeScale().getVisibleLogicalRange();
    addEventListener("pointerup", () => setTimeout(() => { const t1 = hmChart.timeScale().getVisibleLogicalRange();
      if(t0 && t1 && (Math.abs(t1.from - t0.from) > .5 || Math.abs(t1.to - t0.to) > .5) || !hmCandles.priceScale().options().autoScale) hmUser = true; }, 0), {once: true}); };
  let hmReset = true;          // next draw starts at the latest candles with auto-scaled prices (open, market or timeframe change)
  // the plot's real width (the chart minus its price axis); the old 300 px floor overstated a phone's plot, and the
  // profile then took nearly half of it (final audit 2026-11-21: "2 days" squeezed on a 375 px phone)
  const hmPlotW = () => (hmChart && hmChart.timeScale().width()) || Math.max(100, el.clientWidth - 80);
  const hmGexW = () => { const p = hmPlotW(); return cfg.weight ? wtRoom(p, hmChart.options().layout.fontSize) + 26 : Math.min(190, Math.round(p * (p < 400 ? 0.28 : 0.38))); };
  // where the candle that holds time t (s) begins, in pixels; past them all, where the last one ends
  const hmEdge = t => { const T = hmDrawnT, step = (parseInt((cfg.data() || {}).tf, 10) || 1) * 60; let lo = 0, hi = T.length; while(lo < hi){ const m = lo + hi >> 1; T[m] + step <= t ? lo = m + 1 : hi = m; }
    const x = T.length ? hmChart.timeScale().logicalToCoordinate(Math.min(lo, T.length - 1)) : null; return x == null ? null : x + (hmChart.timeScale().options().barSpacing || 6) / 2 * (lo < T.length ? -1 : 1); };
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
    for(const c of more){ if(c !== run) hmCandles.update(estBar(c)); if(hm._est == null){ hm._est = c[0]; hm._first = true; } hm._own = (hm._own || new Map()).set(c[0], c[5]); if(c[0] > hmDrawnT[hmDrawnT.length - 1]) hmDrawnT.push(c[0]); }
    if(run[0] !== from){ hm._more = true; hmAt = [run[0], run[1], run[1], run[1], run[1], ...run.slice(5)]; hmCandles.update(estBar(hmAt)); }      // a new candle is on the chart at once, at its open: what stands beside the last one finds its place by it
    hmLast = run; hm._end = run[0];
    glideTo(run);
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
      if(cfg.weight) hmCandles.attachPrimitive(hmWords = new WeightRows(weights, hmEdge, () => cfg.until()));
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
    hmLast = est.at(-1) || real.at(-1) || null; hm._end = times[times.length - 1]; hmOf = hm; hmDrawn = hm._key; hmDrawnT = times;
    hmVw.applyOptions({color: chVw(), visible: cfg.showVw()});
    const vw = hmVwapOf(hm); hmVw.setData(vw); hmVwNow = vw.at(-1) || null;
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
    const hm = cfg.data(), until = cfg.until && cfg.until(), lv = hmWords && hm && p && p.point && hmWords.at(p.point);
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
    const step = (parseInt(hm.tf, 10) || 1) * 60, heard = (hm.own || []).filter(t => t >= p.time && t < p.time + step).length, est = hm._est != null && p.time >= hm._est ? `<br><span class="c-ink3">${hm._own && hm._own.get(p.time) ? `a live candle, a tick or two from the official one that takes its place in about 10 minutes${(livePx[market] || {}).credit ? `. ${livePx[market].credit}` : ""}` : "an estimated candle: the free ones have not come this far yet"}</span>`
      : heard ? `<br><span class="c-ink3">${heard < step / 60 ? "in part " : ""}from the live feed, a tick or two from the official candle: the free ones leave minutes out here${(livePx[market] || {}).credit ? `. ${livePx[market].credit}` : ""}</span>` : "";
    tip.innerHTML = `<b>${num(price, 2)}</b> · snapshot ${esc(when)} ET${from}${held}${est}<br>${v == null ? "outside the saved range" : col.rel ? `relative gamma ${signed(v, 0)} (older snapshot)` : `net GEX${where} <b class="${v >= 0 ? "c-pos" : "c-neg"}">${money(v * 1e6)}</b> per 1%${col.k ? "" : ` in this ${num(col.w, 0)}-point row`}${than}`}`
      + (cfg.weight ? "" : `<br><span class="c-ink3">ZG ${num(colFut(col, "zg", hm.factor, hm.offset), 0)} · CW ${num(colFut(col, "cw", hm.factor, hm.offset), 0)} · PW ${num(colFut(col, "pw", hm.factor, hm.offset), 0)}</span>`);
    hmTipAt(p.point);
  }
  return {draw, grow, clock, mine: () => { hmUser = true; }, update: () => hmPrim && hmPrim.requestUpdate && hmPrim.requestUpdate(), reset: () => { hmReset = true; },
    // another market's (or timeframe's) data is on its way: its chart must not stand beside the new one's numbers
    hold: () => { hmReset = true; hmMarket = null; el.classList.add("hm-wait"); if(msg.hidden){ msg.innerHTML = `<span class="skeleton sk-line">Loading the chart</span>`; msg.hidden = false; } },
    under: p => { hmCandles.attachPrimitive(p); for(const q of [hmTags, hmWords]) if(q){ hmCandles.detachPrimitive(q); hmCandles.attachPrimitive(q); } },      // drawn beneath the labels
    tags, layout: () => hmTags.layout(hmChart.paneSize().height), words: () => { const {width, height} = hmChart.paneSize(); return hmWords.layout(width, height); },
    get key(){ return hmMarket; }, get chart(){ return hmChart; }, get series(){ return hmCandles; }, get vwSeries(){ return hmVw; },
    vwap: on => { if(hmVw) hmVw.applyOptions({visible: on}); }};
}
const HMC = heatChart($("hmChart"), $("hmTip"), $("hmMsg"), {data: () => hm, span: () => hmSpan, showLv: () => hmShowLv, showVw: () => hmShowVw, redraw: () => renderHeatmap(),
  est: h => h._key === market + hmTf ? estBars(h) : [], now: (px, end) => ckTagPx(px, end)});
function renderHeatmap(){
  $("hmSpan").innerHTML = [["today", "Today"], ["2d", "2 days"], ["all", "All"]].map(([k, t]) => `<button role="tab" aria-selected="${hmSpan === k}" data-k="${k}">${t}</button>`).join("");
  [...$("hmSpan").children].forEach(b => b.onclick = () => { hmSpan = b.dataset.k; store.set("gex.hmspan2", hmSpan); HMC.reset(); renderHeatmap(); });
  $("hmTf").innerHTML = [["1m", "1m"], ["5m", "5m"], ["15m", "15m"]].map(([k, t]) => `<button role="tab" aria-selected="${hmTf === k}" data-k="${k}">${t}</button>`).join("");
  [...$("hmTf").children].forEach(b => b.onclick = () => { hmTf = b.dataset.k; store.set("gex.hmtf", hmTf); HMC.reset(); loadHeatmap(); });
  $("hmOpacity").value = hmOpacity; $("hmLevels").checked = hmShowLv; $("hmVwap").checked = hmShowVw;
  if(!hm || hm._key !== market + hmTf || !window.LightweightCharts) return;       // not the data asked for: it is loading
  if(!hm.candles.length && !hm.columns.length){ $("hmMsg").textContent = "No candles or GEX history yet. They appear after the next refresh."; $("hmMsg").hidden = false; return; }
  $("hmMsg").hidden = true;
  const live = estBars(hm); hmPrep(hm, live);
  HMC.draw();
  const rel = hm.columns.filter(c => c.rel).length;
  $("hmSub").textContent = `${market} futures · ${hmAsOf(hm, hmTf, true, liveTail(live))}`;
  $("hmNote").textContent = rel ? `${rel} older snapshot${rel === 1 ? "" : "s"} shown at relative strength` : "";
  const P = hm._profile, most = P ? Math.max(...(P.g || P.v).map(Math.abs)) : 0;
  $("hmScale").innerHTML = `<i class="hm-ramp"></i>strongest color: the price with the most gamma at that moment${most ? ` (latest: ${money(most * 1e6).slice(1)} per 1% move)` : ""}`;
  HMC.update();
}
// both charts take the theme's colours: the Cockpit's was left in the old theme until its next refresh, and its opaque
// replay curtain (the new theme's background) then stood out as a block
window.__hmTheme = () => { if(HMC.chart) renderHeatmap(); if(data && $("cockpitView") && !$("cockpitView").hidden) renderCockpit(); };
window.__hmOpen = () => { HMC.grow(); HMC.reset(); if(data) loadHeatmap(); };      // the chart from before at the price of now, until its new data is here
$("hmOpacity").addEventListener("input", e => { hmOpacity = Number(e.target.value); store.set("gex.hmop", String(hmOpacity)); HMC.update(); });
$("hmVwap").addEventListener("change", e => { hmShowVw = e.target.checked; store.set("gex.hmvw", hmShowVw ? "1" : "0"); HMC.vwap(hmShowVw); });
$("hmLevels").addEventListener("change", e => { hmShowLv = e.target.checked; store.set("gex.hmlv", hmShowLv ? "1" : "0"); renderHeatmap(); });
