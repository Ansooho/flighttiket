# -*- coding: utf-8 -*-
"""PC 검색 화면과 폰 대시보드가 결과 거르기(ui/board.js)를 같이 쓰는지, 그 코드가 맞게 도는지 확인합니다."""

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class BoardSharedTest(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_both_screens_load_board(self):
        self.assertIn('<script src="/board.js"></script>', self.read("ui/index.html"))
        self.assertIn('<script src="../ui/board.js"></script>', self.read("japan/index.html"))
        import flight_ui
        self.assertEqual(flight_ui.STATIC_FILES["/board.js"][0], "board.js")

    def test_every_screen_loads_affiliate_settings(self):
        """숙소 제휴 링크 설정(ui/affiliate.js)을 PC 화면, 폰 대시보드, 매일 자동 업로드 화면이 모두 읽어요."""
        self.assertIn('<script src="/affiliate.js"></script>', self.read("ui/index.html"))
        self.assertIn('<script src="/affiliate.js"></script>', self.read("ui/auto.html"))
        self.assertIn('<script src="/affiliate.js"></script>', self.read("ui/laos.html"))
        self.assertIn('<script src="../ui/affiliate.js"></script>', self.read("japan/index.html"))
        self.assertIn('<script src="../ui/affiliate.js"></script>', self.read("laos/index.html"))
        import flight_ui
        self.assertEqual(flight_ui.STATIC_FILES["/affiliate.js"][0], "affiliate.js")

    def test_same_conditions(self):
        pc, phone = self.read("ui/index.html"), self.read("japan/index.html")
        for el in ("chips-dep", "chips-arr", "chips-nights", "days-ahead", "days", "only-period",
                   "best-per-day", "only-today", "only-ok", "only-uploaded", "only-reels", "sort"):
            self.assertIn(f'id="{el}"', pc, el)
            self.assertIn(f'id="{el}"', phone, el)
        # 폰 기본값이 PC(settings.py 기본값)와 같아요
        import flight_settings
        d = flight_settings.DEFAULTS
        m = re.search(r"const DEF = \{(.*?)\};", phone)
        self.assertIsNotNone(m)
        defs = m.group(1)
        self.assertIn(f"nights: {d['ui_defaults']['nights']}".replace("'", ""), defs)
        self.assertIn(f"wk: {d['weekend_max_price']}", defs)
        self.assertIn(f"wd: {d['weekday_max_price']}", defs)
        self.assertIn(f"days_ahead: {d['ui_defaults']['days_ahead']}", defs)
        self.assertIn(f"days: {d['ui_defaults']['days']}", defs)
        for code, name in list(d["domestic_airports"].items()) + list(d["japan_airports"].items()):
            self.assertIn(f'{code}:"{name}"', phone, code)


@unittest.skipUnless(shutil.which("node"), "node 가 없어서 건너뜀")
class BoardJsTest(unittest.TestCase):
    def test_js(self):
        r = subprocess.run(["node", str(ROOT / "tests" / "board_js_test.js"), str(ROOT / "ui" / "board.js")],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ALL OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
