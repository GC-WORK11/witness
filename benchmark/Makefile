REPO_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/..)

.PHONY: smoke smoke-hotpotqa smoke-quest eval eval-hotpotqa-dev
smoke: smoke-hotpotqa smoke-quest
smoke-hotpotqa:
	python "$(REPO_ROOT)/benchmark/hotpotqa/smoke_test.py"
smoke-quest:
	python "$(REPO_ROOT)/benchmark/quest/smoke_test.py"

# Dev evaluation only. Test remains sealed. Override paths if reproducing in a clean checkout.
HOTPOT_QRELS ?= $(REPO_ROOT)/data/beir-cohere/hotpotqa/qrels/dev.parquet
HOTPOT_DENSE ?= $(REPO_ROOT)/artifacts/beir-dense/dev.topk.jsonl
HOTPOT_FUSION ?= $(REPO_ROOT)/artifacts/beir-hotpotqa-fusion-anserini-dev.topk.jsonl
HOTPOT_EVAL_OUT ?= $(REPO_ROOT)/artifacts/beir-hotpotqa-dev-eval.metrics.json
HOTPOT_PYTREC_OUT ?= $(REPO_ROOT)/artifacts/beir-hotpotqa-dev-eval.pytrec.json

eval: eval-hotpotqa-dev musique-verify-frozen musique-reader-blocked
eval-hotpotqa-dev: smoke-hotpotqa
	test -f "$(HOTPOT_QRELS)"
	test -f "$(HOTPOT_DENSE)"
	test -f "$(HOTPOT_FUSION)"
	python "$(REPO_ROOT)/benchmark/hotpotqa/score.py" --qrels "$(HOTPOT_QRELS)" --ranking "$(HOTPOT_DENSE)" --label dense --ranking "$(HOTPOT_FUSION)" --label fusion --out "$(HOTPOT_EVAL_OUT)" --boots 2000
	python "$(REPO_ROOT)/benchmark/hotpotqa/score_pytrec.py" --qrels "$(HOTPOT_QRELS)" --ranking "$(HOTPOT_FUSION)" --out "$(HOTPOT_PYTREC_OUT)"


# MuSiQue untouched-cohort integrity verification. The frozen path is intentionally
# lightweight: no network, no GPU, no document payload download, no reader inference.
MUSIQUE_DIR := $(REPO_ROOT)/benchmark/musique
MUSIQUE_OUT ?= $(REPO_ROOT)/benchmark/benchmark-out/musique

.PHONY: musique-verify-frozen musique-reader-blocked
musique-verify-frozen:
	$(PY) "$(MUSIQUE_DIR)/verify_frozen.py" --musique-dir "$(MUSIQUE_DIR)" --out "$(MUSIQUE_OUT)/frozen-verification.json"

musique-reader-blocked:
	$(PY) "$(MUSIQUE_DIR)/reader_blocked_status.py" --musique-dir "$(MUSIQUE_DIR)" --out "$(MUSIQUE_OUT)/reader-blocked-status.json"

# HotpotQA reproduce targets live in their own fragment; run directly:
#   make -f benchmark/Makefile.hotpotqa-reproduce hotpotqa-reproduce-smoke
hotpotqa-reproduce-smoke:
	$(MAKE) -f "$(REPO_ROOT)/benchmark/Makefile.hotpotqa-reproduce" hotpotqa-reproduce-smoke

# QUEST clean reproduction (portable runners, validation only — test stays sealed).
# The smoke slice bootstraps exactly the documents mutated by the first smoke batch;
# the full target bootstraps the complete lossless export before running all 256 batches.
PY ?= $(shell if [ -x "$(REPO_ROOT)/benchmark/.venv/bin/python" ]; then echo "$(REPO_ROOT)/benchmark/.venv/bin/python"; else echo python3; fi)
QUEST_DATA_DIR ?= $(REPO_ROOT)/data/quest
QUEST_INPUT_MANIFEST ?= $(QUEST_DATA_DIR)/input-manifest.json
QUEST_BENCH_OUT ?= $(REPO_ROOT)/benchmark/benchmark-out/quest
SA_BENCH_OUT ?= $(REPO_ROOT)/benchmark/benchmark-out/saved-answer-repair
QUEST_DOCUMENTS_ZIP ?= $(QUEST_DATA_DIR)/documents.zip
QUEST_EXPORT ?= $(QUEST_BENCH_OUT)/quest-facets.jsonl
QUEST_ORACLE_STAMP ?= $(SA_BENCH_OUT)/oracle.stamp
QUEST_ORACLE_DEPENDENCIES ?= $(SA_BENCH_OUT)/oracle-dependency-index.json
QUEST_ORACLE_EXPECTED ?= $(SA_BENCH_OUT)/oracle-expected-stage-hashes.json
QUEST_SMOKE_IDX ?= $(SA_BENCH_OUT)/smoke-batch0.idx.json
QUEST_SMOKE_NAMESPACE ?= quest-smoke-lossless-v1
QUEST_FULL_NAMESPACE ?= quest-full-lossless-v1
QUEST_SMOKE_MANIFEST := $(QUEST_BENCH_OUT)/facet-graph-$(QUEST_SMOKE_NAMESPACE).manifest.json
QUEST_FULL_MANIFEST := $(QUEST_BENCH_OUT)/facet-graph-$(QUEST_FULL_NAMESPACE).manifest.json
QUEST_SMOKE_VERIFY ?= $(QUEST_BENCH_OUT)/graph-smoke-verify-$(QUEST_SMOKE_NAMESPACE).json
QUEST_FULL_VERIFY ?= $(QUEST_BENCH_OUT)/graph-full-verify-$(QUEST_FULL_NAMESPACE).json
SA_SMOKE_REPORT ?= $(SA_BENCH_OUT)/sa-smoke-report-$(QUEST_SMOKE_NAMESPACE).json
SA_FULL_REPORT ?= $(SA_BENCH_OUT)/sa-full-report-$(QUEST_FULL_NAMESPACE).json

.PHONY: quest-inputs quest-facets quest-oracle quest-smoke-idx quest-graph-smoke quest-graph-verify-smoke quest-sa-smoke quest-graph-full quest-graph-verify-full quest-sa-full quest-clean-full quest-clean-smoke FORCE
FORCE:
# retry integrity: verify/workload products are ALWAYS re-executed (FORCE) and a result only
# counts when the fresh artifact carries an explicit pass verdict. failed artifacts are moved
# to a preserved failed-receipt path, so a stale or null-verdict file can never satisfy a retry.
quest-inputs: $(QUEST_INPUT_MANIFEST)
$(QUEST_INPUT_MANIFEST): $(REPO_ROOT)/benchmark/quest/fetch_inputs.py
	$(PY) "$(REPO_ROOT)/benchmark/quest/fetch_inputs.py" --out-dir "$(QUEST_DATA_DIR)"

quest-facets: $(QUEST_EXPORT)
$(QUEST_EXPORT): $(REPO_ROOT)/benchmark/quest/extract_facets_portable.py $(QUEST_INPUT_MANIFEST)
	test -f "$(QUEST_DOCUMENTS_ZIP)"
	mkdir -p "$(QUEST_BENCH_OUT)"
	$(PY) "$(REPO_ROOT)/benchmark/quest/extract_facets_portable.py" --documents-zip "$(QUEST_DOCUMENTS_ZIP)" --out "$(QUEST_EXPORT)"

quest-oracle: $(QUEST_ORACLE_STAMP)
$(QUEST_ORACLE_STAMP): $(REPO_ROOT)/benchmark/saved-answer-repair/build_sqlite_oracle.py $(QUEST_EXPORT)
	mkdir -p "$(SA_BENCH_OUT)"
	$(PY) "$(REPO_ROOT)/benchmark/saved-answer-repair/build_sqlite_oracle.py" --export "$(QUEST_EXPORT)" --out-prefix "$(SA_BENCH_OUT)/oracle" --compare-frozen
	touch "$(QUEST_ORACLE_STAMP)"

quest-smoke-idx: $(QUEST_SMOKE_IDX)
$(QUEST_SMOKE_IDX): $(REPO_ROOT)/benchmark/saved-answer-repair/build_smoke_idx.py $(REPO_ROOT)/benchmark/saved-answer-repair/quest-iter9-saved-answer-workload-mutations.jsonl
	mkdir -p "$(SA_BENCH_OUT)"
	$(PY) "$(REPO_ROOT)/benchmark/saved-answer-repair/build_smoke_idx.py" --mutations "$(REPO_ROOT)/benchmark/saved-answer-repair/quest-iter9-saved-answer-workload-mutations.jsonl" --batches 1 --out "$(QUEST_SMOKE_IDX)"

quest-graph-smoke: $(QUEST_SMOKE_MANIFEST)
$(QUEST_SMOKE_MANIFEST): $(REPO_ROOT)/benchmark/quest/bootstrap_graph.py $(QUEST_EXPORT) $(QUEST_SMOKE_IDX)
	mkdir -p "$(QUEST_BENCH_OUT)"
	env QUEST_GRAPH_IDENTITY_MODE=lossless QUEST_GRAPH_NAMESPACE="$(QUEST_SMOKE_NAMESPACE)" QUEST_GRAPH_IDX_FILE="$(abspath $(QUEST_SMOKE_IDX))" QUEST_DOCUMENTS_ZIP="$(abspath $(QUEST_DOCUMENTS_ZIP))" QUEST_GRAPH_OUTDIR="$(abspath $(QUEST_BENCH_OUT))" $(PY) "$(REPO_ROOT)/benchmark/quest/bootstrap_graph.py"

quest-graph-verify-smoke: $(QUEST_SMOKE_VERIFY)
$(QUEST_SMOKE_VERIFY): $(REPO_ROOT)/benchmark/quest/verify_graph_bootstrap.py $(QUEST_SMOKE_MANIFEST) $(QUEST_EXPORT) FORCE
	@a="$(@).attempt.$$$$.json" ; \
	if [ -f "$(@)" ]; then mv -f "$(@)" "$(@).superseded-$$(date +%s)-$$$$.json" || exit 1 ; fi ; \
	env QUEST_GRAPH_IDENTITY_MODE=lossless $(PY) "$(REPO_ROOT)/benchmark/quest/verify_graph_bootstrap.py" --export "$(QUEST_EXPORT)" --namespace "$(QUEST_SMOKE_NAMESPACE)" --limit 325505 --idx-file "$(QUEST_SMOKE_IDX)" --documents-zip "$(QUEST_DOCUMENTS_ZIP)" --verify-evidence --out "$$a" ; rc=$$? ; \
	bash "$(REPO_ROOT)/benchmark/publish-if-pass.sh" "$$a" "$(@)" ok "$$rc"

quest-sa-smoke: $(SA_SMOKE_REPORT)
$(SA_SMOKE_REPORT): $(REPO_ROOT)/benchmark/saved-answer-repair/run_workload.py $(QUEST_ORACLE_STAMP) $(QUEST_SMOKE_VERIFY) FORCE
	@a="$(@).attempt.$$$$.json" ; \
	if [ -f "$(@)" ]; then mv -f "$(@)" "$(@).superseded-$$(date +%s)-$$$$.json" || exit 1 ; fi ; \
	env QUEST_GRAPH_IDENTITY_MODE=lossless SA_GRAPH_NAMESPACE="$(QUEST_SMOKE_NAMESPACE)" SA_EXPORT_JSONL="$(abspath $(QUEST_EXPORT))" SA_DEPENDENCY_INDEX_JSON="$(abspath $(QUEST_ORACLE_DEPENDENCIES))" SA_EXPECTED_STAGE_HASHES_JSON="$(abspath $(QUEST_ORACLE_EXPECTED))" SA_REPORT_JSON="$$a" $(PY) "$(REPO_ROOT)/benchmark/saved-answer-repair/run_workload.py" --smoke ; rc=$$? ; \
	bash "$(REPO_ROOT)/benchmark/publish-if-pass.sh" "$$a" "$(@)" verdict "$$rc"

quest-graph-full: $(QUEST_FULL_MANIFEST)
$(QUEST_FULL_MANIFEST): $(REPO_ROOT)/benchmark/quest/bootstrap_graph.py $(QUEST_EXPORT)
	mkdir -p "$(QUEST_BENCH_OUT)"
	env QUEST_GRAPH_IDENTITY_MODE=lossless QUEST_GRAPH_NAMESPACE="$(QUEST_FULL_NAMESPACE)" QUEST_DOCUMENTS_ZIP="$(abspath $(QUEST_DOCUMENTS_ZIP))" QUEST_GRAPH_OUTDIR="$(abspath $(QUEST_BENCH_OUT))" $(PY) "$(REPO_ROOT)/benchmark/quest/bootstrap_graph.py"

quest-graph-verify-full: $(QUEST_FULL_VERIFY)
$(QUEST_FULL_VERIFY): $(REPO_ROOT)/benchmark/quest/verify_graph_bootstrap.py $(QUEST_FULL_MANIFEST) $(QUEST_EXPORT) FORCE
	@a="$(@).attempt.$$$$.json" ; \
	if [ -f "$(@)" ]; then mv -f "$(@)" "$(@).superseded-$$(date +%s)-$$$$.json" || exit 1 ; fi ; \
	env QUEST_GRAPH_IDENTITY_MODE=lossless $(PY) "$(REPO_ROOT)/benchmark/quest/verify_graph_bootstrap.py" --export "$(QUEST_EXPORT)" --namespace "$(QUEST_FULL_NAMESPACE)" --limit 325505 --documents-zip "$(QUEST_DOCUMENTS_ZIP)" --verify-evidence --out "$$a" ; rc=$$? ; \
	bash "$(REPO_ROOT)/benchmark/publish-if-pass.sh" "$$a" "$(@)" ok "$$rc"

quest-sa-full: $(SA_FULL_REPORT)
$(SA_FULL_REPORT): $(REPO_ROOT)/benchmark/saved-answer-repair/run_workload.py $(QUEST_ORACLE_STAMP) $(QUEST_FULL_VERIFY) FORCE
	@a="$(@).attempt.$$$$.json" ; \
	if [ -f "$(@)" ]; then mv -f "$(@)" "$(@).superseded-$$(date +%s)-$$$$.json" || exit 1 ; fi ; \
	env QUEST_GRAPH_IDENTITY_MODE=lossless SA_GRAPH_NAMESPACE="$(QUEST_FULL_NAMESPACE)" SA_EXPORT_JSONL="$(abspath $(QUEST_EXPORT))" SA_DEPENDENCY_INDEX_JSON="$(abspath $(QUEST_ORACLE_DEPENDENCIES))" SA_EXPECTED_STAGE_HASHES_JSON="$(abspath $(QUEST_ORACLE_EXPECTED))" SA_REPORT_JSON="$$a" $(PY) "$(REPO_ROOT)/benchmark/saved-answer-repair/run_workload.py" ; rc=$$? ; \
	bash "$(REPO_ROOT)/benchmark/publish-if-pass.sh" "$$a" "$(@)" verdict "$$rc"

quest-clean-smoke: quest-sa-smoke
	$(PY) "$(REPO_ROOT)/benchmark/quest/smoke_test.py"

quest-clean-full: quest-sa-full
	@echo "QUEST full saved-answer workload complete: $(SA_FULL_REPORT)"
