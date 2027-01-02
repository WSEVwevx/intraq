// The Briefings page: the NY AM and Asia briefs and the weekly recap.

// ---------- Briefings page: NY AM and Asia session write-ups
let brief = null, briefPick = "";                          // "" = the newest briefing
async function loadBriefings(){
  try { brief = await okJson(await fetchFresh(API.briefings)); }
  catch(e){ if(brief){ brief = {...brief, offline: offline(e)}; renderBriefings(); return; } $("briefSides").hidden = true; $("briefTitle").textContent = "Briefings unavailable"; $("briefLead").textContent = offline(e); return; }
  $("briefSides").hidden = false;
  renderBriefings();
}
const BKIND = {nyam: "NY AM", asia: "Asia", weekly: "Weekly"};
// ---------- the five-block NY AM brief (briefings/morning.py): figures only, each block linked to the page it lives on
const B2_COL = n => /call/i.test(n) ? "var(--pos)" : /put/i.test(n) ? "var(--neg)" : /zero/i.test(n) ? "var(--zg)" : "var(--ag)";
const B2_TAG = {band: "Range", regime_range: "Regime", key_level: "Level", level_reach: "Level", wall_holds: "Wall"};
const isBrief2 = b => !!b && (b.kind === "nyam" || b.kind === "asia") && b.version >= 2;
// "Yesterday" only when the graded session is the one right before the brief's; briefs frozen before the brief named a
// gap itself (2026-11-28) are judged from the calendar (hosted sweep: briefs of Nov 23-27 said "Yesterday" for Nov 20)
function yGap(y, session){
  if(!y) return false;
  if(y.gap) return true;
  // the day right before, not Friday's on a Monday (24 Dec 2026)
  return !!session && !!y.session && Date.parse(session) - Date.parse(y.session) > 864e5;
}
const nowWord = s => nowName(s).replace(/(in )?balanced gamma/g, (x, i) => i ? "without a clear regime" : "no clear regime");
function briefMarket2(m, grades, kind, session){
  const col = regInk(m.regime);
  const go = (p, t) => `<button class="blink" data-go="${p}" data-m="${esc(m.market)}">${t} →</button>`;
  const r = m.range;
  let bar = "";
  if(r){                                                    // price and the three levels inside the expected range
    const lo = r.low - r.em * 0.3, hi = r.high + r.em * 0.3, at = p => Math.max(0, Math.min(100, 100 * (p - lo) / (hi - lo)));
    bar = `<div class="b2-bar" role="img" aria-label="Price and the key levels inside the expected range">
      <i class="b2-band" style="left:${at(r.low)}%;width:${at(r.high) - at(r.low)}%"></i>
      ${(m.levels || []).filter(l => l.price >= lo && l.price <= hi).map(l => `<i class="b2-tick" style="left:${at(l.price)}%;background:${B2_COL(l.name)}" title="${esc(l.name)} ${num(l.price)}"></i>`).join("")}
      <i class="b2-dot" style="left:${at(m.price)}%" title="Price ${num(m.price)}"></i></div>
      <div class="b2-ends"><span>${num(r.low)}</span><span>±${num(r.em, 0)} pts (1σ)</span><span>${num(r.high)}</span></div>`;
  }
  const g = (grades || []).filter(x => x.market === m.market);
  return `<section class="card bm b2 accent" style="--accent:${col}">
    <div class="head mb-0"><h2>${esc(m.market)}</h2><span class="chip" style="color:${col}">${esc({POSITIVE: "positive gamma", NEGATIVE: "negative gamma"}[m.regime] || "no clear regime")}</span><span class="spacer"></span>${go("levels", "Levels")}</div>
    <div class="b2-px"><b>${num(hmTickPx(m.price))}</b>${m.sigma == null ? "" : `<span><b style="color:${col}">${m.sigma >= 0 ? "above" : "below"}</b> zero gamma ${num(m.zero_gamma)}</span>`}${!(m.price_why || (m.backup || m.at_close) && m.price_at) ? "" : `<span class="c-ink3">${m.price_at ? `futures at ${etTime(m.price_at)} ET; the regime and the levels are the last close's` : `the last close: ${esc(m.price_why)}`}</span>`}</div>
    <p class="b2-p">${esc(nowWord(m.history))} ${go("track", "Alpha Ledger")}</p>
    <div class="eyebrow b2-eb">The three levels that matter</div>
    <div class="b2-lv">${(m.levels || []).map(l => `<div><i style="background:${B2_COL(l.name)}"></i><span>${esc(l.name)}<small>${esc(l.why)}${l.near ? ` · <b class="b2-rch">too near the brief's price for odds</b>` : l.reach == null ? "" : ` · <b class="b2-rch">${l.reach < 0.01 ? "under 1" : num(100 * l.reach, 0)}%</b> of days go this far`}</small></span><b>${num(l.price)}</b></div>`).join("")}</div>
    ${bar}
    ${!m.reach ? "" : `<div class="expl">${m.reach.why ? `How often past sessions got this far: unavailable, ${esc(m.reach.why)}.` : `"Days": the ${num(m.reach.n, 0)} sessions since ${esc(m.reach.since.slice(0, 4))} with ${esc(m.reach.vol_name)} nearest to ${num(m.reach.vol, 1)} (${briefDay(m.reach.vol_day)}'s close).<span class="note"> Each counts from its open, over the cash session; it says how far, not which way or when.</span>`}</div>`}
    <div class="eyebrow b2-eb">${m.changes.since ? `Since ${esc(m.changes.since)}'s close` : "Since the previous close"}</div>
    <ul class="b2-ul">${m.changes.items.map(x => `<li>${esc(x)}</li>`).join("")}</ul>
    <div class="eyebrow b2-eb">${kind === "asia" || yGap(m.yesterday, session) ? "Last session, graded" : "Yesterday, graded"}</div>
    <p class="b2-p">${m.yesterday ? esc(m.yesterday.text) : "No earlier session in the track record yet."}</p>
    ${briefPos(m.positioning)}
    ${g.length ? `<div class="eyebrow b2-eb">This brief, graded after the close</div><div class="b2-gr">${g.map(x => `<span class="trk-tag ${x.hit ? "good" : "bad"}">${x.hit ? "✓" : "✗"} ${B2_TAG[x.type] || esc(x.type)}</span>`).join("")}</div>` : ""}
    ${m.stale ? `<div class="expl c-warn">${esc(m.stale)}</div>` : ""}</section>`;
}
// who holds what (briefings/backdrop.py): each CFTC group's place in its own last 3 years, and how much of the last session's
// option volume expired that day. Absent on a brief rebuilt after the open and on briefs written before 22 Dec 2026
function briefPos(p){
  if(!p) return "";
  const c = p.cftc, z = p.zero_dte, bar = (cls, w, tip) => `<span class="b2-g ${cls}" title="${esc(tip)}"><i style="${w}"></i></span>`;
  const whole = v => (v < 0 ? "−" : "+") + num(Math.abs(v), 0), th = n => n + (n % 100 > 10 && n % 100 < 14 ? "th" : {1: "st", 2: "nd", 3: "rd"}[n % 10] || "th");
  const rows = !c ? "" : c.why ? `<div class="b2-why">CFTC report unavailable: ${esc(c.why)}</div>` : c.groups.map(g => ({...g, rank: +g.rank})).map(g => `<div><span>${esc(g.name)}</span>${bar("at", `left:${g.rank}%`, `Net position higher than in ${g.rank}% of the ${c.weeks} weeks before it`)}<b>${whole(g.net)}<em>${g.change == null ? "" : `${whole(g.change)} wk · `}${th(g.rank)} pct</em></b></div>`).join("");
  const odte = !z ? "" : z.why ? `<div class="b2-why">0DTE share unavailable: ${esc(z.why)}</div>` : z.rows.map(r => `<div><span>${esc(r.root)} volume in 0DTE</span>${bar("fill", `width:${(100 * r.share).toFixed(1)}%`, `${num(r.volume, 0)} contracts traded`)}<b>${num(100 * r.share, 0)}%<em>of ${big(r.volume)}</em></b></div>`).join("");
  const src = [c && !c.why ? `CFTC positions as of ${briefDay(c.asof)}, against the ${c.weeks} weeks before` : "", z && !z.why ? `Tradier volume of ${briefDay(z.day)}, expiries to ${briefDay(z.through)}` : ""].filter(Boolean).map(esc).join("<br>");
  return `<div class="eyebrow b2-eb">Positioning</div><div class="b2-pos">${rows}${odte}</div>${src ? `<div class="expl">${src}</div>` : ""}`;
}
const big = v => v >= 1e6 ? num(v / 1e6, 1) + "M" : v >= 1e3 ? num(v / 1e3, 0) + "K" : num(v, 0);
// one line for where every number comes from: "NDX+QQQ (9:01 AM) and SPX+SPY (9:01 AM) options, 15-min delayed; ..."
function briefData(ms){
  const p = ms.map(m => /^(.+) options, (.+), calculated (.+) ET; (.+)$/.exec(m.data || ""));
  return p.length > 1 && p.every(x => x && x[2] === p[0][2] && x[4] === p[0][4])
    ? `${p.map(x => `${x[1]} (${x[3]} ET)`).join(" and ")} options, ${p[0][2]}; ${p[0][4]}` : ms.map(m => m.data).filter(Boolean).join(" ");
}
const briefDay = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {weekday: "short", month: "short", day: "numeric", timeZone: "UTC"});
function briefScore(sc){
  const rows = (sc && sc.rows) || [], pct = v => v == null ? "-" : num(100 * v, 0) + "%";
  const vs = {same: "as often as history", more: "more often than history", less: "less often than history"};
  const tag = r => r.type === "level_reach" && r.n ? (r.enough ? `<span class="trk-tag">${vs[r.verdict]}</span>` : `<span class="trk-tag">${r.sessions} of ${sc.min} sessions needed</span>`) : !r.n ? `<span class="trk-tag">not graded yet</span>` : !r.enough ? `<span class="trk-tag">${r.n} of ${sc.min} needed</span>`
    : r.flagged ? `<span class="trk-tag bad">below baseline: flagged</span>` : r.ci[0] > r.baseline ? `<span class="trk-tag good">beats baseline</span>` : `<span class="trk-tag">in line with baseline</span>`;
  return `<div class="b2-sc">${rows.map(r => `<div><span>${esc(r.label)}<small>${r.baseline == null ? "compared with how often past sessions went as far" : r.type === "level_reach" ? `past sessions went as far ${pct(r.baseline)} of the time` : `guessing scores ${pct(r.baseline)}`}</small></span><b>${pct(r.rate)}<small>${r.n ? `${r.k} of ${r.n}` : "no grades"}</small></b>${tag(r)}</div>`).join("")}</div>
    <div class="expl">${sc && sc.briefs ? `${sc.briefs} brief${sc.briefs > 1 ? "s" : ""} graded${sc.first ? `, sessions ${briefDay(sc.first)}${sc.newest !== sc.first ? ` to ${briefDay(sc.newest)}` : ""}, as of ${briefDay(sc.newest)}'s close` : ""}.` : "Grading starts after the first session closes."}<span class="note"> A brief is frozen when written, then scored against the index's session after the close. The baseline is what guessing would score. A statement type is flagged for removal once, from ${sc ? sc.min : 20} grades on, even the top of its 95% range is below its baseline. The level line is not a call: it compares how often the levels were reached with the odds printed beside them, counted from 22 Dec 2026.</span></div>`;
}
function renderBriefings(){
  if(!brief) return;
  const latest = Object.values(brief.latest || {}).filter(Boolean).sort((a, b) => b.slot.localeCompare(a.slot));
  const b = briefPick ? (brief.by_id[briefPick] || brief.latest[briefPick]) : latest[0];
  const kindNow = b ? b.kind : null;
  $("briefKind").innerHTML = ["nyam", "asia", "weekly"].map(k => `<button role="tab" aria-selected="${kindNow === k && !String(briefPick).includes("-")}" data-k="${k}"${brief.latest[k] ? "" : " disabled"}>${BKIND[k]}</button>`).join("");
  [...$("briefKind").children].forEach(x => x.onclick = () => { briefPick = x.dataset.k; renderBriefings(); });
  $("briefPick").innerHTML = `<option value="">Earlier briefings</option>` + (brief.history || []).filter(h => brief.by_id[h.id]).map(h =>
    `<option value="${esc(h.id)}"${briefPick === h.id ? " selected" : ""}>${esc(BKIND[h.kind])} · ${new Date(h.session + "T12:00:00Z").toLocaleDateString("en-US", {weekday:"short", month:"short", day:"numeric", timeZone:"UTC"})}</option>`).join("");
  $("briefPick").onchange = e => { briefPick = e.target.value; renderBriefings(); };
  const nxt = Object.entries(brief.next || {}).filter(([, v]) => v).map(([k, v]) => `<span class="chip">Next ${BKIND[k]} <b>${new Date(v).toLocaleString("en-US", {...ET, weekday:"short", hour:"numeric", minute:"2-digit"})} ET</b></span>`).join("");
  if(!b){
    $("briefTitle").textContent = "No briefing yet";
    $("briefMeta").innerHTML = nxt; $("briefLead").textContent = "The first one is written at the next briefing time (or as soon as the app starts during a briefing window).";
    $("briefMarkets").innerHTML = ""; $("briefCal").innerHTML = ""; $("briefPosts").innerHTML = ""; return;
  }
  const weekly = b.kind === "weekly", when = o => new Date(b.session + "T12:00:00Z").toLocaleDateString("en-US", {...o, timeZone: "UTC"});
  $("briefHead").style.setProperty("--accent", b.kind === "asia" ? "var(--oi)" : "var(--pos)");
  $("briefKicker").textContent = weekly ? "The week in prices" : b.kind === "asia" ? "Night session · Asia open" : "Before the US open";
  $("briefTitle").textContent = weekly ? `${b.title} · week ending ${when({month: "short", day: "numeric"})}` : isBrief2(b) ? `${b.kind === "asia" ? "Asia brief · for" : "NY AM brief ·"} ${when({weekday: "short", month: "short", day: "numeric"})}` : `${b.title} · ${when({weekday: "long", month: "short", day: "numeric"})} session`;
  $("briefSides").hidden = weekly;      // no calendar or posts in a recap
  $("briefHead").classList.toggle("b2h", isBrief2(b));
  $("briefMeta").innerHTML = `<span class="chip">Written <b>${new Date(b.generated_at).toLocaleString("en-US", {...ET, weekday:"short", hour:"numeric", minute:"2-digit"})} ET</b></span>`
    // a NY AM brief written after the open is built from what was saved before it, and says so (briefings/morning.py rebuilt_note)
    + (b.rebuilt ? `<span class="chip"><i class="dot warn"></i>Rebuilt after the open · not graded</span>`
      : b.late ? `<span class="chip" title="The app wasn't running at the scheduled time, so this was written when it started"><i class="dot warn"></i>Written late</span>` : "") + nxt
    + (b.indexes || []).map(x => `<span class="chip">${esc(x.name)} <b style="color:${x.pct > 0 ? "var(--good)" : x.pct < 0 ? "var(--bad)" : "inherit"}">${signed(x.pct, 2)}%</b></span>`).join("");      // as stored: rounded again to one place, 1.946 read +2.0% beside "rose 1.9%"
  if(brief.offline) $("briefMeta").insertAdjacentHTML("beforeend", `<span class="chip">${oldCopy(brief.offline)}</span>`);
  if(b.sections) $("briefLead").innerHTML = b.sections.map(x => `<div class="bsec"><div class="eyebrow">${esc(x.title)}</div><p>${esc(x.text)}</p></div>`).join("");
  else if(isBrief2(b)) $("briefLead").textContent = b.rebuilt ? b.rebuilt.text : "";      // the cards and the calendar say it once
  else $("briefLead").textContent = nowWord(b.headline);
  $("briefNews").hidden = !(b.headlines || []).length;
  $("briefNewsList").innerHTML = (b.headlines || []).map(x => `<div class="bpost"><div class="meta"><b class="c-ink2">${esc(new Date(x.day + "T12:00:00Z").toLocaleDateString("en-US", {weekday: "short", timeZone: "UTC"}))}</b>${x.source ? `<span>${esc(x.source)}</span>` : ""}${/^https:/.test(x.url || "") ? `<a href="${link(x.url)}" target="_blank" rel="noopener">open</a>` : ""}</div>${esc(x.title)}</div>`).join("");
  const col = regInk;
  const v2 = isBrief2(b), oneDay = v2 && b.kind === "nyam", bid = (brief.history.find(h => h.slot === b.slot && h.kind === b.kind) || {}).id;
  $("briefMarkets").innerHTML = v2 ? b.markets.map(m => briefMarket2(m, ((brief.score || {}).grades || {})[bid], b.kind, b.session)).join("")
    : (b.markets || []).map(m => `<section class="card bm accent" style="--accent:${col(m.regime)}">
    <div class="head mb-0"><h2>${esc(m.market)}</h2><span class="chip" style="color:${col(m.regime)}">${esc(regWord(m.regime))}</span></div>
    <div class="hl">${esc(m.headline)}</div>
    <div class="blv">${(m.levels || []).map(l => `<div><span>${esc(l.name)}</span><b>${num(l.price)} <span class="c-ink3 fw-500">${signed(l.price - m.price, 1)}</span></b></div>`).join("")}</div>
    ${m.range ? `<div class="bsec"><div class="eyebrow">Expected range</div><p>${esc(m.range.text)}</p></div>` : ""}
    ${m.odte ? `<div class="bsec"><div class="eyebrow">0DTE levels</div><p>${esc(m.odte)}</p></div>` : ""}
    ${m.bias ? `<div class="bsec"><div class="eyebrow">Bias</div><p>${esc(m.bias)}</p>${(r => r ? `<p class="bv-rec${r.below ? " c-warn" : ""}">${esc(r.text)}</p>` : "")(biasRecord())}</div>` : ""}
    <div class="bsec"><div class="eyebrow">Game plan</div><p>${esc(m.plan)}</p></div>
    ${(m.changes || []).length ? `<div class="bsec"><div class="eyebrow">What changed</div>${m.changes.map(c => `<p>${esc(c)}</p>`).join("")}</div>` : ""}
    ${m.data ? `<div class="expl">${esc(m.data)}</div>` : ""}</section>`).join("");
  $("briefCal").innerHTML = (b.calendar || []).map(c => c.unavailable || v2 && !(c.items || []).length   // an empty calendar is one line, not a section
    ? `<div class="expl" style="margin-top:${c === b.calendar[0] ? 0 : 10}px"><b class="c-ink2">${esc(c.title.replace(" (ET)", ""))}:</b> ${c.unavailable ? `unavailable: ${esc(c.unavailable)}.` : "no high- or medium-impact events."}</div>`
    : `<div class="head" style="margin:${c === b.calendar[0] ? 0 : 18}px 0 6px"><h2>${esc(c.title)}</h2></div>`
    + ((c.items || []).map(e => `<div class="bev${oneDay ? " today" : ""}"><span class="tm">${oneDay ? "" : esc(e.day) + " "}${esc(e.clock)}</span><span class="imp ${esc(e.impact)}">${esc(e.impact === "Medium" ? "Med" : e.impact)}</span><span>${esc(e.title)} <span class="c-ink3 mono-sm">${esc(e.country)}</span></span><span class="fp">${e.result ? `<span class="res">${actualHtml(e.result, true)}</span>` : ""}${esc(e.detail || "")}</span></div>`).join("")
       || `<div class="expl mt-0">No high- or medium-impact events.</div>`)
    + (c.history ? `<div class="expl">${esc(c.history)}</div>` : "")).join("")
    + ((b.also || []).length ? `<div class="b2-also">${b.also.map(x => `<div><span class="eyebrow">${esc(x.label)}</span><p>${esc(x.text)}</p></div>`).join("")}</div>` : "")
    + (v2 ? `<div class="expl">${esc(briefData(b.markets))}</div>` : "");       // where the numbers come from, once
  $("briefPostsTitle").textContent = v2 ? "How the NY AM brief has scored" : (b.posts || {}).title || "Market-moving posts";
  $("briefPosts").innerHTML = v2 ? briefScore(brief.score) : ((b.posts || {}).items || []).map(x => `<div class="bpost"><div class="meta"><b class="c-ink2">${esc(x.clock)} ET</b>${x.tone ? `<span class="tone ${esc(x.tone)}">${esc(x.tone)}</span>` : ""}${(x.words || []).map(w => `<span class="mw">${esc(w)}</span>`).join("")}${x.url ? `<a href="${link(x.url)}" target="_blank" rel="noopener">open</a>` : ""}</div>${esc(x.text)}</div>`).join("")
    || `<div class="expl mt-0">No market-related posts in this window.</div>`;
}

$("briefMarkets").addEventListener("click", e => {
  const t = e.target.closest("[data-go]");
  if(t){ if(t.dataset.m){ market = t.dataset.m; store.set("gex.market", market); } setPage(t.dataset.go); }
});
