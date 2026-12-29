// Before and after: any page of INTRAQ as it was before a change, beside what the change made of it. Both versions really run, on the same
// answers, so what differs is the change itself. Their files come from git on this PC (gexpro/dev.py, Versions; fence.js keeps them harmless).
// What INTRAQ draws elsewhere (the indicator, on TradingView's chart) cannot run here: notes/looks/pairs.json names its two pictures, the moments
// they show and what the comparison found, and they lie on each other in the same way.
"use strict";
const WAS = {commit: "", to: "change", show: "both", cut: 50, rings: true, page: "", chosen: false, wish: "", at: 0, said: {}, found: {}, two: [], parts: [], looks: 0, pair: 0, turn: 0, walk: 0, moment: 0};

function sameAnswer(url){                           // what the copies ask for (fence.js): asked once, so both versions show the same numbers
  WAS.at = WAS.at || Date.now();
  const got = WAS.said[url] = WAS.said[url] || fetch(url, {cache: "no-store"}).then(async r => { if(r.status > 499) delete WAS.said[url]; return [r.status, await r.text(), r.headers.get("Content-Type") || ""]; });
  got.catch(() => { delete WAS.said[url]; });
  return got;
}
const wasAll = () => [...S.versions.coming, ...S.versions.rows];
const wasTwo = r => [r.before, WAS.to === "now" && !r.branch ? "now" : r.commit];
const wasKey = r => [...(r.file ? [r.id, WAS.moment] : wasTwo(r)), mkt, tone].join("/");
const WAS_PART = {"index.html": "the page itself", "assets/app.js": "the code of all pages", "assets/library.js": "the library", "js/core.js": "shared code", "js/price.js": "the price", "js/chart.js": "the chart", "js/chart-axis.js": "the chart", "js/main.js": "the start", "js/shell.js": "the menu"};
const wasOf = f => (/^js\/(cockpit(?=-)|.+(?=\.js$))/.exec(f) || [])[1];         // the file's own name; the Cockpit's parts (cockpit-ladder.js) are the Cockpit
const wasPage = r => r.files.map(wasOf).find(p => PAGE[p]) || (r.files.some(f => /^js\/(chart|price)\b/.test(f)) ? "cockpit" : "");     // the page to open a change at; what several pages share: the Cockpit
function wasParts(r){
  const all = [...new Set(r.files.map(f => WAS_PART[f] || (/^assets\/\w+\.css$/.test(f) ? "colours and layout" : wasOf(f))).filter(Boolean))], s = all.slice(0, 5).join(", ") + (all.length > 5 ? ` and ${all.length - 5} more` : "");
  return s ? s[0].toUpperCase() + s.slice(1) : "Icons and libraries";
}
const wasDay = d => d === day(Date.now()) ? "Today" : d === day(Date.now() - 864e5) ? "Yesterday" : new Date(d + "T12:00Z").toLocaleDateString("en-US", {weekday: "long", month: "long", day: "numeric", timeZone: "UTC"});

function drawWas(){
  tone = tone || document.documentElement.dataset.theme;
  const pairs = S.notes.pairs, r = pairs.find(x => x.id === WAS.commit) || wasAll().find(x => x.commit === WAS.commit) || S.versions.rows[0] || pairs[0], days = {};
  if(!r){ $("tab").innerHTML = "<p>Unavailable: this copy of INTRAQ came without its history (git), so there is no earlier version to show.</p>"; return; }
  if($("stage") && $("stage").dataset.key === wasKey(r)) return;        // both are open already
  if(Date.now() - WAS.at > 18e5){ WAS.at = 0; WAS.said = {}; WAS.found = {}; }         // the numbers of half an hour ago: newer ones
  const own = !r.file && wasPage(r);
  if(!WAS.chosen) WAS.page = own || WAS.page || "cockpit";
  WAS.commit = r.file ? r.id : r.commit;
  for(const x of S.versions.rows) (days[day(x.at * 1000)] = days[day(x.at * 1000)] || []).push(x);
  const row = x => `<button type="button" class="row" data-was="${esc(x.file ? x.id : x.commit)}" aria-current="${x === r}"><b>${esc(x.title)}</b><small>${x.file ? esc(x.day) : clock(x.at * 1000)}</small><small>${esc(x.file ? x.what : wasParts(x))}</small></button>`;
  const both = pick("mkt", mkt, [["NQ", "NQ"], ["ES", "ES"]]) + pick("tone", tone, [["dark", "Dark"], ["light", "Light"]]) + pick("show", WAS.show, [["before", "Before"], ["both", "Both"], ["after", "After"]]);
  const was = document.querySelector(".ideas nav"), y = was ? was.scrollTop : 0;
  $("tab").innerHTML = `<div class="ideas"><nav aria-label="Changes">${pairs.length ? `<h3>On TradingView's chart</h3>${pairs.map(row).join("")}` : ""}${S.versions.coming.length ? `<h3>Not in INTRAQ yet</h3>${S.versions.coming.map(row).join("")}` : ""}${Object.entries(days).map(([d, l]) => `<h3>${wasDay(d)}</h3>${l.map(row).join("")}`).join("")}</nav>
    <article class="was"><h2>${esc(r.title)}</h2>${r.file ? pairSays(r, both) : `<p class="d-note">${wasDay(day(r.at * 1000))}, ${clock(r.at * 1000)}${r.pr ? `, <a href="${esc(S.versions.repo)}/pull/${r.pr}" target="_blank" rel="noopener">pull request ${r.pr}</a>` : ""}${r.branch ? `, on the branch <code>${esc(r.branch)}</code>. Only its pages can be seen here, not what it changes in the calculations` : ""}.</p>
    <div class="ctl">${r.branch ? "" : pick("to", WAS.to, [["change", "This change"], ["now", "All until now"]])}${both}<span><button type="button" id="wasRings" aria-pressed="${WAS.rings}">Mark what differs</button></span></div>
    <nav class="turns" id="wasPages" aria-label="Pages"></nav>
    <div class="stage" id="stage" data-key="${esc(wasKey(r))}"></div>
    <p class="d-note" id="wasSay" aria-live="polite">Both versions are starting.</p><div id="wasList"></div>`}
    <textarea id="wasWish" placeholder="What should come back, or change?" aria-label="What should come back or change">${esc(WAS.wish)}</textarea>
    <p class="vote">${asker("was", (r.file ? askPair : askWas)(r))}</p></article></div>`;
  const nav = document.querySelector(".ideas nav"), at = nav.querySelector('.row[aria-current="true"]'), n = nav.getBoundingClientRect();
  nav.scrollTop = y;
  if(at.getBoundingClientRect().top < n.top || at.getBoundingClientRect().bottom > n.bottom) nav.scrollTop += at.getBoundingClientRect().top - n.top - n.height / 3;
  document.querySelectorAll("[data-was]").forEach(b => b.onclick = () => { WAS.commit = b.dataset.was; drawWas(); });
  document.querySelectorAll("[data-to]").forEach(b => b.onclick = () => { WAS.to = b.dataset.to; drawWas(); });
  document.querySelectorAll("[data-mkt]").forEach(b => b.onclick = () => { mkt = b.dataset.mkt; drawWas(); });
  document.querySelectorAll("[data-tone]").forEach(b => b.onclick = () => { tone = b.dataset.tone; drawWas(); });
  document.querySelectorAll("[data-show]").forEach(b => b.onclick = () => wasShow(b.dataset.show));
  document.querySelectorAll("[data-moment]").forEach(b => b.onclick = () => { WAS.moment = +b.dataset.moment; drawWas(); });
  if(!r.file) $("wasRings").onclick = () => { WAS.rings = !WAS.rings; $("wasRings").setAttribute("aria-pressed", WAS.rings); wasMark(); };
  $("wasWish").oninput = e => { WAS.wish = e.target.value; };
  r.file ? pairOpen(r) : wasOpen(r);
}
const pairSays = (p, both) => `<p class="d-note">${esc(p.how)}</p>
    <div class="ctl">${pick("moment", WAS.moment, p.at.map((x, i) => [i, esc(x.name)]))}${both}</div>
    <div class="stage" id="stage" data-key="${esc(wasKey(p))}"></div>
    <p class="d-note">Drag the line, or press B to turn from one to the other.</p><p class="saw">${esc(p.at[WAS.moment][mkt])}</p>
    <div class="told">${p.told.map(([name, list]) => `<section><h3>${esc(name)}</h3><ul>${list.map(x => `<li>${esc(x)}</li>`).join("")}</ul></section>`).join("")}</div>`;
function pairOpen(p){
  WAS.pair++; WAS.walk++;                            // a version still being opened or gone through ends here
  wasLay(["before", "after"].map(side => {
    const f = Object.assign(document.createElement("iframe"), {title: `${p.title}, ${side}`, src: `/dev/looks/${p.file}?m=${mkt}&theme=${tone}&side=${side}&at=${WAS.moment}`});
    $("stage").append(f);
    return f;
  }), p.size, "after");
}

// ---------- the two copies, one on the other, and the line between them
function wasCopy(commit, where, title){             // one version, running: {f: its frame, up: when it shows its numbers}
  const f = Object.assign(document.createElement("iframe"), {title, src: `/dev/was/${commit}/`});
  f.wrong = []; f.asked = 0;
  const up = new Promise((ok, no) => {
    const late = setTimeout(() => no(new Error("it does not start on the answers of now")), 20000);
    const charted = () => f.contentWindow.eval(`typeof needCharts === "undefined" ? 1 : needCharts()`);        // the chart library is there before the first page is compared
    f.onload = () => { try{ dress(f, null, "levels", async () => { await charted(); clearTimeout(late); ok(f); }); }catch(e){ clearTimeout(late); no(e); } };
  });
  where.append(f);
  return {f, up};
}
function wasLay(two, [w, h], after){                 // two frames of w by h, one on the other, and the line between them
  const box = $("stage"), bar = Object.assign(document.createElement("div"), {className: "wipe", id: "wipe", tabIndex: 0, innerHTML: `<span>before</span><span>${after}</span>`});
  Object.entries({role: "slider", "aria-label": "Line between before and after", "aria-valuemin": 0, "aria-valuemax": 100}).forEach(([k, v]) => bar.setAttribute(k, v));
  box.append(bar);
  const fit = () => { const s = Math.min(1, box.clientWidth / w); box.style.height = h * s + "px"; for(const f of two) Object.assign(f.style, {width: w + "px", height: h + "px", transform: `scale(${s})`}); };
  fit();
  new ResizeObserver(() => box.isConnected && fit()).observe(box);
  WAS.two = two; WAS.parts = [];
  wasShow(WAS.show);
  bar.onpointerdown = e => { e.preventDefault(); bar.focus(); bar.setPointerCapture(e.pointerId); box.classList.add("held"); };
  bar.onpointermove = e => { const at = box.getBoundingClientRect(); if(bar.hasPointerCapture(e.pointerId)) wasCut(100 * (e.clientX - at.left) / at.width); };
  bar.onpointerup = bar.onpointercancel = () => box.classList.remove("held");
  bar.onkeydown = e => { const step = {ArrowLeft: -4, ArrowRight: 4}[e.key]; if(step){ e.preventDefault(); e.stopPropagation(); wasCut(WAS.cut + step); } };
}
async function wasOpen(r){
  const box = $("stage"), mine = ++WAS.pair, [a, b] = wasTwo(r).map((c, i) => wasCopy(c, box, i ? "INTRAQ with the change" : "INTRAQ before the change"));
  wasLay([a.f, b.f], [1920, 1080], r.branch || WAS.to === "change" ? "after" : "now");
  try{ await Promise.all([a.up, b.up]); }
  catch(e){ if(mine === WAS.pair && box.isConnected) $("wasSay").textContent = `These two cannot be shown: ${e.message}.`; return; }
  if(mine !== WAS.pair || !box.isConnected) return;
  wasTogether(a.f, b.f);
  await wasTurn(WAS.page);
  const watch = setInterval(() => {                 // the app draws its parts anew now and then: the marks go onto the new ones
    if(mine !== WAS.pair || !box.isConnected) clearInterval(watch);
    else if(!wasFollow() && WAS.two.every(f => !f.hidden) && (WAS.looks++ < 4 || WAS.rings && WAS.parts.some(p => [p.was, p.is].some(e => e && !(e.isConnected && e.classList.contains("was-r")))))) wasCompare();        // and what came late is found
  }, 1500);
  if(mine === WAS.pair && box.isConnected) wasWalk(r);
}
function wasCut(p){ WAS.cut = Math.max(0, Math.min(100, p)); wasShow("both"); }
function wasShow(how){
  WAS.show = how;
  const p = {before: 100, after: 0}[how] ?? WAS.cut, bar = $("wipe");
  WAS.two[1].style.clipPath = `inset(0 0 0 ${p}%)`;
  bar.hidden = how !== "both"; bar.style.left = p + "%"; bar.setAttribute("aria-valuenow", Math.round(p));
  document.querySelectorAll("[data-show]").forEach(b => b.setAttribute("aria-pressed", b.dataset.show === how));
}
function wasTogether(a, b){                          // the one the hand is on scrolls, the other follows
  let lead = null;
  for(const [x, y] of [[a, b], [b, a]]){
    const d = x.contentDocument, o = y.contentDocument;
    for(const k of ["wheel", "pointerdown", "keydown"]) d.addEventListener(k, () => { lead = x; }, {capture: true, passive: true});
    d.addEventListener("click", () => setTimeout(wasFollow, 60));
    x.lead = () => { lead = x; };
    d.addEventListener("scroll", e => {
      if(lead !== x) return;
      const t = e.target === d ? d.scrollingElement : e.target, far = e.target === d ? o.scrollingElement : t.id ? o.getElementById(t.id) : t.classList.contains("area") ? o.querySelector(".area") : null;
      if(far) far.scrollTo(t.scrollLeft, t.scrollTop);
    }, true);
  }
}
const wasHas = (f, id) => f.contentWindow.eval("VIEW_IDS").includes(id);
function wasFollow(){                                // a page opened by a click inside one version: the other one goes along
  const to = WAS.two.map(f => f.hidden ? WAS.page : f.contentWindow.eval("page")).find(p => p !== WAS.page);
  if(to){ WAS.chosen = true; wasTurn(to); }
  return !!to;
}
function wasName(id){                               // as the newer version calls it; the first ones have it only on the button, before its short code
  for(const f of [...WAS.two].reverse()){
    const w = f.contentWindow, b = w.document.querySelector(`[data-p="${id}"]`), n = id === "backtest" ? "Alpha Ledger: tests" : w.eval(`typeof pageName === "undefined" ? "" : pageName(${JSON.stringify(id)}) || ""`) || b && [...b.childNodes].map(x => x.textContent.trim()).find(Boolean);
    if(n) return n;
  }
  return id[0].toUpperCase() + id.slice(1);
}
async function wasTurn(id){                         // both copies to one page, and what differs there
  const mine = ++WAS.turn, two = WAS.two;
  if(!two.some(f => wasHas(f, id))) id = "levels";       // every version has that one
  const has = two.map(f => wasHas(f, id));
  WAS.page = id; WAS.parts = []; WAS.looks = 9;             // no second look before the first
  $("stage").querySelectorAll(".none").forEach(x => x.remove());
  has.forEach((h, i) => { if(!h) $("wipe").before(Object.assign(document.createElement("p"), {className: "none", style: `left:${i ? 50 : 0}%`, textContent: i ? "This page is gone since" : "This page did not exist yet"})); });
  two.forEach((f, i) => { f.hidden = !has[i]; if(has[i]) f.contentWindow.eval(`setPage(${JSON.stringify(id)})`); });
  document.querySelectorAll("[data-turn]").forEach(b => b.setAttribute("aria-current", b.dataset.turn === id));
  await ready(two.filter((f, i) => has[i]));
  if(mine !== WAS.turn || !two[0].isConnected) return;
  const old = Date.now() - wasAll().find(r => r.commit === WAS.commit).at * 1000 > 2 * 864e5;
  $("wasSay").innerHTML = `Both show the numbers of ${clock(WAS.at)}. ${old ? "An old page can have gaps: an answer may have changed its form since. " : ""}<button type="button" class="plain" id="wasNew">Take newer numbers</button>. Drag the line, or press B to turn from one to the other. Each opens in a tab of its own too: ${wasTwo(wasAll().find(r => r.commit === WAS.commit)).map((c, i) => `<a href="/dev/was/${c}/" target="_blank" rel="noopener">${i ? c === "now" ? "now" : "after" : "before"}</a>`).join(", ")}.`;
  $("wasNew").onclick = () => { WAS.at = 0; WAS.said = {}; WAS.found = {}; $("stage").dataset.key = ""; drawWas(); };
  if(has[0] && has[1]){ wasCompare(); WAS.looks = 0; } else{ wasMark(); $("wasList").innerHTML = $("wasList").dataset.is = ""; }
}
function wasCompare(){                               // what differs on the page both have open: marked in it, told under it
  WAS.parts = [...wasDiffers(...WAS.two, true), ...wasDiffers(...WAS.two, false)];
  wasMark();
  wasTell();
}

// ---------- what differs: every visible thing with its words and its look, looked for in the other copy
const WAS_LOOK = {colour: ["color", "backgroundColor", "backgroundImage", "fill", "stroke", "opacity", "boxShadow"], letters: ["fontFamily", "fontSize", "fontWeight"],
  border: ["borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth", "borderTopColor", "borderRadius"]};
const WAS_DRAWN = /^(canvas|img|svg|rect|path|line|circle|ellipse|polyline|polygon|input|select|textarea|progress|meter)$/;
const plainText = t => t.replace(/\s+/g, " ").replace(/[\d.,:]+/g, "0").trim();         // numbers aside: they move by themselves
const wasRoot = (f, inside) => inside ? f.contentDocument.querySelector('[id$="View"]:not([hidden])') : f.contentDocument.body;
const wasInner = (e, inside) => e.localName === "select" ? [] : [...e.children].filter(c => (inside || !/View$/.test(c.id)) && c.checkVisibility());
function wasThings(f, inside){                       // element -> what it says and how it looks; what only holds others is left out
  const w = f.contentWindow, out = new Map();
  const go = e => { for(const c of wasInner(e, inside)){
    const r = c.getBoundingClientRect(), s = w.getComputedStyle(c), raw = [...c.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join(" "), said = plainText(raw);
    const bare = s.backgroundColor === "rgba(0, 0, 0, 0)" && s.backgroundImage === "none" && s.boxShadow === "none" && WAS_LOOK.border.slice(0, 4).every(k => s[k] === "0px");
    if((r.width || r.height) && (said || !bare || WAS_DRAWN.test(c.localName))) out.set(c, {said, look: Object.values(WAS_LOOK).map(l => l.map(k => s[k]).join(" ")), size: /\d/.test(raw) ? Math.round(r.height) : `${Math.round(r.width)}x${Math.round(r.height)}`});
    go(c);
  } };
  go(wasRoot(f, inside));
  for(const [e, t] of out) t.key = [e.localName, t.said, ...t.look, t.size].join("§");
  return out;
}
function wasLone(X, Y){                              // the things of X that Y does not have as well, as often
  const n = {}, out = new Set();
  for(const t of Y.values()) n[t.key] = (n[t.key] || 0) + 1;
  for(const [e, t] of X) n[t.key] ? n[t.key]-- : out.add(e);
  return out;
}
function wasOuter(root, things, lone, inside){       // as few and as large as it goes: a new card is one thing, not its forty words
  const go = e => {
    let n = 0, d = 0, list = [];
    for(const c of wasInner(e, inside)){ const r = go(c); n += r.n; d += r.d; list.push(...r.list); }
    if(things.has(e)){ n++; if(lone.has(e)){ d++; if(!list.length) list = [e]; } }
    if(e !== root && (d > 1 && d >= n * .8 || e.localName === "svg" && list.length)) list = [e];
    return {n, d, list};
  };
  return go(root).list;
}
const charts = f => [...wasRoot(f, true).querySelectorAll("canvas")].filter(c => c.checkVisibility());
const dots = c => { const g = c.width && c.height && c.getContext("2d"); return g ? new Uint32Array(g.getImageData(0, 0, c.width, c.height).data.buffer) : []; };
function samePicture(a, b){                          // two painted charts: the same but for a few dots. One of another size is told already
  const [x, y] = [a, b].map(dots);
  let n = 0;
  if(a.width === b.width && x.length === y.length) for(let i = 0; i < x.length; i++) if(x[i] !== y[i]) n++;
  return n <= x.length * .004;
}
const finish = f => f.contentDocument.getAnimations().forEach(a => { if(a.effect.getComputedTiming().endTime < 5000) a.finish(); });        // what fades in is there at once; the ticker runs for ever
async function ready(two){                           // nothing on its way (settled), nothing fades, and the charts stand still: two looks in a row see the same
  await Promise.all(two.map(settled));
  await new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)));       // behind another tab nothing is painted, and an empty chart is like any other: it goes on when this page is seen again
  for(let was = null, n = 0; n < 15 && two.every(f => f.isConnected); n++){          // the tab can be left meanwhile
    const now = two.flatMap(charts).map(c => dots(c).reduce((h, d) => h * 31 + d | 0, 0)).join();
    two.forEach(finish);
    if(now === was) return;
    was = now;
    await new Promise(ok => setTimeout(ok, 150));
  }
}
const wasSaid = e => (e.innerText || e.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim().slice(0, 140);
const wordsOf = (things, e) => [...things].filter(([x]) => !e || e.contains(x)).map(([, t]) => t.said).join("");
function wasDiffers(a, b, inside){                   // [{kind, was, is, card, said}], from the top of the page down
  const X = wasThings(a, inside), Y = wasThings(b, inside), waits = {}, out = [], id = e => e.localName + plainText(e.textContent || "").slice(0, 300);
  for(const e of wasOuter(wasRoot(a, inside), X, wasLone(X, Y), inside)) (waits[id(e)] = waits[id(e)] || []).push(e);
  for(const e of wasOuter(wasRoot(b, inside), Y, wasLone(Y, X), inside)){
    const o = (waits[id(e)] || []).shift(), p = X.get(o), q = Y.get(e);
    out.push(!o ? {kind: "new", is: e} : {kind: "other " + (p && q && [...Object.keys(WAS_LOOK).filter((_, i) => p.look[i] !== q.look[i]), p.size !== q.size && "size"].filter(Boolean).join(", ") || "inside"), was: o, is: e});
  }
  const left = Object.values(waits).flat(), at = e => { const r = e.getBoundingClientRect(); return [r.left, r.top]; };
  for(const x of out.filter(x => x.kind === "new" && x.is.textContent.trim())){       // the same place with other words is one thing
    const [l, t] = at(x.is), o = left.find(e => e.localName === x.is.localName && e.className === x.is.className && e.textContent.trim() && Math.abs(at(e)[0] - l) < 40 && Math.abs(at(e)[1] - t) < 60);
    if(o){ left.splice(left.indexOf(o), 1); Object.assign(x, {kind: "other words", was: o}); }
  }
  out.push(...left.map(e => ({kind: "gone", was: e})));
  const before = wordsOf(X), after = wordsOf(Y);         // whose words the other version has too is neither new nor gone, only laid out in another way
  for(const x of out){ const t = x.kind === "new" ? wordsOf(Y, x.is) : x.kind === "gone" ? wordsOf(X, x.was) : ""; if(t.length > 2 && (x.is ? before : after).includes(t)) x.kind = "other layout"; }
  const [p, q] = inside ? [a, b].map(charts) : [[], []];
  if(p.length === q.length) p.forEach((c, i) => {
    const card = q[i].closest("[data-card]") || q[i];
    if(!out.some(x => x.is === card) && !samePicture(c, q[i])) out.push({kind: "other picture", was: c.closest("[data-card]") || c, is: card});
  });
  for(const x of out){
    const e = x.is || x.was;
    x.card = inside ? nameOfCard(e.closest("[data-card]")) || "" : "Menu and top bar";
    x.said = wasSaid(e);
    x.top = e.getBoundingClientRect().top;
  }
  return out.sort((x, y) => x.top - y.top);
}

// ---------- telling it: rings in the pages, a list under them, a number at each page
const RINGS = ".was-r{outline:3px solid var(--warn,#c9a227)!important;outline-offset:3px}.was-r.was-gone{outline-color:var(--bad,#d65a4a)!important}.was-r.was-new{outline-color:var(--good,#3fa66b)!important}.was-r.was-here{outline-width:8px!important}";
function wasMark(){
  for(const f of WAS.two){
    const d = f.contentDocument;
    d.querySelectorAll(".was-r").forEach(e => e.classList.remove("was-r", "was-gone", "was-new", "was-here"));
    if(!d.getElementById("wasRingCss")) d.head.append(Object.assign(d.createElement("style"), {id: "wasRingCss", textContent: RINGS}));
  }
  if(WAS.rings) for(const p of WAS.parts) for(const e of [p.was, p.is]) if(e) e.classList.add("was-r", ...(p.kind === "gone" ? ["was-gone"] : p.kind === "new" ? ["was-new"] : []));
}
function wasTell(){                                  // by card, each with its first few; what has no words is only counted
  const l = WAS.parts, n = l.length, by = {};
  l.forEach((p, i) => (by[p.card] = by[p.card] || []).push([p, i]));
  const row = ([p, i]) => `<button type="button" data-part="${i}"><span class="${p.kind.split(" ")[0]}">${esc(p.kind)}</span><span>${p.kind === "other words" ? `<del>${esc(wasSaid(p.was))}</del> ` : ""}${esc(p.said || "a box, a line or a drawing")}</span></button>`;
  const html = `<h3>${n ? `${count(n, "thing")} ${n === 1 ? "differs" : "differ"} on ${esc(wasName(WAS.page))}` : `Nothing differs on ${esc(wasName(WAS.page))}`}</h3>
    ${Object.entries(by).map(([card, list]) => { const said = list.filter(([p]) => p.said), show = (said.length ? said : list).slice(0, 5); return `<div class="differ"><b>${esc(card || "The page")}</b><div class="rows">${show.map(row).join("")}${list.length > show.length ? `<small>and ${num(list.length - show.length)} more here</small>` : ""}</div></div>`; }).join("")}`;
  if($("wasList").dataset.is === html) return;       // compared again, and nothing new: the list stays as it is under the hand
  $("wasList").dataset.is = html;
  $("wasList").innerHTML = html;
  document.querySelectorAll("[data-part]").forEach(b => b.onclick = () => {
    const p = WAS.parts[+b.dataset.part], f = WAS.two[p.is ? 1 : 0], e = p.is || p.was;
    f.lead();
    e.scrollIntoView({block: "center"});
    if(WAS.show !== "both") wasShow(p.is ? "after" : "before");
    WAS.two.forEach(x => x.contentDocument.querySelectorAll(".was-here").forEach(y => y.classList.remove("was-here")));
    for(const x of [p.was, p.is]) if(x) x.classList.add("was-r", "was-here");
    $("stage").scrollIntoView({block: "nearest"});
  });
}
function wasChips(key){
  const f = WAS.found[key], left = f.pages.filter(p => p.n === null).length;
  if(!$("wasPages")) return;
  $("wasPages").innerHTML = f.pages.map(p => `<button type="button" data-turn="${p.id}" aria-current="${p.id === WAS.page}"${p.n === 0 ? ' class="same" title="Nothing differs"' : ""}>${esc(p.name)}${p.n ? `<sup>${esc(p.n)}</sup>` : ""}</button>`).join("")
    + `<span class="saved">${f.why ? `Not all pages were compared: ${esc(f.why)}` : left ? `Comparing the pages, ${count(left, "is", "are")} left` : ""}</span>`;
  document.querySelectorAll("[data-turn]").forEach(b => b.onclick = () => { WAS.chosen = true; wasTurn(b.dataset.turn); });
}
async function wasWalk(r){                           // every page of both versions, out of sight, so that the ones that differ can be told
  const key = wasKey(r), mine = ++WAS.walk, go = () => mine === WAS.walk && tab === "was", ids = [...new Set(WAS.two.slice().reverse().flatMap(f => [...f.contentWindow.eval("VIEW_IDS")]))];
  if(WAS.found[key] && (WAS.found[key].why || WAS.found[key].pages.every(p => p.n !== null))){ wasChips(key); return; }
  const found = WAS.found[key] = {pages: ids.map(id => ({id, name: wasName(id), n: null}))}, two = [];
  wasChips(key);
  try{
    for(const c of wasTwo(r)) two.push(wasCopy(c, document.body, "INTRAQ, going through its pages"));
    two.forEach(x => { x.f.className = "walker"; });
    const [a, b] = await Promise.all(two.map(x => x.up));
    for(const p of found.pages){
      if(!go()) return;                              // half a count is counted again the next time
      const has = [a, b].map(f => wasHas(f, p.id));
      if(has[0] && has[1]){
        for(const f of [a, b]) f.contentWindow.eval(`setPage(${JSON.stringify(p.id)})`);
        let n = null;
        for(let look = 0; look < 2 && n !== 0; look++){ await ready([a, b]); n = wasDiffers(a, b, true).length; }       // what differs is looked at twice: one of the two may only have painted late
        p.n = n;
      }
      else p.n = has[1] ? "new" : "gone";
      if(go()) wasChips(key);
    }
  }catch(e){ found.why = e.message; if(go()) wasChips(key); }
  finally{ two.forEach(x => x.f.remove()); }
  const most = found.pages.filter(p => p.n > 0).sort((x, y) => y.n - x.n)[0], here = found.pages.find(p => p.id === WAS.page);
  if(go() && !WAS.chosen && most && !(here && here.n > 0)) wasTurn(most.id);         // nothing to compare on the page that is open: to the one with the most
}
const askPair = p => () => `${p.title}: I looked at it before and after (${p.at[WAS.moment].name}, ${mkt}, ${tone}).\n\n` + lines([["What I want", WAS.wish.trim() || "(write it here)"], ["The code", p.code],
  ["The pictures", `notes/looks/${p.file}, listed in notes/looks/pairs.json`]]);
const askWas = r => () => { const [a, b] = wasTwo(r);
  return `INTRAQ's page ${wasName(WAS.page)} (${mkt}, ${tone}): I looked at it before and after “${r.title}”${r.pr ? ` (#${r.pr})` : ""}.\n\n` + lines([["What I want", WAS.wish.trim() || "(write it here)"],
    ["Before", `${a}, running at http://127.0.0.1:8765/dev/was/${a}/`], [b === "now" ? "Now" : "After", `${b === "now" ? "the folder as it stands" : b}, running at http://127.0.0.1:8765/dev/was/${b}/`],
    ["What differs there", WAS.parts.slice(0, 8).map(p => `${p.kind}, ${p.card}: “${p.said.slice(0, 70)}”`).join("; ")], ["The code", `git diff ${a}${b === "now" ? "" : " " + b} -- dashboard ":!dashboard/dev"`]]); };
document.addEventListener("keydown", e => {         // B turns from one to the other on the spot: what differs jumps
  if(tab !== "was" || !WAS.two.length || /^(TEXTAREA|INPUT|SELECT)$/.test(e.target.tagName) || e.ctrlKey || e.altKey || e.metaKey || !$("hits").hidden || e.key.toLowerCase() !== "b") return;
  wasShow(WAS.show === "before" ? "after" : "before");
});
