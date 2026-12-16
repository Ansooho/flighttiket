(() => {
  const $ = (id) => document.getElementById(id);
  const WD = ["일","월","화","수","목","금","토"];
  let cfg = null, rows = [], pollTimer = null, logNext = 0, wasRunning = false;

  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
  };

  const won = (n) => n.toLocaleString("ko-KR") + "원";
  function manwon(n) {
    if (!Number.isFinite(n) || n <= 0) return "";
    const man = Math.floor(n / 10000), rest = n % 10000;
    if (man === 0) return n.toLocaleString("ko-KR") + "원";
    return rest ? `${man}만 ${rest.toLocaleString("ko-KR")}원` : `${man}만원`;
  }
  function md(iso) { const [, m, d] = iso.split("-"); return `${m}/${d}`; }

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
  function persist() { store.set("flightui.form", currentForm()); }

  /* ---------- 결과 안내판 ---------- */
  function withinLimit(r, f) { return r.price <= (r.weekend ? f.weekend_max : f.weekday_max); }

  function addDays(iso, n) {
    const [y, m, d] = iso.split("-").map(Number);
    const t = new Date(Date.UTC(y, m - 1, d + n));
    return t.toISOString().slice(0, 10);
  }
  // 고른 검색 기간: [오늘+시작, 오늘+시작+기간)
  function periodRange(f) {
    const from = addDays(cfg.today, f.days_ahead || 0);
    return { from, to: addDays(from, Math.max(1, f.days || 1)) };
  }
  function daysSince(ts) {
    if (!ts) return null;
    const t = Date.parse(ts);
    return Number.isFinite(t) ? Math.floor((Date.now() - t) / 86400000) : null;
  }

  function visibleRows() {
    const f = currentForm();
    const inPeriod = $("only-period").checked;
    const onlyToday = $("only-today").checked;
    const { from, to } = periodRange(f);
    // 조회용 공항은 왼쪽 검색 조건과 별개 (결과 위 '출발/도착' 칩)
    const hide = viewHidden();
    let list = rows.filter((r) =>
      !hide.dep.includes(r.dep) && !hide.arr.includes(r.arr) && f.nights.includes(r.nights) &&
      (!inPeriod || (r.dep_date >= from && r.dep_date < to)) &&
      (!onlyToday || (r.scanned_at || "").slice(0, 10) === cfg.today));
    list.forEach((r) => (r._ok = withinLimit(r, f)));
    const total = list.length;
    // 같은 노선·같은 출발일이면 숙박일수 중 가장 싼 표 하나만 (가격이 같으면 짧은 숙박)
    let hidden = 0;
    if ($("best-per-day").checked) {
      const best = new Map();
      list.forEach((r) => {
        const k = `${r.dep}|${r.arr}|${r.dep_date}`, cur = best.get(k);
        if (!cur || r.price < cur.price || (r.price === cur.price && r.nights < cur.nights)) best.set(k, r);
      });
      hidden = list.length - best.size;
      list = [...best.values()];
    }
    return { all: list, f, total, hidden, range: inPeriod ? { from, to } : null };
  }

  function renderBoard() {
    if (!cfg) return;
    const { all, hidden, range } = visibleRows();
    const okCount = all.filter((r) => r._ok).length;
    const onlyOk = $("only-ok").checked;
    let list = onlyOk ? all.filter((r) => r._ok) : all.slice();
    if ($("sort").value === "date") list.sort((a, b) => a.dep_date.localeCompare(b.dep_date) || a.price - b.price);
    else list.sort((a, b) => a.price - b.price);

    $("board-title").textContent = okCount ? `기준 이하 ${okCount}건` : "기준 이하 항공권이 없어요";
    const cheapest = all.length ? all.reduce((m, r) => (r.price < m.price ? r : m)) : null;
    const scope = (range ? `${md(range.from)}~${md(addDays(range.to, -1))} 출발 ` : "") +
      ($("only-today").checked ? "오늘 검색한 " : "");
    const merged = hidden ? ` · 같은 날 다른 숙박 ${hidden}건 숨김` : "";
    $("board-sub").textContent = all.length
      ? `${scope}${all.length}건 중 최저가 ${won(cheapest.price)} (${md(cheapest.dep_date)} 출발)${merged}`
      : (range ? `${scope}기간에 검색된 가격이 없어요.` : "아직 검색된 가격이 없어요.");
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
      a.textContent = "동영상 만들기"; a.style.cursor = "pointer"; a.addEventListener("click", () => makeShort(r));

      el.append(d, rt, st, pr, a);
      box.appendChild(el);
    });
  }

  function downloadCsv() {
    const { all } = visibleRows();
    const list = ($("only-ok").checked ? all.filter((r) => r._ok) : all).sort((a, b) => a.price - b.price);
    const head = ["출발공항","도착공항","숙박","출발일","귀국일","가는 편명","오는 편명","주말/평일","가격(성인1인)","가격 찾은 날","부분 결과","네이버항공권 링크"];
    const q = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const lines = [head.map(q).join(",")].concat(list.map((r) => [
      r.dep_label, r.arr_label, `${r.nights}박${r.nights + 1}일`,
      `${r.dep_date} (${r.dep_wd})`, `${r.ret_date} (${r.ret_wd})`, r.out_flight || "", r.in_flight || "",
      r.weekend ? "주말" : "평일", r.price, (r.scanned_at || "").replace("T", " "), r.partial ? "예" : "", r.link,
    ].map(q).join(",")));
    const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "naver_flights_japan_results.csv";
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
    try { running = !!(await api("/api/status?since=999999999")).running; } catch {}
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
    const v = store.get("flightui.viewAirports") || {};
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
        store.set("flightui.viewAirports", h);
        renderBoard();
      });
    };
    make($("view-dep"), cfg.domestic, "dep", "dep");
    make($("view-arr"), cfg.japan, "arr", "arr");
    $("view-filter").hidden = !rows.length;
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
      let eta = "";
      if (s.done >= 3 && s.total > s.done) eta = ` · 남은 시간 약 ${fmtDur(Math.round((s.elapsed / s.done) * (s.total - s.done)))}`;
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
    store.set("flightui.viewAirports", {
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

  async function init() {
    cfg = await api("/api/config");
    const saved = store.get("flightui.form") || {};
    const d = Object.assign({}, cfg.defaults, saved);

    makeChips($("chips-dep"), Object.entries(cfg.domestic), d.airports, onChipChange);
    makeChips($("chips-arr"), Object.entries(cfg.japan), d.destinations, onChipChange);
    makeChips($("chips-nights"), [1,2,3,4,5].map((n) => [String(n), `${n}박${n + 1}일`]), d.nights.map(String), onChipChange);

    $("weekend-max").value = d.weekend_max; $("weekday-max").value = d.weekday_max;
    $("days-ahead").value = d.days_ahead; $("days").value = d.days; $("workers").value = d.workers;
    $("insecure-ssl").checked = !!d.insecure_ssl; $("refresh").checked = !!d.refresh;
    onMoneyChange();

    ["weekend-max", "weekday-max"].forEach((id) => $(id).addEventListener("input", onMoneyChange));
    ["days-ahead", "days", "workers", "insecure-ssl", "refresh"].forEach((id) => $(id).addEventListener("change", persist));
    const view = store.get("flightui.view") || {};
    $("only-period").checked = view.only_period !== false;
    $("best-per-day").checked = view.best_per_day !== false;
    $("only-today").checked = view.only_today === true;
    const saveView = () => store.set("flightui.view", {
      only_period: $("only-period").checked, best_per_day: $("best-per-day").checked, only_today: $("only-today").checked });
    ["only-period", "best-per-day", "only-today"].forEach((id) => $(id).addEventListener("change", () => { saveView(); renderBoard(); }));
    ["days-ahead", "days"].forEach((id) => $(id).addEventListener("input", renderBoard));
    $("only-ok").addEventListener("change", renderBoard);
    $("sort").addEventListener("change", renderBoard);
    $("csv").addEventListener("click", downloadCsv);
    $("form").addEventListener("submit", (e) => { e.preventDefault(); startSearch(); });
    $("stop").addEventListener("click", async () => { try { await api("/api/stop", {}); } catch {} schedule(300); });
    $("quit").addEventListener("click", quitProgram);

    await loadResults();
    poll();
  }
  const SHORTS = window.SHORTS; // 쇼츠 영상은 ui/shorts.js (폰 대시보드와 같이 씀)

  // ===== 유튜브 쇼츠 업로드 (YouTube Data API v3, 브라우저에서 구글 로그인) =====
  // 클라이언트 ID는 비밀값이 아니라서 여기에 적어도 되지만, 비워 두면 영상 창의 "유튜브 설정"에 붙여 넣은 값을 씁니다.
  const YT_CLIENT_ID = "939562985224-a6mp3pp37f65dvfqndbvs55r075783va.apps.googleusercontent.com";
  const YT = (() => {
    const SCOPE = "https://www.googleapis.com/auth/youtube.upload";
    const g = (id) => document.getElementById(id);
    const ls = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
    const cid = () => (g("yt-cid").value || YT_CLIENT_ID).trim();
    let gis = null, client = null, clientFor = "", pending = null, token = null, cur = null;
    try { const t = JSON.parse(sessionStorage.getItem("yt_tok")); if (t && t.exp > Date.now()) token = t; } catch {}

    g("yt-cid").value = ls.get("yt_cid") || "";
    g("yt-auto").checked = ls.get("yt_auto") === "1";
    g("yt-priv").value = ls.get("yt_priv") || "private";
    g("yt-cid").addEventListener("change", () => { ls.set("yt_cid", g("yt-cid").value.trim()); client = null; loadGis(); });
    g("yt-auto").addEventListener("change", () => { ls.set("yt_auto", g("yt-auto").checked ? "1" : "0"); loadGis(); });
    g("yt-priv").addEventListener("change", () => ls.set("yt_priv", g("yt-priv").value));
    const msg = (t, html) => { const m = g("yt-msg"); if (html) m.innerHTML = t; else m.textContent = t; };

    function loadGis() {
      if (!cid()) return Promise.reject(new Error("유튜브 설정에 OAuth 클라이언트 ID를 먼저 넣어 주세요."));
      if (window.google && google.accounts && google.accounts.oauth2) return Promise.resolve();
      return gis || (gis = new Promise((ok, no) => {
        const s = document.createElement("script"); s.src = "https://accounts.google.com/gsi/client"; s.async = true;
        s.onload = ok; s.onerror = () => { gis = null; no(new Error("구글 로그인 스크립트를 불러오지 못했어요.")); };
        document.head.append(s);
      }));
    }
    // 팝업 차단을 피하려면 버튼을 누른 그 순간(사용자 동작 안)에 호출돼야 해요.
    function getToken() {
      if (token && token.exp > Date.now() + 60000) return Promise.resolve(token.t);
      if (!(window.google && google.accounts && google.accounts.oauth2)) {
        return loadGis().then(() => Promise.reject(new Error("구글 로그인을 준비했어요. 한 번 더 눌러 주세요.")));
      }
      if (!client || clientFor !== cid()) {
        clientFor = cid();
        client = google.accounts.oauth2.initTokenClient({
          client_id: clientFor, scope: SCOPE,
          callback: (r) => {
            const p = pending; pending = null; if (!p) return;
            if (r.error || !r.access_token) return p.no(new Error("구글 로그인 실패: " + (r.error_description || r.error || "토큰 없음")));
            if (!google.accounts.oauth2.hasGrantedAllScopes(r, SCOPE)) return p.no(new Error("유튜브 업로드 권한에 체크해 주세요."));
            token = { t: r.access_token, exp: Date.now() + (Number(r.expires_in) || 3600) * 1000 };
            try { sessionStorage.setItem("yt_tok", JSON.stringify(token)); } catch {}
            p.ok(token.t);
          },
          error_callback: (e) => { const p = pending; pending = null; p && p.no(new Error(e && e.type === "popup_closed" ? "구글 로그인 창이 닫혔어요." : "구글 로그인 창을 열지 못했어요 (팝업 차단 확인).")); },
        });
      }
      return new Promise((ok, no) => { pending = { ok, no }; client.requestAccessToken({ prompt: "" }); });
    }

    function meta(r) {
      const price = r.price.toLocaleString("ko-KR"), md = (d) => d.slice(5).replace("-", "/");
      let title = `${r.dn}→${r.an} 왕복 ${price}원 ✈ ${md(r.dep_date)}~${md(r.ret_date)} ${r.nights}박${r.nights + 1}일 #Shorts`;
      if (title.length > 100) title = title.slice(0, 100);
      const a = r.dep_date.replaceAll("-", ""), b = r.ret_date.replaceAll("-", "");
      const link = `https://flight.naver.com/flights/international/${r.dep}:airport-${r.arr}:airport-${a}/${r.arr}:airport-${r.dep}:airport-${b}?adult=1&isDirect=true&fareType=Y`;
      const description = [
        `${r.dn}(${r.dep}) ↔ ${r.an}(${r.arr}) 직항 왕복 ${price}원`,
        `가는 날 ${r.dep_date}(${r.dwk}) · 오는 날 ${r.ret_date}(${r.rwk}) · ${r.nights}박 ${r.nights + 1}일`,
        `성인 1명 · 일반석 · 왕복 총액 기준. 가격은 수집 시점 기준이며 바뀔 수 있어요.`,
        "", "네이버 항공권에서 확인: " + link, ...(r.credits ? ["", r.credits.replace("Photos:", "사진:")] : []), "", "#Shorts #일본여행 #항공권특가 #" + r.an + "여행",
      ].join("\n");
      return { snippet: { title, description, tags: ["일본여행", "항공권", "특가", r.dn, r.an, "Shorts"], categoryId: "19", defaultLanguage: "ko", defaultAudioLanguage: "ko" },
        status: { privacyStatus: g("yt-priv").value, selfDeclaredMadeForKids: false } };
    }

    function upload(tok, blob, r) {
      return new Promise((ok, no) => {
        const x = new XMLHttpRequest();
        x.open("POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status");
        x.setRequestHeader("Authorization", "Bearer " + tok);
        x.setRequestHeader("Content-Type", "application/json; charset=UTF-8");
        x.setRequestHeader("X-Upload-Content-Type", blob.type || "video/webm");
        x.setRequestHeader("X-Upload-Content-Length", String(blob.size));
        x.onerror = () => no(new Error("네트워크 오류"));
        x.onload = () => {
          const loc = x.getResponseHeader("Location");
          if (x.status !== 200 || !loc) return no(apiErr(x));
          const y = new XMLHttpRequest(); y.open("PUT", loc);
          y.setRequestHeader("Authorization", "Bearer " + tok);
          y.setRequestHeader("Content-Type", blob.type || "video/webm");
          y.upload.onprogress = (e) => e.lengthComputable && msg(`유튜브에 올리는 중... ${Math.round(e.loaded / e.total * 100)}%`);
          y.onerror = () => no(new Error("업로드 중 네트워크 오류"));
          y.onload = () => { if (y.status === 200 || y.status === 201) { try { return ok(JSON.parse(y.responseText)); } catch {} } no(apiErr(y)); };
          y.send(blob);
        };
        x.send(JSON.stringify(meta(r)));
      });
    }
    function apiErr(x) {
      let m = "", why = "";
      try { const e = JSON.parse(x.responseText).error; m = e.message; why = (e.errors && e.errors[0] && e.errors[0].reason) || ""; } catch {}
      if (x.status === 401) { token = null; try { sessionStorage.removeItem("yt_tok"); } catch {} return new Error("구글 로그인이 만료됐어요. 업로드 버튼을 다시 눌러 주세요."); }
      if (why === "quotaExceeded") return new Error("오늘 유튜브 API 할당량을 다 썼어요. 내일 다시 시도해 주세요.");
      if (why === "youtubeSignupRequired") return new Error("이 구글 계정에 유튜브 채널이 없어요. 유튜브에서 채널을 먼저 만들어 주세요.");
      return new Error(`업로드 실패 (${x.status}) ${m}`);
    }

    async function send(tokP) {
      if (!cur || !cur.blob) return;
      const b = g("yt-up"); b.disabled = true;
      try {
        msg("구글 로그인 확인 중...");
        const tok = await tokP;
        msg("유튜브에 올리는 중... 0%");
        const v = await upload(tok, cur.blob, cur.row);
        const url = "https://youtube.com/shorts/" + encodeURIComponent(v.id);
        const priv = { private: "비공개", unlisted: "일부 공개", public: "공개" }[(v.status && v.status.privacyStatus) || g("yt-priv").value] || "";
        msg(`✅ 업로드 완료 (${priv}) · <a href="${url}" target="_blank" rel="noopener">${url}</a>`, true);
        cur.done = true; b.hidden = true;
      } catch (e) { msg("⚠ " + e.message); b.hidden = false; }
      finally { b.disabled = false; }
    }
    g("yt-up").addEventListener("click", () => { let p; try { p = getToken(); } catch (e) { p = Promise.reject(e); } send(p); });
    if (cid() && g("yt-auto").checked) loadGis().catch(() => {});

    return {
      // "동영상 만들기"를 누른 순간 호출: 자동 업로드가 켜져 있으면 녹화 전에 로그인을 끝내 둬요(녹화 중 화면 전환 방지).
      start(row) {
        cur = { row }; g("yt-up").hidden = true; msg("");
        if (!g("yt-auto").checked) return null;
        let p; try { p = getToken(); } catch (e) { p = Promise.reject(e); }
        cur.tok = p; p.catch(() => {});
        return p.then(() => {}, (e) => { msg("⚠ 자동 업로드 준비 실패: " + e.message + " (영상이 완성되면 업로드 버튼으로 올릴 수 있어요)"); cur.tok = null; });
      },
      finished(blob) {
        if (!cur) return; cur.blob = blob;
        if (cur.tok) send(cur.tok); else g("yt-up").hidden = false;
      },
    };
  })();
  function ytMake(row, hooks) { return SHORTS.make(row, { ...hooks, before: YT.start(row), done: (b) => YT.finished(b) }); }

  const makeShort = (r) => ytMake(
    { dep: r.dep, arr: r.arr, dn: r.dep_label.split("(")[0], an: r.arr_label.split("(")[0], nights: r.nights, dep_date: r.dep_date, ret_date: r.ret_date,
      dwk: r.dep_wd, rwk: r.ret_wd, price: r.price, out_flight: r.out_flight, in_flight: r.in_flight, scanned_at: r.scanned_at, ok: r._ok },
    {
      history: async () => { const q = new URLSearchParams({ dep: r.dep, arr: r.arr, nights: r.nights, dep_date: r.dep_date });
        return (await (await fetch("/api/history?" + q)).json()).rows; },
      tts: async (text) => {
        let res;
        try { res = await fetch("/api/tts" + "?text=" + encodeURIComponent(text)); }
        catch { throw new Error("나레이션 서버에 연결할 수 없어요. start_flight_ui.bat 으로 로컬 서버를 켜 주세요."); }
        return SHORTS.readTts(res);
      },
      photos: async (q) => {
        const res = await fetch("/api/photos?q=" + encodeURIComponent(q)), j = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(j.error || "사진 서버 오류 " + res.status);
        return j.photos || [];
      },
    });

  init().catch((e) => { $("status-msg").textContent = "화면을 불러오지 못했어요: " + e.message; });
})();
