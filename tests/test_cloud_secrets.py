#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PC 의 로그인 정보를 GitHub 비밀값 하나로 묶고(cloud_secrets.py) 서버에서 다시 푸는 것."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import cloud_secrets as cs  # noqa: E402

TOKEN = {"client_id": "CID", "client_secret": "CSEC", "refresh_token": "RTOK", "channel": {"id": "UC1", "title": "항아리"}}


class CloudSecretsTests(unittest.TestCase):
    def folder(self, files):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for n, v in files.items():
            (Path(t.name) / n).write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8-sig")  # 메모장 저장 모양
        return Path(t.name)

    def test_round_trip_and_masks(self):
        files = {"youtube_token.json": TOKEN, "youtube_token_jp.json": {**TOKEN, "refresh_token": "RJP"},
                 "shorts_config.json": {"elevenlabs_api_key": "sk_1"}, "settings.json": {"x": 1}}
        value, found, missing = cs.pack(self.folder(files))
        self.assertEqual((missing, "\n" in value), ([], False))
        self.assertNotIn("settings.json", found)
        out, dest = [], self.folder({})
        names = cs.unpack(value + "\r\n", dest, {"SUPABASE_URL": "https://x", "SUPABASE_SERVICE_KEY": "sb_secret_1\n"}, out.append)
        self.assertEqual(cs.read(dest / "youtube_token_jp.json")["refresh_token"], "RJP")
        self.assertEqual(cs.read(dest / "youtube_token.json")["channel"]["title"], "항아리")
        self.assertEqual(cs.read(dest / "supabase_config.json"), {"url": "https://x", "service_key": "sb_secret_1"})
        self.assertIn("supabase_config.json", names)
        for secret in ("CID", "CSEC", "RTOK", "RJP", "sk_1", "sb_secret_1"):
            self.assertIn("::add-mask::" + secret, out)

    def test_missing_login_and_bad_value(self):
        _, _, missing = cs.pack(self.folder({"youtube_token.json": TOKEN}))
        self.assertEqual(missing, ["youtube_token_jp.json"])
        for bad in ("", "abc", "비밀"):
            with self.assertRaises(ValueError):
                cs.unpack(bad, self.folder({}), {}, lambda m: None)


if __name__ == "__main__":
    unittest.main()
