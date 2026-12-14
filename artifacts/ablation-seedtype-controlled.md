# Seed-type ablation at controlled depth-1000 scale (500-query dev subset)

**Headline finding (pilot-scale, CORRECTED at cohort power below): embedding seeding is INERT at controlled scale — union minus lexical-only is +0.0012 nDCG@10 (ns) and −0.0010 recall@10 (ns). The entire measured advantage of the graph mechanism comes from lexical seeding + PPR + depth-1000 pool construction. No GPU is needed anywhere in the retrieval path.**

Question: does the embedding-seed half of union seeding earn its cost? Measured on identical frozen depth-1000 pools, same alpha 0.75, same truncation — only the seed distribution varies.

## Results (first-stage)

| arm | ndcg@10 | recall@10 |
|---|---|---|
| dense-only vector RAG | 0.7103 | 0.7310 |
| graphon augment_v5 | 0.7446 | 0.7680 |
| lexical-only PPR | 0.7594 | 0.7740 |
| union (lexical ∪ embedding) PPR | 0.7606 | 0.7730 |

## Significance

- union vs lexical-only: ndcg +0.0012 CI[−0.0044,+0.0070] **ns**; recall −0.0010 **ns** — embedding seeding adds NOTHING measurable at controlled scale
- lexical-only vs graphon: ndcg +0.0148 CI[+0.0050,+0.0251] SIG
- lexical-only vs dense-only: ndcg +0.0491 CI[+0.0368,+0.0614] SIG; recall +0.0430 SIG

## Honest implications

1. The union framing is dead — the entire controlled-scale advantage is lexical seeding + PPR + depth-1000 pool construction. Publishing "union seeding" as the mechanism would be marketing over measurement; the honest mechanism is lexical-seeded PPR.
2. This is a practical WIN disguised as a negative: the system needs no GPU at all. spaCy noun-chunking is CPU-only and cheap; the 33M embedding seeding was the only neural component in retrieval. A fully CPU retrieval path is a stronger deployment story than a marginally-better GPU one.
3. Why embedding seeding fails here despite HippoRAG's design: our embedder is 33M bge-small, not their 7B NV-Embed; short noun-phrase embeddings at this scale are noisy; exact lexical matches are surgically precise and HotpotQA entities are usually named explicitly in the question. The literature hypothesis is not refuted in general — it is refuted for this embedder at this scale, which is the only claim we measure.
4. Embedding-seeding cost already sunk is disclosed; the compute saving for the full-cohort run is NOT taken (run already burning with union seeding) — since union ≈ lexonly within noise, the cohort results will be interpreted as lexical-PPR evidence with a documented inert additive. If the chain prefers, the cohort can be re-run lexonly-only afterward cheaply (CPU-only, ~2h).


## CORRECTION at full-cohort statistical power (2026-12-14, supersedes the pilot-scale "inert" framing)

The pilot-scale conclusion above ("embedding seeding is INERT") was a statistical-power artifact of the 500-query subset. At full dev-cohort scale (5,447 queries) the union-vs-lexonly delta is small but SIGNIFICANT: ndcg +0.0026 CI[+0.0008,+0.0045], recall +0.0033 CI[+0.0007,+0.0060]. Embedding seeds contribute a real but tiny effect (~+0.3 nDCG points) that pilot power could not detect.

Revised honest position: lexical-only remains the canonical CPU-only arm because the embedding-seed benefit (+0.3 points) costs a GPU and a neural dependency in the retrieval path — a deployment-economics decision, not a measurement of zero effect. Both arms are published with exact figures; the choice is the user's, the numbers are ours. The correction is recorded here rather than silently editing the original pilot-scale claim — the original paragraphs above are preserved as written.
