#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
검색이 끝나면 휴대폰으로 알림을 보냅니다 (ntfy, https://ntfy.sh — 무료, 가입 없음).

처음 한 번만:
    ntfy_setup.bat 실행 (또는 python ntfy_notify.py --setup)
    → 남이 추측하기 어려운 토픽 이름을 만들어 ntfy_config.json 에 저장하고, 시험 알림을 보냅니다.
    → 휴대폰에 ntfy 앱을 설치하고, 화면에 나온 토픽 이름을 그대로 구독하면 끝.

- 설정(둘 중 하나):
    1) 같은 폴더의 ntfy_config.json   {"topic": "...", "server": "https://ntfy.sh"}
    2) 환경 변수 NTFY_TOPIC (선택: NTFY_SERVER)
- 토픽 이름을 아는 사람은 누구나 알림을 보고 보낼 수 있으니, ntfy_config.json 은 웹(GitHub)에 올리지 마세요.
  (.gitignore 에 들어 있어서 git 으로는 올라가지 않습니다.)
- 설정이 없거나 전송이 실패해도 검색에는 아무 영향이 없습니다.
"""

import json
import os
import secrets
import string
import sys
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "ntfy_config.json"
DEFAULT_SERVER = "https://ntfy.sh"


def load_config():
    """(server, topic) 을 돌려준다. 설정이 없으면 None."""
    topic = os.environ.get("NTFY_TOPIC")
    server = os.environ.get("NTFY_SERVER")
    if not topic and CONFIG.exists():
        try:
            cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        topic, server = cfg.get("topic"), server or cfg.get("server")
    if not topic:
        return None
    return (server or DEFAULT_SERVER).rstrip("/"), topic.strip()


def is_configured() -> bool:
    return load_config() is not None


def send(title: str, message: str, click: str = None, tags=None, priority: int = 3, timeout: int = 10):
    """알림 한 건 전송. 설정이 없으면 False, 실패하면 예외."""
    cfg = load_config()
    if not cfg:
        return False
    server, topic = cfg
    body = {"topic": topic, "title": title, "message": message, "priority": priority}
    if tags:
        body["tags"] = list(tags)
    if click:
        body["click"] = click
    # JSON 으로 보내야 한글 제목이 깨지지 않는다.
    r = requests.post(server + "/", data=json.dumps(body).encode("utf-8"),
                      headers={"Content-Type": "application/json"}, timeout=timeout)
    r.raise_for_status()
    return True


def new_topic() -> str:
    """추측하기 어려운 토픽 이름 (소문자+숫자 16자, 휴대폰에서 입력하기 쉽게 4자씩 끊음)."""
    alphabet = string.ascii_lowercase + string.digits
    raw = "".join(secrets.choice(alphabet) for _ in range(16))
    return "flight-" + "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def setup():
    if CONFIG.exists() and load_config():
        server, topic = load_config()
        print("이미 설정되어 있습니다 (ntfy_config.json). 새로 만들려면 이 파일을 지우고 다시 실행하세요.")
    else:
        server, topic = DEFAULT_SERVER, new_topic()
        CONFIG.write_text(json.dumps({"topic": topic, "server": server}, ensure_ascii=False, indent=2),
                          encoding="utf-8")
        print("새 토픽을 만들어 ntfy_config.json 에 저장했습니다.")
    print()
    print("=" * 50)
    print("  휴대폰 ntfy 앱에서 구독할 토픽 이름:")
    print()
    print("      " + topic)
    print()
    print(f"  (서버: {server} — 앱 기본값 그대로 두면 됩니다)")
    print("=" * 50)
    print()
    print("1) 휴대폰에 ntfy 앱 설치 (Play 스토어/App Store 에서 'ntfy' 검색)")
    print("2) 앱에서 + (Subscribe to topic) → 위 토픽 이름 입력 → Subscribe")
    print("3) 시험 알림이 폰에 오면 완료")
    print()
    if sys.stdin and sys.stdin.isatty():
        input("앱에서 구독을 마쳤으면 Enter 를 누르세요. 시험 알림을 보냅니다... ")
    try:
        send("항공권 알림 연결 테스트", "이 알림이 보이면 설정 완료입니다. 데이터 조회가 끝날 때마다 여기로 알려 드려요.",
             tags=["airplane"])
        print("시험 알림을 보냈습니다. 폰에 안 왔으면 토픽 이름을 확인하고 이 창을 다시 실행하세요.")
    except Exception as e:
        print(f"시험 알림 전송 실패: {e}")


def main():
    if "--setup" in sys.argv:
        setup()
    elif "--test" in sys.argv:
        ok = send("항공권 알림 테스트", "테스트 알림입니다.", tags=["airplane"])
        print("보냈습니다." if ok else "설정이 없습니다. 먼저 python ntfy_notify.py --setup 을 실행하세요.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
