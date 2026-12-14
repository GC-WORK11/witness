# HotpotQA benchmark harness

This folder contains the deterministic scoring/validation half of the BEIR HotpotQA head-to-head. It does not redistribute benchmark rows.

## Smoke test

```bash
python benchmark/hotpotqa/smoke_test.py
```

Expected output:

```json
{"ok": true, "smoke": "synthetic validation, pytrec parity, dropped-query, duplicate-qrel/rank-doc, nonfinite, bad-order, and boundary-tie tests passed"}
```

The smoke test uses synthetic non-benchmark IDs only. It validates metric parity with `pytrec_eval`, exact query universes, duplicate rejection, finite scores, monotone rank serialization, and exact-tie ordering at a rank-10 boundary.

## Score a frozen run

```bash
python benchmark/hotpotqa/score.py \
  --qrels data/beir-cohere/hotpotqa/qrels/dev.parquet \
  --ranking path/to/run.topk.jsonl --label run_name \
  --out artifacts/run.metrics.json \
  --boots 2000
```

Ranking rows are JSONL with `query_id`, `rank`, `doc_id`, `score`; exactly 100 rows per query are expected for the frozen runs. Both scorer entry points fail closed unless qrels/run query universes are identical, qrels pairs and ranked docs are unique, ranks are canonical contiguous order, scores are finite and nonincreasing, and exact score ties are ordered by lexical document ID ascending. Primary metric is nDCG@10. Secondary metrics are recall@2/10/100 and all-gold coverage@2/10/100. Paired clustered bootstrap intervals cluster queries that share positive documents.

## Official-style cross-check

After validating serialization, an independent `pytrec_eval` cross-check can be run with:

```bash
python benchmark/hotpotqa/score_pytrec.py \
  --qrels data/beir-cohere/hotpotqa/qrels/dev.parquet \
  --ranking path/to/run.rankconsistent.topk.jsonl \
  --out artifacts/run.pytrec.json
```

This requires `pytrec-eval-terrier`. Because official evaluators sort by score and exact tie execution is not portable, the wrapper first validates monotone rank/tie serialization and then passes synthetic rank-derived scores so `pytrec_eval` deterministically executes the validated rank order. The cross-check compares metric math, not score magnitudes.

## Validate mechanics and official-score serialization

```bash
python benchmark/hotpotqa/validate_ranking.py path/to/run.topk.jsonl
```

This checks query row counts, contiguous ranks, duplicate document IDs, monotone nonincreasing scores, and lexical ordering for bit-identical score ties. Official `pytrec_eval` sorts by score, so intervention runs must not emit inserted documents with score `0.0` beneath positive-scored documents.

If an intervention artifact has correct explicit ranks but invalid serialization, rewrite scores without changing rank/document order:

```bash
python benchmark/hotpotqa/make_rankconsistent.py input.topk.jsonl output.rankconsistent.topk.jsonl
```

The rewritten `score` is synthetic `1001-rank` and exists only to make score-sorted evaluators respect the explicit ranking.

## Validate a graph intervention handoff

```bash
python benchmark/hotpotqa/validate_graph_intervention.py \
  --dense path/to/base.topk.jsonl \
  --rankings path/to/graph.topk.jsonl \
  --evidence path/to/evidence.jsonl \
  --config path/to/config.json \
  --out artifacts/graph-validation.json
```

Abstentions must copy the base `(rank,doc_id)` order exactly. Scores may be synthetic serialization, but must be monotone/order consistent.

## Full reproduction outline

1. Fetch pinned public inputs using `FETCH_INPUTS.md` and verify all hashes in `pinned.json`.
2. Build the dense cache with `build_dense_cache.py`; expected cache and ID-map hashes are in `pinned.json`.
3. Run dense retrieval with `retrieve_dense.py` using frozen block shape `[64,1024] @ [1024,5233329]`, lexical doc-ID tie policy, and recorded BLAS thread count; then canonicalize row byte order with `canonicalize_ranking_query_order.py` because raw retrieval emits source-parquet query order while frozen artifacts are sorted lexically by `query_id`.
4. Build/search the Anserini index using `run_anserini_search.sh`; exact control is Porter stemming/default English stopwords, separate `contents` and `title` fields weighted 1/1, BM25 `k1=0.9,b=0.4`.
5. Fuse frozen inputs with `fuse_rankings.py --method normsum --param 0.75 --topk 100`.
6. Validate ranking mechanics before scoring. Score dev/train only during development. Test remains sealed unless the freeze document explicitly releases one final scoring run.

### Concrete full command sequence

From the repository root after fetching inputs:

```bash
# 1. Dense cache (writes data/beir-cohere/hotpotqa/dense-cache)
python benchmark/hotpotqa/build_dense_cache.py \
  --base data/beir-cohere/hotpotqa \
  --out data/beir-cohere/hotpotqa/dense-cache
# Independent rebuild validation on a 125GiB machine produced byte-identical embeddings/id-map
# (direct cmp pass), but cost is material: 12:04.55 wall including input custody hashing,
# 127.954s inside the script's post-scan timer, and 22.67GiB peak RSS. Do not present cache
# construction as lightweight; the output embedding matrix alone is about 20GiB uncompressed.

# 2. Exact dense dev; train may use four frozen contiguous parts
python benchmark/hotpotqa/retrieve_dense.py \
  --split dev --out-prefix artifacts/beir-dense/dev \
  --query-block 64 --blas-threads 16
# query_block is part of the numerical contract, not merely throughput tuning: float32 BLAS
# reduction order is batch-shape-dependent. Independent probing of the same first score showed
# 0.11384288966655731 in the frozen [64,1024] shape vs 0.1138429120182991 in a [1,1024]
# single-query shape (2.2351741790771484e-08 difference). Byte-exact reproduction requires
# the frozen block shape above; single-query latency measurements are not byte-exact artifact
# reproduction semantics. Even with shape fixed, low bits can in principle depend on BLAS
# implementation/version/threading; the frozen config records thread count, but not a complete
# BLAS build identity. Treat byte-exact dense regeneration as environment-sensitive forensic
# evidence, not a portable floating-point axioms claim.
# retrieve_dense emits queries in source-parquet row order; the frozen byte artifacts are
# canonical lexical query_id order. Canonicalize before byte comparison, preserving the
# validated within-query rank order exactly.
python benchmark/hotpotqa/canonicalize_ranking_query_order.py \
  --input artifacts/beir-dense/dev.topk.jsonl \
  --output artifacts/beir-dense/dev.canonical-topk.jsonl \
  --meta artifacts/beir-dense/dev.canonicalize-meta.json
bash benchmark/hotpotqa/run_dense_parallel.sh \
  train artifacts/beir-dense/train 85000 4 64 8
# The parallel train merger concatenates ascending query-start parts, still source-parquet
# order rather than canonical lexical artifact order. Canonicalize train the same way before
# byte comparison.
python benchmark/hotpotqa/canonicalize_ranking_query_order.py \
  --input artifacts/beir-dense/train.topk.jsonl \
  --output artifacts/beir-dense/train.canonical-topk.jsonl \
  --meta artifacts/beir-dense/train.canonicalize-meta.json

# 3. Anserini collection/topics/index
python benchmark/hotpotqa/prepare_anserini.py \
  --base data/beir-cohere/hotpotqa \
  --out data/anserini-hotpotqa --shards 8
java -cp "$ANSERINI_JAR" io.anserini.index.IndexCollection \
  -collection JsonCollection \
  -input data/anserini-hotpotqa/collection-sharded \
  -index data/anserini-hotpotqa/index \
  -generator DefaultLuceneDocumentGenerator \
  -threads 8 -storeDocvectors -fields title

# 4. Anserini dev/train BM25 controls
bash benchmark/hotpotqa/run_anserini_search.sh \
  dev artifacts/anserini-hotpotqa/bm25-dev 100 16 bm25
bash benchmark/hotpotqa/run_anserini_search.sh \
  train artifacts/anserini-hotpotqa/bm25-train 100 16 bm25

# 5. Frozen fusion
python benchmark/hotpotqa/fuse_rankings.py \
  --dense artifacts/beir-dense/dev.topk.jsonl \
  --bm25 artifacts/anserini-hotpotqa/bm25-dev.topk.jsonl \
  --method normsum --param 0.75 --topk 100 \
  --out-prefix artifacts/beir-hotpotqa-fusion-anserini-dev
```

`prepare_anserini.py` writes only train/dev topics by default; `--include-test` is forbidden until explicit freeze release. `ANSERINI_JAR` must point to the Anserini 0.25.0 fatjar. Train dense parallel output is byte-sensitive to the frozen contiguous part boundaries and BLAS settings; the single most important semantic invariants are original string IDs, float32 blocked dot product, score-descending ordering, lexical doc-ID tie-breaks, and full-row boundary-tie resolution.

The copied retrieval scripts preserve the research harness path conventions (`data/beir-cohere/hotpotqa`, `artifacts/...`) and are included for exact auditability. Integrators may move them behind cleaner CLI wrappers but must not change semantics, hashes, tie policy, or split custody.

## Frozen result references

See `expected/dev-summary.json` for the dev control/graph summary. These are references, not tunable targets. Negative outcomes and control losses are part of the benchmark record and must not be removed.
