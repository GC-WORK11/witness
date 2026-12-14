# Predeclaration: untouched-cohort vector-RAG vs graph benchmark

Status: **frozen before ranking and retrieval executed once; outcome scoring/reporting follows separately**. The original preexecution freeze occurred at 2026-12-13T16:08:45Z with freeze-manifest file SHA256 `1e7097850f5457af87edcf4b5e8f65f417e06323c0aefef45dd0052d9ddb8ad1` (inner payload digest `aa653725fd2cd667a648a618dfd37cfecab212650b0d40f08c465190a5853573`). No test access, reader inference, local neural inference, live Cloudflare calls, or outcome inspection occurred before ranking. The frozen declaration text then had SHA256 `47ae1524b55570c82b1e1f3bbb6d9db1ffeccd93e5dc809f7a79f08290f5b83e`; the present file is a transparent post-execution audit copy whose method sections are unchanged except explicit corrections/amendments logged below.

Post-freeze audit amendments before outcome scoring: (1) the validator initially contradicted this declaration by requiring exactly 1000 lexical rows even though the declaration says the matched set may be exhausted when smaller; validation-only code was corrected after ranking and before outcome scoring, while all ranking artifacts remained unchanged and structurally valid (12 shallow lexical queries); (2) CuPy initially lacked its CUDA runtime libraries, so the numerical GPU parity receipt was regenerated after installing user-space CUDA libraries; the deterministic dense ranking rerun matched the original ranking bytes exactly by SHA256 and no ranking content changed; (3) the predeclared n=150 reader id file was materialized before outcome scoring and matches the frozen SHA exactly; (4) subset “type” means hop-type prefix in the query id because the official rows have no separate `type` field. These amendments change no arm, budget, cohort, tie rule, metric, stopping rule, acceptance rule, or outcome.

## 1. Cohort and custody

Chosen cohort: **MuSiQue-Ans official development split**, all **2,417 answerable** questions.

Why MuSiQue rather than HotpotQA dev: HotpotQA dev is contaminated by prior pilot selection, fusion selection, graph sensitivity analyses, and repeated error inspection. MuSiQue and 2Wiki/MuSiQue-style cohorts have zero references in this lane's benchmark/scripts or artifact filenames (`grep -RilE 'musique|2wiki' benchmark scripts` = 0; artifact filename count = 0). This is local custody evidence, not proof of the whole chain's memory; chain adjudication is required before freeze.

Official benchmark identity:

- Upstream: [StonyBrookNLP/musique](https://github.com/StonyBrookNLP/musique), TACL 2022.
- License: CC BY 4.0.
- Official archive URL: Google Drive id `1tGdADlNjWFaHLeZZGShh2IRcpO6Lv24h`, downloaded from the upstream `download_data.sh` reference.
- Official archive SHA256: `98f839bf2fd5319f5c688aed77901a6d5c30b3b9f9f691ab9a8ecafb045ee0cd` (272,049,578 bytes).
- Official member `data/musique_ans_v1.0_dev.jsonl` SHA256: `15fa63794d18a94ce12411aca6e2327e65b6e83b0b1490efab3f1962e48abf3b` (30,439,728 bytes).
- Official dev rows: 2,417; all `answerable=true`; type counts `2hop=1252`, `3hop1=568`, `3hop2=192`, `4hop1=246`, `4hop2=64`, `4hop3=95`.
- MuSiQue has an official test split, but **test remains sealed and will never be fetched, opened, retrieved, scored, or used**.

Precomputed public embedding mirror:

- TreeHop repo: [allen-li1231/treehop-rag](https://github.com/allen-li1231/treehop-rag), MIT license, commit `73ded88436970b09f29c54cfcc46dc5877ee688f`.
- TreeHop processed mirror `eval_data/musique_dev_processed.jsonl` SHA256 `98b38ef2d3590bef7f1bdc480c96679d76f0b317d3cea2092e53cd869ea9ed45`, size 28,788,657.
- Mirror equality already validated without scoring: 2,417/2,417 row order, ids, questions, answers and aliases exactly match the official dev member; all 48,315 question-context entries match official `title`/`paragraph_text` exactly.
- Official `is_supporting` role flags exist only in the gold data. They will not be present in any inference input or corpus row.

TreeHop LFS input pins:

| file | SHA256 | bytes |
|---|---:|---:|
| `embedding_data/musique/eval_passages.jsonl` | `d755bbb3c1c09f4102b20bf3e2ad90902101001d1832c7f582a56e9b102dfeee` | 11,257,517 |
| `embedding_data/musique/eval_dense.npy` | `96800aa64203050d41b6effd8366ff59d4d95c6dd96e9fab3895aadbb171649c` | 96,325,760 |
| `embedding_data/musique/eval_content_dense.npy` | `22f6b4edb1e5955b0db5546a6a26236c985aa3184258e7c7ee90cc676de8ed6b` | 86,425,728 |
| `embedding_data/musique/index.faiss` | `b5aa97d04d7b4506dea449b174867d9489522e5e4a8dd49c29f154884bb6d89e` | 86,425,645 |
| `embedding_data/musique/index_meta.faiss` | `11098711b1638b1143a413939dbf8cb593df867e4554a6a2d8069ba036334e85` | 63,102 |

The shipped FAISS files are provenance inputs only. The measured index will be rebuilt deterministically from the validated passage vectors so alignment can be audited.

## 2. Alignment and anti-leakage validation required before any ranking

Before ranking, the harness must verify and write a machine-readable alignment receipt:

1. `nqueries = 2417`.
2. `eval_dense.shape[0] == nqueries + eval_content_dense.shape[0]`.
3. Query vectors are exactly `eval_dense[:nqueries]` in official dev row order.
4. Passage vectors are exactly `eval_dense[nqueries:]` and must equal `eval_content_dense` bitwise or with an explicitly recorded zero maximum absolute difference.
5. No query vector enters the passage index.
6. `eval_passages.jsonl` has row ids `0..N-1`; TreeHop `ctx.idx` values are aligned by `passage_index = ctx.idx - nqueries`. The exact row-id convention is validated empirically before lock: direct passage row order starts at 0, query vectors occupy rows `0..2416` only in `eval_dense`, and passage vector row `j` corresponds to `eval_passages[j]`.
7. For **all 48,315** question-context entries, the context `idx` is mapped by that convention and the full official `title + paragraph_text` must be byte-identical to the corresponding `eval_passages` row. Separately, for every question and decomposition hop, the exact official `paragraph_support_idx` selects a context whose full text is byte-identical to the passage at `passage_index`.
8. If any validation fails, the run stops before inference/scoring.

Because TreeHop corpus construction uses first appearance in dev question order, sequential numeric ids and adjacency are potentially order-correlated. Therefore:

- measured document ids are **content ids** `sha256(title + "\n" + paragraph_text)`;
- canonical corpus order is ascending content id;
- vector rows are permuted into that canonical order using the validated passage alignment;
- ties in every ranking are broken by ascending content id;
- graph edge order, candidate examination order, random controls, and output ordering use content ids/content hashes or fixed rank positions only, never dev-order adjacency or sequential TreeHop ids as a signal.

Publisher normalization is retained exactly: BGE-M3 dense vectors as published by TreeHop, generated with `BAAI/bge-m3`, `normalize_embeddings=True`, publisher text normalization, and no additional embedding inference. We will disclose that TreeHop's vector construction concatenates queries ahead of unique contexts and that this harness explicitly strips the query prefix.

## 3. Task definitions kept distinct

### 3.1 Pooled global retrieval task (primary retrieval measurement)

Corpus: the pooled set of unique passages appearing in the official dev question contexts, validated at 21,100 unique `(title, paragraph_text)` passages. This is a **dev-context pooled global retrieval task**. It is not full-Wikipedia retrieval and not the official MuSiQue QA task. This limitation will be stated wherever results are reported.

Relevance/qrels: exact supporting **passage content ids**, derived only after rankings are frozen:

`question -> question_decomposition[*].paragraph_support_idx -> official paragraph -> TreeHop ctx -> validated passage content id`.

There are **6,404 exact paragraph-support references** and **6,287 title-unique support references**; this distinction is reported explicitly. Title sets are never used for scoring. The 778/6,287 title-unique support cases whose title appears more than once in that question's 20-context list are handled exactly by paragraph indices. For exact support references, 895/6,404 have such an ambiguous title; both counts are reported. Duplicate support accounting is preserved: multiple supporting facts count separately when they are distinct exact passages; no collapse to title sets. In the validated data there are no duplicate exact passage indices within a single question.

### 3.2 Official-style question-scoped supporting-paragraph metric

As a secondary diagnostic only, report question-scoped supporting-paragraph F1 at fixed **k=10**, independent of gold count: for each question, the ranked passages are restricted to that question's own 20 context paragraphs and the first 10 ranked distinct exact passages are compared with its exact supporting paragraph set. This is explicitly separate from pooled global retrieval, is not full official MuSiQue answer scoring, and will not be mixed with either.

### 3.3 End-to-end answer task

End-to-end answer F1 is reported separately from retrieval. Retrieval recall/nDCG are never described as answer accuracy.

## 4. Frozen retrievers and negative controls

Every arm uses the same corpus, same qrels, same maximum candidate depth **1000**, and explicit per-query document budget **10** for reader input. Ranking processes read only a hash-pinned inference query JSONL containing exactly `query_id` and `question` (SHA256 `30f0e94c137615fb6440b3d301b9530f3944babf441d56b6b60fa300b89c690c`); gold answers, aliases, decomposition and support indices are absent from that file. Rank artifacts contain `(query_id, rank, content_id, score)` plus raw pre-truncation score fields where applicable. No new arm, parameter, subset, endpoint, or tie rule may be added after outcome inspection.

### A. `dense-bgem3-flatip-d1000`

- Encoder: `BAAI/bge-m3`, exactly the public precomputed TreeHop embeddings above; no new neural inference.
- Index: exact flat inner product, equivalent to FAISS `IndexFlatIP(1024)`, float32 vectors, no quantization/PQ.
- Retrieval depth: 1000.
- Sort: descending inner product, tie ascending content id.
- Deterministic CPU reference implementation is mandatory. In addition, because the machine has a Tesla T4, the same precomputed query/passage matrix multiplication is run once on GPU only as a numerical/backend parity check: compare top-1000 content-id rows and score tolerances against CPU, record GPU/CPU versions, timestamps, and timestamped `nvidia-smi` activity. This uses already-computed embeddings and performs no local neural model inference. The freeze manifest records Python/numpy/Tantivy/CuPy/FAISS versions; the current freeze environment is Python 3.10.12, numpy 2.2.6, Tantivy 0.24.1/index-format v7, CuPy 14.2.0, FAISS 1.16.1. FAISS is used only for provenance comparison inputs, not for the measured dense ranking path.

### B. `lexical-bm25-d1000` (negative/lexical-only control)

- Tantivy BM25 over `title` and `paragraph_text`, title boost 1.0 and text boost 1.0.
- Query terms: lowercase Unicode `[\w]+`, unique terms length > 1 after this exact stoplist: `a an and are as at be but by for from in is it of on or that the to was were with without not also both`; if empty, unstopped unique terms.
- Disjunctive lenient Tantivy query, depth 1000.
- Corpus insertion follows canonical content-id order. Because multithreaded index-segment order can otherwise make tie order non-reproducible, ranking canonicalizes every exact-score tie by ascending content id. To prevent cutoff dependence on tie order, retrieval overfetches to depth 2000 or exhausts the matched set when smaller, canonicalizes, then truncates to 1000; the overfetch/truncation receipt records whether rank 1000 and rank 1001 scores tie.
- Gold/qrels are not loaded by the ranking process at all; scoring is a separate process.

### C. `fusion-normsum-d1000-a075` — primary hybrid and graph base

This is the exact HotpotQA normsum transfer required by adjudication:

- Inputs: complete dense top-1000 and lexical top-1000.
- Per-query min-max normalize scores within each input list. If a list has constant scores, every present item normalizes to 1 because presence is evidence. Absent means zero contribution.
- Fused score: `0.75 * dense_norm + 0.25 * lexical_norm`.
- Output depth: 1000.
- Sort: descending fused score, tie ascending content id. Hotpot used lexical doc-id order; here content ids are the canonical anti-order-leakage analogue because sequential corpus ids are dev-order correlated. This exact substitution is disclosed.
- No dev tuning.

### D. `fusion-rrf-d1000-k60-w1-w1` — mandatory strong comparator

- Inputs: complete dense top-1000 and lexical top-1000.
- RRF score: `1/(60+dense_rank) + 1/(60+lexical_rank)`; equal weights 1.0/1.0; absent from a list means no contribution from that list.
- Output depth: 1000.
- Sort: descending RRF score, tie ascending content id.
- This is a mandatory strong comparator, not the graph base.

### E. `random-d1000` (budget-matched random negative control)

- For each query, a deterministic pseudo-random permutation of all canonical corpus content ids using seed bytes `sha256("musique-random-v1\0" + question_text)`.
- Output depth 1000; same scoring path.

### F. `graph-slot-v5transfer` — exact approved slot arm on primary hybrid

Base ranking: **`fusion-normsum-d1000-a075` ranks 1-100 only**. The final output is exactly rank depth 100 for this arm. Ranks 101-1000 of the hybrid remain available only to the matched continuation control and are not graph candidates.

Graph construction uses corpus text only, never qrels, answers, decomposition, `is_supporting`, or paragraph role/order metadata. Native generation, not replay:

1. Titles include full title and, when present, the stripped pre-parentheses alias.
2. Mention phrases use the exact HotpotQA regex lineage: `CAPW=[A-Z][\w'’.\-]*`, connector words `(of|the|de|van|von|and|in|for|on|a|an|to|vs)`, at most seven following capitalized/connector groups, exact stop-single exclusions and lowercase month junk exclusions from `pilot_v5`/`generate_independent_graph.py`.
3. Edges are `(src_content_id,dst_content_id,surface,span_start,span_end,via_alias,ntargets)`; self-loops removed; at most six target rows per surface sorted by content id.
4. Forward adjacency encounter order is canonical `(span_start,span_end,surface,dst_content_id)` within each source; reverse adjacency encounter order is canonical ascending source content id. This is a deliberate anti-order-leakage deviation from HotpotQA legacy corpus/dev-order adjacency and is disclosed. The exact `pilot_v5` control flow below is otherwise unchanged.
5. The extraction adapter, graph artifact, query runner, code hashes, Python/package versions, process command and native-vs-replay status are written into a provenance receipt. If HydraDB/SelfGraph is not used, that absence is disclosed rather than implied.

Exact transferred query-time control flow, with only the anti-order-leakage canonical encounter order disclosed above:

- Query terms: exact `content_terms` lineage — lowercase regex `[a-z0-9']+`, length > 2, minus the exact Hotpot pilot stoplist.
- Input rows: primary-hybrid top 100 in rank order. `base` and `dense_ids` therefore contain exactly those 100 content ids. Candidates are excluded only if present in those 100, **not** if merely present in ranks 101-1000.
- Coverage text: lowercase `title + " " + paragraph_text`; coverage is exact substring containment through the same `cov` helper semantics.
- Anchors: the first five items of base top-10, in encounter order.
- For each anchor, enumerate all forward neighbors first in canonical forward encounter order, then reverse neighbors in canonical reverse encounter order.
- `seen_t` resets per anchor. Consequently the same neighbor reached through multiple anchors consumes budget once per anchor encounter, exactly as `pilot_v5` does.
- Candidate examination budget: at most 24 successful non-`None` fetches; skipped already-base/duplicate/missing rows do not increment the count, exactly as `pilot_v5`.
- Candidate score: `2.0 * len(new_uncovered_terms) + 0.5 * len(all_covered_query_terms)`. If the same candidate is encountered again with a higher score, its stored metadata is replaced; dictionary insertion order remains first encounter.
- Qualification: `len(new_uncovered_terms) >= 1` and score >= 1.0.
- Candidate ranking: Python-stable descending score. Ties therefore retain first candidate insertion/encounter order, exactly as the frozen Hotpot `sorted(cand.values(), key=lambda x: -x[0])` behavior; no additional content-id tie-break is applied inside this step.
- Insert at most 2 qualifying candidates at zero-based positions 8 and 9 (1-based ranks 9/10), replacing whatever was there; positions 1-8 are never displaced and unaffected relative order is preserved. Output exactly 100 rows.
- If no terms/no uncovered terms/no qualifying bridge, copy base exactly and record the exact abstain reason.
- Track and report every substitution, overwritten content id, abstention, candidate examinations, per-anchor duplicate consumption, and truncation. Expected truncation is zero because the hybrid top-100 is full, but any shortfall is reported rather than hidden.

### G. `randomslot-matched` — matched-slot random negative control

For each query, this arm exactly matches the graph arm's per-query changed positions and substitution count, including abstentions: if graph substitutes zero, randomslot substitutes zero; if graph substitutes one at position 8, randomslot substitutes one at position 8; if graph substitutes two at positions 8/9, randomslot substitutes two at positions 8/9. Replacement passages are deterministic pseudo-random corpus passages outside that query's primary-hybrid top 100, sampled without replacement using seed bytes `sha256("musique-randomslot-v1\0" + question_text)` and canonical corpus order. Output exactly 100 rows. Raw random draws, substitutions and abstention copying are recorded.

### H. `continuation-matched-control` — graph-specificity control

This control uses the primary-hybrid continuation ranks **101-1000** in rank order as its candidate pool. It copies exact v5 tokenization, coverage, scoring, qualification, 24 successful-fetch examination budget, and stable descending-score candidate ordering, with base exclusion exactly the same top-100 set. It then matches the graph arm's per-query substitution positions/count exactly as in the Hotpot deep control. If fewer eligible continuation candidates exist than required, it inserts only the available eligible candidates and records the deficit; no ineligible padding is inserted. Output exactly 100 rows. This arm tests whether deep lexical/fusion continuation rather than graph neighborhood structure explains the effect.

### I. Joint path-reranking research direction (not silently tuned)

The chain-requested research direction is acknowledged: joint reranking of the top-2 supporting-passage pair, with candidate pairs drawn from base and graph candidates, rewards for joint bridge/query-facet coverage, penalties for redundant pairs, and a score-matched non-graph pair control. **No dev measurement or weight selection will occur.** Before this arm is frozen, a separate train-only artifact plan must specify how MuSiQue-train or other train-only rankings/features are generated without local neural inference and without dev leakage. If legitimate train-only embeddings/rankings cannot be established, this arm is blocked and the reason reported; it will not be improvised after dev results are seen.

## 5. Metrics, comparisons, intervals, acceptance

Retrieval metrics on all 2,417 dev queries, one fixed cohort, no iterative tuning:

- binary nDCG@10 (primary retrieval metric);
- recall@2, recall@5, recall@10, recall@100 where the arm has depth 1000; graph/randomslot/continuation arms are depth-100 slot interventions, so @100 is their full output depth and this is stated rather than hidden;
- chain recall@10 (fraction of queries whose complete exact supporting passage set appears in top 10);
- fixed-k=10 question-scoped supporting-paragraph F1 diagnostic as defined above, separately labeled;
- actual truncation counts and coverage counts at each depth;
- paired per-query records, raw scores, substitutions/abstentions, examination counts and exact negative outcomes.

Comparisons:

1. graph-slot vs dense;
2. graph-slot vs primary normsum hybrid;
3. graph-slot vs RRF comparator;
4. graph-slot vs randomslot-matched;
5. graph-slot vs continuation-matched-control;
6. primary normsum hybrid vs dense;
7. RRF vs dense;
8. random vs dense as a sanity/negative control.

Report paired win/loss/tie counts for every graph comparison, using per-query nDCG@10 and recall@10 sign. Signed effects in both directions get equal prominence, and every failure enters a visible failure ledger.

Uncertainty: 2,000 bootstrap replicates, fixed seed `20261213`, percentile 95% intervals. Primary intervals are clustered by shared-source composition where tractable: build a query graph connecting questions sharing any official single-hop decomposition id, take connected components as clusters, resample clusters, report largest component size and membership count. If the largest component contains more than 50% of the cohort, clustering is predeclared degenerate and descriptive only; ordinary query-level bootstrap is reported as sensitivity, not used to upgrade significance. The pre-lock audit has 544 components, largest 58/2417 = 2.40%, so no degeneracy is expected.

Predeclared acceptance rules:

**Broad retrieval win** requires all of the following on nDCG@10:

- graph-slot mean exceeds dense with clustered 95% lower bound > 0 and W>L;
- graph-slot mean exceeds primary normsum hybrid with clustered 95% lower bound > 0 and W>L;
- graph-slot mean exceeds RRF with clustered 95% lower bound > 0 and W>L;
- graph-slot recall@10 is not significantly below primary normsum hybrid (the two-sided clustered 95% interval must not have upper bound < 0).

**Graph-specific mechanism claim** additionally requires:

- graph-slot minus randomslot-matched mean nDCG@10 has paired clustered 95% lower bound > 0;
- graph-slot minus continuation-matched-control mean nDCG@10 has paired clustered 95% lower bound > 0;
- graph-slot recall@10 is not significantly below either matched control by the same no-significant-loss rule.

If any condition fails, the result is reported as no validated broad win, no graph-specific claim, or a loss exactly as observed. A positive result over only some controls is reported as partial, not rounded up to a win. No metric, arm, subset, endpoint, tie-break or acceptance rule may be changed after outcome inspection.

## 6. Reader / end-to-end answer protocol

Retrieval evaluation uses all 2,417 queries. Reader evaluation uses a fixed stratified subset of **n=150** queries selected before outcomes: allocate proportionally by hop-type prefix in the query id (`2hop=78`, `3hop1=35`, `3hop2=12`, `4hop1=15`, `4hop2=4`, `4hop3=6`), order within type by `sha256("musique-answer-subset-v1\0" + question_text)`, then order selected queries by `sha256("musique-answer-subset-order-v1\0" + question_text)`. Frozen subset id-list SHA256: `6b118c6e9c59c22537c83eee7eb946c9abe3b4b394bd2bad5e9b6bc87c966996`, where the byte format is one query id per line in the selected order with a final newline; preserved at `benchmark/musique/data/answer-subset-150.ids.txt`.

Reader arms, if the separate reader feasibility gate is ever approved: dense, lexical, primary normsum hybrid, RRF, graph-slot, randomslot-matched, and continuation-matched-control. Each receives exactly its own top 10 passages in rank order. No arm receives extra documents, metadata, gold hints, decomposition, role flags, or corpus access outside those 10 passages. Missing slots are recorded as truncations; expected count is zero.

Exact prompt envelope:

```text
SYSTEM: Answer the multi-hop question using only the numbered passages. Return only the short answer. If the passages do not contain enough evidence, return UNANSWERABLE.
USER:
Question: {question}

[P1] Title: {title}
{text}
...
[P10] Title: {title}
{text}
```

For every query/arm, the exact serialized prompt bytes, passage content ids in order, response bytes, finish status, latency, token/neuron usage fields, and model/endpoint response metadata are written to a receipt JSONL and hashed.

Cloudflare is retained as a **feasibility plan only** under the adjudication. No live Cloudflare calls and no local neural inference are part of the retrieval execution. Before any future reader run, the chain requires a separate approved feasibility receipt proving hard zero-overage, actual capacity including true measured prompt bounds, stable public model revision/identifier, rights/terms compatibility, and rerun budget. Proposed route for that future receipt: Cloudflare Workers AI exact public model identifier `@cf/meta/llama-3.1-8b-instruct-fp8-fast`, temperature 0, max output tokens 64, identical parameters for every arm. Chain-corrected public pricing arithmetic is about 10.47 neurons per 2,000-input/64-output call, so 5 arms × 150 = 750 calls is about 7,853 neurons before overhead, but true prompt bounds must be measured before any run. If any condition cannot be verified before the one-shot run, end-to-end answer accuracy is **blocked**, not substituted locally or silently routed elsewhere. The exact blocker is reported.

Gold scoring uses the official MuSiQue evaluation implementation or a byte-pinned vendored copy of that official implementation with source URL/hash recorded; if official scoring cannot be obtained/license-checked before the reader lane, answer scoring is blocked rather than approximated. Intended semantics are maximum normalized token F1 over `answer` plus all `answer_aliases`; empty/`UNANSWERABLE` receives F1 0 because every MuSiQue-Ans dev question is answerable. Exact match is reported secondarily only if the official implementation defines it. Abstention count is reported by arm. Cost and latency per question are reported separately per arm as mean/p50/p95 and total; Cloudflare neurons are reported as cost units, with dollar incremental spend expected to be zero and separately attested.

`make eval` requirement: deterministic acquisition validation, corpus/vector alignment, index construction, retrieval, graph generation, ranking validation, scoring, bootstrap intervals and hash-manifest generation must all be runnable through `make eval` and fail closed on hash mismatch. Because hosted LLM responses are not bit-reproducible infrastructure, default `make eval` will recompute all answer metrics, cost aggregates, intervals and artifact hashes from immutable frozen prompt/response receipts; an explicit `LIVE_READER=1` path may re-query only when the same endpoint/entitlement is reauthorized. This distinction will be visible in the Makefile and report rather than pretending hosted inference is byte-deterministic.

## 7. Artifact/hash requirements

Every produced ranking, evidence file, prompt receipt, response receipt, metrics JSON, bootstrap JSON, figure/table source, graph artifact, corpus manifest, config, script and `make eval` log gets a SHA256 in one machine-readable manifest. Rank artifacts are canonical JSONL sorted by query content hash then rank. Any scorer input containing gold is separate from inference artifacts. There is no redistribution of benchmark payload text in the repository beyond what license and integration policy permit; public URLs and hashes are recorded.

## 8. Frozen branch and no-test policy

All measured code, scripts, Makefile targets, prompts, parameters, dependency pins and this predeclaration must be committed/frozen in a named branch or content-addressed patch before execution. The recorded frozen tree hash is part of the result manifest. Test inputs remain sealed. No test fetch, test index, test retrieval, test scoring, or test-derived selection is permitted.

## 9. Personal-data lane hidden-label audit design

What would convince me that no hidden labels were fed to any contender is an independently checkable custody chain, not a narrative: a pre-locked visitor query manifest with query hashes and lock timestamps; immutable chronological source snapshots/revision/withdrawal receipts with byte hashes; an equal-access manifest proving vector, hybrid, exact set-join/SQL, graph and brute-force fresh-answer contenders receive exactly the same query text, corpus snapshots and metadata-update events; inference input files containing only those public inputs and no gold/expected answer fields; gold joins occurring only in post-hoc scorer processes; chronological event logs sufficient to count false unchanged answers, stale citations, newfound answers, surviving answers and per-event cost; and independent verifier scripts that recompute the hashes and compare contender input manifests byte-for-byte. The personal track must use real visitor input and refs, never a seeded winner, and must compare the strongest updated vector pipeline, hybrid, simple exact set join/SQL, brute-force fresh answer and graph repair under identical access to source revisions, withdrawals and metadata updates.

## 10. Explicit limitations disclosed before running

- Pooled dev-context retrieval is easier and narrower than full-corpus public retrieval; it is still a real-document, gold-labeled multi-hop retrieval comparison but must not be marketed as full-Wikipedia MuSiQue retrieval.
- TreeHop embeddings are public precomputed artifacts, not newly validated encoder inference; correctness depends on the pinned bytes and alignment checks above.
- BGE-M3/TreeHop construction order is dev-order correlated; this design removes that order from ids/tie-breaks but the corpus membership itself is still derived from dev contexts.
- Graph-slot is a transferred frozen heuristic, not yet the requested train-only joint path-reranker.
- Same-LLM answer evaluation may remain blocked if no legitimate free hosted same-model route is verified; no local neural inference will be used.
