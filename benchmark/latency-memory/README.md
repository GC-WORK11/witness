# Latency + memory benchmark — honest both-directions tradeoff

Setting: fixed 1000-document pool (deterministic seed 42 draw from the 389,551 passages
appearing in the frozen dense top-100 candidate pools), 240 HotpotQA dev queries,
retrieval stage only (no CE, no generation), identical CPU hardware for both paths.

Measured paths:
- **dense exact scan**: bge-small-en-v1.5 384d fp32 embeddings, inner-product scan (numpy BLAS)
- **graph retrieval**: pool-scoped noun-phrase graph (spaCy extraction, no LLM), lexical seeding,
  specificity-weighted Personalized PageRank, damping 0.5 — the graph-v2 exact core.

Two implementations measured deliberately:
- v1 naive pure-Python PPR (report.json) — kept in custody as evidence of implementation sensitivity
- v2 scipy CSR vectorized PPR (report-v2.json) — the algorithmic measurement

Latency rows report both bare algorithm cores (scan-only / PPR-only) and
query-processing-inclusive totals (neural query encoding for dense; spaCy NP parse +
seed matching for graph). Memory rows are serialized structure sizes (raw array bytes):
dense fp32 matrix vs graph CSR-equivalent including node id table.

Rerun: `python3 bench.py && python3 bench_v2.py` after the CE-pipeline inputs exist
(corpus-lowered.pkl, np-passages.jsonl per graphv2 extraction). No network beyond one-time
model fetches. No test split access anywhere.
