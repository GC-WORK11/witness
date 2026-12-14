# alpha075 depth-1000 per-query verification package

## Compressed blobs

The two large `*-ranks.jsonl` artifacts ship as `.zst` (zstd-19, lossless, roundtrip-verified byte-exact against the MANIFEST digests). `verify_perquery_payload.py` materializes them on demand and validates the decompressed bytes against the MANIFEST sha256 before any scoring. The plain files are untracked byte-exact caches.



HotpotQA dev-only verification payload published for independent recomputation. Dense retrieval is Cohere embed-english-v3, not BGE; legacy `dense_bge` labels are naming errors mapped to `dense_cohere_embed_english_v3`. Contains graph-off exact-copy ranks, graph-on rankconsistent ranks, dev qrels for scoring custody, the fail-closed input validator, the scorer, and pinned public requirements. Validate counts/hashes in `MANIFEST.json` before recompute. Test split is sealed.

## Clean recompute

Requires Python 3.11+.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python score.py \
  --qrels hotpotqa-dev-qrels.parquet \
  --out recomputed.json \
  --boots 2000 \
  --ranking alpha075-depth1000-graph-off-ranks.jsonl --label alpha075_depth1000_graph_off \
  --ranking alpha075-depth1000-graph-on-ranks.jsonl --label alpha075_depth1000_graph_on
```

`clean-room-proof/` records exactly such a fresh-extraction, clean-venv run. The proof used the pinned public requirements above, not the original measurement environment's newer cached numpy/pyarrow builds; the semantic output was verified equal to the original dev metrics after the legacy Cohere label correction.

## WLT semantics note

The scorer emits per-query win/loss/tie counts on strict metric inequality over the shared query set (unclustered raw counts, labeled in output). These raw counts need not match WLT figures in measurement-era reports computed under different bases (e.g. clustered or coverage-thresholded counting); both are labeled with their semantics. The published headline metrics themselves reproduce exactly.
