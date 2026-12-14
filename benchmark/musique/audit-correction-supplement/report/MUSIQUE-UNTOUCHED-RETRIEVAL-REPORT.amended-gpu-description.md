# MuSiQue untouched-cohort retrieval result

## Verdict

**No broad graph win.** The predeclared broad-win gate is **false** because the graph slot intervention loses significantly to the strongest primary hybrid (`fusion-normsum-d1000-a075`). This negative result is the central finding.

There is a **small positive graph-specific effect** against the matched random-slot and continuation controls, so the exact predeclared graph-specific gate is true. It is not large enough to support a broad “graph beats vector/hybrid RAG” claim: primary normsum hybrid remains the best overall arm by nDCG@10 and recall@10.

- broad retrieval win: **False**
- graph-specific claim: **True**
- graph minus primary hybrid nDCG@10: **-0.001475**, 95% clustered CI [-0.002613, -0.000379], W/L/T 17/42/2358
- graph minus primary hybrid recall@10: **-0.003551**, 95% clustered CI [-0.006259, -0.000958], W/L/T 17/41/2359
- graph minus dense nDCG@10: **+0.045249**, but the primary hybrid alone is +0.046724 over dense, so the graph adds nothing over that hybrid.

## Scope and custody

- Cohort: MuSiQue-Ans official **development** split only, 2,417 answerable questions. Test split was never accessed.
- Retrieval corpus: the 21,100 unique passages appearing in those questions' official 20-context lists. This is **pooled dev-context retrieval**, not full-Wikipedia retrieval and not the official question-scoped supporting-paragraph task. Those labels are kept distinct throughout.
- Qrels: exact `paragraph_support_idx -> ctx -> passage[ctx.idx - 2417]` content IDs. Title sets were never used. Validation: 48,315/48,315 ctx rows exact; 48,315/48,315 passage identities exact; 6,404 exact support references; 6,287 title-unique support references; 895 exact support refs and 778 title-unique refs have duplicated titles in their question context list; zero duplicate exact supports within a query.
- Dense vectors: TreeHop public precomputed BGE-M3 embeddings. `eval_dense[2417:] == eval_content_dense` exactly (max abs diff 0.0); no query vectors entered the passage corpus; no local neural inference was run.
- Ranking processes read only inference query rows containing exactly `query_id` and `question` (`30f0e94c137615fb6440b3d301b9530f3944babf441d56b6b60fa300b89c690c`). Gold/qrels were read only by the separate scorer.

## Execution and audit trail

- Original preexecution freeze: file SHA256 `1e7097850f5457af87edcf4b5e8f65f417e06323c0aefef45dd0052d9ddb8ad1`, inner payload digest `aa653725fd2cd667a648a618dfd37cfecab212650b0d40f08c465190a5853573`.
- Retrieval executed once after that freeze. Structural validation final: PASS, zero errors. The synthetic exact-transfer smoke test passed 25/25 comparisons against the frozen Hotpot `pilot_v5.augment_v5` control flow before freezing.
- Validator correction disclosed: the first validator incorrectly required exactly 1000 lexical rows although the frozen declaration says lexical output may exhaust a smaller matched set. This was corrected after ranking and before outcome scoring; ranking artifacts were unchanged. 12/2417 lexical queries are shallow (minimum depth 437).
- GPU parity: PASS on Tesla T4 using precomputed vectors only. Top-1 mismatches 0; top-1000 overlap min 0.999/mean 0.999995; max abs score diff 1.132488e-06. The initial CuPy import lacked user-space CUDA libraries; after installing them, the deterministic dense rerun matched the original dense bytes exactly (`ac46e4f66e63f54c4038b282808a5e4c2c3b57a3acb81dc7bc42d359bb91ac73`). No ranking content changed. The nvidia-smi 0%/615 MiB row was sampled after matrix multiplication, not during the kernel.
- Scoring correction disclosed: the first metrics JSON (`7a48f8d7467a432fa704116ce38f2af972f85d3dc6841356680ef4f7ac92082c`) put positive comparisons in the failure ledger when the broad gate failed. The ledger logic was corrected and scoring rerun with unchanged inputs/rankings; numerical metrics are unchanged. Final metrics SHA256 is below.
- Reader subset: predeclared n=150 ids materialized before scoring and match exact SHA256 `6b118c6e9c59c22537c83eee7eb946c9abe3b4b394bd2bad5e9b6bc87c966996`. No reader ran.

## Arm metrics

nDCG uses binary exact-support relevance. W/L/T below is wins/losses/ties. Question-scoped F1 is a secondary diagnostic at fixed k=10 after filtering each ranking to that question's own 20 contexts; it is not the official full task metric.

| arm | nDCG@10 | recall@2 | recall@5 | recall@10 | recall@100 | chain recall@10 | q-scoped F1@10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dense BGE-M3 flat-IP | 0.552266 | 0.380051 | 0.495690 | 0.579368 | 0.789133 | 0.240794 | 0.341363 |
| Lexical BM25 | 0.502551 | 0.348055 | 0.436767 | 0.506930 | 0.684595 | 0.138188 | 0.257476 |
| Primary normsum hybrid .75/.25 | 0.598990 | 0.416046 | 0.538960 | 0.618811 | 0.802338 | 0.270997 | 0.333346 |
| RRF k60 comparator | 0.578304 | 0.397462 | 0.515205 | 0.603331 | 0.793477 | 0.242449 | 0.308517 |
| Random control | 0.000280 | 0.000138 | 0.000241 | 0.000448 | 0.004137 | 0.000000 | 0.018492 |
| Graph slot transfer | 0.597514 | 0.416046 | 0.538960 | 0.615260 | 0.798786 | 0.270170 | 0.309862 |
| Random-slot matched control | 0.596366 | 0.416046 | 0.538960 | 0.612536 | 0.796063 | 0.266860 | 0.308790 |
| Continuation matched control | 0.596778 | 0.416046 | 0.538960 | 0.613536 | 0.797062 | 0.266860 | 0.309114 |

## Paired comparisons

| comparison | nDCG@10 diff | clustered 95% CI | nDCG W/L/T | recall@10 diff | clustered 95% CI | recall W/L/T |
|---|---:|---:|---:|---:|---:|---:|
| graph-dense | +0.045249 | [+0.037652, +0.052284] | 908/309/1200 | +0.035892 | [+0.027219, +0.044684] | 322/72/2023 |
| graph-normsum | -0.001475 | [-0.002613, -0.000379] | 17/42/2358 | -0.003551 | [-0.006259, -0.000958] | 17/41/2359 |
| graph-rrf | +0.019210 | [+0.010336, +0.028744] | 698/525/1194 | +0.011929 | [+0.000692, +0.023662] | 258/201/1958 |
| graph-randomslot | +0.001148 | [+0.000547, +0.001903] | 20/0/2397 | +0.002724 | [+0.001329, +0.004496] | 20/0/2397 |
| graph-continuation | +0.000736 | [+0.000056, +0.001565] | 20/7/2390 | +0.001724 | [+0.000135, +0.003644] | 20/7/2390 |
| normsum-dense | +0.046724 | [+0.039310, +0.053711] | 910/306/1201 | +0.039443 | [+0.030841, +0.047863] | 321/51/2045 |
| rrf-dense | +0.026038 | [+0.012183, +0.039148] | 928/614/875 | +0.023962 | [+0.008606, +0.039808] | 432/265/1720 |
| random-dense | -0.551986 | [-0.580458, -0.525616] | 0/2271/146 | -0.578920 | [-0.611784, -0.547154] | 0/2269/148 |

Negative control sanity: random depth-1000 retrieval has nDCG@10 0.000280 and recall@10 0.000448, far below all real retrievers.

## Slot-intervention evidence

- Native mention graph: 39,279 edges, 21,100 sources, 3,491 targets; zero quote mismatches; no HydraDB/SelfGraph/replay used for this experiment.
- Graph substitution occurred in 655/2417 queries: 304 one insertion, 351 two insertions, 1,762 zero insertions.
- Abstentions: 1,330 no qualifying bridge; 432 top-10 already covered all query content terms.
- Mean successful graph examinations: 11.503/24; mean cross-anchor duplicate consumption 1.279.
- Randomslot matched per-query substitution positions/counts exactly, including abstentions.
- Continuation control used the same positions and insertion attempt counts, with predeclared eligibility deficits: 85 queries missing one insertion and 22 missing two (129 total missing insertions).

## Failure ledger

```json
[
  {
    "comparison": "graph-normsum",
    "ndcg10_ci95": [
      -0.002613417911999111,
      -0.0003791132000725186
    ],
    "ndcg10_diff": -0.0014754394767256445,
    "ndcg10_positive": false,
    "ndcg10_wlt": {
      "losses": 42,
      "mean_diff": -0.0014754394767256445,
      "ties": 2358,
      "wins": 17
    },
    "recall10_ci95": [
      -0.006258638822779017,
      -0.0009577775846265687
    ],
    "recall10_diff": -0.003551234312508619,
    "recall10_no_loss": false,
    "recall10_wlt": {
      "losses": 41,
      "mean_diff": -0.003551234312508619,
      "ties": 2359,
      "wins": 17
    }
  }
]
```

Interpretation: the only failed acceptance comparison is graph versus primary normsum hybrid, but it is decisive for the broad-win claim. Graph versus dense and RRF are positive; those positives do not rescue the broad claim because the primary hybrid is stronger than both.

## Runtime/cost diagnostics

These are harness wall-clock diagnostics on this VM, not product latency claims:

- full retrieval execution: 288.08s total, 119.19 ms/question across 2,417 queries, including all arms/control generation and artifact writing
- dense CPU retrieval stage: 23.46s (9.71 ms/question)
- lexical stage: 83.40s (34.51 ms/question)
- graph/randomslot/continuation slot stage: 39.72s (16.43 ms/question)
- T4 GPU parity matrix multiply: 0.597s, parity only
- incremental dollar spend: zero; no hosted model/API call was made
- reader cost/latency: not measured because same-LLM reader feasibility remains gated/blocked

## Artifact hashes

### Ranking artifacts

- `continuation-matched-control.top100.jsonl`: `00baf5e649d0f38ac8871e4c2c0a34c97fab177b6d1a838da555a84547911cef`
- `dense-bgem3-flatip-d1000.top1000.jsonl`: `ac46e4f66e63f54c4038b282808a5e4c2c3b57a3acb81dc7bc42d359bb91ac73`
- `fusion-normsum-d1000-a075.top1000.jsonl`: `b866e330e1ec74d79800ee8ed049a5493498b238c6f682d649b043e08ef2e663`
- `fusion-rrf-d1000-k60-w1-w1.top1000.jsonl`: `c9ca943c0622dce2007b40e80a8a9a78b9849b3ce52d10a9027bed1bf61431a4`
- `graph-slot-v5transfer.top100.jsonl`: `35a26be44626fab404bcc581c3cdc19dc2ba19a33e9eb3d72829636c57cb1eb4`
- `lexical-bm25-d1000.top1000.jsonl`: `4ddb2f527b3239d911f0d9cd6ab7a22ee9e4c4c395f76c6022e32d71b66baab3`
- `random-d1000.top1000.jsonl`: `13261c16ca9922170cc9e3f58f26839ae0b2f5e14f00c0fec8109af7749e7994`
- `randomslot-matched.top100.jsonl`: `6b295792611639007d9799035e96b1a58d2f7796d075d2210b8fb3b10a19f86b`

### Audit/evidence files

- `preexecution-freeze.json`: `1e7097850f5457af87edcf4b5e8f65f417e06323c0aefef45dd0052d9ddb8ad1`
- `postretrieval-code-audit.json`: `17048c6dd7c3e2b912397e95953d6f8b860ad27351d3763801fe82d601b1da71`
- `run-manifest.json`: `afa9f468d4ff3a3245c1b6d13214ce00595aaa07de3b46f1775bdcd789a3b59e`
- `gpu-parity.json`: `27bd9a542adcabcb56eebb100c676772783317f79408505f3a11783f8dc9a7fb`
- `retrieval-metrics.json`: `c5feea68b93ef79e8958bb6e7593f3001705ef6d36faa7ebe2daf2f39880868c`
- `retrieval-metrics.perquery.jsonl`: `48550e2fe3d9bcd9a979f63b56e3218367783fd388dffeccb1142722813ff3c9`
- `initial failure-ledger-bug metrics`: `7a48f8d7467a432fa704116ce38f2af972f85d3dc6841356680ef4f7ac92082c`
- `input-validation-full.json`: `97919296da9fae21ac30c59b9b68c9ce94bc941f8c06007b59cb1b3d9e3a9288`
- `answer-subset-150.ids.txt`: `6b118c6e9c59c22537c83eee7eb946c9abe3b4b394bd2bad5e9b6bc87c966996`
- `PREDECLARATION-untouched-cohort.md`: `7ea38d85d1e52b87af0a83c61a22e0337a6a7a3b18ba6ec0db53b9761dae185c`
- `run_retrieval.py`: `3defb22d0cb9b2928a3eafa712f7176df6506c2730637d7c6dc8ac598a665786`
- `score_retrieval.py`: `e68c933f313ecf40d0bca7a93d280de1e1bca56d771cc61c2da53716c51bfee0`
- `Makefile.musique`: `2b9e815f0694a4cb154f0fb8b2568694b00eb6379b9f7c0149ba131f61f93ef6`

## Reproduction entry point

From the repository root on a machine with the pinned public inputs:

```bash
make -f benchmark/Makefile.musique eval   MUSIQUE_INPUT_DIR=/home/ubuntu/musique-treehop-inputs   MUSIQUE_OFFICIAL=/home/ubuntu/musique-official/musique_ans_v1.0_dev.jsonl
```

The target validates inputs, writes the preexecution freeze, runs retrieval, and scores it. Public-input URLs and hashes are pinned in the declaration/freeze manifest. A cold-checkout input fetcher remains packaging work; this report does not claim the current tree satisfies the organizer's final cold-start `make eval` requirement yet.

## Bottom line

The graph-neighborhood substitution has a statistically positive but very small effect over matched non-graph slot perturbations. It does **not** beat the strongest fusion baseline; it slightly but significantly underperforms that hybrid. The honest public claim is therefore negative for broad graph superiority on this untouched cohort, while preserving the narrow positive graph-specific control result for future train-only research.
