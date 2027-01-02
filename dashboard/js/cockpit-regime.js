// The Cockpit's regime: the gauges, the expected range, the charm clock, and the small curve of what comes if price goes there.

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

// the charm clock (gexsys/clock.py): one column per later time today; prices in this market's units (mapped)
function ckClock(c, replay){
  if(replay) return `<div class="expl">The clock shows the latest calculation; it is not saved for past times.</div>`;
  if(!c) return `<div class="expl">Unavailable: this calculation has no clock yet (the engine computes it from the next snapshot after a restart).</div>`;
  if(c.status !== "ok") return `<div class="expl">Unavailable: ${esc(c.reason || "no clock")}.</div>`;
  const H = c.horizons, ends = Date.parse(H[H.length - 1].t) + 6e4, pct = x => { if(x == null) return "-"; const r = Math.round(x * 100); return (r > 0 ? "+" : r < 0 ? "−" : "") + Math.abs(r) + "%"; };   // never "−0%"
  // levels on the same strike have the same strength change: one row per strike, its names joined
  const byK = {}; Object.keys(c.levels_at || {}).filter(n => H.some(h => h.levels[n] != null)).forEach(n => (byK[c.levels_at[n]] = byK[c.levels_at[n]] || []).push(n));
  const names = Object.entries(byK).sort((x, y) => y[0] - x[0]).map(([, ns]) => ns);
  const row = (lab, f, cls = "") => `<tr class="${cls}"><th>${lab}</th>${H.map(h => `<td>${f(h)}</td>`).join("")}</tr>`;
  return `<div class="ck-clkw"><table class="ck-clkt"><thead><tr><th>as of ${esc(tmET(Date.parse(c.asof)))} ET</th>${H.map(h => `<th>${esc(tmET(Date.parse(h.t)))}</th>`).join("")}</tr></thead><tbody>`
    + row("Zero gamma", h => num(h.zero_gamma, 0), "lead")
    + row("Call wall", h => num(h.call_wall, 0)) + row("Put wall", h => num(h.put_wall, 0))
    + names.map(ns => row(`${esc(ns.join(" · "))} <i>${num(c.levels_at[ns[0]], 0)}</i>`, h => { const v = h.levels[ns[0]]; return `<span class="${v > 0.05 ? "pos" : v < -0.05 ? "neg" : ""}">${pct(v)}</span>`; })).join("")
    // the hedge flow, + = demand (dealers' purchases): the engine's number is their delta change, the opposite sign, so
    // the clock read a minus in red beside a positive charm flow on Levels and Bias for the same hour (sweep, 14 Dec 2026)
    // no rate in a column under 15 minutes before the close (the last column is the close less a minute), as Levels has no charm then
    + row(`<span title="Modeled dealers' hedge flow from time decay alone: + is demand (their purchases), − is supply (their sales)">Charm flow / h</span>`, h => { if(ends - Date.parse(h.t) < 9e5) return `<span class="c-ink3" title="Not in the last 15 minutes: a strike at the price decides it">-</span>`; const f = h.flow_per_hour == null ? null : -h.flow_per_hour; return `<span class="${f >= 0 ? "pos" : "neg"}">${money(f)}</span>`; })
    + `</tbody></table></div><div class="ck-clkf">${c.pin_candidate != null ? `Pin candidate <b>${num(c.pin_candidate, 0)}</b> · ` : ""}${H[0].contracts.toLocaleString()} contracts in the first column</div>`;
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
// the first line of the words under the regime ends where the curve, or the note in its place, begins
function ckGoGap(){ const el = document.querySelector("#ckBan .ck-go"); if(el) el.parentNode.style.setProperty("--go", `${el.offsetWidth + 16}px`); }
function ckGoFill(){
  const el = $("ckGo"), G = ckGoNow; if(!el || !G) return;
  const W = el.clientWidth || 240, H = el.clientHeight || 56, y1 = H - 15, runs = ckGoRuns(G), all = runs.flatMap(r => r.pts.map(x => x[1])), top = Math.max(0, ...all), bot = Math.min(0, ...all);
  const X = p => (p - G.lo) / (G.hi - G.lo) * W, Y = v => 3 + (top - v) / (top - bot) * (y1 - 6), y0 = Y(0), at = x => `${X(x[0]).toFixed(1)} ${Y(x[1]).toFixed(1)}`, step = niceStep((G.hi - G.lo) / (W / 44)), ticks = [];
  for(let t = Math.ceil(G.lo / step) * step; t <= G.hi; t += step) if(X(t) > 20 && X(t) < W - 20) ticks.push(t);      // a price whole inside, also in the widest letters
  Object.assign(G, {W, X, Y, y1});
  // a word in the first and the last stretch, when wide enough, at the picture's edge: inside where the stretch is deep enough for it, else over it, and where there is no room over it, under it
  const word = (r, i) => { const w = r.s < 0 ? "follows" : "leans", left = i === 0 && runs.length > 1, wide = X(r.pts[r.pts.length - 1][0]) - X(r.pts[0][0]); if(i && i < runs.length - 1 || wide < 48) return "";
    const under = r.pts.filter(x => left ? X(x[0]) < 48 : X(x[0]) > W - 36).map(x => Y(x[1])), deep = Math.min(...under.map(y => Math.abs(y - y0))) >= 13, over = (r.s < 0 ? y0 : Math.min(...under)) - 4, y = deep ? r.s < 0 ? y0 + 10 : y0 - 3 : over >= 9 ? over : (r.s < 0 ? Math.max(...under) : y0) + 10;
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
const ckGoSee = new ResizeObserver(() => { ckNewFit(); ckGoGap(); const el = $("ckGo"); if(ckGoNow && el && el.clientWidth && Math.abs(el.clientWidth - ckGoNow.W) > 1) ckGoFill(); });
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
