#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
인천(ICN) -> 라오스 직항 왕복 항공권을 네이버 항공권에서 찾아 JSON 파일 하나에 모읍니다.
라오스 직항 페이지(laos/index.html)가 이 파일을 읽어서 보여 줍니다.

- 도착: 비엔티안(VTE)만 (12/31 사용자 요청으로 루앙프라방·팍세는 뺐어요). 직항이 없는 날은 네이버가 가격을 안 줘서 "직항 없음"으로 남습니다.
- 직항만: 일본 검색과 같은 네이버 요청(isNonstop=true)을 그대로 씁니다 (naver_flights_japan.py).
- 숙박: 4·5·6·7박 (12/31 사용자 요청, 예전 3·4·5박). 라오스 직항은 저녁에 떠나 밤늦게(자정 넘어) 돌아오는 편이 많아서,
  "3박5일" 상품이면 가는 날과 오는 편 출발일 차이가 4일입니다. 여기서 N박은 그 날짜 차이입니다.
- 기간: 오늘+90일 ~ 오늘+149일 출발(기본, 12/31 사용자 요청: 90일 뒤부터, 날마다 하루씩 뒤로. 예전 3~62일 뒤). 한 번에 다 보지 않고, 아직 안 본 날짜 -> 오래된 결과 순으로
  --max-calls(기본 200) 건만 봅니다. 매일 돌면 며칠 안에 기간 전체가 채워지고 계속 새로 고쳐집니다.
- 가격이 있는 건은 2일, 직항이 없던 건은 7일 지나면 다시 봅니다.
- 40건마다 5분 쉽니다 (네이버가 쉬지 않고 50건쯤 보내면 오류를 냄).

GitHub 서버에서 매일 도는 것은 .github/workflows/laos-search.yml 이고, 결과는 laos-data 브랜치에 올라갑니다.

사용:
    python laos_flights.py                         # data/laos_prices.json 을 이어서 채움 (PC에서 확인용)
    python laos_flights.py --dry-run               # 이번에 볼 건수만 보여 주고 끝
    python laos_flights.py --out data/laos.json --max-calls 30
"""

import argparse
import json
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

log = logging.getLogger("laos_flights")

ORIGIN = "ICN"
LAOS_AIRPORTS = {"VTE": "비엔티안"}
NIGHTS_DEFAULT = [4, 5, 6, 7]  # PC·폰 화면의 숙박 칩과 새벽 자동 업로드도 이 범위만 봐요
FROM_DAY_DEFAULT = 90      # 오늘+90일 출발부터 (예전 3)
DAYS_DEFAULT = 60          # 그로부터 60일간
MAX_CALLS_DEFAULT = 200
PRICED_STALE_DAYS = 2      # 가격이 있는 건은 2일 지나면 다시
EMPTY_STALE_DAYS = 7       # 직항이 없던 건은 7일 지나면 다시
QUICK_SECONDS_DEFAULT = 15
REST_EVERY, REST_MINUTES = 40, 5
OUT_DEFAULT = HERE / "data" / "laos_prices.json"  # PC에서 돌릴 때. GitHub 은 --out laos/prices.json


def key_of(arr: str, nights: int, d: date) -> str:
    return f"{ORIGIN}|{arr}|{nights}|{d.isoformat()}"


def load(path: Path) -> dict:
    """저장된 결과 {key: entry}. 파일이 없거나 깨졌으면 빈 dict."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    out = {}
    for r in data.get("rows", []):
        try:
            d = date.fromisoformat(r["dep_date"])
            out[key_of(r["arr"], int(r["nights"]), d)] = {
                k: r[k] for k in ("price", "out_flight", "in_flight", "scanned_at", "partial") if k in r
            }
        except (KeyError, ValueError, TypeError):
            continue
    return out


def is_due(entry, now: datetime) -> bool:
    """다시 볼 차례인지. 없거나, 가격이 있으면 2일, 직항이 없었으면 7일 지난 것."""
    if not entry or not entry.get("scanned_at"):
        return True
    try:
        age = now - datetime.fromisoformat(entry["scanned_at"])
    except ValueError:
        return True
    limit = PRICED_STALE_DAYS if entry.get("price") else EMPTY_STALE_DAYS
    return age >= timedelta(days=limit)


def plan(progress: dict, today: date, now: datetime, airports, nights, from_day: int, days: int, max_calls: int) -> list:
    """이번에 볼 (도착, 숙박, 출발일) 목록. 아직 안 본 것(가까운 날짜 먼저) -> 오래된 것 순으로 max_calls 건."""
    todo = []
    for i in range(days):
        d = today + timedelta(days=from_day + i)
        for arr in airports:
            for n in nights:
                e = progress.get(key_of(arr, n, d))
                if is_due(e, now):
                    seen = e.get("scanned_at", "") if e else ""
                    todo.append((1 if seen else 0, seen, d, arr, n))
    todo.sort(key=lambda t: (t[0], t[1], t[2], t[3], t[4]))
    return [(arr, n, d) for _, _, d, arr, n in todo[:max_calls]]


def rows_for_page(progress: dict, today: date) -> list:
    """페이지에 줄 목록. 지난 출발일은 뺌. 직항이 없던 건도 '직항 없음' 표시용으로 남김(price=None)."""
    rows = []
    for k, e in progress.items():
        dep, arr, n, ds = k.split("|")
        d = date.fromisoformat(ds)
        if dep != ORIGIN or d < today or arr not in LAOS_AIRPORTS:  # 뺀 공항(루앙프라방·팍세)의 예전 결과도 빼요
            continue
        r = {"dep": dep, "arr": arr, "nights": int(n), "dep_date": ds,
             "ret_date": (d + timedelta(days=int(n))).isoformat(),
             "price": e.get("price"), "out_flight": e.get("out_flight", ""), "in_flight": e.get("in_flight", ""),
             "scanned_at": e.get("scanned_at", "")}
        if e.get("partial"):
            r["partial"] = True
        rows.append(r)
    rows.sort(key=lambda r: (r["dep_date"], r["arr"], r["nights"]))
    return rows


def save(path: Path, progress: dict, today: date, now: datetime):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "updated_at": now.isoformat(timespec="seconds"),
        "origin": ORIGIN,
        "airports": LAOS_AIRPORTS,
        "nonstop_only": True,
        "rows": rows_for_page(progress, today),
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="인천 -> 라오스 직항 왕복 최저가 모으기")
    p.add_argument("--out", default=str(OUT_DEFAULT), help="결과 JSON (기본 data/laos_prices.json)")
    p.add_argument("--airports", default=",".join(LAOS_AIRPORTS), help="도착 공항 (기본 VTE)")
    p.add_argument("--nights", default=",".join(map(str, NIGHTS_DEFAULT)), help="숙박일수 (기본 4,5,6,7)")
    p.add_argument("--from-day", type=int, default=FROM_DAY_DEFAULT, help="오늘부터 며칠 뒤 출발부터 (기본 90)")
    p.add_argument("--days", type=int, default=DAYS_DEFAULT, help="며칠치 출발일 (기본 60)")
    p.add_argument("--max-calls", type=int, default=MAX_CALLS_DEFAULT, help="이번 실행 최대 검색 수 (기본 200)")
    p.add_argument("--quick-seconds", type=float, default=QUICK_SECONDS_DEFAULT, help="건당 대기 초 (0이면 끝까지)")
    p.add_argument("--refresh", action="store_true", help="최근에 본 것도 다시 검색")
    p.add_argument("--dry-run", action="store_true", help="볼 건수만 보여 주고 끝")
    args = p.parse_args(argv)
    args.airports = [a.strip().upper() for a in args.airports.split(",") if a.strip()]
    args.nights = [int(x) for x in args.nights.split(",") if x.strip()]
    return args


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = parse_args(argv)
    out = Path(args.out)
    progress = load(out)
    now, today = datetime.now(), date.today()
    # --refresh: 저장된 결과가 아무리 새것이어도 다시 봐요 (plan 에 아주 나중 시각을 줌)
    when = now + timedelta(days=365) if args.refresh else now
    tasks = plan(progress, today, when, args.airports, args.nights, args.from_day, args.days, args.max_calls)
    log.info(f"인천 -> 라오스 직항: 저장된 {len(progress)}건, 이번에 {len(tasks)}건 검색")
    if args.dry_run:
        for arr, n, d in tasks[:20]:
            print(f"  {ORIGIN}->{arr} {n}박 {d}")
        return 0
    if not tasks:
        save(out, progress, today, now)
        return 0

    import naver_flights_japan as nf  # requests 가 필요해서 여기서 불러옴

    guard = nf.ServerErrorGuard(rest_every=REST_EVERY, rest_min=REST_MINUTES)
    session = nf.create_session()
    done = 0
    for arr, n, d in tasks:
        if not guard.wait_turn():
            break
        nf.search_one_date(session, ORIGIN, arr, n, d, progress, quick_seconds=args.quick_seconds, report=guard.report)
        done += 1
        print(f"[PROGRESS] {done}/{len(tasks)}", flush=True)  # PC 화면 진행 막대
        if done % 10 == 0:
            save(out, progress, today, datetime.now())  # 중간에 끊겨도 남게
    save(out, progress, today, datetime.now())

    priced = [r for r in rows_for_page(progress, today) if r["price"]]
    log.info(f"검색 {done}건 끝. 직항 가격 있는 표 {len(priced)}건")
    for r in sorted(priced, key=lambda r: r["price"])[:5]:
        log.info(f"  {r['dep_date']} {ORIGIN}->{r['arr']} {r['nights']}박 {r['price']:,}원 ({r['out_flight']} / {r['in_flight']})")
    if guard.gave_up:
        log.error("네이버 서버 오류가 이어져서 중간에 멈췄어요. 다음 실행에서 이어서 봅니다.")
        return nf.EXIT_SERVER_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main())
