# Seed-type triangle, controlled depth-1000 pools, pilot-500 — COMPLETE

Final piece of the controlled seed ablation. All arms on byte-identical frozen depth-1000 candidate pools, same alpha 0.75, same truncation, same 500-query dev subset. Direct pytrec_eval on the subset (disclosed — strict validator requires full cohort).

| arm | ndcg@10 | recall@10 |
|---|---|---|
| dense-only | 0.7104 | 0.7310 |
| embedding-only seeds (bge-small top-20, sim/df) | 0.7374 | 0.7570 |
| **lexical-only seeds (exact NP match, 1/df)** | **0.7594** | 0.7740 |
| union 0.5/0.5 convex | 0.7606 | 0.7730 |

Findings:

1. Lexical-only dominates embedding-only by +0.022 ndcg at pilot scale. Embedding-only still beats dense-only (+0.027), so both seed types carry signal — but lexical carries most of it.
2. Union ≈ lexical-only at pilot power. At cohort power (5,447) the union advantage is small but real: +0.0026 ndcg [+0.0008,+0.0045] SIG / +0.0033 recall [+0.0007,+0.0060] SIG — the pilot-scale "inert embedding" observation was a statistical-power artifact (correction published in ablation-seedtype-controlled.md, original preserved).
3. Canonical mechanism stands as CPU-only lexical seeding: the +0.26-point cohort embedding gain does not justify the neural embedding dependency in the retrieval path for the canonical SDK default (fusion.py: lexical default, embedding optional-off — relayed to SDK lane). With a stronger embedder (literature uses 7B vs our 33M) the calculus may change; unmeasured, stated as inference.

Custody: embonly500-components.jsonl + embonly500-sweep-a0.75.jsonl in this repo custody; consistency control — lexonly pilot-500 subset extracted from the full-cohort run, exact deterministic reproduction.
