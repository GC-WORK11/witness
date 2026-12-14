# Witness demo runbook — historical event-window archive

Open-source note: this file records the original build/event operating procedure. It is retained for provenance and is not a current installation or deployment guide.

## Historical services on the original build VM (not reproducible from this repository)
- Demo API (small clean fixture namespace witness-demo-v6): `127.0.0.1:8011` — original build-vm start script not included
- Full-corpus API (quest-full-v1 credits): `127.0.0.1:8012` — original build-vm start script not included
- Historical app static server: serve the packaged app tree locally and open it against the desired backend

## Verified live behaviors (full corpus, 325,505 docs)
- Arbitrary unscripted person pairs: resolve via POST /v1/catalog/resolve then POST /v1/query with clauses
- Edition disambiguation: "Titanic" → 4 editions with entity_choice ambiguity
- Directed→wrote diff: IB retained + True Romance entrant, strict-validated
- Challenge/undo sandbox: engine re-evaluates redacted source text for real
- First Call prerequisites: POST /v1/firstcall/prerequisites {"nct_id":"NCT07234032"}

## Known honest limitations (never hide)
- quest-full-v1 credit extraction is v1-contaminated pending the v2 rebuild (50.6% overcapture measured); demo credit queries on witness-demo-v6 are clean
- Recall is evidence-bounded: the graph answers only what extracted evidence supports; incomplete recall is expected behavior, shown honestly
- Snapshot ids on quest-full-v1 remain unverified-export markers until export is run

## Opening procedure (09:00 IST Dec 13)
1. Verify detailed rules (luma page + Discord) — submission format, deadline, eligibility of pre-event work, licensing constraints
2. Confirm traversal-vs-SQL agreement artifact exists (agreement-iter6.json)
3. Restart both APIs if the original build VM slept (historical procedure only)
4. Serve the final app archive; verify the live backend against port 8012 in the historical setup
5. Final captures of unscripted flow + correction/undo with matching server evidence ids
6. Package: archive hash, eval artifacts, reports — NO public submission without explicit authorization
