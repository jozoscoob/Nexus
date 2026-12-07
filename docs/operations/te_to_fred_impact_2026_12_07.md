# Trading Economics → free sources: impact and mitigations (2026-12-07)

Context: the owner will not resubscribe to Trading Economics (TE). Policy: free sources first, else a formula
from data we already hold, no new subscriptions. TE API calls are off since 2026-12-03 (`TE_API_ENABLED` unset on
the runner); five FRED series are collected daily since 12-03.
Labels: CONFIRMED (measured on the server runner, 2026-12-07) · INFERENCE · DATA GAP · NOT COMPARABLE.
Scripts used (not committed): scratch `te_fred_a.py` (FRED metadata, lags, back-test), `te_fred_b.py` (G1 r/rank,
alert replays), `te_fred_c.py` (free-source probes, proxies). G1 replica reproduces the 12-05 G1 report exactly
(TE_HEATING_OIL r = −0.230, rank 2), so the rank numbers below are on the same basis.

## 0. Four findings that change the 12-03 picture (all CONFIRMED)

1. **PSOILUSDM is IMF soybean oil, not palm oil.** FRED title "Global price of Soybeans Oil"; it equals the CBOT ZL
   monthly mean (level gap 0.0%, return correlation 0.99). The 12-03 back-test row "Palm vs PSOILUSDM (14.0%, 0.67)"
   compared palm with soybean oil. The palm twin is **PPOILUSDM**: level gap 1.9%, return correlation **0.96**
   (202 months). The 12-03 doc (`paid_data_alternatives_2026_12_03.md`) and the task brief need this correction.
2. **FRED Brent/WTI never reach G1.** `fetch_fred_series` keeps `realtime_start` for `FRED_NO_VINTAGE` series. A
   standard FRED request returns the request date there, so all 4,280 Brent rows from 2010 carry
   `release_time = available_at = 2026-12-04`. Feature-mart coverage of `feat_DCOILBRENTEU`, `feat_DCOILWTICO`
   (and `feat_VIXCLS`) = **0 rows**. The swap is in the raw data but invisible to G1 and to any back-test.
3. **The palm proxy already held has look-ahead.** `CPO_GLOBAL_USD_MT_PROXY` (PPOILUSDM via
   `commodity_connector.py`) matches as-of rule `"CPO"` (immediate), so the October value is "available"
   2026-10-01. It was really published 2026-11-30. It also starts in 2017 (mart coverage 0.56 → excluded from G1).
4. **Daily FRED oil is ~5 days late, not 1.** ALFRED first-release dates (Aug–Dec 2026, 84 obs):
   DCOILBRENTEU/DCOILWTICO/DDFUELNYH/DGASNYH/DHHNGSP: median 5 calendar days, p90 7, max 8 (EIA publishes
   weekly). `asof.py` rule `DCOIL` says lag 1 day.

Also found (not caused by the switch, but it changes what the switch does):
- G1 `_load_all_parquets` globs `data/raw/**/*.parquet` **and** `data/raw/*.parquet`, so top-level files load
  twice (TE rows 202,522 = 2 × 101,261; BDI z-score "n=8470" = 2 × 4,235). On the TE BDI history the doubled
  series gives 444 breach days against 392 single.
- BDI alert "freshness" uses `ingested_at`. `manual_parsers` re-parses the xlsx daily (last 2026-12-05 22:00), so
  BDI shows as fresh while its content stops on 2026-11-19.
- `scripts/normalize_te_units.py` runs in no job, and DEXUSEU/DEXCAUS/DEXINUS are not collected. As a result
  `te_commodities_usd_mt.parquet` does not exist on the server, the procurement "substitute oils" axis is empty
  there, and the landed-cost TE fallback has no file.
- `landed_cost.load_bdi_z()` reads the mart first, and the mart ends 2025-12-31 (M-008 window). The freight regime
  is therefore as of 2025-12-31 whatever TE does.

## 1. The TE series held (26, not 14)

The files under `data/raw/Trading Economics/Markets/Commodities/` hold **26 series** (8 agricultural,
10 energy, 2 industrial, 6 indices). The server parquet has all 26. The last date is **2026-11-19** for most
(GSCI 2026-09-22, TTF 2026-09-10, DAP 2026-09-11). No newer owner upload exists locally (xlsx mtime 11-19).
"14 commodities" in the brief does not match the files.

## 2. Where TE_* is used

| Consumer | TE codes | Role |
|---|---|---|
| G1 ranking (`variable_importance_g1.py` via mart, window 2010–2025) | all 26 as `feat_TE_*` (+ret/z90) | Top-25 TE: HEATING_OIL #2, GASOLINE #4, BRENT #11, WTI #14 (of 1,165 predictors) |
| G1 alerts `_check_structural_breaks` | TE_BDI → BDI fallback | BDI_ZSCORE (D-015 Phase A core). The CPO_SBO_SPREAD threshold 175 is declared but has no live check (status_missing) |
| Structural indicators (`structural_indicators.py`) | TE_PALM_OIL+DEXMAUS, TE_HEATING_OIL, TE_SOYBEANS | STR_SBO_PALM_SPREAD (G1 #13), STR_BOHO_SPREAD, STR_OIL_VALUE_SHARE |
| Analogue G1 (`analogue_g1.py`) | TE_BDI__z90, TE_PALM_OIL__z90, related-code lists | State matching for BDI_ZSCORE and CPO_SBO_SPREAD |
| G1 reliability (`g1_reliability.py`) | TE_BDI | Freshness, H5 analogue default |
| Landed cost (`landed_cost.py`) | feat_TE_BDI → TE_BDI | Freight regime (z 90) |
| Procurement alternatives | TE_PALM_OIL, TE_RAPESEED, TE_SUNFLOWER_OIL (usd_mt file) | Substitute-oil axis, SBO−CPO 175 |
| Data readiness (`data_readiness.py`) | TE_PALM_OIL (item ②), TE_BDI (item ④) | Coverage of the 2010–2025 window |
| Daily brief / move attribution / g2_preview | HO, soy, palm, canola (regression); Brent, gasoline, corn, wheat, BDI (reference); palm and BOHO parity | Market table, daily move attribution, parity bands |
| G2 band model (`band_backtest`, `g2_band_method_compare`) | none | No TE input (CONFIRMED by grep) |

## 3. Summary table

Ranks are G1 |r| with target_ret20, 2010–2025 (1,165 predictors). "As-of" = FRED value usable only after its
real or measured publication lag.

| Series | Used for | Effect | Quantified impact | Mitigation | Status |
|---|---|---|---|---|---|
| Heating oil | G1 #2, BOHO, move attribution, parity | − now (no feed since 11-19); ≈0 once a twin is added | DDFUELNYH: gap 0.8%, daily ret r 0.86, monthly 0.96; as-of r −0.227 (#4 vs #2). DHOILNYH r −0.228 (#3). HO=F (yfinance) = TE exactly (ratio 1.0000, r 0.94) | Add DDFUELNYH and DHOILNYH (EIA, free) with a 5–6 business-day lag; HO=F optional for same-day | Proposed |
| Gasoline (RBOB) | G1 #4, reference | − now; ≈0 with twin | DGASNYH: gap 2.9%, r 0.77 daily / 0.91 monthly; as-of r −0.224 (#4, unchanged). RB=F = TE | Add DGASNYH | Proposed |
| Brent | G1 #11, brief | − (bug: 0 mart rows); ≈0 after fix | Spot vs front-month: gap 1.3% (last 250 d ratio 0.969), r 0.78 daily / 0.95 monthly; as-of r −0.182 (#12–14). Lag 5 d vs 1 d | Fix release_time bug; lag rule 5–6 bd; BZ=F identical if same-day needed | Proposed |
| WTI | G1 #14 | − (same bug); ≈0 after fix | gap 0.2%, r 0.94 daily / 1.00 monthly | Same fix | Proposed |
| Palm (Bursa, MYR) | SBO–palm spread #13, analogue, substitutes, brief, readiness ② | − daily detail; + monthly twin is very close | PPOILUSDM: gap 1.9%, r 0.96 monthly. Spread >175 state: 87% daily agreement (as-of), 96.4% same-month; onset lag median 5 d (37 episodes). Lost intramonth range: median 9.3%, p90 17.9%. FRED spread r −0.238 vs TE −0.182 (monthly step: treat as a caution, not a gain) | Daily: CPO=F (CME USD Malaysian CPO calendar) via yfinance: ratio 0.997, r 0.65 daily / 0.74 weekly / 0.96 monthly, z90 r 0.97, spread r −0.188. Monthly: move PPOILUSDM to the economic connector (ALFRED dates, 2010–) and stop the period-start stamp | Proposed |
| Rapeseed (Euronext seed) | substitutes ("유채유"), brief, g2_preview | − no free twin for the seed; + for the oil row | PROILUSDM is oil: gap 43.6%, r 0.50 (NOT COMPARABLE as a seed twin). Canola→EUR formula: r 0.63 daily / 0.69 monthly. G1 best #409 | Freeze TE seed; use PROILUSDM for the "유채유" (oil) row, which is the right product; Euronext page is bot-protected (not bypassed) | Proposed |
| Canola (ICE) | move attribution factor, brief | − no free daily | RS=F on Yahoo returns 0 rows (delisted). G1 #527 | Drop canola from the attribution regression (palm, HO, soy remain); frozen history; ICE data is a separate Databento dataset (owner cost decision) | Proposed |
| Sunflower oil (INR/10 kg) | substitutes, g2_preview, analogue | − daily→monthly; + PSUNOUSDM__chg12m is already G1 #5 | gap 10.8%, r 0.80 monthly (174 m); last 24 m ratio 0.981 | Use PSUNOUSDM (collected); freeze TE | In place |
| Soybeans (CBOT) | oil value share, attribution, G1 #65 | − daily now | PSOYBUSDM = CBOT (gap 0.0%, r 0.98) monthly; ZS=F = TE (r 0.95) | ZS from the Databento GLBX dataset already used for ZL (do not run; owner) or ZS=F | Proposed |
| Corn / wheat | G1 #69 / #402, reference | small − | IMF monthly r 0.90 / 0.85; ZC=F, ZW=F reachable | IMF monthly (add PMAIZMTUSDM, PWHEAMTUSDM) or GLBX | Proposed |
| Sugar | G1 #338 | ≈0 | PSUGAISAUSDM gap 0.0%, r 0.96; SB=F r 0.99 | IMF monthly | Optional |
| BDI | G1 alert BDI_ZSCORE, analogue, landed-cost regime, readiness ④, brief | **− largest, no free twin** | 39 z>2 episodes 2010–26 (2.3/yr, median 9 d). With monthly upload: median 24 d delay, 27/39 episodes over before visible. BDRY ETF: z r 0.70, weekly ret r 0.69, but only 7/21 episodes hit, 28 false alarms | Freeze and label "as of last upload"; fix freshness to content date; BDRY as context only; daily BDI needs a Baltic licence (DQ, owner) | Owner decision |
| US natural gas | G1 #325 | small − | DHHNGSP r 0.20 daily / 0.74 monthly | DHHNGSP (low priority) | Optional |
| EU gas (TTF) | G1 #140 | ≈0 monthly | PNGASEUUSDM r 0.85 monthly; TTF=F r 0.99 | IMF monthly | Optional |
| UK gas (NBP) | G1 #101 | small − | TE UK vs TE EU gas r 0.91 daily / 0.96 monthly | Proxy with EU gas | Optional |
| Coal | G1 #171 | ≈0 monthly | PCOALAUUSDM r 0.98 monthly; MTF=F ended 2025-12-26 | IMF monthly | Optional |
| Naphtha | G1 #31 | small − | vs Brent: r 0.51 daily, 0.90 monthly, 0.97 log-level | Brent carries the same factor | Accept |
| Ethanol | G1 #86 | − | vs gasoline r 0.09 daily / 0.39 monthly (weak) | DATA GAP; Chicago ethanol swap on CME (GLBX, INFERENCE) | Owner decision |
| GSCI / CRB | G1 #32 / #52 | small − | ^SPGSCI vs TE GSCI r 0.99 daily; CRB vs GSCI r 0.96 | ^SPGSCI (yfinance) for both | Optional |
| EU carbon | G1 #808 | ≈0 | KRBN ETF r 0.86 daily (global basket) | Accept loss | Accept |
| Container freight (CFI) / Drewry WCI | G1 #120 / excluded (cov 0.05) | small − | SSE and Drewry pages reachable (200), weekly | Parser later if needed (check terms) | Optional |
| Urea / DAP | excluded from G1 (cov 0.40/0.41) | ≈0 | No FRED series (PUREAUSDM → 400) | World Bank Pink Sheet monthly (CC BY 4.0) | Optional |

## 4. Effects by dimension

| Dimension | + / − | Evidence |
|---|---|---|
| Coverage | − | 26 daily TE series → 5 FRED series collected; one (PSOILUSDM) is soybean oil, not a substitute. Free twins exist for 20 of 26 (table above); none for BDI, canola, rapeseed seed or ethanol (CONFIRMED probes) |
| Frequency | − | Palm, sunflower, rapeseed oil: daily → monthly. Brent/WTI/HO/gasoline stay daily (EIA) |
| Timeliness | − | TE API ~1 day. EIA daily via FRED: median 5 calendar days (p90 7, max 8). IMF monthly: median 15.5 days after month end (range 3–175; the October value came 30 days after). Live IMF value is 1.5–2.5 months old |
| Unit / contract | − (small) | Front-month futures (TE) vs spot assessments (EIA: Brent Europe, NYH) vs monthly averages (IMF). Brent last-250-day ratio 0.969 (backwardation). Monthly averages hide a median 9.3% intramonth palm range |
| History length | + | FRED IMF from 1992, EIA from 1986–2006, vs TE from 2010 |
| Licence / terms | + | EIA data is public domain (https://www.eia.gov/about/copyrights_reuse.php); IMF primary commodity prices are free with attribution (https://www.imf.org/en/About/copyright-and-terms); FRED API terms: https://fred.stlouisfed.org/docs/api/terms_of_use.html (INFERENCE: summaries of these pages, not legal advice). TE is subscription data, treated as stats-only for Codex (SPEC Q2). yfinance is unofficial; Yahoo terms limit use (INFERENCE) |
| Automation reliability | + | TE API had throttling stops (409/429, `Trading Economics/.../README.md`). FRED delivered on all 3 runs since 12-03 (12-03/04/05 files each hold 4,280 Brent rows, CONFIRMED). Stooq now serves a JavaScript bot check (not bypassed); Bursa and the CME page return 403 |
| G1 ranking (history) | ≈0 for now | The mart window ends 2025-12-31 and the TE history stays, so today's ranking does not change. Swapping to twins moves heating oil #2→#3/4, gasoline #4→#4, Brent #11→#12–14 (as-of, CONFIRMED). Only after the window is extended do TE features go blank from 2026-11-20 (19-day ffill cap) |
| G1 alerts | − | BDI_ZSCORE freezes at 11-19 (last z −0.18) and still shows as fresh. The SBO–palm 175 state with PPOILUSDM agrees 87% daily / 96.4% monthly |
| G2 inputs | − (small) | The band model has no TE input. Landed-cost regime already as of 2025-12-31; substitute axis already empty on the server; g2_preview palm/BOHO parity stale since 11-19 |
| Daily brief | − | 10 CBOT sessions after 11-19 (to 12-04) have no factor data for move attribution; palm MYR and BDI rows stale |

## 5. Mitigations (concrete)

Ordered by value per effort. None is applied: each touches pipeline code, so the parent session decides.

1. **Fix the no-vintage `release_time`** (`economic_connector.fetch_fred_series`). For series in
   `FRED_NO_VINTAGE`, drop `realtime_start` so `asof.py` estimates the date. Then set rule `DCOIL` to
   `lag_days=6` (≥ the 8-calendar-day max measured). Brent, WTI and VIX then enter the mart.
2. **Add the energy twins** to the FRED list and to `FRED_NO_VINTAGE`: DDFUELNYH, DHOILNYH, DGASNYH (optionally
   DHHNGSP). Add as-of prefixes `DDFUEL`, `DHOIL`, `DGAS` with the same lag. Point
   `structural_indicators.STR_BOHO_SPREAD` and move attribution "energy" at `TE_HEATING_OIL → DHOILNYH` (splice
   ratio 1.025) or DDFUELNYH (0.984).
3. **Palm monthly done right**: fetch PPOILUSDM in the economic connector (ALFRED first-release dates, from 2010).
   Either give `CPO_GLOBAL_USD_MT_PROXY` a monthly rule (day 15 of M+1 or later) or retire it. Correct the palm row
   of the 12-03 doc (PPOILUSDM, 1.9%, 0.96).
4. **Palm daily**: CPO=F (CME USD Malaysian CPO calendar futures, cash-settled against Bursa) via yfinance.
   It is free and unofficial. The same contract is a CME Globex product, so it is in the GLBX.MDP3 dataset
   already used for ZL (INFERENCE). Pulling it costs usage, so the owner decides; do not run the job. MPOB pages
   answer 200 (a free daily local CPO price; parser not built; terms to be checked).
5. **FX for unit conversion**: collect DEXUSEU, DEXCAUS, DEXINUS and add `normalize_te_units.py` after
   `ingest_te_xlsx.py` in `manual_parsers`. That restores the substitute-oil spreads and the landed-cost fallback.
6. **G1 hygiene**: judge BDI freshness by the content date (max `price_date`), not `ingested_at`. De-duplicate
   the parquet glob.
7. **Freeze TE as the back-test reference**. Keep `te_commodities_historical.parquet` and the xlsx; record end date
   2026-11-19. Splice only like-for-like at overlap, scaling FRED to the TE level with the median TE/FRED ratio
   over the last 250 trading days (daily) or the last 24 months (monthly):
   Brent/DCOILBRENTEU 0.969 · WTI/DCOILWTICO 0.985 · HO/DDFUELNYH 0.984 · HO/DHOILNYH 1.025 · gasoline/DGASNYH 0.993 ·
   palm USD/CPO=F 0.997 · palm USD/PPOILUSDM 1.014 · sunflower USD/PSUNOUSDM 0.981 · soybeans/PSOYBUSDM 1.002.
   Convert units first with the prior-month FRED FX already used in `normalize_te_units.py`.
   **Never splice** rapeseed seed→rapeseed oil, palm→soybean oil (PSOILUSDM), or BDI→BDRY.
8. **Databento (cost note only, not run)**: the existing GLBX.MDP3 dataset (CME Globex) can cover ZS, ZC, ZW, ZM,
   HO, RB, CL, NG and CME CPO. ICE canola, ICE Brent, sugar, TTF, coal and EUA are separate ICE datasets that the
   current licence does not cover (R-025, `docs/memory_archive/2026-10.md`: canola = IFUS.IMPACT from 2018-12-23).
   Euronext rapeseed, Bursa FCPO and BDI are not offered (INFERENCE; check https://databento.com/datasets).
   Historical pulls are billed by usage; daily bars for a few symbols should be small (INFERENCE,
   https://databento.com/pricing).
9. **Owner Excel continuation**: only while a TE subscription is active. The owner has said he will not
   resubscribe, so plan for a freeze. A last full export before access ends is an owner action.
10. **World Bank Pink Sheet** (monthly, CC BY 4.0, page answers 200): urea, DAP, and a second monthly source for
    vegetable oils. INFERENCE: it is usually out in the first days of the month, earlier than the FRED/IMF median
    of 15.5 days.

## 6. Needs the owner

- BDI: accept a frozen series (alert shown as "as of 2026-11-19") or license a daily source (DQ-3).
- Canola/ICE and any Databento pull beyond ZL: a cost decision.
- Whether a final TE export is possible before access ends.
