# Govinda's from-scratch curriculum — scratch to frontier internals in one night
*Goal: record a 3-5 minute video explaining what you built, from zero knowledge to frontier internals, in YOUR OWN WORDS. Read each lesson, answer the check question out loud. If you can answer all six, you can record. This version deliberately avoids overclaims: judges can probe every sentence.*

---

## LESSON 1 — What is vector RAG (the thing everyone uses today)

Computers do not understand meaning directly; they operate on numbers. Modern retrieval converts text into lists of numbers — **embeddings** — using a neural network trained so that texts with similar meaning get similar numbers.

**Vector RAG** is three steps:
1. Split documents into passages, embed each passage, and store the vectors in a vector index.
2. Embed the question and find nearby passage vectors, usually by dot product or cosine similarity.
3. Put those passages into an LLM prompt and generate an answer.

RAG means Retrieval-Augmented Generation: search first, then answer.

**CHECK Q1:** Why do companies use embeddings instead of only matching exact words?

---

## LESSON 2 — The maintenance flaw: retrieval scores are not dependency structure

An embedding is useful for similarity, but it does not by itself record which extracted fact came from which exact source span, or which saved answers depended on that fact. If a document changes — a price, policy, credit, or drug requirement — a plain vector system has no general dependency graph saying which previously generated answers are now affected.

The fallback is broad re-validation: re-retrieve or regenerate answers without knowing which ones matter. In this project's HotpotQA-scale arithmetic estimate, exact dense retrieval over 5.23 million passages was batch-amortized at about 35.5 ms/query on the measured CPU cohort, so 10,000 answer revalidations correspond to about 355 seconds of retrieval-only arithmetic — before answer regeneration and before index/system overhead. That is an arithmetic estimate, not a universal lower bound.

**CHECK Q2:** What information is missing when a vector system cannot tell which saved answers a source change affects?

---

## LESSON 3 — What Witness does differently: graph structure plus receipts

Witness extracts structure: entities and relations such as “X directed Y” or “drug A requires treatment B.” For **extracted assertion evidence**, the system stores a receipt: the verbatim quote, Python character offsets into the source text, and source version. That makes the evidence inspectable rather than forcing a user to trust a similarity score.

Important precision: visitor-supplied scratch facts are labeled separately and may not have quote/offset receipts. The strong claim is about extracted assertion evidence, not literally every object or edge in the system.

**HydraDB** is the graph database layer used for the product path. Witness uses graph structure so maintenance can ask: which assertions, evidence, and saved answers are connected to the thing that changed?

**CHECK Q3:** What three receipt fields does extracted assertion evidence carry?

---

## LESSON 4 — How graph retrieval works: seeds, propagation, and pool composition

For multi-hop questions, Witness can use graph structure to connect concepts instead of hoping one text chunk contains the whole chain. Controlled experiments tested personalized PageRank-style propagation seeded from lexical or neural entity matches, and a separate coverage-insertion mechanism that adds missing bridge passages into the candidate pool.

The honest current interpretation is important:

- coverage insertion is supported as sparse missing-bridge repair;
- PPR necessity is **not** established — a trivial lexical-overlap channel substituted at the same alpha beats the PPR synthesis first stage under matched exposure;
- the controlled depth-1000 pools inherit dense+BM25 exposure, so these experiments do not demonstrate standalone dense-free retrieval;
- lexical extraction uses spaCy trained pipeline components, union seeding can use neural embeddings, and the cross-encoder is neural/GPU-measured. Do not say “zero neural.”

**CHECK Q4:** Why is “the graph mechanism is proven” too strong, even though insertion is supported?

---

## LESSON 5 — Correction: exact dependent-impact instead of blind recomputation

When a fact is challenged, Witness uses dependency structure to compute which saved answers depended on it: what is lost, what survives, what newly qualifies, and which proof paths changed. It validates affected answers against an oracle rerun rather than merely asserting success, and undo restores the baseline.

In the live public demo, the correction path is an **ephemeral overlay evaluation**, not persistent catalog mutation. One public-internet measurement of one-collection impact averaged about 770 ms wall time. That is not a universal milliseconds claim, and no fixed 46x/461x correction-cost ratio is currently established. The category point is still strong: a plain vector index does not represent this dependency structure.

**CHECK Q5:** Why is it honest to claim a structural capability difference but dishonest to claim a universal 461x cost ratio?

---

## LESSON 6 — The proof discipline: what reproduces, what does not

- **Public benchmarks:** HotpotQA dev and MuSiQue-Ans, with official test splits sealed.
- **Frozen artifacts:** core ranking artifacts are hash-pinned. `make eval` recomputes the frozen core HotpotQA/MuSiQue metrics and verifies CE/train custody in the remediation state; it does not recompute every scaling, ingestion-cost, latency-memory, lexical/union-PPR, insertion-cost, or CE-regeneration claim.
- **Headline retrieval result:** on HotpotQA dev, lexsynth+CE scores about 85.39 nDCG@10 versus 82.27 for dense retrieval plus the same neural cross-encoder — about +3.1 nDCG, statistically significant under clustered bootstrap. This is strong artifact-backed evidence within dense-exposed controlled pools.
- **Negative result:** on untouched MuSiQue, graph transfer does not beat the strongest hybrid; graph+CE is slightly below it. That negative is published.
- **Compliance honesty:** the benchmark evidence is retrieval-level. There is no end-to-end same-LLM answer-accuracy comparison, so do not claim that requirement is literally satisfied.
- **Generalization discipline:** a 2,000-query train cohort was measured after pipeline freeze, but the correct claim is not “the margin is at least as large” as a statistical fact; clustered uncertainty intervals for cohort differences include zero.
- **Custody honesty:** scaling, lexical/union-PPR, latency-memory, ingestion-cost, and some comparator artifacts still require public custody repair before being cited as independently reproduced evidence.

**CHECK Q6:** If a judge asks “how do I know you didn't tune to the test set?” — what is your two-sentence answer?

---

## THE 3-5 MINUTE VIDEO SHAPE (once you pass all six)

1. **(30s) Problem:** RAG answers go stale when sources change, and a plain vector system does not know which prior answers depended on the changed facts.
2. **(60s) Why:** embeddings are useful for similarity but are not dependency structure; broad revalidation is expensive and blind.
3. **(60s) Product:** Witness stores graph structure plus character-offset source receipts for extracted evidence, then shows exact dependent-impact and undo in the live demo.
4. **(60s) Evidence:** HotpotQA frozen metrics reproduce; lexsynth+CE beats dense+CE by about three nDCG points; MuSiQue negative is published; insertion is validated but PPR necessity remains unproven.
5. **(30s) Close:** “Witness is a correction layer for retrieval: not magic, not universally cheaper, but a structural capability vector retrieval does not have by itself.”

Rules: use your own words; do not read; if you make a mistake, correct it on camera. Show the live correction demo for act 3 if possible — but say explicitly that the public demo is ephemeral overlay evaluation, not persistent catalog mutation.

## Never say in the video

- “over 13 points” as the headline comparator
- “reproducible by anyone with a single command” without scoping to frozen core metrics
- “zero neural,” “CPU-only cascade,” or “dense-free”
- “every claim is proven”
- “byte-exact offsets” or “exact bytes”
- “every fact/edge carries a receipt”
- fixed “46x–461x” ratios or universal “milliseconds” correction cost
- “significant against every control”

---

## ANSWER KEY — safe self-check answers

**A1:** Embeddings turn text into numbers so a machine can compare semantic similarity geometrically, including when exact words do not overlap.

**A2:** Similarity scores do not record which extracted fact came from which exact source span or which saved answers depended on that fact; that dependency information is not inherent in the vector representation.

**A3:** For extracted assertion evidence: the verbatim quote, Python character offsets into the source text, and the source version. Visitor-supplied scratch facts are labeled separately and may not have those receipts.

**A4:** The graph can explicitly connect entities and relations, so multi-hop evidence can be assembled through typed links rather than hoping one retrieved chunk accidentally contains the whole chain. But current evidence does not prove PPR necessity; insertion is the supported mechanism.

**A5:** A fixed 46x/461x ratio is dishonest because no portable ratio or 10k-standing-answer Witness measurement exists. The structural capability difference is real, but cost depends on collection size, deployment, baseline implementation, and what work is counted.

**A6:** “The official test split was never touched; reported benchmark work is dev/train-only. Frozen core artifacts are hash-pinned and the frozen core metrics can be recomputed, but not every newer experimental claim yet — scaling, ingestion-cost, latency-memory, and some comparator custody are still marked repair-pending.”
