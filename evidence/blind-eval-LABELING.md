# Blind-eval labeling correction (chain-directed, r19)

evidence/blind-eval-results-r18.json is a **small reference-ID diagnostic only**. Chain review findings on its metrics:
- `clause_exact` counts NCT ID set overlap including 8 empty matches — it is identifier set agreement, not semantic clause fidelity
- `qualifier_exact` tests a 6-character stem anywhere in text — not qualifier semantics
- `freshness_violations` and `actionable_copy` counters were never actually evaluated — their values are not evidence of anything

No semantic, freshness, or actionability claim may be derived from this file. What it DOES support: the extraction pipeline found the same cross-study reference IDs an independent reader finds in the same registry text, on the positive cases.

The semantic scope question is instead covered by evidence/scope-replay-3cases.json — direct extraction replay on three real registry clauses ('the Treatment Period', 'Visit 7, Month 21 of 104297', whole-study completion collapsing honestly to no-scope), overall PASS.
