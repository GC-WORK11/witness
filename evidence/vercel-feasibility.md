# Vercel deployment feasibility — pre-release analysis, no deploy, no spend (r19, 2026-12-13)

Documented limits (vercel.com/docs/limits, vercel.com/docs/functions/limitations, fetched this session):
- Hobby CLI source upload: 100 MB compressed
- Python serverless function bundle: 500 MB uncompressed including dependencies
- Python default runtime 3.12 (3.11+ satisfies our requirement)

Measured package facts:
- witness-package tar compressed: 169 MB — EXCEEDS the 100 MB Hobby upload limit before any UI/python payload
- hydra/ uncompressed: 346 MB (graph-node 116 MB, libgraphblas 174 MB, glibc/libgomp/libm ~56 MB)
- store snapshot inside hydra/: ~50 MB of the 346

Build-time assembly option considered: ship only UI+python in the upload (~2 MB) and download pinned
graph-node + GraphBLAS + glibc binaries during the build step. For this to be reproducible the binaries need
pinned upstream URLs with sha256 pinning. graph-node is HydraDB's binary — a public pinned release URL must
exist for this to be legitimate; verify with the organizer before relying on it. The function bundle after
assembly would be ~350-400 MB uncompressed (binaries + python runtime deps) — inside the 500 MB limit but close.

THE ARCHITECTURAL BLOCKER, independent of size: serverless function storage is ephemeral per-instance /tmp.
The product is a stateful embedded database engine: the catalog snapshot copy (50 MB) plus all visitor writes
live on local disk. On Vercel: (a) every cold start re-copies the snapshot — measured cold start here is 483ms
on a warm-local machine but includes ~50 MB copy, and concurrent instances each hold their own copy;
(b) visitor writes in one instance are INVISIBLE to other instances and die with the instance — the
save-today/compare-tomorrow product story breaks across instances; (c) the two-store design already separates
immutable catalog from scratch, but the scratch itself must be durable for the personal-list return visit.

Honest verdict: Vercel serverless can host the static UI trivially. The stateful backend does not fit the
serverless persistence model without an external durable store, which HydraDB-local is not. A small persistent
VM (any provider with a free tier or the organizer's own infra, or a self-hosted box) running exactly the
packaged uvicorn command is the fitting deployment target. The package is already the deployable unit:
one tar, one pip install line, one uvicorn command — verified on a fresh extraction. The zero-spend path to
"a deployed site users can use" is a free-tier persistent VM with the same commands, not serverless.
