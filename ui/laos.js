// PC 검색 화면의 라오스 화면 (/laos). 메뉴 셋: 한국 출발 -> 라오스 도착(검색·결과), TOP 5 영상(주별 가장 싼 출발일), 배경 사진.
// 결과는 서버(/api/laos)가 GitHub 매일 검색 결과와 이 PC 에서 검색한 결과(data/laos_prices.json)를 합쳐서 줘요.
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const WD = ["일", "월", "화", "수", "목", "금", "토"];
  const NIGHTS = [4, 5, 6, 7]; // laos_flights.py 의 NIGHTS_DEFAULT 와 같아요 (4박 ~ 7박)
  const DEF = { airports: ["VTE"], nights: [4, 5, 6, 7], from_day: 3, days: 30, max_calls: 100 };
  const FORM_KEY = "form2"; // 숙박이 3·4·5박이던 예전 저장값("form")은 쓰지 않아요
  const store = {
    get(k, d) { try { const v = JSON.parse(localStorage.getItem("laos." + k)); return v ?? d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem("laos." + k, JSON.stringify(v)); } catch {} },
  };
  const md = (iso) => { const [, m, d] = iso.split("-"); return `${+m}/${+d}`; };
  const wd = (iso) => WD[new Date(iso + "T00:00:00Z").getUTCDay()];
  const won = (n) => n.toLocaleString("ko-KR");
  async function api(path, body) {
    const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const res = await fetch(path, opt);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
    return data;
  }
  let data = { rows: [], airports: { VTE: "비엔티안" } };
  const name = (a) => data.airports[a] || a;

  /* ---------- 칩 ---------- */
  function chips(box, items, on, change) {
    box.textContent = "";
    items.forEach(([v, label]) => {
      const b = el("button", "chip", label); b.type = "button"; b.dataset.value = v;
      b.setAttribute("role", "checkbox"); b.setAttribute("aria-checked", String(on.includes(v)));
      b.addEventListener("click", () => { b.setAttribute("aria-checked", String(b.getAttribute("aria-checked") !== "true")); change(); });
      box.append(b);
    });
  }
  const picked = (box) => [...box.querySelectorAll('[aria-checked="true"]')].map((b) => b.dataset.value);
  function form() {
    return { airports: picked($("chips-arr")), nights: picked($("chips-nights")).map(Number),
      from_day: Number($("from-day").value), days: Number($("days").value), max_calls: Number($("max-calls").value), refresh: $("refresh").checked };
  }
  function persist() { const f = form(); delete f.refresh; store.set(FORM_KEY, f); render(); }
  function buildForm() {
    const f = Object.assign({}, DEF, store.get(FORM_KEY, {}));
    f.nights = (f.nights || []).filter((n) => NIGHTS.includes(Number(n)));
    if (!f.nights.length) f.nights = DEF.nights;
    const priced = (a) => data.rows.some((r) => r.arr === a && r.price), seen = (a) => data.rows.some((r) => r.arr === a);
    chips($("chips-arr"), Object.keys(data.airports).map((a) => [a, `${name(a)} ${a}${seen(a) && !priced(a) ? " · 직항 없음" : ""}`]), f.airports, persist);
    chips($("chips-nights"), NIGHTS.map((n) => [String(n), `${n}박`]), f.nights.map(String), persist);
    $("from-day").value = f.from_day; $("days").value = f.days; $("max-calls").value = f.max_calls;
  }

  /* ---------- 결과 ---------- */
  function shown() {
    const f = form(), max = Number($("max-price").value) || 0;
    let list = data.rows.filter((r) => r.price && f.airports.includes(r.arr) && f.nights.includes(r.nights));
    if ($("best-per-day").checked) {
      const best = new Map();
      list.forEach((r) => { const k = r.arr + "|" + r.dep_date, c = best.get(k); if (!c || r.price < c.price || (r.price === c.price && r.nights < c.nights)) best.set(k, r); });
      list = [...best.values()];
    }
    if (max) list = list.filter((r) => r.price <= max);
    if ($("sort").value === "date") list.sort((a, b) => a.dep_date.localeCompare(b.dep_date) || a.price - b.price);
    else list.sort((a, b) => a.price - b.price || a.dep_date.localeCompare(b.dep_date));
    return list;
  }
  function flightRow(r, rank) {
    const e = el("div", "flight " + (rank ? "top-row ok" : "ok"));
    if (rank) e.append(el("div", "top-rank", String(rank)));
    else { const d = el("div", "f-date", md(r.dep_date)); const w = el("small", ["금", "토", "일"].includes(wd(r.dep_date)) ? "we" : "", wd(r.dep_date)); d.append(w); e.append(d); }
    const rt = el("div", "f-route", `인천 → ${name(r.arr)}`);
    rt.append(el("small", "f-flights", r.out_flight || r.in_flight ? `가는 편 ${r.out_flight || "-"} · 오는 편 ${r.in_flight || "-"}` : "편명 없음"));
    if (r.partial) rt.append(el("small", "f-partial", "여행사 응답을 다 받기 전 값이에요. 실제로는 조금 더 쌀 수 있어요."));
    const st = el("div", "f-stay");
    st.append(el("b", "", rank ? `${md(r.dep_date)}(${wd(r.dep_date)}) ${r.nights}박` : `${r.nights}박`), ` ${md(r.ret_date)}(${wd(r.ret_date)}) 출발 귀국편`);
    if (r.scanned_at) st.append(" ", el("small", "f-found", `${md(r.scanned_at.slice(0, 10))} 조회${r.pc ? " · PC" : ""}`));
    const nv = el("a", "f-sky", "네이버 항공권에서 보기 ↗"); nv.href = window.BOARD.naverLink(r.dep, r.arr, r.dep_date, r.ret_date); nv.target = "_blank"; nv.rel = "noopener";
    rt.append(nv);
    const pr = el("div", "f-price r", won(r.price)); pr.append(el("small", "", "원"));
    // 쇼츠 영상 (ui/shorts.js). 유튜브에 이미 올린 표는 초록 줄 + "✅ 유튜브 올림", 버튼은 "다시 만들기"
    const b = el("button", "f-open", "동영상 만들기"); b.type = "button";
    const up = window.UPLOADS.badge(r);
    if (up) { e.classList.add("up"); rt.append(up); if ((window.UPLOADS.find(r) || {}).same) { b.textContent = "다시 만들기"; b.classList.add("f-again"); } }
    const ig = window.REELS.badge(r); // 인스타그램 릴스로도 올렸으면 "📷 인스타 올림" (일본 화면과 같아요)
    if (ig) rt.append(ig);
    b.addEventListener("click", () => { if (window.UPLOADS.confirmAgain(r)) makeShort(r); });
    e.append(rt, st, pr, b);
    return e;
  }
  function render() {
    const list = shown(), box = $("rows");
    box.textContent = "";
    const cheapest = list.length ? list.reduce((m, r) => (r.price < m.price ? r : m)) : null;
    $("board-sub").textContent = cheapest
      ? `${list.length}건 중 최저가 ${won(cheapest.price)}원 (${md(cheapest.dep_date)} 출발 ${name(cheapest.arr)})`
      : (data.rows.length ? "고른 조건에 맞는 직항 가격이 없어요." : "아직 검색된 가격이 없어요. 왼쪽에서 검색을 시작하세요.");
    list.forEach((r) => box.append(flightRow(r)));
  }

  async function load() {
    try { data = await api("/api/laos"); }
    catch (e) { $("status-msg").textContent = "결과를 불러오지 못했어요: " + e.message; return; }
    const at = [data.web_at && `GitHub ${data.web_at.replace("T", " ").slice(5, 16)}`, data.pc_at && `PC ${data.pc_at.replace("T", " ").slice(5, 16)}`].filter(Boolean);
    if (!LAOS_RUN.running) $("status-msg").textContent = at.length ? `마지막 검색: ${at.join(" · ")}` : "아직 검색 결과가 없어요.";
    $("status-meta").textContent = data.web_error ? "GitHub 결과를 받지 못해서 PC 결과만 보여요" : "";
    buildForm(); render(); if (!$("top-view").hidden) topRender();
  }

  /* ---------- 쇼츠 영상 (일본 화면과 같은 ui/shorts.js, 한국어 영상) ---------- */
  // 인스타그램 릴스와 새벽 자동 업로드는 라오스에 붙이지 않았어요 (영상 창에서 유튜브만).
  const WDK = ["일", "월", "화", "수", "목", "금", "토"];
  const videoHooks = {
    history: async () => [], // 라오스는 가격 이력(DB)이 없어요
    tts: async (text, voice) => {
      let res;
      try { res = await fetch("/api/tts?" + new URLSearchParams({ text, voice: voice || "" })); }
      catch { throw new Error("나레이션 서버에 연결할 수 없어요. start_flight_ui.bat 으로 로컬 서버를 켜 주세요."); }
      return window.SHORTS.readTts(res);
    },
    cityPhotos: async (arr) => { // 배경 사진 메뉴에 넣어 둔 도시별 사진 (city_photos.py)
      const res = await fetch("/api/city_photos?arr=" + encodeURIComponent(arr || "")), j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.error || "배경 사진 서버 오류 " + res.status);
      return j;
    },
    photos: async (q) => { // 사진이 모자라면 Pexels (키가 없으면 위키미디어)
      const res = await fetch("/api/photos?q=" + encodeURIComponent(q)), j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.error || "사진 서버 오류 " + res.status);
      return j.photos || [];
    },
  };
  const makeShort = (r) => window.ytMake({
    dep: r.dep, arr: r.arr, dn: "인천", an: name(r.arr), nights: r.nights, dep_date: r.dep_date, ret_date: r.ret_date,
    dwk: WDK[new Date(r.dep_date + "T00:00:00Z").getUTCDay()], rwk: WDK[new Date(r.ret_date + "T00:00:00Z").getUTCDay()],
    price: r.price, out_flight: r.out_flight, in_flight: r.in_flight, scanned_at: r.scanned_at, ok: false,
    peers: window.SHORTS.peersOf(data.rows, r), // 같은 노선 다른 날짜 가격 (영상의 가격 비교 장면)
  }, videoHooks);
  const upNote = () => { const n = [window.UPLOADS.note(), window.REELS.note()].filter(Boolean).join(" · "), u = $("up-note"); u.textContent = n; u.hidden = !n; };
  window.UPLOADS.onChange(() => { render(); if (!$("top-view").hidden) topRender(); upNote(); });
  window.UPLOADS.use({ how: "pc", load: () => api("/api/shorts_uploads"), save: (e) => api("/api/shorts_uploads", e) });
  // 인스타그램 릴스: 일본 화면(ui/app.js)과 같은 계정으로, 이 PC 의 flight_ui.py 가 올려요 (라오스 영상도 한국어 영상이라 "kr" 계정)
  window.REELS.onChange(() => { render(); upNote(); });
  window.REELS.use({ how: "pc", load: () => api("/api/reels_uploads"), save: (e) => api("/api/reels_uploads", e) });
  window.IG.use({
    accounts: () => api("/api/instagram"),
    post: async (blob, { lang, caption }) => {
      let res;
      try {
        res = await fetch("/api/instagram?" + new URLSearchParams({ lang }), {
          method: "POST", headers: { "Content-Type": (blob.type || "video/mp4").split(";")[0], "X-Caption": encodeURIComponent(caption) }, body: blob });
      } catch { throw new Error("검색 화면 서버에 연결할 수 없어요. start_flight_ui.bat 으로 다시 켜 주세요"); }
      const j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.error || "인스타그램 업로드 오류 " + res.status);
      return j;
    },
  });

  /* ---------- 검색 실행 ---------- */
  const LAOS_RUN = { running: false, since: 0, timer: null };
  async function poll(first) {
    let s;
    try { s = await api("/api/laos/status?since=" + LAOS_RUN.since); } catch { LAOS_RUN.timer = setTimeout(poll, 3000); return; }
    LAOS_RUN.since = s.next; LAOS_RUN.running = s.running;
    $("go").hidden = s.running; $("stop").hidden = !s.running; $("bar").hidden = !s.running;
    $("bar-fill").style.width = (s.total ? Math.round((s.done / s.total) * 100) : 0) + "%";
    if (s.running) {
      $("status-msg").textContent = `검색 중 ${s.done}/${s.total || "?"}건`;
      $("status-meta").textContent = `${Math.floor(s.elapsed / 60)}분 ${s.elapsed % 60}초`;
      $("notice").hidden = s.hint !== "server_wait";
      if (s.hint === "server_wait") $("notice").textContent = "네이버 서버 오류가 이어져서 잠시 쉬고 있어요. 그대로 두면 이어서 검색해요.";
      LAOS_RUN.timer = setTimeout(poll, 2000);
    } else if (!first && (s.returncode !== null || s.stopped)) {
      $("notice").hidden = !(s.hint === "server_error" || (s.returncode && !s.stopped));
      if (!$("notice").hidden) $("notice").textContent = "네이버 서버 오류로 검색이 중간에 멈췄어요. 찾은 것까지는 저장됐고, 다시 누르면 이어서 검색해요.";
      load();
    }
  }
  $("form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("form-error").textContent = "";
    try { await api("/api/laos/start", form()); }
    catch (e) { $("form-error").textContent = e.message; return; }
    LAOS_RUN.since = 0; clearTimeout(LAOS_RUN.timer); poll();
  });
  $("stop").addEventListener("click", () => api("/api/laos/stop", {}).catch(() => {}));
  ["from-day", "days", "max-calls"].forEach((id) => $(id).addEventListener("change", persist));
  ["best-per-day", "sort"].forEach((id) => $(id).addEventListener("change", () => { store.set(id, id === "sort" ? $(id).value : $(id).checked); render(); }));
  $("max-price").addEventListener("input", () => { store.set("max-price", $("max-price").value); render(); });
  $("best-per-day").checked = store.get("best-per-day", true); $("sort").value = store.get("sort", "price"); $("max-price").value = store.get("max-price", "") || "";

  /* ---------- TOP 5: 출발하는 주마다 가장 싼 출발일 5개 ---------- */
  let topWeek = store.get("topWeek", "");
  const monday = (iso) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7)); return d.toISOString().slice(0, 10); };
  const plus = (iso, n) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
  function topRender() {
    const priced = data.rows.filter((r) => r.price);
    const weeks = [...new Set(priced.map((r) => monday(r.dep_date)))].sort();
    if (!weeks.includes(topWeek)) topWeek = weeks[0] || "";
    const box = $("top-week"); box.textContent = "";
    weeks.forEach((w) => {
      const b = el("button", "chip", `${md(w)}~${md(plus(w, 6))}`); b.type = "button";
      b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(w === topWeek));
      b.addEventListener("click", () => { topWeek = w; store.set("topWeek", w); topRender(); });
      box.append(b);
    });
    const rows = $("top-rows"); rows.textContent = "";
    if (!topWeek) { $("top-title").textContent = "순위를 만들 가격이 없어요"; $("top-sub").textContent = "먼저 한국 출발 메뉴에서 검색해 주세요."; return; }
    const best = new Map();
    priced.filter((r) => monday(r.dep_date) === topWeek).forEach((r) => { const c = best.get(r.dep_date); if (!c || r.price < c.price) best.set(r.dep_date, r); });
    const top = [...best.values()].sort((a, b) => a.price - b.price).slice(0, 5);
    $("top-title").textContent = `${md(topWeek)}~${md(plus(topWeek, 6))} 출발 라오스 TOP ${top.length}`;
    $("top-sub").textContent = "출발일마다 가장 싼 표 하나씩, 싼 순서예요.";
    top.forEach((r, i) => rows.append(flightRow(r, i + 1)));
  }

  /* ---------- 배경 사진 (city_photos.py, 라오스 도시만) ---------- */
  let cpArr = store.get("cpArr", ""), cpCities = [];
  async function cpOpen() {
    $("cp-count").textContent = " 도시별 장수 불러오는 중...";
    try { cpCities = (await api("/api/city_photos/counts?country=laos")).cities || []; }
    catch (e) { $("cp-count").textContent = " 장수를 불러오지 못했어요: " + e.message; return; }
    const none = cpCities.filter((c) => !c.count).length;
    $("cp-count").textContent = none ? ` 빨간색은 사진이 없는 도시 (${none}곳)` : "";
    const box = $("cp-laos"); box.textContent = "";
    cpCities.forEach((c) => {
      const b = el("button", "chip" + (c.count ? "" : " none"), `${c.city} ${c.count}장`); b.type = "button"; b.dataset.arr = c.arr;
      b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(c.arr === cpArr));
      b.addEventListener("click", () => cpShow(c.arr));
      box.append(b);
    });
    if (cpCities.some((c) => c.arr === cpArr)) cpShow(cpArr);
  }
  async function cpShow(arr) {
    cpArr = arr; store.set("cpArr", arr);
    document.querySelectorAll("#cp-laos .chip").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.arr === arr)));
    const c = cpCities.find((x) => x.arr === arr) || { city: arr, folder: "" }, grid = $("cp-grid");
    $("cp-city-box").hidden = false; grid.textContent = "";
    $("cp-head").textContent = `${c.city} 사진 불러오는 중...`; $("cp-sub").textContent = c.folder ? `PC 폴더: ${c.folder}` : "";
    try {
      const list = (await api("/api/city_photos?" + new URLSearchParams({ arr, peek: "1" }))).photos || [];
      if (cpArr !== arr) return;
      $("cp-head").textContent = `${c.city} · ${list.length}장`;
      if (!list.length) return grid.append(el("p", "", "아직 저장된 사진이 없어요. 폴더 열기를 눌러 사진을 넣어 주세요."));
      list.forEach((ph, i) => {
        const a = el("a"); a.href = ph.url; a.target = "_blank"; a.rel = "noopener"; a.title = "크게 보기";
        const img = el("img"); img.src = ph.url; img.loading = "lazy"; img.alt = `${c.city} 배경 사진 ${i + 1}`;
        a.append(img); grid.append(a);
      });
    } catch (e) { if (cpArr === arr) $("cp-head").textContent = `${c.city} 사진을 불러오지 못했어요: ${e.message}`; }
  }
  $("cp-open").addEventListener("click", () => { if (cpArr) api("/api/city_photos/open", { arr: cpArr }).catch((e) => alert(e.message)); });

  /* ---------- 메뉴 ---------- */
  function show(tab) {
    store.set("tab", tab);
    document.querySelectorAll(".dir-tabs [role=tab]").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.tab === tab)));
    $("search-view").hidden = tab !== "search"; $("top-view").hidden = tab !== "top"; $("photo-view").hidden = tab !== "photos";
    if (tab === "top") topRender();
    if (tab === "photos") cpOpen();
  }
  document.querySelectorAll(".dir-tabs [role=tab]").forEach((t) => t.addEventListener("click", () => show(t.dataset.tab)));

  /* ---------- 프로그램 끄기 ---------- */
  $("quit").addEventListener("click", async () => {
    let busy = false;
    try { const s = await api("/api/status?since=999999999"); busy = s.running || s.laos_running; } catch {}
    if (!confirm(busy ? "지금 검색이 진행 중이에요. 프로그램을 끄면 검색도 멈춥니다. 끌까요?" : "검색 프로그램을 끌까요?")) return;
    try { await api("/api/shutdown", {}); } catch {}
    document.body.innerHTML = '<div class="quit-done"><h1>프로그램을 껐어요</h1>' +
      "<p>이 탭은 닫아도 돼요. 다시 켜려면 바탕화면의 바로 가기나 start_flight_ui.vbs 를 실행하세요.</p></div>";
  });

  buildForm();
  show(["search", "top", "photos"].includes(store.get("tab")) ? store.get("tab") : "search");
  load().then(() => poll(true));
})();
