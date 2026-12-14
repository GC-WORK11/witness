# Gate 002 — Real-data feasibility, integration, and honest benchmark state

Status: in-progress closeout draft, 2026-12-13 ~02:55 IST. All measurements local, zero spend.

## 1. Full-scale ingestion (measured, not projected)

- Corpus: QUEST documents.zip, 325,505 real documents (train/dev corpus only; test queries sealed)
- Target: HydraDB 0.5.0 local validation node, namespace quest-full-v1, SelfGraph-compatible typed encoding
- Result: complete in 3,995.2s wall-clock (66.6 min), 814 batches of ≤400, overall 81.5 docs/s
- Distribution: batch-sec mean 4.89 / p50 1.4 / p95 12.44 / max 28.22; docs/s mean 231.3 (batch-weighted; film-heavy batches ~45 docs/s)
- Write-lease mechanics, precisely: the SelfGraph write lease has a 10s term and is renewed during a write. Batch wall time p95 12.44s / max 28.22s EXCEEDS the lease term for slow batches; correctness is preserved because the lease is continuously renewed while the write is active, and loss is detected. The batch-400 sizing keeps the typical drain inside one term. Separately verified: a dead writer's lease clears after ~10s of non-renewal, but a single write-wait (5s) cannot outwait it — retries with the same store instance are required (observed: succeeds on attempt 2 at ~10.1s). Also: only one writer per database can exist — a live read API holding the store blocks all other writers; writes and API serving must be sequenced on the same node.
- Evidence: gate-002/ingest-throughput-stats.json, ingest-quest-full-v1.jsonl

## 2. Unscripted full-corpus query (verified live)

- API instance on loopback port 8012 serving quest-full-v1 during validation
- Query never scripted anywhere: "David Fincher DIRECTED + Brad Pitt APPEARED_IN"
- Result: exactly Fight Club, Seven (1995 film), The Curious Case of Benjamin Button — correct — in ~650ms, with role-entailing evidence quotes ("directed by David Fincher") and exact offsets
- Tarantino-directed + Pitt-appeared returns exactly film:inglourious-basterds in ~584ms
- Latency work: batched evidence fetch + hoisted negative-constraint evaluation took the paired query from 4,169ms to 584ms (7.1x)

## 3. Integration closure (C lane)

- Browser → HTTP → FastAPI → SelfGraph → HydraDB path verified end-to-end on both VMs
- C acceptance: mock 7/7 PASS; live real-path checks PASS; mock-injection checks SKIP correctly in base mode
- C shipped v6 archive: zero conformance shims, First Call wired to /v1/firstcall/prerequisites, 40s live demo recording frame-verified

## 4. Correction/repair evidence

- reversible-correction-report.json: 7 stages, per-stage clean-rebuild equivalence on answers+status+proofs+canonical evidence all true, indexed SQL equal
- League independent-corroboration path: withdrawal of primary fact → membership retained via independent article evidence; withdrawal of both → empty catalog consequence (labeled maintenance mechanics, NOT real-world absence); restoration from empty verified
- Corpus repair in flight: 1,197 documents missing supporting-roles cast extraction (full ingest predated the v2 fix); additive repair re-extracts and upserts — the diff before/after is itself the demo of saved-answer maintenance

## 5. Benchmark honest state

- Validation mean F1 trajectory: 0.0278 → 0.0357 → 0.0552 → 0.0615 → 0.064 / 0.0641 (iter-5/iter-6) vs BM25 validation 0.066940 (B's strict IC-003 measurement)
- Statistical tie, win not proven. zero_f1 239-240/323.
- Failure attribution measured: zero queries where gold docs score high-but-missed; 35/60 zeros are gold docs scoring 0.5-0.9 (extraction-completeness gaps, one missing clause tanks min-conjunct); 25/60 below 0.5
- B lane controls: TF-IDF 0.044122, SVD projections much worse, non-neural hybrid 0.061239 — all published with CIs; TREC CT 2022 TF-IDF beats BM25 (P@10 0.326 vs 0.208) — domain difference documented

## 6. First Call cross-record graph path

- 5 real ClinicalTrials.gov records ingested into witness-firstcall-v1
- Typed REQUIRES_COMPLETION_OF edges: NCT07234032→NCT07179380 (TPIP), NCT07105709→NCT06079190 (Alzheimer's OLE)
- /v1/firstcall/prerequisites returns prerequisites with verbatim eligibility quotes, exact offsets, rights objects with registry attribution
- Zero false-positive prerequisite edges on records referencing no other trial

## 7. Corpus repair (measured, verified)

- Defect: full-corpus ingestion predated the supporting-roles extraction fix; 1,197 documents affected (regex-verified count)
- Repair: re-extracted with witness-film-credit-v2, additive upsert of 19,629 entities / 18,868 relations / 38,497 evidence rows in 235.5s vs 3,995s full re-ingestion
- Verification: wrote-Tarantino + appeared-Pitt before repair = [Inglourious Basterds]; after = [IB, True Romance] — True Romance enters with exact evidence; the saved answer changed exactly as maintenance semantics predict

## 8. Coverage accounting (honest)

- Input count does not imply extraction completeness: 325,505 docs ingested, but extraction coverage varies by domain. Film docs yield credit relations; books/plants/animals yield no credit edges (extractor is film-credit-specific) — entity/evidence counts per batch recorded in ingest-quest-full-v1.jsonl; tail batches show entities=docs, relations=0 as expected for non-film domains
- Facet extraction coverage: 346,784 distinct canonical keys across 325,505 docs (mean ~11 keys/doc), no gold/test data used
- Exact duplicate titles in corpus: 78 rows quarantined (quest-duplicate-titles.json)

## 9. Extraction-correctness audit (negative finding preserved)

- Offline v1-vs-v2 diff over 800 random film docs (seed 11): v1 emits 929 DIRECTED edges, v2 emits 512; 470 v1-only edges (50.6% of v1 output) are cast-contamination overcapture; 263/800 docs affected
- Consequence: quest-full-v1 credit edges are substantially contaminated for credit queries; the namespace is excluded from demo/evidence paths until rebuilt. Facet extraction (deterministic regex over facets, separate tier) is unaffected; witness-demo-v6 used v2 from ingestion and is clean
- Repair plan: clean rebuild of credit graph as quest-full-v2 after facet-graph ingestion completes (writer serialization on the validation node), diffable against v1 as repair-oracle evidence
- HydraDB scale note: unselective edge-type scans hit admission control at ~250k candidates (MemoryPoolOutOfMemoryError); queries must be seed-selective — consistent with the engine's seed-anchored design

## 10. Cost/latency per question (structural)

- Witness retrieval path has ZERO per-question inference cost: deterministic query parsing + graph traversal, no LLM in the loop at query time. Extraction is one-time offline regex cost at ingest (measured throughput in §1)
- Latency: credit-pair queries measured 584-650ms post-optimization; unscripted arbitrary pairs similar; per-question benchmark latency measured in traversal-eval artifacts (mean_ms per query recorded)
- Comparison context (B lane): any LLM-in-the-loop retrieval arm carries per-question token cost + hosted-capacity constraints; exact dollar shortfall documented in B's capacity-decision-record

## 11. Extraction ceiling measurement

- Gold category membership is frequently not entailed by lead text: only 17/80 sampled gold-doc cases have ALL query residual words present in the first 3000 chars; 63/80 have partial or no coverage. Neither extraction nor lead-text hybrid matching can close this — it is a property of the benchmark's category-answer structure. Any quality claim must be honest about this ceiling

## 12. Open items

- Scoring-aggregation variants experiment (blend/mean vs min-conjunct) running
- Supporting-roles repair in flight; director-overcapture audit pending
- Event rules verification at 09:00 IST opening (reminder armed)
- Generation export/snapshot hashes still unverified-export markers
- Buyer evidence remains survey-level; no willingness-to-pay validation

## 12. Extraction/parser iteration results (measured, val split only, threshold tuned on train)

| iteration | change | scored val mean F1 | flat-keyset strict mean F1 | zero-F1 rows |
|---|---|---|---|---|
| iter-6 | baseline facets | 0.0638 | 0.0144 | 123/323 |
| iter-7 | type hypernyms (novel→book, documentary→film, miniseries/serial→series), decade parser fix (1906's possessive ≠ decade) | 0.0692 | 0.0172 | 112/323 |
| iter-8 | nat: keys emitted from mention pass (fixes natm:/nat: keyspace misalignment) | 0.0805 | 0.0226 | 98/323 |
| iter-9 | author extraction+parser keys (books by X), taxon keys bird/mammal/plant | 0.0839 | pending | pending |

Controls (B, optimized): BM25 0.076835, hybrid 0.080144. The scored arm is a FLAT PROXY over the same facet facts — graph-native traversal execution is the fidelity test in progress, not a quality claim. Threshold 0.9 selected on train rows only.

Versioning: extract_facets(version=N) gated — v6 baseline frozen; repair computes exact v6→v9 additive deltas. Graph namespace quest-facets-graph-v1 is uniform iter-6 during ingestion; post-ingestion repair upgrades it.

## 13. Graph-native benchmark execution — traversal fidelity vs flat SQL (measured Dec 12 22:33-22:48 UTC)

Facet graph ingestion complete: 325,505 docs, ~3.5M HAS_FACET edges, namespace `quest-facets-graph-v1` on the validation node, 6,490s wall-clock (50.1 docs/s mean; write-bound, zero lease errors at batch-400).

**Traversal arm** (`eval_graph_traversal.py`, strict selectivity-ordered execution of the SAME frozen query-only plans, iter-9 parser): 323/323 val queries executed. mean F1 **0.015**, mean latency **12.24 s/query**, 62 infeasible (seed cardinality >20k — admission control), 74 error rows (30 s server-side timeouts under residual write/compaction load, retriable), 187 ok. flat-keyset strict on the aligned checkpoint: **0.0137**.

**Agreement analysis** (`agreement-iter6.json`): naive exact-set agreement 128/323 = 39.6%. Restricted to rows where BOTH engines fully executed (traversal status ok, neither side at the 500-row storage cap): **96/98 = 97.96% exact agreement**. Divergences fully attributed:

| Cause | Rows | Classification |
|---|---|---|
| Vacuous-truth asymmetry: 84 rows have residual-only groups — flatkeyset treated empty-key clauses as vacuously true (500-cap rows starting idx 0..9) while traversal treated them as unsatisfiable (empty). Root cause of most cap-500 divergences | 84 of 195 divergent | semantic bug BOTH arms — FIXED: residuals now require lexical evidence in the doc's facet keyset, identical in both arms (commit 5df8c07) |
| Cap-involved divergences overlap the above: 173 of 195 divergent rows have a 500-cap side; 84 of those are residual-vacuous, the rest genuinely large strict result sets | overlapping | not additive counts |
| Admission-control asymmetry (traversal marks hot-seed group infeasible→empty; SQL evaluates it) | remainder | semantic design difference |
| Transient 30s timeouts → error rows: 74 rows errored total (NOT disjoint from the divergence counts — an errored row that returns empty pred can coincide with any sql outcome) | 74 of 323 overall | execution robustness, retriable |
| Silent per-doc verify drop ("1947 Thriller novels", 5 docs) | 1 | real bug — fixed: retries + `partial` status (commit 99f7f39) |
| Extraction-tier skew (Flora row: graph vs checkpoint tier mismatch) | 1 | see parity findings |

Correction to the first report: the 74/62/187 split counts query OUTCOMES across all 323 rows, while the agreement analysis counts per-row set equality — the categories overlap and must not be summed as independent failure counts.

**Fact-parity verification (300-doc stratified sample vs iter-9 frozen export, run during live repair):** 174/300 exact; 222 missing edges (`nat:`, `type:book`, `author:` keys — graph base is the buggy-author-window intermediate tier, NOT pure iter-6); ~10 stale extra edges (overrun author keys e.g. `author-ivan-raimi-starring-campbell` — additive repair cannot remove; unreachable by parser-generated queries so retrieval-harmless, but exact-parity-violating). The "iter6-aligned" checkpoint file actually holds an intermediate tier (contains buggy author keys) — the 0.0137 flat-keyset figure reflects that file.

**Correction to earlier claims:** the graph persisted extraction tier is NOT uniform iter-6 as previously recorded — empirical evidence (author overrun keys present, iter-8 nat:/type:book keys absent) places it at the buggy-author intermediate window. The `extraction_fingerprint` field written by ingestion is a hardcoded string and does not attest the module version — recorded as a provenance lesson.

## 14. Scored graph arm added (pending post-writes execution)

`eval_graph_scored.py` executes the identical weighted semantics of `dev_eval_scored2.py` (imports clause_sat/doc_score/KEYW verbatim) over the graph: candidate budget = union of per-key expansions for keys with card ≤ 20k, per-candidate keyset fetch + fid→key inversion against frozen export keyspace, frozen threshold 0.9, same quarantine/gold policy. Smoke under write load: executes correctly (row 1: 2 preds from 2,718 candidates in 66 s). Full 323-row run chained after all writes complete (quiet store) alongside traversal iter-9 + flatkeyset iter-9b + agreement-iter9.

## 15. Saved-query maintenance on actual document corrections (measured, `maint-experiment-v4.json`)

60 real QUEST documents ingested at extraction state v6, corrected toward v9 by the ACTUAL v6->v9 extraction delta, plus editor key-removal/restoration. Answers AND deep proof tuples (key/evidence_id/quote/offsets/source id+version) compared against canonical indexed-SQL strict baseline on identical facts at every stage: exactly equal at all mutation stages. Note: earlier iterations (v2/v3f) are superseded; v3f used a synthetic non-source quote for the proof-change case and is quarantined.

| Case | Result |
|---|---|
| Newly enabled membership (doc gains keys query requires) | verified: Q-gain 0->2 docs after correction |
| Retained-membership proof change (M1b) | verified with REAL alternate literal span: quote `film` at [222,226) of the actual normalized source, evidence_id changed while membership constant |
| Negative-exclusion withdrawal (spurious key removal re-enables doc) | verified: 52->53 |
| Restoration with real v6 extraction span | verified: 53->52 |
| Interrupted write (injected mid-transaction failure) | atomic: zero partial state; 4 concurrent keyset reads during the failing transaction never saw the probe |
| Evidence verification harness | every graph proof tuple at every stage: quote == normalized_source[start:end], recomputed evidence_id match, correct source id/version: 0 violations; deliberate-mismatch negative control catches corruption |
| Cost at 60-doc scale | incremental correction 1.48s vs clean rebuild of the IDENTICAL post-correction state 3.43s; small-scale measurement only, ratio scales with corpus/delta ratio; repeated matched rerun-all-eval timings included in artifact |


Label audit (Dec 13 01:20 UTC): the arm previously labeled "sql-flat" is flat-keyset Python matching over the facet export, NOT SQL. Genuine indexed-SQL replication of strict-evidence-v1 is B's SQLite implementation (byte-identical 323/323 after boundary corrections). The maintenance experiment compared against a Python loop in v4/v5; v6+ uses a genuine SQLite control with recorded query plans.

## 16. Strict arms corrected: strict-evidence-v1 semantics

Vacuous-truth fix (section 13) applied to both strict arms: residual words require substring evidence in the doc's facet keyset. flat-keyset strict iter-9 **0.0802** mean F1 (was 0.0248 pre-fix), 215/323 zero-F1, precision-driven recovery: top rows now exact ("Films about Czech disasters" F1 1.0, "1947 Thriller novels" 0.933). Strict-with-evidence now statistically even with the scored weighted arm (0.0839) and the hybrid control (0.0801) on point estimates — the quality lift comes from the evidence requirement, not weighting; stage isolation is B's replication assignment. Graph-side confirmation pending post-reconcile traversal rerun (chain armed).

Update (Dec 13 ~00:30 UTC): semantics finalized as strict-evidence-v1 (commit 0966851): positive groups require all keys + word-boundary lexical evidence for every residual; keyless-empty clauses unsatisfiable; a NEGATIVE clause excludes only when FULLY satisfied (every key present AND every residual evidenced), not any-atom. Ratified with B as the shared contract. flat-keyset strict under strict-evidence-v1 (full negative clause): **mean F1 0.0853** (216 zero), now the strongest measured arm on identical query-only plans vs scored 0.0839 / hybrid 0.0801 / BM25 0.0768 - the strict evidence requirement plus correct negative semantics beats weighting. Graph-side confirmation chained post-reconcile. Word-boundary detail: regex \b on keyspace text means hyphenated facet values admit partial-token matches (e.g. `bat` evidences on `type:bat`) - documented, identical in both arms.

## 17. Exact scoped reconciliation (running)

Replaces additive repair: per-doc diff vs frozen iter-9 export, missing edges+evidence upserted (v9 spans), stale extras deleted with their evidence, post-write per-doc verify, fail-closed. Progress at last check: 47.4k/325k at ~45 docs/s, zero failures, ~570 stale edges removed in the first tranche.


## Update — 2026-12-13 01:45 UTC: extraction error-class audit (honest-error demonstration asset)

**Confirmed false-positive class with exact evidence** (train/dev audit, test split untouched): Actrius
(QUEST doc 0), a 1997 Catalan-language Spanish drama, carries nat:egypt quote 'Egyptian' [858,866) —
actually Grauman's Egyptian Theatre, a venue — and nat:united-states quote 'American' [881,889) — actually
an American Cinematheque retrospective, an organization. Root cause in quest/facets.py: the version>=8
mention-zone scan promotes ANY demonym mention in the first 1500 chars to nat:, conflating mention with
entailment. The lead-paragraph descriptor scan is the entailment-plausible path; the mention-zone promotion
is not. Second confirmed class, live in the demo catalog: character-vs-cast — Thelma & Louise (idx 705)
yields person:thelma and person:louise APPEARED_IN credits because the cast-list parser splits "stars Geena
Davis as Thelma and Susan Sarandon as Louise" on 'and' without stripping 'as <character>' suffixes.

These are retained as the honest-error demonstration, not hidden: exact offsets and perfect replay propagate
error faithfully; provenance exposes it; the scoped challenge mechanism repairs the specific assertions
while correct support (nat:spain-equivalents, Geena Davis, Susan Sarandon, Brad Pitt) is retained; and the
editor log preserves the correction across rebuilds. iter9 stays frozen as the measured benchmark baseline;
any improved extractor is isolated to train/dev evaluation only, no test tuning. Full audit artifact:
gate-002/extraction-error-audit.json (deterministic sample: val gold docs + first-3000 train rows).

**credit-v2 broad ingest FAILED at ~35.6k/325k docs** (batch 88): transaction drain hit the 30s write timeout
while the validation node was saturated by benchmark reads. quest-full-v2 is a partial namespace and stays quarantined —
port 8012 remains down. It is not needed for the demo path (witness-demo-v7) or the benchmark
(quest-facets-graph-v1). Offline film-only credit delta precomputation is the planned resume path.

## Update — 2026-12-13 01:35 UTC: reconciliation FINAL, v8 editor-log replay, saved-answer workload

**Exact scoped reconciliation COMPLETE**: 325,505/325,505 documents, zero failures since the fail-closed
patch. 148,445 missing edges added, 2,944 stale edges deleted with evidence, every mutated doc re-verified
post-write. `quest-facets-graph-v1` now carries exactly the frozen iter9 export keysets with real extraction
spans. The earlier additive-repair parity caveats (stale overrun keys) are resolved by deletion, not assumption.

**maint-experiment-v8** (artifact sha pending upload; script `scripts/maint_experiment_v8.py`): corrects the
v7 rebuild methodology. Every mutation is recorded in an ordered, versioned editor log (op, doc, key, span
selectors, quote, source id+version). Results at all six stages (baseline, M1-correction, M1b-proof-replace,
M2-neg-removal, M3-restoration, M4-explicit-reversal):

- graph = independent indexed-SQLite on answers AND full canonical proof tuples: True everywhere
- log-replay rebuild (fresh namespace, original corpus + replayed log prefix) exactly reconstructs the
  incremental state, answers and proof tuples: True everywhere
- raw-only rebuild (re-extraction, no log) diverges exactly where editor operations deviate from extraction
  (M1b override, M2 removal, M3 restoration) and reconverges at M4 post-reversal — the lossy negative control
  behaves exactly as theory dictates

**Extraction-version scope of the v8 control (audit correction)**: the raw-only rebuild re-extracts at the
current v9 keyset, while the incremental baseline was ingested at v6 (the experiment's stated starting state).
The control therefore diverges at BASELINE and M1 as well, and for a different reason than the editor log:
extraction-version drift. Stage attribution: baseline/M1 divergence = version drift (mechanical); M1b/M2/M3
divergence = missing editor log (the meaningful loss). The control is valid as a combined lossy negative
control but the editor-log-specific claim rests only on M1b/M2/M3 — and the exact same-log replay success
(True at all six stages, answers and full proof tuples) is unaffected and retained.
- M4 reversal restores the original evidence tuple identity exactly
- stale-source replay fails closed (version validation before write)
- multi-support stress: 30 distinct supports on one relation collected complete via pagination, distinct
  ids, deterministic ordering independent of read order
- evidence verification harness: zero violations across all stages

The v7-era "no rebuild can reconstruct" framing is withdrawn: the correct claim is that rebuilds reconstruct
exactly when given the versioned editor log; extraction-only rebuilds are lossy precisely where human
correction entered the lineage. The editor log is a first-class required input for faithful rebuilds.

**HydraDB product measurement — hot-node scan limits**: scanning the edges of a hot facet node
(type:film, ~134k edges) exceeds the 30s server-side query timeout even when keyset-paginated at 5k rows
per page (`cypher_edge_metadata` timeout); vertex property index candidate scans above 250k rows are
rejected by admission control. Per-document reads (tens of edges each) are the viable full-corpus scan
pattern at this scale. This constrains naive graph-full-scan architectures and directly motivates the
materialized-readback measurement path in the saved-answer workload run.
