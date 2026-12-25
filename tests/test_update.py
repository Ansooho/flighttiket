# -*- coding: utf-8 -*-
"""update_from_github.py: 진짜 git 저장소(임시 폴더)로 업데이트를 돌려 본다."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import update_from_github as up  # noqa: E402


def g(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a], cwd=cwd, check=True, capture_output=True)


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.src, self.pc = t / "src", t / "pc"
        self.src.mkdir()
        g(self.src, "init", "-q", "-b", "main")
        (self.src / "app.py").write_text("old", encoding="utf-8")
        (self.src / "shorts_config.example.json").write_text("{}", encoding="utf-8")
        g(self.src, "add", "."); g(self.src, "commit", "-qm", "1")
        g(t, "clone", "-q", str(self.src), str(self.pc))
        (self.src / "app.py").write_text("new", encoding="utf-8")
        g(self.src, "commit", "-qam", "2")
        self.patches = [mock.patch.object(up, "HERE", self.pc), mock.patch.object(up, "NOTE_FILE", self.pc / "data" / "update_note.txt")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def run_update(self):
        up.main()
        return (self.pc / "app.py").read_text(encoding="utf-8"), up.NOTE_FILE.read_text(encoding="utf-8")

    def test_plain(self):
        self.assertEqual(self.run_update(), ("new", ""))
        self.assertEqual(self.run_update(), ("new", ""))  # 이미 최신

    def test_renamed_example_does_not_block(self):
        (self.pc / "shorts_config.example.json").rename(self.pc / "shorts_config.json")
        self.assertEqual(self.run_update(), ("new", ""))
        self.assertTrue((self.pc / "shorts_config.example.json").exists())
        self.assertTrue((self.pc / "shorts_config.json").exists())

    def test_edited_example_is_kept_in_backup(self):
        (self.pc / "shorts_config.example.json").write_text('{"k": 1}', encoding="utf-8")
        self.assertEqual(self.run_update(), ("new", ""))
        self.assertEqual([f.read_text(encoding="utf-8") for f in (self.pc / "backup").iterdir()], ['{"k": 1}'])

    def test_edited_code_still_blocks_and_says_why(self):
        (self.pc / "app.py").write_text("mine", encoding="utf-8")
        code, note = self.run_update()
        self.assertEqual(code, "mine")
        self.assertIn("app.py", note)


if __name__ == "__main__":
    unittest.main()
