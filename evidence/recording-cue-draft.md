# Recording cue draft — technical walkthrough + launch video
Status as of 2026-12-13 ~23:30 IST. All commands verified locally on the exact the final release package package. Organize around your face + screen (Loom), no AI voiceover per organizer rules.

## Organizer deliverables — actual status
1. **Deployed site users can use** — NOT YET LIVE. Persistent-VM runbook validated end-to-end (D's R19F runbook, boot-to-health 1.68s warm, ~183MiB RSS, fits a $4-10/mo VPS). Blockers: fixture paths are being stripped from the production build (in flight); deployment requires spending/account action you haven't authorized yet, plus a hostname.
2. **Benchmark harness folder for reproduction** — DONE. `benchmark/` in the repo; `make eval` green end-to-end locally (musique frozen verification + hotpotqa custody + per-query metric recomputation + reader blocked status). Judge-simulation passed after setup docs fix.
3. **Technical walkthrough video** — THIS SCRIPT. Not yet recorded.
4. **Launch video for social** — separate short cut; see section 4. Not yet recorded.
5. **Open-source repo** — code ready (LICENSE/NOTICE/third-party notices, wording sweep, no credentials); NOT yet public (visibility flip is yours; size compression in progress to fit git hosting limits).

## Walkthrough cues (10-15 min target), in order
1. **Cold open (30s)**: "When a fact changes, can your retrieval system tell you exactly which answers it invalidates? Witness can — with proof."
2. **Witness personal flow** (2-3 min): paste two real lists (your own — not the demo data), get intersection with proof rows, save, edit one list, show the exact diff with decisive evidence rows, undo byte-exact. Mention honestly, with exact storage behavior: the lists you paste are sent to the processing API. In the local package nothing leaves the machine; in the hosted deployment they go to the hosted API — say which one you are demoing. On a successful first run, Witness automatically stores the baseline including the raw lists in browser localStorage and reads them back on your next visit — then you run the query again after the edit/undo so the re-derived answer and proof come from a fresh query, not cached display. That persistence is visible in devtools and clearable with normal browser controls.
3. **Recut correction story** (2 min): two favorites, one pick with sourced credits; withdraw one Fincher citation — credit survives on the independent source, UI says exactly that; withdraw the other — gone; undo restores. Every citation individually withdrawable.
4. **First Call** (90s): paste a clinicaltrials.gov link never seen before — live ingest — exact eligibility question with verbatim registry quote + completion-scope precision ("the Treatment Period" of the parent study vs the whole study).
5. **The engineering** (3-4 min): terminal — pip install the wheel, quickstart in ~30 lines; strict native C++ engine proof (native==python exact equality, loud fallback); the two-store serverless architecture (immutable catalog + writable scratch, writer fencing).
6. **The benchmarks — honest version** (2-3 min): `make eval` live in terminal. Say exactly, without comparative claims about other submissions: MuSiQue untouched cohort — graph beats dense and RRF clearly, small significant win over its own matched slot controls, but does NOT beat the strongest hybrid fusion — we publish that negative as observed. HotpotQA dev — +0.71 retrieval nDCG over the strongest hybrid fusion on the same text (no LLM reader on either side — do not claim one), but dev-informed so it's a mechanism demonstration. 2Wiki dev — graph leads every baseline including the strongest normsum hybrid with positive sign, but margins small and intervals descriptive-only; MuSiQue stays the published negative. Both directions, three cohorts, all descriptive. "We publish the negative because the measurements are the product."
7. **Close (20s)**: what was hard — extraction precision, proof custody, collision-safe identity, reverse-direction repair proof — and what a judge can verify with one command.

## Launch video cues (45-60s)
Fast cuts of: paste lists → instant intersection with proof → edit → exact diff → undo; one line overlay: "When facts change, your answers shouldn't lie about it." End card: repo URL + `make eval`.

## Verified commands for the terminal segments (exact package; re-verify against the respun archive before recording — filenames carry the release tag)
```
mkdir witness-pkg && tar xzf witness-package.tar.gz -C witness-pkg && cd witness-pkg
sha256sum --quiet -c SHA256SUMS   # --quiet surfaces ONLY failures; silence means everything verifies (piping to grep/head hides nonzero exits)
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt witness_graph_sdk-0.1.0-py3-none-linux_x86_64.whl
WITNESS_HYDRA_SCRATCH=$(mktemp -d) python -m uvicorn api.index:app --port 8021   # run from the extraction ROOT — index.py lives in api/, so either this module path or: python -m uvicorn index:app --app-dir api --port 8021
# browser: http://127.0.0.1:8021/  (static app surfaces are served by the API process at /)
```
SDK-only segment — from a fresh directory OUTSIDE the repo, so the install is proven independent:
```
mkdir /tmp/sdk-demo && cd /tmp/sdk-demo && python3.11 -m venv .venv && . .venv/bin/activate
pip install /path/to/witness_graph_sdk-0.1.0-py3-none-linux_x86_64.whl
# then the ~30-line quickstart from witness-sdk docs
```
Benchmark claims wording — use these exact separated numbers, never blended:
- HotpotQA dev: +0.71 over the strongest hybrid fusion on the same text — this is a RETRIEVAL-only comparison, no LLM reader was run for either side, so never say "same LLM" — DEV-INFORMED, a mechanism demonstration only, say so on camera.
- MuSiQue untouched cohort: -0.15 versus the strongest hybrid fusion — a NEGATIVE result we publish as observed; "the measurements are the product".
- Timing claims must stay separated per lane (selective repair vs full rerun ratios are workload-measured; never quote them as benchmark accuracy).
Benchmark reproduction (repo clone):
```
make -f benchmark/Makefile.hotpotqa-reproduce setup-python   # one-time, needs network
make eval                                                     # then offline: all published numbers
```

## Rights/hosting blockers to say or avoid
- Film data: Wikimedia-derived catalog text + official studio page citations — attribution shown in-app; do not claim data ownership.
- Clinical data: ClinicalTrials.gov registry text with attribution per NCT usage terms.
- Do NOT claim the deployed site exists if it doesn't yet — record the walkthrough against the local exact package and say deployment status honestly, or wait for the flip.
- Deadline: organizer event ends Dec 15 09:00 IST (verified luma event); our supervision handoff is Dec 14 22:46 UTC.
