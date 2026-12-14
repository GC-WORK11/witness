# QUEST train-frozen cascade reproduction

This directory closes the missing train-frozen rank-generation/evaluation layer for the QUEST validation audit. It does **not** access or generate anything for the sealed test split.

## Result being reproduced

Train-only frozen fallback configuration:

```json
{"depth":256,"rrf_k":40.0,"logic_weight":0.75,"answer_k":14}
```

Train-only tuned cascade configuration:

```json
{"threshold":0.9,"cap":29}
```

Expected validation macro set-F1:

| arm | validation macro F1 |
|---|---:|
| train-frozen hybrid fallback | 0.07906074315183197 |
| train-tuned cascade with that train-frozen fallback | 0.11213386827066894 |
| signed cascade-minus-fallback delta | +0.03307312511883698 |

The cascade uses fallback rows on 166/323 validation queries. It is **not** a standalone graph-only arm. Prior negative evidence remains binding: standalone weighted/uncapped graph arms did not significantly beat the optimistic hybrid control, strict exact boolean execution performed badly, and the historical validation-selected cascade label was not clean train-only generalization evidence.

No same-LLM parity claim is made; same-LLM parity remains absent/blocked. Runtime measurements are harness diagnostics only and are not product performance claims.

## Optional input regeneration

`quest-trainfrozen-inputs` regenerates the pinned custody and executable-plan artifacts exactly and builds the duplicate-excluded lexical candidates from official train/validation inputs. It is expensive because it extracts all facets and builds/searches a Tantivy index. It deliberately never fetches or reads test.

```bash
make -f benchmark/Makefile.quest-trainfrozen quest-trainfrozen-inputs \
  QUEST_TF_RAW=/path/to/raw-quest QUEST_TF_OUT=/path/to/work
```

The generated output directory is self-contained for `QUEST_TF_INPUTS`: validated raw `train.jsonl` and `val.jsonl` are copied into it in addition to all derived filenames. Custody generation is exact and fail-closed: train rows 495, 1168 and 1277 are the pinned quarantine drops; executable-plan generation requires the repository `witness_engine/queryparse.py` dependency and is byte-verified against its pinned SHA256 `6d3c851e9e66cef522e229e195ba91a103bbc6dad29ccc3b6fd0ea5cf70cffb8`. Candidate generation commands are transparent; `verify_input_pins.py` fails input generation immediately on any derived or official-input hash mismatch, and `verify_reproduction.py` repeats that check for full runs. Direct candidates intentionally have at most 128 rows because that is the frozen direct retrieval depth, despite the historical `candidates256` filename. The loop uses `set -e`, so intermediate retrieval/scoring failures stop the target rather than being hidden by a later command.

## Inputs

`pins.json` pins official input hashes and derived-input hashes. The harness does not redistribute benchmark payload rows. A reproduction directory must supply:

- `train.jsonl`, `val.jsonl` fetched by `benchmark/quest/fetch_inputs.py` (test is deliberately not fetched);
- `train-quarantined.jsonl` with SHA256 `9ca38a80d5198a9d03ac84aedbead12bc8ff6093e9bfbb32f605837c41800bb9`;
- duplicate-quarantined direct/logic candidate rows at the pinned hashes in `pins.json`;
- iter9 executable plan rows at the pinned hashes;
- facet export SHA256 `7cab629f12af06034a4aaa32f10e9d8213d0052eca2799a094f92efdf81d1db0` and duplicate list SHA256 `16aeed2e5281bfd5e015605a70f28535801b291b2157a497e542f1a9516782ca`.

Prediction-generation inputs must use only natural `query` plus declared corpus/facet/candidate fields. Direct and logic retrieval processes do not accept or open gold at all. `join_gold_retrieval.py` runs as a separate scoring process after `.retrieval.*` artifacts are complete; only that scorer joins gold and writes the historical `.summary.json`/`.rows.json` files.

## Commands

Set `QUEST_TF_INPUTS` to a directory containing these exact filenames:

```text
train-quarantined.jsonl
val.jsonl
quest-trainq-qdup-direct-candidates256.jsonl
quest-trainq-qdup-logic-candidates256.jsonl
quest-val-qdup-direct-candidates256.jsonl
quest-val-qdup-logic-candidates256.jsonl
quest-trainq-witness-execplans-iter9.jsonl
quest-val-witness-execplans-iter9.jsonl
quest-facets-v1.jsonl
quest-duplicate-titles.json
```

Then run, preferably through the Makefile fragment:

```bash
make -f benchmark/Makefile.quest-trainfrozen quest-trainfrozen-full QUEST_TF_INPUTS=/path/to/inputs
```

Or invoke the stages directly:

```bash
python benchmark/quest/trainfrozen/freeze_trainfallback.py \
  --train-direct "$QUEST_TF_INPUTS/quest-trainq-qdup-direct-candidates256.jsonl" \
  --train-logic "$QUEST_TF_INPUTS/quest-trainq-qdup-logic-candidates256.jsonl" \
  --val-direct "$QUEST_TF_INPUTS/quest-val-qdup-direct-candidates256.jsonl" \
  --val-logic "$QUEST_TF_INPUTS/quest-val-qdup-logic-candidates256.jsonl" \
  --train-gold "$QUEST_TF_INPUTS/train-quarantined.jsonl" \
  --val-gold "$QUEST_TF_INPUTS/val.jsonl" \
  --out-prefix benchmark/benchmark-out/quest/trainfrozen/quest-qdup-hybrid-trainfrozen-fallback

python benchmark/quest/trainfrozen/tune_cascade_trainfrozen.py \
  --facets "$QUEST_TF_INPUTS/quest-facets-v1.jsonl" \
  --duplicates "$QUEST_TF_INPUTS/quest-duplicate-titles.json" \
  --train-plans "$QUEST_TF_INPUTS/quest-trainq-witness-execplans-iter9.jsonl" \
  --train-gold "$QUEST_TF_INPUTS/train-quarantined.jsonl" \
  --val-plans "$QUEST_TF_INPUTS/quest-val-witness-execplans-iter9.jsonl" \
  --val-gold "$QUEST_TF_INPUTS/val.jsonl" \
  --train-control-rows benchmark/benchmark-out/quest/trainfrozen/quest-qdup-hybrid-trainfrozen-fallback-trainq.rows.json \
  --val-control-rows benchmark/benchmark-out/quest/trainfrozen/quest-qdup-hybrid-trainfrozen-fallback-val.rows.json \
  --out-prefix benchmark/benchmark-out/quest/trainfrozen/quest-iter9-witnesscap-trainfrozen-tunedfallback

python benchmark/quest/trainfrozen/verify_reproduction.py \
  --inputs "$QUEST_TF_INPUTS" \
  --out benchmark/benchmark-out/quest/trainfrozen \
  --report benchmark/benchmark-out/quest/trainfrozen/verification.json
```

`quest-trainfrozen-smoke` is a self-contained synthetic mechanics test that requires no benchmark payload and no network. It validates script wiring, not benchmark performance.

For one chained clean reproduction after official raw inputs are available (or downloadable), run:

```bash
make -f benchmark/Makefile.quest-trainfrozen quest-trainfrozen-reproduce
```

That target cleans `QUEST_TF_OUT`, generates and pin-verifies a self-contained input directory, then runs the full train-frozen workload with `QUEST_TF_INPUTS` pointing at those generated inputs.
