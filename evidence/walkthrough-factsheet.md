# Walkthrough fact sheet — final4, verified against the exact package
Everything below is verified against the r25 final4 package (wheel sha256 4e72e37597f2cb4b…, strict native 20/20 PASS on the exact shipped wheel, runtime proof PASS on fresh cold boot, clean make eval end-to-end exit 0) as of 2026-12-14. The final4 tar sha256 will be inserted here when built — do not record before that line is filled. No AI voiceover — your face + screen (Loom). Limitations are stated honestly; do not improvise beyond this sheet.

## 1. What Witness is (30 seconds)
Witness is an open-source graph retrieval and incremental answer-repair SDK. You ingest sources into a knowledge graph where every fact carries exact provenance: the verbatim quote, character offsets, and content-addressed source version. When one fact is corrected or withdrawn, Witness tells you exactly which saved answers become wrong, which survive and on what independent evidence, and undo restores everything byte-identically. In the measured benchmark comparison below, pure vector retrieval ranked the needed evidence lower on the same corpus — that is a measured ranking result, not a claim that vector search "cannot" do anything in principle.

## 2. The benchmark results — exactly this, including the negative
Two public multi-hop benchmarks have pinned frozen evidence in benchmark/. `make eval` reruns the frozen core MuSiQue/HotpotQA metrics and replay validation, not every extended scaling/lexical-PPR/synthesis/train/ingestion/latency number. The official test splits were never touched — custody records exist.

**MuSiQue-Ans untouched dev (2,417 questions) — the honest headline.** This cohort was selected after freeze and never used for any tuning. Result: graph-armed retrieval nDCG@10 0.5975 vs the strongest hybrid fusion 0.5990 — the graph transfer does NOT beat the strongest hybrid on untouched data (diff −0.0015, clustered CI [−0.0026, −0.0004], W/L/T 17/42/2358). It beats dense-only decisively (+0.045) and RRF fusion (+0.019), and it beats its own matched random-slot control by a small but significant margin (+0.0011, CI [+0.0005, +0.0019]) — so there IS a real graph-specific effect, it is simply small at this scale. We publish this negative broad result as observed; it is the integrity centerpiece of the submission.

**HotpotQA dev (5,447 queries) — large positive, with a contamination caveat you must say.** Graph-armed 75.7839 vs dense-only 72.3271 (+3.46 nDCG, CI [+3.20, +3.73], +477 more queries with both gold documents in top-10) and vs hybrid 75.0746 (+204). BUT this dev split informed earlier design iteration, so it is selection-contaminated by construction — treat it as a mechanism demonstration, not a clean generalization estimate. The MuSiQue transfer is the honest one. Independent verification: recomputed by a second engineer, rankings replay byte-exactly through the real database (5,447/5,447 exact parity).

Honest negatives you must say if asked: the graph alone, without fusion, ranks BELOW plain fusion — graph is a complement to fusion, not a replacement. The mechanism inserts evidence at ranks 9/10, so top-2 metrics show no gain by construction. Same-LLM end-to-end answer accuracy comparison is NOT established: no paid inference was used, and the reader lane emits machine-readable blocked status rather than a fabricated number. Latency numbers are harness diagnostics, not product performance claims.

**What the product claims instead** — and no baseline does this at all: incremental answer repair. When one fact is corrected, Witness tells you exactly which saved answers become wrong, which survive on what independent evidence, and undo restores byte-identically. Vector RAG has no notion of this at any retrieval score.

## 3. The three apps — one engine
- **Witness** (the developer product): personal lists POST real rows to the API and save in the browser on explicit user action. Paste any two of your own lists (e.g. places open when you're free ∩ places in your budget, minus places you ruled out) — get the exact intersection with plain-language proof rows. Save it locally, edit one list tomorrow, see exactly what dropped, what appeared, what still works and why; undo restores. Lists you paste are sent to the local API for extraction and stored in the browser's local store only when you explicitly save; nothing is uploaded anywhere beyond the local server you launched.
- **Recut** ("what should we watch tonight"): two real favorites, pick qualities, exclude what you've seen — one defensible film with sourced credits. Dispute a credit and watch exactly which answers change; undo.
- **First Call** ("what exactly should I ask the study team"): paste any clinicaltrials.gov link — never seen before, ingested live on first touch — get one copyable plain-language question tied to the exact eligibility criterion, with the verbatim registry quote, retrieval date and honest uncertainty. If a requirement is ambiguous (e.g. "completion of the Treatment Period" vs the whole study), the question asks precisely that instead of assuming.

## 4. Exact screen path for recording (in order)
1. **Witness first**: paste two short lists, save the intersection, edit one list, show what changed with exact supporting rows, undo. (Fresh admissible flow validated on the r19 UI.)
2. **Recut correction story**: Fight Club — the Fincher DIRECTED credit carries two genuinely independent citations (the Wikimedia-derived catalog text AND the official 20th Century Studios page). Withdraw the studio citation through the proof details → the credit survives on the catalog citation, UI says exactly that; withdraw the other → gone; undo → byte-exact. Every citation of a multi-cited credit is individually withdrawable.
3. **First Call**: NCT07105709 → the question correctly targets "the Treatment Period" completion in the parent study, verbatim quote shown. A fresh rollover-trial id ingests live; an honest empty is the correct no-cross-reference story, not a failure.
4. **The SDK** (developers): terminal — pip install the exact wheel, quickstart prints ingest → query → correct → impact → undo in about 30 lines.

## 5. Verified launch commands (tested on a fresh extraction 2026-12-13)
```
tar xzf witness-r25-final4.tar.gz && cd <extracted root>
tar xzf witness-benchmark-evidence-r2.tar.gz   # evidence overlay, sha256 8771c21e…, same root
sha256sum -c --quiet SHA256SUMS            # runtime inventory, must exit 0
sha256sum -c --quiet SHA256SUMS.benchmark  # benchmark evidence inventory, must exit 0
make -f benchmark/Makefile.hotpotqa-reproduce setup-python PYTHON_BIN=$(which python3.11)   # 3.11 required
make -f benchmark/Makefile.hotpotqa-reproduce eval     # MuSiQue + HotpotQA metrics + replay receipt, exit 0 in ~45s
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt witness_graph_sdk-0.1.0-py3-none-linux_x86_64.whl
WITNESS_HYDRA_SCRATCH=$(mktemp -d) python -m uvicorn api.index:app --port 8021
# open http://127.0.0.1:8021
```
Limits of `make eval` — say exactly this: it recomputes the published MuSiQue/HotpotQA metrics from frozen rankings and validates the replay receipt. The 2Wiki rankings replay (byte-exact database replay) and the QUEST saved-answer workload are SEPARATE harnesses in benchmark/ — each has its own target and evidence, they are not part of `make eval`.
Writable SDK endpoint facts (verified): the read-only catalog snapshot serves bolt at WITNESS_HYDRA_PORT; the writable scratch store serves at bolt+100. Writes target the scratch — writes to the catalog bolt fail BY DESIGN (restored stores are write-fenced). Auth token file at $WITNESS_HYDRA_SCRATCH/fc/auth-token. Every launch must use a fresh mktemp scratch.

## 6. Honest limitations (mentioning these builds credibility)
- Coverage totals are candidate-pool units (clause-candidate-instances), never the catalog size.
- Extraction quality is the binding constraint on the benchmark, not retrieval pooling — most gold documents already reach the candidate pool.
- HydraDB operational facts: restored local-provider stores are permanently read-only (writer fencing); the deployment uses two stores because of it — do not say 'serverless'.
- The thelma-and-louise premise is absent from the 7-document demo catalog — the harness reports this UNTESTED rather than passing it.
- Scratch-store content is ephemeral per boot; re-ingesting reproduces it.
- Timing numbers from the measurement harness are scripted interaction times including waits, not human-usability claims.

## 7. Challenges faced (all real, for the walkthrough "challenges" section)
1. Rollback leak: in-place evidence merges into pre-existing overlay facts survived transaction rollback — fixed with a merge-restore ledger, verified no-leak-after-failure.
2. Writer fencing: restored snapshots reject all writes — resolved with the two-store architecture.
3. Evidence identity was too weak: quote/source/offset mutations slipped past fingerprint equality — fingerprint parity now covers the full evidence tuple, verified by mutation-detection tests.
4. Completion-scope collapse: "completion of the Treatment Period in the parent study" was normalized to whole-study completion — verbatim scope extraction now carries 'the Treatment Period' end-to-end into the question copy.
5. Silent truncation: fixed-size edge scans silently dropped credits on dense films — all scans now paginate to completion or fail loudly.
6. The stale-UI packaging defect: the served tree was byte-different from the corrected source — the harness now hashes served bytes into its results, and the package tree IS the served tree.
7. Loader-resolution leak: the bundled libgomp resolved to the host system because only the versioned SONAME shipped — the bundle now ships the exact SONAME and a fail-closed loader gate verifies resolution inside the extracted package.

## 8. Launch video arc (social, 60-90 seconds, face + screen)
1. Hook (5s): "Someone corrects one fact in your knowledge base. Which of your saved answers just became wrong? Watch this."
2. The edit (15s): Witness open — two real lists, edit one, exactly what dropped/appeared/still works, undo.
3. The proof (15s): tap any answer — the verbatim quote, character offsets, source version. "Not a citation a model generated — the actual bytes."
4. The breadth (15s): First Call — paste any clinicaltrials.gov link, live ingestion, one exact question to ask the study team.
5. Close (10s): "Open source. pip install. Benchmark numbers — including the honest negative on untouched data — recomputed by one make eval from frozen rankings; the database replay and saved-answer harnesses reproduce separately. And incremental answer repair no retrieval baseline does at all."
