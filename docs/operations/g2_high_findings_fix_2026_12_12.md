# 오늘 고친 두 가지 중대 결함 — G2 달러 계산기, 백테스트 채점 0건 (2026-12-12)

> 대상: 승인자 회신 8 "두 문제를 어떻게 처리했는지, 그 판단 근거와 함께 알려 달라"에 대한 답.
> 두 수정은 오늘 오전 배포분(서버 반영 완료)에 포함되어 있고, 외부 코드 검토(gpt-6.2-sol, 높음)에서 최종 승인을 받았다.

## 한눈에

| 항목 | 무엇이 틀렸나 | 무엇으로 고쳤나 | 화면 숫자 영향 |
|---|---|---|---|
| G2 미리보기 달러 계산기 | 원화 가격 범위를 **오늘 환율**로 나눠 달러 범위를 만들었음 | 모델이 직접 낸 **달러 가격 범위**를 그대로 씀 | 1개월·3개월 달러 범위가 좁아짐(구 방식이 약 12% 넓었음) |
| G2 가격 범위 백테스트 | 채점 대상 기간(2026-11-20 이후)에 쓸 가격이 없어 **채점 0건**이 계속 표시됨 | 분석용 데이터 끝(2025-12-31) **이후**에만 거래소 정산가를 이어 붙임 | "축적 중(0건)" → 실제 채점 건수 표시(아래 측정치) |

---

## 1. G2 달러 계산기

### 무엇이 틀렸나
- 미리보기의 구매 비용 계산기는 원화·달러를 고를 수 있다. 달러를 고르면 **원화 가격 범위(P10/P50/P90) ÷ 현재 환율**로 금액을 냈다.
- 원화 가격 범위에는 "앞으로 환율이 어떻게 움직일지"의 불확실성이 이미 들어 있다. 이것을 오늘 환율 하나로 나누면, 환율 불확실성이 **달러 금액에 그대로 남는다**. 달러로 사는 사람에게는 없는 위험이 범위를 부풀린다.
- 입력이 비어 있어도 조용히 0이나 잘못된 값이 나올 수 있었다.

### 무엇으로 고쳤나
- 달러 표시는 모델이 따로 산출하는 **달러 가격 범위(H.usd)** 를 쓴다. 원화로 입력한 기타 비용만 현재 환율로 바꿔 더한다.
- 달러 범위가 없거나, 원화 기타 비용을 바꿀 환율이 없으면 금액 대신 **"산출 불가"** 를 표시한다(조용한 누락 금지).
- 달러 금액 아래에 **"(환율 변동 제외)"** 를 붙여, 원화 결제 시 환율 위험은 따로 봐야 함을 밝힌다.

### 다른 방법을 쓰지 않은 이유
| 대안 | 기각 이유 |
|---|---|
| 원화 범위 ÷ 환율 유지 + 경고 문구만 추가 | 숫자 자체가 틀린 채로 남는다. 문구는 대개 읽히지 않는다. |
| 원화 범위 ÷ **선물환** 환율 | 선물환은 평균 환율만 맞출 뿐, 범위 폭에 섞인 환율 변동은 그대로 남는다. 무료 선물환 원천도 없다. |
| 달러 범위 × 환율로 원화 범위를 역산 | 반대 방향의 같은 오류. 원화 범위는 원화 기준 모델 출력이 정본이다. |

### 시험
- 세 경우의 분기를 코드에서 확인: 정상(원화·달러 모두 값 표시), 달러 범위 누락("산출 불가"), 환율 누락 + 원화 기타 비용 있음("산출 불가"). 화면 자동 시험은 아직 없다 — D1 미리보기 재제작 때 브라우저 실행으로 확인한다.
- 외부 코드 검토에서 지적 없음(최종 승인).

### 화면 숫자 영향 (현재 데이터, 환율 1,325.25원 기준, 톤당 달러)
| 기간 | 구 방식(원화÷환율) | 새 방식(달러 범위) | 차이 |
|---|---|---|---|
| 약 1개월(20거래일) | 923 ~ 1,076 | 932 ~ 1,067 | 구 방식이 약 12% 넓음 |
| 약 3개월(60거래일) | 873 ~ 1,138 | 887 ~ 1,123 | 구 방식이 약 11% 넓음 |
| 1일·1주 | 차이 미미 | 차이 미미 | 환율 변동이 작은 짧은 기간 |

원화 금액은 바뀌지 않는다. 바뀐 것은 달러를 골랐을 때만이다.

---

## 2. G2 가격 범위 백테스트 — 채점 0건

### 무엇이 틀렸나
- 백테스트는 두 구간을 채점한다: 과거 전체(걸어가며 검증, 2010~2025)와, 사전에 봉인해 둔 **최근 미공개 구간(락박스, 2026-11-20 이후)**.
- 백테스트는 분석용 데이터(피처 마트)의 가격만 읽는데, 마트는 분석 창 규칙상 **2025-12-31에서 끝난다**. 그래서 락박스 구간에는 가격이 하나도 없었고, 화면은 매일 "축적 중(0건)"을 보여 줬다. 시간이 지나도 0건에서 벗어날 수 없는 구조였다.

### 무엇으로 고쳤나
- 마트 가격의 **마지막 날 뒤에만** 거래소 정산가(CBOT 대두유 정산가 정본)를 이어 붙인다. 2010~2025 구간은 한 값도 바꾸지 않는다.
- 이어 붙이는 행의 조건(미래 정보가 섞이지 않게):
  1. 가용 시각(available_at)이 확인되고 현재보다 이른 행만.
  2. **관측일 당일에 가용했던** 행만 — 늦게 도착한 값은 그날을 예측 시점으로 쓰면 미래 정보가 된다.
  3. 같은 날짜에 값이 다른 판(정정)이 있으면, 늦게 도착한 판까지 모두 보고 **첫 정정일 전날까지만** 잇는다(누수 대신 표본을 줄임).
- 실측: 정산가 정본 4,261행 모두 당일 가용, 같은 날짜 중복 없음.

### 다른 방법을 쓰지 않은 이유
| 대안 | 기각 이유 |
|---|---|
| 마트 분석 창을 2026년까지 넓힘 | 2026년 호르무즈 국면은 아직 끝나지 않은 사건이라 학습 창에서 뺀다는 기존 결정(분석 창 2010~2025)을 깨고, G1·G2 학습 결과가 함께 바뀐다. |
| 락박스를 2025년 하반기로 되돌림 | 그 구간은 이미 "이전 락박스"로 채점 중이다. 새 미공개 구간을 두는 목적(사전 봉인한 미래 성적)이 사라진다. |
| 정산가를 겹치는 과거 구간까지 덮어씀 | 과거 성적이 바뀌어 이전 결과와 비교할 수 없게 된다. |
| 다른 원천(야후 근월물 등)으로 연장 | 타깃 가격과 원천·롤 규칙이 달라 같은 계열로 볼 수 없다. |

### 시험
- 회귀 시험(tests/test_ops_fixes_2026_12_12.py): 늦게 도착한 판, 같은 날 판과 늦은 정정이 공존하는 날, 가용 시각 열 없음, 과거 구간 불변을 각각 확인. 전체 380건 통과(36건 건너뜀).
- 외부 코드 검토 5차까지 지적 반영 후 승인.

### 화면 숫자 영향
- 과거 전체 구간의 채점 결과는 그대로다(과거 값 불변).
- 락박스 칸이 "축적 중(0건)"에서 실제 건수로 바뀐다: **1일 지평 10건 채점 시작**(12-12 재실행 — 정산가 정본 2026-01-02~12-11 238일 연결). 5·20일 지평은 결과일이 아직 오지 않아 0건(축적 중)이며, 걷기 전진 결과는 그대로임
- 1·5·20·60거래일 지평은 정답 가격이 그만큼 뒤에 있어야 채점되므로, 긴 지평일수록 건수가 적다(3개월 지평은 2027년 2월 무렵부터 채점 시작).

---

## 남은 한계
- 달러 범위는 환율 변동을 뺀 값이다. 원화로 결제한다면 환율 위험을 따로 더해서 봐야 한다.
- 락박스 표본은 아직 몇 주분이라 성적을 판단할 단계가 아니다. 숫자는 "축적 현황"으로만 읽는다.

---

## English summary (for the coordinator)

**1. G2 dollar calculator.** The cost calculator converted the KRW price band to USD by dividing by today's FX rate. The KRW band already contains future FX uncertainty, so the USD band was inflated by risk a USD buyer does not carry. Fix: the USD view now uses the model's own USD quantiles (H.usd); KRW "other costs" are converted at the current rate; missing inputs show "산출 불가" (not computable) instead of silent values; USD amounts are labelled "excluding FX moves". Rejected: warning text only (number still wrong), forward FX (fixes the mean, not the width; no free source), back-deriving KRW from USD (same error reversed). Effect at FX 1,325.25: 20-day $923–1,076 → $932–1,067 (old ~12% wider); 60-day $873–1,138 → $887–1,123; 1- and 5-day nearly unchanged. KRW amounts unchanged.

**2. Band backtest scoring 0.** The backtest read prices only from the feature mart, which ends 2025-12-31 by the analysis-window rule, while the sealed lockbox starts 2026-11-20 — so the lockbox could never be scored. Fix: append exchange settlement prices (CBOT_BO_CLOSE) only after the mart's last date; 2010–2025 history is untouched. Rows must have a confirmed available_at, be available on the observation day, and the series stops the day before the first corrected vintage (conflicts checked across all vintages). Measured: 4,261 settlement rows, all same-day, no duplicate dates. Rejected: widening the analysis window (breaks the 2026 shadow-period decision and shifts G1/G2), moving the lockbox back (that period is already the prior lockbox), overwriting history (breaks comparability), other sources (different roll rules). Tests: 380 passed / 36 skipped, including late-vintage and same-day-correction cases; external review approved. Effect: the 1-day lockbox now has 10 scored days (12-12 rerun with 238 settlement days, 2026-01-02 to 12-11); 5- and 20-day horizons show 0 until their outcome dates arrive; walk-forward results unchanged.
