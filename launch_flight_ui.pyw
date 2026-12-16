#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
검은 cmd 창 없이 항공권 검색 화면을 켜는 실행기.

start_flight_ui.vbs 가 pythonw(창 없는 파이썬)로 이 파일을 실행합니다.
start_flight_ui.bat 과 하는 일은 같습니다.

1. 이미 켜져 있는 화면(포트 8765)이 있으면 끕니다.
   단, 검색이 진행 중이면 먼저 물어보고, '아니요'를 누르면 아무것도 하지 않습니다.
2. GitHub 에서 최신 코드를 받습니다 (update_from_github.py).
3. edge-tts 가 없으면 설치합니다.
4. flight_ui.py 를 창 없이 켭니다. 브라우저는 자동으로 열립니다.
   출력은 data/flight_ui.log 에 남습니다.

끄는 방법: 화면 오른쪽 위 [프로그램 끄기] 버튼, 또는 stop_flight_ui.vbs 더블클릭.
"""

import ctypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("FLIGHT_UI_PORT", "8765"))
LOG = HERE / "data" / "flight_ui.log"
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: 콘솔 창 안 띄우기
TITLE = "일본 항공권 최저가"


def pythonw():
    """검색에 필요한 모듈(requests, pandas)이 깔린 창 없는 파이썬(pythonw.exe)을 고른다.

    PC 에 파이썬이 여러 개 깔려 있으면 더블클릭으로 켠 pythonw 가 start_flight_ui.bat 이
    쓰는 python 과 다를 수 있다. 그래서 bat 처럼 PATH 의 python 을 먼저 보고,
    모듈이 실제로 import 되는 파이썬을 쓴다.
    """
    cands = []
    out = run(["where", "python"], 10)
    cands += [l.strip() for l in out.splitlines() if l.strip().lower().endswith("python.exe")]
    # py 런처가 아는 파이썬(PATH 에 없는 3.11 등)도 후보에 넣는다
    out = run(["py", "-0p"], 10)
    cands += [m.group(0) for m in re.finditer(r"[A-Za-z]:\\.*?python\.exe", out, re.I)]
    cands.append(sys.executable)
    seen, usable = set(), []
    for exe in cands:
        exe = Path(exe)
        if "windowsapps" in str(exe).lower():  # 스토어 바로가기(설치 안내용)는 건너뜀
            continue
        w = exe.with_name("pythonw.exe")
        w = w if w.exists() else exe
        key = os.path.normcase(str(w))
        if key in seen or not w.exists():
            continue
        seen.add(key)
        if "ready" in run([str(w), "-c", "import requests, pandas; print('READY'.lower())"], 60):
            # 쇼츠 음성(edge-tts)까지 되는 파이썬을 먼저 쓴다.
            # 예: Python 3.9.0 은 edge-tts 를 불러오다 오류가 나서 윈도우 기계 음성으로 떨어진다.
            if "ready" in run([str(w), "-c", "import edge_tts; print('READY'.lower())"], 60):
                return str(w)
            usable.append(str(w))
    if usable:
        return usable[0]
    raise RuntimeError(
        "requests, pandas 가 설치된 파이썬을 찾지 못했어요.\n"
        "명령 프롬프트에서  python -m pip install -r requirements.txt  를 실행한 뒤 다시 켜 주세요."
    )


def ask(msg):
    MB_YESNO, MB_ICONQUESTION, IDYES = 0x04, 0x20, 6
    return ctypes.windll.user32.MessageBoxW(None, msg, TITLE, MB_YESNO | MB_ICONQUESTION) == IDYES


def warn(msg):
    ctypes.windll.user32.MessageBoxW(None, msg, TITLE, 0x30)


def run(args, timeout):
    try:
        r = subprocess.run(args, cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=NO_WINDOW,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:  # 준비 단계가 실패해도 화면은 켠다
        return f"{args[0]} 실행 실패: {e}\n"


def listening_pids():
    out = run(["netstat", "-ano", "-p", "TCP"], 15)
    pids = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{PORT}") and parts[3].upper() == "LISTENING":
            if parts[4].isdigit() and parts[4] != "0":
                pids.add(parts[4])
    return pids


def search_running():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/status?since=999999999", timeout=3) as r:
            return bool(json.load(r).get("running"))
    except Exception:
        return False


def stop_old():
    """이미 켜진 화면을 끈다. 검색 중이면 물어본다. 계속해도 되면 True."""
    pids = listening_pids()
    if not pids:
        return True
    if search_running() and not ask(
        "지금 검색이 진행 중이에요.\n\n"
        "다시 켜면 진행 중인 검색이 중단됩니다. 그래도 다시 켤까요?\n\n"
        "(아니요를 누르면 지금 켜진 화면을 그대로 둡니다.)"
    ):
        return False
    for pid in pids:
        run(["taskkill", "/PID", pid, "/F", "/T"], 15)
    for _ in range(20):  # 포트가 풀릴 때까지 잠깐 기다림
        if not listening_pids():
            break
        time.sleep(0.25)
    return True


def main():
    py = pythonw()  # 먼저 확인: 못 찾으면 켜져 있는 화면을 끄지 않고 멈춘다
    if not stop_old():
        return
    LOG.parent.mkdir(exist_ok=True)
    log = run([py, "update_from_github.py"], 90)
    log += run([py, "-m", "pip", "install", "-q", "-U", "edge-tts"], 180)
    with open(LOG, "w", encoding="utf-8") as f:
        f.write(log)
        f.flush()
        proc = subprocess.Popen(
            [py, "-u", "flight_ui.py"], cwd=HERE, stdout=f, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
            env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1"),
        )
    # 켜지자마자 꺼지면(오류) 알려 준다
    for _ in range(40):
        if proc.poll() is not None:
            try:
                tail = "\n".join(LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-12:])
            except OSError:
                tail = ""
            warn(f"검색 화면을 켜지 못했어요.\n\n{tail}\n\n전체 기록: {LOG}")
            return
        if listening_pids():
            return
        time.sleep(0.5)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        warn(f"실행 중 문제가 생겼어요: {e}")
