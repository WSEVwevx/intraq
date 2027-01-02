// Auction, the fourth view of the Cockpit's chart place (owner, 29 Dec 2026: "deep research auction market theory and see if we can implement it", "absorption
// flow stuff visualized with bubbles"). A session as an auction on one price scale: at the left what the session before traded at each price, then the candles with
// value as it grew and a bubble where heavy size traded at a new low or high, at the right what this session traded. Counted by gexpro/auction.py; this PC only.

// ---------- Auction: the day's clock and its words (nothing of the page in here: tests/test_auction.py runs it in node)
const auLast = a => a.days[a.days.length - 1], auPrev = a => a.days[a.days.length - 2], auNight = a => auLast(a).date !== a.today;      // auNight: the next session has not opened
// the picture's places, [start (s), minutes, at night]: the session in the finer candles and the night in the bigger ones, the earlier part at the left. Every place
// is as wide as the next and is there from the start, so nothing moves while the day fills up
function auSlots(a, [fine, big]){
  const S = auLast(a), out = [], add = (from, to, m, night) => { for(let t = from; t < to; t += m * 60) out.push([t, Math.min(m, (to - t) / 60), night]); };
  if(!auNight(a)) add(a.from, S.from, big, true);
  add(S.from, S.until, fine, false);
  if(auNight(a)){ add(S.until, S.ends, big, true); add(a.from, a.open, big, true); }
  return out;
}
// the finest candles that find room in w pixels, [the session's, the night's] in minutes
const auSizes = (a, w) => [[5, 15], [10, 30], [15, 60]].find((z, i) => i === 2 || w / auSlots(a, z).length >= 4.2);
// the minutes [start, open, high, low, close, volume, live: 0 an estimate] in their places: [start, open, high, low, close, minutes, an estimate in it], or null
function auFill(slots, mins){
  const out = slots.map(() => null); let i = 0;
  for(const c of mins){
    while(i < slots.length && c[0] >= slots[i][0] + slots[i][1] * 60) i++;
    if(i === slots.length) break; if(c[0] < slots[i][0]) continue;
    const b = out[i], est = c[6] === 0;
    if(b){ b[2] = Math.max(b[2], c[2]); b[3] = Math.min(b[3], c[3]); b[4] = c[4]; b[6] = b[6] || est; } else out[i] = [slots[i][0], c[1], c[2], c[3], c[4], slots[i][1], est];
  }
  return out;
}
// where time t (s) stands, counted in places from the left; a time between two parts at the later one's start
function auAt(slots, t){ const i = slots.findIndex(s => t < s[0] + s[1] * 60); return i < 0 ? slots.length : i + Math.max(0, (t - slots[i][0]) / (slots[i][1] * 60)); }
const auPx = p => p.toLocaleString("en-US", {minimumFractionDigits: p % 1 ? 2 : 0, maximumFractionDigits: 2});
// what the picture says, the first sentence first: where price is against value, what traded most, how the day opened. name(date): "Monday"; clock(s): "11:20 AM"
function auSay(a, px, name, clock){
  const S = auLast(a), P = auPrev(a), v = S.value, own = auNight(a) ? `${name(S.date)}'s value` : S.whole ? "today's value" : "today's value so far";
  if(!v) return [`The bell has rung. Value is counted from the free candles, which come about ten minutes late.`, P && P.value ? `${name(P.date)}'s value: ${auPx(P.value.low)} to ${auPx(P.value.high)}, most traded ${auPx(P.value.most)}.` : ""];
  const lead = `${px == null ? "" : `Price is ${px > v.high ? "above" : px < v.low ? "below" : "inside"} `}${own}, ${auPx(v.low)} to ${auPx(v.high)}.`;
  const h = S.hour, gone = h && h.over ? [[h.above, "high"], [h.below, "low"]].filter(x => x[0]).sort((x, y) => x[0] - y[0]) : [];
  const opened = S.opened && P ? `Opened ${S.opened.replace(/ (value|range)$/, ` ${name(P.date)}'s $1`)}. ` : "";
  const broke = !h || !h.over ? "" : gone.length ? `First hour's ${gone.map(([t, w], i) => i ? `its ${w} ${clock(t)}` : `${w} broke ${clock(t)}`).join(", ")}.` : "First hour not broken.";
  return [lead[0].toUpperCase() + lead.slice(1), `Most traded ${auPx(v.most)}${v.two ? `, then ${auPx(v.two)}` : ""}. ${opened}${broke}`.trim()];
}
// the value prices that stand among the levels: [price, words, fewer words]. At night the last session's, in a session the one before's and its own so far
function auNames(a, short){
  const of = (d, who) => d && d.value ? [[d.value.high, `${who} value high`, `${who} VAH`], [d.value.most, `${who} most traded`, `${who} POC`], [d.value.low, `${who} value low`, `${who} VAL`]] : [];
  return auNight(a) ? of(auLast(a), short(auLast(a).date)) : [...of(auPrev(a), short((auPrev(a) || {}).date)), ...of(auLast(a), "Today")];
}
const AU_END = {held: "Price held there for the next five minutes.", through: "Price went through within five minutes.", open: "Its five minutes are not over."};

HELP.auction = {title: "Auction", tldr: "The session as an auction: where most was traded, how far price is from it, and where heavy trading met a new low or high.", isnt: "Not a forecast. Coming back into value crosses it about half the time, not 80%, and yesterday's most traded price is met as often as any other price as far away.",
  body: `<p><b>The piles</b>: how many contracts traded at each price, at the left in the session before, at the right in this one. Full rows are <b>value</b>, the 70% of the session's contracts around the <b>most traded</b> price, the full bar. <b>The green band</b> is value as it grew. Dashed lines are the value of the session before, the line between them its most traded price. The box is the <b>first hour</b>. When another price traded almost as much, the sentence names it too: which one leads can then change with a few contracts.</p><p><b>The bubbles</b>: one minute made a new low or high of ten minutes, and at least twice the usual size traded there. Full: price stayed for the next five minutes. Hollow: it went through. The larger, the heavier. That is what traders call absorption. The feed does not say who bought and who sold, and it hears only a part of the contracts; point at the line above for today's share.</p><p>The volume is the exchange's own and about ten minutes late, so value is too; price and candles are live. The levels are the price chart's. Nothing here changes a level or an alert.</p>`,
  watch: ["Price outside value: either the market finds new business there, or it comes back", "A gamma level at the edge of value: two reasons for one price"]};
// help.js gives the cards their "?" before this file and tandem.js have brought their help: those two cards get it from here
function exLate(key){
  const b = document.createElement("button"), {title} = HELP[key]; Object.assign(b, {className: "ex", textContent: "?", title: "Explain: " + title, onclick: () => exKey === key ? closeExplain() : openExplain(key)});
  b.dataset.help = key; b.setAttribute("aria-label", "Explain " + title); document.querySelector(`.ck-chart[data-help="${key}"] h2`).after(b);
}
exLate("auction");

// ---------- Auction: the picture
let auNow = null, auRaf = 0, auPt = null, auLeftWas = "", auBad = "", auWait = 0;      // auNow: the picture's parts; auPt: the pointer
const auGot = {}, auOn = () => page === "cockpit" && ckScreen === "auction", auDay = (iso, weekday) => new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", {timeZone: "UTC", weekday});
const auClockAt = t => hmFmt.hm12.format(new Date(t * 1000));
// the levels' lines, the column of names and the price's tag are the price chart's own painters (chart-axis.js), as in Telescope
const auOver = {chart: {options: () => ({layout: {fontSize: auNow.fs, fontFamily: auNow.font}}), paneSize: () => ({width: auNow.W, height: auNow.H})}, series: {priceToCoordinate: p => auNow.y(p)}, requestUpdate: () => auSoon()};
const auRows = new WeightRows(() => auNow.rows, t => t === Infinity ? auNow.x1 : auNow.x(t), () => null, teRoom), auTag = new AxisTags(() => auTags()); auRows.attached(auOver); auTag.attached(auOver);
// the answer for now, asked every half minute, or for the past time on show once it has stood still for a moment
function auLoad(){
  const to = ckReplay == null ? 0 : Math.floor(ckReplay / 60) * 60, key = market + to, had = auGot[key];
  if(had && (had.busy || Date.now() - had.at < (to ? 36e5 : 30e3))) return had.a; clearTimeout(auWait);
  auWait = setTimeout(async () => {
    const mk = market; auGot[key] = {...had, busy: true};
    try { auGot[key] = {a: await okJson(await fetchFresh(`/api/auction?market=${mk}${to ? `&to=${to}` : ""}`)), at: Date.now()}; auBad = ""; }
    catch(e){ auGot[key] = {...had, busy: false, at: Date.now() - (to ? 36e5 : 30e3) + 10e3}; auBad = offline(e); }      // asked again after 10 s
    for(const k of Object.keys(auGot).filter(k => !/[SQ]0$/.test(k)).slice(0, -12)) delete auGot[k];
    if(mk === market && auOn() && data) auRender(ckState());
  }, to && had === undefined ? 250 : 0);
  return had && had.a;
}
function auRender(k, every = true){
  const box = $("auSet"), msg = $("auMsg"), W0 = box.clientWidth, H0 = box.clientHeight; if(document.hidden || !auOn() || !W0) return;
  drLoad(); if(drGot[market] && drGot[market].steps) drLoad(drGot[market].prev);
  const a = auLoad(), had = ckHm && ckHm._key === market, est = had ? ckEst(ckHm) : [], mins = had ? teMins(est) : [], run = mins[mins.length - 1], fits = a && a.days && a.days.length;
  if(!fits && ckReplay != null && auNow && auNow.market === market && !auBad) return;      // the past picture before stays until the next one is here
  if(k.why || !run || !fits){
    auNow = null; $("auPic").getContext("2d").clearRect(0, 0, W0, H0); $("auSub").textContent = ""; $("auSay").textContent = $("auSay")._was = ""; msg.hidden = false;
    const bad = k.why ? `Unavailable: ${k.why}.` : ckHmBad === market ? "The futures candles are unavailable." : a && a.why ? `Unavailable: ${a.why}.` : a ? "No session to show yet." : auBad;
    if(bad) msg.textContent = bad; else msg.innerHTML = `<span class="skeleton sk-line">Counting the session's trades</span>`; return;
  }
  msg.hidden = true; const px = ckReplay == null && k.price != null ? k.price : run[4], key = [market, a.asof, a.days.length, W0, H0, ckReplay, document.documentElement.dataset.theme, document.documentElement.dataset.ui, a.heavy.to].join();
  if(every || !auNow || auNow.key !== key || run[2] > auNow.hi || run[3] < auNow.lo){
    const fs = parseFloat(cssVar("--fs-xs")) || 10.5, font = cssVar("--mono"), cx = $("auPic").getContext("2d"); cx.font = `600 ${fs}px ${font}`;
    const axis = Math.ceil(cx.measureText(num(run[4], 2)).width) + 20, W = W0 - axis, H = H0 - Math.round(fs * 3.4 + 12), side = Math.round(Math.max(34, Math.min(120, W * .08))), S = auLast(a), P = auPrev(a), night = auNight(a);
    const x0 = side + 10, x1 = W - teRoom(W, fs) - 26 - obGap() - side - 8, sizes = auSizes(a, x1 - x0), slots = auSlots(a, sizes), slot = (x1 - x0) / slots.length, at = auFill(slots, mins), x = t => x0 + auAt(slots, t) * slot;
    const near = [S, night ? null : P].filter(d => d && d.value).map(d => [0, 0, d.value.high, d.value.low]).filter(c => Math.abs(px - c[2]) < 2.5 * (k.sigma || px * .009)), span = auNow && auNow.market === market && auNow.day === a.today + S.date ? [auNow.lo, auNow.hi] : null;
    const [lo, hi] = teSpan([...at.filter(Boolean), ...near], ckWeights.map(r => r.p), px, k.sigma || px * .009, span), vol = lcVar("--vol");
    auNow = {key, market, a, S, P, night, day: a.today + S.date, fs, font, W, H, W0, H0, axis, side, x0, x1, x, sizes, slots, slot, at, lo, hi, y: p => (hi - p) / (hi - lo) * H, heavy: a.heavy.list,
      css: {bg: chBg(), up: chUp(), dn: chDn(), vol, fg: cssVar("--fg-rgb"), ink: lcVar("--ink"), ink2: lcVar("--ink2"), ink3: lcVar("--ink3"), raise: lcVar("--raise"), tag: cssVar("--tag"), tagInk: cssVar("--tag-ink"), num: cssVar("--num"), dark: document.documentElement.dataset.theme !== "light"},
      rows: [...ckWeights.map(r => ({...r, since: r.names[0] === CK_HEAVY ? r.since : teSince(r.p, k)})), ...auNames(a, iso => iso ? auDay(iso, "short") : "").map(([p, ...says]) => ({p, says, css: vol, share: null, line: false, value: true}))]};
    const live = ckReplay != null ? `to ${tmET(ckReplay * 1000)} ET` : est.length && ckLive(market) ? "live" : `delayed, last ${tmET((run[0] + 60) * 1000)} ET`;
    $("auSub").textContent = timesWhole(`${EMBED ? market + ", " : ""}${sizes.join(" and ")}-minute candles, ${live} · volume to ${tmET(a.asof * 1000)} ET, rows of ${a.row} points · levels of ${tmET(Date.parse(k.rpOk ? ckRpLv.asof : k.s.asof))} ET${a.roll ? " · roll week: part of the volume is in the other contract" : ""}`);
    $("auSub").title = a.heavy.why ? `No bubbles: ${a.heavy.why}.` : `The live feed heard ${Math.round((a.heavy.heard || 0) * 100)}% of this session's contracts; the bubbles are counted on those.`;
  } else auNow.at = auFill(auNow.slots, mins);
  auNow.run = run; auNow.live = est.length > 0; const [lead, rest] = auSay(a, px, iso => auDay(iso, "long"), auClockAt), say = $("auSay"), text = lead + rest + W0;
  if(say._was !== text){ say._was = text; const more = rest.split(/(?<=\.) (?=[A-Z])/); do say.innerHTML = `<b>${esc(lead)}</b> ${esc(more.join(" "))}`; while(say.scrollHeight > say.clientHeight + 1 && more.pop()); }      // no sentence is cut: the last one is left out
  auClock(); auSoon(); auTell();
}
function auTags(){
  const T = auNow, c = T.run, {css} = T; if(ckReplay != null) return [{p: c[4], css: css.ink2, weak: true, line: css.ink3, pin: true}];
  const b = T.at.findLast(Boolean) || c, px = T.live ? c[4] : ckTagPx(c[4], c[0] + 60); return [{p: px, on: px, left: auLeftWas, css: css.tag, ink: css.tagInk, line: px >= b[1] ? css.up : css.dn, pin: true}];
}
// the last trade moves the running candle at once
function auGrow(){ if(!auNow || !auOn() || ckReplay != null || !ckHm || ckHm._key !== auNow.market) return; const run = ckEst(ckHm).at(-1); if(!run) return; if(run[2] > auNow.hi || run[3] < auNow.lo) return auRender(ckState()); auNow.at = auFill(auNow.slots, teMins(ckEst(ckHm))); auNow.run = [...run.slice(0, 5), 0, run[5]]; auSoon(); }
function auClock(){ const b = auNow && ckReplay == null && auNow.at.findLast(Boolean), t = b && b[0] + b[5] * 60 + 60 > Date.now() / 1000 ? ckLeft(b[5]) : ""; if(t !== auLeftWas){ auLeftWas = t; auSoon(); } }
const auSoon = () => { if(!auRaf && auNow) auRaf = requestAnimationFrame(() => { auRaf = 0; if(auNow && auOn()) auPaint(); }); };
function auPaint(){
  const T = auNow, {W, H, W0, H0, css, y, x, x0, x1, side, sizes, slot, slots, at, fs, font, S, P, night, a} = T, el = $("auPic"), d = Math.min(2, devicePixelRatio || 1), cx = el.getContext("2d"), dev = v => Math.round(v * d), hair = o => `rgba(${css.fg},${o})`;
  if(el.width !== dev(W0) || el.height !== dev(H0)){ el.width = dev(W0); el.height = dev(H0); }
  cx.setTransform(d, 0, 0, d, 0, 0); cx.globalAlpha = 1; cx.setLineDash([]); cx.fillStyle = css.bg; cx.fillRect(0, 0, W0, H0); cx.lineWidth = 1;
  const line = (xa, ya, xz, yz) => { cx.beginPath(); cx.moveTo(xa, ya); cx.lineTo(xz, yz); cx.stroke(); }, mid = v => (Math.round(v * d) + .5) / d, pane = {useMediaCoordinateSpace: f => f({context: cx, mediaSize: {width: W, height: H}})};
  const n0 = slots.findIndex(s => s[2]), n1 = slots.findLastIndex(s => s[2]) + 1, xs = [x0 + n0 * slot, x0 + n1 * slot], cash = night ? [x0, xs[0]] : [xs[1], x1];      // the night's part and the session's
  cx.fillStyle = `rgba(0,0,0,${css.dark ? .2 : .04})`; if(n0 >= 0) cx.fillRect(xs[0], 0, xs[1] - xs[0], H);
  const step = niceStep((T.hi - T.lo) / (H / (fs * 5))), prices = []; for(let p = Math.ceil(T.lo / step) * step; p <= T.hi; p += step) prices.push(p);
  if(chartSet.grid !== "off"){ cx.strokeStyle = hair(.035); for(const p of prices) line(x0, mid(y(p)), x1, mid(y(p))); }
  cx.save(); cx.beginPath(); cx.rect(0, 0, W, H); cx.clip();
  // what traded at each price: the session before at the left, this one at the right; value full, the rest faint
  const piles = (v, base, dir) => { if(!v) return; const top = Math.max(...v.rows.map(r => r[1])), h = Math.max(1, y(0) - y(a.row)); cx.fillStyle = css.vol;
    for(const [p, n] of v.rows){ const q = p + a.row / 2, w = n / top * side, ya = y(p + a.row); if(ya > H || ya + h < 0) continue; cx.globalAlpha = q === v.most ? 1 : q > v.low && q < v.high ? .62 : .2; cx.fillRect(dir > 0 ? base : base - w, ya + .5, w, Math.max(1, h - 1)); } cx.globalAlpha = 1; };
  piles(P && P.value, 0, 1); piles(S.value, x1 + 8 + side, -1);
  // value as it grew, with the most traded price in it
  const st = S.steps, edge = Math.min(cash[1], S.to ? x(S.to) : cash[0]); if(st.length){
    const path = (i, back) => { const L = st.map((q, n) => [x(q[0]), y(q[i]), n + 1 < st.length ? x(st[n + 1][0]) : edge]); for(const [xa, v, xz] of back ? L.reverse() : L){ cx.lineTo(back ? xz : xa, v); cx.lineTo(back ? xa : xz, v); } };
    cx.beginPath(); path(3, false); path(1, true); cx.closePath(); cx.fillStyle = css.vol; cx.globalAlpha = css.dark ? .13 : .1; cx.fill();
    cx.strokeStyle = css.vol; for(const [i, w, o] of [[3, 1, .6], [1, 1, .6], [2, 2, .95]]){ cx.lineWidth = w; cx.globalAlpha = o; cx.beginPath(); path(i, false); cx.stroke(); } cx.lineWidth = 1; cx.globalAlpha = 1;
  }
  // over a futures day stands the value of the session before it
  const over = (v, xa, xz) => { if(!v) return; cx.strokeStyle = css.vol; for(const [p, dash] of [[v.high, [6, 5]], [v.most, []], [v.low, [6, 5]]]){ cx.globalAlpha = .7; cx.setLineDash(dash); line(xa, mid(y(p)), xz, mid(y(p))); } cx.setLineDash([]); cx.globalAlpha = 1; };
  if(night){ over(P && P.value, ...cash); over(S.value, xs[0], x1); } else over(P && P.value, x0, x1);
  cx.save(); cx.beginPath(); cx.rect(x0, 0, W, H); cx.clip(); auRows.draw(pane, auRows.lines); cx.restore();
  if(S.hour){ const h = S.hour, xb = x(S.from), xe = Math.min(x(S.from + 3600), edge); cx.strokeStyle = css.ink2; cx.globalAlpha = .75; cx.strokeRect(mid(xb), mid(y(h.high)), xe - xb, y(h.low) - y(h.high)); cx.globalAlpha = 1; }      // the first hour
  const body = Math.max(1, (w => w % 2 ? w : w - 1)(Math.floor(slot * d * .7))), wick = Math.max(1, Math.round(d)); cx.save(); cx.setTransform(1, 0, 0, 1, 0, 0);
  at.forEach((b, i) => { if(!b) return; const m = Math.floor((x0 + (i + .5) * slot) * d), top = dev(y(Math.max(b[1], b[4]))), low = dev(y(Math.min(b[1], b[4]))), h = dev(y(b[2])); cx.globalAlpha = b[6] ? .75 : 1; cx.fillStyle = b[4] >= b[1] ? css.up : css.dn; cx.fillRect(m - (wick >> 1), h, wick, Math.max(1, dev(y(b[3])) - h)); cx.fillRect(m - (body >> 1), top, body, Math.max(1, low - top)); });
  cx.restore(); cx.globalAlpha = 1;
  // the bubbles beside the candles, never on them: each touches the low or the high it stands for
  T.spots = T.heavy.map(q => { const r = fs * .42 * Math.sqrt(Math.min(9, q.times)); return {q, r, cx: x(q.t + 30), cy: y(q.p) - q.side * (r + 3)}; });
  cx.strokeStyle = cx.fillStyle = css.vol; for(const {q, r, cx: X, cy: Y} of T.spots){ cx.beginPath(); cx.arc(X, Y, r, 0, 7); if(q.end === "held"){ cx.globalAlpha = .85; cx.fill(); cx.globalAlpha = 1; } cx.lineWidth = 1.6; if(q.end === "open") cx.setLineDash([2, 2]); cx.stroke(); cx.setLineDash([]); } cx.lineWidth = 1;
  obSlim(cx, {y, x0: W - teRoom(W, fs), end: x1 + 8 + side, H});
  auTag.draw(pane, true); auRows.draw(pane, auRows.words);
  const p = auPt; if(p && p.x < W && p.y < H){ cx.strokeStyle = hair(.3); cx.setLineDash([4, 4]); line(0, mid(p.y), x1 + side + 8, mid(p.y)); if(p.x > x0 && p.x < x1) line(mid(p.x), 0, mid(p.x), H); cx.setLineDash([]); }
  cx.restore();
  // the axes: prices, the clock, and under it what each part is
  cx.strokeStyle = hair(.1); line(mid(W), 0, mid(W), H); line(0, mid(H), W0, mid(H)); cx.font = `${fs}px ${font}`; cx.textBaseline = "middle"; cx.textAlign = "left"; cx.fillStyle = css.ink3;
  const tag = auTag.layout(H)[0]; for(const v of prices){ const h = y(v); if(h > fs && h < H - fs && !(tag && h > tag.y - fs * 1.4 && h < tag.y + tag.under + fs * 1.4)) cx.fillText(num(v, 2), W + 10, h + .5); }
  if(p && p.y < H && p.x < W){ const v = hmTickPx(T.hi - p.y / H * (T.hi - T.lo)), h = fs * 1.6; cx.fillStyle = css.raise; cx.fillRect(W, p.y - h / 2, T.axis, h); cx.fillStyle = css.ink; cx.fillText(num(v, 2), W + 10, p.y + .5); }
  cx.save(); cx.translate(W, 0); auTag.draw({useMediaCoordinateSpace: f => f({context: cx, mediaSize: {width: T.axis, height: H}})}, false); cx.restore();
  cx.textAlign = "center"; cx.fillStyle = css.ink3; cx.font = `${fs}px ${font}`; let free = x0;
  const every = [30, 60, 120, 180].find(m => m / sizes[0] * slot >= cx.measureText("10:30 AM").width + 14) || 390, nights = [60, 120, 180, 360].find(m => m / sizes[1] * slot >= cx.measureText("12:00 AM").width + 14) || 720;
  slots.forEach((s, i) => { const m = teMinute(s[0]), X = x0 + i * slot, w = cx.measureText(auClockAt(s[0])).width; if((s[2] ? m % nights === 0 : m % every === 0 || s[0] === S.from) && X - w / 2 >= free - 6 && X + w / 2 <= x1 + 14){ cx.fillText(auClockAt(s[0]), X, H + fs * 1.15); free = X + w / 2 + 14; } });
  cx.fillStyle = css.ink2; cx.font = `600 ${fs * 1.1}px ${css.num}`; const said = (t, xa, xz) => { const w = t.find(t => cx.measureText(t).width + 8 <= xz - xa); if(w) cx.fillText(w, (xa + xz) / 2, H + fs * 2.75); }, dn = d => d ? [auDay(d.date, "long"), auDay(d.date, "short")] : [];
  if(P) said(dn(P), 0, side); said(dn(S), x1 + 8, x1 + 8 + side); said([`${dn(S)[0]}'s session, ${sizes[0]}-minute candles`, `${dn(S)[1]}, ${sizes[0]} min`, `${sizes[0]} min`], ...cash); if(n0 >= 0) said([`The night, ${sizes[1]}-minute candles`, `Night, ${sizes[1]} min`, `${sizes[1]} min`], ...xs);
  // the bubbles' key, under the names
  cx.textAlign = "left"; cx.fillStyle = css.ink2; cx.font = `${fs}px ${font}`; const kx = x1 + side + 22; cx.strokeStyle = css.vol; cx.lineWidth = 1.6;
  [["heavy trading, price held", "heavy, held"], ["heavy trading, went through", "heavy, through"]].forEach((t, i) => { const ky = H + fs * (i ? 2.75 : 1.15), w = t.find(t => kx + 10 + cx.measureText(t).width <= W0 - 2); if(!w) return; cx.beginPath(); cx.arc(kx, ky, fs * .38, 0, 7); if(!i){ cx.fillStyle = css.vol; cx.fill(); cx.fillStyle = css.ink2; } cx.stroke(); cx.fillText(w, kx + 10, ky + .5); });
}
// what stands under the pointer: a bubble, a level, a row of a pile, else a candle
function auTell(){
  const tip = $("auTip"), T = auNow, p = auPt; if(!T || !T.spots || !p || p.x > T.W || p.y > T.H) return tip.classList.remove("on");
  const b = T.spots.find(s => Math.hypot(p.x - s.cx, p.y - s.cy) <= s.r + 3), lv = !b && auRows.at(p), told = !b && obTell(p) || lv && !lv.value && ckTell(lv), {a, S, P, side} = T, soft = t => `<br><span class="c-ink3">${t}</span>`; let html = told || "";
  if(b){ const q = b.q; html = `<b>${auClockAt(q.t)} ET, ${q.side < 0 ? "a new low" : "a new high"}, ${auPx(q.p)}</b><br>${q.size.toLocaleString("en-US")} contracts within ${a.heavy.band} point${a.heavy.band === 1 ? "" : "s"} of it, ${q.times} times the usual<br>${AU_END[q.end]}${soft("counted on the live feed's trades; who bought and who sold is not known")}`; }
  else if(!told && (p.x <= side && P && P.value || p.x >= T.x1 + 8 && p.x <= T.x1 + 8 + side && S.value)){
    const D = p.x <= side ? P : S, v = D.value, r = v.rows.find(r => T.y(r[0]) >= p.y && T.y(r[0] + a.row) < p.y); if(r) html = `<b>${auDay(D.date, "long")}, ${auPx(r[0])} to ${auPx(r[0] + a.row)}</b><br>${r[1].toLocaleString("en-US")} contracts, ${(100 * r[1] / v.contracts).toFixed(1)}% of the session${r[0] + a.row / 2 === v.most ? "<br>the most traded" : r[0] + a.row / 2 > v.low && r[0] + a.row / 2 < v.high ? "<br>inside value" : ""}`; }
  else if(!told){ const c = T.at[Math.floor((p.x - T.x0) / T.slot)]; if(p.x >= T.x0 && c) html = `<b>${teDay(c[0])} ${auClockAt(c[0])} to ${auClockAt(c[0] + c[5] * 60)} ET</b><br>open ${num(c[1], 2)} · high ${num(c[2], 2)}<br>low ${num(c[3], 2)} · close ${num(c[4], 2)}`; }
  if(!html) return tip.classList.remove("on"); tip.innerHTML = html; tipBeside(tip, $("auSet"), p, told ? T.W : T.x1 + side);
}
$("auSet").addEventListener("pointermove", e => { const r = $("auPic").getBoundingClientRect(); auPt = {x: e.clientX - r.left, y: e.clientY - r.top}; auTell(); auSoon(); });
$("auSet").addEventListener("pointerleave", () => { auPt = null; auTell(); auSoon(); });
$("auPop").onclick = () => ckPop("cockpit.auction", "Auction", 760, 480);
new ResizeObserver(() => { if(auOn() && data) auRender(ckState()); }).observe($("auSet"));
document.addEventListener("visibilitychange", () => { if(!document.hidden && auOn() && data) auRender(ckState()); });
