// The News page: what options charge for each session, the calendar, the backdrop and the posts.

// ---------- News: the calendar and its filters
let impactF = store.get("gex.impact", "med");       // high | med | all
let curF = store.get("gex.cur", "USD");             // USD | all
let news = null;
async function loadNews(){
  fetchFresh(API.hedging).then(r => r.ok ? r.json() : null).then(j => { hedge = j; renderNews(); }, () => { hedge = null; });
  try { news = await okJson(await fetchFresh(API.news)); }
  catch(e) { news = {...(news || {events: []}), error: offline(e)}; }          // the last calendar stays, with the reason under it
  renderNews(); if(data) render();
  if(page === "news") loadMacro();
}
function newsFilter(e){
  const imp = {high:["High"], med:["High","Medium"], all:["High","Medium","Low","Holiday"]}[impactF] || ["High"];
  return imp.includes(e.impact) && (curF === "all" || e.country === curF);
}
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

// ---------- News: the next release, and what options charge for each coming session

// next high-impact USD event, else the next medium one (some weeks have no high-impact USD events)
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
  return tile("fed", "Fed", tip, word, big || "-", bar + sp + item("Release", f.press) + item("Speech", f.speech), "federalreserve.gov", f.error || (m && f.meeting_error));   // without a meeting the body says why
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
