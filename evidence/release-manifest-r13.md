# Witness — release candidate r13 manifest

Commit `1b49dc0` (main). Historical pre-release evidence entry; artifacts were not public when this entry was written.

## Artifacts

| File | sha256 |
|---|---|
| `witness-repo-r13.tar.gz` | `400688f13f274a64c1bfcb9c47af5f39109295f33982449a8278da2e320d9aa8` |
| `witness-package-r13.tar.gz` | `8483a65e1508d747abb615beaf84ce9dab4881f73b2f66376c11bd369b2590c5` (~160 MB, expands ~350 MB) |
| `witness_graph_sdk-0.1.0-py3-none-linux_x86_64.whl` | `ed49a2c76dbc71d43657d2c5d3a3d236e666034d2565f6878c8e530a0438b633` |

## Pinned release identifiers (captured live on the package, port 8021)

| Identity | Value |
|---|---|
| graph-node binary | sha256 `fc11d93e316fb38393c78ff1dab6882fa660e07458e0e94871d99256dc4e07a2` — HydraDB v0.5.0, commit `58390740` |
| v7 snapshot store | manifest sha256 `505b9120bf8f3b0b400ae5e0be9bc67ad4dfcbae1e2ab430a8ee348c2de00d74`, 501 files, 52,072,640 bytes, namespace `witness-demo-v7` |
| bundled SDK tree (`api/witness/`) | sha256 `b6ff53976cd1e88cb6a0c82ffbad0aac42e42663d247b74ab3d60e212995afbc` — all 13 files byte-identical to wheel `ed49a2c7` contents |
| API process | `uvicorn index:app --port 8021`, `python3.11` + `requirements.txt` (pinned) |
| Static assets served | `index.html 4fa79bb9`, `app.html 6852e488`, `app.js 7d373541`, `witness.js 1fcb343d`, `api-client.js efc31baa`, `config.js 1166f339`, `replay-draw.js 52f8a689` (sha256[:16]) — served == package == archive verified per file |

## What r13 fixes over the voided r12

- r12 shipped stale pre-fix `apps/` inside the repo tar while evidence came from C's tree — r12 asset claims are void. r13 integrates C's corrected bundle (sha `61633ea74cfde0c8…`) into the canonical tree byte-identically, and the harness + assets were re-verified on the packaged bits actually shipped.
- Wheel filename in landing install copy: `py3-none-linux_x86_64.whl` (the real platform tag), sha-verified before install, neutral PyPI wording.
- First Call preserves the verbatim registry clause + qualifier (`previously vaccinated`) up front, in prompt, options and call script.
- Hosted-build localhost guard: when the page is served from a non-localhost origin and `WITNESS_API_BASE` is still the localhost default, the app reports the deployment as unconfigured instead of pointing every visitor's browser at their own machine.
- Catalog noise reconciled through script, not hand-edits: `person:the1ma/person:louise` and `person:harry-potter` were character-name relations written by an older extractor (re-ingest cannot retire them — identical source text is an idempotent no-op). `scripts/reconcile_catalog_extraction.py` re-derives what the current parser produces per indexed catalog source and retires only the residue: 3 sole-source stale relations deleted, 3 orphan entities removed via public `relations.delete`/`entities.delete`. Parser itself gained a franchise/series-name guard (`Harry Potter (film series)`, `… franchise`). Cast for Thelma & Louise is now exactly the 13 real people.
- FC stub-known regression closed: `add()` no longer makes a mentioned NCT "known"; `SourceVersion` presence is the ingestion marker; title/date bind to the current source version. Verified live: NCT00538213 → `previously vaccinated` + verbatim clause; the stub-linked NCT00386698 then fetched its own record (`live_fetch: true`, real title).
- Harness runs against the packaged store label accurately (`WITNESS_STORE_LABEL`).

## Verification on the shipped bits

- `scripts/verify_deployment.py` on the package (8021): **7/7 PASS** on snapshot `505b9120`, incl. fincher credit carrying 2 independent sources.
- `tests/test_native_strict.py` in a clean venv on wheel `ed49a2c7`, outside the checkout: **13/13 PASS** — complete semantic payload equality `WITNESS_NATIVE=1` vs `0` (answer sets, byte-exact quote slices + offsets, exclusion, impact, undo), exact `NativeUnavailable` on corrupt library, loud auto-mode fallback. Executed checks: 10 probe lines (one mutually-exclusive branch is probed, not both).
- Bundled browser harness `apps/harness/v2-demorun.py --base http://127.0.0.1:8021`: **13 PASS / 0 FAIL / 1 UNTESTED** — `same-film-evidence-vs-assertion` skipped honestly because v7's IB/Pitt cast assertion carries a single support (documented catalog state, not a harness miss).
- Two-source typed conjunction through the packaged public path (`/v1/sandbox/ingest` ×2 → `/v1/query` DIRECTED∧WROTE): exact match with per-source proof quotes and spans; per-request `engine_ops.native_intersections: 1, native_active: true` (request-scoped delta — upper bound under concurrency, exact when serialized); assertion withdrawal → empty; evidence withdrawal → empty; undo → byte-identical response.
- Uninvolved-developer boot audit: extracted `witness-package-r13.tar.gz` to a clean dir, fresh venv, `pip install -r requirements.txt` (resolves `selfgraph==0.3.0` from PyPI — the genuine hydra-db package, not a squatter), `uvicorn index:app` → healthy in ~410 ms cold, real query returns IB+True Romance with `engine_ops` attribution, landing page serves.

## Code paths (exact)

- **Recut** (`app.html`/`app.js`): inputs → `resolveConsumerInput` → `GET/POST /v1/catalog/resolve` (catalog + user-scratch cross-store merge) → `witnessClient.buildRequest` → `POST /v1/query` → `query_impl` → `execute_collection` in `witness.maintenance` (SDK) → native ops via `libwitness_native.so`. Person pickers: `POST /v1/catalog/credits`. Impact: `POST /v1/query/diff`. Unseeded titles: `POST /v1/catalog/ingest-unseen` (scratch store only + live Wikipedia fetch).
- **Witness home** (`index.html`/`witness.js`): own-text paste → `POST /v1/sandbox/ingest` (deterministic-sandbox-credit-patterns-v2 — a deliberately separate salted-key regex extractor: workspace-salted entity keys keep pasted facts from joining catalog entities; uses the same `entity_id`/`relation_id` derivation but does NOT route through `FilmCreditExtractor` — documented limitation) → client-side overlay → `POST /v1/query` sandbox mode → retract via `withdraw_assertions`/`withdraw_evidence` overlay.
- **First Call**: `POST /v1/firstcall/prerequisites` → `_ingest_trial` → SDK adapter `witness.adapters.trials.prereq` (canonical extraction) → dedicated read-write scratch store (fresh each cold boot; catalog snapshot stays immutable).
- **Direct graph reads**: `catalog/resolve`, `catalog/credits`, `catalog/ingest-unseen` existence checks and FC freshness read stores through store primitives only — read paths by design; all extraction goes through SDK adapters except the sandbox path above.
- **Native op usage**: public SDK uses `wn_intersect` (per positive join), `wn_select_affected`, `wn_support_delta`; `wn_difference` is exported but exclusion membership is a Python dict lookup by design (disclosed, not hidden).

## Missing prerequisites an uninvolved developer needs

- Linux x86_64, Python 3.11, network for `pip install -r requirements.txt` (PyPI).
- The two tarballs + wheel above. The hydra bundle (binary + libs + v7 store) is inside the package tar — no external HydraDB needed.
- The package writes scratch state under `/tmp/hydra-live` (catalog copy + fc scratch); writable `/tmp` required.
- First Call and ingest-unseen need outbound network to clinicaltrials.gov and en.wikipedia.org respectively; both degrade to honest `unavailable`/`not_found` offline.
- QUEST `documents.zip` is required only for catalog re-ingestion / reconcile scripts, not to run the package.
- Repo tar → package rebuild is documented but not a single script: the package = `api/` (engine + bundled SDK = wheel content), `public/` = `apps/dist/` output of `apps/build-dist.sh`, `hydra/` (graph-node + `lib/` runtime libs + `store/` produced by `scripts/copy_namespace.py` from the primary), `licenses/`, `requirements.txt`, `vercel.json`.

## Known limits

- `engine_ops` attribution is a per-request delta; concurrent requests can interleave (upper bound) — exact under serialized requests.
- SelfGraph non-public internals (`_serde`, `ids`, `models`) are imported; `selfgraph==0.3.0` on PyPI ships all of them (verified in the clean-room audit).
- The v7 catalog is a fixture corpus, not an exhaustive film database.
