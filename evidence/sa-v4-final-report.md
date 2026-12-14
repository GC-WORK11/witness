# SA v4 final measurement — selective repair vs full rerun (2026-12-13)

## What is measured (exact labels)
- workload: 256 saved facet-graph queries over 324,835 docs / 2,983,044 edges in HydraDB
  (namespace quest-facets-graph-v4), 10 CUMULATIVE mutation batches — each batch builds on the
  mutated state left by the previous ones; all ops are reverted in inverse order ONCE at the end
- `selective_query_eval_seconds`: pure-Python in-memory repair of only dirty queries over export-derived
  dockeys (satisfying group-index proof entries). No SDK, no native engine, no store reads in the timed section.
- `rerun_all_query_eval_seconds`: the same evaluator over all 256 queries — the honest full-recomputation baseline.
- mutation writes/verification are real HydraDB mutations measured separately (mutation_apply/verify fields);
  0s reused store warm setup (dockeys cached in memory). The verify step during writes checks edge
  presence only, not byte parity. Post-revert byte comparison ran separately AFTER the measurement
  (local validation artifact `postrevert-byte-verify.json`): 65/66 mutation-touched docs byte-exact vs the
  frozen export keysets; the one divergence (doc 120211 desc:all vs desc:all-) PRE-EXISTED the
  workload — it appears in the independent scan-vs-export diff captured before any mutation, so it
  is an ingestion-time key normalization artifact, not revert damage.
- correctness gates: every batch maintained=rerun exact AND 256/256 exact vs the independent SQLite reference.
  Both passed on all 10 batches; harness validation rejects missing/extra/duplicate reference ids upfront.

## Results per batch
| batch | label | dirty/256 | selective s | rerun s | ratio | exact gates |
|---|---|---|---|---|---|---|
| 0 | positive-remove-single | 1 | 2.62 | 450.80 | 171.9x | pass |
| 1 | positive-add-single | 7 | 14.36 | 474.25 | 33.0x | pass |
| 2 | negative-remove-single | 18 | 58.14 | 469.29 | 8.1x | pass |
| 3 | negative-add-single | 62 | 49.17 | 459.21 | 9.3x | pass |
| 4 | residual-add-single | 1 | 2.62 | 473.68 | 180.8x | pass |
| 5 | residual-remove-single | 1 | 5.96 | 459.82 | 77.2x | pass |
| 6 | mixed-small | 61 | 86.12 | 459.83 | 5.3x | pass |
| 7 | broad-hot-remove-25 | 62 | 44.51 | 455.39 | 10.2x | pass |
| 8 | broad-hot-mixed-25 | 140 | 95.74 | 293.73 | 3.1x | pass |
| 9 | mixed-small-second | 11 | 7.41 | 296.03 | 40.0x | pass |

Aggregate: selective 366.6s vs rerun 4,292.0s across the workload (11.7x).

## Honest reading
- The ratio is mutation-size-dependent BY CONSTRUCTION: selective repair cost scales with the number
  of dirtied queries and their individual evaluation cost, while rerun cost is constant-ish.
  Single-op batches (1 dirty query) land at 77.2-180.8x; single-op batches overall span 8.1-180.8x;
  broad 25-op batches touching half the workload degrade to 3.1-10.2x; nothing ever becomes slower
  than rerun in this workload.
- Per-dirty-query cost varies (batch 2: 18 dirty in 58s vs batch 3: 62 dirty in 49s) — dirty queries
  differ in result-set size and clause structure; there is no flat per-query repair cost.
- rerun times drop in batches 8-9 because mutations there shrink candidate sets (hot-key removal);
  the comparison remains exact per batch because both arms evaluate the same post-mutation state.
- mutation_apply seconds are small because mutation batches are 1-25 operations; the workload does
  not claim high-throughput ingest, and none is claimed.
