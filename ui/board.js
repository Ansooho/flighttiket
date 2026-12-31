// 결과 표의 조회 조건(공항·숙박·금액 기준·검색 기간·날짜별 최저가·오늘 검색)을 거르는 코드.
// PC 검색 화면(ui/app.js)과 폰 대시보드(index.html)가 이 파일 하나를 같이 써서 두 화면이 같은 조건으로 보여요.
(() => {
  const NIGHTS = [1, 2, 3, 4, 5]; // 숙박일수 칩 (1박2일 ~ 5박6일)
  const WEEKEND_WD = [5, 6, 0]; // 금·토·일 (Date.getDay 기준). 출발일이나 귀국일이 여기 들면 주말 기준

  function manwon(n) {
    if (!Number.isFinite(n) || n <= 0) return "";
    const man = Math.floor(n / 10000), rest = n % 10000;
    if (man === 0) return n.toLocaleString("ko-KR") + "원";
    return rest ? `${man}만 ${rest.toLocaleString("ko-KR")}원` : `${man}만원`;
  }
  function md(iso) { const [, m, d] = iso.split("-"); return `${m}/${d}`; }
  function addDays(iso, n) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
  }
  // 고른 검색 기간: [오늘+시작, 오늘+시작+기간)
  function periodRange(today, daysAhead, days) {
    const from = addDays(today, daysAhead || 0);
    return { from, to: addDays(from, Math.max(1, days || 1)) };
  }
  function isWeekend(depDate, nights) {
    const d = new Date(depDate + "T00:00:00Z"), r = new Date(d);
    r.setUTCDate(r.getUTCDate() + nights);
    return WEEKEND_WD.includes(d.getUTCDay()) || WEEKEND_WD.includes(r.getUTCDay());
  }

  // 화면 맨 위 한국/일본 탭: 출발 공항이 일본 공항이면 "jp"(일본 출발 -> 한국), 아니면 "kr"(한국 출발 -> 일본).
  // DB와 progress.json 에는 방향 표시가 따로 없고 출발 공항 코드로 가려요 (예전 결과는 모두 한국 출발).
  const DIRS = { kr: "한국 출발 → 일본", jp: "일본 출발 → 한국" };
  function dirOf(r, japan) { return r.dir || ((japan || []).includes(r.dep) ? "jp" : "kr"); }

  // 사람이 열어 볼 주소 (naver_flights_japan.py 의 build_referer / build_skyscanner_link 와 같은 모양).
  // 가격은 두 방향 모두 네이버에서 찾고, 일본 출발 결과만 스카이스캐너 일본판으로 연다. 날짜는 YYYY-MM-DD.
  function naverLink(dep, arr, out, back) {
    const a = out.replaceAll("-", ""), b = back.replaceAll("-", "");
    return `https://flight.naver.com/flights/international/${dep}:airport-${arr}:airport-${a}/${arr}:airport-${dep}:airport-${b}?adult=1&isDirect=true&fareType=Y`;
  }
  function skyscannerLink(dep, arr, out, back) {
    const yymmdd = (s) => s.replaceAll("-", "").slice(2);
    return `https://www.skyscanner.jp/transport/flights/${dep.toLowerCase()}/${arr.toLowerCase()}/${yymmdd(out)}/${yymmdd(back)}/?adultsv2=1&cabinclass=economy&rtn=1&preferdirects=true`;
  }
  // r: {dep, arr, dep_date, ret_date 또는 ret}
  function linkOf(r, japan) {
    const back = r.ret_date || r.ret;
    return dirOf(r, japan) === "jp" ? skyscannerLink(r.dep, r.arr, r.dep_date, back) : naverLink(r.dep, r.arr, r.dep_date, back);
  }

  // 도착 도시 숙소 제휴 링크 (설정은 ui/affiliate.js). 링크가 없는 도시나 설정이 비어 있으면 null.
  // 돌려줌: { url, name } (name 은 설명란에 보일 사이트 이름, lang "ko" 또는 "ja")
  const SAME_CITY = { HND: "NRT", GMP: "ICN" }; // ui/shorts.js 의 CITY 와 같은 규칙
  function hotelLink(arr, checkin, checkout, city, lang, cfg) {
    const h = ((cfg || window.AFFILIATE || {}).hotel) || {}, links = h.links || {};
    const code = String(arr || "").toUpperCase();
    let url = links[code] || links[SAME_CITY[code]] || "";
    if (!url && h.template) {
      const put = { checkin, checkout, arr: code, city };
      url = String(h.template).replace(/\{(checkin|checkout|arr|city)\}/g, (_, k) => encodeURIComponent(put[k] || ""));
    }
    url = String(url || "").trim();
    if (!/^https:\/\/[^\s]+$/.test(url)) return null;
    const names = h.name || {}, name = String((typeof names === "string" ? names : names[lang] || names.ko) || "").trim();
    return { url, name };
  }

  // o: { dir, japan(일본 공항 코드), hideDep, hideArr, nights, weekendMax, weekdayMax, today, onlyPeriod, daysAhead, days, onlyToday, bestPerDay }
  // 돌려줌: { all(조건에 맞는 표, r._ok = 금액 기준 이하), total(날짜별 최저가로 줄이기 전 수), hidden, range }
  function filter(rows, o) {
    const hideDep = o.hideDep || [], hideArr = o.hideArr || [], nights = (o.nights || []).map(Number);
    const range = o.onlyPeriod ? periodRange(o.today, o.daysAhead, o.days) : null;
    let list = rows.filter((r) =>
      (!o.dir || dirOf(r, o.japan) === o.dir) &&
      !hideDep.includes(r.dep) && !hideArr.includes(r.arr) && nights.includes(Number(r.nights)) &&
      (!range || (r.dep_date >= range.from && r.dep_date < range.to)) &&
      (!o.onlyToday || (r.scanned_at || "").slice(0, 10) === o.today));
    list.forEach((r) => (r._ok = r.price <= (r.weekend ? o.weekendMax : o.weekdayMax)));
    const total = list.length;
    // 같은 노선·같은 출발일이면 숙박일수 중 가장 싼 표 하나만 (가격이 같으면 짧은 숙박)
    let hidden = 0;
    if (o.bestPerDay) {
      const best = new Map();
      list.forEach((r) => {
        const k = `${r.dep}|${r.arr}|${r.dep_date}`, cur = best.get(k);
        if (!cur || r.price < cur.price || (r.price === cur.price && r.nights < cur.nights)) best.set(k, r);
      });
      hidden = list.length - best.size;
      list = [...best.values()];
    }
    return { all: list, total, hidden, range };
  }

  // 기준 이하만 거르고 정렬한 표시 목록 (keep: 더 거를 조건, 예: 유튜브에 올린 표만)
  function shown(all, onlyOk, sort, keep) {
    const list = all.filter((r) => (!onlyOk || r._ok) && (!keep || keep(r)));
    if (sort === "date") list.sort((a, b) => a.dep_date.localeCompare(b.dep_date) || a.price - b.price);
    else list.sort((a, b) => a.price - b.price);
    return list;
  }

  // 결과 위 한 줄 설명 (PC 결과판 제목 아래 줄과 같은 문장)
  function summary(res, onlyToday) {
    const { all, hidden, range } = res;
    const won = (n) => n.toLocaleString("ko-KR") + "원";
    const cheapest = all.length ? all.reduce((m, r) => (r.price < m.price ? r : m)) : null;
    const scope = (range ? `${md(range.from)}~${md(addDays(range.to, -1))} 출발 ` : "") + (onlyToday ? "오늘 검색한 " : "");
    const merged = hidden ? ` · 같은 날 다른 숙박 ${hidden}건 숨김` : "";
    return all.length
      ? `${scope}${all.length}건 중 최저가 ${won(cheapest.price)} (${md(cheapest.dep_date)} 출발)${merged}`
      : (range ? `${scope}기간에 검색된 가격이 없어요.` : "아직 검색된 가격이 없어요.");
  }

  window.BOARD = { NIGHTS, DIRS, dirOf, naverLink, skyscannerLink, linkOf, hotelLink, manwon, md, addDays, periodRange, isWeekend, filter, shown, summary };
})();
