// 쇼츠 배경용 여행지 사진 검색 — Supabase Edge Function
// 함수 Secrets 의 PEXELS_API_KEY 로 Pexels 세로 사진을 찾아요. 키는 브라우저로 나가지 않아요.
// 로그인한 사용자만 부를 수 있어요(Supabase 기본 JWT 검증).
// 요청: POST { "q": "Osaka Dotonbori" }  → 응답: { photos: [{ url, by, link }] }

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  const json = (code: number, obj: unknown) =>
    new Response(JSON.stringify(obj), { status: code, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
  const key = (Deno.env.get("PEXELS_API_KEY") || "").trim();
  if (!key) return json(501, { error: "Pexels 키가 없어요 (Supabase 함수 Secrets 의 PEXELS_API_KEY)" });
  try {
    const { q } = await req.json().catch(() => ({ q: "" }));
    const query = String(q || "").replace(/[^\p{L}\p{N}\s-]/gu, " ").replace(/\s+/g, " ").trim().slice(0, 60);
    if (!query) return json(400, { error: "검색어가 비어 있어요" });
    const r = await fetch("https://api.pexels.com/v1/search?" + new URLSearchParams({ query, orientation: "portrait", per_page: "30" }), {
      headers: { Authorization: key }, signal: AbortSignal.timeout(15000),
    });
    if (!r.ok) return json(502, { error: `Pexels ${r.status}` + (r.status === 401 ? " · API 키를 확인하세요" : r.status === 429 ? " · 요청이 너무 많아요" : "") });
    const j = await r.json();
    const photos = (j.photos || []).filter((p: any) => p?.src?.original).map((p: any) => ({
      url: p.src.original + "?auto=compress&cs=tinysrgb&fit=crop&w=1080&h=1920", by: p.photographer || "", link: p.url || "",
    }));
    return json(200, { photos });
  } catch (e) {
    return json(502, { error: (e as Error).message });
  }
});
