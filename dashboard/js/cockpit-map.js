// The Cockpit's price map of today: the next level each way, the gamma field on it and the names along it.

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
  const dS = from != null && calDay(etDay(new Date((from + 6 * 3600) * 1000))), flips = ckCrossings(line, dS ? Date.parse(dS.close) / 1000 : null), since = from != null ? `since ${esc(tmET(from * 1000))} ET` : "";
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
