# Churn-cost benchmark: correctness maintenance under fact corrections

The workload standard vector RAG does not represent directly: when one source fact is corrected or
withdrawn, what does it cost to make the system's standing answers correct again?

## The measurement

`measure_churn.py` targets any running witness deployment (the public demo image carries
the seeded collections) and measures:

1. **witness impact latency**: wall time of `/v1/maintenance/impact` withdrawing one real
   credit relation (Brad Pitt's cast credit in *Inglourious Basterds*) against saved
   collections — the engine computes exactly which answers die, which survive on
   independent evidence, and oracle-validates the prediction by re-derivation.
2. **scaling and control**: latency at 1 vs all collections, plus a zero-affected control
   (a fact no collection depends on) isolating re-verification cost from re-derivation.

The vector-RAG side is arithmetic on a measured constant: exact dense retrieval over the
full 5,233,329-passage HotpotQA corpus costs **35.5 ms per query retrieval-only** as a batch-amortized arithmetic constant
(measured in the train-cohort run: 2000 queries exact-scanned in 71 s CPU). Re-validating N standing
answers after one correction costs N times that — because nothing in the vector paradigm
records which answers depend on which facts, every answer must be re-derived blind.
Answer regeneration cost is excluded entirely. These vector figures are retrieval-only arithmetic estimates, not strict universal lower bounds: the 35.5 ms constant is batch-amortized and hardware/parallelization dependent.

## Reproduced public-internet measurement (Render deployment, 2026-12-14)

These are wall-clock measurements of the public deployment, so they include network and
hosting latency. They are not portable server-side compute measurements. The official
harness measured mean impact latency of 769.7 ms for one collection (affected=1);
scaling the batch-amortized 35.5 ms/query arithmetic constant gives:

| standing answers | vector RAG revalidation arithmetic estimate | witness public wall latency | exact ratio | harness-rounded ratio |
|---|---:|---:|---:|---:|
| 100 | 3,550 ms | not measured; current scan scales with requested collections | not established | not established |
| 1,000 | 35,500 ms | not measured; current scan scales with requested collections | not established | not established |
| 10,000 | 355,000 ms | not measured; current scan scales with requested collections | not established | not established |

For a fixed affected set, the dependency-graph portion of Witness impact analysis is independent of N because only collections the correction actually touches need re-derivation. However, the current engine does not yet have a reverse-dependency index and re-verifies every requested collection, so total current-system cost is not independent of the number of standing collections. The one-collection wall measurement cannot be extrapolated to 100/1,000/10,000 standing answers.

## Honest limitation (read before citing)

The current engine re-verifies every requested collection regardless of affectedness.
In the reproduced public-internet run, the zero-affected control averaged 1,550.4 ms
wall time (affected=0), demonstrating substantial overhead even when no collection is
affected; this measurement is therefore not a portable fixed server-compute
constant. The asymptotic constant-cost claim therefore holds for the
affected-set computation, not yet for fleets of thousands of collections scanned in
one call. The production design that removes the scan is a reverse-dependency index
(fact → derivations, updated incrementally at write time); with it, unaffected
collections are never examined. Do not cite a fixed speedup ratio without rerunning
`measure_churn.py` in the target environment and reporting that environment.

## Reproduce

```
# against the public deployment or a local instance seeded with the demo collections
python3 measure_churn.py https://witness-demo.onrender.com
python3 measure_churn.py http://localhost:8060
```

Writes `churn-measurement.json` with raw latencies per repetition.
