# Integration note

This fragment is integrated in the repository. `benchmark/Makefile.hotpotqa-reproduce` is a fragment/standalone makefile; invoke it directly with `make -f`. It intentionally does not overwrite existing QUEST or scoring targets.

Primary targets:

- `hotpotqa-reproduce-smoke` — bounded synthetic clean smoke; mechanics only, not effectiveness evidence.
- `hotpotqa-generate-full-dev` — generate corrected alpha=.75 depth-1000 dev artifacts.
- `hotpotqa-reproduce-full-dev` — generation plus fail-closed hash/metric verification.
- `hotpotqa-verify-alpha075-perquery` — validate and re-score the bundled per-query payload.
- fragment `eval` — heavyweight fresh-output strict evaluation entry point for retrieval-effect numbers and per-query verification.
- `hotpotqa-hydra-alpha075d1k-replay` — real-HydraDB replay when a bolt endpoint and token path are supplied.

Read `benchmark/hotpotqa/HOTPOTQA_REPRODUCE.md` before use. It records the never-test split policy, corrected depth1000 semantics, signed matchedslot effect, prior losses/non-wins, absent same-LLM parity, and timing exclusions.

## Central `make eval` wiring

The repository root `make eval` intentionally runs the lightweight frozen-evidence judge path rather than this fragment's heavyweight full regeneration. Do not replace the root target with fragment `eval` unless the intended judge path is full regeneration. The fragment is artifact-based: on a fresh output directory its `eval` computes the full strict evaluation; repeated invocation reuses exact artifacts unless outputs are cleaned. This is intentional reproducibility custody, not hidden tuning.
