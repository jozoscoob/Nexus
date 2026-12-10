# 대두유 구매팀 시황 리포트 템플릿 참고자료 조사

- 작성일: 2026-12-09 / 용도: 일간·주간·월간 HTML 메일(Gmail) 템플릿 설계 참고
- 범위: 공공·민간 시황 보고서 구조, 국내 자료, 메일 디자인/접근성, 한글 폰트·인코딩
- URL은 웹 검색 결과 또는 직접 조회로 확인한 것만 기재함. USDA 사이트(usda.gov, fas.usda.gov)는 자동 조회 시 403을 반환하여 검색 결과로만 확인함
- 표기: [확인] = 페이지 조회로 내용 확인, [검색] = 검색 결과 스니펫으로 확인, [추론] = 근거 기반 판단(직접 근거 없음)

---

## 1. 공공기관 보고서

### 1.1 USDA WASDE (World Agricultural Supply and Demand Estimates)
- URL: https://usda.gov/wasde , 파일 경로 예시 https://www.usda.gov/oce/commodity/wasde/wasde1125.txt , FAS 안내 https://www.fas.usda.gov/data/wasde
- 발행: USDA WAOB, 월간. 2026년 발표일은 1/12~12/10, 정오(12:00 ET) 발표 [검색]
- 형식: PDF·TXT·XML·Excel 동시 제공 [검색] → 자동 수집 시 TXT/XML 파싱 가능
- 차용 포인트
  - 월간 리포트의 "수급 밸런스표" 원형: 기초재고-생산-수입-국내소비(착유)-수출-기말재고, 전월 추정치 대비 변경분 병기
  - 기말재고율(stocks-to-use)을 핵심 KPI로 사용
  - 다음 발표일을 리포트 하단 "주요 일정" 섹션에 고정 기재(WASDE 직후 월간 리포트 발송 일정과 연동 권장)

### 1.2 USDA FAS "Oilseeds: World Markets and Trade"
- URL: https://www.fas.usda.gov/data/oilseeds-world-markets-and-trade , 아카이브 https://usda.library.cornell.edu/concern/publications/tx31qh68h?locale=en
- 발행: USDA FAS, 월간, WASDE와 같은 날 발표 [검색]
- 구성: 1면 헤드라인 요약(전 세계 유지종자 생산 전망 증감을 수치로 제시) → 국가별 생산·소비·재고·교역 표 → 가격 차트 [검색]
- 차용 포인트
  - 1면에 "이번 달 변경 사항" 한 단락 + 숫자 근거(전월 대비 증감량) 배치
  - 대두·대두박·대두유·팜유를 별도 표로 분리 → 구매팀은 대두유·팜유 표만 발췌해도 충분
  - 주요 수출국(미국·브라질·아르헨티나, 인니·말레이) 단위로 행 구성

### 1.3 USDA AMS Market News (일간)
- URL: https://mymarketnews.ams.usda.gov/viewReport/3668 (Monthly National Grain and Oilseed Processor Feedstuff Report), Central Illinois Soybean Processor Bids https://esmis.nal.usda.gov/publication/central-illinois-soybean-processor-bids?page=0
- 발행: USDA AMS Livestock, Poultry and Grain Market News. Central Illinois Soybean Processor Bids는 일간, 일리노이 Grain Bids(AMS_3192)는 일간 매입가·거래 보고서 [검색]
- 구성: 지역·품목별 가격 범위, 전일 대비 변화, 전년 동기 비교, 월간 가격 요약 [검색]
- 차용 포인트
  - 일간 KPI 표 컬럼 표준: 품목 | 현재가 | 전일 대비 | 전주 대비 | 전년 동기
  - 현물(cash) 가격과 선물 대비 베이시스를 함께 표기하는 방식
- 참고: 일리노이 착유공장 기준 대두유 가격을 인용한 farmdoc 기사 https://farmdocdaily.illinois.edu/wp-content/uploads/2025/10/fdd101325.pdf [검색]

### 1.4 FAO Food Price Index (FFPI) / 유지류 가격 업데이트
- URL: https://www.fao.org/worldfoodsituation/FoodPricesIndex/en [확인], 유지류 지수 설명 https://www.fao.org/markets-and-trade/commodities-overview/basic-foods/oilcrops-food-price-indices , 월간 "Oilseeds, Oils and Meals" 가격 업데이트 https://www.fao.org/markets-and-trade/publications/oilseeds-archive/en
- 발행: FAO, 월간(매월 초 금요일 중심)
- 구성 [확인]: 헤드라인 지수 → 전월 대비(포인트, %) → 전년 대비 → 2022년 3월 고점 대비 → 하위지수(곡물·식물성유지·육류·유제품·설탕)별 한 단락 원인 설명 → 차트·Excel/CSV 다운로드
- 2026년 11월 값: FFPI 132.0(전월비 −1.3%), 식물성유지 198.3(전월비 −0.5%, 전년비 +20.2%). 팜유 하락이 대두·해바라기·유채유 상승을 상쇄한 것으로 설명됨 [확인]
- 2027년 발표일: 1/8, 2/4, 3/5, 4/2, 5/7, 6/4, 7/2, 8/6, 9/3, 10/8, 11/5, 12/3 [확인]
- 차용 포인트
  - 증감을 "포인트 + %" 이중 표기, 전월·전년 두 기준 병기
  - 각 지수 옆 한 문장 원인 설명(driver) 형식 → 구매 리포트의 "가격 변동 요인" 칸으로 차용
  - 장기 고점 대비 위치 표시(현재가의 역사적 위치 파악)

### 1.5 FAO GIEWS FPMA
- URL: https://www.fao.org/giews/reports/fpma-bulletin , 도구 https://www.fao.org/giews/food-prices/price-tool/en/
- 발행: FAO GIEWS, 월간 Bulletin. 약 90개국 국내 식품가격과 국제 기준가격 수록 [검색]
- 차용 포인트: 국가별 "경보(warning)" 박스를 상단에 두는 방식 → 구매 리포트의 "리스크 알림" 박스(수출규제·관세·물류차질)로 차용

### 1.6 AMIS Market Monitor
- URL: 목록 https://www.foodsecurityportal.org/taxonomy/term/332 , 예시 https://www.foodsecurityportal.org/sites/default/files/2026-09/AMIS_Market_Monitor_September_2026.pdf
- 발행: G20 AMIS(FAO 등 국제기구 공동), 월간. 밀·옥수수·쌀·대두 중심 [검색]
- 구성: 1면 핵심 메시지 → 품목별 수급·가격 → 정책 동향 → 기획 기사(예: 2026년 4·5월호 호르무즈 사태와 비료시장) [검색]
- 차용 포인트
  - 1면 "Market Indicators" 성격의 요약 대시보드 + 짧은 결론 문장
  - 월간 리포트에 "이달의 이슈" 1건 심층 섹션 고정

### 1.7 MPOB (말레이시아 팜유청) 월간 통계
- URL: https://bepi.mpob.gov.my/ , 연간 통계집 https://prestasisawit.mpob.gov.my/storage/publication/Malaysian%20Oil%20Palm%20Statistics%202025,%2045th%20Edition.pdf
- 발행: 매월 10일 12:30(말레이시아 시간) 생산·재고·수출·수입·FFB 가격 발표 [검색]
- 언론 보도 형식 예: 2026년 10월 재고 362만 t(전월비 +3.15%), CPO 재고·가공유 재고 분리 [검색] https://www.thestar.com.my/business/business-news/2026/11/10/malaysia039s-palm-oil-stocks-rise-315-to-362mil-tonnes-in-oct---mpob
- 차용 포인트
  - 팜유 섹션 KPI: 생산 / 수출 / 기말재고 / 전월비 / 시장 예상치 대비(서프라이즈)
  - 매월 10일을 일정표에 고정, 발표 다음 날 일간 리포트에 "MPOB 결과 vs 예상" 행 추가
  - 언론 간 수치 불일치 사례가 있어 원자료(MPOB) 기준 표기 원칙 필요 [검색]

---

## 2. 민간·학계 보고서

### 2.1 OIL WORLD (ISTA Mielke) Weekly
- URL: https://www.oilworld.biz/ista-mielke [확인], 주간 샘플 헤드라인 예 https://www.oilworld.biz/p/weekly-dec-2
- 발행: 독일 ISTA Mielke, 일간·주간·월간·분기·연간. Weekly는 유지종자·유지·박류 수급·가격 예측 제공 [확인]
- 공개 헤드라인 형식: "수치 + 방향 + 원인" 한 문장(예: 미국 유지·UCO 순수입 사상 최고치, 바이오디젤 영향) [검색]
- 차용 포인트: 주간 리포트 헤드라인을 "숫자 포함 한 문장"으로 작성하는 규칙. 바이오연료 수요를 별도 동인으로 추적

### 2.2 S&P Global Commodity Insights (Platts)
- URL: 식물성유 가격 설명 https://www.spglobal.com/commodity-insights/en/pricing-benchmarks/assessments/agriculture/global-vegetable-oil-price-explained , 방법론 https://www.spglobal.com/commodityinsights/PlattsContent/_assets/_files/en/our-methodology/methodology-specifications/global-grains-oilseeds.pdf
- 차용 포인트: 가격 표에 "평가 기준(FOB/CIF, 인도 기간, 시점)"을 각주로 명시하는 방식. 구매팀 내부 가격(예: CIF 한국 환산가)에도 산출 기준 각주 필수

### 2.3 Fastmarkets Agriculture
- URL: 방법론 목록 https://www.fastmarkets.com/methodology/agriculture/?page=3 , 식물성유 사양 https://www.fastmarkets.com/uploads/2026/02/fm-ag-global-vegoils.pdf , 팜·라우릭유 https://www.fastmarkets.com/uploads/2026/11/fm-ag-global-palm-and-lauric-oils.pdf
- 내용: 팜유 등 평가 시점 런던 17시, 사양 범위 명시, 가격은 범위가 아닌 특정 시점 값 [검색]
- 차용 포인트: 리포트 내 모든 가격의 "기준 시각(KST/CT)"과 "종가/정산가 여부" 표기

### 2.4 farmdoc daily (일리노이대)
- URL: 예시 https://farmdocdaily.illinois.edu/2025/12/volatile-biofuels-demand-is-reshaping-the-price-relationship-between-soybean-and-palm-oils.html
- 내용: 대두유-팜유 가격 연동 약화(2020년 이후)와 바이오연료 수요 영향 분석, 착유마진·대두유 가치 비중 시리즈 [검색]
- 차용 포인트: 주간/월간 리포트에 "대두유-팜유 스프레드" 차트와 해석 한 단락. 기사 구성(핵심 결론 → 차트 1~2개 → 함의)을 심층 섹션 문체로 차용

### 2.5 CME Group Daily Bulletin / 정산가
- URL: 농산물 선물 섹션 https://www.cmegroup.com/daily_bulletin/current/Section03_Agricultural_Futures.pdf , 옵션 https://www.cmegroup.com/daily_bulletin/current/Section57_Soybean_Soymeal_Soyoil_SoybeanCrush_wheat_Options.pdf
- 내용: 월물별 정산가·거래량·미결제약정. 대두유(ZL) 정산가는 CT 13:14 전후 Globex 거래로 산정 [검색]
- 차용 포인트
  - 일간 표: 근월물 + 차근월 2~3개 월물, 전일 대비, 미결제약정 증감
  - 월물 간 스프레드(커브 형태: 백워데이션/콘탱고) 한 줄 표시
  - 한국 아침 발송 기준 "전일 CBOT 정산가" 기준 명시, 예비치(preliminary) 여부 확인

### 2.6 은행 리서치 일간
- ING THINK "The Commodities Feed": https://think.ing.com/tags/tag/Commodities%2BFeed/ [확인] — 평일 일간, 제목은 "The Commodities Feed: + 한 줄 시장 요약". 에너지·금속·농산물 순 짧은 단락 구조 [검색]
- Saxo (Ole Hansen): 예 https://www.home.saxo/en-gb/content/articles/commodities/grains-surge-as-usda-wheat-shock-meets-biofuel-driven-soy-demand-13052026 — 주간 성격, COT(투기적 포지션) 차트 활용 [검색]
- Rabobank: https://www.rabobank.com/knowledge/tag/011085254/oilseeds , 팜유 태그 https://www.rabobank.com/knowledge/tag/011321749/palm-oil — 월간 Agribusiness Monthly 형식, 공개 범위 제한 [검색]
- 차용 포인트
  - 일간 제목 = "날짜 + 한 줄 결론"(예: "[12/09 일간] 팜유 약세, 대두유 보합 — 관망 유지")
  - 단락당 3~4문장, 품목별 고정 순서
  - 주간 리포트에 펀드 순포지션(CFTC COT) 표 추가

---

## 3. 국내 자료

### 3.1 KREI 해외곡물시장정보
- URL: https://www.krei.re.kr/grain/page/268?pageIndex=1 (격월간지 게시판) [확인], 뉴스/브리핑 게시판 https://krei.re.kr/grain/page/265?pageIndex=1
- 발행: 한국농촌경제연구원. 「해외곡물시장동향」 격월간(2019년부터 월간→격월간), 최신 2026년 제15권 제5호(2026-11-12) [확인]. 일자별 "해외곡물시장 뉴스" 게시 [검색]
- 메뉴 구성 [확인]: 세계곡물 가격동향 / 수급동향 / 관련지표(BDI, FAO 지수, 국내수입단가, 밀·대두·옥수수 비상업 선물포지션) / 기후작황 동향
- 차용 포인트
  - 국내 독자 기준 용어·단위(원/톤, 국내수입단가) 사용 방식
  - 관련지표 묶음(BDI + FAO 지수 + 수입단가 + 펀드포지션)을 주간 리포트 "보조지표" 표로 차용
  - 기후작황(남미 파종·생육, 동남아 강수) 섹션을 주간에 배치

### 3.2 aT 식품산업통계정보(FIS) / KAMIS
- FIS: https://www.atfis.or.kr/ [확인] — 메인 메뉴에서 국제곡물 일일·주간 보고서 확인 불가(식품통계·트렌드 위주). 국제곡물 일일 보고 존재 여부는 미확인
- KAMIS: https://www.kamis.or.kr — aT 운영 국내 농산물 도·소매가격(평일 매일) [검색]. 대두유 구매 의사결정과 직접 연관이 낮아 템플릿에서 제외하거나 월간 "국내 식용유 소매가" 참고 행 정도로 한정 [추론]

---

## 4. 메일 디자인·접근성 가이드

### 4.1 정보 위계·서체 크기 [추론]
- 제목(리포트명+날짜) 20~22px 굵게 / 섹션 제목 16~18px / 본문 14px / 표 13~14px / 각주 11~12px
- 핵심 결론(구매 판단: 매수/분할매수/관망)은 1면 첫 박스, 본문보다 큰 글씨 + 배경색 박스

### 4.2 증감 색상 관례
- 한국: 상승=빨강, 하락=파랑이 일반적 관례 [검색] https://stockhub.kr/guide/reading-price-screen , https://economist.co.kr/article/view/ecn202305180016
- 미국·서구: 상승=초록, 하락=빨강(한국과 반대) [검색] https://view.asiae.co.kr/en/article/2026071309151503447 . 중화권·일본도 빨강=상승 https://www.benzinga.com/general/education/21/10/23258001/did-you-know-you-dont-want-to-be-in-the-green-if-youre-trading-in-china-japan-or-taiwan
- 권고: 국내 독자 대상이므로 빨강(▲)/파랑(▼) 채택. 빨강-파랑 조합은 적록색약도 구분이 쉬움 [추론, 4.3 근거]
- 구매팀 관점 주의: 가격 상승은 원가 불리를 뜻함. 색은 "방향"만 표시하고 "유불리"는 별도 열/문구로 표기(색 의미 혼동 방지) [추론]

### 4.3 색약 접근성
- WCAG 1.4.1: 정보를 색만으로 전달하지 말고 다른 시각 단서와 중복할 것 [검색] https://www.w3.org/WAI/WCAG21/Understanding/use-of-color
- 적록 조합은 가장 흔한 색각이상에서 구분이 어려움. 청-주황이 대표 대안이고 파랑이 가장 안정적인 색 [검색] https://www.tableau.com/blog/examining-data-viz-rules-dont-use-red-green-together , https://data.europa.eu/apps/data-visualisation-guide/accessible-colour-palettes
- 적용: 숫자 앞 부호(+/−)와 ▲▼ 기호 필수, 색은 보조. 시뮬레이터(Color Oracle 등)로 점검

### 4.4 대비(WCAG 1.4.3)
- 일반 텍스트 4.5:1 이상, 큰 텍스트(18pt 또는 14pt 굵게) 3:1 이상 [검색] https://www.w3.org/WAI/WCAG21/Understanding/contrast-minimum , https://webaim.org/articles/contrast/
- 적용: 흰 배경에서 순수 빨강 #FF0000은 4.5:1에 못 미침 → 진한 빨강(예: #C62828), 진한 파랑(예: #1565C0) 사용. 실제 비율은 WebAIM 체커로 확인 [추론]

### 4.5 HTML 메일 레이아웃
- 폭 600px 컨테이너(최대 650px) [검색] https://support.omnisend.com/en/articles/1061843-basics-of-email-html . Outlook은 Word 렌더링 엔진이라 table 레이아웃 + 인라인 CSS 필요 [검색] https://email.digital.nsw.gov.au/development/best-practices
- Gmail CSS 지원 [확인] https://developers.google.com/workspace/gmail/design/css
  - `<style>`은 `<head>` 안에 있는 것만 인정, 합계 16,384자 제한, 문법 오류 시 블록 전체 폐기
  - 답장·전달·붙여넣기·클리핑 시 `<style>` 제거 → 핵심 스타일은 인라인 필수
  - flex/grid/position/CSS 변수/box-shadow 미지원 → 다단은 `<table>`
  - `rgb(255 0 0 / 50%)` 같은 공백형 색 함수는 블록 폐기 유발 → `#hex` 또는 쉼표형 rgb()
  - `prefers-color-scheme` 미지원. 모바일 앱이 색을 반전할 수 있음 → `<meta name="color-scheme" content="light only">` 권고
- 다크모드: Gmail iOS 앱은 전체 반전, 웹은 본문 미변경 [검색] https://www.litmus.com/blog/the-ultimate-guide-to-dark-mode-for-email-marketers → 숫자·표를 이미지가 아닌 텍스트로 작성, 차트 PNG는 흰 배경+여백 포함
- 용량: Gmail은 약 102KB를 넘으면 메시지를 자름("메시지 전체 보기") [검색] https://www.emailonacid.com/blog/article/email-development/gmail-email-clipping/ → 일간은 HTML 최소화, 차트는 CID 첨부 또는 외부 이미지 링크
- 테스트: Gmail 웹/모바일, Outlook 데스크톱 실발송 확인 [검색](NSW 가이드)

---

## 5. 권장 템플릿 골격

### 5.1 일간 (평일 오전, 1스크롤 목표)
1. 제목줄: `[MM/DD 일간] 한 줄 결론 — 구매의견(매수/분할/관망)`
2. 핵심 요약 박스: 결론 1문장 + 근거 3개 bullet
3. KPI 표: 품목 | 종가 | 전일비(▲▼, %) | 전주비 | 기준(시각·거래소)
   - CBOT 대두유(근월·차월), CBOT 대두·대두박, BMD 팜유(3번째 월물), Brent/난방유(바이오연료 연동), USD/KRW, (가능 시) 운임지수
4. 가격 변동 요인: 품목별 1~2문장(FAO식 원인 서술)
5. 리스크 알림(해당 시만): 정책·관세·수출규제·기상
6. 오늘/이번 주 일정: WASDE, MPOB(10일), NOPA, EIA, FOMC 등
7. 각주: 데이터 출처·기준 시각·면책

### 5.2 주간 (금요일 또는 월요일)
1. 주간 결론 + 다음 주 구매 전략(분할 비율·목표가대)
2. 주간 KPI 표: 주말 종가 | 전주비 | 4주 고저 | 연초 대비
3. 차트 2~3개: 대두유·팜유 추이(13주), 대두유-팜유 스프레드, USD/KRW
4. 수급 포인트: 남미 작황/기후, 팜유 생산·수출(화물조사), 미국 착유(NOPA)
5. 보조지표(KREI식): BDI, CFTC 펀드 순포지션, FAO 지수, 국내 수입단가
6. 다음 주 일정 캘린더

### 5.3 월간 (WASDE·MPOB 이후)
1. 경영진 요약(½페이지): 월평균가·전월비·전년비, 다음 달 전망 범위, 구매 권고
2. 수급 밸런스표(WASDE/FAS): 대두·대두유·팜유, 전월 추정 대비 변경분
3. MPOB 결과 vs 예상, 인니·말레이 정책
4. 가격·원가: 월평균 CIF 환산가, 환율 영향 분해(가격 효과 vs 환율 효과)
5. 이달의 이슈 1건 심층(AMIS/farmdoc 형식)
6. 지난달 구매 판단 사후 점검(적중 여부)
7. 다음 달 일정 + 데이터 출처

---

## 6. Gmail용 한·영 sans-serif 폰트 스택

### 6.1 전제
- Gmail은 `@font-face`, `@import`, `<link>`를 제거하므로 웹폰트를 쓸 수 없음 [확인] https://developers.google.com/workspace/gmail/design/css
- caniemail: Gmail 데스크톱 웹은 @font-face 미지원(Roboto·Google Sans만 Gmail 자체 스타일로 사용 가능) [확인] https://www.caniemail.com/features/css-at-font-face
- Adobe: CJK 포함 웹폰트는 HTML 메일에서 사용 불가 [검색] https://helpx.adobe.com/kr/fonts/web/web-design-and-development/html-email.html
- Gmail 기본 폰트는 데스크톱 Arial, Android Roboto로 보고됨(벤더 자료) [검색] https://www.courier.com/blog/fonts-in-email-what-works-what-breaks-and-how-to-fix-it
- 결론: 수신자 OS에 설치된 시스템 폰트만 쓰임. "Noto Sans KR"은 웹폰트로 불러올 수 없어 로컬에 설치된 경우에만 적용됨

### 6.2 권장 스택
```css
font-family: 'Apple SD Gothic Neo', 'Malgun Gothic', '맑은 고딕', 'Noto Sans KR', 'Noto Sans CJK KR', Dotum, '돋움', Arial, Helvetica, sans-serif;
```
- 순서 근거
  - Apple SD Gothic Neo를 먼저: macOS/iOS 기본 한글 폰트. Mac에 MS Office가 있으면 Malgun Gothic도 존재할 수 있어, Apple을 앞에 두어야 Mac에서 기본 폰트가 유지됨 [추론]. 개발자 블로그도 같은 순서를 권장함 [검색] https://dev.to/agw76638/building-sleek-korean-web-pages-using-only-system-fonts-no-web-fonts-4ln6
  - Malgun Gothic + '맑은 고딕' 병기: Windows 기본 한글 폰트. 영문명·한글명 병기는 CJK 메일 실무 권장 사항 [검색] https://experienceleaguecommunities.adobe.com/adobe-marketo-engage-general-27/chinese-simplified-chinese-traditional-japanese-and-korean-email-fonts-147844
  - Noto Sans KR/CJK KR: Linux·일부 Android 로컬 설치 대비 [추론]
  - Dotum/돋움: 구형 Windows 대비 [검색](위 Adobe 커뮤니티)
  - Arial/Helvetica → sans-serif: 최종 대체 폰트. Android Gmail은 sans-serif를 시스템 한글 폰트로 연결함 [검색](dev.to)
- 대안: 영문·숫자를 Arial로 통일하려면 `Arial, 'Apple SD Gothic Neo', 'Malgun Gothic', …` 순서로 둠(Arial에 없는 한글 글자만 다음 폰트로 대체됨). 다만 한·영 기준선·굵기 차이가 생길 수 있어, 숫자 표가 많은 리포트는 한글 폰트 우선을 기본으로 함 [추론]
- 적용 방법
  - `font-family`를 `<body>`만이 아니라 각 `<td>`/`<p>`/`<span>`에 인라인 지정(Gmail 답장·전달·클리핑 시 `<style>` 제거) [확인] Gmail CSS 문서
  - 숫자 열은 `text-align:right` + 같은 폰트 유지. 고정폭 숫자는 `font-variant-numeric`(지원 불확실) 대신 정렬로 해결 [추론]
  - 따옴표 안 한글 폰트명은 파일이 UTF-8로 제대로 인코딩되어야 깨지지 않음(7절)

---

## 7. 메일 한글 깨짐(mojibake) 원인과 해결

### 7.1 원인
| 원인 | 증상 | 근거 |
|---|---|---|
| 본문 MIME `Content-Type`에 charset 누락 | 수신 측이 기본 인코딩(ASCII/Latin-1 등)으로 해석 → 본문 깨짐 | KLDP 사례 https://kldp.org/node/97112 [검색], RFC 2045 계열 |
| 선언 charset ≠ 실제 바이트(예: EUC-KR 바이트에 `charset=utf-8` 선언, 또는 반대) | 본문 전체 깨짐 | https://braindetox.kr/posts/unicode_utf8_encoding_basics.html [검색] |
| 제목·발신자명 헤더에 한글을 그대로(8bit) 넣고 RFC 2047 encoded-word 미사용 | 제목만 깨짐, 답장 시 깨짐 | RFC 2047 https://www.rfc-editor.org/rfc/rfc2047 [검색], KLDP 제목 깨짐 https://kldp.org/node/62 |
| 제목·본문 charset 불일치(제목 EUC-KR, 본문 UTF-8 등) | 일부 클라이언트·답장 시 깨짐 | https://kldp.org/node/60108 [검색] |
| `Content-Transfer-Encoding: 8bit`로 보냈는데 중계 서버가 8BITMIME 미지원 | 전송 중 바이트 손상 | https://mail.python.org/archives/list/mailman-developers@python.org/thread/VJIIKEQSEX6WIOTKD4LICCBOZ7XRICF6 [검색] |
| EUC-KR 사용 | 완성형 2,350자 밖의 한글(예: 똠, 뷁) 표현 불가 | 행안부 공공 정보시스템 한글 처리 가이드라인 https://m.korea.kr/expertWeb/resources/files/data/document_file/2010/%EA%B3%B5%EA%B3%B5%20%EC%A0%95%EB%B3%B4%EC%8B%9C%EC%8A%A4%ED%85%9C%20%ED%95%9C%EA%B8%80%20%EC%B2%98%EB%A6%AC%20%EA%B0%80%EC%9D%B4%EB%93%9C%EB%9D%BC%EC%9D%B8.pdf [검색] |
| HTML 템플릿 파일을 Windows 기본 인코딩(cp949)으로 읽고 씀 | Python `open()` 기본 인코딩이 로캘에 따라 달라 UTF-8 템플릿을 cp949로 읽으면 깨지거나 UnicodeDecodeError 발생 | https://docs.python.org/3/library/functions.html#open [추론: 한국어 Windows 로캘 기준] |
| HTML `<meta charset>` 누락 | 저장한 .html을 브라우저로 열면 깨짐. 메일 클라이언트는 보통 MIME 헤더를 우선 해석함 | [추론] |

### 7.2 해결 원칙
- 전 구간 UTF-8 통일: 템플릿 파일 → Python 문자열 → MIME charset → 제목 encoded-word
- 전송 인코딩은 base64 또는 quoted-printable(7bit 안전), 8bit 회피
- HTML `<head>`에 `<meta http-equiv="Content-Type" content="text/html; charset=UTF-8">` + `<meta charset="UTF-8">` 병기
- 발송 후 Gmail "원본 보기"로 `Content-Type: text/html; charset="utf-8"`, `Subject: =?utf-8?b?...?=` 확인

### 7.3 Python 코드
권장: `EmailMessage` + 기본 정책(헤더 RFC 2047 자동 처리) [확인] https://docs.python.org/3/library/email.examples.html , [검색] https://docs.python.org/ko/3/library/email.header.html
```python
from email.message import EmailMessage
from email.headerregistry import Address
from pathlib import Path
import smtplib

html = Path("daily.html").read_text(encoding="utf-8")   # cp949 기본값 회피
msg = EmailMessage()                                     # policy=email.policy.default
msg["Subject"] = "[12/09 일간] 팜유 약세, 대두유 보합 — 관망"  # str 그대로 → =?utf-8?...?= 자동
msg["From"] = Address("구매팀 시황봇", "bot", "example.com")  # 한글 표시명도 자동 인코딩
msg["To"] = "team@example.com"
msg.set_content("HTML 메일입니다. HTML 미지원 환경용 텍스트 요약.", charset="utf-8")
msg.add_alternative(html, subtype="html", charset="utf-8")   # multipart/alternative
# 확인: print(msg.as_string()[:800])  → charset="utf-8", CTE 확인
with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
    s.login(USER, APP_PASSWORD)          # 자격증명은 환경변수 등에서 주입
    s.send_message(msg)
```
레거시 API(`email.mime`, 기본 정책 compat32) 사용 시 [확인] https://docs.python.org/3/library/email.mime.html
```python
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.header import Header
from email.utils import formataddr

msg = MIMEMultipart("alternative")
msg["Subject"] = Header("[12/09 일간] 시황", "utf-8")              # RFC 2047 명시 인코딩
msg["From"] = formataddr((str(Header("구매팀", "utf-8")), "bot@example.com"))
msg.attach(MIMEText("텍스트 요약", "plain", "utf-8"))
msg.attach(MIMEText(html, "html", "utf-8"))   # charset 명시 → Content-Type+CTE(utf-8 기본 base64) 부여
```
- `MIMEText`는 charset을 명시하면 Content-Type charset과 Content-Transfer-Encoding 헤더를 함께 설정함 [확인](email.mime 문서)
- `email.charset`의 UTF-8 기본 본문 인코딩은 base64이며 `add_charset`로 QP 등으로 바꿀 수 있음 [검색] https://mail.python.org/pipermail/python-bugs-list/2011-July/143386.html
- Gmail API 사용 시: `base64.urlsafe_b64encode(msg.as_bytes()).decode()`를 `raw`로 전달 → MIME 구조·charset 유지 [추론]
- 피해야 할 패턴: 제목에 `.encode('euc-kr')` 바이트 삽입, `MIMEText(html, 'html')`에 EUC-KR 문자열 혼용, 템플릿 파일을 ANSI(cp949)로 저장

---

## 8. 한계
- USDA 페이지 직접 조회 불가(403)로 WASDE/FAS 구성은 검색 스니펫 기반임
- aT FIS의 국제곡물 일일·주간 보고서 존재 여부 미확인
- Oil World·Platts·Fastmarkets·Rabobank 본문은 유료·제한 공개라 공개 설명 수준만 반영함
- Gmail 기본 폰트·한글 대체 동작은 Google 공식 문서 근거가 없음 → 실발송 테스트(Windows Gmail 웹, macOS, iOS/Android Gmail 앱) 필요
