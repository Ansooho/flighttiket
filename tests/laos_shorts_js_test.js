// 라오스(인천 -> 비엔티안) 쇼츠: 도시 이야기, 문구, 제목이 라오스로 나오는지 (tests/test_laos.py 가 node 가 있을 때 불러요)
// 사용: node tests/laos_shorts_js_test.js ui/shorts.js
const fs = require("fs"), assert = require("assert");
const ctx = new Proxy({}, { get: (t, k) => (k === "measureText" ? (s) => ({ width: String(s).length * 40 }) : k in t ? t[k] : String(k).startsWith("create") ? () => ({ addColorStop() {} }) : () => {}),
  set: (t, k, v) => { t[k] = v; return true; } });
const els = {};
const el = (id) => els[id] || (els[id] = { id, hidden: false, style: {}, value: "", checked: false, textContent: "", parentNode: { insertBefore() {} },
  addEventListener() {}, before() {}, after(a) { if (a.id) els[a.id] = a; }, appendChild() {}, getContext: () => ctx, toBlob: (cb) => cb({ size: 1 }) });
global.document = { getElementById: (id) => (["vcover", "yt-acct", "v-voice-row"].includes(id) && !els[id] ? null : el(id)),
  createElement: () => ({ ...el("tmp" + Math.random()), id: undefined, set innerHTML(v) {} }), head: { append() {} } };
global.localStorage = { getItem: () => null, setItem() {} }; global.sessionStorage = global.localStorage;
global.window = global; global.navigator = {};
eval(fs.readFileSync(process.argv[2], "utf8"));
const S = window.SHORTS;
const base = { dep: "ICN", dn: "인천", nights: 4, dep_date: "2027-02-03", ret_date: "2027-02-07", dwk: "수", rwk: "일",
  price: 349550, out_flight: "TW131 19:35-23:15", in_flight: "TW132 00:15-06:50", scanned_at: "2026-12-31T13:00:00", ok: false, peers: [] };
for (const [arr, an] of [["VTE", "비엔티안"]]) {
  const r = { ...base, arr, an };
  assert(S.toLaos(r) && !S.toKorea(r), arr);
  for (const topic of ["deal", "food", "course", "near", "tips"]) {
    const i = S._info({ ...r, topic }, null);
    assert(!i.ja, arr + " 한국어 영상");
    assert(i.spots && i.spots.length === 3 && i.spots.every(Boolean), arr + topic);
    const text = S._script({ ...r, topic }, i).join(" ");
    assert(text.includes(i.spots[0]) && text.includes(an), arr + topic);
    assert(!text.includes("일본"), arr + topic + " 일본 문구가 나옴: " + text);
  }
  const i = S._info({ ...r, topic: "deal" }, null);
  assert(i.air.includes("티웨이항공"), i.air);
}
// 비교할 다른 날짜가 없으면 여행지 이야기로 (일본 도시와 같은 규칙)
assert(S._info({ ...base, arr: "VTE", an: "비엔티안" }, null).scenes.includes("spots"));
// 유튜브: 라오스 영상은 라오스 채널("la"), 일본 영상은 예전처럼 한국어("kr")·일본어("jp") 채널
const YT = window.YT;
assert.strictEqual(YT._dirOf({ ...base, arr: "VTE", an: "비엔티안" }), "la");
assert.strictEqual(YT._dirOf({ ...base, dep: "GMP", arr: "NRT", an: "도쿄" }), "kr");
assert.strictEqual(YT._dirOf({ ...base, dep: "FUK", arr: "ICN", an: "인천" }), "jp");
assert("la" in YT._toks);
console.log("laos shorts ok");
