#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
쇼츠 영상을 인스타그램 릴스로도 올립니다 (Instagram API, Meta).

- 지금은 한국어 영상(한국 출발 일본행)만 올립니다. 일본어 영상(한국행)은 인스타그램에 올리지 않아요.
- 처음 한 번: instagram_setup.bat (= python instagram_upload.py --setup) 으로 Meta 앱에서 받은 토큰을 붙여 넣으면
  instagram_config.json 에 저장되고(git 에 안 올라감), Supabase 를 쓰면 표 instagram_accounts 에도 올려서
  폰 대시보드(Supabase Edge Function "instagram")도 같은 계정으로 올릴 수 있어요. 자세한 준비는 README 의 "인스타그램 릴스".
- 인스타그램은 영상을 "누구나 받을 수 있는 주소"에서 직접 받아 가요. 그래서 영상을 Supabase 저장소의 공개 버킷 reels 에
  잠깐 올려 두고, 인스타그램이 처리를 끝내면 바로 지웁니다(남은 파일은 하루 뒤에 지워요).
- 이 파일을 부르는 곳: auto_shorts.py (새벽 자동 업로드, auto_shorts_now.bat), flight_ui.py (PC 검색 화면의 동영상 만들기).

사용법 (저장소 폴더에서):
    python instagram_upload.py --setup     # 토큰 넣기 (instagram_setup.bat 이 부름)
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import shorts_log  # noqa: E402  Supabase 주소·키 읽기를 같이 써요

CONFIG = HERE / "instagram_config.json"  # {"kr": {"ig_id", "username", "token", "host", "saved_at"}} (git 에 안 올라감)
TABLE = "instagram_accounts"              # Supabase 표: 폰 대시보드의 Edge Function 이 읽어요 (secret 키로만 읽힘)
BUCKET = "reels"                          # Supabase 저장소 공개 버킷: 인스타그램이 영상을 받아 가는 곳
LANGS = ("kr",)                           # 인스타그램에 올리는 언어. 지금은 한국어 영상만
SETUP_BAT = "instagram_setup.bat"
VERSION = "v26.0"
GRAPH = {  # 새로 만든 Meta 앱은 graph.facebook.com (Unified Login). 예전 "인스타그램 로그인" 앱의 토큰(IG...)은 graph.instagram.com
    "facebook": f"https://graph.facebook.com/{VERSION}",
    "instagram": f"https://graph.instagram.com/{VERSION}",
}
WAIT_SEC = 600   # 인스타그램이 영상을 처리할 때까지 기다리는 최대 시간
EVERY_SEC = 10   # 처리 상태를 묻는 간격
MAX_CAPTION = 2200
MAX_TAGS = 30
_NAME = re.compile(r"[0-9a-f]{32}\.mp4")


class InstaError(Exception):
    pass


def say_default(msg: str):
    print(msg, flush=True)


# ---------- 계정 ----------

def _read_local() -> dict:
    try:
        v = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def _valid(acc) -> bool:
    return isinstance(acc, dict) and bool(str(acc.get("ig_id") or "").strip()) and bool(str(acc.get("token") or "").strip())


def account(lang: str = "kr"):
    """그 언어 영상을 올릴 인스타그램 계정 {"ig_id", "username", "token", "host"} 또는 None.
    지금은 한국어(kr)만 올려요."""
    if lang not in LANGS:
        return None
    acc = _read_local().get(lang)
    return acc if _valid(acc) else None


def save_account(lang: str, acc: dict) -> None:
    data = _read_local()
    data[lang] = acc
    tmp = CONFIG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONFIG)


def push_account(session, lang: str, acc: dict) -> str:
    """Supabase 표 instagram_accounts 에도 올린다 (폰 대시보드용). 실패하면 이유를, 잘 되면 "" 를 돌려준다."""
    cfg = shorts_log._config()
    if not cfg:
        return "supabase_config.json 이 없어서 폰 대시보드에는 올리지 못했어요 (PC 에서만 올려요)."
    url, key = cfg
    row = {"lang": lang, "ig_id": acc["ig_id"], "username": acc.get("username") or "", "token": acc["token"],
           "host": acc.get("host") or "facebook", "saved_at": acc.get("saved_at") or datetime.now(timezone.utc).isoformat()}
    try:
        r = session.post(f"{url}/rest/v1/{TABLE}?on_conflict=lang", data=json.dumps([row]), timeout=15,
                         headers=shorts_log._headers(key, {"Prefer": "resolution=merge-duplicates,return=minimal"}))
    except Exception as e:
        return f"Supabase 에 연결하지 못했어요: {e}"
    if r.status_code in (200, 201, 204):
        return ""
    body = (r.text or "")[:200]
    if r.status_code == 404 or "PGRST205" in body or "does not exist" in body:
        return "Supabase 에 instagram_accounts 표가 아직 없어요. README '인스타그램 릴스'의 SQL 을 실행한 뒤 다시 해 주세요."
    return f"Supabase 표에 저장하지 못했어요 ({r.status_code}) {body[:120]}"


# ---------- 설명글 ----------

AD_MARKS = ("유료 광고 포함", "【PR】")  # 광고 표기 줄의 시작 (ui/shorts.js 의 hotelOf, AD_MARKS 와 같게)


def caption_of(meta: dict) -> str:
    """유튜브 제목·설명으로 릴스 설명글을 만든다 (#Shorts 는 빼고, 해시태그 30개·2,200자까지)."""
    sn = (meta or {}).get("snippet") or {}
    strip = lambda s: re.sub(r"\s*#Shorts\b", "", str(s or ""), flags=re.I).strip()  # noqa: E731
    title, desc = strip(sn.get("title")), strip(sn.get("description"))
    # 숙소 제휴 링크가 든 설명은 첫 줄이 광고 표기예요 (ui/shorts.js 의 hotelOf). 릴스에서도 맨 앞에 보이게 제목보다 먼저.
    if desc.startswith(AD_MARKS):
        ad, _, desc = desc.partition("\n")
        text = "\n\n".join(t for t in (ad.strip(), title, desc.strip()) if t)
    else:
        text = "\n\n".join(t for t in (title, desc) if t)
    n = 0

    def tag(m):
        nonlocal n
        n += 1
        return m.group(0) if n <= MAX_TAGS else ""

    text = re.sub(r"#[^\s#]+", tag, text)
    return text if len(text) <= MAX_CAPTION else text[: MAX_CAPTION - 1] + "…"


# ---------- 영상 준비 ----------

def prepare(video: bytes, mime: str = "video/mp4", ffmpeg: str = None) -> bytes:
    """인스타그램이 받는 모양(MP4, H.264, AAC, 30fps 고정)으로. ffmpeg 가 있으면 다시 묶고, 없으면 MP4 는 그대로 보내요."""
    ffmpeg = shutil.which("ffmpeg") if ffmpeg is None else ffmpeg
    is_mp4 = "mp4" in (mime or "") or video[4:8] == b"ftyp"
    if not ffmpeg:
        if not is_mp4:
            raise InstaError("영상이 WebM 이라 인스타그램에 올릴 수 없어요 (MP4 만 받아요). 크롬을 최신으로 올리거나 ffmpeg 를 설치해 주세요")
        return video
    d = Path(tempfile.mkdtemp(prefix="flighttiket-ig-"))
    try:
        src, out = d / ("in.mp4" if is_mp4 else "in.webm"), d / "out.mp4"
        src.write_bytes(video)
        p = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(src), "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-movflags", "+faststart", str(out)],
                           capture_output=True, timeout=600)
        if p.returncode or not out.exists():
            if is_mp4:
                return video  # 다시 묶기에 실패하면 원본으로 시도해요
            raise InstaError("WebM 영상을 MP4 로 바꾸지 못했어요: " + p.stderr.decode("utf-8", "replace")[-200:])
        return out.read_bytes()
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------- Supabase 저장소 (인스타그램이 받아 갈 곳) ----------

def _storage():
    cfg = shorts_log._config()
    if not cfg:
        raise InstaError("인스타그램은 영상을 인터넷 주소에서 받아 가서, Supabase 설정(supabase_config.json)이 있어야 올릴 수 있어요")
    return cfg


def stage(session, video: bytes) -> tuple:
    """공개 버킷에 올리고 (파일 이름, 공개 주소)."""
    url, key = _storage()
    name = uuid.uuid4().hex + ".mp4"
    try:
        r = session.post(f"{url}/storage/v1/object/{BUCKET}/{name}", data=video, timeout=300,
                         headers=shorts_log._headers(key, {"Content-Type": "video/mp4", "x-upsert": "false"}))
    except Exception as e:
        raise InstaError(f"영상을 Supabase 저장소에 올리지 못했어요: {e}")
    if r.status_code == 413 or "Payload too large" in (r.text or ""):
        raise InstaError(f"영상({len(video) / 1e6:.0f}MB)이 Supabase 저장소 한도(보통 50MB)보다 커서 인스타그램에 올리지 못했어요")
    if r.status_code == 404 or "Bucket not found" in (r.text or ""):
        raise InstaError("Supabase 저장소에 reels 버킷이 없어요. README '인스타그램 릴스'의 SQL 을 실행해 주세요")
    if r.status_code not in (200, 201):
        raise InstaError(f"영상을 Supabase 저장소에 올리지 못했어요 ({r.status_code}) {(r.text or '')[:120]}")
    return name, f"{url}/storage/v1/object/public/{BUCKET}/{name}"


def unstage(session, name: str) -> None:
    if not _NAME.fullmatch(name or ""):
        return
    try:
        url, key = _storage()
        session.delete(f"{url}/storage/v1/object/{BUCKET}/{name}", timeout=30, headers=shorts_log._headers(key))
    except Exception:
        pass  # 못 지운 파일은 다음에 sweep() 이 지워요


def sweep(session, now: datetime = None) -> int:
    """하루 넘게 남은 파일(업로드가 중간에 끊긴 것)을 지운다. 지운 개수."""
    now = now or datetime.now(timezone.utc)
    try:
        url, key = _storage()
        r = session.post(f"{url}/storage/v1/object/list/{BUCKET}", data=json.dumps({"prefix": "", "limit": 100}), timeout=30,
                         headers=shorts_log._headers(key))
        items = r.json() if r.status_code == 200 else []
    except Exception:
        return 0
    n = 0
    for it in items if isinstance(items, list) else []:
        try:
            at = datetime.fromisoformat(str(it.get("created_at")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if now - at > timedelta(days=1) and _NAME.fullmatch(str(it.get("name"))):
            unstage(session, it["name"])
            n += 1
    return n


# ---------- 인스타그램 API ----------

def why(err: dict) -> str:
    """Graph API 오류를 알아듣기 쉬운 말로."""
    e = (err or {}).get("error") or {}
    code, sub = e.get("code"), e.get("error_subcode")
    text = e.get("error_user_msg") or e.get("message") or "이유 모름"
    if code == 190:
        return f"인스타그램 토큰이 만료됐거나 취소됐어요. Meta 앱에서 새 토큰을 받아 {SETUP_BAT} 로 다시 넣어 주세요"
    if code in (10, 200) or (isinstance(code, int) and 200 <= code < 300):
        return f"인스타그램 게시 권한이 없어요 (토큰 구성에 instagram_content_publish 가 있어야 해요): {text}"
    if sub == 2207042 or code == 9:
        return "인스타그램 하루 게시 한도에 걸렸어요 (24시간에 100개). 내일 다시 올라가요"
    if code in (4, 17, 32, 613):
        return f"인스타그램 요청이 너무 많아요. 잠시 뒤 다시 해 주세요 ({text})"
    if sub == 2207026:
        return "인스타그램이 영상 형식을 받지 않았어요 (MP4, H.264, AAC 여야 해요)"
    return f"인스타그램 오류: {text}"


def _graph(session, acc: dict, method: str, path: str, params: dict = None, timeout: int = 60) -> dict:
    base = GRAPH.get(acc.get("host") or "facebook", GRAPH["facebook"])
    p = {**(params or {}), "access_token": acc["token"]}
    try:
        if method == "GET":
            r = session.get(f"{base}/{path}", params=p, timeout=timeout)
        else:
            r = session.post(f"{base}/{path}", data=p, timeout=timeout)
    except Exception as e:
        raise InstaError(f"인스타그램에 연결하지 못했어요: {e}")
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code >= 400 or (isinstance(j, dict) and j.get("error")):
        raise InstaError(why(j if isinstance(j, dict) else {}))
    return j if isinstance(j, dict) else {}


def publish(session, video: bytes, caption: str, lang: str = "kr", mime: str = "video/mp4", say=say_default,
            sleep=time.sleep, wait: int = WAIT_SEC, every: int = EVERY_SEC, ffmpeg: str = None) -> dict:
    """릴스로 올리고 {"id", "permalink", "username"}. 실패하면 InstaError."""
    acc = account(lang)
    if not acc:
        raise InstaError(f"인스타그램 계정이 아직 없어요. {SETUP_BAT} 로 토큰을 넣어 주세요" if lang in LANGS
                         else "이 영상은 인스타그램에 올리지 않아요 (지금은 한국어 영상만)")
    video = prepare(video, mime, ffmpeg)
    sweep(session)
    name, url = stage(session, video)
    keep = False  # 인스타그램이 아직 받아 가는 중이면 지우지 않아요 (하루 뒤 sweep 이 지워요)
    try:
        say("  인스타그램이 영상을 받아 가는 중...")
        c = _graph(session, acc, "POST", f"{acc['ig_id']}/media",
                   {"media_type": "REELS", "video_url": url, "caption": caption[:MAX_CAPTION], "share_to_feed": "true"})
        cid = str(c.get("id") or "")
        if not cid:
            raise InstaError("인스타그램이 업로드 번호를 돌려주지 않았어요")
        waited, st = 0, {}
        while True:
            st = _graph(session, acc, "GET", cid, {"fields": "status_code,status"})
            code = st.get("status_code")
            if code in ("FINISHED", "PUBLISHED"):
                break
            if code in ("ERROR", "EXPIRED"):
                raise InstaError("인스타그램이 영상을 처리하지 못했어요: " + str(st.get("status") or code))
            if waited >= wait:
                keep = True
                raise InstaError(f"{wait // 60}분이 지나도 인스타그램 처리가 끝나지 않았어요. 잠시 뒤 인스타그램 앱에서 확인해 주세요")
            sleep(every)
            waited += every
        if st.get("status_code") == "PUBLISHED":
            raise InstaError("이 영상은 이미 게시됐어요")
        m = _graph(session, acc, "POST", f"{acc['ig_id']}/media_publish", {"creation_id": cid})
        mid = str(m.get("id") or "")
        link = ""
        try:
            link = _graph(session, acc, "GET", mid, {"fields": "permalink"}).get("permalink") or ""
        except InstaError:
            pass
        return {"id": mid, "permalink": link, "username": fresh_username(session, lang, acc)}
    finally:
        if not keep:
            unstage(session, name)


def fresh_username(session, lang: str, acc: dict) -> str:
    """인스타그램에서 지금 아이디를 받아 온다 (아이디를 바꿔도 알림에 새 아이디가 나오게).
    바뀌었으면 instagram_config.json 과 Supabase 표도 고쳐 둔다. 못 받으면 저장된 아이디."""
    old = acc.get("username") or ""
    try:
        name = str(_graph(session, acc, "GET", acc["ig_id"], {"fields": "username"}).get("username") or "")
    except Exception:
        return old
    if name and name != old:
        try:
            save_account(lang, {**acc, "username": name})
            push_account(session, lang, {**acc, "username": name})
        except Exception:
            pass
    return name or old


# ---------- 처음 한 번: 토큰 넣기 ----------

STEPS = """
인스타그램 릴스 업로드 준비 (자세한 건 README 의 '인스타그램 릴스')
 1) 인스타그램 계정을 프로페셔널 계정(크리에이터 또는 비즈니스)으로 바꿉니다.
 2) developers.facebook.com 에서 앱을 만들고 'Instagram에서 메시지 및 콘텐츠 관리' 사용 사례를 고릅니다.
 3) 'Unified login' API 설정에서 구성을 만들 때 instagram_content_publish 를 넣고, 토큰 만료를 '만료 없음'으로 고릅니다.
 4) 'Generate access tokens' 에서 계정을 추가하고(인스타그램 웹에서 테스터 초대 수락), 토큰을 만들어 복사합니다.
"""


def discover(session, token: str) -> tuple:
    """토큰으로 올릴 수 있는 인스타그램 계정 목록과 API 주소 종류 ([{"ig_id", "username"}], host)."""
    acc = {"token": token, "host": "facebook"}
    try:
        j = _graph(session, acc, "GET", "me/assigned_instagram_accounts", {"fields": "id,username"})
        found = [{"ig_id": str(x["id"]), "username": x.get("username") or ""} for x in j.get("data") or [] if x.get("id")]
        if found:
            return found, "facebook"
        first = "이 토큰에 연결된 인스타그램 계정이 없어요. 'Generate access tokens' 에서 계정을 추가했는지 확인해 주세요"
    except InstaError as e:
        first = str(e)
    if token.startswith("IG"):  # 예전 방식 '인스타그램 로그인' 앱의 토큰
        acc["host"] = "instagram"
        j = _graph(session, acc, "GET", "me", {"fields": "user_id,username"})
        if j.get("user_id") or j.get("id"):
            return [{"ig_id": str(j.get("user_id") or j.get("id")), "username": j.get("username") or ""}], "instagram"
    raise InstaError(first)


def setup(session=None, ask=input, out=print) -> int:
    if session is None:
        import requests
        session = requests.Session()
    out(STEPS)
    token = "".join(str(ask("복사한 토큰을 붙여 넣고 Enter: ") or "").split())
    if len(token) < 20:
        out("토큰이 너무 짧아요. 다시 실행해서 붙여 넣어 주세요.")
        return 1
    try:
        found, host = discover(session, token)
    except InstaError as e:
        out(f"토큰을 확인하지 못했어요: {e}")
        return 1
    pick = found[0]
    if len(found) > 1:
        for i, a in enumerate(found, 1):
            out(f"  {i}) @{a['username'] or a['ig_id']}")
        n = str(ask("한국어 쇼츠를 올릴 계정 번호: ") or "").strip()
        if not n.isdigit() or not 1 <= int(n) <= len(found):
            out("번호가 맞지 않아요. 다시 실행해 주세요.")
            return 1
        pick = found[int(n) - 1]
    acc = {**pick, "token": token, "host": host, "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:  # 게시 권한이 있는지 미리 봐요 (한도 조회는 게시 권한이 있어야 돼요)
        _graph(session, acc, "GET", f"{acc['ig_id']}/content_publishing_limit", {"fields": "quota_usage"})
    except InstaError as e:
        out(f"⚠ 게시 권한을 확인하지 못했어요: {e}")
        out("  그래도 저장은 해 둘게요. 올릴 때 실패하면 토큰 구성을 확인해 주세요.")
    save_account("kr", acc)
    out(f"\n✅ 한국어 쇼츠는 인스타그램 @{acc['username'] or acc['ig_id']} 계정에 릴스로 올려요. (instagram_config.json 에 저장)")
    note = push_account(session, "kr", acc)
    out(f"⚠ {note}" if note else "✅ 폰 대시보드(Supabase)에도 같은 계정을 저장했어요.")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="쇼츠를 인스타그램 릴스로 올리기 준비")
    p.add_argument("--setup", action="store_true", help="Meta 앱에서 받은 토큰 넣기 (instagram_setup.bat 이 부름)")
    args = p.parse_args(argv)
    if args.setup:
        return setup()
    acc = account("kr")
    print(f"한국어 쇼츠 → 인스타그램 @{acc.get('username') or acc['ig_id']}" if acc else f"인스타그램 계정이 아직 없어요. {SETUP_BAT} 를 실행해 주세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
