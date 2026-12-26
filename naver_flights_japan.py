#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
네이버 항공권의 내부 API(flight-api.naver.com)를 이용해,
앞으로 3개월 내 '국내 주요 국제공항 -> 일본 주요 도시' 2박3일 또는 3박4일 항공권 중
  - 주말(금/토/일) 출발: 총액(성인 1인) 20만원 이하
  - 평일 출발: 총액(성인 1인) 15만원 이하
인 조합을 찾아 CSV로 저장하는 스크립트.

⚠️ 중요: 이 API는 네이버가 공식적으로 공개한 API가 아니라, 네이버 항공권 웹페이지가
내부적으로 사용하는 API를 관찰해서 쓰는 것입니다. 다음을 꼭 감안하세요:
  - 언제든 예고 없이 API 스펙이 바뀌거나 막힐 수 있습니다.
  - 너무 자주/많이 호출하면 IP가 차단될 수 있습니다.

## 조합이 매우 많아서(공항 수 x 도착지 수 x 90일 x 2가지 숙박일수) 아래처럼 안전하게 돌립니다:

1. **진행상황 저장(resume)**: 이미 스캔한 (출발공항, 도착공항, 숙박일수, 날짜) 조합과 결과를
   data/progress.json 에 저장합니다. 같은 명령을 여러 번 실행하면 이미 스캔한 건 건너뛰고
   이어서 진행됩니다. 즉, 한 번에 다 안 돌리고 하루에 몇 번씩 나눠 돌려도 됩니다.
2. **호출 수 제한(--max-calls)**: 한 번 실행에 기본 300번까지만 API를 호출하고 멈춥니다.
   그 이상은 다음 실행에서 이어서 진행됩니다.
3. **429/503 만나면 자동 대기 후 재시도**: 짧은 차단은 자동으로 견디고, 계속 실패하면
   해당 날짜를 건너뛰고(다음 실행에서 재시도) 진행합니다.
   500 같은 서버 오류가 여러 건 이어지면 전체 검색을 잠시 멈췄다가 한 건으로 확인하고 이어 갑니다.
4. **결과 CSV는 항상 지금까지 스캔된 전체 데이터 기준으로 재생성**됩니다. 즉 실행할
   때마다 커버리지가 누적됩니다.

필요 패키지: requests, pandas
설치: pip install requests pandas
"""

import os
import sys
import json
import time
import random
import re
import logging
import argparse
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
import pandas as pd
import urllib3

# ------------------------------------------------------------------------------
# 설정
# ------------------------------------------------------------------------------
# 공항 목록, 금액 기준, 호출 간격 같은 값은 flight_settings.py 의 기본값을 쓰고,
# 같은 폴더에 settings.json 이 있으면 거기 적은 값으로 덮어씁니다 (README의 "설정 바꾸기" 참고).
# 명령줄 옵션은 settings.json 보다 우선합니다.

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("naver_flights_japan")

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import flight_settings  # noqa: E402

SETTINGS = flight_settings.load_settings()

DOMESTIC_AIRPORTS = SETTINGS["domestic_airports"]
JAPAN_AIRPORTS = SETTINGS["japan_airports"]
# 이름 찾기용 (한국 출발이면 출발=한국·도착=일본, 일본 출발이면 그 반대라서 양쪽 공항 이름을 다 봄)
ALL_AIRPORTS = {**DOMESTIC_AIRPORTS, **JAPAN_AIRPORTS}

# 검색 방향. 저장할 때는 따로 표시하지 않고, 출발 공항이 일본 공항이면 일본 출발로 본다
# (progress.json 키와 Supabase 행은 지금처럼 dep|arr 그대로라 예전 결과도 그대로 한국 출발로 읽힘).
DIRECTIONS = ("kr", "jp")  # kr: 한국 출발 -> 일본 도착, jp: 일본 출발 -> 한국 도착
DIRECTION_NAMES = {"kr": "한국 출발 → 일본", "jp": "일본 출발 → 한국"}


def direction_of(dep: str) -> str:
    """출발 공항 코드로 방향을 정한다. 일본 공항에서 출발하면 "jp", 아니면 "kr"."""
    return "jp" if dep in JAPAN_AIRPORTS else "kr"


def airports_for(direction: str) -> tuple:
    """방향별 (출발 공항 목록, 도착 공항 목록). 일본 출발은 한국 출발의 출발·도착을 맞바꾼 것."""
    if direction == "jp":
        return JAPAN_AIRPORTS, DOMESTIC_AIRPORTS
    return DOMESTIC_AIRPORTS, JAPAN_AIRPORTS

TRIP_NIGHTS_OPTIONS = SETTINGS["trip_nights"]  # 기본 2박3일, 3박4일
DAYS_AHEAD_DEFAULT = SETTINGS["days_ahead"]  # 매일 실행 시, 오늘로부터 며칠 뒤 날짜를 검색할지
SEARCH_DAYS_DEFAULT = SETTINGS["search_days"]  # 기본은 그 날짜 딱 하루만 (매일 실행하며 누적하는 방식)

ADULT_COUNT = 1
SEAT_CLASS = "Y"  # 이코노미
IS_NONSTOP = True  # 직항만

# 주말/평일 판정: 출발일 또는 귀국일 중 하나라도 금/토/일이면 "주말"로 간주.
WEEKEND_WEEKDAYS = {4, 5, 6}  # 금, 토, 일
WEEKEND_MAX_PRICE = SETTINGS["weekend_max_price"]
WEEKDAY_MAX_PRICE = SETTINGS["weekday_max_price"]

REQUEST_DELAY_SEC = SETTINGS["request_delay_sec"]  # 정상 호출 사이 최소 대기
BACKOFF_ON_ERROR_SEC = SETTINGS["backoff_on_error_sec"]  # 429/503 등 에러 시 대기 후 재시도까지의 시간
MAX_RETRIES_PER_CALL = SETTINGS["max_retries_per_call"]  # 같은 날짜에 대해 에러 시 재시도 횟수
REQUEST_TIMEOUT = (SETTINGS["connect_timeout_sec"], SETTINGS["read_timeout_sec"])  # (접속, 응답 대기)

WORKERS_DEFAULT = SETTINGS["workers"]  # 5개로 돌렸더니 네이버가 연결을 끊어서(IncompleteRead/10054) 기본 3

COARSE_STEP_DEFAULT = SETTINGS["coarse_step"]
REFINE_TOP_DEFAULT = SETTINGS["refine_top"]
SMART_TOP_DEFAULT = SETTINGS["smart_top"]
RETRY_PASSES_DEFAULT = SETTINGS["retry_passes"]
QUICK_SECONDS_DEFAULT = SETTINGS["quick_seconds"]  # 1단계: 건당 이 시간만 받고 끊기 (0이면 끔)
EXACT_MARGIN_DEFAULT = SETTINGS["exact_margin"]  # 2단계: 기준 금액 x 이 값 이하인 건만 끝까지 다시
EXACT_TOP_DEFAULT = SETTINGS["exact_top"]  # 2단계: 기준과 상관없이 가장 싼 이 수만큼은 끝까지 다시
MAX_CALLS_PER_RUN_DEFAULT = SETTINGS["max_calls_per_run"]  # 하루치 조합(약 160개)을 한 번에 다 커버할 수 있도록
STALE_AFTER_DAYS_DEFAULT = SETTINGS["refresh_days"]  # 이보다 오래된 스캔 결과는 다시 스캔 대상으로 봄

# 서버 오류가 이만큼 연달아 나면 네이버 쪽 문제(장애 또는 요청 제한)로 보고 모든 검색을 잠시 멈춘다.
SERVER_ERROR_LIMIT = 5
# 멈추는 시간(분). 멈춘 뒤 한 건만 보내 보고 또 실패하면 다음 칸만큼 더 쉰다. 다 쓰면 검색을 끝낸다.
# 12월 16일에는 오류가 약 55분 이어졌다.
SERVER_ERROR_PAUSES_MIN = (5, 10, 20, 30)
EXIT_SERVER_ERROR = 4  # 서버 오류로 검색을 끝까지 못 했을 때의 종료 코드

FLIGHT_API_URL = "https://flight-api.naver.com/flight/international/searchFlights"
BOOTSTRAP_URL = "https://flight.naver.com/"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Content-Type": "application/json",
    "Accept": "text/event-stream",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    "Origin": "https://flight.naver.com",
    "Referer": "https://flight.naver.com/",
    "Sec-Ch-Ua": '"Not=A?Brand";v="99", "Google Chrome";v="124", "Chromium";v="124"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"Windows"',
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-site",
}

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
DEBUG_DIR = DATA_DIR / "debug_raw_responses"
PROGRESS_FILE = DATA_DIR / "progress.json"

SSL_VERIFY = True  # --insecure-ssl 로 False 가능 (사내망/백신이 SSL을 가로채는 경우)

WEEKDAY_KR = ["월", "화", "수", "목", "금", "토", "일"]


# ------------------------------------------------------------------------------
# 진행상황(progress) 저장/로드
# ------------------------------------------------------------------------------

def task_key(dep: str, arr: str, nights: int, d: date) -> str:
    return f"{dep}|{arr}|{nights}|{d.isoformat()}"


def load_progress() -> dict:
    if PROGRESS_FILE.exists():
        try:
            return json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            log.warning("progress.json 파싱 실패, 새로 시작합니다.")
    return {}


PROGRESS_LOCK = threading.Lock()  # 여러 스레드가 progress를 동시에 읽고 쓰므로 보호


def save_progress(progress: dict):
    with PROGRESS_LOCK:
        text = json.dumps(progress, ensure_ascii=False, indent=2)
        PROGRESS_FILE.write_text(text, encoding="utf-8")


def is_stale(entry: dict, stale_after_days: int) -> bool:
    # 중간까지만 받은 결과(partial)도 날짜 기준으로만 오래됨을 판단한다. 기준 금액 근처나 가장 싼 건은
    # 2단계(정밀 확인)에서 끝까지 다시 받으므로, 기준과 먼 건을 실행할 때마다 다시 검색하느라 시간을 쓰지 않는다.
    # 가격은 있는데 편명 항목이 아예 없는 예전 저장분은 다시 검색해서 편명을 채운다.
    if entry.get("price") is not None and "out_flight" not in entry:
        return True
    scanned_at = entry.get("scanned_at")
    if not scanned_at:
        return True
    try:
        scanned_dt = datetime.fromisoformat(scanned_at)
    except ValueError:
        return True
    return (datetime.now() - scanned_dt).days >= stale_after_days


# ------------------------------------------------------------------------------
# 세션 준비
# ------------------------------------------------------------------------------

def create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    session.verify = SSL_VERIFY
    if not SSL_VERIFY:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    session.get(BOOTSTRAP_URL, timeout=15)
    time.sleep(1)
    return session


_tls = threading.local()


def get_session() -> requests.Session:
    """스레드마다 별도 세션(쿠키 포함)을 하나씩 만들어 재사용한다."""
    s = getattr(_tls, "session", None)
    if s is None:
        s = create_session()
        _tls.session = s
    return s


# ------------------------------------------------------------------------------
# Referer / payload 구성
# ------------------------------------------------------------------------------

def build_referer(dep_airport: str, arr_airport: str, dep_date: date, ret_date: date) -> str:
    dep_str = dep_date.strftime("%Y%m%d")
    ret_str = ret_date.strftime("%Y%m%d")
    path = (
        f"{dep_airport}:airport-{arr_airport}:airport-{dep_str}/"
        f"{arr_airport}:airport-{dep_airport}:airport-{ret_str}"
    )
    return (
        f"https://flight.naver.com/flights/international/{path}"
        f"?adult={ADULT_COUNT}&isDirect={'true' if IS_NONSTOP else 'false'}&fareType={SEAT_CLASS}"
    )


SKYSCANNER_JP = "https://www.skyscanner.jp/transport/flights"


def build_skyscanner_link(dep_airport: str, arr_airport: str, dep_date: date, ret_date: date) -> str:
    """스카이스캐너 일본판에서 같은 노선·날짜 왕복을 여는 주소 (일본 출발 결과용).
    모양: /transport/flights/{출발}/{도착}/{가는 날 YYMMDD}/{오는 날 YYMMDD}/, 공항 코드는 소문자."""
    return (
        f"{SKYSCANNER_JP}/{dep_airport.lower()}/{arr_airport.lower()}/"
        f"{dep_date.strftime('%y%m%d')}/{ret_date.strftime('%y%m%d')}/"
        f"?adultsv2={ADULT_COUNT}&cabinclass=economy&rtn=1&preferdirects={'true' if IS_NONSTOP else 'false'}"
    )


def build_link(dep_airport: str, arr_airport: str, dep_date: date, ret_date: date) -> str:
    """사람이 열어 볼 주소. 한국 출발은 네이버 항공권, 일본 출발은 스카이스캐너 일본판.
    (가격은 두 방향 모두 네이버에서 찾고, 일본 출발만 보여 주는 링크를 바꾼다.)"""
    if direction_of(dep_airport) == "jp":
        return build_skyscanner_link(dep_airport, arr_airport, dep_date, ret_date)
    return build_referer(dep_airport, arr_airport, dep_date, ret_date)


def build_payload(dep_airport: str, arr_airport: str, dep_date: date, ret_date: date) -> dict:
    dep_str = dep_date.strftime("%Y%m%d")
    ret_str = ret_date.strftime("%Y%m%d")

    return {
        "adultCount": ADULT_COUNT,
        "childCount": 0,
        "infantCount": 0,
        "device": "pc",
        "isNonstop": IS_NONSTOP,
        "itineraries": [
            {
                "departureLocationCode": dep_airport,
                "departureLocationType": "airport",
                "arrivalLocationCode": arr_airport,
                "arrivalLocationType": "airport",
                "departureDate": dep_str,
            },
            {
                "departureLocationCode": arr_airport,
                "departureLocationType": "airport",
                "arrivalLocationCode": dep_airport,
                "arrivalLocationType": "airport",
                "departureDate": ret_str,
            },
        ],
        "openReturnDays": 0,
        "seatClass": SEAT_CLASS,
        "tripType": "RT",
        "flightFilter": {
            "filter": {
                "airlines": [],
                "departureAirports": [[dep_airport], []],
                "arrivalAirports": [[], [dep_airport]],
                "departureTime": [],
                "fareTypes": [],
                "flightDurationSeconds": [],
                "hasCardBenefit": True,
                "isIndividual": False,
                "isLowCarbonEmission": False,
                "isSameAirlines": False,
                "isSameDepArrAirport": True,
                "isTravelClub": False,
                "minFare": {},
                "viaCount": [],
                "selectedItineraries": [],
            },
            "limit": 200,
            "skip": 0,
            "sort": {"adultMinFare": 1},
        },
        "initialRequest": True,
    }


# ------------------------------------------------------------------------------
# API 호출 (SSE)
# ------------------------------------------------------------------------------

class RetryableError(Exception):
    pass


class ServerErrorGuard:
    """서버 오류가 이어질 때 모든 작업 스레드를 함께 멈춰 세운다.

    오류가 limit 건 연달아 나면 pauses_min 의 첫 칸만큼 쉬고, 한 건만 보내서 확인한다.
    성공하면 모두 다시 시작하고, 실패하면 다음 칸만큼 더 쉰다. 칸을 다 쓰면 gave_up 이 된다.
    쉬는 칸은 실행 전체에서 이어 쓰므로, 풀렸다 막혔다를 되풀이해도 끝없이 기다리지 않는다."""

    def __init__(self, limit: int = SERVER_ERROR_LIMIT, pauses_min=SERVER_ERROR_PAUSES_MIN, clock=time.monotonic,
                 rest_every: int = 0, rest_min: float = 0):
        self._rest_every, self._rest_min = rest_every, rest_min  # 오류가 없어도 이만큼 보낼 때마다 쉼 (0이면 안 쉼)
        self._sent = 0
        self._rest_until = None
        self.limit = limit
        self.stopped = False   # 더 보내지 않음 (gave_up 이거나 stop() 으로 멈춤)
        self.gave_up = False   # 서버 오류가 계속돼서 끝냄
        self._pauses = list(pauses_min)
        self._clock = clock
        self._cond = threading.Condition()
        self._errors = 0
        self._resume_at = None  # 쉬는 중이면 다시 확인할 시각
        self._prober = None     # 확인용 한 건을 맡은 스레드

    def wait_turn(self) -> bool:
        """요청을 보내도 될 때까지 기다린다. 검색을 끝내야 하면 False."""
        with self._cond:
            while not self.stopped:
                if self._prober is not None:
                    self._cond.wait()
                elif self._resume_at is None:
                    left = self._rest_left()
                    if left > 0:
                        self._cond.wait(left)
                        continue
                    self._sent += 1
                    return True
                else:
                    left = self._resume_at - self._clock()
                    if left <= 0:
                        self._prober = threading.get_ident()
                        log.info("네이버 서버가 돌아왔는지 한 건만 보내서 확인합니다.")
                        return True
                    self._cond.wait(left)
            return False

    def _rest_left(self) -> float:
        """계획된 휴식이 남은 시간(초). rest_every 건을 보냈으면 휴식을 시작한다."""
        if self._rest_every and self._sent >= self._rest_every:
            self._sent = 0
            self._rest_until = self._clock() + self._rest_min * 60
            log.info(f"[휴식] {self._rest_every}건을 보내서 {self._rest_min:g}분 쉽니다 (네이버에 요청이 몰리지 않게).")
        if self._rest_until is None:
            return 0
        left = self._rest_until - self._clock()
        if left <= 0:
            self._rest_until = None
        return max(0, left)

    def report(self, result: str):
        """요청 한 건의 결과: "ok", "server_error", "other"(서버 상태와 상관없는 실패)."""
        with self._cond:
            if self.stopped:
                return
            if self._prober == threading.get_ident():
                self._prober = None
                if result == "ok":
                    self._resume_at = None
                    self._errors = self._sent = 0
                    self._rest_until = None
                    log.info("[재개] 네이버 서버가 다시 응답해서 검색을 이어 갑니다.")
                else:
                    self._pause()
                self._cond.notify_all()
            elif self._resume_at is not None:
                return  # 멈추기 전에 보낸 요청의 늦은 결과
            elif result == "ok":
                self._errors = 0
            elif result == "server_error":
                self._errors += 1
                if self._errors >= self.limit:
                    self._pause()
                    self._cond.notify_all()

    def stop(self):
        with self._cond:
            self.stopped = True
            self._cond.notify_all()

    def _pause(self):
        if not self._pauses:
            self.stopped = self.gave_up = True
            log.error("[서버 오류 중단] 여러 번 쉬었다 확인해도 네이버 서버 오류가 계속돼서 이번 검색을 끝냅니다.")
            return
        minutes = self._pauses.pop(0)
        self._resume_at = self._clock() + minutes * 60
        log.warning(f"[일시정지] 네이버 서버 오류가 이어져서 {minutes}분 쉬었다가 다시 확인합니다. 그대로 두면 이어서 진행됩니다.")


def call_naver_flight_api(session: requests.Session, payload: dict, referer: str, quick_seconds: float = 0):
    """네이버 항공권 SSE 응답을 받아 (events, raw_lines, partial) 을 돌려준다.
    partial 이 True 면 끝까지 받지 못한 것이라(연결 끊김 또는 quick_seconds 로 일찍 끊음),
    늦게 오는 여행사의 더 싼 요금이 빠졌을 수 있다.

    네이버는 여행사 20곳의 답을 다 모을 때까지 스트림을 열어 두는데, 마지막 몇 곳 때문에
    1건에 1~3분이 걸린다. 최저가는 보통 처음 몇 초 안에 나오므로, quick_seconds 가 0보다 크면
    그 시간이 지난 뒤 가격이 하나라도 있으면 바로 끊고 부분 결과로 돌려준다."""
    events = []
    started = time.monotonic()
    raw_lines: list[str] = []
    data_buffer: list[str] = []

    def flush_buffer():
        if not data_buffer:
            return
        full_data = "\n".join(data_buffer)
        try:
            events.append(json.loads(full_data))
        except json.JSONDecodeError:
            log.warning(f"SSE 이벤트 JSON 파싱 실패 (길이 {len(full_data)}자), 스킵")
        data_buffer.clear()

    request_headers = {"Referer": referer}
    # timeout=(connect_timeout, read_timeout): 응답이 오다가 read_timeout_sec(기본 45초) 넘게 멈추면
    # ReadTimeout을 발생시켜서 무한 대기를 방지한다.
    try:
        with session.post(
            FLIGHT_API_URL, json=payload, headers=request_headers, stream=True, timeout=REQUEST_TIMEOUT
        ) as resp:
            if resp.status_code in (429, 503):
                raise RetryableError(f"status={resp.status_code}")
            if resp.status_code >= 400:
                log_error_body(resp)
            resp.raise_for_status()
            resp.encoding = "utf-8"
            for raw_line in resp.iter_lines(decode_unicode=True):
                if raw_line is None:
                    continue
                raw_lines.append(raw_line)
                if raw_line == "":
                    flush_buffer()
                    if events and events[-1].get("status", {}).get("isCompleted"):
                        # 이미 완전한 데이터를 받았으므로 더 기다릴 필요 없음
                        break
                    if (quick_seconds and events and time.monotonic() - started >= quick_seconds
                            and _extract_best_price(events)):
                        return events, raw_lines, True  # 1단계: 충분히 받았으니 일찍 끊음
                    continue
                if raw_line.startswith(":"):
                    continue
                if raw_line.startswith("data:"):
                    data_buffer.append(raw_line[len("data:"):].lstrip())
            flush_buffer()
    except (
        requests.exceptions.ChunkedEncodingError,
        requests.exceptions.ConnectionError,
        requests.exceptions.ReadTimeout,
    ) as e:
        # 스트림 도중에 연결이 끊겨도, 그때까지 받은 이벤트에 가격이 있으면 버리지 않고 사용한다.
        # (처음부터 다시 검색하면 건마다 수 분이 낭비됨. 단, 늦게 도착하는 항공사의 더 싼 요금은 빠질 수 있어서
        #  "부분 결과"로 표시하고, 다음 실행 때 다시 검색한다.)
        if events and _extract_best_price(events):
            log.warning(
                f"  연결이 끊겼지만 중간까지 받은 결과({len(events)}개 이벤트)를 부분 결과로 사용합니다 ({type(e).__name__})"
            )
            return events, raw_lines, True
        raise

    return events, raw_lines, False


def log_error_body(resp):
    """오류 응답에 네이버가 적어 보낸 내용이 있으면 앞부분을 남긴다(장애인지 요청 제한인지 가늠하는 단서)."""
    try:
        body = " ".join(resp.text.split())[:200]
    except Exception:  # 내용을 못 읽어도 원래 오류 처리는 그대로
        return
    if body:
        log.warning(f"  네이버 오류 응답 내용(status={resp.status_code}): {body}")


def is_server_error(e: Exception) -> bool:
    """네이버 쪽 문제로 볼 오류인지: 5xx(서버 오류)와 403(접근 차단)."""
    status = getattr(getattr(e, "response", None), "status_code", None)
    return status is not None and (status >= 500 or status == 403)


def save_debug_response(events: list, raw_lines: list, dep: str, arr: str, nights: int, dep_date: date):
    DEBUG_DIR.mkdir(exist_ok=True)
    base = f"{dep}_{arr}_{nights}n_{dep_date.isoformat()}"
    (DEBUG_DIR / f"{base}.json").write_text(
        json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DEBUG_DIR / f"{base}.raw.txt").write_text("\n".join(raw_lines), encoding="utf-8")
    log.info(f"디버그 응답 저장: {base}.json / {base}.raw.txt")


def _flight_label(itinerary: dict) -> str:
    """itinerary의 구간(segments)에서 편명을 만든다. 예: 'TW207' (환승이면 'KE123+KE456')."""
    labels = []
    for seg in itinerary.get("segments", []) or []:
        mc = seg.get("marketingCarrier") or {}
        code = (mc.get("airlineCode") or "").strip()
        num = (mc.get("flightNumber") or "").strip().lstrip("0")
        if code or num:
            labels.append(f"{code}{num}")
    return "+".join(labels)


def _point_time(point: dict) -> tuple:
    """공항 한 곳의 (날짜 'YYYYMMDD', 시각 'HH:MM'). 시각을 모르면 ('', '').
    네이버는 {"date": "20270120", "time": "0705"} 로 주고, dateTime("202701200705") 하나로 줄 때도 있다."""
    point = point or {}
    digits = re.sub(r"\D", "", f"{point.get('date') or ''}{point.get('time') or ''}" if point.get("time") else str(point.get("dateTime") or ""))
    day, hhmm = (digits[:8], digits[8:12]) if len(digits) >= 12 else ("", digits[:4])
    if len(hhmm) != 4 or int(hhmm[:2]) > 23 or int(hhmm[2:]) > 59:
        return "", ""
    return day, f"{hhmm[:2]}:{hhmm[2:]}"


def _flight_times(itinerary: dict) -> str:
    """itinerary의 출발·도착 시각(현지). 예: '07:05-08:55', 다음 날 도착하면 '23:10-00:40+1'. 모르면 ''."""
    segs = itinerary.get("segments", []) or []
    if not segs:
        return ""
    (day1, t1), (day2, t2) = _point_time(segs[0].get("departure")), _point_time(segs[-1].get("arrival"))
    if not (t1 and t2):
        return ""
    return f"{t1}-{t2}" + ("+1" if day1 and day2 and day2 > day1 else "")


def _flight_text(itinerary: dict) -> str:
    """편명과 시각을 한 칸에. 예: 'RF362 07:05-08:55' (시각을 모르면 편명만).
    DB 열을 늘리지 않으려고 out_flight/in_flight 에 같이 넣고, 쇼츠 화면(ui/shorts.js 의 flightOf)이 나눠 읽는다."""
    label = _flight_label(itinerary)
    try:
        times = _flight_times(itinerary)
    except Exception as e:  # 시각 모양이 달라져도 편명은 남긴다
        log.debug(f"시각 추출 실패: {e}")
        times = ""
    return f"{label} {times}" if label and times else label


def find_flights(event: dict, price) -> tuple:
    """주어진 최저가(price)를 만든 가는 편/오는 편의 편명과 시각을 (가는편, 오는편)으로 돌려준다. 못 찾으면 ('', '')."""
    try:
        itins = {i.get("itineraryId"): i for i in event.get("itineraries", []) or []}
        cands = []
        for m in event.get("fareMappings", []) or []:
            fares = [f.get("adult", {}).get("totalFare") for f in m.get("fares", []) or []]
            if price in fares:
                cands.append(m)
        if not cands:  # 가격이 정확히 일치하는 항목이 없으면 가장 싼 요금 항목으로 대체
            def _min_fare(m):
                v = [f.get("adult", {}).get("totalFare") for f in m.get("fares", []) or []]
                v = [x for x in v if isinstance(x, (int, float))]
                return min(v) if v else float("inf")
            cands = sorted(event.get("fareMappings", []) or [], key=_min_fare)[:1]
        # 직항 최저가 표시가 붙은 항목을 우선
        cands.sort(key=lambda m: 0 if "NONSTOP_MIN_PRICE" in (m.get("curation") or []) else 1)
        for m in cands:
            ids = str(m.get("itineraryIds", "")).split("-")
            if len(ids) == 2 and ids[0] in itins and ids[1] in itins:
                return _flight_text(itins[ids[0]]), _flight_text(itins[ids[1]])
    except Exception as e:  # 편명은 부가 정보라 실패해도 가격 검색은 계속
        log.debug(f"편명 추출 실패: {e}")
    return "", ""


def extract_best_fare(events: list):
    best = _extract_best_price(events)
    if not best:
        return None
    out_f, in_f = find_flights(events[-1], best["price"])
    best["out_flight"], best["in_flight"] = out_f, in_f
    return best


def _extract_best_price(events: list):
    if not events:
        return None

    last_event = events[-1]

    status = last_event.get("status", {})
    lowest_fare = status.get("lowestFare", {})
    if isinstance(lowest_fare, dict):
        direct_price = lowest_fare.get("direct")
        if isinstance(direct_price, (int, float)) and direct_price > 0:
            return {"price": direct_price}

    # 백업 1: fareMappings[].fares[].adult.totalFare (실제 응답 구조)
    mapped = [
        f.get("adult", {}).get("totalFare")
        for m in last_event.get("fareMappings", []) or []
        for f in m.get("fares", []) or []
    ]
    mapped = [p for p in mapped if isinstance(p, (int, float)) and p > 0]
    if mapped:
        return {"price": min(mapped)}

    # 백업 2: 예전/다른 형태의 fares 리스트
    fares = (
        last_event.get("fares")
        or last_event.get("data", {}).get("fares")
        or last_event.get("result", {}).get("fares")
    )
    if not fares:
        return None

    def fare_price(fare: dict):
        for key in ("adultFare", "totalFare", "fare", "price", "amount"):
            if key in fare and isinstance(fare[key], (int, float)):
                return fare[key]
        return None

    priced = [(fare_price(f), f) for f in fares]
    priced = [(p, f) for p, f in priced if p is not None]
    if not priced:
        return None
    priced.sort(key=lambda x: x[0])
    return {"price": priced[0][0]}


# ------------------------------------------------------------------------------
# 단일 날짜 검색 (재시도/백오프 포함) + progress 기록
# ------------------------------------------------------------------------------

def search_one_date(session, dep, arr, nights, dep_date, progress, debug_flag=False, quick_seconds: float = 0,
                    report=lambda result: None):
    """
    이미 progress에 신선한(stale 아닌) 결과가 있으면 API 호출 없이 그걸 반환.
    아니면 API를 호출하고 결과를 progress에 기록한다.
    요청이 어떻게 끝났는지는 report("ok" / "server_error" / "other") 로 알린다.
    반환: (price_or_None, made_api_call: bool)
    """
    key = task_key(dep, arr, nights, dep_date)

    ret_date = dep_date + timedelta(days=nights)
    mode = f"빠른 확인 {quick_seconds:g}초" if quick_seconds else "끝까지 받기"
    log.info(f"  🔍 {dep}->{arr} {nights}박 | {dep_date} 검색 중... ({mode})")

    for attempt in range(MAX_RETRIES_PER_CALL + 1):
        try:
            payload = build_payload(dep, arr, dep_date, ret_date)
            referer = build_referer(dep, arr, dep_date, ret_date)
            events, raw_lines, partial = call_naver_flight_api(session, payload, referer, quick_seconds)
            break
        except RetryableError as e:
            log.warning(f"  차단/과부하 응답({e}), {BACKOFF_ON_ERROR_SEC}초 대기 후 재시도...")
            time.sleep(BACKOFF_ON_ERROR_SEC)
        except requests.exceptions.ReadTimeout:
            log.warning("  응답이 너무 오래 걸려 타임아웃, 재시도...")
            time.sleep(3)
        except (requests.exceptions.ChunkedEncodingError, requests.exceptions.ConnectionError) as e:
            # 서버가 연결을 중간에 끊는 경우(IncompleteRead, 10054 등). 동시 요청이 많을 때 흔하므로 재시도.
            wait = 15 + random.uniform(0, 15)
            log.warning(f"  연결이 끊겼습니다({type(e).__name__}), {wait:.0f}초 후 재시도 ({dep}->{arr} {nights}박 {dep_date})")
            time.sleep(wait)
        except Exception as e:
            log.error(f"API 호출 실패 ({dep}->{arr}, {nights}박, {dep_date}): {e}")
            report("server_error" if is_server_error(e) else "other")
            time.sleep(REQUEST_DELAY_SEC)
            return None, True
    else:
        log.error(f"  재시도 초과, 이 날짜는 다음 실행에서 다시 시도합니다: {key}")
        report("server_error")
        return None, True
    report("ok")

    if debug_flag:
        save_debug_response(events, raw_lines, dep, arr, nights, dep_date)

    best = extract_best_fare(events)
    time.sleep(REQUEST_DELAY_SEC)

    if best:
        flights = f" ({best.get('out_flight') or '?'} / {best.get('in_flight') or '?'})" if best.get("out_flight") or best.get("in_flight") else ""
        note = " [빠른 확인 값]" if partial else ""
        log.info(f"      -> {best['price']:,}원{flights}{note}")
    else:
        log.info("      -> 결과 없음 (해당 날짜 직항 없음/파싱 실패)")

    with PROGRESS_LOCK:
        progress[key] = make_progress_entry(best, partial)
        if not quick_seconds:
            progress[key]["full_wait"] = True  # 끝까지 기다려 봤음 (그래도 끊겼으면 partial 이 남음)
    return (best["price"] if best else None), True


def make_progress_entry(best, partial: bool = False, now: datetime = None) -> dict:
    """progress.json 에 넣을 한 건. 연결이 끊겨 중간까지만 받은 결과면 "partial": true 를 붙인다
    (이 표시가 있는 건은 is_stale 이 오래된 것으로 봐서 다음 실행에서 다시 검색한다)."""
    now = now or datetime.now()
    entry = {
        "price": best["price"] if best else None,
        "out_flight": best.get("out_flight", "") if best else "",
        "in_flight": best.get("in_flight", "") if best else "",
        "scanned_at": now.isoformat(timespec="seconds"),
    }
    if best and partial:
        entry["partial"] = True
    return entry


# ------------------------------------------------------------------------------
# 결과 CSV 생성 (progress 전체를 기준으로 매번 재생성)
# ------------------------------------------------------------------------------

def airport_label(code: str, names: dict = None) -> str:
    """'인천(ICN)', '청주(CJJ)' 형태. 이름 안의 괄호 설명(김해, 간사이 등)은 빼고 코드를 붙인다.
    names 를 안 주면 한국·일본 공항 이름을 다 찾아본다(일본 출발 노선도 같은 함수로)."""
    base = (names or ALL_AIRPORTS).get(code, code).split("(")[0].strip()
    return f"{base}({code})"


def format_date_with_weekday(d: date) -> str:
    return f"{d.isoformat()} ({WEEKDAY_KR[d.weekday()]})"


def print_cheapest(progress: dict, top_n: int = 5):
    """가격 기준 통과 여부와 상관없이, 앞으로 출발하는 최저가 TOP N을 콘솔에 보여준다."""
    today = date.today()
    rows = []
    for key, entry in list(progress.items()):
        price = entry.get("price")
        if price is None:
            continue
        dep, arr, nights_str, date_str = key.split("|")
        dep_date = date.fromisoformat(date_str)
        if dep_date < today:
            continue
        rows.append((price, dep, arr, int(nights_str), dep_date, bool(entry.get("partial"))))
    rows.sort()
    if not rows:
        return
    log.info(f"--- 앞으로 출발하는 최저가 TOP {min(top_n, len(rows))} (가격 기준과 무관) ---")
    for price, dep, arr, nights, d, partial in rows[:top_n]:
        ret = d + timedelta(days=nights)
        log.info(
            f"  {price:>9,}원  {airport_label(dep)}->{airport_label(arr)} "
            f"{nights}박{nights+1}일  {format_date_with_weekday(d)} ~ {format_date_with_weekday(ret)}"
            + ("  (부분 결과)" if partial else "")
        )


def price_limit_for(dep_date: date, nights: int, weekend_max: int, weekday_max: int) -> int:
    """출발일 또는 귀국일이 금·토·일이면 주말 기준, 아니면 평일 기준 금액."""
    ret_date = dep_date + timedelta(days=nights)
    is_weekend = dep_date.weekday() in WEEKEND_WEEKDAYS or ret_date.weekday() in WEEKEND_WEEKDAYS
    return weekend_max if is_weekend else weekday_max


def pick_exact_tasks(tasks, progress: dict, weekend_max: int, weekday_max: int, margin: float, top: int) -> list:
    """2단계(끝까지 받기)로 다시 볼 건을 고른다: 1단계에서 일찍 끊은 값(partial)이고, 아직 끝까지 받아 본 적이
    없으며(full_wait 없음), 기준 금액 x margin 이하이거나 그중 가장 싼 top 건."""
    cands = []
    for t in dict.fromkeys(tasks):  # 중복 제거, 순서 유지
        e = progress.get(task_key(*t))
        if not e or not e.get("partial") or e.get("full_wait") or e.get("price") is None:
            continue
        cands.append((e["price"], t))
    cands.sort(key=lambda x: x[0])
    picked = {t for _, t in cands[:top]}
    for price, t in cands:
        dep, arr, nights, d = t
        if price <= price_limit_for(d, nights, weekend_max, weekday_max) * margin:
            picked.add(t)
    return [t for _, t in cands if t in picked]


def build_results_from_progress(progress: dict, weekend_max: int = None, weekday_max: int = None) -> list:
    weekend_max = WEEKEND_MAX_PRICE if weekend_max is None else weekend_max
    weekday_max = WEEKDAY_MAX_PRICE if weekday_max is None else weekday_max
    results = []
    today = date.today()
    for key, entry in list(progress.items()):
        price = entry.get("price")
        if price is None:
            continue
        dep, arr, nights_str, date_str = key.split("|")
        nights = int(nights_str)
        dep_date = date.fromisoformat(date_str)
        if dep_date < today:
            continue  # 이미 지난 출발일은 결과에서 제외
        ret_date = dep_date + timedelta(days=nights)

        is_weekend = (
            dep_date.weekday() in WEEKEND_WEEKDAYS or ret_date.weekday() in WEEKEND_WEEKDAYS
        )
        price_limit = price_limit_for(dep_date, nights, weekend_max, weekday_max)

        if price <= price_limit:
            results.append(
                {
                    "방향": DIRECTION_NAMES[direction_of(dep)],
                    "출발공항": airport_label(dep),
                    "도착공항": airport_label(arr),
                    "숙박": f"{nights}박{nights+1}일",
                    "출발일": format_date_with_weekday(dep_date),
                    "귀국일": format_date_with_weekday(ret_date),
                    "가는 편명": entry.get("out_flight", ""),
                    "오는 편명": entry.get("in_flight", ""),
                    "주말/평일": "주말" if is_weekend else "평일",
                    "가격(성인1인)": price,
                    "가격기준": price_limit,
                    "부분 결과": "예" if entry.get("partial") else "",
                    "네이버항공권 링크": build_referer(dep, arr, dep_date, ret_date),
                    "스카이스캐너 링크": build_skyscanner_link(dep, arr, dep_date, ret_date) if direction_of(dep) == "jp" else "",
                }
            )
    results.sort(key=lambda r: r["가격(성인1인)"])
    return results


# ------------------------------------------------------------------------------
# 메인
# ------------------------------------------------------------------------------

def parse_pairs(text: str) -> list:
    """"ICN:FUK,GMP:KIX" -> [("ICN", "FUK"), ("GMP", "KIX")]. 같은 짝은 한 번만, 적은 순서대로."""
    pairs = []
    for part in text.split(","):
        part = part.strip().upper()
        if not part:
            continue
        dep, sep, arr = part.partition(":")
        dep, arr = dep.strip(), arr.strip()
        if not sep or len(dep) != 3 or len(arr) != 3 or not (dep + arr).isalpha():
            raise ValueError(f"--pairs 값 '{part}' 이(가) 올바르지 않습니다. 예: ICN:FUK,GMP:KIX")
        if (dep, arr) not in pairs:
            pairs.append((dep, arr))
    if not pairs:
        raise ValueError("--pairs 에 출발:도착 짝을 하나 이상 적으세요. 예: ICN:FUK")
    return pairs


def daterange(start: date, days: int):
    for i in range(days):
        yield start + timedelta(days=i)


def parse_args():
    parser = argparse.ArgumentParser(
        description="네이버 항공권에서 국내->일본 주요도시(또는 --direction jp 로 일본->국내) 왕복 특가를 검색합니다 (여러 번 나눠 실행 가능)."
    )
    parser.add_argument(
        "--direction", choices=DIRECTIONS, default="kr",
        help="kr: 한국 출발 -> 일본 도착 (기본), jp: 일본 출발 -> 한국 도착. --airports/--destinations 를 안 주면 "
        "이 방향의 공항 목록을 씁니다 (jp 면 출발=일본 공항, 도착=한국 공항).",
    )
    parser.add_argument("--debug-once", action="store_true")
    parser.add_argument(
        "--days-ahead",
        type=int,
        default=DAYS_AHEAD_DEFAULT,
        help=f"오늘부터 며칠 뒤 날짜를 검색 시작점으로 할지 (기본값 {DAYS_AHEAD_DEFAULT}일 뒤)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=SEARCH_DAYS_DEFAULT,
        help=(
            f"--days-ahead 시점부터 며칠치를 검색할지 (기본값 {SEARCH_DAYS_DEFAULT}일 = 그 날짜 딱 하루만). "
            "매일 실행하며 하루씩 누적하는 용도라면 1로 두고, 한꺼번에 여러 날을 훑고 싶으면 늘리세요."
        ),
    )
    parser.add_argument(
        "--airports", type=str, default=None, help="쉼표구분 출발공항 코드만 (예: ICN,GMP / 일본 출발이면 FUK,KIX)"
    )
    parser.add_argument(
        "--destinations", type=str, default=None, help="쉼표구분 도착공항 코드만 (예: FUK,KIX / 일본 출발이면 ICN,GMP)"
    )
    parser.add_argument(
        "--nights", type=str, default=None, help="쉼표구분 숙박일수만 (예: 2 또는 2,3)"
    )
    parser.add_argument(
        "--pairs", type=str, default=None,
        help="출발:도착 짝만 검색 (예: ICN:FUK,GMP:KIX). 주면 --airports/--destinations 대신 이 짝들만 봅니다. "
        "daily_search.py 가 매일 모든 노선을 검색할 때 씁니다.",
    )
    parser.add_argument("--coarse-step", type=int, default=COARSE_STEP_DEFAULT)
    parser.add_argument("--refine-top", type=int, default=REFINE_TOP_DEFAULT)
    parser.add_argument("--full-scan", action="store_true")
    parser.add_argument("--insecure-ssl", action="store_true")
    parser.add_argument("--weekend-max", type=int, default=WEEKEND_MAX_PRICE,
                        help=f"주말(출발/귀국이 금토일) 최대 금액 (기본 {WEEKEND_MAX_PRICE:,}원)")
    parser.add_argument("--weekday-max", type=int, default=WEEKDAY_MAX_PRICE,
                        help=f"평일 최대 금액 (기본 {WEEKDAY_MAX_PRICE:,}원)")
    parser.add_argument(
        "--all-nights-pairs", type=str, default=None,
        help="--pairs 가운데 이 짝은 --full-scan 때 가장 짧은 숙박의 표가 없는 날짜도 다른 숙박일수를 검색 (매일 뜨지 않는 직항용)",
    )
    parser.add_argument(
        "--smart-top", type=int, default=SMART_TOP_DEFAULT,
        help="(--full-scan일 때) 가장 짧은 숙박일수는 전 날짜를 검색하고, 나머지 숙박일수는 그중 "
        f"가격이 싼 상위 N개 출발일만 검색해서 호출 수를 줄입니다 (기본 {SMART_TOP_DEFAULT}, 0이면 끔).",
    )
    parser.add_argument(
        "--retry-passes", type=int, default=RETRY_PASSES_DEFAULT,
        help=f"연결 끊김 등으로 실패한 건을 마지막에 다시 시도하는 횟수 (기본 {RETRY_PASSES_DEFAULT})",
    )
    parser.add_argument(
        "--quick-seconds", type=float, default=QUICK_SECONDS_DEFAULT,
        help=f"1단계에서 건당 이 시간(초)만 받고 끊습니다 (기본 {QUICK_SECONDS_DEFAULT}, 0이면 예전처럼 매번 끝까지 기다림).",
    )
    parser.add_argument(
        "--exact-margin", type=float, default=EXACT_MARGIN_DEFAULT,
        help=f"2단계에서 기준 금액 x 이 값 이하인 건을 끝까지 다시 받습니다 (기본 {EXACT_MARGIN_DEFAULT}).",
    )
    parser.add_argument(
        "--exact-top", type=int, default=EXACT_TOP_DEFAULT,
        help=f"2단계에서 기준과 상관없이 가장 싼 이 수만큼은 끝까지 다시 받습니다 (기본 {EXACT_TOP_DEFAULT}).",
    )
    parser.add_argument(
        "--workers", type=int, default=WORKERS_DEFAULT,
        help=f"동시에 보낼 검색 수 (기본값 {WORKERS_DEFAULT}). 호출 1건이 1~2분 걸려서 병렬로 돌리면 그만큼 빨라집니다. "
        "429/503이 자주 나오면 줄이세요.",
    )
    parser.add_argument(
        "--max-calls",
        type=int,
        default=MAX_CALLS_PER_RUN_DEFAULT,
        help=f"이번 실행에서 최대 API 호출 수 (기본값 {MAX_CALLS_PER_RUN_DEFAULT}). "
        "다 못 돌면 다음 실행에서 이어서 진행됩니다.",
    )
    parser.add_argument(
        "--refresh-days",
        type=int,
        default=STALE_AFTER_DAYS_DEFAULT,
        help=f"이보다 오래된(일 단위) 스캔 결과는 다시 스캔합니다 (기본값 {STALE_AFTER_DAYS_DEFAULT}일)",
    )
    parser.add_argument("--rest-every", type=int, default=0,
                        help="이만큼 검색할 때마다 --rest-minutes 분 쉽니다 (기본 0 = 쉬지 않음). 자동 검색이 씁니다.")
    parser.add_argument("--rest-minutes", type=float, default=5, help="--rest-every 로 쉴 때의 시간(분, 기본 5)")
    parser.add_argument(
        "--no-db-sync", action="store_true",
        help="검색이 끝난 뒤 Supabase DB에 자동으로 올리지 않습니다 (기본은 설정이 있으면 자동 업로드).",
    )
    parser.add_argument(
        "--no-notify", action="store_true",
        help="검색이 끝난 뒤 휴대폰(ntfy) 알림을 보내지 않습니다 (기본은 ntfy_config.json 이 있으면 알림).",
    )
    return parser.parse_args()


def auto_db_sync():
    """검색이 끝나면 새 결과를 Supabase에 올리고 올린 건수를 돌려준다(못 올렸으면 None).
    설정이 없거나 실패해도 검색 결과(progress.json)는 그대로 남고, 다음 업로드 때 함께 올라간다."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("db_sync", Path(__file__).resolve().parent / "db_sync.py")
    db_sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(db_sync)
    if not db_sync.is_configured():
        log.info("[DB] supabase_config.json 이 없어 DB 자동 업로드를 건너뜁니다.")
        return None
    log.info("[DB] 검색 결과를 Supabase에 자동 업로드합니다...")
    try:
        return db_sync.sync()
    except Exception as e:  # 업로드 실패가 검색 결과 저장을 막지 않게
        log.error(f"[DB] 자동 업로드 실패: {e} (다음 검색 때 또는 python db_sync.py 로 다시 올라갑니다)")
        return None


NOTIFY_TITLE = "항공권 데이터 조회 완료"
NOTIFY_FALLBACK_MESSAGE = "데이터 조회가 끝났습니다."


def build_notify_message(progress: dict, tasks, weekend_max: int, weekday_max: int,
                         top_n: int = 3, today: date = None):
    """검색 완료 알림의 (제목, 본문). 이번 실행에서 다룬 tasks 중 가격을 찾은 건수와 가장 싼 top_n 건.

    본문 예:
        가격 찾은 조합 42건 (기준 이하 3건)
        1. 128,000원 인천→후쿠오카 1/16(금) 2박
        2. 135,500원 김포→오사카 1/16(금) 3박
        3. 141,000원 부산→후쿠오카 1/17(토) 2박
    """
    today = today or date.today()
    rows = []
    for t in dict.fromkeys(tasks):  # 중복 제거 (같은 건을 1·2단계에서 두 번 다룰 수 있음)
        dep, arr, nights, d = t[:4]
        if d < today:
            continue
        entry = progress.get(task_key(dep, arr, nights, d)) or {}
        price = entry.get("price")
        if price is None:
            continue
        rows.append((price, dep, arr, nights, d))
    if not rows:
        return NOTIFY_TITLE, "데이터 조회가 끝났습니다. 이번에는 가격을 찾은 항공권이 없습니다."
    rows.sort()
    under = sum(1 for price, _, _, nights, d in rows
                if price <= price_limit_for(d, nights, weekend_max, weekday_max))
    lines = [f"가격 찾은 조합 {len(rows)}건 (기준 이하 {under}건)"]
    for i, (price, dep, arr, nights, d) in enumerate(rows[:top_n], 1):
        dep_name = airport_label(dep).split("(")[0]
        arr_name = airport_label(arr).split("(")[0]
        lines.append(f"{i}. {price:,}원 {dep_name}→{arr_name} "
                     f"{d.month}/{d.day}({WEEKDAY_KR[d.weekday()]}) {nights}박")
    return f"{NOTIFY_TITLE} · 최저 {rows[0][0]:,}원", "\n".join(lines)


def auto_notify(progress: dict = None, tasks=None, weekend_max: int = None, weekday_max: int = None):
    """검색이 끝까지 다 끝났을 때만 휴대폰으로 '데이터 조회 완료' 알림(ntfy).
    이번 실행에서 가격을 찾은 건수와 최저가 3건을 함께 보낸다. 요약을 못 만들면 예전처럼 완료 한 줄만 보낸다.
    중간에 멈춘 검색은 알리지 않는다. 설정이 없거나 실패해도 검색에는 영향 없음."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("ntfy_notify", Path(__file__).resolve().parent / "ntfy_notify.py")
    ntfy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ntfy)
    if not ntfy.is_configured():
        return
    title, message = NOTIFY_TITLE, NOTIFY_FALLBACK_MESSAGE
    if progress is not None and tasks is not None:
        try:
            title, message = build_notify_message(
                progress, tasks,
                WEEKEND_MAX_PRICE if weekend_max is None else weekend_max,
                WEEKDAY_MAX_PRICE if weekday_max is None else weekday_max,
            )
        except Exception as e:  # 요약이 깨져도 완료 알림은 간다
            log.error(f"[알림] 최저가 요약 실패, 완료 알림만 보냅니다: {e}")
            title, message = NOTIFY_TITLE, NOTIFY_FALLBACK_MESSAGE
    try:
        ntfy.send(title, message, tags=["airplane"])
        log.info(f"[알림] 휴대폰으로 데이터 조회 완료 알림을 보냈습니다: {title}")
    except Exception as e:
        log.error(f"[알림] 휴대폰 알림 전송 실패: {e}")


class CallBudgetExhausted(Exception):
    pass


def main():
    global SSL_VERIFY
    args = parse_args()
    if args.insecure_ssl:
        SSL_VERIFY = False
        log.warning("⚠️ SSL 인증서 검증을 끄고 실행합니다 (--insecure-ssl).")

    default_origins, default_dests = airports_for(args.direction)
    airports = (
        [a.strip().upper() for a in args.airports.split(",")]
        if args.airports
        else list(default_origins.keys())
    )
    destinations = (
        [a.strip().upper() for a in args.destinations.split(",")]
        if args.destinations
        else list(default_dests.keys())
    )
    nights_options = (
        [int(n.strip()) for n in args.nights.split(",")] if args.nights else TRIP_NIGHTS_OPTIONS
    )
    if args.pairs:
        try:
            pairs = parse_pairs(args.pairs)
            all_nights_pairs = set(parse_pairs(args.all_nights_pairs)) if args.all_nights_pairs else set()
        except ValueError as e:
            log.error(str(e))
            sys.exit(2)
    else:
        pairs = [(dep, arr) for dep in airports for arr in destinations]
        all_nights_pairs = set()

    total_combo_days = len(pairs) * len(nights_options) * args.days
    if args.pairs:
        log.info(f"출발:도착 짝: {', '.join(f'{d}→{a}' for d, a in pairs)}")
    else:
        log.info(f"방향: {DIRECTION_NAMES[args.direction]}")
        log.info(f"출발공항: {airports}")
        log.info(f"도착공항: {destinations}")
    log.info(f"숙박옵션: {nights_options}")
    log.info(f"검색 시작일: 오늘부터 {args.days_ahead}일 뒤 ({(date.today()+timedelta(days=args.days_ahead)).isoformat()})부터 {args.days}일치")
    log.info(f"이론상 전체 (공항x도시x숙박x날짜) 조합 수: {total_combo_days:,}개")
    log.info(f"이번 실행 호출 한도: {args.max_calls}회 (--max-calls로 조정 가능)")

    progress = load_progress()
    # 첫 접속(쿠키 확보)을 메인 스레드에서 한 번 시험해서, SSL/네트워크 문제는 바로 알 수 있게 한다.
    _tls.session = create_session()
    today = date.today()
    start_date = today + timedelta(days=args.days_ahead)
    all_dates = list(daterange(start_date, args.days))

    lock = threading.Lock()
    stop_flag = threading.Event()
    state = {"calls": 0, "debug_saved": False, "done": 0, "total": 0}
    guard = ServerErrorGuard(rest_every=args.rest_every, rest_min=args.rest_minutes)
    failed_keys = set()  # 이번 실행에서 마지막 요청이 실패한 건
    workers = max(1, args.workers)
    log.info(f"동시 실행 수(workers): {workers}")

    def mark_done():
        with lock:
            state["done"] += 1
            done, total = state["done"], state["total"]
        log.info(f"[PROGRESS] {done}/{total}")

    def worker(task):
        try:
            return worker_inner(task)
        finally:
            guard.report("other")  # 확인용 한 건을 맡고 요청 없이 끝났을 때 다른 스레드가 계속 기다리지 않게
            mark_done()

    def worker_inner(task):
        if len(task) == 5:  # 2단계: 캐시 무시하고 끝까지 받기
            dep, arr, nights, d, _ = task
            exact = True
        else:
            dep, arr, nights, d = task
            exact = False
        key = task_key(dep, arr, nights, d)
        existing = progress.get(key)
        cached = not exact and existing and not is_stale(existing, args.refresh_days)
        if not cached and not stop_flag.is_set() and not guard.wait_turn():
            stop_flag.set()
            return None
        with lock:
            existing = progress.get(key)
            if not exact and existing and not is_stale(existing, args.refresh_days):
                return existing.get("price")  # 캐시된 결과 사용, API 호출 없음
            if stop_flag.is_set() or state["calls"] >= args.max_calls:
                stop_flag.set()
                guard.stop()  # 쉬면서 기다리는 스레드도 바로 끝나게
                return None
            state["calls"] += 1
            my_n = state["calls"]
            debug = args.debug_once and not state["debug_saved"]
            if debug:
                state["debug_saved"] = True
        time.sleep(random.uniform(0, 1.5))  # 동시에 몰려서 나가지 않도록 살짝 분산
        session = get_session()

        def report(result):
            (failed_keys.discard if result == "ok" else failed_keys.add)(key)
            guard.report(result)

        quick = 0 if exact else args.quick_seconds
        price, _ = search_one_date(session, dep, arr, nights, d, progress, debug_flag=debug, quick_seconds=quick,
                                   report=report)
        save_progress(progress)  # 건마다 저장 (화면에서 중지/종료해도 결과가 남도록)
        return price

    def run_tasks(tasks):
        """tasks를 병렬로 실행하고 {task: price} 를 돌려준다."""
        out = {}
        if not tasks:
            return out
        with lock:
            state["total"] += len(tasks)
        pool = ThreadPoolExecutor(max_workers=workers)
        try:
            futures = {t: pool.submit(worker, t) for t in tasks}
            for t, f in futures.items():
                try:
                    out[t] = f.result()
                except Exception as e:  # 한 건의 실패가 전체를 멈추지 않게
                    log.error(f"작업 실패 {t}: {e}")
                    out[t] = None
        except KeyboardInterrupt:
            stop_flag.set()
            guard.stop()
            pool.shutdown(wait=False, cancel_futures=True)
            raise
        pool.shutdown(wait=True)
        if guard.gave_up:
            stop_flag.set()
        return out

    combos = [(dep, arr, n) for (dep, arr) in pairs for n in nights_options]
    coarse_dates = all_dates if args.full_scan else all_dates[:: args.coarse_step]
    price_map = {}
    smart = args.full_scan and args.smart_top > 0 and len(nights_options) > 1

    def scan(tasks, label):
        """tasks를 병렬 실행하고, 연결 끊김 등으로 기록이 안 남은 건은 --retry-passes 만큼 다시 시도."""
        log.info(f"{label}: {len(tasks)}건")
        price_map.update(run_tasks(tasks))
        for pass_no in range(1, args.retry_passes + 1):
            # 예전 결과가 남아 있어도 이번에 실패했으면 다시 시도한다
            failed = [t for t in tasks if task_key(*t) in failed_keys or task_key(*t) not in progress]
            if not failed or stop_flag.is_set():
                break
            log.info(f"실패한 {len(failed)}건 재시도 ({pass_no}/{args.retry_passes}회차), 잠시 대기...")
            time.sleep(20)
            price_map.update(run_tasks(failed))

    def price_of(dep, arr, n, d):
        entry = progress.get(task_key(dep, arr, n, d))
        return entry.get("price") if entry else None

    scanned = []  # 이번 실행에서 다룬 (dep, arr, nights, date) 전부, 2단계 후보를 고를 때 씀

    def scan_and_remember(tasks, label):
        scanned.extend(tasks)
        scan(tasks, label)

    interrupted = False
    try:
        if smart:
            primary = min(nights_options)
            others = [n for n in nights_options if n != primary]
            log.info(
                f"스마트 모드: {primary}박은 전 날짜, 그 외 숙박({others})은 {primary}박이 싼 상위 {args.smart_top}개 날짜만 검색"
            )
            scan_and_remember([(dep, arr, primary, d) for (dep, arr) in pairs for d in coarse_dates],
                 f"1차 스캔({primary}박, 전체 날짜)")
            if not stop_flag.is_set():
                second = []
                for (dep, arr) in pairs:
                    found = [(d, price_of(dep, arr, primary, d)) for d in coarse_dates]
                    priced = sorted((x for x in found if x[1]), key=lambda x: x[1])
                    dates = [d for d, _ in priced[: args.smart_top]]
                    if (dep, arr) in all_nights_pairs:  # 돌아오는 날 비행기가 없어 2박만 비었을 수 있음
                        dates += [d for d, p in found if not p]
                    second += [(dep, arr, n, d) for d in dates for n in others]
                if second:
                    scan_and_remember(second, "2차 스캔(그 외 숙박, 싼 날짜만)")
        else:
            first_label = "전체 날짜" if args.full_scan else f"{args.coarse_step}일 간격"
            scan_and_remember([(dep, arr, n, d) for (dep, arr, n) in combos for d in coarse_dates],
                 f"1차 스캔({first_label})")

            if not args.full_scan and not stop_flag.is_set():
                refine_tasks = []
                for (dep, arr, n) in combos:
                    priced = [
                        (d, price_map[(dep, arr, n, d)])
                        for d in coarse_dates
                        if price_map.get((dep, arr, n, d))
                    ]
                    priced.sort(key=lambda x: x[1])
                    candidate_dates = [d for d, _ in priced[: args.refine_top]]
                    targets = set()
                    for cd in candidate_dates:
                        for offset in range(-args.coarse_step + 1, args.coarse_step):
                            d = cd + timedelta(days=offset)
                            if (
                                start_date <= d < start_date + timedelta(days=args.days)
                                and d not in coarse_dates
                            ):
                                targets.add(d)
                    refine_tasks += [(dep, arr, n, d) for d in sorted(targets)]
                if refine_tasks:
                    scan_and_remember(refine_tasks, "2차 정밀 스캔")

        if args.quick_seconds and not stop_flag.is_set():
            exact = pick_exact_tasks(scanned, progress, args.weekend_max, args.weekday_max,
                                     args.exact_margin, args.exact_top)
            if exact:
                log.info(
                    f"2단계 정밀 확인: {len(exact)}건 (기준 금액의 {args.exact_margin:g}배 이하이거나 가장 싼 "
                    f"{args.exact_top}건)을 끝까지 다시 받습니다"
                )
                price_map.update(run_tasks([t + ("exact",) for t in exact]))

        if guard.gave_up:
            log.warning("⚠️ 네이버 서버 오류로 검색을 다 못 끝냈습니다. "
                        "나중에 같은 조건으로 다시 실행하면 못 받은 건부터 이어서 진행됩니다.")
        elif stop_flag.is_set():
            log.warning(
                f"⚠️ 이번 실행 호출 한도({args.max_calls}회)에 도달해서 중단합니다. "
                "같은 명령을 다시 실행하면 이어서 진행됩니다."
            )
    except KeyboardInterrupt:
        interrupted = True
        log.warning("중단됨 (Ctrl+C). 진행상황은 저장하고 종료합니다.")
    finally:
        save_progress(progress)
        log.info(f"이번 실행 API 호출 수: {state['calls']}")

    print_cheapest(progress)
    partial_count = sum(1 for e in progress.values() if e.get("partial"))
    if partial_count:
        log.info(f"여행사 응답을 다 받기 전 값(부분 결과)이 {partial_count}건 있습니다. "
                 "기준 금액 근처와 가장 싼 건은 2단계에서 끝까지 다시 확인합니다.")

    results = build_results_from_progress(progress, args.weekend_max, args.weekday_max)
    if not results:
        log.info(f"가격 기준(주말 {args.weekend_max:,}원/평일 {args.weekday_max:,}원)을 만족하는 항공권이 없어서 CSV는 만들지 않았습니다.")
    else:
        df = pd.DataFrame(results)
        out_csv = DATA_DIR / "naver_flights_japan_results.csv"
        df.to_csv(out_csv, index=False, encoding="utf-8-sig")
        log.info(f"결과 저장(누적 기준): {out_csv} (총 {len(results)}건)")

    if not args.no_db_sync:
        auto_db_sync()

    if not args.no_notify and not stop_flag.is_set() and not interrupted:
        auto_notify(progress, scanned, args.weekend_max, args.weekday_max)

    if guard.gave_up:
        sys.exit(EXIT_SERVER_ERROR)  # 자동 검색(daily_search.py)이 다 끝난 것으로 기록하지 않게


if __name__ == "__main__":
    main()
