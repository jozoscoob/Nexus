# RSS collection transport migration — 2026-11-19

## 구현 / Implemented

- `scripts/daily_unstructured_digest.py` routes every registered RSS/Atom endpoint through
  `rss_transport.fetch_feeds` using Scrapy 2.19.0. GDELT remains its official JSON API.
- The runner pins `Twisted[tls]==25.5.0`, within Scrapy's declared compatible range; leaving
  Twisted unconstrained resolved to 26.10.0 and broke Scrapy's HTTPS handler at runtime.
- Exact response bytes reach the existing XML parser; Markdown is never reconstructed as RSS.
- One bounded batch per Python process: at most 80 unique endpoints, 4 MiB per response,
  30-second downloads, four concurrent requests and one per domain.
- Robots is checked before feed retrieval; 404 means no robots file, other non-200 statuses
  fail closed. All redirects, login/denial responses and 429 stop that route.
  500/502/503/504 receive at most two retries after 2 and 4 seconds.
- Registered endpoint hosts must resolve only to global IP addresses. This DNS preflight
  does not replace a network egress policy or eliminate DNS rebinding risk.
- Missing/invalid RSS dates are quarantined, Atom alternate HTML links are selected,
  publication precedes updated timestamp when both exist, and RSS1/RDF is rejected.
- Retrieval status/time is retained in `reports/pipeline/rss_collection_manifest.json`.
  Preserve that ignored file as a workflow artifact; it is not generated source data for Git.
- Legacy `CRAWL_FULLTEXT` Scrapling calls are disabled with an explicit Korean warning.
  Keyword and duplicate gates remain; no article/search-page traversal is added.

## 제한 / Limitations

Scrapy is the runtime feed engine. Firecrawl is used for bounded research by the agent;
there is no automatic Firecrawl RSS/body fallback in this patch. Full article enrichment
remains disabled pending an access-reviewed Scrapy/Firecrawl route. No Selenium crawler is
needed from the evidence currently available, and none is installed.

The batch prefetches all registered RSS alternatives before evaluating the existing winner
chain. The selected winner and dedup rules remain unchanged, but lower fallback URLs may
be attempted even when the first feed succeeds. The 80-endpoint batch cap bounds this
difference. Requests never follow article links. Running the batch a second time in the same
Python process raises a clear error because Twisted reactors cannot be restarted.
Use the existing job-per-process CLI pattern.

Date-only evidence stays date-only. This patch does not make feed items model eligible,
reconstruct historical availability, or claim complete as-of provenance downstream.
Original timestamps are retained during parsing; the existing digest aggregation does not
serialize every article field into its historical CSV.

## 검증 / Validation

`python -m unittest discover -s tests -p test_rss_transport.py -v`: 11 tests passed against
the rebuilt Scrapy 2.19.0 / Twisted[tls] 25.5.0 image. A live check against the
Farmdoc Daily RSS feed returned valid RSS bytes and a retrieval timestamp. The initial
Scrapy 2.13.3 / Twisted 26.10.0 combination failed its HTTPS handler; pinning Twisted
resolved that runtime failure.
The tests use stdlib fixtures, mocked Scrapy request/response lifecycle and a minimal
timestamp stand-in for isolated parser tests. They cover valid/empty feeds, malformed/RDF/
HTML/DTD input, credential/private URLs, DNS private results, robots denial/absence,
redirect/401/403/429 non-retry, bounded transient retries, exact bytes, UTC retrieval time,
missing/invalid dates, Atom article links and disabled Scrapling.

The full daily collection on 2026-11-19 completed with 16 of 31 registered endpoints
succeeded, 8 blocked, and 7 failed. The blocked set includes Google News RSS (robots denial)
and GrainCentral (robots verification failure); failures include six HTTP 404 endpoints and
World-Grain XML validation. GDELT returned repeated 429 / one invalid JSON response and was
skipped after its configured retry limit. The resulting digest appended six signals across
four indicators. Firecrawl's bounded search result was reviewed separately; its soybean-oil
market result was dated 2026-04-13 and was excluded from current-day signals as stale.

`python -m compileall -q scripts src`: passed during the initial migration review.

No full repository regression suite was run. The batch produced its report and manifest in
the project repository. The preview HTML already present for 2026-11-19 was not regenerated
by this collection run: the unstructured digest is a separate reporting input, and the
release-gate snapshot manifest is not present.

Pin exists in the official repository:
https://github.com/scrapy/scrapy/releases/tag/2.19.0
API reference consulted: https://docs.scrapy.org/en/latest/topics/api.html

