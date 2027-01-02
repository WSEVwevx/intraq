// The Alpha Ledger: the live record, the edge tests, and past levels ready to paste.
// ---------- 9:30 AM New York levels (Alpha Ledger, Past levels): one session at a time, picked by date, ready to paste
let pastes = null, pasteWeeks = [], pasteNames = {}, pdDay = null;
const dayLabel = (d, year) => new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {weekday: "short", month: "short", day: "numeric", ...(year ? {year: "numeric"} : {}), timeZone: "UTC"});
const openAt = min => { const t = 9 * 60 + 30 + min, h = Math.floor(t / 60); return `${h % 12 || 12}:${String(t % 60).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };      // minutes after the 9:30 open
const pasteOf = (d, m) => (pastes || []).find(p => p.session === d && p.market === m);
const byMonth = (keys, label) => { const out = []; let at = null;
  keys.forEach(k => { const mo = new Date(k + "T12:00:00Z").toLocaleDateString("en-US", {month: "long", year: "numeric", timeZone: "UTC"});
    if(mo !== at){ out.push((at ? "</optgroup>" : "") + `<optgroup label="${mo}">`); at = mo; }
    out.push(`<option value="${esc(k)}">${esc(label(k))}</option>`); });
  return out.join("") + (at ? "</optgroup>" : ""); };
async function loadPastes(){
  try { const j = await okJson(await fetchFresh(API.pastes)); pastes = j.pastes || []; pasteWeeks = j.weeks || []; pasteNames = j.names || {}; }
  catch(e){ if(!pastes){ $("pdBody").innerHTML = `<div class="expl">${esc(offline(e))}</div>`; return; } }
  renderPastes(); renderWeeks();
}
function renderPastes(){
  const days = [...new Set(pastes.map(p => p.session))].sort().reverse(), sel = $("pdDate");
  const none = pdDay && !days.includes(pdDay) ? `No paste was saved for ${dayLabel(pdDay)}: this is the newest. ` : "";      // a strip day before 2 Nov
  $("pastesSub").textContent = days.length ? `${none}${days.length} sessions since ${sdayY(days.at(-1))}` : "";
  if(!days.length){ $("pdBody").innerHTML = `<div class="expl">The first one is saved at the next 9:30 AM open.</div>`; return; }
  if(!days.includes(pdDay)) pdDay = days[0];                       // the newest session until one is picked
  sel.innerHTML = byMonth(days, d => dayLabel(d, d.slice(0, 4) !== days[0].slice(0, 4)));
  sel.value = pdDay;
  const at = days.indexOf(pdDay), go = i => { pdDay = days[i]; renderPastes(); };
  sel.onchange = () => { pdDay = sel.value; renderPastes(); };
  $("pdOlder").disabled = at === days.length - 1; $("pdNewer").disabled = at === 0;
  $("pdOlder").onclick = () => go(at + 1); $("pdNewer").onclick = () => go(at - 1);
  const both = ["NQ", "ES"].map(m => pasteOf(pdDay, m)).filter(Boolean), copy = (ps, what) => copyText(ps.map(p => p.paste).join("|"),
    `Copied the ${what} levels from the ${dayLabel(pdDay)} 9:30 AM open. Paste them into Levels payload.`);
  $("pdCopy").textContent = `Copy ${both.map(p => p.market).join(" + ")}`;
  $("pdCopy").onclick = () => copy(both, both.map(p => p.market).join(" + "));       // one paste for both charts
  $("pdBody").innerHTML = both.map(pasteDay).join("");
  $("pdBody").querySelectorAll("button[data-m]").forEach(b => b.onclick = () => copy([pasteOf(pdDay, b.dataset.m)], b.dataset.m));
}
// one market's day: its levels as a price ladder with the 9:30 open between them, and what price did at each
function pasteDay(p){
  const rows = new Map();                            // levels at one strike share a row
  p.levels.forEach(l => { const r = rows.get(l.index); r ? r.names.push(l.name) : rows.set(l.index, {...l, names: [l.name]}); });
  const list = [...rows.values()];
  if(p.open) list.push({open: true, index: p.open_index, price: p.open});
  list.sort((a, b) => b.index - a.index);
  const did = {bounce: ["good", "bounced"], break: ["warn", "broke"], stall: ["", "stalled"]};
  const touch = t => { if(!t) return "-"; if(t.at === "open") return "at the open"; if(t.at == null) return `<span class="dim">not reached</span>`;
    const [cls, word] = did[(t.out || {})["15"]] || ["dim", "too late to judge"]; return `${openAt(t.at)} <span class="${cls}">${word}</span>`; };
  const tone = n => n[0] === "C" ? "c-pos" : n[0] === "P" ? "c-neg" : "";
  return `<div class="pd-mkt"><div class="pd-top"><b>${esc(p.market)}</b><span class="trk-tag ml-0">${esc(pasteNames[p.source] || p.source)}</span>${p.rebuilt ? `<span class="trk-tag ml-0" title="Frozen after the open, from data saved before it">rebuilt</span>` : ""}<span class="spacer"></span><button class="btn ghost sm" type="button" data-m="${esc(p.market)}">Copy ${esc(p.market)}</button></div>
    <div class="sub">${esc([p.regime && regWord(p.regime), p.em_close == null ? "not graded yet" : `closed ${p.em_close ? "inside" : "outside"} the band, ${signed(p.move_em, 2)}σ`].filter(Boolean).join(" · "))}</div>
    <table class="trk-table pd-table"><tr><th>Level</th><th>Futures</th><th>Index</th><th title="When price first traded to the level, and where it was 15 minutes later">First touch, 15 min later</th></tr>${list.map(l => l.open
      ? `<tr class="pd-open"><td>9:30 open</td><td class="m">${num(l.price, 2)}</td><td class="m">${num(l.index, 2)}</td><td></td></tr>`
      : `<tr><td>${l.names.map(n => `<b class="${tone(n)}">${esc(n)}</b>`).join(" · ")}</td><td class="m">${l.price == null ? "-" : num(l.price, 2)}</td><td class="m">${num(l.index, 2)}</td><td>${touch(l.touch)}</td></tr>`).join("")}</table>
    ${[!p.open && (p.ratio ? "First touches appear" : "Futures prices and touches appear") + " once the session's minute bars are saved, after its close.",
      p.ratio_of === "first prints" && "Futures prices are at the ratio of that day's first trades, the rule before 28 Dec 2026: some days tens of NQ points off the Cockpit's plan."]
      .filter(Boolean).map(x => `<div class="expl">${x}</div>`).join("")}</div>`;
}
let wkSel = null;
function renderWeeks(){
  const wks = [...new Set(pasteWeeks.map(w => w.week))], sel = $("wkPick");       // newest first
  const get = m => pasteWeeks.find(w => w.week === wkSel && w.market === m);
  $("weeksSub").textContent = wks.length ? `${wks.length} week${wks.length === 1 ? "" : "s"}` : "";
  $("wkBar").hidden = !wks.length; $("wkNone").hidden = !!wks.length;
  if(!wks.length) return;
  if(!wks.includes(wkSel)) wkSel = wks[0];
  sel.innerHTML = byMonth(wks, wk => { const n = Math.max(...pasteWeeks.filter(w => w.week === wk).map(w => w.days)); return `Week of ${sday(wk)} · ${n} day${n === 1 ? "" : "s"}`; });
  sel.value = wkSel;
  sel.onchange = () => { wkSel = sel.value; renderWeeks(); };
  [["wkNQ", ["NQ"]], ["wkES", ["ES"]], ["wkBoth", ["NQ", "ES"]]].forEach(([id, ms]) => { const ps = ms.map(get);
    $(id).disabled = ps.some(p => !p);
    $(id).onclick = () => copyText(ps.map(p => p.paste).join("|"), `Copied the ${ms.join(" + ")} levels of the week of ${sday(wkSel)}. Paste them into Levels payload, then scroll through the week.`); });
}
function showPastes(day){ if(typeof day === "string") pdDay = day; setPage("backtest", "past"); }


// ---------- Track record: live sessions graded against what happened, plus the historical backtest
let trk = null, trkM = (EMBED && EMBED.m) || store.get("gex.trkm", "ALL"), btM = (EMBED && EMBED.m) || store.get("gex.btm", "ES");
async function loadTrack(){
  try { trk = await trkGet(); }
  catch(e){ trk = trk && trk.stats ? {...trk, offline: offline(e)} : {error: offline(e)}; }
  renderTrack();
}
setInterval(() => {                      // left open all day: today's plan, then its grade, appear by themselves
  if(document.hidden) return;
  if(page === "track") loadTrack();
  if(page === "backtest"){ loadPastes(); loadStudies(); }
}, 5 * 60000);
// every session in one line per market: the close against the band, and which option chain made the plan
function renderStrip(rows){
  const ms = trkM === "ALL" ? ["NQ", "ES"] : [trkM], days = [...new Set(rows.map(s => s.session))].sort().slice(-STRIP_DAYS);
  if(!days.length){ $("alStrip").innerHTML = ""; return; }
  const at = (d, m) => rows.find(s => s.session === d && s.market === m), nm = id => (trk.names || {})[id] || id;
  const cell = (d, m) => { const s = at(d, m), o = s && s.outcome;
    const cls = !s || !s.plan ? "gap" : !o ? "wait" : (o.em_close ? "in" : "out") + (s.rebuilt ? " rb" : "");
    const say = !s || !s.plan ? `no plan: ${nowName(s && s.why) || "none saved"}` : !o ? pendWord(d) : `closed ${o.em_close ? "inside" : "outside"} the band, ${signed(o.move_em, 2)}σ`;
    return `<button type="button" tabindex="-1" class="al-c ${cls}" data-d="${d}" title="${esc(`${dayName(d)} · ${m}${s && s.source ? ` · ${nm(s.source)}${s.rebuilt ? ", rebuilt" : ""}` : ""} · ${say}`)}" aria-label="${esc(`${dayName(d)} ${m}: ${say}`)}"></button>`; };
  const runs = [];                       // the sources under the days, one block per unbroken run
  days.forEach(d => { const id = (at(d, ms[0]) || {}).source || "", r = runs.at(-1); r && r.id === id ? r.n++ : runs.push({id, n: 1}); });
  $("alStrip").style.setProperty("--n", days.length);
  $("alStrip").innerHTML = ms.map(m => `<span class="al-m">${m}</span>${days.map(d => cell(d, m)).join("")}`).join("")
    + `<span></span>${runs.map(r => `<span class="al-src${r.id ? "" : " none"}" style="grid-column:span ${r.n}" title="${esc(r.id ? nm(r.id) : "no plan")}">${r.id && r.n * 100 / days.length > 9 ? esc(nm(r.id).split(" ")[0]) : ""}</span>`).join("")}`;
  $("alStrip").querySelectorAll("button").forEach(b => b.onclick = () => showPastes(b.dataset.d));
  $("alKey").innerHTML = `<span><i class="al-c in"></i>closed inside the band</span><span><i class="al-c out"></i>outside</span><span><i class="al-c in rb"></i>rebuilt, counted apart</span><span><i class="al-c gap"></i>no plan</span><span class="spacer"></span><span>${sday(days[0])} – ${sday(days.at(-1))} · click a day for its levels</span>`;
}
const STRIP_DAYS = 90;
// where the plans come from: each option chain's share of the ledger, and its own whole record beside it
function renderTrackSources(){
  const S = (trk && trk.sources) || [];
  const c = (st, unit) => !st || !st.n ? `<td class="m dim">-</td>` : `<td class="m"><b>${pct(st.rate)}</b> <span class="dim">${st.k}/${st.n}${unit || ""}</span></td>`;
  $("trkSrcSub").textContent = "one plan per session: live before rebuilt, then the fullest chain";
  $("trkSrc").innerHTML = `<table class="trk-table"><tr><th>Option chain</th><th>In the ledger</th><th>All it graded live</th><th>Close in band</th><th title="At the close, if touched">Walls held</th><th>Bias right</th><th>Sessions</th></tr>${S.map(s => {
    const L = s.ledger[trkM] || {live: 0, rebuilt: 0}, o = s.own[trkM] || {};
    return `<tr><td>${esc(s.name)}${s.stopped ? `<div class="dim">stopped: ${esc(s.stopped)}</div>` : ""}${s.credit ? `<div class="dim">${esc(s.credit)}</div>` : ""}</td>
      <td class="m">${s.joined ? `${L.live} live${L.rebuilt ? ` + ${L.rebuilt} rebuilt` : ""}` : `<span class="dim">comparison only</span>`}</td><td class="m">${o.sessions || 0}</td>${c(o.em_close)}${c(o.walls_held)}${c(o.bias)}
      <td>${s.from ? `${sday(s.from)} – ${sday(s.through)}` : "-"}</td></tr>`; }).join("")}</table>`;
  const P = trk.paired || {};
  $("trkSrcNote").textContent = !P.n ? "" : P.status === "tested"
    ? `Tradier vs the OCC estimate, ${P.n} pairs on ${P.days} days (${P.definition} ${P.hash}): ` + Object.entries(P.measures || {}).map(([k, m]) => `${({em_calibration: "expected-move fit", walls_held: "walls held", bias_right: "bias"})[k] || k}: ${m.verdict === "no difference found" ? "can't tell yet" : m.verdict}${m.ci ? ` (${sgn(100 * m.diff, 0)} points, 95% range ${sgn(100 * m.ci[0], 0)} to ${sgn(100 * m.ci[1], 0)})` : ""}`).join("; ") + "."
    : `Tradier vs the OCC estimate: ${P.n} paired session${P.n === 1 ? "" : "s"} of the ${P.min_pairs} needed.`;
}
async function loadArchive(){
  let A;
  try { A = await okJson(await fetchFresh(API.archive)); } catch(e){ A = {unavailable: offline(e)}; }
  renderArchive(A);
}
function renderArchive(A){
  const day = d => d ? new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"}) : "-";
  if(A.unavailable){ $("arcSub").textContent = "unavailable"; $("arcKpis").innerHTML = `<div class="expl">${esc(A.unavailable)}</div>`; return; }
  const thru = Object.values(A.markets).map(m => m.through).filter(Boolean).sort().at(-1);
  $("arcSub").textContent = `data through ${day(thru)}${A.via ? ` · ${A.via}` : ""} · checked ${new Date(A.checked).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit"})} ET`;
  $("arcKpis").innerHTML = Object.entries(A.markets).map(([m, v]) => kpi(esc(m), `${+v.sessions} session${v.sessions === 1 ? "" : "s"}`, v.from ? `${day(v.from)} to ${day(v.through)}${v.estimates ? ` · ${+v.estimates} OCC estimate, ${v.sessions - v.estimates} full chain` : ""}` : `starts ${day(A.first_day)}`)).join("")
    + (A.missing.length ? kpi("Missing", `${A.missing.length} day${A.missing.length === 1 ? "" : "s"}`, esc(A.missing.slice(-3).map(day).join(", ")), "var(--neg)") : "")
    + (A.error ? kpi("Last write", "failed", esc(A.error.slice(0, 80)), "var(--neg)") : "");
}
// ---------- VIX vs S&P 500, five years: the HOSTED SITE ONLY (data/vix-spx.json, gexpro/vixspx.py; owner, 8 Dec 2026)
$("vxCard").hidden = !STATIC;
let vix = null, vxMode = store.get("gex.vxmode") || "price";
async function loadVix(){
  try { vix = await okJson(await fetchFresh(API.vixspx)); } catch(e){ vix = {unavailable: offline(e)}; }
  renderVix();
}
function renderVix(){
  if(!vix) return;
  if(vix.unavailable){ $("vxSub").textContent = "unavailable"; $("vxKpis").innerHTML = `<div class="expl">${esc(vix.unavailable)}</div>`;
    $("vxChart").innerHTML = ""; $("vxNote").textContent = ""; return; }
  const S = vix.stats, n = vix.n, N = x => x.toLocaleString("en-US");
  const tone = S.vix_last >= 30 ? "var(--neg)" : S.vix_last >= 20 ? "var(--high-fg)" : "var(--pos)";
  const mood = S.vix_last >= 30 ? "stress" : S.vix_last >= 20 ? "elevated" : "calm";
  $("vxSub").textContent = `${sdayY(vix.window.start)} to ${sdayY(vix.window.end)} · n = ${N(n)} days · built ${new Date(vix.built).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"})} ET`;
  const gauge = `<svg class="vx-gauge" viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true"><rect y="2" width="100" height="2" fill="url(#vxGrad)"/><rect x="${Math.min(Math.max(S.vix_pct, 0), 99)}" width="1" height="6" class="vx-mark"/>`
    + `<defs><linearGradient id="vxGrad"><stop offset="0" stop-color="var(--pos)"/><stop offset=".5" stop-color="var(--high-fg)"/><stop offset="1" stop-color="var(--neg)"/></linearGradient></defs></svg>`;
  $("vxKpis").innerHTML = kpi("VIX now", `${num(S.vix_last)} <span class="vx-mood vx-${mood}">${mood}</span>`, `${num(S.vix_pct, 0)}th percentile of 5 years · ${sday(S.vix_last_date)}${gauge}`, tone)
    + kpi("5-year range", `${num(S.vix_min, 1)} – ${num(S.vix_max, 1)}`, `low ${sdayY(S.vix_min_date)} · high ${sdayY(S.vix_max_date)}`)
    + kpi("Median VIX", num(S.vix_median), `typical close · n = ${N(n)}`)
    + kpi("Moves together", S.corr == null ? "-" : sgn(S.corr, 2), `daily S&amp;P % vs VIX pts · n = ${N(S.corr_n)}`, S.corr < 0 ? "var(--neg)" : null);
  $("vxMode").innerHTML = [["price", "Price"], ["index", "Indexed"]].map(([k, t]) => `<button role="tab" aria-selected="${vxMode === k}" data-k="${k}">${t}</button>`).join("");
  [...$("vxMode").children].forEach(b => b.onclick = () => { vxMode = b.dataset.k; store.set("gex.vxmode", vxMode); renderVix(); });
  drawVix();
  const d = vix.dropped;
  $("vxNote").innerHTML = `<span class="vx-key"><i class="vx-ks"></i>S&amp;P 500 · left axis${vxMode === "index" ? ", first day = 100" : ""}</span>`
    + `<span class="vx-key"><i class="vx-kv"></i>VIX · right axis</span><span class="vx-key"><i class="vx-band"></i>VIX above 30</span><br>`
    + `S&amp;P 500 ${sgn(S.spx_change_pct, 1)}% over the window, on the ${N(n)} days both series have`
    + `${d.vix_only + d.spx_only ? ` (${d.vix_only} VIX-only and ${d.spx_only} S&amp;P-only days left out)` : ""}. `
    + `Sources: ${esc(vix.sources.vix)}, to ${sday(vix.asof.vix)}; ${esc(vix.sources.spx)}, to ${sday(vix.asof.spx)}. Historical, not a signal; not investment advice.`;
}
function drawVix(){
  const svg = $("vxChart"), rows = vix.series, W = Math.max($("vxWrap").clientWidth, 280), H = 340, pl = 54, pr = 40, pt = 14, pb = 26;
  if(!rows || rows.length < 2){ svg.innerHTML = ""; return; }
  const s0 = rows[0][1], sv = r => vxMode === "index" ? r[1] / s0 * 100 : r[1];
  const ext = a => { const lo = Math.min(...a), hi = Math.max(...a), pad = (hi - lo) * 0.06 || 1; return [lo - pad, hi + pad]; };
  const [sLo, sHi] = ext(rows.map(sv)), vLo = 0, vHi = Math.max(...rows.map(r => r[2])) * 1.08;
  const x = i => pl + i / (rows.length - 1) * (W - pl - pr), ys = v => pt + (sHi - v) / (sHi - sLo) * (H - pt - pb), yv = v => pt + (vHi - v) / (vHi - vLo) * (H - pt - pb);
  const line = (f, k) => rows.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${f(k(r)).toFixed(1)}`).join("");
  const ticks = (lo, hi) => [0, 1, 2, 3, 4].map(j => lo + (hi - lo) * (j + 0.5) / 5);
  const years = rows.map((r, i) => [r[0].slice(0, 4), i]).filter(([y], i, a) => i && y !== a[i - 1][0]);
  const bands = []; let b0 = null;                                    // stretches when the VIX closed above 30
  rows.forEach((r, i) => { if(r[2] > 30 && b0 == null) b0 = i; if((r[2] <= 30 || i === rows.length - 1) && b0 != null){ bands.push([b0, i]); b0 = null; } });
  const sPath = line(ys, sv);
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("width", W); svg.setAttribute("height", H);
  svg.innerHTML = `<defs><linearGradient id="vxFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--pos)" stop-opacity=".28"/><stop offset="1" stop-color="var(--pos)" stop-opacity="0"/></linearGradient></defs>`
    + bands.map(([a, z]) => `<rect x="${x(a)}" y="${pt}" width="${Math.max(x(z) - x(a), 2)}" height="${H - pt - pb}" class="vx-zone"/>`).join("")
    + ticks(sLo, sHi).map(v => `<line x1="${pl}" x2="${W - pr}" y1="${ys(v)}" y2="${ys(v)}" class="vx-grid"/><text x="${pl - 8}" y="${ys(v) + 4}" text-anchor="end" class="vx-ax">${num(v, 0)}</text>`).join("")
    + [10, 20, 30, 40, 50, 60, 70, 80].filter(v => v < vHi).map(v => `<text x="${W - pr + 8}" y="${yv(v) + 4}" class="vx-ax vx-v">${v}</text>`).join("")
    + `<line x1="${pl}" x2="${W - pr}" y1="${yv(30)}" y2="${yv(30)}" class="vx-30"/>`
    + years.map(([y, i]) => `<text x="${x(i)}" y="${H - 8}" text-anchor="middle" class="vx-ax">${y}</text><line x1="${x(i)}" x2="${x(i)}" y1="${H - pb}" y2="${H - pb + 4}" class="vx-grid"/>`).join("")
    + `<path d="${sPath}L${x(rows.length - 1)},${H - pb}L${pl},${H - pb}Z" fill="url(#vxFill)"/>`
    + `<path d="${sPath}" fill="none" stroke="var(--pos)" stroke-width="1.6" stroke-linejoin="round"/>`
    + `<path d="${line(yv, r => r[2])}" fill="none" stroke="var(--neg)" stroke-width="1.1" stroke-linejoin="round" opacity=".9"/>`
    + `<circle cx="${x(rows.length - 1)}" cy="${yv(rows.at(-1)[2])}" r="3.5" fill="var(--neg)" class="vx-now"/>`
    + `<g id="vxHover" visibility="hidden"><line id="vxHair" y1="${pt}" y2="${H - pb}" class="vx-hair"/><circle id="vxDs" r="3.5" fill="var(--pos)"/><circle id="vxDv" r="3.5" fill="var(--neg)"/>`
    + `<rect id="vxBox" rx="6" height="54" width="150" class="vx-box"/><text id="vxT1" class="vx-tip vx-tip-h"></text><text id="vxT2" class="vx-tip"></text><text id="vxT3" class="vx-tip"></text></g>`;
  const g = $("vxHover"), at = (id, k, v) => $(id).setAttribute(k, v);
  svg.onmousemove = e => {
    const bb = svg.getBoundingClientRect(), i = Math.round(Math.min(Math.max((e.clientX - bb.left - pl) / (W - pl - pr), 0), 1) * (rows.length - 1)), r = rows[i];
    const cx = x(i), bx = cx > W / 2 ? cx - 160 : cx + 10;
    at("vxHair", "x1", cx); at("vxHair", "x2", cx); at("vxDs", "cx", cx); at("vxDs", "cy", ys(sv(r))); at("vxDv", "cx", cx); at("vxDv", "cy", yv(r[2]));
    at("vxBox", "x", bx); at("vxBox", "y", pt + 4);
    [["vxT1", sdayY(r[0])], ["vxT2", `S&P 500  ${num(r[1])}`], ["vxT3", `VIX  ${num(r[2])}`]].forEach(([id, t], k) => { at(id, "x", bx + 10); at(id, "y", pt + 21 + k * 15); $(id).textContent = t; });
    g.setAttribute("visibility", "visible");
  };
  svg.onmouseleave = () => g.setAttribute("visibility", "hidden");
}
addEventListener("resize", () => { if(vix && !vix.unavailable && page === "backtest") drawVix(); });
// ---------- Backtesting studies (phases 3-6): data/studies.json, recomputed only when their inputs change
let studies = null, stM = (EMBED && EMBED.m) || store.get("gex.stm") || "NQ",
    stSlot = store.get("gex.stslot") || "09:30";
let stAgain = null, stDays = {};              // stDays: each market's counts of its walls (/api/level-days, on this PC only)
// a session's move in points, from where its σ counts too: the last cash close, for plans before 28 Dec 2026 their own price
const lgMove = s => s.plan && s.outcome && s.outcome.close != null ? Math.round(100 * (s.outcome.close - bandMid(s.plan))) / 100 : null;
async function loadStudies(){
  try { studies = await okJson(await fetchFresh(API.studies)); }
  catch(e){ studies = {unavailable: offline(e)}; }
  // the counts are one line of the page: it waits 1.5 s for them, no longer, and is drawn again when they come later
  const days = API.days && Promise.all(Object.keys(studies.markets || {}).map(m => fetchFresh(`${API.days}?market=${m}&only=counts`).then(okJson).then(d => [m, d.counts], () => [m, null]))).then(got => { stDays = Object.fromEntries(got); });
  if(days && await Promise.race([days, new Promise(r => setTimeout(r, 1500, "late"))]) === "late") days.then(() => { if(page === "backtest") renderStudies(); });
  renderStudies();
  clearTimeout(stAgain);                       // the saved result came at once; the check for a newer one is still running
  if(studies.checking) stAgain = setTimeout(() => { if(page === "backtest") loadStudies(); }, 4000);
}
const SPLIT_NAME = {regime: "Gamma regime", zg_distance: "Distance from zero gamma", vol_tercile: "VIX / VXN third", event_day: "Event day",
                    weekday: "Weekday", opex_week: "Opex week", zero_dte_tercile: "0DTE share third"};
// the study ranks C1 to P3 and AG over every expiry, often other strikes than the first expiry's C1 to P3 on Levels (29 Dec 2026)
const studyLv = t => t === "Ab1" ? "AG" : /^[CP]\d$/.test(t) ? `${t}, all expiries` : t;
const studyLvs = s => String(s == null ? "" : s).replace(/\b(Ab1|[CP]\d)\b/g, studyLv);      // the same inside a sentence of the study
// Why two pages count one wall apart: from Alpha Ledger's touches, graded at the close, to another page's, part by part and in words, so that
// the sum can be added up. C: gexpro/level_days.py counts. to: "day" (Quant and Director, held of touched) or "hour" (Edge tests, first
// touches). A wall that both count the same has no sentence.
const WALL_PARTS = {near: "that came within 5% of the expected move, not to the wall",
  on_level: "held by a close exactly on the wall", past_plan: "already past when the plan was made", jumped: "that price had jumped over before the open", at_open: "at the opening price",
  same_price: "at or right beside another level", no_prior_close: "without a close the day before", not_in_minutes: "not reached in the futures' 1-minute prices", not_in_study: "on days this test does not have",
  only_minutes: "seen only in the futures' 1-minute prices", rebuilt: "on rebuilt days", other_plan: "on another plan of the same day"};
function wallSum(C, to, walls = ["CW", "PW"]){
  const day = C && (C.before === etDay(new Date()) ? "today" : sday(C.before)), of = x => x.k == null ? x.n : x.n ? `${x.k} of ${x.n}` : x.k;
  return walls.map(w => {
    const W = ((C || {}).walls || {})[w], end = W && W[to]; if(!end) return "";
    const parts = Object.entries(W["close_to_" + to]).map(([p, v]) => [p, typeof v === "number" ? {n: v} : v]).filter(([, v]) => v.n || v.k);
    if(!parts.length) return "";
    if(parts.length === 1 && parts[0][0] === "shown") return `${w} on Alpha Ledger: ${of(W.close)}, it already counts ${day}.`;      // from the grade to the next plan
    return (to === "day" ? `${w} held ${of(end)} here: Alpha Ledger's ${of(W.close)}` : `${w}, ${end.n} here: Alpha Ledger's ${W.close.n} live touch${W.close.n === 1 ? "" : "es"}`)
      + parts.map(([p, {k, n}]) => `, ${(n || k) < 0 ? "less" : "plus"} ${of({k: k == null ? k : Math.abs(k), n: Math.abs(n)})} ${p === "shown" ? (day === "today" ? day : `on ${day}`) : WALL_PARTS[p]}`).join("") + ".";
  }).filter(Boolean).join(" ");
}
const STUDY_NAME = {level_reaction: "Levels vs random", splits: "When it works", rules: "Rule tester",
  regime_range: "Regime and the day's range", regime_half_hour: "Regime and the next half hour", first_expiry_levels: "First-expiry levels vs plain strikes",
  level_overshoot: "How far past a level price runs", heavy_lines: "Price at the heavy lines"};
function renderStudies(){
  const X = studies;
  if(!X) return;
  if(X.unavailable){
    ["stSub", "stNeedSub", "stLvlSub", "stSplitSub", "stRuleSub"].forEach(id => $(id).textContent = "unavailable");
    ["stKpis", "stNeed", "stLvl", "stSplit", "stRule"].forEach(id => $(id).innerHTML = "");
    $("stNote").textContent = X.unavailable; return;
  }
  const ms = Object.keys(X.markets);
  if(!ms.includes(stM)) stM = ms[0];
  $("stMarket").innerHTML = ms.map(m => `<button role="tab" aria-selected="${stM === m}" data-m="${m}">${m}</button>`).join("");
  [...$("stMarket").children].forEach(b => b.onclick = () => { stM = b.dataset.m; store.set("gex.stm", stM); renderStudies(); });
  const M = X.markets[stM], C = M.counts, St = X.studies, edge = M.verdict.edge.length;
  const at = new Date(X.computed_at).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  $("stSub").innerHTML = `<span class="trk-tag ${edge ? "" : "warn"} ml-0">${edge ? "evidence found" : "no proven edge yet"}</span> ${M.sessions} sessions, ${sday(M.data_from)} – ${sday(M.data_through)} · computed ${at} ET`;
  $("stKpis").innerHTML =
    kpi("Sessions", num(M.sessions, 0), `${sday(M.data_from)} to ${sday(M.data_through)} · ${Object.entries((X.series || {}).sources || {}).map(([k, n]) => `${esc((X.series.names[k] || k).split(" ")[0])} ${num(n / ms.length, 0)}`).join(", ")}`)
    + kpi("Level types with 20+ touches", `${C.level_types_20} of ${C.level_types}`, "below 20 touches no rate is shown")
    + kpi("Splits tested", `${C.splits_tested} of ${C.splits_registered}`, `${St.splits.survivors.filter(x => x.endsWith(":" + stM)).length} survive · ${St.splits.registered} registered for both markets`)
    + kpi("Rule trades out of sample", `${C.oos_trades} of ${C.oos_needed}`, "hypothetical · walk-forward");
  $("stNote").innerHTML = (X.error ? `<b>The last update failed</b> (${esc(X.error)}); these are the results computed ${at} ET. ` : "")
    + (edge ? `Evidence, after each study's correction for the number of tests: ${esc(studyLvs(M.verdict.edge.join("; ")))}.`
            : "Each study below says how many more sessions it needs.")
    + " Past data, not advice.";
  // sample needed
  // a stopped series gets "paused since" its newest graded session, never a date it cannot reach (gexpro/studies.py)
  const paused = M.needs.find(n => n.paused_since);
  if(!paused){ delete HELP.studies_paused; if(exKey === "studies_paused") closeExplain(); }
  else HELP.studies_paused = {title: "Why paused", tldr: `The ${esc(paused.series || "track record")} has graded no session after ${sdayY(paused.paused_since)}, so this study gets no new data.`,
    body: `<p><b>Why it stopped:</b> ${esc(paused.paused_reason || "no reason was recorded")}.</p><p>A study shows the date it reaches its sample only while its record keeps growing. More than 5 sessions have closed since the newest graded one, so the row says paused instead of a date that cannot come true. Its results through ${sdayY(paused.paused_since)} stay as they are.</p>`};
  $("stNeedSub").textContent = M.needs.length && M.needs.every(n => n.paused_since) ? `paused: nothing graded since ${sdayY(paused.paused_since)}` : "at today's rate · best case";
  const reachedBy = n => n.reached ? "reached"
    : n.paused_since ? `paused since <span class="st-paused">${sdayY(n.paused_since)} <button class="ex" data-help="studies_paused" title="Explain: Why paused" aria-label="Explain Why paused">?</button></span>`
    : n.need == null ? "unknown" : "~" + sdayY(n.est_date);
  $("stNeed").innerHTML = `<table class="trk-table rx-table"><tr><th>Study</th><th>Have</th><th>Need</th><th>Reached by</th></tr>${M.needs.map(n =>
    `<tr><td>${STUDY_NAME[n.study]}<div class="dim">${esc(studyLvs(n.basis))}</div></td><td class="m">${n.have}</td><td class="m">${n.need ?? "-"}</td><td class="m">${reachedBy(n)}</td></tr>`).join("")}</table>`;
  [...$("stNeed").querySelectorAll("button.ex")].forEach(b => b.onclick = e => { e.stopPropagation(); exKey === "studies_paused" ? closeExplain() : openExplain("studies_paused"); });
  // levels vs random
  const LV = St.level_reaction, sh = Object.keys((M.level_reaction[0] || {}).shifted || {});
  const lvRow = (r, shifted) => {
      const lv = studyLv(r.type);
      if(r.small) return `<tr class="dim"><td>${lv}</td><td class="m">${r.touches}</td><td class="m" colspan="3">n&lt;20</td></tr>`;
      if(r.unavailable) return `<tr><td>${lv}</td><td class="m">${r.touches}</td><td class="m">${pct(r.reject)}</td><td class="m" colspan="2">unavailable: ${esc(r.unavailable)}</td></tr>`;
      const out = r.interval[0] > 0 || r.interval[1] < 0;
      return `<tr><td>${lv}</td><td class="m">${r.touches}</td><td class="m">${pct(r.reject)}</td><td class="m">${pct(r.baseline)}</td><td class="m"><b class="${out ? (r.difference > 0 ? "good" : "bad") : ""}">${sgn(r.difference)}</b>${ciBar(r.difference, r.interval, 0, -.5, .5)}<div class="dim">${ivTxt(r.interval)} · ${esc(r.interval_method)} · p ${num(r.p_value, 3)}${shifted ? `<br>shifted ${sh.map(k => `${k}: ${sgn(r.shifted[k])}`).join(", ")}` : ""}</div></td></tr>`;
    };
  const lvHead = `<table class="trk-table rx-table"><tr><th>Level</th><th>Touches</th><th>Turned back</th><th>Random</th><th>Difference, 95%</th></tr>`;
  // Start at: the same study from a later half-hour's levels (Tradier series only: the levels ledger is on this PC)
  const SL = X.slots, SLs = (SL && SL.slots) || [], slotEl = $("stSlot");
  if(stSlot !== "09:30" && !SLs.some(s => s.slot === stSlot)) stSlot = "09:30";
  slotEl.hidden = !SLs.length;
  if(SLs.length){
    slotEl.innerHTML = ["09:30", ...SLs.map(s => s.slot)].map(t => `<button role="tab" aria-selected="${t === stSlot}" data-slot="${t}" title="Start the test at ${hm12(t)} ET">${hm12(t).replace(/ [AP]M$/, "")}</button>`).join("");
    slotEl.querySelectorAll("button").forEach(b => b.onclick = () => { stSlot = b.dataset.slot; store.set("gex.stslot", stSlot); renderStudies(); });
  }
  const S0 = stSlot === "09:30" ? null : SLs.find(s => s.slot === stSlot);
  if(S0){
    const rows = S0.table.filter(r => r.market === stM).map(r => Object.assign({type: r.type}, r.all)), V = (SL.verdict || {})[stM] || {};
    const B = (S0.by_market || {})[stM] || {sessions: 0, rebuilt: 0, roll_week: 0}, n = B.sessions, set = rows.reduce((a, r) => a + ((r.categories || {}).reached_before || 0), 0);
    const left = {};                                // "2026-12-07_NQ: why" -> {why: [Dec 7, ...]}
    S0.skipped.filter(x => x.includes("_" + stM + ":")).forEach(x => { const [d, ...w] = x.split(": "); (left[w.join(": ")] ||= []).push(sday(d.split("_")[0])); });
    $("stLvlSub").textContent = `from ${hm12(stSlot)} ET · ${n} session${n === 1 ? "" : "s"} · slots v${SL.version} ${sha8(SL.definition_sha256)}`;
    $("stLvl").innerHTML = (rows.length ? lvHead + rows.map(r => lvRow(r, false)).join("") + `</table>` : `<div class="dim">No session has a ${hm12(stSlot)} row in the levels ledger yet.</div>`)
      + `<div class="expl">The same test from the ${hm12(stSlot)} calculation: its levels, mapped with that day's 9:30 ratio; distance and side from the price just before ${hm12(stSlot)}; bars from then to the close. `
      + `A level already traded earlier that day is set aside (${set} here). ${esc(studyLvs(polish(V.text || "no proven edge yet"))).replace(/^./, c => c.toUpperCase())}${V.tested ? `, after Benjamini-Hochberg across ${V.tested} tested half-hours × levels` : ""}. `
      + `${B.rebuilt ? `${B.rebuilt} of ${n} rows were rebuilt by the ledger backfill. ` : ""}Roll-week sessions: ${B.roll_week}.${Object.entries(left).map(([w, ds]) => ` Left out, ${esc(w.replace(/^no (\d\d:\d\d) slot/, (_, t) => `no ${hm12(t)} reading`))}: ${ds.join(", ")}.`).join("")}</div>`;
  } else {
  $("stLvlSub").textContent = `${SLs.length ? "from 9:30 AM ET · " : ""}${M.sessions} sessions through ${sday(M.data_through)} · v${LV.version} ${sha8(LV.sha256)}`;
  const P = X.pooled, pts = v => `${v > 0 ? "+" : v < 0 ? "−" : ""}${num(Math.abs(100 * v), 0)}`;
  // the test named before its first session (pooled_v1.json): new sessions only, run once
  const clean = c => !c ? "" : !c.result ? ` The clean test uses only sessions from ${sday(c.from)} on and runs once, at ${c.need} touches: ${c.touches} so far.`
    : ` Clean test, ${c.result.touches} touches on ${c.result.days} days from ${sday(c.from)}: ${pts(c.result.difference)} percentage points, 95% range ${pts(c.result.interval[0])} to ${pts(c.result.interval[1])}, <b>${c.result.interval[0] > 0 ? "passed" : "no edge found"}</b>.`;
  const all = !P || !P.touches ? "" : `<div class="lv-all"><div class="big">${pts(P.difference)}<span>percentage points against random levels</span></div>${ciBar(P.difference, P.interval, 0, -.3, .3)}</div><p class="expl">All levels together, NQ and ES: turned price back at <b>${pct(P.reject)}</b> of ${P.touches} touches on ${P.days} days; random levels ${pct(P.random)}. Difference ${pts(P.difference)} percentage points, 95% range ${pts(P.interval[0])} to ${pts(P.interval[1])}: <b>${P.interval[0] > 0 ? "better than random" : P.interval[1] < 0 ? "worse than random" : "no proven edge yet"}</b>.${clean(P.clean)}</p>`;
  // the walls' touches here against Alpha Ledger's: only while both answers are of one run of the tests
  const sum = ["CW", "PW"].filter(w => { const W = ((stDays[stM] || {}).walls || {})[w], r = M.level_reaction.find(x => x.type === w); return W && W.hour && r && W.hour.n === r.touches; })
    .map(w => esc(wallSum(stDays[stM], "hour", [w]))).filter(Boolean).join("<br>");
  $("stLvl").innerHTML = `${all}${lvHead}${M.level_reaction.map(r => lvRow(r, true)).join("")}</table>${sum ? `<div class="expl">${sum}</div>` : ""}<div class="expl note">Turned back: price turns 4 tolerances back before a 1-minute close beyond the level. Random: the same rule at ${LV.baseline_per_type.toLocaleString("en-US")} random levels per type, the same distance from the open. Intervals from 10,000 whole-session resamples, seed ${X.seed}.</div><div class="expl">Roll-week sessions: ${M.roll_week_sessions}.</div>`;
  }
  // splits
  const SP = St.splits;
  $("stSplitSub").textContent = `${C.splits_tested} of ${C.splits_registered} tested through ${sday(M.data_through)} · v${SP.version} ${sha8(SP.sha256)}`;
  $("stSplit").innerHTML = `<table class="trk-table rx-table"><tr><th>Split</th><th>Sessions per group</th><th>Result</th></tr>${M.splits.map(t => {
      const gs = Object.entries(t.groups).map(([g, v]) => `${esc(g.toLowerCase().replace(/_/g, " "))} ${v.sessions}${v.difference != null && v.interval ? ` (${sgn(v.difference)}, ${ivTxt(v.interval)})` : ""}`).join(" · ");
      const un = Object.values(t.unavailable || {}).reduce((a, b) => a + b, 0);
      const why = un ? `<div class="dim">${un} left out: ${Object.entries(t.unavailable).map(([k, n]) => `${n} ${esc(k.replace(/^regime INDETERMINATE$/, "no clear regime"))}`).join(" · ")}</div>` : "";
      const res = t.status === "tested" ? `<span class="trk-tag ${t.survives ? "good" : ""} ml-0">${esc(t.verdict)}</span><div class="dim">p ${num(t.p_value, 3)}</div>` : `<span class="dim">${t.status === "unavailable" ? "unavailable: over 10% of shuffles left a group with no touch" : esc(t.status)}</span>`;
      return `<tr><td>${SPLIT_NAME[t.split] || esc(t.split)}</td><td>${gs}${why}</td><td>${res}</td></tr>`;
    }).join("")}</table><div class="expl note">Tested only when every group has 20 sessions; ${SP.permutations.toLocaleString("en-US")} permutations of whole sessions; Benjamini-Hochberg at q = ${num(SP.q, 2)} across every test run.</div>`;
  // rule tester
  const RU = St.rules, r = M.rules || {};
  $("stRuleSub").textContent = `fade first touch · v${RU.version} ${sha8(RU.sha256)} · hypothetical`;
  const foot = `<div class="expl">Hypothetical trades only: no orders are ever placed. Tries to date: ${RU.tries} grid points. 1-minute bars: ${RU.data_from ? `${sday(RU.data_from)} to ${sday(RU.data_through)}` : "none yet"}${RU.backfilled_from ? ` (${sday(RU.backfilled_from)} to ${sday(RU.backfilled_through)} downloaded later)` : ""}.<span class="note"> Fade the first touch of a 9:30 AM level: entry at the next 1-minute bar's open + 1 tick, stop and target exits filled 1 tick worse (the stop first inside one bar), time exit, flat by the close, fees $${num(RU.fees_round_turn_usd, 2)} per round turn. Settings are picked on earlier sessions only (${RU.min_train_sessions} first) and scored on the next one. Bars downloaded later come from Yahoo's 30-day history.</span></div>`;
  if(r.status !== "tested"){
    $("stRule").innerHTML = `<div class="trk-kpis st-one"><div class="kpi"><div class="eyebrow">Out-of-sample trades</div><div class="big sm">${r.oos_trades ?? 0} of ${RU.min_oos_trades}</div><div class="s"><span class="trk-tag warn ml-0">not enough data</span> ${r.sessions ?? 0} session${r.sessions === 1 ? "" : "s"} with 1-minute bars; nothing is scored before ${RU.min_oos_trades} out-of-sample trades</div></div></div>` + foot;
    return;
  }
  const e = r.per_trade, ps = r.per_session, nr = r.without_roll_weeks || {}, usd = x => x == null || !isFinite(x) ? "-" : (Math.round(x) < 0 ? "-$" : "$") + num(Math.abs(x), 0);
  $("stRule").innerHTML = `<div class="trk-kpis">`
    + kpi("Expectancy per trade", `${sgn(e.r.mean, 2)} R`, `${ivTxt(e.r.interval, 2)} · ${sgn(e.pts.mean, 1)} pts · ${usd(e.usd.mean)} · p ${num(e.r.p_value, 3)}, ${num(r.p_adjusted, 3)} adjusted for ${r.tries} tries`)
    + kpi("Per session", usd(ps.usd.mean), `${ivTxt(ps.usd.interval, 0)} · ${r.oos_sessions} sessions`)
    + kpi("Win rate", pct(r.win_rate), `avg win ${usd((r.avg_win || {}).usd)} · avg loss ${usd((r.avg_loss || {}).usd)}`)
    + kpi("Max drawdown", usd(r.max_drawdown_usd), `longest losing streak ${r.longest_losing_streak} · in-sample ${sgn(r.in_sample_r, 2)} R vs ${sgn(r.out_of_sample_r, 2)} R out of sample`)
    + `</div>${equitySvg(r.equity)}<div class="expl">${r.oos_trades} hypothetical trades in ${r.oos_sessions} out-of-sample sessions. Without roll weeks: ${nr.status === "tested" ? sgn(nr.per_trade.r.mean, 2) + " R" : "not enough data"}. Levels shifted ${Object.entries(r.shifted || {}).map(([k, v]) => `${k}: ${v.r_per_trade == null ? "not enough data" : sgn(v.r_per_trade, 2) + " R"}`).join(", ")}.</div>` + foot;
}
function equitySvg(q){
  if(!q || !q.curve.length) return "";
  const n = q.curve.length, all = [...q.lo, ...q.hi, ...q.curve, 0], lo = Math.min(...all), hi = Math.max(...all), H = 120, W = 600;
  const x = i => n === 1 ? W / 2 : 4 + i * (W - 8) / (n - 1), y = v => 6 + (hi - v) * (H - 12) / ((hi - lo) || 1);
  const band = q.hi.map((v, i) => `${x(i)},${y(v)}`).concat(q.lo.map((v, i) => `${x(i)},${y(v)}`).reverse()).join(" ");
  return `<svg class="st-eq" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Cumulative hypothetical dollars by out-of-sample session, with a 95% bootstrap band"><polygon points="${band}" fill="var(--line2)"/><line x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}" stroke="var(--line3)" stroke-dasharray="3 3"/><polyline points="${q.curve.map((v, i) => `${x(i)},${y(v)}`).join(" ")}" fill="none" stroke="var(--ink)" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>`;
}
const pct = r => r == null ? "-" : num(100 * r, 0) + "%";
const ciTxt = s => s && s.ci ? `${num(100 * s.ci[0], 0)}-${num(100 * s.ci[1], 0)}%` : "-";
// a rate (or a difference) with its 95% range on a scale, and the tall tick it has to beat. The range holds the tick: nothing proven either way
const ciBar = (v, ci, ref, lo = 0, hi = 1) => {
  if(v == null || !ci) return "";
  const x = q => +(100 * Math.min(1, Math.max(0, (q - lo) / (hi - lo)))).toFixed(1), a = x(ci[0]), b = x(ci[1]);
  return `<svg class="cib${ref == null ? "" : ci[0] > ref ? " good" : ci[1] < ref ? " bad" : ""}" viewBox="0 0 100 14" preserveAspectRatio="none" aria-hidden="true"><path class="t" d="M0 7H100"/><rect x="${a}" y="4" width="${+(b - a).toFixed(1)}" height="6"/>${ref == null ? "" : `<path class="r" d="M${x(ref)} 0V14"/>`}<path class="v" d="M${x(v)} 3V11"/></svg>`;
};
const kpi = (label, value, sub, col) => `<div class="kpi"><div class="eyebrow">${label}</div><div class="big sm"${col ? ` style="color:${col}"` : ""}>${value}</div><div class="s">${sub}</div></div>`;
const MKT_NAME = {SPX: "S&P 500", NDX: "Nasdaq-100"};
function trkFilters(){
  const ms = ["ALL", ...Object.keys((trk && trk.stats) || {}).filter(k => k !== "ALL")];
  if(!ms.includes(trkM)) trkM = "ALL";
  $("trkMarket").innerHTML = ms.map(m => `<button role="tab" aria-selected="${trkM === m}" data-m="${m}">${m === "ALL" ? "All" : m}</button>`).join("");
  [...$("trkMarket").children].forEach(b => b.onclick = () => { trkM = b.dataset.m; store.set("gex.trkm", trkM); renderTrack(); });
  const bs = Object.keys(((trk && trk.backtest) || {}).markets || {});
  if(bs.length && !bs.includes(btM)) btM = bs[0];
  $("btMarket").innerHTML = bs.map(m => `<button role="tab" aria-selected="${btM === m}" data-m="${m}">${m} · ${esc(MKT_NAME[trk.backtest.markets[m].underlying] || m)}</button>`).join("");
  [...$("btMarket").children].forEach(b => b.onclick = () => { btM = b.dataset.m; store.set("gex.btm", btM); renderTrack(); });
}
let trkSpan = "";
function renderTrack(){
  if(!trk) return;
  $("trackView").classList.toggle("nodata", !trk.stats);          // no record: the reason once, not nine empty cards
  if(trk.error && !trk.stats){ $("trkKpis").innerHTML = `<div class="expl">${esc(trk.error)}</div>`; return; }
  trkFilters();
  const S = trk.stats[trkM] || trk.stats.ALL || {sessions: 0};
  const n = S.sessions || 0;
  // the newest graded session, so a record that stopped growing says where it stops (sweep, 7 Dec 2026)
  const lastGraded = trk.sessions ? trk.sessions.filter(s => s.status === "graded" && (trkM === "ALL" || s.market === trkM)).map(s => s.session).sort().pop() : null;
  const emc = S.em_close || {}, wh = S.walls_held || {}, bi = S.bias || {};
  // every card's numbers name the sessions they come from (site sweep, 13 Dec 2026: the range was only in the top card)
  // (from the first live one: the rebuilt sessions before it are counted apart, 23 Dec 2026)
  const firstLive = (trk.sessions || []).filter(s => s.status === "graded" && !s.rebuilt && (trkM === "ALL" || s.market === trkM)).map(s => s.session).sort()[0] || trk.started;
  trkSpan = firstLive && lastGraded ? ` · ${sday(firstLive)} – ${sday(lastGraded)}` : "";
  $("trkKpis").innerHTML =
    kpi("Sessions graded live", num(n, 0), firstLive ? `${esc(sday(firstLive))}${lastGraded ? ` – ${esc(sday(lastGraded))}` : ""} · ${S.early ? `<span class="trk-tag warn">early: ${n} of ${trk.rules.min_sample}</span>` : `<span class="trk-tag good">sample ok</span>`}` : "starts with the next session")
    + kpi("Close inside expected move", pct(emc.rate), emc.n ? `${ciBar(emc.rate, emc.ci, emc.expected)}${emc.k} of ${emc.n} · a fair band holds 68%` : "no graded sessions yet")
    + kpi("Walls held at the close", pct(wh.rate), wh.n ? `${ciBar(wh.rate, wh.ci, wh.baseline && wh.baseline.rate)}${wh.k} of ${wh.n} touches${wh.baseline ? ` · plain levels ${pct(wh.baseline.rate)}` : ""}` : "no wall touched yet")
    + kpi("Bias direction right", pct(bi.rate), bi.n ? `${ciBar(bi.rate, bi.ci, bi.baseline)}${bi.k} of ${bi.n} calls · baseline ${pct(bi.baseline)}` : "no directional calls graded yet");
  const R = (trk.stats_rebuilt || {})[trkM] || {}, re = R.em_close || {}, pend = trk.sessions.filter(s => s.status === "pending" && (trkM === "ALL" || s.market === trkM));
  $("trkAsof").textContent = `newest grade ${lastGraded ? dayName(lastGraded) : "none yet"} · checked ${new Date(trk.now).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit"})} ET`;
  if(trk.offline) $("trkAsof").insertAdjacentHTML("beforeend", " · " + oldCopy(trk.offline));
  $("trkNote").innerHTML = [S.early ? `Early days: ${n} graded session${n === 1 ? "" : "s"}; the numbers need about ${trk.rules.min_sample} before they mean much, and 100+ to be convincing.` : "",
    pend.length ? `${pend.length} plan${pend.length === 1 ? "" : "s"} ${pend.some(s => pendWord(s.session) === "waiting for the close") ? "waiting for the close" : "to be graded, about an hour after the close"}.` : "",
    R.sessions ? `Rebuilt, counted apart: ${R.sessions} session${R.sessions === 1 ? "" : "s"}, close inside the expected move ${pct(re.rate)} (${re.k} of ${re.n}).` : "",
    trk.proof_url ? `Every public plan and grade, as it was committed: <a href="${esc(trk.proof_url)}" target="_blank" rel="noopener">the history</a>.` : ""].filter(Boolean).join(" ");
  // scorecard
  // a test with no sessions yet says so, not "-" (site sweep, 14 Dec 2026)
  const row = (name, st, meaning, ref) => !st ? "" : !st.n ? `<tr><td>${name}</td><td class="m dim">no sessions yet</td><td class="m">0</td><td class="m"></td><td class="trk-mean">${meaning}</td></tr>`
    : `<tr><td>${name}</td><td class="m"><b>${pct(st.rate)}</b></td><td class="m">${st.k}/${st.n}</td><td class="m"><span class="cibw">${ciBar(st.rate, st.ci, ref)}<span>${ciTxt(st)}</span></span></td><td class="trk-mean">${meaning}</td></tr>`;
  const rmx = x => x.mean == null ? `<span class="dim">none yet</span>` : `<b>${num(x.mean, 2)}×</b>`;
  const rp = (S.range_em || {}).positive || {}, rn = (S.range_em || {}).negative || {};
  // a verdict needs a few sessions on each side; one day proves nothing either way
  const regimeVerdict = rp.n >= 5 && rn.n >= 5 ? `<span class="trk-tag">not tested yet: averages only</span>`
    : rp.n && rn.n ? `<span class="trk-tag">too few sessions to judge</span>` : "";
  // plain verdicts: the band against its 68% target (by the 95% range), the bias against always picking the commoner direction
  const bandVerdict = !emc.ci ? "" : emc.ci[0] > emc.expected ? `<span class="trk-tag warn">band looks too wide</span>` : emc.ci[1] < emc.expected ? `<span class="trk-tag warn">band looks too narrow</span>` : `<span class="trk-tag good">in line with 68%</span>`;
  const vsPlain = (w, b) => !b || !w.ci ? "" : w.n < trk.rules.min_sample ? `<span class="trk-tag">too few touches to judge</span>`
    : w.ci[1] < b.rate ? `<span class="trk-tag bad">worse than plain levels</span>` : w.ci[0] > b.rate ? `<span class="trk-tag good">beats plain levels</span>`
    : w.rate > b.rate ? `<span class="trk-tag">above plain levels, not proven</span>` : `<span class="trk-tag">no edge so far</span>`;
  const wb = wh.baseline, wallVerdict = vsPlain(wh, wb), ws = S.walls_slip, sb = ws && ws.baseline, slipVerdict = vsPlain(ws || {}, sb);
  const biasVerdict = bi.rate == null || bi.baseline == null ? "" : !bi.ci || bi.ci[0] <= bi.baseline ? (bi.rate > bi.baseline ? `<span class="trk-tag">above baseline, not proven</span>` : `<span class="trk-tag bad">no edge so far</span>`) : `<span class="trk-tag good">beats baseline</span>`;
  $("trkScoreSub").textContent = n ? `${n} session${n === 1 ? "" : "s"}${trkSpan} · ${trkM === "ALL" ? "NQ and ES together" : trkM}` : "";
  $("trkScore").innerHTML = n ? `<table class="trk-table"><tr><th>Test</th><th>Result</th><th>Count</th><th>95% range</th><th>Verdict</th></tr>
    ${row("Close inside the expected move", S.em_close, `${bandVerdict}<span class="note"> A fair 1σ band holds about 68%. Far above = band too wide; far below = too narrow.</span>`, emc.expected)}
    ${row("Whole session inside the band", S.em_range, `<span class="note">Both the high and the low stayed inside the band.</span>`)}
    ${row("Broke above the band", S.em_up_break, `<span class="note">The high went past the upper edge.</span>`)}
    ${row("Broke below the band", S.em_down_break, `<span class="note">The low went past the lower edge.</span>`)}
    <tr><td>Range: positive vs negative gamma</td><td class="m">${rmx(rp)} vs ${rmx(rn)}</td><td class="m">${rp.n || 0} / ${rn.n || 0}</td><td class="m"></td>
      <td class="trk-mean">${regimeVerdict}<span class="note"> Session range in expected moves. The model says negative gamma runs wider.</span></td></tr>
    ${row("Call wall held at the close, if touched", S.call_wall.held, `Reached on ${S.call_wall.touched.k} of ${S.call_wall.touched.n} sessions with a wall above.`)}
    ${row("Put wall held at the close, if touched", S.put_wall.held, `Reached on ${S.put_wall.touched.k} of ${S.put_wall.touched.n} sessions with a wall below.`)}
    ${row("Walls held at the close vs plain levels", wh, !wb && wh.n ? "plain levels unavailable" : wb ? `${wallVerdict} plain levels at the same distances held ${pct(wb.rate)} (${wb.days.toLocaleString("en-US")} sessions)` : "Needs a touched wall to compare.", wb && wb.rate)}
    ${row("Walls held to within 5% of the expected move", ws, !sb && ws && ws.n ? "plain levels unavailable" : sb ? `${slipVerdict} plain levels ${pct(sb.rate)}. A strict test: any price level rarely passes<span class="note">. Held = at its worst, price went no more than 5% of the expected move past the wall, all session. The row above asks only where the session closed (${esc(trk.slip_rule.name)} ${sha8(trk.slip_rule.sha256)})</span>` : "Needs a touched wall to compare.", sb && sb.rate)}
    ${row("Traded through zero gamma", S.zg_crossed, `<span class="note">It lay between the session's low and high. A gap over it at the open is not counted.</span>`)}
    ${row("Bias direction right", S.bias, `${biasVerdict} always picking the more common direction: ${pct(bi.baseline)}.<span class="note"> Neutral days are not graded.</span>`, bi.baseline)}
    ${row("Base case beat \"no change\"", S.target_beat, `<span class="note">The close was nearer the base-case target than to the price the plan was made at.</span>`)}
    ${row("Closed nearer the most-gamma strike", S.magnet, `positive gamma only<span class="note">: the close ended nearer the absolute gamma strike than the open</span>`)}
  </table>` : `<div class="expl">Nothing graded yet. The first plan is graded after its session closes.</div>`;
  // every session
  const ss = (trk.sessions || []).filter(s => trkM === "ALL" || s.market === trkM);
  const live = ss.filter(s => !s.rebuilt);          // rebuilt plans are counted apart everywhere but the strip and this list
  renderStrip(ss); renderTrackMoves(live); renderTrackSplit(live); renderReactions(); renderTrackSources();
  $("trkCsv").onclick = () => trackCsv(ss);
  $("trkLogSub").textContent = `${ss.length} session${ss.length === 1 ? "" : "s"} · newest first · ${{NQ: "NDX", ES: "SPX"}[trkM] || "NDX and SPX"} prices`;      // the plan and its grade are the index's
  // the closing rule's word, then the furthest price went through the wall, in % of the expected move: up to 5% is the
  // slip the second rule allows (trackrecord/wall_slip.py)
  const wall = (w, x) => { if(!w) return `<span class="dim">-</span>`;
    const at = num(w.level, 2); if(!w.touched) return `<span class="dim" title="${at}">not reached</span>`;
    const past = x == null ? "" : `<br><span class="dim">${num(100 * x, x < 0.1 ? 1 : 0)}% past</span>`;
    return `<span title="${at}: ${w.held ? "closed on the plan's side" : "closed beyond it"}${x == null ? "" : `; at worst ${num(100 * x, 1)}% of the expected move through it`}"><span class="${w.held ? "good" : "bad"}">${w.held ? "held" : "broke"}</span>${past}</span>`; };
  const yes = (v, a = "yes", b = "no") => v == null ? `<span class="dim">-</span>` : v ? `<span class="good">${a}</span>` : `<span class="bad">${b}</span>`;
  const srcTd = s => `<td class="dim trk-ch" title="${esc(trk.names[s.source] || s.source)}">${esc((trk.names[s.source] || s.source).split(" ")[0])}</td>`;
  $("trkLog").innerHTML = ss.length ? `<table class="trk-table"><tr><th>Session</th><th>Mkt</th><th>Plan</th><th>Ref</th><th>±EM</th><th>Close</th><th>In band</th><th title="Held or broke at the close; then the furthest price went through it, in % of the expected move">Call wall, at close</th><th title="Held or broke at the close; then the furthest price went through it, in % of the expected move">Put wall, at close</th><th>Bias</th><th class="trk-ch">Chain</th><th></th></tr>${ss.map(s => {
    const p = s.plan, o = s.outcome, day = new Date(s.session + "T12:00:00Z").toLocaleDateString("en-US", {weekday: "short", month: "short", day: "numeric", timeZone: "UTC"});
    // the weekday folds away in a narrow window (900 px: the log was 689 px in 636, sweep L6); the date stays
    const dayTd = `<td title="${esc(day)}"><span class="trk-wd">${esc(day.split(", ")[0])}, </span>${esc(day.split(", ").slice(1).join(", "))}</td>`;
    if(!p) return `<tr>${dayTd}<td>${esc(s.market)}</td><td colspan="10" class="dim">${esc(nowName(s.why) || s.status)}</td></tr>`;
    const reg = p.regime ? regWord(p.regime) : "", regCol = regInk(p.regime);
    const tail = s.status === "pending" ? `<span class="trk-tag">${pendWord(s.session)}</span>` : s.status === "no_prices" ? `<span class="trk-tag bad">no price data</span>` : "";
    const rb = s.rebuilt ? `<span class="trk-tag" title="Frozen later from saved snapshots; the data is timestamped ${esc(new Date(p.asof).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}))} ET, before the open">rebuilt</span>` : "";
    const fix = s.correction ? `<span class="trk-tag" title="Graded first on the 3:59 PM minute bar (${esc(num(s.correction.recorded, 2))}), which misses the closing print. Shown here on the official close, ${esc(num(s.correction.official, 2))}. The original grade stays in the public record.">corrected</span>` : "";
    return `<tr>${dayTd}<td>${esc(s.market)}</td><td><span style="color:${regCol}">${esc(reg)}</span> · ${esc(p.bias || "-")}</td><td class="m">${num(p.ref, 2)}</td><td class="m">${num(p.em, 0)}</td>
      <td class="m">${o ? `${num(o.close, 2)} <span class="${o.move_em >= 0 ? "c-good" : "c-bad"}">${signed(o.move_em, 2)}σ</span>` : "-"}</td>
      <td>${o ? yes(o.em_close) : "-"}</td><td>${o ? wall(o.cw, (s.past_wall || {}).cw) : "-"}</td><td>${o ? wall(o.pw, (s.past_wall || {}).pw) : "-"}</td><td>${!o ? "-" : o.bias_hit == null && p.bias === "Neutral" ? `<span class="dim" title="A Neutral plan calls no direction, so it is not graded">not graded</span>` : yes(o.bias_hit, "right", "wrong")}</td>${srcTd(s)}<td>${tail}${rb}${fix}</td></tr>`;
  }).join("")}</table>` : `<div>${stateHtml("empty", "No sessions yet", "A session is added when its plan is frozen before the 9:30 AM ET open, and graded after the close.")}</div>`;
  renderBacktest();
}
// each graded session's move from the plan price against the ±1σ band; ALL pairs NQ and ES day by day
function renderTrackMoves(ss){
  const rows = ss.filter(s => s.outcome && s.outcome.move_em != null).slice().sort((a, b) => a.session.localeCompare(b.session) || a.market.localeCompare(b.market));
  const wrap = $("trkMoveWrap"), svg = $("trkMove"), tip = $("trkMoveTip");
  if(!rows.length){ $("trkMoveSub").textContent = ""; svg.innerHTML = ""; svg.setAttribute("height", 0); return; }
  const out = rows.filter(s => !s.outcome.em_close).length;
  $("trkMoveSub").textContent = `${out} of ${rows.length} closed outside the band (amber)${trkSpan}${trkM === "ALL" ? " · ES left, NQ right on each day" : ""}`;
  const W = Math.max(wrap.clientWidth, 280), H = 220, pl = 40, pr = 10, pt = 12, pb = 26;
  const edge = Math.max(2, Math.ceil(Math.max(...rows.map(s => Math.abs(s.outcome.move_em))))), days = [...new Set(rows.map(s => s.session))];
  const y = v => pt + (edge - v) / (2 * edge) * (H - pt - pb), bw = (W - pl - pr) / rows.length;
  let g = `<rect x="${pl}" y="${y(1)}" width="${W - pl - pr}" height="${y(-1) - y(1)}" fill="rgba(var(--fg-rgb),.05)"/>`;
  for(let v = -edge; v <= edge; v++) g += `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}" stroke="rgba(var(--fg-rgb),${v === 0 ? .25 : .05})"/><text x="${pl - 6}" y="${y(v) + 4}" text-anchor="end">${v === 0 ? "0" : signed(v, 0) + "σ"}</text>`;
  rows.forEach((s, i) => {
    const v = s.outcome.move_em, top = y(Math.max(v, 0)), h = Math.max(1, Math.abs(y(v) - y(0)));
    g += `<rect x="${pl + i * bw + bw * 0.2}" y="${top}" width="${Math.max(2, bw * 0.6)}" height="${h}" rx="1.5" fill="${s.outcome.em_close ? "var(--pos)" : "var(--warn)"}"/>`;
  });
  const every = Math.ceil(days.length / Math.max(2, Math.floor((W - pl - pr) / 60)));
  days.forEach((d, i) => { if(i % every) return;
    const first = rows.findIndex(s => s.session === d), n = rows.filter(s => s.session === d).length;
    g += `<text x="${pl + (first + n / 2) * bw}" y="${H - 8}" text-anchor="middle">${sday(d)}</text>`; });
  svg.setAttribute("width", W); svg.setAttribute("height", H); svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.innerHTML = g;
  svg.onmousemove = e => {
    const i = Math.max(0, Math.min(rows.length - 1, Math.floor((e.clientX - svg.getBoundingClientRect().left - pl) / bw))), s = rows[i], o = s.outcome;
    tip.innerHTML = `<b>${esc(dayName(s.session))} · ${esc(s.market)}</b><br>Move ${signed(lgMove(s), 0)} pts · ${signed(o.move_em, 2)}σ<br>${o.em_close ? "Closed inside the band" : "Closed outside the band"} · ${esc(regWord(s.plan.regime))}`;
    tipAt(tip, Math.min(pl + i * bw + 12, W - 230), 14);
  };
  svg.onmouseleave = () => { tip.classList.remove("on"); };
}
// the same results split by gamma regime and by the plan's confidence, counted from the sessions in view
// level reactions (trackrecord/reactions.py): first touch of each level vs random strikes at the same distance
let rxH = store.get("gex.rxh", "15");
function renderReactions(){
  const R = trk && trk.reactions;
  $("trkRxH").innerHTML = ["5", "15", "60"].map(h => `<button role="tab" aria-selected="${rxH === h}" data-h="${h}">${h} min</button>`).join("");
  [...$("trkRxH").children].forEach(b => b.onclick = () => { rxH = b.dataset.h; store.set("gex.rxh", rxH); renderReactions(); });
  if(!R || !R.types){ $("trkRxSub").textContent = ""; $("trkRx").innerHTML = `<div class="expl">Starts once a graded session's 1-minute prices are saved.</div>`; return; }
  const need = R.rules.min_touches;
  $("trkRxSub").textContent = `${R.days} session${R.days === 1 ? "" : "s"} · NQ and ES together · after ${rxH} min`;
  const rate = c => c.rate == null ? `<span class="dim">-</span>` : `<b title="${c.ci ? `95% range ${pct(c.ci[0])} to ${pct(c.ci[1])} (${c.k} of ${c.n})` : `${c.k} of ${c.n}`}">${pct(c.rate)}</b> <span class="dim nowrap">vs ${pct(c.random)}</span>`;
  const VERDICT = {bounce: ["good", "bounces more"], break: ["warn", "breaks more"], fewer_bounces: ["bad", "bounces less"],
                   fewer_breaks: ["good", "breaks less"], none: ["", "no edge"]};
  const rows = R.types.map(t => { const c = t.h[rxH]; if(!c) return "";
    const [cls, word] = c.verdict === "few" ? ["", `too few (${c.touches}/${need})`] : VERDICT[c.verdict] || ["", c.verdict];
    return `<tr><td>${esc(t.name)}</td><td class="m">${c.touches}</td><td class="m">${rate(c.bounce)}</td><td class="m">${rate(c.break)}</td><td class="ta-l"><span class="trk-tag ${cls} ml-0">${word}</span></td></tr>`; }).join("");
  $("trkRx").innerHTML = `<table class="trk-table rx-table"><tr><th>Level</th><th>Touches</th><th>Bounced</th><th>Broke</th><th title="Compared with random strikes at the same distance">Vs random</th></tr>${rows}</table>
    <div class="expl mt-2">Key levels since ${R.since ? sdayY(R.since) : "the start"}${R.full_since && R.full_since !== R.since ? `; the other level types since ${sdayY(R.full_since)}` : ""}. Levels that price had jumped over before the open count here, not in Edge tests; rebuilt days are included. A verdict needs ${need}+ touches.</div>`;
}
function renderTrackSplit(ss){
  const done = ss.filter(s => s.plan && s.outcome), tally = (rows, f) => { const v = rows.map(f).filter(x => x != null); return {k: v.filter(Boolean).length, n: v.length}; };
  const cell = t => t.n ? `<td class="m"><b>${pct(t.k / t.n)}</b> <span class="dim">${t.k}/${t.n}</span></td>` : `<td class="m dim">-</td>`;
  const group = (label, key, order) => order.map(v => { const r = done.filter(s => s.plan[key] === v); if(!r.length) return "";
    return `<tr><td>${label} ${esc(key === "regime" ? regWord(v) : v.toLowerCase())}</td><td class="m">${r.length}</td>${cell(tally(r, s => s.outcome.em_close))}${cell(tally(r, s => s.outcome.bias_hit))}</tr>`; }).join("");
  const others = (key, known) => [...new Set(done.map(s => s.plan[key]).filter(v => v && !known.includes(v)))];
  const regs = ["POSITIVE", "NEGATIVE"], confs = ["High", "Medium", "Low"];
  $("trkSplitSub").textContent = done.length ? `${done.length} graded${trkSpan} · small groups swing a lot` : "";
  $("trkSplit").innerHTML = done.length ? `<table class="trk-table"><tr><th>Group</th><th>Sessions</th><th>Close in band</th><th>Bias right</th></tr>
    ${group("Regime:", "regime", [...regs, ...others("regime", regs)])}${group("Confidence:", "confidence", [...confs, ...others("confidence", confs)])}</table>` : `<div>${stateHtml("empty", "Nothing graded yet", "The breakdown appears once a session's plan has been graded, after its close.")}</div>`;
}
function trackCsv(ss){
  const q = v => v == null ? "" : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v);
  const head = ["session", "market", "status", "regime", "bias", "confidence", "ref", "expected_move", "open", "high", "low", "close", "move_pts", "move_sigma", "closed_in_band", "bias_right", "option_chain", "rebuilt"];
  const rows = ss.map(s => { const p = s.plan || {}, o = s.outcome || {}; return [s.session, s.market, s.status, p.regime, p.bias, p.confidence, p.ref, p.em, o.open, o.high, o.low, o.close, lgMove(s), o.move_em, o.em_close, o.bias_hit, s.source, s.rebuilt].map(q).join(","); });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([[head.join(","), ...rows].join("\n") + "\n"], {type: "text/csv"}));
  a.download = `intraq-alpha-ledger-${trkM}.csv`; a.click(); URL.revokeObjectURL(a.href);
}
function renderBacktest(){
  const B =(((trk || {}).backtest || {}).markets || {})[btM];
  if(!B){ $("btTitle").textContent = "Backtest data not available yet"; $("btKpis").innerHTML = ""; return; }
  const O = B.overall, R = B.recent, g1 = B.after_gap.one_day, gw = B.after_gap.weekend_or_holiday;
  $("btTitle").textContent = `${MKT_NAME[B.underlying] || B.underlying} with ${B.vol_index}, ${B.start.slice(0, 4)} to ${B.end.slice(0, 4)}: ${O.n.toLocaleString("en-US")} sessions`;
  $("btKpis").innerHTML = kpi("Close inside the band", pct(O.close_in.rate), `vs 68.3% for a fair band · 95% ${ciTxt(O.close_in)}`, "var(--pos)")
    + kpi("Whole session inside", pct(O.range_in.rate), "high and low both inside")
    + kpi("Broke above / below", `${pct(O.up_break.rate)} / ${pct(O.down_break.rate)}`, "share of sessions")
    + kpi("Last 12 months", pct(R.close_in.rate), `close inside · ${R.n} sessions · avg ${B.vol_index} ${num(R.avg_vol, 1)}`);
  const rich = O.close_in.rate > 0.683;
  // the findings only; why they happen and the proxy's method are behind the card's ? (12 Dec 2026 sweep: 621 chars)
  const side = O.down_break.rate > O.up_break.rate ? `more often down (${pct(O.down_break.rate)} vs ${pct(O.up_break.rate)} up)` : `more often up (${pct(O.up_break.rate)} vs ${pct(O.down_break.rate)} down)`;
  $("btNote").innerHTML = `Implied vol has ${rich ? "<b>overstated</b>" : "not overstated"} the next day's move. Breaks: ${side}. After weekends and holidays the band held ${pct(gw.close_in.rate)} vs ${pct(g1.close_in.rate)} after one-day gaps.
    <span class="qt-dim">Proxy: the 30-day ${B.vol_index}, not INTRAQ's own same-day IV.</span>`;
  // by year
  const ys = B.by_year, wrap = $("btYearWrap"), svg = $("btYear");
  const W = Math.max(wrap.clientWidth, 280), H = 260, pl = 44, pr = 10, pt = 12, pb = 26, lo = 0.4, hi = 1.0;
  const bw = (W - pl - pr) / ys.length, y = v => pt + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * (H - pt - pb);
  let g = "";
  for(let v = 0.4; v <= 1.0001; v += 0.1) g += `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}" stroke="rgba(var(--fg-rgb),.05)"/><text x="${pl - 6}" y="${y(v) + 4}" text-anchor="end">${num(100 * v, 0)}%</text>`;
  ys.forEach((r, i) => {
    const v = r.close_in.rate;
    g += `<rect x="${pl + i * bw + bw * 0.15}" y="${y(v)}" width="${Math.max(1, bw * 0.7)}" height="${y(lo) - y(v)}" rx="1.5" fill="var(--pos)" fill-opacity="${r.year === B.end.slice(0, 4) || r.year === B.start.slice(0, 4) ? 0.45 : 0.85}"/>`;
    if(ys.length < 16 || i % Math.ceil(ys.length / 9) === 0) g += `<text x="${pl + i * bw + bw / 2}" y="${H - 8}" text-anchor="middle">${r.year}</text>`;
  });
  g += `<line x1="${pl}" x2="${W - pr}" y1="${y(0.6827)}" y2="${y(0.6827)}" stroke="var(--prompt)" stroke-width="1.5" stroke-dasharray="5 3"/>`;
  svg.setAttribute("width", W); svg.setAttribute("height", H); svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.innerHTML = g;
  const full = ys.filter(r => r.year !== B.end.slice(0, 4) && r.year !== B.start.slice(0, 4)), best = (full.length ? full : ys).reduce((a, r) => r.close_in.rate < a.close_in.rate ? r : a, (full.length ? full : ys)[0]);
  $("btYearSub").textContent = `Lowest full year: ${best.year} (${pct(best.close_in.rate)}, avg ${B.vol_index} ${num(best.avg_vol, 1)})`;
  const tip = $("btYearTip");
  svg.onmousemove = e => {
    const i = Math.max(0, Math.min(ys.length - 1, Math.floor((e.clientX - svg.getBoundingClientRect().left - pl) / bw))), r = ys[i];
    tip.innerHTML = `<b>${r.year}</b> · ${r.n} sessions<br>Close inside <b>${pct(r.close_in.rate)}</b> · whole range ${pct(r.range_in.rate)}<br>Broke up ${pct(r.up_break.rate)} · down ${pct(r.down_break.rate)} · avg ${esc(B.vol_index)} ${num(r.avg_vol, 1)}`;
    tipAt(tip, Math.min(pl + i * bw + 12, W - 250), 14);
  };
  svg.onmouseleave = () => { tip.classList.remove("on"); };
  // by vol level
  $("btVolSub").textContent = `${B.vol_index} the evening before, in five equal groups`;
  $("btVol").innerHTML = `<table class="trk-table"><tr><th>${esc(B.vol_index)} level</th><th>Sessions</th><th>Close inside</th><th>Whole range inside</th><th>Broke above</th><th>Broke below</th><th>Avg |move|</th></tr>${B.by_vol.map(r =>
    `<tr><td class="m">${num(r.lo, 1)} to ${num(r.hi, 1)}</td><td class="m">${r.n.toLocaleString("en-US")}</td><td class="m"><b>${pct(r.close_in.rate)}</b></td><td class="m">${pct(r.range_in.rate)}</td><td class="m">${pct(r.up_break.rate)}</td><td class="m">${pct(r.down_break.rate)}</td><td class="m">${num(r.mean_abs_move_em, 2)}σ</td></tr>`).join("")}</table>
    ${B.by_vol.length > 1 && B.by_vol[0].close_in.rate > B.by_vol.at(-1).close_in.rate ? `<div class="expl">When implied vol is low the band is generous; in high-vol regimes realized moves catch up with it and breaks become more common.</div>` : ""}`;
}
