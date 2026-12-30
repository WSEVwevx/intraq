// Director, in the place of the Cockpit's price chart (owner, 27 Dec 2026). It films the futures day by itself. Price between levels: a wide shot.
// Price at a level: the picture goes close, brings that level out and dims the rest. A level that moves: where it stood, where it stands, what
// moved it. Every shot stays below as a picture. The buttons along the card's edge put the price chart or Telescope there (ckSetView).

// ---------- Director: the story, cut from what was known in each minute (nothing of the page in here: tests/test_director.py runs it in node)
const DR_MIN = 60e3, DR_KEYS = {CW: ["Call wall", "call"], PW: ["Put wall", "put"], C1: ["C1", "call"], P1: ["P1", "put"], ZG: ["Zero gamma", "mid"], C2: ["C2", "call"], P2: ["P2", "put"], flip: ["Flip", "mid"], Ab1: ["Ab1", "mid"], heavy: ["Heaviest line", "all"]};      // of two at one price the first gives it its colour
const DR_WATCH = new Set(["CW", "PW", "C1", "P1", "ZG"]);         // the levels whose moves are worth a shot
const drAt = (list, t) => { let lo = 0, hi = list.length; while(lo < hi){ const m = lo + hi >> 1; list[m].t <= t ? lo = m + 1 : hi = m; } return list[lo - 1]; };      // the last one at or before t
const drSame = (a, b) => a != null && b != null && Math.abs(a - b) <= a * 2.2e-4;      // a smaller step is the futures ratio's, not the level's
const drNear = (a, b) => Math.abs(a - b) <= a * 3e-4;      // two levels in one line, as on the ladder and on TradingView (ckWeight)
// the calculations behind the answer's five-minute steps, each once and at the minute it was made. Overnight one stands for half an hour: told by the steps,
// C1 "stood there until 3:35 AM", five minutes after the calculation that moved it, and its repeat counted as a second reading (28 Dec 2026)
const drCalcs = steps => steps.map(s => ({...s, t: Date.parse(s.asof)})).filter((s, i, all) => !i || s.t > all[i - 1].t);
// from when some level has stood at price v without a break up to t, by the readings; null where the last one had none there
function drSince(steps, v, t){ let since = null; for(const s of steps){ if(s.t > t) break; since = Object.values(s.levels).some(x => drSame(x, v)) ? since ?? s.t : null; } return since; }
// where each level stood and since when. A reading away from its place is a move unless the next one has it back there, so one odd reading is never shown.
// Until 28 Dec 2026 the next one had to agree on the new price: a level that drifts a little at every reading, as zero gamma and the flip do, was shown
// where it had stood hours before in half of a day's readings. known: when that next reading was in
function drRuns(steps){
  const runs = {}, moves = [];
  for(const k of Object.keys(DR_KEYS)){
    const own = runs[k] = []; let cur = null;
    steps.forEach((s, i) => {
      const v = s.levels[k], nx = steps[i + 1], then = nx && nx.levels[k];
      if(v == null) return;
      if(!cur || !drSame(cur.v, v) && then != null && !drSame(cur.v, then)){ if(cur) moves.push({t: s.t, known: nx.t, k, from: cur.v, to: v}); own.push(cur = {v, t: s.t, pts: []}); }
      if(drSame(cur.v, v)) cur.v = v;
      cur.pts.push([s.t, cur.v]);
    });
  }
  return {runs, moves: moves.sort((a, b) => a.t - b.t)};
}
// where the heaviest line of all expiries stood, from the level watch's list of the lines that had the name (paths: [[when, price], ...] of each, epoch s): a run for each
function drNamed(paths, a, z){
  return paths.flatMap((path, i) => {
    const at = path.map(([t, v]) => [t * 1000, v]).filter(p => p[0] < z), was = at.findLast(p => p[0] <= a), pts = [...(was ? [[a, was[1]]] : []), ...at.filter(p => p[0] > a)], next = paths[i + 1];
    return !pts.length || next && next[0][0] * 1000 <= a ? [] : [{v: pts.at(-1)[1], t: pts[0][0], pts}];
  });
}
const drPlace = (S, k, t) => { const run = drAt(S.runs[k] || [], t); if(!run) return null; let v = run.pts[0][1]; for(const p of run.pts){ if(p[0] > t) break; v = p[1]; } return v; };
// the levels at t as the ladder joins them (lvJoin): a line stands at the strike whose share it is as thick as. lv, shares: a reading's own, for the picture that shows now or
// a replayed minute (the ladder's); else each where it stood then, with that reading's shares
const drRank = k => /^[CP][3-9]$/.test(k);
function drRows(S, t, lv, shares){
  const s = lv ? null : drAt(S.steps, t) || {levels: {}}, at = lv || {...Object.fromEntries(Object.entries(s.levels).filter(([k]) => drRank(k))), ...Object.fromEntries(Object.keys(DR_KEYS).map(k => [k, drPlace(S, k, t)]))};
  return lvJoin(at, lv ? shares : s.shares, drNear);
}
// one line for each price, its names in Director's order. A weaker rank is named where the line has its price and its share (by). own: each one's own price
function drLevels(S, t, lv, shares){
  const names = Object.keys(DR_KEYS);
  return drRows(S, t, lv, shares).filter(r => !r.names.every(drRank)).map(r => { const [k, ...also] = names.filter(k => r.names.includes(k)); return {k, v: r.p, also: r.by && drRank(r.by) ? [...also, r.by] : also, by: r.by, own: r.own, at: r.own[k]}; }).sort((a, b) => names.indexOf(a.k) - names.indexOf(b.k));
}
// the weaker ranks (C3 to C7, P3 to P7) at t where none of the others stands near: a thin line and a small name in the picture, no shot of their own. They
// trade names all day, so `since` belongs to the price: from when some level has stood there without a break. asof: of lv, a price no reading had yet
function drMore(S, t, lv, asof = t, shares){
  return drRows(S, t, lv, shares).filter(r => r.names.every(drRank)).map(r => ({k: r.by || r.names[0], v: r.p, since: drSince(S.steps, r.p, t) ?? Math.min(t, asof), also: r.names.filter(n => n !== (r.by || r.names[0])), more: true}));
}
// every visit of price to a place a level stood: candles that reached it, up to ten minutes apart, are one visit. up: price came from below;
// n: which visit to that place it is
function drVisits(S){
  const out = [];
  for(const k of Object.keys(DR_KEYS)) for(const [i, run] of (S.runs[k] || []).entries()){
    const till = (S.runs[k][i + 1] || {t: Infinity}).t; let j = 0, cur = null, before = null, n = 0;
    for(const b of S.bars){
      if(b.t >= till) break;
      if(b.t >= Math.max(run.t, S.a)){
        while(run.pts[j + 1] && run.pts[j + 1][0] <= b.t) j++;
        const v = run.pts[j][1];
        if(b.l <= v && b.h >= v){ if(cur && b.t - cur.at.at(-1) <= 10 * DR_MIN) cur.at.push(b.t); else out.push(cur = {k, run, t: b.t, v, at: [b.t], up: before ? before.c < v : b.o < v, n: ++n}); }
      }
      before = b;
    }
  }
  return out.sort((a, b) => a.t - b.t);
}
const drSeen = (S, t) => S.visits.filter(v => v.t < t).map(v => ({...v, at: v.at.filter(x => x < t)}));
// the shots of one scene (the night or the session), minute by minute. A close shot lasts four minutes or more, unless its level moves away, so
// the picture never flickers
function drShots(S){
  const shots = [], seen = new Set(), em = S.em; let cur = null;
  const cut = (kind, t, x = {}) => { if(cur) cur.end = t; shots.push(cur = {kind, start: t, end: null, ...x}); };
  const goes = (m, t) => cut("move", t, {k: m.k, move: m, run: drAt(S.runs[m.k], t)});
  if(!S.bars.length) return shots;
  cut("wide", S.bars[0].t, {open: true});
  for(const b of S.bars){
    const t = b.t + DR_MIN, L = drLevels(S, t), here = k => L.some(l => l.k === k);
    const quiet = () => { const v = S.visits.filter(v => v.run === cur.run && v.t < t).at(-1); return v ? t - v.at.filter(x => x < t).at(-1) : Infinity; };
    const met = S.visits.filter(v => v.t < t && t - v.t <= 5 * DR_MIN && !seen.has(v) && here(v.k) && drAt(S.runs[v.k], t) === v.run).at(-1);
    const moved = S.moves.filter(m => m.known <= t && t - m.known <= 5 * DR_MIN && m.t > S.a + DR_MIN && !seen.has(m) && DR_WATCH.has(m.k) && here(m.k)
      && (Math.abs(m.to - b.c) < em * .6 || Math.abs(m.from - b.c) < em * .3) && Math.abs(m.to - m.from) > em * .04).at(-1);
    const lost = cur.kind === "level" && (drAt(S.runs[cur.k], t) !== cur.run || drPlace(S, cur.k, t) == null), held = at => cur.kind !== "wide" && !lost && at - cur.start < 4 * DR_MIN;
    if(met && cur.kind === "level" && cur.run === met.run) seen.add(met);      // the same level again: the shot goes on
    else if(met && !held(b.t)){ seen.add(met); cut("level", b.t, {k: met.k, run: met.run}); }
    else if(moved && !held(t)){ seen.add(moved); goes(moved, t); }
    else if(lost){ const m = S.moves.find(m => m.k === cur.k && m.known > b.t && m.known <= t); m ? goes(m, t) : cut("wide", t); }
    else if(cur.kind === "level" && (quiet() >= 14 * DR_MIN || quiet() >= 5 * DR_MIN && Math.max(drPlace(S, cur.k, t) - b.h, b.l - drPlace(S, cur.k, t)) > em * .13) || cur.kind === "move" && t - cur.start >= 7 * DR_MIN) cut("wide", t);
  }
  if(S.done) cut("wide", S.z - 1, {close: true});
  const film = shots.filter(s => s.end == null || s.end > s.start);      // a level met in the first minute leaves the opening shot no time
  for(const s of film){ const e = s.end ? s.end - 1 : S.bars.at(-1).t + DR_MIN; s.still = s.kind === "level" ? Math.min(e, s.start + 8 * DR_MIN) : s.kind === "move" ? Math.min(e, s.start + 2 * DR_MIN) : s.close ? S.z : e; }
  return film;
}
const drShotAt = (S, t) => S.shots.findLast(s => s.kind === "level" ? s.start < t : s.start <= t) || S.shots[0];      // a candle has to begin before it can reach a level; a reading counts from its own minute
// the finish lines of a close shot (owner's yes, 28 Dec 2026): of the level watch's answer x the newest visit to the price v that began in the shot, up to three minutes
// before it, or was not decided when it began; a heavy line's before a named level's at the same price. till: only visits that began before (ms)
function drFinish(x, s, v, till = Infinity){
  const a = s.start / 1000, ok = q => drSame(q.price, v) && q.at * 1000 < till && (q.at >= a - 180 || q.end == null || q.end >= a);
  return x && (x.visits.findLast(ok) || x.tests.findLast(ok)) || null;
}
// one scene. o: {id, kind: "night" | "day", a, z (its start and end, ms), done, bars, steps, moves: the app's own list, em, named: of the heaviest line (drNamed)}
function drScene(o){
  const before = o.steps.findLast(s => s.t <= o.a), steps = [...(before ? [{...before, t: o.a}] : []), ...o.steps.filter(s => s.t > o.a && s.t < o.z)];      // at the close the first expiry is gone: that reading is the next session's
  const S = {...o, steps, em: (steps.find(s => s.sigma) || {}).sigma || o.em || (o.bars.length ? o.bars[0].o * .009 : 1), ...drRuns(steps)};
  for(const m of S.moves) m.said = (o.moves || []).filter(c => c.what === m.k && !c.since && c.t > m.t - 10 * DR_MIN && c.t <= m.t + DR_MIN && drSame(c.to, m.to)).sort((x, y) => y.t - x.t)[0];      // the app's own record of it: its minute, its prices and why (one with `since` is a drift over several readings, no step)
  for(const m of S.moves) if(m.said) S.runs[m.k].find(r => r.t === m.t).t = Math.max(m.said.t, S.a);      // so it stands there from that minute on, not from the next reading
  S.lead = drLead(o.before || [], S.a, S.em, S.bars.length ? S.bars[0].o : null); S.runs.heavy = drNamed(o.named || [], S.a, S.z); S.visits = drVisits(S); S.shots = drShots(S);
  return S;
}
// the VWAP at t, which side of it price closed on last, and since when it has: from the candles that had closed by then
function drVwap(S, t){
  let v = null, side = 0, since = null;
  for(const b of S.bars){ if(b.t + DR_MIN > t) break; if(b.vw == null) continue; const s = Math.sign(b.c - b.vw); v = b.vw; if(s && s !== side){ since = side ? b.t + DR_MIN : null; side = s; } }
  return v == null ? null : {v, side, since};
}
// candles of n minutes from the one-minute ones that had begun by t, on the clock's own marks
function drCandles(bars, n, t){
  const out = [];
  for(const b of bars){
    if(b.t >= t) break;
    const g = Math.floor(b.t / (n * DR_MIN)) * n * DR_MIN, last = out.at(-1);
    if(last && last.t === g){ last.h = Math.max(last.h, b.h); last.l = Math.min(last.l, b.l); last.c = b.c; last.est = b.est; } else out.push({t: g, o: b.o, h: b.h, l: b.l, c: b.c, est: b.est});
  }
  return out;
}
// where the camera stands then: director-frame.js

// ---------- Director: the picture, the words and the row of pictures
const drUp = x => x[0].toUpperCase() + x.slice(1), drWhole = v => num(v, 0), drSide = k => (DR_KEYS[k] || [k, k[0] === "C" ? "call" : "put"])[1], drSmooth = () => !REDUCED;
const drName = (k, t) => k === "flip" ? flipName(t) : (DR_KEYS[k] || [k])[0], drThe = (k, t) => ({CW: "the call wall", PW: "the put wall", ZG: "zero gamma", flip: `the ${flipName(t)}`, heavy: "the heaviest line"})[k] || k;
const drClock = t => tmET.f ? tmET.f.format(new Date(t)) : etTime(t), drDay = t => new Date(t).toLocaleDateString("en-US", {...ET, weekday: "long"});
let drGot = {}, drBad = "", drOwn = null, drScenesNow = [], drCut = {}, drNow = null, drPlaying = 0;      // drOwn: a time of its own (ms; Infinity: the look ahead), else the page's replay, else now
// the futures day's levels in one answer: every five minutes from 6 PM ET the evening before, and the list of moves
async function drLoad(day){
  const mk = market, key = mk + (day || ""), had = drGot[key];
  if(had && (had.busy || Date.now() - had.at < (day ? 36e5 : STATIC ? 5 * 60e3 : 60e3))) return;
  drGot[key] = {...had, busy: true, at: had ? had.at : 0};
  try {
    const got = await okJson(await fetchFresh(STATIC ? `data/levels-day-${mk}.json` : `/api/levels-day?market=${mk}${day ? "&day=" + day : ""}`)), ms = x => Date.parse(x);
    drGot[key] = {day: got.day, prev: got.prev, a: ms(got.from), open: ms(got.open), z: ms(got.close), steps: drCalcs(got.steps), moves: got.changes.map(c => ({...c, t: ms(c.t)})), at: Date.now()}; drBad = "";
  } catch(e){ drGot[key] = {...had, at: Date.now() - 45e3}; drBad = offline(e); }      // asked again in a quarter of a minute
  if(mk === market && data && page === "cockpit") renderCockpit();
}
// the scenes of the last day, in order: the night before the bell, the session, and after its close what stands for the next one
function drScenes(k){
  const D = drGot[market], H = ckHm && ckHm._key === market ? ckHm : null; if(!D || !D.steps || !H || !H._times) return [];
  const now = Date.now(), P = drGot[market + D.prev], vw = H._vw || (H._vw = new Map(hmVwap(H.candles, H._starts || [0]).filter(x => x.value != null).map(x => [x.time, x.value])));
  const bars = (a, z) => [...H.candles.map(c => [c, 1]), ...ckEst(H).map(c => [c, c[5]])].filter(([c]) => c[0] * 1000 >= a && c[0] * 1000 < z).map(([c, own]) => ({t: c[0] * 1000, o: c[1], h: c[2], l: c[3], c: c[4], est: !own && !vw.has(c[0]) && c[0] > H._times.at(-1), vw: vw.get(c[0])}));
  const make = (d, kind, z = d.z) => { const day = kind === "day", a = day ? d.open : d.a, b = bars(a, z), id = [market, d.day, kind].join(), e = b.at(-1) || {}, named = ((drWatch(d) || {}).names || []).map(lwPath), key = [d.at, b.length, e.h, e.l, z, now >= z, named.length, named.flat().length].join();
    const had = drCut[id]; if(had && had.key === key){ had.bars = b; return had; }
    return drCut[id] = {...drScene({id, kind, day: d.day, a, z, done: day && now >= z && (b.at(-1) || {t: 0}).t >= z - 15 * DR_MIN, bars: b, before: bars(a - 4 * 864e5, a).slice(-720), steps: d.steps, moves: d.moves, em: k.sigma, named}), key}; };
  const out = [];
  if(now < D.open && !STATIC){ if(P && P.steps){ out.push(make(P, "day")); if(!lwGot[market + P.day]) lwLoad(market, P.day); } else drLoad(D.prev); }
  const rung = now >= D.open && bars(D.open, D.z).length;      // until the session's first candle is in, the night goes on: at the bell the free ones are ten minutes behind
  out.push(make(D, "night", rung ? D.open : D.z)); if(rung) out.push(make(D, "day"));
  const made = out.filter(S => S.bars.length && S.steps.length && S.shots.length), last = made.at(-1), nx = ((data.calendar || {}).sessions || []).find(s => Date.parse(s.open) > now);
  if(last && last.kind === "day" && now >= last.z && k.s && Date.parse(k.s.asof) > last.z) made.push({...last, id: last.id + "ahead", kind: "ahead", next: nx, shots: [{kind: "wide", ahead: true, start: last.z, end: null, still: Infinity}]});
  return made;
}
// the level watch's answer for a scene's futures day (watch.js); null on a copy without one
const drWatch = S => [lwOf(market), lwOf(market, S.day)].find(x => x && x.day === S.day) || null;
// what to show: the scene, the time and the shot; and the price, levels and regime of that time, each from the reading the rest of the page shows
function drMoment(k, scenes){
  const now = Date.now(), want = drOwn ?? (ckReplay != null ? ckReplay * 1000 : null), end = scenes.at(-1); if(!end) return null;
  const plain = scenes.filter(S => S.kind !== "ahead"), ahead = end.kind === "ahead" && (want === Infinity || want == null && now >= end.z + 2 * 60 * DR_MIN);      // the close stays for two hours, then it looks ahead
  const S = ahead ? end : want == null || want === Infinity ? plain.at(-1) : plain.findLast(S => want > S.a) || plain[0], live = want == null && !ahead && now < S.z;
  const t = ahead ? S.z : Math.max(S.a + DR_MIN, Math.min(want ?? now, now, S.z)), shut = S.bars.findLast(b => b.t + DR_MIN <= t) || S.bars[0], step = drAt(S.steps, t) || S.steps[0];
  const same = live || ahead || want != null && drOwn == null && k.rpOk && !k.rpHeld, lv = same ? k.lv : null;      // the ladder's own reading
  let s = ahead ? S.shots[0] : drShotAt(S, t); if(s.kind !== "wide" && lv && !drSame(lv[s.k], drPlace(S, s.k, t))) s = {kind: "wide", start: s.start, still: t};      // one new reading, not yet a move
  const x = s.kind === "level" && drWatch(S), fin = x ? drFinish(lwAt(x, t / 1000), s, lv ? lv[s.k] : drPlace(S, s.k, t)) : null;
  const asof = Date.parse(same ? (live || ahead ? k.s.asof : ckRpLv.asof) : step.asof);
  return {S, s, t, live, ahead, lv, asof, fin, shares: same ? k.shares : step.shares, more: drMore(S, t, lv, asof, k.shares), price: live || ahead ? k.price ?? shut.c : shut.c, at: live || ahead ? k.priceT ?? shut.t + DR_MIN : shut.t + DR_MIN,
    regime: same ? (live || ahead) && k.M ? k.lv.regime || k.M.regime : k.lv.regime : step.regime, why: live || ahead ? regWhy(k.s.regime_vote, k.s.etf) : "", sigma: same && k.sigma || step.sigma || S.em};
}
const drEvents = () => ((news && news.events) || []).filter(e => e.country === "USD" && e.impact === "High").map(e => ({t: Date.parse(e.time), title: e.title}));
// of the places a text w by h could stand, [left, top] each, the first in the picture that covers nothing in `full`, else the one that covers least: [left, top, which].
// keep below 1 (the live price's words): with none free they stay at the first, unless it covers a tenth of them and another less than that share of it
function drSpot(w, h, spots, full, W, H, keep = 1){
  const over = ([x, y]) => full.reduce((a, [l, t, ww, hh]) => a + Math.max(0, Math.min(x + w, l + ww) - Math.max(x, l)) * Math.max(0, Math.min(y + h, t + hh) - Math.max(y, t)), 0), at = spots.map(([x, y], i) => [Math.max(4, Math.min(W - w - 4, x)), Math.max(2, Math.min(H - h, y)), i]);
  const least = at.reduce((a, b) => over(b) < over(a) ? b : a);
  return at.find(p => !over(p)) || (keep < 1 && (over(at[0]) < w * h * .1 || over(least) >= over(at[0]) * keep) ? at[0] : least);
}
// which place the live price's words took last, and in which candle. Beside the moving dot they keep it while it is free; a new candle starts from the first again
let drSeat = [0, 0];
const drSeats = t => [...new Set([drSeat[1] === t ? drSeat[0] : 0, 0, 1, 2, 3, 4])];
// the share of the modeled gamma a level holds in the picture's own reading, in percent; of two at one price the one whose strike the line stands at (by)
const drShare = (m, l) => { const own = m.shares || {}, k = l.own ? l.by : [l.k, ...(l.also || [])].find(k => own[k] != null); return k ? own[k] ?? null : null; };
// a level's name as the picture writes it (that it is the heaviest line too, the sentence says), and the size of its words: they grow with the picture
const drTag = (ks, v, t) => `${ks.filter((k, i) => !i || k !== "heavy").slice(0, 3).map(k => drName(k, t)).join(", ")}  ${drWhole(v)}`, drUnit = H => Math.max(.8, Math.min(1.25, H / 700)), drFont = (big, u) => `400 ${Math.round((big ? 34 : 18) * u)}px ${drInk("font-num")}`;
// the share of its width the picture c has to keep clear right of the price: the widest name of a level in it, and the price's own dot beside that
function drNeed(cx, m, c, W, u){
  const told = m.s.kind === "wide" ? null : m.s.k, tv = told && (m.lv && m.lv[told] != null ? m.lv[told] : drPlace(m.S, told, m.t)), wide = (txt, big) => { cx.font = drFont(big, u); return cx.measureText(txt).width; };
  const names = drLevels(m.S, m.t, m.lv, m.shares).filter(l => l.v > c.p0 && l.v < c.p1 && !(tv != null && ([l.k, ...l.also].includes(told) || drSame(l.v, tv)))).map(l => wide(drTag([l.k, ...l.also], l.v, m.t)));
  return (Math.max(0, ...names, tv != null ? wide(drTag([told], tv, m.t), true) : 0) + 52 + 6 * u) / W;
}
// one picture: the same painter for the big screen and the small ones. eye: how much each level counts, 0 to 1
let drInks = {};
const drInk = n => drInks[n] || (drInks[n] = n === "vwap" ? chVw() : /^font/.test(n) ? cssVar("--" + n.slice(5)) : lcVar(n)), drTone = k => drInk({call: "--pos", put: "--neg", mid: "--zg", all: "--ink2"}[drSide(k)]);
function drShoot(cx, W, H, c, m, eye, small){
  const {S, s, t, lv} = m, head = small ? 0 : m.head || 0, rim = small ? 0 : m.rim || 0, top = small ? H * .09 : Math.max(46 + rim, head), room = small ? H * .8 : Math.max(H * .35, H - top - m.cap - 26 - rim), x = q => (q - c.t0) / (c.t1 - c.t0) * W, y = p => top + (c.p1 - p) / (c.p1 - c.p0) * room, pm = DR_MIN / (c.t1 - c.t0) * W;
  const I = drInk("--ink"), I3 = drInk("--ink3"), P = drInk("--panel"), dark = document.documentElement.dataset.theme !== "light", u = small ? .42 : drUnit(H), sans = drInk("font-sans"), type = drInk("font-num");
  cx.clearRect(0, 0, W, H); cx.fillStyle = P; cx.fillRect(0, 0, W, H);
  const told = s.kind === "wide" ? null : s.k, all = drLevels(S, t, lv, m.shares), tv = told && (lv && lv[told] != null ? lv[told] : drPlace(S, told, t)), L = [...all.filter(l => !told || ![l.k, ...l.also].includes(told) && !drSame(l.v, tv)), ...(tv != null && told ? [{k: told, v: tv, also: []}] : [])];
  const zg = ((all.find(l => l.own.ZG != null) || {}).own || {}).ZG;      // the colours change sides at its own price
  if(zg != null && zg > c.p0 && zg < c.p1){ const yz = Math.max(0, Math.min(H, y(zg))); cx.globalAlpha = .055; cx.fillStyle = drInk("--pos"); cx.fillRect(0, 0, W, yz); cx.fillStyle = drInk("--neg"); cx.fillRect(0, yz, W, H - yz); cx.globalAlpha = 1; }
  cx.save(); if(head){ cx.beginPath(); cx.rect(0, 0, W, H); cx.rect(0, 0, m.clear - 34, head); cx.clip("evenodd"); }      // nothing runs behind the words in the corner of the small window
  if(!small){                                                // round prices as hairlines
    const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 500].find(n => n / (c.p1 - c.p0) * room > 62) || 1000; cx.strokeStyle = I3; cx.lineWidth = 1; cx.globalAlpha = .1;
    for(let p = Math.ceil(c.p0 / step) * step; p <= c.p1; p += step){ cx.beginPath(); cx.moveTo(0, y(p)); cx.lineTo(W, y(p)); cx.stroke(); } cx.globalAlpha = 1;
  }
  const last = S.bars.findLast(b => b.t < t) || S.bars[0], tip = m.live ? Math.min(t, Math.max(last.t + DR_MIN, m.at)) : Math.min(t, last.t + DR_MIN), R1 = x(tip) + Math.min(10, pm * .2);      // price stands at its own time: without the estimate it is ten minutes behind
  const line = (l, f) => { const run = drAt(S.runs[l.k] || [], t), since = m.ahead ? S.z : l.more ? l.since : run && drNear(l.own ? l.own[l.k] : l.v, run.v) ? Math.max(run.t, S.a) : m.asof, heavy = Math.max(l.more ? 1.2 : 1.6, Math.min(6, wtLine(drShare(m, l)))), w = (heavy + (told ? 2.4 * f : 0)) * (small ? .7 : 1);
    cx.save(); cx.globalAlpha = (told ? .34 + .66 * f : .9) * (l.more ? .7 : 1); cx.strokeStyle = drTone(l.k); cx.lineWidth = w; if(f > .5 && told && dark){ cx.shadowColor = drTone(l.k); cx.shadowBlur = 16 * u; }
    if(drSide(l.k) === "mid") cx.setLineDash([8 * u, 6 * u]); cx.beginPath(); cx.moveTo(Math.max(-20, x(since)), y(l.v)); cx.lineTo(W, y(l.v)); cx.stroke(); cx.restore(); };
  if(!small && S.lead && S.lead.bars.length && x(S.a) > 0){ cx.save(); cx.strokeStyle = I3; cx.globalAlpha = .35; cx.lineWidth = 1; cx.setLineDash([2, 5]); cx.beginPath(); cx.moveTo(x(S.a), 0); cx.lineTo(x(S.a), top + room + 14); cx.stroke(); cx.restore(); }      // where the scene begins: the reopen or the bell
  const low = top + room + 14, seen = l => small || y(l.v) > top - 23 && y(l.v) < low;      // a line under the headline is no line of this picture: neither it nor its name is drawn
  for(const l of [...(m.more || []), ...L]) if(l.k !== told && seen(l)) line(l, eye[l.k] ?? 0);
  const vw = S.bars.filter(b => b.t < t && b.vw != null && x(b.t + DR_MIN) > -20);      // the VWAP, and dotted on from its last value
  if(vw.length > 1){ cx.save(); if(!small){ cx.beginPath(); cx.rect(0, 0, W, low); cx.clip(); } cx.strokeStyle = drInk("vwap"); cx.lineWidth = small ? 1 : 2; cx.globalAlpha = told ? .5 : .85; cx.lineJoin = "round"; cx.beginPath(); vw.forEach((b, i) => cx[i ? "lineTo" : "moveTo"](x(b.t + DR_MIN), y(b.vw))); cx.stroke();
    if(!small){ cx.globalAlpha *= .6; cx.setLineDash([2, 5]); cx.beginPath(); cx.moveTo(x(vw.at(-1).t + DR_MIN), y(vw.at(-1).vw)); cx.lineTo(W, y(vw.at(-1).vw)); cx.stroke(); } cx.restore(); }
  let was = null; const full = [];                           // full: what words must keep clear of, [left, top, width, height] of each candle and name
  if(s.kind === "move"){                                     // where it stood, until it moved
    const mv = s.move, when = mv.said ? mv.said.t : mv.t, old = S.runs[s.k].find(r => drSame(r.v, mv.from)), xm = x(when), y0 = Math.max(small ? top * .5 : top, Math.min(top + room, y(mv.from))), y1 = y(tv ?? mv.to), d = Math.sign(y1 - y0), h = 10 * u;
    cx.save(); cx.strokeStyle = cx.fillStyle = drTone(s.k); cx.globalAlpha = .75; cx.lineWidth = small ? 1.4 : 3; cx.setLineDash([3 * u, 7 * u]); cx.lineCap = "round"; cx.beginPath(); cx.moveTo(old ? Math.max(-20, x(Math.max(old.t, S.a))) : 0, y0); cx.lineTo(xm, y0); cx.stroke(); cx.setLineDash([]);
    cx.lineWidth = small ? 1.4 : 2.5; cx.beginPath(); cx.moveTo(xm, y0); cx.lineTo(xm, y1 - d * h); cx.stroke(); cx.beginPath(); cx.moveTo(xm - h * .7, y1 - d * h * 1.3); cx.lineTo(xm, y1 - d * 2); cx.lineTo(xm + h * .7, y1 - d * h * 1.3); cx.fill();
    if(!small) was = {txt: `was ${drWhole(mv.said ? mv.said.frm : mv.from)}`, x: xm, y0, y1: y1 - d * h, d: d || 1, from: old ? Math.max(0, x(Math.max(old.t, S.a))) : 0};
    cx.restore();
  }
  if(told && tv != null) line({k: told, v: tv}, eye[told] ?? 1);
  const fin = small ? null : m.fin;                          // where the visit is decided: a faint ground from its start on, and the two lines
  if(fin){ const X = Math.max(0, x(fin.at * 1000)), a = y(fin.turned), b = y(fin.through); cx.save(); cx.fillStyle = cx.strokeStyle = I; cx.globalAlpha = .05; cx.fillRect(X, Math.min(a, b), W - X, Math.abs(a - b)); cx.globalAlpha = .5; cx.lineWidth = 1.2; for(const Y of [a, b]){ cx.beginPath(); cx.moveTo(X, Y); cx.lineTo(W, Y); cx.stroke(); } cx.restore(); }
  // the names at the right, written last
  const show = [...L.map(l => ({...l, big: l.k === told, css: drTone(l.k), txt: drTag([l.k, ...(l.k === told ? [] : l.also)], l.v, t)})), ...(m.more || []).map(l => ({...l, css: drTone(l.k), txt: drTag([l.k, ...l.also], l.v, t)})), ...(fin ? [["Turned", fin.turned], ["Through", fin.through]] : []).map(([w, v]) => ({k: w, v, more: true, css: I3, txt: `${w}  ${drWhole(v)}`})), ...(vw.length > 1 ? [{k: "VWAP", v: vw.at(-1).vw, css: drInk("vwap"), txt: `${S.vwName}  ${drWhole(vw.at(-1).vw)}`}] : [])]
    .filter(l => l.big || seen(l)).sort((a, b) => b.v - a.v);
  const nameFont = l => l.k === "VWAP" || l.more ? `400 ${Math.round(15 * u)}px ${type}` : drFont(l.big, u);
  // candles without a colour of their own: hollow rose, solid fell. m.size: the minutes in one, chosen for the film, as many as can be seen in a small picture
  const n = m.size, bw = Math.max(1, pm * n * .62); cx.lineWidth = Math.max(1, Math.min(2.4, pm * n * .13)); cx.strokeStyle = I;
  if(rim){ cx.save(); cx.beginPath(); cx.rect(0, top - 14, W, low - top + 14); cx.clip(); }      // no candle runs into the headline or the names above
  const early = ((S.lead || {}).bars || []).filter(b => b.t >= c.t0 - 2 * n * DR_MIN), made = drCandles(early.length ? [...early, ...S.bars] : S.bars, n, t);
  const bub = lbFilm(cx, {S, m, x, y, W, top, low, u, t, n, bw, head, rim, bg: P, show, font: nameFont, L, made, full, small});      // level-bubbles.js
  for(const b0 of made){ const on = m.now && m.now[0] === b0.t, b = on ? {...b0, h: m.now[2], l: m.now[3], c: m.now[4]} : b0, X = x(b.t + n * DR_MIN / 2); if(X < -bw) continue; const a = y(Math.max(b.o, b.c)), h = Math.max(1, y(Math.min(b.o, b.c)) - a), up = b.c >= b.o; full.push([X - bw / 2, y(b.h), bw, y(b.l) - y(b.h)]);
    cx.globalAlpha = (up ? .97 : .82) * (m.ahead ? .5 : .4 + .6 * Math.max(0, Math.min(1, X / x(tip))) ** 1.5) * (b.est ? .7 : 1) * (b.t < S.a ? .6 : 1); cx.beginPath(); cx.moveTo(X, y(b.h)); cx.lineTo(X, a); cx.moveTo(X, a + h); cx.lineTo(X, y(b.l)); cx.stroke();
    if(up && bw > 3) cx.strokeRect(X - bw / 2, a, bw, h); else { cx.fillStyle = up ? I : I3; cx.fillRect(X - bw / 2, a, bw, h); } }
  if(rim) cx.restore(); cx.globalAlpha = 1; lbDots(cx, bub);
  if(s.kind === "level") for(const h of drSeen(S, t)) if(h.run === s.run && !lbSpot(bub, x(h.t + DR_MIN / 2), y(h.v))){ cx.beginPath(); cx.arc(x(h.t + DR_MIN / 2), y(h.v), 8 * u, 0, 7); cx.lineWidth = 2.6 * u; cx.strokeStyle = P; cx.stroke(); cx.lineWidth = 1.8 * u; cx.strokeStyle = I; cx.stroke(); }
  if(fin && (fin.ended === "turned" || fin.ended === "through")){ const X = x(fin.end * 1000 + DR_MIN / 2), Y = y(fin[fin.ended]); cx.beginPath(); cx.arc(X, Y, 10 * u, 0, 7); cx.lineWidth = 5 * u; cx.strokeStyle = P; cx.stroke(); cx.lineWidth = 3 * u; cx.strokeStyle = I; cx.stroke(); }      // the minute it was
  cx.restore(); if(small) return;
  if(head) full.push([0, 0, m.clear - 34, head]);
  const soft = `${drPx("--fs-sm")}px ${sans}`, f = cx.createLinearGradient(0, 0, 0, 34); f.addColorStop(0, P); f.addColorStop(.6, P); f.addColorStop(1, P.replace(/^rgb\(/, "rgba(").replace(/\)$/, ",0)")); cx.fillStyle = f; cx.fillRect(0, 0, W, 34);
  cx.font = soft; cx.fillStyle = I3; cx.textAlign = "center"; cx.textBaseline = "alphabetic";
  const tick = [5, 10, 15, 30, 60, 120, 180].find(q => q * pm > 92) || 240; if(!m.ahead) for(let q = Math.ceil(c.t0 / (tick * DR_MIN)) * tick * DR_MIN; q < c.t1; q += tick * DR_MIN){ const X = x(q); if(X > m.clear && X < W - 34 && q <= t) cx.fillText(drClock(drOwnTime(S, q)), X, 14); }
  for(const e of drEvents()){ const te = drSpotOf(S, e.t); if(te == null || te <= c.t0 || te >= c.t1 || m.ahead) continue; const X = x(te); cx.save(); cx.strokeStyle = cx.fillStyle = drInk("--warn"); cx.globalAlpha = .7; cx.setLineDash([3, 5]); cx.lineWidth = 1.5; const txt = `${drClock(e.t)} ${e.title}`, end = X > W * .7, Y = head && (end ? X - 8 - cx.measureText(txt).width : X) < m.clear ? top : 34 + rim; cx.beginPath(); cx.moveTo(X, Y); cx.lineTo(X, top + room); cx.stroke(); cx.globalAlpha = 1; cx.textAlign = end ? "right" : "left"; cx.fillText(txt, X + (end ? -8 : 8), Y + 10); cx.restore(); }
  // the names at the right end of their lines, moved apart where two would touch
  const E = W - (m.col || 0), edge = v => Math.max(46 + rim, Math.min(top + room + 12, v));
  const hs = show.map(l => (l.big ? 54 : l.more ? 20 : 25) * u), ys = show.map(l => edge(y(l.v)));
  for(let r = 0; r < 60; r++) for(let i = 0; i < show.length - 1; i++){ const need = (hs[i] + hs[i + 1]) / 2 - (ys[i + 1] - ys[i]); if(need > .1){ const hold = show[i].big ? 0 : show[i + 1].big ? 1 : .5; ys[i] -= need * hold; ys[i + 1] += need * (1 - hold); } }
  cx.textAlign = "right"; cx.textBaseline = "middle";
  show.forEach((l, i) => { const q = l.k === "VWAP" ? .8 : told ? eye[l.k] ?? (l.big ? 1 : 0) : 1, size = Math.round((l.big ? 34 : l.k === "VWAP" || l.more ? 15 : 18) * u), txt = l.txt; cx.save();
    cx.font = nameFont(l); const w = cx.measureText(txt).width + 20; cx.fillStyle = P; cx.fillRect(E - 16 - w, ys[i] - size * .64, w, size * 1.28); full.push([E - 16 - w, ys[i] - size * .64, w, size * 1.28]); cx.globalAlpha = told ? .7 + .3 * q : 1; cx.fillStyle = l.css; cx.fillText(txt, E - 26, ys[i]); cx.restore(); });
  if(m.live) obDraw(cx, m, {y, W, low, u, full, soft, type, level: told && tv});
  if(rim){                                                   // the levels outside the picture, named at its upper and lower edge
    const px = Math.max(12, Math.round(14 * u)), font = `400 ${px}px ${type}`, gap = 18 * u, arrow = 16 * u; cx.font = font;
    const out = [...L, ...(m.more || [])].filter(l => l.k !== told && !seen(l)).map(l => { const txt = drTag([l.k, ...l.also], l.v, t); return {...l, txt, first: drFirst([l.k, ...l.also]), wide: cx.measureText(txt).width + gap}; });
    [0, 1].forEach(i => { const end = W - 26 - (i ? 0 : m.side || 0), row = drEdge(out, (c.p0 + c.p1) / 2, end - 34 - arrow - (i ? 0 : m.clear))[i]; if(!row.length) return; const Y = i ? top + room + 26 + rim * .5 : 28 + rim * .5; let X = end - arrow - row.reduce((a, l) => a + l.wide, 0) + gap;
      cx.textAlign = "left"; cx.textBaseline = "middle"; const box = [X - 6, Y - px * .7, end - X + 12, px * 1.4]; cx.fillStyle = P; cx.fillRect(...box); full.push(box); cx.fillStyle = I3; cx.fillText(i ? "\u2193" : "\u2191", X, Y); X += arrow; for(const l of row){ cx.fillStyle = drTone(l.k); cx.fillText(l.txt, X, Y); X += l.wide; } });
  }
  // words among the candles: each where it covers none of them, nor a name, on a ground of the picture's own colour. The live price has the time left in the candle under it
  const write = (rows, spots, keep) => { let w = 0, h = 0; for(const r of rows){ cx.font = r.font; w = Math.max(w, cx.measureText(r.txt).width); h += r.h; }
    const [X, Y, which] = drSpot(w + 8, h, spots(w + 8, h), full, W, top + room + 20, keep); let Q = Y; full.push([X, Y, w + 8, h]); cx.globalAlpha = .88; cx.fillStyle = P; cx.fillRect(X, Y, w + 8, h); cx.globalAlpha = 1; cx.textAlign = "left"; cx.textBaseline = "middle";
    for(const r of rows){ cx.font = r.font; cx.fillStyle = r.css; cx.fillText(r.txt, X + 4, Q + r.h / 2); Q += r.h; } return which; };
  if(m.live && m.left){ const Y = y(m.dot ?? m.price), X = R1 + 11 * u, T = m.now ? m.now[0] : 0, seats = drSeats(T); drSeat = [seats[write([{txt: num(m.price, 2), font: `400 ${Math.round(17 * u)}px ${type}`, h: 21 * u, css: I}, {txt: m.left, font: soft, h: 17 * u, css: I3}], (w, h) => { const five = [[X, Y - 11 * u], [X, Y + 9 * u], [X, Y - h - 9 * u], [R1 - w - 14 * u, Y - h - 9 * u], [R1 - w - 14 * u, Y + 9 * u]]; return seats.map(i => five[i]); }, .5)], T]; }
  if(was) write([{txt: was.txt, font: `400 ${Math.round(18 * u)}px ${type}`, h: 23 * u, css: drTone(s.k)}], (w, h) => { const g = 10 * u, near = was.d > 0 ? was.y0 + g : was.y0 - g - h, past = was.d > 0 ? was.y0 - g - h : was.y0 + g, mid = (was.y0 + was.y1) / 2 - h / 2;
    return [[was.x + g, near], [was.x - w - g, near], [was.x + g, mid], [was.x - w - g, mid], [was.x - w - g, past], [was.x + g, past], [was.from + g, past], [was.from + g, near]]; });
  cx.beginPath(); cx.arc(R1, y(m.live ? m.dot ?? m.price : last.c), 6 * u, 0, 7); cx.fillStyle = I; if(dark){ cx.shadowColor = I; cx.shadowBlur = 14; } cx.fill(); cx.shadowBlur = 0;
}
const drPx = n => parseFloat(cssVar(n)), drSize = (c, W, least) => [1, 2, 5, 10, 15, 30].find(n => n * DR_MIN / (c.t1 - c.t0) * W >= least) || 60;      // minutes in a candle, so that each is at least that many pixels
// the camera: a jump in time is a cut, time running on is a movement
let drCam = null, drAim = null, drSharp = {}, drRaf = 0, drThen = 0, drWas = null, drRun = null;      // drRun: the running candle as drawn, on its way as in the price chart (onWay)
function drDraw(m){
  const el = $("drFilm"), W = el.clientWidth, mode = document.documentElement.dataset.theme + document.documentElement.dataset.ui + chVw(); if(!W) return;
  if(drInks.key !== mode) drInks = {key: mode};
  const next = m.S.kind === "ahead" ? null : (drEvents().find(e => e.t > m.t) || {}).t, n = m.size = parseInt(drTf, 10), frame = free => drFrame(m.S, m.s, m.t, m.lv, next, free, m.live ? m.price : undefined, n, n * W * (1 - free) / 2.4, m.fin ? [m.fin.turned, m.fin.through] : [], m.shares, {least: n * W * (1 - free) / 11, near: n * W * (1 - free) / 18, all: true}); m.rim = 18; m.left = drLeft(m); m.col = obCol(m, W);
  const least = m.s.kind === "wide" ? .17 : .25, need = drNeed(el.getContext("2d"), m, frame(least), W, drUnit(el.clientHeight)) + m.col / W, free = Math.max(least, Math.min(.45, need * 1.12)), aim = {...frame(free), need: Math.min(need, free * .9)}, id = [m.S.id, m.s.kind, m.s.start, n].join(), cut = !drWas || drWas.S.id.split(",")[0] !== m.S.id.split(",")[0] || drWas.S.a !== m.S.a || Math.abs(m.t - drWas.t) > 4 * DR_MIN || !drSmooth();
  drAim = drWas && drWas.id === id && !cut && drHolds(drAim, aim, m.t) ? drAim : aim; if(cut || !drCam){ drCam = {...drAim}; drSharp = {}; }
  const box = $("drPxBox").getBoundingClientRect(), at = el.getBoundingClientRect(); m.clear = 34 + (box.width && box.right - at.left); m.head = box.width && box.bottom - at.top; m.side = box.width && Math.max(0, at.right - $("drTfs").getBoundingClientRect().left - 14); m.cap = $("drCap").offsetHeight - parseFloat(getComputedStyle($("drCap")).paddingTop);
  drWas = {S: m.S, t: m.t, id}; drNow = m; drSoon();
}
const drSoon = () => { if(!drRaf){ drThen = performance.now() - 16; drRaf = requestAnimationFrame(drTurn); } };
// the time left until the candle closes, under the price (a live one only)
const drLeft = m => m.live ? ckLeft(m.size) : "";
function drCount(){ const m = drNow; if(m && drLeft(m) !== m.left){ m.left = drLeft(m); drSoon(); } }
function drTurn(now){
  drRaf = 0; const m = drNow, el = $("drFilm"), W = el.clientWidth, H = el.clientHeight; if(!m || !W || !drCam) return;      // no camera: the other market was chosen while it still moved
  const ms = now - drThen; if(ms < 11 && drSmooth()){ drRaf = requestAnimationFrame(drTurn); return; }      // sixty pictures a second are enough, on a faster screen too
  const ease = drSmooth() ? 1 - Math.exp(-Math.min(64, ms) / 260) : 1; drThen = now; let rest = 0;
  for(const q of ["t0", "t1", "p0", "p1"]){ const d = drAim[q] - drCam[q]; drCam[q] += d * ease; rest = Math.max(rest, Math.abs(d) / (q[0] === "t" ? drAim.t1 - drAim.t0 : drAim.p1 - drAim.p0)); }
  for(const k of Object.keys(DR_KEYS)){ const to = m.s.kind !== "wide" && k === m.s.k ? 1 : 0, was = drSharp[k] ?? to; drSharp[k] = was + (to - was) * ease; rest = Math.max(rest, Math.abs(to - was) * .02); }
  const b = m.live && drCandles(m.S.bars.slice(-m.size - 2), m.size, m.t).at(-1), run = b && [b.t, b.o, b.h, b.l, b.c, m.S.id + m.size];
  m.now = drRun = run ? onWay(drRun && drRun[5] === run[5] ? drRun : null, run, glideBy(ms), (drCam.p1 - drCam.p0) / H * .3) : null; m.dot = run ? m.price - (run[4] - drRun[4]) : null;
  const d = Math.min(2, devicePixelRatio || 1), cx = el.getContext("2d"); if(el.width !== Math.round(W * d) || el.height !== Math.round(H * d)){ el.width = Math.round(W * d); el.height = Math.round(H * d); }
  cx.setTransform(d, 0, 0, d, 0, 0); drShoot(cx, W, H, drCam, m, drSharp, false);
  if(rest > .0008 || run && !atRest(drRun, run)) drRaf = requestAnimationFrame(drTurn);
}
const drTh = n => ["", "first", "second", "third", "fourth", "fifth", "sixth"][n] || n + "th", drTimes = n => n === 1 ? "once" : n === 2 ? "twice" : n + " times", drList = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1);
// why: of the newest reading, in the words the Cockpit has for it (regWhy); a past time has none saved
const drMeans = (r, why) => r === "POSITIVE" ? "modeled hedging leans against moves" : r === "NEGATIVE" ? "modeled hedging pushes moves further" : why || "the model cannot name a side safely";
function drWhy(mv){                                          // what moved it, in the words of What changed
  const w = mv.said ? whyShort(mv.said) : ""; if(!w || w === "reason unavailable") return "";
  return /^(price|the first)|expired$/.test(w) ? ` ${drUp(w)}.` : /^in two/.test(w) ? ` It went ${w}.` : /^its rank/.test(w) ? " Its rank changed, not its own gamma." : ` What moved it: ${w}.`;
}
// what price did at the heaviest line in this scene until t, by the level watch's own count
function drHeaviest(x, a, t){
  const v = x ? x.visits.filter(v => v.title && v.at * 1000 >= a && v.at * 1000 < t) : [], n = w => v.filter(q => q.ended === w).length, rest = v.length - n("turned") - n("through"); if(!v.length) return "";
  const did = [["turned", n("turned")], ["went through", n("through")]].filter(q => q[1]).map(([w, c]) => v.length > 1 ? `${w} ${drTimes(c)}` : w);
  return ` Price came to the heaviest line ${drTimes(v.length)}${did.length ? `: it ${drList(did)}` : ""}${rest ? `, ${v.length > 1 ? rest + " " : ""}not decided` : ""}.`;
}
// the headline and the sentence under it
function drSay(m, k){
  const {S, s, t} = m, more = m.more || [], ref = m.price, met = more.flatMap(l => S.bars.filter(b => b.t < t && b.t >= l.since && b.l <= l.v && b.h >= l.v).slice(-1).map(b => ({l, t: b.t}))).sort((a, b) => a.t - b.t).at(-1);
  const on = s.kind === "wide" && !s.ahead && !s.open && !s.close && met && t - met.t <= 2 * DR_MIN ? met.l : null;      // price is at a level that gets no shot: told by its name, or the headline changed sides with every tick
  const L = [...drLevels(S, t, m.lv, m.shares), ...more].filter(l => l !== on).map(l => ({...l, v: l.at ?? l.v})), up = L.filter(l => l.v > ref).sort((a, b) => a.v - b.v)[0], dn = L.filter(l => l.v <= ref).sort((a, b) => b.v - a.v)[0];      // a level is told at its own price, though its line can stand at the strike beside it
  const name = q => `<b class="${{call: "c-pos", put: "c-neg", mid: "c-zg", all: ""}[drSide(q)]}">${esc(drUp(drThe(q, t)))}</b>`, both = `${dn ? `${drUp(drThe(dn.k, t))} ${drWhole(dn.v)} below` : ""}${up && dn ? ", " : ""}${up ? `${dn ? drThe(up.k, t) : drUp(drThe(up.k, t))} ${drWhole(up.v)} above` : ""}`;
  const mood = EMBED || drOwn != null ? ` ${{POSITIVE: "Positive gamma", NEGATIVE: "Negative gamma"}[m.regime] || "No clear regime"}: ${drMeans(m.regime, m.why)}.` : "", seen = drSeen(S, t);      // where nothing beside it tells the regime of the time shown
  const vw = drVwap(S, t), side = vw && (m.live ? Math.sign(ref - vw.v) : vw.side), over = side > 0 ? "above" : "below", vwap = side ? ` ${market} ${side !== vw.side ? `is ${over} VWAP` : `has been ${over} VWAP ${vw.since ? "since " + drClock(vw.since) : S.kind === "night" ? "since the reopen" : "all session"}`}.` : "";
  if(s.kind === "level"){
    const v = seen.filter(v => v.run === s.run).at(-1), at = m.lv && m.lv[s.k] != null ? m.lv[s.k] : drPlace(S, s.k, t), rec = m.live && ((k.S || {}).stats || {})[s.k], f = m.fin, held = rec && rec.n && k.S.stats_since ? ` Since ${sday(etDay(new Date(k.S.stats_since * 1000)))} it held for an hour at ${rec.held} of ${rec.n} touches, every touch counted.` : "", too = L.some(l => l.k === s.k && l.also.includes("heavy")) ? " It is the heaviest line of all expiries too." : "";
    if(f) return [`${name(s.k)} ${drWhole(at)}`, `${market} came ${f.from === "below" ? "up" : "down"} to it at ${drClock(f.at * 1000)}${f.n ? `, the ${drTh(f.n)} visit as a ${s.k === "heavy" ? "heavy line" : "level"} since the reopen` : ""}. ${f.ended === "turned" ? `It turned at ${drClock(f.end * 1000)}` : f.ended === "through" ? `It went through at ${drClock(f.end * 1000)}` : f.ended === "cut" ? "Not decided: the prices stopped" : `Counts as through at ${drWhole(f.through)}, as turned at ${drWhole(f.turned)}`}.${esc(lbTale(S.day, f, m.live ? null : t / 1000))}${too}${held}`];
    return [`${name(s.k)} ${drWhole(at)}`, v ? `${market} came ${v.up ? "up" : "down"} to it at ${drClock(v.t)}, ${v.n > 1 ? `the ${drTh(v.n)} time at this price` : s.run.t > S.a + DR_MIN ? `the first time since it ${s.k === "heavy" ? "got the name" : "moved there"} at ${drClock(s.run.t)}` : S.kind === "night" ? "the first time since the reopen" : "the first time today"}, and is ${ref > at ? "above" : "below"} it now.${too}${held}` : both + "."];
  }
  if(s.kind === "move") return [`${name(s.k)} moved to ${drWhole(m.lv && m.lv[s.k] != null ? m.lv[s.k] : s.move.said ? s.move.said.to : drPlace(S, s.k, t))}`, `It stood at ${drWhole(s.move.said ? s.move.said.frm : s.move.from)} until ${drClock(s.move.said ? s.move.said.t : s.move.t)}.${esc(drWhy(s.move))}`];
  if(s.close){
    const n = {}; for(const v of seen) if(v.k !== "heavy" && drLevels(S, v.t + DR_MIN).some(l => l.k === v.k)) n[v.k] = (n[v.k] || 0) + 1;
    const met = Object.entries(n).sort((a, b) => b[1] - a[1]), x = drWatch(S), heavy = drHeaviest(x && lwAt(x, t / 1000), S.a, t);      // a visit decided after the close is still open in this picture
    return [`${drDay(t)} closed at ${drWhole(ref)}`, `${met.length ? `Price came to ${drList(met.slice(0, 5).map(([q, c]) => `${drThe(q, t)} ${drTimes(c)}`))}.` : heavy ? "" : "Price came to no level."}${heavy} It opened at ${drWhole(S.bars[0].o)}${vw && vw.side ? ` and closed ${vw.side > 0 ? "above" : "below"} VWAP` : ""}.`.trim()];
  }
  const head = on ? `At ${drThe(on.k, t)} ${drWhole(on.v)}` : up && dn ? `Between ${drThe(dn.k, t)} and ${drThe(up.k, t)}` : up ? `Below ${drThe(up.k, t)}` : dn ? `Above ${drThe(dn.k, t)}` : "No levels in this reading", last = Math.max(...seen.map(v => v.at.at(-1)), met ? met.t : 0), ev = m.live && drEvents().find(e => e.t > t && e.t < t + 60 * DR_MIN);
  const first = s.ahead ? `For ${S.next ? drDay(Date.parse(S.next.open)) : "the next session"}: ` : s.open ? `${S.kind === "night" ? "The futures reopened" : "The session opened"} at ${drWhole(S.bars[0].o)}. ` : !on && last > 0 && last + DR_MIN <= t ? `At no level since ${drClock(last + DR_MIN)}. ` : "";      // while the minute of its last touch runs, price may still be there
  return [esc(head), `${ev ? `${esc(ev.title)} at ${drClock(ev.t)}. ` : ""}${first}${both && both + "."}${s.ahead ? "" : vwap}${mood}`];
}
const drWhen = s => s.move ? (s.move.said || s.move).t : s.start + 1;      // a picture's time: a move's own minute, as its sentence and What changed tell it
const drTale = (S, s) => { if(s.kind === "wide") return s.ahead ? `${S.next ? drDay(Date.parse(S.next.open)) : "Next session"} ahead` : s.open ? S.kind === "night" ? "The reopen" : "The open" : s.close ? "The close" : "Between levels"; const n = drThe(s.k, s.still).replace("the ", ""); if(s.kind === "move") return `${drUp(n)} moved`;
  const x = drWatch(S), f = drFinish(x, s, drPlace(S, s.k, s.still), s.end ?? Infinity); if(x) return `${{turned: "Turned at", through: "Through"}[f && f.ended] || "At"} ${n}`;
  const v = drSeen(S, s.still).filter(v => v.run === s.run).at(-1), c = drAt(S.bars, s.still - 1).c; return `${v && v.up === c > drPlace(S, s.k, s.still) ? "Through" : "Turned at"} ${n}`; };
// the row of pictures: every shot of the scenes if there is room, else those worth most; the one on screen and the newest always, so a step back leaves the way to now
let drMade = "", drKept = new Map(), drRow = [];
function drBoard(m){
  const box = $("drStrip"), W = box.clientWidth; if(!W) return;
  const main = drScenesNow.filter(S => S.kind !== "ahead").at(-1), all = drScenesNow.flatMap(S => S.shots.filter(s => s.start <= Date.now()).map(s => ({S, s, id: [S.id, s.start, s.kind].join()}))), now = all.find(x => x.S.id === m.S.id && x.s.start === m.s.start && (x.s.kind === m.s.kind || m.s.kind === "wide")) || all.at(-1), N = Math.max(3, Math.floor((W + 8) / 136));
  const len = x => Math.min(x.S.z, x.s.end || Date.now()) - x.s.start, worth = x => x === now ? 1e13 : x === all.at(-1) ? 9e12 : (x.s.close || x.s.open && len(x) >= 3 * DR_MIN ? 9e9 : x.s.open ? 0 : x.s.kind === "level" ? 5e9 : x.s.kind === "move" ? 1e9 : 0) * (x.S === main ? 1 : .15) + len(x);
  drRow = [...all].sort((a, b) => worth(b) - worth(a)).slice(0, N).sort((a, b) => drWhen(a.s) - drWhen(b.s) || a.s.start - b.s.start);
  const at = x => x.s.ahead ? x.S.z : Math.min(x.s.still, x.s === m.s && m.live ? m.t - m.t % DR_MIN : x.s.still), key = [drInks.key, N, ...drRow.map(x => x.id)].join("|");
  if(key !== drMade){ drMade = key; box.innerHTML = drRow.map((x, i) => `<button type="button" class="dr-f" data-i="${i}"><canvas width="352" height="198"></canvas><span><b>${x.s.ahead ? "Now" : (x.S === main ? "" : new Date(drWhen(x.s)).toLocaleDateString("en-US", {...ET, weekday: "short"}) + " ") + drClock(drWhen(x.s))}</b><br>${esc(drTale(x.S, x.s))}</span></button>`).join(""); }
  const keep = new Map(); drRow.forEach((x, i) => {          // a picture that is done is kept: only new ones are drawn
    const t = at(x), id = [drInks.key, x.id, t, x.s.ahead ? k_asof() : ""].join(), spot = box.children[i].firstElementChild, old = drKept.get(id); if(old){ if(old !== spot) spot.replaceWith(old); keep.set(id, old); return; }
    const lv = x.s.ahead ? ckState().lv : null, e = Object.fromEntries(Object.keys(DR_KEYS).map(q => [q, q === x.s.k ? 1 : 0])), c = drFrame(x.S, x.s, t, lv, null, undefined, undefined, 1, Infinity, [], lv && ckState().shares, {least: 60}), cx = spot.getContext("2d"); cx.setTransform(2, 0, 0, 2, 0, 0); drShoot(cx, 176, 99, c, {S: x.S, s: x.s, t, lv, ahead: x.s.ahead, shares: x.s.ahead ? ckState().shares : (drAt(x.S.steps, t) || {}).shares, size: drSize(c, 176, 2.6)}, e, true); keep.set(id, spot);
  }); drKept = keep;
  [...box.children].forEach((b, i) => { b.setAttribute("aria-current", String(drRow[i] === now)); const tale = b.querySelector("br").nextSibling, say = drTale(drRow[i].S, drRow[i].s); if(tale.textContent !== say) tale.textContent = say; });
}
// the visits of the futures day and what the app has recorded of each level: over the picture, by the button Record
let drRecOn = false;
const drQ = {};                                              // {market: Quant's answer, or {why}}
function drRecHtml(x, trk, q, mk){
  const pc = (a, b) => b ? `${a} of ${b} <span class="qt-dim">${Math.round(100 * a / b)}%</span>` : "-", R = trk && trk.reactions && trk.reactions.types ? trk.reactions : null, T = ((((q || {}).odds || {}).record || {}).types) || {}, D = (q || {}).day || {}, P = D.persist || {};
  const heavy = x ? x.visits.filter(v => v.title) : [], one = (a, b) => a.at === b.at && drSame(a.price, b.price);
  const all = x ? [...x.tests.map(v => heavy.some(h => one(h, v)) ? {...v, names: [...v.names, "heavy"]} : v), ...heavy.filter(h => !x.tests.some(v => one(h, v))).map(h => ({...h, names: ["heavy"]}))].sort((a, b) => b.at - a.at) : [];
  const seen = all.map(v => `<tr><td>${lwT(v.at)}</td><td>${esc(v.names.map(n => drUp(drThe(n, v.at * 1000).replace("the ", ""))).join(", "))}</td><td>${num(v.price, 0)}</td><td>${v.from}</td><td>${esc(v.ended ? lwDid(v) : "not decided")}</td></tr>`).join("");
  const rows = [["ZG", "zg"], ["CW", "cw"], ["PW", "pw"], ["Ab1", "ag"]].map(([k, id]) => { const h = R && (R.types.find(t => t.type === id) || {h: {}}).h["60"], b = h && h.bounce, t = T[k] || {}, p = P[k] || {};
    return `<tr><td>${esc(k === "Ab1" ? "AG" : DR_KEYS[k][0])}</td><td>${b ? pc(b.k, b.n) : "-"}</td><td>${b && b.random != null ? `${Math.round(100 * b.random)}%` : "-"}</td><td>${pc(t.held, t.hold_n)}</td><td>${pc(p.stayed, p.steps)}</td></tr>`; }).join("");
  const none = R && ["zg", "cw", "pw", "ag"].every(id => { const h = (R.types.find(t => t.type === id) || {h: {}}).h["60"]; return !h || ["none", "few"].includes(h.verdict); });
  const from = [R ? `Alpha Ledger: first touches of ${R.days} sessions, NQ and ES together${none ? ", no edge found" : ""}.` : `Alpha Ledger: ${trk && trk.error || "loading"}.`, T.ZG ? `Quant: ${mk}, ${q.odds.record.sessions} ${q.record === "alpha" ? "live " : ""}sessions before this one, and ${D.sessions || 0} for the half hours.` : `Quant: ${q ? q.why || "unavailable" : "loading"}.`, T.ZG && q.ledger ? wallSum(q.ledger, "day") : ""].filter(Boolean);
  return `<h3>Visits since the reopen</h3>${seen ? `<table class="qt-tbl"><thead><tr><th>Reached</th><th>Level</th><th>Price</th><th>From</th><th>How it ended</th></tr></thead><tbody>${seen}</tbody></table>` : `<p>${x ? "Price came to no level yet." : "Unavailable: the level watch gave no answer."}</p>`}
    <h3>What is recorded of each level</h3><table class="qt-tbl"><thead><tr><th>Level</th><th>Bounced, 60 min later</th><th>Any other price</th><th>Held at the close, if touched</th><th>Stayed, half hour to half hour</th></tr></thead><tbody>${rows}</tbody></table><p>${esc(from.join(" "))}</p>`;
}
function drRecDraw(m){
  const el = $("drRec"), b = $("drRecB"), on = drRecOn && !!m; el.hidden = !on; b.setAttribute("aria-expanded", String(on)); b.textContent = drRecOn ? "Close" : "Record"; if(!on) return;
  const x = drWatch(m.S), html = drRecHtml(x && lwAt(x, m.t / 1000), trk, drQ[market], market); if(el._x !== html) el.innerHTML = el._x = html;
}
async function drRecord(on = !drRecOn){
  drRecOn = on; const mk = market; drRecDraw(drNow); if(!on) return;
  await Promise.all([trk && trk.reactions ? 0 : fetchFresh(API.track).then(okJson).then(d => { trk = d; }, e => { trk = trk || {error: offline(e)}; }),
    fetchFresh(`${API.quant}?market=${mk}`).then(okJson).then(d => { drQ[mk] = d; }, e => { drQ[mk] = {why: STATIC ? "computed on this PC only" : offline(e)}; })]);
  drRecDraw(drNow);
}
const k_asof = () => { const w = curW(); return w && w.result ? w.result.summary.asof : ""; };
// everything Director shows. k: the Cockpit's state (ckState); every: the words and the row of pictures too, not only the price and the picture
let drFor = "";
function drRender(k, every = true){
  if(document.hidden) return;
  if(drFor !== market){ drFor = market; drFree(); drCam = null; if(drRecOn && !drQ[market]) drRecord(true); }
  drLoad(); drScenesNow = k.why ? [] : drScenes(k); const m = drMoment(k, drScenesNow), wait = !m, put = (id, x) => { const e = $(id); if(e._x !== x){ e._x = x; e.innerHTML = x; } };
  $("ckDir").classList.toggle("dr-wait", wait);
  if(wait){ const none = drGot[market] && drGot[market].steps && ckHm && ckHm._key === market; put("drH", k.why || drBad || none || ckHmBad === market ? "No picture yet" : `<span class="skeleton sk-line">Loading the day</span>`); put("drS", esc(k.why ? `Unavailable: ${k.why}.` : drBad || (none ? "The levels or the candles of this session have not come in." : ckHmBad === market ? "The futures candles are unavailable." : ""))); return; }
  if(!m.S.vwName) m.S.vwName = hmVwName(ckHm, (i => i == null ? null : ckHm._times[i])((ckHm._starts || []).findLast(i => ckHm._times[i] * 1000 <= m.S.bars.at(-1).t)));
  const when = m.live && k.live ? ckAtTxt({t: m.at, live: true}) : drClock(m.at), old = m.live ? overAge(m.asof, "levels") : "";
  const px = m.live && k.live ? ckPxTxt(market, k) : drWhole(m.price), wd = t => m.live ? "" : new Date(t).toLocaleDateString("en-US", {...ET, weekday: "short"}) + " ", of = `<span class="${old ? "c-warn" : ""}">levels as of ${wd(m.asof)}${drClock(m.asof)} ET${old ? ` (${esc(old)})` : ""}</span>`;
  put("drSub", timesWhole(`${esc(market)} ${px}${m.live && k.live ? ` (${esc(k.priceSrc)})` : ""} at ${wd(m.at)}${esc(when)}, ${of}`));
  put("drPx", px); put("drAt", `${esc(market)}, ${m.live || m.ahead ? esc(k.priceSrc || "last bar") + ", " : ""}${wd(m.at)}${esc(when)} ET<br>${of}`);      // the small window has no title line
  const past = drOwn != null && drOwn !== Infinity || ckReplay != null; $("drLive").hidden = !past || !!drPlaying; $("drPlay").textContent = drPlaying ? "Stop" : "Play";
  if(every || !drNow || drNow.s !== m.s || drNow.regime !== m.regime){ const [h, s] = drSay(m, k); drRecDraw(m); put("drH", h); put("drS", s); drDraw(m); drBoard(m); } else drDraw(m);
}
const drFree = () => { drPlay(false); drOwn = null; };      // back to the page's own time
// to a time: the whole page goes there when it is in the timeline's session, else Director alone
function drTo(t, own){
  drFree(); ckReplay = null; if(t > Date.now()) return renderCockpit();
  const rp = $("ckRp"), s = Math.round(t / 1000); if(rp && !own && s >= +rp.min && s < +rp.max - 60) ckReplay = s; else drOwn = t;
  renderCockpit();
}
// a picture or an arrow key. The one that shows without being asked for is "now" again
function drGo(x){
  if(!x) return; drFree(); ckReplay = null; const d = drMoment(ckState(), drScenesNow);
  if(d && d.S.id === x.S.id && d.s.start === x.s.start) return renderCockpit();
  if(!x.s.ahead) return drTo(x.s.still, x.s.close); drOwn = Infinity; renderCockpit();
}
const drStep = d => { const i = drRow.findIndex(x => drNow && x.S.id === drNow.S.id && x.s.start === drNow.s.start); drGo(drRow[Math.max(0, Math.min(drRow.length - 1, (i < 0 ? drRow.length - 1 : i) + d))]); };
// the day as a film: the scene on screen from its start, in about 40 seconds
function drPlay(on = !drPlaying){
  cancelAnimationFrame(drPlaying); drPlaying = 0;
  if(on && drNow){ const S = drNow.S.kind === "ahead" ? drScenesNow.at(-2) : drNow.S, end = Math.min(Date.now(), S.z), k = ckState(); let last = performance.now(), t = S.a; ckReplay = null;
    const run = n => { t += (n - last) * (end - S.a) / 40e3; last = n; if(t >= end || page !== "cockpit" || !ckOn()){ drPlaying = 0; drOwn = null; return renderCockpit(); } drPlaying = requestAnimationFrame(run); const at = t - t % DR_MIN; if(at !== drOwn){ drOwn = at; drRender(k); } };
    drPlaying = requestAnimationFrame(run); }
}
$("drStrip").addEventListener("click", e => { const b = e.target.closest(".dr-f"); if(b) drGo(drRow[+b.dataset.i]); });
$("drPlay").onclick = () => { drPlay(); renderCockpit(); };
$("drRecB").onclick = () => drRecord();
$("drLive").onclick = () => { drFree(); ckReplay = null; renderCockpit(); };
// a small window that stays above TradingView where the browser can keep one there, else a window of its own
async function ckPop(card, name, width, height){
  const url = `./?embed=${card}&m=${market}`;
  try {
    const w = await window.documentPictureInPicture.requestWindow({width, height}), f = w.document.createElement("iframe"), s = w.document.createElement("style");
    s.textContent = "html, body, iframe { margin: 0; width: 100%; height: 100%; border: 0; overflow: hidden; display: block; background: " + cssVar("--panel") + " }";
    w.document.title = `INTRAQ ${name}, ${market}`; f.title = w.document.title; f.src = new URL(url, location.href).href; w.document.head.append(s); w.document.body.append(f);
  } catch(e){ window.open(url, `intraq-${name.toLowerCase()}-${market}`, `popup,width=${width},height=${height}`); }
}
$("drPop").onclick = () => ckPop("cockpit.director", "Director", 660, 430);
new ResizeObserver(() => { if(drNow && ckOn()){ drCam = null; drDraw(drNow); drBoard(drNow); } }).observe($("drFilm"));
document.addEventListener("visibilitychange", () => { if(!document.hidden && page === "cockpit" && ckOn() && data) drRender(ckState()); });
