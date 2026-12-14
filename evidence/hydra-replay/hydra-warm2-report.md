# HydraDB alpha075-depth1000 replay and warm recomputation report

Private measurement evidence; HotpotQA dev only; no test access; no qrels in generation paths.

## Real HydraDB alpha075-depth1000 replay

Verdict: exact parity on the bounded real-HydraDB replay contract.

- Namespace: `alpha075d1k-hydra-v1`
- Input ranking rows SHA256: `ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524`
- Ingested minimal sufficient bounded-24 subgraph: 10,768 anchors, 60,305 node rows, 92,270 edge rows, zero relation deduplication, zero ingest errors
- Endpoint verification: zero bad endpoints in 10,768 anchors, max attempts 1
- Order validation: 0 missing, 0 duplicate, 0 schema-bad order keys
- Sample150: 150/150 same rankings, evidence, and status; zero mismatches
- Full dev: 5,447/5,447 same rankings, evidence, and status; zero mismatches
- Full rank-consistent rankings SHA256 exactly matched the pinned reference: `7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36`
- Evidence semantic check: zero mismatches across 5,447 queries against reference evidence SHA256 `0f53a1ae52d615fc761c2e3033a1960182479661a5dc53910394b02652cc93b6`
- Total replay wall time: 396.27022654400207 seconds, including 106.75940936299958 seconds explicit edge scan and 130.12509057900024 seconds ingest

Limitations preserved: corpus lowered text remains local to `fetch()`; the replay ingests the minimal sufficient bounded-24 edge-prefix union rather than the full corpus mention graph; edge existence is verified by endpoint scans rather than edge-id equality.

Manifest defect disclosure: the generated manifest's input `description` field incorrectly says "frozen fusion dev top100 baseline input" because the parameterized script was patched after the process started. The actual input path and SHA256 are correct for the alpha075 depth-1000 fusion rows, and all rank/evidence validation used that input.

## Warm recomputation byte/metric reproducibility

Verdict: exact output reproducibility, with latency explicitly not pooled.

Across original fulldev, warm1, and warm2:

- Every compared ranking artifact hash is exact after legacy `dense_bge` -> `dense_cohere_embed_english_v3` label normalization.
- Semantic metrics are exactly equal after removing scorer wall-time metadata and applying the same label correction.
- qrels custody is identical: SHA256 `64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439`, 5,447 dev queries.
- Metrics bytes differ only because wall-time metadata and corrected arm labels differ; no semantic score difference exists.

Latency interpretation:

- fulldev total orchestration: 386.309 seconds
- warm1 total orchestration: 879.529 seconds
- warm2 total orchestration: 927.619 seconds, contaminated by concurrent same-depth control and HydraDB jobs; valid for byte/metric reproducibility only
- no p50/p95 warm-latency claim is made from these runs; at least one additional uncontended warm repetition is required before percentile language

## Same-depth matched-slot control context

The same-depth deep lexical control remains statistically indistinguishable from graph-off, while matched-slot graph beats matched-slot deepcontrol by +0.587861 nDCG@10 percentage points [+0.501843,+0.676051]. Graph truncation cost is preserved. The exact real-HydraDB replay above rules out a memory-vs-HydraDB implementation divergence for the measured alpha075-depth1000 graph-on output under the bounded replay contract; it does not by itself prove a causal mechanism beyond the controlled comparisons already reported.
