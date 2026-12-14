# MuSiQue audit correction supplement

Purpose: correct GPU receipt descriptions while preserving raw evidence and frozen pre-amendment artifacts adjacent to amended versions.

## GPU correction

- `gpu/gpu-parity.raw.json` is the original raw receipt preserved byte-exactly.
- `gpu/gpu-parity.amended-description.json` renames the mislabeled overlap keys honestly: they are **top-1000** overlaps because `dense_retrieve` used `limit=1000`. The original names `top100_overlap_*` were wrong.
- The raw `nvidia-smi` line (`0 %`, `615 MiB`) was captured **after** matrix multiplication completed. It is not evidence of zero utilization during the kernel.
- `report/*.raw.md` is unchanged; `report/*.amended-gpu-description.md` corrects only this factual description.

## Frozen pre-amendment artifacts

Byte-exact reconstructed and hash-verified:

- `frozen-preamendment/PREDECLARATION-untouched-cohort.47ae1524.md` — SHA256 `47ae1524b55570c82b1e1f3bbb6d9db1ffeccd93e5dc809f7a79f08290f5b83e`
- `frozen-preamendment/run_retrieval.67b7a855.py` — SHA256 `67b7a85519d5d334694c884b638e7318463a61e2cadce448b4482e85717eace7`
- `frozen-preamendment/preexecution-freeze.1e709785.json` — original freeze record SHA256 `1e7097850f5457af87edcf4b5e8f65f417e06323c0aefef45dd0052d9ddb8ad1`

The original scorer bytes for target SHA256 `c77d3b97c8b8f8f5e89a63dcd762d6514ec44251f3a94791c40d38f2f47ec9d8` are **not yet reconstructed**. The hash is preserved in the freeze manifest; the amended scorer is adjacent in `amended/`. This is disclosed rather than fabricating a false provenance artifact.

## Verification

Run:

```bash
sha256sum frozen-preamendment/* amended/* gpu/* report/*
```

Expected key hashes are in `SHA256SUMS`.
