# Freeze, leakage, and reproducibility audit checklist

## Split custody

- [ ] Public input revision and SHA256 match `hotpotqa/pinned.json`.
- [ ] Train/dev query counts and qrels counts match pins.
- [ ] Test files, if fetched, are hash-verified but not inspected row-by-row.
- [ ] No test retrieval, scoring, tuning, error analysis, or adaptive rerun has occurred.
- [ ] The final test release decision, scorer hash, input hashes, arm hashes, and config hashes are recorded before test scoring.

## Metric correctness

- [ ] nDCG uses 1-based rank contribution `rel / log2(rank + 1)`, equivalently zero-based `1 / log2(i + 2)`.
- [ ] recall@k is retrieved-gold-count divided by total gold count (two per HotpotQA query), not hit-any.
- [ ] coverage@k requires both positive documents inside rank k.
- [ ] Paired intervals use connected-component clusters of queries sharing positive documents.
- [ ] Dense/BM25/fusion outputs cross-check against `pytrec_eval` where applicable.

## Serialization correctness

- [x] Every ranking has exactly 100 rows per query for frozen HotpotQA arms; scorer entry points fail closed otherwise.
- [x] Ranks are contiguous 1..100 and document IDs are unique within query; duplicate ranked docs are fatal.
- [x] Scores are finite and nonincreasing in explicit rank order; bit-identical ties use lexical doc-ID order.
- [ ] Intervention runs never use raw score `0.0` for inserted docs followed by positive-scored docs.
- [ ] If scores are synthetic rank-preserving values, config says so explicitly.
- [ ] Abstentions copy base `(rank,doc_id)` order exactly.

## Scoring entry-point enforcement

- [x] qrels/run query universes are identical; missing or extra run queries are fatal rather than zero-averaged or silently ignored.
- [x] duplicate qrels `(query_id,corpus_id)` pairs are fatal.
- [x] scoring wall time is measured inside the scorer process; no hardcoded zero remains, and retrieval time is reported separately.
- [x] `make eval-hotpotqa-dev` exists for dev-only dense/fusion evaluation. It does not touch test.

## Leakage audit

- [ ] Plan/query construction uses only the natural query string and declared corpus evidence.
- [ ] No qrels, gold document IDs, answer cardinality, templates, `original_query` marks, or scorer metadata feed candidate generation or ranking.
- [ ] `pilot.py` and `pilot_v4.py` must be attached and audited before final graph claims or full graph-generation reproduction; `pilot_v5.py` alone is insufficient because it imports both.
- [ ] Controls use the same query-only information and intervention budget semantics.
- [ ] Shuffled/random/type-frequency controls are intervention-count and slot matched.

## Negative-result preservation

- [ ] Feedback/RM3 losses remain in the record.
- [ ] Graph losses, abstentions, broken-coverage transitions, and control failures remain in the record.
- [ ] Dev-posthoc diagnostics are labeled posthoc and not silently converted into frozen settings.
- [ ] Any invalid/superseded artifact is quarantined rather than deleted.
