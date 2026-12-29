// The Pro strategies page (this PC only): a sheet for each strategy with its rule, its record and today's visits. One so far, price at the heavy lines (watch.js has every
// sentence about it).

// ---------- Pro strategies (owner, 28 Dec 2026)
let stPick = {};                                             // {market: the strike looked into below; none: the line that has the name}
const stWhy = g => STATIC ? "the level watch runs in the app on a PC, not on this copy" : g.none ? "the heavy lines come from the full option chain, and this app has none (Tradier key missing)" : lwBad(g);
const ST_CARDS = ["stNow", "stTrial", "stLines", "stToday", "stMade"];
// the line the lower card shows: the one picked, as long as it is one of the ten, else the one with the name, else the largest
const stLineOf = (x, pick) => x.lines.find(l => l.strike === pick) || x.lines.find(l => l.title) || x.lines.reduce((a, b) => !a || b.share > a.share ? b : a, null);
const stSide = l => l.side === "call" ? "calls" : "puts", stInk = l => l.side === "call" ? "pos" : "neg";
function renderStrategies(){
  const g = lwGot[market] || {}, x = g.x, why = stWhy(g);
  if(!x){ if(why) ST_CARDS.forEach(id => { $(id).innerHTML = `<div class="expl">Unavailable: ${esc(why)}.</div>`; }); $("stNowSub").textContent = $("stTodaySub").textContent = $("stMadeSub").textContent = ""; $("stMadeH").textContent = "What it is made of"; return; }
  const over = x.stopped && x.stopped.why === "over", seen = lwSeen(x), h = x.heaviest, line = stLineOf(x, stPick[market]);
  $("stNowSub").textContent = [x.levels_at ? `levels of ${lwT(x.levels_at)}` : "no levels yet", seen == null ? "" : `watched ${lwPart(seen)} of ${over ? "the" : "this futures"} day`, g.bad ? `the app does not answer: ${lwBad(g)}` : ""].filter(Boolean).join(" · ");
  // the line, what it hangs on, what price did there
  const story = lwStory(x), t = lwLine(x);
  $("stNow").innerHTML = `<div class="st-c"><b class="st-big">${h ? num(h.price, 0) : "-"}</b><span>${h ? `${h.side ? stSide(h) + " · " : ""}${h.share == null ? "" : `${wtPct(100 * h.share)} of the modeled net gamma of all expiries`}${lwMore(x) ? `. ${esc(lwMore(x))}.` : ""}` : esc(x.stopped && x.stopped.why === "levels" ? lwStop(x) : x.lines.length ? "No line stands out: the heaviest ones cancel, or none holds 2%." : "No levels from this futures day yet.")}</span></div>
    <div class="st-c"><b class="st-mid">${t && t.made ? esc(lwEndsHead(t, x)) : "-"}</b><span>${esc([t ? lwEnds(t, x) : "", lwAfter(x)].filter(Boolean).map(s => s + ".").join(" "))}</span></div>
    <div class="st-c"><b class="st-mid">${esc(story.title)}</b><span>${esc(story.lines.join(" "))}</span></div>`;
  $("stTrial").innerHTML = stTrialHtml(x.trial);
  // the ten lines by price, the price among them
  const rows = [...x.lines].sort((a, b) => b.price - a.price), top = Math.max(...rows.map(l => l.share), 0), q = stPx(), at = rows.findIndex(l => q && l.price < q.price);
  const row = l => { const v = lwLast(x, l), off = l.across && l.across.cancels;
    return `<button type="button" role="option" class="st-row${off ? " off" : ""}" data-k="${l.strike}" aria-selected="${line === l}"><b class="st-p">${num(l.price, 0)}</b><span class="${stInk(l)}">${stSide(l)}</span><svg class="ck-bar" viewBox="0 0 100 4" preserveAspectRatio="none" aria-hidden="true"><rect width="${Math.max(1, 100 * l.share / top).toFixed(1)}" height="4" class="${stInk(l)}"/></svg>
      <span class="st-sh">${wtPct(100 * l.share)}</span><span>${esc(lwEndsCell(l, x))}</span><span${off ? ` title="${esc(lwMade(l).at(-1))}"` : ""}>${off ? "cancelled, not watched" : esc(v ? lwDid(v) : "not reached")}</span></button>`; };
  const px = q ? `<div class="st-row st-px"><b class="st-p" data-px="${market}">${ckPxTxt(market, q)}</b><span class="st-at">${esc(market)} at <span data-pxt="${market}">${esc(ckAtTxt(q))}</span> ET${q.live ? "" : ", delayed"}</span></div>` : "", list = rows.map(row);
  if(px) list.splice(at < 0 ? list.length : at, 0, px);
  const held = document.activeElement && document.activeElement.closest("#stLines .st-row") ? document.activeElement.dataset.k : null;
  $("stLines").innerHTML = rows.length ? `<div class="st-row st-hd" aria-hidden="true"><span>Line</span><span></span><span></span><span class="st-sh">Share</span><span>Most of it ends</span><span>Price there, last</span></div><div role="listbox" aria-label="The ten heavy lines, the highest first" id="stList">${list.join("")}</div>` : `<div class="expl">${esc(lwStop(x) || "No levels from this futures day yet.")}</div>`;
  if(held) { const b = $("stLines").querySelector(`[data-k="${held}"]`); if(b) b.focus({preventScroll: true}); }
  stAt = q ? at : null;
  // the day's visits
  const log = lwLog(x);
  $("stTodaySub").textContent = lwCount(x);
  $("stToday").innerHTML = log.length ? `<table class="qt-tbl st-log"><thead><tr><th>Reached, ET</th><th>Line</th><th>From</th><th>How it ended</th><th>Visit</th></tr></thead><tbody>${log.map(v => `<tr${v.title ? ' class="qt-live"' : ""}><td>${esc(v.time)}</td><td>${num(v.price, 0)}</td><td>${v.from}</td><td>${esc(v.did)}</td><td>${v.n ? lwTh(v.n) : "-"}</td></tr>`).join("")}</tbody></table>` : `<div class="expl">${esc(lwStop(x))}</div>`;
  // what the picked line is made of
  const m = line && line.made;
  $("stMadeH").textContent = line ? `What ${num(line.price, 0)} is made of` : "What it is made of";
  $("stMadeSub").textContent = line ? `${stSide(line)}, index strike ${m && m.strikes.length > 1 ? `${num(Math.min(...m.strikes), 0)} to ${num(Math.max(...m.strikes), 0)}` : num(line.strike, 0)}` : "";
  $("stMade").innerHTML = m ? `<div class="st-say">${stSold(line)}${[lwEnds(line, x) + ".", ...lwMade(line)].map(s => `<p>${esc(s)}</p>`).join("")}</div><table class="qt-tbl"><thead><tr><th>Largest contracts</th><th>Ends</th><th>Calls</th><th>Puts</th><th>Part of it</th><th>Mostly came</th></tr></thead><tbody>${
    m.top.map(([root, ends, k, calls, puts, part, came]) => `<tr><td>${esc(root)} ${num(k, k % 1 ? 1 : 0)}</td><td>${lwDay(ends)}, ${etTime(ends)} ET</td><td>${num(calls, 0)}</td><td>${num(puts, 0)}</td><td>${lwPart(part)}</td><td>${esc(lwCameTxt(came))}</td></tr>`).join("")}</tbody></table>`
    : `<div class="expl">${line ? "This calculation did not say what the line is made of." : "No line to look into yet."}</div>`;
}
// the fund that sold the line, over a bar of the line: its part, the rest of that contract, and what is left of the ground is everything else
function stSold(line){
  const s = lwSold(line); if(!s) return "";
  const h = lwFund(line), all = line.made.top[0][5], w = v => (100 * v).toFixed(1);
  return `<svg class="st-part" viewBox="0 0 100 10" preserveAspectRatio="none" role="img" aria-label="${lwPart(h.part)} of the line is the fund's, ${lwPart(all - h.part)} the rest of that contract"><rect class="${stInk(line)}" width="${w(h.part)}" height="10"/><rect class="${stInk(line)} rest" x="${w(h.part)}" width="${w(all - h.part)}" height="10"/></svg><p><b>${esc(s.title)}</b></p><p>${esc(s.text)}</p>`;
}
// the trial: how many visits it has, the trade it tests, and the look back. No result before it has them all
function stTrialHtml(t, short){
  if(!t || t.error) return `<div class="expl">${t ? esc(lwTrial(t)) + "." : "Unavailable: the app gave no count."}</div>`;
  const done = Math.min(1, t.have / t.need);
  return `<b class="st-big">${t.last ? t.have : 0}<small> of ${t.need} visits</small></b><svg class="st-bar" viewBox="0 0 100 4" preserveAspectRatio="none" role="img" aria-label="${t.have} of ${t.need} visits"><rect width="${(100 * done).toFixed(1)}" height="4"/></svg>
    <span>${esc(t.result ? lwTrial(t) : t.last ? "On trial. No result before it has them all." : `${lwTrial(t)}. No result before it has them all.`)}</span>${short ? "" : `<span>${esc([lwLook(t), t.look_back ? "No difference found." : ""].filter(Boolean).join(" "))}</span>`}`;
}
// the same count on Quant
function qtTrial(){
  const g = lwGot[market] || {}, why = stWhy(g); $("qtHeavyCard").hidden = STATIC;
  if(g.x) $("qtHeavy").innerHTML = stTrialHtml(g.x.trial, true); else if(why) $("qtHeavy").innerHTML = `<div class="qt-na">Unavailable: ${esc(why)}.</div>`;
}
const stPx = () => { const w = curW(), r = w && w.result; return ckLive(market) || (r ? ckNowPx(market, r) : null); };
let stAt = null;                                             // above which line price stands in the list
function stTick(){                                           // a new price: its own texts, and the list anew only when it passed a line
  const x = lwOf(market), q = stPx(); if(!x || !q) return;
  const rows = [...x.lines].sort((a, b) => b.price - a.price), at = rows.findIndex(l => l.price < q.price); if(at !== stAt) renderStrategies();
}
$("stLines").onclick = e => { const b = e.target.closest("[data-k]"); if(b){ stPick[market] = +b.dataset.k; renderStrategies(); } };
$("stLines").onkeydown = e => { const d = {ArrowDown: 1, ArrowUp: -1}[e.key], b = d && e.target.closest("[data-k]"); if(!b) return;
  const all = [...$("stLines").querySelectorAll("[data-k]")], to = all[all.indexOf(b) + d]; e.preventDefault(); e.stopPropagation(); if(to){ stPick[market] = +to.dataset.k; to.focus(); renderStrategies(); } };
