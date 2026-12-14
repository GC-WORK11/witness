# Witness integration contract IC-002

Status: issued for preflight and design coordination on 2026-12-12. This supersedes the v2.1 pack's hypothetical staffing and hardware assignments. It does not claim event eligibility, benchmark victory, public availability, or commercial demand. Open-source note: this is a historical coordination contract retained for provenance; lane references describe the original build process, not current runtime requirements.

## Binding constraints

1. HydraDB is the graph database. SelfGraph turns source text into the graph. Every displayed result must expose the relationships and source passages that qualify it.
2. Official benchmark custody stays with evaluation. Inference inputs never include gold labels, logical templates, answer cardinality, domain labels, scorer-only fields, or benchmark metadata beyond the natural query and permitted corpus text.
3. The primary comparison is W versus tuned dense V on the official QUEST test split, same documents, same answer model, same evidence and output budgets. BM25, iterative hybrid rerank, traversal-off, and same-facts SQL controls are required. Losses are published.
4. Zero incremental spend, no local neural inference, no paid burst, no metered overage, no extra sessions or agents. Structured public use must work when every neural endpoint is disabled.
5. No staged behavior, fabricated data, hidden fallback, silent model swap, invented users, invented buyer proof, or fake public URL.
6. Recut leads the industry claim for viewers and programming editors. First Call is a separate transfer product for families asking trial sites better questions; it gives dated registry evidence and uncertainty, never clinical verdicts, and never asks for patient data.
7. Event window from the public listing is 2026-12-13 09:00 IST through 2026-12-15 09:00 IST. Pre-event work is limited to coordination, source verification, capacity, rules, design, dependency smoke tests, and benchmark preflight, and must be disclosed honestly. Competition implementation starts only after permitted build timing is verified.

## Ownership and isolation

| Lane | Owner | Write scope | Required evidence |
|---|---|---|---|
| A+D | This session | Engine, ingestion, HydraDB queries, provenance, update/repair, contracts, integration, release evidence, research refresh, coordination | Real source-to-path fixtures, revision manifests, command output, failed cases, update oracles |
| B | Historical evaluation lane | Evaluation, split custody, retrieval controls, scorer, uncertainty, cost/latency ledger, reproducibility | Frozen manifest, paired runs, losses, scorer checks, capacity forecast, clean-rerun instructions |
| C | Historical application lane | Recut, First Call, mobile UX, usability, buyer evidence, shared API client | Explicit states, unseen-input flows, source inspection, before/after diffs, documented alternatives and buyer gaps |

No lane creates another session or agent. No lane writes upstream. The coordinator pulls child artifacts through session tools. Shared revisions move as local git revisions plus uploaded attachments until an authorized shared repository exists.

## Fixed dependency pins for preflight

| Component | Pin | Verification |
|---|---|---|
| Planning pack | SHA-256 `0186e04a233c5feafb9b235ced2d7b87ac7db3bf4e8143986cec2dc4392aecf5` | Matched downloaded v2.1 zip |
| HydraDB server image | `ghcr.io/hydra-db/hydradb:0.5.0` digest `sha256:6edb164cfe06015443bbc67003c68ee5e04e42b2d4f088779867ff1654b9bc0b` | Pulled locally; local preflight node reached READY |
| HydraDB source audit commit | `0deffbc91d262b34048e55af75ed08c80fab4449` | `git ls-remote`/clone audit only |
| SelfGraph source pin | `935488f9bc9a1b4a50607c0c171e27c86206b22a` | Installed as `selfgraph==0.3.1.dev0` in Python 3.11 venv |
| Python | 3.11.18 | `python3.11` on the original build machine |
| Node | 24.22.2 | `node` on the original build machine |

Any change to these pins requires a new contract revision and a compatibility note to B and C.

## Canonical data model

All API objects use JSON. IDs are stable strings. Times are UTC ISO 8601. Missing or contradictory evidence is explicit, never silently treated as false.

### Source

Required fields: `corpus`, `record_ordinal`, `source_id`, `version_hash`, `origin` (URL or archive member), `title`, `normalized_text`, `retrieved_at`, optional `effective_at`, `use_rights`, `raw_locator`.

Invariant: title alone never identifies a document. Character offsets are half-open offsets into normalized Unicode text after BOM removal and LF normalization. Raw text is preserved or reconstructible.

### Assertion

Required fields: `assertion_id`, `subject_id`, `predicate`, `object` (`entity_id` or typed value), `scope`, `polarity`, `source_id`, `source_version`, `chunk_id` when available, `start_offset`, `end_offset`, `excerpt`, `extractor_version`, `status`, `created_at`, optional `event_time`.

Invariant: one assertion may have multiple support records. A wrong citation fails the affected result. Silence on a scoped exclusion is `unknown`, not evidence of absence.

### QueryPlan

Required fields: `schema_version`, `raw_input`, `seed_resolution`, `clauses`, `time_policy`, `snapshot_id`, `bounds`, `ambiguity`, `request_id`, `mode` (`live`, `replay`, `benchmark`, or `sandbox`).

Clause shape: `{ "clause_id", "seed", "role", "operator": "and|or|not", "scope", "required": true|false }`.

Invariant: sandbox edits never mutate benchmark data or official comparison state. Repeated request IDs are idempotent.

### Match

Required fields: `entity_id`, `display`, `status` (`matched`, `partial`, `unknown`, `failed`), `clauses`, `proof_paths`, `unresolved`, `conflicts`, `coverage`, `reasons`.

Each proof path contains ordered steps: `{ "assertion_id", "subject_id", "predicate", "object_id", "source_id", "source_version", "chunk_id", "start_offset", "end_offset", "excerpt" }`.

Invariant: unresolved clauses are never promoted to verified matches. A path is evidence for a structured match, not an explanation of neural tokens.

### Difference

Required fields: `previous_plan`, `current_plan`, `previous_snapshot`, `current_snapshot`, `added`, `lost`, `retained`, `unresolved`, `decisive_assertions`, `surviving_paths`, `complete`.

Invariant: changing one role or requirement must report which results enter, leave, survive, or remain unresolved. Incomplete traversals are marked partial and cannot fabricate exact diffs.

### Run

Required fields: `run_id`, `system_id`, `data_fingerprint`, `model_fingerprint`, `query_plan`, `retrieved_ids`, `reader_input_hash`, `predictions`, `warnings`, `errors`, `retries`, `timing`, `resource_ledger`, `created_at`.

Invariant: gold joins happen only in scoring. Every metric traces to one raw row.

## Service API v1

These are contract shapes, not claims that implementation exists yet.

### `POST /v1/query`

Request:

```json
{
  "schema_version": "ic-002",
  "request_id": "uuid-or-client-key",
  "namespace": "film|trial|benchmark",
  "mode": "live",
  "raw_input": "optional user text",
  "seeds": [{"label": "Pulp Fiction", "kind": "film", "role": "directed_by"}],
  "clauses": [{"seed": "Pulp Fiction", "role": "directed_by", "operator": "and"}],
  "bounds": {"max_results": 32, "max_hops": 2, "timeout_ms": 5000},
  "snapshot_id": null
}
```

Response:

```json
{
  "schema_version": "ic-002",
  "request_id": "same",
  "status": "ok|partial|clarify|empty|failed",
  "snapshot_id": "generation-id",
  "plan": {},
  "matches": [],
  "ambiguity": [],
  "warnings": [],
  "errors": [],
  "timing": {"total_ms": 0, "graph_ms": 0, "retrieval_ms": 0},
  "run_id": "run-id"
}
```

### `POST /v1/query/diff`

Request carries `base` and `changed` query objects using the same shape as `/v1/query`. Response returns both result sets plus the canonical `Difference` object and a user-readable `change_summary` derived only from machine-readable fields.

### `GET /v1/sources/{source_id}/versions/{source_version}/passage?start=0&end=120`

Returns the exact normalized passage, raw locator, offsets, source title, corpus, retrieval time, effective time when known, and rights/attribution metadata. Unknown or unavailable original source returns `partial` with the stored locator and never a fabricated link.

### `GET /v1/runs/{run_id}`

Returns the run record needed for audit. Public routes omit private prompts, credentials, scorer labels, and benchmark gold joins.

### Mutations

Ingestion, source replacement, deletion, generation publication, rollback, and benchmark freezing are administrative operations outside the public app API. They require the coordinator's writer lane and are never exposed to strangers.

## HydraDB/SelfGraph implementation rules

1. SelfGraph's HydraDB encoding uses a physical `RELATES` edge with `r.etype` for the logical predicate. Queries must not assume raw relationship types such as `DIRECTED`.
2. Explicit extraction evidence must include `source_id`, quote, and half-open offsets. A custom extractor receives the whole document; without explicit evidence SelfGraph records source-level evidence with null quote and offsets. The preflight proved both states.
3. Use `replace_source=True` when a source is replaced. Plain reinsertion can leave stale facts current.
4. HydraDB writes are auto-commit at the store layer. A failed batch can leave partial writes. Publication requires an isolated staging generation, verification, a controlled writer, and an atomic publication pointer at the application level. A failed update never advances the published generation.
5. Readers pin one completed generation/snapshot. Truncated, timed-out, or partial traversal returns `partial` or `failed` and zero invented matches.
6. Every update oracle compares current membership and support against a clean rebuild over surviving source text, normalizing generated transaction IDs but preserving source identity.
7. Raw Cypher is audit/admin only. Typed service operations are the normal path.

## Required first proof chain

Before scaling, the engine must pass this chain on both film and trial-shaped fixtures:

`source text -> SelfGraph insert.text -> typed assertion -> HydraDB traversal -> exact cited passage -> one changed condition -> correct added/lost/retained diff -> alternate surviving support`.

Synthetic fixtures may prove mechanics. Public demos and benchmark claims require real corpus documents. The official evaluation uses only the declared corpus and official split.

## Current preflight facts already observed

These are evidence, not final product claims:

- QUEST small-file SHA-256 values and line counts match the pack: train 1,307; augmented train 6,307; validation 323; test 1,727.
- QUEST `documents.zip` SHA-256 is `e9f14fdf9398a0270468c0b8761c0a56a05ccde639c685c2c39e2a3e5ffb910f` after full download.
- Public event page embeds start `2026-12-13T09:00:00.000+05:30` and end `2026-12-15T09:00:00.000+05:30` and describes the broad HydraDB/SelfGraph/vector-RAG challenge. Detailed submission rules remain unverified until opening.
- A Python 3.11 environment installed the pinned SelfGraph commit successfully.
- A local HydraDB 0.5.0 Docker node started and accepted real writes.
- Synthetic preflight in namespace `preflight3` inserted film-credit text through a deterministic custom SelfGraph extractor, traversed `RELATES`/`etype` edges in HydraDB, returned Cedar Moon for director+actor and Cedar Moon plus Delta Light for writer+actor, and stored quote/offset evidence.
- Repair preflight replaced source `candidate-c2`, then `candidate-c1`; Cedar Moon survived while one independent source remained, disappeared after final support retired, and returned after restoration. Relation history retained invalidated revision 1 and current revision 2.
- First preflight failure: an early extractor omitted the standalone `wrote` relation from Delta Light. This is preserved as a failed case, not hidden.
- Compatibility finding: `MATCH (e:Evidence) ... RETURN count(e)` failed on HydraDB with an OpenCypher support error. Avoid unsupported aggregate forms until verified.
- Packaging limitation: custom extractor changes are invisible to SelfGraph's extraction fingerprint unless forced or versioned externally. Witness must version its extractors explicitly.

## Immediate interfaces expected from lanes

### From B

- Data access manifest with hashes, split sizes, licenses/terms, exact scorer invocation, and leakage boundary.
- Equal-budget baseline plan and validation-tuning record.
- Capacity forecast for all arms and clean rerun under zero incremental spend.
- First traversal-win and rival-win development cases with row-level evidence.

### From C

- Mobile-first flow inventory for Recut and First Call, including empty, error, unavailable-source, conflict, no-match, offline, retry, reduced-motion, keyboard, and screen-reader states.
- API consumer requirements mapped to the objects above.
- Public evidence log for buyer pain, alternatives, and willingness-to-pay gaps, separating facts from hypotheses.

### From A+D

- `make doctor` and versioned dependency manifest.
- Real adapter fixtures, repair oracle, publication/rollback tests, and integration revisions.
- Coordinator evidence pack and honest pre-event contribution log.

## Change control

Any response-field change requires a new schema revision and both app fixtures rechecked. Any model, parser, extraction, retrieval, evidence serialization, retry, hardware, or comparator change invalidates a frozen scored comparison unless quarantined and rerun under one frozen configuration. A newer timestamp alone cannot override a binding rule or frozen manifest.

PROVE IT.
