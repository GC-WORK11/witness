# v6 fusion-arm actual HydraDB/SelfGraph replay report

Date: 2026-12-13. Lane: Child D. Scope: development split only; no held-out/test access.

## Verdict

Both v6 fusion-arm graph generations replayed exactly through actual HydraDB reads using the SelfGraph serialization layer:

| lane | full-dev ranking parity | evidence parity | status parity | pinned rankconsistent SHA exact |
|---|---:|---:|---:|---|
| frozen legacy v6 graph | 5,447/5,447 | 5,447/5,447 | 5,447/5,447 | yes |
| independent no-qrels generated graph | 5,447/5,447 | 5,447/5,447 | 5,447/5,447 | yes |

Both 150-query preflights were also exact (150/150 rankings, evidence, and statuses) before full scale. Both full mismatch logs are empty; the empty-file SHA256 is `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.

## Actual-store execution contract

- HydraDB portable graph node: pinned binary build `58390740c6d7f0b2f572b5c0c0170ef59da4a3c5`, loopback-only fresh local store.
- Client/write serialization: `selfgraph.stores.hydradb.HydraDBStore`, `entity_id`, `relation_id`, `encode_entity_props`, and `encode_relation_props`.
- Edge visibility verification: endpoint scans by `from_id`/`to_id`, never edge-ID equality.
- Endpoint verification: 10,852/10,852 anchors valid in each lane, zero bad endpoint scans, maximum one attempt.
- Order validation after readback: zero missing keys, zero duplicate keys, zero schema violations in each lane.
- Usage reporting was disabled for the measured replay server (`GRAPH_USAGE_REPORT_ENABLED=false`).

Every ingested mention edge carried explicit properties:

- `order_schema=mention-order-v1`
- `fwd_order_key`, with basis `outgoing_mention_stream_position`
- `rev_order_key`, with basis `incoming_mention_stream_position`

## Bounded subgraph scale

The ingested graph is the minimal sufficient bounded-24 reachable prefix union for the 5,447 dev queries, not the full corpus mention graph. This union is query-dependent by construction because it is planned from dev queries and the frozen fusion top100 baseline.

| lane | anchors | endpoint docs | unique directed edges | edge-row accesses summed over queries | successful candidate fetches summed over queries |
|---|---:|---:|---:|---:|---:|
| frozen | 10,852 | 60,977 | 93,258 | 96,647 | 82,138 |
| independent | 10,852 | 60,970 | 93,266 | 96,663 | 82,138 |

Frozen ingest: 60,977 nodes and 93,258 edges in 132.303s. Independent ingest: 60,970 nodes and 93,266 edges in 178.310s. Lane wall times were 349.982s and 437.211s respectively; the independent lane includes streaming validation/extraction of explicit edge keys from the compressed generated edge artifact.

## Pinned input and lineage

Fusion input for both lanes: frozen fusion dev top100 baseline input SHA256 `329981d5a516613c79affc666cf02e111426a97db269e1c6471a649a280b9a95`. This is the unchanged top100 baseline. The frozen fusion attachment raw output SHA256 was `20e74fd9479832f74f25b87fbccc3fdb25d765cf8db2931bf50280d546c97157`; its rankconsistent scoring serialization SHA256 is `6f0072c7718ec559712a7385eb7a43064171d28774ee90d38e1fd2b74bc8b46a`.

Frozen v6 replay lineage:

- legacy `edges2-adj.pkl` SHA256 `a66f2e3022e7c41797407fc262bc4f6a48eb35d45c8a1c4e48f0d1d4952cf73e`
- legacy `corpus-lowered.pkl` SHA256 `868294e2447af13123ae9e17e03d602674a9b0ab6ed34c1d136e5355bd8a8632`
- original v6 fusion graph raw output SHA256 `639f0d9e142ca13cc567978959767c397d180d19d2f55f878183ecbacbe925f6`
- original v6 fusion graph rankconsistent SHA256 `efd02d53a8883416a1745740893fbf533ead1ff83f76c9f9476bd10d8bdee85c`
- frozen-lane actual-HydraDB rankconsistent SHA256 `efd02d53a8883416a1745740893fbf533ead1ff83f76c9f9476bd10d8bdee85c` — exact pinned match
- frozen-lane actual-HydraDB evidence SHA256 `429b4af9ff6325c2d51887fbb777530157223dcb04b92cceb672e66ddfb560d7`

Independent generation lineage:

- independent graph adjacency SHA256 `545e8d02f1c305359bfa4f2153f5a664ef408c077e4d6906c10b7e6e7bd1a53c`
- independent lowered corpus SHA256 `27a4fd9b4612be2b7540b38ccd9e72a5c242ab828dc82922b607280d3107f306`
- independent edgeinfo zstd SHA256 `33cbf81d669dcdd4c7806fa6cdcf1b8a7ce0f196cbeea7c43d01536863d98d6a`
- independent fusion graph reference rankconsistent SHA256 `27c183fcb104d7a522f662180dbdd262bbb9b13f2c5b910184e806fef01f2707`
- independent-lane actual-HydraDB rankconsistent SHA256 `27c183fcb104d7a522f662180dbdd262bbb9b13f2c5b910184e806fef01f2707` — exact pinned match
- independent-lane actual-HydraDB evidence SHA256 `2b6234a4d6f3c4d739be921bd4487dee1013bece1204af990ca41896faa03631`

v5/dense replay lineage retained for disclosure: exact tiled GPU dense top100 input SHA256 `edbe742ffa273ab96db6148306bf7235caae74009528d1d95706b945d422d150`; frozen dense dev top100 reference SHA256 `f465c445b7ced1d09c9355ebd2441fdbd9ec58f4a24c47108bf2755631d508d6`; original v5 dense graph rankconsistent SHA256 `849496c09c6cc533febbdc8f099773e748b4dcf30b864309872230615d44ef73`.

## Frozen versus independent order provenance

The frozen lane is explicitly legacy replay. Its order keys were recovered at migration/write time from adjacency-list positions because the original extraction did not persist those fields. This is the documented legacy boundary.

The independent lane does not rely on that recovery. It read explicit `fwd`/`rev` order keys from the generated edgeinfo artifact. The independent edge audit revalidated all 23,267,512 generated edges against pinned corpus parquet rows with zero failures for quote/span equality, canonical source ordinal, forward-key continuity, surface title-map row, target title/via-alias, candidate order, and target count. The edgeinfo order audit also found all 23,267,512 rows valid, with canonical source order nondecreasing and contiguous forward/reverse keys.

## Matched-slot sensitivity

A pre-registered sensitivity protocol was generated before outcome inspection. For each query, `n_match=min(len(graph.subs),len(control.subs))`; only the first `n_match` substitutions are applied in both arms at identical zero-based replacement positions, prefix ordered 8 then 9. If either arm has zero substitutions, both sensitivity rankings remain baseline for that query. Primary arms are unchanged and are not selected by score.

Sensitivity validation error count: 0.

v6frozen pair:

- graph matched-slot rankconsistent SHA256 `73d47bcdc89bdf0bc304af990aac664adb2a808ec0a079271fab6ff9251326b7`
- deepcontrol matched-slot rankconsistent SHA256 `3d0567a0a8b3746d6861a11264ef015990f7dc53c372917a660af7732da619ab`
- 267 queries truncate at least one graph substitution; zero control substitutions are truncated because the control never exceeds graph-required cardinality
- applied-position counts: none 3,844 queries, `[8]` 788 queries, `[8,9]` 815 queries

Independent pair:

- graph matched-slot rankconsistent SHA256 `c238f8b8637066b9373e072440bd6d141a3fab7d3069f3a182dd00f03abfe7ac`
- deepcontrol matched-slot rankconsistent SHA256 `da5c30c2484eb8deb77effc01e93f9f251a55de03ec151ee3e5a57bca1dfb8c9`
- 264 queries truncate at least one graph substitution; zero control substitutions are truncated
- applied-position counts: none 3,848 queries, `[8]` 782 queries, `[8,9]` 817 queries

Primary deepcontrol deficit disclosure remains: v6-matched control had 267 deficit queries and 2,418 substitutions versus 2,744 required; independent-matched control had 264 deficit queries and 2,416 substitutions versus 2,740 required.

## Limitations

1. This proves exact replay of the bounded-24 intervention mechanism through actual HydraDB/SelfGraph reads. It is not full-corpus graph ingestion.
2. The prefix union is query-dependent by construction: it is planned from dev queries and their frozen fusion top100 inputs.
3. Graph adjacency and edge metadata are actual HydraDB readback; document text fetching still uses the pinned local lowered-corpus artifact.
4. Frozen-lane order keys are legacy replay recovery. Independent-lane order keys are emitted explicitly by construction.
5. This report contains no qrels outcome claims. Strict paired metrics and all losses are owned by B and must be read from the scoring report.
6. No test/held-out split was accessed.
