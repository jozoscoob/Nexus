# GAIN 시맨틱 후보 추출 — 2026-08~12 보고서 (2026-12-07)

대상: USDA FAS GAIN Biofuels·Oilseeds 2026-08~12 발행 보고서 31건(신규 수집 29 + 기존 보유 2).
보고서별로 엔티티·엣지·근거 후보를 뽑고, 근거가 명확한 항목만 `status: candidate`로 반영함.
validated 엣지는 수정하지 않았고, 신규 엣지는 제안으로만 남김.

## 반영 요약

| 구분 | 항목 | 근거 보고서 | 쪽 |
|---|---|---|---|
| evidence → CE-002 | projected to raise domestic palm oil consumption by 11 percent to 25.3 million metric tons | [ID2026-0030](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Jakarta_Indonesia_ID2026-0030) | p.1 |
| evidence → CE-014 | India's soybean oil imports climbed during the first half of 2026, due to export disruptio | [CH2026-0113](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Beijing_China%20-%20People%27s%20Republic%20of_CH2026-0113) | p.16 |
| evidence → CE-022 | U.S. soybean oil imports, by contrast, have declined, reflecting higher freight costs and  | [IN2026-0047](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_New%20Delhi_India_IN2026-0047) | p.9 |
| evidence → CE-014 | However, as of August 2026, these imports have come to a standstill due to the attacks on  | [TU2026-0022](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Semi-Annual_Ankara_Turkiye_TU2026-0022) | p.3 |
| evidence → CE-023 | The projected decline reflects the tighter supply availability due to a stronger domestic  | [BR2026-0045](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Brasilia_Brazil_BR2026-0045) | p.12 |
| evidence → CE-002 | Post maintains its MY 2026/27 palm oil domestic use forecast at 25.3 MMT, 11 percent highe | [ID2026-0048](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Jakarta_Indonesia_ID2026-0048) | p.3 |
| entity → TERM-252 | Indonesia B50 Biodiesel Mandate | [ID2026-0030](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Jakarta_Indonesia_ID2026-0030) | p.1 |
| entity → TERM-253 | Malaysia B15 Biodiesel Mandate | [MY2026-0013](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Kuala%20Lumpur_Malaysia_MY2026-0013) | p.4 |
| entity → TERM-254 | Argentina Decree 423/2026 | [AR2026-0013](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Biofuels%20Annual_Buenos%20Aires_Argentina_AR2026-0013) | p.14 |
| entity → TERM-255 | EU–US Soybean Oil Zero-Duty TRQ (Reg. (EU) 2026/1455) | [E42026-0084](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update%20_Berlin_European%20Union_E42026-0084) | p.22 |
| entity → TERM-256 | Brazil ProBioQAV (Decree 13,094/2026) | [BR2026-0034](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Biofuels%20Annual_Brasilia_Brazil_BR2026-0034) | p.23 |
| entity → TERM-257 | Indonesia Centralised Palm Oil Exports (DSI) | [ID2026-0030](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Jakarta_Indonesia_ID2026-0030) | p.4 |
| entity → TERM-258 | Busan Agreement — China US-Soybean Purchase Commitment | [CH2026-0113](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Beijing_China%20-%20People%27s%20Republic%20of_CH2026-0113) | p.13 |
| entity → TERM-259 | Türkiye Sunflower Seed/Oil TRQ MY2026/27 | [TU2026-0022](https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Semi-Annual_Ankara_Turkiye_TU2026-0022) | p.3 |

## 검토 요청(미반영)

- **CE-002 마지막 고리 문구**: 엣지는 'CPO 내수 증가·수출 감소 → … → SBO 대체 수요 감소'로 끝나지만, IN2026-0047 p.9는 팜유 공급이 빠듯해지자 인도가 대두유·해바라기유 수입을 늘렸다고 서술함(대체 수요 증가). 앞 두 고리(내수 증가·수출 감소)의 근거만 반영했고, 마지막 고리 방향은 도메인 검증 대상으로 남김. 후보 엣지라 validated 변경에는 해당하지 않음.
- **validated 엣지 근거 후보(미반영)**: CE-020(AR2026-0013 p.23 · BR2026-0045 p.10 — 유가 상승→바이오디젤 수요), CE-019(CH2026-0139 p.7 — 대두박 수요 정체→압착 보합), CE-018·CE-019 역방향 사례(AR2026-0016 p.6 · VM2026-0043 p.3). validated 엣지는 이번 작업에서 수정하지 않음 — 검증자가 확인 후 추가.
- **엘니뇨 경로**: 아르헨 증산(AR2026-0016 p.2)·인니/말레이 팜유 감산(ID2026-0030 p.2 · MY2026-0013 p.3)·인도 몬순(IN2026-0041 · IN2026-0057) 등 엘니뇨 국면 후보가 여러 건 나옴. CE-006(라니냐)의 반대 국면이며 충돌이 아님 — 별도 엣지 신설 여부는 도메인 검증 필요.
- **치명(critical) 항목**: 없음. validated 엣지의 방향·메커니즘과 정면으로 어긋나는 서술은 찾지 못함.

## 보고서별 후보 전체 (92행)

### 2026-08-04 · Oilseeds · Cote d'Ivoire — Cote d'Ivoire 2026 Tax Reforms - Impact on Imports of US-origin Animal Feed and Feed Grains and Related Production Inputs 
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Cote%20d%27Ivoire%202026%20Tax%20Reforms%20-%20Impact%20on%20Imports%20of%20US-origin%20Animal%20Feed%20and%20Feed%20Grains%20and%20Related%20Production%20Inputs%20_Accra_Cote%20d%27Ivoire_IV2026-0007 (보고서 번호 IV2026-0007)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|

### 2026-08-05 · Oilseeds · Indonesia — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Jakarta_Indonesia_ID2026-0030 (보고서 번호 ID2026-0030)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | B50 전환으로 국내 팜유 소비가 11% 늘어 MY2026/27 수출 가능량이 23.1백만 톤으로 줄어듦 (CPO 내수 증가·수출 감소 단계 직접 지지) | CE-002 | p.1 | "projected to raise domestic palm oil consumption by 11 percent to 25.3 million metric tons (MMT), reducing exportable supplies to 23.1 MMT in 2026/27" | 반영 — CE-002 evidence 추가(후보 근거) |
| evidence | 호르무즈발 에너지 가격 상승이 바이오디젤 경제성(보조금 부담 축소)을 개선함. 다만 대상이 팜 바이오디젤이라 SBO 산업수요와는 간접적임 | CE-020 | p.3 | "Rising energy prices from the Strait of Hormuz closures narrowed the price spread between biodiesel and diesel, eliminating the need for subsidies for several months." | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| entity | 인도네시아 B50 바이오디젤 의무(2026년 7월 시행) | 신규 | p.1 | "Indonesia's transition to the B50 biodiesel mandate, which took effect in July 2026" | 반영 — TERM-252 신규(status candidate) |
| entity | 인도네시아 팜유 수출 일원화 기관 PT Danantara Sumberdaya Indonesia(DSI) | 신규 | p.4 | "The designated state-owned company for centralized export management, PT Danantara Sumberdaya Indonesia (DSI)" | 반영 — TERM-257 신규(status candidate) |
| edge | 엘니뇨+양(+)의 IOD → 인니 팜 주산지 가뭄 → 3~6개월 시차를 두고 단수 감소 → 팜유 생산·수출 가용분 축소 → SBO 대체 수요 변화 | 신규 | p.2 | "Since prolonged droughts lasting more than three months typically reduce palm oil yields for three to six months, Post expects a 2 percent decline" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-08-07 · Oilseeds · United Kingdom — UK Suspends Tariff on Liquid Fertilizer Imports
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=UK%20Suspends%20Tariff%20on%20Liquid%20Fertilizer%20Imports_London_United%20Kingdom_UK2026-0027 (보고서 번호 UK2026-0027)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 호르무즈 해협 봉쇄 → 비료 가격 20~50% 상승 → 한계 경작지 휴경 위험 → 작물 공급 감소(운임 경로인 CE-010과 다른 투입비 경로) | 신규 | p.2 | "Prices for ammonium nitrate, urea and other fertilizer inputs have risen between 20 to 50 percent, following the closure of the Strait of Hormuz." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-08-10 · Oilseeds · India — Monsoon Recovery Fails to Boost Sluggish Crop Planting
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Monsoon%20Recovery%20Fails%20to%20Boost%20Sluggish%20Crop%20Planting_Mumbai_India_IN2026-0041 (보고서 번호 IN2026-0041)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 엘니뇨 → 인도 몬순 강우 부족 → 카리프 유지작물 파종 감소 → (추론) 국내 식용유 생산 감소·수입 수요 증가 | 신규 | p.5 | "These dry and warm conditions are primarily driven by moderate El Niño conditions in the equatorial Pacific" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | IMD 장기평균(LPA) 대비 몬순 누적 강우 편차(%) 지표 | 신규 | p.2 | "narrowed the cumulative seasonal deficit from a peak of nearly 19 percent down to 11.5 percent below the long period average (LPA)" | 미반영 — 관련성·중복 검토로 보류 |

### 2026-08-14 · Biofuels · Indonesia — Biofuels Annual
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Biofuels%20Annual_Jakarta_Indonesia_ID2026-0033 (보고서 번호 ID2026-0033)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | B40→B50 상향이 실제 시행됐고 원료용 CPO 사용이 13,799천 톤에서 16,191천 톤으로 늘어날 전망(p.23)이라 CPO 내수 증가 고리를 직접 확인함 | CE-002 | p.3 | "In July 2026, the GOI raised the blending mandate from B40 to B50, with a three-month transition period." | 미반영 — 관련성·중복 검토로 보류 |
| edge | 글로벌 에너지 가격 급등(호르무즈 봉쇄) → 인니 B50 조기 시행 → CPO 내수 흡수 확대 → 팜유 수출 여력 축소 | 신규 | p.1 | "the GOI accelerated its biodiesel blending mandate raising it from a 40 percent biodiesel blend (B40) to a 50 percent biodiesel blend (B50)" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| edge | 인니 팜유 수출부담금 인상(9.5%→12%) → 수출 채산성 악화 → CPO 수출 감소 → 대체유(SBO 포함) 가격 지지 | 신규 | p.15 | "In March 2026, Indonesia raised exports levies for most palm oil products, from 9.5 percent to 12 percent for crude products" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | 인니 바이오연료 혼합 로드맵 ESDM Decree 113/2026(B50·E5/E10·SAF 1%, 원료·재원·인프라 준비 조건부) | 신규 | p.6 | "ESDM Decree 113/2026 explicitly conditions implementation on three readiness factors: feedstock availability, financing availability, and supporting infrastructure." | 미반영 — 관련성·중복 검토로 보류 |
| entity | 인니 팜유 수출 일원화(국영 Danantara Sumberdaya Indonesia, 2027년 1월 시행 예정) | 신규 | p.16 | "Indonesia plans to centralize palm oil exports beginning in January 2027." | 반영 — TERM-257 근거로 병합(source_code) |

### 2026-08-20 · Biofuels · Argentina — Biofuels Annual
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Biofuels%20Annual_Buenos%20Aires_Argentina_AR2026-0013 (보고서 번호 AR2026-0013)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 이란 분쟁발 유가 급등 속에 의무 외 자율 바이오디젤(B20 이내) 판매가 생기고 국내 수요가 견조할 것으로 전망됨. 유가 상승이 바이오디젤 수요를 늘리는 고리를 확인함 | CE-020 | p.23 | "Post’s industry contacts expect domestic biodiesel demand to remain firm as long as the volatility in global energy markets spurred by the Iran conflict persists." | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| evidence | Decree 423/2026으로 2027년 1월부터 대두·대두유 수출세가 단계적으로 내려감. 인상 방향인 엣지의 역방향 사례이며 공급 효과는 보고서에 없음 | CE-003 | p.14 | "The Decree also sets a monthly descending path for export taxes as of January 2027, on most grains and oilseeds, including oilseeds byproducts." | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| edge | 유럽의회의 대두유 고ILUC 지정안 부결 → 대두 바이오디젤의 EU 재생에너지 적격 유지 → 아르헨 바이오디젤 대EU 수출 회복 → 아르헨 내 대두유의 연료용 흡수 지지 | 신규 | p.25 | "the European Parliament's vote in early July 2026 confirmed that soybean-based biodiesel would remain eligible under the EU renewable energy framework." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | Argentina Decree 423/2026(바이오디젤 수출세 21%, 2027~2028년 곡물·유지 수출세 단계 인하 경로) | 신규 | p.14 | "On June 3, 2026, under Decree 423/2026, the government lowered the export tax on biodiesel by 2 percentage points to 21 percent" | 반영 — TERM-254 신규(status candidate) |
| entity | 아르헨티나 바이오디젤 의무 B7.5→B10 상향 법안(상원 계류, 미확정) | 신규 | p.5 | "Increasing the biodiesel blending mandate from 7.5 percent to 10 percent, also effective 12 months after implementation." | 미반영 — 근거 불충분 또는 방향 불일치 |

### 2026-08-27 · Oilseeds · Norway — Norway Fish Feed Ingredient Market - Fish Feed Producers and Feed Composition and Ingredient Use
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Norway%20Fish%20Feed%20Ingredient%20Market%20-%20Fish%20Feed%20Producers%20and%20Feed%20Composition%20and%20Ingredient%20Use_The%20Hague_Norway_NO2026-0001 (보고서 번호 NO2026-0001)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|

### 2026-09-02 · Biofuels · Brazil — Biofuels Annual
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Biofuels%20Annual_Brasilia_Brazil_BR2026-0034 (보고서 번호 BR2026-0034)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 2026년 의무는 B15에 머물러 있고 상향은 2027년으로 예상됨. 의무 상향이 늦어지고 설비가 놀면서 바이오디젤 수출이 늘어나 B16 인상 고리는 아직 작동하지 않음 | CE-023 | p.46 | "Specialists add that delays in raising the domestic biodiesel blend mandate, combined with the industry's idle capacity, are pushing producers to pursue foreign markets." | 미반영 — 근거 불충분 또는 방향 불일치 |
| edge | 브라질 HEFA 기반 SAF·HDRD 바이오정유 증설(대두유·UCO 원료) → 대두유의 연료용 수요 추가 → 브라질 대두유 수출 잉여 축소 | 신규 | p.49 | "In the first phase, SAF will be produced exclusively from soybean oil (SBO) and UCO, targeting primarily the European and U.S. markets." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | Brazil ProBioQAV(Decree 13,094/2026, SAF 인증·book-and-claim, 2027년부터 항공사 감축 의무) | 신규 | p.23 | "On August 12, 2026, the SAF decree was signed into law (Decree 13,094/2026)" | 반영 — TERM-256 신규(status candidate) |
| entity | Brazil National Biodiesel Testing Program(B16~B25 혼합 타당성 시험) | 신규 | p.20 | "The tests will evaluate the feasibility of biodiesel blends ranging from 16 percent (B16) to 25 percent (B25) in fossil diesel" | 미반영 — 관련성·중복 검토로 보류 |
| entity | Brazil MME/MMA Ordinance No. 3/2026(2028년부터 바이오디젤 폐유지 OGR 1% 의무) | 신규 | p.52 | "beginning January 1, 2028, all biodiesel manufactured in Brazil must contain at least 1 percent of residual oils and greases (OGRs)." | 미반영 — 관련성·중복 검토로 보류 |

### 2026-09-03 · Oilseeds · India — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_New%20Delhi_India_IN2026-0047 (보고서 번호 IN2026-0047)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 미국 바이오연료 내수 수요 증가로 인도의 미국산 대두유 수입이 감소함 (내수 전용화→수출 여력 축소) | CE-022 | p.9 | "U.S. soybean oil imports, by contrast, have declined, reflecting higher freight costs and growing domestic demand for biofuels." | 반영 — CE-022 evidence 추가(후보 근거) |
| evidence | 대두유 할인으로 팜유 대비 경쟁력이 높아져 인도에서 팜유→대두유 대체가 예상됨 (스프레드 기반 대체 메커니즘의 역방향 사례) | CE-015 | p.9 | "This trend is reinforced by currently discounted global soybean oil prices, which make it a more economically competitive alternative to palm oil." | 미반영 — 관련성·중복 검토로 보류 |
| evidence | 인니·말레이 바이오연료 의무 확대→팜유 가격 상승은 지지하나, 결과는 인도의 대두유·해바라기유 수입 증가로 엣지의 'SBO 대체 수요 감소' 표기와 방향이 어긋나 검토 필요 | CE-002 | p.13 | "Rising palm oil prices, supported by expanding biofuel mandates in Indonesia and Malaysia, reduced its price" | 미반영 — 근거 불충분 또는 방향 불일치 |
| edge | 인도 대두 감산 → 국내 압착 감소 → 할인 대두유 수입 확대 → 글로벌 SBO 수요 증가 | 신규 | p.4 | "It is expected that India will bridge the resulting shortfall in edible oil supply by increasing imports of discounted soybean oil." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-09-03 · Oilseeds · Poland — Direct Versus Indirect Trade - Poland's Hidden Market for US Agricultural Exports
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Direct%20Versus%20Indirect%20Trade%20-%20Poland%27s%20Hidden%20Market%20for%20US%20Agricultural%20Exports_Warsaw_Poland_PL2026-0009 (보고서 번호 PL2026-0009)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|

### 2026-09-04 · Oilseeds · China - People's Republic of — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Beijing_China%20-%20People%27s%20Republic%20of_CH2026-0113 (보고서 번호 CH2026-0113)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 인니·말레이시아 바이오연료 의무 확대가 MY2026/27 팜유 수출 여력을 제약할 것이라는 Post 판단으로, CPO 내수 증가·수출 감소 고리를 직접 뒷받침함 | CE-002 | p.16 | "Expanding domestic biofuel mandates and El Niño–driven weather disruptions will likely constrain palm oil export availability from Indonesia and Malaysia in MY 26/27." | 미반영 — 관련성·중복 검토로 보류 |
| evidence | 러·우 전쟁에 따른 해바라기유 수출 차질로 인도가 대두유 수입을 늘린 사례로, 해바라기유 차단 → SBO 대체 수요 고리에 부합함 | CE-014 | p.16 | "India’s soybean oil imports climbed during the first half of 2026, due to export disruptions in sunflower seed oil caused by the Russia-Ukraine conflict" | 반영 — CE-014 evidence 추가(후보 근거) |
| evidence | 10% 보복관세로 민간 수요가 남미산으로 이동했으나 국영기업이 약정 물량을 계속 매입해 미국산 수입 급감으로 이어지지는 않음(부분 부합) | CE-011 | p.1 | "China’s current 10 percent retaliatory tariff on U.S. soybeans has led commercial buyers to rely on South American origins" | 미반영 — 근거 불충분 또는 방향 불일치 |
| edge | 미국·브라질 바이오연료 정책의 대두유 내수 흡수 → 중국의 대두유 수출 확대(인도 등) → 글로벌 대두유 수출 공급 일부 보완 | 신규 | p.16 | "China may become a more active soybean oil exporter in spot market when margins allow." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | 부산 합의(Busan agreement)에 따른 중국의 미국산 대두 연 25백만 톤 구매 약정 | 신규 | p.13 | "drive imports of U.S. soybeans to meet China’s commitment to but 25 MMT in the coming year" | 반영 — TERM-258 신규(status candidate) |

### 2026-09-14 · Oilseeds · Indonesia — Indonesia Issues New Halal Regulations with Trade Implications
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Indonesia%20Issues%20New%20Halal%20Regulations%20with%20Trade%20Implications_Jakarta_Indonesia_ID2026-0034 (보고서 번호 ID2026-0034)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 인니 할랄 인증 의무화(2026.10.17) → 가공 대두유 수입에 인증 비용·절차 부담 → 대인니 대두유 수출 제약 가능성 | 신규 | p.6 | "products derived from GE and non-GE raw commodities (e.g., corn tortillas, corn starch, corn/soy oil, soy protein isolate, and soy milk) need halal certification" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | 인니 할랄 포지티브 리스트 개정 BPJPH Decree No. 301/2026(BPOM 승인 GE 대두·옥수수 원물 인증 면제) | 신규 | p.3 | "genetically engineered (GE) seeds and resulting GE plants (e.g. soybean and corn) are exempt from halal certification" | 미반영 — 관련성·중복 검토로 보류 |

### 2026-09-18 · Oilseeds · Taiwan — Taiwan Further Extends Tariff and Business Tax Cuts for Selected Imported Agricultural Commodities
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Taiwan%20Further%20Extends%20Tariff%20and%20Business%20Tax%20Cuts%20for%20Selected%20Imported%20Agricultural%20Commodities_Taipei_Taiwan_TW2026-0030 (보고서 번호 TW2026-0030)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|

### 2026-09-23 · Oilseeds · Turkiye — Oilseeds and Products Semi-Annual
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Semi-Annual_Ankara_Turkiye_TU2026-0022 (보고서 번호 TU2026-0022)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 흑해 화물선 공격으로 러·우크라이나산 조해바라기유의 튀르키예 수입이 중단됨. 흑해 교란이 해바라기유 수출을 막는 고리를 확인함 | CE-014 | p.3 | "However, as of August 2026, these imports have come to a standstill due to the attacks on cargo vessels in the Black Sea region." | 반영 — CE-014 evidence 추가(후보 근거) |
| evidence | 대체 수요는 대두유가 아니라 해바라기씨 수입 확대와 흑해 서부·하천항 조달로 나타나고, 역내 소비자는 팜유·대두유보다 해바라기유를 선호함. SBO 대체 급증 고리는 확인되지 않음 | CE-014 | p.6 | "consumers prefer sunflower oil compared to cheaper alternatives such as palm and soybean oils." | 미반영 — 근거 불충분 또는 방향 불일치 |
| entity | 튀르키예 MY2026/27 해바라기씨·조해바라기유 TRQ(해바라기씨 1.25백만 톤 무관세 또는 조유 500,000톤 20%) | 신규 | p.3 | "open a tariff quota with a lower duty for 1.25 MMT tons of sunflower seed or an equivalent 500,000 MT of crude sunflower oil" | 반영 — TERM-259 신규(status candidate) |

### 2026-09-24 · Biofuels · Colombia — Biofuels Annual
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Biofuels%20Annual_Bogota_Colombia_CO2026-0011 (보고서 번호 CO2026-0011)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 글로벌 유지 가격 강세 → 팜유 생산국의 식용·수출 배분 확대 → 바이오디젤 원료 감소(의무 미달 생산) | 신규 | p.10 | "strong global oilseed prices drew a larger share of the record palm oil harvest toward food and export markets" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| evidence | 화석연료 기준가 상승이 바이오연료 생산자 가격을 끌어올린다는 서술이나, 팜유 기반·의무 고정 시장이라 SBO 산업수요 증가 고리와 직접 연결되지 않음 | CE-020 | p.5 | "a sustained increase in the fossil benchmark should lift domestic producer prices for both biofuels" | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |

### 2026-10-01 · Oilseeds · Malaysia — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Kuala%20Lumpur_Malaysia_MY2026-0013 (보고서 번호 MY2026-0013)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| entity | 말레이시아 B15 바이오디젤 의무(2026년 6월부터 단계 시행) | 신규 | p.4 | "The phased implementation of the B15 biodiesel mandate beginning in June 2026 has strengthened domestic palm oil demand" | 반영 — TERM-253 신규(status candidate) |
| edge | 말레이 B15 연간 시행 → 팜유 산업용 내수 증가 → 팜유 수출 감소(CE-002의 말레이 버전) | 신규 | p.5 | "Exports are projected slightly below the revised MY2025/26 estimate as higher domestic industrial consumption under the full-year implementation of the B15 biodiesel mandate increases competition" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| edge | 엘니뇨(시차) → 말레이 팜 단수 하락 → 2027년 팜유 공급 감소 | 신규 | p.3 | "Potential El Niño-related weather conditions pose downside risks to yields in 2027." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| evidence | 값싸고 풍부한 팜유가 말레이 국내 대두유 대체를 막고 있음. CE-015와 같은 방향이나 스프레드 수치가 없고 국내 시장 한정 사례임 | CE-015 | p.18 | "abundant and price-competitive palm oil limits broader substitution toward soybean oil" | 미반영 — 근거 불충분 또는 방향 불일치 |
| edge | 캐나다 대두의 대중국 수출 전환 → 동남아(말레이) 대두 조달 경쟁 심화 → 현지 압착·대두유 생산 감소 | 신규 | p.13 | "Canadian soybean exports to China increased to approximately 2.0 MMT from October through July in MY2025/26, compared with about 1.0 MMT" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-10-06 · Oilseeds · Vietnam — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Hanoi_Vietnam_VM2026-0043 (보고서 번호 VM2026-0043)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 베트남 압착 증설 → 대두유 생산·수출 증가 → 한국향 대두유 공급선 확대 | 신규 | p.18 | "Vietnam exported 179,000 metric tons of soybean oil globally, with South Korea as the main importer." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| edge | 베트남 대두유 국산화 → 식품용 팜유 대체 → 팜유 수입 감소 | 신규 | p.17 | "Post revises its estimate of palm oil for food use in both MY2025/26 and MY 2026/27 downward due to projected higher use of soybean oil." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| evidence | 탄탄한 대두박 사료 수요가 압착을 이끈다는 서술. CE-019 메커니즘(대두박 수요→압착 유인)을 반대 방향에서 확인함 | CE-019 | p.3 | "Soybean crushing is driven by robust demand for soybean meal for animal and aquaculture feed, as well as demand for soybean oil" | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| entity | 베트남 Decree 73/2025/ND-CP(옥수수·대두박 MFN 관세 철폐) | 신규 | p.16 | "Vietnam has eliminated the most-favored-nation (MFN) tariffs on corn and soybean meal." | 미반영 — 관련성·중복 검토로 보류 |

### 2026-10-07 · Oilseeds · Argentina — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Buenos%20Aires_Argentina_AR2026-0016 (보고서 번호 AR2026-0016)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 엘니뇨 → 아르헨 평년 이상 강우 → 대두 증산 → 압착·수출 가용분 확대 → 하락 압력(CE-006의 반대 국면) | 신규 | p.2 | "The increase is driven primarily by expectations for excellent yields under a developing super El Niño weather pattern" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| evidence | 유리한 압착 마진·가격에 가동률 90–95%로 압착 확대. CE-018 메커니즘(마진→가동률)을 반대 방향에서 확인함 | CE-018 | p.6 | "Crush has remained very strong in recent months, supported by favorable prices and solid demand." | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| evidence | 미·중 무역갈등으로 중국 수요가 미국에서 남미로 이동했음을 확인함(CE-011의 첫 단계) | CE-011 | p.8 | "when U.S.-China trade tensions redirected significant Chinese demand away from the United States and toward South American suppliers" | 미반영 — 관련성·중복 검토로 보류 |
| edge | EUDR 시행 → EUDR 준수 대두박 프리미엄(최대 50달러/톤) → 연말 아르헨 압착 극대화 → 대두유 부산물 공급 증가 | 신규 | p.7 | "EUDR-compliant product could command a premium of as much as $50 per ton once the requirements take effect" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| edge | 미국 RFS 수요 → 아르헨 대두유가 EU·캐나다 바이오디젤 경유로 우회 수출 → 아르헨 대두유 수출 구조 변화 | 신규 | p.10 | "Argentine soybean oil is processed into biodiesel, some of which is subsequently exported to the United States and qualifies under U.S. Environmental Protection Agency requirements" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-10-13 · Biofuels · Brazil — Bracing for Impact - How the 2026 El Nino Affects Brazil's Agriculture
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Bracing%20for%20Impact%20-%20How%20the%202026%20El%20Nino%20Affects%20Brazil%27s%20Agriculture_Brasilia_Brazil_BR2026-0040 (보고서 번호 BR2026-0040)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 마투그로수의 토양수분 부족이 대두 초기 파종(9월 7일 시작)을 늦출 수 있다고 함. 엣지의 첫 단계만 지지하고 선물 선반영 근거는 없음 | CE-007 | p.4 | "This lack of soil moisture may delay the initial soybean planting window (traditionally commencing September 7 in Mato Grosso)" | 미반영 — 근거 불충분 또는 방향 불일치 |
| evidence | 과거(2023~24) RS 홍수가 전국 인프라를 교란한 사례로, 수확기 이상기후→물류 차질의 선례임. 2026/27 실제 지연·가격 영향은 아직 서술되지 않음 | CE-009 | p.4 | "catastrophic flooding in Rio Grande do Sul in the South of Brazil severely disrupted national infrastructure" | 미반영 — 근거 불충분 또는 방향 불일치 |
| edge | 엘니뇨 → 브라질 대두 파종·수확 지연 → 사프리냐 옥수수 파종창 축소 → 옥수수 감산 → 사료(옥수수·대두박) 가격 불안 | 신규 | p.6 | "If irregular rainfall delays soybean planting, the harvest may also be delayed, narrowing the optimal window for sowing the second-season corn crop." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-10-14 · Biofuels · Spain — Spain Bioethanol Policy and Market 2026
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Spain%20Bioethanol%20Policy%20and%20Market%202026_Madrid_Spain_SP2026-0017 (보고서 번호 SP2026-0017)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| entity | 스페인 Royal Decree 611/2026(RED II 개정 이행, 2027년부터 GHG 감축 목표 병행) | 신규 | p.7 | "MITECO published Royal Decree 611/2026 for the Promotion of Renewable Fuels, partially transposing Directive (EU) 2023/2413." | 미반영 — 관련성·중복 검토로 보류 |

### 2026-10-16 · Oilseeds · European Union — Oilseeds and Products Update 
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update%20_Berlin_European%20Union_E42026-0084 (보고서 번호 E42026-0084)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| entity | EU-US 규정 2026/1455의 대두유 400,000톤 무관세 TRQ(2026-07-01 발효) | 신규 | p.22 | "this regulation creates 20 new tariff rate quotas (TRQs) for agricultural products, including a quota for 400,000 MT of soybean oil at 0 percent duty" | 반영 — TERM-255 신규(status candidate) |
| entity | EUDR 적용일 2026-12-30(Regulation 2025/2650) | CE-004 | p.20 | "the EU published Regulation 2025/2650 which delayed the EUDR’s entry into application until December 30, 2026" | 미반영 — 관련성·중복 검토로 보류 |
| evidence | EU 내 팜유 대체 수요가 대두유가 아니라 유채유로 향함. CE-004의 'SBO 대체' 경로는 이 보고서로 뒷받침되지 않음 | CE-004 | p.9 | "Dutch crushers are expected to use more rapeseed for oil production as palm oil becomes less attractive to EU producers and consumers." | 미반영 — 근거 불충분 또는 방향 불일치 |
| edge | EU 대두 고ILUC 분류 → EU 바이오연료 의무 산정에서 대두 배제 → EU 대두유 산업수요 감소(2026-07 의회 부결로 보류) | 신규 | p.20 | "rejected a delegated Commission-proposed act that classified soy as a high-indirect land use change (ILUC)-risk feedstock" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| edge | EUDR 시행 → 대두박 수입 프리미엄 → EU 사료 내 해바라기박·유채박 대체 확대 | 신규 | p.15 | "EUDR in December which may provide a temporary advantage in preferences towards sunflower (and rapeseed) due to price premiums on soybean meal imports" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-10-22 · Oilseeds · Brazil — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Brasilia_Brazil_BR2026-0045 (보고서 번호 BR2026-0045)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 바이오디젤 의무 상향으로 내수가 늘어 MY2026/27 대두유 수출이 15% 감소할 전망임 (내수 흡수→수출 잉여 축소) | CE-023 | p.12 | "The projected decline reflects the tighter supply availability due to a stronger domestic demand, supported by the anticipated increase in Brazil’s mandatory biodiesel blending rate." | 반영 — CE-023 evidence 추가(후보 근거) |
| evidence | 지정학 갈등에 따른 유가 상승이 국산 바이오연료 중요성을 높여 대두유 산업수요를 지지함 | CE-020 | p.10 | "Recent geopolitical conflicts have contributed to higher oil prices, increasing the importance of domestically produced biofuels as an alternative energy source." | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| evidence | 불규칙 강우가 파종보다 수확에 더 영향을 줄 수 있다는 현지 전망임. 실제 수확·수출 지연은 아직 일어나지 않음 | CE-009 | p.2 | "Post contacts have indicated that irregular rainfall patterns could have a greater impact on the harvest than on the planting season." | 미반영 — 근거 불충분 또는 방향 불일치 |
| edge | 중국 수입선 다변화 → 브라질 대중 대두 수출 둔화 + 압착 마진 개선 → 브라질 내수 압착 확대 → 대두유·대두박 공급 증가 | 신규 | p.10 | "a potential reduction in Brazil’s share of soybean exports to the People’s Republic of China (PRC), combined with more favorable processing margins" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-10-26 · Biofuels · Thailand — Biofuels Annual
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Biofuels%20Annual_Bangkok_Thailand_TH2026-0039 (보고서 번호 TH2026-0039)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 중동발 유가 상승에 따라 태국이 바이오디젤 혼합률을 올림. 원료가 팜유라 CE-020의 대두유 산업수요 경로와는 직접 맞지 않음 | CE-020 | p.7 | "Thailand raised its biodiesel blend from B5 to B7 to reduce oil imports and offset fuel price increases driven by conflicts in the Middle East" | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| entity | 태국 CPO 수출 허가제(2026-04-07부터 DIT 서면 승인 필요, 1년) | 신규 | p.16 | "Since April 7, 2026, no CPO exports have been permitted without written approval and permit from the DIT." | 미반영 — 관련성·중복 검토로 보류 |
| entity | 태국 SAF 의무(2026-01-01 시행, 2026년 1%에서 2036년 8%) | 신규 | p.7 | "Thailand has introduced a SAF mandate, effective January 1, 2026, with the DOEB overseeing its implementation." | 미반영 — 관련성·중복 검토로 보류 |
| edge | 엘니뇨 가뭄 → 태국 CPO 감산 우려 → CPO 비축 확대·내수 우선 → 태국 팜유 수출 여력 축소 | 신규 | p.15 | "has proposed a plan to increase national reserves of CPO by 20 percent to prepare for drought caused by El Niño" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-10-26 · Oilseeds · Mexico — 2026 Beef Cattle Genetics and Nutrition Roadshow in Mexico
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=2026%20Beef%20Cattle%20Genetics%20and%20Nutrition%20Roadshow%20in%20Mexico_Monterrey%20ATO_Mexico_MX2026-0053 (보고서 번호 MX2026-0053)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|

### 2026-10-30 · Oilseeds · India — Weak Southwest Monsoon and El Nino Threaten Winter Sowing
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Weak%20Southwest%20Monsoon%20and%20El%20Nino%20Threaten%20Winter%20Sowing_Mumbai_India_IN2026-0057 (보고서 번호 IN2026-0057)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 엘니뇨 → 인도 몬순·라비기 강수 부족 → 유지작물 파종·작황 위축 → 인도 식용유 수입 수요 증가 → 글로벌 SBO 수요 증가 | 신규 | p.2 | "potential El Niño conditions threaten to impact planting through higher temperatures, reduced soil moisture, and inadequate reservoir replenishment" | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-11-04 · Oilseeds · China - People's Republic of — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Beijing_China%20-%20People%27s%20Republic%20of_CH2026-0139 (보고서 번호 CH2026-0139)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 인니·말레이시아 바이오디젤 의무가 팜유 산지 공급 능력을 제약한다는 트레이더 견해로, CPO 내수 증가·수출 감소 고리를 뒷받침함 | CE-002 | p.16 | "biodiesel mandates in Indonesia and Malaysia, coupled with anticipated yield reductions for MY 26/27 driven by El Niño, will constrain the supply capacity" | 미반영 — 관련성·중복 검토로 보류 |
| evidence | 대두박 수요 증가 제한으로 MY2026/27 중국 압착이 보합 수준에 머문다는 전망으로, 대두박 수요 부진 → 압착 유인 감소 고리에 부합함 | CE-019 | p.7 | "basically flat compared to the estimate of 108 MMT for MY 25/26, reflecting limited growth in SBM demand" | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| edge | 2027년 슈퍼 엘니뇨 → 남미 대두 수출 가용량 제한 → 중국 등 수입국 조달 차질(엘니뇨 경로, 라니냐 기반 CE-006과 별도) | 신규 | p.12 | "Extreme weather events in 2027 such as Super El Niño may limit the exportable supply of soybeans from South American countries in MY 26/27." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | 중국 축산업·수의 제15차 5개년 계획(대두박 배합률 감축 캠페인 심화) | 신규 | p.9 | "the Plan proposes deepening the campaign to reduce the SBM inclusion rate in animal feed" | 미반영 — 관련성·중복 검토로 보류 |
| entity | 미·중 무역위원회(Board of Trade): 비민감 품목 300억 달러 MFN 관세 적용 권고, 압착용 대두는 검토 목록 제외 | 신규 | p.13 | "the White House announced the operationalization of the Board of Trade" | 미반영 — 관련성·중복 검토로 보류 |

### 2026-11-09 · Biofuels · Canada — Canada Proposes Changes to the Clean Fuel Regulation
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Canada%20Proposes%20Changes%20to%20the%20Clean%20Fuel%20Regulation_Ottawa_Canada_CA2026-0038 (보고서 번호 CA2026-0038)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 캐나다 CFR 북미 원료 크레딧 승수 → 캐나다 바이오디젤·재생디젤 생산 유인 확대 → 북미산 카놀라유·대두유 원료 수요 증가 → 미국 SBO 수출 여력 축소 | 신규 | p.3 | "U.S. agricultural feedstock producers could benefit from the proposed amendments as eligibility for the multiplier would require the use of North American feedstocks." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | 캐나다 청정연료규정(CFR) 북미 원료 크레딧 승수(개정안, 2026.1.1 소급, 의견 수렴 2027.1.14까지) | 신규 | p.2 | "The proposed amendments introduce a credit multiplier for the portion of liquid low-carbon intensity (CI) fuel and co-processed low-CI fuels produced in Canada" | 미반영 — 관련성·중복 검토로 보류 |

### 2026-11-20 · Biofuels · Malaysia — Biofuels Annual
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Biofuels%20Annual_Kuala%20Lumpur_Malaysia_MY2026-0012 (보고서 번호 MY2026-0012)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| entity | 말레이시아 B15 바이오디젤 의무(반도 지역, 2026년 6월 단계 시행) | 신규 | p.6 | "The B15 rollout began in June 2026, with implementation progressing in phases." | 반영 — TERM-253 근거로 병합(source_code) |
| entity | KLIA 국제선 SAF 1% 의무안(2030년으로 연기) | 신규 | p.7 | "On November 5, 2026, the Minister of Plantations and commodities confirmed that implementation would be delayed until 2030" | 미반영 — 관련성·중복 검토로 보류 |
| entity | 팜유-경유(POGO) 스프레드 지표: 팜 바이오디젤 경제성 판단 지표 | 신규 | p.13 | "A wider spread generally makes palm-based biodiesel less competitive against petroleum diesel, while a narrower spread improves the economics." | 미반영 — 관련성·중복 검토로 보류 |
| evidence | 경유 대비 CPO 가격 격차 축소로 바이오디젤 경제성이 개선됨. 다만 대상이 팜 바이오디젤이고 의무 물량은 가격과 무관해 SBO 산업수요 엣지와 직접 맞지 않음 | CE-020 | p.13 | "The narrowing and occasional reversal of the price differential during parts of 2026 improved the relative economics of palm-based biodiesel" | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| edge | 말레이 B15 단계 시행 → 국내 CPO 바이오디젤 수요 증가 → 팜유 수출 가용분 감소 가능성(단, MPOB는 수출 영향이 크지 않다고 평가) | 신규 | p.11 | "MPOB has indicated that Malaysia has enough crude palm oil production to support higher biodiesel blending without significantly affecting palm oil availability for export markets." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-11-24 · Oilseeds · India — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_New%20Delhi_India_IN2026-0064 (보고서 번호 IN2026-0064)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| edge | 엘니뇨 → 인도 몬순 불규칙 → 카리프 유지작물(땅콩·대두) 면적·단수 감소 → 인도 식용유 자급 축소 | 신규 | p.2 | "El Niño conditions reduced rainfall across key peanut-growing regions this season." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |

### 2026-12-03 · Oilseeds · Indonesia — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Jakarta_Indonesia_ID2026-0048 (보고서 번호 ID2026-0048)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | B50으로 팜유 내수가 11% 늘고 수출이 20% 줄 전망. CE-002의 앞 두 단계(CPO 내수 증가·수출 감소)를 명시적으로 뒷받침하며, 마지막 SBO 단계는 다루지 않음 | CE-002 | p.3 | "Post maintains its MY 2026/27 palm oil domestic use forecast at 25.3 MMT, 11 percent higher than 2025/26 on increased biodiesel use." | 반영 — CE-002 evidence 추가(후보 근거) |
| entity | 인도네시아 B50 바이오디젤 의무(2027년 내내 유지 전제) | CE-002 | p.3 | "This assumes the Government of Indonesia (GOI) continues its mandatory B50 biodiesel program (see ID2026-0033) through calendar year (CY) 2027." | 반영 — TERM-252 근거로 병합(source_code) |
| entity | 인니 DSI NADI 수출 검증 제도(2027-01-01 시행, 팜유 포함) | 신규 | p.4 | "the GOI announced that PT Danantara Sumberdaya Indonesia (DSI) will serve as a mandatory verification and clearance intermediary for key commodities, including palm oil." | 반영 — TERM-257 근거로 병합(source_code) |
| edge | 엘니뇨·양(+)의 IOD 가뭄 → 인니 팜유 감산 → 팜유 수출 감소 → 국제 식물성유 공급 축소 | 신규 | p.2 | "The main cause was an El Niño-induced drought in the key producing areas of Sumatra and Kalimantan." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| evidence | 경유가 바이오디젤보다 비싸져 자발적 혼합이 늘어남. CE-020과 같은 메커니즘이나 원료가 팜유라 SBO 산업수요와는 직접 맞지 않음 | CE-020 | p.3 | "Since May 2026, diesel prices have been higher than biodiesel prices, encouraging more voluntary blending." | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |

### 2026-12-03 · Oilseeds · Pakistan — Oilseeds and Products Update
원문: https://apps.fas.usda.gov/newgainapi/api/Report/DownloadReportByFileName?fileName=Oilseeds%20and%20Products%20Update_Islamabad_Pakistan_PK2026-0020 (보고서 번호 PK2026-0020)

| 유형 | 내용 | 연결 | 쪽 | 원문 인용 | 반영 여부 |
|---|---|---|---|---|---|
| evidence | 가금 사료 수요가 늘어 대두 수입·압착이 확대됨. 대두박 수요가 압착 유인을 좌우한다는 메커니즘의 역방향 사례이나, 대두유 생산 수치가 없어 적용은 보류함 | CE-019 | p.3 | "The expansion of poultry production remains the principal driver of soybean imports." | 미반영 — validated 엣지는 수정하지 않음(검증자 확인 대상) |
| edge | 정부의 밀 매입가 인센티브 → 유채 재배면적이 밀로 전환 → 유채 생산 감소 → 유채·카놀라 수입 증가 | 신규 | p.2 | "The decline is largely attributed to reduced planted area as farmers shift acreage to wheat." | 미반영 — 신규 엣지 제안(승인·도메인 검증 필요) |
| entity | 파키스탄 GE 카놀라 시장 접근 승인 | 신규 | p.3 | "A key development was the approval of market access for GE canola, which is expected to expand sourcing opportunities" | 미반영 — 관련성·중복 검토로 보류 |

---
*후보 판독: 보고서 원문 텍스트(쪽 표지) 대조. 반영분은 `python scripts/validate_semantic_layer.py --strict` 통과 후 커밋.*
