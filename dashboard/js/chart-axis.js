// A chart's axes: New York time below, names and prices at the right edge (AxisTags), and the By weight column (WeightRows).

// New York time for the heatmap's axis and crosshair (the chart library would show UTC)
const hmFmt = {
  hm: new Intl.DateTimeFormat("en-US", {...ET, hour: "2-digit", minute: "2-digit", hourCycle: "h23"}),   // matching only ("09:30")
  hm12: new Intl.DateTimeFormat("en-US", {...ET, hour: "numeric", minute: "2-digit"}),                 // what the axis shows
  day: new Intl.DateTimeFormat("en-US", {...ET, month: "short", day: "numeric"}),                 // the axis' day marks (hmAxis: New York's midnights)
  full: new Intl.DateTimeFormat("en-US", {...ET, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}),
  wd: new Intl.DateTimeFormat("en-US", {...ET, weekday: "short", month: "short", day: "numeric"}),   // "Fri Dec 11 open", month-first
};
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
// where labels stand so that none touches the next, each as near to its own place as it can. at: those places from the top down; h: their height, or a list
// with each one's; lo, hi: the first and the last there is. Labels that would touch share the room about them evenly
function tagPlaces(at, h, lo, hi){
  const tall = i => Array.isArray(h) ? h[i] : h, by = []; at.forEach((_, i) => by.push(i ? by[i - 1] + (tall(i - 1) + tall(i)) / 2 : 0));
  const pools = [], end = hi - (by.at(-1) || 0);
  at.forEach((y, i) => { let p = [y - by[i], 1]; while(pools.length && pools.at(-1)[0] / pools.at(-1)[1] > p[0] / p[1]){ const q = pools.pop(); p = [p[0] + q[0], p[1] + q[1]]; } pools.push(p); });
  return pools.flatMap(([sum, n]) => Array(n).fill(sum / n)).map((z, i) => Math.max(lo, Math.min(end, z)) + by[i]);
}
// the labels of an axis H px high, each with its place y: the pinned one (the live price) at its own height, the others above and below it. under: how much
// lower the pinned one reaches, for the clock under the price. top: where the places begin. Those that find no room are left out, the weak ones first and the farthest first
function tagLayout(tags, h, H, top = 0){
  const on = tags.filter(q => q.at >= 0 && q.at <= H).sort((a, b) => a.at - b.at), pin = on.find(q => q.pin), under = pin && pin.under || 0, P = pin ? Math.max(h / 2, Math.min(H - h / 2 - under, pin.at)) : null;
  const put = (list, lo, hi) => { const room = Math.max(0, Math.floor((hi - lo) / h + 1e-9) + 1), far = q => P == null ? 0 : Math.abs(q.at - P);
    const kept = new Set([...list].sort((a, b) => !!a.weak - !!b.weak || far(a) - far(b)).slice(0, room)), l = list.filter(q => kept.has(q)), y = tagPlaces(l.map(q => q.at), h, lo, hi); return l.map((q, i) => ({...q, y: y[i]})); };
  if(!pin) return put(on, top + h / 2, H - h / 2);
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
  // rows(): the levels; edge(t): where the candle of time t begins in the picture, or the last one ends; until(): the replay's time (s), or null; room: the column's width; strip: how wide the orders waiting stand
  // left of it (order-book.js), and the lines run on through them
  constructor(rows, edge, until, room = wtRoom, strip = () => 0){ const view = (z, draw) => ({zOrder: () => z, renderer: () => ({draw})}); Object.assign(this, {levels: rows, edge, until, room, strip}); this._views = [view("bottom", x => this.draw(x, this.lines)), view("top", x => this.draw(x, this.words))]; }
  attached(p){ this.chart = p.chart; this.series = p.series; this.requestUpdate = p.requestUpdate; }
  detached(){ this.series = null; }
  updateAllViews(){}
  paneViews(){ return this._views; }
  // x0: where the column begins, end: where the last candle ends. On a past time the column follows the curtain while there is room for it
  place(W){
    const fs = this.chart.options().layout.fontSize, t = this.until(), end = this.edge(t ?? Infinity), room = this.room(W, fs);
    return {fs, room, end, x0: t != null && end != null ? Math.max(0, Math.min(W - room, end + 26)) : W - room};
  }
  // x1: where the lines end
  layout(W, H){
    const {fs, room, end, x0} = this.place(W);
    return {fs, room, x0, x1: Math.min((end ?? W) + 4 + this.strip(), x0 - 20), rows: wtPlaces(this.levels().map(q => ({...q, at: this.series.priceToCoordinate(q.p)})).filter(q => q.at != null).sort((a, b) => b.p - a.p), H, fs)};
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
