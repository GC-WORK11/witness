# Train-cohort generalization measurement

The dev-split measurements in this repository informed design iteration, so a hostile
reader can ask whether any part of the pipeline is tuned to dev noise. This directory
answers that question with a cohort the pipeline never touched: **2,000 queries drawn
from the HotpotQA train split** with Python `random.seed(20261214)` and
`random.sample(range(85000), 2000)`, measured after the dev pipeline was already frozen.
The exact selection contract is in `train2000-selection.json`.

## Result

| arm | nDCG@10 | recall@10 |
|---|---:|---:|
| vector RAG dense-only (train) | 71.73 | 72.63 |
| dense + cross-encoder cascade (train) | **82.45** | **81.88** |
| margin | **+10.72** | **+9.25** |

Dev-split reference for the same arms: 72.33/72.97 dense-only, 82.27/81.68 dense+CE.

The dense-only baseline is statistically compatible across the two cohorts: train-minus-dev
nDCG −0.00575 with clustered bootstrap CI [−0.01929,+0.00773]; recall −0.00342
[−0.01933,+0.01190]. The dense+CE level is also statistically compatible:
nDCG +0.00211 [−0.00909,+0.01396]; recall +0.00196 [−0.01169,+0.01476].
The cascade margin is numerically larger on train (+10.72 nDCG / +9.25 recall) than dev
(+9.94 / +8.71), but “at least as large” is not statistically established: clustered-bootstrap
margin difference train-minus-dev is +0.00766 nDCG [−0.00199,+0.01705] and +0.00535 recall
[−0.00517,+0.01646], both including zero. **The cross-encoder cascade effect is therefore
statistically compatible with transfer at large magnitude; it is not proof that the train
margin is larger or identical.** The same zero-shot `bge-reranker-v2-m3` was applied with no
train-split exposure of any kind. These deterministic clustered-bootstrap intervals are recomputed by
`verify_train_uncertainty.py` and byte-checked in `make eval`; they are post-hoc uncertainty estimates,
not pre-registered confirmatory tests.

## Honest scope

This measurement covers the dense retrieval and cross-encoder cascade arms. The graph
arms are pool-scoped to the frozen dev evaluation setting and are not re-measured here;
graph-arm generalization claims rest on the dev measurement plus the controlled matrix
decomposition, and we say so rather than over-claiming.

## Artifacts and reproduction

From the repository root, `make eval` verifies the vendored frozen derivation and requires the recomputed analysis to byte-match the frozen artifact. Standalone scoring after `make -f benchmark/Makefile.hotpotqa-reproduce setup-python`:

```bash
benchmark/.venv/bin/python benchmark/hotpotqa/train-generalization/score_train_ce.py
```

The qrels derivation is vendored as `qrels-train2000.parquet`. To independently validate its construction from pinned public train inputs rather than trusting the vendored derivation:

```bash
benchmark/.venv/bin/python benchmark/hotpotqa/acquire_hotpotqa_inputs.py --train-inputs-only
benchmark/.venv/bin/python benchmark/hotpotqa/train-generalization/build_train2000_qrels.py
```

The scorer materializes the two `.jsonl.gz` artifacts into `benchmark/benchmark-out`,
scores them with `benchmark/hotpotqa/score_pytrec.py`, and writes
`benchmark/benchmark-out/hotpotqa/train-generalization/train-ce-analysis.json`. The
output reproduces `train-ce-analysis.json` in this directory byte-for-byte.

Artifact custody:

- `dense-train2000.topk.jsonl.gz` — frozen dense retrieval output, sha256 in `SHA256SUMS`
- `dense-train2000-ce.jsonl.gz` — frozen cross-encoder reranked output, sha256 in `SHA256SUMS`
- `qrels-train2000.parquet` — vendored frozen qrels derivation, sha256 in `SHA256SUMS`
- `train-uncertainty.json` / `verify_train_uncertainty.py` — frozen deterministic clustered-bootstrap uncertainty output and verifier, byte-checked by `make eval`
- `build_train2000_qrels.py` — independently derives the exact 2,000-query qrels subset from the
  pinned public train split and validates that the seed-derived cohort exactly matches
  the frozen dense ranking query order
