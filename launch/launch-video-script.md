# Witness Launch Video — Script & Shot List (social media, 60–90 seconds)

Purpose: requirement 4 of the hackathon — "a launch video for the product to post on social media."
Distinct from the technical walkthrough (requirement 3). This one is punchy, product-first, for X/LinkedIn.
No AI voiceover — Govinda's voice, energetic, casual. Screen capture heavy, face optional (loom face-in-corner fine).

## Structure (75 seconds)

**0:00–0:08 — Hook (cold open on the money shot, no intro)**
Screen: the Witness app mid-mutation. The bracket quote is visibly crossed out and replaced.
Voice: "Every AI answer you've ever seen is already wrong somewhere — and it can't even tell you where."

**0:08–0:20 — The problem, one breath**
Screen: quick flash of a vanilla RAG answer (any chat UI) with a subtly wrong fact highlighted after the fact.
Voice: "Vector search stores vibes — chunks of text squashed into numbers. When the world changes, nothing inside knows which fact died. You re-embed everything and pray."

**0:20–0:35 — The product**
Screen: witness-demo.onrender.com — live query. "Whoever wrote Pulp Fiction" + "someone in the cast of Fight Club" → Brad Pitt. Then: the exact source lines, with the citation receipt open.
Voice: "Witness stores facts, not vibes. Every claim is an edge in a graph with the receipt — the exact bytes it came from. So answers don't just rank — they carry proof."

**0:35–0:55 — The correction (the signature moment, slow down here)**
Screen: challenge the Brad Pitt credit. Watch the mutation propagate. The mutation list fills. Undo restores it.
Voice: "And when a fact is wrong — watch this. I challenge one edge. Every answer that depended on it recomputes in milliseconds. One surgical repair instead of a full re-index. Then undo puts it back. Nobody else can do this."

**0:55–1:10 — The receipts, fast**
Screen: quick cuts — the benchmark numbers table (or the repo README table), the paper-style website, make eval running in a terminal.
Voice: "It's not a demo trick. On a public benchmark the retrieval core beats vector RAG by over four points — measured, significant, reproducible with one command. The repo is open. Every number regenerates."

**1:10–1:15 — Close**
Screen: black card, white text: "Witness — answers with receipts." + GitHub URL + hydra mention.
Voice: "Witness. Answers with receipts. Built on HydraDB."

## Production notes
- Record AFTER the technical walkthrough is done — reuse the rehearsed click path, it will be muscle memory.
- One take per section is fine; cut in loom/yt editor. Energy over polish.
- The correction sequence (0:35–0:55) is the whole video — if nothing else lands, that must.
- Keep total under 90s. Social algorithm favors <60s if possible: the problem section compresses first.
- Caption it when posting; most social viewing is muted.
