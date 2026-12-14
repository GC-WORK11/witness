# Ingestion-cost measurement: spaCy noun chunks vs CPU passage embeddings

## Public reproducibility status

**Custody repair is still required before citing these numbers as reproduced evidence.** Summary, validation, and measurement-config JSON artifacts have now landed, but `prepare_sample.py`, `summarize_results.py`, `validate_outputs.py`, `environment/setup-commands.sh`, environment facts, deterministic sample/manifest inputs, raw passage/batch timing JSONL, and `SHA256SUMS` are still absent from the public checkout. The published commands therefore cannot run as written. The numbers below are internally consistent artifact summaries pending custody repair, not outsider-reproduced evidence. Also note the scope boundary already documented below: spaCy noun-chunk extraction is not the current independent benchmark graph scan; the scan uses a capitalized-phrase regex.

**Primary result of the full run (`results/full`, 1,200 measurement passages):**
on this single-thread CPU configuration, minimal spaCy noun-chunk extraction cost
**9.031 ms/passage mean** (p50 8.851, p95 11.535). Local small sentence embedding
cost was **26.238 ms/passage mean** for `all-MiniLM-L6-v2` (**2.91×** the spaCy
mean) and **53.361 ms/passage mean** for `bge-small-en-v1.5` (**5.91×**). These
are not universal constants; they are measurements of the exact sample, models,
batching, hardware, and thread budget documented below.

A smoke run (`results/smoke`, 32 measurement passages) completed first and passed
structural validation. The full run also passed validation; see
`results/*/validation.json`.

## Full-run timing table

All values are milliseconds per passage using wall time. CPU time is recorded in
the same artifacts and is essentially identical here because the measurement was
configured for one intra-op CPU thread. Batched rows are **batch-amortized**:
batch elapsed time divided equally across the passages in that joint batch.
`single_call` spaCy rows are true individual-passage timings.

| method | timing basis | batch | n | mean | p05 | p50 | p95 | min | max | total wall s | passages/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| regex capitalized-phrase reference | batch-amortized | 16 | 1,200 | 0.022 | 0.017 | 0.022 | 0.026 | 0.013 | 0.027 | 0.026 | 46,368 |
| **spaCy noun chunks, minimal pipe** | batch-amortized | 16 | 1,200 | **9.031** | 6.554 | **8.851** | **11.535** | 5.569 | 13.778 | 10.838 | 110.7 |
| spaCy noun chunks, single call | individual | 1 | 1,200 | 12.143 | 5.361 | 11.181 | 22.357 | 3.267 | 44.351 | 14.572 | 82.3 |
| spaCy noun chunks, full default pipeline | batch-amortized | 16 | 1,200 | 19.940 | 14.558 | 19.522 | 25.973 | 13.335 | 28.775 | 23.928 | 50.2 |
| **embedding: all-MiniLM-L6-v2** | batch-amortized | 16 | 1,200 | **26.238** | 10.221 | **22.844** | **56.438** | 5.820 | 62.261 | 31.485 | 38.1 |
| **embedding: BGE-small-en-v1.5** | batch-amortized | 16 | 1,200 | **53.361** | 18.362 | **43.949** | **127.311** | 11.050 | 234.928 | 64.033 | 18.7 |

Mean-ratio table, using the corresponding rows above:

| extraction method | embedding method | embedding mean / extraction mean |
|---|---|---:|
| spaCy minimal pipe | all-MiniLM-L6-v2 | 2.905× |
| spaCy minimal pipe | BGE-small-en-v1.5 | 5.908× |
| spaCy single call | all-MiniLM-L6-v2 | 2.161× |
| spaCy single call | BGE-small-en-v1.5 | 4.394× |
| spaCy full default pipe | all-MiniLM-L6-v2 | 1.316× |
| spaCy full default pipe | BGE-small-en-v1.5 | 2.676× |

The machine-readable distributions are in:

- `results/full/summary.csv` — flat quantile/throughput table
- `results/full/summary.json` — nested distributions, ratios, environment, caveats
- `results/full/passage-timings.jsonl` — 7,200 passage-level rows (1,200 passages × 6 methods)
- `results/full/batch-timings.jsonl` — 1,575 raw batch rows (75 batches for each batch-16 method; 1,200 singleton batches for single-call spaCy)

### 32-thread sensitivity, not the primary comparison

`results/full-t32` repeats the full run with `torch_num_threads=32` (still batch
16, one Python process, `torch_interop_threads=1`). Mean wall time did **not**
improve for these small CPU batches, though the tail shape changed:

| embedding method | t1 mean / p50 / p95 ms | t32 mean / p50 / p95 ms | t32 process-CPU mean ms/passage |
|---|---:|---:|---:|
| all-MiniLM-L6-v2 | 26.238 / 22.844 / 56.438 | 28.735 / 28.355 / 33.453 | 815.551 |
| BGE-small-en-v1.5 | 53.361 / 43.949 / 127.311 | 53.737 / 52.900 / 62.688 | 1,531.749 |

The huge process-CPU numbers aggregate all worker threads and can include
coordination/waiting as well as useful work, so they are not isolated useful-core
cost. This sensitivity is not a multiprocess scaling study; it simply documents
that naively raising intra-op threads did not reduce mean wall time here. The
single-thread run remains the controlled primary comparison.

## Extraction output and memory-relevant statistics

| method | mean outputs/passage | p50 outputs | p95 outputs | mean unique outputs | mean output surface chars | notes |
|---|---:|---:|---:|---:|---:|---|
| regex reference | 9.827 | 9 | 20 | 9.008 | 141.0 | capitalized phrases only; no title-map lookup |
| spaCy noun chunks | 21.913 | 19 | 45.05 | 20.306 | 296.5 | mean spaCy token count 93.109/passage |
| either embedding model | 1 vector | 1 | 1 | — | — | 384 float32 dimensions = 1,536 bytes/passage vector payload |

For 1,200 passages, the raw float32 embedding vector payload is 1,843,200 bytes
per model before compression, indexing metadata, ids, or storage overhead. This
does not include model weights. For comparison, read-only inspection of the first
existing dense-cache corpus row (`analysis/dense-cache-facts.json`) shows an
inspected Cohere vector of dimension 1,024, or 4,096 bytes/passage as float32
before overhead; that memory fact is about the cached vectors, not a measured
encoding cost. The
full measurement process peak RSS recorded in `results/full/measurement-config.json`
was about 1.05 GB cumulative after loading the spaCy model and both embedding
models in one Python process; it is not a per-model memory measurement.

## Train-only sample and leakage controls

The BEIR/Cohere HotpotQA corpus used by the existing dense-cache harness is an
unsplit corpus. To honor the train-only requirement instead of silently sampling
that unsplit corpus, this measurement uses reconstructed context passages from
the **original HotpotQA train split only**:

- source dataset: Hugging Face `hotpotqa/hotpot_qa`, revision
  `1908d6afbbead072334abe2965f91bd2709910ab`, config `distractor`, split `train`
- input shards: only `distractor/train-00000-of-00002.parquet` and
  `distractor/train-00001-of-00002.parquet`
- columns read: **only `context`**; answer/supporting-fact/id/question columns in
  the train parquet were not selected or read by the preparation script
- validation/test/qrels files: **never downloaded, opened, read, or used**
- train rows read: 90,447
- context occurrences: 899,667
- unique exact `(title, reconstructed_text)` passages: 483,696
- measurement sample: 1,200 passages, plus 32 distinct warmup-only passages
- selection seed: `20251214`
- selection algorithm: sort unique passages by content SHA256; compute
  `SHA256(b'witness-ingestion-cost-selection-v1\0' + decimal_seed + b'\0' + content_digest_bytes)`;
  sort ascending by that selection key; take the first 1,232; first 32 are warmup-only
- passage text reconstruction: concatenate each context entry's sentence strings
  exactly as stored; title is metadata and is **not** included in timed text

Measurement-sample length distribution:

| measure | min | p05 | p25 | p50 | p75 | p95 | max | mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| characters | 51 | 145.0 | 286 | 423 | 605.25 | 947.65 | 1,983 | 475.415 |
| UTF-8 bytes | 51 | 145 | 288 | 425 | 609.25 | 950.5 | 1,993 | 477.594 |
| whitespace tokens | 9 | 24 | 46 | 69.5 | 98.25 | 155.05 | 316 | 77.803 |

For context, unique-pool length distribution is mean 479.960 chars, p50 430,
p95 977, max 8,237. The measurement sample is therefore close to the unique-pool
center but does not include the extreme tail above 1,983 chars.

## Measurement implementation

### spaCy noun-phrase extraction

The primary spaCy method loads `en_core_web_sm` with `ner` and `lemmatizer`
disabled because `doc.noun_chunks` requires tokenization, POS/tagging, and
dependency parsing, not NER or lemmatization. Enabled components:

`tok2vec, tagger, parser, attribute_ruler`

The timed operation is the complete `nlp.pipe(..., batch_size=16, n_process=1)`
pass **plus materialization** of each noun chunk as `(text, start_char, end_char)`.
The full-default-pipeline row leaves `lemmatizer` and `ner` enabled as a
sensitivity measurement. The single-call row uses one `nlp(text)` call per
passage.

### Embedding generation

The measured embedding operation is `SentenceTransformer.encode` on CPU with:

- dynamic padding
- float32 output converted to numpy rows
- model-native pooling and normalization
- batch size 16
- length-descending batching by character count, matching the length-sorting
  behavior used by `sentence-transformers` to reduce padding waste
- tokenization included in the timed region
- no prompt prefix/suffix

Truncation follows model configuration. `all-MiniLM-L6-v2` has max sequence
length 256; **35 of 1,200 measurement passages (2.9167%) would exceed that and
were truncated**, losing 1,781 tokens total. `BGE-small-en-v1.5` has max sequence
length 512; **0 passages were truncated**. See `analysis/tokenization-stats.json`
and `analysis/tokenization-per-passage.jsonl`.

### Existing benchmark graph script fact

The existing HotpotQA independent graph generator inspected before this work,
`benchmark/hotpotqa/generate_independent_graph.py`, does **not** use spaCy. It
uses a capitalized-phrase regex (`PHRASE_RE`) and then a title map/edge assembly
step. The regex row here copies that regex/filtering logic as a reference but
omits title-map lookup and edge emission. Therefore:

1. the spaCy rows answer the requested spaCy noun-chunk cost question, but
2. they are not the cost of the current independent benchmark graph scan, and
3. the regex row is not semantically equivalent to spaCy noun chunks.

## Hardware, threads, and software

Full details are in `results/full/measurement-config.json` and
`environment/pip-freeze.txt`.

- CPU: Intel(R) Xeon(R) Platinum 8259CL CPU @ 2.50GHz, 32 logical CPUs,
  1 thread/core, x86_64, AVX-512 capable
- memory: 125 GiB total
- OS/kernel: Ubuntu 22.04.5 LTS userland; Linux 6.8.0-1060-aws x86_64
- Python: 3.11.18 in `/tmp/witness-ingestion-cost-venv`
- scheduler affinity: all 32 CPUs were available, but computation was configured
  as one process / one intra-op thread
- thread environment: `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`,
  `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`,
  `BLIS_NUM_THREADS=1`, `RAYON_NUM_THREADS=1`, `TOKENIZERS_PARALLELISM=false`
- PyTorch: `torch.set_num_threads(1)`, `torch.set_num_interop_threads(1)`
- spaCy: `n_process=1`
- warm-up: 32 distinct warmup-only passages processed once per method before any
  timed rows; warmup rows are excluded from all measurement distributions

Key versions:

| component | version / revision |
|---|---|
| spaCy | 3.8.21 |
| `en_core_web_sm` | 3.8.0, wheel SHA256 `1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85` |
| torch | 2.9.1+cpu |
| sentence-transformers | 5.7.0 |
| transformers | 4.57.6 |
| numpy | 2.4.6 |
| pyarrow | 25.0.1 |
| `sentence-transformers/all-MiniLM-L6-v2` | revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` |
| `BAAI/bge-small-en-v1.5` | revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` |

## Availability and download facts

Before downloading anything, the local state was inventoried in
`preinstall-inventory.json`:

- spaCy, PyTorch, Transformers, and SentenceTransformers were not installed in
  the inspected Python environments.
- The Hugging Face model snapshots for `sentence-transformers/all-MiniLM-L6-v2`,
  `BAAI/bge-small-en-v1.5`, `BAAI/bge-large-en-v1.5`, and a BGE reranker were
  already present locally. The two small sentence-embedding models were used
  read-only with `local_files_only=True`.
- The actual embedding model behind the existing dense caches is Cohere
  `embed-english-v3`; those benchmark caches contain **precomputed embedding
  vectors**, not a locally runnable encoder. The proprietary API encoder was not
  cached/available locally, no credentials were used, and no attempt was made to
  fabricate its cost.
- HotpotQA train inputs were not already local, so exactly the two public train
  parquet shards above were downloaded. No validation/test/qrels content was
  downloaded. Python packages and the public spaCy model wheel were downloaded
  into a temporary venv outside this repository directory.

## Explicit caveats

1. **Not Cohere cost.** The embedding numbers are local CPU costs for two small
   open sentence-transformer models. They are not the cost, price, latency, or
   quality-equivalent cost of Cohere `embed-english-v3` embeddings used by the
   frozen dense cache.
2. **Not exact BEIR corpus ingestion.** The BEIR/Cohere corpus is unsplit. To
   respect train-only custody, the sample is original HotpotQA train context
   passages. These are similar Wikipedia passages but not a byte-identical random
   sample of the unsplit BEIR corpus used in retrieval.
3. **Batch-amortized distributions.** For batch-16 methods, passages in the same
   batch share the same assigned per-passage time. There are 75 independent batch
   measurements per batch method, not 1,200 independent joint-batch measurements.
   Passage count still governs length/content representativeness. The spaCy
   single-call row is an actual per-passage distribution.
4. **Single-thread primary setting.** This is a controlled single-core cost
   comparison. Passages are embarrassingly parallel, so wall-clock throughput can
   scale with workers/cores for either extraction or embedding; that scaling was
   not measured here. Process CPU time is recorded to expose hidden multithreading.
5. **Exclusions.** Package/model download and installation, one-time model load,
   warmup rows, output writing, indexing, graph edge assembly, title-map lookup,
   storage serialization, network/API latency, and API monetary price are excluded
   from per-passage timings.
6. **Inclusions.** spaCy rows include all pipeline work needed for noun chunks
   plus span materialization. Embedding rows include tokenization, CPU inference,
   pooling/normalization, and numpy conversion.
7. **Regex reference is incomplete by design.** It measures only the regex scan
   and filtering copied from the current graph generator, not lookup/edge output.
   Its tiny cost must not be interpreted as total graph construction cost.
8. **Truncation.** MiniLM truncates 2.9167% of sampled passages at 256 tokens;
   BGE-small does not truncate this sample at 512 tokens. This makes exact model
   configuration part of the comparison.
9. **One-run environment.** Measurements are from one process on one machine at
   one time. They are suitable for order-of-magnitude and distribution comparison,
   not as guaranteed performance on other CPUs, BLIS/PyTorch builds, or batching
   implementations.
10. **Batch size fixed.** The primary batch size is 16 for batched methods. No
   batch-size sweep is claimed; changing batch size, length grouping, padding, or
   multiprocess worker count can change both means and tails.
11. **Fixed method order.** Methods ran in a fixed order in one process (regex,
   spaCy variants, then embedding models). Every method had distinct warmup input,
   but cross-method frequency/cache/allocator ordering effects and run-to-run
   noise are not controlled by a repeated interleaved design.

## Reproduction shape

The exact commands are long; see `environment/setup-commands.sh` for environment
and input acquisition shape. Core measurement commands were:

```bash
# prepare the deterministic train-only sample (uses benchmark/.venv only for pyarrow)
/home/ubuntu/repos/witness/benchmark/.venv/bin/python \
  benchmark/ingestion-cost/prepare_sample.py \
  --input-dir benchmark/ingestion-cost/input/hotpotqa-hotpot_qa-1908d6af/distractor \
  --outdir benchmark/ingestion-cost/sample \
  --measurement-size 1200 --warmup-size 32 --seed 20251214

# measure; embedding-spec values are short_name|model_id|revision|local_snapshot_path
/tmp/witness-ingestion-cost-venv/bin/python benchmark/ingestion-cost/measure_cost.py \
  --sample benchmark/ingestion-cost/sample/hotpotqa-train-passages-measurement1200-warmup32-seed20251214.jsonl \
  --sample-manifest benchmark/ingestion-cost/sample/sample-manifest.json \
  --outdir benchmark/ingestion-cost/results/full \
  --run-label full-n1200-batch16-t1 \
  --batch-size 16 --torch-threads 1 --torch-interop-threads 1 \
  --embedding-spec 'minilm_l6_v2|sentence-transformers/all-MiniLM-L6-v2|1110a243fdf4706b3f48f1d95db1a4f5529b4d41|<local snapshot path>' \
  --embedding-spec 'bge_small_en_v15|BAAI/bge-small-en-v1.5|5c38ec7c405ec4b44b94cc5a9bb96e735b38267a|<local snapshot path>'

/tmp/witness-ingestion-cost-venv/bin/python benchmark/ingestion-cost/summarize_results.py \
  --outdir benchmark/ingestion-cost/results/full
python3 benchmark/ingestion-cost/validate_outputs.py \
  --outdir benchmark/ingestion-cost/results/full --write
```

The smoke command was identical except `--outdir results/smoke`,
`--run-label smoke-n32-batch16-t1-finalcode`, and `--max-measurement 32`.

## Artifact integrity

`SHA256SUMS` is intended to pin every file artifact in this directory except
`SHA256SUMS` itself, including scripts, input shards, sample, raw timing JSONL,
summaries, validation files, environment facts, and this README. That manifest is
currently absent, so this verification is not yet possible. Once repaired, verify
from the repository root with:

```bash
(cd benchmark/ingestion-cost && sha256sum -c SHA256SUMS)
```
