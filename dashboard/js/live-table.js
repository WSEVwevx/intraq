// The Live table: gamma, delta, open interest and volume by strike, for the expirations you pick.


// ---------- GEX live table: net DEX / GEX / OI / volume by strike, for the expirations you pick
// two expirations can share a date (the AM-settled monthly and the PM-settled weekly root): the tooltip says which
const ldSettle = tag => tag == null ? "" : /AM/.test(tag) ? ", AM-settled monthly (settles on the opening prints)" : ", PM-settled (settles on the close)";   // gexsys/ladder.py: no " AM" = PM
let ldSel = (() => { try { return new Set(JSON.parse(store.get("gex.ldsel", "[]"))); } catch(e){ return new Set(); } })();
let ldRowsN = Number(store.get("gex.ldrows", "51"));
const MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const ldDate = d => d === "other" ? "OTHER" : `${MON[Number(d.slice(5, 7)) - 1]} ${Number(d.slice(8, 10))}`;
const compact = x => x == null || !isFinite(x) ? "-" : (x < 0 ? "-" : "+") + "$" + (Math.abs(x) >= 1e9 ? num(Math.abs(x) / 1e9, 2) + "B" : Math.abs(x) >= 1e6 ? num(Math.abs(x) / 1e6, 1) + "M" : num(Math.abs(x) / 1e3, 0) + "K");
// the price moves on between two calculations: its numbers change with each trade (ckTick), and the table is drawn again when it is nearest to another
// row, or past another level
let ldWas = null;
const ldNear = (rows, px) => rows.reduce((b, f, i) => Math.abs(f - px) < Math.abs(rows[b] - px) ? i : b, 0);
const ldSide = (rows, lv, px) => ldNear(rows, px) + "|" + lv.filter(p => p >= px).length;
function ldMove(){
  const w = curW(); if(!w || !w.result || !ldWas) return;
  const q = pxNow(w); if(q.calc !== ldWas.calc || performance.now() - ldWas.at >= 1000 && ldSide(ldWas.rows, ldWas.lv, q.price) !== ldWas.side) renderLiveTable();
}
function renderLiveTable(){
  const w = curW();
  if(!w || !w.result){ $("ldRows").innerHTML = `<div>${stateHtml("empty", "No table yet", "The live table is built from the options chain. It appears with the first calculation, within a minute.")}</div>`; return; }
  const r = w.result, s = r.summary, L = r.mapped || s, LD = r.ladder;
  if(!LD || !LD.rows || !LD.rows.length){ $("ldRows").innerHTML = `<div class="expl">The live table appears after the next refresh.</div>`; return; }
  const m = r.mapped && r.mapped.mapping, fac = m ? m.factor : 1, off = m ? m.offset || 0 : 0;
  const fut = k => futPx(k, fac, off);
  const ref = pxRef(w), q = pxNow(w), px = q.price;              // the rows stand around the reference price, the price now is marked among them
  const E = LD.expirations;
  [...ldSel].forEach(i => { if(!E[i]) ldSel.delete(i); });
  const all = ldSel.size === 0, on = i => all || ldSel.has(i);
  // expiration strip
  const emax = Math.max(1, ...E.map(e => Math.abs(e.net)));
  // settled since this reading: AM monthlies at the open, the rest at the close (marketcal's times, via data.calendar)
  const cal = data && data.calendar, ses = d => [...((cal && cal.past_sessions) || []), ...((cal && cal.sessions) || [])].find(x => x.date === d);
  const expired = e => { const x = e.date !== "other" && ses(e.date); return !!x && Date.now() >= Date.parse(/AM/.test(e.tag || "") ? x.open : x.close); };
  $("ldStrip").innerHTML = E.map((e, i) => {
    const h = Math.max(3, Math.round(Math.abs(e.net) / emax * 34)), pos = e.net >= 0;
    return `<button class="ld-exp${on(i) ? " on" : ""}" data-i="${i}" type="button" title="${esc(e.date === "other" ? "Every other expiration in the basket, most of them between the days shown" : expDay(e.date) + ldSettle(e.tag))}: net GEX ${esc(money(e.net))}, net DEX ${esc(compact(e.dex))}">
      <span class="ld-d">${ldDate(e.date)}</span><span class="ld-dte">${e.dte == null ? "days" : expired(e) ? "expired" : num(e.dte, 1) + " DTE"}</span><span class="ld-tag">${esc(e.tag || "")}</span>
      <i class="ld-dot" style="background:${pos ? "var(--pos)" : "var(--neg)"}"></i>
      <span class="ld-mini"><i style="height:${h}px;background:${pos ? "var(--pos)" : "var(--neg)"}"></i></span><span class="ld-v ${pos ? "pos" : "neg"}">${compact(e.net)}</span></button>`;
  }).join("");
  [...$("ldStrip").children].forEach(b => b.onclick = () => { const i = Number(b.dataset.i); ldSel.has(i) ? ldSel.delete(i) : ldSel.add(i); if(ldSel.size === E.length) ldSel.clear(); store.set("gex.ldsel", JSON.stringify([...ldSel])); renderLiveTable(); });
  $("ldAll").onclick = () => { ldSel.clear(); store.set("gex.ldsel", "[]"); renderLiveTable(); };
  $("ldAll").classList.toggle("on", all);
  $("ldStripSub").textContent = all ? "all expirations" : `${ldSel.size} selected · click to add or remove`;
  // rows: sums over the selected expirations
  const sum = row => { const t = [0, 0, 0, 0, 0, 0]; for(const [i, v] of Object.entries(row.x)) if(on(Number(i))) v.forEach((x, j) => t[j] += x); return t; };
  let rows = LD.rows.map(row => ({k: row.k, f: fut(row.k), v: sum(row)}));
  const near = rows.reduce((b, x, i) => Math.abs(x.f - ref) < Math.abs(rows[b].f - ref) ? i : b, 0);
  const half = Math.floor(ldRowsN / 2);
  rows = rows.slice(Math.max(0, near - half), Math.max(0, near - half) + ldRowsN);
  $("ldZoom").innerHTML = [[21, "Tight"], [35, "Normal"], [51, "Wide"]].map(([n, t]) => `<button role="tab" aria-selected="${ldRowsN === n}" data-n="${n}">${t}</button>`).join("");
  [...$("ldZoom").children].forEach(b => b.onclick = () => { ldRowsN = Number(b.dataset.n); store.set("gex.ldrows", String(ldRowsN)); renderLiveTable(); });
  const col = j => Math.max(1, ...rows.map(x => Math.abs(j === 2 ? x.v[2] - x.v[3] : j === 4 ? x.v[4] - x.v[5] : x.v[j])));
  const mx = {dex: col(1), gex: col(0), oi: col(2), vol: col(4)};
  // levels, in futures prices, placed on the nearest row
  const lv = [];
  const addL = (p, code, name, cls, share) => { if(p != null && isFinite(p)) lv.push({p, code, name, cls, share}); };
  addL(pickP(L.zero_gamma), "ZG", "Zero gamma", "zg"); addL(pickP(L.call_wall), "CW", "Call wall", "pos"); addL(pickP(L.put_wall), "PW", "Put wall", "neg");
  const rk = s.ranked || {};
  // strikes ranked near price over every expiry: named apart from the indicator's first-expiry C1 / P1 / Ab1
  (rk.call || []).forEach((x, i) => addL(fut(x.price), "+G" + (i + 1), `Heavy line, calls${i ? " #" + (i + 1) : ""}`, "pos", x.share));
  (rk.put || []).forEach((x, i) => addL(fut(x.price), "−G" + (i + 1), `Heavy line, puts${i ? " #" + (i + 1) : ""}`, "neg", x.share));
  (rk.abs || []).forEach((x, i) => addL(fut(x.price), "AG" + (i + 1), `Most gamma near price${i ? " #" + (i + 1) : ""}`, "ag", x.share));
  const X = (L.extras || {}).expected_move || {};
  const emd = X.daily_points_fut || X.daily_points, ema = X.anchor_fut || X.anchor;
  if(emd && ema){ addL(ema + emd, "EM+", "Expected high", "em"); addL(ema - emd, "EM-", "Expected low", "em"); }
  // a strike halfway between two rows is counted in the upper one (gexsys/ladder.py row_of): its chip stands there too, whichever way the
  // three prices were rounded to a tick. The rows run from the highest down
  const at = new Map();
  lv.forEach(l => { const i = rows.reduce((b, x, j) => Math.abs(x.f - l.p) < Math.abs(rows[b].f - l.p) - .5 ? j : b, 0);
    if(Math.abs(rows[i].f - l.p) <= LD.width * fac * 0.75) (at.get(i) || at.set(i, []).get(i)).push(l); });
  const zgRow = [...at.entries()].find(([, ls]) => ls.some(l => l.code === "ZG"));
  const priceRow = ldNear(rows.map(x => x.f), px);
  const bar = (v, max) => { const p = Math.min(50, Math.abs(v) / max * 50); return `<i class="${v >= 0 ? "p" : "n"}" style="${v >= 0 ? "left:50%" : `left:${50 - p}%`};width:${p}%"></i>`; };
  $("ldRows").innerHTML = rows.map((x, i) => {
    const ls = at.get(i) || [], v = x.v;
    return `<div class="ld-row${i === priceRow ? " px" : ""}${zgRow && zgRow[0] === i ? " zgr" : ""}" data-i="${i}">
      <span class="ld-lv">${ls.map(l => `<b class="ld-chip ${l.cls}">${esc(l.code)}</b>`).join("")}${i === priceRow ? `<b class="ld-chip px">${pxTxt(w, q)}</b>` : ""}</span>
      <span class="ld-bar">${bar(v[1], mx.dex)}</span>
      <span class="ld-bar ld-gex">${bar(v[0], mx.gex)}<em class="${v[0] >= 0 ? "p" : "n"}">${Math.abs(v[0]) >= mx.gex * 0.08 ? compact(v[0]) : ""}</em></span>
      <span class="ld-bar">${bar(v[2] - v[3], mx.oi)}</span>
      <span class="ld-k">${num(x.f, 0)}</span>
      <span class="ld-bar">${bar(v[4] - v[5], mx.vol)}</span></div>`;
  }).join("");
  const tip = $("ldTip");
  [...$("ldRows").children].forEach(el => {
    el.onmouseenter = () => {
      const x = rows[Number(el.dataset.i)], v = x.v, ls = at.get(Number(el.dataset.i)) || [];
      tip.innerHTML = `<b>${num(x.f, 2)}</b> <span class="c-ink3">(${esc(s.options_source || w.source)} ${num(x.k, 0)})</span>
        <br>Net GEX <b class="${v[0] >= 0 ? "c-pos" : "c-neg"}">${money(v[0])}</b> per 1% · net DEX ${compact(v[1])}
        <br>OI calls ${num(v[2], 0)} / puts ${num(v[3], 0)} · ${s.backup ? "no volume (OCC open interest only)" : `volume calls ${num(v[4], 0)} / puts ${num(v[5], 0)}`}${ls.length ? `<br>${ls.map(l => esc(l.code + " " + l.name + (l.share ? ` (${num(100 * l.share, 1)}% of gamma)` : ""))).join("<br>")}` : ""}`;
      tipAt(tip, 170, (el.offsetTop + el.offsetHeight + 40));
    };
    el.onmouseleave = () => { tip.classList.remove("on"); };
  });
  $("ldSub").textContent = `${num(LD.width * fac, 1)}-pt rows in ${w.market} prices · ${all ? "all expirations" : `${ldSel.size} expiration${ldSel.size === 1 ? "" : "s"}`} · ${liveVol(s) ? `OCC open interest, today's live smile${s.smile.credit ? ` · ${s.smile.credit}` : ""}` : s.chain === "occ+lse" ? `OCC open interest, previous session's smile${s.smile && s.smile.credit ? ` · ${s.smile.credit}` : ""}` : s.backup ? "OCC open interest, one vol per expiry" : s.chain === "tradier" ? `Tradier full chain, quotes ${quoteWord(s)}` : "15-min delayed"}`;
  // side panel
  const T = LD.rows.reduce((t, row) => { sum(row).forEach((x, j) => t[j] += x); return t; }, [0, 0, 0, 0, 0, 0]);
  const gT = E.reduce((a, e, i) => a + (on(i) ? e.net : 0), 0), dT = E.reduce((a, e, i) => a + (on(i) ? e.dex : 0), 0);
  $("ldPrice").innerHTML = `<div class="eyebrow">${q.calc ? pxHead(w, q) : esc(w.market) + pxFrom(w, q)}</div>
    <div class="big">${pxTxt(w, q)}</div>${q.calc ? "" : `
    <div class="kv"><span>Reference${refT(s) ? " · " + refWhen(refT(s)) : ""}</span><b>${num(ref, 2)}</b></div>`}
    <div class="ld-cards"><div><div class="eyebrow">Net GEX</div><b class="${gT >= 0 ? "c-pos" : "c-neg"}">${money(gT)}</b><span>per 1% move</span></div>
      <div><div class="eyebrow">Net DEX</div><b class="${dT >= 0 ? "c-pos" : "c-neg"}">${compact(dT)}</b><span>modeled dealer delta, $</span></div></div>
    <div class="expl mt-2">${all ? "All expirations" : "Selected expirations only"}. Regime (all expirations): <b>${esc(regWord(s.regime))}</b>.</div>`;
  const lvs = lv.filter((l, i, a) => a.findIndex(z => z.code === l.code) === i).sort((a, b) => b.p - a.p);
  // the price in its place among them (it was squeezed under the last level, 23 Dec 2026)
  const pxRow = `<div class="ld-pxr"><b class="ld-chip px">PX</b><span>${esc(w.market)} ${!q.calc ? "futures" : w.result.mapped ? "equiv. of " + esc(w.source) : "price"}</span><em>${pxTxt(w, q)}</em></div>`;
  ldWas = {at: performance.now(), rows: rows.map(x => x.f), lv: lvs.map(l => l.p), calc: q.calc, side: ldSide(rows.map(x => x.f), lvs.map(l => l.p), px)};
  $("ldLevels").innerHTML = `<div class="ld-list">${lvs.map((l, i) => `${l.p < px && (i === 0 || lvs[i - 1].p >= px) ? pxRow : ""}<div><b class="ld-chip ${l.cls}">${esc(l.code)}</b><span${l.share ? ` title="${num(100 * l.share, 1)}% of gamma"` : ""}>${esc(l.name)}</span><em>${num(l.p, 2)}</em></div>`).join("")}${lvs.length && lvs[lvs.length - 1].p < px ? "" : pxRow}</div>`;
  // put/call over every strike of the selected expirations (the ladder's per-expiration totals: over all of them, the
  // Levels page's ratios); a reading saved before those totals sums only its rows near price, and says so
  const F = E.every(e => e.oi && e.vol) ? E.reduce((t, e, i) => { if(on(i)){ t[0] += e.oi[0]; t[1] += e.oi[1]; t[2] += e.vol[0]; t[3] += e.vol[1]; } return t; }, [0, 0, 0, 0]) : null;
  const pcOI = F ? (F[0] ? F[1] / F[0] : null) : T[2] ? T[3] / T[2] : null, pcV = F ? (F[2] ? F[3] / F[2] : null) : T[4] ? T[5] / T[4] : null;
  const pcWhere = F ? `Put/call: every strike of ${all ? "all expirations (the Levels page's ratios)" : "the selected expirations"}.`
    : "Put/call: only the strikes near price that the table holds (this reading has no whole-chain totals).";
  const etfSize = ` ${CK_ETF[w.market] || "ETF"} contracts are counted at index size.`;
  const act = rows.reduce((b, x) => x.v[4] + x.v[5] > b.v[4] + b.v[5] ? x : b, rows[0]);
  // the biggest single strike of the chain, the Levels page's largest + or - GEX strike: a row's price is only the middle of its 40 or 10
  // points (26 Dec 2026: the tile named a price that is no strike). For some expirations only the rows are known, so it says row
  const big = !all ? null : [s.max_positive, s.max_negative].filter(x => x && x.price != null && isFinite(x.value)).sort((a, b) => Math.abs(b.value) - Math.abs(a.value))[0] || null;
  const bigR = rows.reduce((b, x) => Math.abs(x.v[0]) > Math.abs(b.v[0]) ? x : b, rows[0]);
  const vDay = volDay();
  const vLag = /TRADIER/i.test(s.provider || "") ? "from your Tradier quotes" : "15-min delayed";
  $("ldActivity").innerHTML = `<div class="metrics">
    <div class="metric"><div class="eyebrow">Put/call OI</div><div class="v">${pcOI == null ? "-" : num(pcOI, 2)}</div><div class="s">${pcOI == null ? "" : pcOI > 1 ? "more puts open" : "more calls open"}</div></div>
    <div class="metric"><div class="eyebrow">Put/call volume</div><div class="v">${s.backup || pcV == null ? "-" : num(pcV, 2)}</div><div class="s">${s.backup ? NO_VOLUME : pcV == null ? "" : pcV > 1 ? `more puts traded ${vDay}` : `more calls traded ${vDay}`}</div></div>
    <div class="metric"><div class="eyebrow">Most traded row</div><div class="v">${s.backup ? "-" : num(act.f, 0)}</div><div class="s">${s.backup ? NO_VOLUME : num(act.v[4] + act.v[5], 0) + ` contracts ${vDay}`}</div></div>
    <div class="metric"><div class="eyebrow">Biggest net GEX ${big ? "strike" : "row"}</div><div class="v">${num(big ? fut(big.price) : bigR.f, 0)}</div><div class="s">${money(big ? big.value : bigR.v[0])} ${big ? "at that strike" : "in that row"}</div></div></div>
    <div class="expl">${F ? `<span class="note">${pcWhere}</span>` : pcWhere}${etfSize} ${s.backup ? "Open interest from OCC as of the last close; no volume (OCC has none)." : `Open interest is as of the previous close; volume is ${vDay === "today" ? "today's" : "the last session's"}, ${vLag}.`}</div>`;
}
