# HotpotQA independent-generation mechanical verification and strict rescoring

Date: 2026-12-13. Lane: B independent verification/scoring. Split: BEIR HotpotQA dev only. Test remained sealed; qrels were not used in generation and were first used here only for strict scoring.

## Verdict

**Mechanically accepted for scoring, with reproducibility caveats below.** No serialization/input artifact failed closed. The independently generated graph arms are valid strict rankings, the output/evidence positional transformations are internally exact, and strict rescoring shows the graph effect survives independently regenerated corpus/mention-graph inputs and the new matched deep control.

## Mechanical verification performed independently

- Outer bundle SHA256 exact: `1e7b007700bc97933301655dcb2e66bbd2b22e951f3dff90bdf4868ced604a67`; summary exact: `4251645920b88183329a8cf6a433433340ea438e79531cc8ee46437cd06a73f9`.
- Decompressed output SHAs exact:
  - independent dense graph `df6307ecedefedcc6914f8ed7ffc2437e883b37492807bfa1261f74e6f9bb07c`
  - independent fusion graph `27c183fcb104d7a522f662180dbdd262bbb9b13f2c5b910184e806fef01f2707`
  - deepcontrol v6matched `3d0567a0a8b3746d6861a11264ef015990f7dc53c372917a660af7732da619ab`
  - fusion baseline copy `329981d5a516613c79affc666cf02e111426a97db269e1c6471a649a280b9a95` (byte-exact frozen fusion)
- Dense baseline copy SHA differs from frozen dense bytes, but B independently compared all rows as `(query_id,rank,doc_id,score)`: 544700/544700 rows, 0 rank/doc mismatches, 0 score mismatches. It is serialization/query-order-different but semantically exact.
- Repo strict ranking validation: zero errors for independent dense graph, independent fusion graph, v6matched deepcontrol, independentmatched deepcontrol, and both baseline copies. Each has 5,447 queries × 100 rows.
- B independently checked output-vs-evidence positional consistency: zero errors for all four intervention outputs. Baseline rows remain unchanged except exact evidence replacement positions/targets.
- Evidence/config cardinality independently recomputed:
  - v6matched: 1,518 fully substituted, 267 unmatched deficit queries, 2,418/2,744 substitutions; config exactly matches evidence rows.
  - independentmatched: 1,515 fully substituted, 264 unmatched deficit queries, 2,416/2,740 substitutions; config exactly matches evidence rows.
- D's supplemental full edge audit reports 23,267,512/23,267,512 edges revalidated against pinned corpus parquet rows with `bad_count=0`; audit JSON SHA `1a891ffd0fc9a4cfb6956c84e5ab9efe098e881412135eefb7ad77d8d1551063` matched bytes exactly.
- Generation scripts/configs in the handoff declare `qrels_read=false`, `test_accessed=false`; grep inspection found no qrels/test reads in generation scripts. Scoring qrels SHA `64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439`.

## Caveats / non-fatal provenance defects

1. The handoff is a scoring handoff, not a self-contained reproduction package: generation scripts import `pilot.py`/`pilot_v5.py` through a machine-local absolute path in the original measurement workspace, and the large corpus/graph/dense/BM25/deep-pool artifacts are represented by hashes/manifests rather than bundled bytes.
2. Independentmatched deepcontrol config keeps the legacy field name `v6_evidence_sha256`, but its value is correctly the independent fusion evidence SHA `9dddb0f4b2f498e53d797fc28c978582636eab48f670a19696142ee5d68543db`; labeling defect only, not serialization failure.
3. The deep pool is explicitly `fusion100calibrated-deep500`, a backward-compatible extrapolated continuation, not actual fusion ranks 101–500. All 5,447 queries have negative extrapolated normalization values in ranks 101–500 under the locked affine continuation.
4. Deepcontrol cardinality matching is incomplete by design when eligible candidates are insufficient: 267/1,785 original-v6 substitution queries have deficits; 264/1,779 independent substitution queries have deficits. No ineligible padding was inserted.
5. Reverse adjacency sequence differs from legacy for 168,961/1,209,419 targets, while reverse edge sets are exact. This is mechanism provenance; outputs below disclose the effect.

## Strict metrics (BEIR percentage convention)

| arm | nDCG@10 | coverage@10 | recall@10 | coverage@100 | recall@100 | ranking SHA256 |
|---|---:|---:|---:|---:|---:|---|
| `dense_frozen` | 72.327059 | 49.917386 | 72.966771 | 67.835506 | 83.220121 | `f465c445b7ced1d09c9355ebd2441fdbd9ec58f4a24c47108bf2755631d508d6` |
| `v5_dense_graph` | 73.192649 | 54.672297 | 75.316688 | 72.572058 | 85.570039 | `404ea854ff2960e4556cc93c168a8ad162c91fa12212da779d437b0367775922` |
| `v5_dense_shuffled` | 72.239495 | 49.568570 | 72.728107 | 67.468331 | 82.981458 | `3116fe3de2a5e262a59c57ea3392365583a7cfc620c3f50d85683046bd59a586` |
| `v5_dense_randomtail` | 72.016366 | 48.522122 | 72.113090 | 66.330090 | 82.366440 | `298eef44340de093a268aa2f8cbb6d4ffc0c9ed3e9328cd9a90e017f451cb12c` |
| `fusion_frozen` | 74.538739 | 53.662567 | 75.151460 | 70.332293 | 84.661281 | `329981d5a516613c79affc666cf02e111426a97db269e1c6471a649a280b9a95` |
| `v6_fusion_graph` | 75.251708 | 57.499541 | 77.088305 | 74.132550 | 86.598127 | `efd02d53a8883416a1745740893fbf533ead1ff83f76c9f9476bd10d8bdee85c` |
| `v6_fusion_shuffled` | 74.465133 | 53.368827 | 74.949513 | 69.983477 | 84.459335 | `c1f87701938cecada89bd90414553b51ec792f17bc8bc22ee61786bfb6a92b3e` |
| `v6_fusion_randomtail` | 74.448460 | 53.295392 | 74.903617 | 69.873325 | 84.413439 | `d516cf4a1fb27a013e6ddad169163b047a680283ddf44127379188f6efed0015` |
| `independent_dense_graph` | 73.192649 | 54.672297 | 75.316688 | 72.572058 | 85.570039 | `df6307ecedefedcc6914f8ed7ffc2437e883b37492807bfa1261f74e6f9bb07c` |
| `independent_fusion_graph` | 75.251708 | 57.499541 | 77.088305 | 74.132550 | 86.598127 | `27c183fcb104d7a522f662180dbdd262bbb9b13f2c5b910184e806fef01f2707` |
| `fusion_deepcontrol_v6matched` | 74.518812 | 53.644208 | 75.096383 | 70.222141 | 84.606205 | `3d0567a0a8b3746d6861a11264ef015990f7dc53c372917a660af7732da619ab` |
| `fusion_deepcontrol_independentmatched` | 74.518812 | 53.644208 | 75.096383 | 70.222141 | 84.606205 | `da5c30c2484eb8deb77effc01e93f9f251a55de03ec151ee3e5a57bca1dfb8c9` |

## Key paired comparisons

Values are percentage-point differences, first arm minus second arm, with clustered paired bootstrap 95% CIs. `(ns)` means interval includes zero.

| comparison (first − second) | nDCG@10 pp [95% CI] | coverage@10 pp [95% CI] | recall@10 pp [95% CI] |
|---|---:|---:|---:|
| `independent_dense_graph` − `dense_frozen` | +0.8656 [+0.7445,+0.9861] | +4.7549 [+4.1414,+5.4138] | +2.3499 [+2.0235,+2.6866] |
| `independent_dense_graph` − `v5_dense_graph` | -0.0000 [-0.0000,-0.0000] (ns) | -0.0000 [-0.0000,-0.0000] (ns) | -0.0000 [-0.0000,-0.0000] (ns) |
| `v5_dense_graph` − `dense_frozen` | +0.8656 [+0.7445,+0.9861] | +4.7549 [+4.1414,+5.4138] | +2.3499 [+2.0235,+2.6866] |
| `v5_dense_graph` − `v5_dense_shuffled` | +0.9532 [+0.8414,+1.0695] | +5.1037 [+4.5038,+5.7347] | +2.5886 [+2.2782,+2.9132] |
| `v5_dense_graph` − `v5_dense_randomtail` | +1.1763 [+1.0586,+1.2983] | +6.1502 [+5.5179,+6.8228] | +3.2036 [+2.8799,+3.5303] |
| `v5_dense_shuffled` − `dense_frozen` | -0.0876 [-0.1240,-0.0544] | -0.3488 [-0.5015,-0.2018] | -0.2387 [-0.3390,-0.1476] |
| `v5_dense_randomtail` − `dense_frozen` | -0.3107 [-0.3722,-0.2490] | -1.3953 [-1.7147,-1.0886] | -0.8537 [-1.0380,-0.6886] |
| `independent_fusion_graph` − `fusion_frozen` | +0.7130 [+0.6071,+0.8150] | +3.8370 [+3.2884,+4.3946] | +1.9368 [+1.6434,+2.2468] |
| `independent_fusion_graph` − `v6_fusion_graph` | -0.0000 [-0.0000,-0.0000] (ns) | -0.0000 [-0.0000,-0.0000] (ns) | -0.0000 [-0.0000,-0.0000] (ns) |
| `independent_fusion_graph` − `fusion_deepcontrol_v6matched` | +0.7329 [+0.6310,+0.8283] | +3.8553 [+3.3333,+4.3956] | +1.9919 [+1.7248,+2.2844] |
| `independent_fusion_graph` − `fusion_deepcontrol_independentmatched` | +0.7329 [+0.6310,+0.8283] | +3.8553 [+3.3333,+4.3956] | +1.9919 [+1.7248,+2.2844] |
| `independent_fusion_graph` − `v6_fusion_shuffled` | +0.7866 [+0.6809,+0.8872] | +4.1307 [+3.5957,+4.6619] | +2.1388 [+1.8637,+2.4370] |
| `independent_fusion_graph` − `v6_fusion_randomtail` | +0.8032 [+0.7047,+0.9001] | +4.2041 [+3.6873,+4.7411] | +2.1847 [+1.9178,+2.4792] |
| `fusion_deepcontrol_v6matched` − `fusion_frozen` | -0.0199 [-0.0606,+0.0203] (ns) | -0.0184 [-0.2214,+0.1822] (ns) | -0.0551 [-0.1738,+0.0551] (ns) |
| `fusion_deepcontrol_independentmatched` − `fusion_frozen` | -0.0199 [-0.0606,+0.0203] (ns) | -0.0184 [-0.2214,+0.1822] (ns) | -0.0551 [-0.1738,+0.0551] (ns) |
| `fusion_deepcontrol_v6matched` − `v6_fusion_shuffled` | +0.0537 [+0.0164,+0.0906] | +0.2754 [+0.0918,+0.4607] | +0.1469 [+0.0462,+0.2483] |
| `fusion_deepcontrol_v6matched` − `v6_fusion_randomtail` | +0.0704 [+0.0433,+0.1017] | +0.3488 [+0.2014,+0.5187] | +0.1928 [+0.1190,+0.2757] |
| `v6_fusion_graph` − `fusion_frozen` | +0.7130 [+0.6071,+0.8150] | +3.8370 [+3.2884,+4.3946] | +1.9368 [+1.6434,+2.2468] |
| `v6_fusion_graph` − `v6_fusion_shuffled` | +0.7866 [+0.6809,+0.8872] | +4.1307 [+3.5957,+4.6619] | +2.1388 [+1.8637,+2.4370] |
| `v6_fusion_graph` − `v6_fusion_randomtail` | +0.8032 [+0.7047,+0.9001] | +4.2041 [+3.6873,+4.7411] | +2.1847 [+1.9178,+2.4792] |
| `v6_fusion_shuffled` − `fusion_frozen` | -0.0736 [-0.1068,-0.0465] | -0.2937 [-0.4426,-0.1647] | -0.2019 [-0.2932,-0.1199] |
| `v6_fusion_randomtail` − `fusion_frozen` | -0.0903 [-0.1243,-0.0567] | -0.3672 [-0.5351,-0.2193] | -0.2478 [-0.3493,-0.1571] |
| `fusion_deepcontrol_v6matched` − `fusion_deepcontrol_independentmatched` | +0.0000 [+0.0000,+0.0000] (ns) | +0.0000 [+0.0000,+0.0000] (ns) | +0.0000 [+0.0000,+0.0000] (ns) |

## Independent-vs-original mechanism comparison

- Independent dense graph vs original v5 graph: 33 queries with any rank/doc difference; 49 differing rank rows. Aggregate and paired per-query metrics are nevertheless exactly equal on all scored metrics.
- Independent fusion graph vs original v6 graph: 28 queries with any rank/doc difference; 40 differing rank rows. Aggregate and paired per-query metrics are exactly equal. Thus the 28 changed substitution queries are metric-neutral on dev qrels.
- D's mechanism ledger: 5,419/5,447 queries exactly same `(position,target)`; independent fusion substitutions 2,740 vs original v6 2,744.

## Outcome interpretation

- Independent regeneration does **not** erase the graph effect: independent fusion graph beats frozen fusion by +0.7130 nDCG@10 points and +3.8370 coverage@10 points, both significant.
- Independent fusion graph exactly reproduces original v6 aggregate/per-query metric outcomes despite 28 changed substitution queries.
- The strong matched deep control does not explain the effect: independent fusion graph beats v6matched deepcontrol by +0.7329 nDCG@10 points and +3.8553 coverage@10 points, both significant; the same values hold for independentmatched deepcontrol.
- Deepcontrol itself is statistically indistinguishable from frozen fusion on all primary/secondary @10 metrics.
- Deepcontrol is slightly better than the original shuffled/random-tail controls, while both shuffled/random-tail controls are significantly worse than frozen fusion. This strengthens, rather than weakens, the control contrast.
- Losses are preserved: v5/v6 shuffled and random-tail arms lose to their respective frozen baselines; deepcontrol does not improve over frozen fusion; graph arms do not change recall@2/coverage@2 because replacements occur at ranks 9/10.

## Scoring provenance

- Strict metrics JSON SHA256: `1d8731b313a193fd5c5d7c37ebe97dd4562f4c843b14bcff032811e15546519c`
- Scorer stdout SHA256: `83cbfea9c16d3762f1061427f6237072c9d1b186fe169c8ac9d23e514595020c`
- Key paired natural-orientation JSON SHA256: `af90940a75e7f44ef1bc683feeb607dddaf45bf9cf707116f8e8a2868637fa59`
- Ranking diff JSON SHA256: `1709bb8d32fa14e8122c4f414675387ae6462b4d1463a03ad9cb14935a1a1203`
- Bootstraps: 2,000 clustered resamples, seed 20261213; metrics are fractions in JSON and percentages in this report.
