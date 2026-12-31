// ui/board.js (PC 검색 화면과 폰 대시보드가 같이 쓰는 결과 거르기)를 node 에서 돌려 보는 테스트
// 사용: node tests/board_js_test.js ui/board.js   (tests/test_board.py 가 node 가 있을 때 불러요)
const fs = require("fs"), assert = require("assert");
global.window = global;
eval(fs.readFileSync(process.argv[2], "utf8"));
const B = window.BOARD;
const today = "2027-01-01";
const r = (dep, arr, nights, dep_date, price, extra = {}) =>
  ({ dep, arr, nights, dep_date, price, weekend: B.isWeekend(dep_date, nights), scanned_at: today + "T09:00:00", ...extra });
const rows = [
  r("ICN", "FUK", 2, "2027-01-02", 100000),             // 토 출발 -> 주말
  r("ICN", "FUK", 3, "2027-01-02", 90000),              // 같은 날 더 싼 3박
  r("ICN", "FUK", 2, "2027-01-04", 140000),             // 월 출발 수 귀국 -> 평일
  r("ICN", "FUK", 2, "2027-01-01", 50000),              // 오늘 출발: 기본 기간(1일 뒤부터) 밖
  r("ICN", "FUK", 1, "2027-01-05", 60000),              // 1박은 기본 숙박(2·3박) 아님
  r("PUS", "KIX", 2, "2027-02-01", 70000),              // 2/1 은 30일(1/2~1/31) 밖
  r("PUS", "KIX", 2, "2027-01-30", 80000, { scanned_at: "2026-12-29T09:00:00" }),
];
assert.strictEqual(B.isWeekend("2027-01-02", 2), true);
assert.strictEqual(B.isWeekend("2027-01-04", 2), false);
assert.strictEqual(B.isWeekend("2027-01-04", 4), true); // 금 귀국
assert.deepStrictEqual(B.periodRange(today, 1, 30), { from: "2027-01-02", to: "2027-02-01" });
const base = { nights: [2, 3], weekendMax: 200000, weekdayMax: 150000, today, onlyPeriod: true, daysAhead: 1, days: 30, bestPerDay: true };
let res = B.filter(rows, base);
assert.deepStrictEqual(res.all.map((x) => x.price).sort(), [140000, 80000, 90000]);
assert.strictEqual(res.hidden, 1);
assert.strictEqual(B.summary(res, false), "01/02~01/31 출발 3건 중 최저가 80,000원 (01/30 출발) · 같은 날 다른 숙박 1건 숨김");
res = B.filter(rows, { ...base, weekdayMax: 130000 });
assert.deepStrictEqual(B.shown(res.all, true, "price").map((x) => x.price), [80000, 90000]);
assert.deepStrictEqual(B.shown(res.all, false, "date").map((x) => x.dep_date), ["2027-01-02", "2027-01-04", "2027-01-30"]);
// 유튜브 올린 것만: keep 조건에 맞는 표만, 기준 이하만과 같이 걸려요
assert.deepStrictEqual(B.shown(res.all, false, "price", (x) => x.price !== 90000).map((x) => x.price), [80000, 140000]);
assert.deepStrictEqual(B.shown(res.all, true, "price", (x) => x.price === 140000), []);
assert.deepStrictEqual(B.shown(res.all, false, "price", null).length, 3);
res = B.filter(rows, { ...base, onlyToday: true, hideArr: ["FUK"] });
assert.strictEqual(res.all.length, 0);
assert.strictEqual(B.summary(res, true), "01/02~01/31 출발 오늘 검색한 기간에 검색된 가격이 없어요.");
res = B.filter(rows, { ...base, onlyPeriod: false, bestPerDay: false, nights: [1, 2, 3], hideDep: ["PUS"] });
assert.strictEqual(res.all.length, 5);
// 한국/일본 탭: 출발 공항이 일본이면 일본 출발. dir 을 안 주면 예전처럼 다 보여요
const JP = ["FUK", "KIX"];
const both = rows.concat([r("FUK", "ICN", 2, "2027-01-04", 95000), r("KIX", "GMP", 3, "2027-01-10", 120000, { dir: "jp" })]);
assert.strictEqual(B.dirOf(both[0], JP), "kr");
assert.strictEqual(B.dirOf(both[7], JP), "jp");
assert.strictEqual(B.dirOf({ dep: "KIX", dir: "jp" }), "jp");
assert.deepStrictEqual(B.filter(both, { ...base, dir: "kr", japan: JP }).all.map((x) => x.price).sort(), [140000, 80000, 90000]);
res = B.filter(both, { ...base, dir: "jp", japan: JP });
assert.deepStrictEqual(res.all.map((x) => x.price).sort(), [120000, 95000]);
assert.strictEqual(B.shown(res.all, true, "price")[0].dep, "FUK"); // 1/4(월) 2박 평일 95,000원 <= 15만
assert.strictEqual(B.filter(both, { ...base, dir: "jp", japan: JP, hideDep: ["FUK"] }).all.length, 1);
assert.strictEqual(B.filter(both, base).all.length, 5);
// 링크: 일본 출발은 스카이스캐너 일본판 (공항 코드 소문자, 날짜 YYMMDD), 한국 출발은 네이버 그대로
assert.strictEqual(B.linkOf({ dep: "FUK", arr: "ICN", dep_date: "2027-01-17", ret_date: "2027-01-19" }, JP),
  "https://www.skyscanner.jp/transport/flights/fuk/icn/270117/270119/?adultsv2=1&cabinclass=economy&rtn=1&preferdirects=true");
assert.strictEqual(B.linkOf({ dep: "ICN", arr: "FUK", dep_date: "2027-01-17", ret: "2027-01-19" }, JP),
  "https://flight.naver.com/flights/international/ICN:airport-FUK:airport-20270117/FUK:airport-ICN:airport-20270119?adult=1&isDirect=true&fareType=Y");
assert.strictEqual(B.manwon(150000), "15만원");
assert.strictEqual(B.manwon(155000), "15만 5,000원");
// 도착 도시 숙소 제휴 링크 (ui/affiliate.js). 설정이 비어 있으면 없음, 하네다=도쿄·김포=서울 링크, https 만, 날짜 넣는 모양
assert.strictEqual(B.hotelLink("KIX", "2027-01-15", "2027-01-18", "오사카", "ko"), null); // window.AFFILIATE 없음
const AF = { hotel: { name: { ko: "아고다", ja: "Agoda" }, links: { KIX: "https://example.com/osaka?cid=1", NRT: "https://example.com/tokyo", ICN: "https://example.com/seoul", FUK: "http://example.com/x" }, template: "" } };
assert.deepStrictEqual(B.hotelLink("KIX", "2027-01-15", "2027-01-18", "오사카", "ko", AF), { url: "https://example.com/osaka?cid=1", name: "아고다" });
assert.strictEqual(B.hotelLink("HND", "", "", "도쿄", "ko", AF).url, "https://example.com/tokyo");
assert.deepStrictEqual(B.hotelLink("GMP", "", "", "ソウル", "ja", AF), { url: "https://example.com/seoul", name: "Agoda" });
assert.strictEqual(B.hotelLink("FUK", "", "", "후쿠오카", "ko", AF), null); // http 는 안 써요
assert.strictEqual(B.hotelLink("OKA", "", "", "오키나와", "ko", AF), null); // 링크 없는 도시
const AT2 = { hotel: { name: "Trip.com", links: { KIX: "https://example.com/osaka" }, template: "https://example.com/h?city={city}&in={checkin}&out={checkout}&a={arr}" } };
assert.strictEqual(B.hotelLink("OKA", "2027-01-15", "2027-01-18", "오키나와", "ko", AT2).url, "https://example.com/h?city=%EC%98%A4%ED%82%A4%EB%82%98%EC%99%80&in=2027-01-15&out=2027-01-18&a=OKA");
assert.strictEqual(B.hotelLink("KIX", "2027-01-15", "2027-01-18", "오사카", "ko", AT2).url, "https://example.com/osaka"); // 도시 링크가 먼저
assert.strictEqual(B.hotelLink("KIX", "", "", "", "ja", AT2).name, "Trip.com");
// 아고다(CJ) 링크 하나로 도시별 링크: url= 의 아고다 주소만 도시 페이지로, 다른 값은 그대로
const CJ = "https://www.anrdoezrs.net/click-1234567-15734567?url=https%3A%2F%2Fwww.agoda.com%2Fko-kr%2F&sid=shorts";
const AG = { hotel: { agoda: CJ, name: { ko: "", ja: "" }, links: { OKA: "https://example.com/okinawa" }, template: "" } };
let h = B.hotelLink("KIX", "2027-01-15", "2027-01-18", "오사카", "ko", AG), hu = new URL(h.url);
assert.strictEqual(h.name, "아고다");
assert.strictEqual(hu.origin + hu.pathname, "https://www.anrdoezrs.net/click-1234567-15734567");
assert.strictEqual(hu.searchParams.get("url"), "https://www.agoda.com/ko-kr/city/osaka-jp.html");
assert.strictEqual(hu.searchParams.get("sid"), "shorts");
h = B.hotelLink("GMP", "", "", "ソウル", "ja", AG);
assert.strictEqual(new URL(h.url).searchParams.get("url"), "https://www.agoda.com/ja-jp/city/seoul-kr.html"); assert.strictEqual(h.name, "Agoda");
assert.strictEqual(new URL(B.hotelLink("HND", "", "", "", "ko", AG).url).searchParams.get("url"), "https://www.agoda.com/ko-kr/city/tokyo-jp.html");
assert.strictEqual(B.hotelLink("OKA", "", "", "", "ko", AG).url, "https://example.com/okinawa"); // 도시별 링크가 먼저
assert.strictEqual(B.hotelLink("XXX", "", "", "", "ko", AG), null); // 모르는 공항
assert.strictEqual(B.agodaLink("https://www.agoda.com/?cid=1", "KIX", "ko"), null); // url= 이 없으면 도시를 못 바꿔요
assert.strictEqual(B.agodaLink("http://www.anrdoezrs.net/click-1-2?url=x", "KIX", "ko"), null);
assert.strictEqual(B.agodaLink("엉터리", "KIX", "ko"), null);
// 검색하는 모든 도착 공항(settings.example.json 의 일본 공항 + 한국 공항)에 아고다 페이지가 있어요
{ const st = JSON.parse(require("fs").readFileSync(require("path").join(__dirname, "..", "settings.example.json"), "utf8"));
  for (const a of [...Object.keys(st.japan_airports), ...Object.keys(st.domestic_airports)])
    assert.ok(B.agodaLink(CJ, a, "ko"), "아고다 도시 없음: " + a); }
// 저장소의 ui/affiliate.js 는 처음엔 비어 있어서 숙소 링크가 안 들어가요
{ const g = {}; new Function("window", require("fs").readFileSync(require("path").join(__dirname, "..", "ui", "affiliate.js"), "utf8"))(g);
  assert.ok(g.AFFILIATE && g.AFFILIATE.hotel); }
console.log("ALL OK");
