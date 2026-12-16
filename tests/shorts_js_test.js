// ui/shorts.js 를 node 에서 가짜 화면으로 돌려 보는 테스트 (tests/test_shorts.py 가 node 가 있을 때 불러요)
// 사용: node tests/shorts_js_test.js ui/shorts.js
const fs = require("fs"), assert = require("assert");
const calls = [];
const ctx = new Proxy({}, {
  get: (t, k) => k === "measureText" ? (s) => ({ width: String(s).length * 40 })
    : k === "fillText" ? (s) => calls.push(String(s))
    : k in t ? t[k] : String(k).startsWith("create") ? () => ({ addColorStop() {} }) : () => {},
  set: (t, k, v) => { t[k] = v; return true; },
});
const els = {};
const el = (id) => els[id] || (els[id] = { id, hidden: false, style: {}, value: "", checked: false, textContent: "",
  parentNode: { insertBefore() {} }, addEventListener() {}, before() {}, after(a) { if (a.id) els[a.id] = a; }, appendChild() {},
  getContext: () => ctx, toBlob: (cb) => cb({ size: 500000 }) });
global.document = {
  getElementById: (id) => (["vcover", "yt-acct", "v-voice-row"].includes(id) && !els[id] ? null : el(id)),
  createElement: () => ({ ...el("tmp" + Math.random()), id: undefined, set innerHTML(v) {} }), head: { append() {} },
};
global.localStorage = { getItem: () => null, setItem() {} }; global.sessionStorage = global.localStorage;
global.window = global; global.navigator = {};
global.Image = class { set src(u) { setTimeout(() => (u.includes("bad") ? this.onerror() : ((this.width = 1200), (this.height = 1800), this.onload())), 1); } };
eval(fs.readFileSync(process.argv[2], "utf8"));
const S = window.SHORTS;
const row = { dep: "ICN", arr: "KIX", dn: "인천", an: "오사카", nights: 3, dep_date: "2027-01-15", ret_date: "2027-01-18", dwk: "금", rwk: "월",
  price: 198000, out_flight: "7C1301", in_flight: "7C1302", scanned_at: "2026-12-16T09:00:00", ok: true };
const I = S._info(row, { abs: 12000, up: false });
const durs = [3.4, 3.6, 3.8, 3.4], img = { width: 1200, height: 1800 };

// 1) 첫 화면(표지)에는 도시·가격·날짜가 처음부터 다 그려져요
calls.length = 0; S._draw(ctx, row, I, 0, durs, { photos: [{ img }], caps: [] });
for (const want of ["오사카", "198,000", "왕복 총액", "01.15(금) ~ 01.18(월) · 3박4일", "▼ 12,000원 내림"]) assert(calls.includes(want), "표지에 없음: " + want);
// 사진이 없어도 표지는 그려져요, 모든 시각에서 오류 없이 그려져요
S._draw(ctx, row, I, 0, durs, { photos: [] });
for (let t = 0; t < S.COVER + 14.2; t += 0.25) S._draw(ctx, row, I, t, durs, { photos: [{ img }, { img }], caps: [], credit: "Photos · x" });

// 2) 위키미디어 응답에서 자유 라이선스·큰 JPEG·2005년 이후 사진만 골라요
const ii = (o) => ({ imageinfo: [{ mime: "image/jpeg", width: 3000, height: 4000, ...o }] });
const md = (lic, extra = {}) => ({ LicenseShortName: { value: lic }, ...extra });
const picked = S._commonsPick({ query: { pages: {
  1: ii({ thumburl: "https://u/a.jpg", descriptionurl: "https://c/a", extmetadata: md("CC BY-SA 4.0", { Artist: { value: '<a href="x">Jane &amp; Co</a>' } }) }),
  2: ii({ width: 4000, height: 3000, thumburl: "https://u/b.jpg", extmetadata: md("Public domain", { Artist: { value: "Bob" } }) }),
  3: ii({ thumburl: "https://u/c.jpg", extmetadata: md("Copyrighted free use") }),
  4: ii({ mime: "image/png", thumburl: "https://u/d.png", extmetadata: md("CC0") }),
  5: ii({ thumburl: "https://u/e.jpg", extmetadata: md("CC BY 2.0", { DateTimeOriginal: { value: "1925" } }) }),
  6: ii({ width: 800, height: 600, thumburl: "https://u/f.jpg", extmetadata: md("CC0") }),
} } });
assert.deepStrictEqual(picked.map((p) => [p.url, p.by, p.lic]), [["https://u/a.jpg", "Jane & Co", "CC BY-SA 4.0"], ["https://u/b.jpg", "Bob", "Public domain"]]);

(async () => {
  let n = 0;
  const wiki = async (q) => picked.map((p) => ({ ...p, url: `${p.url}?${q}${n++}` }));
  // 3) Pexels 키가 없으면 위키미디어 사진으로 채우고, 출처를 적어요
  let r = await S._getPhotos(row, async () => { throw new Error("Pexels 키가 없어요"); }, 4, wiki);
  assert.strictEqual(r.photos.length, 4); assert.strictEqual(r.src, "commons"); assert.strictEqual(r.err, "Pexels 키가 없어요");
  const cr = S._credits(r.photos);
  assert(cr.short.includes("Wikimedia Commons") && cr.long.includes("CC BY-SA 4.0 · https://c/a"), JSON.stringify(cr));
  // 4) Pexels 가 되면 Pexels 만
  r = await S._getPhotos(row, async (q) => [1, 2, 3, 4, 5].map((i) => ({ url: `https://px/${q}/${i}`, by: "P" + i })), 4, wiki);
  assert.strictEqual(r.src, "pexels"); assert.strictEqual(r.photos.length, 4);
  // 5) Pexels 가 모자라면 위키미디어로 채워요
  r = await S._getPhotos(row, async () => [{ url: "https://px/1", by: "P1" }], 4, wiki);
  assert.strictEqual(r.src, "both"); assert.strictEqual(r.photos.length, 4);
  // 6) 둘 다 안 되면 사진 없이, 두 이유를 다 돌려줘요
  r = await S._getPhotos(row, undefined, 4, async () => { throw new Error("검색 오류 503"); });
  assert.strictEqual(r.photos.length, 0); assert(r.err && r.cerr === "검색 오류 503");
  console.log("ALL OK");
})().catch((e) => { console.error(e); process.exit(1); });
