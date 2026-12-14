#!/usr/bin/env python3
"""Structural validation of generated scaling artifacts (no labels/qrels involved)."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp

from scalinglib import SCALING_ROOT, iter_jsonl_zst, load_json, write_json

SIZES = [1000, 10000, 50000, 100000]


def load_csr_dir(path: Path, shape):
    data = np.load(path / "data.npy", allow_pickle=False)
    indices = np.load(path / "indices.npy", allow_pickle=False)
    indptr = np.load(path / "indptr.npy", allow_pickle=False)
    return sp.csr_matrix((data, indices, indptr), shape=shape, copy=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(SCALING_ROOT / "data" / "results" / "artifact-validation.json"))
    args = ap.parse_args()
    t0 = time.perf_counter()
    checks = []

    def check(name: str, ok: bool, detail=None) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # Sample and extraction invariants.
    sample_path = SCALING_ROOT / "data" / "sample" / "passage-sample-100000.jsonl.zst"
    count = 0
    ids = set()
    ordinals = set()
    contiguous = True
    text_bytes = 0
    for row in iter_jsonl_zst(sample_path):
        contiguous = contiguous and row["sample_rank"] == count
        ids.add(row["passage_id"])
        ordinals.add(row["corpus_ordinal"])
        text_bytes += len(row["text"].encode("utf-8")) + len(row["title"].encode("utf-8"))
        count += 1
    check("sample-100k-contiguous-unique", count == 100000 and contiguous and len(ids) == count and len(ordinals) == count,
          {"rows": count, "unique_ids": len(ids), "unique_ordinals": len(ordinals), "utf8_title_text_bytes": text_bytes})

    np_path = SCALING_ROOT / "data" / "nps" / "passage-nps-100000.jsonl.zst"
    count = 0
    contiguous = True
    sorted_unique_ok = True
    for row in iter_jsonl_zst(np_path):
        contiguous = contiguous and row["sample_rank"] == count
        nps = row["nps"]
        sorted_unique_ok = sorted_unique_ok and nps == sorted(set(nps)) and row["np_count"] == len(nps)
        count += 1
    check("passage-nps-contiguous-sorted-unique", count == 100000 and contiguous and sorted_unique_ok, {"rows": count})

    graph_summaries = []
    production_module_states = []
    for size in SIZES:
        gdir = SCALING_ROOT / "data" / "graphs" / f"n{size:06d}"
        man = load_json(gdir / "graph-manifest.json")
        c = man["counts"]
        shape = (c["total_nodes"], c["total_nodes"])
        a = load_csr_dir(gdir / "csr-adjacency", shape)
        t = load_csr_dir(gdir / "csr-transition-transpose", shape)
        symmetric = (a != a.T).nnz == 0
        finite = bool(np.isfinite(a.data).all() and np.isfinite(t.data).all())
        positive = bool((a.data > 0).all() and (t.data > 0).all())
        nnz_ok = a.nnz == c["directed_csr_nonzeros"] and t.nnz == c["directed_csr_nonzeros"]
        # In this undirected graph, non-isolated columns of the transition transpose sum to one.
        colsum = np.asarray(t.sum(axis=0)).ravel()
        nonisolated = colsum > 0
        colsum_ok = bool(np.allclose(colsum[nonisolated], 1.0, rtol=1e-12, atol=1e-12))
        edge_lines = 0
        # Parse CSV directly with zstd text reader through scalinglib's generic reader.
        from scalinglib import open_zst_text_read

        with open_zst_text_read(gdir / "incidence-edges.csv.zst") as f:
            header = f.readline().strip()
            for line in f:
                if not line.strip():
                    continue
                p_s, n_s = line.strip().split(",")
                p = int(p_s)
                n = int(n_s)
                if n < 0 or n >= c["noun_phrase_nodes"] or p < 0 or p >= c["passage_nodes"]:
                    edge_lines = -1
                    break
                edge_lines += 1
        counts_ok = edge_lines == c["undirected_incidence_edges"] and header == "passage_index,np_index"
        ok = symmetric and finite and positive and nnz_ok and colsum_ok and counts_ok
        detail = {
            "size": size,
            "symmetric": symmetric,
            "finite": finite,
            "positive": positive,
            "nnz_ok": nnz_ok,
            "transition_column_mass_ok": colsum_ok,
            "edge_rows": edge_lines,
            "expected_edges": c["undirected_incidence_edges"],
        }
        check(f"graph-{size}-csr-structural-invariants", ok, detail)
        graph_summaries.append(detail)

        seed_path = SCALING_ROOT / "data" / "seeds" / f"n{size:06d}" / "query-ppr-seeds.jsonl.zst"
        seed_count = 0
        seed_ok = True
        roles = {"warmup": 0, "measure": 0}
        for row in iter_jsonl_zst(seed_path):
            seed_count += 1
            roles[row["role"]] += 1
            for idx_s, mass_s in row["seed_mass"].items():
                idx = int(idx_s)
                mass = float(mass_s)
                seed_ok = seed_ok and 0 <= idx < c["total_nodes"] and np.isfinite(mass) and mass > 0
        check(f"seeds-{size}-count-range-role", seed_count == 144 and seed_ok and roles == {"warmup": 16, "measure": 128},
              {"rows": seed_count, "roles": roles})

        prod_summary_path = SCALING_ROOT / "data" / "results" / "measurements" / f"n{size:06d}" / "witness-fusion-summary.json"
        if prod_summary_path.exists():
            prod_summary = load_json(prod_summary_path)
            wf = prod_summary.get("witness_fusion") or {}
            production_module_states.append({
                "size": size,
                "module_sha256": wf.get("module_sha256"),
                "production_mode": wf.get("production_mode"),
                "native_heterogeneous_extra_nodes": wf.get("native_heterogeneous_extra_nodes"),
                "homogeneous_id_adaptation": wf.get("homogeneous_id_adaptation"),
            })

        # If both final implementation per-query artifacts are present, verify that the
        # public native-extra_nodes path really propagated the same mathematical graph/seed
        # input. Internal node ordering may differ, but iteration counts and residuals are
        # invariant. The production API exposes only passage candidates, so positive-count
        # agreement is defined on positive passages; exact public top-row passage order and
        # normalized masses are compared as an additional semantic check.
        mdir = SCALING_ROOT / "data" / "results" / "measurements" / f"n{size:06d}"
        ref_path = mdir / "scipy-precomputed-csr-perquery.jsonl"
        prod_path = mdir / "witness-fusion-perquery.jsonl"
        if ref_path.exists() and prod_path.exists():
            ref = [json.loads(line) for line in ref_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            prod = [json.loads(line) for line in prod_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            same_len = len(ref) == len(prod) == 128
            iteration_mismatch = 0
            residual_max_diff = 0.0
            positive_passage_mismatch = 0
            query_mismatch = 0
            top_order_mismatch = 0
            top_score_max_abs_diff = 0.0
            production_semantics_bad = 0
            if same_len:
                for a, b in zip(ref, prod):
                    query_mismatch += a["query_id"] != b["query_id"]
                    iteration_mismatch += a["iterations"] != b["iterations"]
                    residual_max_diff = max(residual_max_diff, abs(float(a["final_l1_delta"]) - float(b["final_l1_delta"])))
                    positive_passage_mismatch += a.get("positive_passage_node_count") != b.get("positive_passage_node_count")
                    production_semantics_bad += int(
                        b.get("positive_node_count_semantics") != "positive_passage_nodes_public_candidates"
                        or b.get("positive_node_count") != b.get("positive_passage_node_count")
                    )
                    atop = a.get("top_ranked_passages") or []
                    btop = b.get("top_ranked_passages") or []
                    if [x.get("passage_index") for x in atop] != [x.get("passage_index") for x in btop]:
                        top_order_mismatch += 1
                    for xa, xb in zip(atop, btop):
                        if xa.get("passage_index") == xb.get("passage_index"):
                            top_score_max_abs_diff = max(
                                top_score_max_abs_diff,
                                abs(float(xa.get("score", 0.0)) - float(xb.get("score", 0.0))),
                            )
            ok_compare = (
                same_len
                and query_mismatch == 0
                and iteration_mismatch == 0
                and positive_passage_mismatch == 0
                and production_semantics_bad == 0
                and top_order_mismatch == 0
                and residual_max_diff < 1e-15
                and top_score_max_abs_diff < 1e-10
            )
            check(f"measurement-{size}-scipy-production-ppr-agreement", ok_compare, {
                "rows_each": [len(ref), len(prod)],
                "query_mismatch": query_mismatch,
                "iteration_mismatch": iteration_mismatch,
                "positive_passage_count_mismatch": positive_passage_mismatch,
                "production_semantics_bad": production_semantics_bad,
                "top_passage_order_mismatch": top_order_mismatch,
                "top_passage_score_max_abs_diff": top_score_max_abs_diff,
                "residual_max_abs_diff": residual_max_diff,
                "top_score_tolerance": 1e-10,
            })

    production_hashes = {row.get("module_sha256") for row in production_module_states}
    production_modes = {row.get("production_mode") for row in production_module_states}
    production_native_ok = all(row.get("native_heterogeneous_extra_nodes") is True for row in production_module_states)
    production_homogeneous_bad = any(row.get("homogeneous_id_adaptation") for row in production_module_states)
    check("production-module-native-mode-consistent-across-sizes",
          len(production_module_states) == len(SIZES)
          and len(production_hashes) == 1
          and production_modes == {"fusion-retriever-native-extra-nodes-explicit-seeds"}
          and production_native_ok
          and not production_homogeneous_bad,
          {
              "states": production_module_states,
              "distinct_module_hashes": sorted(x for x in production_hashes if x),
              "distinct_production_modes": sorted(x for x in production_modes if x),
          })

    ok = all(row["ok"] for row in checks)
    result = {
        "schema_version": "witness-scaling-artifact-validation-v2-native-extra-nodes",
        "ok": ok,
        "checks": checks,
        "test_accessed": False,
        "qrels_accessed": False,
        "seconds": time.perf_counter() - t0,
    }
    write_json(args.out, result)
    print(json.dumps({"ok": ok, "checks": len(checks), "out": args.out}, sort_keys=True))
    raise SystemExit(0 if ok else 2)


if __name__ == "__main__":
    main()
