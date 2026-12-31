(() => {
  const $ = (id) => document.getElementById(id);
  const WD = ["일","월","화","수","목","금","토"];
  let cfg = null, rows = [], pollTimer = null, logNext = 0, wasRunning = false;
  // 맨 위 탭: "kr" 한국 출발 -> 일본 (예전 화면 그대로), "jp" 일본 출발 -> 한국 (출발·도착 공항을 맞바꾼 화면)
  let dir = "kr";

  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
  };

  const won = (n) => n.toLocaleString("ko-KR") + "원";
  const BOARD = window.BOARD; // 결과 거르기는 ui/board.js (폰 대시보드와 같이 씀)
  const { manwon, md } = BOARD;

  /* ---------- 한국/일본 탭 ---------- */
  // 저장 이름: 한국 탭은 예전 이름 그대로(저장된 조건이 그대로 이어지게), 일본 탭은 뒤에 .jp
  const key = (name) => (dir === "jp" ? name + ".jp" : name);
  // [출발 공항 목록, 도착 공항 목록]
  const sides = () => (dir === "jp" ? [cfg.japan, cfg.domestic] : [cfg.domestic, cfg.japan]);
  const TITLES = {
    kr: ["일본 항공권 최저가", "공항과 금액 기준을 고르면 네이버 항공권에서 직항 왕복 최저가를 찾아요."],
    jp: ["한국행 항공권 최저가", "일본에서 출발해 한국에 도착하는 직항 왕복 최저가를 네이버 항공권에서 찾아요."],
  };

  /* ---------- 칩 ---------- */
  function makeChips(container, items, selected, onChange) {
    container.textContent = "";
    items.forEach(([value, label]) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "chip"; b.textContent = label;
      b.setAttribute("role", "checkbox");
      b.dataset.value = value;
      b.setAttribute("aria-checked", selected.includes(value) ? "true" : "false");
      b.addEventListener("click", () => {
        b.setAttribute("aria-checked", b.getAttribute("aria-checked") === "true" ? "false" : "true");
        onChange();
      });
      container.appendChild(b);
    });
  }
  const picked = (container) =>
    [...container.querySelectorAll('[aria-checked="true"]')].map((b) => b.dataset.value);

  function currentForm() {
    return {
      direction: dir,
      airports: picked($("chips-dep")),
      destinations: picked($("chips-arr")),
      nights: picked($("chips-nights")).map(Number),
      weekend_max: Number($("weekend-max").value),
      weekday_max: Number($("weekday-max").value),
      days_ahead: Number($("days-ahead").value),
      days: Number($("days").value),
      workers: Number($("workers").value),
      insecure_ssl: $("insecure-ssl").checked,
      refresh: $("refresh").checked,
    };
  }
  function persist() { store.set(key("flightui.form"), currentForm()); }

  /* ---------- 결과 안내판 ---------- */
  function daysSince(ts) {
    if (!ts) return null;
    const t = Date.parse(ts);
    return Number.isFinite(t) ? Math.floor((Date.now() - t) / 86400000) : null;
  }

  function visibleRows() {
    const f = currentForm();
    // 조회용 공항은 왼쪽 검색 조건과 별개 (결과 위 '출발/도착' 칩)
    const hide = viewHidden();
    const res = BOARD.filter(rows, {
      dir, japan: Object.keys(cfg.japan),
      hideDep: hide.dep, hideArr: hide.arr, nights: f.nights,
      weekendMax: f.weekend_max, weekdayMax: f.weekday_max, today: cfg.today,
      onlyPeriod: $("only-period").checked, daysAhead: f.days_ahead, days: f.days,
      onlyToday: $("only-today").checked, bestPerDay: $("best-per-day").checked,
    });
    return Object.assign(res, { f });
  }

  function renderBoard() {
    if (!cfg) return;
    const res = visibleRows(), { all } = res;
    const okCount = all.filter((r) => r._ok).length;
    const onlyYt = $("only-uploaded").checked, onlyIg = $("only-reels").checked, onlyUp = onlyYt || onlyIg;
    // 두 체크를 다 켜면 유튜브와 인스타에 모두 올린 것만
    const keep = onlyUp ? (r) => (!onlyYt || !!window.UPLOADS.find(r)) && (!onlyIg || !!window.REELS.find(r)) : null;
    const list = BOARD.shown(all, $("only-ok").checked, $("sort").value, keep);

    $("board-title").textContent = okCount ? `기준 이하 ${okCount}건` : "기준 이하 항공권이 없어요";
    const cheapest = all.length ? all.reduce((m, r) => (r.price < m.price ? r : m)) : null;
    $("board-sub").textContent = BOARD.summary(res, $("only-today").checked);
    $("cols").style.display = list.length ? "" : "none";

    const box = $("rows");
    box.textContent = "";
    if (!list.length) {
      const e = document.createElement("div"); e.className = "empty";
      const s = document.createElement("strong"), p = document.createElement("p");
      if (!all.length) {
        s.textContent = "검색을 시작하면 여기에 결과가 나와요";
        p.textContent = "한 건씩 가격을 찾는 대로 바로 채워집니다.";
        e.append(s, p);
      } else if (onlyUp) {
        const what = onlyYt && onlyIg ? "유튜브와 인스타에 모두" : onlyIg ? "인스타에" : "유튜브에";
        const box = [onlyYt && "'유튜브 올린 것만'", onlyIg && "'인스타 올린 것만'"].filter(Boolean).join("·");
        s.textContent = `${what} 올린 항공권이 없어요`;
        p.textContent = `${box}을 끄거나 '기준 이하만'·'오늘 검색한 것만' 같은 다른 체크를 풀면 나올 수 있어요.`;
        e.append(s, p);
      } else {
        s.textContent = `지금 기준으로는 맞는 항공권이 없어요`;
        p.textContent = `가장 싼 표는 ${won(cheapest.price)}이에요. 최대 금액을 올리거나 '기준 이하만'을 끄면 볼 수 있어요.`;
        const btn = document.createElement("button"); btn.type = "button";
        btn.textContent = `${won(cheapest.price)}까지 보기`;
        btn.addEventListener("click", () => {
          const key = cheapest.weekend ? "weekend-max" : "weekday-max";
          $(key).value = Math.ceil(cheapest.price / 10000) * 10000;
          onMoneyChange();
        });
        e.append(s, p, btn);
      }
      box.appendChild(e);
      return;
    }

    list.forEach((r) => {
      const el = document.createElement("div");
      el.className = "flight " + (r._ok ? "ok" : "over");

      const d = document.createElement("div"); d.className = "f-date";
      d.textContent = md(r.dep_date);
      const wd = document.createElement("small");
      wd.textContent = r.dep_wd;
      if (["금","토","일"].includes(r.dep_wd)) wd.className = "we";
      d.appendChild(wd);

      const rt = document.createElement("div"); rt.className = "f-route";
      rt.textContent = `${r.dep_label} → ${r.arr_label}`;
      const fl = document.createElement("small"); fl.className = "f-flights";
      fl.textContent = (r.out_flight || r.in_flight) ? `가는 편 ${r.out_flight || "-"} · 오는 편 ${r.in_flight || "-"}` : "편명 없음 (다시 검색하면 채워져요)";
      rt.appendChild(fl);
      if (dir === "jp" && r.link) { // 일본 탭: 네이버에서 찾은 가격을 스카이스캐너 일본판에서 열어 봄
        const lk = document.createElement("a"); lk.className = "f-sky"; lk.href = r.link;
        lk.target = "_blank"; lk.rel = "noopener"; lk.textContent = "스카이스캐너에서 보기 ↗";
        rt.appendChild(lk);
      }
      if (r.partial) {
        // 연결이 끊겨 중간까지만 받은 가격: 늦게 오는 더 싼 요금이 빠졌을 수 있어 다음 검색 때 다시 확인한다
        const pt = document.createElement("small"); pt.className = "f-partial";
        pt.textContent = "여행사 응답을 다 받기 전 값이에요. 실제로는 조금 더 쌀 수 있어요.";
        rt.appendChild(pt);
      }

      const st = document.createElement("div"); st.className = "f-stay";
      const b = document.createElement("b"); b.textContent = `${r.nights}박${r.nights + 1}일`;
      st.append(b, ` ${md(r.ret_date)}(${r.ret_wd}) 귀국`);
      // 이 가격을 찾은 날. 3일 넘게 지난 가격은 눈에 띄게 표시
      const age = daysSince(r.scanned_at);
      if (r.scanned_at) {
        const found = document.createElement("small");
        found.className = age !== null && age >= 3 ? "f-found f-old" : "f-found";
        const when = age === 0 ? "오늘" : age === 1 ? "어제" : `${age}일 전`;
        found.textContent = `${md(r.scanned_at.slice(0, 10))} 조회` + (age !== null ? ` · ${when}` : "");
        found.title = `이 가격을 찾은 시각: ${r.scanned_at.replace("T", " ")}` +
          (age >= 3 ? "\n오래된 가격이에요. 고급 설정의 '새로 검색'을 켜고 다시 검색하면 갱신돼요." : "");
        st.append(" ", found);
      }

      const pr = document.createElement("div"); pr.className = "f-price r";
      pr.textContent = r.price.toLocaleString("ko-KR");
      const sm = document.createElement("small"); sm.textContent = "원"; pr.appendChild(sm);

      const a = document.createElement("button"); a.type = "button"; a.className = "f-open";
      a.textContent = "동영상 만들기"; a.style.cursor = "pointer";
      // 유튜브에 이미 올린 항공권: 줄을 초록으로, 구간 아래에 "✅ 유튜브 올림" 링크, 버튼은 "다시 만들기"(누르면 한 번 더 물어봐요)
      const up = window.UPLOADS.badge(r);
      if (up) {
        el.classList.add("up");
        rt.appendChild(up);
        if ((window.UPLOADS.find(r) || {}).same) { a.textContent = "다시 만들기"; a.classList.add("f-again"); }
      }
      // 인스타그램 릴스로도 올렸으면 "📷 인스타 올림" 링크를 하나 더 붙여요 (줄 색은 유튜브 기준 그대로)
      const ig = window.REELS.badge(r);
      if (ig) rt.appendChild(ig);
      a.addEventListener("click", () => { if (window.UPLOADS.confirmAgain(r)) makeShort(r); });

      el.append(d, rt, st, pr, a);
      box.appendChild(el);
    });
  }

  function downloadCsv() {
    const { all } = visibleRows();
    const list = ($("only-ok").checked ? all.filter((r) => r._ok) : all).sort((a, b) => a.price - b.price);
    const head = ["출발공항","도착공항","숙박","출발일","귀국일","가는 편명","오는 편명","주말/평일","가격(성인1인)","가격 찾은 날","부분 결과", dir === "jp" ? "스카이스캐너 링크" : "네이버항공권 링크"];
    const q = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const lines = [head.map(q).join(",")].concat(list.map((r) => [
      r.dep_label, r.arr_label, `${r.nights}박${r.nights + 1}일`,
      `${r.dep_date} (${r.dep_wd})`, `${r.ret_date} (${r.ret_wd})`, r.out_flight || "", r.in_flight || "",
      r.weekend ? "주말" : "평일", r.price, (r.scanned_at || "").replace("T", " "), r.partial ? "예" : "", r.link,
    ].map(q).join(",")));
    const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = dir === "jp" ? "naver_flights_japan_to_korea_results.csv" : "naver_flights_japan_results.csv";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  /* ---------- 서버 통신 ---------- */
  async function api(path, body) {
    const opt = body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    };
    const res = await fetch(path, opt);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
    return data;
  }
  /* ---------- 프로그램 끄기 (창 없이 켠 경우 끄는 방법) ---------- */
  async function quitProgram() {
    let running = false;
    try { const st = await api("/api/status?since=999999999"); running = !!(st.running || st.laos_running); } catch {}
    const msg = running
      ? "지금 검색이 진행 중이에요. 프로그램을 끄면 검색도 멈춥니다. 끌까요?"
      : "검색 프로그램을 끌까요?";
    if (!confirm(msg)) return;
    try { await api("/api/shutdown", {}); } catch {}
    document.body.innerHTML =
      '<div class="quit-done"><h1>프로그램을 껐어요</h1>' +
      "<p>이 탭은 닫아도 돼요. 다시 켜려면 바탕화면의 바로 가기나 start_flight_ui.vbs 를 실행하세요.</p></div>";
  }
  /* ---------- 조회용 공항 (검색 조건과 분리) ---------- */
  // 끈 공항만 저장해서, 새로 검색한 공항은 기본으로 보이게 한다.
  function viewHidden() {
    const v = store.get(key("flightui.viewAirports")) || {};
    return { dep: v.dep || [], arr: v.arr || [] };
  }
  function buildViewChips() {
    if (!cfg) return;
    const hide = viewHidden();
    const make = (box, names, key, side) => {
      const have = new Set(rows.map((r) => r[key]));
      const items = Object.keys(names).filter((c) => have.has(c)).map((c) => [c, names[c]]);
      makeChips(box, items, items.map(([c]) => c).filter((c) => !hide[side].includes(c)), () => {
        const on = picked(box);
        const h = viewHidden();
        h[side] = items.map(([c]) => c).filter((c) => !on.includes(c));
        store.set(key("flightui.viewAirports"), h);
        renderBoard();
      });
    };
    const [from, to] = sides();
    make($("view-dep"), from, "dep", "dep");
    make($("view-arr"), to, "arr", "arr");
    $("view-filter").hidden = !rows.some((r) => BOARD.dirOf(r, Object.keys(cfg.japan)) === dir);
  }

  async function loadResults() {
    try { rows = (await api("/api/results")).rows; buildViewChips(); renderBoard(); } catch {}
  }

  function fmtDur(sec) {
    if (sec < 60) return `${sec}초`;
    const m = Math.floor(sec / 60);
    return m < 60 ? `${m}분` : `${Math.floor(m / 60)}시간 ${m % 60}분`;
  }

  async function poll() {
    let s;
    try { s = await api(`/api/status?since=${logNext}`); } catch { return schedule(3000); }
    logNext = s.next;
    if (s.lines.length) {
      const box = $("logbox");
      const stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 20;
      box.textContent += s.lines.join("\n") + "\n";
      if (stick) box.scrollTop = box.scrollHeight;
    }
    const msg = $("status-msg"), meta = $("status-meta"), bar = $("bar"), fill = $("bar-fill");
    const notice = $("notice");
    notice.hidden = true;

    if (s.running) {
      const pct = s.total ? Math.min(100, Math.round((s.done / s.total) * 100)) : 0;
      bar.hidden = false; fill.style.width = pct + "%";
      msg.textContent = s.total ? `검색 중이에요 (${s.done}/${s.total}건)` : "네이버에 연결하는 중이에요";
      const waiting = s.hint === "server_wait";
      if (waiting) msg.textContent = `네이버 서버 오류로 잠시 쉬는 중이에요 (${s.done}/${s.total}건). 그대로 두면 이어서 검색해요.`;
      let eta = "";
      if (!waiting && s.done >= 3 && s.total > s.done) eta = ` · 남은 시간 약 ${fmtDur(Math.round((s.elapsed / s.done) * (s.total - s.done)))}`;
      meta.textContent = `경과 ${fmtDur(s.elapsed)}${eta}`;
      setRunning(true);
      loadResults();
      wasRunning = true;
      return schedule(2000);
    }
    setRunning(false);
    if (wasRunning || s.returncode !== null) {
      const ok = s.returncode === 0;
      bar.hidden = true;
      if (s.stopped) { msg.textContent = "검색을 중지했어요. 같은 조건으로 다시 시작하면 이어서 검색해요."; }
      else if (ok) { msg.textContent = "검색이 끝났어요."; }
      else { msg.textContent = "검색이 중간에 멈췄어요."; }
      if (s.db === "ok") msg.textContent += " DB에 자동 저장했어요.";
      else if (s.db === "fail") msg.textContent += " DB 자동 저장은 실패했어요(다음 검색 때 다시 올려요).";
      meta.textContent = s.elapsed ? `걸린 시간 ${fmtDur(s.elapsed)}` : "";
      if (s.hint === "ssl") {
        notice.hidden = false; notice.textContent = "인증서 검증에 실패했어요. 고급 설정에서 'SSL 인증서 검증 끄기'를 켜고 다시 시작하세요. ";
        const b = document.createElement("button"); b.type = "button"; b.textContent = "켜고 다시 시작";
        b.addEventListener("click", () => { $("insecure-ssl").checked = true; persist(); startSearch(); });
        notice.appendChild(b);
      } else if (s.hint === "server_error" && !s.stopped) {
        notice.hidden = false; notice.textContent = "네이버 서버 오류가 계속돼서 멈췄어요. 나중에 같은 조건으로 다시 시작하면 못 받은 것부터 이어서 검색해요.";
      } else if (!ok && !s.stopped) {
        notice.hidden = false; notice.textContent = "자세한 원인은 '진행 로그 보기'에서 확인할 수 있어요.";
      }
      if (wasRunning) loadResults();
      wasRunning = false;
    }
  }
  function schedule(ms) { clearTimeout(pollTimer); pollTimer = setTimeout(poll, ms); }

  function setRunning(on) {
    $("go").disabled = on;
    $("go").textContent = on ? "검색 중..." : "검색 시작";
    $("stop").hidden = !on;
  }

  async function startSearch() {
    const f = currentForm();
    $("form-error").textContent = "";
    try {
      await api("/api/start", f);
    } catch (e) { $("form-error").textContent = e.message; return; }
    persist();
    // 지금 검색하는 공항은 조회 칩에서 꺼져 있더라도 다시 보이게
    const h = viewHidden();
    store.set(key("flightui.viewAirports"), {
      dep: h.dep.filter((c) => !f.airports.includes(c)), arr: h.arr.filter((c) => !f.destinations.includes(c)) });
    buildViewChips(); renderBoard();
    logNext = 0; $("logbox").textContent = "";
    wasRunning = true; setRunning(true);
    $("status-msg").textContent = "네이버에 연결하는 중이에요";
    $("bar").hidden = false; $("bar-fill").style.width = "0%";
    schedule(800);
  }

  /* ---------- 입력 이벤트 ---------- */
  function onMoneyChange() {
    $("weekend-read").textContent = manwon(Number($("weekend-max").value));
    $("weekday-read").textContent = manwon(Number($("weekday-max").value));
    persist(); renderBoard();
  }
  function onChipChange() { persist(); renderBoard(); }

  // 고른 탭의 검색 조건을 왼쪽에 채운다. 일본 탭을 처음 열면 공항은 한국 탭 기본값을 맞바꾼 것,
  // 금액·숙박·기간은 한국 탭에서 쓰던 값으로 시작해요.
  function applyDir() {
    const [from, to] = sides();
    const kr = store.get("flightui.form") || {};
    const start = dir === "jp"
      ? Object.assign({}, cfg.defaults, kr, { airports: cfg.defaults.jp_airports, destinations: cfg.defaults.jp_destinations })
      : cfg.defaults;
    const d = Object.assign({}, start, store.get(key("flightui.form")) || {});
    const pick = (list, names) => list.filter((c) => c in names);

    makeChips($("chips-dep"), Object.entries(from), pick(d.airports || [], from), onChipChange);
    makeChips($("chips-arr"), Object.entries(to), pick(d.destinations || [], to), onChipChange);
    makeChips($("chips-nights"), [1,2,3,4,5].map((n) => [String(n), `${n}박${n + 1}일`]), d.nights.map(String), onChipChange);

    $("weekend-max").value = d.weekend_max; $("weekday-max").value = d.weekday_max;
    $("days-ahead").value = d.days_ahead; $("days").value = d.days; $("workers").value = d.workers;
    $("insecure-ssl").checked = !!d.insecure_ssl; $("refresh").checked = !!d.refresh;
    $("title").textContent = TITLES[dir][0]; $("lede").textContent = TITLES[dir][1];
    document.title = TITLES[dir][0];
    selectTab(dir);
    $("form-error").textContent = "";
    onMoneyChange();
  }
  function selectTab(name) { document.querySelectorAll(".dir-tabs [role=tab]").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.dir === name))); }
  /* ---------- 배경 사진 화면: 도시를 고르면 저장된 사진만 (city_photos.py) ---------- */
  const CP_KR = new Set(["ICN", "GMP", "PUS", "TAE", "CJJ"]);
  let cpArr = store.get("flightui.cpArr") || "", cpCities = [];
  function cpChips() {
    $("cp-jp").textContent = ""; $("cp-kr").textContent = "";
    for (const c of cpCities) {
      const b = document.createElement("button"); b.type = "button"; b.className = "chip"; b.dataset.arr = c.arr;
      b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(c.arr === cpArr));
      b.textContent = `${c.city} ${c.count}장`; b.title = `${c.city}(${c.arr})`;
      if (!c.count) b.classList.add("none");
      b.addEventListener("click", () => cpShow(c.arr));
      $(CP_KR.has(c.arr) ? "cp-kr" : "cp-jp").append(b);
    }
  }
  async function cpOpen() {
    $("cp-count").textContent = " 도시별 장수 불러오는 중...";
    try {
      cpCities = (await api("/api/city_photos/counts")).cities || [];
      const none = cpCities.filter((c) => !c.count).length;
      $("cp-count").textContent = none ? ` 빨간색은 사진이 없는 도시 (${none}곳)` : "";
      cpChips();
      if (cpCities.some((c) => c.arr === cpArr)) cpShow(cpArr);
    } catch (e) { $("cp-count").textContent = " 장수를 불러오지 못했어요: " + e.message; }
  }
  async function cpShow(arr) { // 보기만 해요 (peek=1: 영상에 쓴 것으로 적지 않아요)
    cpArr = arr; store.set("flightui.cpArr", arr);
    document.querySelectorAll("#photo-view .chip").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.arr === arr)));
    const c = cpCities.find((x) => x.arr === arr) || { city: arr, folder: "" };
    const grid = $("cp-grid");
    $("cp-city-box").hidden = false; grid.textContent = "";
    $("cp-head").textContent = `${c.city} 사진 불러오는 중...`;
    $("cp-sub").textContent = c.folder ? `PC 폴더: ${c.folder}` : "";
    try {
      const list = (await api("/api/city_photos?" + new URLSearchParams({ arr, peek: "1" }))).photos || [];
      if (cpArr !== arr) return; // 그 사이 다른 도시를 눌렀어요
      $("cp-head").textContent = `${c.city} · ${list.length}장`;
      if (!list.length) {
        const p = document.createElement("p"); p.textContent = "아직 저장된 사진이 없어요. 폴더 열기를 눌러 사진을 넣거나 폰 대시보드에서 올려 주세요.";
        return grid.append(p);
      }
      list.forEach((ph, i) => {
        const a = document.createElement("a"); a.href = ph.url; a.target = "_blank"; a.rel = "noopener"; a.title = "크게 보기";
        const img = document.createElement("img"); img.src = ph.url; img.loading = "lazy"; img.alt = `${c.city} 배경 사진 ${i + 1}`;
        a.append(img); grid.append(a);
      });
    } catch (e) { if (cpArr === arr) $("cp-head").textContent = `${c.city} 사진을 불러오지 못했어요: ${e.message}`; }
  }
  function showView(name) { // "search" 검색 화면 / "top" ui/top.js 의 TOP 5 화면 / "photos" 배경 사진 화면
    document.querySelector(".shell").hidden = name !== "search";
    $("top-view").hidden = name !== "top"; $("photo-view").hidden = name !== "photos";
  }
  function switchDir(next) {
    const wasTop = !$("top-view").hidden, wasPhotos = !$("photo-view").hidden;
    if (wasTop && next !== "top") TOP.close();
    if (next === "top") {
      selectTab("top"); showView("top");
      return TOP.open({ api, make: ytMake, hooks: videoHooks, dir, insecure: () => $("insecure-ssl").checked });
    }
    if (next === "photos") { selectTab("photos"); showView("photos"); return cpOpen(); }
    if (wasTop || wasPhotos) { showView("search"); selectTab(dir); if (wasTop) loadResults(); }
    if (next === dir) return;
    persist();
    dir = next; store.set("flightui.dir", dir);
    applyDir(); buildViewChips(); renderBoard();
  }

  async function init() {
    cfg = await api("/api/config");
    if (cfg.update_note) { const n = $("update-note"); n.textContent = "⚠ 최신 버전을 받지 못해서 예전 버전으로 켜졌어요. " + cfg.update_note; n.hidden = false; }
    dir = store.get("flightui.dir") === "jp" ? "jp" : "kr";
    applyDir();
    document.querySelectorAll(".dir-tabs [role=tab]").forEach((t) => t.addEventListener("click", () => switchDir(t.dataset.dir)));

    ["weekend-max", "weekday-max"].forEach((id) => $(id).addEventListener("input", onMoneyChange));
    ["days-ahead", "days", "workers", "insecure-ssl", "refresh"].forEach((id) => $(id).addEventListener("change", persist));
    const view = store.get("flightui.view") || {};
    $("only-period").checked = view.only_period !== false;
    $("best-per-day").checked = view.best_per_day !== false;
    $("only-today").checked = view.only_today === true;
    $("only-uploaded").checked = view.only_uploaded === true;
    $("only-reels").checked = view.only_reels === true;
    const saveView = () => store.set("flightui.view", {
      only_period: $("only-period").checked, best_per_day: $("best-per-day").checked, only_today: $("only-today").checked,
      only_uploaded: $("only-uploaded").checked, only_reels: $("only-reels").checked });
    ["only-period", "best-per-day", "only-today", "only-uploaded", "only-reels"].forEach((id) => $(id).addEventListener("change", () => { saveView(); renderBoard(); }));
    ["days-ahead", "days"].forEach((id) => $(id).addEventListener("input", renderBoard));
    $("only-ok").addEventListener("change", renderBoard);
    $("sort").addEventListener("change", renderBoard);
    $("csv").addEventListener("click", downloadCsv);
    $("cp-open").addEventListener("click", () => { if (cpArr) api("/api/city_photos/open", { arr: cpArr }).catch(() => {}); });
    $("form").addEventListener("submit", (e) => { e.preventDefault(); startSearch(); });
    $("stop").addEventListener("click", async () => { try { await api("/api/stop", {}); } catch {} schedule(300); });
    $("quit").addEventListener("click", quitProgram);

    await loadResults();
    poll();
    // 유튜브에 올린 쇼츠 기록 (자동·PC·폰). 서버(flight_ui.py → shorts_log.py)가 PC 기록과 Supabase 기록을 합쳐 줘요.
    window.UPLOADS.onChange(() => { renderBoard(); showUploadNote(); });
    window.UPLOADS.use({
      how: "pc",
      load: () => api("/api/shorts_uploads"),
      save: (e) => api("/api/shorts_uploads", e),
    });
    // 인스타그램 릴스로 올린 기록 (자동·PC·폰). 서버가 data/reels_uploads.json 과 Supabase 표 reels_uploads 를 합쳐 줘요.
    window.REELS.onChange(() => { renderBoard(); showUploadNote(); });
    window.REELS.use({
      how: "pc",
      load: () => api("/api/reels_uploads"),
      save: (e) => api("/api/reels_uploads", e),
    });
    // 인스타그램 릴스: 이 PC 의 flight_ui.py 가 올려요 (instagram_upload.py, 처음 한 번 instagram_setup.bat)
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
    // 새벽 자동 업로드 뒤에 화면을 다시 볼 때 표시가 새로 붙게
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { window.UPLOADS.refresh(); window.REELS.refresh(); loadResults(); } });
  }
  function showUploadNote() {
    const n = [window.UPLOADS.note(), window.REELS.note()].filter(Boolean).join(" · "), el = $("up-note");
    if (el) { el.textContent = n; el.hidden = !n; }
  }
  const TOP = window.TOP; // 주간 TOP 5 화면 (ui/top.js)
  const SHORTS = window.SHORTS; // 쇼츠 영상은 ui/shorts.js (폰 대시보드와 같이 씀)
  const ytMake = window.ytMake; // 유튜브 업로드까지 붙은 영상 만들기 (ui/shorts.js, 폰 대시보드와 같이 씀)

  // 영상 만들 때 서버에서 받아 오는 것들 (주간 TOP 5 화면 ui/top.js 도 같이 써요)
  const videoHooks = {
    history: async (r) => { const q = new URLSearchParams({ dep: r.dep, arr: r.arr, nights: r.nights, dep_date: r.dep_date });
      return (await (await fetch("/api/history?" + q)).json()).rows; },
    tts: async (text, voice) => {
      let res;
      try { res = await fetch("/api/tts?" + new URLSearchParams({ text, voice: voice || "" })); }
      catch { throw new Error("나레이션 서버에 연결할 수 없어요. start_flight_ui.bat 으로 로컬 서버를 켜 주세요."); }
      return SHORTS.readTts(res);
    },
    cityPhotos: async (arr) => { // 직접 넣어 둔 도시별 배경 사진 (city_photos.py)
      const res = await fetch("/api/city_photos?arr=" + encodeURIComponent(arr || "")), j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.error || "배경 사진 서버 오류 " + res.status);
      return j;
    },
    aiPhotos: async (arr) => { // 도착 도시의 AI 배경 그림 (OpenAI 키가 없으면 501 → Pexels 사진을 써요)
      const res = await fetch("/api/ai_photos?arr=" + encodeURIComponent(arr || "")), j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.error || "AI 그림 서버 오류 " + res.status);
      return j.photos || [];
    },
    photos: async (q) => {
      const res = await fetch("/api/photos?q=" + encodeURIComponent(q)), j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.error || "사진 서버 오류 " + res.status);
      return j.photos || [];
    },
  };
  const makeShort = (r) => ytMake(
    { dep: r.dep, arr: r.arr, dn: r.dep_label.split("(")[0], an: r.arr_label.split("(")[0], nights: r.nights, dep_date: r.dep_date, ret_date: r.ret_date,
      dwk: r.dep_wd, rwk: r.ret_wd, price: r.price, out_flight: r.out_flight, in_flight: r.in_flight, scanned_at: r.scanned_at, ok: r._ok,
      peers: SHORTS.peersOf(rows, r) }, // 같은 노선 다른 날짜 가격 (영상의 가격 비교 장면)
    videoHooks);

  // 영상 창의 목소리 칸 아래: ElevenLabs 키 넣기 (이 PC 의 shorts_config.json 에만 저장. 브라우저에는 남기지 않아요)
  (function elevenKeyUi() {
    const row = $("v-voice-row"); if (!row) return;
    const box = document.createElement("div"); box.id = "v-key-row"; box.hidden = true;
    box.style.cssText = "font-size:13px;margin:6px 0 0";
    box.innerHTML = '<span id="v-key-has" hidden>ElevenLabs 키 저장됨 <button type="button" id="v-key-edit">키 바꾸기</button></span>' +
      '<form id="v-key-form" hidden style="display:flex;gap:6px;align-items:center;flex-wrap:wrap"><label>ElevenLabs 키 <input id="v-key" type="password" autocomplete="new-password" placeholder="키를 붙여 넣으세요" style="width:18em"></label>' +
      '<button type="submit">저장</button></form><div id="v-key-msg"></div>';
    row.after(box);
    const form = $("v-key-form"), show = (has) => { box.hidden = false; $("v-key-has").hidden = !has; form.style.display = has ? "none" : "flex"; form.hidden = has; };
    fetch("/api/eleven_key").then((r) => r.json()).then((j) => show(!!j.has)).catch(() => {});
    $("v-key-edit").addEventListener("click", () => show(false));
    form.addEventListener("submit", async (e) => {
      e.preventDefault(); const m = $("v-key-msg"); m.textContent = "저장 중...";
      try {
        const res = await fetch("/api/eleven_key", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: $("v-key").value }) });
        const j = await res.json(); if (!res.ok) throw new Error(j.error || "서버 오류 " + res.status);
        $("v-key").value = ""; show(true); m.textContent = "저장했어요. 미리 듣기로 확인할게요."; $("v-try").click();
      } catch (err) { m.textContent = "⚠ " + err.message; }
    });
  })();

  init().catch((e) => { $("status-msg").textContent = "화면을 불러오지 못했어요: " + e.message; });
})();
