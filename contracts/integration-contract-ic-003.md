# Witness integration contract IC-003 delta

Status: issued 2026-12-12 as the binding contract revision for handoff 002 continuation. IC-003 incorporates IC-002 by reference and changes only the items below. If IC-002 and IC-003 conflict, IC-003 wins. This remains a coordination/design contract, not an implementation or eligibility claim.

## 1. Public correction sandbox

`POST /v1/query` and `POST /v1/query/diff` accept an optional `overlay` object only when `mode` is `sandbox`:

```json
{
  "overlay": {
    "overlay_id": "client-generated-id",
    "replace_sources": [
      {
        "source_id": "quest:tmp/documents.jsonl:123",
        "normalized_text": "visitor supplied replacement text",
        "provenance": "visitor-supplied"
      }
    ]
  }
}
```

Rules:

1. Overlay evaluation is ephemeral and request-scoped. It never mutates the published catalog, benchmark corpus, scorer inputs, run manifests, or another visitor's state.
2. The engine may implement overlay evaluation through an isolated temporary namespace, a dependency-aware simulation, or another mechanism, but the observable result must match the declared replace-source oracle within the overlay scope.
3. Responses must include `overlay_applied: true`, the overlay ID, and provenance labels on visitor-supplied evidence. Persisted catalog evidence and visitor-supplied evidence must be visually and structurally distinct.
4. Overlay source text is size-bounded, redaction-screened, never queued for training or benchmark inference, and never written to durable catalog storage. Rejected input returns `failed` with a machine-readable `overlay_invalid` error rather than silent fallback.
5. Administrative mutation remains prohibited for strangers. The overlay is not an administrative mutation and does not advance any generation or snapshot pointer.

This resolves the F1 contradiction without weakening mutation isolation.

## 2. Difference loss kinds

`Difference.lost` is a list of objects, not bare IDs:

```json
{
  "entity_id": "film:true-romance",
  "kind": "lost_support",
  "decisive_assertions": ["assertion-id"],
  "reason": "last qualifying path lost support"
}
```

Required kinds:

- `lost_support`: the entity previously matched but its qualifying support is no longer current or sufficient.
- `ruled_out`: the entity is excluded by explicit contrary evidence or by an explicitly documented exhaustive scope.

Silence never creates `ruled_out`. If exclusion cannot be proven, the entity belongs in `unresolved`, not `lost`.

## 3. Ambiguity item shape

Every item in `ambiguity` uses:

```json
{
  "clause_id": "c1",
  "kind": "edition|scope|relation|missing_fact|other",
  "question": "Which Titanic do you mean?",
  "choices": [
    {
      "choice_id": "titanic-1953",
      "label": "Titanic (1953)",
      "entity_id": "film:titanic-1953",
      "disambiguating_facts": ["directed by Jean Negulesco"],
      "consequence": {"set_seed": "film:titanic-1953"}
    }
  ],
  "allows_uncertain": true
}
```

`consequence` is machine-readable enough for the client to continue without inventing semantics. The exact operation vocabulary is part of the namespace registry. A response with status `clarify` must contain at least one such item.

## 4. Timing shape

`timing` gains `parse_ms`:

```json
{
  "total_ms": 0,
  "parse_ms": null,
  "retrieval_ms": 0,
  "graph_ms": 0,
  "reader_ms": null
}
```

`parse_ms` is null for fully structured input. Natural-language scored runs must include parsing in total latency and report it separately. Reader time remains null for structured-only public paths.

## 5. Namespaced display metadata

`Match` gains optional `display_meta`, an object whose keys are versioned by namespace. Values must be derivable from assertions or proof paths; they are presentation conveniences, not new evidence.

Initial keys:

Film namespace: `title`, `year`, `roles`, `editions`, `catalog_coverage_note`.

Trial namespace: `nct_id`, `last_update_posted`, `overall_status`, `site_identity`, `parent_nct`, `completion_clause`, `discrepancy_flags`.

Clients must still expose underlying passages. A display field that cannot be supported is omitted or marked unknown, never invented.

## 6. Evaluation replay rows and random/loss draws

Public replay does not use a seeded server endpoint. The client performs seeded local draws over a public comparison artifact.

New read-only replay contract:

`GET /v1/evaluations/{comparison_id}/rows`

Rows contain only: `row_key`, `natural_query`, `arm_predictions` by system ID, `outcome` (`win`, `loss`, `tie`, `error`), `pool_tags`, and links to public proof/run records. They must not contain gold answer lists, logical templates, answer cardinality, scorer-only fields, or hidden metadata. Outcome is an evaluation artifact derived after scoring; it is never an inference input.

The client must display the seed, denominator, loss-pool size, comparison ID, run IDs, and replay label. An empty loss pool displays zero and may offer ties. This satisfies random test and show-a-loss modes without weakening split custody.

## 7. Response-level coverage

`/v1/query` and `/v1/query/diff` responses gain optional response-level `coverage`, mandatory for `empty` and `partial`:

```json
{
  "coverage": {
    "examined": 459,
    "total": 325505,
    "units": "documents",
    "complete": false,
    "unverified_conditions": ["co-production exclusion unresolved"]
  }
}
```

`total` is the declared search scope, not implied corpus-wide proof when the query executor narrowed the scope. Incomplete traversal or indexing sets `complete: false`.

## 8. First Call privacy invariant

Server query schemas must not contain user-state answers or patient/medical state. In particular, no field may encode prior participation answers, health details, symptoms, demographics beyond the public benchmark topic text, or a person's Yes/No/Not sure response.

For First Call, the server returns anonymous registry evidence, conditional branches, and proof paths. The client evaluates answer-dependent visibility and diffs locally in the browser. Any future exception requires a new contract revision and explicit privacy review. Public benchmark topics may be processed as benchmark inputs because they are fictional public task data.

## 9. Schema version

Responses and requests using these changes use `schema_version: "ic-003"`. `ic-002` clients remain readable for existing fixture review but must not be treated as current after IC-003 adaptation.

PROVE IT.
