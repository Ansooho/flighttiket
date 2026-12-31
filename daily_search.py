#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
하루 한 번 자동 검색: 모든 노선(출발 공항 x 도착 공항)을 매일, 오늘부터 30일 뒤인 날짜 하루만 검색합니다.

예) 12월 17일에 돌면 1월 16일 출발, 다음 날은 1월 17일 출발.
    방향은 settings.json 의 daily_search.directions 로 정합니다. 기본은 한국 출발 -> 일본(kr)과
    일본 출발 -> 한국(jp) 둘 다입니다.
    직항이 없는 노선(DIRECT 표에 없고 최근 가격도 없는 것)은 일주일에 한 번만 확인합니다. 확인하다 가격이 나오면
    그 뒤로는 매일 봅니다. 그래서 출발 5곳, 도착 19곳, 두 방향 190개 가운데 하루에 110개쯤을 봅니다.
    30일 안쪽은 이미 검색해 둔 것으로 보고 다시 보지 않으므로, 매일 돌면 날짜가 하루씩 이어집니다.

- 공항 목록은 settings.json 의 domestic_airports / japan_airports 를 씁니다.
- 며칠 뒤를 볼지(horizon_days, 기본 30), 호출 한도(max_calls)는 settings.json 의 daily_search 에서 바꿉니다.
- 숙박일수는 settings.json 의 daily_search.nights(기본 2박·3박·4박)를 씁니다.
- 검색은 naver_flights_japan.py 를 --pairs 로 불러서 하므로, 결과는 평소처럼
  data/progress.json, 결과 CSV, Supabase(supabase_config.json 이 있으면), ntfy 알림으로 갑니다.
- 마지막 실행은 data/daily_search_state.json 에 남습니다.
- 같은 날 두 번 불려도 한 번만 검색합니다(--force 로 다시 돌릴 수 있음). 검색이 오류로 끝난 날은 다시 불리면 다시 합니다.
- 검색 화면에서 검색이 돌고 있으면 끝날 때까지 기다렸다가 시작합니다(같은 파일을 동시에 쓰지 않도록).
- 기록은 data/daily_search.log 에 남습니다.
- 매일 새벽 GitHub 서버도 같은 검색을 해서 DB 에 올립니다(.github/workflows/daily-search.yml, --search-only).
  PC 는 검색 전에 그 가격을 받아 와서 이미 찾은 것은 건너뛰고, 빠진 것과 싼 표만 네이버에서 확인합니다.
- 검색이 끝까지 돌면 auto_shorts.py 로 방향별 최저가 쇼츠를 만들어 유튜브에 올립니다
  (settings.json 의 auto_shorts.enabled, 처음 한 번 youtube_setup.bat 필요).
- 한 주(월~일)의 출발일이 다 모인 날에는 top_shorts.py 로 "TOP 5 영상 올릴 차례" 휴대폰 알림을 보냅니다.

사용법 (저장소 폴더에서):
    python daily_search.py               # 오늘 몫 검색 (작업 스케줄러가 매일 부르는 것)
    python daily_search.py --dry-run     # 오늘 검색할 날짜와 노선만 보여 주고 끝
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
UPDATE_FILE = HERE / "update_from_github.py"
DB_SYNC_FILE = HERE / "db_sync.py"
AUTO_SHORTS_FILE = HERE / "auto_shorts.py"
TOP_SHORTS_FILE = HERE / "top_shorts.py"
TASK_NAME = "flighttiket daily search"
UI_PORT = int(os.environ.get("FLIGHT_UI_PORT", "8765"))
# 쉬지 않고 보내면 50건쯤에서 네이버가 500 오류를 내고, 5분 쉬면 풀렸다 (2026-12-26 GitHub 시험, 세 번 모두).
REST_EVERY, REST_MINUTES = 40, 5
# 한국발 직항이 있는 노선: {일본 공항: 한국 공항들}. 2026-12-26 에 네이버에서 왕복 직항 가격이 나온 것.
# 여기 없는 노선은 일주일에 한 번만 확인한다. 이 표에 아예 없는 일본 공항(settings.json 에 직접 더한 것)은 매일 본다.
DIRECT = {
    "FUK": "ICN PUS TAE CJJ", "KIX": "ICN GMP PUS TAE CJJ", "NRT": "ICN PUS TAE CJJ", "CTS": "ICN PUS TAE CJJ",
    "OKA": "ICN PUS CJJ", "NGO": "ICN GMP PUS CJJ", "OIT": "ICN", "KMJ": "ICN PUS CJJ",
    "HND": "ICN GMP PUS", "UKB": "ICN CJJ", "HIJ": "ICN CJJ", "FSZ": "ICN PUS", "MYJ": "ICN PUS", "TAK": "ICN PUS",
    "KOJ": "ICN PUS", "KKJ": "ICN CJJ", "SDJ": "ICN", "HSG": "ICN", "YGJ": "ICN",
}
WAIT_FOR_UI_MIN = 90       # 검색 화면에서 검색이 돌고 있으면 최대 이만큼(분) 기다림
NO_WINDOW = 0x08000000     # CREATE_NO_WINDOW: 윈도우에서 검은 창 안 띄우기
IS_WINDOWS = os.name == "nt"
WEEKDAYS = "월화수목금토일"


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


def all_pairs(origins: list, dests: list) -> list:
    """모든 출발 공항 x 도착 공항 노선 (출발 공항 순서, 그 안에서 도착 공항 순서)."""
    return [(dep, arr) for dep in origins for arr in dests]


def pairs_for(domestic: list, japan: list, directions: list) -> list:
    """방향별 노선을 이어 붙인다. kr = 한국 공항 -> 일본 공항, jp = 일본 공항 -> 한국 공항(출발·도착을 맞바꿈)."""
    pairs = []
    if "kr" in directions:
        pairs += all_pairs(domestic, japan)
    if "jp" in directions:
        pairs += all_pairs(japan, domestic)
    return pairs


def flies(dep: str, arr: str, japan: list, priced: set) -> bool:
    """매일 볼 노선인지: DIRECT 표에 있거나, 최근 가격이 나왔거나(priced), 표에 없는 일본 공항."""
    kr, jp = (arr, dep) if dep in japan else (dep, arr)
    return jp not in DIRECT or kr in DIRECT[jp].split() or (kr, jp) in priced


def pairs_today(pairs: list, japan: list, today: date, priced: set) -> list:
    """오늘 볼 노선. 직항이 있는 노선(DIRECT 이거나 priced 에 든 것)은 매일, 나머지는 일주일(월~일)에 하루만.

    priced: 최근 가격이 나온 (한국 공항, 일본 공항). 새로 생긴 직항을 한 번 찾으면 그 뒤로 매일 보게 한다.
    확인하는 요일은 노선마다 다르고 매주 하루씩 밀린다(일주일에 며칠만 뜨는 노선도 찾을 수 있게).
    """
    week, weekday = divmod(today.toordinal() - 1, 7)  # 월요일 = 0
    rare, out = {}, []
    for dep, arr in pairs:
        route = (arr, dep) if dep in japan else (dep, arr)  # 두 방향을 같은 노선으로 봄
        if flies(dep, arr, japan, priced):
            out.append((dep, arr))
        elif (rare.setdefault(route, len(rare)) + week) % 7 == weekday:
            out.append((dep, arr))
    return out


def priced_routes(japan: list, from_db: bool = False) -> set:
    """최근 가격이 나온 (한국 공항, 일본 공항). from_db 면 DB 에서 직접 본다(GitHub 서버에는 저장된 결과가 없음)."""
    try:
        if from_db:
            import db_sync
            found = [(r["dep"], r["arr"]) for r in db_sync.fetch_recent() if r.get("price")]
        else:
            progress = json.loads((DATA_DIR / "progress.json").read_text(encoding="utf-8"))
            found = [tuple(k.split("|")[:2]) for k, e in progress.items() if e.get("price")]
    except FileNotFoundError:
        return set()
    except Exception as e:  # 못 봐도 DIRECT 표의 노선은 그대로 검색한다
        say(f"최근 가격이 나온 노선을 확인하지 못해서 기본 직항 표만 씁니다: {e}")
        return set()
    return {(arr, dep) if dep in japan else (dep, arr) for dep, arr in found}


def call_limit(cfg: dict) -> int:
    """하루 실행의 호출 한도. daily_search.max_calls 는 방향 하나당 한도라서 방향 수만큼 곱한다."""
    return cfg["max_calls"] * max(1, len(cfg.get("directions") or ["kr"]))


def target_date(today: date, cfg: dict) -> date:
    """오늘 검색할 출발일: 오늘부터 horizon_days(기본 30)일 뒤 하루."""
    return today + timedelta(days=cfg["horizon_days"])


def record(state: dict, pairs: list, day: date, today: date, result: str) -> dict:
    """검색을 마친 뒤 상태를 남긴다. 끝까지 돈 날만 last_run 을 오늘로 바꾼다."""
    state = {k: v for k, v in state.items() if k in ("last_run", "last_date")}  # 예전 순서 기록은 버림
    state["last_attempt"] = today.isoformat()
    state["last_result"] = result
    state["last_attempt_date"] = day.isoformat()
    state["routes"] = len(pairs)
    if result == "ok":
        state["last_run"] = today.isoformat()
        state["last_date"] = day.isoformat()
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


def build_search_command(pairs: list, day: date, today: date, cfg: dict, nights: list,
                         notify: bool = True, python: str = None, all_nights: list = None) -> list:
    cmd = [
        python or sys.executable, "-u", str(SEARCH_FILE),
        "--pairs", ",".join(f"{d}:{a}" for d, a in pairs),
        "--nights", ",".join(str(n) for n in nights),
        "--days-ahead", str((day - today).days),
        "--days", "1",
        "--full-scan",
        "--max-calls", str(call_limit(cfg)),
        "--rest-every", str(REST_EVERY), "--rest-minutes", str(REST_MINUTES),
    ]
    if all_nights:  # 매일 뜨지 않는 직항은 2박 표가 없는 날에도 3·4박 표가 있을 수 있음
        cmd += ["--all-nights-pairs", ",".join(f"{d}:{a}" for d, a in all_nights)]
    if not notify:
        cmd.append("--no-notify")
    return cmd


# ------------------------------------------------------------------------------
# 실행
# ------------------------------------------------------------------------------

def ui_search_running(port: int = UI_PORT) -> bool:
    """검색 화면(flight_ui.py)이 켜져 있고 검색 중이면 True (일본·라오스 어느 쪽이든). 화면이 꺼져 있으면 False."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status?since=999999999", timeout=5) as r:
            st = json.loads(r.read().decode("utf-8"))
        return bool(st.get("running") or st.get("laos_running"))  # 라오스 화면 검색도 네이버에 보내니 기다려요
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


def pull_db():
    """GitHub 의 매일 검색이 DB 에 올린 가격을 받아 둔다. 실패해도 검색은 그대로 한다(그만큼 더 검색할 뿐)."""
    try:
        if run_logged([sys.executable, "-u", str(DB_SYNC_FILE), "--pull"]) != 0:
            say("DB 가격을 받지 못해서 전부 직접 검색합니다.")
    except Exception as e:
        say(f"DB 가격 받기를 시작하지 못했습니다: {e!r}")


def run_today(force=False, dry_run=False, update=True, today: date = None, search_only=False) -> int:
    today = today or date.today()
    settings = flight_settings.load_settings()
    cfg = settings["daily_search"]
    origins = list(settings["domestic_airports"])
    dests = list(settings["japan_airports"])
    directions = cfg.get("directions") or ["kr"]
    state = load_state()

    if already_ran(state, today) and not force and not dry_run:
        say(f"오늘({today}) 자동 검색은 이미 했습니다. 다시 하려면 --force 를 붙이세요.")
        return 0

    pairs = pairs_for(origins, dests, directions)
    day = target_date(today, cfg)
    nights = cfg["nights"]
    names = {"kr": "한국 출발→일본", "jp": "일본 출발→한국"}
    say(f"{'오늘 검색할 것' if not dry_run else '자동 검색이 돌면 볼 것'}: {day:%Y-%m-%d}({WEEKDAYS[day.weekday()]}) 출발, "
        f"한국 {len(origins)}곳 x 일본 {len(dests)}곳 x {len(directions)}방향({', '.join(names[d] for d in directions)}) "
        f"= {len(pairs)}개 노선, 숙박 {'·'.join(str(n) for n in nights)}박")
    say(f"오늘부터 {cfg['horizon_days']}일 안쪽은 이미 검색한 것으로 보고 건너뜁니다. 호출 한도 {call_limit(cfg)}회")
    if dry_run:
        say(f"이 가운데 오늘은 {len(pairs_today(pairs, dests, today, priced_routes(dests)))}개 노선을 봅니다 (직항이 없는 노선은 일주일에 한 번만 확인).")
        return 0
    if not pairs:
        say("출발 또는 도착 공항이 비어 있어서 검색할 노선이 없습니다.")
        return 1

    if not wait_for_ui():
        say("검색 화면의 검색이 끝나지 않아 오늘 자동 검색은 건너뜁니다. 다음 실행 때 다시 합니다.")
        save_state(record(state, pairs, day, today, "skipped_ui_busy"))
        return 3

    if update and UPDATE_FILE.exists():
        run_logged([sys.executable, "-u", str(UPDATE_FILE)])
        # 업데이트로 설정 코드가 바뀌었을 수 있지만 오늘 날짜와 노선은 위에서 정한 그대로 씁니다.

    say("검색을 시작합니다.")
    DATA_DIR.mkdir(exist_ok=True)
    RUNNING_FILE.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    try:
        if not search_only:
            pull_db()
        priced = priced_routes(dests, from_db=search_only)
        pairs = pairs_today(pairs, dests, today, priced)
        direct = [p for p in pairs if flies(*p, dests, priced)]
        say(f"이 가운데 오늘은 {len(pairs)}개 노선을 봅니다 (직항이 없는 노선은 일주일에 한 번만 확인).")
        code = run_logged(build_search_command(pairs, day, today, cfg, nights, notify=not search_only, all_nights=direct))
    finally:
        try:
            RUNNING_FILE.unlink()
        except OSError:
            pass
    save_state(record(load_state(), pairs, day, today, "ok" if code == 0 else f"error_{code}"))
    if code == 0:
        say(f"끝났습니다. 내일은 {day + timedelta(days=1):%Y-%m-%d} 출발을 검색합니다.")
        if not search_only:
            run_auto_shorts(settings, day)
            run_top_reminder(day)
    else:
        say(f"검색이 오류로 끝났습니다(코드 {code}). 오늘 다시 불리면 다시 합니다(해 둔 건 캐시로 건너뜀).")
    return code


def auto_shorts_command(day: date, python: str = None) -> list:
    return [python or sys.executable, "-u", str(AUTO_SHORTS_FILE), "--day", day.isoformat(), "--if-enabled"]


def run_auto_shorts(settings: dict, day: date, run=None) -> int:
    """검색이 끝난 뒤 쇼츠 자동 만들기·업로드. 따로 된 프로세스로 돌려서, 실패해도 검색 결과에는 영향이 없어요."""
    if not settings.get("auto_shorts", {}).get("enabled", True) or not AUTO_SHORTS_FILE.exists():
        return 0
    say("방향별 최저가로 쇼츠를 만들어 유튜브에 올립니다 (기록: data/auto_shorts.log).")
    try:
        return (run or run_logged)(auto_shorts_command(day))
    except Exception as e:
        say(f"쇼츠 자동 만들기를 시작하지 못했습니다: {e!r}")
        return 1


def run_top_reminder(day: date, run=None) -> int:
    """한 주가 다 모였으면 TOP 5 영상을 올리라는 휴대폰 알림. 모였는지, 이미 알렸는지는 top_shorts.py 가 봐요."""
    if not TOP_SHORTS_FILE.exists():
        return 0
    try:
        return (run or run_logged)([sys.executable, "-u", str(TOP_SHORTS_FILE), "--remind", day.isoformat()])
    except Exception as e:
        say(f"TOP 5 알림을 확인하지 못했습니다: {e!r}")
        return 1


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
    print(f"등록했습니다. 매일 {at}에 모든 노선의 30일 뒤 날짜를 자동으로 검색합니다.")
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
    print("하루 한 번 자동 검색 등록을 지웠습니다. 지금까지 결과와 기록(data/)은 그대로 둡니다.")
    return 0


def show_status() -> int:
    state = load_state()
    if IS_WINDOWS:
        r = powershell(status_script())
        print("작업 스케줄러: " + ("등록 안 됨" if r.returncode else r.stdout.strip().replace("\n", ", ")))
    print(f"마지막으로 끝까지 돈 날: {state.get('last_run', '없음')} (출발일 {state.get('last_date', '-')})")
    print(f"마지막 시도: {state.get('last_attempt', '없음')} ({state.get('last_result', '-')})")
    settings = flight_settings.load_settings()
    cfg = settings["daily_search"]
    dests = list(settings["japan_airports"])
    pairs = pairs_for(list(settings["domestic_airports"]), dests, cfg.get("directions") or ["kr"])
    n = len(pairs_today(pairs, dests, date.today(), priced_routes(dests)))
    print(f"오늘 돌면: {target_date(date.today(), cfg)} 출발, {n}개 노선")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="하루 한 번, 모든 노선의 30일 뒤 날짜를 자동 검색")
    p.add_argument("--dry-run", action="store_true", help="오늘 검색할 날짜와 노선만 보여 주고 끝")
    p.add_argument("--force", action="store_true", help="오늘 이미 돌았어도 다시 검색")
    p.add_argument("--no-update", action="store_true", help="검색 전에 GitHub 최신 코드를 받지 않음")
    p.add_argument("--search-only", action="store_true",
                   help="검색과 DB 업로드만 (쇼츠, 휴대폰 알림, 코드 업데이트 없음). GitHub 서버에서 돌릴 때 씀")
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
        return run_today(force=args.force, dry_run=args.dry_run, update=not (args.no_update or args.search_only),
                         search_only=args.search_only)
    except Exception as e:  # 창 없이 돌 때도 이유가 기록에 남게
        say(f"자동 검색 실패: {e!r}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
