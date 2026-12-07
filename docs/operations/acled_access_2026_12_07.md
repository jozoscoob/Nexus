# ACLED access — findings and chosen route (2026-12-07)

Summary: the ACLED event API returns 403 for this account because a personal Gmail
registration is placed in the **Open** access level, and the API is offered from the
Research level upward. There is no key or app to "create". The same login *can*
download ACLED's **regional weekly aggregated files** (events and fatalities by
week × Admin1). The collector now uses those files, so the daily collect produces the
region-week indicators again. No manual step is needed from the owner.

## 1. Findings (with sources)

| # | Finding | Label | Source |
|---|---|---|---|
| F1 | API access only needs a myACLED account. Scripts get an OAuth token (`grant_type=password`, `client_id=acled`, `scope=authenticated`) from `/oauth/token`. The page describes no key or app registration. Cookie login is `POST /user/login?_format=json`. | CONFIRMED (docs + measured) | https://acleddata.com/api-documentation/getting-started |
| F2 | myACLED replaced Access Keys. "No new keys will be granted" (old keys usable until 15 Sep 2025). So there is nothing to create. | CONFIRMED (docs) | https://acleddata.com/myacled-faqs (API section) |
| F3 | Levels are Open, Research, Partner, Enterprise. Generic personal email (e.g. gmail.com) is "automatically granted public access (Open myACLED)". The comparison table lists API access from Research upward. Personal-email users must re-register with an institutional domain to move up; ACLED cannot change the email for you. | CONFIRMED (docs) | https://acleddata.com/myacled-faqs (Access levels, Registration) |
| F4 | Research level gets event data with a **12-month lag**. More recent data needs higher (paid/licensed) levels. The Aggregated export is "better suited … for users in the Open or Research access levels". | CONFIRMED (docs) | https://acleddata.com/use-access/data-export-tool-user-guide |
| F5 | Aggregated data page lists six regional files "aggregated by week and Admin 1" with event, fatality and exposure counts, updated every Monday (Africa, Latin America, Middle East) or Tuesday (Asia-Pacific, Europe & Central Asia, US & Canada). Pages are marked restricted (login). | CONFIRMED (docs + measured) | https://acleddata.com/conflict-data/download-data-files/aggregated-data |
| F6 | Endpoints: `/api/acled/read`, `/api/cast/read` (monthly forecasts by country/admin1), `/api/deleted/read` (deleted event IDs). Filters use `_where` suffixes; default row limit 5,000; JSON includes `data_query_restrictions`. No aggregated-data API endpoint is documented. | CONFIRMED (docs) | https://acleddata.com/api-documentation/acled-endpoint · /cast-endpoint · /deleted-endpoint |
| F7 | "This route can only be accessed by anonymous users" is the Drupal message for a login/registration route opened while already logged in (acleddata.com runs Drupal: its JSON login returns `current_user`, `csrf_token`, `logout_token`). It means "you are already signed in", not a permission problem. The `{"message":"Access denied"}` on the site is the same Open-level restriction as the API 403. | INFERENCE | Drupal user/register is anonymous-only: https://www.drupal.org/i/2193803 ; login response keys measured here |

## 2. Per-endpoint tests from the server runner (2026-12-07, one attempt each)

Account: personal Gmail (Open level). httpx with a browser User-Agent. Token and
password never printed.

| Endpoint | Request | Result |
|---|---|---|
| `POST /oauth/token` | password grant | **200** — token issued |
| `GET /api/acled/read` | Yemen, 2026-11-23..29, `_format=json`, Bearer | **403** `{"message":"Access denied"}` |
| `GET /api/acled/read` | Yemen, 2024-11-04..10 (older than 12 months), Bearer | **403** `Access denied` |
| `GET /api/cast/read` | Yemen 2026, Bearer | **403** `Access denied` |
| `GET /api/deleted/read` | last 30 days, Bearer | **403** `Access denied` |
| `GET /api/acled/read` | no auth | **403** `Access denied: authentication required.` |
| `POST /user/login?_format=json` | cookie login | **200** — session cookie |
| `GET /api/acled/read` | cookie session | **403** `Access denied` |
| `GET /aggregated/aggregated-data-{region}` | Bearer or cookie | **200** — page shows the xlsx link (e.g. `…/system/files/2026-12/Middle-East_aggregated_data_up_to_week_of-2026-11-21.xlsx`) |
| `GET /system/files/…xlsx` | no auth | **302** (redirect to login) |
| `GET /system/files/…xlsx` | Bearer token | **200** — 7.0 MB xlsx |

CONFIRMED: event-level data is unavailable to this account by any route; the weekly
aggregated files download automatically with the stored login.

Aggregated files measured (all "up to week of 2026-11-21", ACLED week starts Saturday):

| File | Size | Rows | Coverage start | Last-Modified (UTC) |
|---|---|---|---|---|
| Africa | 12.7 MB | 287,735 | 1996-12-28 | 2026-12-01 04:47 |
| Asia-Pacific | 10.0 MB | 224,670 | 2009-12-26 | 2026-12-02 05:03 |
| Europe & Central Asia | 5.8 MB | 131,708 | 2017-12-30 | 2026-12-02 05:04 |
| Latin America & Caribbean | 8.4 MB | 190,295 | 2017-12-30 | 2026-12-01 04:48 |
| Middle East | 7.0 MB | 157,654 | 2014-12-27 | 2026-12-01 04:48 |

Columns: WEEK, REGION, COUNTRY, ADMIN1, EVENT_TYPE, SUB_EVENT_TYPE, EVENTS, FATALITIES,
POPULATION_EXPOSURE, DISORDER_TYPE, ID, CENTROID_LATITUDE, CENTROID_LONGITUDE.

Publication lag (CONFIRMED, measured): 10–11 days after the week start (4–5 days after
the week ends).

## 3. Substitutes checked

| Source | API / access | Test from server | Notes |
|---|---|---|---|
| UCDP GED Candidate (monthly, version `26.0.10`) | Token now required in header `x-ucdp-access-token`; request by email, answered in 3–5 working days; 5,000 requests/day. Source: https://ucdp.uu.se/apidocs/ | **401** `API token required` | Event level, monthly releases. Useful backup only if ACLED aggregates stop. Needs an owner email request (not done). |
| GDELT 2.0 events | Free, no key | `lastupdate.txt` → 301 (http→https redirect; not followed) | Already used by `geointel_connector` (GDELT_SBO_EVENT_COUNT). News-count based, noisier than ACLED. |
| Maritime incident reports (UKMTO, JMIC, MARAD, NGA) | Free | not re-tested | Already collected by `maritime_alerts_connector` (MARALERT_*). |

Not adopted: UCDP needs a token and its candidate data is monthly; ACLED aggregates
are weekly and already work.

## 4. Chosen route (implemented)

`src/pipeline/connectors/acled_connector.py` now:
1. Gets the OAuth token (httpx, browser User-Agent). Missing env → info and skip; token
   failure → warning and skip (non-fatal).
2. Opens the five regional aggregated pages, reads the xlsx link and its
   "up to week of" date. If every filename equals the files used in the latest
   `data/raw/acled_*.parquet` (`source_file` column), it skips the download.
3. Downloads the files with the Bearer token, sums EVENTS and FATALITIES per region per
   ACLED week, and fills weeks without events with 0 (2018-01-06 onward).
4. Sets `release_time` = week start + measured lag (file Last-Modified − latest week
   start), `source_vintage` = `up_to_week_of-YYYY-MM-DD`, then `attach_asof()`.
5. Any exception is caught at the entry point and printed as a Korean warning.

Region mapping (one file per country; sea areas appear in several files, so one file is
used to avoid double counting):

| Region | Countries / areas | File |
|---|---|---|
| BLACK_SEA | Ukraine, Russia | Europe & Central Asia |
| RED_SEA | Yemen; Eritrea, Djibouti, Somalia | Middle East; Africa |
| GULF | Iran, Oman, UAE, Iraq | Middle East |
| SOUTH_AMERICA | Argentina, Brazil, Paraguay | Latin America |
| SE_ASIA_PALM | Indonesia, Malaysia | Asia-Pacific |
| MARITIME_BLACK_SEA (new) | "Mediterranean Sea / Wider Black Sea Region" | Europe & Central Asia |
| MARITIME_N_INDIAN_OCEAN (new) | "Indian Ocean / North Indian Ocean" (Red Sea, Gulf of Aden, Arabian Sea — INFERENCE from ACLED's area naming) | Middle East |

Changes from the previous design:
- `price_date` is the ACLED week start (**Saturday**), not Monday. Weekly aggregates
  cannot be re-binned. No ACLED parquet existed before, so nothing breaks.
- History is rebuilt in full each time a new file appears (ACLED revises past weeks).
  Older weeks therefore carry revised values (no vintage history before today) —
  DATA GAP for strict vintage backtests; daily parquet files accumulate vintages from now.
- Reads xlsx with `pandas.read_excel` (openpyxl, already in the runner). CLAUDE.md §2
  discourages Excel in pipelines; the vendor publishes only xlsx, and the GPR connector
  uses the same pattern. Output is parquet.

Test run in the runner overlay (`/tmp/t_acled`, 2026-12-07):

| Indicator | Rows | First week | Last week | Value in week of 2026-11-21 |
|---|---|---|---|---|
| BLACK_SEA events / fatalities | 464 / 464 | 2018-01-06 | 2026-11-21 | 2,455 / 1,495 |
| RED_SEA | 464 / 464 | 2018-01-06 | 2026-11-21 | 651 / 952 |
| GULF | 464 / 464 | 2018-01-06 | 2026-11-21 | 271 / 30 |
| SOUTH_AMERICA | 464 / 464 | 2018-01-06 | 2026-11-21 | 331 / 172 |
| SE_ASIA_PALM | 464 / 464 | 2018-01-06 | 2026-11-21 | 83 / 1 |
| MARITIME_BLACK_SEA | 464 / 464 | 2018-01-06 | 2026-11-21 | 11 / 0 |
| MARITIME_N_INDIAN_OCEAN | 464 / 464 | 2018-01-06 | 2026-11-21 | 9 / 0 |

Total 14 indicators, 6,496 rows. `scripts/validate_asof.py`: pass, 0 violations.
available_at − event_time = 10–11 days. Run time about 2 minutes (five downloads of
6–13 MB plus xlsx parsing); the second run the same day skipped ("신규 주간 파일 없음").
Unit tests: `tests/test_acled_connector.py` (4 tests, no network) pass.

## 5. Owner steps

None required.

Optional, only if event-level ACLED data is ever wanted: it needs a Research or higher
level, which requires re-registering with an institutional email domain or contacting
ACLED's licensing team (myACLED FAQs). Research data has a 12-month lag, so it would not
improve this daily indicator. Do not use the "register" page while logged in — that is
what produced the "anonymous users" message.
