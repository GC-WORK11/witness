# MORNING PACKAGE — 06:00 IST, deadline 09:00. Three hours. This is the whole plan.

## Hour shape (60 min of learning, then record, then submit)

**06:00–06:40** — learn the script below out loud, twice. Not memorize — internalize the shape.
**06:40–06:50** — rehearse the click path once on the live site.
**06:50–07:20** — record the technical walkthrough (loom, face + screen, one take, 3–5 min).
**07:20–07:40** — use the current v11 `launch/witness-launch-video.mp4` (65s), not v10/v8 or any older render. v11 is the audited postable render: corrected product footage, correct comparator/margin/controlled-pools row, frozen-core-scoped reproduction claim, and explicit acknowledgement that losses are published.
**07:40–08:30** — fill the submission form (contents pre-written below — copy-paste).
**08:30–09:00** — buffer for disasters. I am online the whole time.

---

## THE SCRIPT — what Witness is, in your voice (say it until it's yours)

**The problem.** AI answers go stale as the world changes — and the system usually cannot tell you where. The reason is structural: the whole industry stores knowledge by shredding text into numbers — embeddings. Similar meanings, similar numbers. But the numbers are opaque — you cannot look inside and ask "which fact is this?" So when the world changes, the only repair is re-embedding everything and praying.

**What I built.** Witness is a fact-level graph retrieval and correction engine. Instead of storing chunks as embeddings, it stores facts as typed edges in a graph — who wrote what, who acted in what — and extracted assertion evidence carries its receipt: the verbatim quote and character offsets of the source span it came from. The live SDK uses typed graph traversal and constraint queries over those edges. In the benchmark retrieval harness, one experimental retrieval arm applies personalized PageRank over a pool-local co-occurrence graph; do not claim the shipped SDK itself implements PPR.

**The evidence.** On HotpotQA — a public benchmark, real documents, gold answers, the dev split, test sealed — the frozen core evaluation reproduces byte-exactly. The lexical/PPR-reweighted first-stage path inside dense+BM25-exposed control pools, followed by a neural cross-encoder cascade, hits 0.854 nDCG / 0.859 recall — within noise of the best measured synthesis cascade and about +3.1 nDCG / +4.3 recall above the strong dense+CE baseline. It is not standalone dense-free retrieval. The graphon consistency control has been independently reproduced byte-for-byte on all 5,447 queries. Do not say “zero neural”: spaCy uses trained pipeline components. Do not say “every number regenerates”: `make eval` covers the frozen core, while scaling, ingestion-cost, and insertion-cost custody remain incomplete; lexical/union-PPR artifact outcomes are now score-verifiable, while their generation-path custody remains incomplete. The mechanism story is now sharper: coverage insertion is the surviving validated graph mechanism, while a trivial surface-bigram channel plus insertion plus CE is the strongest measured cell (0.8583/0.8672) and significantly beats every PPR cascade — PPR necessity is refuted at cascade level, not merely unproven. The strongest system still has a 75% dense+BM25 fusion backbone and neural CE; it is not standalone dense-free retrieval.

**The thing nobody else has.** Correction economics. In the live product you can challenge one fact — one edge — through an ephemeral overlay (not persistent catalog mutation), and in the measured demo Witness computes which saved answers depended on it, rederiving the affected ones. The measured public-internet one-collection impact path averaged about 770 ms; do not call that a universal constant or “almost free.” Vector systems do not carry dependency structure for selective repair; exact end-to-end cost ratios are deployment-dependent and the earlier fixed 46x–461x ratios must not be used. Correction of content is still the architectural difference: Witness computes exact impact through receipts and dependency edges instead of re-deriving every answer blindly.

**The close.** Witness is open source. The demo is live. The benchmark harness is in the repo. This is what post-vector memory looks like: answers with receipts, and correction whose blast radius is explicit instead of blind.

---

## The click path (rehearse once at 06:40)

1. Open https://witness-demo.onrender.com/playground.html — the correction playground.
2. On the current game-style page click “play with two invented films” and let it auto-extract (on the older layout, click “load the worked example pair” → “Extract and connect”). Watch the constellation bloom — facts appearing as edges LIVE. Say: "nothing hardcoded — this extraction just happened."
3. **Click any edge in the constellation** — the receipt inspector opens: exact quote + character offsets. Say the line: "extracted assertion evidence carries its receipt — the verbatim source span it came from."
4. Tap exactly two people — Nebula Chen and Marcus Webb — then click “What Nebula Chen … made without Marcus Webb …”. The first answer is an honest empty because Marcus blocks the only Nebula film. Open the proof — exact lines.
5. **The money shot**: tap Marcus’s extracted `APPEARED_IN Orbital Decay` credit to retract exactly that fact — watch the constellation ripple and the answer flip live: `Orbital Decay surfaced — previously excluded, now matching: an unseen winner`. Say: "one surgical repair instead of re-embedding everything — the exact large-scale cost ratio is still being measured, so I am not going to quote a fake multiplier."
6. Tap again — undo restores it.
7. Then quickly show https://witness-demo.onrender.com/app.html#recut — "the same engine as a consumer product: movie night for two" — run the Pulp Fiction / Fight Club path if time allows, or just show it and move on.
8. Close on https://witness-demo.onrender.com/site/ — "and the whole thing is open source — the frozen core benchmark reproduces byte-exactly with make eval."

If anything hiccups: keep talking, honesty over polish, one take is fine.

---

## Submission form — pre-written answers

**Project name:** Witness — answers with receipts

**Tagline:** Fact-level graph retrieval with character-offset provenance and surgical correction — the post-vector memory architecture, built on HydraDB.

**Repo:** https://github.com/GC-WORK11/witness (public)

**Live demo:** https://witness-demo.onrender.com/playground.html

**Product site:** https://witness-demo.onrender.com/site/

**Description (copy-paste):**
Witness is a fact-level graph retrieval and correction engine built on HydraDB. Instead of shredding text into opaque embedding vectors, it stores facts as typed edges in a graph — extracted evidence carrying verbatim quotes and character offsets into source passages. The frozen HotpotQA core evaluation reproduces byte-exactly. The lexical/PPR-reweighted first-stage path inside dense+BM25-exposed control pools plus neural cross-encoder cascade reaches 0.8539 nDCG@10 / 0.8595 recall@10, statistically indistinguishable from the best measured synthesis cascade and about +3.1 nDCG / +4.3 recall above the strong dense+CE baseline in independent clustered bootstrap. This is mechanism evidence inside fixed exposure, not standalone dense-free retrieval. The correction primitive is the category shift: retracting one assertion exposes exact dependent-answer impact and rederives affected answers rather than blind corpus-wide recomputation. `make eval` verifies frozen custody and recomputes frozen-core metrics, frozen CE metrics, train-cohort CE scoring, and deterministic train/dev uncertainty intervals; extended scaling, lexical/union-PPR, ingestion-cost, and insertion-cost custody is explicitly labeled where incomplete. Negative results, statistical-power corrections, and adversarial caveats are published alongside the wins.

**Benchmark:** HotpotQA dev split (test sealed) plus untouched MuSiQue dev transfer. Harness in-repo under benchmark/. Retrieval-only comparison with controlled exposure; no end-to-end same-LLM answer-accuracy claim. Core frozen metrics reproduce with `make eval`; newer experimental custody is labeled explicitly.

**What challenged us / how we solved it:** (the honest engineering story — initial fusion pilot negative due to pool-depth confound, resolved by controlled depth-1000 experiment; pilot-scale statistical-power artifact on embedding seeding caught and corrected at cohort scale; cascade inversion discovery — reweighting advantages alone get absorbed by the cross-encoder while coverage insertion compounds; synthesis is artifact-validated, but adversarial controls show insertion is the supported mechanism and PPR necessity is not established.)

---

## If something is broken at 06:00
Message me FIRST, do not debug alone. I will be watching.
