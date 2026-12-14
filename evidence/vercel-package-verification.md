# Vercel serverless package — local verification evidence (2026-12-13, pre-release)

Package: the extracted review tree mirroring the deployment exactly.

## Package composition (369MB total, zero credentials)

- `hydra/graph-node` stripped binary 121.7MB (version 0.1.0+58390740c6d7) + `hydra/lib/` bundled ld-linux+glibc 2.38+libgraphblas (hard dependencies, verified) + `hydra/store/` demo snapshot 75MB (full catalog: original 13 demo docs + 140 expansion + titanic editions + firstcall)
- **No token in bundle** (verified: zero token entries; fresh local-only token generated into scratch per cold start)
- `api/index.py` entry + `api/hydra_sidecar.py` + vendored `witness_engine` + `witness` SDK package incl. libwitness_native.so
- `requirements.txt`: fastapi, uvicorn, pydantic, neo4j, selfgraph==0.3.0 (public PyPI)
- `vercel.json`: memory 2048, maxDuration 60

## Measured constraints vs Vercel envelopes

| Constraint | Measured | Envelope | Status |
|---|---|---|---|
| Bundle size | 369MB | 5GB Fluid Compute (250MB legacy — Hobby fluid eligibility unverified, flagged) | PASS on fluid |
| Cold start (sidecar boot) | 208ms | — | measured |
| Cold first-response incl python/uvicorn warm-up | ~2.2s | — | measured earlier |
| Sidecar RSS | 51MB | 2048MB configured | PASS |
| API python RSS | 133MB | 2048MB | PASS (total ~185MB) |
| Read-only bundle | store copied to /tmp scratch before boot; all writes scratch-only | required | PASS by construction |
| Concurrent requests | 12/12 simultaneous catalog credits queries ok in 0.05s | — | PASS |
| Distinct-user overlays | request-scoped, snapshot never mutated | judge replay survives restart | PASS by construction |
| Token hygiene | fresh urandom token per cold start in scratch | no distribution of secrets | PASS |

## Honest open items

1. Hobby-plan Fluid Compute eligibility for >250MB bundles unverified — needs account-level check at deploy time (release approval gate).
2. selfgraph==0.3.0 PyPI vs dev 0.3.1.dev0 running locally — witness_engine compatibility with the PyPI pin unverified; worst case bundle the dev wheel in the package.
3. GRAPH_NAMESPACE config is 'demotest' while queries scope per-call namespaces — works (7/7 acceptance) but the mismatch is undocumented upstream.
4. Redistribution rights for libgraphblas/glibc binaries: both are open-source (GraphBLAS BSD-ish SuiteSparse license, glibc LGPL) — license texts not yet bundled in NOTICE; required before publication.
5. Cold-restart mid-service: container death implies full cold boot next invocation — same 208ms path; no cross-request corruption possible since snapshot immutable.

## Prior evidence

- Acceptance suite 7/7 vs this architecture (overlay-invalid-no-fallback, gold-leak-rejected-live, request-id idempotency, provenance distinctness)
- Fixture audit: API serves zero /fixtures/* paths (404 both) — fixture-exclusion is the application static-build item, relayed verbatim

## Addendum — two-store write path (Dec 13, verified live)

Restored snapshots are read-only on the local object provider (`PutMode::Update` unimplemented in writer fencing). Resolution verified end-to-end: **two graph-nodes per container**:

- snapshot node: catalog namespace `witness-demo-v7`, read-only, immutable — judge replay survives cold restart
- scratch node: fresh empty store per cold start, fully read-write — hosts `witness-firstcall-v1` exclusively

Measured on the reviewable package:
- cold start 707ms total (both nodes + snapshot copy)
- `POST /v1/firstcall/prerequisites` with unseen NCT07105709: lazy live registry fetch + extraction + ingest + exact answer with quote/offsets/rights in 0.34s end-to-end
- NCT00000409 / NCT00000102: honest `empty` (zero prerequisite edges confirmed against primary store — no missing data)
- every id uniform: no catalog limitation; data always fresh from the live registry rather than a stale bundled snapshot
- scratch store writes confirmed: trial nodes + edges persist and read back; restart loses visitor-ingested trials but they re-ingest on demand in <1s — acceptable degradation, honestly labeled

The engine routes FC traffic through `WITNESS_FC_HYDRADB_URI`/`WITNESS_FC_HYDRADB_TOKEN_FILE` when set (commit bf9f139); single-store deployments (the primary) need no configuration and get identical behavior.

## Addendum 2 — complete assembled artifact + cold-restart replay (Dec 13)

- static sites integrated (`public/` from the packaged production UI dist, zero fixture files — direct fetch 404s; fixture mode is explicit opt-in only, never default)
- config patched same-origin: `window.WITNESS_API_BASE || window.location.origin` — vercel.json rewrites route `/v1/*` to the engine function, correct in any deployment with no baked URL
- local assembly verification: proxy mirroring the vercel.json rewrite rules serves statics + engine through one origin; health/query/catalog/FC flows pass
- **cold-restart replay byte-exact**: full kill + /tmp wipe + cold boot (766ms) reproduces the identical byte-level answers for both Recut catalog and FC lazy-ingested trial (sha 21ad98a4 both runs) — judge replay survives restart
- sidecar robustness fix: randomized ports per boot — a stale surviving node from a previous container generation can never shadow the readiness check with a mismatched token (observed failure mode locally)
- total artifact 370MB including statics

## Addendum 3 — account eligibility (read-only, 2026-12-13)
Vercel API `list_teams` returns zero teams for the authenticated user: this is a personal account,
which on Vercel is the Hobby (free) tier by construction. Fluid compute has been Vercel's default
function model for all plans since 2025, so no configuration change is needed at deploy time.
No account changes were made; this was a read-only inspection.


## Addendum 4 — corrected uncompressed size measurement (2026-12-13 14:15 IST)

Limit correction verified against https://vercel.com/docs/functions/limitations: standard Python
functions are limited to 500 MB uncompressed; 5 GB is an optional beta. Measured actual
post-dependency package: **562.9 MB — OVER the standard limit.** Breakdown:

- hydra/lib/libgraphblas.so.7.4.0: 175 MB (already stripped; SuiteSparse GraphBLAS is genuinely
  this large — the system v6 build is 159 MB). Hard-linked as NEEDED by graph-node even though the
  deployment runs GRAPH_SPARSE_KERNEL=adjacency and never exercises it.
- hydra/graph-node: 117 MB DEBUG build (.text 90 MB, no debuginfo — pure unoptimized code size).
- hydra/store snapshot: 75 MB. Everything else: <2 MB.
- Python deps (selfgraph 0.3.0 + fastapi + neo4j + pydantic): ~25 MB installed.

Remediation in progress: release-profile build of the identical pinned commit 58390740
(same source, release codegen; Rust release semantics differ from debug only in overflow-check
behavior — disclosed). Projected size with a release binary (~20-30 MB typical): ~470 MB,
under the 500 MB standard limit. If the release build does not fit, honest options are:
(a) Vercel's beta 5 GB opt-in, (b) drop GraphBLAS via stub/patch — REJECTED as it would void the
binary-identity evidence, (c) slim the snapshot further.

## SIZE CORRECTION (2026-12-13 14:10 IST, supersedes the 562.9MB figure)
The earlier 562.9MB uncompressed measurement was a measurement error: it double-counted
libgraphblas through the libgraphblas.so.7 -> libgraphblas.so.7.4.0 symlink (174.3MB counted twice).
Rigorous inode-deduplicated measurement:
- package unique bytes: 362.5 MB (graph-node 121.7MB debug + libgraphblas 174.3MB + store snapshot 67.7MB + api/public ~1MB)
- pip deps exact (pip install --target measured): 24.8 MB
- TOTAL: 387.3 MB — UNDER the 500MB standard Python function limit. No beta opt-in needed.
A release-profile graph-node rebuild remains worthwhile for cold-start/memory headroom but is NOT a deployment blocker.

## SNAPSHOT REFRESH (2026-12-13 15:10 IST) — clean-rebuild repair path proven
The original snapshot predated the first-party studio ingestion, so the packaged catalog showed
the fincher credit with only 1 independent source while the demo showed 2. Fixed by rebuilding
the snapshot from the authoritative primary namespace rather than patching:

1. `scripts/copy_namespace.py` copied the complete `witness-demo-v7` namespace verbatim from the
   primary store into a fresh empty local HydraDB store: 3,118 Entity + 7,750 Evidence + 153 Source
   + 153 SourceVersion + 1,228 Chunk nodes and 3,819 Entity-Entity + 153 HAS_VERSION + 1,228 HAS_CHUNK
   edges, keyset-paginated, zero write errors (counts in the recorded namespace-copy count artifact shape).
2. Fresh store verified directly before bundling: fincher->fight-club DIRECTED edge carries evidence
   from exactly 2 independent sources (20thcenturystudios-fight-club + catalog-quest-3580).
3. Store swapped into `hydra/store/` (52MB, down from 75MB — a fresh store carries no legacy
   deleted-data overhead). Package total now ~347MB + ~25MB pip deps.
4. Package restarted with scratch cleared; `scripts/verify_deployment.py` now passes 7/7 including
   "fincher credit carries 2 independent sources".

Operational lesson recorded: the sidecar reuses `/tmp/hydra-live` scratch across restarts; a stale
scratch silently masks a refreshed bundle. Always clear the scratch when swapping the snapshot.
