// Ideas and new looks: the owner's plans from notes/ (never in the repository), to read, to try and to mark.
"use strict";
const MARK = {yes: "Build it", later: "Not now", no: "No"}, GROUP = {"": "To decide", yes: "To build", later: "Not now", no: "No"};
const pick = (name, now, opts) => `<span role="group" aria-label="${name}">${opts.map(([v, t]) => `<button type="button" data-${name}="${v}" aria-pressed="${now === v}">${t}</button>`).join("")}</span>`;
const markOf = id => (S.notes.marks[id] || {}).mark || "";
let idea = null, ideaSeen = null, look = "all", side = "new", mkt = "NQ", tone = null;

async function mark(id, form){
  const was = S.notes.marks[id] || {};
  try{ notesNow(await act("/api/dev/mark", {id, mark: was.mark || "", note: was.note || "", ...form})); }
  catch(e){ $("saved").textContent = `Not saved: ${e.message}`; return false; }
  tabsBar();
  return true;
}
function votes(x, kind){                            // the three answers and the note, the same for an idea and a look
  const m = S.notes.marks[x.id] || {};
  return `<div class="vote">${Object.entries(MARK).map(([k, t]) => `<button type="button" data-mark="${k}" aria-pressed="${m.mark === k}">${t}</button>`).join("")}<span class="saved" id="saved" aria-live="polite">${m.at ? `Saved ${when(m.at)}` : ""}</span></div>
    ${x.mine && kind === "ideas" ? "" : `<textarea id="note" placeholder="Your note: what to change, what you like" aria-label="Your note">${esc(m.note || "")}</textarea>`}
    <p class="vote">${asker(x.id, () => ofPlan(x, kind))}${x.mine ? `<button type="button" id="gone">Delete it</button>` : ""}</p>`;
}
function goneWire(x, path, then){                   // the owner's own can go again: asked once more, on the button itself
  if(!$("gone")) return;
  $("gone").onclick = async e => {
    if(e.target.dataset.sure !== "1"){ e.target.dataset.sure = "1"; e.target.textContent = "Delete it for good?"; return; }
    try{ notesNow(await act(path, {id: x.id, gone: 1})); tabsBar(); then(); }
    catch(err){ $("saved").textContent = `Not deleted: ${err.message}`; }
  };
}
function voting(id, redraw){
  document.querySelectorAll("[data-mark]").forEach(b => b.onclick = async () => { if(await mark(id, {mark: markOf(id) === b.dataset.mark ? "" : b.dataset.mark, ...($("note") && {note: $("note").value})})) redraw(); });
  if($("note")) $("note").onchange = async e => { if(await mark(id, {note: e.target.value})) $("saved").textContent = "Saved " + clock(Date.now()); };
}

// ---------- Ideas
function drawIdeas(){
  const all = S.notes.ideas;
  if(document.activeElement && ["note", "ownTitle", "ownSee"].includes(document.activeElement.id)) return;
  const groups = [...Object.entries(GROUP).map(([k, t]) => [t, all.filter(i => !i.built && markOf(i.id) === k)]), ["Built", all.filter(i => i.built)]].filter(([, l]) => l.length);
  const i = idea === "new" || !all.length ? null : all.find(x => x.id === idea) || groups[0][1][0], build = all.filter(x => !x.built && markOf(x.id) === "yes").length;
  idea = i ? i.id : "new";
  const was = document.querySelector(".ideas nav"), y = was ? was.scrollTop : 0;
  $("tab").innerHTML = `<div class="ideas"><nav aria-label="Ideas"><p class="vote"><button type="button" data-idea="new" aria-current="${!i}">Write your own</button>${build > 1 ? asker("all", askAll, `Copy all ${build} to build`) : ""}</p>
    ${groups.map(([t, l]) => `<h3>${t}, ${l.length}</h3>${l.map(x => `<button type="button" class="row" data-idea="${x.id}" aria-current="${x === i}"><b>${esc(x.title)}</b><small>${esc(x.size)}</small><small>${esc(x.where)}</small></button>`).join("")}`).join("")}</nav>
    <article class="idea">${i ? `<h2>${esc(i.title)}</h2>${i.mine ? `<p class="d-note">${esc(i.where)}, written ${when(i.made)}</p><textarea id="ownSee" class="see" aria-label="What you want to see">${esc(i.see)}</textarea>` : `<p class="see">${esc(i.see)}</p>`}
    <dl>${[["You'd do differently", i.change], ["How we'd know it works", i.proof], ["What it takes", i.takes], ["Careful", i.careful], ["Tried so far", i.tried]].filter(([, v]) => v).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    ${i.look ? `<p style="margin-bottom:var(--sp-5)"><button type="button" data-look="${esc(i.look)}">See how it could look</button></p>` : ""}${i.built ? `<p class="saved">${esc(i.built)}</p>` : votes(i, "ideas")}`
    : `<h2>Write your own</h2><p class="see">It goes on your list as “Build it”. To change something you can see, Point at it is quicker.</p>
    <input type="text" id="ownTitle" maxlength="120" placeholder="Name it in a few words" aria-label="Name of the idea"><textarea id="ownSee" class="see" placeholder="What do you want to see, and what would you do differently because of it?" aria-label="What you want to see"></textarea>
    <p class="vote"><button type="button" id="ownSave">Put it on my list</button><span class="saved" id="saved" aria-live="polite"></span></p>`}</article></div>`;
  const nav = document.querySelector(".ideas nav"), at = nav.querySelector('.row[aria-current="true"]');
  nav.scrollTop = y;                                // the list stays where it was, and moves only when the open idea is out of sight
  if(at && ideaSeen !== idea){ const n = nav.getBoundingClientRect(), r = at.getBoundingClientRect(); if(r.top < n.top || r.bottom > n.bottom) nav.scrollTop += r.top - n.top - n.height / 3; }
  ideaSeen = idea;
  document.querySelectorAll("[data-idea]").forEach(b => b.onclick = () => { idea = b.dataset.idea; drawIdeas(); });
  document.querySelectorAll("[data-look]").forEach(b => b.onclick = () => { look = b.dataset.look; location.hash = "looks"; });
  if(!i) $("ownSave").onclick = async () => { $("ownSave").focus(); if(await keepIdea({title: $("ownTitle").value, see: $("ownSee").value})) drawIdeas(); };
  else if(!i.built){ voting(i.id, drawIdeas); goneWire(i, "/api/dev/idea", drawIdeas); }
  if(i && i.mine) $("ownSee").onchange = async e => { if(await keepIdea({...i, see: e.target.value})) $("saved").textContent = "Saved " + clock(Date.now()); };
}

// ---------- New looks: all of them as pictures, and each at its real size on live numbers, scaled to fit, beside today's page
const looksNav = (names = S.notes.looks) => `<nav aria-label="New looks">${[{id: "all", name: "All looks"}, ...names, {id: "make", name: "Make your own"}].map(x => `<button type="button" data-pick="${x.id}" aria-current="${x.id === look}">${esc(x.name)}</button>`).join("")}</nav>`;
const opened = {                                     // the looks opened in this browser, so the wall can say which ones wait
  has: id => { try{ return JSON.parse(localStorage.getItem("intraq.dev.opened") || "[]").includes(id); }catch(e){ return true; } },
  add: id => { try{ if(!opened.has(id)) localStorage.setItem("intraq.dev.opened", JSON.stringify([...JSON.parse(localStorage.getItem("intraq.dev.opened") || "[]"), id])); }catch(e){} },
};
function drawWall(all){                             // by what the owner said to each, the newest first
  const own = x => { const t = (x.tokens || {})[tone] || {}; return `<span class="pic own" style="background:${esc(t["--page"] || "var(--page)")};color:${esc(t["--ink"] || "var(--ink)")}">28,000</span>`; };
  const tile = x => `<button type="button" data-pick="${x.id}">${x.shot ? `<img class="pic" src="/dev/looks/${esc(x.shot)}" alt="" loading="lazy">` : x.mine ? own(x) : `<span class="pic"></span>`}
    <b>${esc(x.name)}${opened.has(x.id) ? "" : " <i>not opened yet</i>"}</b><small>${esc(x.mine ? `You made this one ${when(x.made)}` : x.for.split(". ")[0].replace(/\.$/, "") + ".")}</small></button>`;
  const by = Object.entries(GROUP).map(([k, t]) => [t, all.filter(x => markOf(x.id) === k).sort((a, b) => (b.added || b.made || "").localeCompare(a.added || a.made || ""))]).filter(([, l]) => l.length);
  $("tab").innerHTML = `<div class="looks">${looksNav([])}<p class="d-note">Each picture was taken when the look was drawn. Open one to see it on the numbers of now, then say Build it, Not now or No.</p>${by.map(([t, l]) => `<h2>${t}, ${l.length}</h2><div class="wall">${l.map(tile).join("")}</div>`).join("")}</div>`;
  looksWire();
}
function looksWire(){                               // what a drawn look and the maker have in common
  document.querySelectorAll("[data-pick]").forEach(b => b.onclick = () => { look = b.dataset.pick; side = "new"; drawLooks(); });
  document.querySelectorAll("[data-side]").forEach(b => b.onclick = () => { side = b.dataset.side; drawLooks(); });
  document.querySelectorAll("[data-mkt]").forEach(b => b.onclick = () => { mkt = b.dataset.mkt; drawLooks(); });
  document.querySelectorAll("[data-tone]").forEach(b => b.onclick = () => { tone = b.dataset.tone; drawLooks(); });
}
function drawLooks(){
  const all = S.notes.looks;
  tone = tone || document.documentElement.dataset.theme;
  if(look === "make" || !all.length){ look = "make"; drawMaker(); return; }
  const l = all.find(x => x.id === look);
  if(!l){ look = "all"; drawWall(all); return; }
  opened.add(look);
  $("tab").innerHTML = `<div class="looks">${looksNav()}
    <div class="look"><div><div class="ctl">${pick("side", side, [["new", "New"], ["today", "Today"]])}${pick("mkt", mkt, [["NQ", "NQ"], ["ES", "ES"]])}${pick("tone", tone, [["dark", "Dark"], ["light", "Light"]])}
      ${l.skin ? "" : `<span><button type="button" id="full">${l.popup ? "Open it as its own window" : "Open it full size"}</button></span>`}</div>
      <div class="stage" id="stage"></div>
      ${l.session && side === "new" ? `<div class="ctl play"><button type="button" id="play" disabled>Play the session</button><input type="range" id="part" disabled min="0" max="1" step="0.002" value="1" aria-label="Time of the session"><span class="saved" id="state">reading the session</span></div>` : ""}</div>
    <aside><h2>${esc(l.name)}</h2>${l.mine ? `<p>You made this one ${when(l.made)}. It lies over the app as it is.</p>`
      : `<p>${esc(l.for)}</p><h3>Better than today</h3><ul>${l.better.map(b => `<li>${esc(b)}</li>`).join("")}</ul><p>${esc(l.takes)}</p>`}${votes(l, "looks")}</aside></div></div>`;
  looksWire();
  if($("full")) $("full").onclick = () => window.open(address(l), l.popup ? "intraq-" + l.id : "_blank", l.popup ? `popup,width=${l.width},height=${l.height}` : "");
  if($("play")){
    const tell = m => { const f = document.querySelector(".stage iframe"); if(f) f.contentWindow.postMessage(m, location.origin); };
    $("play").onclick = () => tell({look: "play", on: $("play").textContent !== "Stop"});
    $("part").oninput = e => tell({look: "to", part: +e.target.value});
  }
  voting(l.id, drawLooks);
  goneWire(l, "/api/dev/skin", drawLooks);
  const now = side === "today";
  framed({w: now ? 1920 : l.width || 1920, h: now ? 1080 : l.height || 1080, popup: l.popup && !now, title: now ? "INTRAQ as it is today" : l.name, src: now || l.skin ? "/" : address(l)},
    now || l.skin ? f => dress(f, now ? null : l, l.page || "cockpit") : null);
}
const address = l => `/dev/looks/${l.file}?m=${mkt}&theme=${tone}`;
addEventListener("message", e => {                  // the design says which minute it shows
  if(e.origin !== location.origin || !e.data || e.data.look !== "at" || !$("play")) return;
  $("play").disabled = $("part").disabled = false;
  $("play").textContent = e.data.playing ? "Stop" : "Play the session"; $("state").textContent = e.data.text;
  if(document.activeElement !== $("part") || e.data.playing) $("part").value = e.data.part;
});
function framed({w, h, src, title, popup}, then){   // a page at its real size in #stage, scaled to fit
  const box = $("stage"), f = Object.assign(document.createElement("iframe"), {title, src});
  const fit = () => {                               // a narrow window stands in the middle at its own size
    const s = Math.min(1, box.clientWidth / w, popup ? Math.max(.6, (innerHeight - 330) / h) : 1), top = popup ? 24 : 0;
    box.style.height = h * s + 2 * top + "px";
    Object.assign(f.style, {width: w + "px", height: h + "px", transform: `translate(${(box.clientWidth - w * s) / 2}px,${top}px) scale(${s})`});
  };
  box.replaceChildren(f);
  fit();
  new ResizeObserver(() => f.isConnected && fit()).observe(box);
  if(then) f.onload = () => then(f);
  return f;
}
function dress(f, l, page, then){                   // the app itself in a frame: it keeps nothing it is told here, and never sounds
  const w = f.contentWindow, d = f.contentDocument;
  w.eval(`store.set = () => {}; alSet.on = {};`);
  d.documentElement.dataset.theme = tone;
  if(l) d.head.append(Object.assign(d.createElement("link"), {rel: "stylesheet", href: `/dev/looks/${l.file}`}));
  const ready = setInterval(() => { if(!f.isConnected) return clearInterval(ready); if(!w.eval("typeof data !== 'undefined' && !!data")) return;
    clearInterval(ready); w.eval(`setTheme(${JSON.stringify(tone)}); if(market !== ${JSON.stringify(mkt)}) setMarket(${JSON.stringify(mkt)}); setPage(${JSON.stringify(page)})`); f.dataset.shows = page; if(then) then(); }, 100);
}
document.addEventListener("keydown", e => {
  if(/^(TEXTAREA|INPUT|SELECT)$/.test(e.target.tagName) || e.ctrlKey || e.altKey || e.metaKey) return;
  const list = tab === "ideas" ? [...document.querySelectorAll(".row[data-idea]")] : tab === "looks" ? [...document.querySelectorAll("[data-pick]")] : [];
  const step = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[e.key], vote = {1: "yes", 2: "later", 3: "no"}[e.key];
  if(tab === "looks" && e.key === "Escape" && look !== "all"){ look = "all"; drawLooks(); return; }
  if(list.length && step){ e.preventDefault(); const at = list.findIndex(b => b.getAttribute("aria-current") === "true"); list[(at + step + list.length) % list.length].click(); }
  if(list.length && vote){ const b = document.querySelector(`[data-mark="${vote}"]`); if(b) b.click(); }
});
