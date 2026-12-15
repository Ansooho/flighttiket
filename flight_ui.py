#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
일본 항공권 최저가 검색 화면 (내 PC에서만 열리는 로컬 웹 화면)

실행:   python flight_ui.py
그러면 브라우저가 자동으로 열립니다 (http://localhost:8765).

- 출발/도착 공항, 숙박일수, 검색 기간, 주말/평일 최대 금액을 고르고 [검색 시작]을 누르면
  같은 폴더의 naver_flights_japan.py 를 실행해서 진행 상황과 결과를 보여줍니다.
- 이 화면은 127.0.0.1(내 컴퓨터)에서만 접속됩니다. 외부에서는 열리지 않습니다.
- 표준 라이브러리만 사용합니다 (search 스크립트가 쓰는 requests, pandas 외에 설치할 것 없음).
"""

import os
import re
import sys
import json
import time
import threading
import subprocess
import webbrowser
import importlib.util
import traceback
import urllib.parse
import urllib.request
from datetime import date, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

BASE = Path(__file__).resolve().parent
SEARCH_FILE = BASE / "naver_flights_japan.py"
SCRIPT = Path(os.environ.get("FLIGHT_SCRIPT", SEARCH_FILE)).resolve()  # 실제로 실행할 검색 스크립트
HOST = "127.0.0.1"
PORT = int(os.environ.get("FLIGHT_UI_PORT", "8765"))
MAX_LOG_LINES = 20000

# 검색 스크립트에서 공항 목록, 링크 생성 함수 등을 가져온다.
_spec = importlib.util.spec_from_file_location("flight_search", SEARCH_FILE)
search = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(search)

WEEKDAY_KR = search.WEEKDAY_KR


# ------------------------------------------------------------------------------
# 검색 실행 관리
# ------------------------------------------------------------------------------

class Runner:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.lines = []
        self.started_at = None
        self.finished_at = None
        self.done = 0
        self.total = 0
        self.returncode = None
        self.stopped_by_user = False
        self.options = None

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, cmd):
        with self.lock:
            if self.running():
                raise RuntimeError("이미 검색이 진행 중입니다.")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
            self.lines, self.done, self.total = [], 0, 0
            self.returncode, self.stopped_by_user = None, False
            self.started_at, self.finished_at = time.time(), None
            self.proc = subprocess.Popen(
                cmd, cwd=str(SCRIPT.parent), env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
            threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()

    def _pump(self, proc):
        for raw in proc.stdout:
            line = raw.rstrip("\n")
            m = re.search(r"\[PROGRESS\] (\d+)/(\d+)", line)
            with self.lock:
                if m:
                    self.done, self.total = int(m.group(1)), int(m.group(2))
                self.lines.append(line)
                if len(self.lines) > MAX_LOG_LINES:
                    del self.lines[: len(self.lines) - MAX_LOG_LINES]
        proc.wait()
        with self.lock:
            self.returncode = proc.returncode
            self.finished_at = time.time()

    def stop(self):
        with self.lock:
            if not self.running():
                return False
            self.stopped_by_user = True
            self.proc.terminate()
            return True

    def status(self, since):
        with self.lock:
            running = self.running()
            end = time.time() if running or self.finished_at is None else self.finished_at
            elapsed = (end - self.started_at) if self.started_at else 0
            text = "\n".join(self.lines)
            hint = None
            if "CERTIFICATE_VERIFY_FAILED" in text:
                hint = "ssl"
            db = None  # 검색이 끝난 뒤 Supabase 자동 업로드 결과
            if "[DB] 자동 업로드 실패" in text:
                db = "fail"
            elif "[DB] 완료" in text:
                db = "ok"
            elif "[DB] 새로 올릴 결과가 없습니다" in text:
                db = "none"
            since = max(0, min(since, len(self.lines)))
            return {
                "running": running,
                "returncode": self.returncode,
                "stopped": self.stopped_by_user,
                "done": self.done,
                "total": self.total,
                "elapsed": int(elapsed),
                "hint": hint,
                "db": db,
                "lines": [l for l in self.lines[since:] if "[PROGRESS]" not in l],
                "next": len(self.lines),
            }


RUNNER = Runner()


# ------------------------------------------------------------------------------
# 입력 검증 / 결과 읽기
# ------------------------------------------------------------------------------

def _int(value, lo, hi, name):
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} 값이 올바르지 않습니다.")
    if not lo <= v <= hi:
        raise ValueError(f"{name}은(는) {lo:,}~{hi:,} 사이여야 합니다.")
    return v


def build_command(body: dict) -> list:
    airports = [a for a in body.get("airports", []) if a in search.DOMESTIC_AIRPORTS]
    dests = [a for a in body.get("destinations", []) if a in search.JAPAN_AIRPORTS]
    if not airports:
        raise ValueError("출발 공항을 하나 이상 고르세요.")
    if not dests:
        raise ValueError("도착 공항을 하나 이상 고르세요.")
    nights = sorted({_int(n, 1, 7, "숙박일수") for n in body.get("nights", [])})
    if not nights:
        raise ValueError("숙박일수를 하나 이상 고르세요.")
    days_ahead = _int(body.get("days_ahead", 1), 0, 300, "검색 시작일")
    days = _int(body.get("days", 30), 1, 90, "검색 기간")
    weekend_max = _int(body.get("weekend_max"), 10_000, 5_000_000, "주말 최대 금액")
    weekday_max = _int(body.get("weekday_max"), 10_000, 5_000_000, "평일 최대 금액")
    workers = _int(body.get("workers", search.WORKERS_DEFAULT), 1, 6, "동시 검색 수")

    cmd = [
        sys.executable, "-u", str(SCRIPT),
        "--airports", ",".join(airports),
        "--destinations", ",".join(dests),
        "--nights", ",".join(str(n) for n in nights),
        "--days-ahead", str(days_ahead),
        "--days", str(days),
        "--full-scan",
        "--workers", str(workers),
        "--weekend-max", str(weekend_max),
        "--weekday-max", str(weekday_max),
    ]
    if body.get("insecure_ssl"):
        cmd.append("--insecure-ssl")
    if body.get("refresh"):
        cmd += ["--refresh-days", "0"]
    return cmd


def read_results() -> dict:
    progress = {}
    if search.PROGRESS_FILE.exists():
        try:
            progress = json.loads(search.PROGRESS_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            progress = {}
    today = date.today()
    rows = []
    for key, entry in progress.items():
        price = entry.get("price")
        if price is None:
            continue
        try:
            dep, arr, nights_str, date_str = key.split("|")
            nights = int(nights_str)
            dep_date = date.fromisoformat(date_str)
        except ValueError:
            continue
        if dep_date < today:
            continue
        ret_date = dep_date + timedelta(days=nights)
        weekend = (
            dep_date.weekday() in search.WEEKEND_WEEKDAYS or ret_date.weekday() in search.WEEKEND_WEEKDAYS
        )
        rows.append({
            "dep": dep, "arr": arr, "nights": nights,
            "dep_label": search.airport_label(dep, search.DOMESTIC_AIRPORTS),
            "arr_label": search.airport_label(arr, search.JAPAN_AIRPORTS),
            "out_flight": entry.get("out_flight", ""), "in_flight": entry.get("in_flight", ""),
            "dep_date": dep_date.isoformat(), "ret_date": ret_date.isoformat(),
            "dep_wd": WEEKDAY_KR[dep_date.weekday()], "ret_wd": WEEKDAY_KR[ret_date.weekday()],
            "weekend": weekend, "price": price,
            "scanned_at": entry.get("scanned_at"),
            "link": search.build_referer(dep, arr, dep_date, ret_date),
        })
    return {"rows": rows}


def config() -> dict:
    return {
        "domestic": search.DOMESTIC_AIRPORTS,
        "japan": search.JAPAN_AIRPORTS,
        "defaults": {
            "airports": ["ICN"], "destinations": ["FUK"], "nights": [2, 3],
            "days_ahead": 1, "days": 30,
            "weekend_max": search.WEEKEND_MAX_PRICE, "weekday_max": search.WEEKDAY_MAX_PRICE,
            "workers": search.WORKERS_DEFAULT,
        },
        "today": date.today().isoformat(),
    }


# ------------------------------------------------------------------------------
# HTTP
# ------------------------------------------------------------------------------

_TTS_CACHE = {}
_TTS_ERR = ""


def _tts_edge(text: str) -> bytes:
    import asyncio
    import edge_tts

    async def go():
        buf = b""
        async for ch in edge_tts.Communicate(text, "ko-KR-SunHiNeural", rate="+8%").stream():
            if ch["type"] == "audio":
                buf += ch["data"]
        return buf

    return asyncio.run(go())


def _tts_windows(text: str) -> bytes:
    """윈도우 내장 한국어 음성(SAPI, 예: Microsoft Heami)으로 wav 를 만든다. 인터넷/설치 불필요."""
    if os.name != "nt":
        raise RuntimeError("윈도우가 아니라서 내장 음성을 쓸 수 없어요.")
    import tempfile
    fd, out = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    ps = (
        "Add-Type -AssemblyName System.Speech;"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$v=$s.GetInstalledVoices()|Where-Object {$_.VoiceInfo.Culture.Name -eq 'ko-KR'}|Select-Object -First 1;"
        "if(-not $v){exit 3};$s.SelectVoice($v.VoiceInfo.Name);"
        "$s.SetOutputToWaveFile($env:TTS_OUT);$s.Speak($env:TTS_TEXT);$s.Dispose()"
    )
    try:
        p = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            env=dict(os.environ, TTS_OUT=out, TTS_TEXT=text), capture_output=True, timeout=40,
            creationflags=0x08000000,  # 콘솔 창 안 띄우기
        )
        if p.returncode == 3:
            raise RuntimeError("한국어 음성이 설치되어 있지 않아요 (설정 > 시간 및 언어 > 음성)")
        if p.returncode != 0:
            raise RuntimeError("음성 생성 실패")
        return Path(out).read_bytes()
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def tts_mp3(text: str) -> bytes:
    """나레이션 음성 생성: 1) edge-tts(자연스러움, 인터넷 필요) 2) 실패하면 윈도우 내장 한국어 음성."""
    global _TTS_ERR
    text = text.strip()
    if not text:
        return b""
    if text in _TTS_CACHE:
        return _TTS_CACHE[text]
    errs = []
    for name, fn in (("edge-tts", _tts_edge), ("윈도우 음성", _tts_windows)):
        try:
            data = fn(text)
            if data:
                _TTS_CACHE[text] = data
                return data
            errs.append(f"{name}: 데이터 없음")
        except ImportError:
            errs.append(f"{name}: 설치 안 됨")
        except Exception as e:
            print(f"[TTS] {name} 실패:")
            traceback.print_exc()
            tb = traceback.extract_tb(e.__traceback__)[-1]
            errs.append(f"{name}: {type(e).__name__}: {str(e)[:100]} ({Path(tb.filename).name}:{tb.lineno})")
    _TTS_ERR = " / ".join(errs)
    return b""


def history(q) -> list:
    """Supabase price_history 에서 같은 노선·날짜의 수집 이력을 가져온다 (키는 서버에서만 사용). 실패하면 빈 목록."""
    try:
        g = lambda k: (q.get(k) or [""])[0]
        dep, arr, d, n = g("dep"), g("arr"), g("dep_date"), int(g("nights"))
        if not (re.fullmatch(r"[A-Z]{3}", dep) and re.fullmatch(r"[A-Z]{3}", arr) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)):
            return []
        cfg = json.loads((BASE / "supabase_config.json").read_text(encoding="utf-8-sig"))
        key = cfg["service_key"].strip()
        qs = urllib.parse.urlencode({
            "select": "price,scanned_at", "dep": "eq." + dep, "arr": "eq." + arr, "nights": f"eq.{n}",
            "dep_date": "eq." + d, "order": "scanned_at.desc", "limit": "10",
        })
        headers = {"apikey": key}
        if key.startswith("eyJ"):
            headers["Authorization"] = "Bearer " + key
        req = urllib.request.Request(cfg["url"].rstrip("/") + "/rest/v1/price_history?" + qs, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []


class Handler(BaseHTTPRequestHandler):
    server_version = "FlightUI/1.0"

    def log_message(self, *args):
        pass  # 콘솔을 조용히

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        if not self._host_ok():
            return self._json(403, {"error": "허용되지 않은 주소입니다."})
        path, _, query = self.path.partition("?")
        if path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if path == "/api/config":
            return self._json(200, config())
        if path == "/api/status":
            m = re.search(r"since=(\d+)", query)
            return self._json(200, RUNNER.status(int(m.group(1)) if m else 0))
        if path == "/api/results":
            return self._json(200, read_results())
        if path == "/api/tts":
            data = tts_mp3((urllib.parse.parse_qs(query).get("text") or [""])[0][:300])
            if not data:
                return self._json(501, {"error": _TTS_ERR or "나레이션을 만들 수 없어요."})
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav" if data[:4] == b"RIFF" else "audio/mpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")  # index.html(다른 포트)에서도 쓸 수 있게
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/history":
            return self._json(200, {"rows": history(urllib.parse.parse_qs(query))})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok():
            return self._json(403, {"error": "허용되지 않은 주소입니다."})
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._json(415, {"error": "JSON만 받을 수 있습니다."})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(length, 100_000)) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"error": "요청 형식이 올바르지 않습니다."})

        if self.path == "/api/start":
            try:
                cmd = build_command(body)
                RUNNER.start(cmd)
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except RuntimeError as e:
                return self._json(409, {"error": str(e)})
            return self._json(200, {"ok": True})
        if self.path == "/api/stop":
            return self._json(200, {"ok": RUNNER.stop()})
        self._json(404, {"error": "not found"})


# ------------------------------------------------------------------------------
# 화면 (HTML/CSS/JS)
# ------------------------------------------------------------------------------

PAGE = r'''<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>일본 항공권 최저가</title>
<style>
:root {
  --paper: #eef2f7;
  --panel: #ffffff;
  --ink: #14233b;
  --muted: #5b6a80;
  --line: #d3dce8;
  --chip-on-bg: #14233b;
  --chip-on-ink: #f4f7fb;
  --board: #0f1c30;
  --board-2: #15253d;
  --board-line: #243754;
  --board-ink: #e9eff8;
  --board-muted: #8fa1ba;
  --sign: #ffc933;
  --sign-ink: #1c1500;
  --ok: #38c795;
  --err: #ff7a5c;
  --focus: #2f6bff;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --paper: #09121f;
    --panel: #111e32;
    --ink: #e7edf6;
    --muted: #91a1b7;
    --line: #22334e;
    --chip-on-bg: #e7edf6;
    --chip-on-ink: #0d1727;
    --board: #060e1a;
    --board-2: #0b1626;
    --board-line: #1b2c46;
  }
}
* { box-sizing: border-box; }
html { color-scheme: light dark; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: "Pretendard", "Noto Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", system-ui, sans-serif;
  font-size: 15px;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}
button, input, select { font: inherit; color: inherit; }
:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }

.shell {
  display: grid;
  grid-template-columns: 360px minmax(0, 1fr);
  gap: 24px;
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px 20px 48px;
  align-items: start;
}
@media (max-width: 920px) {
  .shell { grid-template-columns: 1fr; padding: 16px; }
}

/* ---------- 조건 패널 ---------- */
.controls {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 22px 20px 20px 20px;
  position: sticky;
  top: 16px;
}
@media (max-width: 920px) { .controls { position: static; } }
.controls h1 {
  margin: 0 0 4px;
  font-size: 22px;
  font-weight: 800;
  letter-spacing: -0.02em;
}
.controls .lede { margin: 0 0 20px; color: var(--muted); font-size: 14px; }

fieldset { border: 0; margin: 0 0 18px; padding: 0; min-width: 0; }
legend { padding: 0; margin-bottom: 8px; font-weight: 700; font-size: 14px; }
.hint { color: var(--muted); font-size: 13px; font-weight: 400; margin-left: 6px; }

.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip {
  border: 1px solid var(--line);
  background: transparent;
  border-radius: 999px;
  padding: 6px 13px;
  cursor: pointer;
  font-size: 14px;
  transition: background .12s, color .12s, border-color .12s;
}
.chip:hover { border-color: var(--ink); }
.chip[aria-checked="true"] {
  background: var(--chip-on-bg);
  color: var(--chip-on-ink);
  border-color: var(--chip-on-bg);
  font-weight: 700;
}

.money { display: grid; gap: 10px; }
.money label { display: grid; grid-template-columns: minmax(0, 1fr); gap: 4px; font-size: 13px; color: var(--muted); }
.money .field {
  display: flex; align-items: baseline; gap: 6px;
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 8px 12px;
  background: var(--paper);
  min-width: 0;
}
.money .field:focus-within { border-color: var(--focus); box-shadow: 0 0 0 3px color-mix(in srgb, var(--focus) 25%, transparent); }
.money input {
  flex: 1; min-width: 0; width: 0;
  border: 0; background: transparent;
  font-size: 22px; font-weight: 800;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.01em;
  outline: none;
  text-align: right;
  color: var(--ink);
}
.money .unit, .num .unit { color: var(--muted); font-weight: 700; white-space: nowrap; }
.money .read { font-size: 13px; color: var(--muted); text-align: right; min-height: 1.2em; }

.row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.num label { display: grid; grid-template-columns: minmax(0, 1fr); gap: 4px; font-size: 13px; color: var(--muted); }
.num .field { display: flex; align-items: baseline; gap: 6px; border: 1px solid var(--line); border-radius: 10px; padding: 7px 12px; background: var(--paper); min-width: 0; }
.num input { color: var(--ink); flex: 1; min-width: 0; width: 0; border: 0; background: transparent; font-size: 17px; font-weight: 700; outline: none; text-align: right; font-variant-numeric: tabular-nums; }

details.adv { margin: 0 0 18px; border-top: 1px solid var(--line); padding-top: 12px; }
details.adv summary { cursor: pointer; font-weight: 700; font-size: 14px; }
details.adv .adv-body { display: grid; gap: 10px; margin-top: 12px; font-size: 14px; }
.check { display: flex; gap: 8px; align-items: flex-start; }
.check input { margin-top: 4px; }
.check small { display: block; color: var(--muted); font-size: 12.5px; }

.actions { display: grid; gap: 8px; }
.go {
  border: 0;
  border-radius: 12px;
  height: 50px;
  background: var(--sign);
  color: var(--sign-ink);
  font-size: 17px;
  font-weight: 800;
  cursor: pointer;
  transition: transform .08s;
}
.go:active { transform: translateY(1px); }
.go:disabled { opacity: .55; cursor: not-allowed; }
.stop {
  border: 1px solid var(--line);
  background: transparent;
  border-radius: 12px;
  height: 42px;
  font-weight: 700;
  cursor: pointer;
}
.stop[hidden] { display: none; }
.form-error { color: var(--err); font-size: 13.5px; min-height: 1.3em; margin: 0; }

/* ---------- 오른쪽: 진행 + 안내판 ---------- */
.main { display: grid; gap: 16px; min-width: 0; }

.status {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 16px 18px;
}
.status-top { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: baseline; }
.status-msg { font-weight: 700; font-size: 16px; }
.status-meta { color: var(--muted); font-size: 13.5px; font-variant-numeric: tabular-nums; }
.bar { height: 8px; border-radius: 99px; background: var(--line); margin-top: 12px; overflow: hidden; }
.bar > i { display: block; height: 100%; width: 0; background: var(--sign); border-radius: inherit; transition: width .5s ease; }
.bar[hidden] { display: none; }
.notice { margin: 12px 0 0; padding: 10px 12px; border-radius: 10px; background: color-mix(in srgb, var(--err) 14%, transparent); font-size: 14px; }
.notice[hidden] { display: none; }
.notice button { margin-left: 8px; border: 1px solid currentColor; background: transparent; border-radius: 8px; padding: 3px 10px; cursor: pointer; font-weight: 700; }
details.log { margin-top: 12px; }
details.log summary { cursor: pointer; color: var(--muted); font-size: 13.5px; }
pre.logbox {
  margin: 8px 0 0; max-height: 220px; overflow: auto;
  background: var(--board); color: var(--board-muted);
  border-radius: 10px; padding: 10px 12px;
  font-size: 12px; line-height: 1.55; white-space: pre-wrap; word-break: break-all;
}

.board {
  background: var(--board);
  color: var(--board-ink);
  border-radius: 16px;
  overflow: hidden;
  border: 1px solid var(--board-line);
}
.board-head {
  display: flex; flex-wrap: wrap; gap: 12px 20px; justify-content: space-between; align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid var(--board-line);
}
.board-title { font-size: 18px; font-weight: 800; letter-spacing: -0.01em; }
.board-sub { color: var(--board-muted); font-size: 13.5px; margin-top: 2px; }
.board-tools { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 13.5px; }
.board-tools label { display: flex; gap: 6px; align-items: center; cursor: pointer; color: var(--board-ink); }
.board-tools select, .board-tools button {
  background: var(--board-2); color: var(--board-ink);
  border: 1px solid var(--board-line); border-radius: 8px; padding: 5px 10px; cursor: pointer;
}
.board-tools button:hover, .board-tools select:hover { border-color: var(--board-muted); }

.cols, .flight {
  display: grid;
  grid-template-columns: 112px minmax(130px, 1.3fr) minmax(110px, 1fr) 128px 118px;
  gap: 12px;
  align-items: center;
  padding: 0 20px;
}
.cols { color: var(--board-muted); font-size: 12.5px; padding-top: 10px; padding-bottom: 8px; border-bottom: 1px solid var(--board-line); }
.cols .r, .flight .r { text-align: right; }
.flight { position: relative; padding-top: 13px; padding-bottom: 13px; border-bottom: 1px solid var(--board-line); }
.flight:last-child { border-bottom: 0; }
.flight.ok::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 4px; background: var(--sign); }
.flight.over { opacity: .5; }
.f-date { font-size: 20px; font-weight: 800; font-variant-numeric: tabular-nums; letter-spacing: -0.01em; }
.f-date small { font-size: 13px; font-weight: 600; color: var(--board-muted); margin-left: 4px; }
.f-date .we { color: var(--sign); }
.f-route { font-weight: 700; font-size: 16px; }
.f-flights { display: block; font-size: 12.5px; font-weight: 600; color: var(--board-muted); margin-top: 2px; }
.f-stay { color: var(--board-muted); font-size: 13.5px; font-variant-numeric: tabular-nums; }
.f-stay b { color: var(--board-ink); font-weight: 700; }
.f-price { font-size: 22px; font-weight: 800; font-variant-numeric: tabular-nums; letter-spacing: -0.01em; color: var(--sign); }
.f-price small { font-size: 13px; color: var(--board-muted); font-weight: 600; margin-left: 2px; }
.flight.over .f-price { color: var(--board-ink); }
.f-open {
  justify-self: end;
  text-decoration: none;
  background: var(--board-2);
  color: var(--board-ink);
  border: 1px solid var(--board-line);
  border-radius: 9px;
  padding: 7px 12px;
  font-size: 13.5px;
  font-weight: 700;
  white-space: nowrap;
}
dialog#vd { border: 1px solid var(--line); border-radius: 12px; padding: 16px; max-width: 340px; background: var(--panel); color: var(--ink); }
dialog#vd::backdrop { background: #0008; }
#vc, #vv { display: block; width: 270px; max-width: 100%; margin: 8px auto; border-radius: 8px; background: #000; }
#vs { min-height: 2.8em; font-size: 13px; color: var(--muted); }
.f-open:hover { border-color: var(--sign); color: var(--sign); }

.empty { padding: 36px 24px 40px; max-width: 520px; }
.empty strong { font-size: 17px; display: block; margin-bottom: 6px; }
.empty p { margin: 0 0 14px; color: var(--board-muted); }
.empty button { background: var(--sign); color: var(--sign-ink); border: 0; border-radius: 10px; padding: 9px 14px; font-weight: 800; cursor: pointer; }

@media (max-width: 760px) {
  .cols { display: none; }
  .flight { grid-template-columns: 1fr auto; row-gap: 4px; }
  .flight .f-route { grid-column: 1; }
  .flight .f-date { grid-column: 1; }
  .flight .f-stay { grid-column: 1; }
  .flight .f-price { grid-column: 2; grid-row: 1; }
  .flight .f-open { grid-column: 2; grid-row: 2 / span 2; align-self: center; }
}
@media (prefers-reduced-motion: reduce) {
  * { transition: none !important; }
}
</style>
</head>
<body>
<div class="shell">

  <form class="controls" id="form" autocomplete="off">
    <h1>일본 항공권 최저가</h1>
    <p class="lede">공항과 금액 기준을 고르면 네이버 항공권에서 직항 왕복 최저가를 찾아요.</p>

    <fieldset>
      <legend>출발 공항</legend>
      <div class="chips" id="chips-dep" role="group" aria-label="출발 공항"></div>
    </fieldset>

    <fieldset>
      <legend>도착 공항</legend>
      <div class="chips" id="chips-arr" role="group" aria-label="도착 공항"></div>
    </fieldset>

    <fieldset>
      <legend>숙박일수</legend>
      <div class="chips" id="chips-nights" role="group" aria-label="숙박일수"></div>
    </fieldset>

    <fieldset>
      <legend>최대 금액<span class="hint">성인 1인 왕복</span></legend>
      <div class="money">
        <label>주말 (출발일이나 귀국일이 금·토·일)
          <span class="field"><input id="weekend-max" type="number" inputmode="numeric" min="10000" step="10000"><span class="unit">원</span></span>
          <span class="read" id="weekend-read"></span>
        </label>
        <label>평일 (출발·귀국 모두 월~목)
          <span class="field"><input id="weekday-max" type="number" inputmode="numeric" min="10000" step="10000"><span class="unit">원</span></span>
          <span class="read" id="weekday-read"></span>
        </label>
      </div>
    </fieldset>

    <fieldset class="num">
      <legend>검색 기간</legend>
      <div class="row2">
        <label>시작 (오늘로부터)
          <span class="field"><input id="days-ahead" type="number" min="0" max="300"><span class="unit">일 뒤</span></span>
        </label>
        <label>기간
          <span class="field"><input id="days" type="number" min="1" max="90"><span class="unit">일간</span></span>
        </label>
      </div>
    </fieldset>

    <details class="adv">
      <summary>고급 설정</summary>
      <div class="adv-body">
        <div class="num">
          <label>동시에 검색할 수
            <span class="field"><input id="workers" type="number" min="1" max="6"><span class="unit">건</span></span>
          </label>
        </div>
        <label class="check"><input type="checkbox" id="insecure-ssl">
          <span>SSL 인증서 검증 끄기<small>회사·학교망이나 백신 때문에 인증서 오류가 날 때만 켜세요.</small></span>
        </label>
        <label class="check"><input type="checkbox" id="refresh">
          <span>저장된 가격 무시하고 새로 검색<small>끄면 3일 안에 검색한 건은 다시 호출하지 않아요.</small></span>
        </label>
      </div>
    </details>

    <div class="actions">
      <p class="form-error" id="form-error" role="alert"></p>
      <button type="submit" class="go" id="go">검색 시작</button>
      <button type="button" class="stop" id="stop" hidden>중지</button>
    </div>
  </form>

  <main class="main">
    <section class="status" aria-live="polite">
      <div class="status-top">
        <span class="status-msg" id="status-msg">조건을 고르고 검색을 시작하세요.</span>
        <span class="status-meta" id="status-meta"></span>
      </div>
      <div class="bar" id="bar" hidden><i id="bar-fill"></i></div>
      <p class="notice" id="notice" hidden></p>
      <details class="log">
        <summary>진행 로그 보기</summary>
        <pre class="logbox" id="logbox"></pre>
      </details>
    </section>

    <section class="board" aria-label="검색 결과">
      <div class="board-head">
        <div>
          <div class="board-title" id="board-title">검색 결과</div>
          <div class="board-sub" id="board-sub"></div>
        </div>
        <div class="board-tools">
          <label><input type="checkbox" id="only-ok" checked> 기준 이하만</label>
          <select id="sort" aria-label="정렬">
            <option value="price">가격 낮은 순</option>
            <option value="date">출발일 빠른 순</option>
          </select>
          <button type="button" id="csv">엑셀 저장</button>
        </div>
      </div>
      <div class="cols" id="cols">
        <span>출발일</span><span>구간 · 편명</span><span>숙박</span><span class="r">가격</span><span></span>
      </div>
      <div id="rows"></div>
    </section>
  </main>
</div>

<dialog id="vd">
  <strong>쇼츠 영상 만들기</strong>
  <canvas id="vc" width="1080" height="1920"></canvas>
  <video id="vv" controls playsinline hidden></video>
    <div id="yt" style="display:grid;gap:6px;margin:8px 0;font-size:13px">
    <label><input type="checkbox" id="yt-auto"> 완성되면 유튜브 쇼츠에 자동 업로드</label>
    <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
      <select id="yt-priv" aria-label="공개 범위"><option value="private">비공개</option><option value="unlisted">일부 공개</option><option value="public">공개</option></select>
      <button type="button" id="yt-up" hidden>▶ 유튜브 업로드</button>
    </div>
    <div id="yt-msg" style="min-height:1.3em"></div>
    <details><summary>유튜브 설정</summary>
      <input id="yt-cid" placeholder="OAuth 클라이언트 ID (....apps.googleusercontent.com)" autocomplete="off" style="width:100%;box-sizing:border-box;margin-top:6px">
      <small>구글 클라우드에서 만든 웹 클라이언트 ID를 붙여 넣으세요. 이 브라우저에만 저장돼요.</small>
    </details>
  </div>
  <div id="vs"></div>
  <div style="display:flex;gap:8px;justify-content:flex-end">
    <a id="vdl" href="#" hidden><button type="button" class="f-open">다운로드</button></a>
    <button type="button" id="vclose" class="f-open">닫기</button>
  </div>
</dialog>

<script>
(() => {
  const $ = (id) => document.getElementById(id);
  const WD = ["일","월","화","수","목","금","토"];
  let cfg = null, rows = [], pollTimer = null, logNext = 0, wasRunning = false;

  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
  };

  const won = (n) => n.toLocaleString("ko-KR") + "원";
  function manwon(n) {
    if (!Number.isFinite(n) || n <= 0) return "";
    const man = Math.floor(n / 10000), rest = n % 10000;
    if (man === 0) return n.toLocaleString("ko-KR") + "원";
    return rest ? `${man}만 ${rest.toLocaleString("ko-KR")}원` : `${man}만원`;
  }
  function md(iso) { const [, m, d] = iso.split("-"); return `${m}/${d}`; }

  /* ---------- 칩 ---------- */
  function makeChips(container, items, selected, onChange) {
    container.textContent = "";
    items.forEach(([value, label]) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "chip"; b.textContent = label;
      b.setAttribute("role", "checkbox");
      b.dataset.value = value;
      b.setAttribute("aria-checked", selected.includes(value) ? "true" : "false");
      b.addEventListener("click", () => {
        b.setAttribute("aria-checked", b.getAttribute("aria-checked") === "true" ? "false" : "true");
        onChange();
      });
      container.appendChild(b);
    });
  }
  const picked = (container) =>
    [...container.querySelectorAll('[aria-checked="true"]')].map((b) => b.dataset.value);

  function currentForm() {
    return {
      airports: picked($("chips-dep")),
      destinations: picked($("chips-arr")),
      nights: picked($("chips-nights")).map(Number),
      weekend_max: Number($("weekend-max").value),
      weekday_max: Number($("weekday-max").value),
      days_ahead: Number($("days-ahead").value),
      days: Number($("days").value),
      workers: Number($("workers").value),
      insecure_ssl: $("insecure-ssl").checked,
      refresh: $("refresh").checked,
    };
  }
  function persist() { store.set("flightui.form", currentForm()); }

  /* ---------- 결과 안내판 ---------- */
  function withinLimit(r, f) { return r.price <= (r.weekend ? f.weekend_max : f.weekday_max); }

  function visibleRows() {
    const f = currentForm();
    let list = rows.filter((r) =>
      f.airports.includes(r.dep) && f.destinations.includes(r.arr) && f.nights.includes(r.nights));
    list.forEach((r) => (r._ok = withinLimit(r, f)));
    return { all: list, f };
  }

  function renderBoard() {
    if (!cfg) return;
    const { all, f } = visibleRows();
    const okCount = all.filter((r) => r._ok).length;
    const onlyOk = $("only-ok").checked;
    let list = onlyOk ? all.filter((r) => r._ok) : all.slice();
    if ($("sort").value === "date") list.sort((a, b) => a.dep_date.localeCompare(b.dep_date) || a.price - b.price);
    else list.sort((a, b) => a.price - b.price);

    $("board-title").textContent = okCount ? `기준 이하 ${okCount}건` : "기준 이하 항공권이 없어요";
    const cheapest = all.length ? all.reduce((m, r) => (r.price < m.price ? r : m)) : null;
    $("board-sub").textContent = all.length
      ? `검색된 ${all.length}건 중 최저가 ${won(cheapest.price)} (${md(cheapest.dep_date)} 출발)`
      : "아직 검색된 가격이 없어요.";
    $("cols").style.display = list.length ? "" : "none";

    const box = $("rows");
    box.textContent = "";
    if (!list.length) {
      const e = document.createElement("div"); e.className = "empty";
      const s = document.createElement("strong"), p = document.createElement("p");
      if (!all.length) {
        s.textContent = "검색을 시작하면 여기에 결과가 나와요";
        p.textContent = "한 건씩 가격을 찾는 대로 바로 채워집니다.";
        e.append(s, p);
      } else {
        s.textContent = `지금 기준으로는 맞는 항공권이 없어요`;
        p.textContent = `가장 싼 표는 ${won(cheapest.price)}이에요. 최대 금액을 올리거나 '기준 이하만'을 끄면 볼 수 있어요.`;
        const btn = document.createElement("button"); btn.type = "button";
        btn.textContent = `${won(cheapest.price)}까지 보기`;
        btn.addEventListener("click", () => {
          const key = cheapest.weekend ? "weekend-max" : "weekday-max";
          $(key).value = Math.ceil(cheapest.price / 10000) * 10000;
          onMoneyChange();
        });
        e.append(s, p, btn);
      }
      box.appendChild(e);
      return;
    }

    list.forEach((r) => {
      const el = document.createElement("div");
      el.className = "flight " + (r._ok ? "ok" : "over");

      const d = document.createElement("div"); d.className = "f-date";
      d.textContent = md(r.dep_date);
      const wd = document.createElement("small");
      wd.textContent = r.dep_wd;
      if (["금","토","일"].includes(r.dep_wd)) wd.className = "we";
      d.appendChild(wd);

      const rt = document.createElement("div"); rt.className = "f-route";
      rt.textContent = `${r.dep_label} → ${r.arr_label}`;
      const fl = document.createElement("small"); fl.className = "f-flights";
      fl.textContent = (r.out_flight || r.in_flight) ? `가는 편 ${r.out_flight || "-"} · 오는 편 ${r.in_flight || "-"}` : "편명 없음 (다시 검색하면 채워져요)";
      rt.appendChild(fl);

      const st = document.createElement("div"); st.className = "f-stay";
      const b = document.createElement("b"); b.textContent = `${r.nights}박${r.nights + 1}일`;
      st.append(b, ` ${md(r.ret_date)}(${r.ret_wd}) 귀국`);

      const pr = document.createElement("div"); pr.className = "f-price r";
      pr.textContent = r.price.toLocaleString("ko-KR");
      const sm = document.createElement("small"); sm.textContent = "원"; pr.appendChild(sm);

      const a = document.createElement("button"); a.type = "button"; a.className = "f-open";
      a.textContent = "동영상 만들기"; a.style.cursor = "pointer"; a.addEventListener("click", () => makeShort(r));

      el.append(d, rt, st, pr, a);
      box.appendChild(el);
    });
  }

  function downloadCsv() {
    const { all } = visibleRows();
    const list = ($("only-ok").checked ? all.filter((r) => r._ok) : all).sort((a, b) => a.price - b.price);
    const head = ["출발공항","도착공항","숙박","출발일","귀국일","가는 편명","오는 편명","주말/평일","가격(성인1인)","네이버항공권 링크"];
    const q = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const lines = [head.map(q).join(",")].concat(list.map((r) => [
      r.dep_label, r.arr_label, `${r.nights}박${r.nights + 1}일`,
      `${r.dep_date} (${r.dep_wd})`, `${r.ret_date} (${r.ret_wd})`, r.out_flight || "", r.in_flight || "",
      r.weekend ? "주말" : "평일", r.price, r.link,
    ].map(q).join(",")));
    const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "naver_flights_japan_results.csv";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  /* ---------- 서버 통신 ---------- */
  async function api(path, body) {
    const opt = body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    };
    const res = await fetch(path, opt);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
    return data;
  }
  async function loadResults() {
    try { rows = (await api("/api/results")).rows; renderBoard(); } catch {}
  }

  function fmtDur(sec) {
    if (sec < 60) return `${sec}초`;
    const m = Math.floor(sec / 60);
    return m < 60 ? `${m}분` : `${Math.floor(m / 60)}시간 ${m % 60}분`;
  }

  async function poll() {
    let s;
    try { s = await api(`/api/status?since=${logNext}`); } catch { return schedule(3000); }
    logNext = s.next;
    if (s.lines.length) {
      const box = $("logbox");
      const stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 20;
      box.textContent += s.lines.join("\n") + "\n";
      if (stick) box.scrollTop = box.scrollHeight;
    }
    const msg = $("status-msg"), meta = $("status-meta"), bar = $("bar"), fill = $("bar-fill");
    const notice = $("notice");
    notice.hidden = true;

    if (s.running) {
      const pct = s.total ? Math.min(100, Math.round((s.done / s.total) * 100)) : 0;
      bar.hidden = false; fill.style.width = pct + "%";
      msg.textContent = s.total ? `검색 중이에요 (${s.done}/${s.total}건)` : "네이버에 연결하는 중이에요";
      let eta = "";
      if (s.done >= 3 && s.total > s.done) eta = ` · 남은 시간 약 ${fmtDur(Math.round((s.elapsed / s.done) * (s.total - s.done)))}`;
      meta.textContent = `경과 ${fmtDur(s.elapsed)}${eta}`;
      setRunning(true);
      loadResults();
      wasRunning = true;
      return schedule(2000);
    }
    setRunning(false);
    if (wasRunning || s.returncode !== null) {
      const ok = s.returncode === 0;
      bar.hidden = true;
      if (s.stopped) { msg.textContent = "검색을 중지했어요. 같은 조건으로 다시 시작하면 이어서 검색해요."; }
      else if (ok) { msg.textContent = "검색이 끝났어요."; }
      else { msg.textContent = "검색이 중간에 멈췄어요."; }
      if (s.db === "ok") msg.textContent += " DB에 자동 저장했어요.";
      else if (s.db === "fail") msg.textContent += " DB 자동 저장은 실패했어요(다음 검색 때 다시 올려요).";
      meta.textContent = s.elapsed ? `걸린 시간 ${fmtDur(s.elapsed)}` : "";
      if (s.hint === "ssl") {
        notice.hidden = false; notice.textContent = "인증서 검증에 실패했어요. 고급 설정에서 'SSL 인증서 검증 끄기'를 켜고 다시 시작하세요. ";
        const b = document.createElement("button"); b.type = "button"; b.textContent = "켜고 다시 시작";
        b.addEventListener("click", () => { $("insecure-ssl").checked = true; persist(); startSearch(); });
        notice.appendChild(b);
      } else if (!ok && !s.stopped) {
        notice.hidden = false; notice.textContent = "자세한 원인은 '진행 로그 보기'에서 확인할 수 있어요.";
      }
      if (wasRunning) loadResults();
      wasRunning = false;
    }
  }
  function schedule(ms) { clearTimeout(pollTimer); pollTimer = setTimeout(poll, ms); }

  function setRunning(on) {
    $("go").disabled = on;
    $("go").textContent = on ? "검색 중..." : "검색 시작";
    $("stop").hidden = !on;
  }

  async function startSearch() {
    const f = currentForm();
    $("form-error").textContent = "";
    try {
      await api("/api/start", f);
    } catch (e) { $("form-error").textContent = e.message; return; }
    persist();
    logNext = 0; $("logbox").textContent = "";
    wasRunning = true; setRunning(true);
    $("status-msg").textContent = "네이버에 연결하는 중이에요";
    $("bar").hidden = false; $("bar-fill").style.width = "0%";
    schedule(800);
  }

  /* ---------- 입력 이벤트 ---------- */
  function onMoneyChange() {
    $("weekend-read").textContent = manwon(Number($("weekend-max").value));
    $("weekday-read").textContent = manwon(Number($("weekday-max").value));
    persist(); renderBoard();
  }
  function onChipChange() { persist(); renderBoard(); }

  async function init() {
    cfg = await api("/api/config");
    const saved = store.get("flightui.form") || {};
    const d = Object.assign({}, cfg.defaults, saved);

    makeChips($("chips-dep"), Object.entries(cfg.domestic), d.airports, onChipChange);
    makeChips($("chips-arr"), Object.entries(cfg.japan), d.destinations, onChipChange);
    makeChips($("chips-nights"), [1,2,3,4,5].map((n) => [String(n), `${n}박${n + 1}일`]), d.nights.map(String), onChipChange);

    $("weekend-max").value = d.weekend_max; $("weekday-max").value = d.weekday_max;
    $("days-ahead").value = d.days_ahead; $("days").value = d.days; $("workers").value = d.workers;
    $("insecure-ssl").checked = !!d.insecure_ssl; $("refresh").checked = !!d.refresh;
    onMoneyChange();

    ["weekend-max", "weekday-max"].forEach((id) => $(id).addEventListener("input", onMoneyChange));
    ["days-ahead", "days", "workers", "insecure-ssl", "refresh"].forEach((id) => $(id).addEventListener("change", persist));
    $("only-ok").addEventListener("change", renderBoard);
    $("sort").addEventListener("change", renderBoard);
    $("csv").addEventListener("click", downloadCsv);
    $("form").addEventListener("submit", (e) => { e.preventDefault(); startSearch(); });
    $("stop").addEventListener("click", async () => { try { await api("/api/stop", {}); } catch {} schedule(300); });

    await loadResults();
    poll();
  }
  // ===== 쇼츠 영상 (Canvas 녹화 + 나레이션 + 배경음) =====
  const SHORTS = (() => {
    const W = 1080, H = 1920, FPS = 30, BASE = 1700;
    const FONT = '"Malgun Gothic","Apple SD Gothic Neo","Noto Sans KR","Noto Sans CJK KR",sans-serif';
    const G1 = "#f8e3a3", G2 = "#c99a3d", NAVY = "#12163a";
    const clamp = (x) => Math.min(1, Math.max(0, x)), ease = (x) => 1 - Math.pow(1 - clamp(x), 3);
    const AIR = { MM: "피치항공", LJ: "진에어", ZE: "이스타항공", "7C": "제주항공", BX: "에어부산", TW: "티웨이항공", RS: "에어서울", OZ: "아시아나항공", KE: "대한항공", RF: "에어로케이", JL: "일본항공", NH: "ANA", GK: "젯스타재팬", BC: "스카이마크" };
    const LM = { KIX: "castle+tower", NGO: "castle", OKA: "castle", FUK: "tower", NRT: "tower" };
    const STARS = Array.from({ length: 90 }, (_, i) => ({ x: (i * 197) % W, y: (i * 89) % 1250, r: 1 + (i % 3) * 0.7, p: i * 1.7 }));

    function T(c, t, x, y, size, fill, o = {}) {
      c.save(); c.globalAlpha *= o.a ?? 1; c.font = `${o.w || 800} ${size}px ${FONT}`;
      c.fillStyle = fill; c.textAlign = o.al || "center"; c.textBaseline = "middle";
      if (o.sh) { c.shadowColor = o.sh; c.shadowBlur = 30; }
      c.fillText(t, x, y + (o.dy || 0)); c.restore();
    }
    const gold = (c, y, s) => { const g = c.createLinearGradient(0, y - s / 2, 0, y + s / 2); g.addColorStop(0, G1); g.addColorStop(1, G2); return g; };
    function rr(c, x, y, w, h, r, fill, stroke, sh) {
      c.save(); c.beginPath(); c.roundRect(x, y, w, h, r);
      if (fill) { if (sh) { c.shadowColor = "#0009"; c.shadowBlur = 40; c.shadowOffsetY = 12; } c.fillStyle = fill; c.fill(); }
      if (stroke) { c.shadowColor = "transparent"; c.strokeStyle = stroke; c.lineWidth = 2.5; c.stroke(); }
      c.restore();
    }
    function priceLine(c, str, y, size, o) {
      c.save(); c.globalAlpha *= o.a; c.font = `900 ${size}px ${FONT}`;
      const w1 = c.measureText(str).width; c.font = `900 ${size * 0.48}px ${FONT}`; const w2 = c.measureText("원").width;
      const x = W / 2 - (w1 + w2 + 10) / 2; c.textBaseline = "middle"; c.textAlign = "left"; c.fillStyle = gold(c, y, size);
      c.font = `900 ${size}px ${FONT}`; c.shadowColor = "#f6c76a88"; c.shadowBlur = 40; c.fillText(str, x, y + o.dy);
      c.font = `900 ${size * 0.48}px ${FONT}`; c.fillText("원", x + w1 + 10, y + size * 0.14 + o.dy); c.restore();
    }
    const notePill = (c, txt, y, a) => {
      c.save(); c.globalAlpha *= a; c.font = `600 32px ${FONT}`; const w = c.measureText(txt).width + 70; c.restore();
      c.save(); c.globalAlpha *= a; rr(c, W / 2 - w / 2, y - 36, w, 72, 36, "#0a0e2acc"); c.restore();
      T(c, txt, W / 2, y, 32, "#d9c9a0", { w: 600, a });
    };
    function card(c, y, label, value, a, dy) {
      c.save(); c.globalAlpha *= a; const g = c.createLinearGradient(0, y, 0, y + 190); g.addColorStop(0, "#fffaf0"); g.addColorStop(1, "#efe0bd");
      rr(c, 100, y + dy, 880, 190, 36, g, null, true); c.restore();
      T(c, label, 170, y + 95, 44, "#8a6a2c", { al: "left", a, dy, w: 700 }); T(c, value, 910, y + 95, 84, NAVY, { al: "right", a, dy, w: 900 });
    }

    function skyline(c, lm) {
      c.fillStyle = "#0b0d28";
      [[0, 90, 230], [90, 70, 140], [170, 110, 290], [260, 60, 170], [820, 70, 150], [900, 90, 250], [990, 90, 170]].forEach(([x, w, h]) => c.fillRect(x, BASE - h, w, h));
      if (lm.includes("castle")) {
        const cx = 540; c.save(); c.translate(cx, BASE); c.scale(0.58, 0.58); c.translate(-cx, -BASE); c.fillRect(cx - 200, BASE - 70, 400, 70); let y = BASE - 70;
        [[300, 80], [230, 70], [170, 62], [110, 56]].forEach(([w, h], i) => {
          c.fillRect(cx - w / 2, y - h, w, h);
          c.beginPath(); c.moveTo(cx - w / 2 - 50, y - h + 4); c.lineTo(cx - w / 2 + 14, y - h - 26); c.lineTo(cx + w / 2 - 14, y - h - 26); c.lineTo(cx + w / 2 + 50, y - h + 4); c.fill();
          c.save(); c.fillStyle = "#f6c76a"; for (let k = -2; k <= 2; k++) c.fillRect(cx + k * (w / 6) - 4, y - h + 22, 8, 14); c.restore();
          y -= h + 26;
        });
        c.save(); c.fillStyle = "#e9b84e"; c.fillRect(cx - 5, y - 40, 10, 44); c.restore(); c.restore();
      }
      if (lm.includes("tower")) {
        const cx = lm === "tower" ? 540 : 800, top = BASE - 520; c.save(); c.translate(cx, BASE); c.scale(0.58, 0.58); c.translate(-cx, -BASE);
        c.beginPath(); c.moveTo(cx - 48, BASE); c.lineTo(cx - 8, top + 110); c.lineTo(cx + 8, top + 110); c.lineTo(cx + 48, BASE); c.fill();
        c.beginPath(); c.ellipse(cx, top + 100, 60, 18, 0, 0, 7); c.fill(); c.fillRect(cx - 40, top + 40, 80, 60); c.fillRect(cx - 3, top - 40, 6, 90);
        c.save(); c.fillStyle = "#f6c76a"; c.fillRect(cx - 30, top + 60, 60, 8); c.restore(); c.restore();
      } else if (!lm.includes("castle")) {
        [[380, 90, 300], [470, 80, 380], [560, 100, 330], [660, 70, 270]].forEach(([x, w, h]) => c.fillRect(x, BASE - h, w, h));
      }
      c.save(); c.fillStyle = "#f6c76a66";
      for (let i = 0; i < 46; i++) { const x = (i * 97) % W, h = ((i * 53) % 190) + 24; if (x > 330 && x < 760 && lm.includes("castle")) continue; c.fillRect(x, BASE - h, 6, 9); } c.restore();
      const wg = c.createLinearGradient(0, BASE, 0, H); wg.addColorStop(0, "#1a1740"); wg.addColorStop(1, "#080a22"); c.fillStyle = wg; c.fillRect(0, BASE, W, H - BASE);
      c.save(); c.strokeStyle = "#f6c76a22"; c.lineWidth = 2; for (let i = 0; i < 9; i++) { c.beginPath(); c.moveTo(120 + i * 40, BASE + 30 + i * 18); c.lineTo(960 - i * 30, BASE + 30 + i * 18); c.stroke(); } c.restore();
    }
    function route(c, r, p, ts) {
      const x0 = 110, y0 = 1500, x1 = 970, cx = 540, cy = 1250;
      c.save(); c.setLineDash([2, 13]); c.strokeStyle = "#f8e3a3aa"; c.lineWidth = 3.5; c.beginPath(); c.moveTo(x0, y0); c.quadraticCurveTo(cx, cy, x1, y0); c.stroke(); c.restore();
      [[x0, r.dep], [x1, r.arr]].forEach(([x, code]) => { c.fillStyle = G1; c.beginPath(); c.arc(x, y0, 9, 0, 7); c.fill(); T(c, code, x, y0 + 52, 30, "#fff", { w: 700 }); });
      const u = 1 - p, px = u * u * x0 + 2 * u * p * cx + p * p * x1, py = u * u * y0 + 2 * u * p * cy + p * p * y0;
      const dx = 2 * u * (cx - x0) + 2 * p * (x1 - cx), dy = 2 * u * (cy - y0) + 2 * p * (y0 - cy);
      c.save(); c.translate(px, py); c.rotate(Math.atan2(dy, dx)); c.fillStyle = G1; c.shadowColor = "#f6c76a"; c.shadowBlur = 24; c.scale(1.05, 1.05);
      c.beginPath(); [[30, 0], [8, -6], [-6, -36], [-16, -36], [-10, -6], [-26, -4], [-30, -14], [-36, -14], [-32, 0], [-36, 14], [-30, 14], [-26, 4], [-10, 6], [-16, 36], [-6, 36], [8, 6]].forEach(([x, y], i) => i ? c.lineTo(x, y) : c.moveTo(x, y)); c.fill(); c.restore();
    }

    const SCENES = [
      (c, r, I, A, s) => {
        T(c, `${r.dn} ↔ ${r.an}`, W / 2, 700, 104, "#fff", A(0.1));
        const a = A(0.3).a; c.save(); c.globalAlpha *= a; c.fillStyle = G2; c.fillRect(340, 820, 170, 3); c.fillRect(570, 820, 170, 3);
        c.translate(540, 821); c.rotate(Math.PI / 4); c.fillRect(-8, -8, 16, 16); c.restore();
        T(c, "왕복 총액", W / 2, 885, 46, "#d9c18a", A(0.4));
        const shown = Math.round(r.price * (1 + (1 - ease((s - 0.4) / 1.1)) * 0.04) / 100) * 100;
        priceLine(c, shown.toLocaleString("ko-KR"), 1040, 190, A(0.6));
        notePill(c, `${I.scan} 기준 · 가격 변동 가능`, 1200, A(1.0).a);
        if (I.delta) T(c, I.delta.text, W / 2, 1295, 46, I.delta.up ? "#ff9a8a" : "#8be9aa", A(1.4));
      },
      (c, r, I, A) => {
        T(c, "언제 떠나요?", W / 2, 572, 74, "#fff", A(0.1));
        const a = A(0.3), b = A(0.6); card(c, 690, "가는 날", I.od, a.a, a.dy); card(c, 930, "오는 날", I.rd, b.a, b.dy);
        T(c, `${r.nights}박 ${r.nights + 1}일`, W / 2, 1290, 88, gold(c, 1290, 88), { ...A(1.0), sh: "#f6c76a66" });
      },
      (c, r, I, A) => {
        c.save(); c.font = `800 68px ${FONT}`; const w1 = c.measureText("예약 전 ").width, w2 = c.measureText("꼭 확인").width; c.restore();
        const x0 = W / 2 - (w1 + w2) / 2, t = A(0.1);
        T(c, "예약 전 ", x0, 520, 68, "#fff", { ...t, al: "left" }); T(c, "꼭 확인", x0 + w1, 520, 68, gold(c, 520, 68), { ...t, al: "left" });
        const k = A(0.3); c.save(); c.globalAlpha *= k.a; const g = c.createLinearGradient(0, 640, 0, 1280); g.addColorStop(0, "#fffaf0"); g.addColorStop(1, "#efe0bd");
        rr(c, 120, 640 + k.dy, 840, 640, 40, g, null, true); c.restore();
        const rows = [["인원 · 좌석", "성인 1명 · 일반석"], ["왕복 총액", I.price + "원"], [I.air ? "항공사" : "경로", I.air || "직항 왕복"]];
        rows.forEach(([l, v], i) => { const y = 640 + i * 213, q = A(0.6 + i * 0.25);
          T(c, l, W / 2, y + 62, 36, "#8a6a2c", { ...q, w: 700 }); T(c, v, W / 2, y + 138, v.length > 11 ? 54 : 66, NAVY, { ...q, w: 900 });
          if (i) { c.save(); c.globalAlpha *= q.a; c.fillStyle = "#c9a96144"; c.fillRect(180, y + k.dy, 720, 2); c.restore(); } });
      },
      (c, r, I, A, s) => {
        T(c, `${r.dn} ↔ ${r.an} · ${r.nights}박 ${r.nights + 1}일`, W / 2, 690, 62, "#fff", A(0.1));
        priceLine(c, I.price, 870, 160, A(0.3));
        const a = A(0.7), pulse = 18 + 14 * Math.sin(s * 5);
        c.save(); c.globalAlpha *= a.a; c.shadowColor = "#f6c76a"; c.shadowBlur = pulse; rr(c, 220, 1020 + a.dy, 640, 116, 58, gold(c, 1078, 116)); c.restore();
        T(c, "네이버 항공권에서 확인", W / 2, 1078, 48, NAVY, { ...a, w: 900 });
        notePill(c, `${I.scan} 기준 · 가격 변동 가능`, 1220, A(1.0).a);
      },
    ];

    function draw(c, r, I, t, durs) {
      const TOT = durs.reduce((a, b) => a + b, 0);
      const g = c.createLinearGradient(0, 0, 0, BASE); g.addColorStop(0, "#050818"); g.addColorStop(0.5, "#161b4d"); g.addColorStop(0.8, "#4a3070"); g.addColorStop(1, "#c8685a");
      c.fillStyle = g; c.fillRect(0, 0, W, H);
      STARS.forEach((s) => { c.fillStyle = `rgba(255,240,200,${0.35 + 0.35 * Math.sin(t * 2 + s.p)})`; c.beginPath(); c.arc(s.x, s.y, s.r, 0, 7); c.fill(); });
      skyline(c, LM[r.arr] || "city");
      c.fillStyle = gold(c, 0, 8); c.fillRect(0, 0, W * t / TOT, 9);
      rr(c, 14, 14, W - 28, H - 28, 44, null, "#f8e3a355");
      rr(c, 350, 118, 380, 76, 38, "#0a0e2acc", "#f8e3a3aa"); T(c, "✈ 항공권 특가 알림", W / 2, 156, 36, G1, { w: 700 });
      route(c, r, clamp(t / TOT), t);
      let i = 0, st = 0; while (i < durs.length - 1 && t >= st + durs[i]) { st += durs[i]; i++; }
      const s = t - st, last = i === durs.length - 1;
      c.save(); c.globalAlpha = last ? 1 : clamp((durs[i] - s) / 0.3);
      SCENES[i](c, r, I, (d) => { const p = ease((s - d) / 0.6); return { a: p, dy: (1 - p) * 60 }; }, s); c.restore();
    }

    const fmtScan = (iso) => { const m = /(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso || ""); return m ? `${+m[2]}. ${+m[3]}. ${m[4]}:${m[5]}` : "최근"; };
    const won = (n) => n.toLocaleString("ko-KR");
    const pSpeech = (n) => { const m = Math.floor(n / 10000), r = n % 10000; return (m ? m + "만" : "") + (r ? (m ? " " : "") + r : "") + "원"; };
    const dSpeech = (d, w) => { const [, m, dd] = d.split("-"); return `${+m}월 ${+dd}일 ${w}요일`; };
    const md = (d) => d.slice(5).replace("-", ".");
    function deltaFrom(rows, r) {
      const prev = (rows || []).find((x) => x.scanned_at < r.scanned_at && x.price !== r.price);
      if (!prev) return null; const d = r.price - prev.price;
      return { abs: Math.abs(d), up: d > 0, text: `지난 수집 대비 ${d < 0 ? "▼" : "▲"} ${won(Math.abs(d))}원` };
    }
    function airline(r) {
      const n = [r.out_flight, r.in_flight].map((f) => AIR[((f || "").match(/^[A-Z0-9]{2}/) || [])[0]]).filter(Boolean);
      return [...new Set(n)].join(" · ");
    }
    function bgm(a, dest, t0, total) {
      const g = a.createGain(); g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(0.045, t0 + 1.5);
      g.gain.setValueAtTime(0.045, t0 + total - 1.5); g.gain.linearRampToValueAtTime(0, t0 + total); g.connect(dest);
      [220, 261.63, 329.63, 392, 130.81].forEach((f) => { const o = a.createOscillator(), og = a.createGain(); o.type = "sine"; o.frequency.value = f; og.gain.value = 0.22; o.connect(og); og.connect(g); o.start(t0); o.stop(t0 + total + 0.1); });
    }

    let vUrl = null;
    async function make(row, hooks) {
      const g = (id) => document.getElementById(id), dlg = g("vd"), cv = g("vc"), st = g("vs"), vid = g("vv"), dl = g("vdl");
      if (vUrl) { URL.revokeObjectURL(vUrl); vUrl = null; }
      vid.hidden = true; dl.hidden = true; cv.hidden = false; vid.removeAttribute("src"); dlg.showModal();
      if (typeof MediaRecorder === "undefined" || !cv.captureStream) { st.textContent = "이 브라우저는 영상 녹화를 지원하지 않아요. Chrome/Edge를 사용하세요."; return; }
      let actx;
      try {
        if (hooks.before) { st.textContent = "유튜브 로그인 확인 중..."; await hooks.before; }
        st.textContent = "가격 이력 조회 중...";
        let delta = null; try { delta = deltaFrom(await hooks.history(row), row); } catch {}
        const I = { scan: fmtScan(row.scanned_at), price: won(row.price), od: `${md(row.dep_date)}(${row.dwk})`, rd: `${md(row.ret_date)}(${row.rwk})`, delta, air: airline(row) };
        const texts = [
          `${row.dn}에서 ${row.an}, 왕복 총액 ${pSpeech(row.price)}! ` + (delta && !delta.up ? `지난번보다 ${pSpeech(delta.abs)} 내린 가격이에요.` : row.ok ? "기준 이하 특가예요." : "지금 확인해 보세요."),
          `${dSpeech(row.dep_date, row.dwk)}에 출발해서, ${dSpeech(row.ret_date, row.rwk)}에 돌아와요. ${row.nights}박 ${row.nights + 1}일 일정이에요.`,
          "직항 일반석, 성인 한 명 기준 왕복 총액이에요. 예약 전에 가격과 일정을 꼭 확인하세요.",
          "지금 네이버 항공권에서 확인해 보세요.",
        ];
        st.textContent = "나레이션 만드는 중...";
        const AC = window.AudioContext || window.webkitAudioContext; actx = new AC(); await actx.resume();
        const clips = []; let ttsErr = "";
        for (const t of texts) { try { const ab = await hooks.tts(t); clips.push(ab ? await actx.decodeAudioData(ab) : null); } catch (e) { clips.push(null); ttsErr = ttsErr || e.message; } }
        const narr = clips.some(Boolean), MIN = [3.8, 3.8, 4.2, 3.2];
        const durs = texts.map((_, i) => Math.max(MIN[i], clips[i] ? clips[i].duration + 0.9 : MIN[i]));
        const TOT = durs.reduce((a, b) => a + b, 0);
        cv.width = W; cv.height = H; const c = cv.getContext("2d"); draw(c, row, I, 0, durs);
        const dest = actx.createMediaStreamDestination(), base = actx.currentTime + 0.2; let acc = 0;
        clips.forEach((b, i) => { if (b) { const s = actx.createBufferSource(); s.buffer = b; s.connect(dest); s.start(base + acc + 0.4); } acc += durs[i]; });
        bgm(actx, dest, base, TOT);
        const stream = new MediaStream([...cv.captureStream(FPS).getVideoTracks(), ...dest.stream.getAudioTracks()]);
        const mt = ["video/mp4;codecs=avc1.42E01E,mp4a.40.2", "video/mp4", "video/webm;codecs=vp9,opus", "video/webm"].find((m) => MediaRecorder.isTypeSupported(m));
        const rec = new MediaRecorder(stream, { mimeType: mt, videoBitsPerSecond: 6e6, audioBitsPerSecond: 128000 });
        const chunks = []; rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
        await new Promise((done) => {
          rec.onstop = done; rec.start(); const t0 = performance.now() + 200;
          (function loop() {
            const t = (performance.now() - t0) / 1000; draw(c, row, I, Math.max(0, Math.min(t, TOT - 0.001)), durs);
            st.textContent = `영상 녹화 중... ${Math.max(0, Math.min(TOT, t)).toFixed(0)}/${TOT.toFixed(0)}초 (창을 닫거나 탭을 전환하지 마세요)`;
            if (t < TOT + 0.3) requestAnimationFrame(loop); else rec.stop();
          })();
        });
        const ext = mt.startsWith("video/mp4") ? "mp4" : "webm";
        const blob = new Blob(chunks, { type: mt.split(";")[0] }); vUrl = URL.createObjectURL(blob);
        vid.src = vUrl; vid.hidden = false; cv.hidden = true; dl.href = vUrl; dl.hidden = false;
        dl.download = `shorts_${row.dep}-${row.arr}_${row.dep_date.replaceAll("-", "")}.${ext}`;
        st.textContent = `완성! (${ext.toUpperCase()}, ${TOT.toFixed(0)}초)` + (narr ? "" : " · 음성 없이 만들었어요: " + (ttsErr || "나레이션을 받지 못했어요"));
        if (hooks.done) hooks.done(blob);
      } catch (e) { st.textContent = "영상 생성 실패: " + e.message; }
      finally { try { actx && actx.close(); } catch {} }
    }
    document.getElementById("vclose").addEventListener("click", () => document.getElementById("vd").close());
    document.getElementById("vd").addEventListener("close", () => document.getElementById("vv").pause());
    return { make, _draw: draw, _I: (r) => ({ scan: fmtScan(r.scanned_at), price: won(r.price), od: `${md(r.dep_date)}(${r.dwk})`, rd: `${md(r.ret_date)}(${r.rwk})`, delta: { text: "지난 수집 대비 ▼ 3,000원", up: false }, air: airline(r) }) };
  })();

  // ===== 유튜브 쇼츠 업로드 (YouTube Data API v3, 브라우저에서 구글 로그인) =====
  // 클라이언트 ID는 비밀값이 아니라서 여기에 적어도 되지만, 비워 두면 영상 창의 "유튜브 설정"에 붙여 넣은 값을 씁니다.
  const YT_CLIENT_ID = "939562985224-a6mp3pp37f65dvfqndbvs55r075783va.apps.googleusercontent.com";
  const YT = (() => {
    const SCOPE = "https://www.googleapis.com/auth/youtube.upload";
    const g = (id) => document.getElementById(id);
    const ls = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
    const cid = () => (g("yt-cid").value || YT_CLIENT_ID).trim();
    let gis = null, client = null, clientFor = "", pending = null, token = null, cur = null;
    try { const t = JSON.parse(sessionStorage.getItem("yt_tok")); if (t && t.exp > Date.now()) token = t; } catch {}

    g("yt-cid").value = ls.get("yt_cid") || "";
    g("yt-auto").checked = ls.get("yt_auto") === "1";
    g("yt-priv").value = ls.get("yt_priv") || "private";
    g("yt-cid").addEventListener("change", () => { ls.set("yt_cid", g("yt-cid").value.trim()); client = null; loadGis(); });
    g("yt-auto").addEventListener("change", () => { ls.set("yt_auto", g("yt-auto").checked ? "1" : "0"); loadGis(); });
    g("yt-priv").addEventListener("change", () => ls.set("yt_priv", g("yt-priv").value));
    const msg = (t, html) => { const m = g("yt-msg"); if (html) m.innerHTML = t; else m.textContent = t; };

    function loadGis() {
      if (!cid()) return Promise.reject(new Error("유튜브 설정에 OAuth 클라이언트 ID를 먼저 넣어 주세요."));
      if (window.google && google.accounts && google.accounts.oauth2) return Promise.resolve();
      return gis || (gis = new Promise((ok, no) => {
        const s = document.createElement("script"); s.src = "https://accounts.google.com/gsi/client"; s.async = true;
        s.onload = ok; s.onerror = () => { gis = null; no(new Error("구글 로그인 스크립트를 불러오지 못했어요.")); };
        document.head.append(s);
      }));
    }
    // 팝업 차단을 피하려면 버튼을 누른 그 순간(사용자 동작 안)에 호출돼야 해요.
    function getToken() {
      if (token && token.exp > Date.now() + 60000) return Promise.resolve(token.t);
      if (!(window.google && google.accounts && google.accounts.oauth2)) {
        return loadGis().then(() => Promise.reject(new Error("구글 로그인을 준비했어요. 한 번 더 눌러 주세요.")));
      }
      if (!client || clientFor !== cid()) {
        clientFor = cid();
        client = google.accounts.oauth2.initTokenClient({
          client_id: clientFor, scope: SCOPE,
          callback: (r) => {
            const p = pending; pending = null; if (!p) return;
            if (r.error || !r.access_token) return p.no(new Error("구글 로그인 실패: " + (r.error_description || r.error || "토큰 없음")));
            if (!google.accounts.oauth2.hasGrantedAllScopes(r, SCOPE)) return p.no(new Error("유튜브 업로드 권한에 체크해 주세요."));
            token = { t: r.access_token, exp: Date.now() + (Number(r.expires_in) || 3600) * 1000 };
            try { sessionStorage.setItem("yt_tok", JSON.stringify(token)); } catch {}
            p.ok(token.t);
          },
          error_callback: (e) => { const p = pending; pending = null; p && p.no(new Error(e && e.type === "popup_closed" ? "구글 로그인 창이 닫혔어요." : "구글 로그인 창을 열지 못했어요 (팝업 차단 확인).")); },
        });
      }
      return new Promise((ok, no) => { pending = { ok, no }; client.requestAccessToken({ prompt: "" }); });
    }

    function meta(r) {
      const price = r.price.toLocaleString("ko-KR"), md = (d) => d.slice(5).replace("-", "/");
      let title = `${r.dn}→${r.an} 왕복 ${price}원 ✈ ${md(r.dep_date)}~${md(r.ret_date)} ${r.nights}박${r.nights + 1}일 #Shorts`;
      if (title.length > 100) title = title.slice(0, 100);
      const a = r.dep_date.replaceAll("-", ""), b = r.ret_date.replaceAll("-", "");
      const link = `https://flight.naver.com/flights/international/${r.dep}:airport-${r.arr}:airport-${a}/${r.arr}:airport-${r.dep}:airport-${b}?adult=1&isDirect=true&fareType=Y`;
      const description = [
        `${r.dn}(${r.dep}) ↔ ${r.an}(${r.arr}) 직항 왕복 ${price}원`,
        `가는 날 ${r.dep_date}(${r.dwk}) · 오는 날 ${r.ret_date}(${r.rwk}) · ${r.nights}박 ${r.nights + 1}일`,
        `성인 1명 · 일반석 · 왕복 총액 기준. 가격은 수집 시점 기준이며 바뀔 수 있어요.`,
        "", "네이버 항공권에서 확인: " + link, "", "#Shorts #일본여행 #항공권특가 #" + r.an + "여행",
      ].join("\n");
      return { snippet: { title, description, tags: ["일본여행", "항공권", "특가", r.dn, r.an, "Shorts"], categoryId: "19", defaultLanguage: "ko", defaultAudioLanguage: "ko" },
        status: { privacyStatus: g("yt-priv").value, selfDeclaredMadeForKids: false } };
    }

    function upload(tok, blob, r) {
      return new Promise((ok, no) => {
        const x = new XMLHttpRequest();
        x.open("POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status");
        x.setRequestHeader("Authorization", "Bearer " + tok);
        x.setRequestHeader("Content-Type", "application/json; charset=UTF-8");
        x.setRequestHeader("X-Upload-Content-Type", blob.type || "video/webm");
        x.setRequestHeader("X-Upload-Content-Length", String(blob.size));
        x.onerror = () => no(new Error("네트워크 오류"));
        x.onload = () => {
          const loc = x.getResponseHeader("Location");
          if (x.status !== 200 || !loc) return no(apiErr(x));
          const y = new XMLHttpRequest(); y.open("PUT", loc);
          y.setRequestHeader("Authorization", "Bearer " + tok);
          y.setRequestHeader("Content-Type", blob.type || "video/webm");
          y.upload.onprogress = (e) => e.lengthComputable && msg(`유튜브에 올리는 중... ${Math.round(e.loaded / e.total * 100)}%`);
          y.onerror = () => no(new Error("업로드 중 네트워크 오류"));
          y.onload = () => { if (y.status === 200 || y.status === 201) { try { return ok(JSON.parse(y.responseText)); } catch {} } no(apiErr(y)); };
          y.send(blob);
        };
        x.send(JSON.stringify(meta(r)));
      });
    }
    function apiErr(x) {
      let m = "", why = "";
      try { const e = JSON.parse(x.responseText).error; m = e.message; why = (e.errors && e.errors[0] && e.errors[0].reason) || ""; } catch {}
      if (x.status === 401) { token = null; try { sessionStorage.removeItem("yt_tok"); } catch {} return new Error("구글 로그인이 만료됐어요. 업로드 버튼을 다시 눌러 주세요."); }
      if (why === "quotaExceeded") return new Error("오늘 유튜브 API 할당량을 다 썼어요. 내일 다시 시도해 주세요.");
      if (why === "youtubeSignupRequired") return new Error("이 구글 계정에 유튜브 채널이 없어요. 유튜브에서 채널을 먼저 만들어 주세요.");
      return new Error(`업로드 실패 (${x.status}) ${m}`);
    }

    async function send(tokP) {
      if (!cur || !cur.blob) return;
      const b = g("yt-up"); b.disabled = true;
      try {
        msg("구글 로그인 확인 중...");
        const tok = await tokP;
        msg("유튜브에 올리는 중... 0%");
        const v = await upload(tok, cur.blob, cur.row);
        const url = "https://youtube.com/shorts/" + encodeURIComponent(v.id);
        const priv = { private: "비공개", unlisted: "일부 공개", public: "공개" }[(v.status && v.status.privacyStatus) || g("yt-priv").value] || "";
        msg(`✅ 업로드 완료 (${priv}) · <a href="${url}" target="_blank" rel="noopener">${url}</a>`, true);
        cur.done = true; b.hidden = true;
      } catch (e) { msg("⚠ " + e.message); b.hidden = false; }
      finally { b.disabled = false; }
    }
    g("yt-up").addEventListener("click", () => { let p; try { p = getToken(); } catch (e) { p = Promise.reject(e); } send(p); });
    if (cid() && g("yt-auto").checked) loadGis().catch(() => {});

    return {
      // "동영상 만들기"를 누른 순간 호출: 자동 업로드가 켜져 있으면 녹화 전에 로그인을 끝내 둬요(녹화 중 화면 전환 방지).
      start(row) {
        cur = { row }; g("yt-up").hidden = true; msg("");
        if (!g("yt-auto").checked) return null;
        let p; try { p = getToken(); } catch (e) { p = Promise.reject(e); }
        cur.tok = p; p.catch(() => {});
        return p.then(() => {}, (e) => { msg("⚠ 자동 업로드 준비 실패: " + e.message + " (영상이 완성되면 업로드 버튼으로 올릴 수 있어요)"); cur.tok = null; });
      },
      finished(blob) {
        if (!cur) return; cur.blob = blob;
        if (cur.tok) send(cur.tok); else g("yt-up").hidden = false;
      },
    };
  })();
  function ytMake(row, hooks) { return SHORTS.make(row, { ...hooks, before: YT.start(row), done: (b) => YT.finished(b) }); }

  const makeShort = (r) => ytMake(
    { dep: r.dep, arr: r.arr, dn: r.dep_label.split("(")[0], an: r.arr_label.split("(")[0], nights: r.nights, dep_date: r.dep_date, ret_date: r.ret_date,
      dwk: r.dep_wd, rwk: r.ret_wd, price: r.price, out_flight: r.out_flight, in_flight: r.in_flight, scanned_at: r.scanned_at, ok: r._ok },
    {
      history: async () => { const q = new URLSearchParams({ dep: r.dep, arr: r.arr, nights: r.nights, dep_date: r.dep_date });
        return (await (await fetch("/api/history?" + q)).json()).rows; },
      tts: async (text) => {
        let res;
        try { res = await fetch("/api/tts" + "?text=" + encodeURIComponent(text)); }
        catch { throw new Error("나레이션 서버에 연결할 수 없어요. start_flight_ui.bat 으로 로컬 서버를 켜 주세요."); }
        if (!res.ok) { let m = ""; try { m = (await res.json()).error; } catch {} throw new Error(m || "나레이션 서버 오류 " + res.status); }
        return res.arrayBuffer();
      },
    });

  init().catch((e) => { $("status-msg").textContent = "화면을 불러오지 못했어요: " + e.message; });
})();
</script>
</body>
</html>
'''


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    url = f"http://localhost:{PORT}"  # 구글 로그인(유튜브 업로드)은 localhost 주소에서만 허용돼요
    print(f"일본 항공권 검색 화면: {url}  (끝내려면 이 창에서 Ctrl+C)")
    if not os.environ.get("FLIGHT_UI_NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n종료합니다.")
        RUNNER.stop()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
