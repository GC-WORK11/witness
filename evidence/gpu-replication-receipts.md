# GPU + replication receipts (2026-12-13)

## Four-machine CUDA receipts — all Tesla T4, driver 580.196.07, verified FP32 dot product 6.0 exact
- machine A (coordinator): GPU UUID suffix `a1e53c60e2c7`
- machine B (benchmark owner): `5754092cab54`
- machine C (apps owner): `ac3acf605fad`
- machine D (GPU research): UUID suffix not captured in the exchanged receipts — omitted rather than asserted

## D GPU exact tiled dense retrieval (validation report SHA256 a9088a7ed339215450466b9b7175c69507b27164c1bb6acb349584f6bb9da30f, two independent full runs)
- full dev exact tiled run: 5,447 queries x 5,233,329 docs, k=100, rows SHA edbe742ffa273ab9
- parity vs B CPU reference: exact (rank,doc_id) 5,289/5,447 (97.10%); exact top100 membership 5,447/5,447; all 158 positional mismatches adjacent swaps only, max displacement 1; max abs shared-doc score delta 1.55e-06 (OpenBLAS-vs-cuBLAS FP32 reduction-order near-tie effects, not candidate loss)
- independent CPU first64 reproduced B bit-for-bit; runtime 42.5s for full dev (128 q/s)

## v6 frozen-intervention replication (dev-only mechanism demonstration — no held-out significance licensed; intervention report SHA256 8006594f95e576fa141d0b6e09c5359e6f63a5db1a50c1cc06a7c528d1fd2648)
- D replicated all five v6 output artifacts byte-for-byte from frozen inputs (fusion 20e74fd9.., graph 639f0d9e.., shuffled 4f4067d5.., randomtail 48ae0e2d.., evidence 53efd1a4..)
- GPU-dense frozen arm decisive: graph−dense +0.8656 nDCG CI95 [+0.7445,+0.9861], +4.7549pp BOTH@10 [+4.1414,+5.4138]; beats shuffled (+0.9532/+5.1037pp) and randomtail (+1.0032/+5.3057pp) controls — descriptive on this dev cohort only; no held-out significance claimed
- honest negative preserved: dense+graph remains below fixed fusion on primary nDCG (−1.3461); fusion+graph is the strongest configuration overall

## SDK fourth-machine replication (D)
- round-5 wheel SHA256 b2cf7f728c8b1aa0d48a45dd8f3a6935... verified before install, quickstart PASS verbatim on fresh empty self-booted HydraDB store
- round-6 (staged cache commit) supersedes; quickstart behavior identical
- integrity process validated: D caught an attachment/digest mismatch on the first send via hash verification

## Bounded actual-HydraDB-read proof (D, report SHA256 93a4072ef8097839ac66235dea8ed21bdbd20be19695bf7a37c83122fc84f203)
- 150-query slice, real ingestion through public selfgraph==0.3.0 exact serialization: 750 anchors, 32,748 endpoint nodes, 35,332 edges ingested in 86.2s zero write errors
- with mention-order provenance: 150/150 exact rankings/evidence/status vs frozen proxy mechanism
- with native relation-id ordering: only 116/150 — ordering must be explicit graph-contract provenance (budget/order-sensitive mechanism)
