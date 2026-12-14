# Frozen pre-amendment originals — provenance

These are the exact original bytes of the pre-amendment MuSiQue harness, archived non-executable
for audit. They are NOT the runnable versions (see ../../ for amended versions). Recovery provenance:

- score_retrieval.c77d3b97.py: recovered byte-exactly (8012 bytes, sha256 c77d3b97c8b8f8f5e89a63dcd762d6514ec44251f3a94791c40d38f2f47ec9d8)
  from B session events event-01a27027061a7db08a5504b36c400eec (2026-12-13 16:05:35 UTC, original
  heredoc) and event-01a2702728f87a21949e3a87c6ca7888 (single recorded literal replacement
  `p=tp/10 if len(filtered)>=10 else (tp/len(filtered) if filtered else 0.0)` -> `p=tp/10` APPLIED to the heredoc body:
  the heredoc captured the pre-edit source carrying the long form; applying the recorded edit yields
  the frozen original whose acceptance formula is simply `p=tp/10`).
  Independent recoveries by coordinator and chain agree byte-for-byte. This supersedes the earlier
  missing-file note in musique-scorer-reconstruction-report.md — that report remains accurate as
  a record of what was reconstructible from archives alone; the session-event forensics channel
  was identified only afterward.
- Makefile.musique.2b9e815f, freeze_manifest.618d9ed4, musique_common.23f60fd0, smoke_transfer.07af28de,
  validate_inputs.341021f7: exact originals verified inside B's frozen harness archive
  (musique-untouched-harness.tar.zst sha256 05a95f170a7e2bcb0d1c61f6498230375842e27ed598d9e46c6d14d40d457730).
- PREDECLARATION-untouched-cohort.47ae1524.md, run_retrieval.67b7a855.py, preexecution-freeze.1e709785.json:
  reconstructed byte-exactly in the earlier supplement round.

Verified delta between original and amended scorer: streaming and ledger changes only; acceptance
formulas identical. Wording note: the predeclaration says "additionally requires" for the narrow
gate — the report therefore leads with partial observed effects vs the two slot controls while
retaining the broad failure exactly as measured.
