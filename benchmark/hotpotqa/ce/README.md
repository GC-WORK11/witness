# Cross-encoder re-rank cascade — reproduction

Frozen evidence, HotpotQA dev (5,447 queries), corpus 5,233,329 paragraphs.
Candidates: the published frozen top-100 pools in
`benchmark/evidence/hotpotqa-frozen-rankings-v1/` — dense-only (Cohere
embed-english-v3) and graph-on (alpha 0.75, depth 1000). No new text, no new
candidates in the frozen-artifact verification path: the cross-encoder only
re-orders existing frozen candidates.

## Results (nDCG@10 / recall@10, pytrec_eval, same qrels, same scorer)

| arm | nDCG@10 | recall@10 |
|---|---|---|
| vector RAG dense-only | 0.7233 | 0.7297 |
| graph-on, no re-rank | 0.7578 | 0.7774 |
| dense + CE re-rank | 0.8227 | 0.8168 |
| graph-on + CE re-rank | 0.8481 | 0.8516 |
| union-pool + CE re-rank | 0.8493 | 0.8537 |

Terminology: **union-pool** here means the union of the dense and graph-on CE-scored candidate rows keyed by best CE score. It is not the separate union-seeded PPR arm discussed in the controlled lexical/union-PPR ladder.

Reading: the graph signal survives the strongest non-graph pipeline. Adding a
cross-encoder re-ranker to dense-only retrieval is the single largest
documented lever in the literature, and graph-armed retrieval still beats that
cascade by +2.5 nDCG@10 / +3.5 recall@10. Total margin over vector RAG
dense-only: +12.5 nDCG@10 / +12.2 recall@10 for the graph-only cascade; +12.6 /
+12.4 for the union-pool arm (numbers as printed, not rounded).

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

## Verify the frozen numbers without regeneration

This is the lightweight public reproduction path. It does not download model
weights, run neural inference, acquire the corpus, or access any test split.

Requirements:

- Python 3.11+
- the `zstd` command-line tool
- network access only for pip package installation

```bash
python3.11 -m venv benchmark/.venv
benchmark/.venv/bin/pip install \
  numpy==2.2.6 \
  pyarrow==25.0.1 \
  pytrec-eval-terrier==0.5.11
```

Materialize the byte-pinned compressed artifacts. `frozen_blob.py` streams
decompression, hashes while writing, and refuses to install bytes that do not
match the digest embedded in each filename:

```bash
python benchmark/evidence/hotpotqa-frozen-rankings-v1/frozen_blob.py \
  dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl \
  alpha075-depth1000-graph-on-final-top100.sha256-7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36.jsonl \
  dense-ce-bge-reranker-v2m3-dev-top100.sha256-0e6e231d6e2455dbcc8337d25ad5471d9cf06221511cf8888d06451f9a90e5ca.jsonl \
  graphon-ce-bge-reranker-v2m3-dev-top100.sha256-4a4f02f866d39eed487bb12ab4239f4418ccf83f23961745b99f395613b044c5.jsonl \
  unionpool-ce-bge-reranker-v2m3-dev-top100.sha256-3218b62f1ffc0627d39044af0de1352be7e62b93cf735a14cf289ab98fa7b1f6.jsonl
```

Then score every frozen arm and verify that an independently rebuilt union pool
is byte-identical to the shipped union artifact:

```bash
benchmark/.venv/bin/python benchmark/hotpotqa/ce/analyze_ce.py
```

`analyze_ce.py` uses repository-relative paths, writes
`benchmark/benchmark-out/ce/ce-analysis.json`, materializes the frozen inputs if
they are not already present, and exits nonzero if the independently rebuilt
cap-100 union does not match the shipped union artifact.

To score one artifact directly:

```bash
benchmark/.venv/bin/python benchmark/hotpotqa/score_pytrec.py \
  --qrels benchmark/evidence/hotpotqa-frozen-rankings-v1/hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet \
  --ranking benchmark/evidence/hotpotqa-frozen-rankings-v1/graphon-ce-bge-reranker-v2m3-dev-top100.sha256-4a4f02f866d39eed487bb12ab4239f4418ccf83f23961745b99f395613b044c5.jsonl \
  --expect-k 100
```

The union pool merges dense and graph-on candidates per query keyed by best CE
score, capped at exactly 100 rows per query. That cap is part of the artifact
contract and is checked by `analyze_ce.py`.

## Full cross-encoder regeneration (optional, expensive)

Regeneration is separate from frozen-artifact verification. It requires the
HotpotQA corpus/query inputs, network access to huggingface.co, local neural
inference, and either CUDA or a much slower CPU run. This benchmark lane is an
explicit exception to the repository's default “local neural inference is off”
developer-runtime policy; it must remain read-only with respect to frozen inputs
and must never access held-out/test data.

Requirements used for the shipped artifacts:

- NVIDIA GPU with at least 4 GB free (T4 used; fp16, batch 32, maxlen 512,
  about 110 pairs/s), or CPU with `--device cpu` (much slower; fp32 on CPU)
- torch 2.5.1 and transformers 4.46.3
- `BAAI/bge-reranker-v2-m3` at revision
  `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` (~2.2 GB download once)

Install the regeneration/scoring dependencies:

```bash
benchmark/.venv/bin/pip install \
  torch==2.5.1 \
  transformers==4.46.3 \
  numpy==2.2.6 \
  pyarrow==25.0.1 \
  pytrec-eval-terrier==0.5.11
```

Inputs: the standard pinned acquisition (`acquire_hotpotqa_inputs.py`, see
HOTPOTQA_REPRODUCE.md) fetches the corpus parquet shards and
`queries/dev.parquet` into `benchmark/benchmark-out/hotpotqa/`. Then build
the lowered corpus pickle (the documented canonical transform —
`title.lower() + " " + text.lower()`, keyed by row id as string):

```bash
benchmark/.venv/bin/python benchmark/hotpotqa/ce/build_ce_inputs.py
```

Run the two rerank arms. `--device auto` uses CUDA when available and CPU
otherwise; pass `--device cuda` to fail closed when CUDA is required, or
`--device cpu` for an explicit CPU run.

```bash
benchmark/.venv/bin/python benchmark/hotpotqa/ce/rerank_arm.py \
  --device auto \
  --queries  benchmark/benchmark-out/hotpotqa/queries/dev.parquet \
  --corpus   benchmark/benchmark-out/hotpotqa/corpus-lowered.pkl \
  --candidates benchmark/evidence/hotpotqa-frozen-rankings-v1/dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl \
  --out /tmp/dense-ce.jsonl
benchmark/.venv/bin/python benchmark/hotpotqa/ce/rerank_arm.py \
  --device auto \
  --queries  benchmark/benchmark-out/hotpotqa/queries/dev.parquet \
  --corpus   benchmark/benchmark-out/hotpotqa/corpus-lowered.pkl \
  --candidates benchmark/evidence/hotpotqa-frozen-rankings-v1/alpha075-depth1000-graph-on-final-top100.sha256-7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36.jsonl \
  --out /tmp/graphon-ce.jsonl \
  --cache /tmp/dense-ce.jsonl
```

For a smoke test, add `--limit 50` to the first command. A limited run is a
pipeline smoke test only; its metrics are not comparable to the full-dev headline
numbers because they are computed on a different query slice.

Score either regenerated artifact against the frozen qrels with the same harness
scorer:

```bash
benchmark/.venv/bin/python benchmark/hotpotqa/score_pytrec.py \
  --qrels benchmark/evidence/hotpotqa-frozen-rankings-v1/hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet \
  --ranking /tmp/graphon-ce.jsonl --expect-k 100
```

The frozen output artifacts (what we shipped, byte-pinned):

- `dense-ce-bge-reranker-v2m3-dev-top100.sha256-0e6e231d….jsonl`
- `graphon-ce-bge-reranker-v2m3-dev-top100.sha256-4a4f02f8….jsonl`
- `unionpool-ce-bge-reranker-v2m3-dev-top100.sha256-3218b62f….jsonl`

Numerical reproducibility note: exact tie rows are ordered lexically by doc id
at write time, so ranking order is deterministic even when raw logits differ in
the last ulp. Raw floating-point score bytes are not guaranteed bit-identical
across devices, BLAS/CUDA versions, or CPU-vs-GPU dtype choices; the custody
contract is the validated ranking order and the shipped byte-pinned frozen
artifacts, not universal bit-identical regenerated logits.
