#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
하루 한 번 자동 검색: 출발 공항마다 도착 공항을 하나씩 돌아가며 검색합니다.

예) 출발 5곳, 도착 8곳이면 매일 5번(인천→후쿠오카, 김포→오사카, ...)만 검색하고,
    다음 날은 각 출발 공항이 다음 도착 공항으로 넘어갑니다. 8일이면 모든 조합을 한 바퀴 돕니다.

- 공항 목록은 settings.json 의 domestic_airports / japan_airports 를 씁니다.
- 날짜: 오늘부터 30일 안쪽은 이미 검색해 둔 것으로 보고, 30일째 되는 날부터 도착 공항 수만큼의 날짜
  (도착 8곳이면 8일치)만 봅니다. 노선 차례가 8일마다 오므로 다음 차례와 날짜가 이어집니다.
  그 노선이 그보다 앞에서 끊겨 있으면(첫 바퀴) 빈 날짜부터 채웁니다. settings.json 의 daily_search 에서 바꿉니다.
- 검색은 naver_flights_japan.py 를 --pairs 로 불러서 하므로, 결과는 평소처럼
  data/progress.json, 결과 CSV, Supabase(supabase_config.json 이 있으면), ntfy 알림으로 갑니다.
- 어느 공항이 어디까지 했는지는 data/daily_search_state.json 에 남습니다. 검색이 끝까지 돌았을 때만
  다음 도착 공항으로 넘어가므로, PC가 꺼져 있던 날은 건너뛰지 않고 다음에 이어서 합니다.
- 같은 날 두 번 불려도 한 번만 검색합니다(--force 로 다시 돌릴 수 있음).
- 검색 화면에서 검색이 돌고 있으면 끝날 때까지 기다렸다가 시작합니다(같은 파일을 동시에 쓰지 않도록).
- 기록은 data/daily_search.log 에 남습니다.

사용법 (저장소 폴더에서):
    python daily_search.py               # 오늘 몫 검색 (작업 스케줄러가 매일 부르는 것)
    python daily_search.py --dry-run     # 오늘 검색할 짝만 보여 주고 끝
    python daily_search.py --force       # 오늘 이미 돌았어도 한 번 더
    python daily_search.py --install     # 윈도우 작업 스케줄러에 매일 실행 등록 (daily_search_setup.bat)
    python daily_search.py --uninstall   # 등록 지우기 (daily_search_off.bat)
    python daily_search.py --status      # 등록 상태와 마지막 실행 보기

표준 라이브러리만 씁니다(검색 스크립트에는 requests, pandas 필요).
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import flight_settings  # noqa: E402

DATA_DIR = HERE / "data"
STATE_FILE = DATA_DIR / "daily_search_state.json"
LOG_FILE = DATA_DIR / "daily_search.log"
# 자동 검색이 도는 동안만 있는 파일. 검색 화면(flight_ui.py)이 이걸 보고 그동안 새 검색을 막는다.
RUNNING_FILE = DATA_DIR / "daily_search.running"
RUNNING_STALE_SEC = 3 * 3600  # 이보다 오래된 표시는 꺼진 것으로 본다(작업 스케줄러 제한 3시간)
SEARCH_FILE = HERE / "naver_flights_japan.py"
PROGRESS_FILE = DATA_DIR / "progress.json"
UPDATE_FILE = HERE / "update_from_github.py"
TASK_NAME = "flighttiket daily search"
UI_PORT = int(os.environ.get("FLIGHT_UI_PORT", "8765"))
WAIT_FOR_UI_MIN = 90       # 검색 화면에서 검색이 돌고 있으면 최대 이만큼(분) 기다림
NO_WINDOW = 0x08000000     # CREATE_NO_WINDOW: 윈도우에서 검은 창 안 띄우기
IS_WINDOWS = os.name == "nt"


# ------------------------------------------------------------------------------
# 기록
# ------------------------------------------------------------------------------

def say(msg: str):
    """화면(있으면)과 data/daily_search.log 에 한 줄 남긴다. pythonw 로 돌면 화면은 없다."""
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


# ------------------------------------------------------------------------------
# 오늘 검색할 짝 고르기
# ------------------------------------------------------------------------------

def load_state(path: Path = None) -> dict:
    path = path or STATE_FILE
    try:
        s = json.loads(path.read_text(encoding="utf-8"))
        return s if isinstance(s, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state: dict, path: Path = None):
    path = path or STATE_FILE
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def pick_pairs(origins: list, dests: list, state: dict) -> list:
    """출발 공항마다 다음 차례 도착 공항 하나를 고른다.

    state["last"] 에 출발 공항별로 마지막에 검색한 도착 공항이 있으면 목록에서 그다음 공항,
    처음이거나 그 공항이 목록에서 빠졌으면 출발 공항 순서만큼 밀어서 시작한다
    (첫날 인천→후쿠오카, 김포→오사카, 부산→도쿄 ... 처럼 겹치지 않게).
    """
    if not origins or not dests:
        return []
    last = state.get("last") or {}
    pairs = []
    for i, dep in enumerate(origins):
        prev = last.get(dep)
        if prev in dests:
            arr = dests[(dests.index(prev) + 1) % len(dests)]
        else:
            arr = dests[i % len(dests)]
        pairs.append((dep, arr))
    return pairs


def advance(state: dict, pairs: list, today: date, result: str) -> dict:
    """검색을 마친 뒤 상태를 남긴다. 다 돈 날만 다음 공항으로 넘긴다."""
    state = dict(state)
    state["last_attempt"] = today.isoformat()
    state["last_result"] = result
    state["last_pairs"] = [f"{d}:{a}" for d, a in pairs]
    if result == "ok":
        last = dict(state.get("last") or {})
        last.update({d: a for d, a in pairs})
        state["last"] = last
        state["last_run"] = today.isoformat()
    return state


def already_ran(state: dict, today: date) -> bool:
    return state.get("last_run") == today.isoformat()


def is_running(path: Path = None, now: float = None) -> bool:
    """자동 검색이 지금 돌고 있는지(표시 파일이 있고 3시간이 안 지났는지)."""
    path = path or RUNNING_FILE
    try:
        age = (now or time.time()) - path.stat().st_mtime
    except OSError:
        return False
    return age < RUNNING_STALE_SEC


def furthest_scanned(progress_file: Path = None) -> dict:
    """data/progress.json 에서 노선(출발, 도착)마다 검색해 둔 가장 늦은 출발일."""
    progress_file = progress_file or PROGRESS_FILE
    try:
        progress = json.loads(progress_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    out = {}
    for key in progress if isinstance(progress, dict) else ():
        parts = str(key).split("|")
        if len(parts) != 4:
            continue
        try:
            d = date.fromisoformat(parts[3])
        except ValueError:
            continue
        route = (parts[0], parts[1])
        if route not in out or d > out[route]:
            out[route] = d
    return out


def search_window(route, today: date, cfg: dict, n_dests: int, furthest: dict) -> tuple:
    """한 노선의 오늘 검색 날짜 (시작일, 끝일).

    오늘부터 horizon_days(기본 30)일 안쪽은 이미 검색해 둔 것으로 보고, 그 뒤의 새 날짜만 본다.
    노선 차례는 도착 공항 수만큼의 날마다 한 번 오므로, 기본으로 그만큼의 날짜(도착 8곳이면 8일치)를 봐서
    다음 차례와 날짜가 이어지게 한다. 이 노선을 마지막으로 검색한 날짜가 그보다 앞에서 끊겨 있으면
    (첫 바퀴에서 차례가 늦게 온 노선) 빈 날짜부터 채운다.
    """
    horizon = today + timedelta(days=cfg["horizon_days"])
    days = cfg["days"] or max(1, n_dests)
    end = horizon + timedelta(days=days - 1)
    start = horizon
    last = furthest.get(tuple(route))
    if last is not None and today < last + timedelta(days=1) < horizon:
        start = last + timedelta(days=1)
    return start, end


def plan_runs(pairs: list, today: date, cfg: dict, n_dests: int, furthest: dict) -> list:
    """날짜 범위가 같은 노선끼리 묶어 [(시작일, 끝일, [노선...]), ...] 로 돌려준다(보통 한 묶음)."""
    groups = {}
    for route in pairs:
        groups.setdefault(search_window(route, today, cfg, n_dests, furthest), []).append(route)
    return [(s, e, routes) for (s, e), routes in sorted(groups.items())]


def build_search_command(pairs: list, start: date, end: date, today: date, cfg: dict, nights: list,
                         notify: bool = True, python: str = None) -> list:
    cmd = [
        python or sys.executable, "-u", str(SEARCH_FILE),
        "--pairs", ",".join(f"{d}:{a}" for d, a in pairs),
        "--nights", ",".join(str(n) for n in nights),
        "--days-ahead", str((start - today).days),
        "--days", str((end - start).days + 1),
        "--full-scan",
        "--max-calls", str(cfg["max_calls"]),
    ]
    if not notify:
        cmd.append("--no-notify")
    return cmd


# ------------------------------------------------------------------------------
# 실행
# ------------------------------------------------------------------------------

def ui_search_running(port: int = UI_PORT) -> bool:
    """검색 화면(flight_ui.py)이 켜져 있고 검색 중이면 True. 화면이 꺼져 있으면 False."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status?since=999999999", timeout=5) as r:
            return bool(json.loads(r.read().decode("utf-8")).get("running"))
    except Exception:
        return False


def wait_for_ui(max_minutes: int = WAIT_FOR_UI_MIN, check=ui_search_running, sleep=time.sleep) -> bool:
    """검색 화면의 검색이 끝날 때까지 기다린다. 시간 안에 끝나면 True."""
    waited = 0
    while check():
        if waited == 0:
            say(f"검색 화면에서 검색이 돌고 있어서 끝날 때까지 기다립니다 (최대 {max_minutes}분).")
        if waited >= max_minutes:
            return False
        sleep(60)
        waited += 1
    return True


def _popen_kwargs():
    kw = dict(cwd=str(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
              text=True, encoding="utf-8", errors="replace",
              env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1"))
    if IS_WINDOWS:
        kw["creationflags"] = NO_WINDOW
    return kw


def run_logged(cmd: list) -> int:
    """명령을 실행하고 출력을 한 줄씩 기록한다. 종료 코드를 돌려준다."""
    with subprocess.Popen(cmd, **_popen_kwargs()) as proc:
        for raw in proc.stdout:
            line = raw.rstrip("\n")
            if "[PROGRESS]" in line:
                continue
            say("  " + line)
        return proc.wait()


def run_today(force=False, dry_run=False, update=True, today: date = None) -> int:
    today = today or date.today()
    settings = flight_settings.load_settings()
    cfg = settings["daily_search"]
    origins = list(settings["domestic_airports"])
    dests = list(settings["japan_airports"])
    state = load_state()

    if already_ran(state, today) and not force and not dry_run:
        say(f"오늘({today}) 자동 검색은 이미 했습니다. 다시 하려면 --force 를 붙이세요.")
        return 0

    pairs = pick_pairs(origins, dests, state)
    names = {**settings["domestic_airports"], **settings["japan_airports"]}
    say(("다음 자동 검색 짝: " if dry_run else "오늘 검색할 짝: ") + ", ".join(f"{names.get(d, d)}→{names.get(a, a)}" for d, a in pairs))
    runs = plan_runs(pairs, today, cfg, len(dests), furthest_scanned())
    for start, end, routes in runs:
        who = "" if len(runs) == 1 else " (" + ", ".join(f"{names.get(d, d)}→{names.get(a, a)}" for d, a in routes) + ")"
        say(f"출발일: {start:%m/%d}~{end:%m/%d} ({(end - start).days + 1}일치){who}")
    say(f"오늘부터 {cfg['horizon_days']}일 안쪽은 이미 검색한 것으로 보고 건너뜁니다. "
        f"숙박 {'·'.join(str(n) for n in settings['trip_nights'])}박, 호출 한도 {cfg['max_calls']}회")
    if dry_run:
        return 0

    if not wait_for_ui():
        say("검색 화면의 검색이 끝나지 않아 오늘 자동 검색은 건너뜁니다. 다음 실행 때 같은 짝으로 다시 합니다.")
        save_state(advance(state, pairs, today, "skipped_ui_busy"))
        return 3

    if update and UPDATE_FILE.exists():
        run_logged([sys.executable, "-u", str(UPDATE_FILE)])
        # 업데이트로 설정 코드가 바뀌었을 수 있지만 오늘 짝은 위에서 고른 그대로 씁니다.

    say("검색을 시작합니다.")
    DATA_DIR.mkdir(exist_ok=True)
    RUNNING_FILE.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    code = 0
    try:
        for i, (start, end, routes) in enumerate(runs):
            last = i == len(runs) - 1
            rc = run_logged(build_search_command(routes, start, end, today, cfg, settings["trip_nights"],
                                                 notify=last))
            code = code or rc  # 하나라도 실패하면 오늘은 다 못 돈 것으로 (다음에 같은 짝으로 다시, 해 둔 건 캐시로 건너뜀)
    finally:
        try:
            RUNNING_FILE.unlink()
        except OSError:
            pass
    result = "ok" if code == 0 else f"error_{code}"
    save_state(advance(load_state(), pairs, today, result))
    if code == 0:
        nxt = pick_pairs(origins, dests, load_state())
        say("끝났습니다. 다음 실행 짝: " + ", ".join(f"{names.get(d, d)}→{names.get(a, a)}" for d, a in nxt))
    else:
        say(f"검색이 오류로 끝났습니다(코드 {code}). 다음 실행 때 같은 짝으로 다시 합니다.")
    return code


# ------------------------------------------------------------------------------
# 윈도우 작업 스케줄러 등록
# ------------------------------------------------------------------------------

def windowless_python(exe: str = None) -> str:
    """창 없이 도는 pythonw.exe 경로. 없으면 지금 파이썬 그대로."""
    exe = Path(exe or sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w) if w.exists() else str(exe)


def _ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def install_script(at: str, python: str, script: Path = None, workdir: Path = None, task: str = TASK_NAME) -> str:
    """작업 스케줄러에 매일 at 시각 실행을 등록하는 PowerShell 명령.

    - 로그인한 사용자로만 돕니다(비밀번호 저장 없음). PC가 켜져 있고 로그인돼 있어야 합니다.
    - 그 시각에 PC가 꺼져 있었으면 다음에 켜졌을 때 바로 돕니다(StartWhenAvailable).
    - 노트북 배터리로도 돌고, 3시간이 넘으면 멈춥니다.
    """
    script = script or (HERE / "daily_search.py")
    workdir = workdir or HERE
    return "; ".join([
        "$ErrorActionPreference = 'Stop'",
        f"$a = New-ScheduledTaskAction -Execute {_ps_quote(python)} "
        f"-Argument {_ps_quote(chr(34) + str(script) + chr(34))} -WorkingDirectory {_ps_quote(workdir)}",
        f"$t = New-ScheduledTaskTrigger -Daily -At {_ps_quote(at)}",
        "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries "
        "-DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew",
        f"Register-ScheduledTask -TaskName {_ps_quote(task)} -Action $a -Trigger $t -Settings $s "
        "-Description 'flighttiket: one destination per departure airport, once a day' -Force | Out-Null",
    ])


def uninstall_script(task: str = TASK_NAME) -> str:
    return f"Unregister-ScheduledTask -TaskName {_ps_quote(task)} -Confirm:$false"


def status_script(task: str = TASK_NAME) -> str:
    return (f"$t = Get-ScheduledTask -TaskName {_ps_quote(task)} -ErrorAction Stop; "
            f"$i = $t | Get-ScheduledTaskInfo; "
            f"'state=' + $t.State; 'next=' + $i.NextRunTime; 'last=' + $i.LastRunTime; 'result=' + $i.LastTaskResult")


def powershell(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def ask_time(default: str) -> str:
    """등록할 시각을 물어본다. 그냥 Enter 면 기본값."""
    if sys.stdin is None or not sys.stdin.isatty():
        return default
    while True:
        ans = input(f"매일 몇 시에 검색할까요? 24시간 형식, 예 09:00 (그냥 Enter 면 {default}): ").strip()
        if not ans:
            return default
        m = flight_settings._TIME_RE.fullmatch(ans)
        if m:
            return f"{int(m.group(1)):02d}:{m.group(2)}"
        print("  시각은 07:30 처럼 적어 주세요.")


def install(at: str = None) -> int:
    if not IS_WINDOWS:
        print("작업 스케줄러 등록은 윈도우에서만 됩니다.")
        return 1
    at = at or ask_time(flight_settings.load_settings()["daily_search"]["time"])
    r = powershell(install_script(at, windowless_python()))
    if r.returncode != 0:
        print("등록하지 못했습니다:\n" + (r.stderr or r.stdout).strip())
        return 1
    print(f"등록했습니다. 매일 {at}에 출발 공항마다 도착 공항 하나씩 자동으로 검색합니다.")
    print("그 시각에 PC가 꺼져 있었으면 다음에 켜고 로그인했을 때 검색합니다.")
    print(f"기록: {LOG_FILE}")
    print("끄려면 daily_search_off.bat 을 실행하세요.")
    return 0


def uninstall() -> int:
    if not IS_WINDOWS:
        print("작업 스케줄러 등록은 윈도우에서만 됩니다.")
        return 1
    r = powershell(uninstall_script())
    if r.returncode != 0:
        print("지울 등록이 없거나 지우지 못했습니다:\n" + (r.stderr or r.stdout).strip())
        return 1
    print("하루 한 번 자동 검색 등록을 지웠습니다. 지금까지 결과와 순서 기록(data/)은 그대로 둡니다.")
    return 0


def show_status() -> int:
    state = load_state()
    if IS_WINDOWS:
        r = powershell(status_script())
        print("작업 스케줄러: " + ("등록 안 됨" if r.returncode else r.stdout.strip().replace("\n", ", ")))
    print(f"마지막으로 다 돈 날: {state.get('last_run', '없음')}")
    print(f"마지막 시도: {state.get('last_attempt', '없음')} ({state.get('last_result', '-')}) "
          f"{', '.join(state.get('last_pairs', []))}")
    settings = flight_settings.load_settings()
    nxt = pick_pairs(list(settings["domestic_airports"]), list(settings["japan_airports"]), state)
    print("다음 검색 짝: " + ", ".join(f"{d}→{a}" for d, a in nxt))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="출발 공항마다 도착 공항 하나씩, 하루 한 번 자동 검색")
    p.add_argument("--dry-run", action="store_true", help="오늘 검색할 짝만 보여 주고 끝")
    p.add_argument("--force", action="store_true", help="오늘 이미 돌았어도 다시 검색")
    p.add_argument("--no-update", action="store_true", help="검색 전에 GitHub 최신 코드를 받지 않음")
    p.add_argument("--install", action="store_true", help="윈도우 작업 스케줄러에 매일 실행 등록")
    p.add_argument("--time", help="--install 과 함께: 매일 실행 시각 (예 09:00)")
    p.add_argument("--uninstall", action="store_true", help="작업 스케줄러 등록 지우기")
    p.add_argument("--status", action="store_true", help="등록 상태와 마지막 실행 보기")
    args = p.parse_args(argv)

    if args.install:
        at = None
        if args.time:
            m = flight_settings._TIME_RE.fullmatch(args.time.strip())
            if not m:
                p.error("--time 은 09:00 처럼 적어 주세요.")
            at = f"{int(m.group(1)):02d}:{m.group(2)}"
        return install(at)
    if args.uninstall:
        return uninstall()
    if args.status:
        return show_status()
    try:
        return run_today(force=args.force, dry_run=args.dry_run, update=not args.no_update)
    except Exception as e:  # 창 없이 돌 때도 이유가 기록에 남게
        say(f"자동 검색 실패: {e!r}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
