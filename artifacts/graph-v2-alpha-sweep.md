# Graph-v2 alpha sweep — HotpotQA dev, exploratory (2026-12-14)
CPU-only pool-scoped graph propagation fused with dense scores. Dev split is selection-contaminated per README honesty note; sweep is exploratory evidence, not tuned selection. Unclustered raw-count bootstrap semantics.

## Method (deviations documented)
spaCy noun_chunks (no LLM) → phrase+passage nodes; co-occurrence via passage nodes only (no typed relations); NO synonymy edges (GPU-dependent, pending); pool-local df specificity (1/df); PPR damping 0.5 exact HippoRAG; lexical seeding with token-overlap fallback (93.7% exact match coverage, 9/5447 empty); convex fusion alpha*dense+(1-alpha)*ppr, min-max normalized per query.

## Full curve — nDCG@10 / recall@10
| alpha (dense weight) | nDCG@10 | recall@10 |
|---|---|---|
| 1.0 pure dense | 0.7233 | 0.7297 (matches frozen published exactly — pipeline validated) |
| 0.9 | 0.7351 | 0.7429 |
| 0.75 | 0.7464 | 0.7550 |
| 0.5 | 0.6537 | 0.7311 |
| 0.25 | 0.5952 | 0.6903 |
| 0.1 | 0.5635 | 0.6661 |

Positive band alpha 0.75-0.9 (10-25% graph weight): beats dense-only across the whole region, not knife-edge. At alpha<=0.5 graph noise dominates — fusion-tax asymmetry confirmed.

## Significance (alpha 0.75 vs dense-only, per-query)
- nDCG@10 mean delta +0.0232, bootstrap 95% CI [+0.0204, +0.0259] excludes zero
- win/loss/tie nDCG: 996/596/3855; recall +0.0253, w/l/t 366/91/4990
- Wins concentrate in a minority of queries — helps multihop-integration cases specifically, consistent with literature mechanism.

Validation: recall@100 invariant matches pool ceiling 83.22% exactly; PPR toy-graph unit test passed.
