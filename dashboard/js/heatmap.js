// The Heatmap: futures candles over the gamma history. heatChart() is shared with the Cockpit's chart.
// Here: the page, and the gamma history as it is painted behind the candles (HeatPrimitive). The chart: chart.js, chart-axis.js.

// ---------- GEX heatmap: futures candles (Lightweight Charts) with the gamma history painted underneath
let hm = null;            // the heatmap data, shared by every chart that draws it (Heatmap, Cockpit)
let hmSpan = store.get("gex.hmspan2", "2d");        // visible range: today's session, two sessions (default), or everything loaded
let hmTf = store.get("gex.hmtf", "5m"), hmOpacity = Number(store.get("gex.hmop", "50")), hmShowLv = store.get("gex.hmlv", "1") === "1", hmShowVw = store.get("gex.hmvw", "1") === "1";
const hmUrl = () => STATIC ? `data/heatmap-${market}-${hmTf}.json` : `/api/heatmap?market=${encodeURIComponent(market)}&tf=${hmTf}`;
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
// the row of a snapshot that has a strike's gamma (at: its index price, to a quarter point). Halfway between two rows it is the upper one,
// or the even one in a snapshot saved until 29 Dec 2026, which has no "half" (gexsys/ladder.py row_of)
function hmRowAt(c, at){
  const x = (at - c.base) / c.w, low = Math.floor(x);
  if(Math.abs(x - low - .5) > .25 / c.w) return Math.round(x);
  return c.half === "up" || ((c.rel ? 0 : Math.round(c.base / c.w)) + low) % 2 ? low + 1 : low;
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
// where a day's label begins: right of its line at X, or left of it where the names or the GEX label (`clear`) begin too soon, as in the first half hour of a
// session; null where neither has room. w: its width, last: where the label before it ends
const openX = (X, w, gap, clear, last) => { const x = X + gap + w <= clear - 2 * gap ? X + gap : X - gap - w; return X < clear && x >= Math.max(0, last + 2 * gap) ? x : null; };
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
      const gx0 = lastX == null ? null : lastX + bar * 2;        // where the GEX label goes, when it is drawn (below)
      const gexX = this.column ? this.column(W / hr) * hr : gx0 != null && hm._profile && !this.cfg.weight && W / hr - gx0 - 6 >= 50 ? gx0 * hr : Infinity;
      let labEnd = -Infinity;
      for(const [t, lbl] of hm._opens || []){
        const x = ts.timeToCoordinate(t); if(x == null) continue;
        const X = Math.round(x * hr) + .5;
        ctx.beginPath(); ctx.moveTo(X, fs + 6 * vr); ctx.lineTo(X, Hpx); ctx.stroke();
        const txt = lbl + " open", w = ctx.measureText(txt).width, x0 = openX(X, w, 4 * hr, gexX, labEnd);
        if(x0 != null){ ctx.fillText(txt, x0, fs + 2 * vr); labEnd = x0 + w; }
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
        if(this.cfg.showLv()) for(const m of tagLayout((hm._marks || []).map(m => { const at = (this.series.priceToCoordinate(m.p) ?? -1) * vr; return {...m, own: at, at: at < 0 || at > Hpx ? -1 : Math.max(lab, Math.min(at, low))}; }), fs * 1.25, low, lab)){
          const Y = Math.round(m.own) + .5;
          ctx.globalAlpha = m.weak ? .7 : 1; ctx.strokeStyle = m.col; ctx.fillStyle = m.col; ctx.lineWidth = Math.max(1, Math.round((m.weak ? 1 : 1.5) * vr));
          if(Y >= lab){ ctx.beginPath(); ctx.moveTo(Math.round(px0 * hr), Y); ctx.lineTo(Math.round((px0 + pw * .54) * hr), Y); ctx.stroke(); }      // nor a line through it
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
window.__hmOpen = () => { HMC.grow(); HMC.reset(); if(!hm) renderHeatmap(); if(data) return loadHeatmap(); };      // the chart from before at the price of now, until its new data is here
$("hmOpacity").addEventListener("input", e => { hmOpacity = Number(e.target.value); store.set("gex.hmop", String(hmOpacity)); HMC.update(); });
$("hmVwap").addEventListener("change", e => { hmShowVw = e.target.checked; store.set("gex.hmvw", hmShowVw ? "1" : "0"); HMC.vwap(hmShowVw); });
$("hmLevels").addEventListener("change", e => { hmShowLv = e.target.checked; store.set("gex.hmlv", hmShowLv ? "1" : "0"); renderHeatmap(); });
