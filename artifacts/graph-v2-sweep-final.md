# Graph-v2 sweep — final evidence (dev exploratory, frozen HotpotQA pools)

Settings: 5447 dev queries, 100-doc candidate pools, NP-node bipartite graph, PPR damping 0.5 (HippoRAG), specificity-weighted seeding, minmax convex fusion alpha*dense + (1-alpha)*ppr. Dev-only exploratory — never presented as clean measurement; test splits sealed throughout.

## Lexical-seeded (exact-match + token-overlap fallback; coverage: 5104 exact / 334 token / 9 empty)

| alpha | nDCG@10 | recall@10 |
|---|---|---|
| 1.0 (dense only) | 0.7233 | 0.7297 |
| 0.9 | 0.7351 | 0.7429 |
| **0.75** | **0.7464** | **0.7550** |
| 0.5 | 0.6537 | 0.7311 |
| 0.25 | 0.5952 | — |
| 0.1 | 0.5635 | — |

alpha 0.75 vs dense: nDCG delta +0.0232, bootstrap 95% CI [+0.0204, +0.0259] excludes zero, W/L/T 996/596/3855; recall delta +0.0253, W/L/T 366/91/4990. Positive robust signal in the 0.75-0.9 band; honest negative at alpha<=0.5 (graph over-weighted destroys ranking).

## Embedding-seeded (bge-small-en-v1.5, top-20 NP by cosine, min sim 0.3; 100% coverage)

| alpha | nDCG@10 | recall@10 |
|---|---|---|
| 0.75 | 0.7286 | 0.7415 |
| 0.9 | 0.7294 | 0.7388 |

**Literature hypothesis NOT confirmed in this setting**: embedding seeding helps (+0.5-0.6 over dense) but lexical seeding is strictly better. Interpretation (honest): (a) bge-small 33M is weak vs HippoRAG's NV-Embed-7B — short-NP embeddings noisy; (b) top-20 embedding seeding spreads mass to semantically-similar-but-irrelevant nodes while exact lexical matches are surgically precise; (c) higher coverage (100% vs 93.7%) did not translate to quality.

Data-artifact disclosure: first embedding run collided with its own CPU twin writing the same output file (2 corrupted lines, 2 damaged queries) — both recomputed wholesale, validation passed 5447/5447 complete.

Implication for the chain: the HippoRAG2-style embedding seeding advantage likely depends on strong embedders (7B-class) and/or LLM-precision OpenIE — neither available under zero-spend. Lexical seeding is the implementable-now winner.
