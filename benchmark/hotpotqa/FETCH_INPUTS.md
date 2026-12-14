# HotpotQA pinned input fetch (superseded)

**This document is superseded by `acquire_hotpotqa_inputs.py` and `HOTPOTQA_REPRODUCE.md`.**
Use the pinned acquisition script; it enforces atomic same-directory tmp+rename,
exact-SHA reuse, fail-closed mismatch, and the never-test policy.

## Policy (binding)

- Test inputs are NEVER downloaded, opened, retrieved, or scored. The `test` parquet
  globs that appeared in earlier drafts of this document are forbidden.
- Dev inputs are the default; train requires explicit opt-in.
- Raw corpus text, embeddings, qrels, and regenerable large derived inputs are not redistributed in this folder. Frozen derived ranking/scoring evidence required for lightweight verification is vendored separately under `benchmark/evidence/`.

## Canonical acquisition

```bash
python benchmark/hotpotqa/acquire_hotpotqa_inputs.py
```

The script pins dataset `CohereLabs/beir-embed-english-v3` at revision
`f018922a46a51388348a307ec2fef28019a33026` and writes an input manifest with
per-file SHA256s.
