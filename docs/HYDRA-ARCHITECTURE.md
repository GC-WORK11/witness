# How Witness is built on HydraDB — architecture depth statement

This document maps every subsystem to its actual HydraDB usage, honestly — including
where the boundaries are. Written for hackathon judges evaluating depth of HydraDB integration.

## The storage reality: everything is graph data

Every fact Witness knows is HydraDB graph structure:

- **entities** are nodes (`film:…`, `person:…`, `trial:…` — deterministic ids derived canonically
  from typed names)
- **facts** are directed typed edges (`wrote`, `cast`, `directed`, `requires-completion-of`…) with
  content-addressed assertion ids
- **evidence** is nodes carrying the verbatim quote, character offsets, and the content-addressed
  source version, linked to the assertions they support
- **sources** are versioned nodes — re-ingesting a changed document creates a NEW version node;
  the old version and everything derived from it remains addressable (this is what makes
  registry-diff and correction-propagation possible at all)
- **saved collections** (standing queries) persist as graph-resident records whose evaluation
  reads constraint postings through hydra edge scans

Nothing lives in a sidecar SQL database, a vector index, or flat files. There is no vector
index anywhere in the product path.

## Two-store serverless topology (forced by HydraDB semantics, turned into a feature)

HydraDB restored snapshots are permanently write-fenced. Witness's deployment therefore runs:

- **catalog store** — the bolt endpoint serving the immutable extracted corpus, read-only
- **scratch store** — a writable namespace receiving user ingestions, corrections, harvested
  live documents, and overlay state

Queries evaluate over the UNION of both stores in one pass — the impact endpoint's
effective-corpus alignment (see `witness_engine/api.py`) harvests scratch facts into overlay
evaluation so that prediction and oracle validation score exactly the same corpus. The fencing
constraint that looked like a deployment obstacle is what makes provenance clean: the catalog
is immutable truth, every mutation is scratch-local and auditable.

## Retrieval: graph traversal, not similarity

Query execution is conjunctive/disjunctive constraint evaluation over typed postings read
through HydraDB edge scans (`match_all_edges`), with exclusion handling and proof-path
assembly. Every returned answer carries its full proof: assertion ids, quotes, offsets,
source versions — because the proof IS the graph neighborhood, not a lookup added later.

The benchmark evidence separating graph retrieval from vector retrieval (HotpotQA dev,
5,447 queries, frozen byte-pinned artifacts) is in `benchmark/`. The honest summary:
graph-on beats dense-only (+3.5 nDCG@10) and the graph-armed cascade beats even the
strongest non-graph pipeline from the literature (+2.5/+2.7 beyond dense+cross-encoder,
because the graph pool physically contains gold passages dense retrieval never surfaces —
ceiling decomposition measured and published).

## Correction propagation: the operation vector databases cannot express

`POST /v1/maintenance/impact` — withdraw or correct any assertion/evidence/source:

1. the overlay is compiled to graph operations against the hydra stores
2. affected-set selection runs as dependency analysis over the fact→derivation structure —
   the C++20 native engine's `wn_select_affected` executes inside this path against
   postings materialized from hydra reads
3. affected collections re-derive; the independent rerun-all oracle validates that the
   selective computation is exactly equivalent to revalidating everything
4. undo applies the inverse overlay — byte-exact restoration, verified

Measured cost on the public deployment is environment- and network-dependent rather than a
portable constant. In the reproducible public-internet harness measurement against the Render
deployment on 2026-12-14, one-collection impact averaged 769.7 ms wall time. This measurement
does not establish fixed 5x / 46x / 461x ratios for 100 / 1,000 / 10,000 standing answers,
because the current engine re-verifies every requested collection and no 10,000-standing-answer
Witness measurement exists. Server-side impact timing is lower, but the public wall measurement
is the reproducible outsider number. Arithmetic and raw measurements are in
`benchmark/churn-cost/`. The measured honest limitation (per-collection re-verification scan)
and the reverse-dependency index design that removes it are documented there — we publish the
limitation rather than round it off.

## Where HydraDB ends today (honest boundary)

- the cross-encoder re-ranker in the benchmark cascade is standard published retrieval math
  computed outside the graph; it re-orders candidates, it does not replace graph retrieval.
  CE scores are not yet persisted as edge properties — that integration is designed but not built.
- full-corpus graph construction at the 5.23M-passage scale is beyond ALL published graph-RAG
  evidence (ours included — see `artifacts/` analysis); the validated scale is pool-scoped,
  which is exactly the scale every published result in the literature uses.

## What HydraDB enables that nothing else in the harness does

Content-addressed immutable versions + typed graph structure + traversable provenance is the
exact substrate incremental repair requires. The property is not performance — it is that the
dependency structure EXISTS. A vector index stores no fact/answer dependencies at any scale
or cost; the capability gap is paradigm-level, not engineering-level.
