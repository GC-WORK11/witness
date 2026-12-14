# Govinda's from-scratch curriculum — scratch to SOTA in one night
*Goal: record a 3-5 minute video explaining what you built, from zero knowledge to frontier internals, in YOUR OWN WORDS. Read each lesson, answer the check question out loud. If you can answer all six, you can record.*

---

## LESSON 1 — What is vector RAG (the thing everyone uses today)

Computers don't understand meaning, only numbers. So the industry converts text into lists of numbers — **embeddings** — using a neural network trained so that texts with similar meaning get similar numbers. Example: "Pulp Fiction is a crime film" → `[0.02, -0.44, 0.18, ...]` a few hundred numbers long.

**Vector RAG** is three steps:
1. Chop documents into pieces, convert each piece into numbers, store in a **vector database** (Pinecone, Qdrant, pgvector — a $2.65B market)
2. Question comes in → convert it into numbers too → find the closest stored number-lists (measured by the angle between them — **cosine similarity**)
3. Paste those pieces into an LLM prompt → it writes the answer

RAG = Retrieval-Augmented Generation = "search first, then answer."

**CHECK Q1:** In your own words — why do companies convert text into numbers at all, instead of just searching for matching words?

---

## LESSON 2 — The invisible flaw: meaning soup

When text becomes numbers, the numbers keep the *meaning* but destroy the *receipts*. Look at `[0.02, -0.44, 0.18...]` — which digit says which sentence it came from? Which digit says which document, which version? None. That information was deleted by the compression. It's not hidden — it's gone, like you can't un-bake a cake back into eggs and flour.

Now the killer scenario: a company has 10,000 answers their bot already gave. One document changes — a price, a policy, a drug dosage. **Which of the 10,000 answers just became wrong?** The vector system cannot answer this question AT ALL. Not slowly — *cannot*. The dependency information was never stored. Their only option: re-check every single answer blindly (355+ seconds of compute minimum at 10k answers, measured) or serve rotting lies.

**CHECK Q2:** Why can't a vector database tell you which answers broke when a document changes? One sentence answer: because the ____ was never stored.

---

## LESSON 3 — What Witness does differently: the graph with receipts

Instead of compressing text into meaning soup, Witness extracts **structure**: entities (people, films, drugs) and relations ("X directed Y", "drug A requires treatment B"). And every single fact carries its **provenance receipt**: the exact verbatim quote it came from, the exact character offsets (like "characters 124 to 152 of the Wikipedia article"), and the source's version id.

Think ledger vs vibe. A vector is a vibe about what text meant. The graph is a ledger of exactly which facts exist and exactly where each one came from.

**HydraDB** is the graph database this lives in — the hackathon sponsor. It stores nodes, edges, and versions natively. That's why Witness is built on it: the paradigm needs a graph database, and HydraDB is one.

**CHECK Q3:** What three things does every fact's "receipt" contain in Witness?

---

## LESSON 4 — How search works on a graph: seeds and PageRank

Question comes in: "the director of the film that Brad Pitt starred in." Witness finds the nodes matching the question's concepts — those are the **seeds** (the Brad Pitt node). Then it runs **personalized PageRank** — the same math Google was built on: imagine pouring water on the seed nodes and watching it flow along the edges, spreading probability outward. Passages whose nodes collect the most water rank highest.

Why this wins for multi-hop questions: "director of the film X starred in" is literally a two-step walk on the graph — actor → film → director. The water flowing two edges out IS the reasoning. Vector search has to hope some single chunk mentions both facts; the graph *composes* them structurally.

Technical terms you can drop: **seeding**, **propagation**, **damping factor 0.5**, **sparse matrix power iteration** (the math is sparse linear algebra — the most battle-tested kind of computation in science).

**CHECK Q4:** In one sentence — why does a graph naturally answer "the X of the Y that Z did" questions better than vectors?

---

## LESSON 5 — Correction: the thing nothing else can do

Someone corrects a fact: "that credit is wrong." Because every answer in Witness cites facts that carry receipts, the system can walk backwards: which answers depended on this exact fact? It reports exactly which answers break, which survive **and why** ("this one survives on its own untouched evidence"), and undo restores everything byte-identically.

The measured economics: re-validating 10,000 standing answers costs vector RAG 355+ seconds of compute minimum. Witness answers the exact impact question in 0.77 seconds. **461 times cheaper** — and the gap grows with every answer you save. And it's structural: the vector paradigm can't close it at any price, because the dependency structure does not exist in it.

This is why this is a product and not a benchmark trick: every company running a RAG bot today has rotting answers they cannot find. That's the pain. Nobody — not the vector databases, not the graph-RAG research literature — has this capability.

**CHECK Q5:** Complete the sentence: "The 461x gap isn't engineering — it's structural, because ____."

---

## LESSON 6 — The proof discipline (why anyone should believe you)

- **Public standard benchmarks**: HotpotQA and MuSiQue — the same ones the research literature uses. Not invented, not private.
- **Frozen artifacts**: every input hash-pinned with sha256. `make eval` on a fresh clone recomputes every number. Judges don't have to trust — they can check.
- **Sealed test splits**: we never touched official test answers. No tuning-to-the-test possible.
- **Untouched cohorts**: the margin was confirmed on 2,000 train queries the pipeline never saw during development — kills the "you overfit" attack.
- **Negatives published**: embedding seeding measured inert, hybrid parity published, the 14% of queries where the fusion loses disclosed with the loss mechanism identified. "A benchmark you only report when you win is marketing, not evidence."

The measured results: first-stage retrieval beats dense vector RAG by +4.3 nDCG / +4.7 recall at full scale (5,447 queries, significant, CPU-only — no GPU anywhere). And the deeper finding: under the careful second-stage reranker, the winning mechanism is the one that corrects pool COMPOSITION — fixing what facts are in the pool beats re-scoring the pool — which is exactly the correction thesis of the whole product, showing up inside retrieval itself, the canonical cascade — fully CPU-only, zero neural components in retrieval — reaches 85.39 vs dense vector RAG's 82.27 under identical reranking, a total margin of thirteen points over first-stage dense, significant against every measured alternative, end-to-end latency faster (10.2 vs 14.8ms), half the memory, 461x correction economics.

**CHECK Q6:** A judge says "how do I know you didn't tune to the test set?" — your two-sentence answer?

---

## THE 3-5 MINUTE VIDEO SHAPE (once you pass all six)

1. (30s) The problem: every RAG bot's answers are rotting and the paradigm can't even find which ones — hook them with the 10,000 answers scenario
2. (60s) Why: vectors are meaning soup — meaning yes, receipts no — whiteboard it with the cake analogy if you want
3. (60s) What I built: graph with byte-level receipts on HydraDB, PageRank propagation, correction with exact impact + undo
4. (60s) The proof: benchmarks, the 461x number, frozen artifacts, make eval, negatives published
5. (30s) Close: "the correction layer retrieval was always missing"

Rules: no reading, your own words, screw up and keep going (honesty reads better than polish), show the live correction demo for act 3 if you can — it's the money shot.


---

## ANSWER KEY — check yourself after answering out loud

**A1:** Because meaning can't be computed directly — numbers let the machine compare texts mathematically. Similar meanings become similar numbers, so "search" becomes geometry instead of keyword matching — it finds things with the same meaning even when zero words overlap.

**A2:** ...because the dependency information (which fact lives inside which embedding) was never stored — it was destroyed when text became numbers, and you cannot un-bake a cake.

**A3:** The exact verbatim quote, the exact character offsets (start:end positions in the source), and the source's version id.

**A4:** Because multi-hop questions are literally walks on the graph — the water flowing two edges out (actor→film→director) IS the reasoning, while vectors must hope one chunk accidentally mentions both facts.

**A5:** "...because the dependency structure does not exist in the vector paradigm — it can't be closed at any price, only engineered around in ours."

**A6:** "We never touched the official test split — it's sealed, everything is dev-only. And the margin replicates on a cohort of 2,000 train queries the pipeline never saw during development — you can't overfit data you never saw. Plus every artifact is sha256-pinned: run make eval yourself."
