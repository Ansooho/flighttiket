# -*- coding: utf-8 -*-
"""
인천 -> 라오스 직항 검색(laos_flights.py) 테스트. 네트워크 없이 돕니다.

실행 (저장소 폴더에서):
    python -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import laos_flights as lf  # noqa: E402
import naver_flights_japan as nf  # noqa: E402

TODAY = date(2027, 1, 10)
NOW = datetime(2027, 1, 10, 3, 40)


class PlanTest(unittest.TestCase):
    def test_new_dates_first_nearest_first(self):
        tasks = lf.plan({}, TODAY, NOW, ["VTE", "LPQ"], [3, 4], from_day=3, days=5, max_calls=3)
        self.assertEqual(tasks, [("LPQ", 3, date(2027, 1, 13)), ("LPQ", 4, date(2027, 1, 13)), ("VTE", 3, date(2027, 1, 13))])

    def test_fresh_entries_skipped_old_ones_after_new(self):
        d = date(2027, 1, 13)
        prog = {
            lf.key_of("VTE", 3, d): {"price": 500000, "scanned_at": (NOW - timedelta(days=1)).isoformat()},   # 신선함
            lf.key_of("VTE", 4, d): {"price": 520000, "scanned_at": (NOW - timedelta(days=3)).isoformat()},   # 오래됨
            lf.key_of("PKZ", 3, d): {"price": None, "scanned_at": (NOW - timedelta(days=3)).isoformat()},     # 직항 없음, 아직 7일 안 됨
        }
        tasks = lf.plan(prog, TODAY, NOW, ["VTE", "PKZ"], [3, 4], from_day=3, days=1, max_calls=10)
        self.assertNotIn(("VTE", 3, d), tasks)
        self.assertNotIn(("PKZ", 3, d), tasks)
        self.assertEqual(tasks[-1], ("VTE", 4, d))  # 한 번도 안 본 것 뒤에
        self.assertIn(("PKZ", 4, d), tasks)

    def test_empty_route_rechecked_after_a_week(self):
        e = {"price": None, "scanned_at": (NOW - timedelta(days=7)).isoformat()}
        self.assertTrue(lf.is_due(e, NOW))
        self.assertFalse(lf.is_due({"price": None, "scanned_at": (NOW - timedelta(days=6)).isoformat()}, NOW))
        self.assertTrue(lf.is_due({"price": 1, "scanned_at": (NOW - timedelta(days=2)).isoformat()}, NOW))
        self.assertTrue(lf.is_due(None, NOW))

    def test_same_key_as_japan_search(self):
        d = date(2027, 2, 1)
        self.assertEqual(lf.key_of("VTE", 4, d), nf.task_key("ICN", "VTE", 4, d))


class SaveLoadTest(unittest.TestCase):
    def test_round_trip_drops_past_dates(self):
        prog = {
            lf.key_of("VTE", 4, date(2027, 1, 20)): {"price": 480000, "out_flight": "LJ115 19:45-23:20",
                                                    "in_flight": "LJ116 00:20-07:50+1", "scanned_at": NOW.isoformat(), "partial": True},
            lf.key_of("LPQ", 3, date(2027, 1, 20)): {"price": None, "out_flight": "", "in_flight": "", "scanned_at": NOW.isoformat()},
            lf.key_of("VTE", 3, date(2027, 1, 5)): {"price": 400000, "scanned_at": NOW.isoformat()},  # 지난 날짜
        }
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "laos" / "prices.json"
            lf.save(p, prog, TODAY, NOW)
            doc = json.loads(p.read_text(encoding="utf-8"))
            self.assertTrue(doc["nonstop_only"])
            self.assertEqual(len(doc["rows"]), 2)
            vte = [r for r in doc["rows"] if r["arr"] == "VTE"][0]
            self.assertEqual(vte["ret_date"], "2027-01-24")
            self.assertTrue(vte["partial"])
            back = lf.load(p)
            self.assertEqual(back[lf.key_of("VTE", 4, date(2027, 1, 20))]["price"], 480000)
            self.assertIsNone(back[lf.key_of("LPQ", 3, date(2027, 1, 20))]["price"])

    def test_missing_or_broken_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(lf.load(Path(tmp) / "none.json"), {})
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual(lf.load(bad), {})


class MainTest(unittest.TestCase):
    def test_searches_nonstop_and_saves(self):
        calls = []

        def fake_search(session, dep, arr, nights, d, progress, quick_seconds=0, report=None):
            calls.append((dep, arr, nights, d))
            progress[nf.task_key(dep, arr, nights, d)] = nf.make_progress_entry(
                {"price": 450000 + nights, "out_flight": "TW101", "in_flight": "TW102"} if arr == "VTE" else None)
            report("ok")
            return None, True

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(nf, "create_session", return_value=object()), \
                mock.patch.object(nf, "search_one_date", side_effect=fake_search):
            out = Path(tmp) / "p.json"
            code = lf.main(["--out", str(out), "--max-calls", "6", "--days", "1", "--airports", "VTE,PKZ"])
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 6)
            self.assertTrue(all(c[0] == "ICN" for c in calls))
            rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
            self.assertEqual(sum(1 for r in rows if r["price"]), 3)
        # 직항만 찾는 요청인지 (일본 검색과 같은 요청을 씀)
        self.assertTrue(nf.build_payload("ICN", "VTE", date(2027, 2, 1), date(2027, 2, 5))["isNonstop"])
        self.assertIn("isDirect=true", nf.build_referer("ICN", "VTE", date(2027, 2, 1), date(2027, 2, 5)))


if __name__ == "__main__":
    unittest.main()


class CountryTabsTest(unittest.TestCase):
    """웹 페이지 왼쪽 나라별 탭: ui/countries.js 의 나라마다 그 폴더에 페이지가 있고, 그 페이지가 탭을 불러요."""

    def test_every_country_has_its_page(self):
        import re
        js = (ROOT / "ui" / "countries.js").read_text(encoding="utf-8")
        ids = re.findall(r'^\s+\{ id: "(\w+)"', js, re.M)
        self.assertEqual(ids[:2], ["japan", "laos"])
        root = (ROOT / "index.html").read_text(encoding="utf-8")
        for cid in ids:
            page = (ROOT / cid / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'<script src="../ui/countries.js" data-country="{cid}"></script>', page)
            self.assertIn(f'"{cid}"', root)  # 첫 화면이 마지막에 본 나라로 보낼 수 있게

    def test_old_addresses_still_work(self):
        self.assertIn('url=laos/', (ROOT / "laos.html").read_text(encoding="utf-8"))
        root = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("location.replace(", root)
        self.assertIn('href="privacy.html"', root)  # 구글 로그인 검토용 첫 화면 링크는 그대로
