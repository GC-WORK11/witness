# Graph-v2 Implementation Spec — NP nodes + synonymy KNN + specificity-weighted PPR
2026-12-14. Implement-ready. No LLM anywhere. Sources cited per design choice; ablation gaps marked honestly.

## 1. Exact construction math

### 1.1 Node extraction (offline, per passage p in corpus P)
- Run noun-chunk extraction (spaCy `en_core_web_sm` noun_chunks, or FLAIR/flair NLP — spaCy is 10-50k tokens/s/CPU core, cheaper). For each chunk c: normalize `norm(c) = lowercase, strip, collapse whitespace, strip leading determiners (the/a/an)`.
- Node set N = unique normalized noun phrases across corpus. Node types: phrase nodes (prefix ent-) + passage nodes (prefix psg-), matching HippoRAG v2 bipartite structure.
- Frequency table df(n) = number of passages containing node n — needed for specificity.
- Design note vs HippoRAG: they use LLM OpenIE triples (subject/object entities + relation edges weighted by co-occurrence count). LLM-free substitute: treat co-occurrence within the same passage as the implicit relation — i.e., skip typed triples entirely. UNTESTED VARIANT — no published ablation exists for triple-free HippoRAG; REBEL ablation (see §4) is the closest evidence and suggests extraction quality matters but small models suffice.

### 1.2 Edges
- **Context edges** (passage↔phrase): edge (p, n) iff n extracted from p, weight 1.0. Undirected. [HippoRAG v2, ICML 2025]
- **Synonymy edges** (phrase↔phrase): embed every n ∈ N with dense encoder M; edge (n,m) iff cos(M(n),M(m)) ≥ τ = 0.8, weight = cosine. Undirected. KNN-capped (their topk=2047 effectively uncapped at their scale; at our scale cap k=50 per node for density control — UNTESTED deviation, see §4).
- **NO relation/fact edges in v1 of graph-v2** (triple-free variant). Optional v2.1: REBEL triples add fact edges weight = co-occurrence count.

### 1.3 Query-time math (exact)
1. Embed query q with M. Score against phrase-node embeddings: sim(q,n) = cosine. Take top-k_q = 20 nodes by similarity, discard sim < 0.3 (HippoRAG uses LLM-NER+linking or query-to-triple; embedding-direct is the LLM-free substitute — closest published variant: HippoRAG v1 ablation of direct linking exists in repo experiments but numbers not in paper — GAP, marked).
2. Personalization vector r over nodes: r(n) = sim(q,n) · spec(n) for seeded nodes, 0 else, where **spec(n) = 1/df(n)** (HippoRAG exact: specificity of node i is 1/|P_i|, multiplies reset probability — NeurIPS 2024 §2.3).
3. Normalize r to sum 1. Run PPR: iterate x ← d·r + (1−d)·A_normᵀ x with **damping d = 0.5** (their exact tuned value, tuned on 100 MuSiQue train examples — NOT test), A_norm row-normalized adjacency including passage nodes, until ‖Δx‖₁ < 1e-6 or 100 iters.
4. Passage ranking score: s(p) = x(psg-p) (v2 method: direct PPR mass on passage node). Fuse with dense: convex α·norm(dense) + (1−α)·norm(ppr) per TOIS-2023 evidence, α tuned on train only.

## 2. Complexity analysis — brutally honest at 5.2M-passage scale

**CRITICAL SCALE FACT: every published graph-RAG result (HippoRAG, HippoRAG2, GFM-RAG, G-reasoner) uses corpora of 6k-12k passages. HotpotQA full corpus is 5.23M passages — 500-900× beyond any published system. Nothing in the literature validates this scale. Numbers below are extrapolation, not evidence.**

| Stage | 10k-passage scale (published) | 5.2M-passage scale (full HotpotQA) |
|---|---|---|
| NP extraction | ~100k NPs, minutes CPU | ~30-60M raw NP mentions, ~10-25M unique nodes; spaCy: 5.2M passages × 290 chars ≈ 1.5GB text, ~4-8 CPU-hours parallelizable |
| Node embeddings | negligible | 15M nodes × 384d fp16 = 11.5GB — fits GPU barely; fp32/768d = 69GB does NOT. Requires small embedder (bge-small/minilm 384d) or PQ quantization |
| Synonymy KNN | brute force trivial | brute-force O(N²) impossible (15M² = 2×10¹⁴ pairs); FAISS HNSW build ~2-4 GPU-hours, index ~15-25GB RAM. Threshold τ=0.8 edge count uncontrollable a priori — HippoRAG MuSiQue had 1.13M synonym edges per 85k nodes (~13/node); at 15M nodes expect 100-200M edges, 1.6-3.2GB CSR — feasible but at the edge |
| PPR per query | milliseconds | power iteration over 200M-edge graph: ~0.5-2s/query CPU per iteration × 20-50 iters = 10-100s/query — UNACCEPTABLE for 7.4k queries (20-200 GPU-hours equivalent). Mitigation required: ego-graph extraction (expand 2 hops from top-k seeds only — cuts to ~10-50k nodes/query, ~10-100ms) — UNTESTED approximation, no published ablation |
| Memory total | <1GB | 40-80GB graph + embeddings — exceeds box RAM without mmap/quantization |

**Honest conclusion: full-corpus graph-v2 requires engineering the literature never validates (ANN-built graphs, ego-graph PPR, quantized embeddings). Defensible path: pool-scoped graphs — build the graph over the union of top-1000 dense candidates per query batch or per-query-pool subgraphs, NOT the full corpus. This matches our frozen evaluation setting exactly (1000-doc pools) and keeps every component at published-validated scale.**

## 3. Ablation evidence per design choice — what exists and what doesn't

| Choice | Evidence — VERIFIED against primary source (arxiv 2405.14831v3 full text, exact avg R@2/R@5 over MuSiQue+2Wiki+HotpotQA) | Source |
|---|---|---|
| HippoRAG full system | 57.4 / 72.9 avg | arxiv 2405.14831v3 |
| **PPR itself is the biggest component**: nodes-only retrieval (no PPR) 50.7/56.2, nodes+neighbors 42.2/59.2 — PPR adds +16.7 avg R@5 over best alternative | CRITICAL: graph propagation matters more than any edge type | same |
| w/o Node Specificity | 54.7/70.9 (−2.0 avg R@5); per-dataset R@5 cost mostly HotpotQA 77.7→73.7 (−4.0), MuSiQue −1.7, 2Wiki −0.3 | same |
| w/o Synonymy Edges | 56.2/70.5 (−2.4 avg R@5); biggest on 2Wiki 89.1→85.6 (−3.5), HotpotQA −2.0, MuSiQue −1.7 | same |
| LLM OpenIE → REBEL (400M) | 46.2/58.4 (−14.5 avg R@5) — extraction quality is the single most expensive input; Llama-3.1-8B 54.4/67.8 (−5.1); Llama-3.1-70B 57.1/72.5 (−0.4, parity with GPT-3.5) | same |
| τ=0.8, damping=0.5 | tuned on 100 MuSiQue TRAIN examples only — clean protocol, reusable | NeurIPS 2024 proceedings PDF |
| Passage nodes in graph (v2) | v2 paper motivation: fixes simple-factual regression of v1 vs dense; exact isolated ablation not separately tabulated publicly — partial gap | arxiv 2502.14802 |
| Triple-free variant (our plan) | **NO published evidence — we would be the first ablation** | — |
| Ego-graph PPR approximation | NO published evidence | — |
| Query-dependent edge weights untrained | NO published evidence (GFM-RAG gets it via training) | — |

## 4. Implementation plan (zero-spend, HydraDB-compatible)
1. Pool-scoped graph construction per frozen evaluation batch: nodes from pool passages only (~1000/query ∪ across 5447 queries ≈ 500k-2M unique passages — still large; alternative per-query mini-graphs of 1000 passages each, embarrassingly parallel).
2. spaCy NP extraction + normalization; df table; embeddings via bge-small-en-v1.5 (free, 384d).
3. FAISS HNSW synonymy KNN k=50, threshold 0.8.
4. PPR damping 0.5, specificity-weighted seeding, top-20 seed nodes.
5. Convex fusion with dense per TOIS 2023; α tuned on train split only, frozen before dev eval.
6. CE rerank downstream (already proven pipeline).
