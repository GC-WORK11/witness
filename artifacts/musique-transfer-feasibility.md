# MuSiQue synthesis transfer — feasibility assessment and complementarity probe

2026-12-15 ~03:50 IST. Commissioned as priority (3) conditional on (1)+(2) landing before 05:00 — they did (03:30). Honest verdict: **NO-GO for a rigorous transfer inside the remaining window**, documented here with the evidence-bearing probe that WAS executable from custody artifacts.

## Why exact transfer is not responsible execution tonight

1. **The depth-1000 channel rankings are not in frozen custody.** The MuSiQue frozen export (musique-rankings-top100 npz) carries only the per-arm top-100 finals as compact content indices. PPR reweighting — the reweight half of synthesis — operates on the depth-1000 fusion pool before truncation; those per-channel rankings do not exist in the public custody artifacts. Regenerating them means re-running the full MuSiQue retrieval generation (dense bge-m3 over the eval corpus, BM25, normsum fusion) — a multi-hour pipeline with semantic-fidelity risk against the frozen baseline, in a window of ~90 minutes.
2. **Cost of a sloppy transfer exceeds cost of absence.** A hurried reimplementation that subtly diverges from the frozen pipeline would produce a number that cannot be compared against the published arms — worse than no number, and exactly the "cheap stuff" the evidence discipline forbids.
3. What exact transfer requires, scoped for whoever picks it up: (a) regenerate or obtain custody of dense/lexical depth-1000 channels per query; (b) NP extraction over MuSiQue eval passages (~139k passages — cheap, minutes); (c) pool-local PPR identical to the hotpotqa canonical mechanism; (d) insertion via the existing musique-native mention graph (build_graph in run_retrieval.py — already native, cheap); (e) CE cascade reusing musique-ce-scores npz where (query,passage) pairs overlap. Estimated honest effort: 3-4 hours with validation.

## What the custody artifacts DO show — complementarity probe, exact verifier decode

Per-query ndcg@10 recomputed from the frozen npz with byte-exact verifier semantics (sanity: reproduces published means exactly — graph 0.5975 vs README 59.75, dense 0.5523 vs 55.23):

| measurement | value |
|---|---|
| graph arm wins over dense (per-query ndcg) | 908 queries |
| dense wins over graph | 309 queries |
| both perfect | 147 |
| graph-perfect-dense-zero / reverse | 0 / 0 |
| oracle per-query routing upper bound | 0.6106 |
| normsum fusion actual | 0.5990 |
| routing headroom remaining | +1.2 points |

Interpretation, honestly bounded: the win/loss ratio (2.9×) confirms the graph signal is real and complementary on MuSiQue, but the structure differs from HotpotQA — per-question 20-context pools mean both arms share the same small candidate universe, so there are no unique-solve queries (0/0 perfect-vs-zero) and little oracle headroom left after fusion (+1.2 vs HotpotQA's +1.7). The MuSiQue setting structurally compresses the composition opportunity: insertion cannot import out-of-pool bridges the way it does at corpus scale, because the retrieval universe itself is the per-question context set. The synthesis mechanism's biggest advantage — corpus-scale recall injection — is architecturally attenuated in this benchmark's design. Whether the residual reweighting benefit survives cascade is exactly what the transfer experiment would measure, and it is genuinely uncertain — a real research question, not a foregone positive.

## Recommendation

Do not force the transfer into the submission timeline. If MuSiQue composition evidence is wanted, schedule 4 focused hours with the depth-1000 regeneration validated against frozen custody first — anything less produces a number we could not defend.
