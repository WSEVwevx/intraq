// Level 2 beside the price: the orders waiting in QQQ (for NQ) or SPY (for ES) on Nasdaq and NYSE Arca, as bars at the futures price they stand at, wide with sizes in
// Director, narrow in the price chart, Telescope and Auction (gexpro/order_book.py). This PC only, and only with the owner's moomoo login (Settings, Level 2). Asked once a
// second while a live picture is on screen.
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

// Director calls it with its picture's measures (the other three pictures: obSlim): the bars stand at its right edge, as wide as `obCol` keeps clear of the names, and each level's line runs into
// the orders at its price. y: a price's height; full: what words keep clear of; level: the price the picture is about
const obCol = (m, W) => m.live && obBook && obBook.market === market && obBook.on && !obBook.shut ? Math.round(Math.min(W * .13, 110)) : 0;
// the bars, one painter for the four pictures: they end at `right`, the largest is `room` wide. top, low: where the picture begins and ends; level: the price it is about; each: what comes with a bar
function obPile(cx, b, {y, right, room, top, low, level = null, ink, faint, each}){
  const at = p => y(p * b.fut / b.mid), bars = obBars(b, obStep(at(b.mid) - at(b.mid + .01))).filter(x => at(x.hi) > top && at(x.lo) < low), most = Math.max(...bars.map(x => x.q)), told = obTold(bars, level == null ? null : level * b.mid / b.fut);
  for(const x of bars){ const Y = at(x.hi), h = Math.max(1, at(x.lo) - Y - 1), w = Math.max(1, x.q / most * room), on = told.has(x); cx.globalAlpha = on ? .8 : .4; cx.fillStyle = on ? ink : faint; cx.fillRect(right - w, Y, w, h); if(each) each(x, Y, h, w, on); }
  return bars;
}
// the places its caption may take, the first free one is it: under the bars and down from there, over them and up, then left of the names' column. Never in the row that names
// the levels above
function obSeats(a, z, X, col, low){
  const down = [], up = []; for(let y = z + 6; y <= low - 20; y += 4) down.push(y); for(let y = a - 24; y >= 50; y -= 4) up.push(y);
  const all = [...down, low - 20, ...up, 50]; return [...all.map(y => [X, y]), ...all.map(y => [X - col, y])];
}
// the caption and its place: [text, width, x, y]. Between many names there may be none for all of it: then without the word "orders", which fits beside them
function obCaption(b, wide, a, z, W, col, low, full){
  const all = [obWords(b), ...(b.rows.length ? [`${b.symbol}, ${obClock(b.t)}`] : [])].map(t => { const w = wide(t), [x, y] = drSpot(w, 18, obSeats(a, z, W - w - 4, col, low), full, W, low, 1); return [t, w, x, y]; });
  return all.find(([, w, x, y]) => full.every(([l, t, ww, hh]) => x >= l + ww || l >= x + w || y >= t + hh || t >= y + 18)) || all.at(-1);
}
function obDraw(cx, m, {y, W, low, u, full, soft, type, level}){
  const b = obBook; if(!b || b.market !== market || Date.now() - b.at > OB_OLD) return;      // of a login that ran out it goes on saying so
  const I = drInk("--ink"), I3 = drInk("--ink3"), P = drInk("--panel"), wide = 38 * u, room = (m.col || 0) + 18 - wide;
  let a = low, z = 46; cx.save(); cx.textBaseline = "middle"; cx.textAlign = "right";
  if(b.rows.length && m.col){
    const bars = obPile(cx, b, {y, right: W, room, top: 46, low, level, ink: I, faint: I3, each: (x, Y, h, w, on) => { a = Math.min(a, Y); z = Math.max(z, Y + h);
      if(on){ cx.globalAlpha = 1; cx.font = `400 ${Math.round(14 * u)}px ${type}`; const n = obSize(x.q), wn = cx.measureText(n).width + 8; cx.fillStyle = P; cx.fillRect(W - w - wn - 1, Y + h / 2 - 8 * u, wn, 16 * u); cx.fillStyle = I; cx.fillText(n, W - w - 5, Y + h / 2); } }});
    if(bars.length) full.push([W - m.col - 18, a, m.col + 18, z - a]);
  }
  // whose orders they are and when, or why there are none
  cx.font = soft; const [t, w, X, Y] = obCaption(b, t => cx.measureText(t).width + 8, z > a ? a : low, z > a ? z : low, W, (m.col || 0) + 18, low, full);
  full.push([X, Y, w, 18]); cx.globalAlpha = .88; cx.fillStyle = P; cx.fillRect(X, Y, w, 18); cx.globalAlpha = 1; cx.fillStyle = I3; cx.fillText(t, X + w - 4, Y + 9); cx.restore();
}

// the other three pictures: narrow bars without sizes in the free strip left of the names, never on a candle, a name, the clock or the price's tag, none on a past moment.
// The strip stands there from the first login on, so that a book that comes and goes moves no candle. v: {y, x0: where the names begin, end: where the picture's candles end, H}
const OB_STRIP = 30;
let obKept = !STATIC && store.get("gex.level2") === "1", obSpots = null;      // obSpots: what the pointer finds there
const obGap = () => obKept ? OB_STRIP : 0;
function obKeep(on){ if(on === obKept) return; obKept = on; store.set("gex.level2", on ? "1" : "0"); CKC.reset(); if(data && page === "cockpit") renderCockpit(); }
function obSlim(cx, {y, x0, end, H}){
  const b = obBook, right = x0 - 14; obSpots = null; if(!obGap() || !b || b.market !== market || ckReplay != null || Date.now() - b.at > OB_OLD || end != null && end > right - OB_STRIP + 8) return;
  const bars = []; if(b.rows.length){ cx.save(); obPile(cx, b, {y, right, room: OB_STRIP, top: 0, low: H, ink: lbInk().ink, faint: lbInk().ink3, each: (x, Y, h) => bars.push([Y, h, x])}); cx.restore(); }
  obSpots = {left: right - OB_STRIP - 4, right: right + 4, bars, b};
}
// what stands under the pointer in that strip
function obTell(p){
  const s = obSpots; if(!s || p.x < s.left || p.x > s.right || Date.now() - s.b.at > OB_OLD) return ""; const q = s.bars.find(([Y, h]) => p.y >= Y - 1 && p.y <= Y + h + 1), at = v => num(v * s.b.fut / s.b.mid, 2), x = q && q[2];
  return `${x ? `<b>${obSize(x.q)} ${s.b.symbol} shares wait ${x.side > 0 ? "below" : "above"} price</b><br>${at(x.lo)} to ${at(x.hi)}<br>` : ""}<span class="c-ink3">${esc(obWords(s.b))}</span>`;
}

const obWant = () => (EMBED ? ckSeen() : lbHere()) && !lbPast();      // in the page beside any picture, for the ladder and the alerts too; popped out or in a tile where the picture shows them (level-bubbles.js)
async function obAsk(q = ""){
  const r = await fetchFresh("/api/order-book" + q);
  if(r.status === 404) return {on: false};                    // an app from before this page
  if(!r.ok) throw new Error(r.status);
  return r.json();
}
async function obTick(){
  if(obBusy || !obWant() || Date.now() < obPause || obLogin && !obLogin.on && !obOpen() && !(obLogin.ended && (!obBook || obBook.market !== market))) return;
  obBusy = true; const m = market;
  try {
    const b = obLogin = await obAsk("?market=" + m); if(b.on){ obUrl = ""; obKeep(true); }
    if(m === market){ obBook = b.on ? {...b, at: Date.now()} : b.ended ? {market: m, symbol: CK_ETF[m], rows: [], why: "the sign-in ran out, connect again in Settings", at: Infinity} : null; lbDraw(); }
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
    : s.on ? esc(`Orders waiting in QQQ and SPY, beside the price in the Cockpit's pictures except Tandem and as the ring of a level bubble, at night too while the exchanges show them.${s.why ? ` Now: ${s.why}.` : ""}`)
    : esc(`${s.ended ? `The sign-in ran out on ${when(s.ended)} ET. ` : ""}Orders waiting in QQQ and SPY, beside the Cockpit's price. Needs your own free moomoo login.`);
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
    if(off){ obLogin = r; obBook = null; obKeep(false); } else if(r.url){ obUrl = r.url; obTill = Date.now() + 60 * 60000; window.open(obUrl, "_blank", "noopener"); setTimeout(obLook, 2000); } else obBad = r.error || "no answer";
  } catch(e) { obBad = "no answer from INTRAQ on this PC"; }
  $("obBtn").disabled = false; obCard();
}
$("obCard").hidden = STATIC;
if(!STATIC){ $("obBtn").onclick = obPress; setInterval(obTick, 1000); }
