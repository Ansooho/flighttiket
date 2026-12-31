#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
새벽 자동 검색이 끝나면, 그날 찾은 최저가로 쇼츠를 만들어 유튜브에 바로 올리고 휴대폰(ntfy)으로 알려 줍니다.

- 방향마다 하루 5개 (settings.json 의 auto_shorts.per_day, 12/31 사용자 요청): 일본행(한국 출발 -> 일본),
  한국행(일본 출발 -> 한국, 일본어 영상), 라오스행(인천 -> 비엔티안, 한국어 영상) 각각 저렴한 순서로.
  일본행·한국행은 그날 자동 검색이 본 날짜(오늘부터 90일 뒤)의 결과에서 노선마다 하나씩, 저렴한 노선부터예요.
  라오스행은 라오스 매일 검색(laos-search.yml, 새벽 3시 40분)과 PC 라오스 검색 결과 가운데, 최근 이틀 안에 찾은
  3일 뒤 이후 출발 표에서 출발일마다 하나씩, 저렴한 날짜부터예요.
  같은 노선·같은 출발일로 예전에 올린 영상이 있으면(숙박·가격이 달라도) 그 표는 건너뛰고, 건너뛴 것은 알림에 적어요. 저장된 가격은 그새 바뀌었을 수 있어서, 영상을 만들기 전에 네이버에서
  그 표를 한 번 더 찾아보고 지금 가격으로 만들어요 (settings.json 의 auto_shorts.laos 로 끌 수 있어요).
- 영상은 PC 검색 화면의 "동영상 만들기"와 똑같이 ui/shorts.js 로 만듭니다. 화면 없이 도는 크롬(또는 엣지)을
  잠깐 띄워 이 파일이 연 작은 로컬 서버(127.0.0.1)의 화면을 열고, 완성된 영상을 받아 옵니다.
  나레이션·사진은 검색 화면과 같은 방식(flight_ui.py 의 /api/tts, /api/photos)으로 만듭니다.
- 업로드는 YouTube Data API 로 이 파일이 직접 합니다. 채널은 언어별로 따로예요.
  한국어 영상(일본행)은 youtube_setup.bat, 일본어 영상(한국행)은 youtube_setup_jp.bat 으로 처음 한 번 구글 로그인을 하면
  youtube_token.json / youtube_token_jp.json 에 그 채널의 업로드 권한(갱신 토큰)이 저장되고, 그 뒤로는 매일 알아서 올립니다.
  일본어 채널 로그인이 없거나 한국어와 같은 채널이면 일본어 영상은 올리지 않고 알려 줘요(한국어 채널에 섞이지 않게).
- 한국어 영상(일본행·라오스행)은 인스타그램 릴스에도 올립니다 (instagram_upload.py, 처음 한 번 instagram_setup.bat). 일본어 영상은 아직 안 올려요.
- 다 올리면(또는 실패하면) ntfy 로 영상 링크(또는 이유)를 보냅니다.
- 설정: settings.json 의 auto_shorts (enabled, privacy, voice, presenter, browser, instagram, no_photo, laos, per_day). 기본은 켜짐, 공개, 방향마다 5개.
- 만든 영상은 data/auto_shorts/ 에 남습니다(업로드에 실패하면 이 파일을 직접 올릴 수 있어요).
- PC 가 꺼져 있어도 GitHub 서버가 대신 만들어 올릴 수 있어요 (.github/workflows/daily-shorts.yml, cloud_secrets.py).
  Supabase 의 업로드 기록을 같이 봐서, 먼저 올린 쪽이 있으면 다른 쪽은 그날 올리지 않아요.
- 기록: data/auto_shorts.log, 오늘 올린 것: data/auto_shorts_state.json

사용법 (저장소 폴더에서):
    python auto_shorts.py --setup        # 한국어 채널 구글 로그인 한 번 (youtube_setup.bat 이 부름)
    python auto_shorts.py --setup --direction jp   # 일본어 채널 로그인 (youtube_setup_jp.bat 이 부름)
    python auto_shorts.py                # 오늘 결과로 만들고 올리기 (daily_search.py 가 검색 뒤 부름)
    python auto_shorts.py --dry-run      # 어떤 표로 만들지만 보여 주고 끝
    python auto_shorts.py --no-upload    # 영상만 만들어 data/auto_shorts/ 에 저장 (시험용)
    python auto_shorts.py --force        # 오늘 이미 올렸어도 다시
"""

import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import flight_settings  # noqa: E402
import shorts_log  # noqa: E402  유튜브에 올린 쇼츠 기록 (검색 화면·폰 대시보드에 "업로드됨" 표시)

DATA_DIR = HERE / "data"
OUT_DIR = DATA_DIR / "auto_shorts"
LOG_FILE = DATA_DIR / "auto_shorts.log"
STATE_FILE = DATA_DIR / "auto_shorts_state.json"
CLIENT_FILE = HERE / "youtube_client.json"   # 구글 클라우드에서 받은 "데스크톱 앱" OAuth 클라이언트 (git 에 안 올라감)
TOKEN_FILE = HERE / "youtube_token.json"     # 로그인 뒤 저장되는 업로드 권한: 한국어 영상(일본행) 채널 (git 에 안 올라감)
TOKEN_FILE_JP = HERE / "youtube_token_jp.json"  # 일본어 영상(한국행) 채널 업로드 권한 (git 에 안 올라감)
SETUP_BAT = {"kr": "youtube_setup.bat", "jp": "youtube_setup_jp.bat", "la": "youtube_setup.bat"}
LANG_NAMES = {"kr": "한국어", "jp": "일본어", "la": "한국어"}
UI_DIR = HERE / "ui"

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?uploadType=media&videoId="

DIR_NAMES = {"kr": "일본행", "jp": "한국행", "la": "라오스행"}  # kr = 한국 출발 -> 일본, jp = 일본 출발 -> 한국, la = 인천 -> 라오스(비엔티안)
LAOS_FRESH_DAYS = 2  # 라오스행은 이만큼 안에 찾은 가격만 (매일 검색이 날짜를 돌아가며 보니까 하루 지난 것도 써요)
LAOS_FROM_DAY = 3    # 라오스행은 오늘부터 3일 뒤 출발부터 (laos_flights.py 의 검색 기간과 같아요)
LAOS_RECHECKS = 4    # 라오스행 표를 네이버에서 다시 찾아보는 최대 횟수 (가격이 바뀌면 다음으로 싼 표를 봐요)


def token_file(direction: str) -> Path:
    """방향별 업로드 권한 파일. 한국어(kr)는 예전 그대로 youtube_token.json, 일본어(jp)는 youtube_token_jp.json."""
    return TOKEN_FILE_JP if direction == "jp" else TOKEN_FILE  # 라오스행(la)은 한국어 채널


def channel_of(tok: dict) -> dict:
    return tok.get("channel") if isinstance(tok.get("channel"), dict) else {}


def token_problem(direction: str, tok: dict, other: dict) -> str:
    """이 방향으로 올리면 안 되는 이유. 괜찮으면 빈 문자열. other: 다른 방향의 업로드 권한."""
    bat = SETUP_BAT[direction]
    if not tok.get("refresh_token"):
        return (f"{LANG_NAMES[direction]} 쇼츠를 올릴 채널 로그인이 아직 없어요. PC에서 {bat} 을 한 번 실행해 "
                f"{'새로 만든 일본어 채널' if direction == 'jp' else '한국어 채널'}을 골라 주세요.")
    mine, theirs = channel_of(tok).get("id"), channel_of(other).get("id")
    if direction == "jp" and mine and mine == theirs:
        return (f"일본어 쇼츠 로그인이 한국어와 같은 「{channel_of(tok).get('title', '')}」 채널이라 올리지 않았어요. "
                f"PC에서 {bat} 을 다시 실행해 새로 만든 일본어 채널을 골라 주세요.")
    return ""
WEEKDAYS = "월화수목금토일"
RENDER_TIMEOUT_SEC = 8 * 60   # 영상 하나 만드는 데 기다리는 최대 시간 (보통 1~2분, GitHub 서버는 몇 분)
RETRY = [5, 15, 30, 60]       # 업로드가 끊겼을 때 다시 시도하는 간격(초)
NO_WINDOW = 0x08000000
IS_WINDOWS = os.name == "nt"


# ------------------------------------------------------------------------------
# 기록·상태
# ------------------------------------------------------------------------------

def say(msg: str):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except (OSError, UnicodeEncodeError):
            pass
    try:
        DATA_DIR.mkdir(exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_json(path: Path, default):
    try:
        v = json.loads(path.read_text(encoding="utf-8-sig"))
        return v if isinstance(v, type(default)) else default
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def done_today(state: dict, today: date, direction: str):
    """오늘 이 방향을 이미 올렸으면 그 기록, 아니면 None."""
    if state.get("date") != today.isoformat():
        return None
    return (state.get("done") or {}).get(direction)


def upload_dir(u: dict, direction_of) -> str:
    """올린 기록의 방향. 라오스 도착이면 "la", 아니면 출발 공항으로 "kr"/"jp" (인천 출발 라오스행을 일본행으로 세지 않게)."""
    import laos_flights
    return "la" if u.get("arr") in laos_flights.LAOS_AIRPORTS else direction_of(u["dep"])


def uploaded_today(uploads: list, today: date, direction: str, direction_of):
    """공유 기록(Supabase)에 오늘 이 방향을 자동으로 올린 것이 있으면 그 기록. PC 와 GitHub 이 같은 날 둘 다 올리지 않게."""
    for u in uploads:
        if u.get("how") != "auto" or upload_dir(u, direction_of) != direction:
            continue
        try:
            at = datetime.fromisoformat(u["uploaded_at"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if at.astimezone().date() == today:  # DB 는 UTC 로 돌려줘서 이 컴퓨터 시각으로 바꿔 봐요
            return u
    return None


def mark_done(state: dict, today: date, direction: str, info: dict) -> dict:
    """오늘 이 방향으로 하나 올렸다고 적어요. done[방향] 은 마지막 것, made[방향] 은 오늘 올린 것 전부."""
    if state.get("date") != today.isoformat():
        state = {"date": today.isoformat(), "done": {}}
    state.setdefault("done", {})[direction] = info
    state.setdefault("made", {}).setdefault(direction, []).append(info)
    return state


def done_count(state: dict, today: date, direction: str) -> int:
    """오늘 이 방향으로 이 컴퓨터가 올린 수 (예전 모양 기록은 1개로 봐요)."""
    if state.get("date") != today.isoformat():
        return 0
    made = (state.get("made") or {}).get(direction)
    return len(made) if isinstance(made, list) else (1 if done_today(state, today, direction) else 0)


def uploaded_today_all(uploads: list, today: date, direction: str, direction_of) -> list:
    """공유 기록(Supabase)에 오늘 이 방향을 자동으로 올린 것 전부."""
    out = []
    for u in uploads:
        if u.get("how") != "auto" or upload_dir(u, direction_of) != direction:
            continue
        try:
            at = datetime.fromisoformat(u["uploaded_at"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if at.astimezone().date() == today:
            out.append(u)
    return out


# ------------------------------------------------------------------------------
# 오늘의 최저가 고르기
# ------------------------------------------------------------------------------

def fare_rows(progress: dict) -> list:
    """progress.json -> [{dep, arr, nights, dep_date(date), price, out_flight, in_flight, scanned_at, partial}]"""
    rows = []
    for key, e in progress.items():
        if not isinstance(e, dict) or not isinstance(e.get("price"), int) or e["price"] <= 0:
            continue
        try:
            dep, arr, n, d = key.split("|")
            rows.append({"dep": dep, "arr": arr, "nights": int(n), "dep_date": date.fromisoformat(d), "price": e["price"],
                         "out_flight": e.get("out_flight", ""), "in_flight": e.get("in_flight", ""),
                         "scanned_at": e.get("scanned_at") or "", "partial": bool(e.get("partial"))})
        except ValueError:
            continue
    return rows


def pick_fares(rows: list, day: date, today: date, direction_of, directions=("kr", "jp"), skip=None) -> dict:
    """방향별로, 오늘 검색한 day 출발 결과 중 가장 싼 왕복 하나. {"kr": row 또는 None, "jp": ...}
    여행사 응답을 다 받기 전 값(partial)은 끝까지 받은 값이 하나도 없을 때만 씁니다.
    skip(row) 가 True 인 표(이미 같은 가격으로 올린 항공권)는 고르지 않습니다."""
    out = {}
    for d in directions:
        cands = [r for r in rows if r["dep_date"] == day and direction_of(r["dep"]) == d
                 and r["scanned_at"][:10] == today.isoformat() and not (skip and skip(r))]
        full = [r for r in cands if not r["partial"]]
        pool = full or cands
        out[d] = min(pool, key=lambda r: (r["price"], r["nights"], r["dep"], r["arr"])) if pool else None
    return out


def pick_many(rows: list, day: date, today: date, direction_of, direction: str, n: int, skip=None, chosen=()) -> tuple:
    """오늘 검색한 day 출발 결과에서 노선마다 가장 저렴한 왕복 하나씩, 저렴한 노선부터 n 개.
    skip(row) 가 기록을 돌려주는 표(같은 노선·같은 출발일로 예전에 올린 것)는 빼요.
    돌려줌: (고른 표들, 건너뛴 [(표, 그때 올린 기록)] — 안 겹쳤으면 골랐을 것만)."""
    cands = [r for r in rows if r["dep_date"] == day and direction_of(r["dep"]) == direction and r["scanned_at"][:10] == today.isoformat()]
    full = [r for r in cands if not r["partial"]]
    best = {}
    for r in (full or cands):  # 노선마다 가장 저렴한 숙박 하나
        k = (r["dep"], r["arr"])
        if k not in best or (r["price"], r["nights"]) < (best[k]["price"], best[k]["nights"]):
            best[k] = r
    picked, skipped = [], []
    for r in sorted(best.values(), key=lambda r: (r["price"], r["nights"], r["dep"], r["arr"])):
        if len(picked) >= n:
            break
        if (r["dep"], r["arr"], r["dep_date"]) in chosen:
            continue
        hit = skip(r) if skip else None
        if hit:
            skipped.append((r, hit))
            continue
        picked.append(r)
    return picked, skipped


def uploaded_day(uploads: list, r: dict):
    """같은 노선·같은 출발일로 예전에 올린 가장 최근 기록 (숙박·가격은 상관없이), 없으면 None."""
    d = r["dep_date"].isoformat() if isinstance(r["dep_date"], date) else str(r["dep_date"])[:10]
    hits = [u for u in uploads if u.get("dep") == r["dep"] and u.get("arr") == r["arr"] and str(u.get("dep_date", ""))[:10] == d]
    return max(hits, key=lambda u: str(u.get("uploaded_at", ""))) if hits else None


def today_auto(u: dict, today: date, mine=()) -> bool:
    """오늘 자동 업로드로 올린 기록인지 (PC 와 GitHub 이 같은 날 차례로 돌 때는 '겹침' 알림을 보내지 않아요).
    mine: 이 컴퓨터가 오늘 올린 영상 ID (상태 파일)."""
    if u.get("video_id") and u.get("video_id") in mine:
        return True
    try:
        at = datetime.fromisoformat(str(u.get("uploaded_at", "")).replace("Z", "+00:00"))
    except ValueError:
        return False
    return u.get("how") == "auto" and at.astimezone().date() == today


def overlap_text(skipped: list, label=lambda c: c, limit: int = 5) -> str:
    """건너뛴 표 알림 글: '인천→비엔티안 4/2 출발 412,000원 (12/18 올림)' 줄들. label(공항 코드) -> 이름."""
    lines = []
    for r, u in skipped[:limit]:
        d = r["dep_date"]
        m, dd = str(u.get("uploaded_at", ""))[5:7], str(u.get("uploaded_at", ""))[8:10]
        when = f"{int(m)}/{int(dd)}" if m.isdigit() and dd.isdigit() else ""
        lines.append(f"{label(r['dep']).split('(')[0]}→{label(r['arr']).split('(')[0]} {d.month}/{d.day} 출발 {r['price']:,}원"
                     + (f" ({when} 올림)" if when else ""))
    more = len(skipped) - limit
    return "\n".join(lines) + (f"\n그 밖에 {more}개" if more > 0 else "")


def laos_fare_rows(doc: dict) -> list:
    """라오스 결과(flight_ui.laos_results(): GitHub 매일 검색 + PC 검색) -> fare_rows 와 같은 모양. 가격 없는 표는 빼요."""
    out = []
    for r in (doc or {}).get("rows", []):
        try:
            if isinstance(r.get("price"), int) and r["price"] > 0:
                out.append({"dep": r["dep"], "arr": r["arr"], "nights": int(r["nights"]), "dep_date": date.fromisoformat(r["dep_date"]),
                            "price": r["price"], "out_flight": r.get("out_flight") or "", "in_flight": r.get("in_flight") or "",
                            "scanned_at": r.get("scanned_at") or "", "partial": bool(r.get("partial"))})
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return out


def pick_laos(rows: list, today: date, skip=None):
    """라오스행 하나: 최근 LAOS_FRESH_DAYS 일 안에 찾은, LAOS_FROM_DAY 일 뒤 이후 출발 표 중 가장 싼 왕복.
    끝까지 받은 값이 있으면 그것만, 같은 가격으로 이미 올린 표(skip)는 빼요."""
    since = (today - timedelta(days=LAOS_FRESH_DAYS - 1)).isoformat()
    import laos_flights
    cands = [r for r in rows if r["dep_date"] >= today + timedelta(days=LAOS_FROM_DAY) and r["scanned_at"][:10] >= since
             and r["nights"] in laos_flights.NIGHTS_DEFAULT and not (skip and skip(r))]  # 숙박은 4~7박만
    pool = [r for r in cands if not r["partial"]] or cands
    return min(pool, key=lambda r: (r["price"], r["dep_date"], r["nights"])) if pool else None


def fare_key(r: dict) -> tuple:
    return (r["dep"], r["arr"], r["nights"], r["dep_date"])


def recheck_fare(search, r: dict, session=None):
    """그 표를 네이버에서 지금 다시 찾아봐요 (끝까지 받기). {"price", "out_flight", "in_flight"} 또는 표가 없어졌으면 None.
    저장된 가격은 몇 시간 사이에 없어질 수 있어요 (2026-12-31: 1/6 비엔티안 29.9만원 표가 오후에 사라져 100만원이 됨)."""
    s = session or search.create_session()
    back = r["dep_date"] + timedelta(days=r["nights"])
    payload = search.build_payload(r["dep"], r["arr"], r["dep_date"], back)
    events, _raw, _partial = search.call_naver_flight_api(s, payload, search.build_referer(r["dep"], r["arr"], r["dep_date"], back), 0)
    best = search.extract_best_fare(events)
    return best if best and isinstance(best.get("price"), (int, float)) and best["price"] > 0 else None


def pick_laos_checked(rows: list, today: date, recheck, skip=None, say=lambda m: None, tries: int = LAOS_RECHECKS):
    """pick_laos 로 고른 표를 recheck(row) 로 지금 가격을 확인해요. 가격이 바뀌었으면 rows 를 고치고 다시 골라요.
    돌려줌: (확인한 표 또는 None, 이유 문자열). recheck 가 실패하면 그 표는 쓰지 않아요."""
    checked = {}
    for _ in range(tries):
        r = pick_laos(rows, today, skip=skip)
        if not r:
            break
        if fare_key(r) in checked:
            return r, ""
        best = recheck(r)
        now = datetime.now().isoformat(timespec="seconds")
        i = rows.index(r)
        if not best:
            say(f"  {r['dep_date']} {r['nights']}박 {r['price']:,}원 표가 지금 네이버에 없어서 다음 표를 봐요.")
            rows.pop(i)
            continue
        fresh = {**r, "price": int(best["price"]), "out_flight": best.get("out_flight") or r["out_flight"],
                 "in_flight": best.get("in_flight") or r["in_flight"], "scanned_at": now, "partial": False}
        if fresh["price"] != r["price"]:
            say(f"  {r['dep_date']} {r['nights']}박 가격이 바뀌었어요: {r['price']:,}원 -> {fresh['price']:,}원")
        rows[i] = fresh
        checked[fare_key(fresh)] = fresh
    left = [x for x in checked.values() if x in rows and not (skip and skip(x))]
    if left:
        return min(left, key=lambda x: (x["price"], x["dep_date"], x["nights"])), ""
    return None, "저장된 비엔티안 표를 지금 네이버에서 찾지 못해서"


def already_uploaded(uploads: list, r: dict):
    """fare_rows 의 한 줄을 같은 노선·날짜·같은 가격으로 이미 올렸으면 그 기록, 아니면 None."""
    hit = shorts_log.find(uploads, {"dep": r["dep"], "arr": r["arr"], "dep_date": r["dep_date"].isoformat(),
                                    "nights": r["nights"], "price": r["price"]})
    return hit if hit and hit.get("price") == r["price"] else None


SAME_CITY = {"HND": "NRT", "GMP": "ICN"}  # 같은 도시의 공항 (ui/shorts.js 의 CITY 와 같은 규칙)


def under_limit(r: dict, weekend_max: int, weekday_max: int) -> bool:
    """기준 금액 이하인지. 가는 날이나 오는 날이 금·토·일이면 주말 기준."""
    back = r["dep_date"] + timedelta(days=r["nights"])
    weekend = r["dep_date"].weekday() in (4, 5, 6) or back.weekday() in (4, 5, 6)
    return r["price"] <= (weekend_max if weekend else weekday_max)


def peers_of(rows: list, r: dict, today: date) -> list:
    """같은 노선 다른 날짜 결과 (영상의 가격 비교용). 어떤 것과 비교할지는 ui/auto.js 가 ui/shorts.js 의 peersOf 로 골라요."""
    return [{"dep": x["dep"], "arr": x["arr"], "nights": x["nights"], "dep_date": x["dep_date"].isoformat(), "price": x["price"],
             "scanned_at": x["scanned_at"]}
            for x in rows if x["dep"] == r["dep"] and x["arr"] == r["arr"] and x["dep_date"] != r["dep_date"] and x["dep_date"] >= today]


def made_before(uploads: list, arr: str) -> int:
    """같은 도시로 이미 올린 쇼츠 수. ui/shorts.js 가 이 수로 주제·색·문장을 바꿔요 (CITY 와 같은 규칙: 하네다=나리타, 김포=인천)."""
    return sum(1 for u in uploads if SAME_CITY.get(u["arr"], u["arr"]) == SAME_CITY.get(arr, arr))


def video_row(r: dict, rows: list, today: date, label, weekend_max: int, weekday_max: int) -> dict:
    """ui/shorts.js 의 SHORTS.make 에 넘길 한 줄 (PC 검색 화면 ui/app.js 의 makeShort 와 같은 모양)."""
    dep_d, ret_d = r["dep_date"], r["dep_date"] + timedelta(days=r["nights"])
    return {
        "dep": r["dep"], "arr": r["arr"], "dn": label(r["dep"]).split("(")[0], "an": label(r["arr"]).split("(")[0],
        "nights": r["nights"], "dep_date": dep_d.isoformat(), "ret_date": ret_d.isoformat(),
        "dwk": WEEKDAYS[dep_d.weekday()], "rwk": WEEKDAYS[ret_d.weekday()], "price": r["price"],
        "out_flight": r["out_flight"], "in_flight": r["in_flight"], "scanned_at": r["scanned_at"],
        "ok": under_limit(r, weekend_max, weekday_max),
        "peers": peers_of(rows, r, today),
    }


def describe(r: dict) -> str:
    """알림·기록용 한 줄: '인천→오사카 3박4일 1/16(토) 출발 198,000원'"""
    d = date.fromisoformat(r["dep_date"])
    return f"{r['dn']}→{r['an']} {r['nights']}박{r['nights'] + 1}일 {d.month}/{d.day}({r['dwk']}) 출발 {r['price']:,}원"


# ------------------------------------------------------------------------------
# 영상 만들기: 로컬 서버 + 화면 없는 크롬
# ------------------------------------------------------------------------------

def find_browser(setting: str = "") -> str:
    """크롬(없으면 엣지) 실행 파일. settings.json 의 auto_shorts.browser 를 먼저 봅니다."""
    cands = [setting] if setting else []
    if IS_WINDOWS:
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
            if base:
                cands.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    for c in cands:
        if c and Path(c).is_file():
            return c
    for name in ("google-chrome", "chrome", "chromium", "chromium-browser", "msedge", "microsoft-edge"):
        hit = shutil.which(name)
        if hit:
            return hit
    return ""


def browser_args(exe: str, url: str, profile: str) -> list:
    return [
        exe, "--headless=new", f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
        "--autoplay-policy=no-user-gesture-required",  # 클릭 없이 나레이션(AudioContext)을 켜려고
        "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
        "--disable-backgrounding-occluded-windows", "--window-size=1200,2100", "--hide-scrollbars", url,
    ]


def make_handler(base):
    """flight_ui.Handler(나레이션·사진·가격 이력)에 자동 만들기 화면과 영상 받기를 붙인 것."""

    class AutoHandler(base):
        def _host_ok(self):
            host = (self.headers.get("Host") or "").lower()
            port = self.server.server_port
            return host in (f"127.0.0.1:{port}", f"localhost:{port}")

        def do_GET(self):
            if not self._host_ok():
                return self._json(403, {"error": "허용되지 않은 주소입니다."})
            path = self.path.partition("?")[0]
            if path in ("/auto", "/auto.js"):
                name, ctype = ("auto.html", "text/html; charset=utf-8") if path == "/auto" else ("auto.js", "text/javascript; charset=utf-8")
                try:
                    return self._send(200, (UI_DIR / name).read_bytes(), ctype)
                except OSError:
                    return self._send(500, f"ui/{name} 이 없어요", "text/plain; charset=utf-8")
            if path == "/auto/job":
                return self._json(200, self.server.job)
            return super().do_GET()

        def do_POST(self):
            # 이 서버는 자동 만들기 전용이라 검색 실행(/api/start) 같은 다른 POST 는 받지 않아요.
            if not self._host_ok():
                return self._json(403, {"error": "허용되지 않은 주소입니다."})
            path = self.path.partition("?")[0]
            n = int(self.headers.get("Content-Length") or 0)
            if path in ("/auto/video", "/auto/cover"):
                if n <= 0 or n > 500 * 1024 * 1024:
                    return self._json(413, {"error": "크기가 이상해요"})
                self.server.files[path.rsplit("/", 1)[1]] = self.rfile.read(n)
                return self._json(200, {"ok": True})
            if path in ("/auto/audio", "/auto/frame", "/auto/encode"):
                try:
                    body = self.rfile.read(n) if 0 < n <= 100 * 1024 * 1024 else b""
                    enc = self.server.encoder
                    if path == "/auto/audio":
                        enc.start(body)
                    elif path == "/auto/frame":
                        enc.frame(body)
                    else:
                        return self._send(200, enc.finish(), "video/mp4")
                    return self._json(200, {"ok": True})
                except (AttributeError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
                    return self._json(500, {"error": f"영상을 묶지 못했어요: {e}"})
            if path == "/auto/done":
                try:
                    self.server.result = json.loads(self.rfile.read(min(n, 2_000_000)) or b"{}")
                except json.JSONDecodeError:
                    self.server.result = {"ok": False, "error": "화면이 보낸 결과를 읽지 못했어요"}
                self._json(200, {"ok": True})
                self.server.finished.set()
                return
            return self._json(404, {"error": "not found"})

    return AutoHandler


class Encoder:
    """화면이 한 장씩 보낸 그림(JPEG)과 소리(WAV)를 ffmpeg 로 30fps MP4 하나로 묶어요."""

    def __init__(self, exe: str):
        self.exe, self.proc, self.dir = exe, None, None

    def start(self, wav: bytes):
        self.close()
        self.dir = Path(tempfile.mkdtemp(prefix="flighttiket-enc-"))
        (self.dir / "a.wav").write_bytes(wav)
        self.err = (self.dir / "err.txt").open("wb")
        self.proc = subprocess.Popen(
            [self.exe, "-y", "-v", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", "30", "-i", "-", "-i", str(self.dir / "a.wav"),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
             "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
             "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(self.dir / "v.mp4")],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self.err)

    def frame(self, jpg: bytes):
        self.proc.stdin.write(jpg)

    def finish(self) -> bytes:
        self.proc.stdin.close()
        code = self.proc.wait(timeout=300)
        self.err.close()
        if code:
            raise RuntimeError((self.dir / "err.txt").read_text("utf-8", "replace")[-200:] or f"ffmpeg {code}")
        data = (self.dir / "v.mp4").read_bytes()
        self.close()
        return data

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        if self.dir:
            self.err.close()
            shutil.rmtree(self.dir, ignore_errors=True)
        self.proc = self.dir = None


def start_server(handler, ffmpeg: str = ""):
    """ffmpeg 를 주면 실시간 녹화 대신 한 장씩 그려서 묶어요. 화면 그리기가 느린 GitHub 서버에서도 끊기지 않게."""
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    srv.job, srv.files, srv.result, srv.finished = {}, {}, None, threading.Event()
    srv.encoder = Encoder(ffmpeg) if ffmpeg else None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def stop_process(proc):
    if proc.poll() is not None:
        return
    if IS_WINDOWS:  # 크롬은 자식 프로세스가 많아서 통째로 끝내요
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def render(srv, exe: str, row: dict, voice: str, privacy: str, timeout: float = RENDER_TIMEOUT_SEC, presenter: str = "auto", no_photo: str = "skip") -> dict:
    """영상 하나를 만들어 {ok, video(bytes), cover, type, meta, silent, missing, status} 또는 {ok: False, error} 로."""
    srv.job = {"row": row, "voice": voice, "privacy": privacy, "presenter": presenter, "steps": bool(srv.encoder), "no_photo": no_photo}
    srv.files, srv.result = {}, None
    srv.finished.clear()
    profile = tempfile.mkdtemp(prefix="flighttiket-chrome-")
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if IS_WINDOWS:
        kw["creationflags"] = NO_WINDOW
    proc = subprocess.Popen(browser_args(exe, f"http://127.0.0.1:{srv.server_port}/auto", profile), **kw)
    try:
        if not srv.finished.wait(timeout):
            return {"ok": False, "error": f"{int(timeout // 60)}분 안에 영상이 완성되지 않았어요"}
        res = dict(srv.result or {})
        if res.get("ok"):
            res["video"] = srv.files.get("video")
            res["cover"] = srv.files.get("cover")
            if not res["video"]:
                return {"ok": False, "error": "완성된 영상 파일을 받지 못했어요"}
        return res
    finally:
        stop_process(proc)
        if srv.encoder:
            srv.encoder.close()
        shutil.rmtree(profile, ignore_errors=True)


# ------------------------------------------------------------------------------
# 구글 로그인 (처음 한 번) 과 토큰
# ------------------------------------------------------------------------------

def read_client(path: Path = None) -> dict:
    """구글 클라우드에서 받은 OAuth 클라이언트 JSON -> {client_id, client_secret, kind}"""
    path = path or CLIENT_FILE
    raw = load_json(path, {})
    for kind in ("installed", "web"):
        c = raw.get(kind)
        if isinstance(c, dict) and c.get("client_id") and c.get("client_secret"):
            return {"client_id": c["client_id"], "client_secret": c["client_secret"], "kind": kind}
    return {}


def pkce_pair():
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def auth_url(client_id: str, redirect: str, state: str, challenge: str) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
        "access_type": "offline", "prompt": "consent select_account", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })


def wait_for_code(state: str, timeout: int = 300):
    """구글 로그인 뒤 브라우저가 돌아오는 주소(http://127.0.0.1:포트/)를 잠깐 열어 code 를 받아요. (redirect, 받는 함수)"""
    box = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if (q.get("state") or [""])[0] != state:
                self.send_response(400)
                self.end_headers()
                return
            box["code"], box["error"] = (q.get("code") or [""])[0], (q.get("error") or [""])[0]
            body = ("<meta charset=utf-8><h2>" + ("로그인 완료! 이 창을 닫고 검은 창으로 돌아가세요." if box["code"]
                                                   else "로그인하지 못했어요: " + box["error"]) + "</h2>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)

    def get():
        srv.timeout = 1
        end = time.time() + timeout
        try:
            while "code" not in box and time.time() < end:
                srv.handle_request()
        finally:
            srv.server_close()
        return box.get("code") or "", box.get("error") or ("시간 초과" if "code" not in box else "")

    return f"http://127.0.0.1:{srv.server_port}/", get


def token_request(session, data: dict, bat: str = "youtube_setup.bat") -> dict:
    r = session.post(TOKEN_URL, data=data, timeout=30)
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code != 200 or "access_token" not in j:
        err = j.get("error") or r.status_code
        if err == "invalid_grant":
            raise RuntimeError(f"구글 로그인이 만료됐거나 취소됐어요. {bat} 을 다시 실행해 주세요"
                               " (구글 클라우드 OAuth 앱이 '테스트' 상태면 7일마다 만료돼요)")
        raise RuntimeError(f"구글 토큰을 받지 못했어요 ({err}: {j.get('error_description', '')})")
    return j


def access_token(session, tok: dict, bat: str = "youtube_setup.bat") -> str:
    j = token_request(session, {"client_id": tok["client_id"], "client_secret": tok["client_secret"],
                                "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"}, bat)
    return j["access_token"]


def my_channel(session, at: str):
    r = session.get(API + "/channels?part=snippet&mine=true", headers={"Authorization": "Bearer " + at}, timeout=30)
    items = r.json().get("items") if r.status_code == 200 else None
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"]} if items else None


SETUP_HELP = """
youtube_client.json 이 없거나 형식이 맞지 않아요. 처음 한 번만 이렇게 만들어 주세요.

 1) https://console.cloud.google.com 에서 지금 쇼츠 업로드에 쓰는 프로젝트를 고릅니다
    (PC 화면의 유튜브 설정에 넣은 클라이언트 ID가 있는 프로젝트, YouTube Data API v3 가 켜져 있는 곳).
 2) API 및 서비스 → 사용자 인증 정보 → + 사용자 인증 정보 만들기 → OAuth 클라이언트 ID
 3) 애플리케이션 유형: "데스크톱 앱" → 만들기 → "JSON 다운로드"
 4) 받은 파일 이름을 youtube_client.json 으로 바꿔 이 폴더에 넣습니다:
      {folder}
 5) API 및 서비스 → OAuth 동의 화면(대상)에서 게시 상태가 "테스트"면 "앱 게시"로 프로덕션으로 바꿔 주세요.
    테스트 상태로 두면 로그인이 7일마다 풀려서 자동 업로드가 멈춰요. (확인되지 않은 앱 경고는 본인만 쓰니 괜찮아요)
 그다음 {bat} 을 다시 실행하세요.
"""


def setup(session=None, direction: str = "kr") -> int:
    import requests
    session = session or requests.Session()
    lang, bat, out = LANG_NAMES[direction], SETUP_BAT[direction], token_file(direction)
    client = read_client()
    if not client:
        print(SETUP_HELP.format(folder=HERE, bat=bat))
        return 1
    if client["kind"] != "installed":
        print("⚠ youtube_client.json 이 '웹 애플리케이션' 클라이언트예요. 로그인 주소가 맞지 않아 실패할 수 있어요.")
        print("  구글 클라우드에서 '데스크톱 앱' 유형으로 새로 만들어 받는 것을 권해요.\n")
    state = secrets.token_urlsafe(16)
    verifier, challenge = pkce_pair()
    redirect, get_code = wait_for_code(state)
    url = auth_url(client["client_id"], redirect, state, challenge)
    which = "새로 만든 일본어 채널" if direction == "jp" else "한국어 쇼츠를 올릴 채널"
    print(f"[{lang} 쇼츠] 브라우저에서 구글 로그인 창을 엽니다. 계정을 고른 뒤 채널 목록에서 「{which}」을 고르고,")
    print("'YouTube 동영상 관리' 권한에 체크해 허용해 주세요. (창이 안 열리면 아래 주소를 브라우저에 붙여 넣으세요)\n")
    print(url + "\n")
    webbrowser.open(url)
    code, err = get_code()
    if not code:
        print(f"로그인하지 못했어요: {err}")
        return 1
    j = token_request(session, {"client_id": client["client_id"], "client_secret": client["client_secret"], "code": code,
                                "code_verifier": verifier, "redirect_uri": redirect, "grant_type": "authorization_code"}, bat)
    if not j.get("refresh_token"):
        print("구글이 업로드 권한(갱신 토큰)을 주지 않았어요. https://myaccount.google.com/permissions 에서 이 앱 접근을 지우고 다시 해 주세요.")
        return 1
    granted = set((j.get("scope") or "").split())
    if SCOPES[0] not in granted:
        print("'YouTube 동영상 관리'(업로드) 권한에 체크하지 않았어요. 다시 실행해서 체크해 주세요.")
        return 1
    ch = my_channel(session, j["access_token"])
    other_dir = "kr" if direction == "jp" else "jp"
    other = channel_of(load_json(token_file(other_dir), {}))
    if ch and other.get("id") and other["id"] == ch["id"]:
        print(f"\n⚠ 「{ch['title']}」 채널은 이미 {LANG_NAMES[other_dir]} 쇼츠를 올리는 채널이에요. 언어별로 채널을 나누려면")
        print(f"  {bat} 을 다시 실행해서 다른 채널을 골라 주세요. (저장하지 않았어요)")
        return 1
    save_json(out, {"client_id": client["client_id"], "client_secret": client["client_secret"],
                    "refresh_token": j["refresh_token"], "channel": ch, "saved_at": datetime.now().isoformat(timespec="seconds")})
    print(f"\n완료! 매일 새벽 자동 검색 뒤 {lang} 쇼츠({DIR_NAMES[direction]})를 "
          f"{('「' + ch['title'] + '」 채널') if ch else '이 계정의 채널'}에 올려요.")
    print(f"업로드 권한은 {out.name} 에 저장했어요. 이 파일은 GitHub 에 올라가지 않아요. 남에게 주지 마세요.")
    return 0


# ------------------------------------------------------------------------------
# 업로드
# ------------------------------------------------------------------------------

def api_error(r) -> RuntimeError:
    reason, msg = "", ""
    try:
        e = r.json()["error"]
        msg = e.get("message", "")
        reason = (e.get("errors") or [{}])[0].get("reason", "")
    except (ValueError, KeyError, TypeError, IndexError):
        pass
    if reason == "quotaExceeded":
        return RuntimeError("오늘 유튜브 API 할당량을 다 썼어요 (내일 다시 돼요)")
    if reason in ("uploadLimitExceeded",):
        return RuntimeError("유튜브 채널의 하루 업로드 한도를 넘었어요")
    if reason == "youtubeSignupRequired":
        return RuntimeError("이 구글 계정에 유튜브 채널이 없어요")
    if r.status_code == 401:
        return RuntimeError("구글 로그인이 풀렸어요. youtube_setup.bat(일본어 채널은 youtube_setup_jp.bat) 을 다시 실행해 주세요")
    return RuntimeError(f"업로드 실패 ({r.status_code} {reason}) {msg[:200]}".strip())


def upload(session, at: str, data: bytes, mime: str, meta: dict, sleep=time.sleep) -> dict:
    """유튜브 재개 가능 업로드. 끊기면 서버가 받은 곳부터 이어 보내요. 올라간 영상(videos 리소스)을 돌려줘요."""
    auth = {"Authorization": "Bearer " + at}
    size = len(data)
    loc, start = None, 0
    for attempt in range(len(RETRY) + 1):
        try:
            if not loc:
                r = session.post(UPLOAD_URL, json=meta, timeout=60, headers={
                    **auth, "X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(size)})
                if r.status_code != 200 or not r.headers.get("Location"):
                    raise api_error(r)
                loc, start = r.headers["Location"], 0
            h = {**auth, "Content-Type": mime}
            if start:
                h["Content-Range"] = f"bytes {start}-{size - 1}/{size}"
            r = session.put(loc, data=data[start:], headers=h, timeout=600)
            if r.status_code in (200, 201):
                return r.json()
            if r.status_code < 500 and r.status_code != 308:
                raise api_error(r)
        except RuntimeError:
            raise
        except Exception as e:  # 연결 끊김 등: 아래에서 다시 시도
            say(f"  업로드가 끊겼어요: {e!r}")
        if attempt == len(RETRY):
            break
        sleep(RETRY[attempt])
        if loc:  # 서버가 어디까지 받았는지 물어봐요
            try:
                q = session.put(loc, headers={**auth, "Content-Range": f"bytes */{size}"}, timeout=60)
                if q.status_code in (200, 201):
                    return q.json()
                if q.status_code == 308:
                    rng = q.headers.get("Range", "")
                    start = int(rng.rsplit("-", 1)[1]) + 1 if rng.startswith("bytes=0-") else 0
                elif q.status_code in (404, 410):
                    loc, start = None, 0  # 세션이 만료됨: 처음부터
            except Exception:
                pass
    raise RuntimeError("연결이 계속 끊겨서 업로드를 멈췄어요")


def check_status(session, at: str, vid: str, tries: int = 18, every: int = 10, sleep=time.sleep) -> dict:
    """유튜브가 영상을 처리할 때까지(최대 3분) 기다렸다가 status 를 돌려줘요."""
    st = {}
    for _ in range(tries):
        sleep(every)
        try:
            r = session.get(f"{API}/videos?part=status,processingDetails&id={vid}",
                            headers={"Authorization": "Bearer " + at}, timeout=30)
            items = r.json().get("items") if r.status_code == 200 else None
        except Exception:
            items = None
        if not items:
            continue
        st = dict(items[0].get("status") or {})
        st["processing"] = (items[0].get("processingDetails") or {}).get("processingStatus", "")
        if st.get("uploadStatus") in ("processed", "rejected", "failed") or st["processing"] in ("succeeded", "failed", "terminated"):
            break
    return st


def problem_of(st: dict, want: str) -> str:
    """올린 뒤 유튜브 상태에서 알려야 할 문제. 없으면 빈 문자열."""
    if st.get("uploadStatus") == "rejected":
        return f"유튜브가 영상을 거부했어요 ({st.get('rejectionReason', '이유 모름')})"
    if st.get("uploadStatus") == "failed" or st.get("processing") in ("failed", "terminated"):
        return f"유튜브가 영상 처리에 실패했어요 ({st.get('failureReason', '이유 모름')})"
    got = st.get("privacyStatus")
    if want == "public" and got and got != "public":
        return ("공개로 올렸는데 유튜브가 비공개로 바꿨어요. 구글 클라우드 프로젝트가 YouTube API 감사를 받지 않으면 "
                "API로 올린 영상은 비공개로만 남아요. YouTube 스튜디오에서 직접 공개로 바꿀 수 있는지 확인해 주세요")
    return ""


THUMB_HINT = ("쇼츠 맞춤 썸네일은 전화번호 인증을 마친 채널만 넣을 수 있고(youtube.com/verify), "
              "하루에 넣을 수 있는 개수도 정해져 있어요")


def post_thumbnail(session, at: str, vid: str, jpg: bytes, sleep=time.sleep) -> tuple:
    """표지 사진을 썸네일로 한 번 올려요. 끊기거나 유튜브 서버 오류면 두 번 더. (성공 여부, 상태 코드, 이유)"""
    code, why = 0, ""
    for n in range(3):
        try:
            r = session.post(THUMB_URL + urllib.parse.quote(vid), data=jpg,
                             headers={"Authorization": "Bearer " + at, "Content-Type": "image/jpeg"}, timeout=60)
            code = r.status_code
            if code == 200:
                return True, code, ""
            try:
                e = r.json().get("error") or {}
                why = ((e.get("errors") or [{}])[0].get("reason") or e.get("message") or "")
            except Exception:
                why = ""
            if code < 500 and code != 429:
                break
        except Exception as e:
            code, why = 0, e.__class__.__name__
        if n < 2:
            sleep(10)
    return False, code, why or str(code)


def thumb_text(res: tuple) -> str:
    ok, code, why = res
    if ok:
        return "썸네일도 넣었어요 (채널 Shorts 탭에 보이기까지 시간이 걸릴 수 있어요)"
    return f"썸네일은 못 넣었어요 ({why})" + (". " + THUMB_HINT if code == 403 else "")


def set_thumbnail(session, at: str, vid: str, jpg: bytes, sleep=time.sleep) -> str:
    """표지 사진을 썸네일로 (영상에는 영향 없음)."""
    return thumb_text(post_thumbnail(session, at, vid, jpg, sleep)) if jpg else ""


# ------------------------------------------------------------------------------
# 알림
# ------------------------------------------------------------------------------

def notify(title: str, message: str, click: str = None, tags=None, priority: int = 3):
    try:
        import ntfy_notify
        if not ntfy_notify.send(title, message, click=click, tags=tags or ["movie_camera"], priority=priority):
            say("  (ntfy 설정이 없어서 알림은 보내지 않았어요)")
    except Exception as e:
        say(f"  알림 전송 실패: {e!r}")


def short_url(vid: str) -> str:
    return "https://youtube.com/shorts/" + urllib.parse.quote(vid)


# ------------------------------------------------------------------------------
# 실행
# ------------------------------------------------------------------------------

def run(day: date = None, today: date = None, force=False, dry_run=False, upload_on=True, session=None, cloud=False) -> int:
    today = today or date.today()
    settings = flight_settings.load_settings()
    cfg = settings["auto_shorts"]
    day = day or today + timedelta(days=settings["daily_search"]["days_out"])
    directions = settings["daily_search"].get("directions") or ["kr"]

    import flight_ui  # 나레이션·사진·가격 이력 (검색 화면 서버와 같은 코드)
    search = flight_ui.search
    rows = fare_rows(search.load_progress())
    log = shorts_log.all_uploads()
    uploads = log["uploads"]  # 자동·PC·폰에서 이미 올린 것
    if cloud and upload_on and log["note"]:  # GitHub 서버에는 PC 기록이 없어서, 공유 기록을 못 읽으면 또 올릴 수 있어요
        msg = f"업로드 기록을 읽지 못해서, 같은 영상을 두 번 올리지 않도록 쇼츠를 올리지 않았어요. {log['note']}"
        say(msg)
        notify("쇼츠 자동 업로드 멈춤", msg, tags=["warning"], priority=4)
        return 2
    per_day = int(cfg.get("per_day", 5))
    state = load_json(STATE_FILE, {})
    mine = {x.get("id") for lst in (state.get("made") or {}).values() for x in lst} if state.get("date") == today.isoformat() else set()
    laos_rows = []
    if cfg.get("laos", True):  # 라오스행 (인천 -> 비엔티안). GitHub 매일 검색 결과 + PC 라오스 검색 결과
        try:
            laos_rows = laos_fare_rows(flight_ui.laos_results())
        except Exception as e:
            say(f"[{DIR_NAMES['la']}] 라오스 가격을 읽지 못했어요: {e}")
        directions = [*directions, "la"]

    jobs = []
    for d in directions:
        name = DIR_NAMES[d]
        shared = [] if force or dry_run or not upload_on else uploaded_today_all(uploads, today, d, search.direction_of)
        have = 0 if force or dry_run or not upload_on else max(len(shared), done_count(state, today, d))
        need = per_day - have
        if need <= 0:
            last = (shared[-1].get("video_id") if shared else (done_today(state, today, d) or {}).get("id", "")) or ""
            say(f"[{name}] 오늘 몫 {per_day}개를 이미 자동으로 올렸어요: {short_url(last)} (다시 하려면 --force)")
            continue
        if have:
            say(f"[{name}] 오늘 {have}개를 이미 올려서 {need}개만 더 만들어요.")
        if d == "la":
            jobs += laos_jobs(search, laos_rows, uploads, today, need, dry_run, mine)
            continue
        picked, skipped = pick_many(rows, day, today, search.direction_of, d, need, skip=lambda r: uploaded_day(uploads, r))
        skipped = [x for x in skipped if not today_auto(x[1], today, mine)]  # 오늘 자동으로 올린 것은 겹침이 아니에요
        if skipped:
            say(f"[{name}] 예전에 같은 노선·출발일로 올린 영상이 있어서 건너뛴 표 {len(skipped)}개:\n" + overlap_text(skipped, search.airport_label))
            if not dry_run:
                notify(f"겹쳐서 건너뜀 · {name}", f"예전에 올린 영상과 노선·출발일이 같아서 이 표는 올리지 않았어요.\n"
                       + overlap_text(skipped, search.airport_label), tags=["repeat"])
        if not picked:
            if pick_many(rows, day, today, search.direction_of, d, need)[0]:
                say(f"[{name}] {day} 출발 항공권은 모두 예전에 올린 노선·날짜라 쇼츠를 만들지 않아요.")
                continue
            say(f"[{name}] {day} 출발 결과가 오늘 검색에 없어서 쇼츠를 만들지 않아요.")
            if not dry_run:
                notify(f"쇼츠 건너뜀 · {name}", f"오늘 검색에 {day:%m/%d} 출발 {name} 결과가 없어서 영상을 만들지 않았어요.",
                       tags=["warning"])
            continue
        for r in picked:
            row = video_row(r, rows, today, search.airport_label, search.WEEKEND_MAX_PRICE, search.WEEKDAY_MAX_PRICE)
            row["made"] = made_before(uploads, row["arr"]) + sum(1 for _, x in jobs if SAME_CITY.get(x["arr"], x["arr"]) == SAME_CITY.get(row["arr"], row["arr"]))
            say(f"[{name}] {describe(row)}" + (" (빠른 확인 값)" if r["partial"] else ""))
            jobs.append((d, row))
    if dry_run or not jobs:
        return 0

    # 언어별 채널: 한국어(일본행)는 youtube_token.json, 일본어(한국행)는 youtube_token_jp.json
    toks = {d: load_json(token_file(d), {}) for d in ("kr", "jp")}
    toks["la"] = toks["kr"]  # 라오스행도 한국어 채널
    # 인스타그램 릴스: 한국어 영상만, instagram_setup.bat 을 한 번 했을 때 (settings.json 의 auto_shorts.instagram 으로 끌 수 있어요)
    ig = None
    if upload_on and cfg.get("instagram", True):
        import instagram_upload as ig
    ig_ready = {d: bool(ig and ig.account(d)) for d in ("kr", "jp")}
    ig_ready["la"] = ig_ready["kr"]  # 라오스행도 한국어 인스타그램 계정
    if ig and not ig_ready["kr"] and any(d in ("kr", "la") for d, _ in jobs):
        say(f"[{DIR_NAMES['kr']}] 인스타그램 계정이 아직 없어서 릴스는 올리지 않아요 ({ig.SETUP_BAT} 를 한 번 실행하면 올려요).")
    if upload_on:
        ready = []
        for d, row in jobs:
            why = token_problem(d, toks[d], toks["jp" if d == "kr" else "kr"])
            if why:
                say(f"[{DIR_NAMES[d]}] {why}")
                notify(f"쇼츠 자동 업로드 준비 필요 · {DIR_NAMES[d]}", why, tags=["warning"], priority=4)
                if ig_ready[d]:  # 유튜브는 못 올려도 인스타그램에는 올려요
                    ready.append((d, row, False))
            else:
                ready.append((d, row, True))
        if not ready:
            return 2
        missing = sum(1 for x in ready if x[2]) < len(jobs)
        jobs = ready
    else:
        missing = False
        jobs = [(d, row, False) for d, row in jobs]
    exe = find_browser(cfg["browser"])
    if not exe:
        msg = "크롬이나 엣지를 찾지 못해서 영상을 만들 수 없어요. settings.json 의 auto_shorts.browser 에 chrome.exe 경로를 적어 주세요."
        say(msg)
        notify("쇼츠 자동 만들기 실패", msg, tags=["warning"], priority=4)
        return 2

    if session is None:
        import requests
        session = requests.Session()
    srv = start_server(make_handler(flight_ui.Handler), (shutil.which("ffmpeg") or "") if cloud else "")
    code = 2 if missing else 0
    try:
        for d, row, yt_ok in jobs:
            name = DIR_NAMES[d]
            what = describe(row)
            say(f"[{name}] 영상 만드는 중... ({Path(exe).name})")
            res = render(srv, exe, row, cfg["voice"], cfg["privacy"], presenter=cfg["presenter"], no_photo=cfg.get("no_photo", "skip"))
            if not res.get("ok"):
                code = 1
                err = str(res.get("error") or "")
                if "배경 사진이 없어서" in err:  # settings.json 의 auto_shorts.no_photo = "skip"
                    say(f"[{name}] 건너뜀: {err}")
                    where = ("PC 검색 화면의 라오스 > 배경 사진(폴더 열기)에서" if d == "la"
                             else "PC 의 배경사진 폴더나 폰 대시보드의 '배경 사진'에서")
                    notify(f"쇼츠 건너뜀 · {name}", f"{what}\n{err}\n({where} 넣을 수 있어요)", tags=["camera"], priority=4)
                    continue
                say(f"[{name}] 영상 만들기 실패: {err}")
                notify(f"쇼츠 만들기 실패 · {name}", f"{what}\n{err}", tags=["warning"], priority=4)
                continue
            ext = "mp4" if "mp4" in (res.get("type") or "") else "webm"
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            out = OUT_DIR / f"{today:%Y%m%d}_{d}_{row['dep']}-{row['arr']}_{row['dep_date'].replace('-', '')}.{ext}"
            out.write_bytes(res["video"])
            say(f"[{name}] 영상 완성: {out.name} ({len(res['video']) / 1e6:.1f}MB) · {res.get('status', '')[:300]}")
            if res.get("silent") or res.get("missing"):
                code = 1
                why = "목소리가 없는" if res.get("silent") else "목소리가 일부 빠진"
                say(f"[{name}] {why} 영상이라 올리지 않았어요.")
                notify(f"쇼츠 업로드 안 함 · {name}", f"{what}\n{why} 영상이라 올리지 않았어요. 영상은 PC의 data/auto_shorts/{out.name} 에 있어요.",
                       tags=["warning"], priority=4)
                continue
            if not upload_on:
                continue
            caption = ig.caption_of(res.get("meta") or {}) if ig_ready[d] else ""
            if not yt_ok:
                if not post_reel(session, ig, name, what, res, caption, out, row):
                    code = 1
                continue
            tok = toks[d]
            chn = channel_of(tok).get("title", "")
            meta = res.get("meta") or {}
            meta.setdefault("status", {})["privacyStatus"] = cfg["privacy"]
            meta["status"]["selfDeclaredMadeForKids"] = False
            try:
                at = access_token(session, tok, SETUP_BAT[d])
                say(f"[{name}] 유튜브" + (f" 「{chn}」 채널" if chn else "") + "에 올리는 중...")
                v = upload(session, at, res["video"], res.get("type") or "video/webm", meta)
                vid = v["id"]
                state = mark_done(load_json(STATE_FILE, {}), today, d, {"id": vid, "what": what, "at": datetime.now().isoformat(timespec="seconds")})
                save_json(STATE_FILE, state)
                try:  # 검색 화면·폰 대시보드에 "업로드됨" 으로 보이게
                    note = shorts_log.record(shorts_log.entry(row, vid, "auto", cfg["privacy"], chn))["note"]
                    if note:
                        say(f"  (업로드 기록은 {'이 서버' if cloud else 'PC'}에만 남겼어요: {note})")
                except Exception as e:
                    say(f"  (업로드 기록을 남기지 못했어요: {e})")
                # 썸네일은 올리자마자 한 번 넣고, 유튜브 처리가 끝나면 한 번 더 넣어요
                # (쇼츠는 처리 전에 넣은 썸네일이 적용 안 될 수 있어요. 거절됐으면 다시 해도 같아서 한 번만).
                cover = res.get("cover")
                early = post_thumbnail(session, at, vid, cover) if cover else None
                st = check_status(session, at, vid)
                problem = problem_of(st, cfg["privacy"])
                thumb = ""
                if early and early[0] and not problem.startswith("유튜브가 영상을"):
                    again = post_thumbnail(session, at, vid, cover)
                    thumb = thumb_text(again if again[0] else early)
                elif early:
                    thumb = thumb_text(early)
                priv = {"public": "공개", "unlisted": "일부 공개", "private": "비공개"}.get(st.get("privacyStatus") or cfg["privacy"], "")
                say(f"[{name}] 업로드 완료 ({priv}): {short_url(vid)}" + (f" · {thumb}" if thumb else "") + (f" · ⚠ {problem}" if problem else ""))
                if problem:
                    code = 1
                    notify(f"쇼츠 올렸지만 확인 필요 · {name}", f"{what}\n{problem}\n{short_url(vid)}" + (f"\n{thumb}" if thumb else ""),
                           click=short_url(vid), tags=["warning"], priority=4)
                else:
                    notify(f"쇼츠 올렸어요 · {name}", f"{what}\n{priv}" + (f" · 「{chn}」" if chn else "") + f" · {short_url(vid)}"
                           + (f"\n{thumb}" if thumb else ""), click=short_url(vid))
            except Exception as e:
                code = 1
                say(f"[{name}] 업로드 실패: {e}")
                notify(f"쇼츠 업로드 실패 · {name}", f"{what}\n{e}\n영상은 PC의 data/auto_shorts/{out.name} 에 있어요.",
                       tags=["warning"], priority=4)
            if ig_ready[d] and not post_reel(session, ig, name, what, res, caption, out, row):
                code = 1
    finally:
        srv.shutdown()
        srv.server_close()
    return code


def laos_jobs(search, laos_rows: list, uploads: list, today: date, n: int, dry_run: bool, mine=()) -> list:
    """라오스행 쇼츠 최대 n 개 [("la", row), ...]. 출발일마다 하나씩, 저렴한 날짜부터.
    같은 출발일로 예전에 올린 영상이 있으면 건너뛰고 알려요. 고른 표는 네이버에서 지금 가격을 다시 확인해요 (dry_run 이면 저장된 값만)."""
    import laos_flights
    d, name = "la", DIR_NAMES["la"]
    names = {"ICN": "인천", **laos_flights.LAOS_AIRPORTS}
    label = lambda c: names.get(c, c)  # noqa: E731
    days = set()   # 이번에 고른 출발일 (같은 날짜를 두 번 올리지 않게)
    skipped = {}   # 출발일 -> (표, 예전 기록): 안 겹쳤으면 골랐을 것
    def skip(r):
        if r["dep_date"] in days:
            return True
        hit = uploaded_day(uploads, r)
        if hit:
            if r["dep_date"] not in skipped or r["price"] < skipped[r["dep_date"]][0]["price"]:
                skipped[r["dep_date"]] = (r, hit)
            return True
        return False

    def recheck(row):
        try:
            return recheck_fare(search, row)
        except Exception as e:  # 확인 못 한 표는 쓰지 않아요 (틀린 가격으로 올리지 않게)
            say(f"  다시 확인 실패 ({row['dep_date']} {row['nights']}박): {e}")
            return None

    if not pick_laos(laos_rows, today):
        why = "최근 이틀 안에 찾은 비엔티안 직항 가격이 없어서"
        say(f"[{name}] {why} 쇼츠를 만들지 않아요.")
        if not dry_run:
            notify(f"쇼츠 건너뜀 · {name}", f"{why} 라오스 영상을 만들지 않았어요.", tags=["warning"])
        return []
    out, why = [], ""
    for _ in range(n):
        if dry_run:
            r = pick_laos(laos_rows, today, skip=skip)
        else:
            if not out:
                say(f"[{name}] 고른 표의 지금 가격을 네이버에서 다시 확인해요...")
            r, why = pick_laos_checked(laos_rows, today, recheck, skip=skip, say=say)
        if not r:
            break
        days.add(r["dep_date"])
        row = video_row(r, laos_rows, today, label, search.WEEKEND_MAX_PRICE, search.WEEKDAY_MAX_PRICE)
        row["ok"] = False  # 금액 기준은 일본 노선용이라 라오스에는 안 써요
        row["made"] = made_before(uploads, row["arr"]) + len(out)
        say(f"[{name}] {describe(row)}" + ("" if dry_run else " (방금 네이버에서 확인한 가격)"))
        out.append((d, row))
    # 알릴 것: 안 겹쳤으면 골랐을 표 (다 골랐으면 고른 것 중 가장 비싼 것보다 저렴했던 것만)
    top = max(rw["price"] for _, rw in out) if len(out) >= n else None
    worth = sorted((x for x in skipped.values() if (top is None or x[0]["price"] <= top) and not today_auto(x[1], today, mine)),
                   key=lambda x: x[0]["price"])
    if worth:
        text = overlap_text(list(worth), label)
        say(f"[{name}] 예전에 같은 출발일로 올린 영상이 있어서 건너뛴 표 {len(worth)}개:\n{text}")
        if not dry_run:
            notify(f"겹쳐서 건너뜀 · {name}", f"예전에 올린 영상과 출발일이 같아서 이 표는 올리지 않았어요.\n{text}", tags=["repeat"])
    if not out:
        if skipped:
            say(f"[{name}] 최근 이틀 안에 찾은 비엔티안 표가 모두 예전에 올린 출발일이라 쇼츠를 만들지 않아요.")
            return []
        why = why or "지금 네이버에 있는 비엔티안 직항 표를 찾지 못해서"
        say(f"[{name}] {why} 쇼츠를 만들지 않아요.")
        if not dry_run:
            notify(f"쇼츠 건너뜀 · {name}", f"{why} 라오스 영상을 만들지 않았어요.", tags=["warning"])
    return out


def post_reel(session, ig, name: str, what: str, res: dict, caption: str, out: Path, row: dict = None) -> bool:
    """만든 영상을 인스타그램 릴스로 올리고 알림. 잘 되면 True. row 가 있으면 결과 표에 "인스타 올림" 으로 보이게 기록해요."""
    try:
        say(f"[{name}] 인스타그램 릴스로 올리는 중...")
        v = ig.publish(session, res["video"], caption, "kr", res.get("type") or "video/mp4", say=say)
    except Exception as e:
        say(f"[{name}] 인스타그램 업로드 실패: {e}")
        notify(f"릴스 업로드 실패 · {name}", f"{what}\n{e}\n영상은 PC의 data/auto_shorts/{out.name} 에 있어요.",
               tags=["warning"], priority=4)
        return False
    who = f"@{v['username']}" if v.get("username") else "인스타그램"
    if row and v.get("id"):
        try:  # 검색 화면·폰 대시보드 결과 표에 "📷 인스타 올림" 으로 보이게
            ent = shorts_log.entry(row, str(v["id"]), "auto", "", f"@{v['username']}" if v.get("username") else "", v.get("permalink") or "")
            note = shorts_log.record(ent, kind="instagram")["note"] if ent else ""
            if note:
                say(f"  (릴스 기록은 이 컴퓨터에만 남겼어요: {note})")
        except Exception as e:
            say(f"  (릴스 기록을 남기지 못했어요: {e})")
    say(f"[{name}] 릴스 올림 ({who}): {v.get('permalink') or v.get('id')}")
    notify(f"릴스 올렸어요 · {name}", f"{what}\n{who}" + (f" · {v['permalink']}" if v.get("permalink") else ""),
           click=v.get("permalink") or None, tags=["camera"])
    return True


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="오늘 최저가로 쇼츠를 만들어 유튜브에 올리고 알림")
    p.add_argument("--setup", action="store_true", help="구글 로그인 한 번 (업로드 권한 저장)")
    p.add_argument("--direction", choices=["kr", "jp"], default="kr",
                   help="--setup 과 함께: kr = 한국어 쇼츠 채널(기본), jp = 일본어 쇼츠 채널")
    p.add_argument("--day", help="출발일 (YYYY-MM-DD). 기본은 자동 검색이 본 날짜(오늘 + days_out)")
    p.add_argument("--dry-run", action="store_true", help="어떤 표로 만들지만 보여 주고 끝")
    p.add_argument("--no-upload", action="store_true", help="영상만 만들어 data/auto_shorts/ 에 저장")
    p.add_argument("--force", action="store_true", help="오늘 이미 올렸어도 다시")
    p.add_argument("--cloud", action="store_true", help="GitHub 서버에서 돌 때: 공유 업로드 기록을 못 읽으면 올리지 않음")
    p.add_argument("--if-enabled", action="store_true", help="settings.json 에서 auto_shorts.enabled 가 false 면 아무것도 안 함")
    args = p.parse_args(argv)
    if args.setup:
        return setup(direction=args.direction)
    if args.if_enabled and not flight_settings.load_settings()["auto_shorts"]["enabled"]:
        say("settings.json 에서 쇼츠 자동 업로드가 꺼져 있어요 (auto_shorts.enabled).")
        return 0
    day = None
    if args.day:
        try:
            day = date.fromisoformat(args.day)
        except ValueError:
            p.error("--day 는 2027-01-16 처럼 적어 주세요.")
    try:
        return run(day=day, force=args.force, dry_run=args.dry_run, upload_on=not args.no_upload, cloud=args.cloud)
    except Exception as e:  # 창 없이 돌 때도 이유가 기록과 알림에 남게
        say(f"쇼츠 자동 만들기 실패: {e!r}")
        notify("쇼츠 자동 만들기 실패", f"{e}", tags=["warning"], priority=4)
        return 1


if __name__ == "__main__":
    sys.exit(main())
