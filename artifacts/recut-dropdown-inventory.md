# Recut dropdown — catalog coverage inventory

Measured 187 curated era-spanning suggestion titles against the live deployed `/v1/catalog/resolve` endpoint (post-resolution-fix), December 15 2026.

## Headline

| resolution outcome | count | share |
|---|---|---|
| in catalog (ok) | 10 | 5% |
| ambiguous (picker) | 6 | 3% |
| empty → live Wikipedia ingest path | 171 | 91% |

The curated catalog is deliberately small — it was built around overlapping cast/director webs for connection demos. The dropdown is a **selection convenience, not a coverage claim**: 171 of 187 famous titles resolve empty and route through the live Wikipedia ingest path (verified working end-to-end with full provenance, e.g. 'the godfather' → ingested from live fetch). First-selection latency for out-of-catalog titles is the honest cost of real ingestion; the coverage hint in the UI says so before the search runs.

## In catalog (resolve ok)
- 12 Years a Slave
- Django Unchained
- Fight Club
- Inglourious Basterds
- Pulp Fiction
- Reservoir Dogs
- Seven
- The Grand Budapest Hotel
- Thelma & Louise
- Zodiac

## Ambiguous — true multi-edition titles, picker required (resolution fix verified working)
- Alien
- Die Hard
- Her
- Roma
- Titanic
- Toy Story

## Empty — routes to live ingest
171 titles; full machine-readable list in this commit's probe data. Examples: 12 Angry Men, 1917, 2001: A Space Odyssey, A Few Good Men, A Quiet Place, Aliens, Almost Famous, Amadeus, Amelie, American Beauty, Annie Hall, Anora…

## Reproduction

Probe = POST /v1/catalog/resolve per title with the canonical casing in `apps/films-data.js`; run against the deployed service. Titles are curated for cross-era fame (1950s–2020s) and cast/director connectivity, not for catalog overlap.
