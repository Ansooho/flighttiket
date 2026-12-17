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
const img = { width: 1200, height: 1800 };

// 0) 같은 노선 다른 날짜 가격으로 비교 장면을 만들어요
const mkRows = (ps, nights = 3) => ps.map((price, i) => ({ dep: "ICN", arr: "KIX", nights, dep_date: `2099-02-${String(i + 1).padStart(2, "0")}`, price }));
row.peers = S.peersOf([...mkRows([250000, 260000, 270000]), { dep: "ICN", arr: "KIX", nights: 3, dep_date: "2027-01-15", price: 198000 },
  { dep: "ICN", arr: "FUK", nights: 3, dep_date: "2099-02-01", price: 90000 }, { dep: "ICN", arr: "KIX", nights: 3, dep_date: "2000-01-01", price: 1 }], row);
assert.deepStrictEqual(row.peers, [250000, 260000, 270000]); // 같은 날짜·다른 노선·지난 날짜는 빼요
const I = S._info(row, { abs: 12000, up: false });
assert.deepStrictEqual(I.scenes, ["hook", "compare", "dates", "spots", "end"]);
assert.deepStrictEqual(I.vs, { avg: 260000, save: 62000, pct: 24, n: 3, best: true });
assert.strictEqual(I.fo, "제주항공 7C1301");
const texts = S._script(row, I);
assert.strictEqual(texts.length, 5); assert(texts.every((t) => typeof t === "string" && t.length > 5), texts);
assert(texts[1].includes("26만 원") && texts[1].includes("6만 2천 원") && texts[1].includes("4개 날짜 중에 제일 싸요"), texts[1]);
assert(texts[2].startsWith("제주항공 직항으로"), texts[2]);
assert(texts[3].includes("도톤보리"), texts[3]); assert(texts[4].includes("구독"), texts[4]);
assert(S._desc(row, I).some((l) => l.includes("62,000원(24%)")), S._desc(row, I));
// 비교할 날짜가 적거나 별로 안 싸면 비교 장면을 빼고, 볼거리가 없는 도시는 볼거리 장면을 빼요
assert.deepStrictEqual(S._info({ ...row, peers: [250000, 260000] }, null).scenes, ["hook", "dates", "spots", "end"]);
assert.deepStrictEqual(S._info({ ...row, peers: [200000, 201000, 199000] }, null).scenes, ["hook", "dates", "spots", "end"]);
assert.deepStrictEqual(S._info({ ...row, arr: "XXX", peers: [] }, null).scenes, ["hook", "dates", "end"]);
// 같은 숙박 수가 3개 미만이면 숙박 수와 상관없이 비교
assert.strictEqual(S.peersOf([...mkRows([300000, 310000]), ...mkRows([320000], 2)], row).length, 3);
const durs = I.scenes.map(() => 3.8);

// 1) 첫 화면(표지)에는 도시·가격·날짜가 처음부터 다 그려져요
calls.length = 0; S._draw(ctx, row, I, 0, durs, { photos: [{ img }], caps: [] });
for (const want of ["오사카", "198,000", "왕복 총액", "01.15(금) ~ 01.18(월) · 3박4일", "▼ 12,000원 내림", "다른 날짜 평균보다 62,000원 싸요"]) assert(calls.includes(want), "표지에 없음: " + want);
// 사진이 없어도 표지는 그려져요, 모든 시각에서 오류 없이 그려져요
S._draw(ctx, row, I, 0, durs, { photos: [] });
calls.length = 0;
for (let t = 0; t < S.COVER + 19; t += 0.25) S._draw(ctx, row, I, t, durs, { photos: [{ img }, { img }], caps: [], credit: "Photos · x" });
for (const want of ["이번 특가", "▼ 62,000원 (24%) 싸요", "제주항공 7C1302", "유니버설 스튜디오 재팬", "구독하고 매일 일본 특가 받기"]) assert(calls.includes(want), "장면에 없음: " + want);

// 1-1) 가운데 장면(유튜브가 썸네일로 고르는 곳)에는 도시·가격·날짜 띠가 처음부터 다 보여요
assert.deepStrictEqual(I.scenes, ["hook", "compare", "dates", "spots", "end"]);
assert.deepStrictEqual(S._midScenes(durs, I), [1, 2, 3]); // 비교·일정·볼거리
const band = ["오사카 왕복 198,000원", "01.15(금) ~ 01.18(월) · 3박4일"];
const mid = S.COVER + durs.reduce((a, b) => a + b, 0) / 2;
for (const t of [mid, S.COVER + 3.8 + 0.3, S.COVER + 3.8 * 4 - 0.05]) { // 장면 시작 직후·끝 직전에도
  calls.length = 0; S._draw(ctx, row, I, t, durs, { photos: [{ img }], caps: [] });
  for (const want of band) assert(calls.includes(want), `${t}초에 띠 없음: ` + want);
}
for (const t of [S.COVER + 1, S.COVER + 3.8 * 4 + 1]) { // 훅·마무리에는 없어요
  calls.length = 0; S._draw(ctx, row, I, t, durs, { photos: [{ img }], caps: [] });
  assert(!calls.includes(band[0]), `${t}초(훅·마무리)에 띠가 있음`);
}
// 짧은 영상(훅·일정·마무리)도 가운데 일정 장면에 띠가 있어요
assert.deepStrictEqual(S._midScenes([3.4, 3.6, 3.8], { scenes: ["hook", "dates", "end"] }), [1]);

// 1-2) 자막은 한 문장씩: 문장 중간에서 끊지 않고, 길면 줄을 나눠 한 화면에 다 보여요
const caps = S._caps("오사카 왕복이 19만 8천 원? 같은 노선 다른 날짜는 평균 26만 원인데, 이 날짜는 6만 2천 원 더 싸요.", null, 6);
assert.deepStrictEqual(caps.map((k) => k.ws.map((w) => w.w).join(" ")), ["오사카 왕복이 19만 8천 원?", "같은 노선 다른 날짜는 평균 26만 원인데, 이 날짜는 6만 2천 원 더 싸요."]);
calls.length = 0; S._caption(ctx, caps, caps[1].s + 0.1);
for (const w of caps[1].ws) assert.strictEqual(calls.filter((x) => x === w.w).length >= 1, true, "자막에 단어가 빠짐: " + w.w);
assert(!calls.includes("오사카"), "다른 문장이 같이 보임");
// 짧으면 한 줄, 길면 두 줄로 나누고 글자가 940px 안에 들어가요, 쉼표 뒤에서 끊는 걸 좋아해요
let L = S._capLines([200, 200], 20); assert.strictEqual(L.rows.length, 1); assert.strictEqual(L.size, 76);
const eight = Array(8).fill(200); L = S._capLines(eight, 20);
assert.strictEqual(L.rows.length, 2); assert(L.size >= 46 && Math.max(...L.rows.map(([a, b]) => (200 * (b - a) + 20 * (b - a - 1)) * L.size / 76)) <= 940 + 1e-6);
const withComma = Object.assign(Array(8).fill(200), { comma: [false, false, true, false, false, false, false, false] });
assert.deepStrictEqual(S._capLines(withComma, 20).rows, [[0, 3], [3, 8]]);
L = S._capLines(Array(24).fill(200), 20); assert.strictEqual(L.rows.length, 3); assert(L.size <= 60);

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
  // 7) 썸네일은 유튜브 처리가 끝난 뒤에 올려요 (쇼츠는 처리 전에 올리면 적용이 안 될 수 있어요)
  const T = window.YT; Object.assign(T._thumbWait, { every: 0, blind: 0, tries: 5 });
  let states = [], xs = [], fetched = 0;
  global.fetch = async () => { fetched++; const st = states.shift(); return st === 403 ? { ok: false, status: 403 } : { ok: true, status: 200, json: async () => ({ items: [{ processingDetails: { processingStatus: st } }] }) }; };
  global.XMLHttpRequest = class { open(m, u) { this.u = u; } setRequestHeader() {} getResponseHeader() { return null; }
    send() { const r = xs.shift(); this.status = r.status; this.responseText = r.body || ""; xs.sent = (xs.sent || 0) + 1; setTimeout(() => this.onload(), 0); } };
  const shows = [];
  states = ["processing", "processing", "succeeded"]; xs = [{ status: 200 }];
  let t = await T._thumb("tok", "vid1", { size: 1 }, (m) => shows.push(m));
  assert(t.startsWith("표지 사진도 썸네일로 올렸어요"), t); assert.strictEqual(fetched, 3); assert.strictEqual(xs.sent, 1);
  assert(shows.some((m) => m.includes("이 창을 닫지 마세요")), JSON.stringify(shows));
  // 처리 상태를 볼 권한이 없으면 잠깐 기다렸다가 올리고, 유튜브가 거절하면 이유와 안내를 보여요
  states = [403]; xs = [{ status: 403, body: JSON.stringify({ error: { errors: [{ reason: "forbidden" }] } }) }];
  t = await T._thumb("tok", "vid2", { size: 1 });
  assert(t.includes("못 올렸어요 · forbidden") && t.includes("YouTube 스튜디오"), t);
  // 처리가 실패하면 썸네일을 올리지 않아요
  states = ["failed"]; xs = []; xs.sent = 0;
  t = await T._thumb("tok", "vid3", { size: 1 });
  assert(t.includes("처리를 끝내지 못했어요") && xs.sent === 0, t);
  console.log("ALL OK");
})().catch((e) => { console.error(e); process.exit(1); });
