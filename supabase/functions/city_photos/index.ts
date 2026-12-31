// 쇼츠 배경 "내 사진" 보관함 — Supabase Edge Function
// 직접 만들어 저장한 도시별 사진을 Storage 의 공개 버킷 city-photos/<공항>/ 에 모아 두고, 영상마다 무작위로 골라 돌려써요(바로 전에 쓴 사진은 되도록 빼요).
// PC(city_photos.py)와 같은 보관함·같은 기록(used/<공항>.json)을 써요. 로그인한 사용자만 부를 수 있어요(Supabase 기본 JWT 검증).
// 요청 (POST):
//   { action: "list", arr: "KIX" }            → { photos: [{ url, src:"own" }], count }   (앞 5장을 지금 쓴 것으로 적어요)
//   { action: "counts" }                       → { cities: [{ arr, count }] }
//   { action: "browse", arr: "KIX" }          → { photos: [{ url, name }], count }  (보관함 화면용, 쓴 것으로 적지 않아요, 최근 올린 것부터)
//   { action: "upload", arr: "KIX", ext: "png" } → { path, token }  (화면이 이걸로 사진을 바로 올려요: storage.uploadToSignedUrl)
import { createClient } from "npm:@supabase/supabase-js@2";
import DATA from "../_shared/ai_scenes.json" with { type: "json" };

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const BUCKET = "city-photos", WANT = 5;
const SAME_CITY: Record<string, string> = { HND: "NRT", GMP: "ICN" }; // 같은 도시 공항은 사진을 같이 써요 (city_photos.py 와 같음)
const CODES = Object.keys((DATA as any).cities as Record<string, unknown>).filter((a) => !SAME_CITY[a]);
const EXT = /\.(jpe?g|png|webp)$/i;

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  const json = (code: number, obj: unknown) =>
    new Response(JSON.stringify(obj), { status: code, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
  try {
    const body = await req.json().catch(() => ({}));
    const action = String(body.action || "list"), a0 = String(body.arr || "").toUpperCase(), arr = SAME_CITY[a0] || a0;
    const sb = createClient(Deno.env.get("SUPABASE_URL") || "", Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "");
    const st = sb.storage.from(BUCKET);
    const names = async (a: string) => {
      const r = await st.list(a, { limit: 1000 });
      if (r.error) return [] as string[]; // 버킷이 아직 없으면 사진도 없어요
      return (r.data || []).map((f) => f.name).filter((n) => EXT.test(n)).map((n) => `${a}/${n}`);
    };
    if (action === "counts") {
      const cities = await Promise.all(CODES.map(async (a) => ({ arr: a, count: (await names(a)).length })));
      return json(200, { cities });
    }
    if (!CODES.includes(arr)) return json(400, { error: "모르는 공항이에요" });
    if (action === "browse") {
      const r = await st.list(arr, { limit: 1000, sortBy: { column: "created_at", order: "desc" } });
      const list = r.error ? [] : (r.data || []).map((f) => f.name).filter((n) => EXT.test(n));
      return json(200, { photos: list.map((n) => ({ url: st.getPublicUrl(`${arr}/${n}`).data.publicUrl, name: n })), count: list.length });
    }
    if (action === "upload") {
      const ext = String(body.ext || "jpg").toLowerCase().replace("jpeg", "jpg");
      if (!["jpg", "png", "webp"].includes(ext)) return json(400, { error: "jpg, png, webp 사진만 올릴 수 있어요" });
      const b = await sb.storage.getBucket(BUCKET);
      if (b.error) await sb.storage.createBucket(BUCKET, { public: true, fileSizeLimit: 10 * 1024 * 1024 });
      const path = `${arr}/phone_${Date.now().toString(36)}_${crypto.randomUUID().slice(0, 6)}.${ext}`;
      const r = await st.createSignedUploadUrl(path);
      if (r.error) return json(502, { error: "올릴 주소를 만들지 못했어요: " + r.error.message });
      return json(200, { path: r.data.path, token: r.data.token });
    }
    // list: 무작위 (안 쓴 것 먼저, 바로 전에 쓴 것은 뒤로)
    const files = await names(arr), usedPath = `used/${arr}.json`;
    const used: Record<string, number> = await st.download(usedPath).then(async (r) => (r.data ? JSON.parse(await r.data.text()) : {})).catch(() => ({}));
    // 무작위로 섞되, 안 쓴 사진을 먼저, 바로 전 영상에 쓴 사진은 맨 뒤로 (PC 의 city_photos.rotate 와 같은 규칙)
    const order = [...files];
    for (let i = order.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [order[i], order[j]] = [order[j], order[i]]; }
    const last = Math.max(0, ...order.map((n) => used[n] || 0));
    const rank = (n: string) => (!used[n] ? 0 : used[n] === last ? 2 : 1);
    order.sort((a, b) => rank(a) - rank(b));
    if (order.length) {
      const keep: Record<string, number> = {}, now = Date.now() / 1000;
      for (const n of files) if (used[n]) keep[n] = used[n];
      for (const n of order.slice(0, WANT)) keep[n] = now;
      await st.upload(usedPath, new Blob([JSON.stringify(keep)], { type: "application/json" }), { upsert: true });
    }
    return json(200, { photos: order.map((n) => ({ url: st.getPublicUrl(n).data.publicUrl, by: "", link: "", src: "own" })), count: order.length });
  } catch (e) {
    return json(502, { error: (e as Error).message });
  }
});
