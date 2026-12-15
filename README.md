# Witness

**Graph retrieval and incremental answer repair.** Witness ingests your sources into a versioned knowledge graph with evidence provenance — extracted assertions carry their quote, character offsets, and source version; visitor-supplied scratch facts without source evidence are labeled as such rather than silently treated as sourced. When a sourced fact is corrected or retracted, Witness computes affected saved answers, surviving answers, and newly surfacing answers; in the measured demo correction cycle, undo restores the prior result state exactly. The public demo uses ephemeral overlay evaluation rather than persistent catalog mutation.

Vector retrieval finds text that looks relevant. It cannot tell you which answers depended on a fact that stopped being true.

**Witness vs vector retrieval — measured numbers with reproduction status disclosed per claim:**

| axis | vector RAG | Witness | source |
|---|---|---|---|
| retrieval quality, HotpotQA full dev cohort, lexsynth+CE cascade (nDCG@10) | 82.27 dense+CE | **85.39** (+3.1 SIG; CE is neural/GPU-measured) | [synthesis](artifacts/synthesis-experiment.md) |
| retrieval quality, MuSiQue-Ans untouched cohort (nDCG@10, cross-encoder cascade) | 63.59 dense+CE | 64.16 union-pool+CE; small mean advantage over dense+CE, but no win vs strongest hybrid | [benchmark](benchmark/musique/frozen/) |
| first-stage retrieval, HotpotQA synthesis artifact inside dense+BM25-exposed control pools (nDCG@10) | 72.33 dense | **77.42** (+5.1 SIG; trivial lexical perturbation beats PPR channel, so not PPR causal evidence) | [matrix](artifacts/consolidated-controlled-matrix.md) |
| end-to-end query latency (fixed pool, identical CPU; local bge-small proxy) | 14.8 ms internal | 10.2 ms internal | [report](benchmark/latency-memory/REPORT.md) — custody repair pending; not actual Cohere dense-system measurement |
| retrieval memory footprint (same 1,000-doc pool; local bge-small proxy) | 1.54 MB internal | 0.75 MB internal | [report](benchmark/latency-memory/REPORT.md) — custody repair pending; Cohere-1024 dense matrix would be larger |
| re-validating 10,000 standing answers after one correction | ~355 s retrieval-only arithmetic estimate | not measured at 10k standing answers; current verification scan scales with requested collections | [report](benchmark/churn-cost/README.md) |
| knowing which answers a retraction breaks | dependency not represented in a standard vector index | exact within the tested dependency model, with quote/character-offset proof | structural |

Full methodology, cohort-selection disclosures, and per-arm tables below — read them before citing any number.

**Measured correction economics** ([benchmark/churn-cost](benchmark/churn-cost/README.md)): re-validating 1,000 standing answers after one correction gives a vector-RAG retrieval-only arithmetic estimate of about 35.5 seconds (batch-amortized exact-scan constant, excluding regeneration). Witness computes exact impact without re-deriving every answer; the end-to-end ratio is deployment- and network-dependent rather than a portable constant. In the reproducible public-internet harness measurement against the Render deployment on 2026-12-14, one-collection impact averaged 769.7 ms wall time. This measurement does **not** establish fixed 5x / 46x / 461x ratios for 100 / 1,000 / 10,000 standing answers in the current engine, because the engine re-verifies every requested collection and no 10,000-standing-answer Witness measurement exists. A standard vector index does not represent this dependency structure; closing the gap requires additional structure outside vector retrieval itself.

**Ingestion-cost evidence — internal measurement, custody repair pending** ([benchmark/ingestion-cost](benchmark/ingestion-cost/README.md), 1,200 train-context passages, single-thread CPU): spaCy noun-chunk extraction used in lexical seeding measured **9.0 ms/passage** vs 26.2 ms for all-MiniLM-L6-v2 embeddings (**2.91x cheaper**) and 53.4 ms for bge-small (**5.91x cheaper**). These numbers are not yet outsider-reproducible because raw timing artifacts, sample generation, summaries, validation outputs, and checksum custody are absent. Also, spaCy is **not** the current independent benchmark graph indexing path: that scan uses a capitalized-phrase regex, as the ingestion benchmark README itself discloses. The embedding side is a small local-model proxy rather than the actual Cohere embed-english-v3 pipeline, and the sample is reconstructed train context rather than the unsplit BEIR corpus. Do not cite this as reproduced evidence until custody lands.

**Scaling evidence** ([benchmark/scaling](benchmark/scaling/README.md), train-query workload only — dev/test never touched): **custody incomplete — do not cite these numbers yet.** The summary matrix reports production `witness.fusion` mean per-query latency below a scipy-precomputed-CSR reference at 50k/100k passages, but the exact measured `witness.fusion` module, raw per-query rows/logs, graph/sample/seed artifacts, and scaling checksum manifest are not present in this checkout, so the claim is not independently reproducible here. The summary also reports a major memory/setup tradeoff (production peak RSS about 9x scipy at 100k); latency-only headlines are incomplete, and the comparison is a warm-service public retrieval call versus a prenormalized scipy propagation reference rather than a same-primitive benchmark.

**Internal retrieval latency and memory measurement, custody repair pending** ([benchmark/latency-memory](benchmark/latency-memory/REPORT.md), fixed 1000-doc frozen pool, 240 dev queries, identical CPU): end-to-end query latency graph **10.2 ms** vs dense **14.8 ms** mean — the graph is faster end-to-end because neural query encoding dominates the dense pipeline (~14.5 ms) while the graph's spaCy parse costs ~8 ms. Memory: graph store **0.75 MB** vs dense matrix **1.54 MB** for the same pool. Honest disclosure: the bare scan core favors dense (0.25 ms vs 2.5 ms) — a measurement no user ever experiences — and the end-to-end inversion is hardware-dependent. Both directions are published in the report. The dense side is a local 384-dimensional bge-small proxy, not the actual precomputed 1,024-dimensional Cohere benchmark system, and the fixed pool is exposure-biased toward passages appearing in dense top-100 candidate pools.

Root integrity manifest: `SHA256SUMS` covers the pinned root release/evidence files explicitly listed in it — `sha256sum -c --quiet SHA256SUMS && echo integrity-verified` verifies that subset byte-exactly on a fresh clone. It is not a complete manifest of every benchmark measurement artifact; benchmark-specific custody is validated by the benchmark harness and frozen-evidence verifier. (Artifact filenames embed content hashes of the uncompressed payloads; the manifest hashes the shipped files byte-for-byte.)

## Install

```bash
# CRITICAL: never `pip install witness-sdk` — that PyPI name belongs to an unrelated
# third-party telemetry package. The distribution is witness-graph-sdk, installed
# from the local wheel or checkout only:
pip install ./witness-sdk  # local checkout (distribution: witness-graph-sdk)
```

Requires a running [HydraDB](https://github.com/hydra-db/hydradb) (or compatible bolt endpoint) and [SelfGraph](https://github.com/hydra-db/selfgraph) 0.3+. No vector index required. No fixed catalog — start from an empty namespace with your own schema.

**Architecture depth:** [docs/HYDRA-ARCHITECTURE.md](docs/HYDRA-ARCHITECTURE.md) maps every subsystem to its actual HydraDB usage — two-store serverless topology, graph-traversal retrieval, correction propagation as graph operations — including the honest boundaries of what is HydraDB-native today.

## Cache contract

`impact` caches per-collection baselines for speed. Freshness is exact only for mutations mediated
by the same client instance: cross-instance writes are not detectable through the store (no atomic
cross-instance revision exists in the HydraDB dialect). Shared-writer deployments must construct
`WitnessClient(..., baseline_cache=False)`. The oracle validation (on by default) verifies that the
selective rerun set is rerun-all-equivalent — it compares each collection's before/after diff against
the selective prediction and reports any mismatch. It does not detect cross-instance staleness of a
cached baseline, because the same cached baseline feeds both sides of that comparison; disabling the
cache is the only correct mode for shared-writer deployments.

## 60-second quickstart

```bash
export WITNESS_TOKEN_FILE=/path/to/auth-token
python -m witness.quickstart
```

Ingests three sentences through a toy domain adapter, runs a typed query with an exclusion, corrects one fact, shows the unseen winner that surfaces in the affected saved query, and undoes it — printing and asserting before/after/undo at each step. See [witness-sdk/docs/quickstart.md](witness-sdk/docs/quickstart.md) for the full contract.

## What the SDK gives you

- `ingest_text` / `ingest_extraction` / `ingest_record` — stream or batch with provenance; deterministic ids; idempotent upserts (re-ingesting identical input creates no duplicate edges)
- `execute` — typed conjunctive/disjunctive queries with exact proof paths: assertion ids, quotes, character offsets, source versions
- `impact` — correct or retract any assertion/evidence/source and compute affected saved queries: lost answers, **unseen winners** (answers that newly qualify, e.g. when an exclusion loses support), surviving alternatives, proof-only changes — validated against an independent full-rerun oracle and designed to fail closed on mismatch
- undo — inverse overlay is designed and tested to restore the baseline exactly
- a C++20 native engine (versioned C ABI) with three wired entry points inside real requests: `wn_intersect` (positive-constraint posting intersections in `execute`), `wn_select_affected` (dependency-based affected-query selection in `impact`), `wn_support_delta` (entity-level added/lost deltas in difference computation). Exclusion handling is Python-side; no native call is implied beyond these three. Disable with `WITNESS_NATIVE=0`; a missing or ABI-mismatched library raises rather than silently substituting

Domain extraction is pluggable (`witness.extraction.TypedExtractor`); film-credit and clinical-trial adapters ship in `witness.adapters` as reference implementations.

## Reference applications

- **Recut** — film-credit editor: dispute a credit, see which collections go wrong and why, undo
- **First Call** — clinical-trial prerequisites: paste a registry link, get exact-support eligibility facts

## Benchmark reproduction

Reproduce the published numbers below (requires Python 3.11+ and the `zstd` CLI):

**Prerequisite: python3.11+ and GNU make** (on Ubuntu 22.04: `sudo apt install python3.11` — machines with only python3.10 fail setup early with a clear error).

```bash
# one-time setup: creates benchmark/.venv with the pinned dependency tree (needs network):
make -f benchmark/Makefile.hotpotqa-reproduce setup-python
# then, with no network or GPU required:
make eval
```

`make eval` validates frozen-ranking custody byte-exactly and recomputes the published first-stage metrics from the frozen per-query payloads for both benchmarks — dense-only, hybrid graph-off, and graph-on arms are all scored, with paired bootstrap intervals and per-query win/loss/tie counts (unclustered raw-count semantics, labeled in the output). It also recomputes the frozen HotpotQA cross-encoder cascade metrics and train-cohort CE analysis and clustered uncertainty intervals. It does not currently recompute the lexical/union-PPR ladder, scaling latency, or latency-memory measurements. The reader/answer lane emits machine-readable blocked status rather than a fabricated accuracy number. Full regeneration from raw public inputs (network + CPU, multi-GB) is documented in `benchmark/`.

Results as observed, published without framing. All numbers are nDCG@10 in percent on the same scale.

**How each number was produced — read this before the table.** HotpotQA's scored generation pipeline is standalone Python operating on frozen local ranking artifacts: the graph intervention was computed by deterministic re-scoring code, not by querying a live database. Separately, a real HydraDB/SelfGraph bounded-prefix replay — `benchmark/hotpotqa/hydra_alpha075d1k_replay.py` — re-executed the intervention through actual HydraDB reads over local text and reproduced the frozen rankings exactly (5,447/5,447 query outputs matched and the final rank-consistent artifact SHA256 was byte-exact, zero mismatches; proof, exact two-run lineage, and artifact hashes in [`evidence/hydra-replay/INDEX.md`](evidence/hydra-replay/INDEX.md) (the α=.75 depth1000 hybrid+graph receipt — distinct from the dense+graph experiment in [`evidence/hydra-scale-full-report.md`](evidence/hydra-scale-full-report.md))). The installed-SDK incremental repair path is a different test again: it exercises the shipped wheel end-to-end against live HydraDB (see the package harness). MuSiQue's generation backend is the same standalone-Python scored-generation pattern over its frozen rankings, with the same frozen-input custody discipline.

| benchmark cohort | graph-armed nDCG@10 (%) | strongest hybrid (%) | dense-only (%) | verdict |
|---|---|---|---|---|
| MuSiQue-Ans dev (2,417, untouched, post-freeze selection) | 59.75 | 59.90 | 55.23 | **no broad graph win** — small significant gain only over matched slot controls |
| HotpotQA dev (5,447, selection-contaminated) | 75.78 | 75.07 | 72.33 | large positive, but dev informed design iteration — mechanism demonstration, not clean generalization |

**MuSiQue cross-encoder cascade measurement (same frozen rankings, zero-shot bge-reranker-v2-m3 — post-freeze methodology, artifacts sha256-pinned in `benchmark/musique/frozen/`):**

| arm | nDCG@10 (%) | recall@10 (%) |
|---|---|---|
| dense + CE | 63.59 | 64.37 |
| normsum + CE | 64.15 | 65.18 |
| graph + CE | 63.93 | 64.87 |
| union-pool + CE | 64.16 | 65.22 |

Read honestly: the cascade lifts every arm by ~4-9 points. The union-pool witness system beats vector-RAG dense-only **without CE** by **+8.93 nDCG / +7.28 recall**, but that is not a like-for-like cascade comparison. Against dense+CE, union-pool+CE is +0.57 nDCG / +0.84 recall in mean, with an adverse nDCG win/loss profile (78 wins / 139 losses / 2200 ties). Against the strongest hybrid + CE, union-pool+CE is statistical parity (nDCG +0.006 points and recall +0.038 points, both intervals include zero), while graph+CE is slightly worse than normsum+CE: mean nDCG −0.22 points and recall −0.30 points, both small but significant under clustered paired bootstrap; nDCG raw win/loss is nearly balanced (41/36) but recall is adverse (11/33). The predeclared no-broad-win verdict stands unchanged. The scorer was validated before scoring: no-CE arms reproduce the predeclared frozen numbers exactly. Two incidents during this measurement are documented in `benchmark/musique/audit-correction-supplement/`: a content-index permutation that the validation suite caught before publication, and a stale-analysis overwrite failure caught by manual re-verification — both artifacts of the wrong runs preserved in custody.

**Lexically-seeded graph retrieval, controlled full-cohort measurement (HotpotQA dev 5,447, byte-identical frozen depth-1000 pools across arms, test split sealed):** the scoreable lexical/union output artifacts are shipped in `artifacts/` with compressed and uncompressed sha256 inventory, and the shipped scorer independently recomputes their published metrics. That verifies the measured artifact outcomes; it does **not** regenerate the pipeline, because `run_pilot_union.py`, `nputil.py`, `control-pool-full-flat.jsonl`, and declared spaCy/model dependencies remain absent from this checkout. The summary reports personalized PageRank seeded by lowercased noun-phrase surface matches at **0.7659 nDCG@10 / 0.7765 recall@10** against dense-only vector RAG's 0.7233/0.7297. For the lexical-only reweighting arithmetic, CPU/no-GPU local execution is the correct narrow scope claim, but spaCy's trained parser/tagger/tok2vec components mean “zero neural model” would be false. The union-PPR generation script additionally loads bge-small neural embeddings and auto-selects CUDA when available.
Measured artifact ladder — outcome-verifiable from shipped scoreable bytes, not pipeline-regenerated (nDCG@10 / recall@10):

| arm | nDCG@10 | recall@10 |
|---|---|---|
| dense-only vector RAG | 0.7233 | 0.7297 |
| hybrid fusion, no graph intervention | 0.7507 | 0.7581 |
| coverage-bridge insertion (augment_v5) | 0.7578 | 0.7774 |
| lexical-seeded PPR (local CPU reweighting; not neural-free) | 0.7659 | 0.7765 |
| union-seeded PPR | 0.7686 | 0.7798 |
| dense + cross-encoder cascade | 0.8227 | 0.8168 |
| hybrid + cross-encoder cascade | 0.8353 | 0.8334 |
| lexical-PPR + cross-encoder cascade | 0.8430 | 0.8437 |
| union-PPR + cross-encoder cascade | 0.8453 | 0.8474 |
| coverage-bridge + cross-encoder cascade | 0.8481 | 0.8516 |

**Synthesis — artifact-validated composition, causal inversion not resolved (2026-12-15, full cohort):** augment_v5 coverage insertion over union-PPR, then cross-encoder, produces **0.8550 nDCG@10 / 0.8615 recall@10**; the lexical-seeded variant produces **0.8539 / 0.8595**, statistically indistinguishable from the union-seeded variant at cascade level in independent clustered bootstrap. Independent rescoring reproduces these shipped synthesis/lexsynth artifact metrics exactly and confirms significance over the already-public dense+CE, graphon+CE, and unionpool+CE artifacts; the scoreable synthesis/lexsynth rows and all four lexical/union-PPR comparator artifacts are published in this checkout under `artifacts/` as zstd-compressed payloads with sha256 inventories and CUSTODY.md documentation — every published pairwise artifact outcome is independently score-verifiable with the shipped scorer (fresh-clone custody verification exits 0). This verifies outcomes, not generation provenance. The independent mention graph can be regenerated from pinned public inputs and the graphon control reproduced byte-exactly by Child-D. The union-PPR seeding path itself uses a neural bge-small embedding model and auto-selects CUDA when available, while lexical seeding uses spaCy trained-pipeline noun chunks; all controlled depth-1000 candidate pools inherit dense+BM25 exposure, so these artifacts do not demonstrate standalone dense-free retrieval; moreover the measured cascade adds a neural cross-encoder measured on GPU; “zero neural components” is false both because spaCy noun-chunking uses trained tok2vec/tagger/parser components and because CE itself is neural. Most importantly, replacing the PPR channel with a trivial lexical-overlap channel while retaining the same 75% dense+BM25 hybrid-fusion backbone significantly beats both synthesis first-stage arms even before insertion; after the same coverage insertion the chain-internal channel definition reaches **0.792478/0.813659** vs synthesis **0.774235/0.795208** and lexsynth **0.772161/0.793372**. This is a same-alpha mechanism substitution, not standalone lexical retrieval — pure lexical-only diagnostics are much weaker — but it still refutes PPR necessity and the “inversion resolved” mechanism story at first stage; independent reproduction directionally confirms the refutation with a documented exactness gap against those chain-internal figures. Post-hoc slot audit shows insertion is sparse missing-bridge repair rather than broad ranking improvement: in the trivial-bigram control only 155/2,292 inserted targets are relevant while 23/2,292 displaced documents are relevant, producing exactly 155 improved and 23 worsened queries. Cascade-level trivial+insertion CE evidence is now published in the next paragraph; treat synthesis as strong artifact-validated evidence for coverage insertion, not proof of the proposed PPR+insertion mechanism. Insertion-cost **0.208 ms/query** lacks raw-artifact custody but is magnitude-plausible (Child-D independently measured 0.171 ms mean for the exact mechanism); it must be read with the corpus-scale graph cost — 778.7MB serialized but about 8.11GB additional RSS once the mandatory lowercased corpus dictionary is loaded with it — and ~115ms/query PPR cost. Full report: [`artifacts/synthesis-experiment.md`](artifacts/synthesis-experiment.md).

**Trivial-control cascade verdict — the strongest measured cell, and what is actually causal (2026-12-15, independent reproduction):** the trivial surface-bigram control — 75% dense+BM25 hybrid backbone plus 25% raw bigram surface overlap, no graph propagation, no PPR anywhere — composed with the same coverage-bridge insertion and the same cross-encoder cascade scores **0.8583 nDCG@10 / 0.8672 recall@10** on the full dev cohort, the strongest retrieval cell measured on this benchmark. It significantly beats every PPR-channel cascade on both metrics under paired bootstrap: vs unionsynth+CE +0.0033/+0.0057, vs lexsynth+CE +0.0044/+0.0077, vs unionpool+CE +0.0091/+0.0135 — all intervals excluding zero. **PPR reweighting is therefore refuted at cascade level, not merely dispensable.** What survives every control as the causal graph mechanism is coverage insertion itself — mention-graph traversal that finds and inserts missing-bridge documents the pool lacks. Insertion lifts the trivial base significantly (+0.0043 nDCG / +0.0116 recall, both significant, 147 wins vs 21 losses) independently of which reweighting channel sits beneath it, and the slot audit shows why it works: inserted targets are relevant 7.8% of the time while the displaced bottom-slot documents are relevant 0.87% of the time — sparse repair of nearly worthless positions. The honest consequence for the architecture story: the graph-structured value is the mention graph and the coverage mechanism, not personalized PageRank; the strongest measured system is a hybrid-dense-backbone composition, disclosed exactly as such — 75% of its fusion weight is dense+BM25, the cross-encoder is neural, and this is dev-only retrieval evidence inside dense+BM25-exposed control pools, not standalone dense-free retrieval. Independent reproduction confirmed direction and significance with a documented 0.0074 exactness gap against chain-internal channel semantics — the spec-custody gap is published, not hidden. Full reproduction report, variant definitions, significance matrix, and byte-verifiable artifacts: [`artifacts/trivial-control-reproduction.md`](artifacts/trivial-control-reproduction.md) with custody in [`artifacts/CUSTODY.md`](artifacts/CUSTODY.md).

Cascade-inversion and seed-type artifact outcomes are now score-verifiable from the shipped rows, but raw bootstrap outputs/seeds and generation scripts are still not committed. No mechanism-level lesson should be drawn merely from outcome verification. Honest boundaries: dev-only retrieval metrics, pool-local noun-phrase co-occurrence graphs without typed relations, no answer-accuracy claim, and no public causal graph claim until same-pool artifacts beat direct lexical-overlap controls under cluster-aware paired bootstrap.

**Train-cohort generalization (2,000 never-touched HotpotQA train queries, measured after the dev pipeline froze — [`benchmark/hotpotqa/train-generalization/`](benchmark/hotpotqa/train-generalization/)):** dense-only 71.73 / dense+CE **82.45** nDCG@10 — the cascade margin (+10.72 nDCG / +9.25 recall) is numerically larger than on dev (+9.94 / +8.71), but clustered-bootstrap train-minus-dev margin differences include zero (+0.00766 nDCG [−0.00199,+0.01705]; +0.00535 recall [−0.00517,+0.01646]). Dense-only and dense+CE absolute levels are statistically compatible across cohorts. This supports large-magnitude transfer of the zero-shot cascade effect, not proof that the train margin is larger or identical; independent pre-registration evidence for the train-cohort seed is absent.

**Cross-encoder cascade (HotpotQA dev, frozen candidates, bge-reranker-v2-m3 re-ordering only — no new text, no new candidates, no test split):**

| arm | nDCG@10 (%) | recall@10 (%) |
|---|---|---|
| vector RAG dense-only | 72.33 | 72.97 |
| dense + cross-encoder re-rank | 82.27 | 81.68 |
| graph-on + cross-encoder re-rank | 84.81 | 85.16 |
| union-pool + cross-encoder re-rank | 84.93 | 85.37 |

Here **union-pool** means the union of dense and graph-on CE-scored candidate rows keyed by best CE score — not the separate union-seeded PPR arm in the controlled ladder above.

The graph signal survives the strongest non-graph pipeline measured here: cross-encoder reranking is the largest non-graph lever in this benchmark, and the graph-armed cascade still beats dense+CE by +2.5 nDCG@10 / +3.5 recall@10. Margins against first-stage dense-only without CE are not like-for-like cascade comparisons and are not used as headline evidence. Frozen byte-pinned artifacts and the exact rerun commands are in [`benchmark/hotpotqa/ce/`](benchmark/hotpotqa/ce/). Same honesty caveat as every dev number above: dev informed design iteration.

[`benchmark/`](benchmark/) contains the deterministic harnesses: pinned public inputs, strict scoring, freeze audit, predeclarations, failure ledgers, and the full reports including the negative results that are part of the honest record. Test splits remain sealed.

## Submission compliance map — every requirement, verbatim evidence

| requirement | where it is satisfied |
|---|---|
| deployed product, not just a benchmark script | https://witness-demo.onrender.com — root is the editorial proof site; https://witness-demo.onrender.com/playground.html is the live Correction Playground (live extraction, character-offset provenance where extracted evidence exists, ephemeral retract/undo), with the Recut and First Call consumer/registry demos at `/app.html` |
| benchmark harness in a repo folder | `benchmark/` — hotpotqa, musique, scaling, ingestion-cost, churn-cost, latency-memory harnesses; `make eval` recomputes the frozen core HotpotQA/MuSiQue metrics and verifies train/CE custody, but does not recompute every scaling, lexical/union-PPR, latency-memory, ingestion-cost, insertion-cost, or CE-regeneration claim |
| public benchmark with real documents, gold answers, official test split | HotpotQA (dev split scored, test sealed — never touched) + MuSiQue-Ans (untouched cohort frozen before any outcome inspection) |
| beat vector RAG on the same text with the same LLM | **partial / not literally satisfied as written**: the evidence is retrieval-level, with no LLM answer generation in any arm. Lexsynth+CE **85.39 vs dense+CE 82.27 nDCG@10 (+0.0313 [+0.0279,+0.0345] SIG)** on HotpotQA dev, but this is not same-LLM end-to-end answer accuracy. Controlled pools inherit dense+BM25 exposure; MuSiQue transfer does not beat strongest hybrid and is published as a negative. |
| accuracy reported | retrieval accuracy is reported as nDCG@10 / recall@10 per arm with paired-bootstrap intervals and per-query W/L/T. End-to-end answer accuracy is **not** reported: the reader/answer lane emits blocked status rather than fabricating a number. |
| cost per question | insertion marginal query cost 0.208 ms mean in the cited analysis only after corpus-scale state is loaded; the current Python graph+mandatory corpus representation measured about 8.11GB additional RSS in Child-D audit. No fixed correction-cost ratio is established. Ingestion evidence compares extraction vs embedding encoding only, not total graph-vs-vector indexing, and remains custody-repair pending. |
| latency per question | latency-memory reports include pipeline-stage breakdowns, but public custody remains incomplete; do not present 10.2ms/14.8ms as outsider-reproduced canonical-cascade evidence yet |
| open-source repository | this repo — Apache-2.0 license, no credentials, frozen artifacts hash-pinned |
| no gaming/overtuning | test split sealed, alpha fixed by pre-registered sweep, mechanism parameters inherited in the synthesis composition, negative results and statistical-power corrections published. HotpotQA dev remains selection-contaminated and is labeled mechanism evidence rather than clean generalization; untouched train/MuSiQue cohorts are disclosed separately. |

## SDK cascade stage

`witness.rerank.CrossEncoder` — the cross-encoder re-ranking stage from the measured cascade, as a first-class SDK API (torch/transformers optional at inference time only):

```python
from witness.rerank import CrossEncoder
ce = CrossEncoder()                      # bge-reranker-v2-m3, GPU auto-detect
ranked = ce.rerank(query, candidates)    # candidates: [(doc_id, passage_text)]
```

## License

Apache-2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
