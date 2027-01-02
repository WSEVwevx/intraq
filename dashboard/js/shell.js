// The frame around the pages: the list of pages and how one opens, the ticker with both markets, the market tape, the copy
// button, the look and the theme, the command line and the keyboard.

// ---------- the copy button, the phone's bottom bar, the swipe on the price
async function copyFrom(url, what){
  let text;
  try { text = (await (await fetchFresh(url)).text()).trim(); } catch(e){ toast(offline(e)); return; }
  if(!text){ toast("Nothing to copy yet - the first scheduled update hasn't happened."); return; }
  await copyText(text, `Copied ${what}. In TradingView: indicator settings > Levels payload > Ctrl+A, Ctrl+V > OK.`);
}
$("copyAll").onclick = () => copyFrom(pineUrl(""), "the scheduled update for NQ and ES");
// the phone's bottom bar: pages, search (the command bar over the top bar) and the paste
document.querySelectorAll("#botbar [data-p]").forEach(b => b.onclick = () => setPage(b.dataset.p));
$("bbCopy").onclick = () => $("copyAll").click();
$("bbSearch").onclick = () => { document.body.classList.add("cmd-open"); $("cmd").focus(); };
$("cmd").addEventListener("blur", () => setTimeout(() => document.body.classList.remove("cmd-open"), 150));
// a sideways swipe on the price (only there: never a table or the page row) switches NQ and ES; the buttons stay
(() => { let x0 = null, y0 = 0;
  $("lvHead").addEventListener("touchstart", e => { const t = e.touches[0]; x0 = t.clientX; y0 = t.clientY; }, {passive: true});
  $("lvHead").addEventListener("touchend", e => { if(x0 == null) return; const t = e.changedTouches[0], dx = t.clientX - x0, dy = t.clientY - y0; x0 = null;
    if(Math.abs(dx) >= 60 && Math.abs(dx) > 2 * Math.abs(dy)) setMarket(market === "NQ" ? "ES" : "NQ"); }, {passive: true});
})();

// ---------- pages: Levels | News
let page = "cockpit";                                  // always open on the Cockpit (owner, 9 Dec 2026)
try { localStorage.removeItem("gex.page"); } catch(e) {}
const VIEW_IDS = ["levels", "ladder", "heatmap", "cockpit", "screener", "bias", "track", "backtest", "quant", "strategies", "briefings", "news", "indicator", "library", "glossary", "health", "settings", "sandbox"];
// the backup chain is OCC open interest only: no traded volume, so the volume figures say why they are missing
const NO_VOLUME = "unavailable: OCC open interest has no volume";
// the Alpha Ledger: one tab in three parts. Its two pages keep their ids, so saved Sandbox tiles still find their cards
const LEDGER_PARTS = {record: "track", tests: "backtest", past: "backtest"};
let rcPart = "record";
document.querySelectorAll("#rcParts button").forEach(b => b.onclick = () => setPage(LEDGER_PARTS[b.dataset.r], b.dataset.r));
function setPage(p, part){
  if(EMBED && p !== EMBED.page){ if(TILE) TILE.open(p, EMBED.m); return; }      // a tile's link to a page opens it in the main window
  if(!VIEW_IDS.includes(p)) p = "levels";
  const rc = p === "track" || p === "backtest";
  if(rc) part = p === "track" ? "record" : part === "past" ? "past" : "tests";
  const turned = rc && part !== rcPart;
  if(rc) rcPart = part;
  if(p !== page || turned){ const ar = document.querySelector(".area"); if(ar) ar.scrollTop = 0; window.scrollTo(0, 0); }   // a new page opens at its top
  document.querySelectorAll("#pages button[data-p]").forEach(b => b.setAttribute("aria-selected", String(b.dataset.p === (rc ? "track" : p))));
  const tab = document.querySelector(`#pages button[data-p="${rc ? "track" : p}"]`), row = $("pages");   // on a phone the page row scrolls: keep the open page in view
  if(tab && row.scrollWidth > row.clientWidth) row.scrollLeft = Math.max(0, tab.offsetLeft - (row.clientWidth - tab.offsetWidth) / 2);
  const arriving = p !== page || $(p + "View").hidden;
  VIEW_IDS.forEach(v => { $(v + "View").hidden = v !== p; });
  $("rcParts").hidden = !rc;
  if(rc){
    document.querySelectorAll("#rcParts button").forEach(b => b.setAttribute("aria-selected", String(b.dataset.r === part)));
    if(p === "backtest" && !EMBED) $("backtestView").dataset.part = part;      // a tile shows its one card, whichever part it is in
  }
  if(arriving){ const vw = $(p + "View"); vw.classList.remove("view-enter"); void vw.offsetWidth; vw.classList.add("view-enter"); }
  page = p;
  if(p !== "levels") $("pagebar").style.minHeight = "";       // its reserved height is Levels' (settle)
  settle();
  $("pageTitle").textContent = pageName(p) || "Levels";
  $("tabs").hidden = $("status").hidden = NO_MARKET_PAGES.includes(p);
  $("density").hidden = $("phaseLab").hidden = p !== "levels";
  document.querySelectorAll("#botbar [data-p]").forEach(b => b.dataset.p === p ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  $("explain").classList.contains("open") && openExplain(pageHelp(p));
  if(p === "briefings") pageLoad(p, loadBriefings(), data && loadLevelHistory());
  if(p === "news"){ renderNews(); pageLoad(p, loadMacro()); }
  if(p === "indicator") pageLoad(p, loadIndicator());
  if(p === "backtest") pageLoad(p, loadPastes(), loadArchive(), loadStudies(), ...(STATIC ? [loadVix()] : []));
  if(p === "settings" && !STATIC) obLook();
  if(p === "library") renderLibrary();
  if(p === "glossary") renderGlossary();
  if(p === "track") pageLoad(p, loadTrack());
  if(p === "quant") pageLoad(p, loadQuant(), lwOpen());
  if(p === "strategies") pageLoad(p, lwOpen());
  if(p === "health") { if(sources) renderSources(); pageLoad(p, sources ? loadSources() && null : loadSources(), loadMathCheck(), loadAbout()); }      // the list from the start of the page stands at once
  if(p === "screener") pageLoad(p, loadScreener());
  if(p === "bias") pageLoad(p, loadLedger(), loadLevelHistory());
  if(p === "heatmap" && window.__hmOpen) pageLoad(p, window.__hmOpen());
  if(p === "cockpit"){ CKC.reset(); ckComing = loadCockpit(); pageLoad(p, ckComing); }
  if(p === "sandbox") sbxOpen();
  if(!NO_MARKET_PAGES.includes(p) && data) render();
  $("explainTab").title = "Explain this page (X)";
}
document.querySelectorAll("#pages button[data-p]").forEach(b => b.onclick = () => setPage(b.dataset.p));

// ---------- the list of pages, and the price in the units of the market shown

// =====================================================================================================
// Terminal: pages, ticker, clock, command line, keyboard, explain drawer, and the pro modules
// (live table, track record, library)
// =====================================================================================================
const PAGES = [
  ["levels", "Levels", "LVL"], ["ladder", "Live table", "LIVE"], ["heatmap", "Heatmap", "HEAT"], ["screener", "Screener", "SCRN"],
  ["bias", "Bias", "BIAS"], ["track", "Alpha Ledger", "LDGR"], ["briefings", "Briefings", "BRF"], ["news", "News", "NEWS"], ["indicator", "Indicator", "IND"],
  ["library", "Library", "LIB"], ["glossary", "Glossary", "GLOS"], ["health", "Data health", "DATA"],
  ["quant", "Quant", "QNT"], ["cockpit", "Cockpit", "CKPT"], ["settings", "Settings", "SET"], ["strategies", "Pro strategies", "PRO"], ["sandbox", "Sandbox", "SBX"]];          // last, so number keys 1-9, 0 keep opening the same pages as before it existed
const pageName = p => (PAGES.find(x => x[0] === (p === "backtest" ? "track" : p)) || ["", ""])[1];      // the Alpha Ledger holds both
const NO_MARKET_PAGES = ["news", "indicator", "briefings", "library", "glossary", "track", "backtest", "health", "sandbox"];   // the Sandbox: each tile has its own
const pickP = v => v && typeof v === "object" ? v.price : v;
const curW = (mk = market) => data && (data.workers.find(x => x.market === mk && x.result) || data.workers.find(x => x.market === mk));

// ---------- ticker: both markets, always visible
function renderTicker(){
  if(!data) return;
  const cells = data.workers.filter(w => w.result).map(w => {
    const s = w.result.summary, L = w.result.mapped || s, em = (L.extras || {}).expected_move || {};
    const ref = L.futures_equiv_of_ref ?? s.ref_price, emd = em.daily_points_fut ?? em.daily_points;
    const rg = {POSITIVE: "+GAMMA", NEGATIVE: "-GAMMA", INDETERMINATE: "NO CLEAR"}[s.regime] || "-";
    const q = ckNowPx(w.market, w.result);
    return `<div class="tk${w.market === market ? " on" : ""}" data-m="${esc(w.market)}" title="Switch to ${esc(w.market)} (${w.market === "NQ" ? "N" : "E"})">
      <span class="sym">${esc(w.market)}</span><span class="px" data-px="${esc(w.market)}" title="${esc(q && q.live ? ckLiveTip(w.market) : q ? `${q.src}, ${ckAtTxt(q)} ET` : `The price of the calculation at ${tmET(Date.parse(s.asof))} ET`)}">${q ? ckPxTxt(w.market, q) : num(ref)}</span><span class="rg ${esc(s.regime)}" title="${esc(regWord(s.regime))}">${rg}</span>
      <span><em>ZG</em> <b>${num(pickP(L.zero_gamma), 0)}</b></span><span><em>CW</em> <b class="c-pos">${num(pickP(L.call_wall), 0)}</b></span>
      <span><em>PW</em> <b class="c-neg">${num(pickP(L.put_wall), 0)}</b></span><span title="${esc(`Expected move ${emDay(em)}, 1σ${emWindow(em) ? " · " + emWindow(em) : ""}`)}"><em>EM</em> <b>±${num(emd, 0)}</b></span>
      <span class="tk-net"><em>NET</em> <b class="${s.net >= 0 ? "c-pos" : "c-neg"}">${money(s.net)}</b></span></div>`;
  }).join("");
  $("ticker").innerHTML = cells;          // data source, age and next paste are on each market page's header
  [...$("ticker").querySelectorAll(".tk[data-m]")].forEach(el => el.onclick = () => setMarket(el.dataset.m));
}
function setMarket(m){
  if(m !== market) ckReplay = null;                   // before the drawing: a past time of the market before has no price of this one, and the banner lost its map for a moment
  market = m; store.set("gex.market", m);
  // the per-page market toggles follow the site's switch (each page's own toggle can still pick another, or All)
  trkM = btM = stM = m; store.set("gex.trkm", m); store.set("gex.btm", m); store.set("gex.stm", m);
  render();
  if(trk && page === "track") renderTrack();          // a closed page redraws when it is opened (setPage)
  if(studies && page === "backtest") renderStudies();
  if(page === "quant"){ loadQuant(); lwOpen(); }
  if(page === "strategies") lwOpen();
}
// ---------- light / dark mode (the page sets the saved theme before it paints; see index.html)
// the look of the whole site (owner, 9 Dec 2026): Holo terminal (default), Classic, Gamma field, σ-space, Rose, Quiet, Blueprint or Salmon, on <html data-ui>
// the chart's own settings (Settings > Chart, owner 11 Dec 2026): empty means the look's colour; saved in this browser
const CHART_DEF = {up: "", down: "", bg: "", vwap: "", grid: "faint"};
let chartSet = (() => { try { return Object.assign({}, CHART_DEF, JSON.parse(store.get("gex.chart", "{}"))); } catch(e){ return {...CHART_DEF}; } })();
const chUp = () => chartSet.up || lcVar("--good"), chDn = () => chartSet.down || lcVar("--bad");
const chBg = () => chartSet.bg || lcVar("--panel"), chVw = () => chartSet.vwap || lcVar("--warn");
const UI_LOOKS = ["holo", "classic", "field", "space", "rose", "quiet", "blueprint", "salmon"];
function setUi(u){
  if(!UI_LOOKS.includes(u)) u = "holo";
  document.documentElement.dataset.ui = u; store.set("gex.ui", u); uiMark(); repaint();
  if(heights()){ reserve(); settle(); }            // some looks have heights of their own (OWN_H)
  if(page === "library") renderLibrary();          // a lesson in a Sandbox tile names the colour of puts (hueWord)
}
// what does not take a changed look or theme by itself: the charts are painted, the Chart settings and the title bar hold a copy of a colour
function repaint(){
  if(window.__hmTheme) window.__hmTheme();
  if(window.__chartMark) window.__chartMark();
  // the window's title bar takes the page's own background (the app window and phones colour it from this)
  const tc = document.querySelector('meta[name="theme-color"]');
  if(tc) tc.content = hexOf(getComputedStyle(document.body).backgroundColor);
}
// each look's preview in Settings: two small Cockpit cards drawn in that look (CSS only, so it follows the theme)
document.querySelectorAll(".ui-sw").forEach(s => { s.innerHTML = `<i class="pv-c"><i class="pv-h">Regime</i><i class="pv-n neg">−γ negative</i><i class="pv-bar"></i></i>`
  + `<i class="pv-c"><i class="pv-h"><i class="sg">σ</i> to flip</i><i class="pv-n">−0.82σ</i><i class="pv-h">example</i></i>`; });   // fits 89 px in Holo's capitals at 1366 (sweep L2)
function uiMark(){
  const u = document.documentElement.dataset.ui, th = document.documentElement.dataset.theme;
  document.querySelectorAll("#uiOpts [data-ui]").forEach(b => { b.setAttribute("aria-checked", String(b.dataset.ui === u)); b.tabIndex = b.dataset.ui === u ? 0 : -1; });
  document.querySelectorAll("#thOpts [data-th]").forEach(b => { b.setAttribute("aria-checked", String(b.dataset.th === th)); b.tabIndex = b.dataset.th === th ? 0 : -1; });
}
function radioKeys(box, pick){                       // arrow keys move the choice, as in any radio group
  box.addEventListener("keydown", e => {
    if(!/^Arrow/.test(e.key)) return; e.preventDefault();
    const bs = [...box.querySelectorAll("[role=radio]")], i = bs.indexOf(document.activeElement), d = /Right|Down/.test(e.key) ? 1 : -1;
    const n = bs[(i + d + bs.length) % bs.length]; pick(n); n.focus();
  });
}
function setTheme(t){
  document.documentElement.dataset.theme = t; store.set("gex.theme", t); uiMark();
  $("themeBtn").title = `Switch to ${t === "light" ? "dark" : "light"} mode (T)`;
  repaint();
}
// any CSS colour (the tokens are oklch) as #rrggbb, which every title bar reads. The canvas is kept in memory, not on the graphics card:
// reading 15 pixels back from there held up the first price by 0.3 s (29 Dec 2026)
const HEX_PX = document.createElement("canvas").getContext("2d", {willReadFrequently: true}), HEX_OF = new Map();
function hexOf(css){
  if(!HEX_OF.has(css)) try {
    HEX_PX.clearRect(0, 0, 1, 1); HEX_PX.fillStyle = "#000"; HEX_PX.fillStyle = css; HEX_PX.fillRect(0, 0, 1, 1);
    HEX_OF.set(css, "#" + [...HEX_PX.getImageData(0, 0, 1, 1).data.slice(0, 3)].map(v => v.toString(16).padStart(2, "0")).join(""));
  } catch(e) { return css; }
  return HEX_OF.get(css);
}
function chartSetApply(){
  store.set("gex.chart", JSON.stringify(chartSet));
  if(window.__hmTheme) window.__hmTheme();
  if($("cockpitView") && !$("cockpitView").hidden) renderCockpit();
}
function chartSetMark(){
  for(const k of ["up", "down", "bg", "vwap"]){ const el = $("chs-" + k); if(el) el.value = hexOf(k === "up" ? chUp() : k === "down" ? chDn() : k === "bg" ? chBg() : chVw()); }
  const gs = $("chs-grid"); if(gs) gs.value = chartSet.grid;
}
for(const k of ["up", "down", "bg", "vwap"]){ const el = $("chs-" + k); if(el) el.addEventListener("input", () => { chartSet[k] = el.value; chartSetApply(); }); }
if($("chs-grid")) $("chs-grid").onchange = () => { chartSet.grid = $("chs-grid").value; chartSetApply(); };
if($("chs-reset")) $("chs-reset").onclick = () => { chartSet = {...CHART_DEF}; chartSetApply(); chartSetMark(); };
$("themeBtn").onclick = () => setTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light");
setTheme(document.documentElement.dataset.theme === "light" ? "light" : "dark");

// ---------- command line
const openDev = () => window.open("/dev", "intraq-dev");             // this PC only: gexpro/dev.py
const COMMANDS = [
  ...PAGES.map(([p, name, code]) => ({code, desc: `Open ${name}`, run: () => setPage(p)})),
  {code: "NQ", desc: "Switch to NQ", run: () => setMarket("NQ")}, {code: "ES", desc: "Switch to ES", run: () => setMarket("ES")},
  {code: "COPY", desc: "Copy the TradingView paste (NQ + ES)", run: () => $("copyAll").click()},
  {code: "COPYNQ", desc: "Copy the NQ paste only", run: () => copyFrom(pineUrl("NQ"), "the scheduled update for NQ")},
  {code: "COPYES", desc: "Copy the ES paste only", run: () => copyFrom(pineUrl("ES"), "the scheduled update for ES")},
  {code: "CODE", desc: "Copy the indicator's source code", run: async () => { if(!ind) await loadIndicator(); copyCode(); }},
  {code: "EXPLAIN", desc: "Explain this page", run: () => openExplain(pageHelp(page))},
  {code: "REFRESH", desc: "Reload all data now", run: () => { load(); loadNews(); loadPosts(); toast("Refreshing data..."); }},
  {code: "HELP", desc: "Keyboard shortcuts", run: () => showKeys(true)},
  {code: "NOTES", desc: "Show or hide the notes under numbers", run: () => $("notesBtn").click()},
  {code: "LIGHT", desc: "Light mode", run: () => setTheme("light")}, {code: "DARK", desc: "Dark (night) mode", run: () => setTheme("dark")},
  {code: "LEARN", desc: "Start the beginner course", run: () => openLesson(LIB.lessons[0].id)},
  {code: "GLOSSARY", desc: "Open the A-Z glossary", run: () => setPage("glossary")},
  {code: "TRK", desc: "Alpha Ledger, Live record: each session's levels graded after the close (was Track record)", run: () => setPage("track")},
  {code: "BT", desc: "Alpha Ledger, Edge tests: do the levels beat random ones (was Backtesting)", run: () => setPage("backtest")},
  {code: "PASTES", desc: "Alpha Ledger, Past levels: any day's 9:30 AM New York levels, ready to paste", run: () => showPastes()},
  {code: "WIRES", desc: "Data health, Patch bay: every provider, every page and the wires between", run: () => { setPage("health"); hlShow("board"); }},
  {code: "SET", desc: "Settings: the look of the site (Holo terminal, Classic, Gamma field, σ-space, Rose, Quiet, Blueprint, Salmon) and the theme", run: () => setPage("settings")},
  {code: "ALERTS", desc: "Settings: sound and pop-up alerts for the regime, levels, big news and stopped data", run: () => { setPage("settings"); $("alRows").closest("section").scrollIntoView({block: "center"}); }},
  ...(STATIC ? [] : [{code: "LEVEL2", desc: "Settings: level 2, the orders waiting beside the price and round the level bubbles (connect or disconnect moomoo)", run: () => { setPage("settings"); $("obCard").scrollIntoView({block: "center"}); }}]),
  {code: "COCKPIT", desc: "Open the Cockpit: the session on one screen", run: () => setPage("cockpit")},
  {code: "QUANT", desc: "Open the Quant desk: implied vs realized, the vol forecast, the shape of returns", run: () => setPage("quant")},
  {code: "HEAVY", desc: "Pro strategies: the heaviest line of all expiries, what price did there, and the trial's count", run: () => setPage("strategies")},
  {code: "DIRECTOR", desc: "Cockpit: Director in the chart's place, the day filmed close on what matters now (V)", run: () => ckSetView("director")},
  {code: "RECORD", desc: "Cockpit: every visit of price to a level since the reopen, and what is recorded of each level", run: () => { ckSetView("director"); drRecord(true); }},
  ...(STATIC ? [] : [{code: "BUBBLES", desc: "Cockpit: level bubbles on or off: what traded each time price came to a level, and the orders that waited there (B: the newest one's card)", run: () => { if(page !== "cockpit") setPage("cockpit"); lbSet(!lbShown, true); }}]),
  {code: "PRICE", desc: "Cockpit: the regular price chart in Director's place (V)", run: () => ckSetView("chart")},
  {code: "TELESCOPE", desc: "Cockpit: the last minutes, the hours before and the day before in one picture, the levels through all three (V)", run: () => ckSetView("telescope")},
  {code: "AUCTION", desc: "Cockpit: value area, most traded price, first hour, what traded at each price, and heavy trading at new lows and highs (V)", run: () => ckSetView("auction")},
  {code: "TANDEM", desc: "Cockpit: NQ and ES on one clock, each as a share of its own expected move, with the estimated CVD and SMT marks (V)", run: () => ckSetView("tandem")},
  {code: "LINES", desc: "Cockpit, Tandem: NQ and ES as two lines on one scale, and back to candles", run: () => tdShow(tdOn() && tdKind === "lines" ? "candles" : "lines")},
  ...["1M", "2M", "3M", "5M", "15M"].map(c => ({code: c, desc: `Cockpit: ${c.slice(0, -1)}-minute candles${c === "1M" || c === "5M" ? ", in Director too" : ", on the price chart"}`, run: () => ckSetTf(c.toLowerCase())})),
  {code: "IF", desc: "Cockpit: if price goes there, what the modeled hedging would do at any price (arrow keys)", run: () => { if(ckMode === "mc") ckSetMode("mc"); if(page !== "cockpit") setPage("cockpit"); const el = $("ckGo"); if(!el) return toast("No curve here: it is not saved for past times"); el.scrollIntoView({block: "nearest"}); el.focus(); ckGoTo(ckGoPx, true); }},
  {code: "GHOSTS", desc: "Cockpit, today against the sessions before: a big day or a small one, by the move options had priced", run: () => { ckSetMode(ckMode); $("ckGho").closest("section").scrollIntoView({block: "center"}); }},
  {code: "FOCUS", desc: "Cockpit focus: the chart, the three nearest levels, the regime and the price (F)", run: () => ckSetMode("focus")},
  {code: "MC", desc: "Cockpit mission control: NQ and ES side by side (M)", run: () => ckSetMode("mc")},
  {code: "GLANCE", desc: "Levels at a glance: price, key levels, plan, map", run: () => { setDensity("glance"); setPage("levels"); }},
  {code: "WORK", desc: "Levels: today's full screen", run: () => { setDensity("work"); setPage("levels"); }},
  {code: "STUDY", desc: "Levels with history and every number open", run: () => { setDensity("study"); setPage("levels"); }},
  ...(STATIC ? [] : [{code: "DEV", desc: "Developer dashboard: how this copy runs, and the ideas and new looks to mark", run: openDev}]),
];
// the command bar also finds today's levels (the same prices as Levels, in the same units) and every glossary term
const CMD_LEVELS = [["CW", "Call wall", s => pickP(s.call_wall)], ["PW", "Put wall", s => pickP(s.put_wall)], ["ZG", "Zero gamma", s => pickP(s.zero_gamma)],
  ["AG", "Abs gamma", s => pickP(s.abs_gamma)], ["C1", "C1, first expiry", (s, lv) => lv.C1], ["P1", "P1, first expiry", (s, lv) => lv.P1],
  ["AB1", "Ab1, first expiry", (s, lv) => lv.Ab1], ["FLIP", "", (s, lv) => lv.flip]];
function cmdLevels(){
  const w = curW(), r = w && w.result; if(!r) return [];
  const s = r.mapped || r.summary, lv = (r.session && r.session.levels) || {};
  return CMD_LEVELS.map(([code, nm, get]) => { const v = get(s, lv), name = nm || flipName(Date.now(), (s.extras || {}).nearest) + ", first expiry";
    return {code, kind: "Level", desc: v == null ? `${market} ${name}: unavailable (Levels says why)` : `${market} ${name} ${num(v, 2)}`,
      run: () => { setPage("levels"); const el = $("lvMap"); if(el) el.scrollIntoView({block: "center"}); }}; });
}
const cmdTerms = () => LIB.glossary.map(([t, d]) => ({code: t, kind: "Term", desc: d, run: () => openGlossary(t)}));
// ranking: an exact or starting code, a level named in words, a word in a description, then terms; at most 12, terms from 2 letters
function cmdSearch(q, pool){
  q = q.trim().toLowerCase();
  if(!q) return pool.filter(c => !c.kind);
  const score = c => { const code = c.code.toLowerCase(), desc = c.desc.toLowerCase();
    if(code === q) return 0; if(code.startsWith(q)) return 1; if(new RegExp("\\b" + q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).test(desc)) return 2;
    return desc.includes(q) || code.includes(q) ? 3 : 9; };
  const rank = c => { const s = score(c); return c.kind === "Level" && s === 2 ? .4 : s + (c.kind === "Term" ? .5 : 0); };   // a level named in words beats the term of that name
  return pool.filter(c => (c.kind !== "Term" || q.length >= 2) && score(c) < 9).map((c, i) => [rank(c), i, c])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, 12).map(x => x[2]);
}
let cmdSel = 0;
function cmdMatches(q){ return cmdSearch(q, [...COMMANDS, ...cmdLevels(), ...cmdTerms()]); }
function renderCmdList(){
  const ms = cmdMatches($("cmd").value), list = $("cmdList"), box = $("cmd");
  if(document.activeElement !== box){ list.hidden = true; box.setAttribute("aria-expanded", "false"); return; }
  cmdSel = Math.min(cmdSel, Math.max(0, ms.length - 1));
  list.innerHTML = ms.map((c, i) => `<div class="${i === cmdSel ? "on" : ""}" data-i="${i}" id="cmdOpt${i}" role="option" aria-selected="${i === cmdSel}"><b>${esc(c.kind === "Term" ? "TERM" : c.code)}</b><span>${c.kind === "Term" ? `<em>${esc(c.code)}</em> ` : ""}${esc(c.desc)}</span><span>${c.kind || "↵"}</span></div>`).join("")
    || `<div role="option" aria-disabled="true"><b>?</b><span>Nothing found. Try a page (LIVE), a level (CW) or a term (gamma)</span><span></span></div>`;
  list.hidden = false; box.setAttribute("aria-expanded", "true");
  box.setAttribute("aria-activedescendant", ms.length ? "cmdOpt" + cmdSel : "");
  [...list.querySelectorAll("[data-i]")].forEach(el => el.onmousedown = e => { e.preventDefault(); runCmd(ms[Number(el.dataset.i)]); });
  const on = list.querySelector(".on"); if(on) on.scrollIntoView({block: "nearest"});
}
function runCmd(c){ if(!c) return; $("cmd").value = ""; $("cmd").blur(); $("cmdList").hidden = true; document.body.classList.remove("cmd-open"); c.run(); }
$("cmd").addEventListener("input", () => { cmdSel = 0; renderCmdList(); });
$("cmd").addEventListener("focus", renderCmdList);
$("cmd").addEventListener("blur", () => setTimeout(() => { $("cmdList").hidden = true; }, 120));
$("cmd").addEventListener("keydown", e => {
  const ms = cmdMatches($("cmd").value);
  if(e.key === "ArrowDown"){ cmdSel = Math.min(ms.length - 1, cmdSel + 1); renderCmdList(); e.preventDefault(); }
  else if(e.key === "ArrowUp"){ cmdSel = Math.max(0, cmdSel - 1); renderCmdList(); e.preventDefault(); }
  else if(e.key === "Enter"){ runCmd(ms[cmdSel]); e.preventDefault(); }          // an exact code ranks first
  else if(e.key === "Escape"){ $("cmd").value = ""; $("cmd").blur(); document.body.classList.remove("cmd-open"); $("cmd").setAttribute("aria-expanded", "false"); }
});

// ---------- keyboard
const KEYS = [["/  or  Ctrl+K", "Search pages, levels, terms and commands"], ["1 - 9, 0", "Pages (Levels, Live table, Heatmap, Screener, Bias, Alpha Ledger, Briefings, News, Indicator, Library); GLOS opens the Glossary"],
  ["N  /  E", "Switch to NQ / ES"], ["X", "Explain this page"], ["T", "Light / dark mode"], ["D", "Notes under numbers on / off"], ["C", "Copy the TradingView paste"], ["V", "Cockpit: Director, the price chart, Telescope, Auction, Tandem"], ...(STATIC ? [] : [["B", "Cockpit: the newest level bubble's card, again: the one before it"]]), ["←  →", "Director: the picture before, the one after"], ["F", "Cockpit: focus (the chart, the three nearest levels, the regime and the price)"], ["M", "Cockpit: mission control (NQ and ES side by side, 1366 px and up)"], ["?", "This list"], ["Esc", "Close panels"]];
// a dialog takes the focus when it opens (its close button) and gives it back to what opened it when it closes
var dlgFrom = null;
function dlgShow(id, on){
  const el = $(id);
  if(on){ if(el.hidden) dlgFrom = document.activeElement; el.hidden = false; const c = el.querySelector(".ex-close"); if(c && !el.contains(document.activeElement)) c.focus(); }
  else if(!el.hidden){ el.hidden = true; if(dlgFrom && dlgFrom.isConnected && dlgFrom.focus) dlgFrom.focus(); dlgFrom = null; }
}
function showKeys(on){ dlgShow("keys", on); if(on) $("keysGrid").innerHTML = KEYS.map(([k, d]) => `<kbd>${esc(k)}</kbd><span>${esc(d)}</span>`).join(""); }
$("keysBtn").onclick = () => showKeys(true);
// one-line notes under the numbers: off by default for a clean screen; the Explain panel has the full text
function setNotes(on){ document.body.classList.toggle("notes", on); $("notesBtn").setAttribute("aria-pressed", String(on)); store.set("gex.notes", on ? "1" : "0"); }
$("notesBtn").onclick = () => setNotes(!document.body.classList.contains("notes"));
setNotes(store.get("gex.notes", "0") === "1");
document.querySelectorAll("#uiOpts [data-ui]").forEach(b => b.onclick = () => setUi(b.dataset.ui));
document.querySelectorAll("#thOpts [data-th]").forEach(b => b.onclick = () => setTheme(b.dataset.th));
radioKeys($("uiOpts"), b => setUi(b.dataset.ui)); radioKeys($("thOpts"), b => setTheme(b.dataset.th));
uiMark();
$("keysClose").onclick = () => showKeys(false);
$("keys").onclick = e => { if(e.target === $("keys")) showKeys(false); };
// rows and posts that open on a click also open with Enter or Space
document.addEventListener("keydown", e => {
  if((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches('[role="button"][tabindex]')){ e.preventDefault(); e.target.click(); }
});
function onKeys(e){
  const typing = /INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || "");
  if((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)){ e.preventDefault(); $("cmd").focus(); return; }
  if(e.key === "Escape"){ showKeys(false); closeExplain(); dlgShow("copyBox", false); closeStockChart(); sbxEscape(); lbHide(); return; }
  if(typing || e.ctrlKey || e.metaKey || e.altKey) return;
  const n = e.key === "0" ? 10 : Number(e.key);
  if(n >= 1 && n <= PAGES.length) setPage(PAGES[n - 1][0]);
  else if(e.key === "n" || e.key === "N") setMarket("NQ");
  else if(e.key === "e" || e.key === "E") setMarket("ES");
  else if(e.key === "x" || e.key === "X") $("explainTab").click();
  else if(e.key === "t" || e.key === "T") $("themeBtn").click();
  else if(e.key === "d" || e.key === "D") $("notesBtn").click();
  else if(e.key === "c" || e.key === "C") $("copyAll").click();
  else if((e.key === "f" || e.key === "F") && page === "cockpit") ckSetMode("focus");
  else if((e.key === "m" || e.key === "M") && page === "cockpit") ckSetMode("mc");
  else if((e.key === "v" || e.key === "V") && page === "cockpit") ckSetView();
  else if((e.key === "b" || e.key === "B") && page === "cockpit" && !STATIC) lbStep();
  else if((e.key === "ArrowLeft" || e.key === "ArrowRight") && page === "cockpit" && ckOn() && !e.defaultPrevented){ e.preventDefault(); drStep(e.key === "ArrowLeft" ? -1 : 1); }
  else if(e.key === "?") showKeys(true);
}
document.addEventListener("keydown", e => {
  if(!EMBED) return onKeys(e);
  // a tile: Escape closes what is open inside it; the site's shortcuts go to the main window
  if(e.key === "Escape"){ dlgShow("copyBox", false); closeStockChart(); }
  const typing = /INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || "");
  if(typing && e.key !== "Escape") return;
  if((e.key === "k" && (e.ctrlKey || e.metaKey)) || e.key === "/") e.preventDefault();
  if(TILE) TILE.key({key: e.key, ctrlKey: e.ctrlKey, metaKey: e.metaKey, altKey: e.altKey});
});

// ---------- market tape: real quotes (Yahoo, exchange data delayed), scrolling across the top. NQ and ES run at the page's own
// price: the live one while there is one, set against Yahoo's close before
let quotes = null;
async function loadQuotes(){
  try { quotes = await okJson(await fetchFresh(API.quotes)); } catch(e){ return; }
  renderTape();
  renderTicker();
}
// from the futures' open at 6 PM ET to midnight Yahoo still measures from the close before the last one: no change is shown then (30 Dec 2026: -0.9% where -0.1% was right)
const tapeEve = t => etDay(new Date(+new Date(t) + 216e5)) !== etDay(new Date(t));
const tapeNow = q => { const x = q.kind === "future" && q.prev > 0 ? ckLive(q.label) : null; if(q.kind === "future" && (tapeEve(q.time) || x && tapeEve(x.t))) return {...q, ...(x ? {price: x.price, stale: false, live: x} : {}), change: null, pct: null, eve: true}; return x ? {...q, price: x.price, change: x.price - q.prev, pct: (x.price / q.prev - 1) * 100, stale: false, live: x} : q; };
function tapeTxt(q){
  const still = (q.kind === "future" || q.label === "DXY") && noChange(q) && !q.live && !q.eve;
  const pc = q.pct == null || still ? null : Math.round(q.pct * 100) / 100, up = pc > 0, dn = pc < 0;
  const when = q.live ? ckAtTxt(q.live) : new Date(q.time).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  // like a trading desk tape: $ on every price, whole dollars from 1,000 up, cents below
  return {px: q.kind === "yield" ? num(q.price, 2) + "%" : "$" + num(q.price, q.price >= 1000 ? 0 : 2), cls: up ? "up" : dn ? "dn" : "",
    chg: `${up ? "▲ " : dn ? "▼ " : ""}${pc == null ? "–" : (pc === 0 ? "+0.00" : signed(pc, 2)) + "%"}`,
    tip: `${q.symbol} · ${q.live ? q.live.src + "," : "last"} ${when} ET${q.stale ? " (could not refresh)" : ""}${still ? " · no change to show: Yahoo measures it from this same price, and the market has been shut since" : q.eve ? " · the day's change comes at 12:00 AM ET: until then Yahoo measures it from an older close" : pc == null ? " · change unavailable: Yahoo has no close for the day before" : ""}`};
}
function renderTape(){
  const qs = (quotes && quotes.quotes) || [];
  if(!qs.length){ $("mqTrack").innerHTML = ""; return; }
  const one = qs.map(tapeNow).map(q => {
    const x = tapeTxt(q);
    return `<span class="mq-i${q.stale ? " stale" : ""}" data-q="${esc(q.label)}" title="${esc(x.tip)}"><b>${esc(q.label)}</b><em>${x.px}</em><i class="${x.cls}">${x.chg}</i></span>`;
  }).join("");
  $("mqTrack").innerHTML = `<div class="mq-run">${one}</div><div class="mq-run" aria-hidden="true">${one}</div>`;
  $("mqTrack").style.setProperty("--mq-dur", Math.max(40, qs.length * 4.5) + "s");
}
// between two of those only NQ's and ES's own words change (with the live price), so the tape runs on
function tapeTick(){
  for(const q of ((quotes && quotes.quotes) || []).map(tapeNow).filter(q => q.live)){
    const x = tapeTxt(q);
    document.querySelectorAll(`#mqTrack [data-q="${q.label}"]`).forEach(e => { const [, px, chg] = e.children; if(px.textContent !== x.px) px.textContent = x.px; if(chg.textContent !== x.chg){ chg.textContent = x.chg; chg.className = x.cls; } e.title = x.tip; });
  }
}
