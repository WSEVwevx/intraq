// Make your own look: the app's own colours and sizes (the tokens of dashboard/assets/terminal.css), changed by hand on the running app.
"use strict";
const FACES = ["", "Bahnschrift", "Cascadia Mono", "Consolas", "Georgia", "Trebuchet MS", "Verdana"];
const SIZES = {fs: ["Lettering", 85, 125], sp: ["Space between things", 50, 150], r: ["Round corners", 0, 250]};      // percent of today's
const COLOURS = {page: "Background", panel: "Cards", ink: "Words", pos: "Calls, above zero gamma", neg: "Puts, below zero gamma"};
const BLANK = () => ({dark: {}, light: {}, fs: 100, sp: 100, r: 100, frames: true, words: "", numbers: ""});
let draft = BLANK(), plain = null;                  // what was changed so far, and the app's own values before it
try{ draft = Object.assign(BLANK(), JSON.parse(localStorage.getItem("intraq.dev.draft") || "{}")); }catch(e){}

const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)), hex = c => "#" + c.map(x => Math.round(x).toString(16).padStart(2, "0")).join("");
const blend = (a, b, part) => { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v * part + y[i] * (1 - part))); };
const bright = h => { const [r, g, b] = rgb(h).map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
const against = (a, b) => { const [x, y] = [bright(a), bright(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };      // the contrast of WCAG 2: 4.5 is the least for text
function own(f){                                    // the app's value of every token this can change, in the theme it shows
  const st = f.contentWindow.getComputedStyle(f.contentDocument.documentElement), c = document.createElement("canvas").getContext("2d", {willReadFrequently: true}), out = {};
  for(const k of ["page", "panel", "panel2", "raise", "ink", "ink2", "ink3", "ink4", "pos", "neg"]){ c.fillStyle = st.getPropertyValue("--" + k); c.fillRect(0, 0, 1, 1); out[k] = hex([...c.getImageData(0, 0, 1, 1).data].slice(0, 3)); }
  for(const k of ["fs-xs", "fs-sm", "fs-base", "fs-md", "fs-lg", "fs-xl", "fs-x2", "fs-x3", ...[1, 2, 3, 4, 5, 6, 7, 8].map(i => "sp-" + i), "r-1", "r-2", "r-3"]) out[k] = parseFloat(st.getPropertyValue("--" + k));
  return out;
}
function colours(theme){                            // the five that are chosen, and those that follow from them
  const c = draft[theme], v = {...plain, ...c}, out = {};
  if(c.page) Object.assign(out, {page: c.page, bar: c.page, sunk: blend(c.page, "#000000", .93), sunk2: blend(c.page, "#000000", .87)});
  if(c.panel) Object.assign(out, {panel: c.panel, panel2: blend(c.panel, v.ink, .95), raise: blend(c.panel, v.ink, .9)});
  if(c.ink || c.page) Object.assign(out, {ink: v.ink, ink2: blend(v.ink, v.page, .84), ink3: blend(v.ink, v.page, .72), ink4: blend(v.ink, v.page, .69)});
  return Object.assign(out, c.pos && {pos: c.pos}, c.neg && {neg: c.neg});
}
function tokens(){                                  // what the draft sets, for both themes and for each
  const all = {}, dress_ = o => Object.fromEntries(Object.entries(o).map(([k, v]) => ["--" + k, v]));
  for(const k of Object.keys(SIZES)) if(draft[k] !== 100) for(const [t, v] of Object.entries(plain)) if(t.startsWith(k + "-")) all["--" + t] = Math.round(v * draft[k]) / 100 + "px";
  if(!draft.frames) all["--holo"] = all["--holo-grid"] = "transparent";
  if(draft.words) all["--sans"] = `"${draft.words}",sans-serif`;
  if(draft.numbers) all["--num"] = all["--mono"] = `"${draft.numbers}",monospace`;
  return {all, dark: dress_(colours("dark")), light: dress_(colours("light"))};
}
function faint(){                                   // the words that cannot be read well enough, as the app's own rule has it
  const v = {...plain, ...colours(tone)}, low = [];
  for(const w of ["ink", "ink2", "ink3", "ink4"]) for(const on of ["page", "panel", "panel2", "raise"]) low.push([against(v[w], v[on]), w === "ink" ? "The words" : "The grey words", on === "page" ? "the background" : "the cards"]);
  for(const w of ["pos", "neg"]) low.push([against(v[w], v.panel), COLOURS[w].split(",")[0], "the cards"]);
  const [n, what, on] = low.sort((a, b) => a[0] - b[0])[0];
  return n >= 4.5 ? "" : `${what} are too faint on ${on}: ${n.toFixed(1)} to 1, and 4.5 is the least that reads well.`;
}
function drawMaker(){
  $("tab").innerHTML = `<div class="looks">${looksNav()}<div class="look work"><div><div class="ctl">${pick("mkt", mkt, [["NQ", "NQ"], ["ES", "ES"]])}${pick("tone", tone, [["dark", "Dark"], ["light", "Light"]])}</div><div class="stage" id="stage"></div></div>
    <aside class="make"><h2>Make your own</h2><p>Change the app beside this. Nothing is kept until you save it as a look.</p>
    ${Object.entries(COLOURS).map(([k, t]) => `<label><span>${t}</span><input type="color" data-colour="${k}" disabled></label>`).join("")}
    ${Object.entries(SIZES).map(([k, [t, lo, hi]]) => `<label><span>${t}</span><input type="range" data-size="${k}" min="${lo}" max="${hi}" step="5" value="${draft[k]}"></label>`).join("")}
    ${[["words", "Letters of words"], ["numbers", "Letters of numbers"]].map(([k, t]) => `<label><span>${t}</span><select data-face="${k}">${FACES.map(f => `<option value="${f}"${draft[k] === f ? " selected" : ""}>${f || "as today"}</option>`).join("")}</select></label>`).join("")}
    <label><span>Frames and grid</span><input type="checkbox" id="frames"${draft.frames ? " checked" : ""}></label>
    <p class="faint" id="faint" aria-live="polite"></p>
    <input type="text" id="lookName" maxlength="40" placeholder="Name of the look" aria-label="Name of the look"><div class="vote"><button type="button" id="keepLook">Save it as a look</button><button type="button" id="blank">Start over</button><span class="saved" id="saved" aria-live="polite"></span></div></aside></div></div>`;
  looksWire();
  const f = framed({w: 1920, h: 1080, src: "/", title: "INTRAQ in your colours"}, f => dress(f, null, "cockpit", () => {
    usualLook(f.contentDocument);
    plain = own(f);
    document.querySelectorAll("[data-colour]").forEach(i => { i.disabled = false; i.value = draft[tone][i.dataset.colour] || plain[i.dataset.colour]; });
    wear();
  }));
  const wear = done => {                            // onto the app beside it; the charts are painted, so they need its theme set again
    const st = f.contentDocument.documentElement.style, t = tokens(), now = {...t.all, ...t[tone]};
    for(const k of [...st]) if(!(k in now)) st.removeProperty(k);
    for(const [k, v] of Object.entries(now)) st.setProperty(k, v, "important");
    $("faint").textContent = faint();
    try{ localStorage.setItem("intraq.dev.draft", JSON.stringify(draft)); }catch(e){}
    if(done !== false) f.contentWindow.eval(`setTheme(${JSON.stringify(tone)})`);
  };
  const on = (sel, set) => document.querySelectorAll(sel).forEach(i => { i.oninput = () => { set(i); if(plain) wear(false); }; i.onchange = () => plain && wear(); });
  on("[data-colour]", i => { draft[tone][i.dataset.colour] = i.value; });
  on("[data-size]", i => { draft[i.dataset.size] = +i.value; });
  on("[data-face]", i => { draft[i.dataset.face] = i.value; });
  on("#frames", i => { draft.frames = i.checked; });
  $("blank").onclick = () => { draft = BLANK(); try{ localStorage.removeItem("intraq.dev.draft"); }catch(e){} drawMaker(); };
  $("keepLook").onclick = async () => {
    try{
      const j = await act("/api/dev/skin", {name: $("lookName").value, tokens: JSON.stringify(tokens())});
      notesNow(j); look = j.id; side = "new"; tabsBar(); drawLooks();
    }catch(e){ $("saved").textContent = `Not saved: ${e.message}`; }
  };
}
