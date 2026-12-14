# Cross-encoder re-rank cascade — reproduction

Frozen evidence, HotpotQA dev (5,447 queries), corpus 5,233,329 paragraphs.
Candidates: the published frozen top-100 pools in
`benchmark/evidence/hotpotqa-frozen-rankings-v1/` — dense-only (cohere
embed-english-v3) and graph-on (alpha 0.75, depth 1000). No new text, no new
candidates: the cross-encoder only re-orders existing frozen candidates.

## Results (nDCG@10 / recall@10, pytrec_eval, same qrels, same scorer)

| arm | nDCG@10 | recall@10 |
|---|---|---|
| vector RAG dense-only | 0.7233 | 0.7297 |
| graph-on, no re-rank | 0.7578 | 0.7774 |
| dense + CE re-rank | 0.8227 | 0.8168 |
| graph-on + CE re-rank | 0.8481 | 0.8516 |
| union-pool + CE re-rank | 0.8493 | 0.8537 |

Reading: the graph signal survives the strongest non-graph pipeline. Adding a
cross-encoder re-ranker to dense-only retrieval is the single largest
documented lever in the literature, and graph-armed retrieval still beats that
cascade by +2.5 nDCG@10 / +3.5 recall@10. Total margin over vector RAG
dense-only: +12.5 nDCG@10 / +12.2 recall@10 for the graph-only cascade; +12.6 / +12.4 for the union-pool arm (numbers as printed, not rounded).

## Ceiling decomposition — where the margin actually comes from

The frozen top-100 pools themselves were measured against gold (script:
`ceiling_analysis.py`):

| pool | gold recall@100 ceiling |
|---|---|
| dense | 83.22% |
| graph-on | 86.93% |
| union | 87.29% |

Read against the recall@10 results: dense+CE extracts 81.68/83.22 = 98.1% of
what its pool even contains; graph+CE extracts 85.16/86.93 = 98.0%. The
cross-encoder ordering is near-optimal for BOTH pools — the cascade margin
comes substantially from the graph structure surfacing gold passages that
dense retrieval never puts in the pool at all (+3.7 points of ceiling). This
is the honest contribution decomposition: pool quality is the graph's
contribution, ordering is the re-ranker's, and both are required for the
headline number.

## Rerun every number

Requirements: one NVIDIA GPU with >=4 GB free (T4 used; fp16, batch 32,
maxlen 512, ~110 pairs/s). The current public regeneration script is CUDA-only;
CPU is not supported as written. Network access to huggingface.co once, to fetch
`BAAI/bge-reranker-v2-m3` (~2.2 GB).

Inputs: the standard pinned acquisition (`acquire_hotpotqa_inputs.py`, see
HOTPOTQA_REPRODUCE.md) fetches the corpus parquet shards and
`queries/dev.parquet` into `benchmark/benchmark-out/hotpotqa/`. Then build
the lowered corpus pickle (the documented canonical transform —
`title.lower() + " " + text.lower()`, keyed by row id as string):

```
python benchmark/hotpotqa/ce/build_ce_inputs.py
```

```
pip install torch transformers   # torch 2.5.1+cu121, transformers 4.46.3 used
python benchmark/hotpotqa/ce/rerank_arm.py \
  --queries  benchmark/benchmark-out/hotpotqa/queries/dev.parquet \
  --corpus   benchmark/benchmark-out/hotpotqa/corpus-lowered.pkl \
  --candidates benchmark/evidence/hotpotqa-frozen-rankings-v1/dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl \
  --out /tmp/dense-ce.jsonl
python benchmark/hotpotqa/ce/rerank_arm.py \
  --queries  benchmark/benchmark-out/hotpotqa/queries/dev.parquet \
  --corpus   benchmark/benchmark-out/hotpotqa/corpus-lowered.pkl \
  --candidates benchmark/evidence/hotpotqa-frozen-rankings-v1/alpha075-depth1000-graph-on-final-top100.sha256-7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36.jsonl \
  --out /tmp/graphon-ce.jsonl \
  --cache /tmp/dense-ce.jsonl
```

Score either artifact against the frozen qrels with the same harness scorer:

```
python benchmark/hotpotqa/score_pytrec.py \
  --qrels benchmark/evidence/hotpotqa-frozen-rankings-v1/hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet \
  --ranking /tmp/graphon-ce.jsonl --expect-k 100
```

The frozen output artifacts (what we shipped, byte-pinned):

- `dense-ce-bge-reranker-v2m3-dev-top100.sha256-0e6e231d….jsonl`
- `graphon-ce-bge-reranker-v2m3-dev-top100.sha256-4a4f02f8….jsonl`
- `unionpool-ce-bge-reranker-v2m3-dev-top100.sha256-3218b62f….jsonl`

The union pool merges dense and graph-on candidates per query keyed by best CE
score, capped at 100 per query. `analyze_ce.py` reproduces the comparison
table above from the frozen artifacts in one shot.

fp16 nondeterminism note: exact tie rows are ordered lexically by doc id at
write time, so ranking order is deterministic. Raw floating-point score bytes are
not guaranteed bit-identical across devices, dtypes, BLAS/CUDA versions, or
hardware-dependent kernel scheduling.
