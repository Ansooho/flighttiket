# -*- coding: utf-8 -*-
"""주간 TOP 5 화면의 서버 쪽(top_shorts.py) 테스트. 네트워크 없이 돕니다."""

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import auto_shorts  # noqa: E402
import flight_ui  # noqa: E402
import top_shorts as ts  # noqa: E402

search = flight_ui.search
TODAY = date(2026, 12, 17)


def entry(price, scanned="2026-12-17T05:40:00", **kw):
    return {"price": price, "out_flight": "7C1", "in_flight": "7C2", "scanned_at": scanned, **kw}


class TopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.progress = Path(tmp.name) / "progress.json"
        for p in (mock.patch.object(search, "PROGRESS_FILE", self.progress), mock.patch.object(ts, "UPLOADS_FILE", Path(tmp.name) / "top.json"),
                  mock.patch.object(ts, "REMINDER_FILE", Path(tmp.name) / "reminder.json"),
                  mock.patch.object(ts, "CHECKER", ts.Checker()), mock.patch.object(search, "auto_db_sync"), mock.patch.object(search, "get_session")):
            p.start()
            self.addCleanup(p.stop)

    def save(self, d):
        self.progress.write_text(json.dumps(d), encoding="utf-8")

    def view(self, *a):
        return ts.view(search, *a, today=TODAY)

    def test_week_names(self):
        self.assertEqual([ts.week_of(date(2027, 1, d))[1:] for d in (3, 4, 18, 24, 25, 31)], [(12, 5), (1, 1), (1, 3), (1, 3), (1, 4), (1, 4)])

    def test_ranking(self):
        self.save({
            "ICN|KIX|3|2027-01-18": entry(300000), "PUS|KIX|3|2027-01-22": entry(280000, scanned="2026-12-11T05:40:00"),
            "PUS|KMJ|2|2027-01-19": entry(292500), "PUS|KMJ|2|2027-01-20": entry(256900, partial=True),
            "PUS|FUK|2|2027-01-19": entry(260000), "GMP|NRT|2|2027-01-24": entry(290000),
            "ICN|CTS|2|2027-01-19": entry(90000, scanned="2026-12-03T05:40:00"),  # 14일보다 오래된 검색
            "ICN|OKA|2|2027-01-25": entry(90000), "ICN|OKA|2|2026-12-17": entry(80000),  # 다른 주, 이미 떠난 표
            "FUK|ICN|2|2027-01-18": entry(200000), "FUK|GMP|2|2027-01-19": entry(190000), "KIX|PUS|2|2027-01-20": entry(210000),
        })
        top = lambda v: [(r["dep"], r["arr"], r["price"], r["fresh"]) for r in v["items"]]
        v = self.view()
        self.assertEqual([(w["from"], w["label"], w["days"]) for w in v["weeks"]], [("2027-01-18", "1월 셋째 주", 5), ("2027-01-25", "1월 넷째 주", 1)])
        self.assertEqual(v["week"], "2027-01-18")  # 검색해 둔 날짜가 가장 많은 주부터
        self.assertEqual(top(v), [("PUS", "KMJ", 256900, False), ("PUS", "FUK", 260000, True), ("PUS", "KIX", 280000, False), ("GMP", "NRT", 290000, True)])
        r = v["row"]
        self.assertEqual((r["arr"], len(r["top"]), r["top_theme"]["key"], r["top_theme"]["n"], len(r["top_days"])), ("KMJ", 4, "2027-01-18w", 3, 5))
        self.assertEqual([d["code"] for d in v["deps"]], [a for a in search.DOMESTIC_AIRPORTS if a in ("ICN", "GMP", "PUS")])
        v = self.view("kr", "2027-01-18", "PUS")
        self.assertEqual((top(v), v["row"]["top_theme"]["key"]), ([("PUS", "KMJ", 256900, False), ("PUS", "FUK", 260000, True), ("PUS", "KIX", 280000, False)], "2027-01-18w|PUS"))
        v = self.view("jp")  # 한국행은 출발 도시마다 하나, 두 도시뿐이라 영상은 못 만들어요
        self.assertEqual((top(v), v["row"]), ([("FUK", "GMP", 190000, True), ("KIX", "PUS", 210000, True)], None))

    def test_empty(self):
        v = self.view()
        self.assertEqual((v["weeks"], v["items"], v["row"]), ([], [], None))
        self.assertRaises(ValueError, self.view, "xx")

    def test_check_again(self):
        d = {f"PUS|{a}|2|2027-01-{n}": entry(p + n, scanned="2026-12-15T05:40:00")
             for n in range(18, 23) for a, p in (("KMJ", 250000), ("FUK", 260000), ("KIX", 280000), ("NRT", 400000))}
        d["PUS|KMJ|2|2027-01-18"]["price"] = 100000  # 저장된 값은 싸지만 지금은 50만 원
        d["PUS|KIX|2|2027-01-18"]["price"] = 200000  # 네이버가 응답하지 않는 표
        d["FUK|ICN|2|2027-02-01"] = entry(1)
        self.save(d)
        asked = []

        def fake(session, dep, arr, nights, dep_date, progress):
            k = search.task_key(dep, arr, nights, dep_date)
            asked.append(k)
            if k != "PUS|KIX|2|2027-01-18":
                progress[k] = entry(500000 if k == "PUS|KMJ|2|2027-01-18" else d[k]["price"], partial=True, full_wait=True)
        with mock.patch.object(search, "search_one_date", fake):
            ts.CHECKER.start(search, "kr", "2027-01-18", today=TODAY)
            ts.CHECKER.thread.join(20)
        self.assertEqual([(r["arr"], r["dep_date"][-2:], r["price"], r["fresh"]) for r in self.view()["items"]],
                         [("KIX", "18", 200000, False), ("KMJ", "19", 250019, True), ("FUK", "18", 260018, True), ("NRT", "18", 400018, True)])
        st = ts.CHECKER.status()
        self.assertEqual((st["running"], st["done"], st["total"], st["failed"], st["error"]), (False, 7, 7, 1, ""))  # 4장, 그다음 새로 든 구마모토와 같은 도시의 다음 표 2장
        self.assertEqual(len(asked), len(set(asked)))
        self.assertEqual(len(search.load_progress()), len(d))  # 다른 가격은 그대로
        search.auto_db_sync.assert_called_once()

    def test_keeps_checking_until_all_confirmed(self):
        # 구마모토는 날짜 7개가 모두 옛날 가격보다 비싸져서, 확인할 때마다 다음 날짜가 순위에 들어와요
        old = "2026-12-15T05:40:00"
        d = {f"PUS|KMJ|2|2027-01-{n}": entry(200000 + n, old) for n in range(18, 25)}
        d.update({f"PUS|{a}|2|2027-01-18": entry(300000, old) for a in ("FUK", "KIX")})
        self.save(d)

        def fake(session, dep, arr, nights, dep_date, progress):
            k = search.task_key(dep, arr, nights, dep_date)
            progress[k] = entry(d[k]["price"] + 50000)
        with mock.patch.object(search, "search_one_date", fake):
            ts.CHECKER.start(search, "kr", "2027-01-18", today=TODAY)
            ts.CHECKER.thread.join(20)
        self.assertTrue(all(r["fresh"] for r in self.view()["items"]))
        self.assertEqual(ts.CHECKER.status()["done"], 9)

    def test_todays_price_is_replaced_but_just_checked_is_skipped(self):
        now = ts.datetime.now()
        today, at = now.date(), lambda h: (now - ts.timedelta(minutes=h)).isoformat(timespec="seconds")
        day = today + ts.timedelta(days=30)
        key = lambda a: f"PUS|{a}|2|{day}"
        self.save({key("KMJ"): entry(250000, at(0)[:11] + "00:00:00"), key("FUK"): entry(260000, at(0)), key("KIX"): entry(280000, at(0), partial=True)})
        asked = []

        def fake(session, dep, arr, nights, dep_date, progress):
            asked.append(arr)
            progress[search.task_key(dep, arr, nights, dep_date)] = {**entry(255000, at(0)), "full_wait": True}
        with mock.patch.object(ts, "RECENT_MIN", 0.5 if now.hour == 0 else 30), mock.patch.object(search, "search_one_date", fake):
            ts.CHECKER.start(search, "kr", day.isoformat(), today=today)
            ts.CHECKER.thread.join(20)
            items = ts.view(search, today=today)["items"]
        self.assertEqual(sorted(asked), ["KIX", "KMJ"])  # 오늘 새벽 가격과 빠른 확인 값은 다시, 방금 확인한 값은 건너뜀
        self.assertEqual(search.load_progress()[key("KMJ")]["price"], 255000)  # 저장된 가격이 바뀜 (검색 결과 표도 같은 파일을 봐요)
        self.assertTrue(all(r["recent"] for r in items))

    def test_broken_file_is_not_overwritten(self):
        self.progress.write_text("{broken", encoding="utf-8")
        self.assertRaises(RuntimeError, ts.Checker._save, search, {"PUS|FUK|2|2027-01-18": entry(1)})
        self.assertEqual(self.progress.read_text(encoding="utf-8"), "{broken")

    def test_uploaded_week_is_marked(self):
        self.save({f"PUS|{a}|2|2027-01-18": entry(200000) for a in ("KMJ", "FUK", "KIX")})
        ts.record_upload({"key": "2027-01-18w", "dir": "kr", "video_id": "abc"})
        self.assertEqual(self.view()["weeks"][0]["uploaded"]["video_id"], "abc")
        self.assertIsNone(self.view("kr", "2027-01-18", "PUS")["weeks"][0]["uploaded"])  # 부산 출발 순위는 따로
        self.assertRaises(ValueError, ts.record_upload, {"key": "2027-01-18w", "dir": "kr"})

    def remind(self, day, today, send=None):
        """보낸 알림들. day: 자동 검색이 방금 본 출발일."""
        sent = []
        with mock.patch("builtins.print"):
            ts.remind(search, day, ["kr", "jp"], today=today, send=send or (lambda title, msg, **kw: sent.append((title, msg)) or True))
        return sent

    def week(self, days, routes=(("PUS", "KMJ", 256900), ("PUS", "FUK", 260000), ("ICN", "KIX", 280000))):
        """출발일마다 30일 전에 검색한 가격."""
        return {f"{dep}|{arr}|2|2027-01-{n}": entry(p, f"{date(2027, 1, n) - ts.timedelta(days=30)}T05:40:00") for n in days for dep, arr, p in routes}

    def test_reminder_when_week_is_complete(self):
        self.save(self.week(range(18, 24)))
        self.assertEqual(self.remind(date(2027, 1, 23), date(2026, 12, 24)), [])  # 토요일 몫까지: 아직 (지난주는 가격이 없음)
        self.save(self.week(range(18, 25)))
        [(title, msg)] = self.remind(date(2027, 1, 24), date(2026, 12, 25))
        self.assertEqual(title, "TOP 5 영상 올릴 차례 · 1월 셋째 주 (1/18~1/24)")
        self.assertIn("일본행: 7일치 다 모임, 1위 부산→구마모토 256,900원", msg)
        self.assertNotIn("한국행", msg)  # 가격이 없는 방향은 빼요
        self.assertNotIn("빠진 날", msg)
        self.assertIn("지금 가격으로 다시 확인", msg)
        self.assertEqual(self.remind(date(2027, 1, 25), date(2026, 12, 26)), [])  # 한 번만

    def test_reminder_names_missing_days_and_catches_up(self):
        # 19일과 일요일(24일) 몫을 검색하는 날 PC가 꺼져 있었음 -> 다음 검색 때 알림
        self.save(self.week([18, 20, 21, 22, 23, 25]))
        [(_, msg)] = self.remind(date(2027, 1, 25), date(2026, 12, 26))
        self.assertIn("7일 중 5일 (빠진 날 1/19, 1/24)", msg)
        self.assertIn("그 날짜만 검색하면 채워져요", msg)

    def test_reminder_retries_when_not_sent(self):
        self.save(self.week(range(18, 25)))
        day, today = date(2027, 1, 24), date(2026, 12, 25)
        self.remind(day, today, send=lambda *a, **kw: False)  # ntfy 설정 없음
        with self.assertRaises(OSError):
            self.remind(day, today, send=mock.Mock(side_effect=OSError("인터넷 끊김")))
        self.assertEqual(len(self.remind(day, today)), 1)

    def test_no_reminder_for_uploaded_week(self):
        self.save(self.week(range(18, 25)))
        ts.record_upload({"key": "2027-01-18w", "dir": "kr", "video_id": "abc"})
        self.assertEqual(self.remind(date(2027, 1, 24), date(2026, 12, 25)), [])


if __name__ == "__main__":
    unittest.main()
