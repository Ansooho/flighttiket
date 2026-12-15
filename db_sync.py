#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data/progress.json 의 수집 결과를 Supabase DB(price_history)에 올립니다.

- naver_flights_japan.py 가 검색을 마치면 자동으로 이 업로드를 부릅니다(--no-db-sync 로 끌 수 있음).
  그래서 보통은 직접 실행할 필요가 없고, 업로드가 실패했을 때 다시 올리는 용도로 씁니다.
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
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
PROGRESS = HERE / "data" / "progress.json"
STATE = HERE / "data" / "sync_state.json"
CONFIG = HERE / "supabase_config.json"
BATCH = 500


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
        if not scanned_at or scanned_at <= last:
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


def sync() -> int:
    """새 결과를 올리고 올린 건수를 돌려준다. 문제가 있으면 SyncError."""
    url, key = load_config()
    if not PROGRESS.exists():
        raise SyncError("data/progress.json 이 없습니다. 먼저 검색을 실행하세요.")

    endpoint = url + "/rest/v1/price_history"
    headers = {
        "apikey": key,
        "Content-Type": "application/json",
        "Prefer": "resolution=ignore-duplicates,return=minimal",
    }
    if key.startswith("eyJ"):  # 예전 방식(JWT) service_role 키일 때만 Authorization 헤더도 보냄
        headers["Authorization"] = "Bearer " + key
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


def main():
    try:
        sync()
    except SyncError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
