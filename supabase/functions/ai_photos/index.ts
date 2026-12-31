// 쇼츠 배경 AI 그림 (폰 대시보드용) — Supabase Edge Function. 기본은 꺼져 있어요 (함수 Secrets 의 OPENAI_GENERATE=on 일 때만)
// 함수 Secrets 의 OPENAI_API_KEY 로 도착 도시의 세로 그림을 만들고, Storage 의 공개 버킷 "ai-photos" 에 모아 두고 다시 써요.
// 키는 이 함수 안에서만 쓰고 브라우저로 나가지 않아요. 로그인한 사용자만 부를 수 있어요(Supabase 기본 JWT 검증).
// 한 번에 많이 만들지 않고, 도시마다 10장(OPENAI_POOL_MAX)이 모일 때까지 영상 하나에 한 장(OPENAI_NEW_PER_VIDEO)씩만 새로 만들어요.
// 다 모이면 오래 안 쓴 그림부터 돌려써요(used/<공항>.json). 하루 전체 20장(OPENAI_DAILY_MAX)까지. PC(ai_photos.py)와 같은 규칙이에요.
// 요청: POST { "arr": "KIX" }  → 응답: { photos: [{ url, by, link, src }] } (오래 안 쓴 것부터). 키가 없으면 501 → 화면이 Pexels 사진을 써요.
import { createClient } from "npm:@supabase/supabase-js@2";
import DATA from "../_shared/ai_scenes.json" with { type: "json" };

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const BUCKET = "ai-photos";
const WANT = 5; // 영상 하나가 쓰는 배경 수
const env = (k: string, d = "") => (Deno.env.get(k) || d).trim();

type City = { city: string; country: string; scenes: string[] };
const CITIES = (DATA as any).cities as Record<string, City>;

function prompt(arr: string, n: number): string {
  const c = CITIES[arr], scenes = c.scenes, lights = (DATA as any).lights as string[];
  return String((DATA as any).prompt)
    .replace("{scene}", scenes[n % scenes.length]).replace("{city}", c.city).replace("{country}", c.country)
    .replace("{light}", lights[Math.floor(n / scenes.length) % lights.length]);
}

async function generate(key: string, text: string): Promise<Uint8Array> {
  const r = await fetch("https://api.openai.com/v1/images/generations", {
    method: "POST",
    headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
    body: JSON.stringify({
      model: env("OPENAI_IMAGE_MODEL", "gpt-image-2.6-flare"), prompt: text, n: 1,
      size: env("OPENAI_IMAGE_SIZE", "1024x1536"), quality: env("OPENAI_IMAGE_QUALITY", "medium"),
      output_format: "jpeg", output_compression: 88,
    }),
    signal: AbortSignal.timeout(110000),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const hint = ({ 401: "API 키를 확인하세요", 403: "이 키로 그 모델을 쓸 수 없어요", 429: "요청이 너무 많거나 크레딧이 없어요" } as Record<number, string>)[r.status] || "";
    throw new Error(`OpenAI ${r.status}` + [hint, String(j?.error?.message || "").slice(0, 160)].filter(Boolean).map((x) => " · " + x).join(""));
  }
  const b64 = j?.data?.[0]?.b64_json;
  if (!b64) throw new Error("OpenAI 응답에 그림이 없어요");
  return Uint8Array.from(atob(b64), (ch) => ch.charCodeAt(0));
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  const json = (code: number, obj: unknown) =>
    new Response(JSON.stringify(obj), { status: code, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
  if (env("OPENAI_GENERATE") !== "on") return json(501, { error: "AI 그림 만들기가 꺼져 있어요 (Supabase 함수 Secrets 의 OPENAI_GENERATE=on)" });
  const key = env("OPENAI_API_KEY");
  if (!key) return json(501, { error: "OpenAI 키가 없어요 (Supabase 함수 Secrets 의 OPENAI_API_KEY)" });
  try {
    const { arr: a } = await req.json().catch(() => ({ arr: "" }));
    const arr = String(a || "").toUpperCase();
    if (!/^[A-Z]{3}$/.test(arr) || !CITIES[arr]) return json(400, { error: "AI 배경을 만들 도시가 아니에요" });
    const sb = createClient(env("SUPABASE_URL"), env("SUPABASE_SERVICE_ROLE_KEY"));
    const st = sb.storage.from(BUCKET);
    let list = await st.list(arr, { limit: 200, sortBy: { column: "name", order: "desc" } });
    if (list.error && /not found/i.test(list.error.message)) { // 처음 한 번: 공개 버킷 만들기
      await sb.storage.createBucket(BUCKET, { public: true, fileSizeLimit: 5 * 1024 * 1024 });
      list = await st.list(arr, { limit: 200, sortBy: { column: "name", order: "desc" } });
    }
    if (list.error) throw new Error("Storage: " + list.error.message);
    let files = (list.data || []).map((f) => f.name).filter((n) => /^\d{8}_[0-9a-z]+_\d\.jpg$/.test(n));
    const today = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10), tag = today.replaceAll("-", ""); // 한국 날짜
    const poolMax = Number(env("OPENAI_POOL_MAX", "10")) || 10, per = Number(env("OPENAI_NEW_PER_VIDEO", "1"));
    let need = Math.max(0, Math.min(poolMax - files.length, Number.isFinite(per) ? per : 1, WANT));
    let err = "";
    if (need) {
      // 하루 전체 한도: usage.json {날짜: 장수}
      const u = await st.download("usage.json").then(async (r) => (r.data ? JSON.parse(await r.data.text()) : {})).catch(() => ({}));
      const used = Number(u?.[today] || 0), limit = Number(env("OPENAI_DAILY_MAX", "20")) || 20;
      need = Math.max(0, Math.min(need, limit - used));
      if (need) {
        const texts = Array.from({ length: need }, (_, i) => prompt(arr, files.length + i));
        const got = await Promise.allSettled(texts.map((t) => generate(key, t)));
        let ok = 0;
        for (let i = 0; i < got.length; i++) {
          const g = got[i];
          if (g.status !== "fulfilled") { err ||= (g.reason as Error).message; continue; }
          const name = `${tag}_${crypto.randomUUID().slice(0, 8)}_${i}.jpg`;
          const up = await st.upload(`${arr}/${name}`, g.value, { contentType: "image/jpeg", upsert: false });
          if (up.error) { err ||= "Storage: " + up.error.message; continue; }
          files.unshift(name); ok++;
        }
        await st.upload("usage.json", new Blob([JSON.stringify({ [today]: used + ok })], { type: "application/json" }), { upsert: true });
        if (err) console.log(`[AI 배경] ${arr} ${need - ok}장 실패: ${err}`);
      }
    }
    if (!files.length) return json(502, { error: err || "AI 배경을 만들지 못했어요" });
    // 오래 안 쓴 그림부터 (안 쓴 새 그림이 맨 앞). 앞의 다섯 장은 지금 쓴 것으로 적어 둬요
    const usedPath = `used/${arr}.json`;
    const used: Record<string, number> = await st.download(usedPath).then(async (r) => (r.data ? JSON.parse(await r.data.text()) : {})).catch(() => ({}));
    const order = [...files].sort((a, b) => (used[a] || 0) - (used[b] || 0) || (a < b ? 1 : a > b ? -1 : 0));
    const keep: Record<string, number> = {}, now = Date.now();
    for (const n of files) if (used[n]) keep[n] = used[n];
    for (const n of order.slice(0, WANT)) keep[n] = now;
    await st.upload(usedPath, new Blob([JSON.stringify(keep)], { type: "application/json" }), { upsert: true });
    const photos = order.map((n) => ({ url: st.getPublicUrl(`${arr}/${n}`).data.publicUrl, by: "OpenAI", link: "", src: "ai" }));
    return json(200, { photos });
  } catch (e) {
    return json(502, { error: (e as Error).message });
  }
});
