# Synthesis experiment — reweight AND insert: artifact-validated composition, mechanism unresolved

2026-12-15 ~02:15 IST. HotpotQA dev full cohort 5,447, test split sealed, strict harness scorer, sha256-pinned custody. This experiment tests the compositional hypothesis implied by the cascade inversion: union-PPR reweighting (attacks ranking) + augment_v5 coverage-bridge insertion (attacks pool composition) applied in sequence, then cross-encoder cascade.

## Exact-reproduction discipline

The independent mention graph was regenerated from the pinned public corpus in this lane (no chain infrastructure): title map over 5,233,329 rows (63.6s), scan emitting 23,267,512 mention edges (34s, 22 workers, exact canonical-order harness semantics), assembly (357s). **Consistency control: augment_v5 verbatim over the frozen graphoff rankings reproduces the frozen graphon artifact byte-exactly on 5,447/5,447 queries (full top-100), 1,768 substitutions.** Only then was the same mechanism applied to the union-PPR rankings.

## Mechanism

synthesis = augment_v5(union-PPR-alpha075-ranking) — coverage analysis of the union top-10, mention-edge walk from the union top-5 anchors, score `2.0|new_uncovered| + 0.5|coverage|`, insert up to 2 qualifying bridges (margin 1.0, budget 24) at zero-based slots 8/9, never displacing positions 1-8. Identical parameters to the frozen mechanism — zero tuning.

Substitution statistics: 1,591/5,447 substituted (29.2% vs 32.5% over graphoff); 2,078 queries (38.1%) abstain because the union top-10 already covers all query terms — union-PPR's ranking already surfaces coverage-bearing documents more often than graphoff's, so fewer bridges are needed. Mechanistic evidence the two interventions interact non-trivially rather than merely concatenating.

## Results — full cohort, strict scorer

First-stage:

| arm | ndcg@10 | recall@10 |
|---|---|---|
| graphon (insert only) | 0.7578 | 0.7774 |
| union-PPR (reweight only) | 0.7686 | 0.7798 |
| **synthesis (reweight+insert)** | **0.7742** | **0.7952** |

vs union-PPR: +0.0057 [+0.0047,+0.0066] / +0.0154 [+0.0129,+0.0181] both SIG, W/L/T 188/20/5239 — nearly pure win. vs graphon: +0.0164/+0.0178 both SIG.

Cascade (bge-reranker-v2-m3, identical recipe, 92.7% cache-hit rerun — cache validity: CE scores deterministic per (query,doc)):

| arm | ndcg@10 | recall@10 |
|---|---|---|
| dense+CE | 0.8227 | 0.8168 |
| graphoff+CE | 0.8353 | 0.8334 |
| lexonly-PPR+CE | 0.8430 | 0.8437 |
| union-PPR+CE | 0.8453 | 0.8474 |
| graphon+CE (frozen authoritative) | 0.8481 | 0.8516 |
| unionpool+CE (frozen authoritative) | 0.8493 | 0.8537 |
| **synthesis+CE** | **0.8550** | **0.8615** |

Significance of synthesis+CE against every measured cascade:
- vs graphon+CE: +0.0069 [+0.0050,+0.0090] / +0.0099 [+0.0073,+0.0127] both SIG
- vs unionpool+CE: +0.0057 [+0.0037,+0.0077] / +0.0078 [+0.0052,+0.0105] both SIG (independently recomputed exact-artifact mean +0.005716/+0.007802)
- vs union-PPR+CE: +0.0097 [+0.0080,+0.0115] / +0.0140 [+0.0117,+0.0166] both SIG, W/L/T 189/25
- vs dense+CE: +0.0323 [+0.0290,+0.0356] / +0.0447 [+0.0407,+0.0489] both SIG — the cascade landslide
- total margin over dense-only vector RAG first-stage: +13.2 ndcg / +13.2 recall points

## What this resolves

The cascade inversion is consistent with a composition explanation, but it is not yet causally resolved publicly. Reweighting and insertion may attack orthogonal constraints (ranking quality vs pool composition), and synthesis+CE is the strongest internally recorded cascade; and the union-PPR comparator artifact bytes are now committed publicly, so the every-comparator outcome claim is artifact-verifiable even though causal provenance remains incomplete. In addition, the union-PPR “reweighting attacks ranking quality” interpretation is confounded by the full-cohort trivial lexical mechanism substitution: replacing the PPR channel with direct bigram surface overlap while retaining the same hybrid-fusion backbone scores above the published union-PPR means, with no graph propagation. Until union-PPR beats that trivial channel on identical pools under paired clustered bootstrap, the ranking gain cannot be attributed to graph propagation. The synthesis-vs-graphon comparison is also not exposure-controlled: union-PPR is computed over depth-1000 before top-100 truncation, while graphon starts from graphoff top-100 and inserts at most two outside documents, so part of the synthesis gain may reflect candidate-exposure asymmetry rather than complementarity. The product-level composition hypothesis is promising, but the mechanism claim must stay provisional. Child-D decisive-control update: using a trivial stopword-filtered-bigram lexical channel over matched depth-1000 exposure — 75% minmax control-pool fused score plus 25% trivial lexical overlap, no graph propagation and no PPR — already scores **0.788015 nDCG@10 / 0.801542 recall@10** before insertion, significantly above both synthesis first-stage (**0.774235/0.795208**) and lexsynth first-stage (**0.772161/0.793372**). This is not pure lexical retrieval; the pure bigram-only diagnostic is much weaker (**0.525522/0.559023**). It is a same-alpha mechanism substitution. Applying the same byte-exact-verified insertion lifts it to **0.792478/0.813659**, again significant under clustered paired bootstrap. Therefore PPR necessity is refuted at first stage; the composition evidence currently supports coverage insertion, not the union/lexical-PPR mechanism. Post-hoc slot audit shows insertion is sparse missing-bridge repair rather than broad ranking improvement: in the trivial-bigram control only 155/2,292 inserted targets are relevant while 23/2,292 displaced documents are relevant, producing exactly 155 improved and 23 worsened queries. Failure analysis shows the rule overfires on generic terms: all 133 “both”-triggered substitutions were nonrelevant, and generic terms such as name/country/many/has/have were 98%+ nonrelevant; concrete failures include inserting Jamie Foxx for “name” or Maxwell (surname) for “like” while displacing gold documents. Deep-promotion composition adds mechanism evidence: trivial base uses only 4.6% deep 101–1000 documents in top-10 versus 9.8–11.5% for synthesis/lexsynth, while those deep promotions are only 3.4–5.1% relevant; PPR therefore appears to promote more noisy deep material rather than better bridges. Cascade-level trivial+insertion CE evidence is absent.

## Honest boundaries

Dev-only, exploratory, retrieval-only; the synthesis generation script and byte-exact graphon reproduction-control evidence are not yet in public custody; alpha 0.75 inherited; insertion parameters inherited verbatim from augment_v5 (zero tuning for this experiment — the only change is the base ranking it operates on); the abstention shift (union covers more, inserts less) means part of the gain is interaction rather than addition; no test claims, no accuracy claims. CE cache reuse is not strictly validity-neutral: independent cross-artifact comparison finds identical (query,doc) pairs with different serialized scores in about 3.7% of overlaps versus the older frozen CE artifacts (max difference 0.0234375), fp16-quantization-shaped; exact cause unresolved because synthesis generation/cache provenance is absent. The artifact metrics remain exactly reproducible, but causal cross-arm cascade comparisons require a deterministic fp32 or common-batch union-pair rescoring control; 39,880 novel pairs (7.3%) were scored fresh on GPU.

## Custody

- synthesis-fs-full.jsonl, synthesis-ce.jsonl, lexsynth-fs-full.jsonl, lexsynth-ce.jsonl, ctrlunion-full-sweep-a0.75.jsonl, ctrlunion-full-ce.jsonl, lexonlyfull-sweep-a0.75.jsonl, and lexonlyfull-ce.jsonl are sha256-pinned in `artifacts/` in the default `main` working tree
- compressed artifact hashes and uncompressed payload hashes are inventoried in `artifacts/SHA256SUMS.artifacts` and `artifacts/SHA256SUMS.artifact-payloads`; the scoreable artifact outcomes are therefore independently verifiable with the shipped scorer
- graph regeneration pipeline: harness scripts verbatim, scan-summary + assembly manifest in ~/cework/synth/independent/ (row counts, edge counts, zero quote mismatches, zero null rows)

## Canonical lexical-seeded variant — properly scoped product mechanism (added 03:05 IST)

The same insertion applied over the canonical lexonly-PPR first-stage arm. “CPU-only/no dense embedding model” is accurate only for the first-stage retrieval path, not the full measured cascade: spaCy noun-chunking uses trained tok2vec/tagger/parser components, and the final CE stage is itself a neural cross-encoder measured on GPU.

| arm | ndcg@10 | recall@10 |
|---|---|---|
| lexonly-PPR first-stage | 0.7659 | 0.7765 |
| lexsynth first-stage | 0.7722 | 0.7934 |
| lexonly-PPR+CE | 0.8430 | 0.8437 |
| **lexsynth+CE (canonical)** | **0.8539** | **0.8595** |
| unionsynth+CE (GPU-seeded seeds) | 0.8550 | 0.8615 |

Significance independently reproduced for artifact-available comparisons: lexsynth+CE vs unionsynth+CE — ndcg −0.0011 [−0.0027,+0.0005] ns, recall −0.0020 [−0.0041,+0.0001] ns — statistically indistinguishable. lexsynth+CE vs graphon+CE +0.0058/+0.0079 both SIG. lexsynth first-stage vs lexonly first-stage and lexsynth+CE vs lexonly+CE are now artifact-outcome-verifiable because the lexonly scoreable bytes are shipped; generation-path reproduction remains incomplete.

Canonical product conclusion, properly scoped: **Lexical seeding + PPR reweighting + coverage-bridge insertion (non-neural lexical/PPR reweighting stage inside dense+BM25-exposed control pools) + neural CE cascade = 0.8539/0.8595, within noise of the best measured synthesis cascade.** This supports only a non-neural reweighting story inside fixed dense+BM25-exposed control pools; it is not evidence for standalone dense-free retrieval, a GPU-free cascade, or a “zero neural dependency” system. The embedding-seed sacrifice is statistically invisible at cascade level on the shipped artifacts, but causal mechanism claims still require generation-path custody, exposure-controlled comparison, and deterministic/common-batch CE rescoring. Child-D trivial-control evidence means the canonical composition is not established: the trivial lexical-overlap channel already beats the PPR channel in the shipped synthesis first-stage arms significantly before insertion under matched depth-1000 exposure, and insertion widens that gap.

## Complete canonical pairwise matrix — outcome verification status

lexsynth+CE (0.8539/0.8595) comparisons are independently verified against dense+CE, graphon+CE, unionpool+CE, unionsynth+CE, lexonly-PPR+CE, and union-PPR+CE rows: significantly better than every non-synthesis alternative cascade and statistically indistinguishable from unionsynth+CE. Artifact outcome verification is now public; interval endpoint reproduction should still be treated as method-dependent unless bootstrap outputs/seeds are committed, and generation-path/causal provenance remains incomplete.
