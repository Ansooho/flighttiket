# -*- coding: utf-8 -*-
"""shorts_log.py (유튜브에 올린 쇼츠 기록)와 검색 화면 서버의 /api/shorts_uploads 를 점검합니다. 네트워크는 쓰지 않아요."""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import flight_ui  # noqa: E402
import shorts_log  # noqa: E402

ROW = {"dep": "ICN", "arr": "KIX", "dep_date": "2099-01-15", "ret_date": "2099-01-18", "nights": 3, "price": 198000}


class FakeSupabase:
    """urllib.request.urlopen 대신: shorts_uploads 표를 흉내 내요. missing=True 면 표가 없는 것처럼."""

    def __init__(self, rows=None, missing=False):
        self.rows, self.missing, self.posts = list(rows or []), missing, []

    def __call__(self, req, timeout=0):
        if self.missing:
            raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, io.BytesIO(b'{"code":"PGRST205"}'))
        if req.get_method() == "POST":
            got = json.loads(req.data)
            self.posts.append(got)
            for x in got:
                if not any(r["video_id"] == x["video_id"] for r in self.rows):
                    self.rows.append(x)
            body = b""
        else:
            body = json.dumps(self.rows).encode()

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return R(body)


class ShortsLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = self.tmp / "supabase_config.json"
        for p in (mock.patch.object(shorts_log, "FILE", self.tmp / "data" / "shorts_uploads.json"),
                  mock.patch.object(shorts_log, "REELS_FILE", self.tmp / "data" / "reels_uploads.json"),
                  mock.patch.object(shorts_log, "CONFIG", self.cfg),
                  mock.patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""})):
            p.start()
            self.addCleanup(p.stop)

    def supabase(self, fake):
        self.cfg.write_text(json.dumps({"url": "https://x.supabase.co", "service_key": "sb_secret_x"}), encoding="utf-8")
        p = mock.patch.object(shorts_log.urllib.request, "urlopen", fake)
        p.start()
        self.addCleanup(p.stop)

    def test_entry_and_find(self):
        e = shorts_log.entry({**ROW, "ret_date": None}, "abcDEF12345", "auto", "public")
        self.assertEqual(e["ret_date"], "2099-01-18")  # 숙박일수로 계산
        self.assertEqual((e["how"], e["privacy"]), ("auto", "public"))
        self.assertIsNone(shorts_log.entry({**ROW, "dep": "icn1"}, "abc", "pc"))  # 공항 코드가 이상하면 기록 안 함
        self.assertEqual(shorts_log.find([e], {**ROW, "price": 1})["video_id"], "abcDEF12345")
        self.assertIsNone(shorts_log.find([e], {**ROW, "dep_date": "2099-01-16"}))

    def test_local_only_without_supabase(self):
        out = shorts_log.record(shorts_log.entry(ROW, "VID00000001", "pc"))
        self.assertEqual(out["note"], "")
        shorts_log.record(shorts_log.entry(ROW, "VID00000001", "pc"))  # 같은 영상은 한 번만
        got = shorts_log.all_uploads()
        self.assertEqual([u["video_id"] for u in got["uploads"]], ["VID00000001"])
        self.assertEqual(got["note"], "")

    def test_syncs_with_supabase_and_merges_phone(self):
        phone = {**ROW, "dep_date": "2099-02-01", "ret_date": "2099-02-03", "nights": 2, "video_id": "PHONE000001",
                 "how": "phone", "privacy": "public", "channel": "", "uploaded_at": "2026-12-18T01:00:00+00:00"}
        fake = FakeSupabase([phone])
        self.supabase(fake)
        shorts_log.record(shorts_log.entry(ROW, "AUTO0000001", "auto"))
        self.assertEqual(fake.posts[0][0]["video_id"], "AUTO0000001")
        self.assertNotIn("synced", fake.posts[0][0])
        ids = {u["video_id"]: u["how"] for u in shorts_log.all_uploads()["uploads"]}
        self.assertEqual(ids, {"AUTO0000001": "auto", "PHONE000001": "phone"})
        self.assertTrue(shorts_log.load_local()[0]["synced"])

    def test_missing_table_keeps_local_and_retries(self):
        fake = FakeSupabase(missing=True)
        self.supabase(fake)
        note = shorts_log.record(shorts_log.entry(ROW, "AUTO0000001", "auto"))["note"]
        self.assertIn("shorts_uploads 표가 아직 없어요", note)
        got = shorts_log.all_uploads()
        self.assertEqual([u["video_id"] for u in got["uploads"]], ["AUTO0000001"])
        self.assertIn("README", got["note"])
        fake.missing = False  # 표를 만든 뒤에는 못 올렸던 기록을 올려요
        shorts_log.all_uploads()
        self.assertEqual([r["video_id"] for r in fake.rows], ["AUTO0000001"])
        self.assertTrue(shorts_log.load_local()[0]["synced"])

    def test_reels_are_kept_apart_with_link(self):
        fake = FakeSupabase()
        self.supabase(fake)
        e = shorts_log.entry(ROW, "17912345678901234", "auto", "", "@hangari", "https://www.instagram.com/reel/abc/")
        shorts_log.record(e, kind="instagram")
        self.assertEqual(fake.posts[0][0]["link"], "https://www.instagram.com/reel/abc/")
        self.assertTrue((self.tmp / "data" / "reels_uploads.json").exists())
        self.assertFalse((self.tmp / "data" / "shorts_uploads.json").exists())  # 유튜브 기록과 따로
        got = shorts_log.all_uploads("instagram")["uploads"]
        self.assertEqual([(u["video_id"], u["channel"], u["link"]) for u in got],
                         [("17912345678901234", "@hangari", "https://www.instagram.com/reel/abc/")])
        # 인스타그램이 아닌 주소는 남기지 않아요
        bad = shorts_log.entry(ROW, "1791", "pc", "", "", "https://evil.example/reel")
        self.assertNotIn("link", bad)
        self.assertNotIn("link", shorts_log.entry(ROW, "VID00000001", "pc"))

    def test_reels_missing_table_note(self):
        self.supabase(FakeSupabase(missing=True))
        note = shorts_log.record(shorts_log.entry(ROW, "1791", "auto"), kind="instagram")["note"]
        self.assertIn("reels_uploads 표가 아직 없어요", note)
        with self.assertRaises(ValueError):
            shorts_log.record(shorts_log.entry(ROW, "1791", "auto"), kind="tiktok")


class ServerTest(unittest.TestCase):
    """검색 화면 서버: GET/POST /api/shorts_uploads"""

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), flight_ui.Handler)
        port = self.srv.server_port
        for p in (mock.patch.object(shorts_log, "FILE", tmp / "shorts_uploads.json"),
                  mock.patch.object(shorts_log, "REELS_FILE", tmp / "reels_uploads.json"),
                  mock.patch.object(shorts_log, "CONFIG", tmp / "none.json"),
                  mock.patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}),
                  mock.patch.object(flight_ui, "PORT", port)):
            p.start()
            self.addCleanup(p.stop)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.url = f"http://127.0.0.1:{port}/api/shorts_uploads"

    def call(self, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_post_then_get(self):
        self.assertEqual(self.call(), (200, {"uploads": [], "note": ""}))
        code, out = self.call({**ROW, "video_id": "PCVIDEO0001", "how": "auto"})
        self.assertEqual(code, 200)
        self.assertEqual(out["entry"]["how"], "pc")  # 화면에서 보낸 건 PC 기록
        self.assertEqual(self.call()[1]["uploads"][0]["video_id"], "PCVIDEO0001")
        self.assertEqual(self.call({"video_id": "x"})[0], 400)

    def test_reels_post_then_get(self):
        self.url = self.url.replace("shorts_uploads", "reels_uploads")
        self.assertEqual(self.call(), (200, {"uploads": [], "note": ""}))
        code, out = self.call({**ROW, "video_id": "17900000000000001", "how": "phone", "channel": "@hangari",
                               "link": "https://www.instagram.com/reel/abc/"})
        self.assertEqual((code, out["entry"]["how"]), (200, "pc"))
        got = self.call()[1]["uploads"]
        self.assertEqual([(u["video_id"], u["link"]) for u in got], [("17900000000000001", "https://www.instagram.com/reel/abc/")])
        self.url = self.url.replace("reels_uploads", "shorts_uploads")
        self.assertEqual(self.call()[1]["uploads"], [])  # 유튜브 기록에는 안 섞여요


if __name__ == "__main__":
    unittest.main()
