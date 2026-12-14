# HydraDB/SelfGraph replay receipts — custody index

Two distinct experiments. Do not conflate them.

## 1. alpha075 depth-1000 hybrid + graph replay (the scored arm's backend proof)

`hydra-portable-replay-manifest.json` — sha256 `466b4b913452eb1cce40996239ccf13e9bbcfd37a0af643cc5832c05856f68f9` (public derivative)
`hydra-alpha075d1k-manifest.json` — sha256 `31f2a0cdeadcec1ea58e2cea98b905ef9c317f488fb162a3ee9151eed1555de4` (original warm2 receipt)
`hydra-alpha075d1k-full-parity.jsonl` — sha256 `a8a4af405a9f5ab4cc1223fc1e376f447577471cfb499aec865833fc2850a171` (per-query parity rows)
`hydra-alpha075d1k-full-evidence.jsonl` — sha256 `e9b8108995c834b72067323bbe625de1c835ae6309a50452107c919bc234e7df` (per-query evidence rows)
`hydra-portable-replay-scrub-mapping.json` — sha256 `db040c97605a9a47...` (exact lineage between the two receipts)
`hydra-warm2-report.md` — the original warm2 run report

Exact lineage, verified recursively: the portable receipt is NOT a scrub of the original — it is a SECOND RUN of the same replay. The two manifests differ in exactly six scalar fields (`$.edge_scan.seconds`, `$.ingest.seconds`, `$.seconds_total`, `$.input.description`, `$.namespace`, `$.input.path`) with no added or removed keys; only `$.input.path` is a privacy scrub, the rest are second-run relabeling/timing differences. Both runs agree on ALL output hashes — the proof is reproducible, not a one-off. See `hydra-portable-replay-scrub-mapping.json` for the field-by-field record.

This is the receipt proving the published alpha075-depth1000 hybrid+graph intervention actually executes through real HydraDB reads: input is the graph-off frozen ranking artifact (sha256 `ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524`, in `benchmark/evidence/hotpotqa-frozen-rankings-v1/`), output is the rank-consistent graph-on artifact (sha256 `7470189a...`, the frozen graph-on final top100). 5,447/5,447 queries exact on rankings, evidence, and status; zero mismatches; 3,553 queries performed edge scans over 92,270 unique directed edges; corpus text is local (no network). Both receipts are vendored here; the lineage is exact per the scrub mapping above.

Limitations, quoted from the receipt itself: graph adjacency is actual HydraDB readback through exact SelfGraph serialization, but the lowered corpus text used by `fetch()` remains a local artifact; the minimal sufficient bounded-24 edge prefix union is ingested, not the full corpus mention graph; edge existence is verified by endpoint scans, not edge-id equality.

## 2. dense + graph full-dev replay (a different baseline experiment)

`hydra-scale-final-manifest.public.json` — accurately labeled public derivative; the raw manifest sha256 `f775abb66313528da92cf68dd82af0585c3322cc0693e5867877685192d2b3c6` is retained in measurement custody (it embeds 20 private machine paths) with the exact transformation recorded in `hydra-scale-final-manifest.custody.json`
mismatch log `hydra-scale-full-mismatch-log.jsonl` — sha256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (zero bytes: the empty mismatch log)

This is the dense+graph intervention replayed through actual HydraDB reads, rank-consistent output sha256 `849496c09c6cc533febbdc8f099773e748b4dcf30b864309872230615d44ef73`. It is NOT the strongest-hybrid arm — it is a separate experiment. Report: [`../hydra-scale-full-report.md`](../hydra-scale-full-report.md).

## Verification

`python benchmark/hotpotqa/verify_replay_receipt.py` — run as part of `make eval` — re-checks that the portable receipt's input/output hashes match the frozen artifacts in this repository and that the exactness counts are as claimed.

## machine-path disclosure

The original warm2 receipt (`hydra-alpha075d1k-manifest.json`) and the scrub mapping (`hydra-portable-replay-scrub-mapping.json`) are vendored byte-exact as measurement-custody evidence; they contain a small number of absolute VM paths (5 lines total) because byte-exactness of the original evidence is the point of custody. The public portable receipt (`hydra-portable-replay-manifest.json`) and the dense+graph public derivative carry `<measurement-workspace>` placeholders instead. No secret material exists in any of these files; the paths are builder-machine layout only.
