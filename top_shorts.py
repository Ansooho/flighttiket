#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
"TOP 5 영상" 화면(ui/top.js)의 서버 쪽: 출발 주를 고르면 저장된 가격으로 도시별 최저가 순위를 뽑고,
버튼을 누르면 순위에 드는 표를 네이버에서 지금 가격으로 다시 확인합니다.

- 저절로 만들거나 올리지 않습니다. 사람이 화면에서 목록을 보고 [영상 만들기], [유튜브 업로드]를 누릅니다.
- 저장된 가격(data/progress.json)은 날짜마다 검색한 날이 다르고 일찍 끊은 값(partial)도 있어서,
  표마다 "지금 가격 확인됨"인지 알려 주고 다시 확인할 수 있게 합니다.
- 올린 순위는 data/top_uploads.json 에 적습니다 (표 한 장의 영상이 아니라서 shorts_log.py 의 기록과는 따로예요).
- 자동 검색(daily_search.py)이 끝나면 --remind 로 불려서, 한 주(월~일)의 출발일이 다 모인 날
  "TOP 5 영상 올릴 차례"라고 휴대폰(ntfy)으로 한 번 알려 줍니다. 만들고 올리는 건 사람이 합니다.
"""

import argparse
import json
import queue
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import auto_shorts

UPLOADS_FILE = Path(__file__).resolve().parent / "data" / "top_uploads.json"
REMINDER_FILE = UPLOADS_FILE.with_name("top_reminder.json")  # 마지막으로 알린 주
TOP_DAYS = 14            # 최근 이 날수 안에 검색한 가격만 써요
TOP_MAX, TOP_MIN = 5, 3  # 도시가 TOP_MIN 곳보다 적으면 영상을 만들지 않아요
TOP_ROUNDS = 30          # 다시 확인하고 순위를 새로 뽑는 최대 횟수 (보통 몇 번 만에 다 확인돼요. 끝없이 돌지 않게만)
RECENT_MIN = 30          # 이 분 안에 끝까지 받은 가격은 다시 확인하지 않아요 (못 받은 것만 이어서 확인하게)
CHECK_WORKERS = 3        # 동시에 다시 확인하는 표 수
WEEK_NAMES = ["첫", "둘", "셋", "넷", "다섯"]
SAME_CITY = auto_shorts.SAME_CITY  # 같은 도시의 공항


# ------------------------------------------------------------------------------
# 순위 뽑기
# ------------------------------------------------------------------------------

def week_of(d: date) -> tuple:
    """(월요일, 달, 몇째 주). 주는 월~일이고, 목요일이 있는 달의 주로 세요 (2027-01-18 -> 1월 셋째 주)."""
    mon = d - timedelta(days=d.weekday())
    thu = mon + timedelta(days=3)
    return mon, thu.month, (thu.day - 1) // 7 + 1


def theme_of(monday: date, dep: str = "") -> dict:
    """ui/shorts.js 의 순위 영상이 읽는 top_theme."""
    mon, month, n = week_of(monday)
    return {"key": f"{mon.isoformat()}w" + (f"|{dep}" if dep else ""), "kind": "week", "dep": dep, "month": month, "n": n,
            "from": mon.isoformat(), "to": (mon + timedelta(days=6)).isoformat()}


def usable(rows: list, today: date, direction_of, direction: str) -> list:
    """이 방향에서 순위에 쓸 수 있는 표: 최근 TOP_DAYS 일 안에 검색했고, 아직 떠나지 않은 것."""
    out = []
    for r in rows:
        if direction_of(r["dep"]) != direction or r["dep_date"] <= today:
            continue
        try:
            age = (today - date.fromisoformat(r["scanned_at"][:10])).days
        except ValueError:
            continue
        if 0 <= age < TOP_DAYS:
            out.append(r)
    return out


def in_theme(rows: list, theme: dict) -> list:
    return [r for r in rows if theme["from"] <= r["dep_date"].isoformat() <= theme["to"] and theme["dep"] in ("", r["dep"])]


def city_of(r: dict, direction: str, dep: str = "") -> str:
    code = r["dep" if direction == "jp" and not dep else "arr"]
    return SAME_CITY.get(code, code)


def rank_of(r: dict) -> tuple:
    return r["price"], r["partial"], r["dep_date"], r["nights"], r["dep"], r["arr"]


def top_fares(pool: list, direction: str, dep: str = "") -> list:
    """도시마다 가장 싼 표 하나씩, 싼 순서로 최대 5개.
    dep(출발 공항)이 있으면 도착 도시별로, 없으면 일본 쪽 도시별로 (일본행은 도착, 한국행은 출발 도시)."""
    best = {}
    for r in pool:
        city, rank = city_of(r, direction, dep), rank_of(r)
        if city not in best or rank < best[city][0]:
            best[city] = (rank, r)
    return sorted((r for _, r in best.values()), key=lambda r: (r["price"], r["dep_date"], r["dep"], r["arr"]))[:TOP_MAX]


def weeks_of(rows: list) -> list:
    """검색해 둔 출발일이 있는 주들. days: 그 주 7일 가운데 검색해 둔 출발일 수."""
    days = {}
    for r in rows:
        days.setdefault(week_of(r["dep_date"])[0], set()).add(r["dep_date"])
    out = []
    for mon in sorted(days):
        t = theme_of(mon)
        out.append({"from": t["from"], "to": t["to"], "days": len(days[mon]), "label": f"{t['month']}월 {WEEK_NAMES[t['n'] - 1]}째 주"})
    return out


def key_of(r: dict) -> tuple:
    return r["dep"], r["arr"], r["nights"], r["dep_date"]


def is_fresh(search, progress: dict, r: dict, today: date) -> bool:
    """오늘 네이버에서 끝까지 받은 가격인지."""
    e = progress.get(search.task_key(*key_of(r))) or {}
    return r["scanned_at"][:10] == today.isoformat() and (not r["partial"] or bool(e.get("full_wait")))


def is_recent(search, progress: dict, r: dict, today: date) -> bool:
    """방금(RECENT_MIN 분 안에) 끝까지 받은 가격인지. 오늘 새벽 가격은 그사이 바뀌었을 수 있어서 다시 확인할 수 있어야 해요."""
    try:
        age = datetime.now() - datetime.fromisoformat(r["scanned_at"])
    except (ValueError, TypeError):
        return False
    return is_fresh(search, progress, r, today) and timedelta(0) <= age < timedelta(minutes=RECENT_MIN)


# ------------------------------------------------------------------------------
# 화면에 줄 내용
# ------------------------------------------------------------------------------

_file_lock = threading.Lock()  # progress.json 을 쓰는 도중에 읽지 않게


def load_progress(search) -> dict:
    with _file_lock:
        return search.load_progress()


def view(search, direction: str = "kr", week: str = "", dep: str = "", today: date = None) -> dict:
    """화면 한 장: 고를 수 있는 주·출발 공항, 고른 주의 순위, 영상에 넘길 한 줄(row)."""
    if direction not in search.DIRECTIONS:
        raise ValueError("방향이 올바르지 않습니다.")
    today = today or date.today()
    progress = load_progress(search)
    rows = usable(auto_shorts.fare_rows(progress), today, search.direction_of, direction)
    deps = sorted({r["dep"] for r in rows}, key=list(search.airports_for(direction)[0]).index)
    if dep not in deps:
        dep = ""
    weeks = weeks_of([r for r in rows if dep in ("", r["dep"])])
    done = {u["key"]: u for u in load_uploads() if u.get("dir") == direction}
    for w in weeks:
        w["uploaded"] = done.get(theme_of(date.fromisoformat(w["from"]), dep)["key"])
    out = {"dir": direction, "dep": dep, "deps": [{"code": d, "label": search.airport_label(d)} for d in deps], "weeks": weeks,
           "week": "", "items": [], "row": None, "min": TOP_MIN, "check": CHECKER.status()}
    if not weeks:
        return out
    if week not in [w["from"] for w in weeks]:  # 처음에는 검색해 둔 날짜가 가장 많은 주
        week = max(weeks, key=lambda w: w["days"])["from"]
    theme = theme_of(date.fromisoformat(week), dep)
    pool = in_theme(rows, theme)
    items = top_fares(pool, direction, dep)
    out["week"] = week
    limits = (search.WEEKEND_MAX_PRICE, search.WEEKDAY_MAX_PRICE)
    vrows = [auto_shorts.video_row(r, [], today, search.airport_label, *limits) for r in items]
    out["items"] = [{**v, "partial": r["partial"], "fresh": is_fresh(search, progress, r, today), "recent": is_recent(search, progress, r, today),
                     "link": search.build_link(r["dep"], r["arr"], r["dep_date"], r["dep_date"] + timedelta(days=r["nights"]))}
                    for v, r in zip(vrows, items)]
    if len(items) >= TOP_MIN:
        # 1위 표에 순위 목록, 어떤 순위인지, 비교한 출발일을 붙인 것 (모든 날짜를 검색한 게 아니라서 영상과 설명에 적어요)
        out["row"] = {**vrows[0], "top": vrows, "top_theme": theme, "top_days": sorted({r["dep_date"].isoformat() for r in pool}),
                      "turn": today.toordinal()}
    return out


# ------------------------------------------------------------------------------
# 지금 가격으로 다시 확인
# ------------------------------------------------------------------------------

class Checker:
    def __init__(self):
        self.lock = threading.Lock()
        self.thread = None
        self.done = self.total = self.failed = 0
        self.error, self.what = "", None

    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def status(self) -> dict:
        return {"running": self.running(), "done": self.done, "total": self.total, "failed": self.failed, "error": self.error, "what": self.what}

    def start(self, search, direction: str, week: str, dep: str = "", today: date = None):
        if direction not in search.DIRECTIONS:
            raise ValueError("방향이 올바르지 않습니다.")
        theme = theme_of(date.fromisoformat(week), dep)
        with self.lock:
            if self.running():
                raise RuntimeError("이미 가격을 확인하고 있어요.")
            self.done = self.total = self.failed = 0
            self.error, self.what = "", {"dir": direction, "week": theme["from"], "dep": dep}
            self.thread = threading.Thread(target=self._run, args=(search, direction, theme, today or date.today()), daemon=True)
            self.thread.start()

    def _run(self, search, direction, theme, today):
        try:
            tried = set()
            for _ in range(TOP_ROUNDS):  # 비싸졌으면 순위를 새로 뽑고, 새로 든 표도 확인해요
                progress = load_progress(search)
                pool = in_theme(usable(auto_shorts.fare_rows(progress), today, search.direction_of, direction), theme)
                left = [r for r in pool if not is_recent(search, progress, r, today) and key_of(r) not in tried]
                top = {key_of(r) for r in top_fares(pool, direction, theme["dep"])}
                todo = [r for r in left if key_of(r) in top]
                if not todo:
                    break
                # 한두 장만 남았으면, 비싸졌을 때 다음 차례가 될 같은 도시의 싼 표도 같이 확인해요 (동시에 돌아서 시간은 비슷해요)
                cities = {city_of(r, direction, theme["dep"]) for r in todo}
                spare = sorted((r for r in left if key_of(r) not in top and city_of(r, direction, theme["dep"]) in cities), key=rank_of)
                todo += spare[:max(0, CHECK_WORKERS - len(todo))]
                tried |= {key_of(r) for r in todo}
                self.total += len(todo)
                self._search_all(search, todo)
        except Exception as e:
            self.error = str(e)[:200] or e.__class__.__name__
        if self.done > self.failed:
            try:
                search.auto_db_sync()  # 폰 대시보드도 같은 가격을 보게 (설정이 없으면 건너뜀)
            except Exception as e:
                print("[TOP 5] DB 업로드 실패:", e)

    def _search_all(self, search, todo):
        jobs = queue.Queue()
        for r in todo:
            jobs.put(r)

        def work():
            while True:
                try:
                    r = jobs.get_nowait()
                except queue.Empty:
                    return
                got = {}
                try:
                    search.search_one_date(search.get_session(), *key_of(r), got)
                    if got:
                        self._save(search, got)
                except Exception as e:
                    got = {}
                    print(f"[TOP 5] 가격 확인 실패 ({r['dep']}->{r['arr']} {r['dep_date']}): {e}")
                with self.lock:
                    self.done += 1
                    self.failed += not got
        # 프로그램을 끌 때 기다리지 않게 daemon 스레드로
        threads = [threading.Thread(target=work, daemon=True) for _ in range(min(CHECK_WORKERS, len(todo)))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    @staticmethod
    def _save(search, got: dict):
        """확인한 것만 최신 파일에 더해요."""
        with _file_lock:
            progress = search.load_progress()
            if not progress:  # 파일을 읽지 못한 것 (확인할 표가 여기서 나왔으니 비어 있을 수 없어요). 덮어쓰면 저장된 가격이 사라져요
                raise RuntimeError("저장된 가격 파일을 읽지 못했어요")
            progress.update(got)
            search.save_progress(progress)


CHECKER = Checker()


# ------------------------------------------------------------------------------
# 올린 순위 기록
# ------------------------------------------------------------------------------

_uploads_lock = threading.Lock()


def load_uploads() -> list:
    v = auto_shorts.load_json(UPLOADS_FILE, [])
    return [u for u in v if isinstance(u, dict) and u.get("key") and u.get("video_id")]


def record_upload(body: dict) -> dict:
    vid, key, direction = (str(body.get(k) or "")[:60] for k in ("video_id", "key", "dir"))
    if not vid or not key or direction not in ("kr", "jp"):
        raise ValueError("업로드 기록 모양이 올바르지 않아요")
    e = {"key": key, "dir": direction, "video_id": vid, "at": datetime.now().isoformat(timespec="seconds")}
    with _uploads_lock:
        auto_shorts.save_json(UPLOADS_FILE, [u for u in load_uploads() if u["video_id"] != vid][-500:] + [e])
    return e


# ------------------------------------------------------------------------------
# 한 주가 다 모이면 휴대폰 알림
# ------------------------------------------------------------------------------

def finished_week(day: date) -> date:
    """자동 검색이 day 출발까지 봤을 때, 일요일까지 다 지나온 마지막 주의 월요일."""
    return week_of(day - timedelta(days=6))[0]


def reminder(search, monday: date, directions, today: date):
    """알림의 (제목, 본문). 영상을 만들 수 있는 방향이 없거나 이미 다 올렸으면 None."""
    theme = theme_of(monday)
    md = lambda d: f"{d.month}/{d.day}"
    lines, short = [], False
    for direction in directions:
        v = view(search, direction, theme["from"], today=today)
        week = next((w for w in v["weeks"] if w["from"] == theme["from"]), None)
        if not week or not v["row"] or week["uploaded"]:
            continue
        missing = [d for d in (monday + timedelta(days=i) for i in range(7)) if d.isoformat() not in v["row"]["top_days"]]
        short = short or bool(missing)
        got = f"7일 중 {7 - len(missing)}일 (빠진 날 {', '.join(map(md, missing))})" if missing else "7일치 다 모임"
        r = v["items"][0]
        lines.append(f"{auto_shorts.DIR_NAMES[direction]}: {got}, 1위 {r['dn']}→{r['an']} {r['price']:,}원")
    if not lines:
        return None
    if short:
        lines.append("빠진 날은 검색 화면에서 그 날짜만 검색하면 채워져요.")
    lines.append("PC의 [TOP 5 영상] 탭에서 이 주를 고르고, [지금 가격으로 다시 확인]을 먼저 누른 뒤 영상을 만들어 올려 주세요.")
    return (f"TOP 5 영상 올릴 차례 · {theme['month']}월 {WEEK_NAMES[theme['n'] - 1]}째 주 ({md(monday)}~{md(monday + timedelta(days=6))})",
            "\n".join(lines))


def remind(search, day: date, directions, today: date = None, send=None) -> bool:
    """주마다 한 번 알림. 일요일 몫을 검색하는 날 PC가 꺼져 있었으면 다음 검색 때 알려요. 보냈으면 True."""
    monday = finished_week(day)
    if auto_shorts.load_json(REMINDER_FILE, {}).get("week") == monday.isoformat():
        return False
    msg = reminder(search, monday, directions, today or date.today())
    if not msg:
        return False
    if send is None:
        from ntfy_notify import send
    if not send(*msg, tags=["trophy"], priority=4):
        print("ntfy 설정이 없어서 TOP 5 알림을 보내지 않았어요.")
        return False
    auto_shorts.save_json(REMINDER_FILE, {"week": monday.isoformat()})  # 전송에 실패하면(예외) 적지 않고 다음 검색 때 다시
    print("휴대폰으로 알렸어요:", msg[0])
    return True


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="한 주의 출발일이 다 모였으면 TOP 5 영상을 올리라고 휴대폰으로 알림")
    p.add_argument("--remind", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD", help="자동 검색이 방금 본 출발일")
    args = p.parse_args(argv)
    import flight_ui
    directions = auto_shorts.flight_settings.load_settings()["daily_search"].get("directions") or ["kr"]
    remind(flight_ui.search, args.remind, directions)
    return 0


if __name__ == "__main__":
    sys.exit(main())
