# Same-film multi-source survival: UNTESTED, with reason (2026-12-13)

## Requirement
The harness scenario `same-film-evidence-vs-assertion` needs a cast/credit assertion supported by
two genuinely independent sources, so that withdrawing one leaves the assertion alive.

## Investigation (chain directive option a)
Wikidata was the candidate second source. Checked upstream independence directly against the
live Wikidata API:

- Fight Club (Q190050): director 1 statement, cast 28, writer 2. Every referenced statement cites
  **P143 "imported from Wikimedia project"** — i.e. the statement was bulk-imported FROM Wikipedia.
  Since the Witness film catalog derives from Wikipedia-family text, P143-referenced Wikidata
  statements are the SAME upstream, not an independent source.
- Pulp Fiction (Q104123): 38 credit statements — 25 carry no reference at all, and **zero** carry
  any non-P143 reference.

Conclusion: Wikidata film credits are either unreferenced (unverifiable provenance) or
Wikipedia-imported (same upstream). Neither satisfies the independence requirement, so no
ingest extension was made. Fabricating independence is not an option.

## Status — RESOLVED 2026-12-13 13:40 IST
The chain located two first-party studio sources independent of Wikimedia:
- https://www.20thcenturystudios.com/movies/fight-club ("co-starring Brad Pitt and Edward Norton
  and directed by David Fincher" — official studio page, fetch sha pinned in evidence/firstparty-ingest-report.json)
- https://www.miramax.com/movie/pulp-fiction/ (og:description "Directed by Quentin Tarantino. With John Travolta, Samuel L Jackson, …")

scripts/ingest_firstparty_credits.py ingests exact-span attributed excerpts as separate source_ids
into the catalog. tests/test_multisource_survival.py verifies on the live endpoint, all PASS:
fincher→fight-club carries 2 independent supports (catalog-quest-3580 + 20thcenturystudios-fight-club);
withdraw first-party → survives on wikimedia support; withdraw wikimedia → survives on studio support;
withdraw assertion → gone; undo → baseline exact. The original UNTESTED verdict below is preserved
for the record; it was correct for Wikidata as a source.

## Original investigation (superseded) The SDK-level semantics ARE verified directly:
the overlay machinery applies evidence-level withdrawal to multi-support facts correctly
(2 supports, withdraw 1, assertion survives with exactly the remaining support; withdraw both,
assertion dies) — verified in `witness-sdk/tests/test_overlay_withdrawal.py` against live HydraDB.
What remains untested is the same scenario on real multi-source film data in the demo catalog,
because no independent second source exists in the available data.

## Disclosure: hand-selected extraction
The first-party credit importer (scripts/ingest_firstparty_credits.py) uses hand-selected span patterns
for the two known studio pages, not a general extraction system: 6/6 excerpts were verified live by the
audit chain (including the David Fincher attribution on the 20th Century Studios page). What the survival
proof demonstrates is the general mechanism — independent-source support union, per-source withdrawal,
exact undo — not generalized studio scraping. A general importer is out of scope for this release.
