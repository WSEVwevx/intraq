// The Cockpit, the start page: the session on one screen, its gauges, the field, the chart, the timeline and the day's replay.
// Here: its data, its state and the drawing of it all (ckRender). The parts: cockpit-*.js; the price and the times: price.js.

// ---------- Cockpit: one screen for the session. Every number is one the engine already computes, except the regime line
// (ckRegimeLine: its own test and an independent recount). Levels, σ and the plan come from the latest calculation; price
// is the newest of three, with its source and time (ckNewest): that calculation's own, the 1-minute candle, the quote.
const ckSg = (x, d) => x == null || !isFinite(x) ? "-" : (x > 0 ? "+" : x < 0 ? "−" : "") + num(Math.abs(x), d);
let ckHm = null, ckHmBad = null, ckView = null, ckWeights = [], ckPulseT = null;          // ckView: ckHm, or ckHm as it stood at the replay time; ckWeights: the chart's levels (ckWeight)
const ckUrl = () => STATIC ? `data/heatmap-${market}-1m.json` : `/api/heatmap?market=${encodeURIComponent(market)}&tf=1m`;
let ckHmAt = 0;              // when the picture's data last changed
let ckAsked = null;          // the market whose chart is on its way: opening the page asked for it twice
async function loadCockpit(){
  ckAsked = market;
  try { await ckFetch(); } finally { if(ckAsked === market) ckAsked = null; }
}
async function ckFetch(){
  if(ckScreen === "chart" && !(await needCharts())){ ckHmBad = market; $("ckMsg").textContent = LC_FAIL; $("ckMsg").hidden = false; if(data) renderCockpit(); return; }
  const want = market;
  if(ckHm && ckHm._key !== want) CKC.hold();
  if(ckHm && ckHm._key !== want) ckReplay = null;   // a replay belongs to the market it was started on
  // the same answer as before, with a live price that keeps the picture going: nothing is drawn again. A whole drawing holds the moving candle up for 50 ms, and four a minute were for nothing
  try { const got = await okJson(await fetchFresh(ckUrl())); if(want !== market) return; if(ckHm && ckHm._key === want && !ckHmBad && got.built === ckHm.built && ckLive(want) && Date.now() - ckHmAt < 60000) return; ckHmAt = Date.now(); ckHm = got; ckHm._key = want; ckHmBad = null; }
  catch(e){ if(want === market) ckHmBad = want; $("ckMsg").textContent = "Chart: " + offline(e); $("ckMsg").hidden = false; }
  if(want === market && data){ renderCockpit(); renderTicker(); }
}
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
  const lv = rpOk ? {regime: ckRpLv.regime, ...ckRpLv.levels} : ckReplay != null && H ? ckSavedLevels(H.columns[H.columns.length - 1], H.factor, H.offset) : {...(S && S.levels), ...ckRanks(M)}, zg = lv.ZG ?? (ckReplay != null ? null : pickP(M && M.zero_gamma));
  const why = !w ? "no calculation for " + market : !r ? (w.health && w.health.last_error ? "the options source failed: see Data health" : "the first calculation has not finished")
    : s.status === "UNAVAILABLE" ? "the last calculation was unavailable: see Data health" : "";
  const ph = ckPhase(Date.now(), data && data.calendar, s && s.asof);
  const px = (ckReplay == null ? ckNowPx(market, r) : ckThen(H, market)) || {price: null, t: null};
  const shares = rpOk ? ckRpLv.shares || {} : ckReplay == null ? levelShares(M) : {};
  // the heaviest line of all expiries and what price did at the lines (watch.js): of the replayed time in a replay; in the session the tests since the open count, before it the night's
  const lw = lwOf(market), hx = !lw ? null : ckReplay == null ? lw : ckReplay > lw.from ? lwAt(lw, ckReplay) : null, o = ph.open ? Date.parse(ph.open) / 1000 : 0, tests = hx && hx.tests.filter(v => !(o >= hx.from && hx.asof >= o) || v.at >= o);
  if(hx && hx.heaviest) lv.heavy = hx.heaviest.price;
  return {w, s, M, S, lv, shares, hx, tests, win: rpOk ? "" : emWindow(em), sigma: rpOk && ckRpLv.sigma != null ? ckRpLv.sigma : sigma, zg, why, rpOk, rpHeld, rpOld, price: px.price, priceT: px.t, priceSrc: px.src, pricePass: !!px.pass, live: !!px.live, own: !!px.own,
    ph, flip: ckReplay != null ? flipName(ckReplay * 1000) : flipName(Date.now(), ((M && M.extras) || {}).nearest)};
}
function ckSetMode(m){
  ckMode = ckMode === m ? "" : m;
  if(ckMode === "mc" && innerWidth < 1366){ ckMode = ""; toast("Mission control needs a window 1366 px or wider"); }
  const v = $("cockpitView"); v.classList.toggle("ck-focus", ckMode === "focus"); v.classList.toggle("ck-mc", ckMode === "mc");
  if(page !== "cockpit") setPage("cockpit"); else renderCockpit();
}
// a button pressed in the Cockpit stays until its click has come: an answer that came in between drew another one under the pointer, and the click was lost
// (2 Jan 2027: "Back to live", right after a drag). What waits is drawn after the release, after a second at the latest. The release itself ends the press, no
// timer of it: on a busy page that one came during the next press. Its click comes in the same breath, so nothing is drawn in between
let ckPressT = 0, ckPressWait = 0;
const ckPressShow = () => { if(ckPressWait && !ckPressT && page === "cockpit") renderCockpit(); };
addEventListener("pointerdown", e => { if(e.target.closest("#cockpitView button")) ckPressT = performance.now(); }, true);
["pointerup", "pointercancel"].forEach(k => addEventListener(k, () => { ckPressT = 0; setTimeout(ckPressShow); }, true));
// in a past time the ladder beside the picture is often taller: the picture above and the timeline below it cannot both stay where they are on the screen. Held is
// the card pressed or reached by key last, while it is in sight under the page bar; else the side that fills more of the window. Until 2 Jan 2027 it was always the
// timeline: a Director picture that was pressed slid up 128 px, its own "Back to live" under the bar
let ckUsed = null;
["pointerdown", "focusin"].forEach(k => addEventListener(k, e => { if(e.target.closest("#cockpitView")) ckUsed = e.target.closest(".ck-ribc, .ck-main > .ck-chart"); }, true));
function ckHeld(){
  const v = $("cockpitView"), tl = v.querySelector(".ck-ribc"), pic = [...v.querySelectorAll(".ck-main > .ck-chart")].find(c => c.offsetParent); if(!pic) return tl;
  const bar = $("pagebar").getBoundingClientRect().bottom, used = ckUsed && (ckUsed === tl ? tl : pic), r = used && used.getBoundingClientRect();
  return r && r.bottom > bar && r.top < innerHeight ? used : pic.getBoundingClientRect().bottom > (bar + innerHeight) / 2 ? pic : tl;
}
// where the slider or the picture of this card stands, and the card itself, for the moment in which the slider is being loaded (another market). Not the card alone:
// the line beside the title takes more room in a past time, up to 104 px in a window of 1101
const ckStands = card => [card.querySelector("#ckRp, .ck-hm, .dr-set"), card].map(e => e && e.getBoundingClientRect().top);
function renderCockpit(){
  if(ckPressT && performance.now() - ckPressT < 1000){ ckPressWait = ckPressWait || setTimeout(() => { ckPressT = 0; ckPressShow(); }, 1000); return; }
  clearTimeout(ckPressWait); ckPressWait = 0;
  // also as a replay ends (ckFrozen): there the blocks give back the height they held, and the timeline jumped up to 158 px at "Back to live" (2 Jan 2027)
  const card = ckReplay != null || ckFrozen || document.activeElement === $("ckRp") ? ckHeld() : null, was = card && ckStands(card);
  ckFreeze(ckReplay != null);
  ckRender(); if(ckOn()) drRender(ckState()); teRender(ckState()); auRender(ckState()); tdRender(ckState());
  ghoDraw();                                                  // today against the sessions before (ghosts.js)
  // while frozen the block above the slider only grows: the scroll follows a growth, but nothing can follow a shrink at
  // the page's top (900 px wide it went 1416 to 1306 px in a replay: owner, 19 Dec 2026), so it keeps its tallest height
  const m = ckFrozen && $("cockpitView").querySelector(".ck-main"); if(m) m.style.minHeight = m.offsetHeight + "px";
  const sc = card && card.closest("main");
  if(sc){
    const off = () => { const now = ckStands(card), i = was[0] == null || now[0] == null ? 1 : 0; return now[i] - was[i]; };
    const o = off(), d = Math.sign(o) * Math.round(Math.abs(o)); if(d) sc.scrollTop += d;      // the same whole pixels there and back: a half one rounded up crept 1 px a round
    // at the page's end there may be no room left to scroll: the frozen page grows by what is missing, then scrolls
    const left = off(), v = $("cockpitView");
    if(left >= 0.5 && ckFrozen){ v.style.minHeight = (parseFloat(v.style.minHeight) || v.offsetHeight) + Math.ceil(left) + "px"; sc.scrollTop += left; }
  }
}
// between two drawings only the price's own texts, its mark on the map and the last candle change: nothing else is drawn again,
// unless the price is now on the other side of a level, zero gamma or the expected range's edge, a level turned near, or the price comes from elsewhere (ckSide):
// on 28 Dec 2026 a live price stood over "Yahoo 1-min bar, delayed" until the next minute's drawing
const ckSide = k => { const rows = ckRows(k), em = k.M && (k.M.extras || {}).expected_move || {}, c = em.anchor_fut ?? em.anchor; return [...rows.map(r => r.p), k.zg, ...(c != null && k.sigma ? [c - k.sigma, c + k.sigma] : [])].filter(p => p != null && p <= k.price).length + rows.map(r => r.state).join() + k.priceSrc; };
let ckSideWas = null, ckSideAt = 0, ckTickAt = 0, ckTickT = 0, ckRoomAt = 0, ckLiveWas = [];      // ckLiveWas: the markets with a live price at the last look
// a new price: the candle sets out for it at once, the words change at most ten times a second, always to the newest
function ckSoon(){
  if(document.hidden || TILE && TILE.shown && !TILE.shown()) return;
  const chart = page === "heatmap" ? HMC : page === "cockpit" && ckReplay == null && ckScreen === "chart" ? CKC : null; if(chart) chart.grow(); else { drGrow(); teGrow(); auGrow(); tdGrow(); }
  if(!ckTickT) ckTickT = setTimeout(ckTick, Math.max(0, ckTickAt + 100 - performance.now()));
}
// the last trade moves Director's running candle at once, as in the price chart; the words and the camera follow ten times a second (ckTick)
function drGrow(){
  const m = drNow, run = m && m.live && ckOn() && ckReplay == null && ckHm && ckHm._key === market && m.S.id.split(",")[0] === market ? ckEst(ckHm).at(-1) : null, b = run && m.S.bars.at(-1), q = run && ckLive(market); if(!b || !q || b.t !== run[0] * 1000) return;
  Object.assign(b, {h: run[2], l: run[3], c: run[4]}); m.price = q.price; drSoon();
}
document.addEventListener("visibilitychange", ckSoon);      // a window that comes back shows the price of now at once, not with the next trade
function ckTick(){
  clearTimeout(ckTickT); ckTickT = 0; ckTickAt = performance.now();
  if(document.hidden || !data) return;
  const put = (id, sel, x) => $(id).querySelectorAll(sel).forEach(e => { if(e.textContent !== x) e.textContent = x; });
  const show = (id, m, q) => { put(id, `[data-px="${m}"]`, ckPxTxt(m, q)); put(id, `[data-pxt="${m}"]`, ckAtTxt(q)); if(q.src) put(id, `[data-pxs="${m}"]`, q.src); };
  const both = id => ["NQ", "ES"].forEach(m => { const q = ckLive(m); if(q) show(id, m, q); });
  const on = ["NQ", "ES"].filter(ckLive), lost = ckLiveWas.some(m => !on.includes(m)); ckLiveWas = on; if(lost){ renderTicker(); renderTape(); }      // live no more: the last live price stood on there, up to half a minute
  both("ticker"); tapeTick();                                 // on every page
  if(page === "heatmap"){ HMC.grow(); if(hm && hm._more){ hm._more = false; renderHeatmap(); } return; }      // a new candle: the ground behind it too
  if(page === "levels" || page === "ladder"){ if(lost) return render(); both(page + "View"); return page === "levels" ? lvMove() : ldMove(); }
  if(page === "strategies"){ if(lost) return renderStrategies(); both("strategiesView"); return stTick(); }
  if(page !== "cockpit" || ckReplay != null) return;
  if(ckMode === "mc") return lost ? renderCockpit() : both("cockpitView");
  const k = ckState(); if(k.why || !k.live && (k.price == null || ckSideWas === ckSide(k))) return;
  const h = ckShown(); if(ckScreen === "chart") CKC.grow(); if(h && h._first){ h._first = false; return renderCockpit(); }      // the first estimated candle: the chart's line says so
  const m = ckRoomNow; if((ckSideWas !== ckSide(k) || m && (k.price < m.lo || k.price > m.hi)) && (!k.live || ckTickAt - ckSideAt >= 1000 || !String(ckSideWas).endsWith(k.priceSrc))) return renderCockpit();      // once a second at most: price can step over a level and back at each trade. Where it comes from is said at once
  show("cockpitView", market, {price: k.price, t: k.priceT, live: true, own: k.own}); if(ckOn()) drRender(k, false); teRender(k, false); auRender(k, false); tdRender(k, false);
  if(m){ Object.assign(m, {price: k.price, t: k.priceT}); if(ckTickAt - ckRoomAt >= 900){ ckRoomFill(); ckGoMove(k.price); } else ckRoomMove(); }      // the map as a whole once a second: what the pointer reads there goes with it
}
// the minutes' bar times and session starts, all that the page itself reads of them; what the chart draws is prepared as it is drawn
const ckPrep = h => { h._times = h.candles.map(c => c[0]); const s = hmSessions(h._times); h._starts = s.starts; h._days = s.days; h._opens = s.opens; };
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
  // once the futures reopen at 6 PM ET the calculation counts from there: that day's plan and its touches are the Alpha Ledger's
  const sinceMs = k.S && k.S.since ? Date.parse(k.S.since) : 0; let counted = false;
  if(k.tests) tNote = "";                                   // the level watch has seen every test, by the heavy lines' own rule
  else if(ph.open && sinceMs > Date.parse(ph.open)) tNote = "first touches after the open";
  else if(ph.open && (ph.key === "rth" || ph.key === "post")){
    const o = Date.parse(ph.open) / 1000, cm = (Date.parse(ph.close) - Date.parse(ph.open)) / 60000;
    const day = cs.filter(c => c[0] >= o && (c[0] - o) / 60 < cm), bars = day.map(c => [Math.floor((c[0] - o) / 60), c[2], c[3], c[4]]);
    const at0 = k.S && k.S.open ? ckLevels(k.S.open) : null;
    if(!(ckHm && ckHm._key === market) && ckHmBad !== market) tNote = "first touches loading";
    else if(!at0) tNote = `first touches unavailable: no levels saved at the ${tmET(Date.parse(ph.open))} open`;
    else if(bars.length && bars[0][0] === 0) { touches = ckTouches(bars, day[0][1], at0, k.sigma, cm); kept = ckKept(touches, at0, ckLevels(k.lv, k.flip), k.sigma); counted = true; }
    else tNote = "first touches unavailable: no 1-minute bar at the open";
  }
  const every = ckRows(k, kept, Date.parse(ph.open)); let rows = every;      // the next level each way: of every level drawn, not of focus's three
  ckSideWas = k.price != null ? ckSide(k) : null; ckSideAt = performance.now();
  rows = ckNearest(rows, k.price);
  const ev = (news && news.events || []).find(e => e.country === "USD" && e.impact === "High" && Date.parse(e.time) > Date.now());
  const cd = ev ? (m => m >= 1440 ? `${Math.floor(m / 1440)}d ${Math.floor(m % 1440 / 60)}h` : `${Math.floor(m / 60)}h ${m % 60}m`)(Math.round((Date.parse(ev.time) - Date.now()) / 60000)) : null;
  // the banner: regime, σ to ZG, price, the state, the next high-impact US release; then the room to the next level
  // each way. The session's trading and zero-gamma crossings count from the current futures session's start, found in the
  // candles (hmSessions), not a fixed time
  const ok = ckView && ckView._key === market && ckView.candles.length, wait = !(ckHm && ckHm._key === market) && ckHmBad !== market;
  if(ok && !ckView._starts) ckPrep(ckView);
  const from = ok && ckView._starts && ckView._starts.length ? ckView._times[ckView._starts[ckView._starts.length - 1]] : null;
  const line = ok && from != null ? ckRegimeLine(ckView.candles, ckZg(ckView), ckView.factor, ckView.offset, k.sigma, 60, from, Date.now() / 1000) : [];
  if(k.pricePass && sz != null && line.length && k.priceT / 1000 > line[line.length - 1][0]) line.push([k.priceT / 1000, sz]);      // the reading beside it
  ckGoNow = ckReplay == null ? ckGo(k.w.result, k.zg, k.price, k.sigma) : null; ckGoPx = k.price; if(ckGoNow) ckGoNow.rows = every;
  if(!ckGoNow || ckGoAt < ckGoNow.lo || ckGoAt > ckGoNow.hi) ckGoAt = null; const goHeld = document.activeElement && document.activeElement.id === "ckGo" && [ckGoAt, ckGoKeys];      // the other market, or a past time
  $("ckBan").innerHTML = `<div class="ck-nums"><div class="ck-ro ck-reg"><span class="eyebrow">Regime (model)</span><b class="ck-big ${R[2]}">${R[0]} ${R[1]}</b>${ckGoNow
      ? `<div class="ck-go" id="ckGo" role="slider" tabindex="0" aria-label="If price goes there: the modeled hedging at each price" aria-valuemin="${Math.round(ckGoNow.lo)}" aria-valuemax="${Math.round(ckGoNow.hi)}"></div>`
      : `<div class="ck-go off">${ckReplay != null ? "This curve is not saved for past times." : "No curve in this calculation."}</div>`}<span class="ck-tag"><span id="ckGoWas">${ckReplay == null && regWhy(k.s.regime_vote, k.s.etf) ? esc(regWhy(k.s.regime_vote, k.s.etf)) + " · " : ""}as of ${esc(asof)} ET${dayOld}</span><span id="ckGoSay" hidden></span></span></div>
    <div class="ck-ro"><span class="eyebrow">Zero gamma</span><b class="ck-big">${zgNow[0]}</b><span class="ck-tag">${zgNow[1]}</span></div>
    ${ckRangeHtml(k)}
    <div class="ck-ro"><span class="eyebrow">${esc(market)} futures</span><b class="ck-big" data-px="${market}">${k.price != null ? ckPxTxt(market, k) : "-"}</b><span class="ck-tag"${k.live ? ` title="${esc(ckLiveTip(market))}"` : ""}>${k.priceT ? `${esc(k.priceSrc)} · <span data-pxt="${market}">${esc(ckAtTxt({t: k.priceT, live: k.live}))}</span> ET` : "unavailable: the 1-minute bars have not loaded"}</span></div>
    <div class="ck-ro ck-ses"><span class="eyebrow">Session</span><b class="ck-mid">${esc(ph.label)}</b>${ph.early && ph.key !== "post" ? `<span class="ck-tag c-warn">Early close today, ${esc(ph.early)} ET</span>` : ""}${ph.roll ? `<span class="ck-tag c-warn">Roll week: two contracts trade</span>` : ""}</div>
    <div class="ck-ro ck-ev"><span class="eyebrow" title="High-impact US releases">Next big US news</span><b class="ck-big ${ev ? "c-warn" : "dim"}">${cd || (news && news.fetched_at ? "none ahead" : "unavailable")}</b><span class="ck-tag">${ev ? `${esc(ev.title)} · ${esc(tmET(Date.parse(ev.time)))} ET` : news && news.fetched_at ? "in the loaded calendar" : "calendar unavailable"}</span></div></div>
    ${ckRoomHtml(every, k, line, from, wait)}`;
  ckRoomFill();
  ckGoGap(); ckGoFill(); ckGoWire(); if(goHeld && $("ckGo")){ $("ckGo").focus({preventScroll: true}); ckGoTo(...goHeld); }
  // the field ladder: the chart's levels as a list, each with the share it is drawn by
  const col = ckView && ckView.columns && ckView.columns[ckView.columns.length - 1];
  const gAt = p => col && ckView.factor ? col.v[hmRowAt(col, (p - ckView.offset) / ckView.factor)] ?? 0 : 0;
  const pcol = ckView && ckView.columns && ckView.columns[ckView.columns.length - 2], fresh = col && ckReplay == null && col.t !== ckPulseT && ckPulseT != null && !REDUCED;
  const gPrev = p => pcol ? pcol.v[hmRowAt(pcol, (p - ckView.offset) / ckView.factor)] ?? 0 : 0;
  if(ckReplay == null) ckPulseT = col ? col.t : ckPulseT;
  const all = k.price != null ? [...rows, {price: true, p: k.price}].sort((a, b) => b.p - a.p) : rows;
  const thin = ckReplay == null ? thinLevels(k.M) : {};     // the latest pass only: a replay has no strengths
  const bands = ckReplay == null ? ckBandsOf(k) : null;      // the bands are the latest pass only, never a past time
  if(!lwWait(market)) $("ckLad").innerHTML = all.map(r => {
    if(r.price) return `<div class="ck-row ck-px"><span class="ck-n">${esc(market)}</span><span class="ck-d">${k.priceT ? `<span data-pxt="${market}">${esc(ckAtTxt({t: k.priceT, live: k.live}))}</span>` : ""}</span><b class="ck-p" data-px="${market}">${ckPxTxt(market, k)}</b></div>`;
    const g = gAt(r.p), grew = fresh && pcol && pcol.half === col.half && Math.abs(g) > Math.abs(gPrev(r.p)) * 1.1 && Math.abs(g) > 0, few = r.names.every(n => thin[n]);
    const tip = [...(r.over != null ? [`Price went through it at ${tmET(r.over)} ET.`] : []), ...ckFacts(k, r, bands), ...(few ? r.names.map(n => thinTip(n, thin[n])) : []), ...(grew ? ["Its gamma grew since the reading before."] : [])];
    return ckRowHtml(r, tip.join("\n"), grew ? " moved" : "", ckHeavy(r, k.hx), !STATIC);
  }).join("") || `<div class="expl">No levels in this reading.</div>`;
  ckWaits();
  $("ckLadSub").classList.toggle("c-warn", ckReplay != null && !!k.rpOld);
  $("ckLadSub").textContent = ckReplay != null ? `replay at ${tmET(ckReplay * 1000)} ET · ${k.rpOk ? `${k.rpHeld ? "loading; meanwhile the " : ""}levels of the snapshot saved ${asof} ET, ${k.rpOld ? k.rpOld + "; nothing was saved in between" : Math.round((ckReplay * 1000 - Date.parse(ckRpLv.asof)) / 60000) + " min before"}`
      : STATIC ? "zero gamma and the walls only: the public site keeps no other levels for past times"
      : ckRpLv && ckRpLv.t === ckReplay && ckRpLv.market === market && ckRpLv.unavailable ? "levels unavailable: " + ckRpLv.unavailable : "loading the levels saved by then"}` : `as of ${asof} ET${ph.old ? ` (${ph.old})` : ph.key === "pre" || !tNote || /^first touches (of|loading)/.test(tNote) ? "" : ` · ${tNote}`}`;
  $("ckLadSub").title = ckReplay == null && ph.key !== "pre" && tNote ? `${tNote}, from delayed 1-minute bars` : "";
  // the plan: frozen at the open (the one the track record grades), else the pre-open reading
  const fr = ph.plan === "frozen" && k.S.open, P = fr ? k.S.open : k.lv, F = P.flip ?? P.ZG ?? k.lv.ZG, here = planHere(k.price, P.C1, P.P1, F);
  const p0 = x => x == null ? "-" : num(x, 0);
  // the outer zones' edges are C1 and P1, or the flip when C1 sits below it (P1 above it), as the Levels plan has them:
  // "Below P1" with P1 above the flip overlapped the flip-C1 zone (sweep, 14 Dec 2026); zero gamma is named as itself
  const [hiE, loE] = planEdges(P.C1, P.P1, F), fl = P.flip != null ? "Flip" : "ZG", g0 = P.flip != null ? zoneGamma(fr ? "0DTE flip" : k.flip) : "";
  const zones = [[P.C1 != null, "above", `Above ${hiE === P.C1 ? "C1" : fl} ${p0(hiE)}`, outerZone(`positive ${g0}gamma`, "C1", P.C1, hiE, F)],
    [P.C1 != null && F != null && P.C1 > F, "upper", `${fl} ${p0(F)} – C1 ${p0(P.C1)}`, `positive ${g0}gamma: modeled hedging leans against moves`],
    [P.P1 != null && F != null && P.P1 < F, "lower", `P1 ${p0(P.P1)} – ${fl} ${p0(F)}`, `negative ${g0}gamma: modeled hedging follows moves`],
    [P.P1 != null, "below", `Below ${loE === P.P1 ? "P1" : fl} ${p0(loE)}`, outerZone(`negative ${g0}gamma`, "P1", P.P1, loE, F)]].filter(z => z[0]);
  $("ckPlan").innerHTML = `<div class="head"><h2>${ph.old ? `Plan from ${esc(ph.old)}` : fr ? "Plan · frozen at the open" : ph.plan === "pre" ? `Plan · ${esc(ph.label.split(" · ")[1] || "")}` : "Plan"}</h2>
      <span class="sub">${fr ? `calculated ${tmET(Date.parse(k.S.open.asof))} ET, graded in the Alpha Ledger` : `latest reading, ${asof} ET`}</span></div>
    <div class="ck-zones">${zones.map(z => `<div class="${z[1] === here ? "here" : ""}"><b>${esc(z[2])}</b><span>${esc(z[3])}${z[1] === here ? ` · <em>price ${ph.key === "post" || ph.old ? "was" : "is"} here</em>` : ""}</span></div>`).join("") || `<div class="expl">No zones: this reading has no C1 / P1.</div>`}</div>`;
  // replay badge, gauges, the ribbon, what changed, mission control
  $("ckBadge").hidden = ckReplay == null; if(ckReplay != null){ $("ckBadge").textContent = `REPLAY · ${tmET(ckReplay * 1000)} ET`; $("ckBadge").style.top = $("pagebar").offsetHeight + 4 + "px"; }      // under the page's bar, however many rows its chips take
  $("ckGau").innerHTML = ckReplay != null ? `<div class="expl">Gauges show the latest calculation; they are not saved for past times.</div>`
    : ckGauges(k.s).map(g => ckGaugeHtml(g)).join("") + ckVixGauge();
  $("ckGauSub").textContent = ckReplay == null ? `as of ${asof} ET${ph.old ? ` (${ph.old})` : ""}` : "";
  let fullFrom = null;                                     // the ribbon spans the whole session so far, even during a replay
  if(ckHm && ckHm._key === market && ckHm.candles.length){ if(!ckHm._starts) ckPrep(ckHm); fullFrom = ckHm._times[ckHm._starts[ckHm._starts.length - 1]]; }
  // whose session it is: one that began the evening before is the next day's. On a weekend or a holiday it is the last one that traded, and
  // this calculation holds neither its touches nor its level moves (26 Dec 2026: Thursday's price, unnamed, with "0 first touches")
  const rDay = fullFrom == null ? null : etDay(new Date((fullFrom + 6 * 3600) * 1000)), dS = rDay && calDay(rDay), over = fullFrom != null && sinceMs / 1000 > fullFrom + 60;
  const ev0 = ((news && news.events) || [])[0], noEv = noCal() ? "calendar unavailable" : !news ? "calendar loading" : ev0 && rDay && etDay(new Date(ev0.time)) > rDay ? "its releases are no longer in the calendar" : "";
  const lw = lwOf(market), tests = lw && fullFrom != null && lw.from < fullFrom + 3600 && lw.to > fullFrom ? lw.tests : null;      // of the session on the timeline
  const noTc = counted || tests ? "" : over ? "first touches: Alpha Ledger, Past levels" : ph.key === "unknown" ? "first touches unavailable: session times unavailable"
    : !dS ? "no cash session, so no first touches" : Date.now() < Date.parse(dS.open) ? `first touches count from the ${etTime(dS.open)} open` : tNote;
  // the ribbon and the slider end at ckRibEnd; during a replay at the end they had when it started, so the thumb stays put
  const end = ckReplay != null && ckRpEnd != null ? ckRpEnd
    : (ckRpEnd = ckRibEnd(Date.now() / 1000, stateAt(Date.now()), ckHm && ckHm._key === market && ckHm.candles.length ? ckHm.candles[ckHm.candles.length - 1][0] : null));
  if(document.activeElement !== $("ckRp")) $("ckRib").innerHTML = ckRibbon(fullFrom, Math.max(end, ph.close ? Date.parse(ph.close) / 1000 : 0), end, (news && news.events || []).filter(e => e.country === "USD" && e.impact === "High"), touches, dS && dS.open, line, wait,
    {bars: ckHm && ckHm._key === market && fullFrom != null ? ckHm.candles.filter(c => c[0] >= fullFrom) : [], open: k.S && k.S.open ? ckLevels(k.S.open) : [], close: dS && dS.close, moves: k.S && chgFold(k.S.changes || []),
      name: rDay && dayName(rDay), over, noEv, noTc, tests});
  ckWire();
  const chg = ckReplay != null && k.S ? {changes: (k.S.changes || []).filter(c => Date.parse(c.t) / 1000 <= ckReplay), since: k.S.since, at: ckReplay * 1000} : k.S;
  $("ckChg").innerHTML = ckChanges(chg && k.hx ? {...chg, changes: [...(chg.changes || []), ...lwPassed(k.hx).map(n => ({t: new Date(n.t).toISOString(), what: "heavy", frm: n.frm, to: n.to, says: n.why}))]} : chg);
  // its newest line stands in the first screen too: the card is under the chart. The time, the moves and how often each went back and forth; the reasons are in the
  // card and in the line's own hover. "Not confirmed" comes before the moves there, so it is never the part without room
  const first = $("ckChg").firstElementChild, nw = $("ckNew"), at1 = first.querySelector(".ck-ct"); nw.innerHTML = `<span class="eyebrow">What changed</span>${at1 ? first.innerHTML : first.outerHTML}`;
  nw.title = at1 ? [at1.textContent, ...[...first.querySelectorAll(".ck-chg")].map(c => [...c.children].map(e => e.textContent).join(" "))].join("\n") : first.textContent;
  if(at1) nw.querySelector(".ck-ct").after(...nw.querySelectorAll(".dim .ck-cw"));
  nw.querySelectorAll(".ck-chg .ck-cw").forEach(e => { const n = e.querySelector(".chg-n"), x = n && /^\d+×/.exec(n.textContent); if(x) e.replaceWith(Object.assign(document.createElement("span"), {className: "ck-x", textContent: x[0]})); else e.remove(); });
  ckNewFit(); ckGoSee.observe(nw);
  $("ckClk").innerHTML = ckClock(ckReplay != null ? null : k.M && k.M.clock, ckReplay != null);
  if(ckMode === "mc") $("ckMc").innerHTML = ckMission();
  // the chart. Its line says what the candles are and whose levels these are; holes in the candles and the snapshots behind the hover stand in its own hover
  const est = ckEst(ckShown()), drawn = ckView && ckView._key === market && ckView.candles.length;
  $("ckChSub").textContent = drawn ? timesWhole(ckChartSays(k, asof, est)) : "";
  $("ckChSub").title = drawn ? ckChartTitle(est, ckTf) : "";
  if(!ckOn()) ckWeights = rows.map(r => ({...r, css: lcVar(r.css), tone: lcVar(r.tone), since: ckRowSince(r, k)}));      // the ladder's own rows: in focus its three
  if(ckHm && ckHm._key === market && window.LightweightCharts && ckScreen === "chart"){
    if(!ckHm.candles.length && !ckHm.columns.length){ $("ckMsg").textContent = "No candles or GEX history yet."; $("ckMsg").hidden = false; return; }
    // the chart keeps the whole day's data and its zoom; a replay only moves the curtain over what came after it, so
    // dragging the ribbon redraws nothing heavy (owner, 11 Dec 2026: the chart lagged and jumped while dragging)
    const h = ckShown(); if(!ckDrag || !h._cols) hmPrep(h, ckEst(h));
    if(!ckDrag){ $("ckMsg").hidden = true; CKC.draw(); CKC.update(); }
    CKC.clock();
    const se = CKC.series;
    ckCurtainAt(ckReplay);
    // on a past time no later bar sets the price axis (the provider reads the replay
    // time when the chart asks; the library ignores an undefined option, so it is never unset, it returns its own range live)
    se.applyOptions({autoscaleInfoProvider: own => ckReplay == null ? own() : ckRange(ckReplay)});
    if(CKC.vwSeries) CKC.vwSeries.applyOptions({autoscaleInfoProvider: own => ckReplay == null ? own() : null});
    drLoad(); CKC.update();                                  // the day's readings: since when each level has stood there
  }
}
