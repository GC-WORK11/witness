# Witness integration contract IC-005 delta

Status: issued 2026-12-12 as the binding contract revision for handoff 002 continuation. IC-005 incorporates IC-002, IC-003, and IC-004 by reference and changes only the items below. If earlier revisions conflict, IC-005 wins. This remains a coordination/design contract, not an implementation or eligibility claim.

## 1. Frozen rights object

Every `GET /v1/sources/{source_id}/versions/{source_version}/passage` response includes a top-level `rights` object:

```json
{
  "license": "CC BY-SA 4.0",
  "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
  "attribution_title": "True Romance",
  "attribution_url": "https://en.wikipedia.org/wiki/True_Romance",
  "attribution_required": true,
  "modified": true,
  "modification_note": "excerpted and lightly normalized from the source article"
}
```

Required fields are `license`, `license_url`, `attribution_title`, `attribution_url`, `attribution_required`, `modified`, and `modification_note`. Values must come from the source manifest or an explicit source-family policy; they are never invented. If an original attribution URL cannot be verified, `attribution_url` is null and the response status remains `partial` as IC-002 requires. If attribution is not required, `attribution_required` is false and the client still labels the provenance class.

For visitor-supplied sandbox evidence, the client-visible provenance label from IC-003 remains controlling. Such evidence must not be represented as licensed corpus evidence.

## 2. Rights registry on query and diff responses

`/v1/query` and `/v1/query/diff` responses gain an optional top-level `rights_by_source` object. It is mandatory whenever a displayed proof passage or decisive-assertion support entry comes from rights-controlled third-party text. Keys are `<source_id>/<source_version>`; values use the frozen `rights` object above.

Clients may render attribution from this registry without a second privileged fetch. If required attribution is absent, the client must hide the passage text and show `attribution unavailable`; it must not fabricate attribution.

## 3. Media exclusion invariant

`display_meta`, proof paths, decisive-assertion support, passage responses, and public replay artifacts must not carry image, audio, video, thumbnail, avatar, or other media URLs. Textual source links are allowed. This is a contract invariant, not a client preference.

## 4. Required registry metadata for clinical trial evidence

For every First Call match whose evidence derives from ClinicalTrials.gov, the trial namespace `display_meta` must include a `registry` object:

```json
{
  "source": "ClinicalTrials.gov",
  "attribution": "a service of the U.S. National Institutes of Health",
  "retrieved_at": "2026-12-12",
  "record_last_update_posted": "2026-10-26",
  "modified": true,
  "modification_note": "eligibility criteria rephrased for plain language; exact clauses quoted verbatim where shown",
  "snapshot_status": "historical"
}
```

Required fields are `source`, `attribution`, `retrieved_at`, `record_last_update_posted`, `modified`, `modification_note`, and `snapshot_status`. `snapshot_status` is `historical` for the frozen benchmark/evaluation snapshot and `live-verified` only when the implementation actually performed and recorded a live registry verification at request time. Unknown dates remain null and must be displayed as unknown, never filled in. This registry metadata does not create clinical evidence; the underlying passages remain mandatory.

## 5. Schema version

Responses and requests using these changes use `schema_version: "ic-005"`. IC-004 fixture input remains readable for migration testing but is not current after adaptation.

PROVE IT.
