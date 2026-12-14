#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data/progress.json 의 수집 결과를 Supabase DB(price_history)에 올립니다.

- 이미 올린 것(마지막 동기화 시각 이전)은 건너뛰므로 여러 번 실행해도 안전합니다.
- 설정: 같은 폴더의 supabase_config.json
    {"url": "https://xxxx.supabase.co", "service_key": "secret 키(sb_secret_...) 또는 service_role 키"}
  ※ 이 키는 비밀입니다. 이 파일은 웹에 올리지 마세요.
"""

import json
import sys
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
PROGRESS = HERE / "data" / "progress.json"
STATE = HERE / "data" / "sync_state.json"
CONFIG = HERE / "supabase_config.json"
BATCH = 500


def main():
    if not CONFIG.exists():
        sys.exit('supabase_config.json 이 없습니다. {"url": "https://xxxx.supabase.co", "service_key": "..."} 형태로 만들어 주세요.')
    if not PROGRESS.exists():
        sys.exit("data/progress.json 이 없습니다. 먼저 검색을 실행하세요.")

    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        cfg["url"], cfg["service_key"]
    except (json.JSONDecodeError, KeyError, TypeError):
        sys.exit(
            "supabase_config.json 내용이 올바르지 않습니다. 따옴표(\")와 중괄호까지 아래처럼 적고 저장하세요:\n"
            '{"url": "https://xxxx.supabase.co", "service_key": "service_role 키"}'
        )
    endpoint = cfg["url"].rstrip("/") + "/rest/v1/price_history"
    key = cfg["service_key"].strip()
    if key.startswith("sb_publishable_"):
        sys.exit("service_key 에 publishable 키가 들어 있습니다. 'sb_secret_' 로 시작하는 secret 키(또는 service_role 키)로 바꾸세요.")
    if key.startswith("eyJ"):
        try:
            import base64
            part = key.split(".")[1]
            role = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("role")
        except Exception:
            role = None
        if role == "anon":
            sys.exit("service_key 에 anon 키가 들어 있습니다. service_role 키(또는 sb_secret_ 키)로 바꾸세요.")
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

    rows = []
    for key, e in progress.items():
        scanned_at = e.get("scanned_at")
        if not scanned_at or scanned_at <= last:
            continue
        dep, arr, nights, dep_date = key.split("|")
        rows.append({
            "dep": dep, "arr": arr, "nights": int(nights), "dep_date": dep_date,
            "price": e.get("price"),
            "out_flight": e.get("out_flight", ""), "in_flight": e.get("in_flight", ""),
            "scanned_at": scanned_at,
        })

    if not rows:
        print("[DB] 새로 올릴 결과가 없습니다.")
        return

    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        r = requests.post(endpoint, headers=headers, params=params, data=json.dumps(chunk), timeout=60)
        if not r.ok:
            sys.exit(f"[DB] 업로드 실패 ({r.status_code}): {r.text[:300]}")
        print(f"[DB] {i + len(chunk)}/{len(rows)}건 업로드")

    STATE.write_text(json.dumps({"last": max(r["scanned_at"] for r in rows)}), encoding="utf-8")
    print(f"[DB] 완료: 총 {len(rows)}건")


if __name__ == "__main__":
    main()
