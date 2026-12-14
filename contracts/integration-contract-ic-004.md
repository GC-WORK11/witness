# Witness integration contract IC-004 delta

Status: issued 2026-12-12 as the binding contract revision for handoff 002 continuation. IC-004 incorporates IC-002 and IC-003 by reference and changes only the items below. If earlier revisions conflict, IC-004 wins. This remains a coordination/design contract, not an implementation or eligibility claim.

## 1. Decisive assertion objects

Every `decisive_assertions` entry, whether inside `Difference.lost` or a top-level `Difference` field, is an object, not a bare ID:

```json
{
  "assertion_id": "relation:73b6f027-example",
  "subject_id": "person:roderick-taylor",
  "predicate": "DIRECTED",
  "object_id": "film:instant-karma-film",
  "status": "retired",
  "revision": 1,
  "invalidated_at": "2026-12-12T16:55:46Z",
  "invalidated_by": "sv:d7193619577f3ae6d696757c",
  "support": [
    {
      "source_id": "gate002-pub-55879",
      "source_version": "sv:f67713fde958a270c8eb16f7",
      "chunk_id": null,
      "start_offset": 67,
      "end_offset": 82,
      "excerpt": "Roderick Taylor"
    }
  ]
}
```

Required fields: `assertion_id`, `subject_id`, `predicate`, `object_id`, `status`, `revision`, `invalidated_at`, and `invalidated_by`. For a current assertion, `invalidated_at` and `invalidated_by` are null. For a retired decisive assertion they must be populated when the engine knows them; absence may not be hidden by omitting the assertion. `support` is required when it is the evidence causing the diff; each entry uses the existing proof-passage fields. Additional implementation-specific assertion metadata belongs in inspector/run records, not public cards.

This resolves C's G1: clients can explain retired versus current evidence without a second privileged read or direct store access.

## 2. Snapshot identity in differences

`previous_snapshot` and `current_snapshot` remain opaque strings to clients, but their format is now defined:

- Published generation: `published:<generation-id>:<snapshot-sha256>`
- Sandbox overlay result: `sandbox:<base-generation-id>:<base-snapshot-sha256>:overlay:<overlay-id>`
- Verified rollback/restored generation: `published:<restored-generation-id>:<snapshot-sha256>:rollback:<rollback-id>`

The snapshot hash is the coordinator-recorded export hash for the verified generation. Namespace names, writer details, orphan storage paths, and internal transaction IDs are not public snapshot identities. Clients must display sandbox snapshot refs as ephemeral.

This resolves C's G2 without exposing storage internals.

## 3. Schema version

Responses and requests using these changes use `schema_version: "ic-004"`. IC-003 fixture input remains readable for migration testing but is not current after adaptation.

PROVE IT.
