# Perplexity 수집 데이터의 현재 원천 정리 — 2026-12-11

- 기준: Perplexity 제거 커밋 04a0e07(부모 2ef5fe6)의 삭제 경로를 데이터 유형별로 나열하고, 현재 코드·서버 실측으로 대체 원천을 대조함
- 실측: 2026-12-11 서버 runner 컨테이너의 `data/raw/*.parquet`, `data/processed/unstructured_daily_signals.csv`, `reports/market/`
- 일정: n8n 워크플로 cron(Asia/Seoul). 서버에서 활성 확인된 워크플로는 Nexus Pipeline(매일 05:35), 일별 시장 인텔리전스(매일 05:00), 주간 정비(일 09:00), GAIN 월간(매월 1~3일 08:00), 실패 알림임

## 요약

서버 runner에는 `PERPLEXITY_API_KEY`가 등록돼 있지 않았음(실측 unset). 그 결과 Perplexity 경로는 제거 전부터 결과를 내지 못하고 있었음.
마지막 Perplexity 행은 2026-09-29임. `unstructured_daily_signals.csv` 기준으로 PolicyProxy 144행, GeoEventProxy 148행, Hormuz 39행, GPR 9행은 2026-09-29가 마지막이고, BalticExchange 2행은 2026-09-16이 마지막임. GitHub Actions가 정지된 날과 같음.
2026-11-01 이후 Perplexity 출처 행 수는 CSV 0행이고, `data/raw` 13개 계열 parquet(계열별 최근 15~18개 파일 보존분)도 0행임. 이번 제거로 운영 데이터가 줄어든 것은 없고, 이미 비어 있던 경로를 정리한 것임.
대체 상태는 30종 중 대체됨 9종, 일부 대체 12종, 무료 대체 없음 9종임. 무료 대체 없음은 **현재 파이프라인에 무료 대체 경로가 없다는 뜻**임. 제안 열에 무료 원천이 있으면 구현할 수 있음.

## 데이터 유형별 대조표

| # | 데이터 유형 | 이전(Perplexity 지표 코드) | 현재 원천(이름·URL) | 수집 방식(방식, 커넥터 파일, 일정) | 최신성(실측 최신 일자) | 상태 | 제안 무료 대체 |
|---|---|---|---|---|---|---|---|
| 1 | 실시간 지정학 위험 수치 | `GPR_REALTIME` (gpr_connector `_fetch_gpr_realtime`) | Caldara–Iacoviello 일별 GPR `GPR_DAILY` — matteoiacoviello.com/gpr_files/data_gpr_daily_recent.xls | 파일(xls 다운로드), `src/pipeline/connectors/gpr_connector.py`, collect_free(Nexus Pipeline 매일 05:35) | 2026-12-07 (geopolitical_indices_20261211.parquet) | 대체됨 | — |
| 2 | 정성 지정학 등급(HIGH/MEDIUM/LOW) | `GPR_QUALITATIVE` | 같은 원천 `GPR_DAILY` + 월별 `GPR` | 파일, gpr_connector.py, 매일 05:35 | GPR_DAILY 2026-12-07, GPR 2026-11-01 (geopolitical_indices_20261211.parquet) | 대체됨 | — |
| 3 | 호르무즈 위협 수준 | `HORMUZ_THREAT_LEVEL` | ① AISstream 해협 탱커 수 `AIS_HORMUZ_TANKERS_UNIQUE` — stream.aisstream.io ② IMF PortWatch `PW_HORMUZ_*` — services9.arcgis.com Daily_Chokepoints_Data ③ 해사 경보 보도 건수 `MARALERT_HORMUZ_COUNT`(UKMTO·JMIC·MARAD, Google News RSS 경유) ④ ACLED 걸프 주간 사건 수 | ① 웹소켓 상시(`ais_listener.py`, compose 서비스 ais-listener) ② API(ArcGIS, `portwatch_connector.py`) ③ RSS(`maritime_alerts_connector.py`) ④ 파일(`acled_connector.py`). ②③④는 collect_free 매일 05:35 | ① 2026-12-10 (ais_strait_risk_20261210.parquet) ② 2026-12-06 (portwatch_chokepoints_20261211.parquet, 주간 갱신·4~7일 지연) ③ 2026-12-09 (maritime_alerts_20261211.parquet) ④ 2026-11-28 (acled_20261209.parquet) | 일부 대체(수치 프록시는 있으나 단일 위협 등급 산출 없음) | UKMTO·JMIC 경보는 ③으로 이미 수집 중임(ukmto.org 직접 수집은 403 차단) |
| 4 | 해상 전쟁보험료 배수(호르무즈 AWRP, 에이전트 수시 질의의 흑해·파나마·말라카 포함) | `HORMUZ_AWRP_MULTIPLIER` | 없음 | — | 해당 없음(마지막 Perplexity 행 2026-09-20) | 무료 대체 없음 | JWC Listed Areas(Lloyd's Market Association, lmalloyds.com 내 Joint War Committee 페이지 — 세부 경로 확인 필요). 보험료가 아니라 지정 여부만 제공함. 커넥터 없음. 무료 요율 원천은 없음 |
| 5 | 수에즈·홍해 위험 | `SUEZ_RED_SEA_RISK` | ① PortWatch `PW_SUEZ_*`·`PW_BAB_EL_MANDEB_*`·`PW_CAPE_GOOD_HOPE_*` ② AISstream `AIS_SUEZ_*`·`AIS_BAB_EL_MANDEB_*` ③ `MARALERT_RED_SEA_COUNT` ④ ACLED RED_SEA·MARITIME_N_INDIAN_OCEAN | 3번과 같은 커넥터·일정 | ① 2026-12-06 ② 2026-12-10 ③ 2026-12-09 ④ 2026-11-28 (파일은 3번과 같음) | 대체됨(통항 실측으로 오히려 정량화) | — |
| 6 | 우크라이나 곡물 회랑 | `UKRAINE_GRAIN_CORRIDOR` | ① ACLED BLACK_SEA·MARITIME_BLACK_SEA ② 해사 경보 BLACK_SEA 키워드 ③ RSS `RSS_UKRAGRO`(ukragroconsult.com/en/feed/) ④ Codex 일별 시장 보고서(웹 검색) | ① 파일, acled_connector.py, 매일 05:35 ② RSS, maritime_alerts_connector.py ③ RSS, `scripts/daily_unstructured_digest.py`(digest, 05:00·05:35) ④ LLM 웹 검색, `scripts/codex_verifier.py market`(codex_market, 매일 05:00) | ① 2026-11-28 ② 12월 BLACK_SEA 건수 0 (maritime_alerts_20261211.parquet) ③ CSV에 보관 행 없음 ④ 2026-12-11 보고서 | 일부 대체 | PortWatch 보스포루스 해협 — 같은 데이터셋에 있음(포트 ID 확인 필요). 현재 커넥터의 CHOKEPOINTS 목록에 없음 |
| 7 | 미·중 관세 상태 | `US_CHINA_TARIFF_STATUS` | ① RSS `RSS_REUTERS_COMMODITIES`·`RSS_AP_COMMODITIES` ② Codex 일별 시장 보고서 | ① RSS(Google News→GDELT DOC→Bing 순 채널), daily_unstructured_digest.py, 매일 05:00·05:35 ② LLM 웹 검색, codex_verifier.py market, 매일 05:00 | ① 2026-12-04, 2026-12-02 (unstructured_daily_signals.csv) ② 최근 5건(12-07~12-11) 중 'tariff' 언급 0건 | 일부 대체 | Federal Register API(federalregister.gov/api/v1, 키 불필요) — USTR·상무부 관세 공고. 커넥터 없음 |
| 8 | 브라질 수확 진척률 | `BRAZIL_HARVEST_PROGRESS` | 정형 원천 없음(RSS·Codex 보고서에서 서술 수준 언급만 있음) | RSS·LLM 웹 검색(7번과 같음) | Codex 보고서 최근 5건 중 'CONAB' 언급 2건 | 무료 대체 없음 | CONAB Progresso de Safra 주간(conab.gov.br — 세부 경로 확인 필요). 커넥터 없음 |
| 9 | 아르헨티나 수출세 | `ARG_EXPORT_TAX_NEWS` | ① USDA FAS GAIN 보고서(Oilseeds and Products) — gain.fas.usda.gov ② GDELT DOC 질의 'argentina export tax soybean'(`GDELT_EVENT_SCORE`) ③ RSS ④ Codex 일별 시장 보고서 | ① API+PDF, `scripts/fetch_gain_reports.py`(gain_monthly, 매월 1~3일 08:00) ② API, `geointel_connector.py`, 매일 05:35 ③ RSS ④ LLM 웹 검색 | ① 2026-12-01 (gain_historical / unstructured_signals_historical.parquet) ② 2026-11-25 이후 정체(GDELT가 서버 주소 요청 제한) ④ 최근 5건 중 'argentin' 언급 4건 | 일부 대체 | Boletín Oficial(boletinoficial.gob.ar, 수출세 시행령 게재). 커넥터 없음 |
| 10 | 인도 식용유 수입관세 | `INDIA_DUTY_NEWS` | ① GAIN 인도 보고서 ② GDELT 질의 'india palm oil import duty' ③ RSS ④ Codex 일별 시장 보고서 | 9번과 같음 | ① 2026-12-01 ② 2026-11-25 이후 정체 ④ 최근 5건 중 'india' 언급 0건 | 일부 대체 | CBIC 관세 고시(cbic.gov.in). 커넥터 없음 |
| 11 | 바이오디젤 의무 혼합 | `BIODIESEL_MANDATE_NEWS` | ① GAIN Biofuels 보고서 ② GDELT 질의 'biodiesel mandate policy' ③ RSS(OFI 등) ④ Codex 일별 시장 보고서(인니·브라질 의무 명시 질의) | 9번과 같음 | ① 2026-12-01 ② 2026-11-25 이후 정체 ③ `RSS_OFI_MAGAZINE` 보관 행 없음 ④ 2026-12-11 보고서에 'B50' 언급 | 일부 대체 | 인도네시아 에너지광물자원부 ESDM(esdm.go.id), 브라질 ANP(gov.br/anp). 커넥터 없음 |
| 12 | WASDE 컨센서스·서프라이즈 점수 | `WASDE_CONSENSUS_SCORE` | 컨센서스 원천 없음. 발표치만 USDA FAS PSD(apps.fas.usda.gov/OpenData)로 수집 | API, `wasde_connector.py`, 매일 05:35 | PSD 최신 기준월 2026-10-01 (crop_data_20261211.parquet) | 무료 대체 없음 | 무료 사전 컨센서스 원천 없음(Reuters·Bloomberg 사전 조사는 유료). 대안은 PSD 전월 대비 변화로 자체 서프라이즈를 계산하는 방식임(기존 데이터로 가능, 미구현) |
| 13 | 미국 바이오연료 정책(RFS·SRE·45Z·D4 RIN) | `US_BIOFUEL_POLICY_NEWS` | ① RSS `RSS_FARMDOC_DAILY`(farmdocdaily.illinois.edu/feed) ② Codex 일별 시장 보고서 | ① RSS, daily_unstructured_digest.py ② LLM 웹 검색, codex_verifier.py market | ① 2026-12-09 (unstructured_daily_signals.csv) ② 2026-12-11 보고서('RFS' 14회·'45Z' 3회 언급) | 일부 대체(서술은 있고 D4 RIN 수치는 없음) | EPA RIN 생성량 월간 공개 데이터(epa.gov 'RINs Generated Transactions'), Federal Register API(RFS 규칙). 커넥터 없음. RIN 가격의 무료 원천은 없음 |
| 14 | 미·이란 분쟁 상태 | `US_IRAN_CONFLICT_STATUS` | ① RSS `RSS_AP_GEO`(apnews.com/hub/iran)·`RSS_REUTERS_GEO`(reuters.com/world/middle-east/) ② `MARALERT_HORMUZ_COUNT` ③ ACLED GULF | ① RSS, digest(05:00·05:35) ②③ collect_free 05:35 | ① 2026-12-10, 2026-12-05 ② 2026-12-09 ③ 2026-11-28 | 일부 대체(기사 서술 수준, 등급 산출 없음) | — |
| 15 | 러시아–EU 관계 상태 | `RUSSIA_EU_RELATIONS_STATUS` | ① `RSS_AP_GEO`(키워드 russia) ② ACLED BLACK_SEA | ① RSS ② 파일 | ① 2026-12-10 ② 2026-11-28 | 일부 대체 | EU Sanctions Map(sanctionsmap.eu). 커넥터 없음 |
| 16 | 식물성유 탱커 운임 지수 | `BCAA` | 없음 | — | 해당 없음(마지막 Perplexity 행 2026-09-16) | 무료 대체 없음 | 무료 원천 없음(Baltic Exchange·ICE 구독 전용). 보조 프록시로 USDA AgTransport 벙커유 `AGT_BUNKER_VLSFO`(2026-12-09)와 브라질→상하이 대두 해상운임(분기)이 이미 저장 전용으로 수집 중임(`agtransport_connector.py`) |
| 17 | 케미컬 탱커 지수(BCAA 대리) | `BCTI` | 없음 | — | 해당 없음 | 무료 대체 없음 | 16번과 같음 |
| 18 | Baltic 키워드 근처 추출값 | `BCTI_PROXY` | 없음(원래 해석 주의 등급의 추출값) | — | 해당 없음 | 무료 대체 없음 | 16번과 같음. 재도입은 권하지 않음 |
| 19 | 건화물 운임 BDI(구 문서의 'BDI 대안: Perplexity') | (지표 코드 없음 — commodity_connector 주석·에이전트 수시 질의) | Trading Economics REST → stooq → 저장소 TE xlsx 사본 3단 폴백 `BDI` | API·파일, `shipping_connector.py`, 매일 05:35. 서버는 `TE_API_ENABLED` 미설정 | 2026-11-19 (shipping_indices_20261211.parquet) — 22일 정체 | 대체됨(최신성 정체) | BDI는 건화물 지수라 대두유 탱커 운임과의 관련성은 낮음 |
| 20 | 해협 탱커 수·위험 폴백(AISstream 키 없을 때) | `AIS_{HORMUZ,MALACCA,PANAMA}_TANKER_COUNT`·`AIS_*_RISK` (`_fetch_strait_via_perplexity`) | AISstream 상시 수신 6개 해협 `AIS_*_TANKERS_UNIQUE`·`_VESSELS_ALL`·`_POSITION_MSGS` + PortWatch 11개 해협 | 웹소켓 상시(ais_listener.py, 서버 키 SET) + API(portwatch_connector.py, 매일 05:35) | AIS 2026-12-10, PortWatch 2026-12-06 | 대체됨 | 다이제스트 '해협 탱커' 레지스트리가 구 코드(`AIS_*_TANKER_COUNT`)를 보고 있어 신규 코드가 다이제스트에 나오지 않음(daily_unstructured_digest.py 46행) |
| 21 | 산지 작황 등급(% Good+Excellent) | `CROP_CONDITION_*` (production_connector `fetch_perplexity_production_regions`) | 없음(Open-Meteo·NASA POWER 산지 기상만 있고 작황 등급은 없음) | — | 해당 없음(보관 행 없음) | 무료 대체 없음 | USDA NASS QuickStats CONDITION·PROGRESS 주간(quickstats.nass.usda.gov/api) — 서버 키 SET, 기존 `fetch_usda_nass_soybeans`에 질의만 추가하면 됨. 남미는 CONAB, Bolsa de Cereales PAS 주간(bolsadecereales.com) |
| 22 | 산지 생산량 추정 | `PROD_ESTIMATE_*` | ① USDA NASS 연간 생산(주·전국) ② USDA PSD 국가별 생산 ③ FAOSTAT ④ INDEC(아르헨) | API, `production_connector.py`·`wasde_connector.py`, 매일 05:35 | ① 2026-10-01(2026 작물연도, production_data_20261211.parquet) ② 2026-10-01 ③④ 최근 파일에 행 없음(확인 필요) | 대체됨 | — |
| 23 | 뉴스 심리·시장 서술(에이전트 세션 시작 시 실시간 질의) | 코드 없음(`LLMRouter REAL_TIME_RESEARCH`, sonar-pro) | ① Codex 일별 시장 보고서(gpt-6.2-sol, web_search live) ② RSS 전문 매체 16계열 다이제스트 | ① LLM 웹 검색, `scripts/codex_prepare.py market`+`codex_verifier.py market`, codex_market 매일 05:00 ② RSS, digest 매일 05:00·05:35 | ① reports/market/2026-12-11_soybean_oil_web_intelligence.md ② 2026-12-11 (`RSS_TFM`, unstructured_daily_signals.csv) | 대체됨 | RSS 16계열 중 OFI·GRAIN_ORG·SOYGROWERS·UKRAGRO는 보관 행 0건이고 CLIMATEPOL은 2026-09-13이 마지막임 — 점검 필요 |
| 24 | LLM 실시간·심층 조사 라우팅 | `REAL_TIME_RESEARCH`→sonar-pro, `DEEP_RESEARCH`→sonar-deep-research | OpenAI gpt-4o-mini / gpt-4o | LLM API, `src/utils/llm_router.py`, 온디맨드 | 해당 없음(온디맨드) | 일부 대체(웹 검색 없음 — 최신 시황은 23번 산출물로 확인해야 함) | — |
| 25 | 연구 PDF 영어 번역 | sonar-pro(`generate_research_pdf.py`) | OpenAI gpt-4o-mini | LLM API, `scripts/generate_research_pdf.py`, 온디맨드(서버 OPENAI_API_KEY SET) | 해당 없음(온디맨드) | 대체됨 | — |
| 26 | 시장구조 브리프 심층 교차검증 | sonar-deep-research(`verify_market_structure.py`) | OpenAI `GPT_XVERIFY_MODEL`(스크립트 기본 gpt-5.6, 워크플로 기본 gpt-5.6-sol) | LLM API, `scripts/verify_market_structure.py`, 수동 전용(`market_structure_verify.yml` workflow_dispatch — Actions 정지 상태라 실행 표면 확인 필요) | 해당 없음(수동) | 일부 대체(웹 검색 없음 — 검증불가 판정이 늘 수 있음) | — |
| 27 | 모델 핑·모델 목록 점검 | `llm_health_check.yml` Perplexity 스텝, `check_llm_models._fetch_perplexity` | 점검 대상 폐기. 월간 모델 점검 `scripts/model_benchmark_check.py`(보고만, 자동 교체 없음) | 스크립트, model_check(주간 정비 일 09:00에 부착, 이번 달 보고가 있으면 건너뜀) | 해당 없음 | 대체됨(대상 폐기) | — |
| 28 | 경쟁유 시세 수시 질의(CPO CIF 한국·해바라기유 EU 현물) | 코드 없음(에이전트 수시 질의) | TE xlsx `TE_PALM_OIL`·`TE_SUNFLOWER_OIL`, FRED `PPOILUSDM`(월간 팜유) | 파일(수동 업로드 파서 `ingest_te_xlsx`), API(`commodity_connector.py`) | TE_PALM_OIL 2026-11-19, TE_SUNFLOWER_OIL 2026-11-18 (te_commodities_historical.parquet), FRED 2026-10-01 | 일부 대체(CIF 한국 기준가 없음, TE 정체) | World Bank Pink Sheet 월간(worldbank.org/en/research/commodity-markets) — 대두유·팜유·해바라기유 포함. 커넥터 없음 |
| 29 | 경제정책 불확실성 EPU | 코드 없음(에이전트 수시 질의, 파이프라인 경로 없었음) | 없음 | — | 해당 없음 | 무료 대체 없음 | policyuncertainty.com 공개 xlsx(무료). gpr_connector와 같은 방식으로 수집할 수 있음. 커넥터 없음 |
| 30 | 항만 대기일수(미 걸프 등) | 코드 없음(에이전트 수시 질의) | 없음 | — | 해당 없음 | 무료 대체 없음 | IMF PortWatch 일별 항만 활동(portwatch.imf.org) — 입항 척수만 있고 대기일수는 없음(확인 필요). 커넥터 없음 |

## 무료 대체 없음 — 대두유 구매 관점 우선순위와 제안

1. **산지 작황 등급·브라질 수확 진척(21·8번)**: 산지 공급 충격을 가장 먼저 보여 주는 지표임. 미국은 NASS QuickStats CONDITION·PROGRESS를 기존 NASS 수집 함수에 질의로 더하면 되고, 서버 키도 이미 등록돼 있음. 브라질은 CONAB Progresso de Safra 주간 자료가 있음. 2027년 1~5월이 브라질 수확기라 지금 구현해야 시기를 맞춤.
2. **식물성유 탱커 운임 BCAA·BCTI(16~18번)**: CFR 원가에 직접 들어가지만 무료 원천이 없음. 당분간 AgTransport 벙커유(일별)와 브라질→중국 대두 해상운임(분기)을 저장 전용에서 참고 지표로 올리는 방안이 현실적임. Baltic Exchange 구독 여부는 승인 사항임.
3. **WASDE 컨센서스 점수(12번)**: 발표일 가격 반응을 설명하는 데 쓰였음. 무료 컨센서스가 없으므로 PSD 전월 대비 변화로 자체 서프라이즈를 계산하는 방안을 제안함. 기존 데이터만으로 가능함.
4. **해상 전쟁보험료 AWRP(4번)**: 호르무즈·홍해 경로의 CFR 할증 판단에 쓰임. 무료 요율은 없고, JWC Listed Areas로 지정 여부만 이진 신호로 얻을 수 있음.
5. **EPU 지수(29번)**: 무료 xlsx가 있어 구현 비용이 가장 낮으나, 대두유 가격과의 연결은 간접적임.
6. **항만 대기일수(30번)**: PortWatch 항만 활동으로 입항 척수만 대리 측정할 수 있음. 대기일수를 직접 주는 무료 원천은 확인되지 않음.

일부 대체 항목 가운데 보강 효과가 큰 순서는 아르헨티나 수출세(Boletín Oficial), 바이오디젤 의무(ESDM·ANP), 미국 RFS(EPA RIN 생성량·Federal Register API), 인도 관세(CBIC)임. 모두 무료 공식 공시이며 현재 커넥터는 없음.

## 참고 — 대체 경로의 현재 결함(2026-12-11 실측)

- GDELT DOC 질의(아르헨 수출세·인도 관세·바이오디젤 의무 포함 5개)는 2026-11-25 이후 갱신되지 않음(geointel_20261209.parquet). 서버 주소 요청 제한 때문이며, 원시 파일 섀도 수집(gdelt_shadow, 2026-12-08~12-21 병행)의 비교 결과를 기다리는 중임
- BDI와 TE 시세는 2026-11-19 이후 정체됨(`TE_API_ENABLED` 미설정, xlsx 사본 기준)
- AIS 상시 수신 산출물이 다이제스트 레지스트리와 코드명이 맞지 않음(20번). `SBO_STRAIT_RISK_COMPOSITE`는 ais_connector가 수집 목록(docker/jobs.py `CONNECTORS`)에 없어 서버에서 산출되지 않음
- 2026-12-11 05시대 다이제스트는 제거 커밋(11:37) 전 코드로 실행돼 머리말에 Perplexity 문구가 남아 있음. 다음 실행부터 바뀜
- production_data 최근 파일에 FAOSTAT·INDEC 행이 없음(확인 필요)
