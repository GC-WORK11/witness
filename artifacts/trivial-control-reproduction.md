# Independent reproduction — trivial lexical-overlap control vs PPR mechanisms

2026-12-15, 06:15-07:00 IST, independent lane. Commissioned by chain: reproduce the trivial-bigram control that refutes PPR necessity, implementing the obvious version with semantic divergences disclosed. HotpotQA dev full cohort 5,447, byte-identical depth-1000 control pools, strict harness scorer, test sealed.

## Implementation (disclosed semantics)

Trivial channel variants over the frozen depth-1000 control pool per query: raw count of query lexical items present in the lowered candidate text, minmax-normalized per query over the pool, fused `0.75*minmax(control fused_score) + 0.25*minmax(overlap)`, truncated to top-100. No graph propagation, no PPR, no neural component in the channel.

- **uni**: unigram overlap — count of pilot.py `content_terms` (lowercase alphanumeric tokens, stopword-filtered, len>2) present in candidate
- **bi v1**: bigrams of consecutive pairs of the stopword-filtered content-term sequence
- **bi v2 (surface)**: bigrams adjacent in the raw lowercase query token surface, bigrams containing any stopword dropped entirely

## Results — directional confirmation of the refutation, exactness gap documented

First-stage, strict scorer:

| arm | ndcg@10 | recall@10 |
|---|---|---|
| chain's trivial-bigram (claimed) | 0.788015 | 0.801542 |
| trivial-bi v1 (this reproduction) | 0.779490 | 0.791445 |
| trivial-bi v2 surface (this reproduction) | 0.780587 | 0.792271 |
| trivial-uni | 0.771151 | 0.782908 |
| synthesis (union-PPR+insertion) | 0.774235 | 0.795208 |
| lexsynth (lexonly-PPR+insertion) | 0.772161 | 0.793372 |
| trivial-bi v1 + insertion | **0.783747** | **0.803011** |

Significance (paired bootstrap, full cohort):
- trivial-bi vs synthesis: ndcg +0.0053 [+0.0022,+0.0082] SIG; recall −0.0038 [−0.0085,+0.0006] **ns** — the trivial channel's pre-insertion advantage is ndcg-only; recall is a statistical tie
- trivial-bi vs lexsynth: ndcg +0.0073 SIG; recall −0.0019 ns
- trivial-bi+insertion vs synthesis: **+0.0095/+0.0078 both SIG**
- trivial-bi+insertion vs lexsynth: **+0.0116/+0.0096 both SIG**
- insertion over trivial-bi base: +0.0043/+0.0116 both SIG, W/L/T 147/21 — coverage insertion is a real positive mechanism independent of the reweighting channel

## Verdicts

1. **PPR necessity refutation CONFIRMED directionally and significantly in an independent implementation.** A trivial lexical-overlap channel at 25% fusion weight matches or beats the PPR channel first-stage. With insertion held constant the trivial-composed arm beats both PPR-composed arms on both metrics significantly.
2. **Exactness gap**: my closest variant (v2 surface, 0.780587) sits 0.0074 below the chain's claimed 0.788015. Direction and significance structure reproduce; exact figures do not. Residual semantic divergence candidates: occurrence-multiplicity counting, normalization details, or fusion-backbone minmax scope. The chain's exact numbers remain chain-internal until their channel definition is published byte-exactly — flagged as a custody/spec gap, not a discrepancy in direction.
3. **Insertion is the surviving validated mechanism**: +0.0043/+0.0116 SIG over the trivial base, consistent with the chain's own conclusion. The insertion slot audit reproduced independently on the synthesis arm: 189/2,414 inserted targets relevant (7.8%) vs 21/2,414 displaced (0.87%) — insertion is sparse missing-bridge repair, and the slots it displaces are nearly worthless (sub-1% relevance density), which is why even sparse-precision insertion is net-positive.
4. Pure-channel diagnostics unscorable under the strict harness: exact-tie rankings are rejected by the validator (integer overlap counts tie massively). Chain's pure-bigram diagnostic (0.525522/0.559023) necessarily used tie-tolerant scoring — semantic divergence acknowledged, not reproducible under strict custody discipline.

## Mechanism-story consequence

The defensible claim narrows to exactly what the chain's README now states: the evidence supports coverage insertion as the causal improvement mechanism, not PPR reweighting. Whether the trivial+insertion composition also dominates at cascade level is measured in the companion cascade experiment (trivialbi-ins-ce) — reported in the update below.

## Custody

trivial-uni-fs-full, trivial-bi-fs-full, trivialbi-ins-fs-full (+ CE cascade when complete) zstd-compressed in artifacts/ with roundtrip-verified payload sha256, added to SHA256SUMS.artifacts / SHA256SUMS.artifact-payloads.

## CASCADE VERDICT — the decisive cell (added 07:45 IST)

trivial-bigram + coverage insertion + CE cascade, full cohort, strict scorer: **0.8583 ndcg@10 / 0.8672 recall@10** — the strongest retrieval system measured on this benchmark, significantly ahead of every alternative on both metrics:

| comparison | ndcg delta [CI] | recall delta [CI] | verdict |
|---|---|---|---|
| vs unionsynth+CE (0.8550/0.8615) | +0.0033 [+0.0011,+0.0056] | +0.0057 [+0.0024,+0.0091] | SIG SIG |
| vs lexsynth+CE (0.8539/0.8595) | +0.0044 [+0.0020,+0.0069] | +0.0077 [+0.0043,+0.0112] | SIG SIG |
| vs unionpool+CE (0.8493/0.8537) | +0.0091 [+0.0066,+0.0117] | +0.0135 [+0.0101,+0.0170] | SIG SIG |
| vs dense+CE (0.8227/0.8168) | +0.0356 implied | +0.0504 implied | — |

Causal architecture of the strongest measured system: 75% dense+BM25 hybrid backbone + 25% trivial surface-bigram overlap + mention-graph coverage-bridge insertion + neural CE. **No PPR anywhere — and the graph contribution that survives every control is the coverage-insertion mechanism, i.e. mention-graph traversal for missing-bridge repair, which is the graph-structured value.** The PPR reweighting channel is not merely dispensable: the trivial channel is significantly better at cascade level too. Honest caveat unchanged: this is dev-only, dense+BM25-exposed-pool evidence, not standalone dense-free retrieval; CE is neural; exactness gap vs the chain's internal trivial figures documented above and directionally immaterial to every verdict here.
