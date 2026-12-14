# HotpotQA frozen ranking custody v1

Dev-only frozen artifacts published for lightweight rescoring and independent custody verification. These bytes were copied from the already-completed measurement evidence set; no measurements were regenerated and no new arms were created.

Dense retrieval is precomputed Cohere embed-english-v3, not BGE. Legacy `dense_bge` labels are naming errors mapped to `dense_cohere_embed_english_v3`. Test inputs remain sealed. Dev qrels are scoring custody only and must never be read by generation paths.

## Compressed blob custody (v2)

The large `.jsonl` artifacts ship as `*.jsonl.zst` zstd-compressed blobs (level 19, `--long=27`) so the repository stays clonable — 910 MiB uncompressed becomes 87 MiB in-repo. Compression is lossless and verified: each blob decompresses byte-exactly to the original file whose sha256 is embedded in the filename and tabulated above. `frozen_blob.materialize()` streams the decompression, hashes as it writes, and **refuses to install bytes that do not match the embedded digest**. The custody validator materializes on demand. The lightweight scorers require plain `.jsonl` inputs unless the caller materializes them first with `frozen_blob.py`; the plain `.jsonl` files are byte-exact local caches and may be deleted freely (they are not tracked).

Requirements add the `zstd` CLI (any recent version; decompression format is stable).

## Artifacts

| artifact | file role | SHA256 |
|---|---|---|
| dense Cohere final top100 | scoreable final ranking | `7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0` |
| alpha=.75 depth-1000 hybrid/graph-off final top100 | scoreable final ranking | `ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524` |
| alpha=.75 depth-1000 graph-on final top100 | scoreable final ranking | `7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36` |
| true same-depth control pool | full depth-1000 construction custody input | `eb2cd322fd37098497e46851b69cfc6dbbd92a1b97877e502f8e44062f8b1d54` |
| dev qrels | scoring custody only | `64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439` |

The control pool is not a separate intervention arm. It is the untruncated true-depth fusion-order pool used to construct same-depth controls. The custody validator proves that its first 100 rows per query exactly reproduce the hybrid/graph-off final top100 ordering and scores; therefore it must not be reported as another independent final arm.

## Validate custody without regeneration

Requires Python 3.11+, the `zstd` CLI, and the two pinned public packages in `requirements.txt`.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python validate_frozen_rankings.py --root . --out frozen-validation.json
```

The validator fails closed unless:

- every hash-embedded filename matches its exact bytes;
- the three final top100 rankings each validate as 5,447 dev queries × 100 rows against qrels custody;
- the control pool validates as 5,447 × 1,000 contiguous `control_rank` rows;
- every control-pool first-100 `(doc_id, fused_score)` pair exactly matches the corresponding hybrid/graph-off final row.

## Lightweight strict rescoring, no regeneration

From this directory after installing `requirements.txt`:

```bash
.venv/bin/python score.py \
  --qrels hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet \
  --out frozen-rescore.json \
  --boots 2000 \
  --ranking dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl \
  --label dense_cohere_embed_english_v3_top100 \
  --ranking alpha075-depth1000-graph-off-final-top100.sha256-ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524.jsonl \
  --label alpha075_depth1000_graph_off \
  --ranking alpha075-depth1000-graph-on-final-top100.sha256-7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36.jsonl \
  --label alpha075_depth1000_graph_on
```

This recomputes strict retrieval metrics and paired statistics from frozen rows only. It does not acquire corpus/embeddings, run retrieval, build graph interventions, touch test inputs, or create any new arm.

Expected primary metrics from the original clean-room verification remain:

- hybrid/graph-off nDCG@10 `75.07458921228172` percent
- graph-on nDCG@10 `75.78390034416695` percent

Dense baseline and confidence intervals are recomputed by the command above rather than hard-coded here.

## Repository make entry point

After integration, the lightweight custody validation target is:

```bash
make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-verify-frozen-rankings
```

That target runs only `validate_frozen_rankings.py`; it does not trigger acquisition, retrieval, fusion, graph generation, HydraDB replay, or full-dev reproduction.
