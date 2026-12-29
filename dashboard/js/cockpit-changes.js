// What changed: the moves of the levels since the futures' open, folded, each with its reason. Levels shows the same lines.

// what changed since S.since (the futures' 6 PM ET), newest first (the engine's session.changes)
// A level that goes back to where it was and forth again is one line, at its newest move, with how often and since when: a
// wall can go between the same two strikes several times in an hour (24 Dec 2026)
function chgFold(ch){
  const back = (a, b) => typeof a === "string" || typeof b === "string" ? a === b : Math.abs(a - b) <= 2e-4 * Math.abs(b);   // the mapping moves a strike's price by less than a point
  const last = {}, out = [];
  [...ch].sort((a, b) => Date.parse(a.t) - Date.parse(b.t)).forEach(c => {
    const r = last[c.what];
    if(r && back(c.frm, r.to) && back(c.to, r.frm)) out[r.i] = last[c.what] = {...c, i: r.i, n: r.n + 1, first: r.first};
    else out.push(last[c.what] = {...c, i: out.length, n: 1, first: c.t});
  });
  return out.sort((a, b) => Date.parse(b.t) - Date.parse(a.t));
}
const chgTimes = c => c.n > 1 || c.since ? ` <span class="chg-n">${c.n > 1 ? c.n + "× " : ""}since ${esc(tmET(Date.parse(c.n > 1 ? c.first : c.since)))}</span>` : "";      // since: a crossing that took several readings
const chgOnce = c => c.what === "ZG" || c.what === "flip" ? "not confirmed yet" : "one reading, not confirmed";       // a crossing has to hold for 5 minutes, a strike for two readings
const chgPair = c => c.what === "regime" ? esc(regWord(c.frm)) + " → " + esc(regWord(c.to)) : num(c.frm, 0) + " → " + num(c.to, 0);
function ckChanges(S){
  const nm = {C1: "C1", C2: "C2", P1: "P1", P2: "P2", Ab1: "Ab1", flip: flipName(Date.now()), ZG: "Zero gamma", CW: "Call wall", PW: "Put wall", regime: "Regime", heavy: "Heaviest"};
  const when = noCash() ? wdTime : tmET, name = c => c.what === "flip" ? flipName(Date.parse(c.t)) : nm[c.what] || c.what;      // a Saturday's move says so
  const early = S && S.at && S.since && S.at < Date.parse(S.since);      // a replayed time before the list begins: it cannot say what moved then
  const ch = chgFold(S && S.changes || []), un = S && S.unconfirmed || [], at = [];
  for(const c of [...un.map(c => ({...c, one: true})), ...ch]) at.length && at[at.length - 1][0].t === c.t ? at[at.length - 1].push(c) : at.push([c]);
  const row = c => `<div class="ck-chg${c.one ? " dim" : ""}"${whyText(c) ? ` title="${esc(whyText(c))}"` : ""}><b class="${/^C/.test(c.what) ? "c-pos" : /^P/.test(c.what) ? "c-neg" : ""}">${esc(name(c))}</b><span class="m">${chgPair(c)}</span>`;
  return at.map(g => { const say = g.map(c => c.one ? chgOnce(c) : c.says ?? whyShort(c));
    return `<div class="ck-cg"><span class="ck-ct m">${esc(when(Date.parse(g[0].t))).replace(/^([A-Z][a-z]{2}) (?=\d+:)/, "$1 <br>")}</span><div>${g.map((c, i) => row(c)       // moves in a row for the same reason say it once
      + (say[i] && say[i + 1] !== say[i] || c.n > 1 || c.since ? `<span class="ck-cw">${say[i + 1] !== say[i] ? esc(say[i]) : ""}${chgTimes(c)}</span>` : "") + "</div>").join("")}</div></div>`; }).join("")
    + (ch.some(c => c.what !== "regime" && c.what !== "heavy" && !whyShort(c)) ? `<div class="chg-why-na">Where a move shows no reason, the app had just started, the calculation before came from the cloud, or the level had no earlier value.</div>` : "")
    + (at.length ? "" : early ? `<div class="expl">Level moves are listed from ${esc(wdTime(Date.parse(S.since)))} ET on: none for the time shown.</div>`
      : `<div class="expl">No level has moved and held for two readings${esc(sinceTxt(S) || " since the session start")}.${shutTxt() ? " " + esc(shutTxt()) : ""}</div>`)
    + chgSteps(S, nm);
}
