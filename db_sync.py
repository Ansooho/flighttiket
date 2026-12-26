#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data/progress.json 의 수집 결과를 Supabase DB(price_history)에 올립니다.

- naver_flights_japan.py 가 검색을 마치면 자동으로 이 업로드를 부릅니다(--no-db-sync 로 끌 수 있음).
  그래서 보통은 직접 실행할 필요가 없고, 업로드가 실패했을 때 다시 올리는 용도로 씁니다.
- 반대로 --pull 은 다른 곳(GitHub 의 매일 검색)에서 올린 가격을 DB 에서 받아 data/progress.json 에 합칩니다.
  자동 검색(daily_search.py)과 검색 화면(flight_ui.py)이 알아서 부르고, 쇼츠와 TOP 5 도 합쳐진 가격을 씁니다.
- 이미 올린 것(마지막 동기화 시각 이전)은 건너뛰므로 여러 번 실행해도 안전합니다.
- 설정(둘 중 하나):
    1) 같은 폴더의 supabase_config.json
       {"url": "https://xxxx.supabase.co", "service_key": "secret 키(sb_secret_...) 또는 service_role 키"}
    2) 환경 변수 SUPABASE_URL, SUPABASE_SERVICE_KEY (서버 등 파일을 두기 어려운 곳에서 실행할 때)
  ※ 이 키는 비밀입니다. 이 파일은 웹에 올리지 마세요.
"""

import base64
import json
import os
import sys
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
PROGRESS = HERE / "data" / "progress.json"
STATE = HERE / "data" / "sync_state.json"
CONFIG = HERE / "supabase_config.json"
BATCH = 500
PULL_DAYS = 31   # 최근 이 날수 안에 검색한 가격을 받아요 (매일 30일 뒤를 검색하니, 아직 떠나지 않은 것은 다 들어와요)
PULL_PAGE = 1000  # Supabase 가 한 번에 주는 최대 줄 수


class SyncError(Exception):
    pass


def is_configured() -> bool:
    return bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_KEY")) or CONFIG.exists()


def load_config() -> tuple:
    """(url, key) 를 돌려준다. 환경 변수가 있으면 그것을, 없으면 supabase_config.json 을 쓴다."""
    url, key = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not (url and key):
        if not CONFIG.exists():
            raise SyncError('supabase_config.json 이 없습니다. {"url": "https://xxxx.supabase.co", "service_key": "..."} 형태로 만들어 주세요.')
        try:
            cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
            url, key = cfg["url"], cfg["service_key"]
        except (json.JSONDecodeError, KeyError, TypeError):
            raise SyncError(
                "supabase_config.json 내용이 올바르지 않습니다. 따옴표(\")와 중괄호까지 아래처럼 적고 저장하세요:\n"
                '{"url": "https://xxxx.supabase.co", "service_key": "service_role 키"}'
            )
    key = key.strip()
    if key.startswith("sb_publishable_"):
        raise SyncError("service_key 에 publishable 키가 들어 있습니다. 'sb_secret_' 로 시작하는 secret 키(또는 service_role 키)로 바꾸세요.")
    if key.startswith("eyJ"):
        try:
            part = key.split(".")[1]
            role = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("role")
        except Exception:
            role = None
        if role == "anon":
            raise SyncError("service_key 에 anon 키가 들어 있습니다. service_role 키(또는 sb_secret_ 키)로 바꾸세요.")
    return url.strip().rstrip("/"), key


def upload_partial_flag() -> bool:
    """settings.json 의 db_upload_partial. price_history 에 partial 열을 만든 사람만 true 로 켠다."""
    try:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import flight_settings
        return bool(flight_settings.load_settings()["db_upload_partial"])
    except Exception:
        return False


def build_rows(progress: dict, last: str = "", include_partial: bool = False) -> list:
    """progress.json 에서 마지막 업로드(last) 뒤에 검색한 결과를 price_history 행으로 만든다.

    연결이 끊겨 중간까지만 받은 결과(partial)도 가격 그대로 올린다. 다음 실행에서 다시 검색하면
    더 새 scanned_at 으로 한 줄이 더 올라가서 latest_prices 는 다시 검색한 값을 보여 준다.
    partial 표시 자체는 include_partial 이 True 일 때만 보낸다(열이 없는 테이블에 보내면 업로드가 실패함).
    """
    rows = []
    for k, e in progress.items():
        scanned_at = e.get("scanned_at")
        if not scanned_at or scanned_at <= last or e.get("from_db"):  # DB 에서 받은 것은 다시 올리지 않음
            continue
        dep, arr, nights, dep_date = k.split("|")
        row = {
            "dep": dep, "arr": arr, "nights": int(nights), "dep_date": dep_date,
            "price": e.get("price"),
            "out_flight": e.get("out_flight", ""), "in_flight": e.get("in_flight", ""),
            "scanned_at": scanned_at,
        }
        if include_partial:
            row["partial"] = bool(e.get("partial"))
        rows.append(row)
    return rows


def _headers(key: str) -> dict:
    h = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):  # 예전 방식(JWT) service_role 키일 때만 Authorization 헤더도 보냄
        h["Authorization"] = "Bearer " + key
    return h


def sync() -> int:
    """새 결과를 올리고 올린 건수를 돌려준다. 문제가 있으면 SyncError."""
    url, key = load_config()
    if not PROGRESS.exists():
        raise SyncError("data/progress.json 이 없습니다. 먼저 검색을 실행하세요.")

    endpoint = url + "/rest/v1/price_history"
    headers = {**_headers(key), "Prefer": "resolution=ignore-duplicates,return=minimal"}
    params = {"on_conflict": "dep,arr,nights,dep_date,scanned_at"}

    progress = json.loads(PROGRESS.read_text(encoding="utf-8"))
    last = json.loads(STATE.read_text(encoding="utf-8")).get("last", "") if STATE.exists() else ""

    rows = build_rows(progress, last, include_partial=upload_partial_flag())

    if not rows:
        print("[DB] 새로 올릴 결과가 없습니다.", flush=True)
        return 0

    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        try:
            r = requests.post(endpoint, headers=headers, params=params, data=json.dumps(chunk), timeout=60)
        except requests.RequestException as e:
            raise SyncError(f"[DB] 업로드 중 네트워크 오류: {e}")
        if not r.ok:
            raise SyncError(f"[DB] 업로드 실패 ({r.status_code}): {r.text[:300]}")
        print(f"[DB] {i + len(chunk)}/{len(rows)}건 업로드", flush=True)

    STATE.write_text(json.dumps({"last": max(r["scanned_at"] for r in rows)}), encoding="utf-8")
    print(f"[DB] 완료: 총 {len(rows)}건", flush=True)
    return len(rows)


def fetch_recent(today: date = None) -> list:
    """DB 에서 최근 PULL_DAYS 일 안에 검색했고 아직 떠나지 않은 항공권. 문제가 있으면 SyncError."""
    url, key = load_config()
    today = today or date.today()
    params = {
        "select": "dep,arr,nights,dep_date,price,out_flight,in_flight,scanned_at",
        "dep_date": "gte." + today.isoformat(),
        "scanned_at": "gte." + (today - timedelta(days=PULL_DAYS - 1)).isoformat(),
        "order": "scanned_at.desc,dep,arr,nights,dep_date", "limit": str(PULL_PAGE),
    }
    rows = []
    while True:
        try:
            r = requests.get(url + "/rest/v1/price_history", headers=_headers(key), params={**params, "offset": str(len(rows))}, timeout=20)
            page = r.json() if r.ok else None
        except (requests.RequestException, ValueError) as e:
            raise SyncError(f"[DB] 가격을 받는 중 오류: {e}")
        if not isinstance(page, list):
            raise SyncError(f"[DB] 가격 받기 실패 ({r.status_code}): {r.text[:300]}")
        rows += page
        if not page:  # 한 번에 주는 줄 수가 서버 설정마다 달라서, 빈 쪽이 나올 때까지 받아요
            return rows


def merge_rows(progress: dict, rows: list) -> int:
    """DB 행 가운데 progress 보다 나중에 검색한 것만 넣고, 넣은 건수를 돌려준다.

    DB 에는 끝까지 받은 값인지(partial)가 없어서 "빠른 확인 값"으로 봅니다. 그래서 쇼츠를 만들기 전 자동 검색과
    TOP 5 의 [지금 가격으로 다시 확인]이 싼 표를 네이버에서 다시 확인합니다.
    """
    n = 0
    for r in rows:
        try:
            # timestamptz 열이면 "+00:00" 이 붙어 오지만, 올릴 때 적은 시각(한국 시간) 그대로라 뒤만 떼면 됩니다
            at = datetime.fromisoformat(str(r["scanned_at"])[:19]).isoformat()
            key = f"{r['dep']}|{r['arr']}|{int(r['nights'])}|{date.fromisoformat(str(r['dep_date'])[:10]).isoformat()}"
            price = None if r["price"] is None else int(r["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if at <= ((progress.get(key) or {}).get("scanned_at") or ""):
            continue
        progress[key] = {"price": price, "out_flight": r.get("out_flight") or "", "in_flight": r.get("in_flight") or "",
                         "scanned_at": at, "from_db": True}
        if price is not None:
            progress[key]["partial"] = True
        n += 1
    return n


def pull(lock=None, busy=None) -> int:
    """DB 의 새 가격을 data/progress.json 에 합치고 합친 건수를 돌려준다. 문제가 있으면 SyncError.

    lock: 같은 프로그램 안에서 progress.json 을 쓰는 다른 스레드와 겹치지 않게 하는 잠금.
    busy(): 받는 사이 검색이 시작됐으면 True. 검색이 파일을 통째로 다시 쓰므로 그때는 합치지 않습니다.
    """
    rows = fetch_recent()
    with lock or nullcontext():
        if busy and busy():
            return 0
        try:
            progress = json.loads(PROGRESS.read_text(encoding="utf-8")) if PROGRESS.exists() else {}
        except (OSError, ValueError) as e:  # 읽지 못한 파일을 덮어쓰면 저장된 가격이 사라져요
            raise SyncError(f"data/progress.json 을 읽지 못해서 DB 가격을 합치지 않았습니다: {e}")
        n = merge_rows(progress, rows)
        if n:
            PROGRESS.parent.mkdir(exist_ok=True)
            tmp = PROGRESS.with_suffix(".pull.tmp")
            try:
                tmp.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp, PROGRESS)
            except OSError as e:
                raise SyncError(f"data/progress.json 에 저장하지 못했습니다: {e}")
    return n


def main():
    try:
        if "--pull" in sys.argv[1:]:
            if is_configured():
                print(f"[DB] 다른 곳에서 검색한 새 가격 {pull()}건을 받았습니다.", flush=True)
            else:
                print("[DB] supabase_config.json 이 없어 DB 가격 받기를 건너뜁니다.", flush=True)
        else:
            sync()
    except SyncError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
