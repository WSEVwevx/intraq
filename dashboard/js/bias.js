// The Bias page: the day's reading with its factors, the regime by half-hour, and the replay of the session.

// ---------- Bias page: the reading, its factors and the session's chart

// the saved factor keeps its name (gexpro/bias_study.py reads it); the page says what it is, not what it is said to do
const FACTOR_NAME = {"Magnet strike": "Most-gamma strike"};
const BIAS_FLIP = 0.75, GAUGE_MAX = 2;      // the score that makes a call (gexsys/bias.py), and where the gauge ends
const whole = t => t.replace(/\d{1,3}(?:,\d{3})+\.\d\d(?!\d)/g, x => num(Number(x.replace(/,/g, "")), 0));      // index levels in a sentence, to the point
const BIAS_COLOR = {Bullish: "var(--pos)", Bearish: "var(--neg)", Neutral: "var(--zg)"};
// no cash session today (weekend, holiday): the card shows the latest bias and says so
const biasDay = () => ({"no cash session today": "Latest bias, no session today", "after the close": "Latest bias, after the close"})[sessionPhase(new Date(), data && data.calendar).phase] || "Today's bias";
// the bias's own graded record beside every call (project review, 12 Dec 2026: it was right 26% of 19 calls against a
// 68% always-the-common-direction baseline, yet shown as plain guidance)
function biasRecord(){
  const S = trk && trk.stats && (trk.stats[market] || trk.stats.ALL), bi = S && S.bias;
  if(!bi || !bi.n || bi.rate == null) return null;
  const below = bi.baseline != null && bi.rate <= bi.baseline;
  // study bias v1 (19 Dec 2026, rule D3): no factor has a proven edge yet, so the call never reads as a proven record
  const ci = Array.isArray(bi.ci) ? `, 95% range ${pct(bi.ci[0])}–${pct(bi.ci[1])}` : "";
  // proven: the whole 95% range above always picking the more common direction. Until then the lean carries no colour
  const proven = !below && Array.isArray(bi.ci) && bi.baseline != null && bi.ci[0] > bi.baseline;
  return {below, proven, text: `${below ? "No edge so far" : "No proven edge yet"}: right ${pct(bi.rate)} (${bi.k} of ${bi.n} calls${ci}) · always picking the more common direction: ${pct(bi.baseline)}`};
}
// while the record is on its way its place is kept: the page moved down 23 px when it came (29 Dec 2026). The record's own sentence keeps it,
// so it takes the same lines at every width and in every font; it is not shown and not read out, the waiting mark lies over it
const biasHold = t => `<span class="ck-off" aria-hidden="true">${t}</span>`;
const biasDue = () => !(trk && trk.stats) && !trkBad;
const biasWait = () => trk && trk.stats ? "" : trkBad ? `<div class="bv-rec">Its graded record did not load. It is asked for again with the next update.</div>`
  : `<div class="bv-rec bv-due"><span class="skeleton sk-line">Loading its graded record</span>${biasHold("No edge so far: right 00% (00 of 00 calls, 95% range 00%\u201300%) \u00b7 always picking the more common direction: 00%")}</div>`;
function renderBias(w){
  const b = w.result.bias, old = oldDay(w.result.summary.asof), dayLab = old ? `Bias from ${old}, an earlier session` : biasDay();
  if(!b){ $("biasCard").innerHTML = `<div class="eyebrow">${esc(dayLab)}</div><div>${stateHtml("empty", "No plan: no pre-open reading", `(${w.result.summary.status === "UNAVAILABLE" ? "the last calculation was unavailable: see Data health" : "this reading has no expected move"}). It appears with the next refresh that has levels and an expected move.`)}</div>`; return; }
  const rec = biasRecord(), col = rec && rec.proven ? BIAS_COLOR[b.bias] : "var(--ink2)", ref = b.ref;
  // the plain 1 sigma range, not one squeezed by regime and walls: over 78 graded market-days the squeezed one held 53
  // closes and the plain one 56 (23 Dec 2026). Before the open it is the Cockpit's range; in the session what is left of the day: the cone's own end,
  // priced by today's own options (gexsys/bias.py rest_of_day); the record beside it is the 9:30 AM plan's range
  const T0 = (trk && trk.stats && (trk.stats[market] || trk.stats.ALL)) || {}, emc = T0.em_close, end = b.cone[b.cone.length - 1];
  const wait = biasDue(), emTxt = emc && emc.n ? ` · the 9:30 AM range held ${emc.k} of ${emc.n} closes (68% expected)` : wait ? biasHold(" · the 9:30 AM range held 00 of 00 closes (68% expected)") : "";
  const tb = T0.target_beat, tbTxt = tb && tb.n ? ` · beat "no change" ${tb.k} of ${tb.n} times` : wait ? biasHold(' · beat "no change" 00 of 00 times') : "";
  const tm = iso => new Date(iso).toLocaleTimeString("en-US", {...ET, hour:"numeric", minute:"2-digit"});
  const card = $("biasCard").parentElement; card.classList.add("accent");
  const sg = v => (v > 0 ? "+" : v < 0 ? "\u2212" : "") + num(Math.abs(v)), at = v => 50 + 50 * Math.max(-1, Math.min(1, v / GAUGE_MAX));
  const drift = b.target - ref, win = b.cone_from === "0dte" ? "priced by today's options" : emWindow(((w.result.mapped || w.result.summary).extras || {}).expected_move);
  const side = {positive: "var(--pos)", negative: "var(--neg)"}[b.side] || "var(--ink3)";
  // the type of day counts only the distance to zero gamma, the regime also the size of net gamma: named only when both agree
  const clear = !!b.side && String(b.side).toUpperCase() === w.result.summary.regime, pivot = !b.side || b.side === "pivot",
    reg = w.result.summary.regime, near = !clear && pivot && (reg === "POSITIVE" || reg === "NEGATIVE"),
    dayWord = clear ? b.day_type : near ? (reg === "POSITIVE" ? "Positive" : "Negative") + " gamma" : "No clear regime";
  card.style.setProperty("--accent", clear ? side : "var(--ink3)");
  $("biasCard").innerHTML = `<div class="eyebrow">${dayLab} (positioning model)${esc(refAt(w.result.summary.asof))}</div>
    <div class="bv-top">
      <div class="bv-call"><div class="regime"><span style="color:${clear ? side : near ? regInk(reg) : "var(--ink3)"}">${esc(dayWord)}</span></div>
        <div class="bv-rec">${clear ? "Type of day, from the gamma side. No proven record yet." : near ? "Price is right at zero gamma, so the type of day is open." : reg === "INDETERMINATE" && regWhy(w.result.summary.regime_vote, w.result.summary.etf) ? `The model does not call a side: ${esc(regWhy(w.result.summary.regime_vote, w.result.summary.etf))}.` : "The net gamma and the distance to zero gamma do not both point one way."}</div>
        <div class="bv-day"><span>Direction lean</span><b style="color:${col}">${b.bias === "Bullish" ? "▲" : b.bias === "Bearish" ? "▼" : "◆"} ${b.bias}</b>${b.says_since ? `<span title="A change counts once it has lasted 15 minutes">score: ${esc(b.says)} since ${tm(b.says_since)}</span>` : `<span>${esc(String(b.confidence).toLowerCase())} confidence</span>`}</div>
        ${(r => r ? `<div class="bv-rec${r.below ? " c-warn" : ""}">${esc(r.text)}</div>` : biasWait())(rec)}</div>
      <div class="bv-gauge" role="img" aria-label="Score ${sg(b.score)}. Bearish at ${sg(-BIAS_FLIP)} or less, bullish at ${sg(BIAS_FLIP)} or more.">
        <div class="bv-ends"><span>Bearish</span><b>Score <em style="color:${col}">${sg(b.score)}</em></b><span>Bullish</span></div>
        <div class="bv-track"><i class="neg" style="width:${at(-BIAS_FLIP)}%"></i><i class="pos" style="left:${at(BIAS_FLIP)}%"></i><u></u><b style="left:${at(b.score)}%;background:${col}"></b></div>
        <div class="bv-scale"><span style="left:${at(-BIAS_FLIP)}%">${sg(-BIAS_FLIP)}</span><span style="left:50%">0</span><span style="left:${at(BIAS_FLIP)}%">${sg(BIAS_FLIP)}</span></div>
      </div>
    </div>
    <div class="bv-facts"><div><span>Expected range${b.session.live ? ", now to the close" : ""}</span><b>${num(end[1], 0)} – ${num(end[2], 0)}</b><em>±${num((end[2] - end[1]) / 2, 0)} pts (1σ) ${b.session.live || b.cone_mid === ref ? "around " + num(ref, 0) : "from the last close"}${win ? " · " + win : ""}${emTxt}</em></div>
      <div><span>Base case by the close</span><b>${num(b.target, 0)}</b><em>${Math.abs(drift) < 0.5 ? "no drift expected" : (drift > 0 ? "above " : "below ") + num(ref, 0) + ", the price it starts from"}${tbTxt}</em></div></div>`;
  $("biasSummary").textContent = "";                                    // the strip above says it; replay puts its own hint here
  const asofTxt = new Date(w.result.summary.asof).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}) + " ET";
  $("biasWhen").textContent = old ? `From the ${old} reading (${asofTxt}): not the current session's`
    : b.session.live ? `Session in progress · calculated ${ago(w.result.summary.asof)}` : `${new Date(b.session.open).toLocaleDateString("en-US", {...ET, weekday:"long", month:"short", day:"numeric"})} session · as of ${asofTxt}`;
  const day = b.factors.filter(f => f.name === "Gamma side"), dir = b.factors.filter(f => f.name !== "Gamma side");
  $("biasFactors").innerHTML = day.map(f => `<div class="fx-day"><span>${esc(dayWord)}</span>${esc(whole(f.why))}.</div>`).join("")
    + dir.map(f => { const c = f.score > 0 ? "var(--pos)" : f.score < 0 ? "var(--neg)" : "var(--ink3)", wd = 50 * Math.min(1, Math.abs(f.score));
      return `<div class="fx"><span class="fx-n">${esc(FACTOR_NAME[f.name] || f.name)}</span><span class="fx-bar"><i style="width:${wd}%;${f.score < 0 ? "right" : "left"}:50%;background:${c}"></i></span><b style="color:${c}">${sg(f.score)}</b><span class="fx-why">${esc(whole(f.why))}</span></div>`; }).join("")
    + (dir.length ? `<div class="fx fx-sum"><span class="fx-n">Score</span><span class="fx-bar"></span><b style="color:${col}">${sg(b.score)}</b><span class="fx-why note">${sg(BIAS_FLIP)} or more is bullish, ${sg(-BIAS_FLIP)} or less is bearish. In the session a change counts once it has lasted 15 minutes.</span></div>`
      : `<div>${stateHtml("empty", "No directional factor", "Nothing in the positioning leans either way, so the score is 0 and the bias is neutral.")}</div>`);
  rpSync(b, col);
}

const BIAS_SHORT = {"Call wall": "CW", "Put wall": "PW", "Zero gamma": "ZG", "Abs gamma": "AG", "Max pain 0DTE": "MP", "Base case": "Base"};
const BIAS_LC = {"Call wall": "var(--pos)", "Put wall": "var(--neg)", "Zero gamma": "var(--zg)", "Abs gamma": "var(--ag)", "Max pain 0DTE": "var(--mp)"};
function drawBias(b, col){
  const svg = $("biasChart"), W = Math.max($("biasWrap").clientWidth, 280), H = 420, padT = 14, padB = 30;
  const narrow = W < 520, padL = narrow ? 50 : 70, padR = narrow ? 92 : 132;                // phones: short names, more plot
  const SHORT = BIAS_SHORT;
  const nm = n => narrow ? SHORT[n] || n : n;
  const past = rpPast(b), pp = past.map(p => p[1]), p0 = Math.min(...pp), p1 = Math.max(...pp);             // the session's price so far
  const lv = Object.entries(b.levels || {}).filter(([, p]) => Math.abs(p - b.ref) <= 1.6 * b.expected_move || (p >= p0 && p <= p1));
  const ys = [...b.cone.flatMap(c => [c[1], c[2]]), ...b.path.map(p => p[1]), ...lv.map(([, p]) => p), ...pp];
  const lo = Math.min(...ys) - b.expected_move * 0.08, hi = Math.max(...ys) + b.expected_move * 0.08, T = b.session.minutes;
  const x = m => padL + m / T * (W - padL - padR), y = p => padT + (hi - p) / (hi - lo) * (H - padT - padB);
  const open = new Date(b.session.open);
  const clock = m => new Date(open.getTime() + m * 60000).toLocaleTimeString("en-US", {...ET, hour:"numeric", minute:"2-digit"});
  let g = "";
  for(let i = 0; i <= 6; i++){ const p = lo + (hi - lo) * i / 6; g += `<line x1="${padL}" x2="${W-padR}" y1="${y(p)}" y2="${y(p)}" stroke="var(--line)"/><text x="${padL-8}" y="${y(p)+4}" text-anchor="end">${num(p,0)}</text>`; }
  const every = [60, 120, 180].find(s => (W - padL - padR) * s / T >= (narrow ? 44 : 64)) || 180;     // ticks that never collide
  for(let m = 30; m <= T; m += every){ g += `<line x1="${x(m)}" x2="${x(m)}" y1="${padT}" y2="${H-padB}" stroke="var(--line)"/><text x="${x(m)}" y="${H-10}" text-anchor="middle">${narrow ? clock(m).replace(":00", "") : clock(m)}</text>`; }
  // the cone
  g += `<polygon points="${b.cone.map(c => `${x(c[0])},${y(c[2])}`).join(" ")} ${b.cone.slice().reverse().map(c => `${x(c[0])},${y(c[1])}`).join(" ")}" fill="${col}" fill-opacity=".1" stroke="${col}" stroke-opacity=".5" stroke-width="1"/>`;
  // key levels with collision-free labels
  const LC = BIAS_LC;
  lv.forEach(([n, p]) => { g += `<line x1="${padL}" x2="${W-padR}" y1="${y(p)}" y2="${y(p)}" stroke="${LC[n]}" stroke-width="1.3" stroke-dasharray="${n === "Zero gamma" ? "6 4" : "2 3"}"/>`; });
  // levels at the same (rounded) price share one label: "Put wall · Abs gamma 7,021"
  const merged = list => Object.values(list.reduce((acc, [n, p]) => {
    const k = num(p, 0);
    (acc[k] = acc[k] || {p, names: [], color: LC[n]}).names.push(n);
    return acc;
  }, {}));
  const fits = t => t.length * 6.4 <= padR - 12;          // ~6.4 px a character at the chart's 11 px font
  const named = (names, p) => { const t = `${names.map(nm).join(" · ")} ${num(p,0)}`; return fits(t) ? t : `${names.map(n => SHORT[n] || n).join(" · ")} ${num(p,0)}`; };
  const labels = [...merged(lv).map(m => [m.p, named(m.names, m.p), m.color]), [b.target, named(["Base case"], b.target), col]];
  let last = -1e9;
  labels.sort((a, c) => y(a[0]) - y(c[0])).forEach(([p, t, c]) => { const ly = Math.max(y(p) + 4, last + 14); last = ly; g += `<text x="${W-padR+8}" y="${ly}" style="fill:${c}">${esc(t)}</text>`; });
  // levels too far away to draw at this scale: named at the edge they lie beyond (farthest outermost)
  const off = merged(Object.entries(b.levels || {}).filter(([n, p]) => p != null && !lv.some(([m]) => m === n))).sort((a, c) => c.p - a.p);
  // text inside the plot sits on a plate, so no level line runs through it
  const tag = (X, ly, t, fill, end) => { const w = t.length * 6.4 + 8; return `<rect x="${end ? X - w + 4 : X - 4}" y="${ly - 10}" width="${w}" height="13" rx="2" fill="var(--panel)"/><text x="${X}" y="${ly}"${end ? ' text-anchor="end"' : ""} style="fill:${fill}">${esc(t)}</text>`; };
  const edge = (m, ly, arrow) => tag(W - padR - 6, ly, `${arrow} ${m.names.map(nm).join(" · ")} ${num(m.p,0)}`, m.color, true);
  off.filter(m => m.p > b.ref).forEach((m, i) => { g += edge(m, padT + 12 + (i + (narrow ? 1 : 0)) * 14, "↑"); });     // phones: under the "open" tag
  off.filter(m => m.p <= b.ref).reverse().forEach((m, i) => { g += edge(m, H - padB - 8 - i * 14, "↓"); });
  // price so far, path, start and now markers
  if(past.length > 1) g += `<polyline fill="none" stroke="var(--ink)" stroke-width="1.6" stroke-linejoin="round" points="${past.map(p => `${x(p[0] + 1)},${y(p[1])}`).join(" ")}"/>`;
  g += `<polyline fill="none" stroke="${col}" stroke-width="2.5" stroke-linejoin="round" points="${b.path.map(p => `${x(p[0])},${y(p[1])}`).join(" ")}"/>`;
  const s0 = b.path[0];
  g += `<circle cx="${x(s0[0])}" cy="${y(s0[1])}" r="5" fill="${col}" stroke="var(--panel)" stroke-width="2"/>`;
  if(b.session.live) g += `<line x1="${x(s0[0])}" x2="${x(s0[0])}" y1="${padT}" y2="${H-padB}" stroke="var(--ink3)" stroke-dasharray="3 3"/>` + tag(x(s0[0]) + 6, padT + 12, "now", "var(--ink2)");
  else g += tag(x(0) + 6, padT + 12, "open", "var(--ink2)");
  const pe = b.path.at(-1);
  g += `<circle cx="${x(pe[0])}" cy="${y(pe[1])}" r="4" fill="var(--panel)" stroke="${col}" stroke-width="2"/>`;
  svg.setAttribute("width", W); svg.setAttribute("height", H); svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML = g;
  $("pathSw").style.background = col; $("coneSw").style.background = col; $("biasPast").hidden = past.length < 2;
  document.querySelectorAll("#biasLegend [data-lv]").forEach(el => { el.hidden = !(lv.some(([n]) => n === el.dataset.lv) || off.some(m => m.names.includes(el.dataset.lv))); });   // only what is shown
  const tip = $("biasTip");
  svg.onmousemove = e => {
    const r = svg.getBoundingClientRect(), mx = (e.clientX - r.left - padL) / (W - padL - padR) * T;
    const was = mx < s0[0] && past.filter(p => p[0] + 1 <= mx).at(-1);
    if(was){ tip.innerHTML = `${clock(was[0] + 1)} ET<br>Price <b>${num(was[1])}</b>`; return tipAt(tip, Math.min(x(was[0] + 1) + 12, W - 170), (y(was[1]) - 30)); }
    let i = 0; b.path.forEach((p, k) => { if(Math.abs(p[0] - mx) < Math.abs(b.path[i][0] - mx)) i = k; });
    const p = b.path[i], c = b.cone[i];
    tip.innerHTML = `${clock(p[0])} ET<br>Base case <b style="color:${col}">${num(p[1], 0)}</b><br><span class="c-ink3">1σ ${num(c[1],0)} – ${num(c[2],0)}</span>`;
    tipAt(tip, Math.min(x(p[0]) + 12, W - 170), (y(p[1]) - 30));
  };
  svg.onmouseleave = () => { tip.classList.remove("on"); };
}

// ---------- Regime by half-hour: the levels ledger's rows (gexpro/ledger.py view), the shown source, its last five
// days. A cell is one paste slot, coloured by the regime of the newest calculation at or before it (the row's `calc`,
// never the paste: no look-ahead); a slot not yet due is not drawn. A stronger colour = more net gamma, against the largest shown.
const lg = {m: null, d: null, at: 0, wait: null};
const lgUrl = m => STATIC ? `data/ledger-${m}.json` : `/api/ledger?market=${encodeURIComponent(m)}`;
const lgDay = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {weekday: "short", month: "short", day: "numeric", timeZone: "UTC"});
async function loadLedger(){
  const m = market;
  if(lg.m === m && lg.d && Date.now() - lg.at < 60e3) return renderLedger();
  if(lg.m !== m && lg.wait !== m){                       // another market's cells never stay up under this one
    $("lgSub").textContent = "";
    $("lgBody").innerHTML = `<div class="skeleton">Loading</div>`;
  }
  if(lg.wait === m) return;                              // one request at a time per market
  lg.wait = m;
  let d;
  try { const r = await fetchFresh(lgUrl(m)); d = r.ok ? await r.json() : {error: `the levels ledger answered HTTP ${r.status}`}; }
  catch(e){ d = {error: "the levels ledger did not answer"}; }
  lg.wait = null;
  if(m !== market) return;
  Object.assign(lg, {m, d, at: Date.now()});
  renderLedger();
}
function lgTip(r, src){
  const t = `${lgDay(r.slot.slice(0, 10))} ${etTime(r.slot)} ET`;
  if(!r.calc) return `${t} · no levels: ${r.why || "no calculation"}`;
  const c = r.calc, z = (c.levels || {}).zero_gamma;
  const word = {POSITIVE: "positive gamma", NEGATIVE: "negative gamma", INDETERMINATE: "no clear regime"}[c.regime] || "regime unknown";
  return `${t} · ${word} · net ${money(c.net)} per 1%`
    + (z ? ` · zero gamma ${num(z.index, 0)}${z.fut != null ? ` (futures ${num(z.fut, 2)})` : ""}` : "")
    + ` · ${src}, calculated ${etTime(c.asof)} ET` + (c.cloud ? `, from the cloud capture${c.sealed ? ", sealed by GitHub" : ""}` : "")
    + (r.rebuilt ? " · row written after its slot, from the saved calculations" : "");
}
function renderLedger(){
  const L = lg.d, body = $("lgBody");
  if(lg.m !== market) return;
  if(!L || L.error || !(L.days || []).length){
    $("lgSub").textContent = "";
    body.innerHTML = `<div class="expl">Unavailable: ${esc(L ? L.error || L.why || "no ledger day yet" : "loading")}.</div>`;
    return;
  }
  const rows = L.days.flatMap(d => d.rows), got = rows.filter(r => r.calc);
  const mx = Math.max(1, ...got.map(r => Math.abs(r.calc.net || 0)));
  const n = Math.max(...L.days.map(d => d.slots));
  const src = `${L.source} (${L.where})`;
  $("lgSub").textContent = `${L.source} · ${L.where} · ${got.length} of ${rows.length} half-hours with levels · as of ${got.length ? `${lgDay(got[got.length - 1].slot.slice(0, 10))} ${etTime(got[got.length - 1].slot)} ET` : "-"}`;
  const cell = r => {                                     // three shades: under a third, under two thirds, the rest
    const c = r.calc, k = !c ? "none" : ({POSITIVE: "pos", NEGATIVE: "neg"})[c.regime] || "ind";
    const f = c && k !== "ind" ? Math.abs(c.net || 0) / mx : 1, s = f < 1 / 3 ? " s1" : f < 2 / 3 ? " s2" : "";
    return `<i class="lg-c ${k}${s}${r.cash ? " cash" : ""}" title="${esc(lgTip(r, src))}"></i>`;
  };
  const pad = d => `<i class="lg-c pad"></i>`.repeat(Math.max(0, n - d.rows.length));   // slots not due yet: blank
  const full = L.days.find(d => d.slots === n && d.rows.length === n) || L.days[L.days.length - 1];
  const marks = full.rows.map((r, i) => {
    const h = new Date(r.slot).toLocaleTimeString("en-US", {...ET, hour: "2-digit", minute: "2-digit", hourCycle: "h23"});
    const first = r.cash && !(full.rows[i - 1] || {}).cash, lastCash = r.cash && !(full.rows[i + 1] || {}).cash;
    return `<span>${/^(00|06|12|18):00$/.test(h) || first || lastCash ? etTime(r.slot).replace(":00", "") : ""}</span>`;
  }).join("");
  body.innerHTML = `<div class="lg">`
    + L.days.map(d => `<div class="lg-row"><span class="lg-day">${lgDay(d.day)}</span><div class="lg-cells">${d.rows.map(cell).join("")}${pad(d)}</div></div>`).join("")
    + `<div class="lg-row lg-axis"><span class="lg-day"></span><div class="lg-cells">${marks}</div></div></div>`
    + `<div class="lg-legend"><span><i class="lg-c pos"></i>Positive gamma</span><span><i class="lg-c neg"></i>Negative gamma</span>`
    + (got.some(r => !({POSITIVE: 1, NEGATIVE: 1})[r.calc.regime]) ? `<span><i class="lg-c ind"></i>No clear regime</span>` : "")
    + `<span><i class="lg-c none"></i>No levels saved (hover for why)</span><span>Underline: the cash session · stronger color: more net gamma</span></div>`;
}

// ---------- Bias replay: the session's levels as the site had them, minute by minute (gexsys/timeline.py).
// Nothing after the slider's minute is drawn or used: not price, not a level, not the axis range. At the right end
// ("Live") the chart is drawBias's own, untouched.
const rp = {tl: null, key: null, ver: null, stale: true, min: null, b: null, col: null, busy: null, empty: false, idx: -1, at: 0};
// the futures' closed bars of the session under way, up to now: the live chart's left side ([] on a finished session)
const rpPast = b => rp.tl && b.session.live && Date.parse(rp.tl.session.open) === Date.parse(b.session.open) ? rp.tl.price.filter(p => p[0] + 1 <= b.path[0][0]) : [];
const RP_GAP_S = 600;                   // no saved snapshot for 10 minutes: the page says the levels are held
const rpUrl = () => STATIC ? `data/bias-history-${market}.json` : `/api/bias-history?market=${encodeURIComponent(market)}`;
const rpTime = (tl, sec) => new Date(Date.parse(tl.session.open) + sec * 1000).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit"});
const rpDay = tl => new Date(tl.session.open).toLocaleDateString("en-US", {...ET, weekday: "short", month: "short", day: "numeric"});

function rpSync(b, col){
  rp.b = b; rp.col = col;
  if(rp.key !== market) Object.assign(rp, {tl: null, key: market, stale: true, min: null, empty: false, idx: -1, at: 0});
  if(data && rp.ver !== data.now){ rp.ver = data.now; rp.stale = true; }       // a new refresh: fetch again when needed
  $("biasReplay").hidden = rp.empty;
  if(rp.min == null){
    rpLive(true);
    if(b.session.live && page === "bias" && rp.stale && Date.now() - rp.at > 55e3){       // the price so far: a new bar a minute
      rp.at = Date.now();
      rpLoad().then(() => {
        if(rp.stale || !rp.tl.price.length) rp.at = Date.now() - 45e3;      // no answer, or no price in it (an app just started): ask again soon
        if(rp.min == null && rp.tl && page === "bias") drawBias(rp.b, rp.col);
      });
    }
    return;
  }
  rpLoad().then(() => { if(rp.min != null){ rpBounds(); drawReplay(); } });     // scrubbing: the slider stays put
  rpMode(false);
  drawReplay();
}
async function rpLoad(){
  if(rp.tl && !rp.stale) return rp.tl;
  if(rp.busy && rp.want !== market) await rp.busy;           // the other market's answer, dropped when it comes: then ask for this one
  if(!rp.busy) rp.busy = (async () => {
    const want = rp.want = market;
    try {
      const tl = await okJson(await fetchFresh(rpUrl()));
      if(want === market){ rp.tl = tl; rp.stale = false; rp.empty = !tl.rows.length; rpMarks(); }
    } catch(e){ /* keep the copy we have */ }
    finally { rp.busy = null; }
  })();
  await rp.busy;
  return rp.tl;
}
function rpBounds(){
  const s = $("rpSlider"), tl = rp.tl;
  if(!tl) return;
  s.max = Math.max(1, tl.session.now_minute);
  if(rp.min != null && rp.min >= +s.max) rp.min = +s.max - 1;
  rpFill();
}
function rpFill(){ const s = $("rpSlider"); s.style.setProperty("--p", (100 * s.value / (s.max || 1)) + "%"); }
function rpMarks(){
  const tl = rp.tl, max = Math.max(1, tl.session.now_minute), at = m => `${Math.min(100, 100 * m / max)}%`;
  let h = tl.rows.filter(r => r.at(-1)).map(r => `<b style="left:${at(r[0])}"></b>`).join("");      // options levels that moved
  const seen = tl.seen.filter(sv => sv >= 0).concat([tl.session.now_minute * 60]);
  for(let k = 1; k < seen.length; k++) if(seen[k] - seen[k - 1] > RP_GAP_S)
    h += `<s style="left:${at(seen[k - 1] / 60)};width:${Math.min(100, 100 * (seen[k] - seen[k - 1]) / 60 / max)}%"></s>`;
  $("rpMarks").innerHTML = h;
  $("biasReplay").hidden = rp.empty;
}
const RP_TEXT = {};                     // the chart card's own words, put back on Live
const rpWord = () => rp.b && rp.b.session.live ? "Live" : "Latest";      // "Live" with a green dot stood there with the market shut (24 Dec 2026)
function rpMode(live){
  const h = $("biasWhen").parentElement.querySelector("h2"), foot = $("biasLegend").nextElementSibling;
  if(!RP_TEXT.h) Object.assign(RP_TEXT, {h: h.textContent, foot: foot.textContent});
  h.textContent = live ? RP_TEXT.h : "The session as it happened";
  foot.textContent = live ? RP_TEXT.foot : "Each line is where the site had that level at the time (faint: earlier values). Levels come from the options data saved at the time, placed at the minute they were fetched; nothing after the cursor is shown.";
  if(!live && rp.tl){
    $("biasWhen").textContent = `Replay · ${rpDay(rp.tl)} · saved snapshots${rp.tl.estimated ? " · futures mapping estimated" : ""}`;
    $("biasSummary").textContent = "Drag the slider, or use ← → (Shift for 15 minutes). " + rpWord() + " or End returns to now.";
  }
  $("rpLive").setAttribute("aria-pressed", live); $("rpLive").lastChild.nodeValue = rpWord(); $("rpLive").classList.toggle("off", rpWord() !== "Live");
  $("biasReplay").classList.toggle("on", !live);
  document.querySelectorAll("#biasLegend [data-live]").forEach(el => { el.hidden = !live; });
  document.querySelectorAll("#biasLegend [data-rp]").forEach(el => { el.hidden = live; });
  $("biasChart").setAttribute("aria-label", live ? "Illustrative path for the session with expected-move cone and key levels"
    : "Replay: futures price and the key levels as they were at the chosen minute");
}
function rpLive(fromRender){
  const s = $("rpSlider"), b = rp.b;
  rp.min = null; rp.idx = -1;
  s.max = rp.tl && !rp.stale ? Math.max(1, rp.tl.session.now_minute)
    : b.session.live ? Math.max(1, Math.floor((Date.now() - Date.parse(b.session.open)) / 60000)) : 390;
  s.value = s.max; s.setAttribute("aria-valuetext", rpWord()); rpFill(); rpMode(true);
  $("rpRead").textContent = `Drag to replay ${b.session.live ? "today's session" : "the last session"}${b.via ? ` (from the ${b.via}: this PC saw less of it)` : ""}`;
  if(fromRender) drawBias(b, rp.col);
  else renderBias(curW());
}
// one redraw per screen frame, however many input events a drag sends
let rpFrame = 0;
const rpDraw = () => { if(!rpFrame) rpFrame = requestAnimationFrame(() => { rpFrame = 0; drawReplay(); }); };
async function rpInput(){
  const s = $("rpSlider");
  rpFill();
  if(+s.value >= +s.max) return rpLive();
  rp.min = +s.value;
  if(!rp.tl){
    $("rpRead").innerHTML = `<span class="skeleton sk-line">Loading the session</span>`;
    await rpLoad();
    if(!rp.tl || rp.empty){ rp.min = null; $("biasReplay").hidden = true; return renderBias(curW()); }
    rpBounds();
    if(rp.min == null) return;
  } else if(rp.stale) rpLoad().then(() => { if(rp.min != null){ rpBounds(); rpDraw(); } });   // keep dragging on the copy we have
  if(!$("biasReplay").classList.contains("on")) rpMode(false);
  rpDraw();
}

function drawReplay(){
  const tl = rp.tl, m = rp.min, col = rp.col;
  if(!tl || m == null) return;
  const svg = $("biasChart"), W = Math.max($("biasWrap").clientWidth, 280), H = 420, padT = 14, padB = 30;
  const narrow = W < 520, padL = narrow ? 50 : 70, padR = narrow ? 92 : 132, T = tl.session.minutes;
  const nm = n => narrow ? BIAS_SHORT[n] || n : n;
  const rows = tl.rows, cols = tl.cols;
  let i = -1;
  while(i + 1 < rows.length && rows[i + 1][0] <= m) i++;
  const cur = i >= 0 ? rows[i] : null;
  const px = tl.price.filter(p => p[0] + 1 <= m);                       // bars closed by the slider's minute
  const ref = px.length ? px.at(-1)[1] : cur ? cur.slice(1, -2).find(v => v != null) : null;
  const seen = tl.seen.filter(sv => sv <= m * 60).at(-1);
  const age = seen == null ? null : m * 60 - Math.max(0, seen);
  // readout
  $("rpSlider").setAttribute("aria-valuetext", `${rpTime(tl, m * 60)} Eastern`);
  $("rpRead").innerHTML = `<b>${rpTime(tl, m * 60)}</b> · ` + (seen == null ? "no levels yet" : age > RP_GAP_S ? `levels as of ${rpTime(tl, seen)}` : `levels ${rpTime(tl, seen)}`);
  if(ref == null){
    svg.innerHTML = `<text class="f-ink3" x="${W / 2}" y="${H / 2}" text-anchor="middle">Nothing saved yet at this time</text>`;
    return;
  }
  // the price axis: only what was known by m. It is held steady while dragging: levels count when they are near the
  // price range so far (which only widens as the session goes on), and the ends snap to round grid steps, so the
  // scale changes only when price or a level crosses a gridline, not every minute
  const p0 = px.length ? px[0][1] : ref, pmin = px.length ? Math.min(...px.map(p => p[1])) : ref, pmax = px.length ? Math.max(...px.map(p => p[1])) : ref;
  const reach = p0 * 0.012, near = v => v != null && v >= pmin - reach && v <= pmax + reach;
  let lo = pmin, hi = pmax;
  for(let k = 0; k <= i; k++) cols.forEach((n, c) => { const v = rows[k][c + 1]; if(near(v)){ lo = Math.min(lo, v); hi = Math.max(hi, v); } });
  const raw = Math.max(hi - lo, p0 * 0.004) / 5, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(f => f * mag).find(st => st >= raw);
  lo = Math.floor((lo - step * 0.25) / step) * step; hi = Math.ceil((hi + step * 0.25) / step) * step;
  const x = mm => padL + mm / T * (W - padL - padR), y = p => padT + (hi - p) / (hi - lo) * (H - padT - padB);
  const clock = mm => rpTime(tl, mm * 60);
  let g = `<defs><clipPath id="rpClip"><rect x="${padL}" y="${padT}" width="${W - padL - padR}" height="${H - padT - padB}"/></clipPath>` +
    `<pattern id="rpHatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="var(--line2)" stroke-width="1"/></pattern></defs>`;
  for(let p = lo; p <= hi + step / 2; p += step){ g += `<line x1="${padL}" x2="${W-padR}" y1="${y(p)}" y2="${y(p)}" stroke="var(--line)"/><text x="${padL-8}" y="${y(p)+4}" text-anchor="end">${num(p, step < 1 ? 2 : 0)}</text>`; }
  const every = [60, 120, 180].find(sp => (W - padL - padR) * sp / T >= (narrow ? 44 : 64)) || 180;
  for(let mm = 30; mm <= T; mm += every){ g += `<line x1="${x(mm)}" x2="${x(mm)}" y1="${padT}" y2="${H-padB}" stroke="var(--line)"/><text x="${x(mm)}" y="${H-10}" text-anchor="middle">${narrow ? clock(mm).replace(":00", "") : clock(mm)}</text>`; }
  // after m: not known yet, so nothing is drawn there
  if(m < T) g += `<rect x="${x(m)}" y="${padT}" width="${x(T) - x(m)}" height="${H - padT - padB}" fill="url(#rpHatch)" opacity=".7"/>`;
  // each level's history up to m: faint steps, the value in force at m solid (it flashes when it has just changed)
  let body = "";
  cols.forEach((n, c) => {
    let d = "", seg = "";
    for(let k = 0; k <= i; k++){
      const v = rows[k][c + 1], pv = k ? rows[k - 1][c + 1] : null, x0 = x(rows[k][0]), x1 = x(k < i ? rows[k + 1][0] : m);
      if(v == null) continue;
      if(pv != null && pv !== v) d += `M${x0},${y(pv)}V${y(v)}`;
      if(k < i) d += `M${x0},${y(v)}H${x1}`; else seg = `M${x0},${y(v)}H${x1}`;
    }
    const moved = i > 0 && rows[i][c + 1] != null && (rows[i].at(-1) & (1 << c)) && rp.idx !== i;
    const dash = n === "Zero gamma" ? "6 4" : "2 3";
    if(d) body += `<path d="${d}" fill="none" stroke="${BIAS_LC[n]}" stroke-width="1.1" stroke-dasharray="${dash}" opacity=".45"/>`;
    if(seg) body += `<path d="${seg}" fill="none" stroke="${BIAS_LC[n]}" stroke-width="1.6" stroke-dasharray="${dash}"${moved ? ' class="rp-flash"' : ""}/>`;
  });
  if(px.length > 1) body += `<polyline fill="none" stroke="var(--ink)" stroke-width="1.6" stroke-linejoin="round" points="${px.map(p => `${x(p[0] + 1)},${y(p[1])}`).join(" ")}"/>`;
  g += `<g clip-path="url(#rpClip)">${body}</g>`;
  // the cursor at m
  g += `<line x1="${x(m)}" x2="${x(m)}" y1="${padT}" y2="${H-padB}" stroke="${col}" stroke-width="1.2"/>`;
  if(px.length) g += `<circle cx="${x(px.at(-1)[0] + 1)}" cy="${y(ref)}" r="4" fill="var(--ink)" stroke="var(--panel)" stroke-width="2"/>`;
  g += `<text class="f-ink2" x="${Math.min(x(m) + 6, W - padR - 44)}" y="${padT + 12}">${esc(clock(m))}</text>`;
  if(age != null && age > RP_GAP_S) g += `<text class="f-ink3" x="${padL + 8}" y="${padT + 12}">levels held since ${esc(rpTime(tl, seen))}: no newer ones were saved</text>`;
  // labels: the values in force at m (same-price levels share one), with the last change if it is under 15 min old
  const lastMove = c => {
    for(let k = i; k > 0; k--) if(rows[k].at(-1) & (1 << c))           // the options level moved, not just the basis
      return m - rows[k][0] <= 15 && rows[k - 1][c + 1] != null && rows[k][c + 1] != null ? rows[k][c + 1] - rows[k - 1][c + 1] || null : null;
    return null;
  };
  const live = cur ? cols.map((n, c) => [n, cur[c + 1], c]).filter(([, v]) => v != null) : [];
  const groups = list => Object.values(list.reduce((acc, [n, p, c]) => {
    const k = num(p, 0), d = lastMove(c);
    (acc[k] = acc[k] || {p, names: [], color: BIAS_LC[n], mv: null}).names.push(n);
    if(d) acc[k].mv = d;
    return acc;
  }, {}));
  const onChart = v => near(v) && v >= lo && v <= hi;
  const inn = groups(live.filter(([, v]) => onChart(v))), out = groups(live.filter(([, v]) => !onChart(v))).sort((a, c) => c.p - a.p);
  let last = -1e9;
  inn.sort((a, c) => y(a.p) - y(c.p)).forEach(gp => {
    const ly = Math.max(y(gp.p) + 4, last + 14); last = ly;
    const mv = gp.mv ? ` <tspan class="f-ink2">${gp.mv > 0 ? "▲" : "▼"}</tspan>` : "";      // moved in the last 15 min
    g += `<text x="${W-padR+8}" y="${ly}" style="fill:${gp.color}">${esc(gp.names.map(nm).join(" · "))} ${num(gp.p,0)}${mv}</text>`;
  });
  const edge = (gp, ly, arrow) => `<text x="${W-padR-6}" y="${ly}" text-anchor="end" style="fill:${gp.color}">${arrow} ${esc(gp.names.map(nm).join(" · "))} ${num(gp.p,0)} (${gp.p > ref ? "+" : ""}${num(gp.p - ref,0)})</text>`;
  out.filter(gp => gp.p > ref).forEach((gp, k) => { g += edge(gp, padT + 12 + (k + 1) * 14, "↑"); });     // under the time label
  out.filter(gp => gp.p <= ref).reverse().forEach((gp, k) => { g += edge(gp, H - padB - 8 - k * 14, "↓"); });
  rp.idx = i;
  svg.setAttribute("width", W); svg.setAttribute("height", H); svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML = g;
  document.querySelectorAll("#biasLegend [data-lv]").forEach(el => { el.hidden = !live.some(([n]) => n === el.dataset.lv); });
  // hover: what was known at the hovered minute, never past m
  const tip = $("biasTip");
  svg.onmousemove = e => {
    const r = svg.getBoundingClientRect(), mm = Math.max(0, Math.min(m, Math.round((e.clientX - r.left - padL) / (W - padL - padR) * T)));
    const bar = px.filter(p => p[0] + 1 <= mm).at(-1);
    let k = -1;
    while(k + 1 <= i && rows[k + 1][0] <= mm) k++;
    const lv = k >= 0 ? cols.map((n, c) => [n, rows[k][c + 1], k > 0 && rows[k - 1][c + 1] != null && (rows[k].at(-1) & (1 << c)) ? rows[k][c + 1] - rows[k - 1][c + 1] : 0]).filter(([, v]) => v != null) : [];
    tip.innerHTML = `${clock(mm)} ET${bar ? `<br>Price <b>${num(bar[1])}</b>` : ""}${lv.map(([n, v, d]) => `<br><span style="color:${BIAS_LC[n]}">${esc(n)}</span> ${num(v)}${d ? ` <span class="c-ink3">${d > 0 ? "+" : ""}${num(d)}</span>` : ""}`).join("")}`;
    tipAt(tip, Math.min(x(mm) + 12, W - 190), (bar ? Math.max(0, y(bar[1]) - 30) : padT));
  };
  svg.onmouseleave = () => { tip.classList.remove("on"); };
}
(() => {
  const s = $("rpSlider");
  ["pointerdown", "focus"].forEach(ev => s.addEventListener(ev, () => { rpLoad(); }));
  s.addEventListener("input", rpInput);
  s.addEventListener("keydown", e => {
    if(e.shiftKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")){
      e.preventDefault();
      s.value = Math.max(0, Math.min(+s.max, +s.value + (e.key === "ArrowRight" ? 15 : -15)));
      rpInput();
    }
  });
  $("rpLive").addEventListener("click", () => { if(rp.min != null) rpLive(); });
})();
