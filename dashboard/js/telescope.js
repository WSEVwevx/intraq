// Telescope, the third view of the Cockpit's chart place (owner, 28 Dec 2026: "another cockpit chart tab, just like director"). One picture with three lenses:
// the last minutes one by one, the hours before in fives, the day before that in fifteens. Every candle is as wide as the next, the price scale is one, and a
// level runs through all three as heavy as its share, so the detail and the day stand on one screen and nobody changes the candle size.

// ---------- Telescope: the lenses (nothing of the page in here: tests/test_telescope.py runs it in node)
// how many candles stand in w pixels, by lens: one-minute, five-minute, fifteen-minute
function teLens(w){ const n = Math.max(30, Math.floor(w / Math.max(5, Math.min(11, w / 130)))), one = Math.round(n * .36), five = Math.round(n * .3); return [one, five, n - one - five]; }
// minutes [start (s), open, high, low, close, volume, live: 0 an estimate] put together on the clock's own marks: [start, open, high, low, close, minutes in it, an estimate in it]
function teGroup(mins, size){
  const out = [], step = size * 60;
  for(const c of mins){
    const t = Math.floor(c[0] / step) * step, b = out[out.length - 1], est = c[6] === 0;
    if(b && b[0] === t){ b[2] = Math.max(b[2], c[2]); b[3] = Math.min(b[3], c[3]); b[4] = c[4]; b[6] = b[6] || est; } else out.push([t, c[1], c[2], c[3], c[4], size, est]);
  }
  return out;
}
// the candles of the picture, by lens. A seam stands on a whole step of the older lens, so no candle is cut in two; and the lenses count candles, not hours:
// after a weekend or the hour's break the last minutes are still the last ones that traded
function teCut(mins, [n1, n5, n15]){
  const up = (t, step) => Math.ceil(t / step) * step, all = mins.slice(-(n1 + 5 * n5 + 15 * n15 + 60)); if(!all.length) return [[], [], []];
  const s1 = all.length > n1 ? up(all[all.length - n1][0], 300) : -Infinity, old = teGroup(all.filter(c => c[0] < s1), 5), s5 = old.length > n5 ? up(old[old.length - n5][0], 900) : -Infinity;
  return [teGroup(all.filter(c => c[0] >= s1), 1), old.filter(c => c[0] >= s5), teGroup(all.filter(c => c[0] < s5), 15).slice(-(n15 + 3))];
}
// each candle's place: [left edge, candle], the oldest first. The seam before the one-minute lens stands still and that lens fills to the right, so between two
// five-minute marks only the running candle moves; the older ones follow leftwards from the seam, the last of them cut by the picture's edge
function tePlace([one, five, old], [n1, n5, n15], w){
  const slot = w / (n1 + n5 + n15), seam = w - n1 * slot, left = [...old, ...five];
  return {slot, seam, seam5: five.length ? seam - five.length * slot : null, at: [...left.map((c, i) => [seam - (left.length - i) * slot, c]), ...one.map((c, i) => [seam + i * slot, c])].filter(([x]) => x > -slot)};
}
// where time t (s) stands: inside its candle by how much of it was over, at the end of the last one for a time past it; null before the first
function teX({at, slot}, t){
  let lo = 0, hi = at.length; while(lo < hi){ const m = lo + hi >> 1; at[m][1][0] <= t ? lo = m + 1 : hi = m; } if(!lo) return null;
  const [x, c] = at[lo - 1]; return x + Math.min(1, (t - c[0]) / (c[5] * 60)) * slot;
}
// the prices the picture spans: all its candles, and of the levels the two nearest each side that lie within 1.1 expected moves. The last span stays while all of
// it still fits and it is not a third too wide, so a new high moves the whole picture once, not at every tick
function teSpan(candles, levels, px, em, was){
  let lo = Math.min(px, ...candles.map(c => c[3])), hi = Math.max(px, ...candles.map(c => c[2]));
  const near = [...levels.filter(p => p > px).sort((a, b) => a - b).slice(0, 2), ...levels.filter(p => p <= px).sort((a, b) => b - a).slice(0, 2)];
  for(const p of near) if(Math.abs(p - px) <= em * 1.1){ lo = Math.min(lo, p); hi = Math.max(hi, p); }
  const pad = Math.max((hi - lo) * .05, px * 1e-4); if(was && was[0] <= lo - pad * .4 && was[1] >= hi + pad * .4 && was[1] - was[0] <= (hi - lo) * 1.35) return was;
  return [lo - pad, hi + pad];
}
// the times under the picture, [x, start of that candle (s)]: first those that must stand (the futures' reopening, the cash open), then of each lens its own round
// steps, where the words find room. mins(t): the minute of New York's day; wide(t): the width of its words
function teMarks({at, slot}, mins, must, wide){
  const steps = {1: [5, 10, 15, 30], 5: [30, 60, 120, 180], 15: [60, 120, 180, 360]}, out = [];
  const put = (x, t, firm) => { const w = wide(t), edge = w / 2 + 2, m = firm ? Math.max(x, edge) : x; if(x >= 0 && m >= edge && out.every(q => Math.abs(q[0] - m) >= (q[2] + w) / 2 + 8)) out.push([m, t, w]); };
  for(const [x, c] of at) if(must.has(c[0])) put(x, c[0], true);
  for(const [x, c] of at) if(mins(c[0]) % (steps[c[5]].find(s => s / c[5] * slot >= 58) || 720) === 0) put(x, c[0]);
  return out;
}

// ---------- Telescope: the picture
let teNow = null, teSpanWas = null, teAt = null, teTo = null, teLive = false, teRaf = 0, teThen = 0, tePt = null, teLeftWas = "";      // teNow: the picture's parts; teAt, teTo: the running candle as drawn and as it is; teLive: it is a live one; tePt: the pointer
const teOn = () => page === "cockpit" && ckScreen === "telescope", teHot = () => $("tePic").getContext("2d");
// the level lines, the column of names and the price's tag are the price chart's own painters (chart-axis.js), standing on this picture instead of its library
const teChart = {options: () => ({layout: {fontSize: teNow.fs, fontFamily: teNow.font}}), paneSize: () => ({width: teNow.W, height: teNow.H})}, teOver = {chart: teChart, series: {priceToCoordinate: p => teNow.y(p)}, requestUpdate: () => teSoon()};
const teRoom = (W, fs) => Math.min(wtRoom(W, fs), 18 * fs);      // no bars beside the shares: the candles need the room, and the lines say how heavy a level is
const teRows = new WeightRows(() => teNow.rows, t => teX(teNow, t), () => null, teRoom, () => ckReplay == null ? obGap() : 0), teTag = new AxisTags(() => teNow.tags()); teRows.attached(teOver); teTag.attached(teOver);
const teMinute = t => { const [h, m] = hmFmt.hm.format(new Date(t * 1000)).split(":"); return h * 60 + +m; }, teDay = t => new Date(t * 1000).toLocaleDateString("en-US", {...ET, weekday: "short"});
const teClockAt = t => (teMinute(t) % 1080 ? "" : teDay(t) + " ") + hmFmt.hm12.format(new Date(t * 1000));      // the day's name at midnight and at 6 PM
// the minutes the picture is made of: the free ones, then the live ones (est); at a past time those that had closed by then
function teMins(est){
  if(ckReplay != null){ const cs = ckHm.candles; let n = cs.length; while(n && cs[n - 1][0] + 60 > ckReplay) n--; return cs.slice(0, n); }
  const live = est.map(c => [...c.slice(0, 5), 0, c[5]]); return [...(live.length ? ckHm.candles.filter(c => c[0] < live[0][0]) : ckHm.candles), ...live];
}
// since when a level has stood at price p (ms). The picture reaches into the futures day before: there the day before's own readings count; not had, the line starts with this day
function teSince(p, k){
  const s = ckSince(p, k), D = drGot[market], P = D && drGot[market + D.prev]; if(s !== null || !D || !D.steps) return s;
  if(!P || !P.steps) return D.a;
  const q = drSince([...P.steps, ...D.steps], p, ckReplay != null ? ckReplay * 1000 : Date.now()); return q == null ? D.a : q <= P.a ? null : q;
}
// everything Telescope shows. every: the levels too, not only the price
function teRender(k, every = true){
  const box = $("teSet"), msg = $("teMsg"), W0 = box.clientWidth, H0 = box.clientHeight; if(document.hidden || !teOn() || !W0) return;
  drLoad(); if(!STATIC && drGot[market] && drGot[market].steps) drLoad(drGot[market].prev);
  const had = ckHm && ckHm._key === market, est = had ? ckEst(ckHm) : [], mins = had ? teMins(est) : [], run = mins[mins.length - 1];
  if(k.why || !run){
    teNow = teAt = null; teHot().clearRect(0, 0, W0, H0); $("teSub").textContent = ""; msg.hidden = false; const bad = k.why ? `Unavailable: ${k.why}.` : ckHmBad === market ? "The futures candles are unavailable." : had ? "No candles yet." : "";
    if(bad) msg.textContent = bad; else msg.innerHTML = `<span class="skeleton sk-line">Loading the picture</span>`; return;
  }
  msg.hidden = true; teTo = teGroup([run], 1)[0]; teLive = est.length > 0; const key = [market, mins.length, run[0], W0, H0, ckReplay, document.documentElement.dataset.theme, document.documentElement.dataset.ui].join();
  if(!teNow || teNow.market !== market) teAt = null;      // the other market's candle is no way to this one's
  if(every || !teNow || teNow.key !== key || teTo[2] > teNow.hi || teTo[3] < teNow.lo){
    const fs = parseFloat(cssVar("--fs-xs")) || 10.5, font = cssVar("--mono"), cx = teHot(); cx.font = `600 ${fs}px ${font}`;
    const axis = Math.ceil(cx.measureText(num(run[4], 2)).width) + 20, W = W0 - axis, H = H0 - Math.round(fs * 3.4 + 12), w = W - teRoom(W, fs) - 26 - obGap(), n = teLens(w), cut = teCut(mins, n), P = tePlace(cut, n, w);
    const span = teSpanWas && teSpanWas.key === market ? teSpanWas : null, px = ckReplay == null && k.price != null ? k.price : run[4], [lo, hi] = teSpan(P.at.map(x => x[1]), ckWeights.map(r => r.p), px, k.sigma || px * .009, span); teSpanWas = Object.assign([lo, hi], {key: market});
    const H_ = ckHm, vw = H_._vw || (H_._vw = new Map(hmVwap(hmPaid(H_), H_._starts || [0]).filter(x => x.value != null).map(x => [x.time, x.value]))), last = vw.get([...vw.keys()].at(-1));
    const starts = (H_._starts || []).map(i => H_._times[i]), opens = (H_._opens || []).map(x => x[0]);
    teNow = {...P, key, market, fs, font, W, H, W0, H0, axis, lo, hi, vw, starts, opens, cut, y: p => (hi - p) / (hi - lo) * H, one: cut[0], css: {bg: chBg(), up: chUp(), dn: chDn(), vw: chVw(), fg: cssVar("--fg-rgb"), ink2: lcVar("--ink2"), ink3: lcVar("--ink3"), raise: lcVar("--raise"), ink: lcVar("--ink"), tag: cssVar("--tag"), tagInk: cssVar("--tag-ink"), num: cssVar("--num"), dark: document.documentElement.dataset.theme !== "light"},
      rows: [...ckWeights.map(r => ({...r, since: r.names[0] === CK_HEAVY ? r.since : teSince(r.p, k)})), ...(last != null && ckReplay == null && !H_.feed_from ? [{p: last, says: [hmVwName(H_), "VWAP"], css: chVw(), share: null, line: false}] : [])],
      tags: teTags};
    cx.font = `${fs}px ${font}`; teNow.marks = teMarks(teNow, teMinute, new Set([...starts, ...opens]), t => cx.measureText(teClockAt(t)).width);
    $("teSub").textContent = timesWhole(`${EMBED ? market + ", " : ""}${ckChartSays(k, tmET(Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof)), est, "1, 5 and 15-minute")}`); $("teSub").title = ckChartTitle(est, "1m");
  }
  if(ckReplay != null) teAt = [...teTo];
  teClock(); teSoon(); teTell();
}
// the price on the axis with its line and the time left in the minute, as on the price chart; on a past time that candle's close, without the cream of the live one
function teTags(){
  const c = teTo, {css} = teNow, line = c && (c[4] >= c[1] ? css.up : css.dn); if(!c || !teAt) return []; if(ckReplay != null) return [{p: c[4], css: css.ink2, weak: true, line, pin: true}];
  const px = teLive ? c[4] : ckTagPx(c[4], c[0] + 60); return [{p: px, on: px === c[4] ? teAt[4] : px, left: teLeftWas, css: css.tag, ink: css.tagInk, line, pin: true}];
}
// the last trade moves the running candle at once, the words follow ten times a second (ckTick)
function teGrow(){
  if(!teNow || !teOn() || ckReplay != null) return; const run = ckEst(ckHm).at(-1); if(!run) return;
  if(!teTo || run[0] !== teTo[0]) return teRender(ckState(), false);
  teTo = teGroup([[...run.slice(0, 5), 0, run[5]]], 1)[0]; teSoon();
}
// the time left in the running minute, under its price
function teClock(){ const t = teNow && ckReplay == null && teTo && teTo[0] + 120 > Date.now() / 1000 ? ckLeft(1) : ""; if(t !== teLeftWas){ teLeftWas = t; teSoon(); } }
const teSoon = () => { if(!teRaf && teNow){ teThen = performance.now() - 16; teRaf = requestAnimationFrame(teFrame); } };
function teFrame(now){
  teRaf = 0; if(!teNow || !teTo || !teOn()) return;
  const ms = now - teThen; if(ms < 11){ teRaf = requestAnimationFrame(teFrame); return; }      // sixty pictures a second are enough, on a faster screen too
  teThen = now; teAt = onWay(teAt, teTo, glideBy(ms), (teNow.hi - teNow.lo) / teNow.H * .3);
  tePaint(); if(!atRest(teAt, teTo)) teRaf = requestAnimationFrame(teFrame);
}
function tePaint(){
  const T = teNow, {W, H, W0, H0, css, y, at, slot, fs, font} = T, el = $("tePic"), d = Math.min(2, devicePixelRatio || 1), cx = teHot(), dev = v => Math.round(v * d), hair = a => `rgba(${css.fg},${a})`;
  if(el.width !== dev(W0) || el.height !== dev(H0)){ el.width = dev(W0); el.height = dev(H0); }
  cx.setTransform(d, 0, 0, d, 0, 0); cx.globalAlpha = 1; cx.setLineDash([]); cx.fillStyle = css.bg; cx.fillRect(0, 0, W0, H0);
  // the older a lens, the more shade on its ground; the hours beside a thin line where the futures reopened and where the cash session opened
  const ground = (a, z, dim) => { if(z > a){ cx.fillStyle = `rgba(0,0,0,${dim})`; cx.fillRect(a, 0, z - a, H); } }, s5 = T.seam5 ?? T.seam; ground(0, s5, css.dark ? .24 : .05); ground(s5, T.seam, css.dark ? .12 : .025);
  cx.lineWidth = 1; const line = (x0, y0, x1, y1) => { cx.beginPath(); cx.moveTo(x0, y0); cx.lineTo(x1, y1); cx.stroke(); }, mid = v => (Math.round(v * d) + .5) / d;
  const step = niceStep((T.hi - T.lo) / (H / (fs * 5))), prices = []; for(let p = Math.ceil(T.lo / step) * step; p <= T.hi; p += step) prices.push(p);
  if(chartSet.grid !== "off"){ cx.strokeStyle = hair(.035); for(const p of prices) line(0, mid(y(p)), W, mid(y(p))); }
  for(const [list, a] of [[T.starts, .16], [T.opens, .16]]) for(const t of list){ const x = t > at[0][1][0] && t < at[at.length - 1][1][0] + 60 ? teX(T, t) : null; if(x == null) continue; cx.strokeStyle = hair(a); cx.setLineDash(list === T.opens ? [2, 5] : []); line(mid(x), 0, mid(x), H); cx.setLineDash([]); }
  const pane = {useMediaCoordinateSpace: f => f({context: cx, mediaSize: {width: W, height: H}})};
  cx.save(); cx.beginPath(); cx.rect(0, 0, W, H); cx.clip();
  teRows.draw(pane, teRows.lines);
  // VWAP as it stood at the end of each candle, a new line from each reopening
  cx.save(); cx.strokeStyle = css.vw; cx.lineWidth = 2; cx.lineJoin = "round"; cx.beginPath(); let day = null;
  for(const [x, c] of at){ let v = null; for(let m = c[0] + (c[5] - 1) * 60; m >= c[0] && v == null; m -= 60) v = T.vw.get(m) ?? null; if(v == null) continue; const own = T.starts.findLast(s => s < c[0] + c[5] * 60); cx[own === day ? "lineTo" : "moveTo"](x + slot, y(v)); day = own; }
  cx.stroke(); cx.restore();
  // the level bubbles over the lines and under the candles (level-bubbles.js), and the orders waiting now
  const x0 = W - teRoom(W, fs), live = ckReplay == null, v = {view: "telescope", x: t => at.length && t >= at[0][1][0] ? teX(T, t) : null, y, left: 0, right: x0 - 20 - (live ? obGap() : 0), x0, end: at[at.length - 1][0] + slot, H, top: 4, low: H - 4, u: Math.max(.8, Math.min(1.1, fs / 11)), until: ckReplay, bg: css.bg, price: teTo && teTo[4], levels: T.rows.filter(r => r.names).map(r => r.p),
    boxes: () => at.map(([x, c]) => [x + slot * .15, y(c[2]), slot * .7, y(c[3]) - y(c[2])]), key: [T.key, T.lo, T.hi, at.length, teTo && teTo[2], teTo && teTo[3], fs].join()};
  obSlim(cx, v); lbPaint(cx, v);
  // the candles on whole device pixels: a wick is one line, a body never a blur
  const body = Math.max(1, (w => w % 2 ? w : w - 1)(Math.floor(slot * d * .7))), wick = Math.max(1, Math.round(d)); cx.save(); cx.setTransform(1, 0, 0, 1, 0, 0);
  at.forEach(([x, c], i) => { const b = i === at.length - 1 && teAt && teAt[0] === c[0] ? teAt : c, m = Math.floor((x + slot / 2) * d), top = dev(y(Math.max(b[1], b[4]))), low = dev(y(Math.min(b[1], b[4]))), h = dev(y(b[2]));
    cx.globalAlpha = b[6] ? .75 : 1; cx.fillStyle = b[4] >= b[1] ? css.up : css.dn; cx.fillRect(m - (wick >> 1), h, wick, Math.max(1, dev(y(b[3])) - h)); cx.fillRect(m - (body >> 1), top, body, Math.max(1, low - top)); });
  cx.restore(); cx.globalAlpha = 1; lbDots(cx, v);
  teTag.draw(pane, true);
  teRows.draw(pane, teRows.words);
  // the pointer's cross, over the candles only: no line runs through a name
  const p = tePt, end = at[at.length - 1][0] + slot; if(p && p.x < W && p.y < H){ cx.strokeStyle = hair(.3); cx.setLineDash([4, 4]); line(0, mid(p.y), W - teRoom(W, fs), mid(p.y)); if(p.x < end) line(mid(p.x), 0, mid(p.x), H); cx.setLineDash([]); }
  cx.restore();
  // the axes: round prices, the times of each lens in its own steps, and under them what each lens holds
  cx.strokeStyle = hair(.1); line(mid(W), 0, mid(W), H); line(0, mid(H), W0, mid(H)); cx.font = `${fs}px ${font}`; cx.textBaseline = "middle"; cx.fillStyle = css.ink3; cx.textAlign = "left";
  const tag = teTag.layout(H)[0]; for(const v of prices){ const h = y(v); if(h > fs && h < H - fs && !(tag && h > tag.y - fs * 1.4 && h < tag.y + tag.under + fs * 1.4)) cx.fillText(num(v, 2), W + 10, h + .5); }      // none half under the price's tag
  if(p && p.y < H && p.x < W){ const v = hmTickPx(T.hi - p.y / H * (T.hi - T.lo)), h = fs * 1.6; cx.fillStyle = css.raise; cx.fillRect(W, p.y - h / 2, T.axis, h); cx.fillStyle = css.ink; cx.fillText(num(v, 2), W + 10, p.y + .5); }
  cx.save(); cx.translate(W, 0); teTag.draw({useMediaCoordinateSpace: f => f({context: cx, mediaSize: {width: T.axis, height: H}})}, false); cx.restore();
  cx.textAlign = "center"; cx.fillStyle = css.ink3; cx.font = `${fs}px ${font}`;
  for(const [x, t] of T.marks) cx.fillText(teClockAt(t), x, H + fs * 1.15);
  cx.fillStyle = css.ink2; cx.font = `600 ${fs * 1.1}px ${css.num}`;
  const lens = [[0, s5, 15], [s5, T.seam, 5], [T.seam, end, 1]].filter(([a, z]) => z > a), fits = (t, a, z) => cx.measureText(t).width + 12 <= z - a, long = lens.every(([a, z, m]) => fits(`${m}-minute candles`, a, z));
  for(const [a, z, m] of lens){ const t = `${m}${long ? "-minute candles" : " min"}`; if(fits(t, a, z)) cx.fillText(t, (a + z) / 2, H + fs * 2.75); }
  for(const x of [s5, T.seam]) if(x > 0){ cx.strokeStyle = hair(.18); line(mid(x), H + fs * 2, mid(x), H0); }
}
// what stands under the pointer: a level (its row or its line), else a candle with its four prices
function teTell(){
  const tip = $("teTip"), T = teNow, p = tePt; if(!T || !p || p.x > T.W || p.y > T.H) return tip.classList.remove("on");
  const over = ckOver("telescope", p), lv = !over && teRows.at(p), told = over || lv && ckTell(lv), i = T.at.findLastIndex(([x]) => x <= p.x), c = !told && i >= 0 && p.x < T.at[T.at.length - 1][0] + T.slot ? i === T.at.length - 1 && teTo ? teTo : T.at[i][1] : null;
  if(!told && !c) return tip.classList.remove("on");
  const clock = t => hmFmt.hm12.format(new Date(t * 1000));
  tip.innerHTML = told || `<b>${teDay(c[0])} ${clock(c[0])}${c[5] > 1 ? ` to ${clock(c[0] + c[5] * 60)}` : ""} ET</b><br>open ${num(c[1], 2)} · high ${num(c[2], 2)}<br>low ${num(c[3], 2)} · close ${num(c[4], 2)}${c[6] ? `<br><span class="c-ink3">partly estimated: the free candles have not come this far yet</span>` : ""}`;
  tipBeside(tip, $("teSet"), p, told ? T.W : T.at[T.at.length - 1][0] + T.slot);      // a candle's box leaves the names free
}
$("teSet").addEventListener("pointermove", e => { const r = $("tePic").getBoundingClientRect(); tePt = {x: e.clientX - r.left, y: e.clientY - r.top}; teTell(); teSoon(); });
$("teSet").addEventListener("pointerleave", () => { tePt = null; teTell(); teSoon(); });
$("tePop").onclick = () => ckPop("cockpit.telescope", "Telescope", 760, 480);
new ResizeObserver(() => { if(teOn() && data) teRender(ckState()); }).observe($("teSet"));
document.addEventListener("visibilitychange", () => { if(!document.hidden && teOn() && data) teRender(ckState()); });
