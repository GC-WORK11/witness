# Artifacts custody — controlled-matrix ranking evidence

Every ranking artifact behind the controlled-matrix and synthesis numbers, zstd-compressed, independently verifiable.

- `SHA256SUMS.artifacts` — sha256 of the compressed `.zst` files exactly as shipped. Verify: `cd artifacts && sha256sum -c --quiet SHA256SUMS.artifacts && echo custody-verified`
- `SHA256SUMS.artifact-payloads` — sha256 of the uncompressed jsonl payloads. Verify a roundtrip: `zstd -dc <file>.jsonl.zst | sha256sum` must match the payload line.

Format of every payload: jsonl rows `{"query_id", "rank", "doc_id", "score"}`, 100 rows per query, 5447 queries (544,700 rows), HotpotQA dev only — test split never touched in generation. Scoring: `benchmark/hotpotqa/score_pytrec.py` against the frozen qrels parquet in `benchmark/evidence/hotpotqa-frozen-rankings-v1/`. One-command outcome verification after the benchmark environment exists: `make eval-controlled-artifacts` (or `benchmark/.venv/bin/python artifacts/verify_controlled_artifacts.py`) checks compressed hashes, payload roundtrip hashes, strict ranking shape, query universe, and exact published metrics for all twelve artifacts.

| file | arm |
|---|---|
| lexonlyfull-sweep-a0.75.jsonl.zst | canonical CPU-only lexical-PPR first-stage, alpha 0.75 |
| ctrlunion-full-sweep-a0.75.jsonl.zst | union-seeded PPR first-stage, alpha 0.75 |
| lexonlyfull-ce.jsonl.zst | lexonly-PPR + CE cascade |
| ctrlunion-full-ce.jsonl.zst | union-PPR + CE cascade |
| synthesis-fs-full.jsonl.zst | union-PPR + coverage-bridge insertion first-stage |
| synthesis-ce.jsonl.zst | union-PPR + insertion + CE cascade |
| lexsynth-fs-full.jsonl.zst | canonical lexonly-PPR + insertion first-stage |
| lexsynth-ce.jsonl.zst | canonical lexsynth + CE cascade |
| trivial-uni-fs-full.jsonl.zst | independent trivial unigram-overlap control first-stage |
| trivial-bi-fs-full.jsonl.zst | independent trivial surface-bigram control first-stage |
| trivialbi-ins-fs-full.jsonl.zst | trivial surface-bigram + coverage-bridge insertion first-stage |
| trivialbi-ins-ce.jsonl.zst | trivial surface-bigram + insertion + CE cascade — strongest measured cell |

Frozen comparator artifacts (dense-only, graphoff, graphon first-stage, dense+CE, graphon+CE, unionpool+CE) live in `benchmark/evidence/hotpotqa-frozen-rankings-v1/` with their own sha256-embedded filenames and manifest. Every row of the published pairwise matrix can be regenerated from these two custody sets with the shipped scorer.
