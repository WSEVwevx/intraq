// Loaded last. The main load (/api/all) and what it draws, then the start: the first page, and the timers that keep every page
// current. Everything that shows the page or fetches as it opens is here, when every other file is ready.

// ---------- the main load: /api/all

// what the page's head asked for before this code was even here (index.html): the first ask takes that answer
const first = url => { const p = (window.__first || {})[url]; if(p) delete window.__first[url]; return p ? p.then(r => r || fetchFresh(url)) : fetchFresh(url); };

// the Cockpit's candles and the calendar on their way at the start. The levels come first now, and drawn without them the page said
// "unavailable" for 0.1 s and then moved down 24 px (29 Dec 2026): the page's first draw waits for them, half a second at most
let ckComing = null, newsComing = null;
const firstRest = () => page !== "cockpit" ? null : Promise.race([Promise.allSettled([ckComing, newsComing]), new Promise(r => setTimeout(r, 500))]);

let stamp = null, down = "";            // down: why the last try got no answer, "" once one arrives
// the newest Tradier pass of each market recounted by independent code (gexpro/passcheck.py, this PC only): asked
// beside the page's own data, so its chip is there from the first draw; at most twice a minute (it runs every 5)
let pc = null, pcAt = 0;
function pcLoad(){
  if(STATIC || EMBED || Date.now() - pcAt < 30e3) return null;     // a Sandbox tile has no status strip
  pcAt = Date.now();
  return first("/api/passcheck").then(r => r.ok ? r.json() : null).then(j => { pc = j; }, () => { pc = null; });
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
      const none = !data;
      data = await okJson(await (st ? fetchBuild(`${API.all}?b=${encodeURIComponent(st)}`) : first(API.all)));
      stamp = st;
      if(none) renderTape();                          // drawn before the calendar came, it could not know that the futures are shut
      if(none){                                        // the price and the levels in the ticker at once, the page when its rest is here
        const got = data;
        renderTicker(); data = null;                   // no data: whatever arrives meanwhile does not draw the page either
        await firstRest(); data = got;
      }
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

// ---------- the main draw: everything the main load feeds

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
    ${s ? (oldDay(s.asof) ? `<span class="chip">Updated <b class="c-warn">${esc(oldDay(s.asof))}</b></span>` : `<span class="chip" title="Every number on this page is from this calculation">Updated <b>${esc(tmET(Date.parse(s.asof)))} ET</b> · <span class="ago">${ago(s.asof)}</span></span>`) : ""}${pcChip(market, s)}
    <span class="chip">Next paste <b>${h.next_publish_et && h.next_publish_et > etStampNow() ? esc(slotTxt(h.next_publish_et)) : "-"}</b></span>
    ${(() => { const e = nextHighUSD(); return e ? `<span class="chip chip-ev" title="Next ${e.impact.toLowerCase()}-impact USD event (ForexFactory)"><i class="dot ${e.impact === "High" ? "bad" : "warn"}"></i>${esc(e.title)} <b>in ${dur(Date.parse(e.time) - Date.now())}</b></span>` : noCal() ? `<span class="chip chip-ev" title="${esc(news.error)}"><i class="dot warn"></i>Calendar unavailable</span>` : ""; })()}`;
  $("banner").innerHTML = down ? downBanner() : !w.result ? `<div class="banner">${h.last_error ? "The options data source failed on its last try. Nothing to show yet; retrying by itself. Details are on the Data health page." : "First calculation in progress: levels appear within a minute."}</div>`
    : s && s.backup ? ""          // the estimate is named by the Data chip and the price's "Estimate ·" tag (owner, 3 Dec 2026: no banner)
    // the first minute after a start: nothing failed, the levels of the run before stand until the first calculation is done
    : h.restored && !h.holds_latest ? `<div class="banner">INTRAQ has just started: these are its last saved levels, from ${oldDay(s.asof) ? esc(oldDay(s.asof)) + ", " : ""}${esc(tmET(Date.parse(s.asof)))} ET. The first calculation is running and takes about a minute.</div>`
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
  $("phaseLab").textContent = [phaseLine(sessionPhase(new Date(), data.calendar).phase), ...calNotes(new Date(), data.calendar)].filter(Boolean).join(" · ");
  if(LH_PAGES.includes(page)) loadLevelHistory();
  if(page === "levels"){          // only while it is open: drawn behind every other page they cost 0.1 to 0.2 s a switch and an update (24 Dec 2026)
    lvDraw(w);
    renderMaxPain(X);
    renderExpiry(s);
  }
  if(page === "bias"){ renderBias(w); loadLedger(); }
  renderTicker();
  if(page === "ladder") renderLiveTable();
  if(page === "screener") renderScreener();
  if(page === "strategies") renderStrategies();
  if(page === "quant" && quant && quant._market === market){ renderQuant(); qtTrial(); }          // its levels stand in the futures' prices of this answer; a Sandbox tile often had its own first (29 Dec 2026)
  if(page === "library"){ drawLive(); if(libLesson === "heatmap") libHeatmap(); }
  if(page === "cockpit"){ const load = !(ckHm && ckHm._key === market) && ckAsked !== market; if(load) CKC.reset(); renderCockpit(); if(load) loadCockpit(); }
  if(page === "heatmap" && HMC.key !== market + hmTf){ HMC.reset(); loadHeatmap(); }
  $("foot").innerHTML = `<b>Model estimates, not trading advice.</b> <span class="note">From ${esc(provName(s.provider || w.provider))} ${opts} options (${liveVol(s) ? `each strike's implied vol from today's live option trades${s.smile.credit ? ` · ${esc(s.smile.credit)}` : ""}` : s.chain === "occ+lse" ? `each strike's implied vol from the previous session's smile${s.smile && s.smile.credit ? ` · ${esc(s.smile.credit)}` : ""}` : s.backup ? "VIX-family volatility, no option quotes" : s.chain === "tradier" ? `your Tradier quotes, ${s.ref_quality === "RT" ? "real-time" : "not shown to be real-time"}, IV solved from each quote` : s.ref_quality === "RT" ? "real-time quotes" : "15-minute-delayed quotes"}) and end-of-day open interest, assuming dealers are long calls and short puts.
    ${w.result.mapped ? "Futures prices use " + esc(w.result.mapped.mapping.futures_ref_mode) + "; TradingView re-maps with your live chart." : (s.mapping_note ? esc(s.mapping_note) + "." : "")}
    These are proxy levels from index and ETF options, not NQ/ES futures options.</span>`;
}

// ---------- the start: the order of the day and the first page before any data, then every load and its timer
loadAbout();
setInterval(tickClock, 1000); tickClock();
setDensity(EMBED ? "work" : store.get("gex.density", "work"), false);
const cal0 = (() => { try { return JSON.parse(store.get("gex.cal", "null")); } catch(e){ return null; } })();
orderLevels(cal0 ? sessionPhase(new Date(), cal0).phase : null);        // a first visit: the usual order and no label
document.querySelectorAll("#tabs button").forEach(b => b.setAttribute("aria-selected", String(b.dataset.m === market)));   // the saved market, before data
// heights reserved and the order set: show the area. A first visit has no saved heights for the banner and the
// headline, so it waits for the first data draw (render) instead; the head script shows it after 1.5 s regardless
if(Object.keys(cardH).length) document.documentElement.classList.remove("booting");

// the app window (gexpro/window.py): the local service stops a few minutes after the last window closes
if(!STATIC && !EMBED){ const beat = () => fetch("/api/heartbeat", {cache: "no-store"}).catch(() => {}); beat(); setInterval(beat, 15000); }

// installable app: the service worker (network first) lets phones add INTRAQ to the home screen
if(!EMBED && "serviceWorker" in navigator && (location.protocol === "https:" || /^(127\.0\.0\.1|localhost)$/.test(location.hostname)))
  navigator.serviceWorker.register("sw.js").catch(() => {});

setPage(EMBED ? EMBED.page : page);
if(EMBED) embedStart();
load();
newsComing = loadNews();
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
setInterval(alertsTurn, 10000);                              // reads only what is already loaded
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
setInterval(() => { if(page === "cockpit" && !STATIC) loadQuotes().then(() => data && !ckLive(market) && renderCockpit()); }, 15 * 1000);      // with a live price its quote has nothing to add
let hiddenTick = null;
if(!STATIC){
  if(TILE && TILE.live) TILE.live(window, lineTake); else lineOpen();
  lwWants().forEach(m => lwLoad(m));                         // beside the levels, not after them: the ladder is drawn once
  setInterval(() => { if(!document.hidden){ loadLivePx().then(ckTick); lwTurn(); } }, 1000);
  setInterval(() => { if(!document.hidden && data) ckClocks(); }, 250);          // the time left in the candle: four looks a second, so that none is skipped
  // a window behind another one (INTRAQ under TradingView) gets its timers once a minute after five; a worker's keep their pace,
  // so an alert has a price at most 10 seconds old there too
  const look = () => { if(document.hidden){ loadLivePx().then(alertsTurn); lwTurn(); } };
  try { hiddenTick = new Worker(URL.createObjectURL(new Blob(["setInterval(() => postMessage(0), 10000)"], {type: "text/javascript"}))); hiddenTick.onmessage = look; }
  catch(e){ setInterval(look, 10000); }
}
