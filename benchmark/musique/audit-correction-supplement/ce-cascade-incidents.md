# CE cascade measurement incidents — documented per the honesty invariant

Two incidents occurred during the cross-encoder cascade measurement (2026-12-14).
Both were caught before any wrong number was published. The wrong-run artifacts
are preserved in custody as evidence that validation works.

## Incident 1 — content-index permutation

`eval_passages.jsonl` file order is a full permutation of the frozen corpus content
indices. The first CE inference run scored passages by file position as if it were
the content index — every scored pair paired the query with the wrong passage text.

How it was caught: the re-ranked nDCG cratered to 0.048 — below any plausible random
ordering — which is exactly what decorrelated scores produce. The validation failure
was visible in the metric output itself before any publication.

Fix: a permutation map (`content-to-passage-map.json`) built by hashing every
passage (`sha256(title + "\n" + text)`) and matching against the frozen
`corpus_content_ids.txt` line positions — all 21,100 mapped, verified directionally
(hash matches in the used direction, fails in reverse). Cost: one full GPU inference
pass discarded and repeated. The wrong-run artifacts are preserved in the generation
directory with the `STALE-WRONG-MAPPING-` prefix.

## Incident 2 — stale analysis overwrite failure

The automated scoring chain failed to fire after the corrected inference completed,
leaving the FIRST (wrong-mapping) run's analysis JSON in place. A first read of that
stale file showed the catastrophic wrong numbers a second time.

How it was caught: manual verification contradicted the file — population-level CE
score statistics showed gold passages strongly separated from non-gold (within-query
mean difference +6.52, gold in top-10 at 79% rate), which is incompatible with the
near-zero nDCG the stale file reported. Re-running the scorer on the corrected
artifacts produced the published numbers. The lesson encoded in the harness:
custody files carry sha256-embedded names precisely so that stale artifacts can
never masquerade as current ones — the frozen analysis artifact is
`musique-ce-analysis.sha256-5f7dbd6b….json`, and any file without that exact hash
is not the published evidence.

## Additional validation evidence

Before any CE arm was scored, the scorer's no-CE arms were required to reproduce the
predeclared frozen numbers exactly — they did (dense 55.23, normsum 59.90, graph 59.75),
validating metric and qrels alignment independently of the CE pipeline.
