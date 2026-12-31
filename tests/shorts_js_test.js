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

// 0) 같은 노선 다른 날짜 가격으로 가격 비교 이야기를 만들어요
const AT = "2026-12-16T09:00:00";
const mkRows = (ps, nights = 3) => ps.map((price, i) => ({ dep: "ICN", arr: "KIX", nights, dep_date: `2099-02-${String(i + 1).padStart(2, "0")}`, price, scanned_at: AT }));
const raw = [...mkRows([250000, 260000, 270000]), { dep: "ICN", arr: "KIX", nights: 3, dep_date: "2027-01-15", price: 198000, scanned_at: AT },
  { dep: "ICN", arr: "FUK", nights: 3, dep_date: "2099-02-01", price: 90000, scanned_at: AT }, { dep: "ICN", arr: "KIX", nights: 3, dep_date: "2000-01-01", price: 1, scanned_at: AT },
  { dep: "ICN", arr: "KIX", nights: 3, dep_date: "2099-02-09", price: 900000, scanned_at: "2026-11-20T09:00:00" }];
row.peers = S.peersOf(raw, row);
assert.deepStrictEqual(row.peers.map((x) => [x.d, x.p]), [["2099-02-01", 250000], ["2099-02-02", 260000], ["2099-02-03", 270000]]); // 같은 날짜·다른 노선·지난 날짜·오래된 검색은 빼요
const I = S._info(row, { abs: 12000, up: false });
assert.deepStrictEqual(I.scenes, ["hook", "compare", "compare2", "dates", "end"]);
assert.deepStrictEqual([I.cmp[0].key, I.cmp[0].val, I.cmp[0].save, I.cmp[0].pct], ["avg", 260000, 62000, 24]);
assert.strictEqual(I.cmp[1].key, "rank"); assert(I.cmp[1].best);
assert.strictEqual(I.fo, "제주항공 7C1301");
const texts = S._script(row, I);
assert.strictEqual(texts.length, 5); assert(texts.every((t) => typeof t === "string" && t.length > 5), texts);
assert(texts[0].includes("19만 8천 원") && texts[0].includes("24퍼센트"), texts[0]);
assert(texts[1].includes("26만 원") && texts[1].includes("6만 2천 원") && texts[1].includes("12만 4천 원"), texts[1]);
assert(texts[2].includes("4개 날짜") && texts[2].includes("제일 저렴해요") && texts[2].includes("5만 2천 원"), texts[2]);
assert(texts[3].startsWith("제주항공 직항으로"), texts[3]); assert(texts[4].includes("구독"), texts[4]);
assert(!texts.join(" ").includes("도톤보리"), "가격 비교 영상에 도시 소개가 있음");
assert(S._desc(row, I).some((l) => l.includes("62,000원(24%)")), S._desc(row, I));
// 비교할 날짜가 3개보다 적으면 여행지 이야기로, 볼거리가 없는 도시는 볼거리 장면을 빼요
assert.deepStrictEqual(S._info({ ...row, peers: row.peers.slice(0, 2) }, null).scenes, ["hook", "dates", "spots", "end"]);
assert.deepStrictEqual(S._info({ ...row, arr: "XXX", peers: [] }, null).scenes, ["hook", "dates", "end"]);
// 검색하는 일본 공항(settings.example.json)은 모두 도시 이야기 다섯 가지와 일본어 이름이 있고, 폰 대시보드에도 있어요
{
  const root = require("path").join(__dirname, ".."), cities = JSON.parse(fs.readFileSync(root + "/settings.example.json", "utf8")).japan_airports;
  const dash = fs.readFileSync(root + "/japan/index.html", "utf8");
  assert.strictEqual(Object.keys(cities).length, 19);
  for (const [arr, name] of Object.entries(cities)) {
    const an = name.split("(")[0];
    for (const topic of ["deal", "food", "course", "near", "tips"]) {
      const i = S._info({ ...row, arr, an, topic, peers: [] }, null);
      assert(i.spots && i.spots.length === 3 && i.spots.every(Boolean), arr + topic);
      assert(S._script({ ...row, arr, an, topic, peers: [] }, i).join(" ").includes(i.spots[0]), arr + topic);
    }
    const jp = S._info({ ...row, dep: arr, dn: an, arr: "ICN", an: "인천", peers: [] }, null);
    assert(jp.ja && !/[가-힣]/.test(jp.dn), arr + " 일본어 이름 없음");
    assert(dash.includes(`${arr}:"${name}"`), arr + " 가 폰 대시보드에 없음");
  }
}
// 같은 숙박 수가 3개 미만이면 숙박 수와 상관없이, 날짜마다 가장 싼 것 하나씩
assert.deepStrictEqual(S.peersOf([...mkRows([300000, 310000]), ...mkRows([320000, 290000, 280000], 2)], row).map((x) => x.p), [300000, 290000, 280000]);
{ // 이야기마다 숫자가 맞는지: 1/15(금) 출발 198,000원
  const P = (d, p) => ({ d, n: 3, p, at: "2026-12-16" });
  const peers = [P("2027-01-12", 240000), P("2027-01-13", 210000), P("2027-01-16", 280000), P("2027-01-17", 260000), P("2027-02-05", 412000)];
  const at = (topic, r = {}) => S._info({ ...row, peers, topic, ...r }, null).cmp[0];
  assert.deepStrictEqual([at("high").val, at("high").save], [412000, 214000]);
  assert(at("high").says[0].includes("2월 5일에 떠나면 41만 2천 원"), at("high").says[0]);
  assert.deepStrictEqual(at("close").all.map((x) => x.d), ["2027-01-12", "2027-01-13", "2027-01-15", "2027-01-16", "2027-01-17"]);
  assert.strictEqual(at("close").save, 12000); assert(at("close").says[0].includes("21만 원에서 28만 원"), at("close").says[0]);
  assert.strictEqual(at("week").val, 317000); // 금·토·일 출발(1/16, 1/17, 2/5) 평균
  assert(at("week").says[0].startsWith("다른 금토일") && at("week", { dep_date: "2027-01-14", dwk: "목" }).says[0].includes("평일에 떠나는"));
  assert(new Set(["high", "close", "week"].map((k) => S._script({ ...row, peers, topic: k }, S._info({ ...row, peers, topic: k }, null))[0])).size === 3);
  // 두 번째로 싸면 두 번째라고, 제일 싼 날도 같이 말해요
  const two = at("rank", { price: 215000 }); assert(two.good && !two.best && two.says[0].includes("2번째로") && two.says[0].includes("1월 13일, 21만 원"), two.says[0]);
  // 싼 편이 아니면 싸다고 하지 않아요 (더 비싼 날이 하나 있어도)
  const bad = { ...row, peers: [...peers.slice(0, 4), P("2027-02-05", 330000)], price: 300000 };
  for (let turn = 0; turn < 10; turn++) for (const b of [bad, { ...bad, arr: "KIX", topic: "avg" }]) {
    const i = S._info({ ...b, turn }, null), t = S._script({ ...b, turn }, i).join(" ");
    assert.deepStrictEqual(i.scenes, ["hook", "compare", "dates", "end"]); assert.strictEqual(i.claim, ""); assert(!i.cmp[0].good);
    assert(t.includes("1월 13일, 21만 원") && t.includes("9만 원 비싸니") && !/싸요|저렴해요|아껴|최저가/.test(t), t);
  }
}
const durs = I.scenes.map(() => 3.8);

// 1) 첫 화면(표지)에는 도시·가격·날짜가 처음부터 다 그려져요
calls.length = 0; S._draw(ctx, row, I, 0, durs, { photos: [{ img }], caps: [] });
for (const want of ["인천 → 오사카 왕복 ✈", "198,000", "왕복 총액", "01.15(금) ~ 01.18(월) · 3박4일", "▼ 12,000원 내림", "다른 날짜 평균보다 62,000원 저렴해요"]) assert(calls.includes(want), "표지에 없음: " + want);
// 1-0) 첫 1초(표지 → 훅): 노선과 진짜 가격이 매 순간 크게 보이고, 부풀린 가격이나 하얀 번쩍임으로 가려지지 않아요
let flashes = 0;
ctx.fillRect = () => { if (String(ctx.fillStyle).startsWith("rgba(255,255,255")) flashes++; };
for (let t = 0; t <= S.COVER + 1.6; t += 0.05) {
  calls.length = 0; S._draw(ctx, row, I, t, durs, { photos: [{ img }], caps: [] });
  for (const want of ["인천 → 오사카 왕복 ✈", "198,000", "01.15(금) ~ 01.18(월) · 3박4일"]) assert(calls.includes(want), `${t.toFixed(2)}초에 없음: ` + want);
  const prices = calls.filter((x) => /^\d{1,3}(,\d{3})+$/.test(x));
  assert.deepStrictEqual([...new Set(prices)], ["198,000"], `${t.toFixed(2)}초에 다른 가격이 보임: ` + prices);
}
assert.strictEqual(flashes, 0, "표지 → 훅 사이에 하얗게 번쩍여요");
calls.length = 0; S._draw(ctx, row, I, S.COVER + durs[0] + 0.05, durs, { photos: [{ img }], caps: [] }); // 다음 장면부터는 그대로 번쩍
assert(flashes > 0, "장면 전환 번쩍임이 사라졌어요");
delete ctx.fillRect;
S._draw(ctx, row, I, 0, durs, { photos: [] });
calls.length = 0;
for (let t = 0; t < S.COVER + 19; t += 0.25) S._draw(ctx, row, I, t, durs, { photos: [{ img }, { img }], caps: [], credit: "Photos · x" });
for (const want of ["이 날짜", "다른 날짜 평균", "▼ 62,000원 (24%) 저렴해요", "4개 날짜 중 최저가!", "제주항공 7C1302", "구독하고 매일 일본 특가 받기"]) assert(calls.includes(want), "장면에 없음: " + want);

// 1-0-1) 출발·도착 시각이 있으면 일정 장면과 설명란에 나오고, 없으면(예전 결과) 편명만 나와요
for (const [base, out, inn, wants, desc] of [
  [row, "7C1301 07:05-08:55", "7C1302 23:10-00:40+1", ["07:05 출발 → 08:55 도착", "23:10 출발 → 다음 날 00:40 도착", "제주항공 7C1301"], "제주항공 7C1301 (07:05 출발 → 08:55 도착)"],
  [{ ...row, dep: "FUK", arr: "ICN", dn: "후쿠오카", an: "인천" }, "7C1401 07:05-08:55", "7C1402 23:10-00:40+1", ["07:05発 → 08:55着", "23:10発 → 翌00:40着", "チェジュ航空 7C1401"], "チェジュ航空 7C1401 (07:05発 → 08:55着)"],
]) {
  const tr = { ...base, out_flight: out, in_flight: inn }, TI = S._info(tr, null), k = TI.scenes.indexOf("dates");
  calls.length = 0; S._draw(ctx, tr, TI, S.COVER + 3.8 * k + 2, TI.scenes.map(() => 3.8), { photos: [{ img }], caps: [] });
  for (const want of wants) assert(calls.includes(want), "일정 장면에 없음: " + want);
  assert(S._desc(tr, TI).some((l) => l.includes(desc)), S._desc(tr, TI));
}
assert.strictEqual(I.to, ""); assert(S._desc(row, I).some((l) => l === "편명: 가는 편 제주항공 7C1301 · 오는 편 제주항공 7C1302"), S._desc(row, I));

// 1-0-1) 출발·도착 시각이 있으면 일정 장면과 설명란에 나오고, 없으면(예전 결과) 편명만 나와요
for (const [base, out, inn, wants, desc] of [
  [row, "7C1301 07:05-08:55", "7C1302 23:10-00:40+1", ["07:05 출발 → 08:55 도착", "23:10 출발 → 다음 날 00:40 도착", "제주항공 7C1301"], "제주항공 7C1301 (07:05 출발 → 08:55 도착)"],
  [{ ...row, dep: "FUK", arr: "ICN", dn: "후쿠오카", an: "인천" }, "7C1401 07:05-08:55", "7C1402 23:10-00:40+1", ["07:05発 → 08:55着", "23:10発 → 翌00:40着", "チェジュ航空 7C1401"], "チェジュ航空 7C1401 (07:05発 → 08:55着)"],
]) {
  const tr = { ...base, out_flight: out, in_flight: inn }, TI = S._info(tr, null), k = TI.scenes.indexOf("dates");
  calls.length = 0; S._draw(ctx, tr, TI, S.COVER + 3.8 * k + 2, TI.scenes.map(() => 3.8), { photos: [{ img }], caps: [] });
  for (const want of wants) assert(calls.includes(want), "일정 장면에 없음: " + want);
  assert(S._desc(tr, TI).some((l) => l.includes(desc)), S._desc(tr, TI));
}
assert.strictEqual(I.to, ""); assert(S._desc(row, I).some((l) => l === "편명: 가는 편 제주항공 7C1301 · 오는 편 제주항공 7C1302"), S._desc(row, I));

// 1-1) 가운데 장면(유튜브가 썸네일로 고르는 곳)에는 도시·가격·날짜 띠가 처음부터 다 보여요
assert.deepStrictEqual(S._midScenes(durs, I), [1, 2, 3]); // 비교·비교·일정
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
  peers: [140000, 150000, 160000].map((p, i) => ({ d: `2027-02-0${i + 1}`, n: 2, p, at: "2026-12-16" })), jpy: { rate: 0.1057, date: "2026-12-16", src: "欧州中央銀行" } };
const J = S._info(jrow, { abs: 12000, up: false });
assert.strictEqual(J.ja, true); assert.strictEqual(S._info(row, null).ja, false);
assert.strictEqual(J.an, "ソウル"); assert.strictEqual(J.dn, "福岡"); assert.strictEqual(J.unit, "円");
assert.strictEqual(J.price, "10,360"); assert.strictEqual(J.m(12000), "1,270円"); // 98,000원 x 0.1057 = 10,358.6 -> 10엔 단위
assert.strictEqual(J.od, "01.16(土)"); assert.strictEqual(J.fo, "チェジュ航空 7C1401");
assert(J.fx.includes("₩98,000") && J.fx.includes("1円=9.46ウォン") && J.fx.includes("12.16 欧州中央銀行"), J.fx);
const jt = S._script(jrow, J);
assert(jt[0].startsWith("ソウル往復 約10,360円！") && jt[0].includes("前回より 約1,270円 値下がり"), jt[0]);
assert(jt[1].includes("平均 約15,860円") && jt[2].includes("一番 安いです"), jt.join(" / "));
assert(jt[3].includes("チェジュ航空の 直行便で") && jt[3].includes("1月16日 土曜日") && jt[3].includes("週末旅行"), jt[3]); assert(jt[4].includes("スカイスキャナー") && jt[4].includes("チャンネル登録"), jt[4]);
assert(jt.every((t) => !/[가-힣]/.test(t)), "일본어 나레이션에 한글이 섞임: " + jt.join(" / "));
assert(S._desc(jrow, J).some((l) => l.includes("お得") && l.includes("円")), S._desc(jrow, J));
calls.length = 0;
for (let t = 0; t < S.COVER + 19; t += 0.25) S._draw(ctx, jrow, J, t, J.scenes.map(() => 3.8), { photos: [{ img }], caps: [] });
for (const want of ["福岡 → ソウル 往復 ✈", "往復総額", "10,360", "円", "この価格、安いの？", "この日程", "行き", "帰り", "2泊3日",
  "スカイスキャナーで チェック ›", "チャンネル登録で 毎日 韓国行きセール", "✈ 他の日程と 価格比較", "ソウル 往復 10,360円"]) assert(calls.includes(want), "일본어 장면에 없음: " + want);
const jdrawn = calls.filter((x) => /[가-힣]/.test(x) && !x.startsWith("Photos"));
assert.deepStrictEqual(jdrawn, [], "일본어 영상 화면에 한글이 있음");
calls.length = 0; S._draw(ctx, jrow, J, 0, J.scenes.map(() => 3.8), { photos: [{ img }], caps: [] });
for (const want of ["福岡 → ソウル 往復 ✈", "10,360", "01.16(土) ~ 01.18(月) · 2泊3日"]) assert(calls.includes(want), "일본어 표지에 없음: " + want);
// 자막: 일본어 문장 부호로 문장을 나눠요
const jc = S._caps("ソウル往復が、 約10,360円？ 今 この価格です！ 直行便で、 出発。", null, 6);
assert.deepStrictEqual(jc.map((k) => k.ws.map((w) => w.w).join("")), ["ソウル往復が、約10,360円？", "今この価格です！", "直行便で、出発。"]);
// 환율을 못 받으면 원화 그대로 (ウォン)
const J0 = S._info({ ...jrow, jpy: null }, null);
assert.strictEqual(J0.unit, "ウォン"); assert.strictEqual(J0.price, "98,000"); assert.strictEqual(J0.fx, "");
assert(S._script({ ...jrow, jpy: null }, J0)[0].includes("98,000ウォン！"));
// 목소리: 한국어 무료 목소리는 일본어 목소리로, ElevenLabs 는 그대로
for (const v of ["", "xi:ZYyPb36rFIFpnxQWM6MO"]) assert.strictEqual(S._jaVoice(v), "edge:ja-JP-NanamiNeural"); assert.strictEqual(S._jaVoice("edge:ko-KR-SunHiNeural"), "edge:ja-JP-NanamiNeural");
assert.strictEqual(S._jaVoice("edge:ko-KR-InJoonNeural"), "edge:ja-JP-KeitaNeural"); assert.strictEqual(S._jaVoice("xi:abcdefghij12"), "xi:abcdefghij12");
// 직접 입력 칸: ID, 주소, 목록의 이름을 모두 알아들어요
const RU = "xi:hWXqitL3DEOLD49pgNWR";
for (const t of ["hWXqitL3DEOLD49pgNWR", " Ruach ", "ruach", "Ruach · 한국어 여성 (ElevenLabs)", "Ruach - Emotional audiobook narrator", "https://elevenlabs.io/app/voice-library?voiceId=hWXqitL3DEOLD49pgNWR"]) assert.strictEqual(S._readVoice(t), RU, t);
assert.strictEqual(S._readVoice("Min-woo"), "xi:ZYyPb36rFIFpnxQWM6MO");
assert.strictEqual(S._readVoice("Anna Kim"), "xi:uyVNoMrnUku1dZyVEXwD");
for (const t of ["", "루아", "Ruac", "없는 목소리"]) assert.strictEqual(S._readVoice(t), "", t);
// 도시 사진에서 오토바이·경기 사진은 제목이나 분류로 걸러요 (일부러 찾을 때는 그대로)
const ph = (name, cats, rank) => ({ name, cats, rank });
const got = S._nearest([ph("File:Tokyo Tower and Honda bikes.jpg", "", 1), ph("File:DSC0012.jpg", "Racing motorcycles|Tokyo", 2), ph("File:Shibuya at night.jpg", "Taxis in Tokyo|Shibuya", 3)], "Shibuya crossing", 5);
assert.deepStrictEqual(got.map((p) => p.rank), [3]);
assert.strictEqual(S._nearest([ph("File:MotoGP Suzuka.jpg", "", 1)], "Shibuya crossing", 5).length, 0);
assert.strictEqual(S._nearest([ph("File:Kawasaki Motorcycle museum.jpg", "", 1)], "Kawasaki motorcycle museum", 5).length, 1);
// 사진 출처도 일본어
assert(S._credits([{ src: "pexels", by: "A" }], true).long.startsWith("写真: A / Pexels"));

// 1-4) 같은 도시라도 영상마다 다르게: 가격 비교 이야기 다섯 가지를 돌고, 색·배치·문장도 바뀌어요. 여행지 이야기는 직접 고르면 나와요
{
  const near = (b, ps) => ps.map(([k, p]) => { const d = new Date(b.dep_date + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + k); return { d: d.toISOString().slice(0, 10), n: b.nights, p, at: "2026-12-16" }; });
  const gaps = [[-3, 330000], [-2, 260000], [-1, 240000], [1, 280000], [2, 300000], [7, 350000], [14, 420000]];
  const krow = { ...row, peers: near(row, gaps) }, prow = { ...jrow, peers: near(jrow, gaps) }, angles = Object.keys(S._angles), cities = Object.keys(S._topics);
  const seenHook = new Set(), seenEnd = new Set(), full = new Set(), pairs = new Set();
  for (let turn = 0; turn < 10; turn++) for (const base of [krow, prow]) for (const topic of ["", ...cities]) for (const nights of topic ? [1, 3] : [2]) {
    const r = { ...base, nights, turn, topic }, i = S._info(r, null), say = S._script(r, i), ko = base === krow;
    assert.strictEqual(i.topic, topic || angles[turn % 5]);
    assert.strictEqual(i.scenes[0], "hook"); assert.strictEqual(i.scenes[i.scenes.length - 1], "end");
    assert(say.length === i.scenes.length && say.every((x) => x.length > 5 && !/undefined|null|NaN|\|/.test(x)), say.join(" / "));
    assert(say[0].includes(ko ? "19만 8천 원" : "約10,360円"), say[0]); // 어떤 주제든 첫 문장에 가격
    assert(!/\d{1,2}:\d{2}|\d시/.test(say.join(" ")), "나레이션이 시각을 읽음: " + say.join(" / "));
    if (!ko) assert(!/[가-힣]/.test(say.join("") + S._desc(r, i).join("") + i.badge + i.tagline), say.join(" / "));
    if (!topic) {
      assert(i.cmp[0].hooks.some((h) => say[0].startsWith(h)), "첫 문장이 가격 비교가 아님: " + say[0]);
      assert(i.cmp.length === 2 && i.cmp[0].kind !== i.cmp[1].kind && !i.scenes.includes("spots"), "비교 장면 두 개가 서로 달라야 해요");
      if (ko) { seenHook.add(say[0]); seenEnd.add(say[say.length - 1]); full.add(say.join()); pairs.add(i.cmp.map((v) => v.key).join()); }
    } else { // 말하는 세 가지의 시각을 자막에서 찾아요 (배경 사진이 말에 맞춰 바뀌게)
      const k = i.scenes.indexOf("spots"), st = S._spokenStarts(S._caps(say[k], null, 6), i.spots);
      assert(st && st.length === i.spots.length && st.every((x, j) => !j || x > st[j - 1]), say[k]);
      i.starts = st;
    }
    i.scenes.forEach((_, j) => { // 모든 장면이 그려지고, 첫 화면에는 늘 노선과 가격
      calls.length = 0; S._draw(ctx, r, i, j ? S.COVER + 3.8 * j + 3 : 0, i.scenes.map(() => 3.8), { photos: [{ img }], items: [{ img }, null, { img }], caps: [] });
      if (!j) assert(calls.includes(ko ? "198,000" : "10,360"), "표지에 가격 없음");
      assert(!calls.some((x) => /undefined|NaN/.test(x)), calls.join(" / "));
      if (!ko) assert(!calls.some((x) => /[가-힣]/.test(x)), "일본어 화면에 한글: " + calls.filter((x) => /[가-힣]/.test(x)));
    });
  }
  assert.strictEqual(seenHook.size, 10); assert.strictEqual(seenEnd.size, 4); assert.strictEqual(full.size, 10); assert.strictEqual(pairs.size, 5);
  assert(!angles.some((k) => cities.includes(k)), "주제 이름이 겹쳐요");
  // 도시마다 이야깃거리가 다 채워져 있어요
  for (const [c, st] of Object.entries(S._story)) for (const k of ["spots", "food", "course", "near", "tips"]) {
    assert([3, 6].includes(st[k].length), c + " " + k); st[k].forEach((x) => assert(/^[^|]+\|[A-Za-z0-9 :'-]+$/.test(x), c + " " + x));
    if (S.toKorea({ arr: c })) assert(!/[가-힣]/.test(st[k].join("")), c + " " + k);
  }
  // 주제를 직접 고르면 그 주제로, 모르는 도시는 특가 영상
  assert.strictEqual(S._info({ ...row, turn: 0, topic: "food" }, null).topic, "food");
  assert.deepStrictEqual(S._info({ ...row, arr: "XXX", turn: 1, peers: [] }, null).scenes, ["hook", "dates", "end"]);
  // 영상 번호: 서버가 알려 준 올린 수(made)만큼, 같은 브라우저에서 또 만들면 하나씩 늘어요
  const m = {}, keep = global.localStorage; global.localStorage = { getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); } };
  assert.deepStrictEqual([S._nextTurn({ arr: "KIX", made: 7 }), S._nextTurn({ arr: "KIX", made: 7 }), S._nextTurn({ arr: "KIX", made: 12 })], [7, 8, 12]);
  assert.strictEqual(S._nextTurn({ arr: "HND" }) + 1, S._nextTurn({ arr: "NRT" })); // 하네다·나리타는 같은 도시
  global.localStorage = keep;
}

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
  // 5-1) AI 그림(hooks.aiPhotos)이 있으면 먼저, 모자라면 Pexels 로 채우고, 실패하면 Pexels 만
  const px = async (q) => [1, 2, 3, 4, 5].map((i) => ({ url: `https://px/${q}/${i}`, by: "P" + i }));
  let aiArr = "";
  r = await S._getPhotos(row, px, 4, wiki, async (arr) => { aiArr = arr; return [1, 2, 3, 4, 5, 6].map((i) => ({ url: `/api/ai_photo/KIX/${i}.jpg`, by: "OpenAI" })); });
  assert.deepStrictEqual([aiArr, r.src, r.photos.length, r.photos.every((p) => p.src === "ai")], ["KIX", "ai", 4, true]);
  r = await S._getPhotos(row, px, 4, wiki, async () => [{ url: "/api/ai_photo/KIX/1.jpg", by: "OpenAI" }]);
  assert.deepStrictEqual([r.src, r.photos.length, r.kinds.sort()], ["both", 4, ["ai", "pexels"]]);
  let ac = S._credits(r.photos);
  assert(ac.ai && ac.short.includes("AI image") && ac.short.includes("Pexels: ") && !ac.short.includes("OpenAI,") && ac.long.includes("AI로 만든 이미지"), JSON.stringify(ac));
  assert(S._credits(r.photos, true).long.includes("AIで生成"));
  r = await S._getPhotos(row, px, 4, wiki, async () => { throw new Error("OpenAI 키가 없어요"); });
  assert.deepStrictEqual([r.src, r.photos.length, r.aerr], ["pexels", 4, "OpenAI 키가 없어요"]);
  assert(!S._credits(r.photos).ai);
  // 5-2) 직접 넣어 둔 사진(own)이 맨 먼저, 받은 순서 그대로. 모자라면 Pexels. AI 그림으로 보고 출처를 적어요
  r = await S._getPhotos(row, px, 4, wiki, null, [1, 2, 3, 4, 5].map((i) => ({ url: `https://s/own/${i}.png` })));
  assert.deepStrictEqual([r.src, r.photos.map((p) => p.url.slice(-5))], ["own", ["1.png", "2.png", "3.png", "4.png"]]);
  r = await S._getPhotos(row, px, 4, wiki, null, [{ url: "https://s/own/1.png" }]);
  assert.deepStrictEqual([r.src, r.kinds.sort()], ["both", ["own", "pexels"]]);
  assert(S._credits(r.photos).ai);
  // 6) 둘 다 안 되면 사진 없이, 두 이유를 다 돌려줘요
  r = await S._getPhotos(row, undefined, 4, async () => { throw new Error("검색 오류 503"); });
  assert.strictEqual(r.photos.length, 0); assert(r.err && r.cerr === "검색 오류 503");
  // 6-1) 주제별 사진: 이름에 맞는 사진을 자리마다 하나씩, 위키미디어가 안 되면 Pexels, 둘 다 안 되면 빈자리
  let it = await S._itemPhotos(["Takoyaki", "Kushikatsu", "none"], async (q) => (q === "Kushikatsu" ? [{ url: "https://px/k", by: "K" }] : []), async (q) => { if (q !== "Takoyaki") throw new Error("없음"); return picked; });
  assert.deepStrictEqual(it.map((p) => p && p.src), ["commons", "pexels", null]);
  // 6-1-1) 위키미디어 결과가 많아도 검색어에 가까운 것만, 역·건물 사진은 빼고 써요 (일부러 찾은 역 사진은 그대로)
  const hits = Array.from({ length: 40 }, (_, k) => ({ url: "https://c/" + (k + 1), by: "W", src: "commons", rank: k + 1, tall: k > 20, name: k === 1 ? "File:Suizenji Station.jpg" : k === 2 ? "File:Kumamoto office building.jpg" : "File:Castle.jpg" })).reverse();
  for (let k = 0; k < 20; k++) {
    r = await S._getPhotos({ ...row, arr: "KMJ" }, undefined, 5, async () => hits); const n = r.photos.map((p) => p.rank);
    assert(n.length === 5 && n.every((x) => x <= 14 && x !== 2 && x !== 3), String(n));
  }
  it = await S._itemPhotos(["Hakata Station"], undefined, async () => [hits.find((p) => p.rank === 2)]); assert.strictEqual(it[0].rank, 2);
  { // 순위 영상의 첫 화면은 정해 둔 풍경 사진에서만. "1위 먼저 공개"와 노선 하나짜리는 도시 사진
    const F = (fmt, b = row) => S._coverFiles({ ...b, top: [b, b, b], mix: { fmt } });
    assert(F("board").includes("080103 hakkai fuji.jpg") && F("quiz", jrow).includes("Gwanghwamun.JPG")); assert.deepStrictEqual([F("first"), S._coverFiles(row)], [[], []]);
    let asked = ""; const was = global.fetch, page = (n, k) => ii({ thumburl: "https://u/" + n, extmetadata: md("CC BY-SA 3.0", { Artist: { value: "A" + k } }) });
    global.fetch = async (u) => { asked = decodeURIComponent(String(u).replace(/\+/g, " ")); return { ok: true, json: async () => ({ query: { pages: { "-1": { title: "File:없는 파일", missing: "" }, 5: page("bad.jpg", 1), 6: page("fuji.jpg", 2) } } }) }; };
    for (let k = 0; k < 10; k++) { const c = await S._cover1(F("board"), S._commonsOnce); assert.strictEqual(c.url, "https://u/fuji.jpg"); assert(c.img); }
    assert(asked.includes("titles=File:080103 hakkai fuji.jpg|File:Chureito") && !asked.includes("gsrsearch"), asked); global.fetch = was;
    assert.strictEqual(await S._cover1(F("board"), async () => { throw new Error("429"); }), null); assert.strictEqual(await S._cover1([]), null);
  }
  // 6-2) 위키미디어 검색은 한 번에 하나씩, 거절되면 쉬었다 다시
  S._wiki.gap = 0; let now = 0, most = 0, tries = 0;
  const slow = async (q) => { now++; most = Math.max(most, now); await new Promise((ok) => setTimeout(ok, 1)); now--; if (q === "a" && ++tries < 3) throw new Error("429"); if (q === "bad") throw new Error("503"); return [q]; };
  const got = await Promise.allSettled(["a", "bad", "c"].map((q) => S._commonsSearch(q, slow)));
  assert.deepStrictEqual(got.map((x) => x.value ? x.value[0] : x.reason.message), ["a", "503", "c"]); assert.strictEqual(most, 1); assert.strictEqual(tries, 3);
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
  // 7-1) 올린 뒤 상태 확인: 처리가 끝날 때까지 상태를 읽고, 거부·처리 실패·비공개로 바뀜을 알려요 (PC 자동 업로드와 같은 기준)
  const vid = (status, proc) => ({ status, processingDetails: { processingStatus: proc } });
  let resp = [];
  global.fetch = async (u) => { const r = resp.shift(); return r === 403 ? { ok: false, status: 403 } : { ok: true, status: 200, json: async () => ({ items: [r] }) }; };
  resp = [vid({ uploadStatus: "uploaded", privacyStatus: "public" }, "processing"), vid({ uploadStatus: "processed", privacyStatus: "public" }, "succeeded")];
  let w = await T._wait("tok", "v1", () => {});
  assert.strictEqual(w.r, "ok"); let vd = T._verdict(w, "public");
  assert(!vd.bad && vd.text.includes("공개로 잘 올라갔어요"), vd.text);
  resp = [vid({ uploadStatus: "processed", privacyStatus: "private" }, "succeeded")];
  vd = T._verdict(await T._wait("tok", "v2", () => {}), "public");
  assert(vd.bad && vd.text.includes("비공개로 바꿨어요") && vd.text.includes("YouTube 스튜디오"), vd.text);
  assert(!T._verdict({ r: "ok", st: { privacy: "private", processing: "succeeded" } }, "private").bad, "비공개로 올린 건 문제가 아니에요");
  resp = [vid({ uploadStatus: "rejected", rejectionReason: "duplicate", privacyStatus: "public" }, "processing")];
  w = await T._wait("tok", "v3", () => {}); assert.strictEqual(w.r, "bad");
  vd = T._verdict(w, "public"); assert(vd.bad && vd.text.includes("거부했어요 (duplicate)"), vd.text);
  resp = [vid({ uploadStatus: "uploaded" }, "failed")];
  vd = T._verdict(await T._wait("tok", "v4", () => {}), "public"); assert(vd.bad && vd.text.includes("처리에 실패했어요"), vd.text);
  resp = [403];
  vd = T._verdict(await T._wait("tok", "v5", () => {}), "public"); assert(!vd.bad && vd.text.includes("확인하지 못했어요"), vd.text);
  resp = Array(5).fill(vid({ uploadStatus: "uploaded", privacyStatus: "public" }, "processing"));
  vd = T._verdict(await T._wait("tok", "v6", () => {}), "public"); assert(!vd.bad && vd.text.includes("아직 영상을 처리하는 중"), vd.text);
  // 썸네일은 이미 기다린 결과가 있으면 다시 기다리지 않아요
  fetched = 0; global.fetch = async () => { fetched++; throw new Error("안 불려야 해요"); }; xs = [{ status: 200 }];
  t = await T._thumb("tok", "v7", { size: 1 }, () => {}, { r: "ok", st: null });
  assert(t.startsWith("표지 사진도 썸네일로 올렸어요") && fetched === 0, t);
  // 썸네일 올리기는 유튜브 서버 오류면 다시 해 보고, 거절(403)은 바로 멈춰요
  xs = [{ status: 503 }, { status: 200 }]; xs.sent = 0;
  let tp = await T._thumbPost("tok", "v8", { size: 1 }); assert(tp.ok && xs.sent === 2, JSON.stringify(tp));
  xs = [{ status: 403, body: JSON.stringify({ error: { errors: [{ reason: "forbidden" }] } }) }]; xs.sent = 0;
  tp = await T._thumbPost("tok", "v9", { size: 1 }); assert(!tp.ok && tp.status === 403 && tp.why === "forbidden" && xs.sent === 1, JSON.stringify(tp));
  // 7-2) 채널에 최근 올라간 쇼츠 (폰 대시보드 "올린 쇼츠 확인"): PC 자동 업로드로 올라간 것도 같은 채널이면 보여요
  const mem = {}; global.localStorage = { getItem: (k) => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); } };
  T._uploads.add({ dep: "ICN", arr: "KIX", dep_date: "2099-01-01", ret_date: "2099-01-04", price: 1 }, { id: "mine", status: { privacyStatus: "public" } });
  const seen = [];
  global.fetch = async (u) => {
    seen.push(u); const j = (x) => ({ ok: true, status: 200, json: async () => x });
    if (u.includes("/channels?")) return j({ items: [{ id: "UC1", snippet: { title: "항공권 채널" }, contentDetails: { relatedPlaylists: { uploads: "UU1" } } }] });
    if (u.includes("/playlistItems?")) return j({ items: ["a", "mine", "c", "d"].map((v) => ({ contentDetails: { videoId: v } })) });
    return j({ items: [
      { id: "a", snippet: { title: "공개 영상", publishedAt: "2026-12-18T05:40:00Z" }, ...vid({ uploadStatus: "processed", privacyStatus: "public" }, "succeeded") },
      { id: "mine", snippet: { title: "바뀐 영상", publishedAt: "2026-12-18T05:50:00Z" }, ...vid({ uploadStatus: "processed", privacyStatus: "private" }, "succeeded") },
      { id: "c", snippet: { title: "거부", publishedAt: "2026-12-17T05:40:00Z" }, ...vid({ uploadStatus: "rejected", rejectionReason: "duplicate", privacyStatus: "public" }, "terminated") },
      { id: "d", snippet: { title: "처리 중", publishedAt: "2026-12-18T06:00:00Z" }, ...vid({ uploadStatus: "uploaded", privacyStatus: "public" }, "processing") },
    ] });
  };
  const rec = await T._recent(Promise.resolve("tok"), 10);
  assert.strictEqual(rec.channel, "항공권 채널");
  assert.deepStrictEqual(rec.items.map((i) => [i.id, i.state, i.bad]), [["d", "처리 중", false], ["mine", "비공개", true], ["a", "공개", false], ["c", "거부됨", true]]);
  assert(rec.items[1].note.startsWith("공개로 올렸는데"), rec.items[1].note); // 이 브라우저에서 공개로 올린 기록이 있어서 알 수 있어요
  assert(seen[2].includes("id=a,mine,c,d") && seen[2].includes("part=snippet,status,processingDetails"), seen[2]);
  global.fetch = async () => ({ ok: false, status: 403 });
  await assert.rejects(T._recent(Promise.resolve("tok")), /채널 읽기 권한/);
  // 7-3) 언어별 채널: 일본어 쇼츠(한국행)는 따로 로그인한 채널로, 한국어 채널과 같으면 올리지 않아요
  {
    const store = {}; global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
    const prompts = [], chans = []; let cfg;
    global.google = { accounts: { oauth2: {
      initTokenClient: (c) => { cfg = c; return { requestAccessToken: (o) => { prompts.push(o.prompt); setTimeout(() => cfg.callback({ access_token: "AT" + prompts.length, expires_in: 3600 }), 0); } }; },
      hasGrantedAllScopes: () => true, hasGrantedAnyScope: () => true } } };
    global.fetch = async () => { const c = chans.shift(); return { ok: true, status: 200, json: async () => ({ items: [{ id: c[0], snippet: { title: c[1] } }] }) }; };
    T._chKeep({ id: "UCkr", title: "항아리" }, "kr"); // 한국어는 원래 채널
    assert.strictEqual(T._dirOf(jrow), "jp"); assert.strictEqual(T._dirOf(row), "kr");
    chans.push(["UCkr", "항아리"]); // 일본어인데 한국어 채널을 고름
    await T._getToken("jp");
    assert.strictEqual(prompts.pop(), "select_account consent"); // 일본어 채널은 처음: 고르는 창
    assert.strictEqual(T._toks.jp.same, "항아리"); assert.strictEqual(T._chSaved("jp"), null); // 기억하지 않아요
    // 이 상태로 일본어 영상 업로드 버튼을 누르면 올리지 않고 알려요
    let opened = 0; global.XMLHttpRequest = class { open() { opened++; } setRequestHeader() {} send() {} };
    T._cur({ row: jrow, blob: { size: 1, type: "video/webm" } });
    await T._send(Promise.resolve("AT1"));
    assert.strictEqual(opened, 0); assert(el("yt-msg").textContent.includes("일본어 채널 바꾸기"), el("yt-msg").textContent);
    // 새 채널로 다시 고르면 일본어 채널로 기억
    T._toks.jp = null; chans.push(["UCjp", "格安航空券"]);
    await T._getToken("jp");
    assert(!T._toks.jp.same); assert.strictEqual(T._chSaved("jp").id, "UCjp"); assert.strictEqual(T._chSaved("kr").id, "UCkr");
    // 두 채널을 다 쓰면, 한국어도 로그인할 때 늘 고르는 창을 띄워요 (구글이 일본어 채널을 저절로 주지 않게)
    T._toks.kr = null; chans.push(["UCjp", "格安航空券"]);
    await T._getToken("kr");
    assert.strictEqual(prompts.pop(), "select_account");
    assert.strictEqual(T._toks.kr.other, "항아리"); assert.strictEqual(T._chSaved("kr").id, "UCkr"); // 잘못 고르면 표시만, 기억은 그대로
    T._cur(null); delete global.google;
  }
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
  assert.strictEqual(T._meta(row).status.containsSyntheticMedia, undefined); // AI 그림을 쓴 영상만 합성 콘텐츠로 알려요
  assert.strictEqual(T._meta({ ...row, ai: true }).status.containsSyntheticMedia, true);
  assert.strictEqual(T._meta({ ...jrow, ai: true }).status.containsSyntheticMedia, true);
  { // 숙소 제휴 링크: 설정이 없으면 설명란 그대로, 있으면 맨 위에 광고 표기 + 항공권 링크 아래 숙소 한 줄 (항공권 링크는 그대로)
    assert(!T._meta(row).snippet.description.includes("광고"));
    window.BOARD.hotelLink = (arr, ci, co, city, lang) => (arr === "KIX" || arr === "ICN" ? { url: `https://example.com/${arr}?in=${ci}`, name: lang === "ja" ? "Agoda" : "아고다" } : null);
    const kd = T._meta(row).snippet.description.split("\n");
    assert(kd[0].startsWith("유료 광고 포함"), kd[0]);
    const ni = kd.findIndex((l) => l.startsWith("네이버 항공권에서 확인: https://flight.naver.com/x"));
    assert(ni > 0 && kd[ni + 1] === "오사카 숙소 찾기 (아고다): https://example.com/KIX?in=2027-01-15", kd.join("|"));
    const jd = T._meta(jrow).snippet.description;
    assert(jd.startsWith("【PR】") && jd.includes("のホテルを探す（Agoda）: https://example.com/ICN") && !/[가-힣]/.test(jd), jd);
    assert(!T._meta({ ...row, arr: "FUK", an: "후쿠오카" }).snippet.description.includes("광고")); // 링크 없는 도시는 그대로
    delete window.BOARD.hotelLink;
  }
  const km = T._meta(row).snippet; assert.strictEqual(km.defaultLanguage, "ko"); assert(km.title.startsWith("인천→오사카 왕복 198,000원"), km.title);
  // 싼 이유가 있으면 제목 맨 앞에, 없으면 맨 뒤에
  assert(T._meta({ ...row, tagline: "평균보다 24% 저렴", lead: true }).snippet.title.startsWith("평균보다 24% 저렴! 인천→오사카 왕복 198,000원"));
  assert(T._meta({ ...row, tagline: "먹방 여행", lead: false }).snippet.title.startsWith("인천→오사카 왕복"));
  { // 순위(TOP 5) 영상: 꼴찌부터 말하고, 1위 도시는 마지막에만 나와요
    const mk = (dep, dn, arr, an, price) => ({ ...row, dep, dn, arr, an, price, ok: false, peers: [], scanned_at: "2026-12-1" + (price % 7) + "T09:00:00" });
    const top = [mk("PUS", "부산", "KMJ", "구마모토", 256900), mk("GMP", "김포", "KIX", "오사카", 291131), mk("PUS", "부산", "FUK", "후쿠오카", 301000), mk("ICN", "인천", "NRT", "도쿄", 314500)];
    const TH = { kind: "week", month: 1, n: 3, dep: "" }, tr = { ...top[0], top, top_theme: TH, turn: 0 }, ti = S._info(tr, null), tt = S._script(tr, ti);
    assert.deepStrictEqual(ti.scenes, ["hook", "toplist", "topone", "end"]); assert.strictEqual(tt.length, 4);
    assert(tt[1].startsWith("4위는 인천에서 도쿄, 31만 원대예요. 3위는") && tt[1].endsWith("2위는 김포에서 오사카, 29만 원대까지 떨어져요."), tt[1]);
    assert(!(tt[0] + tt[1]).includes("구마모토") && tt[2].includes("구마모토") && tt[2].includes("25만 6천9백 원"), tt.join("/"));
    const td = ti.scenes.map(() => 8);
    calls.length = 0; for (const t of [0, 1, 9, 12, 16]) S._draw(ctx, tr, ti, t, td, { photos: [{ img }], caps: [], items: [{ img }, null, { img }] });
    assert(calls.includes("최저가 TOP 4") && calls.includes("256,900") && calls.includes("김포→오사카") && calls.includes("314,500원"), calls.join("|"));
    assert(!calls.some((x) => x.includes("구마모토")), "1위가 미리 나옴");
    calls.length = 0; S._draw(ctx, tr, ti, 20, td, { photos: [], caps: [] }); assert(calls.includes("부산 → 구마모토 왕복 ✈"));
    const tm = T._meta({ ...tr, descExtra: S._desc(tr, ti) }).snippet;
    assert.strictEqual(tm.title, "1월 셋째 주 일본 왕복 최저가 TOP 4 ✈ 256,900원부터 #Shorts");
    assert(tm.description.startsWith("1위 부산(PUS)→구마모토(KMJ) 256,900원 · 01.15(금)~01.18(월)"), tm.description);
    // 어떤 출발일을 비교했는지 화면과 설명에 적어요
    const span = (d) => S._info({ ...tr, top_days: d }, null).span;
    assert.deepStrictEqual([span(["2027-01-18", "2027-01-19", "2027-01-20"]), span(["2027-01-18", "2027-01-24"]), span(["2027-01-19"])], ["01.18~01.20", "01.18~01.24 중 2일", "01.19"]);
    assert(ti.topWhen.startsWith("01.15 출발 비교") && tm.description.includes("다른 날짜는 더 저렴할 수 있어요"), ti.topWhen);
    assert(S._script(tr, S._info({ ...tr, top_theme: { kind: "month", month: 1, n: 0, dep: "PUS" } }, null))[0].includes("1월 부산 출발"));
    // 일본어
    const jt = [["FUK", "GMP", 98000], ["KIX", "PUS", 120000], ["NRT", "ICN", 150000]].map(([dep, arr, price]) => ({ ...jrow, dep, arr, price, scanned_at: "2026-12-16T09:00:00" }));
    const jr = { ...jt[0], jpy: jrow.jpy, top: jt, top_theme: TH, turn: 0 }, ji = S._info(jr, null), js = S._script(jr, ji), jm2 = T._meta({ ...jr, descExtra: S._desc(jr, ji) }).snippet;
    assert(js[1].startsWith("3位は 東京から ソウル、 約15,860円です。") && js[2].includes("福岡から ソウル"), js.join("/"));
    calls.length = 0; for (const t of [0, 1, 9, 16, 20, 28]) S._draw(ctx, jr, ji, t, td, { photos: [], caps: [] });
    assert(!/[가-힣]/.test(calls.join("") + js.join("") + jm2.title + jm2.description), "일본어 순위에 한글");
    assert(jm2.title.startsWith("1月第3週 韓国行き 往復最安値 TOP3 ✈ 10,360円～"), jm2.title);
    // 구성 여섯 가지: 어떤 색·문장이 뽑혀도 가격은 받은 값 그대로, 첫 화면에 1위 가격, 답은 먼저 말하지 않아요
    const fmts = Object.keys(S._topFmt), talks = new Set(), titles = new Set(); assert.strictEqual(fmts.length, 6);
    for (const base of [tr, jr]) for (const dep of ["", base.dep]) for (const fmt of fmts) for (let say = 0; say < 6; say++) {
      const ko = base === tr, n = base.top.length, r = { ...base, top_theme: { ...TH, dep }, mix: { fmt, pal: say, cut: say % 3, bgm: say % 4, oy: 0, say, title: say % 3, quiz: say % 3 } }, i = S._info(r, null), t = S._script(r, i), at = `${fmt} ${say} `;
      assert(t.length === i.scenes.length && t.every((x) => x && !/undefined|NaN|null/.test(x)), at + t.join(" / "));
      assert(!/\d{1,2}:\d{2}|\d시/.test(t.join(" ")), at + "시각을 읽음");
      const first = i.topName(r), city = ko ? "구마모토" : "福岡から ソウル", k = i.scenes.indexOf("toplist");
      const st = S._spokenStarts(S._caps(t[k], null, 12), i.spoken); assert(st && st.length === n - 1 && st.every((x, j) => !j || x > st[j - 1]), at + t[k]);
      assert.deepStrictEqual([...i.order].sort(), [...Array(n - 1).keys()].map((x) => x + 1));
      if (fmt !== "first" && (ko || !dep)) assert(!t.slice(0, i.scenes.indexOf(fmt === "quiz" ? "topquiz" : "topone")).join("").includes(city), at + "1위를 미리 말함: " + t.join(" / "));
      if (fmt === "quiz") assert(new Set(i.quiz).size === 3 && i.quiz[say % 3] === 0, at + i.quiz);
      const d = i.scenes.map(() => 14); i.starts = st;
      const all = []; for (let x = 0; x < S.COVER + 14 * d.length; x += 0.5) {
        calls.length = 0; S._draw(ctx, r, i, x, d, { photos: [], caps: [] }); all.push(...calls);
        if (x < S.COVER) assert(calls.join("").includes(i.price), at + "표지에 가격 없음");
        if ((ko || !dep) && !["first", "quiz"].includes(fmt) && x < S.COVER + 14 * i.scenes.indexOf("topone")) assert(!calls.includes(first) && !calls.join("").includes(first), at + "1위가 미리 보임");
      }
      const shown = all.join("\n") + "\n" + all.join(""); // 안내판은 한 글자씩 그려요
      for (const x of r.top) assert(shown.includes(i.num(x.price)), at + "가격이 안 보임: " + x.price);
      const known = new Set(r.top.flatMap((x) => [i.num(x.price), i.gap(x).slice(1, -i.unit.length), i.m(x.price - r.price).slice(0, -i.unit.length)]).concat(i.gap(r.top[1]).slice(1, -i.unit.length)));
      for (const x of all) for (const p of x.match(/\d{1,3}(,\d{3})+/g) || []) assert(known.has(p) || x.startsWith("₩"), at + "없는 가격이 보임: " + x);
      if (!ko) assert(!/[가-힣]/.test(shown + t.join("")), at + "일본어 순위에 한글");
      talks.add(t.join()); titles.add(T._meta({ ...r, descExtra: [] }).snippet.title);
    }
    assert(talks.size > 100, "문장이 다양하지 않음: " + talks.size); assert([...titles].every((x) => x.length <= 100 && /TOP/.test(x)) && titles.size === 12, [...titles].join("\n"));
    { // 같은 가격이면 싸다고 하지 않아요
      const tie = [top[0], { ...top[1], price: top[0].price }, ...top.slice(2)], r = { ...tr, top: tie, mix: { fmt: "first", pal: 0, cut: 0, bgm: 0, oy: 0, say: 1, title: 0, quiz: 0 } }, i = S._info(r, null);
      assert.strictEqual(i.claim, ""); assert(S._script(r, i)[1].startsWith("2위는 김포 출발 오사카, 1위와 같은 가격이에요."), S._script(r, i)[1]);
    }
    { // 무작위로 뽑되 최근 세 번과 구성·색이 겹치지 않아요. 직접 고르면 그 구성으로
      const m = {}, keep = global.localStorage; global.localStorage = { getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); } };
      const got = Array.from({ length: 60 }, () => S._newMix());
      got.forEach((g, i) => { for (const k of ["fmt", "pal"]) assert(!got.slice(Math.max(0, i - 3), i).some((o) => o[k] === g[k]), k + " 가 최근 것과 겹침"); assert(!i || (got[i - 1].bgm !== g.bgm && got[i - 1].title !== g.title)); });
      assert.strictEqual(new Set(got.map((g) => g.fmt)).size, 6); assert.strictEqual(S._newMix("quiz").fmt, "quiz");
      m.shorts_top_mix = "{깨짐"; assert(fmts.includes(S._newMix().fmt)); global.localStorage = keep;
    }
  }
  urls = []; global.fetch = undefined;

  { // 순위(TOP 5) 영상은 자동 업로드가 켜져 있어도 저절로 올라가지 않아요
    const T = window.YT, auto = el("yt-auto"), was = auto.checked; auto.checked = true;
    const top = { ...row, top: [row, row, row], top_theme: { key: "2027-01-18w" } };
    assert.strictEqual(T.start(top, () => {}), null);
    const c = T._cur(); assert(!c.tok && !c.dupe && c.uploaded && auto.disabled);
    T.finished({ size: 1 }, {}); assert(!c.busy && el("yt-up").hidden === false);
    auto.checked = false; T.start(row); assert.strictEqual(auto.disabled, false); auto.checked = was; T._cur(null);
  }

  { // 그림 진행자: 목소리에 맞춰 고르고, 소리와 모음으로 입을 움직여요
    const w = S._whoFor;
    assert.deepStrictEqual([w("", false, "auto"), w("", true, "auto"), w("edge:ko-KR-SunHiNeural", false, "auto"), w("edge:ja-JP-KeitaNeural", true, "auto"), w("xi:ZYyPb36rFIFpnxQWM6MO", false, "auto")], ["m", "f", "f", "m", "m"]);
    assert.deepStrictEqual([w("", false, "female"), w("", true, "male"), w("", false, "off")], ["f", "m", ""]);
    const say = [{ s: 0, e: 1, ws: [{ w: "아우", s: 0, e: 1 }] }], a = S._mouthAt(say, 0.2, 1), u = S._mouthAt(say, 0.8, 1);
    assert(a[0] > u[0] && a[1] > u[1], "아/우 입 모양"); assert.strictEqual(S._mouthAt(say, 0.2, 0)[0], 0); assert.deepStrictEqual(S._mouthAt(null, 0, 0.5), [0.5, 1]);
    const x = new Float32Array(48000).map((_, i) => (i < 24000 ? 0 : Math.sin(i / 20))), env = S._envOf({ sampleRate: 48000, getChannelData: () => x });
    assert.strictEqual(env.length, 60); assert(env[10] === 0 && env[50] > 0.8, env); assert.strictEqual(S._envOf(null), null);
    const i = S._info(row, null), durs = i.scenes.map(() => 5);
    for (const who of ["m", "f"]) for (const t of [0, 1, 7, 12, 17, 23]) { calls.length = 0; S._draw(ctx, row, { ...i, who }, t, durs, { env: durs.map(() => env) }); assert(calls.length > 3); if (t === 7) assert(calls.includes("오사카 왕복 198,000원"), calls); }
  }

  // 유튜브에 올린 기록 (UPLOADS): 자동·PC·폰 기록을 합치고, 예전 이 브라우저 기록은 옮겨요
  const U = window.UPLOADS, mem2 = {};
  global.localStorage = { getItem: (k) => (k in mem2 ? mem2[k] : null), setItem: (k, v) => { mem2[k] = String(v); } };
  mem2.yt_uploads = JSON.stringify([{ key: "ICN|FUK|2027-02-01|2027-02-03", id: "OLD1", price: 90000, ret: "2099-02-03", at: "2026-12-10T01:00:00Z" }]);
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
  assert(JSON.parse(mem2.yt_uploads).some((u) => u.id === "NEW1")); // 이 브라우저에도 남겨요
  assert.strictEqual(U.find({ ...row, dep_date: "2027-03-01", ret_date: "2027-03-04" }).how, "pc");

  // 인스타그램 릴스 (IG): 완성되면 한국어 영상만 자동으로, 같은 가격으로 이미 올린 것·일본어 영상·WebM 은 자동으로 안 올려요
  {
    const G = window.IG, posts = [], tick = () => new Promise((ok) => setTimeout(ok, 5));
    const cap = G._caption({ snippet: { title: "인천→오사카 198,000원 #Shorts", description: "설명 #Shorts #일본여행" } });
    assert.strictEqual(cap, "인천→오사카 198,000원\n\n설명 #일본여행");
    G.use({ accounts: async () => ({ kr: { username: "hangari" }, jp: null }), post: async (b, o) => { posts.push(o); return { username: "hangari", permalink: "https://www.instagram.com/reel/x/" }; } });
    el("ig-auto").checked = true;
    const fresh = { ...row, dep_date: "2031-05-01", ret_date: "2031-05-04" };
    G.start(fresh); await tick(); G.finished({ type: "video/mp4" }, {}); await tick();
    assert.strictEqual(posts.length, 1); assert.strictEqual(posts[0].lang, "kr"); assert(posts[0].caption.includes("오사카"), posts[0].caption);
    assert.strictEqual(window.REELS.find(fresh), null); // 미디어 ID 가 없으면 기록하지 않아요
    assert(el("ig-msg").innerHTML.includes("@hangari"), el("ig-msg").innerHTML);
    G.start(row); await tick(); G.finished({ type: "video/mp4" }, {}); await tick(); // row 는 같은 가격으로 이미 올림 (AUTO1)
    assert.strictEqual(posts.length, 1); assert.strictEqual(el("ig-up").hidden, false);
    G.start({ ...fresh, dep: "FUK", arr: "ICN" }); await tick(); G.finished({ type: "video/mp4" }, {}); await tick(); // 일본어 영상
    assert.strictEqual(posts.length, 1); assert(el("ig-msg").textContent.includes("일본어"), el("ig-msg").textContent);
    G.start(fresh); await tick(); G.finished({ type: "video/webm" }, {}); await tick();
    assert.strictEqual(posts.length, 1); assert(el("ig-msg").textContent.includes("WebM"), el("ig-msg").textContent);
    G.start(fresh); await tick(); G.finished({ type: "video/mp4" }, { silent: true }); await tick();
    assert.strictEqual(posts.length, 1); assert.strictEqual(el("ig-up").hidden, false);
  }
  // 인스타그램 릴스 기록 (REELS): 유튜브 기록과 따로, "📷 인스타 올림" 표시는 릴스 주소로 열려요
  {
    const R = window.REELS, saved3 = [];
    await R.use({ how: "phone", load: async () => ({ uploads: [{ video_id: "1791", dep: "ICN", arr: "KIX", dep_date: "2027-01-15", ret_date: "2027-01-18", nights: 3,
      price: 198000, how: "auto", channel: "@hangari", link: "https://www.instagram.com/reel/abc/", uploaded_at: "2026-12-31T05:40:00+09:00" }], note: "" }), save: async (e) => saved3.push(e) });
    const h = R.find(row);
    assert.strictEqual(h.video_id, "1791"); assert.strictEqual(h.same, true);
    assert(R.label(h).startsWith("📷 인스타 올림 · ") && R.label(h).includes("자동"), R.label(h));
    assert.strictEqual(R.url(h), "https://www.instagram.com/reel/abc/");
    assert.strictEqual(R.url({ ...h, link: "https://evil.example/" }), "https://www.instagram.com/");
    assert.strictEqual(window.UPLOADS.find({ ...row, dep_date: "2031-06-01" }), null);
    const nr = { ...row, dep_date: "2031-06-01", ret_date: "2031-06-04" };
    await R.add(nr, { id: "1792", username: "hangari", permalink: "https://www.instagram.com/reel/def/" });
    assert.deepStrictEqual([saved3[0].video_id, saved3[0].how, saved3[0].channel, saved3[0].link], ["1792", "phone", "@hangari", "https://www.instagram.com/reel/def/"]);
    assert.strictEqual(window.UPLOADS.find(nr), null); // 유튜브 기록에는 안 섞여요
    assert(JSON.parse(mem2.ig_uploads).some((u) => u.id === "1792" && u.link));
    let asked3 = ""; R.confirmAgain(nr, (m) => { asked3 = m; return true; }); assert(asked3.includes("인스타에 이미 올렸어요"), asked3);
  }
  console.log("ALL OK");
})().catch((e) => { console.error(e); process.exit(1); });
