# Proposal: rate limits and timeouts in data collection (2026-12-01)

Status: proposal for approval. Nothing in section 3 is built yet.

## 1. What failed, from the runs since 2026-11-24

| Source | Error | Runs affected (of 5 scheduled) | Current retry | Root cause |
|---|---|---|---|---|
| GDELT (GeoIntel and the news digest) | HTTP 429 | 5 of 5, usually 3-5 of 5 queries | per query: 3 tries, 10 s then 30 s waits; the digest has its own separate waits | GDELT rate-limits our server IP. Two callers in the same run each send 5+ queries and do not share a wait, and neither reads `Retry-After`. |
| USDA ARMS | read timeout | 5 of 5 | 4 tries, 2-16 s backoff, 30 s timeout | The ERS server answers slowly from our region. ARMS is an annual series, so a daily call is not needed. |
| EIA Brent | read timeout | 3 of 5 | 4 tries, 2-16 s backoff | Intermittent slowness on the EIA side. Brent is also available from FRED (DCOILBRENTEU) and our TE history. |
| USDA NASS | read timeout | 1 of 5 | 4 tries | Intermittent; NASS data is annual/weekly. |
| FAOSTAT | HTTP 521 | 5 of 5 | 4 tries | FAO server outage (521 = origin unreachable behind their CDN). Annual data. |
| IMF PortWatch | 499 token / 400 "Object reference not set" | 2 of 5 (11-24, 12-01) | 4 tries | IMF side: access briefly gated, then a server-side bug. Now handled as a warning; existing data kept. |
| Trading Economics | HTTP 401 | 5 of 5 | none | Not a rate limit: the plan has no API access (section 5). |

Effect today: each failure is logged as a warning, the run continues, and the last good data stays in use. Nothing tells us when a source has been silent for many days in a row, and GDELT's daily signal is mostly missing.

## 2. Goals

1. A source that is slow or rate-limited is marked "skipped (rate-limited / timed out)", never "failed", unless it stays down for 3 runs.
2. Respect each provider's limits so we stop triggering 429s.
3. Stop calling annual or monthly sources every day.
4. Make long silences visible in the morning email.

## 3. Design

1. **Shared limiter per host** (`src/pipeline/http_limits.py`). A token bucket per host, stored in a small file so separate processes in the same run share it (GeoIntel and the digest both call GDELT). Default 1 request per 5 s for GDELT, 2 per s for others.
2. **Backoff that honours the provider.** On 429/409/503: wait `Retry-After` when given, otherwise exponential backoff with jitter (5 s, 10 s, 20 s, cap 120 s), at most 3 retries.
3. **Separate timeouts.** Connect 10 s, read 30 s (60 s for known slow hosts: ERS, NASS). Today one 30-60 s total timeout covers both.
4. **Circuit breaker.** After 3 consecutive failed runs for a source, skip it for the rest of the day and report "down for N runs since <date>" in the email. Reset on the first success.
5. **Call only when new data can exist.** A per-source schedule: annual sources (ARMS, FAOSTAT, NASS annual) weekly on Mondays; monthly sources after their release day; daily sources daily.
6. **Stagger the Collect lane.** Split it into two n8n nodes 5 minutes apart (fast daily APIs first, slow USDA/FAO second), so slow hosts don't hold up the rest.
7. **GDELT.** One combined OR query instead of 5 separate ones (Codex's patch adds the shared lock; the combined query is a new indicator definition, run side by side for 2 weeks before switching).
8. **Fallbacks.** Brent: FRED DCOILBRENTEU when EIA times out (same daily Brent). PortWatch: keep last data, flag staleness.

## 4. Expected effect

- GDELT queries per run drop from about 10 to 2. That should bring 429s close to zero; to be measured.
- Daily calls to annual sources drop from 5 per week to 1. The ARMS/FAOSTAT/NASS timeouts stop showing up daily.
- The email reports silent sources by duration instead of daily noise.

## 5. Trading Economics (not a rate-limit issue)

All 5 endpoints return 401 "You must provide valid credentials" with the stored `key:secret`. The owner's account page shows no API key and labels the plan "Free/Standard". TE's API appears to be a separate product from the web Standard plan (API keys are issued on TE's developer/API subscription page, not the web account page). Most likely the stored key came from an earlier API trial and is no longer valid; TE support can confirm this in one email. Options: (a) buy a TE API plan, (b) keep TE history from manual Excel downloads (Standard plan allows web downloads), or (c) replace the series we use with free sources (Brent and WTI from FRED/EIA; palm oil from IMF/World Bank monthly; BDI has no free daily source). Recommended: (b) monthly manual download plus (c) where a free source exists.

## 6. Rollout

1. Add the limiter and timeouts behind a flag; run it for one week in parallel (log only).
2. Turn it on for GDELT and the USDA hosts.
3. Add the per-source schedule and the circuit breaker.
4. Split the Collect lane in n8n.
Each step: run collect, then mart, then quality, before deploying.

## 7. Rollback

Every step is behind an environment flag (`NEXUS_LIMITER=0`) or a separate n8n node. Turning the flag off restores today's behaviour.

## 8. Other failures since 2026-11-24 and their root causes

| Date | Stage | Problem | Root cause | Status |
|---|---|---|---|---|
| 11-25/26 | Quality | Two digest tests failed every morning | Article dates taken in UTC; at 06:00 KST that is still the previous day | Fixed |
| 11-26 | Collect | FRED series saved without units | Connector never set units; a later step blanked the column | Fixed |
| 11-26 | Collect | GeoIntel rows dated after they became available | KST calendar date vs UTC collection time | Fixed; 3 old files repaired |
| 11-26 | Collect | GeoIntel composite counted failed signals as 0 | Missing responses treated as "no risk" | Fixed (published only when all signals confirmed) |
| 11-26 | Collect | Customs "60 rows without a date" daily | All were "총계" (period total) rows | Fixed (excluded) |
| 11-26 | Collect | FRED 400 for VIX daily | VIXCLS has 3,980 revision dates; FRED allows 2,000 per first-release request | Fixed (standard request for VIX) |
| 11-27 | Collect/Mart/Quality | Three failures from the previous evening's fixes | Timestamp in DataFrame metadata; blank vs new units; old GeoIntel file | Fixed; full chain now run before every deploy |
| 11-27 | Collect | Weekly US export sales stopped at 2026-10-01 | Marketing years are labelled by ending year; the new year was never requested | Fixed |
| 11-27 | Report | G1 report dated a day early | `utcnow()` | Fixed (KST) |
| 11-28 to 12-01 | Data (Codex) | NASA POWER monthly values available before month-end | As-of rule used "observation + 7 days" on month-start dates | Fixed (month end + 8 days) |
| 11-28 to 12-01 | Data (Codex) | EIA Brent saved without a unit | Unit never set on the EIA path | Fixed |
| 12-01 | Data (Codex) | GATS and customs uploads: November rows all zero | Source spreadsheets pre-fill zeros for unpublished months | Fixed (trailing all-zero months dropped; real zeros kept) |
| 12-01 | Data (Codex) | Customs country names hold commodity descriptions | XML field `statKor` is the item description; the country is `statCdCntnKor1` | Fixed |
| 11-27 to 12-01 | Data (Codex) | Forecast rows "available" before we collected them | Availability set to issue-date midnight | Fixed (collection time) |
| 12-01 | Collect | KOSIS returned values without dates; item table rejected | Field list sent with literal "+" (encoded %2B); item table needs a second classification level; 40,000-cell limit | Fixed (spaces, objL2, 5-year windows) |
| 12-01 | Collect | NASA FIRMS calls failed with a valid key | FIRMS rejects the "country" endpoint; "area" works | Fixed (country bounding boxes) |
| 12-01 | Collect | PortWatch 400 failed the whole Collect step | IMF server bug raised as an exception | Fixed (warning, data kept) |

## 9. Result after rollout (2026-12-03, commit 4010e88)

Approved 12-03 ("try it first; if the problem comes back, identify and organize alternatives"). The limiter went
live the same day; I re-ran the affected collectors once on the server in the afternoon.

| Source | Before (5 runs since 11-24) | After (12-03 afternoon) | Verdict |
|---|---|---|---|
| GDELT (GeoIntel + digest) | 429 on 3-5 of 5 queries | 0 of 5 answered: 429 even on the first request after an 8 s pause, plus connect timeouts | Not a spacing problem. GDELT refuses our server's address ("one request every 5 seconds or switch to our ngram datasets"). Alternatives below. |
| USDA ARMS | read timeout, 5 of 5 | read timeout after 60 s and 3 retries | Server-side slowness. Alternatives below. |
| EIA Brent | 503/timeout, 3 of 5 | 503 again | Covered: FRED DCOILBRENTEU now collected (4,280 rows, actual first-release dates) |
| USDA NASS | timeout, 1 of 5 | no error | Fixed |
| FAOSTAT | 521, 5 of 5 | 521 | FAO outage; annual data, last good file stays in use |
| Trading Economics | 401, 5 of 5 | not called (switched off, `TE_API_ENABLED=1` to re-enable) | Replaced by monthly Excel uploads + FRED swaps |
| Circuit breaker | none | a host failing on 3 or more separate days is skipped for the rest of that day and listed in the morning email | Live |

Run times: GeoIntel 390 s (mostly GDELT waits), production 50 s, WASDE+ARMS 331 s.

### Alternatives for the two sources that still fail

GDELT (the DOC API rejects the server's address):
1. **GDELT raw file feed** (`data.gdeltproject.org/gdeltv2/`, reachable from the server today). Every 15 minutes GDELT
   publishes an events file (~90 KB) and a GKG file (~5 MB). Download the day's GKG files once, filter locally on themes
   and source URLs (soybean, palm oil, biodiesel, export tax, port strike). Free, no rate limit, same daily count
   as today's index. Cost: about 0.5 GB download and a few minutes of CPU per day. Recommended.
2. **One combined query** instead of five (OR of the five phrases). Cuts calls 5x but does not help while the address
   is refused.
3. **Drop the GDELT component.** The RSS transport and the daily digest already cover the same news; the GeoIntel
   composite would then use USGS, NOAA and FIRMS only (weights re-normalised).

USDA ARMS (annual crop-cost survey):
1. Call it once a week instead of daily, with a carry-forward of the last good file in the mart so a skipped day
   does not drop rows (the mart uses the latest file per family). Recommended.
2. Annual manual download from the ERS ARMS page into `data/raw/USDA/ARMS/` (one file a year).
