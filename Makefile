# Witness reproducible evaluation pipeline.
# `make eval` runs lightweight frozen-evidence verification, not full raw-input regeneration.
#
# Requirements:
#   - Python 3.11+ available for benchmark setup
#   - benchmark/.venv created per README.md before eval
#
# Override any path on the command line, e.g.:
#   make eval PY=python3 QUEST=/data/quest GATE=/tmp/gate

ROOT ?= $(shell pwd)
PY ?= $(shell if [ -x "$(ROOT)/benchmark/.venv/bin/python" ]; then echo "$(ROOT)/benchmark/.venv/bin/python"; else echo python3; fi)
GATE ?= $(ROOT)/.eval-out
QUEST ?= $(ROOT)/data/quest/val.jsonl

.PHONY: eval eval-facets eval-scored eval-traversal eval-correction verify eval-musique eval-hotpotqa-ce eval-train-ce eval-train-uncertainty eval-controlled-artifacts benchmark-custody-check

# custody gate at the ROOT: no eval path can bypass it. rules —
#   distributed package (runtime SHA256SUMS present): the benchmark evidence manifest
#     SHA256SUMS.benchmark is REQUIRED — its absence means the evidence overlay was never
#     extracted and any frozen-eval pass would be unverifiable. every pinned file must hash
#     exactly, so a warm decompressed cache can never mask a missing compressed artifact.
#   bare repository checkout (no runtime SHA256SUMS): the gate is skipped loudly — the
#     reproduction targets then regenerate from acquired inputs by design.
benchmark-custody-check:
	@if [ -f "$(ROOT)/SHA256SUMS" ]; then \
	  if [ ! -f "$(ROOT)/SHA256SUMS.benchmark" ]; then \
	    echo "custody FAILED: distributed package is missing SHA256SUMS.benchmark — extract the benchmark evidence overlay (witness-benchmark-evidence archive) at this root before eval" >&2; exit 2; \
	  fi; \
	  echo "custody: verifying benchmark evidence inventory ($(ROOT)/SHA256SUMS.benchmark)"; \
	  (cd "$(ROOT)" && sha256sum -c --quiet SHA256SUMS.benchmark) || { echo "custody FAILED: benchmark evidence inventory incomplete or corrupted — re-extract the evidence overlay; a warm cache must never substitute for the pinned compressed artifacts" >&2; exit 2; }; \
	  echo "custody: inventory complete — all pinned compressed artifacts present and exact"; \
	elif [ -f "$(ROOT)/SHA256SUMS.benchmark" ]; then \
	  echo "custody: verifying benchmark evidence inventory (evidence-only overlay)"; \
	  (cd "$(ROOT)" && sha256sum -c --quiet SHA256SUMS.benchmark) || { echo "custody FAILED: benchmark evidence inventory incomplete or corrupted" >&2; exit 2; }; \
	else \
	  echo "custody: bare repository checkout (no package manifests) — skipping inventory gate; regeneration targets acquire inputs by design"; \
	fi

eval: benchmark-custody-check eval-musique eval-hotpotqa eval-hotpotqa-metrics eval-hotpotqa-ce eval-train-ce eval-train-uncertainty eval-replay-receipt
	@echo "frozen custody validated and frozen-core metric recomputation passed (see banner-free per-target output above)"

$(GATE):
	mkdir -p $(GATE)

eval-facets: | $(GATE)
	$(PY) scripts/extract_quest_facets.py

eval-scored: | $(GATE)
	$(PY) scripts/dev_eval_scored2.py

eval-traversal: | $(GATE)
	$(PY) scripts/eval_graph_traversal.py $(QUEST) $(GATE)/traversal-eval-val-iter6.json

eval-sqlflat: | $(GATE)
	FACETS_CKPT=$(GATE)/quest-facets-v1.jsonl $(PY) scripts/eval_sql_flat.py $(QUEST) $(GATE)/sql-flat-eval-val-iter9.json

eval-agreement: | $(GATE)
	$(PY) scripts/analyze_traversal_sql_agreement.py $(GATE)/traversal-eval-val-iter6.json $(GATE)/sql-flat-eval-val-iter6.json $(GATE)/agreement-iter6.json

eval-correction: | $(GATE)
	$(PY) scripts/gate002_reversible_correction.py

verify:
	$(PY) scripts/verify_witness_api.py

# Lightweight frozen MuSiQue retrieval verification and explicit reader blocked status.
eval-musique:
	$(MAKE) -f "$(ROOT)/benchmark/Makefile" musique-verify-frozen musique-reader-blocked

# HotpotQA frozen-rankings custody validation (lightweight, no network/GPU).
eval-hotpotqa:
	$(MAKE) -f "$(ROOT)/benchmark/Makefile.hotpotqa-reproduce" hotpotqa-verify-frozen-rankings

# Legacy QUEST research chains: historical artifacts requiring inputs not vendored
# in this repository; not part of the published benchmark reproduction.
eval-legacy-quest: eval-facets eval-scored eval-sqlflat eval-correction verify
	@echo "legacy quest eval artifacts regenerated"

# HotpotQA per-query metric recomputation from the frozen per-query payload:
# recomputes the actual published nDCG numbers (75.074589 hybrid -> 75.783900 graph-armed).
eval-hotpotqa-metrics:
	$(MAKE) -f "$(ROOT)/benchmark/Makefile.hotpotqa-reproduce" hotpotqa-verify-alpha075-perquery

eval-hotpotqa-ce:
	$(MAKE) -f "$(ROOT)/benchmark/Makefile.hotpotqa-reproduce" hotpotqa-verify-ce-artifacts

eval-train-ce:
	$(MAKE) -f "$(ROOT)/benchmark/Makefile.hotpotqa-reproduce" hotpotqa-verify-train-ce

eval-train-uncertainty:
	$(MAKE) -f "$(ROOT)/benchmark/Makefile.hotpotqa-reproduce" hotpotqa-verify-train-uncertainty

eval-replay-receipt:
	$(PY) "$(ROOT)/benchmark/hotpotqa/verify_replay_receipt.py"

# Verify all shipped controlled-matrix/synthesis/trivial ranking artifact outcomes end to end.
# Heavier than frozen-core eval: decompresses and strictly rescores twelve full-cohort artifacts.
# Intentionally not part of default eval; run after benchmark environment setup.
eval-controlled-artifacts:
	$(PY) "$(ROOT)/artifacts/verify_controlled_artifacts.py"
