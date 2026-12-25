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
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import auto_shorts as au  # noqa: E402
import daily_search as ds  # noqa: E402
import flight_settings  # noqa: E402
import flight_ui  # noqa: E402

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

    def test_recent_routes(self):
        ups = [{"dep": "ICN", "arr": "KIX", "uploaded_at": "2026-12-11T09:00:00"}, {"dep": "PUS", "arr": "FUK", "uploaded_at": "2026-12-10T09:00:00"},
               {"dep": "GMP", "arr": "NRT", "uploaded_at": "2026-12-16T03:00:00Z"}, {"dep": "TAE", "arr": "KIX", "uploaded_at": ""}]
        self.assertEqual(au.recent_routes(ups, TODAY), {("ICN", "KIX"), ("GMP", "NRT")})  # 7일째부터는 다시 올릴 수 있어요

    def test_top_fares(self):
        rows = au.fare_rows({
            "ICN|KIX|3|2027-01-18": entry(300000), "PUS|KIX|3|2027-01-22": entry(280000, scanned="2026-12-11T05:40:00"),
            "PUS|KMJ|2|2027-01-19": entry(292500), "PUS|KMJ|2|2027-01-20": entry(256900, partial=True),  # 일찍 끊은 값도 후보 (쓰기 전에 다시 확인)
            "PUS|FUK|2|2027-01-19": entry(260000), "GMP|NRT|2|2027-01-24": entry(290000),
            "ICN|CTS|2|2027-01-19": entry(90000, scanned="2026-12-03T05:40:00"),   # 14일보다 오래된 검색
            "ICN|OKA|2|2027-01-25": entry(90000), "ICN|OKA|2|2026-12-17": entry(80000),  # 다른 주, 이미 떠난 표
            "FUK|ICN|2|2027-01-18": entry(200000), "FUK|GMP|2|2027-01-19": entry(190000), "KIX|PUS|2|2027-01-20": entry(210000),
        })
        week = {"dep": "", "from": "2027-01-18", "to": "2027-01-24"}
        top = lambda d, dep="": [(r["dep"], r["arr"], r["price"]) for r in
                                 au.top_fares(au.top_pool(rows, TODAY, direction_of, d, {**week, "dep": dep}), d, dep)]
        self.assertEqual(top("kr"), [("PUS", "KMJ", 256900), ("PUS", "FUK", 260000), ("PUS", "KIX", 280000), ("GMP", "NRT", 290000)])
        self.assertEqual(top("kr", "PUS"), top("kr")[:3])
        self.assertEqual(top("jp"), [("FUK", "GMP", 190000), ("KIX", "PUS", 210000)])  # 한국행은 출발 도시마다 하나

    def test_week_names(self):
        self.assertEqual([au.week_of(date(2027, 1, d))[1:] for d in (3, 4, 18, 24, 25, 31)], [(12, 5), (1, 1), (1, 3), (1, 3), (1, 4), (1, 4)])

    def test_top_themes_rotate_and_need_enough_days(self):
        rows = au.fare_rows({f"{dep}|{arr}|2|2027-01-{d}": entry(300000 + d) for d in range(11, 23)
                             for dep, arr in (("PUS", "KMJ"), ("PUS", "FUK"), ("PUS", "KIX"), ("ICN", "NRT"))})
        keys = lambda used: [t["key"] for t in au.top_themes(rows, TODAY, direction_of, "kr", used)]
        # 11~22일(12일치): 달 전체, 둘째 주(7일), 셋째 주(5일), 부산 출발. 인천은 한 도시뿐이라 빠져요
        self.assertEqual(keys({}), ["2027-01", "2027-01-11w", "2027-01-18w", "2027-01|PUS"])
        self.assertEqual(keys({"2027-01": "2026-12-16"}), ["2027-01-11w", "2027-01-18w", "2027-01|PUS"])  # 7일 안에 올린 순위는 쉬어요
        self.assertEqual(keys({"2027-01": "2026-12-10"})[-1], "2027-01")
        few = [r for r in rows if r["dep_date"].day <= 13]  # 3일치로는 안 만들어요
        self.assertEqual(au.top_themes(few, TODAY, direction_of, "kr", {}), [])

    def test_top_prices_are_checked_again(self):
        progress = {f"PUS|{a}|2|2027-01-{d}": entry(p + d, scanned="2026-12-15T05:40:00")
                    for d in range(18, 23) for a, p in (("KMJ", 250000), ("FUK", 260000), ("KIX", 280000), ("NRT", 400000))}
        progress["PUS|KMJ|2|2027-01-18"]["price"] = 100000  # 저장된 값은 싸지만 지금은 50만 원
        progress["PUS|KIX|2|2027-01-18"]["price"] = 200000  # 다시 확인하지 못하는 표
        asked = []

        def fake(search, prog, items):
            for r in items:
                k = f"{r['dep']}|{r['arr']}|{r['nights']}|{r['dep_date']}"
                asked.append(k)
                if k != "PUS|KIX|2|2027-01-18":
                    prog[k] = {**entry(500000 if k == "PUS|KMJ|2|2027-01-18" else r["price"]), "full_wait": True}
        theme = {"key": "x", "kind": "week", "dep": "", "month": 1, "n": 3, "from": "2027-01-18", "to": "2027-01-24"}
        with mock.patch.object(au, "recheck", fake):
            items, days = au.checked_top(flight_ui.search, progress, TODAY, "kr", theme)
        got = [(r["arr"], r["dep_date"].day, r["price"]) for r in items]
        self.assertEqual(got, [("KMJ", 19, 250019), ("FUK", 18, 260018), ("NRT", 18, 400018)])  # 비싸진 표 대신 다음 표, 확인 못 한 표는 빠짐
        self.assertEqual(len(asked), len(set(asked)))  # 같은 표를 두 번 검색하지 않아요
        self.assertEqual(len(set(days)), 5)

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
        self.assertEqual(s2, {"date": "2026-12-18", "done": {"jp": {"id": "x"}}})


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
        settings = json.loads(json.dumps(flight_settings.DEFAULTS))

        def fake_render(srv, exe, row, voice, privacy, timeout=0):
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
            mock.patch.object(au, "render", fake_render),
            mock.patch.object(au, "notify", lambda title, msg, click=None, tags=None, priority=3: self.alerts.append((title, msg, click))),
            mock.patch.object(au, "check_status", lambda s, at, vid: {"uploadStatus": "processed", "privacyStatus": "public"}),
            mock.patch.object(au.shorts_log, "FILE", data / "shorts_uploads.json"),  # 업로드 기록 (Supabase 없이)
            mock.patch.object(au.shorts_log, "CONFIG", self.tmp / "no_supabase.json"),
            mock.patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.settings = settings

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

    def test_top5_when_no_new_deal(self):
        dear = {f"PUS|{a}|2|2027-01-{d}": entry(p + d) for d in range(11, 21) for a, p in (("KMJ", 250000), ("FUK", 260000), ("KIX", 280000), ("NRT", 290000))}
        session = lambda: FakeSession([Resp(200, {"access_token": "AT"}), Resp(200, {}, {"Location": "https://up/1"}), Resp(200, {"id": "VID1"}), Resp(404)])
        self.settings["daily_search"]["directions"] = ["kr"]

        def fake(search, prog, items):
            for r in items:
                prog[f"{r['dep']}|{r['arr']}|{r['nights']}|{r['dep_date']}"] = entry(r["price"], scanned="2026-12-18T09:00:00")
        with mock.patch.object(flight_ui.search, "load_progress", lambda: json.loads(json.dumps(dear))), mock.patch.object(au, "recheck", fake):
            self.assertEqual(au.run(day=DAY, today=TODAY, session=session()), 0)
            row = self.renders[0][0]
            self.assertEqual(([x["arr"] for x in row["top"]], row["top_theme"]["key"], row["price"]), (["KMJ", "FUK", "KIX", "NRT"], "2027-01", 250011))
            self.assertEqual((row["top_days"][0], row["top_days"][-1], len(row["top_days"])), ("2027-01-11", "2027-01-20", 10))
            self.assertIn("1월 최저가 TOP 4 · 1위 부산→구마모토", self.alerts[0][1])
            self.assertEqual(au.load_json(au.STATE_FILE, {})["tops"], {"kr": {"2027-01": "2026-12-17"}})
            self.assertTrue(list(au.OUT_DIR.glob("20261217_kr_TOP4_2027-01.mp4")))
            self.assertEqual(au.shorts_log.all_uploads()["uploads"], [])  # 표 하나의 영상이 아니라서 기록에 안 남겨요
            # 다음 날은 다른 순위. 전날 순위 기록은 날짜가 바뀌어도 남아요
            self.assertEqual(au.run(day=date(2027, 1, 17), today=date(2026, 12, 18), session=session()), 0)
        self.assertEqual(self.alerts[-1][0], "쇼츠 건너뜀 · 일본행")  # 오늘 검색한 결과가 없는 날은 만들지 않아요
        nxt = {k: {**v, "scanned_at": "2026-12-18T05:40:00"} for k, v in dear.items()}
        with mock.patch.object(flight_ui.search, "load_progress", lambda: nxt):
            self.assertEqual(au.run(day=DAY, today=date(2026, 12, 18), session=session()), 0)
        self.assertEqual(self.renders[1][0]["top_theme"]["key"], "2027-01-11w")
        self.assertIn("1월 둘째 주 최저가 TOP 4", self.alerts[-1][1])
        self.assertEqual(au.load_json(au.STATE_FILE, {})["tops"], {"kr": {"2027-01": "2026-12-17", "2027-01-11w": "2026-12-18"}})

    def test_recent_route_is_not_a_deal_again(self):
        only = {"ICN|KIX|3|2027-01-16": entry(150000)}
        self.settings["daily_search"]["directions"] = ["kr"]
        old = {"video_id": "V0", "dep": "ICN", "arr": "KIX", "dep_date": "2027-01-10", "nights": 3, "price": 190000, "uploaded_at": "2026-12-14T09:00:00"}
        with mock.patch.object(flight_ui.search, "load_progress", lambda: only):
            au.shorts_log.record(old)
            self.assertEqual(au.run(day=DAY, today=TODAY, session=FakeSession([])), 0)
        self.assertEqual(self.renders, [])
        self.assertIn("새 특가가 없고", self.alerts[0][1])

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
        def silent(srv, exe, row, voice, privacy, timeout=0):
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
        self.assertEqual(a, {"enabled": True, "privacy": "public", "voice": "", "browser": ""})

    def test_override_and_bad_values(self):
        a = self.load({"auto_shorts": {"privacy": "unlisted", "voice": "edge:ko-KR-InJoonNeural", "enabled": False}})
        self.assertEqual((a["privacy"], a["voice"], a["enabled"]), ("unlisted", "edge:ko-KR-InJoonNeural", False))
        a = self.load({"_warn": 1, "auto_shorts": {"privacy": "everyone", "voice": "<script>", "enabled": "yes", "x": 1}})
        self.assertEqual(a, {"enabled": True, "privacy": "public", "voice": "", "browser": ""})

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
