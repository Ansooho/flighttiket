// 쇼츠를 인스타그램 릴스로 올리기 — Supabase Edge Function (폰 대시보드용)
// 폰 대시보드가 영상을 저장소의 공개 버킷 reels 에 올린 뒤 이 함수를 불러요. 로그인한 사용자만 부를 수 있어요(Supabase 기본 JWT 검증).
// 인스타그램 계정(토큰)은 표 instagram_accounts 에 있어요 (PC 에서 instagram_setup.bat 이 넣음, secret 키로만 읽힘).
// 요청: POST {action: "accounts"}                              -> {kr: {username} | null, jp: ...}
//       POST {action: "start", lang, path, caption}            -> {id}  (인스타그램이 영상을 받아 가기 시작)
//       POST {action: "check", lang, id, path}                 -> {wait: true} | {done: true, id, permalink, username}
// 인스타그램 처리가 끝나거나 실패하면 저장소의 영상을 지워요. 하루 넘게 남은 영상도 start 때 지워요.
// instagram_upload.py 와 같은 규칙이에요. 지금은 한국어 영상(kr)만 올려요.

const SB_URL = (Deno.env.get("SUPABASE_URL") || "").replace(/\/$/, "");
const SB_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";
const BUCKET = "reels", LANGS = ["kr"], VERSION = "v26.0";
const GRAPH: Record<string, string> = {
  facebook: `https://graph.facebook.com/${VERSION}`,
  instagram: `https://graph.instagram.com/${VERSION}`,
};
const NAME = /^[0-9a-f]{32}\.mp4$/;
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const json = (code: number, obj: unknown) =>
  new Response(JSON.stringify(obj), { status: code, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });

const sbHeaders = (extra: Record<string, string> = {}) => ({
  apikey: SB_KEY, ...(SB_KEY.startsWith("eyJ") ? { Authorization: "Bearer " + SB_KEY } : {}), ...extra,
});

type Acc = { lang: string; ig_id: string; username: string; token: string; host: string };
async function accounts(): Promise<Acc[]> {
  const r = await fetch(`${SB_URL}/rest/v1/instagram_accounts?select=lang,ig_id,username,token,host`, { headers: sbHeaders() });
  if (!r.ok) {
    const t = await r.text();
    if (r.status === 404 || t.includes("PGRST205")) throw new Error("Supabase 에 instagram_accounts 표가 아직 없어요 (README '인스타그램 릴스' SQL)");
    throw new Error(`인스타그램 계정을 읽지 못했어요 (${r.status})`);
  }
  return await r.json();
}
async function account(lang: string): Promise<Acc> {
  if (!LANGS.includes(lang)) throw new Error("이 영상은 인스타그램에 올리지 않아요 (지금은 한국어 영상만)");
  const a = (await accounts()).find((x) => x.lang === lang && x.ig_id && x.token);
  if (!a) throw new Error("인스타그램 계정이 아직 없어요. PC에서 instagram_setup.bat 을 한 번 실행해 주세요");
  return a;
}

async function drop(path: string) {
  if (!NAME.test(path)) return;
  try { await fetch(`${SB_URL}/storage/v1/object/${BUCKET}/${path}`, { method: "DELETE", headers: sbHeaders() }); } catch { /* 다음 sweep 이 지워요 */ }
}
async function sweep() { // 하루 넘게 남은 영상 (업로드가 중간에 끊긴 것)
  try {
    const r = await fetch(`${SB_URL}/storage/v1/object/list/${BUCKET}`, {
      method: "POST", headers: sbHeaders({ "Content-Type": "application/json" }), body: JSON.stringify({ prefix: "", limit: 100 }),
    });
    if (!r.ok) return;
    const old = Date.now() - 86400000;
    for (const it of await r.json()) if (NAME.test(it.name) && Date.parse(it.created_at) < old) await drop(it.name);
  } catch { /* */ }
}

// Graph API 오류를 알아듣기 쉬운 말로 (instagram_upload.py 의 why 와 같게)
function why(j: any): string {
  const e = (j && j.error) || {}, code = e.code, sub = e.error_subcode, text = e.error_user_msg || e.message || "이유 모름";
  if (code === 190) return "인스타그램 토큰이 만료됐거나 취소됐어요. Meta 앱에서 새 토큰을 받아 PC에서 instagram_setup.bat 으로 다시 넣어 주세요";
  if (code === 10 || (code >= 200 && code < 300)) return `인스타그램 게시 권한이 없어요 (토큰 구성에 instagram_content_publish 가 있어야 해요): ${text}`;
  if (sub === 2207042 || code === 9) return "인스타그램 하루 게시 한도에 걸렸어요 (24시간에 100개). 내일 다시 올려 주세요";
  if ([4, 17, 32, 613].includes(code)) return `인스타그램 요청이 너무 많아요. 잠시 뒤 다시 해 주세요 (${text})`;
  if (sub === 2207026) return "인스타그램이 영상 형식을 받지 않았어요 (MP4, H.264, AAC 여야 해요)";
  return "인스타그램 오류: " + text;
}
async function graph(a: Acc, method: "GET" | "POST", path: string, params: Record<string, string> = {}) {
  const base = GRAPH[a.host] || GRAPH.facebook, q = new URLSearchParams({ ...params, access_token: a.token });
  const r = method === "GET" ? await fetch(`${base}/${path}?${q}`) : await fetch(`${base}/${path}`, { method: "POST", body: q });
  const j = await r.json().catch(() => ({}));
  if (!r.ok || j.error) throw new Error(why(j));
  return j;
}

// 인스타그램에서 지금 아이디를 받아 온다 (아이디를 바꿔도 새 아이디가 보이게). 바뀌었으면 표도 고쳐 둔다.
async function freshName(a: Acc): Promise<string> {
  try {
    const name = String((await graph(a, "GET", a.ig_id, { fields: "username" })).username || "");
    if (name && name !== a.username) {
      await fetch(`${SB_URL}/rest/v1/instagram_accounts?lang=eq.${encodeURIComponent(a.lang)}`, {
        method: "PATCH", headers: sbHeaders({ "Content-Type": "application/json", Prefer: "return=minimal" }), body: JSON.stringify({ username: name }),
      });
    }
    return name || a.username || "";
  } catch { return a.username || ""; }
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json(405, { error: "POST 만 받아요" });
  if (!SB_URL || !SB_KEY) return json(500, { error: "함수 환경에 SUPABASE_URL 또는 SUPABASE_SERVICE_ROLE_KEY 가 없어요" });
  let b: any;
  try { b = await req.json(); } catch { return json(400, { error: "요청 형식이 올바르지 않아요" }); }
  const lang = String(b.lang || "kr"), path = String(b.path || "");
  try {
    if (b.action === "accounts") {
      const out: Record<string, unknown> = { kr: null, jp: null };
      for (const a of await accounts()) if (LANGS.includes(a.lang) && a.ig_id && a.token) out[a.lang] = { username: a.username || a.ig_id };
      return json(200, out);
    }
    if (b.action === "start") {
      if (!NAME.test(path)) return json(400, { error: "영상 파일 이름이 올바르지 않아요" });
      try {
        const a = await account(lang);
        await sweep();
        const c = await graph(a, "POST", `${a.ig_id}/media`, {
          media_type: "REELS", video_url: `${SB_URL}/storage/v1/object/public/${BUCKET}/${path}`,
          caption: String(b.caption || "").slice(0, 2200), share_to_feed: "true",
        });
        if (!c.id) throw new Error("인스타그램이 업로드 번호를 돌려주지 않았어요");
        return json(200, { id: String(c.id) });
      } catch (e) { await drop(path); throw e; }
    }
    if (b.action === "check") {
      const id = String(b.id || "");
      if (!/^\d{5,30}$/.test(id) || !NAME.test(path)) return json(400, { error: "업로드 번호가 올바르지 않아요" });
      const a = await account(lang);
      const st = await graph(a, "GET", id, { fields: "status_code,status" });
      if (st.status_code === "IN_PROGRESS") return json(200, { wait: true });
      await drop(path);
      if (st.status_code !== "FINISHED") throw new Error("인스타그램이 영상을 처리하지 못했어요: " + (st.status || st.status_code || "이유 모름"));
      const m = await graph(a, "POST", `${a.ig_id}/media_publish`, { creation_id: id });
      let permalink = "";
      try { permalink = (await graph(a, "GET", String(m.id), { fields: "permalink" })).permalink || ""; } catch { /* 링크만 못 받음 */ }
      return json(200, { done: true, id: String(m.id || ""), permalink, username: await freshName(a) });
    }
    return json(400, { error: "모르는 action 이에요" });
  } catch (e) {
    return json(400, { error: (e as Error).message });
  }
});
