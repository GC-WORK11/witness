# Latency + memory benchmark: graph vs dense retrieval, frozen HotpotQA pool setting

> **PUBLIC-REPRODUCIBILITY WARNING:** the measurement scripts currently hardcode private `/home/ubuntu/cework` paths and require missing `graphppr`/`nputil` inputs, so the reported numbers are internal measurements pending custody repair, not outsider-reproducible results. Scope warning: the dense proxy is local 384-dimensional bge-small, not the benchmark's precomputed 1,024-dimensional Cohere vectors, and the 1,000-passage pool is drawn from dense-top100-exposed passages rather than a uniform corpus sample.

Reproducible: `python3 bench_v2.py` (scipy CSR PPR). Setting: fixed 1000-doc pool (seed-42 sample of frozen corpus), 240 dev queries, identical CPU hardware, retrieval stage only (no CE rerank).

## Results (clean rerun, uncontended CPUs, 2026-12-14)

| measurement | mean ms | p50 ms | p95 ms |
|---|---|---|---|
| dense exact scan (core only) | 0.254 | 0.251 | 0.282 |
| graph PPR (core only, damping 0.5, tol 1e-6) | 2.468 | 2.442 | 2.753 |
| dense incl. neural query encoding (bge-small CPU) | 14.825 | 14.571 | 17.571 |
| graph incl. spaCy NP parse + seeding | 10.232 | 8.218 | 17.158 |

## Memory footprint (same 1000-doc pool)

| structure | size |
|---|---|
| dense embedding matrix (1000 x 384 fp32) | 1.536 MB |
| graph CSR adjacency (14,035 nodes / 17,708 edges, incl. id table) | 0.752 MB |

## Honest framing — both directions of the tradeoff

1. **Bare algorithm cores**: graph PPR is ~9.7x the dense scan (2.47ms vs 0.25ms mean). Both are milliseconds-tier at pool scale; this is NOT a universal speed-supremacy claim.
2. **User-perceived query latency (incl. query preparation)**: graph is FASTER at pool scale (10.2ms vs 14.8ms mean), because spaCy noun-chunk parsing (~8ms) is cheaper than neural query encoding (~14.5ms) on CPU. This inversion is real but hardware-dependent — on a GPU query-encoding host, dense query prep would shrink.
3. **Memory**: the graph structure is SMALLER than the dense matrix for the same pool (0.49x) — passage-NP bipartite graphs are sparse.
4. The defensible claim: **latency-parity-or-better at pool scale plus the correction-economics structural win**, not universal speed supremacy.
5. Contention sensitivity: an earlier run under CPU contention (co-running embedding jobs) distorted dense query-inclusive latency to 967ms mean — implementation/contention sensitivity is real and disclosed. v1 naive pure-Python PPR implementation measured 895ms mean — the scipy CSR implementation is ~360x faster; implementation choice dominates algorithm choice at this scale.

Custody: inputs are the frozen benchmark corpus + dev queries; see SHA256SUMS in repo evidence.

## Addendum: depth-1000 controlled scale (internal timing notes, not independently reproducible)

The controlled union-PPR experiment reportedly uses depth-1000 per-query pools (~11,178 nodes mean). The timing rows and raw measurements for this addendum are not committed, so the figures below are internal timing notes rather than reproducible public benchmark evidence:

| component | mean | p95 |
|---|---|---|
| pool graph construction (pure Python) | 59.5ms | 78.5ms |
| PPR core scipy CSR damping 0.5 | 47.7ms | 68.8ms |
| implied query-time total incl. spaCy parse (~8ms) + query embedding (~10-15ms CPU) | ~125-130ms | — |

Honest framing: at depth-1000 pool scale the pilot architecture is reported as ~8x slower query-time than dense retrieval (~15ms incl. encoding) — BUT this comparison is architecture-dependent, not fundamental. The pilot rebuilds a pool-local graph per query; a production architecture would precompute one corpus-global graph offline (HippoRAG-style) with query-time PPR only, trading the 60ms construction for index-time cost. Dense retrieval equally depends on precomputed ANN indexes. The honest claim is therefore: the reported pool-local proof-of-concept cost is ~130ms/query on CPU pending custody restoration; production viability depends on corpus-global graph construction whose validated scale ceiling remains the disclosed open risk (published graph-RAG validated at 6-12k passages only). Index-time phrase embedding (bge-small) is offline and amortized; query-time seeding needs only the query embedding + parse.
