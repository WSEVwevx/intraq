// The developer dashboard: how this copy of INTRAQ runs. One function per tab; every number is the app's own answer.
"use strict";
const $ = id => document.getElementById(id), S = {}, NYT = "America/New_York";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const num = (v, d = 0) => v == null || !isFinite(v) ? "unavailable" : Number(v).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
const count = (n, one, many = one + "s") => `${num(n)} ${n === 1 ? one : many}`;
const ms = v => v < 10 ? v.toFixed(1) + " ms" : v < 1000 ? Math.round(v) + " ms" : (v / 1000).toFixed(v < 9950 ? 1 : 0) + " s";
const size = b => b < 1e6 ? num(b / 1e3) + " KB" : b < 1e9 ? num(b / 1e6) + " MB" : num(b / 1e9, 1) + " GB";
const day = t => new Date(t).toLocaleDateString("en-CA", {timeZone: NYT});
const clock = (t, s) => new Date(t).toLocaleTimeString("en-US", {timeZone: NYT, hour: "numeric", minute: "2-digit", ...(s ? {second: "2-digit"} : {})});
function when(t){                                  // "2:46 AM" today, "Thu 1:00 PM" within a week, else "Dec 18, 1:00 PM"
  if(!t) return "never";
  const d = Math.abs(new Date(t) - Date.now()) / 864e5, at = clock(t);
  if(day(t) === day(Date.now())) return at;
  return new Date(t).toLocaleDateString("en-US", {timeZone: NYT, ...(d < 6 ? {weekday: "short"} : {month: "short", day: "numeric"})}) + (d < 6 ? " " : ", ") + at;
}
const span = s => s < 90 ? Math.round(s) + " s" : s < 5400 ? Math.round(s / 60) + " min" : s < 172800 ? `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min` : Math.round(s / 86400) + " days";
const median = a => a.length ? [...a].sort((x, y) => x - y)[a.length >> 1] : null;

// when this page was last open: away for two hours or more, and what came since then is new
let stay = {};
try{ stay = JSON.parse(localStorage.getItem("intraq.dev.here") || "{}"); }catch(e){}
if(!stay.last || Date.now() - stay.last > 72e5) stay = {since: stay.last || Date.now() - 864e5};
const seenNow = () => { stay.last = Date.now(); try{ localStorage.setItem("intraq.dev.here", JSON.stringify(stay)); }catch(e){} };

const READ = {since: `/api/dev/since?t=${Math.floor(stay.since / 1000)}`, works: "/api/dev/works", versions: "/api/dev/versions", tests: "/api/dev/tests", replay: "/api/dev/replay", run: "/api/dev/run", log: "/api/dev/log", files: "/api/dev/files", notes: "/api/dev/notes", all: "/api/all", about: "/api/about",
  sources: "/api/sources", pass: "/api/passcheck", math: "/api/mathcheck", studies: "/api/studies", nq: "/api/ledger?market=NQ", es: "/api/ledger?market=ES"};
const KEEP = {since: 60, works: 60, nq: 60, es: 60, notes: 60};        // seconds: these change slowly, and a tab that refreshes itself need not ask every time
const WHY = {}, GOT = {}, CAME = {}, ASKED = {};    // why an answer is missing, when each came last (by the clock, and by the page's own: a replay stops the first), and the ones on their way
let marked = 0;                                    // when the notes last changed here
const notesNow = j => { S.notes = {...S.notes, ...j}; marked = performance.now(); };     // an action's answer (plans.js, ask.js, maker.js) is the newest there is
async function get(path){
  let r;
  try{ r = await fetch(path, {cache: "no-store"}); }catch(e){ throw new Error("INTRAQ does not answer. Is it running?"); }
  const j = await r.json().catch(() => ({}));
  if(!r.ok) throw new Error(j.why || j.error || `${path} answered ${r.status}`);
  return j;
}
async function readOne(n){                         // one that fails keeps its last answer, and the sentence at the top says so
  const at = performance.now();
  try{
    const j = await get(READ[n]);
    if(n === "about" && S.about && S.about.commit !== j.commit){ location.reload(); return; }       // INTRAQ was started on a newer version
    if(n !== "notes" || marked <= at) S[n] = j;       // notes asked for before the last change here do not know of it
    GOT[n] = Date.now(); CAME[n] = performance.now(); delete WHY[n];
  }catch(e){ WHY[n] = e.message; }
  delete ASKED[n];
}
const read = (names, again) => Promise.all(names.filter(n => !again || !CAME[n] || performance.now() - CAME[n] > (KEEP[n] || 0) * 1000).map(n => ASKED[n] = ASKED[n] || readOne(n)));
const missing = n => `<p>Unavailable: ${esc(WHY[n] || "It has not answered yet.")}</p>`;
async function act(path, form){
  const r = await fetch(path, {method: "POST", headers: {"X-GEX-Action": "1"}, body: new URLSearchParams(form)}), j = await r.json();
  if(!r.ok) throw new Error(j.error);
  return j;
}

// the tabs: what each reads, what it cannot be drawn without (`needs`; else all of it), how often, the function that draws it, and what
// an address opens in it (`pick`: #ideas=steady). plans.js has the ideas and the looks, strategy.js, pages.js, ask.js and answers.js their own
const TABS = {
  now: {name: "Now", key: "n", reads: ["run", "all", "about", "sources", "pass", "log", "nq", "es", "since", "works", "notes"], needs: ["run", "all", "about"], every: 10, draw: () => drawNow()},
  decide: {name: "Decide", key: "d", reads: ["notes"], draw: () => drawDecide()},
  ideas: {name: "Ideas", key: "i", reads: ["notes"], draw: () => drawIdeas(), pick: id => { idea = id; }},
  looks: {name: "New looks", key: "l", reads: ["notes"], draw: () => drawLooks(), pick: id => { look = id; side = "new"; }},
  strategies: {name: "Strategies", key: "r", reads: ["notes"], draw: () => drawStrategies(), pick: id => { strategy = id; }},
  pages: {name: "All pages", key: "p", reads: ["notes"], draw: () => drawPages()},
  was: {name: "Before and after", key: "b", reads: ["versions", "notes"], draw: () => drawWas(), pick: c => { WAS.commit = c; }},
  point: {name: "Point at it", key: "o", reads: ["files", "notes"], needs: ["notes"], draw: () => drawPoint(), pick: p => turnApp(p)},
  speed: {name: "Speed", key: "s", reads: ["run"], every: 5, draw: () => drawSpeed()},
  answers: {name: "Answers", key: "a", reads: ["run", "files"], draw: () => S.files.map ? drawAnswers() : drawCode(), pick: p => { ANS.want = p; }},
  errors: {name: "Errors", key: "e", reads: ["log"], every: 30, draw: () => drawErrors(), pick: k => { shownError = k; }},
  checks: {name: "Checks", key: "k", reads: ["math", "pass", "studies", "replay"], needs: [], every: 60, draw: () => drawChecks()},
  data: {name: "Data", key: "t", reads: ["files", "run"], every: 60, draw: () => drawData()},
  code: {name: "Code", key: "c", reads: ["files", "tests"], needs: ["files"], every: 60, draw: () => drawCode(), pick: p => { file = p; }},
};
let tab = "now", timer = 0;
async function open(to, keep){
  const [name, what] = to.split(/=(.*)/s);
  tab = TABS[name] ? name : "now";
  if(what && TABS[tab].pick) TABS[tab].pick(decodeURIComponent(what));
  clearTimeout(timer);
  tabsBar();
  if(!keep) $("tab").innerHTML = "";
  const t = TABS[tab], here = tab, needs = t.needs || t.reads;
  if(t.reads.every(n => S[n])) draw(t);              // what is known, at once
  await read(t.reads, keep);
  if(here !== tab) return;
  const gone = needs.filter(n => !S[n]);
  if(gone.length) $("tab").innerHTML = missing(gone[0]);
  else draw(t);
  tabsBar();
  sentence();
  if(t.every) timer = setTimeout(() => open(tab, true), t.every * 1000);
}
function draw(t){
  try{ t.draw(); }catch(e){ $("tab").innerHTML = `<p>This tab could not be drawn: ${esc(e.message)}</p><pre>${esc(e.stack)}</pre>`; }
}
function tabsBar(){
  const n = {decide: S.notes && undecided().length, strategies: S.notes && strategies().reduce((a, l) => a + unsaid(l), 0), errors: S.log && S.log.rows.filter(recent).length};
  $("tabs").innerHTML = Object.entries(TABS).map(([k, t]) => (k === "speed" ? "<i></i>" : "") + `<button type="button" role="tab" aria-selected="${k === tab}" data-k="${k}"><kbd>${t.key}</kbd>${t.name}`
    + (n[k] ? `<sup${k === "errors" ? ' class="bad"' : ""}>${n[k]}</sup>` : "") + "</button>").join("");
}
$("tabs").addEventListener("click", e => { const b = e.target.closest("button"); if(b){ endSearch(); location.hash = b.dataset.k; } });
window.addEventListener("hashchange", () => open(location.hash.slice(1)));

// what needs a look, worst first: sources, the last day's errors, this copy itself
const recent = r => r.is === "look" && Date.now() - new Date(r.last) < 864e5;
function troubles(){
  const out = [];
  for(const r of (S.sources || {sources: []}).sources) if(!["ok", "waiting"].includes(r.status))
    out.push({by: "source", s: r.status === "down" || r.status === "failing" ? "bad" : "warn", what: r.name, why: r.error || r.note || "no news for longer than usual", at: r.last_ok});
  for(const r of (S.log || {rows: []}).rows.filter(recent)) out.push({by: "log", s: "warn", what: r.msg.split("\n")[0].slice(0, 120), why: r.means || r.log, at: r.last});
  for(const [m, p] of Object.entries((S.pass || {}).markets || {})) if(p.verdict !== "match") out.push({s: "bad", what: `${m}: the recount differs from the levels`, why: p.summary, at: p.ran});
  const a = S.about || {};
  if(a.behind) out.push({s: "warn", what: `${count(a.behind, "update")} on GitHub ${a.behind === 1 ? "is" : "are"} not on this PC yet`, why: "git pull in the main folder, then start INTRAQ again"});
  else if(a.restart) out.push({s: "warn", what: `${count(a.restart, "update")} ${a.restart === 1 ? "is" : "are"} in the folder but not running yet`, why: "start INTRAQ again; on a trading day after the cash close"});
  if(a.version && !a.last_backup) out.push({s: "off", what: "INTRAQ's own backup was never made", why: "needs a second drive: python -m gexpro backup --out D:\\"});
  return out;
}
function session(){
  const st = ((S.all || {}).calendar || {}).states || [], now = Date.now(), i = st.findIndex(([t]) => new Date(t) > now);
  if(i < 1) return "";
  const next = st.slice(i).find(([, s]) => s !== st[i - 1][1] && !["CLOSED", "HOLIDAY"].includes(s));
  const is = {RTH: "The cash session is open.", ETH: "Futures trade; the cash session is shut.", CLOSED: "The market is shut", HOLIDAY: "Market holiday"}[st[i - 1][1]] || "";
  return next && !is.endsWith(".") ? `${is} until ${when(next[0])} ET.` : is;
}
function sentence(){
  const old = TABS[tab].reads.filter(n => WHY[n] && GOT[n]).map(n => GOT[n]);
  if(old.length){ $("say").textContent = `No answer since ${clock(Math.min(...old), true)}. What you see is from then.`; return; }
  if(!S.sources) return;
  const t = troubles().filter(x => x.s !== "off"), ok = S.sources.sources.filter(r => r.status === "ok").length;
  $("say").textContent = (t.length ? `${count(t.length, "thing needs", "things need")} a look: ${t[0].what}${t.length > 1 ? " and more" : ""}.` : `Everything works: ${ok} sources answered.`) + " " + session();
}

// ---------- Now: one number's way, from the quote to the recount
const STOPS = [
  ["Quotes", "`gexsys/providers/tradier.py` asks Tradier for every NDX, QQQ, SPX and SPY option, once a minute in the session. `tradier_raw.py` keeps each answer byte for byte."],
  ["Options", "`gexsys/normalize.py` drops what cannot be right: no strike, no bid and ask, expired. `gexsys/parity.py` finds each expiry's forward price from its calls and puts."],
  ["Gamma", "`gexsys/engine.py` works out every option's gamma (`gexsys/pricing.py`), times its open interest, with the assumed dealer side. This is the model."],
  ["Levels", "`gexsys/levels.py` and `extras.py` pick the walls, zero gamma and the first expiry's levels. `steady.py` stops a wall from jumping between two equal strikes."],
  ["Futures", "`gexsys/mapping.py` turns index prices into NQ and ES prices, with the ratio `gexsys/basis.py` measured."],
  ["Screen", "`gexsys/storage.py` saves the result, `gexsys/component.py` hands it out as /api/all, and `dashboard/js/main.js` draws it."],
  ["Recount", "`gexpro/passcheck.py` lets other code (`tools/verify_tradier.py`) work out the same levels again from Tradier's raw answer. They must agree."],
];
let stop = null, seen = {};
const coded = t => esc(t).replace(/&#96;([^&]+)&#96;|`([^`]+)`/g, (_, a, b) => `<code>${a || b}</code>`);
function stopsOf(w){
  const r = w.result, m = r.mapped || r.summary, p = ((S.pass || {}).markets || {})[w.market], took = (S.run.calculations[w.key] || []).slice(-1)[0];
  const v5 = (m.forward || {}).v5 || {}, all = Object.values(v5).reduce((a, b) => a + b, 0), moves = ((r.session || {}).changes || []).length;
  const late = !w.health.holds_latest && w.health.status !== "ok";
  return [
    [clock(m.asof, true), `${w.provider === "TRADIER" ? "Tradier" : w.provider}${took ? `, read in ${took.chain.toFixed(1)} s` : ""}`, late ? "warn" : ""],
    [all ? num(all) : count(r.by_strike.length, "strike"), all ? `${num(v5.pass)} with a fair quote` : "an estimate, no quotes", ""],
    [`${num(r.by_strike.length)} strikes`, `net ${m.net < 0 ? "−" : "+"}$${num(Math.abs(m.net) / 1e9, 2)}B per 1%`, ""],
    [num(m.zero_gamma && m.zero_gamma.price), `zero gamma; ${count(moves, "move")} today`, ""],
    [m.mapping ? "× " + m.mapping.factor.toFixed(5) : "no ratio", m.mapping ? `${m.mapping.source} to ${m.mapping.market}` : "levels stay in index prices", m.mapping ? "" : "warn"],
    [clock(r.computed_at, true), `${span((new Date(r.computed_at) - new Date(m.asof)) / 1000)} after the quotes`, ""],
    [!p ? "not run yet" : p.verdict === "match" ? "Match" : "Differs", p ? `${p.summary.replace(" within tolerance", "")}, ${when(p.ran)}` : "every 5 minutes in the session", !p ? "warn" : p.verdict === "match" ? "" : "bad"],
  ];
}
function drawNow(){
  const ws = S.all.workers.filter(w => w.result), r = S.run, up = r.up_s, t = troubles();
  const dated = todo().filter(x => x.on && Date.parse(x.on) > Date.now()).sort((a, b) => Date.parse(a.on) - Date.parse(b.on)).slice(0, 6).map(x => [`${esc(x.what)}${x.how ? `<small>${coded(x.how)}</small>` : ""}`, when(x.on)]);
  const next = [["Next calculation", ws.length ? when(Date.now() + Math.min(...ws.map(w => w.health.next_run_in_s)) * 1000) : "unavailable"],
    ["Next paste for TradingView", ws.length && ws[0].health.next_publish_et ? when(nyTime(ws[0].health.next_publish_et)) : "unavailable"],
    ["Next cash open", ((S.all.calendar.sessions.find(s => new Date(s.open) > Date.now()) || {}).open && when(S.all.calendar.sessions.find(s => new Date(s.open) > Date.now()).open)) || "unavailable"]];
  if(document.activeElement && document.activeElement.dataset.done) document.activeElement.blur();
  $("tab").innerHTML = `<section><h2>One number's way to your screen</h2>
    <div class="line"><span></span>${STOPS.map(([n], i) => `<button type="button" class="stop" data-stop="${i}" aria-pressed="${stop === i}">${n}</button>`).join("")}
    ${ws.map(w => `<b class="mk">${w.market}</b>${stopsOf(w).map(([b, s, c], i) => `<div class="at ${c}${i === 6 ? " end" : ""}"><b title="${esc(b)}">${esc(b)}</b><span>${esc(s)}</span></div>`).join("")}`).join("")}</div>
    <p class="d-stop">${stop == null ? "Click a stop to see which file does it." : coded(STOPS[stop][1])}</p></section>
    <div class="d-two"><div>${covered()}<section><h2>Needs a look</h2><div class="rows need">${t.length ? t.map(x => `<div><i class="dot ${x.s}"></i><span>${esc(x.what)}<small>${esc(x.why)}</small></span><span class="r">${x.at ? when(x.at) : ""}</span></div>`).join("")
      : `<div><i class="dot"></i><span>Nothing</span><span></span></div>`}</div>${t.length ? `<p class="d-ask">${asker("troubles", askTroubles)}</p>` : ""}</section>
    <section><h2>Only you can do these</h2>${forYou()}</section></div>
    <div><section><h2>Since you were last here, ${when(stay.since)}</h2>${sinceThen()}</section>
    ${nextWork()}<section><h2>Next</h2><div class="rows two need">${[...next, ...dated].map(([a, b]) => `<div><span>${a}</span><span class="r">${b}</span></div>`).join("")}</div><p class="d-note" style="margin-top:var(--sp-3)!important">Times are New York time.</p></section></div></div>
    <div class="d-two"><section><h2>This run</h2><div class="rows two">${[["Version", `${esc(S.about.version)} <small>${esc(S.about.commit)}</small>`], ["Running for", span(up)], ["Memory", r.memory_mb == null ? "unavailable" : num(r.memory_mb) + " MB"],
      ["Processor, on average", `${num(100 * r.cpu_s / up, 1)}% of one core`], ["Free on this drive", `${size(r.disk.free)} of ${size(r.disk.total)}`], ["Python", esc(r.python)]].map(([a, b]) => `<div><span>${a}</span><span class="r">${b}</span></div>`).join("")}</div></section>
    <section><h2>Being built now</h2>${building()}</section></div>
    <section><h2>Was every half-hour saved?</h2><p class="d-note">The last five trading days, 6 PM to 5 PM. Solid: calculated on this PC. Blue: by the cloud while this PC was off. Empty: nobody did.</p><div class="saves">${saves()}</div></section>`;
  ride(ws);
}
// is the next session covered, with this PC and without it? From the rows of Data health; the half-hours at the end of this page say it only afterwards
const COVER = [["Tradier options chain (this PC only)", "This PC reads the options", "every 5 minutes in the session, as long as it is on"],
  ["Tradier cloud capture (private GitHub repo)", "The cloud does it when this PC is off", "every 15 minutes in the session, and before the open in any case"],
  ["Tradier record (this PC)", "The 9:30 plan is frozen either way", "from this PC's last levels before the open, else from the cloud's options"],
  ["Tradier archive (private GitHub repo)", "Everything read gets a second copy", "in the private repository, each night"],
  ["Math check (independent recounts)", "Other code finds the same numbers", "worked out again from the raw data after each close"]];
function covered(){
  const s = S.all.calendar.sessions.find(s => Date.parse(s.close) > Date.now()), of = n => ((S.sources || {}).sources || []).find(r => r.name === n);
  if(!s) return "";
  const rows = COVER.map(([n, what, how]) => { const r = of(n), ok = r && ["ok", "waiting"].includes(r.status); return {ok, what, how: ok ? how : r ? r.error || r.note || "no news for longer than usual" : WHY.sources || "Data health has not said yet", at: r && r.last_ok}; });
  if(S.run.disk.free < 1e10) rows.push({what: "This drive is nearly full", how: `${size(S.run.disk.free)} left`});
  const bad = rows.filter(r => !r.ok).length, d = day(s.open) === day(Date.now()) ? "Today" : new Date(s.open).toLocaleDateString("en-US", {timeZone: NYT, weekday: "long"});
  return `<section id="cover"><h2>${d}${bad ? ` is not fully covered: ${count(bad, "thing")} to look at` : " is covered, even with this PC off"}</h2><div class="rows need">${rows.map(r => `<div><i class="dot${r.ok ? "" : " warn"}"></i><span>${r.what}<small>${esc(r.how)}</small></span><span class="r">${r.at ? when(r.at) : ""}</span></div>`).join("")}</div>
    <p class="d-note" style="margin-top:var(--sp-3)!important">Only while this PC is on: the live option trades second by second, the live price and the alerts.</p></section>`;
}
const todo = () => (S.notes || {}).todo || [];          // notes/todo.json: what waits for the owner, or for a day (`on`)
const come = x => !!x.how && Date.parse(x.on) <= Date.now();      // its day is here and there is something to do: it stays in sight until it is ticked
function forYou(){                                  // one that is ticked stays until the day is over, in case it was a slip; a question (`ask`) until Claude has taken it off the list
  if(!S.notes) return missing("notes");
  const m = x => S.notes.marks[x.id] || {}, list = todo().filter(x => !x.of && (!x.on || come(x)) && (x.ask || !m(x).mark || day(m(x).at) === day(Date.now()))), said = decided();
  const row = x => { const t = `<span>${esc(x.what)}<small>${coded(x.how || "")}</small></span>`; return x.ask ? askRow(x) : `<label><input type="checkbox" data-done="${esc(x.id)}"${m(x).mark ? " checked" : ""}>${t}<span class="r">${esc(x.takes || (x.on ? `since ${when(x.on)}` : ""))}</span></label>`; };
  const plans = strategies().filter(unsaid).map(l => `<div><span><a href="#strategies=${l.id}">Strategy: ${esc(l.name)}</a><small>Ready to review, with ${count(unsaid(l), "question")} for you.</small></span></div>`);
  return `<div class="rows todo">${[...plans, ...list.map(row)].join("") || "<div><span>Nothing waits for you.</span></div>"}</div><p class="saved" id="saved" aria-live="polite"></p>${said.length ? `<p class="d-ask">${asker("decided", askDecided, `Tell Claude ${said.length > 1 ? `these ${said.length} answers` : "this answer"}`)}</p>` : ""}`;
}
const askRow = x => `<div><span>${esc(x.what)}<small>${coded(x.how || "")}</small></span><span class="vote">${[["yes", "Yes"], ["no", "No"]].map(([k, t]) => `<button type="button" data-answer="${k}" data-of="${esc(x.id)}" aria-pressed="${markOf(x.id) === k}">${t}</button>`).join("")}</span></div>`;      // a question, and its two answers
const decided = () => todo().filter(x => x.ask && (S.notes.marks[x.id] || {}).mark);
function nextWork(){                                // one prompt for a whole session: Claude reads the project once, not once for each button
  if(!S.notes) return "";
  const w = forClaude();
  return `<section id="next"><h2>For your next Claude session</h2><p class="d-note">${w.length ? `${Up(w.map(([what]) => what).join(", "))}.` : "Nothing waits. What you mark “Build it” under Decide comes in here."}</p>${w.length ? `<p class="d-ask">${asker("next", askNext, "Copy all of it as one prompt")}</p>` : ""}</section>`;
}
const Up = s => s[0].toUpperCase() + s.slice(1);
function building(){                                // what other sessions work on: on this PC, not in this version yet
  const w = S.works;
  if(!w) return missing("works");
  const rows = w.works.map(b => { const what = [b.commits && count(b.commits, "commit"), b.files && `${count(b.files, "file")} not committed`].filter(Boolean).join(", ");
    return `<div><span>${esc(b.subject || (b.here ? "Files changed in the folder this app runs from" : "Just started"))}<small><code>${esc(b.branch)}</code> ${what}</small></span><span class="r quiet">${when(b.at * 1000)}</span></div>`; });
  return `<div class="rows two need">${rows.join("") || "<div><span>Nothing: this version has everything on this PC.</span></div>"}</div>${w.older ? `<p class="d-note" style="margin-top:var(--sp-3)!important">And ${count(w.older, "branch", "branches")} nobody touched for three days.</p>` : ""}`;
}
let allNews = false;
function sinceThen(){                               // what reached this PC, and problems that were not there before
  const c = (S.since || {changes: null}).changes, bad = (S.log || {rows: []}).rows.filter(r => r.is === "look" && Date.parse(r.first) > stay.since);
  if(!c) return missing("since");
  const list = [...bad.map(r => [`New problem: ${r.msg.split("\n")[0].slice(0, 130)}`, r.first]), ...c.map(x => [x.subject, x.at])], n = allNews ? list.length : 7;
  return `<div class="rows two">${list.slice(0, n).map(([what, at]) => `<div><span>${esc(what)}</span><span class="r quiet">${when(at)}</span></div>`).join("") || "<div><span>Nothing changed.</span></div>"}</div>`
    + `<p class="d-ask">${list.length > n ? `<button type="button" data-news>Show ${count(list.length - n, "more change")}</button> ` : ""}<a href="#was">See the pages before and after</a></p>`;
}
function saves(){                                   // the levels ledger: one row a market and day, one mark a half-hour
  const at = s => { const [h, m] = clock(s.slot).match(/\d+/g).map(Number), h24 = h % 12 + (/PM/.test(clock(s.slot)) ? 12 : 0); return ((h24 + 6) % 24) * 2 + m / 30; };
  return [["NQ", S.nq, "nq"], ["ES", S.es, "es"]].map(([m, l, n]) => !l ? `<div class="saved-of"><b class="mk">${m}</b>${missing(n)}</div>` : `<div class="saved-of"><b class="mk">${m}</b><div>${l.days.map(d => `<div class="slots"><span>${new Date(d.day + "T12:00Z").toLocaleDateString("en-US", {weekday: "short", month: "short", day: "numeric", timeZone: "UTC"})}</span><div>${
    d.rows.map(s => `<i class="${s.calc ? s.calc.cloud ? "cloud" : "pc" : "none"}" style="left:${(100 * at(s) / 46).toFixed(2)}%" data-t="${esc(`${m}, ${clock(s.slot)}: ${s.calc ? s.calc.cloud ? "the cloud" : "this PC" : "nothing saved" + (s.why ? ", " + s.why : "")}`)}"></i>`).join("")}</div></div>`).join("")}
    <div class="slots scale"><span></span><div>${[[0, "6 PM"], [12, "midnight"], [24, "6 AM"], [31, "9:30 AM"], [44, "4 PM"]].map(([k, t]) => `<span style="left:${100 * k / 46}%">${t}</span>`).join("")}</div></div></div></div>`).join("");
}
const nyTime = s => { const t = new Date(s.replace(" ", "T") + ":00Z"); return new Date(+t + (t - new Date(t.toLocaleString("en-US", {timeZone: NYT}) + " UTC"))); };
function ride(ws){                                  // a new calculation runs along its line once
  document.querySelectorAll(".line .mk").forEach((mk, i) => {
    const w = ws[i], at = w.result.computed_at, was = seen[w.key];
    seen[w.key] = at;
    if(!was || was === at) return;
    const bead = Object.assign(document.createElement("i"), {className: "bead"}), box = mk.nextElementSibling;
    box.append(bead);
    const far = mk.parentElement.lastElementChild.offsetLeft - box.offsetLeft;
    bead.animate([{transform: "none", opacity: 1}, {transform: `translateX(${far}px)`, opacity: 1, offset: .95}, {transform: `translateX(${far}px)`, opacity: 0}],
      {duration: matchMedia("(prefers-reduced-motion:reduce)").matches ? 0 : 1700, easing: "cubic-bezier(.2,0,0,1)"}).onfinish = () => bead.remove();
  });
}

// ---------- Speed
const LOG_X = v => Math.min(100, Math.max(0, Math.log10(Math.max(v, 1)) / 4 * 100));        // 1 ms to 10 s
function drawSpeed(){
  const r = S.run, st = r.start, end = Math.max(1, ...st.map(s => s.from_ms + s.took_ms)), first = st.length ? st[0].from_ms : 0;
  const slow = st.filter(s => s.took_ms >= 20), rest = st.length - slow.length, x = v => (100 * v / end).toFixed(2);
  const known = r.threads.reduce((a, t) => a + t.cpu_s, 0), cpu = [...r.threads, {name: "answers and other finished work", cpu_s: Math.max(0, r.cpu_s - known)}].filter(t => t.cpu_s >= .05).sort((a, b) => b.cpu_s - a.cpu_s).slice(0, 14);
  const most = Math.max(...cpu.map(t => t.cpu_s), .1);
  $("tab").innerHTML = `<section><h2>How long each answer takes</h2><p class="d-note">Every mark is one answer since the app started, the thick one is the typical answer. The page asks for these addresses while you use it. Click one for what it says.</p>
    <div class="rows ans"><div class="names"><span>Address</span><div class="strip scale">${[1, 10, 100, 1000, 10000].map(v => `<span style="left:${LOG_X(v)}%">${ms(v).replace(".0", "")}</span>`).join("")}</div><span class="r">typical</span><span class="r">slowest</span><span class="r">size</span><span class="r">times</span></div>
    ${r.answers.map(a => `<div><a href="#answers=${esc(encodeURIComponent(inFull(a.path)))}"><code>${esc(a.path)}</code></a><div class="strip">${a.times.map(t => `<i style="left:${LOG_X(t).toFixed(2)}%"></i>`).join("")}<u style="left:${LOG_X(a.typical).toFixed(2)}%"></u></div><span class="r">${ms(a.typical)}</span><span class="r">${ms(a.worst)}</span><span class="r">${num(a.kb)} KB</span><span class="r">${num(a.n)}</span></div>`).join("") || "<div><span>No page has asked for anything yet.</span></div>"}</div>${r.answers.length ? `<p class="d-ask">${asker("slow", askSlow)}</p>` : ""}</section>
    <div class="d-two"><section><h2>This start</h2><p class="d-note">${st.length ? `Loading the program took ${ms(first)}. The window can open before the parts below are ready; each address waits only for its own part.` : "This copy's start was not timed."}</p>
    <div class="rows start">${slow.map(s => `<div><span>${esc(s.name)}</span><div class="bar"><i style="left:${x(s.from_ms)}%;width:${x(s.took_ms)}%"></i></div><span class="r">${ms(s.took_ms)}</span></div>`).join("")}
    ${rest ? `<div class="quiet"><span>${count(rest, "more part")}</span><span></span><span class="r">under 20 ms</span></div>` : ""}</div></section>
    <section><h2>Processor time since the start</h2><p class="d-note">${num(100 * r.cpu_s / Math.max(1, r.up_s), 1)}% of one of ${r.cores} cores on average. The level bands and the edge tests run in a second process and are not in here.</p>
    <div class="rows cpu">${cpu.map(t => `<div><span>${esc(t.name)}</span><div class="bar"><i style="left:0;width:${(100 * t.cpu_s / most).toFixed(1)}%"></i></div><span class="r">${span2(t.cpu_s)}</span></div>`).join("")}</div></section></div>
    <section><h2>Calculations</h2><p class="d-note">Typical seconds of each part since the start: reading the options, the gamma and the levels, saving.</p>
    <div class="rows calc"><div class="names"><span></span><span class="r">done</span><span class="r">reading</span><span class="r">levels</span><span class="r">saving</span></div>
    ${Object.entries(r.calculations).map(([k, c]) => { const of = p => { const v = median(c.map(x => x[p]).filter(x => x != null)); return v == null ? "none yet" : v.toFixed(v < 1 ? 2 : 1) + " s"; };
      return `<div><span>${esc(k)}</span><span class="r">${num(c.length)}</span><span class="r">${of("chain")}</span><span class="r">${of("levels")}</span><span class="r">${of("saved")}</span></div>`; }).join("")}</div></section>`;
}
const span2 = s => s < 90 ? s.toFixed(1) + " s" : span(s);

// ---------- Errors
let fineToo = false, shownError = "";
const lastDays = () => [...Array(S.log.days)].map((_, i) => day(Date.now() - (S.log.days - 1 - i) * 864e5));
const byDay = r => `<div class="by-day">${lastDays().map(d => { const n = r.days[d] || 0; return `<i style="height:${n ? Math.min(20, 4 + 5 * Math.log10(n)) : 1}px"${n ? ` data-t="${new Date(d + "T12:00Z").toLocaleDateString("en-US", {weekday: "long", month: "short", day: "numeric", timeZone: "UTC"})}: ${num(n)}×"` : ""}></i>`; }).join("")}</div>`;
function drawErrors(){
  const rows = S.log.rows.filter(r => fineToo || r.is !== "fine"), fine = S.log.rows.filter(r => r.is === "fine"), open_ = new Set([shownError, ...[...document.querySelectorAll(".err details[open]")].map(d => d.dataset.k)]);
  shownError = "";
  $("tab").innerHTML = `<section><h2>What went wrong in the last ${S.log.days} days</h2><p class="d-note">The same message is one row, with how often it came. Amber: INTRAQ tries again by itself, and Data health says if it still fails. Red: somebody has to look. The bars are the last ${S.log.days} days. From <code>${esc(S.log.file)}</code>.</p>
    <div class="rows err">${rows.map((r, i) => `<details data-k="${esc(r.log + r.first)}"${open_.has(r.log + r.first) ? " open" : ""}><summary><i class="dot ${r.is === "look" ? "bad" : r.is === "watched" ? "warn" : "off"}"></i><span class="r">${num(r.n)}×</span>
      <div>${esc(r.msg.split("\n")[0].slice(0, 220))}<p>${esc(r.means || "No explanation written for this one yet.")} <code>${esc(r.log)}</code></p></div>${byDay(r)}<span class="r quiet">first ${when(r.first)}</span><span class="r">${when(r.last)}</span></summary><pre>${esc(r.trace || r.msg)}</pre>${r.is === "fine" ? "" : `<p class="d-ask">${asker("error" + i, askError(r))}</p>`}</details>`).join("") || "<div>Nothing went wrong.</div>"}</div>
    <p style="margin-top:var(--sp-4)!important"><button type="button" id="fine">${fineToo ? "Hide" : "Show"} the ${count(fine.length, "harmless message")}</button></p></section>`;
  $("fine").onclick = () => { fineToo = !fineToo; drawErrors(); };
}

// ---------- Checks
const STUDY = {level_reaction: "Do levels turn price more than random strikes?", splits: "Does it depend on the day (regime, distance, week)?", rules: "The rule tester",
  regime_range: "Are positive gamma days calmer?", regime_half_hour: "Is the half hour calmer in positive gamma?", first_expiry_levels: "Do the first expiry's levels hold?",
  level_overshoot: "Does price run less far past a level?", heavy_lines: "Does price turn more often at a heavy line?"};
function drawChecks(){
  const m = S.math || {checks: []}, bad = m.checks.filter(c => c.exit !== 0), n = (S.studies || {}).markets || {}, p5 = (S.pass || {}).markets || {};
  $("tab").innerHTML = `<div class="d-two"><section><h2>${!m.checks.length ? "No recount yet" : bad.length ? count(bad.length, "recount differs", "recounts differ") : `All ${m.checks.length} recounts match`}</h2>
    <p class="d-note">Other code works every number out again from the raw data after each cash close.${m.finished ? ` Last run ${when(m.finished)}, ${span(m.seconds)} of work.` : ""}</p>${S.math ? "" : missing("math")}
    <div class="rows chk">${m.checks.map(c => `<div><i class="dot${c.exit === 0 ? "" : " bad"}"></i><span>${esc(c.name)}</span><small>${esc(c.summary)}</small><span class="r">${esc(c.verdict)}</span></div>`).join("")}</div></section>
    <section><h2>The newest levels, recounted</h2><p class="d-note">Every 5 minutes in the session, from Tradier's raw answer.</p>
    ${S.pass ? "" : missing("pass")}<div class="rows chk">${Object.entries(p5).map(([k, p]) => `<div><i class="dot${p.verdict === "match" ? "" : " bad"}"></i><span>${k}, levels of ${when(p.pass)}</span><small>${esc((p.checks || []).slice(0, 3).map(c => c.replace(/^OK\s+/, "")).join("; "))}</small><span class="r">${esc(p.summary)}</span></div>`).join("")}</div>
    <h2 style="margin-top:var(--sp-8)">Play a saved day</h2>${playDay()}
    <h2 style="margin-top:var(--sp-8)">Edge tests still counting</h2><p class="d-note">Sessions collected of the sessions each test needs before it may answer. The rules were fixed before the first result.</p>${S.studies ? "" : missing("studies")}
    <div class="rows reg">${Object.entries(n).flatMap(([k, v]) => v.needs.map(x => `<div><span>${esc(STUDY[x.study] || x.study)} <small>${k}</small></span><div class="bar"><i style="left:0;width:${Math.min(100, 100 * x.have / (x.need || 1))}%"></i></div><span class="r">${x.have} of ${x.need ?? "?"}${x.reached ? "" : x.est_date ? `<br><small>${new Date(x.est_date + "T12:00Z").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"})} earliest</small>` : ""}</span></div>`)).join("")}</div></section></div>`;
}

// a saved day in the app itself: a second copy with its own clock, so a change can be seen moving while the market is shut
let playPick = {};
function playDay(){
  const r = S.replay;
  if(!r) return missing("replay");
  const say = s => `<p class="d-note">The whole app on that day's real answers, about sixty times as fast, in a tab of its own. To see a change move while the market is shut.</p>${s}`;
  if(r.on) return say(`<div class="ctl"><b>${dayName(r.day)}</b>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">Open it</a>` : `<span class="saved">Getting it ready, about fifteen seconds</span>`}<button type="button" data-play="stop">Stop it</button></div>`);
  if(document.querySelector(".replay-strip")) return say("<p>This one is a replay already.</p>");
  if(!r.days.length) return say("<p>No past session's Tradier answers are on this PC.</p>");
  const opt = (v, t, now) => `<option value="${v}"${v === now ? " selected" : ""}>${t}</option>`;
  return say(`<div class="ctl"><select id="playOn" aria-label="Day">${r.days.map(d => opt(d, dayName(d), playPick.day)).join("")}</select><select id="playFrom" aria-label="From">${r.starts.map(s => opt(s, `from ${hour(s)}`, playPick.start)).join("")}</select>
    <button type="button" data-play="go"${r.not_now ? " disabled" : ""}>Play it</button></div><p class="saved" id="playSay" aria-live="polite">${esc(r.not_now || (r.why ? `It stopped: ${r.why}` : ""))}</p>`);
}
document.addEventListener("change", e => { if(/^play(On|From)$/.test(e.target.id)) playPick = {day: $("playOn").value, start: $("playFrom").value}; });
const dayName = d => new Date(d + "T12:00Z").toLocaleDateString("en-US", {weekday: "long", month: "long", day: "numeric", timeZone: "UTC"});
const hour = s => { const [h, m] = s.split(":"); return `${h % 12 || 12}:${m} ${h < 12 ? "AM" : "PM"}`; };
async function play(go){
  try{
    if(go) playPick = {day: $("playOn").value, start: $("playFrom").value};
    S.replay = await act("/api/dev/replay", go ? playPick : {});
    drawChecks();
    while(tab === "checks" && S.replay.on && !S.replay.url){ await new Promise(ok => setTimeout(ok, 1500)); S.replay = await get(READ.replay); if(tab === "checks") drawChecks(); }
  }catch(e){ if($("playSay")) $("playSay").textContent = e.message; }
}

// ---------- Data
const waiting = () => `<p>Counting the folders. This takes about ten seconds.</p>`;
function drawData(){
  const f = S.files;
  if(!f.data){ $("tab").innerHTML = waiting(); setTimeout(() => tab === "data" && open("data", true), 2500); return; }
  const rows = [...f.data].sort((a, b) => b.bytes - a.bytes), all = rows.reduce((a, r) => a + r.bytes, 0), most = rows[0].bytes, d = S.run.disk;
  $("tab").innerHTML = `<section><h2>${size(all)} on this PC, ${size(d.free)} still free</h2><p class="d-note">What each folder in <code>${esc(S.log ? S.log.file.replace(/.logs.gexpro\.log$/, "") : "%LOCALAPPDATA%\\gexsys")}</code> holds and where a second copy is. Counted ${when(f.counted)}.</p>
    <div class="rows fold"><div class="names"><span>Folder</span><span>Holds</span><span>Second copy</span><span class="r">size</span><span class="r">files</span></div>
    ${rows.map(r => { const [what, copy] = f.holds[r.name] || ["", ""]; return `<div><code>${esc(r.name)}</code><span>${esc(what)}<div class="bar" style="height:4px;margin-top:4px;max-width:340px"><i style="left:0;width:${(100 * r.bytes / most).toFixed(1)}%"></i></div></span><small class="${copy.startsWith("only here") ? "only" : ""}">${esc(copy)}</small><span class="r">${size(r.bytes)}</span><span class="r">${num(r.files)}</span></div>`; }).join("")}</div></section>`;
}

// ---------- Code
let file = "";                                      // the one picked: what it does, its tests, what changed in it
const change = (c, dated) => { const at = S.files.repo && `${S.files.repo}/commit/${c.commit}`; return `<div><span>${esc(c.subject.length > 160 ? c.subject.slice(0, 150) + "…" : c.subject)}${dated === true ? ` <small>${when(c.at)}</small>` : ""}</span>${at ? `<a class="r quiet" href="${esc(at)}" target="_blank" rel="noopener"><code>${esc(c.commit)}</code></a>` : `<code class="r quiet">${esc(c.commit)}</code>`}</div>`; };
const toRead = c => `about ${num(Math.max(100, Math.round(c.bytes / 400) * 100))} tokens`;      // four letters a token
// the tests of a file, or all of them, run by a click: gexpro/dev.py starts them, this says how they went
function ranSays(names){
  const t = S.tests || {}, mine = t.names && t.names.join(" ") === names;
  if(!mine) return "";
  if(t.on) return `<p>Running for ${span(Date.now() / 1000 - t.at)}.</p>`;
  const sum = (/^.*tests in .*$/m.exec(t.said) || [""])[0], bad = (/^FAILED: (.*)$/m.exec(t.said) || ["", ""])[1];
  return t.ok ? `<p><i class="dot"></i> All passed at ${clock((t.at + t.took) * 1000)}. ${esc(sum)}</p>`
    : `<p><i class="dot bad"></i> ${bad ? `Failed: ${esc(bad)}` : "They did not get to the end"}, at ${clock((t.at + t.took) * 1000)}. ${asker("tests", () => `These tests fail on the code in the main folder: python tools/run_tests.py ${names}\n\n${t.said.slice(-5000)}`)}</p><pre>${esc(t.said)}</pre>`;
}
async function runTests(names){
  const say = () => { for(const id of ["ran", "ranAll"]) if($(id)) $(id).innerHTML = ranSays(id === "ran" ? ($(id).parentNode.querySelector("[data-run]") || {dataset: {}}).dataset.run : ""); };
  try{ S.tests = await act("/api/dev/tests", {names}); }catch(e){ const at = $(names ? "ran" : "ranAll"); if(at) at.innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
  while(S.tests.on && tab === "code"){ say(); await new Promise(r => setTimeout(r, 1000)); await readOne("tests"); }
  say();
}
function drawFile(){
  const f = S.files, c = f.code.find(x => x.path === file), own = /^tests\/test_(\w+)\.py$/.exec(file), tests = own ? [own[1]] : c && c.tests || [];
  if(!c) return "";
  const does = f.map.filter(r => r.where.includes(file)).map(r => `<p>${coded(r.what)}</p>`).join(""), run = tests.length && tests.length < 13 ? `python tools/run_tests.py ${tests.join(" ")}` : `python tools/run_tests.py --for ${file}`;
  return `<section class="d-two"><div class="file"><h2><code>${esc(file)}</code></h2>${does || "<p>docs/MAP.md has no line for it.</p>"}
    <p>${num(c.lines)} lines, ${toRead(c)} for Claude to read. ${tests.length ? `${own ? "To run it" : `${count(tests.length, "test file")} ${tests.length === 1 ? "covers" : "cover"} it`}: <code>${esc(run)}</code>` : !c.tests ? "Its tests are being counted." : /\.(py|js)$/.test(file) ? "No test file covers it." : ""}</p>
    <p class="vote">${f.repo ? `<a href="${esc(`${f.repo}/blob/main/${file}`)}" target="_blank" rel="noopener">Read it on GitHub</a>` : ""}${tests.length ? `<button type="button" data-run="${esc(tests.join(" "))}">${tests.length === 1 ? "Run its test" : own ? "Run it" : `Run its ${num(tests.length)} tests`}</button>` : ""}<button type="button" data-file="">Close</button></p>
    <div id="ran">${ranSays(tests.join(" "))}</div></div>
    <div><h2>Changed ${count(c.changed || 0, "time")}</h2><div class="rows two">${c.last.map(i => change(f.commits[i], true)).join("")}</div></div></section>`;
}
let testsLater = 0;
function drawCode(){
  const f = S.files;
  if(!f.code){ $("tab").innerHTML = "<p>Counting the files. This takes a few seconds.</p>"; setTimeout(() => ["code", "answers"].includes(tab) && open(tab, true), 1500); return; }
  clearTimeout(testsLater);
  if(f.code.some(c => !c.tests)) testsLater = setTimeout(() => tab === "code" && open(tab, true), 3000);      // the files came first, their tests are being counted
  const by = {};
  for(const c of f.code){ const at = c.path.includes("/") ? c.path.split("/")[0] : "top folder"; (by[at] = by[at] || []).push(c); }
  const place = Object.entries(by).map(([k, v]) => ({k, v: v.sort((a, b) => b.lines - a.lines), lines: v.reduce((a, c) => a + c.lines, 0)})).filter(p => f.does[p.k]).sort((a, b) => b.lines - a.lines);
  const days = {}, bare = f.code.filter(c => /^(gexsys|gexpro|feeds|briefings|trackrecord|tools)\/.*\.py$/.test(c.path) && !/__init__|__main__|\/stress\//.test(c.path) && c.tests && !c.tests.length);
  for(const c of f.commits.slice(0, 60)) (days[day(c.at)] = days[day(c.at)] || []).push(c);
  const cost = c => (c.changed || 0) * c.bytes, all = f.code.reduce((a, c) => a + cost(c), 0), share = v => num(100 * v / all) + "%", dear = [...f.code].sort((a, b) => cost(b) - cost(a)).slice(0, 8);
  $("tab").innerHTML = `${drawFile()}<div class="d-two"><section><h2>${num(f.code.length)} files, ${num(f.code.reduce((a, c) => a + c.lines, 0))} lines</h2><p class="d-note">Each block is one file, as wide as it is long. Click one for what it does, its tests and its changes. To look for a word, press /.</p><p class="vote"><button type="button" data-run="">Run every test</button></p><div id="ranAll">${ranSays("")}</div>
    ${place.map(p => `<div class="place"><div><code>${esc(p.k)}/</code><small>${esc(f.does[p.k])}</small><span class="r">${count(p.v.length, "file")}, ${num(p.lines)} lines</span></div><div class="block">${p.v.filter(c => c.lines).slice(0, 160).map(c => `<i style="flex:${c.lines}" data-file="${esc(c.path)}"${c.path === file ? ' class="on"' : ""} data-t="${esc(c.path)}, ${num(c.lines)} lines"></i>`).join("")}</div></div>`).join("")}
    ${bare.length ? `<p class="d-ask">${count(bare.length, "Python file")} no test loads or names: ${bare.map(c => `<button type="button" class="plain" data-file="${esc(c.path)}"><code>${esc(c.path)}</code></button>`).join(" ")}</p>` : ""}
    ${all ? `<h2 style="margin-top:var(--sp-7)">What costs the most to work on</h2><p class="d-note">Long and changed often: Claude reads such a file again and again. If every change read its files whole, these ${dear.length} would be ${share(dear.reduce((a, c) => a + cost(c), 0))} of all reading.</p><div class="rows dear">${dear.map(c => `<div><button type="button" class="plain" data-file="${esc(c.path)}"><code>${esc(c.path)}</code></button><span class="r">changed ${num(c.changed)}×</span><span class="r">${toRead(c)}</span><span class="r">${share(cost(c))}</span></div>`).join("")}</div>` : ""}</section>
    <section><h2>Newest changes</h2>${Object.entries(days).map(([d, cs]) => `<p class="day">${new Date(d + "T12:00Z").toLocaleDateString("en-US", {weekday: "long", month: "long", day: "numeric", timeZone: "UTC"})}</p><div class="rows two">${cs.map(change).join("")}</div>`).join("")}</section></div>`;
}

document.addEventListener("click", e => {
  if(e.target.closest("[data-news]")){ allNews = true; drawNow(); }
  if(e.target.closest("[data-play]")) play(e.target.dataset.play === "go");
  if(e.target.closest("[data-run]")) runTests(e.target.dataset.run);
  const y = e.target.closest("[data-answer]");      // Yes or No to a question; the same one again takes it back
  if(y) mark(y.dataset.of, {mark: markOf(y.dataset.of) === y.dataset.answer ? "" : y.dataset.answer}).then(ok => ok && TABS[tab].draw());
  const f = e.target.closest("[data-file]");
  if(f){ file = f.dataset.file; drawCode(); if(file) scrollTo(0, 0); }
  const s = e.target.closest("[data-stop]");
  if(s){ stop = stop === +s.dataset.stop ? null : +s.dataset.stop; drawNow(); document.querySelector(`[data-stop="${s.dataset.stop}"]`).focus(); }
});
document.addEventListener("change", async e => {
  const b = e.target;
  if(b.dataset.done) await mark(b.dataset.done, {mark: b.checked ? "yes" : ""}) ? drawNow() : b.checked = !b.checked;       // not saved: the tick goes back, and the line under the list says why
});
document.addEventListener("mousemove", e => {
  const t = e.target.dataset && e.target.dataset.t, was = document.querySelector(".d-tip");
  if(!t){ if(was) was.remove(); return; }
  const box = was || document.body.appendChild(Object.assign(document.createElement("div"), {className: "d-tip"}));
  box.textContent = t;
  box.style.left = Math.min(e.clientX + 14, innerWidth - box.offsetWidth - 8) + "px";
  box.style.top = e.clientY + 16 + "px";
});
const themed = () => $("theme").textContent = document.documentElement.dataset.theme === "light" ? "Dark" : "Light";
$("theme").onclick = () => {
  const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = next;
  try{ localStorage.setItem("gex.theme", next); }catch(e){}
  themed();
};
themed();
// the keys: g and a letter opens a tab, [ and ] the one beside it, r asks again, ? shows them all
const keyed = on => $("tabs").classList.toggle("keyed", on);
const KEYS = () => [["g", `then ${Object.values(TABS).map(t => `<kbd>${t.key}</kbd> ${t.name}`).join(", ")}`], ["[ ]", "the tab before, the tab after"], ["/", "find anything"], ["r", "ask again, now"], ["1 2 3", "Build it, Not now, No, while Decide shows an idea"], ["B", "turn between the two versions, in Before and after"], ["Esc", "close, or empty the search"]];
let going = 0;
document.addEventListener("keydown", e => {
  if(e.ctrlKey || e.altKey || e.metaKey || /^(TEXTAREA|INPUT|SELECT)$/.test(e.target.tagName) || $("keys").open) return;
  const k = e.key.toLowerCase(), names = Object.keys(TABS), to = going && Date.now() - going < 3000 ? names.find(n => TABS[n].key === k) : null, go = n => { e.preventDefault(); e.stopImmediatePropagation(); endSearch(); location.hash = n; };
  going = 0; keyed(false);
  if(to) go(to);
  else if(k === "g"){ going = Date.now(); keyed(true); setTimeout(() => { if(going && Date.now() - going >= 3000) keyed(false); }, 3050); }
  else if(k === "[" || k === "]") go(names[(names.indexOf(tab) + (k === "]" ? 1 : names.length - 1)) % names.length]);
  else if(k === "r" && $("hits").hidden){ if(tab === "answers" && ANS.at) askAt(ANS.at, true); else{ TABS[tab].reads.forEach(n => delete CAME[n]); open(tab, true); } }
  else if(k === "?"){ $("keys").querySelector("div").innerHTML = KEYS().map(([a, b]) => `<b>${esc(a)}</b><span>${b}</span>`).join(""); $("keys").showModal(); }
});
$("help").onclick = () => document.dispatchEvent(new KeyboardEvent("keydown", {key: "?"}));
$("keys").onclick = e => { if(e.target === $("keys") || e.target.tagName === "BUTTON") $("keys").close(); };
const beat = () => { fetch("/api/heartbeat", {cache: "no-store"}).catch(() => {}); if(!document.hidden) seenNow(); };      // this page too keeps the app from closing itself:
beat(); setInterval(beat, 15000);                   // from its first moment, or one about to close closes under it
document.addEventListener("DOMContentLoaded", async () => {
  open(location.hash.slice(1) || "now");
  await read(["notes", "log", "all", "about", "sources", "pass"].filter(n => !S[n]));      // the counts on the tabs and the sentence above them
  tabsBar(); sentence();
});
