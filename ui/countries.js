// 웹 페이지(GitHub Pages) 왼쪽의 나라별 탭. 나라마다 자기 주소(/japan/, /laos/ ...)를 가진 페이지이고,
// 이 파일이 그 페이지들 왼쪽에 같은 탭 줄을 붙여요. 새 나라는 아래 COUNTRIES 에 한 줄 넣고
// 그 이름의 폴더에 index.html 을 만들면 돼요 (예: { id: "vietnam", name: "베트남", flag: "🇻🇳", sub: "직항" }).
//
// 쓰는 법: <script src="../ui/countries.js" data-country="laos"></script>  (페이지 <body> 안 맨 위)
//   data-country: 지금 페이지의 나라 id. 첫 화면(저장소 맨 위 index.html)은 data-root="./" 로 부름.
(() => {
  const COUNTRIES = [
    { id: "japan", name: "일본", flag: "🇯🇵", sub: "한국↔일본" },
    { id: "laos", name: "라오스", flag: "🇱🇦", sub: "인천 직항" },
  ];
  const me = document.currentScript;
  const current = (me && me.dataset.country) || "";
  const root = (me && me.dataset.root) || "../"; // 나라 폴더 안에서는 한 칸 위가 사이트 맨 위
  const LAST = "country_last";

  const css = document.createElement("style");
  css.textContent = `
    body { padding-left: 92px !important; }
    nav.country-nav { position: fixed; top: 0; left: 0; bottom: 0; width: 76px; z-index: 50; overflow-y: auto;
      display: flex; flex-direction: column; gap: 6px; padding: 12px 6px; box-sizing: border-box;
      border-right: 1px solid #8885; background: Canvas; }
    nav.country-nav a { display: grid; justify-items: center; gap: 1px; padding: 8px 2px; border-radius: 12px;
      text-decoration: none; color: CanvasText; font-size: 13px; font-weight: 800; text-align: center; }
    nav.country-nav a .flag { font-size: 24px; line-height: 1.1; }
    nav.country-nav a small { font-size: 10px; font-weight: 400; opacity: .7; }
    nav.country-nav a[aria-current="page"] { background: CanvasText; color: Canvas; }
    @media (min-width: 900px) {
      body { padding-left: 170px !important; }
      nav.country-nav { width: 150px; padding: 16px 10px; }
      nav.country-nav a { grid-template-columns: 30px 1fr; justify-items: start; align-items: center; text-align: left;
        column-gap: 6px; padding: 8px 10px; font-size: 15px; }
      nav.country-nav a .flag { grid-row: span 2; font-size: 22px; }
      nav.country-nav a small { font-size: 11px; }
    }`;
  document.head.append(css);

  const nav = document.createElement("nav");
  nav.className = "country-nav";
  nav.setAttribute("aria-label", "나라");
  COUNTRIES.forEach((c) => {
    const a = document.createElement("a");
    a.href = root + c.id + "/";
    if (c.id === current) a.setAttribute("aria-current", "page");
    const f = document.createElement("span"); f.className = "flag"; f.textContent = c.flag;
    const n = document.createElement("span"); n.textContent = c.name;
    const s = document.createElement("small"); s.textContent = c.sub;
    a.append(f, n, s);
    nav.append(a);
  });
  document.body.prepend(nav);
  // 첫 화면 주소로 들어오면 마지막에 본 나라로 보내 줘요
  if (current) { try { localStorage.setItem(LAST, current); } catch {} }
  window.COUNTRIES = { list: COUNTRIES, last: () => { try { return localStorage.getItem(LAST); } catch { return null; } } };
})();
