// The Cockpit's timeline and the day's replay: the ribbon with its events, the levels of a past minute, the curtain over the chart.

const CK_FRESH_S = 180;                             // a candle that closed over 3 minutes before a snapshot is too old to plot against it
                                                    // (candles come about 10 minutes late: the point waits for its own)
// σ to zero gamma at each saved snapshot: (close of the last candle that had closed by the snapshot − that snapshot's ZG in
// futures) ÷ today's σ. candles [[open time s, o, h, l, c]], tfS their length; columns [{t, zg (index)}], only from..to
// zero gamma at every saved calculation (hm.zg, [time s, futures price]) where the answer's columns are only some of them
const ckZg = hm => hm.zg ? hm.zg.map(x => ({t: x[0], zg: x[1], f: 1, o: 0})) : hm.columns;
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
// the readings at which price had changed its side of zero gamma. One exactly on it has no side: a touch is no crossing. At the cash close (unix s)
// the levels become the next session's: there zero gamma moves, not price
const ckCrossings = (line, close) => { let side = 0, was = null; return line.filter(([t, v]) => { if(was < close && t >= close) side = 0; was = t; const s = Math.sign(v), hit = s && side && s !== side; if(s) side = s; return hit; }); };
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
  return {...hm, candles: hm.candles.filter(c => c[0] + tfS <= t), last: null, columns: hm.columns.filter(c => c.t <= t), zg: hm.zg && hm.zg.filter(x => x[0] <= t),
    _key: hm._key, _cols: null, _times: null, _starts: null, _days: null, _atlas: null, _atlasKey: null, _replay: t, missing: (hm.missing || []).filter(x => x[1] <= t)};
}
// the levels a past moment can show: only zero gamma and the walls are saved with each snapshot (in futures)
function ckSavedLevels(col, factor, offset){
  return col ? {ZG: colFut(col, "zg", factor, offset), CW: colFut(col, "cw", factor, offset), PW: colFut(col, "pw", factor, offset)} : {};
}
// the session ribbon: events, first touches and zero-gamma crossings from the session start to now; drag to replay
let ckReplay = null, ckMode = "", ckRpEnd = null;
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
const ckTlW = () => ($("ckRib") || {}).clientWidth || 1600;          // the timeline's width, px: an hour's name needs 56 of them beside the open's
function ckRibbon(from, to, now, events, touches, openIso, line, loading, day = {}){       // to: the cash close when it is ahead, so coming releases show
  if(loading) return `<div class="ck-tl" role="status"><span class="ck-tag">loading the 1-minute bars</span></div>`;
  if(from == null || !(to > from)) return `<div class="expl">Timeline unavailable: no session start in the loaded candles.</div>`;
  const X = t => ((t - from) / (to - from) * 100).toFixed(2) + "%", o = openIso ? Date.parse(openIso) / 1000 : null;
  const ev = events.filter(e => { const t = Date.parse(e.time) / 1000; return t >= from && t <= to; });
  // what price did at the levels: every visit of the day (watch.js), or on a copy without that the first touches since the open. [names, time, how it ended, price, visit]
  const at0 = Object.fromEntries(day.open || []), tc = day.tests ? day.tests.filter(v => v.at >= from && v.at <= to).map(v => [v.names.map(n => n === "flip" ? flipName(v.at * 1000) : n).join(" · "), v.at, {through: "break", turned: "bounce"}[v.ended], v.price, v])
    : Object.entries(touches).filter(() => o != null).map(([n, r]) => [n, o + r.minute * 60, r.out, at0[n]]);
  const fl = ckCrossings(line, day.close ? Date.parse(day.close) / 1000 : null);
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
      <div class="ck-hrs" aria-hidden="true">${hrs.filter((t, i) => i % every === 0 && (o == null || Math.abs(t - o) * ckTlW() > (to - from) * 56)).map(t => `<span style="left:${X(t)}">${esc(ckHr(t))}</span>`).join("")}${o != null && o > from && o < to ? `<span class="o" style="left:min(${X(o)},calc(100% - 3.6em))">${esc(tmET(o * 1000).replace(/^[A-Z][a-z]+ (\d+ )?/, ""))} open</span>` : ""}</div></div></div>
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
    // the slider lost the focus to a button or a mark of this timeline: drawn again now, it would be gone before its click arrived (29 Dec 2026).
    // The click draws the Cockpit itself
    rp.onblur = e => { if(!(e.relatedTarget && e.relatedTarget.closest(".ck-tl, .ck-rib-ctl"))) renderCockpit(); };
    // ← → step a minute (the slider's own step); Shift steps 15 minutes; End is live
    rp.onkeydown = e => { if(!e.shiftKey || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
      e.preventDefault(); rp.value = Math.max(+rp.min, Math.min(+rp.max, +rp.value + (e.key === "ArrowRight" ? 900 : -900))); rp.oninput(); full(); };
  }
  const lv = $("ckLive"); if(lv) lv.onclick = () => { drFree(); ckReplay = null; CKC.reset(); renderCockpit(); };   // back to the latest candles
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
// far the slider moved (or the picture, where that is held: ckHeld), while the slider is in use, a replay is on or just ends
let ckFrozen = "";                          // the size of the window those heights were measured in
function ckFreeze(on){
  // the browser's own scroll anchoring is off meanwhile: it moved the page after this correction (11 px at a time)
  // held: the page, the gauges and the block above the slider (ladder, chart, gauges)
  const v = $("cockpitView"), sc = v.closest("main"), held = [v, $("ckGau"), v.querySelector(".ck-main")].filter(Boolean);
  const here = `${innerWidth} ${innerHeight}`;
  if(ckFrozen && (!on || ckFrozen !== here)){ ckFrozen = ""; held.forEach(e => e.style.minHeight = ""); if(sc) sc.classList.remove("ck-noanchor"); }      // over, or another window: its own heights
  if(on && !ckFrozen){ ckFrozen = here; held.forEach(e => e.style.minHeight = e.offsetHeight + "px"); if(sc) sc.classList.add("ck-noanchor"); }
}
