# Train-cohort generalization measurement

The dev-split measurements in this repository informed design iteration, so a hostile
reader can ask whether any part of the pipeline is tuned to dev noise. This directory
answers that question with a cohort the pipeline never touched: **2,000 queries drawn
from the HotpotQA train split** (seed 20261214, selection config in
`dense-train2000.config.json`), measured after the dev pipeline was already frozen.

## Result

| arm | nDCG@10 | recall@10 |
|---|---:|---:|
| vector RAG dense-only (train) | 71.73 | 72.63 |
| dense + cross-encoder cascade (train) | **82.45** | **81.88** |
| margin | **+10.72** | **+9.25** |

Dev-split reference for the same arms: 72.33/72.97 dense-only, 82.27/81.68 dense+CE.

The dense-only baseline is within noise across the two cohorts (71.73 vs 72.33),
confirming the cohorts are comparable. The cascade margin on the never-touched cohort
(+10.72 nDCG / +9.25 recall) is at least as large as on dev (+9.94 / +8.71).
**The cross-encoder cascade effect is not dev-tuned noise; nothing in the pipeline
was trained or tuned by us, and this measurement confirms the effect transfers at
full magnitude.** The same zero-shot `bge-reranker-v2-m3` was applied with no
train-split exposure of any kind.

## Honest scope

This measurement covers the dense retrieval and cross-encoder cascade arms. The graph
arms are pool-scoped to the frozen dev evaluation setting and are not re-measured here;
graph-arm generalization claims rest on the dev measurement plus the controlled matrix
decomposition, and we say so rather than over-claiming.

## Artifacts and reproduction

- `dense-train2000.topk.jsonl.gz` — frozen dense retrieval output, sha256 in SHA256SUMS
- `dense-train2000-ce.jsonl.gz` — frozen cross-encoder reranked output, sha256 in SHA256SUMS
- `score_train_ce.py` — the exact scorer; run it against the extracted artifacts to
  reproduce `train-ce-analysis.json` byte-for-byte
- qrels: derived from the HotpotQA train split gold paragraphs for the same 2,000
  queries (selection reproducible from `dense-train2000.config.json`)
