// Alerts: sound and pop-up for the regime, a level, big news and stopped data. All off until switched on in Settings.

// ---------- alerts (owner, 22 and 23 Dec 2026): five events, each with its own sound and pop-up switch, all off until
// switched on in Settings. They read what the page already loads and ask no source for anything
const AL_KINDS = [["regime", "Regime changes", "after two calculations agree"],
  ["level", "Price reaches a level", "walls, C1, C2, P1, P2, Ab1, zero gamma, 0DTE flip; each price once a session"],
  ...(STATIC ? [] : [["heavy", "Price reaches the heaviest line", "all expiries, once a night and once a session; how it ended comes silently"]]),
  ["news", "Big news in 5 minutes", "high-impact US releases"],
  ["data", "Levels stop updating", "10 minutes without a new calculation; 35 overnight"]];
const AL_DEF = {on: {}, vol: 50, size: "m", desk: false};
const alRead = (k, d) => { try { return Object.assign(d, JSON.parse(store.get(k, "{}"))); } catch(e){ return d; } };
let alSet = alRead("intraq.alerts", {...AL_DEF, on: {}}), alPrimed = false, alPrev = {}, alAt = 0, alCtx = null;      // alPrev: the prices at this window's last look, at alAt
const alOn = k => !!alSet.on[k] && (!!alSet.on[k].sound || !!alSet.on[k].pop);
// the events that hold now: [{kind, key, title, line}]; a key is reported once (alertsRun). x = {now, workers, news, calendar, price(w)}
// A level speaks as Director joins it: the levels of now with their names, at the price of the first (drLevels without shares: not at the strike a bar stands at), and of several near price the nearest alone, once price is
// at the place it holds (drSame). 28 Dec 2026, the owner: an alert named C1 while Director stood at P2. It spoke of the levels of the 9:30 open then, knew
// no P2, and called every level within 5% of the day's expected move "at"
function alertEvents(x, prev){
  const out = [], next = {};
  for(const w of x.workers){
    const r = w.result, s = r && r.summary, S = r && r.session, m = w.market; if(!s) continue;
    const ph = ckPhase(x.now, x.calendar, s.asof), rth = ph.key === "rth", asof = Date.parse(s.asof);
    if(rth ? x.now - Math.max(asof, Date.parse(ph.open)) >= 600e3 : overAge(asof, "levels", x.now, x))
      out.push({kind: "data", key: `data|${m}|${s.asof}`, title: `${m}: levels stopped updating`, line: `The newest calculation is from ${tmET(asof)} ET. See Data health.`});
    const reg = S && (S.changes || []).filter(c => c.what === "regime").sort((a, b) => Date.parse(b.t) - Date.parse(a.t))[0];
    if(reg && x.now - Date.parse(reg.t) < 900e3) out.push({kind: "regime", key: `regime|${m}|${reg.t}`, title: `${m}: ${regWord(reg.to)}`, line: `It was ${regWord(reg.frm)} until ${tmET(Date.parse(reg.t))} ET. A model reading.`});
    const px = x.price(w), lv = S && S.levels; if(!lv || !px || ph.old || x.now - px.t > 1200e3) continue;
    next[m] = px.price;
    const was = prev[m], L = drLevels(null, 0, lv), far = l => Math.abs(l.v - px.price), at = L.filter(l => drSame(l.v, px.price)).sort((a, b) => far(a) - far(b))[0], of = `level|${m}|${(S.since || "").slice(0, 10)}|${rth ? "rth" : "eth"}|`;
    for(const l of L) if(l === at || was != null && (was - l.v) * (px.price - l.v) < 0){
      const names = [l.k, ...l.also].map(k => drThe(k, x.now).replace(/^the /, ""));
      out.push({kind: "level", key: of + l.v, of, v: l.v, m, title: `${m} ${l === at ? "at" : "passed"} ${names.length > 1 ? names.slice(0, -1).join(", ") + " and " + names.at(-1) : names[0]} ${num(l.v, 0)}`,
        line: `Price ${num(px.price, 2)} at ${tmET(px.t)} ET${px.pass ? "" : ", delayed"}.`});
    }
  }
  const soon = (x.news || []).filter(e => e.country === "USD" && e.impact === "High" && Date.parse(e.time) > x.now && Date.parse(e.time) - x.now <= 300e3);
  if(soon.length) out.push({kind: "news", key: `news|${soon[0].time}`, title: `Big news at ${tmET(Date.parse(soon[0].time))} ET`, line: soon.filter(e => e.time === soon[0].time).map(e => e.title).join(", ")});
  return {out, next};
}
// told before: the event itself, or a level at the same place this session. A place moves a little with every calculation, and its name can change; a heavy
// line's is as wide as the strikes that count as one there (e.band)
const alTold = (e, seen) => !!seen[e.key] || e.v != null && Object.keys(seen).some(k => k.startsWith(e.of) && (e.band ? Math.abs(+k.slice(e.of.length) - e.v) < e.band : drSame(+k.slice(e.of.length), e.v)));
// what is said of the new events. first: this window's first look, or the level watch's first answer: what is true already is only noted, but news and
// stopped data are worth saying even then. A level at the heaviest line's own price keeps quiet when that one speaks as loudly
function alSay(fresh, primed, on){
  const out = fresh.filter(e => e.kind === "news" || e.kind === "data" || primed && !e.first), covers = (a, b) => ["sound", "pop"].every(w => !(on[b] || {})[w] || (on[a] || {})[w]);
  return out.filter(e => !(e.kind === "level" && covers("heavy", "level") && out.some(h => h.kind === "heavy" && !h.quiet && h.m === e.m && drSame(h.px, e.v))));
}
// a level's words, with the orders waiting there now if level 2 knows them. They decide nothing about when it rings, and a fault in them silences no alert
function alWaits(e){
  try { const w = (e.kind === "level" || e.kind === "heavy" && !e.quiet) && ckWait(e.kind === "heavy" ? e.px : e.v, e.m); return w ? {...e, line: `${e.line} ${w.says}`} : e; }
  catch(err){ return e; }
}
// what is already true when the page opens is not news: the first look only notes it. The list of what was reported is
// kept in this browser, so a reload or a second window does not report it again
function alertsRun(){
  if(TILE || EMBED || !data) return;
  const got = alertEvents({now: Date.now(), workers: ["NQ", "ES"].map(m => data.workers.find(w => w.market === m && w.result)).filter(Boolean), news: news && news.events, calendar: data.calendar, freshness: data.freshness,
    price: w => ckNowPx(w.market, w.result)}, Date.now() - alAt > 15000 ? {} : alPrev);      // another window had the turn, or the PC slept: a level can have come between a price that old and this one
  alPrev = got.next; alAt = Date.now();
  const seen = alRead("intraq.alerts.seen", {}), day = 36 * 3600e3, now = Date.now();
  const heavy = alOn("heavy") ? ["NQ", "ES"].flatMap(m => { const g = lwGot[m]; return g && g.x ? lwAlerts(g.x, now, seen, t => stateAt(t) === "RTH").map(e => ({...e, first: g.n < 2})) : []; }) : [];
  const fresh = [...heavy, ...got.out].filter(e => !alTold(e, seen));
  if(fresh.length){
    fresh.forEach(e => { seen[e.key] = now; });
    store.set("intraq.alerts.seen", JSON.stringify(Object.fromEntries(Object.entries(seen).filter(([, t]) => now - t < day))));
    alSay(fresh, alPrimed, alSet.on).forEach((e, i) => alertTell(alWaits(e), i));
  }
  alPrimed = true;
}
// two windows hear a trade in the same millisecond, and what one has written down reaches the other a moment later: so one window looks at a
// time and keeps its turn for a quarter of a second (a hidden one's timers make that a second). The other looks again at its next message, and
// finds the alert reported. A hidden window looks only while none is on the screen: the pop-up belongs where it is seen. A Sandbox tile or a card in
// a window of its own tells nothing and takes no turn: eleven tiles that hear the line left the page none
function alertsTurn(){
  if(TILE || EMBED) return;
  const locks = navigator.locks, turn = () => locks.request("intraq.alerts", {ifAvailable: true}, async mine => { if(mine){ alertsRun(); await new Promise(done => setTimeout(done, 250)); } });
  if(!locks) return alertsRun();
  document.hidden ? locks.request("intraq.seen", {ifAvailable: true}, none => { if(none) turn(); }) : turn();
}
let alGone = () => {};                                       // ends this window's stay on the screen, and its hold on "intraq.seen" with it
function alertsShown(){
  alGone(); if(document.hidden || !navigator.locks || TILE || EMBED) return;
  const over = new Promise(done => { alGone = done; }); navigator.locks.request("intraq.seen", {mode: "shared"}, () => over);
}
document.addEventListener("visibilitychange", alertsShown); alertsShown();
function alertTell(e, i = 0){
  const on = alSet.on[e.kind] || {};
  if(on.sound && !e.quiet) alertSound(e.kind, i * 0.9);
  if(!on.pop) return;
  const c = document.createElement("div"); c.className = `al-pop ${alSet.size}`; c.setAttribute("role", "alert");
  c.innerHTML = `<b>${esc(e.title)}</b><span>${esc(e.line)}</span><button class="al-x" aria-label="Close">×</button>`;
  c.querySelector(".al-x").onclick = () => c.remove(); setTimeout(() => c.remove(), 30000);
  const box = $("alBox"); box.appendChild(c); while(box.children.length > 4) box.firstChild.remove();
  if(alSet.desk && !document.hasFocus() && window.Notification && Notification.permission === "granted")
    try { new Notification(e.title, {body: e.line, tag: e.key || e.kind, silent: true}); } catch(err) {}
}
// one short figure per event, told apart by ear: a level rises, the heaviest line rises further, the regime falls, news repeats, stopped data is low
const AL_NOTES = {level: [660, 880], heavy: [440, 660, 880], regime: [784, 587, 440], news: [988, 988, 988], data: [220, 196]};
function alertSound(kind, wait = 0){
  const A = window.AudioContext || window.webkitAudioContext; if(!A) return;
  alCtx = alCtx || new A(); if(alCtx.state === "suspended") alCtx.resume();
  AL_NOTES[kind].forEach((f, i) => { const o = alCtx.createOscillator(), g = alCtx.createGain(), t = alCtx.currentTime + 0.05 + wait + i * 0.17;
    o.type = "sine"; o.frequency.value = f; o.connect(g); g.connect(alCtx.destination);
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.5 * alSet.vol / 100, t + 0.012); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.3);
    o.start(t); o.stop(t + 0.32); });
}
// a browser lets a page make sound only after a click or a key on it: the first one after a reload wakes the sound
["pointerdown", "keydown"].forEach(k => document.addEventListener(k, () => { if(Object.values(alSet.on).some(x => x.sound)){ const A = window.AudioContext || window.webkitAudioContext; if(A){ alCtx = alCtx || new A(); if(alCtx.state === "suspended") alCtx.resume(); } } }, {once: true}));
function alertsSettings(){
  const box = $("alRows"); if(!box) return;
  const sw = (k, w, name) => `<label class="al-sw"><input type="checkbox" data-al="${k}" data-way="${w}"${(alSet.on[k] || {})[w] ? " checked" : ""} aria-label="${esc(name)}: ${w === "pop" ? "pop-up" : "sound"}"></label>`;
  box.innerHTML = `<span></span><span class="eyebrow">Sound</span><span class="eyebrow">Pop-up</span><span></span>` + AL_KINDS.map(([k, name, when]) =>
    `<span><b>${esc(name)}</b><small>${esc(when)}</small></span>${sw(k, "sound", name)}${sw(k, "pop", name)}<button class="btn ghost" data-altry="${k}" aria-label="Try ${esc(name)}">Try</button>`).join("");
  $("alVol").value = alSet.vol; $("alSize").value = alSet.size; $("alDesk").checked = !!alSet.desk;
  $("alNote").textContent = alSet.desk && window.Notification && Notification.permission === "denied" ? "This browser blocks desktop notifications for this address; allow them in its site settings."
    : "They work while INTRAQ is open. After a restart, click once in the page to let the browser play sound.";
}
function alertsSave(){ store.set("intraq.alerts", JSON.stringify(alSet)); alertsSettings(); }
addEventListener("storage", e => { if(e.key === "intraq.alerts"){ alSet = alRead("intraq.alerts", {...AL_DEF, on: {}}); alertsSettings(); } });   // set in another window
if($("alRows")){
  $("alRows").onchange = e => { const t = e.target; if(!t.dataset.al) return; alSet.on[t.dataset.al] = {...alSet.on[t.dataset.al], [t.dataset.way]: t.checked}; alertsSave(); };
  $("alRows").onclick = e => { const k = e.target.dataset && e.target.dataset.altry; if(!k) return;
    const was = alSet.on; alSet.on = {[k]: {sound: true, pop: true}}; alertTell({kind: k, title: `${AL_KINDS.find(x => x[0] === k)[1]} (a try)`, line: "This is how it looks and sounds."}); alSet.on = was; };
  $("alVol").onchange = e => { alSet.vol = Number(e.target.value); alertsSave(); alertSound("level"); };
  $("alSize").onchange = e => { alSet.size = e.target.value; alertsSave(); };
  $("alDesk").onchange = async e => { alSet.desk = e.target.checked; if(alSet.desk && window.Notification && Notification.permission === "default") await Notification.requestPermission(); alertsSave(); };
  $("alOff").onclick = () => { alSet.on = {}; alertsSave(); };
  alertsSettings();
}
