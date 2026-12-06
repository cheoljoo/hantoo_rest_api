# hantoo_rest_api

한국투자증권(한투) REST API를 Python으로 사용하기 위한 프로젝트입니다.

계좌의 보유 종목/매입가/평가손익 등을 조회하고, 보유종목과 관심종목에 대해
캔들차트(OHLCV)를 그릴 수 있는 데이터를 가져옵니다.

## 준비

의존성 관리는 [uv](https://docs.astral.sh/uv/)를 사용합니다.

```bash
uv sync
cp .env.example .env
```

`.env`에 [한투 Open API 포털](https://apiportal.koreainvestment.com)에서 발급받은
앱키/시크릿과 계좌번호를 채워 넣습니다.

- `KIS_ACCOUNT_NO`: 계좌번호 10자리 중 앞 8자리
- `KIS_ACCOUNT_PRODUCT_CD`: 계좌번호 뒤 2자리 (보통 `01`)
- `KIS_IS_VIRTUAL`: 모의투자 계좌면 `true`, 실전투자 계좌면 `false`

관심종목은 `watchlist.yaml`에 종목코드를 등록해서 관리합니다.

### 계좌를 여러 개 쓰는 경우

같은 HTS ID에 딸린 계좌(일반 위탁계좌, 퇴직연금 계좌, ISA 계좌 등)를 여러 개
동시에 조회하려면, `.env`에 `KIS_APP_KEY_2`/`KIS_APP_SECRET_2`/`KIS_ACCOUNT_NO_2`
... 형식으로 계좌를 추가하면 됩니다. **계좌마다 앱을 별도로 신청해서 각자의
앱키/앱시크릿을 받아야 합니다** (실사용 확인: 앱키는 계좌 간에 공유되지 않음).
자세한 예시는 `.env.example`을 참고하세요. 계좌가 2개 이상이면 웹 대시보드에
계좌별 탭이 자동으로 생깁니다.

> **Open API 신청 팁 (한투 고객센터 확인)**: Open API 신청 시 "전체계좌 표시"
> 옵션은 필요 없습니다. 보유 계좌 중 1개를 선택해서 인증하면 그 계좌에 대해
> Open API 이용이 가능합니다 — 즉 `KIS_ACCOUNT_NO`/`KIS_ACCOUNT_PRODUCT_CD`는
> 신청 시 인증한 그 계좌 하나로 고정되며, 여러 계좌를 한 앱키로 동시에 조회할
> 수 있는 것은 아닙니다. 다른 계좌(예: 일반 위탁계좌와 퇴직연금 계좌를 모두
> 조회하고 싶은 경우)를 쓰려면 각각 별도로 인증해야 하는 것으로 보입니다.

## 실행

```bash
uv run hantoo-rest-api
```

계좌 보유 종목/평가손익, 계좌 요약, 관심종목 목록, 그리고 보유종목+관심종목에 대한
최근 일봉 데이터를 출력합니다.

## 웹 대시보드

`web/app.py`(Streamlit)에서 계좌/시장 데이터를 한 화면에 모아 보여줍니다.

```bash
cd web
uv run streamlit run app.py
```

비밀번호는 `web/.streamlit/secrets.toml`(git에는 커밋되지 않음, 최초 실행 시
기본값으로 자동 생성)에서 관리합니다. 계좌를 여러 개 등록했으면 계좌별 탭으로,
1개면 탭 없이 바로 "보유 종목 / 투자 스타일 진단 / 예수금(D·D+1·D+2) / 수동
매매기록"을 보여주고, 시장 동향·캔들차트는 계좌와 무관한 공용 섹션입니다.

## 모듈 구성

- `config.py`: `.env` 기반 설정 로딩, 계좌 1개 또는 여러 개 지원 (`KisConfig`, `load_config`, `load_configs`)
- `auth.py`: 접근토큰(access token) 발급 및 파일 캐싱 (`get_access_token`)
- `account.py`: 계좌 잔고 조회 (`get_account_balance`) — 보유 종목별 매입가/평가금액/평가손익
- `account_activity.py`: 매매 체결내역/예수금 조회 및 매매빈도·분산도 진단
  (`get_recent_executions`, `get_pension_deposit`, `investment_style_signal`)
- `manual_transactions.py`: KIS API가 체결내역을 제공하지 않는 계좌를 위한
  수동 매매 기록 관리 (`transactions.yaml`)
- `watchlist.py`: `watchlist.yaml` 관심종목 로딩 (`load_watchlist`)
- `price.py`: 종목별 기간별 캔들(OHLCV) 조회 (`get_daily_candles`, `get_candles_for_codes`)
- `market.py`: 코스피/코스닥 지수, 외국인/기관 매매동향, 미국 3대 지수 쏠림 신호
- `global_indices.py`: 주변국 8개국 지수 조회 (yfinance 기반 보조 데이터 소스)
- `macro_checklist.py`: 금리/글로벌쏠림/부실IPO 삼박자 약세장 체크리스트

## 구현하면서 겪은 문제들 (트러블슈팅)

- **계좌 유형에 따라 체결내역 API 지원 범위가 다름**: 실제 계좌(퇴직연금 DC형,
  계좌상품코드 "55")로 테스트해보니, 일반 계좌용 체결내역 API
  (`inquire-daily-ccld`)는 `APBK1744`("퇴직연금계좌는 해당 서비스가 불가합니다")
  오류를 낸다. 퇴직연금 전용 API(`pension/inquire-daily-ccld`)로 바꿔도
  `CCLD_NCCS_DVSN`을 체결/미체결/전체 어느 값으로 바꿔도 항상 빈 배열만 온다.
  실현손익 조회, 체결기준잔고 조회까지 추가로 테스트했지만 전부 과거 매매
  이력을 주지 않았다 — **(이후 정정: 위 결론은 틀렸다. `inquire-daily-ccld`를 3개월 이전 조회용
  tr_id `CTSC9215R`로 호출하면 DC 계좌도 체결 이력을 준다 — 최근 일자도 포함하고
  조회기간은 1년 이내라 창을 나눠 거슬러 올라간다. `get_full_executions` 참고. 아래는 당시
  기록이다.)** DC형 퇴직연금 계좌는 일반 체결내역 tr_id로는 과거 매매 이력을
  복원할 수 없다는 결론을 내렸다 (자세한 내용은
  `account_activity.py` 모듈 docstring 참고). 이 때문에
  "매매 0건"을 그대로 "장기 보유"로 표시하면 실제로는 매매가 있었는데도
  잘못된 진단을 내리게 되어, `data_reliable` 플래그로 이 둘을 구분했다.
- **KIS 문서와 실제 동작이 다른 경우가 있음**: `pension/inquire-deposit`은
  공식 문서에 "55번 계좌(DC가입자계좌)는 이용 불가"라고 적혀 있지만, 실제로는
  정상 응답을 반환했다. 반대로 다른 퇴직연금 API들은 문서에 경고가 없어도
  실제로는 빈 값만 왔다. **계좌 유형별 API 가용 여부는 문서만으로 판단하지
  말고 실측(직접 호출)으로 확인해야 한다.**
- **해외지수 API의 "조용한 실패"**: `/uapi/overseas-price/v1/quotations/inquire-daily-chartprice`
  (해외지수 일별시세)는 다우30/나스닥100/S&P500 구성종목이 아닌 지수 코드
  (니케이/항셍/유럽/인도 등)를 넣어도 `rt_cd="0"`(성공)을 반환하면서 필드가
  전부 0인 빈 값을 준다. 에러가 아니라서 여러 종목코드로 직접 호출해보기
  전까지는 문서만으로 알아채기 어려웠다. 그래서 미국 외 국가 지수는 KIS API
  대신 yfinance(`global_indices.py`)로 조회하도록 우회했다.
- **KIS 서버의 간헐적 5xx / 초당거래건수초과**: 실제 운영 중 캔들 조회, 지수
  조회, 예수금 조회 등 여러 API에서 간헐적으로 500 Internal Server Error나
  "초당 거래건수를 초과하였습니다" 오류가 발생하는 것을 확인했다. 모든 조회
  함수에 재시도(최대 2~3회, 선형 백오프) 로직을 추가했고, 웹 대시보드에서는
  섹션별로 `try/except`를 둬 한 API 실패가 전체 페이지를 죽이지 않도록 했다.
- **문자열 매칭으로 신호를 판단할 때의 함정**: 초기 구현에서
  `"쏠림" in concentration_signal(...)`처럼 부분 문자열로 신호를 검사했더니,
  "고른 흐름 (지수 간 **쏠림** 없음)"이라는 정상 상태 문구에도 "쏠림"이
  포함되어 있어 오탐(false positive)이 발생했다. 신호 문자열은 반드시
  "쏠림 심화"처럼 구체적인 트리거 문구로 매칭해야 한다(`macro_checklist.py`
  참고).
- **`.gitignore` 패턴이 하위 디렉토리에서 안 먹히는 함정**: 슬래시가 포함된
  gitignore 패턴(`.streamlit/secrets.toml`)은 그 파일이 있는 디렉토리 기준으로
  앵커링되어, `web/.streamlit/secrets.toml`처럼 하위 디렉토리의 파일을
  매칭하지 못한다. `**/.streamlit/secrets.toml`로 바꿔야 모든 깊이에서
  매칭된다. 커밋 전에 `git add -n <path>`로 실제 스테이징될 파일을 dry-run
  확인하는 습관이 이 실수(민감 파일 커밋)를 막아준다.
- **uv workspace에서 앱과 라이브러리를 함께 관리할 때**: `web/`을
  `uv init --app`으로 만들면 루트 `pyproject.toml`에
  `[tool.uv.workspace] members = ["web"]`가 추가되고, `web/pyproject.toml`의
  `[tool.uv.sources]`에서 `hantoo-rest-api = { workspace = true }`로 루트
  라이브러리를 그대로 의존성으로 쓸 수 있다. 다만 workspace는 venv를 루트에
  하나만 두므로, 루트에서 `uv run`만 하면 `web/`의 의존성(streamlit 등)이
  설치되지 않는다 — `uv sync --package hantoo-web`으로 해당 멤버의 의존성까지
  같은 venv에 동기화해야 한다.
- **다중 계좌 지원 시 토큰 캐시 충돌 버그**: 계좌를 여러 개(서로 다른 앱키) 쓰게
  되면서, 기존에 `base_url`(실전/모의 구분)만으로 토큰을 캐시하던 로직이
  버그로 드러났다 — 같은 실전투자 서버를 쓰는 두 계좌가 서로의 토큰을 캐시
  파일에서 덮어써 **엉뚱한 계좌 자격증명으로 API를 호출할 뻔했다**. 캐시 키에
  `app_key`까지 포함하도록 고쳤다(`auth.py`의 `_cache_key`). 계좌/자격증명이
  여러 개로 늘어날 걸 처음부터 고려하지 않으면 이런 종류의 "키가 충분히
  구체적이지 않은" 캐싱 버그가 생기기 쉽다.
- **Streamlit 다중 탭에서 위젯/차트 ID 충돌**: 계좌별 `st.tabs` 안에서 각
  탭이 동일한 매개변수로 `st.plotly_chart`/`st.dataframe`을 그리면(예:
  두 계좌 모두 매매 기록이 없어 내용이 완전히 같은 경우) Streamlit이
  자동 생성하는 element ID가 겹쳐 `StreamlitDuplicateElementId` 예외가
  난다. 반복 렌더링되는 컴포넌트에는 `key=f"...{cfg.account_no}"`처럼
  계좌 식별자를 포함한 고유 key를 명시적으로 줘야 한다.
- **같은 계좌 요약 API라도 계좌 유형에 따라 일부 필드만 0으로 나올 수 있음**:
  일반 잔고조회(`inquire-balance`)의 예수금 관련 필드는 일반 위탁계좌에서는
  D(`dnca_tot_amt`)/D+1(`nxdy_excc_amt`)/D+2(`prvs_rcdl_excc_amt`)/
  CMA(`cma_evlu_amt`) 모두 정상 값을 주지만, 퇴직연금(DC형) 계좌에서는 실제
  현금(48,611원 확인)이 있는데도 D/D+1/CMA만 0이었다 — **D+2는 0이 아니라
  매매 결제 예정 금액을 정상적으로 보여줬다.** 즉 "이 API가 이 계좌 유형을
  아예 지원 안 한다"가 아니라 "현금 잔고만 못 보고 결제 예정 금액은 본다"는
  더 미묘한 부분 지원 상태였다 — 필드 몇 개가 0이라고 전체를 뭉뚱그려
  "미지원"으로 결론 내리지 말고 필드별로 따로 검증해야 한다. 이 계좌 유형은
  현금 잔고를 퇴직연금 전용 예수금조회 API(`get_pension_deposit`)로 별도
  조회해 "현금성 자산"으로, D/D+1/D+2는 일반 API 값을 그대로 보여주는 것으로
  최종 결론지었다(둘을 합산하지 않음).

## 한투 REST API로 안 되는 것들 (계좌 유형별)

실제 테스트로 확인한 내용과, 문서/예제 코드만으로 추정한 내용을 구분해서 정리합니다.

### A. 계좌 유형과 무관하게 API 자체가 지원하지 않는 것 (확인됨)

| 항목 | 내용 |
|---|---|
| 입출금 이력(원장) 조회 | 언제 얼마가 들어오고 나갔는지의 히스토리 API가 없음. "현재 잔액 스냅샷"만 조회 가능 |
| 미국 3대 지수 외 해외지수 | 니케이/항셍/유럽(DAX·FTSE·CAC)/인도/대만 등은 해외지수 일별시세 API가 성공 응답이면서 빈 값만 반환 (다우/나스닥/S&P500 구성종목만 지원) → 이 프로젝트는 yfinance로 우회 |
| 거시경제 지표 | 미국 국채금리, 대형 IPO 신주발행비율, 국내 신용융자 금리 추이 등은 KIS API에 없음 |

### B. 퇴직연금(DC형, 계좌상품코드 "55") 계좌라서 안 되는 것 (확인됨)

| 항목 | 내용 |
|---|---|
| 매수/매도 주문 실행 | 퇴직연금 전용 주문 API 자체가 KIS 공식 저장소에 없음 — "매수가능조회"(`pension/inquire-psbl-order`)만 있고 그마저 문서에 "55번 계좌는 이용 불가"로 명시됨. **DC형 퇴직연금은 API 매매가 원천적으로 불가능**한 것으로 판단됨 (증권사 앱/PB를 통한 운용지시만 가능한 구조로 보임) |
| 체결내역(매매이력) 조회 | 일반 계좌용 API는 `APBK1744` 오류로 거부, 퇴직연금 전용 API로 바꿔도 항상 빈 배열 (실제 매매가 있었어도) |
| 실현손익 조회 | 값이 전부 0으로 나옴 (사실상 미지원) |
| 입출금 이력 | A 항목과 동일하게 원장 조회는 없음. 예수금 "현재 잔액" 스냅샷은 예외적으로 가능(문서는 "55번 계좌 불가"라 적혀 있지만 실측 결과 정상 동작) |
| 일반 잔고조회의 현금(예수금) 인식 | `inquire-balance`의 D(`dnca_tot_amt`)/D+1(`nxdy_excc_amt`)/CMA(`cma_evlu_amt`)는 이 계좌의 현금을 아예 인식 못 해 0으로 나옴(실제 현금이 있어도). 다만 D+2(`prvs_rcdl_excc_amt`, 매매 결제 예정 금액)는 정상 값을 줌 — 현금 자체는 퇴직연금 전용 예수금조회 API(`get_pension_deposit`)로 별도 조회해야 함 |

### C. ISA / 일반 위탁계좌 — 미검증

실제 ISA 계좌로 테스트해본 적이 없어 단정할 수 없지만, KIS 공식 저장소의
`order_cash`(매수/매도 주문), `inquire-daily-ccld`(체결내역) 예제는 계좌상품코드
"01"(일반 위탁계좌) 기준으로 작성돼 있고 퇴직연금 API처럼 "특정 계좌유형은
이용 불가" 같은 배제 문구가 없다. ISA는 세제혜택이 붙은 "래퍼" 계좌로 퇴직연금
(DC)처럼 완전히 별도 상품 체계가 아니라 일반 위탁계좌와 유사한 구조라서, 매수/매도
주문과 체결내역 조회가 정상 동작할 가능성이 높다고 추정하지만 확답은 실제 ISA
계좌로 호출해봐야 한다.

일반 위탁계좌의 매수/매도 주문 API(`order_cash` 등) 자체는 KIS가 공식 제공하지만,
**이 프로젝트는 사용자 요청에 따라 읽기 전용(조회)으로만 구현**했으며 주문 실행
기능은 의도적으로 만들지 않았다.

## 나중에 고려해야 할 것

- **수동 매매 기록(`transactions.yaml`)의 신뢰성**: 사람이 직접 입력하므로
  누락/오타 위험이 있다. 장기적으로는 KIS HTS/MTS 앱에서 CSV로 내보낸
  거래내역을 파싱해 `transactions.yaml`을 자동 생성하는 스크립트를 만들면
  정확도를 높일 수 있다.
- **금리/신용융자 데이터 자동화**: 현재 "부실 대형 IPO" 신호는 자동화하지
  못했고(자동 조회 가능한 공개 데이터 소스를 아직 찾지 못함), 국내 신용거래
  융자(B2) 금리 신호도 구현하지 못했다. 필요하면 관련 공개 데이터 API를
  더 조사해볼 것.
- **주변국 지수의 실시간성**: `global_indices.py`는 yfinance의 일별 종가
  기준이라 장중 실시간 등락률과는 다를 수 있다. 실시간성이 중요해지면
  KIS의 해외주식 시세 API(개별 종목 단위)로 대체 지수를 근사하거나, 유료
  실시간 데이터 소스 도입을 검토할 것.
- **`macro_checklist.py`의 임계값들**: 저빈도(월 4회 이하)/분산(HHI 0.35
  이하)/주변국 하락 비율(40%/70%) 등은 모두 통계적으로 검증된 값이 아니라
  실용적인 경험적 기준이다. 실제 시장 데이터가 더 쌓이면 백테스트로 재검토할 것.
- **API 재시도 로직의 락 없는 동시성**: `auth.py`의 토큰 캐시는 여러 프로세스가
  동시에 캐시 만료 시점에 재발급을 시도하면 레이스 컨디션이 생길 수 있다.
  지금까지는 문제된 적 없지만, 다중 프로세스/워커 환경으로 확장하면 파일 락
  도입을 고려할 것.
- **테스트 자동화**: 현재는 `streamlit.testing.v1.AppTest`로 수동 회귀
  테스트만 하고 있다. pytest 기반 자동화된 테스트 스위트(특히 API 응답
  파싱 로직에 대한 단위 테스트, mock 기반)를 추가하면 리팩터링 안정성이
  높아질 것이다.

License: Apache License 2.0

## 예수금 스냅샷 (입출금/배당 추정)

한투 Open API에는 입출금·배당·이자 내역 API가 없어서, 매일 23:50 cron(`uv run hantoo-snapshot`)이
계좌별 현금을 `deposit_snapshots.csv`(git 제외)에 기록한다. 연속한 두 스냅샷의 현금 변화에서 그 구간의
체결 순액(매도-매수)을 뺀 값이 입출금·배당·이자 추정이며 웹의 각 계좌 탭에 표시된다
(`deposit_snapshots.py`). 기록을 시작한 날 이전의 입출금은 알 수 없다.

## 채권 · 펀드
- 채권: 위탁계좌/ISA 탭에 "🧾 채권 보유 (매수 내역)"이 표시된다 (`bond.py`, 채권 잔고 API CTSC8407R). 현재 보유 중인 매수 로트만 조회되며 상환·매도분과 평가손익은 API가 주지 않는다.
- 펀드: KIS Open API에 펀드 잔고 API가 없어 `funds.yaml`(git 제외, 형식은 `funds.yaml.example`)에 직접 적으면 해당 계좌 탭에 표시된다.

## 토스증권 · 구글시트 연동
- 토스증권: `.env`의 `TOSS_ID`/`TOSS_SECRET`(+선택 `TOSS_ACCOUNT_LABEL`)으로 Open API(`toss.py`)에서 보유 종목, 체결(주문) 내역, 매수가능 현금을 읽어 "토스증권" 탭에 표시한다. 조회(GET)만 사용하며 주문 API는 호출하지 않는다. 토스 채권/미국국채 상품은 API에 없다.
- 구글시트: `GSHEET_ID`(+`GSHEET_NAME`, 기본 ALL)로 시트의 보유 행을 읽어 API로 안 보이는 자산(미래에셋/SBi/토스 채권/DC 보험·TDF)과 시트↔API 대조표를 "📑 구글시트 연동"에 표시한다. `GSHEET_SA_FILE`(서비스 계정 JSON 경로, 시트를 뷰어로 공유)을 채우면 비공개 시트를 읽고, 비우면 "링크 공유" 시트를 CSV로 읽는다. 읽기 전용이다.
- 구글 OAuth: `client_secret*.json`(데스크톱 클라이언트)을 레포 루트나 `GSHEET_OAUTH_CLIENT` 경로에 두고 `uv run hantoo-gsheet-auth url` → 브라우저 승인 → `uv run hantoo-gsheet-auth code "<리다이렉트 주소>"`로 토큰 발급. 기본 권한은 읽기+쓰기이고 `--readonly`로 읽기 전용 발급.

## 일일 리포트 (모드 2)

PSNCS의 최신 DB·장부 파일을 이 PC로 받으려면 Claude Code에서 `/psncs`(`.claude/skills/psncs`)를 쓴다. 내부적으로
`bash scripts/psncs_pull.sh`(.env의 `PSNCS_*`로 접속, .env가 없으면 에러)가 `data/reports.db` 등을 복사한다.

"계좌 통계"의 "총자산이 줄어든/늘어난 이유"는 직전 리포트와 비교해 변동을 시세·환율·수량 증감·현금·계좌
조회 실패 등으로 나누고 계좌별·항목별로 보여 준다(`daily_diff.py`). 터미널에서는
`uv run python -m hantoo_rest_api.daily_diff [YYYY-MM-DD]`.

웹에 접속해 비밀번호를 입력하면 "1️⃣ 실시간" / "2️⃣ 일일 리포트" 중 하나를 고른다.
모드 2는 매일 02:00 cron(`uv run hantoo-daily`)이 `data/reports.db`(SQLite, git 제외)에
저장한 결과를 날짜별로 보여 준다.

- 수집: 모든 계좌(한투·키움·토스·미래에셋 수동) + 지표 66개(Yahoo Finance, FRED, 한국은행 ECOS;
  `src/hantoo_rest_api/indicators.py`). 지표마다 거시 분류(성장/물가/금리/신용·위험/유동성/환율·달러/원자재/주식시장)가 붙는다.
- 분석: 통계는 코드로 계산하고, 매크로 사이클 위치(6단계)·뉴스·조언은 `claude -p`(실패 시 `agy -p`)로 생성한다.
- 필요 키: `.env`의 `FRED_API_KEY`, `ECOS_API_KEY`. 수동 실행: `uv run hantoo-daily [--no-ai] [--date YYYY-MM-DD]`.
