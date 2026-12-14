# IC-007 draft: server-side scoped challenge + First Call source replacement

## 1. Scoped challenge (Recut long documents)

`POST /v1/query` overlay field `replace_sources` items gain a server-side scoped form:

```json
{
  "source_id": "quest-doc-33699",
  "pinned_source_version": "<version the browser validated and displayed>",
  "pinned_evidence": {"evidence_id": "...", "quote": "...", "start_offset": 123, "end_offset": 140}  # field names start_offset/end_offset exactly, matching evidence tuples everywhere,
  "edits": [{"start_offset": 100, "end_offset": 160, "replacement": "corrected text"}]
}
```

Semantics (all fail-closed, sandbox mode only):
- Server loads the canonical normalized text for source_id itself; the browser never ships the document, so the 20k transport bound does not apply.
- `unknown_source` if source_id is not in the catalog.
- pinned_source_version and pinned_evidence.evidence_id are REQUIRED (missing -> overlay_invalid); the pinned version must equal the current catalog version of that evidence, and the evidence identity must exist in active catalog support with matching quote and offsets, even if the quote text itself is identical across revisions.
- `stale_source_version` if pinned_source_version != current canonical version (response includes current version; retryable_hint true).
- `evidence_mismatch` if pinned_evidence is present and does not verify exactly: quote != canonical_text[start:end], or recomputed evidence id mismatch.
- `edit_out_of_range` / `overlapping_edits` for invalid edit spans; edits are offsets into the canonical normalized text, applied in one pass.
- The server applies the edits to the canonical text, re-runs the SAME production extractor over the full corrected document in the sandbox, and the delta flows through the existing overlay diff path. Provenance on new evidence: visitor-supplied.
- Legacy whole-text form `{source_id, normalized_text}` remains for small docs (cap unchanged).
- Original persisted record is never mutated (sandbox only, by construction).

## 2. First Call replace_sources

`POST /v1/firstcall/prerequisites` overlay now supports:

```json
{"overlay": {"replace_sources": [{"source_id": "clinicaltrials-gov-nct07105709", "normalized_text": "corrected eligibility text"}]}}
```

Semantics:
- Unsupported/unknown overlay keys are REJECTED explicitly (overlay_invalid, listing the offending key) — no silent ignores.
- Replacement text is re-extracted with the production trial extractor (polarity-aware: negated/exclusion-section/ambiguous mentions produce no positive prerequisite edges); new edges carry versioned evidence (quote + exact offsets into the replacement text, source_version overlay-pinned), provenance visitor-supplied.
- Original source treated as withdrawn in the sandbox. Registry status of the record remains catalog data, unaffected by replacement.
- target validation: replacement extraction must still concern the queried record; prerequisites for OTHER records are not fabricated.
