# Witness deployment notes

## Routes
- `/` → `index.html` — the Witness developer landing (interactive paste/edit/impact/undo demo, SDK quickstart, links to both reference apps)
- `/app` → `app.html` — the two consumer reference apps (Recut, First Call), deep-linkable as `/app#recut` and `/app#firstcall`

## One-line config
`config.js` — set `window.WITNESS_API_BASE` to the live engine origin (no trailing slash). When set:
both surfaces run live-by-default for every visitor, fixture scripts are never downloaded or executed,
and any accidental fixture access throws loudly. `?backend=fixture` and `?api=` remain per-visitor overrides.

## Static files only
Everything is static — no build step, no framework. Serve the directory as-is.
The interactive demo and both apps talk only to the engine at WITNESS_API_BASE (CORS already open on the engine side).

## Reproduction harness (organizer requirement 2)
- `harness/v2-demorun.py` — 14-flow product teeth suite, portable: `python3 v2-demorun.py --base http://HOST:8011`
- `acceptance-http-backend.py` — 7-check contract acceptance
Both write results JSON beside themselves; captures land in `captures/`.

## Honesty invariants a deployment must not break
- live mode never loads fixture JS; unreachable engine renders explicit honest states, never memory fallback
- First Call renders only what the engine verifies; never medical advice, never eligibility verdicts
- all challenge/impact numbers are engine-side sandbox diffs; the pages compare identity lists only


## production package

`sh build-dist.sh` produces `dist/` — only the files a deployment serves. fixtures/, harnesses
and dev scripts are excluded by construction. verify cleanliness after every change:

1. serve dist/ and load `/`, `/app.html`, `/app.html#recut`, `/app.html#firstcall` with network
   capture — zero `/fixtures/*` requests must fire on any default route (no fixture switch)
2. a direct fetch of `/fixtures/fixtures.js` must 404
3. set `window.WITNESS_API_BASE` in `dist/config.js` to the deployed API — one line, no build step
4. when the open-source repository is public, set `window.WITNESS_REPO_URL` — clone instructions
   render only then; the artifact never fabricates a URL

the reference proof artifact from the last verified run: `captures/production-package-proof.json`.
