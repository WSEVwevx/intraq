// The Levels page: the price and its sentence, the ladder, the gamma chart, today's plan, what changed and why, the level map,
// expirations, max pain and past sessions.
$("tableToggle").onclick = () => { showTable = !showTable; render(); };

// ---------- Levels page: the price, its sentence, the ladder and the gamma chart
// The sentence under the price (redesign Phase 4): fixed templates only, never AI. Every number in it is on the page
// and the side of the price above it each is on, with that price's time. No distances: the price is delayed (owner, 24 Dec 2026).
// It describes the market; it never says buy, sell, should, target or will (tests/test_sentence.py).
const SAY_GAMMA = {POSITIVE: ["modeled dealer gamma is positive", ", where hedging tends to lean against moves"],
                   NEGATIVE: ["modeled dealer gamma is negative", ", where hedging tends to add to moves"],
                   INDETERMINATE: ["modeled dealer gamma shows no clear regime", ""]};
const lvPrice = v => v && typeof v === "object" ? v.price : v;
function stateSentence(o){
  // the side the key-level tiles show; a level on the price reads "at"
  // from = "level": where the level is from the price; from = "price": where the price is from the level
  const side = (v, from = "level") => num(Math.abs(v - o.ref), 0) === "0" ? null : (v > o.ref) === (from === "level") ? "above" : "below";
  const [g, why] = SAY_GAMMA[o.regime] || ["modeled dealer gamma is unavailable", ""];
  const range = /\+\/-([\d.]+%)/.exec(o.zgStatus || "");
  // over: the time of the calculation, when price has crossed zero gamma since: the regime is still the one from before
  const first = o.zg != null && o.over ? `${o.m} is ${side(o.zg, "price") || "at"} zero gamma (${num(o.zg)}) now; at the last calculation, ${o.over}, it was on the other side, and ${g.replace(" is ", " was ")}.`
    : o.zg != null ? `${o.m} is ${side(o.zg, "price") || "at"} zero gamma (${num(o.zg)}); ${g}${why}.`
    : /^NO CROSSING/i.test(o.zgStatus || "") ? `${o.m} has no zero-gamma crossing within ${range ? "±" + range[1] : "the modeled range"} of the price; ${g}${why ? " throughout that range" : ""}${why}.`
    : `Zero gamma for ${o.m} is unavailable; ${g}${why}.`;
  const wall = (name, v) => v == null ? `the ${name} is unavailable` : `the ${name}, ${num(v)}, is ${side(v) || "at"} the price`;
  const second = wall("put wall", o.pw) + "; " + wall("call wall", o.cw) + ".";
  const out = first + " " + second[0].toUpperCase() + second.slice(1);
  // a reading of an earlier session is told as what it was, with its day, never in the present tense
  return o.past ? `As of ${o.past}, ` + (out[0] === "Z" ? "z" : "") + out.slice(out[0] === "Z" ? 1 : 0).replace(/\b(is|has)\b/g, v => v === "is" ? "was" : "had") : out;
}
// the line under the headline: the number actually converted, so the sum adds up (site sweep, 14 Dec 2026: it showed the
// index's Friday close under an overnight parity forward × basis)
// what the reference price is: the options' parity forward, the index at the live future (moved), or the index itself
function refName(s, w){
  const f = s.forward || {}, rs = f.reference_source || "";
  if(f.moved_at) return `${esc(w.source)} at the live future`;
  return /^\S+ \d{4}-\d{2}-\d{2} parity forward/.test(rs) ? `${esc(rs.split(" ")[0])} options' forward${/carried back/.test(rs) ? ", carried back" : ""}` : esc(w.source);
}
// ref: the reference price itself, while the headline is the price now: the sum behind it is in its tooltip
const refWhen = t => etDay(new Date(t)) === etDay(new Date()) ? `${tmET(Date.parse(t))} ET` : refAt(t).slice(3);      // the day only when it is not today
function refSub(s, w, mp, ref){
  const f = s.forward || {}, at = ref == null ? "" : `Levels measured at ${num(ref)}${refT(s) ? ", " + refWhen(refT(s)) : ""}`;
  if(f.moved_at) return at ? `${at}; open interest and vols are the close's` : `The live ${esc(w.market || market)} future; levels keep the close's open interest and vols`;
  const what = refName(s, w);
  const conv = mp.method === "offset" ? `${mp.offset < 0 ? "−" : "+"} basis ${num(Math.abs(mp.offset), 2)}` : `× basis ${num(mp.factor, 5)}`;
  return at ? `<span title="${what} ${num(s.ref_price, 2)} ${conv}">${at}</span>` : `${what} ${num(s.ref_price, 2)} ${conv}, not the live futures price`;
}
function renderHero(w, s, L, X, ref){
  const R = {POSITIVE:["Positive gamma","+","var(--pos)","Modeled dealers are long gamma, so their hedging leans against moves."],
             NEGATIVE:["Negative gamma","-","var(--neg)","Modeled dealers are short gamma, so their hedging follows the move."],
             INDETERMINATE:["No clear regime","~","var(--ink3)","The side depends on the guess about what dealers hold, so none is named."]}[s.regime]
             || [s.regime, "?", "var(--ink3)", "No usable estimate right now."];
  const changed = w.result.delta && w.result.delta.regime_changed;
  // the price now; beside the levels of an earlier session, the one they were measured at
  const q = pxNow(w), rOld = oldDay(s.asof), px = rOld ? ref : q.price;
  // under 0.3 of today's expected move from zero gamma the price sits at the flip; the distance itself is not shown
  const zgp = L.zero_gamma && L.zero_gamma.price, emx = X.expected_move || {}, emd = emx.daily_points_fut ?? emx.daily_points;
  const sig = zgp != null && emd ? (px - zgp) / emd : null;
  // price has crossed zero gamma since the calculation that named the regime: said with its time, until the next one names it anew
  const over = zgp != null && (px >= zgp) !== (ref >= zgp) && /^(POS|NEG)/.test(s.regime) ? `${tmET(Date.parse(s.asof))} ET` : "";
  const sigTxt = sig == null ? "" : `<div class="kv mt-3"><span>Price vs zero gamma</span><b>${sig >= 0 ? "above" : "below"}${over ? `, crossed since ${over}` : ""}</b></div>${Math.abs(sig) < 0.3 ? `
    <div class="expl mt-1">At the flip: a small move can change the regime.</div>` : ""}`;
  const rc = {POSITIVE: "c-pos", NEGATIVE: "c-neg", INDETERMINATE: "c-ink3"}[s.regime] || "c-ink3";
  const says = {POSITIVE: "modeled hedging leans against moves", NEGATIVE: "modeled hedging follows moves", INDETERMINATE: "the model does not call a side"}[s.regime] || "no usable estimate";
  const mp = w.result.mapped && w.result.mapped.mapping;     // the reference price is the index converted with the frozen basis
  const pOld = isFinite(q.t) && oldDay(new Date(q.t).toISOString());
  $("lvHead").innerHTML = `<div class="lvh-px"><div class="eyebrow">${pxHead(w, q)}${pOld ? ` <b class="c-warn">from ${esc(pOld)}</b>` : ""}</div><div class="lvh-big">${pxTxt(w, q)}</div>${mp ? `<div class="lvh-sub">${refSub(s, w, mp, q.calc ? null : ref)}</div>` : ""}${srcBadge(s)}</div>
    <div class="lvh-rg"><div class="eyebrow"><span class="wide-only">Gamma </span>regime (model)</div><div class="lvh-regime ${rc}">${R[0]}</div>
      <div class="lvh-sub">${over ? `at ${over}; price has crossed zero gamma since` : (sig == null ? "" : `${sig >= 0 ? "above" : "below"} zero gamma · `) + esc(s.regime === "INDETERMINATE" && regWhy(s.regime_vote, s.etf) || says)}</div></div>
    <div class="lvh-net"><div class="eyebrow">Net gamma, all expiries</div><div class="lvh-mid ${s.net >= 0 ? "c-pos" : "c-neg"}">${money(s.net)}</div><div class="lvh-sub">per 1% move</div></div>
    <p class="lvh-say" id="lvSay">${esc(stateSentence({m: market, regime: s.regime, ref: px, zg: zgp, zgStatus: L.zero_gamma_status || s.zero_gamma_status,
      cw: lvPrice(L.call_wall), pw: lvPrice(L.put_wall), past: rOld, over}))}</p>`;
  $("regimeCard").parentElement.classList.add("accent"); $("regimeCard").parentElement.style.setProperty("--accent", R[2]);
  $("regimeCard").innerHTML = `<div class="eyebrow">Gamma regime (model)</div>
    <div class="regime"><span class="tag" style="border-color:${R[2]}">${R[1]}</span><span style="color:${R[2]}">${R[0]}</span>${changed ? '<span class="chip">changed since last update</span>' : ""}</div>
    <div class="expl">${R[3]}</div>${s.regime_vote ? `<div class="kv mt-3"><span>${s.regime_vote.why ? "Why" : "How sure of the side"}</span><b>${esc(regWhy(s.regime_vote, s.etf))}</b></div>` : ""}${sigTxt}`;
  const fop = /_FOP$/.test(w.source);                 // levels straight from CME options on the future
  // the price now leads, the reference price stands under it (the owner, 28 Dec 2026: "not live, doesn't update by the second")
  $("priceCard").innerHTML = `<div class="eyebrow">${q.calc ? `Reference price${refAt(refT(s))}` : pxHead(w, q)}</div>
    <div class="big">${pxTxt(w, q)}</div>${q.calc ? "" : `
    <div class="kv"><span>Reference price${refAt(refT(s))}</span><b>${num(ref)}</b></div>`}
    <div class="kv"><span>${fop ? esc(s.underlying || market) + " future" : refName(s, w) === esc(w.source) ? esc(w.source) + " close / last" : refName(s, w)}</span><b>${num(s.ref_price)}</b></div>
    <div class="expl">${fop ? "Levels come from CME options on the " + market + " future itself, so they are already in futures prices; no conversion needed."
      : (s.forward || {}).moved_at ? `The levels are measured against the reference price: the ${esc(market)} future at that time. ${esc(w.source)} options are not trading, so the levels keep the close's open interest and vols.`
      : w.result.mapped ? "The levels are measured against the reference price: the index in " + market + " prices, by " + ({measured: "the measured futures / index basis", kept: "the last measured futures / index basis"}[(w.result.mapped.mapping.futures_ref_mode || "").split(" ")[0]] || "the carry model") + ". It changes with each calculation." : "Options-underlying price (no futures conversion available)."}</div>`;
  $("netCard").innerHTML = `<div class="eyebrow">Net gamma exposure</div>
    <div class="big sm" style="color:${s.net>=0?"var(--pos)":"var(--neg)"}">${money(s.net)}<span class="fs-base c-ink3"> per 1% move</span></div>
    <div class="kv"><span>Expirations included</span><b>${s.basket.length}${s.basket.length ? ` (to ${esc(expDay(s.basket.at(-1)))})` : ""}</b></div>
    <div class="expl">Roughly how many dollars of stock or futures dealers would trade for a 1% move.</div>`;
}

// before the open, overnight and on days without a session the chain's volume is the last session's, not today's
const volDay = () => /^(cash session|after the close)$/.test(sessionPhase(new Date(), data && data.calendar).phase) ? "today" : "in the last session";
// when a wall may move (gexsys/steady.py), and since when price is through one that still waits
const WALL_STAYS = "In the cash session it stays until another strike has had over 5% more for 5 minutes, the one beside it any more for 15, or price has been past it for 15 or is over 0.25% past it.";
const wallPast = (w, way) => w && w.crossed ? ` Price has been ${way} it since ${tmET(Date.parse(w.crossed.since))} ET.` : "";
function levels(L, X){
  const p = v => v && typeof v === "object" ? v.price : v;
  const n = X.nearest || {}, lab = expName(n) || "0DTE", em = X.expected_move || {};
  const a = em.anchor_fut ?? em.anchor, d = em.daily_points_fut ?? em.daily_points, wk = em.weekly_points_fut ?? em.weekly_points;
  const out = [
    ["key","zg","Zero gamma (est.)", p(L.zero_gamma), "Where modeled dealer gamma changes sign: positive above, negative below."],
    ["key","call","Call wall", p(L.call_wall), `Strike at or above price with the most call gamma. ${WALL_STAYS}${wallPast(L.call_wall, "above")}`],
    ["key","put","Put wall", p(L.put_wall), `Strike at or below price with the most put gamma. ${WALL_STAYS}${wallPast(L.put_wall, "below")}`],
    ["key","call","Largest +GEX strike", p(L.max_positive), "Strike with the most positive net gamma."],
    ["key","put","Largest -GEX strike", p(L.max_negative), "Strike with the most negative net gamma."],
    ["key","ag","Absolute gamma strike", p(L.abs_gamma), "Strike with the most total gamma, calls plus puts. It needs no guess about who holds the options."],
    ["odte","zg",`${lab} zero gamma`, p(n.zero_gamma), "The same crossing, from this expiration only."],
    ["odte","call",`${lab} call wall`, p(n.call_wall), `Most call gamma at or above price, this expiration only. It moves by the same rule as the call wall.${wallPast(n.call_wall, "above")}`],
    ["odte","put",`${lab} put wall`, p(n.put_wall), `Most put gamma at or below price, this expiration only. It moves by the same rule as the put wall.${wallPast(n.put_wall, "below")}`],
    ["flow","vol","Volume call wall", p(X.vol_call), `Strike above price with the most calls traded ${volDay()}.`],
    ["flow","vol","Volume put wall", p(X.vol_put), `Strike below price with the most puts traded ${volDay()}.`],
    ["flow","oi","OI call wall", p(X.oi_call), "Strike above price with the most open calls, end of day."],
    ["flow","oi","OI put wall", p(X.oi_put), "Strike below price with the most open puts, end of day."],
    ...(X.max_pain || []).slice(0, 2).map((m, i) => ["mp","mp",`Max pain ${expDay(m.expiration)}`, m.price, i === 0 ? "Price where option holders lose the most at this expiration. Not a target." : "Max pain for the next expiration."]),
    ["range","em",`Expected high ${emDay(em)}`, a != null && d != null ? a + d : null, `One standard deviation above the previous close, priced from options. If options are priced right, about two closes in three land inside the band; during the day price leaves it more often.${em.daily_method ? ` Vol: ${esc(em.daily_method)}${em.daily_iv_expiry ? ` (${expDay(em.daily_iv_expiry)})` : ""}.` : ""}`],
    ["range","em",`Expected low ${emDay(em)}`, a != null && d != null ? a - d : null, "One standard deviation below the previous close."],
    ["range","em",`Expected high ${emWeek(em)}`, a != null && wk != null ? a + wk : null, `The same range through ${expDay(em.weekly_expiry)}, ${emWeek(em)}'s last expiration.`],
    ["range","em",`Expected low ${emWeek(em)}`, a != null && wk != null ? a - wk : null, `One standard deviation below, through ${emWeek(em)}'s last expiration.`],
  ];
  return out.filter(x => x[3] != null && isFinite(x[3]));
}

function renderLadder(L, X, ref, backup){
  if(!VIEWS.some(v => v[0] === view)) view = "all";
  $("filters").innerHTML = VIEWS.map(([k, t]) => `<button role="tab" aria-selected="${view === k}" data-v="${k}">${t}</button>`).join("");
  [...$("filters").children].forEach(b => b.onclick = () => { view = b.dataset.v; store.set("gex.view", view); render(); });
  const all = levels(L, X);
  const rows = all.filter(x => view === "all" || x[0] === view).sort((a, b) => b[3] - a[3]);
  // levels at the same price share one row: the first key level names it, the rest are listed under it
  const merged = [];
  for(const r of rows){
    const same = merged.find(m => Math.abs(m[0][3] - r[3]) < 0.005);
    if(same) same.push(r); else merged.push([r]);
  }
  let html = "", placed = false;
  for(const grp of merged){
    grp.sort((a, b) => (b[0] === "key") - (a[0] === "key"));
    const [g, kind, name, price] = grp[0], isKey = grp.some(x => x[0] === "key");
    if(!placed && price < ref){ html += nowRow(); placed = true; }
    const also = grp.slice(1).map(x => x[2]);
    html += `<div class="row${isKey ? " key" : ""}"><div class="rule" style="background:${KIND_COLOR[kind]}"></div>
      <div><div class="name">${esc(name)} ${isKey ? '<span class="badge">KEY</span>' : `<span class="kind">${esc(GROUPS.find(x => x[0] === g)[1])}</span>`}</div>${also.length ? `<div class="also">also ${also.map(esc).join(" · ")}</div>` : ""}<div class="desc">${grp.map(x => x[4]).join(" ")}</div></div>
      <div class="px"><span class="p">${num(price)}</span></div></div>`;
  }
  if(!placed) html += nowRow();
  const missing = view === "all" || view === "key" ? KEY_NAMES.filter(n => !all.some(x => x[2] === n)) : [];
  $("ladder").innerHTML = (rows.length ? html : `<div class="expl">No levels in this group right now.</div>`)
    + (missing.length ? `<div class="expl">Not available right now: ${missing.map(esc).join(", ")}. ${KEY_WHY}${backup === "curve" && missing.includes("Largest -GEX strike") ? " One vol per expiry leaves out the largest -GEX strike: in a test against a full per-strike chain it was too far off." : ""}</div>` : "");
}
const KEY_NAMES = ["Zero gamma (est.)", "Call wall", "Put wall", "Largest +GEX strike", "Largest -GEX strike", "Absolute gamma strike"];
const KEY_WHY = "Zero gamma is shown only when the model finds a crossing near price; a wall is missing when no strike on that side has exposure.";
const nowRow = () => `<div class="now"><span>PRICE ${pxTxt(curW(), pxNow(curW()))}</span></div>`;

// around the reference price, so that it stands still between two calculations; px: the price now
function renderChart(w, s, L, ref, px = ref){
  const m = w.result.mapped, f = m ? (p => futPx(p, m.mapping.factor, m.mapping.offset)) : (p => p);
  // window: +/-3% of price, widened to include zero gamma and both walls (up to +/-8%)
  const keys = [pickP(L.zero_gamma), pickP(L.call_wall), pickP(L.put_wall)].filter(p => p != null && Math.abs(p / ref - 1) <= 0.08);
  const win = ref * 0.03, pad = ref * 0.004;
  const lo = Math.min(ref - win, ...keys.map(p => p - pad)), hi = Math.max(ref + win, ...keys.map(p => p + pad));
  const bars =w.result.by_strike.map(b => ({p:f(b.strike), k:b.strike, net:b.net})).filter(b => b.p >= lo && b.p <= hi);
  if(showTable){
    $("chartwrap").hidden = true; $("chartTable").hidden = false; $("tableToggle").textContent = "View as chart";
    $("chartTable").innerHTML = `<table><tr><th>Price</th><th>Strike (${esc(w.source)})</th><th>Net GEX per 1%</th></tr>${bars.slice().reverse().map(b => `<tr><td class="m">${num(b.p)}</td><td class="m">${num(b.k,0)}</td><td class="m" style="color:${b.net>=0?"var(--pos)":"var(--neg)"}">${money(b.net)}</td></tr>`).join("")}</table>`;
    return;
  }
  $("chartwrap").hidden = false; $("chartTable").hidden = true; $("tableToggle").textContent = "View as table";
  const svg = $("chart"), W = Math.max($("chartwrap").clientWidth, 280), H = 440, padL = 66, padR = 150, padT = 8, padB = 8;
  const y = p => padT + (hi - p) / (hi - lo) * (H - padT - padB);
  const mx = Math.max(1, ...bars.map(b => Math.abs(b.net)));
  const cx = padL + (W - padL - padR) / 2, xs = (W - padL - padR) / 2 - 4;
  const step = bars.length > 1 ? Math.min(...bars.slice(1).map((b, i) => Math.abs(b.p - bars[i].p)).filter(d => d > 0)) : win;
  const bh = Math.max(2, Math.min(12, step / (hi - lo) * (H - padT - padB) - 2));   // 2px surface gap between bars
  let g = "";
  for(let i = 0; i <= 6; i++){ const p = lo + (hi - lo) * i / 6; g += `<line x1="${padL}" x2="${W-padR}" y1="${y(p)}" y2="${y(p)}" stroke="rgba(var(--fg-rgb),.05)"/><text x="${padL-8}" y="${y(p)+4}" text-anchor="end">${num(p,0)}</text>`; }
  g += `<line x1="${cx}" x2="${cx}" y1="${padT}" y2="${H-padB}" stroke="rgba(var(--fg-rgb),.14)"/>`;
  bars.forEach((b, i) => {
    const len = Math.abs(b.net) / mx * xs, x = b.net >= 0 ? cx : cx - len;
    g += `<rect data-i="${i}" x="${x}" y="${y(b.p) - bh/2}" width="${Math.max(len, 1)}" height="${bh}" rx="${Math.min(3, bh / 2)}" fill="${b.net>=0?"var(--pos)":"var(--neg)"}" fill-opacity=".9"/>`;
  });
  const marks = [[px, "Price", "var(--ink)", ""], [pickP(L.zero_gamma), "Zero gamma", "var(--zg)", "5 4"],
                 [pickP(L.call_wall), "Call wall", "var(--pos)", "2 3"], [pickP(L.put_wall), "Put wall", "var(--neg)", "2 3"],
                 [pickP(L.abs_gamma), "Abs gamma", "var(--ag)", "1 3"]]
    .filter(m => m[0] != null && m[0] >= lo && m[0] <= hi);
  marks.forEach(([p, , color, dash]) => { g += `<line x1="${padL}" x2="${W-padR}" y1="${y(p)}" y2="${y(p)}" stroke="${color}" stroke-width="1.5" ${dash ? `stroke-dasharray="${dash}"` : ""}/>`; });
  // labels sorted top to bottom and pushed apart so they never overlap
  let lastY = -1e9;
  marks.slice().sort((a, b) => y(a[0]) - y(b[0])).forEach(([p, name, color]) => {
    const ly = Math.max(y(p) + 4, lastY + 14); lastY = ly;
    g += `<text x="${W-padR+8}" y="${ly}" style="fill:${color}">${name} ${num(p,0)}</text>`;
  });
  svg.setAttribute("width", W); svg.setAttribute("height", H); svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML = g;
  const tip = $("tip");
  svg.onmousemove = e => {
    const r = svg.getBoundingClientRect(), py = e.clientY - r.top;
    if(!bars.length) return;
    let best = 0; bars.forEach((b, i) => { if(Math.abs(y(b.p) - py) < Math.abs(y(bars[best].p) - py)) best = i; });
    const b = bars[best];
    tip.innerHTML = `${num(b.p)} <span class="c-ink3">(${esc(w.source)} ${num(b.k,0)})</span><br><span class="${b.net>=0? "c-pos" : "c-neg"}">${money(b.net)}</span> per 1%`;
    tipAt(tip, Math.min(e.clientX - r.left + 14, W - 190), (y(b.p) - 18));
  };
  svg.onmouseleave = () => { tip.classList.remove("on"); };
}

// ---------- Levels page: what zero gamma hangs on (gexpro/zero_causes.py, this PC only)
// One line under the key levels: zero gamma if calls or puts counted a quarter less, and any other assumption that takes it past those
// two prices. All of them stand behind its "?" (zcAll).
const ZC_IF = {sign: "if calls or puts count a quarter less", vol: "if volatility moves with price", far: "with the expiries past 45 days"};
const zcGot = {};                    // market -> {at: when it was asked, ans: the last answer}
function zcLoad(m){
  const g = zcGot[m] || (zcGot[m] = {at: 0, ans: null});
  if(STATIC || Date.now() - g.at < (g.ans && g.ans.working ? 8e3 : 60e3)) return;
  g.at = Date.now();
  fetchFresh(`/api/zero-causes?market=${m}`).then(async r => { const a = await r.json(); g.ans = r.ok ? a : {why: r.status === 404 ? "it needs Tradier's option quotes" : a.why}; })
    .catch(() => { g.ans = g.ans || {why: "INTRAQ gave no answer"}; }).then(() => { if(page === "levels" && market === m && data) zcDraw(curW()); });
}
function zcSay(a, chain, fut){
  const no = why => `What zero gamma hangs on: unavailable, ${esc(why)}.`;
  if(chain !== "tradier") return no("it needs Tradier's option quotes");
  if(!a) return "";
  const at = a.asof ? refWhen(a.asof) : "";
  if(a.status !== "ok") return no((a.why || "no answer") + (at ? ` (${at})` : ""));
  const [pair, ...rest] = a.causes, two = pair.zeros.filter(z => z != null), one = two.length === 1;
  const lo = !two.length || one && two[0] > a.zero_gamma ? -Infinity : Math.min(...two), hi = !two.length || one && two[0] <= a.zero_gamma ? Infinity : Math.max(...two);
  const shown = [pair, ...rest.filter(c => c.zeros.some(z => z == null ? two.length === 2 : z < lo || z > hi))];
  const parts = shown.map((c, i) => `<${i ? "i" : "b"}>${zcPx(c, fut)}</${i ? "i" : "b"}> ${ZC_IF[c.key]}${c.key === "far" ? zcFarAt(a) : ""}`);
  return `<span title="${esc(`Counted from the levels of ${at}, with zero gamma at ${num(fut(a.zero_gamma), 0)}`)}">Zero gamma: ${parts.join(", ")}.</span>`
    + (shown.length > 2 || shown.some(c => c.zeros.includes(null)) ? "" : " Between these prices modeled gamma can be positive or negative.") + ` <span class="c-ink3">Estimate, ${at}</span>`;
}
function zcPx(c, fut){
  const z = c.zeros.filter(x => x != null).sort((x, y) => x - y).map(x => num(fut(x), 0)), none = "none near price";
  return !z.length ? none : z.length < c.zeros.length ? `${z[0]} or ${none}` : z[0] === z.at(-1) ? z[0] : `${z[0]} to ${z.at(-1)}`;
}
const zcFarAt = a => ` (their quotes: ${refWhen(a.far.asof)})`;          // a sweep of theirs can be days older than the levels
const zcFut = w => { const mp = w.result.mapped && w.result.mapped.mapping; return z => mp ? futPx(z, mp.factor, mp.offset) : z; };
// every price of the last answer, for the "?" of the line
function zcAll(w){
  const a = (zcGot[w.market] || {}).ans, fut = zcFut(w);
  if(w.result.summary.chain !== "tradier" || !a || a.status !== "ok") return zcSay(a, w.result.summary.chain, fut).replace(/<[^>]+>/g, "") || "No answer yet";
  const say = {sign: "Calls or puts count a quarter less", vol: "Volatility moves with price", far: "With the expiries past 45 days"};
  return [`Zero gamma as counted, ${refWhen(a.asof)}: ${num(fut(a.zero_gamma), 0)}`, ...a.causes.map(c => `${say[c.key]}${c.key === "far" ? zcFarAt(a) : ""}: ${zcPx(c, fut)}`),
    ...(a.far && a.far.why ? [`${say.far}: unavailable, ${a.far.why}`] : [])].join("\n");
}
function zcDraw(w){
  $("zcRow").hidden = STATIC;
  if(STATIC) return;
  const g = zcGot[w.market];
  $("zcLine").innerHTML = zcSay(g && g.ans, w.result.summary.chain, zcFut(w));
  zcLoad(w.market);
}

const POINT_VALUE = {NQ: 20, MNQ: 2, ES: 50, MES: 5};        // $ per index point per futures contract
function renderStats(w, s, L, X){
  const r = X.ratios || {}, em = X.expected_move || {}, g = X.greeks || {}, d = w.result.delta, f = w.result.mapped ? w.result.mapped.mapping.factor : 1;
  const nearExp = s.basket[0], near = (s.by_expiry || {})[nearExp], lab = expName(X.nearest) || "Nearest";
  const fut = L.futures_equiv_of_ref ?? s.ref_price, contract = fut * (POINT_VALUE[market] || 1);    // $ notional of one contract
  const ct = usd => usd == null || !isFinite(usd) ? null : usd / contract;
  const tile = (k, v, sub, color) => `<div class="stat"><div class="eyebrow">${k}</div><div class="v"${color ? ` style="color:${color}"` : ""}>${v}</div><div class="s">${sub}</div></div>`;
  // the levels a trader looks for first: each with the side of the price it is on
  const p = v => v && typeof v === "object" ? v.price : v, emd = em.daily_points_fut ?? em.daily_points;
  const emc = em.anchor_fut ?? fut;                     // the range's centre: the same anchor the plan, ladder and levels use
  const px = oldDay(s.asof) ? fut : pxNow(w).price;                      // the sentence's price
  const away = v => v == null ? "" : num(Math.abs(v - px), 0) === "0" ? "at the price" : `${v > px ? "above" : "below"} the price`;
  // a wall price went through waits there up to 15 minutes (gexsys/steady.py): since when it is on that side
  const since = (w, s) => w && w.crossed && (w.price - px) * s < 0 && away(w.price) !== "at the price" ? ` since ${tmET(Date.parse(w.crossed.since))} ET` : "";
  const key = (k, v, color, why, more = "") => tile(k, v == null ? "-" : num(v), v == null ? "unavailable" + (why ? ": " + esc(why) : "") : away(v) + more, v == null ? "" : color);
  const zgWhy = /^NO CROSSING/i.test(L.zero_gamma_status || s.zero_gamma_status || "") ? "no crossing near price" : L.zero_gamma_status || s.zero_gamma_status || "";
  $("keyStrip").innerHTML = key("Zero gamma (est.)", p(L.zero_gamma), "var(--zg)", zgWhy) + key("Call wall", p(L.call_wall), "var(--pos)", "", since(L.call_wall, 1))
    + key("Put wall", p(L.put_wall), "var(--neg)", "", since(L.put_wall, -1))
    + tile("Expected move " + emDay(em), emd == null ? "-" : "±" + num(emd, 0), emd == null ? "" : `${num(emc - emd, 0)} – ${num(emc + emd, 0)} ${em.anchor_label ? "· " + esc(em.anchor_label) : "(1σ)"}${emWindow(em) ? " · " + emWindow(em) : ""}${bandNote(em) ? " · " + bandNote(em) : ""}`);   // ink: --em text read 4.4:1 in light
  const vanna = ct(g.vanna_usd_per_vol_pt == null ? null : -g.vanna_usd_per_vol_pt), fall = ct(g.fall_1pct_usd), rise = ct(g.rise_1pct_usd), charm = ct(g.charm_to_close_usd);
  // what modeled dealers do, one color per side of the trade: blue they buy, orange they sell. Over the whole 1% and until the close
  // (hedge_trades, gexsys/extras.py): the slopes at the price, shown until 27 Dec 2026, can have the other side
  const deal = (k, x, sub, none = "unavailable") => tile(k + " (model)", x == null ? "-" : (x >= 0 ? "Dealers buy " : "Dealers sell ") + num(Math.abs(x), 0) + " " + market, x == null ? none : sub, x == null ? "" : x >= 0 ? "var(--pos)" : "var(--neg)");
  // the next session's expiration, by its date: the tile beside says "next" of today's while today's options trade
  const iv = em.iv_now ?? em.daily_iv, ivExp = em.expiry_now || em.daily_iv_expiry;
  const end = g.charm_until ? new Date(g.charm_until) : null, endDay = end && etDay(end) !== etDay(new Date()) ? end.toLocaleDateString("en-US", {...ET, weekday: "short"}) + "'s" : "the";
  $("stats").innerHTML = [
    deal("If price falls 1%", fall, `modeled hedging, ${fall >= 0 ? "against" : "with"} the fall`),
    deal("If price rises 1%", rise, `modeled hedging, ${rise >= 0 ? "with" : "against"} the rise`),
    deal(`Charm to ${endDay} close`, charm, "modeled hedging from time alone, price and IV unchanged", end ? "not in the last 15 minutes" : "unavailable"),
    deal("Vanna: if IV rises 1 pt", vanna, "modeled hedging; the reverse if IV falls"),
    tile("Zero gamma moved", !d || d.zero_gamma == null ? "-" : signed(d.zero_gamma * f) + " pts", `since the previous update${!d || d.net_change == null ? "" : "; net GEX " + money(d.net_change)}`, !d || d.zero_gamma == null ? "" : d.zero_gamma >= 0 ? "var(--pos)" : "var(--neg)"),
    tile("Put / call: OI, volume", [r.pc_oi, r.pc_volume].map(x => x == null ? "-" : num(x)).join(" · "), `puts per call: open, and traded ${volDay()}; ${CK_ETF[market]} counted at index size`),
    tile("ATM implied vol", iv == null ? "-" : num(iv * 100, 1) + "%", iv == null ? "unavailable" : `annualized, ${ivExp ? new Date(ivExp + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"}) : "next"} expiration`),
    tile(`${esc(lab)} share of gamma`, near && s.gross ? num(100 * near.abs / s.gross, 0) + "%" : "-", "of all gamma expires next"),
  ].join("");
}

// ---------- Levels page: expirations and max pain

function renderExpiry(s){
  const rows = Object.entries(s.by_expiry || {}).sort((a, b) => a[0].localeCompare(b[0])).slice(0, 8);
  const mx = Math.max(1, ...rows.map(([, v]) => v.abs));
  $("byExpiry").innerHTML = rows.length ? `<table><tr><th>Expiration</th><th>Net gamma</th><th style="width:38%" title="This expiration's gamma, calls and puts added without sign, as a share of all expirations' (gross)">Share of all gamma</th></tr>${rows.map(([e, v]) => {
    const dLbl = new Date(e + "T12:00:00Z").toLocaleDateString("en-US", {weekday:"short", month:"short", day:"numeric", timeZone:"UTC"});
    return `<tr><td>${esc(dLbl)}</td><td class="m" style="color:${v.net >= 0 ? "var(--pos)" : "var(--neg)"}">${money(v.net)}</td>
      <td><span class="xbar" style="width:${Math.max(2, 100 * v.abs / mx * 0.7)}%;background:${v.net >= 0 ? "var(--pos)" : "var(--neg)"}"></span> <span class="m c-ink3">${s.gross ? num(100 * v.abs / s.gross, 0) : "-"}%</span></td></tr>`; }).join("")}</table>` : `<div>${stateHtml("empty", "Nothing to list yet", "This table fills from the options chain. It appears with the next refresh, about a minute while the market is open.")}</div>`;
}

function renderMaxPain(X){
  const mp = (X.max_pain || []).slice(0, 8);
  $("maxpain").innerHTML = mp.length ? `<table><tr><th>Expiration</th><th>Max pain</th><th>Open interest</th></tr>${mp.map(m => {
    const d = new Date(m.expiration + "T12:00:00Z").toLocaleDateString("en-US",{weekday:"short",month:"short",day:"numeric",timeZone:"UTC"});
    return `<tr><td>${esc(d)}</td><td class="m c-mp">${num(m.price)}</td><td class="m">${num(m.oi,0)}</td></tr>`; }).join("")}</table>` : `<div>${stateHtml("empty", "Nothing to list yet", "This table fills from the options chain. It appears with the next refresh, about a minute while the market is open.")}</div>`;
}



// ---------- Levels page: today's plan and what changed since the session began
let planScr = null, planScrAt = 0;
function planEarnings(k){
  // drivers reporting before the next open, with the move their options price in (from the screener data)
  if(Date.now() - planScrAt > 5 * 60 * 1000){
    planScrAt = Date.now();
    fetchFresh(STATIC ? "data/screener.json" : "/api/screener").then(r => r.json()).then(d => { planScr = d; if(page === "levels" && data) renderPlan(curW()); }).catch(() => {});
  }
  return ((planScr && planScr.stocks) || []).filter(r => r["w_" + k] && r.earn_move && r.earnings)
    .sort((a, b) => Math.abs(b["earn_pts_" + k] || 0) - Math.abs(a["earn_pts_" + k] || 0)).slice(0, 4);
}
// ---------- level history (Levels page): each past session's levels from the last calculation before its 9:30 AM ET
// open, frozen by the track record, with how that day traded. Index levels are converted with today's basis (today's own
// row with the ratio frozen at its open, as the Cockpit and Quant: on 24 Dec 2026 its put wall read a point apart here and there), so
// they line up with a back-adjusted continuous chart (NQ1! / ES1!) the same way the indicator's past levels do
// Each session is the Alpha Ledger's own row (one plan per session, whichever option chain made it), so the two pages
// never disagree
const LH_TAG = {tradier: "Tradier", occ: "estimate"};
const lhRows = (rec, mk) => { const all = ((rec && rec.sessions) || []).filter(s => s.market === mk).sort((a, b) => b.session.localeCompare(a.session)), rows = all.filter(s => s.plan); return {rows, gaps: all.filter(s => !s.plan && s.status !== "pending" && (!rows.length || s.session >= rows[rows.length - 1].session))}; };
let lhAt = 0, lhAsk = null, trkAsk = null, trkBad = false;            // trkBad: the last try failed
// the Alpha Ledger's answer, asked once: whoever needs it while it is under way waits for the same one (235 KB came twice, 29 Dec 2026)
const trkGet = () => trkAsk = trkAsk || fetchFresh(API.track).then(okJson).then(d => { lhAt = Date.now(); trkBad = false; return d; }, e => { trkBad = true; throw e; }).finally(() => { trkAsk = null; });
const LH_PAGES = ["levels", "bias", "briefings"];         // the pages that show something of it: no other asks for it
function loadLevelHistory(){
  if(trk && trk.sessions && Date.now() - lhAt < 10 * 60e3) return renderLevelHistory();
  if(lhAsk) return lhAsk;
  return lhAsk = trkGet().finally(() => { lhAsk = null; }).then(d => { trk = d; renderLevelHistory(); if(page === "track") renderTrack(); if(page === "bias") render(); if(page === "briefings") renderBriefings(); })
    .catch(() => { lhAt = 0; if(!trk || !trk.sessions) $("lhTable").innerHTML = `<div class="expl">Level history unavailable: the saved sessions did not load. It tries again with the next data refresh.</div>`; if(page === "bias") renderBias(curW()); }).then(settle);
}
function renderLevelHistory(){
  if(page !== "levels") return;
  const w = curW(), r = w && w.result, mp = r && r.mapped && r.mapped.mapping;
  if(!trk || !trk.sessions){ $("lhTable").innerHTML = `<div class="expl"><span class="skeleton sk-line">Loading the saved sessions</span></div>`; return; }
  const fut = (p, s) => { const m = (s && openMap(r, s.session)) || mp || {}; return p == null ? null : futPx(p, m.factor || 1, m.offset); };
  const {rows: ss, gaps} = lhRows(trk, market);
  const day = s => new Date(s + "T12:00:00Z").toLocaleDateString("en-US", {weekday: "short", month: "short", day: "numeric", timeZone: "UTC"});
  // the days no record saved a plan for: counted here, the dates on hover, the why in the "?" help
  $("lhSub").innerHTML = ss.length ? esc(`${market} · ${ss.length} session${ss.length === 1 ? "" : "s"}, ${sday(ss[ss.length - 1].session)} – ${sday(ss[0].session)}`)
    + (gaps.length ? ` · <span title="${esc(`No calculation from before the open was saved for ${gaps.map(s => day(s.session)).join(", ")}`)}">${gaps.length} not saved</span>` : "") : "";
  const tag = s => !LH_TAG[s.source] ? "" : ` <span class="trk-tag" title="${esc([(trk.names || {})[s.source], s.rebuilt ? "rebuilt after the open from data saved before it" : ""].filter(Boolean).join("; "))}">${LH_TAG[s.source]}</span>`;
  if(!ss.length){ $("lhTable").innerHTML = `<div>${stateHtml("empty", `No ${market} sessions saved yet`, "The 9:30 AM ET paste of each session is saved here once that session has opened.")}</div>`; $("lhChart").innerHTML = ""; return; }
  const wl = x => !x ? `<span class="dim">-</span>` : x.held ? `<span class="trk-tag good">held</span>` : x.closed_beyond ? `<span class="trk-tag bad">broke</span>` : `<span class="dim">not reached</span>`;
  $("lhTable").innerHTML = `<table class="trk-table"><tr><th>Session</th><th>Regime</th><th>Zero gamma</th><th>Call wall</th><th>Put wall</th><th>Abs gamma</th><th>±1<i class="sg">σ</i> band</th><th>Range</th><th>Close</th></tr>${ss.map(s => {
    const p = s.plan, oc = s.outcome, reg = p.regime ? regWord(p.regime) : "", col = regInk(p.regime), px = v => v == null ? "-" : num(fut(v, s), 2);
    return `<tr><td>${esc(day(s.session))}${tag(s)}</td><td><span style="color:${col}">${esc(reg || "-")}</span></td><td class="m">${px(p.zg)}</td>
      <td class="m">${px(p.cw)}<span class="lh-w">${oc ? wl(oc.cw) : ""}</span></td><td class="m">${px(p.pw)}<span class="lh-w">${oc ? wl(oc.pw) : ""}</span></td><td class="m">${px(p.ag)}</td>
      <td class="m">${p.ref && p.em ? `${px(bandMid(p) - p.em)} – ${px(bandMid(p) + p.em)}` : "-"}</td>
      <td class="m">${oc ? `${px(oc.low)} – ${px(oc.high)}` : `<span class="dim">${esc(s.status === "pending" ? pendWord(s.session) : s.status)}</span>`}</td>
      <td class="m">${oc ? px(oc.close) : "-"}</td></tr>`; }).join("")}</table>`;
  renderLevelHistoryChart(ss.slice(0, 20).reverse(), fut);
}
// oldest left: a column per session with its ±1σ band, the day's range and close, and dashes at its levels
const bandMid = p => p.em_anchor || p.ref;                  // the expected range's centre: the last close since 28 Dec 2026, before it the plan's own price
function renderLevelHistoryChart(ss, fut){
  const svg = $("lhChart"), W = Math.max(280, $("lhWrap").clientWidth || 600), H = 230, pl = 8, pr = 64, pt = 10, pb = 26;
  const done = ss.filter(s => s.outcome);
  const ranges = done.flatMap(s => [s.outcome.low, s.outcome.high]).concat(ss.flatMap(s => [bandMid(s.plan) - s.plan.em, bandMid(s.plan) + s.plan.em]));
  if(!ranges.length){ svg.innerHTML = ""; return; }
  // the y range covers every day's range and band; a level far outside it (a wall 9% away) is left off
  let lo = Math.min(...ranges), hi = Math.max(...ranges); const padY = (hi - lo) * 0.06; lo -= padY; hi += padY;
  const bw = (W - pl - pr) / ss.length, x = i => pl + bw * (i + 0.5), y = v => pt + (hi - v) / (hi - lo) * (H - pt - pb);
  const inside = v => v != null && v >= lo && v <= hi;
  const ticks = [0, 1, 2, 3, 4].map(k => lo + (hi - lo) * k / 4);
  let g = ticks.map(t => `<line x1="${pl}" x2="${W - pr}" y1="${y(t)}" y2="${y(t)}" stroke="rgba(var(--fg-rgb),.06)"/><text x="${W - pr + 6}" y="${y(t) + 4}" fill="var(--ink4)" font-size="10.5" font-family="var(--mono)">${num(fut(t), 0)}</text>`).join("");
  ss.forEach((s, i) => {
    const p = s.plan, oc = s.outcome, cx = x(i), half = Math.max(3, Math.min(14, bw * 0.32));
    const tip = `${day0(s.session)} · ZG ${num(fut(p.zg, s), 0)} · CW ${num(fut(p.cw, s), 0)} · PW ${num(fut(p.pw, s), 0)}` + (oc ? ` · range ${num(fut(oc.low, s), 0)}-${num(fut(oc.high, s), 0)} · close ${num(fut(oc.close, s), 0)}` : "");
    g += `<g><title>${esc(tip)}</title><rect x="${cx - half - 3}" y="${y(bandMid(p) + p.em)}" width="${2 * half + 6}" height="${Math.max(1, y(bandMid(p) - p.em) - y(bandMid(p) + p.em))}" fill="rgba(var(--fg-rgb),.07)"/>`;
    if(oc) g += `<line x1="${cx}" x2="${cx}" y1="${y(oc.high)}" y2="${y(oc.low)}" stroke="var(--ink3)" stroke-width="2"/><line x1="${cx - 4}" x2="${cx + 4}" y1="${y(oc.close)}" y2="${y(oc.close)}" stroke="var(--ink)" stroke-width="2"/>`;
    for(const [k, c] of [["cw", "var(--pos)"], ["pw", "var(--neg)"], ["zg", "var(--zg)"]])
      if(inside(p[k])) g += `<line x1="${cx - half}" x2="${cx + half}" y1="${y(p[k])}" y2="${y(p[k])}" stroke="${c}" stroke-width="2.5"${k === "zg" ? ` stroke-dasharray="3 2"` : ""}/>`;
    g += `<rect x="${cx - bw / 2}" y="${pt}" width="${bw}" height="${H - pt - pb}" fill="transparent"/></g>`;
    // counted back from the newest day, so it always has its date and the last two labels never touch (12/1012/11)
    if((ss.length - 1 - i) % Math.max(1, Math.ceil(ss.length / Math.max(2, Math.floor((W - pl - pr) / 70)))) === 0)
      g += `<text x="${Math.max(cx, pl + 16)}" y="${H - 8}" text-anchor="middle" fill="var(--ink4)" font-size="10.5" font-family="var(--mono)">${esc(new Date(s.session + "T12:00:00Z").toLocaleDateString("en-US", {month: "numeric", day: "numeric", timeZone: "UTC"}))}</text>`;
  });
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("width", W); svg.setAttribute("height", H);
  svg.innerHTML = g;
}
// ---------- the level map: where price sits among today's levels, on one price scale (the reference price ± 3.3 expected moves).
// Above zero gamma is shaded blue, below orange; the grey band is the day's ±1σ; the bars behind are gamma by price.
// A level beyond the scale is pinned to the edge with an arrow, so the scale never lies about distance.
const MAP_SPAN = 3.3;
function niceStep(raw){ const e = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 2.5, 5, 10].map(m => m * e).find(x => x >= raw); }
const PROBE_HINT = "Point at the field for the gamma at any price.";
// the total curve at a price, straight between its two nearest points; off its range: null (never extrapolated)
function fieldAt(curve, at){
  for(let i = 1; i < curve.length; i++){ const [p0, n0] = curve[i - 1], [p1, n1] = curve[i];
    if(at >= Math.min(p0, p1) && at <= Math.max(p0, p1)) return p1 === p0 ? n0 : n0 + (n1 - n0) * (at - p0) / (p1 - p0); }
  return null;
}
function renderLevelMap(w, L, X, ref, q = {price: ref, calc: true}){
  const box = $("lvMap"), lv = (w.result.session || {}).levels || {}, em = X.expected_move || {};
  const d = em.daily_points_fut ?? em.daily_points, a = em.anchor_fut ?? em.anchor ?? ref, p = v => v && typeof v === "object" ? v.price : v;
  if(ref == null || !d){ box.innerHTML = `<div class="expl">No map in this update: it needs the price and the day's expected move.</div>`; $("lvMapSub").textContent = ""; return; }
  const lines = [];
  for(const [k, v, c] of [["CW", p(L.call_wall), "pos"], ["C1", lv.C1, "pos"], ["Flip", lv.flip, "zg"], ["ZG", p(L.zero_gamma), "zg"], ["Ab1", lv.Ab1, "ag"], ["P1", lv.P1, "neg"], ["PW", p(L.put_wall), "neg"]]){
    if(v == null || !isFinite(v)) continue;
    const same = lines.find(l => Math.abs(l.v - v) < 0.01);          // the same price twice is one line with both names
    same ? same.k += " · " + k : lines.push({k, v, c});
  }
  const W = Math.max(300, Math.round(box.clientWidth) || 560), H = W < 420 ? 290 : 340, top = 14, bot = H - 14, xr = W < 420 ? 112 : 168, xe = W - 2;
  const lo = ref - MAP_SPAN * d, hi = ref + MAP_SPAN * d, y = v => bot - (v - lo) / (hi - lo) * (bot - top);
  const zg = p(L.zero_gamma), yz = zg == null ? null : Math.max(top, Math.min(bot, y(zg)));
  let g = yz == null ? "" : `<rect x="${xr}" y="${top}" width="${xe - xr}" height="${yz - top}" class="m-posz"/><rect x="${xr}" y="${yz}" width="${xe - xr}" height="${bot - yz}" class="m-negz"/>`;
  g += `<rect x="${xr}" y="${y(a + d)}" width="${xe - xr}" height="${y(a - d) - y(a + d)}" class="m-band"/>`;
  // The field (Meridian). On the meridian, the strike tone: the model's net gamma at each strike bin, deepest where the
  // walls are. Across it, the total curve: the model's net gamma if the price were at each level (result.profile, index
  // prices times the frozen basis the other levels use), right of the axis positive and left negative, so it crosses
  // the axis at zero gamma. The price is the bead on the meridian.
  const xm = Math.round(xr + (xe - xr) / 2), half = (xe - xr) * 0.42;
  const pr = X.profile, base = pr && (pr.base_fut ?? pr.base), step = pr && (pr.width_fut ?? pr.width);
  const bins = pr && pr.values && base != null && step && pr.max_abs ? pr.values.map((v, i) => [base + i * step, v / 99 * pr.max_abs, v]) : [];
  for(const [pv, , v] of bins){ if(!v || pv - step / 2 > hi || pv + step / 2 < lo) continue;
    const y0 = Math.max(top, y(pv + step / 2)), y1 = Math.min(bot, y(pv - step / 2));
    g += `<rect x="${xm - 7}" y="${y0.toFixed(1)}" width="14" height="${Math.max(0.5, y1 - y0).toFixed(1)}" fill-opacity="${(0.15 + 0.85 * Math.abs(v) / 99).toFixed(2)}" class="m-tone ${v < 0 ? "neg" : "pos"}"/>`; }
  const f = w.result.mapped && w.result.mapped.mapping ? w.result.mapped.mapping.factor : 1;
  const curve = (w.result.profile || []).map(q => [q.price * f, q.net]).filter(([pp, n]) => pp >= lo && pp <= hi && isFinite(n));
  const cmax = Math.max(0, ...curve.map(c => Math.abs(c[1])));
  g += `<line x1="${xm}" x2="${xm}" y1="${top}" y2="${bot}" class="m-axis"/><text x="${xm - 5}" y="${top - 3}" text-anchor="end" class="m-t">− gamma</text><text x="${xm + 5}" y="${top - 3}" class="m-t">+ gamma</text>`;
  if(curve.length > 1 && cmax > 0) g += `<path d="${curve.map(([pp, n], i) => `${i ? "L" : "M"}${(xm + n / cmax * half).toFixed(1)} ${y(pp).toFixed(1)}`).join("")}" class="m-curve"/>`;
  const tk = niceStep(MAP_SPAN * d / 3), ticks = [];
  for(let t = Math.ceil(lo / tk) * tk; t <= hi; t += tk){ g += `<line x1="${xr}" x2="${xe}" y1="${y(t)}" y2="${y(t)}" class="m-grid"/>`; ticks.push(t); }
  const pins = lines.map(l => ({...l, yy: Math.max(top + 6, Math.min(bot - 6, y(l.v))), off: l.v > hi ? "↑ " : l.v < lo ? "↓ " : ""}));
  pins.push({k: market, v: q.price, px: true, yy: Math.max(top, Math.min(bot, y(q.price)))});
  pins.sort((u, v) => u.yy - v.yy);
  pins.forEach((l, i) => { l.ly = i ? Math.max(l.yy, pins[i - 1].ly + 28) : l.yy; });   // labels never overlap
  const shift = Math.max(0, pins.at(-1).ly - (bot - 4)); pins.forEach(l => { l.ly -= shift; });
  for(const l of pins){
    if(l.px){ g += `<line x1="${xr}" x2="${xe}" y1="${l.yy}" y2="${l.yy}" class="m-px"/><circle cx="${xm}" cy="${l.yy}" r="6" class="m-bead"/><path d="M${xr - 10} ${l.ly} L${xr} ${l.yy}" class="m-lead px"/>
      <rect x="0" y="${l.ly - 11}" width="${xr - 10}" height="22" rx="5" class="m-pill"/><text x="8" y="${l.ly + 4}" class="m-pillt">${W < 420 ? "" : esc(market) + (w.result.mapped && q.calc ? " eq. " : " ")}${pxTxt(w, q, "tspan")}</text>`; continue; }
    g += `<line x1="${xr}" x2="${xe}" y1="${l.yy}" y2="${l.yy}" class="m-lv ${l.c}${l.off ? " off" : ""}${l.k.startsWith("ZG") || l.k.startsWith("Flip") ? " dash" : ""}"/>
      <path d="M${xr - 10} ${l.ly} L${xr} ${l.yy}" class="m-lead ${l.c}"/>
      <text x="0" y="${l.ly + 4}" class="m-k ${l.c}">${l.off}${esc(l.k)} <tspan class="m-v">${num(l.v)}</tspan></text>`;
  }
  for(const t of ticks) g += `<text x="${xe - 4}" y="${y(t) - 3}" text-anchor="end" class="m-t">${num(t, 0)}</text>`;
  // each zone's name stands in its corner, or the first place further in that no level's line runs through
  const free = (from, step, end) => { for(let q = from; step > 0 ? q <= end : q >= end; q += step) if(!pins.some(l => l.yy > q - 13 && l.yy < q + 5)) return q; return from; };
  if(yz != null){ g += `<text x="${xr + 6}" y="${free(top + 12, 4, yz - 5)}" class="m-z pos">POSITIVE GAMMA</text><text x="${xr + 6}" y="${free(bot - 5, -4, yz + 13)}" class="m-z neg">NEGATIVE GAMMA</text>`; }
  // the same picture in words, for screen readers
  const here = fieldAt(curve, q.price), deep = bins.filter(b => b[0] >= lo && b[0] <= hi).sort((u, v) => Math.abs(v[2]) - Math.abs(u[2]))[0];
  const words = `${market} ${num(q.price)}. ${here == null ? "Total modeled gamma at the price: unavailable." : `Total modeled gamma at the price: ${money(here)} per 1% move.`} `
    + `${zg == null ? "The model found no zero-gamma crossing in its range." : `It crosses zero at ${num(zg)}.`} `
    + `${deep ? `Deepest strike tone: ${num(deep[0], 0)}, ${deep[1] < 0 ? "negative" : "positive"}.` : ""} `
    + lines.map(l => `${l.k} ${num(l.v)}.`).join(" ");
  g += `<line x1="${xr}" x2="${xe}" y1="0" y2="0" class="m-probe-ln" visibility="hidden"/>`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(market)} price ${num(q.price)} in the gamma field among today's levels">${g}</svg>
    <p class="vh">${esc(words)}</p>
    <div class="m-probe">${PROBE_HINT}</div>
    <div class="legend"><span><i class="sw m-sw-band"></i>Day ±1σ ${num(a - d, 0)} – ${num(a + d, 0)}</span><span><i class="sw m-sw-tone"></i>Strike gamma</span><span><i class="sw m-sw-curve ln"></i>Total if price were there</span><span>↑ ↓ beyond ±${MAP_SPAN}σ</span></div>`;
  // the probe: point or tap anywhere on the field for the exact numbers at that price
  const svg = box.querySelector && box.querySelector("svg"), out = svg && box.querySelector(".m-probe"), ln = svg && svg.querySelector(".m-probe-ln");
  const at = yy => hi - (yy - top) / (bot - top) * (hi - lo);
  if(svg) svg.onpointermove = e => {
    const r = svg.getBoundingClientRect(), yy = (e.clientY - r.top) * H / r.height;
    if(yy < top || yy > bot){ ln.setAttribute("visibility", "hidden"); return; }
    const v = at(yy), b = bins.find(q => Math.abs(q[0] - v) <= step / 2), tot = fieldAt(curve, v);
    ln.setAttribute("y1", yy); ln.setAttribute("y2", yy); ln.setAttribute("visibility", "visible");
    out.textContent = `${num(v, 0)} · strike gamma ${!b ? "none saved here" : b[2] ? "about " + money(b[1]) : "under 1% of the largest"} · total if price were here ${tot == null ? "unavailable" : money(tot)} (per 1% move)`;
  };
  $("lvMapSub").textContent = `${w.result.mapped ? market + " equiv. of " + w.source : w.source + " prices"} · ±${MAP_SPAN}σ around the reference price`;
}
// ---------- what the price decides on this page: its number, its place among the levels, the side it is on. Drawn with every calculation, and between
// two as the price moves on (ckTick): its numbers at each trade; looked at once a second, its marks on the map and the chart, and everything when it is
// on another side
let lvWas = null;
function lvSides(w, px){
  const L = w.result.mapped || w.result.summary, all = [...levels(L, L.extras || {}).map(x => x[3]), ...Object.values((w.result.session || {}).levels || {}), ...rankedLevels(L).map(x => x[1])];
  return all.map(p => typeof p !== "number" ? "" : Math.abs(p - px) < .5 ? "0" : p < px ? "-" : "+").join("");
}
function lvDraw(w){
  const s = w.result.summary, L = w.result.mapped || s, X = L.extras || {}, ref = pxRef(w), q = pxNow(w);
  renderHero(w, s, L, X, ref);
  renderPlan(w);
  renderLevelMap(w, L, X, ref, q);
  renderLadder(L, X, q.price, s.backup ? (s.chain === "occ+lse" ? "smile" : "curve") : "");
  renderChart(w, s, L, ref, q.price);
  renderStats(w, s, L, X);
  zcDraw(w);
  lvWas = {at: performance.now(), px: q.price, calc: q.calc, sides: lvSides(w, q.price)};
}
function lvMove(){
  const w = curW(), was = lvWas; if(!w || !w.result || !was) return;
  const q = pxNow(w), now = performance.now(); if(q.calc !== was.calc) return lvDraw(w);        // the first live price
  if(now - was.at < 1000) return;
  was.at = now; if(lvSides(w, q.price) !== was.sides) return lvDraw(w);
  const s = w.result.summary, L = w.result.mapped || s, X = L.extras || {}, em = X.expected_move || {};
  if(!(Math.abs(q.price - was.px) >= .005 * (em.daily_points_fut ?? em.daily_points))) return;      // less than a pixel
  was.px = q.price;
  if($("lvMap").offsetParent && !$("lvMap").matches(":hover")) renderLevelMap(w, L, X, pxRef(w), q);      // under the pointer it stands still
  if($("chartwrap").offsetParent) renderChart(w, s, L, pxRef(w), q.price);
}
// the two folded sections remember whether this viewer left them open; a chart drawn while folded is redrawn at its real width
const foldAuto = new Set();                                 // a fold opened by the page, not the viewer, is not remembered
for(const id of ["lvMore", "lvHist"]){
  const el = $(id); el.open = store.get("gex." + id, "0") === "1";
  el.addEventListener("toggle", () => { if(!foldAuto.delete(id)) store.set("gex." + id, el.open ? "1" : "0"); if(id === "lvHist" && el.open && data) loadLevelHistory(); });
}
const openFold = id => { if($(id).open) return; foldAuto.add(id); $(id).open = true; };     // toggle fires later, once
// ---------- Levels: density (Glance / Work / Study) and the order of the day
// Both are set once, at load, before anything is drawn, so nothing jumps. The phase comes from the market calendar the
// last visit saved (data.calendar, from marketcal); a first visit keeps the session order. The nav never changes.
const DENSITY = ["glance", "work", "study"];
function setDensity(d, save = true){
  if(!DENSITY.includes(d)) d = "work";
  if(save) store.set("gex.density", d);
  document.body.classList.remove(...DENSITY.map(x => "dens-" + x)); document.body.classList.add("dens-" + d);
  document.querySelectorAll("#density button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.d === d)));
  if(d === "study") ["lvMore", "lvHist"].forEach(openFold);
}
document.querySelectorAll("#density button").forEach(b => b.onclick = () => setDensity(b.dataset.d));
const LV_LEAD = {"before the open": ["lvHead", "planRow"], "after the close": ["lvHead", "lvHist"], "no cash session today": ["lvHead", "lvHist"]};
const LV_PHASE = {"before the open": ["Before the open", "the plan comes first"], "cash session": ["Cash session"],
  "after the close": ["After the close", "level history comes first"], "no cash session today": ["No cash session today", "level history comes first"]};
let lvPhase = null;                      // the phase the cards were put in order for, once, at load
// what comes first is said only while it does: a page opened before the bell kept "Before the open" and its plan all day (24 Dec 2026)
const phaseLine = phase => { const [word, lead] = LV_PHASE[phase] || [""]; return lead && lead === (LV_PHASE[lvPhase] || [])[1] ? `${word}: ${lead}` : word; };
function orderLevels(phase){
  const v = $("levelsView"), lead = LV_LEAD[phase] || [];
  [...lead].reverse().forEach(id => v.prepend($(id)));
  if(lead.includes("lvHist") && !document.body.classList.contains("dens-glance")) openFold("lvHist");
  lvPhase = phase; $("phaseLab").textContent = phaseLine(phase);
}
// today's session (or, with none today, the next one): an early close and the roll week, in words, from marketcal
function calNotes(d, cal){
  const sp = sessionPhase(d, cal), s = sp.session || sp.next, out = [];
  if(!s) return out;
  const t = new Date(s.close).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit"});
  if(s.early) out.push(`${sp.session ? "Early close today" : "Next session closes early"}, ${t} ET`);
  if(s.roll_week) out.push("Futures roll week: levels use the frozen 9:30 AM basis");
  return out;
}
const day0 = s => new Date(s + "T12:00:00Z").toLocaleDateString("en-US", {weekday: "short", month: "short", day: "numeric", timeZone: "UTC"});
// the one plan zone price is in. The flip decides the side first: when C1 sits below the flip (or P1 above it) the
// zones would overlap, and price can only be in one ("above C1" also needs price above the flip, "below P1" below it)
function planHere(ref, C1, P1, F){
  if(ref == null) return null;
  if(F == null) return C1 != null && ref >= C1 ? "above" : P1 != null && ref < P1 ? "below" : null;
  if(ref >= F) return C1 != null && C1 > F && ref < C1 ? "upper" : C1 != null ? "above" : null;
  return P1 != null && P1 < F && ref >= P1 ? "lower" : P1 != null ? "below" : null;
}
// the outer zones' edges: C1 and P1, or the flip when C1 sits below it (P1 above it), so no two zones overlap
const planEdges = (C1, P1, F) => [F == null || C1 > F ? C1 : F, F == null || P1 < F ? P1 : F];
// each level's own hit rate (Phase 5, owner 19 Dec): its first touches after 9:30 that turned price back, from the
// level_reaction v2 study the Alpha Ledger's Edge tests show (every session, all sources; the tip names the last one);
// counts only until HIT_MIN touches, then the share too. Nothing is computed here: the study's own counts.
const HIT_MIN = 15;
let planHit = null, planHitAt = 0;
function planHits(){
  if(Date.now() - planHitAt > 10 * 60 * 1000){
    planHitAt = Date.now();
    (async () => {
      const r = await fetchFresh(API.studies);
      planHit = r.ok ? await r.json() : null;
      if(page === "levels" && data) renderPlan(curW());
    })().catch(() => {});
  }
  return planHit;
}
// the three levels nearest above and below price (first expiry's C / P / Ab, zero gamma, the walls), in futures prices
// Only for the levels this list and the study both take from every expiry: the study's C1-P3 and Ab1 are the all-expiry
// ranking's, this list's the first expiry's, usually other strikes, so their counts would be another level's record.
function hitText(market, name){
  if(!["ZG", "CW", "PW"].includes(name)) return null;
  const H = planHit && planHit.markets && planHit.markets[market], row = H && (H.level_reaction || []).find(x => x.type === name);
  const o = row && row.outcomes;
  if(!o) return null;
  const n = (o.reject || 0) + (o.break || 0) + (o.stall || 0), sn = row.sessions;
  const thru = H.data_through ? ", through " + new Date(H.data_through + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric", timeZone: "UTC"}) : "";
  const txt = !n ? "no touch yet" : `turned ${o.reject} of ${n}` + (n >= HIT_MIN ? ` (${Math.round(100 * o.reject / n)}%)` : "");
  const all = planHit.series || {}, late = H.rebuilt ? `; ${H.rebuilt} of ${H.sessions} sessions are rebuilt days` : "";
  return {txt, tip: `${name}: ${n ? `${o.reject} of its ${n} first touch${n === 1 ? "" : "es"} after 9:30 AM ET turned price back within 60 minutes` : "not touched yet"}, ${sn} session${sn === 1 ? "" : "s"} of the ${all.name || "track record"}${thru}${late}${n && n < HIT_MIN ? `; the share shows from ${HIT_MIN} touches` : ""}. Only when price came to it during the session, not when it had jumped over it before the open. A count, not a forecast.`};
}
// a ranked C / P level with next to nothing behind it: under 5% of the first expiry's strongest one. By early afternoon the
// other side of a one-sided 0DTE book can be that thin: on the afternoon of 23 Dec 2026 NQ's P1 held next to nothing beside C1 and
// jumped from pass to pass, drawn like any level. {name: "0.5% of C1"}; a label only, no level changes. Decided on the shares as the paste holds them, to a
// tenth of a percent, so that the indicator and the pages draw the same levels
const THIN = 0.05;
function thinLevels(M){
  const n = ((M || {}).extras || {}).nearest || {}, rk = n.ranked || n.ranked_etf || {}, out = {};
  const all = [["call", "C"], ["put", "P"]].flatMap(([k, c]) => (rk[k] || []).map((x, i) => [c + (i + 1), x])), share = all.every(([, x]) => typeof x.share === "number");
  const size = x => share ? x.share : Math.abs(x.value || 0), pct = x => share ? Math.round(1000 * x.share) / 10 : size(x);
  // the strongest of all, as the indicator takes it: a name that is held (gexsys/steady.py) can stand before one that is a little stronger
  const top = all.reduce((a, x) => a && size(a[1]) >= size(x[1]) ? a : x, null);
  if(top && size(top[1]) > 0) for(const [n, x] of all) if((share || typeof x.value === "number") && pct(x) < THIN * pct(top[1]))
    out[n] = `${size(x) < 0.001 * size(top[1]) ? "<0.1" : num(100 * size(x) / size(top[1]), 1)}% of ${top[0]}`;
  return out;
}
// how much of the first expiry's modeled net gamma stands behind each of its call and put levels, in percent to a tenth, as the paste holds it: {C1: 27.4}.
// The By weight view draws a level as heavy as that
function levelShares(M){
  const n = ((M || {}).extras || {}).nearest || {}, rk = n.ranked || n.ranked_etf || {};
  return Object.fromEntries([["call", "C"], ["put", "P"]].flatMap(([k, c]) => (rk[k] || []).map((x, i) => [c + (i + 1), x.share])).filter(x => typeof x[1] === "number").map(([n, s]) => [n, Math.round(1000 * s) / 10]));
}
const thinTip = (nm, x) => `${nm} holds ${x}'s modeled gamma: too little to lean on, and it can jump to another strike at any reading.`;
// the first expiry's ranked levels with their prices, those the charts and the indicator draw: C1, C2, P1, P2 and Ab1, and C3 to C7 and P3 to P7 that
// are not thin. "The next level" is looked up in them, here, in the plan and on the Cockpit: with the first ones alone it said "CW, then none" below C3
// (26 Dec 2026), with every one it named levels that no chart draws (28 Dec 2026)
function rankedLevels(M){
  const n = ((M || {}).extras || {}).nearest || {}, rk = n.ranked || n.ranked_etf || {}, thin = thinLevels(M);          // as gexsys/session.py picks C1 and P1
  return [["call", "C"], ["put", "P"], ["abs", "Ab"]].flatMap(([k, c]) => (rk[k] || []).map((x, i) => [c + (i + 1), lvPrice(x)]))
    .filter(([nm, p]) => p != null && isFinite(p) && (/^([CP][12]|Ab1)$/.test(nm) || nm[0] !== "A" && !thin[nm]));
}
// the next call level above a price (put level below it) among them, [name, price], or null. They are numbered by strength: C2 can lie below C1
const nextRanked = (M, code, from) => rankedLevels(M).filter(([n, v]) => n[0] === code && (code === "C" ? v > from + 0.005 : v < from - 0.005))
  .reduce((a, x) => !a || (code === "C" ? x[1] < a[1] : x[1] > a[1]) ? x : a, null);
// whose gamma the plan's zones hold, by the flip's name (flipName): on a weekend, a holiday or an evening nothing expires that day
const zoneGamma = flip => flip === "0DTE flip" ? "0DTE " : "first-expiry ";
// what an outer zone is: its gamma, and the level it lies past where its edge is another one ("Above C1 ... past C1" said it twice)
const outerZone = (gamma, code, level, edge, F) => [F != null && gamma, (F == null || edge !== level) && `past ${code}`].filter(Boolean).join(", ");
function nearLevels(w, q){
  const ref = q.price;
  const M = (w.result.mapped || w.result.summary), n = ((M.extras || {}).nearest || {});
  const all = [["ZG", lvPrice(M.zero_gamma)], ["CW", lvPrice(M.call_wall)], ["PW", lvPrice(M.put_wall)], [flipName(Date.now(), n), lvPrice(n.zero_gamma)], ...rankedLevels(M)];
  if(ref == null) return "";
  const lv = [];                                         // levels at one price share a row: three names, one price to read
  for(const [nm, p] of all){ if(p == null || !isFinite(p)) continue; const same = lv.find(x => Math.abs(x[1] - p) < 0.005); same ? same[0].push(nm) : lv.push([[nm], p]); }
  const up = lv.filter(([, p]) => p > ref).sort((a, b) => a[1] - b[1]).slice(0, 3).reverse(), dn = lv.filter(([, p]) => p <= ref).sort((a, b) => b[1] - a[1]).slice(0, 3);
  if(!up.length && !dn.length) return "";
  planHits();
  const thin = thinLevels(M);
  const col = nm => nm[0] === "C" ? "c-pos" : nm[0] === "P" ? "c-neg" : "";
  const row = ([names, p]) => { const h = names.map(nm => [nm, thin[nm] ? {txt: "thin", tip: thinTip(nm, thin[nm])} : hitText(w.market, nm)]).filter(x => x[1]);
    return `<div><b>${names.map(nm => `<span class="${col(nm)}">${esc(nm)}</span>`).join(" · ")}</b><span class="m">${num(p, 2)}</span><span class="hit"${h.length ? ` title="${esc(h.map(x => x[1].tip).join(" "))}"` : ""}>${h.map(([nm, x]) => esc((names.length > 1 ? nm + " " : "") + x.txt)).join(" · ")}</span></div>`; };
  return `<div class="plan-near"><span class="eyebrow">Levels near price${n.label ? " · " + esc(expName(n)) : ""}</span>${up.map(row).join("")}<div class="here"><b>Price</b><span class="m">${pxTxt(w, q)}</span><span></span></div>${dn.map(row).join("")}</div>`;
}
function renderPlan(w){
  const S = w && w.result && w.result.session;
  if(!S || !S.levels){ const why = !w || !w.result ? (w && w.health && w.health.last_error ? "the options source failed: see Data health" : "the first calculation has not finished")
      : w.result.summary && w.result.summary.status === "UNAVAILABLE" ? "the last calculation was unavailable: see Data health" : "this reading has no first-expiry levels";
    $("planCard").innerHTML = `<div class="eyebrow">Today's plan</div><div class="expl">No plan: no pre-open reading (${esc(why)}).</div>`; $("chgFeed").innerHTML = ""; return; }
  const lv = S.levels, s = w.result.summary, X = (w.result.mapped || s).extras || {}, em = X.expected_move || {};
  const k = market === "ES" ? "es" : "nq";
  const p = x => x == null ? "-" : num(x, 0), d = (em.daily_points_fut ?? em.daily_points), a = em.anchor_fut ?? em.anchor;
  const now = new Date(), phase = sessionPhase(now, data && data.calendar).phase;
  const old = oldDay(s.asof), rs = sessionOf(Date.parse(s.asof), data && data.calendar);
  // a reading made after its session's close prices the next session's expirations: that session's plan, in preview
  // until the open freezes it (13 Dec 2026: Sunday's readings were titled "Plan for Fri, Dec 11, in review")
  // (before today's open, today's session is that next one: "Today's plan", as before)
  const nx0 = !old && rs && rs.close && Date.parse(s.asof) > Date.parse(rs.close)
    ? ((data.calendar.sessions || []).find(x => x.date > rs.date) || null) : null;
  const nx = nx0 && nx0.date !== etDay(now) ? nx0 : null;
  // the plan's own session: an earlier one, today's after its close (a review), the last one on a day without a session
  const review = !old && !nx && (phase === "after the close" || phase === "no cash session today");
  // where the price is: now, or for a plan that is over, where it was
  const q = old || review ? {price: pxRef(w), calc: true} : pxNow(w), ref = q.price;
  // where price sits, and what each side of it means
  const C1 = lv.C1, P1 = lv.P1, F = lv.flip ?? lv.ZG;
  const here = planHere(ref, C1, P1, F);
  const [hiE, loE] = planEdges(C1, P1, F);
  // the outer zones start at their edge (C1 or the flip): the "next" level is the first ranked one beyond it, or beyond the price once
  // price is past the edge (26 Dec 2026: "next call level C2" with the price above C2)
  const M = w.result.mapped || s, nx1 = (code, edge, px = edge) => { const x = edge == null ? null : nextRanked(M, code, code === "C" ? Math.max(edge, px ?? edge) : Math.min(edge, px ?? edge)); return x ? `${p(x[1])} (${x[0]})` : ""; };
  const nC = nx1("C", hiE, ref), nP = nx1("P", loE, ref), nP1 = nx1("P", P1);
  // the zones use the first expiry's flip; the Regime row counts every expiry, so the zones name their own scope
  const fl = lv.flip != null ? "the flip" : "zero gamma", g0 = lv.flip != null ? zoneGamma(flipName(Date.now(), X.nearest)) : "";
  const [hi, lo] = planEdges(C1, P1, F), top = hi === C1 ? `C1 ${p(C1)}` : `${fl} ${p(F)}`, bot = lo === P1 ? `P1 ${p(P1)}` : `${fl} ${p(F)}`;
  const rows = [
    C1 != null && [`Above ${top}`, outerZone(`positive ${g0}gamma`, "C1", C1, hi, F) + (nC ? `; next call level ${nC}` : ""), here === "above"],
    C1 != null && F != null && C1 > F && [`Between ${fl} ${p(F)} and C1 ${p(C1)}`, `positive ${g0}gamma: modeled hedging leans against moves`, here === "upper"],
    P1 != null && F != null && P1 < F && [`Between P1 ${p(P1)} and ${fl} ${p(F)}`, `negative ${g0}gamma: modeled hedging follows moves` + (nP1 ? `; next below P1 ${nP1}` : ""), here === "lower"],
    P1 != null && [`Below ${bot}`, outerZone(`negative ${g0}gamma`, "P1", P1, lo, F) + (nP ? `; next put level ${nP}` : ""), here === "below"],
  ].filter(Boolean);
  const day = old || (nx ? dayName(nx.date) : phase === "no cash session today" && rs ? dayName(rs.date) : now.toLocaleDateString("en-US", {...ET, weekday: "short", month: "short", day: "numeric"}));
  const title = old ? `Plan from ${old}` : nx ? `Plan for ${day}, preview` : phase === "no cash session today" ? `Plan for ${day}, in review` : review ? "Today's plan, in review" : "Today's plan";
  const evDay = nx ? nx.date : etDay(now);
  const usd = old ? [] : ((news && news.events) || []).filter(e => e.country === "USD" && (e.impact === "High" || e.impact === "Medium")
    && etDay(new Date(e.time)) === evDay && Date.parse(e.time) > Date.now() - 3600e3);
  const earn = planEarnings(k);
  const R = {POSITIVE: ["Positive gamma", "var(--pos)"], NEGATIVE: ["Negative gamma", "var(--neg)"]}[lv.regime] || ["No clear regime", "var(--ink3)"];
  $("planCard").innerHTML = `<div class="head"><h2>${esc(title)}</h2><span class="sub">${old ? `<b class="c-warn">an earlier session</b>` : nx ? "from the latest reading, until the open freezes it" : esc(phase)}${esc(refAt(s.asof))}</span></div>
    <div class="plan-kv"><span>Regime</span><b style="color:${R[1]}">${R[0]}</b><span>Price${pxFrom(w, q)}</span><b class="m">${pxTxt(w, q)}</b>
      <span>${em.anchor_label ? "Day ±1σ from " + esc(em.anchor_label) : "Day range ±1σ"}</span><b class="m">${d && a ? p(a - d) + " – " + p(a + d) + (bandNote(em) ? " · " + bandNote(em) : "") : "-"}</b><span>Ab1, total gamma${expName(X.nearest) ? ", " + esc(expName(X.nearest)) : ""}</span><b class="m">${lv.Ab1 != null ? p(lv.Ab1) : s.backup ? "not in the backup" : "-"}</b></div>
    <div class="plan-sc">${rows.map(([when, what, here]) => `<div class="${here ? "here" : ""}"><b>${esc(when)}</b><span>${esc(what)}</span>${here ? `<em>price ${old || review ? "was" : "is"} here</em>` : ""}</div>`).join("")}</div>
    ${usd.length ? `<div class="plan-ev"><span class="eyebrow">Data ${nx ? esc(day) : "today"} (ET)</span>${usd.map(e => `<span class="${e.impact === "High" ? "hi" : ""}">${esc(new Date(e.time).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit"}))} ${esc(e.title)}</span>`).join("")}</div>` : !old && noCal() ? `<div class="plan-ev"><span class="eyebrow">Data ${nx ? esc(day) : "today"} (ET)</span><span>calendar unavailable</span></div>` : ""}
    ${earn.length ? `<div class="plan-ev"><span class="eyebrow">Earnings ahead</span>${earn.map(r => `<span>${esc(r.symbol)} ${esc(earnTxt(r.earnings))}: ±${num(r.earn_move.pct, 1)}% ≈ ±${num(Math.abs(r["earn_pts_" + k]), 0)} ${esc(market)} pts</span>`).join("")}</div>` : ""}
    ${P1 != null && P1 > ref ? `<div class="expl">${old || review ? `P1 ${p(P1)} was above the price: the first expiry's main negative-gamma strike was above it.` : `P1 ${p(P1)} is above the price: the first expiry's main negative-gamma strike is now above it.`}</div>` : ""}${C1 != null && C1 < ref ? `<div class="expl">${old || review ? `C1 ${p(C1)} was below the price: the first expiry's main positive-gamma strike was below it.` : `C1 ${p(C1)} is below the price: the first expiry's main positive-gamma strike is now below it.`}</div>` : ""}
    ${nearLevels(w, q)}
    <div class="expl">Zones: first expiry. Regime: every expiry.<span class="note"> The zones use the same C / P / Ab as the indicator. A plan, not a prediction.</span></div>`;
  // the change feed
  const nm = {C1: "C1", C2: "C2", P1: "P1", P2: "P2", Ab1: "Ab1", flip: "0DTE flip", ZG: "Zero gamma", CW: "Call wall", PW: "Put wall", regime: "Regime"};
  const ch = S.changes || [], list = chgFold(ch), un = S.unconfirmed || [], nosplit = list.filter(c => c.what !== "regime" && !c.why && c.via == null).length;      // counted as they stand in the list, like the Cockpit's timeline
  const at = x => (noCash() ? wdTime : tmET)(Date.parse(x)), nmOf = c => c.what === "flip" ? flipName(Date.parse(c.t)) : nm[c.what] || c.what;
  const since = sinceTxt(S) || " since the session start", nLv = list.filter(c => c.what !== "regime").length;
  $("chgFeed").innerHTML = (S.open ? `<div class="chg-open"><span class="eyebrow">9:30 AM plan</span>${["C1", "P1", "Ab1", "flip"].filter(x => S.open[x] != null).map(x => `<span>${nm[x]} <b class="m">${p(S.open[x])}</b></span>`).join("")}</div>` : "")
    + un.map(c => `<div class="chg-row dim"><span class="m t">${esc(at(c.t))}</span><b>${esc(nmOf(c))}</b><span class="m">${chgPair(c)}</span><span></span><span class="chg-why m">${chgOnce(c)}</span></div>`).join("")
    + (ch.length ? list.map(c => { const reg = c.what === "regime", dv = reg ? 0 : c.to - c.frm;
        return `<div class="chg-row"><span class="m t">${esc(at(c.t))}</span><b>${esc(nmOf(c))}</b>
          <span class="m">${chgPair(c)}${chgTimes(c)}</span>
          ${reg ? "" : `<span class="m ${dv > 0 ? "good" : "bad"}">${signed(dv, 0)}</span>`}${whyText(c) || c.via != null ? `<span class="chg-why m">${esc(whyText(c) || `In two steps, through ${num(c.via, 0)}: a split covers one step only.`)}</span>` : ""}</div>`; }).join("")
      + (nosplit ? `<div class="chg-why-na">${nosplit} of ${nLv} level change${nLv === 1 ? "" : "s"} ${nosplit === 1 ? "has" : "have"} no split: the pass before ${nosplit === 1 ? "it" : "them"} is not in this run of the app (the first pass after a start${STATIC ? "; this public site runs each pass on its own" : ""}), or the level had no value in it.</div>` : "")
      : un.length ? "" : `<div class="expl">No level has moved and held for two readings${esc(since)}.${shutTxt() ? " " + esc(shutTxt()) : ""}</div>`)
    + chgSteps(S, nm);
  $("chgSub").textContent = list.length ? `${list.length} change${list.length === 1 ? "" : "s"}${since}` : "";
  $("chgSub").title = ch.length > list.length ? `${ch.length} counted one by one: a level that goes back and forth between two prices is one line here` : "";
}

// the changes left out of the list: the ETF ratio alone put the same contracts at the next index strike (session.ratio_step)
function chgSteps(S, nm){
  const n = Object.entries(S && S.ratio_steps || {}).sort((a, b) => b[1] - a[1]), tot = n.reduce((a, x) => a + x[1], 0), etf = market === "NQ" ? "QQQ" : "SPY";
  return tot ? `<div class="chg-why-na">Left out: ${tot} one-strike step${tot === 1 ? "" : "s"} (${n.map(([k, x]) => `${esc(nm[k] || k)} ${x}`).join(", ")}).<span class="note"> The ${etf} ratio alone put the same contracts at the next index strike; positions, price and vol did not move the level.</span></div>` : "";
}

// why a level moved (gexsys/why.py): one change split into open interest, price, the ETF conversion, contracts in or out,
// and IV and time,
// largest first; a strike level's own gamma at its new strike and at the one it left, a crossing's points
const WHY_PART = {oi: "open interest", price: "price", etf: "ETF conversion", chain: "contracts in or out", iv_time: "IV and time"};
const WHY_MEASURE = {net: "net gamma", abs: "total gamma", call: "call gamma", put: "put gamma"};
function whyText(c){
  const w = c && c.why;
  if(!w) return null;
  if(w.unavailable) return "Split unavailable: " + w.unavailable + ".";
  if(w.kind === "expiry") return `The options of ${dayName(w.was)} expired: the first expiry is now ${dayName(w.now)}.`;
  const crossed = whyCross(c), at = (w.over || w).px;             // a held level's split runs over the minutes it waited (gexsys/why.py)
  const px = Array.isArray(at) && at.length === 2 ? at[1] - at[0] : null, amt = x => money(x).replace(/^\+/, "");
  const parts = (e, pts) => {
    const shown = ["oi", "price", "etf", "chain", "iv_time"].filter(k => e[k] != null && Math.abs(e[k]) >= (pts ? 0.05 : 5e5))
      .sort((a, b) => Math.abs(e[b]) - Math.abs(e[a]))
      .map(k => `${k === "price" && px != null ? `price (${signed(px, 0) || "0"} pts)` : WHY_PART[k]} ${pts ? signed(e[k], 1) + " pts" : money(e[k])}`);
    return shown.length ? shown.join(", ") : "every part below rounding";
  };
  // zero up to the float noise of repricing the same contracts (a dollar, a millionth of a point)
  const oi = w.kind === "crossing" ? Math.abs(w.oi) < 1e-6 : w.new && w.old && Math.abs(w.new.oi) < 1 && Math.abs(w.old.oi) < 1;
  const tail = oi ? "; open interest unchanged." : ".";
  if(w.kind === "crossing") return parts(w, true) + tail;
  if(!w.new || !w.old) return null;
  // C, P and Ab levels rank a strike with the ones beside it (gexsys/extras.py): the new one can hold less than the old (ES Ab1, 26 Dec 2026)
  const own = e => /^P/.test(c.what) ? -e.after : e.after, less = /^(C|P|Ab)\d/.test(c.what) && own(w.new) < own(w.old) ? ` ${c.what} counts the strikes beside it too${w.over ? ", and the minutes before" : ""}: alone, ${num(c.to, 0)} holds less.` : "";
  return (crossed ? `The ${c.what === "CW" ? "call wall belongs at or above" : "put wall belongs at or below"} the price, and ${crossed}${w.through ? ` at ${tmET(Date.parse(w.through))} ET` : ""}. ` : "") + (w.over ? `Since ${tmET(Date.parse(w.over.from))} ET: ` : "") + `${num(c.to, 0)} ${WHY_MEASURE[w.measure] || "gamma"} ${amt(w.new.before)} → ${amt(w.new.after)}: ${parts(w.new)}. `
    + `${num(c.frm, 0)} ${amt(w.old.before)} → ${amt(w.old.after)}: ${parts(w.old)}${tail}${less}`;
}
// a call wall belongs above the price, a put wall below it: one that price stays past gives way to the next strike, and comes
// back with the price, whatever the gamma did (ES call wall, 24 Dec 2026, 12:16 and 12:34 PM ET). In words, or ""
function whyCross(c){
  const w = c.why || {}, [a, b] = (w.over || w).px || [], s = {CW: 1, PW: -1}[c.what];
  if(!s || a == null || b == null) return "";
  if(w.through || (b - c.frm) * s > 0) return `price went ${s > 0 ? "above" : "below"} ${num(c.frm, 0)}`;
  return (a - c.to) * s > 0 && (b - c.to) * s <= 0 ? `price came back ${s > 0 ? "below" : "above"} ${num(c.to, 0)}` : "";
}
// the same in a few words: what put the new strike ahead of the old one, as shares of all that pushed that way (part by part, what
// the new one gained less what the old one did; for a crossing, its own parts). The two biggest, from a fifth of it
function whyShort(c){
  const w = c.why, K = ["oi", "price", "etf", "chain", "iv_time"];
  if(c.what === "regime") return "";
  if(!w) return c.via != null ? `in two steps, through ${num(c.via, 0)}` : "";
  if(w.kind === "expiry") return `${dayName(w.was)}'s options expired`;
  if(w.unavailable) return /first expiry changed/.test(w.unavailable) ? "the first expiry ended" : "reason unavailable";      // as saved before 25 Dec 2026
  if(whyCross(c)) return whyCross(c);
  const v = w.kind === "crossing" ? w : w.new && w.old ? Object.fromEntries(K.map(k => [k, (w.new[k] || 0) - (w.old[k] || 0)])) : null;
  if(!v) return "reason unavailable";
  // put gamma is negative: a put strike gains when its number falls. A strike that did not gain on the old one took its place by
  // rank (the level before it moved, or the strikes beside it, which a ranked level counts too)
  const sum = K.reduce((a, k) => a + (v[k] || 0), 0), way = w.kind === "crossing" ? Math.sign(sum) : w.measure === "put" || /^P/.test(c.what) ? -1 : 1;
  if(sum * way < 0) return "its rank, not its own gamma";
  const push = K.map(k => [k, Math.max(0, (v[k] || 0) * way)]), all = push.reduce((a, x) => a + x[1], 0);
  if(!(all > 0)) return "reason unavailable";
  return push.map(([k, x]) => [k, x / all]).filter(x => x[1] >= 0.2).sort((a, b) => b[1] - a[1]).slice(0, 2)
    .map(([k, x]) => (k === "chain" && w.exp0 ? `${dayName(w.exp0[0])}'s options expired` : WHY_PART[k]) + (x < 0.95 ? ` ${num(x * 100, 0)}%` : "")).join(", ");
}
