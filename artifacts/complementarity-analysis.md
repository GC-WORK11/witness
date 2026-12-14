# Complementarity analysis — does lexical-PPR solve queries dense cannot? (full cohort)

Per-query perfect-ndcg@10 matrix, lexonly-PPR a0.75 vs dense-only vector RAG, 5,447 dev queries:

| outcome | queries | share |
|---|---|---|
| both perfect | 1303 | 23.9% |
| perfect ONLY with lexonly-PPR | **560** | **10.3%** |
| perfect ONLY with dense | 234 | 4.3% |
| neither perfect | 3350 | 61.5% |

- The graph mechanism uniquely solves 2.4x as many queries as it uniquely loses (560 vs 234) — the win is genuine capability expansion, not score shuffling on shared successes.
- Oracle per-query routing (pick the better system per query) mean ndcg 0.7829 vs lexonly-alone 0.7659 — only +1.7 points of routing headroom remains, i.e. the fused system already captures most of the complementarity internally; a routing architecture would add little.
- 61.5% of queries are imperfect under both first-stage systems — the headroom the CE cascade harvests.
