# Codex 자동 적용 묶음 — 읽기 전용 조사 결과 (2026-12-07)

> 근거: `reports/codex_review/2026/12/07/needs_approval.md` §3.2 A6·A7(조사)과 A2·A8 부수 발견.
> 서버 parquet을 읽기만 함 — 재계산·덮어쓰기 없음. 표기: CONFIRMED(실측) · INFERENCE(추정) · DATA GAP(확인 불가).

## 1. 구조 지표 정체 원인 (A7)

| 지표 | 최신 기준일 | 원인 | 라벨 |
|---|---|---|---|
| STR_KR_CRUDE_SBO_ORIGIN_HHI · STR_KR_CRUDE_SBO_VN_SHARE · STR_KR_IMPORT_CRUSH_MARGIN · STR_KR_CRUDE_SBO_CIF_PREMIUM | 2026-05-01 | 입력 `KCS_1507101000_IMP_KG_WORLD`·`IMP_USD_WORLD`(세계 합계)가 통합 업로드본 "16years(2010~2026)Import&Export Statistics.xlsx"(country=WORLD)에서만 나오며, 그 파일의 데이터가 2026-05에서 끝남 | CONFIRMED |
| STR_SBO_PALM_SPREAD · STR_BOHO_SPREAD · STR_OIL_VALUE_SHARE | 2026-11-19 | 입력 TE_PALM_OIL·TE_HEATING_OIL·TE_SOYBEANS가 라이선스 TE 스냅샷(2026-11-19)에서 멈춤 — 승인 필요 묶음의 라이선스 갱신 항목과 같은 원인 | CONFIRMED |
| STR_US_SBO_BIOFUEL_SHARE | 2026-11-01 | 월간 원천 주기 내 | CONFIRMED |

- 국가별 행은 2026-10까지 있음: 업로드본 + `_API.xlsx` 동반 행(source_name `KoreaCustoms_GW_api`, 738행, 2026-08~10). API 동반 파일은 WORLD 행을 만들지 않음. CONFIRMED
- 다른 세계 합계 계열: 1507102000 WORLD는 2025-12, 1507.90 WORLD는 2026-06에서 끝남. CONFIRMED
- 국가 합계는 WORLD의 약 90~100%(중앙값 비율 1.0, 2026-05만 0.68). 2026-06~10 국가 합계는 존재하므로 **국가 합계로 WORLD를 대체해 재산출하는 안**이 가능함 — 재산출은 승인 필요 항목(구조 지표 재산출)으로 남김. INFERENCE(대체 시 2026-05 비율 0.68처럼 누락 국가가 있으면 과소 추정)
- 통합 업로드본의 파일 수정 시각은 2026-11-17이나, 저장소 체크아웃 시각일 수 있어 업로드 시점 근거로 쓰지 않음.
- 부수 발견: `KCS_..._BAL_USD_WORLD`가 2026-06~10에 0.0인데 같은 달 IMP·EXP는 NaN — 자리채움 0으로 보임. INFERENCE. 무역수지 부호 오류(승인 필요 항목)와 함께 파서에서 재계산할 때 처리 대상.

## 2. 관세청 GW 업로드 공백·세계 합계 정체 (A6)

| 항목 | 실측 | 라벨 |
|---|---|---|
| 지표 수 | 906개 코드 | CONFIRMED |
| 내부 공백이 있는 코드 | 630개(공백 중앙값 103개월) | CONFIRMED |
| 값 0인 행 | 45,137행 | CONFIRMED |
| 파서 동작 | 5개 지표가 모두 빈 달은 건너뛰고, 명시적 0은 보존. `drop_unreleased_tail`이 끝부분의 전부 0인 달을 제거 | CONFIRMED(코드) |

- 공백 = 무역 없음으로 판단함. 근거: 무역 부재를 정보로 보존하는 원칙(GATS 재수출 판정과 동일)과 2026-08-28 부재 쌍 프로빙(`reports/market/customs_absent_pairs_verification_2026-08-28_r2.md` — 파일이 없던 13쌍 모두 API 0건). INFERENCE
- 공백 월 단위로 API와 대조한 적은 없음 — DATA GAP.
- 세계 합계 중량이 5~6월에서 멈춘 이유는 1절과 같음(통합 업로드본의 데이터 마감).

## 3. 부수 발견 (조치하지 않음 — 기록만)

| 발견 | 내용 | 조치하지 않은 이유 | 라벨 |
|---|---|---|---|
| NASA POWER 실시간 PAR 단위 표기 | `production_connector.py`의 `NASA_POWER_PARAMS`가 ALLSKY_SFC_PAR_TOT를 "W/m^2"로 표기하나 값(2.08~13.10)은 같은 행 일사(MJ/m^2/day)의 약 0.46배로 MJ/m^2/day로 보임 | 표기를 바꾸면 기존 스냅샷과 새 스냅샷의 단위가 달라 mart 단위 충돌 검사(`build_feature_mart.py` 216~228행)가 실패함. 과거 파일 일괄 재표기와 함께 결정해야 함 — 승인 필요 | INFERENCE |
| FRED DEX 4종 정체 | DEXKOUS·DEXBZUS·DEXCHUS·DEXMAUS 기준일 2026-11-23, 가용일 11-30 | 원인 미확인. 주간 H.10 발표 주기일 가능성 | DATA GAP(주기 가설은 INFERENCE) |
| NASA 일사·PAR 7월 정체 | ALLSKY_SFC_SW_DWN_·ALLSKY_SFC_PAR_TOT_ 최신 2026-07-01(T2M은 2026-10) | 원천 처리 지연으로 보임 — 브리프 적시성 카드에 '원천 기준일'로 표시함(A8) | INFERENCE |
| ESR 한국 계열 | ESR_SBO_KR_* 최신 2026-10-01(세계 합계는 11-26) | 한국향 판매 기록 부재일 가능성 — 원천 확인 전 판단 보류. 브리프에 기준일 표시(A8) | DATA GAP |
| COT | COT_SBO_* 최신 2026-12-01 | 주간 발표 주기 내 — 정상 | CONFIRMED |
