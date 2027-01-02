// Level bubbles (owner, 30 Dec 2026): what traded each time price came to a level, as a round bubble beside the candles, tied by a stem to the spot where it was, and
// round it, as a ring, what was left of the orders that waited there (level 2). Full: price turned back. Hollow: it went through. A visit under twice the usual is only a
// small dot on its level, its ring only under the pointer (owner, 30 Dec). The app counts it
// (gexpro/level_bubbles.py, /api/level-bubbles, this PC only); only this file asks for it, paints it and words it. Director, the price chart and Telescope hand it their scales.

// ---------- Level bubbles: the words and the places (nothing of the page's state in here: tests/test_level_bubbles_page.py runs them in node)
// a bubble's radius: its area grows with what traded, so a disc twice as large stands for twice as much. u: the view's own scale
const lbR = (times, u = 1) => u * Math.max(6, Math.min(34, 10.75 * Math.sqrt(times)));
const LB_HEAVY = 2;                                           // times the usual: from here on a visit is a bubble with its number, below it a dot
const lbRoom = times => [3, 5, 10].find(t => t >= times) || times;      // what a visit still open is given room for, so that it grows without a new place
const lbNum = x => (x >= 10 ? Math.round(x) : x.toFixed(1)) + "\u00d7";
const lbEdge = (r, u) => r + 6 * u;                           // how far a bubble reaches with its ring
// a bubble as it was known at an earlier time (s), or null when that visit had not begun: how it ended once that was decided (the level watch's own rule, lwAt), its number
// once its five minutes were over and what is usual was settled (it hangs on how long the visit lasted, up to half an hour), its orders once their last look was made
function lbAt(b, until){
  if(until == null) return b; if(b.at >= until) return null;
  const over = b.ended && (b.ended === "cut" ? b.end + 16 * 60 : b.end) < until, known = over || until >= b.at + 1800 && !(b.end && b.end < b.at + 1800), told = b.times != null && b.t + 150 <= until && known;
  return {...b, past: true, ended: over ? b.ended : null, end: over ? b.end : null, ...(told ? {} : {times: null, why: b.times == null ? b.why : known ? "its five minutes were not over" : "not decided then"}), orders: b.orders && b.orders.to <= until ? b.orders : null};
}
// the name of a bubble that brings none (a heavy line only): what stood at its price in the day's own readings then, in the ladder's order. steps: [{t (ms), levels: {name: price}}]
const LB_ORDER = ["CW", "PW", "C1", "P1", "ZG", "C2", "P2", "flip"];
function lbNames(b, steps, same){
  if(b.names && b.names.length) return b.names; let at = null; for(const s of steps || []){ if(s.t > b.at * 1000) break; at = s; }
  const rank = n => (i => i < 0 ? n === "Ab1" ? 99 : 20 + +n.slice(1) : i)(LB_ORDER.indexOf(n));
  return at ? Object.keys(at.levels).filter(n => at.levels[n] != null && same(b.price, at.levels[n])).sort((a, b) => rank(a) - rank(b)) : [];
}
const lbCalled = (names, say) => names.filter((n, i) => !i || n !== "Ab1" && n !== "heavy").slice(0, 2).map(say).join(", ") || "Heavy line";
// the only place that words a bubble, four short lines: what price did, what traded, what waited, what became of it. An empty one has nothing to say. Never who bought or
// sold: the trades do not tell. b.name: what it is called, b.symbol: whose orders, b.over: its day is over, b.login: level 2 is connected, b.look: the time of the book's
// newest look, b.old: no newer answer comes. What waits is of now only while that look shows the place, else its time stands with it. clock(s), exact(s): a time in words
function lbWords(b, clock = lwT, exact = obClock){
  const at = `${b.name} ${num(b.price, 0)}`, open = !b.ended, live = open && !b.over && !b.past, o = b.orders, last = live && b.old ? "No newer answer has come" : "";
  const did = b.ended === "turned" ? `${at} turned price back, ${clock(b.end)}` : b.ended === "through" ? `Price went through ${at}, ${clock(b.end)}` : b.ended === "cut" ? `${at}: not decided, no price after ${clock(b.end + 60)}`
    : `${at}: reached ${clock(b.at)}, not decided${b.over ? "" : b.past || b.old ? " then" : " yet"}`;
  const heavy = b.times == null ? `Traded there against the usual: unavailable${b.why ? `, ${b.why}` : ""}` : `${b.times < .1 ? "Under 0.1" : b.times >= 10 ? Math.round(b.times) : b.times.toFixed(1)} times the usual traded there${live ? ` so far, ${exact(b.asof)}` : ""}`;
  if(!o) return [did, heavy, b.login ? `${b.symbol} orders at this visit: not known` : "", last];
  return [did, heavy, `${b.symbol}: ${obSize(o.before)} shares waited, ${obSize(o.traded)} traded, ${obSize(o.after)} ${live && !b.old && b.look - o.to < 5 ? "wait there now" : `still waited at ${(live ? exact : clock)(o.to)}`}`,
    last || {refilled: "Orders refilled", stood: "Orders stayed", eaten: "Orders were traded away", pulled: `Orders pulled: at least ${obSize(o.pulled)} shares taken back`}[o.told] || ""];
}
// of the ring at a level price has not reached: the orders that wait there now
const lbWaitWords = (w, exact = obClock) => [`${w.name} ${num(w.price, 0)}: ${obSize(w.shares)} ${w.symbol} shares wait there now`, w.times == null ? "The usual is not known yet: it takes ten minutes of looks" : `${w.times.toFixed(1)} times what usually waits near price`, `Nasdaq and NYSE Arca, ${exact(w.asof)}`, "An order can be gone before price is there"];
// how far a circle is from a box [left, top, width, height] and from a line
const lbToBox = (x, y, [l, t, w, h]) => Math.hypot(Math.max(l - x, 0, x - l - w), Math.max(t - y, 0, y - t - h));
function lbToLine(x, y, [ax, ay, bx, by]){ const dx = bx - ax, dy = by - ay, k = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1))); return Math.hypot(x - ax - k * dx, y - ay - k * dy); }
// whether two stems cross
function lbCross([ax, ay, bx, by], [cx, cy, dx, dy]){ const side = (px, py, qx, qy, x, y) => Math.sign((qx - px) * (y - py) - (qy - py) * (x - px)); return side(ax, ay, bx, by, cx, cy) * side(ax, ay, bx, by, dx, dy) < 0 && side(cx, cy, dx, dy, ax, ay) * side(cx, cy, dx, dy, bx, by) < 0; }
// where the bubbles stand. items: [{key, X, Y: the spot at the level, d: 1 below it, -1 above, r: its reach, through, most}], the first gets the first choice; boxes: the candles and
// whatever else stays free; area {left, right, top, low}. Each on the far side of its level, as near to its spot as it finds room for all of itself; one that went through
// rather left of it, where price has not been. had: {key: [dx, dy]}, the places of the picture before: one that is still free is kept, so nothing hops, until a much better
// one is free. The far side only with a long stem: the near side; no room there either: null. most: the reach a visit still open may grow to: it looks for that much room first,
// where none of the others stands, and farther out than they do, right of the last candle too, before it goes without
function lbPlace(items, boxes, {left, right, top, low}, u = 1, had = new Map()){
  const put = [], stand = (q, at, r) => ({x: q.X + at[0], y: q.Y + at[1], r, stem: [q.X, q.Y, q.X + at[0], q.Y + at[1]]});
  return items.map(q => {
    const {X, Y, d, through} = q, far = (q.most ? 230 : 125) * u, wide = far + 3 * (q.most || q.r), near = boxes.filter(b => b[0] < X + wide && b[0] + b[2] > X - wide);
    const others = q.most ? items.filter(o => o !== q && had.has(o.key)).map(o => stand(o, had.get(o.key), o.r)) : [];
    const free = (at, r = q.r, all = put) => { const {x, y, stem} = stand(q, at, r); return x - r >= left && x + r <= right && y - r >= top && y + r <= low && near.every(b => lbToBox(x, y, b) >= r + 2 * u)
      && all.every(p => !lbCross(stem, p.stem) && Math.hypot(p.x - x, p.y - y) >= p.r + r + 3 * u && lbToLine(p.x, p.y, stem) >= p.r + 2 * u && lbToLine(x, y, p.stem) >= r + 2 * u) && items.every(o => o === q || Math.hypot(o.X - x, o.Y - y) >= r + 5 * u); };
    const cost = ([dx, dy], r = q.r, k = dx / (r + 6 * u)) => Math.hypot(dx, dy) + (dy * d < 0 ? 60 * u : 0) + (through ? k < 0 ? 0 : (k + 1) * 14 * u : Math.abs(k) * 5 * u);
    const find = (r, all) => { const tries = []; for(const s of [d, -d]) for(let dy = r + 7 * u; dy < far; dy += 5 * u) for(const k of [0, -.5, .5, -1, 1, -1.6, 1.6, -2.4, 2.4, ...(q.most ? [-3.6, 3.6, -5, 5] : [])]) tries.push([k * (r + 6 * u), s * dy]);
      return tries.map(t => [cost(t, r), t]).sort((a, b) => a[0] - b[0]).map(t => t[1]).find(t => free(t, r, all)); };
    let at = had.get(q.key); const was = at && free(at) ? cost(at) : Infinity;
    if(was > q.r + 50 * u){ const best = q.most ? find(q.most, others) || find(q.r, others) || find(q.r) : find(q.r); if(was === Infinity || best && cost(best) < was - 50 * u) at = best; }
    if(!at) return null; had.set(q.key, at); const p = stand(q, at, q.most && free(at, q.most, others) ? q.most : q.r); put.push(p); return {x: p.x, y: p.y};
  });
}
// the order they get their places in: the ones still open, then the decided ones by weight, which never changes again
const lbFirst = list => [...list].sort((a, b) => !b.ended - !a.ended || (b.times ?? 0) - (a.times ?? 0) || a.at - b.at);
// of the prices drawn, the nearest above and below the price: [{price, side, shares, times}] of those in the book's reach. busy: prices with a bubble that is still open
function lbNext(price, levels, waiting, busy = []){
  if(price == null || !waiting) return []; const near = (a, b) => Math.abs(a - b) < .13;
  return [levels.filter(p => p > price).sort((a, b) => a - b)[0], levels.filter(p => p <= price).sort((a, b) => b - a)[0]].map(p => p == null || busy.some(q => Math.abs(q - p) <= p * 3e-4) ? null : waiting.list.find(w => near(w.price, p))).filter(w => w && w.shares > 0);
}

// ---------- Level bubbles: asking
let lbGot = {}, lbVer = 0, lbShown = store.get("gex.bubbles", "1") !== "0";      // {market, or market + day: {x: the answer, at: when it came}}; lbVer: counts what changed
const lbBusy = {}, LB_FRESH = 6000;
const lbOld = (g = lbGot[market]) => !g || !g.x || Date.now() - g.at > LB_FRESH;      // the newest answer is no longer of now
const lbHere = () => page === "cockpit" && !document.hidden && ckMode !== "mc" && !(TILE && TILE.shown && !TILE.shown()), lbPast = () => ckOn() ? !drNow || !drNow.live : ckReplay != null;
const lbKind = {director: "cockpit.director", chart: "cockpit.chart", telescope: "cockpit.telescope", auction: "cockpit.auction"};
const ckSeen = () => lbHere() && ckScreen in lbKind && (!EMBED || EMBED.card === lbKind[ckScreen]);      // a picture with bubbles and waiting orders is on screen (Tandem has none), in the page, popped out or in a tile
const lbOf = day => [lbGot[market], lbGot[market + day]].map(g => g && g.x).find(x => x && x.day === day) || null;
// the prices whose orders are asked about: the ladder's and Director's, the nearest first
function lbPrices(){
  const k = ckState(); if(k.why || k.price == null) return [];
  const own = page === "cockpit" && ckOn() && drNow && drNow.live ? [...drLevels(drNow.S, drNow.t, drNow.lv, drNow.shares), ...(drNow.more || [])].map(l => l.v) : [];
  return [...new Set([...ckRows(k).map(r => r.p), ...own])].sort((a, b) => Math.abs(a - k.price) - Math.abs(b - k.price)).slice(0, 24);
}
// a new answer: each bubble with what its words need. Only a change is a reason to paint
function lbTake(key, x){
  const had = lbGot[key], sum = JSON.stringify([x.bubbles, x.waiting && x.waiting.list, x.login]), was = had && had.sum; x.asof ??= Date.now() / 1000;
  lbGot[key] = {x: {...x, bubbles: (x.bubbles || []).map(b => ({...b, id: `${x.day}|${b.at}|${b.price}`, symbol: x.symbol, login: x.login, over: !x.live, day: x.day, asof: x.asof, look: x.waiting && x.waiting.asof}))}, at: Date.now(), sum};
  if(was !== sum){ lbVer++; lbDraw(); }
}
async function lbAsk(day = ""){
  const m = market, key = m + day; if(lbBusy[key]) return; lbBusy[key] = true;
  const had = lbGot[key], at = day ? "" : lbPrices().map(p => +p.toFixed(2)).join(",");
  try {
    const r = await fetchFresh(`/api/level-bubbles?market=${m}${day ? `&day=${day}` : ""}${at ? `&at=${at}` : ""}`);
    if(r.status === 404) lbGot[key] = {at: Date.now() + 5 * 60e3}; else lbTake(key, await okJson(r));      // an app from before this page has none
  } catch(e){ lbGot[key] = {...had, at: had && had.at, tried: Date.now()}; }
  lbBusy[key] = false;
}
let lbWas = "";
function lbTick(){
  if(STATIC || document.hidden || !data || EMBED && EMBED.page !== "cockpit") return;
  const age = market + lbOld(); if(age !== lbWas){ lbWas = age; lbDraw(); }      // answers stopped or came back: what waits now goes from the picture at once
  const g = lbGot[market], last = g ? Math.max(g.at || 0, g.tried || 0) : 0, live = lbHere() && ckReplay == null; if(Date.now() - last >= (live ? 1900 : 20e3)) lbAsk();
  // the day before, once it can be seen: its bubbles are counted, so it is asked again only now and then
  const D = lbShown && ckSeen() && ckScreen !== "auction" && drGot[market]; if(!D || !D.prev) return;
  for(const day of new Set(ckOn() ? drNow ? [drNow.S.day] : [] : [D.prev])) if(!(g && g.x && g.x.day === day)){ const h = lbGot[market + day]; if(!h || Date.now() - Math.max(h.at || 0, h.tried || 0) >= (h.x ? 6e5 : 20e3)) lbAsk(day); }
}
// the orders that wait at a price now, {side, shares, times}, for the ladder and the alerts; null when they are not known, or not of now
function lbOrders(price){
  const g = lbGot[market], w = !lbOld(g) && g.x.waiting; if(!w) return null;
  const q = w.list.find(q => Math.abs(q.price - price) < .13); return q ? {side: q.side, shares: q.shares, times: q.times} : null;
}
// the bubble of a visit the level watch tells of (Director's sentence)
const lbFind = (day, v) => (x => x && x.bubbles.find(b => b.from === v.from && Math.abs(b.at - v.at) <= 180 && Math.abs(b.price - v.price) <= v.price * 3e-4) || null)(lbShown && lbOf(day));
const lbNamed = b => { if(b.name) return b; const D = [drGot[market], drGot[market + b.day]].find(D => D && D.steps && D.day === b.day), t = b.at * 1000, own = b.names && b.names.length, q = {...b, name: lbCalled(lbNames(b, D && D.steps, drNear), n => drName(n, t))}; if(own || D) b.name = q.name; return q; };
const lbAged = b => !b.ended && !b.over && !b.past && lbOld() ? {...b, old: true} : b;      // an open visit whose answers stopped
// in Director, behind what it says of a visit: how heavy it was and what became of the orders
function lbTale(day, v, until){ const b = lbFind(day, v), q = b && lbAged(lbAt(b, until)), w = q && q.times != null ? lbWords(lbNamed(q)) : null; return w ? ` ${w[1]}.${w[3] ? ` ${w[3]}.` : ""}` : ""; }

// ---------- Level bubbles: the picture
let lbInkNow = {};
function lbInk(){
  const key = document.documentElement.dataset.theme + document.documentElement.dataset.ui; if(lbInkNow.key === key) return lbInkNow;
  return lbInkNow = {key, vol: lcVar("--vol"), ink: lcVar("--ink"), ink2: lcVar("--ink2"), ink3: lcVar("--ink3"), num: cssVar("--num")};
}
const lbViews = {};                                           // {view: its places and spots as painted last}
// everything of the bubbles that lies under the candles. v: {view, x(s), y(price), left, right, top, low, u, until (s; null: live), days (null: all there are), boxes() what stays
// free, bg, price and levels (of a live picture), key: what the places hang on (none: worked out at each frame)}. lbDots goes over the candles afterwards. Returns the spots
function lbPaint(cx, v){
  const S = lbViews[v.view] || (lbViews[v.view] = {had: new Map(), spots: []}), mk = market + v.view; if(S.mk !== mk){ S.mk = mk; S.had.clear(); S.key = null; }
  if(!lbShown || STATIC) return S.spots = []; const u = v.u, key = v.key == null ? null : [v.key, lbVer, v.until, lbOld()].join();
  if(key == null || key !== S.key){ S.key = key; S.spots = lbLay(v, S.had); }
  const C = lbInk(); cx.save(); cx.textAlign = "center"; cx.textBaseline = "middle"; cx.lineCap = "butt"; cx.setLineDash([]);
  for(const s of S.spots) if(s.b && s.x != null){ cx.strokeStyle = C.vol; cx.lineWidth = 1.8 * u; cx.globalAlpha = .9; cx.beginPath(); cx.moveTo(s.X, s.Y); cx.lineTo(s.x, s.y); cx.stroke(); }
  for(const s of S.spots) if(s.x != null){
    cx.globalAlpha = 1; cx.setLineDash([]);
    if(s.wait){ cx.beginPath(); cx.arc(s.x, s.y, s.r, 0, 7); cx.fillStyle = v.bg; cx.fill(); lbRing(cx, s.x, s.y, s.r, 1, C, u, true); if(s.txt){ lbType(cx, s.txt, s.r, C, u); cx.fillStyle = C.ink2; cx.fillText(s.txt, s.x, s.y + .5); } continue; }
    const {b, x, y, r} = s; cx.beginPath(); cx.arc(x, y, r + (b.orders && !b.old ? 6 * u : 0), 0, 7); cx.fillStyle = v.bg; cx.fill();
    cx.beginPath(); cx.arc(x, y, r - u, 0, 7); cx.fillStyle = C.vol; if(b.ended === "turned") cx.fill(); else if(!b.ended){ cx.globalAlpha = .28; cx.fill(); cx.globalAlpha = 1; }
    cx.strokeStyle = C.vol; cx.lineWidth = 2.2 * u; if(!b.ended || b.ended === "cut") cx.setLineDash([4 * u, 3 * u]); cx.stroke(); cx.setLineDash([]);
    if(b.orders && !b.old) lbRing(cx, x, y, r + 4 * u, b.orders.left, C, u);
    if(s.txt){ lbType(cx, s.txt, r, C, u); cx.fillStyle = b.ended === "turned" ? v.bg : C.ink; cx.fillText(s.txt, x, y + .5); }
  }
  cx.restore(); return S.spots;
}
const lbType = (cx, txt, r, C, u) => { cx.font = `600 ${Math.max(9, Math.min(16 * u, r * (txt.length > 3 ? .8 : .95))).toFixed(1)}px ${C.num}`; };
// the ring: the whole of what waited, faint, and on it from the top round the part that was still there. In the ink of the order bars
function lbRing(cx, x, y, r, left, C, u, alone){
  cx.strokeStyle = C.ink; cx.lineWidth = (alone ? 2.2 : 2.8) * u; cx.globalAlpha = alone ? .55 : .2; cx.beginPath(); cx.arc(x, y, r, 0, 7); cx.stroke();
  const k = Math.max(0, Math.min(1, left)); if(!alone && k > .01){ cx.globalAlpha = .8; cx.beginPath(); cx.arc(x, y, r, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * k); cx.stroke(); } cx.globalAlpha = 1;
}
// Director's picture handed over: o is what its painter knows (drShoot), the names' width measured here, as they are written last. Its words keep clear of the bubbles (full)
function lbFilm(cx, {S, m, x, y, W, top, low, u, t, n, bw, head, rim, bg, show, font, L, made, full, small}){
  if(small || m.ahead) return null;
  const wide = Math.max(0, ...show.map(l => { cx.font = font(l); return cx.measureText(l.txt).width; })), v = {view: "director", x: q => { const s = drSpotOf(S, q * 1000); return s == null ? null : x(s); }, y, left: 0, right: W - (m.col || 0) - 42 - wide,
    top: Math.max(rim ? top - 14 : top, 36), low, end: made.length ? x(made.at(-1).t + n * DR_MIN / 2) + bw / 2 : undefined, u: Math.max(.95, u), until: m.live ? null : t / 1000, days: [S.day], bg, price: m.price, levels: [...L, ...(m.more || [])].map(l => l.v),
    boxes: () => [...made.map(b => [x(b.t + n * DR_MIN / 2) - bw / 2, y(b.h), bw, y(b.l) - y(b.h)]).filter(b => b[0] > -bw), ...(head ? [[0, 0, m.clear - 34, head]] : [])]};
  cx.save(); for(const q of lbPaint(cx, v)){ const a = q.x ?? q.X, b = q.y ?? q.Y, r = q.x != null ? q.r + 7 * u : (lbBig(q.b) ? 11 : 6) * u; full.push([a - r, b - r, 2 * r, 2 * r]); } cx.restore(); return v;
}
// whether a spot of the bubbles painted there stands at a point: Director's own mark is left out then
const lbSpot = (v, X, Y) => !!v && lbViews[v.view].spots.some(s => s.b && Math.hypot(s.X - X, s.Y - Y) < 14 * v.u);
// over the candles: only the spots at the levels, full and hollow as the bubble is. A visit that is no bubble has only this, grey where how much traded is not known, and its
// ring here while the pointer or the keyboard is on it (lbOn); a bubble that found no room has its ring always
const lbBig = b => b.times >= LB_HEAVY;
let lbOn = null;
function lbMark(s){ const id = s && s.b ? s.b.id : null; if(id !== lbOn){ lbOn = id; lbDraw(); } }
function lbDots(cx, v){
  if(!v) return; const S = lbViews[v.view], C = lbInk(), u = v.u; if(!S || !lbShown || STATIC) return; cx.save(); cx.setLineDash([]);
  for(const s of S.spots) if(s.b){
    const c = s.b.times == null ? C.ink3 : C.vol, r = (s.x == null ? lbBig(s.b) ? 4.4 : 3.6 : 3.2) * u; cx.globalAlpha = 1; cx.beginPath(); cx.arc(s.X, s.Y, r + 1.4 * u, 0, 7); cx.fillStyle = v.bg; cx.fill();
    cx.beginPath(); cx.arc(s.X, s.Y, r, 0, 7); cx.fillStyle = s.b.ended === "turned" ? c : v.bg; cx.fill(); cx.strokeStyle = c; cx.lineWidth = 1.6 * u; if(!s.b.ended) cx.setLineDash([2 * u, 2 * u]); cx.stroke(); cx.setLineDash([]);
    if(s.x == null && s.b.orders && !s.b.old && (lbBig(s.b) || s.b.id === lbOn)) lbRing(cx, s.X, s.Y, r + 4 * u, s.b.orders.left, C, u * .8);
  }
  cx.restore();
}
// the spots of a picture: each bubble with its place, then the rings of the orders waiting at the next levels
function lbLay(v, had){
  const {u, until} = v, all = [lbGot[market], ...Object.keys(lbGot).filter(k => k.startsWith(market) && k !== market).map(k => lbGot[k])].map(g => g && g.x).filter((x, i, a) => x && (!v.days || v.days.includes(x.day)) && a.findIndex(y => y && y.day === x.day) === i);
  const list = lbFirst(all.flatMap(x => x.bubbles).map(b => lbAt(b, until)).filter(Boolean).map(lbAged)), spots = [];
  for(const b of list){ const X = v.x(b.t && b.times != null ? b.t : b.at + 30), Y = v.y(b.price); if(X == null || X < v.left || X > v.right || Y < v.top || Y > v.low) continue; spots.push({b: lbNamed(b), X, Y, ...(lbBig(b) ? {r: lbR(b.times, u), txt: lbNum(b.times)} : {r: null, txt: ""})}); }
  const boxes = v.boxes(), on = spots.filter(s => s.r != null), at = lbPlace(on.map(s => ({key: s.b.id, X: s.X, Y: s.Y, d: s.b.from === "above" ? 1 : -1, r: s.b.orders ? lbEdge(s.r, u) : s.r + u, most: s.b.ended ? 0 : lbEdge(lbR(lbRoom(s.b.times), u), u), through: s.b.ended === "through"})), [...boxes, ...spots.filter(s => s.r == null).map(s => [s.X - 5 * u, s.Y - 5 * u, 10 * u, 10 * u])], v, u, had);
  on.forEach((s, i) => { if(at[i]) Object.assign(s, at[i]); });
  const x = lbGot[market] && lbGot[market].x; if(until != null || !v.levels || !x || lbOld()) return spots;
  for(const w of lbNext(v.price, v.levels, x.waiting, x.live ? x.bubbles.filter(b => !b.ended).map(b => b.price) : [])){
    const Y = v.y(w.price), r = w.times == null ? 6 * u : lbR(w.times, u), rr = r + 2 * u; if(Y < v.top + rr || Y > v.low - rr) continue;
    const clear = X => boxes.every(b => lbToBox(X, Y, b) >= rr) && spots.every(s => (s.wait || Math.hypot(s.X - X, s.Y - Y) > rr + 5 * u) && (s.x == null || Math.hypot(s.x - X, s.y - Y) > rr + lbEdge(s.r || 0, u)));
    const least = Math.max(v.right - 160 * u, (v.end ?? -Infinity) + rr);      // it tells of now: never back among the candles, where it would read as something that was
    let X = v.right - rr; while(!clear(X) && X - 5 * u >= least) X -= 5 * u; if(X < least || !clear(X)) continue;      // no room: the ladder and the bars tell it
    spots.push({wait: {...w, symbol: x.symbol, asof: x.waiting.asof, name: lbCalled(lbNames({price: w.price, at: Date.now() / 1000}, (drGot[market] || {}).steps, drNear), n => drName(n, Date.now()))}, x: X, y: Y, r, txt: w.times != null && w.times >= 1.4 ? obSize(w.shares) : ""});      // shares, never a multiple: that is what a bubble of trades says
  }
  return spots;
}
// ---------- Level bubbles: the pointer, the keyboard and the switch
// the bubble, or its spot at the level, under a point of the view
const lbHit = (view, p) => ((lbShown && (lbViews[view] || {}).spots) || []).findLast(s => s.x != null && Math.hypot(p.x - s.x, p.y - s.y) <= s.r + 6 || s.b && Math.hypot(p.x - s.X, p.y - s.Y) <= 7) || null;
const lbHtml = s => (([a, ...rest]) => `<b>${esc(a)}</b>${rest.filter(Boolean).map(t => `<br>${esc(t)}`).join("")}`)(s.wait ? lbWaitWords(s.wait) : lbWords(s.b));
const lbBox = {director: () => $("drFilm").parentNode, chart: () => $("ckChart"), telescope: () => $("teSet")}, lbTip = document.createElement("div"); lbTip.className = "tip hm-tip";
function lbCard(view, s, p = {x: s.x ?? s.X, y: s.y ?? s.Y}){ const box = lbBox[view](); if(lbTip.parentNode !== box) box.append(lbTip); lbTip.innerHTML = lbHtml(s); tipBeside(lbTip, box, p); }
let lbPick = -1;
const lbHide = () => { lbPick = -1; lbTip.classList.remove("on"); lbMark(null); };
// B: the newest bubble's card, again: the one before it
function lbStep(){
  const all = ((lbShown && ckSeen() && (lbViews[ckScreen] || {}).spots) || []).filter(s => s.b).sort((a, b) => b.b.at - a.b.at); if(!all.length || !lbBox[ckScreen]) return toast(lbShown ? "No level bubble in this picture" : "Level bubbles are off: type BUBBLES");
  lbPick = (lbPick + 1) % all.length; lbCard(ckScreen, all[lbPick]); lbMark(all[lbPick]);
}
const lbDraw = () => { if(page !== "cockpit" || document.hidden) return; ({director: () => drNow && drCam && drSoon(), telescope: teSoon, chart: () => CKC.update()}[ckScreen] || (() => {}))(); };
function lbSet(on, say){ lbShown = on; store.set("gex.bubbles", on ? "1" : "0"); lbHide(); lbVer++; if(on) lbTick(); lbDraw(); if(say) toast(on ? "Level bubbles on" : "Level bubbles off"); }
// the price chart's layer: the bubbles under its candles, the spots over them. at(W, H): the chart's scales (chart.js), or null while it has nothing to show
class LbLayer {
  constructor(at){ const view = (z, draw) => ({zOrder: () => z, renderer: () => ({draw})}); this.at = at; this._views = [view("bottom", t => this.draw(t, cx => { obSlim(cx, this.v); lbPaint(cx, this.v); })), view("top", t => this.draw(t, cx => lbDots(cx, this.v), true))]; }
  updateAllViews(){}
  paneViews(){ return STATIC ? [] : this._views; }
  draw(target, paint, again){ target.useMediaCoordinateSpace(({context: cx, mediaSize: {width: W, height: H}}) => { if(!again) this.v = this.at(W, H); if(this.v) paint(cx); }); }
}
if(!STATIC){
  setInterval(lbTick, 500);
  $("drFilm").addEventListener("pointermove", e => { const r = $("drFilm").getBoundingClientRect(), p = {x: e.clientX - r.left, y: e.clientY - r.top}, s = lbHit("director", p); if(s){ lbCard("director", s, p); lbMark(s); } else lbHide(); });
  $("drFilm").addEventListener("pointerleave", lbHide); for(const id of ["ckChart", "teSet"]) $(id).addEventListener("pointerleave", () => { if(lbPick < 0) lbMark(null); });
}

// ---------- Level bubbles: the words behind the "?"
// the level bubbles in small, as they are painted (level-bubbles.js): [what it shows, times the usual, how it ended, the ring's bright part]
const LB_KEY = `<svg class="lb-key" viewBox="0 0 400 116" width="100%" role="img" aria-label="Four level bubbles and what each means">${[["Much traded,|turned, orders|still there", "3.6", "full", .88], ["Much traded,|through, orders|gone", "4.1", "", .15], ["Under twice|the usual:|only a dot", "", "", 0], ["Price is there,|not decided|yet", "2.4", "open", .6]].map(([says, n, how, left], i) => {
  const x = 50 + 100 * i, r = n ? 21 : 4, c = 2 * Math.PI * (r + 5);
  return `<circle cx="${x}" cy="32" r="${r}" fill="var(--vol)" fill-opacity="${how === "full" ? 1 : how ? .28 : 0}" stroke="var(--vol)" stroke-width="2.2"${how === "open" ? ` stroke-dasharray="4 3"` : ""}/>${n ? `<g fill="none" stroke="var(--ink)" stroke-width="3"><circle cx="${x}" cy="32" r="${r + 5}" opacity=".2"/><circle cx="${x}" cy="32" r="${r + 5}" opacity=".9" stroke-dasharray="${(c * left).toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 ${x} 32)"/></g><text x="${x}" y="37" class="${how}">${n}\u00d7</text>` : ""}${says.split("|").map((t, j) => `<text x="${x}" y="${78 + 14 * j}">${t}</text>`).join("")}`; }).join("")}</svg>`;
HELP.bubbles = {title: "Level bubbles", tldr: "Each time price comes to a level: how much traded there, what became of the orders that waited there, and whether price turned.", isnt: "It tells what happened, not what comes next: nothing here has shown that a level holds more often after it. Not who bought or sold either: that cannot be told from the trades.",
    body: `<p>${LB_KEY}</p><p><b>The disc</b> is what traded at the level: the busiest five minutes of the visit, against the busiest five at an ordinary price watched as long in the hour before, set right for the time of day. From twice the usual on it is a bubble with that number, its area growing with it; below that only a small dot on the level. <b>Full</b>: price turned back. <b>Hollow</b>: it went through. <b>Pale with a dashed edge</b>: not decided yet. The thin line leads to the spot at the level. A grey dot: how much traded against the usual cannot be told, and its card says why.</p><p><b>The ring</b> is the orders that waited at the level just before price came, and the bright part is what was still there when the book last reached it; the card has that time. Big disc and full ring: much traded and the orders are still there. Big disc and empty ring: traded away. A dot has its ring while you point at it: empty with little traded, the orders were pulled. No ring: not known, because INTRAQ was not running yet when price came, moomoo was not connected, no look at the book came in time, or the live trades of QQQ or SPY had a gap.</p><p><b>A ring alone at the right edge</b>: the orders waiting now, the middle of the last 15 seconds, at the nearest level above and below price, while it is within the book's reach and there is room beside the newest candle. Its number is the shares; the larger the ring, the more against what usually waits: as far from price, or anywhere on that side of the book, whichever is more. It changes as orders come and go, also after price has left.</p><p>The orders and the trades set against them are QQQ's (for NQ) or SPY's (for ES) on Nasdaq and NYSE Arca, not the futures' own. They stand on both sides of a trade, so "traded" is all of it. The disc counts the futures' trades the live feed hears, a part of all of them; "times the usual" compares like with like. The book is never saved: after INTRAQ closes, the rings of the day are gone. A visit and its end are the level watch's (Director's <b>Record</b>).</p><p>Point at a bubble for its numbers, or press B for the newest and again for the one before. BUBBLES in the search bar switches them off and on.</p>`,
    watch: ["A large full disc: much traded there and price still turned", "The ring's bright part while price is at the level: it shrinks as the orders go"]};
