#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
일본 항공권 최저가 검색 화면 (내 PC에서만 열리는 로컬 웹 화면)

실행:   python flight_ui.py
그러면 브라우저가 자동으로 열립니다 (http://localhost:8765).

- 출발/도착 공항, 숙박일수, 검색 기간, 주말/평일 최대 금액을 고르고 [검색 시작]을 누르면
  같은 폴더의 naver_flights_japan.py 를 실행해서 진행 상황과 결과를 보여줍니다.
- 이 화면은 127.0.0.1(내 컴퓨터)에서만 접속됩니다. 외부에서는 열리지 않습니다.
- 화면 모양(HTML/CSS/JS)은 ui/ 폴더의 index.html, style.css, app.js 에 있습니다.
  고친 뒤 브라우저에서 새로고침만 하면 바로 반영됩니다.
- 표준 라이브러리만 사용합니다 (search 스크립트가 쓰는 requests, pandas 외에 설치할 것 없음).
"""

import os
import re
import sys
import json
import time
import threading
import subprocess
import webbrowser
import importlib.util
import traceback
import urllib.parse
import urllib.request
from datetime import date, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

BASE = Path(__file__).resolve().parent
SEARCH_FILE = BASE / "naver_flights_japan.py"
SCRIPT = Path(os.environ.get("FLIGHT_SCRIPT", SEARCH_FILE)).resolve()  # 실제로 실행할 검색 스크립트
HOST = "127.0.0.1"
PORT = int(os.environ.get("FLIGHT_UI_PORT", "8765"))
MAX_LOG_LINES = 20000

# 검색 스크립트에서 공항 목록, 링크 생성 함수 등을 가져온다.
_spec = importlib.util.spec_from_file_location("flight_search", SEARCH_FILE)
search = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(search)

WEEKDAY_KR = search.WEEKDAY_KR

if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))
import db_sync  # noqa: E402  GitHub 의 매일 검색이 DB 에 올린 가격 받기
import shorts_log  # noqa: E402  유튜브에 올린 쇼츠 기록
import top_shorts  # noqa: E402  주간 TOP 5 영상 화면
import instagram_upload  # noqa: E402  쇼츠를 인스타그램 릴스로도 올리기
import ai_photos  # noqa: E402  쇼츠 배경을 OpenAI 그림으로 (기본은 꺼짐, shorts_config.json 의 openai_generate)
import city_photos  # noqa: E402  직접 넣어 둔 도시별 배경 사진
import laos_flights  # noqa: E402  인천 -> 라오스 직항 검색 (라오스 화면)


# ------------------------------------------------------------------------------
# 검색 실행 관리
# ------------------------------------------------------------------------------

class Runner:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.lines = []
        self.started_at = None
        self.finished_at = None
        self.done = 0
        self.total = 0
        self.returncode = None
        self.stopped_by_user = False
        self.options = None

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, cmd):
        with self.lock:
            if self.running():
                raise RuntimeError("이미 검색이 진행 중입니다.")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
            self.lines, self.done, self.total = [], 0, 0
            self.returncode, self.stopped_by_user = None, False
            self.started_at, self.finished_at = time.time(), None
            self.proc = subprocess.Popen(
                cmd, cwd=str(SCRIPT.parent), env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
            threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()

    def _pump(self, proc):
        for raw in proc.stdout:
            line = raw.rstrip("\n")
            m = re.search(r"\[PROGRESS\] (\d+)/(\d+)", line)
            with self.lock:
                if m:
                    self.done, self.total = int(m.group(1)), int(m.group(2))
                self.lines.append(line)
                if len(self.lines) > MAX_LOG_LINES:
                    del self.lines[: len(self.lines) - MAX_LOG_LINES]
        proc.wait()
        with self.lock:
            self.returncode = proc.returncode
            self.finished_at = time.time()

    def stop(self):
        with self.lock:
            if not self.running():
                return False
            self.stopped_by_user = True
            self.proc.terminate()
            return True

    def status(self, since):
        with self.lock:
            running = self.running()
            end = time.time() if running or self.finished_at is None else self.finished_at
            elapsed = (end - self.started_at) if self.started_at else 0
            text = "\n".join(self.lines)
            hint = None
            if "CERTIFICATE_VERIFY_FAILED" in text:
                hint = "ssl"
            elif "[서버 오류 중단]" in text:
                hint = "server_error"
            elif running and text.rfind("[일시정지]") > text.rfind("[재개]"):
                hint = "server_wait"
            db = None  # 검색이 끝난 뒤 Supabase 자동 업로드 결과
            if "[DB] 자동 업로드 실패" in text:
                db = "fail"
            elif "[DB] 완료" in text:
                db = "ok"
            elif "[DB] 새로 올릴 결과가 없습니다" in text:
                db = "none"
            since = max(0, min(since, len(self.lines)))
            return {
                "running": running,
                "returncode": self.returncode,
                "stopped": self.stopped_by_user,
                "done": self.done,
                "total": self.total,
                "elapsed": int(elapsed),
                "hint": hint,
                "db": db,
                "lines": [l for l in self.lines[since:] if "[PROGRESS]" not in l],
                "next": len(self.lines),
            }


RUNNER = Runner()
LAOS_RUNNER = Runner()  # 라오스 화면의 [검색 시작] (laos_flights.py)
LAOS_FILE = BASE / "data" / "laos_prices.json"  # PC 에서 검색한 라오스 결과
LAOS_WEB = "https://raw.githubusercontent.com/Ansooho/flighttiket/laos-data/laos/prices.json"  # GitHub 매일 검색 결과


def any_search_running() -> bool:
    """네이버에 검색을 보내는 일이 하나라도 돌고 있는지 (일본 검색, 라오스 검색, 자동 검색, TOP 5 확인)."""
    return RUNNER.running() or LAOS_RUNNER.running() or daily_search_running() or top_shorts.CHECKER.running()


def laos_results() -> dict:
    """라오스 결과: GitHub 매일 검색 결과와 PC 에서 검색한 결과를 합쳐요 (같은 표면 나중에 검색한 쪽)."""
    def read(doc):
        return {f"{r['dep']}|{r['arr']}|{r['nights']}|{r['dep_date']}": r for r in (doc or {}).get("rows", []) if isinstance(r, dict) and r.get("dep_date")}
    web, web_at, web_err = {}, "", ""
    try:
        with urllib.request.urlopen(urllib.request.Request(LAOS_WEB, headers={"User-Agent": "flighttiket"}), timeout=8) as resp:
            doc = json.loads(resp.read().decode("utf-8"))
        web, web_at = read(doc), doc.get("updated_at", "")
    except Exception as e:
        web_err = type(e).__name__
    local, local_at = {}, ""
    try:
        doc = json.loads(LAOS_FILE.read_text(encoding="utf-8"))
        local, local_at = read(doc), doc.get("updated_at", "")
    except (OSError, ValueError):
        pass
    rows = dict(web)
    for k, r in local.items():
        if k not in rows or (r.get("scanned_at") or "") >= (rows[k].get("scanned_at") or ""):
            rows[k] = {**r, "pc": True}
    today = date.today().isoformat()
    return {"rows": sorted((r for r in rows.values() if r["dep_date"] >= today and r.get("arr") in laos_flights.LAOS_AIRPORTS), key=lambda r: (r["dep_date"], r["arr"], r["nights"])),
            "airports": laos_flights.LAOS_AIRPORTS, "web_at": web_at, "web_error": web_err, "pc_at": local_at}


def laos_command(body: dict) -> list:
    """라오스 화면 [검색 시작] 명령. 공항·숙박·기간·최대 검색 수만 받아요."""
    arrs = [a for a in body.get("airports", []) if a in laos_flights.LAOS_AIRPORTS]
    if not arrs:
        raise ValueError("도착 공항을 하나 이상 고르세요.")
    nights = sorted({_int(n, 1, 9, "숙박일수") for n in body.get("nights", [])})
    if not nights:
        raise ValueError("숙박일수를 하나 이상 고르세요.")
    from_day = _int(body.get("from_day", 3), 0, 330, "검색 시작일")
    days = _int(body.get("days", 30), 1, 200, "검색 기간")
    max_calls = _int(body.get("max_calls", 100), 1, 600, "최대 검색 수")
    cmd = [sys.executable, "-u", str(BASE / "laos_flights.py"), "--out", str(LAOS_FILE),
           "--airports", ",".join(arrs), "--nights", ",".join(map(str, nights)),
           "--from-day", str(from_day), "--days", str(days), "--max-calls", str(max_calls)]
    if body.get("refresh"):
        cmd.append("--refresh")
    return cmd


# ------------------------------------------------------------------------------
# 입력 검증 / 결과 읽기
# ------------------------------------------------------------------------------

def _int(value, lo, hi, name):
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} 값이 올바르지 않습니다.")
    if not lo <= v <= hi:
        raise ValueError(f"{name}은(는) {lo:,}~{hi:,} 사이여야 합니다.")
    return v


def build_command(body: dict) -> list:
    # direction: "kr" 한국 출발 -> 일본 (기본, 예전 화면과 같음), "jp" 일본 출발 -> 한국
    direction = body.get("direction") or "kr"
    if direction not in search.DIRECTIONS:
        raise ValueError("검색 방향이 올바르지 않습니다.")
    origins, destinations = search.airports_for(direction)
    airports = [a for a in body.get("airports", []) if a in origins]
    dests = [a for a in body.get("destinations", []) if a in destinations]
    if not airports:
        raise ValueError("출발 공항을 하나 이상 고르세요.")
    if not dests:
        raise ValueError("도착 공항을 하나 이상 고르세요.")
    nights = sorted({_int(n, 1, 7, "숙박일수") for n in body.get("nights", [])})
    if not nights:
        raise ValueError("숙박일수를 하나 이상 고르세요.")
    days_ahead = _int(body.get("days_ahead", 1), 0, 300, "검색 시작일")
    days = _int(body.get("days", 30), 1, 90, "검색 기간")
    weekend_max = _int(body.get("weekend_max"), 10_000, 5_000_000, "주말 최대 금액")
    weekday_max = _int(body.get("weekday_max"), 10_000, 5_000_000, "평일 최대 금액")
    workers = _int(body.get("workers", search.WORKERS_DEFAULT), 1, 6, "동시 검색 수")

    cmd = [
        sys.executable, "-u", str(SCRIPT),
        "--direction", direction,
        "--airports", ",".join(airports),
        "--destinations", ",".join(dests),
        "--nights", ",".join(str(n) for n in nights),
        "--days-ahead", str(days_ahead),
        "--days", str(days),
        "--full-scan",
        "--workers", str(workers),
        "--weekend-max", str(weekend_max),
        "--weekday-max", str(weekday_max),
    ]
    if body.get("insecure_ssl"):
        cmd.append("--insecure-ssl")
    if body.get("refresh"):
        cmd += ["--refresh-days", "0"]
    return cmd


DAILY_RUNNING_FILE = BASE / "data" / "daily_search.running"


def daily_search_running() -> bool:
    """daily_search.py 가 검색 중이면 True (같은 결과 파일을 동시에 쓰지 않도록 새 검색을 막는다).
    3시간이 넘은 표시는 PC가 꺼지는 등으로 남은 것으로 보고 무시한다."""
    try:
        return time.time() - DAILY_RUNNING_FILE.stat().st_mtime < 3 * 3600
    except OSError:
        return False


PULL_EVERY_SEC = 10 * 60
_pull_lock = threading.Lock()
_pulled_at = None


def search_busy() -> bool:
    return RUNNER.running() or daily_search_running()


def pull_db():
    """GitHub 의 매일 검색이 DB 에 올린 새 가격을 받아 화면·쇼츠·TOP 5 에 쓴다. 자주 불려도 10분에 한 번만.
    검색 중에는 검색이 결과 파일을 통째로 다시 쓰므로 받지 않는다. 실패하면 PC 에 있는 가격 그대로."""
    global _pulled_at
    with _pull_lock:
        if search_busy() or not db_sync.is_configured():
            return
        if _pulled_at is not None and time.monotonic() - _pulled_at < PULL_EVERY_SEC:
            return
        _pulled_at = time.monotonic()
        try:
            n = db_sync.pull(lock=top_shorts._file_lock, busy=search_busy)
            if n:
                print(f"[DB] 다른 곳에서 검색한 새 가격 {n}건을 받았습니다.")
        except Exception as e:
            print("[DB] 새 가격을 받지 못했습니다:", e)


def read_results() -> dict:
    progress = {}
    if search.PROGRESS_FILE.exists():
        try:
            progress = json.loads(search.PROGRESS_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            progress = {}
    today = date.today()
    rows = []
    for key, entry in progress.items():
        price = entry.get("price")
        if price is None:
            continue
        try:
            dep, arr, nights_str, date_str = key.split("|")
            nights = int(nights_str)
            dep_date = date.fromisoformat(date_str)
        except ValueError:
            continue
        if dep_date < today:
            continue
        ret_date = dep_date + timedelta(days=nights)
        weekend = (
            dep_date.weekday() in search.WEEKEND_WEEKDAYS or ret_date.weekday() in search.WEEKEND_WEEKDAYS
        )
        rows.append({
            "dep": dep, "arr": arr, "nights": nights,
            "dir": search.direction_of(dep),  # "kr" 한국 출발, "jp" 일본 출발 (화면 위 한국/일본 탭)
            "dep_label": search.airport_label(dep),
            "arr_label": search.airport_label(arr),
            "out_flight": entry.get("out_flight", ""), "in_flight": entry.get("in_flight", ""),
            "dep_date": dep_date.isoformat(), "ret_date": ret_date.isoformat(),
            "dep_wd": WEEKDAY_KR[dep_date.weekday()], "ret_wd": WEEKDAY_KR[ret_date.weekday()],
            "weekend": weekend, "price": price,
            "scanned_at": entry.get("scanned_at"),
            "partial": bool(entry.get("partial")),  # 여행사 응답을 다 받기 전 값(빠른 확인 또는 연결 끊김)
            "link": search.build_link(dep, arr, dep_date, ret_date),  # 일본 출발은 스카이스캐너 일본판
        })
    return {"rows": rows}


def ui_defaults() -> dict:
    """화면을 처음 열 때 고른 상태. settings.json 의 ui_defaults 로 바꿀 수 있다."""
    d = search.SETTINGS["ui_defaults"]
    airports = [a for a in d["airports"] if a in search.DOMESTIC_AIRPORTS] or list(search.DOMESTIC_AIRPORTS)[:1]
    dests = [a for a in d["destinations"] if a in search.JAPAN_AIRPORTS] or list(search.JAPAN_AIRPORTS)[:1]
    return {
        "airports": airports, "destinations": dests,
        # 일본 출발 탭의 처음 상태: 한국 출발 기본값의 출발·도착을 맞바꾼 것 (예: 후쿠오카 -> 인천)
        "jp_airports": dests, "jp_destinations": airports,
        "nights": d["nights"],
        "days_ahead": d["days_ahead"], "days": d["days"],
        "weekend_max": search.WEEKEND_MAX_PRICE, "weekday_max": search.WEEKDAY_MAX_PRICE,
        "workers": min(search.WORKERS_DEFAULT, 6),
    }


def update_note() -> str:
    """켤 때 최신 코드를 못 받았으면 그 이유 (update_from_github.py 가 적어 둠). 문제없으면 ""."""
    try:
        return (BASE / "data" / "update_note.txt").read_text(encoding="utf-8").strip()[:300]
    except (OSError, UnicodeError):
        return ""


def config() -> dict:
    return {
        "domestic": search.DOMESTIC_AIRPORTS,
        "japan": search.JAPAN_AIRPORTS,
        "defaults": ui_defaults(),
        "today": date.today().isoformat(),
        "update_note": update_note(),
    }


# ------------------------------------------------------------------------------
# HTTP
# ------------------------------------------------------------------------------

_TTS_CACHE = {}
_TTS_ERR = ""

# 쇼츠용 API 키 (ElevenLabs 나레이션, Pexels 여행지 사진, OpenAI 배경 그림). shorts_config.example.json 을 복사해 만드세요.
SHORTS_CONFIG = BASE / "shorts_config.json"
ELEVEN_VOICE = "ZYyPb36rFIFpnxQWM6MO"   # 기본 목소리 (Voice Library 의 한국어 아나운서 'Min-woo', 유료 요금제 필요). shorts_config.json 에서 바꿀 수 있어요.
ELEVEN_MODEL = "eleven_multilingual_v2"
# 말투: 정보 전달용이라 과장(style)은 끄고 안정성은 ElevenLabs 권장값(가운데)으로. 바꾸면 저장해 둔 음성도 새로 만들어요
ELEVEN_TONE = {"stability": 0.5, "similarity_boost": 0.8, "style": 0.0, "use_speaker_boost": True}
TTS_CACHE_DIR = BASE / "data" / "tts_cache"  # 같은 문장은 다시 만들지 않아요 (ElevenLabs 글자 수 절약)
EDGE_VOICE = "ko-KR-SunHiNeural"  # 기본 무료 음성 (Microsoft Edge 소리내어 읽기)
EDGE_VOICE_JA = "ja-JP-NanamiNeural"  # 일본어 문장의 기본 무료 음성


def edge_default(text: str) -> str:
    """ElevenLabs 를 못 쓸 때 대신 읽을 무료 목소리. 한글 없이 가나·한자가 있으면 일본어."""
    ja = re.search(r"[ぁ-ヿ一-鿿]", text or "") and not re.search(r"[가-힣]", text)
    return EDGE_VOICE_JA if ja else EDGE_VOICE


def parse_voice(v: str):
    """영상 창에서 고른 목소리 → ("", None) 기본 / ("edge", "ko-KR-InJoonNeural") / ("xi", ElevenLabs 목소리 ID).
    모양이 이상하면 기본으로 봅니다(주소·SSML 에 그대로 들어가는 값이라 엄격하게)."""
    v = (v or "").strip()
    m = re.fullmatch(r"edge:([a-z]{2,3}-[A-Z]{2}-[A-Za-z]+Neural)", v)
    if m:
        return "edge", m.group(1)
    m = re.fullmatch(r"xi:([A-Za-z0-9]{10,40})", v)
    if m:
        return "xi", m.group(1)
    return "", None


def shorts_config() -> dict:
    try:
        cfg = json.loads(SHORTS_CONFIG.read_text(encoding="utf-8-sig"))
        return cfg if isinstance(cfg, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"[쇼츠 설정] shorts_config.json 을 읽지 못했어요: {e}")
        return {}


def has_eleven_key() -> bool:
    return bool(str(shorts_config().get("elevenlabs_api_key") or "").strip())


def save_eleven_key(key) -> None:
    """영상 창에서 넣은 ElevenLabs 키를 shorts_config.json 에 저장 (이 PC 에만 있고 git 에 안 올라감). 다른 설정은 그대로 둬요.
    잘못된 값이면 ValueError. 키 값은 오류 문구나 기록에 넣지 않아요."""
    key = key.strip() if isinstance(key, str) else ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,200}", key):
        raise ValueError("키 모양이 맞지 않아요. ElevenLabs의 API Keys 화면에서 키 전체를 복사해 붙여 넣어 주세요.")
    try:
        cfg = json.loads(SHORTS_CONFIG.read_text(encoding="utf-8-sig"))
        if not isinstance(cfg, dict):
            raise ValueError
    except FileNotFoundError:
        cfg = {}
    except ValueError:
        raise ValueError("shorts_config.json 파일의 형식이 깨져 있어요. 메모장으로 고치거나 파일을 지운 뒤 다시 저장해 주세요.") from None
    cfg["elevenlabs_api_key"] = key
    SHORTS_CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _http_error(e, name: str) -> RuntimeError:
    """HTTPError 를 사람이 읽을 수 있는 한 줄로 (키 값은 넣지 않음)."""
    msg = ""
    try:
        j = json.loads(e.read()[:2000].decode("utf-8", "replace"))
        d = j.get("detail", j.get("error", j)) if isinstance(j, dict) else j
        msg = d.get("message") or d.get("status") or json.dumps(d, ensure_ascii=False) if isinstance(d, dict) else str(d)
    except Exception:
        pass
    hint = {401: "API 키를 확인하세요", 402: "요금제 한도를 넘었어요", 429: "요청이 너무 많아요(잠시 뒤 다시)"}.get(e.code, "")
    return RuntimeError(f"{name} {e.code} " + " · ".join(x for x in (hint, msg[:160]) if x))


def tts_eleven(text: str, voice_id: str = None):
    """ElevenLabs 나레이션 + 글자별 시간(자막용). 키가 없으면 None.
    돌려주는 값: {"engine": "elevenlabs", "audio_base64": mp3, "alignment": {characters, character_start_times_seconds, ...}}"""
    import hashlib
    import urllib.error

    cfg = shorts_config()
    key = str(cfg.get("elevenlabs_api_key") or "").strip()
    if not key:
        return None
    voice = voice_id or str(cfg.get("elevenlabs_voice_id") or ELEVEN_VOICE).strip()
    model = str(cfg.get("elevenlabs_model") or ELEVEN_MODEL).strip()
    speed = float(cfg.get("elevenlabs_speed") or 1.05)
    cache = TTS_CACHE_DIR / (hashlib.sha1(f"{voice}|{model}|{speed}|{sorted(ELEVEN_TONE.items())}|{text}".encode("utf-8")).hexdigest() + ".json")
    try:
        return json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    body = {
        "text": text, "model_id": model,
        "voice_settings": {**ELEVEN_TONE, "speed": speed},
    }
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{urllib.parse.quote(voice, safe='')}/with-timestamps?output_format=mp3_44100_128",
        data=json.dumps(body).encode("utf-8"),
        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            j = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise _http_error(e, "ElevenLabs") from None
    if not j.get("audio_base64"):
        raise RuntimeError("ElevenLabs 응답에 음성이 없어요")
    out = {"engine": "elevenlabs", "audio_base64": j["audio_base64"], "alignment": j.get("alignment"), "voice": "xi:" + voice}
    try:
        TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out), encoding="utf-8")
    except OSError:
        pass
    return out


_PHOTO_CACHE = {}


def pexels_photos(q: str) -> list:
    """Pexels 세로 사진 검색. [{url(1080x1920로 자른 주소), by(작가), link(사진 페이지)}]"""
    import urllib.error

    q = " ".join(re.sub(r"[^\w\s-]", " ", q or "").split())[:60]
    if not q:
        raise ValueError("검색어가 비어 있어요")
    key = str(shorts_config().get("pexels_api_key") or "").strip()
    if not key:
        raise LookupError("Pexels 키가 없어요 (shorts_config.json 의 pexels_api_key)")
    hit = _PHOTO_CACHE.get(q)
    if hit and hit[0] > time.time() - 6 * 3600:
        return hit[1]
    req = urllib.request.Request(
        "https://api.pexels.com/v1/search?" + urllib.parse.urlencode({"query": q, "orientation": "portrait", "per_page": 30}),
        headers={"Authorization": key, "User-Agent": "flight-shorts/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            j = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise _http_error(e, "Pexels") from None
    out = [
        {"url": p["src"]["original"] + "?auto=compress&cs=tinysrgb&fit=crop&w=1080&h=1920", "by": p.get("photographer", ""), "link": p.get("url", "")}
        for p in j.get("photos", []) if p.get("src", {}).get("original")
    ]
    _PHOTO_CACHE[q] = (time.time(), out)
    return out


def _tts_edge(text: str, voice: str = EDGE_VOICE) -> bytes:
    import asyncio
    import edge_tts

    async def go():
        buf = b""
        async for ch in edge_tts.Communicate(text, voice, rate="+8%").stream():
            if ch["type"] == "audio":
                buf += ch["data"]
        return buf

    return asyncio.run(go())


def _tts_windows(text: str) -> bytes:
    """윈도우 내장 한국어 음성(SAPI, 예: Microsoft Heami)으로 wav 를 만든다. 인터넷/설치 불필요."""
    if os.name != "nt":
        raise RuntimeError("윈도우가 아니라서 내장 음성을 쓸 수 없어요.")
    import tempfile
    fd, out = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    ps = (
        "Add-Type -AssemblyName System.Speech;"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$v=$s.GetInstalledVoices()|Where-Object {$_.VoiceInfo.Culture.Name -eq 'ko-KR'}|Select-Object -First 1;"
        "if(-not $v){exit 3};$s.SelectVoice($v.VoiceInfo.Name);"
        "$s.SetOutputToWaveFile($env:TTS_OUT);$s.Speak($env:TTS_TEXT);$s.Dispose()"
    )
    try:
        p = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            env=dict(os.environ, TTS_OUT=out, TTS_TEXT=text), capture_output=True, timeout=40,
            creationflags=0x08000000,  # 콘솔 창 안 띄우기
        )
        if p.returncode == 3:
            raise RuntimeError("한국어 음성이 설치되어 있지 않아요 (설정 > 시간 및 언어 > 음성)")
        if p.returncode != 0:
            raise RuntimeError("음성 생성 실패")
        return Path(out).read_bytes()
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def tts_audio(text: str, edge_voice: str = EDGE_VOICE):
    """나레이션 음성 생성: 1) edge-tts(자연스러움, 인터넷 필요) 2) 실패하면 윈도우 내장 한국어 음성.
    돌려주는 값: (음성 바이트, 실제로 쓴 목소리 "edge:이름" 또는 "windows"). 둘 다 실패하면 (b"", "")."""
    global _TTS_ERR
    text = text.strip()
    if not text:
        return b"", ""
    key = (edge_voice, text)
    if key in _TTS_CACHE:
        return _TTS_CACHE[key]
    errs = []
    for name, used, fn in (("edge-tts", "edge:" + edge_voice, lambda t: _tts_edge(t, edge_voice)), ("윈도우 음성", "windows", _tts_windows)):
        try:
            data = fn(text)
            if data:
                _TTS_CACHE[key] = (data, used)
                return data, used
            errs.append(f"{name}: 데이터 없음")
        except ImportError:
            errs.append(f"{name}: 설치 안 됨")
        except Exception as e:
            print(f"[TTS] {name} 실패:")
            traceback.print_exc()
            tb = traceback.extract_tb(e.__traceback__)[-1]
            errs.append(f"{name}: {type(e).__name__}: {str(e)[:100]} ({Path(tb.filename).name}:{tb.lineno})")
    _TTS_ERR = " / ".join(errs)
    return b"", ""


def tts_mp3(text: str) -> bytes:
    """기본 목소리로 만든 음성 바이트만 (예전 이름 그대로 남겨 둠)."""
    return tts_audio(text)[0]


def tts_reply(text: str, voice: str = ""):
    """/api/tts 가 돌려줄 내용. 고른 목소리(voice)를 따르되, 안 되면 다른 목소리로 대신 만들고 note 에 이유를 적어요.
    돌려주는 값: ("json", dict) 또는 ("audio", (바이트, 실제 목소리, note)) 또는 ("error", 메시지)."""
    kind, val = parse_voice(voice)
    note = ""
    if kind != "edge" and text:
        has_key = has_eleven_key()
        if kind == "xi" and not has_key:
            note = "ElevenLabs 키가 없어서 기본 무료 음성으로 만들었어요"
        else:
            try:
                j = tts_eleven(text, val if kind == "xi" else None)
                if j:
                    return "json", j
            except Exception as e:
                print("[TTS] ElevenLabs 실패:", e)
                note = f"ElevenLabs 실패해서 기본 음성 사용 ({str(e)[:150]})"
    data, used = tts_audio(text, val if kind == "edge" else edge_default(text))
    if not data:
        return "error", " / ".join(x for x in (note, _TTS_ERR) if x) or "나레이션을 만들 수 없어요."
    if kind == "edge" and used != "edge:" + val:
        note = f"{val} 목소리를 만들지 못해서 윈도우 음성으로 만들었어요"
    return "audio", (data, used, note)


def history(q) -> list:
    """Supabase price_history 에서 같은 노선·날짜의 수집 이력을 가져온다 (키는 서버에서만 사용). 실패하면 빈 목록."""
    try:
        g = lambda k: (q.get(k) or [""])[0]
        dep, arr, d, n = g("dep"), g("arr"), g("dep_date"), int(g("nights"))
        if not (re.fullmatch(r"[A-Z]{3}", dep) and re.fullmatch(r"[A-Z]{3}", arr) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)):
            return []
        cfg = json.loads((BASE / "supabase_config.json").read_text(encoding="utf-8-sig"))
        key = cfg["service_key"].strip()
        qs = urllib.parse.urlencode({
            "select": "price,scanned_at", "dep": "eq." + dep, "arr": "eq." + arr, "nights": f"eq.{n}",
            "dep_date": "eq." + d, "order": "scanned_at.desc", "limit": "10",
        })
        headers = {"apikey": key}
        if key.startswith("eyJ"):
            headers["Authorization"] = "Bearer " + key
        req = urllib.request.Request(cfg["url"].rstrip("/") + "/rest/v1/price_history?" + qs, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []


class Handler(BaseHTTPRequestHandler):
    server_version = "FlightUI/1.0"

    def log_message(self, *args):
        pass  # 콘솔을 조용히

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj, headers=None):
        self._send(code, json.dumps(obj, ensure_ascii=False), headers=headers)

    def do_GET(self):
        if not self._host_ok():
            return self._json(403, {"error": "허용되지 않은 주소입니다."})
        path, _, query = self.path.partition("?")
        if path in STATIC_FILES:
            name, ctype = STATIC_FILES[path]
            data = read_ui_file(name)
            if data is None:
                msg = f"화면 파일 ui/{name} 을 찾지 못했어요. GitHub에서 다시 받아 주세요."
                return self._send(500, msg, "text/plain; charset=utf-8")
            return self._send(200, data, ctype)
        if path == "/api/config":
            return self._json(200, config())
        if path == "/api/status":
            m = re.search(r"since=(\d+)", query)
            return self._json(200, {**RUNNER.status(int(m.group(1)) if m else 0), "laos_running": LAOS_RUNNER.running()})
        if path == "/api/results":
            pull_db()
            return self._json(200, read_results())
        # index.html(폰 대시보드를 PC에서 열 때)은 다른 주소라서 CORS 를 열어 둡니다.
        cors = {"Access-Control-Allow-Origin": "*", "Access-Control-Expose-Headers": "X-TTS-Note, X-TTS-Voice"}
        if path == "/api/tts":
            qs = urllib.parse.parse_qs(query)
            text = (qs.get("text") or [""])[0][:300].strip()
            kind, out = tts_reply(text, (qs.get("voice") or [""])[0])
            if kind == "json":
                return self._json(200, out, cors)
            if kind == "error":
                return self._json(501, {"error": out}, cors)
            data, used, note = out
            ctype = "audio/wav" if data[:4] == b"RIFF" else "audio/mpeg"
            h = {**cors, "X-TTS-Voice": used}
            if note:
                h["X-TTS-Note"] = urllib.parse.quote(note)
            return self._send(200, data, ctype, h)
        if path == "/api/photos":
            try:
                return self._json(200, {"photos": pexels_photos((urllib.parse.parse_qs(query).get("q") or [""])[0])}, cors)
            except (ValueError, LookupError) as e:
                return self._json(400 if isinstance(e, ValueError) else 501, {"error": str(e)}, cors)
            except Exception as e:
                print("[사진] Pexels 실패:", e)
                return self._json(502, {"error": str(e)[:200]}, cors)
        if path == "/api/city_photos/counts":  # 도시별 배경 사진 장수
            qs = urllib.parse.parse_qs(query)
            return self._json(200, {"cities": city_photos.counts(country=(qs.get("country") or ["japan"])[0])}, cors)
        if path == "/api/city_photos":  # 그 도시 배경 사진 (오래 안 쓴 것부터). peek=1 이면 쓴 것으로 적지 않아요
            qs = urllib.parse.parse_qs(query)
            try:
                return self._json(200, city_photos.photos((qs.get("arr") or [""])[0], use=not qs.get("peek")), cors)
            except ValueError as e:
                return self._json(400, {"error": str(e)}, cors)
            except Exception as e:
                print("[배경 사진] 실패:", e)
                return self._json(502, {"error": str(e)[:200]}, cors)
        if path.startswith("/api/city_photo/"):  # 보관함 없이 PC 폴더 사진만 쓸 때
            parts = path.split("/")
            got = city_photos.read_local(parts[3], urllib.parse.unquote(parts[4])) if len(parts) == 5 else None
            if got is None:
                return self._json(404, {"error": "사진이 없어요"})
            return self._send(200, got[0], got[1], cors)
        if path == "/api/ai_photos":  # 쇼츠 배경 AI 그림 목록 (ai_photos.py). 키가 없으면 501 → 화면이 Pexels 사진을 써요
            arr = (urllib.parse.parse_qs(query).get("arr") or [""])[0]
            try:
                return self._json(200, {"photos": ai_photos.photos(arr, cfg=shorts_config())}, cors)
            except (ValueError, LookupError) as e:
                return self._json(400 if isinstance(e, ValueError) else 501, {"error": str(e)}, cors)
            except Exception as e:
                print("[AI 배경] 실패:", e)
                return self._json(502, {"error": str(e)[:200]}, cors)
        if path.startswith("/api/ai_photo/"):  # 모아 둔 AI 그림 한 장 (같은 주소에서 받아야 영상 캔버스에 그릴 수 있어요)
            parts = path.split("/")
            data = ai_photos.read_file(parts[3], parts[4]) if len(parts) == 5 else None
            if data is None:
                return self._json(404, {"error": "그림이 없어요"})
            return self._send(200, data, "image/jpeg", cors)
        if path == "/api/eleven_key":  # 키가 있는지만 알려 줘요 (키 값은 절대 내보내지 않음)
            return self._json(200, {"has": has_eleven_key()})
        if path == "/api/history":
            return self._json(200, {"rows": history(urllib.parse.parse_qs(query))})
        if path == "/api/shorts_uploads":  # 유튜브에 올린 쇼츠 기록 (자동 + PC + 폰), shorts_log.py
            return self._json(200, shorts_log.all_uploads())
        if path == "/api/reels_uploads":  # 인스타그램 릴스로 올린 기록 (자동 + PC + 폰), shorts_log.py kind="instagram"
            return self._json(200, shorts_log.all_uploads("instagram"))
        if path == "/api/instagram":  # 영상 창에 어느 인스타그램 계정으로 올리는지 보여 줘요 (토큰은 내보내지 않음)
            acc = {d: instagram_upload.account(d) for d in ("kr", "jp")}
            return self._json(200, {d: ({"username": a.get("username") or a["ig_id"]} if a else None) for d, a in acc.items()})
        if path == "/api/laos":  # 라오스 결과 (GitHub 매일 검색 + PC 검색)
            return self._json(200, laos_results())
        if path == "/api/laos/status":
            m = re.search(r"since=(\d+)", query)
            return self._json(200, LAOS_RUNNER.status(int(m.group(1)) if m else 0))
        if path == "/api/top":  # 주간 TOP 5 화면 (ui/top.js, top_shorts.py)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
            pull_db()
            try:
                return self._json(200, top_shorts.view(search, q.get("dir", "kr"), q.get("week", ""), q.get("dep", "")))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok():
            return self._json(403, {"error": "허용되지 않은 주소입니다."})
        if self.path.partition("?")[0] == "/api/instagram":
            return self._instagram()
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._json(415, {"error": "JSON만 받을 수 있습니다."})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(length, 100_000)) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"error": "요청 형식이 올바르지 않습니다."})

        if self.path == "/api/top/check":  # TOP 5 에 드는 표를 지금 가격으로 다시 확인 (같은 결과 파일을 쓰니 검색과 동시에는 안 해요)
            if RUNNER.running() or LAOS_RUNNER.running() or daily_search_running():
                return self._json(409, {"error": "지금 항공권 검색이 돌고 있어요. 끝난 뒤 다시 눌러 주세요."})
            try:
                search.SSL_VERIFY = not body.get("insecure_ssl")
                top_shorts.CHECKER.start(search, body.get("dir"), str(body.get("week") or ""), str(body.get("dep") or ""))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except RuntimeError as e:
                return self._json(409, {"error": str(e)})
            return self._json(200, {"ok": True})
        if self.path == "/api/top/uploaded":
            try:
                return self._json(200, top_shorts.record_upload(body))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
        if self.path == "/api/city_photos/open":  # 그 도시 배경 사진 폴더를 탐색기로 열기
            arr = str(body.get("arr") or "").upper() if isinstance(body, dict) else ""
            if arr not in city_photos.cities():
                return self._json(400, {"error": "모르는 공항이에요"})
            d = city_photos.local_dir(arr)
            d.mkdir(parents=True, exist_ok=True)
            try:
                os.startfile(str(d))  # 윈도우
            except AttributeError:
                pass
            return self._json(200, {"folder": str(d)})
        if self.path == "/api/eleven_key":  # 영상 창에서 ElevenLabs 키 저장
            try:
                save_eleven_key(body.get("key") if isinstance(body, dict) else "")
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except OSError as e:
                return self._json(500, {"error": f"shorts_config.json 에 저장하지 못했어요 ({type(e).__name__})"})
            return self._json(200, {"has": True})
        if self.path == "/api/start":
            if top_shorts.CHECKER.running():
                return self._json(409, {"error": "TOP 5 가격을 확인하고 있어요. 끝난 뒤 다시 눌러 주세요."})
            if LAOS_RUNNER.running():
                return self._json(409, {"error": "라오스 검색이 돌고 있어요. 끝난 뒤 다시 눌러 주세요."})
            if daily_search_running():
                return self._json(409, {"error": "하루 한 번 자동 검색이 돌고 있어요. 끝난 뒤 다시 눌러 주세요 (기록: data/daily_search.log)."})
            try:
                cmd = build_command(body)
                RUNNER.start(cmd)
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except RuntimeError as e:
                return self._json(409, {"error": str(e)})
            return self._json(200, {"ok": True})
        if self.path == "/api/stop":
            return self._json(200, {"ok": RUNNER.stop()})
        if self.path == "/api/laos/start":  # 라오스 화면 [검색 시작]
            if any_search_running():
                return self._json(409, {"error": "다른 항공권 검색이 돌고 있어요. 끝난 뒤 다시 눌러 주세요."})
            try:
                LAOS_RUNNER.start(laos_command(body))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except RuntimeError as e:
                return self._json(409, {"error": str(e)})
            return self._json(200, {"ok": True})
        if self.path == "/api/laos/stop":
            return self._json(200, {"ok": LAOS_RUNNER.stop()})
        if self.path == "/api/shorts_uploads":  # 검색 화면에서 유튜브에 올리면 기록 (ui/shorts.js 의 UPLOADS)
            try:
                return self._json(200, shorts_log.record({**body, "how": "pc"}))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
        if self.path == "/api/reels_uploads":  # 검색 화면에서 릴스로 올리면 기록 (ui/shorts.js 의 REELS)
            try:
                return self._json(200, shorts_log.record({**body, "how": "pc"}, kind="instagram"))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
        if self.path == "/api/shutdown":  # [프로그램 끄기] 버튼, stop_flight_ui.vbs
            RUNNER.stop()
            LAOS_RUNNER.stop()
            self._json(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        self._json(404, {"error": "not found"})


    def _instagram(self):
        """영상 창에서 완성된 영상(본문)을 인스타그램 릴스로 올려요. 설명글은 X-Caption 머리글(URL 인코딩).
        인스타그램 처리가 끝날 때까지(몇 분) 기다렸다가 {"ok", "permalink", "username"} 를 돌려줘요."""
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip()
        if ctype not in ("video/mp4", "video/webm"):
            return self._json(415, {"error": "영상(MP4)만 받을 수 있어요."})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > 500 * 1024 * 1024:
            return self._json(413, {"error": "영상 크기가 이상해요."})
        video = self.rfile.read(n)
        lang = (urllib.parse.parse_qs(self.path.partition("?")[2]).get("lang") or ["kr"])[0]
        caption = urllib.parse.unquote(self.headers.get("X-Caption") or "")[:instagram_upload.MAX_CAPTION]
        import requests
        try:
            v = instagram_upload.publish(requests.Session(), video, caption, lang, ctype, say=lambda m: print("[인스타그램]", m.strip()))
        except instagram_upload.InstaError as e:
            return self._json(400, {"error": str(e)})
        except Exception as e:
            print("[인스타그램] 실패:", repr(e))
            return self._json(502, {"error": f"인스타그램에 올리지 못했어요: {e}"})
        return self._json(200, {"ok": True, **v})


# ------------------------------------------------------------------------------
# 화면 파일 (ui/ 폴더의 HTML/CSS/JS)
# ------------------------------------------------------------------------------

UI_DIR = BASE / "ui"

# 주소 -> (ui 폴더 안 파일 이름, Content-Type).
# 여기 적힌 파일만 내보냅니다. 다른 주소로 PC의 다른 파일을 읽을 수 없게 하려는 것입니다.
STATIC_FILES = {
    "/": ("home.html", "text/html; charset=utf-8"),  # 나라 고르기
    "/japan": ("index.html", "text/html; charset=utf-8"),  # 일본 (한국 출발 / 일본 출발 / TOP 5 / 배경 사진)
    "/japan/": ("index.html", "text/html; charset=utf-8"),
    "/laos": ("laos.html", "text/html; charset=utf-8"),  # 라오스 (한국 출발 -> 라오스 / TOP 5 / 배경 사진)
    "/laos/": ("laos.html", "text/html; charset=utf-8"),
    "/laos.js": ("laos.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/shorts.js": ("shorts.js", "text/javascript; charset=utf-8"),
    "/top.js": ("top.js", "text/javascript; charset=utf-8"),
    "/board.js": ("board.js", "text/javascript; charset=utf-8"),
    "/affiliate.js": ("affiliate.js", "text/javascript; charset=utf-8"),  # 숙소 제휴 링크 설정
}


def read_ui_file(name: str):
    """ui 폴더의 화면 파일을 매번 새로 읽는다 (고친 내용이 새로고침만으로 바로 보이게)."""
    try:
        return (UI_DIR / name).read_bytes()
    except OSError:
        return None


def main():
    city_photos.make_folders()  # 배경사진/<공항 도시> 빈 폴더 (사진을 넣을 곳)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    url = f"http://localhost:{PORT}"  # 구글 로그인(유튜브 업로드)은 localhost 주소에서만 허용돼요
    print(f"항공권 검색 화면(나라 고르기): {url}  (끄려면 화면의 [프로그램 끄기] 또는 이 창에서 Ctrl+C)")
    if not os.environ.get("FLIGHT_UI_NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n종료합니다.")
        RUNNER.stop()
        LAOS_RUNNER.stop()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
