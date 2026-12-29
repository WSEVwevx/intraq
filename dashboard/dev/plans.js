// Ideas and new looks: the owner's plans from notes/ (never in the repository), to read, to try and to mark.
"use strict";
const MARK = {yes: "Build it", later: "Not now", no: "No"}, GROUP = {"": "To decide", yes: "To build", later: "Not now", no: "No"};
const pick = (name, now, opts) => `<span role="group" aria-label="${name}">${opts.map(([v, t]) => `<button type="button" data-${name}="${v}" aria-pressed="${now === v}">${t}</button>`).join("")}</span>`;
const markOf = id => (S.notes.marks[id] || {}).mark || "";
const stillOpen = i => !i.built && !i.dropped;        // an idea that is not in INTRAQ yet and that no count has ruled out
let idea = null, ideaSeen = null, look = "all", only = "", side = "new", mkt = "NQ", tone = null;

async function mark(id, form){
  const was = S.notes.marks[id] || {};
  try{ notesNow(await act("/api/dev/mark", {id, mark: was.mark || "", note: was.note || "", ...form})); }
  catch(e){ if($("saved")) $("saved").textContent = `Not saved: ${e.message}`; return false; }
  tabsBar();
  return true;
}
function votes(x, kind, then = ""){                 // the three answers and the note, the same for an idea and a look
  const m = S.notes.marks[x.id] || {};
  return `<div class="vote">${Object.entries(MARK).map(([k, t]) => `<button type="button" data-mark="${k}" aria-pressed="${m.mark === k}">${t}</button>`).join("")}<span class="saved" id="saved" aria-live="polite">${m.at ? `Saved ${when(m.at)}` : ""}</span>${then}</div>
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

const told = rows => `<dl>${rows.filter(([, v]) => v).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`;

// ---------- Decide: what has no answer yet, one after the other and as large as it goes, with one key for each answer
let turn = 0, before = null;                        // how many were passed over, and the one answered last
const looksOnly = () => S.notes.looks.filter(l => !l.strategy);         // a strategy has its own tab, and questions in the place of the three marks
const undecided = () => [...looksOnly().filter(stillOpen).sort((a, b) => (b.added || "").localeCompare(a.added || "")).map(x => ["looks", x]), ...S.notes.ideas.filter(stillOpen).map(x => ["ideas", x])].filter(([, x]) => !markOf(x.id)).sort((a, b) => rank(a[1]) - rank(b[1]));
const rank = x => x.first ? x.first[0] : 99;       // Claude's few picks come first, each with its reason: [1, "why"]
const toBuild = () => ["looks", "ideas"].flatMap(k => (k === "looks" ? looksOnly() : S.notes[k]).filter(x => stillOpen(x) && markOf(x.id) === "yes").map(x => [x, k]));
function drawDecide(){
  if(document.activeElement && document.activeElement.id === "note") return;
  const left = undecided(), [kind, x] = left[turn % (left.length || 1)] || [], yes = toBuild();
  const back = before && markOf(before.id) ? `<button type="button" id="back">Take back “${MARK[markOf(before.id)]}” for ${esc(before.title || before.name)}</button>` : "";
  const copy = yes.length ? `<p class="d-ask">${asker("all", askAll, yes.length > 1 ? `Copy all ${yes.length} to build` : "Copy the one to build")}</p>` : "";
  tone = document.documentElement.dataset.theme;
  if(!x){ $("tab").innerHTML = `<section><h2>Everything has an answer</h2><p>${yes.length ? `To build: ${yes.map(([y]) => esc(y.title || y.name)).join(", ")}.` : "Nothing is marked “Build it”."}</p>${copy}<p class="d-ask">${back}</p></section>`; }
  else{
    const l = kind === "looks" ? x : x.sketch ? null : S.notes.looks.find(y => y.id === x.look), seen = l || x.sketch;
    $("tab").innerHTML = `<div class="decide${seen ? "" : " bare"}">${seen ? `<div><div class="stage" id="stage"></div></div>` : ""}<div><p class="d-note">${num(left.length)} to go${left.some(([, y]) => y.first) ? `, Claude's ${count(left.filter(([, y]) => y.first).length, "pick")} first` : ""}. Every answer is saved at once, so stop whenever you like.</p>
      <h2>${esc(x.title || x.name)}</h2><p class="see">${esc(x.see || x.for)}</p>${x.first ? `<p class="why"><b>Why this one first.</b> ${esc(x.first[1])}</p>` : ""}${kind === "ideas" ? told([["You'd do differently", x.change], ["What it takes", x.takes], ["Careful", x.careful]]) : `<ul>${(x.better || []).map(b => `<li>${esc(b)}</li>`).join("")}</ul>`}
      ${votes(x, kind, `<button type="button" id="skip" class="plain">Pass</button>`)}<p class="d-note keys">Keys: 1 Build it, 2 Not now, 3 No, → pass${back ? ", ← take back" : ""}.</p>${back ? `<p class="d-ask">${back}</p>` : ""}${copy}</div></div>`;
    if(l){ opened.add(l.id); showLook(l); } else if(x.sketch) sketch(x);
    voting(x.id, () => { if(markOf(x.id)) before = x; drawDecide(); });
    goneWire(x, kind === "ideas" ? "/api/dev/idea" : "/api/dev/skin", drawDecide);
    $("skip").onclick = () => { turn++; drawDecide(); };
  }
  if($("back")) $("back").onclick = async () => { if(await mark(before.id, {mark: ""})){ turn = Math.max(0, undecided().findIndex(([, y]) => y.id === before.id)); before = null; drawDecide(); } };
}

// ---------- Ideas
const sketch = i => framed({w: i.sketch[0], h: i.sketch[1], title: `Sketch: ${i.title}`, src: `/dev/looks/idea.html?id=${i.id}&m=${mkt}&theme=${document.documentElement.dataset.theme}`});
function drawIdeas(){
  const all = S.notes.ideas;
  if(document.activeElement && ["note", "ownTitle", "ownSee"].includes(document.activeElement.id)) return;
  const groups = [...Object.entries(GROUP).map(([k, t]) => [t, all.filter(i => stillOpen(i) && markOf(i.id) === k)]), ["Built", all.filter(i => i.built)], ["Counted and dropped", all.filter(i => i.dropped)]].filter(([, l]) => l.length);
  const i = idea === "new" || !all.length ? null : all.find(x => x.id === idea) || groups[0][1][0], build = toBuild().length;
  idea = i ? i.id : "new";
  const was = document.querySelector(".ideas nav"), y = was ? was.scrollTop : 0;
  $("tab").innerHTML = `<div class="ideas"><nav aria-label="Ideas"><p class="vote"><button type="button" data-idea="new" aria-current="${!i}">Write your own</button>${build > 1 ? asker("all", askAll, `Copy all ${build} to build`) : `<a href="#decide">One by one</a>`}</p>
    ${groups.map(([t, l]) => `<h3>${t}, ${l.length}</h3>${l.map(x => `<button type="button" class="row" data-idea="${x.id}" aria-current="${x === i}"><b>${esc(x.title)}</b><small>${esc(x.size)}</small><small>${esc(x.where)}</small></button>`).join("")}`).join("")}</nav>
    <article class="idea">${i ? `<h2>${esc(i.title)}</h2>${i.mine ? `<p class="d-note">${esc(i.where)}, written ${when(i.made)}</p><textarea id="ownSee" class="see" aria-label="What you want to see">${esc(i.see)}</textarea>` : `<p class="see">${esc(i.see)}</p>`}
    ${i.sketch ? `<div class="stage" id="stage"></div><p class="d-note">A sketch. ${esc(i.drawn || "Its numbers are the last session's.")}</p>` : ""}
    ${told([["Why it was dropped", i.dropped], ["You'd do differently", i.change], ["How we'd know it works", i.proof], ["What it takes", i.takes], ["Careful", i.careful], ["Tried so far", i.tried]])}
    ${i.look ? `<p style="margin-bottom:var(--sp-5)"><button type="button" data-look="${esc(i.look)}">See how it could look</button></p>` : ""}${i.built ? `<p class="saved">${esc(i.built)}</p>` : i.dropped ? "" : votes(i, "ideas")}`
    : `<h2>Write your own</h2><p class="see">It goes on your list as “Build it”. To change something you can see, Point at it is quicker.</p>
    <input type="text" id="ownTitle" maxlength="120" placeholder="Name it in a few words" aria-label="Name of the idea"><textarea id="ownSee" class="see" placeholder="What do you want to see, and what would you do differently because of it?" aria-label="What you want to see"></textarea>
    <p class="vote"><button type="button" id="ownSave">Put it on my list</button><span class="saved" id="saved" aria-live="polite"></span></p>`}</article></div>`;
  const nav = document.querySelector(".ideas nav"), at = nav.querySelector('.row[aria-current="true"]');
  nav.scrollTop = y;                                // the list stays where it was, and moves only when the open idea is out of sight
  if(at && ideaSeen !== idea){ const n = nav.getBoundingClientRect(), r = at.getBoundingClientRect(); if(r.top < n.top || r.bottom > n.bottom) nav.scrollTop += r.top - n.top - n.height / 3; }
  ideaSeen = idea;
  if(i && i.sketch) sketch(i);
  document.querySelectorAll("[data-idea]").forEach(b => b.onclick = () => { idea = b.dataset.idea; drawIdeas(); });
  document.querySelectorAll("[data-look]").forEach(b => b.onclick = () => { look = b.dataset.look; location.hash = "looks"; });
  if(!i) $("ownSave").onclick = async () => { $("ownSave").focus(); if(await keepIdea({title: $("ownTitle").value, see: $("ownSee").value})) drawIdeas(); };
  else if(stillOpen(i)){ voting(i.id, drawIdeas); goneWire(i, "/api/dev/idea", drawIdeas); }
  if(i && i.mine) $("ownSee").onchange = async e => { if(await keepIdea({...i, see: e.target.value})) $("saved").textContent = "Saved " + clock(Date.now()); };
}

// ---------- New looks: all of them as pictures, and each at its real size on live numbers, scaled to fit, beside today's page
const looksNav = (names = looksOnly()) => `<nav aria-label="New looks">${[{id: "all", name: "All looks"}, ...names, {id: "make", name: "Make your own"}].map(x => `<button type="button" data-pick="${x.id}" aria-current="${x.id === look}">${esc(x.name)}</button>`).join("")}</nav>`;
const opened = {                                     // the looks opened in this browser, so the wall can say which ones wait
  has: id => { try{ return JSON.parse(localStorage.getItem("intraq.dev.opened") || "[]").includes(id); }catch(e){ return true; } },
  add: id => { try{ if(!opened.has(id)) localStorage.setItem("intraq.dev.opened", JSON.stringify([...JSON.parse(localStorage.getItem("intraq.dev.opened") || "[]"), id])); }catch(e){} },
};
const PAGE = {cockpit: "Cockpit", sandbox: "Sandbox", levels: "Levels", ladder: "Live table", heatmap: "Heatmap", screener: "Screener", bias: "Bias", track: "Alpha Ledger", quant: "Quant", briefings: "Briefings", news: "News",
  indicator: "Indicator", library: "Library", glossary: "Glossary", health: "Data health", settings: "Settings"};
const KINDS = [["", "All", () => true], ...Object.entries(PAGE).map(([id, name]) => [id, name, x => !x.skin && !x.mine && !x.whole && x.page === id]), ["skin", "The whole app", x => x.skin || x.mine || x.whole], ["popup", "Small windows", x => x.popup]];
function drawWall(all){                             // by what the owner said to each, the newest first; only those for one page when that is picked
  const kinds = KINDS.map(([id, name, of]) => [id, name, all.filter(of)]).filter(([, , l]) => l.length), shown = (kinds.find(([id]) => id === only) || kinds[0])[2];
  const own = x => { const t = (x.tokens || {})[tone] || {}; return `<span class="pic own" style="background:${esc(t["--page"] || "var(--page)")};color:${esc(t["--ink"] || "var(--ink)")}">28,000</span>`; };
  const tile = x => `<button type="button" data-pick="${x.id}">${x.shot ? `<img class="pic" src="/dev/looks/${esc(x.shot)}" alt="" loading="lazy">` : x.mine ? own(x) : `<span class="pic"></span>`}
    <b>${esc(x.name)}${opened.has(x.id) ? "" : " <i>not opened yet</i>"}</b><small>${esc(x.mine ? `You made this one ${when(x.made)}` : (/^.+?[.?!](?=\s|$)/.exec(x.for) || [x.for])[0])}</small></button>`;
  const by = [...Object.entries(GROUP).map(([k, t]) => [t, x => stillOpen(x) && markOf(x.id) === k]), ["Built", x => x.built]]
    .map(([t, of]) => [t, shown.filter(of).sort((a, b) => (b.added || b.made || "").localeCompare(a.added || a.made || ""))]).filter(([, l]) => l.length);
  $("tab").innerHTML = `<div class="looks">${looksNav([])}<p class="d-note">Point at a picture and it plays the last session. Open one to see it on the numbers of now, then say Build it, Not now or No. <a href="#decide">Or go through them one by one.</a></p>
    <div class="ctl"><button type="button" id="redraw">Check that each still draws</button><span class="saved" id="redrawing" aria-live="polite"></span></div><div id="redrawn">${redrawn}</div>
    <div class="turns" role="group" aria-label="Looks for">${kinds.map(([id, name, l]) => `<button type="button" data-only="${id}" aria-current="${l === shown}">${name}<sup>${l.length}</sup></button>`).join("")}</div>${by.map(([t, l]) => `<h2>${t}, ${l.length}</h2><div class="wall">${l.map(tile).join("")}</div>`).join("")}</div>`;
  document.querySelectorAll("[data-only]").forEach(b => b.onclick = () => { only = b.dataset.only; drawWall(all); });
  $("redraw").onclick = redrawAll;
  looksWire();
  if(!matchMedia("(prefers-reduced-motion: reduce)").matches) for(const x of shown) if(x.session && !x.popup && x.shot) alive(document.querySelector(`.wall [data-pick="${x.id}"]`), x);
}
function lightPicture(img){                         // a picture on a light page: what plays in its place is light too
  const c = Object.assign(document.createElement("canvas"), {width: 1, height: 1}).getContext("2d"); c.drawImage(img, 0, 0, 1, 1); return c.getImageData(0, 0, 1, 1).data[1] > 127;
}
function alive(b, x){                               // the look itself in the place of its picture, playing the session, as long as the pointer rests on it: one at a time
  let f = null, wait = 0;
  const hear = e => { if(f && e.source === f.contentWindow && e.data && e.data.look === "at"){ removeEventListener("message", hear); f.classList.add("on"); f.contentWindow.postMessage({look: "play", on: true}, location.origin); } };
  const off = () => { clearTimeout(wait); removeEventListener("message", hear); if(f) f.remove(); f = null; };
  b.onpointerenter = () => { off(); wait = setTimeout(() => {
    if(!b.isConnected) return;
    f = Object.assign(document.createElement("iframe"), {src: `/dev/looks/${x.file}?m=${mkt}&theme=${lightPicture(b.querySelector("img")) ? "light" : "dark"}`, tabIndex: -1, title: ""}); f.setAttribute("aria-hidden", "true");
    f.style.transform = `scale(${b.querySelector(".pic").clientWidth / 1366})`; addEventListener("message", hear); b.append(f); }, 300); };
  b.onpointerleave = off;
}
let redrawn = "";                                   // what the last check of the drawings found
async function redrawAll(){                         // a change to the app's colours or answers can break a drawing nobody opens. Each out of sight, three at a time: it says data-ready once it stands, data-wrong when its code broke
  const run = ++walk, go = () => run === walk && tab === "looks" && look === "all", rest = ms => new Promise(ok => setTimeout(ok, ms)), bad = [], both = f => ["dark", "light"].map(f);
  const jobs = [...S.notes.looks.filter(l => !l.skin && !l.mine).flatMap(l => both(t => [l.name, t, l.width || 1920, l.height || 1080, `/dev/looks/${l.file}?m=${mkt}&theme=${t}`])),
    ...S.notes.ideas.filter(i => i.sketch).flatMap(i => both(t => [`Sketch: ${i.title}`, t, ...i.sketch, `/dev/looks/idea.html?id=${i.id}&m=${mkt}&theme=${t}`]))];
  let next = 0, done = 0;
  const lane = async () => { for(let job; go() && (job = jobs[next++]);){
    const [name, t, w, h, src] = job, f = Object.assign(document.createElement("iframe"), {className: "walker", title: name, tabIndex: -1, src}), end = performance.now() + 1e4;
    Object.assign(f.style, {width: w + "px", height: h + "px"});
    document.body.append(f);
    const root = () => f.contentDocument.documentElement || f, stands = () => root().dataset.ready === "1";
    while(go() && !stands() && performance.now() < end) await rest(40);
    await rest(40);                                 // an error in the drawing itself is told just after it says that it stands
    f.wrong = root().dataset.wrong ? [root().dataset.wrong] : [];
    const said = stands() ? [...getComputedStyle(root()).getPropertyValue("--page").trim() ? [] : ["it has none of the app's colours"], ...faults(f)] : ["not drawn after ten seconds"];
    f.remove();
    if(!go()) return;
    done++; said.forEach(s => bad.push([name, t, s]));
    $("redrawing").textContent = `${done} of ${jobs.length} drawn, ${count(bad.length, "fault")} so far.`;
  } };
  await Promise.all([lane(), lane(), lane()]);
  if(!go()) return;
  redrawn = `<section><h2>${bad.length ? count(bad.length, "fault") : "No fault"} in ${count(done, "drawing")}</h2><p class="d-note">Every look and every sketch of an idea, dark and light, on ${mkt}'s numbers of now. Checked ${when(Date.now())}: not drawn, an error in its code, a broken number, wider than its window, no colours. The looks for the whole app are checked under <a href="#pages">All pages</a>.</p>
    <div class="rows three">${bad.map(([a, b, c]) => `<div><span>${esc(a)}</span><span class="quiet">${b}</span><span>${esc(c)}</span></div>`).join("")}</div>${bad.length ? `<p class="d-ask">${asker("redraw", () => "Fix these drawings of the developer dashboard (notes/looks/).\n\n" + bad.map(b => b.join(": ")).join("\n"))}</p>` : ""}</section>`;
  $("redrawn").innerHTML = redrawn;
  $("redrawing").textContent = "";
}
function looksWire(){                               // what a drawn look and the maker have in common
  document.querySelectorAll("[data-pick]").forEach(b => b.onclick = () => { look = b.dataset.pick; side = "new"; drawLooks(); });
  document.querySelectorAll("[data-side]").forEach(b => b.onclick = () => { side = b.dataset.side; drawLooks(); });
  document.querySelectorAll("[data-mkt]").forEach(b => b.onclick = () => { mkt = b.dataset.mkt; drawLooks(); });
  document.querySelectorAll("[data-tone]").forEach(b => b.onclick = () => { tone = b.dataset.tone; drawLooks(); });
}
function drawLooks(){
  const all = looksOnly();
  tone = tone || document.documentElement.dataset.theme;
  if(look === "make" || !all.length){ look = "make"; drawMaker(); return; }
  const l = all.find(x => x.id === look);
  if(!l){ look = "all"; drawWall(all); return; }
  opened.add(look);
  $("tab").innerHTML = `<div class="looks">${looksNav()}
    <div class="look"><div><div class="ctl">${pick("side", side, [["new", "New"], ["today", "Today"]])}${pick("mkt", mkt, [["NQ", "NQ"], ["ES", "ES"]])}${pick("tone", tone, [["dark", "Dark"], ["light", "Light"]])}
      ${l.skin ? "" : `<span><button type="button" id="full">${l.popup ? "Open it as its own window" : "Open it full size"}</button>${l.small && window.documentPictureInPicture ? `<button type="button" id="over">Keep it over TradingView</button>` : ""}</span>`}</div>
      <div class="stage" id="stage"></div>
      ${l.session && side === "new" ? `<div class="ctl play"><button type="button" id="play" disabled>Play the session</button><input type="range" id="part" disabled min="0" max="1" step="0.002" value="1" aria-label="Time of the session"><span class="saved" id="state">reading the session</span></div>` : ""}</div>
    <aside><h2>${esc(l.name)}</h2>${l.mine ? `<p>You made this one ${when(l.made)}. It lies over the app as it is.</p>`
      : `<p>${esc(l.for)}</p><h3>Better than today</h3><ul>${l.better.map(b => `<li>${esc(b)}</li>`).join("")}</ul><p>${esc(l.takes)}</p>`}${stillOpen(l) ? votes(l, "looks") : `<p class="saved">${esc(l.built)}</p>`}</aside></div></div>`;
  looksWire();
  if($("full")) $("full").onclick = () => window.open(address(l), l.popup ? "intraq-" + l.id : "_blank", l.popup ? `popup,width=${l.width},height=${l.height}` : "");
  if($("over")) $("over").onclick = async () => {     // a small window above every other one, as long as this page is open: a look is judged in a session, not on a picture
    const w = await documentPictureInPicture.requestWindow({width: l.small[0], height: l.small[1]}), f = w.document.createElement("iframe");
    Object.assign(f, {src: location.origin + address(l), title: l.name, allow: "autoplay"}); f.style.cssText = "position:fixed;inset:0;width:100%;height:100%;border:0"; w.document.title = l.name; w.document.body.append(f);
  };
  if($("play")){
    const tell = m => { const f = document.querySelector(".stage iframe"); if(f) f.contentWindow.postMessage(m, location.origin); };
    $("play").onclick = () => tell({look: "play", on: $("play").textContent !== "Stop"});
    $("part").oninput = e => tell({look: "to", part: +e.target.value});
  }
  if(stillOpen(l)){ voting(l.id, drawLooks); goneWire(l, "/api/dev/skin", drawLooks); }
  showLook(l, side === "today");
}
const showLook = (l, now) => framed({w: now ? 1920 : l.width || 1920, h: now ? 1080 : l.height || 1080, popup: l.popup && !now, title: now ? "INTRAQ as it is today" : l.name, src: now || l.skin ? "/" : address(l)},
  now || l.skin ? f => dress(f, now ? null : l, l.page || "cockpit") : null);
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
const usualLook = d => { d.documentElement.dataset.ui = "holo"; };       // a look lies over INTRAQ's usual one: with Rose chosen in Settings it was half of each
function dress(f, l, page, then, m = mkt, t = tone){        // the app itself in a frame: it keeps nothing it is told here, and never sounds
  const w = f.contentWindow, d = f.contentDocument;
  w.eval(`store.set = () => {}; if(typeof alSet !== "undefined") alSet.on = {};`);         // the first versions had no alerts
  d.documentElement.dataset.theme = t;
  if(l){ usualLook(d); d.head.append(Object.assign(d.createElement("link"), {rel: "stylesheet", href: `/dev/looks/${l.file}`})); }
  const ready = setInterval(() => { if(!f.isConnected) return clearInterval(ready); if(!w.eval("typeof data !== 'undefined' && !!data")) return;
    clearInterval(ready); w.eval(`setTheme(${JSON.stringify(t)}); if(market !== ${JSON.stringify(m)}) setMarket(${JSON.stringify(m)}); setPage(${JSON.stringify(page)})`); f.dataset.shows = page; if(then) then(); }, 100);
}
document.addEventListener("keydown", e => {
  if(/^(TEXTAREA|INPUT|SELECT)$/.test(e.target.tagName) || e.ctrlKey || e.altKey || e.metaKey || !$("hits").hidden) return;
  const list = tab === "ideas" || tab === "was" ? [...document.querySelectorAll(".row")] : tab === "looks" ? [...document.querySelectorAll("[data-pick]")] : [];
  const step = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[e.key], vote = {1: "yes", 2: "later", 3: "no"}[e.key];
  if(tab === "looks" && e.key === "Escape" && look !== "all"){ look = "all"; drawLooks(); return; }
  if(tab === "decide" && $(step > 0 ? "skip" : step ? "back" : "")){ $(step > 0 ? "skip" : "back").click(); return; }
  if(list.length && step){ e.preventDefault(); const at = list.findIndex(b => b.getAttribute("aria-current") === "true"); list[(at + step + list.length) % list.length].click(); }
  if((list.length || tab === "decide") && vote){ const b = document.querySelector(`[data-mark="${vote}"]`); if(b) b.click(); }
});
