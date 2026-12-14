# MORNING PACKAGE — 06:00 IST, deadline 09:00. Three hours. This is the whole plan.

## Hour shape (60 min of learning, then record, then submit)

**06:00–06:40** — learn the script below out loud, twice. Not memorize — internalize the shape.
**06:40–06:50** — rehearse the click path once on the live site.
**06:50–07:20** — record the technical walkthrough (loom, face + screen, one take, 3–5 min).
**07:20–07:40** — the launch video is ALREADY RENDERED: `launch/witness-launch-video.mp4` in the repo (68.6s, motion film, professional voiceover, paper aesthetic). Watch it once. If you love it, it's yours to post — no recording needed. If you want changes, tell me and I regenerate segments.
**07:40–08:30** — fill the submission form (contents pre-written below — copy-paste).
**08:30–09:00** — buffer for disasters. I am online the whole time.

---

## THE SCRIPT — what Witness is, in your voice (say it until it's yours)

**The problem.** Every AI answer you've ever read is wrong somewhere — and the system cannot tell you where. The reason is structural: the whole industry stores knowledge by shredding text into numbers — embeddings. Similar meanings, similar numbers. But the numbers are opaque — you cannot look inside and ask "which fact is this?" So when the world changes, the only repair is re-embedding everything and praying.

**What I built.** Witness is a fact-level graph retrieval and correction engine. Instead of storing chunks as embeddings, it stores facts as typed edges in a graph — who wrote what, who acted in what — and every edge carries its receipt: the exact bytes of the source it came from. Retrieval runs personalized PageRank over that graph — the mathematics that made Google — flowing probability from the entities in your question through the connections.

**The evidence.** On HotpotQA — a public benchmark, real documents, gold answers, the dev split, test sealed — this beats dense vector RAG by +4.3 nDCG and +4.7 recall at full 5,447-query scale, statistically overwhelming, on pure CPU. No GPU anywhere in retrieval. And the canonical cascade — lexical seeding, graph reweighting, coverage insertion, cross-encoder, with zero neural components anywhere in retrieval — hits 0.854 nDCG, over thirteen points above dense vector RAG, significant against every control, with zero tuning: the consistency control reproduced the frozen baseline byte-for-byte on all 5,447 queries first. Even indexing is cheaper: fact extraction costs 9 milliseconds per passage against 26 to 53 for embedding — the graph is cheaper to build than the vector index, not just cheaper to correct. Every number regenerates with `make eval`; a hostile-judge audit passed with zero discrepancies.

**The thing nobody else has.** Correction economics. In the live product you can challenge one fact — one edge — and every answer that depended on it re-derives surgically in milliseconds. Vector systems can only re-embed the corpus: measured 46x to 461x more expensive as corpora scale. Correction of content beats re-scoring of content — that thesis shows up even inside retrieval itself, where our coverage-repair mechanism beat every reweighting variant under cascade. That's the honest internal evidence, published negative results and all.

**The close.** Witness is open source. The demo is live. The benchmark harness is in the repo. This is what post-vector memory looks like: answers with receipts, and correction that costs almost nothing.

---

## The click path (rehearse once at 06:40)

1. Open https://witness-demo.onrender.com — the main page IS the playground.
2. Click "load the worked example pair" → "Extract and connect". Watch the constellation bloom — facts appearing as edges LIVE. Say: "nothing hardcoded — this extraction just happened."
3. **Click any edge in the constellation** — the receipt inspector opens: exact quote + byte offsets. Say the line: "every fact carries its receipt — the exact bytes it came from."
4. Tap exactly two people to connect → the answer derives. Open the proof — exact lines.
5. **The money shot**: tap an extracted credit to retract exactly that fact — watch the constellation ripple, the answer re-derive live: what broke, what survived, what newly surfaced. Say: "one surgical repair instead of re-embedding everything — 46 to 461 times cheaper."
6. Tap again — undo restores it.
7. Then quickly show https://witness-demo.onrender.com/app.html#recut — "the same engine as a consumer product: movie night for two" — run the Pulp Fiction / Fight Club path if time allows, or just show it and move on.
8. Close on https://witness-demo.onrender.com/site/ — "and the whole thing is open source, every number reproducible with make eval."

If anything hiccups: keep talking, honesty over polish, one take is fine.

---

## Submission form — pre-written answers

**Project name:** Witness — answers with receipts

**Tagline:** Fact-level graph retrieval with byte-exact provenance and surgical correction — the post-vector memory architecture, built on HydraDB.

**Repo:** https://github.com/GC-WORK11/witness (public)

**Live demo:** https://witness-demo.onrender.com

**Product site:** https://witness-demo.onrender.com/site/

**Description (copy-paste):**
Witness is a fact-level graph retrieval and correction engine built on HydraDB. Instead of shredding text into opaque embedding vectors, it stores facts as typed edges in a graph — each edge carrying byte-exact receipts of its source passage. Retrieval runs personalized PageRank over this assertion graph and beats dense vector RAG by +4.3 nDCG@10 / +4.7 recall@10 across the full HotpotQA dev split (5,447 queries, controlled identical candidate pools, paired-bootstrap significance), on pure CPU with no GPU in the retrieval path. The correction primitive is the category shift: retracting one assertion re-derives every dependent answer surgically in milliseconds — measured 46x–461x cheaper than vector RAG's only repair path (full re-embedding) as corpora scale to 1k–10k documents. Everything is reproducible: `make eval` regenerates every number from sha256-pinned frozen artifacts. Negative results, statistical-power corrections, and the fusion-tax minority are published alongside the wins.

**Benchmark:** HotpotQA dev split (test sealed). Harness in-repo under benchmark/. Same text, same LLM-free retrieval comparison, controlled pools. Accuracy-cost-latency per query reported in README.

**What challenged us / how we solved it:** (the honest engineering story — initial fusion pilot negative due to pool-depth confound, resolved by controlled depth-1000 experiment; pilot-scale statistical-power artifact on embedding seeding caught and corrected at cohort scale; cascade inversion discovery — reweighting advantages alone get absorbed by the cross-encoder while coverage insertion compounds — resolved by composing both: the synthesis cascade is the strongest measured, confirming correction-of-composition as the binding constraint.)

---

## If something is broken at 06:00
Message me FIRST, do not debug alone. I will be watching.
