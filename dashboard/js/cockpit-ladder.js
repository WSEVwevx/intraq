// The Cockpit's levels: one list for the chart, the ladder and the map (ckRows, by weight ckWeight), what is said of each, its band,
// its first touch, a line of the ladder, and mission control (NQ and ES side by side).

const CK_TOUCH = 0.01, CK_MOVE = 0.25, CK_HZ = 15;   // the track record's first-touch rule (trackrecord/reactions.py TOUCH, MOVE) at 15 minutes
const CK_FAR = 2;                                   // a level beyond 2σ dims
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
// never touched at that time: the ladder said "C2: broke 9:54 AM" of a level first computed that evening (21 Dec 2026)
function ckKept(touches, open, now, sigma){
  const out = {}, was = Object.fromEntries(open);
  for(const [name, L] of now) if(touches[name] && L != null && was[name] != null && Math.abs(L - was[name]) <= 0.03 * sigma) out[name] = touches[name];
  return out;
}
// the Cockpit's levels, the highest first: one list for the chart, the ladder, the map and the next level each way (until 28 Dec 2026 the ladder told levels
// two points apart that the chart and TradingView draw as one). Each row of ckWeight with its state. k: {lv, shares, price, sigma, flip, tests: what price did at the
// levels by the level watch's rule (watch.js), or null: then the open's first touches count}. over: since when price is past it (ms)
function ckRows(k, touches = {}, open = 0){
  return ckWeight(k.lv, k.shares, k.price, k.flip).map(r => {
    const pts = k.price == null ? null : r.p - k.price, sig = pts != null && k.sigma > 0 ? pts / k.sigma : null, v = k.tests && k.tests.findLast(v => drSame(v.price, r.p) || drSame(v.price, r.own[r.names[0]])), t = k.tests ? null : r.names.map(n => touches[n]).find(x => x && x.broke != null);
    const over = v && v.ended === "through" ? v.end * 1000 : t ? open + t.broke * 60000 : null;
    return {...r, name: r.names.join(" · "), pts, sig, over, state: over != null ? "broken" : sig != null && Math.abs(sig) > CK_FAR ? "dim" : "",
      weak: r.names.every(n => (r.share == null ? CK_RANK : /^[CP][1-9]$/).test(n)) && !wtSize(r.share)};      // small type: a rank with under a tenth, as on the chart
  });
}
// the first expiry's weaker ranks (C3 to C7, P3 to P7) by name, those that hold a twentieth of the strongest's modeled gamma or more: the ones the
// TradingView indicator gives a line, by the same rule (thinLevels). 28 Dec 2026, the owner with both charts side by side: P3, P4 and P6 were missing here
const CK_RANK = /^[CP][3-9]$/, ckRanks = M => Object.fromEntries(rankedLevels(M).filter(([n]) => CK_RANK.test(n)));
// the levels drawn: the nine watched ones, then the weaker ranks. flip: what the first expiry's flip is called now (flipName)
function ckLevels(lv, flip = "0DTE flip"){ return [["CW", lv.CW], ["C1", lv.C1], ["C2", lv.C2], ["ZG", lv.ZG], [flip, lv.flip], ["P1", lv.P1], ["P2", lv.P2], ["PW", lv.PW], ["Ab1", lv.Ab1], ...Object.entries(lv).filter(([n]) => CK_RANK.test(n))]; }
// the levels by weight, one row for each price, joined as the TradingView indicator joins them: in its order each level joins the nearest row within 0.03% of
// the price; the first at a price gives the colour and the dash, the first with a share the bar. The row stands at the strike whose share its bar shows (29 Dec
// 2026: until then at the first one's price, so a bar stood up to 0.03% from its strike), without a bar at the first one's price; own: the price of each name.
// Who joins is measured from the first one's price, which stays, so a row that moves to its strike changes no other. One with under a twentieth of the
// strongest's share gets no line, and at another's price only its name: no bar, and that line stays (the page has no C3 to C7 so small, TradingView does). Ab1 has a row only where nothing else stands: the indicator leaves it out. The heaviest line of all expiries (lv.heavy)
// comes last: its share is of another whole, so it brings none, and at a level's price it is that level's row (heavy)
const CK_ORDER = ["C1", "P1", "CW", "PW", "ZG", "C2", "P2", "flip", "C3", "C4", "C5", "C6", "C7", "P3", "P4", "P5", "P6", "P7"], CK_WORDS = {CW: "call wall", PW: "put wall", ZG: "zero gamma"}, CK_HEAVY = "Heaviest line";
// the rows themselves, for the ladder and Director. near(a, b): b joins the row that began at a. by: the name whose share the bar shows
function lvJoin(lv, shares, near){
  const of = shares || {}, top = Math.max(0, ...Object.values(of)), thin = n => of[n] < THIN * top, rows = [];
  for(const n of [...CK_ORDER.filter(n => !thin(n)), ...Object.keys(of).filter(thin), "Ab1", "heavy"]){
    const p = lv[n]; if(p == null || !isFinite(p)) continue;
    let r = rows.filter(r => near(r.a, p)).sort((a, b) => Math.abs(a.a - p) - Math.abs(b.a - p))[0]; if(!r) rows.push(r = {a: p, p, names: [], own: {}, share: null, by: null});
    r.names.push(n); r.own[n] = p; if(r.share == null && of[n] != null && (r.names.length < 2 || !thin(n))) Object.assign(r, {p, share: of[n], by: n});
  }
  return rows.map(r => ({...r, thin: r.names.every(n => thin(n) || n === "Ab1" || n === "heavy") && thin(r.names[0])}));
}
function ckWeight(lv, shares, price, flip = "0DTE flip"){
  const tol = 3e-4 * (price || 0), called = n => n === "flip" ? flip : n === "heavy" ? CK_HEAVY : n, tone = n => n[0] === "C" ? "--pos" : n[0] === "P" ? "--neg" : n === "Ab1" ? "--ag" : n === "heavy" ? "--ink2" : "--zg";
  const rows = lvJoin(lv, shares, (a, b) => Math.abs(a - b) <= tol).map(r => { const n = r.names[0], heavy = r.names.includes("heavy"), names = r.names.filter((n, i) => !i || n !== "Ab1" && n !== "heavy");
    return {p: r.p, names: names.map(called), own: Object.fromEntries([...names, ...(heavy ? ["heavy"] : [])].map(n => [called(n), r.own[n]])), css: tone(n), tone: tone(r.by ?? n), share: r.share, dash: n === "ZG" || n === "flip", ...(heavy ? {heavy} : {}), ...(r.thin ? {line: false} : {})}; });
  const say = (r, words) => { const t = r.names.map(n => words ? CK_WORDS[n] || n : n === flip ? "flip" : n).join(", "); return t[0].toUpperCase() + t.slice(1); };
  return rows.sort((a, b) => b.p - a.p).map(r => ({...r, says: r.names[0] === CK_HEAVY ? [CK_HEAVY, "Heaviest"] : [say(r, true), say(r, false)]}));
}
// focus: the three rows nearest to price, in every picture and in both markets
const ckNearest = (rows, px) => ckMode !== "focus" || px == null ? rows : [...rows].sort((a, b) => Math.abs(a.p - px) - Math.abs(b.p - px)).slice(0, 3).sort((a, b) => b.p - a.p);
// the names of a row whose own price is another than the row's, each with it: "zero gamma 21,003.25"; "" where all stand at one price
const ckOff = (r, n) => r.own && r.own[n] != null && num(r.own[n], 2) !== num(r.p, 2);
function ckOwn(r){ const off = Object.keys(r.own || {}).filter(n => ckOff(r, n)); return off.length ? `At a price of its own here: ${off.map(n => `${CK_WORDS[n] || (n === CK_HEAVY ? "heaviest line" : n)} ${num(r.own[n], 2)}`).join(", ")}.` : ""; }
// what stands behind a level, a sentence each, for the pointer: its share, what a wall or a crossing is, since when a level has stood there, its band. asof: the calculation's time (ms); the
// share is an average since the names are held (studies/name_hold/v1.json: used_from)
const ckAvg = asof => `, strikes nearby included${asof >= Date.UTC(2027, 0, 4) ? "; in the cash session an average of the last minutes" : ""}.`;
function ckFacts(k, r, bands){
  const near = ((k.M && k.M.extras) || {}).nearest || {}, since = ckRowSince(r, k), today = ckReplay == null && near.label === "0DTE";
  const hv = r.heavy && k.hx && k.hx.heaviest, by = hv && lwSold(lwLine(k.hx)), wall = (is, key, way) => `${is}. It can stay about 15 minutes after price went past it.${ckReplay == null ? wallPast(k.M && k.M[key], way) : ""}`;
  return [hv && `The heaviest line of all expiries${hv.share == null ? "" : `: ${wtPct(100 * hv.share)} of their modeled net gamma, strikes beside it included`}.`, by && `${by.title}, ${by.list}.`, r.share != null && `${wtPct(r.share)} of ${today ? "the modeled net gamma that expires today" : "the first expiry's modeled net gamma"}${ckAvg(Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof))}`, ckOwn(r),
    r.names.includes("CW") && wall("Call wall: the strike at or above price with the most call gamma, all expiries", "call_wall", "above"), r.names.includes("PW") && wall("Put wall: the strike at or below price with the most put gamma, all expiries", "put_wall", "below"),
    r.names.includes("ZG") && "Zero gamma: where the modeled gamma of all expiries changes sign, an estimate.", r.names.some(n => /flip$/i.test(n)) && `${k.flip}: where the first expiry's modeled gamma changes sign, an estimate.`,
    r.names[0] === CK_HEAVY ? `It has the name since ${since ? `${tmET(since)} ET` : "before the futures reopened"}.` : since === null ? "A level has stood here since before the futures reopened." : since ? `A level has stood here since ${tmET(since)} ET.` : "", ckBandTip(bands, r, k.sigma)].filter(Boolean);
}
const ckTell = q => { if(q.fold) return `Outside the picture: ${q.fold.map(f => `<b>${num(f.p, 0)}</b> ${esc(f.says[0])}${f.share == null ? "" : " " + wtPct(f.share)}`).join(", ")}`; if(!q.names) return ""; const k = ckState(); return `<b>${num(q.p, 2)}</b> · ${esc(q.says[0])}<br><span class="c-ink3">${ckFacts(k, q, ckReplay == null ? ckBandsOf(k) : null).map(esc).join("<br>")}</span>`; };
// since when a level has stood at price p without a break (ms), from the day's own readings; null: before the futures reopened, undefined: not known yet, 0: the readings did not come (its line
// then goes through the whole picture, and nothing is said)
function ckSince(p, k){
  const D = drGot[market], asof = Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof); if(!D || !D.steps) return D && D.bad ? 0 : undefined;
  const t = ckReplay != null ? ckReplay * 1000 : Date.now(), s = drSince(D.steps, p, t); return s == null ? Math.min(t, asof) : s <= D.a ? null : s;
}
// a line that is only the heaviest one: since when it has the name
const ckRowSince = (r, k) => r.names[0] !== CK_HEAVY ? ckSince(r.p, k) : k.hx.heaviest.since <= k.hx.from ? null : k.hx.heaviest.since * 1000;
// the orders that wait now at a price of m, in level 2's reach: [for a row, a sentence, twice the usual or more], or null when they are not known (level-bubbles.js: no
// login, too far from price, the other market). The ladder and the alerts say it with these words
function ckWait(p, m = market){
  const o = m === market && !STATIC && typeof lbOrders === "function" ? lbOrders(p) : null; if(!o || !(o.shares >= 0)) return null;
  const n = obSize(o.shares), x = o.times == null ? "" : o.times.toFixed(1);
  return {row: `${n} waiting${x && `, ${x}×`}`, brief: `${n}${x && `, ${x}×`}`, says: `${CK_ETF[m]} orders for ${n} shares wait there now on Nasdaq and NYSE Arca${x && `, ${x} times what usually waits near price`}.`, big: o.times >= 2};
}
// the ladder's rows get them once a second, each in its own place: that place is in the row's lower half, under the bar and its share, and takes no room, so no row moves. Never on a replayed moment
function ckWaits(){
  if(STATIC || page !== "cockpit" || document.hidden) return;
  const fresh = [];
  for(const e of $("ckLad").querySelectorAll(".ck-ow")){
    const w = ckReplay == null ? ckWait(+e.dataset.p) : null, row = e.closest(".ck-row"), t = w ? w.row : "", tip = [w && w.says, row.dataset.tip].filter(Boolean).join("\n");
    if(e.dataset.t !== t || +e.dataset.w !== row.clientWidth){ e.textContent = e.dataset.t = t; e.dataset.w = row.clientWidth; if(t) fresh.push([e, row.querySelector(".ck-n"), w.brief]); }
    e.classList.toggle("much", !!w && w.big);      // not "big": the cards' large number has that name, and its margin
    if(row.title !== tip && (!row.title || !row.matches(":hover"))) row.title = tip;      // a card that is being read stays as it is
  }
  // a long name leaves no room for the word: the number alone, as its card says the rest. All are measured before one is changed
  const right = n => { const r = document.createRange(); r.selectNodeContents(n); return r.getBoundingClientRect().right; };
  for(const [e, , brief] of fresh.filter(([e, n]) => n && e.getBoundingClientRect().left < right(n) + 4)) e.textContent = brief;
}
if(!STATIC) setInterval(ckWaits, 1000);
// one line of a ladder: the names, the bar and the share that the chart draws the level by, the price. more: the heaviest line's second line. orders: with a
// place for the orders waiting there (ckWaits)
function ckRowHtml(r, tip = "", cls = "", more = "", orders = false){
  return `<div class="ck-row ${r.state}${r.weak ? " weak" : ""}${cls}"${tip ? ` title="${esc(tip)}"` : ""}${orders ? ` data-tip="${esc(tip)}"` : ""}><span class="ck-n">${ckNames(r)}</span><span class="ck-mid2">${r.share == null ? "" : `<svg class="ck-bar" viewBox="0 0 100 4" preserveAspectRatio="none"><rect width="${Math.max(2, Math.min(100, 2 * r.share)).toFixed(1)}" height="4" class="${r.tone.slice(2)}"/></svg>`}${orders ? `<span class="ck-ow" data-p="${r.p}"></span>` : ""}</span><span class="ck-sh">${r.share == null ? "" : wtPct(r.share)}</span><b class="ck-p">${num(r.p, 0)}</b>${more ? `<span class="ck-hv">${esc(more)}</span>` : ""}</div>`;
}
const ckHeavy = (r, x) => r.heavy && x ? lwRow(x, r.names[0] !== CK_HEAVY) : "";
// mission control: NQ and ES side by side, each with its regime and the nearest levels
function ckMission(){
  return ["NQ", "ES"].map(m => {
    const w = data && (data.workers.find(x => x.market === m && x.result)), r = w && w.result;
    if(!r) return `<div class="ck-mcm"><h2>${m}</h2><div class="expl">Unavailable: no calculation for ${m}.</div></div>`;
    const M = r.mapped || r.summary, em = (M.extras || {}).expected_move || {}, sg = em.daily_points_fut ?? em.daily_points, x = lwOf(m), lv = {...(r.session && r.session.levels), ...ckRanks(M), heavy: x && x.heaviest ? x.heaviest.price : null};
    const q = ckNowPx(m, r), px = q ? q.price : M.futures_equiv_of_ref ?? M.ref_price;
    const rows = ckRows({lv, shares: levelShares(M), price: px, sigma: sg, flip: flipName(Date.now(), (M.extras || {}).nearest)}).sort((a, b) => Math.abs(a.pts) - Math.abs(b.pts)).slice(0, 5).sort((a, b) => b.p - a.p);
    return `<div class="ck-mcm"><h2>${m} <span class="ck-tag">${q ? `<span data-pxs="${m}">${esc(q.src)}</span> · <span data-pxt="${m}">${esc(ckAtTxt(q))}</span> ET` : "reference price"}</span></h2>
      <div class="ck-mcn"><b class="ck-big" data-px="${m}">${q ? ckPxTxt(m, q) : num(px, 2)}</b><b class="ck-big ${{POSITIVE: "pos", NEGATIVE: "neg"}[lv.regime || M.regime] || "dim"}">${{POSITIVE: "+γ", NEGATIVE: "−γ"}[lv.regime || M.regime] || "<small>No clear regime</small>"}</b></div>
      ${rows.map(r => ckRowHtml(r, ckOwn(r), "", ckHeavy(r, x))).join("")}
      <span class="ck-tag">levels as of ${esc(tmET(Date.parse(r.summary.asof)))} ET${emWindow(em) ? " · σ " + emWindow(em) : ""}</span></div>`;
  }).join("");
}

// the level bands (gexsys/bands.py): the 80% range of each level when open interest changes more or less than usual, and other quotes and ETF ratios are drawn
const CK_BAND_KEY = {"0DTE flip": "flip", Flip: "flip"}, CK_GROUP = {oi: "OI", iv: "IV", ratio: "ETF ratio"};
function ckBandsOf(k){
  const w = curW(), b = w && w.result && w.result.bands;
  return b && b.status === "ok" && b.units === "futures" && k.s && b.chain === k.s.chain ? b : null;
}
function ckBandFor(bands, r){
  if(!bands) return null;
  for(const n of r.names){ const v = bands.levels[CK_BAND_KEY[n] || n]; if(v) return v; }
  return null;
}
// in words, for the pointer (28 Dec 2026: a line of it under every level, and a stripe of it on the chart, were too much to read); "" without one
function ckBandTip(bands, r, sigma){
  const v = ckBandFor(bands, r);
  if(!v) return "";
  const n = (r.names || []).find(n => bands.levels[CK_BAND_KEY[n] || n]), of = n && ckOff(r, n) ? ` of ${CK_WORDS[n] || n}` : "";      // the row can stand at another one's price
  const wide = sigma > 0 && v.p90 - v.p10 > 0.5 * sigma, by = Object.entries(v.width_by_group || {});
  const tip = `80% band${of} ${num(v.p10, 0)}–${num(v.p90, 0)}${wide ? ", a wide one" : ""}: how far the level moves when open interest changes more or less than it usually does, and other quotes and ratios are drawn (model, ${bands.draws} draws) · as of ${tmET(Date.parse(bands.asof))} ET${v.most ? ` · ${CK_GROUP[v.most] || v.most} moves it most` : ""} · width when only one input moves: `
    + (by.length ? by.map(([g, x]) => `${CK_GROUP[g] || g} ${num(x, 0)} pts`).join(", ") : "none")
    + Object.entries(bands.groups || {}).filter(([, g]) => !g.on).map(([n, g]) => ` · ${CK_GROUP[n] || n} not drawn: ${g.why}`).join("")
    + ckBandHeld(bands.groups && bands.groups.iv);
  // outside its own band: a held wall (gexsys/steady.py), now and then a strike that ranks just before others
  const out = v.point == null ? "" : v.point < v.p10 - 0.01 ? "below" : v.point > v.p90 + 0.01 ? "above" : "";
  const side = out ? ` · the level sits ${out} its own band: ${v.held ? "a level stays until another is clearly stronger for some minutes, each draw takes its own" : `nine draws in ten put it ${out === "below" ? "higher" : "lower"}`}` : "";
  const nc = v.no_crossing ? ` · no crossing in ${Math.round(v.no_crossing * 100)}% of draws` : "";
  return tip + side + nc + ".";
}
// the share of gamma whose IV the bands held (no strike of its expiry has a quote to draw it from)
function ckBandHeld(iv){
  if(!iv || !iv.on || iv.held_share == null) return "";
  const p = x => `${Math.round(100 * x)}%`;
  return ` · IV held (not drawn) for ${p(iv.held_share)} of the gamma` + (iv.held_share_nearest != null ? `, ${p(iv.held_share_nearest)} of the nearest expiry's` : "");
}
const ckNames = r => r.names.map(n => `<b class="${/^C/.test(n) ? "c-pos" : /^P/.test(n) ? "c-neg" : ""}">${esc(n)}</b>`).join(" · ");
