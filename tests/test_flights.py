# -*- coding: utf-8 -*-
"""
네트워크 없이 도는 테스트. 네이버 응답 형식이 바뀌었을 때 가격 추출이 깨진 걸 바로 알아채기 위한 것입니다.

실행 (저장소 폴더에서):
    python -m unittest discover -s tests -v

표준 라이브러리 unittest 만 씁니다. 검색 스크립트를 불러오므로 requests, pandas 는 설치돼 있어야 합니다.
아래 응답 예시(SSE)는 코드가 기대하는 구조로 직접 만든 것이라, 실제 네이버 응답과 다를 수 있습니다.
"""

import json
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

import db_sync  # noqa: E402
import flight_settings  # noqa: E402
import naver_flights_japan as nf  # noqa: E402


# ------------------------------------------------------------------------------
# 응답 예시 만들기
# ------------------------------------------------------------------------------

def itinerary(itin_id, airline, number):
    return {
        "itineraryId": itin_id,
        "segments": [{"marketingCarrier": {"airlineCode": airline, "flightNumber": number}}],
    }


def fare_mapping(out_id, in_id, *prices, curation=None):
    m = {
        "itineraryIds": f"{out_id}-{in_id}",
        "fares": [{"adult": {"totalFare": p}} for p in prices],
    }
    if curation:
        m["curation"] = curation
    return m


def event(mappings, itineraries, completed=False, lowest_direct=None):
    status = {"isCompleted": completed}
    if lowest_direct is not None:
        status["lowestFare"] = {"direct": lowest_direct}
    return {"status": status, "fareMappings": mappings, "itineraries": itineraries}


ITINS = [
    itinerary("O1", "TW", "0207"),
    itinerary("I1", "TW", "0208"),
    itinerary("O2", "7C", "1401"),
    itinerary("I2", "7C", "1402"),
]


def sse_lines(*events, comment=True):
    """이벤트들을 SSE 줄 목록으로. 긴 JSON 은 data: 두 줄로 나눠서 여러 줄 data 도 시험한다."""
    lines = [": keep-alive"] if comment else []
    for ev in events:
        text = json.dumps(ev)
        half = len(text) // 2
        lines += ["event: message", "data: " + text[:half], "data:" + text[half:], ""]
    return lines


class FakeResponse:
    def __init__(self, lines, status_code=200, break_after=None, error=requests.exceptions.ChunkedEncodingError):
        self.lines = lines
        self.status_code = status_code
        self.break_after = break_after
        self.error = error
        self.encoding = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"status={self.status_code}")

    def iter_lines(self, decode_unicode=False):
        for i, line in enumerate(self.lines):
            if self.break_after is not None and i >= self.break_after:
                raise self.error("연결 끊김 (테스트)")
            yield line


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def post(self, *args, **kwargs):
        self.calls += 1
        return self.response


# ------------------------------------------------------------------------------
# 가격·편명 추출
# ------------------------------------------------------------------------------

class ExtractPriceTests(unittest.TestCase):
    def test_lowest_direct_fare_wins(self):
        ev = event([fare_mapping("O1", "I1", 150000)], ITINS, lowest_direct=120000)
        self.assertEqual(nf._extract_best_price([ev]), {"price": 120000})

    def test_zero_direct_fare_falls_back_to_fare_mappings(self):
        ev = event([fare_mapping("O1", "I1", 150000, 170000), fare_mapping("O2", "I2", 99000)], ITINS, lowest_direct=0)
        self.assertEqual(nf._extract_best_price([ev]), {"price": 99000})

    def test_only_last_event_counts(self):
        early = event([fare_mapping("O1", "I1", 50000)], ITINS)
        late = event([fare_mapping("O2", "I2", 80000)], ITINS, completed=True)
        self.assertEqual(nf._extract_best_price([early, late]), {"price": 80000})

    def test_old_fares_list_shape(self):
        ev = {"status": {}, "data": {"fares": [{"adultFare": 130000}, {"price": 110000}, {"note": "no price"}]}}
        self.assertEqual(nf._extract_best_price([ev]), {"price": 110000})

    def test_no_price(self):
        self.assertIsNone(nf._extract_best_price([]))
        self.assertIsNone(nf._extract_best_price([event([], ITINS)]))
        self.assertIsNone(nf._extract_best_price([event([fare_mapping("O1", "I1", 0, None)], ITINS)]))

    def test_extract_best_fare_adds_flight_numbers(self):
        ev = event([fare_mapping("O1", "I1", 150000), fare_mapping("O2", "I2", 99000)], ITINS, completed=True)
        best = nf.extract_best_fare([ev])
        self.assertEqual(best, {"price": 99000, "out_flight": "7C1401", "in_flight": "7C1402"})

    def test_find_flights_prefers_nonstop_min_price_on_tie(self):
        ev = event(
            [fare_mapping("O1", "I1", 99000), fare_mapping("O2", "I2", 99000, curation=["NONSTOP_MIN_PRICE"])],
            ITINS,
        )
        self.assertEqual(nf.find_flights(ev, 99000), ("7C1401", "7C1402"))

    def test_find_flights_falls_back_to_cheapest_mapping(self):
        ev = event([fare_mapping("O1", "I1", 150000), fare_mapping("O2", "I2", 99000)], ITINS)
        # 상태의 최저가(120000)와 정확히 맞는 요금이 없으면 가장 싼 항목의 편명을 쓴다
        self.assertEqual(nf.find_flights(ev, 120000), ("7C1401", "7C1402"))

    def test_find_flights_missing_itinerary(self):
        ev = event([fare_mapping("O9", "I9", 99000)], ITINS)
        self.assertEqual(nf.find_flights(ev, 99000), ("", ""))

    def test_flight_label_connecting_and_leading_zeros(self):
        it = {"segments": [
            {"marketingCarrier": {"airlineCode": "KE", "flightNumber": "0123"}},
            {"marketingCarrier": {"airlineCode": "KE", "flightNumber": "456"}},
        ]}
        self.assertEqual(nf._flight_label(it), "KE123+KE456")

    @staticmethod
    def timed(itin_id, airline, number, dep, arr):
        it = itinerary(itin_id, airline, number)
        it["segments"][0].update(departure=dep, arrival=arr)
        return it

    def test_flight_times_saved_next_to_flight_numbers(self):
        itins = [self.timed("O1", "RF", "0362", {"date": "20270120", "time": "0705"}, {"date": "20270120", "time": "0855"}),
                 self.timed("I1", "RF", "0361", {"date": "20270122", "time": "2310"}, {"date": "20270123", "time": "0040"})]
        best = nf.extract_best_fare([event([fare_mapping("O1", "I1", 99000)], itins, completed=True)])
        self.assertEqual(best, {"price": 99000, "out_flight": "RF362 07:05-08:55", "in_flight": "RF361 23:10-00:40+1"})

    def test_flight_times_other_shapes(self):
        times = lambda dep, arr: nf._flight_text(self.timed("O1", "RF", "362", dep, arr))
        self.assertEqual(times({"dateTime": "202701200705"}, {"dateTime": "202701200855"}), "RF362 07:05-08:55")
        self.assertEqual(times({"time": "07:05"}, {"time": "08:55"}), "RF362 07:05-08:55")
        # 시각이 없거나 이상하면 편명만
        for bad in (None, {}, {"time": ""}, {"time": "9999"}, {"date": "20270120"}, "0705"):
            self.assertEqual(times({"time": "0705"}, bad), "RF362", bad)


# ------------------------------------------------------------------------------
# SSE 스트림 읽기와 부분 결과
# ------------------------------------------------------------------------------

class StreamTests(unittest.TestCase):
    def setUp(self):
        self.first = event([fare_mapping("O1", "I1", 150000)], ITINS)
        self.done = event([fare_mapping("O1", "I1", 150000), fare_mapping("O2", "I2", 99000)], ITINS, completed=True)

    def call(self, response):
        return nf.call_naver_flight_api(FakeSession(response), {}, "https://flight.naver.com/")

    def test_complete_stream_is_not_partial(self):
        events, raw, partial = self.call(FakeResponse(sse_lines(self.first, self.done)))
        self.assertFalse(partial)
        self.assertEqual(len(events), 2)
        self.assertEqual(nf.extract_best_fare(events)["price"], 99000)

    def test_stops_reading_after_completed_event(self):
        lines = sse_lines(self.done) + ["data: {not json"]
        events, _, partial = self.call(FakeResponse(lines, break_after=len(lines) - 1))
        self.assertFalse(partial)
        self.assertEqual(len(events), 1)

    def test_bad_json_event_is_skipped(self):
        lines = ["data: {broken", ""] + sse_lines(self.done, comment=False)
        events, _, partial = self.call(FakeResponse(lines))
        self.assertFalse(partial)
        self.assertEqual(len(events), 1)

    def test_broken_stream_with_price_is_partial(self):
        lines = sse_lines(self.first, self.done)
        cut = len(sse_lines(self.first))  # 첫 이벤트만 받고 끊김
        for err in (requests.exceptions.ChunkedEncodingError, requests.exceptions.ConnectionError,
                    requests.exceptions.ReadTimeout):
            with self.subTest(err=err.__name__):
                events, _, partial = self.call(FakeResponse(lines, break_after=cut, error=err))
                self.assertTrue(partial)
                self.assertEqual(nf.extract_best_fare(events)["price"], 150000)

    def test_broken_stream_without_price_raises(self):
        lines = sse_lines(self.first)
        with self.assertRaises(requests.exceptions.ChunkedEncodingError):
            self.call(FakeResponse(lines, break_after=2))

    def test_rate_limit_is_retryable(self):
        with self.assertRaises(nf.RetryableError):
            self.call(FakeResponse([], status_code=429))


class PlannedRestTests(unittest.TestCase):
    def test_rests_after_every_n_requests(self):
        now, waits = [0.0], []
        guard = nf.ServerErrorGuard(clock=lambda: now[0], rest_every=2, rest_min=5)

        def wait(sec):
            waits.append(sec)
            now[0] += sec
        guard._cond.wait = wait
        for _ in range(5):
            self.assertTrue(guard.wait_turn())
            guard.report("ok")
        self.assertEqual(waits, [300, 300])  # 3번째와 5번째 앞에서

    def test_no_rest_by_default(self):
        guard = nf.ServerErrorGuard()
        guard._cond.wait = mock.Mock(side_effect=AssertionError("쉬면 안 됨"))
        self.assertTrue(all(guard.wait_turn() for _ in range(200)))


class ServerErrorGuardTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.guard = nf.ServerErrorGuard(limit=3, pauses_min=(5, 10), clock=lambda: self.now)

    def fail(self, n):
        for _ in range(n):
            self.guard.report("server_error")

    def paused(self):
        return self.guard._resume_at is not None

    def test_scattered_errors_do_not_pause(self):
        self.fail(2)
        self.guard.report("ok")
        self.fail(2)
        self.assertFalse(self.paused())

    def test_pauses_then_resumes_after_good_probe(self):
        self.fail(3)
        self.assertEqual(self.guard._resume_at, 300)
        self.guard.report("ok")  # 멈추기 전에 보낸 요청의 늦은 성공은 무시
        self.assertTrue(self.paused())
        self.now = 300
        self.assertTrue(self.guard.wait_turn())
        self.guard.report("ok")
        self.assertFalse(self.paused())
        self.assertTrue(self.guard.wait_turn())

    def test_gives_up_after_all_pauses(self):
        self.fail(3)
        self.now = 300
        self.assertTrue(self.guard.wait_turn())
        self.guard.report("server_error")
        self.assertEqual(self.guard._resume_at, 900)
        self.now = 900
        self.assertTrue(self.guard.wait_turn())
        self.guard.report("other")
        self.assertTrue(self.guard.gave_up)
        self.assertFalse(self.guard.wait_turn())


class ServerErrorRunTests(unittest.TestCase):
    """main() 을 가짜 네이버 서버로 끝까지 돌려 본다. 쉬는 시간은 0.05초로 줄인다."""

    def run_main(self, status_for_call, pauses, days=30, seed=None):
        done = event([fare_mapping("O1", "I1", 150000)], ITINS, completed=True)
        lock, sent = threading.Lock(), []

        class Session:
            def post(self, *a, **k):
                with lock:
                    sent.append(1)
                    status = status_for_call(len(sent))
                return StatusResponse(sse_lines(done), status)

        class StatusResponse(FakeResponse):
            text = "server error"

            def __init__(self, lines, status):
                super().__init__(lines, status_code=status)

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise requests.exceptions.HTTPError("오류", response=self)

        saved, notified, code = {}, [], 0
        guard = nf.ServerErrorGuard
        argv = ["x", "--pairs", "ICN:FUK", "--nights", "2", "--days", str(days), "--full-scan",
                "--no-db-sync", "--exact-top", "0"] + (["--refresh-days", "0"] if seed else [])
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(nf, "ServerErrorGuard", lambda **kw: guard(pauses_min=pauses, **kw)), \
                mock.patch.object(nf, "create_session", Session), \
                mock.patch.object(nf, "_tls", threading.local()), \
                mock.patch.object(nf, "load_progress", lambda: saved), \
                mock.patch.object(nf, "save_progress", lambda p: None), \
                mock.patch.object(nf, "build_results_from_progress", lambda *a: []), \
                mock.patch.object(nf, "auto_notify", lambda *a: notified.append(a)), \
                mock.patch.object(nf.time, "sleep", lambda s: None):
            if seed:
                start = date.today() + timedelta(days=nf.DAYS_AHEAD_DEFAULT)
                for i in range(days):
                    saved[nf.task_key("ICN", "FUK", 2, start + timedelta(days=i))] = {
                        "price": seed, "scanned_at": "2020-01-01T00:00:00"}
            try:
                nf.main()
            except SystemExit as e:
                code = e.code
        return code, len(sent), saved, notified

    def test_recovers_and_fills_every_date(self):
        # 처음 5건 성공, 그 뒤 12건 오류, 이후 정상
        code, _, saved, notified = self.run_main(lambda n: 500 if 5 < n <= 17 else 200, (0.05 / 60,) * 20)
        self.assertEqual(code, 0)
        self.assertEqual(len(saved), 30)
        self.assertEqual(len(notified), 1)

    def test_recovery_retries_dates_that_had_old_prices(self):
        code, _, saved, _ = self.run_main(lambda n: 500 if n <= 6 else 200, (0.05 / 60,) * 20, seed=999999)
        self.assertEqual(code, 0)
        self.assertEqual({e["price"] for e in saved.values()}, {150000})

    def test_long_outage_stops_without_hammering(self):
        code, calls, saved, notified = self.run_main(lambda n: 500, (0.05 / 60, 0.05 / 60))
        self.assertEqual(code, nf.EXIT_SERVER_ERROR)
        self.assertLessEqual(calls, 9)  # 5건 + 이미 나가 있던 2건 + 확인 2건 (30건을 다 보내지 않음)
        self.assertEqual((len(saved), notified), (0, []))


class QuickStopTests(unittest.TestCase):
    """1단계: quick_seconds 가 지나고 가격이 있으면 완료 전에 끊는다."""

    def setUp(self):
        self.first = event([fare_mapping("O1", "I1", 150000)], ITINS)
        self.done = event([fare_mapping("O2", "I2", 99000)], ITINS, completed=True)
        self.orig = nf.time.monotonic

    def tearDown(self):
        nf.time.monotonic = self.orig

    def call(self, times, quick):
        clock = iter(times)
        nf.time.monotonic = lambda: next(clock)
        return nf.call_naver_flight_api(FakeSession(FakeResponse(sse_lines(self.first, self.done))), {},
                                        "https://flight.naver.com/", quick)

    def test_stops_after_quick_seconds(self):
        events, _, partial = self.call([0, 20, 40], quick=15)
        self.assertTrue(partial)
        self.assertEqual(len(events), 1)

    def test_keeps_reading_before_quick_seconds(self):
        events, _, partial = self.call([0, 3, 6], quick=15)
        self.assertFalse(partial)
        self.assertEqual(nf.extract_best_fare(events)["price"], 99000)

    def test_zero_means_wait_to_the_end(self):
        events, _, partial = self.call([0, 100, 200], quick=0)
        self.assertFalse(partial)
        self.assertEqual(len(events), 2)


class PickExactTests(unittest.TestCase):
    # 2027-01-20 은 수요일 → 2박이면 금요일 귀국이라 주말 기준, 2027-01-18(월) 2박은 평일 기준
    WED, MON = date(2027, 1, 20), date(2027, 1, 18)

    def pick(self, entries, margin=1.15, top=0):
        progress = {nf.task_key(*t): e for t, e in entries.items()}
        return nf.pick_exact_tasks(list(entries) + list(entries), progress, 200000, 150000, margin, top)

    def test_near_limit_partial_is_picked(self):
        t1 = ("ICN", "FUK", 2, self.MON)  # 평일 기준 15만 x 1.15 = 172,500
        t2 = ("ICN", "KIX", 2, self.MON)
        got = self.pick({t1: {"price": 170000, "partial": True}, t2: {"price": 180000, "partial": True}})
        self.assertEqual(got, [t1])

    def test_weekend_limit_used(self):
        t = ("ICN", "FUK", 2, self.WED)  # 주말 기준 20만 x 1.15 = 230,000
        self.assertEqual(self.pick({t: {"price": 229000, "partial": True}}), [t])

    def test_top_cheapest_always_picked(self):
        a, b, c = (("ICN", x, 2, self.MON) for x in ("FUK", "KIX", "NRT"))
        got = self.pick({a: {"price": 500000, "partial": True}, b: {"price": 400000, "partial": True},
                         c: {"price": 600000, "partial": True}}, top=2)
        self.assertEqual(got, [b, a])

    def test_complete_or_full_wait_or_no_price_skipped(self):
        a, b, c = (("ICN", x, 2, self.MON) for x in ("FUK", "KIX", "NRT"))
        got = self.pick({a: {"price": 100000}, b: {"price": 100000, "partial": True, "full_wait": True},
                         c: {"price": None}}, top=5)
        self.assertEqual(got, [])


class SearchOneDateTests(unittest.TestCase):
    def setUp(self):
        self._sleep = nf.time.sleep
        nf.time.sleep = lambda *_: None  # 테스트에서는 기다리지 않음

    def tearDown(self):
        nf.time.sleep = self._sleep

    def run_search(self, response):
        progress = {}
        d = date.today() + timedelta(days=30)
        price, called = nf.search_one_date(FakeSession(response), "ICN", "FUK", 2, d, progress)
        return price, called, progress[nf.task_key("ICN", "FUK", 2, d)]

    def test_partial_is_saved_and_marked(self):
        first = event([fare_mapping("O1", "I1", 150000)], ITINS)
        lines = sse_lines(first) + sse_lines(event([], ITINS, completed=True))
        price, called, entry = self.run_search(FakeResponse(lines, break_after=len(sse_lines(first))))
        self.assertEqual(price, 150000)
        self.assertTrue(called)
        self.assertIs(entry["partial"], True)
        self.assertEqual(entry["out_flight"], "TW207")
        self.assertTrue(entry["full_wait"])  # 끝까지 기다렸지만 끊긴 것: 2단계 후보에서 빠짐

    def test_quick_result_is_partial_without_full_wait(self):
        first = event([fare_mapping("O1", "I1", 150000)], ITINS)
        lines = sse_lines(first) + sse_lines(event([fare_mapping("O2", "I2", 99000)], ITINS, completed=True))
        clock = iter(range(0, 1000, 10))  # 호출될 때마다 10초씩 지난 것처럼
        orig = nf.time.monotonic
        nf.time.monotonic = lambda: next(clock)
        try:
            progress = {}
            d = date.today() + timedelta(days=30)
            price, _ = nf.search_one_date(FakeSession(FakeResponse(lines)), "ICN", "FUK", 2, d, progress,
                                          quick_seconds=5)
        finally:
            nf.time.monotonic = orig
        entry = progress[nf.task_key("ICN", "FUK", 2, d)]
        self.assertEqual(price, 150000)  # 두 번째(더 싼) 이벤트 전에 끊음
        self.assertIs(entry["partial"], True)
        self.assertNotIn("full_wait", entry)

    def test_complete_result_has_no_partial_mark(self):
        done = event([fare_mapping("O2", "I2", 99000)], ITINS, completed=True)
        price, _, entry = self.run_search(FakeResponse(sse_lines(done)))
        self.assertEqual(price, 99000)
        self.assertNotIn("partial", entry)
        self.assertFalse(nf.is_stale(entry, stale_after_days=3))


# ------------------------------------------------------------------------------
# progress 기록, 오래됨 판정, 결과 표
# ------------------------------------------------------------------------------

class ProgressTests(unittest.TestCase):
    NOW = datetime(2026, 12, 15, 9, 0, 0)

    def test_make_progress_entry(self):
        best = {"price": 99000, "out_flight": "7C1401", "in_flight": "7C1402"}
        self.assertEqual(nf.make_progress_entry(best, False, self.NOW), {
            "price": 99000, "out_flight": "7C1401", "in_flight": "7C1402", "scanned_at": "2026-12-15T09:00:00",
        })
        self.assertTrue(nf.make_progress_entry(best, True, self.NOW)["partial"])
        # 가격이 없으면 부분 결과 표시도 붙이지 않는다
        self.assertNotIn("partial", nf.make_progress_entry(None, True, self.NOW))

    def test_is_stale(self):
        fresh = datetime.now().isoformat(timespec="seconds")
        old = (datetime.now() - timedelta(days=5)).isoformat(timespec="seconds")
        self.assertFalse(nf.is_stale({"price": 1, "out_flight": "", "scanned_at": fresh}, 3))
        # 부분 결과도 날짜로만 판단 (기준 근처는 2단계에서 따로 끝까지 다시 받음)
        self.assertFalse(nf.is_stale({"price": 1, "out_flight": "", "scanned_at": fresh, "partial": True}, 3))
        self.assertTrue(nf.is_stale({"price": 1, "out_flight": "", "scanned_at": old}, 3))
        self.assertTrue(nf.is_stale({"price": 1, "scanned_at": fresh}, 3))  # 편명 항목 없는 예전 저장분
        self.assertTrue(nf.is_stale({"price": None, "scanned_at": "nonsense"}, 3))

    def test_results_carry_partial_column(self):
        # 다음 주 월요일 출발 2박(월~수) = 평일
        d = date.today() + timedelta(days=7 + (7 - date.today().weekday()) % 7)
        progress = {
            nf.task_key("ICN", "FUK", 2, d): {"price": 120000, "out_flight": "A", "in_flight": "B",
                                              "scanned_at": "2026-12-15T09:00:00", "partial": True},
            nf.task_key("GMP", "KIX", 2, d): {"price": 100000, "out_flight": "C", "in_flight": "D",
                                              "scanned_at": "2026-12-15T09:00:00"},
            nf.task_key("PUS", "FUK", 2, d): {"price": 200000, "scanned_at": "2026-12-15T09:00:00"},  # 기준 초과
        }
        rows = nf.build_results_from_progress(progress, weekend_max=200000, weekday_max=150000)
        self.assertEqual([r["가격(성인1인)"] for r in rows], [100000, 120000])
        self.assertEqual([r["부분 결과"] for r in rows], ["", "예"])
        self.assertEqual(rows[0]["주말/평일"], "평일")


class DbRowsTests(unittest.TestCase):
    PROGRESS = {
        "ICN|FUK|2|2027-01-20": {"price": 120000, "out_flight": "A", "in_flight": "B",
                                 "scanned_at": "2026-12-15T09:00:00", "partial": True},
        "GMP|KIX|3|2027-01-21": {"price": None, "out_flight": "", "in_flight": "",
                                 "scanned_at": "2026-12-14T09:00:00"},
    }

    def test_partial_flag_not_sent_by_default(self):
        rows = db_sync.build_rows(self.PROGRESS)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all("partial" not in r for r in rows))

    def test_partial_flag_sent_when_enabled(self):
        rows = {r["dep"]: r for r in db_sync.build_rows(self.PROGRESS, include_partial=True)}
        self.assertIs(rows["ICN"]["partial"], True)
        self.assertIs(rows["GMP"]["partial"], False)

    def test_skips_already_uploaded(self):
        rows = db_sync.build_rows(self.PROGRESS, last="2026-12-14T09:00:00")
        self.assertEqual([r["dep"] for r in rows], ["ICN"])


# ------------------------------------------------------------------------------
# 설정 파일
# ------------------------------------------------------------------------------

class SettingsTests(unittest.TestCase):
    def load(self, content):
        return flight_settings.load_settings(self._write(content))

    def test_missing_file_gives_defaults(self):
        self.assertEqual(flight_settings.load_settings(Path(tempfile.gettempdir()) / "no_such_settings.json"),
                         flight_settings.DEFAULTS)

    def test_defaults_match_previous_constants(self):
        d = flight_settings.DEFAULTS
        self.assertEqual((d["weekend_max_price"], d["weekday_max_price"]), (200000, 150000))
        self.assertEqual((d["request_delay_sec"], d["backoff_on_error_sec"], d["max_retries_per_call"]), (1.8, 30, 3))
        self.assertEqual((d["workers"], d["max_calls_per_run"], d["refresh_days"]), (3, 200, 3))
        self.assertEqual((d["coarse_step"], d["refine_top"], d["smart_top"], d["retry_passes"]), (4, 15, 10, 1))
        self.assertEqual((d["quick_seconds"], d["exact_margin"], d["exact_top"]), (15, 1.15, 5))
        self.assertEqual((d["connect_timeout_sec"], d["read_timeout_sec"]), (10, 45))
        self.assertEqual(list(d["domestic_airports"]), ["ICN", "GMP", "PUS", "TAE", "CJJ"])
        self.assertEqual(d["trip_nights"], [2, 3])

    def test_example_file_matches_defaults(self):
        s = flight_settings.load_settings(ROOT / "settings.example.json")
        self.assertEqual(s, flight_settings.DEFAULTS)

    def test_override_some_values(self):
        s = self.load('﻿{"_메모": "x", "weekday_max_price": 180000, "workers": 2, '
                      '"japan_airports": {"fuk": "후쿠오카"}, "ui_defaults": {"days": 14}}')
        self.assertEqual(s["weekday_max_price"], 180000)
        self.assertEqual(s["workers"], 2)
        self.assertEqual(s["japan_airports"], {"FUK": "후쿠오카"})
        self.assertEqual(s["ui_defaults"]["days"], 14)
        self.assertEqual(s["ui_defaults"]["airports"], ["ICN"])  # 안 적은 건 기본값
        self.assertEqual(s["weekend_max_price"], 200000)

    def test_bad_values_fall_back(self):
        with self.assertLogs("flight_settings", level="WARNING"):
            s = flight_settings.load_settings(self._write(
                '{"workers": 0, "weekday_max_price": "15만", "trip_nights": [], '
                '"domestic_airports": {"인천": "x"}, "max_calls_per_run": 2.5, "typo_key": 1, '
                '"db_upload_partial": "yes", "ui_defaults": {"nights": [9]}}'))
        d = flight_settings.DEFAULTS
        for k in ("workers", "weekday_max_price", "trip_nights", "domestic_airports", "max_calls_per_run",
                  "db_upload_partial", "ui_defaults"):
            self.assertEqual(s[k], d[k], k)
        self.assertNotIn("typo_key", s)

    def test_broken_json_gives_defaults(self):
        with self.assertLogs("flight_settings", level="WARNING"):
            s = flight_settings.load_settings(self._write('{"workers": 2,}'))
        self.assertEqual(s, flight_settings.DEFAULTS)

    def _write(self, content):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        tmp.write(content)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return Path(tmp.name)


class NotifyMessageTests(unittest.TestCase):
    """검색 완료 알림(ntfy)에 넣는 건수·최저가 요약."""

    TODAY = date(2027, 1, 10)

    def setUp(self):
        self.d1 = date(2027, 1, 15)  # 금
        self.d2 = date(2027, 1, 19)  # 화
        self.progress = {
            nf.task_key("ICN", "FUK", 2, self.d1): {"price": 180000},
            nf.task_key("GMP", "KIX", 3, self.d1): {"price": 128000},
            nf.task_key("PUS", "FUK", 2, self.d2): {"price": 141000},
            nf.task_key("ICN", "NRT", 2, self.d2): {"price": 250000},
            nf.task_key("ICN", "OKA", 2, self.d2): {"price": None},  # 직항 없음
            nf.task_key("TAE", "FUK", 2, self.d2): {"price": 90000},  # 이번 실행에서 안 다룬 건
        }
        self.tasks = [
            ("ICN", "FUK", 2, self.d1), ("GMP", "KIX", 3, self.d1), ("PUS", "FUK", 2, self.d2),
            ("ICN", "NRT", 2, self.d2), ("ICN", "OKA", 2, self.d2),
            ("GMP", "KIX", 3, self.d1),  # 2단계에서 한 번 더 다룬 건 (중복)
        ]

    def test_count_and_top3(self):
        title, msg = nf.build_notify_message(self.progress, self.tasks, 200000, 150000, today=self.TODAY)
        self.assertEqual(title, "항공권 데이터 조회 완료 · 최저 128,000원")
        lines = msg.split("\n")
        # 가격 있는 건 4건 (중복·가격 없음·이번에 안 다룬 건 제외), 기준 이하: 128,000(주말) 141,000(평일) 180,000(주말)
        self.assertEqual(lines[0], "가격 찾은 조합 4건 (기준 이하 3건)")
        self.assertEqual(lines[1], "1. 128,000원 김포→오사카 1/15(금) 3박")
        self.assertEqual(lines[2], "2. 141,000원 부산→후쿠오카 1/19(화) 2박")
        self.assertEqual(lines[3], "3. 180,000원 인천→후쿠오카 1/15(금) 2박")
        self.assertEqual(len(lines), 4)
        self.assertLess(len(msg), 200)  # 폰 알림에서 한눈에 보이는 길이

    def test_nothing_priced(self):
        title, msg = nf.build_notify_message({}, self.tasks, 200000, 150000, today=self.TODAY)
        self.assertEqual(title, "항공권 데이터 조회 완료")
        self.assertIn("가격을 찾은 항공권이 없습니다", msg)

    def test_past_departures_skipped(self):
        title, msg = nf.build_notify_message(self.progress, self.tasks, 200000, 150000, today=date(2027, 1, 16))
        self.assertTrue(msg.startswith("가격 찾은 조합 2건"))
        self.assertIn("최저 141,000원", title)

    def test_exact_task_tuples_accepted(self):
        tasks = [t + ("exact",) for t in self.tasks]
        _, msg = nf.build_notify_message(self.progress, tasks, 200000, 150000, today=self.TODAY)
        self.assertTrue(msg.startswith("가격 찾은 조합 4건"))

    def _run_auto_notify(self, *args):
        sent = []

        class FakeNtfy:
            @staticmethod
            def is_configured():
                return True

            @staticmethod
            def send(title, message, **kw):
                sent.append((title, message))

        class FakeLoader:
            def create_module(self, spec):
                return None

            def exec_module(self, module):
                module.is_configured = FakeNtfy.is_configured
                module.send = FakeNtfy.send

        import importlib.util
        from unittest import mock
        spec = importlib.util.spec_from_loader("ntfy_notify", FakeLoader())
        with mock.patch("importlib.util.spec_from_file_location", return_value=spec):
            nf.auto_notify(*args)
        return sent

    def test_auto_notify_sends_summary(self):
        future = date.today() + timedelta(days=5)
        progress = {nf.task_key("ICN", "FUK", 2, future): {"price": 99000}}
        sent = self._run_auto_notify(progress, [("ICN", "FUK", 2, future)], 200000, 150000)
        self.assertEqual(len(sent), 1)
        self.assertIn("최저 99,000원", sent[0][0])
        self.assertIn("1. 99,000원 인천→후쿠오카", sent[0][1])

    def test_auto_notify_still_sends_when_summary_fails(self):
        broken = {nf.task_key("ICN", "FUK", 2, date.today() + timedelta(days=5)): {"price": "알수없음"}}
        sent = self._run_auto_notify(broken, [("ICN", "FUK", 2, date.today() + timedelta(days=5))])
        self.assertEqual(sent, [(nf.NOTIFY_TITLE, nf.NOTIFY_FALLBACK_MESSAGE)])

    def test_auto_notify_without_data_sends_plain_alert(self):
        self.assertEqual(self._run_auto_notify(), [(nf.NOTIFY_TITLE, nf.NOTIFY_FALLBACK_MESSAGE)])


if __name__ == "__main__":
    unittest.main()
