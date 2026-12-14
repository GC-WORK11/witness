# QUEST benchmark harness

QUEST official data/evaluator source: google-research `language` repository, commit `865fae65f63ef7e6b2989d4ff8b47f61750415a8` in the research checkout used for this work.

Official public inputs:

- train: `https://storage.googleapis.com/gresearch/quest/train.jsonl`
- validation: `https://storage.googleapis.com/gresearch/quest/val.jsonl`
- test: `https://storage.googleapis.com/gresearch/quest/test.jsonl`
- documents: `https://storage.googleapis.com/gresearch/quest/documents.zip`
- prefiltered films/books files are documented in the upstream README

Official evaluator command shape:

```bash
python language/quest/eval/run_eval.py --gold path/to/test.jsonl --pred path/to/predictions.jsonl
```

Prediction files are JSONL examples with at least `query` and `docs`; optional parallel `scores` may be present. The official metric is uncapped per-query set precision/recall/F1 averaged over queries, with template breakdowns.

## Local smoke mirror

```bash
python benchmark/quest/smoke_test.py
python benchmark/quest/score.py --gold gold.jsonl --pred predictions.jsonl --out metrics.json
```

`score.py` is a dependency-light mirror for smoke/reproducibility checks. Final reported numbers should be cross-checked with the official upstream evaluator.

## Leakage rules

Prediction generation may use only the paraphrased natural `query` and declared corpus document text/title fields. It must not use gold `docs`, `original_query` markup, templates, domain labels, answer cardinality, relevance/evidence ratings, attributions, or scorer metadata. Test predictions and metrics must be frozen before publication; failures/losses remain visible.
