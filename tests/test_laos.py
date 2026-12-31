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
            lf.key_of("VTE", 3, date(2027, 1, 20)): {"price": None, "out_flight": "", "in_flight": "", "scanned_at": NOW.isoformat()},
            lf.key_of("LPQ", 4, date(2027, 1, 21)): {"price": 300000, "scanned_at": NOW.isoformat()},  # 뺀 공항: 페이지에 안 나와요
            lf.key_of("VTE", 3, date(2027, 1, 5)): {"price": 400000, "scanned_at": NOW.isoformat()},  # 지난 날짜
        }
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "laos" / "prices.json"
            lf.save(p, prog, TODAY, NOW)
            doc = json.loads(p.read_text(encoding="utf-8"))
            self.assertTrue(doc["nonstop_only"])
            self.assertEqual(len(doc["rows"]), 2)
            vte = [r for r in doc["rows"] if r["nights"] == 4][0]
            self.assertEqual(vte["ret_date"], "2027-01-24")
            self.assertTrue(vte["partial"])
            back = lf.load(p)
            self.assertEqual(back[lf.key_of("VTE", 4, date(2027, 1, 20))]["price"], 480000)
            self.assertIsNone(back[lf.key_of("VTE", 3, date(2027, 1, 20))]["price"])
            self.assertFalse(any(r["arr"] != "VTE" for r in doc["rows"]))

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
            code = lf.main(["--out", str(out), "--max-calls", "6", "--days", "2"])
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 6)
            self.assertTrue(all(c[0] == "ICN" for c in calls))
            rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
            self.assertEqual(sum(1 for r in rows if r["price"]), 6)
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
            self.assertIn(f'href="{cid}/"', root)  # 첫 화면에서 나라를 골라요 (PC 첫 화면과 같은 구조)
            self.assertIn('href="../"', page)  # 나라 페이지에서 첫 화면으로 ("🏠 나라 바꾸기")

    def test_old_addresses_still_work(self):
        self.assertIn('url=laos/', (ROOT / "laos.html").read_text(encoding="utf-8"))
        root = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("location.replace(", root)  # 이제 첫 화면은 나라 고르기 (다른 나라로 바로 보내지 않아요)
        self.assertIn('href="privacy.html"', root)  # 구글 로그인 검토용 첫 화면 링크는 그대로

    def test_phone_laos_matches_pc_screen(self):
        """폰 라오스 화면: PC 라오스 화면과 같은 메뉴 셋, 로그인, 영상 만들기·유튜브·인스타 (일본 폰 화면과 같은 Supabase)."""
        page = (ROOT / "laos" / "index.html").read_text(encoding="utf-8")
        for tab in ("search", "top", "photos"):
            self.assertIn(f'data-tab="{tab}"', page)
        for part in ('<form id="login"', '<dialog id="vd">', '<script src="../ui/shorts.js"></script>', "window.ytMake(",
                     "window.IG.use(", 'UPLOADS.use(logBackend("shorts_uploads"', 'REELS.use(logBackend("reels_uploads"',
                     'fnJson("city_photos"', "🏠 나라 바꾸기", "laos-data/laos/prices.json"):
            self.assertIn(part, page)
        self.assertNotIn("sb_secret_", page)
        japan = (ROOT / "japan" / "index.html").read_text(encoding="utf-8")
        key = 'const SUPABASE_ANON_KEY = "'
        self.assertEqual(page.split(key)[1].split('"')[0], japan.split(key)[1].split('"')[0])  # 같은 계정·같은 기록


class PcLaosScreenTest(unittest.TestCase):
    """PC 검색 화면: / 는 나라 고르기, /japan 은 예전 화면, /laos 는 라오스 화면 (flight_ui.py)."""

    def setUp(self):
        import flight_ui
        self.ui = flight_ui

    def test_routes(self):
        f = self.ui.STATIC_FILES
        self.assertEqual(f["/"][0], "home.html")
        self.assertEqual(f["/japan"][0], "index.html")
        self.assertEqual(f["/laos"][0], "laos.html")
        home = (ROOT / "ui" / "home.html").read_text(encoding="utf-8")
        self.assertIn('href="/japan"', home)
        self.assertIn('href="/laos"', home)
        laos = (ROOT / "ui" / "laos.html").read_text(encoding="utf-8")
        for tab in ("search", "top", "photos"):
            self.assertIn(f'data-tab="{tab}"', laos)
        for ref in ("/board.js", "/laos.js", "/style.css"):
            self.assertIn(ref, f)
        self.assertNotIn("laos", (ROOT / "ui" / "index.html").read_text(encoding="utf-8").split("</nav>")[0].replace("aria-label", ""))

    def test_laos_command(self):
        cmd = self.ui.laos_command({"airports": ["VTE", "XXX"], "nights": [4, 3], "from_day": 3, "days": 30, "max_calls": 50})
        self.assertIn("laos_flights.py", cmd[2])
        self.assertEqual(cmd[cmd.index("--airports") + 1], "VTE")
        self.assertEqual(cmd[cmd.index("--nights") + 1], "3,4")
        with self.assertRaises(ValueError):
            self.ui.laos_command({"airports": [], "nights": [3]})
        with self.assertRaises(ValueError):
            self.ui.laos_command({"airports": ["VTE"], "nights": [3], "max_calls": 9999})

    def test_results_merge_newer_wins(self):
        d = (date.today() + timedelta(days=10)).isoformat()
        web = {"updated_at": "w", "rows": [{"dep": "ICN", "arr": "VTE", "nights": 4, "dep_date": d, "price": 500000, "scanned_at": "2027-01-01T03:00:00"}]}
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "l.json"
            local.write_text(json.dumps({"updated_at": "p", "rows": [
                {"dep": "ICN", "arr": "VTE", "nights": 4, "dep_date": d, "price": 480000, "scanned_at": "2027-01-01T09:00:00"}]}), encoding="utf-8")

            class Resp:
                def __enter__(self): return self
                def __exit__(self, *a): return False
                def read(self): return json.dumps(web).encode("utf-8")

            with mock.patch.object(self.ui, "LAOS_FILE", local), \
                    mock.patch.object(self.ui.urllib.request, "urlopen", return_value=Resp()):
                out = self.ui.laos_results()
        self.assertEqual(len(out["rows"]), 1)
        self.assertEqual(out["rows"][0]["price"], 480000)
        self.assertTrue(out["rows"][0]["pc"])

    def test_photo_cities_split_by_country(self):
        import city_photos
        with mock.patch.object(city_photos, "photos", return_value={"count": 0}):
            laos = [c["arr"] for c in city_photos.counts(st=False, country="laos")]
            japan = [c["arr"] for c in city_photos.counts(st=False)]
        self.assertEqual(laos, ["VTE"])
        self.assertNotIn("VTE", japan)
        self.assertIn("KIX", japan)

    def test_auto_search_waits_for_laos_search(self):
        import daily_search

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps({"running": False, "laos_running": True}).encode("utf-8")

        with mock.patch.object(daily_search.urllib.request, "urlopen", return_value=Resp()):
            self.assertTrue(daily_search.ui_search_running())


class LaosShortsTest(unittest.TestCase):
    """라오스 화면의 [동영상 만들기]: 일본 화면과 같은 ui/shorts.js 를 쓰고, 라오스 도시 이야기·문구가 있어요."""

    def test_page_has_video_dialog_and_button(self):
        laos = (ROOT / "ui" / "laos.html").read_text(encoding="utf-8")
        self.assertIn('<dialog id="vd">', laos)
        self.assertLess(laos.index('<script src="/shorts.js">'), laos.index('<script src="/laos.js">'))
        js = (ROOT / "ui" / "laos.js").read_text(encoding="utf-8")
        self.assertIn("window.ytMake(", js)
        self.assertIn("동영상 만들기", js)
        # 인스타그램 릴스: 일본 화면과 같은 계정, 같은 PC 서버 주소로 올리고 기록해요
        self.assertIn("window.IG.use(", js)
        self.assertIn('"/api/instagram?"', js)
        self.assertIn('window.REELS.use({ how: "pc", load: () => api("/api/reels_uploads")', js)
        self.assertIn("window.REELS.badge(r)", js)
        shorts = (ROOT / "ui" / "shorts.js").read_text(encoding="utf-8")
        ig = shorts[shorts.index("const IG = (() => {"):]
        self.assertIn('const dirOf = (r) => (SHORTS.toKorea(r) ? "jp" : "kr");', ig[:1500])  # 라오스 영상은 한국어("kr") 인스타 계정
        for page in ("ui/laos.html", "ui/index.html"):
            self.assertIn("🏠 나라 바꾸기", (ROOT / page).read_text(encoding="utf-8"))

    def test_story_and_wording(self):
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("node 가 없어요")
        r = subprocess.run(["node", str(ROOT / "tests" / "laos_shorts_js_test.js"), str(ROOT / "ui" / "shorts.js")],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)

    def test_nights_4_to_7_everywhere(self):
        """라오스 숙박은 4~7박: 검색 기본값, PC·폰 화면의 숙박 칩이 같아요."""
        import re
        self.assertEqual(lf.NIGHTS_DEFAULT, [4, 5, 6, 7])
        pc = (ROOT / "ui" / "laos.js").read_text(encoding="utf-8")
        phone = (ROOT / "laos" / "index.html").read_text(encoding="utf-8")
        for src in (pc, phone):
            self.assertEqual(re.search(r"const NIGHTS = \[([\d, ]+)\]", src).group(1), "4, 5, 6, 7")
        self.assertIn("nights: [4, 5, 6, 7]", pc)

    def test_phone_page_runs(self):
        """폰 라오스 페이지 스크립트를 가짜 브라우저로 돌려서 결과 줄, TOP 5, 동영상 만들기 버튼을 확인해요."""
        import re
        import shutil
        import subprocess
        import tempfile
        if not shutil.which("node"):
            self.skipTest("node 가 없어요")
        page = (ROOT / "laos" / "index.html").read_text(encoding="utf-8")
        script = re.findall(r"<script>\n(.*?)</script>", page, re.S)[-1]
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "page.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run(["node", str(ROOT / "tests" / "phone_laos_js_test.js"), str(ROOT / "ui" / "board.js"),
                                str(ROOT / "ui" / "shorts.js"), str(f)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)
