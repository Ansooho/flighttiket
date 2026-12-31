# flighttiket: 일본 항공권 최저가 찾기

국내 공항에서 일본 주요 도시로 가는 **직항 2박3일·3박4일 왕복** 항공권을 네이버 항공권에서 찾아,
주말·평일 기준 금액보다 싼 조합을 모아 주는 도구입니다.
반대 방향, 곧 **일본 공항에서 출발해 한국으로 오는 왕복**도 같은 방식으로 찾습니다(아래 "한국 / 일본 두 방향").

- **출발:** 인천(ICN), 김포(GMP), 부산 김해(PUS), 대구(TAE), 청주(CJJ)
- **도착:** 후쿠오카(FUK), 오사카 간사이(KIX), 도쿄 나리타(NRT), 삿포로(CTS), 오키나와(OKA), 나고야(NGO), 오이타(OIT), 구마모토(KMJ),
  도쿄 하네다(HND), 고베(UKB), 히로시마(HIJ), 시즈오카(FSZ), 마쓰야마(MYJ), 다카마쓰(TAK), 가고시마(KOJ), 기타큐슈(KKJ), 센다이(SDJ), 사가(HSG), 요나고(YGJ)
- **기본 기준:** 주말(금·토·일) 20만 원 이하, 평일 15만 원 이하 (성인 1명, 이코노미, 총액)

### 한국 / 일본 두 방향

PC 검색 화면과 폰 대시보드는 맨 위에서 **한국**과 **일본** 탭으로 나뉩니다.

- **한국 탭:** 지금까지와 똑같습니다. 한국 공항 출발 → 일본 도착 왕복.
- **일본 탭:** 출발과 도착만 바꾼 것입니다. 일본 공항 출발 → 한국 도착 왕복(예: 후쿠오카 → 인천 → 후쿠오카).
  공항 고르기, 숙박일수, 금액 기준, 조회 조건, 쇼츠 만들기는 한국 탭과 같고, 탭마다 고른 조건이 따로 저장됩니다.

방향은 따로 적어 두지 않고 **출발 공항으로 구분**합니다. 출발 공항이 일본 공항 목록(`japan_airports`)에 있으면 일본 출발입니다.
그래서 `data/progress.json`, 결과 CSV, Supabase `price_history`에 이미 쌓인 결과는 모두 그대로 한국 탭에 보이고,
Supabase 테이블이나 뷰는 바꿀 필요가 없습니다. 결과 CSV에는 맨 앞에 `방향` 열이 생겼습니다.

가격은 두 방향 모두 네이버 항공권에서 찾지만, **일본 출발 결과의 링크는 스카이스캐너 일본판**(skyscanner.jp)으로 엽니다.
일본 탭 결과 줄의 "스카이스캐너에서 보기", 일본 출발 쇼츠의 설명란, 결과 CSV의 `스카이스캐너 링크` 열이 이 주소입니다.
주소 모양은 `https://www.skyscanner.jp/transport/flights/fuk/icn/270117/270119/?adultsv2=1&cabinclass=economy&rtn=1&preferdirects=true`
(출발·도착 공항 코드 소문자, 가는 날·오는 날 YYMMDD)입니다. 스카이스캐너가 공식으로 밝힌 형식은 아니라서, 열리지 않으면 이 모양이 바뀌었는지 먼저 보세요.
한국 탭은 예전처럼 네이버 항공권 링크입니다.

> ⚠️ 네이버 항공권 API와 Edge 음성(edge-tts)은 공식 공개 API가 아닙니다.
> 웹페이지가 내부적으로 쓰는 주소를 그대로 쓰기 때문에 예고 없이 바뀌거나 막힐 수 있고,
> 너무 자주 부르면 IP가 차단될 수 있습니다. 갑자기 결과가 0건이 되거나 음성이 안 나오면
> 먼저 이 부분이 바뀌었는지 의심해 보세요.

## 파일 구성

| 파일 | 하는 일 |
| --- | --- |
| `naver_flights_japan.py` | 네이버 항공권을 검색해 `data/progress.json`에 쌓고, `data/naver_flights_japan_results.csv`를 다시 만듭니다. `--direction jp`로 일본 출발 → 한국 도착을 검색합니다. |
| `flight_settings.py` | 공항 목록, 금액 기준, 호출 간격 같은 설정의 기본값과, `settings.json`을 읽는 코드. |
| `settings.example.json` | 설정 예시. `settings.json`으로 복사해서 바꾸고 싶은 값만 고칩니다(아래 "설정 바꾸기"). |
| `tests/` | 네트워크 없이 도는 테스트. 가격 추출과 부분 결과 표시가 제대로 되는지 확인합니다. |
| `flight_ui.py` | 내 PC에서만 열리는 검색 화면(http://localhost:8765)의 서버. 검색 실행, 결과·가격 이력 전달, 나레이션 음성을 맡고, 화면은 `ui/` 폴더의 파일을 보여 줍니다. |
| `ui/index.html`, `ui/style.css`, `ui/app.js` | 위 검색 화면의 모양(HTML), 디자인(CSS), 동작(JS). 결과 표가 여기 있습니다. 고친 뒤 브라우저에서 새로고침만 하면 바로 반영됩니다. |
| `top_shorts.py`, `ui/top.js` | **TOP 5 영상** 탭. 출발 주별 최저가 순위를 뽑고, 가격을 다시 확인하고, 영상을 만들어 직접 올립니다(아래 "주간 TOP 5 영상"). |
| `ui/board.js` | 결과 표를 거르는 조건(공항, 숙박일수, 최대 금액, 검색 기간, 날짜별 최저가, 오늘 검색한 것만, 기준 이하만, 정렬). PC 검색 화면과 폰 대시보드가 이 파일 하나를 같이 써서 같은 조건에 같은 결과가 나옵니다. |
| `ui/shorts.js` | 쇼츠 영상(장면, 자막, 사진 배경, 나레이션)을 만들고 유튜브에 올리는 코드. PC 검색 화면과 폰 대시보드가 이 파일 하나를 같이 씁니다. |
| `shorts_config.example.json` | 쇼츠용 ElevenLabs·Pexels·OpenAI 키 설정 예시. `shorts_config.json`으로 복사해서 씁니다. |
| `start_flight_ui.vbs` | 검은 cmd 창 없이 화면을 켜는 실행 파일 (평소엔 이것). 하는 일은 bat 과 같고, 실제 작업은 `launch_flight_ui.pyw` 가 합니다. |
| `stop_flight_ui.vbs` | 창 없이 켠 화면을 끕니다. 화면의 [프로그램 끄기] 버튼과 같습니다. |
| `start_flight_ui.bat` | 윈도우용 실행 파일 (cmd 창에 진행 기록이 보여서 문제 생겼을 때 확인용). 예전 화면을 끄고, GitHub에서 최신 코드를 받고, edge-tts를 설치·업데이트한 뒤 화면을 엽니다. |
| `update_from_github.py` | 위 bat 파일이 부르는 업데이트 도우미. `git pull`을 앞으로 감기(fast-forward)로만 합니다. |
| `daily_search.py` | 하루 한 번 자동 검색. 두 방향의 모든 노선을 오늘부터 30일 뒤 날짜로 검색합니다(아래 "하루 한 번 자동 검색"). |
| `daily_search_setup.bat`, `daily_search_off.bat` | 위 자동 검색을 윈도우 작업 스케줄러에 등록하거나 지웁니다. |
| `auto_shorts.py`, `ui/auto.html`, `ui/auto.js` | 자동 검색이 끝나면 일본행·한국행 최저가 한 장씩 쇼츠를 만들어 유튜브에 올리고 휴대폰으로 알립니다(아래 "쇼츠 자동 업로드"). |
| `youtube_setup.bat`, `youtube_setup_jp.bat`, `auto_shorts_now.bat` | 위 자동 업로드용 구글 로그인을 처음 한 번 하거나(한국어 채널, 일본어 채널), 오늘 몫 쇼츠를 지금 바로 만듭니다. |
| `ai_photos.py`, `openai_setup.bat` | 쇼츠 배경을 OpenAI 이미지 모델(GPT Image)로 만들어 도시별로 모아 두고 다시 씁니다. 처음 한 번 키를 넣습니다(아래 "쇼츠 배경 AI 그림"). |
| `cloud_secrets.py`, `cloud_setup.bat` | PC의 로그인 정보를 GitHub 비밀값 하나로 옮겨서 PC 없이도 쇼츠가 올라가게 합니다(아래 "PC 없이 쇼츠 올리기"). |
| `instagram_upload.py`, `instagram_setup.bat` | 한국어 쇼츠를 인스타그램 릴스로도 올립니다. 처음 한 번 토큰을 넣습니다(아래 "인스타그램 릴스"). |
| `supabase/functions/instagram` | 폰 대시보드에서 만든 영상을 인스타그램 릴스로 올리는 Supabase Edge Function. |
| `shorts_log.py` | 유튜브에 올린 쇼츠 기록(자동·PC·폰)을 `data/shorts_uploads.json`과 Supabase `shorts_uploads` 표에, 인스타그램 릴스 기록을 `data/reels_uploads.json`과 `reels_uploads` 표에 남기고 합쳐 봅니다(아래 "쇼츠 업로드 기록"). |
| `db_sync.py` | `data/progress.json`의 결과를 Supabase `price_history` 테이블에 올립니다. 검색이 끝나면 자동으로 불리고, 직접 실행해 다시 올릴 수도 있습니다. |
| `ntfy_notify.py`, `ntfy_setup.bat` | 검색이 끝나면 휴대폰으로 조회 완료 알림(ntfy)을 최저가 3건과 함께 보냅니다. 처음 한 번 `ntfy_setup.bat`으로 토픽을 만들고 폰 앱에서 구독하세요. |
| `index.html` | Supabase에 로그인해서 최신 가격과 이력을 보는 대시보드(폰에서도 사용). 위 `ui/index.html`(PC 검색 화면)과는 다른 파일입니다. |
| `supabase/functions/tts` | 폰 대시보드용 나레이션 음성을 만드는 Supabase Edge Function. |
| `supabase/functions/photos` | 폰 대시보드용 쇼츠 배경 사진(Pexels)을 찾는 Supabase Edge Function. |
| `supabase/functions/ai_photos` | 폰 대시보드용 쇼츠 배경 AI 그림(OpenAI)을 만들어 Storage에 모아 두는 Supabase Edge Function. |
| `.github/workflows/daily-search.yml` | 매일 새벽 GitHub 서버에서 모든 노선을 검색해 Supabase에 올립니다(아래 "PC 없이 매일 검색"). |
| `.github/workflows/deploy-tts.yml` | `supabase/functions/` 가 바뀌어 main에 올라가면 위 함수들(tts, photos, instagram)을 자동 배포합니다. |

## 준비물

- **Python 3.9 이상** (윈도우에서 설치할 때 "Add python.exe to PATH"를 켜 주세요. 실행기와 bat 파일은 검색 모듈과 edge-tts가 실제로 불러와지는 파이썬(예: 3.11)을 골라 씁니다. 3.9.0은 edge-tts가 깨지므로 3.10 이상을 권장합니다.)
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
- `supabase_config.json`, `settings.json`, `data/`, `backup/` 은 `.gitignore`에 들어 있어서 GitHub에 올라가지 않고, 업데이트로 덮어써지지도 않습니다.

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

`start_flight_ui.vbs` 를 더블클릭하세요 (바탕화면 바로 가기를 만들어 두면 편합니다). 검은 cmd 창 없이 바로 브라우저가 열립니다.
끌 때는 화면 왼쪽 아래 **프로그램 끄기**를 누르거나 `stop_flight_ui.vbs` 를 더블클릭하세요.
창 없이 켠 화면의 출력은 `data/flight_ui.log` 에 남고, 켜지다 오류가 나면 알림 창으로 알려 줍니다.
이미 켜진 화면에서 검색이 진행 중이면, 다시 켜기 전에 먼저 물어봅니다.

`start_flight_ui.bat` 도 똑같이 동작하고, 진행 기록을 cmd 창에서 바로 볼 수 있습니다. 순서대로 이렇게 합니다.

1. 8765 포트에 떠 있는 예전 화면과 검색을 끕니다.
2. `update_from_github.py`로 GitHub의 최신 코드를 받습니다. 이 PC에서 직접 고친 파일이 있거나, 인터넷이 안 되거나, git clone으로 받은 폴더가 아니면 업데이트를 건너뛰고 지금 코드로 실행합니다.
3. edge-tts를 설치하거나 최신으로 올립니다.
4. `flight_ui.py`를 실행하고 브라우저에서 http://localhost:8765 를 엽니다.

화면 맨 위의 **한국 / 일본** 탭으로 방향을 고릅니다. 일본 탭에서 [검색 시작]을 누르면 일본 공항 출발 → 한국 도착으로 검색하고,
결과 표도 일본 출발 결과만 보여 줍니다. **TOP 5 영상** 탭은 아래 "주간 TOP 5 영상"을 보세요.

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

:: 일본 출발 → 한국 도착 (출발·도착 공항 목록이 서로 바뀜)
python naver_flights_japan.py --direction jp
python naver_flights_japan.py --direction jp --airports FUK,KIX --destinations ICN,GMP --nights 2
```

자주 쓰는 옵션 (전체 목록은 `python naver_flights_japan.py --help`):

아래 기본값은 `settings.json`으로 바꿀 수 있고, 명령줄 옵션을 주면 그 값이 `settings.json`보다 우선합니다.

| 옵션 | 기본값 | 설명 |
| --- | --- | --- |
| `--days-ahead` | 30 | 오늘부터 며칠 뒤를 검색 시작일로 할지 |
| `--days` | 1 | 시작일부터 며칠치를 검색할지 |
| `--direction` | kr | `kr`이면 한국 출발 → 일본, `jp`면 일본 출발 → 한국. `--airports`/`--destinations`를 안 주면 그 방향의 공항 전체 |
| `--airports` / `--destinations` | 전체 | 쉼표로 구분한 출발·도착 공항 코드 |
| `--nights` | 2,3 | 숙박일수 |
| `--pairs` | 없음 | `ICN:FUK,GMP:KIX`처럼 출발:도착 짝만 검색 (주면 `--airports`/`--destinations` 대신 씀) |
| `--weekend-max` / `--weekday-max` | 200000 / 150000 | 주말·평일 최대 금액(원) |
| `--max-calls` | 200 | 이번 실행에서 최대 API 호출 수. 남은 건 다음 실행에서 이어서 합니다 |
| `--workers` | 3 | 동시에 보낼 검색 수. 연결이 자주 끊기면 줄이세요 |
| `--refresh-days` | 3 | 이보다 오래된 결과는 다시 검색 |
| `--full-scan` | 꺼짐 | 모든 날짜를 촘촘히 검색 (`--smart-top`으로 호출 수 절약) |
| `--retry-passes` | 1 | 실패한 건을 마지막에 다시 시도하는 횟수 |
| `--quick-seconds` | 15 | 1단계에서 건당 이 시간(초)만 받고 끊음. 0이면 예전처럼 매번 끝까지 기다림 |
| `--exact-margin` / `--exact-top` | 1.15 / 5 | 2단계에서 끝까지 다시 받을 건: 기준 금액 x 이 배수 이하 / 가장 싼 건 수 |
| `--insecure-ssl` | 꺼짐 | 회사망·백신이 SSL을 가로채 `CERTIFICATE_VERIFY_FAILED`가 날 때만 사용 |

이미 검색한 조합은 `data/progress.json`에 저장돼 있어서, 같은 명령을 다시 실행하면 이어서 진행합니다.

### 하루 한 번 자동 검색

**두 방향의 직항 노선**(한국 5곳, 일본 19곳 가운데 직항이 있는 48개, 한국 출발과 일본 출발을 합쳐 96개)을 매일 한 번 저절로 검색합니다.
직항이 없는 노선은 일주일에 한 번만 확인하고, 가격이 나오면 그 뒤로는 매일 봅니다(`daily_search.py`의 `DIRECT` 표). 날짜는 **오늘부터 30일 뒤인 하루**만 봅니다.
30일 안쪽은 이미 검색해 둔 것으로 보고 다시 보지 않으므로, 매일 돌면 검색한 날짜가 하루씩 이어집니다.

| 실행한 날 | 검색하는 출발일 | 노선 |
| --- | --- | --- |
| 12월 17일 | 1월 16일 | 직항 96개 + 확인할 차례인 노선 |
| 12월 18일 | 1월 17일 | 직항 96개 + 확인할 차례인 노선 |
| ... | | |

**켜기:** `daily_search_setup.bat` 을 더블클릭하고 몇 시에 돌릴지 적습니다(그냥 Enter 면 09:00).
윈도우 **작업 스케줄러**에 `flighttiket daily search` 라는 작업이 생기고, 매일 그 시각에 창 없이 돕니다.
관리자 권한은 필요 없습니다. 이미 등록해 뒀다면 다시 할 필요는 없습니다(작업은 같은 `daily_search.py`를 부르고, 새 코드는 GitHub에서 받습니다).

**끄기:** `daily_search_off.bat` 을 더블클릭합니다. 그동안 모은 결과는 그대로 남습니다.

- 노선마다 그 날짜의 2박·3박·4박을 봅니다. 직항이 없는 노선은 2박 표가 있을 때만 3박·4박도 봅니다. 방향 하나에 보통 155번, 두 방향이면 310번쯤 호출합니다.
  호출 한도는 방향 하나당 500회(두 방향이면 1000회)입니다.
  쉬지 않고 보내면 네이버가 50건쯤에서 오류를 내서, 40건마다 5분씩 쉽니다. 그래서 다 도는 데 1시간쯤 걸립니다.
  숙박일수(`nights`), 며칠 뒤를 볼지(`horizon_days`), 방향 하나당 호출 한도(`max_calls`), 검색할 방향(`directions`)은
  `settings.json`의 `daily_search`에서 바꿉니다. 일본 출발을 빼려면 `"directions": ["kr"]`을 넣으세요.
  (예전에 `settings.json`에 `"max_calls": 300`을 적어 두었다면 500으로 올리거나 그 줄을 지우세요.)
- 결과는 평소 검색과 똑같이 `data/progress.json`, 결과 CSV, Supabase(`supabase_config.json`이 있으면),
  휴대폰 알림(ntfy)으로 갑니다. 검색 전에 GitHub 최신 코드도 받습니다.
- PC가 켜져 있고 로그인돼 있어야 돕니다. 그 시각에 PC가 꺼져 있었으면 다음에 켜고 로그인했을 때 돕니다.
  하루 종일 PC를 켜지 않은 날은 그날 몫의 출발일(30일 뒤)을 검색하지 않고 넘어갑니다. 필요하면 검색 화면에서 그 날짜만 따로 검색하세요.
- 같은 날 두 번 불려도 한 번만 검색합니다. 검색이 오류로 끝난 날은 다시 불리면 다시 합니다(해 둔 건 캐시로 건너뜀).
- 검색 화면에서 검색이 돌고 있으면 끝날 때까지(최대 90분) 기다렸다가 시작하고, 자동 검색이 도는 동안에는
  검색 화면의 [검색 시작]이 "자동 검색이 돌고 있어요"라고 알려 줍니다(같은 결과 파일을 동시에 쓰지 않도록).
- 진행 기록은 `data/daily_search.log`, 마지막 실행은 `data/daily_search_state.json`에 남습니다.

명령줄에서도 쓸 수 있습니다.

```bat
:: 오늘 돌면 볼 날짜와 노선 수만 보기
python daily_search.py --dry-run
:: 지금 바로 오늘 몫 검색 (오늘 이미 돌았으면 --force)
python daily_search.py
:: 등록 상태와 마지막 실행 보기
python daily_search.py --status
:: 시각을 정해서 등록
python daily_search.py --install --time 07:30
```

#### PC 없이 매일 검색 (GitHub)

매일 한국 시간 **새벽 1시 17분**에 GitHub 서버가 위와 같은 검색(30일 뒤 하루, 두 방향, 2·3·4박)을 해서 Supabase에 올립니다.
PC가 꺼져 있어도 돌고, 폰 대시보드에서 바로 보입니다. GitHub 사정으로 몇십 분 늦게 시작하거나 드물게 건너뛸 수 있습니다.
PC 자동 검색은 이 검색이 끝난 뒤(새벽 4시 이후)로 등록해 두세요. 먼저 돌면 PC가 전부 직접 검색합니다.

- **처음 한 번:** 저장소 **Settings > Secrets and variables > Actions > New repository secret**에 이름 `SUPABASE_SERVICE_KEY`,
  값은 PC `supabase_config.json`의 `service_key`와 같은 값을 넣으세요. 없으면 검색하지 않고 실패로 표시합니다.
- **지금 한 번 돌리기:** Actions > "매일 항공권 검색" > Run workflow.
- **PC에서는:** 자동 검색(`daily_search.py`)을 시작할 때와 검색 화면·TOP 5 탭을 열거나 다시 볼 때(10분에 한 번까지) DB의 새 가격을 받아 `data/progress.json`에 합칩니다.
  그래서 쇼츠와 TOP 5도 GitHub이 찾은 가격을 씁니다. PC 자동 검색은 이미 받은 노선은 건너뛰고, 빠진 노선과 가장 싼 표만 네이버에서 다시 확인합니다.
- **쇼츠 만들기와 유튜브 업로드, 휴대폰 알림은 PC에서 합니다.** PC 자동 검색 등록은 끄지 말고 그대로 두세요.
- DB에서 받은 가격은 끝까지 받은 값인지 알 수 없어서 화면에 "빠른 확인 값"으로 표시합니다.
- PC의 `settings.json`은 GitHub 검색에 적용되지 않습니다. GitHub은 `flight_settings.py`의 기본값을 씁니다.
- 공개 저장소는 60일 동안 커밋이 없으면 GitHub이 예약 실행을 끕니다. Actions 화면에서 다시 켤 수 있습니다.

명령줄 검색에서도 `--pairs ICN:FUK,GMP:KIX` 처럼 출발:도착 짝만 골라 검색할 수 있습니다.

### 쇼츠 자동 업로드

하루 한 번 자동 검색이 끝나면 **오늘 검색한 날짜(30일 뒤)에서 가장 싼 표 두 장**으로 쇼츠를 만들어 유튜브에 **바로 공개**로 올립니다.

- **일본행 1개:** 한국 출발 → 일본 도착 중 최저가 (한국어 영상) → **한국어 쇼츠 채널**
- **한국행 1개:** 일본 출발 → 한국 도착 중 최저가 (일본어 영상) → **일본어 쇼츠 채널** (따로 만든 채널)

TOP 5 순위 영상은 자동으로 올리지 않습니다.
다른 날짜보다 싼 표의 영상은 유튜브 제목이 "평균보다 24% 저렴! 인천→오사카 ..."처럼 싼 이유부터 나옵니다(PC·폰에서 만든 영상도 같아요).

두 언어는 채널이 따로라서 로그인도 따로 합니다. 일본어 채널 로그인이 없거나, 일본어 로그인이 한국어와 같은 채널이면
일본어 영상은 올리지 않고 알림만 보냅니다(한국어 채널에 섞이지 않게).

영상은 검색 화면의 [동영상 만들기]와 같은 `ui/shorts.js`로 만듭니다. PC의 크롬(없으면 엣지)을 창 없이 띄워서 만들고, 올리는 건 파이썬이 유튜브 API로 합니다.
하나 올라갈 때마다 휴대폰(ntfy)으로 영상 링크가 담긴 알림이 오고, 실패해도 이유와 함께 알림이 옵니다.
돌리는 시각은 자동 검색과 같고(작업 스케줄러에 따로 등록할 것 없음), 같은 날 두 번 올리지 않습니다.

**처음 한 번 준비 (PC에서):**

1. [Google Cloud 콘솔](https://console.cloud.google.com/)에서 프로젝트를 고르고(없으면 만들고) **YouTube Data API v3** 를 사용 설정합니다.
2. "API 및 서비스 > OAuth 동의 화면"에서 앱을 만들고, **게시 상태를 "프로덕션"으로** 바꿉니다.
   "테스트" 상태로 두면 로그인이 7일마다 풀려서 자동 업로드가 멈춥니다.
3. "사용자 인증 정보 > 사용자 인증 정보 만들기 > OAuth 클라이언트 ID"에서 유형을 **데스크톱 앱**으로 만들고,
   JSON을 내려받아 이 폴더에 `youtube_client.json` 이라는 이름으로 저장합니다.
4. `youtube_setup.bat` 을 더블클릭하면 브라우저가 열립니다. 영상을 올릴 채널의 구글 계정으로 로그인하고 허용합니다.
   "확인되지 않은 앱" 화면이 나오면 [고급] > [이동]을 누르면 됩니다(내가 만든 앱이라서 나오는 화면).
   끝나면 `youtube_token.json` 이 생기고, 그다음부터는 로그인 없이 올립니다. 여기서 고른 채널에 **한국어 쇼츠**가 올라갑니다.
5. `youtube_setup_jp.bat` 을 더블클릭해서 같은 방법으로 로그인하고, 채널 목록에서 **새로 만든 일본어 채널**을 고릅니다.
   끝나면 `youtube_token_jp.json` 이 생기고, **일본어 쇼츠**는 이 채널에 올라갑니다. 한국어와 같은 채널을 고르면 저장하지 않고 다시 고르라고 알려 줍니다.

`youtube_client.json`, `youtube_token.json`, `youtube_token_jp.json` 은 비밀번호와 같으니 다른 사람에게 주지 마세요(GitHub에는 올라가지 않게 해 두었습니다).

**지금 바로 시험해 보기:**

```bat
:: 영상만 만들고 올리지는 않기 (data/auto_shorts/ 에 저장)
auto_shorts_now.bat --no-upload
:: 오늘 몫을 지금 만들어 올리기 (오늘 이미 올렸으면 --force)
auto_shorts_now.bat
:: 어떤 표로 만들지만 보기
auto_shorts_now.bat --dry-run
```

- 만든 영상은 `data/auto_shorts/`에 남고, 진행 기록은 `data/auto_shorts.log`, 오늘 올린 것은 `data/auto_shorts_state.json`에 남습니다.
- `settings.json`의 `auto_shorts`에서 끄거나(`"enabled": false`), 공개 범위(`"privacy": "public"`, `"unlisted"`, `"private"`),
  나레이션 목소리(`"voice"`, 검색 화면의 목소리 값과 같음), 그림 진행자(`"presenter"`: `"auto"`, `"male"`, `"female"`, `"off"`), 브라우저 경로(`"browser"`)를 바꿀 수 있습니다.
- 유튜브는 검수받지 않은 API 프로젝트로 올린 영상을 **비공개로 바꿔 버릴 수** 있습니다. 그러면 "확인 필요" 알림이 옵니다.
  이때는 유튜브 스튜디오에서 공개로 바꾸고, 계속 그러면 Google에 API 검수(audit)를 신청해야 합니다.
- 업로드는 영상 하나에 유튜브 API 하루 할당량(10,000)의 약 1,600을 씁니다. 하루 두 개면 넉넉합니다.
- 나레이션이 비거나 끊긴 영상은 올리지 않고 알림만 보냅니다. 맞는 표가 없는 날(검색 결과가 없거나 오류)도 건너뛰고 알립니다.
- 표지 사진(썸네일)은 올리자마자 한 번, 유튜브 처리가 끝난 뒤 한 번 더 넣고, 결과를 알림에 적습니다.
  채널이 맞춤 썸네일을 쓸 수 있을 때만 붙습니다(아래 "쇼츠 표지(첫 화면)와 썸네일"). 안 붙어도 영상은 올라갑니다.
- 폰 대시보드 맨 위 **📺 올린 쇼츠 확인**을 누르면 지금 보는 탭(한국 탭은 한국어 채널, 일본 탭은 일본어 채널)의 채널에 최근 올라간 쇼츠 10개가 공개인지, 처리 중인지, 거부됐는지 보입니다(자동 업로드한 것도 같은 채널이면 보임).
- 자동·PC·폰 어디서든 같은 가격으로 이미 올린 항공권은 건너뛰고 그다음으로 싼 표를 씁니다(아래 "쇼츠 업로드 기록").
- 자동 검색이 GitHub에서 새 코드를 받은 그날은 예전 코드로 돌 수 있어서, 이 기능은 합친 **다음 날 아침부터** 돕니다.
  그 전에 검색 화면(`start_flight_ui.bat`)을 한 번 켜 두면 새 코드를 미리 받아서 당일부터 돕니다.

### PC 없이 쇼츠 올리기 (GitHub)

PC가 꺼져 있어도 GitHub 서버가 쇼츠를 만들어 올립니다. "매일 항공권 검색"이 성공으로 끝나면 `.github/workflows/daily-shorts.yml`이 이어서 돌고,
DB 가격으로 위와 똑같은 영상 두 개를 만들어 같은 채널에 공개로 올립니다.

**처음 한 번 준비:** 위의 채널 로그인 두 개를 마친 PC에서 `cloud_setup.bat`을 더블클릭합니다. 유튜브 로그인, 목소리·사진 키, 휴대폰 알림 설정이
한 줄로 묶여 클립보드에 복사되고 GitHub 화면이 열립니다. Name에 `SHORTS_SECRETS`, Secret에 Ctrl+V를 넣고 저장하세요.
DB 키 `SUPABASE_SERVICE_KEY`도 GitHub 비밀값에 있어야 합니다. 유튜브 로그인이나 키를 바꾸면 `cloud_setup.bat`을 다시 실행하고, 열리는 비밀값 목록에서 `SHORTS_SECRETS` 줄의 연필(Update) 버튼을 눌러 Ctrl+V로 값을 바꿔 주세요(새로 만들면 '이미 있다'고 나와요). 키 하나만 따로 넣지 마세요. 이 값에는 유튜브·인스타그램 로그인도 같이 들어 있습니다.

- **PC와 겹치지 않음:** 자동 업로드는 Supabase의 "쇼츠 업로드 기록"을 같이 봅니다. 먼저 올린 쪽이 있으면 다른 쪽은 그날 같은 방향을 올리지 않습니다.
  GitHub 쪽이 실패한 날은 PC 자동 검색이 돌 때 대신 올립니다. GitHub은 이 기록을 읽지 못하면 두 번 올리지 않도록 멈추고 알립니다.
- **손으로 돌리기:** GitHub → Actions → "매일 쇼츠 만들고 올리기" → Run workflow. 그냥 누르면 영상만 만들고, "유튜브에 올리기"를 켜야 올라갑니다.
  만든 영상은 실행 화면 아래 Artifacts에서 사흘 동안 받을 수 있습니다(저장소가 공개라 다른 사람도 받을 수 있어요).
- PC와 폰 화면의 **동영상 만들기**는 그대로 쓸 수 있습니다.
- **끄기:** Actions → "매일 쇼츠 만들고 올리기" → 오른쪽 위 ⋯ → Disable workflow. (PC의 `settings.json`은 GitHub 서버에 적용되지 않습니다)

### 인스타그램 릴스 (한국어 쇼츠)

한국어 쇼츠(한국 출발 일본행)는 유튜브에 올릴 때 **인스타그램 릴스**에도 같이 올릴 수 있습니다. 일본어 쇼츠는 아직 올리지 않습니다.

- **새벽 자동 업로드**(PC와 GitHub)와 **`auto_shorts_now.bat`**: 유튜브에 올린 뒤 같은 영상을 릴스로 올리고, 휴대폰(ntfy)으로 "릴스 올렸어요"(링크) 또는 "릴스 업로드 실패"(이유) 알림을 보냅니다.
  유튜브 로그인이 없어도 인스타그램 준비가 되어 있으면 릴스는 올립니다. 끄려면 `settings.json`의 `auto_shorts`에 `"instagram": false`.
- **폰·PC의 동영상 만들기**: 영상 창의 **완성되면 인스타그램 릴스에도 올리기**를 한 번 켜 두면(브라우저가 기억) 완성될 때 올립니다.
  꺼 두면 완성 뒤 **📷 인스타그램 업로드** 버튼으로 올립니다. 순위(TOP 5) 영상, 목소리가 빠진 영상, 같은 가격으로 이미 올린 항공권은 버튼을 눌러야 올라갑니다.
- 설명글은 유튜브 제목과 설명을 그대로 쓰고 `#Shorts`만 뺍니다(해시태그 30개, 2,200자까지).
- 인스타그램은 영상을 **누구나 받을 수 있는 인터넷 주소**에서 직접 받아 갑니다. 그래서 영상을 Supabase 저장소의 공개 버킷 `reels`에 잠깐 올려 두고,
  인스타그램 처리가 끝나면(보통 1~3분) 바로 지웁니다. 중간에 끊겨 남은 파일은 다음 업로드 때 하루가 지난 것부터 지웁니다. 파일 이름은 추측할 수 없는 무작위 이름입니다.
- 인스타그램은 **MP4**만 받습니다. 브라우저가 WebM으로 녹화하면(오래된 크롬) 올리지 않고 알려 줍니다. Supabase 무료 요금제는 파일 하나가 **50MB**까지라 그보다 큰 영상은 올라가지 않습니다.
- 인스타그램은 API로 올리는 게시물을 계정당 24시간에 100개까지 받습니다.

**처음 한 번 준비:**

1. 인스타그램 앱에서 올릴 계정을 **프로페셔널 계정**(크리에이터 또는 비즈니스)으로 바꿉니다. (설정 → 계정 유형 및 도구 → 프로페셔널 계정으로 전환, 무료)
2. [Meta for Developers](https://developers.facebook.com/apps/)에서 **앱 만들기**를 누르고, 사용 사례로 **Manage messaging & content on Instagram**(Instagram에서 메시지 및 콘텐츠 관리)을 고릅니다.
   앱은 비즈니스 포트폴리오에 속해야 해서, 없으면 만들라는 화면이 나옵니다. 페이스북 페이지는 없어도 됩니다.
3. 앱의 **Use cases → Manage messaging & content on Instagram → Customize → API setup with Unified login**에서 **Create new configuration**을 누르고,
   권한에 **instagram_content_publish**가 들어 있는지 확인합니다. **토큰 만료는 "만료 없음"(never)** 으로 고르세요(60일로 고르면 두 달마다 다시 해야 합니다).
   Redirect URL 칸에는 `https://ansooho.github.io/flighttiket/` 을 넣으면 됩니다(이 기능에서는 쓰지 않지만 칸을 채워야 저장돼요).
4. **Generate access tokens → Add account**로 1번 계정을 "Instagram Tester"로 초대합니다. 인스타그램 웹(instagram.com)의
   설정 → 웹사이트 권한 → 앱 및 웹사이트 → **테스터 초대**에서 수락합니다. 다시 Meta 화면에서 **Generate token**을 눌러 나온 토큰을 복사합니다(한 번만 보여요).
   앱은 개발 모드 그대로 두면 됩니다. 내 계정에만 올리는 것이라 앱 검수는 필요 없습니다.
5. Supabase 대시보드 → SQL Editor에서 아래를 한 번 실행합니다(토큰을 둘 표, 영상을 잠깐 둘 공개 버킷).
6. PC에서 `instagram_setup.bat`을 더블클릭하고 토큰을 붙여 넣습니다. 계정 이름(@...)이 나오면 끝입니다.
   토큰은 `instagram_config.json`(GitHub에 안 올라감)과 Supabase 표 `instagram_accounts`(폰 대시보드용, secret 키로만 읽힘)에 저장됩니다.
7. GitHub 서버의 새벽 자동 업로드도 릴스를 올리게 하려면 `cloud_setup.bat`을 다시 실행해 `SHORTS_SECRETS` 값을 바꿔 주세요.
8. 폰 대시보드용 함수(`supabase/functions/instagram`)는 main에 합쳐지면 자동으로 배포됩니다(아래 "쇼츠 Edge Function").

```sql
-- 인스타그램 계정과 토큰 (instagram_setup.bat 이 넣음). 정책이 없어서 로그인한 사용자도 못 읽고, secret 키와 Edge Function 만 읽어요.
create table public.instagram_accounts (
  lang     text primary key check (lang in ('kr', 'jp')),  -- kr = 한국어 쇼츠
  ig_id    text not null,      -- 인스타그램 계정 ID
  username text,
  token    text not null,
  host     text not null default 'facebook',
  saved_at timestamptz not null default now()
);
alter table public.instagram_accounts enable row level security;
revoke all on public.instagram_accounts from anon, authenticated;
grant all on public.instagram_accounts to service_role;

-- 인스타그램이 영상을 받아 갈 공개 버킷 (올린 뒤 바로 지워요). 폰 대시보드(로그인한 사용자)는 올리기만 할 수 있어요.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('reels', 'reels', true, 52428800, array['video/mp4'])
on conflict (id) do nothing;
create policy "signed-in add reels" on storage.objects for insert to authenticated with check (bucket_id = 'reels');
```

토큰을 바꾸거나 계정을 바꾸려면 새 토큰을 받아 `instagram_setup.bat`을 다시 실행하세요. "토큰이 만료됐거나 취소됐어요" 알림이 오면 같은 방법으로 고칩니다.

### 2단계 검색과 부분 결과

네이버는 검색 1건마다 여행사 20곳의 요금을 모아 조금씩 보내 주고, 20곳이 다 답할 때까지 연결을 열어 둡니다.
실제로 재 보면 최저가는 대부분 처음 1~11초 안에 나오는데, 마지막 몇 곳 때문에 1건에 1~3분이 걸리고 도중에
연결이 끊기는 일도 잦습니다. 그래서 검색을 두 단계로 나눕니다.

1. **1단계(빠른 확인):** 모든 날짜를 건당 `quick_seconds`(기본 15초)만 받고 끊습니다.
2. **2단계(정밀 확인):** 1단계 값이 기준 금액 x `exact_margin`(기본 1.15배) 이하이거나, 가장 싼 `exact_top`(기본 5)건만
   끝까지 기다려 정확한 값을 받습니다. 늦게 오는 여행사가 10% 안팎 더 싼 경우가 있어서 기준보다 조금 비싼 건까지 다시 봅니다.

끝까지 받지 못한 값(1단계 값, 또는 도중에 연결이 끊긴 값)은 **부분 결과**로 표시합니다.

- `data/progress.json`의 그 항목에 `"partial": true`가 붙고, 2단계에서 끝까지 기다려 본 건은 `"full_wait": true`도 붙습니다.
- 부분 결과도 `--refresh-days` 기준으로만 다시 검색합니다(기준과 먼 건을 매번 다시 검색하지 않음).
- 결과 CSV의 `부분 결과` 열에 `예`로 나오고, 검색 화면의 결과 목록에는 노란 글씨로 "여행사 응답을 다 받기 전 값이에요"가 붙습니다.
- 예전처럼 매번 끝까지 기다리려면 `settings.json`에 `"quick_seconds": 0`을 넣으세요.
- Supabase에는 가격은 그대로 올라가지만 부분 결과 표시는 기본으로 올리지 않습니다(아래 "부분 결과 표시를 DB에도 올리려면").

## 설정 바꾸기 (`settings.json`)

공항 목록, 금액 기준, 호출 간격, 동시 검색 수 같은 값은 `flight_settings.py`에 기본값이 있고,
같은 폴더에 `settings.json`이 있으면 거기 적은 값으로 바꿉니다. **파일이 없으면 지금까지와 똑같이** 돌아갑니다.

1. `settings.example.json`을 복사해서 이름을 `settings.json`으로 바꿉니다.
2. 메모장으로 열어 바꾸고 싶은 값만 고칩니다. 안 바꿀 줄은 지워도 됩니다(지운 항목은 기본값).
3. 저장한 뒤 검색 화면(`start_flight_ui.bat`)을 다시 열거나 명령줄 검색을 다시 실행합니다.

```json
{
  "weekday_max_price": 180000,
  "workers": 2,
  "japan_airports": {"FUK": "후쿠오카", "KIX": "오사카(간사이)"}
}
```

| 항목 | 기본값 | 설명 |
| --- | --- | --- |
| `domestic_airports` / `japan_airports` | 위 공항 목록 | 한국·일본 공항 `{"코드": "이름"}`. 코드는 영문 대문자 3자. 일본 탭에서는 둘이 출발·도착으로 바뀝니다 |
| `trip_nights` | `[2, 3]` | 숙박일수 |
| `days_ahead` / `search_days` | 30 / 1 | 명령줄 검색의 시작일(오늘부터 며칠 뒤)과 기간 |
| `weekend_max_price` / `weekday_max_price` | 200000 / 150000 | 주말·평일 최대 금액(원) |
| `request_delay_sec` | 1.8 | 정상 호출 사이 대기(초) |
| `backoff_on_error_sec` | 30 | 429/503 응답 뒤 다시 시도하기까지 대기(초) |
| `max_retries_per_call` | 3 | 한 건에서 오류가 날 때 다시 시도하는 횟수 |
| `connect_timeout_sec` / `read_timeout_sec` | 10 / 45 | 접속 제한 시간 / 응답이 멈췄을 때 끊는 시간(초) |
| `workers` | 3 | 동시에 보낼 검색 수 |
| `max_calls_per_run` | 200 | 한 번 실행의 최대 호출 수 |
| `refresh_days` | 3 | 이보다 오래된 결과는 다시 검색 |
| `coarse_step` / `refine_top` | 4 / 15 | 전체 검색이 아닐 때 1차 날짜 간격 / 2차로 촘촘히 볼 싼 날짜 수 |
| `smart_top` | 10 | 전체 검색일 때 다른 숙박일수를 볼 싼 날짜 수(0이면 끔) |
| `retry_passes` | 1 | 실패한 건을 마지막에 다시 시도하는 횟수 |
| `quick_seconds` | 15 | 1단계에서 건당 받는 시간(초). 0이면 2단계 없이 매번 끝까지 기다림 |
| `exact_margin` / `exact_top` | 1.15 / 5 | 2단계에서 끝까지 다시 받을 건: 기준 금액 x 이 배수 이하 / 가장 싼 건 수 |
| `daily_search` | 09:00, 30, 2·3·4박, 500회, 두 방향 | 하루 한 번 자동 검색의 등록 시각(`time`), 오늘부터 며칠 뒤 날짜를 검색할지(`horizon_days`), 볼 숙박일수(`nights`, 1~5박), 방향 하나당 호출 한도(`max_calls`), 검색할 방향(`directions`, `["kr", "jp"]`에서 고름). `time`을 바꾸면 `daily_search_setup.bat`을 다시 실행하세요 |
| `ui_defaults` | ICN→FUK, 2·3박, 1일 뒤부터 30일 | 검색 화면을 처음 열 때 골라 둘 값. 화면에서 한 번 고르면 그 선택이 브라우저에 저장돼 그쪽이 우선합니다 |
| `db_upload_partial` | false | Supabase에 부분 결과 표시를 올릴지(아래 참고) |

- 잘못 적은 값(숫자 자리에 글자, 모르는 항목 이름 등)은 콘솔에 경고를 남기고 그 항목만 기본값을 씁니다.
  JSON 문법이 깨지면(쉼표 하나 더 등) 파일 전체를 무시하고 기본값으로 돌아갑니다.
- `settings.json`은 GitHub에 올라가지 않고 자동 업데이트를 막지도 않습니다.
- Supabase 키는 여기 넣지 말고 계속 `supabase_config.json`에 두세요.

### Supabase에 결과 올리기 (자동)

`supabase_config.json`이 있으면 검색(명령줄이든 검색 화면이든)이 끝날 때 새 결과를 Supabase에 자동으로 올립니다.
끄려면 `--no-db-sync`를 붙이세요. 업로드가 실패해도 결과는 `data/progress.json`에 남아 있어서 다음 검색 때 함께 올라가고,
손으로 다시 올리려면 아래처럼 실행합니다.

```bat
python db_sync.py
```

`data/sync_state.json`에 마지막으로 올린 시각을 기억해서 그 뒤 결과만 올리므로 여러 번 실행해도 안전합니다.

### 검색이 끝나면 휴대폰 알림 받기 (ntfy)

검색(데이터 조회)이 끝까지 끝날 때마다 폰으로 `항공권 데이터 조회 완료` 알림을 보냅니다.
알림에는 이번 검색에서 가격을 찾은 조합 수(가격 기준 이하 건수 포함)와 가장 싼 3건이 같이 나옵니다.

```
항공권 데이터 조회 완료 · 최저 128,000원
가격 찾은 조합 42건 (기준 이하 3건)
1. 128,000원 김포→오사카 1/15(금) 3박
2. 141,000원 부산→후쿠오카 1/19(화) 2박
3. 180,000원 인천→후쿠오카 1/15(금) 2박
```

가격을 하나도 못 찾았으면 그렇다고 알려 주고, 요약을 만들다 문제가 생기면 예전처럼 완료 한 줄만 보냅니다.

1. `ntfy_setup.bat`을 더블클릭하면 남이 추측하기 어려운 토픽 이름을 만들어 `ntfy_config.json`에 저장하고 화면에 보여 줍니다.
2. 폰에 ntfy 앱을 설치하고(Play 스토어/App Store에서 `ntfy`), `+` → 그 토픽 이름 입력 → Subscribe.
3. 창에서 Enter를 누르면 시험 알림이 옵니다.

토픽 이름을 아는 사람은 누구나 알림을 보고 보낼 수 있으니 `ntfy_config.json`은 GitHub에 올리지 마세요(`.gitignore`에 들어 있습니다).
알림을 끄려면 `--no-notify`를 붙이거나 `ntfy_config.json`을 지우세요. 설정이 없거나 전송이 실패해도 검색에는 영향이 없습니다.

### 주간 TOP 5 영상 (직접 확인하고 올리기)

PC 검색 화면 맨 위의 **TOP 5 영상** 탭에서 "1월 셋째 주 일본행 TOP 5" 같은 순위 쇼츠를 만듭니다. 저절로 만들어지거나 올라가지 않습니다.

1. 방향(일본행 한국어 영상, 한국행 일본어 영상), 출발 공항, 출발하는 주(월~일)를 고르면 도시마다 가장 싼 표로 순위가 나옵니다.
   최근 14일 안에 검색한 가격만 쓰고, 주 이름 옆 괄호는 7일 중 가격을 검색해 둔 출발일 수입니다.
2. **지금 가격으로 다시 확인**을 누르면 순위에 드는 표만 네이버에서 끝까지 다시 검색합니다(표 하나에 1~3분). 비싸졌으면 순위를 새로 뽑아 새로 든 표도 확인합니다.
   새 가격은 저장된 가격(`data/progress.json`)과 DB의 최신 가격도 바꾸므로 검색 결과 표와 폰 대시보드에도 반영됩니다. 30분 안에 확인한 표는 건너뜁니다.
   다른 검색이 도는 동안에는 누를 수 없습니다. 예전 가격이 남아 있는 채로 영상을 만들려고 하면 한 번 더 물어봅니다.
3. **영상 만들기** → 영상 확인 → **유튜브 업로드**. 영상 창의 "자동 업로드"가 켜져 있어도 이 영상은 버튼을 눌러야 올라갑니다.

**영상 구성:** 만들 때마다 구성·색·장면 전환·배경음·문장·제목을 무작위로 뽑습니다. 구성과 색은 최근 세 번에 쓴 것을 피합니다(이 브라우저 기준). 순위와 가격은 어느 구성이든 위 목록 그대로입니다.

- 순위표 채우기, 도시 카드 한 장씩, 가격 막대 비교, 1위 맞히기 퀴즈, 1위 먼저 공개, 공항 출발 안내판
- 마음에 안 들면 영상 창의 **다른 구성으로 다시 만들기**를 누르세요. "주제" 칸에서 원하는 구성을 고르고 누르면 그 구성으로 만듭니다. **이 목소리로 다시 만들기**는 같은 구성 그대로입니다.

도시가 3곳보다 적으면 영상을 만들 수 없습니다. 올린 순위는 `data/top_uploads.json`에 적어 두고 그 주에 ✅를 붙입니다(표 한 장의 영상이 아니라서 "쇼츠 업로드 기록"에는 남기지 않아요).

**올릴 차례 알림:** 매일 자동 검색은 30일 뒤 하루씩 보므로 일주일이면 한 주(월~일)의 출발일이 다 모입니다.
기본 설정이면 **매주 금요일** 자동 검색이 일요일 출발편까지 본 뒤, 휴대폰(ntfy)으로 "TOP 5 영상 올릴 차례 · 1월 셋째 주" 알림이 한 번 옵니다.

- PC가 꺼져서 빠진 날이 있으면 알림에 그 날짜를 적습니다. 검색 화면에서 그 날짜만 검색하면 채워집니다.
- 금요일에 PC가 꺼져 있었으면 다음 자동 검색이 끝난 뒤에 옵니다.
- 이미 올린 방향이나, 도시가 3곳보다 적어 영상을 만들 수 없는 방향은 알리지 않습니다. 마지막으로 알린 주는 `data/top_reminder.json`에 남습니다.
- 출발·도착 공항 가운데 일부만 검색한 날도 "모인 날"로 셉니다(탭의 날짜 수와 같은 기준).

### 쇼츠 배경음과 중복 업로드

- **배경음**: 브라우저에서 직접 만드는 짧은 곡 네 가지(기본은 112 BPM, C-G-Am-F)가 영상마다 돌아가며 깔립니다. 나레이션이 나오는 동안은 음악을 줄이고, 장면이 바뀔 때 '쉭' 소리, '얼마 내림'·'특가' 스티커가 뜰 때 '딩' 소리가 납니다. 따로 받는 음원이 없어서 저작권 걱정이 없습니다.
- **중복 업로드 막기**: 유튜브에 올린 영상은 노선·날짜·가격과 영상 주소를 기록해 둡니다. 같은 노선·날짜를 **같은 가격**으로 또 만들면 예전 영상 주소를 보여 주고, '자동 업로드'가 켜져 있어도 올리지 않습니다. 그래도 올리려면 **그래도 유튜브에 올리기**를 누르세요. 가격이 달라졌으면 예전 영상만 알려 주고 평소처럼 올립니다.
- 기록은 이제 매일 자동 업로드·PC·폰이 함께 봅니다. 아래 "쇼츠 업로드 기록"을 보세요.
- **업로드가 끊기면**: 유튜브에 올리다 연결이 끊기면 끊긴 곳부터 이어서 올립니다(2·4·8·16·30초 뒤 자동으로 5번). 그래도 안 되면 버튼이 **이어서 올리기**로 바뀌고, 누르면 받은 데까지는 건너뛰고 나머지만 보냅니다. 영상은 브라우저 메모리에만 있어서 창을 닫거나 새로고침하면 처음부터 다시 만들어야 합니다.
- **어느 채널에 올라가는지**: 영상 창의 유튜브 칸에 **올릴 채널: 한국어 「채널」 · 일본어 「채널」** 줄이 있습니다. 한국 출발(일본행) 영상은 한국어 채널, 일본 출발(한국행) 일본어 영상은 일본어 채널로 갑니다. 언어마다 그 브라우저에서 처음 올릴 때 구글 계정과 채널(브랜드 계정 포함)을 고르는 창이 뜨고, 바꾸려면 **한국어 채널 바꾸기** / **일본어 채널 바꾸기**를 누르면 됩니다. 두 채널을 다 쓰기 시작하면 로그인할 때마다 고르는 창이 떠요(구글이 다른 언어 채널을 저절로 주지 않게). 일본어 영상을 한국어 채널로 고르면 올리지 않고 알려 줍니다. 채널 이름을 보여 주려고 "유튜브 계정 보기" 권한도 같이 물어보는데, 거절해도 업로드는 되고 채널 이름은 첫 업로드 뒤에 보입니다. 바꾸기를 누르지 않았는데 지난번과 다른 채널로 로그인되면 자동 업로드를 하지 않고 알려 줍니다. 채널 기록도 브라우저마다 따로라서 PC 화면과 폰에서 각각 한 번씩 고르게 됩니다.

### 쇼츠 업로드 기록 (이미 올린 항공권 표시)

매일 자동 업로드, PC 검색 화면, 폰 대시보드 중 어디서 올렸든 유튜브에 올린 항공권은 결과 표에서 바로 보입니다.

- 줄 전체가 **초록색**이 되고, 구간 아래(폰은 버튼 위)에 **✅ 유튜브 올림 · 12/18 자동** 처럼 올린 날과 어디서 올렸는지(자동·PC·폰)가 붙습니다. 누르면 그 영상이 열립니다.
- 결과 표 위 **유튜브 올린 것만** 을 켜면 쇼츠를 올린 항공권만 남아 하나씩 비교하기 쉬워요 (폰·PC 같음, 켜 둔 상태는 기억해요). 다른 체크(기준 이하만·오늘 검색한 것만 등)와 같이 걸리니, 안 보이면 그 체크를 풀어 보세요.
- 같은 노선·가는 날·오는 날을 **같은 가격**으로 올렸으면 버튼이 **다시 만들기**로 바뀝니다. 누르면 "이미 올렸어요. 그래도 다시 만들까요?"라고 한 번 더 묻고, [확인]을 눌러야 만듭니다.
- 같은 날짜를 **다른 가격**으로 올렸으면 표시가 테두리만 있는 초록으로 나오고 "(그때 120,000원)"처럼 그때 가격을 보여 줍니다. 버튼은 그대로지만 누르면 한 번 묻습니다.
- 매일 자동 업로드는 같은 가격으로 이미 올린 항공권을 고르지 않고 그다음으로 싼 표를 씁니다.

기록이 남는 곳:

- PC: `data/shorts_uploads.json` (자동 업로드와 PC 검색 화면에서 올린 것).
- Supabase 표 `shorts_uploads`: PC 기록도 여기로 올라가고, 폰 대시보드는 여기를 읽고 씁니다. PC 검색 화면도 이 표를 같이 읽어서 폰에서 올린 것까지 보여 줍니다.
- 이 기능 전에 영상 창에서 올렸던 기록(브라우저마다 따로 남아 있던 것)은 그 브라우저로 화면을 처음 열 때 위 기록으로 옮겨집니다.

**Supabase 에 표 만들기 (처음 한 번):** Supabase 대시보드 → SQL Editor 에서 아래를 실행하세요.
표가 없으면 PC는 PC 기록만, 폰은 그 폰에서 올린 기록만 보여 주고, 결과 표 아래에 표가 없다는 안내가 나옵니다.
표를 만든 뒤 PC 검색 화면을 한 번 열면, 그동안 PC에만 남은 기록이 표로 올라갑니다.

```sql
create table public.shorts_uploads (
  video_id    text primary key,          -- 유튜브 영상 ID
  dep         text not null,             -- 출발 공항 (ICN, 일본 출발이면 FUK 등)
  arr         text not null,             -- 도착 공항
  dep_date    date not null,             -- 가는 날
  ret_date    date not null,             -- 오는 날
  nights      integer,
  price       integer,                   -- 올릴 때 가격(원)
  how         text not null default 'pc',  -- auto(매일 자동) / pc / phone
  privacy     text,
  channel     text,
  uploaded_at timestamptz not null default now()
);
alter table public.shorts_uploads enable row level security;
-- 폰 대시보드(로그인한 사용자)는 읽기와 추가만. PC는 secret 키라서 이 규칙과 상관없이 씁니다.
create policy "signed-in read shorts_uploads" on public.shorts_uploads for select to authenticated using (true);
create policy "signed-in add shorts_uploads" on public.shorts_uploads for insert to authenticated with check (true);
```

### 인스타그램 릴스 기록 (결과 표의 "📷 인스타 올림")

인스타그램 릴스로 올린 항공권도 결과 표(폰·PC)에 **📷 인스타 올림 · 12/31 자동** 처럼 분홍 표시가 붙습니다. 누르면 그 릴스가 열립니다.
유튜브 표시 바로 아래(폰은 버튼 위)에 붙고, 줄 색(초록)은 지금처럼 유튜브 기준입니다.
결과 표 위 **인스타 올린 것만** 을 켜면 릴스로 올린 항공권만 남아요 (폰·PC 같음, 켜 둔 상태는 기억해요). **유튜브 올린 것만** 과 같이 켜면 둘 다 올린 것만 보여요.
매일 자동 업로드, PC 검색 화면, 폰 대시보드 어디서 올렸든 기록되고, 이 기능 이후에 올린 릴스부터 보입니다 (예전 릴스는 기록이 없어요).

기록이 남는 곳: PC `data/reels_uploads.json`, Supabase 표 `reels_uploads` (모양은 `shorts_uploads`와 같고 릴스 주소 `link` 칸이 하나 더).

**Supabase 에 표 만들기 (처음 한 번):** SQL Editor 에서 아래를 실행하세요. 표가 없으면 PC는 PC 기록만, 폰은 그 폰에서 올린 기록만 보여요.

```sql
create table public.reels_uploads (
  video_id    text primary key,          -- 인스타그램 릴스 미디어 ID
  dep         text not null,
  arr         text not null,
  dep_date    date not null,
  ret_date    date not null,
  nights      integer,
  price       integer,                   -- 올릴 때 가격(원)
  how         text not null default 'pc',  -- auto(매일 자동) / pc / phone
  privacy     text,
  channel     text,                      -- @인스타그램계정
  link        text,                      -- 릴스 주소 (https://www.instagram.com/reel/...)
  uploaded_at timestamptz not null default now()
);
alter table public.reels_uploads enable row level security;
create policy "signed-in read reels_uploads" on public.reels_uploads for select to authenticated using (true);
create policy "signed-in add reels_uploads" on public.reels_uploads for insert to authenticated with check (true);
grant select, insert on public.reels_uploads to authenticated;
grant all on public.reels_uploads to service_role;
```

### 쇼츠 나레이션 목소리

영상 아래쪽에는 **그림 진행자**가 나와서 나레이션에 맞춰 입을 움직이고 손으로 가격표를 가리킵니다. 영상 창의 **진행자** 칸에서 자동(목소리에 맞춰 남녀 결정), 남성, 여성, 없음을 고르고, 없음이면 예전 화면 그대로 만듭니다. 고른 값은 그 브라우저에 저장됩니다.

영상 창의 **목소리** 칸에서 고릅니다. 고른 목소리는 그 브라우저에 저장돼서 다음 영상에도 씁니다. **미리 듣기**로 한 문장을 들어 볼 수 있고(영상을 만드는 중에도 됩니다), 영상이 끝나면 **이 목소리로 다시 만들기**로 같은 특가를 다른 목소리로 다시 만들 수 있습니다.

- **기본**: ElevenLabs 키가 있으면 Min-woo(또는 `elevenlabs_voice_id`에 적은 목소리), 없으면 선희. 일본어 영상은 ナナミ.
- **선희·인준**: Microsoft 무료 음성. ElevenLabs 키가 있어도 이 목소리로 만듭니다.
- **현수·Ava·Emma·Andrew·Brian (무료)**: 한국어와 일본어를 모두 읽는 Microsoft 다국어 무료 음성.
- **Min-woo·Anna Kim·Ruach·Jennie·Annie·Taehyung·Chris·Hyunbin·Bin**: ElevenLabs Voice Library의 한국어 목소리. ElevenLabs **유료 요금제**(Starter 이상)의 키가 있어야 합니다. 목록에 없는 목소리는 ID나 목소리 주소를 복사해 직접 입력에 넣으세요. 목록에 있는 이름을 적어도 알맞은 목소리로 바꿔 줍니다.
- **Jessica·Sarah·Brian·George, 직접 입력**: ElevenLabs 목소리. 키가 없거나 실패하면 선희로 대신 만들고 그 이유를 알려 줍니다.

나레이션이 하나라도 빠지거나 고른 목소리 대신 다른 목소리로 만들어지면, 완성 메시지 맨 위에 ⚠ 로 이유를 적습니다. 목소리가 빠진 영상은 '자동 업로드'가 켜져 있어도 올리지 않습니다.

폰 대시보드에서 목소리 고르기를 쓰려면 Supabase의 `tts` 함수를 이 저장소의 최신 코드로 **다시 배포**해야 합니다(아래 'Edge Function' 참고). 예전 함수는 고른 목소리를 모르고 기본 목소리로 만들고, 영상 창에 그렇다고 알려 줍니다.


### 쇼츠 장면 구성

표지(0.7초) 뒤로 아래 장면이 이어지고, 장면마다 나레이션 한 문장과 자막이 붙습니다. 20초 남짓입니다.

자막은 한 화면에 한 문장씩 나옵니다. 문장 중간에서 끊지 않고, 한 줄에 들어가지 않을 만큼 길면 두 줄(아주 길면 세 줄)로 나눠 한 번에 다 보여 줍니다. 줄은 쉼표 뒤에서 나누는 걸 우선하고, 글자 크기는 가장 긴 줄이 화면 폭 안에 들어가게 맞춥니다.

1. **가격**: 도시 이름과 왕복 총액. 지난번보다 내렸으면 '얼마 내림', 기준가 이하면 '특가' 스티커.
2. **가격 비교 두 장면**: 이 표의 가격이 같은 노선 다른 날짜보다 어떤지 서로 다른 방법으로 두 번 보여 줍니다(아래 "가격 비교 이야기"). 두 장면은 영상에 따라 이어서 나오거나 일정 앞뒤로 나뉩니다.
3. **일정**: 가는 날·오는 날 탑승권(출발·도착 시각, 항공사와 편명. 시각은 이 기능이 생긴 뒤 검색한 결과부터), 몇 박 며칠, 주말이면 '주말 여행 가능'.
4. **여행지 소개**: 볼거리·먹거리·일정 코스·근교·여행 팁 중 하나. 주제 칸에서 직접 고르거나, 비교할 다른 날짜 가격이 3개보다 적을 때만 나옵니다.
5. **마무리**: 비행 경로, 네이버 항공권 확인 버튼, 구독 안내.

가격 비교 문장과 비교 기준, 편명은 유튜브 설명란에도 들어갑니다.

### 가격 비교 이야기

저장된 검색 결과에서 같은 노선의 다른 출발일 가격을 모아 비교합니다. 도시마다 다음 영상으로 넘어갈 때 아래 다섯 가지가 돌아갑니다.

1. **평균과 비교**: 다른 날짜 평균보다 몇 % 싼지, 둘이 가면 얼마 차이인지.
2. **날짜별 가격 순위**: 날짜순 막대 그래프에서 몇 번째로 싼지.
3. **가장 비싼 날과 비교**: 제일 비싼 날보다 얼마나 아끼는지.
4. **가까운 날짜와 비교**: 출발일이 3일 안쪽인 날짜들의 가격 목록.
5. **주말 출발과 비교**: 금·토·일 출발 평균과 비교. 이 표도 금·토·일 출발이면 다른 금·토·일과 비교합니다.

규칙:

- 비교 대상은 이 표와 **14일 안에 검색한** 가격이고, 출발일이 가까운 30개까지입니다. 숙박 수가 같은 날짜가 3개 이상이면 그것만, 아니면 숙박 수를 섞어 날짜마다 가장 싼 것을 씁니다. 몇 개를 언제 검색한 가격과 비교했는지 화면에 적습니다.
- 5% 이상(최소 5천 원) 쌀 때만 "싸다"고 합니다. 순위는 위에서 30% 안일 때입니다. 해당하는 이야기만 돌아가며 나옵니다.
- 어느 것에도 해당하지 않으면 싸다고 하지 않고, 제일 싼 날이 언제이고 얼마 차이인지 그대로 말합니다. 영상 창에도 그렇다고 알려 줍니다.
- 다른 날짜 가격에는 여행사 응답을 다 받기 전 값(부분 결과)도 들어갑니다. 끝까지 받은 값보다 조금 비쌀 수 있습니다(2026-12-25 인천→오사카 6개 날짜로 재 보니 0~3%).

### 같은 노선도 매번 다르게

같은 도시로 쇼츠를 만들 때마다 다음 모습으로 넘어갑니다. 한국어·일본어 영상 모두, 자동·PC·폰 모두 같습니다.

- **가격 비교 이야기 다섯 가지를 차례로**: 이야기에 따라 첫 문장, 비교 화면, 맨 위 띠와 유튜브 제목이 달라집니다.
- **같이 바뀌는 것**: 색 7가지, 가격 위치 2가지, 소개 화면 모양 2가지(카드 세 장 / 하나씩 크게), 장면 전환 3가지, 배경음 4가지, 나레이션 문장.
- **사진**: 여행지 소개를 골랐으면 소개하는 것을 말할 때 그 사진(예: 타코야키)이 배경으로 나옵니다. 위키미디어에서 먼저 찾고 없으면 Pexels, 그래도 없으면 여행지 사진을 씁니다. 같은 브라우저에서 최근에 쓴 사진은 뒤로 미룹니다.
- 첫 화면에 노선·왕복 가격·날짜가 크게 나오는 것은 그대로입니다.
- 몇 번째 영상인지는 "쇼츠 업로드 기록"에서 같은 도시로 올린 수로 셉니다(하네다·나리타, 인천·김포는 같은 도시). 올리지 않고 만들기만 한 것은 그 브라우저에서만 셉니다.
- 영상 창의 **주제** 칸에서 직접 고를 수도 있고, 영상이 끝나면 **다른 주제로 다시 만들기**로 같은 특가를 다음 모습으로 만들 수 있습니다.
- 가격 비교 문장은 `ui/shorts.js`의 `storiesOf`, 여행지 소개의 도시별 내용은 `STORY`에 있습니다. `"이름|사진 검색어"` 모양으로 고치면 됩니다.

### 쇼츠 표지(첫 화면)와 썸네일

- 영상 맨 앞 0.7초는 도시 이름·왕복 가격·날짜가 처음부터 다 보이는 **표지**입니다. 글자가 떠오르기 전의 빈 화면이 대표 장면으로 잡히지 않게 하려는 것입니다.
- 유튜브에 올리자마자 같은 표지를 썸네일로 한 번 넣고(`thumbnails.set`), 유튜브가 영상 처리를 끝낼 때까지 기다렸다가(10초마다 확인, 최대 6분) 한 번 더 넣습니다. 유튜브 문서에 쇼츠는 처리 전에 넣은 썸네일이 적용 안 될 수 있다고 나와 있어서 두 번 넣습니다. 처음 한 번은 바로 넣으므로, 기다리는 동안 폰 화면이 꺼지거나 창을 닫아도 썸네일이 빠지지 않습니다. 처리 상태를 볼 권한(youtube.readonly)이 없으면 90초만 기다립니다.
- 같은 기다림 동안 올라간 상태도 확인해서, 유튜브가 거부했거나 처리에 실패했거나 공개로 올렸는데 비공개로 바꿨으면 영상 창에 ⚠로 알려 줍니다(PC 자동 업로드와 같은 기준).
- 쇼츠 맞춤 썸네일은 **전화번호 인증을 마친 채널**만 넣을 수 있고(youtube.com/verify), 채널마다 하루에 넣을 수 있는 개수도 정해져 있습니다. 거절되면 영상 창이나 알림에 이유(`forbidden` 등)가 나오고, 영상 업로드는 그대로 됩니다. 썸네일이 들어가도 쇼츠 피드(넘겨 보는 화면)에서는 보이지 않고 채널의 Shorts 탭 같은 목록에 보이며, 바뀐 게 보이기까지 시간이 걸릴 수 있습니다.
- 쇼츠는 유튜브가 영상 중간쯤 장면을 대표 사진으로 고릅니다. 그래서 훅·마무리를 뺀 가운데 장면(가격 비교·일정) 아래쪽에 도시·왕복 가격·날짜 띠를 계속 보여 줍니다. 맞춤 썸네일이 안 되는 채널이어도 목록에서 특가가 보이게 하려는 것입니다.
- 영상 창의 **표지 사진 받기**로 JPEG를 받아 둘 수 있습니다. 허용된 채널이면 PC의 YouTube 스튜디오(콘텐츠 → Shorts)에서 썸네일로 넣을 수 있습니다.

### 일본 출발 쇼츠 (일본어 영상)

일본 탭 결과(일본 출발 → 한국 도착)로 만드는 쇼츠는 일본 시청자용 일본어 영상입니다. 한국 탭 쇼츠는 예전과 같습니다.

- 화면 글자·자막·나레이션·유튜브 제목/설명/태그가 모두 일본어입니다. 유튜브 기본 언어도 일본어(`ja`)로 올립니다.
- 나레이션 목소리: 고른 목소리가 기본·Min-woo·선희면 ナナミ(`edge:ja-JP-NanamiNeural`, 여성), 인준이면 ケイタ(`edge:ja-JP-KeitaNeural`, 남성)로 바꿔 읽습니다. 다른 ElevenLabs 목소리는 그대로 씁니다(`eleven_multilingual_v2`가 일본어를 읽습니다). PC 검색 화면과 Supabase `tts` 함수 모두 이 목소리 이름을 그대로 받아서 서버 쪽에 바꿀 것은 없습니다. 단, ElevenLabs가 실패하면 서버가 한국어 선희 목소리로 대신 만들 수 있으니 영상 창의 안내를 보세요.
- 가격: 네이버에서 찾은 원화 가격을 영상 만들 때 받은 원→엔 환율로 바꿔 "約10,360円"처럼 10엔 단위로 보여 줍니다. 환율은 [Frankfurter API](https://frankfurter.dev)에서 유럽중앙은행(ECB) 기준율을 먼저 받고, 안 되면 Frankfurter 기본값을 씁니다. 표지와 마무리 화면, 설명란에 원래 원화 금액과 환율 날짜·출처를 같이 적습니다. 환율을 못 받으면 원화 그대로 "98,000ウォン"으로 보여 줍니다.
- 표지·배경 사진은 도착하는 한국 도시(서울·부산 등) 사진입니다.
- 글꼴은 Yu Gothic·Meiryo 등 일본어 글꼴을 먼저 씁니다(Windows·Mac·안드로이드에 기본으로 있습니다).

### 쇼츠 음성·사진 키 (ElevenLabs, Pexels)

결과 표의 **동영상 만들기**로 만드는 쇼츠는 키가 있으면 더 좋아집니다. 키가 없어도 예전처럼 만들어집니다.

- **ElevenLabs**: 자연스러운 나레이션 음성, 그리고 말하는 단어에 맞춰 노랗게 바뀌는 자막. 없으면 기본 음성(edge-tts, 그것도 안 되면 윈도우 음성)을 쓰고 자막은 글자 수로 시간을 어림합니다.
- **Pexels**: 장면마다 바뀌는 도착 도시 사진 배경. 키가 없거나 Pexels가 실패하면 **위키미디어 공용(Wikimedia Commons)**에서 자유 이용 사진(CC0·퍼블릭 도메인·CC BY·CC BY-SA)을 키 없이 찾아 씁니다. 그것도 안 되면 그림(밤하늘과 도시 실루엣) 배경을 쓰고, 영상 창 맨 위에 ⚠로 이유를 알려 줍니다. Pexels 사진이 더 깔끔하고 출처 표기도 간단해서, 키를 넣어 두는 것을 권합니다.

**PC (검색 화면)**: ElevenLabs 키는 영상 창의 목소리 칸 아래에 붙여 넣고 **저장**하면 됩니다(이 PC의 `shorts_config.json`에만 저장됩니다). 다른 항목까지 바꾸려면 `shorts_config.example.json`을 `shorts_config.json`으로 복사하고 키를 넣으세요. 이 파일은 `.gitignore`에 들어 있어서 GitHub에 올라가지 않습니다. 서버를 다시 켤 필요 없이 다음 영상부터 적용됩니다.

| 항목 | 설명 |
|---|---|
| `elevenlabs_api_key` | https://elevenlabs.io 로그인 → 프로필 메뉴 → API Keys 에서 만든 키. Text to Speech 권한만 있으면 됩니다. |
| `elevenlabs_voice_id` | 목소리 ID. 비워 두면 한국어 아나운서 목소리 'Min-woo'(`ZYyPb36rFIFpnxQWM6MO`, 유료 요금제 필요). Voices 화면에서 목소리를 골라 ID를 복사해 넣으세요. 한국어 목소리는 Voice Library에서 언어를 Korean으로 걸러 찾을 수 있습니다(요금제에 따라 API로 못 쓰는 목소리가 있을 수 있습니다). |
| `elevenlabs_model` | 기본 `eleven_multilingual_v2`. |
| `elevenlabs_speed` | 말 빠르기. 기본 1.05 (0.7~1.2). |
| `pexels_api_key` | https://www.pexels.com/api 에서 무료로 받은 키. |

- 영상 하나에 나레이션이 약 150~200자라서, ElevenLabs 무료 요금제(월 1만 자)로 대략 50개 정도 만들 수 있습니다. 같은 문장은 `data/tts_cache/`에 저장해 두고 다시 쓰므로 같은 영상을 다시 만들 때는 글자 수가 들지 않습니다.
- 사진 작가 이름은 영상 맨 아래와 유튜브 설명란에 자동으로 들어갑니다. 위키미디어 사진은 작가·라이선스·원본 주소까지 설명란에 적습니다(라이선스 조건).
- 키가 틀리거나 한도를 넘으면 영상 창 아래에 사유가 나오고, 기본 음성·그림 배경으로 대신 만듭니다.

**폰 대시보드**: Supabase 대시보드 → Edge Functions → **Secrets**에 아래 이름으로 넣으세요. 값을 넣으면 바로 적용됩니다.

- `ELEVENLABS_API_KEY` (선택: `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL`, `ELEVENLABS_SPEED`)
- `PEXELS_API_KEY`

### 쇼츠 배경 AI 그림 (OpenAI GPT Image)

OpenAI 키를 넣으면 쇼츠 배경을 Pexels 사진 대신 **AI가 그린 도시 그림**으로 만듭니다. 오사카는 도톤보리·오사카성, 서울은 경복궁·남산타워처럼
도착 도시를 한눈에 알아볼 랜드마크가 들어간 엽서 같은 세로 그림이고, 글자·상표·로고는 넣지 않게 합니다(상표를 AI가 다시 그리면 수익 영상에 문제가 될 수 있어서).

**처음 한 번 (PC):** OpenAI의 API keys 화면(또는 키를 적어 둔 메모장)에서 키(`sk-`로 시작)를 Ctrl+C로 복사한 뒤 `openai_setup.bat`을 더블클릭하고 Enter만 누르세요.
복사해 둔 키를 알아서 읽고, 화면에는 앞뒤 몇 글자만 보여 줍니다. 복사한 글에 키가 없으면 붙여 넣으라고 묻는데, 그때는 마우스 오른쪽 클릭으로 붙여 넣는 것이 가장 확실합니다.
키는 이 PC의 `shorts_config.json`(`openai_api_key`)에만 저장되고, 돈이 들지 않는 확인을 한 번 합니다.
GitHub 서버(PC 없이 쇼츠 올리기)에서도 쓰려면 그다음 `cloud_setup.bat`을 다시 실행해 `SHORTS_SECRETS` 값을 바꿔 주세요.

- **키가 없거나 실패하면:** 예전처럼 Pexels → 위키미디어 공용 → 그림 배경 순서로 씁니다. 그래서 매일 자동 영상은 멈추지 않습니다.
  AI 그림이 모자라면 남은 자리는 Pexels 사진으로 채웁니다.
- **비용:** 1024×1536, medium 품질 한 장에 약 $0.03~0.04입니다. 만든 그림은 `data/ai_photos/<도착 공항>/`에 모아 두고 다시 씁니다.
  처음 그 도시 영상을 만들 때 5장을 만들고, 그 뒤로는 하루에 도시마다 한 장만 새로 더합니다(도시마다 30장까지). 매일 두 편이면 하루 약 2장, 하루 $0.1 이하입니다.
  하루에 새로 만드는 장수는 모든 도시를 합쳐 20장까지입니다(`openai_daily_max`). GitHub 서버는 만든 그림을 GitHub 캐시에 두고 다음 날 다시 씁니다.
- **미리 만들어 두기 (선택):** `python ai_photos.py --fill KIX FUK` 처럼 공항 코드를 주면 그 도시 그림 5장을 미리 만듭니다.
- **유튜브 표시:** AI 그림을 쓴 영상은 올릴 때 유튜브의 "변경되거나 합성된 콘텐츠"(`containsSyntheticMedia`)로 알리고, 영상 맨 아래와 설명란에 "AI로 만든 이미지(OpenAI)"를 적습니다.
- **폰 대시보드**: Supabase 대시보드 → Edge Functions → **Secrets**에 `OPENAI_API_KEY`(PC와 같은 키)를 넣으면 폰에서 만드는 영상도 AI 그림을 씁니다.
  그림은 `ai_photos` 함수가 만들어 Storage의 공개 버킷 `ai-photos`에 모아 두고 다시 씁니다(버킷은 처음 부를 때 함수가 만듭니다). 규칙과 비용은 PC와 같고, 그림 모음은 PC와 따로입니다.
  키가 없거나 실패하면 예전처럼 Pexels 사진을 씁니다. 선택: `OPENAI_IMAGE_MODEL`, `OPENAI_IMAGE_QUALITY`, `OPENAI_DAILY_MAX`.
- 도시별 장면과 그림 설명은 `supabase/functions/_shared/ai_scenes.json` 하나에 있어서 PC와 폰이 같이 씁니다.

| 항목 | 설명 |
|---|---|
| `openai_api_key` | OpenAI 키. `openai_setup.bat`이 넣어 줍니다. |
| `openai_image_model` | 기본 `gpt-image-2.6-flare`. |
| `openai_image_quality` | 기본 `medium` (`low`는 더 싸고 거칠고, `high`는 더 비쌉니다). |
| `openai_daily_max` | 하루에 새로 만드는 최대 장수. 기본 20. |

## Supabase 설정

아래 내용은 코드가 읽고 쓰는 방식에서 거꾸로 짐작한 것입니다. 실제 프로젝트 설정과 다르면 실제 설정이 맞습니다.

### 테이블 `price_history`

`db_sync.py`가 행을 넣고, `flight_ui.py`(secret 키)와 `index.html`(로그인한 사용자)이 읽습니다.

| 열 | 들어가는 값 | 짐작한 타입 |
| --- | --- | --- |
| `dep` | 출발 공항 코드 (예: ICN, 일본 출발이면 FUK) | text |
| `arr` | 도착 공항 코드 (예: FUK, 일본 출발이면 ICN) | text |
| `nights` | 숙박일수 | integer |
| `dep_date` | 출발일 (YYYY-MM-DD) | date |
| `price` | 왕복 총액(원). 없으면 null | integer |
| `out_flight` / `in_flight` | 가는 편 / 오는 편 편명과 출발-도착 시각. 예: `RF362 07:05-08:55`, 다음 날 도착은 끝에 `+1` (예전 행은 편명만) | text |
| `scanned_at` | 검색한 시각 | timestamptz 또는 text |

`db_sync.py`가 `on_conflict=dep,arr,nights,dep_date,scanned_at` 로 중복을 무시하므로,
이 다섯 열에 **unique 제약**이 있어야 합니다.

일본 출발 결과도 같은 테이블에 같은 모양으로 들어갑니다. 방향 열은 따로 없고 `dep`가 일본 공항이면 일본 출발로 봅니다.
그래서 테이블, 뷰, RLS는 바꿀 필요가 없습니다.

### 부분 결과 표시를 DB에도 올리려면 (선택)

지금 `price_history`에는 부분 결과를 담을 열이 없어서, 기본으로는 가격만 올리고 표시는 올리지 않습니다.
부분 결과도 다음 검색 때 더 새로운 `scanned_at`으로 다시 올라가므로, `latest_prices`는 다시 검색한 값을 보여 줍니다.
표시까지 DB에 남기고 싶으면 먼저 열을 만들고, 그다음 `settings.json`에 `"db_upload_partial": true`를 넣으세요.
순서를 거꾸로 하면 업로드가 실패합니다(결과는 `progress.json`에 남아 다음 업로드 때 함께 올라갑니다).

```sql
alter table public.price_history add column partial boolean not null default false;
```

Postgres 뷰는 만들 때의 열 목록을 고정하므로, `latest_prices`에서도 `partial`을 보려면 뷰를 다시 만들어야 합니다.
지금 대시보드(`index.html`)는 이 열을 아직 보여 주지 않습니다.

### 뷰 `latest_prices`

`index.html`이 `select("*")`로 읽고 `price`가 null이 아닌 것, 출발일이 오늘 이후인 것을 1000줄씩 나눠 모두 받은 뒤, PC 검색 화면과 같은 조회 조건(`ui/board.js`)으로 걸러 보여 줍니다. 폰에서 고른 조건은 그 브라우저에 저장됩니다.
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

### 쇼츠 Edge Function (`tts`, `photos`)

- 폰 대시보드에서 쇼츠 나레이션(`tts`)과 배경 사진(`photos`)을 만들 때, 완성된 영상을 인스타그램 릴스로 올릴 때(`instagram`) 부릅니다. Supabase 기본 JWT 검증을 쓰므로 로그인한 사용자만 부를 수 있습니다.
- 키(`ELEVENLABS_API_KEY`, `PEXELS_API_KEY`)는 함수 Secrets에 넣습니다. 위 '쇼츠 음성·사진 키'를 보세요. `tts`는 키가 없으면 기본 음성을 만듭니다.
- `tts`는 영상 창에서 고른 목소리(`voice`)를 받습니다. 이 기능이 들어간 뒤로는 `tts` 함수를 한 번 다시 배포해 주세요.
- `supabase/functions/` 아래가 바뀌어 main에 푸시되면 GitHub Actions가 세 함수를 자동으로 배포합니다. 저장소 **Settings > Secrets and variables > Actions**에 `SUPABASE_ACCESS_TOKEN`(Supabase 계정의 개인 액세스 토큰)을 넣어 두어야 합니다. Actions 탭에서 손으로 다시 실행할 수도 있습니다.
- 배포 대상 프로젝트 ID는 `.github/workflows/deploy-tts.yml`에 적혀 있습니다. 다른 Supabase 프로젝트를 쓰면 그 값과 `index.html`의 `SUPABASE_URL`, `SUPABASE_ANON_KEY`(publishable 키)를 함께 바꾸세요.

## 테스트

네트워크 없이 몇 초 안에 끝납니다. 네이버 응답 형식이 바뀌어 결과가 0건이 될 때, 코드 쪽 가격 추출이 아직 맞는지 먼저 확인하는 데 씁니다.
표준 라이브러리 `unittest`만 쓰므로 따로 설치할 것은 없습니다(`requirements.txt`의 패키지는 필요).

```bat
python -m unittest discover -s tests -v
```

테스트 속 응답 예시는 코드가 기대하는 구조로 직접 만든 것이라, 실제 네이버 응답이 바뀐 것까지 잡아내지는 못합니다.
실제 응답을 보고 싶으면 `python naver_flights_japan.py --debug-once`로 `data/debug_raw_responses/`에 저장해 비교하세요.

## 문제가 생기면

- **`CERTIFICATE_VERIFY_FAILED`:** 회사망이나 백신이 HTTPS를 가로채는 경우입니다. 명령줄에서는 `--insecure-ssl`을 붙여 실행하세요.
- **429/503이 자주 나거나 연결이 끊김:** `--workers`를 줄이고 `--max-calls`를 낮춰 나눠서 실행하세요.
- **500 Server Error가 이어짐:** 네이버 서버 장애이거나 요청이 많아 잠시 제한된 것입니다. 오류가 5건 연달아 나면 검색이 스스로 5분 쉬고 한 건만 보내 확인한 뒤, 풀렸으면 이어서 진행합니다. 안 풀리면 10분, 20분, 30분씩 더 쉬고, 그래도 안 되면 멈춥니다. 나중에 같은 조건으로 다시 실행하면 못 받은 건부터 이어집니다. 자동 검색이 이렇게 멈춘 날은 쇼츠를 만들지 않습니다.
- **업데이트가 안 됨:** bat 창의 `[업데이트]` 줄을 보세요. 직접 고친 파일이 있으면 `git checkout -- .` 로 되돌린 뒤 다시 실행하면 최신으로 받습니다(고친 내용은 사라집니다).
- **나레이션이 안 나옴:** edge-tts가 막혔을 수 있습니다. PC에서는 윈도우 내장 한국어 음성으로 자동 대체되며, 설정 > 시간 및 언어 > 음성에서 한국어 음성을 설치해 두면 됩니다. ElevenLabs 키를 넣으면 이쪽을 먼저 씁니다.
- **edge-tts가 `TypeError: unhashable type: 'list'`로 실패:** Python 3.9.0의 버그입니다. Python 3.10 이상을 설치하고 그 파이썬에 `py -3.11 -m pip install -r requirements.txt`처럼 패키지를 넣으세요. 실행기가 다음부터 그 파이썬을 골라 씁니다.
