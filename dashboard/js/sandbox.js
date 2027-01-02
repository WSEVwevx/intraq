// The Sandbox: your own screen of cards from the other pages. Each tile is this same page in embed mode (?embed=).

// =====================================================================================================
// Sandbox (owner, 19 Dec 2026): your own terminal. Any card from any page, NQ and ES side by side, in a grid you
// arrange. Each tile is this page in embed mode (?embed=<card>&m=), so it is the same card, with the same data and
// times, as on its page. Layouts are saved in this browser (localStorage intraq.sandbox.v1) and move as text.
// =====================================================================================================
// ---------- Sandbox: the layout rules (no page here: tests/test_sandbox.py runs them in node)
const SBX_KEY = "intraq.sandbox.v1", SBX_MAX = 16, SBX_COLS = 12, SBX_ROW = 32, SBX_GAP = 12, SBX_STRIP = 30, SBX_NAMES = 20;
const SBX_NOT = /^(settings|library|glossary|indicator|sandbox)\.|^cockpit\.both$/;   // the site's own controls and reading, and a card that is both markets already
const SBX_NO_M = ["news", "briefings", "health"];                                   // pages with no market of their own
const sbxFree = card => SBX_NO_M.includes(card.split(".")[0]) || card === "cockpit.tandem";      // one tile whatever the market: Tandem has both in it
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
    const t = raw && typeof raw === "object" ? raw : {}, was = String(t.card || ""), card = sbxHas(SBX_NOW, was) ? SBX_NOW[was] : was, free = sbxFree(card);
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
const sbxRowsOf = (m, rows) => rows.map(([card, w, h, fit = true]) => Object.assign({card, m: sbxFree(card) ? null : m, w, h}, fit ? {fit} : {fixed: true}));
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
      tldr: help ? help.tldr.replace(/<[^>]+>/g, "") : "", free: sbxFree(c.dataset.card), view: c.closest("[id$=View]").id, ci: c.dataset.ci};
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
  const els = [...$("sbxGrid").children].filter(el => !el.classList.contains("coming")), before = new Map(els.map(el => [el, el.getBoundingClientRect()]));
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
  sbxShow(); clearTimeout(sbxLate); sbxLate = setTimeout(() => sbxShow(true), 3000);
  $("sbxEmpty").hidden = tiles.length > 0;
  grid.classList.toggle("editing", sbxEditing);
  $("sbxEdit").setAttribute("aria-pressed", String(sbxEditing));
  $("sbxEditT").textContent = sbxEditing ? "Done" : "Edit layout";
}
// a layout opened for the first time has only the template's heights: a tile is shown once it, its neighbour of the other market and all before them
// have their cards' own, so that no tile moves under your eyes (29 Dec 2026). After 3 s all are shown, with the heights there are. Two at a time load,
// from the top: with four the first row came 0.3 to 0.9 s later and the last no sooner
let sbxLate = 0;
function sbxShow(all){
  const L = sbxTiles(); let on = true, open = 0;
  L.forEach((t, i) => { const el = sbxFrames.get(sbxId(t)); if(!el) return;
    const f = el.querySelector("iframe"); if(f.dataset.src && (open < 2 || all)){ f.src = f.dataset.src; delete f.dataset.src; }
    if(t.fit) open++;
    if(t.fit || [L[i - 1], L[i + 1]].some(x => x && x.fit && x.card === t.card && x.w === t.w)) on = false;
    if(on || all) el._on = true;
    el.classList.toggle("coming", !el._on); });
  $("sbxFirst").hidden = !L.length || !!(sbxFrames.get(sbxId(L[0])) || {})._on;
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
    + `<iframe title="${esc(lab)}" loading="lazy" data-src="./?embed=${encodeURIComponent(t.card)}${t.m ? "&m=" + t.m : ""}"></iframe></div>`
    + `<span class="sbx-size" title="Drag to resize"></span>`;
  const tile = () => sbxTiles().find(x => sbxId(x) === id);
  el.querySelector("iframe").addEventListener("load", e => { if(e.target.src) el.classList.add("ready"); });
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
  el.classList.add("ready");                              // the card is drawn or shows its own bars: the tile's would lie under its words
  if(o.h) el._h = o.h;
  if(o.ok != null){ el._ok = el._ok || o.ok; const at = el.querySelector(".sbx-at"); at.textContent = o.ok ? (o.calc ? "as of " + tmET(Date.parse(o.calc)) + " ET" : o.asof ? "checked " + tmET(Date.parse(o.asof)) + " ET" : "") : "offline, retrying";
    at.title = o.ok ? (o.calc ? "When these levels were worked out (ET)." : "When this tile last asked for its data (ET), not when its numbers were worked out.") : ""; at.classList.toggle("c-warn", !o.ok); }
  // a new tile fits its card once the card has its data; after that it only grows (a part that loads later, a longer
  // list), never shrinks, until you size it yourself. Fit goes back to fitting. A card that fills its tile (the heatmap's
  // chart takes the tile's height) never fits.
  const t = sbxTiles().find(x => sbxId(x) === el.dataset.id);
  if(o.fill){ el.classList.add("fill"); if(t && t.fit){ delete t.fit; sbxSave(); sbxShow(); } return; }
  if(!t || !el._ok || !o.h || o.busy) return;
  const h = sbxRows(o.h + SBX_STRIP);
  if(t.fit){ delete t.fit; sbxSetH(t, h); sbxShow(); }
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
  want.forEach(m => { const el = sbxFrames.get(card + "|" + m); if(el){ el._on = true; el.classList.remove("coming"); el.classList.add("moved"); el.scrollIntoView({block: "nearest"}); } });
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
// tiles cost about what one page costs (the live price and the level watch, small and asked when price moves: within one); a tile's "?", links and keys
// act in this window
const sbxShare = new Map();
function sbxFetch(url, fresh){
  const now = Date.now(), c = sbxShare.get(url);
  if(c && now - c.t < (/^\/api\/(live-price|level-watch|level-bubbles|order-book)/.test(url) ? 900 : 10000)) return c.p;
  for(const [k, v] of sbxShare) if(now - v.t >= 10000) sbxShare.delete(k);
  const p = (fresh ? fetchOwn(url) : fetch(url)).then(async r => ({status: r.status, text: await r.text(), type: r.headers.get("content-type") || ""}));
  sbxShare.set(url, {t: now, p});
  p.catch(() => { if(sbxShare.get(url) && sbxShare.get(url).p === p) sbxShare.delete(url); });
  return p;
}
if(!EMBED) window.__intraq = {v: 1, fetch: sbxFetch, report: sbxReport, shown: () => page === "sandbox",
  live: (w, hear) => { lineEars.set(w, hear); if(lineOn()) hear(JSON.stringify({from: 0, markets: livePx})); },      // the open line's messages, all there is first
  explain: (k, m, p) => exKey === k && exTile === (m || "") + "|" + (p || "") ? closeExplain() : openExplain(k, m, p),
  open: (p, m) => { if(m && m !== market) setMarket(m); setPage(p); },
  lesson: id => openLesson(id), glossary: t => openGlossary(t), key: k => onKeys(Object.assign({preventDefault(){}}, k))};
// ---------- Sandbox: inside a tile (?embed=): the card alone
let emCard = null, emQuiet = null;
const EM_CALC = ["levels", "ladder", "cockpit", "bias"];        // pages drawn from the market's calculation: their tiles name its time
const EM_FILL = ["heatmap.heatmap", "cockpit.director", "cockpit.telescope", "cockpit.auction", "cockpit.tandem"];       // cards whose chart height follows the window: in a tile it follows the tile
function emCalc(){
  const w = EM_CALC.includes(EMBED.page) && data && (data.workers || []).find(x => x.market === market && x.result);
  return w ? w.result.summary.asof : null;
}
function tileTell(o){
  if(!TILE || !emCard) return;
  const off = emCard.hidden || !!emCard.closest(".em-path[hidden]");       // hidden by its page, itself or a part around it
  try { TILE.report(window.frameElement, Object.assign({h: Math.ceil((off ? emQuiet : emCard).getBoundingClientRect().height), fill: emCard.classList.contains("em-fill"),
    busy: !!early[EMBED.page] || [...emCard.querySelectorAll(".skeleton")].some(k => k.offsetParent), asof: data && data.now, calc: emCalc()}, o)); } catch(e){}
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
  addEventListener("storage", e => {            // the main window's theme, look, notes, candle size and chart colours follow into the tile
    if(e.key === "gex.theme" && e.newValue) setTheme(e.newValue);
    else if(e.key === "gex.ui" && e.newValue) setUi(e.newValue);
    else if(e.key === "gex.notes") setNotes(e.newValue === "1");
    else if(e.key === "gex.cktf" || e.key === "gex.drtf"){ ckTfRead(); CKC.reset(); if(data) renderCockpit(); }
    else if(e.key === "gex.bubbles") lbSet(e.newValue !== "0");
    else if(e.key === "gex.level2") obKeep(e.newValue === "1");
    else if(e.key === "gex.chart"){ try { chartSet = Object.assign({}, CHART_DEF, JSON.parse(e.newValue || "{}")); } catch(err){} chartSetApply(); }
  });
}
