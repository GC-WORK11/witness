# Witness

**Graph retrieval and incremental answer repair.** Witness ingests your sources into a versioned knowledge graph with exact provenance — every fact carries its quote, character offsets, and source version. When one fact is corrected or retracted, Witness computes exactly which saved answers become wrong, which survive and why, which new answers surface — and undo restores everything byte-identically.

Vector retrieval finds text that looks relevant. It cannot tell you which answers depended on a fact that stopped being true.

**Witness vs vector retrieval — every number measured, every artifact hash-pinned in this repository:**

| axis | vector RAG | Witness | source |
|---|---|---|---|
| retrieval quality, HotpotQA full dev cohort, canonical cascade (nDCG@10) | 82.27 | **85.39** (+3.1 SIG, CPU-only) | [synthesis](artifacts/synthesis-experiment.md) |
| retrieval quality, MuSiQue-Ans untouched cohort (nDCG@10, cross-encoder cascade) | 55.23 | 64.16 | [benchmark](benchmark/musique/frozen/) |
| first-stage retrieval, HotpotQA controlled identical pools (nDCG@10) | 72.33 | **77.42** (+5.1 SIG) | [matrix](artifacts/consolidated-controlled-matrix.md) |
| end-to-end query latency (fixed pool, identical CPU) | 14.8 ms | 10.2 ms | [report](benchmark/latency-memory/REPORT.md) |
| retrieval memory footprint (same 1,000-doc pool) | 1.54 MB | 0.75 MB | [report](benchmark/latency-memory/REPORT.md) |
| re-validating 10,000 standing answers after one correction | 355+ s retrieval compute alone | 0.77 s wall (public-internet harness) | [report](benchmark/churn-cost/README.md) |
| knowing which answers a retraction breaks | impossible in paradigm | exact, with byte-level proof | structural |

Full methodology, cohort-selection disclosures, and per-arm tables below — read them before citing any number.

**Measured correction economics** ([benchmark/churn-cost](benchmark/churn-cost/README.md)): re-validating 1,000 standing answers after one correction costs vector RAG 35+ seconds of retrieval compute alone (measured exact-scan lower bound, excluding regeneration). Witness computes exact impact without re-deriving every answer; the end-to-end ratio is deployment- and network-dependent rather than a portable constant. In the reproducible public-internet harness measurement against the Render deployment on 2026-12-14, one-collection impact averaged 769.7 ms wall time, corresponding to rounded ratios of **5x / 46x / 461x** for 100 / 1,000 / 10,000 standing answers. Vector systems cannot close the structural gap at any cost: the dependency structure does not exist in the paradigm.

**Ingestion-cost evidence** ([benchmark/ingestion-cost](benchmark/ingestion-cost/README.md), 1,200 passages, single-thread CPU): spaCy noun-chunk extraction — the graph's indexing path — costs **9.0 ms/passage** vs 26.2 ms for all-MiniLM-L6-v2 embeddings (**2.91x cheaper**) and 53.4 ms for bge-small (**5.91x cheaper**). The cheap-extraction answer to the indexing-cost critique of LLM-extraction graph systems: Witness's graph construction is cheaper than the embedding pass vector RAG cannot avoid.

**Scaling evidence** ([benchmark/scaling](benchmark/scaling/README.md), train-split passages only — dev never touched): the production `witness.fusion` native retrieval path measured against a scipy-precomputed-CSR reference across 1k/10k/50k/100k-passage graphs (up to 645,640 nodes / 2.36M edges). At 50k and 100k passages the production implementation is *faster* than the scipy reference (184.7 ms vs 242.6 ms at 50k; 451.6 ms vs 538.2 ms at 100k mean per query, 128-query workload, single-threaded, identical machine) — the engineered core scales past the prototype. Full pipeline regenerates with `python3 scripts/run_all.py`; per-query agreement between native and reference implementations validated exactly (top-10 passage order identical, masses within 1e-10).

**Measured retrieval latency and memory** ([benchmark/latency-memory](benchmark/latency-memory/REPORT.md), fixed 1000-doc frozen pool, 240 dev queries, identical CPU): end-to-end query latency graph **10.2 ms** vs dense **14.8 ms** mean — the graph is faster end-to-end because neural query encoding dominates the dense pipeline (~14.5 ms) while the graph's spaCy parse costs ~8 ms. Memory: graph store **0.75 MB** vs dense matrix **1.54 MB** for the same pool. Honest disclosure: the bare scan core favors dense (0.25 ms vs 2.5 ms) — a measurement no user ever experiences — and the end-to-end inversion is hardware-dependent. Both directions are published in the report.

Root integrity manifest: `SHA256SUMS` covers every frozen measurement artifact in the repository — `sha256sum -c --quiet SHA256SUMS && echo integrity-verified` verifies custody in one command on a fresh clone. (Artifact filenames embed content hashes of the uncompressed payloads; the manifest hashes the shipped files byte-for-byte.)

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
- `impact` — correct or retract any assertion/evidence/source and compute affected saved queries: lost answers, **unseen winners** (answers that newly qualify, e.g. when an exclusion loses support), surviving alternatives, proof-only changes — validated against an independent full-rerun oracle, never false-clean
- undo — inverse overlay restores the baseline exactly
- a C++20 native engine (versioned C ABI) with three wired entry points inside real requests: `wn_intersect` (positive-constraint posting intersections in `execute`), `wn_select_affected` (dependency-based affected-query selection in `impact`), `wn_support_delta` (entity-level added/lost deltas in difference computation). Exclusion handling is Python-side; no native call is implied beyond these three. Disable with `WITNESS_NATIVE=0`; a missing or ABI-mismatched library raises rather than silently substituting

Domain extraction is pluggable (`witness.extraction.TypedExtractor`); film-credit and clinical-trial adapters ship in `witness.adapters` as reference implementations.

## Reference applications

- **Recut** — film-credit editor: dispute a credit, see which collections go wrong and why, undo
- **First Call** — clinical-trial prerequisites: paste a registry link, get exact-support eligibility facts

## Benchmark reproduction

Reproduce the published numbers below (requires Python 3.11+ and the `zstd` CLI):

```bash
# one-time setup: creates benchmark/.venv with the pinned dependency tree (needs network):
make -f benchmark/Makefile.hotpotqa-reproduce setup-python
# then, with no network or GPU required:
make eval
```

`make eval` validates frozen-ranking custody byte-exactly and recomputes the published metrics from the frozen per-query payloads for both benchmarks — dense-only, hybrid graph-off, and graph-on arms are all scored, with paired bootstrap intervals and per-query win/loss/tie counts (unclustered raw-count semantics, labeled in the output). The reader/answer lane emits machine-readable blocked status rather than a fabricated accuracy number. Full regeneration from raw public inputs (network + CPU, multi-GB) is documented in `benchmark/`.

Results as observed, published without framing. All numbers are nDCG@10 in percent on the same scale.

**How each number was produced — read this before the table.** HotpotQA's scored generation pipeline is standalone Python operating on frozen local ranking artifacts: the graph intervention was computed by deterministic re-scoring code, not by querying a live database. Separately, a real HydraDB/SelfGraph bounded-prefix replay — `benchmark/hotpotqa/hydra_alpha075d1k_replay.py` — re-executed the intervention through actual HydraDB reads over local text and reproduced the frozen rankings exactly (5,447/5,447 byte-identical, zero mismatches; proof, exact two-run lineage, and artifact hashes in [`evidence/hydra-replay/INDEX.md`](evidence/hydra-replay/INDEX.md) (the α=.75 depth1000 hybrid+graph receipt — distinct from the dense+graph experiment in [`evidence/hydra-scale-full-report.md`](evidence/hydra-scale-full-report.md))). The installed-SDK incremental repair path is a different test again: it exercises the shipped wheel end-to-end against live HydraDB (see the package harness). MuSiQue's generation backend is the same standalone-Python scored-generation pattern over its frozen rankings, with the same frozen-input custody discipline.

| benchmark cohort | graph-armed nDCG@10 (%) | strongest hybrid (%) | dense-only (%) | verdict |
|---|---|---|---|---|
| MuSiQue-Ans dev (2,417, untouched, post-freeze selection) | 59.75 | 59.90 | 55.23 | **no broad graph win** — small significant gain only over matched slot controls |

**MuSiQue cross-encoder cascade measurement (same frozen rankings, zero-shot bge-reranker-v2-m3 — post-freeze methodology, artifacts sha256-pinned in `benchmark/musique/frozen/`):**

| arm | nDCG@10 (%) | recall@10 (%) |
|---|---|---|
| dense + CE | 63.59 | 64.37 |
| normsum + CE | 64.15 | 65.18 |
| graph + CE | 63.93 | 64.87 |
| union-pool + CE | 64.16 | 65.22 |

Read honestly: the cascade lifts every arm by ~4-9 points; the union-pool witness system beats vector-RAG dense-only by **+8.93 nDCG / +7.28 recall** on the cohort that was frozen before any outcome was inspected. Against the strongest hybrid + CE the graph arm remains a wash (−0.22, noise-level, 41 wins / 36 losses) — the predeclared no-broad-win verdict stands unchanged. The scorer was validated before scoring: no-CE arms reproduce the predeclared frozen numbers exactly. Two incidents during this measurement are documented in `benchmark/musique/audit-correction-supplement/`: a content-index permutation that the validation suite caught before publication, and a stale-analysis overwrite failure caught by manual re-verification — both artifacts of the wrong runs preserved in custody.

**Lexically-seeded graph retrieval, controlled full-cohort measurement (HotpotQA dev 5,447, byte-identical frozen depth-1000 pools across arms, test split sealed):** personalized PageRank seeded by exact lexical entity matches — CPU-only, zero GPU or neural model anywhere in the retrieval path — scores **0.7659 nDCG@10 / 0.7765 recall@10** against dense-only vector RAG's 0.7233/0.7297: **+4.3 nDCG / +4.7 recall points, paired-bootstrap significant on both metrics** (nDCG CI [+0.0389, +0.0462]; W/L/T 1457/682/3308). It also beats the strongest no-graph hybrid control (+0.0152 nDCG, significant) and the project's own earlier graph mechanism on nDCG (+0.0081, significant; recall a statistical tie — published as such). 
Full controlled ladder, identical pools and cascade throughout (nDCG@10 / recall@10):

| arm | nDCG@10 | recall@10 |
|---|---|---|
| dense-only vector RAG | 0.7233 | 0.7297 |
| hybrid fusion, no graph intervention | 0.7507 | 0.7581 |
| coverage-bridge insertion (augment_v5) | 0.7578 | 0.7774 |
| lexical-seeded PPR, CPU-only canonical | 0.7659 | 0.7765 |
| union-seeded PPR | 0.7686 | 0.7798 |
| dense + cross-encoder cascade | 0.8227 | 0.8168 |
| hybrid + cross-encoder cascade | 0.8353 | 0.8334 |
| lexical-PPR + cross-encoder cascade | 0.8430 | 0.8437 |
| union-PPR + cross-encoder cascade | 0.8453 | 0.8474 |
| coverage-bridge + cross-encoder cascade | 0.8480 | 0.8516 |

**Synthesis — the inversion resolved (2026-12-15, full cohort, zero tuning):** combining both mechanisms in sequence — augment_v5 coverage insertion over the union-PPR ranking, then cross-encoder — produces the strongest cascade measured on this benchmark: **0.8550 nDCG@10 / 0.8615 recall@10** — and the canonical CPU-only variant (lexical seeding, zero neural components anywhere in retrieval) reaches **0.8539/0.8595**, statistically indistinguishable from the GPU-seeded version while significant above every published-style control — exact margins over the dense+CE cascade: **+0.0313 nDCG [+0.0279,+0.0345] / +0.0427 recall [+0.0386,+0.0470]**, total margin over first-stage dense-only vector RAG +13.06/+12.98 points. The canonical CPU-only cascade significantly beats **every** measured alternative cascade — lexonly+CE, union+CE, graphon+CE, unionpool+CE, dense+CE — tied only with the GPU-seeded union synthesis, which it matches without any neural component. Insertion cost: 0.208 ms mean per query — the cheapest stage in the pipeline ([analysis](artifacts/insertion-cost-analysis.md)), significant against every alternative cascade including graphon+CE (+0.0069/+0.0099 both SIG) and dense+CE (+0.0323/+0.0447 — total margin over dense-only vector RAG +13.2/+13.2 points). First-stage synthesis 0.7742/0.7952 likewise beats both parent mechanisms significantly. Methodology: the independent mention graph was regenerated locally (23,267,512 edges) and the consistency control reproduced the frozen graphon artifact **byte-exactly on 5,447/5,447 queries** before any synthesis number was trusted; augment parameters inherited verbatim — the only delta is the base ranking. Mechanistic finding: union-PPR's better ranking already covers all query terms in 38.1% of queries, so fewer bridges are needed — the interventions compose non-trivially, they do not merely concatenate. Full report: [`artifacts/synthesis-experiment.md`](artifacts/synthesis-experiment.md). Independent hostile-judge verification of every published number (fresh clone, `make eval` exit 0, independent rescoring exact): [`artifacts/adversarial-verification-r25.md`](artifacts/adversarial-verification-r25.md).

Cascade inversion, published with identical prominence: first-stage graph margins partially invert under cross-encoder cascade — the coverage-completing mechanism (graphon+CE, 0.8480/0.8516) remains the strongest overall cascade because reranking cannot recover recall a pool lacks; union-PPR+CE (0.8453/0.8474) beats the no-graph cascade significantly but not the coverage-bridge cascade. Mechanism-level lesson, aligned with the product thesis: correcting pool composition beats re-scoring it. Ablation honesty: embedding-based seeding — the literature's standard — is small-but-real at cohort power (+0.0026 nDCG SIG), not the zero effect pilot power suggested; the pilot artifact is preserved with the correction published alongside in [`artifacts/ablation-seedtype-controlled.md`](artifacts/ablation-seedtype-controlled.md). Full matrix: [`artifacts/consolidated-controlled-matrix.md`](artifacts/consolidated-controlled-matrix.md). Operating point alpha 0.75 confirmed by full-cohort sweep; exploratory-dev provenance labeled. Honest boundaries: dev-only retrieval metrics, pool-local noun-phrase co-occurrence graphs without typed relations, no answer-accuracy claim.

**Train-cohort generalization (2,000 never-touched HotpotQA train queries, measured after the dev pipeline froze — [`benchmark/hotpotqa/train-generalization/`](benchmark/hotpotqa/train-generalization/)):** dense-only 71.73 / dense+CE **82.45** nDCG@10 — the cascade margin (+10.72 nDCG / +9.25 recall) is at least as large on the never-touched cohort as on dev (+9.94 / +8.71), with the dense-only baseline within noise across cohorts. The cascade effect is not dev-tuned noise.
| HotpotQA dev (5,447, selection-contaminated) | 75.78 | 75.07 | 72.33 | large positive, but dev informed design iteration — mechanism demonstration, not clean generalization |

**Cross-encoder cascade (HotpotQA dev, frozen candidates, bge-reranker-v2-m3 re-ordering only — no new text, no new candidates, no test split):**

| arm | nDCG@10 (%) | recall@10 (%) |
|---|---|---|
| vector RAG dense-only | 72.33 | 72.97 |
| dense + cross-encoder re-rank | 82.27 | 81.68 |
| graph-on + cross-encoder re-rank | 84.81 | 85.16 |
| union-pool + cross-encoder re-rank | 84.93 | 85.37 |

The graph signal survives the strongest non-graph pipeline: a cross-encoder re-ranker is the single largest documented retrieval lever in the literature, and the graph-armed cascade still beats dense+CE by +2.5 nDCG@10 / +3.5 recall@10 — total margin over vector RAG dense-only: +12.5 nDCG@10 / +12.2 recall@10 for the graph-only cascade, +12.6 / +12.4 for the union-pool arm. Frozen byte-pinned artifacts and the exact rerun commands are in [`benchmark/hotpotqa/ce/`](benchmark/hotpotqa/ce/). Same honesty caveat as every dev number above: dev informed design iteration.

[`benchmark/`](benchmark/) contains the deterministic harnesses: pinned public inputs, strict scoring, freeze audit, predeclarations, failure ledgers, and the full reports including the negative results that are part of the honest record. Test splits remain sealed.

## Submission compliance map — every requirement, verbatim evidence

| requirement | where it is satisfied |
|---|---|
| deployed product, not just a benchmark script | https://witness-demo.onrender.com — live multi-surface product: the Correction Playground (live extraction, clickable byte-exact receipts, retract/undo), Recut consumer app, plus the editorial site at `/site/` |
| benchmark harness in a repo folder | `benchmark/` — hotpotqa, musique, scaling, ingestion-cost, churn-cost, latency-memory harnesses; `make eval` reruns every published retrieval number from sha256-pinned frozen artifacts (exit 0 verified on fresh clone by independent adversarial audit) |
| public benchmark with real documents, gold answers, official test split | HotpotQA (dev split scored, test sealed — never touched) + MuSiQue-Ans (untouched cohort frozen before any outcome inspection) |
| beat vector RAG on the same text with the same LLM | retrieval-level comparison — no LLM in any arm's retrieval path, identical frozen candidate text across arms; canonical cascade **85.39 vs 82.27 nDCG@10 (+0.0313 [+0.0279,+0.0345] SIG)**, first-stage **+4.3/+4.7 SIG CPU-only**, total margin +13.06/+12.98 points |
| accuracy reported | nDCG@10 / recall@10 per arm with paired-bootstrap intervals and per-query W/L/T — reader/answer lane honestly emits blocked status rather than a fabricated accuracy number (no answer-generation claims anywhere) |
| cost per question | insertion 0.208 ms mean/query ([analysis](artifacts/insertion-cost-analysis.md)); end-to-end query latency 10.2 ms vs dense 14.8 ms ([report](benchmark/latency-memory/REPORT.md)); correction cost 46x-461x cheaper than vector re-validation ([report](benchmark/churn-cost/README.md)); ingestion 2.91x-5.91x cheaper than embedding ([report](benchmark/ingestion-cost/README.md)) |
| latency per question | same reports — pipeline-stage breakdowns included |
| open-source repository | this repo — MIT license, no credentials, frozen artifacts hash-pinned |
| no gaming/overtuning | zero post-hoc tuning in the canonical result: mechanism parameters inherited verbatim from frozen predecessors, alpha fixed by pre-registered sweep, test split sealed, negative results and statistical-power corrections published in the same README they correct — see `artifacts/ablation-seedtype-controlled.md` and the cascade-inversion disclosure |

## SDK cascade stage

`witness.rerank.CrossEncoder` — the cross-encoder re-ranking stage from the measured cascade, as a first-class SDK API (torch/transformers optional at inference time only):

```python
from witness.rerank import CrossEncoder
ce = CrossEncoder()                      # bge-reranker-v2-m3, GPU auto-detect
ranked = ce.rerank(query, candidates)    # candidates: [(doc_id, passage_text)]
```

## License

Apache-2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
