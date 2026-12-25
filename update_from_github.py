#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub 저장소에서 최신 코드를 받아 오는 도우미 (start_flight_ui.bat 이 실행 전에 부릅니다).

예전에는 다운로드 폴더에서 이름만 같은 파일을 찾아 덮어썼는데, 엉뚱한 파일이
그 이름으로 들어오면 그대로 실행되는 위험이 있어서 GitHub 에서만 받도록 바꿨습니다.

- 이 폴더가 git clone 으로 받은 폴더일 때만 업데이트합니다.
- 직접 고친 파일이 있으면 덮어쓰지 않고 건너뜁니다.
  단, 설정 예시 파일(*.example.json)은 이름을 바꾸거나 고치기 쉬워서, 고친 내용을 backup/ 에 남기고 원본을 되살립니다.
- 업데이트를 못 하면 이유를 data/update_note.txt 에 적습니다 (검색 화면 맨 위에 보여 줍니다).
- 앞으로 감기(fast-forward)만 합니다. 기록이 갈라졌으면 손대지 않습니다.
- 인터넷이 안 되거나 git 이 없으면 업데이트 없이 지금 코드로 실행합니다.
- data/, backup/, supabase_config.json 처럼 git 이 관리하지 않는 파일은 건드리지 않습니다.

처음 한 번 준비하는 방법 (Git for Windows 설치 후, 명령 프롬프트에서):
    git clone https://github.com/Ansooho/flighttiket.git
그다음 예전 폴더의 supabase_config.json 과 data 폴더를 새 폴더로 옮기고,
새 폴더의 start_flight_ui.bat 으로 실행하면 됩니다.
"""

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_URL = "https://github.com/Ansooho/flighttiket.git"
NOTE_FILE = HERE / "data" / "update_note.txt"
FETCH_TIMEOUT = 30  # 초. 인터넷이 느리거나 끊겼을 때 무한정 기다리지 않도록.


def say(msg):
    print(f"[업데이트] {msg}")


def git(*args, timeout=15):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")  # 암호 묻는 창 때문에 멈추지 않게
    r = subprocess.run(
        ["git", *args],
        cwd=HERE,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return r.returncode, r.stdout.rstrip(), r.stderr.strip()


def restore_examples(changed):
    """바뀐 파일 목록(git status 줄) 중 설정 예시 파일은 원본으로 되살리고, 나머지 줄만 돌려준다."""
    rest = []
    for line in changed.splitlines():
        name = line[3:].strip()
        if not re.fullmatch(r"\w+\.example\.json", name):
            rest.append(line)
            continue
        try:
            f = HERE / name
            if f.exists():  # 고친 내용(키를 여기에 넣었을 수도 있음)은 남겨 둔다
                keep = HERE / "backup" / f"{f.stem}_{time.strftime('%Y%m%d_%H%M%S')}.json"
                keep.parent.mkdir(exist_ok=True)
                shutil.copy2(f, keep)
                say(f"{name} 을 원본으로 되돌립니다. 고친 내용은 backup/{keep.name} 에 있어요.")
            code, _, _ = git("checkout", "HEAD", "--", name)
        except OSError:
            code = 1
        if code != 0:
            rest.append(line)
    return "\n".join(rest)


def first_error_line(err):
    lines = err.splitlines()
    for line in lines:
        if line.startswith(("fatal:", "error:")):
            return line
    return lines[0] if lines else ""


def same_dir(a, b):
    try:
        return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))
    except OSError:
        return False


def update():
    """최신 코드를 받는다. 못 받았으면 화면에 보여 줄 이유를, 문제없으면 "" 를 돌려준다."""
    if shutil.which("git") is None:
        say("git 이 설치돼 있지 않아서 업데이트 없이 지금 코드로 실행합니다.")
        say("자동 업데이트를 쓰려면 https://git-scm.com/download/win 에서 Git 을 설치하세요.")
        return "git 이 설치돼 있지 않아요."

    code, top, _ = git("rev-parse", "--show-toplevel")
    if code != 0 or not same_dir(top, HERE):
        say("이 폴더는 GitHub 에서 clone 한 폴더가 아니라서 업데이트 없이 실행합니다.")
        say(f"  git clone {REPO_URL}  으로 받은 폴더에서 실행하면 자동으로 최신 코드를 받아요.")
        return "GitHub 에서 clone 한 폴더가 아니에요."

    code, changed, _ = git("status", "--porcelain", "--untracked-files=no")
    if code != 0:
        say("git 상태를 확인하지 못해서 업데이트 없이 실행합니다.")
        return "git 상태를 확인하지 못했어요."
    if changed:
        changed = restore_examples(changed)
    if changed:
        files = [line[3:] for line in changed.splitlines() if line.strip()]
        say("직접 고친 파일이 있어서 덮어쓰지 않고 지금 코드로 실행합니다: " + ", ".join(files))
        say("  고친 내용을 버리고 최신으로 받으려면:  git checkout -- .  후 다시 실행하세요.")
        return "이 PC 에서 고친 파일이 있어요: " + ", ".join(files)

    code, upstream, _ = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if code != 0:
        say("지금 브랜치에 연결된 GitHub 브랜치가 없어서 업데이트 없이 실행합니다.")
        return "연결된 GitHub 브랜치가 없어요."

    code, _, err = git("fetch", "--quiet", timeout=FETCH_TIMEOUT)
    if code != 0:
        say("GitHub 에 연결하지 못해서 지금 코드로 실행합니다 (인터넷 연결을 확인하세요).")
        if err:
            say("  " + first_error_line(err))
        return "GitHub 에 연결하지 못했어요."

    _, behind, _ = git("rev-list", "--count", "HEAD..@{u}")
    _, ahead, _ = git("rev-list", "--count", "@{u}..HEAD")
    if behind in ("", "0"):
        say("이미 최신 코드예요.")
        return ""
    if ahead not in ("", "0"):
        say(f"이 PC 에만 있는 커밋이 있어서 {upstream} 을 자동으로 합치지 않습니다. 지금 코드로 실행합니다.")
        return "이 PC 에만 있는 커밋이 있어요."

    _, old, _ = git("rev-parse", "HEAD")
    code, _, err = git("merge", "--ff-only", "--quiet", "@{u}")
    if code != 0:
        say("업데이트를 적용하지 못해서 지금 코드로 실행합니다.")
        if err:
            say("  " + first_error_line(err))
        return "받은 코드를 적용하지 못했어요."

    _, files, _ = git("diff", "--name-only", old, "HEAD")
    say(f"GitHub 에서 최신 코드를 받았어요 (새 커밋 {behind}개).")
    for f in files.splitlines():
        say(f"  바뀐 파일: {f}")
    return ""


def main():
    try:
        note = update()
    except subprocess.TimeoutExpired:
        note = "GitHub 응답이 너무 늦어요."
        say("GitHub 응답이 너무 늦어서 지금 코드로 실행합니다.")
    except Exception as e:  # 업데이트 실패가 프로그램 실행을 막지 않도록
        note = f"업데이트 중 문제가 생겼어요 ({type(e).__name__})."
        say(f"업데이트 중 문제가 생겨 지금 코드로 실행합니다: {e}")
    try:
        NOTE_FILE.parent.mkdir(exist_ok=True)
        NOTE_FILE.write_text(note, encoding="utf-8")
    except OSError:
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
