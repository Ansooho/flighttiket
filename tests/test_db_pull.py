# -*- coding: utf-8 -*-
"""GitHub 의 매일 검색이 DB 에 올린 가격을 PC 로 받아 합치기(db_sync.pull) 테스트. 네트워크 없이 돕니다."""

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import auto_shorts  # noqa: E402
import daily_search as ds  # noqa: E402
import db_sync  # noqa: E402
import flight_ui  # noqa: E402
import naver_flights_japan as nf  # noqa: E402
import top_shorts  # noqa: E402

TODAY = date.today()
DAY = TODAY + timedelta(days=30)
NOW = datetime.now().replace(hour=6, minute=30, second=0, microsecond=0).isoformat()


def db_row(dep="ICN", arr="FUK", nights=2, price=200000, scanned=NOW + "+00:00", day=DAY):
    return {"dep": dep, "arr": arr, "nights": nights, "dep_date": day.isoformat(), "price": price,
            "out_flight": "7C1", "in_flight": "7C2", "scanned_at": scanned}


class FakeServer:
    """price_history 를 page 줄씩 나눠 주는 가짜 Supabase."""

    def __init__(self, rows, page=2, status=200):
        self.rows, self.page, self.status, self.calls = rows, page, status, []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append((url, headers, params))
        off = int(params["offset"])
        r = mock.Mock(ok=self.status == 200, status_code=self.status, text="오류")
        r.json.return_value = self.rows[off:off + self.page]
        return r


class PullTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.progress = Path(tmp.name) / "data" / "progress.json"
        for p in (mock.patch.object(db_sync, "PROGRESS", self.progress),
                  mock.patch.dict("os.environ", {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_SERVICE_KEY": "sb_secret_x"})):
            p.start()
            self.addCleanup(p.stop)

    def serve(self, rows, **kw):
        srv = FakeServer(rows, **kw)
        p = mock.patch.object(db_sync.requests, "get", srv.get)
        p.start()
        self.addCleanup(p.stop)
        return srv

    def save(self, d):
        self.progress.parent.mkdir(exist_ok=True)
        self.progress.write_text(json.dumps(d), encoding="utf-8")

    def load(self):
        return json.loads(self.progress.read_text(encoding="utf-8"))

    def test_reads_every_page_and_creates_file(self):
        srv = self.serve([db_row(nights=n) for n in (2, 3, 4)])
        self.assertEqual(db_sync.pull(), 3)
        self.assertEqual([c[2]["offset"] for c in srv.calls], ["0", "2", "3"])
        self.assertEqual(self.load()[f"ICN|FUK|2|{DAY}"], {
            "price": 200000, "out_flight": "7C1", "in_flight": "7C2", "scanned_at": NOW, "from_db": True, "partial": True})

    def test_newer_scan_wins(self):
        mine = {"price": 150000, "out_flight": "A", "in_flight": "B", "scanned_at": NOW, "full_wait": True}
        old = {**mine, "scanned_at": "2026-01-01T09:00:00"}
        self.save({f"ICN|FUK|2|{DAY}": mine, f"ICN|FUK|3|{DAY}": old, f"PUS|FUK|2|{DAY}": mine})
        self.serve([db_row(nights=2), db_row(nights=3), db_row(nights=3, price=999, scanned="2026-01-02T09:00:00"), db_row(nights=4, price=None)])
        self.assertEqual(db_sync.pull(), 2)
        got = self.load()
        self.assertEqual(got[f"ICN|FUK|2|{DAY}"], mine)  # 같은 시각(내가 올린 것)은 그대로
        self.assertEqual(got[f"ICN|FUK|3|{DAY}"]["price"], 200000)
        self.assertEqual(got[f"PUS|FUK|2|{DAY}"], mine)
        self.assertIsNone(got[f"ICN|FUK|4|{DAY}"]["price"])  # 직항이 없다는 결과도 받아야 다시 검색하지 않음
        self.assertNotIn("partial", got[f"ICN|FUK|4|{DAY}"])

    def test_problems_keep_my_file(self):
        self.save({"a": 1})
        self.serve([db_row()], status=401)
        self.assertRaises(db_sync.SyncError, db_sync.pull)
        self.assertEqual(self.load(), {"a": 1})
        self.progress.write_text("{깨진", encoding="utf-8")
        self.serve([db_row()])
        self.assertRaises(db_sync.SyncError, db_sync.pull)
        self.assertEqual(self.progress.read_text(encoding="utf-8"), "{깨진")

    def test_does_not_write_while_search_runs(self):
        self.save({})
        self.serve([db_row()])
        self.assertEqual(db_sync.pull(busy=lambda: True), 0)
        self.assertEqual(self.load(), {})

    def test_pulled_rows_are_not_uploaded_again(self):
        self.serve([db_row()])
        db_sync.pull()
        self.assertEqual(db_sync.build_rows(self.load()), [])

    def test_search_skips_pulled_routes_but_rechecks_cheapest(self):
        self.serve([db_row(price=200000 + n, nights=n) for n in (2, 3, 4)])
        db_sync.pull()
        got = self.load()
        self.assertFalse(any(nf.is_stale(e, 3) for e in got.values()))
        tasks = [("ICN", "FUK", n, DAY) for n in (2, 3, 4)]
        self.assertEqual(nf.pick_exact_tasks(tasks, got, 1, 1, 1.15, 2), tasks[:2])

    def test_shorts_and_top5_use_pulled_prices(self):
        self.serve([db_row(arr=a, price=p) for a, p in (("FUK", 210000), ("KIX", 200000), ("NRT", 220000))] + [db_row("KIX", "ICN", price=190000)])
        db_sync.pull()
        rows = auto_shorts.fare_rows(self.load())
        picks = auto_shorts.pick_fares(rows, DAY, TODAY, nf.direction_of)
        self.assertEqual((picks["kr"]["arr"], picks["jp"]["price"]), ("KIX", 190000))
        with mock.patch.object(flight_ui.search, "PROGRESS_FILE", self.progress):
            v = top_shorts.view(flight_ui.search)
        self.assertEqual([(r["arr"], r["fresh"]) for r in v["items"]], [("KIX", False), ("FUK", False), ("NRT", False)])
        self.assertIsNotNone(v["row"])

    def test_screen_pulls_at_most_every_ten_minutes(self):
        with mock.patch.object(flight_ui, "_pulled_at", None), mock.patch.object(db_sync, "pull", return_value=0) as pull:
            with mock.patch.object(flight_ui, "search_busy", lambda: True):
                flight_ui.pull_db()
            pull.assert_not_called()
            with mock.patch.object(flight_ui, "search_busy", lambda: False):
                flight_ui.pull_db()
                flight_ui.pull_db()
            pull.assert_called_once()


class DailyTests(unittest.TestCase):
    def run_day(self, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        cmds = []
        with mock.patch.object(ds, "DATA_DIR", data), mock.patch.object(ds, "STATE_FILE", data / "s.json"), \
                mock.patch.object(ds, "LOG_FILE", data / "l.log"), mock.patch.object(ds, "RUNNING_FILE", data / "r"), \
                mock.patch.object(ds, "ui_search_running", lambda: False), \
                mock.patch.object(ds, "run_logged", lambda cmd: cmds.append(cmd) or 0):
            self.assertEqual(ds.run_today(update=False, today=TODAY, **kw), 0)
        return [Path(c[2]).name for c in cmds], cmds

    def test_pc_pulls_before_search(self):
        names, cmds = self.run_day()
        self.assertEqual(names[:2], ["db_sync.py", "naver_flights_japan.py"])
        self.assertIn("--pull", cmds[0])
        self.assertIn("auto_shorts.py", names)

    def test_search_only_does_nothing_else(self):
        names, cmds = self.run_day(search_only=True)
        self.assertEqual(names, ["naver_flights_japan.py"])
        self.assertIn("--no-notify", cmds[0])


if __name__ == "__main__":
    unittest.main()
