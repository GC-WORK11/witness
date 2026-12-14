# Clean-directory smoke evidence

Evidence copied from a clean directory containing only this integration overlay, a freshly created `benchmark/.venv`, and the pinned pyserini wheel supplied as a local input. Paths in the copied evidence were sanitized to `<CLEAN_ROOT>`; artifact content hashes inside the JSON are unchanged.

Runtime result:

- smoke driver exit: 0
- smoke summary runtime SHA256 before path sanitization: `0a7d232aa6995b83a447ad40484fca160c4a18f1fe2a282ff03ae30a7f60db0a`
- sanitized checked-in `smoke-summary.json` SHA256: `171a6ebcbdbf3258626cfdccfd7e181a8578cf42fd80fa391c707a67cea12667`
- elapsed: 7.014832496643066 seconds
- completed steps: 19
- synthetic corpus: 600 rows in 6 parquet shards
- synthetic dev queries: 4
- generation qrels present in generation tree: false
- independent scan: 1,200 edges, zero null rows, zero quote mismatches
- deep-control adapter self-test: pass
- Lucene/Anserini indexing and exact BM25 conversion: pass
- fusion first100 recheck mismatch count: 0
- deep-control mechanical validation: pass, error_count 0
- substitutions exercised: 2 graph substitutions and 2 deep-control substitutions for each of the 4 synthetic queries
- strict scorer completed on fusion, graph, and deepcontrol arms
- test access: none

Important limitation: this is a bounded mechanics smoke using synthetic non-benchmark rows. It is not benchmark effectiveness evidence and does not re-download the 11GB public corpus or rerun full-dev reproduction. Full-dev feasibility is documented from the completed pilot full-dev lane in `benchmark/hotpotqa/HOTPOTQA_REPRODUCE.md`.
