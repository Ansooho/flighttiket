#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
쇼츠 배경으로 쓸 "내 사진"(ChatGPT 앱 등으로 직접 만들어 저장한 그림)을 도시별로 모아 두고 영상마다 돌려써요.

- 보관함은 하나예요: Supabase Storage 의 공개 버킷 city-photos/<도착 공항>/ . PC·폰·GitHub 서버가 모두 여기서 씁니다.
- PC 에서는 저장소 폴더의 "배경사진/<공항 도시>" 폴더(예: 배경사진/KIX 오사카(간사이))에 그림 파일을 넣으면,
  다음 영상을 만들 때 보관함으로 올라가요. 폰에서는 대시보드의 "배경 사진" 칸에서 올려요.
- 영상마다 사진 5장을 무작위로 골라요. 아직 안 쓴 사진을 먼저, 바로 전 영상에 쓴 사진은 되도록 빼요 (쓴 시각은 보관함의 used/<공항>.json).
- supabase_config.json 이 없으면 PC 폴더의 사진만 써요.

    python city_photos.py            # 도시별 사진 장수 보기 (PC 폴더를 보관함에 올리면서)
"""

import hashlib
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import db_sync  # noqa: E402  Supabase 주소와 키 (supabase_config.json 또는 환경 변수)
import flight_settings  # noqa: E402

BUCKET = "city-photos"
FOLDER = HERE / "배경사진"
WANT = 5
EXTS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
MAX_BYTES = 10 * 1024 * 1024
SYNCED = HERE / "data" / "city_photos_synced.json"  # PC 폴더에서 이미 올린 파일 (이름|크기 -> 보관함 이름)
_LOCK = threading.Lock()


def cities() -> dict:
    """공항 코드 -> 도시 이름 (일본 + 한국)."""
    d = flight_settings.DEFAULTS
    return {**d["japan_airports"], **d["domestic_airports"]}


def local_dir(arr: str) -> Path:
    return FOLDER / f"{arr} {cities().get(arr, '')}".strip()


def make_folders() -> None:
    """배경사진/ 아래에 도시마다 빈 폴더를 만들어 둬요 (사진을 어디에 넣을지 바로 보이게)."""
    try:
        for arr in cities():
            local_dir(arr).mkdir(parents=True, exist_ok=True)
    except OSError:
        pass


def local_files(arr: str) -> list:
    d = local_dir(arr)
    try:
        return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in EXTS and 0 < p.stat().st_size <= MAX_BYTES)
    except OSError:
        return []


# ---------- Supabase Storage (표준 라이브러리만) ----------

class Store:
    def __init__(self, url: str, key: str, opener=urllib.request.urlopen):
        self.url, self.key, self.open = url.rstrip("/"), key, opener

    def _req(self, method: str, path: str, body=None, ctype="application/json", extra=None):
        h = {**db_sync._headers(self.key), "Content-Type": ctype, **(extra or {})}
        data = json.dumps(body).encode("utf-8") if isinstance(body, (dict, list)) else body
        req = urllib.request.Request(self.url + "/storage/v1" + path, data=data, method=method, headers=h)
        with self.open(req, timeout=60) as r:
            raw = r.read()
        try:
            return json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            return raw

    def ensure_bucket(self) -> None:
        try:
            self._req("POST", "/bucket", {"id": BUCKET, "name": BUCKET, "public": True, "file_size_limit": MAX_BYTES})
        except urllib.error.HTTPError as e:
            if e.code not in (400, 409):  # 이미 있음
                raise

    def names(self, arr: str) -> list:
        try:
            out = self._req("POST", f"/object/list/{BUCKET}", {"prefix": arr + "/", "limit": 1000, "offset": 0})
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):  # 버킷이 아직 없음
                return []
            raise
        return sorted(f"{arr}/{o['name']}" for o in (out or []) if isinstance(o, dict) and Path(o.get("name", "")).suffix.lower() in EXTS)

    def upload(self, path: str, data: bytes, ctype: str) -> None:
        self._req("POST", f"/object/{BUCKET}/{urllib.parse.quote(path)}", data, ctype, {"x-upsert": "true"})

    def read_json(self, path: str) -> dict:
        try:
            v = self._req("GET", f"/object/{BUCKET}/{urllib.parse.quote(path)}")
            return v if isinstance(v, dict) else {}
        except (urllib.error.HTTPError, urllib.error.URLError, OSError):
            return {}

    def public_url(self, path: str) -> str:
        return f"{self.url}/storage/v1/object/public/{BUCKET}/{urllib.parse.quote(path)}"


def store():
    """설정이 있으면 Store, 없으면 None."""
    if not db_sync.is_configured():
        return None
    try:
        url, key = db_sync.load_config()
    except db_sync.SyncError:
        return None
    return Store(url, key)


def _load(path: Path) -> dict:
    try:
        v = json.loads(path.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def sync(arr: str, st, synced_file: Path = None) -> int:
    """PC 폴더에 새로 넣은 사진을 보관함에 올려요. 올린 장수."""
    synced_file = synced_file or SYNCED
    done = _load(synced_file)
    n = 0
    new = [p for p in local_files(arr) if f"{arr}/{p.name}|{p.stat().st_size}" not in done]
    if new:
        st.ensure_bucket()
    for p in new:
        k = f"{arr}/{p.name}|{p.stat().st_size}"
        if k in done:
            continue
        data = p.read_bytes()
        name = f"{arr}/pc_{hashlib.sha1(data).hexdigest()[:12]}{p.suffix.lower().replace('.jpeg', '.jpg')}"
        st.upload(name, data, EXTS[p.suffix.lower()])
        done[k] = name
        n += 1
    if n:
        synced_file.parent.mkdir(parents=True, exist_ok=True)
        synced_file.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
    return n


def rotate(names: list, used: dict, want: int, now: float, rnd=None) -> tuple:
    """무작위로 섞되, 최근에 쓴 사진은 뒤로 (한 번도 안 쓴 것 → 오래전에 쓴 것 → 최근에 쓴 것). 직접 고를 필요가 없어요.
    앞의 want 장을 지금 쓴 것으로 적은 기록도 돌려줘요."""
    import random
    order = list(names)
    (rnd or random).shuffle(order)
    recent = sorted({used[n] for n in order if n in used}, reverse=True)[:1]  # 바로 전 영상에 쓴 것
    order.sort(key=lambda n: (used.get(n, 0) in recent and n in used, n in used))  # 안 쓴 것 먼저, 바로 전에 쓴 것은 맨 뒤 (섞인 순서는 유지)
    keep = {n: used[n] for n in names if n in used}
    for n in order[:want]:
        keep[n] = now
    return order, keep


def photos(arr: str, want: int = WANT, st=None, use=True, now: float = None) -> dict:
    """{"photos": [{url, by, link, src:"own"}], "city": 도시 이름, "count": 장수}. 사진이 없으면 photos 가 [].
    use=False 면 쓴 것으로 적지 않아요 (장수만 볼 때)."""
    arr = str(arr or "").upper()
    if arr not in cities():
        raise ValueError("모르는 공항이에요: " + arr[:5])
    st = store() if st is None else st
    now = time.time() if now is None else now
    with _LOCK:
        if st:
            try:
                sync(arr, st)
            except Exception as e:  # 올리기에 실패해도 이미 있는 사진은 써요
                print(f"[배경 사진] {arr} PC 폴더 사진을 올리지 못했어요: {e}")
            names = st.names(arr)
            used = st.read_json(f"used/{arr}.json")
            order, keep = rotate(names, used, want, now)
            if use and names:
                try:
                    st.upload(f"used/{arr}.json", json.dumps(keep).encode("utf-8"), "application/json")
                except Exception:
                    pass
            urls = [st.public_url(n) for n in order]
        else:  # 보관함 없이 PC 폴더만
            files = {p.name: p for p in local_files(arr)}
            used_file = HERE / "data" / "city_photos_used.json"
            all_used = _load(used_file)
            order, keep = rotate(list(files), all_used.get(arr, {}), want, now)
            if use and files:
                all_used[arr] = keep
                used_file.parent.mkdir(parents=True, exist_ok=True)
                used_file.write_text(json.dumps(all_used, ensure_ascii=False), encoding="utf-8")
            urls = [f"/api/city_photo/{arr}/{urllib.parse.quote(n)}" for n in order]
    return {"photos": [{"url": u, "by": "", "link": "", "src": "own"} for u in urls], "city": cities()[arr], "count": len(urls)}


def counts(st=None) -> list:
    """[{arr, city, count, folder}] 도시마다 몇 장인지."""
    st = store() if st is None else st
    out = []
    for arr, city in cities().items():
        try:
            n = photos(arr, st=st, use=False)["count"]
        except Exception:
            n = len(local_files(arr))
        out.append({"arr": arr, "city": city, "count": n, "folder": str(local_dir(arr).relative_to(HERE))})
    return out


def read_local(arr: str, name: str):
    """보관함이 없을 때 /api/city_photo/<arr>/<name> 의 그림 바이트와 종류. 폴더 밖 파일은 못 읽어요."""
    if arr not in cities():
        return None
    for p in local_files(arr):
        if p.name == name:
            return p.read_bytes(), EXTS[p.suffix.lower()]
    return None


def main() -> int:
    make_folders()
    for c in counts():
        print(f"{c['arr']} {c['city']}: {c['count']}장")
    print(f"\nPC 에서는 {FOLDER.name} 폴더의 도시 폴더에 그림을 넣으면 다음 영상부터 써요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
