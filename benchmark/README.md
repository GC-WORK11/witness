# Benchmark harness handoff

This folder is the clean reproduction/audit handoff for public benchmark evidence. It is not a product entrypoint and must not be used to tune against sealed test splits.

## Lightweight judge path

```bash
make -f benchmark/Makefile.hotpotqa-reproduce setup-python
make eval
```

The root eval performs frozen-evidence verification. Full regeneration is a separate heavyweight path documented in `hotpotqa/HOTPOTQA_REPRODUCE.md` and `musique/README.md`.

## Layout

- `hotpotqa/`: deterministic BEIR HotpotQA scoring, validation, pinned-input instructions, smoke test, dense/BM25/fusion reproduction outline, and dev reference metrics.
- `quest/`: official QUEST evaluator custody/freeze instructions and scoring contract.
- `FREEZE_AUDIT.md`: split-custody, leakage, serialization, and negative-result audit checklist.
- `FREEZE_AUDIT.json`: machine-readable current audit status, including missing/blocking inputs.
- `ENVIRONMENT.md`: runtime dependencies and resource notes.
- `Makefile`: smoke targets plus `make eval-hotpotqa-dev` for strict dev-only dense/fusion evaluation; no test target exists.

## Rules encoded here

1. Raw benchmark corpus text, embeddings, qrels, Java indexes, and other large regenerable inputs are not redistributed in the repo. Frozen derived ranking/scoring evidence is vendored where explicitly documented; the HotpotQA frozen-ranking evidence is intentionally included and accounts for most repository size.
2. Inputs are pinned by public source revision and SHA256.
3. Train/dev may be used only for predeclared development evaluation; test is sealed until explicit release.
4. Official score-sorted evaluators require rank-consistent monotone scores. Both scorer entry points fail closed on mismatched query universes, duplicates, bad counts/ranks, nonfinite or nonmonotone scores, and inconsistent exact-tie ordering.
5. Losses, abstentions, failed controls, serialization flaws, and negative feedback results are part of the reproducible record.
