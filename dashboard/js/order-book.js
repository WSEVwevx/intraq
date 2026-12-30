// Level 2 beside the price: the orders waiting in QQQ (for NQ) or SPY (for ES) on Nasdaq and NYSE Arca, in Director as bars at the futures price they stand at
// (gexpro/order_book.py). This PC only, and only with the owner's moomoo login (Settings, Level 2). Asked once a second while a live picture is on screen.
let obLogin = null, obBook = null, obBusy = false, obPause = 0;      // how the login stands; the newest book, with the time it came
const OB_OLD = 6000;                                          // ms: an older one is not drawn as now
const obSize = q => q >= 9950 ? Math.round(q / 1000) + "k" : q >= 1000 ? (q / 1000).toFixed(1) + "k" : String(Math.round(q));
const obStep = px => [1, 2, 5, 10, 20, 50, 100, 200].find(n => n * px >= 6) || 500;      // cents in a bar: as few as make it 6 pixels high

// the bars, `n` cents each: {side, lo, hi, q}. Only whole ones: where a part of its prices is past the reach, not all of its orders are known. The one
// in which the market stands has a part of each side, up to its middle
function obBars(b, n){
  const C = 100, w = n * C, at = p => Math.round(p * 1e4), lo = at(b.reach[0]), hi = at(b.reach[1]), by = new Map();
  for(const [side, p, q] of b.rows){
    const a = Math.floor(at(p) / w) * w, k = side + ":" + a; if(a < lo || a + w - C > hi) continue;
    if(!by.has(k)) by.set(k, {side, lo: Math.max((a - C / 2) / 1e4, side < 0 ? b.mid : 0), hi: Math.min((a + w - C / 2) / 1e4, side > 0 ? b.mid : Infinity), q: 0});
    by.get(k).q += q;
  }
  return [...by.values()].filter(x => x.hi > x.lo).sort((x, y) => x.lo - y.lo);
}
// which of them have their number: the heaviest on each side, and the one at the level the picture is about
function obTold(bars, level){
  const top = side => bars.filter(x => x.side === side).reduce((a, x) => !a || x.q > a.q ? x : a, null);
  return new Set([top(1), top(-1), level == null ? null : bars.find(x => x.lo <= level && level < x.hi)].filter(Boolean));
}
const obClock = t => new Date(t * 1000).toLocaleTimeString("en-US", {...ET, hour: "numeric", minute: "2-digit", second: "2-digit"});
const obWords = b => b.rows.length ? `${b.symbol} orders${b.venues.length === 1 ? ` on ${b.venues[0]} only` : ""}, ${obClock(b.t)}` : `${b.symbol} orders: ${b.why}`;

// Director calls it with its picture's measures: the bars stand at its right edge, as wide as `obCol` keeps clear of the names, and each level's line runs into
// the orders at its price. y: a price's height; full: what words keep clear of; level: the price the picture is about
const obCol = (m, W) => m.live && obBook && obBook.market === market && obBook.on && !obBook.shut ? Math.round(Math.min(W * .13, 110)) : 0;
function obDraw(cx, m, {y, W, low, u, full, soft, type, level}){
  const b = obBook; if(!b || b.market !== market || Date.now() - b.at > OB_OLD) return;      // of a login that ran out it goes on saying so
  const I = drInk("--ink"), I3 = drInk("--ink3"), P = drInk("--panel"), wide = 38 * u, room = (m.col || 0) + 18 - wide;
  let a = low, z = 46; cx.save(); cx.textBaseline = "middle"; cx.textAlign = "right";
  if(b.rows.length && m.col){
    const at = p => y(p * b.fut / b.mid), bars = obBars(b, obStep(at(b.mid) - at(b.mid + .01))).filter(x => at(x.hi) > 46 && at(x.lo) < low), most = Math.max(...bars.map(x => x.q)), told = obTold(bars, level == null ? null : level * b.mid / b.fut);
    for(const x of bars){ const Y = at(x.hi), h = Math.max(1, at(x.lo) - Y - 1), w = Math.max(1, x.q / most * room), on = told.has(x); a = Math.min(a, Y); z = Math.max(z, Y + h);
      cx.globalAlpha = on ? .8 : .4; cx.fillStyle = on ? I : I3; cx.fillRect(W - w, Y, w, h);
      if(on){ cx.globalAlpha = 1; cx.font = `400 ${Math.round(14 * u)}px ${type}`; const n = obSize(x.q), wn = cx.measureText(n).width + 8; cx.fillStyle = P; cx.fillRect(W - w - wn - 1, Y + h / 2 - 8 * u, wn, 16 * u); cx.fillStyle = I; cx.fillText(n, W - w - 5, Y + h / 2); } }
    if(bars.length) full.push([W - m.col - 18, a, m.col + 18, z - a]);
  }
  // whose orders they are and when, or why there are none
  cx.font = soft; const t = obWords(b), w = cx.measureText(t).width + 8, X0 = W - w - 4, [X, Y] = drSpot(w, 18, z > a ? [[X0, z + 6], [X0, a - 24], [X0, low - 20], [X0, 50]] : [[X0, low - 20], [X0, 50]], full, W, low, 1);
  full.push([X, Y, w, 18]); cx.globalAlpha = .88; cx.fillStyle = P; cx.fillRect(X, Y, w, 18); cx.globalAlpha = 1; cx.fillStyle = I3; cx.fillText(t, X + w - 4, Y + 9); cx.restore();
}

const obWant = () => page === "cockpit" && ckOn() && !document.hidden && drNow && drNow.live;
async function obAsk(q = ""){
  const r = await fetch("/api/order-book" + q, {cache: "no-store"});
  if(r.status === 404) return {on: false};                    // an app from before this page
  if(!r.ok) throw new Error(r.status);
  return r.json();
}
async function obTick(){
  if(obBusy || !obWant() || Date.now() < obPause || obLogin && !obLogin.on && !obOpen() && !(obLogin.ended && (!obBook || obBook.market !== market))) return;
  obBusy = true; const m = market;
  try {
    const b = obLogin = await obAsk("?market=" + m); if(b.on) obUrl = "";
    if(m === market){ obBook = b.on ? {...b, at: Date.now()} : b.ended ? {market: m, symbol: CK_ETF[m], rows: [], why: "the sign-in ran out, connect again in Settings", at: Infinity} : null; drSoon(); }
  } catch(e) { obPause = Date.now() + 5000; }
  obBusy = false;
}

// Settings: connect and disconnect
let obUrl = "", obBad = "", obTill = 0;                       // moomoo's page while it is open, why it did not, and how long its answer is waited for
const obOpen = () => !!obUrl && Date.now() < obTill;          // here and in Director: Settings may be left before the sign-in is done
function obCard(){
  const s = obLogin || {}, when = t => { const d = new Date(t); return d.toLocaleDateString("en-US", {...ET, month: "short", day: "numeric"}) + ", " + etTime(d); };
  $("obSub").textContent = s.on ? `connected since ${when(s.since)} ET` : "not connected";
  $("obSay").innerHTML = obBad ? esc(`Not connected: ${obBad}.`) : obUrl && !s.on ? `Sign in on moomoo's page and allow only market data (quote:read). <a href="${esc(obUrl)}" target="_blank" rel="noopener">Open the page again</a>`
    : s.on ? esc(`Orders waiting in QQQ and SPY, beside the price in Director, at night too while the exchanges show them.${s.why ? ` Now: ${s.why}.` : ""}`)
    : esc(`${s.ended ? `The sign-in ran out on ${when(s.ended)} ET. ` : ""}Orders waiting in QQQ and SPY, beside Director's price. Needs your own free moomoo login.`);
  $("obBtn").textContent = s.on ? "Disconnect" : "Connect moomoo";
}
async function obLook(){
  try { obLogin = await obAsk(); } catch(e) {}
  if(obLogin && obLogin.on) obUrl = "";
  obCard(); if(obOpen() && page === "settings") setTimeout(obLook, 2000);
}
async function obPress(){
  const off = obLogin && obLogin.on; obBad = ""; $("obBtn").disabled = true;
  try {
    const r = await (await fetch(off ? "/api/order-book/off" : `/api/order-book/connect?port=${location.port || 80}`, {method: "POST", headers: {"X-GEX-Action": "1"}})).json();
    if(off){ obLogin = r; obBook = null; } else if(r.url){ obUrl = r.url; obTill = Date.now() + 60 * 60000; window.open(obUrl, "_blank", "noopener"); setTimeout(obLook, 2000); } else obBad = r.error || "no answer";
  } catch(e) { obBad = "no answer from INTRAQ on this PC"; }
  $("obBtn").disabled = false; obCard();
}
$("obCard").hidden = STATIC;
if(!STATIC){ $("obBtn").onclick = obPress; setInterval(obTick, 1000); }
