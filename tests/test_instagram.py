# -*- coding: utf-8 -*-
"""
인스타그램 릴스 올리기(instagram_upload.py)와 자동 업로드 연결 테스트. 네트워크 없이 가짜 응답으로 돕니다.

실행 (저장소 폴더에서):
    python -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import instagram_upload as ig  # noqa: E402

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100


class Resp:
    def __init__(self, code=200, obj=None, text=None):
        self.status_code, self._obj = code, obj
        self.text = text if text is not None else json.dumps(obj if obj is not None else {})

    def json(self):
        if self._obj is None:
            raise ValueError("no json")
        return self._obj


class FakeSession:
    """주소별로 정해 둔 응답을 돌려주고, 부른 것을 calls 에 남겨요."""

    def __init__(self, statuses=("IN_PROGRESS", "FINISHED"), media=None, storage=200):
        self.calls, self.statuses, self.storage = [], list(statuses), storage
        self.media = media or Resp(200, {"id": "555555"})
        self.name = "hangari"

    def _do(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if "/storage/v1/object/list/" in url:
            return Resp(200, [{"name": "a" * 32 + ".mp4", "created_at": "2020-01-01T00:00:00Z"},
                              {"name": "b" * 32 + ".mp4", "created_at": datetime.now(timezone.utc).isoformat()}])
        if "/storage/v1/object/" in url:
            return Resp(self.storage, {"Key": "x"}, text="Payload too large" if self.storage == 413 else None)
        if url.endswith("/1789/media"):
            return self.media
        if "/555555" in url:
            return Resp(200, {"status_code": self.statuses.pop(0) if self.statuses else "FINISHED", "status": "Error: 2207026"})
        if url.endswith("/1789/media_publish"):
            return Resp(200, {"id": "999999"})
        if "/999999" in url:
            return Resp(200, {"permalink": "https://www.instagram.com/reel/abc/"})
        if url.endswith("/1789") and kw.get("params", {}).get("fields") == "username":
            return Resp(200, {"username": self.name, "id": "1789"})
        if "assigned_instagram_accounts" in url:
            return Resp(200, {"data": [{"id": "1789", "username": "hangari"}, {"id": "2000", "username": "other"}]})
        if "content_publishing_limit" in url:
            return Resp(200, {"data": [{"quota_usage": 0}]})
        if "/rest/v1/instagram_accounts" in url:
            return Resp(201, None, text="")
        return Resp(400, {"error": {"message": "모르는 주소"}})

    def get(self, url, **kw):
        return self._do("GET", url, **kw)

    def post(self, url, **kw):
        return self._do("POST", url, **kw)

    def delete(self, url, **kw):
        return self._do("DELETE", url, **kw)


ACC = {"kr": {"ig_id": "1789", "username": "hangari", "token": "TOKEN-123", "host": "facebook"}}


class InstagramTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.cfg = self.dir / "instagram_config.json"
        self.cfg.write_text(json.dumps(ACC), encoding="utf-8")
        self.p = [mock.patch.object(ig, "CONFIG", self.cfg),
                  mock.patch.object(ig.shorts_log, "_config", return_value=("https://x.supabase.co", "sb_secret_abc"))]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def publish(self, s, **kw):
        return ig.publish(s, MP4, "설명", "kr", "video/mp4", say=lambda m: None, sleep=lambda n: None, ffmpeg="", **kw)

    def test_caption_drops_shorts_and_limits(self):
        meta = {"snippet": {"title": "인천→오사카 왕복 198,000원 #Shorts", "description": "줄 하나\n\n#Shorts #일본여행 " + " ".join(f"#t{i}" for i in range(40))}}
        c = ig.caption_of(meta)
        self.assertTrue(c.startswith("인천→오사카 왕복 198,000원\n\n줄 하나"))
        self.assertNotIn("#Shorts", c)
        self.assertEqual(len([w for w in c.split() if w.startswith("#")]), 30)
        self.assertLessEqual(len(ig.caption_of({"snippet": {"title": "가" * 3000}})), 2200)

    def test_caption_puts_ad_mark_first(self):
        meta = {"snippet": {"title": "인천→오사카 왕복 198,000원 #Shorts", "description": "유료 광고 포함 · 아래 숙소 링크로 예약하시면 채널이 수수료를 받아요.\n\n인천(ICN) ↔ 오사카(KIX)"}}
        c = ig.caption_of(meta)
        self.assertTrue(c.startswith("유료 광고 포함"), c)
        self.assertIn("\n\n인천→오사카 왕복 198,000원\n\n인천(ICN)", c)

    def test_only_korean(self):
        self.assertIsNotNone(ig.account("kr"))
        self.assertIsNone(ig.account("jp"))
        with self.assertRaises(ig.InstaError):
            ig.publish(FakeSession(), MP4, "", "jp", ffmpeg="")

    def test_publish_happy_path(self):
        s = FakeSession()
        v = self.publish(s)
        self.assertEqual(v, {"id": "999999", "permalink": "https://www.instagram.com/reel/abc/", "username": "hangari"})
        urls = [(m, u) for m, u, _ in s.calls]
        up = [u for m, u in urls if m == "POST" and "/storage/v1/object/reels/" in u]
        self.assertEqual(len(up), 1)
        name = up[0].rsplit("/", 1)[1]
        media = [kw for m, u, kw in s.calls if u.endswith("/1789/media")][0]["data"]
        self.assertEqual(media["media_type"], "REELS")
        self.assertEqual(media["video_url"], f"https://x.supabase.co/storage/v1/object/public/reels/{name}")
        self.assertEqual(media["access_token"], "TOKEN-123")
        # 올린 영상과 하루 넘은 영상은 지우고, 방금 생긴 다른 영상은 그대로
        dels = [u.rsplit("/", 1)[1] for m, u in urls if m == "DELETE"]
        self.assertIn(name, dels)
        self.assertIn("a" * 32 + ".mp4", dels)
        self.assertNotIn("b" * 32 + ".mp4", dels)
        self.assertTrue(any(u.endswith("/1789/media_publish") for _, u in urls))

    def test_renamed_account_shows_new_name(self):
        s = FakeSession()
        s.name = "planeticket504"  # 인스타그램에서 아이디를 바꿈
        v = self.publish(s)
        self.assertEqual(v["username"], "planeticket504")
        self.assertEqual(json.loads(self.cfg.read_text(encoding="utf-8"))["kr"]["username"], "planeticket504")  # 다음부터는 새 아이디
        row = json.loads([kw for m, u, kw in s.calls if "/rest/v1/instagram_accounts" in u][0]["data"])[0]
        self.assertEqual(row["username"], "planeticket504")  # 폰 대시보드 표도

    def test_processing_error_deletes_and_explains(self):
        s = FakeSession(statuses=("ERROR",))
        with self.assertRaises(ig.InstaError) as e:
            self.publish(s)
        self.assertIn("처리하지 못했어요", str(e.exception))
        self.assertTrue(any(m == "DELETE" and "/object/reels/" in u and "a" * 32 not in u for m, u, _ in s.calls))
        self.assertFalse(any(u.endswith("media_publish") for _, u, _ in s.calls))

    def test_expired_token_message(self):
        s = FakeSession(media=Resp(400, {"error": {"code": 190, "message": "Error validating access token"}}))
        with self.assertRaises(ig.InstaError) as e:
            self.publish(s)
        self.assertIn("instagram_setup.bat", str(e.exception))

    def test_timeout_keeps_file(self):
        s = FakeSession(statuses=["IN_PROGRESS"] * 100)
        with self.assertRaises(ig.InstaError) as e:
            self.publish(s, wait=30, every=10)
        self.assertIn("끝나지 않았어요", str(e.exception))
        mine = [u for m, u, _ in s.calls if m == "POST" and "/storage/v1/object/reels/" in u][0].rsplit("/", 1)[1]
        self.assertNotIn(mine, [u.rsplit("/", 1)[1] for m, u, _ in s.calls if m == "DELETE"])

    def test_too_large(self):
        with self.assertRaises(ig.InstaError) as e:
            self.publish(FakeSession(storage=413))
        self.assertIn("50MB", str(e.exception))

    def test_webm_without_ffmpeg(self):
        with self.assertRaises(ig.InstaError) as e:
            ig.prepare(b"\x1aE\xdf\xa3webm", "video/webm", ffmpeg="")
        self.assertIn("MP4", str(e.exception))
        self.assertEqual(ig.prepare(MP4, "video/mp4", ffmpeg=""), MP4)

    def test_setup_picks_account_and_saves(self):
        self.cfg.unlink()
        s = FakeSession()
        answers = iter([" TOKEN-1234567890-abcdefghij \n", "1"])
        out = []
        self.assertEqual(ig.setup(session=s, ask=lambda q: next(answers), out=out.append), 0)
        saved = json.loads(self.cfg.read_text(encoding="utf-8"))["kr"]
        self.assertEqual((saved["ig_id"], saved["username"], saved["token"], saved["host"]), ("1789", "hangari", "TOKEN-1234567890-abcdefghij", "facebook"))
        row = json.loads([kw for m, u, kw in s.calls if "/rest/v1/instagram_accounts" in u][0]["data"])[0]
        self.assertEqual((row["lang"], row["ig_id"], row["token"]), ("kr", "1789", "TOKEN-1234567890-abcdefghij"))
        self.assertTrue(any("@hangari" in o for o in out))
        self.assertFalse(any("TOKEN-1234567890" in o for o in out))  # 토큰은 화면에 다시 보여 주지 않아요


if __name__ == "__main__":
    unittest.main()
