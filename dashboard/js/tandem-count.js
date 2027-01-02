// What the Cockpit's Tandem view (tandem.js) counts and says: CVD, the SMT marks by studies/smt_cvd/v2.json, the shares of the expected move and the picture's scale.
// Nothing of the page in here: tests/test_tandem.py and tools/verify_tandem.py run this file in node
const TD_BACK = .15, TD_NEAR = 5;      // studies/smt_cvd/v2.json: how far price comes back before a high can be new again (of the expected move), and the minutes the other market gets
// a market's minutes: [start (s), open, high, low, close, contracts, 1: those are estimated, 1: its price is]. The contracts are the exchange's; where they have not come yet, what this
// PC's feed heard, scaled to them (paid, vol_k: gexsys/own_minutes.py); where that is not known either, null. live: [..., its own price, contracts heard]
function tdMins(h, live = []){
  const paid = new Map(h.paid || []), from = live.length ? live[0][0] : Infinity;
  return [...h.candles.filter(c => c[0] < from).map(c => [...c.slice(0, 5), c[5] || paid.get(c[0]) || null, c[5] ? 0 : 1, 0]),
    ...live.map(c => [...c.slice(0, 5), c[6] > 0 && h.vol_k ? c[6] * h.vol_k : null, 1, c[5] ? 0 : 1])];
}
// the session's of them, from a to z (s), as far as time `to` had come: those that show, and those that were over (the newest on hand can still be running)
function tdCut(mins, a, z, to = Infinity){
  const seen = mins.filter(c => c[0] >= a && c[0] < z && c[0] + 60 <= to), last = (mins.at(-1) || [0])[0]; return [seen, seen.filter(c => c[0] < last)];
}
// contracts bought less contracts sold since the open, at the end of each minute. An estimate: a whole minute counts for the side it closed on; unchanged, for its side of the close before,
// and that the same too, for the side of the minute before. none, est: the minutes so far without contracts, and with estimated ones
function tdCvd(mins){
  let sum = 0, side = 0, was = null, none = 0, est = 0;
  return mins.map(c => {
    side = Math.sign(c[4] - c[1]) || (was == null ? 0 : Math.sign(c[4] - was)) || side; was = c[4];
    if(c[5] == null) none++; else { sum += side * c[5]; est += c[6]; }
    return {t: c[0], sum, none, est, known: c[5] != null};
  });
}
// where market X made a new high, or low, of the session and Y did not (studies/smt_cvd/v2.json). X, Y: their finished minutes; em: X's expected move in points. seen: the end of the fifth
// minute, so a day cut anywhere has the same ones up to there. x, y: each market's high before and now, [minute, price]; split: X's CVD was lower now than before (at lows higher), null: a
// minute between the two has no contracts
function tdMarks(X, Y, em){
  const other = new Map(Y.map(c => [c[0], c])), at = new Map(tdCvd(X).map(q => [q.t, q])), A = X.filter(c => other.has(c[0])), B = A.map(c => other.get(c[0])), out = [];
  for(const up of [true, false]){
    const top = c => up ? c[2] : -c[3], low = c => up ? c[3] : -c[2], best = (rows, i, k) => { let m = i; for(let j = i + 1; j <= k; j++) if(top(rows[j]) > top(rows[m])) m = j; return m; };
    let was = 0, back = false;
    for(let i = 1; i < A.length; i++){
      const more = top(A[i]) > top(A[was]);
      if(!more || !back){ if(more) was = i; else if(top(A[was]) - low(A[i]) >= TD_BACK * em) back = true; continue; }
      const end = i + TD_NEAR; if(end >= A.length) break;
      const n = best(A, i, end), a = Math.max(1, i - TD_NEAR), y0 = best(B, 0, a - 1), y1 = best(B, a, end), from = Math.min(was, a), p = at.get(A[was][0]), q = at.get(A[n][0]), put = (c, k) => [c[k][0], up ? c[k][2] : c[k][3]];
      if(top(B[y1]) <= top(B[y0]) && A[end][0] - A[from][0] === 60 * (end - from))      // no minute is missing in between: one could hold the high
        out.push({up, seen: A[end][0] + 60, x: [put(A, was), put(A, n)], y: [put(B, y0), put(B, y1)], cvd: [p.sum, q.sum], split: p.none < q.none ? null : up ? q.sum < p.sum : q.sum > p.sum, est: q.est > p.est});
      was = n; back = false; i = n;
    }
  }
  return out.sort((a, b) => a.seen - b.seen);
}
// a session's expected move: the whole one, from the close before to its own (gexsys/session.py whole_move), null where no calculation holds it. And its open, that of its very first minute:
// null while that one is missing, as a later one would measure from another price
const tdMove = D => D.sigma || null, tdOpen = (seen, a) => seen.length && seen[0][0] === a ? seen[0][1] : null;
// a price as a share of the expected move, from the open
const tdOf = (o, em) => p => (p - o) / em;
// the minutes the picture holds from the open on, in stages, and its candles' size in minutes, the finest that gets `least` px
const tdSpan = (gone, whole) => Math.min(whole, [60, 120, 210].find(m => gone < m) ?? whole), tdSize = (span, w, least) => [1, 2, 3, 5, 10, 15].find(m => w * m / span >= least) || 15;
// the shares a picture has to hold: lo and hi of what is drawn, price (at), which can be newer than the last candle, and the nearest level on each side of it when that is within .35
function tdNeed({lo, hi, at, levels}){
  const up = Math.min(...levels.filter(v => v > at)), dn = Math.max(...levels.filter(v => v <= at)); lo = Math.min(lo, at); hi = Math.max(hi, at); return [at - dn <= .35 ? Math.min(lo, dn) : lo, up - at <= .35 ? Math.max(hi, up) : hi];
}
// the shares each picture spans, [low, high]: as many in both, so a pixel is the same part of the expected move in NQ and in ES. pad: free at the top and at the bottom, of the height. The last
// ones (was) stay while everything fits and they are not a third too tall: a new high moves the picture once, not at every trade
function tdFrame(need, pad, was){
  const tall = Math.max(.4, ...need.map(([a, b]) => b - a)) / (1 - 2 * pad), room = pad * tall / 2;
  if(was && was.length === need.length && was.every(([a, b], i) => need[i][0] - a >= room && b - need[i][1] >= room) && was[0][1] - was[0][0] <= tall * 1.35) return was;
  return need.map(([a, b]) => [(a + b - tall) / 2, (a + b + tall) / 2]);
}
// the heights of a picture H0 px high: [one market's prices, its CVD strip], the axis being low. A low window goes without the strips: prices need the room first
function tdRoom(H0, low, fs, lines){
  const H = strip => lines ? low - (strip && strip + 6) : (low - 2 * strip - 18) / 2, strip = Math.max(fs * 2.5, Math.min(46, H0 * .085)); return H(strip) < fs * 6 ? [Math.max(fs * 2, H(0)), 0] : [H(strip), strip];
}
// what is free above and below the prices, of a height H
const tdPad = (H, fs) => Math.min(.18, Math.max(.06, fs * 1.8 / H));
// what the picture says first, the shares, and who is stronger (1: NQ, -1: ES, 0: neither). n, e: the shares of NQ and ES, null where one is not known; done: the session is over; was: who it said
// before; tn, te: the times of both prices (s), more than two minutes apart they are not compared. From a tenth of the expected move apart one is stronger, and stays so down to .08: else the
// words would change with every trade there
function tdSay(n, e, done, was = 0, tn = 0, te = 0){
  const pct = v => Math.round(Math.abs(v) * 100), way = v => pct(v) ? `${v < 0 ? "down" : "up"} ${pct(v)}%` : "unchanged", is = done ? "ended" : "is", of = " of its expected move from the open";
  if(n == null || e == null) return n == null && e == null ? ["", "", 0] : [`${n == null ? "ES" : "NQ"} ${is} ${way(n ?? e)}${pct(n ?? e) ? of : ""}.`, "", 0];
  const side = Math.sign(n - e), even = Math.abs(n - e) < (side === was ? .08 : .1), far = Math.abs(tn - te) > 120;
  return [far ? `${tn < te ? "NQ" : "ES"}'s price is ${Math.round(Math.abs(tn - te) / 60)} minutes older: not compared.` : even ? `NQ and ES ${done ? "ended" : "are"} about even.` : `${side > 0 ? "NQ" : "ES"} ${is} stronger than ${side > 0 ? "ES" : "NQ"}.`, `NQ ${is} ${way(n)}${pct(n) ? of : ""}, ES ${way(e)}${pct(n) || !pct(e) ? "" : of}.`, even || far ? 0 : side];
}
// a mark in words. x: the market that made the new high
const tdMarkSays = (q, x, brief) => `only ${x} made a new ${q.up ? "high" : "low"}, its CVD ${q.up ? "lower" : "higher"}${brief ? "" : ` than at the ${q.up ? "high" : "low"} before`}`;
