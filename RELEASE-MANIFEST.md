# Witness r25 release manifest

> **HISTORICAL / SUPERSEDED — not the current public repository or deployment state.** This r25 manifest predates the current Render deployment, the post-deploy correction/unicode fixes, the CE/scaling benchmark additions, and the current README. Several statements below are now false as current claims (for example “deployment not performed”, the referenced wheel and UI tree parity artifacts are not present in this checkout, and the benchmark summary is stale). Retain only as provenance; use the current README, benchmark custody artifacts, and live deployment evidence for present claims.

Supersedes r24 and all prior. r24 was halted before delivery: public/apps-dist/source UI trees diverged and identity literals were stale. r25 enforces byte-parity across all three trees at identity regeneration time — divergence aborts the regeneration. Every claim below is backed by receipts in evidence/ and the runtime harness; nothing is aspirational.

## What r25 changes over r24
- wheel rebuilt `witness_graph_sdk-0.1.0-py3-none-linux_x86_64.whl` sha256 `54851ad4f8a5289388768ccba7fac97344278291878d8bb929f1fbf03bcff66e` — carries the full alphanumeric NCT boundary extraction fix (letter-suffix/letter-prefix/embedded-letter/digit-suffix all reject; prior 5bc4c8ad had digit-only boundaries) plus the First Call integrity cluster; strict native verification ALL PASS (20/20) on this exact wheel in a fresh venv against the writable fc scratch (probe namespace strictnative-r24). 84bfc0d8 remains the UCI benchmark pin ONLY.
- First Call integrity: content-bound overlay versions (same overlay_id + changed text = different version), withdrawal filtering for overlay facts, scoped evaluated_under references binding pinned study version + overlay content digest with snapshot_verified=false (never the film-store identity), negation/optional/either-or abstention, per-support scope derivation from citation quotes after withdrawal filtering (merged-edge properties never speak for individual citations — verified on the real SDK persisted ingestion path: two scoped assertions merge into one edge, last-write-wins props, both quotes survive), honest multi-scope abstention labels, zero-support can never become copyable whole-study copy.
- sandbox diff references bind overlay content digest and are explicitly unverified labels; snapshot_note correctly identifies the physical store export basis.
- attribution derives from persisted origin.type everywhere (first-party studio rows never labeled Wikipedia; IC-006 enum preserved; null license never invented).
- boot copy verification: digest-keyed scratch receipt binding the snapshot_identity manifest hash (e27d1c92…), atomic temp+rename copies, stale/older-release scratch forced recopy — validated live with tampered receipt.
- seed sidecars overwrite byte-divergent stale copies on upgrade.
- fc scratch honestly labeled process-scoped in all user-facing surfaces (re-fetch on restart).
- r35 UI integrated (C lane): per-support challenge controls binding exact clicked evidence, cumulative withdrawals until undo, surviving-only evidence render, challenge controls outside the replaced subtree, no stale banner/Undo after undo or invalid/new study, in-flight click guard. Merged-scope matrix verified full pass both orders independently in C's reproduction AND in coordinator's own browser verification on this package.
- packaging hygiene: __pycache__/.pyc purged and excluded at tar time (r23 shipped 12 custodied .pyc despite claiming removal); catalog rebuild driver committed in-repo (scripts/rebuild_catalog_full.sh); bundled dist-info RECORD regenerated from the exact wheel (all digests verified).


- engine correctness cluster verified live on this package: per-side overlay-content digests covering every edit type (withdraw_assertions/evidence/sources, replace_sources full text, added_facts); zero-yield replacement collision eliminated — two distinct zero-extraction texts yield distinct evaluated_under references (verified e801d2a8/45aa6ee1 hand-computed); decisive attribution derives from the symmetric difference of overlay operations mapped through actual support citations — director-evidence withdrawal touches ONLY the director assertion, Pitt excluded; identical overlays both sides yield empty causal attribution (all verified against the packaged server); overlay_applied derives from actual operations, never the caller-chosen id (the 'empty' sentinel cannot neutralize real edits).
- clinicaltrials license honesty: no 'public domain' claim — license null + official terms URL; registry version_holder vs last_update_posted vs fetch date distinguished and surfaced.
- deployment-meta reports local-dev-sidecar locally (no vercel claim off-platform) and fc scratch process-scoping.
- publish-if-pass hardened: destination-directory rejection, mv failure propagation, producer-nonzero cannot pass, supersede failure aborts — all four negative cases verified with correct exit codes.
- pin_release_identity unified on the canonical snapshot_identity construction — no parallel digest.
- SDK README oracle claim corrected: oracle validates selective-vs-rerun-all equivalence, not cross-instance cache freshness.

## Catalog and store
- 152-source QUEST expansion catalog + 6 first-party studio credits, content-pinned versions (`fetch-<digest>`), sidecar seeds byte-exact. Store snapshot manifest sha256 `e27d1c920bc6f4536e74df6f600334b37ca6ee4730437a094993e5b053dc9ef7` (2,137 files), reproducible via snapshot_identity.py --no-per-file.
- wrong-version rejection universal including zero-evidence sources; extraction gate holds at catalog scale (LeRoy+Garbo 0/clarify; LeRoy+Garson 3; Grint 4/4 exact).

## Runtime verification (this package, harness capture_runtime_proof.py)
- both graph-node processes receipts exact; bolt bases differ by exactly 100; health engine hydradb-selfgraph
- diff previous_snapshot binds the packaged manifest sha EXACTLY (full equality, no substring), root/evidence identity byte-identical, independent recompute required and matching
- fc cold-write proof requires both actual IDs, non-empty title/provenance binding
- latest run: PASS (evidence in runtime-proof.json)

## Benchmark honesty (benchmark/)
- workload harness: deterministic export pins enforced, atomic reports, verdict fail-closed on stage/batch mismatch, revert errors, or post-revert verification mismatch; report persisted even on exception paths; prestate captured before mutations
- Makefile retry integrity: FORCE revalidation, unique attempt outputs, atomic pass-only publish, unique superseded/failed receipts — failure→retry reproduced
- benchmark numbers: HotpotQA dev +0.71 over strongest hybrid (dev-informed, mechanism demonstration); MuSiQue untouched cohort -0.15 vs strongest hybrid — negative result published as observed

## Known carries
- UCI benchmark remains HELD pending chain freeze adjudication; no outcomes exist
- deployment not performed (zero-cost hosting blocker documented in deliverables-readiness)
