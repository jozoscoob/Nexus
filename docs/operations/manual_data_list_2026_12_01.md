# Data that needs manual collection, and data still missing (2026-12-01)

Checked against what is stored on the server today. "Overdue" uses each source's normal release cycle.

## A. Manual uploads we rely on today

| Data | Why manual | Cycle | Stored up to | Overdue? | Where to put the file |
|---|---|---|---|---|---|
| WASDE monthly tables (xlsx) | USDA publishes the report as files; the PSD API only gives the latest month, not each report's version | Monthly (~10th-12th) | 2026-07 report | Yes: Aug, Sep, Oct, Nov 2026 reports | `data/raw/USDA/WASDE/` |
| USDA PSD history (xlsx) | Bulk history with the attributes we use; API covers current year only | Yearly refresh | 2025/26 (Oct 2025) | Due with the next annual refresh | `data/raw/USDA/FAS/PSD/` |
| GATS US export quantity and value (xlsx) | GATS requires a login; no public API | Monthly (~5 weeks after month-end) | Quantity: Oct 2026 (Nov rows were unpublished zeros, now dropped). Value: 2025 | Value: yes (2026 missing) | `data/raw/USDA/FAS/GATS/` |
| Korea customs GW detailed items (xlsx) | 10-digit HS by country beyond what the API returns | Monthly (~15th) | Oct 2026 (Nov zeros now dropped) | No (Nov due mid-Dec) | `data/raw/관세청/` (same sub-folder as existing GW files) |
| ICE monthly futures and options volumes (xlsx) | Monthly report files, no API | Monthly | May 2026 | Yes: Jun-Nov 2026 | `data/raw/ICE/Reports/Monthly Volumes/` |
| Trading Economics history (xlsx) | The API key is rejected (plan without API access) | Monthly download is enough | 2026-11-19 | Becomes overdue from late Dec | `data/raw/Trading Economics/Markets/Commodities/` |
| USDA GAIN reports (PDF → summary) | Reports are downloaded by hand from the GAIN portal; we keep summaries | As published | Latest summary: Jul 2026 batch | Yes: Aug-Nov 2026 reports | `data/raw/USDA/FAS/GAIN/<topic>/<year>/` |
| FAO AMIS Market Monitor (PDF → summary) | PDFs on the AMIS site; could be crawled later | Monthly (early month) | Jul 2026 issue | Yes: Aug-Dec 2026 issues | `data/raw/FAO/AMIS/<year>/` |

## B. Manual uploads that are now redundant (automatic source exists)

| Data | Automatic replacement | Suggestion |
|---|---|---|
| BRL/USD (Investing.com upload, to 2026-09-11) | FRED DEXBZUS, collected daily | Stop uploading; keep the file as history |
| ENSO ONI (NOAA PSL upload, to 2026-07) | NOAA CPC ONI in the climate collector, daily | Stop uploading |
| NASA POWER history (xlsx, to 2025-12) | NASA POWER API in the production collector | Stop uploading |

## C. Paid or restricted data (not collectable for free)

| Data | Why it matters | Source / cost |
|---|---|---|
| CBOT soybean oil intraday and full history | Target price (we have daily settlements: Databento + public check) | Databento, pay-as-you-go (manual trigger only) |
| CFR Asia / Korea soybean oil basis quotes | The import price actually paid | Platts or Fastmarkets subscription |
| Baltic vegetable oil tanker freight (BCAA) | Ocean freight for oil cargoes | Baltic Exchange licence |
| Trading Economics API | Daily BDI, palm oil and others by API | TE API plan (separate from the web Standard plan) |
| Kpler/Vortexa cargo tracking | Actual cargo flows to Korea | Enterprise subscription |

## D. Data still missing that would help

| Data | Use | How we could get it |
|---|---|---|
| WASDE Aug-Nov 2026 reports | Point-in-time supply/demand for 2026 | Manual upload (A) |
| Korea CPI | KRW cost context | Now automatic (KOSIS key added 12-01) |
| Weekly US export sales, all destinations and all fields | China and world demand, not only Korea | Free FAS ESR API: expand the collector (proposal pending) |
| Malaysian palm oil stocks and exports (MPOB) | Palm-soy spread driver | MPOB monthly report: manual or crawl (terms to check) |
| Brazil/Argentina crush and export registrations | South American supply | CIARA (AR) and ABIOVE (BR) monthly PDFs: manual or crawl |
| ACLED conflict events | Geopolitical supplementary index | Collector built; needs `ACLED_EMAIL` and `ACLED_PASSWORD` in the server `.env` |
| Daily tanker counts in key straits | Shipping risk | Now automatic: AIS listener (key added 12-01) plus PortWatch weekly |
