# flighttiket: 일본 항공권 최저가 찾기

국내 공항에서 일본 주요 도시로 가는 **직항 2박3일·3박4일 왕복** 항공권을 네이버 항공권에서 찾아,
주말·평일 기준 금액보다 싼 조합을 모아 주는 도구입니다.

- **출발:** 인천(ICN), 김포(GMP), 부산 김해(PUS), 대구(TAE), 청주(CJJ)
- **도착:** 후쿠오카(FUK), 오사카 간사이(KIX), 도쿄 나리타(NRT), 삿포로(CTS), 오키나와(OKA), 나고야(NGO), 오이타(OIT), 구마모토(KMJ)
- **기본 기준:** 주말(금·토·일) 20만 원 이하, 평일 15만 원 이하 (성인 1명, 이코노미, 총액)

> ⚠️ 네이버 항공권 API와 Edge 음성(edge-tts)은 공식 공개 API가 아닙니다.
> 웹페이지가 내부적으로 쓰는 주소를 그대로 쓰기 때문에 예고 없이 바뀌거나 막힐 수 있고,
> 너무 자주 부르면 IP가 차단될 수 있습니다. 갑자기 결과가 0건이 되거나 음성이 안 나오면
> 먼저 이 부분이 바뀌었는지 의심해 보세요.

## 파일 구성

| 파일 | 하는 일 |
| --- | --- |
| `naver_flights_japan.py` | 네이버 항공권을 검색해 `data/progress.json`에 쌓고, `data/naver_flights_japan_results.csv`를 다시 만듭니다. |
| `flight_ui.py` | 내 PC에서만 열리는 검색 화면(http://localhost:8765)의 서버. 검색 실행, 결과·가격 이력 전달, 나레이션 음성을 맡고, 화면은 `ui/` 폴더의 파일을 보여 줍니다. |
| `ui/index.html`, `ui/style.css`, `ui/app.js` | 위 검색 화면의 모양(HTML), 디자인(CSS), 동작(JS). 결과 표, 쇼츠 영상과 나레이션, 유튜브 업로드가 여기 있습니다. 고친 뒤 브라우저에서 새로고침만 하면 바로 반영됩니다. |
| `start_flight_ui.bat` | 윈도우용 실행 파일. 예전 화면을 끄고, GitHub에서 최신 코드를 받고, edge-tts를 설치·업데이트한 뒤 화면을 엽니다. |
| `update_from_github.py` | 위 bat 파일이 부르는 업데이트 도우미. `git pull`을 앞으로 감기(fast-forward)로만 합니다. |
| `db_sync.py` | `data/progress.json`의 결과를 Supabase `price_history` 테이블에 올립니다. 검색이 끝나면 자동으로 불리고, 직접 실행해 다시 올릴 수도 있습니다. |
| `ntfy_notify.py`, `ntfy_setup.bat` | 검색이 끝나면 휴대폰으로 요약 알림(ntfy)을 보냅니다. 처음 한 번 `ntfy_setup.bat`으로 토픽을 만들고 폰 앱에서 구독하세요. |
| `index.html` | Supabase에 로그인해서 최신 가격과 이력을 보는 대시보드(폰에서도 사용). 위 `ui/index.html`(PC 검색 화면)과는 다른 파일입니다. |
| `supabase/functions/tts` | 폰 대시보드용 나레이션 음성을 만드는 Supabase Edge Function. |
| `.github/workflows/deploy-tts.yml` | `supabase/functions/` 가 바뀌어 main에 올라가면 위 함수를 자동 배포합니다. |

## 준비물

- **Python 3.9 이상** (윈도우에서 설치할 때 "Add python.exe to PATH"를 켜 주세요. bat 파일은 `python`, 없으면 `py`를 씁니다.)
- **Git for Windows** (https://git-scm.com/download/win): 자동 업데이트에 필요합니다. 없어도 실행은 되지만 업데이트 없이 지금 코드로 돕니다.
- **인터넷 연결**

## 처음 한 번 설치하기

명령 프롬프트에서:

```bat
git clone https://github.com/Ansooho/flighttiket.git
cd flighttiket
python -m pip install -r requirements.txt
```

- 예전에 다른 폴더(다운로드 폴더 등)에서 쓰던 `supabase_config.json` 과 `data` 폴더가 있으면 새 `flighttiket` 폴더로 옮기세요. 그동안 모은 검색 결과가 `data`에 들어 있습니다.
- `data` 폴더는 없으면 처음 검색할 때 저절로 만들어집니다.
- `supabase_config.json`, `data/`, `backup/` 은 `.gitignore`에 들어 있어서 GitHub에 올라가지 않고, 업데이트로 덮어써지지도 않습니다.

### supabase_config.json (Supabase를 쓸 때만)

`db_sync.py` 업로드와 검색 화면의 가격 이력 보기에 씁니다. 폴더 맨 위에 아래처럼 만드세요.

```json
{
  "url": "https://<프로젝트-ID>.supabase.co",
  "service_key": "sb_secret_..."
}
```

- `service_key` 에는 **secret 키**(`sb_secret_`로 시작) 또는 예전 방식 **service_role 키**를 넣습니다. publishable 키나 anon 키를 넣으면 `db_sync.py`가 알려 주고 멈춥니다.
- 이 키는 데이터베이스를 마음대로 바꿀 수 있는 비밀 키입니다. 이 파일을 GitHub, 메신저, 웹 어디에도 올리지 마세요.

## 실행하기

### 검색 화면 (보통은 이것만 쓰면 됩니다)

`start_flight_ui.bat` 을 더블클릭하세요. 순서대로 이렇게 합니다.

1. 8765 포트에 떠 있는 예전 화면과 검색을 끕니다.
2. `update_from_github.py`로 GitHub의 최신 코드를 받습니다. 이 PC에서 직접 고친 파일이 있거나, 인터넷이 안 되거나, git clone으로 받은 폴더가 아니면 업데이트를 건너뛰고 지금 코드로 실행합니다.
3. edge-tts를 설치하거나 최신으로 올립니다.
4. `flight_ui.py`를 실행하고 브라우저에서 http://localhost:8765 를 엽니다.

화면은 내 컴퓨터(127.0.0.1)에서만 열립니다. 포트를 바꾸려면 환경 변수 `FLIGHT_UI_PORT`를 쓰세요.
(유튜브 업로드용 구글 로그인은 `localhost` 주소에서만 됩니다.)

### 명령줄로 검색만 하기

```bat
:: 기본: 오늘부터 30일 뒤 하루치, 모든 공항, 2박·3박
python naver_flights_japan.py

:: 인천·김포에서 후쿠오카·오사카만, 2박, 60일 뒤부터 7일치
python naver_flights_japan.py --airports ICN,GMP --destinations FUK,KIX --nights 2 --days-ahead 60 --days 7

:: 금액 기준 바꾸기, 이번 실행 호출 수 제한
python naver_flights_japan.py --weekend-max 250000 --weekday-max 180000 --max-calls 100
```

자주 쓰는 옵션 (전체 목록은 `python naver_flights_japan.py --help`):

| 옵션 | 기본값 | 설명 |
| --- | --- | --- |
| `--days-ahead` | 30 | 오늘부터 며칠 뒤를 검색 시작일로 할지 |
| `--days` | 1 | 시작일부터 며칠치를 검색할지 |
| `--airports` / `--destinations` | 전체 | 쉼표로 구분한 출발·도착 공항 코드 |
| `--nights` | 2,3 | 숙박일수 |
| `--weekend-max` / `--weekday-max` | 200000 / 150000 | 주말·평일 최대 금액(원) |
| `--max-calls` | 200 | 이번 실행에서 최대 API 호출 수. 남은 건 다음 실행에서 이어서 합니다 |
| `--workers` | 3 | 동시에 보낼 검색 수. 연결이 자주 끊기면 줄이세요 |
| `--refresh-days` | 3 | 이보다 오래된 결과는 다시 검색 |
| `--full-scan` | 꺼짐 | 모든 날짜를 촘촘히 검색 (`--smart-top`으로 호출 수 절약) |
| `--retry-passes` | 1 | 실패한 건을 마지막에 다시 시도하는 횟수 |
| `--insecure-ssl` | 꺼짐 | 회사망·백신이 SSL을 가로채 `CERTIFICATE_VERIFY_FAILED`가 날 때만 사용 |

이미 검색한 조합은 `data/progress.json`에 저장돼 있어서, 같은 명령을 다시 실행하면 이어서 진행합니다.

### Supabase에 결과 올리기 (자동)

`supabase_config.json`이 있으면 검색(명령줄이든 검색 화면이든)이 끝날 때 새 결과를 Supabase에 자동으로 올립니다.
끄려면 `--no-db-sync`를 붙이세요. 업로드가 실패해도 결과는 `data/progress.json`에 남아 있어서 다음 검색 때 함께 올라가고,
손으로 다시 올리려면 아래처럼 실행합니다.

```bat
python db_sync.py
```

`data/sync_state.json`에 마지막으로 올린 시각을 기억해서 그 뒤 결과만 올리므로 여러 번 실행해도 안전합니다.

### 검색이 끝나면 휴대폰 알림 받기 (ntfy)

검색이 끝날 때마다 폰으로 `기준 이하 N건, 최저가 OO원`과 최저가 항공편을 알려 줍니다. 알림을 누르면 그 항공편의 네이버 항공권 페이지가 열립니다.
가격은 이번 검색에서 고른 공항·숙박·날짜 범위만 셉니다.

1. `ntfy_setup.bat`을 더블클릭하면 남이 추측하기 어려운 토픽 이름을 만들어 `ntfy_config.json`에 저장하고 화면에 보여 줍니다.
2. 폰에 ntfy 앱을 설치하고(Play 스토어/App Store에서 `ntfy`), `+` → 그 토픽 이름 입력 → Subscribe.
3. 창에서 Enter를 누르면 시험 알림이 옵니다.

토픽 이름을 아는 사람은 누구나 알림을 보고 보낼 수 있으니 `ntfy_config.json`은 GitHub에 올리지 마세요(`.gitignore`에 들어 있습니다).
알림을 끄려면 `--no-notify`를 붙이거나 `ntfy_config.json`을 지우세요. 설정이 없거나 전송이 실패해도 검색에는 영향이 없습니다.

## Supabase 설정

아래 내용은 코드가 읽고 쓰는 방식에서 거꾸로 짐작한 것입니다. 실제 프로젝트 설정과 다르면 실제 설정이 맞습니다.

### 테이블 `price_history`

`db_sync.py`가 행을 넣고, `flight_ui.py`(secret 키)와 `index.html`(로그인한 사용자)이 읽습니다.

| 열 | 들어가는 값 | 짐작한 타입 |
| --- | --- | --- |
| `dep` | 출발 공항 코드 (예: ICN) | text |
| `arr` | 도착 공항 코드 (예: FUK) | text |
| `nights` | 숙박일수 | integer |
| `dep_date` | 출발일 (YYYY-MM-DD) | date |
| `price` | 왕복 총액(원). 없으면 null | integer |
| `out_flight` / `in_flight` | 가는 편 / 오는 편 정보 | text |
| `scanned_at` | 검색한 시각 | timestamptz 또는 text |

`db_sync.py`가 `on_conflict=dep,arr,nights,dep_date,scanned_at` 로 중복을 무시하므로,
이 다섯 열에 **unique 제약**이 있어야 합니다.

### 뷰 `latest_prices`

`index.html`이 `select("*")`로 읽고 `price`가 null이 아닌 것, 출발일이 오늘 이후인 것을 가격순으로 보여 줍니다.
화면이 쓰는 열은 `dep, arr, nights, dep_date, price, out_flight, in_flight, scanned_at`입니다.
이름으로 보아 `price_history`에서 (dep, arr, nights, dep_date)마다 가장 최근 `scanned_at` 행만 고른 뷰로 짐작됩니다.

### 보안(RLS)

`index.html`에는 publishable 키가 들어 있어 누구나 볼 수 있습니다. 그래서 데이터는 RLS로 지켜야 합니다.

- `price_history`에 RLS를 켜고, **로그인한 사용자(authenticated)에게 읽기(select)만** 허용하세요. anon에게는 아무 권한도 주지 마세요.
- 쓰기는 secret 키를 쓰는 `db_sync.py`만 합니다. secret 키는 RLS를 건너뛰므로 insert 정책은 필요 없습니다.
- `latest_prices` 뷰가 RLS를 따르게 하려면 `security_invoker`로 만들어야 합니다. 그렇지 않으면 뷰 소유자 권한으로 읽혀서 RLS가 무시됩니다.
- 대시보드 로그인은 이메일·비밀번호 방식(`signInWithPassword`)입니다. 아무나 가입하지 못하게 Authentication 설정에서 새 가입을 꺼 두고, 쓸 계정만 직접 만들어 두는 것을 권합니다.

예시 SQL (그대로 실행하기 전에 지금 설정과 비교해 보세요):

```sql
alter table public.price_history enable row level security;

create policy "logged-in users can read"
  on public.price_history for select
  to authenticated
  using (true);

alter view public.latest_prices set (security_invoker = true);
```

### 나레이션 Edge Function (`tts`)

- 폰 대시보드에서 쇼츠 나레이션을 만들 때 부릅니다. Supabase 기본 JWT 검증을 쓰므로 로그인한 사용자만 부를 수 있습니다. 함수에는 비밀 키가 필요 없습니다.
- `supabase/functions/` 아래가 바뀌어 main에 푸시되면 GitHub Actions가 자동으로 배포합니다. 저장소 **Settings > Secrets and variables > Actions**에 `SUPABASE_ACCESS_TOKEN`(Supabase 계정의 개인 액세스 토큰)을 넣어 두어야 합니다. Actions 탭에서 손으로 다시 실행할 수도 있습니다.
- 배포 대상 프로젝트 ID는 `.github/workflows/deploy-tts.yml`에 적혀 있습니다. 다른 Supabase 프로젝트를 쓰면 그 값과 `index.html`의 `SUPABASE_URL`, `SUPABASE_ANON_KEY`(publishable 키)를 함께 바꾸세요.

## 문제가 생기면

- **`CERTIFICATE_VERIFY_FAILED`:** 회사망이나 백신이 HTTPS를 가로채는 경우입니다. 명령줄에서는 `--insecure-ssl`을 붙여 실행하세요.
- **429/503이 자주 나거나 연결이 끊김:** `--workers`를 줄이고 `--max-calls`를 낮춰 나눠서 실행하세요.
- **업데이트가 안 됨:** bat 창의 `[업데이트]` 줄을 보세요. 직접 고친 파일이 있으면 `git checkout -- .` 로 되돌린 뒤 다시 실행하면 최신으로 받습니다(고친 내용은 사라집니다).
- **나레이션이 안 나옴:** edge-tts가 막혔을 수 있습니다. PC에서는 윈도우 내장 한국어 음성으로 자동 대체되며, 설정 > 시간 및 언어 > 음성에서 한국어 음성을 설치해 두면 됩니다.
