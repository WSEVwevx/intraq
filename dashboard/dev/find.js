// Find: one box over every tab (press /). Words: a page, an idea or a look, which file does it, what changed, what the log says.
// A number as it stands on a page: where in the app's answers it is, which pages show those and which file makes them.
"use strict";
const seek = $("seek"), hits = $("hits");
const stem = w => w.length > 4 ? w.replace(/s$/, "") : w;
// the words of a sentence that name nothing: left out as soon as another is there
const SMALL = new Set("a an the and or of to in on at is it its this that these those for with from by be are was as so not no do does did make makes made fix change add show shows new more less better when where what which why how please can could should want need my me i you all every page pages there still just also only".split(" "));
let searches = 0, answers = null, showAll = "";     // how often it was asked, the answers a number was looked for in, the list shown whole

const named = (v, words) => words.some(w => [v.id, nameOf(v).toLowerCase()].some(n => stem(n) === w));       // a sentence that names the page
const viewsOf = () => S.files.map.flatMap(r => [...r.what.matchAll(/`([a-z]+)View`/g)].map(m => ({id: m[1], row: r})));       // the pages, by docs/MAP.md
const nameOf = v => { const names = v.row.what.split("; ")[0]; return names.includes(", ") && names.split(", ").find(n => n.toLowerCase() === v.id) || names; };
const lit = (t, words) => words.reduce((h, w) => h.replace(new RegExp(`(${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})(?![^<]*>)`, "gi"), "<mark>$1</mark>"), coded(t));
function cut(t, words){                             // the part of a long text that has the words
  const at = Math.max(0, Math.min(...words.map(w => { const k = t.toLowerCase().indexOf(w); return k < 0 ? 1e9 : k; })) - 90);
  return t.length < 320 ? t : (at ? "…" : "") + t.slice(at, at + 320) + "…";
}
function byWords(words){                            // [heading, [[where it leads, first, second], …]]
  const has = (...t) => { const all = t.join(" ").toLowerCase(); return words.filter(w => all.includes(w)).length; }, all = (...t) => has(...t) === words.length;
  const f = S.files.map ? S.files : {map: [], code: [], built: [], commits: []}, n = S.notes, rows = f.map.map(r => ({r, n: has(r.where, r.what), at: has(r.where)}));
  const most = Math.max(0, ...rows.map(x => x.n)), best = rows.filter(x => most && x.n === most).sort((a, b) => b.at - a.at).map(x => x.r);     // the lines with the most of the words
  const fileOf = r => (f.code.find(c => r.where.includes("`" + c.path + "`")) || {}).path;
  return [
    ["Pages", viewsOf().filter(v => named(v, words) || all(nameOf(v), v.id)).map(v => [`point=${v.id}`, nameOf(v), "open it here and click a card"])],
    ["Ideas", n.ideas.filter(i => all(i.title, i.see, i.where, i.change || "")).map(i => [`ideas=${i.id}`, i.title, i.see])],
    ["Strategies", strategies().filter(l => all(l.name, l.for)).map(l => [`strategies=${l.id}`, l.name, l.for])],
    ["New looks", looksOnly().filter(l => all(l.name, l.for || "")).map(l => [`looks=${l.id}`, l.name, l.for || "You made this one."])],
    ["Answers", (S.run ? addresses() : []).filter(a => all(a.path, madeBy(a.path), shownOn(a.path))).map(a => [`answers=${encodeURIComponent(inFull(a.path))}`, "`" + a.path + "`", [madeBy(a.path) && `made by ${madeBy(a.path)}`, shownOn(a.path) && `shown on ${shownOn(a.path)}`].filter(Boolean).join(", ")])],
    ["Before and after", [...n.pairs.filter(p => all(p.title, p.what)).map(p => [`was=${p.id}`, p.day, p.title]), ...(S.versions ? wasAll() : []).filter(v => all(v.title, wasParts(v))).map(v => [`was=${v.commit}`, when(v.at * 1000), v.title])]],
    [most < words.length ? "Which file does it: no line of the project map has all of these words, the closest" : "Which file does it", [
      ...best.map(r => [fileOf(r) && `code=${fileOf(r)}`, r.where, r.what]),
      ...f.code.filter(c => all(c.path) && !best.some(r => r.where.includes(c.path))).map(c => [`code=${c.path}`, "`" + c.path + "`", count(c.lines, "line")])]],
    ["What changed", [...f.built.filter(b => all(b.text)).map(b => [null, `${b.day}, ${b.kind.toLowerCase()}`, b.text]),
      ...f.commits.filter(c => all(c.subject)).map(c => [f.repo && `${f.repo}/commit/${c.commit}`, when(c.at), c.subject])]],
    ["In the log", S.log.rows.filter(r => r.is !== "fine" && all(r.msg, r.means || "", r.log)).map(r => [`errors=${r.log + r.first}`, `${num(r.n)}×, last ${when(r.last)}`, r.msg.split("\n")[0]])],
  ].filter(([, l]) => l.length);
}

function askWords(text, words){                     // the words in the box as a request: the page they name, the files the project map has for them, their tests and last changes
  const f = S.files, page = viewsOf().filter(v => named(v, words)).map(v => v.row), has = r => words.filter(w => (r.where + " " + r.what).toLowerCase().includes(w)).length;
  const most = Math.max(0, ...f.map.map(has)), rows = [...new Set([...page, ...f.map.filter(r => most && has(r) === most)])].slice(0, 5);
  const code = f.code.filter(c => rows.some(r => r.where.includes("`" + c.path + "`"))), tests = [...new Set(code.flatMap(c => c.tests || []))], lately = [...new Set(code.flatMap(c => c.last))].sort((a, b) => a - b).slice(0, 5);
  return `${text[0].toUpperCase() + text.slice(1)}${/[.!?]$/.test(text) ? "" : "."}\n\n` + (rows.length ? `Where it probably is, by docs/MAP.md:\n${rows.map(r => `- ${r.where}: ${r.what.length > 260 ? r.what.slice(0, 260) + "…" : r.what}`).join("\n")}` : "docs/MAP.md has no line for these words: find the file first.")
    + (tests.length ? `\nIts tests: python tools/run_tests.py ${tests.length < 13 ? tests.join(" ") : `--for ${code.map(c => c.path).join(" ")}`}` : "") + (lately.length ? `\nChanged there last: ${lately.map(i => `${f.commits[i].commit} ${f.commits[i].subject.slice(0, 100)}`).join("; ")}` : "");
}
const UNITS = {K: [1e3], M: [1e6], B: [1e9], "%": [.01, 1], "": [1]};
function asNumber(text){                            // "28,309", "$7.66B", "51%": the value, and how far from it still reads the same
  const m = /^[+−-]?\$?(\d[\d,]*(?:\.\d+)?|\.\d+) ?([KMB%]?)$/i.exec(text), plain = m && m[1].replace(/,/g, "");
  return m && {v: +plain, near: .5001 * 10 ** -(plain.split(".")[1] || "").length, units: UNITS[m[2].toUpperCase()], digits: plain.replace(".", "").replace(/^0+/, "").length};
}
function* leaves(v, at = ""){                       // every value of an answer and its place in it; a list of markets by its market
  if(v && typeof v === "object") for(const k in v) yield* leaves(v[k], Array.isArray(v) ? `${at}[${v[k] && v[k].market || k}]` : at ? `${at}.${k}` : k);
  else yield [at, v];
}
const BOTH = ["/api/heatmap", "/api/bias-history", "/api/levels-day", "/api/ghosts", "/api/ledger"];     // these answer for one market at a time
async function allAnswers(){                        // what the app's pages read, for one search and the next minute's
  if(answers && Date.now() - answers.at < 6e4) return answers;
  const paths = [...new Set([...viewsOf().flatMap(v => [...v.row.what.matchAll(/`(\/api\/[\w-]+)/g)].map(m => m[1])), "/api/quotes", "/api/hedging"])];
  const list = await Promise.all(paths.flatMap(p => BOTH.includes(p) ? [`${p}?market=NQ`, `${p}?market=ES`] : [p]).map(async p => { try{ return [p, await get(p)]; }catch(e){ return [p, null]; } }));
  return answers = {at: Date.now(), list: list.filter(([, j]) => j)};
}
function places(x, text){                           // [[address, how many, [[place, value, how many more like it], …]], …]: the rows of one list are one line
  const same = v => typeof v === "number" ? x.units.some(u => Math.abs(Math.abs(v) / u - x.v) <= x.near) : typeof v === "string" && text.includes(",") && new RegExp(`(^|[^\\d,])${text}($|[^\\d,])`).test(v);
  return answers.list.map(([p, j]) => {
    const all = [...leaves(j)].filter(([, v]) => same(v)), kinds = {};
    for(const [at, v] of all){ const k = at.replace(/\[\d+\]/g, "[]"); kinds[k] ? kinds[k][2]++ : kinds[k] = [at, v, 0]; }
    return [p, all.length, Object.values(kinds).sort((a, b) => a[2] - b[2])];
  }).filter(([, n]) => n);
}
const shownOn = p => viewsOf().filter(v => v.row.what.includes("`" + p.split("?")[0])).map(nameOf).join(", ");
const madeBy = p => ((S.run || {}).made || {})[p.split("?")[0]] || (S.files.map.find(r => /\.py`/.test(r.where) && r.what.includes("`" + p.split("?")[0] + "`")) || {where: ""}).where.replace(/`/g, "");
const askNumber = (text, found) => () => `INTRAQ shows me ${text}. Tell me in plain words what this number is, work it out again from the raw data behind it with code of your own, and say whether it is right. If it is wrong, find the cause and fix it.\n\n`
  + `It stands in these answers now:\n` + found.map(([p, , l]) => `${p} (shown on ${shownOn(p) || "no page by itself"}; made by ${madeBy(p) || "see docs/MAP.md"})\n` + l.slice(0, 6).map(([at, v, more]) => `  ${at} = ${String(v).slice(0, 120)}${more ? `, and ${more} more like it` : ""}`).join("\n")).join("\n");

async function search(text){
  const run = ++searches, said = [...new Set(text.toLowerCase().split(/\s+/).filter(Boolean))], naming = said.filter(w => !SMALL.has(w)), words = (naming.length ? naming : said).map(stem), x = asNumber(text);
  hits.hidden = !text; $("tab").hidden = !!text;
  if(!text) return;
  await read(["files", "notes", "log", "versions"].filter(n => !S[n] || n === "files" && !S.files.map));
  if(run !== searches) return;
  if(!S.files || !S.notes || !S.log){ hits.innerHTML = missing(["files", "notes", "log"].find(n => !S[n])); return; }
  if(!S.files.map) setTimeout(() => run === searches && search(text), 1500);      // INTRAQ has just started and still counts its files
  const many = (key, list, row, most = 6) => list.slice(0, showAll === key ? 80 : most).map(row).join("") + (list.length > most && showAll !== key ? `<p class="d-ask"><button type="button" data-all="${esc(key)}">Show ${num(list.length - most)} more</button></p>` : "");
  const row = ([to, a, b]) => to ? `<a href="${/^http/.test(to) ? esc(to) + '" target="_blank" rel="noopener' : "#" + esc(to)}"><span>${lit(a, words)}</span><span>${lit(cut(b, words), words)}</span></a>` : `<div><span>${lit(a, words)}</span><span>${lit(cut(b, words), words)}</span></div>`;
  let html = byWords(words).map(([h, l]) => `<h2>${esc(h)}</h2><div class="rows found">${many(h, l, row)}</div>`).join("");
  if(x && x.digits < 3) html = `<p>Three digits or more, please: ${esc(text)} stands in too many places.</p>` + html;
  else if(x && S.files.map){
    hits.innerHTML = `<p>Looking for ${esc(text)} in every answer of the app.</p>`;
    await allAnswers();
    if(run !== searches) return;
    const found = places(x, text), n = found.reduce((a, [, k]) => a + k, 0);
    html = (n ? `<h2>${esc(text)} stands in ${count(n, "place")} of ${count(found.length, "answer")}</h2><p class="d-note">Read ${clock(answers.at, true)}. A page rounds, so every value that reads the same is here.</p><p>${asker("number", askNumber(text, found), "Ask Claude whether it is right")}</p>`
      + found.map(([p, , l]) => `<h3><a href="#answers=${esc(encodeURIComponent(p))}"><code>${esc(p)}</code></a> <small>${[shownOn(p) && `shown on ${shownOn(p)}`, madeBy(p) && `made by <code>${esc(madeBy(p))}</code>`].filter(Boolean).join(", ")}</small></h3><div class="rows found num">${many(p, l, ([at, v, more]) => `<div><code>${esc(at)}</code><span>${esc(String(v).slice(0, 200))}${more ? ` <small>and ${num(more)} more like it</small>` : ""}</span></div>`, 5)}</div>`).join("")
      : `<p>No answer of the app has ${esc(text)} now. A number that only the page works out, or one that has changed since, is not found this way.</p>`) + html;
  }
  if(S.files.map && !x && words.length > 1) html = `<p class="d-ask" style="margin:0 0 var(--sp-5)!important">${asker("words", () => askWords(text, words), "Ask Claude for this")} <span class="saved">Copies your words with the files, tests and last changes they belong to.</span></p>` + html;
  hits.innerHTML = html || `<p>Nothing has “${esc(text)}”: no page, idea, look, file, change or log message.</p>`;
  hits.querySelectorAll("[data-all]").forEach(b => b.onclick = () => { showAll = b.dataset.all; search(text); });
}
const endSearch = () => { seek.value = ""; showAll = ""; search(""); };       // the box empty again, the tab back
let typed = 0;
seek.addEventListener("input", () => { clearTimeout(typed); showAll = ""; typed = setTimeout(() => search(seek.value.trim()), seek.value.trim() ? 180 : 0); });
hits.addEventListener("click", e => { const a = e.target.closest("a"); if(!a || a.target) return; if(a.hash === location.hash) open(a.hash.slice(1)); endSearch(); });
addEventListener("hashchange", () => hits.hidden || endSearch());
document.addEventListener("keydown", e => {
  const rows = [...hits.querySelectorAll("a")], step = {ArrowDown: 1, ArrowUp: -1}[e.key], at = rows.indexOf(document.activeElement);
  if(e.key === "/" && !/^(TEXTAREA|INPUT|SELECT)$/.test(e.target.tagName)){ e.preventDefault(); seek.focus(); seek.select(); }
  if(hits.hidden) return;
  if(e.key === "Escape"){ endSearch(); seek.blur(); }
  if(step && rows.length && (at >= 0 || e.target === seek)){ e.preventDefault(); (at + step < 0 ? seek : rows[Math.min(rows.length - 1, at + step)]).focus(); }
});
