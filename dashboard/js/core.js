// What every page uses: text and numbers made safe for the page, where the data comes from (this PC's service or the hosted
// copy), the last good copy of each answer, card heights that never jump, motion, toasts and copying.
const $ = id => document.getElementById(id);
// a line that may wrap keeps each time in one piece: never "2:46:25" with its "AM ET" on the next line
const timesWhole = s => String(s).replace(/ (?=(AM|PM|ET)\b)/g, "\u00a0");
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
// links from outside feeds: web addresses only (a "javascript:" address would run as code when clicked)
const link = u => /^https?:[/][/]/i.test(String(u ?? "").trim()) ? esc(String(u).trim()) : "#";
const num = (x, d=2) => x == null || !isFinite(x) ? "-" : (num[d] || (num[d] = new Intl.NumberFormat("en-US",{minimumFractionDigits:d,maximumFractionDigits:d}))).format(x);   // one kept formatter per count of decimals: toLocaleString builds a new one each call (24 Dec 2026)
// an index level in futures, on the tick, the same on every page and on TradingView: from the index price as the paste holds it, to two decimals (gexsys/mapping.py futures_price)
const futPx = (p, f, o) => Math.round((Math.round(p * 100) / 100 * f + (o || 0)) * 4) / 4;
const money = x => x == null || !isFinite(x) ? "-" : (x<0?"-":"+") + "$" + (Math.abs(x)>=1e9 ? num(Math.abs(x)/1e9,2)+"B" : num(Math.abs(x)/1e6,0)+"M");
const signed = (x, d=2) => x == null || !isFinite(x) ? "" : (Math.abs(x) < 0.5 * 10 ** -d ? "" : x > 0 ? "+" : "-") + num(Math.abs(x), d);   // no "-0.00"
// price outside the prior-close band, in band widths (engine spot_sigma, decision 001 C1); "" while inside or unknown
// a saved regime value in the words every page uses (owner, 22 Dec 2026: a weak reading is grey "No clear regime")
const regWord = r => ({POSITIVE: "positive gamma", NEGATIVE: "negative gamma", INDETERMINATE: "no clear regime"})[r] || String(r || "").toLowerCase();
// why a side is or is not named (gexsys/regime.py): v = the reading's regime_vote; "" for a reading saved before the rule
const regWhy = (v, etf) => { if(!v || !v.version) return "";
  const p = Math.round(100 * v.strength);
  return v.why === "balanced" ? "calls and puts nearly cancel, or price is at zero gamma" : v.why === "weak" ? `${v.bigger} counted ${p}% less would turn it`
    : v.why === "no_same_day" ? "only today's options decide the side" : v.why === "index_only" ? `only the ${etf || "ETF"} options decide the side`
    : v.why ? "" : `holds unless ${v.bigger} count ${p}% less`; };
const regInk = r => r === "POSITIVE" ? "var(--pos)" : r === "NEGATIVE" ? "var(--neg)" : "var(--ink3)";
// outside the cash session the day's move counts from the quotes' own time: ES options trade overnight, so its move is only
// what is left of the day while NQ's is the whole day. Says so when the two differ (23 Dec 2026: one tile, two windows)
// In the session the engine takes one full session between today's and the next session's expirations, so what is priced is
// the next session: on the afternoon of 23 Dec 2026 NQ's "today" was Thursday's half day, far under the 9:30 AM plan's
// From 24 Dec 2026 both markets hold one move, read at the last close, to this session's close (gexsys/session_move.py): it
// needs a note only when that session is not today
const emWindow = em => { if(em && em.daily_def === "close_v1"){
    const d = em.daily_iv_expiry, half = typeof data !== "undefined" && data && data.calendar && (data.calendar.early_closes || []).includes(d);
    return d === new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"}) ? (half ? "half session" : "") : `${new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short"})}'s ${half ? "half " : ""}session`; }
  const fw = em && /^forward variance/.test(em.daily_method || "") && em.daily_iv_expiry;
  if(fw) return `priced from ${new Date(fw + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short"})}'s ${
    typeof data !== "undefined" && data && data.calendar && (data.calendar.early_closes || []).includes(fw) ? "half " : ""}session`;
  const t = em && /^variance to the next/.test(em.daily_method || "") && em.variance_from ? new Date(em.variance_from) : null;
  if(!t || isNaN(t)) return "";
  const hm = t.toLocaleTimeString("en-GB", {timeZone: "America/New_York", hour: "2-digit", minute: "2-digit"});
  return hm >= "13:00" && hm <= "16:20" ? "" : `counts only from ${t.toLocaleTimeString("en-US", {timeZone: "America/New_York", hour: "numeric", minute: "2-digit"})}`; };
const bandNote = em => em && em.spot_sigma != null && isFinite(em.spot_sigma) && Math.abs(em.spot_sigma) > 1 ? "price is outside the band" : "";
// the day and the week an expected move is for, as a reader counts them: after the close it is already the next session's
// (24 Dec 2026: the tile said today over Monday's session)
const emDay = em => { const d = em && em.daily_def === "close_v1" && em.daily_iv_expiry;
  return d && d !== new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"}) ? new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short"}) : "today"; };
const emWeek = em => { const t = new Date(new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"}) + "T12:00:00Z");      // a week runs Sunday to Saturday
  return em && em.weekly_expiry && Date.parse(em.weekly_expiry + "T12:00:00Z") > +t + (6 - t.getUTCDay()) * 864e5 ? "next week" : "this week"; };
// Sandbox tiles (owner, 19 Dec 2026): ?embed=<page>.<card>&m=NQ|ES shows one card of a page alone, in one market.
// A tile never writes this browser's settings: the main window's market, page, theme and card heights stay its own.
const EMBED = (() => { const q = new URLSearchParams(location.search), c = q.get("embed") || "", m = q.get("m");
  return /^[a-z]+\.[a-z0-9-]+$/.test(c) ? {card: c, page: c.split(".")[0], m: m === "NQ" || m === "ES" ? m : null} : null; })();
const store = { get(k, d){ try { return localStorage.getItem(k) ?? d; } catch(e){ return d; } }, set(k, v){ if(EMBED) return; try { localStorage.setItem(k, v); } catch(e){} } };

// Static mode: the hosted copy (python -m gexsys build-site) reads files that a scheduled job rewrites,
// instead of the local service's /api endpoints.
const STATIC = !!window.GEX_STATIC;
const API = STATIC ? {all: "data/all.json", news: "data/news.json", macro: "data/macro.json", hedging: "data/hedging.json", posts: "data/posts.json", indicator: "data/indicator.json", briefings: "data/briefings.json", track: "data/alpha-ledger.json", quotes: "data/quotes.json", sources: "data/sources.json", pastes: "data/alpha-pastes.json", archive: "data/archive.json", studies: "data/studies.json", about: "data/about.json", vixspx: "data/vix-spx.json"}
                   : {all: "/api/all", news: "/api/news", macro: "/api/macro", hedging: "/api/hedging", posts: "/api/posts", indicator: "/api/indicator", briefings: "/api/briefings", track: "/api/alpha-ledger", quotes: "/api/quotes", sources: "/api/sources", pastes: "/api/alpha-pastes", archive: "/api/archive", studies: "/api/studies", about: "/api/about", quant: "/api/quant", days: "/api/level-days"};
const pineUrl = m => STATIC ? `data/pine-published${m ? "-" + m : ""}.txt`
                            : `/api/pine/all?which=published${m ? "&market=" + encodeURIComponent(m) : ""}`;
// every data request skips the browser cache; on the hosted copy a unique query also skips GitHub's
// 10-minute CDN cache, so opening the page always gets the newest build
const fetchOwn = url => { const end = new AbortController(); setTimeout(() => end.abort(), 60000);      // not complete in a minute: a lost connection. A browser asks one address six times at once, and no place is held for good
  return fetch(STATIC ? url + (url.includes("?") ? "&" : "?") + "t=" + Date.now() : url, {cache: "no-store", signal: end.signal}); };
// a tile asks the Sandbox page that holds it (window.__intraq, same site only), which answers every tile from one request
const TILE = (() => { if(!EMBED) return null; try { const h = window.parent !== window && window.parent.__intraq; return h && h.v === 1 ? h : null; } catch(e){ return null; } })();
const asResponse = o => new Response(o.status === 204 || o.status === 304 ? null : o.text, {status: o.status, headers: {"content-type": o.type}});
const fetchFresh = url => TILE ? TILE.fetch(url, true).then(asResponse) : fetchOwn(url);
const fetchBuild = url => TILE ? TILE.fetch(url, false).then(asResponse) : fetch(url);
// a tile's timers (data pulls, the clock, the page's own refresh) skip their turn while the Sandbox is not on screen:
// its frames stay, so going back is instant, and it catches up then (tileWake)
if(TILE){ const every = window.setInterval; window.setInterval = (f, ms, ...a) => every(() => { if(!TILE.shown || TILE.shown()) f(...a); }, ms); }
// a failure says what failed, what is still on screen, and that the page is retrying
const lastGood = () => data && data.now ? tmET(Date.parse(data.now)) : null;
// (e: what the card caught. A fault in the page, not a lost connection, is also recorded: gexpro/page_errors.py)
// after a fault the newest data may be loaded but not drawn, so its time is not claimed for what is on screen
// (all: the levels themselves failed, so the time of the numbers still on screen belongs in the sentence; a single card
// has a time of its own or nothing at all, and never claims the levels' time)
const offline = (e, all) => e && e.said ? `${e.said} ${all && lastGood() ? `Showing the ${lastGood()} ET numbers. ` : ""}Retrying by itself.` : e && window.pageError && pageError(e)
  ? `Drawing this failed, not the connection (${String(e.message || e).slice(0, 80)}). What is on screen may be old. Retrying by itself.`
  : (STATIC ? "Can't reach the data file. " : "Can't reach the INTRAQ service on this PC (is INTRAQ still running?). ")
  + (!all ? "" : lastGood() ? `Showing the ${lastGood()} ET numbers. ` : "Nothing to show yet. ") + "Retrying by itself.";
// no calendar is not a quiet day: every place that lists releases says which of the two it is
const noCal = () => !!(news && news.error && !(news.events || []).length);
// an answer that says it failed (HTTP 500, 503) has none of the numbers a card reads: taken for data it left a card
// loading for good, or threw. The card's own catch now gets the service's reason (22 Dec 2026)
// a refresh failed and the last good copy is still on screen: the card says so, with the reason on hover
const oldCopy = why => why ? `<b class="c-warn" title="${esc(why)}">last refresh failed, this is the copy before it</b>` : "";
const okJson = async r => {
  if(r.ok) return r.json();
  const j = await r.json().catch(() => null), why = j && typeof j.why === "string" ? j.why.replace(/\.$/, "") : `the service answered with an error (HTTP ${r.status})`;
  throw Object.assign(new Error("HTTP " + r.status), {said: `Unavailable: ${why}.`});
};
const stateHtml = (kind, title, text) => `<div class="state ${kind}"><i></i><div><b>${esc(title)}</b>${esc(text)}</div></div>`;

if (location.protocol === "file:" && !STATIC) {
  document.body.innerHTML = `<div class="wrap"><div class="banner bad fatal">
  This page only works while the INTRAQ service is running.<br>1. Double-click <b>START.bat</b> in your Options Indicator folder.<br>
  2. Your browser opens <b>http://127.0.0.1:8765</b> automatically.</div></div>`;
  throw new Error("opened as file");
}

let data = null, market = (EMBED && EMBED.m) || store.get("gex.market", "NQ");

// ---------- loading without jumps: each card keeps the height it had last time on this screen width, so the data
// arriving moves nothing below it. Heights are remembered per card (and per market on the market pages).
// a look with letters or spacing of its own keeps its own heights: about this much of the others' until it has drawn once
const OWN_H = {rose: .85, quiet: 1, blueprint: 1, salmon: 1}, wornH = () => { const u = document.documentElement.dataset.ui; return OWN_H[u] ? u : ""; }, HWIDTH = "gex.h4." + Math.round(innerWidth / 40);
let HKEY = "", cardH = {};
function heights(){                                          // those of the look that is worn; true when it needs others than before
  const k = HWIDTH + (wornH() && "." + wornH()); if(k === HKEY) return false;
  HKEY = k; cardH = {}; try { cardH = JSON.parse(store.get(HKEY, "{}")) || {}; } catch(e) {}
  return true;
}
heights();
const PER_MARKET = ["levelsView", "ladderView", "heatmapView", "cockpitView", "screenerView", "biasView"];
const cardKey = c => { if(c.hasAttribute("data-reserve")) return c.id; const v = c.closest("[id$=View]"); return v ? v.id + ":" + (c.dataset.ci ?? [...v.querySelectorAll(".card")].indexOf(c)) + (PER_MARKET.includes(v.id) ? ":" + market : "") : null; };
// a first visit has no heights of its own yet: it reserves the usual ones (every page re-measured 2026-12-23 at 1366 and 660 px, NQ, folds closed; the Cockpit 2026-12-29), by page and card order. They are replaced by this device's real heights after one draw.
const DEFAULT_H = {wide: {sandboxView:[61],levelsView:[661,661,399,649,375,551,375,131,131,131,978],ladderView:[186,1167,258,895,417],heatmapView:[756],cockpitView:[281,0,585,585,585,585,585,585,315,276,576,332,332,397],screenerView:[384,384,141,686],biasView:[224,588,354,224],trackView:[386,695,738,325,398,60,732,332,380,346],backtestView:[259,571,745,745,492,475,109,166,520],briefingsView:[139,0,538,412],newsView:[554,741,951],indicatorView:[280,280,280,69,50],libraryView:[196,760,1523],glossaryView:[6320],healthView:[864,337,348],settingsView:[441,454,141,122,126],quantView:[207,269,167,204,339,444,60,60,60],strategiesView:[246,246,427,427,179]},
  narrow: {sandboxView:[102],levelsView:[616,538,427,609,367,543,367,123,118,111,993],ladderView:[196,1217,887,887,390],heatmapView:[849],cockpitView:[550,0,577,611,487,487,487,487,307,314,852,324,199,399],screenerView:[285,364,208,689],biasView:[314,630,474,286],trackView:[531,982,492,272,328,79,719,384,368,430],backtestView:[398,264,530,610,244,526,109,166,600],briefingsView:[190,0,564,404],newsView:[762,593,663],indicatorView:[182,207,190,61,42],libraryView:[341,1050,1652],glossaryView:[12412],healthView:[891,419,273],settingsView:[470,449,113,138,137],quantView:[290,404,205,272,516,455,44,44,71],strategiesView:[212,205,442,419,202]}};
if(innerWidth < 1296) Object.assign(DEFAULT_H.wide.cockpitView, innerWidth > 1100 ? [380] : {0: 380, 3: 619, 4: 495, 5: 495, 6: 495, 7: 495});      // the Cockpit's banner has two rows of numbers there, and under 1101 px the chart stands before the ladder
if(innerWidth < 1181 || innerWidth > 1680) DEFAULT_H.wide.cockpitView[10] = innerWidth > 1680 ? 513 : 844;      // Today against the sessions before: its two drawings under each other, or all in one row
if(STATIC) DEFAULT_H.wide.backtestView[1] = 262;           // Sample needed: the three studies on this PC's Tradier record are not on the hosted site
if(STATIC){ DEFAULT_H.wide.cockpitView[10] = 124; DEFAULT_H.narrow.cockpitView[10] = 116; }      // Today against the sessions before: one sentence there
// each card's place in the page as written: the key for its height even after the Levels order moves it
document.querySelectorAll("[id$=View]").forEach(v => v.querySelectorAll(".card").forEach((c, i) => { c.dataset.ci = i; }));
function reserve(){
  if(EMBED) return;
  const usual = DEFAULT_H[innerWidth < 700 ? "narrow" : "wide"], part = OWN_H[wornH()] || 1;
  document.querySelectorAll("[id$=View] .card, [data-reserve]").forEach(c => {      // [data-reserve]: the banner keeps its last height
    if(c.matches(".ck-lad,.ck-chart,.hm-card")) return;     // as high as the window lets them be (terminal.css), with or without their data
    const v = c.closest("[id$=View]"), h = cardH[cardKey(c)] || (v ? Math.round(((usual[v.id] || [])[c.dataset.ci] || 0) * part) : 0);
    c.style.minHeight = h ? h + "px" : "";
  });
}
reserve();
document.body.classList.add("first");                       // cards fade in once, on the first paint only
setTimeout(() => document.body.classList.remove("first"), 600);
const loosen = c => { c.style.minHeight = ""; };          // a card drawn anew takes the height it needs
// A page stands in one go: nothing on it moves afterwards. While its own loads are in flight its cards keep their reserved heights; each lets go of
// its own in the very frame that draws it. (They all let go 0.9 s after a page had opened: under a height that did not fit, the page moved then. 29 Dec 2026.)
// Opened for the first time in this window, when those heights are only the usual ones, the page is not shown before its loads are in, but never blank
// for longer than WAIT.unseen (ms): then its frame and its loading lines are. An answer later than WAIT.held, or none at all, holds nothing but the card
// that says it is loading.
const WAIT = {unseen: 300, held: 800, tile: 3000};       // a tile of the Sandbox is unseen for longer (sbxShow)
const loading = {}, early = {}, stood = new Set(["cockpit", "heatmap"]);      // the Cockpit has its own wait (.booting, main.js), the Heatmap a frame of one height
function pageLoad(p, ...loads){
  const v = $(p + "View"), me = early[p] = {}, drawn = () => { if(page === p) settle(); if(TILE) tileTell({}); };
  const stand = () => { if(early[p] === me){ delete early[p]; stood.add(p); v.classList.remove("coming"); } drawn(); };
  loading[p] = (loading[p] || 0) + 1;
  if(!EMBED && !stood.has(p)){ v.classList.add("coming"); setTimeout(() => { if(early[p] === me) v.classList.remove("coming"); }, WAIT.unseen); }
  v.querySelectorAll(".waits").forEach(e => e.remove());   // the page was left while an answer was under way
  setTimeout(stand, EMBED ? WAIT.tile : WAIT.held);
  loads.forEach(l => Promise.resolve(l).then(drawn, drawn));
  Promise.allSettled(loads).then(() => { loading[p]--; stand(); });
}
let settleT = 0, settleF = 0;
// a card whose answer is still under way and that has nothing in it yet keeps its height and gets a loading line: let go, it closed up to its title and grew again
const waits = c => { const parts = [...c.querySelectorAll("[id]")].filter(e => !e.closest(".head"));
  const on = !!(loading[page] && c.matches("[style*=min-height]") && parts.length && parts.every(e => /^-?$/.test(e.textContent.trim()) && !e.querySelector("svg *, canvas"))), line = c.querySelector(":scope>.waits");
  if(on && !line) c.insertAdjacentHTML("beforeend", `<div class="skeleton waits">Loading</div>`); else if(!on && line) line.remove();
  return on; };
// the cards of the open page that are drawn: none in the first WAIT.held of its loads, none that still shows a loading line; without the levels, only on the pages that do not need them
function drawnCards(){
  const v = document.querySelector("[id$=View]:not([hidden])");
  if(!v || early[page] || !data && ![...NO_MARKET_PAGES, "quant", "strategies", "settings"].includes(page)) return [];
  // the page bar is two rows high on Levels once its chips fill in: its height is kept for Levels only
  return [...v.querySelectorAll(".card"), ...[...document.querySelectorAll("[data-reserve]")].filter(e => e.offsetParent && (e.id !== "pagebar" || page === "levels"))]
    .filter(c => !waits(c) && ![...c.querySelectorAll(".skeleton")].some(k => k.offsetParent));
}
function settle(){                                           // after a page has drawn: let its cards go before that is painted, then remember their real heights
  if(!settleF) settleF = requestAnimationFrame(() => { settleF = 0; if(document.querySelector("[id$=View]:not([hidden]) .card[style*=min-height], [data-reserve][style*=min-height]")) drawnCards().forEach(loosen); });
  clearTimeout(settleT);
  settleT = setTimeout(() => {
    const cards = drawnCards(); if(!cards.length) return;
    cards.forEach(loosen);                                 // a window behind another one draws no frames
    if(loading[page] || !data) return;                     // what a page is without an answer is not remembered
    cards.filter(c => !c.matches(".fold:not(.open)")).forEach(c => { cardH[cardKey(c)] = Math.round(c.getBoundingClientRect().height); });    // closed: only its title shows (terminal.css), nothing to remember
    store.set(HKEY, JSON.stringify(cardH));
  }, 900);
}

// ---------- motion (durations and curves: the tokens at the top of terminal.css). A number that changed counts to its
// new value; a level that really moved is marked for a few seconds. Nothing runs on the first paint, in a background
// tab, or for people who ask for reduced motion.
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const seenNum = new Map();
const numIn = t => { const m = /-?[\d,]+(?:\.\d+)?/.exec(t); return m ? {m, v: parseFloat(m[0].replace(/,/g, ""))} : null; };
function countTo(node, from, to, text){
  const hit = numIn(text), dec = (hit.m[0].split(".")[1] || "").length, t0 = performance.now(), ms = 280;
  const step = now => {
    const u = Math.min(1, (now - t0) / ms), e = 1 - (1 - u) * (1 - u);
    const v = (from + (to - from) * e).toLocaleString("en-US", {minimumFractionDigits: dec, maximumFractionDigits: dec});
    if(!node.isConnected) return;
    node.nodeValue = u < 1 ? text.slice(0, hit.m.index) + v + text.slice(hit.m.index + hit.m[0].length) : text;
    if(u < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function showChanges(){
  const v = document.querySelector("[id$=View]:not([hidden])");
  if(!v) return;
  const calm = REDUCED || document.hidden;
  v.querySelectorAll(".big, #ladder .row .p").forEach((el, i) => {
    const node = [...el.childNodes].find(n => n.nodeType === 3 && numIn(n.nodeValue));
    if(!node) return;
    const row = el.closest(".row"), name = row ? (row.querySelector(".name") || {}).firstChild : null;
    const key = v.id + "|" + market + "|" + (row && name ? "lv:" + name.nodeValue.trim() : (el.closest("[id]") || {}).id + ":" + i);
    const text = node.nodeValue, now = numIn(text).v, was = seenNum.get(key);
    seenNum.set(key, now);
    if(was == null || was === now || calm) return;
    countTo(node, was, now, text);
    // a level row: a strike level moved if its price changed at all; zero gamma once it has moved 0.1% (the replay's rule)
    if(row && (!/zero gamma/i.test(name.nodeValue) || Math.abs(now - was) >= 0.001 * Math.abs(was))){
      row.classList.add("moved");
      const d = document.createElement("span");
      d.className = "delta"; d.textContent = (now > was ? "▲ +" : "▼ ") + (now - was).toLocaleString("en-US", {maximumFractionDigits: 2});
      el.parentNode.appendChild(d);
      setTimeout(() => { d.remove(); row.classList.remove("moved"); }, 6000);
    }
  });
}
// One view at a time ("show only"). The old on/off toggles could hide the key levels by accident.
try { localStorage.removeItem("gex.groups"); } catch(e) {}
let view = store.get("gex.view", "all");
let showTable = false;

const GROUPS = [["key","Key levels"],["odte","First expiry"],["flow","Volume & OI"],["mp","Max pain"],["range","Expected move"]];
const VIEWS = [["all","All"], ...GROUPS];
const KIND_COLOR = {ag:"var(--ag)", zg:"var(--zg)", call:"var(--pos)", put:"var(--neg)", vol:"var(--vol)", oi:"var(--oi)", mp:"var(--mp)", em:"var(--em)"};

function toast(msg){ const t=$("toast"); t.textContent=msg; t.classList.add("show"); clearTimeout(t._h); t._h=setTimeout(()=>t.classList.remove("show"),3800); }
// clipboard, else the old copy command, else a box with the text selected (long code never goes through prompt())
async function copyText(text, done){
  try { await navigator.clipboard.writeText(text); toast(done); return; } catch(e) {}
  const ta = $("copyText"); ta.value = text; dlgShow("copyBox", true); ta.focus(); ta.select(); ta.scrollTop = 0;
  try { if(document.execCommand("copy")){ dlgShow("copyBox", false); toast(done); } } catch(e) {}
}
$("copyClose").onclick = () => dlgShow("copyBox", false);
$("copyBox").onclick = e => { if(e.target === $("copyBox")) dlgShow("copyBox", false); };

// ---------- text and dates as a reader sees them
// server-written prose as a reader sees it (12 Dec 2026 sweep): "14 session(s)" -> "14 sessions", "1 day(s)" -> "1 day",
// 2026-11-20 -> Nov 20 (the year only when it is not this one), DEGRADED -> degraded
const MON3 = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const polish = (s, year = new Date().getFullYear()) => String(s == null ? "" : s).replace(/([A-Za-z][A-Za-z-]*)\((e?s)\)/g, (m, w, suf, off, str) => { const n = (str.slice(Math.max(0, off - 48), off).match(/(\d[\d,]*)(?=\D*$)/) || [])[1]; return n && +n.replace(/,/g, "") === 1 ? w : w + suf; }).replace(/\b(20\d\d)-(\d\d)-(\d\d)\b(?!T\d)/g, (m, y, mo, d) => `${MON3[+mo - 1]} ${+d}${+y === year ? "" : `, ${y}`}`).replace(/\b(DEGRADED|UNAVAILABLE|PARTIAL)\b/g, w => w.toLowerCase());
// a record's saved words are never rewritten: the product's name before 18 Dec 2026 changes as they are drawn
const nowName = t => String(t || "").replace(/GEX\s+PRO/g, "INTRAQ");
// a text that names the colour of puts and negative gamma names the one on the screen: Rose draws them pink, Salmon red, every other look orange
const PUT_HUE = {rose: "pink", salmon: "red"}, hueWord = t => { const h = PUT_HUE[document.documentElement.dataset.ui]; return h ? String(t).replace(/\borange\b/g, h).replace(/\bOrange\b/g, h[0].toUpperCase() + h.slice(1)) : t; };
const sday = d => d ? new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"}) : "-";
const sdayY = d => d ? new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric", timeZone: "UTC"}) : "-";
const sgn = (x, d=3) => x == null ? "-" : (x > 0 ? "+" : "") + num(x, d);
const ivTxt = (iv, d=3) => iv ? `${sgn(iv[0], d)} to ${sgn(iv[1], d)}` : "";
const sha8 = h => h ? h.slice(0, 8) : "-";

// beyond two days: whole New York days, as the dates beside it
function ago(iso){ const m = (Date.now() - Date.parse(iso))/60000, r = Math.round(m); return m < 1 ? "just now" : r < 60 ? `${r} min ago` : r < 2880 ? `${Math.floor(r/60)} h ${r%60} min ago` : `${Math.round((Date.parse(new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"})) - Date.parse(new Date(iso).toLocaleDateString("en-CA", {timeZone: "America/New_York"}))) / 864e5)} days ago`; }
