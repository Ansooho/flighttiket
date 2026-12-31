#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
검색 설정을 한곳에서 읽습니다.

- 기본값은 아래 DEFAULTS 에 있습니다. settings.json 이 없으면 이 값 그대로 돌아갑니다.
- 바꾸고 싶은 값만 같은 폴더의 settings.json 에 적으면 그 값이 기본값을 덮어씁니다.
  settings.example.json 을 settings.json 으로 복사해서 고치면 편합니다.
- settings.json 은 .gitignore 에 들어 있어서 자동 업데이트(git pull)를 막지 않고, 덮어써지지도 않습니다.
- 명령줄 옵션(--weekend-max 등)은 settings.json 보다 우선합니다.
- 잘못 적은 값은 경고만 남기고 기본값을 씁니다. 비밀 키(supabase_config.json)는 여기에 넣지 마세요.

표준 라이브러리만 씁니다.
"""

import copy
import json
import logging
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTINGS_FILE = HERE / "settings.json"

log = logging.getLogger("flight_settings")

DEFAULTS = {
    # 출발·도착 공항: {"코드": "이름"}
    "domestic_airports": {
        "ICN": "인천",
        "GMP": "김포",
        "PUS": "부산(김해)",
        "TAE": "대구",
        "CJJ": "청주",
    },
    "japan_airports": {
        "FUK": "후쿠오카",
        "KIX": "오사카(간사이)",
        "NRT": "도쿄(나리타)",
        "CTS": "삿포로",
        "OKA": "오키나와",
        "NGO": "나고야",
        "OIT": "오이타",
        "KMJ": "구마모토",
        "HND": "도쿄(하네다)",
        "UKB": "고베",
        "HIJ": "히로시마",
        "FSZ": "시즈오카",
        "MYJ": "마쓰야마",
        "TAK": "다카마쓰",
        "KOJ": "가고시마",
        "KKJ": "기타큐슈",
        "SDJ": "센다이",
        "HSG": "사가",
        "YGJ": "요나고",
    },
    "trip_nights": [2, 3],          # 숙박일수 (2박3일, 3박4일)
    "days_ahead": 30,               # 오늘부터 며칠 뒤를 검색 시작일로 할지
    "search_days": 1,               # 시작일부터 며칠치를 검색할지
    # 금액 기준 (원, 성인 1명 왕복 총액). 출발일 또는 귀국일이 금·토·일이면 주말 기준.
    "weekend_max_price": 200000,
    "weekday_max_price": 150000,
    # 호출 간격과 재시도
    "request_delay_sec": 1.8,       # 정상 호출 사이 최소 대기
    "backoff_on_error_sec": 30,     # 429/503 응답 뒤 다시 시도하기까지 대기
    "max_retries_per_call": 3,      # 한 건에서 오류가 날 때 다시 시도하는 횟수
    "connect_timeout_sec": 10,      # 접속 제한 시간
    "read_timeout_sec": 45,         # 응답이 이 시간 넘게 멈추면 끊고 다시 시도
    # 실행 규모
    "workers": 3,                   # 동시에 보낼 검색 수
    "max_calls_per_run": 200,       # 한 번 실행에서 최대 호출 수
    "refresh_days": 3,              # 이보다 오래된 결과는 다시 검색
    "coarse_step": 4,               # (전체 검색이 아닐 때) 1차 검색 날짜 간격
    "refine_top": 15,               # (전체 검색이 아닐 때) 2차로 촘촘히 볼 싼 날짜 수
    "smart_top": 10,                # (전체 검색일 때) 다른 숙박일수를 볼 싼 날짜 수, 0이면 끔
    "retry_passes": 1,              # 실패한 건을 마지막에 다시 시도하는 횟수
    # 2단계 검색: 1단계는 건당 quick_seconds 초만 받고 끊고(대부분 최저가는 몇 초 안에 나옴),
    # 2단계는 1단계 값이 기준 금액 x exact_margin 이하이거나 가장 싼 exact_top 건만 끝까지 기다려 정확한 값을 받는다.
    "quick_seconds": 15,            # 1단계 건당 대기(초). 0이면 2단계 없이 예전처럼 매번 끝까지 기다림
    "exact_margin": 1.15,           # 기준 금액의 몇 배 이하면 2단계로 정확히 다시 볼지
    "exact_top": 5,                 # 기준과 상관없이 2단계로 정확히 다시 볼 가장 싼 건 수
    # 검색 화면(flight_ui.py)을 처음 열 때 고른 상태
    "ui_defaults": {
        "airports": ["ICN"],
        "destinations": ["FUK"],
        "nights": [2, 3],
        "days_ahead": 1,
        "days": 30,
    },
    # 하루 한 번 자동 검색(daily_search.py): 모든 노선(출발 x 도착)을 매일,
    # 오늘부터 days_out 일 뒤인 날짜 하루만 검색 (12/31 사용자 요청: 90일 뒤, 날마다 하루씩 뒤로)
    "daily_search": {
        "time": "09:00",            # 작업 스케줄러에 등록할 시각 (daily_search_setup.bat 이 씀)
        "days_out": 90,             # 오늘부터 이 날수 뒤인 날짜를 검색 (예전 horizon_days 30 은 안 써요)
        "nights": [2, 3, 4],        # 자동 검색이 볼 숙박일수 (2박3일, 3박4일, 4박5일)
        "max_calls": 500,           # 방향 하나당 하루 최대 호출 수 (직항 있는 48개 노선 x 2·3·4박이면 보통 150회쯤)
        # 검색할 방향: "kr" 한국 출발 -> 일본 도착, "jp" 일본 출발 -> 한국 도착 (공항 목록의 출발·도착을 맞바꿈).
        # 둘 다 두면 하루 호출 수가 두 배가 되고, 호출 한도도 방향 수만큼 곱해서 씁니다.
        "directions": ["kr", "jp"],
    },
    # 자동 검색이 끝나면 방향별 최저가로 쇼츠를 만들어 유튜브에 올리기(auto_shorts.py).
    # 처음 한 번 youtube_setup.bat 으로 구글 로그인을 해야 올라가요.
    "auto_shorts": {
        "enabled": True,            # false 면 자동 검색 뒤에 쇼츠를 만들지 않아요
        "privacy": "public",        # "public" 공개, "unlisted" 일부 공개, "private" 비공개
        "voice": "",                # 나레이션 목소리 (영상 창의 목소리 값, 예 "edge:ko-KR-InJoonNeural"). 비우면 기본
        "presenter": "auto",        # 설명하는 그림 진행자. "auto" 목소리에 맞춰, "male" 남성, "female" 여성, "off" 없음
        "browser": "",              # 영상을 만들 크롬/엣지 실행 파일 경로. 비우면 알아서 찾아요
        "instagram": True,          # 한국어 영상을 인스타그램 릴스에도 올려요 (instagram_setup.bat 을 한 번 해야 올라가요)
        "no_photo": "skip",         # 그 도시 배경 사진(배경사진 폴더·대시보드에서 넣은 것)이 없을 때: "skip" 안 만들고 알림, "pexels" 예전 사진으로 만들기
        "laos": True,               # 라오스(인천 -> 비엔티안) 최저가 쇼츠도 만들어 올려요 (한국어 채널·인스타그램)
        "per_day": 5,               # 방향마다 하루에 올릴 쇼츠 수 (일본행·한국행·라오스행 각각, 12/31 사용자 요청 5개. 릴스도 같은 수)
    },
    # Supabase price_history 에 partial(boolean) 열을 직접 만들었을 때만 true 로 바꾸세요.
    # false 면 부분 결과 표시는 올리지 않습니다(열이 없는 테이블에 보내면 업로드가 실패하므로).
    "db_upload_partial": False,
}

# 숫자 설정의 최솟값. 이보다 작거나 숫자가 아니면 기본값을 씁니다.
_MIN = {
    "days_ahead": 0,
    "search_days": 1,
    "weekend_max_price": 0,
    "weekday_max_price": 0,
    "request_delay_sec": 0,
    "backoff_on_error_sec": 0,
    "max_retries_per_call": 0,
    "connect_timeout_sec": 1,
    "read_timeout_sec": 1,
    "workers": 1,
    "max_calls_per_run": 0,
    "refresh_days": 0,
    "coarse_step": 1,
    "refine_top": 0,
    "smart_top": 0,
    "retry_passes": 0,
    "quick_seconds": 0,
    "exact_margin": 1,
    "exact_top": 0,
}
_FLOAT_KEYS = {"quick_seconds", "exact_margin", "request_delay_sec", "backoff_on_error_sec", "connect_timeout_sec", "read_timeout_sec"}
_AIRPORT_RE = re.compile(r"[A-Z]{3}")


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_airports(v):
    if not isinstance(v, dict) or not v:
        return None
    out = {}
    for code, name in v.items():
        code = str(code).strip().upper()
        if not _AIRPORT_RE.fullmatch(code) or not isinstance(name, str) or not name.strip():
            return None
        out[code] = name.strip()
    return out


def _check_int_list(v, lo, hi):
    if not isinstance(v, list) or not v:
        return None
    if not all(isinstance(x, int) and not isinstance(x, bool) and lo <= x <= hi for x in v):
        return None
    return sorted(set(v))


def _check_code_list(v):
    if not isinstance(v, list) or not v:
        return None
    out = [str(x).strip().upper() for x in v]
    return out if all(_AIRPORT_RE.fullmatch(x) for x in out) else None


def _check(key, value):
    """올바른 값이면 (정리된) 값을, 아니면 None 을 돌려준다."""
    if key in ("domestic_airports", "japan_airports"):
        return _check_airports(value)
    if key == "trip_nights":
        return _check_int_list(value, 1, 7)
    if key == "db_upload_partial":
        return value if isinstance(value, bool) else None
    if key in ("ui_defaults", "daily_search", "auto_shorts"):
        return value if isinstance(value, dict) else None
    if key in _MIN:
        if not _is_number(value) or value < _MIN[key]:
            return None
        if key in _FLOAT_KEYS:
            return float(value) if isinstance(value, float) else value
        return int(value) if float(value).is_integer() else None
    return None


def _check_ui_defaults(raw, base):
    out = copy.deepcopy(base)
    checks = {
        "airports": _check_code_list,
        "destinations": _check_code_list,
        "nights": lambda v: _check_int_list(v, 1, 5),  # 화면의 숙박 버튼은 1~5박
        "days_ahead": lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 300 else None,
        "days": lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 90 else None,
    }
    for k, v in raw.items():
        if k not in checks:
            log.warning(f"settings.json: ui_defaults 안의 '{k}' 는 모르는 항목이라 무시합니다.")
            continue
        ok = checks[k](v)
        if ok is None:
            log.warning(f"settings.json: ui_defaults.{k} 값({v!r})이 올바르지 않아 기본값을 씁니다.")
        else:
            out[k] = ok
    return out


def _check_directions(v):
    """["kr"], ["jp"], ["kr", "jp"] 중 하나. 순서는 늘 한국 출발 먼저."""
    if not isinstance(v, list) or not v:
        return None
    out = [str(x).strip().lower() for x in v]
    if not all(x in ("kr", "jp") for x in out):
        return None
    return [d for d in ("kr", "jp") if d in out]


_TIME_RE = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")
# 예전 항목: days 는 노선을 돌아가며 볼 때, horizon_days(30일 뒤)는 12/31 에 days_out(90일 뒤)으로 바뀌었어요
_DAILY_SEARCH_RETIRED = {"days", "horizon_days"}


def _check_daily_search(raw, base):
    out = copy.deepcopy(base)
    checks = {
        "time": lambda v: (lambda m: f"{int(m.group(1)):02d}:{m.group(2)}" if m else None)(
            _TIME_RE.fullmatch(v.strip()) if isinstance(v, str) else None),
        "days_out": lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 300 else None,
        "nights": lambda v: _check_int_list(v, 1, 5),  # 화면의 숙박 버튼처럼 1~5박
        "max_calls": lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 5000 else None,
        "directions": _check_directions,
    }
    for k, v in raw.items():
        if k in _DAILY_SEARCH_RETIRED:
            continue  # 예전 버전 항목: 경고 없이 무시
        if k not in checks:
            log.warning(f"settings.json: daily_search 안의 '{k}' 는 모르는 항목이라 무시합니다.")
            continue
        ok = checks[k](v)
        if ok is None:
            log.warning(f"settings.json: daily_search.{k} 값({v!r})이 올바르지 않아 기본값을 씁니다.")
        else:
            out[k] = ok
    return out


_VOICE_RE = re.compile(r"(edge:[a-z]{2,3}-[A-Z]{2}-[A-Za-z]+Neural|xi:[A-Za-z0-9]{10,40})?")


def _check_auto_shorts(raw, base):
    out = copy.deepcopy(base)
    checks = {
        "enabled": lambda v: v if isinstance(v, bool) else None,
        "privacy": lambda v: v if v in ("public", "unlisted", "private") else None,
        "voice": lambda v: v.strip() if isinstance(v, str) and _VOICE_RE.fullmatch(v.strip()) else None,
        "presenter": lambda v: v if v in ("auto", "male", "female", "off") else None,
        "browser": lambda v: v.strip() if isinstance(v, str) else None,
        "instagram": lambda v: v if isinstance(v, bool) else None,
        "no_photo": lambda v: v if v in ("pexels", "skip") else None,
        "laos": lambda v: v if isinstance(v, bool) else None,
        "per_day": lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 10 else None,
    }
    for k, v in raw.items():
        if k.startswith("_"):
            continue
        if k not in checks:
            log.warning(f"settings.json: auto_shorts 안의 '{k}' 는 모르는 항목이라 무시합니다.")
            continue
        ok = checks[k](v)
        if ok is None:
            log.warning(f"settings.json: auto_shorts.{k} 값({v!r})이 올바르지 않아 기본값을 씁니다.")
        else:
            out[k] = ok
    return out


def load_settings(path=None) -> dict:
    """기본값에 settings.json 의 값을 덮어쓴 설정을 돌려준다. 파일이 없거나 깨졌으면 기본값."""
    path = Path(path) if path else SETTINGS_FILE
    settings = copy.deepcopy(DEFAULTS)
    if not path.exists():
        return settings
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))  # 메모장이 붙이는 BOM 허용
    except (OSError, json.JSONDecodeError) as e:
        log.warning(f"{path.name} 을(를) 읽지 못해서 기본 설정으로 실행합니다: {e}")
        return settings
    if not isinstance(raw, dict):
        log.warning(f"{path.name} 은(는) {{ }} 로 감싼 형태여야 해서 기본 설정으로 실행합니다.")
        return settings

    for key, value in raw.items():
        if key.startswith("_"):  # "_설명" 같은 메모용 항목
            continue
        if key not in DEFAULTS:
            log.warning(f"{path.name}: '{key}' 는 모르는 항목이라 무시합니다.")
            continue
        if key == "ui_defaults" and isinstance(value, dict):
            settings[key] = _check_ui_defaults(value, DEFAULTS["ui_defaults"])
            continue
        if key == "daily_search" and isinstance(value, dict):
            settings[key] = _check_daily_search(value, DEFAULTS["daily_search"])
            continue
        if key == "auto_shorts" and isinstance(value, dict):
            settings[key] = _check_auto_shorts(value, DEFAULTS["auto_shorts"])
            continue
        ok = _check(key, value)
        if ok is None:
            log.warning(f"{path.name}: {key} 값({value!r})이 올바르지 않아 기본값({DEFAULTS[key]!r})을 씁니다.")
            continue
        settings[key] = ok
    return settings

