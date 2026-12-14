# Matched-slot sensitivity addendum — BEIR HotpotQA dev strict scoring

Date: 2026-12-13. Scope: additive sensitivity arms only; the primary untruncated graph/control arms remain intact and are not selected by score.

## Verdict

Mechanically valid and scored. In both required matched-slot pairs, the graph arm remains significantly better than the cardinality/slot-matched deep control:

| original v6 graph − v6matched control, matched-slot | +0.645063 [+0.554341,+0.737239] significant | +3.378006 [+2.874931,+3.882959] significant | +1.753259 [+1.507353,+2.022908] significant |

| independent graph − independentmatched control, matched-slot | +0.645063 [+0.554341,+0.737239] significant | +3.378006 [+2.874931,+3.882959] significant | +1.753259 [+1.507353,+2.022908] significant |

The two pairs have exactly the same aggregate deltas because the 28 independent-vs-original mechanism differences remain metric-neutral on dev qrels. This is an outcome fact, not evidence that the mechanisms are byte-identical.

## Protocol compliance and disclosure

The independently rechecked implementation exactly follows the locked rule: for every query, `n_match=min(len(graph.subs),len(control.subs))`; only the first `n_match` prefix-ordered substitutions are applied in both arms at zero-based positions `[8]` or `[8,9]`; zero means unchanged baseline. The independent checker reconstructed both outputs and both ledgers row-by-row for all 5,447 queries/pair with zero errors.

- v6frozen positions: none 3,844; `[8]` 788; `[8,9]` 815. Graph truncations: 267 queries; control truncations: 0.
- independent positions: none 3,848; `[8]` 782; `[8,9]` 817. Graph truncations: 264 queries; control truncations: 0.
- Both matched-slot control outputs are byte-identical to their primary control outputs because control cardinality never exceeded graph-required cardinality. This is disclosed, not hidden.
- Substitution triplets `(graph,control,matched)` are preserved in the ledgers; e.g. v6frozen has 3,662 `(0,0,0)`, 123 `(1,0,0)`, 703 `(1,1,1)`, 59 `(2,0,0)`, 85 `(2,1,1)`, 815 `(2,2,2)`; independent has 3,668/120/698/60/84/817 in the same order.

## Aggregate metrics

| arm | nDCG@10 | coverage@10 | recall@10 | ranking SHA256 |
|---|---:|---:|---:|---|
| `fusion_frozen` | 74.538739 | 53.662567 | 75.151460 | `329981d5a516613c79affc666cf02e111426a97db269e1c6471a649a280b9a95` |
| `v6_fusion_graph` | 75.251708 | 57.499541 | 77.088305 | `efd02d53a8883416a1745740893fbf533ead1ff83f76c9f9476bd10d8bdee85c` |
| `v6_deepcontrol_primary` | 74.518812 | 53.644208 | 75.096383 | `3d0567a0a8b3746d6861a11264ef015990f7dc53c372917a660af7732da619ab` |
| `v6_graph_matchedslot` | 75.163875 | 57.022214 | 76.849642 | `73d47bcdc89bdf0bc304af990aac664adb2a808ec0a079271fab6ff9251326b7` |
| `v6_deepcontrol_matchedslot` | 74.518812 | 53.644208 | 75.096383 | `3d0567a0a8b3746d6861a11264ef015990f7dc53c372917a660af7732da619ab` |
| `independent_fusion_graph` | 75.251708 | 57.499541 | 77.088305 | `27c183fcb104d7a522f662180dbdd262bbb9b13f2c5b910184e806fef01f2707` |
| `independent_deepcontrol_primary` | 74.518812 | 53.644208 | 75.096383 | `da5c30c2484eb8deb77effc01e93f9f251a55de03ec151ee3e5a57bca1dfb8c9` |
| `independent_graph_matchedslot` | 75.163875 | 57.022214 | 76.849642 | `c238f8b8637066b9373e072440bd6d141a3fab7d3069f3a182dd00f03abfe7ac` |
| `independent_deepcontrol_matchedslot` | 74.518812 | 53.644208 | 75.096383 | `da5c30c2484eb8deb77effc01e93f9f251a55de03ec151ee3e5a57bca1dfb8c9` |

## Paired comparisons and losses

Positive differences are first arm minus second arm, in percentage points. Cluster bootstrap CIs are query-cluster paired as in the primary strict rescoring.

| comparison | nDCG@10 pp | coverage@10 pp | recall@10 pp |
|---|---|---|---|
| v6 matchedslot graph − v6 matchedslot control | +0.645063 [+0.554341,+0.737239] significant | +3.378006 [+2.874931,+3.882959] significant | +1.753259 [+1.507353,+2.022908] significant |
| independent matchedslot graph − independent matchedslot control | +0.645063 [+0.554341,+0.737239] significant | +3.378006 [+2.874931,+3.882959] significant | +1.753259 [+1.507353,+2.022908] significant |
| primary v6 graph − v6 matchedslot graph | +0.087834 [+0.050666,+0.124684] significant | +0.477327 [+0.274927,+0.679273] significant | +0.238663 [+0.138096,+0.349136] significant |
| primary independent graph − independent matchedslot graph | +0.087834 [+0.050666,+0.124684] significant | +0.477327 [+0.274927,+0.679273] significant | +0.238663 [+0.138096,+0.349136] significant |
| frozen fusion − v6 matchedslot graph | -0.625135 [-0.725076,-0.523163] significant | -3.359648 [-3.882959,-2.849741] significant | -1.698182 [-1.979013,-1.426983] significant |
| frozen fusion − v6 matchedslot control | +0.019927 [-0.020343,+0.060646] inconclusive | +0.018359 [-0.182183,+0.221402] inconclusive | +0.055076 [-0.055056,+0.173833] inconclusive |

Loss/negative findings preserved:

- Matched-slot truncation costs the graph arm **0.087834 nDCG@10 pp**, **0.477327 coverage@10 pp**, and **0.238663 recall@10 pp** relative to the primary untruncated graph arm; all are significant. This is protocol cost, not a reason to discard either arm.
- The matched-slot deep control does not significantly beat frozen fusion: frozen-minus-control is +0.019927 nDCG@10 pp CI [-0.020343,+0.060646], +0.018359 coverage@10 pp CI [-0.182183,+0.221402], and +0.055076 recall@10 pp CI [-0.055056,+0.173833], all inconclusive. Thus the control's small numerical deficit remains a visible non-win/loss, exactly as in the primary report.
- Even after paying the truncation cost, graph beats control by **0.645063 nDCG@10 pp** and **3.378006 coverage@10 pp**, both significant.

## Mechanical validation evidence

- Input handoff tar SHA256: `8b1b9002309f498173e6a165579474c42476dde401e9dea982c66101395e5cb1`
- Config SHA256: `97ca5a70dcb280f4fc54076553a5f9f9cbc4d6dc35910b4bcb56429d825308ac`
- Supplier validation SHA256: `bde36b091920d36acff8011b45fd84781928996c777240bf8f0f132f213d3d67`; `error_count=0`
- Strict ranking serialization validation: zero errors for all four outputs, 5,447 queries and 544,700 rows each; transcript SHA256 `938ff189863604e798a915cac4105206aca2ab57c579381489b53ae8eadafb4e`
- Independent row-by-row semantic reconstruction/ledger validation: zero errors; JSON SHA256 `6708b399c547a51278fa79dd17866187a37719f55455fa4e728c9e4f05f77229`
- Strict scoring metrics JSON SHA256 `be4b8f022d8d96616d8a23562893d0973bebf3064fb302138033ff02df931248`; 9 arms, 5,447 dev queries, 2,000 cluster bootstrap resamples, same scorer/protocol as primary strict rescoring

Sensitivity rankconsistent SHAs:

- v6frozen graph `73d47bcdc89bdf0bc304af990aac664adb2a808ec0a079271fab6ff9251326b7`
- v6frozen control `3d0567a0a8b3746d6861a11264ef015990f7dc53c372917a660af7732da619ab`
- independent graph `c238f8b8637066b9373e072440bd6d141a3fab7d3069f3a182dd00f03abfe7ac`
- independent control `da5c30c2484eb8deb77effc01e93f9f251a55de03ec151ee3e5a57bca1dfb8c9`

No test split was accessed. Dev qrels were used only at final strict scoring time, after mechanical validation.
