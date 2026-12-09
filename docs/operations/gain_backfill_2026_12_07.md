# GAIN 보고서 백필·월간 자동화 (2026-12-07)

USDA FAS GAIN(Global Agricultural Information Network) Biofuels·Oilseeds 보고서를 2026-07 발행분부터 최신까지 백필하고,
요약·시계열·관점별 불릿·시맨틱 후보를 만든 뒤 월간 자동 수집을 붙인 작업 기록.

## 1. 접근 방법(비밀값 없음)

- GAIN 검색 API는 공개·익명임. 로그인이나 계정이 필요 없음.
- 공개 프런트엔드 번들(`https://gain.fas.usda.gov/main-es2018.js`)에 익명 토큰 요청 형식이 들어 있음. 수집기가 실행할 때마다 정규식으로 읽어 토큰을 받음(`POST https://apps.fas.usda.gov/newgainapi/token`).
- 토큰은 메모리에만 두고 출력·로그·파일에 남기지 않음.
- 검색: `POST /newgainapi/api/Search/GetSearchResults`(토큰 필요). 카테고리 id는 Oilseeds 29, Biofuels 34이고 발행일 구간으로 조회함.
- 다운로드: `GET /newgainapi/api/Report/DownloadReportByFileName?fileName=…`(토큰 불필요).
- 구현: `scripts/fetch_gain_reports.py`.
  - httpx가 없거나 네트워크가 실패하면 `[경고]`를 남기고 종료 코드 0으로 끝남(비치명).
  - 시간 상한을 넘기면 남은 건은 다음 실행으로 넘김.
  - 이미 받은 보고서는 SHA-256·파일명으로 건너뜀(멱등).

## 2. 저장 위치·중복 처리

- 경로: `data/raw/USDA/FAS/GAIN/{Biofuels|Oilseeds}/YYYY/MM/YY.MM_Country_Title.pdf`
- 서버 `/opt/nexus`는 sparse checkout에서 `*.pdf`를 제외하므로, 기존 PDF가 디스크에 없음. 그래서 중복 판정은 커밋된 해시 목록 `data/raw/USDA/FAS/GAIN/gain_pdf_manifest.csv`(경로·sha256·바이트, 2,040행)를 함께 씀.
- 수집 상태(해시 캐시·카탈로그)는 `data/raw/USDA/FAS/GAIN/.fetch_state/`에 두며 git 제외임.

### 수집 건수(발행월 기준)

| 발행월 | Oilseeds | Biofuels | 합계 |
|---|---:|---:|---:|
| 2026-07 | 0 | 0 | 0 |
| 2026-08 | 5 | 0 | 5 |
| 2026-09 | 6 | 2 | 8 |
| 2026-10 | 7 | 3 | 10 |
| 2026-11 | 2 | 2 | 4 |
| 2026-12(~07일) | 2 | 0 | 2 |
| **합계** | **22** | **7** | **29** |

- 검색 결과 40건 중 29건을 새로 받고 11건은 중복으로 건너뜀.
  - 2026-07: 9건 모두 소유자가 이미 보관함. 해시 중복 1건(EU Mandates, 파일명에 "2026"이 붙은 변형)과 파일명 중복 8건.
  - 2026-08 Biofuels Annual 2건(Indonesia·Argentina)은 소유자 파일과 파일명이 같아 건너뜀. 요약·불릿은 만들었음.
- Brazil El Niño 보고서는 카테고리 목록에 두 분류가 함께 있어 Biofuels 폴더에 둠.
- PC와 서버 양쪽에 같은 경로로 저장함. 서버 PDF는 sparse 제외라 git 추적과 무관하게 디스크에만 있음.
- 멱등성 확인: 두 번째 실행 결과는 `검색 40 · 신규 0 · 기수집 40 · 실패 0`임.

## 3. 요약·시계열

- 보고서별 요약 31건(신규 29 + 소유자 보관 2026-08 Biofuels 2): `{분류}/2026/{MM}/Summary/{파일명}.md`
- 색인: `data/processed/unstructured_index_gain.csv`에 31행을 추가함(총 2,121행). 기존 행은 바꾸지 않음.
- 관점별 핵심 불릿(소유자 요청): 9개 월 묶음 `{분류}/2026/{MM}/Summary/_monthly_bullets.md`
  - 보고서 31건, 불릿 150개. 모든 불릿에 관점 표지와 쪽 표기(p.N)가 있음.
  - 관점 표지는 [P1-01 거시·정책]·[P1-02 지정학]·[P1-03 기후]·[P1-04 공급망]·[P1-05 뉴스·심리]·[C-04 문서]이며, 보고서마다 1~3개 관점을 씀.
- 리더: `scripts/ingest_gain_pdf.py --incremental`은 기존 parquet을 유지하고 새 PDF만 덧붙임.
  - 서버 parquet에는 이번에 받은 31건만 있음. 과거분은 색인 CSV가 담당함.
- 시계열: `scripts/build_unstructured_timeseries.py`를 서버에서 실행함. 결과는 2,570행, 지표 20개, 기간 2010-01~2026-12임.
- Codex 요약: `scripts/codex_verifier.py` 요약 프롬프트에 GAIN 전용 "핵심 내용 (관점별)" 절을 추가함.
  - 신규 31건은 nexusPipeline의 `codex_summarize` 단계(1회 12건)가 순차로 처리함.

## 4. 월간 자동화

- 러너 작업 `gain_monthly`(`docker/jobs.py`). 비치명 작업이며 다음 순서로 돌림.
  1. `fetch_gain_reports.py`
  2. `gain_postprocess.py`(신규분 요약과 색인 병합)
  3. `ingest_gain_pdf.py --incremental`
  4. `build_unstructured_timeseries.py`
  5. `codex_prepare.py` → `codex_remote.py` → `codex_review_log.py`(`summarize`)
- n8n 워크플로 `docker/n8n/nexus_gain_monthly.json`
  - id `nexusGainMonthly01`, 이름 "Nexus GAIN 월간 수집"
  - 일정: 매월 1~3일 08:00 KST에 실행되며, 코드 노드가 첫 영업일인지 확인함(1일이 평일이거나, 2·3일이면 월요일일 때).
  - 수동 실행 트리거가 있음.
  - 실패 시 `/alert`로 기록하고, errorWorkflow는 `nexusErrorAlert01`임.
- 다음 정기 실행: **2027-01-01(금) 08:00 KST**
- **대기 중**: 러너 이미지에는 빌드 시점의 `/opt/jobs.py`가 들어 있어, 재빌드 전에는 `gain_monthly`가 등록되지 않음.
  - 재빌드는 GDELT 백필이 끝난 뒤 코디네이터가 함.
  - 재빌드 후 워크플로를 가져와 게시·활성화해야 함. 저장소 파일은 `active: false`임.

## 5. GAIN 카테고리 평가(2026-07-01~12-07 발행분)

| 카테고리 | 건수 | 대두유 관련 | 예시 | 권고 |
|---|---:|---|---|---|
| Oilseeds and Products | 수집 중 | 높음 | 국가별 Update·Annual | 계속 수집 |
| Biofuels | 수집 중 | 높음 | 의무 혼합·SAF 정책 | 계속 수집 |
| Trade Policy Monitoring | 37 | 중간~높음(키워드 11건) | KORUS TRQ·세이프가드, UK 관세 유예, 캐나다 보복관세 | 승인 후 수집 |
| Grain and Feed | 70 | 중간(대두박·사료 수요) | Korea Grain and Feed Update, 태국 사료용 옥수수 관세 인하 | 승인 후 한국·중국·주요 수입국만 |
| Agricultural Situation | 45 | 중간(8건) | 국가별 시황 | 승인 후 한국 관련만 |
| Agriculture in the News | 28 | 낮음~중간(5건) | 중국 관세 유예 | 보류(Trade Policy와 겹침) |
| Trade Policy Incident · WTO Notifications · Policy and Program Announcements | 4 · 15 · 14 | 낮음(2건씩) | 이스라엘 수입 쿼터 | 보류 |
| Livestock · Exporter Guide · Retail Foods · Biotechnology · Biotech Plants & Animals | 48 · 49 · 57 · 34 · 8 | 낮음(0~2건) | Korea Livestock Annual, Korea 바이오텍 표시제 | 제외 |
| Sugar · Cotton · Food Processing Ingredients · FAIRS Country · FAIRS Export Certificate | 17 · 19 · 11 · 18 · 19 | 없음 | — | 제외 |

## 6. Commodities 폴더 계획(계획만, 저장한 것 없음)

- 소유자 승인이 필요하며, 이번 작업에서는 `data/raw/USDA/FAS/GAIN/Commodities/`에 아무것도 저장하지 않음.
- 구조: `GAIN/Commodities/{Category}/YYYY/MM/YY.MM_Country_Title.pdf`(핵심 폴더와 같은 이름 규칙)
- 대상: Trade Policy Monitoring 전체, Grain and Feed와 Agricultural Situation은 한국·중국·주요 대두유 수입국만.
- 중복 방지: 같은 reportId가 이미 Oilseeds·Biofuels에 있으면 Commodities에는 두지 않음(한 보고서는 한 곳에만).
- 색인은 별도 CSV로 관리하고, 검토 전까지 비정형 시계열(UNSTR)에서 뺌.
- 구현: 수집기의 CATEGORIES를 설정이나 플래그로 확장함. 기본값은 지금처럼 2개 카테고리임.

## 7. 시맨틱 반영

상세는 `docs/operations/gain_semantic_extract_2026_12_07.md`에 있음(후보 92행, URL·쪽·반영 여부 포함).

- 근거(evidence) 6건을 `src/semantic/ontology.yaml`의 후보 엣지에 붙임.
  - CE-002: ID2026-0030 p.1, ID2026-0048 p.3
  - CE-014: CH2026-0113 p.16, TU2026-0022 p.3
  - CE-022: IN2026-0047 p.9
  - CE-023: BR2026-0045 p.12
  - 인용문은 원문 쪽 텍스트와 대조함.
- 용어 8건을 `src/semantic/entities.yaml`에 `status: candidate`, owner P1-06으로 추가함(TERM-252~259).
  - TERM-252 인니 B50, TERM-253 말레이 B15, TERM-254 아르헨 Decree 423/2026, TERM-255 EU–US 대두유 무관세 TRQ
  - TERM-256 브라질 ProBioQAV, TERM-257 인니 팜유 수출 일원화(DSI), TERM-258 부산 합의, TERM-259 튀르키예 해바라기 TRQ
- 서버에서 `validate_semantic_layer.py --strict` 통과(용어 259, 엣지 24).
- validated 엣지는 고치지 않았고, 새 엣지는 제안으로만 남김.
- 치명 항목은 없음.

## 8. 남은 공백·주의

- 재빌드와 워크플로 활성화가 아직임(4절).
- 첫 영업일 판정에 한국 공휴일을 반영하지 않음. 1월 1일처럼 공휴일이라도 평일이면 실행됨. 수집 자체는 공휴일과 무관해 문제는 없음.
- 러너가 다른 작업을 돌리는 중이면 409가 나고 실패 알림이 기록됨. 수동 재실행으로 처리하면 됨(멱등).
- Codex 요약 대기열: 31건은 하루 12건씩 처리하므로 약 3일 걸림.
- Post 전망과 USDA 공식치가 다른 경우가 많음. 불릿에는 둘 다 적었고, 시계열 지표는 Post 값을 씀.
- 소유자가 보관한 2026-07 PDF와 2026-08 Biofuels PDF 2건은 git에 추적되지 않음. 이번 커밋에는 그 2건의 요약·불릿만 넣음.
- CE-002 마지막 고리("SBO 대체 수요 감소")는 IN2026-0047 p.9 서술과 방향이 반대로 보이므로 도메인 검토가 필요함.
- validated 엣지(CE-018·019·020) 근거 후보와 엘니뇨 국면 새 엣지 제안 약 30건은 반영하지 않았음. 검증자 검토가 필요함.
