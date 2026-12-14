# End-to-end same-LLM predeclaration (blocked, not executed)

Status: **blocked**. No same-LLM provider entitlement is verified, no exact model/version endpoint is pinned, gold-answer custody is not yet integrated, and local neural inference is explicitly off. This file is a predeclaration template only; it does not authorize or evidence a run.

## Required frozen configuration before any run

- provider, endpoint, exact model identifier/version, and entitlement proof under zero incremental cost;
- prompt template version, context serialization, system/user role layout, max output tokens, temperature/top-p/seed, timeout, retry policy;
- one explicit per-document budget applied identically to all 10 ranks in every arm, including ranks 9/10;
- ranking order preservation and a per-query truncation ledger;
- exact text sent to the reader recorded per query;
- gold-answer mapping, normalization, answer equivalence/F1 implementation, and abstention handling fixed before outputs are inspected;
- frozen branch/commit and artifact hashes for every ranking/input;
- raw request/response, refusal, error, latency, cost/unit, and truncation logs preserved;
- no retrieval, prompt, reader, reranker, or decode tuning on dev/test; test sealed.

## Required output separation

Retrieval-only outputs (`ndcg10`, recall, BOTH/support coverage, paired W/L/T) must remain separate from reader-conditioned outputs (answer accuracy/F1, abstention, cost/question, latency/question). A positive retrieval effect is not an end-to-end accuracy claim.

## Optional train-only research direction

Joint path reranking may optimize the top-2 supporting pair using train-only selection: candidate pairs including graph+base, rewards for specific bridge/query facets jointly, redundancy penalties, and a score-matched nongraph pair control. No dev tuning and no test access.
