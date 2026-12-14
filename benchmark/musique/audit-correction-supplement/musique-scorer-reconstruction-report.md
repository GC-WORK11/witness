# MuSiQue scorer byte-reconstruction report

Date: 2026-12-13. Target: original pre-amendment `benchmark/musique/score_retrieval.py`, SHA256 `c77d3b97c8b8f8f5e89a63dcd762d6514ec44251f3a94791c40d38f2f47ec9d8`, 8,012 bytes.

## Verdict

**Not reconstructible byte-exactly from available provenance.** I am not approximating or fabricating a replacement.

## What is known exactly

From the original preexecution freeze (`1e7097850f5457af87edcf4b5e8f65f417e06323c0aefef45dd0052d9ddb8ad1`):

- target SHA256: `c77d3b97c8b8f8f5e89a63dcd762d6514ec44251f3a94791c40d38f2f47ec9d8`
- target byte count: `8012`
- the file existed before ranking/scoring and was part of the frozen harness

From later audit custody:

- amended scorer SHA256: `e68c933f313ecf40d0bca7a93d280de1e1bca56d771cc61c2da53716c51bfee0`
- amended byte count: `8183`
- semantic amendments are known at a high level: memory-refactor to stream one arm at a time, then failure-ledger logic correction after the first scoring output
- numerical metrics did not change when the failure-ledger logic was corrected; the initial defect artifact is preserved as `retrieval-metrics.initial-failureledger-bug.json` SHA256 `7a48f8d7467a432fa704116ce38f2af972f85d3dc6841356680ef4f7ac92082c`

## Why exact reconstruction succeeded for predeclaration/run_retrieval but not scorer

The original predeclaration and `run_retrieval.py` were reconstructible because preserved shell-output fragments contained the exact differing original lines, and the target SHA256 confirmed the reconstructions byte-exactly:

- predeclaration: `47ae1524b55570c82b1e1f3bbb6d9db1ffeccd93e5dc809f7a79f08290f5b83e`
- `run_retrieval.py`: `67b7a85519d5d334694c884b638e7318463a61e2cadce448b4482e85717eace7`

No equivalent complete provenance exists for the scorer's original differing blocks.

## Missing provenance, precisely

1. **No original scorer bytes are present in any retained artifact.** The raw/evidence tar contains rankings and receipts, not source snapshots. The harness tar and repo patch were created after amendment and contain only the amended scorer.
2. **No VCS commit or attachment captured the original scorer.** It was created and amended inside the working VM during the time-boxed execution lane; it was never independently committed or uploaded in pre-amendment form.
3. **No original `.pyc` is available.** The retained `score_retrieval.cpython-310.pyc` records source size 8,183, matching the amended file, not the 8,012-byte original. Execution as `__main__` did not preserve a pre-amendment bytecode artifact.
4. **The exact edit transcript is missing.** Available summaries record the semantic amendments but not the exact before/after text, whitespace, ordering, comments, dead variables, or line formatting. Byte-exact reconstruction requires all of those, not just semantics.
5. **Output artifacts do not invert the source.** The initial failure-ledger JSON shows output shape and values, but infinitely many source implementations can produce the same output; it does not encode exact source whitespace, comments, control flow, or unused code.
6. **The target hash is a verification oracle, not recovery data.** SHA256 is one-way. It can confirm a candidate but cannot derive the missing bytes. A brute-force search over plausible formatting/control-flow variants is computationally unbounded and would still risk rationalizing an approximation unless an exact independent fragment set constrained the candidate.
7. **Shell-output fragments are insufficient.** Retained fragments include only isolated references such as the function location and later amended lines; unlike `run_retrieval.py`, they do not include the complete original differing scorer blocks.

## Bounded reconstruction attempt performed

I attempted reverse reconstruction using: the freeze hash/byte count, current amended source, initial and final metrics outputs, compaction summaries, retained shell-output fragments, attachment inventory, harness/evidence archives, and `__pycache__` metadata. This was enough to reconstruct the predeclaration and retrieval script exactly, but not the scorer. No additional recoverable copy was found in the working tree, `/tmp` build copies, uploaded attachments, harness tar, raw evidence tar, or retained bytecode.

## Integrity consequence

The amended scorer remains the executable reproduction scorer, with its post-amendment hash and semantic amendments disclosed. The missing original bytes are a provenance loss in process custody, but they do not alter the preserved ranking artifacts, input freeze, initial defective metrics artifact, final metrics, or numerical outcomes. The correct honest treatment is exactly this disclosure; no reconstructed file should be labeled as the original unless a future independent byte source appears and matches target SHA256 `c77d3b97c8b8f8f5e89a63dcd762d6514ec44251f3a94791c40d38f2f47ec9d8`.
