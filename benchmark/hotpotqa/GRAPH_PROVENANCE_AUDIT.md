# HotpotQA independent graph provenance audit

Scope: the independently generated BEIR HotpotQA dev graph arms and matched-slot controls used in the strict rescoring report. This is validation/dev provenance only; test remained sealed. This audit is descriptive evidence of what the benchmark scripts do. It is not a claim that the mechanism is HydraDB or the shipped Witness SDK.

## Direct answer

`benchmark/hotpotqa/*.py` does **not** call SelfGraph, HydraDB, the installed Witness SDK, or the product HTTP backend for these scored HotpotQA arms. The graph result was generated **natively** in standalone Python benchmark processes from pinned corpus parquet rows, then scored offline. It is not a replay of a HydraDB query log. Equally, it is not product-backend evidence; those two facts must remain visible together.

## Exact construction and execution binding

| component | exact binding |
|---|---|
| extraction adapter | `benchmark/hotpotqa/generate_independent_graph.py`, SHA256 `26517c0b93ccceca3519f3d1c66b2bc1e8de279ba98b4a9a4d95f26eec6b95e2` |
| assembler / graph artifact writer | `benchmark/hotpotqa/assemble_independent_graph.py`, SHA256 `a0351599e91c5a02e0e7a40a12f797a37b5a0e5ba02c15285bbc25706fbdc84f` |
| query-time runner | `benchmark/hotpotqa/run_independent_intervention.py`, SHA256 `96c90705d7254df2b9287263d91192ea877d7c3de3e0fc7a124d8491270b747a` |
| frozen intervention implementation | `benchmark/hotpotqa/pilot_v5.py`, SHA256 `56b92bb3127f0de048d97f5a4ab28fac5d19f44a45cd7f0f2f6f9cba6430b8d1` |
| independent edge auditor | `benchmark/hotpotqa/audit_independent_edges.py`, SHA256 `49afd5bfa147e51613d8583c27c75b52e764ad637315d67a1f72d78b600e0d22` |
| strict scorer | `benchmark/hotpotqa/score_pytrec.py`, SHA256 `9f2b8039b26c8885d40f6e396c02e9d1ba18fba2d863687a3adbe35f2aa264b6` |

These are the hashes in the repo state audited here. If any script changes, this table must be regenerated.

## Mechanism

1. `generate_independent_graph.py` reads only pinned corpus parquet `_id/title/text`; no qrels are read. Titles include the full title and stripped pre-parentheses alias when applicable.
2. Mention candidates are capitalized phrases matched by the script's exact `PHRASE_RE`, with its exact stop-single/month junk exclusions. The source-text span must satisfy `text[span_start:span_end] == surface`; scan failure counts are fail-closed before assembly.
3. At most six target rows per surface are used and self-loops/duplicate targets are suppressed. Edge tuples carry `(src,dst,surface,span_start,span_end,via_alias,ntargets,src_ord,fwd_order_key,candidate_order,target_title)`.
4. `assemble_independent_graph.py` validates schema length, duplicate directed edges, contiguous forward keys per source, contiguous reverse keys per target, zero quote mismatches and zero null rows. It writes `independent-edgeinfo.jsonl.zst`, `independent-edges-adj.pkl`, `independent-corpus-lowered.pkl`, manifests and artifact hashes.
5. `run_independent_intervention.py` loads those pickles into `IndependentV4` and calls the exact frozen `pilot_v5.augment_v5` function with `budget=24`, `margin=1.0`, at most two insertions, zero-based slots 8/9. Query-time output uses baseline/fusion rows and graph evidence rows; qrels are not read.
6. Only after rankings/evidence are complete does strict scoring read dev qrels.

## Generation artifact binding

Actual independently generated artifact/manifest hashes available in the scoring handoff:

| artifact | SHA256 | bytes |
|---|---:|---:|
| `independent-generation-manifest.json` | `13bfaeb6690f9c6b86b9149606eec5ca3358c7d1d5b545ae6797c1ae3bb23243` | manifest |
| `scan-summary.json` | `5a2d9d201e58f71c71c7b5af23483c727fd229952dabedeedefed34c65ae79ba` | manifest |
| `title-manifest.json` | `6461bacd3f5ddfae126eed333df0f7aed2027477ec40f05b9983cd39fa5e2b63` | manifest |
| `noqrels-input-manifest.json` | `2f1fc8439935d2368c0d37eee27457924843e89fd9563029d864a28bb9301d1b` | manifest |
| `independent-edgeinfo.jsonl.zst` | `33cbf81d669dcdd4c7806fa6cdcf1b8a7ce0f196cbeea7c43d01536863d98d6a` | 501,284,603 |
| `independent-edges-adj.pkl` | `545e8d02f1c305359bfa4f2153f5a664ef408c077e4d6906c10b7e6e7bd1a53c` | 778,668,915 |
| `independent-corpus-lowered.pkl` | `27a4fd9b4612be2b7540b38ccd9e72a5c242ab828dc82922b607280d3107f306` | 1,602,646,168 |
| `canonical-dev-query-order.jsonl` | `2a7d1ba18efa106505f7ef86d5bb9a27f1fe3f2682f22d6138eb150295b6aeb0` | 950,712 |

## Evidence already bound in the strict rescoring report

- independent dense graph ranking SHA256 `df6307ecedefedcc6914f8ed7ffc2437e883b37492807bfa1261f74e6f9bb07c`;
- independent fusion graph ranking SHA256 `27c183fcb104d7a522f662180dbdd262bbb9b13f2c5b910184e806fef01f2707`;
- strict validation found zero ranking canonicalization errors over 5,447 queries × 100 rows per arm;
- positional output/evidence consistency errors: zero;
- supplemental full-edge audit: 23,267,512/23,267,512 edges revalidated, `bad_count=0`;
- strict metrics JSON SHA256 `1d8731b313a193fd5c5d7c37ebe97dd4562f4c843b14bcff032811e15546519c`.

## Native vs replay disclosure

These HotpotQA arms are **native standalone benchmark generation**, not replay. No HydraDB backend process, SDK client process, Bolt endpoint, container, store path, `/proc/pid/maps` binary binding, or API process provenance exists for them because no such process participated. Therefore they are valid evidence about the frozen standalone graph mechanism under this benchmark harness, but they are not evidence about installed-SDK/HydraDB runtime correctness or latency. Installed-SDK/HydraDB repair evidence is benchmarked separately under `benchmark/sdk-repair/` with dynamic wheel/file hashes and backend process provenance.

## Remaining provenance limitation

The original generation was not packaged with live process provenance (`pid`, executable inode, environment digest, parent-child process tree). Artifact hashes, script hashes, edge audits and output validation bind the data and mechanism, but cannot retroactively create process evidence. Future regeneration must emit a process provenance receipt at run time; until then this limitation stays explicit rather than being retroactively hidden.
