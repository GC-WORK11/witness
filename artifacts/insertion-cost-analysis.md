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

Insertion is the cheapest stage in the pipeline by two orders of magnitude — its cost is bounded by the budget-24 candidate examination cap, and coverage analysis is pure Python set operations over content terms. The mechanism's cost is not query-time.

## The honest cost: memory and construction, not latency

| structure | size | notes |
|---|---|---|
| corpus-scale mention adjacency (5.2M passages, 23.27M edges) | **778.7 MB** pickle in memory | fwd 4,657,533 sources / rev 1,209,419 targets |
| one-time graph load | 42.1 s | unpickle, single-threaded |
| one-time graph construction from raw corpus | ~8 min total wall (title map 64s + scan 34s + assembly 357s, 22 workers) | amortized zero per query — offline indexing cost |
| dense embedding matrix per 1000-doc pool | 1.54 MB | benchmark/latency-memory comparison |
| graph nodes+edges per 1000-doc pool (pool-local PPR structure) | 0.75 MB | same comparison |

Honest framing, both directions: the coverage-insertion mechanism as measured uses the corpus-scale mention graph — 779MB resident — because bridges come from outside the pool. The pool-local PPR structure remains small (0.49× dense). A deployment needing insertion over a 5.2M-passage corpus pays the corpus-scale graph memory; a deployment with pool-scale corpora (the SDK's target shape) pays proportionally little. Construction is offline indexing cost comparable in spirit to building a vector index, and cheaper than LLM-based graph construction by orders of magnitude (regex mention extraction, zero GPU, zero LLM tokens — compare GraphRAG-Bench indexing at ~10× corpus size in LLM tokens).

## Cost per question — the cascade economics that matter

The CE cascade dominates query-time cost (~880ms GPU per query uncached). Measured cache economics from the cohort burns: cross-arm cache hit rates of 88.6-99.5% mean incremental arms cost minutes not hours. Within one arm, per-query caching across repeated or overlapping workloads is deployment-dependent and not claimed. Insertion adds at most 2 novel documents per query to the CE input vs the pool-only baseline — worst-case CE cost increase 2%.

## Summary table for the morning headline

| system | retrieval latency/q (CPU) | retrieval memory | cascade total/q (GPU, uncached) |
|---|---|---|---|
| dense-only vector RAG | ~15 ms | 1.54 MB/pool + embed matrix | ~880 ms |
| canonical witness (PPR+insert) | ~115 ms + 0.2 ms | 0.75 MB/pool-local + 779 MB corpus-scale (insertion) | ~880 ms + ≤2% |

The latency honesty from the depth-1000 addendum stands unchanged: graph retrieval is ~8× slower than dense scan at depth-1000 in serial CPU measurement; insertion is free; CE cost is identical across arms. The case for the mechanism is quality per the controlled matrix, not speed.
