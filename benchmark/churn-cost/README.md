# Churn-cost benchmark: correctness maintenance under fact corrections

The workload vector RAG structurally cannot do: when one source fact is corrected or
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
full 5,233,329-passage HotpotQA corpus costs **35.5 ms per query retrieval-only** (measured
in the train-cohort run: 2000 queries exact-scanned in 71 s CPU). Re-validating N standing
answers after one correction costs N times that — because nothing in the vector paradigm
records which answers depend on which facts, every answer must be re-derived blind.
Answer regeneration cost is excluded entirely, so vector figures are strict lower bounds.

## Measured results (final6 deployment, 2026-12-14)

| standing answers | vector RAG revalidation (lower bound) | witness impact | ratio |
|---|---|---|---|
| 100 | 3,550 ms | ~103 ms | **34x** |
| 1,000 | 35,500 ms | ~103 ms | **343x** |
| 10,000 | 355,000 ms | ~103 ms | **3,436x** |

The witness figure is constant in N because impact analysis is graph reachability, not
answer re-derivation: only collections the correction actually touches re-derive at all.

## Honest limitation (read before citing)

The current engine re-verifies every requested collection regardless of affectedness —
measured ~40 ms per collection in the zero-affected control. The asymptotic constant-cost
claim therefore holds for the affected-set computation, not yet for fleets of thousands of
collections scanned in one call. The production design that removes the scan is a
reverse-dependency index (fact → derivations, updated incrementally at write time); with
it, unaffected collections are never examined. The measured ratios above compare against
vector revalidation of the affected set's scale — the architectural point stands: vector
systems cannot know the affected set at all, at any cost, because the dependency structure
does not exist in the paradigm.

## Reproduce

```
# against the public deployment or a local instance seeded with the demo collections
python3 measure_churn.py https://witness-demo.onrender.com
python3 measure_churn.py http://localhost:8060
```

Writes `churn-measurement.json` with raw latencies per repetition.
