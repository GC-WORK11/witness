# Saved-answer repair benchmark (QUEST facet graph)

Measures the product claim end-to-end: a mutation workload over a 325k-document facet graph in
HydraDB, comparing selective repair of saved answers against full recomputation, with hash-exact
correctness gates.

## Workload definition (pinned, SHA256SUMS in this folder)
- `quest-iter9-saved-answer-workload-queries.jsonl` — 256 saved queries (positive/negative facet clauses + residual text atoms)
- `quest-iter9-saved-answer-workload-mutations.jsonl` — 10 batches (single add/remove, mixed, broad-hot 25-op)
- `quest-iter9-saved-answer-dependency-index.json` — key/residual -> query dependency index
- `quest-iter9-saved-answer-expected-stage-hashes.json` — SQLite-reference expected stage hashes (independent oracle)
- `quest-duplicate-titles.json` — 78 quarantined duplicate-title rows, excluded by construction

## Corpus input (not redistributed)
The facet export (`quest-facets-v1.jsonl`, ~75MB) derives from the public QUEST documents
(https://storage.googleapis.com/gresearch/quest/documents.zip) through `scripts/extract_quest_facets.py`
— deterministic, pinned by upstream revision. Of the 325,505 QUEST input rows, 78 duplicate-title
rows are quarantined and excluded from the exported universe (325,427 rows exported). 592 of the
exported rows carry zero facets; they remain part of the exported query universe.

## Endpoint reproduction
A write-capable endpoint is reproduced exactly by `scripts/rebuild_catalog_full.sh` (committed):
it starts the packaged HydraDB graph-node as a continuous writer over a fresh local store
(`bolt://127.0.0.1:7687`, plaintext local provider, token at the path the script exports) and
ingests the catalog. For the benchmark alone, the same node environment variables documented in
that script are sufficient — point `WITNESS_BOLT` at the writer and run the workload. Restored
snapshots are read-only by design (see evidence/vercel-package-verification.md): rollback claims
are only ever made against a verified disposable store, never the shipped catalog.

## Honesty notes (current)
- The corpus is the deterministic pinned facet export (`EXPORT_RAW_PIN`/`EXPORT_SEMANTIC_PIN` in
  `run_workload.py`, enforced before any run); no store cold-scan claim is made — `scan_doc` is
  not invoked and `cold_seconds` does not masquerade as a build measurement.
- The verdict is `fail` unless: stage-0 baseline exact, every batch maintained=rerun exact, zero
  revert errors, AND post-revert verification restores every workload-touched pair exactly
  (retry-aware readback, mismatches recorded in the report).
- The report is written atomically (tmp + replace) and persisted even when a batch exception
  propagates, so a failed run never loses its revert/verification evidence.
- Pre-repair evidence (v5 and earlier, null verdicts) is superseded — only reports produced by
  the current harness count.

## Running

```
python3 benchmark/saved-answer-repair/run_workload.py   # canonical portable entrypoint; see benchmark/Makefile quest-clean-smoke / quest-clean-full
```

Gates: stage-0 baseline must be 256/256 exact vs SQLite reference; every batch must be
maintained=rerun exact. The mutation writes are verified against the store with retry-aware
readback (HydraDB local provider readers lag writes up to ~5s).

## Results
See `evidence/` for the final validated report and the honest distribution of selective-vs-rerun
ratios by mutation breadth.
