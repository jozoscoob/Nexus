# GAIN 참고 카테고리 수집 확장 (2026-12-09)

> 승인자 지시(2026-12-09): Trade Policy Monitoring 전량 + Grain and Feed·Agricultural Situation은 한국·중국·
> 주요 대두유 수입국만, 그 밖에 수집 가치가 있는 카테고리는 근거와 함께 선별. 2026-07부터 최신까지, 월간 작업에 편입.

## 저장 규칙
`data/raw/USDA/FAS/GAIN/Commodities/{카테고리}/YYYY/MM/YY.MM_국가_제목.pdf`
- 한 보고서는 한 폴더에만 둔다. Oilseeds·Biofuels 표지가 있는 보고서는 기존 핵심 폴더 소관이라 여기서 제외함.
- 요약은 기존 요약기가 같은 폴더 `Summary/`에 생성. 색인은 `data/processed/unstructured_index_gain_commodities.csv`
  (핵심 색인과 분리 — 비정형 신호 시계열에는 아직 넣지 않음).
- 월간 작업 `gain_monthly`가 기본 범위 `all`(핵심+참고)로 매월 같은 규칙을 적용함(`--scope`·`GAIN_SCOPE`로 조정).

## 수입국 선정 (PSD 대두유 수입량, 2024/25~2026/27 평균, 천 톤)
인도 5,357 · 방글라데시 785 · EU 744 · 모로코 625 · 페루 601 · 캐나다 563 · 알제리 488 · 한국 480 · 콜롬비아 378 · 중국 193
→ 상위 9개국 + 한국·중국(지시 대상) = 10개 국가·지역.

## 수집 카테고리
| 카테고리 | 범위 | 한 줄 근거 |
|---|---|---|
| Trade Policy Monitoring | 전량 | 관세·쿼터·수입규제 변화의 1차 공지 — 지시 대상 |
| Country/Regional FTA's | 전량 | 관세 양허·TRQ 일정이 원산지별 도착가를 바꿈(한미 FTA TRQ 갱신 포함) |
| Grain and Feed | 수입국 10곳 | 압착·사료 수요가 대두박·대두유 공동생산에 연결 — 지시 대상 |
| Agricultural Situation | 수입국 10곳 | 수입국 정책 총괄(중국 관세 유예 등) — 지시 대상 |
| Agriculture in the News | 대두유 관련어만 | 정책 속보 성격 — 관련어(대두·식용유·팜·카놀라·바이오연료·관세·쿼터·세이프가드 등) 포함 시만 |
| Policy and Program Announcements | 관련어만 | 보조금·의무혼합 발표가 수요 경로 |
| Trade Policy Incident Report | 관련어만 | 통관 중단·검역 사건이 단기 물량 차질 신호 |
| WTO Notifications | 관련어만 | 관세·SPS 통보 — 시행 전 예고 성격 |

## 제외 카테고리와 이유
- Livestock and Products·Dairy·Poultry·Sugar·Cotton 등 품목 보고서 — 대두유 가격 경로와 직접 연결 없음
- Exporter Guide·Retail Foods·Food Processing Ingredients·Food Service·Trade Show·Promotion — 수출 마케팅 안내
- FAIRS·SPS·Biotechnology·CSSF(인증) — 규정 원문, 관련 변화는 Trade Policy Monitoring과 WTO 통보로 이미 포착
- 스캔 결과 다수 카테고리의 관련어 적중은 다중 카테고리 보고서 1건(알제리 수입요건)이 원인 — 실질 신호 없음

## 백필 결과 (2026-07-01~2026-12-09)
검색 59건 신규 저장(Trade Policy Monitoring 37 · Grain and Feed 12 · Agricultural Situation 9 · FTA 1).
핵심 폴더 소관 19건·선별 규칙 밖 98건 제외. 관련어 카테고리 4종은 이 기간 해당 0건(다른 카테고리로 이미 포착).
