# Adversarial verification — hostile-judge reproduction of the public repo

Date: 2026-12-15 ~01:30 IST. Verifier: independent session lane, fresh clone of github.com/GC-WORK11/witness master (301MB), python3.11 setup per README exactly, no insider shortcuts. Verdict per claim below; anything however small is listed.

## Headline verdict: PASS for the enumerated frozen/custody artifacts, with material coverage caveats. “Every published number” is not correct: lexical-PPR, union-PPR, synthesis-vs-unionPPR, and the synthesis graph-regeneration control were not independently recomputed from public bytes.

## What a hostile judge experiences

1. `git clone` → `make -f benchmark/Makefile.hotpotqa-reproduce setup-python` → `make eval`: **exit 0 end-to-end**. Frozen custody validated; published metric recomputation passed; Hydra replay receipt verified; MuSiQue reader lane emits machine-readable blocked status rather than a fabricated accuracy number (verified — the honesty mechanism works as documented).
2. Both custody inventories validate standalone: `sha256sum -c --quiet SHA256SUMS` exit 0, `SHA256SUMS.benchmark` exit 0, on the untouched clone.
3. The MuSiQue frozen verification RECOMPUTES every published retrieval number from the frozen npz artifacts (summary/comparisons/acceptance/failure-ledger/clusters) and compares against the published values — zero errors. This is real recomputation, not custody-only checking.

## Independent recompute results (my own scorer, custody artifacts)

| README claim | recomputed | verdict |
|---|---|---|
| dense+CE 82.27/81.68 | 82.27/81.68 | exact |
| graphon+CE 84.81/85.16 | 84.81/85.16 | exact |
| unionpool+CE 84.93/85.37 | 84.93/85.37 | exact |
| dense-only 72.33 first-stage | 72.327 harness-recomputed | exact |
| graphoff 75.07 / graphon 75.78 | 75.075/75.784 harness-recomputed | exact |
| train dense 71.73 / train+CE 82.45 | artifact analysis values identical | consistent |
| churn ratios 4.6x/46.1x/461.2x | arithmetic exact, but the scaling comparison is not valid: 769.7 ms is a one-collection public-wall measurement, the engine re-verifies requested collections, and no 100/1,000/10,000-standing-answer Witness latency measurement exists | not established |
| MuSiQue dense 55.23, dense+CE 63.59, normsum+CE 64.15 | artifact values identical; harness recomputes from npz exactly | exact |
| latency 10.2ms/14.8ms, memory 0.75/1.54MB | internally consistent as a private-machine report, but the public reproduction path still depends on missing/private modules and inputs (`graphppr`, `nputil`, CE-pipeline artifacts) | not outsider-reproducible |

## Independent reproduction of the graphon mechanism itself

As a byproduct of the synthesis experiment, this lane regenerated the independent mention graph from the pinned public corpus (title map 63.6s; scan 23,267,512 mention edges over 5,233,329 rows in 34s on 22 workers; assembly 357s) and re-executed the augment_v5 coverage-bridge mechanism verbatim over the frozen graphoff rankings: **5,447/5,447 queries reproduce the frozen graphon artifact byte-exactly (full top-100), 1,768 substitutions**. The published graphon numbers are not just custody-pinned — the mechanism deterministically regenerates them from raw public inputs with no chain infrastructure. This closes the last regeneration gap a hostile reviewer could probe short of rerunning Anserini/dense retrieval themselves. Child-D independently measured the regeneration at 48.50s title-map, 27.84s scan, and 297.66s assembly over 5,233,329 rows/23,267,512 edges; generated output SHA256 matched the shipped graphon rankconsistent artifact byte-for-byte.

## Coverage caveats added after independent Child-D validation

- The synthesis artifact numerics themselves independently reproduce exactly, and synthesis+CE is significant over the already-public dense+CE, graphon+CE, and unionpool+CE artifacts.
- `ctrlunion-full-sweep-a0.75.jsonl.zst`, `ctrlunion-full-ce.jsonl.zst`, `lexonlyfull-sweep-a0.75.jsonl.zst`, and `lexonlyfull-ce.jsonl.zst` are now published in `main`; their compressed and decompressed bytes hash-verify, and their published nDCG/recall metrics independently reproduce exactly. Their generation-path custody remains incomplete.
- The synthesis generation script and the upstream lane's raw scan/assembly logs remain absent/private, but Child-D independently regenerated the mention graph from pinned public inputs and reproduced the frozen graphon artifact byte-exactly on 5,447/5,447 queries. Thus the graphon mechanism claim is independently confirmed even though the upstream lane's original custody is incomplete.
- Therefore controlled-ladder ranking outcomes are outsider-verifiable as measured artifacts, while causal generation provenance and any broad “significant against every alternative cascade” wording still require the scope caveats above.

## Minor observations (none are numeric discrepancies)

1. **Presentational noise, 0.0001 nDCG**: the README controlled ladder prints coverage-bridge+CE as 0.8480 (this lane's independent re-measurement) while the authoritative frozen artifact scores 0.8481. The exact cause is unresolved. Independent cross-artifact pair comparison confirms this is not merely presentational: identical query-document pairs can differ by up to 0.0234375 between synthesis/lexsynth and older frozen CE artifacts, with fp16-granularity-shaped differences; however dense-vs-graphon frozen overlaps are bit-identical, so provenance must be restored before attributing this solely to batching. Artifact metrics still reproduce exactly, but deterministic per-pair cache-reuse claims are not valid without fp32/common-batch rescoring.
2. **Staging hygiene**: `artifacts/readme-amendment-prepped.md` (internal working document containing placeholder variants marked "do not merge while any placeholder remains") is publicly visible in the merged artifacts folder. Not misleading — the placeholders are clearly marked — but it is internal scaffolding exposed in the public tree. Consider removing or moving before judging.
3. **Scope transparency**: `make eval` recomputes frozen first-stage metrics and the MuSiQue published numbers; the HotpotQA CE cascade numbers and controlled-matrix numbers are NOT eval-time-recomputed — they are custody-pinned artifacts that verify by independent rescoring (exact, as above). A hostile judge CAN rescore them trivially with the shipped scorer, so this is a documentation note rather than a gap, but the README could state explicitly that `make eval` does not regenerate CE numbers and why (GPU cost).
4. **Reader lane blocked** by design — a hostile judge looking for end-to-end answer accuracy finds a machine-readable blocked status. This is honest and correct, but expect judges to probe it; the repo explains why.

## Methodology notes

- The MuSiQue npz positional-index encoding defeated a naive independent decode attempt (my recompute diverged because relevance is by content-id within per-question contexts, not raw positions); the repo's own verifier handles the semantics correctly and recomputes exactly. Noted here so nobody mistakes my initial naive mismatch for a real discrepancy — it was verifier error, caught and corrected.
- No test-split access anywhere in the verification path. No network during eval. No GPU needed for eval.

Verdict: the enumerated frozen/custody numbers survive hostile-clone reproduction. Every number actually attempted in the table reproduced exactly. Coverage caveat: lexical-PPR/union-PPR controlled-ladder rows and synthesis-vs-unionPPR significance were not verified because scoreable bytes/logs are absent from public custody. The graphon regeneration control itself was independently confirmed byte-exactly by Child-D despite missing upstream logs.
