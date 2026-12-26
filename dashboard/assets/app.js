const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
// links from outside feeds: web addresses only (a "javascript:" address would run as code when clicked)
const link = u => /^https?:[/][/]/i.test(String(u ?? "").trim()) ? esc(String(u).trim()) : "#";
const num = (x, d=2) => x == null || !isFinite(x) ? "-" : (num[d] || (num[d] = new Intl.NumberFormat("en-US",{minimumFractionDigits:d,maximumFractionDigits:d}))).format(x);   // one kept formatter per count of decimals: toLocaleString builds a new one each call (24 Dec 2026)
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
// the next session: 23 Dec 2026, 1:45 PM ET, NQ read "today ±194" from Thursday's half day, where the 9:30 AM plan had ±315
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
// (24 Dec 2026: "Expected move today ±248 · Mon's session")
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
                   : {all: "/api/all", news: "/api/news", macro: "/api/macro", hedging: "/api/hedging", posts: "/api/posts", indicator: "/api/indicator", briefings: "/api/briefings", track: "/api/alpha-ledger", quotes: "/api/quotes", sources: "/api/sources", pastes: "/api/alpha-pastes", archive: "/api/archive", studies: "/api/studies", about: "/api/about", quant: "/api/quant"};
const pineUrl = m => STATIC ? `data/pine-published${m ? "-" + m : ""}.txt`
                            : `/api/pine/all?which=published${m ? "&market=" + encodeURIComponent(m) : ""}`;
// every data request skips the browser cache; on the hosted copy a unique query also skips GitHub's
// 10-minute CDN cache, so opening the page always gets the newest build
const fetchOwn = url => fetch(STATIC ? url + (url.includes("?") ? "&" : "?") + "t=" + Date.now() : url, {cache: "no-store"});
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
const HKEY = "gex.h3." + Math.round(innerWidth / 40);
let cardH = {};
try { cardH = JSON.parse(store.get(HKEY, "{}")) || {}; } catch(e) {}
const PER_MARKET = ["levelsView", "ladderView", "heatmapView", "cockpitView", "screenerView", "biasView"];
const cardKey = c => { if(c.hasAttribute("data-reserve")) return c.id; const v = c.closest("[id$=View]"); return v ? v.id + ":" + (c.dataset.ci ?? [...v.querySelectorAll(".card")].indexOf(c)) + (PER_MARKET.includes(v.id) ? ":" + market : "") : null; };
// a first visit has no heights of its own yet: it reserves the usual ones (every page re-measured 2026-12-23 at 1366 and 660 px, NQ, folds closed), by page and card order. They are replaced by this device's real heights after one draw.
const DEFAULT_H = {wide: {sandboxView:[61],levelsView:[661,661,399,649,375,551,375,131,131,131,978],ladderView:[186,1167,258,895,417],heatmapView:[756],cockpitView:[331,0,580,580,320,275,263,263,369],screenerView:[372,372,129,642],biasView:[224,588,354,224],trackView:[338,639,706,301,394,52,720,312,395,322],backtestView:[239,419,640,640,235,475,109,166,520],briefingsView:[139,0,538,412],newsView:[530,594,951],indicatorView:[280,280,280,69,50],libraryView:[196,760,1523],glossaryView:[6320],healthView:[623,280,226],settingsView:[378,260,121,110],quantView:[188,253,192,327,428,52,52,52]},
  narrow: {sandboxView:[102],levelsView:[616,538,427,609,367,543,367,123,118,111,993],ladderView:[196,1217,887,887,390],heatmapView:[849],cockpitView:[526,0,422,499,314,321,263,206,324],screenerView:[285,364,208,689],biasView:[314,630,474,286],trackView:[531,982,492,272,328,79,719,384,368,430],backtestView:[398,264,530,610,244,526,109,166,600],briefingsView:[190,0,564,404],newsView:[762,593,663],indicatorView:[182,207,190,61,42],libraryView:[341,1050,1652],glossaryView:[12412],healthView:[891,419,273],settingsView:[410,449,113,138],quantView:[290,404,272,516,455,44,44,71]}};
if(STATIC) DEFAULT_H.wide.backtestView[1] = 262;           // Sample needed: the three studies on this PC's Tradier record are not on the hosted site
// each card's place in the page as written: the key for its height even after the Levels order moves it
document.querySelectorAll("[id$=View]").forEach(v => v.querySelectorAll(".card").forEach((c, i) => { c.dataset.ci = i; }));
function reserve(){
  if(EMBED) return;
  const usual = DEFAULT_H[innerWidth < 700 ? "narrow" : "wide"];
  document.querySelectorAll("[id$=View] .card, [data-reserve]").forEach(c => {      // [data-reserve]: the banner keeps its last height
    const v = c.closest("[id$=View]"), h = cardH[cardKey(c)] || (v ? (usual[v.id] || [])[c.dataset.ci] : 0);
    c.style.minHeight = h ? h + "px" : "";
  });
}
reserve();
document.body.classList.add("first");                       // cards fade in once, on the first paint only
setTimeout(() => document.body.classList.remove("first"), 600);
let settleT = 0;
// a page's own loads in flight: its cards keep their reserved heights until the data lands, then are measured (a slow
// Track record load released them at 0.9 s and the page collapsed and regrew, sweep 7 Dec 2026)
const loading = {};
function pageLoad(p, ...loads){
  loading[p] = (loading[p] || 0) + 1;
  Promise.allSettled(loads).then(() => { loading[p]--; if(page === p) settle(); });
}
function settle(){                                           // after a page has drawn: remember its cards' real heights
  clearTimeout(settleT);
  settleT = setTimeout(() => {
    const v = document.querySelector("[id$=View]:not([hidden])");
    if(!v || loading[page]) return;
    // the page bar is two rows high on Levels once its chips fill in: its height is kept for Levels only
    [...v.querySelectorAll(".card"), ...[...document.querySelectorAll("[data-reserve]")].filter(e => e.offsetParent && (e.id !== "pagebar" || page === "levels"))].forEach(c => {
      if([...c.querySelectorAll(".skeleton")].some(k => k.offsetParent)) return;     // still loading: keep the reservation
      c.style.minHeight = "";
      if(c.matches(".fold:not(.open)")) return;            // closed: only its title shows (terminal.css), nothing to remember
      cardH[cardKey(c)] = Math.round(c.getBoundingClientRect().height);
    });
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
  const tone = n => n[0] === "C" ? "c-pos" : n[0] === "P" ? "c-neg" : "", reg = (p.regime || "").toLowerCase();
  return `<div class="pd-mkt"><div class="pd-top"><b>${esc(p.market)}</b><span class="trk-tag ml-0">${esc(pasteNames[p.source] || p.source)}</span>${p.rebuilt ? `<span class="trk-tag ml-0" title="Frozen after the open, from data saved before it">rebuilt</span>` : ""}<span class="spacer"></span><button class="btn ghost sm" type="button" data-m="${esc(p.market)}">Copy ${esc(p.market)}</button></div>
    <div class="sub">${esc([reg && `${reg} gamma`, p.em_close == null ? "not graded yet" : `closed ${p.em_close ? "inside" : "outside"} the band, ${signed(p.move_em, 2)}σ`].filter(Boolean).join(" · "))}</div>
    <table class="trk-table pd-table"><tr><th>Level</th><th>Futures</th><th>Index</th><th title="When price first traded to the level, and where it was 15 minutes later">First touch</th></tr>${list.map(l => l.open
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
$("indPastesJump").onclick = () => showPastes();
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
$("tableToggle").onclick = () => { showTable = !showTable; render(); };

// ---------- pages: Levels | News
let page = "cockpit";                                  // always open on the Cockpit (owner, 9 Dec 2026)
try { localStorage.removeItem("gex.page"); } catch(e) {}
let impactF = store.get("gex.impact", "med");       // high | med | all
let curF = store.get("gex.cur", "USD");             // USD | all
let news = null;
const VIEW_IDS = ["levels", "ladder", "heatmap", "cockpit", "screener", "bias", "track", "backtest", "quant", "briefings", "news", "indicator", "library", "glossary", "health", "settings", "sandbox"];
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
  if(p === "briefings") loadBriefings();
  if(p === "news"){ renderNews(); loadMacro(); }
  if(p === "indicator") loadIndicator();
  if(p === "backtest") pageLoad(p, loadPastes(), loadArchive(), loadStudies(), ...(STATIC ? [loadVix()] : []));
  if(p === "library") renderLibrary();
  if(p === "glossary") renderGlossary();
  if(p === "track") pageLoad(p, loadTrack());
  if(p === "quant") pageLoad(p, loadQuant());
  if(p === "health"){ loadSources(); loadMathCheck(); loadAbout(); }
  if(p === "screener") loadScreener();
  if(p === "heatmap" && window.__hmOpen) window.__hmOpen();
  if(p === "cockpit"){ CKC.reset(); loadCockpit(); }
  if(p === "sandbox") sbxOpen();
  if(!NO_MARKET_PAGES.includes(p) && data) render();
  $("explainTab").title = "Explain this page (X)";
}
document.querySelectorAll("#pages button[data-p]").forEach(b => b.onclick = () => setPage(b.dataset.p));
async function loadNews(){
  fetchFresh(API.hedging).then(r => r.ok ? r.json() : null).then(j => { hedge = j; renderNews(); }, () => { hedge = null; });
  try { news = await okJson(await fetchFresh(API.news)); }
  catch(e) { news = {...(news || {events: []}), error: offline(e)}; }          // the last calendar stays, with the reason under it
  renderNews(); if(data) render();
  if(page === "news") loadMacro();
}
const ET = {timeZone: "America/New_York"};
const dur = ms => { const m = Math.max(0, Math.round(ms/60000)); return m < 60 ? `${m}m` : m < 1440 ? `${Math.floor(m/60)}h ${m%60}m` : `${Math.floor(m/1440)}d ${Math.floor(m%1440/60)}h`; };
const etTime = iso => { const d = new Date(iso); return isNaN(d) ? "Invalid Date" : (etTime.f || (etTime.f = new Intl.DateTimeFormat("en-US", {...ET, hour:"numeric", minute:"2-digit"}))).format(d); };
function newsFilter(e){
  const imp = {high:["High"], med:["High","Medium"], all:["High","Medium","Low","Holiday"]}[impactF] || ["High"];
  return imp.includes(e.impact) && (curF === "all" || e.country === curF);
}
// next high-impact USD event, else the next medium one (some weeks have no high-impact USD events)
// ---------- Trump posts (Truth Social)
let posts = null, postF = store.get("gex.postf", "all");      // all | market
async function loadPosts(){
  try { posts = await okJson(await fetchFresh(API.posts)); }
  catch(e) { posts = {...(posts || {posts: []}), error: offline(e)}; }
  renderPosts();
}
function renderPosts(){
  $("postF").innerHTML = [["all","All"],["market","Market-related"]].map(([k, t]) => `<button role="tab" aria-selected="${postF === k}" data-k="${k}">${t}</button>`).join("");
  [...$("postF").children].forEach(b => b.onclick = () => { postF = b.dataset.k; store.set("gex.postf", postF); renderPosts(); });
  if(!posts) return;
  const list = (posts.posts || []).filter(p => postF === "all" || (p.market_words || []).length);
  const when = iso => { const t = new Date(iso); return `${ago(iso)} · ${t.toLocaleString("en-US", {...ET, weekday:"short", hour:"numeric", minute:"2-digit"})} ET`; };
  $("posts").innerHTML = list.map(p => {
    const hot = (p.market_words || []).length > 0;
    const kind = p.kind === "retruth" ? `<span class="chip">ReTruth${p.author ? " of @" + esc(p.author) : ""}</span>` : p.kind === "quote" ? `<span class="chip">Quote</span>` : "";
    const media = (p.media || [])[0];
    const counts = p.counts ? `<span>${num(p.counts.likes, 0)} likes · ${num(p.counts.retruths, 0)} ReTruths</span>` : "";
    return `<div class="post${hot ? " hot" : ""}">
      <div class="meta"><b>${when(p.time)}</b>${kind}${counts}${p.url ? `<a href="${link(p.url)}" target="_blank" rel="noopener">open</a>` : ""}</div>
      ${p.text ? `<div class="txt" role="button" tabindex="0" onclick="this.classList.toggle('open')" title="Click to expand">${esc(p.text)}</div>` : `<div class="txt c-ink3">${media ? (media.type === "video" ? "Video post" : "Image post") : "Post without text"}</div>`}
      ${media && media.preview ? `<img loading="lazy" src="${esc(media.preview)}" alt="${media.type === "video" ? "video preview" : "image"} from the post" referrerpolicy="no-referrer">` : ""}
      ${p.link && p.link.url ? `<a class="fs-base" href="${link(p.link.url)}" target="_blank" rel="noopener">${esc(p.link.title || p.link.url)}</a>` : ""}
      ${hot ? `<div class="tags">${p.tone ? `<span class="tone ${p.tone}" title="Keyword guess at what this post means for stocks, not a forecast">${p.tone}</span>` : ""}${p.market_words.map(w => `<span class="mw">${esc(w)}</span>`).join("")}</div>` : ""}
    </div>`; }).join("") || `<div class="expl">${postF === "market" ? "No recent posts mention market topics." : posts.error ? esc("Posts unavailable. " + posts.error) : "No posts available."}</div>`;
  $("postsFoot").innerHTML = `Source: ${esc(posts.source || "-")}${posts.fetched_at ? `, updated ${ago(posts.fetched_at)}` : ""}. Bullish / Bearish tags are a keyword guess.<span class="note"> Checked every 5 min. Yellow tags flag market topics (tariffs, the Fed, China, oil...); the lean for stocks is shown only when it is clear. Posts can move futures quickly, and nothing here predicts how.</span>${posts.error ? ` <span class="c-warn">${esc(posts.error)}</span>` : ""}`;
}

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
const nowWord = s => String(s || "").replace(/(in )?balanced gamma/g, (x, i) => i ? "without a clear regime" : "no clear regime");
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
    <div class="b2-px"><b>${num(m.price)}</b>${m.sigma == null ? "" : `<span><b style="color:${col}">${m.sigma >= 0 ? "above" : "below"}</b> zero gamma ${num(m.zero_gamma)}</span>`}${!(m.price_why || (m.backup || m.at_close) && m.price_at) ? "" : `<span class="c-ink3">${m.price_at ? `futures at ${etTime(m.price_at)} ET; the regime and the levels are the last close's` : `the last close: ${esc(m.price_why)}`}</span>`}</div>
    <p class="b2-p">${esc(nowWord(m.history))} ${go("track", "Alpha Ledger")}</p>
    <div class="eyebrow b2-eb">The three levels that matter</div>
    <div class="b2-lv">${(m.levels || []).map(l => `<div><i style="background:${B2_COL(l.name)}"></i><span>${esc(l.name)}<small>${esc(l.why)}${l.near ? ` · <b class="b2-rch">the brief's price was at it</b>` : l.reach == null ? "" : ` · <b class="b2-rch">${l.reach < 0.01 ? "under 1" : num(100 * l.reach, 0)}%</b> of days go this far`}</small></span><b>${num(l.price)}</b></div>`).join("")}</div>
    ${bar}
    ${!m.reach ? "" : `<div class="expl">${m.reach.why ? `How often past sessions got this far: unavailable, ${esc(m.reach.why)}.` : `"Days": the ${num(m.reach.n, 0)} sessions since ${m.reach.since.slice(0, 4)} with ${esc(m.reach.vol_name)} nearest to ${num(m.reach.vol, 1)} (${briefDay(m.reach.vol_day)}'s close).<span class="note"> Each counts from its open, over the cash session; it says how far, not which way or when.</span>`}</div>`}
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
  const rows = !c ? "" : c.why ? `<div class="b2-why">CFTC report unavailable: ${esc(c.why)}</div>` : c.groups.map(g => `<div><span>${esc(g.name)}</span>${bar("at", `left:${g.rank}%`, `Net position higher than in ${g.rank}% of the ${c.weeks} weeks before it`)}<b>${whole(g.net)}<em>${g.change == null ? "" : `${whole(g.change)} wk · `}${th(g.rank)} pct</em></b></div>`).join("");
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
    + (b.indexes || []).map(x => `<span class="chip">${esc(x.name)} <b style="color:${x.pct > 0 ? "var(--good)" : x.pct < 0 ? "var(--bad)" : "inherit"}">${signed(x.pct, 1)}%</b></span>`).join("");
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

// ---------- Indicator page: the TradingView script, always the current file
const PINE_KW = new Set("if else for to by in while switch var varip true false na and or not import export method type return continue break series simple const".split(" "));
function pineHtml(line){
  const re = /(\/\/.*$)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(#[0-9a-fA-F]{6,8}\b|\b\d+(?:\.\d+)?\b)|\b([A-Za-z_]\w*)(\s*\.\s*[A-Za-z_]\w*)?(?=\s*\()|\b([A-Za-z_]\w*)\b/g;
  let out = "", last = 0, m;
  while((m = re.exec(line))){
    out += esc(line.slice(last, m.index)); last = re.lastIndex;
    if(m[1]) out += `<span class="tk-c">${esc(m[1])}</span>`;
    else if(m[2]) out += `<span class="tk-s">${esc(m[2])}</span>`;
    else if(m[3]) out += `<span class="tk-n">${esc(m[3])}</span>`;
    else if(m[4]) out += m[5] ? `<span class="tk-ns">${esc(m[4])}</span><span class="tk-f">${esc(m[5])}</span>` : (PINE_KW.has(m[4]) ? `<span class="tk-k">${esc(m[4])}</span>` : `<span class="tk-f">${esc(m[4])}</span>`);
    else out += PINE_KW.has(m[6]) ? `<span class="tk-k">${esc(m[6])}</span>` : esc(m[6]);
  }
  return out + esc(line.slice(last));
}
let ind = null, indShown = null;
async function loadIndicator(){
  let d;
  try { d = await okJson(await fetchFresh(API.indicator)); }
  catch(e){ $("indMeta").innerHTML = `<span class="chip"><i class="dot warn"></i>${esc(offline(e))}</span>`; if(!ind) $("indChanges").innerHTML = `<div class="expl">Unavailable</div>`; return; }
  const changed = ind && ind.version !== d.version;
  ind = d;
  if(changed) toast("The indicator code was just updated. Copy the new version into TradingView.");
  renderIndicator();
}
function renderIndicator(){
  if(!ind) return;
  const when = new Date(ind.updated);
  $("indName").textContent = ind.name;
  $("indFile").textContent = ind.filename;
  $("indMeta").innerHTML = `<span class="chip">Pine <b>v${esc(ind.pine_version)}</b></span><span class="chip">Version <b>${esc(ind.version)}</b></span>
    <span class="chip" title="${esc(when.toLocaleString("en-US", {...ET}))} ET">Updated <b>${ago(ind.updated)}</b></span>
    <span class="chip"><b>${num(ind.lines, 0)}</b> lines</span><span class="chip"><b>${num(ind.inputs, 0)}</b> settings</span>`;
  if(indShown !== ind.version){                  // re-render the (long) code only when it changed
    $("indCode").innerHTML = ind.code.split("\n").map((l, i) => `<div class="cl"><span class="ln">${i + 1}</span><span class="lc">${pineHtml(l) || " "}</span></div>`).join("");
    indShown = ind.version;
  }
  $("indChanges").innerHTML = (ind.changes || []).map(c => `<div class="change" title="${esc(c.commit)}"><span>${esc(c.message)}</span><span class="when">${new Date(c.date).toLocaleDateString("en-US", {...ET, month:"short", day:"numeric"})} · ${ago(c.date)}</span></div>`).join("")
    || `<div>${stateHtml("empty", "No change history here", "The list of recent script changes comes from the project's git history, which this copy was built without. The script itself is current.")}</div>`;
  const pub = data && data.workers.find(w => w.published);
  $("indPasteTime").textContent = pub ? `${slotTxt(pub.published.slot_et)} paste` : "Waiting for the first paste";
  // the cadence: the OCC estimate is pasted every slot since 2 Dec 2026 (it was held before, sweep of 28 Nov 2026)
  $("indCadence").textContent = "A new paste every 30 minutes (:00 and :30 ET), plus 9:45 AM ET.";
}
async function copyCode(){
  if(!ind) return;
  await copyText(ind.code, `Copied ${num(ind.lines, 0)} lines of ${ind.name} (version ${ind.version}). Paste it into TradingView's Pine Editor and click Save.`);
}
$("indCopy").onclick = copyCode;
$("indCopy2").onclick = copyCode;
$("indShow").onclick = () => { const c = $("indCode"), show = c.hidden; c.hidden = !show;
  $("indShow").textContent = show ? "Hide source" : "Show source"; $("indShow").setAttribute("aria-expanded", String(show)); };
document.querySelector(".bt-more").ontoggle = e => { if(e.target.open) renderBacktest(); };     // its charts measure their width
$("indDownload").onclick = () => {
  if(!ind) return;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([ind.code], {type: "text/plain"}));
  a.download = ind.filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
$("indPaste").onclick = () => copyFrom(pineUrl(""), "the latest levels for NQ and ES");

function nextHighUSD(){
  const now = Date.now(), up = news ? (news.events || []).filter(e => e.country === "USD" && Date.parse(e.time) > now) : [];
  return up.find(e => e.impact === "High") || up.find(e => e.impact === "Medium");
}
// News: the next high-impact US release, large, with what the options price in today for scale; then the week at a glance
// the dates that move dealer hedging (News A6): from exchange rules on the server (gexsys/marketcal.py), the next four
// from today (ET); the full rule behind each one on hover
let hedge = null;
function hedgeLine(now){
  if(!hedge) return "";
  const today = new Date(now).toLocaleDateString("en-CA", ET);
  const ds = (hedge.dates || []).filter(d => d.date >= today).slice(0, 4);
  if(!ds.length) return `<span class="eyebrow">Hedging dates</span><span class="expl">none in the next 45 days</span>`;
  return `<span class="eyebrow">Hedging dates</span>` + ds.map(d => { const nm = new Date(d.date + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short", month: "short", day: "numeric"});
    return `<span class="${d.date === today ? "today" : ""}" title="${esc(d.label)}"><b class="m">${esc(nm)}</b> ${esc(d.short)}${d.date === today ? " (today)" : ""}</span>`; }).join("");
}
// What options charge for each coming session alone, close to close, one sigma (extras.priced_days), by date and market; the
// session the expected move is for has that very number. Nothing on a chain without live quotes (the hosted copy).
function pricedDays(){
  const by = {}, put = (d, m, p) => { if(d) (by[d] = by[d] || {})[m] = p; }; let from = Infinity;
  for(const w of (data && data.workers) || []){
    const M = w.result && (w.result.mapped || w.result.summary), e = M && M.extras && M.extras.expected_move;
    if(!e || !(e.days || []).length) continue;
    for(const d of e.days) put(d.date, w.market, d.points_fut ?? d.points);
    if(e.daily_def === "close_v1") put(e.daily_iv_expiry, w.market, e.daily_points_fut ?? e.daily_points);
    from = Math.min(from, Date.parse(e.days_from));           // the older of the two markets
  }
  return {by, from};
}
function newsHero(nh, now){
  const em = m => { const w = data && data.workers.find(x => x.market === m && x.result); const M = w && (w.result.mapped || w.result.summary);
    const e = M && M.extras && M.extras.expected_move; const d = e && (e.daily_points_fut ?? e.daily_points); return d ? `${m} ±${num(d, 0)}` : null; };
  const move = [em("NQ"), em("ES")].filter(Boolean).join(" · ");
  const w0 = data && data.workers.find(x => x.result), moveDay = w0 ? emDay(((w0.result.mapped || w0.result.summary).extras || {}).expected_move) : "today";
  const usd = ((news && news.events) || []).filter(e => e.country === "USD" && (e.impact === "High" || e.impact === "Medium"));
  const days = [...new Set(usd.map(e => new Date(e.time).toLocaleDateString("en-CA", ET)))].sort();
  const today = new Date(now).toLocaleDateString("en-CA", ET);
  // with prices the row looks ahead: today and the coming sessions. The calendar feed holds one week, Sunday to Saturday:
  // later days have no releases listed yet, which is not "none"
  const P = pricedDays(), ahead = Object.keys(P.by).filter(d => d >= today).sort(), MK = ["NQ", "ES"];
  const top = Object.fromEntries(MK.map(m => [m, ahead.length > 2 ? Math.max(...ahead.map(d => P.by[d][m] || 0)) : 0]));
  const last = ((news && news.events) || []).reduce((a, e) => Math.max(a, Date.parse(e.time) || 0), 0), end = new Date(new Date(last).toLocaleDateString("en-CA", ET) + "T12:00:00Z");
  const known = last ? new Date(+end + (6 - end.getUTCDay()) * 864e5).toISOString().slice(0, 10) : "";
  const nameOf = (d, o) => new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short", day: "numeric", ...o});
  const week = (ahead.length ? [...new Set([...ahead, ...days.filter(d => d >= today)])].sort() : days).map(d => {
    const es = usd.filter(e => new Date(e.time).toLocaleDateString("en-CA", ET) === d), pr = P.by[d], on = MK.filter(m => pr && m in pr);
    const why = on.map(m => pr[m] ? `${m}: options charge ±${num(pr[m], 0)} points from the close before to this one${pr[m] === top[m] ? ", the most of these sessions" : ""}` : `${m}: unavailable, the two days' quotes do not fit together`)
      .concat(es.map(e => etTime(e.time) + " " + e.title + " (" + e.impact + ")"), es.length || !pr ? [] : d <= known ? "no US release of high or medium impact" : "its US releases are not listed yet");
    return `<div class="${d === today ? "today" : d < today ? "past" : ""}" title="${esc(why.join(" · "))}"><b>${esc(nameOf(d))}</b>${on.map(m => `<span class="m${pr[m] && pr[m] === top[m] ? " hi" : ""}">${m} ${pr[m] ? "±" + num(pr[m], 0) : "-"}</span>`).join("")}<span class="nh-dots">${es.map(e => `<i class="dot ${e.impact === "High" ? "bad" : "warn"}"></i>`).join("")}</span></div>`; }).join("");
  const cap = ahead.length ? `<div class="nh-cap"><span class="eyebrow">What options charge for each session (±1<i class="sg">σ</i>)</span><span class="expl">Close to close, as of ${esc(new Date(P.from).toLocaleString("en-US", {...ET, weekday: "short", hour: "numeric", minute: "2-digit"}))} ET. Bold: the most.${known && ahead.some(d => d > known) ? ` US releases (dots) are listed through ${esc(nameOf(known, {month: "short"}))}.` : " Dots: US releases."}</span></div>` : "";
  const own = nh && P.by[new Date(nh.time).toLocaleDateString("en-CA", ET)], ownMove = own ? MK.filter(m => own[m]).map(m => `${m} ±${num(own[m], 0)}`).join(" · ") : "";
  const hero = nh ? `<div class="nh-main"><span class="eyebrow">Next up · ${nh.impact === "High" ? "high" : "medium"} impact</span>
      <div class="nh-title">${esc(nh.title)}</div>
      <div class="nh-meta"><b class="m">${esc(new Date(nh.time).toLocaleDateString("en-US", {...ET, weekday: "short"}))} ${esc(etTime(nh.time))} ET</b><span class="chip">in ${dur(Date.parse(nh.time) - now)}</span>${nh.forecast ? `<span>Forecast <b class="m">${esc(nh.forecast)}</b></span>` : ""}${nh.previous ? `<span>Previous <b class="m">${esc(nh.previous)}</b></span>` : ""}</div></div>
      ${ownMove || move ? `<div class="nh-move"><span class="eyebrow">Priced in ${ownMove ? "for its session" : moveDay === "today" ? "today" : "for " + esc(moveDay)} (±1<i class="sg">σ</i>)</span><b class="m">${esc(ownMove || move)}</b></div>` : ""}` : "";
  return hero || week ? `${hero}${cap}${week ? `<div class="nh-week${ahead.length ? " ahead" : ""}" aria-label="${ahead.length ? "The coming sessions: what options charge, and the US releases" : "This week's US releases"}">${week}</div>` : ""}` : "";
}
// ---------- News: the backdrop (feeds/macro.py). One tile per subject: the key number first, each value with its own time or
// date; a source that did not answer says so in its tile. Everything is computed by the service, only the words are made here.
let macro = null, macroT = 0, macroTries = 0;
async function loadMacro(){
  clearTimeout(macroT);
  try { macro = await okJson(await fetchFresh(API.macro)); }
  catch(e) { macro = macro && !macro.error ? Object.assign(macro, {offline: offline(e)}) : {error: offline(e)}; }
  if(macro.refreshing && ++macroTries < 6) macroT = setTimeout(loadMacro, 4000); else macroTries = 0;    // read behind the page: ask again shortly
  if(page === "news") renderNews();
  if(page === "library") drawLive();
}
const dayS = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short", month: "short", day: "numeric"});
const etStamp = iso => new Date(iso).toLocaleString("en-US", {...ET, weekday: "short", hour: "numeric", minute: "2-digit"}) + " ET";
const usdB = (v, d = 1) => (v < 0 ? "−" : "") + "$" + num(Math.abs(v), d) + "B";
const clock12 = t => { const [h, m] = t.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };
const dayN = s => dayS(s).replace(",", "");                    // "Tue Dec 22"
const signB = v => (v < 0 ? "−" : "+") + num(Math.abs(v), 1);
// one tile: what it is, a state word, the key number, what it needs to be read, then its source and time
const tile = (cls, name, tip, state, big, body, src, err) => `<div class="mc-t ${cls}"><div class="mc-h"><span class="eyebrow" title="${esc(tip)}">${name}</span>${state || ""}</div>
  ${big ? `<div class="mc-big">${big}</div>` : ""}<div class="mc-b">${body}</div><div class="mc-src"${err ? ` title="${esc(err)}"` : ""}>${src}${err && big ? ` <b class="c-warn">last try failed</b>` : ""}</div></div>`;
const mcWord = (t, warn) => `<span class="mc-w${warn ? " on" : ""}">${esc(t)}</span>`;
// the curve itself: the three horizons with their values, higher = more volatility priced in
function curveSvg(v, inv){
  const lo = Math.min(...v), hi = Math.max(...v), X = [26, 120, 214], y = x => hi === lo ? 32 : 44 - 24 * (x - lo) / (hi - lo), P = v.map((x, i) => [X[i], +y(x).toFixed(1)]);
  return `<svg class="mc-curve${inv ? " inv" : ""}" viewBox="0 0 240 72" role="img" aria-label="VIX curve: 9 days ${num(v[0])}, 30 days ${num(v[1])}, 3 months ${num(v[2])}"><polygon points="${P.map(p => p.join(",")).join(" ")} 214,54 26,54"/><polyline points="${P.map(p => p.join(",")).join(" ")}"/>${P.map((p, i) => `<circle cx="${p[0]}" cy="${p[1]}" r="3"/><text x="${p[0]}" y="${p[1] - 8}">${num(v[i])}</text><text class="ax" x="${p[0]}" y="68">${["9 days", "30 days", "3 months"][i]}</text>`).join("")}</svg>`;
}
function vixTile(x){
  const c = x.curve, tip = "Implied volatility for 9 days, 30 days and 3 months; VVIX is the volatility of VIX";
  if(!c) return null;
  const V = k => c.values[k], three = ["9D", "30D", "3M"].map(V), inv = [c.r_9d_30d, c.r_30d_3m].some(r => r && r.state === "inverted");
  const r = (a, q) => `<span>${a} <b>${q ? num(q.ratio, Math.abs(q.ratio - 1) < 0.005 ? 3 : 2) : "-"}</b>${q ? ` <em${q.state === "inverted" ? ` class="c-warn"` : ""}>${q.state}</em>` : ""}</span>`;
  const times = c.same_minute ? "" : `<div class="mc-ln"><i>${["9D", "30D", "3M", "VVIX"].filter(V).map(k => `${k} ${esc(etStamp(V(k).time))}`).join(" · ")}</i></div>`;
  return tile("vix", "VIX curve", tip, c.r_9d_30d || c.r_30d_3m ? mcWord(inv ? "inverted" : "normal", inv) : "", V("30D") ? `${num(V("30D").value)} <small>VIX${V("VVIX") ? ` · VVIX ${num(V("VVIX").value, 1)}` : ""}</small>` : "-",
    `${three.every(Boolean) ? curveSvg(three.map(v => v.value), inv) : `<div class="mc-ln"><i>${["9D", "30D", "3M"].filter(k => !V(k)).join(", ")} unavailable</i></div>`}<div class="mc-ln">${r("9D/30D", c.r_9d_30d)}${r("30D/3M", c.r_30d_3m)}</div>${times}`,
    `Yahoo, delayed · ${c.same_minute ? esc(etStamp(c.asof)) : "not the same minute"}`, x.error);
}
function fedTile(f, now){
  const m = f.meeting, tip = "The next FOMC meeting, the Fed's silent period around it, speakers and the last releases";
  if(!m && !f.press && !f.speech) return null;
  const item = (k, x) => x ? `<div class="mc-ln one"><i>${k} ${esc(new Date(x.time).toLocaleDateString("en-US", {...ET, month: "short", day: "numeric"}))}</i> ${x.url ? `<a href="${link(x.url)}" target="_blank" rel="noopener" title="${esc(x.title)}">${esc(x.title)}</a>` : esc(x.title)}</div>` : "";
  const sp = !f.speakers ? "" : f.speakers.length ? `<div class="mc-ln">${f.speakers.slice(0, 2).map(s => `<span>${esc(s.title.replace(/^(FOMC Member|Fed) /, "").replace(/ (Speaks|Testifies)$/, ""))} <b>${esc(etStamp(s.time))}</b></span>`).join("")}${f.speakers.length > 2 ? `<span><i>+${f.speakers.length - 2} more</i></span>` : ""}</div>` : `<div class="mc-ln"><i>No Fed speakers left on this week's calendar</i></div>`;
  let big = "", bar = "", word = "";
  if(m){
    const D = s => Date.parse(s + "T00:00:00Z") / 864e5, t = D(new Date(now).toLocaleDateString("en-CA", ET)), left = D(m.start) - t, last = D(m.end) + 1;
    const a = dayN(m.start).split(" "), b = dayN(m.end).split(" "), when = m.start === m.end ? dayN(m.start) : `${a[0]}-${b[0]} ${a[1]} ${a[2]}-${a[1] === b[1] ? b[2] : b[1] + " " + b[2]}`;
    big = `${left > 1 ? left + " days" : left === 1 ? "Tomorrow" : "Now"} <small>FOMC ${esc(when)}${m.projections ? " · projections" : ""}</small>`;
    word = m.in_blackout ? mcWord("blackout", true) : "";
    // today at the left end, the day after the meeting at the right: the shaded part is the silent period
    const span = last - t, pc = d => Math.max(0, Math.min(100, 100 * (d - t) / span)).toFixed(1);
    bar = span > 0 ? `<div class="mc-bar" aria-hidden="true"><i style="left:${pc(D(m.blackout_start))}%;right:0"></i><b style="left:${pc(D(m.start))}%;right:${(100 - pc(D(m.end) + 1)).toFixed(1)}%"></b></div>` : "";
    bar += `<div class="mc-ln">${m.in_blackout ? `<span class="c-warn">Silent through ${esc(dayN(m.blackout_until))}</span>` : `<span>Blackout from <b>${esc(dayN(m.blackout_start))}</b></span>`}</div>`;
  } else bar = `<div class="mc-ln"><i>Next FOMC unavailable${f.meeting_error ? ": " + esc(f.meeting_error) : ""}</i></div>`;
  return tile("fed", "Fed", tip, word, big || "-", bar + sp + item("Release", f.press) + item("Speech", f.speech), "federalreserve.gov", f.error);
}
function auctionTile(a){
  if(!a.ready && !(a.last || []).length) return null;
  const nm = r => `${esc(r.term.replace("-Year", "-year").replace("-Month", "-month"))} ${esc(r.word)}`, amt = r => r.amount ? ` ${usdB(r.amount / 1e9, 0)}` : "";
  const at = r => `${esc(dayN(r.date))}${r.time ? " " + clock12(r.time) : ""}`, n = a.next || [], h = n[0];
  const cover = r => r.closed ? `<span class="c-warn">closed, result not out yet</span>` : r.avg ? `<span title="Mean bid-to-cover (bids for each dollar sold) of the last ${r.n} auctions of this kind"><i>usual cover ${num(r.avg, 2)}</i></span>` : "";
  const last = (a.last || []).map(r => `<div class="mc-ln top"><span><i>Last, ${esc(dayN(r.date).split(" ").slice(1).join(" "))}</i> ${nm(r)}</span>${r.yield ? `<span><b>${num(r.yield, 3)}%</b>${r.type === "TIPS" ? " real" : ""}</span>` : ""}<span title="Bids for each dollar sold, against the mean of the ${r.n} before it${r.at_high ? `; ${num(r.at_high, 1)}% was sold at the high yield` : ""}">cover <b>${num(r.cover, 2)}</b>${r.avg ? ` <i>vs ${num(r.avg, 2)}</i>` : ""}</span></div>`).join("");
  return tile("auc", "Treasury auctions", "US Treasury notes, bonds, TIPS and floating-rate notes; bills are left out", "", h ? `${at(h).replace(/^(\w+) \w+ \d+/, "$1")} <small>${nm(h)}${amt(h)}</small>` : a.ready ? `None <small>announced</small>` : "-",
    (h ? `<div class="mc-ln"><span>${esc(dayN(h.date))}${h.reopening ? ", reopening" : ""}</span>${cover(h)}</div>` : a.ready ? "" : `<div class="mc-ln"><i>Coming auctions unavailable</i></div>`)
    + n.slice(1).map(r => `<div class="mc-ln"><span><b>${at(r)}</b> ${nm(r)}${amt(r)}</span>${r.closed ? cover(r) : ""}</div>`).join("") + (a.more ? `<div class="mc-ln"><i>+${a.more} more announced</i></div>` : "") + last, "TreasuryDirect · times ET", a.error);
}
function reportsTile(e){
  if(e.error) return null;
  const pts = r => [r.pts_nq != null ? `<b>${num(r.pts_nq, 1)}</b> NQ` : "", r.pts_es != null ? `<b>${num(r.pts_es, 1)}</b> ES` : ""].filter(Boolean).join(" · ") || "-";
  const w = r => [r.w_nq ? num(r.w_nq, 1) + "% of NDX" : "", r.w_es ? num(r.w_es, 1) + "% of SPX" : ""].filter(Boolean).join(", "), at = r => `${esc(dayN(r.date))}${r.when ? " " + esc(r.when) : ""}${r.status === "estimated" ? " (est.)" : ""}`;
  const L = e.soon.length ? e.soon : e.next ? [e.next] : [], h = L[0], t = (e.futures_asof || {}).NQ || (e.futures_asof || {}).ES;
  return tile("rep", "Big reports", "Names of at least 1% of the Nasdaq-100 or S&P 500: who reports by the second session ahead, else the next one", e.soon.length ? mcWord(`${e.soon.length} by ${dayN(e.through)}`, true) : mcWord(`none by ${dayN(e.through)}`),
    h ? `${esc(h.symbol)} <small>${at(h)}</small>` : `None <small>listed</small>`,
    (h ? `<div class="mc-ln"><span title="${esc(w(h))}: weight × futures price × 1%, not a forecast of the move">Each 1% it moves = ${pts(h)} pts</span></div><div class="mc-ln"><i>${w(h)}</i></div>` : "")
    + L.slice(1, 4).map(r => `<div class="mc-ln"><span title="${esc(w(r))}"><b>${esc(r.symbol)}</b> ${at(r)}</span><span>${pts(r)}</span></div>`).join("") + (L.length > 4 ? `<div class="mc-ln"><i>+${L.length - 4} more: ${esc(L.slice(4).map(r => r.symbol).join(", "))}</i></div>` : "")
    + ((e.unknown || []).length ? `<div class="mc-ln"><i>No date read for ${esc(e.unknown.join(", "))}</i></div>` : ""), `${t ? `futures ${esc(etStamp(t))} · ` : ""}weights ${e.weights_asof ? esc(etStamp(e.weights_asof)) : "-"}`);
}
function liqTile(l){
  const T = l.terms;
  if(!T || !(T.walcl || T.tga || T.rrp)) return null;
  // each term's own week: more Treasury cash or reverse repo takes money out, so it is shown with the sign it adds to net
  const t = (k, name, sign) => `<tr><td>${name}</td><td><b>${T[k] ? num(T[k].value, 1) : "-"}</b></td><td>${T[k] && T[k].prev != null ? signB(sign * (T[k].value - T[k].prev)) : "-"}</td><td><i>${T[k] ? esc(dayN(T[k].date).split(" ").slice(1).join(" ")) : "unavailable"}</i></td></tr>`;
  return tile("liq", "Net liquidity", "Fed balance sheet less the Treasury's cash and the overnight reverse repo, in $ billions", l.change == null ? "" : mcWord(`${signB(l.change)}B on the week`),
    l.net == null ? `- <small>a term is missing</small>` : `${usdB(l.net)}`,
    `<table class="mc-tb"><thead><tr><th>$ billions</th><th>now</th><th title="What the term's own week added to net liquidity, or took from it">adds</th><th>as of</th></tr></thead><tbody>${t("walcl", "Fed assets", 1)}${t("tga", "− Treasury cash", -1)}${t("rrp", "− Reverse repo", -1)}</tbody></table>`,
    `FRED${l.hosted ? " (hosted copy)" : ""}, Treasury, NY Fed`, l.error);
}
function macroHtml(x, now){
  if(!x) return "";
  if(x.error) return `<div class="expl">${esc(x.error)}</div>`;
  const none = (cls, name, err) => tile(cls, name, name, "", "", `<div class="mc-ln"><i>${err ? "Unavailable: " + esc(err) : x.refreshing ? "Reading…" : "Unavailable"}</i></div>`, "");
  return (vixTile(x.vix) || none("vix", "VIX curve", x.vix.error)) + (fedTile(x.fed, now) || none("fed", "Fed", x.fed.error)) + (auctionTile(x.auctions) || none("auc", "Treasury auctions", x.auctions.error))
    + (reportsTile(x.earnings) || none("rep", "Big reports", x.earnings.error)) + (liqTile(x.liquidity) || none("liq", "Net liquidity", x.liquidity.error));
}
// the actual figure beside a release: only an exact match with Nasdaq.com's calendar, else the reason (feeds/results.py)
function resultOf(e){
  const R = macro && macro.results;
  return R && (R.items || []).find(r => r.title === e.title && Date.parse(r.time) === Date.parse(e.time)) || null;
}
function resultHtml(e, now){
  if(e.country !== "USD" || !(e.impact === "High" || e.impact === "Medium") || !(e.forecast || e.previous) || Date.parse(e.time) > now || !macro || !macro.results) return "";
  const r = resultOf(e);
  if(!r || r.status !== "matched") return actualHtml({why: r ? r.why : macro.results.error || "not read since the release", unmatched: r && r.status === "unmatched"}) + " · ";
  return actualHtml(Object.assign({}, r, {surprise: r.forecast === (e.forecast || "") ? r.surprise : null})) + " · ";
}
// r: {actual, surprise, unit, forecast} or {why, unmatched}. News and the briefs (briefings/backdrop.py) print it the same way
// frozen: a brief keeps what it knew when it was written, so it never says "pending"
function actualHtml(r, frozen){
  if(r.actual == null) return `<i title="${esc(r.why)}">${frozen ? "no result when written" : r.unmatched ? "result not matched" : "result pending"}</i>`;
  const s = r.surprise, dp = Math.max(...[r.actual, r.forecast].map(t => (String(t || "").split(".")[1] || "").replace(/\D/g, "").length));
  return `A <b class="act">${esc(r.actual)}</b>${s != null ? ` <span title="actual less forecast">(${s === 0 ? "as forecast" : `${s > 0 ? "+" : "−"}${num(Math.abs(s), dp)}${esc(r.unit)} vs F`})</span>` : ""}`;
}
function renderNews(){
  const opt = (id, cur, items, key) => {
    $(id).innerHTML = items.map(([k, t]) => `<button role="tab" aria-selected="${cur === k}" data-k="${k}">${t}</button>`).join("");
    [...$(id).children].forEach(b => b.onclick = () => { if(key === "imp"){ impactF = b.dataset.k; store.set("gex.impact", impactF); } else { curF = b.dataset.k; store.set("gex.cur", curF); } renderNews(); });
  };
  opt("impactF", impactF, [["high","High"],["med","High + Medium"],["all","All"]], "imp");
  opt("curF", curF, [["USD","USD"],["all","All currencies"]], "cur");
  if(macro){ $("macro").innerHTML = macroHtml(macro, Date.now()); $("macroSub").innerHTML = oldCopy(macro.offline); }
  $("hedgeLine").innerHTML = hedgeLine(Date.now());          // from the rules: shown even when the calendar feed fails
  if(!news){ return; }
  const now = Date.now(), evs = (news.events || []).filter(newsFilter);
  const next = evs.find(e => Date.parse(e.time) > now);
  let html = "", day = "";
  for(const e of evs){
    const d = new Date(e.time).toLocaleDateString("en-US", {...ET, weekday:"long", month:"short", day:"numeric"});
    if(d !== day){ day = d; html += `<div class="news-day">${esc(d)}</div>`; }
    const t = Date.parse(e.time), allDay = etTime(e.time) === "12:00 AM";
    html += `<div class="ev${t < now ? " past" : ""}${e === next ? " next" : ""}">
      <span class="tm">${allDay ? "All day" : etTime(e.time)}</span><span class="imp ${esc(e.impact)}">${esc(e.impact === "Medium" ? "Med" : e.impact)}</span>
      <span class="cur">${esc(e.country)}</span><span>${esc(e.title)}${e === next ? ` <span class="chip">in ${dur(t - now)}</span>` : ""}</span>
      <span class="fp">${resultHtml(e, now)}${e.forecast ? `F <b>${esc(e.forecast)}</b>` : ""}${e.forecast && e.previous ? " · " : ""}${e.previous ? `P <b>${esc(e.previous)}</b>` : ""}</span></div>`;
  }
  $("news").innerHTML = html || (noCal() ? `<div class="expl">Calendar unavailable, so this is not a quiet week. ${esc(news.error)}</div>` : "") || `<div class="expl">No ${impactF === "high" ? "high-impact " : impactF === "med" ? "high- or medium-impact " : ""}${curF === "all" ? "" : curF + " "}events this week. Try a wider filter above.</div>`;
  const nh = nextHighUSD();
  $("newsHero").innerHTML = newsHero(nh, now);
  $("newsFoot").innerHTML = `Source: <a class="c-ink2" href="https://www.forexfactory.com/calendar" target="_blank" rel="noopener">ForexFactory calendar</a>${news.fetched_at ? `, updated ${ago(news.fetched_at)}` : ""}. Actuals: Nasdaq.com's calendar${macro && macro.results && macro.results.read ? `, read ${ago(macro.results.read)}${macro.results.hosted ? " by the hosted site" : ""}` : ""}.<span class="note"> Checked every 30 min. Times in ET. A = actual, F = forecast, P = previous. An actual is shown only when exactly one of its rows fits the release.</span>${news.error ? ` <span class="c-warn">${esc(news.error)}</span>` : ""}`;
}

let stamp = null, down = "";            // down: why the last try got no answer, "" once one arrives
// the newest Tradier pass of each market recounted by independent code (gexpro/passcheck.py, this PC only): asked
// beside the page's own data, so its chip is there from the first draw; at most twice a minute (it runs every 5)
let pc = null, pcAt = 0;
function pcLoad(){
  if(STATIC || EMBED || Date.now() - pcAt < 30e3) return null;     // a Sandbox tile has no status strip
  pcAt = Date.now();
  return fetchFresh("/api/passcheck").then(r => r.ok ? r.json() : null).then(j => { pc = j; }, () => { pc = null; });
}
// "Recounted 10:30 AM ET: match" names the pass that was recounted, not the levels' own time. Nothing for a pass of
// another day or newer than the levels shown, a rebuilt plan, a skip or a recount that did not finish (Data health).
function pcChip(m, s){
  const r = !STATIC && pc && pc.markets && pc.markets[m];
  if(!r || !s || s.chain !== "tradier" || s.rebuilt || !r.pass || (r.verdict !== "match" && r.verdict !== "mismatch")) return "";
  const t = Date.parse(r.pass), a = Date.parse(s.asof);
  if(!(t <= a) || etDay(new Date(t)) !== etDay(new Date(a))) return "";
  const at = new Date(t).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit", second: "2-digit"});
  const tip = `An independent recount of the Tradier pass of ${at} ET (tools/verify_tradier.py: its own math, none of the engine's), from the raw responses saved for that pass: reference price exact, walls exact, net within 0.5%, zero gamma within 0.05% of price. It runs every ${pc.every_min || 5} minutes at most, day and night, so it names the pass it checked.`;
  return r.verdict === "match" ? `<span class="chip" title="${esc(tip)}">Recounted <b class="c-good">${esc(tmET(t))} ET: match</b></span>`
    : `<span class="chip" title="${esc(tip + (r.summary ? " Differences: " + r.summary : ""))}">Recount <b class="c-warn">${esc(tmET(t))} ET: mismatch, see Data health</b></span>`;
}
async function load(){
  try{
    const pcp = pcLoad();
    // hosted: the site rebuilds every few minutes, so check its build stamp (a few bytes) before the full data file
    const st = STATIC ? await fetchFresh("data/stamp.txt").then(r => r.ok ? r.text() : null).catch(() => null) : null;
    if(!st || st !== stamp || !data){
      data = await okJson(await (st ? fetchBuild(`${API.all}?b=${encodeURIComponent(st)}`) : fetchFresh(API.all)));
      stamp = st;
    }
    if(data.calendar && data.calendar.sessions) store.set("gex.cal", JSON.stringify({sessions: data.calendar.sessions}));   // the next visit orders Levels by it
    if(pcp) await pcp;
    down = ""; render(); if(page === "indicator") renderIndicator();
    if(TILE) tileTell({ok: true});
  }
  // what is on screen is drawn again, so its age and the stale mark go on counting (24 Dec 2026: with the app stopped, two-hour
  // old levels still read "real-time, just now")
  catch(e){ down = offline(e, true); if(data) try { render(); } catch(_){ }
    $("banner").innerHTML = downBanner(); if(TILE) tileTell({ok: false}); }
}
const downBanner = () => `<div class="banner bad">${esc(down)}</div>`;

// ---------- data health: every outside source, when it last worked, whether its last try failed
let sources = null;
const HL = {ok: ["ok", "Working"], partial: ["warn", "Working, partly"], late: ["warn", "Late"], waiting: ["", "Not checked yet"],
            failing: ["bad", "Last try failed"], down: ["bad", "Not working"]};
// the hosted copy is only as fresh as its last build: about every 3-6 min while futures trade, hourly otherwise
const buildLag = iso => STATIC && (Date.now() - Date.parse(iso)) / 60000 > (sessionLabel(new Date())[0] === "Futures closed" ? 90 : 20);
async function loadSources(){
  try { sources = await okJson(await fetchFresh(API.sources)); }
  catch(e) { sources = {...(sources || {sources: []}), error: offline(e)}; }
  const bad = (sources.sources || []).some(r => r.status === "failing" || r.status === "down");     // red = failed; late stays amber
  document.querySelector('#pages button[data-p="health"]').classList.toggle("alert", !!bad);
  if(page === "health") renderSources();
}
// a healthy row is one line (name and when it last worked); its source, detail and pages open on a click. Anything late,
// failing, partial or not checked yet is always open with its reason, above the healthy ones
const hlOpen = new Set();
const hlFold = (key, name, when, body) => `<details class="hl-d" data-k="${esc(key)}"${hlOpen.has(key) ? " open" : ""}><summary title="${esc(name)}"><i class="dot ok"></i><b>${esc(name)}</b><span>${esc(when)}</span></summary><div class="hl-msg">${body}</div></details>`;
const hlWire = box => box.querySelectorAll(".hl-d").forEach(d => d.ontoggle = () => { d.open ? hlOpen.add(d.dataset.k) : hlOpen.delete(d.dataset.k); });
function renderSources(){
  if(!sources){ $("hlList").innerHTML = '<div class="expl">Checking every source...</div>'; return; }
  const rows = (sources.sources || []).slice();
  if(STATIC && sources.now) rows.unshift({name: "Hosted site", provider: "GitHub Actions", pages: ["Every page"], last_ok: sources.now,
    status: buildLag(sources.now) ? "late" : "ok", detail: "Rebuilt about every 3 minutes in cash hours, every 6 minutes overnight while futures trade, and hourly when they are closed."});
  const n = rows.filter(r => !["ok", "waiting"].includes(r.status)).length, wait = rows.filter(r => r.status === "waiting").length;
  $("hlSub").textContent = sources.error || (n ? `${n} of ${rows.length} need attention` + (wait ? `, ${wait} not checked yet` : "") : wait ? `${rows.length - wait} working, ${wait} not checked yet`
    : `All ${rows.length} working`) + (sources.now ? ` · checked ${ago(sources.now)}` : "");
  const rank = {down: 0, failing: 1, late: 2, partial: 3, waiting: 4, ok: 5};          // problems first, otherwise the order stays
  rows.sort((a, b) => (rank[a.status] ?? 5) - (rank[b.status] ?? 5));
  const say = r => {
    const [cls, word] = HL[r.status] || ["", r.status], msg = polish(r.error || r.note || r.detail || "");
    const when = r.last_ok ? `worked ${Date.now() - Date.parse(r.last_ok) < 60000 ? "just now" : dur(Date.now() - Date.parse(r.last_ok)) + " ago"}` : "no good copy yet";
    const used = (r.pages || []).length ? `<span>Used by: ${esc(r.pages.map(p => p[0].toUpperCase() + p.slice(1)).join(", "))}</span>` : "";
    if(r.status === "ok") return hlFold("s:" + r.name, r.name, when.replace(/^worked /, ""), `<span>${esc(r.provider || "")}</span>${esc(msg)}${used}`);
    return `<div class="hl-row"><i class="dot ${cls}"></i><div><b>${esc(r.name)}</b><span>${esc(r.provider || "")}</span></div>
      <div><b>${esc(word)}</b><span>${esc(when)}</span></div>
      <div class="hl-msg">${esc(msg)}${used}</div></div>`;
  };
  const good = rows.filter(r => r.status === "ok"), rest = rows.filter(r => r.status !== "ok");
  $("hlList").innerHTML = rest.map(say).join("") + (good.length ? `<div class="hl-grid">${good.map(say).join("")}</div>` : "");
  hlWire($("hlList"));
}

// ---------- about (gexpro/about.py): the version, this PC's data folder, and the disclaimer
var about = null;                                   // var: render() may read it before this line has run
async function loadAbout(){
  try { about = await (await fetchFresh(API.about)).json(); } catch(e) { about = about || {error: offline(e)}; }
  renderAbout();
  if(data) document.title = `INTRAQ${about.label ? " " + about.label : ""} · ${market}`;
}
function renderAbout(){
  if(!about) return;
  $("abSub").textContent = about.error || `Version ${about.label || about.version}${about.commit ? " · " + about.commit : ""}`;
  const rows = [["Version", `${about.version || "unknown"}${about.commit ? " (commit " + about.commit + ")" : ""}`,
    about.behind == null ? (STATIC ? "the hosted copy" : "not compared with GitHub yet") : about.behind ? `${about.behind} newer commit${about.behind === 1 ? "" : "s"} on GitHub: git pull, then start it again` : "up to date with GitHub"]];
  if(!STATIC && about.data_dir) rows.push(["Data on this PC", about.data_dir, `backed up with: python -m gexpro backup · logs in ${about.logs}`]);
  const lb = about.last_backup;
  if(!STATIC && "last_backup" in about) rows.push(["Last backup", lb ? `${dayName(etDay(new Date(lb.at)))}, ${tmET(Date.parse(lb.at))} ET` : "never made",
    `${lb ? `${lb.file}${lb.here ? "" : " (not there now)"}. ` : ""}A backup on another drive survives this one: python -m gexpro backup --out D:\\ (your drive). The raw Tradier answers, the Tradier record and the levels ledger are also copied to your private GitHub repo.`]);
  $("abList").innerHTML = rows.map(([k, v, note], i) => `<div class="hl-row"><i class="dot ${i === 0 && about.behind || k === "Last backup" && !lb ? "warn" : "ok"}"></i><div><b>${esc(k)}</b><span>${esc(v)}</span></div>
    <div>${i === 1 ? '<button class="btn ghost sm" type="button" id="abOpen">Open the folder</button>' : ""}</div><div class="hl-msg">${esc(note)}</div></div>`).join("");
  $("abNote").textContent = about.disclaimer || "Not investment advice. Levels are estimates.";
  const o = $("abOpen");
  if(o) o.onclick = () => fetch("/api/about/open-folder", {method: "POST", headers: {"X-GEX-Action": "1"}}).catch(() => {});
}
loadAbout();

// ---------- math check (local only): gexpro/mathcheck.py
let mc = null, mcOpen = {};
$("mcCard").hidden = STATIC;                                   // shown from the first paint: its height is reserved (DEFAULT_H)
async function loadMathCheck(){
  if(STATIC) return;
  try { mc = await (await fetch("/api/mathcheck", {cache: "no-store"})).json(); } catch(e) { mc = {error: offline(e)}; }
  renderMathCheck();
  if(mc && mc.running) setTimeout(() => { if(page === "health") loadMathCheck(); }, 3000);
}
function renderMathCheck(){
  $("mcCard").hidden = STATIC;
  if(STATIC || !mc) return;
  // a skip is not a pass (amber); differences or a step that did not finish need a look (red)
  const checks = mc.checks || [], bad = checks.filter(c => c.verdict !== "all match" && c.verdict !== "skipped").length;
  const skip = checks.filter(c => c.verdict === "skipped").length;
  $("mcRun").disabled = !!mc.running; $("mcRun").textContent = mc.running ? "Running..." : "Run";
  $("mcSub").textContent = mc.error || (mc.running ? `running since ${ago(mc.started)}`
    : !checks.length ? `not run yet · runs ${mc.schedule || "after every cash close"}`
    : `${bad ? bad + " of " + checks.length + " need a look" : "All match"}${skip ? ` · ${skip} skipped` : ""} · ${ago(mc.finished)} (${mc.trigger || "on request"}) · ${Math.round(mc.seconds)} s · runs ${mc.schedule || "after every cash close"}`);
  // a log line in a result (JSON) is not a result: the output button has it
  const sum = c => /^\s*\{/.test(c.summary || "") ? (c.verdict === "all match" ? "" : "the reason is in the output") : c.summary || "exit " + c.exit;
  const say = (c, i) => {
    const ok = c.verdict === "all match", out = `<button class="btn ghost sm" type="button" data-mc="${i}">${mcOpen[i] ? "Hide" : "Show"} the output</button>${mcOpen[i] ? `<pre class="mono-sm mc-out">${esc((c.tail || []).join("\n"))}</pre>` : ""}`;
    if(ok) return hlFold("m:" + c.name, c.name, "matches", `<span>${esc(sum(c))}</span><span>${esc(c.command)}</span>${out}`);
    return `<div class="hl-row"><i class="dot ${c.verdict === "skipped" ? "warn" : "bad"}"></i><div><b>${esc(c.name)}</b><span>${esc(c.command)}</span></div>
      <div><b>${esc(c.verdict)}</b><span>${esc(sum(c))}</span></div>
      <div class="hl-msg">${out}</div></div>`;
  };
  const rows = checks.map((c, i) => [c.verdict === "all match", say(c, i)]), good = rows.filter(r => r[0]);
  $("mcList").innerHTML = rows.filter(r => !r[0]).map(r => r[1]).join("") + (good.length ? `<div class="hl-grid">${good.map(r => r[1]).join("")}</div>` : "");
  hlWire($("mcList"));
  $("mcList").querySelectorAll("[data-mc]").forEach(b => b.onclick = () => { mcOpen[b.dataset.mc] = !mcOpen[b.dataset.mc]; renderMathCheck(); });
}
$("mcRun").onclick = async () => {
  $("mcRun").disabled = true;
  try { await fetch("/api/mathcheck/run", {method: "POST", headers: {"X-GEX-Action": "1"}}); } catch(e) {}
  loadMathCheck();
};

// beyond two days: whole New York days, as the dates beside it
function ago(iso){ const m = (Date.now() - Date.parse(iso))/60000, r = Math.round(m); return m < 1 ? "just now" : r < 60 ? `${r} min ago` : r < 2880 ? `${Math.floor(r/60)} h ${r%60} min ago` : `${Math.round((Date.parse(new Date().toLocaleDateString("en-CA", {timeZone: "America/New_York"})) - Date.parse(new Date(iso).toLocaleDateString("en-CA", {timeZone: "America/New_York"}))) / 864e5)} days ago`; }

function render(){
  document.documentElement.classList.remove("booting");                  // drawn in this same task: no frame with old heights
  const ws = data.workers, markets = [...new Set(ws.map(w => w.market))];
  if(!markets.includes(market)) market = markets[0];
  document.title = `INTRAQ${about && about.label ? " " + about.label : ""} · ${market}`;   // the version and the market shown
  $("tabs").innerHTML = markets.map(m => `<button role="tab" aria-selected="${m===market}" data-m="${m}">${m}</button>`).join("");
  [...$("tabs").children].forEach(b => b.onclick = () => setMarket(b.dataset.m));
  const anyPub = ws.some(w => w.published);
  $("copyAll").disabled = !anyPub;
  // the estimate is pasted like any calculation since 2 Dec 2026 (the full-chain source is gone); the button names the paste's time
  $("copyAll").textContent = anyPub ? `Copy for TradingView · ${slotTxt(ws.find(w=>w.published).published.slot_et)}` : "Copy for TradingView";
  $("copyAll").title = "";
  $("bbCopy").disabled = !anyPub; $("bbCopyT").textContent = anyPub ? slotTxt(ws.find(w=>w.published).published.slot_et).replace(/^[A-Z][a-z]{2}, /, "") : "not available yet";

  const w = ws.find(x => x.market === market && x.result) || ws.find(x => x.market === market);
  const h = w.health;
  const s = w.result && w.result.summary;
  // hosted copy: health was taken when the site was built, so also judge how old the build is
  const built = STATIC ? (Date.now() - Date.parse(data.now)) / 60000 : 0;
  const open = sessionLabel(new Date())[0] !== "Futures closed";          // builds every 3-6 min while open, hourly otherwise
  const lag = STATIC && built > (open ? 20 : 90);
  // this PC, in the cash session: levels refresh every minute or two, so ones much older than that are behind and say
  // so (project review, 12 Dec 2026: the service called itself stale only after 45 minutes)
  const ageS = s ? (Date.now() - Date.parse(s.asof)) / 1000 : 0;
  const cashNow = sessionPhase(new Date(), data && data.calendar).phase === "cash session";
  // and outside it the state's own limit (gexsys/freshness.py: 35 minutes overnight, 65 while the futures are shut; it
  // said nothing outside the cash session, so levels hours old overnight looked current: Phase 3.2, 14 Dec 2026)
  const FR = data && data.freshness;
  // (a server that sends no table yet, before its restart: the old cash-session rule, 3 minutes with Tradier, else 6)
  const rthMin = s && s.chain === "tradier" ? (FR ? FR.levels_rth_tradier : 3) : (FR && ageLimit("levels")) || 6;
  const slow = !STATIC && !!s && (cashNow ? ageS > 60 * rthMin
    : !!overAge(Date.parse(s.asof), "levels"));
  const svc = h.status === "ok" && !lag && !slow ? "ok" : h.status === "starting" ? "" : "warn";
  const prov = (s && s.provider) || w.provider, used = !STATIC && prov === "OCCLSE" ? "OCC + LSE" : provName(prov), rt = s && s.ref_quality === "RT", bk = s && s.backup;
  const opts = s ? esc(s.options_source || w.source) + (s.etf ? "+" + esc(s.etf) : "") : esc(w.source);
  $("status").innerHTML = `<span class="chip"><i class="dot ${svc}"></i>Data <b>${esc(used)}</b> · ${opts}</span>
    <span class="chip">Options <b>${!s ? "no reading yet" : bk ? "last close OI" : rt ? (slow || down ? "not updating" : "real-time") : s.chain === "tradier" ? (cashNow ? "not confirmed real-time" : "cash session closed") : "15-min delayed"}</b></span>
    ${liveVol(s) ? (liveQuiet(s) ? `<span class="chip" title="The newest option trade is more than 5 minutes older than this calculation: the stream is quiet or down (Data health says why). Each strike keeps the vol from its newest trades."><i class="dot warn"></i>Vol <b>from ${esc(liveAt(liveVol(s)))} ET</b> (stream quiet)</span>` : `<span class="chip" title="Each strike's implied vol from today's option trades (LSE stream): the newest trade used"><i class="dot ok"></i>Vol <b>live ${esc(liveAt(liveVol(s)))} ET</b></span>`) : ""}
    ${s ? (oldDay(s.asof) ? `<span class="chip">Updated <b class="c-warn">${esc(oldDay(s.asof))}</b></span>` : `<span class="chip" title="Every number on this page is from this calculation">Updated <b>${esc(tmET(Date.parse(s.asof)))} ET</b> · ${ago(s.asof)}</span>`) : ""}${pcChip(market, s)}
    <span class="chip">Next paste <b>${h.next_publish_et && h.next_publish_et > etStampNow() ? esc(slotTxt(h.next_publish_et)) : "-"}</b></span>
    ${(() => { const e = nextHighUSD(); return e ? `<span class="chip chip-ev" title="Next ${e.impact.toLowerCase()}-impact USD event (ForexFactory)"><i class="dot ${e.impact === "High" ? "bad" : "warn"}"></i>${esc(e.title)} <b>in ${dur(Date.parse(e.time) - Date.now())}</b></span>` : noCal() ? `<span class="chip chip-ev" title="${esc(news.error)}"><i class="dot warn"></i>Calendar unavailable</span>` : ""; })()}`;
  $("banner").innerHTML = down ? downBanner() : !w.result ? `<div class="banner">${h.last_error ? "The options data source failed on its last try. Nothing to show yet; retrying by itself. Details are on the Data health page." : "First calculation in progress: levels appear within a minute."}</div>`
    : s && s.backup ? ""          // the estimate is named by the Data chip and the price's "Estimate ·" tag (owner, 3 Dec 2026: no banner)
    // closed market and the close's numbers already shown: a failed retry changes nothing (Data health still says so)
    : h.last_error && !h.holds_latest ? `<div class="banner" title="${esc(h.last_error)}">The options data source failed on its last try. Showing the last good numbers; retrying by itself. Details are on the Data health page.</div>`
    // kept on purpose (the source gave nothing usable since: _accept): still old, but the refresh is not what is behind
    : slow ? `<div class="banner">These levels are from ${esc(tmET(Date.parse(s.asof)))} ET (${ago(s.asof)}): ${h.last_error && h.holds_latest ? "the options source has given nothing newer since" : "the refresh is behind"} ${esc(STATE_WORD[stateAt(Date.now())] || "")}. Data health says why.</div>`
    : lag ? `<div class="banner">The hosted data was built ${ago(data.now)}. GitHub runs the refresh on a schedule that sometimes runs late; this page picks up the next build by itself.</div>` : "";
  // old data says so on each market card, not only in the banner
  document.body.classList.toggle("stale-data", !!lag || slow);
  document.body.style.setProperty("--stale-text", lag ? `"data from ${lastGood()} ET"` : slow ? `"data from ${tmET(Date.parse(s.asof))} ET"` : '""');
  if(!w.result) return;
  const L = w.result.mapped || s, X = L.extras || {};
  const ref = L.futures_equiv_of_ref ?? s.ref_price;
  $("phaseLab").textContent = [phaseLine(sessionPhase(new Date(), data.calendar).phase), ...calNotes(new Date(), data.calendar)].filter(Boolean).join(" · ");
  loadLevelHistory();
  if(page === "levels"){          // only while it is open: drawn behind every other page they cost 0.1 to 0.2 s a switch and an update (24 Dec 2026)
    renderHero(w, s, L, X, ref);
    renderPlan(w);
    renderLevelMap(w, L, X, ref);
    renderLadder(L, X, ref, s.backup ? (s.chain === "occ+lse" ? "smile" : "curve") : "");
    renderChart(w, s, L, ref);
    renderMaxPain(X);
    renderStats(w, s, L, X);
    renderExpiry(s);
  }
  if(page === "bias"){ renderBias(w); loadLedger(); }
  renderTicker();
  if(page === "ladder") renderLiveTable();
  if(page === "screener") renderScreener();
  if(page === "library"){ drawLive(); if(libLesson === "heatmap") libHeatmap(); }
  if(page === "cockpit"){ const load = !(ckHm && ckHm._key === market) && ckAsked !== market; if(load) CKC.reset(); renderCockpit(); if(load) loadCockpit(); }
  if(page === "heatmap" && HMC.key !== market + hmTf){ HMC.reset(); loadHeatmap(); }
  $("foot").innerHTML = `<b>Model estimates, not trading advice.</b> <span class="note">From ${esc(provName(s.provider || w.provider))} ${opts} options (${liveVol(s) ? `each strike's implied vol from today's live option trades${s.smile.credit ? ` · ${esc(s.smile.credit)}` : ""}` : s.chain === "occ+lse" ? `each strike's implied vol from the previous session's smile${s.smile && s.smile.credit ? ` · ${esc(s.smile.credit)}` : ""}` : s.backup ? "VIX-family volatility, no option quotes" : s.chain === "tradier" ? `your Tradier quotes, ${s.ref_quality === "RT" ? "real-time" : "not shown to be real-time"}, IV solved from each quote` : s.ref_quality === "RT" ? "real-time quotes" : "15-minute-delayed quotes"}) and end-of-day open interest, assuming dealers are long calls and short puts.
    ${w.result.mapped ? "Futures prices use " + esc(w.result.mapped.mapping.futures_ref_mode) + "; TradingView re-maps with your live chart." : (s.mapping_note ? esc(s.mapping_note) + "." : "")}
    These are proxy levels from index and ETF options, not NQ/ES futures options.</span>`;
}

// a paste slot ("2026-11-19 16:30" ET): the time alone if it is today's, else with its day, so an old paste never reads as today's
// "16:30" -> "4:30 PM": every time a trader reads is 12-hour (owner, 7 Dec 2026)
const hm12 = s => { const [h, m] = s.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };
const slotTxt = slot => slot.slice(0, 10) === new Date().toLocaleDateString("en-CA", ET) ? `${hm12(slot.slice(11))} ET`
  : `${new Date(slot.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short", month: "short", day: "numeric"})}, ${hm12(slot.slice(11))} ET`;
// the time of the price every level is measured from (after the close it is the 16:00 print, not a live quote)
const refAt = t => t ? ` · ${new Date(t).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"})} ET` : "";
// which math made the numbers: one badge, the same everywhere (banner, key number), from the summary itself
// the data source as a trader reads it, never the engine's internal name (OCCLSE)
const provName = p => ({OCCLSE: "OCC", OCC: "OCC", TRADIER: "Tradier"})[p] || p;   // the status chip says "OCC + LSE" on the local app only (owner, 3 Dec 2026)
// today's live smile from LSE's trade stream (gexsys/livevol.py; this PC only): its newest trade, in ET
const liveVol = s => (s && s.smile && s.smile.live) || null;
// the stream went quiet: the newest trade is over 5 minutes older than the calculation it fed
const liveQuiet = s => { const lv = liveVol(s); return !!(lv && s.asof && Date.parse(s.asof) - Date.parse(lv.newest) > 5 * 60e3); };
const liveAt = lv => new Date(lv.newest).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit", second: "2-digit"});
const smileDay = s => s.smile && s.smile.session ? new Date(s.smile.session + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"}) : "previous session";
// how fresh the quotes are, in one wording everywhere: freshness is measured in the cash session only (V3)
const quoteWord = s => s && s.ref_quality === "RT" ? "real-time" : sessionPhase(new Date(), data && data.calendar).phase === "cash session" ? "not confirmed real-time" : "outside cash hours";
function srcText(s, short){
  if(!s) return "";
  const rb = s.rebuilt && s.rebuilt.built_at ? `Rebuilt ${new Date(s.rebuilt.built_at).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit"})} ET` : "";
  const lv = liveVol(s);
  const what = s.chain === "tradier" ? (short ? "Tradier · full chain" : `Tradier full chain (this PC) · quotes ${quoteWord(s)} · OCC OI (end of day)`)
    : lv ? (short ? "Estimate · OCC + live smile" : `Estimate · OCC OI (end of day) + LSE live smile (${liveAt(lv)} ET)`)
    : s.chain === "occ+lse" ? (short ? `Estimate · OCC + smile ${smileDay(s)}` : `Estimate · OCC OI (end of day) + LSE smile (${smileDay(s)})`)
    : s.backup ? (short ? "Estimate · OCC + VIX vols" : "Estimate · OCC OI (end of day) + VIX-family vols") : "";
  // what the removed banner said (owner, 3 Dec 2026): whether today's expiry is in the levels, and why not
  const z = !s.backup ? "" : lv ? (lv.zero_dte ? "0DTE in" : "0DTE out (too few trades yet)")
    : s.chain === "occ+lse" ? "0DTE out (yesterday's smile)" : "no 0DTE, top levels only (one vol per expiry)";
  return [what, z, rb].filter(Boolean).join(" · ");
}
// the full words on a wide screen, the short ones in a phone's narrow price column (one line instead of four)
const srcBadge = s => { const t = srcText(s); return t ? `<div class="src-badge" title="${esc(t)}"><span class="sb-long">${esc(t)}</span><span class="sb-short">${esc(srcText(s, true))}</span></div>` : ""; };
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
  const first = o.zg != null ? `${o.m} is ${side(o.zg, "price") || "at"} zero gamma (${num(o.zg)}); ${g}${why}.`
    : /^NO CROSSING/i.test(o.zgStatus || "") ? `${o.m} has no zero-gamma crossing within ${range ? "±" + range[1] : "the modeled range"} of the price; ${g}${why ? " throughout that range" : ""}${why}.`
    : `Zero gamma for ${o.m} is unavailable; ${g}${why}.`;
  const wall = (name, v) => v == null ? `the ${name} is unavailable` : `the ${name}, ${num(v)}, is ${side(v) || "at"} the price`;
  const second = wall("put wall", o.pw) + "; " + wall("call wall", o.cw) + ".";
  const out = first + " " + second[0].toUpperCase() + second.slice(1);
  // a reading of an earlier session is told as what it was, with its day, never in the present tense
  return o.past ? `As of ${o.past}, ` + (out[0] === "Z" ? "z" : "") + out.slice(out[0] === "Z" ? 1 : 0).replace(/\b(is|has)\b/g, v => v === "is" ? "was" : "had") : out;
}
// the line under the headline: the number actually converted, so the sum adds up (site sweep, 14 Dec 2026: it showed the
// index's Friday close, 7,066.17, under an overnight parity forward of 7,104.30 × basis)
// what the reference price is: the options' parity forward, the index at the live future (moved), or the index itself
function refName(s, w){
  const f = s.forward || {}, rs = f.reference_source || "";
  if(f.moved_at) return `${esc(w.source)} at the live future`;
  return /^\S+ \d{4}-\d{2}-\d{2} parity forward/.test(rs) ? `${esc(rs.split(" ")[0])} options' forward${/carried back/.test(rs) ? ", carried back" : ""}` : esc(w.source);
}
function refSub(s, w, mp){
  const f = s.forward || {};
  if(f.moved_at) return `The live ${esc(w.market || market)} future; levels keep the close's open interest and vols`;
  const what = refName(s, w);
  const conv = mp.method === "offset" ? `${mp.offset < 0 ? "−" : "+"} basis ${num(Math.abs(mp.offset), 2)}` : `× basis ${num(mp.factor, 5)}`;
  return `${what} ${num(s.ref_price, 2)} ${conv}, not the live futures price`;
}
function renderHero(w, s, L, X, ref){
  const R = {POSITIVE:["Positive gamma","+","var(--pos)","Modeled dealers are long gamma, so their hedging leans against moves."],
             NEGATIVE:["Negative gamma","-","var(--neg)","Modeled dealers are short gamma, so their hedging follows the move."],
             INDETERMINATE:["No clear regime","~","var(--ink3)","The side depends on the guess about what dealers hold, so none is named."]}[s.regime]
             || [s.regime, "?", "var(--ink3)", "No usable estimate right now."];
  const changed = w.result.delta && w.result.delta.regime_changed;
  // under 0.3 of today's expected move from zero gamma the price sits at the flip; the distance itself is not shown
  const zgp = L.zero_gamma && L.zero_gamma.price, emx = X.expected_move || {}, emd = emx.daily_points_fut ?? emx.daily_points;
  const sig = zgp != null && emd ? (ref - zgp) / emd : null;
  const sigTxt = sig == null ? "" : `<div class="kv mt-3"><span>Price vs zero gamma</span><b>${sig >= 0 ? "above" : "below"}</b></div>${Math.abs(sig) < 0.3 ? `
    <div class="expl mt-1">At the flip: a small move can change the regime.</div>` : ""}`;
  const rc = {POSITIVE: "c-pos", NEGATIVE: "c-neg", INDETERMINATE: "c-ink3"}[s.regime] || "c-ink3";
  const says = {POSITIVE: "modeled hedging leans against moves", NEGATIVE: "modeled hedging follows moves", INDETERMINATE: "the model does not call a side"}[s.regime] || "no usable estimate";
  const mp = w.result.mapped && w.result.mapped.mapping;     // the headline is the index converted with the frozen basis
  const pOld = oldDay(s.ref_time), rOld = oldDay(s.asof);
  $("lvHead").innerHTML = `<div class="lvh-px"><div class="eyebrow">${esc(market)} ${w.result.mapped ? "equiv. of " + esc(w.source) : esc(w.source)}${refAt(s.ref_time)}${pOld ? ` <b class="c-warn">from ${esc(pOld)}</b>` : ""}</div><div class="lvh-big">${num(ref)}</div>${mp ? `<div class="lvh-sub">${refSub(s, w, mp)}</div>` : ""}${srcBadge(s)}</div>
    <div class="lvh-rg"><div class="eyebrow"><span class="wide-only">Gamma </span>regime (model)</div><div class="lvh-regime ${rc}">${R[0]}</div>
      <div class="lvh-sub">${sig == null ? "" : `${sig >= 0 ? "above" : "below"} zero gamma · `}${esc(s.regime === "INDETERMINATE" && regWhy(s.regime_vote, s.etf) || says)}</div></div>
    <div class="lvh-net"><div class="eyebrow">Net gamma, all expiries</div><div class="lvh-mid ${s.net >= 0 ? "c-pos" : "c-neg"}">${money(s.net)}</div><div class="lvh-sub">per 1% move</div></div>
    <p class="lvh-say" id="lvSay">${esc(stateSentence({m: market, regime: s.regime, ref, zg: zgp, zgStatus: L.zero_gamma_status || s.zero_gamma_status,
      cw: lvPrice(L.call_wall), pw: lvPrice(L.put_wall), past: rOld}))}</p>`;
  $("regimeCard").parentElement.classList.add("accent"); $("regimeCard").parentElement.style.setProperty("--accent", R[2]);
  $("regimeCard").innerHTML = `<div class="eyebrow">Gamma regime (model)</div>
    <div class="regime"><span class="tag" style="border-color:${R[2]}">${R[1]}</span><span style="color:${R[2]}">${R[0]}</span>${changed ? '<span class="chip">changed since last update</span>' : ""}</div>
    <div class="expl">${R[3]}</div>${s.regime_vote ? `<div class="kv mt-3"><span>${s.regime_vote.why ? "Why" : "How sure of the side"}</span><b>${esc(regWhy(s.regime_vote, s.etf))}</b></div>` : ""}${sigTxt}`;
  const fop = /_FOP$/.test(w.source);                 // levels straight from CME options on the future
  $("priceCard").innerHTML = `<div class="eyebrow">Reference price${refAt(s.ref_time)}</div>
    <div class="big">${num(ref)}</div>
    <div class="kv"><span>${fop ? esc(s.underlying || market) + " future" : refName(s, w) === esc(w.source) ? esc(w.source) + " close / last" : refName(s, w)}</span><b>${num(s.ref_price)}</b></div>
    <div class="expl">${fop ? "Levels come from CME options on the " + market + " future itself, so they are already in futures prices; no conversion needed."
      : (s.forward || {}).moved_at ? `The live ${esc(market)} future: ${esc(w.source)} options are not trading, so the levels keep the close's open interest and vols. Your TradingView chart uses the live price.`
      : w.result.mapped ? market + " equivalent of the index price, from " + (/^measured/.test(w.result.mapped.mapping.futures_ref_mode || "") ? "the measured futures / index basis" : "the carry model") + ". Your TradingView chart uses the live price." : "Options-underlying price (no futures conversion available)."}</div>`;
  $("netCard").innerHTML = `<div class="eyebrow">Net gamma exposure</div>
    <div class="big sm" style="color:${s.net>=0?"var(--pos)":"var(--neg)"}">${money(s.net)}<span class="fs-base c-ink3"> per 1% move</span></div>
    <div class="kv"><span>Expirations included</span><b>${s.basket.length} (to ${esc((s.basket.at(-1)||"").slice(5))})</b></div>
    <div class="expl">Roughly how many dollars of stock or futures dealers would trade for a 1% move.</div>`;
}

// before the open, overnight and on days without a session the chain's volume is the last session's, not today's
const volDay = () => /^(cash session|after the close)$/.test(sessionPhase(new Date(), data && data.calendar).phase) ? "today" : "in the last session";
function levels(L, X){
  const p = v => v && typeof v === "object" ? v.price : v;
  const n = X.nearest || {}, lab = n.label || "0DTE", em = X.expected_move || {};
  const a = em.anchor_fut ?? em.anchor, d = em.daily_points_fut ?? em.daily_points, wk = em.weekly_points_fut ?? em.weekly_points;
  const out = [
    ["key","zg","Zero gamma (est.)", p(L.zero_gamma), "Where modeled dealer gamma changes sign: positive above, negative below."],
    ["key","call","Call wall", p(L.call_wall), "Strike at or above price with the most call gamma. It stays until another strike has over 5% more, or price crosses it."],
    ["key","put","Put wall", p(L.put_wall), "Strike at or below price with the most put gamma. It stays until another strike has over 5% more, or price crosses it."],
    ["key","call","Largest +GEX strike", p(L.max_positive), "Strike with the most positive net gamma."],
    ["key","put","Largest -GEX strike", p(L.max_negative), "Strike with the most negative net gamma."],
    ["key","ag","Absolute gamma strike", p(L.abs_gamma), "Strike with the most total gamma, calls plus puts. It needs no guess about who holds the options."],
    ["odte","zg",`${lab} zero gamma`, p(n.zero_gamma), "The same crossing, from this expiration only."],
    ["odte","call",`${lab} call wall`, p(n.call_wall), "Most call gamma above price, this expiration only."],
    ["odte","put",`${lab} put wall`, p(n.put_wall), "Most put gamma below price, this expiration only."],
    ["flow","vol","Volume call wall", p(X.vol_call), `Strike above price with the most calls traded ${volDay()}.`],
    ["flow","vol","Volume put wall", p(X.vol_put), `Strike below price with the most puts traded ${volDay()}.`],
    ["flow","oi","OI call wall", p(X.oi_call), "Strike above price with the most open calls, end of day."],
    ["flow","oi","OI put wall", p(X.oi_put), "Strike below price with the most open puts, end of day."],
    ...(X.max_pain || []).slice(0, 2).map((m, i) => ["mp","mp",`Max pain ${m.expiration.slice(5)}`, m.price, i === 0 ? "Price where option holders lose the most at this expiration. Not a target." : "Max pain for the next expiration."]),
    ["range","em",`Expected high ${emDay(em)}`, a != null && d != null ? a + d : null, `One standard deviation above the previous close, priced from options. If options are priced right, about two closes in three land inside the band; during the day price leaves it more often.${em.daily_method ? ` Vol: ${esc(em.daily_method)}${em.daily_iv_expiry ? `, the ${esc(em.daily_iv_expiry.slice(5))} expiry` : ""}.` : ""}`],
    ["range","em",`Expected low ${emDay(em)}`, a != null && d != null ? a - d : null, "One standard deviation below the previous close."],
    ["range","em",`Expected high ${emWeek(em)}`, a != null && wk != null ? a + wk : null, `The same range through ${esc((em.weekly_expiry||"").slice(5))}, ${emWeek(em)}'s last expiration.`],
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
    if(!placed && price < ref){ html += nowRow(ref); placed = true; }
    const also = grp.slice(1).map(x => x[2]);
    html += `<div class="row${isKey ? " key" : ""}"><div class="rule" style="background:${KIND_COLOR[kind]}"></div>
      <div><div class="name">${esc(name)} ${isKey ? '<span class="badge">KEY</span>' : `<span class="kind">${esc(GROUPS.find(x => x[0] === g)[1])}</span>`}</div>${also.length ? `<div class="also">also ${also.map(esc).join(" · ")}</div>` : ""}<div class="desc">${grp.map(x => x[4]).join(" ")}</div></div>
      <div class="px"><span class="p">${num(price)}</span></div></div>`;
  }
  if(!placed) html += nowRow(ref);
  const missing = view === "all" || view === "key" ? KEY_NAMES.filter(n => !all.some(x => x[2] === n)) : [];
  $("ladder").innerHTML = (rows.length ? html : `<div class="expl">No levels in this group right now.</div>`)
    + (missing.length ? `<div class="expl">Not available right now: ${missing.map(esc).join(", ")}. ${KEY_WHY}${backup === "curve" && missing.includes("Largest -GEX strike") ? " One vol per expiry leaves out the largest -GEX strike: in a test against a full per-strike chain it was too far off." : ""}</div>` : "");
}
const KEY_NAMES = ["Zero gamma (est.)", "Call wall", "Put wall", "Largest +GEX strike", "Largest -GEX strike", "Absolute gamma strike"];
const KEY_WHY = "Zero gamma is shown only when the model finds a crossing near price; a wall is missing when no strike on that side has exposure.";
const nowRow = ref => `<div class="now"><span>PRICE ${num(ref)}</span></div>`;

function renderChart(w, s, L, ref){
  const m = w.result.mapped, f = m ? (p => p*m.mapping.factor + m.mapping.offset) : (p => p);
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
  const marks = [[ref, "Price", "var(--ink)", ""], [pickP(L.zero_gamma), "Zero gamma", "var(--zg)", "5 4"],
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

const POINT_VALUE = {NQ: 20, MNQ: 2, ES: 50, MES: 5};        // $ per index point per futures contract
function renderStats(w, s, L, X){
  const r = X.ratios || {}, em = X.expected_move || {}, g = X.greeks || {}, d = w.result.delta, f = w.result.mapped ? w.result.mapped.mapping.factor : 1;
  const nearExp = s.basket[0], near = (s.by_expiry || {})[nearExp], lab = (X.nearest && X.nearest.label) || "Nearest";
  const fut = L.futures_equiv_of_ref ?? s.ref_price, contract = fut * (POINT_VALUE[market] || 1);    // $ notional of one contract
  const ct = usd => usd == null || !isFinite(usd) ? null : usd / contract;
  const tile = (k, v, sub, color) => `<div class="stat"><div class="eyebrow">${k}</div><div class="v"${color ? ` style="color:${color}"` : ""}>${v}</div><div class="s">${sub}</div></div>`;
  // the levels a trader looks for first: each with the side of the price it is on
  const p = v => v && typeof v === "object" ? v.price : v, emd = em.daily_points_fut ?? em.daily_points;
  const emc = em.anchor_fut ?? fut;                     // the range's centre: the same anchor the plan, ladder and levels use
  const away = v => v == null ? "" : num(Math.abs(v - fut), 0) === "0" ? "at the price" : `${v > fut ? "above" : "below"} the price`;
  const key = (k, v, color, why) => tile(k, v == null ? "-" : num(v), v == null ? "unavailable" + (why ? ": " + esc(why) : "") : away(v), v == null ? "" : color);
  const zgWhy = /^NO CROSSING/i.test(L.zero_gamma_status || s.zero_gamma_status || "") ? "no crossing near price" : L.zero_gamma_status || s.zero_gamma_status || "";
  $("keyStrip").innerHTML = key("Zero gamma (est.)", p(L.zero_gamma), "var(--zg)", zgWhy) + key("Call wall", p(L.call_wall), "var(--pos)")
    + key("Put wall", p(L.put_wall), "var(--neg)")
    + tile("Expected move " + emDay(em), emd == null ? "-" : "±" + num(emd, 0), emd == null ? "" : `${num(emc - emd, 0)} – ${num(emc + emd, 0)} ${em.anchor_label ? "· " + esc(em.anchor_label) : "(1σ)"}${emWindow(em) ? " · " + emWindow(em) : ""}${bandNote(em) ? " · " + bandNote(em) : ""}`);   // ink: --em text read 4.4:1 in light
  const hedge = ct(s.net), charm = ct(g.charm_flow_usd_per_day), vanna = ct(g.vanna_usd_per_vol_pt == null ? null : -g.vanna_usd_per_vol_pt);
  const cts = x => num(Math.abs(x), 0) + " " + market;
  $("stats").innerHTML = [
    tile("Hedging per 1% move", hedge == null ? "-" : cts(hedge), hedge == null ? "" : hedge >= 0
      ? "modeled: against a 1% move" : "modeled: with a 1% move", hedge == null ? "" : hedge >= 0 ? "var(--pos)" : "var(--neg)"),
    tile("Charm flow per day", charm == null ? "-" : (charm >= 0 ? "Dealers buy " : "Dealers sell ") + cts(charm), "modeled hedging from time decay alone", charm == null ? "" : charm >= 0 ? "var(--pos)" : "var(--neg)"),
    tile("Vanna: if IV rises 1 pt", vanna == null ? "-" : (vanna >= 0 ? "Dealers buy " : "Dealers sell ") + cts(vanna), "modeled hedging; the reverse if IV falls", vanna == null ? "" : vanna >= 0 ? "var(--pos)" : "var(--neg)"),
    tile("Zero gamma moved", !d || d.zero_gamma == null ? "-" : signed(d.zero_gamma * f) + " pts", `since the previous update${!d || d.net_change == null ? "" : "; net GEX " + money(d.net_change)}`, !d || d.zero_gamma == null ? "" : d.zero_gamma >= 0 ? "var(--pos)" : "var(--neg)"),
    tile("Put / call OI", r.pc_oi == null ? "-" : num(r.pc_oi), "open puts per open call"),
    tile("Put / call volume", r.pc_volume == null ? "-" : num(r.pc_volume), `puts traded per call ${volDay()}`),
    tile("ATM implied vol", (em.iv_now ?? em.daily_iv) == null ? "-" : num((em.iv_now ?? em.daily_iv) * 100, 1) + "%", "annualized, next expiration"),
    tile(`${esc(lab)} share of gamma`, near && s.gross ? num(100 * near.abs / s.gross, 0) + "%" : "-", "of all gamma expires next"),
  ].join("");
}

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
function renderBias(w){
  const b = w.result.bias, old = oldDay(w.result.summary.asof), dayLab = old ? `Bias from ${old}, an earlier session` : biasDay();
  if(!b){ $("biasCard").innerHTML = `<div class="eyebrow">${esc(dayLab)}</div><div>${stateHtml("empty", "No plan: no pre-open reading", `(${w.result.summary.status === "UNAVAILABLE" ? "the last calculation was unavailable: see Data health" : "this reading has no expected move"}). It appears with the next refresh that has levels and an expected move.`)}</div>`; return; }
  const rec = biasRecord(), col = rec && rec.proven ? BIAS_COLOR[b.bias] : "var(--ink2)", ref = b.ref;
  // the plain 1 sigma range, not one squeezed by regime and walls: over 78 graded market-days the squeezed one held 53
  // closes and the plain one 56 (23 Dec 2026). Before the open it is the Cockpit's range; in the session what is left of the day: the cone's own end,
  // priced by today's own options (gexsys/bias.py rest_of_day); the record beside it is the 9:30 AM plan's range
  const T0 = (trk && trk.stats && (trk.stats[market] || trk.stats.ALL)) || {}, emc = T0.em_close, end = b.cone[b.cone.length - 1];
  const emTxt = emc && emc.n ? ` · the 9:30 AM range held ${emc.k} of ${emc.n} closes (68% expected)` : "";
  const tb = T0.target_beat, tbTxt = tb && tb.n ? ` · beat "no change" ${tb.k} of ${tb.n} times` : "";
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
        <div class="bv-rec">${clear ? "Type of day, from the gamma side. No proven record yet." : near ? "Price is right at zero gamma, so the type of day is open." : "The net gamma and the distance to zero gamma do not both point one way."}</div>
        <div class="bv-day"><span>Direction lean</span><b style="color:${col}">${b.bias === "Bullish" ? "▲" : b.bias === "Bearish" ? "▼" : "◆"} ${b.bias}</b>${b.says_since ? `<span title="A change counts once it has lasted 15 minutes">score: ${esc(b.says)} since ${tm(b.says_since)}</span>` : `<span>${esc(String(b.confidence).toLowerCase())} confidence</span>`}</div>
        ${(r => r ? `<div class="bv-rec${r.below ? " c-warn" : ""}">${esc(r.text)}</div>` : "")(rec)}</div>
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
      : `<div>${stateHtml("empty", "No directional factor today", "Nothing in today's positioning leans either way, so the score is 0 and the bias is neutral.")}</div>`);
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
// never the paste: no look-ahead); a slot not yet due is not drawn. Darker = more net gamma, against the largest shown.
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
    + `<span><i class="lg-c none"></i>No levels saved (hover for why)</span><span>Underline: the cash session · darker: more net gamma</span></div>`;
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

// =====================================================================================================
// Terminal: pages, ticker, clock, command line, keyboard, explain drawer, and the pro modules
// (live table, track record, library)
// =====================================================================================================
const PAGES = [
  ["levels", "Levels", "LVL"], ["ladder", "Live table", "LIVE"], ["heatmap", "Heatmap", "HEAT"], ["screener", "Screener", "SCRN"],
  ["bias", "Bias", "BIAS"], ["track", "Alpha Ledger", "LDGR"], ["briefings", "Briefings", "BRF"], ["news", "News", "NEWS"], ["indicator", "Indicator", "IND"],
  ["library", "Library", "LIB"], ["glossary", "Glossary", "GLOS"], ["health", "Data health", "DATA"],
  ["quant", "Quant", "QNT"], ["cockpit", "Cockpit", "CKPT"], ["settings", "Settings", "SET"], ["sandbox", "Sandbox", "SBX"]];          // last, so number keys 1-9, 0 keep opening the same pages as before it existed
const pageName = p => (PAGES.find(x => x[0] === (p === "backtest" ? "track" : p)) || ["", ""])[1];      // the Alpha Ledger holds both
const NO_MARKET_PAGES = ["news", "indicator", "briefings", "library", "glossary", "track", "backtest", "health", "sandbox"];   // the Sandbox: each tile has its own
const pickP = v => v && typeof v === "object" ? v.price : v;
const curW = (mk = market) => data && (data.workers.find(x => x.market === mk && x.result) || data.workers.find(x => x.market === mk));

// ---------- clock and session state (New York)
// Times come only from the build's market calendar (gexsys/marketcal.py via data.calendar): the state changes and the
// cash sessions in UTC. Without them the page says the session is unknown instead of assuming 9:30 AM or 4:00 PM.
const etDay = d => isNaN(d) ? "Invalid Date" : (etDay.f || (etDay.f = new Intl.DateTimeFormat("en-CA", ET))).format(d);
function calState(d, cal){
  const st = (cal && cal.states) || [];
  if(!st.length || d < Date.parse(st[0][0])) return null;
  let i = 0; while(i + 1 < st.length && Date.parse(st[i + 1][0]) <= d) i++;
  // past the last change the export is too old to say (it covers 9 days)
  return i === st.length - 1 && d - Date.parse(st[i][0]) > 3 * 864e5 ? null : {state: st[i][1], next: st[i + 1] ? Date.parse(st[i + 1][0]) : null, then: st[i + 1] ? st[i + 1][1] : null};
}
function sessionPhase(d, cal){
  const ss = (cal && cal.sessions) || [], day = etDay(d), s = ss.find(x => x.date === day);
  if(!ss.length) return {phase: "session times unavailable"};
  if(!s){ const nx = ss.find(x => x.date > day); return {phase: "no cash session today", next: nx}; }
  const t = +d, o = Date.parse(s.open), c = Date.parse(s.close);
  return {phase: t < o ? "before the open" : t < c ? "cash session" : "after the close", session: s};
}
// the cash session a moment belongs to: the last one that opened at or before it (after its close, and before the next
// open, a reading still belongs to it); from data.calendar (marketcal). null when the calendar does not say.
function sessionOf(ms, cal){
  let best = null;
  for(const s of [...((cal && cal.past_sessions) || []), ...((cal && cal.sessions) || [])])
    if(Date.parse(s.open) <= ms && (!best || s.date > best.date)) best = s;
  return best;
}
// the futures session state at ms (data.calendar.states, from marketcal): RTH, ETH, CLOSED or HOLIDAY; null if unknown
function stateAt(ms, cal = data && data.calendar){ return stateSpan(ms, cal).state; }
// that state, when it began (ms) and the state before it
function stateSpan(ms, cal = data && data.calendar){
  let state = null, from = null, prev = null;
  for(const [t, s] of (cal && cal.states) || []){ const at = Date.parse(t); if(at > ms) break; prev = state; state = s; from = at; }
  return {state, from, prev};
}
const STATE_WORD = {RTH: "in the cash session", ETH: "overnight", CLOSED: "while the futures are shut", HOLIDAY: "on a holiday"};
// how old a number of this kind may be now (gexsys/freshness.py, data.freshness), in minutes; null: no limit applies
function ageLimit(kind, ms = Date.now(), d = data, st = stateAt(ms, d && d.calendar)){
  const F = d && d.freshness;
  if(!F || !st) return null;
  const t = kind === "levels" ? F.levels[STATIC ? "hosted" : "pc"] : F[kind];
  return t && t[st] != null ? t[st] : null;
}
// "42 min old: over its 35-minute limit overnight", or "" when within it (or no limit applies). Just after a change of
// state the new limit counts from the change, on top of the old state's (none: no limit yet): the first bars after the
// 6 PM reopen and the stock prices at the open arrive minutes later and are not behind
function overAge(atMs, kind, ms = Date.now(), d = data){
  const sp = stateSpan(ms, d && d.calendar), lim = ageLimit(kind, ms, d, sp.state), m = (ms - atMs) / 60000;
  if(lim == null || !isFinite(m) || m <= lim) return "";
  const since = sp.from == null ? Infinity : (ms - sp.from) / 60000;
  if(since < lim){ const was = sp.prev ? ageLimit(kind, ms, d, sp.prev) : null; if(was == null || m <= was + since) return ""; }
  return `${m < 120 ? Math.round(m) + " min" : dur(ms - atMs)} old: over its ${lim}-minute limit ${STATE_WORD[sp.state]}`;
}
// a plan not graded yet: before its close it waits for the close, after it for the grade (about an hour later)
const pendWord = date => { const c = data && data.calendar, s = [...((c && c.past_sessions) || []), ...((c && c.sessions) || [])].find(x => x.date === date);
  return s && Date.now() >= Date.parse(s.close) ? "closed, not graded yet" : "waiting for the close"; };
const dayName = iso => new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday: "short", month: "short", day: "numeric"});
// a time from before the current or most recent session: that session's day ("Fri, Nov 27"), else null. Never shown
// as today's: the page names the day and builds no present-tense sentence from it.
function oldDay(iso, nowMs = Date.now()){
  const cal = data && data.calendar, cur = sessionOf(nowMs, cal), t = Date.parse(iso || "");
  if(!cur || !isFinite(t)) return null;
  const s = sessionOf(t, cal);
  if(s) return s.date < cur.date ? dayName(s.date) : null;
  const first = (cal.past_sessions || [])[0];         // older than the calendar reaches: its own New York day
  return first && t < Date.parse(first.open) ? new Date(t).toLocaleDateString("en-US", {...ET, weekday: "short", month: "short", day: "numeric"}) : null;
}
// "YYYY-MM-DD HH:MM" in New York time, the format of the engine's next_publish_et
const etStampNow = () => { const p = {}; for(const x of new Intl.DateTimeFormat("en-US", {...ET, year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23"}).formatToParts(Date.now())) p[x.type] = x.value; return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`; };
function sessionLabel(d){
  const cal = (data && data.calendar) || {}, cs = calState(+d, cal);
  if(!data) return ["", ""];                          // the first answer is on its way: the time alone, not a warning
  if(!cs) return ["Session unknown", "warn"];
  if(cs.state === "RTH") return ["US cash open", "ok"];
  if(cs.state === "HOLIDAY") return ["Market holiday", "bad"];
  if(cs.state === "CLOSED") return cs.next && cs.next - d <= 3600e3 ? ["Daily break", "warn"] : ["Futures closed", "bad"];
  if(cs.then === "HOLIDAY") return ["Globex · holiday session", "warn"];     // a holiday morning: futures trade on to the halt
  const sp = sessionPhase(d, cal);
  if(sp.phase === "after the close" && cs.then === "CLOSED") return ["Globex · after the close", "warn"];   // until the futures' own stop
  const h = +d.toLocaleString("en-US", {...ET, hour: "numeric", hour12: false}) % 24;
  return [sp.phase === "before the open" && h >= 4 ? "Globex · Europe" : "Globex · Asia", "warn"];
}
function tickClock(){
  const d = new Date(), [lab, cls] = sessionLabel(d);
  $("clock").innerHTML = `<i class="dot dot-inl ${cls}"></i>${d.toLocaleTimeString("en-US", ET)} ET${lab && " · " + lab}`;
}
setInterval(tickClock, 1000); tickClock();

// ---------- ticker: both markets, always visible
function renderTicker(){
  if(!data) return;
  const cells = data.workers.filter(w => w.result).map(w => {
    const s = w.result.summary, L = w.result.mapped || s, em = (L.extras || {}).expected_move || {};
    const ref = L.futures_equiv_of_ref ?? s.ref_price, emd = em.daily_points_fut ?? em.daily_points;
    const rg = {POSITIVE: "+GAMMA", NEGATIVE: "-GAMMA", INDETERMINATE: "NO CLEAR"}[s.regime] || "-";
    const q = ckNowPx(w.market, w.result);
    return `<div class="tk${w.market === market ? " on" : ""}" data-m="${esc(w.market)}" title="Switch to ${esc(w.market)} (${w.market === "NQ" ? "N" : "E"})">
      <span class="sym">${esc(w.market)}</span><span class="px" data-px="${esc(w.market)}" title="${esc(q && q.live ? "Live estimate. " + CK_LIVE_TIP[w.market] : q ? `${q.src}, ${ckAtTxt(q)} ET` : `The price of the calculation at ${tmET(Date.parse(s.asof))} ET`)}">${q ? ckPxTxt(w.market, q) : num(ref)}</span><span class="rg ${esc(s.regime)}" title="${esc(regWord(s.regime))}">${rg}</span>
      <span><em>ZG</em> <b>${num(pickP(L.zero_gamma), 0)}</b></span><span><em>CW</em> <b class="c-pos">${num(pickP(L.call_wall), 0)}</b></span>
      <span><em>PW</em> <b class="c-neg">${num(pickP(L.put_wall), 0)}</b></span><span title="${esc(`Expected move ${emDay(em)}, 1σ${emWindow(em) ? " · " + emWindow(em) : ""}`)}"><em>EM</em> <b>±${num(emd, 0)}</b></span>
      <span class="tk-net"><em>NET</em> <b class="${s.net >= 0 ? "c-pos" : "c-neg"}">${money(s.net)}</b></span></div>`;
  }).join("");
  $("ticker").innerHTML = cells;          // data source, age and next paste are on each market page's header
  [...$("ticker").querySelectorAll(".tk[data-m]")].forEach(el => el.onclick = () => setMarket(el.dataset.m));
}
function setMarket(m){
  market = m; store.set("gex.market", m);
  // the per-page market toggles follow the site's switch (each page's own toggle can still pick another, or All)
  trkM = btM = stM = m; store.set("gex.trkm", m); store.set("gex.btm", m); store.set("gex.stm", m);
  render();
  if(trk && page === "track") renderTrack();          // a closed page redraws when it is opened (setPage)
  if(studies && page === "backtest") renderStudies();
  if(page === "quant") loadQuant();
}

// ---------- explain drawer: plain-English help for every module
const HELP = {
  regime: {title: "Gamma regime", tldr: "Does modeled dealer hedging lean against moves, or follow them?", isnt: "Not a direction call, and a model: the dealer side is assumed, not observed.",
    body: `<p>Options dealers hedge what they sell. When they hold <b>positive gamma</b>, their hedging buys dips and sells rips: it <b>leans against moves</b>.</p><p>With <b>negative gamma</b> they sell into drops and buy into rallies: it <b>follows moves</b>.</p><p>Nobody publishes which side dealers hold. The model assumes they own the calls and are short the puts, then tries four other guesses: calls count 25% less, puts count 25% less, today's options left out, the ETF's options left out. A side is named only when all five agree (once named, it stays until 15% less would turn it, so the label does not flicker). If not, it says <b>No clear regime</b> and why.</p><p><b>Holds unless calls count 32% less</b>: how wrong the guess would have to be for the side to turn. Bigger is safer.</p><p>Whether days really differ by regime is what the Alpha Ledger counts; there are too few positive days so far to say.</p><p><b>Zero gamma</b> is the price where the side would turn: with price right beside it, a small move can change the regime.</p>`,
    live: (w, s, L) => `Regime: ${regWord(s.regime)}\nZero gamma: ${num(pickP(L.zero_gamma))}\nPrice: ${num(L.futures_equiv_of_ref ?? s.ref_price)}`},
  reference: {title: "Reference price", tldr: "The price every level here is measured against.",
    body: `<p>Levels are computed from <b>index and ETF options</b> (SPX + SPY for ES, NDX + QQQ for NQ). The big number is the <b>futures-equivalent</b> price, converted with the measured futures / index basis, so the levels sit in futures prices.</p><p>Open interest is <b>from the last close</b>${STATIC ? " (OCC), with one implied vol per expiry from the VIX-family closes" : ", from your Tradier chain on this PC; each option's implied vol comes from its own Tradier quote (solved from the bid/ask mid, or Tradier's own greeks when only one side is quoted)"}. TradingView re-maps every level to your live chart, so the indicator lines stay aligned in real time.</p><p>The <b>expected move</b> is the 1-standard-deviation range implied by option prices for the session: options price about a 68% chance the close ends inside it. The Alpha Ledger shows how often it actually has.</p><p>After the close it is the next session's, from the last close to that one: ${STATIC ? "" : "with Tradier, priced by that session's own options; on the OCC estimate, "}one trading session at VIX1D (scaled by VXN for NQ), whatever the calendar gap: over 230 weekends that fitted better than counting calendar days (Backtest study weekend_move v1).</p>`},
  net_gex: {title: "Net gamma exposure", tldr: "How much dealers would have to trade for a 1% move, in dollars.", isnt: "A model of positioning, not observed trades: a map of where hedging pressure likely sits.",
    body: `<p>Adds up every option's gamma times its open interest, using the usual assumption that dealers are <b>long calls and short puts</b>. The result is the dollar amount of stock or futures dealers would buy or sell if price moved 1%.</p><p><b>Positive</b> = they trade against the move. <b>Negative</b> = they trade with it.</p>`},
  stats: {title: "Flow dashboard", tldr: "Translates the gamma model into contracts and flows you can feel on the tape.",
    body: `<p><b>Hedging per 1%</b>: futures contracts dealers trade for a 1% move. <b>Charm</b>: what dealers trade just from time passing (strongest into the close). <b>Vanna</b>: what they trade if implied volatility rises a point.</p><p><b>Put/call ratios</b> show protection demand. <b>ATM IV</b> is the market's volatility forecast. <b>Share of gamma</b> in the nearest expiration says how quickly levels can shift.</p>`},
  ladder: {title: "Level ladder", tldr: "Every level, sorted by price, with the price marked among them.",
    body: `<p><b>Key levels</b> come from all expirations: <b>call wall</b> (most call gamma above price), <b>put wall</b> (most put gamma below), <b>zero gamma</b> (the flip), <b>absolute gamma</b> (the biggest strike overall). How often each held is in the Alpha Ledger.</p><p><b>0DTE</b> levels use only today's expiring options: they are gone at the close. <b>Volume and OI walls</b> show where contracts actually trade or sit. <b>Max pain</b> and <b>expected move</b> add context.</p><p>The white marker is where price is now.</p>`},
  by_strike: {title: "Gamma by price", tldr: "Where the gamma sits, strike by strike.",
    body: `<p>Each bar is one strike's net gamma. <b>Blue</b> is positive (modeled hedging leans against moves there), <b>orange</b> negative (it follows them).</p><p>Hover for exact values, or switch to the table.</p>`},
  max_pain: {title: "Max pain", tldr: "The price where option buyers lose the most at expiration.", isnt: "A statistic, not a target.",
    body: `<p>For each expiration, the settlement price at which the options pay out the least in total (option holders lose the most). Some traders watch for a drift toward it into expiry; our bias study found no edge in it.</p>`},
  by_expiry: {title: "Gamma by expiration", tldr: "Which expirations hold the gamma.",
    body: `<p>A big share in today's or this week's expirations means the levels are driven by short-dated options and those levels go when they expire.</p>`},
  bias: {title: "Daily bias", tldr: "A transparent, rule-based read of direction and day type.", isnt: "A starting scenario, not a forecast and not advice.",
    body: `<p>Adds up a few positioning factors (the most-gamma strike, walls, vanna and 0DTE max pain) into a score. With no real lean it says Neutral rather than guess. The gamma side decides the <b>day type</b> (range, trend or pivot), not the direction.</p>
      <p><b>Charm flow</b> is listed as context only: it pointed up on 17 of 17 NQ and 16 of 17 ES sessions, so from the 21 Dec 2026 session it no longer counts toward the score.</p>
      <p><b>Is it right?</b> Study bias v1 replayed every session from 25 Nov to 18 Dec 2026 from its 9:30 AM ET snapshot (17 a market): no factor called the direction better than chance, and 17 sessions can prove only a large edge. Treat the lean as a scenario until the record shows more.</p>`},
  bias_chart: {title: "Range and levels", tldr: "How far the day usually gets, with the levels inside it.",
    body: `<p>The cone is the ±1σ expected move growing through the session. Before the open it is the whole day's, either side of the last close, as on the Cockpit; in the session it is what today's own options price for the time left (without them, a clock share of the daily move). Options price about one close in three outside it; during the day price leaves it more often. The line leads to the model's base case for the close; the card above counts how often it landed nearer than assuming no change.</p>`},
  factors: {title: "Factors", tldr: "Each ingredient of the bias, with its score and reason.", body: `<p>Positive scores lean bullish, negative bearish. "Day type" rows set the character of the session rather than the direction.</p>`},
  briefings: {title: "Briefings", tldr: "A written summary before the US open and before the Asia session.", isnt: "Not a forecast or advice: computed facts, frozen when written, and the NY AM brief graded after the close.",
    body: `<p><b>NY AM</b> at 9:00 AM ET: the regime and the side of zero gamma price is on, the three nearest levels with how often past sessions got that far (counted from the sessions since 2017 with a similar VXN or VIX, on the level's side of the open), the expected range, what changed since the last close (with the futures' overnight high-low in expected moves, from Yahoo's 1-minute bars, which run about 10 minutes behind), the last session as the lead record graded it (this PC's Tradier record; on the public site the OCC estimate's), who holds what, and today's US releases with the results already out, the auctions, the Fed and large reports. <b>Positioning</b>: the mark on each bar is the group's place among its own last 156 weeks (left = its shortest, right = its longest); "volume in 0DTE" is the share of the last session's option contracts that expired that same day, among the expiries the app reads (about 45 days); it needs this PC's Tradier chains. None of it is graded. <b>Asia</b> at 7:00 PM ET: the same for the next session, with the overnight Asia/Europe calendar. <b>Weekly</b> after the week's last close: how the market moved, in under 10 sentences. It also shows what was behind the move: each stock's share of the index move, sectors, earnings reactions, economic data and headlines from the biggest days. Those are measured links by weight and timing, not proof of cause.</p>`},
  regime_strip: {title: "Regime by half-hour", tldr: "The gamma regime the site had at every paste time of the last 5 trading days.", isnt: "A record of what was shown, not a forecast.",
    body: `<p>One cell per paste time, read from the levels ledger, which keeps a row for each one for good: the newest calculation at or before that time, within its age limit. <b>Blue</b>: positive gamma; <b>orange</b>: negative. Darker means more net gamma than the other cells. A hatched cell had no calculation in time, and its tip says why; a cell marked as written after its slot was filled in later from the calculations already saved. Hover a cell for its time, net gamma, zero gamma and the calculation's source.</p>`},
  calendar: {title: "Economic calendar", tldr: "Scheduled data releases that can override any level.",
    body: `<p>From ForexFactory. High-impact USD releases (CPI, payrolls, Fed) move NQ and ES the most.</p>
      <p><b>What options charge for each session</b>: the move priced from one cash close to the next, one standard deviation, in futures points. It is the price of the options through that day less the price of those through the day before, read like the Cockpit's expected move, so the first one is that number. If options are priced right, about 2 of 3 sessions close inside it. A session after a weekend or a holiday carries the closed days too. In the session it follows the live quotes; after the close it stands still, as priced in the last 15 minutes. It is what options cost, not a forecast.</p>
      <p><b>Hedging dates</b>: the next days on which a large block of options expires or resets, so dealer hedging and the levels change. Monthly options expire on the third Friday (in March, June, September and December that is quad witching, when the S&P 500 and Nasdaq-100 also rebalance at the close); VIX expires on the Wednesday 30 days before the next month's third Friday, at the 9:30 AM open; ES and NQ roll 8 days before the quarterly expiry; the JPMorgan Hedged Equity collar, a large SPX options position, resets on the last trading day of each quarter. All from exchange rules and the holiday calendar, nothing fetched; holidays move a date to the trading day before. Point at a date for its rule.</p>`,
    watch: ["Quad witching and the collar reset = the biggest one-day changes in positioning"]},
  macro: {title: "Backdrop", tldr: "What sits behind the levels today: volatility, the Fed, Treasury supply, large reports and cash in the system.", isnt: "Context, not a signal: nothing here changes a level or the bias.",
    body: `<p><b>VIX curve</b>: implied volatility for 9 days, 30 days and 3 months. A ratio above 1 is <b>inverted</b>: the near term is priced as the riskier part. VVIX is the volatility of VIX itself. Yahoo's values are delayed.</p>
      <p><b>Fed</b>: the bar runs from today to the end of the next meeting; the shaded part is the blackout and the bright end the meeting itself. The blackout is the Fed's own rule, from the second Saturday before a meeting through the day after it; officials don't speak on policy then.</p>
      <p><b>Auctions</b>: a high-yield figure and <b>bid-to-cover</b> (bids received for each dollar sold) against the mean of the last 6 auctions of the same kind. Bills are left out. The "tail" needs a price no free source gives, so it is not shown.</p>
      <p><b>Big reports</b>: names worth at least 1% of either index. "Each 1% it moves" is weight × futures price × 1%: what each 1% in the stock is worth in points, not a forecast of the move.</p>
      <p><b>Liquidity</b>: the Fed's assets less the Treasury's cash account and the overnight reverse repo. The three publish on different days, so each shows its own date. "Adds" is what each did to net liquidity in the week to its date: more Treasury cash or reverse repo takes money out.</p>`,
    watch: ["The curve inverting = traders paying up for protection now"]},
  posts: {title: "Trump posts", tldr: "Posts that have moved futures, tagged when they mention market topics.",
    body: `<p>Yellow tags flag market words (tariffs, the Fed, China, oil). Bullish/bearish is a keyword guess, shown only when clear: read the post before acting.</p>`},
  indicator: {title: "INTRAQ indicator", tldr: "The TradingView script that draws these levels on your chart.",
    body: `<p>Copy the code into TradingView's Pine Editor once (and again whenever the version changes). Then paste the levels payload (a new one every 30 minutes) into its settings: the indicator maps index levels to your live futures chart.</p>`},
  screener: {title: "Index drivers", tldr: "The handful of stocks that move NQ and ES, and how many points each is worth today.", isnt: "Not a forecast: the latest session's moves, turned into index points by each stock's weight.",
    body: `<p>A few giant companies make up most of the Nasdaq-100 and a big share of the S&P 500, so their moves <b>are</b> the futures' moves. This page shows the biggest weights in the index for the market you pick (NQ or ES at the top).</p><p><b>Index pts</b> = the stock's weight × its % move in the latest session × the futures price: roughly how many points of NQ or ES that stock explains. While the market is closed that is the last session's move, and each price shows its own time. The bars show who is lifting and who is dragging. <b>Pre / after</b> is the latest pre-market or after-hours move, and the line above it says what those moves imply for the future before the cash open. <b>Rel vol</b> is today's volume against the 3-month average (1.5× or more is highlighted).</p><p>Watch the <b>earnings</b> dates: when a top-five name reports after the close, NQ and ES often gap on it overnight.</p>`,
    watch: ["Top names all red but the futures green = a narrow move", "A mega cap reporting AMC: its options price the move, shown beside it"]},
  pastes: {title: "9:30 AM New York levels", tldr: "Any past session's levels exactly as they stood at the open, ready to paste.",
    body: `<p>Pick a date. The levels are from the last calculation before that day's 9:30 AM ET open, the same ones the Live record grades. <b>Futures</b> prices use the futures / index ratio frozen with that plan, the Cockpit's. A session before 28 Dec 2026 uses its first trades instead, on some days tens of NQ points off.</p><p><b>First touch</b>: when price first traded to the level after the open, and whether it had <b>bounced</b>, <b>broken</b> through or <b>stalled</b> 15 minutes later (a quarter of the move normal for that time decides).</p><p><b>Copy</b>, paste it into the indicator's <b>Levels payload</b>, and scroll your chart back to that day. The indicator marks it "Backtest" with the date and turns its alerts off. Live levels come back with the <b>Copy for TradingView</b> button at the top.</p>`,
    watch: ["Step day by day with the arrows and note which levels price respected", "A tag says which option chain made that day's levels"]},
  quant: {title: "Quant desk", tldr: "The few numbers a quant desk checks first, from your own data: how wide the market priced the move against how far it really went, tomorrow's vol forecast, and how fat the tails are.",
    body: `<p>Every number names its window, its unit, its sample size and when it was computed. Definitions are fixed in a versioned file in <b>studies/quant/</b>; its name and hash are under the cards, so any number can be rerun exactly.</p><p>This page is computed on this PC only: it reads Tradier data, which never leaves it.</p><p>Nothing here is advice. Model numbers are labeled as models.</p>`,
    watch: ["Implied − realized above zero: the market priced a wider move than it delivered", "A session move beyond ±1σ: a day the plan's expected move did not cover"]},
  quant_vol: {title: "Vol desk", tldr: "The move the pre-open plan priced, against the move that happened over the same session.",
    body: `<p><b>Implied</b>: the frozen pre-open plan's expected move (index points; its method, e.g. one session at VIX1D). <b>Realized</b>: reference price × √Σr² of 5-minute futures log returns over that same session: from the last cash close, through the night, to this one's.</p><p><b>Parkinson</b>: the same window from each bar's high and low, √(Σ(ln H/L)² / 4 ln 2).</p><p><b>Dealer γ P&amp;L (model)</b>: ½ΓS²(σ²<sub>real</sub> − σ²<sub>impl</sub>) = 50 × net gamma exposure × ((realized/ref)² − (implied/ref)²), dealers as a group. It assumes one vol for every strike.</p><p><b>GARCH(1,1)</b>: h<sub>t</sub> = ω + αε²<sub>t−1</sub> + βh<sub>t−1</sub> with Student-t errors, fitted by maximum likelihood on the last 1,000 daily index returns (Tradier). Long-run variance ω/(1−α−β), annualized over 252 sessions.</p><p><b>VIX premium</b>: VIX at a close against the S&amp;P 500's realized vol over the next 21 sessions; overlapping windows, so about n/21 are independent.</p>`,
    watch: ["A run of windows where realized beats implied: moves were bigger than priced", "Persistence near 1: a vol shock fades slowly"]},
  quant_odds: {title: "Level odds", tldr: "Each level of this session's frozen plan as a chance of being reached before the close, beside how often that kind of level really was.",
    body: `<p><b>Touch by close</b> (a model): the price as a martingale whose move over the window is the plan's implied move; the chance of reaching a level H from S is the first-passage probability Φ((m−b)/s) + (S/H)·Φ((−b−m)/s) above (mirrored below), b = ln(H/S), s = implied move / price, m = −s²/2. Before the open it uses the plan's price and the session's part of its move (0.78 of a close-to-close move: in 2,006 sessions since 2019 the rest came overnight); in the cash session the index now and the move today's own options price for the time left (without them, the plan's move by the share of the session left). A level the session has already reached says <b>touched</b>.</p><p><b>First</b>: for the nearest level above and below, the chance the upper one is reached first, (S−L)/(U−L).</p><p>The plan is the session's one plan in the Alpha Ledger, the same levels the rest of INTRAQ shows for that morning.</p><p><b>Record</b>, beside it: over the ledger's graded sessions before this one, how often that kind of level was touched (the level between the plan's price and the cash session's range) and, once touched, how often the close stayed on the plan's side (held), with 95% Wilson intervals and n. <b>Model at plan</b> is the model's average chance over the same sessions: if it sits far from the touch rate, the model is miscalibrated.</p>`,
    watch: ["The nearest level's chance above 50% with a record that agrees", "Model at plan far from the touch rate: trust the record over the model"]},
  quant_flow: {title: "Who bought, who sold", tldr: "Which side customers took in today's option trades, and what that leaves dealers holding.", isnt: "Not used by any level or the regime. Not advice.",
    body: `<p>Nobody publishes what dealers hold, so the levels assume they own the calls and are short the puts. This card counts instead. Every trade near the money arrives with the bid and ask it met: above the middle, a customer bought; below it, a customer sold. The dealer took the other side.</p><p><b>From today's trades</b>: the gamma dealers picked up since 9:30 AM ET. <b>The levels assume</b>: the gamma from yesterday's open interest and the usual guess. Opposite signs mean today's trades are working against the regime shown.</p><p>QQQ and SPY contracts are converted to index size. A trade between two customers, or one leg of a spread, is counted the same way, so this is an estimate too. A test written down beforehand compares both numbers with the afternoon's range; it needs 60 sessions.</p>`},
  quant_edge: {title: "Edge lab", tldr: "Does each system signal beat its baseline? One pre-registered study per row, with a plain verdict.",
    body: `<p>Each row is a study written down before its result. <b>Too few (n)</b>: below the study's minimum sample, so no test is run. <b>Edge</b>: the hit rate's Wilson interval, widened for every test ever run (the Šidák level 1 − 0.95<sup>1/N</sup>, N from <b>studies/rules/tries.json</b>), clears the baseline. Otherwise <b>no edge found</b>, a valid result.</p><p>The ring is sessions collected against sessions needed: the study's minimum, or the sample that would show the effect written in the study with 80% power at the same Šidák level the verdict uses. The interval shown beside a rate is the usual 95% one; the verdict uses the wider Šidák interval, so a 95% interval that clears the baseline can still read "no edge found". <b>Chance at least one is luck</b> = 1 − 0.95<sup>N</sup>: exact if the tests were independent; they are not (a rule's grid points move together), so read it as an upper-bound style figure.</p><p>The wall rows come from the level-reaction study on Alpha Ledger, Edge tests, with that study's own verdict.</p><p><b>Hypothetical strategies</b>: each rule is written down in <b>studies/rules/</b> before its first run and registered as one more try. A trade row's verdict needs at least 30 trades, a Šidák-level hit-rate interval above 50% and a <b>Deflated Sharpe</b> above 95% (the Sharpe ratio discounted for the number of tries). <b>Per trade</b>: average dollars for one contract with its Newey-West standard error. <b>Half-Kelly</b>: half the Kelly fraction from the lower end of the hit-rate interval. The pair row is a cointegration test only: no pair rule is registered while the two indices are not cointegrated. Everything here is hypothetical, not advice.</p>`,
    watch: ["A ring filling up: a verdict is coming", "\"No edge found\" with a full ring is an answer, not a failure"]},
  quant_day: {title: "Levels through the day", tldr: "How far each level moves from one half-hour to the next, and how often a level was reached by the close from each half-hour, beside the model's chance at that time.",
    body: `<p><b>Stayed</b>: over finished sessions, each half-hour of the cash session (9:30, 10:00, … the close) against the next: the share of steps where the level moved at most 25 index points (NQ) or 5 (ES), with its 95% range and n steps. <b>Median move</b>: the typical step, in index points. <b>Kept 9:30 to close</b>: sessions where the level stayed within that distance of its 9:30 value at every half-hour, out of the sessions that have every half-hour.</p><p><b>Touch odds by half-hour</b>: at 9:45 and each half-hour after it, the model's chance that each level (ZG, CW, PW, Ab1) is reached before the close, from the index's price in the minute before and that half-hour's one-session expected move times √(share of the session left). Level odds above takes today's own options instead, which price a smaller move late in the day; this table still tests the clock. <b>Touched by close</b> is how often it really was (the level between that price and the index's high and low to the close), with its 95% range. The same level is scored at many half-hours of one day, so each range resamples whole sessions (seeded): the sessions, not the rows, are the sample size. A price two levels share counts once. If Model sits well above Touched, the model's odds run high at that time of day. <b>Brier</b>: the mean squared gap between the chance and what happened (0 is perfect; always saying 50% scores 0.25).</p><p>From this PC's levels ledger (the shown source's calculation at each half-hour, never a later one) and the public archive's index 1-minute bars. Rows the backfill wrote from saved snapshots are counted as rebuilt. It describes what happened; it is not a tested edge.</p>`},
  quant_options: {title: "Options", tldr: "The at-the-money smile, the straddle's Greeks and what one day's move does to it, from the latest saved quotes.",
    body: `<p>From the newest Tradier chain the app saved (no extra call), the nearest PM expiry at least a day out. The <b>forward</b> comes from put-call parity, as the levels use it: C − P = DF·(F − K). Each strike's <b>gap</b> from that line is compared with half the call's spread plus half the put's; inside means the quotes agree with parity.</p><p><b>Smile</b>: our Black-76 IV from each out-of-the-money mid (solid), Tradier's (dashed) and the IV of LSE's last trade before the quotes (ticks). <b>Greeks</b>: one at-the-money straddle, x100, against the forward; Tradier's are against their own index quote, which can be stale out of hours.</p><p><b>Taylor P&amp;L</b>: Δ·dS + ½Γ·dS² + Θ for a one-day move of the forward by ±1σ, beside a full repricing; the gap is the Taylor error (gamma grows as expiry nears, the expansion holds it fixed). Hypothetical, not advice.</p>`,
    watch: ["Strikes outside the parity bound: stale or one-sided quotes", "LSE ticks far from our line: trades away from the mid"]},
  quant_regime: {title: "Regime", tldr: "Is the market calm or stormy right now? A two-state model of 5-minute returns, using only what was known at each bar.",
    body: `<p>A hidden Markov model with two states, <b>calm</b> and <b>stormy</b> (the one with the larger swings). Its parameters are fitted on up to 20 earlier sessions, never the one shown. The ribbon is each bar's <b>filtered</b> chance of stormy: computed from that bar and the bars before it only, so it never redraws with hindsight.</p><p><b>Big prints</b>: 5-minute moves of more than 3 calm standard deviations. For each, Bayes' rule: the <b>prior</b>, written down before the print, is the model's chance of a switch into stormy at that bar; the <b>posterior</b> is that chance after seeing the print. A small posterior means one big bar alone did not change the regime.</p><p>Futures returns from the levels' own contract; the price gap at a roll is left out.</p>`,
    watch: ["Stormy = the model reads recent 5-minute moves as the wide state", "It describes the last bars; it was not tested as a forecast"]},
  studies: {title: "Edge tests", tldr: "Do the 9:30 AM levels give an edge? Tested against random levels, split by conditions, and as a rule, with the sample each still needs.",
    body: `<p>Each study was fixed in a written definition file before any result (its hash is on its card, so any result can be rerun exactly). They use only what was known before each session's 9:30 AM open, checked by a look-ahead audit on every build.</p><p><b>No proven edge yet</b> means no study has an interval that excludes zero, or a split or rule that survives its correction for the number of tests. That is a valid result: with few sessions, real edges and noise look alike.</p><p>Every trade on this page is hypothetical. Nothing here is advice.</p>`,
    watch: ["The verdict stays \"no proven edge yet\" until a study has enough sessions", "A study with too few sessions shows its count only, never a rate"]},
  studies_need: {title: "Sample needed", tldr: "How many sessions each study has, how many it needs, and when that is reached at today's rate.",
    body: `<p><b>Levels vs random:</b> the level type touched most often needs 20 touches before its rate is shown. <b>When it works:</b> the split closest to testable needs 20 sessions in its smallest group. <b>Rule tester:</b> 20 training sessions, then 30 out-of-sample trades, at today's touches per session.</p>${STATIC ? "" : `<p><b>Regime and the day's range, regime and the next half hour, first-expiry levels vs plain strikes</b>: written down on 23 Dec 2026, before any session they use. They count sessions from 28 Dec on and show counts only until the minimum. Then each runs once per market and that result stays. This PC only.</p>`}<p>The dates count trading days from the last data day. They are best cases: a rate seen over a few weeks can change, and the rule tester trades at most one position at a time, so it usually needs more.</p><p><b>Paused</b> replaces the date when the record a study reads has stopped growing: more than 5 sessions have closed since its newest graded session. A date would assume new sessions that are not coming; the row's ? says why the record stopped.</p>`,
    watch: ["Dates move as the touch rate changes", "Reached means the study can report, not that it found anything"]},
  study_levels: {title: "Levels vs random levels", tldr: "Does price turn at a 9:30 AM level more often than at a random level the same distance away?",
    body: `<p>For each level type: how often price, on first reaching the level during the cash session, turned back 4 tolerances before a 1-minute close beyond it. <i>Random</i> is the same rule at random levels from the same sessions, on the same side and distance from the open.</p><p>The difference has a 95% interval from resampling whole sessions (touches on one day are not independent). <b>n&lt;20</b>: fewer than 20 touches, no rate shown. <i>Shifted</i>: the same with the levels moved by the typical futures mapping error, so a result that depends on a few points is visible.</p><p><b>Start at</b> (Tradier record): the same test from a later half-hour, with that half-hour's levels from the levels ledger and the price just before it. A level already traded earlier that day is set aside. An edge there must also survive the correction across every half-hour and level tested.</p>`,
    watch: ["An interval that includes 0 is no proven edge", "A later half-hour has fewer touches left: expect n<20 more often", "Compare the shifted results: a real level effect survives a few points"]},
  study_splits: {title: "When it works", tldr: "Is the level effect different on some days: regime, volatility, events, opex, weekday?",
    body: `<p>Seven splits, each known before 9:30 AM, registered before any result: gamma regime, distance from zero gamma, the VIX / VXN third (cutoffs from the past year only), USD high-impact event days, weekday, opex week and the 0DTE share of gamma.</p><p>A split is tested only when every group has 20 sessions, by shuffling whole sessions between groups 10,000 times. With many tests some look good by chance, so Benjamini-Hochberg at q = 0.10 decides which survive; only survivors show their groups' differences.</p>`,
    watch: ["\"Not enough data\" is shown with each group's count", "Event day and 0DTE share started recording on Nov 19, 2026"]},
  vixspx: {title: "VIX vs S&P 500, 5 years", tldr: "How the market's fear gauge and the S&P 500 moved together over five years. Hosted site only.", isnt: "A historical chart, not a signal; not investment advice.",
    body: `<p>Daily closes of the <b>S&amp;P 500</b> (left axis) and the <b>VIX</b> (right axis), on the days both have, over the five years up to the newest one. <b>Indexed to 100</b> rescales the S&amp;P 500 so the first day is 100.</p><p><b>Percentile</b>: the share of the five years' VIX closes at or below today's. <b>Daily correlation</b>: how the S&amp;P 500's daily % change and the VIX's daily point change move together (-1 = always opposite). The VIX usually rises when stocks fall.</p><p>Both series are fetched by the hosted build on GitHub's servers; their sources and dates are named under the chart. Shaded bands mark stretches when the VIX closed above 30.</p>`},
  study_rules: {title: "Rule tester", tldr: "A written trading rule replayed on 1-minute bars, scored only on sessions it was not tuned on. Hypothetical.",
    body: `<p>The rule fades the first touch of a 9:30 AM level: short a level above the open, long one below. Fills are deliberately conservative: entry at the next bar's open plus a tick, stop and target a tick worse, the stop first if both are inside one bar, fees on every trade.</p><p>Eight settings (stop, target, time exit) are compared on past sessions only; the best one trades the next session, then the window grows by a day. Only those next sessions are scored. Under 30 such trades nothing is shown but the count. The p-value is also shown multiplied by every setting ever tried, so trying many rules cannot manufacture a result.</p><p>Hypothetical: no order is ever placed, and nothing here is advice.</p>`,
    watch: ["In-sample far above out-of-sample means the settings were fitted to noise", "R is the distance from entry to the stop"]},
  archive: {title: "History archive", tldr: "INTRAQ's own options history, saved every trading day since Nov 18, 2026.",
    body: `<p>Free options-chain history does not exist, so the site keeps its own. After 5:15 PM ET every trading day it saves, per market: the snapshot the 9:30 AM plan used, the one nearest noon and the last one before the close (levels, ranked levels, expected move, regime, the gamma profile and the 9:30 AM futures mapping), the list of every snapshot it chose from, and 1-minute bars for the future (the whole overnight-to-5:00 PM day) and the index (the cash session).</p><p>Files are only ever added, never changed: each day has a manifest with a SHA-256 fingerprint of every file, and a check fails if any saved file changes. Futures bars name their contract and flag roll weeks. Studies on this page say how many sessions they need and how many exist.</p>`,
    watch: ["A study needs enough sessions before its result means anything", "Missing days are listed, never skipped quietly"]},
  pastes_week: {title: "Whole weeks", tldr: "A week of 9:30 AM levels in one paste, each day drawn on its own day.",
    body: `<p>One paste holds every day of the week. On the chart, each day's zero gamma, call wall, put wall, abs gamma and top three call and put levels are drawn only across that day's cash session, so Monday's levels never run into Tuesday's.</p><p>The panel reads "Backtest week" with the dates and alerts stay off. Click <b>Copy for TradingView</b> at the top to go back to live levels.</p>`,
    watch: ["Scroll day by day and note which levels price respected", "Compare with the reaction stats on Alpha Ledger, Live record"]},
  level_history: {title: "Level history", tldr: "Each past session's key levels and how that day traded around them.",
    body: `<p>For every session since the track record started: zero gamma, the call and put walls and the absolute-gamma strike from the last calculation before the 9:30 AM ET open, the ±1σ expected-move band, and the day's range and close. A wall <b>held</b> when price reached it and closed back on its side, <b>broke</b> when it closed through, and was <b>not reached</b> otherwise.</p><p>The chart puts each day side by side: the gray column is the expected-move band, the line is the day's range with a tick at the close, and the colored dashes are that day's levels. A level far outside every day's range is left off the chart (it is still in the table).</p><p>Levels are calculated on the index (NDX / SPX) and converted to NQ / ES with today's basis (today's row with the one frozen at its open, as on the Cockpit), so they line up with a back-adjusted continuous chart (NQ1! / ES1!). The TradingView indicator draws the last few sessions' levels on the chart ("Past sessions' levels" in its settings).</p><p><b>Where each day comes from.</b> The Alpha Ledger's own plan for that session, so both pages always agree: untagged from the first full chain (until 19 Nov 2026), ${STATIC ? "" : "<b>Tradier</b> from this PC's full quoted chain, "}<b>estimate</b> from OCC open interest with one VIX-family vol per expiry. Point at a tag for its name. A day no record saved before its open is counted in the header as "not saved"; point at it for the dates. Each record's grades are on the Alpha Ledger, Live record.</p>`,
    watch: ["Whether price closed beyond a wall it touched", "Days that closed outside the gray band were bigger than the options priced in"]},
  plan: {title: "Today's plan", tldr: "The regime, the key levels and what each side of them means, built from the latest data.",
    body: `<p>The plan uses the first expiry's levels (the same C / P / Ab as the TradingView indicator) and the gamma flip. Each line is a zone: <b>above C1</b>, <b>between the flip and C1</b> (positive gamma), <b>between P1 and the flip</b> (negative gamma) and <b>below P1</b>. The words say how modeled hedging works there, not what price will do. The highlighted line is where price is now.</p><p><b>Day range ±1σ</b> is the range the options market prices in from the previous close. <b>Data today</b> lists the medium- and high-impact US releases still ahead; <b>Earnings ahead</b> lists drivers reporting before the next open, with the move their options price in and what that is worth in index points.</p><p><b>Held</b> beside zero gamma or a wall is its own record: how many of its first touches after 9:30 AM ET held (price turned back), from the same study as Levels vs random on Alpha Ledger, Edge tests (rules: studies/level_reaction/v2.json; every session in the ledger, whichever option chain made its plan). Point at a count for its sessions and the last one it includes. Below 15 touches it shows the counts only; the share appears from 15. C, P and Ab levels show none here: the study counts the all-expiry ranking, and these are the first expiry's strikes. A count, not a forecast: it does not say this touch will hold.</p><p><b>Thin</b> marks a C or P level with under 5% of the first expiry's strongest one behind it, common on one side by the afternoon. It is still the largest of its side, but it can jump to another strike at any reading. Point at it for its share.</p>`,
    watch: ["Held 1 of 2 = two first touches so far, one held: far too few to lean on"]},
  level_map: {title: "Level map", tldr: "Where price sits among today's levels, drawn to scale.", isnt: "A picture of the model, not a forecast.",
    body: `<p>One vertical price scale, centered on the reference price and reaching 3.3 expected moves each way. Each line is a level: the <b>call wall</b> and <b>C1</b> in blue, <b>zero gamma</b> (and the 0DTE <b>flip</b> when there is one) dashed gray, <b>P1</b> and the <b>put wall</b> in orange; each label gives its price. A level beyond the scale is pinned to the edge with an arrow. The area above zero gamma is shaded blue (positive gamma), below it orange (negative gamma). The gray band is the day's ±1σ range.</p><p><b>The field.</b> The vertical axis in the middle is the meridian, and the price is the bead on it. The strip of color on the meridian is the model's net gamma at each strike (blue positive, orange negative; deeper color = more gamma, so the walls are where it is deepest). The curve is the model's total gamma if the price were at each level: right of the axis positive, left negative, so it crosses the axis at zero gamma. Point at the field, or tap it, for the exact numbers at any price; the strike value is rounded to 1% of the largest strike.</p><p>It shows the same numbers as the cards and the plan, so you can see the distances at a glance.</p>`,
    watch: ["How far price is from zero gamma compared with the gray band", "Which wall price meets first"]},
  changes: {title: "What changed today", tldr: "Every level that moved since the futures session start (the evening before), and when.",
    body: `<p>Each line is a level that moved and stayed moved for at least two snapshots: C1 / C2, P1 / P2, Ab1, the 0DTE flip, zero gamma, the walls, and the regime. <b>9:30 AM plan</b> shows where the main levels stood when the cash session began, so you can see how far the map has drifted. A level that goes back and forth between the same two places is one line, at its newest move, with how often: <b>5× since 10:54 AM</b> means two strikes of about the same size take turns as that level. A grey line is a level read at a new place once: it is confirmed, or gone, at the next reading. <b>Left out</b> counts the steps of one strike that the QQQ or SPY ratio made alone: near the middle between two index strikes a hundredth of a percent in the ratio moves the same contracts from one to the other and back. The TradingView indicator draws those open levels as faint ghosts.</p>
      <p><b>Why it moved</b> (the muted line; on the Cockpit, point at a change): the change against the pass just before it, split into five parts that add up to the whole. They are taken one at a time in a fixed order: <b>contracts in or out</b> first for the ones that left (an expiry that ended, open interest gone: taken out at the old price, so they never count as price), then <b>open interest</b> (the same contracts' open interest from the new pass), then <b>price</b> (the new reference price), then the <b>ETF conversion</b> (QQQ or SPY options rescaled and grouped onto the index strikes at the new ratio), then the contracts that joined (a new listing, added to <b>contracts in or out</b>), and last <b>IV and time</b> (the remaining contracts' new IV, time to expiry and forward). Shown largest first. Another order would split the same change a little differently; this one is fixed.</p>
      <p>A strike level (C1 to Ab1, the walls) shows its own gamma at the new strike, why it now leads, and at the one it left: net gamma for C and P, total gamma for Ab1, call or put gamma for the walls. A wall moves only once another strike is over 5% bigger or price crosses it, so its split shows the last step, not the whole build-up. A ranked level also counts neighbouring strikes within a band; the split is of the strike's own gamma, in dollars per 1% move. Zero gamma and the 0DTE flip show points; their price part is always near zero, because the crossing is found over a range of prices from the positions themselves, not from where price stands. Open interest changes once a day, before the open, so during the session it reads "open interest unchanged". Every contract is repriced with the engine's own formula, and the split must give back both passes' own numbers, or it says "split unavailable" with the reason.</p>`,
    watch: ["ETF conversion = QQQ or SPY strikes moved with the ratio, not new positions", "Contracts in or out = an expiry ended or a listing was added", "Open interest unchanged = the move came from price, IV and time"]},
  glossary: {title: "Glossary", tldr: "Every term on this site and on the indicator, in one line each.",
    body: `<p>Search a word, pick a topic, or jump to a letter. Each term says what it means, which topic it belongs to and where you see it (a page, a tag on the indicator, the hover box...). <b>Lesson →</b> opens the Library lesson that explains it from zero.</p><p>Every Explain panel lists the glossary terms it mentions; click one to jump straight here.</p>`},
  library: {title: "The Library", tldr: "A short course that explains everything on this site from zero.",
    body: `<p>Six chapters: options basics, dealers and the Greeks, gamma exposure, volatility, the INTRAQ levels (C / P / Ab, first expiry, gamma zones) and using INTRAQ day to day. Start with <b>What an option is</b> and follow them in order, or search for a topic. Each lesson ends with a quick check; answer it correctly and the lesson is marked as read. Your progress is saved in this browser: the lessons read, the quick checks answered right, each chapter's count on the course path, and <b>Continue</b>, which opens the first lesson you have not read yet.</p><p>Every Explain panel links to the matching lesson, so you can jump from a number on the screen straight to the idea behind it. Each lesson links back: its terms in the glossary, the Explain panels that suggest it, and for a formula its section of the methodology (docs/METHODOLOGY.md on GitHub).</p>`},
  about: {title: "About", tldr: "Which version this is, where its data lives on this PC, and how to update.",
    body: `<p>INTRAQ never updates itself. When the About card says GitHub has newer commits, run <b>git pull</b> in the folder and start it again. Everything it keeps is in one folder on this PC (snapshots, both track records, studies, logs); <b>python -m gexpro backup</b> zips the parts worth keeping, and <b>python -m gexpro restore</b> puts them back without overwriting anything.</p><p>Not investment advice. Levels are estimates.</p>`,
    watch: ["A newer version on GitHub = git pull, then start it again"]},
  mathcheck: {title: "Math check", tldr: "Re-derives the numbers with code that shares nothing with the engine, after every cash close, and says whether every one matches.", isnt: "A check of the arithmetic, not of the market: a difference is a bug to look at, not a market signal.",
    body: `<p>Nineteen independent recounts run on this computer, one after the other, in about thirteen minutes: the pricing formulas, the session's expected move from the raw answers it was read from, the OCC + VIX-curve levels from the raw OCC and Yahoo answers, the smile path (from made-up rows and from the LSE trades this PC saved), the live data and the TradingView paste end to end, the track record's plans and grades, the Alpha Ledger's joined count, 9:30 levels and first touches, the LSE stream, the newest Tradier pass, the Quant tab, every Heatmap column, the levels and prices every page shows against the Cockpit's, every levels-ledger row, the Daily Bias, the Cockpit gauges, the level bands, the registered studies' rules and the day's live futures prices. Each shares only the raw inputs with the engine (tools/check.py).</p><p>It runs by itself after every cash close (outside the session and the hour before it; again 2 hours later if a step could not finish), and when you press Run. The last result is kept across restarts. "All match" means every number agreed within its tolerance, fixed before the first run; "skipped" is not a pass (e.g. no saved data yet). Only on this computer: the hosted site never runs it.</p>`,
    watch: ["All match = every number agreed", "Skipped (amber) is not a pass", "A difference names the number and both values (show the output)"]},
  health: {title: "Data health", tldr: "Every outside source, when it last worked and whether its last try failed.",
    body: `<p>${STATIC ? "This site uses only free sources: OCC open interest for the options chains" : "On this PC the options chains are your Tradier account's full quoted chains (read-only), checked against OCC open interest and LSE's implied vols, with the free OCC estimate as the backup"}, Yahoo Finance for prices, candles and the VIX family, ForexFactory for the calendar, Truth Social for posts, slickcharts for index weights and the CFTC for positioning. When one fails, its page keeps the <b>last good copy</b> instead of going blank, so a failure is easy to miss. This page shows each one.</p><p><b>Green</b> = working. <b>Amber</b> = late (no new data for longer than usual) or working only partly, e.g. on a backup source. <b>Red</b> = the last try failed. A red dot on <b>Data health</b> in the menu means something failed.</p>`,
    watch: ["Red options chain = levels and the TradingView paste are not updating", "The CFTC's positions are normally 2 to 8 days old: that is still green"]},
  track: {title: "Live record", tldr: "What INTRAQ said before each open, graded against what the market did.", isnt: "Not trades: each morning's plan, frozen before the open and graded once after the close.",
    body: `<p>At every session, the levels from the <b>last calculation timestamped before 9:30 AM ET</b> are frozen as that day's plan: expected move, regime, walls, zero gamma, bias. After the close, the plan is graded against the index's open, high, low and close, and never changed.</p><p><b>One plan per session.</b> The option chain behind the plans has changed over time, so each session uses one plan by a fixed order, never by its result: a live plan before a rebuilt one, then ${STATIC ? "the first full chain, then the OCC estimate" : "the first full chain, then Tradier's, then the OCC estimate"}. The bar under the days shows which.</p><p><b>Rebuilt</b> plans were frozen late, from data saved before the open. They are counted apart, never in the headline figures.</p><p>Everything is in index points (NDX for NQ, SPX for ES), so the futures basis can't flatter or hurt the result. Small samples lie: the 95% range shows how uncertain each rate still is.</p>`,
    watch: ["The 95% range narrows as sessions add up", "Click a day in the strip for its 9:30 levels and what price did at each"]},
  track_scorecard: {title: "Scorecard", tldr: "Each claim the model makes, and how often it came true.",
    body: `<p><b>The bars:</b> the dark mark is our rate, the grey band its 95% range (where the true rate may lie, given so few sessions), the red tick what it has to beat. A band that holds the tick proves nothing either way; it turns blue when all of it is better, orange when all of it is worse.</p><p><b>Expected move:</b> a fair one-sigma band should contain the close about 68% of the time. Much more means the band is too wide; much less, too narrow.</p><p><b>Regime:</b> the model says negative-gamma sessions should range wider than positive-gamma ones, measured in expected moves.</p><p><b>Walls:</b> a wall is <i>touched</i> when price trades within 5% of an expected move of it, and <i>held</i> when the close stays on the near side. <b>Held to within 5%</b> is stricter: price may never go further past the wall than 5% of an expected move, at any time in the session. "64% past" in the table below is that furthest point.</p><p><b>Plain levels:</b> the same test on price levels with no options meaning, run on every session in the backtest history (SPX from 1990, NDX from 2001) at the same distances from price as the walls actually touched. A real wall should beat this. History uses the previous close and the 30-day vol index, so it is a close match, not an exact one.</p><p><b>Bias:</b> only Bullish and Bearish calls are graded, against the close vs the plan's price. Compare it with the baseline, which always picks the more common direction.</p>`},
  track_moves: {title: "Daily move vs the expected band", tldr: "How far each session moved, measured in expected moves.",
    body: `<p>Each bar is one session's move from the plan price to the close, divided by the plan's expected move. The shaded strip is ±1σ. Bars that closed outside it are amber. A fair band has about a third of bars outside, roughly evenly up and down.</p>`},
  track_reactions: {title: "How price reacted at each level", tldr: "Do GEX levels actually stop or attract price more than any other strike?",
    body: `<p>For every level in the 9:30 AM plan, the first time price traded to it after the open, the page checks where price was 5, 15 and 60 minutes later: back on the side it came from (<b>bounced</b>), through the level (<b>broke</b>), or close to it (<b>stalled</b>). The bar is a quarter of the move normally expected over that time, so a few ticks of noise don't count.</p><p>The comparison that matters is the gray number: what <b>random strikes at the same distance</b> from the open did on the other days. Strikes are round numbers and price often pauses at round numbers anyway, so a level only has an edge if it beats them.</p><p>A verdict appears only with ${15}+ touches and when the gap from random survives a correction for testing every level type and horizon at once, so pure chance shows a false verdict on at most 1 page in 20 (errors are clustered by day, as NQ and ES move together). A real 13-point edge typically takes about 120 sessions to confirm. Until then, treat the rates as anecdotes.</p><p>The four key levels go back to the first saved plan; the other level types begin when full 9:30 AM pastes began to be saved.</p>`,
    watch: ["Bounced well above random = a level that has tended to hold", "Broke well above random = a level that tends to give way, not hold", "No edge = no different from any other strike so far"]},
  track_split: {title: "Where it worked", tldr: "The same results split by gamma regime and plan confidence.",
    body: `<p>Shows whether the band and the bias did better on some kinds of day. Groups here are small, so a big gap between them can easily be chance until there are many more sessions.</p>`},
  track_sources: {title: "Where the plans come from", tldr: "Which option chain made each plan, and how each chain's own record looks.",
    body: `<p><b>The first full chain</b>: every option's quote, free until its provider closed it on 19 Nov 2026. ${STATIC ? "" : "<b>Tradier chain</b>: this PC's full quoted chain, frozen at about 10:00 AM ET from the last calculation before 9:30. When this PC is off, the private GitHub repo captures the chain at 9:20 AM ET; GitHub's upload time proves it was made before the open, so that morning still counts as live. "}<b>OCC estimate</b>: open interest with one VIX-family vol per expiry, graded on GitHub, so it needs no PC. It keeps one call and one put level (C1 and P1), and its ±1σ is the index × VIX1D × √(1/252) (NQ also × VXN / VIX), so its band is not the full chain's method.${STATIC ? "" : " <b>OCC + LSE vols</b>: the same open interest with each strike's own vol from the previous session; graded for comparison only."}</p><p><b>In the ledger</b> counts the sessions read from that chain. <b>All it graded live</b> is its whole own record, also on days the ledger reads another chain.</p>${STATIC ? "" : "<p><b>Real chain vs estimate</b>: on sessions both graded, the two are compared one to one (study tradier_vs_occ v1, written before any result; a verdict only from 20 paired sessions). Tradier data stays on this PC and in a private GitHub repo.</p>"}<p>23 and 24 Nov have no plan from any chain. The early close of 27 Nov was graded with a full session's ±1σ.</p>`},
  track_log: {title: "Every session", tldr: "The plan and its grade, one row per market per day.",
    body: `<p><b>Close</b> shows the close and how far it moved from the plan's price in expected moves (σ). <b>In band</b> means the close landed inside ± one expected move. Hover a wall result to see its price.</p><p>A plan marked <b>rebuilt</b> was frozen after the open from snapshots saved before it. Its data is still timestamped before the open, so no later information is used.</p>`},
  backtest: {title: "Historical backtest", tldr: "Decades of data on how well implied volatility predicts the next day's range.", isnt: "Not a test of the GEX levels: it grades the implied-volatility band, which has decades of history.",
    body: `<p>Free history of option open interest doesn't exist, so the gamma levels can only be graded from the day INTRAQ started saving them. Implied volatility history does exist: <b>VIX</b> (S&P 500, since 1990) and <b>VXN</b> (Nasdaq-100, since 2001) are the 30-day implied vols of the same index options.</p><p>Each session's band is: previous close × IV × √(calendar days ÷ 365), the same convention INTRAQ uses for its daily expected move.</p><p>It's a proxy. INTRAQ's own band uses the same-day expiration's IV, which is usually different from the 30-day VIX; free history of that IV does not exist. The Live record uses INTRAQ's actual band.</p><p><b>Why the band usually holds more than 68%</b>: option sellers are paid for taking risk, so implied moves tend to run larger than realized ones. When breaks lean down, falls were bigger than rises more often. The band counts calendar days, so a weekend counts as three days of risk; a band that holds more often after weekends means that count overstates weekend risk.</p>`},
  backtest_year: {title: "Close inside the band, by year", tldr: "How often the next close stayed within one expected move, year by year.",
    body: `<p>The dashed line is 68.3%, what a perfectly fair one-sigma forecast would give. Bars above it are years where implied vol overstated the moves, which is the usual case. Dips mark stressed years, when realized moves caught up with implied ones. Faded bars are partial years (the first and the current one).</p>`},
  backtest_vol: {title: "By volatility level", tldr: "Does the band hold better in calm or stressed markets?",
    body: `<p>Sessions split into five equal groups by the vol index the evening before. Compare the close-inside rate and the breaks across the groups to see when the band is most and least reliable.</p>`},
  livetable: {title: "GEX live table", tldr: "Gamma, delta, open interest and volume at every strike near price, for the expirations you pick.", isnt: "Not live positions: open interest is the last close's (it comes out about 6:30 AM ET on the next trading day); volume is the latest session's.",
    body: `<p>Each row is a price band (strikes grouped every few points) in futures prices. <b>Net GEX</b> is the dealer gamma there, in $ per 1% move: right and blue = positive (modeled hedging leans against moves), left and orange = negative (it follows them). <b>Net DEX</b> is the modeled dollar delta of dealers at that strike, <b>Net OI</b> is call minus put open interest, and <b>Net volume</b> is call minus put contracts traded today.</p><p>The highlighted row is price; the amber underline is zero gamma. Chips on the left mark the levels (C1, P1, Ab1, ZG, walls, expected move). Hover a row for its numbers.</p><p>Net DEX is a model: the Net exposure "?" says why its totals can run far above dealers' real delta.</p>`,
    watch: ["Pick only today's expiration to see the 0DTE map"]},
  ladder_strip: {title: "Expirations", tldr: "Pick which expirations the table adds up.",
    body: `<p>Each chip is one expiration: its date, days to expiry, M for monthly (AM for morning settlement), a dot and bar for its net GEX. Click chips to add or remove them; Σ All goes back to every expiration. LATER pools everything further out in the basket.</p>`},
  ladder_side: {title: "Net exposure", tldr: "Totals for the expirations selected.", isnt: "Net DEX is a model, not a measurement: it assumes dealers are long every call and short every put that is open.",
    body: `<p>Net GEX and net DEX added up over the selected expirations (all strikes, not just the rows shown). The regime line always uses every expiration.</p><p>Public open interest cannot show who holds what, so a call and a put at the same strike (often box spreads, which carry about zero delta) count as a full long position, and the total can run far larger than real dealer delta.</p>`},
  ladder_levels: {title: "Key levels", tldr: "Every level on the table, highest first.",
    body: `<p>+G = the strikes near price with the most positive net GEX, −G = the most negative, AG = the most total gamma, each over every expiry (so they are not the indicator's first-expiry C1 / P1 / Ab1). ZG = zero gamma, CW / PW = the main walls, EM = the session's expected move.</p>`},
  ladder_activity: {title: "Chain activity", tldr: "Who is positioned, and what traded in the latest session.",
    body: `<p>Put/call ratios over every strike of the selected expirations (with all selected, the same as the Levels page's): above 1 means more puts. Open interest is from the last close that is out, volume from the latest session. The most traded strike and the biggest net GEX strike are from the rows shown.</p>`},
  heatmap: {title: "GEX heatmap", tldr: "Futures candles with dealer gamma painted behind them, snapshot by snapshot.", isnt: "Not an order book: each column is one saved model snapshot of dealer gamma.",
    body: `<p>Behind the candles is the net dealer gamma from every INTRAQ snapshot, each one shown from the moment it was taken until the next, with neighboring price bands blended into soft zones (hover for the exact value at any price and time). <b>Today</b>, <b>2 days</b> (the default) and <b>All</b> (about a week) pick how much price action is shown. <b>Blue</b> = positive gamma (in the model, hedging leans against moves there; whether price really stalls is not proven); <b>orange</b> = negative gamma (it follows them). Brighter = more gamma.</p><p>The lines are the call wall (blue) and put wall (orange) wherever they held for an hour or more; the ZG, CW and PW labels on the price axis are where zero gamma and the walls were in the latest saved snapshot. Times are New York time; a dashed line marks each 9:30 AM cash open.</p><p>The space right of the last candle shows <b>GEX</b> with the latest saved snapshot's time: that snapshot as bars (right = more gamma, blue or orange by sign), with today's key levels from the first expiry: C1 / C2, P1 / P2, Ab1 and the 0DTE flip, the same levels the TradingView indicator draws. <b>Today / 2 days / All</b> sets how much history is in view; the color scale under the chart says how much gamma the brightest color means. Watch how price reacts when it reaches a bright band, and how the bands move during the day. Hover anywhere for the numbers.</p><p><b>Hatched ground</b> means no GEX was saved for that time: the newest snapshot is more than 90 minutes older than the candle (for example while a source is down). The page leaves it uncolored rather than stretch an old snapshot over it.</p><p>Candles: Yahoo Finance, delayed. Gamma: ${STATIC ? "OCC open interest with VIX-family vols" : "your Tradier chain on this PC (earlier columns name their own source on hover)"}, each column mapped to futures with the ratio saved with it. History builds up as snapshots are saved (about 12 days in the app, 5 on the hosted site).</p>`,
    watch: ["Price at a bright band = where the model puts the most gamma: watch what price does, the model does not know"]},
  settings: {title: "Settings", tldr: "Alerts, the look of the whole site and the theme, saved in this browser.",
    body: "Alerts: a level alert uses the levels frozen at the 9:30 AM open (outside the session, the latest ones) and the newest price INTRAQ has: on this PC a live estimate from before the bell to the close, else Yahoo's delayed price, up to 20 minutes old. It also works while the window is behind another one. Reached means within 5% of the expected move, or crossed; each level is reported once a session. Holo terminal: mono type, hairline frames with corner marks and a faint grid (the default). Classic: the look before Holo, unchanged. Gamma field: soft raised cards, rounder corners and larger numbers. σ-space: open panels on faint σ bands, light headings and mono numbers. The look changes only how things are drawn: every number, level and color meaning stays the same. T also switches the theme."},
  cockpit: {title: "Cockpit", tldr: "The session on one screen: the regime, zero gamma, the next levels each way, the next big release and the plan.", isnt: "A model of dealer hedging, not advice.",
    body: `<p><b>Band</b> (under a level, and the stripe at the chart's right edge): where 80% of 400 recalculations put that level when the uncertain inputs move. <b>OI</b>: open interest is from the last close that is out (a new one comes about 6:30 AM ET); each draw scales the contracts by how much the same contracts' open interest really changed over one past session (OCC's file for each session, by call/put, distance from the price and days to expiry). <b>IV</b>: on Tradier, a price anywhere between the bid and the ask, solved for its vol, QQQ and SPY options on their own quotes (or another IV the fallback order allowed); on the OCC estimate, the gap measured against Tradier at the money. An IV with neither is held: hover a band for the share of gamma held. <b>ETF ratio</b>: anywhere in the QQQ or SPY ratio's range seen today (from the saved snapshots, so a restart keeps it). "most" names the input that moves the level furthest on its own (hover a band for each width). Held fixed: the positioning sign, the rates and the price. A model, recomputed every 5 minutes; an input that could not be drawn is named, so a narrow band never looks more certain than it is. <b>↑ or ↓</b>: the whole band lies above or below its level. Open interest near the price usually grows a lot during a session (options expiring that day, within half a σ of the price: 7 to 14 times, the medians of 15 sessions, 1 to 22 Dec 2026), today's shows only tomorrow, and the draws include that growth: the level may lag. Whether narrow bands hold better is being measured (studies/band_width): no result yet.</p><p><b>Next level below / above</b>: the price of the closest level on each side, then the one after it. No distances: the price they would be measured from is delayed. The map between them runs from low to high. <b>Its bars</b> are the model's net gamma at each price in the newest snapshot, the heatmap's own rows: tall ones are where most of the hedging sits, a stretch with almost none is thin ground (whether price really moves faster there is not proven). The pale band is today's expected range, the dark line what has traded since the futures session began (delayed 1-minute bars), each tick a level, the tall line the price, with its time. A price within 1% of the expected move of a level is <b>at</b> it, and the next one counts. Zero-gamma crossings compare the price with each saved snapshot's own zero gamma: the last 1-minute close before the snapshot, against that snapshot's level.</p><p><b>Field ladder</b>: every level by price, highest first. The bar is the model's gamma at that price in the newest snapshot; the thin strips between rows are the net gamma between two levels. A level within 0.25σ lifts and its chart line thickens; one beyond 2σ dims. <b>thin</b>: a C or P level with under 5% of the first expiry's strongest one behind it; expect it to jump. After the open, a level whose first touch broke (the track record's rule: 15 minutes later price is past it by a quarter of the 15-minute expected move, on delayed 1-minute bars) is struck through with the time.</p><p><b>Session timeline</b>: the day's price with the big releases and each level's first touch (where it touched, and how it ended), below it every level move, and which side of zero gamma price was on. A mark says what it is when you point at it and shows the moment on the chart when you click it; drag to see the whole Cockpit as it was then.</p><p><b>What changed</b>: each confirmed move of a level and the biggest reasons for it, as shares of what pushed that way: open interest, price, IV and time, the ETF conversion, or price passing a wall (a call wall is never below the price, a put wall never above it). Point at a line for the full split.</p><p><b>Price</b> is the newest one on hand, with its source and time: in the session, the index price the levels were calculated at, in futures prices; otherwise Yahoo's delayed futures candle or quote. The chart draws the delayed candles. Levels are in futures prices with the mapping frozen at the open.</p>`,
    watch: ["Price near zero gamma: the regime can change", "A level lifting: price is within a quarter of a day's move of it"]},
  clock: {title: "Charm clock", tldr: "Today's options repriced at later times in the session: where zero gamma, the walls and the levels' gamma would be if only time passed.", isnt: "A model, not a forecast: price, IV and positions all change during the day.",
    body: `<p>Each column is a time left in today's cash session (now + 30 min, each full hour, the close − 15 min, the close − 1 min). At each time every contract keeps its implied volatility, open interest and sign, and the price stays where it is now; only the time to expiry shrinks, and contracts that expire by then drop out.</p><p><b>Zero gamma, walls</b>: the same rules as the live levels, on the repriced chain. <b>Level rows</b>: how much a level's gamma (the strikes within half a band) grows or fades by then. <b>Charm flow</b>: the modeled dealers' hedge flow per hour from time passing alone, in dollars of the index: + is demand (their purchases), − is supply (their sales), the opposite of their delta change. The same sign as the charm flow on Levels and the Bias page. <b>Pin candidate</b>: the strike with the most gamma within 0.5σ of the price at the close − 15 min.</p><p>Recomputed with every snapshot. Method: docs/METHODOLOGY.md 4e.</p>`,
    watch: ["Zero gamma drifting toward the price as the day passes", "A level fading toward 0%: little of its gamma is left by the close"]},
  paste: {title: "The scheduled paste", tldr: "One text block that carries all levels to TradingView.",
    body: `<p>Published every 30 minutes (:00 and :30 ET), plus 9:45 AM ET, from the same calculation as the Levels page (the paste names its chain, Tradier on this PC or the OCC estimate, and the indicator shows it). One paste holds NQ and ES; each chart draws only its own market. The indicator marks levels stale after 90 minutes.</p>`},
  sandbox: {title: "Sandbox", tldr: "Your own terminal: any card from any page, NQ and ES side by side, arranged the way you trade.", isnt: "Not new numbers: each tile is the same card as on its page, with the same data and the same times.",
    body: `<p><b>Add card</b> lists every card on the site by page. Pick NQ, ES or NQ + ES: NQ + ES adds the card twice, side by side. A layout holds up to 16 tiles.</p><p>Each tile's top bar shows its market and when it last got its data (it says offline while it cannot reach the data, and retries by itself). The page name on the right opens that page.</p><p><b>Edit layout</b>: drag a tile by its top bar to move it and by its corner to resize it; × removes it and Undo brings it back; the arrows button fits the height to the card. With the keyboard: Tab to a tile's handle, then the arrow keys move it, Shift and the arrow keys resize it, Delete removes it.</p><p><b>Layouts</b>: NQ, ES and NQ + ES are templates you can change (Reset puts one back as it was); New, Duplicate and Import make your own. They are saved in this browser: the app on this PC and the website each keep their own, and <b>Copy as text</b> then <b>Import from text</b> moves one between them.</p>`,
    watch: ["A tile's top bar saying offline: it shows its last data until the next pull works"]},
};
const pageHelp = p => p === "backtest" && rcPart === "past" ? "pastes" : PAGE_HELP[p] || "regime";      // Past levels: its own help
const PAGE_HELP = {cockpit: "cockpit", sandbox: "sandbox", levels: "regime", ladder: "livetable", heatmap: "heatmap", screener: "screener", bias: "bias", briefings: "briefings", news: "calendar", indicator: "indicator", library: "library", glossary: "glossary", track: "track", backtest: "studies", quant: "quant", health: "health", settings: "settings"};
let exKey = null, exTile = "";      // exTile: the Sandbox tile (market|page) that opened it, "" for this page
// mk, from: a Sandbox tile's market and page (its "?" opens this drawer for what the tile shows)
function openExplain(key, mk, from){
  if(EMBED){ if(TILE) TILE.explain(key, EMBED.m, EMBED.page); return; }
  const h = HELP[key]; if(!h) return;
  exKey = key; exTile = mk || from ? (mk || "") + "|" + (from || "") : "";
  const M = mk || market, P = from || page;
  $("exKicker").textContent = "Explain · " + pageName(P) + (mk && from ? " · " + mk : "");
  $("exTitle").textContent = h.title;
  const w = curW(M), s = w && w.result && w.result.summary, L = w && w.result && (w.result.mapped || s);
  const live = h.live && s ? `<h4>Right now (${esc(M)})</h4><div class="live">${esc(h.live(w, s, L))}</div>` : "";
  const parts = h.body.split(/(?=<p>)/), first = parts.shift() || "";
  const rest = parts.join("") + (h.watch ? `<h4>What to watch</h4><ul>${h.watch.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "");
  $("exBody").innerHTML = `<div class="tldr">${h.tldr}</div>${h.isnt ? `<div class="ex-not">${h.isnt}</div>` : ""}${first}${live}`
    + (rest ? `<details class="ex-fold"><summary>More</summary>${rest}</details>` : "");
  const rel = [...document.querySelectorAll(`#${P}View [data-help]`)].map(e => e.dataset.help).filter((k, i, a) => HELP[k] && k !== key && a.indexOf(k) === i);
  const lesson = (window.GEX_LIBRARY || {lessons: []}).lessons.find(l => l.id === ((window.GEX_LIBRARY || {}).forHelp || {})[key]);
  $("exMore").innerHTML = (lesson ? `<button class="ex-learn" data-lesson="${esc(lesson.id)}"><span class="eyebrow">Learn the basics</span><b>${esc(lesson.title)}</b><span>${lesson.minutes} min lesson in the Library →</span></button>` : "")
    + (rel.length ? `<span class="eyebrow w-100">Also on this page</span>` + rel.map(k => `<button data-k="${k}">${esc(HELP[k].title)}</button>`).join("") : "")
    + (() => { const ts = glTermsIn(h.title + " " + h.tldr + " " + (h.isnt || "") + " " + h.body); return ts.length ? `<span class="eyebrow w-100">Terms in the glossary</span>` + ts.map(t => `<button data-g="${esc(t)}">${esc(t)}</button>`).join("") : ""; })();
  [...$("exMore").querySelectorAll("button[data-g]")].forEach(b => b.onclick = () => openGlossary(b.dataset.g));
  [...$("exMore").querySelectorAll("button[data-k]")].forEach(b => b.onclick = () => openExplain(b.dataset.k, mk, from));
  const lb = $("exMore").querySelector("[data-lesson]");
  if(lb) lb.onclick = () => { closeExplain(); openLesson(lb.dataset.lesson); };
  document.querySelectorAll(".ex").forEach(b => b.classList.toggle("on", b.dataset.help === key));
  $("explain").classList.add("open"); $("explain").setAttribute("aria-hidden", "false"); $("explain").inert = false; document.body.classList.add("ex-open");
}
function closeExplain(){
  $("explain").classList.remove("open"); $("explain").setAttribute("aria-hidden", "true"); $("explain").inert = true; document.body.classList.remove("ex-open");
  document.querySelectorAll(".ex.on").forEach(b => b.classList.remove("on")); exKey = null;
}
$("explainTab").onclick = () => exKey ? closeExplain() : openExplain(pageHelp(page));
$("exClose").onclick = closeExplain;
document.querySelectorAll("[data-help]").forEach(el => {
  const key = el.dataset.help; if(!HELP[key]) return;
  const b = document.createElement("button");
  b.className = "ex"; b.textContent = "?"; b.title = "Explain: " + HELP[key].title; b.dataset.help = key; b.setAttribute("aria-label", "Explain " + HELP[key].title);
  b.onclick = e => { e.stopPropagation(); exKey === key ? closeExplain() : openExplain(key); };
  const head = [...el.children].find(c => c.classList.contains("head"));
  const title = head && head.querySelector("h2, .eyebrow");
  if(title) title.after(b);                  // right after the module's title, so it never wraps away
  else (head || el).appendChild(b);
});

// a card marked .fold shows its title until it is opened (a click on the title or +); this browser remembers it. A Sandbox
// tile shows its card whole
document.querySelectorAll(".card.fold").forEach(el => {
  const key = "gex.fold." + el.dataset.card, head = el.querySelector(".head"), h = head.querySelector("h2");
  const b = document.createElement("button"); b.className = "foldbtn"; b.type = "button";
  const set = open => { el.classList.toggle("open", open); b.setAttribute("aria-expanded", String(open)); b.setAttribute("aria-label", (open ? "Close " : "Open ") + h.textContent); };
  b.onclick = () => { const open = !el.classList.contains("open"); set(open); store.set(key, open ? "1" : "0"); if(open) window.dispatchEvent(new Event("resize")); settle(); };
  if(!EMBED) h.onclick = () => b.click();
  head.prepend(b); set(!!EMBED || store.get(key, "0") === "1");
});

// ---------- alerts (owner, 22 and 23 Dec 2026): four events, each with its own sound and pop-up switch, all off until
// switched on in Settings. They read what the page already loads and ask no source for anything
const AL_KINDS = [["regime", "Regime changes", "after two calculations agree"],
  ["level", "Price reaches a level", "zero gamma, walls, C1, P1; each once a session"],
  ["news", "Big news in 5 minutes", "high-impact US releases"],
  ["data", "Levels stop updating", "10 minutes without a new calculation; 35 overnight"]];
const AL_DEF = {on: {}, vol: 50, size: "m", desk: false}, AL_LEVELS = {CW: "call wall", PW: "put wall", ZG: "zero gamma", C1: "C1", P1: "P1"};
const alRead = (k, d) => { try { return Object.assign(d, JSON.parse(store.get(k, "{}"))); } catch(e){ return d; } };
let alSet = alRead("intraq.alerts", {...AL_DEF, on: {}}), alPrimed = false, alPrev = {}, alCtx = null;
// the events that hold now: [{kind, key, title, line}]; a key is reported once (alertsRun). x = {now, workers, news, calendar, price(w)}
function alertEvents(x, prev){
  const out = [], next = {};
  for(const w of x.workers){
    const r = w.result, s = r && r.summary, S = r && r.session, m = w.market; if(!s) continue;
    const ph = ckPhase(x.now, x.calendar, s.asof), rth = ph.key === "rth", asof = Date.parse(s.asof);
    if(rth ? x.now - Math.max(asof, Date.parse(ph.open)) >= 600e3 : overAge(asof, "levels", x.now, x))
      out.push({kind: "data", key: `data|${m}|${s.asof}`, title: `${m}: levels stopped updating`, line: `The newest calculation is from ${tmET(asof)} ET. See Data health.`});
    const reg = S && (S.changes || []).filter(c => c.what === "regime").sort((a, b) => Date.parse(b.t) - Date.parse(a.t))[0];
    if(reg && x.now - Date.parse(reg.t) < 900e3) out.push({kind: "regime", key: `regime|${m}|${reg.t}`, title: `${m}: ${regWord(reg.to)}`, line: `It was ${regWord(reg.frm)} until ${tmET(Date.parse(reg.t))} ET. A model reading.`});
    const M = r.mapped || s, em = (M.extras || {}).expected_move || {}, sg = em.daily_points_fut ?? em.daily_points, px = x.price(w);
    const lv = S && (rth && S.open || S.levels);        // in the session the levels frozen at the open; without them, or outside it, the latest
    if(!lv || !px || !sg || ph.old || x.now - px.t > 1200e3) continue;
    next[m] = px.price;
    const was = prev[m], byP = {};
    for(const n of Object.keys(AL_LEVELS)) if(lv[n] != null) (byP[lv[n]] = byP[lv[n]] || []).push(n);
    for(const [p0, ns] of Object.entries(byP)){
      const p = Number(p0), near = Math.abs(px.price - p) <= 0.05 * sg, crossed = was != null && (was - p) * (px.price - p) < 0;
      if(near || crossed) out.push({kind: "level", key: `level|${m}|${(S.since || "").slice(0, 10)}|${rth ? "rth" : "eth"}|${ns.join("+")}`,
        title: `${m} ${near ? "at" : "through"} ${ns.map(n => AL_LEVELS[n]).join(" and ")} ${num(p, 0)}`, line: `Price ${num(px.price, px.live ? 0 : 2)} at ${tmET(px.t)} ET${px.pass ? "" : ", delayed"}.`});
    }
  }
  const soon = (x.news || []).filter(e => e.country === "USD" && e.impact === "High" && Date.parse(e.time) > x.now && Date.parse(e.time) - x.now <= 300e3);
  if(soon.length) out.push({kind: "news", key: `news|${soon[0].time}`, title: `Big news at ${tmET(Date.parse(soon[0].time))} ET`, line: soon.filter(e => e.time === soon[0].time).map(e => e.title).join(", ")});
  return {out, next};
}
// what is already true when the page opens is not news: the first look only notes it. The list of what was reported is
// kept in this browser, so a reload or a second window does not report it again
function alertsRun(){
  if(TILE || EMBED || !data) return;
  const got = alertEvents({now: Date.now(), workers: ["NQ", "ES"].map(m => data.workers.find(w => w.market === m && w.result)).filter(Boolean), news: news && news.events, calendar: data.calendar, freshness: data.freshness,
    price: w => ckNowPx(w.market, w.result)}, alPrev);
  alPrev = got.next;
  const seen = alRead("intraq.alerts.seen", {}), day = 36 * 3600e3, now = Date.now();
  const fresh = got.out.filter(e => !seen[e.key]);
  if(fresh.length){
    fresh.forEach(e => { seen[e.key] = now; });
    store.set("intraq.alerts.seen", JSON.stringify(Object.fromEntries(Object.entries(seen).filter(([, t]) => now - t < day))));
    // the page's own first look; news and stopped data are worth saying even then
    fresh.filter(e => alPrimed || e.kind === "news" || e.kind === "data").forEach((e, i) => alertTell(e, i));
  }
  alPrimed = true;
}
function alertTell(e, i = 0){
  const on = alSet.on[e.kind] || {};
  if(on.sound) alertSound(e.kind, i * 0.9);
  if(!on.pop) return;
  const c = document.createElement("div"); c.className = `al-pop ${alSet.size}`; c.setAttribute("role", "alert");
  c.innerHTML = `<b>${esc(e.title)}</b><span>${esc(e.line)}</span><button class="al-x" aria-label="Close">×</button>`;
  c.querySelector(".al-x").onclick = () => c.remove(); setTimeout(() => c.remove(), 30000);
  const box = $("alBox"); box.appendChild(c); while(box.children.length > 4) box.firstChild.remove();
  if(alSet.desk && !document.hasFocus() && window.Notification && Notification.permission === "granted")
    try { new Notification(e.title, {body: e.line, tag: e.key || e.kind, silent: true}); } catch(err) {}
}
// one short figure per event, told apart by ear: a level rises, the regime falls, news repeats, stopped data is low
const AL_NOTES = {level: [660, 880], regime: [784, 587, 440], news: [988, 988, 988], data: [220, 196]};
function alertSound(kind, wait = 0){
  const A = window.AudioContext || window.webkitAudioContext; if(!A) return;
  alCtx = alCtx || new A(); if(alCtx.state === "suspended") alCtx.resume();
  AL_NOTES[kind].forEach((f, i) => { const o = alCtx.createOscillator(), g = alCtx.createGain(), t = alCtx.currentTime + 0.05 + wait + i * 0.17;
    o.type = "sine"; o.frequency.value = f; o.connect(g); g.connect(alCtx.destination);
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.5 * alSet.vol / 100, t + 0.012); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.3);
    o.start(t); o.stop(t + 0.32); });
}
// a browser lets a page make sound only after a click or a key on it: the first one after a reload wakes the sound
["pointerdown", "keydown"].forEach(k => document.addEventListener(k, () => { if(Object.values(alSet.on).some(x => x.sound)){ const A = window.AudioContext || window.webkitAudioContext; if(A){ alCtx = alCtx || new A(); if(alCtx.state === "suspended") alCtx.resume(); } } }, {once: true}));
function alertsSettings(){
  const box = $("alRows"); if(!box) return;
  const sw = (k, w, name) => `<label class="al-sw"><input type="checkbox" data-al="${k}" data-way="${w}"${(alSet.on[k] || {})[w] ? " checked" : ""} aria-label="${esc(name)}: ${w === "pop" ? "pop-up" : "sound"}"></label>`;
  box.innerHTML = `<span></span><span class="eyebrow">Sound</span><span class="eyebrow">Pop-up</span><span></span>` + AL_KINDS.map(([k, name, when]) =>
    `<span><b>${esc(name)}</b><small>${esc(when)}</small></span>${sw(k, "sound", name)}${sw(k, "pop", name)}<button class="btn ghost" data-altry="${k}" aria-label="Try ${esc(name)}">Try</button>`).join("");
  $("alVol").value = alSet.vol; $("alSize").value = alSet.size; $("alDesk").checked = !!alSet.desk;
  $("alNote").textContent = alSet.desk && window.Notification && Notification.permission === "denied" ? "This browser blocks desktop notifications for this address; allow them in its site settings."
    : "They work while INTRAQ is open. After a restart, click once in the page to let the browser play sound.";
}
function alertsSave(){ store.set("intraq.alerts", JSON.stringify(alSet)); alertsSettings(); }
addEventListener("storage", e => { if(e.key === "intraq.alerts"){ alSet = alRead("intraq.alerts", {...AL_DEF, on: {}}); alertsSettings(); } });   // set in another window
if($("alRows")){
  $("alRows").onchange = e => { const t = e.target; if(!t.dataset.al) return; alSet.on[t.dataset.al] = {...alSet.on[t.dataset.al], [t.dataset.way]: t.checked}; alertsSave(); };
  $("alRows").onclick = e => { const k = e.target.dataset && e.target.dataset.altry; if(!k) return;
    const was = alSet.on; alSet.on = {[k]: {sound: true, pop: true}}; alertTell({kind: k, title: `${AL_KINDS.find(x => x[0] === k)[1]} (a try)`, line: "This is how it looks and sounds."}); alSet.on = was; };
  $("alVol").onchange = e => { alSet.vol = Number(e.target.value); alertsSave(); alertSound("level"); };
  $("alSize").onchange = e => { alSet.size = e.target.value; alertsSave(); };
  $("alDesk").onchange = async e => { alSet.desk = e.target.checked; if(alSet.desk && window.Notification && Notification.permission === "default") await Notification.requestPermission(); alertsSave(); };
  $("alOff").onclick = () => { alSet.on = {}; alertsSave(); };
  alertsSettings();
}
// ---------- light / dark mode (the page sets the saved theme before it paints; see index.html)
// the look of the whole site (owner, 9 Dec 2026): Holo terminal (default), Classic, Gamma field or σ-space, on <html data-ui>
// the chart's own settings (Settings > Chart, owner 11 Dec 2026): empty means the look's colour; saved in this browser
const CHART_DEF = {up: "", down: "", bg: "", vwap: "", grid: "faint"};
let chartSet = (() => { try { return Object.assign({}, CHART_DEF, JSON.parse(store.get("gex.chart", "{}"))); } catch(e){ return {...CHART_DEF}; } })();
const chUp = () => chartSet.up || lcVar("--good"), chDn = () => chartSet.down || lcVar("--bad");
const chBg = () => chartSet.bg || lcVar("--panel"), chVw = () => chartSet.vwap || lcVar("--warn");
const UI_LOOKS = ["holo", "classic", "field", "space"];
function setUi(u){
  if(!UI_LOOKS.includes(u)) u = "holo";
  document.documentElement.dataset.ui = u; store.set("gex.ui", u); uiMark();
  if(window.__hmTheme) window.__hmTheme();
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
  if(window.__hmTheme) window.__hmTheme();          // the heatmap chart takes its colours from the theme
  if(window.__chartMark) window.__chartMark();      // the Chart settings show the new look's colours
  // the window's title bar takes the page's own background (the app window and phones colour it from this)
  const tc = document.querySelector('meta[name="theme-color"]');
  if(tc) tc.content = hexOf(getComputedStyle(document.body).backgroundColor);
}
// any CSS colour (the tokens are oklch) as #rrggbb, which every title bar reads
function hexOf(css){
  try {
    const c = document.createElement("canvas"); c.width = c.height = 1;
    const x = c.getContext("2d"); x.fillStyle = css; x.fillRect(0, 0, 1, 1);
    return "#" + [...x.getImageData(0, 0, 1, 1).data.slice(0, 3)].map(v => v.toString(16).padStart(2, "0")).join("");
  } catch(e) { return css; }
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
  {code: "SET", desc: "Settings: the look of the site (Holo terminal, Classic, Gamma field, σ-space) and the theme", run: () => setPage("settings")},
  {code: "ALERTS", desc: "Settings: sound and pop-up alerts for the regime, levels, big news and stopped data", run: () => { setPage("settings"); $("alRows").closest("section").scrollIntoView({block: "center"}); }},
  {code: "COCKPIT", desc: "Open the Cockpit: the session on one screen", run: () => setPage("cockpit")},
  {code: "QUANT", desc: "Open the Quant desk: implied vs realized, the vol forecast, the shape of returns", run: () => setPage("quant")},
  {code: "FOCUS", desc: "Cockpit focus: the chart, the three nearest levels, the regime and the price (F)", run: () => ckSetMode("focus")},
  {code: "MC", desc: "Cockpit mission control: NQ and ES side by side (M)", run: () => ckSetMode("mc")},
  {code: "GLANCE", desc: "Levels at a glance: price, key levels, plan, map", run: () => { setDensity("glance"); setPage("levels"); }},
  {code: "WORK", desc: "Levels: today's full screen", run: () => { setDensity("work"); setPage("levels"); }},
  {code: "STUDY", desc: "Levels with history and every number open", run: () => { setDensity("study"); setPage("levels"); }},
];
// the command bar also finds today's levels (the same prices as Levels, in the same units) and every glossary term
const CMD_LEVELS = [["CW", "Call wall", s => pickP(s.call_wall)], ["PW", "Put wall", s => pickP(s.put_wall)], ["ZG", "Zero gamma", s => pickP(s.zero_gamma)],
  ["AG", "Abs gamma", s => pickP(s.abs_gamma)], ["C1", "C1, first expiry", (s, lv) => lv.C1], ["P1", "P1, first expiry", (s, lv) => lv.P1],
  ["AB1", "Ab1, first expiry", (s, lv) => lv.Ab1], ["FLIP", "0DTE flip", (s, lv) => lv.flip]];
function cmdLevels(){
  const w = curW(), r = w && w.result; if(!r) return [];
  const s = r.mapped || r.summary, lv = (r.session && r.session.levels) || {};
  return CMD_LEVELS.map(([code, name, get]) => { const v = get(s, lv);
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
  ["N  /  E", "Switch to NQ / ES"], ["X", "Explain this page"], ["T", "Light / dark mode"], ["D", "Notes under numbers on / off"], ["C", "Copy the TradingView paste"], ["F", "Cockpit: focus (the chart, the three nearest levels, the regime and the price)"], ["M", "Cockpit: mission control (NQ and ES side by side, 1366 px and up)"], ["?", "This list"], ["Esc", "Close panels"]];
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
  if(e.key === "Escape"){ showKeys(false); closeExplain(); dlgShow("copyBox", false); closeStockChart(); sbxEscape(); return; }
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


// ---------- Library: the beginner course (content in assets/library.js)
const LIB = window.GEX_LIBRARY || {chapters: [], lessons: [], glossary: [], diagrams: {}, forHelp: {}, methodFor: {}};
// links both ways (owner, STOP 2: B4). A heading's anchor on GitHub: lower case, punctuation dropped, each space a
// hyphen (checked against GitHub's own render of docs/METHODOLOGY.md, 20 Dec 2026; tests/test_library_links.py)
const METHOD_URL = "https://github.com/WSEVwevx/intraq/blob/main/docs/METHODOLOGY.md";
const ghSlug = h => h.trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, "").replace(/\s/g, "-");
// a lesson's links: the glossary terms that point to it, the Explain panels that suggest it, and its exact math
function libLinks(L, lib, help){
  return {terms: lib.glossary.filter(g => g[2] === L.id).map(g => g[0]),
    panels: Object.keys(lib.forHelp || {}).filter(k => lib.forHelp[k] === L.id && help[k]).map(k => [k, help[k].title]),
    method: ((lib.methodFor || {})[L.id] || []).map(h => [h, METHOD_URL + "#" + ghSlug(h)])};
}
let libLesson = store.get("gex.lib", LIB.lessons[0] ? LIB.lessons[0].id : ""), libTab = "course";
const libRead = (() => { try { return new Set(JSON.parse(store.get("gex.libread", "[]"))); } catch(e){ return new Set(); } })();
const saveRead = () => store.set("gex.libread", JSON.stringify([...libRead]));
// quick checks answered right at least once, kept in this browser like the lessons read (owner, STOP 2: B1)
const libRight = (() => { try { return new Set(JSON.parse(store.get("gex.libright", "[]"))); } catch(e){ return new Set(); } })();
const saveRight = () => store.set("gex.libright", JSON.stringify([...libRight]));
// the course's progress (owner, STOP 2: B1 progress, B2 course path): lessons read, quick checks right, the first lesson
// not yet read in course order, and each chapter's count. Pure: read and right are Sets of lesson ids.
function libProgress(lessons, chapters, read, right){
  const quiz = lessons.filter(l => l.quiz);
  return {n: lessons.length, done: lessons.filter(l => read.has(l.id)).length, quizzes: quiz.length,
    right: quiz.filter(l => right.has(l.id)).length, next: lessons.find(l => !read.has(l.id)) || null,
    chapters: chapters.map(([k, t]) => { const ls = lessons.filter(l => l.chapter === k);
      return {k, t, n: ls.length, done: ls.filter(l => read.has(l.id)).length, open: (ls.find(l => !read.has(l.id)) || ls[0] || {}).id}; }).filter(c => c.n)};
}
// the hero's progress line and the course path: drawn from library.js alone, so they need no data and never wait
function renderLibHead(){
  const P = libProgress(LIB.lessons, LIB.chapters, libRead, libRight), cur = (LIB.lessons.find(l => l.id === libLesson) || {}).chapter;
  $("libBar").style.width = (P.n ? 100 * P.done / P.n : 0) + "%";
  $("libCount").textContent = `${P.done} of ${P.n} read · ${P.right} of ${P.quizzes} quick checks right`;
  $("libPath").innerHTML = P.chapters.map(c => `<button class="lp-step${c.done === c.n ? " done" : ""}${c.k === cur ? " on" : ""}" data-l="${esc(c.open)}" title="${esc(c.t)}: ${c.done} of ${c.n} lessons read">${c.done === c.n ? "✓ " : ""}${esc(c.t.replace(/^\d+\.\s*/, ""))} <em>${c.done}/${c.n}</em></button>`).join("");
  $("libCont").innerHTML = P.next ? `<button class="btn sm" data-l="${esc(P.next.id)}" title="The first lesson not read yet, in course order">Continue: ${esc(P.next.title)} (${P.next.minutes} min) →</button>` : `<span class="expl">All ${P.n} lessons read</span>`;
  [...$("libPath").querySelectorAll("[data-l]"), ...$("libCont").querySelectorAll("[data-l]")].forEach(b => b.onclick = () => openLesson(b.dataset.l));
}
function openLesson(id){ if(EMBED){ if(TILE) TILE.lesson(id); return; } libLesson = id; store.set("gex.lib", id); libTab = "course"; if(page !== "library") setPage("library"); else renderLibrary(); document.querySelector(".area").scrollTo({top: 0, behavior: "auto"}); }
function renderLibrary(){
  const q = ($("libSearch").value || "").trim().toLowerCase();
  const hit = s => !q || s.toLowerCase().includes(q);
  $("libTabs").innerHTML = [["course", "Course"], ["glossary", "Glossary"]].map(([k, t]) => `<button role="tab" aria-selected="${libTab === k}" data-k="${k}">${t}</button>`).join("");
  [...$("libTabs").children].forEach(b => b.onclick = () => { if(b.dataset.k === "glossary") return setPage("glossary"); libTab = b.dataset.k; renderLibrary(); });
  const n = LIB.lessons.length;
  renderLibHead();
  const visible = LIB.lessons.filter(l => hit(l.title + " " + l.oneLiner + " " + l.body.replace(/<[^>]+>/g, " ")));
  $("libToc").innerHTML = LIB.chapters.map(([ck, ct]) => {
    const ls = visible.filter(l => l.chapter === ck);
    return ls.length ? `<div class="toc-ch">${esc(ct)}</div>` + ls.map(l => `<button class="toc-l${l.id === libLesson ? " on" : ""}" data-l="${esc(l.id)}"><i class="${libRead.has(l.id) ? "rd" : ""}"></i><span>${esc(l.title)}</span><em>${l.minutes}m</em></button>`).join("") : "";
  }).join("") || `<div class="expl m-2">No lesson matches "${esc(q)}".</div>`;
  [...$("libToc").querySelectorAll("[data-l]")].forEach(b => b.onclick = () => openLesson(b.dataset.l));
  const i = Math.max(0, LIB.lessons.findIndex(l => l.id === libLesson)), L = LIB.lessons[i];
  if(!L){ $("libArticle").innerHTML = ""; return; }
  const ch = (LIB.chapters.find(c => c[0] === L.chapter) || ["", ""])[1];
  const body = L.body.replace(/\{\{d:(\w+)\}\}/g, (_, k) => LIB.diagrams[k] ? `<figure class="lib-fig">${LIB.diagrams[k]()}</figure>` : "");
  const prev = LIB.lessons[i - 1], next = LIB.lessons[i + 1];
  $("libArticle").innerHTML = `<div class="eyebrow">${esc(ch)} · lesson ${i + 1} of ${n} · ${L.minutes} min</div>
    <h2 class="lib-title">${esc(L.title)}</h2>
    <div class="lib-one">${esc(L.oneLiner)}</div>
    <div class="lib-body">${body}</div>
    ${LIVE[L.id] ? `<figure class="lib-live" id="libLive" data-l="${esc(L.id)}"></figure>` : ""}
    ${L.points ? `<div class="lib-key"><div class="eyebrow">Key points</div><ul>${L.points.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
    ${L.example ? `<div class="lib-ex"><div class="eyebrow">Example</div><p>${esc(L.example)}</p></div>` : ""}
    ${L.gex ? `<button class="btn ghost lib-try" data-p="${esc(L.gex[0])}">Try it in INTRAQ: ${esc(L.gex[1])} →</button>` : ""}
    ${(K => K.terms.length || K.panels.length || K.method.length ? `<div class="lib-links">${K.terms.length ? `<div><span class="eyebrow">In the glossary</span>${K.terms.map(t => `<button class="linkbtn" data-g="${esc(t)}">${esc(t)}</button>`).join("")}</div>` : ""}${K.panels.length ? `<div><span class="eyebrow">Explained on the site</span>${K.panels.map(([k, t]) => `<button class="linkbtn" data-k="${esc(k)}">${esc(t)} ?</button>`).join("")}</div>` : ""}${K.method.length ? `<div><span class="eyebrow">The exact math</span>${K.method.map(([h, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">METHODOLOGY: ${esc(h.replace(/`/g, ""))} ↗</a>`).join("")}</div>` : ""}</div>` : "")(libLinks(L, LIB, HELP))}
    ${L.quiz ? `<div class="lib-quiz" id="libQuiz"><div class="eyebrow">Quick check</div><p class="q">${esc(L.quiz.q)}</p>
      <div class="choices">${L.quiz.choices.map((c, k) => `<button data-k="${k}">${esc(c)}</button>`).join("")}</div><p class="why" hidden></p></div>` : ""}
    <div class="lib-nav">${prev ? `<button class="btn ghost" data-l="${esc(prev.id)}">← ${esc(prev.title)}</button>` : "<span></span>"}
      <button class="btn ghost" id="libMark">${libRead.has(L.id) ? "✓ Read" : "Mark as read"}</button>
      ${next ? `<button class="btn" data-l="${esc(next.id)}">${esc(next.title)} →</button>` : `<span></span>`}</div>`;
  if(LIVE[L.id]){ drawLive(); if(L.id === "term-structure") loadMacro(); if(L.id === "heatmap") libHeatmap(); }
  [...$("libArticle").querySelectorAll(".lib-nav [data-l]")].forEach(b => b.onclick = () => { libRead.add(L.id); saveRead(); openLesson(b.dataset.l); });
  $("libMark").onclick = () => { libRead.has(L.id) ? libRead.delete(L.id) : libRead.add(L.id); saveRead(); renderLibrary(); };
  [...$("libArticle").querySelectorAll(".lib-links [data-g]")].forEach(b => b.onclick = () => openGlossary(b.dataset.g));
  [...$("libArticle").querySelectorAll(".lib-links [data-k]")].forEach(b => b.onclick = () => openExplain(b.dataset.k));
  const tryBtn = $("libArticle").querySelector(".lib-try");
  if(tryBtn) tryBtn.onclick = () => setPage(tryBtn.dataset.p);
  const qz = $("libQuiz");
  if(qz) [...qz.querySelectorAll(".choices button")].forEach(b => b.onclick = () => {
    const right = Number(b.dataset.k) === L.quiz.answer;
    [...qz.querySelectorAll(".choices button")].forEach(x => { x.disabled = true; x.classList.toggle("right", Number(x.dataset.k) === L.quiz.answer); });
    if(!right) b.classList.add("wrong");
    const why = qz.querySelector(".why"); why.hidden = false; why.innerHTML = `<b>${right ? "Correct." : "Not quite."}</b> ${esc(L.quiz.why)}`;
    if(right){ libRead.add(L.id); saveRead(); libRight.add(L.id); saveRight(); $("libMark").textContent = "✓ Read"; renderLibHead(); }
  });
}
// ---------- Library: one live figure in six lessons (owner, STOP 2 B3, 19 Dec 2026), drawn from what the page already loaded
// for the market shown, with its time. Each builder returns {svg, text, at} or {why}: never an example standing in for data.
const LIVE = (() => {
  const W = 480, n0 = v => num(v, 0), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const box = (h, label, inner) => `<svg viewBox="0 0 ${W} ${h}" role="img" aria-label="${esc(label)}">${inner}</svg>`;
  const T = (x, y, t, c = "", a = "middle") => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${a}"${c ? ` style="fill:${c}"` : ""}>${esc(t)}</text>`;
  const V = (x, a, b, c, dash) => `<line x1="${x.toFixed(1)}" y1="${a}" x2="${x.toFixed(1)}" y2="${b}" stroke="${c}" stroke-width="1.5"${dash ? ` stroke-dasharray="4 3"` : ""}/>`;
  const read = w => {
    const r = w && w.result, s = r && r.summary;
    if(!s || s.status === "UNAVAILABLE") return {why: w ? `${w.market}'s levels are not calculated yet` : "no levels are loaded yet"};
    const L = r.mapped || s, mp = (r.mapped || {}).mapping || {}, f = mp.factor || 1, o = mp.offset || 0, p = v => v == null ? null : typeof v === "object" ? v.price : v;
    const em = (L.extras || {}).expected_move || {};
    return {r, s, L, em, fut: k => k * f + o, px: L.futures_equiv_of_ref != null ? L.futures_equiv_of_ref : s.ref_price * f + o, day: em.daily_points_fut || em.daily_points, zg: p(L.zero_gamma), cw: p(L.call_wall), pw: p(L.put_wall), at: s.asof};
  };
  // two labels closer than `gap` go to opposite sides of their lines
  const pair = (xa, xb) => Math.abs(xa - xb) > 90 ? ["middle", "middle"] : xa <= xb ? ["end", "start"] : ["start", "end"];
  const zero = w => {
    const q = read(w); if(q.why) return q;
    const P = (q.r.profile || []).map(x => [q.fut(x.price), x.net]);
    if(P.length < 10) return {why: "the gamma curve was not saved with this calculation"};
    if(q.zg == null) return {why: "there is no zero-gamma crossing near price now"};
    const x0 = P[0][0], x1 = P[P.length - 1][0], mx = Math.max(...P.map(x => Math.abs(x[1]))) || 1, X = v => 10 + (W - 20) * (v - x0) / (x1 - x0), Y = v => 86 - 56 * v / mx;
    const half = (sgn, c) => `<polygon points="${P.map(x => `${X(x[0]).toFixed(1)},${Y(sgn * x[1] > 0 ? x[1] : 0).toFixed(1)}`).join(" ")} ${X(x1)},86 ${X(x0)},86" fill="${c}" opacity=".22"/>`;
    const a = X(clamp(q.zg, x0, x1)), b = X(clamp(q.px, x0, x1)), [sa, sb] = pair(a, b), d = q.px - q.zg, side = d >= 0 ? "above" : "below";
    return {at: q.at, svg: box(172, `Gamma by price: zero gamma ${num(q.zg)}, price ${num(q.px)}`, half(1, "var(--pos)") + half(-1, "var(--neg)")
        + `<line x1="10" y1="86" x2="${W - 10}" y2="86" stroke="var(--line3)"/><polyline fill="none" stroke="var(--ink)" stroke-width="2" points="${P.map(x => `${X(x[0]).toFixed(1)},${Y(x[1]).toFixed(1)}`).join(" ")}"/>`
        + V(a, 18, 146, "var(--zg)", true) + V(b, 18, 146, "var(--ink)") + T(a, 160, `zero gamma ${n0(q.zg)}`, "var(--zg)", sa) + T(b, 12, `price ${n0(q.px)}`, "var(--ink)", sb)),
      text: `Zero gamma ${num(q.zg)}. Price ${num(q.px)} is ${side} it: ${{POSITIVE: "positive gamma", NEGATIVE: "negative gamma"}[q.s.regime] || "no clear regime"}.`};
  };
  const walls = w => {
    const q = read(w); if(q.why) return q;
    if(q.cw == null && q.pw == null) return {why: "no wall stands out in this calculation"};
    const near = [q.cw, q.pw, q.px].filter(v => v != null), pad = Math.max(q.day || 0, (Math.max(...near) - Math.min(...near)) * .15, q.px * .004), lo = Math.min(...near) - pad, hi = Math.max(...near) + pad;
    // the index strikes and the ETF's mapped ones, summed into 48 equal price steps
    const n = 48, B = Array.from({length: n}, () => [0, 0]);
    for(const x of q.r.by_strike || []){ const i = Math.floor(n * (q.fut(x.strike) - lo) / (hi - lo)); if(i >= 0 && i < n){ B[i][0] += x.call; B[i][1] += x.put; } }
    const mx = Math.max(...B.map(b => Math.max(b[0], -b[1])));
    if(!(mx > 0)) return {why: "no strike near price carries gamma in this calculation"};
    const X = v => 10 + (W - 20) * (v - lo) / (hi - lo), bw = (W - 20) / n, h = v => 54 * Math.abs(v) / mx, mark = (v, t, c, y) => v == null ? "" : V(X(v), 22, 150, c, true) + T(clamp(X(v), 60, W - 60), y, `${t} ${n0(v)}`, c);
    return {at: q.at, svg: box(172, `Call gamma up, put gamma down, by strike: call wall ${num(q.cw)}, put wall ${num(q.pw)}`, B.map((b, i) => { const x = (10 + i * bw + .8).toFixed(1), z = (bw - 1.6).toFixed(1);
        return `<rect x="${x}" y="${(86 - h(b[0])).toFixed(1)}" width="${z}" height="${h(b[0]).toFixed(1)}" fill="var(--pos)"/><rect x="${x}" y="86" width="${z}" height="${h(b[1]).toFixed(1)}" fill="var(--neg)"/>`; }).join("")
        + `<line x1="10" y1="86" x2="${W - 10}" y2="86" stroke="var(--line3)"/>` + V(X(q.px), 22, 150, "var(--ink)") + mark(q.cw, "call wall", "var(--pos)", 14) + mark(q.pw, "put wall", "var(--neg)", 164)),
      text: `${[q.cw == null ? "" : `Call wall ${num(q.cw)}, ${q.cw >= q.px ? "above" : "below"} price`, q.pw == null ? "" : `put wall ${num(q.pw)}, ${q.pw >= q.px ? "above" : "below"}`].filter(Boolean).join("; ")}. Price ${num(q.px)} is the solid line. Each bar adds the strikes in ${n0((hi - lo) / n)} points, so a wall, one strike, need not be the tallest bar.`};
  };
  const move = w => {
    const q = read(w); if(q.why) return q;
    const e = q.em, a = e.anchor_fut != null ? e.anchor_fut : e.anchor, wk = e.weekly_points_fut || e.weekly_points;
    if(a == null || !q.day) return {why: "the expected move could not be calculated"};
    const top = 1.15 * Math.max(wk || 0, q.day, Math.abs(q.px - a)), X = v => W / 2 + (W / 2 - 10) * (v - a) / top;
    const bell = Array.from({length: 61}, (_, i) => { const z = -3 + i / 10; return [a + z * q.day, 96 - 70 * Math.exp(-z * z / 2)]; }).filter(p => Math.abs(p[0] - a) <= top);
    const inside = bell.filter(p => Math.abs(p[0] - a) <= q.day * 1.0001), pts = L => L.map(p => `${X(p[0]).toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    const wkBar = wk ? `<line x1="${X(a - wk).toFixed(1)}" y1="132" x2="${X(a + wk).toFixed(1)}" y2="132" stroke="var(--ink3)" stroke-width="3"/>` + T(W / 2, 150, `to ${dayN(e.weekly_expiry)}: ±${n0(wk)} pts`, "var(--ink2)") : "";
    return {at: q.at, svg: box(158, `Expected move ${num(a - q.day)} to ${num(a + q.day)}`, `<polygon points="${X(a - q.day).toFixed(1)},96 ${pts(inside)} ${X(a + q.day).toFixed(1)},96" fill="var(--pos)" opacity=".22"/><polyline points="${pts(bell)}" fill="none" stroke="var(--ink)" stroke-width="2"/><line x1="10" y1="96" x2="${W - 10}" y2="96" stroke="var(--line3)"/>`
        + V(X(a - q.day), 50, 100, "var(--pos)", true) + V(X(a + q.day), 50, 100, "var(--pos)", true) + T(X(a - q.day), 114, n0(a - q.day), "var(--pos)") + T(X(a + q.day), 114, n0(a + q.day), "var(--pos)") + V(X(q.px), 14, 96, "var(--ink)") + T(clamp(X(q.px), 50, W - 50), 10, `price ${n0(q.px)}`, "var(--ink)") + wkBar),
      text: `${e.session ? dayN(e.session) + ": " : ""}±${n0(q.day)} pts around ${num(a)} (${e.anchor_label || "the anchor"}), from ${num(100 * e.daily_iv, 1)}% implied volatility. The shaded part is one expected move each way.`};
  };
  const odte = w => {
    const q = read(w); if(q.why) return q;
    const b = q.L.by_dte_bucket || {}, K = ["0DTE", "1DTE", "2-7D", "8-30D", "31D+"], v = K.map(k => (b[k] || {}).abs || 0), sum = v.reduce((a, x) => a + x, 0);
    if(!sum) return {why: "gamma by expiry was not saved with this calculation"};
    const exp = Object.keys(q.L.by_expiry || {}).sort()[0], name = ["0DTE", "1 day", "2-7 days", "8-30 days", "over 30"], op = [1, .62, .44, .3, .18];
    let x = 10;
    const bars = v.map((a, i) => { const z = (W - 20) * a / sum, at = x; x += z;
      return `<rect x="${at.toFixed(1)}" y="30" width="${Math.max(0, z - 1.5).toFixed(1)}" height="46" fill="var(--${i ? "ink2" : "prompt"})" opacity="${i ? op[i] : 1}"/>${z > 62 ? T(at + z / 2, 94, name[i], "var(--ink3)") + T(at + z / 2, 110, num(100 * a / sum, 0) + "%", "var(--ink)") : ""}`; }).join("");
    return {at: q.at, svg: box(118, `Share of total gamma by days to expiry: 0DTE ${num(100 * v[0] / sum, 0)}%`, bars + T(10, 20, `0DTE ${num(100 * v[0] / sum, 1)}% of all gamma`, "var(--prompt)", "start")),
      text: v[0] ? `Options expiring ${exp ? dayN(exp) : "in this session"} hold ${num(100 * v[0] / sum, 1)}% of the gamma counted, calls and puts added. It is a share of open positions, not of today's trading.` : "No contract in this calculation expires in this session."};
  };
  const curve = (w, mc) => {
    const c = mc && mc.vix && mc.vix.curve, v = c && ["9D", "30D", "3M"].map(k => c.values[k] && c.values[k].value);
    if(!c || v.some(x => x == null)) return {why: mc ? (mc.vix || {}).error || mc.error || "one of the three VIX indexes did not answer" : "reading the VIX indexes"};
    const inv = [c.r_9d_30d, c.r_30d_3m].some(r => r && r.state === "inverted");
    return {at: c.asof, svg: curveSvg(v, inv), src: "Yahoo, delayed", text: `S&P 500 implied volatility: ${num(v[0], 1)}% for 9 days, ${num(v[1], 1)}% for 30 days, ${num(v[2], 1)}% for 3 months. The curve is ${inv ? "inverted: the near term is priced as the riskier part" : "normal: later dates cost more"}.`};
  };
  const heat = (w, mc, h) => {
    if(!h || h.why) return {why: h ? h.why : "reading the heatmap"};
    const C = (h.columns || []).filter(c => !c.rel && c.v && c.v.length).slice(-48), K = h.candles || [];
    if(C.length < 6 || !K.length) return {why: "fewer than 6 snapshots are saved for this chart"};
    const f = c => c.f != null ? [c.f, c.o || 0] : [h.factor, h.offset || 0], bars = K.filter(k => k[0] >= C[0].t), last = (bars.length ? bars : K).slice(-1)[0][4];
    const span = Math.max(last * .008, ...bars.map(k => Math.max(k[2] - last, last - k[3]) * 1.3)), lo = last - span, hi = last + span, y = p => 10 + 130 * (1 - (p - lo) / (2 * span)), cw = (W - 80) / C.length;
    // every band at its own two price edges (base is the first band's centre, gexsys/ladder.py), with the mapping saved with its snapshot
    const cell = C.flatMap((c, i) => { const [a, o] = f(c); return c.v.map((g, j) => [i, g, Math.max(lo, (c.base + (j - .5) * c.w) * a + o), Math.min(hi, (c.base + (j + .5) * c.w) * a + o)]).filter(q => q[1] && q[3] > q[2]); });
    const mx = Math.max(...cell.map(q => Math.abs(q[1]))) || 1, x = t => { const i = C.findIndex(c => c.t > t), at = i < 0 ? C.length : i < 1 ? 0 : i - 1 + (t - C[i - 1].t) / (C[i].t - C[i - 1].t); return 10 + at * cw; };
    return {at: new Date(C[C.length - 1].t * 1000).toISOString(), svg: box(160, `Dealer gamma by price and time, last ${C.length} snapshots`, cell.map(([i, g, p0, p1]) => `<rect x="${(10 + i * cw).toFixed(1)}" y="${y(p1).toFixed(1)}" width="${(cw + .3).toFixed(1)}" height="${(y(p0) - y(p1) + .3).toFixed(1)}" fill="var(--${g > 0 ? "pos" : "neg"})" opacity="${(.06 + .8 * Math.sqrt(Math.abs(g) / mx)).toFixed(2)}"/>`).join("")
        + `<polyline fill="none" stroke="var(--ink)" stroke-width="1.8" points="${bars.map(k => `${x(k[0]).toFixed(1)},${y(k[4]).toFixed(1)}`).join(" ")}"/>` + T(W - 64, y(last) + 4, n0(last), "var(--ink)", "start") + T(10, 156, etStamp(new Date(C[0].t * 1000).toISOString()), "var(--ink3)", "start") + T(W - 70, 156, etStamp(new Date(C[C.length - 1].t * 1000).toISOString()), "var(--ink3)", "end")),
      text: `The last ${C.length} snapshots around price ${num(last)}: blue bands are positive gamma (modeled hedging leans against moves), orange bands negative (it follows them).`};
  };
  return {"zero-gamma": zero, "walls": walls, "implied-volatility": move, "zero-dte": odte, "term-structure": curve, "heatmap": heat};
})();
let libHeat = null;            // {key, at, data}: the heatmap lesson's own read; the Heatmap page's data is only its first picture
async function libHeatmap(){
  const key = market + hmTf;
  if(libHeat && libHeat.key === key && Date.now() - libHeat.at < 5 * 60 * 1000) return;
  libHeat = {key, at: Date.now(), data: libHeat && libHeat.key === key ? libHeat.data : null};
  let d = null, why = "";
  try { const r = await fetchFresh(hmUrl()); if(r.ok) d = await r.json(); else why = `the heatmap answered HTTP ${r.status}`; } catch(e) { why = offline(e); }
  if(libHeat.key !== key) return;
  // a failed read keeps the last good figure, whose time is shown, and is tried again at the next refresh
  if(d) libHeat.data = d; else { libHeat.at = 0; if(!libHeat.data || libHeat.data.why) libHeat.data = {why}; }
  drawLive();
}
function drawLive(){
  const el = $("libLive");
  if(!el || !LIVE[el.dataset.l]) return;
  const id = el.dataset.l, key = market + hmTf;
  const f = LIVE[id](data && data.workers.find(w => w.market === market && w.result) || (data ? {market} : null), macro, libHeat && libHeat.key === key && libHeat.data && !libHeat.data.why ? libHeat.data : hm && hm._key === key ? hm : libHeat && libHeat.key === key ? libHeat.data : null);
  el.innerHTML = `<figcaption><span class="eyebrow">On the site now${id === "term-structure" ? "" : ` · ${esc(market)}`}</span><span>${f.why ? "" : esc(etStamp(f.at)) + (f.src ? ` · ${esc(f.src)}` : "")}</span></figcaption>${f.why ? `<p>Live figure unavailable: ${esc(f.why)}.</p>` : `${f.svg}<p>${esc(f.text)}</p>`}`;
}
$("libSearch").addEventListener("input", renderLibrary);


// ---------- Track record: live sessions graded against what happened, plus the historical backtest
let trk = null, trkM = (EMBED && EMBED.m) || store.get("gex.trkm", "ALL"), btM = (EMBED && EMBED.m) || store.get("gex.btm", "ES");
async function loadTrack(){
  try { trk = await okJson(await fetchFresh(API.track)); }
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
    const say = !s || !s.plan ? `no plan: ${(s && s.why) || "none saved"}` : !o ? pendWord(d) : `closed ${o.em_close ? "inside" : "outside"} the band, ${signed(o.move_em, 2)}σ`;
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
  $("trkSrc").innerHTML = `<table class="trk-table"><tr><th>Option chain</th><th>In the ledger</th><th>All it graded live</th><th>Close in band</th><th>Walls held</th><th>Bias right</th><th>Sessions</th></tr>${S.map(s => {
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
  $("arcKpis").innerHTML = Object.entries(A.markets).map(([m, v]) => kpi(m, `${v.sessions} session${v.sessions === 1 ? "" : "s"}`, v.from ? `${day(v.from)} to ${day(v.through)}${v.estimates ? ` · ${v.estimates} OCC estimate, ${v.sessions - v.estimates} full chain` : ""}` : `starts ${day(A.first_day)}`)).join("")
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
// ---------- Quant desk (local app only; gexpro/quant.py)
let quant = null, quantPrev = {};
async function loadQuant(){
  loadFlow();
  if(STATIC || !API.quant){ quant = {status: "unavailable", why: "computed on this PC only"}; return renderQuant(); }
  const want = market;
  // the other market's odds and dollars must not stand under this one's name while its own are on their way
  if(quant && quant._market !== want){ $("quantView").classList.add("qt-wait"); $("qtSub").innerHTML = `<span class="skeleton sk-line">Loading</span>`; }
  let got;
  try { got = await okJson(await fetchFresh(`${API.quant}?market=${encodeURIComponent(want)}`)); }
  catch(e){ got = {status: "unavailable", why: e.said ? e.said.replace(/^Unavailable: /, "") : offline(e)}; }
  if(want !== market) return;                              // switched meanwhile: that market's own answer is coming
  quant = got; quant._market = want;
  $("quantView").classList.remove("qt-wait");
  renderQuant();
}
setInterval(() => { if(page === "quant" && !document.hidden) loadQuant(); }, 60000);
// Who bought, who sold (gexpro/flow_study.py, studies/positioning_v2.json): this PC only
let flowRes = null;
async function loadFlow(){
  if(STATIC){ $("qtFlowCard").hidden = true; return; }
  try { const r = await fetchFresh("/api/flow"); flowRes = r.ok ? await r.json() : null; } catch(e){ flowRes = null; }
  renderFlow();
}
function renderFlow(){
  const F = flowRes;
  if(!F){ $("qtFlowSub").textContent = ""; $("qtFlow").innerHTML = `<div class="qt-na">Unavailable: INTRAQ did not answer.</div>`; return; }
  const M = F.measures || {}, mk = market === "ES" ? "ES" : "NQ", L = (F.live || {})[mk] || {};
  const B = x => `${x < 0 ? "−" : "+"}$${num(Math.abs(x) / 1e9, 1)}B`, n0 = x => num(x, 0), sg = x => `${x < 0 ? "−" : "+"}${n0(Math.abs(x))}`;
  $("qtFlowSub").textContent = L.to ? `${sday(L.session)} to ${etTime(new Date(L.to * 1000).toISOString())} ET · ${qtPc(L.coverage)} of near-term volume has a side` : "";
  let html = "";
  if(!L.enough) html = `<div class="qt-na">${esc(L.why || `Only ${qtPc(L.coverage)} of near-term volume has a side (80% needed): the stream missed part of the session.`)}</div>`;
  else {
    const row = (k, name) => { const [b, s] = L.customers.all[k]; return `<tr><td>${name}</td><td class="m">${n0(b)}</td><td class="m">${n0(s)}</td><td class="m"><b>${sg(b - s)}</b></td></tr>`; };
    const g = L.gamma, same = g.trades * g.assumed > 0;
    html = `<div class="qt-half"><table class="qt-tbl"><tr><th>Customers, ${mk === "ES" ? "SPX" : "NDX"} contracts</th><th>Bought</th><th>Sold</th><th>Net</th></tr>${row("call", "Calls")}${row("put", "Puts")}</table><div>
      <div class="kv"><span>Dealer gamma from ${L.session === etDay(new Date()) ? "today's" : sday(L.session) + "'s"} trades</span><b class="${g.trades >= 0 ? "c-pos" : "c-neg"}">${B(g.trades)}</b></div>
      <div class="kv"><span>Dealer gamma the levels assume</span><b class="${g.assumed >= 0 ? "c-pos" : "c-neg"}">${B(g.assumed)}</b></div>
      <div class="expl mt-1">Today's trades put dealers on the ${same ? "same side as" : "opposite side to"} the model. $ per 1% move, at the ${etTime(L.asof)} ET calculation.</div></div></div>`;
  }
  $("qtFlow").innerHTML = html + `<div class="qt-meta">${M.status === "tested" ? `test (sessions 31-60): ${Object.entries(M.test || {}).map(([k, v]) => `${k} ${esc(v.verdict || "-")}`).join(" · ")}`
    : `does it describe afternoons better? ${M.qualifying_days || 0} of ${M.need || 60} sessions so far`} · ${defVer(F.definition)} ${F.hash}</div>${F.error ? `<div class="qt-meta">last run failed: ${esc(F.error)}</div>` : ""}`;
}
const defVer = p => { const m = /_v(\d+)\.json$/.exec(p || ""); return m ? `v${m[1]}` : (p || ""); };     // studies/rules/x_v1.json -> v1 (the path on hover)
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
  return m && m.factor ? {p: x => Math.round((x * m.factor + (m.offset || 0)) * 4) / 4, d: x => x * m.factor, now: r.mapped || {}} : null;
}
const QT_NOW = {ZG: "zero_gamma", CW: "call_wall", PW: "put_wall", Ab1: "abs_gamma"}, qtKey = k => k === "Ab1" ? "AG" : k;       // the definition's key for the every-expiry strike the other pages call AG
const QT_SRC = {tradier: "Tradier chain", occ: "OCC estimate"};      // the plan's source, as the Alpha Ledger names it
const qtPc = v => v == null ? "-" : num(100 * v, 0) + "%";
const qtCi = c => c ? `${num(100 * c[0], 0)}–${num(100 * c[1], 0)}` : "";
function qtOdds(O){
  if(!O || O.status !== "ok") return `<div class="qt-na">${esc((O && O.why) || "unavailable")}</div>`;
  const R = O.record || {}, T = R.types || {}, fin = O.mode === "final", F0 = qtFut(O), live = O.mode === "live" && F0, idx = O.index || "index";
  const rows = (O.levels || []).map(l => {
    const r = T[l.key] || {};
    const now = l.touched && !fin ? `<span class="qt-tag">touched</span>` : qtPc(l.p);
    const rec = r.n ? `${qtPc(r.rate)} <span class="qt-dim">${qtCi(r.ci)} · n ${r.n}</span>` : `<span class="qt-dim">n 0</span>`;
    const hold = r.hold_n ? `${qtPc(r.hold_rate)} <span class="qt-dim">${qtCi(r.hold_ci)} · n ${r.hold_n}</span>` : `<span class="qt-dim">n 0</span>`;
    return `<tr${l.key === O.nearest ? ' class="qt-live"' : ""}><td>${esc(qtKey(l.key))} <span class="qt-dim qt-nm">${esc(l.name)}</span></td><td>${F0 ? `${num(F0.p(l.price), 0)} <span class="qt-dim">${esc(idx)} ${num(l.price, 0)}</span>` : num(l.price, 0)}</td>${live ? `<td>${num(pickP(F0.now[QT_NOW[l.key]]), 0)}</td>` : ""}<td>${now}</td>${fin ? `<td>${l.touched ? "touched" : "not reached"}</td>` : ""}<td>${qtPc(r.model)}</td><td>${rec}</td><td>${hold}</td></tr>`;
  }).join("");
  const head = `<tr><th>Level</th><th>${F0 ? "9:30 AM plan" : `Plan <span class="qt-dim">${esc(idx)}</span>`}</th>${live ? "<th>Now</th>" : ""}<th>${fin ? "Plan's chance" : "Touch by close"} <span class="qt-dim">model</span></th>${fin ? "<th>Session</th>" : ""}<th>Model at plan</th><th>Record: touched</th><th>Held if touched</th></tr>`;
  const F = O.first_hit;
  const fh = F ? `<div class="qt-fh"><span>${esc(F.lower)} first ${qtPc(1 - F.p_upper)}</span><svg class="qt-fhbar" viewBox="0 0 100 8" preserveAspectRatio="none" role="img" aria-label="${esc(F.lower)} first ${qtPc(1 - F.p_upper)}, ${esc(F.upper)} first ${qtPc(F.p_upper)}"><rect class="dn" width="${(100 * (1 - F.p_upper)).toFixed(2)}" height="8"/><rect class="up" x="${(100 * (1 - F.p_upper)).toFixed(2)}" width="${(100 * F.p_upper).toFixed(2)}" height="8"/></svg><span>${esc(F.upper)} first ${qtPc(F.p_upper)}</span></div>` : "";
  const how = O.mode === "live" ? `from ${O.index || "the index"} ${num(O.price, 2)} at ${etTime(O.price_asof)} ET · ${num(100 * O.left, 0)}% of the session left · σ ${num(O.sigma_points, 0)} pts${O.s_from === "0dte" ? " to the close, from today's options" : ""}`
    : fin ? `the plan's odds from ${num(O.ref, 2)} (±${num(O.sigma_points, 1)}); the session column from the graded cash high and low${O.range && O.range.asof ? " (graded " + qtWhen(O.range.asof) + ")" : ""}`
    : `from the plan's ${num(O.ref, 2)} and ${O.em - O.sigma_points > 0.5 ? `±${num(O.sigma_points, 1)}, the session's part of its ±${num(O.em, 1)} close-to-close move` : `its whole move ±${num(O.em, 1)}`}`;
  const seen = O.range && !fin ? ` · touched from the index range ${num(O.range.low, 2)}–${num(O.range.high, 2)}${O.range.since ? " since " + etTime(O.range.since) + " ET" : ""} (sampled once a minute)` : "";
  const A = R.all || {};
  const recLine = R.sessions ? `Record: ${R.sessions} graded session${R.sessions === 1 ? "" : "s"}, ${sday(R.first)} to ${sday(R.last)}${R.roll_week_sessions ? ` (${R.roll_week_sessions} in a futures roll week)` : ""} · every level: model ${qtPc(A.model)} vs touched ${qtPc(A.rate)} (${qtCi(A.ci)}, n ${A.n} distinct level-sessions, not independent) · Brier ${num(A.brier, 3)}` : "Record: no graded session before this one yet";
  return `<table class="qt-tbl qt-otbl">${head}${rows}</table>${fh}<div class="qt-meta">${esc(O.note ? O.note + " · " : "")}${fin ? `<span class="note">${how}</span>` : how}${seen}${O.roll_week ? " · futures roll week" : ""}</div><div class="qt-meta">${recLine}</div>`;
}
// Levels through the day (studies/quant/v8.json "day"): how long levels stay put, and the touch odds at each half-hour
const qtSlot = hm => { const [h, m] = hm.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };
function qtDay(D){
  if(!D || D.status !== "ok") return `<div class="qt-na">${esc((D && D.why) || "unavailable")}</div>`;
  const P = D.persist || {}, tol = num(D.tolerance_pts, 0);
  const prow = ["ZG", "CW", "PW", "Ab1"].map(k => {
    const r = P[k] || {};
    const stay = r.steps ? `${qtPc(r.rate)} <span class="qt-dim">${qtCi(r.ci)} · n ${r.steps}</span>` : `<span class="qt-dim">n 0</span>`;
    return `<tr><td>${qtKey(k)}</td><td>${stay}</td><td>${r.median_move == null ? "-" : num(r.median_move, 1) + " pts"}</td><td>${r.kept_n ? `${r.kept} of ${r.kept_n}` : "-"}</td></tr>`;
  }).join("");
  const ptbl = `<table class="qt-tbl"><thead><tr><th>Level</th><th>Stayed within ${tol} pts</th><th>Median move</th><th>Kept 9:30 to close</th></tr></thead><tbody>${prow}</tbody></table>`;
  const srow = (lab, r, cls) => `<tr${cls ? ` class="${cls}"` : ""}><td>${lab}</td><td>${num(r.n || 0, 0)}</td><td>${qtPc(r.model)}</td><td>${r.n ? `${qtPc(r.rate)} <span class="qt-dim">${qtCi(r.ci)}</span>` : "-"}</td><td>${r.brier == null ? "-" : num(r.brier, 2)}</td></tr>`;
  const stbl = `<table class="qt-tbl"><thead><tr><th>Time <span class="qt-dim">ET</span></th><th>Levels</th><th>Model</th><th>Touched by close <span class="qt-dim">95%</span></th><th>Brier</th></tr></thead><tbody>${(D.slots || []).map(r => srow(qtSlot(r.slot), r)).join("")}${srow("All", D.all || {}, "qt-live")}</tbody></table>`;
  const part = (D.partial || []).map(p => `${sday(p.day)} ${p.rows} of ${p.of}`).join(", ");
  const main = `${D.sessions} finished session${D.sessions === 1 ? "" : "s"}, ${sday(D.first)} to ${sday(D.last)}`;
  const flags = [part ? `half-hours with a row: ${part}` : "", D.roll_week_sessions ? `${D.roll_week_sessions} in a futures roll week` : "",
    (D.waiting || []).length ? `waiting for the archive's bars: ${D.waiting.map(sday).join(", ")}` : ""].filter(Boolean).map(x => " · " + x).join("");
  const meta = ["95% ranges resample whole sessions", `${D.rows_used} half-hour rows${D.rebuilt_rows ? `, ${D.rebuilt_rows === D.rows_used ? "all" : D.rebuilt_rows} rebuilt from saved snapshots` : ""}`].join(" · ");
  return `<div class="qt-day"><div><div class="qt-lab">How long levels stay put <span class="qt-dim">· half-hour to half-hour</span></div>${ptbl}</div><div><div class="qt-lab">Touch odds by half-hour <span class="qt-dim">· the model then vs what happened</span></div>${stbl}</div></div><div class="qt-meta">${esc(main + flags)}<span class="note"> · ${esc(meta)}</span></div>`;
}
function qtRing(have, need){
  const f = need ? Math.max(0, Math.min(1, have / need)) : 0, c = 2 * Math.PI * 9;
  return `<svg class="qt-ring" viewBox="0 0 24 24" role="img" aria-label="${have} of ${need || "?"} sessions"><circle class="bg" cx="12" cy="12" r="9"/><circle class="fg" cx="12" cy="12" r="9" stroke-dasharray="${(f * c).toFixed(2)} ${c.toFixed(2)}" transform="rotate(-90 12 12)"/></svg>`;
}
function qtEdge(E){
  if(!E || E.status !== "ok") return `<div class="qt-na">${esc((E && E.why) || "unavailable")}</div>`;
  const rows = E.rows.map(r => {
    const tone = r.status === "edge" ? "pos" : r.status === "unavailable" ? "dim" : r.status === "none" ? "" : "warn";
    const rate = r.rate == null || r.status === "few" ? "-" : `${qtPc(r.rate)}${r.ci ? ` <span class="qt-dim">${qtCi(r.ci)}</span>` : ""}`;
    const base = r.difference != null ? `${sgn(100 * r.difference, 0)} pts vs random` : r.baseline != null ? `vs ${qtPc(r.baseline)}` : "-";
    const have = r.have_sessions != null ? r.have_sessions : r.n, need = r.need_sessions || r.needed || r.min_n;
    const ring = have != null && need ? `${qtRing(have, need)}<span>${num(have, 0)} / ${num(need, 0)}</span>` : "-";
    return `<tr><td>${esc(r.name)} <span class="qt-dim qt-nm" title="${esc(r.study || "")}">${esc(defVer(r.study))}</span></td><td class="qt-rg">${ring}</td><td>${rate}</td><td>${base}</td><td class="qt-v ${tone}">${esc(r.verdict)}${r.first_verdict ? ` <span class="qt-dim">first verdict around ${sday(r.first_verdict)} at the pace so far (estimate)</span>` : ""}${r.why ? ` <span class="qt-dim">${esc(r.why)}</span>` : ""}${r.paused_since ? ` <span class="qt-dim">series paused since ${sday(r.paused_since)}</span>` : ""}</td></tr>`;
  }).join("");
  const S = E.strategies || [], usd = (v, d = 0) => v == null ? "-" : (v < 0 ? "−$" : "$") + num(Math.abs(v), d);
  const srows = S.map(r => {
    const tone = r.status === "edge" ? "pos" : r.status === "unavailable" ? "dim" : r.status === "none" ? "" : "warn";
    const few = r.status === "few" || r.status === "unavailable";
    const ring = r.n != null && (r.needed || r.min_n) ? `${qtRing(r.n, r.needed || r.min_n)}<span>${num(r.n, 0)} / ${num(r.needed || r.min_n, 0)}</span>` : "-";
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
  return `<table class="qt-tbl qt-otbl qt-etbl"><tr><th>Signal</th><th>Sessions / needed</th><th>Hit rate</th><th>Baseline</th><th>Verdict</th></tr>${rows}</table>${strat}<div class="qt-meta">${E.tries} tries registered · chance at least one is luck ${qtPc(E.luck)}<span class="note"> (exact if independent, an upper bound if correlated) · each verdict at the Šidák level ${num(100 * E.sidak_alpha, 2)}%</span></div>`;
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
  k.push(nl ? qtK("odds", `Nearest level · ${esc(qtKey(nl.key))}`, qtPc(nl.p), `${oF ? num(oF.p(nl.price), 0) : `${esc(Q.index)} ${num(nl.price, 0)}`} · ${O.mode === "final" ? (O.session ? sday(O.session) + ": " : "") + "the plan's chance · " + (nl.touched ? "touched" : "not reached") : O.mode === "live" ? "touch by close · live" : "touch by close · plan"}`, "")
            : qtK("odds", "Nearest level", "-", esc(O.why || "unavailable"), "dim"));
  k.push(last ? qtK("diff", "Implied − realized", `${sgn(last.diff, 1)} pts`, `${sday(last.session)}: plan ±${num(last.implied, 1)}, moved ${num(last.realized, 1)} · ${V.n} window${V.n === 1 ? "" : "s"}, ${V.implied_wider} priced wider`, "")
               : qtK("diff", "Implied − realized", "-", "no complete window yet", "dim"));
  k.push(mv ? qtK("move", mv.final ? "Session move" : "Session move, live", `${sgn(mv.sigma, 2)}σ`, `${sday(mv.session)}: ${mF ? `${sgn(mF.d(mv.points), 1)} pts from ${num(mF.p(mv.ref), 0)} vs ±${num(mF.d(mv.em), 0)}` : `${sgn(mv.points, 1)} ${esc(Q.index)} pts from ${num(mv.ref, 0)} vs ±${num(mv.em, 0)}`}${mv.record === "one move" ? ", as on the Cockpit" : ` in the ${{alpha: "session's", "trackrecord-smile": "OCC + LSE", "trackrecord-occ": "OCC"}[mv.record] || "saved"} plan`}${mv.final ? " · close" : mv.asof ? " · " + etTime(mv.asof) + " ET" : ""}`, Math.abs(mv.sigma) > 1 ? "warn" : "")
             : qtK("move", "Session move", "-", "no plan yet", "dim"));
  k.push(G.status === "ok" ? qtK("garch", "GARCH next session", `±${num(G.next_points, 0)} pts`, `${num(G.next_pct, 2)}% · ${G.symbol} · ${num(G.n, 0)} sessions to ${sday(G.asof)}`, "")
                           : qtK("garch", "GARCH next session", "-", esc(G.why || G.status || "unavailable"), "dim"));
  const RN = (Q.regime || {}).status === "ok" ? Q.regime.now : null;
  k.push(RN ? qtK("regime", "Volatility state", RN.p_stormy >= 0.5 ? "Stormy" : "Calm", `${qtPc(RN.p_stormy >= 0.5 ? RN.p_stormy : 1 - RN.p_stormy)} chance · filtered · ${Q.market} 5-min · ${num(Q.regime.train.n, 0)} returns fitted · as of ${etTime(new Date(RN.t * 1000).toISOString())} ET`, RN.p_stormy >= 0.5 ? "warn" : "")
            : qtK("regime", "Volatility state", "-", esc((Q.regime || {}).why || "unavailable"), "dim"));
  hero.innerHTML = k.join("");
  $("qtOddsSub").textContent = O.status === "ok" ? `${sday(O.session)} plan · ${O.mode === "live" ? "live" : O.mode === "final" ? "graded" : "before the open"}${O.regime ? " · " + regWord(O.regime) : ""}${QT_SRC[O.source] ? " · " + QT_SRC[O.source] : ""}` : "";
  $("qtEdgeSub").textContent = (Q.edge || {}).status === "ok" ? `system signals · ${Q.market} · bias calls: ${Q.edge.record === "trackrecord-smile" ? "OCC + LSE record" : Q.edge.record === "trackrecord-occ" ? "OCC record" : "none"}, level reaction: main` : "";
  $("qtEdge").innerHTML = qtEdge(Q.edge);
  const RG = Q.regime || {};
  $("qtRegSub").textContent = RG.status === "ok" ? `${Q.market} futures 5-min · ${sday(RG.session)} session${RG.now ? " · as of " + etTime(new Date(RG.now.t * 1000).toISOString()) + " ET" : ""}` : "";
  $("qtReg").innerHTML = qtReg(RG);
  const OP = Q.options || {}, ETs = s => new Date(s).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  $("qtOptSub").textContent = OP.status === "ok" ? `${OP.root} ${sday(OP.expiry)} · quotes ${ETs(OP.quotes_at)} ET${OP.quote_kind === "end of day" ? " (end of day)" : ""} · ${num(OP.t_years * 365, 1)} days to settlement` : "";
  $("qtOpt").innerHTML = qtOpt(OP);
  $("qtOdds").innerHTML = qtOdds(O.status === "ok" ? Object.assign({index: Q.index}, O) : O);
  const DY = Q.day || {};
  $("qtDaySub").textContent = DY.status === "ok" ? `${DY.source === "TRADIER" ? "Tradier" : DY.source} levels ledger · ${Q.market} · ${Q.index} 1-minute bars · to ${sday(DY.last)}` : "";
  $("qtDay").innerHTML = qtDay(DY);
  // Vol desk
  $("qtVolSub").textContent = Q.record ? `plans: ${Q.record === "alpha" ? "Alpha Ledger" : `${Q.record === "trackrecord-smile" ? "OCC + LSE" : "OCC"} record, not the Cockpit's`} · bars: futures 5-min` : "no plan record";
  const lv = V.live;
  const row = (w, live) => `<tr${live ? ' class="qt-live"' : ""}><td>${live ? "Now" : sday(w.session)}</td><td>±${num(w.implied, 1)}</td><td>${num(w.realized, 1)}</td><td>${num(w.parkinson, 1)}</td><td class="${w.diff >= 0 ? "pos" : "neg"}">${sgn(w.diff, 1)}</td><td>${w.gamma_pnl == null ? "-" : (w.gamma_pnl >= 0 ? "+" : "−") + "$" + num(Math.abs(w.gamma_pnl) / 1e6, 0) + "M"}</td></tr>`;
  const tbl = `<table class="qt-tbl"><thead><tr><th>Session</th><th>Implied</th><th>Realized</th><th>Parkinson</th><th>Impl − real</th><th>Dealer γ P&amp;L <span class="qt-dim">model</span></th></tr></thead><tbody>${lv ? row(lv, true) : ""}${ws.slice().reverse().map(w => row(w, false)).join("") || `<tr><td colspan="6" class="qt-na">no complete window yet</td></tr>`}</tbody></table>`;
  const note = `<div class="qt-meta${lv ? "" : " note"}">Index points, the last cash close to that session's close; realized from ${lv ? "the bars so far (" + num(100 * lv.elapsed, 0) + "% of today's window)" : "every 5-minute bar in the window"}.</div>`;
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
let stAgain = null;
async function loadStudies(){
  try { studies = await okJson(await fetchFresh(API.studies)); }
  catch(e){ studies = {unavailable: offline(e)}; }
  renderStudies();
  clearTimeout(stAgain);                       // the saved result came at once; the check for a newer one is still running
  if(studies.checking) stAgain = setTimeout(() => { if(page === "backtest") loadStudies(); }, 4000);
}
const SPLIT_NAME = {regime: "Gamma regime", zg_distance: "Distance from zero gamma", vol_tercile: "VIX / VXN third", event_day: "Event day",
                    weekday: "Weekday", opex_week: "Opex week", zero_dte_tercile: "0DTE share third"};
const STUDY_NAME = {level_reaction: "Levels vs random", splits: "When it works", rules: "Rule tester",
  regime_range: "Regime and the day's range", regime_half_hour: "Regime and the next half hour", first_expiry_levels: "First-expiry levels vs plain strikes"};
// server-written prose as a reader sees it (12 Dec 2026 sweep): "14 session(s)" -> "14 sessions", "1 day(s)" -> "1 day",
// 2026-11-20 -> Nov 20 (the year only when it is not this one), DEGRADED -> degraded
const MON3 = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const polish = (s, year = new Date().getFullYear()) => String(s == null ? "" : s).replace(/([A-Za-z][A-Za-z-]*)\((e?s)\)/g, (m, w, suf, off, str) => { const n = (str.slice(Math.max(0, off - 48), off).match(/(\d[\d,]*)(?=\D*$)/) || [])[1]; return n && +n.replace(/,/g, "") === 1 ? w : w + suf; }).replace(/\b(20\d\d)-(\d\d)-(\d\d)\b(?!T\d)/g, (m, y, mo, d) => `${MON3[+mo - 1]} ${+d}${+y === year ? "" : `, ${y}`}`).replace(/\b(DEGRADED|UNAVAILABLE|PARTIAL)\b/g, w => w.toLowerCase());
const sday = d => d ? new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", timeZone: "UTC"}) : "-";
const sdayY = d => d ? new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric", timeZone: "UTC"}) : "-";
const sgn = (x, d=3) => x == null ? "-" : (x > 0 ? "+" : "") + num(x, d);
const ivTxt = (iv, d=3) => iv ? `${sgn(iv[0], d)} to ${sgn(iv[1], d)}` : "";
const sha8 = h => h ? h.slice(0, 8) : "-";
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
    + (edge ? `Evidence, after each study's correction for the number of tests: ${esc(M.verdict.edge.join("; "))}.`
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
    `<tr><td>${STUDY_NAME[n.study]}<div class="dim">${esc(n.basis)}</div></td><td class="m">${n.have}</td><td class="m">${n.need ?? "-"}</td><td class="m">${reachedBy(n)}</td></tr>`).join("")}</table>`;
  [...$("stNeed").querySelectorAll("button.ex")].forEach(b => b.onclick = e => { e.stopPropagation(); exKey === "studies_paused" ? closeExplain() : openExplain("studies_paused"); });
  // levels vs random
  const LV = St.level_reaction, sh = Object.keys((M.level_reaction[0] || {}).shifted || {});
  const lvRow = (r, shifted) => {
      if(r.small) return `<tr class="dim"><td>${r.type}</td><td class="m">${r.touches}</td><td class="m" colspan="3">n&lt;20</td></tr>`;
      if(r.unavailable) return `<tr><td>${r.type}</td><td class="m">${r.touches}</td><td class="m">${pct(r.reject)}</td><td class="m" colspan="2">unavailable: ${esc(r.unavailable)}</td></tr>`;
      const out = r.interval[0] > 0 || r.interval[1] < 0;
      return `<tr><td>${r.type}</td><td class="m">${r.touches}</td><td class="m">${pct(r.reject)}</td><td class="m">${pct(r.baseline)}</td><td class="m"><b class="${out ? (r.difference > 0 ? "good" : "bad") : ""}">${sgn(r.difference)}</b>${ciBar(r.difference, r.interval, 0, -.5, .5)}<div class="dim">${ivTxt(r.interval)} · ${esc(r.interval_method)} · p ${num(r.p_value, 3)}${shifted ? `<br>shifted ${sh.map(k => `${k}: ${sgn(r.shifted[k])}`).join(", ")}` : ""}</div></td></tr>`;
    };
  const lvHead = `<table class="trk-table rx-table"><tr><th>Level</th><th>Touches</th><th>Rejected</th><th>Random</th><th>Difference, 95%</th></tr>`;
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
      + `A level already traded earlier that day is set aside (${set} here). ${esc(polish(V.text || "no proven edge yet")).replace(/^./, c => c.toUpperCase())}${V.tested ? `, after Benjamini-Hochberg across ${V.tested} tested half-hours × levels` : ""}. `
      + `${B.rebuilt ? `${B.rebuilt} of ${n} rows were rebuilt by the ledger backfill. ` : ""}Roll-week sessions: ${B.roll_week}.${Object.entries(left).map(([w, ds]) => ` Left out, ${esc(w)}: ${ds.join(", ")}.`).join("")}</div>`;
  } else {
  $("stLvlSub").textContent = `${SLs.length ? "from 9:30 AM ET · " : ""}${M.sessions} sessions through ${sday(M.data_through)} · v${LV.version} ${sha8(LV.sha256)}`;
  const P = X.pooled, pts = v => `${v > 0 ? "+" : v < 0 ? "−" : ""}${num(Math.abs(100 * v), 0)}`;
  // the test named before its first session (pooled_v1.json): new sessions only, run once
  const clean = c => !c ? "" : !c.result ? ` The clean test uses only sessions from ${sday(c.from)} on and runs once, at ${c.need} touches: ${c.touches} so far.`
    : ` Clean test, ${c.result.touches} touches on ${c.result.days} days from ${sday(c.from)}: ${pts(c.result.difference)} points, 95% range ${pts(c.result.interval[0])} to ${pts(c.result.interval[1])}, <b>${c.result.interval[0] > 0 ? "passed" : "no edge found"}</b>.`;
  const all = !P || !P.touches ? "" : `<div class="lv-all"><div class="big">${pts(P.difference)}<span>points against random levels</span></div>${ciBar(P.difference, P.interval, 0, -.3, .3)}</div><p class="expl">All levels together, NQ and ES: turned price back at <b>${pct(P.reject)}</b> of ${P.touches} touches on ${P.days} days; random levels ${pct(P.random)}. Difference ${pts(P.difference)} points, 95% range ${pts(P.interval[0])} to ${pts(P.interval[1])}: <b>${P.interval[0] > 0 ? "better than random" : P.interval[1] < 0 ? "worse than random" : "no proven edge yet"}</b>.${clean(P.clean)}</p>`;
  $("stLvl").innerHTML = `${all}${lvHead}${M.level_reaction.map(r => lvRow(r, true)).join("")}</table><div class="expl note">Rejected: price turns 4 tolerances back before a 1-minute close beyond the level. Random: the same rule at ${LV.baseline_per_type.toLocaleString("en-US")} random levels per type, the same distance from the open. Intervals from 10,000 whole-session resamples, seed ${X.seed}.</div><div class="expl">Roll-week sessions: ${M.roll_week_sessions}.</div>`;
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
  const e = r.per_trade, ps = r.per_session, nr = r.without_roll_weeks || {};
  $("stRule").innerHTML = `<div class="trk-kpis">`
    + kpi("Expectancy per trade", `${sgn(e.r.mean, 2)} R`, `${ivTxt(e.r.interval, 2)} · ${sgn(e.pts.mean, 1)} pts · $${num(e.usd.mean, 0)} · p ${num(e.r.p_value, 3)}, ${num(r.p_adjusted, 3)} adjusted for ${r.tries} tries`)
    + kpi("Per session", `$${num(ps.usd.mean, 0)}`, `${ivTxt(ps.usd.interval, 0)} · ${r.oos_sessions} sessions`)
    + kpi("Win rate", pct(r.win_rate), `avg win $${num((r.avg_win || {}).usd, 0)} · avg loss $${num((r.avg_loss || {}).usd, 0)}`)
    + kpi("Max drawdown", `$${num(r.max_drawdown_usd, 0)}`, `longest losing streak ${r.longest_losing_streak} · in-sample ${sgn(r.in_sample_r, 2)} R vs ${sgn(r.out_of_sample_r, 2)} R out of sample`)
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
    + kpi("Walls held when touched", pct(wh.rate), wh.n ? `${ciBar(wh.rate, wh.ci, wh.baseline && wh.baseline.rate)}${wh.k} of ${wh.n} touches${wh.baseline ? ` · plain levels ${pct(wh.baseline.rate)}` : ""}` : "no wall touched yet")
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
    ${row("Call wall held when touched", S.call_wall.held, `Reached on ${S.call_wall.touched.k} of ${S.call_wall.touched.n} sessions with a wall above.`)}
    ${row("Put wall held when touched", S.put_wall.held, `Reached on ${S.put_wall.touched.k} of ${S.put_wall.touched.n} sessions with a wall below.`)}
    ${row("Walls held vs plain levels", wh, !wb && wh.n ? "plain levels unavailable" : wb ? `${wallVerdict} plain levels at the same distances held ${pct(wb.rate)} (${wb.days.toLocaleString("en-US")} sessions)` : "Needs a touched wall to compare.", wb && wb.rate)}
    ${row("Walls held to within 5% of the expected move", ws, !sb && ws && ws.n ? "plain levels unavailable" : sb ? `${slipVerdict} plain levels ${pct(sb.rate)}. A strict test: any price level rarely passes<span class="note">. Held = at its worst, price went no more than 5% of the expected move past the wall, all session. The row above asks only where the session closed (${esc(trk.slip_rule.name)} ${sha8(trk.slip_rule.sha256)})</span>` : "Needs a touched wall to compare.", sb && sb.rate)}
    ${row("Traded through zero gamma", S.zg_crossed, "")}
    ${row("Bias direction right", S.bias, `${biasVerdict} always picking the more common direction: ${pct(bi.baseline)}<span class="note"> Neutral days are not graded.</span>`, bi.baseline)}
    ${row("Base case beat \"no change\"", S.target_beat, `<span class="note">The close was nearer the base-case target than to the price the plan was made at.</span>`)}
    ${row("Closed nearer the most-gamma strike", S.magnet, `positive gamma only<span class="note">: the close ended nearer the absolute gamma strike than the open</span>`)}
  </table>` : `<div class="expl">Nothing graded yet. The first plan is graded after its session closes.</div>`;
  // every session
  const ss = (trk.sessions || []).filter(s => trkM === "ALL" || s.market === trkM);
  const live = ss.filter(s => !s.rebuilt);          // rebuilt plans are counted apart everywhere but the strip and this list
  renderStrip(ss); renderTrackMoves(live); renderTrackSplit(live); renderReactions(); renderTrackSources();
  $("trkCsv").onclick = () => trackCsv(ss);
  $("trkLogSub").textContent = `${ss.length} session${ss.length === 1 ? "" : "s"} · newest first`;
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
    if(!p) return `<tr>${dayTd}<td>${esc(s.market)}</td><td colspan="10" class="dim">${esc(s.why || s.status)}</td></tr>`;
    const reg = p.regime ? regWord(p.regime) : "", regCol = regInk(p.regime);
    const tail = s.status === "pending" ? `<span class="trk-tag">${pendWord(s.session)}</span>` : s.status === "no_prices" ? `<span class="trk-tag bad">no price data</span>` : "";
    const rb = s.rebuilt ? `<span class="trk-tag" title="Frozen later from saved snapshots; the data is timestamped ${esc(new Date(p.asof).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}))} ET, before the open">rebuilt</span>` : "";
    const fix = s.correction ? `<span class="trk-tag" title="Graded first on the 3:59 PM minute bar (${esc(num(s.correction.recorded, 2))}), which misses the closing print. Shown here on the official close, ${esc(num(s.correction.official, 2))}. The original grade stays in the public record.">corrected</span>` : "";
    return `<tr>${dayTd}<td>${esc(s.market)}</td><td><span style="color:${regCol}">${esc(reg)}</span> · ${esc(p.bias || "-")}</td><td class="m">${num(p.ref, 2)}</td><td class="m">${num(p.em, 0)}</td>
      <td class="m">${o ? `${num(o.close, 2)} <span class="${o.move >= 0 ? "c-good" : "c-bad"}">${signed(o.move_em, 2)}σ</span>` : "-"}</td>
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
    g += `<text x="${pl + (first + n / 2) * bw}" y="${H - 8}" text-anchor="middle">${esc(d.slice(5))}</text>`; });
  svg.setAttribute("width", W); svg.setAttribute("height", H); svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.innerHTML = g;
  svg.onmousemove = e => {
    const i = Math.max(0, Math.min(rows.length - 1, Math.floor((e.clientX - svg.getBoundingClientRect().left - pl) / bw))), s = rows[i], o = s.outcome;
    tip.innerHTML = `<b>${esc(s.session)} ${esc(s.market)}</b><br>Move ${signed(o.move, 0)} pts · ${signed(o.move_em, 2)}σ<br>${o.em_close ? "Closed inside the band" : "Closed outside the band"} · ${esc(regWord(s.plan.regime))}`;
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
    <div class="expl mt-2">Key levels since ${R.since ? sdayY(R.since) : "the start"}${R.full_since && R.full_since !== R.since ? `; the other level types since ${sdayY(R.full_since)}` : ""}. A verdict needs ${need}+ touches.</div>`;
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
  const rows = ss.map(s => { const p = s.plan || {}, o = s.outcome || {}; return [s.session, s.market, s.status, p.regime, p.bias, p.confidence, p.ref, p.em, o.open, o.high, o.low, o.close, o.move, o.move_em, o.em_close, o.bias_hit, s.source, s.rebuilt].map(q).join(","); });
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


// ---------- GEX live table: net DEX / GEX / OI / volume by strike, for the expirations you pick
// two expirations can share a date (the AM-settled monthly and the PM-settled weekly root): the tooltip says which
const ldSettle = tag => tag == null ? "" : /AM/.test(tag) ? ", AM-settled monthly (settles on the opening prints)" : ", PM-settled (settles on the close)";   // gexsys/ladder.py: no " AM" = PM
let ldSel = (() => { try { return new Set(JSON.parse(store.get("gex.ldsel", "[]"))); } catch(e){ return new Set(); } })();
let ldRowsN = Number(store.get("gex.ldrows", "51"));
const MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const ldDate = d => d === "other" ? "LATER" : `${MON[Number(d.slice(5, 7)) - 1]} ${Number(d.slice(8, 10))}`;
const compact = x => x == null || !isFinite(x) ? "-" : (x < 0 ? "-" : "+") + "$" + (Math.abs(x) >= 1e9 ? num(Math.abs(x) / 1e9, 2) + "B" : Math.abs(x) >= 1e6 ? num(Math.abs(x) / 1e6, 1) + "M" : num(Math.abs(x) / 1e3, 0) + "K");
function renderLiveTable(){
  const w = curW();
  if(!w || !w.result){ $("ldRows").innerHTML = `<div>${stateHtml("empty", "No table yet", "The live table is built from the options chain. It appears with the first calculation, within a minute.")}</div>`; return; }
  const r = w.result, s = r.summary, L = r.mapped || s, LD = r.ladder;
  if(!LD || !LD.rows || !LD.rows.length){ $("ldRows").innerHTML = `<div class="expl">The live table appears after the next refresh.</div>`; return; }
  const m = r.mapped && r.mapped.mapping, fac = m ? m.factor : 1, off = m ? m.offset || 0 : 0;
  const fut = k => Math.round((k * fac + off) * 4) / 4;
  const ref = L.futures_equiv_of_ref || s.ref_price;
  const E = LD.expirations;
  [...ldSel].forEach(i => { if(!E[i]) ldSel.delete(i); });
  const all = ldSel.size === 0, on = i => all || ldSel.has(i);
  // expiration strip
  const emax = Math.max(1, ...E.map(e => Math.abs(e.net)));
  // settled since this reading: AM monthlies at the open, the rest at the close (marketcal's times, via data.calendar)
  const cal = data && data.calendar, ses = d => [...((cal && cal.past_sessions) || []), ...((cal && cal.sessions) || [])].find(x => x.date === d);
  const expired = e => { const x = e.date !== "other" && ses(e.date); return !!x && Date.now() >= Date.parse(/AM/.test(e.tag || "") ? x.open : x.close); };
  $("ldStrip").innerHTML = E.map((e, i) => {
    const h = Math.max(3, Math.round(Math.abs(e.net) / emax * 34)), pos = e.net >= 0;
    return `<button class="ld-exp${on(i) ? " on" : ""}" data-i="${i}" type="button" title="${esc(e.date === "other" ? "Every later expiration in the basket" : e.date + ldSettle(e.tag))}: net GEX ${esc(money(e.net))}, net DEX ${esc(compact(e.dex))}">
      <span class="ld-d">${ldDate(e.date)}</span><span class="ld-dte">${e.dte == null ? "rest" : expired(e) ? "expired" : num(e.dte, 1) + " DTE"}</span><span class="ld-tag">${esc(e.tag || "")}</span>
      <i class="ld-dot" style="background:${pos ? "var(--pos)" : "var(--neg)"}"></i>
      <span class="ld-mini"><i style="height:${h}px;background:${pos ? "var(--pos)" : "var(--neg)"}"></i></span><span class="ld-v ${pos ? "pos" : "neg"}">${compact(e.net)}</span></button>`;
  }).join("");
  [...$("ldStrip").children].forEach(b => b.onclick = () => { const i = Number(b.dataset.i); ldSel.has(i) ? ldSel.delete(i) : ldSel.add(i); if(ldSel.size === E.length) ldSel.clear(); store.set("gex.ldsel", JSON.stringify([...ldSel])); renderLiveTable(); });
  $("ldAll").onclick = () => { ldSel.clear(); store.set("gex.ldsel", "[]"); renderLiveTable(); };
  $("ldAll").classList.toggle("on", all);
  $("ldStripSub").textContent = all ? "all expirations" : `${ldSel.size} selected · click to add or remove`;
  // rows: sums over the selected expirations
  const sum = row => { const t = [0, 0, 0, 0, 0, 0]; for(const [i, v] of Object.entries(row.x)) if(on(Number(i))) v.forEach((x, j) => t[j] += x); return t; };
  let rows = LD.rows.map(row => ({k: row.k, f: fut(row.k), v: sum(row)}));
  const near = rows.reduce((b, x, i) => Math.abs(x.f - ref) < Math.abs(rows[b].f - ref) ? i : b, 0);
  const half = Math.floor(ldRowsN / 2);
  rows = rows.slice(Math.max(0, near - half), Math.max(0, near - half) + ldRowsN);
  $("ldZoom").innerHTML = [[21, "Tight"], [35, "Normal"], [51, "Wide"]].map(([n, t]) => `<button role="tab" aria-selected="${ldRowsN === n}" data-n="${n}">${t}</button>`).join("");
  [...$("ldZoom").children].forEach(b => b.onclick = () => { ldRowsN = Number(b.dataset.n); store.set("gex.ldrows", String(ldRowsN)); renderLiveTable(); });
  const col = j => Math.max(1, ...rows.map(x => Math.abs(j === 2 ? x.v[2] - x.v[3] : j === 4 ? x.v[4] - x.v[5] : x.v[j])));
  const mx = {dex: col(1), gex: col(0), oi: col(2), vol: col(4)};
  // levels, in futures prices, placed on the nearest row
  const lv = [];
  const addL = (p, code, name, cls, share) => { if(p != null && isFinite(p)) lv.push({p, code, name, cls, share}); };
  addL(pickP(L.zero_gamma), "ZG", "Zero gamma", "zg"); addL(pickP(L.call_wall), "CW", "Call wall", "pos"); addL(pickP(L.put_wall), "PW", "Put wall", "neg");
  const rk = s.ranked || {};
  // strikes ranked near price over every expiry: named apart from the indicator's first-expiry C1 / P1 / Ab1
  (rk.call || []).forEach((x, i) => addL(fut(x.price), "+G" + (i + 1), `Most +GEX near price${i ? " #" + (i + 1) : ""}`, "pos", x.share));
  (rk.put || []).forEach((x, i) => addL(fut(x.price), "−G" + (i + 1), `Most −GEX near price${i ? " #" + (i + 1) : ""}`, "neg", x.share));
  (rk.abs || []).forEach((x, i) => addL(fut(x.price), "AG" + (i + 1), `Most gamma near price${i ? " #" + (i + 1) : ""}`, "ag", x.share));
  const X = (L.extras || {}).expected_move || {};
  const emd = X.daily_points_fut || X.daily_points, ema = X.anchor_fut || X.anchor;
  if(emd && ema){ addL(ema + emd, "EM+", "Expected high", "em"); addL(ema - emd, "EM-", "Expected low", "em"); }
  const at = new Map();
  lv.forEach(l => { const i = rows.reduce((b, x, j) => Math.abs(x.f - l.p) < Math.abs(rows[b].f - l.p) ? j : b, 0);
    if(Math.abs(rows[i].f - l.p) <= LD.width * fac * 0.75) (at.get(i) || at.set(i, []).get(i)).push(l); });
  const zgRow = [...at.entries()].find(([, ls]) => ls.some(l => l.code === "ZG"));
  const priceRow = rows.reduce((b, x, i) => Math.abs(x.f - ref) < Math.abs(rows[b].f - ref) ? i : b, 0);
  const bar = (v, max) => { const p = Math.min(50, Math.abs(v) / max * 50); return `<i class="${v >= 0 ? "p" : "n"}" style="${v >= 0 ? "left:50%" : `left:${50 - p}%`};width:${p}%"></i>`; };
  $("ldRows").innerHTML = rows.map((x, i) => {
    const ls = at.get(i) || [], v = x.v;
    return `<div class="ld-row${i === priceRow ? " px" : ""}${zgRow && zgRow[0] === i ? " zgr" : ""}" data-i="${i}">
      <span class="ld-lv">${ls.map(l => `<b class="ld-chip ${l.cls}">${esc(l.code)}</b>`).join("")}${i === priceRow ? `<b class="ld-chip px">${num(ref, 2)}</b>` : ""}</span>
      <span class="ld-bar">${bar(v[1], mx.dex)}</span>
      <span class="ld-bar ld-gex">${bar(v[0], mx.gex)}<em class="${v[0] >= 0 ? "p" : "n"}">${Math.abs(v[0]) >= mx.gex * 0.08 ? compact(v[0]) : ""}</em></span>
      <span class="ld-bar">${bar(v[2] - v[3], mx.oi)}</span>
      <span class="ld-k">${num(x.f, 0)}</span>
      <span class="ld-bar">${bar(v[4] - v[5], mx.vol)}</span></div>`;
  }).join("");
  const tip = $("ldTip");
  [...$("ldRows").children].forEach(el => {
    el.onmouseenter = () => {
      const x = rows[Number(el.dataset.i)], v = x.v, ls = at.get(Number(el.dataset.i)) || [];
      tip.innerHTML = `<b>${num(x.f, 2)}</b> <span class="c-ink3">(${esc(s.options_source || w.source)} ${num(x.k, 0)})</span>
        <br>Net GEX <b class="${v[0] >= 0 ? "c-pos" : "c-neg"}">${money(v[0])}</b> per 1% · net DEX ${compact(v[1])}
        <br>OI calls ${num(v[2], 0)} / puts ${num(v[3], 0)} · ${s.backup ? "no volume (OCC open interest only)" : `volume calls ${num(v[4], 0)} / puts ${num(v[5], 0)}`}${ls.length ? `<br>${ls.map(l => esc(l.code + " " + l.name + (l.share ? ` (${num(100 * l.share, 1)}% of gamma)` : ""))).join("<br>")}` : ""}`;
      tipAt(tip, 170, (el.offsetTop + el.offsetHeight + 40));
    };
    el.onmouseleave = () => { tip.classList.remove("on"); };
  });
  $("ldSub").textContent = `${num(LD.width * fac, 1)}-pt rows in ${w.market} prices · ${all ? "all expirations" : `${ldSel.size} expiration${ldSel.size === 1 ? "" : "s"}`} · ${liveVol(s) ? `OCC open interest, today's live smile${s.smile.credit ? ` · ${s.smile.credit}` : ""}` : s.chain === "occ+lse" ? `OCC open interest, previous session's smile${s.smile && s.smile.credit ? ` · ${s.smile.credit}` : ""}` : s.backup ? "OCC open interest, one vol per expiry" : s.chain === "tradier" ? `Tradier full chain, quotes ${quoteWord(s)}` : "15-min delayed"}`;
  // side panel
  const T = LD.rows.reduce((t, row) => { sum(row).forEach((x, j) => t[j] += x); return t; }, [0, 0, 0, 0, 0, 0]);
  const gT = E.reduce((a, e, i) => a + (on(i) ? e.net : 0), 0), dT = E.reduce((a, e, i) => a + (on(i) ? e.dex : 0), 0);
  $("ldPrice").innerHTML = `<div class="eyebrow">${esc(w.market)} · ${esc((s.options_source || w.source) + (s.etf ? "+" + s.etf : ""))}${refAt(s.ref_time)}</div>
    <div class="big">${num(ref, 2)}</div>
    <div class="ld-cards"><div><div class="eyebrow">Net GEX</div><b class="${gT >= 0 ? "c-pos" : "c-neg"}">${money(gT)}</b><span>per 1% move</span></div>
      <div><div class="eyebrow">Net DEX</div><b class="${dT >= 0 ? "c-pos" : "c-neg"}">${compact(dT)}</b><span>modeled dealer delta, $</span></div></div>
    <div class="expl mt-2">${all ? "All expirations" : "Selected expirations only"}. Regime (all expirations): <b>${esc(regWord(s.regime))}</b>.</div>`;
  const lvs = lv.filter((l, i, a) => a.findIndex(z => z.code === l.code) === i).sort((a, b) => b.p - a.p);
  // the price in its place among them (it was squeezed under the last level, 23 Dec 2026)
  const pxRow = `<div class="ld-pxr"><b class="ld-chip px">PX</b><span>${esc(w.market)} ${w.result.mapped ? "equiv. of " + esc(w.source) : "price"}</span><em>${num(ref, 2)}</em></div>`;
  $("ldLevels").innerHTML = `<div class="ld-list">${lvs.map((l, i) => `${l.p < ref && (i === 0 || lvs[i - 1].p >= ref) ? pxRow : ""}<div><b class="ld-chip ${l.cls}">${esc(l.code)}</b><span${l.share ? ` title="${num(100 * l.share, 1)}% of gamma"` : ""}>${esc(l.name)}</span><em>${num(l.p, 2)}</em></div>`).join("")}${lvs.length && lvs[lvs.length - 1].p < ref ? "" : pxRow}</div>`;
  // put/call over every strike of the selected expirations (the ladder's per-expiration totals: over all of them, the
  // Levels page's ratios); a reading saved before those totals sums only its rows near price, and says so
  const F = E.every(e => e.oi && e.vol) ? E.reduce((t, e, i) => { if(on(i)){ t[0] += e.oi[0]; t[1] += e.oi[1]; t[2] += e.vol[0]; t[3] += e.vol[1]; } return t; }, [0, 0, 0, 0]) : null;
  const pcOI = F ? (F[0] ? F[1] / F[0] : null) : T[2] ? T[3] / T[2] : null, pcV = F ? (F[2] ? F[3] / F[2] : null) : T[4] ? T[5] / T[4] : null;
  const pcWhere = F ? `Put/call: every strike of ${all ? "all expirations (the Levels page's ratios)" : "the selected expirations"}.`
    : "Put/call: only the strikes near price that the table holds (this reading has no whole-chain totals).";
  const act = rows.reduce((b, x) => x.v[4] + x.v[5] > b.v[4] + b.v[5] ? x : b, rows[0]);
  const vDay = volDay();
  const vLag = /TRADIER/i.test(s.provider || "") ? "from your Tradier quotes" : "15-min delayed";
  $("ldActivity").innerHTML = `<div class="metrics">
    <div class="metric"><div class="eyebrow">Put/call OI</div><div class="v">${pcOI == null ? "-" : num(pcOI, 2)}</div><div class="s">${pcOI == null ? "" : pcOI > 1 ? "more puts open" : "more calls open"}</div></div>
    <div class="metric"><div class="eyebrow">Put/call volume</div><div class="v">${s.backup || pcV == null ? "-" : num(pcV, 2)}</div><div class="s">${s.backup ? NO_VOLUME : pcV == null ? "" : pcV > 1 ? `puts traded more ${vDay}` : `calls traded more ${vDay}`}</div></div>
    <div class="metric"><div class="eyebrow">Most traded strike</div><div class="v">${s.backup ? "-" : num(act.f, 0)}</div><div class="s">${s.backup ? NO_VOLUME : num(act.v[4] + act.v[5], 0) + ` contracts ${vDay}`}</div></div>
    <div class="metric"><div class="eyebrow">Biggest net GEX strike</div><div class="v">${num(rows.reduce((b, x) => Math.abs(x.v[0]) > Math.abs(b.v[0]) ? x : b, rows[0]).f, 0)}</div><div class="s">in the rows shown</div></div></div>
    <div class="expl">${F ? `<span class="note">${pcWhere}</span>` : pcWhere} ${s.backup ? "Open interest from OCC as of the last close; no volume (OCC has none)." : `Open interest is as of the previous close; volume is ${vDay === "today" ? "today's" : "the last session's"}, ${vLag}.`}</div>`;
}

// ---------- market tape: real quotes (Yahoo, exchange data delayed), scrolling across the top
let quotes = null;
async function loadQuotes(){
  try { quotes = await okJson(await fetchFresh(API.quotes)); } catch(e){ return; }
  renderTape();
  renderTicker();
}
function renderTape(){
  const qs = (quotes && quotes.quotes) || [];
  if(!qs.length){ $("mqTrack").innerHTML = ""; return; }
  const one = qs.map(q => {
    const pc = q.pct == null ? null : Math.round(q.pct * 100) / 100, up = pc > 0, dn = pc < 0, cls = up ? "up" : dn ? "dn" : "";
    // like a trading desk tape: $ on every price, whole dollars from 1,000 up, cents below
    const px = q.kind === "yield" ? num(q.price, 2) + "%" : "$" + num(q.price, q.price >= 1000 ? 0 : 2);
    const when = new Date(q.time).toLocaleString("en-US", {...ET, month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
    return `<span class="mq-i${q.stale ? " stale" : ""}" title="${esc(q.symbol)} · last ${esc(when)} ET${q.stale ? " (could not refresh)" : ""}${pc == null ? " · change unavailable: Yahoo has no close for the day before" : ""}"><b>${esc(q.label)}</b><em>${px}</em><i class="${cls}">${up ? "▲ " : dn ? "▼ " : ""}${pc == null ? "–" : (pc === 0 ? "+0.00" : signed(pc, 2)) + "%"}</i></span>`;
  }).join("");
  $("mqTrack").innerHTML = `<div class="mq-run">${one}</div><div class="mq-run" aria-hidden="true">${one}</div>`;
  $("mqTrack").style.setProperty("--mq-dur", Math.max(40, qs.length * 4.5) + "s");
}

// ---------- GEX heatmap: futures candles (Lightweight Charts) with the gamma history painted underneath
let hm = null;            // the heatmap data, shared by every chart that draws it (Heatmap, Cockpit)
let hmSpan = store.get("gex.hmspan2", "2d");        // visible range: today's session, two sessions (default), or everything loaded
let hmTf = store.get("gex.hmtf", "5m"), hmOpacity = Number(store.get("gex.hmop", "50")), hmShowLv = store.get("gex.hmlv", "1") === "1", hmShowVw = store.get("gex.hmvw", "1") === "1";
const hmUrl = () => STATIC ? `data/heatmap-${market}-${hmTf}.json` : `/api/heatmap?market=${encodeURIComponent(market)}&tf=${hmTf}`;
// a chart tooltip: shown (class "on") at x, y inside its chart; hidden by removing "on"
const tipAt = (el, x, y) => { el.classList.add("on"); Object.assign(el.style, {left: x + "px", top: y + "px"}); };
const cssVar = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
// any CSS colour (hex, rgb() or the OKLCH tokens) as [r, g, b]: painted on a 1-pixel canvas and read back, because
// getComputedStyle returns OKLCH as OKLCH and the chart library (lightweight-charts 4.2) cannot parse it
const RGB_PX = document.createElement("canvas").getContext("2d", {willReadFrequently: true});
function rgbOf(c){ RGB_PX.clearRect(0, 0, 1, 1); RGB_PX.fillStyle = "#000"; RGB_PX.fillStyle = c; RGB_PX.fillRect(0, 0, 1, 1); return [...RGB_PX.getImageData(0, 0, 1, 1).data.slice(0, 3)]; }
// a token for the chart library: always rgb()
const lcVar = n => `rgb(${rgbOf(cssVar(n)).join(",")})`;
// the chart library (164 KB) loads only when a chart opens, off the first screen's critical path (decision 001, C2)
let lcPending = null;
function needCharts(){
  if(window.LightweightCharts) return Promise.resolve(true);
  return lcPending = lcPending || new Promise(done => {
    const s = document.createElement("script");
    s.src = "assets/lightweight-charts-4.2.0.js";
    const fail = () => { lcPending = null; s.remove(); done(false); };   // a later try can load it again
    s.onload = () => window.LightweightCharts ? done(true) : fail();     // a 200 that is not the library (a Wi-Fi login page)
    s.onerror = fail;
    document.head.appendChild(s);
  });
}
const LC_FAIL = "The chart library could not load. Check your connection and refresh.";
async function loadHeatmap(){
  if(!(await needCharts())){ $("hmMsg").textContent = LC_FAIL; $("hmMsg").hidden = false; return; }
  const want = market + hmTf;
  if(hm && hm._key !== want){ HMC.hold(); for(const id of ["hmSub", "hmNote", "hmScale"]) $(id).textContent = ""; }
  let got;
  try { got = await okJson(await fetchFresh(hmUrl())); }
  catch(e){ $("hmMsg").textContent = offline(e); $("hmMsg").hidden = false; return; }
  if(want !== market + hmTf) return;                       // the market or timeframe changed while loading
  hm = got; hm._key = want;                                 // which market and timeframe this data is for
  renderHeatmap();
}
// a level's path through the snapshots without short flickers: median of 7, then a change only
// counts once it holds for two snapshots in a row (walls often hop between two strikes and back)
function hmSteady(vals){
  const med = vals.map((v, i) => { const w = vals.slice(Math.max(0, i - 3), i + 4).filter(x => x != null).sort((a, b) => a - b); return v == null || !w.length ? null : w[w.length >> 1]; });
  const out = []; let cur = null;
  med.forEach((v, i) => { if(cur == null || (v != null && v !== cur && med[i + 1] === v)) cur = v; out.push(v == null ? null : cur); });
  return out;
}
// New York time for the heatmap's axis and crosshair (the chart library would show UTC)
const hmFmt = {
  hm: new Intl.DateTimeFormat("en-US", {...ET, hour: "2-digit", minute: "2-digit", hourCycle: "h23"}),   // matching only ("09:30")
  hm12: new Intl.DateTimeFormat("en-US", {...ET, hour: "numeric", minute: "2-digit"}),                 // what the axis shows
  day: new Intl.DateTimeFormat("en-US", {timeZone: "UTC", month: "short", day: "numeric"}),      // the chart's day marks are UTC midnights
  full: new Intl.DateTimeFormat("en-US", {...ET, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}),
  wd: new Intl.DateTimeFormat("en-US", {...ET, weekday: "short", month: "short", day: "numeric"}),   // "Fri Dec 11 open", month-first
};
// a column's price k (index points) in futures with the mapping saved with its snapshot (gexsys/heatmap.py: f, o), never
// a later ratio; a column saved before that carries none and takes the file's (factor, offset). The heat image's bands
// (25-40 points) and the hover's band lookup keep the file's factor: the gap stays under one band
function colFut(c, k, factor, offset){
  const v = c && c[k];
  if(v == null) return null;
  const f = c.f != null ? c.f : factor, o = c.f != null ? c.o || 0 : offset;
  return Math.round((v * f + o) * 4) / 4;
}
// a wall's path, one [from bar, to bar, futures price, strike] per column: steadied in index points, so one strike stays
// one run while the basis drifts, and each column sits at its own map's price
function hmLevelRuns(C, k, factor, offset){
  const st = hmSteady(C.map(c => c[k] == null ? null : c[k]));
  return C.map((c, i) => [c._bar, C[i + 1] ? C[i + 1]._bar : null, st[i] == null ? null : colFut({...c, [k]: st[i]}, k, factor, offset), st[i]]);
}
// the card's "as of": the newest GEX snapshot and the newest candle in the file, not the time it was loaded
// live: say when the newest snapshot or bar is older than its limit (gexsys/freshness.py); not in a replay
function hmAsOf(h, tf, live = true, est = ""){
  const s = h.columns[h.columns.length - 1], c = h.candles[h.candles.length - 1], n = h.columns.length;
  const tfS = (parseInt(tf, 10) || 1) * 60;                // a bar counts from its end: one still forming is not old
  const sOld = live && s ? overAge(s.t * 1000, "levels") : "", cOld = live && c ? overAge((c[0] + tfS) * 1000, "candles") : "";
  return `${tf} candles, delayed${c ? `, last ${tmET(c[0] * 1000)} ET` : ""}${cOld ? ` (${cOld})` : ""}${est}`
    + ` · ${n} GEX snapshot${n === 1 ? "" : "s"}${s ? `, latest ${tmET(s.t * 1000)} ET` : ""}${sOld ? ` (${sOld})` : ""}`;
}
function hmTimeOpts(){
  return {localization: {timeFormatter: t => hmFmt.full.format(new Date(t * 1000)) + " ET", priceFormatter: p => num(p, 2)},
    timeScale: {tickMarkFormatter: (t, type) => type < 3 ? hmFmt.day.format(new Date(t * 1000)) : hmFmt.hm12.format(new Date(t * 1000))}};
}
// cash opens (9:30 AM ET, a marker each day) and futures-session starts (the first bar after 18:00 ET or after a gap)
function hmSessions(times){
  const opens = [], starts = [];
  times.forEach((t, i) => {
    const clock = t % 1800 ? "" : hmFmt.hm.format(new Date(t * 1000));          // New York is whole hours from UTC: 9:30 and 18:00 fall on a half-hour
    if(clock === "09:30"){ const q = Object.fromEntries(hmFmt.wd.formatToParts(new Date(t * 1000)).map(x => [x.type, x.value])); opens.push([t, `${q.weekday} ${q.month} ${q.day}`]); }
    if(i === 0 || clock === "18:00" || t - times[i - 1] > 3600) starts.push(i);
  });
  return {opens, starts};
}
// one column per candle: snapshots that fall in the same bar are averaged band by band (several 2 px
// slivers drawn on top of each other stacked their colour into stripes)
function hmPerBar(cols, times){
  const out = [];
  for(const c of cols){
    const bar = hmSnap(times, c.t), prev = out[out.length - 1];
    if(prev && prev._bar === bar && !!prev.rel === !!c.rel && prev.w === c.w && prev.base === c.base && prev.v.length === c.v.length){
      prev._n++; prev.v = prev.v.map((v, b) => v + (c.v[b] - v) / prev._n);   // running mean
      Object.assign(prev, {zg: c.zg, cw: c.cw, pw: c.pw, t: c.t});
    } else out.push({...c, v: c.v.slice(), _bar: bar, _n: 1});
  }
  return out;
}
// each band averaged with the same price band in the snapshots around it (same kind only), so
// back-to-back snapshots that differ slightly don't paint as stripes; the tooltip keeps the raw values
function hmSmooth(cols, k = 3){
  return cols.map((c, i) => {
    const sum = new Map(), n = [];
    for(let j = Math.max(0, i - k); j <= Math.min(cols.length - 1, i + k); j++){
      const o = cols[j];
      if(!!o.rel !== !!c.rel || o.w !== c.w) continue;
      n.push(j);
      o.v.forEach((v, b) => { const key = Math.round((o.base + b * o.w) * 100); sum.set(key, (sum.get(key) || 0) + v); });
    }
    return {...c, v: c.v.map((_, b) => (sum.get(Math.round((c.base + b * c.w) * 100)) || 0) / n.length)};
  });
}
// the heat as one image over the whole chart: a pixel per candle across, and 4 per price band down (top = highest).
// Each candle shows the latest snapshot at or before it. A band's middle rows keep its own value and only its edge
// rows blend a quarter of the neighbouring band, so bands stay crisp with soft edges when the image is stretched
const HM_ROWS = 4, HM_FLOOR = 0.18;
// a candle more than 90 minutes after the newest saved snapshot has no GEX: it gets the hatched "no saved GEX" ground
// instead of an old snapshot's colour (the hosted build runs every few minutes while futures trade, hourly when closed)
const HM_GAP_S = 5400;
// the runs of candles with no saved GEX, as [first, last] candle indexes
function hmGaps(times, cols){
  const out = []; let ci = -1;
  for(let k = 0; k < times.length; k++){
    while(ci + 1 < cols.length && (cols[ci + 1]._bar == null || cols[ci + 1]._bar <= times[k])) ci++;
    if(ci < 0 || times[k] - cols[ci].t <= HM_GAP_S) continue;
    const last = out[out.length - 1];
    last && last[1] === k - 1 ? last[1] = k : out.push([k, k]);
  }
  return out;
}
// the runs of candles drawn from a snapshot whose options were not trading (NDX after the close), as [first, last,
// moved]: moved = the close's chain priced at the futures' price (it moves with them), else held at the close
function hmHeld(times, cols){
  const out = []; let ci = -1;
  for(let k = 0; k < times.length; k++){
    while(ci + 1 < cols.length && (cols[ci + 1]._bar == null || cols[ci + 1]._bar <= times[k])) ci++;
    if(ci < 0 || !cols[ci].held || times[k] - cols[ci].t > HM_GAP_S) continue;
    const last = out[out.length - 1], mv = !!cols[ci].moved;
    last && last[1] === k - 1 && last[2] === mv ? last[1] = k : out.push([k, k, mv]);
  }
  return out;
}
// the futures VWAP from each session start (the 6:00 PM ET reopen, or the first bar after an hour's break): the running
// sum of typical price x volume over the running volume. A session's first bar is a break in the line, not a jump
// from the last session's value; bars before the session's first traded volume have no VWAP yet. The chart library draws
// straight across a bar without a value, so the segment that leaves the last one before the break is transparent
function hmVwap(candles, starts){
  const out = [], st = new Set(starts); let pv = 0, vol = 0;
  candles.forEach((c, i) => {
    if(st.has(i)){
      pv = 0; vol = 0;
      if(i > 0){ const last = out.findLast(o => o.value != null); if(last) last.color = "transparent"; out.push({time: c[0]}); }
    }
    const v = c[5] || 0;
    pv += (c[2] + c[3] + c[4]) / 3 * v; vol += v;
    if(vol > 0 && !(st.has(i) && i > 0)) out.push({time: c[0], value: Math.round(pv / vol * 100) / 100});
    else if(vol <= 0 && !(st.has(i) && i > 0)) out.push({time: c[0]});
  });
  return out;
}
function hmAtlas(hm, pos, neg, maxA){
  const C = hm._cols, times = hm._times, N = times.length;
  if(!C.length || !N) return null;
  const ws = {}; C.forEach(c => ws[c.w] = (ws[c.w] || 0) + 1);
  const w = Number(Object.keys(ws).sort((a, b) => ws[b] - ws[a])[0]);        // the usual band width
  const lo = Math.min(...C.map(c => c.base)), hi = Math.max(...C.map(c => c.base + (c.v.length - 1) * c.w));
  const B = Math.min(500, Math.round((hi - lo) / w) + 1), H = B * HM_ROWS;
  const cv = document.createElement("canvas"); cv.width = N; cv.height = H;
  const g = cv.getContext("2d"), img = g.createImageData(N, H), d = img.data;
  const band = new Float64Array(B + 2);                    // this candle's values per band, with an empty band each side
  let ci = -1, done = -1;
  for(let k = 0; k < N; k++){
    while(ci + 1 < C.length && (C[ci + 1]._bar == null || C[ci + 1]._bar <= times[k])) ci++;
    if(ci < 0) continue;                                   // before the first snapshot: no heat
    const c = C[ci], scale = c.rel ? 99 : hm._scale;
    if(times[k] - c.t > HM_GAP_S) continue;                // no saved GEX this late: the hatched ground, not old colour
    if(done !== ci){ for(let b = 0; b < B; b++) band[b + 1] = c.v[Math.round((hi - b * w - c.base) / c.w)] || 0; done = ci; }
    for(let r = 0; r < H; r++){
      const b = Math.floor(r / HM_ROWS) + 1, sub = r % HM_ROWS;
      const v = sub === 0 ? .75 * band[b] + .25 * band[b - 1] : sub === HM_ROWS - 1 ? .75 * band[b] + .25 * band[b + 1] : band[b];
      const a0 = Math.min(1, Math.abs(v) / scale);
      if(a0 < HM_FLOOR) continue;                          // noise floor: only bands with real gamma get colour
      const a = Math.pow((a0 - HM_FLOOR) / (1 - HM_FLOOR), 0.8) * maxA, rgb = v > 0 ? pos : neg, q = (r * N + k) * 4;
      d[q] = rgb[0]; d[q + 1] = rgb[1]; d[q + 2] = rgb[2]; d[q + 3] = Math.round(a * 255);
    }
  }
  g.putImageData(img, 0, 0);
  return {cv, lo: hi - (B - 1) * w, hi, w, N, H};            // lo as drawn (the band count is capped)
}
// bar time at or before t (columns snap to the candle they fall in)
function hmSnap(times, t){ let lo = 0, hi = times.length - 1; if(hi < 0 || t < times[0]) return null; while(lo < hi){ const m = (lo + hi + 1) >> 1; times[m] <= t ? lo = m : hi = m - 1; } return times[lo]; }
class HeatPrimitive {
  constructor(cfg){ this.cfg = cfg; this._view = {zOrder: () => "bottom", renderer: () => ({draw: target => this.draw(target)})}; }
  attached(p){ this.chart = p.chart; this.series = p.series; this.requestUpdate = p.requestUpdate; }
  detached(){ this.chart = null; }
  updateAllViews(){}
  paneViews(){ return [this._view]; }
  draw(target){
    const hm = this.cfg.data();
    if(!this.chart || !hm || !hm._cols || !hm._cols.length) return;
    const ts = this.chart.timeScale(), times = hm._times, fac = hm.factor, off = hm.offset;
    const pos = rgbOf(cssVar("--pos")), neg = rgbOf(cssVar("--neg")), maxA = hmOpacity / 100;
    target.useBitmapCoordinateSpace(sc => {
      const ctx = sc.context, hr = sc.horizontalPixelRatio, vr = sc.verticalPixelRatio, W = sc.bitmapSize.width;
      // a snapshot before the first candle has no bar: it sits at the left edge
      const xOf = bt => bt == null ? 0 : ts.timeToCoordinate(bt);
      // the clear space right of the last candle holds the latest profile (the heat image ends at the last bar)
      const lastX = times.length ? ts.timeToCoordinate(hm._end ?? times[times.length - 1]) : null, bar = ts.options().barSpacing || 6;
      const key = [hmOpacity, pos, neg].join(), heat = !this.cfg.heat || this.cfg.heat();   // cfg.heat(): false draws no heat image
      if(heat && hm._atlasKey !== key){ hm._atlas = hmAtlas(hm, pos, neg, maxA); hm._atlasKey = key; }
      const A = heat ? hm._atlas : null;
      if(A){
        // first and last bar centres (the library returns 0 for half-bar positions), widened by half a bar
        const x0 = ts.logicalToCoordinate(0), xn = ts.logicalToCoordinate(A.N - 1), half = A.N > 1 ? (xn - x0) / (A.N - 1) / 2 : bar / 2;
        const xa = x0 == null ? null : x0 - half, xb = xn == null ? null : xn + half;
        const ya = this.series.priceToCoordinate((A.hi + A.w / 2) * fac + off), yb = this.series.priceToCoordinate((A.lo - A.w / 2) * fac + off);
        if(xa != null && xb != null && ya != null && yb != null){
          ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high";
          ctx.drawImage(A.cv, 0, 0, A.N, A.H, xa * hr, ya * vr, (xb - xa) * hr, (yb - ya) * vr);
        }
        // the stretches with no saved GEX: a hatched ground that says so, never an old snapshot's colour
        if(x0 != null && xn != null){
          const Hb = sc.bitmapSize.height, pc = document.createElement("canvas"), st = Math.max(6, Math.round(8 * hr));
          pc.width = pc.height = st;
          const pg = pc.getContext("2d"); pg.strokeStyle = `rgba(${cssVar("--fg-rgb")},.16)`; pg.lineWidth = Math.max(1, hr);
          pg.beginPath(); pg.moveTo(0, st); pg.lineTo(st, 0); pg.stroke();
          ctx.save(); ctx.fillStyle = ctx.createPattern(pc, "repeat");
          ctx.font = `600 ${Math.round((parseFloat(cssVar("--fs-xs")) || 10.5) * vr)}px ${cssVar("--mono") || "monospace"}`;
          for(const [k0, k1] of hm._gaps){
            const ga = (x0 + (xn - x0) * k0 / Math.max(1, A.N - 1) - half) * hr, gb = (x0 + (xn - x0) * k1 / Math.max(1, A.N - 1) + half) * hr;
            ctx.fillRect(ga, 0, gb - ga, Hb);
            const txt = ["no saved GEX", "no GEX"].find(s => gb - ga > ctx.measureText(s).width + 16 * hr);
            if(txt){
              ctx.fillStyle = `rgba(${cssVar("--fg-rgb")},.6)`; ctx.fillText(txt, ga + 8 * hr, Hb - 10 * vr); ctx.fillStyle = ctx.createPattern(pc, "repeat"); }
          }
          // the runs held from the close: a label at their start, where the gap label goes
          ctx.fillStyle = `rgba(${cssVar("--fg-rgb")},.6)`;
          for(const [k0, k1, mv] of hm._held){
            const ga = (x0 + (xn - x0) * k0 / Math.max(1, A.N - 1) - half) * hr, gb = (x0 + (xn - x0) * k1 / Math.max(1, A.N - 1) + half) * hr;
            const fit = (mv ? ["options closed: the close's chain at the futures' price", "options closed", "closed"]
                            : ["held from the close: these options were not trading", "held from the close", "held"])
              .find(s => gb - ga > ctx.measureText(s).width + 16 * hr);
            if(fit) ctx.fillText(fit, ga + 8 * hr, Hb - 10 * vr);
          }
          ctx.restore();
        }
      }
      // session markers: a faint line at each 9:30 AM ET cash open, with the day on top
      const Hpx = sc.bitmapSize.height, fs = Math.round((parseFloat(cssVar("--fs-xs")) || 10.5) * vr);
      ctx.font = `600 ${fs}px ${cssVar("--mono") || "monospace"}`;
      ctx.fillStyle = ctx.strokeStyle = `rgba(${cssVar("--fg-rgb")},.28)`;
      ctx.lineWidth = Math.max(1, Math.round(vr)); ctx.setLineDash([3 * hr, 4 * hr]);
      // a day's label is drawn only where it clears the previous one and the GEX label on the right (phones, 2 days)
      const gx0 = lastX == null ? null : lastX + bar * 2;        // where the GEX label goes, when it is drawn (below)
      const gexX = gx0 != null && hm._profile && W / hr - gx0 - 6 >= 50 ? gx0 * hr : Infinity;
      let labEnd = -Infinity;
      for(const [t, lbl] of hm._opens || []){
        const x = ts.timeToCoordinate(t); if(x == null) continue;
        const X = Math.round(x * hr) + .5;
        ctx.beginPath(); ctx.moveTo(X, fs + 6 * vr); ctx.lineTo(X, Hpx); ctx.stroke();
        const txt = lbl + " open", x0 = X + 4 * hr, x1 = x0 + ctx.measureText(txt).width;
        if(x0 >= 0 && x0 >= labEnd + 8 * hr && x1 <= gexX - 8 * hr){ ctx.fillText(txt, x0, fs + 2 * vr); labEnd = x1; }
      }
      ctx.setLineDash([]);
      // the latest GEX profile and today's key levels, in the space right of the last candle
      const px0 = lastX == null ? null : lastX + bar * 2, pw = px0 == null ? 0 : W / hr - px0 - 6;
      if(hm._profile && pw >= 50){
        const P = hm._profile, mx = Math.max(1e-9, ...P.v.map(Math.abs)), len = pw * .5;
        ctx.globalAlpha = .9;
        P.v.forEach((v, j) => {
          if(!v) return;
          const p = (P.base + j * P.w) * fac + off, ya = this.series.priceToCoordinate(p + P.w * fac * .4), yb = this.series.priceToCoordinate(p - P.w * fac * .4);
          if(ya == null || yb == null) return;
          const rgb = v > 0 ? pos : neg;
          ctx.fillStyle = `rgba(${rgb[0]},${rgb[1]},${rgb[2]},.75)`;
          ctx.fillRect(Math.round(px0 * hr), Math.round(ya * vr), Math.max(1, Math.round(Math.abs(v) / mx * len * hr)), Math.max(1, Math.round((yb - ya) * vr)));
        });
        ctx.globalAlpha = 1;
        ctx.fillStyle = `rgba(${cssVar("--fg-rgb")},.45)`;
        const pt = new Date(P.t * 1000);       // the profile's own time: after a source outage it is not "now"
        ctx.fillText(`GEX ${pt.toLocaleDateString("en-US", {...ET, weekday: "short"})} ${hmFmt.hm12.format(pt)}`, Math.round(px0 * hr), fs + 2 * vr);
        if(this.cfg.showLv()) for(const m of hm._marks || []){
          const y = this.series.priceToCoordinate(m.p); if(y == null) continue;
          const Y = Math.round(y * vr) + .5;
          ctx.strokeStyle = m.col; ctx.fillStyle = m.col; ctx.lineWidth = Math.max(1, Math.round(1.5 * vr));
          ctx.beginPath(); ctx.moveTo(Math.round(px0 * hr), Y); ctx.lineTo(Math.round((px0 + pw * .54) * hr), Y); ctx.stroke();
          ctx.fillText(m.label, Math.round((px0 + pw * .56) * hr), Y + fs * .35);
        }
      }
      // walls: one solid line per stretch where the wall held for at least 12 bars (an hour on 5m); shorter
      // stays and zero gamma (an estimate that moves every snapshot) only show as axis labels
      if(!this.cfg.showLv() || !hm._lv) return;
      const MIN_BARS = 12;
      ctx.lineWidth = Math.max(1, Math.round(vr)); ctx.globalAlpha = .75;
      for(const [k, col] of [["cw", cssVar("--pos")], ["pw", cssVar("--neg")]]){
        ctx.strokeStyle = col;
        // a run is one strike (its index value); its pieces sit at each column's own futures price (a tick apart at most)
        let run = null;
        const flush = () => {
          if(run && run.n >= MIN_BARS){
            ctx.beginPath(); let on = false;
            for(const [a, b, v] of run.seg){
              const y = this.series.priceToCoordinate(v);
              if(y == null) continue;
              const Y = Math.round(y * vr) + .5;
              if(on) ctx.lineTo(Math.round(a * hr), Y); else { ctx.moveTo(Math.round(a * hr), Y); on = true; }
              ctx.lineTo(Math.round(b * hr), Y);
            }
            if(on) ctx.stroke();
          }
          run = null; };
        hm._lv[k].forEach(([x0t, x1t, v, key], i, all) => {
          const x0 = xOf(x0t), x1 = i === all.length - 1 ? W / hr : xOf(x1t);
          if(v == null || x0 == null){ flush(); return; }
          if(run && run.key === key){ run.seg.push([x0, x1 ?? x0, v]); run.n++; } else { flush(); run = {key, seg: [[x0, x1 ?? x0, v]], n: 1}; }
        });
        flush();
      }
      ctx.globalAlpha = 1;
    });
  }
}
window.__chartMark = chartSetMark; chartSetMark();     // set once lcVar exists (the theme is set earlier in this file)
function hmColors(){
  const g = chartSet.grid, gl = a => ({visible: true, color: `rgba(${cssVar("--fg-rgb")},${a})`});
  return {layout: {background: {type: "solid", color: chBg()}, textColor: lcVar("--ink3"), fontFamily: cssVar("--mono"), fontSize: parseFloat(cssVar("--fs-xs")) || 10.5},
    grid: {vertLines: g === "lines" ? gl(.05) : {visible: false}, horzLines: g === "off" ? {visible: false} : gl(g === "lines" ? .06 : .035)},
    rightPriceScale: {borderColor: `rgba(${cssVar("--fg-rgb")},.1)`}, timeScale: {borderColor: `rgba(${cssVar("--fg-rgb")},.1)`, timeVisible: true, secondsVisible: false},
    crosshair: {mode: 0, vertLine: {color: `rgba(${cssVar("--fg-rgb")},.3)`}, horzLine: {color: `rgba(${cssVar("--fg-rgb")},.3)`}}};
}
// the derived fields of the heatmap data (bar times, smoothed columns, gaps, sessions, today's marks): computed once,
// read by every chart that draws it
function hmPrep(hm){
  hm._times = hm.candles.map(c => c[0]);
  const vals = hm.columns.filter(c => !c.rel).flatMap(c => c.v.map(Math.abs)).filter(v => v > 0).sort((a, b) => a - b);
  hm._scale = vals.length ? vals[Math.floor(vals.length * 0.97)] || 1 : 1;
  const tf = hm.tf || hmTf;                               // the data's own timeframe (the Cockpit draws 1m)
  hm._cols = hmSmooth(hmPerBar(hm.columns, hm._times), tf === "1m" ? 3 : tf === "5m" ? 2 : 1);
  hm._gaps = hmGaps(hm._times, hm._cols);
  hm._held = hmHeld(hm._times, hm._cols);
  hm._atlasKey = null;                                     // the heat image is rebuilt from these columns on the next draw
  const ses = hmSessions(hm._times);
  hm._opens = ses.opens; hm._starts = ses.starts;
  hm._profile = [...hm.columns].reverse().find(c => !c.rel) || null;
  // today's key levels from the latest calculation: the first expiry's C / P / Ab (index + ETF, as the indicator ranks them) and its flip
  const wk = data && data.workers.find(x => x.market === market && x.result), nr = wk && ((wk.result.summary.extras || {}).nearest || {});
  const rk = nr && (nr.ranked || nr.ranked_etf);
  const fut = p => Math.round((p * hm.factor + hm.offset) * 4) / 4;
  hm._marks = !rk ? [] : [
    ...(rk.call || []).slice(0, 2).map((x, i) => ({p: fut(x.price), label: "C" + (i + 1), col: cssVar("--pos")})),
    ...(rk.put || []).slice(0, 2).map((x, i) => ({p: fut(x.price), label: "P" + (i + 1), col: cssVar("--neg")})),
    ...(rk.abs || []).slice(0, 1).map(x => ({p: fut(x.price), label: "Ab1", col: cssVar("--ag")})),
    ...(nr.zero_gamma && nr.zero_gamma.price != null ? [{p: fut(nr.zero_gamma.price), label: "0D flip", col: cssVar("--zg")}] : [])];
  // merge marks at the same price into one label (C1 · Ab1)
  hm._marks = hm._marks.reduce((a, m) => { const o = a.find(x => Math.abs(x.p - m.p) < 0.5); if(o) o.label += " · " + m.label; else a.push({...m}); return a; }, []);
}
// one heatmap chart in a box: the Heatmap tab and the Cockpit each own one, drawing the same data with their own settings
// cfg: data() the heatmap data it draws, span() "today" | "2d" | "all", showLv(), showVw(), optional heat() (false: no heat image), redraw() (the owner's full
// redraw after a real resize), optional lens(price, col): more lines for the hover readout, and optional est(hm): the
// estimated candles after the last real one, drawn faded; grow() keeps them up to date between two draws; optional key():
// the data it is meant to show (default: the Heatmap tab's). A double click goes back to the chart's own view
// where the reader's own zoom stands on the new bars: a view that reached the last bar follows it, any other keeps its times.
// r {from, to} in bars; was, now: the times of the bars drawn before and now. null: it can't be placed
function hmKeep(r, was, now){
  if(!r || !was.length || !now.length) return null;
  const last = was.length - 1, i = Math.min(last, Math.max(0, Math.round(r.from))), j = now.findIndex(t => t >= was[i]);
  const by = r.to >= last ? now.length - 1 - last : j < 0 ? null : j - i;
  return by == null ? null : {from: r.from + by, to: r.to + by};
}
function heatChart(el, tip, msg, cfg){
  let hmChart = null, hmCandles = null, hmLines = {}, hmPrim = null, hmMarket = null, hmVw = null, hmWait = null;
  let hmDrawn = null, hmDrawnT = [], hmUser = false;      // the data on the chart, its bars' times, and whether the reader zoomed or moved it
  const hmMine = () => { const t0 = hmChart.timeScale().getVisibleLogicalRange();
    addEventListener("pointerup", () => setTimeout(() => { const t1 = hmChart.timeScale().getVisibleLogicalRange();
      if(t0 && t1 && (Math.abs(t1.from - t0.from) > .5 || Math.abs(t1.to - t0.to) > .5) || !hmCandles.priceScale().options().autoScale) hmUser = true; }, 0), {once: true}); };
  let hmReset = true;          // next draw starts at the latest candles with auto-scaled prices (open, market or timeframe change)
  // the plot's real width (the chart minus its price axis); the old 300 px floor overstated a phone's plot, and the
  // profile then took nearly half of it (final audit 2026-11-21: "2 days" squeezed on a 375 px phone)
  const hmPlotW = () => (hmChart && hmChart.timeScale().width()) || Math.max(100, el.clientWidth - 80);
  const hmGexW = () => { const p = hmPlotW(); return Math.min(190, Math.round(p * (p < 400 ? 0.28 : 0.38))); };
  const fade = c => `rgba(${rgbOf(c)},.5)`;
  const estBar = c => { const col = fade(c[4] >= c[1] ? chUp() : chDn()); return {time: c[0], open: c[1], high: c[2], low: c[3], close: c[4], color: col, wickColor: col}; };
  function grow(){
    const hm = cfg.data(); if(!hmCandles || !cfg.est || !hm || hm._end == null || hm._key !== hmDrawn) return;
    const from = hm._end;
    for(const c of cfg.est(hm)) if(c[0] >= from && c[0] > (hm._times[hm._times.length - 1] ?? 0)){ hmCandles.update(estBar(c)); hm._end = c[0]; if(c[0] > hmDrawnT[hmDrawnT.length - 1]) hmDrawnT.push(c[0]); }
    if(hm._end !== from) hmPrim.requestUpdate && hmPrim.requestUpdate();
  }
  function draw(){
  const LC = window.LightweightCharts, hm = cfg.data();
    el.classList.remove("hm-wait");
    const fresh = !hmChart;
    if(fresh){
      hmChart = LC.createChart(el, Object.assign({autoSize: true, handleScale: {axisPressedMouseMove: true}}, hmColors()));
      hmChart.applyOptions(hmTimeOpts());
      // two days of 1-minute bars (~2,700) must fit the width: below the library's default minimum bar spacing
      // (0.5 px) it ignores the requested range and falls back to its default zoom
      hmChart.applyOptions({timeScale: {minBarSpacing: 0.05}});
      // a real width change (window resize, phone rotation) re-frames the chosen span; the library alone keeps the old
      // bar spacing, so a wider window showed empty days on the left (sweep 2026-11-21)
      let hmW = el.clientWidth, hmRT = 0;
      new ResizeObserver(() => { const w = el.clientWidth;
        if(w >= 100 && Math.abs(w - hmW) > 40){ hmW = w; clearTimeout(hmRT); hmRT = setTimeout(() => { hmReset = true; cfg.redraw(); }, 200); } }).observe(el);
      hmCandles = hmChart.addCandlestickSeries({upColor: lcVar("--good"), downColor: lcVar("--bad"), borderVisible: false, wickUpColor: lcVar("--good"), wickDownColor: lcVar("--bad"),
        priceLineVisible: true, priceLineStyle: LC.LineStyle.Dotted, priceLineWidth: 1});
      hmPrim = new HeatPrimitive(cfg); hmCandles.attachPrimitive(hmPrim);
      hmVw = hmChart.addLineSeries({lineWidth: 2, priceLineVisible: false, lastValueVisible: true, title: "VWAP", crosshairMarkerVisible: false});
      hmChart.subscribeCrosshairMove(hmHover);
      let roTimer = null;
      hmChart.timeScale().subscribeVisibleLogicalRangeChange(() => { clearTimeout(roTimer); roTimer = setTimeout(() => {
        const want = Math.max(16, Math.ceil(hmGexW() / (hmChart.timeScale().options().barSpacing || 6)));
        // only when the last candle is in view with too little room beside it: else a zoom into the morning jumped to now
        const room = hmChart.timeScale().scrollPosition();
        if(room >= 0 && want - room > 2) hmChart.timeScale().applyOptions({rightOffset: want}); }, 150); });
      el.addEventListener("wheel", () => { hmUser = true; }, {passive: true, capture: true});
      el.addEventListener("pointerdown", hmMine, true);
      el.addEventListener("dblclick", () => { hmReset = true; cfg.redraw(); });
      el.appendChild(tip); el.appendChild(msg);   // keep them above the chart's canvases
    } else { hmChart.applyOptions(hmColors()); hmChart.applyOptions(hmTimeOpts()); }
    hmCandles.applyOptions({upColor: chUp(), downColor: chDn(), wickUpColor: chUp(), wickDownColor: chDn()});
    // keep the reader's zoom only for a redraw of the same data's market and timeframe (a range picked while
    // another timeframe loads applies when that data arrives). Until 24 Dec 2026 the Cockpit's was lost at every redraw
    const est = cfg.est ? cfg.est(hm) : [], times = [...hm._times, ...est.map(c => c[0])], same = !hmReset && hmMarket === hm._key;
    if(!same) hmUser = false;
    const keep = same && hmUser ? hmKeep(hmChart.timeScale().getVisibleLogicalRange(), hmDrawnT, times) : null;
    // room right of the last candle for the latest profile: about 190 px (less on a phone), whatever the zoom
    if(!keep) hmChart.timeScale().applyOptions({rightOffset: Math.max(16, Math.ceil(hmGexW() / (hmChart.timeScale().options().barSpacing || 6)))});
    hmCandles.setData([...hm.candles.map(c => ({time: c[0], open: c[1], high: c[2], low: c[3], close: c[4]})), ...est.map(estBar)]);
    hm._end = times[times.length - 1]; hmDrawn = hm._key; hmDrawnT = times;
    hmVw.applyOptions({color: chVw(), visible: cfg.showVw()});
    hmVw.setData(hmVwap(hm.candles, hm._starts || [0]));
    // level paths (steadied) as [from bar, to bar, price] per snapshot; today's values as axis labels only
    hm._lv = {};
    const C = hm._cols;
    for(const k of ["cw", "pw"]) hm._lv[k] = hmLevelRuns(C, k, hm.factor, hm.offset);
    (hmLines.tags || []).forEach(l => hmCandles.removePriceLine(l));
    const lastCol = hm.columns[hm.columns.length - 1];
    hmLines.tags = !cfg.showLv() || !lastCol ? [] : [["zg", "ZG", cssVar("--zg")], ["cw", "CW", cssVar("--pos")], ["pw", "PW", cssVar("--neg")]]
      .filter(([k]) => lastCol[k] != null)
      .map(([k, title, color]) => hmCandles.createPriceLine({price: colFut(lastCol, k, hm.factor, hm.offset), color, title, lineVisible: false, axisLabelVisible: true}));
    if(keep) hmChart.timeScale().setVisibleLogicalRange(keep);
    else if(el.clientWidth < 100){                 // not laid out yet (a hidden tab): set the view once it has a size
      hmReset = true;
      // one waiting observer, however many redraws come while it is hidden (each used to add one, and showing the page
      // then ran one redraw per refresh missed: verify-all 3.2, 13 Dec 2026)
      if(!hmWait){ hmWait = new ResizeObserver(() => { if(el.clientWidth >= 100){ hmWait.disconnect(); hmWait = null; cfg.redraw(); } }); hmWait.observe(el); }
    } else {
      hmCandles.priceScale().applyOptions({autoScale: true}); hmReset = false;
      const n = hm.candles.length + est.length, st = hm._starts || [0];
      // a session under 3 hours old (just after the 18:00 reopen) is too short to count as one of the days shown
      const young = st.length > 1 && n && hm._end - hm._times[st[st.length - 1]] < 3 * 3600 ? 1 : 0;
      const from = Math.max(0, (cfg.span() === "all" ? 0 : st[Math.max(0, st.length - (cfg.span() === "2d" ? 2 : 1) - young)] || 0) - 2);
      // pick the right offset so the profile space is hmGexW() once the candles fill the rest of the width
      const plot = hmPlotW(), bars = Math.max(1, n - from), gw = hmGexW();
      const ro2 = Math.max(16, Math.round(gw * bars / Math.max(100, plot - gw)));
      hmChart.timeScale().applyOptions({rightOffset: ro2});
      hmChart.timeScale().setVisibleLogicalRange({from, to: n + ro2});
      // autoSize measures the box a frame later and then keeps its default zoom: set the span again once it has
      requestAnimationFrame(() => requestAnimationFrame(() => { if(!hmUser) hmChart.timeScale().setVisibleLogicalRange({from, to: n + ro2}); }));
    }
    if(hm._key === (cfg.key ? cfg.key() : market + hmTf)) hmMarket = hm._key;
  }
  function hmHover(p){
    const hm = cfg.data(), until = cfg.until && cfg.until();
    // a replay: nothing after its time, not even the hover (a bar counts once it has closed by then)
    if(!p || !p.time || !p.point || !hm || (until != null && p.time + 60 > until)){ tip.classList.remove("on"); return; }
    const price = hmCandles.coordinateToPrice(p.point.y);
    let col = null; for(const c of hm.columns){ if(hmSnap(hm._times, c.t) <= p.time) col = c; else break; }
    if(price == null || !col){ tip.classList.remove("on"); return; }
    if(p.time - col.t > HM_GAP_S){
      tip.innerHTML = `<b>${num(price, 2)}</b> · no GEX saved for this time<br><span class="c-ink3">the newest saved snapshot is ${esc(new Date(col.t * 1000).toLocaleString("en-US", {...ET, weekday: "short", hour: "numeric", minute: "2-digit"}))} ET</span>`;
      tipAt(tip, Math.min(p.point.x + 16, el.clientWidth - 260), Math.max(8, p.point.y - 60)); return; }
    const j = Math.round(((price - hm.offset) / hm.factor - col.base) / col.w), v = col.v[j];
    const when = new Date(col.t * 1000).toLocaleString("en-US", {...ET, weekday: "short", hour: "numeric", minute: "2-digit"});
    const from = col.src ? ` · ${esc(col.src)}` : "";        // the local heatmap names each column's source
    const held = !col.held ? "" : col.moved
      ? `<br><span class="c-ink3">options not trading: the close's open interest and vols, priced at the futures' price</span>`
      : `<br><span class="c-ink3">held from the last close: these options were not trading, so the levels stood still until they reopened</span>`;
    const est = p.time > hm._times[hm._times.length - 1] ? `<br><span class="c-ink3">an estimated candle: the free ones have not come this far yet</span>` : "";
    tip.innerHTML = `<b>${num(price, 2)}</b> · snapshot ${esc(when)} ET${from}${held}${est}<br>${v == null ? "outside the saved range" : col.rel ? `relative gamma ${signed(v, 0)} (older snapshot)` : `net GEX <b class="${v >= 0 ? "c-pos" : "c-neg"}">${money(v * 1e6)}</b> per 1%`}`
      + `<br><span class="c-ink3">ZG ${num(colFut(col, "zg", hm.factor, hm.offset), 0)} · CW ${num(colFut(col, "cw", hm.factor, hm.offset), 0)} · PW ${num(colFut(col, "pw", hm.factor, hm.offset), 0)}</span>`
      + (cfg.lens ? cfg.lens(price, col) : "");
    tipAt(tip, Math.min(p.point.x + 16, el.clientWidth - 260), Math.max(8, p.point.y - 60));
  }
  return {draw, grow, mine: () => { hmUser = true; }, update: () => hmPrim && hmPrim.requestUpdate && hmPrim.requestUpdate(), reset: () => { hmReset = true; },
    // another market's (or timeframe's) data is on its way: its chart must not stand beside the new one's numbers
    hold: () => { hmReset = true; hmMarket = null; el.classList.add("hm-wait"); if(msg.hidden){ msg.innerHTML = `<span class="skeleton sk-line">Loading the chart</span>`; msg.hidden = false; } },
    get key(){ return hmMarket; }, get chart(){ return hmChart; }, get series(){ return hmCandles; }, get vwSeries(){ return hmVw; },
    vwap: on => { if(hmVw) hmVw.applyOptions({visible: on}); }};
}
const HMC = heatChart($("hmChart"), $("hmTip"), $("hmMsg"), {data: () => hm, span: () => hmSpan, showLv: () => hmShowLv, showVw: () => hmShowVw, redraw: () => renderHeatmap()});
function renderHeatmap(){
  $("hmSpan").innerHTML = [["today", "Today"], ["2d", "2 days"], ["all", "All"]].map(([k, t]) => `<button role="tab" aria-selected="${hmSpan === k}" data-k="${k}">${t}</button>`).join("");
  [...$("hmSpan").children].forEach(b => b.onclick = () => { hmSpan = b.dataset.k; store.set("gex.hmspan2", hmSpan); HMC.reset(); renderHeatmap(); });
  $("hmTf").innerHTML = [["1m", "1m"], ["5m", "5m"], ["15m", "15m"]].map(([k, t]) => `<button role="tab" aria-selected="${hmTf === k}" data-k="${k}">${t}</button>`).join("");
  [...$("hmTf").children].forEach(b => b.onclick = () => { hmTf = b.dataset.k; store.set("gex.hmtf", hmTf); HMC.reset(); loadHeatmap(); });
  $("hmOpacity").value = hmOpacity; $("hmLevels").checked = hmShowLv; $("hmVwap").checked = hmShowVw;
  if(!hm || hm._key !== market + hmTf || !window.LightweightCharts) return;       // not the data asked for: it is loading
  if(!hm.candles.length && !hm.columns.length){ $("hmMsg").textContent = "No candles or GEX history yet. They appear after the next refresh."; $("hmMsg").hidden = false; return; }
  $("hmMsg").hidden = true;
  hmPrep(hm);
  HMC.draw();
  const rel = hm.columns.filter(c => c.rel).length;
  $("hmSub").textContent = `${market} futures · ${hmAsOf(hm, hmTf)}`;
  $("hmNote").textContent = rel ? `${rel} older snapshot${rel === 1 ? "" : "s"} shown at relative strength` : "";
  $("hmScale").innerHTML = `<i class="hm-ramp"></i>brightest ≈ ±${money(hm._scale * 1e6).replace(/^[+-]/, "")} of gamma per 1% move`;
  HMC.update();
}
// both charts take the theme's colours: the Cockpit's was left in the old theme until its next refresh, and its opaque
// replay curtain (the new theme's background) then stood out as a block
window.__hmTheme = () => { if(HMC.chart) renderHeatmap(); if(CKC.chart && $("cockpitView") && !$("cockpitView").hidden) renderCockpit(); };
window.__hmOpen = () => { HMC.reset(); if(data) loadHeatmap(); };
$("hmOpacity").addEventListener("input", e => { hmOpacity = Number(e.target.value); store.set("gex.hmop", String(hmOpacity)); HMC.update(); });
$("hmVwap").addEventListener("change", e => { hmShowVw = e.target.checked; store.set("gex.hmvw", hmShowVw ? "1" : "0"); HMC.vwap(hmShowVw); });
$("hmLevels").addEventListener("change", e => { hmShowLv = e.target.checked; store.set("gex.hmlv", hmShowLv ? "1" : "0"); renderHeatmap(); });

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
    if(got) document.querySelectorAll("#screenerView .skeleton").forEach(e => { e.className = "expl"; e.textContent = "Unavailable: Yahoo gave no stock prices. Retrying by itself."; });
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
  const k = market === "ES" ? "es" : "nq", T = (scr.totals || {})[market] || {}, F = T.futures;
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
      <div class="drv-chg">${F ? (F.change == null ? `<span class="dim">${esc(F.note || "change unavailable")}</span>` : sg(F.change, 2) + ` pts · ${signed(F.pct, 2)}%`) : ""}</div></div>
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
  $("drvEarn").innerHTML = soon.length ? soon.map(r => `<span class="drv-e${earnSoon(r.earnings) ? " hot" : ""}"${r.earn_move ? ` title="Options price ±${num(r.earn_move.pct, 1)}% through the ${esc(r.earn_move.expiry.slice(5))} expiry (at-the-money straddle)"` : ""}><b>${esc(r.symbol)}</b>${esc(earnTxt(r.earnings))}${r.earn_move ? `<i>±${num(r.earn_move.pct, 1)}% · ±${num(Math.abs(r["earn_pts_" + k] || 0), 0)} ${esc(market)} pts</i>` : ""}</span>`).join("")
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
  $("scFoot").textContent = scRange === "intraday" ? "5-minute candles in ET, Yahoo Finance (delayed). Gray candles: pre-market and after-hours. Dashed line: yesterday's close."
    : "Daily candles for the last 3 months, Yahoo Finance.";
}
function closeStockChart(){ dlgShow("scChart", false); }
$("scClose").onclick = closeStockChart;
$("scChart").onclick = e => { if(e.target === $("scChart")) closeStockChart(); };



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
// row with the ratio frozen at its open, as the Cockpit and Quant: 24 Dec 2026 its put wall read 7,463 here, 7,464 there), so
// they line up with a back-adjusted continuous chart (NQ1! / ES1!) the same way the indicator's past levels do
// Each session is the Alpha Ledger's own row (one plan per session, whichever option chain made it), so the two pages
// never disagree
const LH_TAG = {tradier: "Tradier", occ: "estimate"};
const lhRows = (rec, mk) => { const all = ((rec && rec.sessions) || []).filter(s => s.market === mk).sort((a, b) => b.session.localeCompare(a.session)), rows = all.filter(s => s.plan); return {rows, gaps: all.filter(s => !s.plan && s.status !== "pending" && (!rows.length || s.session >= rows[rows.length - 1].session))}; };
let lhAt = 0;
function loadLevelHistory(){
  if(trk && trk.sessions && Date.now() - lhAt < 10 * 60e3) return renderLevelHistory();
  lhAt = Date.now();
  fetchFresh(API.track).then(okJson).then(d => { trk = d; renderLevelHistory(); if(page === "track") renderTrack(); if(page === "bias" || page === "briefings") render(); })
    .catch(() => { lhAt = 0; if(!trk || !trk.sessions) $("lhTable").innerHTML = `<div class="expl">Level history unavailable: the saved sessions did not load. It tries again with the next data refresh.</div>`; });
}
function renderLevelHistory(){
  if(page !== "levels") return;
  const w = curW(), r = w && w.result, mp = r && r.mapped && r.mapped.mapping;
  if(!trk || !trk.sessions){ $("lhTable").innerHTML = `<div class="expl"><span class="skeleton sk-line">Loading the saved sessions</span></div>`; return; }
  const fut = (p, s) => { const m = (s && openMap(r, s.session)) || mp || {}; return p == null ? null : Math.round((p * (m.factor || 1) + (m.offset || 0)) * 4) / 4; };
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
// ---------- the level map: where price sits among today's levels, on one price scale (the price ± 3.3 expected moves).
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
function renderLevelMap(w, L, X, ref){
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
  pins.push({k: market, v: ref, px: true, yy: y(ref)});
  pins.sort((u, v) => u.yy - v.yy);
  pins.forEach((l, i) => { l.ly = i ? Math.max(l.yy, pins[i - 1].ly + 28) : l.yy; });   // labels never overlap
  const shift = Math.max(0, pins.at(-1).ly - (bot - 4)); pins.forEach(l => { l.ly -= shift; });
  for(const l of pins){
    if(l.px){ g += `<line x1="${xr}" x2="${xe}" y1="${l.yy}" y2="${l.yy}" class="m-px"/><circle cx="${xm}" cy="${l.yy}" r="6" class="m-bead"/><path d="M${xr - 10} ${l.ly} L${xr} ${l.yy}" class="m-lead px"/>
      <rect x="0" y="${l.ly - 11}" width="${xr - 10}" height="22" rx="5" class="m-pill"/><text x="8" y="${l.ly + 4}" class="m-pillt">${W < 420 ? "" : esc(market) + (w.result.mapped ? " eq. " : " ")}${num(ref)}</text>`; continue; }
    g += `<line x1="${xr}" x2="${xe}" y1="${l.yy}" y2="${l.yy}" class="m-lv ${l.c}${l.off ? " off" : ""}${l.k.startsWith("ZG") || l.k.startsWith("Flip") ? " dash" : ""}"/>
      <path d="M${xr - 10} ${l.ly} L${xr} ${l.yy}" class="m-lead ${l.c}"/>
      <text x="0" y="${l.ly + 4}" class="m-k ${l.c}">${l.off}${esc(l.k)} <tspan class="m-v">${num(l.v)}</tspan></text>`;
  }
  for(const t of ticks) g += `<text x="${xe - 4}" y="${y(t) - 3}" text-anchor="end" class="m-t">${num(t, 0)}</text>`;
  if(yz != null){ g += `<text x="${xr + 6}" y="${top + 12}" class="m-z pos">POSITIVE GAMMA</text><text x="${xr + 6}" y="${bot - 5}" class="m-z neg">NEGATIVE GAMMA</text>`; }
  // the same picture in words, for screen readers
  const here = fieldAt(curve, ref), deep = bins.filter(b => b[0] >= lo && b[0] <= hi).sort((u, v) => Math.abs(v[2]) - Math.abs(u[2]))[0];
  const words = `${market} ${num(ref)}. ${here == null ? "Total modeled gamma at the price: unavailable." : `Total modeled gamma at the price: ${money(here)} per 1% move.`} `
    + `${zg == null ? "The model found no zero-gamma crossing in its range." : `It crosses zero at ${num(zg)}.`} `
    + `${deep ? `Deepest strike tone: ${num(deep[0], 0)}, ${deep[1] < 0 ? "negative" : "positive"}.` : ""} `
    + lines.map(l => `${l.k} ${num(l.v)}.`).join(" ");
  g += `<line x1="${xr}" x2="${xe}" y1="0" y2="0" class="m-probe-ln" visibility="hidden"/>`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(market)} price ${num(ref)} in the gamma field among today's levels">${g}</svg>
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
  $("lvMapSub").textContent = `${w.result.mapped ? market + " equiv. of " + w.source : w.source + " prices"} · ±${MAP_SPAN}σ around the price`;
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
setDensity(EMBED ? "work" : store.get("gex.density", "work"), false);
const LV_LEAD = {"before the open": ["lvHead", "planRow"], "after the close": ["lvHead", "lvHist"], "no cash session today": ["lvHead", "lvHist"]};
const LV_PHASE = {"before the open": ["Before the open", "the plan leads"], "cash session": ["Cash session"],
  "after the close": ["After the close", "how the levels held leads"], "no cash session today": ["No cash session today", "how the levels held leads"]};
let lvPhase = null;                      // the phase the cards were put in order for, once, at load
// what leads is said only while it does: a page opened before the bell kept "Before the open: the plan leads" all day (24 Dec 2026)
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
const cal0 = (() => { try { return JSON.parse(store.get("gex.cal", "null")); } catch(e){ return null; } })();
orderLevels(cal0 ? sessionPhase(new Date(), cal0).phase : null);        // a first visit: the usual order and no label
document.querySelectorAll("#tabs button").forEach(b => b.setAttribute("aria-selected", String(b.dataset.m === market)));   // the saved market, before data
// heights reserved and the order set: show the area. A first visit has no saved heights for the banner and the
// headline, so it waits for the first data draw (render) instead; the head script shows it after 1.5 s regardless
if(Object.keys(cardH).length) document.documentElement.classList.remove("booting");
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
// each level's own hit rate (Phase 5, owner 19 Dec): its first touches after 9:30 that held (a reject), from the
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
  const txt = !n ? "no touch yet" : `held ${o.reject} of ${n}` + (n >= HIT_MIN ? ` (${Math.round(100 * o.reject / n)}%)` : "");
  return {txt, tip: `${name}: ${n ? `${o.reject} of its ${n} first touch${n === 1 ? "" : "es"} after 9:30 AM ET held` : "not touched yet"}, ${sn} session${sn === 1 ? "" : "s"} of the ${((planHit.series || {}).name || "track record")}${thru}${n && n < HIT_MIN ? `; the share shows from ${HIT_MIN} touches` : ""}. A count, not a forecast.`};
}
// a ranked C / P level with next to nothing behind it: under 5% of the first expiry's strongest one. By early afternoon the
// other side of a one-sided 0DTE book can be that thin: 23 Dec 2026, 1:47 PM ET, NQ's P1 held 0.5% of C1's gamma and
// jumped 354 points between passes, drawn like any level. {name: "0.5% of C1"}; a label only, no level changes
const THIN = 0.05;
function thinLevels(M){
  const n = ((M || {}).extras || {}).nearest || {}, rk = n.ranked || n.ranked_etf || {}, out = {};
  const v = x => Math.abs(x && x.value || 0), c = v((rk.call || [])[0]), p = v((rk.put || [])[0]), top = Math.max(c, p);
  if(top > 0) for(const [k, code] of [["call", "C"], ["put", "P"]]) (rk[k] || []).forEach((x, i) => {
    if(typeof x.value === "number" && v(x) < THIN * top) out[code + (i + 1)] = `${v(x) < 0.001 * top ? "<0.1" : num(100 * v(x) / top, 1)}% of ${c >= p ? "C1" : "P1"}`;
  });
  return out;
}
const thinTip = (nm, x) => `${nm} holds ${x}'s modeled gamma: too little to lean on, and it can jump to another strike at any reading.`;
function nearLevels(w, ref){
  const M = (w.result.mapped || w.result.summary), n = ((M.extras || {}).nearest || {}), rk = n.ranked || {};
  const pr = x => x == null ? null : typeof x === "number" ? x : x.price;
  const all = [["ZG", pr(M.zero_gamma)], ["CW", pr(M.call_wall)], ["PW", pr(M.put_wall)]];
  [["call", "C"], ["put", "P"], ["abs", "Ab"]].forEach(([k, c]) => (rk[k] || []).forEach((x, i) => all.push([c + (i + 1), pr(x)])));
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
  return `<div class="plan-near"><span class="eyebrow">Levels near price${n.label ? " · " + esc(n.label) : ""}</span>${up.map(row).join("")}<div class="here"><b>Price</b><span class="m">${num(ref, 2)}</span><span></span></div>${dn.map(row).join("")}</div>`;
}
function renderPlan(w){
  const S = w && w.result && w.result.session;
  if(!S || !S.levels){ const why = !w || !w.result ? (w && w.health && w.health.last_error ? "the options source failed: see Data health" : "the first calculation has not finished")
      : w.result.summary && w.result.summary.status === "UNAVAILABLE" ? "the last calculation was unavailable: see Data health" : "this reading has no first-expiry levels";
    $("planCard").innerHTML = `<div class="eyebrow">Today's plan</div><div class="expl">No plan: no pre-open reading (${esc(why)}).</div>`; $("chgFeed").innerHTML = ""; return; }
  const lv = S.levels, s = w.result.summary, X = (w.result.mapped || s).extras || {}, em = X.expected_move || {};
  const ref = (w.result.mapped || {}).futures_equiv_of_ref ?? s.ref_price, k = market === "ES" ? "es" : "nq";
  const p = x => x == null ? "-" : num(x, 0), d = (em.daily_points_fut ?? em.daily_points), a = em.anchor_fut ?? em.anchor;
  const now = new Date(), phase = sessionPhase(now, data && data.calendar).phase;
  // where price sits, and what each side of it means
  const C1 = lv.C1, P1 = lv.P1, F = lv.flip ?? lv.ZG;
  // levels are numbered by strength, not price: only name a "next" level that lies beyond C1 / P1
  const C2 = lv.C2 != null && lv.C2 > C1 ? lv.C2 : null, P2 = lv.P2 != null && lv.P2 < P1 ? lv.P2 : null;
  const here = planHere(ref, C1, P1, F);
  const [hiE, loE] = planEdges(C1, P1, F);
  // the outer zones start at their edge (C1 or the flip): a "next" level must lie beyond that edge, not just beyond C1 / P1
  const C2o = C2 != null && C2 > hiE ? C2 : null, P2o = P2 != null && P2 < loE ? P2 : null;
  // the zones use the first expiry's flip; the Regime row counts every expiry, so the zones name their own scope
  const fl = lv.flip != null ? "the flip" : "zero gamma", g0 = lv.flip != null ? (/^next/.test((X.nearest || {}).label || "") ? "first-expiry " : "0DTE ") : "";
  const [hi, lo] = planEdges(C1, P1, F), top = hi === C1 ? `C1 ${p(C1)}` : `${fl} ${p(F)}`, bot = lo === P1 ? `P1 ${p(P1)}` : `${fl} ${p(F)}`;
  const rows = [
    C1 != null && [`Above ${top}`, `${F != null ? `positive ${g0}gamma, ` : ""}past C1` + (C2o != null ? `; next call level ${p(C2o)}` : ""), here === "above"],
    C1 != null && F != null && C1 > F && [`Between ${fl} ${p(F)} and C1 ${p(C1)}`, `positive ${g0}gamma: modeled hedging leans against moves`, here === "upper"],
    P1 != null && F != null && P1 < F && [`Between P1 ${p(P1)} and ${fl} ${p(F)}`, `negative ${g0}gamma: modeled hedging follows moves` + (P2 != null ? `; next below P1 ${p(P2)}` : ""), here === "lower"],
    P1 != null && [`Below ${bot}`, `${F != null ? `negative ${g0}gamma, ` : ""}past P1` + (P2o != null ? `; next put level ${p(P2o)}` : ""), here === "below"],
  ].filter(Boolean);
  const old = oldDay(s.asof), rs = sessionOf(Date.parse(s.asof), data && data.calendar);
  // a reading made after its session's close prices the next session's expirations: that session's plan, in preview
  // until the open freezes it (13 Dec 2026: Sunday's readings were titled "Plan for Fri, Dec 11, in review")
  // (before today's open, today's session is that next one: "Today's plan", as before)
  const nx0 = !old && rs && rs.close && Date.parse(s.asof) > Date.parse(rs.close)
    ? ((data.calendar.sessions || []).find(x => x.date > rs.date) || null) : null;
  const nx = nx0 && nx0.date !== etDay(now) ? nx0 : null;
  // the plan's own session: an earlier one, today's after its close (a review), the last one on a day without a session
  const review = !old && !nx && (phase === "after the close" || phase === "no cash session today");
  const day = old || (nx ? dayName(nx.date) : phase === "no cash session today" && rs ? dayName(rs.date) : now.toLocaleDateString("en-US", {...ET, weekday: "short", month: "short", day: "numeric"}));
  const title = old ? `Plan from ${old}` : nx ? `Plan for ${day}, preview` : phase === "no cash session today" ? `Plan for ${day}, in review` : review ? "Today's plan, in review" : "Today's plan";
  const evDay = nx ? nx.date : etDay(now);
  const usd = old ? [] : ((news && news.events) || []).filter(e => e.country === "USD" && (e.impact === "High" || e.impact === "Medium")
    && etDay(new Date(e.time)) === evDay && Date.parse(e.time) > Date.now() - 3600e3);
  const earn = planEarnings(k);
  const R = {POSITIVE: ["Positive gamma", "var(--pos)"], NEGATIVE: ["Negative gamma", "var(--neg)"]}[lv.regime] || ["No clear regime", "var(--ink3)"];
  $("planCard").innerHTML = `<div class="head"><h2>${esc(title)}</h2><span class="sub">${old ? `<b class="c-warn">an earlier session</b>` : nx ? "from the latest reading, until the open freezes it" : esc(phase)}${esc(refAt(s.asof))}</span></div>
    <div class="plan-kv"><span>Regime</span><b style="color:${R[1]}">${R[0]}</b><span>Price${refAt(s.ref_time)}</span><b class="m">${num(ref, 2)}</b>
      <span>${em.anchor_label ? "Day ±1σ from " + esc(em.anchor_label) : "Day range ±1σ"}</span><b class="m">${d && a ? p(a - d) + " – " + p(a + d) + (bandNote(em) ? " · " + bandNote(em) : "") : "-"}</b><span>Ab1, most gamma${(X.nearest || {}).label ? " " + esc(X.nearest.label) : ""}</span><b class="m">${lv.Ab1 != null ? p(lv.Ab1) : s.backup ? "not in the backup" : "-"}</b></div>
    <div class="plan-sc">${rows.map(([when, what, here]) => `<div class="${here ? "here" : ""}"><b>${esc(when)}</b><span>${esc(what)}</span>${here ? `<em>price ${old || review ? "was" : "is"} here</em>` : ""}</div>`).join("")}</div>
    ${usd.length ? `<div class="plan-ev"><span class="eyebrow">Data ${nx ? esc(day) : "today"} (ET)</span>${usd.map(e => `<span class="${e.impact === "High" ? "hi" : ""}">${esc(new Date(e.time).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit"}))} ${esc(e.title)}</span>`).join("")}</div>` : !old && noCal() ? `<div class="plan-ev"><span class="eyebrow">Data ${nx ? esc(day) : "today"} (ET)</span><span>calendar unavailable</span></div>` : ""}
    ${earn.length ? `<div class="plan-ev"><span class="eyebrow">Earnings ahead</span>${earn.map(r => `<span>${esc(r.symbol)} ${esc(earnTxt(r.earnings))}: ±${num(r.earn_move.pct, 1)}% ≈ ±${num(Math.abs(r["earn_pts_" + k]), 0)} ${esc(market)} pts</span>`).join("")}</div>` : ""}
    ${P1 != null && P1 > ref ? `<div class="expl">${old || review ? `P1 ${p(P1)} was above the price: the first expiry's most negative-gamma strike was above it.` : `P1 ${p(P1)} is above the price: the first expiry's most negative-gamma strike is now above it.`}</div>` : ""}${C1 != null && C1 < ref ? `<div class="expl">${old || review ? `C1 ${p(C1)} was below the price: the first expiry's most positive-gamma strike was below it.` : `C1 ${p(C1)} is below the price: the first expiry's most positive-gamma strike is now below it.`}</div>` : ""}
    ${nearLevels(w, ref)}
    <div class="expl">Zones: first expiry. Regime: every expiry.<span class="note"> The zones use the same C / P / Ab as the indicator. A plan, not a prediction.</span></div>`;
  // the change feed
  const nm = {C1: "C1", C2: "C2", P1: "P1", P2: "P2", Ab1: "Ab1", flip: "0DTE flip", ZG: "Zero gamma", CW: "Call wall", PW: "Put wall", regime: "Regime"};
  const ch = S.changes || [], un = S.unconfirmed || [], nosplit = ch.filter(c => c.what !== "regime" && !c.why && c.via == null).length;
  const at = x => tmET(Date.parse(x));
  const since = S.since ? `${tmET(Date.parse(S.since))} ET` : "the session start";
  $("chgFeed").innerHTML = (S.open ? `<div class="chg-open"><span class="eyebrow">9:30 AM plan</span>${["C1", "P1", "Ab1", "flip"].filter(x => S.open[x] != null).map(x => `<span>${nm[x]} <b class="m">${p(S.open[x])}</b></span>`).join("")}</div>` : "")
    + un.map(c => `<div class="chg-row dim"><span class="m t">${esc(at(c.t))}</span><b>${esc(nm[c.what] || c.what)}</b><span class="m">${chgPair(c)}</span><span></span><span class="chg-why m">one reading, not confirmed</span></div>`).join("")
    + (ch.length ? chgFold(ch).map(c => { const reg = c.what === "regime", dv = reg ? 0 : c.to - c.frm;
        return `<div class="chg-row"><span class="m t">${esc(at(c.t))}</span><b>${esc(nm[c.what] || c.what)}</b>
          <span class="m">${chgPair(c)}${chgTimes(c)}</span>
          ${reg ? "" : `<span class="m ${dv > 0 ? "good" : "bad"}">${signed(dv, 0)}</span>`}${whyText(c) || c.via != null ? `<span class="chg-why m">${esc(whyText(c) || `In two steps, through ${num(c.via, 0)}: a split covers one step only.`)}</span>` : ""}</div>`; }).join("")
      + (nosplit ? `<div class="chg-why-na">${nosplit} of ${ch.filter(c => c.what !== "regime").length} level changes have no split: the pass before them is not in this run of the app (the first pass after a start${STATIC ? "; this public site runs each pass on its own" : ""}), or the level had no value in it.</div>` : "")
      : un.length ? "" : `<div class="expl">No level has moved and held for two readings since ${esc(since)}.</div>`)
    + chgSteps(S, nm);
  $("chgSub").textContent = ch.length ? `${ch.length} change${ch.length === 1 ? "" : "s"} since ${since}` : "";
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
  const crossed = whyCross(c);
  const px = Array.isArray(w.px) && w.px.length === 2 ? w.px[1] - w.px[0] : null, amt = x => money(x).replace(/^\+/, "");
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
  return (crossed ? `The ${c.what === "CW" ? "call wall sits at or above" : "put wall sits at or below"} the price, and ${crossed}. ` : "") + `${num(c.to, 0)} ${WHY_MEASURE[w.measure] || "gamma"} ${amt(w.new.before)} → ${amt(w.new.after)}: ${parts(w.new)}. `
    + `${num(c.frm, 0)} ${amt(w.old.before)} → ${amt(w.old.after)}: ${parts(w.old)}${tail}`;
}
// a call wall is never below the price, a put wall never above it: one that price went through gives way to the next strike, and comes
// back with the price, whatever the gamma did (ES call wall, 24 Dec 2026, 12:16 and 12:34 PM ET). In words, or ""
function whyCross(c){
  const [a, b] = c.why && c.why.px || [], s = {CW: 1, PW: -1}[c.what];
  if(!s || a == null || b == null) return "";
  if((b - c.frm) * s > 0) return `price went ${s > 0 ? "above" : "below"} ${num(c.frm, 0)}`;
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

// ---------- Cockpit: one screen for the session. Every number is one the engine already computes, except the regime line
// (ckRegimeLine: its own test and an independent recount). Levels, σ and the plan come from the latest calculation; price
// is the newest of three, with its source and time (ckNewest): that calculation's own, the 1-minute candle, the quote.
const CK_TOUCH = 0.01, CK_MOVE = 0.25, CK_HZ = 15;   // the track record's first-touch rule (trackrecord/reactions.py TOUCH, MOVE) at 15 minutes
const CK_NEAR = 0.25, CK_FAR = 2;                   // a level within 0.25σ lifts, beyond 2σ dims
const CK_FRESH_S = 180;                             // a candle that closed over 3 minutes before a snapshot is too old to plot against it
                                                    // (candles come about 10 minutes late: the point waits for its own)
// σ to zero gamma at each saved snapshot: (close of the last candle that had closed by the snapshot − that snapshot's ZG in
// futures) ÷ today's σ. candles [[open time s, o, h, l, c]], tfS their length; columns [{t, zg (index)}], only from..to
function ckRegimeLine(candles, columns, factor, offset, sigma, tfS, from, to){
  if(!(sigma > 0) || !candles.length) return [];
  const out = []; let i = -1;
  for(const c of [...columns].sort((a, b) => a.t - b.t)){
    if(c.zg == null || c.t < from || c.t > to) continue;
    while(i + 1 < candles.length && candles[i + 1][0] + tfS <= c.t) i++;
    if(i < 0 || c.t - (candles[i][0] + tfS) > CK_FRESH_S) continue;
    out.push([c.t, (candles[i][4] - colFut(c, "zg", factor, offset)) / sigma]);   // its own map
  }
  return out;
}
// the first touch of each level after the cash open, on 1-minute futures bars [[minute after the open, high, low, close]]
// (the rule of trackrecord/reactions.py react): a level above the open is tested from below, the first bar within 1% of σ
// touches it; 15 minutes later a close past it by a quarter of the 15-minute move (σ × √(15 / session minutes)) is a break,
// back by as much a bounce, else a stall. "pending" until that minute has a bar; not judged when it would run past the close.
function ckTouches(bars, open, levels, sigma, closeMin){
  const out = {}, tol = CK_TOUCH * sigma, th = CK_MOVE * sigma * Math.sqrt(CK_HZ / closeMin);
  if(!bars.length || !(sigma > 0)) return out;
  const lastM = bars[bars.length - 1][0];
  for(const [name, L] of levels){
    if(L == null || Math.abs(L - open) <= tol) continue;
    const side = L > open ? 1 : -1, k = bars.findIndex(b => side > 0 ? b[1] >= L - tol : b[2] <= L + tol);
    if(k < 0) continue;
    const t0 = bars[k][0], r = out[name] = {minute: t0, side, out: null, broke: null};
    if(t0 + CK_HZ >= closeMin) continue;
    if(lastM < t0 + CK_HZ){ r.out = "pending"; continue; }
    const prior = bars.filter(b => b[0] <= t0 + CK_HZ), through = (prior[prior.length - 1][3] - L) * side;
    r.out = through >= th ? "break" : through <= -th ? "bounce" : "stall";
    if(r.out === "break") r.broke = t0 + CK_HZ;
  }
  return out;
}
// the open's levels and their first touches, for the ladder of the levels now: a name keeps its touch only while its level is still
// where it was at the open (within 3% of σ, the basis' drift). A level that moved, or tomorrow's expiry after the close, was
// never touched at that time: the ladder said "C2 28,155: broke 9:54 AM" of a level first computed that evening (21 Dec 2026)
function ckKept(touches, open, now, sigma){
  const out = {}, was = Object.fromEntries(open);
  for(const [name, L] of now) if(touches[name] && L != null && was[name] != null && Math.abs(L - was[name]) <= 0.03 * sigma) out[name] = touches[name];
  return out;
}
// the ladder: each level with its price and its state; levels at one price merge ("P1 · PW")
function ckLadder(levels, price, sigma, touches){
  const rows = [];
  for(const [name, p] of levels){
    if(p == null || !isFinite(p)) continue;
    const o = rows.find(r => Math.abs(r.p - p) < 0.5);
    if(o){ o.name += " · " + name; o.names.push(name); } else rows.push({name, names: [name], p});
  }
  for(const r of rows){
    r.pts = price == null ? null : r.p - price; r.sig = r.pts != null && sigma > 0 ? r.pts / sigma : null;
    const t = r.names.map(n => (touches || {})[n]).find(x => x && x.broke != null);
    r.broke = t ? t.broke : null;
    r.state = t ? "broken" : r.sig == null ? "" : Math.abs(r.sig) <= CK_NEAR ? "near" : Math.abs(r.sig) > CK_FAR ? "dim" : "";
  }
  return rows.sort((a, b) => b.p - a.p);
}
// which state the screen is in, from the market calendar only: before the open, the session, after the close, or a closed day
function ckPhase(nowMs, cal, asofIso){
  const ph = sessionPhase(new Date(nowMs), cal), old = oldDay(asofIso, nowMs), s = ph.session, at = x => tmET(Date.parse(x));
  if(ph.phase === "no cash session today") return {key: "closed", label: `Market closed today · next open ${ph.next ? dayName(ph.next.date) + " " + etTime(ph.next.open) + " ET" : "unavailable"}`, old, plan: "last"};
  if(!s) return {key: "unknown", label: "Session times unavailable", old, plan: "last"};
  if(ph.phase === "before the open") return {key: "pre", label: `Pre-open · the plan freezes at ${at(s.open)} ET`, old, plan: "pre", open: s.open, close: s.close, early: s.early ? at(s.close) : null, roll: s.roll_week};
  if(ph.phase === "cash session") return {key: "rth", label: `Cash session · until ${at(s.close)} ET`, old, plan: "frozen", open: s.open, close: s.close, early: s.early ? at(s.close) : null, roll: s.roll_week};
  return {key: "post", label: "After the close: today in review", old, plan: "frozen", open: s.open, close: s.close, early: s.early ? at(s.close) : null, roll: s.roll_week};
}
// a time on another New York day than today carries its day ("Fri 5:00 PM"; "Dec 4 5:00 PM" beyond six days): on a
// Sunday, Friday's last candle read as a bare "5:00 PM", later today (site sweep, 13 Dec 2026)
const tmET = ms => {
  const d = new Date(ms), t = isNaN(d) ? "Invalid Date" : (tmET.f || (tmET.f = new Intl.DateTimeFormat("en-US", {...ET, hour: "numeric", minute: "2-digit"}))).format(d);
  if(etDay(d) === etDay(new Date())) return t;
  const far = Math.abs(Date.now() - ms) > 6 * 864e5;
  return `${d.toLocaleDateString("en-US", far ? {...ET, month: "short", day: "numeric"} : {...ET, weekday: "short"})} ${t}`;
};
const ckSg = (x, d) => x == null || !isFinite(x) ? "-" : (x > 0 ? "+" : x < 0 ? "−" : "") + num(Math.abs(x), d);
// the newest of the prices on hand, [{price, t (ms), src}]; at the same time the first one
const ckNewest = xs => xs.reduce((a, b) => b && b.price != null && b.t > 0 && (!a || b.t > a.t) ? b : a, null);
// the price a calculation was made at, in futures (its index price through the levels' own mapping). In the session it is
// minutes newer than Yahoo's candle: 23 Dec 2026, 9:40 AM, ES read "positive gamma" and 5 points below zero gamma from a
// 9:31 candle, with the levels' own price 16 points above it. Only in the cash session: after the bell the index's
// time stamp runs on for over an hour while its price stands (gexsys/providers/tradier.py). NDX's price has no stamp of
// its own: read from live option quotes, it is as old as the calculation
const ckPassPrice = (r, phase) => phase !== "rth" ? null : {price: r.mapped && r.mapped.futures_equiv_of_ref, pass: true,
  t: Date.parse(r.summary.ref_time || ((r.summary.forward || {}).options_live ? r.summary.asof : "")),
  src: `${r.summary.options_source} in ${r.summary.market} prices`};
// the price between two calculations, seconds old (gexpro/live_price.py, this PC only, from before the bell to the close): that
// calculation's own price moved by QQQ (NQ) or SPY (ES) since. An estimate, so it is shown without the last decimals
let livePx = {}, livePxT = 0, livePxNext = 0, calcSeen = {}; // no answer: asked again after 30 s, not every 2
async function loadLivePx(){
  if(STATIC || !data || !["pre", "rth"].includes(ckPhase(Date.now(), data.calendar, null).key)){ livePx = {}; return; }
  if(Date.now() < livePxNext) return;
  try { livePx = (await okJson(await fetchFresh("/api/live-price"))).markets || {}; livePxT = Date.now(); } catch(e){ livePx = {}; livePxNext = Date.now() + 30000; }
  if(calcNew()) load();
}
// a calculation newer than the levels on screen: they are read at once, not at the next look every 20 s. Once for each
function calcNew(){
  let found = false;
  for(const [m, x] of Object.entries(livePx)){
    const w = data.workers.find(w => w.market === m && w.result);
    if(w && x.calc_at && x.calc_at !== calcSeen[m] && Date.parse(x.calc_at) > Date.parse(w.result.summary.asof)){ calcSeen[m] = x.calc_at; found = true; }
  }
  return found;
}
const CK_LIVE_MS = 20000;                                    // no answer for this long: the newest of the others is shown again
const ckLive = m => { const x = livePx[m]; return x && x.price != null && Date.now() - livePxT < CK_LIVE_MS ? {price: x.price, t: x.t * 1000, pass: true, live: true, src: "live estimate"} : null; };
// the minutes the free candles do not reach yet, estimated the same way (the ETF's trades on the futures' scale); [] without
const ckEst = h => { const x = livePx[market], K = h && h._key === market ? h.candles : [];
  return ckReplay != null || !K.length || !x || !x.candles || Date.now() - livePxT >= CK_LIVE_MS ? [] : x.candles.filter(c => c[0] > K[K.length - 1][0]); };
const ckPxTxt = (m, q) => num(q.price, q.live ? (m === "ES" ? 1 : 0) : 2);
const ckAtTxt = q => q.live ? new Date(q.t).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit", second: "2-digit"}) : tmET(q.t);
let ckHm = null, ckHmBad = null, ckView = null, ckLines = [], ckPulseT = null;          // ckView: ckHm, or ckHm as it stood at the replay time
const ckUrl = () => STATIC ? `data/heatmap-${market}-1m.json` : `/api/heatmap?market=${encodeURIComponent(market)}&tf=1m`;
const CKC = heatChart($("ckChart"), $("ckTip"), $("ckMsg"), {data: () => ckHm, span: () => "today", showLv: () => false, showVw: () => true, heat: () => false,   // a clean chart (owner, 9 Dec 2026)
  redraw: () => renderCockpit(), lens: (price, col) => ckLens(price), until: () => ckReplay, est: ckEst, key: () => market});
let ckAsked = null;          // the market whose chart is on its way: opening the page asked for it twice
async function loadCockpit(){
  ckAsked = market;
  try { await ckFetch(); } finally { if(ckAsked === market) ckAsked = null; }
}
async function ckFetch(){
  if(!(await needCharts())){ ckHmBad = market; $("ckMsg").textContent = LC_FAIL; $("ckMsg").hidden = false; if(data) renderCockpit(); return; }
  const want = market;
  if(ckHm && ckHm._key !== want) CKC.hold();
  if(ckHm && ckHm._key !== want) ckReplay = null;   // a replay belongs to the market it was started on
  try { const got = await okJson(await fetchFresh(ckUrl())); if(want !== market) return; ckHm = got; ckHm._key = want; ckHmBad = null; }
  catch(e){ if(want === market) ckHmBad = want; $("ckMsg").textContent = "Chart: " + offline(e); $("ckMsg").hidden = false; }
  if(want === market && data){ renderCockpit(); renderTicker(); }
}
// the quote tape's futures last, or null
function ckQuote(m){
  const q = quotes && (quotes.quotes || []).find(x => x.symbol === m + "=F" && !x.stale && x.price != null);
  return q ? {price: q.price, t: Date.parse(q.time), src: "Yahoo quote, delayed"} : null;
}
// the newest 1-minute close on hand for the market, or null
const ckBar = (H, m) => { const c = H && H._key === m && H.candles.length ? H.candles[H.candles.length - 1] : null;
  return c && {price: c[4], t: (c[0] + 60) * 1000, src: "Yahoo 1-min bar, delayed"}; };
// a market's price now, one for every place that shows it: the bar on top, the Cockpit, mission control, the level alerts.
// 24 Dec 2026, 1:19 PM ET: the bar on top had ES at 7,496.97, the price of a calculation 16 minutes old, the Cockpit at 7,488.75
const ckNowPx = (m, r) => ckNewest([ckBar(ckHm, m), ckQuote(m), r && ckPassPrice(r, ckPhase(Date.now(), data.calendar, r.summary.asof).key), ckLive(m)]);
// everything the cockpit shows, from the latest calculation and the 1-minute data: null fields are "unavailable"
function ckState(){
  const w = curW(), r = w && w.result, s = r && r.summary, M = r && (r.mapped || s), S = r && r.session;
  const em = M && (M.extras || {}).expected_move || {}, sigma = em.daily_points_fut ?? em.daily_points ?? null;
  const H = ckView || ckHm;
  // in a replay: every level of the newest snapshot this PC saved by then (/api/levels-at, with that snapshot's own
  // mapping and σ); the public site keeps only zero gamma and the walls for past times (the heatmap's columns)
  // (futures prices only: a snapshot saved without a futures mapping has index levels, which the chart can't show)
  // while a new minute's answer loads, an answer already had stays (no ladder collapsing to three levels at every step
  // of a drag: owner, 18 Dec 2026): the newest snapshot among them saved by the new minute, never a later one (ckRpHeld)
  const exact = ckReplay != null && ckRpLv && ckRpLv.t === ckReplay && ckRpLv.market === market;
  const held = ckReplay != null && !exact ? ckRpHeld(ckRpSeen, ckReplay, market, Date.now()) : null;
  if(held) ckRpLv = held;
  const rpHeld = !!held, rpOk = rpHeld || (exact && ckRpLv.levels && ckRpLv.space === "futures");
  const rpOld = rpOk ? ckRpOld(Date.parse(ckRpLv.asof), ckReplay * 1000) : "";
  const lv = rpOk ? {regime: ckRpLv.regime, ...ckRpLv.levels} : ckReplay != null && H ? ckSavedLevels(H.columns[H.columns.length - 1], H.factor, H.offset) : S && S.levels || {}, zg = lv.ZG ?? (ckReplay != null ? null : pickP(M && M.zero_gamma));
  const why = !w ? "no calculation for " + market : !r ? (w.health && w.health.last_error ? "the options source failed: see Data health" : "the first calculation has not finished")
    : s.status === "UNAVAILABLE" ? "the last calculation was unavailable: see Data health" : "";
  const ph = ckPhase(Date.now(), data && data.calendar, s && s.asof);
  const px = (ckReplay == null ? ckNowPx(market, r) : ckBar(H, market)) || {price: null, t: null};
  return {w, s, M, S, lv, win: rpOk ? "" : emWindow(em), sigma: rpOk && ckRpLv.sigma != null ? ckRpLv.sigma : sigma, zg, why, rpOk, rpHeld, rpOld, price: px.price, priceT: px.t, priceSrc: px.src, pricePass: !!px.pass, live: !!px.live,
    ph};
}
function ckLevels(lv){ return [["CW", lv.CW], ["C1", lv.C1], ["C2", lv.C2], ["ZG", lv.ZG], ["0DTE flip", lv.flip], ["Ab1", lv.Ab1], ["P1", lv.P1], ["P2", lv.P2], ["PW", lv.PW]]; }
function ckLens(price){
  const k = ckState(); if(k.sigma == null) return "";
  const rows = ckLadder(ckLevels(k.lv), price, k.sigma), n = rows.reduce((a, b) => Math.abs(b.pts) < Math.abs(a.pts) ? b : a, rows[0]);
  return n ? `<br><span class="c-ink3">σ lens · nearest ${esc(n.name)} ${ckSg(n.pts, 0)} pts (${ckSg(n.sig, 2)}σ) · σ ${num(k.sigma, 0)} as of ${esc(tmET(Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof)))} ET</span>` : "";
}
// the replay's levels: fetched for the slider's minute (at most one request in flight per pause while dragging)
let ckRpLv = null, ckRpTimer = 0;
// the answers had, by market and minute, for CK_RP_KEEP_MS (a cloud capture pulled later can add a snapshot to a past
// minute); a minute seen again is shown at once, without a request
const ckRpSeen = new Map(), CK_RP_KEEP_MS = 10 * 60 * 1000, CK_RP_MAX = 600;
// the answer to show while minute t (unix s) loads: of those had for market mk, with futures levels, the newest snapshot
// saved by t (never a snapshot saved after t: no look-ahead); null when there is none
// a replay snapshot older, at the slider's minute, than the loosest limit any writer of levels has then (the cloud
// captures': every 15 minutes in the session; the answer does not say who saved it): "5 h 29 min old: over its
// 35-minute limit overnight", else "". The PC asleep or a pass that saved nothing leaves such a hole
function ckRpOld(asofMs, tMs, d = data){
  const F = d && d.freshness, lv = F && F.levels && (F.levels.cloud || F.levels.pc);
  return lv ? overAge(asofMs, "levels", tMs, {...d, freshness: {...F, levels: {pc: lv, hosted: lv}}}) : "";
}
function ckRpHeld(seen, t, mk, now){
  let best = null;
  for(const a of seen.values()){
    if(a.market !== mk || !a.levels || a.space !== "futures" || !a.asof || now - a.got > CK_RP_KEEP_MS) continue;
    const at = Date.parse(a.asof);
    if(at <= t * 1000 && (!best || at > Date.parse(best.asof))) best = a;
  }
  return best;
}
function ckRpWant(t){
  if(STATIC || t == null || (ckRpLv && ckRpLv.t === t && ckRpLv.market === market && !(ckRpLv.retry && Date.now() > ckRpLv.retry))) return;
  const mk = market, had = ckRpSeen.get(mk + "|" + t);
  if(had && Date.now() - had.got <= CK_RP_KEEP_MS){ ckRpLv = had; return; }
  clearTimeout(ckRpTimer);
  ckRpTimer = setTimeout(async () => {
    let got, failed = false;
    try { got = await (await fetch(`/api/levels-at?market=${encodeURIComponent(mk)}&t=${t}`)).json(); }
    catch(e){ got = {unavailable: offline(e)}; failed = true; }
    if(!got.levels && !got.unavailable){ got = {unavailable: got.error || "no answer from this PC"}; failed = true; }
    else if(got.levels && got.space !== "futures") got = {unavailable: "the snapshot saved by then has no futures mapping"};
    // a failure is shown, and asked again at a render 15 s later (an answer, even "unavailable", is kept for the minute)
    const a = {...got, t, market: mk, got: Date.now(), retry: failed ? Date.now() + 15000 : 0};
    if(!failed){ ckRpSeen.set(mk + "|" + t, a); if(ckRpSeen.size > CK_RP_MAX) ckRpSeen.delete(ckRpSeen.keys().next().value); }
    if(ckReplay !== t || market !== mk) return;
    ckRpLv = a;
    if(page === "cockpit") renderCockpit();
  }, ckDrag ? 150 : 0);
}
// replay: the 1-minute data as it stood at t (unix s): only candles that had closed and snapshots saved by then
function ckAt(hm, t, tfS = 60){
  return {...hm, candles: hm.candles.filter(c => c[0] + tfS <= t), columns: hm.columns.filter(c => c.t <= t),
    _key: hm._key, _cols: null, _times: null, _starts: null, _atlas: null, _atlasKey: null, _replay: t};
}
// the levels a past moment can show: only zero gamma and the walls are saved with each snapshot (in futures)
function ckSavedLevels(col, factor, offset){
  return col ? {ZG: colFut(col, "zg", factor, offset), CW: colFut(col, "cw", factor, offset), PW: colFut(col, "pw", factor, offset)} : {};
}
// zero gamma as a price and the side of it the price is on, never a distance: the price is delayed (owner, 24 Dec 2026).
// Recounted by tools/verify_gauges.py
const ckZgText = (price, zg) => zg == null ? ["-", "unavailable"] : [num(zg, 0), price == null ? "no price to compare" : `price is ${price > zg ? "above" : price < zg ? "below" : "at"} it`];
// the gauges, from the latest calculation's own totals (unit: $ of dealer gamma per 1% move)
function ckGauges(s){
  const g = [];
  const pc = s.call_total > 0 && s.put_total != null ? Math.abs(s.put_total) / s.call_total : null;
  g.push({key: "pc", label: "Put / call gamma", text: pc == null ? "-" : num(pc, 2), frac: pc == null ? 0 : Math.min(1, pc / 2), tone: pc == null ? "" : pc > 1 ? "neg" : "pos",
    note: pc == null ? "unavailable" : (pc > 1 ? "put" : "call") + " gamma larger, all expiries"});
  const b = s.by_dte_bucket || {}, k0 = Object.keys(b)[0], sh = k0 && s.gross > 0 ? Math.abs(b[k0].abs) / s.gross : null;
  g.push({key: "near", label: (k0 || "Nearest") + " share", text: sh == null ? "-" : num(sh * 100, 1) + "%", frac: sh || 0, tone: "zg",
    note: sh == null ? "unavailable" : "of all gamma"});
  const hf = s.net != null && s.gross > 0 ? Math.abs(s.net) / s.gross : null;
  g.push({key: "hedge", label: "Hedging per 1% move", text: s.net == null ? "-" : money(s.net), frac: hf || 0, tone: s.net == null ? "" : s.net >= 0 ? "pos" : "neg",
    note: s.net == null ? "unavailable" : s.net >= 0 ? "modeled dealers long gamma" : "modeled dealers short gamma"});
  return g;
}
function ckGaugeHtml(g, asof){
  return `<div class="ck-g"><span class="eyebrow">${esc(g.label)}</span><div class="ck-gv"><svg class="ck-arc" viewBox="0 0 64 36" aria-hidden="true">
    <path d="M4 32a28 28 0 0 1 56 0" class="trk" pathLength="100"/><path d="M4 32a28 28 0 0 1 56 0" class="fil ${g.tone}" pathLength="100" stroke-dasharray="${(g.frac * 100).toFixed(0)} 100"/></svg>
    <b class="ck-gn">${esc(g.text)}</b></div><span class="ck-tag">${esc(g.note)}${asof ? ` · as of ${esc(asof)} ET` : ""}</span></div>`;
}
let vixCk = null, vixCkAsked = false;
function ckVixGauge(){                                   // the hosted site only: data/vix-spx.json (owner, 8 Dec 2026)
  if(!STATIC) return "";
  if(!vixCkAsked){ vixCkAsked = true; fetchFresh(API.vixspx).then(r => r.json()).then(j => { vixCk = j; if(page === "cockpit") renderCockpit(); }).catch(() => { vixCk = {unavailable: offline()}; }); }
  const st = vixCk && vixCk.stats;
  if(!st) return `<div class="ck-g"><span class="eyebrow">VIX, 5-year percentile</span><span class="ck-tag">${vixCk && vixCk.unavailable ? "unavailable: " + esc(vixCk.unavailable) : "loading"}</span></div>`;
  return ckGaugeHtml({label: "VIX, 5-year percentile", text: num(st.vix_pct, 1) + "th", frac: st.vix_pct / 100, tone: st.vix_pct >= 50 ? "neg" : "pos",
    note: `VIX ${num(st.vix_last, 2)} · n ${vixCk.n} days`}, dayName(st.vix_last_date));
}
// the session ribbon: events, first touches and zero-gamma crossings from the session start to now; drag to replay
let ckReplay = null, ckMode = "", ckRpEnd = null;
// where the ribbon and the replay slider end (unix s): now while the futures trade; while they are shut (CLOSED or
// HOLIDAY, marketcal's states) the newest 1-minute bar's end, so the range stops growing after the halt. Over a weekend
// it grew to "now", and the thumb of a replay crept left (owner, 19 Dec 2026)
function ckRibEnd(nowS, state, lastBarS){
  return (state === "CLOSED" || state === "HOLIDAY") && lastBarS != null ? Math.min(nowS, lastBarS + 60) : nowS;
}
// what a mark on the timeline is worth: the walls, zero gamma and the regime tall, the ranked levels short
const CK_TALL = {CW: 1, PW: 1, ZG: 1, regime: 1};
const ckHr = t => (ckHr.f || (ckHr.f = new Intl.DateTimeFormat("en-US", {...ET, hour: "numeric"}))).format(new Date(t * 1000));
// the day's shape: the high and the low of every few minutes (some 300 steps across), as one closed outline in a 1000 x 100 box;
// {d, y: price -> 0..100}
function ckShape(bars, from, to){
  const B = new Map(), st = Math.max(1, Math.ceil((to - from) / 18000)) * 60;
  for(const c of bars){ const t = Math.floor(c[0] / st) * st, b = B.get(t); if(!b) B.set(t, [c[2], c[3]]); else { b[0] = Math.max(b[0], c[2]); b[1] = Math.min(b[1], c[3]); } }
  const xs = [...B].sort((a, b) => a[0] - b[0]);
  if(xs.length < 2) return null;
  const hi = Math.max(...xs.map(x => x[1][0])), lo = Math.min(...xs.map(x => x[1][1])), y = p => 96 - (p - lo) / Math.max(1e-9, hi - lo) * 92;
  const X = t => ((Math.min(to, t + st / 2) - from) / (to - from) * 1000).toFixed(1), out = []; let part = [];
  xs.forEach((x, i) => { if(i && x[0] - xs[i - 1][0] > 900){ out.push(part); part = []; } part.push(x); }); out.push(part);      // no bars, no outline
  return {y, d: out.filter(p => p.length > 1).map(p => "M" + p.map(([t, b]) => `${X(t)} ${y(b[0]).toFixed(1)}`).join("L") + "L" + p.slice().reverse().map(([t, b]) => `${X(t)} ${(y(b[1]) + 0.8).toFixed(1)}`).join("L") + "Z").join("")};
}
function ckRibbon(from, to, now, events, touches, openIso, line, loading, day = {}){       // to: the cash close when it is ahead, so coming releases show
  if(loading) return `<div class="ck-tl" role="status"><span class="ck-tag">loading the 1-minute bars</span></div>`;
  if(from == null || !(to > from)) return `<div class="expl">Timeline unavailable: no session start in the loaded candles.</div>`;
  const X = t => ((t - from) / (to - from) * 100).toFixed(2) + "%", o = openIso ? Date.parse(openIso) / 1000 : null;
  const ev = events.filter(e => { const t = Date.parse(e.time) / 1000; return t >= from && t <= to; });
  const tc = Object.entries(touches).filter(() => o != null).map(([n, r]) => [n, o + r.minute * 60, r.out]);
  const fl = line.filter((x, i) => i && Math.sign(x[1]) !== Math.sign(line[i - 1][1]) && x[1] !== 0);
  const mk = (t, cls, label, style = "") => `<button type="button" class="ck-mk ${cls}" data-t="${t}" style="left:${X(t)}${style}" aria-label="${esc(label)}" title="${esc(label)}"></button>`;
  const S = ckShape(day.bars || [], from, to), at0 = Object.fromEntries(day.open || []), c1 = day.close ? Date.parse(day.close) / 1000 : null;
  const nm = {flip: "0DTE flip", ZG: "zero gamma", CW: "call wall", PW: "put wall", regime: "the regime"}, moves = (day.moves || []).map(c => [Date.parse(c.t) / 1000, c]).filter(x => x[0] >= from && x[0] <= to);
  // which side of zero gamma the price was on, from reading to reading (none for longer than an hour: left empty)
  const seg = []; line.forEach((x, i) => { const s = x[1] >= 0 ? "pos" : "neg", e = Math.min(to, i + 1 < line.length ? line[i + 1][0] : x[0] + 60), l = seg[seg.length - 1];
    if(e <= x[0] || e - x[0] > 3600) return; if(l && l[2] === s && l[1] === x[0]) l[1] = e; else seg.push([x[0], e, s]); });
  const hrs = []; for(let t = Math.ceil(from / 3600) * 3600; t < to; t += 3600) hrs.push(t);
  const every = Math.max(1, Math.ceil(hrs.length / 12));
  return `<div class="ck-tl" role="group" aria-label="Session timeline"><div class="ck-tn"><span>Price</span><span>Levels moved</span><span>Side of zero gamma</span></div>
    <div class="ck-tb" data-a="${from}" data-b="${to}"><div class="ck-t1">${o != null && o < to ? `<i class="cash" style="left:${X(Math.max(from, o))};width:calc(${X(Math.min(to, c1 || to))} - ${X(Math.max(from, o))})"></i>` : ""}
        ${S ? `<svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true"><path d="${S.d}"/></svg>` : ""}
        ${ev.map(e => mk(Date.parse(e.time) / 1000, "ev", `${tmET(Date.parse(e.time))} ET ${e.title}`)).join("")}
        ${tc.map(([n, t, out]) => mk(t, "tc " + (out || ""), `${tmET(t * 1000)} ET first touch of ${n} ${at0[n] != null ? num(at0[n], 0) : ""}${out ? ": " + out : ""}`, S && at0[n] != null ? `;top:${Math.min(96, Math.max(4, S.y(at0[n]))).toFixed(1)}%` : "")).join("")}</div>
      <div class="ck-t2">${moves.map(([t, c]) => mk(t, `mv ${CK_TALL[c.what] ? "tall " : ""}${/^C/.test(c.what) ? "pos" : /^P/.test(c.what) ? "neg" : ""}`, `${tmET(t * 1000)} ET ${nm[c.what] || c.what} ${chgPair(c)}${whyShort(c) ? ": " + whyShort(c) : ""}`)).join("")}</div>
      <div class="ck-t3">${seg.map(s => `<i class="${s[2]}" style="left:${X(s[0])};width:calc(${X(s[1])} - ${X(s[0])})"></i>`).join("")}${fl.map(x => mk(x[0], "rg", `${tmET(x[0] * 1000)} ET price crossed zero gamma (${x[1] > 0 ? "above" : "below"})`)).join("")}</div>
      ${now < to ? `<i class="ahead" style="left:${X(now)}"></i>` : ""}<i class="ph${ckReplay == null ? " live" : ""}" id="ckPh" style="left:${X(ckReplay ?? Math.min(now, to))}"></i>
      <input type="range" id="ckRp" style="width:calc(${X(Math.min(now, to))} + 14px)" min="${from}" max="${Math.floor(now)}" step="60" value="${ckReplay ?? Math.floor(now)}" aria-label="Replay the session: drag to a time; arrow keys step a minute, Shift 15 minutes">
      <div class="ck-hrs" aria-hidden="true">${hrs.filter((t, i) => i % every === 0 && (o == null || Math.abs(t - o) > (to - from) * 0.035)).map(t => `<span style="left:${X(t)}">${esc(ckHr(t))}</span>`).join("")}${o != null && o > from && o < to ? `<span class="o" style="left:${X(o)}">${esc(tmET(o * 1000).replace(/^[A-Z][a-z]+ (\d+ )?/, ""))} open</span>` : ""}</div></div></div>
    <div class="ck-rib-ctl"><span class="ck-rpt" id="ckRpT">${ckReplay == null ? "" : esc(tmET(ckReplay * 1000)) + " ET"}</span><button class="btn ghost${ckReplay == null ? " ck-off" : ""}" id="ckLive">Back to live</button>
      <span class="ck-tag">${noCal() ? "calendar unavailable" : `${ev.length} high-impact release${ev.length === 1 ? "" : "s"}`} · ${tc.length} first touch${tc.length === 1 ? "" : "es"} (delayed 1-minute bars) · ${fl.length} zero-gamma crossing${fl.length === 1 ? "" : "s"} · ${moves.length} level move${moves.length === 1 ? "" : "s"}</span></div>`;
}
let ckRpRaf = 0;
function ckWire(){
  document.querySelectorAll(".ck-mk").forEach(g => g.onclick = () => { const t = Number(g.dataset.t), ch = CKC.chart; if(ch) CKC.mine(), ch.timeScale().setVisibleRange({from: t - 3600, to: t + 3600}); });
  // the slider is kept while in use (renderCockpit skips rebuilding the ribbon): rebuilt under the pointer, it dropped
  // the drag after one step, so it only jumped on click (owner, 11 Dec 2026). One render per frame while dragging.
  const rp = $("ckRp"); if(rp){
    // while dragging only the thumb and its time label move; the full redraw waits for a pause or the release, so
    // the drag stays smooth (a whole Cockpit render per step made it stutter: owner, 11 Dec 2026)
    // each frame of a drag re-renders the cards and moves the chart's curtain (no chart rebuild, no zoom change)
    const full = () => { cancelAnimationFrame(ckRpRaf); ckRpRaf = 0; ckDrag = false; if(ckReplay == null) CKC.reset(); renderCockpit(); };
    rp.oninput = () => { ckReplay = Number(rp.value) >= Number(rp.max) - 60 ? null : Number(rp.value);
      // the button keeps its space: showing or hiding it resized the slider under the pointer at the live end
      const lv = $("ckLive"); if(lv) lv.classList.toggle("ck-off", ckReplay == null);
      const tl = $("ckRpT"); if(tl) tl.textContent = ckReplay == null ? "" : tmET(ckReplay * 1000) + " ET";
      const ph = $("ckPh"); if(ph){ const d = ph.parentNode.dataset; ph.style.left = ((rp.value - d.a) / (d.b - d.a) * 100).toFixed(3) + "%"; ph.classList.toggle("live", ckReplay == null); }
      $("ckTip").classList.remove("on");
      if(!ckRpRaf) ckRpRaf = requestAnimationFrame(() => { ckRpRaf = 0; ckDrag = true; renderCockpit(); ckDrag = false; }); };
    rp.onchange = full;
    rp.onblur = () => renderCockpit();
    // ← → step a minute (the slider's own step); Shift steps 15 minutes; End is live
    rp.onkeydown = e => { if(!e.shiftKey || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
      e.preventDefault(); rp.value = Math.max(+rp.min, Math.min(+rp.max, +rp.value + (e.key === "ArrowRight" ? 900 : -900))); rp.oninput(); full(); };
  }
  const lv = $("ckLive"); if(lv) lv.onclick = () => { ckReplay = null; CKC.reset(); renderCockpit(); };   // back to the latest candles
}
// what changed since the session start, newest first (the engine's session.changes)
// A level that goes back to where it was and forth again is one line, at its newest move, with how often and since when: the
// ES put wall went between the same two strikes 5 times from 10:54 to 11:53 AM ET on 24 Dec 2026, and 69 lines are now 42
function chgFold(ch){
  const back = (a, b) => typeof a === "string" || typeof b === "string" ? a === b : Math.abs(a - b) <= 2e-4 * Math.abs(b);   // the mapping moves a strike's price by less than a point
  const last = {}, out = [];
  [...ch].sort((a, b) => Date.parse(a.t) - Date.parse(b.t)).forEach(c => {
    const r = last[c.what];
    if(r && back(c.frm, r.to) && back(c.to, r.frm)) out[r.i] = last[c.what] = {...c, i: r.i, n: r.n + 1, first: r.first};
    else out.push(last[c.what] = {...c, i: out.length, n: 1, first: c.t});
  });
  return out.sort((a, b) => Date.parse(b.t) - Date.parse(a.t));
}
const chgTimes = c => c.n > 1 ? ` <span class="chg-n">${c.n}× since ${esc(tmET(Date.parse(c.first)))}</span>` : "";
const chgPair = c => c.what === "regime" ? esc(regWord(c.frm)) + " → " + esc(regWord(c.to)) : num(c.frm, 0) + " → " + num(c.to, 0);
function ckChanges(S){
  const nm = {C1: "C1", C2: "C2", P1: "P1", P2: "P2", Ab1: "Ab1", flip: "0DTE flip", ZG: "Zero gamma", CW: "Call wall", PW: "Put wall", regime: "Regime"};
  const ch = chgFold(S && S.changes || []), un = S && S.unconfirmed || [], at = [];
  for(const c of [...un.map(c => ({...c, one: true})), ...ch]) at.length && at[at.length - 1][0].t === c.t ? at[at.length - 1].push(c) : at.push([c]);
  const row = c => `<div class="ck-chg${c.one ? " dim" : ""}"${whyText(c) ? ` title="${esc(whyText(c))}"` : ""}><b class="${/^C/.test(c.what) ? "c-pos" : /^P/.test(c.what) ? "c-neg" : ""}">${esc(nm[c.what] || c.what)}</b><span class="m">${chgPair(c)}</span>`;
  return at.map(g => { const say = g.map(c => c.one ? "one reading, not confirmed" : whyShort(c));
    return `<div class="ck-cg"><span class="ck-ct m">${esc(tmET(Date.parse(g[0].t)))}</span><div>${g.map((c, i) => row(c)       // moves in a row for the same reason say it once
      + (say[i] && say[i + 1] !== say[i] || c.n > 1 ? `<span class="ck-cw">${say[i + 1] !== say[i] ? esc(say[i]) : ""}${chgTimes(c)}</span>` : "") + "</div>").join("")}</div></div>`; }).join("")
    + (ch.some(c => !whyShort(c)) ? `<div class="chg-why-na">No reason beside a move: none was saved with it.</div>` : "")
    + (at.length ? "" : `<div class="expl">No level has moved and held for two readings since the session start.</div>`)
    + chgSteps(S, nm);
}
function ckSetMode(m){
  ckMode = ckMode === m ? "" : m;
  if(ckMode === "mc" && innerWidth < 1366){ ckMode = ""; toast("Mission control needs a window 1366 px or wider"); }
  const v = $("cockpitView"); v.classList.toggle("ck-focus", ckMode === "focus"); v.classList.toggle("ck-mc", ckMode === "mc");
  if(page !== "cockpit") setPage("cockpit"); else renderCockpit();
}
// mission control: NQ and ES side by side, each with its regime and the nearest levels
function ckMission(){
  return ["NQ", "ES"].map(m => {
    const w = data && (data.workers.find(x => x.market === m && x.result)), r = w && w.result;
    if(!r) return `<div class="ck-mcm"><h2>${m}</h2><div class="expl">Unavailable: no calculation for ${m}.</div></div>`;
    const M = r.mapped || r.summary, em = (M.extras || {}).expected_move || {}, sg = em.daily_points_fut ?? em.daily_points, lv = r.session && r.session.levels || {};
    const q = ckNowPx(m, r), px = q ? q.price : M.futures_equiv_of_ref ?? M.ref_price;
    const rows = ckLadder(ckLevels(lv), px, sg, {}).sort((a, b) => Math.abs(a.pts) - Math.abs(b.pts)).slice(0, 5).sort((a, b) => b.p - a.p);
    return `<div class="ck-mcm"><h2>${m} <span class="ck-tag">${q ? `${esc(q.src)} · <span data-pxt="${m}">${esc(ckAtTxt(q))}</span> ET` : "reference price"}</span></h2>
      <div class="ck-mcn"><b class="ck-big" data-px="${m}">${q ? ckPxTxt(m, q) : num(px, 2)}</b><b class="ck-big ${{POSITIVE: "pos", NEGATIVE: "neg"}[lv.regime || M.regime] || "dim"}">${{POSITIVE: "+γ", NEGATIVE: "−γ"}[lv.regime || M.regime] || "<small>No clear regime</small>"}</b></div>
      ${rows.map(x => `<div class="ck-row ${x.state}"><span class="ck-n">${esc(x.name)}</span><span></span><b class="ck-p">${num(x.p, 0)}</b></div>`).join("")}
      <span class="ck-tag">levels as of ${esc(tmET(Date.parse(r.summary.asof)))} ET${emWindow(em) ? " · σ " + emWindow(em) : ""}</span></div>`;
  }).join("");
}

// the charm clock (gexsys/clock.py): one column per later time today; prices in this market's units (mapped)
function ckClock(c, replay){
  if(replay) return `<div class="expl">The clock shows the latest calculation; it is not saved for past times.</div>`;
  if(!c) return `<div class="expl">Unavailable: this calculation has no clock yet (the engine computes it from the next snapshot after a restart).</div>`;
  if(c.status !== "ok") return `<div class="expl">Unavailable: ${esc(c.reason || "no clock")}.</div>`;
  const H = c.horizons, pct = x => { if(x == null) return "-"; const r = Math.round(x * 100); return (r > 0 ? "+" : r < 0 ? "−" : "") + Math.abs(r) + "%"; };   // never "−0%"
  // levels on the same strike have the same strength change: one row per strike, its names joined
  const byK = {}; Object.keys(c.levels_at || {}).filter(n => H.some(h => h.levels[n] != null)).forEach(n => (byK[c.levels_at[n]] = byK[c.levels_at[n]] || []).push(n));
  const names = Object.entries(byK).sort((x, y) => y[0] - x[0]).map(([, ns]) => ns);
  const row = (lab, f, cls = "") => `<tr class="${cls}"><th>${lab}</th>${H.map(h => `<td>${f(h)}</td>`).join("")}</tr>`;
  return `<div class="ck-clkw"><table class="ck-clkt"><thead><tr><th>${esc(tmET(Date.parse(c.asof)))} ET →</th>${H.map(h => `<th>${esc(tmET(Date.parse(h.t)))}</th>`).join("")}</tr></thead><tbody>`
    + row("Zero gamma", h => num(h.zero_gamma, 0), "lead")
    + row("Call wall", h => num(h.call_wall, 0)) + row("Put wall", h => num(h.put_wall, 0))
    + names.map(ns => row(`${esc(ns.join(" · "))} <i>${num(c.levels_at[ns[0]], 0)}</i>`, h => { const v = h.levels[ns[0]]; return `<span class="${v > 0.05 ? "pos" : v < -0.05 ? "neg" : ""}">${pct(v)}</span>`; })).join("")
    // the hedge flow, + = demand (dealers' purchases): the engine's number is their delta change, the opposite sign, so
    // the clock read -$88M in red beside a positive charm flow on Levels and Bias for the same hour (sweep, 14 Dec 2026)
    + row(`<span title="Modeled dealers' hedge flow from time decay alone: + is demand (their purchases), − is supply (their sales)">Charm flow / h</span>`, h => { const f = h.flow_per_hour == null ? null : -h.flow_per_hour; return `<span class="${f >= 0 ? "pos" : "neg"}">${money(f)}</span>`; })
    + `</tbody></table></div><div class="ck-clkf">${c.pin_candidate != null ? `Pin candidate <b>${num(c.pin_candidate, 0)}</b> · ` : ""}as of ${esc(tmET(Date.parse(c.asof)))} ET · ${H[0].contracts.toLocaleString()} contracts in the first column</div>`;
}

// the level bands (gexsys/bands.py): the 80% range of each level when open interest, IV and the ETF ratio move
const CK_BAND_KEY = {"0DTE flip": "flip"}, CK_GROUP = {oi: "OI", iv: "IV", ratio: "ETF ratio"};
function ckBandsOf(k){
  const w = curW(), b = w && w.result && w.result.bands;
  return b && b.status === "ok" && b.units === "futures" && k.s && b.chain === k.s.chain ? b : null;
}
function ckBandFor(bands, r){
  if(!bands) return null;
  for(const n of r.names){ const v = bands.levels[CK_BAND_KEY[n] || n]; if(v) return v; }
  return null;
}
function ckBandLine(bands, r, sigma){
  const v = ckBandFor(bands, r);
  if(!v) return "";
  const wide = sigma > 0 && v.p90 - v.p10 > 0.5 * sigma, by = Object.entries(v.width_by_group || {});
  const tip = `80% band from ${bands.draws} draws (model) · as of ${tmET(Date.parse(bands.asof))} ET${v.most ? ` · ${CK_GROUP[v.most] || v.most} moves it most` : ""} · width when only one input moves: `
    + (by.length ? by.map(([g, x]) => `${CK_GROUP[g] || g} ${num(x, 0)} pts`).join(", ") : "none")
    + Object.entries(bands.groups || {}).filter(([, g]) => !g.on).map(([n, g]) => ` · ${CK_GROUP[n] || n} not drawn: ${g.why}`).join("")
    + ckBandHeld(bands.groups && bands.groups.iv);
  // the whole band to one side of its level: every draw moved it that way, mostly the open interest a session adds near the price
  const out = v.point == null ? "" : v.point < v.p10 - 0.01 ? "↑" : v.point > v.p90 + 0.01 ? "↓" : "";
  const side = out ? `the level sits ${out === "↑" ? "below" : "above"} its own band: ${v.most === "oi" ? "on past sessions open interest near the price grew during the day, and today's shows only tomorrow, so this level may lag" : "the inputs that can move it all move it that way"} · ` : "";
  const nc = v.no_crossing ? ` · no crossing in ${Math.round(v.no_crossing * 100)}% of draws` : "";
  return `<span class="ck-bd${wide ? " wide" : ""}" title="${esc(side + tip)}">${wide ? "wide" : "band"} ${num(v.p10, 0)}–${num(v.p90, 0)}${out ? " " + out : ""}${nc}</span>`;
}
// the share of gamma whose IV the bands held (bands-v2: no quote or fallback to draw it from)
function ckBandHeld(iv){
  if(!iv || !iv.on || iv.held_share == null) return "";
  const p = x => `${Math.round(100 * x)}%`;
  return ` · IV held (not drawn) for ${p(iv.held_share)} of the gamma` + (iv.held_share_nearest != null ? `, ${p(iv.held_share_nearest)} of the nearest expiry's` : "");
}
// the chart keeps its clean look: each band is a translucent stripe at the pane's right edge, not more lines
class BandStripe {
  constructor(){ this.bands = []; this._view = {zOrder: () => "top", renderer: () => ({draw: t => this.draw(t)})}; }
  attached(p){ this.series = p.series; this.requestUpdate = p.requestUpdate; }
  detached(){ this.series = null; }
  updateAllViews(){}
  paneViews(){ return [this._view]; }
  draw(target){
    if(!this.series || !this.bands.length) return;
    target.useBitmapCoordinateSpace(sc => {
      const ctx = sc.context, hr = sc.horizontalPixelRatio, vr = sc.verticalPixelRatio, W = sc.bitmapSize.width;
      for(const b of this.bands){
        const y1 = this.series.priceToCoordinate(b.hi), y2 = this.series.priceToCoordinate(b.lo);
        if(y1 == null || y2 == null) continue;
        ctx.fillStyle = b.color; ctx.globalAlpha = .35;
        ctx.fillRect(W - 7 * hr, Math.round(y1 * vr), 5 * hr, Math.max(1, Math.round((y2 - y1) * vr)));
      }
      ctx.globalAlpha = 1;
    });
  }
}
let ckStripe = null;
function ckBandStripe(bands, rows){
  const se = CKC.series;
  if(!se) return;
  if(!ckStripe || ckStripe.series !== se){ ckStripe = new BandStripe(); se.attachPrimitive(ckStripe); }
  ckStripe.bands = (bands ? rows : []).map(r => { const v = ckBandFor(bands, r);
    return v && {lo: v.p10, hi: v.p90, color: cssVar(r.names.some(n => /^(C|CW)/.test(n)) ? "--pos" : r.names.some(n => /^(P|PW)/.test(n)) ? "--neg" : "--zg")}; }).filter(Boolean);
  if(ckStripe.requestUpdate) ckStripe.requestUpdate();
}

// the replay curtain: covers the chart right of the replay time, with a line at that time
class ReplayCurtain {
  constructor(){ this.t = null; this._view = {zOrder: () => "top", renderer: () => ({draw: x => this.draw(x)})}; }
  attached(p){ this.chart = p.chart; this.series = p.series; this.requestUpdate = p.requestUpdate; }
  detached(){ this.series = null; }
  updateAllViews(){}
  paneViews(){ return [this._view]; }
  draw(target){
    const hm = ckHm;
    if(this.t == null || !this.chart || !hm || !hm._times || !hm._times.length) return;
    const ts = this.chart.timeScale(), xb = ts.logicalToCoordinate(ckBarAt(this.t));   // whole bars only: half-bar positions read 0
    const x = xb == null ? null : xb - (ts.options().barSpacing || 6) / 2;
    if(x == null) return;
    target.useBitmapCoordinateSpace(sc => {
      const ctx = sc.context, hr = sc.horizontalPixelRatio, W = sc.bitmapSize.width, H = sc.bitmapSize.height, X = Math.max(0, Math.round(x * hr));
      if(X >= W) return;
      ctx.fillStyle = chBg(); ctx.globalAlpha = 1; ctx.fillRect(X, 0, W - X, H);      // opaque: no candle after it shows
      ctx.globalAlpha = 1; ctx.fillStyle = lcVar("--zg"); ctx.fillRect(X, 0, Math.max(1, Math.round(hr)), H);
    });
  }
}
let ckCurtain = null, ckDrag = false;
// the price range of the bars closed by the replay time t that are in view: the axis never scales to a later bar
function ckRange(t){
  const ts = CKC.chart && CKC.chart.timeScale(), r = ts && ts.getVisibleRange();
  let lo = Infinity, hi = -Infinity;
  for(const c of (ckHm && ckHm.candles) || []){
    if(c[0] + 60 > t) break;
    if(r && (c[0] < r.from || c[0] > r.to)) continue;
    if(c[3] < lo) lo = c[3]; if(c[2] > hi) hi = c[2];
  }
  return hi >= lo ? {priceRange: {minValue: lo, maxValue: hi}} : null;
}
function ckBarAt(t){                                   // the first bar that ends after time t
  const T = ckHm._times; let lo = 0, hi = T.length;
  while(lo < hi){ const m = (lo + hi) >> 1; if(T[m] + 60 <= t) lo = m + 1; else hi = m; }
  return lo;
}
function ckCurtainAt(t){
  const se = CKC.series;
  if(!se) return;
  if(!ckCurtain || ckCurtain.series !== se){ ckCurtain = new ReplayCurtain(); se.attachPrimitive(ckCurtain); }
  ckCurtain.t = t;
  // keep the replay time in view: a time left of the chart's window scrolls it, the zoom stays
  const ts = CKC.chart && CKC.chart.timeScale(), r = ts && ts.getVisibleLogicalRange();
  if(t != null && r && ckHm && ckHm._times && ckHm._times.length){
    const i = ckBarAt(t), w = r.to - r.from;
    if(i < r.from + w * 0.1 || i > r.to - w * 0.1) ts.setVisibleLogicalRange({from: i - w * 0.7, to: i + w * 0.3});
  }
  if(ckCurtain.requestUpdate) ckCurtain.requestUpdate();
}

// the replay slider stays under the pointer (owner, 18 Dec 2026: it moved while dragging). Cards above it changed height
// (the replay badge, the gauges' note) and cards below it too, which moved the page's scroll near its end. So: during a
// replay the page and the gauges keep at least their live heights, and after each render the scroll is moved by however
// far the slider moved, while the slider is in use or a replay is on
let ckFrozen = false;
function ckFreeze(on){
  // the browser's own scroll anchoring is off meanwhile: it moved the page after this correction (11 px at a time)
  // held: the page, the gauges and the block above the slider (ladder, chart, gauges)
  const v = $("cockpitView"), sc = v.closest("main"), held = [v, $("ckGau"), v.querySelector(".ck-main")].filter(Boolean);
  if(on && !ckFrozen){ ckFrozen = true; held.forEach(e => e.style.minHeight = e.offsetHeight + "px"); if(sc) sc.classList.add("ck-noanchor"); }
  else if(!on && ckFrozen){ ckFrozen = false; held.forEach(e => e.style.minHeight = ""); if(sc) sc.classList.remove("ck-noanchor"); }
}
function renderCockpit(){
  const rp = $("ckRp"), keep = rp && (ckReplay != null || document.activeElement === rp), y0 = keep ? rp.getBoundingClientRect().top : 0;
  ckFreeze(ckReplay != null);
  ckRender();
  // while frozen the block above the slider only grows: the scroll follows a growth, but nothing can follow a shrink at
  // the page's top (900 px wide it went 1416 to 1306 px in a replay: owner, 19 Dec 2026), so it keeps its tallest height
  const m = ckFrozen && $("cockpitView").querySelector(".ck-main"); if(m) m.style.minHeight = m.offsetHeight + "px";
  const rp2 = $("ckRp"), sc = rp2 && rp2.closest("main");
  if(keep && rp2 && sc){
    const d = rp2.getBoundingClientRect().top - y0; if(Math.abs(d) >= 0.5) sc.scrollTop += d;
    // at the page's end there may be no room left to scroll: the frozen page grows by what is missing, then scrolls
    const left = rp2.getBoundingClientRect().top - y0, v = $("cockpitView");
    if(left >= 0.5 && ckFrozen){ v.style.minHeight = (parseFloat(v.style.minHeight) || v.offsetHeight) + Math.ceil(left) + "px"; sc.scrollTop += left; }
  }
}
// the day's expected range: the session's one move either side of the close it is priced from, and a warning when price is outside it.
// A replayed time has its own σ but no saved centre, so it shows the size alone
function ckRangeHtml(k){
  const em = k.M && (k.M.extras || {}).expected_move || {}, c = em.anchor_fut ?? em.anchor, d = k.sigma, live = ckReplay == null && c != null;
  if(d == null) return `<div class="ck-ro"><span class="eyebrow">Expected range</span><b class="ck-big dim">-</b><span class="ck-tag">unavailable: no expected move in this calculation</span></div>`;
  const z = live && k.price != null ? (k.price - c) / d : null;
  return `<div class="ck-ro"><span class="eyebrow">Expected range${k.win ? "" : " today"}</span><b class="ck-big">${live ? `${num(c - d, 0)}–${num(c + d, 0)}` : "±" + num(d, 0)}</b><span class="ck-tag">${live ? `±${num(d, 0)}${em.anchor_label ? " from the " + esc(em.anchor_label) : ""}` : ""}${k.win ? " · " + esc(k.win) : ""}${
    z != null && Math.abs(z) > 1 ? ` · <b class="c-warn">price is outside it</b>` : ""}</span></div>`;
}
const CK_ETF = {NQ: "QQQ", ES: "SPY"};
const CK_LIVE_TIP = Object.fromEntries([["NQ", "NDX"], ["ES", "SPX"]].map(([m, i]) => [m, `${CK_ETF[m]}'s live price, scaled to ${m} by the newest free ${m} minutes (about 10 minutes old). While there are none: the price ${i} options gave the latest calculation, moved by ${CK_ETF[m]}. Seconds old; Data health says how far it was from ${m}'s own bars.`]));
// between two drawings only the price's own texts and its mark on the map change (every 2 s): nothing else is drawn again,
// unless the price is now on the other side of a level, zero gamma or the expected range's edge, or a level turned near (ckSide)
const ckSide = k => { const rows = ckLadder(ckLevels(k.lv), k.price, k.sigma), em = k.M && (k.M.extras || {}).expected_move || {}, c = em.anchor_fut ?? em.anchor; return [...rows.map(r => r.p), k.zg, ...(c != null && k.sigma ? [c - k.sigma, c + k.sigma] : [])].filter(p => p != null && p <= k.price).length + rows.map(r => r.state).join(); };
let ckSideWas = null;
function ckTick(){
  if(document.hidden || !data) return;
  const put = (id, sel, x) => $(id).querySelectorAll(sel).forEach(e => { if(e.textContent !== x) e.textContent = x; });
  const show = (id, m, q) => { put(id, `[data-px="${m}"]`, ckPxTxt(m, q)); put(id, `[data-pxt="${m}"]`, ckAtTxt(q)); };
  const both = id => ["NQ", "ES"].forEach(m => { const q = ckLive(m); if(q) show(id, m, q); });
  both("ticker");                                             // on every page
  if(page !== "cockpit" || ckReplay != null) return;
  if(ckMode === "mc") return both("cockpitView");
  const k = ckState(); if(!k.live || k.why) return;
  CKC.grow();
  const m = ckRoomNow; if(ckSideWas !== ckSide(k) || m && (k.price < m.lo || k.price > m.hi)) return renderCockpit();
  show("cockpitView", market, {price: k.price, t: k.priceT, live: true});
  if(m){ Object.assign(m, {price: k.price, t: k.priceT}); ckRoomFill(); }
}
function ckRender(){
  ckView = ckHm && ckReplay != null ? ckAt(ckHm, ckReplay) : ckHm;
  ckRpWant(ckReplay);
  const k = ckState(), ph = k.ph;
  if(k.why){ ["ckBan", "ckLad", "ckPlan"].forEach(id => $(id).innerHTML = `<div class="expl">Unavailable: ${esc(k.why)}.</div>`); return; }
  const asof = tmET(Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof)), dayOld = ph.old && ckReplay == null ? ` (${esc(ph.old)})` : "";
  const sz = k.price != null && k.zg != null && k.sigma ? (k.price - k.zg) / k.sigma : null, zgNow = ckZgText(k.price, k.zg);
  const reg = ckReplay != null ? (k.rpOk ? k.lv.regime : "") : k.lv.regime || k.M.regime, R = {POSITIVE: ["+γ", "positive gamma", "pos"], NEGATIVE: ["−γ", "negative gamma", "neg"]}[reg] || (ckReplay != null ? ["", STATIC ? "regime not saved for past times" : reg ? "No clear regime" : "regime loading", "dim"] : ["", "No clear regime", "dim"]);
  // the touches of the open's levels, on today's 1-minute bars from the cash open, in minutes after it: all of them on the
  // ribbon (they happened), and beside a ladder level only while it still stands there (ckKept)
  let touches = {}, kept = {}, tNote = ph.open ? `first touches of the ${tmET(Date.parse(ph.open))} levels` : "first touches after the open";
  const cs = ckView && ckView._key === market ? ckView.candles : [];
  if(ph.open && (ph.key === "rth" || ph.key === "post")){
    const o = Date.parse(ph.open) / 1000, cm = (Date.parse(ph.close) - Date.parse(ph.open)) / 60000;
    const day = cs.filter(c => c[0] >= o && (c[0] - o) / 60 < cm), bars = day.map(c => [Math.floor((c[0] - o) / 60), c[2], c[3], c[4]]);
    const at0 = k.S && k.S.open ? ckLevels(k.S.open) : null;
    if(!(ckHm && ckHm._key === market) && ckHmBad !== market) tNote = "first touches loading";
    else if(!at0) tNote = `first touches unavailable: no levels saved at the ${tmET(Date.parse(ph.open))} open`;
    else if(bars.length && bars[0][0] === 0) { touches = ckTouches(bars, day[0][1], at0, k.sigma, cm); kept = ckKept(touches, at0, ckLevels(k.lv), k.sigma); }
    else tNote = "first touches unavailable: no 1-minute bar at the open";
  }
  let rows = ckLadder(ckLevels(k.lv), k.price, k.sigma, kept);
  ckSideWas = k.price != null ? ckSide(k) : null;
  const every = rows;                                     // focus shows three rows, but the next level each way comes from all of them
  if(ckMode === "focus" && k.price != null) rows = rows.filter(r => r.pts != null).sort((a, b) => Math.abs(a.pts) - Math.abs(b.pts)).slice(0, 3).sort((a, b) => b.p - a.p);
  const ev = (news && news.events || []).find(e => e.country === "USD" && e.impact === "High" && Date.parse(e.time) > Date.now());
  const cd = ev ? (m => m >= 1440 ? `${Math.floor(m / 1440)}d ${Math.floor(m % 1440 / 60)}h` : `${Math.floor(m / 60)}h ${m % 60}m`)(Math.round((Date.parse(ev.time) - Date.now()) / 60000)) : null;
  // the banner: regime, σ to ZG, price, the state, the next high-impact US release; then the room to the next level
  // each way. The session's trading and zero-gamma crossings count from the current futures session's start, found in the
  // candles (hmSessions), not a fixed time
  const ok = ckView && ckView._key === market && ckView.candles.length, wait = !(ckHm && ckHm._key === market) && ckHmBad !== market;
  // a replayed view needs only its bar times and session starts here (the chart draws the whole day under a curtain)
  if(ok && !ckView._starts){ if(ckView === ckHm) hmPrep(ckView); else { ckView._times = ckView.candles.map(c => c[0]); ckView._starts = hmSessions(ckView._times).starts; } }
  const from = ok && ckView._starts && ckView._starts.length ? ckView._times[ckView._starts[ckView._starts.length - 1]] : null;
  const line = ok && from != null ? ckRegimeLine(ckView.candles, ckView.columns, ckView.factor, ckView.offset, k.sigma, 60, from, Date.now() / 1000) : [];
  if(k.pricePass && sz != null && line.length && k.priceT / 1000 > line[line.length - 1][0]) line.push([k.priceT / 1000, sz]);      // the reading beside it
  $("ckBan").innerHTML = `<div class="ck-nums"><div class="ck-ro ck-reg"><span class="eyebrow">Regime (model)</span><b class="ck-big ${R[2]}">${R[0]} ${R[1]}</b><span class="ck-tag">${ckReplay == null && regWhy(k.s.regime_vote, k.s.etf) ? esc(regWhy(k.s.regime_vote, k.s.etf)) + " · " : ""}as of ${esc(asof)} ET${dayOld}</span></div>
    <div class="ck-ro"><span class="eyebrow">Zero gamma</span><b class="ck-big">${zgNow[0]}</b><span class="ck-tag">${zgNow[1]}</span></div>
    ${ckRangeHtml(k)}
    <div class="ck-ro"><span class="eyebrow">${esc(market)} futures</span><b class="ck-big" data-px="${market}">${k.price != null ? ckPxTxt(market, k) : "-"}</b><span class="ck-tag"${k.live ? ` title="${esc(CK_LIVE_TIP[market])}"` : ""}>${k.priceT ? `${esc(k.priceSrc)} · <span data-pxt="${market}">${esc(ckAtTxt({t: k.priceT, live: k.live}))}</span> ET` : "unavailable: the 1-minute bars have not loaded"}</span></div>
    <div class="ck-ro"><span class="eyebrow">Session</span><b class="ck-mid">${esc(ph.label)}</b>${ph.early && ph.key !== "post" ? `<span class="ck-tag c-warn">Early close today, ${esc(ph.early)} ET</span>` : ""}${ph.roll ? `<span class="ck-tag c-warn">Roll week: two contracts trade</span>` : ""}</div>
    <div class="ck-ro ck-ev"><span class="eyebrow">Next high-impact US</span><b class="ck-big ${ev ? "c-warn" : "dim"}">${cd || (news && news.fetched_at ? "none ahead" : "unavailable")}</b><span class="ck-tag">${ev ? `${esc(ev.title)} · ${esc(tmET(Date.parse(ev.time)))} ET` : news && news.fetched_at ? "in the loaded calendar" : "calendar unavailable"}</span></div></div>
    ${ckRoomHtml(every, k, line, from, wait)}`;
  ckRoomFill();
  // the field ladder
  const col = ckView && ckView.columns && ckView.columns[ckView.columns.length - 1];
  const gAt = p => col && ckView.factor ? col.v[Math.round(((p - ckView.offset) / ckView.factor - col.base) / col.w)] ?? 0 : 0;
  const mx = Math.max(1e-9, ...rows.map(r => Math.abs(gAt(r.p))));
  const pcol = ckView && ckView.columns && ckView.columns[ckView.columns.length - 2], fresh = col && ckReplay == null && col.t !== ckPulseT && ckPulseT != null && !REDUCED;
  const gPrev = p => pcol ? pcol.v[Math.round(((p - ckView.offset) / ckView.factor - pcol.base) / pcol.w)] ?? 0 : 0;
  if(ckReplay == null) ckPulseT = col ? col.t : ckPulseT;
  const all = k.price != null ? [...rows, {price: true, p: k.price}].sort((a, b) => b.p - a.p) : rows;
  const thin = ckReplay == null ? thinLevels(k.M) : {};     // the latest pass only: a replay has no strengths
  const bands = ckReplay == null ? ckBandsOf(k) : null;      // the bands are the latest pass only, never a past time
  $("ckLad").innerHTML = all.map((r, i) => {
    const gap = i && col ? (() => { const a = all[i - 1].p, b = r.p; let sum = 0; col.v.forEach((x, j) => { const p = (col.base + j * col.w) * ckView.factor + ckView.offset; if(p < a && p >= b) sum += x; });
      return `<i class="ck-gap ${sum >= 0 ? "pos" : "neg"} g${Math.min(4, Math.round(Math.abs(sum) / mx * 2))}" title="net gamma between: ${esc(money(sum * 1e6))} per 1%"></i>`; })() : "";
    if(r.price) return gap + `<div class="ck-row ck-px"><span class="ck-n">${esc(market)}</span><span class="ck-d">${k.priceT ? `<span data-pxt="${market}">${esc(ckAtTxt({t: k.priceT, live: k.live}))}</span> ET` : ""}</span><b class="ck-p" data-px="${market}">${ckPxTxt(market, k)}</b></div>`;
    const g = gAt(r.p), wd = Math.max(3, Math.abs(g) / mx * 100);
    const grew = fresh && Math.abs(g) > Math.abs(gPrev(r.p)) * 1.1 && Math.abs(g) > 0;
    return gap + `<div class="ck-row ${r.state}${grew ? " moved" : ""}"${grew ? ` title="gamma here grew since the previous snapshot"` : ""}><span class="ck-n">${r.names.map(n => `<b class="${/^C/.test(n) ? "c-pos" : /^P/.test(n) ? "c-neg" : ""}">${esc(n)}</b>`).join(" · ")}</span><span class="ck-mid2"><svg class="ck-bar" viewBox="0 0 100 4" preserveAspectRatio="none"><rect width="${wd.toFixed(1)}" height="4" rx="2" class="${g >= 0 ? "pos" : "neg"}"/></svg>
      <span class="ck-d">${r.broke != null ? `broke ${esc(tmET(Date.parse(ph.open) + r.broke * 60000))} ET ` : ""}${r.names.every(n => thin[n]) ? `<span title="${esc(r.names.map(n => thinTip(n, thin[n])).join(" "))}">thin</span>` : ""}</span>${ckBandLine(bands, r, k.sigma)}</span><b class="ck-p">${num(r.p, 0)}</b></div>`;
  }).join("") || `<div class="expl">No levels in this reading.</div>`;
  $("ckLadSub").classList.toggle("c-warn", ckReplay != null && !!k.rpOld);
  $("ckLadSub").textContent = ckReplay != null ? `replay at ${tmET(ckReplay * 1000)} ET · ${k.rpOk ? `${k.rpHeld ? "loading; meanwhile the " : ""}levels of the snapshot saved ${asof} ET, ${k.rpOld ? k.rpOld + "; nothing was saved in between" : Math.round((ckReplay * 1000 - Date.parse(ckRpLv.asof)) / 60000) + " min before"}`
      : STATIC ? "zero gamma and the walls only: the public site keeps no other levels for past times"
      : ckRpLv && ckRpLv.t === ckReplay && ckRpLv.market === market && ckRpLv.unavailable ? "levels unavailable: " + ckRpLv.unavailable : "loading the levels saved by then"}` : `as of ${asof} ET${ph.old ? ` (${ph.old})` : ph.key === "pre" || /^first touches of/.test(tNote) ? "" : ` · ${tNote}`}`;
  $("ckLadSub").title = ckReplay == null && ph.key !== "pre" ? `${tNote}, from delayed 1-minute bars` : "";
  // the plan: frozen at the open (the one the track record grades), else the pre-open reading
  const fr = ph.plan === "frozen" && k.S.open, P = fr ? k.S.open : k.lv, F = P.flip ?? P.ZG ?? k.lv.ZG, here = planHere(k.price, P.C1, P.P1, F);
  const p0 = x => x == null ? "-" : num(x, 0);
  // the outer zones' edges are C1 and P1, or the flip when C1 sits below it (P1 above it), as the Levels plan has them:
  // "Below P1" with P1 above the flip overlapped the flip-C1 zone (sweep, 14 Dec 2026); zero gamma is named as itself
  const [hiE, loE] = planEdges(P.C1, P.P1, F), fl = P.flip != null ? "Flip" : "ZG", g0 = P.flip != null ? "0DTE " : "";
  const zones = [[P.C1 != null, "above", `Above ${hiE === P.C1 ? "C1" : fl} ${p0(hiE)}`, `${F != null ? `positive ${g0}gamma, ` : ""}past C1`],
    [P.C1 != null && F != null && P.C1 > F, "upper", `${fl} ${p0(F)} – C1 ${p0(P.C1)}`, `positive ${g0}gamma: modeled hedging leans against moves`],
    [P.P1 != null && F != null && P.P1 < F, "lower", `P1 ${p0(P.P1)} – ${fl} ${p0(F)}`, `negative ${g0}gamma: modeled hedging follows moves`],
    [P.P1 != null, "below", `Below ${loE === P.P1 ? "P1" : fl} ${p0(loE)}`, `${F != null ? `negative ${g0}gamma, ` : ""}past P1`]].filter(z => z[0]);
  $("ckPlan").innerHTML = `<div class="head"><h2>${ph.old ? `Plan from ${esc(ph.old)}` : fr ? "Plan · frozen at the open" : ph.plan === "pre" ? `Plan · ${esc(ph.label.split(" · ")[1] || "")}` : "Plan"}</h2>
      <span class="sub">${fr ? `calculated ${tmET(Date.parse(k.S.open.asof))} ET, the levels the Alpha Ledger grades` : `latest reading, ${asof} ET`}</span></div>
    <div class="ck-zones">${zones.map(z => `<div class="${z[1] === here ? "here" : ""}"><b>${esc(z[2])}</b><span>${esc(z[3])}${z[1] === here ? ` · <em>price ${ph.key === "post" || ph.old ? "was" : "is"} here</em>` : ""}</span></div>`).join("") || `<div class="expl">No zones: this reading has no C1 / P1.</div>`}</div>`;
  // replay badge, gauges, the ribbon, what changed, mission control
  $("ckBadge").hidden = ckReplay == null; if(ckReplay != null) $("ckBadge").textContent = `REPLAY · ${tmET(ckReplay * 1000)} ET`;
  $("ckGau").innerHTML = ckReplay != null ? `<div class="expl">Gauges show the latest calculation; they are not saved for past times.</div>`
    : ckGauges(k.s).map(g => ckGaugeHtml(g)).join("") + ckVixGauge();
  $("ckGauSub").textContent = ckReplay == null ? `as of ${asof} ET${ph.old ? ` (${ph.old})` : ""}` : "";
  let fullFrom = null;                                     // the ribbon spans the whole session so far, even during a replay
  if(ckHm && ckHm._key === market && ckHm.candles.length){ if(!ckHm._starts) hmPrep(ckHm); fullFrom = ckHm._times[ckHm._starts[ckHm._starts.length - 1]]; }
  // the ribbon and the slider end at ckRibEnd; during a replay at the end they had when it started, so the thumb stays put
  const end = ckReplay != null && ckRpEnd != null ? ckRpEnd
    : (ckRpEnd = ckRibEnd(Date.now() / 1000, stateAt(Date.now()), ckHm && ckHm._key === market && ckHm.candles.length ? ckHm.candles[ckHm.candles.length - 1][0] : null));
  if(document.activeElement !== $("ckRp")) $("ckRib").innerHTML = ckRibbon(fullFrom, Math.max(end, ph.close ? Date.parse(ph.close) / 1000 : 0), end, (news && news.events || []).filter(e => e.country === "USD" && e.impact === "High"), touches, ph.open, line, wait,
    {bars: ckHm && ckHm._key === market && fullFrom != null ? ckHm.candles.filter(c => c[0] >= fullFrom) : [], open: k.S && k.S.open ? ckLevels(k.S.open) : [], close: ph.close, moves: k.S && chgFold(k.S.changes || [])});
  ckWire();
  const chg = ckReplay != null && k.S ? {changes: (k.S.changes || []).filter(c => Date.parse(c.t) / 1000 <= ckReplay)} : k.S;
  $("ckChg").innerHTML = ckChanges(chg);
  $("ckClk").innerHTML = ckClock(ckReplay != null ? null : k.M && k.M.clock, ckReplay != null);
  if(ckMode === "mc") $("ckMc").innerHTML = ckMission();
  // the chart, with a σ grid from the price and today's levels
  $("ckChSub").textContent = ckView && ckView._key === market ? hmAsOf(ckView, "1m", ckReplay == null, ckEst(ckHm).length ? `, then estimated from ${CK_ETF[market]} (faded)` : "") : "";
  if(ckHm && ckHm._key === market && window.LightweightCharts){
    if(!ckHm.candles.length && !ckHm.columns.length){ $("ckMsg").textContent = "No candles or GEX history yet."; $("ckMsg").hidden = false; return; }
    // the chart keeps the whole day's data and its zoom; a replay only moves the curtain over what came after it, so
    // dragging the ribbon redraws nothing heavy (owner, 11 Dec 2026: the chart lagged and jumped while dragging)
    if(!ckDrag){ $("ckMsg").hidden = true; hmPrep(ckHm); CKC.draw(); CKC.update(); }
    const se = CKC.series;
    ckCurtainAt(ckReplay);
    // the live price is not shown on a past time, nor does a later bar set the price axis (the provider reads the replay
    // time when the chart asks; the library ignores an undefined option, so it is never unset, it returns its own range live)
    se.applyOptions({priceLineVisible: ckReplay == null, lastValueVisible: ckReplay == null,
      autoscaleInfoProvider: own => ckReplay == null ? own() : ckRange(ckReplay)});
    if(CKC.vwSeries) CKC.vwSeries.applyOptions({lastValueVisible: ckReplay == null, autoscaleInfoProvider: own => ckReplay == null ? own() : null});
    // the last draw's level lines go before this draw's: 12 Dec 2026 this line sat inside the comment above, every
    // refresh added a full set and the price axis filled with P1 / P2 tags (owner, 13 Dec 2026)
    ckLines.forEach(l => se.removePriceLine(l)); ckLines = [];
    if(k.price != null && k.sigma) for(const q of [-2, -1, 1, 2]) ckLines.push(se.createPriceLine({price: k.price + q * k.sigma, color: `rgba(${cssVar("--fg-rgb")},.10)`, lineWidth: 1, lineStyle: 3, axisLabelVisible: false, title: ""}));
    for(const r of rows) if(r.sig == null || Math.abs(r.sig) <= 3) ckLines.push(se.createPriceLine({price: r.p, color: lcVar(r.names.some(n => /^(C|CW)/.test(n)) ? "--pos" : r.names.some(n => /^(P|PW)/.test(n)) ? "--neg" : "--zg"), lineWidth: r.state === "near" ? 2 : 1, lineStyle: r.state === "broken" ? 2 : 0, axisLabelVisible: true, title: r.names[0]}));
    ckBandStripe(bands, rows);
  }
}
// the next level each way by price, and a price map of today. A price within the first-touch
// distance of a level is at it, so the next one each way counts. The map spans today's expected range (one move each way
// of the price without one), what has traded and the next levels within two moves
function ckRoom(rows, price, sigma, range, traded){
  const tol = CK_TOUCH * sigma, lv = rows.filter(r => r.pts != null).sort((a, b) => a.p - b.p);
  const up = lv.filter(r => r.pts > tol), dn = lv.filter(r => r.pts < -tol).reverse(), at = lv.filter(r => Math.abs(r.pts) <= tol);
  const xs = [price, ...(range || [price - sigma, price + sigma]), ...(traded || []), ...[up[0], dn[0]].filter(r => r && Math.abs(r.pts) <= CK_FAR * sigma).map(r => r.p)];
  const lo = Math.min(...xs), hi = Math.max(...xs), m = (hi - lo) * 0.03;
  return {up, dn, at, lo: lo - m, hi: hi + m, marks: lv.filter(r => r.p >= lo && r.p <= hi)};
}
// where each level's name goes on a map `width` pixels wide: over the bar, else under it (always when the price's line at
// pxX would cross it), else it joins the nearest name before it. marks come lowest price first; [{x (px, the middle), row, rows}]
function ckPlace(marks, lo, hi, width, wide, pxX){
  const out = [], end = [-1e9, -1e9], last = [null, null];
  for(const r of marks){
    const w = wide(r), x = Math.min(width - w / 2, Math.max(w / 2, (r.p - lo) / (hi - lo) * width));
    const row = x - w / 2 >= end[0] && !(Math.abs(x - pxX) < w / 2) ? 0 : x - w / 2 >= end[1] ? 1 : -1;
    if(row < 0){                                          // the joined name is wider: it moves right and pushes the next one on
      const o = !last[0] || last[1] && last[1].x > last[0].x ? last[1] : last[0]; o.rows.push(r);
      const j = wide({name: o.rows.map(q => q.name).join(" · "), p: r.p});
      o.x = Math.max(o.left + j / 2, Math.min(width - j / 2, Math.max(o.x, j / 2))); end[o.row] = o.x + j / 2; continue; }
    out.push(last[row] = {x, row, rows: [r], left: Math.max(0, end[row])}); end[row] = x + w / 2;
  }
  return out;
}
// the stretch of the session no candle covers (24 Dec 2026: Yahoo's ended at 11:58 PM ET), in words; "" when there is none
function ckHole(real, est){
  if(!real.length) return "";
  const end = real[real.length - 1][0] + 60, at = t => esc(tmET(t * 1000));
  if(est.length) return est[0][0] - end > 180 ? `, but no candles from ${at(end)} to ${at(est[0][0])} ET` : "";
  return ckReplay == null && overAge(end * 1000, "candles") ? `, but no candles after ${at(end)} ET` : "";
}
const ckNames = r => r.names.map(n => `<b class="${/^C/.test(n) ? "c-pos" : /^P/.test(n) ? "c-neg" : ""}">${esc(n)}</b>`).join(" · ");
let ckRoomNow = null;
// the field: one snapshot's modeled net gamma by price, the heat map's own rows (each mapped with the ratio saved with it), cut to
// lo..hi. {bars: [{a, b: its edges, v: $M per 1% move}], max: the largest, sign ignored}
function ckField(col, factor, offset, lo, hi){
  const f = col && col.f || factor, o = col && col.f ? col.o || 0 : offset || 0, bars = [];
  if(!col || !f) return {bars, max: 0};
  col.v.forEach((v, j) => { const c = (col.base + j * col.w) * f + o, h = col.w * f / 2; if(v && c + h > lo && c - h < hi) bars.push({j, a: Math.max(lo, c - h), b: Math.min(hi, c + h), v}); });
  return {bars, max: Math.max(0, ...bars.map(x => Math.abs(x.v)))};
}
// drawn on one canvas kept across renders, so a new snapshot glides from the heights shown to its own (--t-slow, 0 with reduced
// motion); while the replay slider is dragged each frame is its own snapshot and nothing glides
const ckFld = {cv: null, key: "", h: new Map(), raf: 0};
function ckFieldDraw(el, m){
  const F = m.field, cv = ckFld.cv || (ckFld.cv = Object.assign(document.createElement("canvas"), {className: "fld"}));
  cancelAnimationFrame(ckFld.raf); el.prepend(cv);
  const W = el.clientWidth || 800, HT = cv.clientHeight || 100, R = window.devicePixelRatio || 1, g = cv.getContext("2d");
  cv.width = Math.round(W * R); cv.height = Math.round(HT * R);
  const X = p => (p - m.lo) / (m.hi - m.lo) * W, tone = {pos: cssVar("--pos"), neg: cssVar("--neg")}, a = (c, x) => c + Math.round(x * 255).toString(16).padStart(2, "0");
  const to = new Map(F.bars.map(b => [b.j, b.v / F.max])), key = market + "|" + F.id, was = ckFld.key === key ? new Map(ckFld.h) : to, ms = ckDrag ? 0 : parseFloat(cssVar("--t-slow")) || 0;
  ckFld.key = key; ckFld.h = to;
  const paint = q => { g.setTransform(R, 0, 0, R, 0, 0); g.clearRect(0, 0, W, HT);
    for(const b of F.bars){
      const h0 = was.get(b.j) || 0, h = h0 + (to.get(b.j) - h0) * q, x0 = X(b.a), w = X(b.b) - x0, gap = w > 8 ? 3 : 1, y = HT - Math.max(1.5, Math.abs(h) * (HT - 2)), c = tone[h < 0 ? "neg" : "pos"];
      const mid = (b.a + b.b) / 2, k = !m.range || mid >= m.range[0] && mid <= m.range[1] ? 1 : 0.42;          // what lies outside the expected range steps back
      const gr = g.createLinearGradient(0, y, 0, HT); gr.addColorStop(0, a(c, 0.75 * k)); gr.addColorStop(1, a(c, 0.12 * k));
      g.fillStyle = gr; g.fillRect(x0 + gap / 2, y, w - gap, HT - y); g.fillStyle = a(c, k); g.fillRect(x0 + gap / 2, y, w - gap, 1.5);
    } };
  if(!ms || [...to].every(([j, h]) => Math.abs((was.get(j) || 0) - h) < 0.002)) return paint(1);
  const t0 = performance.now(), step = t => { const q = Math.min(1, Math.max(0, (t - t0) / ms)); paint(1 - (1 - q) ** 3); if(q < 1) ckFld.raf = requestAnimationFrame(step); };
  paint(0); ckFld.raf = requestAnimationFrame(step);
}
function ckRoomHtml(rows, k, line, from, loading){
  ckRoomNow = null;
  if(k.price == null || !k.sigma) return `<div class="ck-wide expl">Next levels unavailable: ${k.price == null ? "no price yet" : "no expected move in this calculation"}.</div>`;
  const em = k.M && (k.M.extras || {}).expected_move || {}, c = ckReplay == null ? em.anchor_fut ?? em.anchor : null, range = c != null ? [c - k.sigma, c + k.sigma] : null;
  const real = from != null && !loading ? ckView.candles.filter(x => x[0] >= from) : [], est = real.length ? ckEst(ckHm) : [], cs = [...real, ...est];
  const hole = ckHole(real, est);
  const traded = cs.length ? [Math.min(...cs.map(x => x[3])), Math.max(...cs.map(x => x[2]))] : null;
  const m = ckRoomNow = {...ckRoom(rows, k.price, k.sigma, range, traded), price: k.price, t: k.priceT, range, traded, zg: k.zg};
  const V = ckView && ckView._key === market ? ckView : null, col = V && V.columns[V.columns.length - 1];
  m.field = {...ckField(col, V && V.factor, V && V.offset, m.lo, m.hi), t: col ? col.t : null, id: col ? col.w : 0};
  const side = (xs, word) => { const [a, b] = xs;
    return `<div class="ck-ro ck-side ${word}"><span class="eyebrow">Next level ${word}</span><b class="ck-big${a ? "" : " dim"}">${a ? num(a.p, 0) : "none"}</b><span class="ck-tag">${
      a ? ckNames(a) : `every level is ${word === "above" ? "below" : "above"} the price`}</span>${b ? `<span class="ck-tag">then ${num(b.p, 0)} · ${ckNames(b)}</span>` : ""}</div>`; };
  const flips = line.filter((x, i) => i && Math.sign(x[1]) !== Math.sign(line[i - 1][1]) && x[1] !== 0), since = from != null ? `since ${esc(tmET(from * 1000))} ET` : "";
  const say = [m.field.max > 0 ? `<span><i class="sw ck-sw-f"></i>modeled gamma</span>` : "",
    range ? `<span><i class="sw ck-sw-em"></i>expected range</span>` : "",
    loading ? "<span>loading the 1-minute bars</span>" : traded ? `<span><i class="sw ck-sw-tr"></i>traded ${num(traded[0], 0)}–${num(traded[1], 0)} ${since}${hole}</span>` : "<span>traded range unavailable: no 1-minute bars</span>",
    loading ? "" : line.length < 2 ? "<span>zero-gamma crossings unavailable: fewer than two readings</span>"
      : flips.length ? `<span title="${line.length} readings">crossed zero gamma ${flips.length}×, last ${esc(tmET(flips[flips.length - 1][0] * 1000))} ET</span>` : ""];
  const tell = r => r ? `${r.name} ${num(r.p, 0)}` : "none";
  return `<div class="ck-wide ck-room">${side(m.dn, "below")}<div class="ck-mapw"><div class="ck-map" id="ckMap" role="img" aria-label="${esc(`${market} ${num(k.price, 0)}. Next level above: ${tell(m.up[0])}. Next level below: ${tell(m.dn[0])}.`)}"></div><div class="ck-tag ck-say">${say.join("")}</div></div>${side(m.up, "above")}</div>`;
}
// the map is drawn at its real width, so its names never overlap
function ckRoomFill(){
  const el = $("ckMap"), m = ckRoomNow;
  if(!el || !m) return;
  const W = el.clientWidth || 800, X = p => ((p - m.lo) / (m.hi - m.lo) * 100).toFixed(2) + "%", w = (a, b) => ((b - a) / (m.hi - m.lo) * 100).toFixed(2) + "%";
  const fs = parseFloat(getComputedStyle(el).fontSize) || 11, wide = r => Math.max(r.name.length, num(r.p, 0).length) * fs * 0.66 + 10;
  const tone = r => r.names.some(n => /^C/.test(n)) ? "pos" : r.names.some(n => /^P/.test(n)) ? "neg" : "zg";
  const px = `${market} ${num(m.price, 0)}${m.t ? ` · ${tmET(m.t)}` : ""}${m.at.length ? ` · at ${m.at.map(r => r.name).join(" · ")}` : ""}`, half = px.length * fs * 0.33 + 4;
  const pxX = Math.min(W - half, Math.max(half, (m.price - m.lo) / (m.hi - m.lo) * W));
  // the ground: blue where the price would be above zero gamma, orange below it
  const z = m.zg == null ? null : Math.min(m.hi, Math.max(m.lo, m.zg));
  el.innerHTML = `${z == null ? `<i class="bed"></i>` : `<i class="bed neg" style="width:${w(m.lo, z)}"></i><i class="bed pos" style="left:${X(z)};width:${w(z, m.hi)}"></i>`}${m.range ? `<i class="em" style="left:${X(m.range[0])};width:${w(...m.range)}"></i>` : ""}${m.traded ? `<i class="tr" style="left:${X(m.traded[0])};width:${w(...m.traded)}"></i>` : ""}`
    + m.marks.map(r => `<i class="lv ${tone(r)}" style="left:${X(r.p)}"></i>`).join("")
    + ckPlace(m.marks, m.lo, m.hi, W, wide, (m.price - m.lo) / (m.hi - m.lo) * W).map(o => { const a = o.rows[0], b = o.rows[o.rows.length - 1];
      return `<span class="nm r${o.row}" style="left:${o.x.toFixed(1)}px">${o.rows.map(ckNames).join(" · ")}<br>${num(a.p, 0)}${b !== a ? "–" + num(b.p, 0) : ""}</span>`; }).join("")
    + `<i class="px" style="left:${X(m.price)}"></i><span class="pn" style="left:${pxX.toFixed(1)}px">${esc(px)}</span><i class="cur" hidden></i><span class="rd" hidden></span>`;
  if(m.field.max > 0) ckFieldDraw(el, m);
  // the pointer reads one bar: its prices and its gamma, in the corner kept free for it
  const cur = el.querySelector(".cur"), rd = el.querySelector(".rd");
  el.onpointermove = e => { const r = el.getBoundingClientRect(), p = m.lo + (e.clientX - r.left) / r.width * (m.hi - m.lo), b = m.field.bars.find(x => p >= x.a && p < x.b);
    cur.hidden = rd.hidden = !b; if(!b) return;
    cur.style.left = X(p); rd.classList.toggle("r", pxX < W / 2); rd.textContent = `${num(b.a, 0)}–${num(b.b, 0)}: ${money(b.v * 1e6)} of modeled gamma per 1%`; };
  el.onpointerleave = () => { cur.hidden = rd.hidden = true; };
}

// ---------- glossary: every term the site and the indicator use, searchable, by topic or A to Z
let glTopic = "All", glFocus = "";
const glKey = t => t.replace(/^[^A-Za-z0-9]+/, "").toUpperCase();
function renderGlossary(){
  const G = LIB.glossary.slice().sort((a, b) => glKey(a[0]).localeCompare(glKey(b[0])));
  const topics = ["All", ...new Set(LIB.glossary.map(g => g[3]))];
  $("glTopics").innerHTML = topics.map(k => `<button role="tab" aria-selected="${glTopic === k}" data-k="${esc(k)}">${esc(k)}</button>`).join("");
  [...$("glTopics").children].forEach(b => b.onclick = () => { glTopic = b.dataset.k; renderGlossary(); });
  const q = $("glSearch").value.trim().toLowerCase();
  const rows = G.filter(g => (glTopic === "All" || g[3] === glTopic) && (!q || (g[0] + " " + g[1] + " " + g[4]).toLowerCase().includes(q)));
  const letters = [...new Set(rows.map(g => glKey(g[0])[0]))];
  $("glAz").innerHTML = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").map(L => letters.includes(L) ? `<button data-l="${L}">${L}</button>` : `<span>${L}</span>`).join("")
    + (letters.some(L => /[0-9]/.test(L)) ? `<button data-l="0">#</button>` : "");
  [...$("glAz").querySelectorAll("button")].forEach(b => b.onclick = () => {
    const el = document.querySelector(`#glList [data-letter="${b.dataset.l === "0" ? letters.find(L => /[0-9]/.test(L)) : b.dataset.l}"]`);
    el && el.scrollIntoView({behavior: "auto", block: "start"}); });
  let last = "";
  $("glList").innerHTML = rows.map(([t, d, lesson, topic, where]) => {
    const L = glKey(t)[0], head = L !== last ? `<div class="gl-letter" data-letter="${L}">${/[0-9]/.test(L) ? "#" : L}</div>` : "";
    last = L;
    return head + `<div class="gl-row${t === glFocus ? " focus" : ""}" id="gl-${esc(glKey(t).replace(/[^A-Z0-9]+/g, "-"))}">
      <b>${esc(t)}</b><div><span>${esc(d)}</span><em>${esc(topic)} · seen in ${esc(where)}</em></div>
      ${lesson ? `<button class="linkbtn" data-l="${esc(lesson)}">Lesson →</button>` : "<i></i>"}</div>`;
  }).join("") || `<div class="expl">No term matches "${esc(q)}".</div>`;
  [...$("glList").querySelectorAll("[data-l]")].forEach(b => b.onclick = () => openLesson(b.dataset.l));
  $("glSub").textContent = `${rows.length} of ${G.length} terms`;
  if(glFocus){ const el = $("gl-" + glKey(glFocus).replace(/[^A-Z0-9]+/g, "-")); glFocus = ""; el && setTimeout(() => el.scrollIntoView({behavior: "auto", block: "center"}), 30); }
}
// open the glossary on one term (from the Explain drawer)
function openGlossary(term){ if(EMBED){ if(TILE) TILE.glossary(term); return; } glTopic = "All"; $("glSearch").value = ""; glFocus = term; closeExplain(); if(page === "glossary") renderGlossary(); else setPage("glossary"); }
$("glSearch").addEventListener("input", renderGlossary);
// glossary terms named in a piece of help text (the part before " (" or " /", whole words), for the Explain drawer
function glTermsIn(text){
  const low = " " + text.toLowerCase().replace(/<[^>]+>/g, " ") + " ";
  return LIB.glossary.filter(([t]) => { const n = t.split(/ \(| \//)[0].toLowerCase(); return n.length > 2 && new RegExp("[^a-z0-9]" + n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "[^a-z0-9]").test(low); }).map(g => g[0]).slice(0, 10);
}

// =====================================================================================================
// Sandbox (owner, 19 Dec 2026): your own terminal. Any card from any page, NQ and ES side by side, in a grid you
// arrange. Each tile is this page in embed mode (?embed=<card>&m=), so it is the same card, with the same data and
// times, as on its page. Layouts are saved in this browser (localStorage intraq.sandbox.v1) and move as text.
// =====================================================================================================
// ---------- Sandbox: the layout rules (no page here: tests/test_sandbox.py runs them in node)
const SBX_KEY = "intraq.sandbox.v1", SBX_MAX = 16, SBX_COLS = 12, SBX_ROW = 32, SBX_GAP = 12, SBX_STRIP = 30, SBX_NAMES = 20;
const SBX_NOT = /^(settings|library|glossary|indicator|sandbox)\.|^cockpit\.both$/;   // the site's own controls and reading, and a card that is both markets already
const SBX_NO_M = ["news", "briefings", "health"];                                   // pages with no market of their own
const sbxInt = (x, lo, hi, d) => { const n = Math.round(Number(x)); return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : d; };
// a layout name: printable, up to 24 characters; "__proto__" would replace the layouts object's prototype, so it is no name
const sbxName = n => { const s = String(n ?? "").replace(/[\u0000-\u001f<>"]/g, "").trim().slice(0, 24); return s === "__proto__" ? "" : s; };
const sbxHas = (o, k) => Object.prototype.hasOwnProperty.call(o, k);     // a layout of that name (not "toString" and the like)
const sbxId = t => t.card + "|" + t.m;
// a saved or pasted layout, checked: cards this site has, a market where the page has one, sizes on the grid, each
// card and market once, at most SBX_MAX tiles. What does not pass is left out and named.
function sbxClean(list, known){
  const tiles = [], bad = [], seen = new Set();
  for(const raw of Array.isArray(list) ? list : []){
    const t = raw && typeof raw === "object" ? raw : {}, was = String(t.card || ""), card = sbxHas(SBX_NOW, was) ? SBX_NOW[was] : was, free = SBX_NO_M.includes(card.split(".")[0]);
    const m = free ? null : t.m === "NQ" || t.m === "ES" ? t.m : null, id = card + "|" + m;
    if(!known.has(card) || SBX_NOT.test(card) || (!free && !m) || seen.has(id) || tiles.length >= SBX_MAX){ bad.push(card || "?"); continue; }
    seen.add(id);
    tiles.push(Object.assign({card, m, w: sbxInt(t.w, 2, SBX_COLS, 6), h: sbxInt(t.h, 3, 40, 8)}, t.fit === true ? {fit: true} : {}, t.fixed === true ? {fixed: true} : {}));
  }
  return {tiles, bad};
}
// the templates: one market, or both side by side. Heights in rows, measured at 1366 px (19 Dec 2026); each tile fits
// its card once on the first visit (fit), so they suit the screen they open on. The calendar is a list: it keeps its
// height and scrolls (fixed, as if sized by hand).
const sbxRowsOf = (m, rows) => rows.map(([card, w, h, fit = true]) => Object.assign({card, m: SBX_NO_M.includes(card.split(".")[0]) ? null : m, w, h}, fit ? {fit} : {fixed: true}));
const sbxPair = (card, w, h) => sbxRowsOf("NQ", [[card, w, h]]).concat(sbxRowsOf("ES", [[card, w, h]]));
const SBX_ONE = [["cockpit.banner", 12, 9], ["levels.plan", 6, 18], ["levels.level-map", 6, 13], ["bias.verdict", 6, 10], ["cockpit.gauges", 6, 8],
  ["ladder.key-levels", 6, 17], ["quant.odds", 6, 12], ["news.calendar", 12, 10, false]];
const SBX_TPL = {"NQ": sbxRowsOf("NQ", SBX_ONE), "ES": sbxRowsOf("ES", SBX_ONE),
  "NQ + ES": [...sbxPair("cockpit.banner", 6, 13), ...sbxPair("levels.level-map", 6, 13), ...sbxPair("levels.plan", 6, 18), ...sbxPair("bias.verdict", 6, 10),
    ...sbxPair("quant.odds", 6, 12), ...sbxRowsOf(null, [["news.calendar", 12, 10, false]])]};
// the saved state: the templates always there (first), then the layouts made here; a broken save falls back to them
// cards that became one (21 Dec 2026): a tile saved under the old name opens the new card
const SBX_NOW = {"track.tradier": "track.sources", "track.smile": "track.sources", "track.occ": "track.sources"};
function sbxRead(raw, known){
  let s = null; try { s = JSON.parse(raw || "null"); } catch(e){ s = null; }
  const layouts = {}, ok = !!(s && s.v === 1 && s.layouts && typeof s.layouts === "object" && !Array.isArray(s.layouts));
  for(const n of Object.keys(SBX_TPL)) layouts[n] = sbxClean(SBX_TPL[n], known).tiles;
  if(ok) for(const [k, L] of Object.entries(s.layouts)){ const n = sbxName(k); if(n && (sbxHas(layouts, n) || Object.keys(layouts).length < SBX_NAMES)) layouts[n] = sbxClean(L, known).tiles; }
  return {current: ok && typeof s.current === "string" && sbxHas(layouts, s.current) ? s.current : "NQ + ES", layouts};
}
const sbxWrite = st => JSON.stringify({v: 1, current: st.current, layouts: st.layouts});
const sbxExport = (name, tiles) => JSON.stringify({intraq: "sandbox", v: 1, name, tiles: tiles.map(({card, m, w, h}) => ({card, m, w, h}))});
function sbxImport(text, known, names){
  let j; try { j = JSON.parse(String(text || "").trim()); } catch(e){ return {error: "This is not a layout: paste the whole text that Copy as text gave you."}; }
  const list = Array.isArray(j) ? j : j && j.intraq === "sandbox" && j.v === 1 ? j.tiles : null;
  if(!Array.isArray(list)) return {error: "This is not an INTRAQ layout."};
  const {tiles, bad} = sbxClean(list, known);
  if(!tiles.length) return {error: "None of its cards is on this site."};
  const base = sbxName(Array.isArray(j) ? "" : j.name) || "Imported";
  let name = base;
  for(let i = 2; names.includes(name); i++) name = sbxName(base.slice(0, 20) + " " + i);
  return {name, tiles, bad};
}
function sbxMove(tiles, from, to){ const t = tiles.slice(), [x] = t.splice(from, 1); t.splice(Math.max(0, Math.min(t.length, to)), 0, x); return t; }
const sbxSpan = (w, gridW) => Math.min(SBX_COLS, gridW < 760 ? Math.max(6, w) : w);          // a narrow window: no tile under half the width
const sbxRows = px => sbxInt(Math.ceil((px + SBX_GAP) / (SBX_ROW + SBX_GAP)), 3, 40, 8);       // a height in px, as grid rows
// ---------- Sandbox: the page
let sbx = null, sbxEditing = false, sbxUndoT = 0, sbxPickM = "NQ", sbxAskOk = null, SBX_CARDS = [];
const sbxFrames = new Map();          // tile id -> its element, kept while the tile is in the layout (moving an iframe in the page reloads it)
// every card the picker offers, read from the page itself: its name, page, title and the first line of its help
function sbxCards(){
  const order = [...document.querySelectorAll("#pages button[data-p]")].flatMap(b => b.dataset.p === "track" ? ["track", "backtest"] : b.dataset.p), seen = new Set();   // the sidebar's order, then each page's as written
  const site = STATIC ? "hosted" : "local";       // a few cards belong to one site only (data-card-site)
  return [...document.querySelectorAll("[id$=View] [data-card]")].filter(c => !SBX_NOT.test(c.dataset.card) && (c.dataset.cardSite || site) === site)
    .sort((a, b) => order.indexOf(a.dataset.card.split(".")[0]) - order.indexOf(b.dataset.card.split(".")[0]) || a.dataset.ci - b.dataset.ci).map(c => {
    const pg = c.dataset.card.split(".")[0], h = c.querySelector("h2, .eyebrow"), hk = c.dataset.help ? c : c.querySelector("[data-help]");
    const own = h ? [...h.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join("").trim() : "";
    const help = hk && !seen.has(hk.dataset.help) && HELP[hk.dataset.help];       // a help line once, on the first card that has it
    if(help) seen.add(hk.dataset.help);
    return {card: c.dataset.card, page: pg, part: c.dataset.rc, pageName: pageName(pg) || pg, title: c.dataset.cardTitle || own || pg,
      tldr: help ? help.tldr.replace(/<[^>]+>/g, "") : "", free: SBX_NO_M.includes(pg), view: c.closest("[id$=View]").id, ci: c.dataset.ci};
  });
}
const sbxTiles = () => sbx.layouts[sbx.current];
const sbxSave = () => store.set(SBX_KEY, sbxWrite(sbx));
const sbxCard = card => SBX_CARDS.find(c => c.card === card);
const sbxLabel = t => (sbxCard(t.card) || {title: t.card}).title + (t.m ? ", " + t.m : "");
const sbxVar = k => getComputedStyle(document.documentElement).getPropertyValue(k).trim();
const sbxShift = (el, x, y) => { el.style.transform = x || y ? `translate(${x}px,${y}px)` : ""; };
function sbxOpen(){
  if(!sbx){ SBX_CARDS = sbxCards(); sbx = sbxRead(store.get(SBX_KEY, ""), new Set(SBX_CARDS.map(c => c.card))); }
  sbxDraw();
  for(const el of sbxFrames.values()){ try { const w = el.querySelector("iframe").contentWindow; if(w && w.tileWake) w.tileWake(); } catch(e){} }
}
// the tiles glide to their new places (the motion tokens: none when the system asks for less motion)
function sbxFlip(change){
  const els = [...$("sbxGrid").children], before = new Map(els.map(el => [el, el.getBoundingClientRect()]));
  change();
  const dur = parseFloat(sbxVar("--t-std")) || 0;
  if(!dur) return;
  els.forEach(el => { if(!el.isConnected || el.classList.contains("lift")) return;
    const a = before.get(el), b = el.getBoundingClientRect(), dx = a.left - b.left, dy = a.top - b.top;
    if(dx || dy) el.animate([{transform: `translate(${dx}px,${dy}px)`}, {transform: "none"}], {duration: dur, easing: sbxVar("--ease")}); });
}
function sbxPlace(){
  const gw = $("sbxGrid").clientWidth;
  sbxTiles().forEach((t, i) => { const el = sbxFrames.get(sbxId(t)); if(el){ el.dataset.i = i; el.style.gridColumn = "span " + sbxSpan(t.w, gw); el.style.gridRow = "span " + t.h; el.style.order = i; } });
}
function sbxDraw(){
  const tiles = sbxTiles(), grid = $("sbxGrid");
  $("sbxLays").innerHTML = Object.keys(sbx.layouts).map(n => `<button role="tab" aria-selected="${n === sbx.current}" data-n="${esc(n)}"${sbxHas(SBX_TPL, n) ? ' class="tpl"' : ""}>${esc(n)}<i>${sbx.layouts[n].length}</i></button>`).join("")
    + `<button class="sbx-new" id="sbxNew" type="button" title="New layout" aria-label="New layout">+</button>`;
  [...$("sbxLays").querySelectorAll("[data-n]")].forEach(b => b.onclick = () => { if(sbx.current === b.dataset.n) return; sbx.current = b.dataset.n; sbxSave(); sbxDraw(); });
  $("sbxNew").onclick = () => sbxMenu("new");
  $("sbxCount").textContent = `${tiles.length} of ${SBX_MAX} tiles`;
  $("sbxAdd").disabled = tiles.length >= SBX_MAX;
  const want = new Set(tiles.map(sbxId));
  for(const [k, el] of sbxFrames) if(!want.has(k)){ el.remove(); sbxFrames.delete(k); }
  tiles.forEach(t => { if(!sbxFrames.has(sbxId(t))){ const el = sbxTile(t); sbxFrames.set(sbxId(t), el); grid.appendChild(el); } });
  sbxPlace();
  // a frame kept from the last layout has its card's height already and reports again only if the card resizes: a
  // tile of this layout still waiting to fit fits now, and once more if the new width changes its card
  tiles.forEach(t => { const el = sbxFrames.get(sbxId(t));
    if(!t.fit || !el._ok || !el._h) return;
    if(el.classList.contains("fill")){ delete t.fit; sbxSave(); return; }
    delete t.fit; el._refit = true; sbxSetH(t, sbxRows(el._h + SBX_STRIP)); });
  $("sbxEmpty").hidden = tiles.length > 0;
  grid.classList.toggle("editing", sbxEditing);
  $("sbxEdit").setAttribute("aria-pressed", String(sbxEditing));
  $("sbxEditT").textContent = sbxEditing ? "Done" : "Edit layout";
}
// one tile: a top bar (market, when it last got data, its page) over the card itself
function sbxTile(t){
  const c = sbxCard(t.card) || {title: t.card, page: t.card.split(".")[0], pageName: t.card.split(".")[0]}, lab = sbxLabel(t);
  const el = document.createElement("div"), id = sbxId(t);
  el.className = "sbx-tile"; el.dataset.id = id;
  el.innerHTML = `<div class="sbx-strip">`
    + `<button class="sbx-grip" type="button" title="Drag to move" aria-label="Move ${esc(lab)}: arrow keys move it, Shift and arrow keys resize it, Delete removes it"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4 2.5h.01M8 2.5h.01M4 6h.01M8 6h.01M4 9.5h.01M8 9.5h.01"/></svg></button>`
    + (t.m ? `<span class="sbx-m">${t.m}</span>` : "") + `<span class="sbx-t">${esc(c.title)}</span>`
    + `<span class="sbx-at"></span><span class="spacer"></span>`
    + `<button class="sbx-b sbx-open" type="button" title="Open the ${esc(c.pageName)} page${t.m ? " for " + t.m : ""}">${esc(c.pageName)}<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4.5 3h4.5v4.5M9 3L3.5 8.5"/></svg></button>`
    + `<button class="sbx-b sbx-fit" type="button" title="Fit the height to the card" aria-label="Fit the height of ${esc(lab)}"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1.5v9M3.5 4L6 1.5 8.5 4M3.5 8L6 10.5 8.5 8"/></svg></button>`
    + `<button class="sbx-b sbx-x" type="button" title="Remove" aria-label="Remove ${esc(lab)}">×</button></div>`
    + `<div class="sbx-body"><div class="skeleton sbx-sk">Loading the card</div>`
    + `<iframe title="${esc(lab)}" loading="lazy" src="./?embed=${encodeURIComponent(t.card)}${t.m ? "&m=" + t.m : ""}"></iframe></div>`
    + `<span class="sbx-size" title="Drag to resize"></span>`;
  const tile = () => sbxTiles().find(x => sbxId(x) === id);
  el.querySelector("iframe").addEventListener("load", () => el.classList.add("ready"));
  el.querySelector(".sbx-open").onclick = () => { if(t.m && t.m !== market) setMarket(t.m); setPage(c.page, c.part); };
  el.querySelector(".sbx-fit").onclick = () => { const x = tile(); if(x && el._h){ delete x.fit; delete x.fixed; sbxSetH(x, sbxRows(el._h + SBX_STRIP)); } };
  el.querySelector(".sbx-x").onclick = () => sbxRemove(+el.dataset.i);
  el.querySelector(".sbx-strip").addEventListener("pointerdown", e => sbxDrag(e, el));
  el.querySelector(".sbx-size").addEventListener("pointerdown", e => sbxResize(e, el));
  el.querySelector(".sbx-grip").addEventListener("keydown", e => sbxGripKeys(e, el));
  return el;
}
// what a tile says (embed side: tileTell): its card's height, whether it is still loading, its last data pull
function sbxReport(frame, o){
  const el = [...sbxFrames.values()].find(x => x.querySelector("iframe") === frame); if(!el || !sbx) return;
  if(o.h) el._h = o.h;
  if(o.ok != null){ el._ok = el._ok || o.ok; const at = el.querySelector(".sbx-at"); at.textContent = o.ok ? (o.calc ? "as of " + tmET(Date.parse(o.calc)) + " ET" : o.asof ? "checked " + tmET(Date.parse(o.asof)) + " ET" : "") : "offline, retrying";
    at.title = o.ok ? (o.calc ? "When these levels were worked out (ET)." : "When this tile last asked for its data (ET), not when its numbers were worked out.") : ""; at.classList.toggle("c-warn", !o.ok); }
  // a new tile fits its card once the card has its data; after that it only grows (a part that loads later, a longer
  // list), never shrinks, until you size it yourself. Fit goes back to fitting. A card that fills its tile (the heatmap's
  // chart takes the tile's height) never fits.
  const t = sbxTiles().find(x => sbxId(x) === el.dataset.id);
  if(o.fill){ el.classList.add("fill"); if(t && t.fit){ delete t.fit; sbxSave(); } return; }
  if(!t || !el._ok || !o.h || o.busy) return;
  const h = sbxRows(o.h + SBX_STRIP);
  if(t.fit){ delete t.fit; sbxSetH(t, h); }
  else if(!t.fixed && (h > t.h || el._refit)){ el._refit = false; sbxSetH(t, h); }
}
// a tile's height from its card; the same card's NQ and ES tiles side by side keep one height (the taller), so the
// rows under them stay level
function sbxSetH(t, h){
  const L = sbxTiles(), i = L.indexOf(t), mate = [L[i - 1], L[i + 1]].find(x => x && x.card === t.card && x.m !== t.m && x.w === t.w && !x.fit && !x.fixed);
  const me = mate && sbxFrames.get(sbxId(mate)), to = Math.max(h, mate ? (me && me._h ? sbxRows(me._h + SBX_STRIP) : mate.h) : 0);
  if(to === t.h && (!mate || mate.h === to)) return;
  sbxFlip(() => { t.h = to; if(mate) mate.h = to; sbxPlace(); }); sbxSave();
}
function sbxUndo(msg, undo){
  $("sbxUndoT").textContent = msg; $("sbxUndo").hidden = false;
  $("sbxUndoB").onclick = () => { $("sbxUndo").hidden = true; clearTimeout(sbxUndoT); undo(); };
  clearTimeout(sbxUndoT); sbxUndoT = setTimeout(() => { $("sbxUndo").hidden = true; }, 8000);
}
function sbxRemove(i){
  const name = sbx.current, tiles = sbxTiles(), t = tiles[i]; if(!t) return;
  tiles.splice(i, 1); sbxSave(); sbxFlip(sbxDraw);
  sbxUndo(`Removed ${sbxLabel(t)}`, () => { const L = sbx.layouts[name];
    if(L && L.length < SBX_MAX && !L.some(x => sbxId(x) === sbxId(t))){ L.splice(Math.min(i, L.length), 0, t); sbx.current = name; sbxSave(); sbxFlip(sbxDraw); } });
}
// edit mode: drag a tile by its top bar; the others make room as it passes over them
function sbxDrag(e, el){
  if(!sbxEditing || e.button !== 0 || e.target.closest(".sbx-b")) return;
  e.preventDefault();
  const grid = $("sbxGrid"), area = document.querySelector(".area"), strip = e.currentTarget, r0 = el.getBoundingClientRect();
  const ox = e.clientX - r0.left, oy = e.clientY - r0.top;
  let tx = 0, ty = 0, lx = e.clientX, ly = e.clientY, cool = 0;
  grid.classList.add("dragging"); el.classList.add("lift"); strip.setPointerCapture(e.pointerId);
  const follow = () => { const r = el.getBoundingClientRect(); tx += lx - ox - r.left; ty += ly - oy - r.top; sbxShift(el, tx, ty); };
  const move = ev => {
    lx = ev.clientX; ly = ev.clientY;
    const ar = area.getBoundingClientRect();
    if(ly < ar.top + 40) area.scrollTop -= 16; else if(ly > ar.bottom - 40) area.scrollTop += 16;
    const over = Date.now() < cool ? null : [...grid.children].find(x => { if(x === el) return false; const r = x.getBoundingClientRect(); return lx >= r.left && lx <= r.right && ly >= r.top && ly <= r.bottom; });
    if(over){
      sbx.layouts[sbx.current] = sbxMove(sbxTiles(), +el.dataset.i, +over.dataset.i);
      sbxFlip(sbxPlace); cool = Date.now() + (parseFloat(sbxVar("--t-std")) || 0) + 60;    // no swapping back while the others glide
    }
    follow();
  };
  const up = () => {
    strip.removeEventListener("pointermove", move); strip.removeEventListener("pointerup", up); strip.removeEventListener("pointercancel", up);
    grid.classList.remove("dragging"); el.classList.remove("lift");
    const dur = parseFloat(sbxVar("--t-std")) || 0;
    if(dur && (tx || ty)) el.animate([{transform: `translate(${tx}px,${ty}px)`}, {transform: "none"}], {duration: dur, easing: sbxVar("--ease")});
    sbxShift(el, 0, 0); sbxSave();
  };
  strip.addEventListener("pointermove", move); strip.addEventListener("pointerup", up); strip.addEventListener("pointercancel", up);
}
// edit mode: drag the corner to resize, in whole columns and rows
function sbxResize(e, el){
  if(!sbxEditing || e.button !== 0) return;
  e.preventDefault(); e.stopPropagation();
  const grid = $("sbxGrid"), handle = e.currentTarget, t = sbxTiles()[+el.dataset.i], r0 = el.getBoundingClientRect(); if(!t) return;
  const colW = (grid.clientWidth - (SBX_COLS - 1) * SBX_GAP) / SBX_COLS, x0 = e.clientX, y0 = e.clientY;
  grid.classList.add("dragging"); el.classList.add("sizing"); handle.setPointerCapture(e.pointerId);
  const move = ev => {
    const w = sbxInt((r0.width + ev.clientX - x0 + SBX_GAP) / (colW + SBX_GAP), 2, SBX_COLS, t.w), h = sbxInt((r0.height + ev.clientY - y0 + SBX_GAP) / (SBX_ROW + SBX_GAP), 3, 40, t.h);
    if(w !== t.w || h !== t.h) sbxFlip(() => { if(h !== t.h) t.fixed = true; t.w = w; t.h = h; delete t.fit; sbxPlace(); });
  };
  const up = () => {
    handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", up); handle.removeEventListener("pointercancel", up);
    grid.classList.remove("dragging"); el.classList.remove("sizing"); sbxSave();
  };
  handle.addEventListener("pointermove", move); handle.addEventListener("pointerup", up); handle.addEventListener("pointercancel", up);
}
// edit mode with the keyboard, on a tile's handle: arrows move it, Shift and arrows resize it, Delete removes it
function sbxGripKeys(e, el){
  const i = +el.dataset.i, tiles = sbxTiles(), t = tiles[i]; if(!t) return;
  const dir = {ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1}[e.key];
  if(e.key === "Delete" || e.key === "Backspace"){ e.preventDefault(); sbxRemove(i); return; }
  if(!dir) return;
  e.preventDefault();
  if(e.shiftKey){
    const across = e.key === "ArrowLeft" || e.key === "ArrowRight";
    sbxFlip(() => { if(across) t.w = sbxInt(t.w + dir, 2, SBX_COLS, t.w); else { t.h = sbxInt(t.h + dir, 3, 40, t.h); t.fixed = true; } delete t.fit; sbxPlace(); });
  } else if(i + dir >= 0 && i + dir < tiles.length){ sbx.layouts[sbx.current] = sbxMove(tiles, i, i + dir); sbxFlip(sbxPlace); }
  sbxSave();
}
// Add card: every card by page, for NQ, ES or both side by side
function sbxPick(on){
  dlgShow("sbxPick", on); if(!on) return;
  $("sbxQ").value = ""; sbxPickDraw(); $("sbxQ").focus();
}
const sbxWant = c => c.free ? [null] : sbxPickM === "NQ+ES" ? ["NQ", "ES"] : [sbxPickM];
function sbxPickDraw(){
  const q = $("sbxQ").value.trim().toLowerCase(), tiles = sbxTiles(), has = new Set(tiles.map(sbxId));
  document.querySelectorAll("#sbxPM button").forEach(b => { b.setAttribute("aria-checked", String(b.dataset.m === sbxPickM)); b.tabIndex = b.dataset.m === sbxPickM ? 0 : -1; });
  let html = "", last = "";
  for(const c of SBX_CARDS.filter(c => !q || (c.title + " " + c.pageName + " " + c.tldr).toLowerCase().includes(q))){
    if(c.page !== last){ html += `<div class="sbx-grp">${esc(c.pageName)}</div>`; last = c.page; }
    const miss = sbxWant(c).filter(m => !has.has(c.card + "|" + m)), full = !miss.length;
    html += `<button type="button" class="sbx-it${full ? " added" : ""}" data-c="${esc(c.card)}"${full ? ' aria-disabled="true"' : ""}><b>${esc(c.title)}</b>`
      + (c.tldr ? `<span>${esc(c.tldr)}</span>` : "") + `<i>${full ? "Added" : c.free ? "Add" : "Add " + miss.join(" + ")}</i></button>`;
  }
  $("sbxList").innerHTML = html || `<div class="expl">No card matches “${esc(q)}”.</div>`;
  $("sbxPickN").textContent = `${tiles.length} of ${SBX_MAX} tiles in ${sbx.current}`;
  [...$("sbxList").querySelectorAll(".sbx-it")].forEach(b => b.onclick = () => sbxAdd(b.dataset.c));
}
function sbxAdd(card){
  const c = sbxCard(card), tiles = sbxTiles(); if(!c) return;
  const has = new Set(tiles.map(sbxId)), want = sbxWant(c).filter(m => !has.has(card + "|" + m));
  if(!want.length) return;
  if(tiles.length + want.length > SBX_MAX){ toast(`A layout holds ${SBX_MAX} tiles: remove one first`); return; }
  const px = (DEFAULT_H.wide[c.view] || [])[c.ci];
  want.forEach(m => tiles.push({card, m, w: 6, h: sbxRows((px || 300) + SBX_STRIP), fit: true}));   // the usual height first, then the card's own once it has drawn
  sbxSave(); sbxDraw(); sbxPickDraw();
  want.forEach(m => { const el = sbxFrames.get(card + "|" + m); if(el){ el.classList.add("moved"); el.scrollIntoView({block: "nearest"}); } });
}
// a name or a pasted layout: one small box (never prompt())
function sbxAsk(o){
  $("sbxAskT").textContent = o.title; $("sbxAskHint").textContent = o.hint; $("sbxAskErr").textContent = "";
  $("sbxAskIn").hidden = !!o.area; $("sbxAskTa").hidden = !o.area;
  const f = o.area ? $("sbxAskTa") : $("sbxAskIn"); f.value = o.value || "";
  sbxAskOk = () => { const err = o.ok(f.value); if(err) $("sbxAskErr").textContent = err; else dlgShow("sbxAsk", false); };
  dlgShow("sbxAsk", true); f.focus(); f.select();
}
function sbxNewName(v){
  const n = sbxName(v);
  if(!n) return [null, "Give it a name."];
  if(sbxHas(sbx.layouts, n)) return [null, `There is a layout called ${n} already.`];
  if(Object.keys(sbx.layouts).length >= SBX_NAMES) return [null, `That is ${SBX_NAMES} layouts, the most this keeps: delete one first.`];
  return [n, ""];
}
function sbxMenu(a){
  sbxMenuShow(false);
  const name = sbx.current, tiles = sbxTiles(), known = new Set(SBX_CARDS.map(c => c.card));
  const go = n => { sbx.current = n; sbxSave(); sbxDraw(); };
  if(a === "new" || a === "dup") sbxAsk({title: a === "new" ? "New layout" : "Duplicate this layout", hint: "A name for it, up to 24 characters.", value: a === "new" ? "My layout" : sbxName(name.slice(0, 19) + " copy"),
    ok: v => { const [n, err] = sbxNewName(v); if(err) return err; sbx.layouts[n] = a === "new" ? [] : tiles.map(t => Object.assign({}, t)); go(n); }});
  else if(a === "rename" && !sbxHas(SBX_TPL, name)) sbxAsk({title: "Rename this layout", hint: "A new name, up to 24 characters.", value: name,
    ok: v => { if(sbxName(v) === name) return; const [n, err] = sbxNewName(v); if(err) return err;
      sbx.layouts = Object.fromEntries(Object.entries(sbx.layouts).map(([k, L]) => [k === name ? n : k, L])); go(n); }});
  else if(a === "reset" && sbxHas(SBX_TPL, name)){ const was = tiles; sbx.layouts[name] = sbxClean(SBX_TPL[name], known).tiles; sbxSave(); sbxFlip(sbxDraw);
    sbxUndo(`Reset ${name} to the template`, () => { sbx.layouts[name] = was; go(name); }); }
  else if(a === "delete" && !sbxHas(SBX_TPL, name)){ const was = tiles, order = Object.keys(sbx.layouts);
    delete sbx.layouts[name]; go("NQ + ES");
    sbxUndo(`Deleted the layout ${name}`, () => { if(sbxHas(sbx.layouts, name) || Object.keys(sbx.layouts).length >= SBX_NAMES) return;
      sbx.layouts[name] = was; sbx.layouts = Object.fromEntries(order.filter(k => sbxHas(sbx.layouts, k)).map(k => [k, sbx.layouts[k]])); go(name); }); }
  else if(a === "export") copyText(sbxExport(name, tiles), `Copied the ${name} layout as text: Import it on the other PC or site`);
  else if(a === "import") sbxAsk({title: "Import a layout", hint: "Paste the text that Copy as text gave you. It becomes a new layout.", area: true,
    ok: v => { const r = sbxImport(v, known, Object.keys(sbx.layouts)); if(r.error) return r.error;
      if(Object.keys(sbx.layouts).length >= SBX_NAMES) return `That is ${SBX_NAMES} layouts, the most this keeps: delete one first.`;
      sbx.layouts[r.name] = r.tiles; go(r.name);
      if(r.bad.length) toast(`Imported ${r.name}: left out ${r.bad.length} tile${r.bad.length === 1 ? "" : "s"} this site cannot show (${r.bad.slice(0, 3).join(", ")})`); }});
}
function sbxMenuShow(on){
  if(!sbx) return;
  $("sbxMenu").hidden = !on; $("sbxMore").setAttribute("aria-expanded", String(on));
  if(!on) return;
  const tpl = sbxHas(SBX_TPL, sbx.current);
  $("sbxMenu").querySelectorAll("[data-a]").forEach(b => { b.hidden = (b.dataset.a === "reset" && !tpl) || ((b.dataset.a === "rename" || b.dataset.a === "delete") && tpl); });
  $("sbxMenu").querySelector("[data-a]:not([hidden])").focus();
}
function sbxEscape(){ dlgShow("sbxPick", false); dlgShow("sbxAsk", false); sbxMenuShow(false); }
$("sbxEdit").onclick = () => { sbxEditing = !sbxEditing; sbxDraw(); };
$("sbxAdd").onclick = () => sbxPick(true);
$("sbxMore").onclick = e => { e.stopPropagation(); sbxMenuShow($("sbxMenu").hidden); };
$("sbxMenu").querySelectorAll("[data-a]").forEach(b => b.onclick = () => sbxMenu(b.dataset.a));
$("sbxMenu").addEventListener("keydown", e => {
  const bs = [...$("sbxMenu").querySelectorAll("[data-a]:not([hidden])")], i = bs.indexOf(document.activeElement);
  if(e.key === "ArrowDown" || e.key === "ArrowUp"){ e.preventDefault(); bs[(i + (e.key === "ArrowDown" ? 1 : -1) + bs.length) % bs.length].focus(); }
});
document.addEventListener("click", e => { if(!$("sbxMenu").hidden && !e.target.closest(".sbx-more")) sbxMenuShow(false); });
document.querySelectorAll("#sbxEmpty [data-tpl]").forEach(b => b.onclick = () => { sbx.layouts[sbx.current] = sbxClean(SBX_TPL[b.dataset.tpl], new Set(SBX_CARDS.map(c => c.card))).tiles; sbxSave(); sbxDraw(); });
$("sbxEmptyAdd").onclick = () => sbxPick(true);
$("sbxPickX").onclick = $("sbxPickDone").onclick = () => sbxPick(false);
$("sbxPick").onclick = e => { if(e.target === $("sbxPick")) sbxPick(false); };
$("sbxQ").addEventListener("input", sbxPickDraw);
$("sbxQ").addEventListener("keydown", e => { if(e.key === "ArrowDown"){ const b = $("sbxList").querySelector(".sbx-it"); if(b){ e.preventDefault(); b.focus(); } } });
$("sbxList").addEventListener("keydown", e => {
  if(e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const bs = [...$("sbxList").querySelectorAll(".sbx-it")], i = bs.indexOf(document.activeElement); e.preventDefault();
  if(e.key === "ArrowUp" && i <= 0) $("sbxQ").focus(); else (bs[Math.min(bs.length - 1, i + (e.key === "ArrowDown" ? 1 : -1))] || bs[0]).focus();
});
document.querySelectorAll("#sbxPM button").forEach(b => b.onclick = () => { sbxPickM = b.dataset.m; sbxPickDraw(); });
radioKeys($("sbxPM"), b => { sbxPickM = b.dataset.m; sbxPickDraw(); });
$("sbxAskOk").onclick = () => sbxAskOk && sbxAskOk();
$("sbxAskNo").onclick = $("sbxAskX").onclick = () => dlgShow("sbxAsk", false);
$("sbxAsk").onclick = e => { if(e.target === $("sbxAsk")) dlgShow("sbxAsk", false); };
$("sbxAskIn").addEventListener("keydown", e => { if(e.key === "Enter"){ e.preventDefault(); if(sbxAskOk) sbxAskOk(); } });
// a real change of width (the window, the sidebar) lets each tile you have not sized by hand fit its card again, once
let sbxGW = 0;
new ResizeObserver(() => {
  if(!sbx || page !== "sandbox") return;
  const w = $("sbxGrid").clientWidth; sbxPlace();
  if(sbxGW && Math.abs(w - sbxGW) > 40) for(const el of sbxFrames.values()) el._refit = true;
  sbxGW = w;
}).observe($("sbxGrid"));
// the page that holds the tiles: one request answers every tile that asks for the same address within 10 s, so eight
// tiles cost about what one page costs; a tile's "?", links and keys act in this window
const sbxShare = new Map();
function sbxFetch(url, fresh){
  const now = Date.now(), c = sbxShare.get(url);
  if(c && now - c.t < 10000) return c.p;
  for(const [k, v] of sbxShare) if(now - v.t >= 10000) sbxShare.delete(k);
  const p = (fresh ? fetchOwn(url) : fetch(url)).then(async r => ({status: r.status, text: await r.text(), type: r.headers.get("content-type") || ""}));
  sbxShare.set(url, {t: now, p});
  p.catch(() => { if(sbxShare.get(url) && sbxShare.get(url).p === p) sbxShare.delete(url); });
  return p;
}
if(!EMBED) window.__intraq = {v: 1, fetch: sbxFetch, report: sbxReport, shown: () => page === "sandbox",
  explain: (k, m, p) => exKey === k && exTile === (m || "") + "|" + (p || "") ? closeExplain() : openExplain(k, m, p),
  open: (p, m) => { if(m && m !== market) setMarket(m); setPage(p); },
  lesson: id => openLesson(id), glossary: t => openGlossary(t), key: k => onKeys(Object.assign({preventDefault(){}}, k))};
// ---------- Sandbox: inside a tile (?embed=): the card alone
let emCard = null, emQuiet = null;
const EM_CALC = ["levels", "ladder", "cockpit", "bias"];        // pages drawn from the market's calculation: their tiles name its time
const EM_FILL = ["heatmap.heatmap"];       // cards whose chart height follows the window: in a tile it follows the tile
function emCalc(){
  const w = EM_CALC.includes(EMBED.page) && data && (data.workers || []).find(x => x.market === market && x.result);
  return w ? w.result.summary.asof : null;
}
function tileTell(o){
  if(!TILE || !emCard) return;
  const off = emCard.hidden || !!emCard.closest(".em-path[hidden]");       // hidden by its page, itself or a part around it
  try { TILE.report(window.frameElement, Object.assign({h: Math.ceil((off ? emQuiet : emCard).getBoundingClientRect().height), fill: emCard.classList.contains("em-fill"),
    busy: [...emCard.querySelectorAll(".skeleton")].some(k => k.offsetParent), asof: data && data.now, calc: emCalc()}, o)); } catch(e){}
}
function embedStart(){
  document.documentElement.classList.add("embed");
  const card = document.querySelector(`[data-card="${EMBED.card}"]`), v = $(EMBED.page + "View");
  if(!card || !v || !v.contains(card)){
    document.querySelector(".term").classList.add("em-hide");
    document.body.insertAdjacentHTML("beforeend", `<div class="em-gone">${stateHtml("empty", "This card is not on its page any more", "Remove the tile, or add the card again from Add card.")}</div>`);
    return;
  }
  // every element beside the path from the shell to the card is hidden; a closed fold on the path opens
  for(let el = card; el.parentElement && el !== document.body; el = el.parentElement){
    if(el.tagName === "DETAILS") el.open = true;
    if(el !== card) el.classList.add("em-path");
    [...el.parentElement.children].forEach(s => { if(s !== el) s.classList.add("em-hide"); });
    if(el.parentElement.classList.contains("term")) break;
  }
  card.classList.add("em-card"); emCard = card;
  if(EM_FILL.includes(EMBED.card)) card.classList.add("em-fill");     // its chart takes the tile's height
  // a card its page shows only when it has something (a record that has not started, no flow today, the calendar
  // beside a weekly recap) says so in the tile
  card.insertAdjacentHTML("afterend", `<div class="em-quiet">${stateHtml("empty", "Nothing to show yet", "Its page shows this card only when it has something to show. The tile fills in by itself when it does.")}</div>`);
  emQuiet = card.nextElementSibling;
  if(TILE){ const ro = new ResizeObserver(() => tileTell({})); ro.observe(card); ro.observe(emQuiet); }
  addEventListener("storage", e => {            // the main window's theme, look, notes and chart colours follow into the tile
    if(e.key === "gex.theme" && e.newValue) setTheme(e.newValue);
    else if(e.key === "gex.ui" && e.newValue) setUi(e.newValue);
    else if(e.key === "gex.notes") setNotes(e.newValue === "1");
    else if(e.key === "gex.chart"){ try { chartSet = Object.assign({}, CHART_DEF, JSON.parse(e.newValue || "{}")); } catch(err){} chartSetApply(); }
  });
}

// the app window (gexpro/window.py): the local service stops a few minutes after the last window closes
if(!STATIC && !EMBED){ const beat = () => fetch("/api/heartbeat", {cache: "no-store"}).catch(() => {}); beat(); setInterval(beat, 15000); }

// installable app: the service worker (network first) lets phones add INTRAQ to the home screen
if(!EMBED && "serviceWorker" in navigator && (location.protocol === "https:" || /^(127\.0\.0\.1|localhost)$/.test(location.hostname)))
  navigator.serviceWorker.register("sw.js").catch(() => {});

setPage(EMBED ? EMBED.page : page);
if(EMBED) embedStart();
load();
loadNews();
loadPosts();
loadQuotes();
// coming back to the tab (or waking the laptop) pulls everything at once instead of waiting for the timers
let lastPull = Date.now();
function refreshAll(){
  lastPull = Date.now();
  load(); loadQuotes(); loadNews(); loadPosts();
  if(page === "screener") loadScreener();
  if(page === "heatmap") loadHeatmap();
  if(page === "cockpit") loadCockpit();
  if(page === "briefings") loadBriefings();
  if(page === "track") loadTrack();
}
document.addEventListener("visibilitychange", () => { if(!document.hidden && Date.now() - lastPull > 30000) refreshAll(); });
if(TILE) window.tileWake = () => { tickClock(); if(Date.now() - lastPull > 30000) refreshAll(); };     // the Sandbox is on screen again
setInterval(loadQuotes, STATIC ? 5 * 60 * 1000 : 60 * 1000);   // the hosted copy refreshes with each site build
setInterval(load, STATIC ? 60000 : 20000);
{ const draw = render; render = function(){ if(!data) return; draw(); showChanges(); settle(); }; }      // every render: what changed, then the heights
setInterval(alertsRun, 10000);                              // reads only what is already loaded
setInterval(loadPosts, 2 * 60 * 1000);                     // the service itself re-fetches at most every 5 min
setInterval(loadNews, 10 * 60 * 1000);                      // the service itself re-fetches at most every 30 min
loadSources(); setInterval(loadSources, 5 * 60 * 1000);   // keeps the red dot on Data health current
setInterval(() => { if(page === "news") renderNews(); }, 60000);   // keep countdowns current
setInterval(() => { if(page === "news" || (page === "library" && libLesson === "term-structure")) loadMacro(); }, STATIC ? 5 * 60 * 1000 : 2 * 60 * 1000);
setInterval(() => { if(page === "briefings") loadBriefings(); }, STATIC ? 5 * 60 * 1000 : 60000);
setInterval(() => { if(page === "indicator") loadIndicator(); }, STATIC ? 5 * 60 * 1000 : 15000);   // pick up code edits
window.addEventListener("resize", () => { if(data) render(); if(page === "track") renderTrack(); });
setInterval(() => { if(page === "track") loadTrack(); }, 5 * 60 * 1000);
setInterval(() => { if(page === "screener") loadScreener(); }, STATIC ? 5 * 60 * 1000 : 2 * 60 * 1000);
setInterval(() => { if(page === "heatmap") loadHeatmap(); }, STATIC ? 5 * 60 * 1000 : 60 * 1000);
setInterval(() => { if(page === "cockpit") loadCockpit(); }, STATIC ? 5 * 60 * 1000 : 15 * 1000);   // as live as the free data gets: Yahoo refreshes about every minute
setInterval(() => { if(page === "cockpit" && !STATIC) loadQuotes().then(() => data && renderCockpit()); }, 15 * 1000);
let hiddenTick = null;
if(!STATIC){
  setInterval(() => { if(!document.hidden) loadLivePx().then(ckTick); }, 2000);
  // a window behind another one (INTRAQ under TradingView) gets its timers once a minute after five; a worker's keep their pace,
  // so an alert has a price at most 10 seconds old there too
  const look = () => { if(document.hidden) loadLivePx().then(alertsRun); };
  try { hiddenTick = new Worker(URL.createObjectURL(new Blob(["setInterval(() => postMessage(0), 10000)"], {type: "text/javascript"}))); hiddenTick.onmessage = look; }
  catch(e){ setInterval(look, 10000); }
}
