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


CFG = {"time": "09:00", "days_out": 30, "max_calls": 300}


class PlanTests(unittest.TestCase):
    def test_all_routes_every_day(self):
        pairs = ds.all_pairs(ORIGINS, DESTS)
        self.assertEqual(len(pairs), 40)
        self.assertEqual(set(pairs), {(o, d) for o in ORIGINS for d in DESTS})
        self.assertEqual(pairs[:2], [("ICN", "FUK"), ("ICN", "KIX")])
        self.assertEqual(ds.all_pairs([], DESTS), [])
        self.assertEqual(ds.all_pairs(ORIGINS, []), [])

    def test_only_the_date_30_days_ahead(self):
        self.assertEqual(ds.target_date(date(2026, 12, 17), CFG), date(2027, 1, 16))
        self.assertEqual(ds.target_date(date(2026, 12, 18), CFG), date(2027, 1, 17))  # 다음 날은 하루 뒤로 이어짐
        self.assertEqual(ds.target_date(date(2026, 12, 17), dict(CFG, days_out=45)), date(2027, 1, 31))

    def test_record_ok_and_failures(self):
        pairs = ds.all_pairs(ORIGINS, DESTS)
        today = date(2026, 12, 17)
        old = {"last": {"ICN": "FUK"}, "last_pairs": ["ICN:FUK"]}  # 예전 버전의 순서 기록
        state = ds.record(old, pairs, date(2027, 1, 16), today, "ok")
        self.assertTrue(ds.already_ran(state, today))
        self.assertFalse(ds.already_ran(state, date(2026, 12, 18)))
        self.assertEqual(state["last_date"], "2027-01-16")
        self.assertEqual(state["routes"], 40)
        self.assertNotIn("last", state)
        for result in ("error_1", "skipped_ui_busy"):
            st = ds.record({}, pairs, date(2027, 1, 16), today, result)
            self.assertFalse(ds.already_ran(st, today))
            self.assertEqual(st["last_result"], result)
        # 실패해도 그 전에 끝까지 돈 날 기록은 남는다
        st = ds.record(state, pairs, date(2027, 1, 17), date(2026, 12, 18), "error_1")
        self.assertEqual(st["last_run"], "2026-12-17")

    def test_search_command(self):
        today = date(2026, 12, 17)
        pairs = ds.all_pairs(ORIGINS, DESTS)
        cmd = ds.build_search_command(pairs, date(2027, 1, 16), today, {"max_calls": 300}, [2, 3], python="py")
        self.assertEqual(cmd[0], "py")
        self.assertEqual(cmd[cmd.index("--pairs") + 1].split(","), [f"{o}:{d}" for o, d in pairs])
        self.assertEqual(cmd[cmd.index("--nights") + 1], "2,3")
        self.assertEqual(cmd[cmd.index("--days-ahead") + 1], "30")
        self.assertEqual(cmd[cmd.index("--days") + 1], "1")
        self.assertEqual(cmd[cmd.index("--max-calls") + 1], "300")
        self.assertIn("--full-scan", cmd)
        self.assertNotIn("--no-db-sync", cmd)  # Supabase 자동 업로드는 평소처럼
        self.assertNotIn("--no-notify", cmd)
        self.assertIn("--no-notify", ds.build_search_command([("ICN", "FUK")], today, today,
                                                             {"max_calls": 1}, [2], notify=False))

    def test_pairs_for_directions(self):
        self.assertEqual(ds.pairs_for(ORIGINS, DESTS, ["kr"]), ds.all_pairs(ORIGINS, DESTS))
        jp = ds.pairs_for(ORIGINS, DESTS, ["jp"])
        self.assertEqual(len(jp), 40)
        self.assertEqual(jp[:2], [("FUK", "ICN"), ("FUK", "GMP")])
        self.assertEqual(set(jp), {(d, o) for o, d in ds.all_pairs(ORIGINS, DESTS)})
        both = ds.pairs_for(ORIGINS, DESTS, ["kr", "jp"])
        self.assertEqual(both, ds.all_pairs(ORIGINS, DESTS) + jp)
        self.assertEqual(ds.call_limit({"max_calls": 400, "directions": ["kr", "jp"]}), 800)
        self.assertEqual(ds.call_limit({"max_calls": 400, "directions": ["jp"]}), 400)
        self.assertEqual(ds.call_limit({"max_calls": 300}), 300)  # 예전 설정(방향 없음) = 한국 출발만

    def test_only_korea_when_set(self):
        settings = json.loads(json.dumps(flight_settings.DEFAULTS))
        settings["daily_search"]["directions"] = ["kr"]
        today = date(2026, 12, 17)
        cmd = ds.build_search_command(ds.pairs_for(ORIGINS, DESTS, ["kr"]), today + timedelta(days=30), today,
                                      settings["daily_search"], [2], python="py")
        self.assertEqual(len(cmd[cmd.index("--pairs") + 1].split(",")), 40)
        self.assertEqual(cmd[cmd.index("--max-calls") + 1], "500")

    def test_routes_without_direct_flights_once_a_week(self):
        japan = list(flight_settings.DEFAULTS["japan_airports"])
        pairs = ds.pairs_for(ORIGINS, japan, ["kr", "jp"])
        direct = {(o, d) for d, os_ in ds.DIRECT.items() for o in os_.split()}
        direct |= {(d, o) for o, d in direct}
        monday, seen = date(2026, 12, 14), {}
        for i in range(14):
            got = ds.pairs_today(pairs, japan, monday + timedelta(days=i), set())
            self.assertLessEqual(direct, set(got))  # 직항 노선은 매일
            self.assertLess(len(got), 115)
            for p in set(got) - direct:
                seen.setdefault(p, []).append(i)
        self.assertEqual(set(seen), set(pairs) - direct)
        for p, days in seen.items():
            self.assertEqual([d // 7 for d in days], [0, 1], p)  # 한 주에 한 번씩
            self.assertNotEqual(days[0] % 7, days[1] % 7)        # 다음 주는 다른 요일
            self.assertEqual(days, seen[p[::-1]])                # 두 방향은 같은 날
        # 최근 가격이 나온 노선과 직접 더한 공항은 매일
        for i in range(7):
            day = monday + timedelta(days=i)
            got = ds.pairs_today(pairs, japan, day, {("GMP", "FUK")})
            self.assertTrue({("GMP", "FUK"), ("FUK", "GMP")} <= set(got))
            self.assertEqual(ds.pairs_today([("TAE", "KMQ")], ["KMQ"], day, set()), [("TAE", "KMQ")])

    def test_priced_routes(self):
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(ds, "DATA_DIR", tmp), mock.patch.object(ds, "say") as say:
            self.assertEqual(ds.priced_routes(["FUK"]), set())
            say.assert_not_called()
            (tmp / "progress.json").write_text(json.dumps({"FUK|GMP|2|2027-01-01": {"price": 1}, "TAE|FUK|2|2027-01-01": {"price": None}}), encoding="utf-8")
            self.assertEqual(ds.priced_routes(["FUK"]), {("GMP", "FUK")})
            import db_sync
            with mock.patch.object(db_sync, "fetch_recent", return_value=[{"dep": "TAE", "arr": "FUK", "price": 5}, {"dep": "PUS", "arr": "FUK", "price": None}]):
                self.assertEqual(ds.priced_routes(["FUK"], from_db=True), {("TAE", "FUK")})
            with mock.patch.object(db_sync, "fetch_recent", side_effect=db_sync.SyncError("x")):
                self.assertEqual(ds.priced_routes(["FUK"], from_db=True), set())
            say.assert_called_once()

    def test_default_call_limit_covers_all_routes(self):
        """방향마다 직항 48개 노선 x 2·3·4박, 재시도와 2단계 확인까지 다 해도 방향당 한도 안.
        일본 출발까지 두 방향이면 노선도 한도도 두 배라서 같은 계산이 맞아요."""
        self.assertEqual(set(ds.DIRECT), set(flight_settings.DEFAULTS["japan_airports"]))
        n = sum(len(v.split()) for v in ds.DIRECT.values())
        nights = len(flight_settings.DEFAULTS["daily_search"]["nights"])
        first = n * nights                      # 1단계
        worst = first * (1 + flight_settings.DEFAULTS["retry_passes"]) + first  # 재시도 + 2단계 전부
        self.assertLessEqual(worst, flight_settings.DEFAULTS["daily_search"]["max_calls"])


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
            mock.patch.object(ds, "AUTO_SHORTS_FILE", self.tmp / "no_auto_shorts.py"),  # 쇼츠 자동 만들기는 test_auto_shorts.py 에서
            mock.patch.object(ds, "TOP_SHORTS_FILE", self.tmp / "no_top_shorts.py"),  # TOP 5 알림은 test_top_shorts.py 에서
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

    def test_runs_once_with_all_routes(self):
        day = date(2026, 12, 17)
        self.assertEqual(ds.run_today(update=False, today=day), 0)
        calls = self.calls()
        self.assertEqual(len(calls), 1)
        pairs = calls[0][calls[0].index("--pairs") + 1].split(",")
        self.assertEqual(len(pairs), 110)  # 직항 48 x 2방향 + 이날 확인할 차례인 직항 없는 노선 7 x 2방향
        self.assertEqual(pairs[0], "ICN:FUK")
        self.assertIn("GMP:HND", pairs)
        self.assertEqual(pairs[55], "FUK:ICN")  # 일본 출발 -> 한국 도착
        self.assertEqual(calls[0][calls[0].index("--days-ahead") + 1], "90")  # 90일 뒤 3/17 출발만 (12/31 사용자 요청, 예전 30일 뒤)
        self.assertEqual(calls[0][calls[0].index("--days") + 1], "1")
        self.assertEqual(calls[0][calls[0].index("--nights") + 1], "2,3,4")  # 4박5일도
        direct = calls[0][calls[0].index("--all-nights-pairs") + 1].split(",")  # 직항 노선만 2박이 없어도 3·4박까지
        self.assertEqual(len(direct), 96)
        self.assertTrue({"PUS:TAK", "TAK:PUS"} <= set(direct) <= set(pairs))
        self.assertEqual(calls[0][calls[0].index("--max-calls") + 1], "1000")  # 방향마다 500회
        state = ds.load_state()
        self.assertEqual(state["last_run"], "2026-12-17")
        self.assertEqual(state["last_date"], "2027-03-17")
        self.assertFalse(ds.RUNNING_FILE.exists())
        log = ds.LOG_FILE.read_text(encoding="utf-8")
        self.assertIn("2027-03-17(수) 출발", log)
        self.assertIn("2방향(한국 출발→일본, 일본 출발→한국) = 190개 노선", log)
        self.assertIn("오늘은 110개 노선을 봅니다", log)
        self.assertIn("숙박 2·3·4박", log)
        self.assertIn("가짜 검색 끝", log)
        self.assertNotIn("[PROGRESS]", log)
        self.assertIn("내일은 2027-03-18 출발", log)

        # 같은 날 다시 불리면 검색하지 않는다
        self.assertEqual(ds.run_today(update=False, today=day), 0)
        self.assertEqual(len(self.calls()), 1)
        # --force 면 한 번 더
        ds.run_today(force=True, update=False, today=day)
        self.assertEqual(len(self.calls()), 2)

        # 다음 날은 하루 뒤 날짜, 직항 노선은 그대로
        ds.run_today(update=False, today=date(2026, 12, 18))
        last = self.calls()[-1]
        self.assertEqual(last[last.index("--days-ahead") + 1], "90")
        self.assertLessEqual({f"{o}:{d}" for d, os_ in ds.DIRECT.items() for o in os_.split()}, set(last[last.index("--pairs") + 1].split(",")))
        self.assertEqual(ds.load_state()["last_date"], "2027-03-18")

    def test_failed_search_runs_again_same_day(self):
        os.environ["FAKE_EXIT"] = "1"
        self.assertEqual(ds.run_today(update=False, today=date(2026, 12, 17)), 1)
        state = ds.load_state()
        self.assertNotIn("last_run", state)
        self.assertEqual(state["last_result"], "error_1")
        self.assertFalse(ds.RUNNING_FILE.exists())
        os.environ["FAKE_EXIT"] = "0"
        ds.run_today(update=False, today=date(2026, 12, 17))  # 같은 날 다시 불리면 다시 검색
        self.assertEqual(self.calls()[0], self.calls()[1])
        self.assertEqual(ds.load_state()["last_run"], "2026-12-17")

    def test_top5_reminder_runs_only_after_good_search(self):
        with mock.patch.object(ds, "run_top_reminder") as remind:
            os.environ["FAKE_EXIT"] = "1"
            ds.run_today(update=False, today=date(2026, 12, 25))
            remind.assert_not_called()
            os.environ["FAKE_EXIT"] = "0"
            ds.run_today(update=False, today=date(2026, 12, 25))
            remind.assert_called_once_with(date(2027, 3, 25))  # 90일 뒤

    def test_dry_run_searches_nothing(self):
        self.assertEqual(ds.run_today(dry_run=True, update=False, today=date(2026, 12, 17)), 0)
        self.assertEqual(self.calls(), [])
        self.assertEqual(ds.load_state(), {})

    def test_ui_busy_skips_without_marking_done(self):
        with mock.patch.object(ds, "wait_for_ui", lambda: False):
            self.assertEqual(ds.run_today(update=False, today=date(2026, 12, 17)), 3)
        self.assertEqual(self.calls(), [])
        self.assertEqual(ds.load_state()["last_result"], "skipped_ui_busy")
        self.assertNotIn("last_run", ds.load_state())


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
                         {"time": "09:00", "days_out": 90, "nights": [2, 3, 4], "max_calls": 500,
                          "directions": ["kr", "jp"]})

    def test_override_and_normalize_time(self):
        s = self._load('{"daily_search": {"time": "7:05", "days_out": 45, "nights": [4, 2], "max_calls": 500}}')
        self.assertEqual(s["daily_search"], {"time": "07:05", "days_out": 45, "nights": [2, 4], "max_calls": 500,
                                             "directions": ["kr", "jp"]})

    def test_old_days_item_is_ignored_quietly(self):
        with self.assertNoLogs("flight_settings", level="WARNING"):
            s = self._load('{"daily_search": {"days": 0, "horizon_days": 30, "max_calls": 400}}')  # 예전 30일 뒤 설정은 안 써요
        self.assertEqual(s["daily_search"], {"time": "09:00", "days_out": 90, "nights": [2, 3, 4], "max_calls": 400,
                                             "directions": ["kr", "jp"]})

    def test_directions(self):
        s = self._load('{"daily_search": {"directions": ["JP", "kr"]}}')
        self.assertEqual(s["daily_search"]["directions"], ["kr", "jp"])  # 늘 한국 출발 먼저
        s = self._load('{"daily_search": {"directions": ["kr"]}}')
        self.assertEqual(s["daily_search"]["directions"], ["kr"])
        for bad in ('[]', '["us"]', '"jp"'):
            with self.assertLogs("flight_settings", level="WARNING"):
                s = self._load('{"daily_search": {"directions": %s}}' % bad)
            self.assertEqual(s["daily_search"]["directions"], ["kr", "jp"], bad)

    def test_bad_values_fall_back(self):
        with self.assertLogs("flight_settings", level="WARNING"):
            s = self._load('{"daily_search": {"time": "24:00", "days_out": 0, "nights": [4, 9], "max_calls": "많이", "typo": 1}}')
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

        def fake_search(session, dep, arr, nights, d, progress, debug_flag=False, quick_seconds=0,
                        report=lambda result: None):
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

    def test_all_nights_pairs_search_other_nights_without_two_night_price(self):
        """2박 표가 없는 날: --all-nights-pairs 노선만 3·4박까지 검색한다."""
        tmp, searched = Path(tempfile.mkdtemp()), []

        def fake_search(session, dep, arr, nights, d, progress, debug_flag=False, quick_seconds=0,
                        report=lambda result: None):
            searched.append((dep, arr, nights))
            best = {"price": 409400} if nights == 3 else None
            progress[nf.task_key(dep, arr, nights, d)] = nf.make_progress_entry(best)
            return best and best["price"], True

        argv = ["x", "--pairs", "PUS:TAK,TAE:NGO", "--all-nights-pairs", "PUS:TAK", "--nights", "2,3,4", "--days", "1",
                "--full-scan", "--no-db-sync", "--no-notify", "--quick-seconds", "0", "--retry-passes", "0"]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(nf, "DATA_DIR", tmp), \
                mock.patch.object(nf, "PROGRESS_FILE", tmp / "progress.json"), \
                mock.patch.object(nf, "create_session", lambda: object()), \
                mock.patch.object(nf, "search_one_date", fake_search), \
                mock.patch.object(nf.time, "sleep", lambda s: None), \
                self.assertLogs("naver_flights_japan", level="INFO"):
            nf.main()
        self.assertEqual(sorted(searched), [("PUS", "TAK", 2), ("PUS", "TAK", 3), ("PUS", "TAK", 4), ("TAE", "NGO", 2)])

    def test_main_rejects_bad_pairs(self):
        with mock.patch.object(sys, "argv", ["x", "--pairs", "ICN-FUK"]), \
                self.assertLogs("naver_flights_japan", level="ERROR"), \
                self.assertRaises(SystemExit) as cm:
            nf.main()
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
