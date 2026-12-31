// 폰 라오스 페이지(laos/index.html)를 가짜 DOM 으로 돌려 보기: 결과 줄·TOP 5·동영상 버튼 (tests/test_laos.py 가 node 가 있을 때 불러요)
// 사용: node tests/phone_laos_js_test.js ui/board.js ui/shorts.js <페이지 스크립트를 뽑은 파일>
const fs = require("fs"), assert = require("assert");
const els = {};
function mk(tag, id) {
  const e = { tag, id, hidden: false, style: {}, value: "", checked: false, children: [], dataset: {}, classList: { _s: new Set(), add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, toggle(c, on) { on ? this._s.add(c) : this._s.delete(c); }, contains(c) { return this._s.has(c); } },
    parentNode: { insertBefore() {} }, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k]; }, listeners: {},
    addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }, append(...c) { this.children.push(...c); }, appendChild(c) { this.children.push(c); },
    prepend(c) { this.children.unshift(c); }, before() {}, after(a) { if (a && a.id) els[a.id] = a; }, insertRow() { const r = mk("tr"); this.children.push(r); return r; },
    insertCell() { const c = mk("td"); this.children.push(c); return c; },
    querySelectorAll(q) { const m = q.match(/aria-checked="(\w+)"/); return m ? this.children.filter((c) => c.attrs && c.attrs["aria-checked"] === m[1]) : []; }, getContext: () => new Proxy({}, { get: () => () => ({}) }), set innerHTML(v) {} };
  let txt = "";
  Object.defineProperty(e, "textContent", { get: () => txt, set: (v) => { txt = v; if (v === "") e.children.length = 0; } });
  return e;
}
const tabs = ["search", "top", "photos"].map((t) => { const b = mk("button"); b.dataset.tab = t; return b; });
global.document = { getElementById: (id) => (["vcover", "yt-acct", "v-voice-row", "ig"].includes(id) && !els[id] ? null : (els[id] = els[id] || mk("div", id))),
  createElement: (t) => mk(t), head: { append() {} }, body: { prepend() {} }, addEventListener() {},
  querySelectorAll: (q) => (q.includes("[role=tab]") ? tabs : []), currentScript: null };
global.localStorage = { getItem: () => null, setItem() {} }; global.sessionStorage = global.localStorage;
global.window = global; global.navigator = {}; global.location = { pathname: "/flighttiket/laos/" }; global.scrollTo = () => {};
global.crypto = { randomUUID: () => "x" };
const rows = [{ dep: "ICN", arr: "VTE", nights: 5, dep_date: "2027-02-02", ret_date: "2027-02-07", price: 328240, out_flight: "TW131 19:35-23:15", in_flight: "TW132 00:15-06:50", scanned_at: "2026-12-31T15:59:40" },
              { dep: "ICN", arr: "VTE", nights: 3, dep_date: "2027-02-08", ret_date: "2027-02-11", price: 368700, out_flight: "7C2401", in_flight: "7C2402", scanned_at: "2026-12-31T15:59:40" }];
global.fetch = async (url) => ({ ok: true, status: 200, json: async () => ({ updated_at: "2026-12-31T16:00:00", rows }) });
global.supabase = { createClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "T" } } }), signInWithPassword: async () => ({}), signOut: async () => ({}) },
  from: () => ({ select() { return this; }, gte() { return this; }, order() { return this; }, limit: async () => ({ data: [], error: null }) }), storage: { from: () => ({}) } }) };
eval(fs.readFileSync(process.argv[2], "utf8")); // board.js
eval(fs.readFileSync(process.argv[3], "utf8")); // shorts.js
let made = null; window.ytMake = (r, hooks) => { made = { r, hooks }; };
eval(fs.readFileSync(process.argv[4], "utf8")); // 페이지 스크립트
setTimeout(() => {
  const tb = els["rows"];
  assert.strictEqual(tb.children.length, 2, "결과 두 줄");
  const btn = tb.children[0].children[4].children.find((c) => c.tag === "button");
  assert(btn && btn.textContent.includes("동영상 만들기"));
  btn.listeners.click[0]();
  assert.strictEqual(made.r.an, "비엔티안"); assert.strictEqual(made.r.price, 328240); assert.strictEqual(made.r.dn, "인천");
  for (const k of ["tts", "photos", "cityPhotos", "aiPhotos", "history"]) assert(typeof made.hooks[k] === "function", k);
  tabs[1].listeners.click[0](); // TOP 5
  assert(els["top-title"].textContent.includes("TOP"), els["top-title"].textContent);
  assert(els["top-rows"].children.length >= 1);
  console.log("phone laos ok");
}, 50);
