# Controlled Matrix — Final Analysis (HotpotQA dev, frozen candidates, bge-reranker-v2-m3)
2026-12-14. Every number pytrec_eval, same qrels, same scorer, dev split 5,447 queries. Dev informed design iteration — mechanism demonstration, not clean generalization.

## The matrix

| arm | first-stage only nDCG@10 / recall@10 | + CE re-rank nDCG@10 / recall@10 | CE delta |
|---|---|---|---|
| dense-only (vector RAG) | 72.33 / 72.97 | 82.27 / 81.68 | +9.94 / +8.71 |
| graphoff hybrid (α0.75 fusion, NO graph) | 75.07 / 75.81 | **83.53 / 83.34** | +8.46 / +7.53 |
| graph-on (α0.75 + graph) | 75.78 / 77.74 | 84.81 / 85.16 | +9.03 / +7.42 |
| union pool | — | 84.93 / 85.37 | — |

## THE decisive controlled decomposition (CE-cascade margins, all else held equal)

| step | nDCG@10 delta | recall@10 delta | what it isolates |
|---|---|---|---|
| dense-only → graphoff hybrid (under CE) | 83.53−82.27 = **+1.26** | 83.34−81.68 = **+1.66** | hybrid lexical+dense fusion, NO graph |
| graphoff → graphon (under CE) | 84.81−83.53 = **+1.28** | 85.16−83.34 = **+1.82** | **graph propagation alone — the isolated graph contribution** |
| dense-only → graphon total (under CE) | +2.54 | +3.48 | full pipeline |

**Honest headline: under the strongest cascade, half the margin over dense+CE is non-graph hybrid fusion (+1.26) and half is graph propagation (+1.28 nDCG / +1.82 recall). The graph contribution is real but NOT the whole story — any claim attributing the full +2.54 to graph structure is falsified by this control.** Without CE (first-stage only): graphon−graphoff = 75.78−75.07 = +0.71 nDCG — graph propagation contributes MORE under CE cascade (+1.28) than bare (+0.71), consistent with pool-quality decomposition: the graph surfaces gold the CE then orders.

## What each comparison isolates

1. **dense+CE vs dense-only**: pure cross-encoder effect on vector RAG (+9.94 nDCG). The largest single documented lever in modern retrieval literature, reproduced on our frozen candidates.
2. **graphon+CE vs dense+CE (+2.54 nDCG / +3.48 recall)**: graph contribution WITH the neural upgrade held equal — the answer to "does graph structure still matter once you use a strong re-ranker?" YES on dev.
3. **graphoff+CE vs dense+CE**: what hybrid lexical+dense fusion contributes under CE — controls for the non-graph part of the alpha075 arm. KEY CONTROL: if graphoff+CE ≈ graphon+CE, the graph adds nothing beyond hybrid fusion under cascade; if graphon+CE > graphoff+CE, graph propagation is the isolated cause.
4. **graphon+CE vs graphoff+CE**: THE decisive controlled number — same depth, same candidates depth-1000, same fusion weights, same CE, only difference is graph propagation.
5. **union vs both**: pool diversity ceiling — measures whether the two pipelines find disjoint gold.

## Pool ceiling decomposition (from ceiling_analysis)
| pool | gold recall@100 ceiling | CE recall@10 extracted | extraction efficiency |
|---|---|---|---|
| dense | 83.22% | 81.68 | 98.1% |
| graph-on | 86.93% | 85.16 | 98.0% |
| union | 87.29% | 85.37 | 97.8% |

The CE ordering is near-optimal for every pool — margins come substantially from POOL QUALITY (what graph structure surfaces at all), not from ordering. The graph's contribution is candidate generation; the CE's contribution is ranking.

## Honest caveats
- Dev split informed design iteration (selection contamination disclosed in README).
- graphoff+CE row filled post-burn; this document updated in place.
- Union-pool margin arithmetic (+12.6/+12.4 over dense-only) applies to union arm; graphon arm's own total margin is +12.48/+12.19 — presentation corrected per verification finding.
