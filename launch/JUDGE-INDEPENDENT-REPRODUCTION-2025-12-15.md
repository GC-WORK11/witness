# Independent Hostile-Judge Reproduction Report — December 15, 2025

**Verdict: the public repository reproduces. A hostile judge running the documented commands — or even just bare `make eval` — reaches exit 0 with every published frozen-core number independently recomputed, in under two minutes of compute. Zero failures, zero deviations required. The custody verifier is fail-closed: a single flipped byte in any controlled artifact turns the verdict to `fail` with make Error 2.**

This is an independent verification pass, run on a fresh machine with no shared state with the generation pipeline, exactly as an external judge would experience it. It complements the self-attestation in `EVAL-REPRODUCTION-2025-12-15.md`; this report adds the cold-start path, the controlled-artifacts target, adversarial tamper testing, and the honest deviation list.

## Environment and method

- Machine: independent Linux VM (Ubuntu, kernel 5.x), no connection to the generation infrastructure; the only input was `git clone https://github.com/GC-WORK11/witness.git`
- Repo state verified: tip `cabfefe` ("eval reproduction attestation", Dec 15 2025) on `main` — `main` and `master` point at the identical commit, confirmed via `git ls-remote`
- Clone size: ~506 MB, 584 files, no Git LFS — all frozen evidence and compressed artifacts are plain in-tree git objects
- System Python: 3.10.12 default, with `python3.11` binary present (the Makefile auto-detects `python3.11`; see deviation D1)
- `zstd` CLI present, network available for the one-time pip install
- Every command below was run verbatim; no flags added, no files edited, no environment prep beyond what the repo itself performs

## Exact judge sequence, timings, and results

### Run 1 — documented path (README instructions followed literally)

| step | command | wall time | exit | result |
|---|---|---|---|---|
| clone | `git clone https://github.com/GC-WORK11/witness.git` | ~11 s | 0 | 506 MB working tree |
| setup | `make -f benchmark/Makefile.hotpotqa-reproduce setup-python` | 49 s | 0 | venv created, pinned deps installed, `pip check` clean |
| core eval | `make eval` | **84 s** | **0** | every stage pass (detail below) |
| controlled artifacts | `make eval-controlled-artifacts` | 31 s | 0 | all 12 artifacts pass all four checks |

### Run 2 — cold-start hostile path (no README reading, the realistic judge behavior)

```
git clone --depth 1 https://github.com/GC-WORK11/witness.git
cd witness
make eval        # nothing else — no setup step, no docs
```

**Exit 0 in 108 seconds total** (clone 6 s, then a single command). The Makefile auto-bootstraps the venv on first use — the documented setup step is optional, not required. Final banner verbatim: `frozen custody validated and frozen-core metric recomputation passed`. This is the single most important fact in this report: a judge who reads nothing and types one command gets a passing reproduction.

## What `make eval` independently recomputed (Run 1 detail)

| check | outcome |
|---|---|
| custody gate | `inventory complete — all pinned compressed artifacts present and exact` |
| MuSiQue frozen verification | `"status": "pass"`, zero errors, 1.9 s |
| HotpotQA frozen rankings shape | 5,447 queries × 100 ranks = 5,447,000 rows validated; `first100_mismatch_count: 0`; control pool first-100 matches hybrid exactly on all 5,447 |
| first-stage metrics recomputed from frozen payloads | dense-only **72.327** / graph-off **75.075** / graph-on **75.784** nDCG@10 — matches the published 72.33 / 75.07 / 75.78 exactly |
| per-query payload custody | every file sha256 matches its filename-embedded and manifest-embedded hash |
| CE cascade verification | `_expected_metrics_match: true`; union-pool CE ranking rebuilt **byte-exact** to the shipped artifact (sha256 `3218b62f…` reproduced) |
| train-cohort generalization | train dense-only 71.73 / train dense+CE 82.45 nDCG@10 — matches published values exactly |
| train clustered uncertainty | 2,000 bootstrap replicates, train-minus-dev intervals reproduced (nDCG margin CI [−0.002, +0.017] as published) |
| HydraDB replay receipt | receipt chain validates; receipt sha256 matches `evidence/hydra-replay/INDEX.md` |
| MuSiQue reader lane | correctly emits machine-readable `blocked` status rather than a fabricated answer-accuracy number — verified this is intentional, not a failure |

## What `make eval-controlled-artifacts` verified

All **12** zstd-compressed controlled-matrix artifacts (`ctrlunion`, `lexonlyfull`, `synthesis`, `lexsynth`, `trivial-uni`, `trivial-bi`, `trivialbi-ins` — first-stage and CE variants) passed all four checks each:

1. compressed sha256 matches `artifacts/SHA256SUMS.artifacts`
2. decompressed payload sha256 matches `SHA256SUMS.artifact-payloads` (roundtrip)
3. strict ranking shape validation (5447 × 100 rows)
4. pytrec_eval mean metrics **exactly equal** to the published controlled-matrix values — including the headline trivial-bigram+insertion+CE cell (0.8583/0.8672) and lexsynth+CE (0.8539/0.8595)

## Adversarial tamper test

Flipped one byte at offset 100 of `artifacts/trivialbi-ins-ce.jsonl.zst`, re-ran the verification:

- `make eval-controlled-artifacts` → `"status": "fail"`, `make: *** Error 2` — the verifier is **fail-closed**; corruption cannot pass silently
- file restored byte-exact afterward (sha256-verified); re-run returns to `pass` — the pass/fail difference is attributable to the tamper alone, not to environment drift

## Honest deviation and friction list (what a judge should know)

- **D1 — Python 3.11 is required and hard-asserted.** A machine with only Python 3.10 (Ubuntu 22.04 default) fails setup with `benchmark reproduction requires Python 3.11+`. Clear error, but `sudo apt install python3.11` is a real prerequisite step on some judge machines. Not a reproducibility defect; a portability note.
- **D2 — one-time network required** for the pinned pip install during setup (or first bare `make eval`). After that the eval itself is offline, as documented.
- **D3 — custody layering nuance:** the root custody gate (`SHA256SUMS.benchmark`) covers the benchmark evidence overlay, not the `artifacts/*.zst` controlled-matrix files; those are hash-verified instead by `eval-controlled-artifacts` itself (fail-closed, tamper-tested above). A judge tampering with an artifact and running only `make eval` would not be caught by the gate — but `make eval` never consumes those files, so no false pass is possible. No action needed; documented for completeness.
- **D4 — scope honesty, by design:** `make eval` verifies measured artifact *outcomes* byte-exactly; it does not regenerate the pipeline that produced the lexical/union-PPR ladder, the latency-memory numbers, or the ingestion-cost numbers. The README discloses this prominently and repeatedly. Generation-path regeneration requires the multi-GB raw-input pipeline documented in `benchmark/` (network + CPU, hours). A judge who expects `make eval` to rebuild everything from raw HotpotQA in 84 seconds is reading past the disclosure — the claim is outcome-verifiability, and it is exactly met.
- **D5 — shallow clone works fine.** `--depth 1` is sufficient; no target needs history.
- **No other friction.** No missing files, no path assumptions, no undocumented dependencies, no credentials required, no test-split access anywhere in the reproduction path.

## Judge-experience bottom line

The reproduction experience is as strong as the repo claims it is — and the repo is careful to claim exactly what is true: frozen-outcome verification, byte-pinned custody, honest blocked lanes where evidence does not exist. The strongest evidence for a hostile judge is not that everything passes; it is that the harness *can* fail — the tamper test proves the passes mean something.

Reported independently, with no coordination with the generation pipeline beyond reading the same public repository any judge can clone.
