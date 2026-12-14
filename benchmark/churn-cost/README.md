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

## Reproduced public-internet measurement (Render deployment, 2026-12-14)

These are wall-clock measurements of the public deployment, so they include network and
hosting latency. They are not portable server-side compute measurements. The official
harness measured mean impact latency of 769.7 ms for one collection (affected=1);
using the 35.5 ms/query vector lower bound gives:

| standing answers | vector RAG revalidation (lower bound) | witness public wall latency | exact ratio | harness-rounded ratio |
|---|---:|---:|---:|---:|
| 100 | 3,550 ms | 769.7 ms | **4.6x** | **5x** |
| 1,000 | 35,500 ms | 769.7 ms | **46.1x** | **46x** |
| 10,000 | 355,000 ms | 769.7 ms | **461.2x** | **461x** |

The witness server work is independent of N for a fixed affected set because impact
analysis is graph reachability, not answer re-derivation: only collections the
correction actually touches re-derive at all. The measured wall time additionally
includes network latency and the current per-requested-collection verification scan.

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
