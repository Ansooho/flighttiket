// ===== 쇼츠 자동 만들기 (auto_shorts.py 가 보이지 않는 크롬으로 여는 화면) =====
// 서버(auto_shorts.py)에서 만들 항공권(job)을 받아 ui/shorts.js 로 영상을 만들고,
// 완성된 영상·표지·유튜브 제목/설명을 서버로 돌려보내요. 업로드는 서버(파이썬)가 해요.
(async () => {
  const $ = (id) => document.getElementById(id);
  const post = (path, body, type = "application/json") =>
    fetch(path, { method: "POST", headers: { "Content-Type": type }, body: type === "application/json" ? JSON.stringify(body) : body });
  let job;
  try {
    job = await (await fetch("/auto/job")).json();
  } catch (e) {
    return post("/auto/done", { ok: false, error: "만들 항공권을 받지 못했어요: " + e.message }).catch(() => {});
  }
  try {
    // 목소리: settings.json 의 auto_shorts.voice (비어 있으면 기본). 일본어 영상은 shorts.js 가 일본어 목소리로 바꿔요.
    const sel = $("v-voice"), v = job.voice || "";
    if (sel) {
      if ([...sel.options].some((o) => o.value === v)) sel.value = v;
      else if (v.startsWith("xi:")) { sel.value = "xi:"; $("v-voice-id").value = v.slice(3); }
    }
    if ($("v-who")) $("v-who").value = job.presenter || "auto"; // 진행자: settings.json 의 auto_shorts.presenter
    $("yt-priv").value = job.privacy || "private"; // 제목·설명을 만들 때만 쓰고, 실제 공개 범위는 서버가 정해요
    const r = job.row;
    r.peers = window.SHORTS.peersOf(r.peers, r); // 같은 노선 다른 날짜 가격 (PC·폰 화면과 같은 규칙)
    let got = null;
    const send = async (path, body, type) => {
      const res = await post(path, body, type);
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || "영상 서버 오류 " + res.status);
      return res;
    };
    await window.SHORTS.make(r, {
      steps: job.steps && { // 한 장면씩 보내면 서버가 ffmpeg 로 묶어 줘요
        audio: (wav) => send("/auto/audio", wav, "audio/wav"),
        frame: (jpg) => send("/auto/frame", jpg, "image/jpeg"),
        finish: async () => (await send("/auto/encode", "", "text/plain")).blob(),
      },
      history: async () => (await (await fetch("/api/history?" + new URLSearchParams({ dep: r.dep, arr: r.arr, nights: r.nights, dep_date: r.dep_date }))).json()).rows,
      tts: async (text, voice) => window.SHORTS.readTts(await fetch("/api/tts?" + new URLSearchParams({ text, voice: voice || "" }))),
      cityPhotos: async (arr) => { // 직접 넣어 둔 도시별 배경 사진 (city_photos.py)
        const res = await fetch("/api/city_photos?arr=" + encodeURIComponent(arr || "")), j = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(j.error || "배경 사진 서버 오류 " + res.status);
        return j;
      },
      noPhoto: job.no_photo || "skip", // settings.json 의 auto_shorts.no_photo: 사진 없는 도시는 "skip"(안 만들고 알림) 또는 "pexels"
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
      done: (blob, info) => { got = { blob, info }; },
    });
    const status = $("vs").textContent || "";
    if (!got) return post("/auto/done", { ok: false, error: status || "영상을 만들지 못했어요" });
    const vres = await post("/auto/video", got.blob, got.blob.type || "video/webm");
    if (!vres.ok) throw new Error("영상을 서버로 보내지 못했어요 (" + vres.status + ")");
    if (got.info.cover) await post("/auto/cover", got.info.cover, "image/jpeg").catch(() => {});
    await post("/auto/done", {
      ok: true, status, type: got.blob.type || "video/webm",
      silent: !!got.info.silent, missing: got.info.missing || 0,
      meta: window.YT._meta(r), // make() 가 r 에 붙인 설명 줄·사진 출처·엔화 환율까지 들어간 제목/설명
    });
  } catch (e) {
    post("/auto/done", { ok: false, error: String((e && e.message) || e) }).catch(() => {});
  }
})();
