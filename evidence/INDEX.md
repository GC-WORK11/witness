# Evidence index — what to verify and where

Every claim the project makes, with its proof artifact. Ordered for a judge or reviewer.

## Headline claims

| Claim | Proof | Status |
|---|---|---|
| Selective repair is exact-equal to full recomputation on all 10 mutation batches, 256/256 exact vs independent SQLite oracle | `sa-v4-final-report.md`, `sa-workload-graph-v4-report.json` | VERIFIED (v5 rerun on deterministic corpus in progress) |
| One edit produces one visible answer change with decisive-assertion attribution | `pkg-browser-suite.json` impact_contract_verified | VERIFIED live |
| Undo restores byte-exactly | `sa-v4-postrevert-byte-verify.json` (65/66 exact; 1 pre-existing ingestion divergence proven innocent) | VERIFIED |
| Real multi-source survival with two independent publishers | `firstparty-ingest-report.json` + `../tests/test_multisource_survival.py` (5/5) | VERIFIED live |
| Graph intervention improves retrieval over dense/fusion baselines on full dev split | `hydra-scale-full-report.md` + `hydra-v6-replay-report.md` (D: 5,447/5,447 exact parity through real HydraDB reads in BOTH frozen replay and independent no-qrels generation lanes, empty mismatch logs) | VERIFIED, dev-only |
| Same SDK package powers both reference apps | `pkg-backend-identities.json`, `pkg-browser-suite.json` | VERIFIED |

## Honest negatives and boundaries (read these too)

- `final-independent-generation-report.md` — consolidated: independent generation validation, strict metrics, matched-control deficits, matched-slot sensitivity, v6 actual-HydraDB exact replay, v5/v6 hash lineage
- `hotpotqa-matched-slot-sensitivity-addendum.md` — both matched-slot graph arms beat matched controls significantly; truncation losses disclosed exactly
- `witness-sdk-round11-verification.md` — B's independent defect-free verification of the release-candidate wheel
- `adaptive-choices-v4-v6.md` — v5 GPU dense+graph only; v5/v6 control attribution; query-dependent prefix union disclosure
- `multisource-independence-investigation.md` — Wikidata fails independence (imports Wikipedia); multi-source tested with studio pages instead
- `matched-reader-feasibility.md` — matched-LLM-reader eval BLOCKED as unverifiable on documented free capacity; zero inference run
- `key-bijection-analysis.json` — 677 normalization collisions (0.26%), bounded measured loss at ingest
- `scan-vs-export-analysis.md` — store-scan vs export oracle divergence root cause
- `namespace-divergence-note.md` — v4/v7 snapshot drift incident and fix
- `hydra-scale-full-report.md` — graph alone BELOW fusion on nDCG (-1.35pp); fusion+graph is strongest
- `primary-source-rights.md` — licensing/display boundaries per source class

## Operations and packaging

- `vercel-package-verification.md` — cold-start, byte-exact replay, size 387.3MB under the 500MB standard limit (corrected)
- `pkg-backend-identities.json` — graph-node v0.5.0 commit 58390740, binary SHA256, store snapshot identity
- `pkg-browser-suite.json` — zero-console-error browser verification incl. deep First Call / Recut flows
- `gpu-replication-receipts.md` — GPU-exact dense arm replication receipts
- `walkthrough-factsheet.md` — the exact demo script with verified numbers and phrasings

## Reproduction entry points

- `../benchmark/README.md` and `../benchmark/saved-answer-repair/README.md` — harness, pinned inputs, rules
- `../tests/test_sandbox_e2e.py`, `../tests/test_sandbox_v2_identity.py`, `../tests/test_multisource_survival.py` — live-graph proofs
- SDK quickstart: `python -m witness.quickstart` in a clean venv (verified by two independent machines)
