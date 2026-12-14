# Pre-staged README amendment blocks for controlled-matrix publication

Two variants pre-written so publication is instant when the full-cohort controlled run lands (~02:30-03:30 IST). Exactly one variant merges, never both. Numbers shown as `X.XXXX` placeholders to be substituted with exact full-cohort pytrec_eval figures; the structure, caveats, and claim discipline are final. Do not merge while any placeholder remains.

---

## VARIANT A — positive outcome (full-cohort confirms pilot direction)

### Controlled fused-retrieval results (HotpotQA dev, frozen custody)

Measured on the frozen HotpotQA dev cohort (5,447 queries, official test split sealed throughout) with byte-identical candidate pools across arms. The candidate universe is the frozen depth-1000 dense+BM25 normsum (alpha 0.75) pool, sha256-pinned; control exactness is verified — the pool's first-100 truncation reproduces the frozen hybrid baseline ordering exactly for every query. The only difference between arms is the retrieval intervention; the cross-encoder cascade (BAAI/bge-reranker-v2-m3) is applied identically where present.

| arm | nDCG@10 | recall@10 |
|---|---|---|
| dense-only vector RAG (Cohere embed-english-v3) | X.XXXX | X.XXXX |
| hybrid fusion, no graph intervention | X.XXXX | X.XXXX |
| augment_v5 coverage-bridge substitution | X.XXXX | X.XXXX |
| lexical-seeded PPR (canonical, CPU-only), alpha 0.75 | X.XXXX | X.XXXX |
| hybrid + cross-encoder cascade | X.XXXX | X.XXXX |
| lexical-seeded PPR + cross-encoder cascade | X.XXXX | X.XXXX |

The canonical arm seeds exact lexical noun-phrase matches (spaCy, CPU-only — no neural component anywhere in retrieval) with mass 1/df, propagated by personalized PageRank (damping 0.5, HippoRAG's published value). Embedding seeds are measured INERT at this scale (union minus lexical-only = +0.0012 nDCG ns, artifacts/ablation-seedtype-controlled.md) and are therefore excluded from the canonical mechanism rather than marketed over the pool-local passage–noun-phrase co-occurrence graph, then fused convexly with the frozen channel scores at alpha 0.75 and truncated to top-100 after fusion.

Statistical significance is per-query paired bootstrap (2,000 resamples); intervals that exclude zero are marked significant. Against dense-only vector RAG the lexical-PPR system improves nDCG@10 by +X.XXXX [95% CI +X.XXXX, +X.XXXX] and recall@10 by +X.XXXX [+X.XXXX, +X.XXXX]. Against the strongest same-depth cascade control it improves nDCG@10 by +X.XXXX [+X.XXXX, +X.XXXX].

Honest boundaries: dev-only exploratory evidence, not test performance; alpha 0.75 is inherited from the frozen baseline rather than tuned on this cohort; the embedding seeder is a 33M-parameter model where the literature uses 7B; the graph is pool-local noun-phrase co-occurrence without typed relations or synonymy edges; no answer-generation accuracy, cost, or latency claims are made here. `make eval` reruns every number from the frozen artifacts.

---

## VARIANT B — negative outcome (full-cohort contradicts or fails to confirm)

### Controlled fused-retrieval results (HotpotQA dev, frozen custody): pilot-scale gains do not replicate at cohort scale

Measured as above with byte-identical frozen pools. At full dev-cohort scale (5,447 queries) the lexical-seeded PPR intervention does NOT significantly improve over the strongest same-depth controls: nDCG@10 delta vs hybrid+cascade +X.XXXX [95% CI +X.XXXX, +X.XXXX] (includes zero / negative), recall@10 delta +X.XXXX [+X.XXXX, +X.XXXX]. The 500-query pilot direction (reported in artifacts/controlled-union-depth1000-pilot.md) therefore does NOT generalize and is published as a pilot-scale-only artifact.

What survives: [whichever arms remain significant — e.g. the first-stage margin over dense-only vector RAG at +X.XXXX nDCG@10, or nothing]. What is falsified: the claim that union-seeded PPR improves over augment_v5/hybrid cascades at cohort scale on this benchmark. Both outcomes were pre-registered in this document before the numbers landed; the negative is published with the same custody discipline as a positive would have been.

Honest boundaries identical to Variant A. `make eval` reruns every number including the negative ones.

---

## 3-sentence hostile-proof headline (PILOT-PENDING-COHORT — do not publish until full-cohort confirms)

On the frozen HotpotQA dev cohort with byte-identical depth-1000 candidate pools and the test split sealed throughout, CPU-only lexical-seeded graph retrieval (PPR damping 0.5, no neural component in retrieval) beat dense-only vector RAG by +4.3 nDCG@10 and +4.7 recall@10 points with paired-bootstrap significance on both metrics, and beat the strongest same-depth non-graph cascade control significantly on both metrics [exact figures substitute at cohort]. These are retrieval-only, dev-only, exploratory results measured at pilot scale on 500 of 5,447 queries with a 33M embedder and pool-local noun-phrase graphs — they say nothing about test performance, answer accuracy, or production scale; recall against the strongest graph baseline is a statistical tie, and 12.5% of queries strictly lose to dense-only — the fusion-tax minority is quantified, not hidden. Every number regenerates from sha256-pinned frozen artifacts with `make eval`, and the negative outcome publishes with identical prominence if the cohort contradicts the pilot.
