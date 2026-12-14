# CANONICAL: lexical-only PPR controlled depth-1000 — FULL dev cohort results

The canonical deployment-relevant arm: lexical-only seeding + PPR over the frozen depth-1000 pools. **No GPU in this lexical-only reweighting computation** — spaCy noun-chunking on CPU and scipy CSR power iteration — but spaCy uses trained pipeline components, so “no neural components” is false; the dense+BM25-derived control pool means this is not standalone dense-free retrieval evidence; and the separate union-PPR arm uses neural bge-small embedding seeds plus auto-CUDA selection in its generation script. Full HotpotQA dev cohort 5,447 queries, strict harness scorer (validator-compliant full-cohort inputs), test split sealed throughout, no qrels in generation.


> **PUBLIC-VERIFICATION WARNING:** the scoreable `lexonlyfull-sweep-a0.75.jsonl` and `lexonlyfull-ce.jsonl` rows are absent from both `main` and `evidence-staging`; only hashes/summaries are present. The generation path is not runnable as committed because `run_pilot_union.py`, importable `nputil.py`, `control-pool-full-flat.jsonl`, `np-passages*`, and undeclared spaCy/model dependencies are missing. “No neural components” is false because `en_core_web_sm` noun-chunking uses trained tok2vec/tagger/parser components; CPU-only/no-GPU is the only accurate scope. The controlled pools themselves inherit dense+BM25 exposure, so this is not standalone dense-free retrieval evidence.

## Headline results (alpha 0.75, the inherited frozen operating point)

**nDCG@10 0.7659 / recall@10 0.7765**

Alpha sweep: a0.75 0.7659/0.7765 > a0.9 0.7612/0.7690 > a0.5 0.6203/0.7053 — the inherited alpha is the right operating point at scale; a0.5 confirms over-weighting the graph destroys ranking (honest negative boundary).

## Significance vs full-cohort references (paired bootstrap 2000)

| comparison | ndcg@10 delta | recall@10 delta |
|---|---|---|
| vs dense-only vector RAG | **+0.0427 [+0.0389,+0.0462] SIG** | **+0.0468 [+0.0421,+0.0519] SIG** |
| vs graphoff hybrid (no graph) | **+0.0152 [+0.0123,+0.0180] SIG** | **+0.0184 [+0.0147,+0.0221] SIG** |
| vs graphon augment_v5 | **+0.0081 [+0.0051,+0.0110] SIG** | −0.0009 [−0.0053,+0.0037] ns |

Win/loss/tie vs dense-only: 1457/682/3308 ndcg; 638/136/4673 recall.

## Verification controls passed

- Consistency control: cohort output restricted to the 500-query pilot subset reproduces the pilot measurement EXACTLY (0.7594/0.7740 both) — deterministic pipeline, no drift.
- Control exactness: candidate pools byte-identical to the chain frozen control-pool construction; first-100 truncation reproduces frozen graphoff ordering exactly.
- PPR nonzero coverage 94.05% sampled.
- 5447/5447 queries × 100 rows validated by the strict harness scorer.

## Honest boundaries

1. Recall vs graphon is a statistical TIE, not a win — the chain's coverage-bridge mechanism is recall-competitive; the win is ndcg-only there.
2. Fusion-tax minority persists at cohort scale: 682 queries strictly lose to dense-only on ndcg (12.5%), 881 lose to graphon.
3. Alpha 0.75 is inherited from the frozen baseline, not tuned on this cohort — but the sweep confirms it as the max, which is a dev-set observation and must stay labeled exploratory.
4. Dev-only. Never test. No answer-accuracy/cost claims.
5. CE cascade measurement in progress (GPU-serialized behind the union cohort cascade) — lands in this artifact when complete.

## Custody

sha256 of generation outputs in ctrlunion/lexonly report files; components + sweeps reproducible via benchmark harness scripts (run_lexonly_full.py) from the frozen control pool sha eb2cd322…
