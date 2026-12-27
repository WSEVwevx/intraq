// Answers: what every address of the app says now, as a tree to open or to sift, and which of its values are not what they were.
"use strict";
const ANS = {at: "", want: "", text: "", j: undefined, flat: null, err: "", took: 0, came: 0, busy: false, sift: "", watch: false, news: [], since: 0, rounds: 0, often: new Map(), open: new Set(), whole: new Set()};
const ALONE = new Set([...BOTH, "/api/quant", "/api/levels-at"]);       // these answer for one market at a time
const inFull = p => ALONE.has(p) ? `${p}?market=NQ${p === "/api/levels-at" ? `&t=${Math.floor(Date.now() / 1000)}` : ""}` : p;
const bare = at => at.split("?")[0];

function addresses(){                               // every one the app has, with the times of those that were asked for since the start; not this dashboard's own
  const by = Object.fromEntries(S.run.answers.map(a => [a.path, a]));
  for(const p of Object.keys(S.run.made || {})) if(!p.startsWith("/api/dev/")) by[p] = by[p] || {path: p};
  return Object.values(by).sort((a, b) => a.path < b.path ? -1 : 1);
}
// one value and its place, the way code reaches it: workers[0].result.summary.net
const kids = (v, at) => Array.isArray(v) ? v.map((x, i) => [i, x, `${at}[${i}]`]) : Object.entries(v).map(([k, x]) => [k, x, at ? `${at}.${k}` : k]);
const nest = v => v && typeof v === "object";
function* flat(v, at = ""){ if(nest(v)) for(const [, x, p] of kids(v, at)) yield* flat(x, p); else yield [at, v]; }
const label = v => Array.isArray(v) ? count(v.length, "row") : count(Object.keys(v).length, "field");
const which = v => nest(v) && !Array.isArray(v) ? v.market || v.name || v.key || v.id || v.day || v.date || v.session || v.title || "" : "";      // a row of a list by what it is about
function shown(v, key = ""){                        // as it is; a time also as New York reads it
  const t = typeof v === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(v) ? Date.parse(v) : typeof v === "number" && /(^|_)(t|at|ts|time|from|to|since|started)$/.test(key) ? v > 1e12 ? v : v > 1e9 && v < 3e9 ? v * 1000 : NaN : NaN;
  return `<span class="v ${v === null ? "no" : typeof v}">${esc(typeof v === "string" ? v.length > 400 ? v.slice(0, 400) + "…" : v || "empty" : String(v))}</span>${isFinite(t) ? ` <small>${when(t)} ET</small>` : ""}`;
}
let NODE = [];                                      // what each closed branch holds: it is drawn when it is opened
function branch(v, at){
  const all = kids(v, at), some = ANS.whole.has(at) ? all : all.slice(0, 100);
  return some.map(([k, x, p]) => nest(x) ? `<details data-n="${NODE.push([x, p]) - 1}"${ANS.open.has(p) ? " open" : ""}><summary><code>${esc(k)}</code><small>${label(x)}${which(x) ? `, ${esc(which(x))}` : ""}</small></summary>${ANS.open.has(p) ? branch(x, p) : ""}</details>`
    : `<div><button type="button" class="plain" data-path="${esc(p)}" title="Copy its place"><code>${esc(k)}</code></button>${shown(x, String(k))}</div>`).join("")
    + (all.length > some.length ? `<div><button type="button" data-whole="${esc(at)}">Show the other ${num(all.length - some.length)}</button></div>` : "");
}
function sifted(){                                  // every value whose place or text has all the words
  const words = ANS.sift.toLowerCase().split(/\s+/).filter(Boolean), hit = [...ANS.flat].filter(([p, v]) => { const s = `${p} ${v}`.toLowerCase(); return words.every(w => s.includes(w)); });
  return `<p class="d-note">${count(hit.length, "value")} of ${num(ANS.flat.size)}${hit.length > 200 ? ", the first 200 are here" : ""}</p>`
    + hit.slice(0, 200).map(([p, v]) => `<div><button type="button" class="plain" data-path="${esc(p)}" title="Copy its place"><code>${lit(esc(p), words)}</code></button>${shown(v, p.split(".").pop())}</div>`).join("");
}
function news(){                                    // what is different, the newest first
  if(!ANS.since) return "";
  // what changed every single time is a clock ("now", an age in seconds): named in a line, not among what changed
  const ticks = ANS.rounds > 2 ? [...ANS.often].filter(([, k]) => k === ANS.rounds).map(([p]) => p) : [], n = ANS.news.filter(x => !ticks.includes(x.p));
  const last = n.length ? n[0].t : 0, fresh = n.filter(x => x.t === last && last === ANS.came).length;
  return `<h3>${fresh ? `${count(fresh, "value")} changed at ${clock(last, true)}` : `Nothing changed since ${clock(last || ANS.since, true)}`}</h3><p class="d-note">${ANS.watch ? "Asked again every 5 seconds" : `Asked again at ${clock(ANS.came, true)}`}${n.length ? `, and every change since ${clock(ANS.since, true)} is here` : ""}.</p>
    <div class="rows moved">${n.slice(0, 40).map(x => `<div${x.t === last && fresh ? ' class="on"' : ""}><span class="quiet">${clock(x.t, true)}</span><code>${esc(x.p)}</code><span>${x.a === undefined ? '<small>new</small>' : shown(x.a)}</span><span>${x.b === undefined ? '<small>gone</small>' : shown(x.b)}</span></div>`).join("")}</div>${n.length > 40 ? `<p class="quiet">${num(n.length - 40)} more before that.</p>` : ""}${ticks.length ? `<p class="d-note">${ticks.length === 1 ? "One value is" : `${count(ticks.length, "value")} are`} different every time: ${ticks.slice(0, 8).map(p => `<code>${esc(p)}</code>`).join(", ")}${ticks.length > 8 ? " and more" : ""}.</p>` : ""}`;
}
const askAnswer = () => { const p = bare(ANS.at), n = ANS.news.slice(0, 30); return `This is about the answer of http://127.0.0.1:8765${ANS.at}, read at ${clock(ANS.came, true)} ET. ${madeBy(p) ? `${madeBy(p)} makes it. ` : ""}${shownOn(p) ? `It is shown on ${shownOn(p)}.` : ""}\n`
  + (n.length ? `\nThese values changed there:\n${n.map(x => `  ${clock(x.t, true)} ${x.p}: ${x.a === undefined ? "new" : String(x.a).slice(0, 80)} -> ${x.b === undefined ? "gone" : String(x.b).slice(0, 80)}`).join("\n")}\n` : "")
  + (ANS.sift ? `\nI looked for "${ANS.sift}":\n${[...ANS.flat].filter(([q, v]) => ANS.sift.toLowerCase().split(/\s+/).every(w => `${q} ${v}`.toLowerCase().includes(w))).slice(0, 30).map(([q, v]) => `  ${q} = ${String(v).slice(0, 120)}`).join("\n")}\n` : "") + "\nWhat I want: "; };

function paintAnswer(){
  if(tab !== "answers" || !$("ansTree")) return;
  const p = bare(ANS.at), ok = ANS.flat;
  document.querySelectorAll("#ansList button").forEach(b => b.setAttribute("aria-current", b.dataset.at === p));
  $("ansSays").innerHTML = !ANS.at ? "Pick an address on the left, or type one: it is asked the way a page asks it." : ANS.busy && !ANS.came ? "Asking." : ANS.err ? `<span class="bad">${esc(ANS.err)}</span>`
    : `${ms(ANS.took)}, ${ANS.text.length < 1e4 ? `${num(ANS.text.length)} bytes` : size(ANS.text.length)}${ok ? `, ${count(ok.size, "value")}` : ""}, read at ${clock(ANS.came, true)} ET. ${[madeBy(p) && `Made by <a href="#code=${esc(madeBy(p).split(",")[0])}"><code>${esc(madeBy(p))}</code></a>`, shownOn(p) && `shown on ${esc(shownOn(p))}`].filter(Boolean).join(", ")}`;
  $("ansDo").hidden = !ANS.came;
  $("ansWatch").textContent = ANS.watch ? "Stop watching" : "Watch it";
  $("ansWatch").setAttribute("aria-pressed", ANS.watch);
  $("ansNews").innerHTML = news();
  NODE = [];
  $("ansTree").innerHTML = !ANS.came ? "" : !ok ? `<pre>${esc(ANS.text.slice(0, 2e5))}</pre>` : ANS.sift ? sifted() : nest(ANS.j) ? branch(ANS.j, "") : `<div>${shown(ANS.j)}</div>`;
}
let nextLook = 0;
async function askAt(at, again){
  clearTimeout(nextLook);
  if(!/^\/api\/[\w/-]+(\?.*)?$/.test(at)){ Object.assign(ANS, {at, came: 0, err: "An address here begins with /api/"}); paintAnswer(); return; }
  if(!again) Object.assign(ANS, {at, j: undefined, flat: null, text: "", err: "", came: 0, sift: "", news: [], since: 0, rounds: 0, often: new Map(), watch: false, open: new Set(), whole: new Set()});
  const was = ANS.flat, before = ANS.came, t0 = performance.now();
  ANS.busy = true;
  if(!again) paintAnswer();
  let r, text = "";
  try{ r = await fetch(at, {cache: "no-store"}); text = await r.text(); }catch(e){}
  if(ANS.at !== at) return;                         // another one was picked meanwhile
  ANS.busy = false;
  if(!r) ANS.err = "INTRAQ does not answer. Is it running?";
  else{
    let j;
    try{ j = JSON.parse(text); }catch(e){}
    Object.assign(ANS, {text, j, flat: j === undefined ? null : new Map(flat(j)), took: performance.now() - t0, came: Date.now(), err: r.ok ? "" : `It answered ${r.status}: ${(j && (j.error || j.why)) || text.slice(0, 200)}`});
    if(again && was && ANS.flat){
      ANS.since = ANS.since || before;
      const t = ANS.came, now = ANS.flat, diff = [...now].filter(([p, v]) => !Object.is(was.get(p), v)).map(([p, v]) => ({t, p, a: was.has(p) ? was.get(p) : undefined, b: v})).concat([...was].filter(([p]) => !now.has(p)).map(([p, v]) => ({t, p, a: v, b: undefined})));
      ANS.rounds++;
      for(const x of diff) ANS.often.set(x.p, (ANS.often.get(x.p) || 0) + 1);
      ANS.news = [...diff, ...ANS.news].slice(0, 2000);
    }
  }
  paintAnswer();
  if(ANS.watch && tab === "answers") nextLook = setTimeout(() => askAt(at, true), 5000);
}
function drawAnswers(){
  const list = addresses(), to = ANS.want;
  $("tab").innerHTML = `<div class="d-ans"><nav id="ansList" aria-label="Addresses"><p class="d-note">${count(list.length, "address", "addresses")}, with the typical time and the size of each since the start.</p>${list.map(a => `<button type="button" class="plain" data-at="${esc(a.path)}"><code>${esc(a.path.replace("/api/", ""))}</code><small>${a.n ? ms(a.typical) : ""}</small><small>${a.n ? num(a.kb, a.kb < 10 ? 1 : 0) + " KB" : "not asked"}</small></button>`).join("")}</nav>
    <section><form id="ansForm"><input type="text" id="ansAt" value="${esc(ANS.at)}" spellcheck="false" autocomplete="off" aria-label="Address" placeholder="/api/…"><button>Ask</button></form><p id="ansSays" class="says"></p>
    <div id="ansDo" class="vote" hidden><button type="button" id="ansAgain">Ask again</button><button type="button" id="ansWatch">Watch it</button><button type="button" id="ansCopy">Copy the answer</button>${asker("answer", askAnswer)}<input type="text" id="ansSift" value="${esc(ANS.sift)}" spellcheck="false" autocomplete="off" aria-label="Show only what has these words" placeholder="Show only what has…"></div>
    <div id="ansNews"></div><div id="ansTree" class="tree"></div></section></div>`;
  $("ansForm").onsubmit = e => { e.preventDefault(); const at = $("ansAt").value.trim(); location.hash === "#answers=" + encodeURIComponent(at) ? askAt(at) : location.hash = "answers=" + encodeURIComponent(at); };
  $("ansList").onclick = e => { const b = e.target.closest("button"); if(b) location.hash = "answers=" + encodeURIComponent(inFull(b.dataset.at)); };
  $("ansAgain").onclick = () => askAt(ANS.at, true);
  $("ansWatch").onclick = () => { ANS.watch = !ANS.watch; clearTimeout(nextLook); if(ANS.watch) askAt(ANS.at, true); else paintAnswer(); };
  $("ansCopy").onclick = async e => { try{ await navigator.clipboard.writeText(ANS.text); e.target.textContent = "Copied"; }catch(x){ e.target.textContent = "This window may not copy"; } setTimeout(() => { if(e.target.isConnected) e.target.textContent = "Copy the answer"; }, 2500); };
  $("ansSift").oninput = e => { ANS.sift = e.target.value.trim(); paintAnswer(); };
  $("ansTree").onclick = async e => {
    const w = e.target.closest("[data-whole]"), p = e.target.closest("[data-path]");
    if(w){ ANS.whole.add(w.dataset.whole); paintAnswer(); }
    if(p){ try{ await navigator.clipboard.writeText(p.dataset.path); p.classList.add("done"); setTimeout(() => p.classList.remove("done"), 900); }catch(x){} }
  };
  $("ansTree").addEventListener("toggle", e => {    // a branch is drawn when it is opened, and stays open when the answer is asked again
    const d = e.target, [v, at] = NODE[d.dataset.n] || [];
    if(!v) return;
    d.open ? ANS.open.add(at) : ANS.open.delete(at);
    if(d.open && d.children.length === 1) d.insertAdjacentHTML("beforeend", branch(v, at));
  }, true);
  if(to && to !== ANS.at && !ANS.busy){ ANS.want = ""; $("ansAt").value = to; askAt(to); }
  else paintAnswer();
}
