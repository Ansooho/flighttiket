# -*- coding: utf-8 -*-
"""
일본 출발 -> 한국 도착 방향 테스트. 네트워크 없이 돕니다.

- 검색 스크립트: --direction jp 면 출발 = 일본 공항, 도착 = 한국 공항. 저장 키·DB 행은 예전과 같은 dep|arr 형식.
- 공항 이름·알림·CSV 가 양쪽 방향 모두 이름으로 나오는지.
- PC 검색 화면 서버(flight_ui.py)가 방향을 받아 맞는 공항만 검색하는지.
- 폰 대시보드·PC 화면에 한국/일본 탭이 있는지.

실행 (저장소 폴더에서):
    python -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import db_sync  # noqa: E402
import flight_ui  # noqa: E402
import naver_flights_japan as nf  # noqa: E402


def next_monday():
    t = date.today()
    return t + timedelta(days=7 + (7 - t.weekday()) % 7)


class DirectionTests(unittest.TestCase):
    def test_direction_of(self):
        self.assertEqual(nf.direction_of("ICN"), "kr")
        self.assertEqual(nf.direction_of("FUK"), "jp")
        self.assertEqual(nf.direction_of("XXX"), "kr")  # 모르는 공항은 예전처럼 한국 출발로

    def test_airports_swap(self):
        kr_from, kr_to = nf.airports_for("kr")
        jp_from, jp_to = nf.airports_for("jp")
        self.assertEqual((jp_from, jp_to), (kr_to, kr_from))
        self.assertIn("FUK", jp_from)
        self.assertIn("ICN", jp_to)

    def test_labels_both_ways(self):
        self.assertEqual(nf.airport_label("FUK"), "후쿠오카(FUK)")
        self.assertEqual(nf.airport_label("PUS"), "부산(PUS)")
        self.assertEqual(nf.airport_label("ICN", nf.DOMESTIC_AIRPORTS), "인천(ICN)")  # 예전 호출 방식도 그대로

    def test_payload_and_link_swap_cleanly(self):
        d = date(2027, 1, 15)
        p = nf.build_payload("FUK", "ICN", d, d + timedelta(days=2))
        out, back = p["itineraries"]
        self.assertEqual((out["departureLocationCode"], out["arrivalLocationCode"], out["departureDate"]),
                         ("FUK", "ICN", "20270115"))
        self.assertEqual((back["departureLocationCode"], back["arrivalLocationCode"], back["departureDate"]),
                         ("ICN", "FUK", "20270117"))
        self.assertEqual(p["flightFilter"]["filter"]["departureAirports"], [["FUK"], []])
        self.assertEqual(p["flightFilter"]["filter"]["arrivalAirports"], [[], ["FUK"]])
        self.assertTrue(nf.build_referer("FUK", "ICN", d, d + timedelta(days=2)).startswith(
            "https://flight.naver.com/flights/international/FUK:airport-ICN:airport-20270115/ICN:airport-FUK:airport-20270117"))

    def test_links_by_direction(self):
        d = date(2027, 1, 17)
        sky = "https://www.skyscanner.jp/transport/flights/fuk/icn/270117/270119/?adultsv2=1&cabinclass=economy&rtn=1&preferdirects=true"
        self.assertEqual(nf.build_skyscanner_link("FUK", "ICN", d, d + timedelta(days=2)), sky)
        self.assertEqual(nf.build_link("FUK", "ICN", d, d + timedelta(days=2)), sky)  # 일본 출발: 스카이스캐너 일본판
        self.assertEqual(nf.build_link("ICN", "FUK", d, d + timedelta(days=2)),       # 한국 출발: 네이버 그대로
                         nf.build_referer("ICN", "FUK", d, d + timedelta(days=2)))

    def test_progress_keys_do_not_collide(self):
        d = date(2027, 1, 15)
        self.assertNotEqual(nf.task_key("ICN", "FUK", 2, d), nf.task_key("FUK", "ICN", 2, d))

    def test_results_have_direction_and_names(self):
        d = next_monday()  # 월 출발 2박 = 평일
        progress = {
            nf.task_key("ICN", "FUK", 2, d): {"price": 100000, "out_flight": "A", "in_flight": "B", "scanned_at": "2026-12-15T09:00:00"},
            nf.task_key("FUK", "ICN", 2, d): {"price": 90000, "out_flight": "C", "in_flight": "D", "scanned_at": "2026-12-15T09:00:00"},
        }
        rows = nf.build_results_from_progress(progress, 200000, 150000)
        self.assertEqual([(r["방향"], r["출발공항"], r["도착공항"]) for r in rows], [
            ("일본 출발 → 한국", "후쿠오카(FUK)", "인천(ICN)"),
            ("한국 출발 → 일본", "인천(ICN)", "후쿠오카(FUK)"),
        ])
        self.assertTrue(rows[0]["스카이스캐너 링크"].startswith("https://www.skyscanner.jp/transport/flights/fuk/icn/"))
        self.assertEqual(rows[1]["스카이스캐너 링크"], "")

    def test_notify_names_japan_departure(self):
        d = date(2027, 1, 18)  # 월
        progress = {nf.task_key("KIX", "GMP", 2, d): {"price": 88000}}
        _, msg = nf.build_notify_message(progress, [("KIX", "GMP", 2, d)], 200000, 150000, today=date(2027, 1, 10))
        self.assertIn("1. 88,000원 오사카→김포 1/18(월) 2박", msg)

    def test_db_rows_keep_same_shape(self):
        progress = {nf.task_key("FUK", "ICN", 2, date(2027, 1, 15)): {"price": 90000, "scanned_at": "2026-12-15T09:00:00"}}
        rows = db_sync.build_rows(progress)
        self.assertEqual(rows[0]["dep"], "FUK")
        self.assertEqual(rows[0]["arr"], "ICN")
        self.assertEqual(set(rows[0]), {"dep", "arr", "nights", "dep_date", "price", "out_flight", "in_flight", "scanned_at"})

    def test_direction_option_picks_default_airports(self):
        seen = {}

        def fake_scan(*a, **k):
            raise SystemExit(0)

        argv = ["naver_flights_japan.py", "--direction", "jp", "--days", "1", "--max-calls", "0",
                "--no-db-sync", "--no-notify"]
        with mock.patch.object(sys, "argv", argv):
            args = nf.parse_args()
        self.assertEqual(args.direction, "jp")
        with mock.patch.object(sys, "argv", ["x"]):
            self.assertEqual(nf.parse_args().direction, "kr")  # 기본은 예전처럼 한국 출발
        self.assertEqual(seen, {})


class UiServerTests(unittest.TestCase):
    BODY = {"nights": [2, 3], "days_ahead": 1, "days": 30, "weekend_max": 200000, "weekday_max": 150000, "workers": 3}

    def arg(self, cmd, name):
        return cmd[cmd.index(name) + 1]

    def test_korea_tab_like_before(self):
        cmd = flight_ui.build_command(dict(self.BODY, airports=["ICN", "FUK"], destinations=["FUK", "ICN"]))
        self.assertEqual(self.arg(cmd, "--direction"), "kr")
        self.assertEqual(self.arg(cmd, "--airports"), "ICN")  # 한국 탭은 출발에 한국 공항만
        self.assertEqual(self.arg(cmd, "--destinations"), "FUK")

    def test_japan_tab(self):
        cmd = flight_ui.build_command(dict(self.BODY, direction="jp", airports=["FUK", "ICN"], destinations=["ICN", "FUK"]))
        self.assertEqual(self.arg(cmd, "--direction"), "jp")
        self.assertEqual(self.arg(cmd, "--airports"), "FUK")  # 일본 탭은 출발에 일본 공항만
        self.assertEqual(self.arg(cmd, "--destinations"), "ICN")
        with self.assertRaises(ValueError):
            flight_ui.build_command(dict(self.BODY, direction="jp", airports=["ICN"], destinations=["FUK"]))
        with self.assertRaises(ValueError):
            flight_ui.build_command(dict(self.BODY, direction="us", airports=["ICN"], destinations=["FUK"]))

    def test_results_carry_direction(self):
        d = next_monday()
        progress = {
            nf.task_key("ICN", "FUK", 2, d): {"price": 100000, "scanned_at": "2026-12-15T09:00:00"},
            nf.task_key("FUK", "ICN", 2, d): {"price": 90000, "scanned_at": "2026-12-15T09:00:00"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "progress.json"
            f.write_text(json.dumps(progress), encoding="utf-8")
            with mock.patch.object(flight_ui.search, "PROGRESS_FILE", f):
                rows = {r["dep"]: r for r in flight_ui.read_results()["rows"]}
        self.assertEqual(rows["ICN"]["dir"], "kr")
        self.assertEqual(rows["FUK"]["dir"], "jp")
        self.assertEqual((rows["FUK"]["dep_label"], rows["FUK"]["arr_label"]), ("후쿠오카(FUK)", "인천(ICN)"))
        self.assertTrue(rows["FUK"]["link"].startswith("https://www.skyscanner.jp/transport/flights/fuk/icn/"))
        self.assertTrue(rows["ICN"]["link"].startswith("https://flight.naver.com/flights/international/ICN:airport-FUK:airport-"))

    def test_japan_tab_defaults_are_swapped(self):
        d = flight_ui.ui_defaults()
        self.assertEqual(d["jp_airports"], d["destinations"])
        self.assertEqual(d["jp_destinations"], d["airports"])


class ScreensTests(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_both_screens_have_korea_japan_tabs(self):
        for name in ("japan/index.html", "ui/index.html"):
            html = self.read(name)
            self.assertIn('data-dir="kr"', html, name)
            self.assertIn('data-dir="jp"', html, name)
            self.assertIn("일본 출발 → 한국 도착", html, name)

    def test_screens_filter_by_direction(self):
        self.assertIn("dir, japan: Object.keys(JAPAN)", self.read("japan/index.html"))
        self.assertIn("dir, japan: Object.keys(cfg.japan)", self.read("ui/app.js"))
        self.assertIn('direction: dir', self.read("ui/app.js"))  # PC 검색 시작 때 방향을 보냄


if __name__ == "__main__":
    unittest.main()
