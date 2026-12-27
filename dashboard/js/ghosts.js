// The Cockpit's card "Today against the sessions before": today's way and its range beside the last sessions', each in the move its own
// 9:30 plan had priced (gexpro/ghosts.py, this PC only).

// ---------- ghosts: the numbers. The same few functions for today and for every session before it; tools/verify_ghosts.py runs them in node and
// counts again from the files. A session: {session, close_min, open, unit: its priced move in points, bars: [[minute, high, low, close]]}
const GHO_FEW = 5, GHO_LATE = 20;         // fewer sessions than this have no usual path; minutes after the close until its last free bars are in
// where it stood after each of its minutes, in priced moves: w, the price from its open; r, its high from its low. Both begin at 0 and
// stand still where a minute has no bar
function ghoPath(s){
  const w = [0], r = [0]; let hi = -Infinity, lo = Infinity, c = s.open, i = 0;
  for(let k = 1; k <= s.close_min; k++){
    for(; i < s.bars.length && s.bars[i][0] < k; i++){ const b = s.bars[i]; hi = Math.max(hi, b[1]); lo = Math.min(lo, b[2]); c = b[3]; }
    w.push((c - s.open) / s.unit); r.push(i ? (hi - lo) / s.unit : 0);
  }
  return {...s, w, r};
}
const ghoAt = (xs, k) => xs[Math.min(k, xs.length - 1)];       // after k minutes; a session over by then (a half day) keeps its last
// the quarter, the half and the three-quarter mark of some numbers, read between two of them where it falls there
const ghoMarks = xs => { const s = [...xs].sort((a, b) => a - b); return [.25, .5, .75].map(p => { const i = p * (s.length - 1), j = Math.floor(i); return s[j] + (i - j) * ((s[j + 1] ?? s[j]) - s[j]); }); };
// the first minute of its high and of its low among its first k: {hi: [minute, price], lo: [minute, price]}
function ghoEnds(s, k){ let hi = null, lo = null; for(const b of s.bars){ if(b[0] >= k) break; if(!hi || b[1] > hi[1]) hi = [b[0], b[1]]; if(!lo || b[2] < lo[1]) lo = [b[0], b[2]]; } return {hi, lo}; }
// a session's bars from the page's own 1-minute candles [unix s, open, high, low, close]: the minutes that are over by `now` (unix s).
// est: the estimated ones after the last free one, and how many of them it has
function ghoDay(day, cs, est, now){
  const o = Date.parse(day.open) / 1000, n = Math.round((Date.parse(day.close) / 1000 - o) / 60), mn = c => Math.floor((c[0] - o) / 60);
  const own = xs => xs.filter(c => mn(c) >= 0 && mn(c) < n && o + 60 * (mn(c) + 1) <= now), more = own(est), all = [...own(cs), ...more];
  return {session: day.date, close_min: n, early: n < 390, open: all.length && mn(all[0]) === 0 ? all[0][1] : null, bars: all.map(c => [mn(c), c[2], c[3], c[4]]), est: more.length};
}
// whose session it is at `at` (ms), how many of its minutes are gone (k), and where it stands among the sessions before it: its range so far (r), how many had
// gone further by the same minute (more), and the marks of all of them then. ans: the server's answer, its sessions through ghoPath; unit: the page's own
// priced move, for a session whose plan is not frozen yet
function ghoState(ans, at, cal, cs, est, unit){
  const day = sessionOf(at, cal); if(!day) return {no: "session times unavailable", before: []};
  const saved = ans.sessions.find(s => s.session === day.date), before = ans.sessions.filter(s => s.session < day.date).slice(0, ans.most);
  const plan = saved || (ans.open && ans.open.session === day.date ? ans.open : {}), me = {...plan, ...saved || ghoDay(day, cs, est, at / 1000), unit: plan.unit || unit};
  const n = me.close_min, last = me.bars.length ? me.bars[me.bars.length - 1][0] + 1 : 0, gone = Math.floor((at - Date.parse(day.open)) / 60000);
  const k = gone >= n + GHO_LATE ? n : Math.min(n, gone, last);
  const no = !k ? "no 1-minute bar yet" : me.open == null ? "no 1-minute bar at its open" : !me.unit ? "no priced move yet" : "", st = {day, before, k, over: k >= n, no};
  if(no) return {...st, marks: before.length >= GHO_FEW ? ghoMarks(before.map(s => ghoAt(s.r, s.close_min))) : null};
  const mine = saved || ghoPath(me), r = ghoAt(mine.r, k), by = before.map(s => ghoAt(s.r, k));
  return {...st, me: mine, r, more: by.filter(x => x > r).length, marks: by.length >= GHO_FEW ? ghoMarks(by) : null};
}
// small, ordinary or big: under, inside or over the middle half of the sessions before at the same minute
const ghoSize = st => !st.marks || st.r == null ? "" : st.r < st.marks[0] ? "small" : st.r > st.marks[2] ? "big" : "ordinary";
const ghoTime = (st, m) => etTime(Date.parse(st.day.open) + m * 60000);
// the card's sentence. today: the session is this day's
function ghoSays(st, today){
  const n = st.before.length, name = st.day && dayName(st.day.date), size = ghoSize(st), day = size === "ordinary" ? "an ordinary day" : `a ${size} day`, x = num(st.r, 2) + " of the priced move";
  if(st.no) return `${st.day ? today ? "Today" : name : "Unavailable"}: ${st.no}.${st.marks ? ` Half of the ${n} sessions before went ${num(st.marks[0], 2)} to ${num(st.marks[2], 2)} of their priced move from high to low.` : ""}`;
  const lead = !st.over ? `${size ? day + " so far: " : ""}by ${ghoTime(st, st.k)} ET the range is ${x}` : today ? `${size ? day + ": " : ""}the range is ${x}` : size ? `${name} was ${day}: its range was ${x}` : `on ${name} the range was ${x}`;
  return lead[0].toUpperCase() + lead.slice(1) + (n < 2 ? `. There is ${n ? "only one" : "no"} session before it to compare with yet.`
    : `, and ${st.more === 0 ? "none of the " + n : st.more === n ? "all " + n : `${st.more} of the ${n}`} sessions before${st.over && !today ? " it" : ""} ${st.over ? "went further" : "had gone further by then"}.`);
}
// one session in a line: how far it went, where it ended, when its high and its low came, its regime at 9:30 and the points one priced move was
function ghoNote(s, st, today, names, reg){
  const me = st.me === s, k = me ? st.k : s.close_min, e = ghoEnds(s, k), t = b => esc(ghoTime(st, b[0])), w = ghoAt(s.w, k), over = !me || st.over, by = !me && !st.over && !st.no;
  return `<b>${me && today ? "Today" : esc(dayName(s.session))}${s.early ? ", a half day" : ""}:</b> ${me ? "" : `${num(ghoAt(s.r, k), 2)} from high to low${by ? `, ${num(ghoAt(s.r, st.k), 2)} by ${esc(ghoTime(st, st.k))}` : ""}; `}${over ? "closed" : "now"} ${
    Math.abs(w) < .005 ? "at its open" : `${num(Math.abs(w), 2)} ${w > 0 ? "above" : "below"} its open`}, high ${t(e.hi)}, low ${t(e.lo)}. ${reg ? `${reg[0].toUpperCase() + reg.slice(1)} ${me && !over ? "now" : "at 9:30"} (modeled). ` : ""}One priced move: ${num(s.unit, 0)} points${
    s.source ? ` (${esc(names[s.source] || s.source)}${s.rebuilt ? ", rebuilt" : ""}${s.roll ? "; roll week" : ""})` : ""}.`;
}

// ---------- ghosts: the card
const gho = {};                           // market -> {ans: the server's answer, bad: why the last try failed, next: when to ask again (ms)}
let ghoDrawn = "", ghoNow = null;         // what the drawing stands for, and its parts (for pointing at them)
async function ghoLoad(m){                // again every 5 minutes: a session joins the others after its close, a plan is frozen at about 10:00 AM ET
  const g = gho[m] || (gho[m] = {ans: null, bad: "", next: 0});
  if(Date.now() < g.next) return;
  g.next = Date.now() + 300000;
  try { const a = await okJson(await fetchFresh(`/api/ghosts?market=${m}`)); a.sessions = a.sessions.map(ghoPath); g.ans = a; g.bad = ""; }
  catch(e){ g.bad = offline(e); g.next = Date.now() + 30000; }
  if(m === market && page === "cockpit"){ ghoDraw(); settle(); }
}
// the middle half and the median of the sessions before, every 5 minutes: [[minute, quarter, half, three quarters]]
const ghoUsual = before => before.length < GHO_FEW ? [] : Array.from({length: 79}, (_, i) => [i * 5, ...ghoMarks(before.map(s => ghoAt(s.r, i * 5)))]);
// one drawing in its svg, as large as it stands there. key: "w" the way, "r" the range so far; from lo to hi priced moves, the session's 390 minutes across
function ghoPlot(svg, key, st, lo, hi, tone){
  const W = svg.clientWidth, H = svg.clientHeight, L = 24, R = 52, T = 8, B = 20, X = m => +(L + m / 390 * (W - L - R)).toFixed(1), Y = v => +(T + (hi - v) / (hi - lo) * (H - T - B)).toFixed(1);
  const line = (s, a, b, step) => { const ms = []; for(let m = a; m < b; m += step) ms.push(m); return "M" + [...ms, b].map(m => `${X(m)} ${Y(s[key][m])}`).join("L"); };
  const cut = st.no || st.over ? 390 : st.k, N = st.before.length, age = (i, a, b) => +(a + (b - a) * i / Math.max(1, N - 1)).toFixed(2), ticks = [], o = Date.parse(st.day.open) / 1000;
  for(let v = Math.ceil(lo * 2) / 2; v <= hi; v += .5) if(key === "r" || v % 1 === 0) ticks.push(v);
  const hrs = [30, 90, 150, 210, 270, 330, 390].filter((m, i) => (W > 460 || i % 2 === 0) && (st.no || st.over || Math.abs(X(m) - X(cut)) > 46));
  let g = `<defs><linearGradient id="gho4${key}" x1="0" x2="0" y1="0" y2="1">${key === "w" ? `<stop class="s1" offset="0"/><stop class="s0" offset=".5"/><stop class="s1" offset="1"/>` : `<stop class="t1 ${tone}" offset="0"/><stop class="t0 ${tone}" offset="1"/>`}</linearGradient><clipPath id="gho1${key}"><rect width="${X(cut)}" height="${H}"/></clipPath><clipPath id="gho2${key}"><rect x="${X(cut)}" width="${W}" height="${H}"/></clipPath>
    <g id="gho3${key}" class="gho-gs">${st.before.map((s, i) => `<path data-d="${s.session}" d="${line(s, 0, s.close_min, 5)}" opacity="${age(i, .8, .18)}" stroke-width="${age(i, 1.6, .9)}"/>`).reverse().join("")}</g></defs>`;
  if(key === "w") g += `<rect fill="url(#gho4w)" x="${L}" y="${Y(1)}" width="${W - L - R}" height="${Y(-1) - Y(1)}"/>`;
  else { const u = ghoUsual(st.before), side = j => u.map(p => `${X(p[0])} ${Y(p[j])}`); if(u.length) g += `<path class="us" d="M${side(1).join("L")}L${side(3).reverse().join("L")}Z"/><path class="md" d="M${side(2).join("L")}"/>`; }
  g += ticks.map(v => `<line class="${Math.abs(v) === 1 ? "one" : v ? "ax" : "ax z"}" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 6}" y="${Y(v) + 3.5}" text-anchor="end">${key === "w" && v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}</text>`).join("")
    + hrs.map(m => `<text x="${X(m)}" y="${H - 5}" text-anchor="middle">${esc(ckHr(o + m * 60))}</text>`).join("")
    + `<g class="gs"><use href="#gho3${key}" clip-path="url(#gho1${key})"/><use href="#gho3${key}" clip-path="url(#gho2${key})" opacity=".3"/>${st.before.map((s, i) => { const m = Math.min(cut, s.close_min); return `<circle cx="${X(m)}" cy="${Y(s[key][m])}" r="2" opacity="${age(i, .95, .4)}"/>`; }).join("")}</g>`;
  if(st.me){
    const s = st.me, k = st.k, a = k - (s.est || 0), e = ghoEnds(s, k), v = p => Y((p - s.open) / s.unit), y = Y(s[key][k]), x = X(k), b = x + 13;
    if(!st.over) g += `<line class="nw" x1="${x}" x2="${x}" y1="${T}" y2="${H - B + 5}"/><text class="nt" x="${x}" y="${H - 5}" text-anchor="middle">${esc(ghoTime(st, k))}</text>`;
    if(key === "r") g += `<path fill="url(#gho4r)" d="${line(s, 0, k, 1)}V${Y(0)}H${L}Z"/>`;
    g += `<path class="me ${tone}" d="${line(s, 0, Math.max(a, 1), 1)}"/>${s.est ? `<path class="me est ${tone}" d="${line(s, Math.max(a, 1), k, 1)}"/>` : ""}<circle class="dot ${tone}" cx="${x}" cy="${y}" r="5"/>`;
    g += key === "w" ? `<path class="br" d="M${b - 4} ${v(e.hi[1])}h8M${b} ${v(e.hi[1])}V${v(e.lo[1])}M${b - 4} ${v(e.lo[1])}h8"/><text class="v" x="${b + 8}" y="${(v(e.hi[1]) + v(e.lo[1])) / 2 + 5}">${num(st.r, 2)}</text>`
      : `<text class="v" x="${x + 11}" y="${y + 5}">${num(st.r, 2)}</text>`;
  }
  svg.innerHTML = g + `<path class="pk" d=""/><g class="pd"></g>`;
  return {key, X, Y, minute: x => Math.round((x - L) / (W - L - R) * 390)};
}
function ghoDraw(){
  const box = $("ckGho"), wide = box.clientWidth;
  if(STATIC || !wide || !data) return;
  ["NQ", "ES"].forEach(ghoLoad);                             // both: the other market is there when it is asked for
  const g = gho[market], cal = data.calendar, at = ckReplay != null ? ckReplay * 1000 : Date.now(), have = ckHm && ckHm._key === market;
  if(!g.ans){ if(g.bad || !ghoDrawn.startsWith(market)){ ghoDrawn = ""; box.innerHTML = g.bad ? `<div class="expl">${esc(g.bad)}</div>` : `<div class="skeleton">Loading</div>`; } return; }
  const k = ckState(), em = k.M && (k.M.extras || {}).expected_move || {}, day = sessionOf(at, cal), runs = !!day && at < Date.parse(day.close), today = !!day && day.date === etDay(new Date());
  const st = ghoState(g.ans, at, cal, have ? ckHm.candles : [], ckEst(ckHm), runs && !emWindow(em) ? em.daily_points_fut ?? em.daily_points : null);
  if(st.no && !have && ckHmBad !== market) return;           // its bars are on their way
  // today in the regime on the banner, a session that is over in its 9:30 plan's
  const reg = runs ? ckReplay != null ? k.rpOk && k.lv.regime : k.lv.regime || (k.M || {}).regime : (st.me || {}).regime, tone = {POSITIVE: "pos", NEGATIVE: "neg"}[reg] || "";
  const sig = market + JSON.stringify([wide, st.day && st.day.date, st.k, st.no, st.me && [st.me.unit, st.me.est, st.me.bars.length], reg, today, ckReplay != null, g.bad, st.before.map(s => s.session)]);
  if(sig === ghoDrawn) return;
  ghoDrawn = sig;
  const cut = st.no || st.over ? 390 : st.k, by = st.no || st.over ? "" : ` by ${ghoTime(st, cut)} ET`, all = [...st.before, ...(st.me ? [st.me] : [])], n = st.before.length;
  const top = Math.max(1.2, ...all.map(s => ghoAt(s.r, s === st.me ? st.k : 390))) * 1.04, ws = all.flatMap(s => s === st.me ? s.w.slice(0, st.k + 1) : s.w), end = st.me ? Object.values(ghoEnds(st.me, st.k)).map(b => (b[1] - st.me.open) / st.me.unit) : [];
  const rows = all.map(s => ({s, x: ghoAt(s.r, s === st.me ? st.k : cut), z: ghoAt(s.r, s === st.me ? st.k : 390)})).sort((a, b) => b.x - a.x), pc = x => (x / top * 100).toFixed(1) + "%", src = {}, held = box.contains(document.activeElement) && document.activeElement.dataset.d;
  st.before.forEach(s => { src[s.source] = (src[s.source] || 0) + 1; });
  const old = st.before.filter(s => s.rebuilt).length;
  $("ckGhoSub").innerHTML = st.day ? `${ckReplay != null && runs ? "replay at" : "as of"} ${esc(st.no || st.over ? tmET(Date.parse(day.close) < at ? Date.parse(day.close) : at) : tmET(Date.parse(day.open) + cut * 60000))} ET${st.me && st.me.est ? `, the last ${st.me.est} minutes estimated from ${CK_ETF[market]}` : ""}${g.bad ? " · " + oldCopy(g.bad) : ""}` : "";
  box.innerHTML = `<p class="gho-h">${esc(ghoSays(st, today))}</p><p class="gho-n" id="ckGhoN"></p>
    <div class="gho-g"><figure class="gho-w"><figcaption><b>Way from the open</b><span><i class="sw ln3 ${tone || "ink"}"></i>${st.no ? "" : today ? "today" : esc(dayName(st.day.date))}</span><span><i class="sw ln ink3"></i>the ${n} before, newest clearest</span><span><i class="sw gho-em"></i>one priced move each way</span></figcaption>
        <svg class="gho-v" data-k="w" role="img" aria-label="The price from its open, in priced moves, beside the sessions before"></svg></figure>
      <figure class="gho-f"><figcaption><b>Range so far</b>${n < GHO_FEW ? "" : `<span><i class="sw gho-us"></i>middle half of the ${n}</span><span><i class="sw gho-md"></i>median</span>`}</figcaption>
        <svg class="gho-v" data-k="r" role="img" aria-label="High minus low so far, in priced moves, beside the sessions before"></svg></figure>
      <div class="gho-l" role="group" aria-label="Each session's range in priced moves, widest first"><div class="gho-lh"><b>High to low${esc(by)}</b></div>
        ${rows.map(({s, x, z}, i) => `<button type="button" class="gho-r${s === st.me ? " me" : ""}" data-d="${s.session}" tabindex="${i ? -1 : 0}" aria-describedby="ckGhoN"><span>${s === st.me && today ? "Today" : esc(sday(s.session))}${s.early ? " half" : ""}</span><i class="${{POSITIVE: "pos", NEGATIVE: "neg"}[s === st.me ? reg : s.regime] || ""}"></i><svg aria-hidden="true"><rect class="z" y="4" width="${pc(z)}" height="6"/><rect class="x ${s === st.me ? tone : ""}" y="4" width="${pc(x)}" height="6"/><line x1="${pc(1)}" x2="${pc(1)}" y1="0" y2="100%"/></svg><b>${num(x, 2)}</b></button>`).join("")}<div class="gho-r"><span></span><i></i><svg aria-hidden="true">${[0, 1, 2, 3].filter(v => v < top).map(v => `<text x="${pc(v)}" y="11" text-anchor="${v ? "middle" : "start"}">${v}</text>`).join("")}</svg></div></div></div>
    <p class="gho-t"><span>${n ? `${n} session${n === 1 ? "" : "s"}, ${esc(sday(st.before[n - 1].session))} to ${esc(sday(st.before[0].session))}. Their priced moves: ${Object.entries(src).map(([s, c]) => `${c} from the ${esc(g.ans.names[s] || s)}`).join(", ")}${old ? ` (${old} rebuilt)` : ""}.` : ""}${g.ans.left_out.length ? ` Left out: ${g.ans.left_out.map(x => `${esc(sday(x.session))} (${esc(x.why)})`).join(", ")}.` : ""}</span><span class="gho-k">${by ? `<i class="sw gho-pale"></i>by the close ` : ""}<i class="pos"></i>positive <i class="neg"></i>negative gamma at 9:30, modeled</span></p>`;
  if(!st.day) return;
  const [a, b] = box.querySelectorAll(".gho-v");
  ghoNow = {st, today, names: g.ans.names, reg, pick: undefined, plots: [ghoPlot(a, "w", st, Math.min(-1.15, ...ws, ...end) - .06, Math.max(1.15, ...ws, ...end) + .06, tone), ghoPlot(b, "r", st, 0, top, tone)]};
  const f = held && box.querySelector(`[data-d="${held}"]`); if(f) f.focus({preventScroll: true});
  ghoShow(f ? held : null);
}
// brings one session forward: its line on top of the others with its high and its low, its row, and what it was in a line; null: the one looked at itself
function ghoShow(d){
  const G = ghoNow, box = $("ckGho"); if(!G || G.pick === d) return;
  G.pick = d; const s = d && G.st.before.find(x => x.session === d);
  box.querySelectorAll(".gho-r").forEach(r => r.classList.toggle("on", !!s && r.dataset.d === d));
  box.querySelectorAll(".gho-v").forEach((v, i) => { const p = s && v.querySelector(`defs [data-d="${d}"]`), {key, X, Y} = G.plots[i], e = s && ghoEnds(s, s.close_min);
    v.classList.toggle("on", !!s); v.querySelector(".pk").setAttribute("d", p ? p.getAttribute("d") : "");
    v.querySelector(".pd").innerHTML = !s ? "" : key === "w" ? [e.hi, e.lo].map(b => `<circle cx="${X(b[0] + .5)}" cy="${Y((b[1] - s.open) / s.unit)}" r="3"/>`).join("") + `<text x="${X(s.close_min) + 7}" y="${Y(ghoAt(s.w, 390)) + 4}">${esc(sday(d))}</text>`
      : `<circle cx="${X(s.close_min)}" cy="${Y(ghoAt(s.r, 390))}" r="3"/><text x="${X(s.close_min) + 7}" y="${Y(ghoAt(s.r, 390)) + 4}">${num(ghoAt(s.r, 390), 2)}</text>`; });
  const x = s || G.st.me; $("ckGhoN").innerHTML = x ? ghoNote(x, G.st, G.today, G.names, regWord(s ? s.regime : G.reg)) : "";
}
// pointing at a row, or near a line, brings that session forward; in the list the keyboard does the same: one Tab stop, then the arrow keys
(box => {
  const near = (v, e) => { const G = ghoNow, r = v.getBoundingClientRect(), {key, Y, minute} = G.plots[v.dataset.k === "w" ? 0 : 1], m = Math.max(0, Math.min(390, minute(e.clientX - r.left))), y = e.clientY - r.top;
    let best = null, d = 14; for(const s of [G.st.me, ...G.st.before]){ if(!s || m > (s === G.st.me ? G.st.k : s.close_min)) continue; const q = Math.abs(Y(s[key][m]) - y); if(q < d){ d = q; best = s; } }
    return best && best !== G.st.me ? best.session : null; };
  const held = () => { const f = document.activeElement; return box.contains(f) && f.dataset.d || null; };
  box.addEventListener("pointermove", e => { if(!ghoNow) return; const r = e.target.closest(".gho-r"), v = e.target.closest(".gho-v"); ghoShow(r ? r.dataset.d : v && near(v, e) || held()); });
  box.addEventListener("pointerleave", () => ghoShow(held()));
  box.addEventListener("focusin", e => { if(e.target.dataset.d) ghoShow(e.target.dataset.d); });
  box.addEventListener("focusout", () => ghoShow(null));
  box.addEventListener("keydown", e => { const rs = [...box.querySelectorAll(".gho-r")], i = rs.indexOf(e.target), to = {ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: rs.length - 1}[e.key];
    if(i < 0 || to == null || !rs[to]) return; e.preventDefault(); rs.forEach((r, j) => { r.tabIndex = j === to ? 0 : -1; }); rs[to].focus(); });
})($("ckGho"));
if(STATIC){ $("ckGho").innerHTML = `<div class="expl">Not on this site: some of its priced moves come from quotes that stay on INTRAQ's own PC.</div>`; loosen($("ckGho").closest(".card")); }
