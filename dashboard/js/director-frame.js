// Director's camera (director.js draws what it shows): the candles before a scene, how much of the day and of the prices is in the picture, and which levels lie
// outside it. Nothing of the page in here: tests/test_director.py runs it in node

// the candles before the scene, moved up to its first minute, so that a scene of a few minutes has a chart and not five candles as wide as the picture (owner, 29 Dec
// 2026). gap: how far they were moved (the futures' hour of rest, a weekend), in whole half hours: a hole of some minutes stays one. None across a jump of over 0.8
// expected moves: another contract after a roll, or a gap the scene would be lost beside
function drLead(before, a, em, open){
  const last = before.at(-1), gap = last ? Math.floor((a - last.t - DR_MIN) / (30 * DR_MIN)) * 30 * DR_MIN : 0;
  return last && Math.abs(open - last.c) <= em * .8 ? {gap, bars: before.map(b => ({...b, t: b.t + gap, vw: null}))} : {gap: 0, bars: []};
}
// the clock's own time of a place in the picture, and the place of a time (null: in the hours that were left out)
const drOwnTime = (S, t) => t < S.a && S.lead ? t - S.lead.gap : t, drSpotOf = (S, t) => t >= S.a || !S.lead || !S.lead.gap ? t : t + S.lead.gap < S.a ? t + S.lead.gap : null;
// the levels a wide shot makes room for: C1 to C3, P1 to P3, the walls, zero gamma and the flip
const drFirst = names => names.some(n => /^([CP][1-3]|CW|PW|ZG|flip)$/.test(n));
// where the camera stands: the time from t0 to t1, the prices from p0 to p1; lo and hi must stay in the picture. free: the share of its width kept
// clear right of the last candle, for the names. px: the price now, which the candles can be ten minutes behind. n: the minutes in a candle; of the
// bigger ones the camera stands further back. fit: the most minutes a wide shot spans, so that each candle can be seen. lines: prices a close shot shows too.
// least, near: the fewest minutes of candles in a wide and in a close shot, so that none is drawn too wide. all: a wide shot makes room for the first levels
function drFrame(S, s, t, lv, next, free = s.kind === "wide" ? .17 : .25, px, n = 1, fit = Infinity, lines = [], shares, {least = 0, near = 0, all = false} = {}){
  const em = S.em, on = free / (1 - free), back = n > 1 ? 4 : 1, lead = (S.lead || {}).bars || [], from = lead.length ? lead[0].t : S.a - 3 * DR_MIN, own = S.bars.filter(b => b.t < t), seen = lead.length ? [...lead, ...own] : own;
  const late = n => seen.filter(b => b.t >= t - n * DR_MIN), c = px ?? seen.at(-1).c, rows = drRows(S, t, lv, shares), L = rows.filter(r => !r.names.every(drRank)).map(r => r.p); let t0, t1, lo, hi;
  if(s.kind === "wide"){
    t0 = Math.max(from, Math.min(Math.max(S.a - 3 * DR_MIN, t - fit * DR_MIN), t - least * DR_MIN)); t1 = s.ahead ? S.z + (S.z - Math.max(S.a, t0)) * .5 : Math.max(least ? t0 + least * (1 + on) * DR_MIN : S.a + 30 * back * DR_MIN, t + (t - t0) * on); if(next && next > t && next < t + 45 * DR_MIN) t1 = Math.max(t1, next + (t1 - t0) * .04);      // a release soon to come is in the picture
    const shown = seen.filter(b => b.t >= t0 - DR_MIN); lo = Math.min(c, ...shown.map(b => b.l)); hi = Math.max(c, ...shown.map(b => b.h));
    const up = Math.min(...L.filter(v => v > c)), dn = Math.max(...L.filter(v => v <= c)), room = Math.max((hi - lo) / .4, em * 1.3); if(up - c < em * 1.2) hi = Math.max(hi, up); if(c - dn < em * 1.2) lo = Math.min(lo, dn);
    if(all) for(const v of rows.filter(r => drFirst(r.names)).map(r => r.p).sort((a, b) => Math.abs(a - c) - Math.abs(b - c))) if(Math.max(hi, v) - Math.min(lo, v) <= room){ lo = Math.min(lo, v); hi = Math.max(hi, v); }      // the nearest first, while the candles keep two fifths of the height
  } else {
    const span = Math.max((s.kind === "level" ? 32 : 46) * back, near), keep = late(Math.max((s.kind === "level" ? 14 : 22) * back, near * .6)), at = lv && lv[s.k] != null ? lv[s.k] : drPlace(S, s.k, t), v = (s.kind === "level" ? [at] : [s.move.from, at]).map(p => Math.max(c - em * .6, Math.min(c + em * .6, p)));
    t0 = Math.max(from, t - span * DR_MIN); t1 = Math.max(t + (t - t0) * on, t0 + (near ? span * (1 + on) : 26 * back) * DR_MIN); lo = Math.min(c, ...v, ...lines, ...keep.map(b => b.l)); hi = Math.max(c, ...v, ...lines, ...keep.map(b => b.h));
  }
  const span = Math.max(hi - lo, em * (s.kind === "level" ? .22 : .3)), mid = (hi + lo) / 2; return {t0, t1, p0: mid - span * .56, p1: mid + span * .56, lo, hi};
}
// the camera stands still while its picture still works: it moves when price nears an edge or the frame has become much too wide
const drHolds = (a, b, t) => a && b.lo > a.p0 && b.hi < a.p1 && a.t1 - t > (b.t1 - t) * .7 && (a.t1 - t) / (a.t1 - a.t0) >= (b.need || 0) && Math.abs(a.t0 - b.t0) < (a.t1 - a.t0) * .12 && a.p1 - a.p0 < (b.p1 - b.p0) * 1.35 && a.t1 - a.t0 < (b.t1 - b.t0) * 1.35;
// the levels outside the picture, [above, below], the nearest first: named at its edge with their prices, as TradingView names them in the corner. list: [{v, wide, first}] with
// the width each name takes; where not all fit into `width`, C1 to C3, P1 to P3, the walls, zero gamma and the flip go before the weaker ones
function drEdge(list, mid, width){
  return [list.filter(l => l.v > mid), list.filter(l => l.v <= mid)].map(side => { const by = side.sort((a, b) => Math.abs(a.v - mid) - Math.abs(b.v - mid)), keep = new Set(); let left = width;
    for(const l of [...by.filter(l => l.first), ...by.filter(l => !l.first)]){ if(l.wide > left) break; left -= l.wide; keep.add(l); } return by.filter(l => keep.has(l)); });
}
