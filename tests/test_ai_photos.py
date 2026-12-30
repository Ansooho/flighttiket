#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""쇼츠 배경 AI 그림 (ai_photos.py): 도시별로 모아 두고 다시 쓰기, 하루 한도, 키 저장. 네트워크 없이 돕니다."""
import base64
import io
import json
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ai_photos  # noqa: E402

JPG = b"\xff\xd8\xff\xe0fakejpeg"
CFG = {"openai_api_key": "sk-test"}


class AiPhotosTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.calls = []

    def gen(self, key, text, cfg):
        self.calls.append(text)
        return JPG

    def test_first_call_makes_five_then_one_per_day(self):
        out = ai_photos.photos("kix", cfg=CFG, folder=self.dir, gen=self.gen, today=time.strftime("%Y-%m-%d"))
        self.assertEqual((len(out), len(self.calls)), (5, 5))
        self.assertTrue(all(p["src"] == "ai" and p["url"].startswith("/api/ai_photo/KIX/") for p in out))
        self.assertTrue(all("no brand logos" in t and "No text" in t for t in self.calls))
        self.assertEqual(len(set(self.calls)), 5)  # 장면·시간대가 서로 달라요
        # 같은 날 다시 부르면 새로 만들지 않아요
        ai_photos.photos("KIX", cfg=CFG, folder=self.dir, gen=self.gen, today=time.strftime("%Y-%m-%d"))
        self.assertEqual(len(self.calls), 5)

    def test_adds_one_on_a_new_day(self):
        d = self.dir / "FUK"
        d.mkdir(parents=True)
        for i in range(5):
            (d / f"20200101_0000000{i}_0.jpg").write_bytes(JPG)
        old = time.time() - 3 * 86400
        for p in d.iterdir():
            import os
            os.utime(p, (old, old))
        out = ai_photos.photos("FUK", cfg=CFG, folder=self.dir, gen=self.gen, today=time.strftime("%Y-%m-%d"))
        self.assertEqual((len(out), len(self.calls)), (6, 1))
        self.assertTrue(out[0]["url"].split("/")[-1].startswith(time.strftime("%Y%m%d")))  # 새것 먼저

    def test_daily_limit(self):
        cfg = {**CFG, "openai_daily_max": 3}
        out = ai_photos.photos("ICN", cfg=cfg, folder=self.dir, gen=self.gen, today="2027-01-05")
        self.assertEqual(len(out), 3)
        with self.assertRaises(RuntimeError):  # 한도가 다 찼고 모아 둔 것도 없으면 → 화면이 Pexels 를 써요
            ai_photos.photos("PUS", cfg=cfg, folder=self.dir, gen=self.gen, today="2027-01-05")
        self.assertEqual(len(self.calls), 3)

    def test_failures_give_back_quota_and_fall_back(self):
        def bad(key, text, cfg):
            raise RuntimeError("OpenAI 429 요청이 너무 많거나 크레딧이 없어요")
        with self.assertRaises(RuntimeError) as e:
            ai_photos.photos("NGO", cfg=CFG, folder=self.dir, gen=bad, today="2027-01-05")
        self.assertIn("429", str(e.exception))
        self.assertEqual(json.loads((self.dir / "usage.json").read_text()), {"2027-01-05": 0})

    def test_needs_key_and_known_city(self):
        with self.assertRaises(LookupError):
            ai_photos.photos("KIX", cfg={}, folder=self.dir, gen=self.gen)
        with self.assertRaises(ValueError):
            ai_photos.photos("XXX", cfg=CFG, folder=self.dir, gen=self.gen)
        self.assertEqual(self.calls, [])

    def test_read_file_only_pool_names(self):
        (self.dir / "KIX").mkdir()
        (self.dir / "KIX" / "20270105_12345678_0.jpg").write_bytes(JPG)
        self.assertEqual(ai_photos.read_file("KIX", "20270105_12345678_0.jpg", self.dir), JPG)
        for arr, name in (("KIX", "../usage.json"), ("..", "x.jpg"), ("KIX", "a.png"), ("kix", "20270105_12345678_0.jpg")):
            self.assertIsNone(ai_photos.read_file(arr, name, self.dir))

    def test_generate_request_and_errors(self):
        seen = {}

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout):
            seen["body"] = json.loads(req.data)
            seen["auth"] = req.get_header("Authorization")
            return Resp(json.dumps({"data": [{"b64_json": base64.b64encode(JPG).decode()}]}).encode())
        self.assertEqual(ai_photos.generate("sk-x", "p", {}, opener), JPG)
        self.assertEqual((seen["body"]["model"], seen["body"]["size"], seen["body"]["output_format"], seen["auth"]),
                         ("gpt-image-2.6-flare", "1024x1536", "jpeg", "Bearer sk-x"))

        def deny(req, timeout):
            raise urllib.error.HTTPError(ai_photos.API_URL, 401, "no", {}, io.BytesIO(b'{"error":{"message":"Incorrect API key"}}'))
        with self.assertRaises(RuntimeError) as e:
            ai_photos.generate("sk-x", "p", {}, deny)
        self.assertIn("401", str(e.exception))
        self.assertNotIn("sk-x", str(e.exception))

    def test_save_key_keeps_other_settings(self):
        path = self.dir / "shorts_config.json"
        path.write_text(json.dumps({"pexels_api_key": "p"}), encoding="utf-8-sig")
        ai_photos.save_key("  sk-proj-" + "a" * 40 + " ", path)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"pexels_api_key": "p", "openai_api_key": "sk-proj-" + "a" * 40})
        with self.assertRaises(ValueError):
            ai_photos.save_key("hello", path)

    def test_every_city_has_scenes(self):
        for code in ("KIX", "FUK", "NRT", "HND", "CTS", "OKA", "NGO", "OIT", "KMJ", "UKB", "HIJ", "FSZ", "MYJ", "TAK", "KOJ", "KKJ",
                     "SDJ", "HSG", "YGJ", "ICN", "GMP", "PUS", "TAE", "CJJ"):
            self.assertIn(code, ai_photos.SCENES)


if __name__ == "__main__":
    unittest.main()
