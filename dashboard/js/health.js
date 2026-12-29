// The Data health page: every source, the math check, and the About card.

// ---------- data health: every outside source, when it last worked, whether its last try failed
let sources = null;
const HL = {ok: ["ok", "Working"], partial: ["warn", "Working, partly"], late: ["warn", "Late"], waiting: ["", "Not checked yet"],
            failing: ["bad", "Last try failed"], down: ["bad", "Not working"]};
// the hosted copy is only as fresh as its last build: about every 3-6 min while futures trade, hourly otherwise
const buildLag = iso => STATIC && (Date.now() - Date.parse(iso)) / 60000 > (sessionLabel(new Date())[0] === "Futures closed" ? 90 : 20);
async function loadSources(){
  try { sources = await okJson(await fetchFresh(API.sources)); }
  catch(e) { sources = {...(sources || {sources: []}), error: offline(e)}; }
  const bad = (sources.sources || []).some(r => r.status === "failing" || r.status === "down");     // red = failed; late stays amber
  document.querySelector('#pages button[data-p="health"]').classList.toggle("alert", !!bad);
  if(page === "health") renderSources();
}
// a healthy row is one line (name and when it last worked); its source, detail and pages open on a click. Anything late,
// failing, partial or not checked yet is always open with its reason, above the healthy ones
const hlOpen = new Set();
const hlFold = (key, name, when, body) => `<details class="hl-d" data-k="${esc(key)}"${hlOpen.has(key) ? " open" : ""}><summary title="${esc(name)}"><i class="dot ok"></i><b>${esc(name)}</b><span>${esc(when)}</span></summary><div class="hl-msg">${body}</div></details>`;
const hlWire = box => box.querySelectorAll(".hl-d").forEach(d => d.ontoggle = () => { d.open ? hlOpen.add(d.dataset.k) : hlOpen.delete(d.dataset.k); });
function renderSources(){
  if(!sources){ $("hlList").innerHTML = '<div class="expl">Checking every source...</div>'; return; }
  const rows = (sources.sources || []).slice();
  if(STATIC && sources.now) rows.unshift({name: "Hosted site", provider: "GitHub Actions", pages: ["Every page"], last_ok: sources.now,
    status: buildLag(sources.now) ? "late" : "ok", detail: "Rebuilt about every 3 minutes in cash hours, every 6 minutes overnight while futures trade, and hourly when they are closed."});
  const n = rows.filter(r => !["ok", "waiting"].includes(r.status)).length, wait = rows.filter(r => r.status === "waiting").length;
  $("hlSub").textContent = sources.error || (n ? `${n} of ${rows.length} need attention` + (wait ? `, ${wait} not checked yet` : "") : wait ? `${rows.length - wait} working, ${wait} not checked yet`
    : `All ${rows.length} working`) + (sources.now ? ` · checked ${ago(sources.now)}` : "");
  const rank = {down: 0, failing: 1, late: 2, partial: 3, waiting: 4, ok: 5};          // problems first, otherwise the order stays
  rows.sort((a, b) => (rank[a.status] ?? 5) - (rank[b.status] ?? 5));
  const say = r => {
    const [cls, word] = HL[r.status] || ["", r.status], msg = polish(r.error || r.note || r.detail || "");
    const when = r.last_ok ? `worked ${Date.now() - Date.parse(r.last_ok) < 60000 ? "just now" : dur(Date.now() - Date.parse(r.last_ok)) + " ago"}` : "no good copy yet";
    const used = (r.pages || []).length ? `<span>Used by: ${esc(r.pages.map(p => p[0].toUpperCase() + p.slice(1)).join(", "))}</span>` : "";
    if(r.status === "ok") return hlFold("s:" + r.name, r.name, when.replace(/^worked /, ""), `<span>${esc(r.provider || "")}</span>${esc(msg)}${used}`);
    return `<div class="hl-row"><i class="dot ${cls}"></i><div><b>${esc(r.name)}</b><span>${esc(r.provider || "")}</span></div>
      <div><b>${esc(word)}</b><span>${esc(when)}</span></div>
      <div class="hl-msg">${esc(msg)}${used}</div></div>`;
  };
  const good = rows.filter(r => r.status === "ok"), rest = rows.filter(r => r.status !== "ok");
  const board = store.get("gex.health.view", "list") === "board";
  $("hlList").hidden = board; $("hlBoard").hidden = !board;
  document.querySelectorAll("#hlWays button").forEach(b => b.setAttribute("aria-pressed", String((b.dataset.v === "board") === board)));
  if(board) return drawBoard(rows);
  $("hlList").innerHTML = rest.map(say).join("") + (good.length ? `<div class="hl-grid">${good.map(say).join("")}</div>` : "");
  hlWire($("hlList"));
}
function hlShow(v){
  store.set("gex.health.view", v); loosen($("hlList").closest(".card")); renderSources(); settle();
}
$("hlWays").addEventListener("click", e => { const b = e.target.closest("button"); if(b) hlShow(b.dataset.v); });

// ---------- the patch bay, the second view (the owner's pick from the developer dashboard, 27 Dec 2026): every provider, every page and the wires
// between. A click on a provider pulls its plug and shows which pages would miss something; a click on a page shows all it needs. It only shows
const HL_WHO = [[/github|^git:|hosted site|archive branch|this site's own/i, "GitHub"], [/tradier/i, "Tradier"], [/yahoo/i, "Yahoo Finance"],
  [/robinhood/i, "Robinhood"], [/nasdaq/i, "Nasdaq.com"], [/\bOCC\b/, "OCC"], [/slickcharts/i, "slickcharts.com"], [/forexfactory/i, "ForexFactory"], [/truth social/i, "Truth Social"], [/cftc/i, "CFTC"],
  [/treasurydirect/i, "TreasuryDirect"], [/fiscal data/i, "Treasury"], [/ny fed/i, "New York Fed"], [/\bfred\b/i, "FRED"], [/federalreserve/i, "Federal Reserve"]];
const HL_PAGE = {"TradingView paste": "Copy for TradingView", "Weekly recap": "Briefings", "Top ticker": "The ticker"};
const hlWho = p => { const who = new Set([...HL_WHO.filter(([re]) => re.test(p)).map(x => x[1]), ...[...p.matchAll(/Data: ([^)]+)|^(.+) \(local only\)$/g)].map(m => m[1] || m[2])]);      // a source this PC keeps to itself says its own name
  return who.size || !p || /INTRAQ|\bthis PC\b/.test(p) ? who : who.add(p.split(/[:(,;]/)[0].trim()); };      // and one that no list knows yet (the funds' lists, 29 Dec 2026)
const hlBad = q => Math.max(0, ...q.map(r => ({ok: 0, waiting: 1, partial: 2, late: 2}[r.status] ?? 3))), HL_WIRE = ["", "wait", "late", "bad"];
const hlN = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
let hlPick = null;
function wiring(rows){                                       // a source that names two providers hangs on both; INTRAQ's own calculations have no plug
  const from = new Map(), needs = new Map();
  for(const r of rows) for(const who of hlWho(r.provider || "")){
    const f = from.get(who) || from.set(who, {name: who, rows: [], pages: new Map()}).get(who); f.rows.push(r);
    for(const p of new Set((r.pages || []).map(p => HL_PAGE[p] || p[0].toUpperCase() + p.slice(1)).flatMap(p => p === "Levels" ? [p, "Cockpit"] : [p]))){      // the Cockpit shows the same levels
      f.pages.set(p, [...(f.pages.get(p) || []), r]); needs.set(p, (needs.get(p) || new Set()).add(who)); }
  }
  // the order that keeps the wires short: providers with the most pages first, each page beside the providers it hangs on
  const a = [...from.values()].filter(f => f.pages.size).sort((x, y) => y.pages.size - x.pages.size || y.rows.length - x.rows.length);
  const at = p => { const q = [...needs.get(p)].map(w => a.findIndex(f => f.name === w)); return q.reduce((s, x) => s + x, 0) / q.length; };
  return {a, b: [...needs.keys()].sort((p, q) => at(p) - at(q))};
}
function drawBoard(rows){
  const {a, b} = wiring(rows), src = hlPick && hlPick.k === "from" && a.find(f => f.name === hlPick.n), pg = hlPick && hlPick.k === "to" && b.includes(hlPick.n) ? hlPick.n : null;
  const feeds = pg ? a.filter(f => f.pages.has(pg)) : [], off = rows.filter(r => !["ok", "waiting"].includes(r.status)), wait = rows.filter(r => r.status === "waiting").length;
  const age = q => { const t = Math.max(...q.map(r => Date.parse(r.last_ok) || 0)); return t ? (Date.now() - t < 60000 ? "just now" : dur(Date.now() - t) + " ago") : "no good copy yet"; };
  const say = src ? `Without ${src.name}, ${hlN(src.pages.size, "page")} would miss something` : pg ? `${pg} needs ${hlN(feeds.length, "provider")}`
    : off.length ? `${off.length} of ${rows.length} sources need${off.length === 1 ? "s" : ""} attention` : wait ? `Nothing is wrong: ${rows.length - wait} work, ${wait} not checked yet` : `All ${rows.length} sources work`;
  const more = src ? src.rows.map(r => r.name).join(", ") : pg ? [...new Map(feeds.flatMap(f => f.pages.get(pg)).map(r => [r.name, `${r.name} (${age([r])})`])).values()].join(", ")
    : `${off.length ? off.map(r => `${r.name}: ${(HL[r.status] || ["", r.status])[1].toLowerCase()}`).join(", ") + ". " : ""}Click a provider to pull its plug, or a page to see what it needs.`;
  const plug = f => `<button type="button" data-k="from" data-n="${esc(f.name)}" aria-pressed="${f === src}" class="${f === src ? "out" : HL_WIRE[hlBad(f.rows)]}${pg && !f.pages.has(pg) ? " dim" : ""}"><span><b>${esc(f.name)}</b><small>${hlN(f.rows.length, "source")}, ${age(f.rows)}</small></span><i></i></button>`;
  const hole = p => { const lost = src && src.pages.has(p), n = a.filter(f => f.pages.has(p));
    return `<button type="button" data-k="to" data-n="${esc(p)}" aria-pressed="${p === pg}" class="${lost ? "lost" : ""}${src && !lost || pg && p !== pg ? " dim" : ""}"><i></i><span><b>${esc(p)}</b><small>${lost ? `loses ${hlN(src.pages.get(p).length, "source")}` : n.length === 1 ? `needs ${esc(n[0].name)}` : `needs ${n.length} providers`}</small></span></button>`; };
  const wires = a.flatMap(f => [...f.pages].map(([p, q]) => ({f: f.name, p, c: src ? (f === src ? "cut" : "off") : pg ? (p === pg ? "on" : "off") : HL_WIRE[hlBad(q)]}))).sort((x, y) => (x.c && x.c !== "off") - (y.c && y.c !== "off"));
  const had = document.activeElement && document.activeElement.closest("#hlBoard") ? document.activeElement.dataset.n : null;
  $("hlBoard").innerHTML = `<div class="hb-say"><b>${esc(say)}</b><p title="${esc(more)}">${esc(more)}</p></div><div class="hb"><svg aria-hidden="true">${wires.map(w => `<path class="${w.c}" data-f="${esc(w.f)}" data-p="${esc(w.p)}"/>`).join("")}</svg>
    <div class="hb-c">${a.map(plug).join("")}</div><div class="hb-c r">${b.map(hole).join("")}</div></div>`;
  if(had){ const x = document.querySelector(`#hlBoard [data-n="${CSS.escape(had)}"]`); if(x) x.focus({preventScroll: true}); }
  layWires();
}
function layWires(){                                         // from plug to hole, hanging a little, as a cable does
  const hb = document.querySelector("#hlBoard .hb"); if(!hb) return;
  const box = hb.getBoundingClientRect(), mid = (k, n) => { const r = hb.querySelector(`button[data-k="${k}"][data-n="${CSS.escape(n)}"] i`).getBoundingClientRect(); return [r.left + r.width / 2 - box.left, r.top + r.height / 2 - box.top]; };
  hb.querySelectorAll("path").forEach(e => { const [x, y] = mid("from", e.dataset.f), [u, v] = mid("to", e.dataset.p), sag = 16 + Math.abs(u - x) * .022;
    e.setAttribute("d", `M${x} ${y}C${x + (u - x) * .38} ${y + sag} ${x + (u - x) * .62} ${v + sag} ${u} ${v}`); });
}
new ResizeObserver(layWires).observe($("hlBoard"));
$("hlBoard").addEventListener("click", e => { const b = e.target.closest("button"); if(!b && !hlPick) return; hlPick = b && !(hlPick && hlPick.n === b.dataset.n && hlPick.k === b.dataset.k) ? {k: b.dataset.k, n: b.dataset.n} : null; renderSources(); });

// ---------- about (gexpro/about.py): the version, this PC's data folder, and the disclaimer
var about = null;                                   // var: render() may read it before this line has run
async function loadAbout(){
  try { about = await (await fetchFresh(API.about)).json(); } catch(e) { about = about || {error: offline(e)}; }
  renderAbout();
  if(data) document.title = `INTRAQ${about.label ? " " + about.label : ""} · ${market}`;
}
function renderAbout(){
  if(!about) return;
  $("abSub").textContent = about.error || `Version ${about.label || about.version}${about.commit ? " · " + about.commit : ""}`;
  const rows = [["Version", `${about.version || "unknown"}${about.commit ? " (commit " + about.commit + ")" : ""}`,
    about.behind == null ? (STATIC ? "the hosted copy" : "not compared with GitHub yet") : about.behind ? `${about.behind} newer commit${about.behind === 1 ? "" : "s"} on GitHub: git pull, then start it again`
      : about.restart ? `${about.restart} newer commit${about.restart === 1 ? " is" : "s are"} in the folder and not running yet: start it again` : "up to date with GitHub"]];
  if(!STATIC && about.data_dir) rows.push(["Data on this PC", about.data_dir, `logs in ${about.logs}`]);
  const lb = about.last_backup;
  if(!STATIC && "last_backup" in about) rows.push(["Last backup", lb ? `${dayName(etDay(new Date(lb.at)))}, ${tmET(Date.parse(lb.at))} ET` : "never made",
    `${lb ? `${lb.file}${lb.here ? "" : " (not there now)"}. ` : ""}A backup on another drive survives this one: python -m gexpro backup --out D:\\ (your drive).`,
    "The raw Tradier answers, the Tradier record and the levels ledger are also copied to your private GitHub repo."]);
  if(!STATIC) rows.push(["Developer dashboard", "ideas, new looks, speed, errors, code", "or type DEV"]);
  const act = {"Data on this PC": '<button class="btn ghost sm" type="button" id="abOpen">Open the folder</button>', "Developer dashboard": '<button class="btn ghost sm" type="button" id="abDev">Open it</button>'};
  $("abList").innerHTML = rows.map(([k, v, note, more], i) => `<div class="hl-row"><i class="dot ${i === 0 && (about.behind || about.restart) || k === "Last backup" && !lb ? "warn" : "ok"}"></i><div><b>${esc(k)}</b><span>${esc(v)}</span></div>
    <div>${act[k] || ""}</div><div class="hl-msg">${esc(note)}${more ? ` <span class="note">${esc(more)}</span>` : ""}</div></div>`).join("");
  $("abNote").textContent = about.disclaimer || "Not investment advice. Levels are estimates.";
  const o = $("abOpen"), dev = $("abDev");
  if(dev) dev.onclick = openDev;
  if(o) o.onclick = () => fetch("/api/about/open-folder", {method: "POST", headers: {"X-GEX-Action": "1"}}).catch(() => {});
}

// ---------- math check (local only): gexpro/mathcheck.py
let mc = null, mcOpen = {};
$("mcCard").hidden = STATIC;                                   // shown from the first paint: its height is reserved (DEFAULT_H)
async function loadMathCheck(){
  if(STATIC) return;
  try { mc = await (await fetch("/api/mathcheck", {cache: "no-store"})).json(); } catch(e) { mc = {error: offline(e)}; }
  renderMathCheck();
  if(mc && mc.running) setTimeout(() => { if(page === "health") loadMathCheck(); }, 3000);
}
function renderMathCheck(){
  $("mcCard").hidden = STATIC;
  if(STATIC || !mc) return;
  // a skip is not a pass (amber); differences or a step that did not finish need a look (red)
  const checks = mc.checks || [], bad = checks.filter(c => c.verdict !== "all match" && c.verdict !== "skipped").length;
  const skip = checks.filter(c => c.verdict === "skipped").length;
  $("mcRun").disabled = !!mc.running; $("mcRun").textContent = mc.running ? "Running..." : "Run";
  $("mcSub").textContent = mc.error || (mc.running ? `running since ${ago(mc.started)}`
    : !checks.length ? `not run yet · runs ${mc.schedule || "after every cash close"}`
    : `${bad ? bad + " of " + checks.length + " need a look" : "All match"}${skip ? ` · ${skip} skipped` : ""} · ${ago(mc.finished)} (${mc.trigger || "on request"}) · ${Math.round(mc.seconds)} s · runs ${mc.schedule || "after every cash close"}`);
  // a log line in a result (JSON) is not a result: the output button has it
  const sum = c => /^\s*\{/.test(c.summary || "") ? (c.verdict === "all match" ? "" : "the reason is in the output") : c.summary || "exit " + c.exit;
  const say = (c, i) => {
    const ok = c.verdict === "all match", out = `<button class="btn ghost sm" type="button" data-mc="${i}">${mcOpen[i] ? "Hide" : "Show"} the output</button>${mcOpen[i] ? `<pre class="mono-sm mc-out">${esc((c.tail || []).join("\n"))}</pre>` : ""}`;
    if(ok) return hlFold("m:" + c.name, c.name, "matches", `<span>${esc(sum(c))}</span><span>${esc(c.command)}</span>${out}`);
    return `<div class="hl-row"><i class="dot ${c.verdict === "skipped" ? "warn" : "bad"}"></i><div><b>${esc(c.name)}</b><span>${esc(c.command)}</span></div>
      <div><b>${esc(c.verdict)}</b><span>${esc(sum(c))}</span></div>
      <div class="hl-msg">${out}</div></div>`;
  };
  const rows = checks.map((c, i) => [c.verdict === "all match", say(c, i)]), good = rows.filter(r => r[0]);
  $("mcList").innerHTML = rows.filter(r => !r[0]).map(r => r[1]).join("") + (good.length ? `<div class="hl-grid">${good.map(r => r[1]).join("")}</div>` : "");
  hlWire($("mcList"));
  $("mcList").querySelectorAll("[data-mc]").forEach(b => b.onclick = () => { mcOpen[b.dataset.mc] = !mcOpen[b.dataset.mc]; renderMathCheck(); });
}
$("mcRun").onclick = async () => {
  $("mcRun").disabled = true;
  try { await fetch("/api/mathcheck/run", {method: "POST", headers: {"X-GEX-Action": "1"}}); } catch(e) {}
  loadMathCheck();
};
