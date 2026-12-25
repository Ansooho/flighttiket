#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
유튜브에 올린 쇼츠 기록 (같은 항공권으로 영상을 두 번 만들지 않게).

- 자동 업로드(auto_shorts.py)와 PC 검색 화면에서 올린 영상이 여기 기록됩니다.
- PC 기록: data/shorts_uploads.json (git 에 안 올라감).
- supabase_config.json 이 있으면 Supabase 표 shorts_uploads 에도 올려서, 폰 대시보드에서 올린 기록과 합쳐 봅니다.
  표가 아직 없거나 연결이 안 되면 PC 기록만 쓰고, 못 올린 것은 다음에 다시 올립니다.
  표 만드는 SQL 은 README 의 "쇼츠 업로드 기록" 에 있습니다.

한 줄 모양:
  {"video_id", "dep", "arr", "dep_date", "ret_date", "nights", "price",
   "how": "auto" | "pc" | "phone", "privacy", "channel", "uploaded_at"}
같은 항공권인지는 출발·도착 공항과 가는 날·오는 날로 봅니다 (ui/shorts.js 의 UPLOADS 와 같은 규칙).

표준 라이브러리만 씁니다.
"""

import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILE = HERE / "data" / "shorts_uploads.json"
CONFIG = HERE / "supabase_config.json"
TABLE = "shorts_uploads"
HOWS = ("auto", "pc", "phone")
KEEP_DAYS = 1100  # 돌아오는 날이 이보다 오래 지난 기록은 지워요 (도시마다 몇 번째 영상인지 세어 주제를 바꾸므로 넉넉히)
FIELDS = ("video_id", "dep", "arr", "dep_date", "ret_date", "nights", "price", "how", "privacy", "channel", "uploaded_at")

_lock = threading.Lock()
_CODE = re.compile(r"[A-Z]{3}")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_VID = re.compile(r"[A-Za-z0-9_-]{1,40}")


def key_of(e: dict) -> str:
    return "|".join(str(e.get(k, "")) for k in ("dep", "arr", "dep_date", "ret_date"))


def clean(e: dict):
    """들어온 기록을 검사해서 정리한 dict, 모양이 이상하면 None."""
    if not isinstance(e, dict):
        return None
    try:
        out = {
            "video_id": str(e.get("video_id") or "").strip(),
            "dep": str(e.get("dep") or "").strip().upper(),
            "arr": str(e.get("arr") or "").strip().upper(),
            "dep_date": str(e.get("dep_date") or "")[:10],
            "ret_date": str(e.get("ret_date") or "")[:10],
            "nights": int(e["nights"]) if e.get("nights") not in (None, "") else None,
            "price": int(e["price"]) if e.get("price") not in (None, "") else None,
            "how": str(e.get("how") or "pc"),
            "privacy": str(e.get("privacy") or "")[:20],
            "channel": str(e.get("channel") or "")[:100],
            "uploaded_at": str(e.get("uploaded_at") or "")[:40] or datetime.now().astimezone().isoformat(timespec="seconds"),
        }
    except (TypeError, ValueError, KeyError):
        return None
    if not (_VID.fullmatch(out["video_id"]) and _CODE.fullmatch(out["dep"]) and _CODE.fullmatch(out["arr"])
            and _DAY.fullmatch(out["dep_date"])):
        return None
    if not _DAY.fullmatch(out["ret_date"]):
        if out["nights"] is None:
            return None
        out["ret_date"] = (date.fromisoformat(out["dep_date"]) + timedelta(days=out["nights"])).isoformat()
    if out["nights"] is None:
        out["nights"] = (date.fromisoformat(out["ret_date"]) - date.fromisoformat(out["dep_date"])).days
    if out["how"] not in HOWS:
        out["how"] = "pc"
    return out


def entry(row: dict, video_id: str, how: str, privacy: str = "", channel: str = "") -> dict:
    """영상 만들 때 쓴 한 줄(row)과 올린 영상 ID로 기록 한 줄을 만든다."""
    return clean({**{k: row.get(k) for k in ("dep", "arr", "dep_date", "ret_date", "nights", "price")},
                  "video_id": video_id, "how": how, "privacy": privacy, "channel": channel})


def _read() -> list:
    try:
        v = json.loads(FILE.read_text(encoding="utf-8-sig"))
        return v if isinstance(v, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _write(items: list):
    cut = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    items = [x for x in items if x.get("ret_date", "") >= cut][-2000:]
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, FILE)


def load_local() -> list:
    """PC에 남은 기록 (synced: Supabase 에 올렸는지)."""
    out = []
    for x in _read():
        c = clean(x)
        if c:
            c["synced"] = bool(x.get("synced"))
            out.append(c)
    return out


# ---------- Supabase ----------

def _config():
    url, key = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not (url and key):
        try:
            cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
            url, key = cfg["url"], cfg["service_key"]
        except (OSError, json.JSONDecodeError, KeyError, TypeError):
            return None
    url, key = str(url).strip().rstrip("/"), str(key).strip()
    return (url, key) if url and key else None


def _headers(key: str, extra=None) -> dict:
    h = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):  # 예전 방식(JWT) service_role 키
        h["Authorization"] = "Bearer " + key
    h.update(extra or {})
    return h


class RemoteError(Exception):
    pass


def _why(e) -> str:
    body = ""
    try:
        body = e.read().decode("utf-8", "replace")[:300]
    except Exception:
        pass
    if getattr(e, "code", 0) == 404 or "PGRST205" in body or "does not exist" in body:
        return "Supabase 에 shorts_uploads 표가 아직 없어요. README 의 '쇼츠 업로드 기록' SQL 을 한 번 실행하면 폰과 기록을 나눠 봐요."
    return f"Supabase 업로드 기록 연결 실패 ({getattr(e, 'code', '')}) {body[:120]}".strip()


def push(items: list, timeout: float = 8) -> None:
    """Supabase 표에 올린다. 같은 video_id 는 무시. 실패하면 RemoteError."""
    cfg = _config()
    if not cfg:
        raise RemoteError("")  # Supabase 를 안 쓰는 PC
    url, key = cfg
    body = json.dumps([{k: x[k] for k in FIELDS} for x in items]).encode("utf-8")
    req = urllib.request.Request(f"{url}/rest/v1/{TABLE}?on_conflict=video_id", data=body, method="POST",
                                 headers=_headers(key, {"Prefer": "resolution=ignore-duplicates,return=minimal"}))
    try:
        with urllib.request.urlopen(req, timeout=timeout):
            pass
    except urllib.error.HTTPError as e:
        raise RemoteError(_why(e))
    except (urllib.error.URLError, OSError) as e:
        raise RemoteError(f"Supabase 에 연결하지 못했어요: {e}")


def remote(timeout: float = 8) -> list:
    """Supabase 표의 기록 (폰에서 올린 것 포함). 실패하면 RemoteError."""
    cfg = _config()
    if not cfg:
        raise RemoteError("")
    url, key = cfg
    qs = urllib.parse.urlencode({"select": ",".join(FIELDS), "order": "uploaded_at.desc", "limit": "2000",
                                 "ret_date": "gte." + (date.today() - timedelta(days=KEEP_DAYS)).isoformat()})
    req = urllib.request.Request(f"{url}/rest/v1/{TABLE}?{qs}", headers=_headers(key))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RemoteError(_why(e))
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
        raise RemoteError(f"Supabase 에 연결하지 못했어요: {e}")
    return [c for c in (clean(x) for x in (data if isinstance(data, list) else [])) if c]


# ---------- 기록하기 / 모두 보기 ----------

def _mark_synced(ids: set):
    with _lock:
        items = _read()
        for x in items:
            if x.get("video_id") in ids:
                x["synced"] = True
        _write(items)


def record(e: dict, sync: bool = True) -> dict:
    """한 줄을 PC 기록에 더하고 (이미 있으면 그대로) Supabase 에도 올려 본다. {"ok", "entry", "note"}"""
    c = clean(e)
    if not c:
        raise ValueError("업로드 기록 모양이 올바르지 않아요")
    with _lock:
        items = _read()
        if not any(x.get("video_id") == c["video_id"] for x in items):
            items.append({**c, "synced": False})
            _write(items)
    note = ""
    if sync:
        try:
            push([c])
            _mark_synced({c["video_id"]})
        except RemoteError as err:
            note = str(err)
    return {"ok": True, "entry": c, "note": note}


def all_uploads() -> dict:
    """PC 기록과 Supabase 기록을 합친 것 (최근 것이 뒤). 못 올렸던 PC 기록은 이때 다시 올려 본다.
    {"uploads": [...], "note": 연결 문제 안내(없으면 "")}"""
    local = load_local()
    note, far = "", []
    try:
        todo = [x for x in local if not x["synced"]]
        if todo:
            push(todo)
            _mark_synced({x["video_id"] for x in todo})
        far = remote()
    except RemoteError as err:
        note = str(err)
    seen, out = set(), []
    for x in far + local:
        if x["video_id"] in seen:
            continue
        seen.add(x["video_id"])
        out.append({k: x[k] for k in FIELDS})
    out.sort(key=lambda x: x["uploaded_at"])
    return {"uploads": out, "note": note}


def find(uploads: list, row: dict):
    """같은 항공권(노선·가는 날·오는 날)으로 올린 가장 최근 기록, 없으면 None."""
    k = key_of(clean({**row, "video_id": "xxxxxxxx"}) or {})
    hits = [x for x in uploads if key_of(x) == k]
    return max(hits, key=lambda x: x["uploaded_at"]) if hits else None
