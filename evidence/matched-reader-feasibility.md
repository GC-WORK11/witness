# Matched-reader protocol feasibility (research only, zero inference, zero spend) — 2026-12-13

## Protocol under evaluation
Same approved hosted LLM reader, fixed prompts/context/token budget/settings, identical corpus
and queries over three arms: strong vector RAG vs witness-graph retrieval vs hybrid.

## Documented free-tier capacity (sources cited, retrieved 2026-12-13)

**Google Gemini API free tier**: gemini-2.0-flash cut from 1,500 to **200 requests/day** in July 2025
(ai.google.dev rate-limit table as reported by aichangewatch.com 2025-07-02 and Google AI forum).
Also: free-tier outputs are used to improve Google products — a rights consideration for benchmark data.

**Groq free tier** (console.groq.com/docs/rate-limits, current): retired most Llama/Qwen models in 2026;
remaining text models openai/gpt-oss-20b, gpt-oss-120b, qwen/qwen3.8-27b at 30 RPM / **1,000 RPD each**,
but with binding **token-per-day caps** (gpt-oss: 200k TPD). At ~2,000 tokens per reader call
(fixed-budget prompt + completion), 200k TPD = ~100 calls/day, not 1,000.

**Cloudflare Workers AI free tier**: 10,000 neurons/day. A single mid-size model call with a 2k-token
context costs hundreds of neurons; realistic ceiling tens of calls/day.

## Feasibility arithmetic
- full dev (5,447 queries x 3 arms = 16,341 reader calls): 163 days at Groq's realistic ~100 calls/day;
  81 days at Gemini's 200 RPD. Infeasible.
- reduced 300-query slice x 3 arms = 900 calls: ~9 days (Groq TPD-bound), ~4.5 days (Gemini).
  Still infeasible inside the event window (deadline 2026-12-15 09:00 IST).
- smallest meaningful slice (50 queries x 3 arms = 150 calls): ~1.5 days Groq — technically fits,
  but 50 queries is too small for a statistically meaningful paired comparison (the v6 paired
  bootstrap CIs at n=5,447 are ±0.001 nDCG; at n=50 the reader-noise floor swamps any retrieval effect).

## Reproducibility assessment
Weak even if capacity existed: free tiers change quotas and retire models on weeks timescales
(Groq retired Llama 3.1/3.3/Scout/Kimi in 2026; Gemini halved then re-cut RPD). A benchmark pinned
to a free tier is not reproducible rerun-feasible over any meaningful horizon.

## Verdict
BLOCKED AS UNVERIFIED per chain instruction: no documented free capacity exists that makes a
matched-reader evaluation feasible at meaningful scale within the window, and free-tier churn
fails the reproducible-rerun requirement independently. No inference was run; no spend occurred.
