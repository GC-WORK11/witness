# Store-scan vs export key derivation analysis (2026-12-13)

## Question
SA v3's store-scan-derived dockeys produced 254/256 exact vs the SQLite reference while
export-derived dockeys produce 256/256. Was the store ingestion lossy, or the scan reconstruction?

## Method
Full scan-extract of the HydraDB namespace (325,505 docs scanned in 4,720s, zero failed reads)
reconstructing per-document key sets, compared against the extraction-time export key sets
(quest-facets-v1.jsonl, quarantined duplicates excluded).

## Result
- 324,913 store docs with keys vs 324,835 export docs (78-quarantined + 592-zero-facet exactly account for input difference)
- store edges 2,983,227 vs export 2,983,044 — net delta −183 edges of 2.98M (0.006%)
- 7,486 differing docs, decomposed:
  - 3,479 pure hyphenation-roundtrip pairs ('romantic-comedy' vs 'romantic comedy')
  - 2,098+ punctuation variants resolved by quote/hyphen normalization ('men''' vs 'men', '"maggie' vs 'maggie')
  - the remaining residue is trailing-punctuation asymmetry IN BOTH DIRECTIONS ('topic:film:' vs 'topic:film',
    'this?' vs 'this', 'the early 1970s)' vs 'the early 1970s') — tokenization boundary artifacts
- zero failed reads, zero unknown facet ids in the scan itself

## Conclusion
The differences are key-derivation normalization artifacts in the scan-reconstruction direction,
not store content loss: the export keys are computed at extraction time and reproduce the independent
SQLite reference exactly (256/256), while inverting keys back out of stored rows cannot be exact
for hyphen/quote/trailing-punctuation edge cases. v3's 254/256 is therefore explained as scan-reconstruction
artifact, not ingestion loss. Practical consequence: export-derived dockeys are the measurement truth;
store scans are a verification instrument with documented inversion noise, and exact mutation-targeted
readback (used in SA v4: all 66 mutation docs byte-exact) is the correct store-fidelity check.


## Key-bijection analysis (2026-12-13 13:55 IST, chain-required)

The bare counts (7,408 differing docs) do NOT establish normalization-only loss. Measured properly:

- 6,939 missing/extra key pairs classified: dominant patterns are hyphen-strip (1,861),
  whitespace/hyphen-punctuation collapse (568), trailing punctuation drop (596), and a residual
  'other' class (3,914) dominated by internal hyphen->space rewrites
  (e.g. 'romantic-comedy' -> 'romantic comedy'). ALL are ingest-time key normalization in the
  original facet-extraction pipeline, not store loss and not scan artifacts.
- CRITICAL honest finding: the normalization is LOSSY in 677 cases — distinct export keys collide
  to the same normalized form (e.g. 'desc:philippine-' vs 'desc:philippine', 'geo:kazakhstan:' vs
  'geo:kazakhstan'). These are genuine information loss at ingest time: two distinct catalog facts
  become indistinguishable in the store. Bounded (677 of 257,495 distinct keys = 0.26%), measured,
  and mechanism identified — but NOT cosmetic.
- Impact on SA v4 validity: none for the measured workload — the eval used export-derived dockeys
  as the truth oracle on both arms equally, and exact-vs-sqlite gates passed 256/256 at every stage.
  The 677 collisions affect what a store-scan reconstruction can see, not what the measurement measured.
- Post-revert byte comparison evidence: evidence/sa-v4-postrevert-byte-verify.json — 65/66 exact,
  the one divergence pre-existing (doc 120211, present in this diff before any mutation).

Raw data: evidence/key-bijection-analysis.json
