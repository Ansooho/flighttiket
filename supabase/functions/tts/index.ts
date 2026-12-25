// 나레이션 음성(TTS) — Supabase Edge Function
// 1) 함수 Secrets 에 ELEVENLABS_API_KEY 가 있으면 ElevenLabs 음성 + 글자별 시간(자막용)을 JSON 으로 돌려줘요.
// 2) 없거나 실패하면 PC의 flight_ui.py 와 같은 Microsoft Edge "소리내어 읽기" 음성(ko-KR-SunHiNeural)을 만들어요.
// 로그인한 사용자만 부를 수 있어요(Supabase 기본 JWT 검증).
// 요청: POST { "text": "...", "voice": "" | "edge:ko-KR-InJoonNeural" | "xi:ElevenLabs목소리ID" }  (voice 는 영상 창에서 고른 목소리)
// 응답: application/json {engine, audio_base64, alignment, voice}  또는  audio/mpeg (실제로 쓴 목소리는 X-TTS-Voice, 대신 쓴 이유는 X-TTS-Note 헤더)

const TOKEN = "6A5AA1D4EAFF4E9FB37E23D68491D6F4";
const CHROMIUM = "143.0.3650.75";
const MAJOR = CHROMIUM.split(".")[0];
const EDGE_VOICE = "ko-KR-SunHiNeural"; // 기본 무료 음성
// 대신 읽을 무료 목소리: 한글 없이 가나·한자가 있으면 일본어 (flight_ui.py 의 edge_default 와 같게)
const edgeDefault = (t: string) => /[ぁ-ヿ一-鿿]/.test(t) && !/[가-힣]/.test(t) ? "ja-JP-NanamiNeural" : EDGE_VOICE;
const edgeName = (v: string) => { const m = /^([a-z]{2,3}-[A-Z]{2})-([A-Za-z]+Neural)$/.exec(v); return `Microsoft Server Speech Text to Speech Voice (${m![1]}, ${m![2]})`; };
// 고른 목소리 → ["", ""] 기본 / ["edge", 이름] / ["xi", ID]. 모양이 이상하면 기본으로 (SSML·주소에 들어가는 값이라 엄격하게)
function parseVoice(v: unknown): [string, string] {
  const s = String(v || "").trim();
  let m = /^edge:([a-z]{2,3}-[A-Z]{2}-[A-Za-z]+Neural)$/.exec(s); if (m) return ["edge", m[1]];
  m = /^xi:([A-Za-z0-9]{10,40})$/.exec(s); if (m) return ["xi", m[1]];
  return ["", ""];
}
const RATE = "+8%";
const HOST = Deno.env.get("TTS_HOST") || "speech.platform.bing.com";
const PATH = "/consumer/speech/synthesize/readaloud/edge/v1";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Expose-Headers": "X-TTS-Note, X-TTS-Voice",
};

// ---- ElevenLabs (선택) ----
const XI_KEY = (Deno.env.get("ELEVENLABS_API_KEY") || "").trim();
const XI_VOICE = (Deno.env.get("ELEVENLABS_VOICE_ID") || "ZYyPb36rFIFpnxQWM6MO").trim(); // 기본: 'Min-woo' (유료 요금제 필요)
const XI_MODEL = (Deno.env.get("ELEVENLABS_MODEL") || "eleven_multilingual_v2").trim();
const XI_SPEED = Number(Deno.env.get("ELEVENLABS_SPEED") || "1.05");
async function eleven(text: string, voice = XI_VOICE) {
  const r = await fetch(`https://api.elevenlabs.io/v1/text-to-speech/${encodeURIComponent(voice)}/with-timestamps?output_format=mp3_44100_128`, {
    method: "POST",
    headers: { "xi-api-key": XI_KEY, "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({
      text, model_id: XI_MODEL,
      voice_settings: { stability: 0.5, similarity_boost: 0.8, style: 0, use_speaker_boost: true, speed: XI_SPEED },
    }),
    signal: AbortSignal.timeout(50000),
  });
  if (!r.ok) {
    let m = "";
    try { const j = await r.json(); const d = j.detail ?? j; m = typeof d === "string" ? d : d.message || d.status || JSON.stringify(d); } catch { /* */ }
    const hint = ({ 401: "API 키를 확인하세요", 402: "요금제 한도를 넘었어요", 429: "요청이 너무 많아요" } as Record<number, string>)[r.status] || "";
    throw new Error(`ElevenLabs ${r.status} ${[hint, m.slice(0, 160)].filter(Boolean).join(" · ")}`.trim());
  }
  const j = await r.json();
  if (!j.audio_base64) throw new Error("ElevenLabs 응답에 음성이 없어요");
  return { engine: "elevenlabs", audio_base64: j.audio_base64, alignment: j.alignment ?? null, voice: "xi:" + voice };
}

const uuid = () => crypto.randomUUID().replaceAll("-", "");

// ---- Sec-MS-GEC v2 토큰: edge-tts(파이썬) 7.4.2 의 drm.py 를 그대로 옮긴 것 (BigInt) ----
const M = 0xFFFFFFFFn;
const SHA_INIT = [0x6A09E667n,0xBB67AE85n,0x3C6EF372n,0xA54FF53An,0x510E527Fn,0x9B05688Cn,0x1F83D9ABn,0x5BE0CD19n];
const SHA_STATE = [0xFD9FBEA2n,0x91243CE7n,0xBE499094n,0xCD2E1E0An,0x6C006F49n,0x04BD35ABn,0xFEB0A7E4n,0x03EFFBD2n];
const SHA_SCHED = [0xEB24BF9En,0x1558691Fn,0xA0C09EE2n,0x0CFA32BAn,0xA622EE8Cn,0xD1DD9491n,0xC0DD25A0n,0xF9E70AB6n,0xF0C31573n,0x7058CE4En,0x7188E606n,0x00E5AB33n,0xD258B060n,0x72766564n];
const K = [0x428A2F98,0x71374491,0xB5C0FBCF,0xE9B5DBA5,0x3956C25B,0x59F111F1,0x923F82A4,0xAB1C5ED5,0xD807AA98,0x12835B01,0x243185BE,0x550C7DC3,0x72BE5D74,0x80DEB1FE,0x9BDC06A7,0xC19BF174,0xE49B69C1,0xEFBE4786,0x0FC19DC6,0x240CA1CC,0x2DE92C6F,0x4A7484AA,0x5CB0A9DC,0x76F988DA,0x983E5152,0xA831C66D,0xB00327C8,0xBF597FC7,0xC6E00BF3,0xD5A79147,0x06CA6351,0x14292967,0x27B70A85,0x2E1B2138,0x4D2C6DFC,0x53380D13,0x650A7354,0x766A0ABB,0x81C2C92E,0x92722C85,0xA2BFE8A1,0xA81A664B,0xC24B8B70,0xC76C51A3,0xD192E819,0xD6990624,0xF40E3585,0x106AA070,0x19A4C116,0x1E376C08,0x2748774C,0x34B0BCB5,0x391C0CB3,0x4ED8AA4A,0x5B9CCA4F,0x682E6FF3,0x748F82EE,0x78A5636F,0x84C87814,0x8CC70208,0x90BEFFFA,0xA4506CEB,0xBEF9A3F7,0xC67178F2].map(BigInt);
const ADJ = 0xC9DC06A7n;
const KB = [...K.slice(0, 14), ADJ, ...K.slice(15)];
const S0ADJ = 0x059C0B80n, S1ADJ = 0x000B92C0n;
const CS = [[0xE82E91B1,0xB32700D0],[0x44DE24C6,0x88DFF51D],[0x3BEB65BC,0x29514038],[0xC89C5933,0xB328CBDF],[0x8D1EC211,0xD405B4D5],[0x314EF5D5,0x26E55F3C],[0xE92491B1,0x607801C6],[0xF0A5B9D5,0x82B2C1FB],[0x06064CF3,0xFA51A3DA],[0xDA79FA60,0x207CC464],[0xBED20560,0x3C3C74F3],[0x89F9C9F8,0xD2D14B61],[0x35FA38C6,0xBB04A2C1],[0xCB49E3C6,0xC5626167]].map(([a, b]) => [BigInt(a), BigInt(b)]);
const CSF = 0x82893933n, CSA0 = 0xF2F90B1An, CSA1 = 0x0B1A0000n;
const rol16 = (v: bigint) => { v &= M; return ((v << 16n) | (v >> 16n)) & M; };
const sig0 = (v: bigint) => ((v >> 7n) ^ (v << 25n) ^ (v >> 18n) ^ (v << 14n) ^ (v >> 3n)) & M;
const sig1 = (v: bigint) => ((v >> 17n) ^ (v << 15n) ^ (v >> 19n) ^ (v << 13n) ^ (v >> 10n)) & M;
const rot = (x: bigint) => x * 0x100000001n;
function rounds(state: bigint[], w: bigint[], first = 0): bigint[] {
  let [a, b, c, d, e, f, g, h] = state;
  const k = first === 14 ? KB : K;
  for (let i = first; i < 64; i++) {
    const re = rot(e), ra = rot(a);
    const t1 = h + ((re >> 6n) ^ (re >> 11n) ^ (re >> 25n)) + (g ^ (e & (f ^ g))) + k[i] + w[i];
    const t2 = ((ra >> 2n) ^ (ra >> 13n) ^ (ra >> 22n)) + ((a & b) | (c & (a | b)));
    [a, b, c, d, e, f, g, h] = [(t1 + t2) & M, a, b, c, (d + t1) & M, e, f, g];
  }
  return [a, b, c, d, e, f, g, h];
}
function expand(w: bigint[], first = 16) {
  for (let i = first; i < 64; i++) {
    const x = w[i - 2], y = w[i - 15];
    const s1 = (x >> 17n) ^ (x << 15n) ^ (x >> 19n) ^ (x << 13n) ^ (x >> 10n);
    const s0 = (y >> 7n) ^ (y << 25n) ^ (y >> 18n) ^ (y << 14n) ^ (y >> 3n);
    w.push((s1 + w[i - 7] + s0 + w[i - 16]) & M);
  }
}
const be = (bytes: number[]) => bytes.reduce((n, x) => (n << 8n) | BigInt(x), 0n);
function shaInit(d: number[]): bigint[] {
  const w = [...Array(14).fill(0n), be(d.slice(0, 3)), be(d.slice(3, 7))];
  for (let i = 16; i < 30; i++) {
    let v = SHA_SCHED[i - 16];
    if (i - 2 >= 14) v += i === 16 ? (sig1(w[i - 2]) ^ S1ADJ) : sig1(w[i - 2]);
    if (i - 7 >= 14) v += w[i - 7];
    if (i - 15 >= 14) v += i === 29 ? (sig0(w[i - 15]) ^ S0ADJ) : sig0(w[i - 15]);
    w.push(v & M);
  }
  w.push((sig1(w[28]) + w[23] + sig0(w[15]) + w[14] + ADJ - K[14]) & M);
  expand(w, 31);
  const r = rounds(SHA_STATE, w, 14);
  return SHA_INIT.map((x, i) => (x + r[i]) & M);
}
function shaDigest(d: number[]): number[] {
  const len = 57 + d.length;
  const padLen = (((55 - len) % 64) + 64) % 64;
  const p = [...d.slice(7), 0x80, ...Array(padLen).fill(0)];
  let bits = BigInt(len * 8); const lb: number[] = []; for (let i = 0; i < 8; i++) { lb.unshift(Number(bits & 0xFFn)); bits >>= 8n; }
  p.push(...lb);
  let st = shaInit(d);
  for (let o = 0; o < p.length; o += 64) {
    const w: bigint[] = []; for (let i = 0; i < 16; i++) w.push(be(p.slice(o + i * 4, o + i * 4 + 4)));
    expand(w);
    const r = rounds(st, w);
    st = st.map((x, i) => (x + r[i]) & M);
  }
  const out: number[] = []; for (const x of st) for (let s = 24n; s >= 0n; s -= 8n) out.push(Number((x >> s) & 0xFFn));
  return out;
}
const le32 = (b: number[], o: number) => BigInt(b[o]) | (BigInt(b[o + 1]) << 8n) | (BigInt(b[o + 2]) << 16n) | (BigInt(b[o + 3]) << 24n);
function cs64(d: number[], dig: number[]): bigint[] {
  let ka = le32(dig, 0) | 1n, kb = le32(dig, 4) | 1n;
  const fac = [(ka * CSF) & M, (kb * CSF) & M];
  const terms = CS.map(([c], i) => (c * fac[i % 2]) & M), offs = CS.map(([, o]) => o);
  const data = [0, ...d]; while (data.length % 4) data.push(0);
  const words: bigint[] = []; for (let i = 0; i < data.length; i += 4) words.push(le32(data, i)); if (words.length % 2) words.push(0n);
  words.forEach((w, i) => {
    let t = w * (i % 2 === 0 ? ka : kb), o = rol16(w) * (i % 2 === 0 ? 0xEF0569FBn : 0xC31713DBn);
    if (i === 0) { t += CSA0 * fac[0]; o += CSA1; }
    terms.push(t & M); offs.push(o & M);
  });
  let sa = 0n, sl = 0n, st = 0n, acc = 0n;
  for (let i = 0; i < terms.length; i += 2) {
    const x = terms[i], y = terms[i + 1];
    let t = rol16((offs[i] + x) & M), q = (t * 0x76F50F34n) & M;
    sa += (rol16(q) * 0xC3EFEA97n + q) & M;
    t = rol16((offs[i + 1] + y) & M); q = (t * 0x1881CE3Cn) & M;
    sl = (rol16(q) * 0x35BD1EC9n + q) & M;
    sa = (sa + sl) & M;
    st = (st * ka + x) & M;
    st = (rol16(st) * 0xCF98B111n) & M; st = (rol16(st) * 0x87085B9Fn) & M;
    st = (rol16(st) * 0x12CEB96Dn) & M; st = (rol16(st) * 0x257E1D83n) & M;
    acc += st;
    t = (st * kb + y) & M; t = (rol16(t) * 0xA27416F5n) & M; t = (rol16(t) * 0xD38396FFn) & M;
    st = (rol16((rol16(t) * 0x7C932B89n) & M) * 0xBFA49F69n) & M;
    acc = (acc + st) & M;
  }
  return [sl ^ st, sa ^ acc];
}
const hexU = (bytes: number[]) => bytes.map((x) => x.toString(16).padStart(2, "0")).join("").toUpperCase();
const lebytes = (v: bigint) => [0, 8, 16, 24].map((s) => Number((v >> BigInt(s)) & 0xFFn));
function secMsGecV2(unix: number, token: string): string {
  let t = Math.floor(unix) + 11644473600; t -= t % 300;
  const d = [...new TextEncoder().encode(`${BigInt(t) * 10000000n}${token}`)];
  const dig = shaDigest(d), [c0, c1] = cs64(d, dig);
  return `${hexU([...lebytes(c0), ...lebytes(c1)])}-${hexU(dig)}`;
}

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" }[c]!));
const stamp = () => {
  const d = new Date(), p = (n: number) => String(n).padStart(2, "0");
  const D = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d.getUTCDay()];
  const Mo = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.getUTCMonth()];
  return `${D} ${Mo} ${p(d.getUTCDate())} ${d.getUTCFullYear()} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())} GMT+0000 (Coordinated Universal Time)`;
};

let skew = 0; // 서버 시계와의 차이(초). 403 이면 응답의 Date 로 맞추고 한 번 더 시도해요(edge-tts 와 같은 방식).
class Rejected extends Error { constructor(msg: string, public date: string | null) { super(msg); } }

async function synth(text: string, voice = EDGE_VOICE): Promise<Uint8Array> {
  try { return await synthOnce(text, voice); }
  catch (e) {
    if (!(e instanceof Rejected) || !e.date) throw e;
    const server = Date.parse(e.date) / 1000;
    if (!Number.isFinite(server)) throw e;
    skew += server - (Date.now() / 1000 + skew);
    return await synthOnce(text, voice);
  }
}

// ---- 아주 작은 WebSocket 클라이언트 (TLS 소켓 위에서 직접) ----
// 런타임의 WebSocket 은 Origin 같은 헤더를 못 넣어서, 핸드셰이크를 직접 보냅니다.
type Conn = Deno.Conn;
const enc = new TextEncoder(), dec = new TextDecoder();

async function open(): Promise<Conn> {
  const proxy = Deno.env.get("TTS_TEST_PROXY"); // 로컬 테스트용 (http://host:port)
  if (!proxy) return await Deno.connectTls({ hostname: HOST, port: 443 });
  const u = new URL(proxy);
  const raw = await Deno.connect({ hostname: u.hostname, port: Number(u.port) });
  await writeAll(raw, enc.encode(`CONNECT ${HOST}:443 HTTP/1.1\r\nHost: ${HOST}:443\r\n\r\n`));
  const r = new Reader(raw); const head = await r.until("\r\n\r\n");
  if (!/^HTTP\/1\.[01] 200/.test(head)) throw new Error("proxy: " + head.split("\r\n")[0]);
  const ca = Deno.env.get("TTS_TEST_CA");
  return await Deno.startTls(raw as Deno.TcpConn, { hostname: HOST, caCerts: ca ? [Deno.readTextFileSync(ca)] : undefined });
}
async function writeAll(c: Conn, b: Uint8Array) { let o = 0; while (o < b.length) o += await c.write(b.subarray(o)); }

class Reader {
  buf = new Uint8Array(0);
  constructor(private c: Conn) {}
  async fill(): Promise<boolean> {
    const chunk = new Uint8Array(65536); const n = await this.c.read(chunk);
    if (n === null) return false;
    const nb = new Uint8Array(this.buf.length + n); nb.set(this.buf); nb.set(chunk.subarray(0, n), this.buf.length); this.buf = nb; return true;
  }
  async take(n: number): Promise<Uint8Array> {
    while (this.buf.length < n) if (!(await this.fill())) throw new Error("연결이 끊겼어요");
    const out = this.buf.slice(0, n); this.buf = this.buf.slice(n); return out;
  }
  async until(sep: string): Promise<string> {
    for (;;) {
      const i = dec.decode(this.buf).indexOf(sep);
      if (i >= 0) { const h = enc.encode(dec.decode(this.buf).slice(0, i + sep.length)); this.buf = this.buf.slice(h.length); return dec.decode(h); }
      if (!(await this.fill())) throw new Error("연결이 끊겼어요");
    }
  }
}
function frame(op: number, payload: Uint8Array): Uint8Array {
  const n = payload.length, mask = crypto.getRandomValues(new Uint8Array(4));
  const hl = n < 126 ? 2 : n < 65536 ? 4 : 10, f = new Uint8Array(hl + 4 + n);
  f[0] = 0x80 | op;
  if (n < 126) f[1] = 0x80 | n;
  else if (n < 65536) { f[1] = 0x80 | 126; f[2] = n >> 8; f[3] = n & 255; }
  else { f[1] = 0x80 | 127; new DataView(f.buffer).setBigUint64(2, BigInt(n)); }
  f.set(mask, hl); for (let i = 0; i < n; i++) f[hl + 4 + i] = payload[i] ^ mask[i & 3];
  return f;
}
async function readFrame(r: Reader): Promise<{ op: number; fin: boolean; data: Uint8Array }> {
  const h = await r.take(2); let n = h[1] & 0x7f;
  if (n === 126) { const e = await r.take(2); n = (e[0] << 8) | e[1]; }
  else if (n === 127) { const e = await r.take(8); n = Number(new DataView(e.buffer).getBigUint64(0)); }
  const m = h[1] & 0x80 ? await r.take(4) : null; const data = await r.take(n);
  if (m) for (let i = 0; i < n; i++) data[i] ^= m[i & 3];
  return { op: h[0] & 0x0f, fin: !!(h[0] & 0x80), data };
}

async function synthOnce(text: string, voice: string): Promise<Uint8Array> {
  const q = `?TrustedClientToken=${TOKEN}&ConnectionId=${uuid()}&Sec-MS-GEC=${secMsGecV2(Date.now() / 1000 + skew, TOKEN)}&Sec-MS-GEC-Version=2-${CHROMIUM}`;
  const key = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(16))));
  const conn = await open();
  const timer = setTimeout(() => { try { conn.close(); } catch { /* */ } }, 25000);
  try {
    await writeAll(conn, enc.encode([
      `GET ${PATH}${q} HTTP/1.1`, `Host: ${HOST}`, "Upgrade: websocket", "Connection: Upgrade",
      `Sec-WebSocket-Key: ${key}`, "Sec-WebSocket-Version: 13",
      "Pragma: no-cache", "Cache-Control: no-cache", "Origin: chrome-extension://jdiccldimpdaibmpdkjnbmckianbfold",
      `User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/${MAJOR}.0.0.0 Safari/537.36 Edg/${MAJOR}.0.0.0`,
      "Accept-Encoding: gzip, deflate, br, zstd", "Accept-Language: en-US,en;q=0.9", `Cookie: muid=${uuid().toUpperCase()};`,
      "", ""].join("\r\n")));
    const r = new Reader(conn);
    const head = await r.until("\r\n\r\n");
    const status = Number(head.split(" ")[1]);
    if (status !== 101) {
      const date = (/^date:\s*(.+)$/im.exec(head) || [])[1]?.trim() ?? null;
      let body = ""; try { body = dec.decode(r.buf).slice(0, 200); } catch { /* */ }
      throw new Rejected(`TTS 서버 거절 (HTTP ${status}) ${body}`.trim(), date);
    }
    await writeAll(conn, frame(1, enc.encode(`X-Timestamp:${stamp()}\r\nContent-Type:application/json; charset=utf-8\r\nPath:speech.config\r\n\r\n` +
      `{"context":{"synthesis":{"audio":{"metadataoptions":{"sentenceBoundaryEnabled":"false","wordBoundaryEnabled":"false"},"outputFormat":"audio-24khz-48kbitrate-mono-mp3"}}}}\r\n`)));
    await writeAll(conn, frame(1, enc.encode(`X-RequestId:${uuid()}\r\nContent-Type:application/ssml+xml\r\nX-Timestamp:${stamp()}Z\r\nPath:ssml\r\n\r\n` +
      `<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'><voice name='${edgeName(voice)}'>` +
      `<prosody pitch='+0Hz' rate='${RATE}' volume='+0%'>${esc(text)}</prosody></voice></speak>`)));
    const parts: Uint8Array[] = []; let msgOp = 0, msg: Uint8Array[] = [];
    for (;;) {
      const f = await readFrame(r);
      if (f.op === 8) throw new Error("TTS 연결이 닫혔어요");
      if (f.op === 9) { await writeAll(conn, frame(10, f.data)); continue; }
      if (f.op === 10) continue;
      if (f.op !== 0) { msgOp = f.op; msg = []; }
      msg.push(f.data);
      if (!f.fin) continue;
      const b = new Uint8Array(msg.reduce((n, p) => n + p.length, 0)); let o = 0; for (const p of msg) { b.set(p, o); o += p.length; }
      if (msgOp === 1) {
        if (dec.decode(b).includes("Path:turn.end")) break;
      } else if (msgOp === 2 && b.length >= 2) {
        const hl = (b[0] << 8) | b[1];
        if (dec.decode(b.subarray(0, hl)).includes("Path:audio")) parts.push(b.slice(hl + 2));
      }
    }
    try { await writeAll(conn, frame(8, new Uint8Array([3, 232]))); } catch { /* */ }
    const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0)); let o = 0; for (const p of parts) { out.set(p, o); o += p.length; }
    if (!out.length) throw new Error("음성 데이터가 없어요");
    return out;
  } catch (e) {
    if (e instanceof Deno.errors.BadResource || e instanceof Deno.errors.Interrupted) throw new Error("TTS 시간 초과");
    throw e;
  } finally { clearTimeout(timer); try { conn.close(); } catch { /* */ } }
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  const json = (code: number, obj: unknown) =>
    new Response(JSON.stringify(obj), { status: code, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
  try {
    const { text, voice } = await req.json().catch(() => ({ text: "", voice: "" }));
    const t = String(text || "").trim().slice(0, 300);
    if (!t) return json(400, { error: "text 가 비어 있어요" });
    const [kind, val] = parseVoice(voice);
    let note = "";
    if (kind === "xi" && !XI_KEY) note = "ElevenLabs 키가 없어서 기본 무료 음성으로 만들었어요";
    else if (kind !== "edge" && XI_KEY) {
      try { return json(200, await eleven(t, kind === "xi" ? val : XI_VOICE)); }
      catch (e) { note = `ElevenLabs 실패해서 기본 음성 사용 (${(e as Error).message.slice(0, 150)})`; }
    }
    const edge = kind === "edge" ? val : edgeDefault(t);
    const audio = await synth(t, edge);
    const h: Record<string, string> = { ...CORS, "Content-Type": "audio/mpeg", "Cache-Control": "no-store", "X-TTS-Voice": "edge:" + edge };
    if (note) h["X-TTS-Note"] = encodeURIComponent(note);
    return new Response(audio, { headers: h });
  } catch (e) {
    return json(502, { error: (e as Error).message });
  }
});
