# Handoff 002 · Witness build coordination archive

Open-source note: this is a historical coordination record retained for provenance, not a current operational runbook.

Issued: 2026-12-12 UTC. Supersedes the v2.1 pack's hypothetical staffing and hardware. Contract: `contracts/integration-contract-ic-003.md` (IC-002 superseded by delta; see both files).

| Field | Current value |
|---|---|
| Stage | P0/preflight. No competition implementation claimed. Dependency smoke and source verification underway/completed as logged |
| Owners | Historical build lanes A+D, B, and C |
| Contract | IC-003, incorporating IC-002 by reference |
| Pack | v2.1 SHA-256 `0186e04a233c5feafb9b235ced2d7b87ac7db3bf4e8143986cec2dc4392aecf5` |
| Implementation revision | Local git coordination revision `b4942d45c84673e1400a8a1dc0d284bde24b0cab`; no public repo or release exists |
| Data | QUEST small inputs and documents archive hash-verified. TREC topics/qrels hash-verified. Row-level labels remain evaluation-custody material and are not product/inference inputs |
| Dependency pins | HydraDB image `0.5.0` digest `sha256:6edb164cfe06015443bbc67003c68ee5e04e42b2d4f088779867ff1654b9bc0b`; SelfGraph commit `935488f9bc9a1b4a50607c0c171e27c86206b22a` |
| Open risks | Detailed event/submission rules, child machine inventories, hosted zero-spend evaluation capacity, full-scale extraction/write throughput, public ingress, buyer validation, clinical scope, graph advantage |
| Next evidence | B: benchmark/access/baseline preflight. C: IC-003 client adaptation and evidence-state coverage. A+D: dependency manifest, publication/rollback design, event-rules recheck at opening, implementation begins only when permitted |
| Claims allowed | Preflight dependency facts explicitly tied to artifacts. No benchmark, product, SOTA, graph-advantage, public-access, or buyer claims |

## Assignment receipts

- B assignment sent at Unix `1797089167`; session reported `running`.
- C assignment sent at Unix `1797089168`; session reported `running`.
- IC-002 sent to B at Unix `1797090489`; session reported `running`.
- IC-002 sent to C at Unix `1797090490`; session reported `running`.

## Preflight evidence index

The raw command artifacts lived in the original build workspace; selected copies are in `evidence/gate-001/`. Key facts:

1. QUEST train/validation/test hashes match the pack. Line counts: train 1,307, augmented train 6,307, validation 323, test 1,727.
2. QUEST `documents.zip` SHA-256 `e9f14fdf9398a0270468c0b8761c0a56a05ccde639c685c2c39e2a3e5ffb910f`; member `tmp/documents.jsonl` has 325,505 rows and 325,427 distinct titles.
3. QUEST test metadata aggregate: 459 films, 441 books, 414 plants, 413 animals; median gold cardinality 11; 867 rows have more than ten gold titles. This reinforces equal answer budgets and does not enter inference.
4. TREC 2022 topics and qrels hashes match the pack; 50 topics and 35,394 qrel rows.
5. Event page structured data shows 2026-12-13 09:00 IST to 2026-12-15 09:00 IST and the broad challenge statement. Detailed rules/submission channel remain unverified.
6. Synthetic dependency smoke proved SelfGraph custom extraction into HydraDB, `RELATES` + `etype` traversal, exact quote/offset evidence, director-vs-writer result change, and replace-source repair behavior. This is not a benchmark or product claim.
7. First synthetic extractor omitted standalone `wrote`; fixed and preserved as a failure artifact. HydraDB `count(e)` form failed as unsupported in one probe. Custom extractor internal changes need explicit external versioning.
8. A 100 tiny-document sequential ingestion smoke completed at 15.15 docs/s on this host. Do not extrapolate to full documents; full-scale throughput remains unmeasured.

## Decision deltas

| ID | Decision |
|---|---|
| H002-D1 | Exactly two existing children are used; no new sessions, agents, workflows, testing agents, external coding agents, paid compute, or upstream writes |
| H002-D2 | Pre-event work is limited to coordination, source verification, rules/capacity/design, benchmark preflight, and dependency smoke; it will be disclosed separately |
| H002-D3 | IC-002 is the sole shared schema/ownership contract until IC-003 |
| H002-D4 | Full benchmark labels and row-level scorer material stay in evaluation custody and out of product/inference contexts |

PROVE IT.
