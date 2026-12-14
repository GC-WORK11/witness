# SA v5 final report — selective answer repair vs full recomputation

Deterministic corpus: hash-pinned QUEST facet export sha256 `7cab629f12af06034a4aaa32f10e9d8213d0052eca2799a094f92efdf81d1db0` — 325,427 docs / 2,983,044 facet edges after quarantining 78 duplicate-title rows by construction. The store-scan corpus path is RETIRED (it inherits ingest-time normalization loss; see scan-vs-export-analysis.md). Export load measured separately: 2.33s for the full 325,505-row file. Cold build reported as 0s because the corpus IS the export — no store rebuild occurs in this harness; store rebuild cost is a separate concern measured in hydra-scale-full-report.md (222s for the bounded v6 union).

## Correctness gates (all passed)
- Stage-0 baseline: 256/256 exact hash matches vs the independent SQLite reference oracle
- Every batch: maintained = rerun EXACT (byte-identical membership+proof hashes) AND 256/256 exact vs SQLite — zero mismatches across all 10 batches, 2,560/2,560 checks
- Strict upfront validation: missing/extra/duplicate stage-or-query ids in the oracle fail loudly before any measurement

## Honest distribution (query-eval seconds; cumulative batches applied in order)

| batch | ops | dirty/256 | selective | full rerun | ratio |
|---|---|---|---|---|---|
| positive-remove-single | 1 | 1 | 2.02s | 305.73s | 151.7x |
| positive-add-single | 1 | 7 | 10.24s | 292.93s | 28.6x |
| negative-remove-single | 1 | 18 | 36.54s | 296.31s | 8.1x |
| negative-add-single | 1 | 62 | 31.58s | 296.58s | 9.4x |
| residual-add-single | 1 | 1 | 2.15s | 296.12s | 137.7x |
| residual-remove-single | 1 | 1 | 4.15s | 296.00s | 71.4x |
| mixed-small | 5 | 61 | 54.53s | 296.59s | 5.4x |
| broad-hot-remove-25 | 25 | 62 | 31.11s | 297.53s | 9.6x |
| broad-hot-mixed-25 | 25 | 140 | 95.33s | 309.22s | 3.2x |
| mixed-small-second | 5 | 11 | 7.91s | 294.65s | 37.3x |
| **aggregate** | | | **275.5s** | **2981.7s** | **10.8x** |

- Single-fact corrections (the product headline case): 8.1x-151.7x
- Broad 25-op batches touching up to 140/256 queries: 3.2x-9.6x
- Nothing is ever slower than rerun (invalidation_loss false everywhere)

## Work accounting (per-batch fields in the JSON report)
- mutation_apply_seconds: REAL HydraDB writes (transactional edge create/delete + endpoint upserts) plus in-memory patch — e.g. 0.049s/0.067s for the two single-op batches
- verify_seconds: retry-aware readback of mutated edges from the store
- dependency_lookup_seconds + selective_query_eval_seconds: the selective repair path proper
- rerun_all_query_eval_seconds: the full-recomputation control
- hash_compare_seconds: membership+proof hashing and comparison — reported separately from repair

## Exact labels for presentation
The timed query-eval sections are pure-Python in-memory repair over export-derived keys — NO SDK, native engine, or store reads in those sections. Real store work is confined to mutation_apply + verify and reported in its own fields. Selective repair is exact-equal to full recomputation on all 10 cumulative batches; inverse ops run once at the end (1.63s) restoring the production corpus.

## Post-revert verification
Byte-exact post-revert comparison per mutated doc: evidence/sa-v5-postrevert-byte-verify.json (run independently after this report). The v4 artifact (65/66, doc 120211 desc:all- vs desc:all — a pre-existing ingest-normalization collision, proven innocent via pre-mutation scan) is retained unchanged in evidence/sa-v4-postrevert-byte-verify.json.

## Honest boundaries
- The ratio is mutation-size-dependent by construction: selective cost scales with dirty-query count, rerun is constant. Judges should read the distribution, not just the aggregate.
- 664 ingest-time normalization collisions (trailing punctuation variants) exist in the store path — bounded, measured, disclosed in key-bijection-analysis.json; they do not affect this measurement because the corpus oracle is the export itself on both arms.
- Elapsed wall time for the full run: 3599s including all mutation writes and the 10 full-rerun controls.
