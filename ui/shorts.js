// ===== 쇼츠 영상 만들기 (Canvas 녹화 + 나레이션 + 여행지 사진) =====
// PC 검색 화면(ui/index.html)과 폰 대시보드(index.html)가 이 파일 하나를 같이 씁니다.
// 페이지에 id가 vd, vc, vv, vs, vdl, vclose 인 영상 창(dialog)이 먼저 있어야 해요.
//
// SHORTS.make(row, hooks)
//   hooks.history(row)  -> 같은 노선·날짜의 이전 가격 [{price, scanned_at}]  (없어도 됨)
//   hooks.tts(text, voice) -> SHORTS.readTts(fetch 응답) 의 결과 {audio, align, note, voice}  (ArrayBuffer 도 받음)
//                         voice 는 영상 창에서 고른 목소리("", "edge:이름", "xi:ID"). 서버에 그대로 넘겨 주세요.
//   hooks.photos(query) -> [{url, by, link}]  Pexels 사진 목록 (없거나 실패하면 위키미디어 공용 사진, 그것도 안 되면 그림 배경)
//   hooks.cityPhotos(arr) -> (선택) {photos:[{url}], count}  직접 저장해 둔 도시별 배경 사진 (city_photos.py, 오래 안 쓴 것부터). 맨 먼저 써요
//   hooks.noPhoto        -> (선택) 그 도시 사진이 하나도 없을 때: 없음(물어봐요) | "skip"(안 만들어요) | "pexels"(그냥 Pexels 사진)
//   hooks.aiPhotos(arr) -> (선택) [{url, by, link}]  도착 도시의 AI 배경 그림 (OpenAI, ai_photos.py, 기본은 꺼짐). 있으면 Pexels 보다 먼저, 모자라면 Pexels 로 채워요
//   hooks.before        -> 녹화 전에 기다릴 Promise (유튜브 로그인)
//   hooks.steps          -> (선택) 실시간 녹화 대신 한 장면씩 넘기기 {audio(wav), frame(jpeg), finish() -> 영상 Blob}
//   hooks.done(blob, {silent, missing, cover}) -> 완성된 영상, 빠진 나레이션 수, 표지 JPEG(썸네일용, 없으면 null)
//   row.made            -> 같은 도시로 이미 올린 쇼츠 수 (자동 업로드가 알려 줘요. 없으면 UPLOADS 기록으로 세요)
//   hooks.again()       -> "이 목소리로 다시 만들기"·"다른 주제로 다시 만들기"를 눌렀을 때 (없으면 같은 hooks로 다시 만들어요)
//
// window.ytMake(row, hooks): 위 SHORTS.make 에 유튜브 업로드를 붙인 것 (파일 아래쪽). 두 화면은 이걸 불러요.
window.SHORTS = (() => {
  const W = 1080, H = 1920, FPS = 30, BASE = 1700;
  const FONT_KO = '"Malgun Gothic","Apple SD Gothic Neo","Noto Sans KR","Noto Sans CJK KR",sans-serif';
  // 일본어 영상(일본 출발 -> 한국행)은 일본어 글꼴을 먼저 (한국 글꼴에는 없는 일본 한자가 있어요)
  const FONT_JA = '"Yu Gothic UI","Yu Gothic","Meiryo","Hiragino Sans","Hiragino Kaku Gothic ProN","Noto Sans JP","Noto Sans CJK JP",' + FONT_KO;
  let FONT = FONT_KO; // draw()/cover() 가 영상 언어에 맞춰 바꿔요
  // 영상마다 달라지는 색 (setLook 이 바꿔요): 밝은 강조색, 진한 강조색, 강조색 위 글자, 자막 강조, 유리판 바탕(rgb), 작은 글씨
  const PALS = [
    ["#f8e3a3", "#c99a3d", "#12163a", "#ffe14d", "8,10,30", "#e6d6ad"], // 금색 (원래 색)
    ["#ffd0c2", "#ff6f61", "#3a0f16", "#ffd166", "36,10,20", "#f7d9d0"], // 산호
    ["#cfe9ff", "#4aa3f0", "#0a2342", "#7fe3ff", "6,18,42", "#d3e4f5"], // 하늘
    ["#c9f7e3", "#2fbf8f", "#06302a", "#ffe14d", "4,28,28", "#cfeadf"], // 민트
    ["#e9d9ff", "#a57bf5", "#22104a", "#ffb3f0", "24,10,46", "#e0d5f0"], // 보라
    ["#f0ffb8", "#a9d62f", "#1e2c05", "#e4ff5c", "16,24,6", "#e2ebc4"], // 라임
    ["#ffd3e6", "#f0569b", "#3d0a26", "#ffe14d", "40,8,28", "#f3d5e2"], // 분홍
  ];
  let [G1, G2, NAVY, HL, TINT, SOFT] = PALS[0], LOOK = null;
  function setLook(I) { // draw()/cover() 가 매번 불러요: 글꼴, 색, 배치
    FONT = I.ja ? FONT_JA : FONT_KO; LOOK = I.who ? { ...I.look, oy: 0 } : I.look; [G1, G2, NAVY, HL, TINT, SOFT] = PALS[LOOK.pal];
  }
  const LEAD = 0.3, TAIL = 0.45; // 장면 시작 뒤 말 시작까지, 말 끝난 뒤 다음 장면까지 (초)
  const clamp = (x) => Math.min(1, Math.max(0, x)), ease = (x) => 1 - Math.pow(1 - clamp(x), 3);
  const back = (x) => { x = clamp(x); return 1 + 2.70158 * Math.pow(x - 1, 3) + 1.70158 * Math.pow(x - 1, 2); };
  const AIR = { MM: "피치항공", LJ: "진에어", ZE: "이스타항공", "7C": "제주항공", BX: "에어부산", TW: "티웨이항공", RS: "에어서울", OZ: "아시아나항공", KE: "대한항공", RF: "에어로케이", JL: "일본항공", NH: "ANA", GK: "젯스타재팬", BC: "스카이마크", QV: "라오항공" };
  const LM = { UKB: "tower", HIJ: "castle", MYJ: "castle", KKJ: "castle", HND: "tower", KIX: "castle+tower", NGO: "castle", OKA: "castle", FUK: "tower", NRT: "tower" };
  // Pexels 검색어 (도착 공항별로 두 가지를 섞어서 장면마다 다른 분위기)
  const PHOTO_Q = {
    KIX: ["Osaka Dotonbori", "Osaka castle"], FUK: ["Fukuoka", "Fukuoka city night"], NRT: ["Tokyo street", "Tokyo night"], HND: ["Tokyo street", "Tokyo night"],
    CTS: ["Sapporo", "Hokkaido"], OKA: ["Okinawa beach", "Okinawa"], NGO: ["Nagoya castle", "Nagoya"], OIT: ["Beppu onsen", "Oita Japan"],
    KMJ: ["Kumamoto castle", "Kumamoto"],
    UKB: ["Kobe Port Tower", "Kobe Japan"], HIJ: ["Hiroshima", "Miyajima torii"], FSZ: ["Mount Fuji Shizuoka", "Shizuoka tea field"],
    MYJ: ["Matsuyama Castle Japan", "Dogo Onsen"], TAK: ["Ritsurin Garden", "Takamatsu Japan"], KOJ: ["Sakurajima", "Kagoshima"],
    KKJ: ["Kitakyushu", "Kokura Castle"], SDJ: ["Sendai Japan", "Matsushima Japan"], HSG: ["Saga Japan", "Japanese onsen town"],
    YGJ: ["Tottori Sand Dunes", "Mount Daisen"],
    // 일본 출발 -> 한국 도착 노선 (대시보드 '일본' 탭)
    ICN: ["Seoul street", "Seoul night"], GMP: ["Seoul street", "Seoul night"], PUS: ["Busan Haeundae", "Busan night"],
    TAE: ["Daegu Korea", "Daegu night"], CJJ: ["Cheongju Korea", "Korea countryside"],
    // 인천 출발 -> 라오스 (라오스 화면)
    VTE: ["Vientiane Laos", "Mekong sunset Laos"],
  };
  // 한국 공항에 도착하는 노선(일본 출발)이면 영상의 '일본 특가' 문구를 '한국행 특가'로 바꿔요
  const KOREA = ["ICN", "GMP", "PUS", "TAE", "CJJ"];
  const toKorea = (r) => !!r && KOREA.includes(r.arr);
  // 라오스 도착 노선(라오스 화면)이면 '라오스 특가'
  const LAOS = ["VTE"];
  const toLaos = (r) => !!r && LAOS.includes(r.arr);
  const dealWord = (r) => (toKorea(r) ? "한국행" : toLaos(r) ? "라오스" : "일본");
  // ---------- 일본어 영상 (일본 출발 -> 한국 도착: 일본 시청자용) ----------
  // 나레이션·자막·화면 글자·유튜브 제목/설명을 일본어로, 가격은 엔화 환산(목안)과 원화를 같이 보여 줘요.
  const JA_CITY = { FUK: "福岡", KIX: "大阪", NRT: "東京", HND: "東京", CTS: "札幌", OKA: "沖縄", NGO: "名古屋", OIT: "大分", KMJ: "熊本",
    UKB: "神戸", HIJ: "広島", FSZ: "静岡", MYJ: "松山", TAK: "高松", KOJ: "鹿児島", KKJ: "北九州", SDJ: "仙台", HSG: "佐賀", YGJ: "米子",
    ICN: "ソウル", GMP: "ソウル", PUS: "プサン", TAE: "テグ", CJJ: "チョンジュ" };
  const JA_WD = { 일: "日", 월: "月", 화: "火", 수: "水", 목: "木", 금: "金", 토: "土" };
  const jaWd = (w) => JA_WD[w] || w;
  const JA_AIR = { MM: "ピーチ", LJ: "ジンエアー", ZE: "イースター航空", "7C": "チェジュ航空", BX: "エアプサン", TW: "ティーウェイ航空", RS: "エアソウル",
    OZ: "アシアナ航空", KE: "大韓航空", RF: "エアロK", JL: "日本航空", NH: "ANA", GK: "ジェットスター・ジャパン", BC: "スカイマーク" };
  // 원 -> 엔 (r.jpy = {rate, date, src} 가 있을 때만, 10엔 단위). 없으면 원화 그대로 "ウォン" 으로 보여 줘요.
  const jaYen = (r, n) => (r && r.jpy && r.jpy.rate > 0 ? Math.round((n * r.jpy.rate) / 10) * 10 : null);
  const jaNum = (r, n) => { const y = jaYen(r, n); return y === null ? n.toLocaleString("ko-KR") : y.toLocaleString("ja-JP"); };
  const jaUnit = (r) => (jaYen(r, 1) === null ? "ウォン" : "円");
  const jaMoney = (r, n) => jaNum(r, n) + jaUnit(r);
  const jaSay = (r, n) => (jaYen(r, n) === null ? jaMoney(r, n) : "約" + jaMoney(r, n)); // 나레이션: 환산값이면 "約"
  // 환율: Frankfurter API (키 없음, 브라우저에서 바로 호출 가능). 먼저 유럽중앙은행(ECB) 기준율, 안 되면 Frankfurter 기본값.
  let fxCache = null;
  async function jpyRate(get = (u, o) => fetch(u, o)) {
    if (fxCache && Date.now() - fxCache.at < 6 * 3600e3) return fxCache;
    for (const [u, src] of [["https://api.frankfurter.dev/v2/rate/krw/jpy?providers=ecb", "欧州中央銀行"], ["https://api.frankfurter.dev/v2/rate/krw/jpy", "Frankfurter"]]) {
      const ctl = typeof AbortController !== "undefined" ? new AbortController() : null, tm = setTimeout(() => ctl && ctl.abort(), 8000);
      try {
        const res = await get(u, ctl ? { signal: ctl.signal } : {}); if (!res || !res.ok) continue;
        const j = await res.json(), rate = Number(j && j.rate);
        if (rate > 0.01 && rate < 1) return (fxCache = { rate, date: String(j.date || "").slice(0, 10), src, at: Date.now() });
      } catch {} finally { clearTimeout(tm); }
    }
    return null;
  }
  const STARS = Array.from({ length: 90 }, (_, i) => ({ x: (i * 197) % W, y: (i * 89) % 1250, r: 1 + (i % 3) * 0.7, p: i * 1.7 }));

  // ---------- 그리기 도구 ----------
  function T(c, t, x, y, size, fill, o = {}) {
    c.save(); c.globalAlpha *= o.a ?? 1; c.font = `${o.w || 800} ${size}px ${FONT}`;
    c.fillStyle = fill; c.textAlign = o.al || "center"; c.textBaseline = "middle";
    if (o.sh) { c.shadowColor = o.sh; c.shadowBlur = o.blur || 30; }
    c.fillText(t, x, y + (o.dy || 0)); c.restore();
  }
  const gold = (c, y, s) => { const g = c.createLinearGradient(0, y - s / 2, 0, y + s / 2); g.addColorStop(0, G1); g.addColorStop(1, G2); return g; };
  function rr(c, x, y, w, h, r, fill, stroke, sh) {
    c.save(); c.beginPath(); c.roundRect(x, y, w, h, r);
    if (fill) { if (sh) { c.shadowColor = "#0009"; c.shadowBlur = 40; c.shadowOffsetY = 12; } c.fillStyle = fill; c.fill(); }
    if (stroke) { c.shadowColor = "transparent"; c.strokeStyle = stroke; c.lineWidth = 2.5; c.stroke(); }
    c.restore();
  }
  const glass = (c, x, y, w, h, a = 1) => { c.save(); c.globalAlpha *= a; rr(c, x, y, w, h, 40, `rgba(${TINT},0.58)`, G1 + "59"); c.restore(); };
  function priceLine(c, str, y, size, o, unit = "원") {
    c.save(); c.globalAlpha *= o.a; c.font = `900 ${size}px ${FONT}`;
    const w1 = c.measureText(str).width; c.font = `900 ${size * 0.48}px ${FONT}`; const w2 = c.measureText(unit).width;
    const x = W / 2 - (w1 + w2 + 10) / 2; c.textBaseline = "middle"; c.textAlign = "left"; c.fillStyle = gold(c, y, size);
    c.font = `900 ${size}px ${FONT}`; c.shadowColor = G2 + "88"; c.shadowBlur = 40; c.fillText(str, x, y + o.dy);
    c.font = `900 ${size * 0.48}px ${FONT}`; c.fillText(unit, x + w1 + 10, y + size * 0.14 + o.dy); c.restore();
  }
  const notePill = (c, txt, y, a) => {
    c.save(); c.globalAlpha *= a; c.font = `600 32px ${FONT}`; const w = c.measureText(txt).width + 70; c.restore();
    c.save(); c.globalAlpha *= a; rr(c, W / 2 - w / 2, y - 36, w, 72, 36, "#0a0e2acc"); c.restore();
    T(c, txt, W / 2, y, 32, SOFT, { w: 600, a });
  };
  // 비스듬히 툭 튀어나오는 스티커 (p: 0→1)
  function sticker(c, txt, x, y, rot, bg, fg, p) {
    if (p <= 0) return;
    c.save(); c.translate(x, y); c.rotate(rot); const k = back(p); c.scale(k, k); c.globalAlpha *= clamp(p * 4);
    c.font = `900 50px ${FONT}`; const w = c.measureText(txt).width + 64;
    rr(c, -w / 2, -46, w, 92, 22, bg, null, true); T(c, txt, 0, 3, 50, fg, { w: 900 }); c.restore();
  }
  // 왼쪽(-1) 또는 오른쪽(+1)에서 미끄러져 들어오는 탑승권 카드
  // time: 출발·도착 시각 글자 (있으면 카드가 조금 커지고 날짜 / 시각 / 편명 세 줄)
  function ticket(c, y, label, sub, value, from, p, flight, time) {
    const k = ease(p); if (k <= 0) return;
    if (time) return ticketTimed(c, y - (from < 0 ? 30 : 14), label, sub, value, from, p, flight, time);
    c.save(); c.globalAlpha *= clamp(p * 3); c.translate(from * (1 - k) * 700, 0);
    const g = c.createLinearGradient(0, y, 0, y + 210); g.addColorStop(0, "#fffaf0"); g.addColorStop(1, "#efe0bd");
    rr(c, 100, y, 880, 210, 36, g, null, true);
    c.save(); c.setLineDash([10, 12]); c.strokeStyle = "#c9a96188"; c.lineWidth = 3; c.beginPath(); c.moveTo(400, y + 24); c.lineTo(400, y + 186); c.stroke(); c.restore();
    T(c, label, 250, y + 80, 46, "#8a6a2c", { w: 800 }); T(c, sub, 250, y + 142, 32, "#a8894a", { w: 600 });
    if (flight) { T(c, value, 690, y + 88, 86, NAVY, { w: 900 }); T(c, flight, 690, y + 162, 34, "#8a6a2c", { w: 700 }); }
    else T(c, value, 690, y + 105, 92, NAVY, { w: 900 });
    c.restore();
  }
  function ticketTimed(c, y, label, sub, value, from, p, flight, time) {
    const k = ease(p), h = 240;
    c.save(); c.globalAlpha *= clamp(p * 3); c.translate(from * (1 - k) * 700, 0);
    const g = c.createLinearGradient(0, y, 0, y + h); g.addColorStop(0, "#fffaf0"); g.addColorStop(1, "#efe0bd");
    rr(c, 80, y, 920, h, 36, g, null, true);
    c.save(); c.setLineDash([10, 12]); c.strokeStyle = "#c9a96188"; c.lineWidth = 3; c.beginPath(); c.moveTo(340, y + 24); c.lineTo(340, y + h - 24); c.stroke(); c.restore();
    T(c, label, 210, y + 92, 46, "#8a6a2c", { w: 800 }); T(c, sub, 210, y + 156, 32, "#a8894a", { w: 600 });
    c.save(); c.font = `900 58px ${FONT}`; const size = Math.min(58, (58 * 600) / Math.max(1, c.measureText(time).width)); c.restore();
    T(c, value, 670, y + 62, 70, NAVY, { w: 900 }); T(c, time, 670, y + 138, size, NAVY, { w: 900 });
    T(c, flight, 670, y + 200, 32, "#8a6a2c", { w: 700 }); c.restore();
  }
  function check(c, x, y, p) { // 초록 동그라미 체크
    if (p <= 0) return; const k = back(p);
    c.save(); c.translate(x, y); c.scale(k, k); c.fillStyle = "#22c55e"; c.beginPath(); c.arc(0, 0, 34, 0, 7); c.fill();
    c.strokeStyle = "#fff"; c.lineWidth = 9; c.lineCap = "round"; c.lineJoin = "round";
    c.beginPath(); c.moveTo(-15, 1); c.lineTo(-4, 13); c.lineTo(17, -11); c.stroke(); c.restore();
  }
  function plane(c, x, y, ang, s = 1.05) {
    c.save(); c.translate(x, y); c.rotate(ang); c.fillStyle = G1; c.shadowColor = G2; c.shadowBlur = 24; c.scale(s, s);
    c.beginPath(); [[30, 0], [8, -6], [-6, -36], [-16, -36], [-10, -6], [-26, -4], [-30, -14], [-36, -14], [-32, 0], [-36, 14], [-30, 14], [-26, 4], [-10, 6], [-16, 36], [-6, 36], [8, 6]].forEach(([px, py], i) => i ? c.lineTo(px, py) : c.moveTo(px, py)); c.fill(); c.restore();
  }
  function route(c, r, p, y0) {
    const x0 = 150, x1 = 930, cx = 540, cy = y0 - 190;
    c.save(); c.setLineDash([2, 13]); c.strokeStyle = G1 + "cc"; c.lineWidth = 4; c.beginPath(); c.moveTo(x0, y0); c.quadraticCurveTo(cx, cy, x1, y0); c.stroke(); c.restore();
    [[x0, r.dep], [x1, r.arr]].forEach(([x, code]) => { c.fillStyle = G1; c.beginPath(); c.arc(x, y0, 10, 0, 7); c.fill(); T(c, code, x, y0 + 50, 34, "#fff", { w: 800, sh: "#000" }); });
    const u = 1 - p, px = u * u * x0 + 2 * u * p * cx + p * p * x1, py = u * u * y0 + 2 * u * p * cy + p * p * y0;
    plane(c, px, py, Math.atan2(2 * u * (cy - y0) + 2 * p * (y0 - cy), 2 * u * (cx - x0) + 2 * p * (x1 - cx)));
  }

  // ---------- 배경 ----------
  function skyline(c, lm) {
    c.fillStyle = "#0b0d28";
    [[0, 90, 230], [90, 70, 140], [170, 110, 290], [260, 60, 170], [820, 70, 150], [900, 90, 250], [990, 90, 170]].forEach(([x, w, h]) => c.fillRect(x, BASE - h, w, h));
    if (lm.includes("castle")) {
      const cx = 540; c.save(); c.translate(cx, BASE); c.scale(0.58, 0.58); c.translate(-cx, -BASE); c.fillRect(cx - 200, BASE - 70, 400, 70); let y = BASE - 70;
      [[300, 80], [230, 70], [170, 62], [110, 56]].forEach(([w, h]) => {
        c.fillRect(cx - w / 2, y - h, w, h);
        c.beginPath(); c.moveTo(cx - w / 2 - 50, y - h + 4); c.lineTo(cx - w / 2 + 14, y - h - 26); c.lineTo(cx + w / 2 - 14, y - h - 26); c.lineTo(cx + w / 2 + 50, y - h + 4); c.fill();
        c.save(); c.fillStyle = "#f6c76a"; for (let k = -2; k <= 2; k++) c.fillRect(cx + k * (w / 6) - 4, y - h + 22, 8, 14); c.restore();
        y -= h + 26;
      });
      c.save(); c.fillStyle = "#e9b84e"; c.fillRect(cx - 5, y - 40, 10, 44); c.restore(); c.restore();
    }
    if (lm.includes("tower")) {
      const cx = lm === "tower" ? 540 : 800, top = BASE - 520; c.save(); c.translate(cx, BASE); c.scale(0.58, 0.58); c.translate(-cx, -BASE);
      c.beginPath(); c.moveTo(cx - 48, BASE); c.lineTo(cx - 8, top + 110); c.lineTo(cx + 8, top + 110); c.lineTo(cx + 48, BASE); c.fill();
      c.beginPath(); c.ellipse(cx, top + 100, 60, 18, 0, 0, 7); c.fill(); c.fillRect(cx - 40, top + 40, 80, 60); c.fillRect(cx - 3, top - 40, 6, 90);
      c.save(); c.fillStyle = "#f6c76a"; c.fillRect(cx - 30, top + 60, 60, 8); c.restore(); c.restore();
    } else if (!lm.includes("castle")) {
      [[380, 90, 300], [470, 80, 380], [560, 100, 330], [660, 70, 270]].forEach(([x, w, h]) => c.fillRect(x, BASE - h, w, h));
    }
    c.save(); c.fillStyle = "#f6c76a66";
    for (let i = 0; i < 46; i++) { const x = (i * 97) % W, h = ((i * 53) % 190) + 24; if (x > 330 && x < 760 && lm.includes("castle")) continue; c.fillRect(x, BASE - h, 6, 9); } c.restore();
    const wg = c.createLinearGradient(0, BASE, 0, H); wg.addColorStop(0, "#1a1740"); wg.addColorStop(1, "#080a22"); c.fillStyle = wg; c.fillRect(0, BASE, W, H - BASE);
  }
  function drawnBg(c, r, t) { // 사진이 없을 때 쓰는 그림 배경
    const g = c.createLinearGradient(0, 0, 0, BASE); g.addColorStop(0, "#050818"); g.addColorStop(0.5, "#161b4d"); g.addColorStop(0.8, "#4a3070"); g.addColorStop(1, "#c8685a");
    c.fillStyle = g; c.fillRect(0, 0, W, H);
    STARS.forEach((s) => { c.fillStyle = `rgba(255,240,200,${0.35 + 0.35 * Math.sin(t * 2 + s.p)})`; c.beginPath(); c.arc(s.x, s.y, s.r, 0, 7); c.fill(); });
    skyline(c, LM[r.arr] || "city");
  }
  // 사진을 화면에 꽉 채우고 천천히 확대/이동 (켄 번스). punch: 장면 시작 때 살짝 더 확대됐다 풀림
  function photoBg(c, img, p, dir, punch) {
    const z = (1.05 + 0.12 * (dir % 2 ? p : 1 - p)) * (1 + 0.1 * punch);
    const s = Math.max(W / img.width, H / img.height) * z, w = img.width * s, h = img.height * s;
    const px = (W - w) / 2 + (dir % 2 ? -1 : 1) * (p - 0.5) * (w - W) * 0.6, py = (H - h) / 2 + (dir % 3 === 1 ? 1 : -1) * (p - 0.5) * (h - H) * 0.4;
    c.drawImage(img, px, py, w, h);
    const ov = c.createLinearGradient(0, 0, 0, H);
    ov.addColorStop(0, "rgba(5,8,24,0.72)"); ov.addColorStop(0.2, "rgba(5,8,24,0.35)"); ov.addColorStop(0.5, "rgba(5,8,24,0.40)");
    ov.addColorStop(0.72, "rgba(5,8,24,0.70)"); ov.addColorStop(1, "rgba(5,8,24,0.92)");
    c.fillStyle = ov; c.fillRect(0, 0, W, H);
  }

  // ---------- 자막 (말하는 단어를 노랗게) ----------
  // ElevenLabs 정렬 정보가 있으면 글자별 시간으로, 없으면 글자 수 비율로 단어 시간을 정해요.
  function wordsOf(text, align, dur) {
    const out = [];
    if (align && align.characters && align.character_start_times_seconds) {
      const ch = align.characters, st = align.character_start_times_seconds, en = align.character_end_times_seconds || st;
      let cur = null;
      ch.forEach((x, i) => {
        if (/\s/.test(x)) { cur = null; return; }
        if (!cur) { cur = { w: "", s: st[i], e: en[i] }; out.push(cur); }
        cur.w += x; cur.e = en[i];
      });
      if (out.length) return out;
    }
    const toks = text.split(/\s+/).filter(Boolean), n = toks.reduce((a, w) => a + w.length + 1, 0), span = Math.max(1, dur) * 0.95;
    let acc = 0;
    for (const w of toks) { const s = (acc / n) * span; acc += w.length + 1; out.push({ w, s, e: (acc / n) * span }); }
    return out;
  }
  // 한 화면에 보여 줄 덩어리 = 한 문장 (. ! ? 에서만 끊어요. 문장 중간에서 끊기면 어색해서요)
  function chunksOf(words) {
    const out = []; let cur = [];
    for (const w of words) { cur.push(w); if (/[.!?。！？]$/.test(w.w)) { out.push(cur); cur = []; } }
    if (cur.length) out.push(cur);
    return out.map((ws, i, all) => ({ ws, s: ws[0].s, e: i + 1 < all.length ? all[i + 1][0].s : ws[ws.length - 1].e + 0.6 }));
  }
  // 문장을 줄로 나눠요: 76px 로 한 줄에 들어가면 한 줄, 아니면 한 줄로 줄였을 때 64px 이상이면 한 줄,
  // 그보다 작아지면 두 줄(쉼표 뒤에서 끊는 걸 더 좋아해요), 그래도 46px 보다 작아지면 세 줄(최대 60px).
  // 줄 폭을 고르게 나누고 글자 크기는 가장 긴 줄이 940px 안에 들어가게 맞춰요.
  const CAP = { max: 76, one: 64, two: 46, three: 60, w: 940 };
  function capLines(ws, sp) { // ws: 76px 기준 단어 폭, sp: 띄어쓰기 폭 -> {rows: [[시작, 끝)...], size}
    const n = ws.length, widthOf = (i, j) => ws.slice(i, j).reduce((x, y) => x + y, 0) + sp * Math.max(0, j - i - 1);
    const bonus = (cuts) => 1 + 0.15 * cuts.filter((k) => ws.comma && ws.comma[k - 1]).length; // 쉼표 뒤에서 끊으면 가산점
    const fit = (rows) => Math.min(CAP.max, (CAP.max * CAP.w) / Math.max(...rows.map(([i, j]) => widthOf(i, j))));
    const one = [[0, n]];
    if (n < 2 || fit(one) >= CAP.one) return { rows: one, size: fit(one) };
    let best2 = null;
    for (let k = 1; k < n; k++) {
      const rows = [[0, k], [k, n]], sz = fit(rows) * bonus([k]);
      if (!best2 || sz > best2.score) best2 = { rows, score: sz };
    }
    if (n < 3 || fit(best2.rows) >= CAP.two) return { rows: best2.rows, size: fit(best2.rows) };
    let best3 = null;
    for (let a = 1; a < n - 1; a++) for (let b = a + 1; b < n; b++) {
      const rows = [[0, a], [a, b], [b, n]], sz = Math.min(CAP.three, fit(rows));
      if (!best3 || sz * bonus([a, b]) > best3.score) best3 = { rows, size: sz, score: sz * bonus([a, b]) };
    }
    return best3;
  }
  function caption(c, chunks, t, ja) { // t: 말 시작 기준 시간, ja: 일본어 자막이면 띄어쓰기 없이 이어 붙여요
    const ch = chunks.find((k) => t >= k.s - 0.05 && t < k.e); if (!ch) return;
    c.save(); c.font = `900 ${CAP.max}px ${FONT}`;
    const sp = ja ? 0 : c.measureText(" ").width, ws = ch.ws.map((w) => c.measureText(w.w).width);
    ws.comma = ch.ws.map((w) => /[,、]$/.test(w.w));
    const { rows, size } = capLines(ws, sp), k = size / CAP.max, lh = size * 1.22;
    // 한 줄이면 1455, 여러 줄이면 마지막 줄을 1500 에 두고 위로 쌓아요 (가운데 장면 특가 띠 1545 위)
    const y0 = rows.length === 1 ? 1455 : 1500 - lh * (rows.length - 1), cy = y0 + (lh * (rows.length - 1)) / 2;
    const pop = 0.88 + 0.12 * back((t - ch.s) / 0.16);
    c.translate(W / 2, cy); c.scale(pop, pop); c.font = `900 ${size}px ${FONT}`; c.textBaseline = "middle"; c.textAlign = "left";
    c.lineJoin = "round"; c.lineWidth = 16 * k; c.strokeStyle = "rgba(0,0,0,0.85)";
    rows.forEach(([i0, i1], r) => {
      const y = y0 + lh * r - cy, total = (ws.slice(i0, i1).reduce((x, w) => x + w, 0) + sp * (i1 - i0 - 1)) * k;
      let x = -total / 2;
      for (let i = i0; i < i1; i++) {
        const w = ch.ws[i], on = t >= w.s && t < w.e + 0.05;
        c.strokeText(w.w, x, y); c.fillStyle = on ? HL : "#fff"; c.fillText(w.w, x, y);
        x += ws[i] * k + sp * k;
      }
    });
    c.restore();
  }

  // ---------- 장면 ----------
  // 각 장면: (c, row, I, A, s, dur)  A(d) = d초부터 아래에서 떠오르는 {a, dy}
  // 어떤 장면을 쓸지는 info() 의 I.scenes 가 정해요 (가격 비교·볼거리는 자료가 있을 때만).
  const SCENES = {
    hook: (c, r, I, A, s) => { // 훅: 표지와 같은 자리에 노선·가격·날짜가 처음부터 그대로 (첫 1초에 가격이 사라지지 않게)
      // 나레이션이 가격을 말할 때 가격이 한 번 툭, 스티커가 뜨는 소리(딩)에 맞춰 스티커가 한 번 툭
      hero(c, r, I, 1 + 0.08 * Math.max(0, 1 - Math.abs((s - 1.6) / 0.18)), 1 + 0.18 * Math.max(0, 1 - Math.abs((s - 1.7) / 0.18)));
      notePill(c, I.ja ? "直行便・大人1名 エコノミー・往復総額" : "직항 · 성인 1명 일반석 · 왕복 총액", (I.noteY || 1180) + LOOK.oy, A(1.1).a);
    },
    compare: (c, r, I, A, s) => cmpScene(c, r, I, A, s, I.cmp[0]), // 가격 비교: 이번 영상의 이야기
    compare2: (c, r, I, A, s) => cmpScene(c, r, I, A, s, I.cmp[1]), // 가격 비교: 다른 방법으로 한 번 더
    dates: (c, r, I, A, s) => { // 일정: 탑승권 두 장이 양옆에서 들어옴 (편명 포함)
      T(c, I.ja ? "いつ 出発？" : "언제 떠나요?", W / 2, 470, 84, "#fff", { ...A(0), w: 900, sh: "#000c" });
      ticket(c, 590, I.ja ? "行き" : "가는 날", `${r.dep} → ${r.arr}`, I.od, -1, (s - 0.2) / 0.5, I.fo, I.to);
      ticket(c, 840, I.ja ? "帰り" : "오는 날", `${r.arr} → ${r.dep}`, I.rd, 1, (s - 0.5) / 0.5, I.fi, I.ti);
      const p = (s - 0.9) / 0.4; if (p > 0) {
        c.save(); c.translate(W / 2, 1170); const k = back(p); c.scale(k, k); c.globalAlpha *= clamp(p * 3);
        rr(c, -210, -62, 420, 124, 62, gold(c, 0, 124), null, true); T(c, I.stay, 0, 2, 66, NAVY, { w: 900 }); c.restore();
      }
      if (I.weekend) sticker(c, I.ja ? "週末旅行 OK" : "주말 여행 가능", 790, 1290, 0.07, "#ff4d6d", "#fff", (s - 1.4) / 0.35);
    },
    spots: (c, r, I, A, s, dur) => { // 주제별 세 가지 (볼거리·먹거리·일정 코스·근교·여행 팁). 말하는 순서대로 배경 사진도 바뀌어요
      const fitT = (t, max, w) => { c.save(); c.font = `900 ${max}px ${FONT}`; const k = Math.min(max, (max * w) / Math.max(1, c.measureText(t).width)); c.restore(); return k; };
      T(c, I.listTitle, W / 2, 470, fitT(I.listTitle, 84, 960), "#fff", { ...A(0), w: 900, sh: "#000c" });
      const labels = I.labels;
      if (LOOK.big) { // 한 번에 하나씩 크게
        const st = itemStarts(I, dur), i = itemAt(st, s), k = ease((s - (i ? st[i] : 0.2)) / 0.4), name = I.spots[i];
        c.save(); c.globalAlpha *= k; c.translate((1 - k) * 260, 0);
        rr(c, 90, 640, 900, 500, 56, `rgba(${TINT},0.62)`, G1 + "80", true);
        const head = labels ? labels[i] : String(i + 1);
        c.save(); c.font = `900 64px ${FONT}`; const w = Math.max(120, c.measureText(head).width + 80); c.restore();
        rr(c, W / 2 - w / 2, 700, w, 120, 60, gold(c, 760, 120)); T(c, head, W / 2, 763, 64, NAVY, { w: 900 });
        T(c, name, W / 2, 960, fitT(name, 108, 820), "#fff", { w: 900, sh: "#000" }); c.restore();
        I.spots.forEach((_, j) => { c.save(); c.fillStyle = j === i ? G1 : "#ffffff66"; c.beginPath(); c.arc(W / 2 + (j - (I.spots.length - 1) / 2) * 50, 1200, j === i ? 13 : 9, 0, 7); c.fill(); c.restore(); });
        return;
      }
      I.spots.forEach((name, i) => { // 번호 카드가 하나씩 들어옴
        const y = 650 + i * 190, p = (s - 0.3 - i * 0.55) / 0.45, k = ease(p); if (k <= 0) return;
        c.save(); c.globalAlpha *= clamp(p * 3); c.translate((i % 2 ? 1 : -1) * (1 - k) * 600, 0);
        rr(c, 130, y - 76, 820, 152, 38, `rgba(${TINT},0.66)`, G1 + "80", true);
        c.fillStyle = gold(c, y, 92); c.beginPath(); c.arc(220, y, 46, 0, 7); c.fill();
        T(c, String(i + 1), 220, y + 2, 56, NAVY, { w: 900 });
        if (labels) T(c, labels[i], 300, y - 40, 32, G1, { al: "left", w: 700 });
        T(c, name, 300, y + (labels ? 20 : 0), fitT(name, 56, 600), "#fff", { al: "left", w: 900 }); c.restore();
      });
    },
    toplist: (c, r, I, A, s, dur) => { // 순위: 말하는 순서대로 나와요. 모양은 이번 영상의 구성(TOP_FMT)에 따라
      const st = itemStarts(I, dur), at = itemAt(st, s);
      const since = (i) => { const k = I.order.indexOf(i); return s - (k > 0 ? st[k] : 0.15); }; // i(순위 - 1)번째 표가 나온 뒤 지난 시간
      TOP_LIST[TOP_FMT[I.fmt].list](c, r, I, A, s, { now: I.order[at], since });
    },
    topquiz: (c, r, I, A, s, dur) => { // 1위 맞히기: 보기 세 개, 마지막 3초는 카운트다운
      T(c, I.ja ? "一番 安いのは どれ？" : "제일 저렴한 곳은 어디?", W / 2, 460, 84, "#fff", { ...A(0), w: 900, sh: "#000c" });
      I.quiz.forEach((i, k) => {
        const y = 660 + k * 190, p = (s - 0.3 - k * 0.35) / 0.4, e = ease(p); if (e <= 0) return;
        c.save(); c.globalAlpha *= clamp(p * 3); c.translate((k % 2 ? 1 : -1) * (1 - e) * 600, 0);
        rr(c, 100, y - 78, 880, 156, 40, `rgba(${TINT},0.72)`, G1 + "90", true);
        c.fillStyle = gold(c, y, 100); c.beginPath(); c.arc(195, y, 50, 0, 7); c.fill(); T(c, "ABC"[k], 195, y + 3, 60, NAVY, { w: 900 });
        const name = I.topName(r.top[i]); T(c, name, 285, y + 2, fitT(c, name, 68, 650), "#fff", { al: "left", w: 900 }); c.restore();
      });
      const left = dur - 0.25 - s; if (left > QUIZ_WAIT) return;
      const n = Math.max(1, Math.min(3, Math.ceil((left / QUIZ_WAIT) * 3)));
      c.save(); c.fillStyle = `rgba(${TINT},0.8)`; c.beginPath(); c.arc(W / 2, 1270, 92, 0, 7); c.fill();
      c.strokeStyle = G1; c.lineWidth = 14; c.lineCap = "round"; c.beginPath(); c.arc(W / 2, 1270, 92, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * clamp(left / QUIZ_WAIT)); c.stroke(); c.restore();
      T(c, String(n), W / 2, 1275, 110, G1, { w: 900 });
    },
    topone: (c, r, I, A, s) => { // 1위: 특가 영상 첫 화면과 같은 배치 + 꽃가루
      heroAt(c, r, I, 0.7 + 0.3 * back(s / 0.35), 1); firstTag(c, I, (s - 0.35) / 0.3);
      notePill(c, I.ja ? "直行便・大人1名 エコノミー・往復総額" : "직항 · 성인 1명 일반석 · 왕복 총액", 1180, 1);
      confetti(c, s);
    },
    recap: (c, r, I, A, s) => { // 마무리: 1위까지 다 적힌 순위표 (저장해 두고 볼 수 있게)
      T(c, I.topTitle, W / 2, 330, fitT(c, I.topTitle, 72, 960), "#fff", { ...A(0), w: 900, sh: "#000c" });
      T(c, I.topWhen, W / 2, 415, fitT(c, I.topWhen, 36, 960), G1, { ...A(0.1), w: 700, sh: "#000" });
      r.top.forEach((x, i) => topRow(c, r, I, i, 535 + i * 148, { p: ease((s - 0.1 - i * 0.08) / 0.35), on: !i }));
      const b = A(0.6), pulse = 1 + 0.03 * Math.sin(s * 6);
      c.save(); c.globalAlpha *= b.a; c.translate(W / 2, 1285 + b.dy); c.scale(pulse, pulse); rr(c, -400, -50, 800, 100, 50, "#ff0033", null, true); c.restore();
      const sv = I.ja ? "保存して、チャンネル登録も お願いします" : "저장해 두고 구독하기"; T(c, sv, W / 2, 1287, fitT(c, sv, 42, 720), "#fff", { ...b, w: 900 });
      notePill(c, I.ja ? `直行便・大人1名 往復総額・${I.scan} 時点` : `직항 · 성인 1명 왕복 총액 · ${I.scan} 수집`, I.who ? 251 : 1600, A(0.8).a);
      if (I.fx) T(c, I.fx, W / 2, I.who ? 1362 : 1680, 28, "#ffffffcc", { a: A(0.8).a, w: 600, sh: "#000" });
    },
    end: (c, r, I, A, s, dur) => { // 마무리: 경로를 나는 비행기 + 네이버 버튼 + 구독 버튼
      T(c, `${I.dn} ↔ ${I.an}`, W / 2, 430, 76, "#fff", { ...A(0), w: 900, sh: "#000c" });
      T(c, I.ja ? `${I.stay}・${I.od} 出発` : `${r.nights}박 ${r.nights + 1}일 · ${I.od} 출발`, W / 2, 520, 44, G1, { ...A(0.1), w: 700, sh: "#000" });
      const pa = A(0.2); glass(c, 140, 600, 800, 220, pa.a); priceLine(c, I.price, 712, 160, pa, I.unit);
      route(c, r, ease(s / Math.max(1.5, dur - 0.4)), 1010);
      const b = A(0.6), pulse = 1 + 0.035 * Math.sin(s * 6);
      c.save(); c.globalAlpha *= b.a; c.translate(W / 2, 1180 + b.dy); c.scale(pulse, pulse);
      c.shadowColor = G2; c.shadowBlur = 30; rr(c, -330, -58, 660, 116, 58, gold(c, 0, 116)); c.restore();
      T(c, I.ja ? "スカイスキャナーで チェック ›" : "네이버 항공권에서 확인 ›", W / 2, 1180, 46, NAVY, { ...b, w: 900 });
      const sb = A(1.0);
      c.save(); c.globalAlpha *= sb.a; c.translate(W / 2, 1320 + sb.dy); rr(c, -300, -50, 600, 100, 50, "#ff0033", null, true); c.restore();
      const sub = I.ja ? "チャンネル登録で 毎日 韓国行きセール" : `구독하고 매일 ${dealWord(r)} 특가 받기`; T(c, sub, W / 2, 1320, fitT(c, sub, 40, 530), "#fff", { ...sb, w: 900 });
      notePill(c, I.ja ? `直行便・大人1名 往復総額・${I.scan} 時点` : `직항 · 성인 1명 왕복 총액 · ${I.scan} 수집`, I.who ? 251 : 1600, A(1.2).a);
      if (I.fx) T(c, I.fx, W / 2, I.who ? 562 : 1680, 28, "#ffffffcc", { a: A(1.2).a, w: 600, sh: "#000" });
    },
  };
  const fitT = (c, t, max, w) => { c.save(); c.font = `900 ${max}px ${FONT}`; const k = Math.min(max, (max * w) / Math.max(1, c.measureText(t).width)); c.restore(); return k; };
  // ---------- 순위(TOP 5) 영상의 구성 ----------
  // 만들 때마다 하나를 무작위로 골라요 (newMix). 순위·가격은 어느 구성이든 받은 값 그대로예요.
  // cover: 첫 화면 모양, list: 순위 장면 모양, open: 1위를 먼저 보여 주고 2위부터 (아니면 꼴찌부터 2위까지, 1위는 topone 에서)
  const TOP_FMT = {
    list: { name: "순위표 채우기", cover: "price", list: "table", scenes: ["hook", "toplist", "topone", "end"] },
    cards: { name: "도시 카드 한 장씩", cover: "cards", list: "cards", scenes: ["hook", "toplist", "topone", "recap"] },
    bars: { name: "가격 막대 비교", cover: "bars", list: "bars", scenes: ["hook", "toplist", "topone", "end"], low: 1310 },
    quiz: { name: "1위 맞히기 퀴즈", cover: "quiz", list: "table", scenes: ["hook", "topquiz", "topone", "toplist", "end"], open: true, low: 1310 },
    first: { name: "1위 먼저 공개", cover: "first", list: "table", scenes: ["hook", "toplist", "end"], open: true },
    board: { name: "공항 출발 안내판", cover: "board", list: "board", scenes: ["hook", "toplist", "topone", "recap"] },
  };
  const QUIZ_WAIT = 2.6; // 문제를 다 읽은 뒤 생각할 시간(초)
  // 이번 영상의 구성·색·전환·배경음·문장. 무작위로 뽑되 최근에 쓴 것은 피해요 (연달아 만들어도 비슷해 보이지 않게).
  const MIX_KEY = "shorts_top_mix";
  function newMix(fmt = "", rnd = Math.random) {
    let old = []; try { const v = JSON.parse(localStorage.getItem(MIX_KEY) || "[]"); if (Array.isArray(v)) old = v.filter((x) => x && typeof x === "object"); } catch {}
    const pick = (k, all, skip) => { const used = old.slice(-skip).map((m) => m[k]), a = all.filter((x) => !used.includes(x)), b = a.length ? a : all; return b[Math.floor(rnd() * b.length)]; };
    const upto = (n) => [...Array(n).keys()];
    const m = { fmt: TOP_FMT[fmt] ? fmt : pick("fmt", Object.keys(TOP_FMT), 3), pal: pick("pal", upto(PALS.length), 3), cut: pick("cut", upto(3), 1), bgm: pick("bgm", upto(4), 1),
      oy: pick("oy", [0, 150], 1), say: pick("say", upto(6), 2), title: pick("title", upto(3), 1), quiz: Math.floor(rnd() * 3) };
    try { localStorage.setItem(MIX_KEY, JSON.stringify([...old, m].slice(-6))); } catch {}
    return m;
  }
  function topRow(c, r, I, i, y, { p = 1, on = false, hide = "", gap = false }) { // 순위표 한 줄 (i: 순위 - 1)
    const x = r.top[i];
    rr(c, 70, y - 68, 940, 136, 34, `rgba(${TINT},0.70)`, on ? G1 : G1 + "50", true);
    c.fillStyle = gold(c, y, 84); c.beginPath(); c.arc(145, y, 42, 0, 7); c.fill(); T(c, String(i + 1), 145, y + 3, 52, NAVY, { w: 900 });
    if (hide) return T(c, hide, 220, y + 2, 48, G1, { al: "left", w: 800 });
    if (p <= 0) return;
    const name = I.topName(x), pr = I.m(x.price), g = gap && i ? I.gap(x) : "";
    T(c, name, 220, y - 20, fitT(c, name, 50, 390), "#fff", { al: "left", w: 900, a: p });
    T(c, `${I.day(x.dep_date)} ~ ${I.day(x.ret_date)}`, 220, y + 36, 30, SOFT, { al: "left", w: 600, a: p });
    T(c, pr, 980, y + (g ? -16 : 2), fitT(c, pr, 58, 350), on ? G1 : "#fff", { al: "right", w: 900, a: p });
    if (g) T(c, g, 980, y + 38, 30, "#ff9aa8", { al: "right", w: 800, a: p });
  }
  // 순위 장면의 모양들. o: {now: 지금 말하는 표(순위 - 1), since(i): 그 표가 나온 뒤 지난 시간}
  const later = (I) => (I.ja ? "1位は このあと" : "1위는 잠시 뒤에");
  const TOP_LIST = {
    table: (c, r, I, A, s, o) => { // 표가 한 줄씩 채워져요
      T(c, I.topTitle, W / 2, 460, fitT(c, I.topTitle, 72, 960), "#fff", { ...A(0), w: 900, sh: "#000c" });
      r.top.forEach((x, i) => topRow(c, r, I, i, 640 + i * 158, i ? { p: ease(o.since(i) / 0.35), on: i === o.now, gap: I.open } : I.open ? { on: false } : { hide: later(I) }));
    },
    cards: (c, r, I, A, s, o) => { // 한 도시씩 화면 가득
      const i = o.now, x = r.top[i], t = o.since(i), k = ease(t / 0.45), odd = i % 2 ? 1 : -1, ct = I.topCity(x);
      c.save(); c.globalAlpha *= clamp(t / 0.15); c.translate(odd * (1 - k) * 700, 0); c.translate(W / 2, 850); c.rotate(odd * (1 - k) * 0.12); c.translate(-W / 2, -850);
      rr(c, 80, 480, 920, 770, 60, `rgba(${TINT},0.72)`, G1 + "90", true);
      rr(c, W / 2 - 170, 390, 340, 180, 90, gold(c, 480, 180), null, true); T(c, I.rank(i + 1), W / 2, 485, 124, NAVY, { w: 900 });
      T(c, ct.d, W / 2, 660, fitT(c, ct.d, 54, 800), SOFT, { w: 700 });
      T(c, ct.t, W / 2, 780, fitT(c, ct.t, 150, 820), "#fff", { w: 900, sh: "#000" });
      const num = I.num(x.price); priceLine(c, num, 975, priceFit(c, num, I.unit, 180, 800), { a: 1, dy: 0 }, I.unit);
      T(c, `${I.day(x.dep_date)} ~ ${I.day(x.ret_date)}`, W / 2, 1140, 46, "#fff", { w: 700 }); c.restore();
      r.top.forEach((_, j) => { const m = r.top.length - 1 - j; c.save(); c.fillStyle = m === i ? G1 : "#ffffff66"; c.beginPath(); c.arc(W / 2 + (j - (r.top.length - 1) / 2) * 50, 1315, m === i ? 14 : 9, 0, 7); c.fill(); c.restore(); });
    },
    bars: (c, r, I, A, s, o) => { // 꼴찌부터 계단처럼 내려가는 막대 (높이는 0부터 잰 진짜 가격 비율)
      T(c, I.topTitle, W / 2, 440, fitT(c, I.topTitle, 72, 960), "#fff", { ...A(0), w: 900, sh: "#000c" });
      const pa = A(0.1); glass(c, 40, 530, 1000, 760, pa.a);
      topBars(c, r, I, 1130, 440, (i) => o.since(i), (x, i, cx, w, a) => {
        const ct = I.topCity(x); T(c, ct.t, cx, 1180, fitT(c, ct.t, 46, w - 14), i === o.now ? G1 : "#fff", { a, w: 900 }); T(c, ct.d, cx, 1236, fitT(c, ct.d, 30, w - 14), SOFT, { a, w: 600 });
      }, o.now);
    },
    board: (c, r, I, A, s, o) => { // 공항 안내판처럼 글자가 차르르 넘어가요
      const n = r.top.length, y0 = 660, lh = 134;
      boardPanel(c, I, 400, y0 + lh * n - 40);
      T(c, I.topTitle, W / 2, 545, fitT(c, I.topTitle, 50, 880), "#fff", { w: 800 });
      r.top.forEach((x, i) => {
        const y = y0 + i * lh; T(c, String(i + 1), 95, y + 2, 60, G1, { w: 900 });
        if (!i) return T(c, later(I), 140, y + 2, 46, G1, { al: "left", w: 800, a: 0.6 + 0.4 * Math.sin(s * 5) });
        const t = o.since(i), name = I.topName(x), pr = I.m(x.price);
        flap(c, name, 140, y - 20, Math.min(56, 470 / [...name].length), 66, t, "#fff"); flap(c, pr, 640, y, Math.min(48, 370 / [...pr].length), 76, t - 0.15, HL);
        if (t > 0.5) T(c, `${I.day(x.dep_date)} ~ ${I.day(x.ret_date)}`, 142, y + 40, 28, SOFT, { al: "left", w: 600 });
      });
    },
  };
  // 막대: 왼쪽이 꼴찌, 오른쪽이 1위. 1위는 아직 물음표. label 은 막대 아래 글자
  function topBars(c, r, I, base, HB, since, label, now) {
    const n = r.top.length, w = 960 / n, mx = Math.max(...r.top.map((x) => x.price));
    r.top.forEach((x, i) => {
      const cx = 60 + w * (n - 1 - i + 0.5), bw = w * 0.66;
      if (!i) { // 높이를 미리 알려 주지 않게 모두 같은 크기의 점선 칸
        c.save(); c.setLineDash([12, 10]); c.strokeStyle = G1; c.lineWidth = 4; c.beginPath(); c.roundRect(cx - bw / 2, base - 170, bw, 170, 16); c.stroke(); c.restore();
        return T(c, "?", cx, base - 82, 100, G1, { w: 900 });
      }
      const g = ease(since(i) / 0.6), h = ((HB * x.price) / mx) * g, on = i === now; if (g <= 0) return;
      if (h > 2) rr(c, cx - bw / 2, base - h, bw, h, 16, on ? gold(c, base - h / 2, h) : "#8f98c2cc", null, on);
      if (h > 70) T(c, String(i + 1), cx, base - 40, 46, on ? NAVY : "#fff", { w: 900 });
      const p = I.m(x.price); T(c, p, cx, base - h - 32, fitT(c, p, 46, w - 8), on ? G1 : "#fff", { a: clamp(g * 2), w: 900, sh: "#000" });
      if (label) label(x, i, cx, w, clamp(g * 2));
    });
  }
  function boardPanel(c, I, y0, y1) { // 안내판 바탕과 머리글
    rr(c, 40, y0, 1000, y1 - y0, 28, "#0b0d12f2", "#ffffff30", true); rr(c, 40, y0, 1000, 92, 28, gold(c, y0 + 46, 92));
    T(c, "DEPARTURES", 80, y0 + 49, 50, NAVY, { al: "left", w: 900 }); T(c, I.ja ? "出発 ✈" : "출발 ✈", 1000, y0 + 49, 46, NAVY, { al: "right", w: 900 });
  }
  const FLAPS = "ABCDEFGHKLMNPRSTUVXYZ0123456789";
  function flap(c, text, x, y, cw, h, t, color) { // 한 글자씩 칸에 넣고, 왼쪽부터 차례로 멈춰요 (t: 돌기 시작한 뒤 지난 시간)
    [...text].forEach((ch, j) => {
      rr(c, x + j * cw + 1.5, y - h / 2, cw - 3, h, 6, "#23262e");
      if (t > 0 && ch !== " ") T(c, t > 0.2 + j * 0.06 ? ch : FLAPS[(Math.floor(t * 24) + j * 7) % FLAPS.length], x + (j + 0.5) * cw, y + 2, Math.min(cw * 0.98, h * 0.8), color, { w: 800 });
      c.fillStyle = "#0b0d12aa"; c.fillRect(x + j * cw + 1.5, y - 1, cw - 3, 2);
    });
  }
  const firstTag = (c, I, p) => sticker(c, I.ja ? "最安値 1位" : "최저가 1위", 270, 835, -0.07, HL, "#1a1408", p);
  function confetti(c, s) { // 1위 공개: 2.6초 동안 떨어지는 꽃가루
    if (s > 2.6) return;
    const cols = [G1, G2, HL, "#ffffff", "#ff4d6d"];
    c.save(); c.globalAlpha *= clamp((2.6 - s) / 0.6);
    for (let i = 0; i < 70; i++) {
      const x = ((i * 157) % W) + Math.sin(s * 3 + i) * 40, y = -((i * 83) % 700) + s * (700 + ((i * 41) % 400));
      if (y < -20) continue;
      c.save(); c.translate(x, y); c.rotate(i + s * (2 + (i % 4))); c.fillStyle = cols[i % 5]; c.fillRect(-9, -5, 18, 10); c.restore();
    }
    c.restore();
  }
  // 가격 비교 장면 한 개. v: storiesOf() 의 이야기 하나 (v.kind 에 따라 막대 두 개 / 날짜별 막대 / 가까운 날짜 목록)
  function cmpScene(c, r, I, A, s, v) {
    T(c, v.title, W / 2, 450, fitT(c, v.title, 80, 960), "#fff", { ...A(0), w: 900, sh: "#000c" });
    const pa = A(0.15); glass(c, 90, 540, 900, 670, pa.a);
    T(c, v.sub, W / 2, 595, fitT(c, v.sub, 34, 840), SOFT, { ...pa, w: 600 });
    CMP[v.kind](c, r, I, s, v, pa);
    sticker(c, v.sticker, W / 2, 1290, -0.04, v.good ? "#22c55e" : "#dfe4ff", v.good ? "#06240f" : "#12163a", (s - 1.5) / 0.35);
  }
  const CMP = {
    bars: (c, r, I, s, v, pa) => { // 비교 대상 하나와 이번 가격
      const mx = Math.max(v.val, r.price), base = 1090, HB = 360;
      [[v.lab, v.val, "#8f98c2", 320], [I.ja ? "この日程" : "이 날짜", r.price, null, 760]].forEach(([lab, val, col, x], k) => {
        const g = ease((s - 0.4 - k * 0.35) / 0.6), h = (HB * val) / mx * g;
        if (h > 2) rr(c, x - 95, base - h, 190, h, 20, col || gold(c, base - h / 2, h), null, !col);
        T(c, I.m(val), x, base - h - 40, k ? 56 : 48, k ? G1 : "#fff", { a: clamp(g * 2), w: 900, sh: "#000" });
        T(c, lab, x, base + 55, fitT(c, lab, 40, 400), k ? G1 : SOFT, { a: pa.a, w: 700 });
      });
    },
    chart: (c, r, I, s, v, pa) => { // 출발 날짜 순서대로 세운 막대. 이번 날짜만 강조색
      const x0 = 150, w = 780, base = 1110, HB = 330, n = v.all.length, step = w / n, mx = Math.max(...v.all.map((x) => x.p));
      T(c, v.range, W / 2, 650, fitT(c, v.range, 34, 840), "#fff", { ...pa, w: 700 });
      let me = null;
      v.all.forEach((x, i) => {
        const g = ease((s - 0.3 - (i / n) * 0.6) / 0.5), h = ((HB * x.p) / mx) * g, cx = x0 + step * (i + 0.5), bw = Math.min(70, step * 0.72);
        if (x.me) me = { cx, h, g };
        if (h > 2) rr(c, cx - bw / 2, base - h, bw, h, Math.min(12, bw / 3), x.me ? gold(c, base - h / 2, h) : "#8f98c2aa", null, x.me);
      });
      const edge = (x, cx) => { if (Math.abs(cx - me.cx) > 190) T(c, I.day(x.d), cx, base + 50, 32, SOFT, { a: pa.a, w: 600 }); };
      edge(v.all[0], x0 + 60); edge(v.all[n - 1], x0 + w - 60);
      const lx = Math.min(x0 + w - 90, Math.max(x0 + 90, me.cx));
      T(c, I.day(r.dep_date), lx, base + 50, 40, G1, { a: pa.a, w: 900 });
      // 가격은 막대들 위에 (옆의 높은 막대와 겹치지 않게), 이번 날짜 막대까지 선으로 이어요
      const top = base - HB - 45, a = clamp(me.g * 2);
      c.save(); c.globalAlpha *= a; c.strokeStyle = G1; c.lineWidth = 4; c.setLineDash([8, 8]); c.beginPath(); c.moveTo(me.cx, top + 34); c.lineTo(me.cx, base - me.h - 6); c.stroke(); c.restore();
      T(c, I.m(r.price), Math.min(x0 + w - 120, Math.max(x0 + 120, me.cx)), top, 54, G1, { a, w: 900, sh: "#000" });
    },
    rows: (c, r, I, s, v) => { // 가까운 날짜를 날짜 순서대로 한 줄씩
      const n = v.all.length, lh = 112, y0 = 915 - (lh * (n - 1)) / 2;
      v.all.forEach((x, i) => {
        const p = (s - 0.3 - i * 0.18) / 0.4, k = ease(p), y = y0 + i * lh; if (k <= 0) return;
        c.save(); c.globalAlpha *= clamp(p * 3); c.translate((1 - k) * 300, 0);
        rr(c, 125, y - 48, 830, 96, 26, x.me ? gold(c, y, 96) : "#ffffff1c", null, x.me);
        const f = x.me ? NAVY : "#fff";
        T(c, I.day(x.d), 160, y + 2, 44, f, { al: "left", w: 800 }); T(c, I.m(x.p), 630, y + 2, x.me ? 54 : 46, f, { al: "right", w: 900 });
        const tag = x.me ? (I.ja ? "この日程" : "이 날짜") : "+" + I.m(x.p - r.price); T(c, tag, 925, y + 2, fitT(c, tag, 38, 270), x.me ? NAVY : "#ff9aa8", { al: "right", w: 800 });
        c.restore();
      });
    },
  };
  const MIN = { hook: 3.4, compare: 4.2, compare2: 4.2, dates: 3.6, spots: 4.2, toplist: 8, topquiz: 6, topone: 3.8, recap: 5, end: 3.8 }; // 장면 최소 길이(초)

  // ---------- 표지 (영상 첫 화면 = 유튜브가 고르는 대표 장면, 썸네일 사진) ----------
  // 처음부터 모든 글자가 다 보이는 한 장. 첫 장면처럼 글자가 떠오르기 전의 빈 화면이 대표 사진이 되지 않게 해요.
  const COVER = 0.7; // 영상 맨 앞 표지 길이(초)
  function topBar(c, r, I) { // 맨 위 띠: 주제가 있으면 그 주제 이름
    const t = I.badge ? `✈ ${I.badge}` : I.ja ? "✈ 韓国行き 格安航空券" : `✈ ${dealWord(r)} 항공권 특가`;
    c.save(); c.font = `700 36px ${FONT}`; const w = Math.max(400, c.measureText(t).width + 80); c.restore();
    rr(c, W / 2 - w / 2, 118, w, 76, 38, "#0a0e2acc", G1 + "aa"); T(c, t, W / 2, 156, 36, G1, { w: 700 });
  }
  // 첫 화면의 주인공: 가격. 노선은 한 줄로, 가격은 화면 폭을 거의 다 쓰는 가장 큰 글씨로, 그 아래 날짜.
  // 표지(0~0.7초)와 훅 장면이 같은 자리에 똑같이 그려서, 영상 첫 1초 내내 가격이 한 번도 사라지지 않아요.
  // pop: 가격 크기 배율(훅에서 살짝 튀게), stk: 스티커 크기 배율
  const HERO = { route: 300, box: [40, 380, 1000, 430], label: 445, price: 615, fx: 755, sticker: [770, 835], dates: 960, vs: 1085 };
  function priceFit(c, str, unit, max, maxW) { // 가격+단위가 maxW 안에 들어가는 가장 큰 글자 크기 (max 이하)
    c.save(); c.font = `900 100px ${FONT}`; const w1 = c.measureText(str).width; c.font = `900 48px ${FONT}`; const w2 = c.measureText(unit).width; c.restore();
    return Math.min(max, ((maxW - 10) * 100) / Math.max(1, w1 + w2));
  }
  function hero(c, r, I, pop = 1, stk = 1) { // LOOK.oy: 영상에 따라 전체를 조금 내려서 위쪽 사진이 더 보이게
    c.save(); c.translate(0, LOOK.oy); (I.top ? topHero : heroAt)(c, r, I, pop, stk); c.restore();
  }
  // 순위 영상의 첫 화면. 어느 모양이든 1위 가격이 처음부터 크게 보여요 (도시는 '1위 먼저 공개'에서만)
  const topHero = (c, r, I, pop, stk) => TOP_COVER[TOP_FMT[I.fmt].cover](c, r, I, pop, stk);
  const topHead = (c, I) => T(c, I.topHead, W / 2, HERO.route, fitT(c, I.topHead, 80, 960), "#fff", { w: 900, sh: "#000c", blur: 30 });
  const topWhen = (c, I, y) => T(c, I.topWhen, W / 2, y, fitT(c, I.topWhen, 42, 960), "#fff", { w: 700, sh: "#000", blur: 20 });
  const topPrice = (c, I, y, max, w, pop, u = I.ja ? I.unit + "〜" : "원부터") => { priceLine(c, I.price, y, priceFit(c, I.price, u, max, w) * pop, { a: 1, dy: 0 }, u); };
  const topLabel = (r, I) => (I.ja ? `最安値 TOP ${r.top.length}` : `최저가 TOP ${r.top.length}`);
  function topBox(c, I, label, pop, unit) { // 유리판 위에 작은 제목과 가격
    const [bx, by, bw, bh] = HERO.box; glass(c, bx, by, bw, bh); T(c, label, W / 2, HERO.label + 5, fitT(c, label, 72, 900), G1, { w: 900 });
    topPrice(c, I, HERO.price + 25, 270, 940, pop, unit); if (I.fx) T(c, I.fx, W / 2, HERO.fx + 20, 28, SOFT, { w: 600 });
  }
  function askPill(c, I, y) {
    const q = I.ja ? "1位は どの路線？" : "1위는 어디일까요?"; rr(c, W / 2 - 330, y - 60, 660, 120, 60, gold(c, y, 120), null, true);
    T(c, q, W / 2, y + 2, fitT(c, q, 60, 580), NAVY, { w: 900 });
  }
  const TOP_COVER = {
    price: (c, r, I, pop) => { topHead(c, I); topBox(c, I, topLabel(r, I), pop); askPill(c, I, HERO.dates); topWhen(c, I, HERO.vs); },
    cards: (c, r, I, pop) => { // 겹쳐 놓은 카드 더미
      topHead(c, I);
      [[-0.11, 0.35], [0.09, 0.5], [-0.04, 0.7]].forEach(([a, o]) => { c.save(); c.translate(W / 2, 655); c.rotate(a); c.globalAlpha *= o; rr(c, -430, -265, 860, 530, 50, gold(c, 0, 530)); c.restore(); });
      rr(c, 95, 390, 890, 530, 50, `rgba(${TINT},0.94)`, G1, true);
      T(c, `TOP ${r.top.length}`, W / 2, 520, 200, gold(c, 520, 200), { w: 900 }); topPrice(c, I, 745, 230, 820, pop);
      if (I.fx) T(c, I.fx, W / 2, 880, 28, SOFT, { w: 600 });
      askPill(c, I, 1000); topWhen(c, I, 1105);
    },
    bars: (c, r, I, pop) => { // 가격만 먼저 보여 주는 막대
      topHead(c, I); topBox(c, I, topLabel(r, I), pop); topBars(c, r, I, 1180, 270, () => 9); topWhen(c, I, 1232);
    },
    quiz: (c, r, I, pop) => {
      topHead(c, I); topBox(c, I, I.ja ? "この価格、どこ行き？" : "이 가격, 어디일까요?", pop, I.unit);
      I.quiz.forEach((i, k) => { const y = 885 + k * 112, t = `${"ABC"[k]}  ${I.topName(r.top[i])}`; rr(c, 160, y - 48, 760, 96, 48, gold(c, y, 96), null, true); T(c, t, W / 2, y + 2, fitT(c, t, 54, 680), NAVY, { w: 900 }); });
      topWhen(c, I, 1220);
    },
    first: (c, r, I, pop, stk) => { heroAt(c, r, I, pop, stk); firstTag(c, I, 1); },
    board: (c, r, I, pop) => { // 안내판: 가격을 칸마다 한 글자씩
      topHead(c, I); boardPanel(c, I, 385, 880);
      T(c, topLabel(r, I), W / 2, 555, 76, "#fff", { w: 900 });
      const p = I.m(r.price), cw = Math.min(125, 940 / [...p].length);
      c.save(); c.translate(W / 2, 710); c.scale(pop, pop); flap(c, p, (-cw * [...p].length) / 2, 0, cw, 190, 9, HL); c.restore();
      if (I.fx) T(c, I.fx, W / 2, 845, 28, SOFT, { w: 600 });
      askPill(c, I, HERO.dates); topWhen(c, I, HERO.vs);
    },
  };
  function heroAt(c, r, I, pop, stk) {
    c.save(); c.font = `900 84px ${FONT}`; const rt = I.ja ? `${I.dn} → ${I.an} 往復 ✈` : `${r.dn} → ${r.an} 왕복 ✈`, kr = Math.min(1, 940 / c.measureText(rt).width); c.restore();
    T(c, rt, W / 2, HERO.route, 84 * kr, "#fff", { w: 900, sh: "#000c", blur: 30 });
    const [bx, by, bw, bh] = HERO.box; glass(c, bx, by, bw, bh);
    T(c, I.ja ? "往復総額" : "왕복 총액", W / 2, HERO.label, 46, G1, { w: 700 });
    priceLine(c, I.price, HERO.price, priceFit(c, I.price, I.unit, 300, 940) * pop, { a: 1, dy: 0 }, I.unit);
    if (I.fx) T(c, I.fx, W / 2, HERO.fx, 28, SOFT, { w: 600 });
    if (I.tag) { c.save(); c.translate(HERO.sticker[0], HERO.sticker[1]); c.scale(stk, stk); sticker(c, I.tag.text, 0, 0, -0.09, I.tag.bg, I.tag.fg, 1); c.restore(); }
    c.save(); c.font = `900 60px ${FONT}`; const txt = `${I.od} ~ ${I.rd} · ${I.stay1}`;
    const raw = c.measureText(txt).width, k = Math.min(1, 860 / raw), w = raw * k + 90; c.restore(); // 길면 글자를 줄여요
    rr(c, W / 2 - w / 2, HERO.dates - 60, w, 120, 60, gold(c, HERO.dates, 120), null, true);
    T(c, txt, W / 2, HERO.dates + 2, 60 * k, NAVY, { w: 900 });
    if (I.claim) T(c, I.claim, W / 2, HERO.vs, fitT(c, I.claim, 52, 960), "#fff", { w: 900, sh: "#000", blur: 20 });
  }
  function cover(c, r, I, media) {
    const ph = media && media.photos && media.photos[0];
    setLook(I);
    if (ph) photoBg(c, ph.img, 0, 0, 0); else drawnBg(c, r, 0);
    topBar(c, r, I);
    panel(c, I, () => hero(c, r, I)); if (I.who) presenter(c, I, 0, 0, 9, 0, null);
    if (media && media.credit) T(c, media.credit, W / 2, 1880, 24, "#ffffff88", { w: 500 });
  }

  // ---------- 가운데 장면 특가 띠 ----------
  // 쇼츠는 유튜브가 영상 중간쯤 장면을 대표 사진(썸네일)으로 골라요. 어느 장면이 잡힐지 정확히 알 수 없어서,
  // 훅·마무리를 뺀 가운데 장면 내내 아래쪽에 도시·가격·날짜 띠를 그려요 (훅·마무리는 이미 도시와 가격이 크게 나와요).
  // 맞춤 썸네일이 안 되는 채널이어도 목록에서 특가가 보이게 하려는 것이에요.
  const midScenes = (durs, I) => durs.map((d, i) => i).filter((i) => !["hook", "end"].includes(I.scenes[i]));
  // ---------- 그림 진행자 ----------
  // I.who("m" 남성 / "f" 여성)가 있으면 내용은 위쪽 판으로 줄이고, 아래쪽에서 진행자가 나레이션에 맞춰 입을 움직이며 설명해요.
  // 입 모양: media.env(소리 크기, 초당 60칸)로 벌리는 정도를, 한글 자막의 모음으로 모양을 정해요.
  const PANEL = { k: 0.76, y: 30 }, PERSON_Y = 1480, PERSON_K = 0.9;
  function panel(c, I, f) { // 진행자가 있으면 f 가 그리는 내용을 위쪽 판에 줄여서
    if (!I.who) return f();
    c.save(); c.translate((W * (1 - PANEL.k)) / 2, PANEL.y); c.scale(PANEL.k, PANEL.k); f(); c.restore();
  }
  // 모음(ㅏ~ㅣ 21개) -> [벌림, 폭]
  const VOWEL = [[1, 1], [0.8, 1.1], [1, 1], [0.8, 1.1], [0.85, 0.85], [0.7, 1.1], [0.8, 0.9], [0.7, 1.1], [0.7, 0.55], [0.9, 0.8], [0.8, 0.8], [0.6, 0.7], [0.7, 0.55],
    [0.5, 0.45], [0.75, 0.7], [0.7, 0.8], [0.45, 0.7], [0.5, 0.45], [0.35, 1.05], [0.35, 1.05], [0.4, 1.2]];
  function mouthAt(chunks, t, lv) { // -> [벌림 0~1, 폭 배율]
    const k = (chunks || []).find((q) => t >= q.s && t < q.e), x = k && k.ws.find((q) => t >= q.s && t < q.e), L = x ? [...x.w].filter((z) => /[가-힣]/.test(z)) : [];
    if (!L.length) return [lv, 1];
    const z = L[Math.min(L.length - 1, Math.floor(((t - x.s) / Math.max(0.01, x.e - x.s)) * L.length))], [o, w] = VOWEL[Math.floor(((z.charCodeAt(0) - 0xac00) % 588) / 28)];
    return [Math.min(1, lv * (0.45 + 0.65 * o)), 1 + (w - 1) * Math.min(1, lv * 2)];
  }
  function envOf(buf) { // 나레이션 한 토막의 소리 크기 0~1 (초당 60칸, 부드럽게)
    if (!buf || !buf.getChannelData) return null;
    const x = buf.getChannelData(0), n = buf.sampleRate / 60, out = [];
    for (let i = 0; i < x.length; i += n) {
      let q = 0, m = 0; for (let j = Math.floor(i), e = Math.min(x.length, i + n * 1.6); j < e; j++) { q += x[j] * x[j]; m++; }
      out.push(Math.sqrt(q / Math.max(1, m)));
    }
    const hi = [...out].sort((a, b) => a - b)[Math.floor(out.length * 0.92)] || 1; let y = 0;
    return out.map((v) => { const z = Math.min(1, Math.max(0, v / hi - 0.08) * 1.15); y += (z - y) * (z > y ? 0.6 : 0.35); return y; });
  }
  const oval = (c, x, y, a, b, fill) => { c.fillStyle = fill; c.beginPath(); c.ellipse(x, y, a, b, 0, 0, 7); c.fill(); };
  const lines = (c, pts) => { c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); };
  const LOOKS = { m: { coat: "#26397a", dark: "#16234f", lapel: "#2e438c", sleeve: "#1f3068" }, f: { coat: "#a8324f", dark: "#6f1d33", lapel: "#c14766", sleeve: "#8f2842" } };
  function arm(c, L, side, up, t) { // side -1: 화면 왼쪽 팔. up 0 배 앞에 모음 ~ 1 검지로 위를 가리킴
    const ex = side * (268 + 40 * up), ey = 330 - 40 * up, hx = side * (120 + 195 * up), hy = 330 - 400 * up + Math.sin(t * 5) * 7 * up;
    c.lineCap = "round"; c.lineJoin = "round";
    c.strokeStyle = L.dark; c.lineWidth = 118; lines(c, [[side * 205, 95], [ex, ey]]); c.stroke();
    c.strokeStyle = L.sleeve; c.lineWidth = 100; lines(c, [[ex, ey], [hx, hy + 20]]); c.stroke();
    c.save(); c.translate(hx, hy); c.rotate(Math.atan2(hy - ey, hx - ex) + Math.PI / 2);
    rr(c, -46, -6, 92, 34, 12, "#fff"); oval(c, 0, -44, 43, 50, "#f3c3a0");
    c.strokeStyle = "#f3c3a0"; if (up > 0.05) { c.lineWidth = 25; lines(c, [[-side * 14, -70], [-side * 14, -70 - 68 * up]]); c.stroke(); } // 검지
    c.lineWidth = 24; lines(c, [[-side * 32, -40], [-side * 54, -74]]); c.stroke(); // 엄지
    c.strokeStyle = "#dba27f"; c.lineWidth = 4; for (const q of [6, 24]) { lines(c, [[side * q, -80], [side * q, -56]]); c.stroke(); }
    c.restore();
  }
  function person(c, who, t, op, wd) { // 원점은 목 아래. op, wd: 입 벌림과 폭
    const L = LOOKS[who] || LOOKS.m, fem = who === "f", hair = fem ? "#3b2620" : "#241a18", hair2 = fem ? "#6b4638" : "#4a3732";
    const nod = Math.sin(t * 2.1) * 3 + op * 4, tilt = Math.sin(t * 0.9) * 0.028 + Math.sin(t * 2.3) * 0.012;
    let g;
    if (fem) { // 어깨까지 오는 뒷머리
      c.save(); c.translate(0, -75); c.rotate(tilt); c.fillStyle = hair; c.beginPath(); c.moveTo(-160, -190); c.bezierCurveTo(-205, -40, -205, 60, -172, 122); c.quadraticCurveTo(0, 165, 172, 122); c.bezierCurveTo(205, 60, 205, -40, 160, -190); c.fill(); c.restore();
    }
    // 몸
    g = c.createLinearGradient(-260, 0, 260, 0); g.addColorStop(0, L.dark); g.addColorStop(0.5, L.coat); g.addColorStop(1, L.dark); c.fillStyle = g;
    c.beginPath(); c.moveTo(-70, 0); c.bezierCurveTo(-150, 25, -262, 35, -268, 150); c.lineTo(-240, 540); c.lineTo(240, 540); c.lineTo(268, 150); c.bezierCurveTo(262, 35, 150, 25, 70, 0); c.fill();
    c.fillStyle = "#fbfcff"; lines(c, [[-72, -8], [0, 300], [72, -8]]); c.fill();
    c.fillStyle = "#eeb48f"; c.beginPath(); c.moveTo(-52, -90); c.lineTo(-54, 5); c.quadraticCurveTo(0, 62, 54, 5); c.lineTo(52, -90); c.fill(); // 목
    c.fillStyle = "#d99872"; c.beginPath(); c.moveTo(-52, -60); c.quadraticCurveTo(0, 25, 52, -60); c.lineTo(52, -90); c.lineTo(-52, -90); c.fill();
    c.fillStyle = "#fff"; c.strokeStyle = "#d5dbea"; c.lineWidth = 3;
    for (const k of [-1, 1]) { lines(c, [[k * 56, -22], [k * 88, 22], [k * 36, 82], [0, 44]]); c.closePath(); c.fill(); c.stroke(); }
    if (fem) { // 스카프
      c.fillStyle = "#ffd166"; for (const k of [-1, 1]) { lines(c, [[0, 56], [k * 66, 28], [k * 58, 96]]); c.closePath(); c.fill(); } oval(c, 0, 58, 17, 17, "#f0b63c");
    } else { c.fillStyle = "#ff6f61"; lines(c, [[-20, 44], [20, 44], [13, 82], [30, 230], [0, 275], [-30, 230], [-13, 82]]); c.fill(); c.fillStyle = "#e2574b"; c.fillRect(-14, 78, 28, 7); }
    c.strokeStyle = L.dark;
    for (const k of [-1, 1]) { c.fillStyle = L.lapel; lines(c, [[k * 76, -4], [k * 142, 70], [k * 112, 104], [k * 134, 124], [k * 4, 330]]); c.closePath(); c.fill(); c.stroke(); }
    T(c, "✈", 158, 170, 40, "#f8e3a3", { w: 900 });
    // 머리
    c.save(); c.translate(0, -75); c.rotate(tilt); c.translate(0, nod);
    if (!fem) for (const k of [-1, 1]) oval(c, k * 146, -108, 25, 40, "#eeb48f");
    oval(c, 0, -185, 162, 150, hair);
    g = c.createLinearGradient(-140, -100, 150, 0); g.addColorStop(0, "#fbd3b5"); g.addColorStop(1, "#f3bd99"); c.fillStyle = g;
    c.beginPath(); c.moveTo(-143, -190); c.bezierCurveTo(-150, -70, -122, 0, -62, 38); c.quadraticCurveTo(0, 68, 62, 38); c.bezierCurveTo(122, 0, 150, -70, 143, -190); c.bezierCurveTo(130, -300, -130, -300, -143, -190); c.fill();
    for (const k of [-1, 1]) oval(c, k * 88, -48, 30, 19, fem ? "#ff7f7a55" : "#ff8f7a40");
    g = c.createLinearGradient(0, -340, 0, -170); g.addColorStop(0, hair2); g.addColorStop(1, hair); c.fillStyle = g; c.beginPath(); // 앞머리
    if (fem) { c.moveTo(-160, 20); c.bezierCurveTo(-205, -230, -135, -356, 5, -354); c.bezierCurveTo(135, -356, 205, -230, 160, 20); c.bezierCurveTo(146, -60, 146, -150, 118, -200); c.bezierCurveTo(70, -224, 10, -250, -40, -286); c.bezierCurveTo(-62, -236, -100, -206, -122, -186); c.bezierCurveTo(-146, -140, -146, -60, -160, 20); }
    else { c.moveTo(-154, -130); c.bezierCurveTo(-190, -270, -120, -352, 5, -350); c.bezierCurveTo(130, -352, 188, -270, 154, -130); c.lineTo(138, -172); c.bezierCurveTo(134, -212, 112, -240, 72, -250); c.bezierCurveTo(10, -222, -50, -216, -84, -238); c.bezierCurveTo(-118, -224, -136, -200, -138, -170); }
    c.closePath(); c.fill();
    c.strokeStyle = "#a5837755"; c.lineWidth = 7; c.lineCap = "round"; c.beginPath(); c.moveTo(-88, -300); c.quadraticCurveTo(-10, -332, 62, -308); c.stroke();
    // 눈썹과 눈 (3.4초마다 한 번 깜빡)
    const bl = (t + 1.3) % 3.4, open = bl < 0.16 ? Math.abs(bl - 0.08) / 0.08 : 1, lift = op * 7, lx = Math.sin(t * 0.7) * 3;
    for (const k of [-1, 1]) {
      c.save(); c.translate(k * 62, -112);
      c.strokeStyle = fem ? "#5a3b30" : "#33241f"; c.lineWidth = fem ? 8 : 12; c.beginPath(); c.moveTo(-32, -40 - lift + (k > 0 ? -2 : 4)); c.quadraticCurveTo(0, -56 - lift, 32, -40 - lift + (k > 0 ? 4 : -2)); c.stroke();
      if (open > 0.25) {
        c.save(); c.beginPath(); c.ellipse(0, 0, 31, 23 * open, 0, 0, 7); c.fillStyle = "#fff"; c.fill(); c.clip();
        oval(c, lx, 0, 19, 19, "#4a2d20"); oval(c, lx, 0, 10, 10, "#160c08"); oval(c, lx + 7, -8, 6, 6, "#fff"); c.restore();
      }
      c.strokeStyle = "#2a1c18"; c.lineWidth = fem ? 10 : 8; c.beginPath(); c.moveTo(-33, 2); c.quadraticCurveTo(0, open > 0.25 ? -48 * open : 12, 33, 2); if (fem) { c.moveTo(k * 32, 0); c.lineTo(k * 45, -10); } c.stroke(); c.restore();
    }
    c.strokeStyle = "#d9916c"; c.lineWidth = 6; c.beginPath(); c.moveTo(-14, -48); c.quadraticCurveTo(0, -36, 14, -48); c.stroke(); // 코
    // 입
    const mw = 44 * wd, mh = 42 * op, my = -8; c.lineWidth = fem ? 9 : 7; c.strokeStyle = fem ? "#d2445a" : "#c0584f";
    if (op < 0.1) { c.beginPath(); c.moveTo(-40, my - 5); c.quadraticCurveTo(0, my + 20, 40, my - 5); c.stroke(); }
    else {
      const lip = () => { c.beginPath(); c.moveTo(-mw, my - 4); c.quadraticCurveTo(0, my - 9 - mh * 0.1, mw, my - 4); c.bezierCurveTo(mw * 0.85, my + mh * 1.2, -mw * 0.85, my + mh * 1.2, -mw, my - 4); c.closePath(); };
      c.save(); lip(); c.fillStyle = "#6b1f22"; c.fill(); c.clip(); c.fillStyle = "#fff"; c.fillRect(-mw * 0.8, my - 14, mw * 1.6, 14 + mh * 0.22); oval(c, 0, my + mh * 1.02, mw * 0.6, mh * 0.4, "#e8736e"); c.restore();
      lip(); c.stroke();
    }
    c.restore();
  }
  // i번째 장면의 s초, 영상 전체로는 t초. 장면마다 처음엔 한 손, 긴 장면은 뒤에 다른 손으로 위쪽 판을 가리켜요
  function presenter(c, I, i, s, dur, t, media) {
    const env = media && media.env && media.env[i], lv = env && s >= LEAD ? env[Math.floor((s - LEAD) * 60)] || 0 : 0;
    const [op, wd] = mouthAt(media && media.caps && media.caps[i], s - LEAD, lv), L = LOOKS[I.who] || LOOKS.m, side = i % 2 ? 1 : -1;
    const wave = (a, b) => ease((s - a) / 0.45) * (1 - ease((s - b) / 0.5));
    c.save(); c.translate(W / 2, PERSON_Y + Math.sin(t * 1.7) * 3); c.scale(PERSON_K, PERSON_K);
    person(c, I.who, t, op, wd); arm(c, L, side, wave(0.35, Math.min(dur - 0.7, 3.2)), t); arm(c, L, -side, dur > 6 ? wave(4.2, dur - 0.8) : 0, t);
    c.restore();
  }
  // 진행자가 있을 때의 특가 띠: 뉴스 자막처럼 가슴 아래에 낮게
  function lowBand(c, r, I) {
    const t1 = I.ja ? `${I.an} 往復 ${I.m(r.price)}` : `${r.an} 왕복 ${I.price}원`, t2 = `${I.od} ~ ${I.rd} · ${I.stay1}`;
    rr(c, 80, 1668, 920, 172, 36, `rgba(${TINT},0.9)`, G1 + "80");
    T(c, t1, W / 2, 1724, fitT(c, t1, 74, 840), G1, { w: 900 }); T(c, t2, W / 2, 1796, fitT(c, t2, 44, 840), "#fff", { w: 800 });
  }

  function dealBand(c, r, I) {
    if (I.who) return lowBand(c, r, I);
    glass(c, 80, 1545, 920, 280);
    c.save(); c.font = `900 92px ${FONT}`; const t1 = I.ja ? `${I.an} 往復 ${I.m(r.price)}` : `${r.an} 왕복 ${I.price}원`, k1 = Math.min(1, 840 / c.measureText(t1).width); c.restore();
    T(c, t1, W / 2, 1635, 92 * k1, G1, { w: 900, sh: "#000", blur: 20 });
    c.save(); c.font = `900 54px ${FONT}`; const t2 = `${I.od} ~ ${I.rd} · ${I.stay1}`;
    const raw = c.measureText(t2).width, k2 = Math.min(1, 780 / raw), w = raw * k2 + 80; c.restore();
    rr(c, W / 2 - w / 2, 1700, w, 100, 50, gold(c, 1750, 100), null, true);
    T(c, t2, W / 2, 1752, 54 * k2, NAVY, { w: 900 });
  }

  function draw(c, r, I, t, durs, media) {
    setLook(I);
    if (t < COVER) return cover(c, r, I, media);
    const TOT = COVER + durs.reduce((a, b) => a + b, 0), t0 = t;
    t -= COVER;
    let i = 0, st = 0; while (i < durs.length - 1 && t >= st + durs[i]) { st += durs[i]; i++; }
    const s = t - st, last = i === durs.length - 1;
    const photos = (media && media.photos) || [];
    const items = I.scenes[i] === I.listScene && media && media.items, sts = items && itemStarts(I, durs[i]), at = items ? itemAt(sts, s) : 0;
    const own = items && items[at]; // 지금 말하는 것의 사진이 있으면 그걸 배경으로
    if (own) { const s0 = at ? sts[at] : 0, s1 = at + 1 < sts.length ? sts[at + 1] : durs[i]; photoBg(c, own.img, clamp((s - s0) / Math.max(0.1, s1 - s0)), i + at, 1 - ease((s - s0) / 0.5)); }
    else if (photos.length) photoBg(c, photos[i % photos.length].img, clamp(s / durs[i]), i, i ? 1 - ease(s / 0.5) : 0);
    else drawnBg(c, r, t);
    // 위쪽 고정 표시
    c.fillStyle = gold(c, 0, 8); c.fillRect(0, 0, (W * t0) / TOT, 10);
    topBar(c, r, I);
    // 장면 내용 (끝날 때 살짝 흐려짐)
    c.save(); c.globalAlpha = last ? 1 : clamp((durs[i] - s) / 0.25);
    panel(c, I, () => SCENES[I.scenes[i]](c, r, I, (d) => { const p = ease((s - d) / 0.5); return { a: p, dy: (1 - p) * 60 }; }, s, durs[i])); c.restore();
    if (I.who) presenter(c, I, i, s, durs[i], t0, media);
    // 자막
    if (!I.top && midScenes(durs, I).includes(i)) dealBand(c, r, I); // 장면이 흐려지는 동안에도 띠는 그대로
    const cap = media && media.caps && media.caps[i]; if (cap) { c.save(); if (I.who) c.translate(0, 85); caption(c, cap, s - LEAD, I.ja); c.restore(); } // 진행자의 턱을 가리지 않게 조금 아래로
    // 장면 바뀔 때 번쩍 (표지 → 훅은 같은 화면이 이어지니까 번쩍이지 않아요: 첫 1초에 가격이 하얗게 가려지지 않게)
    if (i > 0 && LOOK.cut === 1 && s < 0.4) { // 색 띠가 화면을 쓸고 지나감
      const x = -W * 1.3 + ease(s / 0.4) * W * 2.6; c.save(); c.fillStyle = gold(c, H / 2, H); c.beginPath();
      c.moveTo(x + 200, 0); c.lineTo(x + W * 0.8, 0); c.lineTo(x + W * 0.8 - 200, H); c.lineTo(x, H); c.fill(); c.restore();
    } else if (i > 0 && LOOK.cut === 2 && s < 0.3) { c.fillStyle = `rgba(0,0,0,${0.8 * (1 - s / 0.3)})`; c.fillRect(0, 0, W, H); } // 어두웠다 밝아짐
    else if (i > 0 && LOOK.cut === 0 && s < 0.22) { c.fillStyle = `rgba(255,255,255,${0.45 * (1 - s / 0.22)})`; c.fillRect(0, 0, W, H); }
    if (media && media.credit) T(c, media.credit, W / 2, 1880, 24, "#ffffff88", { w: 500 });
  }
  // 세 가지를 말하기 시작하는 시각(장면 시작 기준 초). 나레이션 시간을 모르면 장면을 고르게 나눠요
  const itemStarts = (I, dur) => (I.starts && I.starts.length === I.spoken.length ? I.starts : I.spoken.map((_, i) => (dur * i) / I.spoken.length));
  const itemAt = (st, s) => { let i = 0; while (i + 1 < st.length && s >= st[i + 1]) i++; return i; };
  function spokenStarts(chunks, names) {
    if (!chunks || !names) return null;
    const ws = chunks.flatMap((k) => k.ws), out = []; let j = 0;
    for (const n of names) {
      const first = n.split(" ")[0]; while (j < ws.length && !ws[j].w.startsWith(first)) j++;
      if (j >= ws.length) return null;
      out.push(LEAD + ws[j].s); j++;
    }
    return out;
  }
  // 표지를 JPEG 로 (유튜브 썸네일 올리기·내려받기용). 실패하면 null
  async function coverJpeg(r, I, media) {
    try {
      const cv = document.createElement("canvas"); cv.width = W; cv.height = H; cover(cv.getContext("2d"), r, I, media);
      for (const q of [0.88, 0.75, 0.6]) { // 유튜브 썸네일은 2MB 까지
        const b = await new Promise((ok) => cv.toBlob(ok, "image/jpeg", q));
        if (b && b.size < 2e6) return b;
      }
    } catch {}
    return null;
  }

  // ---------- 글/숫자 ----------
  const fmtScan = (iso) => { const m = /(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso || ""); return m ? `${+m[2]}. ${+m[3]}. ${m[4]}:${m[5]}` : "최근"; };
  const won = (n) => n.toLocaleString("ko-KR");
  // 198000 -> "19만 8천 원", 198500 -> "19만 8천5백 원" (읽기 좋게)
  function pSpeech(n) {
    const m = Math.floor(n / 10000), r = n % 10000, th = Math.floor(r / 1000), hu = Math.floor((r % 1000) / 100), rest = r % 100;
    const low = (th ? th + "천" : "") + (hu ? hu + "백" : "") + (rest ? rest : "");
    return [m ? m + "만" : "", low].filter(Boolean).join(" ") + " 원";
  }
  const dSpeech = (d, w) => { const [, m, dd] = d.split("-"); return `${+m}월 ${+dd}일 ${w}요일`; };
  const md = (d) => d.slice(5).replace("-", ".");
  function deltaFrom(rows, r) {
    const prev = (rows || []).find((x) => x.scanned_at < r.scanned_at && x.price !== r.price);
    if (!prev) return null; const d = r.price - prev.price;
    return { abs: Math.abs(d), up: d > 0 };
  }
  // 검색 결과의 편 정보 "RF362 07:05-08:55" -> {no: "RF362", time: "07:05 출발 → 08:55 도착"}. 예전 결과는 편명만 있어서 time 이 ""
  function flightOf(f, ja) {
    const m = /^(.*?)\s+(\d{2}:\d{2})-(\d{2}:\d{2})(\+1)?$/.exec(f || ""); if (!m) return { no: f || "", time: "" };
    return { no: m[1], time: ja ? `${m[2]}発 → ${m[4] ? "翌" : ""}${m[3]}着` : `${m[2]} 출발 → ${m[4] ? "다음 날 " : ""}${m[3]} 도착` };
  }
  function airline(r, ja) {
    const n = [r.out_flight, r.in_flight].map((f) => (ja ? JA_AIR : AIR)[((f || "").match(/^[A-Z0-9]{2}/) || [])[0]]).filter(Boolean);
    return [...new Set(n)].join(ja ? "・" : " · ");
  }
  const isWeekend = (r) => ["금", "토", "일"].includes(r.dwk) || ["토", "일"].includes(r.rwk);
  // ---------- 주제 (같은 도시라도 영상마다 다른 이야기) ----------
  // 기본은 가격 비교 이야기(ANGLES). 도시마다 몇 번째 영상인지(row.turn)에 따라 다섯 가지를 돌아가며 써요. 색·배치·문장·배경음도 같은 숫자로 바뀌어요.
  const ANGLES = { avg: "평균과 비교", rank: "날짜별 가격 순위", high: "가장 비싼 날과 비교", close: "가까운 날짜와 비교", week: "주말 출발과 비교" };
  // 여행지 이야기는 영상 창에서 직접 고르거나, 비교할 다른 날짜 가격이 모자랄 때만 써요.
  const TOPICS = {
    deal: { name: "특가·볼거리", desc: "볼거리", descJa: "見どころ" },
    food: { name: "먹거리", desc: "먹거리", descJa: "グルメ" },
    course: { name: "일정 코스", desc: "추천 코스", descJa: "モデルコース" },
    near: { name: "근교 나들이", desc: "근교 여행지", descJa: "近郊スポット" },
    tips: { name: "여행 팁", desc: "여행 팁 (시내 가는 길, 준비물, 기념품)", descJa: "旅のヒント（市内への行き方・準備・お土産）" },
  };
  const ORDER = {
    deal: ["hook", "compare", "dates", "spots", "end"], food: ["hook", "spots", "compare", "dates", "end"],
    course: ["hook", "dates", "spots", "compare", "end"], near: ["hook", "spots", "dates", "compare", "end"], tips: ["hook", "compare", "spots", "dates", "end"],
  };
  // 도시별 이야깃거리. 한 칸은 "나레이션으로 읽을 이름|사진 검색어(영어)".
  // spots·food 는 6개면 세 개씩 번갈아 쓰고, course 는 첫날·중간·마지막 날, tips 는 시내 가는 길·준비물·기념품 순서예요.
  const STORY = {
    KIX: {
      spots: ["도톤보리 먹거리 골목|Dotonbori", "오사카성 산책|Osaka Castle", "유니버설 스튜디오 재팬|Universal Studios Japan", "신세카이 츠텐카쿠|Tsutenkaku", "우메다 공중정원 야경|Umeda Sky Building", "가이유칸 수족관|Osaka Aquarium Kaiyukan"],
      food: ["타코야키|Takoyaki", "오코노미야키|Okonomiyaki", "쿠시카츠|Kushikatsu", "키츠네 우동|Kitsune udon", "구로몬 시장 해산물|Kuromon Ichiba Market", "오사카식 상자 초밥|Oshizushi"],
      course: ["도톤보리 먹거리 산책|Dotonbori night", "유니버설 스튜디오|Universal Studios Japan", "오사카성과 쇼핑|Shinsaibashi"],
      near: ["교토 기요미즈데라|Kiyomizu-dera", "나라 사슴 공원|Nara Park deer", "고베 항구 야경|Kobe Port Tower night"],
      tips: ["난카이 전철로 난바까지|Nankai Rapi:t", "이코카 교통카드|ICOCA card", "타코야키맛 과자|Dotonbori shop"],
    },
    FUK: {
      spots: ["나카스 포장마차|Nakasu yatai", "하카타 돈코츠 라멘|Hakata ramen", "다자이후 텐만구|Dazaifu Tenmangu", "오호리 공원|Ohori Park", "후쿠오카 타워|Fukuoka Tower", "캐널시티 하카타|Canal City Hakata"],
      food: ["하카타 돈코츠 라멘|Hakata ramen", "모츠나베|Motsunabe", "명란덮밥|Mentaiko", "미즈타키 닭전골|Mizutaki", "우엉튀김 우동|Goboten udon", "한입 교자|Gyoza"],
      course: ["나카스 포장마차 거리|Nakasu night", "다자이후 텐만구|Dazaifu Tenmangu", "캐널시티 쇼핑|Canal City Hakata"],
      near: ["유후인 온천 마을|Yufuin", "야나가와 뱃놀이|Yanagawa river boat", "모지코 레트로 거리|Mojiko Retro"],
      tips: ["지하철로 하카타역까지|Fukuoka City Subway", "하야카켄 교통카드|Hakata Station", "명란맛 과자|Mentaiko"],
    },
    NRT: {
      spots: ["시부야 스크램블 교차로|Shibuya crossing", "아사쿠사 센소지|Sensoji", "도쿄타워 야경|Tokyo Tower night", "도쿄 스카이트리|Tokyo Skytree", "메이지 신궁|Meiji Shrine", "신주쿠 오모이데 요코초|Omoide Yokocho"],
      food: ["에도마에 초밥|Nigirizushi", "몬자야키|Monjayaki", "쇼유 라멘|Shoyu ramen", "텐동|Tendon tempura", "메밀 소바|Soba noodles", "장어덮밥|Unadon"],
      course: ["아사쿠사와 스카이트리|Asakusa Skytree", "시부야와 하라주쿠|Harajuku Takeshita", "긴자 쇼핑|Ginza"],
      near: ["가마쿠라 대불|Kamakura Daibutsu", "하코네 온천|Hakone Lake Ashi", "가와구치코 후지산|Kawaguchiko Mount Fuji"],
      tips: ["공항 전철로 시내까지|Tokyo train station", "스이카 교통카드|Suica card", "도쿄바나나|Tokyo Banana"],
    },
    CTS: {
      spots: ["오도리 공원|Odori Park Sapporo", "오타루 운하|Otaru canal", "스스키노 징기스칸|Susukino", "삿포로 맥주 박물관|Sapporo Beer Museum", "모이와산 야경|Mount Moiwa night view", "홋카이도 신궁|Hokkaido Shrine"],
      food: ["징기스칸|Jingisukan", "미소 라멘|Miso ramen Sapporo", "수프카레|Soup curry", "카이센동|Kaisendon", "대게와 털게|Crab Nijo Market", "홋카이도 아이스크림|Hokkaido soft serve"],
      course: ["오도리 공원과 스스키노|Susukino night", "오타루 운하|Otaru canal", "니조 시장 해산물|Nijo Market Sapporo"],
      near: ["노보리베쓰 온천|Noboribetsu Jigokudani", "비에이 언덕|Biei Hokkaido", "조잔케이 온천|Jozankei"],
      tips: ["쾌속 열차로 삿포로역까지|Rapid Airport train Hokkaido", "키타카 교통카드|Sapporo Station", "시로이 코이비토|Shiroi Koibito"],
    },
    OKA: {
      spots: ["에메랄드빛 바다|Okinawa beach", "국제거리 쇼핑|Kokusai-dori Naha", "추라우미 수족관|Churaumi Aquarium", "슈리성 공원|Shuri Castle", "나미노우에 비치|Naminoue Beach", "츠보야 도자기 거리|Tsuboya Naha"],
      food: ["오키나와 소바|Okinawa soba", "고야 참푸루|Goya champuru", "타코라이스|Taco rice", "바다포도|Umibudo", "사타안다기|Sata andagi", "자색고구마 타르트|Beni imo tart"],
      course: ["국제거리 구경|Kokusai-dori night", "추라우미 수족관|Churaumi Aquarium", "바닷가 산책|Okinawa beach sunset"],
      near: ["고우리 대교|Kouri Bridge", "만좌모|Cape Manzamo", "차탄 아메리칸 빌리지|American Village Chatan"],
      tips: ["유이레일로 나하 시내까지|Okinawa Urban Monorail", "북부까지 갈 렌터카|Okinawa coast road", "친스코 과자|Chinsuko"],
    },
    NGO: {
      spots: ["나고야성|Nagoya Castle", "오스 상점가|Osu Nagoya", "히츠마부시 장어덮밥|Hitsumabushi", "아츠타 신궁|Atsuta Shrine", "오아시스 이십일|Oasis 21 Nagoya", "도요타 산업기술 기념관|Toyota Commemorative Museum"],
      food: ["히츠마부시|Hitsumabushi", "미소카츠|Misokatsu", "테바사키|Tebasaki", "미소니코미 우동|Miso nikomi udon", "키시멘|Kishimen", "팥 토스트|Ogura toast"],
      course: ["사카에 밤거리|Sakae Nagoya night", "나고야성과 오스 상점가|Nagoya Castle", "아츠타 신궁|Atsuta Shrine"],
      near: ["이누야마성|Inuyama Castle", "시라카와고 마을|Shirakawa-go", "다카야마 옛 거리|Takayama Sanmachi"],
      tips: ["뮤스카이로 나고야역까지|Meitetsu 2000 series", "마나카 교통카드|Nagoya Station", "우이로 떡|Uiro Nagoya"],
    },
    OIT: {
      spots: ["벳푸 지옥 온천 순례|Beppu Umi Jigoku", "유후인 마을 산책|Yufuin", "온천 료칸에서 휴식|Ryokan onsen", "벳푸 로프웨이|Beppu Ropeway", "다카사키야마 원숭이 공원|Takasakiyama monkey", "벳푸 해변 모래찜질|Beppu beach sand bath"],
      food: ["토리텐 닭튀김|Toriten", "벳푸 냉면|Beppu reimen", "온천 증기 찜 요리|Jigoku mushi", "당고지루|Dangojiru", "분고규 소고기|Wagyu beef", "온천 푸딩|Beppu pudding"],
      course: ["벳푸 온천|Beppu onsen steam", "유후인 긴린코 호수|Lake Kinrin", "벳푸 지옥 순례|Beppu hells"],
      near: ["구로카와 온천|Kurokawa Onsen", "우스키 석불|Usuki Stone Buddhas", "구주 꿈의 현수교|Kokonoe Yume Otsurihashi"],
      tips: ["공항버스로 벳푸까지|Beppu Station", "벳푸 버스 일일권|Kamenoi Bus", "온천 입욕제|Myoban Onsen"],
    },
    KMJ: {
      spots: ["구마모토성|Kumamoto Castle", "아소산 풍경|Mount Aso", "스이젠지 정원|Suizenji", "시모토리 상점가|Shimotori Kumamoto", "사쿠라노바바 조사이엔|Kumamoto Josaien", "구마몬 스퀘어|Kumamon"],
      food: ["구마모토 라멘|Kumamoto ramen", "말고기 회|Basashi", "연근 겨자 튀김|Karashi renkon", "타이피엔 당면|Taipien", "아카우시 소고기 덮밥|Gyudon beef bowl", "이키나리 당고|Ikinari dango"],
      course: ["시모토리 상점가 저녁|Shimotori Kumamoto", "아소산 드라이브|Aso Kusasenri", "구마모토성|Kumamoto Castle"],
      near: ["아소산 쿠사센리 초원|Kusasenri", "구로카와 온천|Kurokawa Onsen", "다카치호 협곡|Takachiho Gorge"],
      tips: ["공항버스로 시내까지|Kumamoto bus", "노면전차 일일권|Kumamoto City Tram", "구마몬 기념품|Kumamon"],
    },
    // 한국 도착 (일본어 영상). 자막이 말에 맞춰 나오게 구절 사이를 띄어 써요.
    ICN: {
      spots: ["ミョンドンで ショッピング|Myeongdong", "景福宮で 韓服体験|Gyeongbokgung hanbok", "クァンジャン市場の 屋台グルメ|Gwangjang Market", "北村の 韓屋めぐり|Bukchon Hanok Village", "Nソウルタワーの 夜景|N Seoul Tower night", "ソンスの カフェめぐり|Seongsu-dong"],
      food: ["サムギョプサル|Samgyeopsal", "カンジャンケジャン|Ganjang gejang", "ソルロンタン|Seolleongtang", "タッカンマリ|Dak hanmari", "トッポッキ|Tteokbokki", "冷麺|Naengmyeon"],
      course: ["ミョンドンの 夜散歩|Myeongdong night", "景福宮と 北村|Gyeongbokgung", "聖水で カフェと 買い物|Seongsu-dong"],
      near: ["水原の 華城|Hwaseong Fortress", "ナミソムの 並木道|Nami Island", "仁川の チャイナタウン|Incheon Chinatown"],
      tips: ["空港鉄道で ソウル駅まで|AREX train", "Tマネーカード|Seoul Subway", "韓国のり|Gim Korean seaweed"],
    },
    PUS: {
      spots: ["ヘウンデの ビーチ|Haeundae Beach", "カムチョン文化村|Gamcheon Culture Village", "チャガルチ市場の 海鮮|Jagalchi Market", "広安大橋の 夜景|Gwangan Bridge night", "海東龍宮寺|Haedong Yonggungsa", "松島の 海上ケーブルカー|Songdo Cable Car Busan"],
      food: ["デジクッパ|Dwaeji gukbap", "ミルミョン|Milmyeon", "種入り ホットク|Hotteok", "東莱パジョン|Pajeon", "釜山オムク|Eomuk", "チャガルチの 刺身|Jagalchi Market raw fish"],
      course: ["広安里の 夜景|Gwangalli", "カムチョン文化村|Gamcheon Culture Village", "ヘウンデの 海辺|Haeundae Beach"],
      near: ["慶州の 仏国寺|Bulguksa", "統営の 海|Tongyeong", "蔚山の 大王岩公園|Daewangam Park Ulsan"],
      tips: ["軽電鉄で 市内まで|Busan-Gimhae Light Rail", "Tマネーカード|Busan Metro", "韓国コスメ|Korean cosmetics"],
    },
    TAE: {
      spots: ["西門市場の 屋台|Seomun Market", "八公山の 自然|Palgongsan", "83タワーの 夜景|Daegu 83 Tower"],
      food: ["マクチャン|Makchang", "チムカルビ|Galbijjim", "ユッケジャン|Yukgaejang"],
      course: ["西門市場の 夜市|Seomun Market night", "八公山|Palgongsan", "東城路で 買い物|Dongseongno"],
      near: ["慶州の 古墳公園|Daereungwon Gyeongju", "安東の 河回村|Hahoe Village", "海印寺|Haeinsa"],
      tips: ["バスで 東大邱駅まで|Dongdaegu Station", "Tマネーカード|Daegu Metro", "韓国のり|Gim Korean seaweed"],
    },
    CJJ: {
      spots: ["上党山城の 散歩|Sangdangsanseong", "大統領の 別荘 青南台|Cheongnamdae", "スアムゴルの 壁画村|Suamgol Cheongju"],
      food: ["サムギョプサル|Samgyeopsal", "チョングッチャン|Cheonggukjang", "きのこ鍋|Beoseot jeongol"],
      course: ["スアムゴルの 夜景|Cheongju night", "青南台|Cheongnamdae", "上党山城|Sangdangsanseong"],
      near: ["俗離山の 法住寺|Beopjusa", "公州の 公山城|Gongsanseong", "丹陽の 渓谷|Danyang Dodamsambong"],
      tips: ["バスで 市内まで|Cheongju bus", "Tマネーカード|T-money card", "韓国のり|Gim Korean seaweed"],
    },
  };
  // 나중에 더한 도시. 위 도시들의 순서(영상 시작 주제를 정함)가 바뀌지 않게 뒤에 붙여요.
  Object.assign(STORY, {
    UKB: {
      spots: ["고베 포트타워|Kobe Port Tower", "기타노 이진칸 거리|Kitano Ijinkan", "메리켄 파크|Meriken Park Kobe", "난킨마치 차이나타운|Nankinmachi Kobe", "누노비키 허브 정원|Nunobiki Herb Garden", "롯코산 야경|Mount Rokko night view"],
      food: ["고베규 스테이크|Kobe beef", "소바메시|Sobameshi", "아카시야키|Akashiyaki", "난킨마치 고기만두|Nikuman", "고베 빵집 순례|Japanese bakery bread", "고베 치즈케이크|Japanese cheesecake"],
      course: ["하버랜드 야경|Kobe Harborland night", "기타노와 난킨마치|Nankinmachi Kobe", "롯코산 전망대|Mount Rokko"],
      near: ["아리마 온천|Arima Onsen", "히메지성|Himeji Castle", "아카시 해협 대교|Akashi Kaikyo Bridge"],
      tips: ["포트라이너로 산노미야까지|Port Liner Kobe", "이코카 교통카드|ICOCA card", "고베 푸딩|Custard pudding"],
    },
    HIJ: {
      spots: ["평화기념공원과 원폭 돔|Hiroshima Peace Memorial", "히로시마성|Hiroshima Castle", "슛케이엔 정원|Shukkeien", "혼도리 상점가|Hondori Hiroshima", "오리즈루 타워|Orizuru Tower", "미타키데라 산사|Mitaki-dera"],
      food: ["히로시마식 오코노미야키|Hiroshima okonomiyaki", "굴 구이|Grilled oysters", "붕장어덮밥|Anagomeshi", "국물 없는 탄탄멘|Tantanmen", "히로시마 츠케멘|Tsukemen", "모미지 만주|Momiji manju"],
      course: ["혼도리와 오코노미야키|Hondori Hiroshima", "미야지마 이쓰쿠시마 신사|Itsukushima Shrine", "평화기념공원 산책|Hiroshima Peace Memorial Park"],
      near: ["미야지마 바다 도리이|Itsukushima torii", "이와쿠니 긴타이교|Kintai Bridge", "오노미치 언덕길|Onomichi"],
      tips: ["공항버스로 히로시마역까지|Hiroshima Station", "노면전차 일일권|Hiroden", "모미지 만주|Momiji manju"],
    },
    FSZ: {
      spots: ["미호노마쓰바라와 후지산|Miho no Matsubara", "슨푸성 공원|Sunpu Castle", "니혼다이라 전망대|Nihondaira", "구노잔 도쇼구|Kunozan Toshogu", "시미즈항|Shimizu Port Mount Fuji", "초록빛 녹차밭|Shizuoka tea plantation"],
      food: ["시즈오카 오뎅|Shizuoka oden", "벚꽃새우 덮밥|Sakura ebi", "하마마쓰 교자|Hamamatsu gyoza", "장어덮밥|Unadon", "후지노미야 야키소바|Fujinomiya yakisoba", "시라스 덮밥|Shirasu don"],
      course: ["오뎅 골목의 저녁|Shizuoka city night", "미호노마쓰바라와 후지산|Miho no Matsubara", "녹차밭 산책|Shizuoka tea plantation"],
      near: ["시라이토 폭포|Shiraito Falls Fujinomiya", "아타미 온천|Atami", "유메노츠리바시 현수교|Yume no Tsuribashi Sumatakyo"],
      tips: ["공항버스로 시즈오카역까지|Shizuoka Station", "후지산 볼 맑은 날 확인|Mount Fuji Shizuoka", "시즈오카 녹차|Japanese green tea"],
    },
    MYJ: {
      spots: ["도고 온천 본관|Dogo Onsen Honkan", "마쓰야마성|Matsuyama Castle Ehime", "봇짱 열차|Botchan train Matsuyama", "오카이도 상점가|Okaido Matsuyama", "이시테지 절|Ishite-ji", "도고 공원|Dogo Park"],
      food: ["도미밥|Taimeshi", "냄비우동|Nabeyaki udon", "자코텐 어묵|Jakoten", "에히메 귤 주스|Mikan orange juice", "이마바리 닭구이|Yakitori", "마쓰야마 타르트 롤케이크|Matsuyama tart"],
      course: ["도고 온천 거리|Dogo Onsen night", "마쓰야마성|Matsuyama Castle Ehime", "오카이도 쇼핑|Okaido Matsuyama"],
      near: ["시마나미 해도|Shimanami Kaido", "바다 옆 시모나다역|Shimonada Station", "우치코 옛 거리|Uchiko"],
      tips: ["공항버스로 도고 온천까지|Dogo Onsen Station", "노면전차 일일권|Iyotetsu tram", "이마바리 수건|Imabari towel"],
    },
    TAK: {
      spots: ["리쓰린 공원|Ritsurin Garden", "다카마쓰성 터|Takamatsu Castle", "야시마 전망대|Yashima Takamatsu", "마루가메마치 상점가|Marugamemachi Takamatsu", "기타하마 앨리|Kitahama Alley Takamatsu", "시코쿠무라 민가 마을|Shikoku Mura"],
      food: ["사누키 우동|Sanuki udon", "닭다리 구이 호네츠키도리|Honetsukidori", "가마타마 우동|Kamatama udon", "자루우동|Zaru udon", "올리브 소고기|Wagyu beef", "와산본 과자|Wasanbon"],
      course: ["마루가메마치와 우동 한 그릇|Marugamemachi Takamatsu", "나오시마 예술 섬|Naoshima", "리쓰린 공원|Ritsurin Garden"],
      near: ["나오시마 예술 섬|Naoshima", "쇼도시마 올리브 섬|Shodoshima", "고토히라궁 돌계단|Kotohira-gu"],
      tips: ["공항버스로 다카마쓰역까지|Takamatsu Station", "고토덴 전철|Kotoden", "사누키 우동 면|Sanuki udon"],
    },
    KOJ: {
      spots: ["사쿠라지마 화산|Sakurajima", "센간엔 정원|Sengan-en", "시로야마 전망대|Shiroyama Kagoshima", "덴몬칸 번화가|Tenmonkan", "가고시마 수족관|Kagoshima Aquarium", "데루쿠니 신사|Terukuni Shrine"],
      food: ["흑돼지 샤부샤부|Shabu-shabu", "흑돼지 돈카츠|Tonkatsu", "시로쿠마 빙수|Shirokuma kakigori", "가고시마 라멘|Kagoshima ramen", "사츠마아게 어묵|Satsumaage", "가루칸 떡|Karukan"],
      course: ["덴몬칸의 저녁|Tenmonkan", "사쿠라지마 페리|Sakurajima ferry", "센간엔 정원|Sengan-en"],
      near: ["이부스키 모래찜질|Ibusuki", "기리시마 신궁|Kirishima Shrine", "지란 무사 마을|Chiran samurai"],
      tips: ["공항버스로 가고시마 시내까지|Kagoshima-Chuo Station", "시내버스 일일권|Kagoshima tram", "고구마 과자|Sweet potato Japan"],
    },
    KKJ: {
      spots: ["고쿠라성|Kokura Castle", "탄가 시장|Tanga Market", "모지코 레트로 거리|Mojiko Retro", "사라쿠라산 야경|Mount Sarakura night view", "간몬 해협|Kanmon Bridge", "고쿠라 강변 산책|Murasaki River Kitakyushu"],
      food: ["야키카레|Yaki curry", "고쿠라 야키우동|Yaki udon", "고등어 누카다키|Saba nitsuke", "야하타 한입 교자|Gyoza", "돈코츠 라멘|Tonkotsu ramen", "시모노세키 복어|Fugu sashimi"],
      course: ["고쿠라성과 탄가 시장|Kokura Castle", "모지코와 간몬 해협|Mojiko Retro", "사라쿠라산 전망대|Mount Sarakura"],
      near: ["시모노세키 가라토 시장|Karato Market", "아키요시다이 초원|Akiyoshidai", "쓰노시마 대교|Tsunoshima Bridge"],
      tips: ["공항버스로 고쿠라역까지|Kokura Station", "스고카 교통카드|Kitakyushu Monorail", "명란 선물|Mentaiko"],
    },
    SDJ: {
      spots: ["즈이호덴|Zuihoden", "아오바성 터 전망|Sendai Castle Masamune", "조젠지 가로수길|Jozenji-dori", "오사키 하치만구|Osaki Hachimangu", "센다이 아침 시장|Sendai Asaichi", "센다이 상점가|Ichibancho Sendai"],
      food: ["규탄 소 혀 구이|Gyutan", "즌다 떡|Zunda mochi", "마쓰시마 굴|Oysters Matsushima", "미나리 전골|Nabe hot pot", "조릿대 잎 모양 어묵|Sasakamaboko", "센다이 히야시추카|Hiyashi chuka"],
      course: ["규탄 골목의 저녁|Sendai night", "마쓰시마 유람선|Matsushima", "즈이호덴과 아오바성 터|Zuihoden"],
      near: ["마쓰시마 바다|Matsushima", "야마데라 산사|Yamadera", "긴잔 온천|Ginzan Onsen"],
      tips: ["공항 전철로 센다이역까지|Sendai Station", "스이카 교통카드|Suica card", "즌다 과자|Zunda"],
    },
    HSG: {
      spots: ["사가성 혼마루|Saga Castle", "유토쿠 이나리 신사|Yutoku Inari", "요시노가리 유적|Yoshinogari", "우레시노 온천|Ureshino Onsen", "다케오 온천|Takeo Onsen", "다케오 녹나무|Takeo Shrine camphor tree"],
      food: ["사가규 소고기|Wagyu beef", "요부코 오징어회|Squid sashimi", "시실리안 라이스|Sicilian rice Saga", "온천 두부|Yudofu", "사가 라멘|Tonkotsu ramen", "마루보로 과자|Marubolo"],
      course: ["우레시노 온천|Ureshino Onsen", "유토쿠 이나리 신사|Yutoku Inari", "사가성과 시내 산책|Saga Castle"],
      near: ["아리타 도자기 마을|Arita porcelain", "가라쓰성|Karatsu Castle", "오카와치야마 도자기 마을|Okawachiyama"],
      tips: ["공항버스로 사가역까지|Saga Station", "렌터카 예약|Karatsu coast", "우레시노 녹차|Japanese green tea"],
    },
    YGJ: {
      spots: ["미즈키 시게루 요괴 거리|Mizuki Shigeru Road", "가이케 온천|Kaike Onsen", "하나카이로 꽃 공원|Hanakairo", "다이센 산|Mount Daisen", "요나고성 터|Yonago Castle", "에시마 대교|Eshima Ohashi Bridge"],
      food: ["대게|Matsuba crab", "사카이미나토 해산물 덮밥|Kaisendon", "소뼈 라멘|Ramen bowl", "이즈모 소바|Izumo soba", "다이센 우유 아이스크림|Soft serve ice cream Japan", "흰오징어회|Squid sashimi"],
      course: ["가이케 온천|Kaike Onsen", "미즈키 시게루 거리|Mizuki Shigeru Road", "다이센 산 풍경|Mount Daisen"],
      near: ["돗토리 사구|Tottori Sand Dunes", "마쓰에성|Matsue Castle", "아다치 미술관 정원|Adachi Museum of Art"],
      tips: ["전철로 요나고역까지|Yonago Station", "렌터카 예약|Mount Daisen road", "요괴 캐릭터 기념품|Mizuki Shigeru Road"],
    },
  });
  STORY.HND = STORY.NRT;
  // 김포는 서울이라 인천과 같고, 시내 가는 길만 달라요
  STORY.GMP = { ...STORY.ICN, tips: ["地下鉄で ソウル市内まで|Gimpo Airport Station", ...STORY.ICN.tips.slice(1)] };
  // 라오스 비엔티안 (인천 출발 직항, 라오스 화면). 한국어 영상이에요.
  Object.assign(STORY, {
    VTE: {
      spots: ["황금 탑 파 탓 루앙|Pha That Luang", "빠뚜사이 개선문|Patuxai", "천 개의 불상 왓 시사켓|Wat Si Saket", "부다 파크 불상 공원|Buddha Park Vientiane", "메콩강 야시장|Vientiane night market", "호 파깨우 사원|Haw Phra Kaew"],
      food: ["라오스 쌀국수 퍼|Lao noodle soup", "다진 고기 무침 랍|Larb", "쫄깃한 국수 카오 삐악 센|Khao piak sen", "파파야 샐러드 땀막훙|Papaya salad Laos", "라오스 바게트 샌드위치|Khao jee pate", "시원한 비어라오|Beerlao"],
      course: ["메콩강 노을과 야시장|Mekong sunset Vientiane", "파 탓 루앙과 빠뚜사이|Patuxai", "왓 시사켓과 부다 파크|Buddha Park Vientiane"],
      near: ["방비엥 블루라군|Blue Lagoon Vang Vieng", "방비엥 강 카약|Vang Vieng kayaking", "남응움 호수|Nam Ngum lake"],
      tips: ["택시로 시내까지|Vientiane taxi", "라오스 돈 킵 현금|Lao kip banknotes", "라오스 커피 원두|Lao coffee beans"],
    },
  });
  // 이번 영상의 주제와 이야깃거리 세 가지. 목록에 없는 도시는 특가 영상(볼거리 장면 없이).
  function planOf(r, ja, turn) {
    const S = STORY[r.arr], keys = Object.keys(TOPICS), an = ja ? JA_CITY[r.arr] || r.an : r.an, n = r.nights;
    if (!S) return { topic: "deal", spots: null, labels: null, queries: [], title: "", badge: "", tagline: "" };
    const picked = TOPICS[r.topic] ? r.topic : "", topic = picked || keys[turn % keys.length];
    const pool = S[topic === "deal" ? "spots" : topic], round = picked ? turn : Math.floor(turn / keys.length);
    let items = pool.length > 3 && round % 2 ? pool.slice(3, 6) : pool.slice(0, 3), labels = null;
    if (topic === "course") {
      labels = ja ? ["初日", "2日目", "最終日"] : ["첫날", "둘째 날", "마지막 날"];
      if (n < 2) { items = [items[0], items[2]]; labels = [labels[0], labels[2]]; } // 1박 2일
    } else if (topic === "tips") labels = ja ? ["市内まで", "準備するもの", "お土産"] : ["시내까지", "준비물", "기념품"];
    const stay = ja ? `${n}泊${n + 1}日` : `${n}박 ${n + 1}일`;
    const [title, badge, tagline] = (ja ? {
      deal: [`${an}で 何する？`, "", ""], food: [`${an}で これ食べよう`, `${an} グルメ旅`, "グルメ旅"],
      course: [`${stay} モデルコース`, `${an} ${stay}コース`, "モデルコース"], near: [`${an}から 足を のばして`, `${an} 近郊の旅`, "近郊の旅"],
      tips: [`${an} 旅のヒント`, `${an} 旅のヒント`, "旅のヒント"],
    } : {
      deal: [`${an}에서 뭐 하지?`, "", ""], food: [`${an} 가면 이건 먹자`, `${an} 먹방 여행`, "먹방 여행"],
      course: [`${stay} 이렇게 놀자`, `${an} ${stay} 코스`, "추천 코스"], near: [`${an} 근교 나들이`, `${an} 근교 여행`, "근교 여행"],
      tips: [`${an} 가기 전에`, `${an} 여행 팁`, "여행 팁"],
    })[topic];
    return { topic, title, badge, tagline, labels, spots: items.map((x) => x.split("|")[0]), queries: items.map((x) => x.split("|")[1]) };
  }
  // 같은 노선의 다른 날짜 가격 (저장된 검색 결과에서). 같은 숙박 수가 3개 이상이면 그것만, 아니면 숙박 수와 상관없이 날짜마다 가장 싼 것.
  // 검색한 날이 이 표와 14일 넘게 차이 나는 가격은 빼고, 출발일이 가까운 30개까지만 비교해요.
  // rows: [{dep, arr, nights, dep_date, price, scanned_at}]  ->  날짜순 [{d, n, p, at}]
  const PEER_AGE = 14, PEER_MAX = 30;
  const dayGap = (a, b) => Math.abs(Date.parse(a.slice(0, 10)) - Date.parse(b.slice(0, 10))) / 864e5;
  function peersOf(rows, r) {
    const t = new Date(), today = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
    const all = (rows || []).filter((x) => x && x.dep === r.dep && x.arr === r.arr && x.dep_date !== r.dep_date && x.dep_date >= today && Number(x.price) > 0
      && x.scanned_at && r.scanned_at && dayGap(x.scanned_at, r.scanned_at) <= PEER_AGE);
    const same = all.filter((x) => Number(x.nights) === Number(r.nights)), byDay = new Map();
    for (const x of same.length >= 3 ? same : all) {
      const p = Number(x.price), had = byDay.get(x.dep_date);
      if (!had || p < had.p) byDay.set(x.dep_date, { d: x.dep_date, n: Number(x.nights), p, at: x.scanned_at.slice(0, 10) });
    }
    return [...byDay.values()].sort((a, b) => dayGap(a.d, r.dep_date) - dayGap(b.d, r.dep_date)).slice(0, PEER_MAX).sort((a, b) => (a.d < b.d ? -1 : 1));
  }
  // 가격 비교 이야기들. 비교할 날짜가 3개보다 적으면 null.
  // good: 이 표가 유리하게 나온 이야기. 유리하지 않으면 화면과 말도 있는 그대로 (rank 만 good 이 아니어도 쓸 수 있어요).
  // 각 이야기: {key, kind(장면 모양), good, badge, title, sub, sticker, claim(첫 화면 한 줄), tagline(유튜브 제목), hooks, says, desc}
  const wdOf = (d) => new Date(d + "T00:00:00Z").getUTCDay(), offDay = (d) => [5, 6, 0].includes(wdOf(d)); // 금·토·일 출발
  function storiesOf(r, x) { // x: info() 의 {ja, m, an}
    const ps = r.peers || []; if (ps.length < 3) return null;
    const { ja, m, an } = x, L = (ko, j) => (ja ? j : ko), say = (v) => (ja ? jaSay(r, v) : pSpeech(Math.round(v / 100) * 100)); // 비교 금액은 100원 단위로 읽어요
    const day = (d) => { const [, mm, dd] = d.split("-"); return L(`${+mm}월 ${+dd}일`, `${+mm}月${+dd}日`); };
    const R = (v) => Math.round(v / 1000) * 1000, mean = (a) => R(a.reduce((t, v) => t + v.p, 0) / a.length);
    const worth = (save, of) => save >= Math.max(5000, of * 0.05), pct = (save, of) => Math.round((save / of) * 100);
    const pr = ja ? say(r.price) : pSpeech(r.price), n = ps.length, total = n + 1, mixed = ps.some((v) => v.n !== r.nights);
    const all = [...ps, { d: r.dep_date, p: r.price, at: (r.scanned_at || "").slice(0, 10), me: true }].sort((a, b) => (a.d < b.d ? -1 : 1));
    const seen = all.map((v) => v.at).filter(Boolean).sort(), when = seen[0] === seen[seen.length - 1] ? md(seen[0]) : `${md(seen[0])}~${md(seen[seen.length - 1])}`;
    const sub = L(`같은 노선 다른 날짜 ${n}개 · ${mixed ? "숙박 일수 섞음" : `${r.nights}박 ${r.nights + 1}일`} · ${when} 검색`, `同じ路線の 他の日程 ${n}件・${mixed ? "泊数は 混在" : `${r.nights}泊${r.nights + 1}日`}・${when} 検索`);
    const out = {}, by = (a, b) => (b.p < a.p ? b : a), low = ps.reduce(by), under = r.price < mean(ps); // under: 평균보다 비싼 표는 "비싼 날보다 싸다"고 자랑하지 않아요
    { // 다른 날짜 평균
      const val = mean(ps), save = val - r.price, k = pct(save, val);
      out.avg = { kind: "bars", good: worth(save, val), val, save, pct: k, lab: L("다른 날짜 평균", "他の日の 平均"),
        badge: L("다른 날짜와 가격 비교", "他の日程と 価格比較"), title: L("이 가격, 저렴한 걸까?", "この価格、安いの？"),
        sticker: L(`▼ ${m(save)} (${k}%) 저렴해요`, `▼ ${m(save)}（${k}%）お得`), claim: L(`다른 날짜 평균보다 ${m(save)} 저렴해요`, `他の日の平均より ${m(save)} お得`),
        tagline: L(`평균보다 ${k}% 저렴`, `平均より${k}%お得`),
        hooks: [L(`${an} 왕복 ${pr}, 다른 날짜 평균보다 ${k}퍼센트 저렴해요!`, `${an}往復 ${pr}！ 他の日の 平均より ${k}パーセント 安い！`), L(`${an} 왕복이 ${pr}? 이 가격, 진짜 저렴한 걸까요?`, `${an}往復が、 ${pr}？ この価格、 本当に 安いの？`)],
        says: [L(`다른 날짜 ${n}개는 평균 ${say(val)}인데, 이 날짜는 ${say(save)} 더 저렴해요. 둘이 가면 ${say(save * 2)} 차이예요!`, `他の ${n}件の 日程は 平均 ${say(val)}。 この日程は ${say(save)} お得です。 2人なら ${say(save * 2)}の 差！`),
          L(`다른 날에 가면 평균 ${say(val)}. 이 날짜로 가면 ${say(save)}을 아낄 수 있어요.`, `他の日なら 平均 ${say(val)}。 この日程なら ${say(save)} 節約できます。`)],
        desc: L(`같은 노선 다른 날짜 ${n}개 평균 ${m(val)}보다 ${m(save)}(${k}%) 저렴해요`, `同じ路線の他の日程${n}件の平均 ${m(val)} より ${m(save)}（${k}%）お得`) };
    }
    { // 날짜별 가격 순위
      const rank = 1 + ps.filter((v) => v.p < r.price).length, best = rank === 1, good = rank <= Math.ceil(total * 0.3), gap = Math.abs(low.p - r.price);
      const nth = L(`${total}개 날짜 중 ${rank}번째로 저렴해요`, `${total}件中 ${rank}番目に 安い`), top = L(`검색한 ${total}개 날짜 중 최저가`, `検索した ${total}件で 最安値`);
      const cheapest = L(`제일 저렴한 날은 ${day(low.d)}, ${say(low.p)}이에요.`, `一番 安いのは ${day(low.d)}の ${say(low.p)}です。`);
      const lo = Math.min(low.p, r.price), hi = Math.max(r.price, ...ps.map((v) => v.p));
      out.rank = { kind: "chart", good, all, rank, best, range: L(`최저 ${m(lo)} ~ 최고 ${m(hi)}`, `最安 ${m(lo)} 〜 最高 ${m(hi)}`),
        badge: L("날짜별 가격 비교", "日付別の 価格比較"), title: L("언제 가야 저렴할까?", "いつ 行くのが 安い？"),
        sticker: best ? L(`${total}개 날짜 중 최저가!`, `${total}件の 日程で 最安値！`) : good ? nth : L(`최저가와 ${m(gap)} 차이`, `最安値との 差 ${m(gap)}`), claim: best ? top : good ? nth : "",
        tagline: best ? L(`${total}개 날짜 중 최저가`, `${total}日程で最安値`) : L("날짜별 가격 비교", "日付別の価格比較"),
        hooks: best ? [L(`${an} 왕복 ${pr}! ${total}개 날짜 중에 제일 저렴해요!`, `${an}往復 ${pr}！ ${total}件の 日程で 一番 安い！`), L(`${total}개 날짜를 비교해서 찾은 ${an} 최저가! 왕복 ${pr}!`, `${total}件の 日程を 比べて 見つけた 最安値！ ${an}往復 ${pr}！`)]
          : [good ? L(`${an} 왕복 ${pr}! ${total}개 날짜 중에 ${rank}번째로 저렴해요!`, `${an}往復 ${pr}！ ${total}件中 ${rank}番目に 安い！`) : L(`${an} 왕복 ${pr}! 다른 날짜와 비교해 봤어요.`, `${an}往復 ${pr}！ 他の日程と 比べてみました。`), L(`${an}, 언제 가야 저렴할까요? 이 날짜는 왕복 ${pr}!`, `${an}、 いつ 行くのが 安い？ この日程は 往復 ${pr}！`)],
        says: best ? [L(`${total}개 날짜를 늘어놓고 보면 이 날짜가 제일 저렴해요.`, `${total}件の 日程を 並べてみると、 この日程が 一番 安いです。`) + (gap ? L(` 그다음으로 저렴한 ${day(low.d)}보다도 ${say(gap)} 저렴해요.`, ` 次に 安い ${day(low.d)}より ${say(gap)} お得です。`) : "")]
          : good ? [L(`${total}개 날짜 중에 ${rank}번째로 저렴한 가격이에요. ${cheapest}`, `${total}件の 日程の中で ${rank}番目に 安い 価格です。 ${cheapest}`)]
            : [L(`${cheapest} 이 날짜는 그보다 ${say(gap)} 비싸니, 날짜를 옮길 수 있으면 같이 비교해 보세요.`, `${cheapest} この日程は それより ${say(gap)} 高いので、 日程を 変えられるなら 比べてみてください。`)],
        desc: best ? L(`검색한 ${total}개 날짜 중 최저가`, `検索した${total}件の日程で最安値`) : L(`검색한 ${total}개 날짜 중 ${rank}번째로 저렴한 가격 (최저가 ${md(low.d)} 출발 ${m(low.p)})`, `検索した${total}件の日程で${rank}番目に安い価格（最安 ${md(low.d)}発 ${m(low.p)}）`) };
    }
    { // 가장 비싼 날
      const hi = ps.reduce((a, b) => (b.p > a.p ? b : a)), save = hi.p - r.price;
      out.high = { kind: "bars", good: under && worth(save, hi.p), val: hi.p, save, pct: pct(save, hi.p), lab: L(`${x.day(hi.d)} 출발`, `${x.day(hi.d)}発`),
        badge: L("날짜만 바꿔도 이 차이", "日程だけで この差"), title: L("비싼 날엔 얼마?", "高い日は いくら？"),
        sticker: L(`▼ ${m(save)} 차이`, `▼ ${m(save)}の 差`), claim: L(`가장 비싼 날보다 ${m(save)} 저렴해요`, `一番 高い日より ${m(save)} お得`), tagline: L(`비싼 날보다 ${m(save)}↓`, `高い日より${m(save)}お得`),
        hooks: [L(`${an} 왕복 ${pr}! 날짜만 바꿔도 ${say(save)} 차이가 나요!`, `${an}往復 ${pr}！ 日程を 変えるだけで ${say(save)}の 差！`), L(`같은 ${an}인데 ${say(save)}이나 차이가 나요! 이 날짜는 왕복 ${pr}!`, `同じ ${an}行きで ${say(save)}の 差！ この日程は 往復 ${pr}！`)],
        says: [L(`제일 비싼 ${day(hi.d)}에 떠나면 ${say(hi.p)}. 이 날짜를 고르면 ${say(save)}을 아껴요.`, `一番 高い ${day(hi.d)}発は ${say(hi.p)}。 この日程なら ${say(save)} 節約できます。`),
          L(`같은 노선인데 ${day(hi.d)}엔 ${say(hi.p)}이에요. 이 날짜보다 ${say(save)} 더 비싸요.`, `同じ路線でも ${day(hi.d)}発は ${say(hi.p)}。 この日程より ${say(save)} 高いです。`)],
        desc: L(`가장 비싼 ${md(hi.d)} 출발 ${m(hi.p)}보다 ${m(save)} 저렴해요`, `一番高い ${md(hi.d)}発 ${m(hi.p)} より ${m(save)} お得`) };
    }
    { // 출발일이 3일 안쪽으로 가까운 날짜
      const near = ps.filter((v) => dayGap(v.d, r.dep_date) <= 3).sort((a, b) => dayGap(a.d, r.dep_date) - dayGap(b.d, r.dep_date)).slice(0, 4), low = near.length ? near.reduce(by) : null, save = low ? low.p - r.price : 0;
      if (near.length >= 2) {
        const hi = Math.max(...near.map((v) => v.p)), span = low.p === hi ? say(hi) : L(`${say(low.p)}에서 ${say(hi)}`, `${say(low.p)}から ${say(hi)}`);
        out.close = { kind: "rows", good: worth(save, low.p), save, all: all.filter((v) => v.me || near.some((q) => q.d === v.d)),
          badge: L("가까운 날짜와 가격 비교", "近い日程と 価格比較"), title: L("며칠 차이로 이 가격", "数日の差で この価格"),
          sticker: L(`가까운 날짜보다 ${m(save)} 이상 저렴해요`, `近い日程より ${m(save)}以上 お得`), claim: L(`가까운 날짜보다 ${m(save)} 이상 저렴해요`, `近い日程より ${m(save)}以上 お得`), tagline: L("가까운 날짜보다 저렴", "近い日程より安い"),
          hooks: [L(`${an} 왕복 ${pr}! 가까운 날짜는 더 비싸요!`, `${an}往復 ${pr}！ 近い日程は もっと 高いです！`), L(`며칠 차이로 ${an} 왕복이 ${pr}!`, `数日の差で ${an}往復が ${pr}！`)],
          says: [L(`가까운 날짜는 ${span}이에요. 이 날짜가 적어도 ${say(save)} 더 저렴해요.`, `近い日程は ${span}です。 この日程が 少なくとも ${say(save)} お得です。`),
            L(`날짜를 며칠만 옮겨도 ${span}이 돼요. 이 날짜를 놓치지 마세요!`, `数日 ずらすと ${span}に なります。 この日程を お見逃しなく！`)],
          desc: L(`3일 안쪽 다른 날짜보다 ${m(save)} 이상 저렴해요`, `前後3日以内の日程より ${m(save)}以上お得`) };
      }
    }
    { // 금·토·일 출발 평균 (이 표도 금·토·일 출발이면 다른 금·토·일과 비교)
      const g = ps.filter((v) => offDay(v.d)), mine = offDay(r.dep_date), val = g.length ? mean(g) : 0, save = val - r.price;
      if (g.length >= 2) out.week = { kind: "bars", good: under && worth(save, val), val, save, pct: pct(save, val), lab: mine ? L("다른 금·토·일 평균", "他の 金土日 平均") : L("금·토·일 출발 평균", "金土日発の 平均"),
        badge: mine ? L("주말 출발 가격 비교", "週末発の 価格比較") : L("주말·평일 가격 비교", "週末と平日の 価格比較"), title: mine ? L("주말 출발인데 이 가격", "週末発で この価格") : L("평일에 가면 얼마나 저렴할까?", "平日発なら いくら 安い？"),
        sticker: L(`▼ ${m(save)} 저렴해요`, `▼ ${m(save)} お得`), claim: mine ? L(`다른 주말 출발보다 평균 ${m(save)} 저렴해요`, `他の週末発より 平均 ${m(save)} お得`) : L(`주말 출발보다 평균 ${m(save)} 저렴해요`, `週末発より 平均 ${m(save)} お得`),
        tagline: mine ? L("주말 출발 특가", "週末発セール") : L("주말보다 저렴한 평일 출발", "週末より安い平日発"),
        hooks: mine ? [L(`주말에 떠나는 ${an} 왕복이 ${pr}!`, `週末発の ${an}往復が ${pr}！`), L(`${an} 왕복 ${pr}! 다른 주말보다 ${say(save)} 저렴해요!`, `${an}往復 ${pr}！ 他の 週末より ${say(save)} お得！`)]
          : [L(`${an}, 평일에 떠나면 왕복 ${pr}!`, `${an}、 平日発なら 往復 ${pr}！`), L(`${an} 왕복 ${pr}! 주말 출발보다 ${say(save)} 저렴해요!`, `${an}往復 ${pr}！ 週末発より ${say(save)} お得！`)],
        says: [mine ? L(`다른 금토일 출발은 평균 ${say(val)}이에요. 똑같이 주말에 떠나는데 ${say(save)} 더 저렴해요.`, `他の 金土日発は 平均 ${say(val)}。 同じ 週末発でも ${say(save)} お得です。`)
          : L(`금토일에 떠나면 평균 ${say(val)}이에요. 평일에 떠나는 이 날짜는 ${say(save)} 더 저렴해요.`, `金土日発は 平均 ${say(val)}。 平日発の この日程は ${say(save)} お得です。`)],
        desc: L(`${mine ? "다른 " : ""}금·토·일 출발 평균 ${m(val)}보다 ${m(save)} 저렴해요`, `${mine ? "他の" : ""}金土日発の平均 ${m(val)} より ${m(save)} お得`) };
    }
    for (const [k, v] of Object.entries(out)) { v.key = k; v.sub = sub; }
    return out;
  }
  // 이번 영상에서 할 비교 이야기 [첫 번째, 두 번째(없을 수도)]. 유리한 이야기 중에서 순서대로 돌고, 하나도 없으면 날짜별 순위를 있는 그대로.
  function pickStories(r, x, turn) {
    const S = storiesOf(r, x); if (!S) return [];
    const good = Object.keys(ANGLES).filter((k) => S[k] && S[k].good); if (!good.length) return [S.rank];
    const a = S[good.includes(r.topic) ? r.topic : good[turn % good.length]], from = good.indexOf(a.key);
    const rest = good.map((_, i) => S[good[(from + 1 + i) % good.length]]).filter((v) => v !== a);
    const b = rest.find((v) => v.kind !== a.kind) || (a.key !== "rank" ? S.rank : rest[0]); // 모양이 다른 장면을 먼저
    return b ? [a, b] : [a];
  }
  // 순위(TOP 5) 영상: r 은 1위 표, r.top 은 싼 순서의 표들, r.top_theme 은 {kind: "month"|"week", month, n(몇째 주), dep(출발 공항, 없으면 전체)}, r.top_days 는 비교한 출발일들
  function topInfo(r) {
    const I = info({ ...r, top: null, peers: [], topic: "", ok: false }, null), n = r.top.length, ja = I.ja;
    const city = (x) => (ja ? JA_CITY[x] : ""), from = r.top_theme.dep ? (ja ? `${I.dn}発 ` : `${I.dn} 출발 `) : "";
    const th = r.top_theme, P = ja ? `${th.month}月${th.n ? `第${th.n}週` : ""}` : `${th.month}월${th.n ? ` ${["첫", "둘", "셋", "넷", "다섯"][th.n - 1]}째 주` : ""}`;
    const seen = r.top.map((x) => (x.scanned_at || "").slice(0, 10)).filter(Boolean).sort(), a = seen[0] || "", b = seen[seen.length - 1] || "";
    const when = a === b ? md(a) : `${md(a)}~${md(b)}`, ds = r.top_days && r.top_days.length ? r.top_days : r.top.map((x) => x.dep_date).sort();
    // 비교한 출발일: "01.18~01.24" (빈 날이 있으면 개수도)
    const d0 = ds[0], d1 = ds[ds.length - 1], gap = dayGap(d0, d1) + 1 > ds.length;
    const span = d0 === d1 ? md(d0) : `${md(d0)}~${md(d1)}${gap ? (ja ? `の うち${ds.length}日` : ` 중 ${ds.length}일`) : ""}`;
    const M = mixOf(r), F = TOP_FMT[M.fmt], order = r.top.map((_, i) => i).slice(1); if (!F.open) order.reverse(); // 말하는 순서 (순위 - 1)
    // 1위 표와의 가격 차이. 엔화는 화면에 보이는(10엔 단위로 맞춘) 두 값의 차이
    const diff = (x) => (ja && I.unit === "円" ? jaYen(r, x.price) - jaYen(r, r.price) : x.price - r.price), dm = (x) => `${won(diff(x))}${I.unit}`, second = r.top[1];
    const quiz = [1, 2].slice(0, n - 1); quiz.splice(M.quiz % (quiz.length + 1), 0, 0); // 보기 세 개 중 1위의 자리
    return { ...I, top: true, fmt: M.fmt, open: !!F.open, order, quiz, say: M.say, titleNo: M.title, noteY: F.low || 0, look: { pal: M.pal, oy: F.low ? 0 : M.oy, big: false, cut: M.cut, bgm: M.bgm },
      rank: (k) => `${k}${ja ? "位" : "위"}`, diff, gap: (x) => (diff(x) > 0 ? `+${dm(x)}` : ja ? "同じ価格" : "같은 가격"),
      topCity: (x) => ({ d: ja ? `${city(x.dep) || x.dn}発` : `${x.dn} 출발`, t: city(x.arr) || x.an }), topic: "top", from, tagline: "", labels: null, spots: null,
      claim: second && diff(second) > 0 ? (ja ? `2位より ${dm(second)} 安い` : `2위보다 ${dm(second)} 더 저렴해요`) : "",
      badge: ja ? `${P} 出発・最安値ランキング` : `${P} 출발 최저가 순위`,
      period: P, topHead: ja ? `${P} ${from}韓国行き 往復` : `${P} ${from}일본 왕복`, topTitle: ja ? `${P} ${from}韓国行き TOP ${n}` : `${P} ${from}일본행 TOP ${n}`,
      topWhen: ja ? `${span}発を 比較・${when} 検索` : `${span} 출발 비교 · ${when} 검색`, when, span,
      topName: (x) => { const d = city(x.dep) || x.dn, t = city(x.arr) || x.an; return r.top_theme.dep ? t : `${d}→${t}`; },
      spoken: order.map((i) => `${i + 1}${ja ? "位" : "위"}`), listScene: "toplist",
      queries: order.map((i) => { const q = WIKI_Q[r.top[i].arr] || [ja ? "Seoul" : "Japan"]; return q[(i + M.say) % q.length]; }),
      scenes: F.scenes };
  }
  // 이번 영상의 모습. 영상 창에서 만들 때는 newMix 가 뽑아 row.mix 에 적어 두고, 없으면(점검용) turn 으로 정해요
  const mixOf = (r) => { if (r.mix) return r.mix; const t = r.turn || 0, k = Object.keys(TOP_FMT); return { fmt: k[t % k.length], pal: t % PALS.length, cut: t % 3, bgm: t % 4, oy: t % 2 ? 150 : 0, say: t % 6, title: t % 3, quiz: t % 3 }; };
  // 순위 영상의 첫 화면 사진: 이름으로 찾으면 벽이나 건물 사진이 섞여서, 위키미디어 파일을 정해 두고 그중에서만 골라요.
  // 1위 도시를 먼저 보여 주는 구성("first")만 도시 사진을 써요 (다른 구성은 답이 사진으로 새지 않게)
  const COVER_JP = ["080103 hakkai fuji.jpg", "Chureito Pagoda and Mount Fuji.jpg", "Chureito Pagoda and Mount Fuji 2023-03-07.jpg", "Chureito Pagoda and Mount Fuji (44951842365).jpg",
    "Torii, Fushimi Inari-Taisha.jpg", "Fushimi Inari-taisha senbon-torii, August 2019.jpg", "20181110 Fushimi Inari Torii 12.jpg", "Kinkaku-ji 2015.JPG", "Tokyo Tower, Minato City.jpg"];
  const COVER_KR = ["Gwanghwamun.JPG", "Royal Guard at Gwanghwamun Gate, Gyeongbokgung, Seoul.jpg", "Gwanghwamun is the main gate to the south of Gyeongbokgung Palace.jpg",
    "Seoul Night Skyline 2022.jpg", "Seoul at night from 63 building.jpg", "View from N Seoul Tower at night.jpg"];
  const coverFiles = (r) => (!r.top || mixOf(r).fmt === "first" ? [] : toKorea(r) ? COVER_KR : COVER_JP);
  function topScript(r, I) {
    const n = r.top.length, [, mm, dd] = r.dep_date.split("-"), P = `${I.period} ${I.from}`, one = r.top_theme.dep, pick = (a, k = I.say) => a[k % a.length], list = I.order.map((i) => [i + 1, r.top[i]]);
    const opts = I.quiz.map((i) => r.top[i]), second = r.top[1], g2 = I.diff(second);
    if (I.ja) {
      const say = (x) => (one ? JA_CITY[x.arr] : `${JA_CITY[x.dep]}から ${JA_CITY[x.arr]}`), pr = jaSay(r, r.price), go = `${+mm}月${+dd}日 出発`;
      const gap = (x) => (I.diff(x) > 0 ? `${I.unit === "円" ? "約" : ""}${won(I.diff(x))}${I.unit}` : "");
      const hook = {
        list: [`${P}韓国行き 往復、 安い順 トップ${n}！`, `${P}一番 安い 韓国行きは どこ？`, `${P}韓国行き、 ${n}位から 見ていきます！`],
        cards: [`${P}韓国行き、 ${n}位から 一枚ずつ めくります！`, `${P}韓国行き トップ${n}！ 1位は 往復 ${pr}です！`],
        bars: [`${P}韓国行き、 値段の 差は どれくらい？`, `往復 ${pr}から！ ${P}韓国行きを グラフで 比べます！`],
        quiz: [`クイズです！ ${P}往復 ${pr}の 路線は どこ？`, `往復 ${pr}！ ${P}一番 安い 韓国行きを 当ててください！`],
        first: [`${P}韓国行きの 1位は ${say(r)}！ ${go}、 往復 ${pr}！`, `1位から 発表！ ${P}一番 安いのは ${say(r)}、 ${go}で 往復 ${pr}！`],
        board: [`ご案内します！ ${P}韓国行き、 安い順 トップ${n}！`, `${P}韓国行きの 最安値を ご案内します！`],
      };
      const talk = {
        hook: pick(hook[I.fmt]),
        toplist: list.map(([k, x], j) => (I.open ? `${k}位は ${say(x)}、 ${gap(x) ? (j ? `${gap(x)}の 差です。` : `1位より ${gap(x)} 高いです。`) : "同じ 価格です。"}`
          : `${k}位は ${I.say % 2 && !one ? `${JA_CITY[x.dep]}発の ${JA_CITY[x.arr]}行き` : say(x)}、 ${jaSay(r, x.price)}です。`)).join(" "),
        topquiz: `${opts.map((x) => (one ? JA_CITY[x.arr] : `${JA_CITY[x.dep]}発`)).join("、 ")}。 一番 安いのは どれでしょう？`,
        topone: I.fmt === "quiz" ? `正解は ${say(r)}！ ${go}、 往復 ${pr}！`
          : I.say % 2 && g2 > 0 ? `1位は ${say(r)}！ 2位より ${gap(second)} 安い、 往復 ${pr}！ ${go}です。` : `1位は ${say(r)}！ ${go}、 往復 ${pr}！`,
        end: pick(["他の 週の ランキングも お届けします。 チャンネル登録と、 行きたい 路線の コメントを お願いします！", "価格は 変わることが あります。 スカイスキャナーで 確認して、 チャンネル登録も お願いします！",
          "あなたなら どこへ 行きますか？ コメントで 教えてください。 次の ランキングは チャンネル登録で！"]),
        recap: pick(["ランキングは 保存して、 旅行の 計画に 使ってください。 チャンネル登録も お願いします！", `トップ${n}を まとめました。 行きたい 路線を コメントで 教えてください！`]),
      };
      return I.scenes.map((k) => talk[k]);
    }
    const say = (x) => (one ? x.an : `${x.dn}에서 ${x.an}`), man = (v) => (v >= 10000 ? `${Math.floor(v / 10000)}만 원대` : pSpeech(v)), pr = pSpeech(r.price), go = `${+mm}월 ${+dd}일 출발`;
    const gap = (x) => { const d = I.diff(x); return d <= 0 ? "" : d < 1000 ? "천 원도 안 되는" : `약 ${pSpeech(Math.round(d / 1000) * 1000)}`; }; // 말로는 천 원 단위로, 화면에는 정확한 차이
    const hook = {
      list: [`${P}일본 왕복, 저렴한 순서대로 톱 ${n}!`, `${P}제일 저렴한 일본은 어디?`, `${P}일본 왕복, ${n}위부터 볼게요!`],
      cards: [`${P}일본 왕복, ${n}위부터 한 장씩 열어 볼게요!`, `${P}일본 왕복 톱 ${n}! 1위 가격은 ${pr}이에요!`],
      bars: [`${P}일본 왕복, 가격 차이가 얼마나 날까요?`, `왕복 ${pr}부터! ${P}일본 가격을 막대로 비교해 볼게요!`],
      quiz: [`퀴즈! ${P}왕복 ${pr}, 어디일까요?`, `왕복 ${pr}! ${P}제일 저렴한 일본을 맞혀 보세요!`],
      first: [`${P}일본행 1위는 ${say(r)}! ${go}, 왕복 ${pr}!`, `1위부터 공개할게요! ${P}제일 저렴한 곳은 ${say(r)}, ${go} 왕복 ${pr}!`],
      board: [`안내 말씀 드립니다! ${P}일본행, 저렴한 순서대로 톱 ${n}!`, `${P}일본행 최저가를 안내합니다!`],
    };
    const talk = {
      hook: pick(hook[I.fmt]),
      toplist: list.map(([k, x], j) => { // 표를 읽듯 끊지 않고, 앞 순위와 이어서 말하듯이
        const at = `${k}위는 ${I.say % 2 && !one ? `${x.dn} 출발 ${x.an}` : say(x)}, `, prev = j && man(list[j - 1][1].price) === man(x.price);
        if (I.open) return at + (!gap(x) ? "1위와 같은 가격이에요." : I.diff(x) < 1000 ? `1위와 ${gap(x)} 차이예요.` : !j ? `1위보다 ${gap(x)} 비싸요.` : j === list.length - 1 ? `${gap(x)} 차이예요.` : j % 2 ? `${gap(x)} 차이가 나고요.` : `${gap(x)} 더 비싸요.`);
        return at + (!j ? `${man(x.price)}예요.` : prev ? `${j % 2 ? "똑같이" : "여기도"} ${man(x.price)}고요.` : j === list.length - 1 ? `${man(x.price)}까지 떨어져요.` : `${man(x.price)}로 내려가요.`);
      }).join(" "),
      topquiz: `${opts.map((x) => x.an).join(", ")}. 셋 중에 제일 저렴한 곳은 어디일까요?`,
      topone: I.fmt === "quiz" ? `정답은 ${say(r)}! ${+mm}월 ${+dd}일에 떠나면 왕복 ${pr}이에요!`
        : I.say % 2 && g2 >= 1000 ? `1위는 ${say(r)}! 2위보다 ${gap(second)} 더 저렴하게, 왕복 ${pr}에 다녀올 수 있어요! ${go}이에요.` : `1위는 ${say(r)}! ${+mm}월 ${+dd}일에 떠나면 왕복 ${pr}이에요!`,
      end: pick(["다른 주 순위도 올라와요. 구독하고, 가고 싶은 노선은 댓글로 남겨 주세요!", "가격은 바뀔 수 있으니 네이버 항공권에서 확인하세요. 구독하면 다음 순위도 알려 드려요!",
        "여러분이라면 어디로 갈래요? 댓글로 알려 주시고, 구독하고 다음 순위도 받아 보세요!"]),
      recap: pick(["순위표는 저장해 두고 여행 계획할 때 보세요. 구독하면 다음 순위도 알려 드려요!", `톱 ${n}, 한눈에 정리했어요. 가고 싶은 곳은 댓글로 남겨 주세요!`]),
    };
    return I.scenes.map((k) => talk[k]);
  }
  // 유튜브 설명란의 순위 목록
  const topDesc = (r, I) => r.top.map((x, i) => {
    const d = I.ja ? JA_CITY[x.dep] || x.dn : x.dn, t = I.ja ? JA_CITY[x.arr] || x.an : x.an, p = I.ja && I.unit === "円" ? `約${I.m(x.price)}（₩${won(x.price)}）` : I.m(x.price);
    return `${i + 1}${I.ja ? "位" : "위"} ${d}(${x.dep})→${t}(${x.arr}) ${p} · ${I.day(x.dep_date)}~${I.day(x.ret_date)}`;
  });
  function info(r, delta) {
    if (r.top) return topInfo(r);
    const ja = toKorea(r); // 일본 출발(한국행)은 일본 시청자용 일본어 영상
    const drop = delta && !delta.up ? delta : null;
    const m = ja ? (n) => jaMoney(r, n) : (n) => won(n) + "원";
    const tag = drop ? { text: ja ? `▼ ${m(drop.abs)} 値下げ` : `▼ ${won(drop.abs)}원 내림`, bg: "#22c55e", fg: "#06240f" }
      : r.ok ? { text: ja ? "基準価格以下の特価" : "기준가 이하 특가", bg: "#ff4d5e", fg: "#fff" } : null;
    const turn = r.turn || 0, air = airline(r, ja), an = ja ? JA_CITY[r.arr] || r.an : r.an;
    const day = (d) => { const w = "日月火水木金土"[wdOf(d)], k = "일월화수목금토"[wdOf(d)]; return `${md(d)}(${ja ? w : k})`; };
    const cmp = pickStories(r, { ja, m, an, day }, turn), a = cmp[0];
    // 여행지 이야기는 직접 골랐거나 비교할 가격이 없을 때만
    const city = !a || TOPICS[r.topic], plan = city ? planOf(r, ja, turn) : { topic: a.key, badge: a.badge, tagline: a.tagline, spots: null, labels: null, queries: [], title: "" };
    const scenes = city ? ORDER[plan.topic] : turn % 2 ? ["hook", "compare", "dates", "compare2", "end"] : ["hook", "compare", "compare2", "dates", "end"];
    const out = flightOf(r.out_flight, ja), inn = flightOf(r.in_flight, ja);
    const fl = (f) => (f ? [(ja ? JA_AIR : AIR)[(f.match(/^[A-Z0-9]{2}/) || [])[0]], f].filter(Boolean).join(" ") : "");
    const wk = (w) => (ja ? jaWd(w) : w), n = r.nights;
    return {
      ja, dn: ja ? JA_CITY[r.dep] || r.dn : r.dn, an, day,
      num: ja ? (x) => jaNum(r, x) : won, unit: ja ? jaUnit(r) : "원", m,
      stay: ja ? `${n}泊${n + 1}日` : `${n}박 ${n + 1}일`, stay1: ja ? `${n}泊${n + 1}日` : `${n}박${n + 1}일`,
      // 엔화 환산 근거 (화면 아래 작은 글씨): "₩198,000・1円=9.46ウォン（12/17 欧州中央銀行）"
      fx: ja && r.jpy && r.jpy.rate > 0 ? `₩${won(r.price)}・1円=${(1 / r.jpy.rate).toFixed(2)}ウォン（${md(r.jpy.date || "") || "?"} ${r.jpy.src}）` : "",
      scan: fmtScan(r.scanned_at), price: ja ? jaNum(r, r.price) : won(r.price), od: `${md(r.dep_date)}(${wk(r.dwk)})`, rd: `${md(r.ret_date)}(${wk(r.rwk)})`, drop, tag, air, weekend: isWeekend(r),
      turn, topic: plan.topic, badge: plan.badge, tagline: plan.tagline, listTitle: plan.title, labels: plan.labels, queries: plan.queries,
      look: { pal: turn % PALS.length, oy: turn % 2 ? 150 : 0, big: Math.floor(turn / 2) % 2 === 1, cut: turn % 3, bgm: turn % 4 },
      fo: fl(out.no), fi: fl(inn.no), to: out.time, ti: inn.time, cmp, claim: a && a.good ? a.claim : "", lead: !city && a.good, spots: plan.spots, spoken: plan.spots, listScene: "spots",
      scenes: scenes.filter((k) => (k !== "compare" || a) && (k !== "compare2" || cmp[1]) && (k !== "spots" || plan.spots)),
    };
  }
  // 첫 문장: 여행지 이야기는 open 에서, 가격 비교는 이야기에 딸린 말에서. 비교 장면의 말도 영상마다 돌려 써요.
  const hookOf = (I, open) => { const a = open[I.topic] || I.cmp[0].hooks; return a[Math.floor(I.turn / 5) % a.length]; };
  const sayCmp = (I) => { const [a, b] = I.cmp.map((v) => v.says[Math.floor(I.turn / 5) % v.says.length]); return { compare: a, compare2: b }; };
  // 장면마다 나레이션 한 문장 (I.scenes 순서와 같아요)
  function script(r, I) {
    if (I.top) return topScript(r, I);
    if (I.ja) return scriptJa(r, I);
    // 첫 문장이 turn 0 의 말. 도시마다 영상 번호(I.turn)가 올라가면 다른 말로 바꿔 써요.
    const pr = pSpeech(r.price), n = r.nights, S = I.spots, L = I.labels, an = r.an, pick = (a, k = I.turn) => a[k % a.length];
    const open = {
      deal: [`${an} 왕복이 ${pr}?`, `${an} 항공권 찾고 있었다면, 왕복 ${pr}!`, `이번엔 ${an}! 왕복 ${pr}!`],
      food: [`${an} 먹방 여행, 왕복 ${pr}이면 떠나요!`, `배고플 때 보면 안 되는 ${an} 특가! 왕복 ${pr}!`],
      course: [`${n}박 ${n + 1}일 ${an} 여행, 비행기는 왕복 ${pr}!`, `${an} 가서 뭐 할지 다 짜 왔어요! 왕복 ${pr}!`],
      near: [`${an} 가면 여기까지 가 보세요! 왕복 ${pr}!`, `${an} 가 본 적 있다면 주목! 왕복 ${pr}!`],
      tips: [`${an} 처음 가도 괜찮아요! 왕복 ${pr}!`, `${an} 가기 전에 이것만 보세요! 왕복 ${pr}!`],
    };
    const go = `${dSpeech(r.dep_date, r.dwk)}`, back = `${dSpeech(r.ret_date, r.rwk)}`, air = I.air ? I.air.replaceAll(" · ", ", ") + " 직항으로" : "직항으로";
    const list = S && {
      deal: () => pick([`${an}에선 ${S[0]}, ${S[1]}, 그리고 ${S[2]}까지 즐길 수 있어요.`, `${an} 가면 ${S[0]}, ${S[1]}, ${S[2]}! 하나도 놓치지 마세요.`], Math.floor(I.turn / 5)),
      food: () => pick([`먹을 건 ${S[0]}, ${S[1]}, 그리고 ${S[2]}! 벌써 배고프죠?`, `${S[0]}, ${S[1]}, ${S[2]}까지! 하루 세 끼로는 모자라요.`], Math.floor(I.turn / 5)),
      course: () => S.map((x, i) => `${L[i]}엔 ${x}`).join(", ") + "! 이대로 따라가면 돼요.",
      near: () => `조금만 더 나가면 ${S[0]}, ${S[1]}, ${S[2]}도 있어요. 하루 빼서 다녀오세요!`,
      tips: () => `공항에선 ${S[0]}, 준비물은 ${S[1]}, 기념품은 ${S[2]}! 이것만 기억하세요.`,
    }[I.topic];
    const say = {
      hook: hookOf(I, open) + " " + (I.drop ? `지난번보다 ${pSpeech(I.drop.abs)} 더 내렸어요!` : r.ok ? "기준가 아래로 떨어진 특가예요!" : open[I.topic] ? "지금 이 가격이에요!" : ""),
      ...sayCmp(I),
      dates: pick([
        `${air} ${go}에 떠나서 ${back}에 돌아오는 ${n}박 ${n + 1}일.`,
        `날짜는 ${go} 출발, ${back} 도착! ${air} 다녀오는 ${n}박 ${n + 1}일이에요.`,
        `${go}, 달력에 표시해 두세요! ${air} 떠나서 ${back}에 돌아와요.`,
      ]) + (I.weekend ? pick([" 주말 끼고 다녀오기 딱 좋아요.", " 주말이 끼어 있어서 부담이 적어요."]) : ""),
      spots: list && list(),
      end: pick([
        `특가는 금방 사라져요. 네이버 항공권에서 확인하고, 구독해서 매일 ${dealWord(r)} 특가 받아 보세요!`,
        `가격은 바뀔 수 있으니 네이버 항공권에서 바로 확인하세요. 구독하면 내일 특가도 알려 드려요!`,
        `같이 갈 친구에게 보내 주세요! 가격은 네이버 항공권에서, 다음 특가는 구독으로 만나요.`,
        `여러분이라면 누구랑 갈래요? 댓글로 알려 주시고, 구독하고 다음 특가도 받아 보세요!`,
      ]),
    };
    return I.scenes.map((k) => say[k].trim());
  }
  // 일본어 나레이션. 자막이 말에 맞춰 나오도록 구절 사이를 띄어 써요 (자막에는 띄어쓰기 없이 붙여서 보여 줘요).
  function scriptJa(r, I) {
    const n = r.nights, d = (x, w) => { const [, mm, dd] = x.split("-"); return `${+mm}月${+dd}日 ${jaWd(w)}曜日`; };
    const pr = jaSay(r, r.price), S = I.spots, L = I.labels, an = I.an, pick = (a, k = I.turn) => a[k % a.length];
    const open = {
      deal: [`${an}往復が、 ${pr}？`, `${an}行きを 探しているなら、 往復 ${pr}！`, `今回は ${an}！ 往復 ${pr}！`],
      food: [`${an} グルメ旅、 往復 ${pr}！`, `お腹が すいている時は 見ないで！ ${an}往復 ${pr}！`],
      course: [`${n}泊${n + 1}日の ${an}旅行、 往復 ${pr}！`, `${an}の 旅プラン、 作ってきました！ 往復 ${pr}！`],
      near: [`${an}に 行くなら ここまで！ 往復 ${pr}！`, `${an}が 2回目の 方、 注目！ 往復 ${pr}！`],
      tips: [`初めての ${an}でも 大丈夫！ 往復 ${pr}！`, `${an}に 行く前に これだけ 見て！ 往復 ${pr}！`],
    };
    const go = d(r.dep_date, r.dwk), back = d(r.ret_date, r.rwk), air = I.air ? I.air.replaceAll("・", "、 ") + "の 直行便で、" : "直行便で、";
    const list = S && {
      deal: () => pick([`${an}では、 ${S[0]}、 ${S[1]}、 そして ${S[2]}も 楽しめます。`, `${an}に 行ったら、 ${S[0]}、 ${S[1]}、 ${S[2]}！ どれも 外せません。`], Math.floor(I.turn / 5)),
      food: () => pick([`食べたいのは、 ${S[0]}、 ${S[1]}、 そして ${S[2]}！ もう お腹が すいてきますね。`, `${S[0]}、 ${S[1]}、 ${S[2]}まで！ 一日 三食では 足りません。`], Math.floor(I.turn / 5)),
      course: () => S.map((x, i) => `${L[i]}は ${x}`).join("、 ") + "！ このまま 真似して ください。",
      near: () => `少し 足を のばせば、 ${S[0]}、 ${S[1]}、 ${S[2]}も あります。`,
      tips: () => `空港からは ${S[0]}、 準備するのは ${S[1]}、 お土産は ${S[2]}！`,
    }[I.topic];
    const say = {
      hook: hookOf(I, open) + " " + (I.drop ? `前回より ${jaSay(r, I.drop.abs)} 値下がり！` : r.ok ? "基準価格を 下回る 特価です！" : open[I.topic] ? "今 この価格です！" : ""),
      ...sayCmp(I),
      dates: pick([
        `${air} ${go}に 出発、 ${back}に 帰ってくる ${n}泊${n + 1}日。`,
        `日程は ${go} 出発、 ${back} 帰国！ ${air} ${n}泊${n + 1}日の 旅です。`,
        `${go}、 カレンダーに メモしてください！ ${air} ${back}に 帰ってきます。`,
      ]) + (I.weekend ? pick([" 週末旅行に ぴったりです。", " 週末を はさむので 行きやすいです。"]) : ""),
      spots: list && list(),
      end: pick([
        "セールは すぐ 終わるかも。 スカイスキャナーで チェックして、 チャンネル登録で 毎日 韓国行きの セール情報を 受け取ってください！",
        "価格は 変わることが あります。 スカイスキャナーで 確認して、 チャンネル登録で 次の セールも お見逃しなく！",
        "一緒に 行きたい 友だちに 送ってください！ 価格は スカイスキャナーで、 次の セールは チャンネル登録で！",
        "あなたなら 誰と 行きますか？ コメントで 教えてください。 チャンネル登録も お願いします！",
      ]),
    };
    return I.scenes.map((k) => say[k].trim());
  }
  // 유튜브 설명란에 더할 줄 (가격 비교, 볼거리)
  const cmpDesc = (I) => (I.cmp.length ? [...I.cmp.map((v) => v.desc), `${I.ja ? "比較の基準" : "비교 기준"}: ${I.cmp[0].sub.replace(/([ぁ-んァ-ン一-龥]) (?=[^\s])/g, "$1")}`] : []);
  function descLines(r, I) {
    if (I.top) return topDesc(r, I);
    const timed = (no, t) => (t ? `${no} (${t})` : no);
    if (I.ja) return [
      ...cmpDesc(I),
      ...(I.fo || I.fi ? [`便名: 行き ${timed(I.fo, I.to) || "要確認"}・帰り ${timed(I.fi, I.ti) || "要確認"}`] : []),
      ...(I.spots ? [`${I.an}の${TOPICS[I.topic].descJa}: ${I.spots.map((x) => x.replaceAll(" ", "")).join("、")}`] : []),
    ];
    return [
      ...cmpDesc(I),
      ...(I.fo || I.fi ? [`편명: 가는 편 ${timed(I.fo, I.to) || "확인 필요"} · 오는 편 ${timed(I.fi, I.ti) || "확인 필요"}`] : []),
      ...(I.spots ? [`${r.an} ${TOPICS[I.topic].desc}: ${I.spots.join(", ")}`] : []),
    ];
  }

  // ---------- 미디어 준비 ----------
  // 서버 응답 -> {audio: ArrayBuffer, align, note}. JSON(ElevenLabs)이면 정렬 정보도 같이 와요.
  async function readTts(res) {
    if (!res.ok) { let m = ""; try { m = (await res.json()).error; } catch {} throw new Error(m || "나레이션 서버 오류 " + res.status); }
    let note = ""; try { note = decodeURIComponent(res.headers.get("X-TTS-Note") || ""); } catch {}
    if ((res.headers.get("Content-Type") || "").includes("json")) {
      const j = await res.json(), bin = atob(j.audio_base64 || ""), u8 = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
      return { audio: u8.buffer, align: j.alignment || null, engine: j.engine || "", note, voice: res.headers.get("X-TTS-Voice") || j.voice || "" };
    }
    return { audio: await res.arrayBuffer(), align: null, engine: "", note, voice: res.headers.get("X-TTS-Voice") || "" };
  }
  const loadImg = (url) => new Promise((ok, no) => {
    const im = new Image(); im.crossOrigin = "anonymous"; im.decoding = "async";
    const t = setTimeout(() => no(new Error("사진 시간 초과")), 12000);
    im.onload = () => { clearTimeout(t); ok(im); }; im.onerror = () => { clearTimeout(t); no(new Error("사진을 못 받았어요")); };
    im.src = url;
  });
  const shuffle = (a) => { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  // 최근 영상에 쓴 사진 주소 (이 브라우저에만 기억). 같은 사진이 다음 영상에 또 나오지 않게 해요.
  const USED_KEY = "shorts_photos_used";
  const usedPhotos = () => { try { return new Set(JSON.parse(localStorage.getItem(USED_KEY) || "[]")); } catch { return new Set(); } };
  function keepUsed(photos) { try { localStorage.setItem(USED_KEY, JSON.stringify([...new Set([...usedPhotos(), ...photos.map((p) => p.url)])].slice(-150))); } catch {} }
  const rot = (a, n) => a.map((_, i) => a[(i + n) % a.length]);
  // 사진 목록에서 검색어별로 번갈아 고르기 (같은 분위기 사진이 연달아 나오지 않게)
  // 최근 영상에 쓴 사진은 뒤로 미뤄요
  function interleave(lists, n) {
    const old = usedPhotos(), pools = lists.map((l) => shuffle([...(l || [])]).sort((a, b) => old.has(a.url) - old.has(b.url))), picked = [], seen = new Set();
    for (let k = 0; picked.length < n && pools.some((p) => p.length); k++) {
      const p = pools[k % pools.length].shift(); if (p && !seen.has(p.url)) { seen.add(p.url); picked.push(p); }
    }
    return picked;
  }
  async function loadAll(list, want) {
    const imgs = await Promise.allSettled(list.map((p) => loadImg(p.url).then((img) => ({ ...p, img }))));
    return imgs.filter((x) => x.status === "fulfilled").map((x) => x.value).slice(0, want);
  }

  // ---------- 키 없이 쓰는 사진: 위키미디어 공용 (Wikimedia Commons) ----------
  // Pexels 키가 없거나 Pexels 가 실패하면 브라우저에서 바로 찾아요(키 필요 없음, origin=* 로 CORS 허용).
  // 자유 이용 라이선스(CC0·퍼블릭 도메인·CC BY·CC BY-SA)이고 큰 사진만 쓰고, 작가·라이선스는 영상 아래와 유튜브 설명란에 적어요.
  const WIKI_Q = {
    KIX: ["Dotonbori night", "Osaka Castle", "Shinsekai Osaka"], FUK: ["Nakasu Fukuoka night", "Fukuoka Tower", "Ohori Park Fukuoka"],
    NRT: ["Shibuya crossing", "Tokyo Tower night", "Sensoji Asakusa"], HND: ["Shibuya crossing", "Tokyo Tower night", "Sensoji Asakusa"],
    CTS: ["Odori Park Sapporo", "Otaru canal", "Susukino night"], OKA: ["Okinawa beach", "Kokusai-dori Naha", "Kouri bridge Okinawa"],
    NGO: ["Nagoya Castle", "Nagoya TV Tower", "Osu Kannon Nagoya"], OIT: ["Beppu onsen", "Yufuin", "Beppu hells"],
    KMJ: ["Kumamoto Castle", "Suizenji Jojuen garden", "Kusasenri"],
    UKB: ["Kobe Port Tower", "Kitano Ijinkan", "Meriken Park Kobe"], HIJ: ["Itsukushima Shrine", "Hiroshima Castle", "Shukkeien"],
    FSZ: ["Miho no Matsubara", "Nihondaira", "Kunozan Toshogu"], MYJ: ["Dogo Onsen Honkan", "Matsuyama Castle Ehime", "Shimonada"],
    TAK: ["Ritsurin Garden", "Naoshima", "Shodoshima"], KOJ: ["Sakurajima", "Sengan-en", "Ibusuki"],
    KKJ: ["Kokura Castle", "Mojiko Retro", "Kanmon Bridge"], SDJ: ["Zuihoden", "Matsushima", "Jozenji-dori"],
    HSG: ["Yutoku Inari", "Karatsu Castle", "Yoshinogari"], YGJ: ["Mount Daisen", "Mizuki Shigeru Road", "Tottori Sand Dunes"],
    ICN: ["Gyeongbokgung", "Myeongdong night", "N Seoul Tower"], GMP: ["Gyeongbokgung", "Myeongdong night", "N Seoul Tower"],
    PUS: ["Haeundae Beach", "Gamcheon Culture Village", "Gwangan Bridge night"], TAE: ["Daegu Korea", "Seomun Market Daegu", "Daegu E-World"],
    CJJ: ["Cheongju", "Sangdangsanseong", "Cheongnamdae"],
    VTE: ["Pha That Luang", "Patuxai", "Wat Si Saket"],
  };
  const FREE_LIC = /^(cc0|public domain|pd[- ]|cc[- ]by(-sa)?[- ]\d)/i;
  const plain = (h) => String(h || "").replace(/<[^>]*>/g, " ").replace(/&nbsp;|&#160;/g, " ").replace(/&amp;/g, "&").replace(/&[a-z#0-9]+;/gi, "").replace(/\s+/g, " ").trim();
  // Commons API 응답(query.pages) -> [{url, by, link, lic, src:"commons", tall}] (쓸 수 없는 사진은 뺌)
  function commonsPick(j) {
    const pages = Object.values(((j && j.query) || {}).pages || {});
    const out = [];
    for (const p of pages) {
      const ii = p && p.imageinfo && p.imageinfo[0], m = (ii && ii.extmetadata) || {};
      if (!ii || !/^image\/jpe?g$/i.test(ii.mime || "") || Math.max(ii.width || 0, ii.height || 0) < 1500) continue;
      const lic = plain(m.LicenseShortName && m.LicenseShortName.value);
      if (!FREE_LIC.test(lic)) continue;
      const yr = /(19|20)\d\d/.exec(plain(m.DateTimeOriginal && m.DateTimeOriginal.value)); // 너무 옛날 사진(엽서 등)은 빼요
      if (yr && +yr[0] < 2005) continue;
      out.push({ url: ii.thumburl || ii.url, by: plain(m.Artist && m.Artist.value).slice(0, 40) || "작가 미상", link: ii.descriptionurl || "", lic, src: "commons", name: String(p.title || ""), cats: plain(m.Categories && m.Categories.value), rank: p.index || 0, tall: (ii.height || 0) >= (ii.width || 0) });
    }
    return out.sort((a, b) => b.tall - a.tall); // 세로 사진 먼저 (쇼츠 화면에 덜 잘려요)
  }
  // 위키미디어는 뒤쪽 결과로 갈수록 이름만 같은 역·건물 사진이 섞여요. 검색어에 가까운 n장만, 여행지 같지 않은 제목은 빼고 써요
  // (검색어에 그 말이 들어 있으면 일부러 찾는 것이라 그대로 둬요). 다 빠지면 가까운 것이라도 써요.
  const DULL = /station|\bstops?\b|building|office|school|universit|hospital|hotel|apartment|parking|\bmaps?\b|\bsigns?\b|plaque|manhole|\bbus(es)?\b|\btrains?\b|\btrams?\b|railway|\bline\b|series|construction|\bwalls?\b|\bstones?\b|\brocks?\b|\blava\b|\bash\b|\bsoil\b|\bfloor\b|detail|texture|close.?up|駅|ビル|庁舎|学校|病院/gi;
  // 탈것·경기 사진은 도시 이름만 같은 엉뚱한 사진이라 아예 안 써요. 제목뿐 아니라 위키미디어 분류(cats)도 봐요
  // (거리 사진에는 지나가는 차가 흔해서, 분류에서는 오토바이·경주·모터쇼처럼 그게 주인공인 말만 걸러요).
  const RIDE = /motor.?cycles?|motor.?bikes?|motorsports?|moto.?gp|super.?bikes?|\bracing\b|\braces?\b|\bracers?\b|race.?cars?|grand prix|formula (one|1)|motor ?shows?|auto ?salon|speedway/gi;
  const RIDE_NAME = /\b(honda|yamaha|kawasaki|suzuki|ducati|nissan|mazda|subaru|cars?|automobiles?|vehicles?|trucks?|bikes?|bicycles?|scooters?|circuit)\b|オートバイ|バイク|レース|自動車/gi;
  function nearest(list, q, n) {
    const has = q.toLowerCase(), hit = (t, re) => (String(t || "").match(re) || []).some((w) => !has.includes(w.toLowerCase()));
    const by = list.filter((p) => !hit(p.name, RIDE) && !hit(p.name, RIDE_NAME) && !hit(p.cats, RIDE)).sort((a, b) => a.rank - b.rank);
    const good = by.filter((p) => !hit(p.name, DULL));
    return (good.length ? good : by).slice(0, n);
  }
  // 한꺼번에 많이 찾으면 위키미디어가 잠깐 거절(429)해서, 한 번에 하나씩 찾고 거절되면 조금 쉬었다 다시 해요.
  // 영상 만들기가 끝없이 기다리지 않게, 첫 검색부터 40초가 지나면 남은 검색은 포기해요.
  const WIKI = { gap: 1500, limit: 40000 };
  let wikiLine = Promise.resolve(), wikiLeft = 0, wikiFrom = 0;
  function commonsSearch(q, once = commonsOnce) {
    if (!wikiLeft++) wikiFrom = Date.now();
    const job = wikiLine.then(async () => {
      for (let k = 1; ; k++) {
        if (Date.now() - wikiFrom > WIKI.limit) throw new Error("위키미디어 사진 검색이 너무 오래 걸려요");
        try { return await once(q); }
        catch (e) { if (k >= 3 || e.name === "AbortError") throw e; await new Promise((ok) => setTimeout(ok, WIKI.gap * k)); }
      }
    }).finally(() => { wikiLeft--; });
    wikiLine = job.catch(() => {});
    return job;
  }
  // q: 검색어, 또는 파일 이름 목록(그 파일들만)
  async function commonsOnce(q) {
    const u = "https://commons.wikimedia.org/w/api.php?" + new URLSearchParams({
      action: "query", format: "json", origin: "*", ...(Array.isArray(q) ? { titles: q.map((x) => "File:" + x).join("|") }
        : { generator: "search", gsrnamespace: "6", gsrlimit: "40", gsrsearch: q + " filetype:bitmap" }), prop: "imageinfo", iiprop: "url|size|mime|extmetadata", iiurlwidth: "1920",
      iiextmetadatafilter: "LicenseShortName|Artist|DateTimeOriginal|Categories",
    });
    const ctl = new AbortController(), tm = setTimeout(() => ctl.abort(), 12000);
    try {
      const res = await fetch(u, { signal: ctl.signal });
      if (!res.ok) throw new Error("위키미디어 사진 검색 오류 " + res.status);
      return commonsPick(await res.json());
    } finally { clearTimeout(tm); }
  }
  // 사진 고르기: 0) hooks.aiPhotos(AI 그림)  1) hooks.photos(Pexels)  2) 모자라면 위키미디어 공용으로 채우기  3) 그래도 없으면 그림 배경
  // 돌려주는 값: {photos, err(Pexels 를 못 쓴 이유), src("ai" | "pexels" | "commons" | "both" | ""), kinds(쓴 곳 목록), cerr(위키미디어도 실패한 이유), aerr(AI 그림을 못 쓴 이유)}
  async function getPhotos(r, hook, want, fetchCommons = commonsSearch, ai = null, own = null) {
    let photos = [], err = "", aerr = "";
    if (own && own.length) photos = await loadAll(own.slice(0, want + 2).map((p) => ({ ...p, src: "own" })), want); // 내 사진 (오래 안 쓴 것부터)
    if (ai && photos.length < want) {
      try {
        const list = ((await ai(r.arr)) || []).map((p) => ({ ...p, src: "ai" })), need = want - photos.length;
        const more = await loadAll(list.slice(0, need + 2), need); // 서버가 오래 안 쓴 그림부터 줘요 (그 순서 그대로)
        photos = photos.concat(more);
        if (!more.length) aerr = list.length ? "AI 그림을 불러오지 못했어요" : "AI 그림이 없어요";
      } catch (e) { aerr = e.message; }
    }
    if (photos.length >= want) { /* AI 그림으로 다 채웠어요 */ }
    else if (hook) {
      const need = want - photos.length, seen0 = new Set(photos.map((p) => p.url));
      const qs = (PHOTO_Q[r.arr] && rot([...PHOTO_Q[r.arr], ...(WIKI_Q[r.arr] || [])], r.turn || 0).slice(0, 2)) || (toKorea(r) ? ["Korea travel", "Seoul street"] : toLaos(r) ? ["Laos travel", "Laos temple"] : [r.an_en || "Japan travel", "Japan street"]);
      const lists = await Promise.allSettled(qs.map((q) => hook(q)));
      const bad = lists.find((x) => x.status === "rejected");
      const picked = interleave(lists.map((x) => (x.status === "fulfilled" ? (x.value || []).filter((p) => !seen0.has(p.url)).map((p) => ({ ...p, src: "pexels" })) : [])), need + 3);
      const more = await loadAll(picked, need);
      if (!more.length) err = (bad && bad.reason && bad.reason.message) || (picked.length ? "Pexels 사진을 불러오지 못했어요" : "Pexels 검색 결과가 없어요");
      photos = photos.concat(more);
    } else err = "사진 서버가 연결돼 있지 않아요";
    let cerr = "";
    if (photos.length < want) {
      try {
        const qs = (WIKI_Q[r.arr] && rot(WIKI_Q[r.arr], r.turn || 0)) || (toKorea(r) ? ["Seoul night", "Korea street"] : toLaos(r) ? ["Laos temple", "Mekong Laos"] : ["Japan city night", "Japan street"]);
        const lists = await Promise.allSettled(qs.map((q) => fetchCommons(q)));
        const seen = new Set(photos.map((p) => p.url));
        const picked = interleave(lists.map((x, i) => (x.status === "fulfilled" ? nearest(x.value, qs[i], 12).filter((p) => !seen.has(p.url)) : [])), want - photos.length + 3);
        const more = await loadAll(picked, want - photos.length);
        if (!more.length) { const b = lists.find((x) => x.status === "rejected"); cerr = (b && b.reason && b.reason.message) || "위키미디어에서 쓸 만한 사진을 못 찾았어요"; }
        photos = photos.concat(more);
      } catch (e) { cerr = e.message; }
    }
    const kinds = new Set(photos.map((p) => p.src));
    return { photos, err, cerr, aerr, kinds: [...kinds], src: kinds.size > 1 ? "both" : [...kinds][0] || "" };
  }
  // 순위 영상의 첫 화면 사진 한 장 (최근에 쓴 것은 뒤로). 못 받으면 null (도시 사진을 써요)
  async function getCover(files, fetchCommons = commonsSearch, load = loadImg) {
    if (!files.length) return null;
    try { for (const p of interleave([await fetchCommons(files)], 4)) { try { return { ...p, img: await load(p.url) }; } catch {} } } catch {}
    return null;
  }
  // 주제 세 가지 각각의 사진. 이름이 정확히 맞는 사진이 많은 위키미디어를 먼저, 없으면 Pexels. 못 구한 자리는 null (여행지 사진을 써요)
  function getItemPhotos(queries, hook, fetchCommons = commonsSearch) {
    const old = usedPhotos(), fresh = (l) => shuffle(l).sort((a, b) => old.has(a.url) - old.has(b.url)).slice(0, 3);
    return Promise.all((queries || []).map(async (q) => {
      for (const find of [async () => nearest(await fetchCommons(q), q, 6), // 검색어에 가장 가까운 6장 중에서
        async () => (hook ? (await hook(q)).slice(0, 6).map((p) => ({ ...p, src: "pexels" })) : [])]) {
        try { for (const p of fresh(await find())) { try { return { ...p, img: await loadImg(p.url) }; } catch {} } } catch {}
      }
      return null;
    }));
  }
  // 사진 출처: 영상 맨 아래 한 줄(short)과 유튜브 설명란(long)
  function credits(photos, ja) {
    const isAi = (p) => p.src === "ai" || p.src === "own"; // 내 사진은 ChatGPT 등으로 만든 AI 그림으로 봐요
    const px = [...new Set(photos.filter((p) => p.src !== "commons" && !isAi(p)).map((p) => p.by).filter(Boolean))];
    const wm = photos.filter((p) => p.src === "commons"), ai = photos.some(isAi);
    const short = [ai ? "AI image" : "", px.length ? `Pexels: ${px.join(", ")}` : "", wm.length ? `Wikimedia Commons: ${[...new Set(wm.map((p) => p.by))].join(", ")}` : ""].filter(Boolean).join(" · ");
    const long = [
      ...(ai ? [ja ? "背景画像: AIで生成した画像です" : "배경 이미지: AI로 만든 이미지예요"] : []),
      ...(px.length ? [`${ja ? "写真" : "사진"}: ${px.join(", ")} / Pexels`] : []),
      ...(wm.length ? [ja ? "写真出典 (Wikimedia Commons):" : "사진 출처 (Wikimedia Commons):", ...[...new Map(wm.map((p) => [p.by + "|" + p.lic + "|" + p.link, p])).values()].map((p) => `- ${p.by} · ${p.lic}${p.link ? " · " + p.link : ""}`)] : []),
    ].join("\n");
    return { short: short ? (ai && !px.length && !wm.length ? short : "Photos · " + (short.length > 70 ? short.slice(0, 69) + "…" : short)) : "", long, ai };
  }

  // ---------- 나레이션 목소리 ----------
  // 영상 창 위쪽에 "목소리" 칸을 붙여요. 고른 값은 이 브라우저에 저장돼요(localStorage "tts_voice").
  //   ""          기본: ElevenLabs 키가 있으면 Min-woo(서버 설정에서 바꿀 수 있어요), 없으면 선희
  //   "edge:이름" Microsoft 무료 음성 (ElevenLabs 키가 있어도 이 목소리로)
  //   "xi:ID"     ElevenLabs 목소리 (키가 없거나 실패하면 선희로 대신 만들고 알려 줘요)
  const VOICES = [
    ["", "기본 (한국어 Min-woo, 일본어 ナナミ)"],
    ["edge:ko-KR-SunHiNeural", "선희 · 여성 (무료)"],
    ["edge:ko-KR-InJoonNeural", "인준 · 남성 (무료)"],
    // 여러 나라 말을 하는 새 목소리들 (한국어·일본어 모두 읽어요)
    ["edge:ko-KR-HyunsuMultilingualNeural", "현수 · 남성 (무료)"],
    ["edge:en-US-AvaMultilingualNeural", "Ava · 여성 (무료)"],
    ["edge:en-US-EmmaMultilingualNeural", "Emma · 여성 (무료)"],
    ["edge:en-US-AndrewMultilingualNeural", "Andrew · 남성 (무료)"],
    ["edge:en-US-BrianMultilingualNeural", "Brian · 남성 (무료)"],
    // 한국어 원어민 목소리 (ElevenLabs Voice Library. API 로 쓰려면 유료 요금제여야 해요)
    ["xi:ZYyPb36rFIFpnxQWM6MO", "Min-woo · 한국어 남성 아나운서 (ElevenLabs)"],
    ["xi:uyVNoMrnUku1dZyVEXwD", "Anna Kim · 한국어 여성 (ElevenLabs)"],
    ["xi:hWXqitL3DEOLD49pgNWR", "Ruach · 한국어 여성 (ElevenLabs)"],
    ["xi:z6Kj0hecH20CdetSElRT", "Jennie · 한국어 여성 (ElevenLabs)"],
    ["xi:Lb7qkOn5hF8p7qfCDH8q", "Annie · 한국어 여성 (ElevenLabs)"],
    ["xi:m3gJBS8OofDJfycyA2Ip", "Taehyung · 한국어 남성 (ElevenLabs)"],
    ["xi:PDoCXqBQFGsvfO0hNkEs", "Chris · 한국어 남성 (ElevenLabs)"],
    ["xi:s07IwTCOrCDCaETjUVjx", "Hyunbin · 한국어 남성 (ElevenLabs)"],
    ["xi:jB1Cifc2UQbq1gR3wnb0", "Bin · 한국어 남성 (ElevenLabs)"],
    ["xi:cgSgspJ2msm6clMCkdW9", "Jessica · 여성 (ElevenLabs)"],
    ["xi:EXAVITQu4vr4xnzDN7ka", "Sarah · 여성 (ElevenLabs)"],
    ["xi:nPczCjzI2devNBz1zQrb", "Brian · 남성 (ElevenLabs)"],
    ["xi:JBFqnCBsd6RMkjVDRZzb", "George · 남성 (ElevenLabs)"],
    ["edge:ja-JP-NanamiNeural", "ナナミ · 일본어 여성 (무료)"],
    ["edge:ja-JP-KeitaNeural", "ケイタ · 일본어 남성 (무료)"],
    ["xi:", "ElevenLabs 목소리 직접 입력"],
  ];
  // 직접 입력 칸에 넣은 글 -> 목소리 값. ID, ID가 들어 있는 주소, 목록에 있는 이름("Ruach", "Ruach · 한국어 여성 …")을 알아들어요. 모르면 ""
  function readVoice(text) {
    const t = String(text || "").trim(); if (!t) return "";
    if (/^[A-Za-z0-9]{10,40}$/.test(t)) return "xi:" + t;
    const low = t.toLowerCase(), named = VOICES.filter(([k]) => k.startsWith("xi:") && k !== "xi:");
    const hit = named.find(([, n]) => n.toLowerCase() === low) || named.find(([, n]) => n.split(" · ")[0].toLowerCase() === low.split(/\s*[·(,]|\s+-\s/)[0].trim());
    if (hit) return hit[0];
    const id = /(?:^|[^A-Za-z0-9])([A-Za-z0-9]{20})(?![A-Za-z0-9])/.exec(t); // ElevenLabs 목소리 ID 는 20자
    return id ? "xi:" + id[1] : "";
  }
  const SAMPLE = "안녕하세요! 오늘의 일본 항공권 특가를 알려 드릴게요.";
  const SAMPLE_JA = "こんにちは！ 今日の 韓国行き 航空券セールを お知らせします。";
  // 일본어 영상(일본 출발 -> 한국행)의 목소리: 한국어 무료 목소리는 일본어 목소리로 바꿔요.
  // 기본·Min-woo·선희 -> 나나미(여성), 인준·현수 -> 케이타(남성). 다른 ElevenLabs 목소리는 그대로 (eleven_multilingual_v2 가 일본어를 읽어요).
  function jaVoice(v) {
    if (!v || v === "xi:ZYyPb36rFIFpnxQWM6MO" || v === "edge:ko-KR-SunHiNeural") return "edge:ja-JP-NanamiNeural";
    if (v === "edge:ko-KR-InJoonNeural" || v === "edge:ko-KR-HyunsuMultilingualNeural") return "edge:ja-JP-KeitaNeural";
    return v;
  }
  const voiceName = (v) => {
    const hit = VOICES.find(([k]) => k && k === v); if (hit) return hit[1].split(" · ")[0];
    if (v === "windows") return "윈도우 음성";
    if (v.startsWith("xi:")) return "ElevenLabs 목소리(" + v.slice(3, 9) + "…)";
    return v.startsWith("edge:") ? v.slice(5) : v;
  };
  const vStore = { get: () => { try { return localStorage.getItem("tts_voice") || ""; } catch { return ""; } }, set: (v) => { try { localStorage.setItem("tts_voice", v); } catch {} } };
  let last = null, busy = false; // 마지막으로 만든 영상(다시 만들기·미리 듣기용), 만드는 중인지
  const vEl = (id) => document.getElementById(id);
  const BAD_VOICE = "⚠ 모르는 목소리예요. 목록에 있는 이름이나 20자 정도의 목소리 ID를 넣어 주세요. 지금은 기본 목소리로 만들어요";
  const say = (t) => { const el = vEl("v-voice-msg"); el.textContent = t; el.style.color = t.startsWith("⚠") ? "#d33" : ""; };
  (function voiceUi() {
    const box = document.createElement("div"); box.id = "v-voice-row";
    box.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;font-size:13px;margin:8px 0 0";
    box.innerHTML = '<label>목소리 <select id="v-voice"></select></label>' +
      '<input id="v-voice-id" placeholder="목소리 이름 또는 ID" autocomplete="off" hidden style="width:13em">' +
      '<button type="button" id="v-try">미리 듣기</button><button type="button" id="v-redo" hidden>이 목소리로 다시 만들기</button>' +
      '<span id="v-voice-msg"></span>';
    const at = vEl("yt") || vEl("vs"); at.parentNode.insertBefore(box, at);
    const sel = vEl("v-voice"), idIn = vEl("v-voice-id");
    VOICES.forEach(([k, t]) => { const o = document.createElement("option"); o.value = k; o.textContent = t; sel.appendChild(o); });
    const old = vStore.get(), saved = old.startsWith("xi:") ? readVoice(old.slice(3)) || old : old; // 예전에 이름으로 저장된 값도 ID로 바꿔 읽어요
    if (VOICES.some(([k]) => k === saved)) sel.value = saved;
    else if (saved.startsWith("xi:")) { sel.value = "xi:"; idIn.value = saved.slice(3); }
    idIn.hidden = sel.value !== "xi:";
    const save = () => {
      let note = "";
      if (sel.value === "xi:" && idIn.value.trim()) {
        const v = readVoice(idIn.value);
        if (!v) note = BAD_VOICE;
        else if (VOICES.some(([k]) => k === v)) { sel.value = v; idIn.value = ""; } // 목록에 있는 목소리면 목록에서 골라 줘요
        else idIn.value = v.slice(3);
      }
      idIn.hidden = sel.value !== "xi:"; vStore.set(sel.value === "xi:" ? "xi:" + idIn.value.trim() : sel.value); say(note);
    };
    sel.addEventListener("change", save); idIn.addEventListener("change", save);
    // 입력 칸에 글을 쓰다가 바로 누르면 칸이 정리되면서 버튼이 움직여 클릭이 빗나가요. 누르는 동안은 칸을 그대로 두고, 눌린 뒤에 정리해요
    for (const id of ["v-try", "v-redo"]) vEl(id).addEventListener("mousedown", (e) => e.preventDefault());
    vEl("v-try").addEventListener("click", () => { save(); tryVoice(); });
    vEl("v-redo").addEventListener("click", () => { save(); if (last && !busy) last.again(); });
  })();
  // 지금 고른 목소리. 직접 입력한 ID가 이상하면 기본으로 (서버도 한 번 더 걸러요)
  function chosenVoice() {
    const sel = vEl("v-voice").value;
    if (sel !== "xi:") return sel;
    return readVoice(vEl("v-voice-id").value);
  }
  async function tryVoice() {
    const b = vEl("v-try"), m = { set textContent(t) { say(t); } };
    if (!last || !last.tts) { m.textContent = "영상을 한 번 만들면 들어 볼 수 있어요"; return; }
    if (vEl("v-voice").value === "xi:" && !chosenVoice()) { m.textContent = BAD_VOICE; return; }
    const want = last.ja ? jaVoice(chosenVoice()) : chosenVoice(); b.disabled = true; m.textContent = "목소리 받는 중...";
    try {
      let v = await last.tts(last.ja ? SAMPLE_JA : SAMPLE, want); if (v instanceof ArrayBuffer) v = { audio: v };
      if (!v || !v.audio) throw new Error("음성 데이터가 없어요");
      const u = URL.createObjectURL(new Blob([v.audio])), a = new Audio(u);
      a.onended = () => URL.revokeObjectURL(u); await a.play();
      // 기본인데 선희가 나왔고 다른 이유가 없으면 키가 비어 있는 거예요
      if (!want && !v.note && /^edge:/.test(v.voice)) v.note = `ElevenLabs 키가 없어서 ${voiceName(v.voice)}(으)로 들려 드려요`;
      m.textContent = (!want && v.note ? "⚠ " : "") + (v.voice && want && v.voice !== want ? `⚠ ${voiceName(want)} 대신 ${voiceName(v.voice)}(으)로 들려 드려요` : "▶ " + (v.voice ? voiceName(v.voice) : voiceName(want) || "기본 목소리")) + (v.note ? " · " + v.note : "") + (busy ? " · 지금 만드는 영상에는 적용되지 않아요. 끝나면 '이 목소리로 다시 만들기'를 눌러 주세요" : "");
    } catch (e) { m.textContent = "⚠ 미리 듣기 실패: " + e.message; }
    finally { b.disabled = false; }
  }

  // ---------- 주제 고르기 ----------
  // 영상 창의 "주제" 칸: 자동이면 같은 도시로 만들 때마다 다음 주제로 넘어가요. "다른 주제로 다시 만들기"는 같은 특가를 다음 모습으로.
  (function topicUi() {
    const box = document.createElement("div"); box.id = "v-topic-row";
    box.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;font-size:13px;margin:8px 0 0";
    box.innerHTML = '<label>주제 <select id="v-topic"></select><select id="v-fmt" hidden></select></label><button type="button" id="v-next" hidden>다른 주제로 다시 만들기</button>';
    const at = vEl("yt") || vEl("vs"); at.parentNode.insertBefore(box, at);
    [["", "자동 (가격 비교, 매번 다르게)"], ...Object.entries(ANGLES).map(([k, t]) => [k, "가격: " + t]), ...Object.entries(TOPICS).map(([k, t]) => [k, "여행지: " + t.name])].forEach(([k, t]) => {
      const o = document.createElement("option"); o.value = k; o.textContent = t; vEl("v-topic").appendChild(o);
    });
    [["", "자동 (만들 때마다 무작위로)"], ...Object.entries(TOP_FMT).map(([k, f]) => [k, "순위: " + f.name])].forEach(([k, t]) => { // 순위(TOP 5) 영상일 때만 보여요
      const o = document.createElement("option"); o.value = k; o.textContent = t; vEl("v-fmt").appendChild(o);
    });
    vEl("v-next").addEventListener("click", () => {
      if (!last || busy) return;
      if (last.row.top) { last.row.mix = null; last.row.turn = (last.row.turn || 0) + 1; return last.again(); } // turn 은 여행지 사진을 바꿔요
      vEl("v-topic").value = ""; last.row.turn = keepTurn(last.row, last.row.turn + 1); last.again();
    });
  })();
  // ---------- 진행자 고르기 ----------
  // 영상 창의 "진행자" 칸. 고른 값은 이 브라우저에 저장돼요(localStorage "shorts_person"). auto: 목소리가 여성이면 여성, 남성이면 남성
  const WHO = [["auto", "자동 (목소리에 맞춰)"], ["male", "남성"], ["female", "여성"], ["off", "없음"]], WHO_KEY = "shorts_person";
  (function whoUi() {
    const box = document.createElement("div"); box.id = "v-who-row";
    box.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;font-size:13px;margin:8px 0 0";
    box.innerHTML = '<label>진행자 <select id="v-who"></select></label><span>다음에 만드는 영상부터 적용돼요</span>';
    const at = vEl("yt") || vEl("vs"); at.parentNode.insertBefore(box, at); const sel = vEl("v-who");
    WHO.forEach(([k, t]) => { const o = document.createElement("option"); o.value = k; o.textContent = t; sel.appendChild(o); });
    let old = ""; try { old = localStorage.getItem(WHO_KEY) || ""; } catch {}
    sel.value = WHO.some(([k]) => k === old) ? old : "auto";
    sel.addEventListener("change", () => { try { localStorage.setItem(WHO_KEY, sel.value); } catch {} });
  })();
  function whoFor(voice, ja, pick = vEl("v-who").value) { // -> "m" | "f" | "" (진행자 없음)
    if (pick === "off") return "";
    if (pick === "male" || pick === "female") return pick[0];
    const hit = VOICES.find(([k]) => k && k === voice);
    if (hit) return hit[1].includes("여성") ? "f" : "m";
    if (voice === "windows") return "f"; // 윈도우 기본 음성(Heami, Haruka)은 여성
    return ja && !voice ? "f" : "m";
  }
  // 이 항공권이 그 도시의 몇 번째 영상인지 -> 주제·색·문장이 이 숫자로 정해져요.
  // 올린 기록(자동·PC·폰 모두), 서버가 알려 준 수(row.made), 이 브라우저에서 만든 수 중 가장 큰 값을 써요. 도시마다 시작 주제도 달라요.
  const CITY = { HND: "NRT", GMP: "ICN" }, cityOf = (a) => CITY[a] || a, TURN_KEY = "shorts_turn";
  const turns = () => { try { return JSON.parse(localStorage.getItem(TURN_KEY) || "{}") || {}; } catch { return {}; } };
  function keepTurn(row, n) { try { localStorage.setItem(TURN_KEY, JSON.stringify({ ...turns(), [cityOf(row.arr)]: n })); } catch {} return n; }
  function nextTurn(row) {
    const city = cityOf(row.arr), at = Object.keys(STORY).indexOf(city);
    const made = Math.max(row.made || 0, window.UPLOADS.all().filter((e) => cityOf(e.arr) === city).length) + Math.max(0, at);
    const mine = turns()[city];
    return keepTurn(row, Math.max(made, Number.isFinite(mine) ? mine + 1 : 0));
  }

  let vUrl = null, cvUrl = null;
  (function coverLink() { // 영상 받기 링크 옆에 "표지 사진 받기" (YouTube 스튜디오에서 썸네일로 넣을 때 쓰세요)
    const dl = vEl("vdl"); if (!dl || vEl("vcover")) return;
    const a = document.createElement("a"); a.id = "vcover"; a.hidden = true; a.textContent = "표지 사진 받기"; a.style.marginLeft = "10px";
    dl.after(a);
  })();
  async function make(row, hooks) {
    const g = (id) => document.getElementById(id), dlg = g("vd"), cv = g("vc"), st = g("vs"), vid = g("vv"), dl = g("vdl");
    if (vUrl) { URL.revokeObjectURL(vUrl); vUrl = null; }
    vid.hidden = true; dl.hidden = true; if (vEl("vcover")) vEl("vcover").hidden = true; cv.hidden = false; vid.removeAttribute("src"); if (!dlg.open) dlg.showModal();
    const ja = toKorea(row); // 일본 출발(한국행) = 일본어 영상
    if (row.turn === undefined) row.turn = nextTurn(row); // 다시 만들기는 같은 row 라서 같은 모습 그대로
    row.topic = vEl("v-topic").value || "";
    // 순위 영상은 주제 대신 구성. 목소리만 바꿔 다시 만들면 그대로, 새로 만들거나 "다른 구성으로"면 다시 뽑아요
    if (row.top) { const f = vEl("v-fmt").value || ""; if (!row.mix || f) row.mix = newMix(f); vEl("v-fmt").value = ""; }
    vEl("v-topic").hidden = !!row.top; vEl("v-fmt").hidden = !row.top; vEl("v-next").textContent = row.top ? "다른 구성으로 다시 만들기" : "다른 주제로 다시 만들기";
    last = { tts: hooks.tts, again: hooks.again || (() => make(row, hooks)), ja, row }; busy = true;
    vEl("v-next").hidden = true; vEl("v-redo").hidden = true; say(vEl("v-voice").value === "xi:" && !chosenVoice() ? BAD_VOICE : ""); st.style.whiteSpace = "pre-line";
    const want = ja ? jaVoice(chosenVoice()) : chosenVoice();
    if (typeof MediaRecorder === "undefined" || !cv.captureStream) { st.textContent = "이 브라우저는 영상 녹화를 지원하지 않아요. Chrome/Edge를 사용하세요."; busy = false; return; }
    let actx;
    try {
      // 직접 넣어 둔 배경 사진. 그 도시 사진이 하나도 없으면 먼저 알려요 (새벽 자동 영상은 hooks.noPhoto 설정대로)
      let own = null;
      if (hooks.cityPhotos) {
        st.textContent = "배경 사진 확인 중...";
        own = await hooks.cityPhotos(row.arr).catch((e) => ({ error: e.message }));
        if (own && !own.error && !(own.photos || []).length) {
          const where = `${own.city || row.an || row.arr}(${row.arr})`; // 도시 이름은 한국어로 (일본어 영상도)
          const go = hooks.noPhoto === "pexels" ? true : hooks.noPhoto === "skip" ? false
            : confirm(`${where} 배경 사진이 아직 없어요.\n이 도시 사진을 먼저 저장해 두면 다음 영상부터 그 사진을 써요.\n\n지금은 예전처럼 Pexels 사진으로 만들까요?`);
          if (!go) { st.textContent = `${where} 배경 사진이 없어서 영상을 만들지 않았어요. 이 도시 사진을 먼저 넣어 주세요.`; return; }
        }
      }
      if (hooks.before) { st.textContent = "유튜브 로그인 확인 중..."; await hooks.before; }
      st.textContent = "가격 이력 조회 · 여행지 사진 받는 중...";
      const coverP = getCover(coverFiles(row)); // 위키미디어는 한 번에 하나씩 찾으니 첫 화면 사진을 맨 먼저
      const photoP = getPhotos(row, hooks.photos, 5, commonsSearch, hooks.aiPhotos, own && own.photos).catch((e) => ({ photos: [], err: e.message, cerr: "", src: "" }));
      let delta = null; try { delta = deltaFrom(hooks.history ? await hooks.history(row) : [], row); } catch {}
      if (ja) { st.textContent = "엔화 환율 받는 중..."; row.jpy = await (hooks.fx || jpyRate)().catch(() => null); } // 못 받으면 원화(ウォン)로 보여 줘요
      const I = info(row, delta), texts = script(row, I);
      const itemP = getItemPhotos(I.queries, hooks.photos);
      st.textContent = "나레이션 만드는 중..." + (want ? ` (${voiceName(want)})` : "");
      const AC = window.AudioContext || window.webkitAudioContext; actx = new AC(); await actx.resume();
      const clips = [], aligns = [], notes = new Set(), used = new Set(); let ttsErr = "", engine = "";
      for (const [i, t] of texts.entries()) {
        try {
          let v = await hooks.tts(t, want); if (v instanceof ArrayBuffer) v = { audio: v };
          if (!v || !v.audio) throw new Error("음성 데이터가 없어요");
          let buf; try { buf = await actx.decodeAudioData(v.audio); } catch { throw new Error("받은 음성 파일을 읽지 못했어요"); }
          clips.push(buf); aligns.push(v.align);
          if (v.note) notes.add(v.note); if (v.engine) engine = v.engine; used.add(v.voice || "");
        } catch (e) { clips.push(null); aligns.push(null); ttsErr = ttsErr || `${i + 1}번 장면: ${e.message}`; }
      }
      const narr = clips.some(Boolean), mins = I.scenes.map((k) => MIN[k]);
      const durs = texts.map((_, i) => Math.max(mins[i], clips[i] ? LEAD + clips[i].duration + TAIL + (I.scenes[i] === "topquiz" ? QUIZ_WAIT : 0) : mins[i]));
      const TOT = COVER + durs.reduce((a, b) => a + b, 0);
      const caps = texts.map((t, i) => chunksOf(wordsOf(t, aligns[i], clips[i] ? clips[i].duration : durs[i] - LEAD - TAIL)));
      st.textContent = "여행지 사진 받는 중...";
      const ph = await photoP, items = await itemP, cov = await coverP; if (cov) ph.photos.unshift(cov); // 표지와 첫 장면이 맨 앞 사진을 써요
      const all = [...ph.photos, ...items.filter(Boolean)];
      const cr = credits(all, ja); keepUsed(all);
      I.who = whoFor([...used].find(Boolean) || want, ja);
      const media = { env: I.who ? clips.map(envOf) : null, photos: ph.photos, items, caps, credit: cr.short };
      I.starts = spokenStarts(caps[I.scenes.indexOf(I.listScene)], I.spoken);
      row.tagline = I.tagline; row.lead = !!I.lead;
      row.credits = cr.long; row.descExtra = descLines(row, I); // 유튜브 설명란에 같이 적어요
      row.ai = !!cr.ai; // AI 그림을 썼으면 유튜브에 "합성 콘텐츠"로 알려요 (status.containsSyntheticMedia)

      cv.width = W; cv.height = H; const c = cv.getContext("2d"); draw(c, row, I, 0, durs, media);
      // hooks.steps: 느린 컴퓨터(GitHub 서버)에서도 끊기지 않게, 실시간 녹화 대신 한 장면씩 그려서 넘겨요 (auto_shorts.py 가 ffmpeg 로 묶음)
      const ac = hooks.steps ? new OfflineAudioContext(2, Math.ceil((TOT + 0.3) * 48000), 48000) : actx;
      const dest = hooks.steps ? ac.destination : ac.createMediaStreamDestination(), base = hooks.steps ? 0 : ac.currentTime + 0.2; let acc = COVER; const speech = [];
      clips.forEach((b, i) => {
        if (b) { const s = ac.createBufferSource(); s.buffer = b; s.connect(dest); s.start(base + acc + LEAD); speech.push([acc + LEAD, acc + LEAD + b.duration]); }
        acc += durs[i];
      });
      bgm(ac, dest, base, [COVER, ...durs], speech, I.tag ? [COVER + 1.65] : I.scenes.includes("topone") ? [COVER + durs.slice(0, I.scenes.indexOf("topone")).reduce((a, b) => a + b, 0) + 0.1] : [], I.look.bgm);
      let mt, blob;
      if (hooks.steps) {
        mt = "video/mp4"; blob = await stepFrames(cv, hooks.steps, await ac.startRendering(), TOT, (t) => draw(c, row, I, t, durs, media), st);
      } else {
      const stream = new MediaStream([...cv.captureStream(FPS).getVideoTracks(), ...dest.stream.getAudioTracks()]);
      mt = ["video/mp4;codecs=avc1.42E01E,mp4a.40.2", "video/mp4", "video/webm;codecs=vp9,opus", "video/webm"].find((m) => MediaRecorder.isTypeSupported(m));
      const rec = new MediaRecorder(stream, { mimeType: mt, videoBitsPerSecond: 8e6, audioBitsPerSecond: 128000 });
      const chunks = []; rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      await new Promise((done) => {
        rec.onstop = done; rec.start(); const t0 = performance.now() + 200;
        (function loop() {
          const t = (performance.now() - t0) / 1000; draw(c, row, I, Math.max(0, Math.min(t, TOT - 0.001)), durs, media);
          st.textContent = `영상 녹화 중... ${Math.max(0, Math.min(TOT, t)).toFixed(0)}/${TOT.toFixed(0)}초 (창을 닫거나 탭을 전환하지 마세요)`;
          if (t < TOT + 0.3) requestAnimationFrame(loop); else rec.stop();
        })();
      });
      blob = new Blob(chunks, { type: mt.split(";")[0] });
      }
      const ext = mt.startsWith("video/mp4") ? "mp4" : "webm";
      vUrl = URL.createObjectURL(blob);
      vid.src = vUrl; vid.hidden = false; cv.hidden = true; dl.href = vUrl; dl.hidden = false;
      dl.download = row.top ? `shorts_TOP${row.top.length}_${row.top_theme.key.replace("|", "_")}.${ext}` : `shorts_${row.dep}-${row.arr}_${row.dep_date.replaceAll("-", "")}.${ext}`;
      // 나레이션 문제는 맨 앞에 ⚠ 로 따로 적어요 (조용히 넘어가지 않게)
      const warn = [], extra = [], missing = clips.filter((c) => !c).length, got = [...used].filter(Boolean);
      if (!narr) warn.push("⚠ 나레이션을 하나도 못 만들어서 목소리 없이 만들었어요. " + (ttsErr || "음성 서버 응답이 없었어요"));
      else if (missing) warn.push(`⚠ ${texts.length}개 장면 중 ${missing}개는 목소리가 빠졌어요. ${ttsErr}`);
      if (narr && want && got.some((v) => v !== want)) warn.push(`⚠ 고른 목소리(${voiceName(want)}) 대신 ${[...new Set(got.filter((v) => v !== want))].map(voiceName).join(", ")}(으)로 만들었어요` + (notes.size ? `. ${[...notes].join(" / ")}` : ""));
      else if (narr && want && used.has("")) warn.push(`⚠ 음성 서버가 예전 버전이라 고른 목소리(${voiceName(want)})를 못 썼을 수 있어요. 폰 대시보드라면 Supabase의 tts 함수를 다시 배포해 주세요`);
      else notes.forEach((n) => extra.push(n));
      if (narr) extra.unshift("목소리: " + (got.length ? [...new Set(got)].map(voiceName).join(", ") : engine === "elevenlabs" ? "ElevenLabs" : "기본 음성"));
      // 사진: 그림 배경으로 대신했으면 맨 앞 ⚠ 로, 위키미디어로 대신했으면 이유와 함께 알려요
      const aiNote = ph.aerr && hooks.aiPhotos && !/키가 없어요|꺼져 있어요/.test(ph.aerr) ? ` (AI 그림 대신: ${ph.aerr})` : "";
      if (!ph.photos.length) warn.push("⚠ 여행지 사진을 못 받아서 그림 배경으로 만들었어요. " + [ph.aerr && "AI: " + ph.aerr, ph.err && "Pexels: " + ph.err, ph.cerr && "위키미디어: " + ph.cerr].filter(Boolean).join(" / "));
      else if (ph.src === "commons") extra.push("사진: 위키미디어 공용" + (ph.err ? ` (Pexels 대신: ${ph.err})` : "") + aiNote);
      else if (ph.src === "both") extra.push("사진: " + (ph.kinds || []).map((k) => ({ own: "내 사진", ai: "AI 그림(OpenAI)", pexels: "Pexels", commons: "위키미디어 공용" })[k] || k).join(" + ") + (ph.kinds && ph.kinds.includes("ai") ? "" : aiNote));
      else if (ph.src === "own") extra.push("사진: 내 사진");
      else if (ph.src === "ai") extra.push("사진: AI 그림(OpenAI)");
      else extra.push("사진: Pexels" + aiNote);
      if (I.top) extra.push(I.topTitle);
      else if (!I.cmp.length) extra.push("같은 노선의 다른 날짜 가격이 3개보다 적어서 가격 비교를 못 넣었어요");
      else if (!I.cmp[0].good) extra.push("이 표는 다른 날짜보다 저렴한 편이 아니라서 순위를 그대로 보여 줘요");
      const coverBlob = await coverJpeg(row, I, media);
      const ca = vEl("vcover"); if (ca) { if (cvUrl) URL.revokeObjectURL(cvUrl); cvUrl = coverBlob ? URL.createObjectURL(coverBlob) : null; ca.hidden = !cvUrl; if (cvUrl) { ca.href = cvUrl; ca.download = dl.download.replace(/\.(mp4|webm)$/, "_cover.jpg"); } }
      st.textContent = (warn.length ? warn.join("\n") + "\n" : "") + `완성! (${ext.toUpperCase()}, ${TOT.toFixed(0)}초) · 주제: ${I.top ? `최저가 순위 (${TOP_FMT[I.fmt].name})` : ANGLES[I.topic] || TOPICS[I.topic].name} · ` + extra.join(" · ");
      if (hooks.done) hooks.done(blob, { silent: !narr, missing, cover: coverBlob });
    } catch (e) { st.textContent = "영상 생성 실패: " + e.message; }
    finally { try { actx && actx.close(); } catch {} busy = false; vEl("v-redo").hidden = false; vEl("v-next").hidden = false; }
  }
  // ---------- 한 장면씩 그려서 넘기기 (hooks.steps: {audio(wav), frame(jpeg), finish() -> 영상 Blob}) ----------
  async function stepFrames(cv, steps, sound, total, drawAt, st) {
    await steps.audio(wavOf(sound));
    const n = Math.ceil(total * FPS); let sent = Promise.resolve();
    for (let i = 0; i < n; i++) {
      drawAt(Math.min(i / FPS, total - 0.001));
      const jpg = await new Promise((ok) => cv.toBlob(ok, "image/jpeg", 0.95));
      if (!jpg) throw new Error("장면을 그림으로 바꾸지 못했어요");
      await sent; sent = steps.frame(jpg); sent.catch(() => {}); // 보내는 동안 다음 장면을 그려요
      if (i % FPS === 0) st.textContent = `영상 만드는 중... ${i / FPS}/${total.toFixed(0)}초`;
    }
    await sent;
    return steps.finish();
  }
  // AudioBuffer -> 16비트 WAV. 소리가 한도를 넘으면 찌그러지지 않게 전체를 줄여요
  function wavOf(b) {
    const ch = [b.getChannelData(0), b.getChannelData(1)], n = b.length, v = new DataView(new ArrayBuffer(44 + n * 4));
    let peak = 1; for (const d of ch) for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(d[i]));
    const str = (o, t) => [...t].forEach((x, i) => v.setUint8(o + i, x.charCodeAt(0)));
    str(0, "RIFF"); v.setUint32(4, 36 + n * 4, true); str(8, "WAVEfmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 2, true);
    v.setUint32(24, b.sampleRate, true); v.setUint32(28, b.sampleRate * 4, true); v.setUint16(32, 4, true); v.setUint16(34, 16, true); str(36, "data"); v.setUint32(40, n * 4, true);
    for (let i = 0; i < n; i++) for (let c = 0; c < 2; c++) v.setInt16(44 + i * 4 + c * 2, (ch[c][i] / peak) * 32767, true);
    return new Blob([v], { type: "audio/wav" });
  }
  // ---------- 배경음 (파일 없이 Web Audio 로 그때그때 만들어요) ----------
  // 네 가지 분위기(MOODS)를 영상마다 돌려 써요. 기본은 112 BPM, C-G-Am-F 진행: 부드러운 패드 + 8분음표 아르페지오 + 베이스 + 약한 킥·하이햇.
  // 나레이션이 나오는 동안은 소리를 줄이고(더킹), 장면이 바뀔 때 '쉭', 스티커가 뜰 때 '딩' 효과음을 넣어요.
  // durs: 장면 길이(초), speech: 나레이션 [시작, 끝](초), dings: 딩 소리 낼 시각(초). 시각은 모두 t0 기준.
  const MOODS = [ // [BPM, 화음(MIDI) 4마디, 아르페지오 순서 8개]
    [112, [[48, 52, 55], [43, 47, 50], [45, 48, 52], [41, 45, 48]], [0, 1, 2, 4, 3, 2, 1, 5]], // C-G-Am-F
    [124, [[45, 48, 52], [41, 45, 48], [48, 52, 55], [43, 47, 50]], [0, 2, 1, 2, 3, 2, 4, 2]], // Am-F-C-G, 빠르게
    [96, [[41, 45, 48], [43, 47, 50], [40, 43, 47], [45, 48, 52]], [0, 1, 2, 1, 3, 1, 2, 1]], // F-G-Em-Am, 느긋하게
    [118, [[50, 54, 57], [45, 49, 52], [47, 50, 54], [43, 47, 50]], [3, 2, 1, 0, 4, 3, 2, 1]], // D-A-Bm-G, 내려오는 가락
  ];
  function bgm(a, dest, t0, durs, speech = [], dings = [], mood = 0) {
    const [BPM, CH, ARP] = MOODS[mood], total = durs.reduce((x, y) => x + y, 0), BEAT = 60 / BPM, BAR = BEAT * 4;
    const LOUD = 0.28, DUCK = 0.13, end = t0 + total; // 나레이션 없을 때 / 있을 때 음량
    const hz = (m) => 440 * Math.pow(2, (m - 69) / 12);

    // 전체 음량: 처음 1초 동안 커지고, 나레이션 동안 줄였다가(앞 0.15초·뒤 0.35초에 걸쳐), 마지막 1.2초에 사라짐.
    // 겹치는 일정이 꼬이지 않게 0.05초마다 목표 음량을 계산해 이어 붙여요.
    const mix = a.createGain(); mix.connect(dest);
    const duck = (t) => speech.reduce((m, [s0, s1]) => Math.max(m, t < s0 ? 1 - (s0 - t) / 0.15 : t <= s1 ? 1 : 1 - (t - s1) / 0.35), 0);
    const level = (t) => (LOUD - (LOUD - DUCK) * clamp(duck(t))) * clamp(Math.min(t / 1, (total - t) / 1.2));
    mix.gain.setValueAtTime(0, t0);
    for (let t = 0.05; t < total; t += 0.05) mix.gain.linearRampToValueAtTime(level(t), t0 + t);
    mix.gain.linearRampToValueAtTime(0, end);

    const lp = (f) => { const x = a.createBiquadFilter(); x.type = "lowpass"; x.frequency.value = f; x.connect(mix); return x; };
    const padBus = lp(1800), plBus = lp(5000), bassBus = lp(700);
    function note(bus, type, f, at, len, gain, attack = 0.01) {
      if (at >= end) return;
      const o = a.createOscillator(), e = a.createGain(); o.type = type; o.frequency.value = f;
      e.gain.setValueAtTime(0, at); e.gain.linearRampToValueAtTime(gain, at + attack); e.gain.exponentialRampToValueAtTime(0.0001, at + len);
      o.connect(e); e.connect(bus); o.start(at); o.stop(Math.min(at + len + 0.05, end + 0.1));
    }
    let noise = null;
    const noiseBuf = () => noise || (noise = (() => { const b = a.createBuffer(1, a.sampleRate, a.sampleRate), d = b.getChannelData(0); let r = 12345; for (let i = 0; i < d.length; i++) { r = (r * 1103515245 + 12345) & 0x7fffffff; d[i] = r / 0x3fffffff - 1; } return b; })());
    function hiss(at, len, gain, type, f0, f1) { // 하이햇(짧게) / 쉭(길게, 필터가 움직임)
      if (at >= end) return;
      const n = a.createBufferSource(), fl = a.createBiquadFilter(), e = a.createGain(); n.buffer = noiseBuf();
      fl.type = type; fl.frequency.setValueAtTime(f0, at); if (f1) fl.frequency.exponentialRampToValueAtTime(f1, at + len);
      e.gain.setValueAtTime(0, at); e.gain.linearRampToValueAtTime(gain, at + Math.min(0.01, len / 3)); e.gain.exponentialRampToValueAtTime(0.0001, at + len);
      n.connect(fl); fl.connect(e); e.connect(mix); n.start(at); n.stop(Math.min(at + len + 0.02, end + 0.1));
    }
    function kick(at, gain) {
      if (at >= end) return;
      const o = a.createOscillator(), e = a.createGain(); o.frequency.setValueAtTime(130, at); o.frequency.exponentialRampToValueAtTime(42, at + 0.14);
      e.gain.setValueAtTime(gain, at); e.gain.exponentialRampToValueAtTime(0.0001, at + 0.25);
      o.connect(e); e.connect(mix); o.start(at); o.stop(at + 0.3);
    }

    const bars = Math.ceil(total / BAR);
    for (let b = 0; b < bars; b++) {
      const at = t0 + b * BAR, ch = CH[b % CH.length];
      ch.forEach((m) => { note(padBus, "triangle", hz(m + 12), at, BAR + 0.3, 0.12, 0.35); note(padBus, "sawtooth", hz(m + 12) * 1.004, at, BAR + 0.3, 0.025, 0.35); });
      note(bassBus, "triangle", hz(ch[0]), at, BEAT * 1.8, 0.12);
      note(bassBus, "triangle", hz(ch[0]), at + BEAT * 2, BEAT * 1.8, 0.1);
      const arp = ARP.map((k) => ch[k % 3] + (k > 2 ? 12 : 0) + 24); // 폰 스피커에서도 들리게 높은 음역
      arp.forEach((m, k) => note(plBus, "triangle", hz(m), at + (k * BEAT) / 2, 0.32, k % 2 ? 0.13 : 0.18));
      if (b > 0) { kick(at, 0.5); kick(at + BEAT * 2, 0.38); } // 첫 마디는 패드만으로 열고 둘째 마디부터 박자
      if (b > 0) for (let k = 0; k < 4; k++) hiss(at + (k + 0.5) * BEAT, 0.05, 0.12, "highpass", 6000);
    }
    let acc = 0; durs.slice(0, -1).forEach((d) => { acc += d; hiss(t0 + acc - 0.28, 0.42, 0.14, "bandpass", 600, 5000); }); // 장면 전환 쉭
    dings.forEach((s) => [88, 95].forEach((m, k) => note(mix, "sine", hz(m), t0 + s + k * 0.07, 0.9, 0.12))); // 딩 (E6 → B6)
  }

  document.getElementById("vclose").addEventListener("click", () => document.getElementById("vd").close());
  document.getElementById("vd").addEventListener("close", () => document.getElementById("vv").pause());
  // _draw/_info/_script/_caps 는 미리보기·점검용
  return { make, readTts, voice: chosenVoice, VOICES, peersOf, toKorea, toLaos, _draw: draw, _whoFor: whoFor, _mouthAt: mouthAt, _envOf: envOf, _info: info, _script: script, _desc: descLines, _caps: (t, a, d) => chunksOf(wordsOf(t, a, d)), _capLines: capLines, _caption: caption, _getPhotos: getPhotos, _commonsPick: commonsPick, _credits: credits, _cover: cover, _midScenes: midScenes, _jpyRate: jpyRate, _jaVoice: jaVoice, _readVoice: readVoice, _nearest: nearest, _story: STORY, _topics: TOPICS, _angles: ANGLES, _topFmt: TOP_FMT, _newMix: newMix, _nextTurn: nextTurn, _bgm: bgm, _itemPhotos: getItemPhotos, _cover1: getCover, _coverFiles: coverFiles, _commonsOnce: commonsOnce, _commonsSearch: commonsSearch, _wiki: WIKI, _spokenStarts: spokenStarts, COVER };
})();

// ===== 유튜브에 올린 쇼츠 기록 (같은 항공권으로 영상을 두 번 만들지 않게) =====
// 매일 자동 업로드(PC의 auto_shorts.py), PC 검색 화면, 폰 대시보드에서 올린 영상을 한데 모아
// 결과 표에 "유튜브에 올림" 표시를 붙이고, 동영상 만들기를 다시 누르면 한 번 더 물어봐요.
// 페이지가 UPLOADS.use({ how, load, save }) 로 저장할 곳을 알려 줘요.
//   how: "pc" | "phone"   이 화면에서 올린 영상에 붙는 이름 (자동 업로드는 "auto")
//   load() -> {uploads: [...], note}   모든 기록. note 는 연결 문제 안내 (없으면 "")
//   save(entry)                        한 줄 저장 (실패하면 throw)
// 한 줄: {video_id, dep, arr, dep_date, ret_date, nights, price, how, privacy, channel, uploaded_at}
// 같은 항공권인지는 출발·도착 공항과 가는 날·오는 날로 봐요 (shorts_log.py 와 같은 규칙).
// 이 브라우저 localStorage "yt_uploads" 에도 남겨 두고(예전 기록 포함), 공유 기록에 없으면 옮겨 줘요.
// 인스타그램 릴스로 올린 것은 같은 모양의 window.REELS 가 따로 맡아요 (아래 uploadLog 를 같이 써요).
// o: {legacy: localStorage 이름, name: "유튜브", mark: "✅", cls: 표시 class, url(e), entryOf(v, more) -> {video_id, privacy, channel, link}}
function uploadLog(o) {
  const LEGACY = o.legacy, KEEP = 300;
  const HOW = { auto: "자동", pc: "PC", phone: "폰" };
  let back = null, list = [], note = "";
  const subs = [];
  const ls = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
  const pad = (n) => String(n).padStart(2, "0");
  const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const addDays = (s, n) => { const t = new Date(s + "T00:00:00"); t.setDate(t.getDate() + Number(n)); return ymd(t); };
  const retOf = (r) => r.ret_date || r.ret || (r.dep_date && r.nights != null ? addDays(r.dep_date, r.nights) : "");
  const keyOf = (r) => [r.dep, r.arr, r.dep_date, retOf(r)].join("|");
  const emit = () => subs.forEach((f) => { try { f(list); } catch (e) { console.error(e); } });

  // 이 브라우저에 남은 기록 (예전 모양 {key, id, price, ret, at, priv, ch} 그대로 읽고 써요)
  function local() {
    let raw = []; try { raw = JSON.parse(ls.get(LEGACY) || "[]"); } catch {}
    return (Array.isArray(raw) ? raw : []).filter((u) => u && u.key && u.id).map((u) => {
      const [dep, arr, dep_date, ret_date] = String(u.key).split("|");
      return { video_id: u.id, dep, arr, dep_date, ret_date, nights: null, price: u.price, how: u.how || (back && back.how) || "pc",
        privacy: u.priv || "", channel: u.ch || "", uploaded_at: u.at || "", ...(u.link ? { link: u.link } : {}) };
    });
  }
  function keepLocal(e, want) {
    let raw = []; try { raw = JSON.parse(ls.get(LEGACY) || "[]"); } catch {}
    if (!Array.isArray(raw)) raw = [];
    const t = ymd(new Date());
    raw.push({ key: keyOf(e), id: e.video_id, price: e.price, ret: e.ret_date, at: e.uploaded_at, priv: e.privacy, want: want || e.privacy, ch: e.channel, how: e.how, ...(e.link ? { link: e.link } : {}) });
    ls.set(LEGACY, JSON.stringify(raw.filter((u) => u && (!u.ret || u.ret >= t)).slice(-KEEP)));
  }
  function merge(...groups) {
    const by = new Map();
    groups.flat().forEach((e) => { if (e && e.video_id && !by.has(e.video_id)) by.set(e.video_id, e); });
    return [...by.values()].sort((a, b) => String(a.uploaded_at).localeCompare(String(b.uploaded_at)));
  }

  async function refresh() {
    let far = [], ok = false;
    if (back && back.load) {
      try { const r = (await back.load()) || {}; far = r.uploads || []; note = r.note || ""; ok = !note; }
      catch (e) { note = "업로드 기록을 불러오지 못했어요: " + e.message; }
    }
    const mine = local();
    list = merge(far, mine, list);
    if (ok && back.save) { // 이 브라우저에만 있던 기록(예전 기록 포함)을 공유 기록으로 옮겨요
      const have = new Set(far.map((x) => x.video_id));
      mine.filter((e) => !have.has(e.video_id)).forEach((e) => back.save(e).catch(() => {}));
    }
    emit();
    return list;
  }
  // 같은 항공권으로 올린 가장 최근 기록 (+ same: 가격까지 같은지), 없으면 null
  function find(r) {
    const k = keyOf(r), hit = list.filter((e) => keyOf(e) === k).pop();
    return hit ? { ...hit, same: Number(hit.price) === Number(r.price) } : null;
  }
  // 같은 노선·같은 출발일로 올린 다른 항공권(숙박이 다른 것)의 가장 최근 기록, 없으면 null
  // (12/31 사용자 요청: 예전에 올린 날짜의 표는 "이 날짜 영상 있음"으로 표시하고, 만들 때 겹친다고 알려요. 자동 업로드는 건너뛰어요)
  const dayKey = (r) => [r.dep, r.arr, r.dep_date].join("|");
  function sameDay(r) {
    const k = keyOf(r), d = dayKey(r);
    return list.filter((e) => dayKey(e) === d && keyOf(e) !== k).pop() || null;
  }
  const nightsOf = (e) => (e.nights != null && e.nights !== "" ? Number(e.nights)
    : Math.round((new Date(e.ret_date + "T00:00:00") - new Date(e.dep_date + "T00:00:00")) / 864e5));
  async function add(r, v, more = {}) {
    const e = { dep: r.dep, arr: r.arr, dep_date: r.dep_date, ret_date: retOf(r), nights: r.nights ?? null, price: r.price,
      how: more.how || (back && back.how) || "pc", ...o.entryOf(v, more), uploaded_at: new Date().toISOString() };
    list = merge(list, [e]); keepLocal(e, more.want); emit();
    if (back && back.save) {
      try { await back.save(e); }
      catch (err) { note = "올린 기록을 이 브라우저에만 남겼어요 (" + err.message + ")"; emit(); }
    }
    return e;
  }
  const url = o.url;
  const md = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : `${d.getMonth() + 1}/${d.getDate()}`; };
  // 결과 표에 붙이는 글: "✅ 유튜브 올림 · 12/18 자동" (+ 가격이 달라졌으면 그때 가격)
  function label(e) {
    const when = md(e.uploaded_at);
    return `${o.mark} ${o.name} 올림` + (when ? " · " + when : "") + " " + (HOW[e.how] || "") +
      (e.same === false && e.price ? ` (그때 ${Number(e.price).toLocaleString("ko-KR")}원)` : "");
  }
  // 결과 표 한 줄에 붙일 표시 (링크). 올린 적 없으면 null.
  // 같은 항공권은 "✅ 유튜브 올림", 같은 노선·출발일의 다른 숙박만 있으면 "✅ 이 날짜 영상 있음 · 12/18 자동 (3박)"
  function badge(r, doc = document) {
    const e = find(r);
    if (!e) {
      const d = sameDay(r); if (!d) return null;
      const a = doc.createElement("a"), when = md(d.uploaded_at), n = nightsOf(d);
      a.className = "up-badge up-old up-day" + (o.cls ? " " + o.cls : ""); a.href = url(d); a.target = "_blank"; a.rel = "noopener";
      a.textContent = `${o.mark} 이 날짜 ${o.what || "영상"} 있음` + (when ? " · " + when : "") + " " + (HOW[d.how] || "") + (n > 0 ? ` (${n}박)` : "");
      a.title = "같은 노선·같은 출발일로 올린 " + (o.what || "영상") + " 열기 (매일 자동 업로드는 이 날짜를 건너뛰어요)";
      return a;
    }
    const a = doc.createElement("a");
    a.className = "up-badge" + (o.cls ? " " + o.cls : "") + (e.same ? "" : " up-old"); a.href = url(e); a.target = "_blank"; a.rel = "noopener";
    a.textContent = label(e);
    a.title = `${e.uploaded_at ? new Date(e.uploaded_at).toLocaleString("ko-KR") : ""} ${HOW[e.how] || ""}${HOW[e.how] ? "에서" : ""} 올린 ${o.what || "영상"} 열기`.trim();
    return a;
  }
  // 동영상 만들기를 누른 순간: 이미 올린 항공권이면 한 번 더 물어봐요. 만들면 true
  function confirmAgain(r, ask = (m) => window.confirm(m)) {
    const e = find(r);
    if (!e) { // 같은 노선·출발일로 다른 숙박 영상을 올린 적이 있으면 겹친다고 알려요
      const d = sameDay(r); if (!d) return true;
      const when = d.uploaded_at ? new Date(d.uploaded_at) : null, dep = new Date(r.dep_date + "T00:00:00");
      const day = when && !isNaN(when) ? `${when.getMonth() + 1}월 ${when.getDate()}일` : "예전";
      const by = { auto: "매일 자동 업로드로", pc: "PC에서", phone: "폰에서" }[d.how] || "", n = nightsOf(d);
      return ask(`이 노선 ${dep.getMonth() + 1}월 ${dep.getDate()}일 출발은 ${day}에 ${by} ${n > 0 ? n + "박으로 " : ""}${o.name}에 올린 영상이 있어요.\n예전 영상과 겹치는데 그래도 만들까요?`);
    }
    const when = e.uploaded_at ? new Date(e.uploaded_at) : null;
    const day = when && !isNaN(when) ? `${when.getMonth() + 1}월 ${when.getDate()}일` : "예전";
    const by = { auto: "매일 자동 업로드로", pc: "PC에서", phone: "폰에서" }[e.how] || "";
    return ask(e.same
      ? `이 항공권은 ${day}에 ${by} 같은 가격으로 ${o.name}에 이미 올렸어요.\n그래도 영상을 다시 만들까요?`
      : `이 노선·날짜는 ${day}에 ${by} ${Number(e.price).toLocaleString("ko-KR")}원으로 올린 적이 있어요 (지금 ${Number(r.price).toLocaleString("ko-KR")}원).\n새 가격으로 영상을 만들까요?`);
  }
  return {
    use(b) { back = b; return refresh(); },
    refresh, find, sameDay, add, label, badge, url, confirmAgain, keyOf,
    onChange(f) { subs.push(f); },
    note: () => note,
    all: () => list.slice(),
  };
}
window.UPLOADS = uploadLog({
  legacy: "yt_uploads", name: "유튜브", mark: "✅", url: (e) => "https://youtube.com/shorts/" + encodeURIComponent(e.video_id),
  entryOf: (v, more) => ({ video_id: v.id, privacy: (v.status && v.status.privacyStatus) || more.privacy || "", channel: (v.snippet && v.snippet.channelTitle) || "" }),
});
// 인스타그램 릴스로 올린 기록: 한 줄 모양은 같고 video_id 에 릴스 미디어 ID, channel 에 @계정, link 에 릴스 주소.
// PC 는 flight_ui.py 의 /api/reels_uploads (data/reels_uploads.json), 폰은 Supabase 표 reels_uploads.
window.REELS = uploadLog({
  legacy: "ig_uploads", name: "인스타", mark: "📷", cls: "ig-badge", what: "릴스",
  url: (e) => (/^https:\/\/(www\.)?instagram\.com\//.test(e.link || "") ? e.link : "https://www.instagram.com/"),
  entryOf: (v) => ({ video_id: String(v.id || ""), privacy: "", channel: v.username ? "@" + v.username : "",
    ...(/^https:\/\/(www\.)?instagram\.com\//.test(v.permalink || "") ? { link: v.permalink } : {}) }),
});

// ===== 유튜브 쇼츠 업로드 (YouTube Data API v3, 브라우저에서 구글 로그인) =====
// 클라이언트 ID는 비밀값이 아니라서 여기에 적어도 되지만, 비워 두면 영상 창의 "유튜브 설정"에 붙여 넣은 값을 씁니다.
// 영상 창 안에 id가 yt-auto, yt-priv, yt-up, yt-msg, yt-cid 인 칸이 있어야 해요. PC 화면과 폰 대시보드가 같이 씁니다.
(() => {
  const SHORTS = window.SHORTS;
  const YT_CLIENT_ID = "939562985224-a6mp3pp37f65dvfqndbvs55r075783va.apps.googleusercontent.com";
  const YT = (() => {
    const SCOPE = "https://www.googleapis.com/auth/youtube.upload";
    // 어느 채널에 올라가는지 보여 주려고 채널 이름 읽기 권한도 같이 물어봐요. 거절해도 업로드는 돼요.
    const RO = "https://www.googleapis.com/auth/youtube.readonly";
    const THUMB_WAIT = { every: 10, tries: 36, blind: 90 }; // 썸네일 전 처리 기다리기: 10초마다 최대 6분, 상태를 못 보면 90초
    const g = (id) => document.getElementById(id);
    const ls = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
    const cid = () => (g("yt-cid").value || YT_CLIENT_ID).trim();
    // 채널은 언어별로 따로예요: 한국어 영상(한국 출발 일본행) = "kr", 일본어 영상(일본 출발 한국행) = "jp".
    // 로그인(토큰)과 올릴 채널 기억도 언어별로 따로 둬요. 한국어는 예전 저장 이름(yt_tok, yt_channel)을 그대로 써요.
    const DIRS = ["kr", "jp"], LANG = { kr: "한국어", jp: "일본어" };
    const dirOf = (r) => (SHORTS.toKorea(r) ? "jp" : "kr");
    const other = (d) => (d === "jp" ? "kr" : "jp");
    const TOK_KEY = { kr: "yt_tok", jp: "yt_tok_jp" };
    let gis = null, client = null, clientFor = "", pending = null, cur = null;
    const toks = { kr: null, jp: null };
    let pick = ""; // "kr"/"jp": 다음 그 언어 로그인 때 구글 계정·채널을 고르는 창을 띄워요
    DIRS.forEach((d) => { try { const t = JSON.parse(sessionStorage.getItem(TOK_KEY[d])); if (t && t.exp > Date.now()) toks[d] = t; } catch {} });
    const dropTok = (d) => { (d ? [d] : DIRS).forEach((x) => { toks[x] = null; try { sessionStorage.removeItem(TOK_KEY[x]); } catch {} }); };

    g("yt-cid").value = ls.get("yt_cid") || "";
    g("yt-auto").checked = ls.get("yt_auto") === "1";
    g("yt-priv").value = ls.get("yt_priv") || "private";
    g("yt-cid").addEventListener("change", () => { ls.set("yt_cid", g("yt-cid").value.trim()); client = null; loadGis(); });
    g("yt-auto").addEventListener("change", () => { ls.set("yt_auto", g("yt-auto").checked ? "1" : "0"); loadGis(); });
    g("yt-priv").addEventListener("change", () => ls.set("yt_priv", g("yt-priv").value));
    // ---------- 올릴 채널 ----------
    // 마지막으로 고르거나 올린 채널을 이 브라우저의 localStorage 에 언어별로 남겨서("yt_channel", "yt_channel_jp"), 영상 창에 늘 보여 줘요.
    const CH_KEY = { kr: "yt_channel", jp: "yt_channel_jp" };
    const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
    const chSaved = (d = "kr") => { try { const c = JSON.parse(ls.get(CH_KEY[d]) || "null"); return c && c.title ? c : null; } catch { return null; } };
    const chNow = (d = "kr") => (toks[d] && toks[d].ch) || chSaved(d);
    const chName = (c) => (c && c.title ? `「${c.title}」` : "");
    // 일본어 쇼츠가 한국어 쇼츠 채널에 섞이지 않게: 일본어로 고른 채널이 한국어 채널과 같으면 true
    const sameAsKr = (d, c) => d === "jp" && !!(c && c.id && chSaved("kr") && chSaved("kr").id === c.id);
    function chKeep(c, d = "kr") { if (c && c.title && !sameAsKr(d, c)) ls.set(CH_KEY[d], JSON.stringify({ id: c.id || "", title: c.title })); chShow(); }
    (() => { // 영상 창의 유튜브 칸 안, 메시지 줄 위에 "올릴 채널" 줄을 넣어요 (PC 화면과 폰 대시보드 둘 다)
      const m = g("yt-msg"); if (!m || g("yt-acct")) return;
      const d = document.createElement("div"); d.id = "yt-acct"; d.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap";
      d.innerHTML = '<span id="yt-acct-txt"></span><button type="button" id="yt-switch">한국어 채널 바꾸기</button><button type="button" id="yt-switch-jp">일본어 채널 바꾸기</button>';
      m.before(d);
    })();
    function chShow() {
      const el = g("yt-acct-txt"); if (!el) return;
      const one = (d) => { const c = chNow(d); return `${LANG[d]} ${c ? chName(c) + (toks[d] && toks[d].ch ? "" : "(지난번 기준)") : d === "jp" ? "처음 올릴 때 새 일본어 채널을 골라요" : "처음 올릴 때 골라요"}`; };
      el.textContent = `올릴 채널: ${one("kr")} · ${one("jp")}`;
    }
    async function myChannel(t) { // youtube.readonly 권한이 있을 때만 불러요
      try {
        const r = await fetch("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true", { headers: { Authorization: "Bearer " + t } });
        const it = r.ok && (await r.json()).items; const c = it && it[0];
        return c && c.snippet ? { id: c.id, title: c.snippet.title } : null;
      } catch { return null; }
    }
    const msg = (t, html) => { const m = g("yt-msg"); if (html) m.innerHTML = t; else m.textContent = t; };
    const upBtn = (dupe, resume) => { const b = g("yt-up"); b.textContent = resume ? "▶ 이어서 올리기" : dupe ? "▶ 그래도 유튜브에 올리기" : "▶ 유튜브 업로드"; b.hidden = false; };

    // ---------- 업로드 기록 (같은 특가를 두 번 올리지 않게) ----------
    // 찾기·남기기는 위 window.UPLOADS 가 맡아요 (자동·PC·폰에서 올린 것을 함께 봐요).
    // 이 브라우저 localStorage "yt_uploads" 에도 같은 모양으로 남아서, 공개로 올리려던 것(want)·확인 결과는 여기서 읽고 고쳐요.
    const UP_KEY = "yt_uploads", UP_MAX = 300;
    const upKey = (r) => [r.dep, r.arr, r.dep_date, r.ret_date].join("|");
    const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
    function upLoad() {
      let list = []; try { list = JSON.parse(ls.get(UP_KEY) || "[]"); } catch {}
      return Array.isArray(list) ? list.filter((u) => u && u.key && u.id) : [];
    }
    function upSave(list) { // 돌아오는 날이 지난 기록은 지우고, 최근 것만 남겨요
      const t = today(); ls.set(UP_KEY, JSON.stringify(list.filter((u) => !u.ret || u.ret >= t).slice(-UP_MAX)));
    }
    const upFind = (r) => window.UPLOADS.find(r); // same: 가격까지 같은지
    const upAdd = (r, v) => window.UPLOADS.add(r, v, { privacy: g("yt-priv").value, want: (v.status && v.status.privacyStatus) || g("yt-priv").value });
    function upMark(id, f) { const list = upLoad(), u = list.filter((x) => x.id === id).pop(); if (u) { Object.assign(u, f); upSave(list); } }
    const shortUrl = (id) => "https://youtube.com/shorts/" + encodeURIComponent(id);
    const when = (iso) => { const d = new Date(iso); return isNaN(d) ? "예전" : `${d.getMonth() + 1}월 ${d.getDate()}일`; };
    const link = (id) => `<a href="${shortUrl(id)}" target="_blank" rel="noopener">${shortUrl(id)}</a>`;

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
    // d: 어느 언어 채널로 올릴지 ("kr" 한국어, "jp" 일본어). 언어마다 로그인이 따로예요.
    function getToken(d = "kr") {
      const T = toks[d];
      if (T && T.exp > Date.now() + 60000) return Promise.resolve(T.t);
      if (!(window.google && google.accounts && google.accounts.oauth2)) {
        return loadGis().then(() => Promise.reject(new Error("구글 로그인을 준비했어요. 한 번 더 눌러 주세요.")));
      }
      if (!client || clientFor !== cid()) {
        clientFor = cid();
        client = google.accounts.oauth2.initTokenClient({
          client_id: clientFor, scope: SCOPE + " " + RO,
          callback: async (r) => {
            const p = pending; pending = null; if (!p) return;
            if (r.error || !r.access_token) return p.no(new Error("구글 로그인 실패: " + (r.error_description || r.error || "토큰 없음")));
            if (!google.accounts.oauth2.hasGrantedAllScopes(r, SCOPE)) return p.no(new Error("유튜브 업로드 권한에 체크해 주세요."));
            const d = p.d, t = { t: r.access_token, exp: Date.now() + (Number(r.expires_in) || 3600) * 1000, ch: null };
            if (google.accounts.oauth2.hasGrantedAnyScope(r, RO)) t.ch = await myChannel(t.t);
            const was = chSaved(d); // 바꾸기를 누르지 않았는데 지난번과 다른 채널이면 표시해 둬요 (자동 업로드 멈춤)
            if (pick !== d && was && was.id && t.ch && t.ch.id !== was.id) t.other = was.title;
            if (sameAsKr(d, t.ch)) t.same = t.ch.title; // 일본어인데 한국어 채널을 고름: 올리지 않아요
            toks[d] = t; if (pick === d) pick = "";
            try { sessionStorage.setItem(TOK_KEY[d], JSON.stringify(t)); } catch {}
            if (t.ch && !t.other) chKeep(t.ch, d); else chShow();
            p.ok(t.t);
          },
          error_callback: (e) => { const p = pending; pending = null; p && p.no(new Error(e && e.type === "popup_closed" ? "구글 로그인 창이 닫혔어요." : "구글 로그인 창을 열지 못했어요 (팝업 차단 확인).")); },
        });
      }
      // 처음이거나 바꾸기를 누르면 계정·채널 고르는 창. 두 언어 채널을 다 쓰기 시작했으면 늘 고르는 창을 띄워요
      // (구글이 지난번에 고른 다른 언어 채널을 저절로 주지 않게).
      const prompt = pick === d || !chSaved(d) ? "select_account consent" : chSaved(other(d)) ? "select_account" : "";
      return new Promise((ok, no) => { pending = { ok, no, d }; client.requestAccessToken({ prompt }); });
    }
    // "한국어/일본어 채널 바꾸기": 그 언어 로그인을 버리고 계정·채널 고르는 창을 바로 띄워요 (버튼 누른 순간이라 팝업이 막히지 않아요)
    const switchTo = (d) => () => {
      if (cur && cur.busy) return msg("⚠ 업로드가 끝난 뒤에 바꿔 주세요.");
      dropTok(d); pick = d;
      chShow();
      let p; try { p = getToken(d); } catch (e) { p = Promise.reject(e); }
      p.then(() => { const t = toks[d];
        msg(t && t.same ? `⚠ ${chName(t.ch)}은 한국어 쇼츠 채널이에요. 일본어 쇼츠는 새로 만든 채널을 골라 주세요.`
          : t && t.ch ? `이제 ${LANG[d]} 쇼츠는 ${chName(t.ch)} 채널에 올려요.` : "계정을 바꿨어요. 채널 이름은 첫 업로드 뒤에 보여 드려요."); },
        (e) => msg("⚠ " + e.message));
    };
    g("yt-switch").addEventListener("click", switchTo("kr"));
    g("yt-switch-jp").addEventListener("click", switchTo("jp"));

    // 순위(TOP 5) 영상의 제목·설명 (한국어·일본어)
    function metaTop(r) {
      const I = SHORTS._info(r, null), ja = I.ja, n = r.top.length, yen = I.unit === "円", B = window.BOARD;
      const at = `${I.period} ${I.from.trim()}`.trim(), p = I.m(r.price); // 제목도 세 가지를 돌려 써요
      const title = (ja ? [`${at}${I.from ? "" : " "}韓国行き 往復最安値 TOP${n} ✈ ${p}～`, `韓国行き 往復 ${p}～ ✈ ${at} 最安値 TOP${n}`, `${at} 一番安い韓国行きは？ 往復 ${p}～ TOP${n} ✈`]
        : [`${at} 일본 왕복 최저가 TOP ${n} ✈ ${p}부터`, `일본 왕복 ${p}부터! ${at} 최저가 TOP ${n} ✈`, `${at} 제일 저렴한 일본은 어디? 왕복 ${p}부터 TOP ${n} ✈`])[I.titleNo] + " #Shorts";
      const description = [
        ...(r.descExtra || []), "",
        ja ? `出発日 ${I.span.replaceAll(" ", "")} の便を ${I.when} に検索して比べた価格です（他の日程は含みません）。直行便・大人1名・エコノミー・往復総額。価格は韓国ウォンで集計した時点のもので、変わることがあります。`
          : `${I.span} 출발을 ${I.when}에 검색해서 비교한 가격이에요. 다른 날짜는 더 저렴할 수 있어요. 직항 · 성인 1명 · 일반석 · 왕복 총액 기준이며 바뀔 수 있어요.`,
        ...(ja && yen ? [`円の金額は ${r.jpy.date || "?"} の為替レート（${r.jpy.src}、Frankfurter API）で換算した目安です。`] : []),
        (ja ? "1位をスカイスキャナーで確認: " + B.skyscannerLink(r.dep, r.arr, r.dep_date, r.ret_date) : "1위 네이버 항공권에서 확인: " + B.naverLink(r.dep, r.arr, r.dep_date, r.ret_date)),
        ...(r.credits ? ["", r.credits] : []), "", ja ? "#Shorts #韓国旅行 #格安航空券" : "#Shorts #일본여행 #항공권특가",
      ].join("\n"), lang = ja ? "ja" : "ko";
      return { snippet: { title, description, tags: ja ? ["韓国旅行", "航空券", "格安航空券", "Shorts"] : ["일본여행", "항공권", "특가", "최저가", "Shorts"], categoryId: "19", defaultLanguage: lang, defaultAudioLanguage: lang },
        status: { privacyStatus: g("yt-priv").value, selfDeclaredMadeForKids: false, ...(r.ai ? { containsSyntheticMedia: true } : {}) } };
    }

    // 다른 날짜보다 싼 표는 "얼마나 싼지"를 제목 맨 앞에 (r.lead), 아니면 예전처럼 맨 뒤에 주제
    function meta(r) {
      if (r.top) return metaTop(r);
      if (SHORTS.toKorea(r)) return metaJa(r);
      const price = r.price.toLocaleString("ko-KR"), md = (d) => d.slice(5).replace("-", "/");
      let title = `${r.lead ? r.tagline + "! " : ""}${r.dn}→${r.an} 왕복 ${price}원 ✈ ${md(r.dep_date)}~${md(r.ret_date)} ${r.nights}박${r.nights + 1}일${r.tagline && !r.lead ? " · " + r.tagline : ""} #Shorts`;
      if (title.length > 100) title = title.slice(0, 100);
      // 일본 출발(한국행)은 스카이스캐너 일본판, 한국 출발은 네이버 항공권 (주소 모양은 ui/board.js)
      const sky = SHORTS.toKorea(r), B = window.BOARD;
      const link = sky ? B.skyscannerLink(r.dep, r.arr, r.dep_date, r.ret_date) : B.naverLink(r.dep, r.arr, r.dep_date, r.ret_date);
      const description = [
        `${r.dn}(${r.dep}) ↔ ${r.an}(${r.arr}) 직항 왕복 ${price}원`,
        `가는 날 ${r.dep_date}(${r.dwk}) · 오는 날 ${r.ret_date}(${r.rwk}) · ${r.nights}박 ${r.nights + 1}일`,
        `성인 1명 · 일반석 · 왕복 총액 기준. 가격은 수집 시점 기준이며 바뀔 수 있어요.`,
        ...(r.descExtra || []),
        "", (sky ? "스카이스캐너에서 확인: " : "네이버 항공권에서 확인: ") + link, ...(r.credits ? ["", r.credits] : []), "", "#Shorts #" + (SHORTS.toKorea(r) ? "한국여행" : SHORTS.toLaos(r) ? "라오스여행" : "일본여행") + " #항공권특가 #" + r.an + "여행",
      ].join("\n");
      return { snippet: { title, description, tags: [SHORTS.toKorea(r) ? "한국여행" : SHORTS.toLaos(r) ? "라오스여행" : "일본여행", "항공권", "특가", r.dn, r.an, "Shorts"], categoryId: "19", defaultLanguage: "ko", defaultAudioLanguage: "ko" },
        status: { privacyStatus: g("yt-priv").value, selfDeclaredMadeForKids: false, ...(r.ai ? { containsSyntheticMedia: true } : {}) } };
    }

    // 일본 출발(한국행) 영상: 일본 시청자용 일본어 제목·설명. 가격은 원화 기준, 엔화는 환율로 바꾼 목안.
    function metaJa(r) {
      const I = SHORTS._info(r, null), md = (d) => d.slice(5).replace("-", "/"), yen = I.unit === "円";
      const won = "₩" + r.price.toLocaleString("ko-KR");
      let title = `${r.lead ? r.tagline + "！ " : ""}${I.dn}→${I.an} 往復 ${I.m(r.price)}${yen ? "～" : ""} ✈ ${md(r.dep_date)}~${md(r.ret_date)} ${I.stay}${r.tagline && !r.lead ? "・" + r.tagline : ""} #Shorts`;
      if (title.length > 100) title = title.slice(0, 100);
      const description = [
        `${I.dn}(${r.dep}) ⇄ ${I.an}(${r.arr}) 直行便 往復 ${yen ? "約" + I.m(r.price) + "（" + won + "）" : I.m(r.price)}`,
        `行き ${r.dep_date}(${I.od.slice(-2, -1)}) ・ 帰り ${r.ret_date}(${I.rd.slice(-2, -1)}) ・ ${I.stay}`,
        "大人1名・エコノミー・往復総額。価格は韓国ウォンで集計した時点のもので、変わることがあります。",
        ...(yen ? [`円の金額は ${r.jpy.date || "?"} の為替レート（${r.jpy.src}、Frankfurter API）で換算した目安です。実際の価格はスカイスキャナーでご確認ください。`] : []),
        ...(r.descExtra || []),
        "", "スカイスキャナーで確認: " + window.BOARD.skyscannerLink(r.dep, r.arr, r.dep_date, r.ret_date),
        ...(r.credits ? ["", r.credits] : []), "", `#Shorts #韓国旅行 #格安航空券 #${I.an}旅行`,
      ].join("\n");
      return { snippet: { title, description, tags: ["韓国旅行", "航空券", "格安航空券", I.dn, I.an, "Shorts"], categoryId: "19", defaultLanguage: "ja", defaultAudioLanguage: "ja" },
        status: { privacyStatus: g("yt-priv").value, selfDeclaredMadeForKids: false, ...(r.ai ? { containsSyntheticMedia: true } : {}) } };
    }

    // ---------- 업로드 (끊기면 이어 올리기) ----------
    // 유튜브 "재개 가능 업로드": 처음에 세션 주소(loc)를 받고, 끊기면 서버에 몇 바이트까지 받았는지 물어본 뒤 나머지만 보내요.
    // 세션 주소는 영상(job)에 붙여 두어서, 자동 재시도가 다 실패해도 버튼을 다시 누르면 이어서 올라가요.
    // (영상 자체는 메모리에만 있어서 창을 닫거나 새로고침하면 이어 올릴 수 없어요.)
    const RETRY = [2, 4, 8, 16, 30]; // 자동 재시도 간격(초)
    const sleep = (s) => new Promise((ok) => setTimeout(ok, s * 1000));
    const online = (s) => (navigator.onLine === false ? new Promise((ok) => { const t = setTimeout(ok, s * 1000); window.addEventListener("online", () => { clearTimeout(t); ok(); }, { once: true }); }) : sleep(s));
    const pct = (job, n) => Math.min(99, Math.floor((n / job.blob.size) * 100));
    const cutErr = (m) => Object.assign(new Error(m), { retry: true });
    function xhr(method, url, tok, headers, body, onProg) {
      return new Promise((ok, no) => {
        const x = new XMLHttpRequest(); x.open(method, url);
        x.setRequestHeader("Authorization", "Bearer " + tok);
        Object.entries(headers).forEach(([k, v]) => x.setRequestHeader(k, v));
        if (onProg && x.upload) x.upload.onprogress = (e) => onProg(e.loaded);
        x.onerror = () => no(cutErr("네트워크 오류"));
        x.ontimeout = () => no(cutErr("응답 시간 초과"));
        x.onload = () => ok(x);
        x.send(body === undefined ? null : body);
      });
    }
    const isDone = (x) => x.status === 200 || x.status === 201;
    const video = (x) => { try { return JSON.parse(x.responseText); } catch { throw apiErr(x); } };
    async function openSession(tok, job) {
      const x = await xhr("POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", tok, {
        "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": job.blob.type || "video/webm", "X-Upload-Content-Length": String(job.blob.size),
      }, JSON.stringify(meta(job.row)));
      const loc = x.getResponseHeader("Location");
      if (x.status !== 200 || !loc) throw apiErr(x);
      job.loc = loc; job.sent = 0;
    }
    // 서버가 받은 만큼 묻기: 끝났으면 {video}, 아니면 {next: 다음에 보낼 바이트 위치}
    async function ask(tok, job) {
      const x = await xhr("PUT", job.loc, tok, { "Content-Range": `bytes */${job.blob.size}` });
      if (isDone(x)) return { video: video(x) };
      if (x.status === 308) { const m = /bytes=0-(\d+)/.exec(x.getResponseHeader("Range") || ""); return { next: m ? Number(m[1]) + 1 : 0 }; }
      if (x.status === 404 || x.status === 410) { job.loc = null; return { next: 0, fresh: true }; } // 세션이 만료됨: 처음부터
      if (x.status >= 500) throw cutErr(`유튜브 서버 오류 ${x.status}`);
      throw apiErr(x);
    }
    async function putFrom(tok, job, from) {
      const size = job.blob.size, body = from ? job.blob.slice(from) : job.blob;
      const h = { "Content-Type": job.blob.type || "video/webm" }; if (from) h["Content-Range"] = `bytes ${from}-${size - 1}/${size}`;
      const x = await xhr("PUT", job.loc, tok, h, body, (n) => { job.sent = from + n; msg(`유튜브에 올리는 중... ${pct(job, from + n)}%`); });
      if (isDone(x)) return video(x);
      if (x.status === 308 || x.status >= 500) throw cutErr(`유튜브 서버 오류 ${x.status}`); // 308: 다 받지 못함
      throw apiErr(x);
    }
    async function upload(tok, job) {
      let from = 0;
      if (job.loc) { // 지난번에 끊긴 업로드 이어서
        msg("지난번에 끊긴 곳을 확인하는 중...");
        const a = await ask(tok, job); if (a.video) return a.video; from = a.next;
        if (a.fresh) msg("이전 업로드 세션이 만료돼서 처음부터 다시 올려요");
      }
      for (let n = 0; ; n++) {
        try {
          if (!job.loc) { await openSession(tok, job); from = 0; }
          msg(`유튜브에 올리는 중... ${pct(job, from)}%` + (from ? " (이어서)" : ""));
          return await putFrom(tok, job, from);
        } catch (e) {
          if (!e.retry || n >= RETRY.length) throw e;
          msg(`⚠ 업로드가 끊겼어요 (${pct(job, job.sent || from)}%까지 올라감). ${RETRY[n]}초 뒤에 이어서 올려요 (${n + 1}/${RETRY.length})`);
          await online(RETRY[n]);
          if (job.loc) {
            try { const a = await ask(tok, job); if (a.video) return a.video; from = a.next; }
            catch (e2) { if (!e2.retry) throw e2; } // 물어보다 또 끊기면 다음 재시도에서 다시 물어봐요
          }
        }
      }
    }
    function apiErr(x) {
      let m = "", why = "";
      try { const e = JSON.parse(x.responseText).error; m = e.message; why = (e.errors && e.errors[0] && e.errors[0].reason) || ""; } catch {}
      if (x.status === 401) { dropTok(); return new Error("구글 로그인이 만료됐어요. 업로드 버튼을 다시 눌러 주세요."); }
      if (why === "quotaExceeded") return new Error("오늘 유튜브 API 할당량을 다 썼어요. 내일 다시 시도해 주세요.");
      if (why === "youtubeSignupRequired") return new Error("이 구글 계정에 유튜브 채널이 없어요. 유튜브에서 채널을 먼저 만들어 주세요.");
      return new Error(`업로드 실패 (${x.status}) ${m}`);
    }

    // 유튜브가 영상 처리를 끝낼 때까지 기다리면서 올라간 상태(거부, 처리 실패, 공개 범위)도 같이 읽어요.
    // 쇼츠는 처리 전에 썸네일을 올리면 적용이 안 될 수 있다고 유튜브 문서에 나와 있어요.
    // 상태는 youtube.readonly 권한이 있어야 볼 수 있어서, 없으면 일정 시간만 기다려요 (r: "blind").
    // 돌려주는 값: { r: "ok" | "bad" | "slow" | "blind", st: 마지막으로 읽은 상태 }
    const STATUS_URL = "https://www.googleapis.com/youtube/v3/videos?part=status,processingDetails&id=";
    const stOf = (v) => {
      const s = (v && v.status) || {}, pd = (v && v.processingDetails) || {};
      return { upload: s.uploadStatus || "", privacy: s.privacyStatus || "", rejection: s.rejectionReason || "", failure: s.failureReason || "", processing: pd.processingStatus || "" };
    };
    async function waitReady(tok, id, show) {
      let st = null;
      for (let n = 0; n < THUMB_WAIT.tries; n++) {
        await sleep(THUMB_WAIT.every);
        try {
          const r = await fetch(STATUS_URL + encodeURIComponent(id), { headers: { Authorization: "Bearer " + tok } });
          if (r.status === 401 || r.status === 403) { show(`${THUMB_WAIT.blind}초쯤`); await sleep(THUMB_WAIT.blind); return { r: "blind", st }; }
          const it = r.ok && (await r.json()).items; if (it && it[0]) st = stOf(it[0]);
        } catch {}
        if (st && (st.upload === "rejected" || st.upload === "failed" || st.processing === "failed" || st.processing === "terminated")) return { r: "bad", st };
        if (st && (st.processing === "succeeded" || st.upload === "processed")) return { r: "ok", st };
        show(`${(n + 1) * THUMB_WAIT.every}초째`);
      }
      return { r: "slow", st };
    }
    const PRIV = { private: "비공개", unlisted: "일부 공개", public: "공개" };
    // 올린 뒤 확인 결과를 한 줄로 (PC 자동 업로드 auto_shorts.py 의 problem_of 와 같은 기준).
    // bad: 사람이 봐야 하는 문제가 있으면 true
    function verdict(w, want) {
      const st = w.st || {};
      if (st.upload === "rejected") return { bad: true, text: `⚠ 유튜브가 영상을 거부했어요 (${st.rejection || "이유 모름"})` };
      if (st.upload === "failed" || st.processing === "failed" || st.processing === "terminated") return { bad: true, text: `⚠ 유튜브가 영상 처리에 실패했어요 (${st.failure || "이유 모름"})` };
      if (want && want !== "private" && st.privacy === "private") {
        return { bad: true, text: `⚠ ${PRIV[want]}로 올렸는데 유튜브가 비공개로 바꿨어요. 구글 클라우드 프로젝트가 YouTube API 감사를 받지 않으면 API로 올린 영상은 비공개로만 남아요. YouTube 스튜디오에서 공개로 바꿀 수 있는지 확인해 주세요` };
      }
      if (w.r === "blind") return { bad: false, text: "유튜브 상태는 확인하지 못했어요 (채널 읽기 권한이 없어요). 링크를 열어 직접 확인해 주세요" };
      if (w.r === "slow") return { bad: false, text: "유튜브가 아직 영상을 처리하는 중이에요. 잠시 뒤 링크를 열어 확인해 주세요" };
      return { bad: false, text: `유튜브 확인 완료: ${PRIV[st.privacy] || PRIV[want] || ""}로 잘 올라갔어요` };
    }
    // 표지 사진을 유튜브 썸네일로 (실패해도 영상 업로드는 그대로).
    // 쇼츠 맞춤 썸네일은 전화번호 인증을 마친 채널만 넣을 수 있고(YouTube 고급 기능), 채널마다 하루에 넣을 수 있는 개수도 정해져 있어요.
    // 썸네일은 쇼츠 피드(넘겨 보는 화면)에는 안 보이고, 채널 Shorts 탭 같은 목록에 보여요. 바뀐 게 보이기까지 시간이 걸릴 수 있어요.
    const THUMB_FAIL = "⚠ 표지 사진은 썸네일로 못 올렸어요";
    const THUMB_HINT = ". 쇼츠 맞춤 썸네일은 전화번호 인증을 마친 채널만 넣을 수 있고(youtube.com/verify), 하루에 넣을 수 있는 개수도 정해져 있어요. '표지 사진 받기'로 받아 PC의 YouTube 스튜디오(콘텐츠 → Shorts)에서 직접 넣을 수도 있어요";
    async function thumbPost(tok, id, jpg) { // 한 번 올리기. 연결이 끊기거나 유튜브 서버 오류면 두 번 더 해 봐요
      let x = null;
      for (let n = 0; n < 3; n++) {
        try { x = await xhr("POST", "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?uploadType=media&videoId=" + encodeURIComponent(id), tok, { "Content-Type": "image/jpeg" }, jpg); }
        catch (e) { x = { status: 0, responseText: "", err: e.message }; }
        if (x.status === 200 || (x.status && x.status < 500 && x.status !== 429)) break;
        await sleep(THUMB_WAIT.every);
      }
      let why = ""; try { const e = JSON.parse(x.responseText).error; why = (e.errors && e.errors[0] && e.errors[0].reason) || e.message || ""; } catch {}
      return { ok: x.status === 200, status: x.status, why: why || x.err || String(x.status) };
    }
    const thumbText = (t, w) => t.ok
      ? "표지 사진도 썸네일로 올렸어요 (쇼츠 피드에는 안 보이고 채널 Shorts 탭 등에 보여요. 바뀐 게 보이기까지 시간이 걸릴 수 있어요)" + (w && w.r === "slow" ? ". 유튜브 처리가 오래 걸려서 적용이 안 될 수도 있어요" : "")
      : THUMB_FAIL + ` · ${t.why}` + (t.status === 403 ? THUMB_HINT : "");
    // 처리가 끝난 뒤에 올리기 (쇼츠는 처리 전에 올리면 적용이 안 될 수 있다고 유튜브 문서에 나와 있어요). w: 이미 기다린 결과가 있으면 다시 기다리지 않아요
    async function setThumb(tok, id, jpg, show = () => {}, w = null) {
      try {
        if (!w) w = await waitReady(tok, id, (s) => show(`유튜브가 영상을 처리하는 중이라 기다렸다가 썸네일을 올려요 (${s}, 이 창을 닫지 마세요)`));
        if (w.r === "bad") return THUMB_FAIL + " · 유튜브가 영상 처리를 끝내지 못했어요";
        return thumbText(await thumbPost(tok, id, jpg), w);
      } catch (e) { return THUMB_FAIL + " · " + e.message; }
    }
    async function send(tokP) {
      const job = cur; // 업로드 도중 새 영상을 만들어도 이 영상 기록은 섞이지 않게
      if (!job || !job.blob || job.busy) return;
      const b = g("yt-up"); b.disabled = true; job.busy = true; job.want = g("yt-priv").value;
      const d = dirOf(job.row);
      try {
        msg("구글 로그인 확인 중...");
        const tok = await tokP;
        const T = toks[d] || {};
        if (T.same) { // 일본어 영상이 한국어 채널로 가려 함: 올리지 않아요
          msg(`⚠ 일본어 쇼츠가 한국어 쇼츠와 같은 ${chName(T.ch)} 채널로 로그인됐어요. "일본어 채널 바꾸기"로 새로 만든 채널을 고른 뒤 다시 눌러 주세요.`);
          if (job === cur) upBtn(job.dupe && job.dupe.same, !!job.loc);
          return;
        }
        if (T.other && !job.otherOk && !job.loc) { // 지난번과 다른 채널: 한 번 알려 주고, 다시 누르면 올려요
          job.otherOk = true;
          msg(`⚠ ${LANG[d]} 쇼츠는 지난번에 「${T.other}」에 올렸는데, 지금은 ${chName(T.ch)} 채널로 로그인됐어요. 맞으면 한 번 더 누르고, 아니면 "${LANG[d]} 채널 바꾸기"를 누르세요.`);
          if (job === cur) upBtn(job.dupe && job.dupe.same);
          return;
        }
        const v = await upload(tok, job);
        job.loc = null;
        if (!job.row.top) upAdd(job.row, v); // 순위 영상은 표 한 장의 영상이 아니라서 업로드 기록에 남기지 않아요
        if (job.uploaded) job.uploaded(v);
        const ch = v.snippet && v.snippet.channelTitle ? { id: v.snippet.channelId, title: v.snippet.channelTitle } : null;
        if (ch && (!T.other || job.otherOk)) { chKeep(ch, d); T.other = ""; } // 다른 채널이라도 확인하고 올렸으면 이제 그 채널을 기억해요
        const want = (v.status && v.status.privacyStatus) || job.want;
        const done = `✅ ${ch ? esc(chName(ch)) + " 채널에 " : ""}업로드 완료 (${PRIV[want] || ""}) · ${link(v.id)}`;
        const show = (t) => { if (job === cur) msg(done + " · " + esc(t), true); };
        if (job === cur) b.hidden = true;
        // 썸네일은 올리자마자 한 번 넣어 둬요. 폰 화면이 꺼지거나 창을 닫아 아래 확인이 끊겨도 썸네일은 들어가 있게요.
        let early = null;
        if (job.cover) { show("표지 사진을 썸네일로 넣는 중..."); early = await thumbPost(tok, v.id, job.cover); }
        // 올린 뒤 유튜브가 처리를 끝낼 때까지 상태를 확인해요 (거부, 처리 실패, 비공개로 바뀜).
        // 처리가 끝나면 썸네일을 한 번 더 넣어요 (쇼츠는 처리 전에 넣은 썸네일이 적용 안 될 수 있어서).
        const again = early && early.ok;
        const w = await waitReady(tok, v.id, (s) => show(`유튜브가 영상을 처리하는지 확인하는 중 (${s}${again ? ", 끝나면 썸네일을 한 번 더 넣어요" : ""})`));
        const vd = verdict(w, want);
        upMark(v.id, { priv: (w.st && w.st.privacy) || want, chk: vd.bad ? "bad" : w.r });
        let thumb = "";
        if (early && !early.ok) thumb = thumbText(early, w); // 거절됐으면(인증 안 된 채널, 하루 개수 초과) 다시 해도 같아요
        else if (again && w.r !== "bad") { show(vd.text + " · 썸네일 한 번 더 넣는 중..."); const t2 = await thumbPost(tok, v.id, job.cover); thumb = thumbText(t2.ok ? t2 : early, w); }
        show(vd.text + (thumb ? " · " + thumb : ""));
        job.done = true;
      } catch (e) {
        if (job !== cur) return;
        const left = job.loc ? ` (${pct(job, job.sent || 0)}%까지 올라감, 버튼을 누르면 이어서 올려요)` : "";
        msg("⚠ " + (e.retry ? "연결이 계속 끊겨서 멈췄어요: " : "") + e.message + left);
        upBtn(job.dupe && job.dupe.same, !!job.loc);
      } finally { job.busy = false; b.disabled = false; }
    }
    // ---------- 채널에 최근 올라간 쇼츠와 상태 (폰 대시보드 "올린 쇼츠 확인") ----------
    // PC 자동 업로드로 올라간 것도 같은 채널이면 보여요. youtube.readonly 권한이 필요해요. 할당량은 한 번에 3 정도.
    async function api(tok, path) {
      const r = await fetch("https://www.googleapis.com/youtube/v3/" + path, { headers: { Authorization: "Bearer " + tok } });
      if (r.status === 401) { dropTok(); throw new Error("구글 로그인이 만료됐어요. 한 번 더 눌러 주세요."); }
      if (r.status === 403) throw new Error("채널 읽기 권한이 없어요. 영상 창의 '채널 바꾸기'로 다시 로그인하면서 채널 보기 권한에 체크해 주세요.");
      if (!r.ok) throw new Error("유튜브 조회 오류 " + r.status);
      return r.json();
    }
    async function recent(tokP, n = 10, d = "kr") {
      const tok = await tokP;
      const ch = ((await api(tok, "channels?part=contentDetails,snippet&mine=true")).items || [])[0];
      if (!ch) throw new Error("이 구글 계정에 유튜브 채널이 없어요.");
      const pl = ch.contentDetails && ch.contentDetails.relatedPlaylists && ch.contentDetails.relatedPlaylists.uploads;
      const ids = pl ? ((await api(tok, `playlistItems?part=contentDetails&maxResults=${n}&playlistId=${encodeURIComponent(pl)}`)).items || [])
        .map((it) => it.contentDetails && it.contentDetails.videoId).filter(Boolean) : [];
      const vids = ids.length ? (await api(tok, "videos?part=snippet,status,processingDetails&id=" + ids.map(encodeURIComponent).join(","))).items || [] : [];
      const mine = upLoad();
      const items = vids.map((v) => {
        const st = stOf(v), rec = mine.filter((u) => u.id === v.id).pop();
        const vd = verdict({ r: st.processing === "succeeded" || st.upload === "processed" ? "ok" : "slow", st }, rec && rec.want);
        const state = st.upload === "rejected" ? "거부됨" : st.upload === "failed" || st.processing === "failed" || st.processing === "terminated" ? "처리 실패"
          : st.processing && st.processing !== "succeeded" && st.upload !== "processed" ? "처리 중" : PRIV[st.privacy] || st.privacy || "?";
        return { id: v.id, url: shortUrl(v.id), title: (v.snippet && v.snippet.title) || "", at: (v.snippet && v.snippet.publishedAt) || "",
          privacy: st.privacy, state, bad: vd.bad || state === "거부됨" || state === "처리 실패", note: vd.bad ? vd.text.replace(/^⚠ /, "") : "" };
      });
      items.sort((a, b) => (a.at < b.at ? 1 : -1));
      chKeep({ id: ch.id, title: ch.snippet && ch.snippet.title }, d);
      return { channel: ch.snippet && ch.snippet.title, lang: LANG[d], items };
    }
    g("yt-up").addEventListener("click", () => { let p; try { p = getToken(cur ? dirOf(cur.row) : "kr"); } catch (e) { p = Promise.reject(e); } send(p); });
    if (cid() && g("yt-auto").checked) loadGis().catch(() => {});
    chShow();

    return {
      // "동영상 만들기"를 누른 순간 호출: 자동 업로드가 켜져 있으면 녹화 전에 로그인을 끝내 둬요(녹화 중 화면 전환 방지).
      // uploaded(video): 유튜브에 올라간 순간 불러 줘요 (선택)
      start(row, uploaded) {
        cur = { row, dupe: row.top ? null : upFind(row), uploaded }; g("yt-up").hidden = true; msg("");
        g("yt-auto").disabled = !!row.top;
        if (row.top) { // 순위 영상은 자동 업로드가 켜져 있어도 사람이 보고 버튼을 눌러야 올라가요
          loadGis().catch(() => {}); // 완성 뒤 버튼을 누르면 로그인 창이 바로 뜨게
          msg("완성된 영상을 확인하고 업로드 버튼을 눌러야 올라가요 (자동 업로드 안 함).");
          return null;
        }
        const d = cur.dupe;
        if (d && d.same) {
          msg(`⚠ 이 노선·날짜를 같은 가격으로 ${when(d.uploaded_at)}에 이미 올렸어요 · ${link(d.video_id)}` + (g("yt-auto").checked ? " (자동 업로드는 건너뛰어요)" : ""), true);
          return null; // 다시 올리려면 영상이 완성된 뒤 "그래도 유튜브에 올리기" 버튼으로
        }
        if (d) msg(`이 노선·날짜는 ${when(d.uploaded_at)}에 ${Number(d.price).toLocaleString("ko-KR")}원으로 올린 적이 있어요 · ${link(d.video_id)}`, true);
        if (!g("yt-auto").checked) return null;
        const dir = dirOf(row);
        let p; try { p = getToken(dir); } catch (e) { p = Promise.reject(e); }
        cur.tok = p; p.catch(() => {});
        return p.then(() => {
          const T = toks[dir];
          if (T && T.same) { // 일본어 영상인데 한국어 채널로 로그인됨
            msg(`⚠ 일본어 쇼츠가 한국어 쇼츠와 같은 ${chName(T.ch)} 채널로 로그인됐어요. 자동 업로드는 하지 않아요. "일본어 채널 바꾸기"로 새로 만든 채널을 골라 주세요.`);
            cur.tok = null; return;
          }
          if (T && T.other) { // 지난번과 다른 채널로 로그인됨: 저절로 엉뚱한 채널에 올라가지 않게
            msg(`⚠ ${LANG[dir]} 쇼츠는 지난번(「${T.other}」)과 다른 ${chName(T.ch)} 채널로 로그인됐어요. 자동 업로드는 하지 않아요. 맞으면 완성 뒤 버튼으로 올리고, 아니면 "${LANG[dir]} 채널 바꾸기"를 누르세요.`);
            cur.tok = null; cur.otherOk = true; return;
          }
          if (!d && T && T.ch) msg(`완성되면 ${chName(T.ch)} 채널에 자동으로 올려요.`);
        }, (e) => { msg("⚠ 자동 업로드 준비 실패: " + e.message + " (영상이 완성되면 업로드 버튼으로 올릴 수 있어요)"); cur.tok = null; });
      },
      // 버튼을 누른 그 순간에 불러야 해요 (구글 로그인 창이 팝업 차단에 걸리지 않게)
      // d: "kr" 한국어 쇼츠 채널, "jp" 일본어 쇼츠 채널
      recent(n, d = "kr") { let p; try { p = getToken(d); } catch (e) { p = Promise.reject(e); } return recent(p, n, d); },
      _uploads: { find: upFind, add: upAdd, load: upLoad, all: () => window.UPLOADS.all(), mark: upMark }, _upload: upload, _meta: meta, _retry: RETRY, _thumb: setThumb, _thumbPost: thumbPost, _thumbWait: THUMB_WAIT, _wait: waitReady, _verdict: verdict, _recent: recent, _dirOf: dirOf, _toks: toks, _getToken: getToken, _chSaved: chSaved, _chKeep: chKeep, _send: send, _cur: (c) => (c === undefined ? cur : (cur = c)), // 점검용
      finished(blob, info = {}) {
        if (!cur) return; cur.blob = blob; cur.cover = info.cover || null;
        if (cur.tok && (info.silent || info.missing)) { // 목소리가 빠진 영상이 저절로 올라가지 않게
          msg(`⚠ ${info.silent ? "목소리가 없는" : "목소리가 일부 빠진"} 영상이라 자동 업로드는 하지 않았어요. 확인하고 올리려면 버튼을 누르세요`);
          return upBtn(cur.dupe && cur.dupe.same);
        }
        if (cur.tok) send(cur.tok); else upBtn(cur.dupe && cur.dupe.same);
      },
    };
  })();
  // ===== 인스타그램 릴스 업로드 =====
  // 페이지가 IG.use({ accounts() -> {kr: {username} | null, jp}, post(blob, {lang, caption}, show) -> {permalink, username} }) 로
  // 올리는 방법을 알려 줘요. 폰 대시보드는 Supabase(저장소 + Edge Function "instagram"), PC 검색 화면은 flight_ui.py 의 /api/instagram.
  // 지금은 한국어 영상(한국 출발 일본행)만 올려요. 순위(TOP 5) 영상과 목소리가 빠진 영상은 버튼을 눌러야 올라가요.
  const IG = (() => {
    const g = (id) => document.getElementById(id), LANGS = ["kr"], AUTO_KEY = "ig_auto";
    const ls = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
    const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
    const dirOf = (r) => (SHORTS.toKorea(r) ? "jp" : "kr");
    let back = null, acc = null, cur = null;
    const msg = (t, html) => { const m = g("ig-msg"); if (!m) return; if (html) m.innerHTML = t; else m.textContent = t; };
    const who = (lang) => (acc && acc[lang] && acc[lang].username ? "@" + acc[lang].username : "");
    // 유튜브 제목·설명으로 릴스 설명글 (#Shorts 는 빼고, 해시태그 30개·2,200자까지). instagram_upload.py 의 caption_of 와 같게
    function caption(m) {
      const sn = (m && m.snippet) || {}, strip = (t) => String(t || "").replace(/\s*#Shorts\b/gi, "").trim();
      let n = 0, t = [strip(sn.title), strip(sn.description)].filter(Boolean).join("\n\n").replace(/#[^\s#]+/g, (h) => (++n > 30 ? "" : h));
      return t.length > 2200 ? t.slice(0, 2199) + "…" : t;
    }
    function ui() { // 영상 창의 유튜브 칸 아래에 인스타그램 줄을 넣어요 (PC 화면과 폰 대시보드 둘 다)
      const m = g("yt-msg"); if (!m || g("ig")) return;
      const d = document.createElement("div"); d.id = "ig"; d.style.cssText = "display:grid;gap:4px;margin-top:6px";
      d.innerHTML = '<div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap"><label><input type="checkbox" id="ig-auto"> 완성되면 인스타그램 릴스에도 올리기 (한국어 영상)</label>'
        + '<button type="button" id="ig-up" hidden>📷 인스타그램 업로드</button></div><div id="ig-msg" style="min-height:1.3em"></div>';
      m.after(d);
      g("ig-auto").checked = ls.get(AUTO_KEY) === "1";
      g("ig-auto").addEventListener("change", () => ls.set(AUTO_KEY, g("ig-auto").checked ? "1" : "0"));
      g("ig-up").addEventListener("click", () => cur && send(cur));
    }
    async function loadAcc() { try { acc = (await back.accounts()) || {}; } catch (e) { acc = { err: e.message }; } return acc; }
    async function send(job) {
      if (!job.blob || job.busy) return;
      const b = g("ig-up"); job.busy = true; if (b) b.hidden = true;
      const show = (t) => { if (job === cur) msg("📷 " + t); };
      try {
        if (!/mp4|quicktime/.test(job.blob.type || "")) throw new Error("이 브라우저는 WebM 으로 녹화해서 인스타그램에 올릴 수 없어요 (MP4 만 받아요). 크롬을 최신으로 올려 주세요");
        show("인스타그램에 올리는 중... (처리까지 몇 분 걸릴 수 있어요. 창을 닫지 마세요)");
        const v = await back.post(job.blob, { lang: job.lang, caption: caption(window.YT._meta(job.row)) }, show);
        job.done = true;
        if (v && v.id && !job.row.top) window.REELS.add(job.row, v).catch(() => {}); // 결과 표에 "📷 인스타 올림" 으로 보이게 (순위 영상은 빼요)
        if (job === cur) msg(`✅ 인스타그램 ${esc(v.username ? "@" + v.username : who(job.lang))} 릴스에 올렸어요` + (v.permalink ? ` · <a href="${esc(v.permalink)}" target="_blank" rel="noopener">보기</a>` : ""), true);
      } catch (e) {
        if (job === cur) { msg("⚠ 인스타그램 업로드 실패: " + e.message); if (b) { b.textContent = "📷 인스타그램 다시 올리기"; b.hidden = false; } }
      } finally { job.busy = false; }
    }
    return {
      use(b) { back = b; ui(); loadAcc(); },
      // "동영상 만들기"를 누른 순간: 지금 기록으로 같은 가격에 이미 올린 항공권인지 봐 둬요 (유튜브에 올라가면 기록이 바뀌어서)
      start(row) {
        if (!back || !g("ig")) return;
        const lang = dirOf(row), d = row.top ? null : window.UPLOADS.find(row);
        cur = { row, lang, dupe: !!(d && d.same) };
        const b = g("ig-up"); b.hidden = true; b.textContent = "📷 인스타그램 업로드";
        if (!LANGS.includes(lang)) { msg("일본어 영상은 인스타그램에 올리지 않아요."); return; }
        msg("");
        loadAcc().then((a) => {
          if (!cur || cur.row !== row || who(lang)) return;
          msg(a && a.err ? "⚠ 인스타그램 계정을 확인하지 못했어요: " + a.err : "인스타그램 계정이 아직 없어요. PC에서 instagram_setup.bat 을 한 번 실행해 주세요 (README '인스타그램 릴스').");
        });
      },
      finished(blob, info = {}) {
        const job = cur; if (!job || !back || !LANGS.includes(job.lang)) return;
        job.blob = blob;
        if (!who(job.lang)) return; // 계정이 없으면 위 안내만
        const auto = g("ig-auto").checked, b = g("ig-up");
        if (auto && !job.row.top && !info.silent && !info.missing && !job.dupe) return send(job);
        if (auto) msg(job.row.top ? "순위 영상은 확인하고 버튼을 눌러야 인스타그램에 올라가요."
          : job.dupe ? "같은 가격으로 이미 올린 항공권이라 인스타그램 자동 업로드는 건너뛰었어요."
          : `${info.silent ? "목소리가 없는" : "목소리가 일부 빠진"} 영상이라 인스타그램 자동 업로드는 하지 않았어요.`);
        b.hidden = false;
      },
      _caption: caption, _cur: () => cur, // 점검용
    };
  })();
  window.IG = IG;
  // SHORTS.make 에 유튜브 로그인(녹화 전)과 업로드(완성 후), 인스타그램 릴스 업로드를 붙인 것. 두 화면은 이걸로 영상을 만들어요.
  window.YT = YT; // 점검용 (업로드 기록 보기 등)
  window.ytMake = (row, hooks) => {
    IG.start(row);
    return SHORTS.make(row, { ...hooks, before: YT.start(row, hooks.uploaded), done: (b, info) => { YT.finished(b, info); IG.finished(b, info); }, again: () => window.ytMake(row, hooks) });
  };
})();
