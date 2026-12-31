#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PC 를 꺼 둬도 GitHub 이 쇼츠를 만들어 올릴 수 있게, PC 에 있는 로그인 정보를 GitHub 비밀값 하나로 옮깁니다.

    python cloud_secrets.py            # PC 에서 한 번 (cloud_setup.bat 이 부름): 묶어서 클립보드에 복사하고 GitHub 화면을 엽니다
    python cloud_secrets.py --unpack   # GitHub 서버에서 (.github/workflows/daily-shorts.yml 이 부름): 비밀값을 다시 파일로 풉니다

- 비밀값 이름은 SHORTS_SECRETS 입니다. 값은 비밀번호와 같으니 다른 곳에 붙여 넣지 마세요.
- 유튜브 로그인이나 ElevenLabs·OpenAI 키, 인스타그램 토큰을 바꾸면 cloud_setup.bat 을 다시 실행해 값을 새로 넣어야 합니다.
- 표준 라이브러리만 씁니다. 화면과 기록에는 비밀값을 내보내지 않습니다.
"""

import base64
import json
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "SHORTS_SECRETS"
SECRETS_URL = "https://github.com/ansooho/flighttiket/settings/secrets/actions"  # 목록 화면 (처음이면 새로 만들고, 있으면 고쳐요)
NEEDED = {"youtube_token.json": "한국어 채널 로그인 (youtube_setup.bat)",
          "youtube_token_jp.json": "일본어 채널 로그인 (youtube_setup_jp.bat)"}
OPTIONAL = {"shorts_config.json": "목소리·사진·AI 그림 키", "ntfy_config.json": "휴대폰 알림",
            "instagram_config.json": "인스타그램 릴스 (instagram_setup.bat)",
            "youtube_token_la.json": "라오스 채널 로그인 (youtube_setup_la.bat)"}
FILES = {**NEEDED, **OPTIONAL}
# 이 이름의 값은 GitHub 기록에 *** 로 가려요
HIDE = ("client_id", "client_secret", "refresh_token", "elevenlabs_api_key", "pexels_api_key", "openai_api_key", "topic", "service_key", "token")


def read(path: Path) -> dict:
    try:
        v = json.loads(path.read_text(encoding="utf-8-sig"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def pack(folder: Path = HERE) -> tuple:
    """(비밀값 한 줄, 들어간 파일, 없는 필수 파일)"""
    found = {n: v for n, v in ((n, read(folder / n)) for n in FILES) if v}
    missing = [n for n in NEEDED if not found.get(n, {}).get("refresh_token")]
    raw = json.dumps(found, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(raw).decode("ascii"), list(found), missing


def unpack(value: str, folder: Path = HERE, env=os.environ, out=print) -> list:
    """비밀값을 파일로 풀고 푼 파일 이름을 돌려준다. 값이 이상하면 ValueError."""
    try:
        data = json.loads(base64.b64decode("".join(value.split()), validate=True).decode("utf-8"))
        assert isinstance(data, dict)
    except Exception:
        raise ValueError(f"{NAME} 값을 읽지 못했어요. PC 에서 cloud_setup.bat 을 다시 실행해 새로 넣어 주세요.") from None
    if env.get("SUPABASE_URL") and env.get("SUPABASE_SERVICE_KEY"):  # 가격 이력(flight_ui.history)은 파일만 봐요
        data["supabase_config.json"] = {"url": env["SUPABASE_URL"], "service_key": env["SUPABASE_SERVICE_KEY"].strip()}
    names = [n for n in (*FILES, "supabase_config.json") if isinstance(data.get(n), dict)]
    for n in names:
        parts = [data[n], *(v for v in data[n].values() if isinstance(v, dict))]  # instagram_config.json 은 {"kr": {"token"}}
        for k in HIDE:
            for part in parts:
                if isinstance(part.get(k), str) and part[k]:
                    out(f"::add-mask::{part[k]}")
    for n in names:
        (folder / n).write_text(json.dumps(data[n], ensure_ascii=False), encoding="utf-8")
    return names


def main() -> int:
    if "--unpack" in sys.argv[1:]:
        try:
            print("준비한 파일:", ", ".join(unpack(os.environ.get(NAME, ""))))
        except ValueError as e:
            print(f"::error::{e}")
            return 1
        return 0
    value, found, missing = pack()
    if missing:
        print("아직 옮길 수 없어요. 먼저 이것부터 해 주세요:")
        for n in missing:
            print("  -", NEEDED[n])
        return 1
    print("GitHub 으로 옮길 것:")
    for n in FILES:
        print(f"  {'○' if n in found else '× (없음, 없어도 돼요)'} {FILES[n]}")
    try:
        subprocess.run(["clip"], input=value.encode("ascii"), check=True)
    except (OSError, subprocess.CalledProcessError):
        print("\n클립보드에 복사하지 못했어요. 이 화면을 캡처해서 알려 주세요.")
        return 1
    print(f"\n클립보드에 복사했어요. 이제 열리는 GitHub 화면(Repository secrets 목록)에서")
    print(f"  ■ 목록에 {NAME} 이 이미 있으면 (보통은 이쪽):")
    print("     1) 그 줄 오른쪽의 연필 모양(Update) 버튼")
    print("     2) Value 칸에 Ctrl+V")
    print("     3) Update secret 을 누르세요.")
    print(f"  ■ 목록에 {NAME} 이 없으면 (처음 한 번):")
    print(f"     1) New repository secret → Name 칸에 {NAME}")
    print("     2) Secret 칸에 Ctrl+V → Add secret")
    print(f"\n'이미 있다(already exists)'고 나오면 새로 만들지 말고 위의 연필 버튼으로 고쳐 주세요.")
    print("\n복사된 값은 비밀번호와 같아요. 채팅이나 다른 곳에는 붙여 넣지 마세요.")
    webbrowser.open(SECRETS_URL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
