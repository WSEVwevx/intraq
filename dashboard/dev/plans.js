// Ideas and new looks: the owner's plans from notes/ (never in the repository), to read, to try and to mark.
"use strict";
const MARK = {yes: "Build it", later: "Not now", no: "No"}, GROUP = {"": "To decide", yes: "To build", later: "Not now", no: "No"};
const markOf = id => (S.notes.marks[id] || {}).mark || "";
let idea = null, look = null, side = "new", mkt = "NQ", tone = null;

async function mark(id, form){
  const was = S.notes.marks[id] || {};
  try{ S.notes.marks = (await act("/api/dev/mark", {id, mark: was.mark || "", note: was.note || "", ...form})).marks; marked = performance.now(); }
  catch(e){ $("saved").textContent = `Not saved: ${e.message}`; return false; }
  tabsBar();
  return true;
}
function votes(id){                                 // the three answers and the note, the same for an idea and a look
  const m = S.notes.marks[id] || {};
  return `<div class="vote">${Object.entries(MARK).map(([k, t]) => `<button type="button" data-mark="${k}" aria-pressed="${m.mark === k}">${t}</button>`).join("")}<span class="saved" id="saved" aria-live="polite">${m.at ? `Saved ${when(m.at)}` : ""}</span></div>
    <textarea id="note" placeholder="Your note: what to change, what you like" aria-label="Your note">${esc(m.note || "")}</textarea>`;
}
function voting(id, redraw){
  document.querySelectorAll("[data-mark]").forEach(b => b.onclick = async () => { if(await mark(id, {mark: markOf(id) === b.dataset.mark ? "" : b.dataset.mark, note: $("note").value})) redraw(); });
  $("note").onchange = async e => { if(await mark(id, {note: e.target.value})) $("saved").textContent = "Saved " + clock(Date.now()); };
}
const none = (what, file) => `<p>No ${what} on this PC. They come from <code>${esc(S.notes.folder)}\\${file}</code>.</p>`;

// ---------- Ideas
function drawIdeas(){
  const all = S.notes.ideas;
  if(!all.length){ $("tab").innerHTML = none("ideas", "ideas\\ideas.json"); return; }
  if(document.activeElement && document.activeElement.id === "note") return;
  const groups = [...Object.entries(GROUP).map(([k, t]) => [t, all.filter(i => !i.built && markOf(i.id) === k)]), ["Built", all.filter(i => i.built)]].filter(([, l]) => l.length);
  const i = all.find(x => x.id === idea) || groups[0][1][0];
  idea = i.id;
  $("tab").innerHTML = `<div class="ideas"><nav aria-label="Ideas">${groups.map(([t, l]) => `<h3>${t}, ${l.length}</h3>${l.map(x => `<button type="button" data-idea="${x.id}" aria-current="${x.id === idea}"><b>${esc(x.title)}</b><small>${esc(x.size)}</small><small>${esc(x.where)}</small></button>`).join("")}`).join("")}</nav>
    <article class="idea"><h2>${esc(i.title)}</h2><p class="see">${esc(i.see)}</p>
    <dl>${[["You'd do differently", i.change], ["How we'd know it works", i.proof], ["What it takes", i.takes], ["Careful", i.careful], ["Tried so far", i.tried]].filter(([, v]) => v).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    ${i.look ? `<p style="margin-bottom:var(--sp-5)"><button type="button" data-look="${esc(i.look)}">See how it could look</button></p>` : ""}${i.built ? `<p class="saved">${esc(i.built)}</p>` : votes(i.id)}</article></div>`;
  document.querySelectorAll("[data-idea]").forEach(b => b.onclick = () => { idea = b.dataset.idea; const y = document.querySelector(".ideas nav").scrollTop; drawIdeas(); document.querySelector(".ideas nav").scrollTop = y; });
  document.querySelectorAll("[data-look]").forEach(b => b.onclick = () => { look = b.dataset.look; location.hash = "looks"; });
  if(!i.built) voting(i.id, drawIdeas);
}

// ---------- New looks: each at its real size on live numbers, scaled to fit, beside today's page
function drawLooks(){
  const all = S.notes.looks;
  if(!all.length){ $("tab").innerHTML = none("new looks", "looks\\looks.json"); return; }
  const l = all.find(x => x.id === look) || all[0];
  look = l.id; tone = tone || document.documentElement.dataset.theme;
  const pick = (name, now, opts) => `<span role="group" aria-label="${name}">${opts.map(([v, t]) => `<button type="button" data-${name}="${v}" aria-pressed="${now === v}">${t}</button>`).join("")}</span>`;
  $("tab").innerHTML = `<div class="looks"><nav aria-label="New looks">${all.map(x => `<button type="button" data-pick="${x.id}" aria-current="${x.id === look}">${esc(x.name)}</button>`).join("")}</nav>
    <div class="look"><div><div class="ctl">${pick("side", side, [["new", "New"], ["today", "Today"]])}${pick("mkt", mkt, [["NQ", "NQ"], ["ES", "ES"]])}${pick("tone", tone, [["dark", "Dark"], ["light", "Light"]])}
      ${l.skin ? "" : `<span><button type="button" id="full">${l.popup ? "Open it as its own window" : "Open it full size"}</button></span>`}</div>
      <div class="stage" id="stage"></div>
      ${l.session && side === "new" ? `<div class="ctl play"><button type="button" id="play" disabled>Play the session</button><input type="range" id="part" disabled min="0" max="1" step="0.002" value="1" aria-label="Time of the session"><span class="saved" id="state">reading the session</span></div>` : ""}</div>
    <aside><h2>${esc(l.name)}</h2><p>${esc(l.for)}</p><h3>Better than today</h3><ul>${l.better.map(b => `<li>${esc(b)}</li>`).join("")}</ul><p>${esc(l.takes)}</p>${votes(l.id)}</aside></div></div>`;
  const redo = () => drawLooks();
  document.querySelectorAll("[data-pick]").forEach(b => b.onclick = () => { look = b.dataset.pick; side = "new"; redo(); });
  document.querySelectorAll("[data-side]").forEach(b => b.onclick = () => { side = b.dataset.side; redo(); });
  document.querySelectorAll("[data-mkt]").forEach(b => b.onclick = () => { mkt = b.dataset.mkt; redo(); });
  document.querySelectorAll("[data-tone]").forEach(b => b.onclick = () => { tone = b.dataset.tone; redo(); });
  if($("full")) $("full").onclick = () => window.open(address(l), l.popup ? "intraq-" + l.id : "_blank", l.popup ? `popup,width=${l.width},height=${l.height}` : "");
  if($("play")){
    const tell = m => { const f = document.querySelector(".stage iframe"); if(f) f.contentWindow.postMessage(m, location.origin); };
    $("play").onclick = () => tell({look: "play", on: $("play").textContent !== "Stop"});
    $("part").oninput = e => tell({look: "to", part: +e.target.value});
  }
  voting(l.id, redo);
  stage(l);
}
const address = l => `/dev/looks/${l.file}?m=${mkt}&theme=${tone}`;
addEventListener("message", e => {                  // the design says which minute it shows
  if(e.origin !== location.origin || !e.data || e.data.look !== "at" || !$("play")) return;
  $("play").disabled = $("part").disabled = false;
  $("play").textContent = e.data.playing ? "Stop" : "Play the session"; $("state").textContent = e.data.text;
  if(document.activeElement !== $("part") || e.data.playing) $("part").value = e.data.part;
});
function stage(l){
  const box = $("stage"), now = side === "today", w = now ? 1920 : l.width || 1920, h = now ? 1080 : l.height || 1080;
  const fit = () => {                               // a narrow window stands in the middle at its own size
    const s = Math.min(1, box.clientWidth / w, l.popup && !now ? Math.max(.6, (innerHeight - 330) / h) : 1), top = l.popup && !now ? 24 : 0;
    box.style.height = h * s + 2 * top + "px";
    Object.assign(f.style, {width: w + "px", height: h + "px", transform: `translate(${(box.clientWidth - w * s) / 2}px,${top}px) scale(${s})`});
  };
  const f = document.createElement("iframe");
  f.title = now ? "INTRAQ as it is today" : l.name;
  f.src = now || l.skin ? "/" : address(l);
  box.replaceChildren(f);
  fit();
  new ResizeObserver(() => f.isConnected && fit()).observe(box);
  if(now || l.skin) f.onload = () => dress(f, now ? null : l, l.page || "cockpit");
}
function dress(f, l, page){                         // the app itself in a frame: it keeps nothing it is told here, and never sounds
  const w = f.contentWindow, d = f.contentDocument;
  w.eval(`store.set = () => {}; alSet.on = {};`);
  d.documentElement.dataset.theme = tone;
  if(l) d.head.append(Object.assign(d.createElement("link"), {rel: "stylesheet", href: `/dev/looks/${l.file}`}));
  const ready = setInterval(() => { if(!f.isConnected) return clearInterval(ready); if(!w.eval("typeof data !== 'undefined' && !!data")) return;
    clearInterval(ready); w.eval(`setTheme(${JSON.stringify(tone)}); if(market !== ${JSON.stringify(mkt)}) setMarket(${JSON.stringify(mkt)}); setPage(${JSON.stringify(page)})`); }, 100);
}
document.addEventListener("keydown", e => {
  if(/^(TEXTAREA|INPUT)$/.test(e.target.tagName) || e.ctrlKey || e.altKey || e.metaKey) return;
  const list = tab === "ideas" ? [...document.querySelectorAll("[data-idea]")] : tab === "looks" ? [...document.querySelectorAll("[data-pick]")] : [];
  const step = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[e.key], vote = {1: "yes", 2: "later", 3: "no"}[e.key];
  if(list.length && step){ e.preventDefault(); const at = list.findIndex(b => b.getAttribute("aria-current") === "true"); list[(at + step + list.length) % list.length].click(); }
  if(list.length && vote){ const b = document.querySelector(`[data-mark="${vote}"]`); if(b) b.click(); }
});
