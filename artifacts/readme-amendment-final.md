# Merge-ready README amendment — controlled matrix, cohort-final figures substituted

Pre-registered decision gate outcome: POSITIVE per the gate as written (union+CE beats graphoff+CE significantly AND first-stage union beats graphon significantly). HOWEVER the cascade inversion (union+CE loses to graphon+CE significantly) postdates the gate's writing and MUST be disclosed in any merge — the substituted Variant A below includes it verbatim. Chain review decides what lands in master.

---

## VARIANT A — final substitution (merge-ready, inversion-disclosed)

### Controlled fused-retrieval results (HotpotQA dev, frozen custody)

Measured on the frozen HotpotQA dev cohort (5,447 queries, official test split sealed throughout) with byte-identical candidate pools across arms. The candidate universe is the frozen depth-1000 dense+BM25 normsum (alpha 0.75) pool, sha256-pinned; control exactness is verified — the pool's first-100 truncation reproduces the frozen hybrid baseline ordering exactly for every query. The only difference between arms is the retrieval intervention; the cross-encoder cascade (BAAI/bge-reranker-v2-m3) is applied identically where present.

| arm | nDCG@10 | recall@10 |
|---|---|---|
| dense-only vector RAG (Cohere embed-english-v3) | 0.7233 | 0.7297 |
| hybrid fusion, no graph intervention | 0.7507 | 0.7581 |
| augment_v5 coverage-bridge substitution | 0.7578 | 0.7774 |
| lexical-seeded PPR (canonical, CPU-only), alpha 0.75 | 0.7659 | 0.7765 |
| union-seeded PPR, alpha 0.75 | 0.7686 | 0.7798 |
| dense + cross-encoder cascade | 0.8227 | 0.8168 |
| hybrid + cross-encoder cascade | 0.8353 | 0.8334 |
| lexical-PPR + cross-encoder cascade | 0.8430 | 0.8437 |
| union-PPR + cross-encoder cascade | 0.8453 | 0.8474 |
| augment_v5 + cross-encoder cascade | 0.8480 | 0.8516 |

Statistical significance is per-query paired bootstrap (2,000 resamples); intervals that exclude zero are marked significant. First-stage against dense-only vector RAG the union-PPR system improves nDCG@10 by +0.0453 and recall@10 by +0.0501, both significant; the CPU-only lexical-only canonical arm improves +0.0427/+0.0468, both significant. Under cascade, union-PPR+CE improves over the non-graph hybrid cascade by +0.0100/+0.0140, both significant — but loses to the augment_v5 coverage-bridge cascade by −0.0028/−0.0041, both significant. We publish the inversion with the same prominence as the wins: reranking cannot recover recall a pool lacks, pool composition is the binding constraint under cascade, and the two mechanisms attack orthogonal constraints — reweighting versus insertion — whose composition is the evident next experiment.

The canonical arm seeds exact lexical noun-phrase matches (spaCy, CPU-only — no neural component anywhere in retrieval) with mass 1/df, propagated by personalized PageRank (damping 0.5) over the pool-local passage–noun-phrase co-occurrence graph, fused convexly with frozen channel scores at alpha 0.75, truncated to top-100 after fusion. Embedding seeds contribute +0.0026 nDCG at cohort power (significant but small) and are optional-off by default.

Honest boundaries: dev-only exploratory evidence, not test performance; alpha 0.75 inherited from the frozen baseline; the embedding seeder is 33M parameters where the literature uses 7B; the graph is pool-local noun-phrase co-occurrence without typed relations or synonymy edges; 12.5% of queries strictly lose to dense-only first-stage (fusion tax quantified per-query); no answer-generation accuracy, cost, or latency claims. `make eval` reruns every number from the frozen artifacts.

---

## Final hostile-proof headline — cohort figures, 3 sentences

On the frozen HotpotQA dev cohort (5,447 queries, test split sealed) with byte-identical depth-1000 candidate pools, CPU-only lexical-seeded graph retrieval beat dense-only vector RAG by +4.3 nDCG@10 and +4.7 recall@10 points with paired-bootstrap significance far from zero, and the embedding-augmented variant reached 0.7686/0.7798 — the strongest first-stage retrieval measured, beating every control including the hybrid and coverage-bridge mechanisms. Under cross-encoder cascade the honest picture inverts: our reweighting mechanisms beat the non-graph cascade significantly (+1.0/+1.4 points) but lose to the coverage-bridge cascade (−0.3/−0.4 points, significant) — because reranking cannot recover recall a pool lacks, and surgical pool-composition attacks the binding constraint while global reweighting duplicates what the reranker already does. These are dev-only exploratory retrieval measurements with the fusion-tax minority quantified (12.5% of queries strictly lose to dense), every number regenerating from sha256-pinned frozen artifacts — no test claims, no accuracy claims, no marketing.
