# Witness graph+PPR vs vector RAG: top-10 real-world use-case replacement analysis

Brutal-honesty grading. Evidence: industry surveys (Amplify 2025: 70% of AI engineers use RAG, 65% dedicated vector DB; DoK 2025: 80% using/planning vector DBs), TechTarget top-10 vector DB use cases (May 2026), MarketsandMarkets vector DB market report (Dec 2025), Microsoft GraphRAG production guidance (2024-2026), Han et al. 2025 systematic evaluation, Xiang et al. 2025 GraphRAG-Bench, plus our own measured evidence.

## Key published evidence used throughout

- Han et al. 2025 (Llama-3.1-70B, same models both sides): NQ single-hop F1 — vector RAG **68.18** vs GraphRAG 65.44 (**vector RAG WINS plain lookups**); HotpotQA multi-hop F1 63.88 vs 64.60 (+0.7 marginal); MultiHop-RAG accuracy 65.77 vs 71.17 (+5.4 graph); **combined retrieval best overall 77.62**.
- Xiang et al. 2025 GraphRAG-Bench: complex reasoning HippoRAG2 53.38 vs RAG+rerank 36.08 (+17.3 graph); on fact retrieval vector RAG + reranker **matches the best graph method** and beats Microsoft GraphRAG.
- Query token cost per question (GraphRAG-Bench): vector RAG 879, HippoRAG2 1008, RAPTOR 3441, Fast-GraphRAG 4204, HippoRAG 7208, LightRAG 100832.
- Indexing cost: full GraphRAG runs an LLM over every chunk; independent measurement indexed a 56k-token book at 591k-654k LLM tokens (~10x corpus size), vs dense embedding = one forward pass per chunk, no LLM.
- Microsoft production guidance: keep vector RAG as default, treat GraphRAG as opt-in for relationship-heavy multi-hop queries only.
- Our measured (frozen HotpotQA pools, this project): graph memory 0.49x dense; query-prep inversion — spaCy NP parse ~8ms CPU cheaper than neural query encoding ~14.5ms CPU; published graph-RAG validated only at 6-12k passages vs dense ANN mature at 100M-1B+ scale.

## The 10 use cases

| # | Use case | Verdict | One-line evidence |
|---|---|---|---|
| 1 | Enterprise document Q&A / knowledge assistants | **PARITY-WIN (conditional)** | Multi-hop doc questions favor graph (+5.4 acc MultiHop-RAG, Han 2025) and our CE-cascade graph margin +1.28 nDCG is real; but single-hop lookups dominate production traffic and favor vector (68.18 vs 65.44 NQ F1) — win only in relationship-heavy doc sets, hence conditional |
| 2 | Customer support copilots / ticket retrieval | **PARITY** | Mostly single-hop factual lookups ("what's the limit for Z") where vector RAG wins per Han 2025 and Microsoft's own guidance; graph adds nothing for FAQ-shaped retrieval but correction-economics (incremental repair) is structurally valuable when knowledge bases update daily — unproven at production scale |
| 3 | Legal discovery / case-law research | **WIN (narrow)** | Multi-hop entity-chain reasoning over precedents is graph's strongest published fit (complex reasoning +17.3 HippoRAG2 vs RAG+rerank); citation chains are literal graphs; narrow because no published legal-domain benchmark validation exists |
| 4 | Medical/clinical literature Q&A | **PARITY** | GraphRAG-Bench medical corpus: graph leads reasoning but not fact retrieval; clinical queries are mixed-shape; multimodal blindness (imaging) caps the ceiling — the text-only slice is winnable, the modality mix is not |
| 5 | Medical imaging diagnostics | **LOSS** | Pure multimodal embedding similarity (MRI/X-ray vectors); NP graphs have no pixels — structurally impossible, not merely hard |
| 6 | Code search / coding-agent context | **LOSS today, UNKNOWN long-term** | GitHub Copilot's production direction is dense code embeddings (+37.6% retrieval quality, 8x smaller index, 2025); lexical seeding is strong on code (exact identifiers) but semantic fuzzy matching ("where is auth handled") is embedding home turf; a code-specific entity graph (calls/imports) is a different product than ours — unvalidated |
| 7 | E-commerce product search & recommendations | **LOSS** | Behavioral/visual vectors, multimodal (photo-to-product crossmodal search is a shipped AWS/Pinecone use case); no text-passage corpus to graph over; scale 100M+ items far beyond validated graph scale |
| 8 | Fraud detection / transaction anomaly | **LOSS** | Non-text numeric/relational vectors; not a retrieval-over-passages problem at all — out of scope structurally |
| 9 | Media recommendations (streaming) | **LOSS** | Behavioral embedding matching with temporal dynamics; no passages, no entities — structurally out of scope |
| 10 | Biometrics / face / fingerprint | **LOSS** | Continuous biometric vectors; graph paradigm inapplicable — no text, no entities |

## Cross-cutting honest weaknesses (apply to every row above)

1. **Scale ceiling**: every published graph-RAG validation is 6-12k passages; production vector RAG runs at 100M-1B+ with mature ANN (HNSW/Pinecone/Vespa). Full-corpus graph needs ~15M nodes/100-200M edges/40-80GB with no published validation of the required approximations. 500-900x validation gap — the single largest credibility risk.
2. **Ingestion cost inversion (nuanced)**: LLM-extraction graph builds cost ~10x corpus size in LLM tokens vs one embedding forward pass — BUT our lexical-NP variant needs no LLM and no GPU (spaCy 0.75ms/passage CPU vs ~10-30ms/passage CPU neural embedding). Our cost story is actually GOOD vs neural embedding on CPU, bad vs GPU embedding farms, catastrophic only if we adopt LLM OpenIE.
3. **Multimodal blindness**: text-only. Image/audio/video retrieval is a structural LOSS — embeddings carry crossmodal meaning in one space; graphs of noun phrases never will.
4. **Semantic fuzzy matching weakness**: our measured evidence — embedding-seeded graph retrieval (0.7286) beat dense-only (0.7233) but lost to lexical seeding (0.7464) with a weak 33M embedder; however, true paraphrase/synonymy recall ("splurged on" ≈ "bought") is dense embeddings' core strength and our lexical seeding cannot capture it. In production with typos, paraphrases and multilingual queries this is a real gap.
5. **ANN maturity gap**: vector DBs are shipped, managed, battle-tested infrastructure (65% adoption, $2.65B market 2025); graph+PPR is a research artifact with zero managed-service ecosystem.

## Bottom line

Witness does NOT replace vector RAG. Honest positioning: **3 WIN-or-WIN-conditional use cases out of 10** (enterprise multi-hop doc Q&A, legal, narrow medical literature) — all text-only, relationship-heavy, moderate-scale. 6 structural LOSSes where vector embeddings are the only possible paradigm. The defensible claim is complementarity (combined retrieval is best overall in the strongest independent study, 77.62 vs 65.77) plus correction-economics — not replacement.

Sources: amplifypartners.com 2025 AI Engineering Report; dok.community 2025 report; techtarget.com top-10 vector DB use cases (2026); marketsandmarkets.com vector DB market 2025; microsoft.com/research GraphRAG blogs + medium.data-science-at-microsoft "lessons from the trenches" (2026); Han et al. 2025 RAG vs GraphRAG systematic evaluation; Xiang et al. 2025 GraphRAG-Bench arxiv 2506.02404; bardak.ai evidence synthesis (2026); github.blog Copilot embedding model (Sept 2025); aws.amazon.com Nova multimodal embeddings (2026).
