// The first script in a page of an earlier version (gexpro/dev.py, Versions): that page gets its own copy of this browser's settings, so it
// changes none; it sends nothing and makes no sound. What it asks for, the dashboard answers (was.js): two versions then show the same numbers.
"use strict";
(() => {
  const kept = {...localStorage}, all = () => Object.keys(kept);
  const calls = {getItem: k => Object.hasOwn(kept, k) ? kept[k] : null, setItem: (k, v) => { kept[k] = String(v); }, removeItem: k => { delete kept[k]; },
    clear: () => all().forEach(k => delete kept[k]), key: i => all()[i] ?? null};
  Object.defineProperty(window, "localStorage", {value: new Proxy(kept, {get: (_, k) => k === "length" ? all().length : calls[k] || kept[k]})});
  const real = window.fetch.bind(window), frame = window.frameElement, house = frame && window.parent.sameAnswer;
  window.fetch = async (url, how = {}) => {
    if((how.method || "GET").toUpperCase() !== "GET") throw new TypeError("Failed to fetch: an older version only looks");
    if(!house) return real(url, how);
    frame.asked = (frame.asked || 0) + 1;            // settled() in pages.js waits for these
    try{ const [status, body, type] = await house(new URL(url, location.href).href); return new Response(body, {status, headers: {"Content-Type": type}}); }
    finally{ frame.asked--; }
  };
  window.AudioContext = window.webkitAudioContext = window.Notification = undefined;
  if(window.ServiceWorkerContainer) ServiceWorkerContainer.prototype.register = () => Promise.reject(new Error("an older version stays out of the way"));
})();
