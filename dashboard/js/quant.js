// The Quant page (this PC only): odds, options and volatility, and the flow test.
// ---------- Quant desk (local app only; gexpro/quant.py)
let quant = null, quantPrev = {};
const quantWhy = e => e.said ? e.said.replace(/^Unavailable: /, "") : offline(e);      // the service's own reason, else what went wrong
async function loadQuant(){
  const flow = loadFlow();
  if(STATIC || !API.quant){ quant = {status: "unavailable", why: "computed on this PC only"}; return renderQuant(); }
  const want = market;
  // the other market's odds and dollars must not stand under this one's name while its own are on their way
  if(quant && quant._market !== want){ $("quantView").classList.add("qt-wait"); $("qtSub").innerHTML = `<span class="skeleton sk-line">Loading</span>`; }
  let got;
  try { got = await okJson(await fetchFresh(`${API.quant}?market=${encodeURIComponent(want)}`)); }
  catch(e){ got = {status: "unavailable", why: quantWhy(e)}; }
  if(want !== market) return;                              // switched meanwhile: that market's own answer is coming
  quant = got; quant._market = want;
  $("quantView").classList.remove("qt-wait");
  renderQuant();
  await flow;                                              // the page stands when both are in (pageLoad)
}
setInterval(() => { if(page === "quant" && !document.hidden) loadQuant(); }, 60000);
// Who bought, who sold (gexpro/flow_study.py, studies/positioning_v2.json): this PC only
let flowRes = null;
async function loadFlow(){
  if(STATIC){ $("qtFlowCard").hidden = true; return; }
  try { flowRes = await okJson(await fetchFresh("/api/flow")); } catch(e){ flowRes = {bad: quantWhy(e)}; }
  renderFlow();
}
function renderFlow(){
  const F = flowRes;
  if(!F) return;                                           // its first answer is on the way
  if(F.bad){ $("qtFlowSub").textContent = ""; $("qtFlow").innerHTML = `<div class="qt-na">${esc(F.bad)}</div>`; return; }
  const M = F.measures || {}, mk = market === "ES" ? "ES" : "NQ", L = (F.live || {})[mk] || {};
  const B = x => `${x < 0 ? "−" : "+"}$${num(Math.abs(x) / 1e9, 1)}B`, n0 = x => num(x, 0), sg = x => `${x < 0 ? "−" : "+"}${n0(Math.abs(x))}`;
  $("qtFlowSub").textContent = L.to ? `${sday(L.session)} to ${etTime(new Date(L.to * 1000).toISOString())} ET · ${qtPc(L.coverage)} of near-term volume has a side` : "";
  let html = "";
  if(!L.enough) html = `<div class="qt-na">${esc(L.why || `Only ${qtPc(L.coverage)} of near-term volume has a side (80% needed): the stream missed part of the session.`)}</div>`;
  else {
    const row = (k, name) => { const [b, s] = L.customers.all[k]; return `<tr><td>${name}</td><td class="m">${n0(b)}</td><td class="m">${n0(s)}</td><td class="m"><b>${sg(b - s)}</b></td></tr>`; };
    const g = L.gamma, same = g.trades * g.assumed > 0, now = L.session === etDay(new Date()), day = now ? "today" : sday(L.session);
    html = `<div class="qt-half"><table class="qt-tbl"><tr><th>Customers, ${mk === "ES" ? "SPX" : "NDX"} contracts</th><th>Bought</th><th>Sold</th><th>Net</th></tr>${row("call", "Calls")}${row("put", "Puts")}</table><div>
      <div class="kv"><span>Dealer gamma from ${day}'s trades</span><b class="${g.trades >= 0 ? "c-pos" : "c-neg"}">${B(g.trades)}</b></div>
      <div class="kv"><span>Dealer gamma the levels assume</span><b class="${g.assumed >= 0 ? "c-pos" : "c-neg"}">${B(g.assumed)}</b></div>
      <div class="expl mt-1">${now ? "Today" : day}'s trades put dealers on the ${same ? "same side as" : "opposite side to"} the model. $ per 1% move, at the ${etTime(L.asof)} ET calculation.</div></div></div>`;
  }
  $("qtFlow").innerHTML = html + `<div class="qt-meta">${M.status === "tested" ? `test (sessions 31-60): ${Object.entries(M.test || {}).map(([k, v]) => `${k} ${esc(v.verdict || "-")}`).join(" · ")}`
    : `does it describe afternoons better? ${M.qualifying_days || 0} of ${M.need || 60} sessions so far`} · ${defVer(F.definition)} ${F.hash}</div>${F.error ? `<div class="qt-meta">last run failed: ${esc(F.error)}</div>` : ""}`;
}
const defVer = p => { const m = /[_/]v(\d+)\.json$/.exec(p || ""); return m ? `v${m[1]}` : (p || ""); };     // studies/rules/x_v1.json, studies/x/v1.json -> v1 (the path on hover)
const qtWhen = iso => iso ? `${sday(new Date(iso).toLocaleDateString("en-CA", ET))} ${etTime(iso)} ET` : "-";
function qtK(key, label, val, meta, tone){
  key = market + ":" + key;                          // a market switch is not a change
  const fresh = quantPrev[key] !== undefined && quantPrev[key] !== val;
  quantPrev[key] = val;
  return `<div class="qt-k"><div class="qt-lab">${esc(label)}</div><div class="qt-big${tone ? " " + tone : ""}${fresh ? " qt-new" : ""}">${val}</div><div class="qt-meta">${meta}</div></div>`;
}
// the futures ratio frozen with a session's 9:30 AM plan, while the Cockpit is still on that session; else null
const openMap = (r, session) => { const op = r && r.session && r.session.open;
  return op && op.factor && etDay(new Date(op.asof)) <= session && etDay(new Date(r.summary.asof)) === session ? op : null; };
// Quant's plan prices as the Cockpit prints them: futures points, at the ratio frozen at that session's open (its own plan's),
// before the open at the ratio of now; null (index points then) once the Cockpit has moved on to the next session
function qtFut(O){
  const w = data && data.workers.find(w => w.market === (quant && quant.market) && w.result), r = w && w.result, op = r && r.session && r.session.open;
  const m = op && op.factor ? openMap(r, O.session) : O.mode === "final" ? null : r && r.mapped && r.mapped.mapping;
  return m && m.factor ? {p: x => futPx(x, m.factor, m.offset), d: x => x * m.factor, now: r.mapped || {}} : null;
}
const QT_NOW = {ZG: "zero_gamma", CW: "call_wall", PW: "put_wall", Ab1: "abs_gamma"}, qtKey = k => k === "Ab1" ? "AG" : k;       // the definition's key for the every-expiry strike the other pages call AG
const QT_SRC = {tradier: "Tradier chain", occ: "OCC estimate"};      // the plan's source, as the Alpha Ledger names it
const qtPc = v => v == null ? "-" : num(100 * v, 0) + "%";
const qtCi = c => c ? `${num(100 * c[0], 0)}–${num(100 * c[1], 0)}` : "";
// a rate's 95% range and its count: in a narrow cell they part between them, never inside ("26-58 · n" over "32")
const qtCn = (c, n) => `<span class="qt-dim"><span class="nw">${qtCi(c)} ·</span> <span class="nw">n ${n}</span></span>`;
// a close past a level needs a touch: where the options price that close above the model's touch chance, the touch chance is at least that
const qtLt1 = v => v == null ? "-" : v < 0.01 ? "&lt;1%" : v > 0.99 ? "&gt;99%" : qtPc(v);          // a model never says never, nor always
const qtTouch = l => { const c = l.close || {}, m = qtLt1(l.p); return !l.touched && c.p >= 0.01 && c.p > l.p && qtLt1(c.p) !== m ? `<span class="nw" title="The model alone says ${m}. A close past the level needs a touch, so touch is at least the options' chance of that close.">at least ${qtLt1(c.p)}</span>` : m; };
function qtOdds(O, L){              // L: why Alpha Ledger counts the walls apart (ledger.js wallSum)
  if(!O || O.status !== "ok") return `<div class="qt-na">${esc((O && O.why) || "unavailable")}</div>`;
  const R = O.record || {}, T = R.types || {}, fin = O.mode === "final", F0 = qtFut(O), live = O.mode === "live" && F0, idx = O.index || "index";
  // the options' own chance of a close on the level's far side from the plan's price, from every strike's volatility
  const C = O.close, beyond = c => c.why ? `<span class="qt-dim" title="${esc(c.why || "")}">-</span>` : `<span title="${qtLt1(c.flat)} with one volatility for every strike">${c.under ? "&lt;1%" : c.over ? "&gt;99%" : qtLt1(c.p)} <span class="qt-dim nw">close ${c.side}</span></span>`;
  const rows = (O.levels || []).map(l => {
    const r = T[l.key] || {};
    const now = l.touched && !fin ? `<span class="qt-tag">touched</span>` : qtTouch(l);
    const rec = r.n ? `${qtPc(r.rate)} ${qtCn(r.ci, r.n)}` : `<span class="qt-dim">n 0</span>`;
    const hold = r.hold_n ? `${qtPc(r.hold_rate)} ${qtCn(r.hold_ci, r.hold_n)}` : `<span class="qt-dim">n 0</span>`;
    return `<tr${l.key === O.nearest ? ' class="qt-live"' : ""}><td>${esc(qtKey(l.key))} <span class="qt-dim qt-nm">${esc(l.name)}</span></td><td>${F0 ? `${num(F0.p(l.price), 0)} <span class="qt-dim">${esc(idx)} ${num(l.price, 0)}</span>` : num(l.price, 0)}</td>${live ? `<td>${num(pickP(F0.now[QT_NOW[l.key]]), 0)}</td>` : ""}<td>${now}</td>${C ? `<td class="qt-past">${beyond(l.close)}</td>` : ""}${fin ? `<td>${l.touched ? "touched" : "not reached"}</td>` : ""}<td class="qt-atplan">${qtPc(r.model)}</td><td>${rec}</td><td>${hold}</td></tr>`;
  }).join("");
  const head = `<tr><th>Level</th><th>${F0 ? "9:30 AM plan" : `Plan <span class="qt-dim">${esc(idx)}</span>`}</th>${live ? "<th>Now</th>" : ""}<th>${fin ? "Plan's chance" : "Touch by close"} <span class="qt-dim">model</span></th>${C ? `<th class="qt-past">Chance to close past it</th>` : ""}${fin ? "<th>Session</th>" : ""}<th class="qt-atplan">Record: model said</th><th>Record: touched</th><th>Held at the close, if touched</th></tr>`;
  const F = O.first_hit;
  // three parts that add up; an answer from before 29 Dec 2026 has no third, and its two were the chances of a session without an end
  const fh = F && F.p_neither != null ? `<div class="qt-fh"><span>${esc(qtKey(F.lower))} first ${qtLt1(F.p_lower)}</span><svg class="qt-fhbar" viewBox="0 0 100 8" preserveAspectRatio="none" role="img" aria-label="${esc(qtKey(F.lower))} first ${qtLt1(F.p_lower)}, ${esc(qtKey(F.upper))} first ${qtLt1(F.p_upper)}, neither by the close ${qtLt1(F.p_neither)}"><rect class="dn" width="${(100 * F.p_lower).toFixed(2)}" height="8"/><rect class="up" x="${(100 * (1 - F.p_upper)).toFixed(2)}" width="${(100 * F.p_upper).toFixed(2)}" height="8"/></svg><span>${esc(qtKey(F.upper))} first ${qtLt1(F.p_upper)} <span class="qt-dim">· neither by the close ${qtLt1(F.p_neither)}</span></span></div>` : "";
  const how = O.mode === "live" ? `from ${O.index || "the index"} ${num(O.price, 2)} at ${etTime(O.price_asof)} ET · ${num(100 * O.left, 0)}% of the session left · σ ${num(O.sigma_points, 0)} pts${O.s_from === "0dte" ? " to the close, from today's options" : ""}`
    : fin ? `the plan's odds from ${num(O.ref, 2)} (±${num(O.sigma_points, 1)}); the session column from the graded cash high and low${O.range && O.range.asof ? " (graded " + qtWhen(O.range.asof) + ")" : ""}`
    : `from the plan's ${num(O.ref, 2)} and ${O.em - O.sigma_points > 0.5 ? `±${num(O.sigma_points, 1)}, the session's part of its ±${num(O.em, 1)} close-to-close move` : `its whole move ±${num(O.em, 1)}`}`;
  const seen = O.range && !fin ? ` · touched from the index range ${num(O.range.low, 2)}–${num(O.range.high, 2)}${O.range.since ? " since " + etTime(O.range.since) + " ET" : ""} (sampled once a minute)` : "";
  const none = C && !C.why ? O.levels.filter(l => l.close.why) : [];
  const beyondLine = !C ? "" : `<div class="qt-meta qt-past">Chance to close past a level: ${esc(C.why ? "unavailable, " + C.why : `priced by today's options at ${etTime(C.asof)} ET, not a forecast`)}${none.map(l => ` · ${esc(qtKey(l.key))} unavailable, ${esc(l.close.why)}`).join("")}</div>`;
  const A = R.all || {};
  const recLine = R.sessions ? `Record: ${R.sessions} ${O.alpha ? "live" : "graded"} session${R.sessions === 1 ? "" : "s"} before this one, ${sday(R.first)} to ${sday(R.last)}${R.roll_week_sessions ? ` (${R.roll_week_sessions} in a futures roll week)` : ""} · every level: model ${qtPc(A.model)} vs touched ${qtPc(A.rate)} (${qtCi(A.ci)}, n ${A.n} distinct level-sessions, not independent) · Brier ${num(A.brier, 3)}` : `Record: no ${O.alpha ? "live" : "graded"} session before this one yet`;
  const why = L ? wallSum(L, "day") : "";
  return `<table class="qt-tbl qt-otbl">${head}${rows}</table>${fh}<div class="qt-meta">${esc(O.note ? O.note + " · " : "")}${fin ? `<span class="note">${how}</span>` : how}${seen}${O.roll_week ? " · futures roll week" : ""}</div>${beyondLine}<div class="qt-meta">${recLine}</div>${why ? `<div class="qt-meta">${esc(why)}</div>` : ""}`;
}
// Levels through the day (studies/quant/v8.json "day"): how long levels stay put, and the touch odds at each half-hour
const qtSlot = hm => { const [h, m] = hm.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };
function qtDay(D){
  if(!D || D.status !== "ok") return `<div class="qt-na">${esc((D && D.why) || "unavailable")}</div>`;
  const P = D.persist || {}, tol = num(D.tolerance_pts, 0);
  const prow = ["ZG", "CW", "PW", "Ab1"].map(k => {
    const r = P[k] || {};
    const stay = r.steps ? `${qtPc(r.rate)} ${qtCn(r.ci, r.steps)}` : `<span class="qt-dim">n 0</span>`;
    return `<tr><td>${qtKey(k)}</td><td>${stay}</td><td>${r.median_move == null ? "-" : num(r.median_move, 1) + " pts"}</td><td>${r.kept_n ? `${r.kept} of ${r.kept_n}` : "-"}</td></tr>`;
  }).join("");
  const ptbl = `<table class="qt-tbl"><thead><tr><th>Level</th><th>Stayed within ${tol} pts</th><th>Median move</th><th>Kept 9:30 to close</th></tr></thead><tbody>${prow}</tbody></table>`;
  const srow = (lab, r, cls) => `<tr${cls ? ` class="${cls}"` : ""}><td>${lab}</td><td>${num(r.n || 0, 0)}</td><td>${qtPc(r.model)}</td><td>${r.n ? `${qtPc(r.rate)} <span class="qt-dim">${qtCi(r.ci)}</span>` : "-"}</td><td>${r.brier == null ? "-" : num(r.brier, 2)}</td></tr>`;
  const stbl = `<table class="qt-tbl"><thead><tr><th>Time <span class="qt-dim">ET</span></th><th>Levels</th><th>Model</th><th>Touched by close <span class="qt-dim">95%</span></th><th>Brier</th></tr></thead><tbody>${(D.slots || []).map(r => srow(qtSlot(r.slot), r)).join("")}${srow("All", D.all || {}, "qt-live")}</tbody></table>`;
  const part = (D.partial || []).map(p => `${sday(p.day)} ${p.rows} of ${p.of}`).join(", ");
  const main = `${D.sessions} finished session${D.sessions === 1 ? "" : "s"}, ${sday(D.first)} to ${sday(D.last)}`;
  const flags = [part ? `half-hours with a row: ${part}` : "", D.roll_week_sessions ? `${D.roll_week_sessions} in a futures roll week` : "",
    (D.waiting || []).length ? `waiting for the archive's bars: ${D.waiting.map(sday).join(", ")}` : "", (D.unsaved || []).length ? `no levels saved: ${D.unsaved.map(sday).join(", ")}` : ""].filter(Boolean).map(x => " · " + x).join("");
  const meta = ["95% ranges resample whole sessions", `${D.rows_used} half-hour rows${D.rebuilt_rows ? `, ${D.rebuilt_rows === D.rows_used ? "all" : D.rebuilt_rows} rebuilt from saved snapshots` : ""}`].join(" · ");
  return `<div class="qt-day"><div><div class="qt-lab">How long levels stay put <span class="qt-dim">· half-hour to half-hour</span></div>${ptbl}</div><div><div class="qt-lab">Touch odds by half-hour <span class="qt-dim">· the model then vs what happened</span></div>${stbl}</div></div><div class="qt-meta">${esc(main + flags)}<span class="note"> · ${esc(meta)}</span></div>`;
}
function qtRing(have, need, unit){
  const f = need ? Math.max(0, Math.min(1, have / need)) : 0, c = 2 * Math.PI * 9;
  return `<svg class="qt-ring" viewBox="0 0 24 24" role="img" aria-label="${have} of ${need || "?"} ${unit}"><circle class="bg" cx="12" cy="12" r="9"/><circle class="fg" cx="12" cy="12" r="9" stroke-dasharray="${(f * c).toFixed(2)} ${c.toFixed(2)}" transform="rotate(-90 12 12)"/></svg>`;
}
const QT_REC = {"trackrecord-smile": "OCC + LSE", "trackrecord-occ": "OCC"};      // the records of its own that Edge lab's bias row counts
// what a row counts, and why Alpha Ledger has another number for it
function qtEdgeTip(r, C){
  const b = C && C.bias && C.bias.live, S = C && C.study_sessions;
  return r.key === "bias" ? `Rebuilt days are included.${b && b.n ? ` Alpha Ledger counts the live plans of every chain: ${b.k} of ${b.n} right.` : ""}`
    : !["cw", "pw"].includes(r.key) ? "" : `How often a session's first touch of the wall turned price back within 60 minutes. A touch counts only when price came to the wall during the session, not when it had jumped over it before the open.${S ? ` ${S.rebuilt} of ${S.live + S.rebuilt} sessions are rebuilt days.` : ""} ${C ? wallSum(C, "hour", [r.key.toUpperCase()]) : ""}`.trim();
}
function qtEdge(E, C){
  if(!E || E.status !== "ok") return `<div class="qt-na">${esc((E && E.why) || "unavailable")}</div>`;
  const rows = E.rows.map(r => {
    const tone = r.status === "edge" ? "pos" : r.status === "unavailable" ? "dim" : r.status === "none" ? "" : "warn";
    const rate = r.rate == null || r.status === "few" ? "-" : `${qtPc(r.rate)}${r.ci ? ` <span class="qt-dim">${qtCi(r.ci)}</span>` : ""}`;
    const base = r.difference != null ? `${sgn(100 * r.difference, 0)} pts vs random` : r.baseline != null ? `vs ${qtPc(r.baseline)}` : "-";
    const have = r.have_sessions != null ? r.have_sessions : r.n, need = r.need_sessions || r.needed || r.min_n;
    const unit = r.unit || (r.key === "bias" ? "calls" : "sessions"), tip = qtEdgeTip(r, C), name = r.name + (r.key === "bias" && QT_REC[E.record] ? `, ${QT_REC[E.record]} plans only` : "");
    const ring = have != null && need ? `${qtRing(have, need, unit)}<span>${num(have, 0)} / ${num(need, 0)} <span class="qt-dim">${unit}</span></span>` : "-";
    return `<tr><td>${tip ? `<span title="${esc(tip)}">${esc(name)}</span>` : esc(name)} <span class="qt-dim qt-nm" title="${esc(r.study || "")}">${esc(defVer(r.study))}</span></td><td class="qt-rg"${ring === "-" ? "" : ` title="${num(have, 0)} of ${num(need, 0)} ${unit}"`}>${ring}</td><td>${rate}</td><td>${base}</td><td class="qt-v ${tone}">${esc(r.verdict)}${r.first_verdict ? ` <span class="qt-dim">first verdict around ${sday(r.first_verdict)} at the pace so far (estimate)</span>` : ""}${r.why ? ` <span class="qt-dim">${esc(r.why)}</span>` : ""}${r.paused_since ? ` <span class="qt-dim">series paused since ${sday(r.paused_since)}</span>` : ""}</td></tr>`;
  }).join("");
  const S = E.strategies || [], usd = (v, d = 0) => v == null ? "-" : (v < 0 ? "−$" : "$") + num(Math.abs(v), d);
  const srows = S.map(r => {
    const tone = r.status === "edge" ? "pos" : r.status === "unavailable" ? "dim" : r.status === "none" ? "" : "warn";
    const few = r.status === "few" || r.status === "unavailable";
    const ring = r.n != null && (r.needed || r.min_n) ? `${qtRing(r.n, r.needed || r.min_n, "trades")}<span>${num(r.n, 0)} / ${num(r.needed || r.min_n, 0)}</span>` : "-";
    let rate = "-", per = "-";
    if(r.kind === "test" && r.t != null){
      per = `ADF t ${num(r.t, 2)} <span class="qt-dim">vs ${num(r.cv, 2)} at 5%${r.half_life ? ` · half-life ${num(r.half_life, 0)} d` : ""}</span>`;
    } else if(!few){
      rate = r.rate == null ? "-" : `${qtPc(r.rate)}${r.ci ? ` <span class="qt-dim">${qtCi(r.ci)}</span>` : ""}`;
      if(r.kind !== "call" && r.mean_usd != null){
        const bits = [r.se_usd != null ? `±${num(r.se_usd, 0)}` : "", r.sharpe != null ? `Sharpe ${num(r.sharpe, 2)}${r.t_stat != null ? ` (t ${num(r.t_stat, 1)})` : ""}` : "",
                      r.dsr != null ? `DSR ${qtPc(r.dsr)}` : "", r.max_drawdown_usd != null ? `max drawdown ${usd(r.max_drawdown_usd)}` : "",
                      r.half_kelly != null ? `half-Kelly ${qtPc(r.half_kelly)}` : ""].filter(Boolean).join(" · ");
        per = `${usd(r.mean_usd)}${bits ? ` <span class="qt-dim">${bits}</span>` : ""}`;
      }
    }
    return `<tr><td>${esc(r.name)} <span class="qt-dim qt-nm" title="${esc(r.study || "")}">${esc(defVer(r.study))}</span></td><td class="qt-rg">${ring}</td><td>${rate}</td><td>${per}</td><td class="qt-v ${tone}">${esc(r.verdict)}${r.first_verdict ? ` <span class="qt-dim">first verdict around ${sday(r.first_verdict)} at the pace so far (estimate)</span>` : ""}${r.why ? ` <span class="qt-dim">${esc(r.why)}</span>` : ""}</td></tr>`;
  }).join("");
  const strat = S.length ? `<table class="qt-tbl qt-otbl qt-etbl"><tr><th>Hypothetical strategy</th><th>Trades / needed</th><th>Hit rate</th><th>Per trade, one contract</th><th>Verdict</th></tr>${srows}</table><div class="qt-meta">sessions ${sday((S.find(r => r.data_through) || {}).data_through)} and before${((S.find(r => r.skipped) || {}).skipped || []).map(k => ` · ${sday(k.session)} left out: ${esc(k.why)}`).join("")}${E.studies_at ? ` · computed ${esc(new Date(E.studies_at).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}))} ET` : ""}<span class="note"> · one ${esc(E.market || "")} contract per trade, after 1 tick of slippage each way and $4 fees · trades from the rule tester's runner${E.studies_series ? ` (${esc(E.studies_series)})` : ""} · rules only, never orders, not advice</span></div>` : "";
  return `<table class="qt-tbl qt-otbl qt-etbl"><tr><th>Signal</th><th>Collected / needed</th><th>Hit rate</th><th>Baseline</th><th>Verdict</th></tr>${rows}</table>${strat}<div class="qt-meta">${E.tries} tries registered · chance at least one is luck ${qtPc(E.luck)}<span class="note"> (exact if independent, an upper bound if correlated) · each verdict at the Šidák level ${num(100 * E.sidak_alpha, 2)}%</span></div>`;
}
function qtReg(G){
  if(!G || G.status !== "ok") return `<div class="qt-na">${esc((G && G.why) || "unavailable")}</div>`;
  const rb = G.ribbon, n = rb.length, P = G.params, tm = s => etTime(new Date(s * 1000).toISOString());
  const rects = rb.map((r, i) => `<rect class="st" x="${i}" width="1.02" height="10" fill-opacity="${r[1].toFixed(3)}"/>`).join("");
  const ix = new Map(rb.map((r, i) => [r[0], i]));
  const marks = G.big.map(b => ix.has(b.t) ? `<rect class="bp" x="${ix.get(b.t)}" y="10" width="1.02" height="3"/>` : "").join("");
  const ribbon = n ? `<svg class="qt-rib" viewBox="0 0 ${n} 13" preserveAspectRatio="none" role="img" aria-label="Filtered chance of the stormy state for each 5-minute bar of the session; big prints marked below"><rect class="bg" width="${n}" height="10"/>${rects}${marks}</svg><div class="qt-ribax"><span>${tm(rb[0][0] - 300)} ET</span><span>calm ⟶ stormy shading · ▮ big print</span><span>${tm(rb[n - 1][0])} ET</span></div>` : "";
  const pts = G.sd_points;
  const st = k => `<td>${num(100 * P.sd[k], 3)}%${pts ? ` <span class="qt-dim">${num(pts[k], 1)} pts</span>` : ""}</td><td>${num(P.stay_bars[k], 0)} bars <span class="qt-dim">(${num(P.stay_bars[k] * 5 / 60, 1)} h)</span></td><td>${qtPc(P.stationary[k])}</td>`;
  const tbl = `<table class="qt-tbl qt-otbl"><tr><th>State</th><th>5-min sd</th><th>Expected stay</th><th>Share of time</th></tr><tr><td>Calm</td>${st(0)}</tr><tr><td>Stormy</td>${st(1)}</tr></table>`;
  const bg = G.big.slice(-5).reverse();
  const big = bg.length ? `<table class="qt-tbl qt-otbl"><tr><th>Big print (ET)</th><th>Move</th><th>Calm sd</th><th>Prior of a switch</th><th>After the print</th></tr>${bg.map(b => `<tr><td>${tm(b.t)}</td><td>${sgn(b.points, 1)} pts</td><td>${sgn(b.z_calm, 1)}</td><td>${qtPc(b.prior)}</td><td>${qtPc(b.posterior)}</td></tr>`).join("")}</table>` : `<div class="qt-meta">No big prints this session (more than ${G.big_threshold} calm sd).</div>`;
  const T = G.train;
  return `${ribbon}${tbl}${big}<div class="qt-meta">${T.sessions} session${T.sessions === 1 ? "" : "s"}, ${sday(T.first)} to ${sday(T.last)}${T.partial && T.partial.length ? " · partial: " + T.partial.map(sday).join(", ") : ""}${T.converged ? "" : " · fit not converged"}${G.roll_week ? " · futures roll week" : ""}<span class="note"> · ${G.big.length} big print${G.big.length === 1 ? "" : "s"} this session · fitted on ${num(T.n, 0)} returns, never this session · ${T.converged ? "converged" : "stopped"} in ${T.iterations} iterations · filtered, never smoothed</span></div>`;
}
function qtOpt(P){
  if(!P || P.status !== "ok") return `<div class="qt-na">${esc((P && P.why) || "unavailable")}</div>`;
  const R = P.rows, A = P.atm, T = P.taylor, W = 600, H = 150, pad = 8;
  const ivs = R.flatMap(r => [r.iv, r.iv_tradier, r.iv_lse]).filter(v => v != null);
  const lo = Math.min(...ivs), hi = Math.max(...ivs), k0 = R[0].strike, k1 = R[R.length - 1].strike;
  const x = k => (pad + (W - 2 * pad) * (k - k0) / ((k1 - k0) || 1)).toFixed(1);
  const y = v => (pad + (H - 2 * pad) * (1 - (v - lo) / ((hi - lo) || 1))).toFixed(1);
  const line = key => R.filter(r => r[key] != null).map(r => `${x(r.strike)},${y(r[key])}`).join(" ");
  const lse = R.filter(r => r.iv_lse != null).map(r => `<line class="lse" x1="${x(r.strike)}" x2="${x(r.strike)}" y1="${(+y(r.iv_lse) - 5).toFixed(1)}" y2="${(+y(r.iv_lse) + 5).toFixed(1)}" vector-effect="non-scaling-stroke"/>`).join("");
  const svg = `<svg class="qt-sm" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Implied vol by strike: ours from the quotes, Tradier's, and LSE's trades"><line class="ax" x1="0" x2="${W}" y1="${H - 1}" y2="${H - 1}" vector-effect="non-scaling-stroke"/><line class="atm" x1="${x(A.strike)}" x2="${x(A.strike)}" y1="0" y2="${H}" vector-effect="non-scaling-stroke"/><polyline class="trd" points="${line("iv_tradier")}" vector-effect="non-scaling-stroke"/><polyline class="ours" points="${line("iv")}" vector-effect="non-scaling-stroke"/>${lse}</svg>`;
  const ax = `<div class="qt-ribax"><span>${num(k0, 0)}</span><span><i class="qt-smk"></i>ours ${num(100 * lo, 1)}–${num(100 * hi, 1)}% · <i class="qt-smk trd"></i>Tradier · <i class="qt-smk lse"></i>LSE trades ${P.lse.matched}/${P.lse.of}</span><span>${num(k1, 0)}</span></div>`;
  const usd = v => v == null ? "-" : (v < 0 ? "−$" : "$") + num(Math.abs(v), 0);
  // Tradier's own Greeks and mid IVs, with their time; it gives no model price (site sweep, 13 Dec 2026: both read "-")
  const TR = A.tradier || {}, noTr = A.tradier ? "" : "Tradier gave no Greeks for this strike";
  const g = (n, ours, theirs, d) => `<tr><td>${n}</td><td>${ours}</td><td class="qt-dim">${theirs == null ? `<span title="${esc(noTr || "not in Tradier's answer")}">unavailable</span>` : num(theirs, d)}</td></tr>`;
  const gh = (n, ours, theirs) => `<tr><td>${n}</td><td>${ours}</td><td class="qt-dim">${theirs}</td></tr>`;
  const miv = TR.mid_iv || [], trIv = miv[0] != null && miv[1] != null ? `${num(50 * (miv[0] + miv[1]), 1)}% <span class="qt-dim">${num(100 * miv[0], 1)} / ${num(100 * miv[1], 1)}</span>` : `<span title="${esc(noTr || "Tradier's answer has no mid IV for both sides")}">unavailable</span>`;
  const trAt = TR.updated_at ? Date.parse(String(TR.updated_at).replace(" ", "T") + "Z") : NaN;
  const greeks = `<table class="qt-tbl qt-otbl"><tr><th>ATM straddle ${num(A.strike, 0)}, one contract</th><th>Ours</th><th title="Tradier's Greeks use its own spot price, not ours">Tradier${isFinite(trAt) ? ` <span class="qt-dim">${esc(tmET(trAt))} ET</span>` : ""}</th></tr>${gh("Price", usd(A.price), `<span title="Tradier gives Greeks and implied vols, not a model price">n/a</span>`)}${gh("IV (call / put)", `${num(100 * A.iv, 1)}% <span class="qt-dim">${num(100 * A.iv_call, 1)} / ${num(100 * A.iv_put, 1)}</span>`, trIv)}${g("Delta per point", num(A.delta, 2), TR.delta, 2)}${g("Gamma per point²", num(A.gamma, 3), TR.gamma, 3)}${g("Theta, 1 day", usd(A.theta), TR.theta, 0)}${g("Vega, 1 vol point", usd(A.vega), TR.vega, 0)}</table><div class="qt-meta">Tradier: its own spot and time.</div>`;
  const ty = (n, s) => `<tr><td>${n} ${num(Math.abs(s.dF), 0)} pts</td><td>${usd(s.taylor)}</td><td>${usd(s.exact)}</td><td>${usd(s.error)}</td></tr>`;
  const taylor = `<table class="qt-tbl qt-otbl"><tr><th>Next day, forward ±1<i class="sg">σ</i></th><th>Δ·dS + ½Γ·dS² + Θ</th><th>Full repricing</th><th>Taylor error</th></tr>${ty("Up", T.up)}${ty("Down", T.down)}</table>`;
  const worst = R.reduce((a, r) => Math.abs(r.parity_gap) > Math.abs(a.parity_gap) ? r : a, R[0]);
  const spot = P.spot_stale ? ` · Tradier's ${esc(P.underlying)} quote ${num(P.spot, 2)} is ${sgn(100 * P.spot_gap, 2)}% from the forward: likely stale, so the Greeks use the forward` : ` · ${esc(P.underlying)} ${num(P.spot, 2)}${P.spot_note && P.spot_at ? " (the last close: Tradier's derived value is not used outside cash hours)" : P.spot_note ? " (Tradier's derived value: the day's close is not posted yet)" : P.spot_at ? "" : " (no trade time)"}`;
  return `<div class="qt-opt"><div>${svg}${ax}</div><div>${greeks}${taylor}</div></div>${P.spot_stale ? `<div class="qt-meta">${spot.slice(3)}</div>` : ""}<div class="qt-meta note">put-call parity: ${P.parity.inside} of ${P.parity.n} strikes inside the bid/ask bound · largest gap ${num(Math.abs(worst.parity_gap), 2)} at ${num(worst.strike, 0)} vs bound ${num(worst.parity_bound, 2)} · forward ${num(P.forward, 2)} (${esc(P.forward_method)}, ${P.forward_n} strikes, rate ${num(100 * P.rate, 2)}%)${P.spot_stale ? "" : spot} · Tradier's Greeks are against their own spot${TR.updated_at ? `, as of ${esc(new Date(TR.updated_at.replace(" ", "T") + "Z").toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}))} ET` : ""} · one straddle, hypothetical, not advice</div>`;
}
function renderQuant(){
  const Q = quant, hero = $("qtHero");
  if(!Q || !hero) return;
  if(Q.status !== "ok"){
    hero.innerHTML = `<div class="qt-na">${esc(Q.why || "unavailable")}</div>`;
    ["qtOdds", "qtVol", "qtEdge", "qtReg", "qtOpt", "qtDay"].forEach(id => $(id).innerHTML = `<div class="qt-na">${esc(Q.why || "unavailable")}</div>`);
    ["qtSub", "qtOddsSub", "qtVolSub", "qtEdgeSub", "qtRegSub", "qtOptSub", "qtDaySub", "qtFoot"].forEach(id => $(id).textContent = "");
    return settle();
  }
  const V = Q.vol || {}, G = V.garch || {}, R = V.vrp || {}, ws = V.windows || [], last = ws[ws.length - 1], mv = Q.move;
  $("qtSub").textContent = `${Q.market} · ${Q.index} · computed ${qtWhen(Q.asof)} · hypothetical, not advice`;
  const k = [], O = Q.odds || {}, nl = O.status === "ok" ? (O.levels || []).find(l => l.key === O.nearest) : null, oF = nl && qtFut(O), mF = mv && qtFut({session: mv.session, mode: mv.final ? "final" : "live"});
  k.push(nl ? qtK("odds", `Nearest level · ${esc(qtKey(nl.key))}`, qtTouch(nl), `${oF ? num(oF.p(nl.price), 0) : `${esc(Q.index)} ${num(nl.price, 0)}`} · ${O.mode === "final" ? (O.session ? sday(O.session) + ": " : "") + "the plan's chance · " + (nl.touched ? "touched" : "not reached") : O.mode === "live" ? "touch by close · live" : "touch by close · plan"}`, "")
            : qtK("odds", "Nearest level", "-", esc(O.why || "unavailable"), "dim"));
  k.push(last ? qtK("diff", "Implied − realized", `${sgn(last.diff, 1)} pts`, `${sday(last.session)}: plan ±${num(last.implied, 1)}, moved ${num(last.realized, 1)} · ${V.n} window${V.n === 1 ? "" : "s"}, ${V.implied_wider} priced wider`, "")
               : qtK("diff", "Implied − realized", "-", "no complete window yet", "dim"));
  k.push(mv ? qtK("move", mv.final ? "Session move" : "Session move, live", `${sgn(mv.sigma, 2)}σ`, `${sday(mv.session)}: ${mF ? `${sgn(mF.d(mv.points), 1)} pts from ${num(mF.p(mv.ref), 0)} vs ±${num(mF.d(mv.em), 0)}` : `${sgn(mv.points, 1)} ${esc(Q.index)} pts from ${num(mv.ref, 0)} vs ±${num(mv.em, 0)}`}${mv.record === "one move" ? ", as on the Cockpit" : ` in the ${{alpha: "session's", "trackrecord-smile": "OCC + LSE", "trackrecord-occ": "OCC"}[mv.record] || "saved"} plan`}${mv.final ? " · close" : mv.asof ? " · " + etTime(mv.asof) + " ET" : ""}`, Math.abs(mv.sigma) > 1 ? "warn" : "")
             : qtK("move", "Session move", "-", "no plan yet", "dim"));
  k.push(G.status === "ok" ? qtK("garch", "GARCH next session", `±${num(G.next_points, 0)} pts`, `${num(G.next_pct, 2)}% · ${G.symbol} · ${num(G.n, 0)} sessions to ${sday(G.asof)}`, "")
                           : qtK("garch", "GARCH next session", "-", esc(G.why || G.status || "unavailable"), "dim"));
  const RN = (Q.regime || {}).status === "ok" ? Q.regime.now : null;
  k.push(RN ? qtK("regime", "Volatility state", RN.p_stormy >= 0.5 ? "Stormy" : "Calm", `${qtPc(RN.p_stormy >= 0.5 ? RN.p_stormy : 1 - RN.p_stormy)} chance · filtered · ${Q.market} 5-min · ${num(Q.regime.train.n, 0)} returns fitted · as of ${tmET(RN.t * 1000)} ET`, RN.p_stormy >= 0.5 ? "warn" : "")
            : qtK("regime", "Volatility state", "-", esc((Q.regime || {}).why || "unavailable"), "dim"));
  hero.innerHTML = k.join("");
  $("qtOddsSub").textContent = O.status === "ok" ? `${sday(O.session)} plan · ${O.mode === "live" ? "live" : O.mode === "final" ? "graded" : "before the open"}${O.regime ? " · " + regWord(O.regime) : ""}${QT_SRC[O.source] ? " · " + QT_SRC[O.source] : ""}` : "";
  $("qtEdgeSub").textContent = (Q.edge || {}).status === "ok" ? `system signals · ${Q.market} · level reaction: ${Q.edge.studies_series || "not ready"}` : "";
  $("qtEdge").innerHTML = qtEdge(Q.edge, Q.ledger);
  const RG = Q.regime || {};
  $("qtRegSub").textContent = RG.status === "ok" ? `${Q.market} futures 5-min · ${sday(RG.session)} session${RG.now ? " · as of " + etTime(new Date(RG.now.t * 1000).toISOString()) + " ET" : ""}` : "";
  $("qtReg").innerHTML = qtReg(RG);
  const OP = Q.options || {}, ETs = s => new Date(s).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  $("qtOptSub").textContent = OP.status === "ok" ? `${OP.root} ${sday(OP.expiry)} · quotes ${ETs(OP.quotes_at)} ET${OP.quote_kind === "end of day" ? " (end of day)" : ""} · ${num(OP.t_years * 365, 1)} days to settlement` : "";
  $("qtOpt").innerHTML = qtOpt(OP);
  $("qtOdds").innerHTML = qtOdds(O.status === "ok" ? Object.assign({index: Q.index, alpha: Q.record === "alpha"}, O) : O, Q.ledger);      // alpha: the Alpha Ledger's plans, the live ones
  const DY = Q.day || {};
  $("qtDaySub").textContent = DY.status === "ok" ? `${DY.source === "TRADIER" ? "Tradier" : DY.source} levels ledger · ${Q.market} · ${Q.index} 1-minute bars · to ${sday(DY.last)}` : "";
  $("qtDay").innerHTML = qtDay(DY);
  // Vol desk
  $("qtVolSub").textContent = Q.record ? `plans: ${Q.record === "alpha" ? "Alpha Ledger" : `${Q.record === "trackrecord-smile" ? "OCC + LSE" : "OCC"} record, not the Cockpit's`} · bars: futures 5-min${V.left_out ? ` · ${V.left_out} plan${V.left_out === 1 ? "" : "s"} left out: not a whole session's move` : ""}${(V.no_bars || []).map(x => ` · ${sday(x.session)} left out: ${x.why}`).join("")}` : "no plan record";
  const lv = V.live;
  const row = (w, live) => `<tr${live ? ' class="qt-live"' : ""}><td>${live ? "Now" : sday(w.session)}</td><td>±${num(w.implied, 1)}</td><td>${num(w.realized, 1)}</td><td>${num(w.parkinson, 1)}</td>${live ? `<td title="After the close: the implied move is the whole session's">-</td>` : `<td class="${w.diff >= 0 ? "pos" : "neg"}">${sgn(w.diff, 1)}</td>`}<td>${w.gamma_pnl == null ? "-" : (w.gamma_pnl >= 0 ? "+" : "−") + "$" + num(Math.abs(w.gamma_pnl) / 1e6, 0) + "M"}</td></tr>`;
  const tbl = `<table class="qt-tbl"><thead><tr><th>Session</th><th>Implied</th><th>Realized</th><th>Parkinson</th><th>Impl − real</th><th>Dealer γ P&amp;L <span class="qt-dim">model</span></th></tr></thead><tbody>${lv ? row(lv, true) : ""}${ws.slice().reverse().map(w => row(w, false)).join("") || `<tr><td colspan="6" class="qt-na">no complete window yet</td></tr>`}</tbody></table>`;
  const note = `<div class="qt-meta${lv ? "" : " note"}">Index points, the last cash close to that session's close; realized from ${lv ? "the bars so far (" + num(100 * lv.elapsed, 0) + "% of today's window; dealer P&amp;L takes off that share of the implied variance)" : "every 5-minute bar in the window"}.</div>`;
  const facts = [];
  if(G.status === "ok"){
    facts.push([`GARCH(1,1)-t · ${G.symbol}`, `±${num(G.next_points, 0)} pts next session (${num(G.next_pct, 2)}%)`]);
    facts.push(["Long-run vol", `${num(G.longrun_ann_pct, 1)}% a year (252 sessions)`]);
    facts.push(["Persistence α + β", `${num(G.persistence, 3)} · a shock halves in ${num(G.half_life_days, 0)} sessions · t tails ν ${num(G.nu, 1)}`]);
  } else facts.push(["GARCH(1,1)-t", esc(G.why || G.status || "unavailable")]);
  facts.push(R.status === "ok" ? [`VIX − realized after (${R.days} sessions)`, `${sgn(R.mean, 2)} vol pts · ${sdayY(R.first)} to ${sdayY(R.last)}${Q.market === "NQ" ? " · S&amp;P 500 (VXN is not on Tradier)" : ""}`] : ["VIX premium", esc(R.why || "unavailable")]);
  $("qtVol").innerHTML = tbl + note + `<dl class="qt-facts">${facts.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join("")}</dl>`;
  $("qtFoot").innerHTML = `Definition ${esc(Q.version)} · sha256 ${sha8(Q.def_sha256)}<span class="note"> · daily history: ${Object.entries(Q.history || {}).map(([s, h]) => `${esc(s)} ${num(h.n, 0)} days to ${sday(h.last)}`).join(", ")} (Tradier, this PC only)</span>`;
  settle();
}
