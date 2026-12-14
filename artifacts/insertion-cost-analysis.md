# Cost and latency per query — the complete pipeline accounting

2026-12-15. HotpotQA dev setting, fixed hardware (this box: CPU-only retrieval, NVIDIA T4 for CE), measurement discipline identical to benchmark/latency-memory/REPORT.md. This completes the cost+latency triangle alongside the accuracy evidence.

## Query-time cost decomposition (per query, depth-1000 pool setting)

| stage | cost | measurement |
|---|---|---|
| dense retrieval baseline | ~15 ms | neural query encoding dominates (~14.5ms); bare scan 0.25ms |
| PPR reweighting stage | ~115 ms serial CPU (graph build 59.5 mean/78.5 p95 + PPR 47.7/68.8) | benchmark/latency-memory/REPORT.md depth-1000 addendum |
| coverage-bridge insertion stage | **0.208 ms mean / 0.22 p50 / 0.406 p95 / 0.85 max** | 500-query fixed sample, this measurement, in-process corpus dict |
| CE cascade stage | ~880 ms uncached (100 pairs × ~8.8ms/pair T4 fp16 batch-32); sub-linear amortized with cross-arm cache | measured cohort burns: 544,700 pairs ≈ 80 min uncached, 39,880 pairs ≈ 6.5 min cached |
| LLM answer generation | not measured — retrieval-only evidence, no accuracy claims | — |

Marginal query-time insertion is the cheapest stage in the pipeline by two orders of magnitude after the multi-GB corpus-scale state is already loaded — its cost is bounded by the budget-24 candidate examination cap, and coverage analysis is pure Python set operations over content terms. The mechanism's cost is not query-time.

## The honest cost: memory and construction, not latency

| structure | size | notes |
|---|---|---|
| corpus-scale mention adjacency (5.2M passages, 23.27M edges) | **778.7MB serialized / ~5.27GB RSS** | fwd 4,657,533 sources / rev 1,209,419 targets |
| one-time graph load | ~43 s measured | unpickle, single-threaded; graph-only RSS delta ~5.27GB in Child-D measurement |
| mandatory lowercased corpus text dictionary | **1.60GB serialized / ~2.84GB incremental RSS** | required by coverage insertion for `fetch` passage text; combined graph+corpus state ~8.11GB additional RSS |
| one-time graph construction from raw corpus | ~6-8 min total wall (upstream components sum ~455s; Child-D independent construction measured 373.96s) | amortized zero per query — offline indexing cost |
| dense embedding matrix per 1000-doc pool | 1.54 MB | benchmark/latency-memory comparison |
| graph nodes+edges per 1000-doc pool (pool-local PPR structure) | 0.75 MB | same comparison |

Honest framing, both directions: the coverage-insertion mechanism as measured uses the corpus-scale mention graph because bridges come from outside the pool. The serialized adjacency is 778.7MB, but Child-D measured the current Python representation at about 5.27GB additional RSS after load. The insertion mechanism also requires the lowercased corpus text dictionary (1.60GB serialized, 5,233,329 rows); combined graph+corpus runtime state measured about 8.11GB additional RSS, with graph+corpus load taking about 52s in-process. The pool-local PPR structure remains small (0.49× dense). A deployment needing insertion over a 5.2M-passage corpus pays the corpus-scale graph memory; a deployment with pool-scale corpora (the SDK's target shape) pays proportionally little. Construction is offline indexing cost comparable in spirit to building a vector index, and cheaper than LLM-based graph construction by orders of magnitude (regex mention extraction, zero GPU, zero LLM tokens — compare GraphRAG-Bench indexing at ~10× corpus size in LLM tokens).

## Cost per question — the cascade economics that matter

The CE cascade dominates query-time cost (~880ms GPU per query uncached). Measured cache economics from the cohort burns: cross-arm cache hit rates of 88.6-99.5% mean incremental arms cost minutes not hours. Within one arm, per-query caching across repeated or overlapping workloads is deployment-dependent and not claimed. Insertion adds at most 2 novel documents per query to the CE input vs the pool-only baseline — worst-case CE cost increase 2%.


## Public reproducibility and validity caveats

The insertion timing rows/scripts/config/checksums for the 500-query measurement are not present in public custody, so the exact published sample statistics are not byte-verifiable. Child-D independently profiled the exact `augment_v5` mechanism at **0.171 ms mean / 0.316 ms p95** over the full dev cohort, so the **0.208 ms mean** magnitude is plausible/conservative, but the published artifact lineage still requires custody repair. Child-D also independently regenerated the corpus-scale graph: construction measured **373.96 s** total (48.50 s title map + 27.84 s scan + 297.66 s assembly) versus the claimed roughly 455 s, and the serialized adjacency file is exactly **778,668,915 bytes**. Construction-cost magnitude is therefore supported, but “778.7 MB pickle in memory” is false as resident-memory framing: serialized adjacency size is 778.7MB while Child-D measured ~8.11GB additional RSS after loading the graph plus mandatory lowercased corpus dictionary. The CE cache rows also need correction: independent cross-artifact comparison finds score variation in ~3.7% of overlapping `(query,doc)` pairs versus older frozen CE artifacts, with fp16-granularity-shaped differences. Cache reuse is therefore not deterministic per pair across these artifact generations, although exact cause is unresolved and dense-vs-graphon frozen overlaps are bit-identical. Finally, “worst-case CE cost increase 2%” is a cache-miss/incremental-cost statement only: insertion substitutes documents inside a fixed top-100 and does not increase uncached pair count.

## Summary table for the morning headline

| system | retrieval latency/q (CPU) | retrieval memory | cascade total/q (GPU, uncached) |
|---|---|---|---|
| dense-only vector RAG | ~15 ms | 1.54 MB/pool + embed matrix | ~880 ms |
| canonical witness (PPR+insert) | ~115 ms + 0.2 ms | 0.75 MB/pool-local + ~8.11GB RSS corpus-scale insertion graph+corpus state | ~880 ms + ≤2% |

The latency honesty from the depth-1000 addendum stands unchanged: graph retrieval is ~8× slower than dense scan at depth-1000 in serial CPU measurement; marginal insertion latency is small after state load; CE pair count is identical across arms. The memory/state cost of insertion is large. The case for the mechanism is quality per the controlled matrix, not speed.
