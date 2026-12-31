#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
쇼츠 배경을 OpenAI 이미지 모델(GPT Image)로 만들어요. 도착 도시마다 랜드마크가 보이는 세로 그림을 만들어 PC 에 모아 두고 다시 써요.

    python ai_photos.py --setup      # openai_setup.bat 이 부름: 복사해 둔 OpenAI API 키를 shorts_config.json 에 저장 (화면에는 앞뒤 몇 글자만)
    python ai_photos.py --fill KIX   # (선택) 그 도시 그림을 한 장 더 만들어 두기 (돈이 들어요)

- 키: shorts_config.json 의 openai_api_key (git 에 안 올라가요). GitHub 서버는 cloud_setup.bat 으로 옮긴 SHORTS_SECRETS 에서 받아요.
- 모아 두는 곳: data/ai_photos/<도착 공항>/*.jpg. 한 번에 많이 만들지 않고, 도시마다 10장(openai_pool_max)이 모일 때까지
  영상 하나에 한 장(openai_new_per_video)씩만 새로 만들어요. 다 모이면 더 만들지 않고 오래 안 쓴 그림부터 돌려써요(used.json).
  아직 다섯 장이 안 모인 도시는 남은 배경을 Pexels 사진으로 채워요. 하루 최대 장수(openai_daily_max, 기본 20)도 지켜요.
- 키가 없거나 OpenAI 가 실패하면 예전처럼 Pexels·위키미디어 사진을 써요 (ui/shorts.js 의 getPhotos). 그래서 매일 자동 영상은 멈추지 않아요.
- 그림에는 글자·상표·로고가 없게 해요 (글리코 간판 같은 상표를 AI 가 다시 그리면 수익 영상에 문제가 될 수 있어서).
- 표준 라이브러리만 씁니다. 키 값은 화면과 기록에 내보내지 않아요.
"""

import base64
import getpass
import json
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "shorts_config.json"
POOL_DIR = HERE / "data" / "ai_photos"
API_URL = "https://api.openai.com/v1/images/generations"
MODEL = "gpt-image-2.6-flare"  # OpenAI 가 빠른 생성용으로 권하는 모델. shorts_config.json 의 openai_image_model 로 바꿀 수 있어요
SIZE = "1024x1536"             # 세로(2:3). 화면(9:16)에 꽉 차게 양옆만 조금 잘려요
QUALITY = "medium"             # 1024x1536 medium 은 한 장 약 $0.03~0.04
FIRST = 5                      # 영상 하나가 쓰는 배경 수
POOL_MAX = 10                  # 도시마다 이만큼 모이면 더 만들지 않고 돌려써요 (shorts_config.json 의 openai_pool_max)
NEW_PER_VIDEO = 1              # 모일 때까지 영상 하나에 새로 만드는 장수 (openai_new_per_video)
DAILY_MAX = 20                 # 하루에 새로 만드는 최대 장수 (모든 도시 합)
TIMEOUT = 150                  # 한 장 기다리는 최대 초

# 도착 공항 -> (도시, 나라, 장면들). 장면은 그 도시를 한눈에 알아볼 랜드마크로 골랐어요.
# 폰 대시보드(supabase/functions/ai_photos)와 같은 목록을 쓰려고 파일 하나에 적어 둬요.
SCENES_FILE = HERE / "supabase" / "functions" / "_shared" / "ai_scenes.json"
_S = json.loads(SCENES_FILE.read_text(encoding="utf-8"))
SCENES = {k: (v["city"], v["country"], v["scenes"]) for k, v in _S["cities"].items()}
LIGHTS = _S["lights"]

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()
_DAY_LOCK = threading.Lock()


def config(path: Path = None) -> dict:
    try:
        cfg = json.loads((path or CONFIG).read_text(encoding="utf-8-sig"))
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def key_of(cfg: dict) -> str:
    return str(cfg.get("openai_api_key") or "").strip()


def prompt(arr: str, n: int) -> str:
    """n 번째 그림의 설명. 장면과 시간대를 번갈아 바꿔서 같은 도시 그림도 서로 달라요."""
    city, country, scenes = SCENES[arr]
    scene = scenes[n % len(scenes)]
    light = LIGHTS[(n // len(scenes)) % len(LIGHTS)]
    if re.search(r"\b(night|sunset|sunrise|dusk|dawn|spring|autumn|winter|snow)", scene):
        light = ""  # 장면에 시간·계절이 이미 있으면 덧붙이지 않아요 (밤인데 "한낮" 같은 말이 겹치지 않게)
    return _S["prompt"].format(scene=scene, city=city, country=country, light=light).replace(", .", ".")


def _lock(arr: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(arr, threading.Lock())


def pool(arr: str, folder: Path = None) -> list:
    """모아 둔 그림 파일 (새것 먼저)."""
    d = (folder or POOL_DIR) / arr
    try:
        files = [p for p in d.glob("*.jpg") if p.is_file()]
    except OSError:
        return []
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def _usage_file(folder: Path) -> Path:
    return folder / "usage.json"


def _take(folder: Path, n: int, limit: int, today: str) -> int:
    """오늘 더 만들 수 있는 장수 (n 이하). 만들 장수만큼 오늘 쓴 수를 미리 올려 둬요."""
    with _DAY_LOCK:
        f = _usage_file(folder)
        try:
            u = json.loads(f.read_text(encoding="utf-8"))
            u = u if isinstance(u, dict) else {}
        except (OSError, ValueError):
            u = {}
        used = int(u.get(today) or 0) if str(today) in u else 0
        k = max(0, min(n, limit - used))
        if k:
            folder.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({today: used + k}), encoding="utf-8")
        return k


def _give_back(folder: Path, n: int, today: str) -> None:
    """만들지 못한 장수는 오늘 쓴 수에서 빼요."""
    if n <= 0:
        return
    with _DAY_LOCK:
        f = _usage_file(folder)
        try:
            u = json.loads(f.read_text(encoding="utf-8"))
            used = int(u.get(today) or 0)
            f.write_text(json.dumps({today: max(0, used - n)}), encoding="utf-8")
        except (OSError, ValueError, AttributeError):
            pass


def _error(e: urllib.error.HTTPError) -> RuntimeError:
    msg = ""
    try:
        j = json.loads(e.read()[:2000].decode("utf-8", "replace"))
        msg = str((j.get("error") or {}).get("message") or "")[:160]
    except Exception:
        pass
    hint = {401: "API 키를 확인하세요", 403: "이 키로 그 모델을 쓸 수 없어요", 429: "요청이 너무 많거나 크레딧이 없어요",
            400: "요청을 거절했어요"}.get(e.code, "")
    return RuntimeError(f"OpenAI {e.code} " + " · ".join(x for x in (hint, msg) if x))


def generate(key: str, text: str, cfg: dict, opener=urllib.request.urlopen) -> bytes:
    """그림 한 장(JPEG 바이트)."""
    body = {"model": str(cfg.get("openai_image_model") or MODEL), "prompt": text, "n": 1,
            "size": str(cfg.get("openai_image_size") or SIZE), "quality": str(cfg.get("openai_image_quality") or QUALITY),
            "output_format": "jpeg", "output_compression": 88}
    req = urllib.request.Request(API_URL, data=json.dumps(body).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with opener(req, timeout=TIMEOUT) as resp:
            j = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise _error(e) from None
    b64 = ((j.get("data") or [{}])[0] or {}).get("b64_json")
    if not b64:
        raise RuntimeError("OpenAI 응답에 그림이 없어요")
    data = base64.b64decode(b64)
    if data[:3] != b"\xff\xd8\xff":
        raise RuntimeError("OpenAI 가 JPEG 가 아닌 그림을 보냈어요")
    return data


def _used_file(folder: Path, arr: str) -> Path:
    return folder / arr / "used.json"


def _rotate(have: list, used: dict, want: int, now: float) -> tuple:
    """오래 안 쓴 그림부터 (안 쓴 새 그림이 맨 앞). 앞의 want 장은 지금 쓴 것으로 적어요."""
    order = sorted(have, key=lambda p: (used.get(p.name, 0), -p.stat().st_mtime))
    used = {p.name: used[p.name] for p in have if p.name in used}
    for p in order[:want]:
        used[p.name] = now
    return order, used


def photos(arr: str, want: int = FIRST, cfg: dict = None, folder: Path = None, gen=generate, today: str = None, now: float = None) -> list:
    """그 도시 배경 그림 목록 [{url, by, link, src:"ai"}], 오래 안 쓴 것부터.
    도시마다 openai_pool_max(기본 10)장이 모일 때까지 영상 하나에 openai_new_per_video(기본 1)장씩만 새로 만들고, 다 모이면 돌려써요.
    아직 영상 한 편(5장)이 안 모였으면 남은 자리는 화면이 Pexels 사진으로 채워요.
    키가 없으면 LookupError, 모르는 공항이면 ValueError, 하나도 없고 만들지도 못하면 RuntimeError."""
    arr = str(arr or "").upper()
    if arr not in SCENES:
        raise ValueError("AI 배경을 만들 도시가 아니에요: " + arr[:5])
    cfg = config() if cfg is None else cfg
    if cfg.get("openai_generate") is not True:
        raise LookupError("AI 그림 만들기가 꺼져 있어요 (shorts_config.json 의 openai_generate)")
    key = key_of(cfg)
    if not key:
        raise LookupError("OpenAI 키가 없어요 (shorts_config.json 의 openai_api_key, openai_setup.bat)")
    folder = folder or POOL_DIR
    today = today or date.today().isoformat()
    now = time.time() if now is None else now
    with _lock(arr):
        have = pool(arr, folder)
        room = max(0, int(cfg.get("openai_pool_max") or POOL_MAX) - len(have))
        per = int(cfg.get("openai_new_per_video") if cfg.get("openai_new_per_video") is not None else NEW_PER_VIDEO)
        need = _take(folder, max(0, min(room, per, FIRST)), int(cfg.get("openai_daily_max") or DAILY_MAX), today)
        err = ""
        if need:
            start = len(have)
            texts = [prompt(arr, start + i) for i in range(need)]
            with ThreadPoolExecutor(max_workers=need) as ex:
                results = list(ex.map(lambda t: _try(gen, key, t, cfg), texts))
            (folder / arr).mkdir(parents=True, exist_ok=True)
            ok = 0
            for i, (data, e) in enumerate(results):
                if data:
                    name = f"{today.replace('-', '')}_{int(time.time() * 1000) % 10**8:08d}{secrets.randbelow(100):02d}_{i}.jpg"
                    (folder / arr / name).write_bytes(data)
                    ok += 1
                elif e and not err:
                    err = e
            _give_back(folder, need - ok, today)
            if err:
                print(f"[AI 배경] {arr} {need - ok}장 실패: {err}")
            have = pool(arr, folder)
        if not have:
            raise RuntimeError(err or "AI 배경을 만들지 못했어요")
        try:
            used = json.loads(_used_file(folder, arr).read_text(encoding="utf-8"))
            used = used if isinstance(used, dict) else {}
        except (OSError, ValueError):
            used = {}
        order, used = _rotate(have, used, want, now)
        try:
            _used_file(folder, arr).write_text(json.dumps(used), encoding="utf-8")
        except OSError:
            pass
        return [{"url": f"/api/ai_photo/{arr}/{p.name}", "by": "OpenAI", "link": "", "src": "ai"} for p in order]


def _try(gen, key, text, cfg):
    try:
        return gen(key, text, cfg), ""
    except Exception as e:  # 한 장 실패는 기록만 하고 나머지는 써요
        return None, str(e)[:200]


def read_file(arr: str, name: str, folder: Path = None):
    """/api/ai_photo/<arr>/<name> 의 그림 바이트. 이름 모양이 다르면 None (다른 파일을 못 읽게)."""
    if not re.fullmatch(r"[A-Z]{3}", arr or "") or not re.fullmatch(r"[0-9_]{1,40}\.jpg", name or ""):
        return None
    try:
        return ((folder or POOL_DIR) / arr / name).read_bytes()
    except OSError:
        return None


KEY_RE = re.compile(r"sk-[A-Za-z0-9_-]{20,400}")


def find_key(text: str) -> str:
    """붙여 넣거나 복사한 글에서 OpenAI 키만 골라요. 띄어쓰기·따옴표·보이지 않는 글자가 섞이거나, 메모장에서 두 줄로
    나뉘어 복사돼도 돼요 (예: 'OPENAI_API_KEY=sk-...'). 키가 없으면 ""."""
    raw = re.sub(r"[\u200b-\u200d\ufeff]", "", str(text or ""))
    m = KEY_RE.search(re.sub(r"[\r\n]+", "", raw))  # 줄바꿈으로 끊긴 키를 이어요
    return m.group(0) if m and len(m.group(0)) >= 30 else ""


def describe(text: str) -> str:
    """키를 못 찾았을 때, 받은 글이 어떤 모양이었는지 (키 값은 보여 주지 않아요)."""
    raw = str(text or "")
    if not raw.strip():
        return "아무 글자도 들어오지 않았어요"
    bad = sum(1 for ch in raw if ord(ch) < 32 and ch not in "\r\n\t")
    head = raw.strip()[:3]
    return f"{len(raw.strip())}글자가 들어왔는데 sk- 로 시작하는 키가 아니에요" + (f" (맨 앞 3글자: {head})" if not head.startswith("sk") else "") + \
        (f", 보이지 않는 글자 {bad}개 (Ctrl+V 가 글자로 들어간 것 같아요)" if bad else "")


def masked(key: str) -> str:
    return f"{key[:8]}…{key[-4:]} ({len(key)}글자)"


def save_key(key: str, path: Path = None) -> None:
    """키를 shorts_config.json 에 저장. 다른 설정은 그대로 둬요. 키를 못 찾으면 ValueError."""
    key = find_key(key)
    if not key:
        raise ValueError("키 모양이 맞지 않아요. OpenAI 의 API keys 화면에서 sk- 로 시작하는 키 전체를 복사해 주세요.")
    path = path or CONFIG
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(cfg, dict):
            raise ValueError
    except FileNotFoundError:
        cfg = {}
    except ValueError:
        raise ValueError("shorts_config.json 파일의 형식이 깨져 있어요. 메모장으로 고치거나 파일을 지운 뒤 다시 실행해 주세요.") from None
    cfg["openai_api_key"] = key
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_key(key: str, opener=urllib.request.urlopen) -> str:
    """키가 되는지 돈 들지 않는 요청(모델 목록)으로 확인. 문제없으면 "", 아니면 이유.
    권한을 줄인 키(Restricted)는 모델 목록을 못 볼 수 있어서, 그때는 키 자체는 맞는 것으로 봐요."""
    req = urllib.request.Request("https://api.openai.com/v1/models", headers={"Authorization": "Bearer " + key})
    try:
        with opener(req, timeout=20):
            return ""
    except urllib.error.HTTPError as e:
        err = _error(e)
        if e.code in (401, 403) and re.search(r"insufficient permissions|missing scopes", str(err), re.I):
            return ""
        return str(err)
    except Exception as e:
        return f"OpenAI 에 연결하지 못했어요 ({type(e).__name__})"


def clipboard() -> str:
    """윈도우 클립보드의 글 (못 읽으면 "")."""
    if sys.platform != "win32":
        return ""
    import subprocess
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True, timeout=15)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def setup(read_clip=clipboard, ask=getpass.getpass, out=print, check=check_key, path: Path = None) -> int:
    out("1) OpenAI 의 API keys 화면(또는 키를 적어 둔 메모장)에서 sk- 로 시작하는 키를 복사하세요 (Ctrl+C).")
    ask("2) 복사했으면 여기서 Enter 만 누르세요. ")
    clip = read_clip()
    key = find_key(clip)
    if key:
        out(f"복사한 키를 찾았어요: {masked(key)}")
    else:
        if clip.strip():
            out("복사한 글에서 키를 못 찾았어요: " + describe(clip))
        out("키를 여기에 붙여 넣고 Enter 를 누르세요. 마우스 오른쪽 클릭이 가장 확실해요. (붙여 넣어도 화면에는 안 보여요)")
        typed = ask("키: ")
        key = find_key(typed)
        if not key:
            out("키를 못 찾았어요: " + describe(typed))
            out("키를 다시 복사한 뒤 이 창을 닫고 openai_setup.bat 을 다시 실행해 주세요.")
            return 1
        out(f"키를 받았어요: {masked(key)}")
    try:
        save_key(key, path)
    except ValueError as e:
        out(str(e))
        return 1
    out("shorts_config.json 에 저장했어요. 키가 되는지 확인하는 중... (돈이 들지 않는 확인이에요)")
    why = check(key)
    if why:
        out("저장은 했지만 확인이 안 됐어요: " + why)
        if "401" in why:
            out("OpenAI 가 이 키를 모른다고 해요. 키가 지워졌거나 일부만 복사됐을 수 있어요. API keys 화면에서 새 키를 만들어 다시 해 주세요.")
        else:
            out("OpenAI 화면에서 결제(크레딧)와 키를 확인한 뒤 다시 실행해 주세요.")
        return 1
    out("키가 잘 돼요. 이제 쇼츠 배경을 AI 그림으로 만들어요. 키가 안 되면 예전처럼 사진을 써요.")
    out("GitHub 서버(PC 꺼져 있을 때)에서도 쓰려면 cloud_setup.bat 을 한 번 다시 실행하세요.")
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--setup" in argv:
        return setup()
    if "--fill" in argv:
        arrs = [a.upper() for a in argv[argv.index("--fill") + 1:]] or list(SCENES)
        for a in arrs:
            try:
                print(a, len(photos(a)), "장")
            except Exception as e:
                print(a, "실패:", e)
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
