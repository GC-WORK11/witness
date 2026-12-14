# HotpotQA dev reproduction closure

This directory contains the exact dev-only reproduction path for the alpha=.75 depth-1000 normsum baseline, graph-on arm, same-depth lexical control, matched-slot sensitivity, strict scorer, per-query verification payload, and real-HydraDB replay hooks.

## Organizer requirement and eval entry point

The organizer requirement is:

> “Pick a public benchmark for your use case, with real documents, gold answers and an official test split. Beat vector RAG on the same text with the same LLM. Report accuracy, plus cost and latency per question. `make eval` should rerun every number.”

This reproduction uses public HotpotQA with real documents, gold dev answers/qrels, and an official test split. The official test split remains sealed in this lane; current evidence is dev-only and must not be represented as test performance. `eval` in `benchmark/Makefile.hotpotqa-reproduce` regenerates and verifies the strict retrieval-effect numbers from a fresh checkout, including dense/graph-off, dense/graph-on, hybrid/graph-off, hybrid/graph-on, same-depth control, matched-slot arms, strict metrics, paired bootstrap intervals, paired BOTH@10 win/loss/tie counts, and per-query payload recomputation. HydraDB replay is a separate target because it requires an external service endpoint/token.

End-to-end answer accuracy, cost, and latency per question remain blocked until a verified same-LLM provider entitlement exists. Retrieval-only evidence must not be reported as same-LLM answer accuracy. Local neural inference is off by explicit project constraint.

**Compliance boundary:** this artifact therefore does **not** yet satisfy the complete organizer end-to-end requirement. It satisfies the reproducible public-benchmark retrieval-effect portion only; answer accuracy, per-question reader cost, and per-question reader latency are explicitly blocked rather than fabricated. The BEIR query parquet used for retrieval contains query text and embeddings, not answer strings; gold-answer custody must be integrated from the public HotpotQA distribution before any future reader evaluation.

## Custody and split policy

- Dev only. Test inputs are never downloaded, opened, retrieved, scored, or compared.
- Corpus parquet and dev query parquet are generation inputs.
- Dev qrels are scoring-custody inputs only. Generation scripts do not accept qrels paths, and the bounded smoke keeps qrels outside the generation tree.
- Train acquisition is optional and off by default. No training or tuning on eval/dev is part of this reproduction.
- Raw corpus rows, embeddings, qrels, Java jars, derived indexes, HydraDB tokens, machine-local absolute paths, and machine-local ports are not committed in this reproduction folder. Frozen derived ranking/scoring evidence required for lightweight verification is vendored under `benchmark/evidence/`; the HotpotQA frozen-ranking evidence is large by design.
- Dense vectors are the precomputed Cohere `embed-english-v3` BEIR vectors from `CohereLabs/beir-embed-english-v3` revision `f018922a46a51388348a307ec2fef28019a33026`. Legacy artifacts that say `dense_bge` are naming errors; interpret them as `dense_cohere_embed_english_v3` unless the artifact itself proves otherwise.

## Corrected method boundary

The previous canonical fragment was methodologically wrong: it retrieved depth500, truncated dense and BM25 to top100 before normsum, and used a depth500 continuation. That procedure cannot generate the measured alpha=.75 depth-1000 artifacts and must not be used for comparison.

The corrected targets here:

1. retrieve exact dense dev depth1000;
2. retrieve exact BM25 dev depth1000;
3. min-max normalize each channel over its full depth1000 rows;
4. fuse with normsum alpha=.75;
5. truncate only after fusion to the final top100 answer list;
6. construct the same-depth lexical control pool from the full depth1000 fused order, not from calibrated extrapolation.

`build_calibrated_deep_fusion.py` remains in the tree only as the documented legacy negative/continuation artifact. Its own contract is first-100 frozen affine normalization extrapolated without clamping; it is not the same-depth control and is not used by the corrected alpha075-depth1000 target.

## Setup

```bash
make -f benchmark/Makefile.hotpotqa-reproduce setup-python
```

`benchmark/requirements.txt` pins the Python packages used by the reproduction/scoring/Hydra replay path. Use Python 3.11+ for consistency with the application validation environment. Java 17 is required for Anserini. The full retrieval path is CPU-only; a GPU is not required.

The Java/Lucene dependency is exact-by-hash: `prepare_anserini_runtime.py` accepts or downloads `pyserini-0.25.0-py3-none-any.whl` SHA256 `d807cfd8ea7c6e24b6f7ecd3f80d7dac64698b039abfc65ca10d194f6d49bd0b` and extracts `anserini-0.25.0-fatjar.jar` SHA256 `2fd149f56449de22993be8cd4dca6a77c78898c35422a0725ed03cccf71cd821`.

## Acquisition

```bash
make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-acquire
```

Default atomic acquisition downloads only corpus shards, dev queries, and dev qrels for scoring custody from the pinned public dataset revision. Every file is hash-checked before use; exact existing files are reused; replacements are copied through a same-directory temporary file and atomically renamed. The manifest records `test_accessed:false` and qrels isolation. `--dry-run` performs no network access.

## Bounded clean smoke

```bash
make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-reproduce-smoke
```

The smoke uses 600 synthetic non-benchmark documents and 4 synthetic queries. It is a mechanics/interface test only and not effectiveness evidence. It validates retrieval, graph construction, fusion, graph intervention, deep control, matched-slot mechanics, strict scoring, and qrels isolation. The corrected clean-directory validation run passed 20/20 steps in 7.82s.

If a pinned pyserini wheel is already locally available:

```bash
make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-reproduce-smoke \
  PYSERINI_WHEEL=/path/to/pyserini-0.25.0-py3-none-any.whl
```

## Exact full-dev generation and verification

Generation:

```bash
make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-generate-full-dev
```

Generation plus fail-closed exact-output verification:

```bash
make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-reproduce-full-dev
```

`hotpotqa-reproduce-full-dev` is intentionally strict. It verifies these full-dev reference hashes:

- dense depth1000 rows `0f8c0a8bdc78fe74780d8fdc3cabdcc13b70d24d04a366f52e9e3d645d0d97c2`
- BM25 depth1000 rows `7289a8eaf252fc2991593a1b6e450b364c72d940bd24a1a7e2872c48f99e7c9c`
- alpha075 depth1000 graph-off exact copy `ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524`
- alpha075 depth1000 graph-on rank-consistent `7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36`
- true depth1000 full fusion `2ee823904c29a13b5fdc9b421870d9a9e63c0b808053f2dd7860523dc07f1f86`
- true same-depth control pool `eb2cd322fd37098497e46851b69cfc6dbbd92a1b97877e502f8e44062f8b1d54`
- same-depth deep-control ranking `407b324f1caa9816a2f7c4327789fb21704ccc4db915a45811ce833821ff79f8`

Strict scoring must also reproduce graph-off nDCG@10 `75.07458921228172` percent and graph-on nDCG@10 `75.78390034416695` percent. Exact byte equality is claimed only where these checks pass; semantic equality and byte equality are separate.

## Per-query verification payload

`benchmark/evidence/hotpotqa-alpha075-depth1000-perquery-v2/` contains:

- graph-off ranks, SHA256 `ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524`
- graph-on rank-consistent ranks, SHA256 `7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36`
- dev qrels, SHA256 `64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439`
- strict scorer and shared fail-closed validator
- pinned payload requirements (`numpy==2.2.6`, `pyarrow==25.0.1`)
- clean-room recomputation proof

Verify the bundled payload with:

```bash
make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-verify-alpha075-perquery
```

The independent clean-room proof recomputed 5,447×100 rows for both arms and exact nDCG@10 75.07458921228172 → 75.78390034416695 percent.

## Real-HydraDB replay

The replay scripts are portable and parameter-driven. They contain no machine-local absolute path, token, or fixed port. Start a real HydraDB-compatible bolt endpoint separately, then run:

```bash
make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-hydra-alpha075d1k-replay \
  HYDRA_TOKEN_PATH=/secure/path/to/token \
  HYDRA_BOLT_URL=bolt://<host>:<port> \
  HYDRA_NAMESPACE=hpqa-alpha075d1k-replay
```

The target ingests the minimal bounded-24 subgraph, verifies endpoints and explicit forward/reverse order provenance, compares a 150-query sample first, then compares all 5,447 dev queries. It fails closed unless the rank-consistent output exactly matches SHA256 `7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36` and evidence semantics match the reference evidence.

The completed real-HydraDB replay in the measurement workspace achieved 5,447/5,447 same rankings, evidence, and statuses with zero mismatches. Hydra manifest SHA256 `31f2a0cdeadcec1ea58e2cea98b905ef9c317f488fb162a3ee9151eed1555de4`.

## GPU receipts for accelerated controls

`gpu_receipts.py` wraps any pinned GPU-accelerated control and writes timestamped `nvidia-smi` samples plus a machine-readable summary with GPU UUID, utilization, memory, command lifetime, return code, and artifact hashes. GPU presence alone is not evidence. Every future GPU-accelerated control must be run through this wrapper or an equivalent receipt mechanism. The corrected depth1000 reproduction target itself is CPU-only and therefore does not claim GPU latency.

## Measured effectiveness facts and signed effect

For the corrected same-depth alpha075-depth1000 lane:

- graph-off nDCG@10: 75.074589 percent
- graph-on nDCG@10: 75.783900 percent
- matchedslot graph − matchedslot deepcontrol: +0.587861 nDCG@10 percentage points, CI95 [+0.501843,+0.676051], significant
- matchedslot truncation cost relative to untruncated primary graph: +0.11088 nDCG@10 percentage points, +0.587479 coverage@10 percentage points, +0.302919 recall@10 percentage points
- matchedslot positions applied counts: 4,024 queries with no substitution, 742 with position 8 only, 681 with positions 8 and 9; 493 queries disclose graph-substitution truncation
- graph-off exact copy versus deepcontrol primary difference was −0.01057 nDCG@10 percentage points, inconclusive

- paired BOTH@10 graph versus exact dense: 546 wins, 69 losses, 4,832 ties; net +477 (dense 2,719 → graph 3,196)
- paired BOTH@10 graph versus hybrid graph-off: 224 wins, 20 losses, 5,203 ties; net +204 (hybrid 2,992 → graph 3,196)
- paired BOTH@10 dense-graph versus exact dense: 289 wins, 30 losses, 5,128 ties; net +259 (dense 2,719 → dense graph 2,978)
- independent rescore, one scorer and 2,000 clustered bootstraps: dense copy SHA prefix `7b7a7c52` nDCG@10 72.3271/BOTH 2,719; dense graph SHA prefix `df6307ec` nDCG@10 73.19265/BOTH 2,978; hybrid SHA prefix `ee9d8287` nDCG@10 75.07459/BOTH 2,992; hybrid graph SHA prefix `7470189a` nDCG@10 75.78390/BOTH 3,196; graph versus dense +3.45684 nDCG@10 percentage points CI95 [+3.19968,+3.73058]
- the primary graph mechanism only replaces zero-based ranks 8/9 (1-based ranks 9/10), so @2 gains are impossible by construction and must not be implied

The sign of the matchedslot graph-minus-control effect is positive and its interval excludes zero. This is not a broad superiority claim: it is a controlled dev-only comparison under the frozen replacement mechanism and exact same-depth lexical control.

## Losses and non-wins that must remain visible

These are benchmark evidence constraints, not optional editorial choices:

- v5 dense shuffled and random-tail controls lose to frozen dense: −0.0876 and −0.3107 nDCG@10 percentage points respectively.
- v6 fusion shuffled and random-tail controls lose to frozen fusion: −0.0736 and −0.0903 nDCG@10 percentage points respectively.
- The older calibrated deep control did not significantly beat frozen fusion: −0.0199 nDCG@10 percentage points, CI95 [−0.0606,+0.0203].
- The older calibrated continuation extrapolates negative normalized values in deep ranks for all 5,447 full-dev queries; that limitation is one reason it is not the corrected same-depth control.
- Matched deep-control deficits are disclosed in ledgers rather than padded with ineligible candidates.
- Same-LLM answer-quality parity is absent and currently blocked: no verified zero-cost exact provider model/version entitlement has been established, and local neural inference is explicitly off. These retrieval/graph metrics do not establish downstream answer parity or accuracy, and no such claim is licensed.
- Product/application benchmark comparisons must preserve negative cases and must not convert retrieval evidence into product or LLM outcome claims.

## End-to-end and reader predeclaration requirements

Before any same-LLM/end-to-end evaluation, the following are predeclared and frozen:

- same explicit per-document budget for all arms covering all 10 ranks including ranks 9/10;
- preserved ranking order and per-query accounting of actual truncations;
- exact text sent to the reader recorded per query;
- gold-answer mapping and abstention handling predeclared;
- frozen branch/config for everything measured;
- raw reader request/response, error, refusal, latency, and cost/unit logs preserved;
- no dev/test tuning.

A train-only research direction may be predeclared separately: joint path reranking optimizing the top-2 supporting pair, candidate pairs including graph+base, rewards for specific bridge/query facets jointly, penalties for redundant pairs, and a score-matched nongraph pair control. It is train-only selection with no dev tuning and no test access.

## Personal-track benchmark protocol boundary

The personal-track protocol requires independent query lock, chronological source revisions and withdrawals, equal input access including metadata updates, comparison against strongest updated vector pipeline, hybrid, simple exact set join/SQL, and brute-force fresh answer; count false unchanged, stale citations, newfound answers, surviving answers, and per-event cost. Real visitor input/refs must be shown, with no seeded winner. This HotpotQA artifact does not satisfy or replace that personal-track protocol.

## Timing/resource boundaries

- Full-dev original generation total was 386.309s in the measured workspace. Warm1 and warm2 recomputation totals were 879.529s and 927.619s while the machine was contended by concurrent heavy jobs. Those warm timings validate byte/metric reproducibility but are excluded from clean latency claims.
- Network acquisition time is excluded.
- Timing metadata inside rankings/configs is observational. Exact-output verification depends on content hashes and strict metrics, not wall time.
- A clean uncontended warm benchmark repetition remains outstanding and is not hidden.
- The Castorini reference flat BGE+BM25 result of 76.58 nDCG@10 uses HotpotQA test, depth1000, min-max equal weights, and RRF k=60. It is cross-split incompatible with these dev results and must never be numerically ranked against them.

## Resource envelope

Measured on the child-D Ubuntu machine (32 CPU cores, 128GB RAM; Tesla T4 present but unnecessary for this CPU path). Budget at least 50GB free after acquisition, preferably 100GB. Dense retrieval memory-maps vectors and processes blocks of 64 queries, but the full path was not validated below 128GB RAM.

## Exactness boundaries

- Dense retrieval semantics: float32 blocked dot product, final partial query block allowed, score descending then lexical original document ID ascending, full-row scan for boundary ties.
- Canonical corpus order: shard filename order, parquet row-group order, row order.
- Canonical dev query order: dev parquet row order.
- Lowercase corpus transform: exactly `title.lower() + " " + text.lower()` using Python Unicode `str.lower`; no tokenization or other normalization.
- Mention edges emit forward/reverse order keys by construction. Forward keys are emitted mention-edge positions within source; reverse keys are incoming-edge arrival order under canonical source scan then forward key.
- Replacement semantics are exact zero-based positions 8 then 9: `result[8]=target`, `result[9]=target`; ranking length remains 100 and there is no tail eviction.
- Deep control matches graph substitution cardinality where eligible candidates exist. Deficits are disclosed, not padded.
- Byte hashes and semantic hashes are separate. A warm/contended rerun can prove exact byte reproducibility without being admissible as a clean latency measurement.
