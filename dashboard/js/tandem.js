// Tandem, the fifth view of the Cockpit's chart place (the owner's wish, 1 Jan 2027): NQ and ES on one clock, each as a share of the move its own options had priced for the day, as
// candles or lines, with a replay, and with SMT only where the CVD parts too. What it counts and says: tandem-count.js

// ---------- Tandem: the picture
const TD_M = ["NQ", "ES"], tdGot = {}, tdOn = () => page === "cockpit" && ckScreen === "tandem";      // tdGot: each market's minutes, {hm, at: asked for, busy, bad}
let tdKind = store.get("gex.tandem.kind", "") === "lines" ? "lines" : "candles", tdOwn = null, tdPlaying = 0;      // tdOwn: a time of its own (ms), else the page's replay, else now
const TD_WAIT = `<span class="skeleton sk-line">Loading both markets</span>`; let tdNow = null, tdRaf = 0, tdThen = 0, tdPt = null, tdLeft = "";      // tdNow: the picture's parts; tdPt: the pointer; tdLeft: the time left in the candle

HELP.tandem = {title: "Tandem", tldr: "NQ and ES on one clock: how far each has gone from the open, as a share of its own expected move.", isnt: "Not a forecast. On the sessions counted before it was built, price turned back after an SMT mark no more often than after any other minute.",
  body: `<p><b>Candles</b>: NQ above, ES below. A pixel is the same share of the expected move in both, so the taller move is the larger one for its own market; the left edge counts it from the open. The expected move was priced at the last close and runs to this session's: a gap at the open is not in these shares. <b>Lines</b>: both on one scale, the space between them shaded, with the heavier levels of each, ES's broken. The faint lines are the open and one expected move above and below it.</p><p><b>CVD</b>: contracts bought less contracts sold since the open. An estimate from one-minute bars: a whole minute counts for the side it closed on. The exchange's volume comes about ten minutes late${STATIC ? "" : "; until then it is estimated from this PC's feed, and that part of the line is fainter"}.</p><p><b>SMT</b>: one market makes a new high or low of the session and the other does not, from ${TD_NEAR} minutes before price first passed the old one to ${TD_NEAR} minutes after. It is marked only when CVD did not follow either: lower than at the high before, or higher than at the low before. Price has to come back ${TD_BACK * 100}% of the expected move before a high or low can be new again. The mark comes when the ${TD_NEAR} minutes are over, never earlier; without live prices about ten minutes later. Hollow ends: part of its volume is still estimated. When the exchange's comes the mark can go, and one that was not there can come.</p><p><b>Play</b> runs the session at a day in 40 seconds: each minute's prices, with the levels of the last five-minute mark; the timeline's slider moves this picture too. The volume is the exchange's own where it has come. On the day it came ten minutes later, so a mark can stand in the film before it stood on the screen.</p>`,
  watch: ["Which market has gone further from the open, each by its own expected move", "A new high or low in one market alone, and what its CVD did"]};

exLate("tandem");
{ // the card's inside
  const head = document.querySelector(".td > .head");
  head.insertAdjacentHTML("beforeend", `<span class="sub" id="tdSub"></span><div class="filters" id="tdKinds" role="tablist" aria-label="How both markets are drawn"><button role="tab" data-k="candles">Candles</button><button role="tab" data-k="lines">Lines</button></div><button class="btn sm" id="tdLive" type="button" hidden>Back to live</button><button class="btn ghost sm" id="tdPlay" type="button" title="The session as a film, a day in 40 seconds">Play</button><button class="btn ghost sm" id="tdPop" type="button" title="A small window with this picture, to keep beside your chart">Pop out</button>`);
  head.insertAdjacentHTML("afterend", `<p class="au-say" id="tdSay"></p><div class="hm-chart ck-hm" id="tdSet"><canvas id="tdPic" role="img" aria-label="NQ and ES on one time axis, in shares of their expected moves; the sentence above says the same"></canvas><div class="hm-msg" id="tdMsg">${TD_WAIT}</div><div class="tip hm-tip" id="tdTip"></div></div>`);
}
const tdCx = $("tdPic").getContext("2d");
// a market's minutes: the page's own where it has them, the other's asked for here once a minute while Tandem shows
function tdAsk(m){
  const g = tdGot[m] = tdGot[m] || {}; if(ckHm && ckHm._key === m){ if(g.hm !== ckHm) Object.assign(g, {hm: ckHm, at: Date.now(), bad: ""}); return g; }
  const wait = STATIC ? 3e5 : 6e4, got = (more, at) => { Object.assign(g, more, {busy: false, at}); if(data && tdOn()) tdRender(ckState()); };
  if(m !== market && !g.busy && !(Date.now() - g.at < wait)){
    g.busy = true;
    hmGet(STATIC ? `data/heatmap-${m}-1m.json` : `/api/heatmap?market=${m}&tf=1m`).then(hm => got({hm, bad: ""}, Date.now()), e => got({bad: offline(e)}, Date.now() - wait + 15e3));      // did not come: asked again in a quarter of a minute
  }
  return g;
}
const tdAt = t => hmFmt.hm12.format(new Date(t * 1000)), tdPct = v => (v => (v > 0 ? "+" : v < 0 ? "\u2212" : "") + Math.abs(v) + "%")(Math.round(v * 100)), tdNum = v => (v > 0 ? "+" : v < 0 ? "\u2212" : "") + (Math.abs(v) >= 1e4 ? num(Math.abs(v) / 1e3, 0) + "K" : num(Math.abs(v), 0));
const tdRes = m => (data.workers.find(w => w.market === m && w.result) || {}).result;
// why one market is not in the picture; "" while it is on its way
const tdNo = (m, why) => ({m, why: String(why || "").replace(/^Unavailable: |\.?( Retrying by itself)?\.$/g, "")});
// one market at time want (ms; null: now): its session's minutes, scale, CVD and levels; before the bell the last session, whole. px, pt: its price and that one's time (s; the feed's is now); ends: its last minute is in
function tdSide(m, want, k){
  const no = why => tdNo(m, why), g = tdAsk(m), at = want ?? Date.now(); drLoad(undefined, m);
  const D0 = drGot[m]; if(!D0 || !D0.steps) return no(D0 && D0.bad); const night = at < D0.open;
  if(night && STATIC) return no("this copy keeps the levels of one futures day, so the picture begins at the bell"); if(night && !D0.prev) return no("no session before this one is saved");
  if(night) drLoad(D0.prev, m); const D = night ? drGot[m + D0.prev] : D0; if(!D || !D.steps) return no(D && D.bad); if(!g.hm) return no(m === market && ckHmBad === m ? "its candles did not come" : g.bad);
  const a = D.open / 1000, z = D.z / 1000, live = want == null && !night && at < D.z, to = live ? Infinity : Math.min(at, D.z) / 1000, est = night ? [] : estBars(g.hm, m); if(night) lwPast(m, D.day);
  const heard = new Map(((livePx[m] || {}).candles || []).map(c => [c[0], c[6]])), i = g.hm.candles.findIndex(c => c[0] >= a), mins = tdMins({...g.hm, candles: i < 0 ? [] : g.hm.candles.slice(i, i + 1440)}, est.map(c => [...c, heard.get(c[0])]));
  const [seen, over] = tdCut(mins, a, z, to), run = seen.at(-1), em = tdMove(D);
  if(!run) return no("no candles of this session yet"); const o = tdOpen(seen, a); if(o == null) return no("the first minute of the session has not come");
  if(!em) return no("no calculation saved so far holds its expected move for this session");
  const feed = live && est.length > 0 && !!ckLive(m), q = live && !feed && ckNowPx(m, tdRes(m)), newer = q && q.price != null && q.t / 1000 > run[0] + 60, px = newer ? q.price : run[4];      // delayed candles: the newest price there is
  return {m, D, a, z, live, feed, seen, over, run, em, o, px, pt: newer ? q.t / 1000 : run[0] + 60, ends: mins.at(-1)[0] + 60 >= z, of: tdOf(o, em), cvd: tdCvd(over), ...tdLevels(m, D, live ? at : to * 1000, live, px, k)};
}
// its levels by weight at time t (ms), each with since when one has stood there. Of the market the page is on they are the page's own, so they stand as on the ladder
function tdLevels(m, D, t, live, px, k){
  if(m === market && !k.why && tdOwn == null && D === drGot[m] && (live || ckReplay != null && k.rpOk)) return {rows: ckWeights, asof: Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof)};
  const r = live && tdRes(m), M = r && r.mapped, x = (x => x && x.day === D.day ? x : null)(lwOf(m, D === drGot[m] ? "" : D.day)), s = M ? null : drAt(D.steps, Math.min(t, D.z - 1)); if(!M && !s) return {rows: [], asof: null};
  const lv = M ? {...(r.session && r.session.levels), ...ckRanks(M)} : {...s.levels}, asof = M ? Date.parse(r.summary.asof) : s.t, hv = x && (M ? x : t / 1000 > x.from ? lwAt(x, t / 1000) : {}).heaviest; if(hv) lv.heavy = hv.price;
  return {asof, rows: ckNearest(ckWeight(lv, M ? levelShares(M) : s.shares || {}, px, flipName(t, M ? (M.extras || {}).nearest : null)), px).map(q => ({...q, css: lcVar(q.css), tone: lcVar(q.tone), since: q.names[0] === CK_HEAVY ? hv.since * 1000 : drSince(D.steps, q.p, t) ?? Math.min(t, asof)}))};
}
// the price chart's own painters of the levels, their names and the price's tag (chart-axis.js), for each market's picture
const tdPens = Object.fromEntries(TD_M.map(m => {
  const s = () => tdNow.ok.find(s => s.m === m), over = {chart: {options: () => ({layout: {fontSize: tdNow.fs, fontFamily: tdNow.font}}), paneSize: () => ({width: tdNow.W, height: tdNow.H})}, series: {priceToCoordinate: p => s().y(p)}};
  const rows = new WeightRows(() => s().rows, t => t === Infinity ? tdNow.x1 : tdNow.x(t), () => null, teRoom), tag = new AxisTags(() => tdTags(s())); rows.attached(over); tag.attached(over); return [m, {rows, tag}];
}));
function tdTags(s){
  const {css} = tdNow, q = {p: s.px, line: s.to[4] >= s.to[1] ? css.up : css.dn, pin: true};
  return [s.live ? {...q, on: s.feed ? s.at[4] : s.px, left: s.feed ? tdLeft : "", css: css.tag, ink: css.tagInk} : {...q, css: css.ink2, weak: true}];
}
let tdInk = {};
function tdCss(){
  const key = JSON.stringify([document.documentElement.dataset, chartSet]); if(tdInk.key === key) return tdInk; const v = n => lcVar("--" + n);
  return tdInk = {key, bg: chBg(), up: chUp(), dn: chDn(), fg: cssVar("--fg-rgb"), ink: v("ink"), ink2: v("ink2"), ink3: v("ink3"), raise: v("raise"), vol: v("vol"), tag: cssVar("--tag"), tagInk: cssVar("--tag-ink"), num: cssVar("--num")};
}
// everything Tandem shows. every: the levels and the finished minutes too, not only the running one
function tdRender(k, every = true){
  const box = $("tdSet"), msg = $("tdMsg"), W0 = box.clientWidth, H0 = box.clientHeight; if(document.hidden || !tdOn() || !W0) return; if(!every && tdNow) return tdGrow();
  const want = tdOwn ?? (ckReplay != null ? ckReplay * 1000 : null); $("tdPlay").textContent = tdPlaying ? "Stop" : "Play"; $("tdLive").hidden = want == null || !!tdPlaying;
  if(!STATIC) for(const m of TD_M) if(lwDue(lwGot[m], Date.now(), lwFeed(m))) lwLoad(m);      // a tile asks for its own market's alone
  const sides = TD_M.map(m => tdSide(m, want, k)), day0 = sides.map(s => s.D ? s.D.day : "").sort().at(-1), S = sides.map(s => s.D && s.D.day !== day0 ? tdNo(s.m, drGot[s.m].bad) : s), ok = S.filter(s => s.seen), cx = tdCx;      // an answer of the day before is not compared with today's
  const none = text => { tdNow = null; tdTell(); cx.canvas.width = 0; $("tdSub").textContent = $("tdSay").textContent = $("tdSay")._was = ""; msg.hidden = false; if(text) msg.textContent = text; else msg.innerHTML = TD_WAIT; };
  if(!ok.length){ const bad = S.find(s => s.why); return none(bad && `Unavailable: ${S.every(s => s.why === bad.why) ? "" : bad.m + ", "}${bad.why}.`); }
  msg.hidden = true; const fs = parseFloat(cssVar("--fs-xs")) || 10.5, font = cssVar("--mono"), d = Math.min(2, devicePixelRatio || 1), snap = v => Math.round(v * d) / d, lines = tdKind === "lines"; cx.font = `600 ${fs}px ${font}`; const wide = t => cx.measureText(t).width;
  const {a, z, D} = ok[0], live = ok.some(s => s.live), whole = (z - a) / 60, gut = snap(wide("+100%") + 14), axis = lines ? 0 : Math.ceil(Math.max(...ok.map(s => wide(num(s.run[4], 2))))) + 20, W = W0 - gut - axis, x1 = W - teRoom(W, fs) - 26; if(x1 < 60) return none("This window is too narrow for Tandem: make it wider.");
  const span = live ? tdSpan((Date.now() / 1000 - a) / 60, whole) : whole, size = lines ? 1 : tdSize(span, x1, 5), x = t => (t - a) / (span * 60) * x1, low = H0 - Math.round(fs * 2), [H, strip] = tdRoom(H0, low, fs, lines).map(snap);
  const need = ok.map(s => tdNeed({lo: Math.min(...s.seen.map(c => s.of(c[3]))), hi: Math.max(...s.seen.map(c => s.of(c[2]))), at: s.of(s.px), levels: s.rows.map(r => s.of(r.p))})), key = [tdKind, D.day, ok.length, H, span].join(), was = tdNow && tdNow.key === key ? tdNow : null;
  const F = tdFrame(lines ? [[Math.min(...need.map(n => n[0])), Math.max(...need.map(n => n[1]))]] : need, tdPad(H, fs), was && was.F), f = was ? was.f : F.map(r => [...r]), step = size * 60;
  for(const s of S){
    s.top = lines || s.m === "NQ" ? 0 : snap(H + strip + 12); if(!s.seen) continue;
    const i = lines ? 0 : ok.indexOf(s), had = was && was.ok.find(o => o.m === s.m), c = s.run, slot = Math.floor(c[0] / step) * step, bars = s.seen.map(c => [...c.slice(0, 5), 0, c[7] ? 0 : 1]);
    s.f = f[i]; s.y = p => (s.f[1] - s.of(p)) / (s.f[1] - s.f[0]) * H; s.cands = teGroup(bars, size); s.to = s.cands.pop(); s.tail = bars.filter(b => b[0] >= slot && b[0] < c[0]); s.at = s.live && had ? had.at : [...s.to];
  }
  const [n, e] = ok, all = e ? [[n, e], [e, n]].flatMap(([X, Y]) => tdMarks(X.over, Y.over, X.em).map(q => ({...q, X, Y}))).sort((p, q) => p.seen - q.seen) : [];
  const day = new Date(D.open).toLocaleDateString("en-US", {...ET, weekday: "long"}); tdNow = {key, want, live, lines, S, ok, a, D, day, fs, font, d, gut, axis, W, H, W0, H0, x1, x, mid: lines ? t => x(t + 30) : t => x(Math.floor(t / step) * step + step / 2), low, strip, span, size, F, f, css: tdCss(), marks: all.filter(q => q.split), blind: all.filter(q => q.split == null), spots: [], names: [], lean: live && tdNow && tdNow.live && tdNow.D.day === D.day ? tdNow.lean : 0};
  // the line beside the title stays within two lines at 1366 px: the card keeps its height
  const at = [...new Set(ok.map(s => s.asof).filter(Boolean).sort().map(t => tmET(t)))], last = Math.min(Date.now() / 1000, ...ok.map(s => s.run[0] + 60)), px = Math.min(...ok.filter(s => !s.feed).map(s => s.pt)), vol = Math.min(...ok.map(s => (s.over.findLast(c => c[5] && !c[6]) || [s.over.some(c => c[5]) ? a - 60 : 0])[0])), since = tdAt(vol + 60) + " ET", old = live && overAge(Math.min(...ok.map(s => s.asof)), "levels").split(":")[0];
  const way = want != null && want < D.z ? `to ${tmET(want)} ET${want / 1000 - last < 60 ? "" : `, the last candle ${tdAt(last)}`}` : !live && ok.every(s => s.ends) ? `${day}'s session` : ok.every(s => s.feed) ? "live" : `delayed, last ${tdAt(last)} ET${px < last + 60 ? "" : `, prices of ${tdAt(px)} ET`}`, faded = ok.some(s => s.seen.some(c => c[7]));
  const much = !vol ? "no volume yet" : vol + 120 >= last ? "" : ok.some(s => s.over.some(c => c[0] > vol && !c[5])) ? `no volume since ${since}${faded ? ", faded candles estimated" : ""}` : faded ? "volume and faded candles estimated" : `volume estimated since ${since}`;
  $("tdSub").textContent = timesWhole([`${lines ? "one-minute closes" : size + "-minute candles"}, ${way}`, (at[1] ? `levels ${at[0].replace(/ .M$/, "")}\u2013${at[1]} ET` : at[0] ? `levels of ${at[0]} ET` : "no levels") + (old ? ", " + old : ""), much, (calDay(D.day) || {}).roll_week ? "roll week: part of the volume is in the other contract" : ""].filter(Boolean).join(" · "));
  $("tdSub").title = `The expected move, from the last close to this session's: ${ok.map(s => `${s.m} ${num(s.em, s.m === "NQ" ? 0 : 1)} points`).join(", ")}.`;
  tdWords(); tdClock(); tdSoon();
}
// the sentence over the picture, with the shares that stand at its left edge, then the newest mark. Where there is no room the mark is told in fewer words, then left out
function tdWords(){
  const T = tdNow, say = $("tdSay"), [n, e] = T.S.map(s => s.seen ? s.of(s.px) : null), done = (T.want == null ? !T.live : T.want >= T.D.z) && T.ok.every(s => s.ends);
  const day = T.live || etDay(new Date(T.D.open)) === etDay(new Date()) ? "" : T.day + ": ", [lead, rest, lean] = tdSay(n, e, done, T.live ? T.lean : 0, ...T.S.map(s => s.feed ? Date.now() / 1000 : s.pt)), q = T.marks.at(-1), b = T.blind.at(-1), off = T.S.find(s => !s.seen);
  const smt = off ? `${off.m} is ${off.why ? `unavailable: ${off.why}` : "loading"}.` : b && !(q && q.seen > b.seen) ? `Whether ${b.X.m}'s new ${b.up ? "high" : "low"} at ${tdAt(b.x[1][0])} was an SMT is not known: part of its volume is missing.` : q ? `SMT at ${tdAt(q.x[1][0])}, complete at ${tdAt(q.seen)}: ${tdMarkSays(q, q.X.m)}.` : `No SMT with a CVD divergence ${done ? "in this session" : "so far"}.`;
  const text = [day + lead, rest, smt, T.W0].join("|"); T.lean = lean; if(say._was === text) return; say._was = text; const brief = smt.startsWith("SMT at") ? [[rest, `SMT at ${tdAt(q.x[1][0])}: ${tdMarkSays(q, q.X.m, true)}.`]] : [];
  for(const more of [[rest, smt], ...brief, [rest], []]){ say.innerHTML = `<b>${esc(day + lead)}</b> ${esc(timesWhole(more.filter(Boolean).join(" ")))}`; if(say.scrollHeight <= say.clientHeight + 1) break; }
}
// the last trades move the running candles at once; a new minute, a feed that comes or goes, and a price past the picture's edge draw it all again
function tdGrow(){
  const T = tdNow; if(!T || !tdOn() || !T.live) return;
  for(const s of T.ok) if(s.live){
    const run = estBars(tdGot[s.m].hm, s.m).at(-1), [lo, hi] = T.F[T.lines ? 0 : T.ok.indexOf(s)], feed = !!run && !!ckLive(s.m); if(!feed && !s.feed) continue;
    if(feed !== s.feed || run[0] !== s.run[0] || s.of(run[2]) > hi || s.of(run[3]) < lo) return tdRender(ckState());
    s.run = [...run.slice(0, 5), null, 1, run[5] ? 0 : 1]; s.seen[s.seen.length - 1] = s.run; s.px = run[4]; s.to = teGroup([...s.tail, [...run.slice(0, 5), 0, run[5]]], T.size)[0];
  }
  tdWords(); tdSoon();
}
function tdClock(){ const s = tdNow && tdNow.live && tdNow.ok.find(s => s.feed), t = s ? ckLeft(tdNow.size, s.m) : ""; if(t !== tdLeft){ tdLeft = t; tdSoon(); } }
const tdSoon = () => { if(!tdRaf && tdNow){ tdThen = performance.now() - 16; tdRaf = requestAnimationFrame(tdTurn); } };
// both candles and the frames on their way to where they belong
function tdTurn(now){
  tdRaf = 0; const T = tdNow; if(!T || !tdOn()) return; const ms = now - tdThen; if(ms < 11){ tdRaf = requestAnimationFrame(tdTurn); return; }      // sixty pictures a second are enough, on a faster screen too
  tdThen = now; const k = glideBy(ms); let rest = true;
  T.f.forEach((f, i) => T.F[i].forEach((to, j) => { if(Math.abs(to - f[j]) * T.H <= .3 * (f[1] - f[0])) f[j] = to; else { f[j] += (to - f[j]) * k; rest = false; } }));
  for(const s of T.ok){ s.at = onWay(s.at, s.to, k, (s.f[1] - s.f[0]) * s.em / T.H * .3); if(!atRest(s.at, s.to)) rest = false; }
  tdPaint(); if(!rest) tdRaf = requestAnimationFrame(tdTurn);
}
function tdPaint(){
  const T = tdNow, {W0, H0, W, gut, x, x1, a, low, span, css, fs, font, d} = T, cx = tdCx, el = cx.canvas, dev = v => Math.round(v * d), hair = o => `rgba(${css.fg},${o})`, mid = v => (Math.round(v * d) + .5) / d;
  if(el.width !== dev(W0) || el.height !== dev(H0)){ el.width = dev(W0); el.height = dev(H0); }
  cx.setTransform(d, 0, 0, d, 0, 0); cx.globalAlpha = 1; cx.lineWidth = 1; cx.setLineDash([]); cx.fillStyle = css.bg; cx.fillRect(0, 0, W0, H0); cx.textBaseline = "middle"; T.spots = []; T.names = [];
  const line = (xa, ya, xz, yz) => { cx.beginPath(); cx.moveTo(xa, ya); cx.lineTo(xz, yz); cx.stroke(); }, text = (t, X, Y, color, align = "left", type = `${fs}px ${font}`) => { cx.font = type; cx.fillStyle = color; cx.textAlign = align; cx.fillText(t, X, Y); };
  const bold = `600 ${fs}px ${font}`, wide = t => { cx.font = bold; return cx.measureText(t).width; }, dash = (o, on, ...at) => { cx.strokeStyle = hair(o); cx.setLineDash(on); line(...at); cx.setLineDash([]); }, box = (...at) => { cx.fillStyle = css.raise; cx.fillRect(...at); };
  const halo = (t, X, Y, color, align) => { cx.font = bold; cx.textAlign = align; cx.strokeStyle = css.bg; cx.lineWidth = 4; cx.strokeText(t, X, Y); cx.lineWidth = 1; text(t, X, Y, color, align, bold); }, p = tdPt && tdPt.x >= gut && tdPt.x < gut + W && tdPt.y >= 0 && tdPt.y < low ? {x: tdPt.x - gut, y: tdPt.y} : null, I = {T, cx, dev, hair, mid, line, text, bold, name: `600 ${fs * 1.5}px ${css.num}`, wide, dash, box, halo, p};
  if(T.lines){ tdLines(I); if(T.strip) tdStrip(I, T.H + 6, T.ok); } else for(const s of T.S){
    if(s.seen){ tdCandles(I, s); if(T.strip) tdStrip(I, s.top + T.H + 4, [s]); } else { text(s.m, 2, s.top + fs * 1.3, css.ink, "left", I.name); text(s.why ? `${s.m} is unavailable: ${s.why}.` : `waiting for ${s.m}'s data`, gut + x1 / 2, s.top + T.H / 2, css.ink3, "center"); }
    if(s.m === "NQ"){ cx.strokeStyle = hair(.1); line(0, mid(T.H + T.strip + 8), W0, mid(T.H + T.strip + 8)); }
  }
  // one clock, and the pointer's line
  cx.strokeStyle = hair(.1); line(0, mid(low), W0, mid(low)); const every = [15, 30, 60, 120].find(m => m / span * x1 >= wide("10:30 AM") + 16) || 180; let free = 0;
  for(let t = a; t <= a + span * 60; t += 900) if(t === a || teMinute(t) % every === 0){ const X = gut + x(t), w = wide(tdAt(t)) / 2; if(X - w >= free){ text(tdAt(t), X, low + fs * 1.05, css.ink3, "center"); free = X + w + 12; } }
  if(p && p.x <= x1){ const X = mid(gut + p.x), t = tdAt(a + Math.floor(p.x / x1 * span) * 60), w = wide(t) + 12; dash(.3, [4, 4], X, 0, X, low); box(X - w / 2, low + 1, w, H0 - low - 1); text(t, X, low + fs * 1.05, css.ink, "center"); }
  tdTell();
}
// the open, and one expected move above and below it, faint. y: the height of a share
const tdEdges = ({T, mid, dash}, y) => [0, 1, -1].forEach(v => { if(y(v) > 0 && y(v) < T.H) dash(v ? .2 : .3, v ? [10, 6] : [2, 4], 0, mid(y(v)), T.x1, mid(y(v))); });
// the left edge: what share of the expected move each height is, and where each price of `tags` stands, [share, market]
function tdShares({T, text, bold, name, box, p}, y, f, tags, top){
  const {gut, H, css, fs} = T, b = gut - 7, tall = fs * 3.3, list = [...tags].sort((p, q) => q[0] - p[0]), at = tagPlaces(list.map(q => y(q[0])), tall, tall / 2, H - tall / 2), clear = Y => at.every(v => Math.abs(v - Y) > tall / 2 + fs * .8), step = tdStep(f, H, fs);
  for(let i = Math.ceil(f[0] / step); i * step <= f[1]; i++){ const Y = y(i * step); if(Y > fs * .7 && Y < H - fs * .7 && clear(Y)) text(i ? tdPct(i * step) : "open", b, top + Y + .5, css[i ? "ink3" : "ink2"], "right"); }
  list.forEach(([v, m], i) => { const Y = top + at[i], ink = css[T.lines && m === "ES" ? "ink2" : "ink"]; box(0, Y - tall / 2, gut - 2, tall); text(m, b, Y - fs * .7, ink, "right", name); text(tdPct(v), b, Y + fs * .9, ink, "right", bold); });
  if(p && p.x <= T.x1 && p.y >= top && p.y < top + H && clear(p.y - top)){ box(0, p.y - fs * .8, gut - 2, fs * 1.6); text(tdPct(f[1] - (p.y - top) / H * (f[1] - f[0])), b, p.y + .5, css.ink, "right"); }
}
const tdStep = (f, H, fs) => [.05, .1, .2, .25, .5, 1, 2].find(s => s >= (f[1] - f[0]) * fs * 2.8 / H) || 5;
// one market's own picture: its levels, its candles and its price
function tdCandles(I, s){
  const {T, cx, dev, hair, mid, line, text, dash, box, p} = I, {W, gut, axis, x1, H, css, fs, d, size, span} = T, {y} = s, pen = tdPens[s.m], pane = w => ({useMediaCoordinateSpace: f => f({context: cx, mediaSize: {width: w, height: H}})}), at = v => s.o + v * s.em;
  const step = niceStep((s.f[1] - s.f[0]) * s.em * fs * 4.5 / H), prices = []; for(let v = Math.ceil(at(s.f[0]) / step) * step; v <= at(s.f[1]); v += step) prices.push(v);
  cx.save(); cx.translate(gut, s.top); cx.save(); cx.beginPath(); cx.rect(0, 0, W, H); cx.clip();
  if(chartSet.grid !== "off"){ cx.strokeStyle = hair(.035); for(const v of prices) line(0, mid(y(v)), x1, mid(y(v))); } tdEdges(I, v => y(at(v)));
  pen.rows.draw(pane(W), pen.rows.lines);
  const wide = Math.floor(size / span * x1 * d * .7), body = Math.max(1, wide - 1 + wide % 2), wick = Math.max(1, Math.round(d)), ox = dev(gut), oy = dev(s.top); cx.save(); cx.setTransform(1, 0, 0, 1, 0, 0);      // on whole device pixels: a wick is one line, a body never a blur
  for(const c of [...s.cands, s.at]){ const m = ox + Math.floor(T.mid(c[0]) * d), top = oy + dev(y(Math.max(c[1], c[4]))), end = oy + dev(y(Math.min(c[1], c[4]))), h = oy + dev(y(c[2]));
    cx.globalAlpha = c[6] ? .75 : 1; cx.fillStyle = c[4] >= c[1] ? css.up : css.dn; cx.fillRect(m - (wick >> 1), h, wick, Math.max(1, oy + dev(y(c[3])) - h)); cx.fillRect(m - (body >> 1), top, body, Math.max(1, end - top)); }
  cx.restore(); cx.globalAlpha = 1; for(const q of T.marks) for(const [o, pts] of [[q.X, q.x], [q.Y, q.y]]) if(o === s) tdMark(I, q, pts.map(([t, v]) => [T.mid(t), y(v) - (q.up ? 5 : -5)]), s.top, o === q.X);
  pen.tag.draw(pane(W), true); pen.rows.draw(pane(W), pen.rows.words); const Y = p && p.y - s.top, over = p && p.x <= x1 && Y >= 0 && Y < H; if(over) dash(.3, [4, 4], 0, mid(Y), x1, mid(Y));
  cx.restore(); cx.strokeStyle = hair(.1); line(mid(W), 0, mid(W), H); const tag = pen.tag.layout(H)[0];
  for(const v of prices){ const h = y(v); if(h > fs * .8 && h < H - fs * .8 && !(tag && h > tag.y - fs * 1.4 && h < tag.y + tag.under + fs * 1.4)) text(num(v, 2), W + 10, h + .5, css.ink3); }
  if(over){ box(W, Y - fs * .8, axis, fs * 1.6); text(num(hmTickPx(at(s.f[1] - Y / H * (s.f[1] - s.f[0]))), 2), W + 10, Y + .5, css.ink); }
  cx.save(); cx.translate(W, 0); pen.tag.draw(pane(axis), false); cx.restore(); cx.restore(); tdShares(I, v => y(at(v)), s.f, [[s.of(s.feed ? s.at[4] : s.px), s.m]], s.top);
}
// a mark: the two highs, or lows, joined, hollow while part of its volume is estimated. named: with its name, on the side where no candle can be
function tdMark({T, cx, line, halo}, q, [a, b], top, named, ink = T.css.ink){
  const {css, fs, gut} = T; cx.strokeStyle = ink; cx.lineWidth = 1.6; line(...a, ...b); for(const [X, Y] of [a, b]){ cx.beginPath(); cx.arc(X, Y, T.H < 130 ? 2 : 3, 0, 7); cx.fillStyle = q.est ? css.bg : ink; cx.fill(); cx.stroke(); } cx.lineWidth = 1;
  if(named) halo("SMT", (a[0] + b[0]) / 2, Math.max(fs * .6, (a[1] + b[1]) / 2 - (q.up ? 1 : -1) * (fs * .5 + 6)), css.ink, "center");
  const path = new Path2D(); for(const [X, Y] of [a, b]) path.lineTo(X + gut, Y + top); T.spots.push({q, path});
}
// the CVD of the markets in `list`, from one zero, each on its own scale: fainter where its volume is estimated, broken where there is none
function tdStrip(I, top, list){
  const {T, cx, hair, mid, line, text} = I, {gut, W, x, x1, a, strip: h, css, fs, font, lines} = T, room = teRoom(W, fs), own = list.map(s => ({s, most: Math.max(1, ...s.cvd.map(q => Math.abs(q.sum))), last: s.cvd.findLast(q => q.known), none: (s.cvd.at(-1) || {none: -1}).none, color: lines ? css[s.m === "NQ" ? "ink" : "ink3"] : css.vol}));
  const all = own.flatMap(o => o.s.cvd.map(q => q.sum / o.most)), hi = Math.max(.05, ...all), lo = Math.min(-.05, ...all), y = v => 4 + (hi - v) / (hi - lo) * (h - 8);
  cx.save(); cx.translate(gut, top); cx.fillStyle = hair(.03); cx.fillRect(0, 0, x1, h); cx.strokeStyle = hair(.22); line(0, mid(y(0)), x1, mid(y(0))); cx.lineCap = "round";
  for(const {s, most, color} of own) for(const est of [false, true]){
    cx.strokeStyle = color; cx.lineWidth = 1.6; cx.globalAlpha = est ? .55 : 1; cx.beginPath(); let px = 0, py = 0, pe = 0, pt = a - 60;
    for(const q of s.cvd){ const X = x(q.t + 60), v = q.sum / most; if(q.known && q.t === pt + 60 && q.est > pe === est){ cx.moveTo(px, y(py)); cx.lineTo(X, y(v)); } [px, py, pe, pt] = [X, v, q.est, q.t]; } cx.stroke();
  }
  cx.globalAlpha = 1; cx.lineWidth = 1; cx.lineCap = "butt"; for(const {s, most} of own) for(const q of T.marks) if(q.X === s) tdMark(I, q, q.x.map(([t], i) => [x(t + 60), y(q.cvd[i] / most)]), top);
  const has = own.filter(o => o.last), none = Math.max(...own.map(o => o.none)), when = has.length && tdAt(Math.min(...has.map(o => o.last.t)) + 60), said = has.map(o => (lines ? o.s.m + " " : "") + tdNum(o.last.sum)).join(", ");
  const say = (Y, color, ...t) => { cx.font = `${fs}px ${font}`; text(wtFit(t, s => cx.measureText(s).width, room - 4), W - room, h / 2 + fs * Y, color); }; text("CVD", -7, h / 2, css.ink2, "right");
  if(has.length) say(-.7, css.ink, `${said}, to ${when} ET`, `${said}, ${when}`, said); else say(-.7, css.ink2, "unavailable");
  say(.75, css.ink3, ...(none ? [none < 0 ? "no finished minute yet" : `${none} min without volume`] : [`estimate${lines ? ", each on its own scale" : " from one-minute bars"}`, `estimate, ${lines ? "own scales" : "1-minute bars"}`, "estimate"])); cx.restore();
}
// both closes on one scale, the space between them shaded, and the heavier levels of each, ES's broken
function tdLines(I){
  const {T, cx, hair, mid, line, text, bold, wide, dash, halo, p} = I, {gut, W, x, x1, H, css, fs, f: [f], ok} = T, y = v => (f[1] - v) / (f[1] - f[0]) * H, ink = s => css[s.m === "NQ" ? "ink" : "ink3"], step = tdStep(f, H, fs), room = teRoom(W, fs), x0 = W - room, h = fs * 1.6;
  cx.save(); cx.translate(gut, 0); cx.beginPath(); cx.rect(0, 0, W, H); cx.clip(); if(chartSet.grid !== "off"){ cx.strokeStyle = hair(.035); for(let i = Math.ceil(f[0] / step); i * step <= f[1]; i++) line(0, mid(y(i * step)), x1, mid(y(i * step))); } tdEdges(I, y);
  const rows = ok.flatMap(s => s.rows.filter(r => r.share >= 10 || r.names.some(n => /^(CW|PW|ZG)$/.test(n))).map(r => ({s, r, at: s.y(r.p)}))).filter(q => q.at >= 0 && q.at <= H).sort((a, b) => (b.r.share ?? 9) - (a.r.share ?? 9)).slice(0, Math.floor(H / h)).sort((a, b) => a.at - b.at);
  for(const {s, r, at} of rows) if(r.line !== false && r.since !== undefined){ const q = Math.min(x1 - 14, r.since == null ? 0 : Math.max(0, x(r.since / 1000))); cx.strokeStyle = r.css; cx.globalAlpha = .62; cx.lineWidth = Math.min(3, wtLine(r.share)); cx.setLineDash(s.m === "ES" ? [7, 5] : []); line(q, mid(at), x1 + 4, mid(at)); } cx.setLineDash([]); cx.globalAlpha = 1; cx.lineWidth = 1;
  const pts = ok.map(s => s.seen.map(c => [c[0], x(c[0] + 30), y(s.of(c === s.seen.at(-1) ? s.at[4] : c[4]))]));
  if(ok.length > 1){ const E = new Map(pts[1].map(q => [q[0], q])); cx.fillStyle = hair(.08); cx.beginPath(); pts[0].forEach((q, i) => { const o = pts[0][i - 1], u = o && E.get(o[0]), v = E.get(q[0]); if(u && v && q[0] - o[0] === 60){ cx.moveTo(o[1], o[2]); for(const e of [q, v, u]) cx.lineTo(e[1], e[2]); } }); cx.fill(); }
  cx.lineJoin = "round"; for(const i of [...ok.keys()].reverse()){ cx.strokeStyle = ink(ok[i]); cx.lineWidth = ok[i].m === "NQ" ? 2 : 1.8; cx.beginPath(); let was = -1; for(const [t, X, Y] of pts[i]){ cx[t - was === 60 ? "lineTo" : "moveTo"](X, Y); was = t; } cx.stroke(); } cx.lineWidth = 1; cx.lineJoin = "miter";
  for(const q of T.marks) for(const [s, two] of [[q.X, q.x], [q.Y, q.y]]) tdMark(I, q, two.map(([t, v]) => [T.mid(t), s.y(v) - (q.up ? 5 : -5)]), 0, s === q.X, ink(s));
  const ends = ok.map((s, i) => ({s, e: pts[i].at(-1)})).sort((a, b) => a.e[2] - b.e[2]), ey = tagPlaces(ends.map(q => q.e[2]), fs * 1.3, fs * .7, H - fs * .7); ends.forEach(({s, e}, i) => halo(s.m, e[1] + 7, ey[i], ink(s), "left"));
  // one column names them, the highest first: whose, price, name and share
  const places = tagPlaces(rows.map(q => q.at), h, h / 2, H - h / 2), xp = x0 + wide("NQ") + fs * .7 + Math.max(0, ...rows.map(q => wide(num(q.r.p, 0))));
  rows.forEach(({s, r, at}, i) => { const Y = places[i] + .5; cx.strokeStyle = r.css; cx.globalAlpha = .5; cx.beginPath(); cx.moveTo(x1 + 4, mid(at)); cx.lineTo(x0 - 9, Y); cx.lineTo(x0 - 4, Y); cx.stroke(); cx.globalAlpha = 1;
    text(s.m, x0, Y, ink(s), "left", bold); text(num(r.p, 0), xp, Y, r.css, "right", bold); text(r.share == null ? "" : wtPct(r.share), W - 4, Y, css.ink3, "right"); text(wtFit(r.says, t => cx.measureText(t).width, W - 4 - wide("100%") - xp - fs), xp + fs * .7, Y, css[r.share >= 10 ? "ink" : "ink2"]); T.names.push({s, r, y: places[i], h}); });
  if(p && p.x <= x1 && p.y < H) dash(.3, [4, 4], 0, mid(p.y), x1, mid(p.y));
  cx.restore(); tdShares(I, y, f, ok.map(s => [s.of(s.feed ? s.at[4] : s.px), s.m]), 0);
}
// what stands under the pointer: a mark, a level, else that minute in both markets
function tdTell(){
  const tip = $("tdTip"), T = tdNow, p = tdPt; if(!T || !p || p.x < T.gut || p.x > T.gut + T.W || p.y > T.low) return tip.classList.remove("on");
  const X = p.x - T.gut, soft = t => `<br><span class="c-ink3">${t}</span>`; tdCx.lineWidth = 12; const m = T.spots.find(s => tdCx.isPointInStroke(s.path, p.x * T.d, p.y * T.d));
  const s = T.lines ? null : T.ok.find(s => p.y >= s.top && p.y < s.top + T.H), row = m ? null : T.lines ? T.names.find(q => X >= T.W - teRoom(T.W, T.fs) - 6 && Math.abs(p.y - q.y) <= q.h / 2) : s && (r => r && {s, r})(tdPens[s.m].rows.at({x: X, y: p.y - s.top})); let html = "";
  if(m){ const q = m.q, [x, y] = [q.X.m, q.Y.m]; html = `<b>SMT, ${tdAt(q.x[1][0])} ET</b>: ${tdMarkSays(q, x)}.${soft(`The ${TD_NEAR} minutes for ${y} were over at ${tdAt(q.seen)} ET.${q.est ? " Part of its volume is still estimated: the mark can go when the exchange's comes." : ""} It describes what happened, it is no forecast.`)}`; }
  else if(row){ const {s, r} = row; html = r.fold ? ckTell(r) : `<b>${s.m} ${num(r.p, 2)}</b> · ${esc(r.says[0])}${soft([r.share == null ? "" : `${wtPct(r.share)} of the first expiry's modeled net gamma${ckAvg(s.asof)}`, r.since ? `A level has stood here since ${tmET(r.since)} ET.` : r.since === null ? "A level has stood here since before the futures reopened." : ""].filter(Boolean).join("<br>"))}`; }
  else if(X <= T.x1){
    const t = T.a + Math.floor(X / T.x1 * T.span / T.size) * T.size * 60, end = t + T.size * 60, got = T.ok.map(s => ({s, c: [...s.cands, s.to].find(c => c[0] === t), q: s.cvd.findLast(q => q.t < end)})).filter(g => g.c);
    if(got.length) html = `<b>${T.size > 1 ? `${tdAt(t)} to ${tdAt(end)}` : tdAt(t)} ET</b>${got.map(({s: o, c}) => `<br><b>${o.m}</b> ${num(c[4], 2)}, ${tdPct(o.of(c[4]))}${o === s ? `<br>open ${num(c[1], 2)} · high ${num(c[2], 2)}<br>low ${num(c[3], 2)}` : ""}`).join("")}${soft(`CVD ${got.map(({s: o, q}) => `${o.m} ${q && q.known ? tdNum(q.sum) : "unavailable"}`).join(", ")}, estimated${got.some(g => g.q && g.q.none) ? ", minutes without volume left out" : ""}`)}`;
  }
  if(!html) return tip.classList.remove("on"); tip.innerHTML = html; tipBeside(tip, $("tdSet"), p, T.gut + (row ? T.W : T.x1));
}
// the session as a film, minute by minute: from the time on show when that is inside it, else from the bell
function tdPlay(on = !tdPlaying){
  cancelAnimationFrame(tdPlaying); tdPlaying = 0; if(!on || !tdNow) return;
  const {a, D} = tdNow, end = Math.min(Date.now(), D.z), k = ckState(), from = tdNow.want; let last = performance.now(), t = from > a * 1000 && from < end - 6e4 ? from : a * 1000 + 6e4;
  const run = n => { if(!tdOn()) return tdFree(); t += (n - last) * (D.z - D.open) / 40e3; last = n; if(t >= end){ tdFree(); return tdRender(ckState()); } tdPlaying = requestAnimationFrame(run); const at = t - t % 6e4; if(at !== tdOwn){ tdOwn = at; tdRender(k); } };
  tdPlaying = requestAnimationFrame(run);
}
const tdFree = () => { tdPlay(false); tdOwn = null; };      // back to the page's own time
function tdShow(kind){ store.set("gex.tandem.kind", tdKind = kind); tfMark("tdKinds", kind); if(!tdOn()) ckSetView("tandem"); else if(data) tdRender(ckState()); }
tfMark("tdKinds", tdKind); $("tdKinds").onclick = e => { const b = e.target.closest("button"); if(b) tdShow(b.dataset.k); };
$("tdPlay").onclick = () => { tdPlay(); if(data) tdRender(ckState()); };
$("tdLive").onclick = () => { drFree(); ckReplay = null; renderCockpit(); };
$("tdPop").onclick = () => ckPop("cockpit.tandem", "Tandem", 760, 600);
$("tdSet").addEventListener("pointermove", e => { const r = $("tdPic").getBoundingClientRect(); tdPt = {x: e.clientX - r.left, y: e.clientY - r.top}; tdSoon(); });
$("tdSet").addEventListener("pointerleave", () => { tdPt = null; tdSoon(); });
new ResizeObserver(() => { if(tdOn() && data) tdRender(ckState()); }).observe($("tdSet"));
document.addEventListener("visibilitychange", () => { if(!document.hidden && tdOn() && data) tdRender(ckState()); });
