// 주간 TOP 5 화면 ("TOP 5 영상" 탭). 출발하는 주를 고르면 저장된 가격의 도시별 최저가 순위를 보여 주고,
// 사람이 확인한 뒤 [영상 만들기] → 영상 창의 [유튜브 업로드]를 눌러 올려요. 순위는 서버(top_shorts.py)가 뽑아요.
window.TOP = (() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const DIRS = [["kr", "일본행 (한국어 영상)"], ["jp", "한국행 (일본어 영상)"]];
  const md = (iso) => { const [, m, d] = iso.split("-"); return `${+m}/${+d}`; };
  const won = (n) => n.toLocaleString("ko-KR");
  let env = null, sel = { dir: "kr", week: "", dep: "" }, data = null, timer = null, asked = 0, opened = false;

  // 하나만 고르는 칩
  function chips(box, items, value, pick) {
    box.textContent = "";
    items.forEach(([v, label, title]) => {
      const b = el("button", "chip", label); b.type = "button"; if (title) b.title = title;
      b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(v === value));
      b.addEventListener("click", () => pick(v));
      box.appendChild(b);
    });
  }
  const choose = (change) => { Object.assign(sel, change); load(); };

  function note(text, bad) { const m = $("top-msg"); m.textContent = text; m.classList.toggle("bad", !!bad); }

  async function load() {
    clearTimeout(timer);
    const my = ++asked; // 칩을 빠르게 바꿨을 때 늦게 온 예전 답은 버려요
    let d;
    try { d = await env.api("/api/top?" + new URLSearchParams(sel)); }
    catch (e) { if (my === asked) note("순위를 불러오지 못했어요: " + e.message, true); return; }
    if (my !== asked) return;
    data = d; sel = { dir: d.dir, week: d.week, dep: d.dep };
    render();
    if (d.check.running) timer = setTimeout(load, 2000);
  }

  function itemRow(r, i) {
    const e = el("div", "flight top-row" + (r.fresh ? " ok" : ""));
    const rt = el("div", "f-route", `${r.dn}(${r.dep}) → ${r.an}(${r.arr})`);
    rt.appendChild(el("small", "f-flights", r.out_flight || r.in_flight ? `가는 편 ${r.out_flight || "-"} · 오는 편 ${r.in_flight || "-"}` : "편명 없음"));
    const st = el("div", "f-stay"); st.append(el("b", "", `${md(r.dep_date)}(${r.dwk}) ~ ${md(r.ret_date)}(${r.rwk})`), ` ${r.nights}박${r.nights + 1}일`);
    st.appendChild(el("small", "top-state" + (r.fresh ? " good" : ""),
      r.fresh ? `✓ 오늘 ${r.scanned_at.slice(11, 16)}에 확인한 가격` : `${md(r.scanned_at.slice(0, 10))}에 검색한 가격` + (r.partial ? " (빠른 확인 값)" : "")));
    const pr = el("div", "f-price r", won(r.price)); pr.appendChild(el("small", "", "원"));
    const a = el("a", "f-open", data.dir === "jp" ? "스카이스캐너 ↗" : "네이버 ↗"); a.href = r.link; a.target = "_blank"; a.rel = "noopener";
    e.append(el("div", "top-rank", String(i + 1)), rt, st, pr, a);
    return e;
  }

  function render() {
    const d = data, week = d.weeks.find((w) => w.from === d.week), c = d.check, n = d.items.length, box = $("top-rows");
    chips($("top-dir"), DIRS, d.dir, (v) => choose({ dir: v, dep: "", week: "" }));
    chips($("top-dep"), [["", "전체"], ...d.deps.map((x) => [x.code, x.label])], d.dep, (v) => choose({ dep: v }));
    chips($("top-week"), d.weeks.map((w) => [w.from, `${w.uploaded ? "✅ " : ""}${w.label} ${md(w.from)}~${md(w.to)} (${w.days}일)`, w.uploaded ? "이미 올린 순위예요" : ""]), d.week, (v) => choose({ week: v }));
    box.textContent = ""; $("top-up").textContent = "";
    const stale = d.items.filter((r) => !r.fresh).length, mine = c.what && c.what.dir === d.dir && c.what.week === d.week && c.what.dep === d.dep;
    $("top-check").disabled = !n || c.running || d.items.every((r) => r.recent);
    $("top-make").disabled = !d.row || c.running;
    $("top-bar").hidden = !c.running;
    if (!week) {
      $("top-title").textContent = "순위를 만들 가격이 없어요"; $("top-sub").textContent = "";
      return note("최근 14일 안에 검색한 가격으로 순위를 만들어요. 먼저 한국·일본 탭에서 검색해 주세요.");
    }
    const from = d.dep ? d.deps.find((x) => x.code === d.dep).label + " 출발 " : "";
    $("top-title").textContent = `${week.label} ${from}${d.dir === "jp" ? "한국행" : "일본행"} TOP ${n}`;
    $("top-sub").textContent = `${md(week.from)}~${md(week.to)} 중 ${week.days}일의 출발편을 비교했어요. 도시마다 가장 싼 표 하나씩이에요.`;
    d.items.forEach((r, i) => box.appendChild(itemRow(r, i)));
    if (week.uploaded) {
      const a = el("a", "up-badge", `✅ ${md(week.uploaded.at.slice(0, 10))}에 유튜브 올림`);
      a.href = "https://youtube.com/shorts/" + encodeURIComponent(week.uploaded.video_id); a.target = "_blank"; a.rel = "noopener"; $("top-up").appendChild(a);
    }

    if (c.running) {
      $("top-bar").firstElementChild.style.width = (c.total ? Math.round((c.done / c.total) * 100) : 0) + "%";
      note((mine ? "네이버에서 지금 가격을 확인하는 중이에요" : "다른 순위의 가격을 확인하는 중이에요") + ` (${c.done}/${c.total}). 표 하나에 1~3분 걸리고, 순위가 바뀌면 새로 든 표도 이어서 확인해요.`);
    } else if (n < d.min) note(`도시가 ${n}곳뿐이라 영상을 만들 수 없어요. ${d.min}곳은 있어야 하니, 이 주에 출발하는 표를 더 검색해 주세요.`, true);
    else if (mine && c.error) note("가격을 확인하다 멈췄어요: " + c.error, true);
    else if (mine && c.failed && stale) note(`${stale}개는 네이버에서 확인하지 못했어요. 잠시 뒤 다시 눌러 주세요.`, true);
    else if (stale) note(`${stale}개는 예전에 검색한 가격이라 지금과 다를 수 있어요. 올리기 전에 다시 확인하는 걸 권해요.`);
    else note(d.items.every((r) => r.recent) ? "모두 방금 확인한 가격이에요. 목록이 괜찮으면 영상을 만드세요."
      : "모두 오늘 확인한 가격이에요. 그사이 바뀌었을 수 있으니, 실제와 다르면 다시 확인을 누르세요.");
  }

  async function check() {
    $("top-check").disabled = true;
    try { await env.api("/api/top/check", { ...sel, insecure_ssl: env.insecure() }); }
    catch (e) { $("top-check").disabled = false; return note(e.message, true); }
    load();
  }

  function make() {
    const d = data, week = d.weeks.find((w) => w.from === d.week), stale = d.items.filter((r) => !r.fresh).length, ask = [];
    if (week.uploaded) ask.push(`이 순위는 ${md(week.uploaded.at.slice(0, 10))}에 이미 올렸어요.`);
    if (stale) ask.push(`${stale}개는 예전에 검색한 가격이라 지금과 다를 수 있어요.`);
    if (ask.length && !confirm(ask.join("\n") + "\n그래도 영상을 만들까요?")) return;
    env.make(structuredClone(d.row), { ...env.hooks,
      uploaded: (v) => env.api("/api/top/uploaded", { dir: d.dir, key: d.row.top_theme.key, video_id: v.id }).then(load, (e) => note("올린 기록을 남기지 못했어요: " + e.message, true)) });
  }

  return {
    // e: {api, make(ytMake), hooks(나레이션·사진), dir(보던 탭), insecure()}
    open(e) {
      env = e;
      if (!opened) { opened = true; sel.dir = e.dir; $("top-check").addEventListener("click", check); $("top-make").addEventListener("click", make); }
      load();
    },
    close() { clearTimeout(timer); asked++; },
  };
})();
