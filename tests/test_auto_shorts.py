# -*- coding: utf-8 -*-
"""
쇼츠 자동 만들기·업로드(auto_shorts.py) 테스트. 네트워크와 진짜 크롬 없이 돕니다.

실행 (저장소 폴더에서):
    python -m unittest discover -s tests -v
"""

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import auto_shorts as au  # noqa: E402
import daily_search as ds  # noqa: E402
import flight_settings  # noqa: E402
import flight_ui  # noqa: E402
import instagram_upload as ig  # noqa: E402

TODAY = date(2026, 12, 17)
DAY = date(2027, 1, 16)  # 토요일
direction_of = flight_ui.search.direction_of


def entry(price, scanned="2026-12-17T05:40:00", partial=False, out="7C1301", inn="7C1302"):
    e = {"price": price, "out_flight": out, "in_flight": inn, "scanned_at": scanned}
    if partial:
        e["partial"] = True
    return e


PROGRESS = {
    "ICN|KIX|3|2027-01-16": entry(198000),
    "ICN|FUK|2|2027-01-16": entry(150000, partial=True),   # 더 싸지만 끝까지 받지 못한 값
    "GMP|NRT|2|2027-01-16": entry(170000),
    "PUS|FUK|3|2027-01-16": entry(90000, scanned="2026-12-10T05:40:00"),  # 오늘 검색한 게 아님
    "ICN|KIX|3|2027-01-10": entry(120000, scanned="2026-12-11T05:40:00"),  # 다른 날짜
    "ICN|KIX|3|2027-01-11": entry(260000), "ICN|KIX|3|2027-01-12": entry(250000), "ICN|KIX|3|2027-01-13": entry(240000),
    "FUK|ICN|2|2027-01-16": entry(190000, out="LJ222", inn="LJ221"),
    "KIX|PUS|3|2027-01-16": entry(230000),
    "FUK|GMP|2|2027-01-16": {"price": None, "scanned_at": "2026-12-17T05:40:00"},  # 결과 없음
}


class PickTests(unittest.TestCase):
    def test_cheapest_per_direction_from_today(self):
        rows = au.fare_rows(PROGRESS)
        picks = au.pick_fares(rows, DAY, TODAY, direction_of)
        self.assertEqual((picks["kr"]["dep"], picks["kr"]["arr"], picks["kr"]["price"]), ("GMP", "NRT", 170000))
        self.assertEqual((picks["jp"]["dep"], picks["jp"]["arr"], picks["jp"]["price"]), ("FUK", "ICN", 190000))

    def test_partial_only_when_nothing_else(self):
        rows = au.fare_rows({"ICN|FUK|2|2027-01-16": entry(150000, partial=True)})
        self.assertEqual(au.pick_fares(rows, DAY, TODAY, direction_of)["kr"]["price"], 150000)

    def test_missing_direction(self):
        rows = au.fare_rows({"ICN|KIX|3|2027-01-16": entry(198000)})
        picks = au.pick_fares(rows, DAY, TODAY, direction_of)
        self.assertIsNone(picks["jp"])
        self.assertEqual(list(au.pick_fares(rows, DAY, TODAY, direction_of, ["kr"])), ["kr"])

    def test_made_before_counts_same_city(self):
        ups = [{"arr": "KIX"}, {"arr": "NRT"}, {"arr": "HND"}, {"arr": "KIX"}, {"arr": "GMP"}]
        self.assertEqual([au.made_before(ups, a) for a in ("KIX", "HND", "ICN", "FUK")], [2, 2, 1, 0])

    def test_video_row_like_pc_screen(self):
        rows = au.fare_rows(PROGRESS)
        r = next(x for x in rows if x["dep"] == "ICN" and x["arr"] == "KIX" and x["dep_date"] == DAY)
        v = au.video_row(r, rows, TODAY, flight_ui.search.airport_label, 200000, 150000)
        self.assertEqual(v["dn"], "인천")
        self.assertEqual(v["an"], "오사카")
        self.assertEqual((v["dep_date"], v["ret_date"], v["dwk"], v["rwk"]), ("2027-01-16", "2027-01-19", "토", "화"))
        self.assertTrue(v["ok"])  # 주말 20만 원 이하
        self.assertEqual([(x["dep_date"], x["price"]) for x in sorted(v["peers"], key=lambda x: x["dep_date"])],
                         [("2027-01-10", 120000), ("2027-01-11", 260000), ("2027-01-12", 250000), ("2027-01-13", 240000)])
        self.assertEqual(set(v["peers"][0]), {"dep", "arr", "nights", "dep_date", "price", "scanned_at"})  # peersOf 가 쓰는 칸
        self.assertEqual(au.describe(v), "인천→오사카 3박4일 1/16(토) 출발 198,000원")
        v2 = au.video_row(r, rows, TODAY, flight_ui.search.airport_label, 150000, 150000)
        self.assertFalse(v2["ok"])

    def test_state_once_a_day(self):
        s = au.mark_done({}, TODAY, "kr", {"id": "abc"})
        self.assertEqual(au.done_today(s, TODAY, "kr"), {"id": "abc"})
        self.assertIsNone(au.done_today(s, TODAY, "jp"))
        self.assertIsNone(au.done_today(s, date(2026, 12, 18), "kr"))
        s2 = au.mark_done(s, date(2026, 12, 18), "jp", {"id": "x"})
        self.assertEqual(s2, {"date": "2026-12-18", "done": {"jp": {"id": "x"}}, "made": {"jp": [{"id": "x"}]}})


class BrowserTests(unittest.TestCase):
    def test_headless_args(self):
        a = au.browser_args("chrome.exe", "http://127.0.0.1:1/auto", "/tmp/p")
        self.assertEqual(a[0], "chrome.exe")
        self.assertEqual(a[-1], "http://127.0.0.1:1/auto")
        self.assertIn("--headless=new", a)
        self.assertIn("--autoplay-policy=no-user-gesture-required", a)
        self.assertIn("--user-data-dir=/tmp/p", a)

    def test_find_browser_uses_setting_first(self):
        with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as f:
            path = f.name
        self.addCleanup(os.unlink, path)
        self.assertEqual(au.find_browser(path), path)
        with mock.patch.object(au.shutil, "which", lambda n: None), mock.patch.object(au, "IS_WINDOWS", False):
            self.assertEqual(au.find_browser("/no/such/chrome"), "")


FAKE_BROWSER = r'''#!/usr/bin/env python3
# 가짜 크롬: 화면(auto.js)이 하는 일처럼 job 을 받아 영상·표지·결과를 서버로 보낸다.
import json, os, sys, urllib.request
url = sys.argv[-1]
base = url.rsplit("/", 1)[0]
html = urllib.request.urlopen(url).read().decode("utf-8")
assert "/shorts.js" in html and "/auto.js" in html
job = json.loads(urllib.request.urlopen(base + "/auto/job").read())
mode = os.environ.get("FAKE_MODE", "ok")
def post(path, data, ctype):
    urllib.request.urlopen(urllib.request.Request(base + path, data=data, headers={"Content-Type": ctype}, method="POST"))
if mode == "hang":
    import time; time.sleep(30)
elif mode == "fail":
    post("/auto/done", json.dumps({"ok": False, "error": "영상 생성 실패: 테스트"}).encode(), "application/json")
else:
    post("/auto/video", b"VIDEO-" + job["row"]["dep"].encode(), "video/mp4")
    post("/auto/cover", b"JPEG", "image/jpeg")
    post("/auto/done", json.dumps({"ok": True, "type": "video/mp4", "silent": False, "missing": 0, "status": "완성!",
                                   "meta": {"snippet": {"title": job["row"]["an"] + " " + job["voice"]},
                                            "status": {"privacyStatus": job["privacy"]}}}).encode(), "application/json")
'''


@unittest.skipIf(os.name == "nt", "가짜 크롬 스크립트는 리눅스·맥에서만")
class RenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake = self.tmp / "fake_chrome"
        self.fake.write_text(FAKE_BROWSER.replace("/usr/bin/env python3", sys.executable, 1), encoding="utf-8")
        self.fake.chmod(0o755)
        self.srv = au.start_server(au.make_handler(flight_ui.Handler))
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.row = {"dep": "ICN", "an": "오사카"}

    def test_makes_video_through_page(self):
        res = au.render(self.srv, str(self.fake), self.row, "edge:ko-KR-InJoonNeural", "public", timeout=30)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["video"], b"VIDEO-ICN")
        self.assertEqual(res["cover"], b"JPEG")
        self.assertEqual(res["meta"]["snippet"]["title"], "오사카 edge:ko-KR-InJoonNeural")
        self.assertEqual(res["meta"]["status"]["privacyStatus"], "public")
        # 두 번째 영상도 같은 서버로 (전 영상이 섞이지 않게)
        res2 = au.render(self.srv, str(self.fake), {"dep": "FUK", "an": "ソウル"}, "", "public", timeout=30)
        self.assertEqual(res2["video"], b"VIDEO-FUK")

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg 가 없어서 건너뜀")
    def test_encoder_joins_frames_and_sound(self):
        """GitHub 서버에서 한 장씩 받은 그림과 소리를 묶어 MP4 로 돌려준다."""
        ff = shutil.which("ffmpeg")
        jpg = subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64", "-frames:v", "1", "-f", "mjpeg", "-"], capture_output=True).stdout
        wav = subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "sine=d=1", "-f", "wav", "-"], capture_output=True).stdout
        self.srv.encoder = au.Encoder(ff)
        base = f"http://127.0.0.1:{self.srv.server_port}/auto/"
        post = lambda path, data: urllib.request.urlopen(urllib.request.Request(base + path, data=data, method="POST")).read()
        post("audio", wav)
        for _ in range(30):
            post("frame", jpg)
        self.assertEqual(post("encode", b"")[4:8], b"ftyp")
        self.assertIsNone(self.srv.encoder.dir)  # 임시 폴더를 지웠는지

    def test_page_failure_and_timeout(self):
        with mock.patch.dict(os.environ, {"FAKE_MODE": "fail"}):
            res = au.render(self.srv, str(self.fake), self.row, "", "public", timeout=30)
        self.assertEqual(res, {"ok": False, "error": "영상 생성 실패: 테스트"})
        with mock.patch.dict(os.environ, {"FAKE_MODE": "hang"}):
            res = au.render(self.srv, str(self.fake), self.row, "", "public", timeout=2)
        self.assertFalse(res["ok"])
        self.assertIn("완성되지 않았어요", res["error"])

    def test_server_serves_tools_but_not_search(self):
        base = f"http://127.0.0.1:{self.srv.server_port}"
        for path in ("/shorts.js", "/board.js", "/auto.js"):
            with urllib.request.urlopen(base + path) as r:
                self.assertEqual(r.status, 200)
        req = urllib.request.Request(base + "/api/start", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        self.assertEqual(e.exception.code, 404)
        req = urllib.request.Request(base + "/auto/job", headers={"Host": "evil.example"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        self.assertEqual(e.exception.code, 403)


class OAuthTests(unittest.TestCase):
    def test_auth_url_and_pkce(self):
        v, c = au.pkce_pair()
        self.assertEqual(c, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).decode().rstrip("="))
        q = urllib.parse.parse_qs(urllib.parse.urlparse(au.auth_url("cid", "http://127.0.0.1:5/", "st", c)).query)
        self.assertEqual(q["access_type"], ["offline"])
        self.assertIn("consent", q["prompt"][0])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertIn("https://www.googleapis.com/auth/youtube.upload", q["scope"][0])
        self.assertEqual(q["redirect_uri"], ["http://127.0.0.1:5/"])

    def test_read_client(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        p = tmp / "c.json"
        p.write_text(json.dumps({"installed": {"client_id": "a", "client_secret": "b"}}), encoding="utf-8")
        self.assertEqual(au.read_client(p), {"client_id": "a", "client_secret": "b", "kind": "installed"})
        p.write_text(json.dumps({"web": {"client_id": "a", "client_secret": "b"}}), encoding="utf-8")
        self.assertEqual(au.read_client(p)["kind"], "web")
        p.write_text("{}", encoding="utf-8")
        self.assertEqual(au.read_client(p), {})
        self.assertEqual(au.read_client(tmp / "none.json"), {})

    def test_redirect_catches_code(self):
        redirect, get = au.wait_for_code("st", timeout=10)
        import threading
        out = {}
        t = threading.Thread(target=lambda: out.update(r=get()))
        t.start()
        urllib.request.urlopen(redirect + "?state=st&code=CODE123").read()
        t.join(10)
        self.assertEqual(out["r"], ("CODE123", ""))

    def test_expired_login_message(self):
        s = FakeSession([Resp(400, {"error": "invalid_grant"})])
        with self.assertRaises(RuntimeError) as e:
            au.access_token(s, {"client_id": "a", "client_secret": "b", "refresh_token": "r"})
        self.assertIn("youtube_setup.bat", str(e.exception))


class Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSession:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def _next(self, method, url, **kw):
        self.calls.append((method, url, kw))
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def post(self, url, **kw):
        return self._next("POST", url, **kw)

    def put(self, url, **kw):
        return self._next("PUT", url, **kw)

    def get(self, url, **kw):
        return self._next("GET", url, **kw)


class SetupTests(unittest.TestCase):
    """--setup: 언어별로 다른 파일에 저장하고, 일본어를 한국어와 같은 채널로 고르면 저장하지 않아요."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patches = [
            mock.patch.object(au, "TOKEN_FILE", self.tmp / "youtube_token.json"),
            mock.patch.object(au, "TOKEN_FILE_JP", self.tmp / "youtube_token_jp.json"),
            mock.patch.object(au, "read_client", lambda path=None: {"client_id": "c", "client_secret": "s", "kind": "installed"}),
            mock.patch.object(au, "wait_for_code", lambda state, timeout=300: ("http://127.0.0.1:1/", lambda: ("CODE", ""))),
            mock.patch.object(au.webbrowser, "open", lambda url: True),
            mock.patch("builtins.print", lambda *a, **k: None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def session(self, ch_id, title):
        tok = Resp(200, {"access_token": "AT", "refresh_token": "R-" + ch_id, "scope": " ".join(au.SCOPES)})
        return FakeSession([tok, Resp(200, {"items": [{"id": ch_id, "snippet": {"title": title}}]})])

    def test_japanese_channel_saved_separately(self):
        self.assertEqual(au.setup(self.session("UCkr", "항아리")), 0)
        self.assertEqual(au.setup(self.session("UCjp", "格安"), direction="jp"), 0)
        kr, jp = au.load_json(au.TOKEN_FILE, {}), au.load_json(au.TOKEN_FILE_JP, {})
        self.assertEqual((kr["refresh_token"], kr["channel"]["id"]), ("R-UCkr", "UCkr"))
        self.assertEqual((jp["refresh_token"], jp["channel"]["id"]), ("R-UCjp", "UCjp"))

    def test_same_channel_for_japanese_is_refused(self):
        au.setup(self.session("UCkr", "항아리"))
        self.assertEqual(au.setup(self.session("UCkr", "항아리"), direction="jp"), 1)
        self.assertFalse(au.TOKEN_FILE_JP.exists())

    def test_command_line_direction(self):
        with mock.patch.object(au, "setup", lambda direction="kr": {"jp": 7, "kr": 3}[direction]):
            self.assertEqual(au.main(["--setup", "--direction", "jp"]), 7)
            self.assertEqual(au.main(["--setup"]), 3)


class UploadTests(unittest.TestCase):
    META = {"snippet": {"title": "t"}, "status": {"privacyStatus": "public"}}

    def test_upload_in_one_go(self):
        s = FakeSession([Resp(200, {}, {"Location": "https://up/1"}), Resp(201, {"id": "VID"})])
        v = au.upload(s, "AT", b"0123456789", "video/mp4", self.META, sleep=lambda x: None)
        self.assertEqual(v["id"], "VID")
        init, put = s.calls
        self.assertEqual(init[2]["headers"]["X-Upload-Content-Length"], "10")
        self.assertEqual(init[2]["json"], self.META)
        self.assertEqual(put[2]["data"], b"0123456789")

    def test_resumes_after_cut(self):
        s = FakeSession([Resp(200, {}, {"Location": "https://up/1"}), ConnectionError("끊김"),
                         Resp(308, None, {"Range": "bytes=0-3"}), Resp(200, {"id": "VID"})])
        v = au.upload(s, "AT", b"0123456789", "video/mp4", self.META, sleep=lambda x: None)
        self.assertEqual(v["id"], "VID")
        last = s.calls[-1][2]
        self.assertEqual(last["data"], b"456789")
        self.assertEqual(last["headers"]["Content-Range"], "bytes 4-9/10")

    def test_quota_error_is_plain(self):
        body = {"error": {"message": "quota", "errors": [{"reason": "quotaExceeded"}]}}
        s = FakeSession([Resp(403, body)])
        with self.assertRaises(RuntimeError) as e:
            au.upload(s, "AT", b"x", "video/mp4", self.META, sleep=lambda x: None)
        self.assertIn("할당량", str(e.exception))

    def test_gives_up_after_retries(self):
        s = FakeSession([ConnectionError("x")] * 20)
        with self.assertRaises(RuntimeError) as e:
            au.upload(s, "AT", b"x", "video/mp4", self.META, sleep=lambda x: None)
        self.assertIn("계속 끊겨서", str(e.exception))

    def test_problems_after_upload(self):
        self.assertEqual(au.problem_of({"uploadStatus": "processed", "privacyStatus": "public"}, "public"), "")
        self.assertIn("비공개로 바꿨어요", au.problem_of({"uploadStatus": "processed", "privacyStatus": "private"}, "public"))
        self.assertIn("거부", au.problem_of({"uploadStatus": "rejected", "rejectionReason": "duplicate"}, "public"))
        self.assertEqual(au.problem_of({"privacyStatus": "unlisted"}, "unlisted"), "")

    def test_check_status_waits_for_processing(self):
        s = FakeSession([Resp(200, {"items": [{"status": {"uploadStatus": "uploaded"}, "processingDetails": {"processingStatus": "processing"}}]}),
                         Resp(200, {"items": [{"status": {"uploadStatus": "processed", "privacyStatus": "public"},
                                               "processingDetails": {"processingStatus": "succeeded"}}]})])
        st = au.check_status(s, "AT", "VID", sleep=lambda x: None)
        self.assertEqual(st["privacyStatus"], "public")
        self.assertEqual(len(s.calls), 2)


class RunTests(unittest.TestCase):
    """run() 을 가짜 영상·가짜 유튜브로 끝까지 돌려 본다."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        data = self.tmp / "data"
        self.token = self.tmp / "youtube_token.json"
        self.token.write_text(json.dumps({"client_id": "a", "client_secret": "b", "refresh_token": "r",
                                          "channel": {"id": "UCkr", "title": "항아리"}}), encoding="utf-8")
        self.token_jp = self.tmp / "youtube_token_jp.json"  # 일본어 쇼츠는 따로 만든 채널
        self.token_jp.write_text(json.dumps({"client_id": "a", "client_secret": "b", "refresh_token": "rj",
                                             "channel": {"id": "UCjp", "title": "格安航空券"}}), encoding="utf-8")
        self.alerts, self.renders = [], []
        self.laos, self.rechecked = [], []  # 라오스 결과 (flight_ui.laos_results) 와 네이버 다시 확인한 표
        self.live_prices = {}               # (출발일, 박) -> 지금 가격 (없으면 저장된 값 그대로, None 이면 표가 없어짐)
        settings = json.loads(json.dumps(flight_settings.DEFAULTS))
        settings["auto_shorts"]["laos"] = False  # 라오스행은 LaosRunTests 에서 따로 봐요
        settings["auto_shorts"]["per_day"] = 1  # 방향마다 하나씩 (여러 개는 ManyPerDayTests 에서)

        def fake_render(srv, exe, row, voice, privacy, timeout=0, presenter="auto", no_photo="pexels"):
            self.renders.append((row, voice, privacy))
            return {"ok": True, "video": b"V" * 100, "cover": b"J", "type": "video/mp4", "silent": False, "missing": 0,
                    "status": "완성!", "meta": {"snippet": {"title": row["an"]}, "status": {"privacyStatus": "private"}}}

        patches = [
            mock.patch.object(au, "DATA_DIR", data), mock.patch.object(au, "OUT_DIR", data / "auto_shorts"),
            mock.patch.object(au, "LOG_FILE", data / "auto.log"), mock.patch.object(au, "STATE_FILE", data / "state.json"),
            mock.patch.object(au, "TOKEN_FILE", self.token), mock.patch.object(au, "TOKEN_FILE_JP", self.token_jp),
            mock.patch.object(au.flight_settings, "load_settings", lambda: settings),
            mock.patch.object(flight_ui.search, "load_progress", lambda: json.loads(json.dumps(PROGRESS))),
            mock.patch.object(au, "find_browser", lambda s: "/fake/chrome"),
            mock.patch.object(flight_ui, "laos_results", lambda: {"rows": json.loads(json.dumps(self.laos))}),
            mock.patch.object(au, "recheck_fare", lambda search, r, session=None: self.live(r)),
            mock.patch.object(au, "render", fake_render),
            mock.patch.object(au, "notify", lambda title, msg, click=None, tags=None, priority=3: self.alerts.append((title, msg, click))),
            mock.patch.object(au, "check_status", lambda s, at, vid: {"uploadStatus": "processed", "privacyStatus": "public"}),
            mock.patch.object(au.shorts_log, "FILE", data / "shorts_uploads.json"),  # 업로드 기록 (Supabase 없이)
            mock.patch.object(au.shorts_log, "REELS_FILE", data / "reels_uploads.json"),  # 릴스 기록
            mock.patch.object(au.shorts_log, "CONFIG", self.tmp / "no_supabase.json"),
            mock.patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}),
            mock.patch.object(ig, "CONFIG", self.tmp / "instagram_config.json"),  # 인스타그램 계정은 테스트마다 따로
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.settings = settings
        self.reels = []

    def live(self, r):
        self.rechecked.append((r["dep_date"].isoformat(), r["nights"]))
        k = (r["dep_date"].isoformat(), r["nights"])
        if k in self.live_prices and self.live_prices[k] is None:
            return None
        return {"price": self.live_prices.get(k, r["price"]), "out_flight": "7C2401 20:35-00:25+1", "in_flight": "7C2402 01:25-08:05"}

    def instagram(self, fail=None):
        """인스타그램 계정을 넣고, 올리기는 가짜로 (부른 것을 self.reels 에)."""
        ig.save_account("kr", {"ig_id": "1789", "username": "hangari", "token": "T", "host": "facebook"})

        def fake(session, video, caption, lang="kr", mime="video/mp4", say=None, **kw):
            self.reels.append((lang, caption, mime))
            if fail:
                raise ig.InstaError(fail)
            return {"id": "M1", "permalink": "https://www.instagram.com/reel/abc/", "username": "hangari"}
        p = mock.patch.object(ig, "publish", fake)
        p.start()
        self.addCleanup(p.stop)

    def test_korean_short_also_goes_to_reels(self):
        self.instagram()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.youtube()), 0)
        self.assertEqual(self.reels, [("kr", "도쿄", "video/mp4")])  # 한국어(일본행)만, 설명글은 유튜브 제목·설명으로
        self.assertEqual([a[0] for a in self.alerts], ["쇼츠 올렸어요 · 일본행", "릴스 올렸어요 · 일본행", "쇼츠 올렸어요 · 한국행"])
        self.assertIn("@hangari", self.alerts[1][1])
        self.assertEqual(self.alerts[1][2], "https://www.instagram.com/reel/abc/")
        # 결과 표에 "📷 인스타 올림" 으로 보이게 릴스 기록이 남아요 (유튜브 기록과 따로)
        reels = au.shorts_log.all_uploads("instagram")["uploads"]
        self.assertEqual([(u["video_id"], u["how"], u["dep"], u["arr"], u["channel"], u["link"]) for u in reels],
                         [("M1", "auto", "GMP", "NRT", "@hangari", "https://www.instagram.com/reel/abc/")])
        self.assertNotIn("M1", [u["video_id"] for u in au.shorts_log.all_uploads()["uploads"]])

    def test_reels_without_youtube_login(self):
        self.instagram()
        self.token.unlink()
        self.token_jp.unlink()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([])), 2)
        self.assertEqual([r[0]["arr"] for r in self.renders], ["NRT"])  # 유튜브는 못 올려도 한국어 영상은 만들어 릴스로
        self.assertEqual(len(self.reels), 1)
        self.assertIn("릴스 올렸어요 · 일본행", [a[0] for a in self.alerts])

    def test_reels_failure_alert(self):
        self.instagram(fail="인스타그램 토큰이 만료됐거나 취소됐어요")
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.youtube()), 1)
        fails = [a for a in self.alerts if a[0] == "릴스 업로드 실패 · 일본행"]
        self.assertEqual(len(fails), 1)
        self.assertEqual(au.shorts_log.all_uploads("instagram")["uploads"], [])  # 못 올렸으면 기록도 없어요
        self.assertIn("토큰이 만료", fails[0][1])
        self.assertIn("쇼츠 올렸어요 · 한국행", [a[0] for a in self.alerts])  # 유튜브는 그대로

    def test_reels_can_be_turned_off(self):
        self.instagram()
        self.settings["auto_shorts"]["instagram"] = False
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.youtube()), 0)
        self.assertEqual(self.reels, [])

    def test_no_reels_without_upload(self):
        self.instagram()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([]), upload_on=False), 0)
        self.assertEqual(self.reels, [])

    def youtube(self):
        token = Resp(200, {"access_token": "AT"})
        return FakeSession([token, Resp(200, {}, {"Location": "https://up/1"}), Resp(200, {"id": "VID1"}), Resp(404),
                            token, Resp(200, {}, {"Location": "https://up/2"}), Resp(200, {"id": "VID2"}), Resp(404)])

    def test_two_public_shorts_and_alerts(self):
        s = self.youtube()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=s), 0)
        self.assertEqual([r[0]["dep"] + "-" + r[0]["arr"] for r in self.renders], ["GMP-NRT", "FUK-ICN"])
        inits = [c for c in s.calls if c[1] == au.UPLOAD_URL]
        self.assertEqual([c[2]["json"]["status"]["privacyStatus"] for c in inits], ["public", "public"])  # 설정대로 공개
        self.assertEqual([a[0] for a in self.alerts], ["쇼츠 올렸어요 · 일본행", "쇼츠 올렸어요 · 한국행"])
        self.assertIn("김포→도쿄 2박3일 1/16(토) 출발 170,000원", self.alerts[0][1])
        self.assertEqual(self.alerts[0][2], "https://youtube.com/shorts/VID1")
        self.assertEqual(self.alerts[1][2], "https://youtube.com/shorts/VID2")
        state = au.load_json(au.STATE_FILE, {})
        self.assertEqual(state["done"]["kr"]["id"], "VID1")
        self.assertTrue(list(au.OUT_DIR.glob("20261217_kr_GMP-NRT_20270116.mp4")))
        # 같은 날 다시 불리면 올리지 않는다
        self.renders.clear()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([])), 0)
        self.assertEqual(self.renders, [])

    def test_upload_is_recorded_and_not_repeated(self):
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.youtube()), 0)
        ups = au.shorts_log.all_uploads()["uploads"]
        self.assertEqual([(u["video_id"], u["how"], u["dep"], u["arr"], u["ret_date"]) for u in ups],
                         [("VID1", "auto", "GMP", "NRT", "2027-01-18"), ("VID2", "auto", "FUK", "ICN", ups[1]["ret_date"])])
        self.assertEqual(ups[0]["price"], 170000)
        # 다음 날 같은 항공권이 같은 가격이면 그다음으로 싼 표를 골라요
        state_file = au.STATE_FILE
        state_file.unlink()
        self.renders.clear()
        au.run(day=DAY, today=TODAY, session=self.youtube())
        self.assertNotIn("GMP-NRT", [r[0]["dep"] + "-" + r[0]["arr"] for r in self.renders])

    def one(self):
        return FakeSession([Resp(200, {"access_token": "AT"}), Resp(200, {}, {"Location": "https://up/1"}), Resp(200, {"id": "VID1"}), Resp(404)])

    def shared_log(self, uploads, note=""):
        return mock.patch.object(au.shorts_log, "all_uploads", lambda: {"uploads": uploads, "note": note})

    def test_other_computer_already_uploaded_today(self):
        """PC 와 GitHub 이 같은 날 둘 다 올리지 않게: 공유 기록에 오늘 자동으로 올린 방향은 건너뛴다."""
        up = {"video_id": "CLOUD", "dep": "ICN", "arr": "KIX", "dep_date": "2027-01-16", "ret_date": "2027-01-18", "nights": 2,
              "price": 1, "how": "auto", "uploaded_at": datetime(2026, 12, 17, 2, 0).astimezone().astimezone(timezone.utc).isoformat()}
        with self.shared_log([up]):
            self.assertEqual(au.run(day=DAY, today=TODAY, session=self.one()), 0)
        self.assertEqual([r[0]["dep"] for r in self.renders], ["FUK"])  # 한국행만 올림
        self.renders.clear()
        au.STATE_FILE.unlink()
        for other in ({**up, "how": "phone"}, {**up, "uploaded_at": "2026-12-15T02:00:00+00:00"}):  # 손으로 올린 것, 예전 것은 상관없음
            with self.shared_log([other]):
                au.run(day=DAY, today=TODAY, upload_on=True, session=self.youtube())
            self.assertEqual(len(self.renders), 2)
            self.renders.clear()
            au.STATE_FILE.unlink()

    def test_cloud_stops_without_shared_log(self):
        with self.shared_log([], "Supabase 에 연결하지 못했어요"):
            self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([]), cloud=True), 2)
            self.assertEqual(self.renders, [])
            self.assertEqual(self.alerts[0][0], "쇼츠 자동 업로드 멈춤")
            self.assertEqual(au.run(day=DAY, today=TODAY, session=self.youtube()), 0)  # PC 는 PC 기록이 있어서 그대로 올림

    def test_dear_day_uploads_cheapest_not_top5(self):
        # 기준 금액보다 비싼 날에도 그날 제일 싼 표 하나. 순위(TOP 5)는 자동으로 올리지 않아요
        dear = {f"PUS|{a}|2|2027-01-{d}": entry(p + d) for d in range(11, 21) for a, p in (("KMJ", 250000), ("FUK", 260000), ("KIX", 280000), ("NRT", 290000))}
        self.settings["daily_search"]["directions"] = ["kr"]
        with mock.patch.object(flight_ui.search, "load_progress", lambda: dear):
            self.assertEqual(au.run(day=DAY, today=TODAY, session=self.one()), 0)
        row = self.renders[0][0]
        self.assertEqual((row["arr"], row["dep_date"], row["price"], row["ok"]), ("KMJ", "2027-01-16", 250016, False))
        self.assertNotIn("top", row)

    def test_thumbnail_twice_and_in_alert(self):
        token = Resp(200, {"access_token": "AT"})
        s = FakeSession([token, Resp(200, {}, {"Location": "https://up/1"}), Resp(200, {"id": "VID1"}), Resp(200), Resp(200),
                         token, Resp(200, {}, {"Location": "https://up/2"}), Resp(200, {"id": "VID2"}),
                         Resp(403, {"error": {"errors": [{"reason": "forbidden"}]}})])
        self.assertEqual(au.run(day=DAY, today=TODAY, session=s), 0)
        thumbs = [c[1] for c in s.calls if c[1].startswith(au.THUMB_URL)]
        self.assertEqual(thumbs, [au.THUMB_URL + "VID1"] * 2 + [au.THUMB_URL + "VID2"])  # 거절되면 다시 넣지 않아요
        self.assertIn("썸네일도 넣었어요", self.alerts[0][1])
        self.assertIn("썸네일은 못 넣었어요 (forbidden)", self.alerts[1][1])
        self.assertIn("youtube.com/verify", self.alerts[1][1])

    def test_thumbnail_retries_server_errors(self):
        s = FakeSession([Resp(503), ConnectionError("끊김"), Resp(200)])
        self.assertEqual(au.post_thumbnail(s, "AT", "V", b"J", sleep=lambda x: None), (True, 200, ""))
        s = FakeSession([Resp(503), Resp(503), Resp(503)])
        self.assertFalse(au.post_thumbnail(s, "AT", "V", b"J", sleep=lambda x: None)[0])
        self.assertEqual(au.set_thumbnail(FakeSession([]), "AT", "V", b""), "")

    def test_no_login_yet(self):
        self.token.unlink()
        self.token_jp.unlink()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([])), 2)
        self.assertEqual(self.renders, [])
        self.assertEqual([a[0] for a in self.alerts], ["쇼츠 자동 업로드 준비 필요 · 일본행", "쇼츠 자동 업로드 준비 필요 · 한국행"])
        self.assertIn("youtube_setup.bat", self.alerts[0][1])
        self.assertIn("youtube_setup_jp.bat", self.alerts[1][1])

    def laos_on(self):
        """라오스행 켜기 + 라오스 결과 넷 (그중 쓸 수 있는 건 1/6, 2/2 둘)."""
        self.settings["auto_shorts"]["laos"] = True
        row = lambda d, n, p, at: {"dep": "ICN", "arr": "VTE", "nights": n, "dep_date": d, "price": p,  # noqa: E731
                                   "out_flight": "TW131 19:35-23:15", "in_flight": "TW132 00:15-06:50", "scanned_at": at}
        self.laos = [row("2027-01-06", 4, 299000, "2026-12-17T03:50:00"),
                     row("2027-02-02", 5, 328240, "2026-12-16T03:50:00"),
                     row("2026-12-18", 3, 100000, "2026-12-17T03:50:00"),   # 너무 가까운 날 (3일 뒤부터)
                     row("2027-03-01", 3, 200000, "2026-12-10T03:50:00"),   # 오래된 가격
                     {**row("2027-02-03", 4, None, "2026-12-17T03:50:00")}]  # 가격 없음

    def three(self):
        token = Resp(200, {"access_token": "AT"})
        calls = []
        for i in (1, 2, 3):
            calls += [token, Resp(200, {}, {"Location": f"https://up/{i}"}), Resp(200, {"id": f"VID{i}"}), Resp(404)]
        return FakeSession(calls)

    def test_laos_uses_rechecked_price_and_korean_channel(self):
        self.laos_on()
        self.live_prices = {("2027-01-06", 4): 1001100}  # 29.9만원 표가 없어져 100만원이 됨 -> 다음으로 싼 2/2
        s = self.three()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=s), 0)
        self.assertEqual([r[0]["dep"] + "-" + r[0]["arr"] for r in self.renders], ["GMP-NRT", "FUK-ICN", "ICN-VTE"])
        self.assertEqual(self.rechecked, [("2027-01-06", 4), ("2027-02-02", 5)])
        la = self.renders[2][0]
        self.assertEqual((la["dn"], la["an"], la["dep_date"], la["ret_date"], la["price"], la["ok"]),
                         ("인천", "비엔티안", "2027-02-02", "2027-02-07", 328240, False))
        self.assertEqual(la["out_flight"], "7C2401 20:35-00:25+1")  # 방금 확인한 편
        self.assertEqual([p["dep_date"] for p in la["peers"]], ["2027-01-06", "2026-12-18", "2027-03-01"])
        self.assertEqual(next(p["price"] for p in la["peers"] if p["dep_date"] == "2027-01-06"), 1001100)
        refreshes = [c[2]["data"]["refresh_token"] for c in s.calls if c[1] == au.TOKEN_URL]
        self.assertEqual(refreshes, ["r", "rj", "r"])  # 라오스행은 한국어 채널
        self.assertEqual(self.alerts[2][0], "쇼츠 올렸어요 · 라오스행")
        self.assertIn("인천→비엔티안 5박6일 2/2(화) 출발 328,240원", self.alerts[2][1])
        self.assertEqual(au.load_json(au.STATE_FILE, {})["done"]["la"]["id"], "VID3")
        ups = au.shorts_log.all_uploads()["uploads"]
        self.assertEqual([(u["dep"], u["arr"], u["price"]) for u in ups][2], ("ICN", "VTE", 328240))
        # 같은 날 다시 불리면 셋 다 올리지 않아요 (라오스행이 일본행 자리를 차지하지도 않고)
        self.renders.clear()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([])), 0)
        self.assertEqual(self.renders, [])

    # ---- 하루 여러 개 (auto_shorts.per_day, 12/31 사용자 요청: 방향마다 5개, 예전에 올린 노선·출발일은 건너뜀) ----
    def many(self, n):
        token = Resp(200, {"access_token": "AT"})
        calls = []
        for i in range(1, n + 1):
            calls += [token, Resp(200, {}, {"Location": f"https://up/{i}"}), Resp(200, {"id": f"VID{i}"}), Resp(404)]
        return FakeSession(calls)

    def test_five_per_direction_one_per_route(self):
        self.settings["auto_shorts"]["per_day"] = 5
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.many(4)), 0)
        # 일본행은 끝까지 받은 두 노선 (빠른 확인 값인 인천→후쿠오카는 빼요), 한국행도 두 노선. 저렴한 노선부터
        self.assertEqual([r[0]["dep"] + "-" + r[0]["arr"] for r in self.renders], ["GMP-NRT", "ICN-KIX", "FUK-ICN", "KIX-PUS"])
        state = au.load_json(au.STATE_FILE, {})
        self.assertEqual([x["id"] for x in state["made"]["kr"]], ["VID1", "VID2"])
        self.assertEqual(au.done_count(state, TODAY, "kr"), 2)
        self.renders.clear()  # 같은 날 다시 불리면 다섯 개가 안 됐어도 고를 표가 이미 올린 것뿐이라 안 만들어요
        n = len(self.alerts)
        self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([])), 0)
        self.assertEqual(self.renders, [])
        self.assertEqual([a[0] for a in self.alerts[n:]], [])  # 오늘 자동으로 올린 것은 "겹침" 알림을 보내지 않아요

    def test_skips_route_and_day_uploaded_before_and_alerts(self):
        self.settings["auto_shorts"]["per_day"] = 5
        self.settings["daily_search"]["directions"] = ["kr"]
        before = {"video_id": "OLD", "dep": "GMP", "arr": "NRT", "dep_date": "2027-01-16", "ret_date": "2027-01-19", "nights": 3,
                  "price": 210000, "how": "phone", "uploaded_at": "2026-12-10T02:00:00+00:00"}  # 숙박·가격이 달라도 같은 날짜
        with self.shared_log([before]):
            self.assertEqual(au.run(day=DAY, today=TODAY, session=self.many(1)), 0)
        self.assertEqual([r[0]["arr"] for r in self.renders], ["KIX"])
        alert = next(a for a in self.alerts if a[0] == "겹쳐서 건너뜀 · 일본행")
        self.assertIn("김포→도쿄 1/16 출발 170,000원 (12/10 올림)", alert[1])

    def test_counts_what_was_uploaded_today(self):
        self.settings["auto_shorts"]["per_day"] = 2
        self.settings["daily_search"]["directions"] = ["kr"]
        au.save_json(au.STATE_FILE, au.mark_done({}, TODAY, "kr", {"id": "EARLY"}))
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.many(1)), 0)
        self.assertEqual([r[0]["arr"] for r in self.renders], ["NRT"])  # 하나만 더

    def test_laos_several_dates_and_overlap_skipped(self):
        self.laos_on()
        self.settings["auto_shorts"]["per_day"] = 5
        self.settings["daily_search"]["directions"] = ["kr"]
        self.laos.append({**self.laos[0], "nights": 5, "price": 310000})  # 같은 1/6 출발 다른 숙박: 같은 날짜라 하나만
        with self.shared_log([]):
            self.assertEqual(au.run(day=DAY, today=TODAY, session=self.many(4)), 0)
        la = [r[0] for r in self.renders if r[0]["arr"] == "VTE"]
        self.assertEqual([(r["dep_date"], r["nights"]) for r in la], [("2027-01-06", 4), ("2027-02-02", 5)])
        self.renders.clear()
        au.STATE_FILE.unlink()
        before = {"video_id": "OLD", "dep": "ICN", "arr": "VTE", "dep_date": "2027-01-06", "ret_date": "2027-01-12", "nights": 6,
                  "price": 500000, "how": "pc", "uploaded_at": "2026-12-15T02:00:00+00:00"}
        with self.shared_log([before]):
            au.run(day=DAY, today=TODAY, session=self.many(3))
        la = [r[0] for r in self.renders if r[0]["arr"] == "VTE"]
        self.assertEqual([r["dep_date"] for r in la], ["2027-02-02"])
        alert = next(a for a in self.alerts if a[0] == "겹쳐서 건너뜀 · 라오스행")
        self.assertIn("인천→비엔티안 1/6 출발 299,000원 (12/15 올림)", alert[1])

    def test_uploaded_day_ignores_nights_and_price(self):
        ups = [{"dep": "ICN", "arr": "VTE", "dep_date": "2027-04-01", "nights": 4, "price": 1, "uploaded_at": "2026-12-01T00:00:00"},
               {"dep": "ICN", "arr": "VTE", "dep_date": "2027-04-01", "nights": 6, "price": 2, "uploaded_at": "2026-12-05T00:00:00"}]
        r = {"dep": "ICN", "arr": "VTE", "dep_date": date(2027, 4, 1), "nights": 7, "price": 9}
        self.assertEqual(au.uploaded_day(ups, r)["nights"], 6)  # 가장 최근 것
        self.assertIsNone(au.uploaded_day(ups, {**r, "dep_date": date(2027, 4, 2)}))
        self.assertIsNone(au.uploaded_day(ups, {**r, "arr": "LPQ"}))

    def test_laos_reel_goes_to_korean_instagram(self):
        self.laos_on()
        self.instagram()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.three()), 0)
        self.assertEqual([r[0] for r in self.reels], ["kr", "kr"])  # 일본행 + 라오스행 (일본어 영상은 아직 안 올려요)

    def test_laos_skips_when_fares_are_gone(self):
        self.laos_on()
        self.live_prices = {("2027-01-06", 4): None, ("2027-02-02", 5): None}
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.youtube()), 0)
        self.assertEqual([r[0]["arr"] for r in self.renders], ["NRT", "ICN"])
        skip = [a for a in self.alerts if a[0] == "쇼츠 건너뜀 · 라오스행"]
        self.assertEqual(len(skip), 1)
        self.assertIn("지금 네이버에서 찾지 못해서", skip[0][1])

    def test_laos_dry_run_does_not_call_naver(self):
        self.laos_on()
        self.assertEqual(au.run(day=DAY, today=TODAY, dry_run=True), 0)
        self.assertEqual((self.rechecked, self.renders), ([], []))

    def test_laos_can_be_turned_off(self):
        self.laos_on()
        self.settings["auto_shorts"]["laos"] = False
        self.assertEqual(au.run(day=DAY, today=TODAY, session=self.youtube()), 0)
        self.assertEqual([r[0]["arr"] for r in self.renders], ["NRT", "ICN"])
        self.assertEqual(self.rechecked, [])

    def test_each_language_goes_to_its_own_channel(self):
        s = self.youtube()
        self.assertEqual(au.run(day=DAY, today=TODAY, session=s), 0)
        refreshes = [c[2]["data"]["refresh_token"] for c in s.calls if c[1] == au.TOKEN_URL]
        self.assertEqual(refreshes, ["r", "rj"])  # 일본행(한국어)은 한국어 채널, 한국행(일본어)은 일본어 채널 권한으로
        self.assertIn("「항아리」", self.alerts[0][1])
        self.assertIn("「格安航空券」", self.alerts[1][1])
        ups = au.shorts_log.all_uploads()["uploads"]
        self.assertEqual([u.get("channel") for u in ups], ["항아리", "格安航空券"])

    def test_japanese_waits_for_its_own_login(self):
        self.token_jp.unlink()  # 일본어 채널 로그인 전: 한국어 채널에 일본어 영상을 올리지 않아요
        token = Resp(200, {"access_token": "AT"})
        s = FakeSession([token, Resp(200, {}, {"Location": "https://up/1"}), Resp(200, {"id": "VID1"}), Resp(404)])
        self.assertEqual(au.run(day=DAY, today=TODAY, session=s), 2)
        self.assertEqual([r[0]["dep"] for r in self.renders], ["GMP"])
        self.assertEqual([a[0] for a in self.alerts], ["쇼츠 자동 업로드 준비 필요 · 한국행", "쇼츠 올렸어요 · 일본행"])
        self.assertIn("youtube_setup_jp.bat", self.alerts[0][1])
        self.assertNotIn("jp", au.load_json(au.STATE_FILE, {}).get("done", {}))

    def test_japanese_on_same_channel_is_not_uploaded(self):
        self.token_jp.write_text(json.dumps({"client_id": "a", "client_secret": "b", "refresh_token": "rj",
                                             "channel": {"id": "UCkr", "title": "항아리"}}), encoding="utf-8")
        token = Resp(200, {"access_token": "AT"})
        s = FakeSession([token, Resp(200, {}, {"Location": "https://up/1"}), Resp(200, {"id": "VID1"}), Resp(404)])
        self.assertEqual(au.run(day=DAY, today=TODAY, session=s), 2)
        self.assertEqual([r[0]["dep"] for r in self.renders], ["GMP"])
        self.assertIn("같은 「항아리」 채널", self.alerts[0][1])

    def test_upload_failure_alert_keeps_video(self):
        s = FakeSession([Resp(200, {"access_token": "AT"}), Resp(403, {"error": {"errors": [{"reason": "quotaExceeded"}]}}),
                         Resp(200, {"access_token": "AT"}), Resp(403, {"error": {"errors": [{"reason": "quotaExceeded"}]}})])
        self.assertEqual(au.run(day=DAY, today=TODAY, session=s), 1)
        self.assertEqual(self.alerts[0][0], "쇼츠 업로드 실패 · 일본행")
        self.assertIn("할당량", self.alerts[0][1])
        self.assertIn("data/auto_shorts/", self.alerts[0][1])
        self.assertEqual(au.load_json(au.STATE_FILE, {}), {})  # 실패한 건 올린 것으로 남기지 않음

    def test_silent_video_is_not_uploaded(self):
        def silent(srv, exe, row, voice, privacy, timeout=0, presenter="auto", no_photo="pexels"):
            return {"ok": True, "video": b"V", "type": "video/webm", "silent": True, "missing": 5, "meta": {}}
        with mock.patch.object(au, "render", silent):
            self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([])), 1)
        self.assertEqual(self.alerts[0][0], "쇼츠 업로드 안 함 · 일본행")

    def test_forced_private_is_reported(self):
        with mock.patch.object(au, "check_status", lambda s, at, vid: {"uploadStatus": "processed", "privacyStatus": "private"}):
            self.assertEqual(au.run(day=DAY, today=TODAY, session=self.youtube()), 1)
        self.assertEqual(self.alerts[0][0], "쇼츠 올렸지만 확인 필요 · 일본행")
        self.assertIn("비공개로 바꿨어요", self.alerts[0][1])

    def test_missing_direction_and_dry_run(self):
        progress = {k: v for k, v in PROGRESS.items() if not k.startswith(("FUK", "KIX"))}
        with mock.patch.object(flight_ui.search, "load_progress", lambda: progress):
            self.assertEqual(au.run(day=DAY, today=TODAY, dry_run=True), 0)
            self.assertEqual(self.alerts, [])  # 시험 보기는 알림 없음
            au.run(day=DAY, today=TODAY, session=self.youtube())
        self.assertEqual(self.alerts[0][0], "쇼츠 건너뜀 · 한국행")
        self.assertEqual(len(self.renders), 1)

    def test_no_upload_only_saves(self):
        self.assertEqual(au.run(day=DAY, today=TODAY, upload_on=False, session=FakeSession([])), 0)
        self.assertEqual(len(list(au.OUT_DIR.glob("*.mp4"))), 2)
        self.assertEqual(self.alerts, [])

    def test_disabled_in_settings(self):
        self.settings["auto_shorts"]["enabled"] = False
        self.assertEqual(au.main(["--if-enabled"]), 0)
        self.assertEqual(self.renders, [])


class SettingsTests(unittest.TestCase):
    def load(self, obj):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        p = tmp / "settings.json"
        p.write_text(json.dumps(obj), encoding="utf-8")
        with self.assertLogs("flight_settings", level="WARNING") if obj.get("_warn") else _nolog():
            return flight_settings.load_settings(p)["auto_shorts"]

    def test_defaults_public_and_on(self):
        a = flight_settings.load_settings(Path("/no/such/settings.json"))["auto_shorts"]
        self.assertEqual(a, {"enabled": True, "privacy": "public", "voice": "", "presenter": "auto", "browser": "", "instagram": True, "no_photo": "skip", "laos": True, "per_day": 5})

    def test_override_and_bad_values(self):
        a = self.load({"auto_shorts": {"privacy": "unlisted", "voice": "edge:ko-KR-InJoonNeural", "enabled": False}})
        self.assertEqual((a["privacy"], a["voice"], a["enabled"]), ("unlisted", "edge:ko-KR-InJoonNeural", False))
        a = self.load({"_warn": 1, "auto_shorts": {"privacy": "everyone", "voice": "<script>", "presenter": "robot", "enabled": "yes", "instagram": "yes", "no_photo": "maybe", "x": 1}})
        self.assertEqual(a, {"enabled": True, "privacy": "public", "voice": "", "presenter": "auto", "browser": "", "instagram": True, "no_photo": "skip", "laos": True, "per_day": 5})

    def test_example_file_matches(self):
        ex = json.loads((ROOT / "settings.example.json").read_text(encoding="utf-8"))
        self.assertEqual(ex["auto_shorts"], flight_settings.DEFAULTS["auto_shorts"])


class _nolog:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class DailyHookTests(unittest.TestCase):
    def test_command(self):
        cmd = ds.auto_shorts_command(DAY, python="py")
        self.assertEqual(cmd[0], "py")
        self.assertTrue(cmd[2].endswith("auto_shorts.py"))
        self.assertEqual(cmd[3:], ["--day", "2027-01-16", "--if-enabled"])

    def test_runs_only_when_enabled(self):
        calls = []
        s = json.loads(json.dumps(flight_settings.DEFAULTS))
        with mock.patch.object(ds, "say", lambda m: None):
            ds.run_auto_shorts(s, DAY, run=lambda c: calls.append(c) or 0)
            s["auto_shorts"]["enabled"] = False
            ds.run_auto_shorts(s, DAY, run=lambda c: calls.append(c) or 0)
        self.assertEqual(len(calls), 1)

    def test_called_after_successful_search_only(self):
        src = (ROOT / "daily_search.py").read_text(encoding="utf-8")
        ok_branch = src.split("if code == 0:", 1)[1].split("else:", 1)[0]
        self.assertIn("run_auto_shorts(settings, day)", ok_branch)


@unittest.skipUnless(shutil.which("node"), "node 가 없어서 건너뜀")
class PageSyntaxTests(unittest.TestCase):
    def test_auto_js_parses(self):
        r = subprocess.run(["node", "--check", str(ROOT / "ui" / "auto.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_page_has_every_box_shorts_js_needs(self):
        html = (ROOT / "ui" / "auto.html").read_text(encoding="utf-8")
        for i in ("vd", "vc", "vv", "vs", "vdl", "vclose", "yt", "yt-auto", "yt-priv", "yt-up", "yt-msg", "yt-cid"):
            self.assertIn(f'id="{i}"', html)


if __name__ == "__main__":
    unittest.main()


class LaosPickTests(unittest.TestCase):
    """라오스행 고르기 (auto_shorts.pick_laos, pick_laos_checked, upload_dir)."""

    def rows(self):
        return au.laos_fare_rows({"rows": [
            {"dep": "ICN", "arr": "VTE", "nights": 4, "dep_date": "2027-01-06", "price": 299000, "scanned_at": "2026-12-17T03:50"},
            {"dep": "ICN", "arr": "VTE", "nights": 3, "dep_date": "2027-01-07", "price": 250000, "scanned_at": "2026-12-17T03:50", "partial": True},
            {"dep": "ICN", "arr": "VTE", "nights": 5, "dep_date": "2027-02-02", "price": 328240, "scanned_at": "2026-12-16T09:00"},
            {"dep": "ICN", "arr": "VTE", "nights": 5, "dep_date": "bad", "price": 1, "scanned_at": "x"},
            {"dep": "ICN", "arr": "VTE", "nights": 5, "dep_date": "2027-02-03", "price": None, "scanned_at": "2026-12-17"},
        ]})

    def test_rows_and_pick(self):
        rows = self.rows()
        self.assertEqual(len(rows), 3)
        self.assertEqual(au.pick_laos(rows, TODAY)["dep_date"], date(2027, 1, 6))  # 끝까지 받은 값 우선
        self.assertIsNone(au.pick_laos(rows, date(2026, 12, 20)))  # 이틀 지나면 오래된 가격
        skip = lambda r: r["price"] == 299000  # noqa: E731
        self.assertEqual(au.pick_laos(rows, TODAY, skip=skip)["price"], 328240)

    def test_only_4_to_7_nights(self):
        rows = au.laos_fare_rows({"rows": [
            {"dep": "ICN", "arr": "VTE", "nights": 3, "dep_date": "2027-01-20", "price": 100000, "scanned_at": "2026-12-17T03:50"},
            {"dep": "ICN", "arr": "VTE", "nights": 7, "dep_date": "2027-01-21", "price": 200000, "scanned_at": "2026-12-17T03:50"}]})
        self.assertEqual(au.pick_laos(rows, TODAY)["nights"], 7)  # 3박은 더 싸도 빼요

    def test_checked_moves_on_when_price_rises(self):
        rows = self.rows()
        live = {date(2027, 1, 6): 1001100, date(2027, 2, 2): 328240}
        seen = []

        def recheck(r):
            seen.append(r["dep_date"])
            return {"price": live[r["dep_date"]], "out_flight": "A", "in_flight": "B"}
        r, why = au.pick_laos_checked(rows, TODAY, recheck)
        self.assertEqual((r["price"], why), (328240, ""))
        self.assertEqual(seen, [date(2027, 1, 6), date(2027, 2, 2)])
        self.assertEqual(next(x["price"] for x in rows if x["dep_date"] == date(2027, 1, 6)), 1001100)

    def test_checked_gives_up_after_tries(self):
        rows = self.rows()
        r, why = au.pick_laos_checked(rows, TODAY, lambda r: None)
        self.assertIsNone(r)
        self.assertIn("찾지 못해서", why)

    def test_laos_upload_is_its_own_direction(self):
        u = {"how": "auto", "dep": "ICN", "arr": "VTE", "uploaded_at": "2026-12-17T12:00:00+09:00"}
        self.assertEqual(au.upload_dir(u, direction_of), "la")
        self.assertIsNone(au.uploaded_today([u], TODAY, "kr", direction_of))
        self.assertIs(au.uploaded_today([u], TODAY, "la", direction_of), u)
