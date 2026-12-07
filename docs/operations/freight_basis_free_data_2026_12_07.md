# Freight and basis for soybean oil cargoes to Korea, using free data only (2026-12-07)

Scope: crude soybean oil (SBO), MR tanker parcels to Korea, using no paid data.
Labels: **CONFIRMED** means measured here. **INFERENCE** means reasoned or approximated. **DATA GAP** means we do not hold the data. **NOT COMPARABLE** means the series measure different things.
Status: analysis only. Nothing in this document is wired into the schedule.

## 0. Summary

1. **Voyage-cost formula built** (`src/forecasting/freight_estimate.py`, 14 unit tests, no network calls).
   - Base case: MR tanker, 40 kt parcel, time charter $25k/day, full ballast return, Incheon discharge.
   - US Gulf → Korea via Panama: 76–95 $/t (yearly means 2010–2026).
   - Rosario → Korea: 74–97 $/t. Santos → Korea: 71–93 $/t.
   - All formula outputs are INFERENCE.
2. **No free ground truth for tanker freight exists.** We do not hold a CFR-minus-FOB series for vegoil tankers.
   - The closest measurable proxy is the Korea customs CIF minus the US export unit value (GATS) two months earlier. That spread averages only −7 to +35 $/t, with a standard deviation of 48–89 $/t (2010–2016, n = 15–36 months). CONFIRMED.
   - This is far below any plausible freight cost, so the series is NOT COMPARABLE as a freight measure.
   - A walk-forward fit of that spread on the formula did not beat a plain 12-month average (MAE 38.3 vs 38.4 $/t). The formula therefore stays uncalibrated.
3. **We hold no free numeric FOB price for Argentine or Brazilian SBO** (DATA GAP).
   - The FAS oilseeds circular shows the IGC Up River, Paranaguá and US Gulf SBO FOB prices only as a chart.
   - Argentine FOB basis can only be backed out by subtraction: CIF Korea − CBOT(t−1) − formula freight − insurance. The result is −74 to −134 $/t in 2021–2025 (INFERENCE).
4. **Possible error in our own GATS data** (INFERENCE, owner should verify). The held GATS HTS 1507.10.0000 file shows near-zero US crude SBO exports from 2017 onward.
   - Korea customs shows 168–329 kt per year of US crude SBO imports in 2017–2020.
   - The likely cause is a 2017 split of the HTS code, which would leave our file covering only the legacy code.
   - If so, the earlier conclusion that Korea switched from crude to refined SBO imports in 2017 is a data artifact.
5. **Free platforms:**
   - US interior crude SBO cash and basis (AMS 3511 weekly, ¢/lb), Gulf/PNW soybean basis, grain ocean freight Gulf/PNW → Japan (monthly since 1996), daily bunker prices (since 2019) and Brent are free and tested from the runner.
   - The MARS API needs a key, which is UNSET.

## 1. How Platts builds FOB and CFR (methodology reference)

Source: S&P Global Platts specification guides held in `data/raw/S&P Global/Platts/`. They were converted to Markdown in a scratch directory and are not committed.

| Item | Platts convention | Locator |
|---|---|---|
| SBO Argentina FOB Up River | FOSFA 51 quality; parcels of 1,000 mt; Up River = San Lorenzo, Rosario, San Nicolás; loading one calendar month forward, rolling after the 20th; published in $/mt and as a points/lb basis to CBOT (100 points = 1¢) | Global Biofuels guide (Oct 2026) p.54 |
| SBO Brazil FOB Paranaguá | ANEC 81 quality; 1,000 mt; months M1 and M2, rolling after the 20th; $/mt and points/lb basis to CBOT | Biofuels p.54 |
| Shipment-month normalization (veg oils) | Prices outside the shipment month are "normalized to the median point of the shipment month" using forward structure | Biofuels p.54 (sunflower section; same block) |
| Quantity and location normalization | Off-spec size or location is normalized back to the basis | Biofuels pp.8–22 (pattern repeated per product) |
| CFR construction (grains) | CFR North East Asia = origin FOB Panamax + "X–Pyeongtaek Freight Cost Mo02 $/mt"; that freight = Platts DBF spot route (e.g. US Gulf–Qingdao 66 kt) ± a differential for spot vs forward-month structure | Grains & Oilseeds guide (Nov 2026) p.15, pp.24–25, pp.27–28 |
| Brazil crush margin | Meal × 0.78 + Oil × 0.195 − beans | Grains p.20 |
| Vegoil tanker freight | No vegoil tanker freight assessment appears in either guide we hold | DATA GAP |

Implications for the formula:

- **Basis convention.** FOB SBO is quoted as CBOT plus a basis in points/lb, so our basis outputs are expressed against CBOT.
- **Parcel size.** Platts assesses 1,000 mt FOB parcels, but the freight unit on a 40 kt ship is several parcels combined. Freight per tonne therefore depends on ship utilization (INFERENCE).
- **Timing.** CFR = FOB + forward-month freight. Our month-lag alignment follows the same logic.

## 2. lodfy.app/calculators

Checked directly in a browser (CONFIRMED).

- The page holds only a commodity trade calculator: CIF/FOB landed cost, broker fees and commission.
- Its CIF is simply price × quantity + freight/MT × quantity + insurance % of value, with freight entered by the user.
- There is no voyage, TCE, bunker, canal or distance calculator.
- The only thing we reuse is the structure CIF = FOB + freight + insurance.

## 3. Voyage-cost formula (Part A-a)

```
sea_days(nm)  = nm / (speed_kn × 24) × (1 + weather_margin)
total_days    = laden_days + ballast_share × ballast_days + port_days + canal_days × (1 + ballast_share)
fuel_t        = laden_days × cons_laden + ballast_share × ballast_days × cons_ballast + (port + canal days) × cons_port
freight $/t   = [TC × total_days + fuel_t × bunker $/t + canal_laden + ballast_share × canal_ballast + port_cost] / cargo_t
insurance $/t = CFR × r / (1 − r)
CIF           = FOB + freight + insurance
```

`ballast_share` sets how much of the empty return voyage the cargo pays for: 1 = the full return, 0 = a backhaul cargo covers it. It is the main lever we cannot measure.

### Coefficients and sources

| Coefficient | Value used | Source | Label |
|---|---|---|---|
| Distance US Gulf → Ulsan via Panama | 9,600 nm (config) | `config/route_scenarios.yaml`. Our own waypoint check gives NOLA→Ulsan 9,013 nm. NOAA *Distances Between US Ports* 2026 Table 1: NOLA→Panama 1,396/1,442 nm (https://nauticalcharts.noaa.gov/publications/docs/distances.pdf) | INFERENCE (config about 6% longer than waypoints) |
| Rosario → Ulsan via Cape | 12,000 nm | config. Waypoints: Recalada→Ulsan 11,869 + river 266 = 12,135 | INFERENCE |
| Santos → Ulsan via Cape | 11,400 nm | config. Waypoints 11,400–11,746 | INFERENCE |
| PNW → Ulsan | 4,720 nm (constant) | Waypoints: Columbia bar→Ulsan 4,501 + river about 85 | INFERENCE |
| Ulsan → Incheon | +480 nm | Waypoint great-circle sum 479 | INFERENCE |
| Cargo | 40,000 t | Fastmarkets S. America→India freight launched on a 40 kt basis (https://www.fastmarkets.com/commodity-prices/freight-south-america-west-coast-india-dollar-40000-tonnes-fm-frt-0048/) | INFERENCE for Korea parcels (actual Korea parcel size is a DATA GAP) |
| Speed | 13.0 kn (eco) | MAN ES, *Propulsion of 46–50k dwt MR tankers*: service speed 14.5 kn (https://www.man-es.com/docs/default-source/document-sync/propulsion-of-46-000-50-000-dwt-mr-tankers-eng.pdf) | INFERENCE (slow-steaming assumption) |
| Fuel laden / ballast | 21 / 19 t/day | MAN ES 14 kn: 21.6–25.3 t/day (Fig. 26). Poten 2014 table: 13 kn 17.7 (eco)–23.5 t/day (https://magazines.marinelink.com/Magazines/MaritimeProfessional/201409/page/12) | INFERENCE |
| Fuel in port | 5 t/day | No public MR figure found | DATA GAP (assumption) |
| Port days | 7 | Assumption | DATA GAP |
| Port costs, load + discharge | $100,000 | No public disbursement figures found for the US Gulf, South America or Korea | DATA GAP |
| Weather margin | 5% | Assumption | INFERENCE |
| Panama laden / ballast | $280k / $250k, 1 day each way | Argus Dec 2024: "$279,564.87 in transit fees" for an MR (https://www.argusmedia.com/es/news-and-insights/latest-market-news/2641684-trump-panama-tiff-highlights-rising-transit-cost). ACP Maritime Tariffs 2025: ballast pays 85% (https://pancanal.com/wp-content/uploads/2021/08/Post-publishing-Maritime-Tariffs-2025-2.pdf). Slot auctions cost extra: $508k average on 29 Jan 2024 (Argus) and about $150k in Mar–Apr 2026 (IntelliNews) | INFERENCE |
| MR 1-yr TC | Scenarios at 15k / 25k / 35k $/day | Teekay 2018: 13.5–13.75k. Argus 2019: about 15k. Norden end-2022: 32.5k. VesselsValue 2025: about 30.9k. Gibson Jun 2026: 26–28k (URLs in §8). We hold no monthly series | DATA GAP (series) |
| Bunker | Monthly VLSFO 20-port average from 2019; before that, Brent × 7.9 | agtransport `4v3x-mj86` and `b3w8-gxpm`. VLSFO/Brent ratio 2020-02–2026: median 7.90, IQR 7.62–8.16. Ship & Bunker Oct 2025 snapshot about 7.4 (https://shipandbunker.com/news/world/330384-bunker-prices-g20-vlsfo-index-drops-to-one-week-low) | CONFIRMED (ratio); INFERENCE (pre-2019 fill) |
| Insurance | 0.2% of CIF | Vendor range 0.10–0.60% (https://www.logrock.com/uncategorized/marine-cargo-insurance-rates/); no vegoil-specific rate found | INFERENCE |

### Formula outputs ($/t, Incheon)

All values are INFERENCE.

| Route | TC 15k, bunker 500 | TC 25k, bunker 650 | TC 35k, bunker 850 | Days, full round trip |
|---|---|---|---|---|
| US Gulf (Panama) | 62.1 | 86.6 | 112.8 | 76.8 |
| Rosario (Cape) | 58.1 | 87.2 | 118.6 | 91.0 |
| Santos (Cape) | 55.5 | 83.4 | 113.3 | 87.0 |
| PNW | 27.4 | 40.7 | 54.9 | 42.0 |

Cost split for US Gulf at TC 25k: hire 48.0, bunker 22.8, canal 13.2, port 2.5 $/t. Hire dominates, so the unknown TC history is the largest error source.

**Cross-checks** (none is a tanker vegoil rate):

| Comparison | Formula | Reference | Read |
|---|---|---|---|
| S. America → Asia SBO, May 2026 | 93 $/t (2026 mean, TC 25k) | "about $130/mt" (S&P via Hellenic Shipping News, https://www.hellenicshippingnews.com/?p=1132824) | INFERENCE: TC 25k is too low for 2026 |
| US Gulf → Japan, Panamax grain | 76–95 $/t | 28–70 $/t yearly (agtransport `ehs5-yac3`, CONFIRMED) | Panamax grain is cheaper per tonne than MR parcels; the two move together (correlation 0.66–0.69 with the formula) |
| SE Asia palm oil | n/a | 34–48 $/t short-haul (Fastmarkets 2023, ICIS 2013) | Short haul only |

## 4. Statistical calibration and back-test (Part A-b)

Method:

- Monthly residual R = Korea customs CIF (bulk HS 1507101000, ≥100 t lots) for an origin, minus a FOB-equivalent in month t−L.
- Walk-forward expanding window, refit each month: R ≈ a + b·X, with a minimum of 12 training months.
- Baseline: mean of the previous 12 observations, the same approach as the CIF−CBOT residual in `landed_cost.py`.
- Scratch scripts were run in the runner. Data: GATS 1507.10.0000 csv, `customs_gw` panel, CBOT settlement monthly, agtransport.

### 4.1 Lead-time alignment (CONFIRMED)

We correlated monthly GATS US→Korea volume at t with Korea customs imports from the US at t+L, for 2010–2016 with zero-filled months:

| Lag L | 0 | 1 | 2 | 3 |
|---|---|---|---|---|
| corr | 0.23 | 0.12 | 0.62 | 0.67 |

The best lag is 2–3 months. The config transit time is 45–50 days, so the extra month likely reflects US export reporting plus Korean declaration after discharge (INFERENCE). We use L = 2.

### 4.2 Data coverage problem (CONFIRMED and INFERENCE)

- **GATS file (CONFIRMED).** World exports under HTS 1507.10.0000 fall from 1.0 Mt (2016) to 4 kt (2017) and stay near zero through 2026. Korea customs records US crude SBO imports of 168, 229, 306 and 329 kt in 2017–2020.
- **Likely cause (INFERENCE).** US crude SBO moved to new 10-digit HTS lines in 2017, which our GATS download lacks. A usable US FOB-equivalent therefore exists only for **2010–2016**.
- **Months below 1,000 t.** These are excluded because tiny lots produce unit values of 1,000–3,000 $/t.

### 4.3 US results (2010–2016, L = 2)

| Target residual | n | Mean | Std | Raw formula MAE / bias (TC 25k) | Walk-forward period | Calibrated MAE / bias | Naive-12 MAE / bias |
|---|---|---|---|---|---|---|---|
| CIF − GATS UV (Korea-bound) | 17 | 34.8 | 86.4 | 63.9 / +48.8 | 2016-05..2017-02 (n=5) | 79.8 / +31.2 | 94.8 / +61.4 |
| CIF − GATS UV (non-NAFTA) | 36 | 3.1 | 47.8 | 82.8 / +82.1 | 2013-05..2017-02 (n=24) | 38.3 / +17.4 | 38.4 / +12.9 |
| Same, grain Gulf→Japan rate as regressor | 36 | — | — | 51.2 / +47.7 | 2013-05..2017-02 (n=24) | 39.1 / +12.9 | 38.4 / +12.9 |

All values $/t, CONFIRMED. With L = 1 the pattern is the same: non-NAFTA mean −6.9, calibrated MAE 49.6 vs naive 48.5.

Reading:

- **The residual mean is close to zero**, yet any plausible freight cost is 60–90 $/t. CIF minus the export unit value two months earlier does not isolate freight.
  - The Korean CIF reflects a contract price fixed at sale. The GATS unit value is the declared FAS value at export.
  - Both carry flat-price moves between fixing dates, and a partner can buy from a non-US origin in the same month.
  - On that basis the series is NOT COMPARABLE with freight.
- **Calibration adds nothing over the 12-month average** (38.3 vs 38.4). The fitted slope is unstable (b from −2 to +7 across windows).
- **Conclusion: keep the formula uncalibrated.** Report it as a cost-based range by TC scenario, not as a fitted estimate. The grain Gulf→Japan rate is the best free index of direction (correlation with the formula 0.66–0.69).
- **US FOB-equivalent basis** (non-NAFTA unit value − CBOT same month, 2010–2016): mean +89 $/t, median +82, std 86. Yearly means: 6 / 58 / 77 / 126 / 114 / 162 / 81. CONFIRMED arithmetic. This is broadly consistent with a positive Gulf crude-degummed basis (INFERENCE).

### 4.4 South America (no ground truth)

No numeric FOB price is held for either origin (DATA GAP), so the basis is implied by subtraction: implied FOB basis = CIF Korea − CBOT(t−1) − formula freight (Rosario or Santos, TC 25k) − 0.2% insurance.

| Origin | n | Period | CIF − CBOT(t−1) mean / median | Formula freight mean | Implied basis mean / median / std |
|---|---|---|---|---|---|
| Argentina | 186 | 2010-02..2026-07 | +49.6 / +64.1 | 86.1 | −38.5 / −18.6 / 117.7 |
| Brazil | 27 | 2011..2024 (sparse) | +129.8 / +75.9 | 87.0 | +40.1 / −15.8 / 211.2 |

All values $/t.

- **Argentine implied basis by year:**

  | Years | Implied basis ($/t) |
  |---|---|
  | 2010–2013 | −98 / −55 / −12 / −23 |
  | 2014–2020 | +24 / +32 / −23 / +27 / +39 / +10 / +87 |
  | 2021–2025 | −106 / −134 / −74 / −107 / −114 |
  | 2026 | −603 |

- The 2021–2025 discount is directionally consistent with press reports of Argentine SBO trading under CBOT, but no source series is held to test it (INFERENCE).
- The 2026 value reflects CBOT rallying faster than contracted CIF (pricing lag). It is not a basis level.
- These numbers carry every error in the freight formula. They are a plausibility check, not a measured basis.

## 5. Free platforms (Part B)

All test calls ran from the runner on 2026-12-07 and are CONFIRMED.

| Platform / dataset | What it is | Fields | Frequency / history | Access | Test call | For SBO to Korea, covers / does not cover |
|---|---|---|---|---|---|---|
| **USDA MyMarketNews MARS API** (`marsapi.ams.usda.gov/services/v1.2/reports/{slug}`) | JSON access to every AMS report and its archive | report rows by slug | per report; archives back to report start | **Key required** (free, HTTP basic auth). **Key UNSET** (checked `USDA_AMS_MARS_API_KEY`, `MARS_API_KEY`, `USDA_MARS_API_KEY`, `MYMARKETNEWS_API_KEY`) | 403 without a key | Covers: history of 3511, 3668, 3147 and 3148 as structured data. Does not cover: any Gulf export SBO price |
| AMS 3511 *National Grain & Oilseed Processor Feedstuff* (PDF) | Weekly interior processor offers | **Soybean oil: region, basis (points vs CBOT), price ¢/lb, FOB truck/rail** (IL, MN, IA, IN-OH) | weekly; current issue as PDF, archive through MARS/ESMIS | free PDF | 200; 4 Dec 2026 issue: IL 58.02–65.77¢/lb, basis −175Z to +600Z | Covers: US interior crude SBO cash and basis. Does not cover: Gulf FOB export, which needs a barge/rail spread on top |
| AMS 3668 *Monthly* version | Monthly average of the same | SBO price ¢/lb by region | monthly | free PDF | 200; IL monthly average 64.30¢/lb (year ago 50.53) | Same as 3511; better for monthly alignment with customs data |
| AMS 3147 *Louisiana & Texas Gulf Export Bids* | Gulf export elevator bids | soybeans, corn, wheat: basis ¢/bu, price, CIF barge | daily | free PDF | 200; soybean basis 113F–115F | Covers: Gulf **soybean** (bean) basis, a proxy for Gulf export tightness. Does not cover: oil |
| AMS 3148 *Portland Daily Grain Bids* | PNW export bids | basis, price | daily | free PDF | 200 | Same, PNW |
| agtransport `v85y-3hep` Grain Basis (Socrata) | Weekly basis by market (sourced from JO_GR850) | date, market_name, commodity, bid, futures_price, basis | weekly, 2007-01 to 2026-11 (28,468 rows) | no key | 200; Gulf-Louisiana soybeans 2026-11-27 bid 13.51 | Covers: free historical Gulf/PNW **bean** basis. Does not cover: oil |
| agtransport `ehs5-yac3` Vessel Rates | Grain ocean freight to Japan | gulf_to_japan, pnw_to_japan, spread ($/t) | monthly, 1996-01 to 2026-11 (371 rows) | no key | 200; Nov 2026: Gulf 72.83, PNW 39.75 | Covers: free freight-direction index. Does not cover: tanker or vegoil |
| agtransport `4v3x-mj86` Daily Bunker | VLSFO, MGO, IFO380 | $/t | daily, 2019-01 onward | no key | 200; 1 Dec 2026 VLSFO 816.50 | Covers: formula bunker input |
| agtransport `b3w8-gxpm` Brent | Brent spot | $/bbl | daily, 1987 onward | no key | 200 | Covers: pre-2019 bunker fill |
| agtransport `j6ns-hzra` | Quarterly soybean ocean rates, Brazil → China and Germany | $/t | quarterly, 2005 onward | no key | 200; Q2 2026 Santos→Hamburg 52.3 | Covers: South America freight direction (grain) |
| agtransport `g9w7-d2kh`, `rhmh-7rak` | US vs Brazil soybean landed-cost components | truck/barge/rail/ocean $/t | quarterly | no key | 200 | Covers: context only |
| AMS State Grain Reports (`ams.usda.gov/market-news/state-grain-reports`) | Index of about 35 state daily bid PDFs (3192 Illinois etc.) | bean/corn bids | daily | free | 200 | Covers: interior beans. Does not cover: oil |
| AMS Barge Grain reports | Downbound barge rates | — | weekly | free | (agtransport `deqi-uken` / `7spn-fbua` listed) | Covers: interior→Gulf leg for beans; useful only to rebuild a Gulf SBO price from interior quotes (INFERENCE) |
| FAS *Grain: World Markets and Trade* | Monthly circular | FOB export bid tables for grains | monthly | free PDF | 200 (40 pp) | Does not cover: oil |
| FAS *Oilseeds: World Markets and Trade* | Monthly circular | PSD tables (Table 09 SBO incl. Korea) + **IGC SBO FOB price chart (US Gulf, Up River, Paranaguá) — chart only, no numbers** | monthly | free PDF | 200 (37 pp); chart on p.4 | Covers: Korea SBO supply and demand, and direction of the three FOBs. Does not cover: a numeric FOB price (DATA GAP) |

Socrata note: the `api.us.socrata.com` catalog returned no results. `agtransport.usda.gov/data.json` lists all datasets.

### How Part B feeds Part A

1. **Bunker** (`4v3x-mj86`, `b3w8-gxpm`) → the formula's bunker input. Already used here.
2. **Grain freight to Japan** (`ehs5-yac3`, `j6ns-hzra`) → monthly direction index and calibration regressor, as in the §4 grain row.
3. **US FOB SBO**: AMS 3511/3668 interior price + barge spread (`deqi-uken`) gives an approximate Gulf crude SBO price (INFERENCE). This would restore a US FOB-equivalent after 2016, which GATS no longer gives us.
4. **Soybean Gulf/PNW basis** (`v85y-3hep`, 3147/3148) → origin-tightness feature. It is not an SBO price.
5. **FAS oilseeds circular** → Korea supply and demand. It gives FOB direction only.

## 6. Recommended collection plan

Nothing in this plan is scheduled. Every item is free.

| Priority | Item | Method | Note |
|---|---|---|---|
| 1 | agtransport `ehs5-yac3`, `4v3x-mj86`, `b3w8-gxpm`, `j6ns-hzra`, `v85y-3hep` (soybeans, Gulf/PNW only) | httpx Socrata, no key; monthly/daily append to parquet with `attach_asof()` | Release lag: vessel rates are monthly, so publication date ≈ next month (INFERENCE); record the observed fetch date |
| 2 | MARS API key → AMS 3511 + 3668 history (SBO rows) | Owner signs up at https://mymarketnews.ams.usda.gov (free account → API key). Proposed env name **`USDA_AMS_MARS_API_KEY`**, used via `os.environ` | Restores a US FOB SBO proxy after 2016 |
| 3 | GATS: download the post-2017 HTS lines for crude SBO (owner, manual GATS export) | Re-run the existing GATS parser | Fixes §4.2; re-check the earlier "2017 structural shift" note |
| 4 | AMS 3147/3148 daily PDF | Only if MARS is not available | Bean basis duplicates `v85y-3hep` |
| — | Monthly MR time-charter series | Not available free | DATA GAP: decide whether to buy, or keep the TC scenarios |

## 7. Data gaps and owner actions

**Data gaps:**

- Tanker vegoil freight (no ground truth).
- Monthly MR TC series.
- Port costs and port fuel.
- Numeric FOB SBO prices for Argentina and Brazil.
- Korea parcel size (only customs monthly totals, not bills of lading).
- US crude SBO exports after 2016 under the held HTS code.

**Owner actions:**

1. Create a free MyMarketNews account and set `USDA_AMS_MARS_API_KEY`.
2. Re-export GATS crude SBO under the post-2017 HTS lines.
3. Decide whether a paid TC or tanker freight series is wanted, or whether the TC scenarios are enough.
4. Approve or reject collection plan items 1–2.

## 8. Further sources (TC history)

- Teekay Jun 2018: https://www.teekay.com/wp-content/uploads/2018/06/Monthly-Tanker-Market-Insight-June-2018.pdf
- Argus 2019: https://argusmedia.com/en/news-and-insights/latest-market-news/1974872-imo-2020-pushes-up-term-rates-for-clean-tankers
- Norden end-2022: https://www.seatrade-maritime.com/tankers/norden-reports-highest-profit-in-its-151-year-history
- VesselsValue 2025: https://www.vesselsvalue.com/wp-content/uploads/2025/04/Sample_Maritime_Market_Watch_Tanker.pdf
- Gibson Jun 2026: https://www.gibsons.co.uk/report/gibson-weekly-projects-report-05-june/
- Panama auctions: https://www.argusmedia.com/en/news-and-insights/market-opinion-and-analysis-blog/weight-of-freight-panamax-locks-demand-auction-prices-jump ; https://www.intellinews.com/panama-canal-auction-prices-quadruple-as-hormuz-closure-reshapes-global-energy-flows-438478/
- Palm oil freight: https://fastmarkets.com/?p=36730 ; https://www.icis.com/resources/news/2013/11/08/9723077/se-asia-to-china-palm-oil-freight-rates-may-fall-on-weak-demand/
