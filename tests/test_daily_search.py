# -*- coding: utf-8 -*-
"""
하루 한 번 자동 검색(daily_search.py)과 검색 스크립트의 --pairs 테스트. 네트워크 없이 돕니다.

실행 (저장소 폴더에서):
    python -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import daily_search as ds  # noqa: E402
import flight_settings  # noqa: E402
import flight_ui  # noqa: E402
import naver_flights_japan as nf  # noqa: E402

ORIGINS = ["ICN", "GMP", "PUS", "TAE", "CJJ"]
DESTS = ["FUK", "KIX", "NRT", "CTS", "OKA", "NGO", "OIT", "KMJ"]


class PickPairsTests(unittest.TestCase):
    def test_first_day_one_destination_per_origin_spread_out(self):
        pairs = ds.pick_pairs(ORIGINS, DESTS, {})
        self.assertEqual(pairs, [("ICN", "FUK"), ("GMP", "KIX"), ("PUS", "NRT"), ("TAE", "CTS"), ("CJJ", "OKA")])

    def test_next_day_moves_each_origin_to_next_destination(self):
        state = ds.advance({}, ds.pick_pairs(ORIGINS, DESTS, {}), date(2026, 12, 17), "ok")
        self.assertEqual(ds.pick_pairs(ORIGINS, DESTS, state),
                         [("ICN", "KIX"), ("GMP", "NRT"), ("PUS", "CTS"), ("TAE", "OKA"), ("CJJ", "NGO")])

    def test_full_cycle_covers_every_combination_once(self):
        state, seen = {}, []
        for i in range(len(DESTS)):
            pairs = ds.pick_pairs(ORIGINS, DESTS, state)
            self.assertEqual([d for d, _ in pairs], ORIGINS)  # 출발 공항마다 정확히 하나
            seen += pairs
            state = ds.advance(state, pairs, date(2026, 12, 17 + i), "ok")
        self.assertEqual(sorted(seen), sorted((o, d) for o in ORIGINS for d in DESTS))
        self.assertEqual(ds.pick_pairs(ORIGINS, DESTS, state), ds.pick_pairs(ORIGINS, DESTS, {}))  # 한 바퀴 뒤 처음으로

    def test_failed_or_skipped_run_keeps_same_pairs(self):
        pairs = ds.pick_pairs(ORIGINS, DESTS, {})
        for result in ("error_1", "skipped_ui_busy"):
            state = ds.advance({}, pairs, date(2026, 12, 17), result)
            self.assertEqual(ds.pick_pairs(ORIGINS, DESTS, state), pairs)
            self.assertFalse(ds.already_ran(state, date(2026, 12, 17)))

    def test_removed_destination_and_new_origin(self):
        state = {"last": {"ICN": "OIT", "XXX": "FUK"}}
        pairs = ds.pick_pairs(["ICN", "GMP"], ["FUK", "KIX"], state)
        self.assertEqual(pairs, [("ICN", "FUK"), ("GMP", "KIX")])  # OIT 가 빠졌으면 순서대로 시작

    def test_more_origins_than_destinations(self):
        self.assertEqual(ds.pick_pairs(ORIGINS, ["FUK", "KIX"], {}),
                         [("ICN", "FUK"), ("GMP", "KIX"), ("PUS", "FUK"), ("TAE", "KIX"), ("CJJ", "FUK")])

    def test_empty_lists(self):
        self.assertEqual(ds.pick_pairs([], DESTS, {}), [])
        self.assertEqual(ds.pick_pairs(ORIGINS, [], {}), [])

    def test_already_ran(self):
        state = ds.advance({}, [("ICN", "FUK")], date(2026, 12, 17), "ok")
        self.assertTrue(ds.already_ran(state, date(2026, 12, 17)))
        self.assertFalse(ds.already_ran(state, date(2026, 12, 18)))

    def test_search_command(self):
        today = date(2026, 12, 17)
        cmd = ds.build_search_command([("ICN", "FUK"), ("GMP", "KIX")], date(2027, 1, 16), date(2027, 1, 23), today,
                                      {"max_calls": 300}, [2, 3], python="py")
        self.assertEqual(cmd[0], "py")
        self.assertEqual(cmd[cmd.index("--pairs") + 1], "ICN:FUK,GMP:KIX")
        self.assertEqual(cmd[cmd.index("--nights") + 1], "2,3")
        self.assertEqual(cmd[cmd.index("--days-ahead") + 1], "30")
        self.assertEqual(cmd[cmd.index("--days") + 1], "8")
        self.assertEqual(cmd[cmd.index("--max-calls") + 1], "300")
        self.assertIn("--full-scan", cmd)
        self.assertNotIn("--no-db-sync", cmd)  # Supabase 자동 업로드는 평소처럼
        self.assertNotIn("--no-notify", cmd)
        self.assertIn("--no-notify", ds.build_search_command([("ICN", "FUK")], today, today, today,
                                                             {"max_calls": 1}, [2], notify=False))


CFG = {"time": "09:00", "horizon_days": 30, "days": 0, "max_calls": 300}
DAY0 = date(2026, 12, 16)  # 이날 모든 노선을 다음 날부터 30일치 검색했다고 가정 (12/17~1/15)


def day(n):
    return DAY0 + timedelta(days=n)


class WindowTests(unittest.TestCase):
    def test_only_dates_past_30_days(self):
        self.assertEqual(ds.search_window(("ICN", "FUK"), day(1), CFG, 8, {}), (day(31), day(38)))

    def test_fills_gap_after_yesterdays_30_day_search(self):
        furthest = {("ICN", "FUK"): day(30)}  # 어제 검색: 12/17 ~ 1/15
        self.assertEqual(ds.search_window(("ICN", "FUK"), day(1), CFG, 8, furthest), (day(31), day(38)))
        furthest = {("ICN", "OKA"): day(30)}  # 첫 바퀴에서 5일째 차례가 온 노선은 1/16부터
        self.assertEqual(ds.search_window(("ICN", "OKA"), day(5), CFG, 8, furthest), (day(31), day(42)))

    def test_already_covered_further_starts_at_30_days(self):
        furthest = {("ICN", "FUK"): day(80)}  # 검색 화면에서 멀리까지 봐 둔 경우: 30일째부터 (최근 것은 캐시로 건너뜀)
        self.assertEqual(ds.search_window(("ICN", "FUK"), day(1), CFG, 8, furthest), (day(31), day(38)))

    def test_old_data_does_not_pull_in_near_dates(self):
        furthest = {("ICN", "FUK"): day(-5)}  # 오래전 검색만 있으면 가까운 날짜를 다시 보지 않음
        self.assertEqual(ds.search_window(("ICN", "FUK"), day(1), CFG, 8, furthest), (day(31), day(38)))

    def test_days_and_horizon_settings(self):
        cfg = dict(CFG, horizon_days=45, days=3)
        self.assertEqual(ds.search_window(("ICN", "FUK"), day(1), cfg, 8, {}), (day(46), day(48)))

    def test_rotation_keeps_dates_contiguous_for_every_route(self):
        """어제 30일치 검색 뒤 매일 돌리면, 어느 노선이든 검색한 날짜가 빈틈 없이 이어진다."""
        state, furthest, covered = {}, {}, {}
        for o in ORIGINS:
            for d in DESTS:
                furthest[(o, d)] = day(30)
                covered[(o, d)] = {day(i) for i in range(1, 31)}
        for n in range(1, 25):  # 3바퀴
            pairs = ds.pick_pairs(ORIGINS, DESTS, state)
            for s, e, routes in ds.plan_runs(pairs, day(n), CFG, len(DESTS), furthest):
                for r in routes:
                    k = s
                    while k <= e:
                        covered[r].add(k)
                        k += timedelta(days=1)
                    furthest[r] = max(furthest[r], e)
            state = ds.advance(state, pairs, day(n), "ok")
        for r, dates in covered.items():
            self.assertEqual(len(dates), (max(dates) - min(dates)).days + 1, r)  # 빈 날짜 없음
            self.assertGreaterEqual(max(dates), day(24 + 30), r)  # 오늘(24일째)+30일까지는 늘 덮여 있음

    def test_plan_runs_groups_same_window(self):
        pairs = [("ICN", "FUK"), ("GMP", "KIX"), ("PUS", "NRT")]
        runs = ds.plan_runs(pairs, day(1), CFG, 8, {("PUS", "NRT"): day(28)})
        self.assertEqual(runs, [(day(29), day(38), [("PUS", "NRT")]),
                                (day(31), day(38), [("ICN", "FUK"), ("GMP", "KIX")])])

    def test_furthest_scanned_reads_progress(self):
        tmp = Path(tempfile.mkdtemp()) / "progress.json"
        tmp.write_text(json.dumps({
            "ICN|FUK|2|2027-01-15": {"price": 1}, "ICN|FUK|3|2027-01-20": {"price": None},
            "GMP|KIX|2|2027-01-02": {}, "bad-key": {}, "ICN|FUK|2|not-a-date": {},
        }), encoding="utf-8")
        self.assertEqual(ds.furthest_scanned(tmp), {("ICN", "FUK"): date(2027, 1, 20), ("GMP", "KIX"): date(2027, 1, 2)})
        self.assertEqual(ds.furthest_scanned(tmp.with_name("none.json")), {})


class WaitForUiTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(ds, "say")
        p.start()
        self.addCleanup(p.stop)

    def test_not_running_starts_right_away(self):
        sleeps = []
        self.assertTrue(ds.wait_for_ui(5, check=lambda: False, sleep=sleeps.append))
        self.assertEqual(sleeps, [])

    def test_waits_until_ui_search_ends(self):
        answers = iter([True, True, False])
        sleeps = []
        self.assertTrue(ds.wait_for_ui(5, check=lambda: next(answers), sleep=sleeps.append))
        self.assertEqual(len(sleeps), 2)

    def test_gives_up_after_limit(self):
        sleeps = []
        self.assertFalse(ds.wait_for_ui(3, check=lambda: True, sleep=sleeps.append))
        self.assertEqual(len(sleeps), 3)

    def test_ui_off_counts_as_not_running(self):
        self.assertFalse(ds.ui_search_running(port=1))


FAKE_SEARCH = r'''
import json, os, sys
with open(os.environ["FAKE_ARGS_OUT"], "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
print("검색 중 [PROGRESS] 1/1")
print("가짜 검색 끝")
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
'''


class RunTodayTests(unittest.TestCase):
    """run_today 를 가짜 검색 스크립트로 끝까지 돌려 본다."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        fake = self.tmp / "fake_search.py"
        fake.write_text(FAKE_SEARCH, encoding="utf-8")
        self.args_out = self.tmp / "args.jsonl"
        data = self.tmp / "data"
        patches = [
            mock.patch.object(ds, "DATA_DIR", data),
            mock.patch.object(ds, "STATE_FILE", data / "state.json"),
            mock.patch.object(ds, "LOG_FILE", data / "daily.log"),
            mock.patch.object(ds, "RUNNING_FILE", data / "daily_search.running"),
            mock.patch.object(ds, "SEARCH_FILE", fake),
            mock.patch.object(ds, "PROGRESS_FILE", data / "progress.json"),
            mock.patch.object(ds, "ui_search_running", lambda: False),
            mock.patch.object(ds.flight_settings, "load_settings", lambda: json.loads(json.dumps(flight_settings.DEFAULTS))),
            mock.patch.dict(os.environ, {"FAKE_ARGS_OUT": str(self.args_out), "FAKE_EXIT": "0"}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.data = data

    def calls(self):
        if not self.args_out.exists():
            return []
        return [json.loads(l) for l in self.args_out.read_text(encoding="utf-8").splitlines()]

    def test_runs_once_and_advances(self):
        day = date(2026, 12, 17)
        self.assertEqual(ds.run_today(update=False, today=day), 0)
        calls = self.calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][calls[0].index("--pairs") + 1], "ICN:FUK,GMP:KIX,PUS:NRT,TAE:CTS,CJJ:OKA")
        self.assertEqual(calls[0][calls[0].index("--days-ahead") + 1], "30")  # 30일 안쪽은 건너뜀
        self.assertEqual(calls[0][calls[0].index("--days") + 1], "8")
        state = ds.load_state()
        self.assertEqual(state["last_run"], "2026-12-17")
        self.assertEqual(state["last"]["ICN"], "FUK")
        self.assertFalse(ds.RUNNING_FILE.exists())
        log = ds.LOG_FILE.read_text(encoding="utf-8")
        self.assertIn("가짜 검색 끝", log)
        self.assertNotIn("[PROGRESS]", log)
        self.assertIn("다음 실행 짝: 인천→오사카", log)

        # 같은 날 다시 불리면 검색하지 않는다
        self.assertEqual(ds.run_today(update=False, today=day), 0)
        self.assertEqual(len(self.calls()), 1)
        # --force 면 한 번 더
        ds.run_today(force=True, update=False, today=day)
        self.assertEqual(len(self.calls()), 2)

        # 다음 날은 다음 도착 공항
        ds.run_today(update=False, today=date(2026, 12, 18))
        last = self.calls()[-1]
        self.assertEqual(last[last.index("--pairs") + 1], "ICN:NRT,GMP:CTS,PUS:OKA,TAE:NGO,CJJ:OIT")

    def test_split_windows_run_separately_and_notify_once(self):
        self.data.mkdir(exist_ok=True)
        (self.data / "progress.json").write_text(json.dumps({"PUS|NRT|2|2027-01-13": {"price": 1}}), encoding="utf-8")
        self.assertEqual(ds.run_today(update=False, today=date(2026, 12, 17)), 0)
        calls = self.calls()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][calls[0].index("--pairs") + 1], "PUS:NRT")
        self.assertEqual(calls[0][calls[0].index("--days-ahead") + 1], "28")  # 1/14 부터
        self.assertEqual(calls[0][calls[0].index("--days") + 1], "10")
        self.assertIn("--no-notify", calls[0])
        self.assertNotIn("--no-notify", calls[1])  # 휴대폰 알림은 마지막에 한 번

    def test_failed_search_does_not_advance(self):
        os.environ["FAKE_EXIT"] = "1"
        self.assertEqual(ds.run_today(update=False, today=date(2026, 12, 17)), 1)
        state = ds.load_state()
        self.assertNotIn("last_run", state)
        self.assertEqual(state["last_result"], "error_1")
        self.assertFalse(ds.RUNNING_FILE.exists())
        os.environ["FAKE_EXIT"] = "0"
        ds.run_today(update=False, today=date(2026, 12, 17))  # 같은 날 다시 불리면 같은 짝으로 재시도
        self.assertEqual(self.calls()[0], self.calls()[1])

    def test_dry_run_searches_nothing(self):
        self.assertEqual(ds.run_today(dry_run=True, update=False, today=date(2026, 12, 17)), 0)
        self.assertEqual(self.calls(), [])
        self.assertEqual(ds.load_state(), {})

    def test_ui_busy_skips_without_advancing(self):
        with mock.patch.object(ds, "wait_for_ui", lambda: False):
            self.assertEqual(ds.run_today(update=False, today=date(2026, 12, 17)), 3)
        self.assertEqual(self.calls(), [])
        self.assertEqual(ds.load_state()["last_result"], "skipped_ui_busy")
        self.assertNotIn("last", ds.load_state())


class RunningMarkTests(unittest.TestCase):
    def test_running_mark_blocks_ui_search_for_three_hours(self):
        tmp = Path(tempfile.mkdtemp()) / "daily_search.running"
        self.assertFalse(ds.is_running(tmp))
        tmp.write_text("x", encoding="utf-8")
        self.assertTrue(ds.is_running(tmp))
        self.assertFalse(ds.is_running(tmp, now=time.time() + 3 * 3600 + 1))
        with mock.patch.object(flight_ui, "DAILY_RUNNING_FILE", tmp):
            self.assertTrue(flight_ui.daily_search_running())
            old = time.time() - 4 * 3600
            os.utime(tmp, (old, old))
            self.assertFalse(flight_ui.daily_search_running())
            tmp.unlink()
            self.assertFalse(flight_ui.daily_search_running())

    def test_ui_uses_same_file_as_daily_search(self):
        self.assertEqual(flight_ui.DAILY_RUNNING_FILE, ds.RUNNING_FILE)


class SchedulerScriptTests(unittest.TestCase):
    def test_install_script(self):
        s = ds.install_script("07:30", r"C:\Python311\pythonw.exe",
                              script=Path(r"C:\Users\수호's\flighttiket\daily_search.py"),
                              workdir=Path(r"C:\Users\수호's\flighttiket"))
        self.assertIn("New-ScheduledTaskTrigger -Daily -At '07:30'", s)
        self.assertIn("-Execute 'C:\\Python311\\pythonw.exe'", s)
        self.assertIn("-Argument '\"C:\\Users\\수호''s\\flighttiket\\daily_search.py\"'", s)  # 작은따옴표는 두 번
        self.assertIn("-WorkingDirectory 'C:\\Users\\수호''s\\flighttiket'", s)
        self.assertIn("-StartWhenAvailable", s)
        self.assertIn("-MultipleInstances IgnoreNew", s)
        self.assertIn(f"-TaskName '{ds.TASK_NAME}'", s)
        self.assertNotIn("-RunLevel Highest", s)  # 관리자 권한 없이

    def test_uninstall_and_status_name_same_task(self):
        self.assertIn(f"'{ds.TASK_NAME}'", ds.uninstall_script())
        self.assertIn(f"'{ds.TASK_NAME}'", ds.status_script())

    def test_windowless_python(self):
        tmp = Path(tempfile.mkdtemp())
        exe = tmp / "python.exe"
        exe.write_text("", encoding="utf-8")
        self.assertEqual(ds.windowless_python(str(exe)), str(exe))
        (tmp / "pythonw.exe").write_text("", encoding="utf-8")
        self.assertEqual(ds.windowless_python(str(exe)), str(tmp / "pythonw.exe"))

    def test_install_refuses_off_windows(self):
        with mock.patch.object(ds, "IS_WINDOWS", False), mock.patch("builtins.print"):
            self.assertEqual(ds.install("09:00"), 1)
            self.assertEqual(ds.uninstall(), 1)

    def test_bad_time_option(self):
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            ds.main(["--install", "--time", "25:00"])


class DailySettingsTests(unittest.TestCase):
    def _load(self, content):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        tmp.write(content)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return flight_settings.load_settings(Path(tmp.name))

    def test_defaults(self):
        self.assertEqual(flight_settings.DEFAULTS["daily_search"],
                         {"time": "09:00", "horizon_days": 30, "days": 0, "max_calls": 300})

    def test_override_and_normalize_time(self):
        s = self._load('{"daily_search": {"time": "7:05", "days": 14, "horizon_days": 45}}')
        self.assertEqual(s["daily_search"], {"time": "07:05", "horizon_days": 45, "days": 14, "max_calls": 300})

    def test_bad_values_fall_back(self):
        with self.assertLogs("flight_settings", level="WARNING"):
            s = self._load('{"daily_search": {"time": "24:00", "days": -1, "horizon_days": 0, "max_calls": "많이", "typo": 1}}')
        self.assertEqual(s["daily_search"], flight_settings.DEFAULTS["daily_search"])
        with self.assertLogs("flight_settings", level="WARNING"):
            s = self._load('{"daily_search": "매일"}')
        self.assertEqual(s["daily_search"], flight_settings.DEFAULTS["daily_search"])


class PairsOptionTests(unittest.TestCase):
    def test_parse_pairs(self):
        self.assertEqual(nf.parse_pairs("icn:fuk, GMP:KIX,ICN:FUK"), [("ICN", "FUK"), ("GMP", "KIX")])
        for bad in ("ICN-FUK", "ICN:", "IC:FUK", "ICN:FU1", " , "):
            with self.assertRaises(ValueError, msg=bad):
                nf.parse_pairs(bad)

    def test_main_searches_only_given_pairs(self):
        """--pairs 로 돌리면 짝 밖의 조합(예: ICN→KIX)은 검색하지 않는다."""
        tmp = Path(tempfile.mkdtemp())
        searched = []

        def fake_search(session, dep, arr, nights, d, progress, debug_flag=False, quick_seconds=0):
            searched.append((dep, arr, nights, d))
            price = 90000 + (d.day * 1000)
            progress[nf.task_key(dep, arr, nights, d)] = nf.make_progress_entry(
                {"price": price, "out_flight": "TW0207", "in_flight": "TW0208"}, partial=False)
            return price, True

        argv = ["naver_flights_japan.py", "--pairs", "ICN:FUK,GMP:KIX", "--nights", "2,3",
                "--days-ahead", "1", "--days", "6", "--full-scan", "--smart-top", "2",
                "--no-db-sync", "--no-notify", "--quick-seconds", "0", "--workers", "2"]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(nf, "DATA_DIR", tmp), \
                mock.patch.object(nf, "PROGRESS_FILE", tmp / "progress.json"), \
                mock.patch.object(nf, "create_session", lambda: object()), \
                mock.patch.object(nf, "search_one_date", fake_search), \
                mock.patch.object(nf.time, "sleep", lambda s: None), \
                mock.patch.object(nf, "print_cheapest", lambda p: None), \
                self.assertLogs("naver_flights_japan", level="INFO") as logs:
            nf.main()
        pairs = {(d, a) for d, a, _, _ in searched}
        self.assertEqual(pairs, {("ICN", "FUK"), ("GMP", "KIX")})
        # 2박은 6일 전부, 3박은 2박이 싼 2개 날짜만 (짝마다)
        self.assertEqual(sum(1 for x in searched if x[2] == 2), 12)
        self.assertEqual(sum(1 for x in searched if x[2] == 3), 4)
        self.assertTrue((tmp / "naver_flights_japan_results.csv").exists())
        self.assertTrue(any("ICN→FUK, GMP→KIX" in l for l in logs.output))

    def test_main_rejects_bad_pairs(self):
        with mock.patch.object(sys, "argv", ["x", "--pairs", "ICN-FUK"]), \
                self.assertLogs("naver_flights_japan", level="ERROR"), \
                self.assertRaises(SystemExit) as cm:
            nf.main()
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
