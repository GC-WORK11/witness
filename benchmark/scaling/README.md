# Passage-NP personalized PageRank scaling measurement

> **PUBLIC-REPRODUCIBILITY WARNING:** this directory as currently checked in is a summary report, not a complete custody bundle. The exact measured `witness.fusion` module, raw per-query measurement rows/logs, sample/graph/seed artifacts, superseded archive, and `SHA256SUMS` are absent. Do not cite the latency comparison as independently reproducible until those files or a self-contained regeneration bundle are restored. Even after custody repair, frame it as a warm-service public retrieval call versus a prenormalized scipy propagation reference — not a same-primitive benchmark — with the production memory/setup tradeoff attached.

Generated from measured artifacts at `2026-12-14T18:25:23.706775+00:00`. This README is a report,
not a hand-maintained narrative: tables below are rendered from `data/results/measurement-matrix.json`
and the graph/seed manifests by `scripts/render_readme.py`.

## Custody and split boundary

- Test queries, test qrels, and every test split artifact: **never downloaded, opened, sampled, or scored**.
- qrels of every split: **never opened or used** by this scaling harness. No relevance label is needed for latency measurement.
- Workload queries: **85,000-row train query parquet only**, from the pinned public BEIR/Cohere HotpotQA revision. The measured workload is a deterministic subset of 16 warmup + 128 measured train queries.
- Corpus passages: the pinned public BEIR/Cohere HotpotQA corpus parquet shards already acquired by the existing repository benchmark harness. The corpus is a corpus-level input, not a test split; no test query or qrels file participates in generation.
- Dev was not used. In particular, `data/beir-cohere/hotpotqa-src/hotpotqa/queries/dev.parquet` and `qrels/dev.parquet` were not inputs to this harness.

## Exact measurement environment

Measured on the machine captured in `data/results/environment.json`:

- OS/kernel: Linux-6.8.0-1060-aws-x86_64-with-glibc2.35
- CPU: Intel(R) Xeon(R) Platinum 8259CL CPU @ 2.50GHz; 32 logical CPUs. `lscpu` topology at report render: sockets=1, cores/socket=32, threads/core=1, L3=35.8 MiB (1 instance).
- Memory: 125.79 GiB total, 112.56 GiB available at environment capture.
- Python: `/home/ubuntu/repos/witness/benchmark/.venv/bin/python`, version `3.11.18 (main, Oct 30 2026, 04:39:56) [GCC 11.4.0]`.
- Package versions: numpy 2.2.6, scipy 1.17.1, pyarrow 25.0.1, zstandard 0.25.0, NLTK 3.10.4.
- Measurement-child thread settings: `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`, `BLIS_NUM_THREADS=1`, `PYTHONHASHSEED=0`.
- Load average at capture: [1.43310546875, 1.7431640625, 2.05224609375].
- Top processes by RSS at capture (names only; this is a contention disclosure, not a controlled isolated-machine claim):
  - `python` pid 92344: RSS 7449.8 MiB, 107.0% CPU
  - `devin-desktop` pid 127512: RSS 1257.3 MiB, 46.5% CPU
  - `devin` pid 129667: RSS 532.2 MiB, 1.6% CPU
  - `plasmashell` pid 2581: RSS 394.8 MiB, 0.0% CPU
  - `devin-remote` pid 905: RSS 323.0 MiB, 1.3% CPU

The machine was not isolated or rebooted for measurement. Other processes existed, so these are honest single-machine measurements under the disclosed environment, not clean-room benchmark numbers.

## Input/sample construction

Corpus input is dataset `CohereLabs/beir-embed-english-v3`, config `hotpotqa`, revision
`f018922a46a51388348a307ec2fef28019a33026`. The existing pinned acquisition had already validated the six corpus shard hashes listed in `data/sample/passage-sample-manifest.json`; this harness read only `_id`, `title`, and `text`, not embeddings or metadata.

Passage sampling is deterministic uniform sampling without replacement over all 5,233,329 canonical corpus rows. Canonical order is shard filename order `0000`..`0005`, then parquet row-group order, then row order. For each ordinal `o`, the key is:

```text
SHA256("witness-scaling-hotpotqa-passage-sample-v1" || NUL || little-endian-uint64(o))
```

The 100,000 ordinals with the smallest keys form the maximum sample, ordered by those keys. Nominal corpora are exact nested prefixes at ranks 0..999, 0..9,999, 0..49,999, and 0..99,999. There is no content-, label-, query-, or qrels-dependent selection. Scanning 100,000 rows took 0.946 s with 16 workers after a 7.092 s deterministic key selection; total sample artifact creation took 9.853 s.

Train query custody: `queries/train.parquet`, SHA256 `00ee23b7ded32894a385ee61b6f113a49d1c9ce55ab5540185d1985304542240`, 85,000 rows. Query embeddings were not read. Query workload selection sorts train query IDs by SHA256 in domain `witness-scaling-hotpotqa-train-query-workload-v1` and takes the deterministic prefix.

## Noun-phrase extraction and graph semantics

Noun phrases are not gold linguistic annotations. They are deterministic shallow NP chunks produced by:

1. NLTK 3.10.4 `TreebankWordTokenizer` with an explicit trailing sentence-punctuation split;
2. the pinned `averaged_perceptron_tagger_eng` resource (zip SHA256 `6025f530624335c67d6547d44757b357b4e79bae030a0383e9887a92c1718f0b`);
3. a deterministic scan whose terminal tags are `NN/NNS/NNP/NNPS`, with adjective/cardinal/participle/hyphen modifiers, trailing-modifier trim, lowercase whitespace normalization, leading article/demonstrative stripping, maximum 12 tokens;
4. title and body tagged separately, then their normalized NP sets unioned.

Extraction of all 100k passages took 19.782 s with 16 workers. NP count/passage: mean 11.8045, p50 10.0, p90 22.0, p99 38.0, max 92.0; 3 passages had no extracted NP. There are 545,640 distinct normalized NPs in the 100k sample.

Each graph is an undirected bipartite incidence graph: one passage node per sampled passage, one NP node per distinct normalized NP in that subgraph, and one edge for each distinct passage/NP incidence. Repeated occurrences in one passage collapse to one edge. The scipy reference uses the prenormalized CSR transition transpose `A D^-1`; raw adjacency CSR is also stored for structural validation and any future direct production PPR API, while the measured native `FusionRetriever` construction consumes the exact incidence edge list through the public constructor.

## Graph size and density

| nominal passages | NP nodes | total nodes | undirected incidence edges | directed CSR nonzeros | bipartite density | mean NP/passage | mean passages/NP | max NP passage-degree |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 9,124 | 10,124 | 11,394 | 22,788 | 0.00124879 | 11.3940 | 1.2488 | 49 |
| 10,000 | 73,640 | 83,640 | 116,903 | 233,806 | 0.00015875 | 11.6903 | 1.5875 | 434 |
| 50,000 | 302,282 | 352,282 | 591,996 | 1,183,992 | 0.00003917 | 11.8399 | 1.9584 | 2,236 |
| 100,000 | 545,640 | 645,640 | 1,180,451 | 2,360,902 | 0.00002163 | 11.8045 | 2.1634 | 4,479 |

The graph is sparse but has high-degree generic hubs. At 100k, passage→NP degree percentiles are p50 10.0, p90 22.0, p95 27.0, p99 38.0, max 92.0; NP→passage degree percentiles are p50 1.0, p90 2.0, p95 4.0, p99 18.0, max 4479.0. The largest NP hubs are disclosed in `data/graphs/n100000/graph-manifest.json`; examples include `village` (4,479 passages), `united states` (4,106), and `population` (3,638). Density falls with corpus size because rare NP nodes proliferate; edge count remains close to linear in passages because mean NPs/passage is stable.

## Query seeds

Seed preparation is outside the timed region. Every distinct normalized query NP that exists as an NP node receives raw mass 1.0 and is normalized inside the PPR implementation. If no exact NP matches, the harness uses one deterministic hash-selected passage so the PPR input is nonzero; those fallback cases are explicit:

| nominal passages | exact-NP seeded queries /144 | deterministic fallback queries /144 | mean seed nodes | max seed nodes |
|---:|---:|---:|---:|---:|
| 1,000 | 104 | 40 | 1.542 | 8 |
| 10,000 | 120 | 24 | 2.174 | 11 |
| 50,000 | 130 | 14 | 2.611 | 12 |
| 100,000 | 137 | 7 | 2.750 | 14 |

This is a latency workload seed policy, not a relevance/effectiveness method. It uses train query text only and no labels.

## Measured methods and exact boundaries

Two implementations are reported separately; they are not collapsed into one number:

1. `scipy-precomputed-csr`: harness reference power iteration over the prenormalized scipy CSR transition transpose. Per-query timing includes dense personalization/result vector allocation and power iterations, but not matrix construction or normalization. Dangling mass is redistributed through the personalization vector.
2. `witness-fusion`: the production public API present in `witness-sdk/witness/fusion.py` at measurement time. The measured module SHA256 was `91631f9351022fd5e40be1df92e4650008232edf35733a1c1947d115b1f6e4df`; production mode `fusion-retriever-native-extra-nodes-explicit-seeds`, native heterogeneous `extra_nodes` flag `True`. The stable-poll state recorded 92819 bytes and UTC mtime `2026-12-14T17:54:30.968151+00:00`. The stable-poll status was `stable` after 180.02 s; end-of-run SHA changed during measurement: `False`.

The measured production revision natively supports heterogeneous graphs through the public `extra_nodes` constructor argument. The harness constructs exactly the benchmark graph without changing its transition semantics: constructor passages are precisely the sampled passage nodes (with empty texts), constructor `extra_nodes` are precisely the normalized NP nodes, and both directions of every bipartite incidence edge are supplied. Explicit seed IDs/masses are exactly the prepared workload seeds; no `seed_weights`, embeddings, base pool, reranker, overlay, or lexical query derivation is used. Only passage nodes are retrievable candidates in the native production semantics. Production per-query latency includes public search seed validation, seed normalization, PPR, extraction/sorting of positive-mass passage nodes before depth truncation, and default-depth result construction. The transition matrix is built/cached during warmup, as production caching dictates. That full retrieval-call extraction work is deliberately included rather than optimized away.

This native path preserves the exact bipartite transition matrix and train-query seed workload while removing the prior pseudo-passage semantic mismatch. It is still not a pure isolated PPR-function measurement: it is the full public `FusionRetriever.search(..., lexical_seeds=..., top_k=10, depth=100)` retrieval call. Production memory includes the constructor's joint node namespace, validation dictionaries/edge-merge temporaries, retained edge arrays, matrix cache, and high-water construction peaks; the scipy reference child instead loads an already normalized CSR. Empty passage texts and absent NP lexical surfaces mean lexical inverted-index/text custody, embedding storage/kNN seeding, base-pool fusion, and cross-encoder reranking are outside this measurement.

## Superseded homogeneous-ID adaptation provenance

Before native `extra_nodes` existed, a complete matrix was measured with the homogeneous backward-compatible API by representing NP nodes as pseudo-passages under module SHA256 `0a3394905d0cff921025a0e438e0e504845d1a270130876ed54f0f16c099d75c`. That run was mathematically consistent for propagation, but it did **not** have native passage-only retrieval semantics: NP nodes were retrievable-namespace members, extraction/sorting and constructor memory differed, and its numbers must not be cited as the current/native production result. The complete pre-native harness scripts, config, README, measurement matrix/results, validation artifact, logs, and original checksum file are preserved under `superseded/homogeneous-adaptation-0a3394905d0c/`; its `ARCHIVE-MANIFEST.json` records 92 archived files (excluding the manifest itself) with completeness verification status `True`. Those values are superseded provenance only. **All latency/memory tables below are the fresh native-`extra_nodes` matrix.**

## Latency distributions

Each cell uses 16 warmup and 128 measured distinct train queries. Values are milliseconds for one query call, measured with `time.perf_counter_ns`. These are distributions across distinct query seeds, not repeated means of one query. `peak RSS MiB` is the fresh child process maximum resident set size reported by GNU `/usr/bin/time -v`; it includes Python/scipy runtime, graph loading or production constructor, warmup, matrix cache, and all query calls. It is a whole-process high-water mark, not a steady-state allocation or a measurement of CSR arrays alone. `setup s` is the child's one-time graph load/constructor time before seed loading and warmup; it is excluded from per-query latency but disclosed because the production constructor is substantially more expensive than scipy CSR loading.

### scipy prenormalized CSR reference

| nominal passages | status | measured queries | min ms | p50 ms | p90 ms | p95 ms | p99 ms | max ms | mean ms | peak RSS MiB | setup s | converged | mean iterations |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | ok | 128 | 1.999 | 2.25 | 2.494 | 2.936 | 3.802 | 3.92 | 2.312 | 52.25 | 0.002 | 128 | 28 |
| 10,000 | ok | 128 | 23.665 | 24.467 | 25.582 | 25.872 | 26.56 | 26.658 | 24.609 | 61.766 | 0.006 | 128 | 28 |
| 50,000 | ok | 128 | 234.157 | 240.803 | 248.005 | 258.109 | 277.953 | 288.966 | 242.59 | 90.18 | 0.022 | 128 | 28 |
| 100,000 | ok | 128 | 511.185 | 537.365 | 556.343 | 564.36 | 585.855 | 590.633 | 538.243 | 129.926 | 0.04 | 128 | 28 |

### production `witness.fusion` public API

| nominal passages | status | measured queries | min ms | p50 ms | p90 ms | p95 ms | p99 ms | max ms | mean ms | peak RSS MiB | setup s | converged | mean iterations |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | ok | 128 | 2.41 | 3.177 | 4.214 | 4.611 | 5.01 | 5.286 | 3.382 | 64.141 | 0.136 | 128 | 28 |
| 10,000 | ok | 128 | 28.871 | 29.254 | 30.604 | 31.036 | 31.938 | 32.286 | 29.532 | 174.691 | 1.418 | 128 | 28 |
| 50,000 | ok | 128 | 176.99 | 183.268 | 190.38 | 193.747 | 204.552 | 217.013 | 184.653 | 633.16 | 8.14 | 128 | 28 |
| 100,000 | ok | 128 | 438.036 | 451.766 | 461.162 | 466.884 | 487.123 | 492.01 | 451.635 | 1,162.441 | 17.149 | 128 | 28 |

Raw per-query rows are preserved in `data/results/measurements/n*/<implementation>-perquery.jsonl`, including iterations, residual, convergence, seed kind/count, explicit positive-passage counts, scipy-only positive-NP/total-node reference counts, retrieval status, and top-10 passage masses.

## Structural validation

`scripts/validate_artifacts.py` wrote `data/results/artifact-validation.json` with overall status `True`. It checks contiguous unique sample rows, sorted/unique NP rows, CSR shapes/symmetry/finiteness/positive weights, transition-column mass, edge row counts, seed ranges/roles, and per-query agreement between the scipy reference and the native production path. Because the production constructor reorders IDs internally, exact vector positions are not compared; the validation compares invariant iteration counts, residuals (maximum absolute residual differences below `1e-15` in the validated run), query order, positive-passage counts, exact top-10 passage ID order, and normalized top-passage masses within `1e-10` at each size. It also verifies that all production cells used the same `fusion.py` SHA256 and the native `extra_nodes` production mode. That validates that the native public-API path propagated the same bipartite graph and seed masses while correctly restricting retrieval candidates to passages.

## Observed scaling behavior — no extrapolation

The following adjacent-interval log-log slopes are descriptive of exactly the measured points only. They are not asymptotic proofs and are not predictions for 200k, 1M, or the full corpus.

| implementation | interval | mean-latency log-log slope vs passages | peak-RSS log-log slope vs passages | incidence-edge log-log slope vs passages |
|---|---|---:|---:|---:|
| `scipy-precomputed-csr` | 1,000→10,000 | 1.0271 | 0.0727 | 1.0111 |
| `scipy-precomputed-csr` | 10,000→50,000 | 1.4218 | 0.2351 | 1.0079 |
| `scipy-precomputed-csr` | 50,000→100,000 | 1.1497 | 0.5268 | 0.9957 |
| `witness-fusion` | 1,000→10,000 | 0.9412 | 0.4351 | 1.0111 |
| `witness-fusion` | 10,000→50,000 | 1.1389 | 0.8001 | 1.0079 |
| `witness-fusion` | 50,000→100,000 | 1.2903 | 0.8765 | 0.9957 |

Interpretation limited to these measurements:

- Incidence edges scale nearly linearly with passages because mean NPs/passage is roughly stable, while total node count grows somewhat more slowly than edge count due shared NP hubs.
- Reference scipy mean latency grows faster than edge count over these four points. This implementation uses dense length-`total_nodes` vectors for personalization, iteration state, convergence subtraction, and dangling redistribution, so each iteration has an `O(total_nodes)` dense-vector cost in addition to `O(nnz)` sparse multiplication. The dense-vector component is part of the measurement, not hidden. Because measured scipy queries converged in the same 28 iterations and vector operations are dense, per-query algorithmic work is mostly seed-count independent; within-size latency spread is therefore primarily memory/cache/system noise plus extraction details, not a relevance/query-difficulty effect.
- The production public API is not uniformly faster or slower than the reference loop across the measured sizes; inspect the per-size table. It includes public retrieval-call work beyond the reference's prenormalized iteration loop and stores production constructor/cache state. In particular, the native path sorts positive-mass passage nodes before truncating to depth. At 100k the measured positive-passage count per query was min 98,446, mean 98446.0, max 98,446 out of 100,000 passage nodes (NP nodes propagate mass but are never candidates), so extraction remains a substantial dense operation in this connected-graph workload. Do not interpret the ratio as a claim about a differently shaped future production API. In particular, the observed small/large-size crossover is descriptive only: production constructor ordering/cache layout and retrieval-call extraction are implementation-specific, while the scipy reference performs no ranking/result construction.
- Peak RSS is dominated by implementation-specific process state and construction temporaries, not merely final CSR bytes. At 100k the raw CSR transition array payload is 29.48 MiB; whole-process peak RSS is necessarily larger. Small-corpus RSS contains a roughly fixed Python/scipy runtime baseline, so the tabulated RSS slopes are descriptive finite-size observations and are especially unsuitable for extrapolation.

## Memory methodology

For every (size, implementation) cell, the parent launches a fresh Python child through `/usr/bin/time -v`. The child writes its own per-query rows and summary; the parent parses `Maximum resident set size (kbytes)` from GNU time. This high-water mark cannot be reset inside a process and includes temporary construction peaks. The exact CSR array payload is separately reported in each graph manifest as data/indices/indptr bytes. No memory value is corrected, extrapolated, or presented as allocator-only memory.

## Failures, blockers, and limits

All 8 matrix cells completed successfully.

Other limits that must stay attached to the numbers:

- No effectiveness, relevance, answer accuracy, retrieval quality, or end-to-end production latency claim is made. This is a graph/PPR scaling measurement only.
- Shallow POS-chunk NPs are heuristic. Different NLP extraction would produce different density and potentially different scaling constants.
- HotpotQA/BEIR passages are short. The largest nominal size measured is exactly 100,000 passages; nothing is extrapolated to the full 5,233,329-row corpus.
- The production API was still being implemented concurrently before the canonical run. The harness therefore polled for file presence/hash stability, records the exact measured module hash, and records whether the file changed during measurement. In the canonical table above `fusion_changed_during_measurement` is `False`; if a regenerated matrix ever shows true, that table is a superseded concurrent revision and must be rerun before citing.
- Fallback seeds are a workload construction choice and are disclosed above. They make timing possible for unmatched queries but do not represent a production retrieval policy.
- The native production measurement uses empty passage texts, no NP lexical surfaces, and explicit seeds, so it does not measure lexical inverted-index construction memory, embedding storage/kNN seeding, base-pool fusion, correction overlays, or cross-encoder reranking.
- Measurements were taken while other processes existed on the machine. The environment snapshot above is part of the result.

## Artifact authority and retained superseded files

The canonical native measurement report inputs are `data/results/measurement-matrix.json`, `data/results/measurement-summary.csv`, `data/results/measurements/n*/`, `data/results/environment.json`, `data/results/artifact-validation.json`, `logs/measure-native-final.log`, and the graph/sample/seed manifests. The complete superseded homogeneous-adaptation canonical run is archived under `superseded/homogeneous-adaptation-0a3394905d0c/` with its own README, scripts, config, results, logs, checksum file, and archive manifest. `data/smoke/`, `logs/smoke-measurements/`, `logs/scipy-smoke/`, `data/results-scipy-smoke/`, `logs/measure-final.log`, and the root copy of `logs/measure-final-consistent.log` are retained preliminary/superseded provenance; they are pinned for custody but are not the cited final native table. `superseded/aborted-native-pre-recurrence-fix/` preserves a deliberately stopped partial native run from while the scipy reference source expression was being corrected to production's damping-propagation form; at the measured damping 0.5 that correction is numerically identity, but the final matrix was nevertheless restarted so every cited cell uses the same final script source.

## Reproduction commands

Use the repository benchmark virtualenv shown above. From the repository root:

```bash
python benchmark/scaling/scripts/bootstrap_nltk.py
python benchmark/scaling/scripts/acquire_train_queries.py
python benchmark/scaling/scripts/select_passages.py --max-passages 100000 --workers 16
python benchmark/scaling/scripts/extract_passage_nps.py --workers 16 --chunk-size 128
python benchmark/scaling/scripts/build_query_workload.py --warmup-count 16 --measure-count 128
python benchmark/scaling/scripts/build_graphs.py --sizes 1000 10000 50000 100000
python benchmark/scaling/scripts/prepare_query_seeds.py --sizes 1000 10000 50000 100000
python benchmark/scaling/scripts/smoke_test.py
python benchmark/scaling/scripts/measure_scaling.py --sizes 1000 10000 50000 100000 --implementations scipy-precomputed-csr witness-fusion --fusion-wait-seconds 1800 --fusion-stable-seconds 180 --fusion-poll-seconds 5
python benchmark/scaling/scripts/validate_artifacts.py
python benchmark/scaling/scripts/render_readme.py
python benchmark/scaling/scripts/make_sha256sums.py
python benchmark/scaling/scripts/make_sha256sums.py --verify
```

`scripts/run_all.py` encodes the same stage order using `config/scaling-config.json`; the measured run invoked stages individually so logs could be inspected after each stage. Runtime dependency caches under `.runtime` and disposable Python `__pycache__` directories are not measurement artifacts. The exact NLTK wheel/resource hashes are pinned in `data/results/dependency-bootstrap.json`; all scripts, configs, data tables, result artifacts, logs, this README, and `SHA256SUMS` inputs are pinned in `SHA256SUMS` except the checksum file itself.
