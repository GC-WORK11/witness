# Union-seeded fusion pilot — 500-query dev subset results

Method: lexical seed mass + embedding seed mass, each normalized to sum 1, combined 0.5/0.5 convex (a priori), single PPR damping 0.5 scipy CSR, dev subset = first 500 sorted qids of the frozen 5447 cohort. Test split sealed; no qrels in generation. Subset scoring via pytrec_eval directly (strict harness validator requires full cohort — disclosed).

## First-stage retrieval (no CE)

| arm | ndcg@10 | recall@10 |
|---|---|---|
| dense-only | 0.7103 | 0.7310 |
| emb-graph a0.75 | 0.7185 | 0.7410 |
| lexical-graph a0.75 | 0.7315 | 0.7540 |
| UNION-graph a0.5 | 0.7176 | 0.7590 |
| UNION-graph a0.75 | 0.7383 | 0.7610 |
| UNION-graph a0.9 | 0.7239 | 0.7410 |
| graphoff alpha075 hybrid (chain frozen) | 0.7383 | 0.7510 |
| graphon alpha075 depth1000 (chain frozen) | **0.7446** | **0.7680** |

## CE cascade (bge-reranker-v2-m3, same subset)

| arm | ndcg@10 | recall@10 |
|---|---|---|
| graphoff+CE | **0.8378** | **0.8420** |
| UNION+CE | 0.8236 | 0.8240 |

## Significance (bootstrap 2000, per-query)

- UNION a0.75 vs dense-only: ndcg +0.0280 CI[+0.0196,+0.0363] SIG; recall +0.0300 SIG
- UNION a0.75 vs emb-graph: ndcg +0.0198 SIG; recall +0.0200 SIG
- UNION a0.75 vs lexical-graph: ndcg +0.0068 CI[+0.0018,+0.0123] SIG; recall +0.0070 ns
- UNION+CE vs graphoff+CE: ndcg **−0.0142 CI[−0.0214,−0.0076] SIG LOSS**; recall **−0.0180 SIG LOSS**

## Honest verdict — the headline question answered

Does the fused union system beat EVERY measured arm? **NO at pilot scale.**

1. It beats dense-only and emb-graph significantly (first-stage).
2. It beats lexical-graph only modestly (ndcg SIG but small; recall ns).
3. It exactly TIES the chain's graphoff alpha075 hybrid on ndcg first-stage (0.7383 both).
4. It LOSES to the chain's graphon alpha075 depth-1000 first-stage (0.7446/0.7680 vs 0.7383/0.7610).
5. Post-CE it SIGNIFICANTLY loses to graphoff+CE (−0.0142 ndcg, −0.0180 recall, both SIG).

## Confound disclosure (material)

The chain's frozen arms are depth-1000 fusion constructions truncated to top-100; the pilot union arm uses dense top-100 pools only. Pool depth — not seeding — may drive part of the graphon/graphoff advantage. A perfectly controlled union experiment would rebuild union seeding inside the depth-1000 pool construction. Not yet done.

## What the pilot does establish

Union seeding is strictly better than either seed type alone at first stage (SIG vs emb, small-SIG vs lexical on ndcg) — complementarity confirmed, consistent with Han 2025's combined-retrieval finding. But "beats everything" is falsified at pilot scale; the strongest existing arm remains graphoff+CE cascade. Full-cohort union measurement is running overnight; if it contradicts the subset direction that will be published too.
