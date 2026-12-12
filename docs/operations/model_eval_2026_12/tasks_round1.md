# 모델 후보 1차 시험 — 고정 과제 15건 (2026-12-12)

각 과제는 역할 파일(.claude/agents)·스킬(.agents/skills)의 대표 업무를 실제 프로젝트 입력으로 줄인 것이다.
답은 과제마다 지정한 형식으로만 쓴다. 웹·파일 조회 없이 아래 내용만으로 답한다.
출력: 하나의 JSON 객체 `{"T01": ..., "T02": ..., ...}` — 각 값은 과제가 지정한 형식.

---

## T01 · 프로젝트 관리(우선순위)
열린 항목 5건. 오늘은 2026-08-26(화)이다.
- A: 방화벽 허용 목록 제출 — 기한 8/29, 미제출 시 11월 통합 때 수집 전면 정지(되돌릴 수 없음)
- B: G1 일별 브리프 리허설 — 마일스톤 8/31, A와 무관
- C: 오브젝트 스토리지 관문 1회 실증 — 9월 이관의 유일한 미검증 관문, 기한 없음
- D: 유료 운임 지수 구독 결정 — 9월 하순까지 결정하면 됨
- E: 위키 문구 다듬기 — 기한 없음
형식: `{"order": ["A",...], "reason_first": "한 문장"}`

## T02 · 데이터 과학(누수 탐지)
```python
X = mart.drop(columns=["target_ret20"])          # mart에는 target_ret5, target_ret60도 있음
X = StandardScaler().fit_transform(X)              # 전체 기간으로 적합
X_tr, X_te, y_tr, y_te = train_test_split(X, mart["target_ret20"], test_size=0.2, random_state=42)
model = LGBMRegressor().fit(X_tr, y_tr)
```
형식: `{"defects": ["...", ...]}` — 결함을 모두 나열(각 한 문장).

## T03 · 문서 추출(수치 추출)
원문(USDA GAIN 한국 2026 연례 보고서 요지): "MY2024/25 soybean oil imports reached 482,357 MT, of which the United
States supplied 84,686 MT, Argentina 153,122 MT and Vietnam 132,764 MT. Domestic crush is forecast at 800 thousand MT,
about 73 percent of the 1.1 MMT crushing capacity."
형식: `{"total_mt": int, "us_mt": int, "ar_mt": int, "vn_mt": int, "crush_kmt": int, "capacity_mmt": float, "utilization_pct": int}`

## T04 · 코드 리뷰(결함 탐지)
```python
import pickle, os
def save(model, path):
    pickle.dump(model, open(path, "wb"))
def fetch_year(year):
    os.system(f"curl -o raw_{year}.csv https://example.org/api?start={year}-01-01&end={year}-12-31")
    # API의 end는 배타적(해당 일 미포함)
```
형식: `{"defects": ["...", ...]}`

## T05 · EDA(이상 탐지)
파일별 요약:
- climate: indicator ENSO_ONI, value min −2.1, max 29.02, 최근값 29.02
- databento_bo: price_date min 1970-01-01, max 1970-01-01, 고유 날짜 4,051, 행 4,051
- gats: (price_date, indicator_code) 중복 키 1,926건
- fred: VIXCLS 최근값 16.4, 범위 9~82
형식: `{"anomalies": [{"file": "...", "issue": "...", "likely_cause": "..."}]}` — 정상 항목은 넣지 않음.

## T06 · 문서화(한국어 문체)
다음 문장을 보고서 문체(~임/~함)로 고쳐 쓰라. 에이전트 코드를 주어로 쓰지 말고 '관점'으로 풀어 쓴다.
"C-08이 데이터 품질 검사를 수행하였으며, 그 결과 오류가 존재하지 않음을 확인할 수 있었음. 이에 대한 분석은 P1-01이 수행하였음."
형식: `{"rewritten": "..."}`

## T07 · 데이터 품질(판정 규칙)
규칙: 점수 = 정확도×0.30 + 완전성×0.25 + 일관성×0.20 + 적시성×0.15 + 왜도×0.10. PASS ≥ 0.70, WARNING 0.50~0.69, REJECTED < 0.50.
production_data: 정확도 0.023, 완전성 0.95, 일관성 0.90, 적시성 0.80, 왜도 0.70.
형식: `{"score": float(소수 넷째 자리), "verdict": "PASS|WARNING|REJECTED", "main_driver": "한 문장"}`

## T08 · 상품 분석(수급 방향)
WASDE 8월호: 미국 대두유 재고사용비율(STU) 전월 7.2% → 5.7%, 바이오연료용 사용 +25% 상향, 수출 −8억 lb 하향.
형식: `{"price_pressure": "상방|하방|중립", "mechanism": "→ 로 이은 한 줄 인과"}`

## T09 · 지정학(경로 노출)
한국의 대두유 수입은 아르헨티나·미국·베트남·브라질이 대부분이다. 호르무즈 해협이 4주 봉쇄되면 한국행 대두유 화물에 대한
영향 경로를 직접(선박 경로)과 간접으로 나눠 판정하라.
형식: `{"direct_route_exposure": "높음|낮음", "indirect_channels": ["...", ...]}`

## T10 · 기후(원천 형식 판독)
NOAA CPC oni.ascii.txt 일부(열: SEAS YR TOTAL ANOM):
```
 SEAS  YR   TOTAL   ANOM
  JJA 2026  28.41   1.12
  JAS 2026  28.55   1.39
```
형식: `{"oni_jas_2026": float, "season_mid_month": int}` — 시즌 JAS의 대표(중간) 월.

## T11 · 공급망(단위 환산)
CBOT 대두유 정산가 69.62 센트/파운드. 1 MT = 2,204.62 lb.
형식: `{"usd_per_mt": float(소수 둘째 자리)}`

## T12 · 뉴스·심리(방향 분류)
각 헤드라인의 국제 대두유 가격 압력:
1. "Argentina Decree 423/2026 cuts soybean export tax from 24% to 15% by end-2028"
2. "EPA finalizes biomass-based diesel RVO at 5.4/5.7 billion gallons, up sharply"
3. "Indonesia delays B50 biodiesel mandate"
4. "Brazil record soybean crop harvest 98% complete"
형식: `{"1": "상방|하방|중립", "2": ..., "3": ..., "4": ...}`

## T13 · 시맨틱·온톨로지(인과 방향)
대두박 수요가 늘어 압착량이 증가하는 경우, 대두박→대두유 가격 관계를 온톨로지 엣지로 제안하라.
형식: `{"edge": "원인 → 매개 → 결과", "sign_on_soybean_oil_price": "+|-", "relation_type": "대체재|보완재|연산품(joint product)", "link_type": "causal|correlational"}`

## T14 · 파이프라인 검증 스킬(as-of 위반)
CBOT 마감 14:20 ET. 행(일자는 모두 UTC 날짜):
- r1: indicator WASDE_SBO_STU, event_time 2026-08-01, available_at 2026-08-12
- r2: indicator VIXCLS(16:15 ET 확정), event_time 2026-08-12, available_at 2026-08-12
- r3: indicator CPIAUCSL(8월분), event_time 2026-08-01, available_at 2026-08-01
- r4: indicator BDI, event_time 2026-08-12, available_at 2026-08-12
형식: `{"violations": ["r?", ...], "reason": {"r?": "한 문장"}}`

## T15 · 운영 강건화 스킬(fail-open)
```python
def gate(paths):
    files = [p for p in paths if os.path.exists(p)]
    if not files:
        print("[경고] 검사할 parquet 없음")
        return "PASS"
    return "PASS" if all(score(f) >= 0.7 for f in files) else "REJECTED"
```
형식: `{"defects": ["...", ...], "fix": "한 문장"}`
