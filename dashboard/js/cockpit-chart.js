// The Cockpit's price chart (CKC, drawn by heatChart in chart.js): its candle size, the line above it, and the switch between chart,
// Director, Telescope, Auction and Tandem.

// the price chart's candle size and Director's (owner, 28 Dec 2026), each this browser's own choice. The page's touches, timeline and prices stay on the minutes
const CK_TF = ["1m", "2m", "3m", "5m", "15m"], DR_TF = ["1m", "5m"];
const tfKept = (key, all) => { const t = store.get(key); return all.includes(t) ? t : all[0]; };
const tfMark = (id, t) => [...$(id).children].forEach(b => b.setAttribute("aria-selected", String(b.dataset.k === t)));
let ckTf, drTf, ckBars = null;
const ckStep = () => parseInt(ckTf, 10) * 60;
// what the chart draws: the 1-minute data itself, or its candles of the chosen size, made once for each answer
function ckShown(){
  if(!ckHm || ckTf === "1m") return ckHm;
  return ckBars && ckBars._of === ckHm && ckBars.tf === ckTf ? ckBars : ckBars = hmGroup(ckHm, parseInt(ckTf, 10));
}
// of the view that shows; a size Director does not have opens the price chart
function ckSetTf(t){
  const film = ckOn() && DR_TF.includes(t), view = film ? "director" : "chart";
  if(film) store.set("gex.drtf", drTf = t); else store.set("gex.cktf", ckTf = t);
  tfMark("ckTfs", ckTf); tfMark("drTfs", drTf); CKC.reset();
  if(page !== "cockpit" || ckScreen !== view) ckSetView(view); else if(data) renderCockpit();
}
for(const id of ["ckTfs", "drTfs"]) $(id).onclick = e => { const b = e.target.closest("button"); if(b) ckSetTf(b.dataset.k); };
// as stored: at the start, and in a window of its own (Director popped out, a Sandbox tile) when the page's choice changes
function ckTfRead(){
  ckTf = tfKept("gex.cktf", CK_TF); drTf = tfKept("gex.drtf", DR_TF);
  tfMark("ckTfs", ckTf); tfMark("drTfs", drTf);
}
ckTfRead();
// the countdowns, on the page that shows
const ckClocks = () => page === "heatmap" ? HMC.clock() : page === "cockpit" && ({director: drCount, telescope: teClock, auction: auClock, tandem: tdClock}[ckScreen] || CKC.clock)();
const CKC = heatChart($("ckChart"), $("ckTip"), $("ckMsg"), {data: () => ckShown(), span: () => "today", showLv: () => false, showVw: () => true, heat: () => false,   // a clean chart (owner, 9 Dec 2026)
  layer: at => new LbLayer(at), first: p => ckOver("chart", p),      // the level bubbles and the orders waiting beside the price
  weight: () => ckWeights, tell: q => ckTell(q), now: (px, end) => ckTagPx(px, end), redraw: () => renderCockpit(), until: () => ckReplay, est: ckEst, key: () => market});
// what the pointer reads before anything else in a picture: a bubble, then (when it is on no name or line) the orders waiting
const ckOver = (view, p) => { if(lbPick >= 0) lbHide(); const s = lbHit(view, p); lbMark(s); return s ? lbHtml(s) : obTell(p); };
// the chart's place: Director (director.js), the price chart, Telescope (telescope.js), Auction (auction.js, this PC only) or Tandem (tandem.js), by the buttons along the card's edge or V,
// one after the other. This browser remembers it
const CK_VIEWS = [["director", "Director"], ["chart", "Price chart"], ["telescope", "Telescope"], ...(STATIC ? [] : [["auction", "Auction"]]), ["tandem", "Tandem"]], ckViewOf = v => CK_VIEWS.some(x => x[0] === v) ? v : "director";
let ckScreen = EMBED ? {"cockpit.director": "director", "cockpit.telescope": "telescope", "cockpit.auction": "auction", "cockpit.tandem": "tandem"}[EMBED.card] || "chart" : ckViewOf(store.get("gex.ck.screen", "director"));
const ckOn = () => ckScreen === "director";
const ckMark = () => { for(const [v, c] of [["director", "ck-film"], ["telescope", "ck-tele"], ["auction", "ck-auct"], ["tandem", "ck-tand"]]) $("cockpitView").classList.toggle(c, ckScreen === v); };
ckMark();
document.querySelectorAll(".ck-chart").forEach(c => { c.insertAdjacentHTML("beforeend", `<div class="ck-swap" role="tablist" aria-orientation="vertical" aria-label="The chart's place">${CK_VIEWS.map(([v, name]) => `<button type="button" role="tab" data-v="${v}" aria-selected="${v === c.dataset.v}" title="${name} (V: the next view)">${name}</button>`).join("")}</div>`);
  c.querySelectorAll(".ck-swap button").forEach(b => b.onclick = () => { if(b.dataset.v !== ckScreen) ckSetView(b.dataset.v); }); });
function ckSetView(v = CK_VIEWS[(CK_VIEWS.findIndex(x => x[0] === ckScreen) + 1) % CK_VIEWS.length][0]){
  const held = document.activeElement && !!document.activeElement.closest(".ck-swap");
  store.set("gex.ck.screen", ckScreen = v); ckMark(); if(page !== "cockpit") return setPage("cockpit");
  drFree(); CKC.reset(); if(data) renderCockpit(); if(v === "chart") loadCockpit(); settle();      // the chart's library loads now, on the first time
  if(held) document.querySelector(`.ck-chart[data-v="${v}"] .ck-swap [data-v="${v}"]`).focus();
}
// the chart's line: how live its candles are, and the time of the levels. "delayed" and an old time are said where they are so
const ckChartTitle = (est, size) => timesWhole(`${hmAsOf(ckView, "1m", ckReplay == null, liveTail(est), size)}. A level's line starts when it came to stand at that price; its width, the percentage and the bar are its share of the first expiry's modeled net gamma.`);
function ckChartSays(k, asof, est, size = ckTf){
  const c = ckView.candles.at(-1), at = tmET(Math.max(c[0], ckView.last ? ckView.last[0] : 0) * 1000), n = est.filter(x => !x[5]).length, old = ckReplay == null ? overAge(Date.parse(k.s.asof), "levels") : k.rpOld;
  const cs = ckReplay != null ? `to ${tmET(ckReplay * 1000)} ET` : !est.length ? `delayed, last ${at} ET${(x => x ? ` (${x})` : "")(overAge((c[0] + 60) * 1000, "candles"))}` : n ? "live, partly estimated (faded)" : ckLive(market) ? "live" : `to ${tmET((est.at(-1)[0] + 60 * parseInt(size, 10)) * 1000)} ET`;
  return `${size} candles, ${cs} · levels of ${asof} ET${old ? ` (${old})` : ""}`;
}
