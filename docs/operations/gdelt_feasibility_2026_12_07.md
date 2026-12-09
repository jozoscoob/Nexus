# GDELT raw-file route: feasibility test (2026-12-07)

## 1. Verdict

**Workable at no extra cost** (CONFIRMED by a real one-day trial on the server runner).

The GDELT DOC API refuses the server's address (0/5 queries succeed). The raw 15-minute files on
`data.gdeltproject.org` download without limits. A full UTC day of the default feeds takes
about 4 minutes and peaks at 189 MB RSS. Inbound traffic is about 23 GB/month, which Oracle does
not charge. Filtered output on disk is about 3 MB/day.

So the "build our own GDELT" roadmap is not needed. The prototype is now wire-ready at
`src/pipeline/connectors/gdelt_raw_connector.py`. Nothing is scheduled yet, and
`geointel_connector.py` has not been changed.

## 2. Measured trial numbers (CONFIRMED)

Trial setup: day 2026-12-06 (UTC), all 6 feeds, final code, run inside `docker-runner-1`.

| Feed | Files ok / 96 | Bytes downloaded | Rows in → kept | Seconds | Filtered parquet |
|---|---|---|---|---|---|
| events | 96 | 3,616,887 | 61,700 → 824 | 47.6 | 55,537 B |
| mentions | 96 | 4,744,975 | 160,547 → 2,959 | 16.2 | 72,910 B |
| gkg | 96 | 205,084,130 | 48,645 → 4,560 | 58.6 | 425,660 B |
| events_tr (translation) | 96 | 3,532,199 | 45,297 → 1,896 | 37.1 | 145,948 B |
| mentions_tr | 96 | 4,302,498 | 79,644 → 3,335 | 47.8 | 186,451 B |
| gkg_tr | 96 | 545,768,079 | 140,163 → 15,402 | 80.5 | 2,494,373 B |
| **All 6** | 576/576, 0 missing, 0 errors | **≈ 767 MB/day** | | ≈ 290 s wall | ≈ 3.4 MB |
| **Default 4** (no mentions) | | **≈ 758 MB/day** | | ≈ 224 s | ≈ 3.1 MB |

Other measurements:
- CPU was 47.1 s user + 4.5 s sys. Peak RSS was 189 MB (a first run gave 185 MB).
- Wall time comes mostly from the shared HTTP limiter (0.5 s minimum interval per host:
  576 files × 0.5 s ≈ 288 s), not from parsing.
- Disk: zip files are processed in memory and never written. Free disk went from 15.34 to 15.09 GB
  during the trial, which is within noise from other containers.
- The daily indicator file is 11 KB (102 codes). The state file is 59 KB.
- Re-run of the same day took 0.5 s and downloaded 0 bytes, so idempotency is CONFIRMED.
- A 2026-12-07 CLI smoke (events feed) on the refactored code wrote 42 codes (PANAMA included), with
  `available_at` = 2026-12-07 for `event_time` = 2026-12-06. All test directories were removed afterwards.

Indicator values for 2026-12-06 (CONFIRMED, from the trial):

| Region | GKG docs | GKG tone | Events | Protest | Violence | Event tone |
|---|---|---|---|---|---|---|
| BLACK_SEA | 8,484 | −2.01 | 1,641 | 44 | 1,261 | −4.06 |
| RED_SEA | 2,090 | −1.89 | 228 | 4 | 178 | −4.94 |
| GULF_HORMUZ | 3,462 | −2.75 | 465 | – | 333 | – |
| SOUTH_AMERICA | 2,916 | −1.07 | 232 | – | – | – |
| SE_ASIA_PALM | 1,176 | −0.56 | 101 | – | – | – |
| US_GULF | 193 | −2.96 | 53 | – | – | – |

- RED_SEA breakdown by theme: MARITIME_PORTS 583 and CONFLICT 1,428.
- Commodity documents: 154 (151 of them from translated GKG), with tone −0.28.
- All five query analogs were 0, so `GDELT_QUERY_ANALOG_SCORE` = 0 (see §7).

## 3. Components

| Part | What it does |
|---|---|
| Download | `limited_get` (shared `http_limits.py`: pacing, retries, circuit breaker). A 404 returns None; any other non-200 raises an error. |
| Stream parse | Opens the zip in memory and streams lines through `TextIOWrapper`. The raw file never touches disk. |
| Filter: events | Root codes 14–20 (protest, coercion, assault, fight, mass violence) located in one of 7 regions. |
| Filter: GKG | Keep (theme group AND region) OR commodity (themes `TAX_FOODSTAPLES_SOYBEAN(S)` or a soy/palm/veg-oil/biofuel regex on title and URL). |
| Filter: mentions (off by default) | Mentions of kept event IDs only. |
| Regions | BLACK_SEA (UP, RS), RED_SEA (YM, EG, DJ, ER, SU), GULF_HORMUZ (IR + Hormuz/Persian Gulf names), SOUTH_AMERICA (AR, BR, PA + Paraná/Rosario/Paranaguá/Santos), SE_ASIA_PALM (ID, MY + Malacca), PANAMA (PM + canal), US_GULF (USLA, USMS + Mississippi/New Orleans/Gulf). Codes are FIPS (PA = Paraguay, PM = Panama). |
| Theme groups | AGRI_FOOD, TRADE_POLICY, MARITIME_PORTS, LABOR_UNREST, CONFLICT, BIOFUEL. Names were checked against GDELT `LOOKUP-GKGTHEMES.TXT`. |
| Staging | Filtered rows for each slot are written to `data/gdelt_raw/staging/{feed}/{ts}.parquet`. |
| Compaction | When every slot of a day is resolved: day files go to `data/gdelt_raw/filtered/{feed}_{day}.parquet`, indicators to `data/raw/gdelt_raw_{day}.parquet`, and staging is deleted. |
| State | `data/gdelt_raw/_state.json` records per-slot status (ok / missing / pending / error) and published days. It is written atomically (`.tmp` then replace). |
| as-of | `attach_asof(source="GDELT_RAW")` uses the existing `GDELT_` rule (immediate, lag 1 day). So a daily aggregate for UTC day D gets `available_at` = D+1. |

Row-level files stay outside `data/raw/` on purpose: the feature mart globs `data/raw/**`, and
only daily aggregates should enter it.

## 4. Step-by-step process (one run)

1. Pick target days. The default is yesterday and today (UTC). Days can also be given on the CLI.
2. For each feed (events before mentions) and each of the 96 slots:
   1. Skip the slot if it is already ok or missing in the state file, or if it is less than
      20 minutes old (publish delay).
   2. Check free disk. If it is below 6 GB, save state and stop the run (`aborted`).
   3. Download the slot, then stream and filter it, then write the staging parquet.
   4. A 404 on a slot that is less than 3 hours old is marked `pending` and retried next run.
      An older 404 is marked `missing` for good.
3. For each day where every slot is ok or missing:
   1. Merge staging into day files.
   2. If ok slots < 92, mark the day `incomplete` and publish no indicators.
   3. Otherwise build indicators, call `attach_asof`, write the daily parquet, and mark the day
      `published`.
4. Prune: drop state slot entries older than 3 days and filtered day files older than 400 days.
5. Log a JSON summary per feed (bytes, files, rows, seconds) in Korean.

Entry points:
- CLI: `python src/pipeline/connectors/gdelt_raw_connector.py [YYYY-MM-DD ...]`
- Python: `run(days=None, feeds=DEFAULT_FEEDS, root=None, now=None)`
- Env: `NEXUS_DATA_ROOT`, `NEXUS_HTTP_STATE`, `GDELT_RAW_FEEDS` (comma list, e.g. `events,gkg`)

## 5. Indicator definitions

All rows use the standard schema (`price_date` = UTC day, `indicator_code`, `value`, `unit`, `note`,
`ingested_at`) plus the as-of fields. Documents are deduped by lowercased title, falling back to URL.

| Code pattern | Meaning |
|---|---|
| `GDELT_GKG_{REG}_COUNT` | Unique in-scope documents mentioning the region (theme group + region rule) |
| `GDELT_GKG_{REG}_TONE` | Mean GKG tone of those documents (only when count > 0) |
| `GDELT_GKG_{REG}_{GROUP}_COUNT` | Same, split by theme group |
| `GDELT_GKG_COMMODITY_COUNT` / `_TONE` | Documents matching soy/palm/veg-oil/biofuel themes or keywords |
| `GDELT_Q_{NAME}_COUNT` / `_TONE` | Title/URL regex analog of each old DOC API query |
| `GDELT_QUERY_ANALOG_SCORE` | Sum of min(5, analog count) over the 5 analogs, range 0–25 (compatibility proxy) |
| `GDELT_EVT_{REG}_COUNT` | Risk events (roots 14–20) located in the region |
| `GDELT_EVT_{REG}_PROTEST_COUNT` / `_VIOLENCE_COUNT` | Root 14 / roots 18–20 |
| `GDELT_EVT_{REG}_ARTICLES` / `_TONE` / `_GOLDSTEIN` | Sum of articles, mean AvgTone, mean Goldstein (only when count > 0) |

Every row's `note` carries coverage (for example `events 96/96, gkg 96/96`).

## 6. How it replaces the GDELT_* indicators in `geointel_connector.py`

Current state (CONFIRMED by reading the code):
- `fetch_gdelt_sbo_events()` runs 5 DOC API queries (artlist, maxrecords=5, timespan=1d).
- `GDELT_EVENT_SCORE` = sum of counts, range 0–25. It is emitted only if all 5 queries succeed.
- The composite uses weight 0.30 for GDELT_EVENT with norm max 20. The composite is withheld
  unless all 4 inputs are present.
- `config/chokepoints.yaml` uses `GDELT_EVENT_SCORE: 10` as a warning source for hormuz, red_sea,
  malacca, panama and black_sea.
- History: only one value exists on the server (1.0 on 2026-11-26, across 12 geointel files).
  So there is no usable "before" baseline (DATA GAP).

Proposed switch (for the parent to apply; not done here):

| Consumer | Today | After |
|---|---|---|
| `GDELT_EVENT_SCORE` row in geointel output | DOC API sum, 0–25 | Read `GDELT_QUERY_ANALOG_SCORE` from the latest published `data/raw/gdelt_raw_{D}.parquet` and re-emit it under the old code, with note `source=GDELT_RAW D`. Same range and same norm. |
| Composite GDELT_EVENT input | Same as above | Phase 1: same proxy (keeps weights intact). Phase 2: replace with a scaled region risk count once a baseline exists (see below). |
| `chokepoints.yaml` warning sources | `GDELT_EVENT_SCORE ≥ 10`, global | Per chokepoint: hormuz → `GDELT_EVT_GULF_HORMUZ_COUNT`, red_sea → `GDELT_GKG_RED_SEA_MARITIME_PORTS_COUNT`, black_sea → `GDELT_EVT_BLACK_SEA_COUNT`, panama → `GDELT_EVT_PANAMA_COUNT`, malacca → `GDELT_GKG_SE_ASIA_PALM_COUNT`. Thresholds = P90 of a 90-day backfill (not set by hand). |

Implementation note: geointel runs at KST 05:30 (UTC 20:30 of the previous calendar day). At that
time the latest complete UTC day is D−1, so geointel should read the newest `published` day. If
that day is missing, it should withhold the GDELT row as it does today (fail-closed); it should not
reuse an older value silently.

### Before/after comparison plan

1. **Backfill 90 days** with the connector (`run(days=[...])`). Estimate: about 224 s and
   758 MB per day, so about 5.6 hours and 68 GB inbound (INFERENCE from the one-day trial). It can run
   in the background and is idempotent if interrupted.
2. **Shadow period (14 days)**: run the connector hourly without changing geointel. Each day compare:
   - `GDELT_EVENT_SCORE` (API, when it works) vs `GDELT_QUERY_ANALOG_SCORE` (raw). Expect the raw
     value to be lower, because titles are matched instead of full text. Since the API is blocked,
     this pair is mostly NOT COMPARABLE; record it whenever the API returns.
   - Composite with the proxy vs the composite withheld today. Today's composite is mostly withheld
     because GDELT is missing, so the main expected change is that it starts publishing.
   - Per-chokepoint counts vs their 90-day P90 thresholds: how many warning days each chokepoint
     would have had, checked against known events (Red Sea and Hormuz news in the period).
3. **Acceptance**: ≥ 13/14 days published (≥ 92 slots); no as-of violation in `validate_asof.py`;
   the mart value-conflict gate stays clean; warning-day counts reviewed by the owner.
4. Then switch geointel (Phase 1 proxy), and later Phase 2 thresholds after review.

## 7. What is lost vs the DOC API

| Item | DOC API | Raw route | Label |
|---|---|---|---|
| Matching | Full-text search of article body | GKG themes and locations, plus title/URL keywords | CONFIRMED |
| Query analogs | Hits for phrase queries | Near 0 (all 5 were 0 on 2026-12-06) | CONFIRMED |
| Freshness | Rolling last 24 h at query time | Complete UTC day, so about 20 h older at geointel run time | INFERENCE (from schedule) |
| Language | Machine-translated search | Translation feeds included (most commodity hits came from them) | CONFIRMED |
| Noise | Ranked by relevance | Theme-only tags can match off-topic titles (a "POOL WORKOUT" page was tagged commodity) | CONFIRMED |
| Gained | – | Region × theme counts, tone, event counts, Goldstein, full coverage instead of 5 records per query | CONFIRMED |

The analog score works as a compatibility bridge only. The region × theme counts are the real signal.

## 8. Schedule

- **Recommended**: every hour at minute 25, incremental (`run()` with defaults). Each run fetches
  about 4 new slots per feed (about 32 MB, under 15 s). A day publishes on the first run after its
  last slot (23:45 UTC + 20 min).
- **Alternative**: one daily batch at UTC 01:00 for D−1 (about 4 minutes). It is simpler, but a
  failure loses a full day until the next run.
- Add it as a separate n8n node before geointel, not inside geointel. GDELT failures stay non-fatal
  for the rest of the chain.

## 9. Storage and retention (budget: 15 GB free)

| Item | Size | Retention |
|---|---|---|
| Raw zips | 0 (memory only) | – |
| Staging parquet | < 4 MB at any time (one day max) | Deleted on compaction |
| Filtered day files (default feeds) | ≈ 3.1 MB/day ≈ 1.14 GB/year | 400 days ≈ 1.25 GB |
| Daily indicator files | 11 KB/day ≈ 4 MB/year | Permanent |
| State file | ≈ 60 KB | 3 days of slots |
| Disk guard | Stop downloads below 6 GB free | – |

Total steady state is about 1.3 GB, which leaves more than 13 GB of headroom.

## 10. Failure handling

| Failure | Behaviour |
|---|---|
| Slot not yet published (404, < 3 h old) | `pending`, retried next run |
| Slot never published (404, ≥ 3 h old) | `missing`; the day still publishes if ≥ 92/96 ok |
| Day with < 92 ok slots | `incomplete`, no indicators (fail-closed; geointel withholds) |
| HTTP error / bad zip / parse error | Slot `error`, logged in Korean, retried next run; the run continues |
| Host repeatedly failing | Circuit breaker in `http_limits.py` stops calls for the cool-down |
| Free disk < 6 GB | Run aborts before the next download, state is saved |
| Interrupted run | State is atomic; the next run resumes per slot |

## 11. Oracle free allowance

- Outbound: "As part of your Always Free resources, you get 10 TB per month of outbound data"
  (Oracle Free Tier page, oracle.com/cloud/free/). The download is inbound, so this allowance is not used.
- Inbound: no charge for data ingress (Oracle networking/VCN pricing page, found via search because
  the direct fetch returned 403; also the Oracle blog). About 23 GB/month is therefore free (CONFIRMED by docs,
  not by a bill).
- **Owner check needed**: the Free Tier page, as fetched for this test, states Always Free A1 =
  1,500 OCPU-hours and 9,000 GB-hours per month, "equivalent to 2 OCPUs and 12 GB of memory". The
  server has 4 OCPU / 23 GB, which is above that. Please confirm the tenancy's billing type
  (Always Free vs Pay As You Go) and its A1 usage in the console. This is not caused by GDELT, but it
  decides whether the server itself stays free (INFERENCE: if it is a Pay As You Go tenancy, the part
  above the allowance may be billed).

## 12. Other free routes compared

| Route | Result | Label |
|---|---|---|
| Raw 15-minute files (this doc) | Works, measured above | CONFIRMED |
| DOC API from the server | 0/5 queries succeed (address refused) | CONFIRMED |
| DOC API from another address | Not acceptable: no other always-on host, and it would bypass the provider's limit decision | – |
| BigQuery sandbox | 1 TiB query/month, 10 GiB storage, tables expire after 60 days, no card (Google sandbox docs). Needs a Google project and a credential on the server, plus a cost risk if billing is enabled later. GDELT scan size per day not measured. | INFERENCE |
| Web NGrams 3.0 | One 1-minute file = 44.5 MB, so about 64 GB/day | CONFIRMED (one file), not viable |
| GEG (Global Entity Graph) | Tested path returned 404 | CONFIRMED |
| `masterfilelist.txt` | 130 MB; timestamped URLs are built instead | CONFIRMED |

## 13. Own-GDELT roadmap

Not needed: the owner's fallback ("if it is difficult, design a roadmap to build your own GDELT")
applies only if the raw route fails. It does not. If GDELT ever closes the raw files, the RSS +
daily digest sources we already collect would be the starting point. That design is deferred.

## 14. Open items for the owner / parent

1. Approve the hourly n8n node and the geointel switch plan (§6, Phase 1 then Phase 2).
2. Approve the 90-day backfill (≈ 68 GB inbound, ≈ 5.6 h) to set P90 thresholds.
3. Confirm the Oracle tenancy shape vs the Always Free A1 allowance (§11).

## 8. 병행 수집(섀도) 시작 — 2026-12-07 결정

- **기간:** 2026-12-08 ~ 2026-12-21(14일). **14일째 = 2026-12-21**, 기존 GDELT 점수와의 비교 보고 = **2026-12-22**.
- **방식:** 매일 05:00 시장 정보 워크플로우 끝에 `gdelt_shadow` 작업(`scripts/gdelt_shadow.py`)이 어제·오늘(UTC) 슬롯을 수집.
  산출은 `data/shadow/` 아래에만 저장 — `data/raw` 밖이라 마트·G1·경보·점수에 들어가지 않음(마트 `EXCLUDE_PREFIXES`에 `gdelt_raw` 추가로 이중 차단).
- **90일 백필:** 2026-12-07 22:00 KST 시작, 마감 04:30 KST(05:00 시장 정보·06:00 파이프라인·일 07:00 정비와 겹치지 않음).
  `nice` 최저 우선순위, 호스트당 0.5초 간격, 필터 산출만 보관(원본 zip은 메모리에서만 처리), 디스크 여유 8GB 미만·오류 많은 날 3일 연속이면 깨끗이 중단.
  마감 전에 끝나지 않으면 다음 날 같은 창에서 이어서 처리(슬롯 상태 파일 기반).
- **하지 않는 것:** 실시간 GeoIntel 원천 전환, 시간별 수집 — 12-22 비교 보고 후 결정.
- **잊지 않도록:** 아침 메일 'Notes'에 12-08~12-22 동안 표시(`config/ops_reminders.json`).
