# MuSiQue untouched-cohort benchmark integrity pack

**Headline result: no broad graph win.** On the untouched MuSiQue-Ans development cohort, the graph slot intervention slightly but significantly underperforms the strongest primary normsum hybrid. A small positive graph-specific effect remains against matched slot controls. The full report in `results/MUSIQUE-UNTOUCHED-RETRIEVAL-REPORT.md` preserves the negative result exactly as observed.

## Lightweight frozen verification (default judge path)

After the benchmark Python environment has been created, this path uses no additional network, no GPU, no benchmark document payload download, and no large intermediate tensors. It verifies the compact frozen artifacts by SHA256, recomputes every published retrieval number from those artifacts, and compares the recomputation with the published metrics.

```bash
make -f benchmark/Makefile musique-verify-frozen
```

Output: `benchmark/benchmark-out/musique/frozen-verification.json`

The reader/answer lane is intentionally explicit:

```bash
make -f benchmark/Makefile musique-reader-blocked
```

Output: `benchmark/benchmark-out/musique/reader-blocked-status.json`

It emits machine-readable `status=blocked`: same-exact-hosted-model feasibility was not approved, local neural inference is prohibited, no live Cloudflare calls were made, and no answer accuracy is claimed.

## What is frozen here

The `frozen/` directory is about 15 MiB and contains:

- exact top-100 rankings for all 8 arms (`query_index`, rank, corpus content index, exact float64 score as parsed by the original scorer);
- exact support qrels as corpus content indices;
- each question's own 20-context map plus the compact within-context rank ordering needed for the predeclared fixed-k diagnostic (this avoids vendoring full depth-1000 rankings);
- shared-source cluster assignments for the predeclared clustered bootstrap;
- canonical corpus content-id list and official-order query-id list;
- `data/answer-subset-150.ids.txt`, SHA256 `6b118c6e9c59c22537c83eee7eb946c9abe3b4b394bd2bad5e9b6bc87c966996`.

This is sufficient for every published retrieval number because no published retrieval metric uses ranks below 100. The original full depth-1000 JSONL rankings and large intermediate artifacts remain in the custody evidence archive, SHA256 `28cc40e160fe08bbf328bb6c87b63fb57c10587febbbe22a8b95ca91b212cc5e` (423 MiB compressed), referenced here rather than vendored into the repository.

## Full regeneration path (not the lightweight judge path)

Full regeneration requires network access for public inputs, about 300 MB of public input artifacts, several GB of temporary output, Python 3.11+ in the tested unified reproduction environment, numpy, Tantivy, FAISS, and optional CuPy for the GPU parity receipt. It does not require or perform neural inference: all dense vectors are precomputed public TreeHop/BGE-M3 vectors.

Inputs and exact pins are in `PREDECLARATION-untouched-cohort.md`:

- MuSiQue upstream: https://github.com/StonyBrookNLP/musique
- official archive Google Drive id: `1tGdADlNjWFaHLeZZGShh2IRcpO6Lv24h`
- official dev member SHA256: `15fa63794d18a94ce12411aca6e2327e65b6e83b0b1490efab3f1962e48abf3b`
- TreeHop mirror: https://github.com/allen-li1231/treehop-rag commit `73ded88436970b09f29c54cfcc46dc5877ee688f`
- TreeHop input hashes are pinned in the predeclaration and freeze manifest.

Once inputs are present:

```bash
make -f benchmark/Makefile.musique eval \
  MUSIQUE_INPUT_DIR=/path/to/musique-treehop-inputs \
  MUSIQUE_OFFICIAL=/path/to/musique_ans_v1.0_dev.jsonl
```

That target validates custody/alignment, freezes code and input hashes, executes retrieval, and scores it. It is the heavy regeneration path, not required for `musique-verify-frozen`.

## Custody and scope limits

- Official development split only; the test split was never accessed.
- Pooled dev-context retrieval over 21,100 unique passages, not full-Wikipedia retrieval.
- Exact paragraph/content-ID qrels; title sets never used.
- Ranking processes read inference-only query rows; gold/qrels are read only by the separate scorer.
- Reader accuracy, latency and cost are not claimed.
