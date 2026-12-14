# Witness integration contract IC-006 delta

Status: issued 2026-12-12 as the binding contract revision for handoff 002 continuation. IC-006 incorporates IC-002 through IC-005 by reference and changes only the items below. If earlier revisions conflict, IC-006 wins. This remains a coordination/design contract, not an implementation or eligibility claim.

## 1. Evidence provenance field

Every proof-passage entry and every decisive-assertion `support` entry carries:

```json
{
  "provenance": "catalog"
}
```

Allowed values are `catalog` and `visitor-supplied`. In non-overlay responses the value is normally `catalog`, but the field is still required so clients do not infer provenance from missing rights metadata. In an overlay-applied response, every evidence item derived from visitor replacement text must be `visitor-supplied`, including copies of that evidence in decisive assertions, proof paths, inspector records, and diff support. Client presentation must keep the classes structurally distinct as IC-003 requires.

Visitor-supplied provenance describes input origin only. It is not a truth, license, or reliability claim.

## 2. Timeout semantics

`bounds.timeout_ms` is the engine-side work deadline. If it expires after execution begins, the engine returns `partial` with `coverage.complete: false`, the verified partial matches it can prove, and no invented completions. If execution cannot begin or the request is invalid, the engine returns `failed`. A client transport timeout is separate and must be surfaced as a client-side transport error, never reinterpreted as a successful empty result.

## 3. Error object shape

Every entry in a response `errors` list uses:

```json
{
  "code": "overlay_invalid",
  "message": "replacement text exceeds the overlay size bound",
  "retryable_hint": false
}
```

Required fields are `code`, `message`, and `retryable_hint`. `code` is stable machine-readable snake case; `message` is human-readable but not a contract value; `retryable_hint` only suggests whether retrying the unchanged request may succeed. Additional namespace-specific detail belongs in optional `details` and must not contain secrets, user-state answers, scorer metadata, or hidden labels.

## 4. Strict validation of partial responses

`partial` does not relax proof, attribution, provenance, privacy, or schema validation. Every match included in a partial response must carry the same complete proof path and rights metadata required of a match in a complete response. Rows that cannot satisfy those requirements are omitted and represented through coverage/unresolved/error metadata, not rendered as weakened proof.

## 5. Schema version

Responses and requests using these changes use `schema_version: "ic-006"`. IC-005 fixture input remains readable for migration testing but is not current after adaptation.

PROVE IT.
