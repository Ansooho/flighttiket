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

// 1-3) 일본 출발(한국행) 영상은 일본 시청자용: 일본어 화면·자막·나레이션, 엔화 환산(근거 표시), 한국 도시 사진
const jrow = { dep: "FUK", arr: "ICN", dn: "후쿠오카", an: "인천", nights: 2, dep_date: "2027-01-16", ret_date: "2027-01-18", dwk: "토", rwk: "월",
  price: 98000, out_flight: "7C1401", in_flight: "7C1402", scanned_at: "2026-12-16T09:00:00", ok: true,
  peers: [140000, 150000, 160000], jpy: { rate: 0.1057, date: "2026-12-16", src: "欧州中央銀行" } };
const J = S._info(jrow, { abs: 12000, up: false });
assert.strictEqual(J.ja, true); assert.strictEqual(S._info(row, null).ja, false);
assert.strictEqual(J.an, "ソウル"); assert.strictEqual(J.dn, "福岡"); assert.strictEqual(J.unit, "円");
assert.strictEqual(J.price, "10,360"); assert.strictEqual(J.m(12000), "1,270円"); // 98,000원 x 0.1057 = 10,358.6 -> 10엔 단위
assert.strictEqual(J.od, "01.16(土)"); assert.strictEqual(J.fo, "チェジュ航空 7C1401");
assert(J.fx.includes("₩98,000") && J.fx.includes("1円=9.46ウォン") && J.fx.includes("12.16 欧州中央銀行"), J.fx);
const jt = S._script(jrow, J);
assert(jt[0].startsWith("ソウル往復が、 約10,360円？") && jt[0].includes("前回より 約1,270円 値下がり"), jt[0]);
assert(jt[2].includes("チェジュ航空の 直行便で") && jt[2].includes("1月16日 土曜日") && jt[2].includes("週末旅行"), jt[2]);
assert(jt[3].includes("ミョンドン"), jt[3]); assert(jt[4].includes("スカイスキャナー") && jt[4].includes("チャンネル登録"), jt[4]);
assert(jt.every((t) => !/[가-힣]/.test(t)), "일본어 나레이션에 한글이 섞임: " + jt.join(" / "));
assert(S._desc(jrow, J).some((l) => l.includes("お得") && l.includes("円")), S._desc(jrow, J));
calls.length = 0;
for (let t = 0; t < S.COVER + 19; t += 0.25) S._draw(ctx, jrow, J, t, J.scenes.map(() => 3.8), { photos: [{ img }], caps: [] });
for (const want of ["ソウル", "福岡発 ✈", "往復総額", "10,360", "円", "この価格、安いの？", "今回の特価", "行き", "帰り", "2泊3日",
  "スカイスキャナーで チェック ›", "チャンネル登録で 毎日 韓国行きセール", "✈ 韓国行き 格安航空券", "ソウル 往復 10,360円"]) assert(calls.includes(want), "일본어 장면에 없음: " + want);
const jdrawn = calls.filter((x) => /[가-힣]/.test(x) && !x.startsWith("Photos"));
assert.deepStrictEqual(jdrawn, [], "일본어 영상 화면에 한글이 있음");
calls.length = 0; S._draw(ctx, jrow, J, 0, J.scenes.map(() => 3.8), { photos: [{ img }], caps: [] });
for (const want of ["福岡発 往復 ✈", "ソウル", "10,360", "01.16(土) ~ 01.18(月) · 2泊3日"]) assert(calls.includes(want), "일본어 표지에 없음: " + want);
// 자막: 일본어 문장 부호로 문장을 나눠요
const jc = S._caps("ソウル往復が、 約10,360円？ 今 この価格です！ 直行便で、 出発。", null, 6);
assert.deepStrictEqual(jc.map((k) => k.ws.map((w) => w.w).join("")), ["ソウル往復が、約10,360円？", "今この価格です！", "直行便で、出発。"]);
// 환율을 못 받으면 원화 그대로 (ウォン)
const J0 = S._info({ ...jrow, jpy: null }, null);
assert.strictEqual(J0.unit, "ウォン"); assert.strictEqual(J0.price, "98,000"); assert.strictEqual(J0.fx, "");
assert(S._script({ ...jrow, jpy: null }, J0)[0].includes("98,000ウォン？"));
// 목소리: 한국어 무료 목소리는 일본어 목소리로, ElevenLabs 는 그대로
assert.strictEqual(S._jaVoice(""), "edge:ja-JP-NanamiNeural"); assert.strictEqual(S._jaVoice("edge:ko-KR-SunHiNeural"), "edge:ja-JP-NanamiNeural");
assert.strictEqual(S._jaVoice("edge:ko-KR-InJoonNeural"), "edge:ja-JP-KeitaNeural"); assert.strictEqual(S._jaVoice("xi:abcdefghij12"), "xi:abcdefghij12");
// 사진 출처도 일본어
assert(S._credits([{ src: "pexels", by: "A" }], true).long.startsWith("写真: A / Pexels"));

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
  // 8) 환율: 유럽중앙은행 기준율을 먼저, 이상한 값은 버리고, 다 안 되면 null
  let urls = [];
  let fx = await S._jpyRate(async (u) => { urls.push(u); return { ok: true, json: async () => ({ date: "2026-12-16", base: "KRW", quote: "JPY", rate: 0.1057 }) }; });
  assert.deepStrictEqual([fx.rate, fx.date, fx.src], [0.1057, "2026-12-16", "欧州中央銀行"]); assert(urls[0].includes("providers=ecb"), urls[0]);
  // 일본어 유튜브 제목·설명 (스카이스캐너 링크, 엔화는 목안이라고 적어요)
  window.BOARD = { skyscannerLink: (d, a, o, b) => `https://www.skyscanner.jp/transport/flights/${d.toLowerCase()}/${a.toLowerCase()}/x/`, naverLink: () => "https://flight.naver.com/x" };
  el("yt-priv").value = "private";
  const jm = T._meta({ ...jrow, descExtra: ["便名: 行き X"] }).snippet;
  assert(jm.title.startsWith("福岡→ソウル 往復 10,360円～") && jm.title.includes("2泊3日"), jm.title);
  assert(jm.description.includes("約10,360円（₩98,000）") && jm.description.includes("為替レート") && jm.description.includes("skyscanner.jp/transport/flights/fuk/icn"), jm.description);
  assert(!/[가-힣]/.test(jm.title + jm.description), "일본어 설명에 한글: " + jm.description);
  assert.strictEqual(jm.defaultLanguage, "ja"); assert.strictEqual(jm.defaultAudioLanguage, "ja"); assert(jm.tags.includes("韓国旅行"));
  const km = T._meta(row).snippet; assert.strictEqual(km.defaultLanguage, "ko"); assert(km.title.startsWith("인천→오사카 왕복 198,000원"), km.title);
  urls = []; global.fetch = undefined;

  // 유튜브에 올린 기록 (UPLOADS): 자동·PC·폰 기록을 합치고, 예전 이 브라우저 기록은 옮겨요
  const U = window.UPLOADS, mem = {};
  global.localStorage = { getItem: (k) => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); } };
  mem.yt_uploads = JSON.stringify([{ key: "ICN|FUK|2027-02-01|2027-02-03", id: "OLD1", price: 90000, ret: "2099-02-03", at: "2026-12-10T01:00:00Z" }]);
  const saved = [];
  const far = [{ video_id: "AUTO1", dep: "ICN", arr: "KIX", dep_date: "2027-01-15", ret_date: "2027-01-18", nights: 3, price: 198000, how: "auto", uploaded_at: "2026-12-18T05:30:00+09:00" }];
  let changes = 0; U.onChange(() => changes++);
  await U.use({ how: "pc", load: async () => ({ uploads: far, note: "" }), save: async (e) => saved.push(e) });
  assert(changes >= 1);
  assert.deepStrictEqual(saved.map((e) => [e.video_id, e.how, e.dep, e.ret_date]), [["OLD1", "pc", "ICN", "2027-02-03"]]); // 예전 기록을 옮김
  const hit = U.find(row); // row: ICN→KIX 2027-01-15~01-18 198,000원
  assert.strictEqual(hit.video_id, "AUTO1"); assert.strictEqual(hit.same, true);
  assert(U.label(hit).startsWith("✅ 유튜브 올림 · ") && U.label(hit).includes("자동"), U.label(hit));
  assert.strictEqual(U.find({ dep: "ICN", arr: "KIX", dep_date: "2027-01-15", nights: 3, price: 150000 }).same, false); // ret 은 nights 로 계산
  assert.strictEqual(U.find({ dep: "ICN", arr: "KIX", dep_date: "2027-01-16", nights: 3, price: 198000 }), null);
  let asked = ""; assert.strictEqual(U.confirmAgain(row, (m) => { asked = m; return false; }), false);
  assert(asked.includes("자동 업로드로") && asked.includes("이미 올렸어요"), asked);
  assert.strictEqual(U.confirmAgain({ ...row, dep_date: "2030-01-01" }, () => { throw new Error("묻지 말아야 해요"); }), true);
  await U.add({ ...row, dep_date: "2027-03-01", ret_date: "2027-03-04" }, { id: "NEW1", status: { privacyStatus: "public" } });
  assert.strictEqual(saved.pop().video_id, "NEW1");
  assert(JSON.parse(mem.yt_uploads).some((u) => u.id === "NEW1")); // 이 브라우저에도 남겨요
  assert.strictEqual(U.find({ ...row, dep_date: "2027-03-01", ret_date: "2027-03-04" }).how, "pc");
  console.log("ALL OK");
})().catch((e) => { console.error(e); process.exit(1); });
