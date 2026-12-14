# HotpotQA independent generation, deep control, and HydraDB replay — consolidated report

Date: 2026-12-13. Lane: Child D, with strict scoring/mechanical verification by Child B. Split: BEIR HotpotQA dev only. No test/held-out data was accessed. Qrels were not used for generation; B used them only for scoring after artifacts were locked.

## Bottom line

Independent no-qrels regeneration preserves the graph intervention effect. B's strict paired scoring found that independent fusion graph beats frozen fusion by +0.7130 nDCG@10 percentage points and +3.8370 coverage@10 points, and beats the matched deep lexical control by +0.7329 nDCG@10 points and +3.8553 coverage@10 points. All four intervals exclude zero. Deepcontrol itself is statistically indistinguishable from frozen fusion. Losses in the shuffled/random-tail controls are preserved.

Actual HydraDB/SelfGraph replay is exact for both frozen and independent v6 fusion graph lanes: 5,447/5,447 queries match on rankings, evidence, and statuses, with empty mismatch logs and exact pinned rankconsistent hashes. Under the mandatory matched-slot sensitivity protocol, the graph arm still beats the cardinality/slot-matched control by +0.645063 nDCG@10 points and +3.378006 coverage@10 points; the significant truncation cost is disclosed rather than hidden.

## Strict primary metrics from B

BEIR percentage convention.

| arm | nDCG@10 | coverage@10 | recall@10 | coverage@100 | recall@100 |
|---|---:|---:|---:|---:|---:|
| dense frozen | 72.327059 | 49.917386 | 72.966771 | 67.835506 | 83.220121 |
| v5 dense graph | 73.192649 | 54.672297 | 75.316688 | 72.572058 | 85.570039 |
| v5 dense shuffled | 72.239495 | 49.568570 | 72.728107 | 67.468331 | 82.981458 |
| v5 dense randomtail | 72.016366 | 48.522122 | 72.113090 | 66.330090 | 82.366440 |
| fusion frozen | 74.538739 | 53.662567 | 75.151460 | 70.332293 | 84.661281 |
| v6 fusion graph | 75.251708 | 57.499541 | 77.088305 | 74.132550 | 86.598127 |
| v6 fusion shuffled | 74.465133 | 53.368827 | 74.949513 | 69.983477 | 84.459335 |
| v6 fusion randomtail | 74.448460 | 53.295392 | 74.903617 | 69.873325 | 84.413439 |
| independent dense graph | 73.192649 | 54.672297 | 75.316688 | 72.572058 | 85.570039 |
| independent fusion graph | 75.251708 | 57.499541 | 77.088305 | 74.132550 | 86.598127 |
| fusion deepcontrol v6matched | 74.518812 | 53.644208 | 75.096383 | 70.222141 | 84.606205 |
| fusion deepcontrol independentmatched | 74.518812 | 53.644208 | 75.096383 | 70.222141 | 84.606205 |

Key paired differences, percentage points with clustered paired bootstrap 95% intervals:

| comparison | nDCG@10 | coverage@10 | recall@10 |
|---|---:|---:|---:|
| independent fusion graph − fusion frozen | +0.7130 [+0.6071,+0.8150] | +3.8370 [+3.2884,+4.3946] | +1.9368 [+1.6434,+2.2468] |
| independent fusion graph − deepcontrol v6matched | +0.7329 [+0.6310,+0.8283] | +3.8553 [+3.3333,+4.3956] | +1.9919 [+1.7248,+2.2844] |
| independent fusion graph − deepcontrol independentmatched | +0.7329 [+0.6310,+0.8283] | +3.8553 [+3.3333,+4.3956] | +1.9919 [+1.7248,+2.2844] |
| deepcontrol v6matched − fusion frozen | -0.0199 [-0.0606,+0.0203] ns | -0.0184 [-0.2214,+0.1822] ns | -0.0551 [-0.1738,+0.0551] ns |
| v6 fusion graph − fusion frozen | +0.7130 [+0.6071,+0.8150] | +3.8370 [+3.2884,+4.3946] | +1.9368 [+1.6434,+2.2468] |
| independent dense graph − dense frozen | +0.8656 [+0.7445,+0.9861] | +4.7549 [+4.1414,+5.4138] | +2.3499 [+2.0235,+2.6866] |
| v5 dense shuffled − dense frozen | -0.0876 [-0.1240,-0.0544] | -0.3488 [-0.5015,-0.2018] | -0.2387 [-0.3390,-0.1476] |
| v5 dense randomtail − dense frozen | -0.3107 [-0.3722,-0.2490] | -1.3953 [-1.7147,-1.0886] | -0.8537 [-1.0380,-0.6886] |
| v6 fusion shuffled − fusion frozen | -0.0736 [-0.1068,-0.0465] | -0.2937 [-0.4426,-0.1647] | -0.2019 [-0.2932,-0.1199] |
| v6 fusion randomtail − fusion frozen | -0.0903 [-0.1243,-0.0567] | -0.3672 [-0.5351,-0.2193] | -0.2478 [-0.3493,-0.1571] |

B report SHA256 `f4b3e1a26eb04cb3cf057f774a2e02ca525dd1fa4842e58c0e54d5af5a223203`; strict metrics JSON SHA256 `1d8731b313a193fd5c5d7c37ebe97dd4562f4c843b14bcff032811e15546519c`; 2,000 clustered bootstrap resamples, seed 20261213.

## Independent-generation validation

- Corpus regeneration matched legacy lowered corpus semantically for all 5,233,329 rows.
- Generated graph: 23,267,512 unique directed mention edges.
- Full independent edge audit: all 23,267,512 edges revalidated against pinned corpus parquet rows with zero failures for quote/span equality, canonical source ordinal, forward-key continuity, surface title-map row, target title/via-alias, candidate order, and target count.
- Edgeinfo order audit: all 23,267,512 rows valid; canonical source order nondecreasing; forward/reverse keys contiguous.
- CPU exact dense500 first100 validation: 544,700/544,700 rows exactly matched frozen rank/doc/score rows.
- Fusion first100 recheck was byte-identical to frozen fusion.
- Reverse adjacency sequence differs from legacy for 168,961/1,209,419 targets, while reverse edge sets are exact. This is an ordering-materialization correction, not an edge-set difference.
- Independent versus original mechanism: 5,419/5,447 queries exactly same `(position,target)`; 28 fusion queries changed substitutions but were metric-neutral in strict scoring.

## Matched deepcontrol and sensitivity

Deepcontrol uses `fusion100calibrated-deep500`, a backward-compatible extrapolated continuation, not true unqualified fusion ranks 101–500. It reuses frozen uncovered-term logic, scoring, candidate budget, and replacement slots over the deep pool. K=500 is locked.

Cardinality/deficit disclosure:

- v6matched: 1,518 fully substituted queries, 267 unmatched deficit queries, 2,418/2,744 required substitutions.
- independentmatched: 1,515 fully substituted queries, 264 unmatched deficit queries, 2,416/2,740 required substitutions.

Mandatory matched-slot sensitivity protocol, fixed before outcome inspection: for each query apply the first `min(len(graph.subs),len(control.subs))` substitutions in both arms at identical zero-based replacement positions, prefix ordered 8 then 9; if either arm inserts zero, both remain baseline for that query. Primary arms remain intact.

B's final sensitivity addendum is mechanically valid and scored. Aggregate metrics:

| arm | nDCG@10 | coverage@10 | recall@10 |
|---|---:|---:|---:|
| v6 graph matchedslot | 75.163875 | 57.022214 | 76.849642 |
| v6 deepcontrol matchedslot | 74.518812 | 53.644208 | 75.096383 |
| independent graph matchedslot | 75.163875 | 57.022214 | 76.849642 |
| independent deepcontrol matchedslot | 74.518812 | 53.644208 | 75.096383 |

Key sensitivity paired differences:

| comparison | nDCG@10 pp [95% CI] | coverage@10 pp [95% CI] | recall@10 pp [95% CI] |
|---|---:|---:|---:|
| v6 graph matchedslot − v6 deepcontrol matchedslot | +0.645063 [+0.554341,+0.737239] | +3.378006 [+2.874931,+3.882959] | +1.753259 [+1.507353,+2.022908] |
| independent graph matchedslot − independent deepcontrol matchedslot | +0.645063 [+0.554341,+0.737239] | +3.378006 [+2.874931,+3.882959] | +1.753259 [+1.507353,+2.022908] |
| primary graph − matchedslot graph | +0.087834 [+0.050666,+0.124684] | +0.477327 [+0.274927,+0.679273] | +0.238663 [+0.138096,+0.349136] |
| frozen fusion − matchedslot control | +0.019927 [-0.020343,+0.060646] ns | +0.018359 [-0.182183,+0.221402] ns | +0.055076 [-0.055056,+0.173833] ns |

Mandatory cardinality matching reduces but does not erase the graph advantage. The truncation cost is significant and preserved as a loss; the matched control remains statistically indistinguishable from frozen fusion. Sensitivity addendum SHA256 `0cb2a02bda1cf685652fa63df3b3470420cbaecff81be58f8fe74259ee455f0b`; evidence archive SHA256 `d498f15eebd46ffb9b0be10e85977db07120a0628ddc6d306ec299e885ca7901`; metrics JSON SHA256 `be4b8f022d8d96616d8a23562893d0973bebf3064fb302138033ff02df931248`.

## Actual HydraDB/SelfGraph replay

Both v6 fusion-arm graph generations replayed exactly through actual HydraDB reads using exact SelfGraph serialization:

| lane | full-dev ranking parity | evidence parity | status parity | pinned rankconsistent SHA exact |
|---|---:|---:|---:|---|
| frozen legacy v6 graph | 5,447/5,447 | 5,447/5,447 | 5,447/5,447 | yes |
| independent no-qrels generated graph | 5,447/5,447 | 5,447/5,447 | 5,447/5,447 | yes |

Bounded subgraphs are the minimal sufficient bounded-24 reachable prefix union, query-dependent by construction:

| lane | anchors | endpoint docs | unique directed edges | edge-row accesses | successful candidate fetches |
|---|---:|---:|---:|---:|---:|
| frozen | 10,852 | 60,977 | 93,258 | 96,647 | 82,138 |
| independent | 10,852 | 60,970 | 93,266 | 96,663 | 82,138 |

Endpoint verification was valid for 10,852/10,852 anchors in each lane. Readback order validation had zero missing keys, zero duplicate keys, and zero schema errors. The frozen lane is legacy replay with keys recovered during migration; the independent lane used explicit generated edgeinfo keys by construction.

## Hash lineage

Pinned inputs/baselines:

- frozen dense dev top100 `f465c445b7ced1d09c9355ebd2441fdbd9ec58f4a24c47108bf2755631d508d6`
- deterministic tiled-GPU dense top100 rows used for the v5 replay `edbe742ffa273ab96db6148306bf7235caae74009528d1d95706b945d422d150` (GPU execution was deterministic, but near-tie ordering is not claimed byte/order-identical to frozen CPU dense)
- frozen fusion dev top100 `329981d5a516613c79affc666cf02e111426a97db269e1c6471a649a280b9a95`
- legacy `edges2-adj.pkl` `a66f2e3022e7c41797407fc262bc4f6a48eb35d45c8a1c4e48f0d1d4952cf73e`
- legacy `corpus-lowered.pkl` `868294e2447af13123ae9e17e03d602674a9b0ab6ed34c1d136e5355bd8a8632`

Independent generated inputs:

- independent edgeinfo zstd `33cbf81d669dcdd4c7806fa6cdcf1b8a7ce0f196cbeea7c43d01536863d98d6a`
- independent graph adjacency `545e8d02f1c305359bfa4f2153f5a664ef408c077e4d6906c10b7e6e7bd1a53c`
- independent lowered corpus `27a4fd9b4612be2b7540b38ccd9e72a5c242ab828dc82922b607280d3107f306`
- canonical dev query order `2a7d1ba18efa106505f7ef86d5bb9a27f1fe3f2682f22d6138eb150295b6aeb0`
- CPU exact dense500 rows `ad941a30ddf3cf11d2aeb84f862baa684f3375b9410e72c5c6c759b60cae088a`
- deep pool `bc059be49777297dd5a5963949c49160f28a940566954a883b270726605be6ac`
- full deep fusion `9f462d3794dc9b1072575c3498544394b40dc198c84f54ab1f62ac1ad063e8df`

Primary output rankconsistent SHAs:

- original v6 fusion graph `efd02d53a8883416a1745740893fbf533ead1ff83f76c9f9476bd10d8bdee85c`
- independent fusion graph `27c183fcb104d7a522f662180dbdd262bbb9b13f2c5b910184e806fef01f2707`
- independent dense graph `df6307ecedefedcc6914f8ed7ffc2437e883b37492807bfa1261f74e6f9bb07c`
- deepcontrol v6matched `3d0567a0a8b3746d6861a11264ef015990f7dc53c372917a660af7732da619ab`
- deepcontrol independentmatched `da5c30c2484eb8deb77effc01e93f9f251a55de03ec151ee3e5a57bca1dfb8c9`

B-scored original/control arm serialization SHAs, exactly as reported in the strict metrics table:

- v5 dense graph `404ea854ff2960e4556cc93c168a8ad162c91fa12212da779d437b0367775922`
- v5 dense shuffled `3116fe3de2a5e262a59c57ea3392365583a7cfc620c3f50d85683046bd59a586`
- v5 dense randomtail `298eef44340de093a268aa2f8cbb6d4ffc0c9ed3e9328cd9a90e017f451cb12c`
- v6 fusion shuffled `c1f87701938cecada89bd90414553b51ec792f17bc8bc22ee61786bfb6a92b3e`
- v6 fusion randomtail `d516cf4a1fb27a013e6ddad169163b047a680283ddf44127379188f6efed0015`

Earlier local raw frozen-arm output lineage supplied for replay was: v5 dense graph `a77b7e35f93a86dc9a7fa09ac6ad925c93b197ac95ae4a88ce5a11d5b4d07b79`, v5 dense shuffled `6c3b9df8dd065aa04ebe255a146c0940eee7033ee5eaa226adb1d14e811eeaf8`, v5 dense randomtail `d225c13dac005612ceb2d60d295814812ab6d93e43c0ce5992fea96a1e4ce957`, v6 fusion graph `639f0d9e142ca13cc567978959767c397d180d19d2f55f878183ecbacbe925f6`, v6 fusion shuffled `4f4067d589a7f28f488d200facbe32c2dbcf77e0dcc1248893fa463ce932fd8f`, and v6 fusion randomtail `48ae0e2d81b81dae48771b768f0e0df503378e7fe466ea98cb75fd27ebffc8de`.

Sensitivity rankconsistent SHAs:

- v6frozen graph matchedslot `73d47bcdc89bdf0bc304af990aac664adb2a808ec0a079271fab6ff9251326b7`
- v6frozen deepcontrol matchedslot `3d0567a0a8b3746d6861a11264ef015990f7dc53c372917a660af7732da619ab`
- independent graph matchedslot `c238f8b8637066b9373e072440bd6d141a3fab7d3069f3a182dd00f03abfe7ac`
- independent deepcontrol matchedslot `da5c30c2484eb8deb77effc01e93f9f251a55de03ec151ee3e5a57bca1dfb8c9`

## Limitations

1. The prefix union for HydraDB replay is query-dependent by construction and bounded to the exact reachable candidate policy; it is not full-corpus graph ingestion.
2. HydraDB replay uses actual graph adjacency/metadata readback, but document text fetching still uses the pinned local lowered-corpus artifact.
3. Dense+graph remains below fusion on primary nDCG@10; no retrieval-win claim is made beyond the strict paired measurements reported here.
4. Deep ranks are a fixed-first100 calibrated extrapolation, not true ranks 101–500 of a recomputed fusion normalization over 500.
5. At the time of that handoff, it was not fully self-contained: scripts referenced machine-local pilot source paths, and very large artifacts were represented by hashes/manifests rather than bundled bytes.
6. No test/held-out split was accessed.
