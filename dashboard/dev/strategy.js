// Strategies: a way to trade the levels, as one page with what it takes to judge it before anyone builds it: how often it worked, what it would look like,
// what a developer needs. The page is a row of notes/looks/looks.json with "strategy": true; what only the owner can decide are the rows of notes/todo.json "of" it.
"use strict";
let strategy = null;
const strategies = () => S.notes.looks.filter(l => l.strategy), asksOf = l => todo().filter(x => x.of === l.id), unsaid = l => asksOf(l).filter(x => !markOf(x.id)).length;
function drawStrategies(){
  const all = strategies(), l = all.find(x => x.id === strategy) || all[0];
  if(!l){ $("tab").innerHTML = `<section><h2>No strategy yet</h2><p class="d-note">One comes here with its rule, how often it worked, what it would look like and what a developer needs.</p></section>`; return; }
  strategy = l.id;
  if(!document.querySelector(`.plan-page[data-of="${l.id}"]`)){      // the page stays as it is when only an answer changed
    $("tab").innerHTML = `<div class="looks">${all.length > 1 ? `<nav aria-label="Strategies">${all.map(x => `<button type="button" data-strategy="${x.id}" aria-current="${x === l}">${esc(x.name)}</button>`).join("")}</nav>` : ""}
      <div class="ctl"><button type="button" id="toAsks"></button><button type="button" id="alone">Open it on its own</button></div>
      <iframe class="plan-page" data-of="${l.id}" title="${esc(l.name)}" src="/dev/looks/${esc(l.file)}?theme=${document.documentElement.dataset.theme}"></iframe><section id="asks"></section></div>`;
    document.querySelectorAll("[data-strategy]").forEach(b => b.onclick = () => { strategy = b.dataset.strategy; drawStrategies(); });
    $("alone").onclick = () => window.open(`/dev/looks/${l.file}?theme=${document.documentElement.dataset.theme}`);
    $("toAsks").onclick = () => $("asks").scrollIntoView();
  }
  const asks = asksOf(l), open = unsaid(l), said = asks.filter(x => markOf(x.id));
  $("toAsks").hidden = !asks.length;
  $("toAsks").textContent = open ? `${count(open, "question")} for you, below` : "Your answers, below";
  $("asks").innerHTML = asks.length ? `<h2>What only you can decide</h2><div class="rows todo">${asks.map(askRow).join("")}</div><p class="saved" id="saved" aria-live="polite"></p>${said.length ? `<p class="d-ask">${asker("strategy", () => askDecided(said), `Tell Claude ${said.length > 1 ? `these ${said.length} answers` : "this answer"}`)}</p>` : ""}` : "";
}
addEventListener("message", e => {                  // the page says how tall it is
  const f = document.querySelector(".plan-page");
  if(f && e.source === f.contentWindow && e.data && e.data.look === "tall") f.style.height = Math.min(4e4, +e.data.h) + "px";
});
$("theme").addEventListener("click", () => { const f = document.querySelector(".plan-page"); if(f) f.contentDocument.documentElement.dataset.theme = document.documentElement.dataset.theme; });
