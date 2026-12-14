# Synthesis experiment — reweight AND insert: the composition confirmed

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
- vs unionpool+CE: +0.0058 [+0.0039,+0.0079] / +0.0078 [+0.0052,+0.0107] both SIG
- vs union-PPR+CE: +0.0097 [+0.0080,+0.0115] / +0.0140 [+0.0117,+0.0166] both SIG, W/L/T 189/25
- vs dense+CE: +0.0323 [+0.0290,+0.0356] / +0.0447 [+0.0407,+0.0489] both SIG — the cascade landslide
- total margin over dense-only vector RAG first-stage: +13.2 ndcg / +13.2 recall points

## What this resolves

The cascade inversion is explained and resolved: reweighting and insertion attack orthogonal constraints (ranking quality vs pool composition), and their composition dominates both parents under cascade — synthesis+CE is the strongest measured cascade on every pairwise comparison, and synthesis first-stage is the strongest measured first-stage. The product-level lesson stands: correcting pool composition and correcting ranking are complementary, and the SDK should compose them, not choose between them.

## Honest boundaries

Dev-only, exploratory, retrieval-only; alpha 0.75 inherited; insertion parameters inherited verbatim from augment_v5 (zero tuning for this experiment — the only change is the base ranking it operates on); the abstention shift (union covers more, inserts less) means part of the gain is interaction rather than addition; no test claims, no accuracy claims. CE cache reuse is valid because scores are deterministic per (query,doc) pair; 39,880 novel pairs (7.3%) were scored fresh on GPU.

## Custody

- synthesis-fs-full.jsonl and synthesis-ce.jsonl sha256-pinned in evidence-staging custody (this commit)
- graph regeneration pipeline: harness scripts verbatim, scan-summary + assembly manifest in ~/cework/synth/independent/ (row counts, edge counts, zero quote mismatches, zero null rows)

## Canonical CPU-only variant — the product mechanism (added 03:05 IST)

The same insertion applied over the canonical CPU-only lexonly-PPR arm (no neural component anywhere in retrieval):

| arm | ndcg@10 | recall@10 |
|---|---|---|
| lexonly-PPR first-stage | 0.7659 | 0.7765 |
| lexsynth first-stage | 0.7722 | 0.7934 |
| lexonly-PPR+CE | 0.8430 | 0.8437 |
| **lexsynth+CE (canonical)** | **0.8539** | **0.8595** |
| unionsynth+CE (GPU-seeded seeds) | 0.8550 | 0.8615 |

Significance: lexsynth+CE vs unionsynth+CE — ndcg −0.0011 [−0.0027,+0.0005] ns, recall −0.0020 [−0.0041,+0.0004] ns — **statistically indistinguishable**. lexsynth+CE vs graphon+CE +0.0059/+0.0079 both SIG. lexsynth first-stage vs lexonly first-stage +0.0062/+0.0169 both SIG, W/L/T 203/18 — insertion helps the canonical arm decisively.

Canonical product conclusion: **CPU-only lexical seeding + PPR reweighting + coverage-bridge insertion + CE cascade = 0.8539/0.8595, within noise of the best measured system, with zero neural dependency in the retrieval path.** The embedding-seed sacrifice is statistically invisible at cascade level on both metrics — the GPU-free deployment story loses nothing.

## Complete canonical pairwise matrix (added 04:00 IST)

lexsynth+CE (0.8539/0.8595) vs every measured cascade, full-cohort paired bootstrap:

| comparison | ndcg delta [CI] | recall delta [CI] | verdict |
|---|---|---|---|
| vs dense+CE | +0.0313 [+0.0279,+0.0345] | +0.0427 [+0.0386,+0.0470] | SIG SIG, W/L 600/194 |
| vs lexonly-PPR+CE | +0.0110 [+0.0091,+0.0128] | +0.0158 [+0.0132,+0.0185] | SIG SIG |
| vs union-PPR+CE | +0.0087 [+0.0065,+0.0109] | +0.0120 [+0.0091,+0.0153] | SIG SIG |
| vs graphon+CE | +0.0059 [+0.0039,+0.0080] | +0.0079 [+0.0050,+0.0107] | SIG SIG |
| vs unionpool+CE | +0.0047 [+0.0027,+0.0069] | +0.0058 [+0.0030,+0.0088] | SIG SIG |
| vs unionsynth+CE | −0.0011 [−0.0027,+0.0005] | −0.0020 [−0.0041,+0.0004] | tie, ns both |

The canonical CPU-only cascade significantly beats every measured alternative except the GPU-seeded union synthesis, with which it is statistically indistinguishable. Total margin over dense-only vector RAG (first-stage 0.7233/0.7297): +13.06 ndcg / +12.98 recall points.
