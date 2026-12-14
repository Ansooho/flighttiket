#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
다운로드 폴더에서 최신 소스를 찾아 이 폴더에 자동으로 덮어써 주는 도우미.

- 대상 파일: flight_ui.py, naver_flights_japan.py
- 브라우저가 붙인 이름("naver_flights_japan (1).py" 등)도 찾습니다.
- 다운로드 파일이 현재 파일보다 '더 새로운' 경우에만 교체합니다 (직접 고친 파일을 실수로 덮지 않음).
- 파이썬 문법 검사를 통과한 파일만 반영합니다 (다운로드가 중간에 잘린 경우 방지).
- 교체 전 기존 파일은 backup 폴더에 날짜를 붙여 보관합니다.
- 다운로드 폴더가 기본(내 문서의 Downloads)과 다르면 환경변수 FLIGHT_DOWNLOAD_DIR 로 지정하세요.
"""

import ast
import os
import re
import shutil
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKUP_DIR = HERE / "backup"
TARGETS = ["flight_ui.py", "naver_flights_japan.py"]


def candidate_dirs():
    dirs = []
    env = os.environ.get("FLIGHT_DOWNLOAD_DIR")
    if env:
        dirs.append(Path(env))
    dirs.append(Path.home() / "Downloads")
    dirs.append(HERE.parent)
    seen, out = set(), []
    for d in dirs:
        try:
            r = d.resolve()
        except OSError:
            continue
        if r != HERE and r not in seen and r.is_dir():
            seen.add(r)
            out.append(r)
    return out


def newest_download(name, dirs):
    stem = Path(name).stem
    pat = re.compile(rf"^{re.escape(stem)}(?: \(\d+\))?\.py$", re.IGNORECASE)
    best = None
    for d in dirs:
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for p in entries:
            if p.is_file() and pat.match(p.name):
                if best is None or p.stat().st_mtime > best.stat().st_mtime:
                    best = p
    return best


def is_valid_python(path):
    try:
        ast.parse(path.read_text(encoding="utf-8"))
        return True
    except (SyntaxError, UnicodeDecodeError, ValueError, OSError):
        return False


def main():
    dirs = candidate_dirs()
    updated = []
    for name in TARGETS:
        src = newest_download(name, dirs)
        dst = HERE / name
        if src is None:
            continue
        if dst.exists():
            if src.stat().st_mtime <= dst.stat().st_mtime:
                continue
            if src.read_bytes() == dst.read_bytes():
                continue
        if not is_valid_python(src):
            print(f"[업데이트] 건너뜀: {src.name} (파이썬 문법 오류 - 다운로드가 잘렸을 수 있어요)")
            continue
        if dst.exists():
            BACKUP_DIR.mkdir(exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            shutil.copyfile(dst, BACKUP_DIR / f"{dst.stem}_{stamp}{dst.suffix}")
        shutil.copyfile(src, dst)
        updated.append(name)
        print(f"[업데이트] {src}  ->  {dst.name}")
    if not updated:
        print("[업데이트] 새로 받은 파일이 없어서 그대로 실행합니다.")


if __name__ == "__main__":
    main()
