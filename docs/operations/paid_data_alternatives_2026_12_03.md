# Paid data: free sources and inferred substitutes (2026-12-03)

Owner request 2026-12-03: "Investigate getting paid data free or inferring it — rationale, methodology, accuracy."
Labels: CONFIRMED (measured here), INFERENCE (reasoned, not measured), DATA GAP (no free benchmark to measure against).

## Summary

| Paid item | What it is for | Free substitute in use or proposed | Accuracy (how measured) | Verdict |
|---|---|---|---|---|
| Trading Economics API | daily prices: Brent, WTI, palm, rapeseed, sunflower, BDI | Monthly TE Excel uploads (owner) + FRED series collected daily since 12-03 | Back-test below (CONFIRMED) | WTI: like-for-like. Brent: usable, not identical. Palm/sunflower: monthly context only. Rapeseed: FRED is the **oil**, TE is the **seed**, not comparable. BDI: no free daily source; monthly upload stays. |
| Platts / Fastmarkets CFR basis (Korea, Argentina, Brazil, US) | the basis layer of the landed price (G2 band, G3 timing) | Implied residual = Korea customs CIF minus CBOT for the same month (`src/forecasting/landed_cost.py`) | No free benchmark to score against (DATA GAP). Cross-check: GAIN Seoul 2026 CIF by origin matches the customs figures, but it is built from the same customs source, so it is not independent | Keep as a "reference range" only. It is monthly, about 45 days late, and mixes basis, freight and timing. A daily CFR quote still needs a paid quote (decision queue DQ-1). |
| Baltic BCAA (vegetable-oil tanker freight) | freight layer for Korea-bound cargoes | (a) BDI is dry bulk, not tanker, and is not used as a proxy. (b) Proposed: US export unit value (GATS, FOB) vs Korea customs CIF from the US, same month: the gap is freight + insurance + timing | INFERENCE; not yet computed. It can be scored against the 2021-22 and 2024 freight shocks once built | Build the GATS-vs-customs proxy (monthly). A daily tanker rate needs a Baltic licence (DQ-2). |
| AIS vessel positions | strait risk (Hormuz, Malacca, Panama), route delays | aisstream.io free key (owner renewed 2026-08-28) | Counts only, no cargo type or volume. Not a substitute for Kpler/Vortexa cargo tracking | Keep. Paid cargo tracking only if G3 needs cargo-level timing. |

## Back-test: Trading Economics vs FRED (CONFIRMED, server, 2010-01 to 2026-11)

Method: same dates (daily) or same months (monthly). Palm converted from MYR with FRED DEXMAUS, rapeseed from EUR with DEXUSEU.
"Level gap" = median |TE / FRED - 1|. "Return correlation" = correlation of log changes.

| TE series | FRED series | Frequency | Pairs | Level gap (median) | Level gap (95th pct) | Return correlation |
|---|---|---|---|---|---|---|
| WTI crude | DCOILWTICO | daily | 4,179 | 0.19% | 3.3% | 0.94 |
| Brent crude | DCOILBRENTEU | daily | 4,268 | 1.28% | 6.3% | 0.78 |
| Palm oil (Bursa, MYR) | PPOILUSDM (IMF palm oil) | monthly | 202 | 1.9% | – | 0.96 |
| Sunflower oil | PSUNOUSDM (IMF) | monthly | 174 | 21.3% | – | 0.80 |
| Rapeseed (Euronext seed) | PROILUSDM (IMF rapeseed **oil**) | monthly | 202 | 42.9% | – | 0.46 |

Reading:
- Palm row corrected 2026-12-07: the 12-03 row compared palm with PSOILUSDM, which is IMF **soybean** oil (gap 14.0%, r 0.67). The palm twin is PPOILUSDM (CONFIRMED, server; source `te_to_fred_impact_2026_12_07.md` §0).
- WTI: same instrument family; FRED can replace TE.
- Brent: TE is the ICE front-month future, FRED is the Europe spot assessment. Fine for levels and regimes,
  not for day-to-day changes (correlation 0.78).
- Palm, sunflower: IMF series are monthly averages of different contracts and delivery terms. Good for G1 monthly
  context and the vegetable-oil spread regime; not a daily price. Daily palm still comes from the TE monthly upload.
- Rapeseed: not the same product. Use FRED PROILUSDM only as "rapeseed oil, monthly"; keep TE rapeseed for the seed.

## What still needs a paid source (decision queue)

1. **Daily CFR basis quotes** (DQ-1, Platts or Fastmarkets): the implied residual cannot tell basis from freight.
2. **Daily tanker freight** (DQ-2, Baltic BCAA): no free daily tanker index exists.
3. **Daily BDI** (TE monthly upload covers history; a free daily feed died in 2026).

Nothing here is bought or subscribed. These are listed for the owner's decision only.
