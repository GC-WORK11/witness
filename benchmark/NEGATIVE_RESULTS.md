# Negative results and caveats that must remain visible

These are part of the benchmark record, not disposable intermediate failures.

1. BM25 title-boost 8.0 was miscalibrated and substantially weakened the initial lexical control. It is retained only as a sensitivity artifact; the primary control is published-style Anserini BM25.
2. Anserini RM3 feedback loses heavily to plain BM25 on train and dev. The dev standard-setting loss is about 16.5 nDCG points; train confirms the loss. Tail recall/coverage also degrade.
3. Custom lexical feedback loses across the predeclared grid, including when constrained to exactly the same top100 candidate pool. Thus the loss is ranking drift, not merely new-document introduction.
4. v5 graph beats its exact dense input significantly but remains significantly behind frozen dense+BM25 fusion on primary nDCG@10. Graph's clearest advantage is tail/all-gold evidence coverage, not primary ranking quality.
5. v5 shuffled/randomtail controls are not fully intervention-count matched; randomtail is also not byte-reproducible when Python string hash randomization is unfixed.
6. Original v5 substituted-arm serialization was invalid for official score-sorted evaluation because inserted docs used score 0.0. Rank-authoritative analysis is preserved, but official artifacts must use rank-consistent scores.
7. Dense train rankings are deterministic under frozen blocked-BLAS semantics, but exact ordering is not invariant to different floating-point accumulation orders for near ties.
8. Posthoc slot/direction/insertion-count diagnostics are diagnostics only. They must not become test-time settings without train confirmation and a freeze amendment.
9. No fully compliant zero-spend exact QUEST+TREC regenerated dense-vector route has been demonstrated under the event constraints.
10. No fact-parity claim may be made for HydraDB/facet exports until independent full readback digest comparison passes.
11. `pytrec_eval` exact-tie execution is not a portable ranking contract because it sorts by score alone. Therefore the release scorer validates lexical tie order and uses synthetic rank-derived scores only for the official metric cross-check; ambiguous raw tie execution is rejected rather than silently averaged.
