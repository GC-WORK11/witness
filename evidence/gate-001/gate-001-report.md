# Gate 001 · first technical checkpoint

Status: **complete for scientific review**. Scope: assignment dispatch, pack verification, integration contract issuance, machine/source/capacity/rules preflight, and first independent lane evidence. This is not a competition implementation, benchmark result, public release, graph-advantage claim, or go-to-market claim.

## Dispatch receipts

| Lane | Session | Assignment | IC-002 | Shared revision | Current state at review |
|---|---|---:|---:|---:|---|
| B evaluation | historical evaluation lane | sent `1797089167` | sent `1797090489` | sent `1797090990` | running/working independently |
| C product | historical application lane | sent `1797089168` | sent `1797090490` | sent `1797090991` | running/working independently |

Shared revision initially distributed: `4e4cdc0759064806ad348a65a58145157babc103`, archive SHA-256 `0b28b8eec3e2f7479332294163f0ecf9800ab913c9b4de6954e247175dee071b`. Coordinator evidence advanced afterward; see current local git history.

## Pack and contract

- v2.1 pack SHA-256 verified exactly: `0186e04a233c5feafb9b235ced2d7b87ac7db3bf4e8143986cec2dc4392aecf5`.
- IC-002 issued as the first shared integration contract and sent to both children.
- Child C returned seven contract flags before freeze. IC-003 was consequently issued during this gate and resolves ephemeral sandbox overlays, lost-support versus ruled-out, ambiguity item shape, parse timing, namespace display metadata, random/loss row surfaces, response-level empty coverage, and the First Call privacy invariant.

## Measured machine inventory

| Machine | CPU | RAM | Disk | GPU | Notes |
|---|---:|---:|---:|---|---|
| A+D coordinator | 32× Xeon Platinum 8259CL | 125 GiB | 497 GiB total / 483 GiB free | T4 provisioned but driver unavailable | Ubuntu 22.04; Docker works; no local neural inference planned |
| B evaluation | 32× Xeon Platinum 8259CL | 125 GiB | 497 GiB total / 484 GiB free initially | T4 PCI present, driver/CUDA unusable | independently measured and reported |
| C product | 32× Xeon Platinum 8259CL | 125 GiB | 497 GiB total / 484 GiB free | T4 present, driver absent | independently measured and reported |

The user's 32-core/128-GB/512-GB report is directionally confirmed, but measured Linux units are 125 GiB RAM and 497 GiB disk. No Apple machine or extra T4 was assumed. GPU driver work is deferred because local neural inference is prohibited.

## Source and rules preflight

- Public event page structured data: “Prove It : the HydraDB Hackathon”, start `2026-12-13T09:00:00.000+05:30`, end `2026-12-15T09:00:00.000+05:30`, online/Discord, description “build on SelfGraph, pick an industry, beat vector RAG on a public benchmark.”
- Detailed submission channel, eligibility, and permitted build timing remain unverified until opening. Pre-event work is limited to coordination, design, source verification, dependency smoke, capacity, and benchmark preflight, and must be disclosed honestly.
- HydraDB license inspected as ELv2; SelfGraph as Apache 2.0. Public display/reuse rights for Wikipedia-derived text and ClinicalTrials.gov content remain unresolved legal/product review items.

## Dependency facts proven in preflight

Evidence files are under `evidence/gate-001/preflight/`.

1. HydraDB image `ghcr.io/hydra-db/hydradb:0.5.0` pulled at digest `sha256:6edb164cfe06015443bbc67003c68ee5e04e42b2d4f088779867ff1654b9bc0b`; a local Docker node reached READY.
2. SelfGraph commit `935488f9bc9a1b4a50607c0c171e27c86206b22a` installed into Python 3.11.18 as `selfgraph==0.3.1.dev0`.
3. Synthetic film-credit text passed through a deterministic custom SelfGraph extractor into HydraDB. Actual stored edges are `RELATES` with `r.etype`; raw predicates such as `DIRECTED` must be queried through `etype`.
4. HydraDB traversal returned Cedar Moon for director+actor and Cedar Moon plus Delta Light for writer+actor in the synthetic fixture. This proves adapter mechanics only, not benchmark or product value.
5. Explicit extractor evidence stored quote plus half-open offsets, for example “Mira Vale wrote Delta Light” at offsets 31–58. An earlier version stored only null quote/offsets because explicit evidence was absent; both outcomes are preserved.
6. Source replacement behaved as required in the small fixture: Cedar Moon survived while independent support remained, disappeared after final support retired, and returned after restoration. Relation history retained invalidated revision 1 and current revision 2.
7. Snapshot export/import copied 53 nodes and 23 edges into a fresh namespace and preserved the queried current relation. This does not solve concurrent publication atomicity by itself.
8. Failure evidence: the first custom extractor omitted standalone `wrote` in Delta Light. It was fixed only after the failure was preserved. `MATCH (e:Evidence) ... RETURN count(e)` failed as an unsupported OpenCypher form in one probe. Custom extractor internal changes are invisible to SelfGraph's fingerprint unless externally versioned/forced.

## Capacity facts and limits

- 100 tiny one-relation documents inserted sequentially at 15.15 docs/s; p50 63.9 ms, p95 72.7 ms.
- Four concurrent writers inserting 100 tiny documents total achieved 13.70 docs/s; p95 rose to 980.9 ms and max 3,176.3 ms. Concurrency did not improve throughput, consistent with database-wide write coordination.
- These are tiny synthetic rows. They must not be extrapolated to 325,505 full QUEST documents or 375,580 registry records. Full-scale extraction/chunking/write throughput remains unmeasured and is a major risk.

## Benchmark custody preflight

- QUEST input hashes match the pack. `documents.zip` SHA-256 `e9f14fdf9398a0270468c0b8761c0a56a05ccde639c685c2c39e2a3e5ffb910f`; member has 325,505 rows and 325,427 distinct titles.
- QUEST test rows: 1,727; domain aggregate 459 films, 441 books, 414 plants, 413 animals. Median gold cardinality 11; 867 rows have more than ten gold titles. Equal answer budgets are mandatory. Clarification on access scope: these counts are historical aggregate observations recorded during preflight custody verification (row counting, domain tallies, and gold cardinality statistics only). No test-row scoring, evaluation, or outcome measurement has ever been run against the test split, and the test split remains closed: aggregates above are custody statistics, not results.
- Official scorer files were fetched and fingerprinted. Child B independently audited the same inputs plus dependency structure and split overlap boundaries.
- TREC 2022 topics/qrels hashes match: 50 topics, 35,394 judgments. Child B additionally verified all five corpus parts, 375,580 XML entries, and 2021 development inputs.
- MetaQA/WikiMovies archive and member hashes match, but canonical author-copy equivalence remains conditional.
- Row-level labels and scorer material stay in evaluation custody only and are excluded from product/inference contexts.

## Independent lane evidence received

### Child B evaluation

B verified pack hash, machine inventory, QUEST/TREC/MetaQA inputs, access quirks, and a validation-only BM25 harness. Direct BM25 is extremely weak on validation (best mean F1 0.0129, recall within 128 candidates 0.0700) and is only a lower-bound control. It cannot falsify dense, hybrid, SQL, or graph arms. B's central blocker is that no compliant zero-spend hosted evaluation route is verified: visible AI Gateway keys have $1 monthly hard caps while even the smallest full matched QUEST arithmetic exceeds them before reranking/reruns.

### Child C product

C verified pack hash and machine inventory, produced mobile UX surfaces, API-client requirements, buyer-evidence log, testability checklist, and a static pre-event prototype skeleton. The prototype and all UX work must remain labeled pre-event design/exploration unless the organizer rules permit it. C documented verified public pain evidence but correctly marked willingness-to-pay as hypothesis. C also produced seven IC-002 field-review flags requiring resolution before freeze.

## Blocking decisions and unresolved dependencies

1. **Hosted matched evaluation:** blocked until a compliant zero-incremental-spend route with stable revisions, independent rerun access, hard zero-overage enforcement, and sufficient capacity is proven. Structured deterministic work continues.
2. **Contract adaptation:** IC-003 is issued; C must adapt fixtures/client and expose any remaining contradiction before implementation freeze.
3. **Rules:** detailed submission requirements and pre-event eligibility remain unknown until event opening. No eligibility claim is made.
4. **Rights:** Wikipedia-derived and ClinicalTrials.gov public display/reuse terms unresolved.
5. **Full-scale throughput:** unmeasured on real long documents; tiny-document smoke is insufficient.
6. **Graph advantage:** unproven. No traversal-win or rival-win case exists yet on development benchmark data.
7. **Commercial demand:** public pain exists, but no verified buyer willingness-to-pay for Witness/Recut or First Call.

## Next executable step

Coordinator issued IC-003 resolving the seven contract flags. Next: verify detailed event rules at opening, then implement the first real development fixture only inside the permitted build window. B continues logic-aware validation retrieval and ready-but-blocked dense/hybrid interfaces. C adapts to IC-003 and continues evidence-state coverage without treating pre-event prototypes as competition implementation.

PROVE IT.
