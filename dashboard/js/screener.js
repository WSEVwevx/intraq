// The Screener: the stocks that move NQ and ES, and the chart of each of the top 15.

// ---------- screener: the stocks that move NQ and ES (index weights x today's move, in futures points)
let scr = null, scrSort = store.get("gex.drvsort", "impact"), scrDir = Number(store.get("gex.drvdir", "-1")) || -1;
const extAt = e => `${e.session === "pre" ? "Pre-market" : "After-hours"} trade${e.time ? ", " + tmET(Date.parse(e.time)) + " ET" : ""}`;
// which extended session the summary's points come from, with the newest print's time (site sweep, 14 Dec 2026: Friday
// evening's prints read "PRE" on Monday at 1 AM)
function extLabel(rows){
  const ex = rows.map(r => r.ext).filter(Boolean), kinds = new Set(ex.map(e => e.session));
  const t = Math.max(...ex.map(e => Date.parse(e.time || "")).filter(isFinite));
  const what = kinds.size > 1 ? "Pre / after-hours moves" : kinds.has("pre") ? "Pre-market moves" : "After-hours moves";
  return `${what}${isFinite(t) ? ` (to ${tmET(t)} ET)` : ""} imply`;
}
const SCR_COLS = [["symbol", "Stock"], ["spark", "20 days"], ["price", "Price"], ["pct", "Today"], ["ext", "Pre / after"],
  ["weight", "Weight"], ["impact", "Index pts"], ["rel_volume", "Rel vol"], ["earnings", "Earnings"]];
// right after the app starts the first Screener download takes about 30 s: until a page with stocks arrives, ask
// again every 5 s instead of waiting for the 2-minute timer
let scrRetry = null;
async function loadScreener(){
  let got = null;
  try { got = await okJson(await fetchFresh(STATIC ? "data/screener.json" : "/api/screener")); }
  catch(e){ if(!scr) $("drvRows").innerHTML = `<tr><td colspan="9" class="expl">${esc(offline(e))}</td></tr>`; }
  if(got && got.stocks && got.stocks.length) scr = got;
  // an old page served while the app builds a new one behind it: ask again shortly
  if(got && got.refreshing && !scrRetry && page === "screener") scrRetry = setTimeout(() => { scrRetry = null; loadScreener(); }, 4000);
  if(!(scr && scr.stocks && scr.stocks.length)){
    if(got) document.querySelectorAll("#screenerView .skeleton:not(.waits)").forEach(e => { e.className = "expl"; e.textContent = "Unavailable: Yahoo gave no stock prices. Retrying by itself."; });
    if(!scrRetry && page === "screener") scrRetry = setTimeout(() => { scrRetry = null; loadScreener(); }, 5000);
    return;
  }
  renderScreener();
}
function spark(v){
  if(!v || v.length < 2) return "";
  const lo = Math.min(...v), hi = Math.max(...v), W = 64, H = 18, x = i => (i / (v.length - 1) * W).toFixed(1), y = p => (H - 1 - (hi > lo ? (p - lo) / (hi - lo) : .5) * (H - 2)).toFixed(1);
  return `<svg class="drv-spark" viewBox="0 0 ${W} ${H}" aria-hidden="true"><polyline fill="none" stroke="var(${v[v.length - 1] >= v[0] ? "--good" : "--bad"})" stroke-width="1.2" points="${v.map((p, i) => x(i) + "," + y(p)).join(" ")}"/></svg>`;
}
const earnSoon = e => e && (Date.parse(e.date + "T12:00:00Z") - Date.now()) / 864e5 <= 7;
const earnTxt = e => e ? new Date(e.date + "T12:00:00Z").toLocaleDateString("en-US", {weekday: "short", month: "short", day: "numeric", timeZone: "UTC"}) + (e.when ? " · " + (e.when === "before open" ? "BMO" : "AMC") : "") + (e.status === "estimated" ? " · est." : "") : "-";
// where a report date comes from (feeds/drivers.py merge_earnings): Robinhood says whether the company confirmed it,
// Nasdaq.com does not; when the two sources differ, the other one's date is shown beside it
const earnSrc = s => s === "Nasdaq.com" ? "Nasdaq" : s;
function earnTip(e){
  const st = e.status === "confirmed" ? "confirmed by the company (Robinhood)" : e.status === "estimated" ? "an estimate: the company has not confirmed it yet (Robinhood)" : "from Nasdaq.com's calendar, which does not say whether it is confirmed";
  const src = (e.sources || []).length > 1 ? "Robinhood and Nasdaq.com agree" : `${(e.sources || ["Nasdaq.com"])[0]} only`;
  return `${earnTxt({date: e.date, when: e.when})}: ${st}. ${src}${e.other ? `; ${e.other.source} says ${earnTxt({date: e.other.date})}` : ""}.`;
}
// how far the earnings calendar reaches: "none by Jan 12" only inside it, "unavailable" (and why) outside it. This PC's
// copy stopped at Dec 1 while the page said "No driver reports in the next 30 days" (site sweep, 13 Dec 2026)
const ymdShort = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"});
function earnReach(today){
  const th = scr && scr.earnings_through, ok = !!th && th >= today;
  const why = th ? `the earnings calendar ends ${ymdShort(th)}${scr.earnings_error ? ": " + scr.earnings_error : ""}` : (scr && scr.earnings_error) || "no earnings calendar";
  return {ok, th, why};
}
function earnCell(r, today){
  const R = earnReach(today);
  // "last:" only while the calendar reaches today: past its end a later report may be missing (code review)
  if(r.earnings) return `<span title="${esc(earnTip(r.earnings))}">${esc((r.earnings.date < today ? (R.ok ? "last: " : "reported ") : "") + earnTxt(r.earnings))}</span>`
    + (r.earnings.other ? ` <span class="dim">· ${esc(earnSrc(r.earnings.other.source))} ${esc(ymdShort(r.earnings.other.date))}</span>` : "");
  if(R.ok && r.earn_known !== false) return `<span class="dim" title="No report in the calendar through ${esc(ymdShort(R.th))}">none by ${esc(ymdShort(R.th))}</span>`;
  return `<span class="dim" title="${esc(R.ok ? "Not in the hosted site's calendar" : R.why)}">unavailable</span>`;
}
// where the earnings dates come from, with that copy's own time. On this PC they are the hosted build's copy (this
// computer never asks Nasdaq.com), labelled as such (owner, 19 Dec 2026: F16). at(ms) formats a time in ET.
const earnSub = (s, at) => {
  const t = s && s.earnings_asof ? Date.parse(s.earnings_asof) : NaN, when = isFinite(t) ? `${at(t)} ET` : "time unknown";
  const from = s && s.earnings_via === "hosted" ? ` · hosted copy, ${when}` : isFinite(t) ? ` · dates read ${when}` : "";
  return "BMO before the open · AMC after the close" + from;
};
function renderScreener(){
  if(!scr || !scr.stocks){ return; }
  const k = market === "ES" ? "es" : "nq", T = (scr.totals || {})[market] || {}, q = T.futures, F = q && q.time && tapeEve(q.time) ? {...q, change: null, note: "the day's change comes at 12:00 AM ET"} : q;
  let rows = scr.stocks.filter(r => r["w_" + k]);
  if(!rows.length){ $("drvRows").innerHTML = `<tr><td colspan="9" class="expl">No ${market} drivers yet. They appear after the next refresh.</td></tr>`; return; }
  const key = {impact: r => r["pts_" + k], weight: r => r["w_" + k], ext: r => r.ext && r.ext.pct, spark: r => r.spark && r.spark.length > 1 ? r.spark[r.spark.length - 1] / r.spark[0] : null,
               earnings: r => r.earnings ? Date.parse(r.earnings.date) : null}[scrSort] || (r => r[scrSort]);
  rows = rows.slice().sort((a, b) => { let x = key(a), y = key(b);
    if(scrSort === "impact"){ x = x == null ? null : Math.abs(x); y = y == null ? null : Math.abs(y); }
    if(x == null) return 1; if(y == null) return -1;
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * (scrSort === "earnings" ? -scrDir : scrDir); });
  // summary: what the biggest names are doing to the future right now
  const pts = T.pts || 0, ext = T.ext_pts || 0, by = scr.stocks.filter(r => r["pts_" + k] != null).sort((a, b) => b["pts_" + k] - a["pts_" + k]);
  const top = by[0], bot = by[by.length - 1], up = T.up || 0, dn = T.down || 0;
  const sg = (x, d = 1) => `<b class="${x > 0 ? "good" : x < 0 ? "bad" : ""}">${signed(x, d)}</b>`;
  // every price carries its own time, not the fetch time: on a Sunday Friday's close read "fetched 4:28 PM ET" and the
  // future's change "0.00 pts" (Yahoo's day had no trade yet), next to Friday's stock move (site sweep, 13 Dec 2026)
  const scrPh = sessionPhase(new Date(), data && data.calendar).phase, scrOpen = Date.parse((sessionPhase(new Date(), data && data.calendar).session || {}).open);
  // the first minutes after the bell still hold prices read before it: the last session's moves
  const scrLive = (scrPh === "cash session" || scrPh === "after the close") && Date.parse(scr.prices_asof) >= scrOpen;
  const fAt = F && F.time ? ` · ${tmET(Date.parse(F.time))} ET` : scr.fetched ? ` · fetched ${tmET(Date.parse(scr.fetched))} ET` : "";
  $("drvSum").innerHTML = `
    <div class="drv-fut"><div class="eyebrow">${market} future${fAt}</div><div class="big">${F ? num(F.price, 2) : "-"}</div>
      <div class="drv-chg">${F ? (F.change == null || noChange(F) ? `<span class="dim">${esc(F.note || (F.change == null ? "change unavailable" : "no change to show: shut since then"))}</span>` : sg(F.change, 2) + ` pts · ${signed(F.pct, 2)}%`) : ""}</div></div>
    <div class="drv-kv"><span>Top ${T.names || 0} stocks' move${scrLive ? "" : ", last session"}</span>${sg(pts)} <em>pts of ${market}</em></div>
    <div class="drv-kv"><span>They make up</span><b>${num(T.weight, 1)}%</b> <em>of the ${market === "ES" ? "S&P 500" : "Nasdaq-100"}</em></div>
    ${ext ? `<div class="drv-kv"><span>${extLabel(scr.stocks)}</span>${sg(ext)} <em>pts</em></div>` : ""}
    <div class="drv-breadth" title="${up} up, ${dn} down"><i class="good" style="flex:${up}"></i><i class="bad" style="flex:${dn}"></i></div>
    <div class="drv-kv sm"><span>${up} up · ${dn} down</span>${top && top["pts_" + k] > 0 ? `<em>lifting most: <b>${esc(top.symbol)}</b> ${signed(top["pts_" + k], 1)}</em>` : ""}${bot && bot["pts_" + k] < 0 ? `<em>dragging most: <b>${esc(bot.symbol)}</b> ${signed(bot["pts_" + k], 1)}</em>` : ""}</div>`;
  // contribution bars, biggest push at the top
  const mx = Math.max(1e-9, ...by.map(r => Math.abs(r["pts_" + k])));
  $("drvBars").innerHTML = by.map(r => { const v = r["pts_" + k], w = (Math.abs(v) / mx * 50).toFixed(1);
    return `<div class="drv-bar" title="${esc(r.name)}: ${signed(r.pct, 2)}% × ${num(r["w_" + k], 2)}% weight"><span class="s">${esc(r.symbol)}</span>
      <span class="t"><i class="${v >= 0 ? "good" : "bad"}" style="${v >= 0 ? "left:50%" : "right:50%"};width:${w}%"></i></span><span class="v ${v >= 0 ? "good" : "bad"}">${signed(v, 1)}</span></div>`; }).join("");
  // earnings coming up among the drivers
  // reports still ahead (today or later, ET), plus last night's report until the session it moves opens
  const todayET = new Date().toLocaleDateString("en-CA", ET);
  const soon = scr.stocks.filter(r => r["w_" + k] && r.earnings && (r.earnings.date >= todayET || r.earn_move))
    .sort((a, b) => a.earnings.date.localeCompare(b.earnings.date)).slice(0, 8);
  $("drvEarn").innerHTML = soon.length ? soon.map(r => `<span class="drv-e${earnSoon(r.earnings) ? " hot" : ""}"${r.earn_move ? ` title="Options price ±${num(r.earn_move.pct, 1)}% through the ${esc(expDay(r.earn_move.expiry))} expiry (at-the-money straddle)"` : ""}><b>${esc(r.symbol)}</b>${esc(earnTxt(r.earnings))}${r.earn_move ? `<i>±${num(r.earn_move.pct, 1)}% · ±${num(Math.abs(r["earn_pts_" + k] || 0), 0)} ${esc(market)} pts</i>` : ""}</span>`).join("")
    : earnReach(todayET).ok ? `<span class="expl">No driver reports through ${esc(ymdShort(scr.earnings_through))}.</span>`
    : `<span class="expl">Earnings dates unavailable: ${esc(earnReach(todayET).why)}.</span>`;
  $("drvEarnSub").textContent = earnSub(scr, tmET);
  // table
  const lastDay = scr.prices_asof ? new Date(scr.prices_asof).toLocaleDateString("en-US", {...ET, weekday: "short", month: "short", day: "numeric"}) : "last session";
  if($("drvBarsH")) $("drvBarsH").textContent = scrLive ? "Points contribution today" : `Points contribution, ${lastDay}`;
  $("drvHead").innerHTML = SCR_COLS.map(([c, t]) => `<th data-k="${c}" class="${scrSort === c ? "on" : ""}" aria-sort="${scrSort === c ? (scrDir > 0 ? "ascending" : "descending") : "none"}">${c === "pct" && !scrLive ? "Last session" : t}${scrSort === c ? (scrDir > 0 ? " ▲" : " ▼") : ""}</th>`).join("");
  [...$("drvHead").children].forEach(th => th.onclick = () => { const c = th.dataset.k;
    if(scrSort === c) scrDir = -scrDir; else { scrSort = c; scrDir = c === "symbol" ? 1 : -1; }
    store.set("gex.drvsort", scrSort); store.set("gex.drvdir", String(scrDir)); renderScreener(); });
  // the 15 biggest weights in this index open a chart when clicked; the rest link to TradingView
  const top15 = new Set(rows.slice().sort((a, b) => b["w_" + k] - a["w_" + k]).slice(0, 15).map(r => r.symbol));
  $("drvRows").innerHTML = rows.map(r => { const v = r["pts_" + k], cls = x => x > 0 ? "good" : x < 0 ? "bad" : "", ch = top15.has(r.symbol);
    const sym = ch ? `<span class="scr-sym">${esc(r.symbol)}</span>` : `<a class="scr-sym" href="https://www.tradingview.com/chart/?symbol=${encodeURIComponent(r.symbol.replace("-", "."))}" target="_blank" rel="noopener" title="Open ${esc(r.symbol)} on TradingView">${esc(r.symbol)}</a>`;
    // a price older than its limit (gexsys/freshness.py) is marked like one that could not refresh, with its age
    const old = r.time ? overAge(Date.parse(r.time), "stocks") : "", st = r.stale || !!old;
    const stT = r.stale ? "Could not refresh: last known price" : old ? `Price from ${tmET(Date.parse(r.time))} ET, ${old}` : "";
    return `<tr class="${ch ? "clk" : ""}${st ? " stale" : ""}"${ch ? ` data-sym="${esc(r.symbol)}" role="button" tabindex="0" title="${stT ? esc(stT) + " · " : ""}Click for ${esc(r.symbol)}'s chart"` : stT ? ` title="${esc(stT)}"` : ""}><td title="${esc(r.name)}">${sym}${ch ? '<svg class="scr-ic" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 13h12M4 10l3-3 2 2 4-5"/></svg>' : ""}</td>
      <td>${spark(r.spark)}</td>
      <td class="m">${num(r.price, 2)}</td>
      <td class="m ${cls(r.pct)}">${signed(r.pct, 2)}%</td>
      <td class="m ${r.ext ? cls(r.ext.pct) : ""}"${r.ext ? ` title="${esc(extAt(r.ext))}"` : ` title="No pre-market or after-hours trade"`}>${r.ext ? `<span class="drv-tag">${r.ext.session === "pre" ? "PRE" : "AH"}</span>${signed(r.ext.pct, 2)}%` : "-"}</td>
      <td class="m">${num(r["w_" + k], 2)}%</td>
      <td class="m drv-imp ${cls(v)}">${v == null ? "-" : signed(v, 1)}</td>
      <td class="m${r.rel_volume >= 1.5 ? " hot" : ""}">${r.rel_volume == null ? "-" : num(r.rel_volume, 1) + "×"}</td>
      <td class="m${earnSoon(r.earnings) ? " hot" : ""}${r.earnings && r.earnings.date < todayET ? " c-ink3" : ""}">${earnCell(r, todayET)}</td></tr>`; }).join("");
  const when = tmET(Date.parse(scr.prices_asof || scr.fetched));
  const wd = scr.weights_asof ? new Date(scr.weights_asof).toLocaleDateString("en-US", {...ET, month: "short", day: "numeric"}) : "?";
  const scrOld = scr.prices_asof ? overAge(Date.parse(scr.prices_asof), "stocks") : "";
  const nOld = rows.filter(r => r.time && overAge(Date.parse(r.time), "stocks")).length;
  $("scrSub").textContent = `${rows.length} biggest ${market === "ES" ? "S&P 500" : "Nasdaq-100"} weights · newest price ${when} ET${scrOld ? ` (${scrOld})` : nOld ? ` (${nOld} older than ${ageLimit("stocks")} minutes, marked)` : ""}${scr.refreshing ? " (updating)" : ""} · weights ${wd} · click a stock for its chart`;
  [...$("drvRows").querySelectorAll("tr[data-sym]")].forEach(tr => tr.onclick = () => openStockChart(tr.dataset.sym));
}

// ---------- screener: a chart for each of the top 15 drivers, from the bars the screener already downloads
let scCharts = null, scSym = "", scRange = store.get("gex.scrange", "intraday"), scChart = null, scSeries = null, scPrev = null;
// unix seconds -> the same wall-clock time in New York, as the chart's (UTC) time, so the axis reads ET
function chartTimeET(t){
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {...ET, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit"})
    .formatToParts(new Date(t * 1000)).map(x => [x.type, x.value]));
  return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour % 24, +p.minute, +p.second) / 1000;
}
async function openStockChart(sym){
  scSym = sym; dlgShow("scChart", true); $("scMsg").hidden = false; $("scMsg").textContent = "…";
  let c = null;
  try {
    if(STATIC){ scCharts = scCharts || await (await fetchFresh("data/screener-charts.json")).json(); c = scCharts[sym]; }
    else c = await (await fetchFresh(`/api/screener/chart?symbol=${encodeURIComponent(sym)}`)).json();
  } catch(e){ if(sym === scSym) $("scMsg").textContent = offline(e); return; }
  if(!(await needCharts())){ if(sym === scSym) $("scMsg").textContent = LC_FAIL; return; }
  if(sym !== scSym) return;                              // another stock was clicked while this one loaded
  if(!c || !c.symbol){ $("scMsg").textContent = "No chart data for this stock yet."; return; }
  renderStockChart(c);
}
function renderStockChart(c){
  const LC = window.LightweightCharts, k = market === "ES" ? "es" : "nq", r = ((scr && scr.stocks) || []).find(x => x.symbol === c.symbol) || {};
  $("scTitle").textContent = `${c.symbol} · ${c.name}`;
  $("scTv").href = `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(c.symbol.replace("-", "."))}`;
  const cls = x => x > 0 ? "good" : x < 0 ? "bad" : "";
  $("scInfo").innerHTML = `<b class="m">${num(r.price, 2)}</b><span class="m ${cls(r.pct)}">${r.pct == null ? "" : signed(r.pct, 2) + "%"}</span>`
    + (r.ext ? `<span class="m ${cls(r.ext.pct)}"><span class="drv-tag">${r.ext.session === "pre" ? "PRE" : "AH"}</span>${signed(r.ext.pct, 2)}%</span>` : "")
    + (r["w_" + k] ? `<span>${num(r["w_" + k], 2)}% of the ${market === "ES" ? "S&P 500" : "Nasdaq-100"}</span>` : "")
    + (r["pts_" + k] != null ? `<span class="m ${cls(r["pts_" + k])}">${signed(r["pts_" + k], 1)} ${market} pts</span>` : "")
    + (r.earnings ? `<span>earnings ${esc(earnTxt(r.earnings))}</span>` : "");
  $("scTf").innerHTML = [["intraday", "Last session · 5m"], ["daily", "3 months · daily"]].map(([v, t]) => `<button role="tab" aria-selected="${scRange === v}" data-k="${v}">${t}</button>`).join("");
  [...$("scTf").children].forEach(b => b.onclick = () => { scRange = b.dataset.k; store.set("gex.scrange", scRange); renderStockChart(c); });
  if(!LC){ $("scMsg").textContent = LC_FAIL; return; }
  const bars = (scRange === "daily" ? c.daily : c.intraday) || [];
  if(!bars.length){ $("scMsg").hidden = false; $("scMsg").textContent = scRange === "daily" ? "No daily bars yet." : "No bars today yet (they start with the pre-market)."; return; }
  $("scMsg").hidden = true;
  const tl = bars[bars.length - 1][0] * 1000;
  const tDay = new Date(tl).toLocaleDateString("en-US", {...ET, weekday: "short", month: "short", day: "numeric"});
  $("scInfo").insertAdjacentHTML("beforeend", `<span class="dim">as of ${esc(scRange === "daily" ? tDay : tDay + ", " + etTime(tl) + " ET")}</span>`);
  if(!scChart){
    // the bars carry New York wall-clock time as UTC (chartTimeET), so the labels read them in UTC, 12-hour
    const u12 = new Intl.DateTimeFormat("en-US", {timeZone: "UTC", hour: "numeric", minute: "2-digit"}),
      uDay = new Intl.DateTimeFormat("en-US", {timeZone: "UTC", weekday: "short", month: "short", day: "numeric"});
    scChart = LC.createChart($("scBox"), Object.assign({autoSize: true}, hmColors()));
    scChart.applyOptions({localization: {timeFormatter: t => uDay.format(new Date(t * 1000)) + (scRange === "daily" ? "" : ", " + u12.format(new Date(t * 1000)) + " ET")},
      timeScale: {tickMarkFormatter: (t, type) => type < 3 ? null : u12.format(new Date(t * 1000))}});   // deep-merged: hmColors keeps its timeScale
    scSeries = scChart.addCandlestickSeries({borderVisible: false, priceLineVisible: true});
    $("scBox").appendChild($("scMsg"));
  } else scChart.applyOptions(hmColors());
  const up = chUp(), dn = chDn(), ext = `rgba(${cssVar("--fg-rgb")},.35)`, [s0, s1] = c.session || [];
  scSeries.applyOptions({upColor: up, downColor: dn, wickUpColor: up, wickDownColor: dn});
  // pre-market and after-hours candles in grey, so the cash session stands out
  scSeries.setData(bars.map(([t, o, h, l, cl]) => {
    const out = scRange === "intraday" && s0 && s1 && (t < s0 || t >= s1);
    return Object.assign({time: scRange === "daily" ? chartTimeET(t) - chartTimeET(t) % 86400 : chartTimeET(t), open: o, high: h, low: l, close: cl}, out ? {color: ext, wickColor: ext} : {});
  }));
  if(scPrev){ scSeries.removePriceLine(scPrev); scPrev = null; }
  if(scRange === "intraday" && c.prev) scPrev = scSeries.createPriceLine({price: c.prev, color: lcVar("--ink3"), lineStyle: LC.LineStyle.Dashed, lineWidth: 1, title: "prev close"});
  scChart.timeScale().applyOptions({timeVisible: scRange === "intraday", secondsVisible: false});
  // dragging the price axis turns auto-fit off for good; every new stock or range starts fitted to its own prices
  scSeries.priceScale().applyOptions({autoScale: true});
  scChart.timeScale().fitContent();
  $("scFoot").textContent = scRange === "intraday" ? "5-minute candles in ET, Yahoo Finance (delayed). Gray candles: pre-market and after-hours. Dashed line: the previous close."
    : "Daily candles for the last 3 months, Yahoo Finance.";
}
function closeStockChart(){ dlgShow("scChart", false); }
$("scClose").onclick = closeStockChart;
$("scChart").onclick = e => { if(e.target === $("scChart")) closeStockChart(); };
