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

## Qualitative win/loss taxonomy (full cohort, ndcg@10 extremes)

**Where lexonly-PPR wins big** — multi-constraint entity-intersection queries, where dense can't disambiguate rare entity combinations but exact lexical seeding + propagation can:
- +0.832 (0.00→0.83): "What was known as anti-Bolshevik lieutenant general and fought against the 36th Rifle Division in campaign?"
- +0.796 (0.20→1.00): "What internationally distinguished tropical diseases … expert found a way t…"
- +0.790 (0.00→0.79): "What member of the Big 12 Conference … had an American college wrestling…"

**Where it loses** — enumeration, comparison, and yes/no-type queries where the answer needs semantic type reasoning rather than entity bridging; propagation toward the named entity demotes the answer-bearing document:
- −0.602 (0.81→0.20): "What poems were written by the English poet William Wordsworth?" (enumeration)
- −0.456 (1.00→0.54): "Are both Noel Gallagher's High Flying Birds and Morphine English rock bands?" (boolean comparison)
- −0.429 (1.00→0.57): "Which opera has more acts, Partenope or La sonnambula?" (comparison)

The loss taxonomy is clean and routable in principle — but no query-type routing is implemented or claimed; that would be overtuning-adjacent and is left out of the mechanism by design.
