# Diagnosis — Codex gap, FRED DEX stall, C8 Korea-import indicators, C10 live PSD (2026-12-07)

Read-only diagnosis. No code, data, config or container was changed. Measured on the always-on server
(runner parquet, n8n DB copy read-only, runner logs) and against the live FRED and USDA FAS PSD APIs
(counts and dates only; keys read from env, never printed). Times in KST unless marked UTC.

Labels: CONFIRMED = measured here · INFERENCE = reasoned from evidence · DATA GAP = could not verify.

---

## 1. Codex did not run on 2026-12-06 (Sun) and 2026-12-07 (Mon)

| Item | Finding |
|---|---|
| Symptom | `reports/codex_review/2026/12/` on the server has 03, 04, 05, 07 and no 06. The 07 folder holds only `apply_plan.json` and `needs_approval.md`, owned by a Windows uid (copied from the PC at 21:44 and 22:18), not runner output. Runner logs: last `codex_verify_semantic` / `codex_verify_data` / `codex_summarize` on 12-05 06:14–06:35; nothing on 12-06 or 12-07 except a manual `codex_market` run at 21:28 on 12-07. Same pattern on 11-29 (Sun) and 11-30 (Mon). |
| Likely cause | **CONFIRMED — schedule by design, not a failure.** (a) The Codex jobs (`codex_verify_semantic`, `codex_summarize`, `codex_verify_data`) live only in workflow `nexusPipeline01`, whose trigger is cron `0 6 * * 2-6` (Tue–Sat 06:00) — `docker/n8n/nexus_pipeline.json`. n8n execution history (DB copy): pipeline runs #27–#31 on 12-01…12-05 06:00, all `success`; no execution on 12-06 or 12-07. (b) `nexusWeekly01` (Sun 07:00, cron `0 7 * * 0`) ran on 12-06 (#32, success) but has no Codex node (te_repair, manual_parsers, mart, baseline, g2_preview, vault_export, weekly_summary). (c) `nexusMarket01` (daily 05:00, job `codex_market`, `docker/jobs.py:64`) was created today; its n8n `updatedAt` is 12-07 21:50 and it is `active=1`, so its first scheduled run is **12-08 05:00**. The 21:28 `codex_market` run left no n8n execution, so it was triggered directly (manual test); it completed and wrote `reports/market/2026-12-07_soybean_oil_web_intelligence.md` (warning: no same-day digest, used the previous one). |
| PC vs server | The PC-side Codex automation (paused on purpose today) is a separate path; the files in `codex_review/2026/12/07/` came from it. The server path did not fail — it was simply not scheduled on Sun/Mon. Verifier container logs are empty because the containers were recreated about 15 min before this check (all `Up 15 minutes`); no error evidence lost that matters, since no job was dispatched. |
| Proposed fix | None required. If Codex review is wanted every day, either add `codex_verify_data` + `codex_review_log gate` to `nexusWeekly01` (Sunday) or widen the pipeline cron to `0 6 * * *`. Note: Sun/Mon mornings carry no new US settlement data, so a Monday run would mostly re-review Saturday's outputs. Verify 12-08 05:00 that `nexusMarket01` produces an n8n execution. |
| Support needed | Owner decision only if a 7-day Codex cadence is wanted (extra Codex cost). |

## 2. FRED DEX series stop at 2026-11-23

| Item | Finding |
|---|---|
| Symptom | CONFIRMED. `data/raw/economic_indicators_20261205.parquet`: DEXBZUS, DEXCHUS, DEXKOUS, DEXMAUS max `price_date` 2026-11-23, `release_time`/`available_at` 2026-11-30 (4,222 rows each). Other FRED series are current (VIXCLS 12-03, DCOILWTICO 12-01, FEDFUNDS 2026-11). Daily files track exactly: max 11-13 (files 11-19/20) → 11-20 (11-24…11-28) → 11-23 (12-01…12-05). |
| Likely cause | **CONFIRMED — upstream FRED, not the ALFRED path.** Live check (12-07 ~22:45): the *standard* request (no realtime params) and the ALFRED `output_type=4` request return the same last observation, 2026-11-23. Series metadata: `observation_end` 2026-11-23, `last_updated` 2026-11-30 15:16 CT. Vintage dates for DEXBZUS: 11-02, 11-09, 11-16, 11-23, 11-30 (weekly H.10, Monday). The 11-30 vintage added only 11-23; 11-24, 11-25 and 11-27 are absent upstream (Thanksgiving week, 11-26). The ALFRED hypothesis is rejected: first-release filtering drops nothing here (all-vintage request shows one vintage per observation). Next H.10 release: 12-07 (FRED release dates for H.10: 11-30, 12-07, 12-14 …). |
| Secondary (timing) | CONFIRMED by timestamps, impact INFERENCE. H.10 lands on FRED Monday ~15:16 CT = **21:16 UTC**. The Tuesday 06:00 KST run collects economic data at ~21:02 UTC Monday (ingested_at 21:00–21:04 UTC on every scheduled file), i.e. ~14 min **before** the release. Each new FX week therefore enters the parquet on Wednesday, not Tuesday. The 12-07 release (expected to carry 11-24…12-04) will appear in the 12-09 run, not 12-08. Normal staleness for DEX is up to ~10–11 calendar days. |
| DATA GAP | Why the 11-30 H.10 vintage stopped at 11-23 (holiday truncation vs Fed publication change) is not verified. Re-check after the 12-07 release: if 11-24/11-25 appear, it was a holiday-week truncation. |
| Proposed fix | No code fix for the stall. Optional: (a) give DEX a freshness tolerance of 11 days in readiness/brief checks so it is not flagged as stale; (b) if the one-day gain matters, re-run only `economic_connector` on Tuesday after 21:30 UTC Monday, or move the Tue pipeline start to 06:45 KST. |
| Support needed | None. |

## 3. C8 — Korea-import structure indicators stop at May 2026

| Item | Finding |
|---|---|
| Symptom | CONFIRMED. Item C8/A7 in `reports/codex_review/2026/12/07/needs_approval.md` (lines 57, 100, 116) refers to 4 indicators: `STR_KR_CRUDE_SBO_ORIGIN_HHI`, `STR_KR_CRUDE_SBO_VN_SHARE`, `STR_KR_CRUDE_SBO_CIF_PREMIUM`, `STR_KR_IMPORT_CRUSH_MARGIN`. In `data/raw/structural_indicators.parquet` (written 12-05) all four end at **2026-05-01**; the other four STR indicators end 11-19 / 11-01. |
| Likely cause | **CONFIRMED.** All four require the 10-digit world total `KCS_1507101000_IMP_KG_WORLD` / `_IMP_USD_WORLD` (`src/features/structural_indicators.py:157-186`; the crush margin uses `world_kg` at line 186; HHI/share/premium are gated on `w.notna()` at line 165). In `data/raw/customs_gw_uploads_historical.parquet` the WORLD import rows end at **2026-05-01**, while the country rows for the same HS run to **2026-10-01** (VN, CN, US via `source_kind=api`; AR to 07 via upload). WORLD comes only from the manual upload `…/Soybean Oil/1507.10/Food use (.1000)/16years(2010~2026)Import&Export Statistics.xlsx` (`scripts/ingest_customs_gw_uploads.py:86-88`, last committed 2026-07-27). The API extension writes only per-country `{country}_API.xlsx` files; there is no WORLD companion, and the daily Itemtrade call collects the 6-digit total `150710` (rows 2026-08…10), which mixes food-use `.1000` and biodiesel-use `.2000` — NOT COMPARABLE with the 10-digit WORLD. |
| Side finding | CONFIRMED. `KCS_1507101000_BAL_USD_WORLD` has `0.0` for 2026-06…10 while EXP/IMP are NaN: the template's trade-balance formula column survives because `drop_unreleased_tail()` (line 52) trims all-zero tail months across the **whole file**, not per indicator. These five zero months are placeholders, not "balanced trade". |
| Proposed fix | (1) Preferred, no owner action: add an Itemtrade call with 10-digit `hsSgn=1507101000` (10-digit works — MEMORY A-196) for the current year and write it as a WORLD companion (`16years…_API.xlsx` or rows with `country=WORLD, source_kind=api`), upload rows keep priority as now; then re-run `structural_indicators`. (2) Fallback: owner re-uploads the refreshed `16years` workbook through 2026-10. (3) Do **not** substitute the sum of collected countries: measured coverage vs WORLD is 95% in 2026-04 but 68% in 2026-05 (PY/ID/others missing), which would bias HHI and VN share. (4) Make `drop_unreleased_tail` per `indicator_code` so the BAL placeholders are dropped. Re-computation changes brief/G2/G3 inputs (C8 approval item); G1 ranking excludes `STR_KR_`. |
| Support needed | Approval for re-computation (C8, value change). Owner upload only if option (1) is rejected. |

## 4. C10 — live PSD "stuck at October"

| Item | Finding |
|---|---|
| Symptom | CONFIRMED. Every `crop_data_*.parquet` from 11-26 to 12-05 has 871 rows, source `USDA_PSD`, max `price_date` 2026-10-01, `available_at`/`release_time` 2026-10-12, no `source_vintage`, and identical values (e.g. `SBO_28_US` = 124,478). |
| Likely cause | **CONFIRMED — labelling artefact, not a non-release and not a collection failure.** (a) The live API (`api.fas.usda.gov/api/psd/commodity/2222000/country/all/year/2026`) returns 871 rows, all with `calendarYear=2026, month=11` — the **November** report; the same values as in the parquet. The data are current (December WASDE is due ~12-10). (b) `fetch_wasde_soybean_oil()` discards `calendarYear`/`month` and hard-codes `price_date = f"{year}-10-01"` (`src/pipeline/connectors/wasde_connector.py:133`); in daily mode `year` is always the current year (line 316). `attach_asof(source="WASDE_")` then applies the `monthly_on_day day=12, same_month` rule (`src/pipeline/asof.py:208`) and stamps `available_at = 2026-10-12`. So every report of MY2026 will look like "October" forever. |
| Consequences | INFERENCE (from the stamps above). November values carry `available_at` 10-12, i.e. ~4 weeks **before** their real release (~11-10) — a look-ahead risk for any as-of join covering 10-12…11-10. Each new monthly report silently overwrites the previous one under the same key (no vintage), consistent with the 12-05 Codex finding D15. |
| Side finding | CONFIRMED. `SBO_COMMODITY_CODE = "2222000"` (line 37) is **Oilseed, Soybean** per the API commodity list (`4232000` = Oil, Soybean; `0813100` = Meal, Soybean). The `SBO_*` indicators are soybean (bean) balances, not soybean oil: US attr 28 = 124,478 thousand MT (bean production scale); for 4232000 the US production is 14,944. Any consumer reading `SBO_*` as oil is wrong. ARMS absence is separate (moved to `usda_ers_costs`, line 325). |
| Proposed fix | (1) Build `price_date`/`event_time` from the response: report date = `calendarYear`-`month`-01, keep `marketYear` as a column, set `release_time` from the PSD release calendar (or `dataReleaseDates`, which the API serves), and set `source_vintage` = `YYYY-MM` of the report so each monthly report is stored as its own vintage. (2) Fix the commodity code: fetch `4232000` for oil (and keep `2222000` under a bean prefix, e.g. `PSD_SOYBEAN_*`) — downstream code using `SBO_*` must be checked before renaming. (3) After the change, confirm the 12-10 report appears as month 12. |
| Support needed | Approval (changes keys and values used by mart/G1). No external support. |

---

## Evidence index
- n8n DB (read-only copy, deleted after read): workflow `active` flags and executions #26–#32 (UTC timestamps).
- Runner logs: `docker/logs/codex_*_202612*.log`, `codex_market_20261207_212809.log`.
- Parquet: `economic_indicators_20261119…20261205`, `structural_indicators.parquet`, `customs_gw_uploads_historical.parquet`, `customs_import_20261205.parquet`, `crop_data_20261126…20261205`.
- Live APIs: FRED `series/observations` (standard, ALFRED `output_type=4`, all-vintage), `series`, `series/vintagedates`, `release/dates` (H.10 = release 17); FAS PSD `commodities`, `commodity/{2222000,4232000}/country/all/year/2026`, `dataReleaseDates`.
