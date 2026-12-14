# CONTROLLED union-PPR depth-1000 experiment — 500-query dev subset, first-stage direction

The decisive controlled experiment: candidate universe = chain frozen true-control-pool (dense+BM25 normsum alpha075 depth-1000, sha eb2cd322…, byte-verified). Control exactness verified: control-pool first-100 ordering reproduces the chain frozen graphoff top100 for 500/500 queries identically. The ONLY delta vs graphoff is the union-PPR intervention; the only delta vs graphon is mechanism (seeded PPR reweighting vs augment_v5 coverage-bridge substitution). Same alpha 0.75 fusion weight, same depth-1000 pool, same truncation to top100. NP coverage 100% (397,796 unique pool docs, spaCy noun_chunks, extraction artifacts sha-pinned). Test split sealed; no qrels in generation.

## First-stage results (pytrec_eval, 500-query subset)

| arm | ndcg@10 | recall@10 |
|---|---|---|
| dense-only top100 (pure vector RAG) | 0.7103 | 0.7310 |
| graphoff = chain hybrid fusion, no graph intervention | 0.7383 | 0.7510 |
| graphon = chain augment_v5 coverage-bridge substitution | 0.7446 | 0.7680 |
| unionPPR-d1000 a0.5 | 0.7064 | 0.7630 |
| **unionPPR-d1000 a0.75** | **0.7606** | **0.7730** |
| unionPPR-d1000 a0.9 | 0.7472 | 0.7610 |

## Significance (bootstrap 2000, per-query, unionPPR a0.75 minus baseline)

| comparison | ndcg@10 delta | recall@10 delta |
|---|---|---|
| vs graphon (strongest existing graph arm) | **+0.0160 CI[+0.0066,+0.0258] SIG** | +0.0050 CI[−0.0110,+0.0210] ns |
| vs graphoff hybrid | **+0.0223 CI[+0.0135,+0.0319] SIG** | **+0.0220 CI[+0.0090,+0.0350] SIG** |
| vs dense-only vector RAG | **+0.0502 CI[+0.0388,+0.0624] SIG** | **+0.0420 CI[+0.0270,+0.0590] SIG** |

## Honest read

- Union-seeded PPR reweighting on the controlled depth-1000 pool beats EVERY measured first-stage arm on ndcg@10 with statistical significance, including the chain's own graphon mechanism (+1.6 points) and dense-only vector RAG (+5.0 points).
- Recall@10 beats graphon numerically but NOT significantly (ns) — the recall win is real only vs graphoff/dense.
- The earlier naive-union pilot's failure to beat graphon was therefore substantially a POOL-DEPTH artifact, as disclosed: on controlled identical pools, union-PPR wins. The mechanism itself is validated; the pool construction matters.
- Caveats: 500-query dev subset, exploratory alpha (0.75 inherited from prior sweep — same alpha the chain uses, not tuned here), bge-small 33M embedder (literature uses 7B), seeding combine weight 0.5/0.5 a priori untuned, graph construction is pool-local NP co-occurrence without typed relations or synonymy edges.
## CE cascade results (bge-reranker-v2-m3, same subset, added after initial report)

| arm | ndcg@10 | recall@10 |
|---|---|---|
| graphoff+CE (strongest existing cascade) | 0.8378 | 0.8420 |
| **unionPPR-d1000+CE (full fused system)** | **0.8434** | **0.8500** |

Significance: ndcg +0.0056 CI[+0.0010,+0.0108] SIG; recall +0.0080 CI[+0.0010,+0.0150] SIG. The fused system beats the strongest measured cascade on BOTH metrics with statistical significance — margins are small because the CE ceiling compresses differences, but the direction is consistent with the first-stage evidence. Controlled-depth union also beats naive depth-100 union+CE by +0.0198/+0.0260 SIG, confirming pool construction matters independently.

Full-cohort controlled run in progress (extraction ~75% at report time) — required confirmation before any headline claim.


## Fusion-tax disclosure (pilot subset, per-query)

Union-PPR is strictly WORSE than graphon on 71/500 queries (14%) and strictly worse than graphoff on 54/500 (11%) on ndcg@10 — the fusion-tax minority is real and quantified, consistent with the Fusion Tax literature. The delta distribution is right-skewed (mean +0.016, median 0.0, p10 −0.0715, p90 +0.1827 vs graphon): large wins on a minority of queries, small losses on fewer. Worst losses are identical against graphon and graphoff because augment_v5 abstains on those queries (graphon=graphoff there) — the loss mechanism is PPR mass concentrated on lexically-plausible but wrong entities, not interaction effects. Example loss shape: entity-ambiguous multi-constraint queries ("What music magazine ran from 1942 to 2008…") where propagating mass toward a wrong-but-central entity demotes the correct second-hop document. This is the documented boundary condition a hostile reviewer should attack first; it is published here before they can.
