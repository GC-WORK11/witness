# Full-dev actual-HydraDB-read frozen intervention proof

## Result

The explicit-order HydraDB read path reproduced the frozen proxy intervention exactly on the full BEIR HotpotQA dev input:

- **5,447/5,447 exact rankings**
- **5,447/5,447 exact intervention evidence**
- **5,447/5,447 exact statuses**
- **0 mismatch rows** (`hydra-scale-full-mismatch-log.jsonl` is empty, SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`)
- the rank-consistent scoring file is **byte-identical** to the prior proxy graph arm: SHA256 `849496c09c6cc533febbdc8f099773e748b4dcf30b864309872230615d44ef73`
- semantic evidence comparison against the prior proxy evidence file also had **0/5,447 mismatches**

The deterministic 150-query slice required by the chain was checked first and was exact before the full comparison proceeded: 150/150 rankings, evidence, and statuses, with zero mismatches.

## What was implemented

Every ingested `MENTIONS` edge carries explicit `mention-order-v1` provenance in its nested SelfGraph properties:

- `fwd_order_key`: ordinal in the source document's outgoing mention stream
- `rev_order_key`: ordinal in the target document's incoming mention stream
- `fwd_order_basis` / `rev_order_basis`
- mention surface and span metadata where present in the legacy artifact

HydraDB readback reconstructs outgoing adjacency strictly by `fwd_order_key` and incoming adjacency strictly by `rev_order_key`; it does not use relation-id order or insertion order. Validation found:

- missing order keys: **0**
- duplicate order keys within an adjacency: **0**
- wrong/missing order schema: **0**

For the legacy frozen pickle, these keys were recovered at migration/write time from the ordered list positions because the original extraction did not persist them as standalone fields. This proves the explicit real-HydraDB order contract end-to-end; it does not retroactively prove that the original extractor emitted the keys by construction. Production writers should emit the same keys when mention edges are first created.

## Scale actually ingested and read

The full-dev frozen mechanism does not require the whole mention graph because its candidate policy is bounded at 24 examined valid candidates per query. I materialized the query-independent union of every ordered adjacency row reached before that cutoff for every scanning query:

| quantity | value |
|---|---:|
| dev queries | 5,447 |
| queries reaching graph scan | 3,716 |
| queries abstaining before graph scan (`top10_covers_all`) | 1,731 |
| union anchors touched | 11,063 |
| endpoint document nodes ingested | 62,186 |
| unique directed mention edges ingested | 95,558 |
| edge-row accesses summed over queries | 98,889 |
| valid candidates examined summed over queries | 85,814 |

This subset is exact for the frozen bounded-24 mechanism, not an approximation of it: for each query, every row the mechanism can reach before the cutoff is present in the same explicit order; rows after the cutoff cannot affect the candidate set, tie order, substitutions, or abstention. Extra rows in the union are genuine proxy adjacency rows and are either part of that query's reachable prefix or unreachable tail.

Ingestion used public PyPI `selfgraph==0.3.0` exact IDs/serde and the portable HydraDB binary SHA256 `fc11d93e316fb38393c78ff1dab6882fa660e07458e0e94871d99256dc4e07a2`:

- ingestion wall time: **222.463638 s**
- node rows: **62,186**
- edge rows: **95,558**
- write errors: **0**
- relation-ID deduplication collisions: **0**
- endpoint verification: **11,063/11,063 anchors exact**, zero bad anchors
- maximum verification attempts per anchor batch: **1**
- end-to-end script wall time including frozen pickle load, ingestion, endpoint reads, sample validation, full comparison, and writing outputs: **530.074155 s**

Edges were verified by endpoint scans, not edge-ID equality, consistent with the known HydraDB edge-ID readback caveat.

## Strict scorer results

Scoring used the authoritative strict scorer on rank-consistent scoring copies. Raw rankings are preserved separately; raw substituted rows serialize inserted documents with score `0.0`, so the synthetic `1001-rank` copies are used only to satisfy strict monotonic-score validation while preserving `(query_id,rank,doc_id)` exactly.

| arm | nDCG@10 % | BOTH@10 % | recall@10 % | recall@2 % |
|---|---:|---:|---:|---:|
| HydraDB actual graph | **73.192649** | **54.672297** | **75.316688** | **59.748485** |
| proxy dense+graph | **73.192649** | **54.672297** | **75.316688** | **59.748485** |
| fixed dense | 72.327059 | 49.917386 | 72.966771 | 59.748485 |
| dense shuffled control | 72.239495 | 49.568570 | 72.728107 | 59.748485 |
| dense randomtail control | 72.189475 | 49.366624 | 72.590417 | 59.748485 |
| fixed fusion | **74.538739** | 53.662567 | 75.151460 | **62.116762** |

Paired clustered bootstrap differences for HydraDB actual minus comparator, in percentage points:

| comparison | nDCG@10 diff [95% CI] | BOTH@10 diff [95% CI] |
|---|---:|---:|
| proxy dense+graph | **0 exact** | **0 exact** |
| fixed dense | **+0.865590 [+0.744531,+0.986092]** | **+4.754911 [+4.141358,+5.413837]** |
| dense shuffled | **+0.953154 [+0.841436,+1.069521]** | **+5.103727 [+4.503845,+5.734701]** |
| dense randomtail | **+1.003174 [+0.896468,+1.116227]** | **+5.305673 [+4.711468,+5.933905]** |
| fixed fusion | **−1.346090 [−1.601856,−1.093420]** | **+1.009730 [+0.164144,+1.903367]** |

Thus the actual-read graph arm significantly beats fixed dense and both mandatory substitution controls on primary nDCG@10 and BOTH@10. It remains significantly below fixed fusion on primary nDCG@10 while significantly above fixed fusion on BOTH@10; recall@10 versus fusion is inconclusive (+0.165228 pp, CI crosses zero).

Custody note: the replay receipts referenced here are now in-tree under [`hydra-replay/`](hydra-replay/INDEX.md): the final manifest ships as a labeled public derivative (machine paths scrubbed; the raw bytes sha256 f775abb6 remain in measurement custody per the custody record), plus the original zero-byte mismatch log, with the dense+graph vs hybrid+graph distinction documented.

## Main artifact hashes

| artifact | SHA256 |
|---|---|
| final manifest | `f775abb66313528da92cf68dd82af0585c3322cc0693e5867877685192d2b3c6` |
| explicit edge write set (`hydra-scale-edgeinfo.jsonl`, 95,558 rows) | `5f9fd0fed812cc747ca0011339bbf5daffd01eea8178642f1f43710f7537845f` |
| full parity rows | `e3a0511f9cab77bd3ca0fe95e0f106c0d7f3d7a7b8b3b5a1f9595c572115fb7a` |
| full mismatch log (empty) | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| full evidence | `7f101514fb68a5f76f160af86180844fc4b70f5b1468cb5e30fc73c4b6060222` |
| full raw rankings | `8e55370fcd6a1b01849aad1fa4545efe5473984b66c2429969c3e2a212c51ad4` |
| full rank-consistent rankings | `849496c09c6cc533febbdc8f099773e748b4dcf30b864309872230615d44ef73` |
| strict metrics | `a9e574d5531820632ea57ddfa0b0e4ff6583372565eceb9c90ea53013354967d` |
| scale harness | `7e9d48315092aa5b146b60e77835ec45485239c0d672a01efb9f704614263775` |
| planner | `349be4a60e7bf0c9e3a65fd4364aac42af06d7ac3675133cfd11ea64a4be1a51` |

Input hashes: exact GPU dense top100 `edbe742ffa273ab96db6148306bf7235caae74009528d1d95706b945d422d150`; `edges2-adj.pkl` `a66f2e3022e7c41797407fc262bc4f6a48eb35d45c8a1c4e48f0d1d4952cf73e`; `corpus-lowered.pkl` `868294e2447af13123ae9e17e03d602674a9b0ab6ed34c1d136e5355bd8a8632`; dev qrels `64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439`.

## Limits and honesty constraints

- Dev split only; no official test rows were touched.
- No training or tuning on dev/test and no local neural inference.
- The T4 was not needed in this phase because the dense retrieval input is already exact-validated and the intervention is pure graph.
- Graph adjacency is actual HydraDB readback; the lowered corpus text used for term coverage remains the frozen local proxy artifact.
- This is the minimal sufficient bounded-24 edge-prefix union, not full-corpus mention-graph ingestion.
- The HydraDB server used a fresh local-only token and telemetry disabled; it was stopped after verification.
- An auxiliary attempt to export all edges with one unanchored namespace-wide scan hit HydraDB's 30 s `cypher_edge_sources` timeout. This did not affect the proof: the actual protocol used endpoint-anchored scans, all of which succeeded on the first attempt.


## Coordinator framing addendum (chain-required disclosures, 2026-12-13)

- The ingested edge set is **query-dependent by construction**: it is the exact reachable-prefix
  union planned from the dev queries under the frozen bounded-24 candidate policy — not a
  corpus-independent ingestion. Any claim generalizing ingestion cost or coverage beyond this
  workload shape is unsupported.
- The v5 GPU measurements are **dense + graph retrieval scoring only**: tiled GPU use was for
  dense retrieval ranks, not local neural generation. No qrels-free generalization and no
  retrieval-win claim beyond what the strict paired metrics show per arm; the fusion+graph
  ordering over fixed fusion is established only for the frozen dev configuration.
- Exactness claims are dev-split only. The official test split remains sealed and untouched.
