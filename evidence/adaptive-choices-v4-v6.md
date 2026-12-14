# Adaptive design choices v4 → v5 → v6 (dev-split only, honest disclosure)

Chain-requested disclosure of every design adaptation made on the dev split, in order, with the
measurement that motivated it. Test split remains sealed; nothing here touched test. Multiple-comparison
risk is inherent to dev adaptation and is part of why the frozen-mechanism replication matters.

## v3 → v4: coverage-guided document substitution (FALSIFIED)
- Design: substitute low-value dense-tail documents with coverage-scored bridge documents.
- Dev measurement: coverage@10 REGRESSED. Root cause analysis: gold second-hop documents are
  lexically orthogonal to their questions (that is what makes them hard), so any value proxy built
  from lexical coverage systematically evicts gold in favor of lexically similar non-gold.
- Decision: abandonment of substitution/eviction as a mechanism. This negative result is load-bearing:
  it is the direct evidence that the final mechanism's gains are not lexical-coverage artifacts, and it
  motivated B's independent matched-slot lexical control **for the v5 dense arm** (3,040 insertions;
  graph−filled-lexical +0.0059 nDCG CI95 [+0.0047,+0.0071], +3.5pp coverage@10). This control applies to
  v5 only. A separately frozen v6-fusion matched control (2,744 insertions, unchanged top100 baseline,
  candidates drawn from the actual beyond-100 pool) is in progress and its result is reported
  independently; no v6 claim rests on the v5 control.

## v4 → v5: necessity-gated insertion instead of substitution
- Change: insertion rather than eviction; a bridge document is inserted only when it covers query terms
  uncovered by all current top documents (necessity gate); positions 9-10 (zero-based 8/9), budget 24.
- Motivation: preserves everything dense already found (no gold deletion possible); the tail positions
  limit early-rank damage. Consequence documented by B: recall@2/coverage@2 cannot move by construction
  and must not be cited as evidence either way.
- Honest caveats carried: margins 0.5/1/2 inactive (any uncovered term yields score ≥ 2.5, so the margin
  ladder never discriminates); Python hash randomization made the randomtail control non-byte-reproducible
  absent PYTHONHASHSEED pinning.

## v5 → v6: mention-edge schema completion
- Change: forward+reverse alias-aware mention edges (v5 had forward-only), which is what made the
  frozen mechanism reproducible over actual HydraDB reads.
- D's bounded actual-read proof (150-query slice, real HydraDB ingestion): with mention-order stored as
  explicit provenance, actual reads reproduce the frozen proxy 150/150 exact rankings/evidence/status;
  with native relation-id ordering only 116/150 — the mechanism is budget/order-sensitive, so adjacency
  order must be part of the graph contract. D's structural analysis: forward order is naturally
  provenance-backed (monotonic mention spans); reverse order needs one explicit write-time order key.
- v6 final dev numbers (B authoritative scorer, rank-consistent copies): fusion_graph 57.4995/75.2517
  coverage@10/nDCG vs frozen fusion 53.6626/74.5387; coverage diff +3.8370pp CI95 [+3.2884,+4.3946],
  nDCG +0.7130 [+0.6071,+0.8150]; beats exact slot-matched randomtail significantly. D replicated all
  five output artifacts byte-for-byte; D's GPU-exact dense arm confirms the same direction and significance
  (graph−dense +0.8656 nDCG [+0.7445,+0.9861]).

## What was NOT adapted on dev
- No parameter iteration after the v6 freeze: positions/budget/gate fixed before measurement.
- No test-split access at any point; no training/tuning on dev or test in the machine-learning sense —
  the mechanism is deterministic and parameter-free beyond the precommitted constants above.
- Scoring was never adapted: strict BEIR-exact scoring with fail-closed validation throughout;
  non-monotone raw score fields in substituted arms were handled by rank-consistent derived copies
  preserving (rank, doc_id) exactly, disclosed by B.
