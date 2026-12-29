// The Library and the Glossary. Their text is in assets/library.js.


// ---------- Library: the beginner course (content in assets/library.js)
const LIB = window.GEX_LIBRARY || {chapters: [], lessons: [], glossary: [], diagrams: {}, forHelp: {}, methodFor: {}};
// links both ways (owner, STOP 2: B4). A heading's anchor on GitHub: lower case, punctuation dropped, each space a
// hyphen (checked against GitHub's own render of docs/METHODOLOGY.md, 20 Dec 2026; tests/test_library_links.py)
const METHOD_URL = "https://github.com/WSEVwevx/intraq/blob/main/docs/METHODOLOGY.md";
const ghSlug = h => h.trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, "").replace(/\s/g, "-");
// a lesson's links: the glossary terms that point to it, the Explain panels that suggest it, and its exact math
function libLinks(L, lib, help){
  return {terms: lib.glossary.filter(g => g[2] === L.id).map(g => g[0]),
    panels: Object.keys(lib.forHelp || {}).filter(k => lib.forHelp[k] === L.id && help[k]).map(k => [k, help[k].title]),
    method: ((lib.methodFor || {})[L.id] || []).map(h => [h, METHOD_URL + "#" + ghSlug(h)])};
}
let libLesson = store.get("gex.lib", LIB.lessons[0] ? LIB.lessons[0].id : ""), libTab = "course";
const libRead = (() => { try { return new Set(JSON.parse(store.get("gex.libread", "[]"))); } catch(e){ return new Set(); } })();
const saveRead = () => store.set("gex.libread", JSON.stringify([...libRead]));
// quick checks answered right at least once, kept in this browser like the lessons read (owner, STOP 2: B1)
const libRight = (() => { try { return new Set(JSON.parse(store.get("gex.libright", "[]"))); } catch(e){ return new Set(); } })();
const saveRight = () => store.set("gex.libright", JSON.stringify([...libRight]));
// the course's progress (owner, STOP 2: B1 progress, B2 course path): lessons read, quick checks right, the first lesson
// not yet read in course order, and each chapter's count. Pure: read and right are Sets of lesson ids.
function libProgress(lessons, chapters, read, right){
  const quiz = lessons.filter(l => l.quiz);
  return {n: lessons.length, done: lessons.filter(l => read.has(l.id)).length, quizzes: quiz.length,
    right: quiz.filter(l => right.has(l.id)).length, next: lessons.find(l => !read.has(l.id)) || null,
    chapters: chapters.map(([k, t]) => { const ls = lessons.filter(l => l.chapter === k);
      return {k, t, n: ls.length, done: ls.filter(l => read.has(l.id)).length, open: (ls.find(l => !read.has(l.id)) || ls[0] || {}).id}; }).filter(c => c.n)};
}
// the hero's progress line and the course path: drawn from library.js alone, so they need no data and never wait
function renderLibHead(){
  const P = libProgress(LIB.lessons, LIB.chapters, libRead, libRight), cur = (LIB.lessons.find(l => l.id === libLesson) || {}).chapter;
  $("libBar").style.width = (P.n ? 100 * P.done / P.n : 0) + "%";
  $("libCount").textContent = `${P.done} of ${P.n} read · ${P.right} of ${P.quizzes} quick checks right`;
  $("libPath").innerHTML = P.chapters.map(c => `<button class="lp-step${c.done === c.n ? " done" : ""}${c.k === cur ? " on" : ""}" data-l="${esc(c.open)}" title="${esc(c.t)}: ${c.done} of ${c.n} lessons read">${c.done === c.n ? "✓ " : ""}${esc(c.t.replace(/^\d+\.\s*/, ""))} <em>${c.done}/${c.n}</em></button>`).join("");
  $("libCont").innerHTML = P.next ? `<button class="btn sm" data-l="${esc(P.next.id)}" title="The first lesson not read yet, in course order">Continue: ${esc(P.next.title)} (${P.next.minutes} min) →</button>` : `<span class="expl">All ${P.n} lessons read</span>`;
  [...$("libPath").querySelectorAll("[data-l]"), ...$("libCont").querySelectorAll("[data-l]")].forEach(b => b.onclick = () => openLesson(b.dataset.l));
}
function openLesson(id){ if(EMBED){ if(TILE) TILE.lesson(id); return; } libLesson = id; store.set("gex.lib", id); libTab = "course"; if(page !== "library") setPage("library"); else renderLibrary(); document.querySelector(".area").scrollTo({top: 0, behavior: "auto"}); }
function renderLibrary(){
  const q = ($("libSearch").value || "").trim().toLowerCase();
  const hit = s => !q || s.toLowerCase().includes(q);
  $("libTabs").innerHTML = [["course", "Course"], ["glossary", "Glossary"]].map(([k, t]) => `<button role="tab" aria-selected="${libTab === k}" data-k="${k}">${t}</button>`).join("");
  [...$("libTabs").children].forEach(b => b.onclick = () => { if(b.dataset.k === "glossary") return setPage("glossary"); libTab = b.dataset.k; renderLibrary(); });
  const n = LIB.lessons.length;
  renderLibHead();
  const visible = LIB.lessons.filter(l => hit(l.title + " " + l.oneLiner + " " + l.body.replace(/<[^>]+>/g, " ")));
  $("libToc").innerHTML = LIB.chapters.map(([ck, ct]) => {
    const ls = visible.filter(l => l.chapter === ck);
    return ls.length ? `<div class="toc-ch">${esc(ct)}</div>` + ls.map(l => `<button class="toc-l${l.id === libLesson ? " on" : ""}" data-l="${esc(l.id)}"><i class="${libRead.has(l.id) ? "rd" : ""}"></i><span>${esc(l.title)}</span><em>${l.minutes}m</em></button>`).join("") : "";
  }).join("") || `<div class="expl m-2">No lesson matches "${esc(q)}".</div>`;
  [...$("libToc").querySelectorAll("[data-l]")].forEach(b => b.onclick = () => openLesson(b.dataset.l));
  const i = Math.max(0, LIB.lessons.findIndex(l => l.id === libLesson)), L = LIB.lessons[i];
  if(!L){ $("libArticle").innerHTML = ""; return; }
  const ch = (LIB.chapters.find(c => c[0] === L.chapter) || ["", ""])[1];
  const body = L.body.replace(/\{\{d:(\w+)\}\}/g, (_, k) => LIB.diagrams[k] ? `<figure class="lib-fig">${LIB.diagrams[k]()}</figure>` : "");
  const prev = LIB.lessons[i - 1], next = LIB.lessons[i + 1];
  $("libArticle").innerHTML = `<div class="eyebrow">${esc(ch)} · lesson ${i + 1} of ${n} · ${L.minutes} min</div>
    <h2 class="lib-title">${esc(L.title)}</h2>
    <div class="lib-one">${esc(L.oneLiner)}</div>
    <div class="lib-body">${hueWord(body)}</div>
    ${LIVE[L.id] ? `<figure class="lib-live" id="libLive" data-l="${esc(L.id)}"></figure>` : ""}
    ${L.points ? `<div class="lib-key"><div class="eyebrow">Key points</div><ul>${L.points.map(x => `<li>${esc(hueWord(x))}</li>`).join("")}</ul></div>` : ""}
    ${L.example ? `<div class="lib-ex"><div class="eyebrow">Example</div><p>${esc(L.example)}</p></div>` : ""}
    ${L.gex ? `<button class="btn ghost lib-try" data-p="${esc(L.gex[0])}">Try it in INTRAQ: ${esc(L.gex[1])} →</button>` : ""}
    ${(K => K.terms.length || K.panels.length || K.method.length ? `<div class="lib-links">${K.terms.length ? `<div><span class="eyebrow">In the glossary</span>${K.terms.map(t => `<button class="linkbtn" data-g="${esc(t)}">${esc(t)}</button>`).join("")}</div>` : ""}${K.panels.length ? `<div><span class="eyebrow">Explained on the site</span>${K.panels.map(([k, t]) => `<button class="linkbtn" data-k="${esc(k)}">${esc(t)} ?</button>`).join("")}</div>` : ""}${K.method.length ? `<div><span class="eyebrow">The exact math</span>${K.method.map(([h, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">METHODOLOGY: ${esc(h.replace(/`/g, ""))} ↗</a>`).join("")}</div>` : ""}</div>` : "")(libLinks(L, LIB, HELP))}
    ${L.quiz ? `<div class="lib-quiz" id="libQuiz"><div class="eyebrow">Quick check</div><p class="q">${esc(hueWord(L.quiz.q))}</p>
      <div class="choices">${L.quiz.choices.map((c, k) => `<button data-k="${k}">${esc(c)}</button>`).join("")}</div><p class="why" hidden></p></div>` : ""}
    <div class="lib-nav">${prev ? `<button class="btn ghost" data-l="${esc(prev.id)}">← ${esc(prev.title)}</button>` : "<span></span>"}
      <button class="btn ghost" id="libMark">${libRead.has(L.id) ? "✓ Read" : "Mark as read"}</button>
      ${next ? `<button class="btn" data-l="${esc(next.id)}">${esc(next.title)} →</button>` : `<span></span>`}</div>`;
  if(LIVE[L.id]){ drawLive(); if(L.id === "term-structure") loadMacro(); if(L.id === "heatmap") libHeatmap(); }
  [...$("libArticle").querySelectorAll(".lib-nav [data-l]")].forEach(b => b.onclick = () => { libRead.add(L.id); saveRead(); openLesson(b.dataset.l); });
  $("libMark").onclick = () => { libRead.has(L.id) ? libRead.delete(L.id) : libRead.add(L.id); saveRead(); renderLibrary(); };
  [...$("libArticle").querySelectorAll(".lib-links [data-g]")].forEach(b => b.onclick = () => openGlossary(b.dataset.g));
  [...$("libArticle").querySelectorAll(".lib-links [data-k]")].forEach(b => b.onclick = () => openExplain(b.dataset.k));
  const tryBtn = $("libArticle").querySelector(".lib-try");
  if(tryBtn) tryBtn.onclick = () => setPage(tryBtn.dataset.p);
  const qz = $("libQuiz");
  if(qz) [...qz.querySelectorAll(".choices button")].forEach(b => b.onclick = () => {
    const right = Number(b.dataset.k) === L.quiz.answer;
    [...qz.querySelectorAll(".choices button")].forEach(x => { x.disabled = true; x.classList.toggle("right", Number(x.dataset.k) === L.quiz.answer); });
    if(!right) b.classList.add("wrong");
    const why = qz.querySelector(".why"); why.hidden = false; why.innerHTML = `<b>${right ? "Correct." : "Not quite."}</b> ${esc(hueWord(L.quiz.why))}`;
    if(right){ libRead.add(L.id); saveRead(); libRight.add(L.id); saveRight(); $("libMark").textContent = "✓ Read"; renderLibHead(); }
  });
}
// ---------- Library: one live figure in six lessons (owner, STOP 2 B3, 19 Dec 2026), drawn from what the page already loaded
// for the market shown, with its time. Each builder returns {svg, text, at} or {why}: never an example standing in for data.
const LIVE = (() => {
  const W = 480, n0 = v => num(v, 0), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const box = (h, label, inner) => `<svg viewBox="0 0 ${W} ${h}" role="img" aria-label="${esc(label)}">${inner}</svg>`;
  const T = (x, y, t, c = "", a = "middle") => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${a}"${c ? ` style="fill:${c}"` : ""}>${esc(t)}</text>`;
  const V = (x, a, b, c, dash) => `<line x1="${x.toFixed(1)}" y1="${a}" x2="${x.toFixed(1)}" y2="${b}" stroke="${c}" stroke-width="1.5"${dash ? ` stroke-dasharray="4 3"` : ""}/>`;
  const read = w => {
    const r = w && w.result, s = r && r.summary;
    if(!s || s.status === "UNAVAILABLE") return {why: w ? `${w.market}'s levels are not calculated yet` : "no levels are loaded yet"};
    const L = r.mapped || s, mp = (r.mapped || {}).mapping || {}, f = mp.factor || 1, o = mp.offset || 0, p = v => v == null ? null : typeof v === "object" ? v.price : v;
    const em = (L.extras || {}).expected_move || {};
    return {r, s, L, em, fut: k => k * f + o, px: L.futures_equiv_of_ref != null ? L.futures_equiv_of_ref : s.ref_price * f + o, day: em.daily_points_fut || em.daily_points, zg: p(L.zero_gamma), cw: p(L.call_wall), pw: p(L.put_wall), at: s.asof};
  };
  // two labels closer than `gap` go to opposite sides of their lines
  const pair = (xa, xb) => Math.abs(xa - xb) > 90 ? ["middle", "middle"] : xa <= xb ? ["end", "start"] : ["start", "end"];
  const zero = w => {
    const q = read(w); if(q.why) return q;
    const P = (q.r.profile || []).map(x => [q.fut(x.price), x.net]);
    if(P.length < 10) return {why: "the gamma curve was not saved with this calculation"};
    if(q.zg == null) return {why: "there is no zero-gamma crossing near price now"};
    const x0 = P[0][0], x1 = P[P.length - 1][0], mx = Math.max(...P.map(x => Math.abs(x[1]))) || 1, X = v => 10 + (W - 20) * (v - x0) / (x1 - x0), Y = v => 86 - 56 * v / mx;
    const half = (sgn, c) => `<polygon points="${P.map(x => `${X(x[0]).toFixed(1)},${Y(sgn * x[1] > 0 ? x[1] : 0).toFixed(1)}`).join(" ")} ${X(x1)},86 ${X(x0)},86" fill="${c}" opacity=".22"/>`;
    const a = X(clamp(q.zg, x0, x1)), b = X(clamp(q.px, x0, x1)), [sa, sb] = pair(a, b), d = q.px - q.zg, side = d >= 0 ? "above" : "below";
    return {at: q.at, svg: box(172, `Gamma by price: zero gamma ${num(q.zg)}, price ${num(q.px)}`, half(1, "var(--pos)") + half(-1, "var(--neg)")
        + `<line x1="10" y1="86" x2="${W - 10}" y2="86" stroke="var(--line3)"/><polyline fill="none" stroke="var(--ink)" stroke-width="2" points="${P.map(x => `${X(x[0]).toFixed(1)},${Y(x[1]).toFixed(1)}`).join(" ")}"/>`
        + V(a, 18, 146, "var(--zg)", true) + V(b, 18, 146, "var(--ink)") + T(a, 160, `zero gamma ${n0(q.zg)}`, "var(--zg)", sa) + T(b, 12, `price ${n0(q.px)}`, "var(--ink)", sb)),
      text: `Zero gamma ${num(q.zg)}. Price ${num(q.px)} is ${side} it: ${{POSITIVE: "positive gamma", NEGATIVE: "negative gamma"}[q.s.regime] || "no clear regime"}.`};
  };
  const walls = w => {
    const q = read(w); if(q.why) return q;
    if(q.cw == null && q.pw == null) return {why: "no wall stands out in this calculation"};
    const near = [q.cw, q.pw, q.px].filter(v => v != null), pad = Math.max(q.day || 0, (Math.max(...near) - Math.min(...near)) * .15, q.px * .004), lo = Math.min(...near) - pad, hi = Math.max(...near) + pad;
    // the index strikes and the ETF's mapped ones, summed into 48 equal price steps
    const n = 48, B = Array.from({length: n}, () => [0, 0]);
    for(const x of q.r.by_strike || []){ const i = Math.floor(n * (q.fut(x.strike) - lo) / (hi - lo)); if(i >= 0 && i < n){ B[i][0] += x.call; B[i][1] += x.put; } }
    const mx = Math.max(...B.map(b => Math.max(b[0], -b[1])));
    if(!(mx > 0)) return {why: "no strike near price carries gamma in this calculation"};
    const X = v => 10 + (W - 20) * (v - lo) / (hi - lo), bw = (W - 20) / n, h = v => 54 * Math.abs(v) / mx, mark = (v, t, c, y) => v == null ? "" : V(X(v), 22, 150, c, true) + T(clamp(X(v), 60, W - 60), y, `${t} ${n0(v)}`, c);
    return {at: q.at, svg: box(172, `Call gamma up, put gamma down, by strike: call wall ${num(q.cw)}, put wall ${num(q.pw)}`, B.map((b, i) => { const x = (10 + i * bw + .8).toFixed(1), z = (bw - 1.6).toFixed(1);
        return `<rect x="${x}" y="${(86 - h(b[0])).toFixed(1)}" width="${z}" height="${h(b[0]).toFixed(1)}" fill="var(--pos)"/><rect x="${x}" y="86" width="${z}" height="${h(b[1]).toFixed(1)}" fill="var(--neg)"/>`; }).join("")
        + `<line x1="10" y1="86" x2="${W - 10}" y2="86" stroke="var(--line3)"/>` + V(X(q.px), 22, 150, "var(--ink)") + mark(q.cw, "call wall", "var(--pos)", 14) + mark(q.pw, "put wall", "var(--neg)", 164)),
      text: `${[q.cw == null ? "" : `Call wall ${num(q.cw)}, ${q.cw >= q.px ? "above" : "below"} price`, q.pw == null ? "" : `put wall ${num(q.pw)}, ${q.pw >= q.px ? "above" : "below"}`].filter(Boolean).join("; ")}. Price ${num(q.px)} is the solid line. Each bar adds the strikes in ${n0((hi - lo) / n)} points, so a wall, one strike, need not be the tallest bar.`};
  };
  const move = w => {
    const q = read(w); if(q.why) return q;
    const e = q.em, a = e.anchor_fut != null ? e.anchor_fut : e.anchor, wk = e.weekly_points_fut || e.weekly_points;
    if(a == null || !q.day) return {why: "the expected move could not be calculated"};
    const top = 1.15 * Math.max(wk || 0, q.day, Math.abs(q.px - a)), X = v => W / 2 + (W / 2 - 10) * (v - a) / top;
    const bell = Array.from({length: 61}, (_, i) => { const z = -3 + i / 10; return [a + z * q.day, 96 - 70 * Math.exp(-z * z / 2)]; }).filter(p => Math.abs(p[0] - a) <= top);
    const inside = bell.filter(p => Math.abs(p[0] - a) <= q.day * 1.0001), pts = L => L.map(p => `${X(p[0]).toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    const wkBar = wk ? `<line x1="${X(a - wk).toFixed(1)}" y1="132" x2="${X(a + wk).toFixed(1)}" y2="132" stroke="var(--ink3)" stroke-width="3"/>` + T(W / 2, 150, `to ${dayN(e.weekly_expiry)}: ±${n0(wk)} pts`, "var(--ink2)") : "";
    return {at: q.at, svg: box(158, `Expected move ${num(a - q.day)} to ${num(a + q.day)}`, `<polygon points="${X(a - q.day).toFixed(1)},96 ${pts(inside)} ${X(a + q.day).toFixed(1)},96" fill="var(--pos)" opacity=".22"/><polyline points="${pts(bell)}" fill="none" stroke="var(--ink)" stroke-width="2"/><line x1="10" y1="96" x2="${W - 10}" y2="96" stroke="var(--line3)"/>`
        + V(X(a - q.day), 50, 100, "var(--pos)", true) + V(X(a + q.day), 50, 100, "var(--pos)", true) + T(X(a - q.day), 114, n0(a - q.day), "var(--pos)") + T(X(a + q.day), 114, n0(a + q.day), "var(--pos)") + V(X(q.px), 14, 96, "var(--ink)") + T(clamp(X(q.px), 50, W - 50), 10, `price ${n0(q.px)}`, "var(--ink)") + wkBar),
      text: `${e.session ? dayN(e.session) + ": " : ""}±${n0(q.day)} pts around ${num(a)} (${e.anchor_label || "the anchor"}), from ${num(100 * e.daily_iv, 1)}% implied volatility. The shaded part is one expected move each way.`};
  };
  const odte = w => {
    const q = read(w); if(q.why) return q;
    const b = q.L.by_dte_bucket || {}, K = ["0DTE", "1DTE", "2-7D", "8-30D", "31D+"], v = K.map(k => (b[k] || {}).abs || 0), sum = v.reduce((a, x) => a + x, 0);
    if(!sum) return {why: "gamma by expiry was not saved with this calculation"};
    const exp = Object.keys(q.L.by_expiry || {}).sort()[0], name = ["0DTE", "1 day", "2-7 days", "8-30 days", "over 30"], op = [1, .62, .44, .3, .18];
    let x = 10;
    const bars = v.map((a, i) => { const z = (W - 20) * a / sum, at = x; x += z;
      return `<rect x="${at.toFixed(1)}" y="30" width="${Math.max(0, z - 1.5).toFixed(1)}" height="46" fill="var(--${i ? "ink2" : "prompt"})" opacity="${i ? op[i] : 1}"/>${z > 62 ? T(at + z / 2, 94, name[i], "var(--ink3)") + T(at + z / 2, 110, num(100 * a / sum, 0) + "%", "var(--ink)") : ""}`; }).join("");
    return {at: q.at, svg: box(118, `Share of total gamma by days to expiry: 0DTE ${num(100 * v[0] / sum, 0)}%`, bars + T(10, 20, `0DTE ${num(100 * v[0] / sum, 1)}% of all gamma`, "var(--prompt)", "start")),
      text: v[0] ? `Options expiring ${exp ? dayN(exp) : "in this session"} hold ${num(100 * v[0] / sum, 1)}% of the gamma counted, calls and puts added. It is a share of open positions, not of today's trading.` : "No contract in this calculation expires in this session."};
  };
  const curve = (w, mc) => {
    const c = mc && mc.vix && mc.vix.curve, v = c && ["9D", "30D", "3M"].map(k => c.values[k] && c.values[k].value);
    if(!c || v.some(x => x == null)) return {why: mc ? (mc.vix || {}).error || mc.error || "one of the three VIX indexes did not answer" : "reading the VIX indexes"};
    const inv = [c.r_9d_30d, c.r_30d_3m].some(r => r && r.state === "inverted");
    return {at: c.asof, svg: curveSvg(v, inv), src: "Yahoo, delayed", text: `S&P 500 implied volatility: ${num(v[0], 1)}% for 9 days, ${num(v[1], 1)}% for 30 days, ${num(v[2], 1)}% for 3 months. The curve is ${inv ? "inverted: the near term is priced as the riskier part" : "normal: later dates cost more"}.`};
  };
  const heat = (w, mc, h) => {
    if(!h || h.why) return {why: h ? h.why : "reading the heatmap"};
    const C = (h.columns || []).filter(c => !c.rel && c.v && c.v.length).slice(-48), K = h.candles || [];
    if(C.length < 6 || !K.length) return {why: "fewer than 6 snapshots are saved for this chart"};
    const f = c => c.f != null ? [c.f, c.o || 0] : [h.factor, h.offset || 0], bars = K.filter(k => k[0] >= C[0].t), last = (bars.length ? bars : K).slice(-1)[0][4];
    const span = Math.max(last * .008, ...bars.map(k => Math.max(k[2] - last, last - k[3]) * 1.3)), lo = last - span, hi = last + span, y = p => 10 + 130 * (1 - (p - lo) / (2 * span)), cw = (W - 80) / C.length;
    // each strike as a line, or each row as high as it is where a snapshot has only those (base is the first row's centre, gexsys/ladder.py),
    // with the mapping saved with its snapshot; as strong as the Heatmap page paints it
    const parts = c => c.k ? c.k.map((k, j) => [k, c.g[j], .125]) : c.v.map((g, j) => [c.base + j * c.w, g, .4]);
    const cell = C.flatMap((c, i) => { const [a, o] = f(c), L = parts(c), top = Math.max(1e-9, ...L.map(q => Math.abs(q[1])));
      return L.map(([k, g, s]) => [i, g, Math.max(lo, (k - s * c.w) * a + o), Math.min(hi, (k + s * c.w) * a + o), hmShare(g, top)]).filter(q => q[4] && q[3] > q[2]); });
    const x = t => { const i = C.findIndex(c => c.t > t), at = i < 0 ? C.length : i < 1 ? 0 : i - 1 + (t - C[i - 1].t) / (C[i].t - C[i - 1].t); return 10 + at * cw; };
    return {at: new Date(C[C.length - 1].t * 1000).toISOString(), svg: box(160, `Dealer gamma by price and time, last ${C.length} snapshots`, cell.map(([i, g, p0, p1, s]) => `<rect x="${(10 + i * cw).toFixed(1)}" y="${y(p1).toFixed(1)}" width="${(cw + .3).toFixed(1)}" height="${(y(p0) - y(p1) + .3).toFixed(1)}" fill="var(--${g > 0 ? "pos" : "neg"})" opacity="${(.9 * s).toFixed(2)}"/>`).join("")
        + `<polyline fill="none" stroke="var(--ink)" stroke-width="1.8" points="${bars.map(k => `${x(k[0]).toFixed(1)},${y(k[4]).toFixed(1)}`).join(" ")}"/>` + T(W - 64, y(last) + 4, n0(last), "var(--ink)", "start") + T(10, 156, etStamp(new Date(C[0].t * 1000).toISOString()), "var(--ink3)", "start") + T(W - 70, 156, etStamp(new Date(C[C.length - 1].t * 1000).toISOString()), "var(--ink3)", "end")),
      text: `The last ${C.length} snapshots around price ${num(last)}: blue is positive gamma (modeled hedging leans against moves), orange negative (it follows them). The strongest color is each snapshot's price with the most gamma.`};
  };
  return {"zero-gamma": zero, "walls": walls, "implied-volatility": move, "zero-dte": odte, "term-structure": curve, "heatmap": heat};
})();
let libHeat = null;            // {key, at, data}: the heatmap lesson's own read; the Heatmap page's data is only its first picture
async function libHeatmap(){
  const key = market + hmTf;
  if(libHeat && libHeat.key === key && Date.now() - libHeat.at < 5 * 60 * 1000) return;
  libHeat = {key, at: Date.now(), data: libHeat && libHeat.key === key ? libHeat.data : null};
  let d = null, why = "";
  try { const r = await fetchFresh(hmUrl()); if(r.ok) d = await r.json(); else why = `the heatmap answered HTTP ${r.status}`; } catch(e) { why = offline(e); }
  if(libHeat.key !== key) return;
  // a failed read keeps the last good figure, whose time is shown, and is tried again at the next refresh
  if(d){ libHeat.data = d; if(d.late) libHeat.at = 0; } else { libHeat.at = 0; if(!libHeat.data || libHeat.data.why) libHeat.data = {why}; }
  drawLive();
}
function drawLive(){
  const el = $("libLive");
  if(!el || !LIVE[el.dataset.l]) return;
  const id = el.dataset.l, key = market + hmTf;
  const f = LIVE[id](data && data.workers.find(w => w.market === market && w.result) || (data ? {market} : null), macro, libHeat && libHeat.key === key && libHeat.data && !libHeat.data.why ? libHeat.data : hm && hm._key === key ? hm : libHeat && libHeat.key === key ? libHeat.data : null);
  el.innerHTML = `<figcaption><span class="eyebrow">On the site now${id === "term-structure" ? "" : ` · ${esc(market)}`}</span><span>${f.why ? "" : esc(etStamp(f.at)) + (f.src ? ` · ${esc(f.src)}` : "")}</span></figcaption>${f.why ? `<p>Live figure unavailable: ${esc(f.why)}.</p>` : `${f.svg}<p>${esc(hueWord(f.text))}</p>`}`;
}
$("libSearch").addEventListener("input", renderLibrary);

// ---------- glossary: every term the site and the indicator use, searchable, by topic or A to Z
let glTopic = "All", glFocus = "";
const glKey = t => t.replace(/^[^A-Za-z0-9]+/, "").toUpperCase();
const glHead = t => /^[0-9]/.test(glKey(t)) ? "#" : glKey(t)[0];          // the group a term stands under: every number under one "#"
function renderGlossary(){
  const G = LIB.glossary.slice().sort((a, b) => glKey(a[0]).localeCompare(glKey(b[0])));
  const topics = ["All", ...new Set(LIB.glossary.map(g => g[3]))];
  $("glTopics").innerHTML = topics.map(k => `<button role="tab" aria-selected="${glTopic === k}" data-k="${esc(k)}">${esc(k)}</button>`).join("");
  [...$("glTopics").children].forEach(b => b.onclick = () => { glTopic = b.dataset.k; renderGlossary(); });
  const q = $("glSearch").value.trim().toLowerCase();
  const rows = G.filter(g => (glTopic === "All" || g[3] === glTopic) && (!q || (g[0] + " " + g[1] + " " + g[4]).toLowerCase().includes(q)));
  const letters = [...new Set(rows.map(g => glHead(g[0])))];
  $("glAz").innerHTML = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").map(L => letters.includes(L) ? `<button data-l="${L}">${L}</button>` : `<span>${L}</span>`).join("")
    + (letters.includes("#") ? `<button data-l="#">#</button>` : "");
  [...$("glAz").querySelectorAll("button")].forEach(b => b.onclick = () => {
    const el = document.querySelector(`#glList [data-letter="${b.dataset.l}"]`);
    el && el.scrollIntoView({behavior: "auto", block: "start"}); });
  let last = "";
  $("glList").innerHTML = rows.map(([t, d, lesson, topic, where]) => {
    const L = glHead(t), head = L !== last ? `<div class="gl-letter" data-letter="${L}">${L}</div>` : "";
    last = L;
    return head + `<div class="gl-row${t === glFocus ? " focus" : ""}" id="gl-${esc(glKey(t).replace(/[^A-Z0-9]+/g, "-"))}">
      <b>${esc(t)}</b><div><span>${esc(hueWord(d))}</span><em>${esc(topic)} · seen in ${esc(where)}</em></div>
      ${lesson ? `<button class="linkbtn" data-l="${esc(lesson)}">Lesson →</button>` : "<i></i>"}</div>`;
  }).join("") || `<div class="expl">No term matches "${esc(q)}".</div>`;
  [...$("glList").querySelectorAll("[data-l]")].forEach(b => b.onclick = () => openLesson(b.dataset.l));
  $("glSub").textContent = `${rows.length} of ${G.length} terms`;
  if(glFocus){ const el = $("gl-" + glKey(glFocus).replace(/[^A-Z0-9]+/g, "-")); glFocus = ""; el && setTimeout(() => el.scrollIntoView({behavior: "auto", block: "center"}), 30); }
}
// open the glossary on one term (from the Explain drawer)
function openGlossary(term){ if(EMBED){ if(TILE) TILE.glossary(term); return; } glTopic = "All"; $("glSearch").value = ""; glFocus = term; closeExplain(); if(page === "glossary") renderGlossary(); else setPage("glossary"); }
$("glSearch").addEventListener("input", renderGlossary);
// glossary terms named in a piece of help text (the part before " (" or " /", whole words), for the Explain drawer
function glTermsIn(text){
  const low = " " + text.toLowerCase().replace(/<[^>]+>/g, " ") + " ";
  return LIB.glossary.filter(([t]) => { const n = t.split(/ \(| \//)[0].toLowerCase(); return n.length > 2 && new RegExp("[^a-z0-9]" + n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "[^a-z0-9]").test(low); }).map(g => g[0]).slice(0, 10);
}
