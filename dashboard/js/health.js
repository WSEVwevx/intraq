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
  $("hlList").innerHTML = rest.map(say).join("") + (good.length ? `<div class="hl-grid">${good.map(say).join("")}</div>` : "");
  hlWire($("hlList"));
}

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
