// All pages of INTRAQ at once: one running copy goes through them out of sight, and a still copy of each stays here. To see what a look does
// everywhere, and to find what does not fit or breaks, at every size.
"use strict";
let stills = null, wide = 1920, wears = "", walk = 0;       // the copies on the screen, the window's width, the skin, and which walk is the newest
const SIZES_ = [1920, 1366, 900];

function walker(m, t){                              // a running copy of the app out of sight. Like every copy here it keeps nothing and never sounds (dress)
  const f = Object.assign(document.createElement("iframe"), {className: "walker", title: "INTRAQ, going through its pages", src: "/"});
  document.body.append(f);
  return new Promise(ok => { f.onload = () => {
    const w = f.contentWindow, real = w.fetch;
    f.wrong = []; f.asked = 0;
    w.fetch = (...a) => { f.asked++; return real(...a).finally(() => f.asked--); };
    w.addEventListener("error", e => f.wrong.push(e.message));
    w.addEventListener("unhandledrejection", e => f.wrong.push(String(e.reason && e.reason.message || e.reason)));
    dress(f, S.notes.looks.find(l => l.id === wears), "cockpit", () => ok(f), m, t);
  }; });
}
const settled = f => new Promise(ok => {             // nothing asked for and nothing redrawn for a quarter of a second, or six seconds gone
  const w = f.contentWindow, start = performance.now(), shown = w.document.querySelector('[id$="View"]:not([hidden])') || w.document.body;      // the page itself: a clock above it never rests
  let last = start;
  const seen = new w.MutationObserver(() => { last = performance.now(); });
  seen.observe(shown, {subtree: true, childList: true, characterData: true});
  const look = setInterval(() => { const n = performance.now(); if(f.isConnected && (f.asked || n - last < 250) && n - start < 6000) return; clearInterval(look); seen.disconnect(); ok(); }, 40);
});
function still(d){                                  // the page as it stands: its painted charts as pictures, without its code and the other pages
  const c = d.documentElement.cloneNode(true), painted = d.querySelectorAll("canvas");
  c.querySelectorAll("canvas").forEach((x, i) => { const at = painted[i], img = d.createElement("img"); img.className = at.className; img.style.cssText = `${at.style.cssText};width:${at.offsetWidth}px;height:${at.offsetHeight}px`; if(at.width && at.height) img.src = at.toDataURL(); x.replaceWith(img); });
  c.querySelectorAll('script,iframe,[id$="View"][hidden]').forEach(x => x.remove());
  c.querySelector("head").prepend(Object.assign(d.createElement("base"), {href: location.origin + "/"}));
  return "<!DOCTYPE html>" + c.outerHTML;
}
function faults(f){                                 // what is wrong whatever the page says: too wide, a broken number, an error in its code
  const w = f.contentWindow, d = w.document, over = d.documentElement.scrollWidth - w.innerWidth, out = over > 0 ? [`${over} px wider than its window`] : [];
  const all = d.createTreeWalker(d.querySelector('[id$="View"]:not([hidden])') || d.body, w.NodeFilter.SHOW_TEXT);
  for(let n = all.nextNode(); n; n = all.nextNode()){
    const bad = /\bNaN\b|\bundefined\b|\[object |Invalid Date|^\s*null\s*$/.exec(n.data);
    if(bad && n.parentElement.checkVisibility()) out.push(`it says “${n.data.trim().slice(0, 60)}”`);
  }
  return [...new Set([...out, ...f.wrong.filter(x => !/^ResizeObserver loop/.test(x)).map(x => `error: ${x}`)])];      // that one is the browser's own notice: it goes on in the next frame
}
async function through(m, t, w, each, go, all = true){        // every page in one market, theme and width (or only those that have a market); `go` false ends it
  const f = await walker(m, t), app = f.contentWindow;
  f.style.width = w + "px";
  const pages = app.eval("VIEW_IDS.map(p => ({id: p, name: p === 'backtest' ? 'Alpha Ledger: tests and past levels' : pageName(p), both: !NO_MARKET_PAGES.includes(p)}))");
  try{
    for(const p of pages.filter(p => all || p.both)){
      if(!go()) break;
      f.wrong.length = 0;
      app.eval(`setPage(${JSON.stringify(p.id)})`);
      await settled(f);
      if(go()) await each(p, f);
    }
  }finally{ f.remove(); }
}

function drawPages(){
  tone = tone || document.documentElement.dataset.theme;
  const key = [mkt, tone, wide, wears].join(), skins = S.notes.looks.filter(l => l.skin);
  $("tab").innerHTML = `<div class="ctl">${pick("mkt", mkt, [["NQ", "NQ"], ["ES", "ES"]])}${pick("tone", tone, [["dark", "Dark"], ["light", "Light"]])}${pick("wide", wide, SIZES_.map(w => [w, w + " px"]))}
      <select id="wears" aria-label="The look the pages wear"><option value="">as it is today</option>${skins.map(l => `<option value="${esc(l.id)}"${l.id === wears ? " selected" : ""}>in ${esc(l.name)}</option>`).join("")}</select>
      <span><button type="button" id="again">Take them again</button><button type="button" id="sweep">Check every size, market and theme</button></span><span class="saved" id="walked" aria-live="polite"></span></div>
    <div id="swept">${sweeps}</div><div class="pages" id="pages"></div>`;
  document.querySelectorAll("[data-mkt]").forEach(b => b.onclick = () => { mkt = b.dataset.mkt; drawPages(); });
  document.querySelectorAll("[data-tone]").forEach(b => b.onclick = () => { tone = b.dataset.tone; drawPages(); });
  document.querySelectorAll("[data-wide]").forEach(b => b.onclick = () => { wide = +b.dataset.wide; drawPages(); });
  $("wears").onchange = e => { wears = e.target.value; drawPages(); };
  $("again").onclick = () => { stills = null; drawPages(); };
  $("sweep").onclick = sweepAll;
  new ResizeObserver(fitStills).observe($("pages"));
  if(stills && stills.key === key){ stills.list.forEach(tile); $("walked").textContent = summed(stills); return; }
  takeStills(key);
}
const summed = s => { const n = s.list.filter(x => x.bad.length).length; return `${count(s.list.length, "page")}, taken ${clock(s.at)}. ${n ? `${count(n, "has", "have")} a fault.` : "No fault shows."}`; };
function tile(x){
  const a = Object.assign(document.createElement("a"), {href: `#point=${x.id}`, title: "Open it to click a card"}), f = Object.assign(document.createElement("iframe"), {title: "", tabIndex: -1, srcdoc: x.html});
  f.setAttribute("sandbox", "allow-same-origin");
  f.dataset.w = x.w;
  a.innerHTML = `<span class="pic"></span><b>${esc(x.name)}</b>${x.bad.map(t => `<small class="only">${esc(t)}</small>`).join("")}`;
  a.firstChild.append(f);
  $("pages").append(a);
  fitStills();
}
const fitStills = () => document.querySelectorAll(".pages .pic").forEach(p => { const f = p.firstChild, w = +f.dataset.w, s = p.clientWidth / w; Object.assign(f.style, {width: w + "px", height: p.clientHeight / s + "px", transform: `scale(${s})`}); });
async function takeStills(key){
  const run = ++walk, go = () => run === walk && tab === "pages", list = [];
  $("walked").textContent = "Opening INTRAQ out of sight.";
  await through(mkt, tone, wide, (p, f) => { const x = {...p, w: wide, bad: faults(f), html: still(f.contentDocument)}; list.push(x); tile(x); $("walked").textContent = `${p.name} is here, the next one follows.`; }, go);
  if(go()){ stills = {key, list, at: Date.now()}; $("walked").textContent = summed(stills); }
}
let sweeps = "";                                    // what the last check of everything found
async function sweepAll(){
  const run = ++walk, go = () => run === walk && tab === "pages", bad = [], rounds = ["dark", "light"].flatMap(t => SIZES_.flatMap(w => ["NQ", "ES"].map(m => [m, t, w])));
  let n = 0;
  for(const [i, [m, t, w]] of rounds.entries()) await through(m, t, w, (p, f) => {
    n++;
    for(const b of faults(f)) bad.push([p.name, `${p.both ? m + ", " : ""}${t}, ${w} px`, b]);
    $("walked").textContent = `Round ${i + 1} of ${rounds.length}: ${p.name}, ${m}, ${t}, ${w} px. ${count(bad.length, "fault")} so far.`;
  }, go, m === "NQ");
  if(!go()) return;
  sweeps = `<section><h2>${bad.length ? count(bad.length, "fault") : "No fault"} in ${count(n, "view")}</h2><p class="d-note">Every page in both themes at 1920, 1366 and 900 px, and in both markets where it has one. Checked ${when(Date.now())}: wider than its window, a broken number, an error in its code. Taste is yours.</p>
    <div class="rows three">${bad.map(([a, b, c]) => `<div><span>${esc(a)}</span><span class="quiet">${esc(b)}</span><span>${esc(c)}</span></div>`).join("")}</div>${bad.length ? `<p class="d-ask">${asker("sweep", () => "Fix these faults of INTRAQ's pages. Each was seen on the running app.\n\n" + bad.map(b => b.join(": ")).join("\n"))}</p>` : ""}</section>`;
  $("swept").innerHTML = sweeps;
  $("walked").textContent = "";
}
