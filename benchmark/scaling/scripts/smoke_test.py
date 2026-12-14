#!/usr/bin/env python3
"""Small synthetic mechanics smoke test for the scaling harness.

Uses no benchmark rows, no train/dev/test labels, and no qrels. It validates the
exact extraction import path, CSR orientation, reference/production PPR agreement
on a tiny graph, deterministic zstd JSONL I/O, and nonzero convergence.
"""
from __future__ import annotations

import argparse
import inspect
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp

from scalinglib import REPO_ROOT, SCALING_ROOT, iter_jsonl_zst, open_zst_text_write, write_json, write_jsonl_row


def build_small_matrices() -> tuple[sp.csr_matrix, sp.csr_matrix, np.ndarray]:
    # Nodes 0/1 are passages; nodes 2/3 are NPs. Edges: 0-2, 1-2, 1-3.
    rows = np.array([0, 2, 1, 2, 1, 3], dtype=np.int32)
    cols = np.array([2, 0, 2, 1, 3, 1], dtype=np.int32)
    data = np.ones(len(rows), dtype=np.float64)
    a = sp.coo_matrix((data, (rows, cols)), shape=(4, 4), dtype=np.float64).tocsr()
    a.sum_duplicates()
    a.sort_indices()
    degree = np.diff(a.indptr).astype(np.float64)
    transition = a.copy()
    transition.data = transition.data / degree[transition.indices]
    dangling = np.asarray(transition.sum(axis=0)).ravel() == 0.0
    return a, transition, dangling


def reference(transition, dangling, seeds, damping=0.5, tolerance=1e-12, max_iterations=100):
    n = transition.shape[0]
    r = np.zeros(n)
    total = sum(seeds.values())
    for i, m in seeds.items():
        r[i] = m / total
    x = r.copy()
    for iterations in range(1, max_iterations + 1):
        propagated = transition @ x
        if dangling.any():
            propagated = propagated + float(x[dangling].sum()) * r
        xn = damping * propagated + (1.0 - damping) * r
        delta = float(np.abs(xn - x).sum())
        x = xn
        if delta < tolerance:
            return x, {"iterations": iterations, "converged": True, "mass_sum": float(x.sum())}
    return x, {"iterations": max_iterations, "converged": False, "mass_sum": float(x.sum())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(SCALING_ROOT / "data" / "results" / "smoke-test.json"))
    args = ap.parse_args()
    t0 = time.perf_counter()
    checks = []

    def check(name: str, ok: bool, detail=None) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            raise RuntimeError(f"smoke check failed: {name}: {detail!r}")

    from np_extract import extract_passage_noun_phrases

    nps = extract_passage_noun_phrases(
        "Ada Lovelace",
        "Ada Lovelace was an English mathematician. The Analytical Engine was a proposed mechanical computer.",
    )
    check("np-extraction-nonempty", len(nps) > 0, nps)
    check("np-extraction-normalized", "ada lovelace" in nps, nps)

    adjacency, transition, dangling = build_small_matrices()
    seeds = {2: 1.0}
    rx, rd = reference(transition, dangling, seeds)
    check("reference-converged", rd["converged"] and abs(rd["mass_sum"] - 1.0) < 1e-9, rd)

    sdk = str(REPO_ROOT / "witness-sdk")
    if sdk not in sys.path:
        sys.path.insert(0, sdk)
    fusion_status = "not-present"
    production_detail = None
    try:
        import witness.fusion as fusion

        if hasattr(fusion, "personalized_pagerank"):
            px, pd = fusion.personalized_pagerank(adjacency, seeds, damping=0.5, tolerance=1e-12, max_iterations=100)
            diff = float(np.max(np.abs(px - rx)))
            production_detail = {"iterations": pd["iterations"], "mass_sum": pd["mass_sum"], "max_abs_diff_reference": diff, "api": "personalized_pagerank"}
            check("production-converged", pd["converged"] and abs(pd["mass_sum"] - 1.0) < 1e-9, production_detail)
            check("production-reference-small-graph-agreement", diff < 1e-10, production_detail)
            fusion_status = "ok-direct"
        elif hasattr(fusion, "FusionRetriever"):
            # Exact bipartite nodes/edges, opaque typed IDs, explicit seeds. Prefer
            # the current native extra_nodes API; retain the old homogeneous shape
            # only as a labeled backward-compatibility fallback.
            ids = {
                0: "passage:000000000000",
                1: "passage:000000000001",
                2: "np:000000000000",
                3: "np:000000000001",
            }
            edge_rows = []
            for src, dst in [(0, 2), (1, 2), (1, 3)]:
                edge_rows.append((ids[src], ids[dst], 1.0))
                edge_rows.append((ids[dst], ids[src], 1.0))
            has_extra_nodes = "extra_nodes" in inspect.signature(fusion.FusionRetriever.__init__).parameters
            if has_extra_nodes:
                engine = fusion.FusionRetriever(
                    [(ids[0], ""), (ids[1], "")],
                    edge_rows,
                    extra_nodes=[ids[2], ids[3]],
                    damping=0.5,
                    tol=1e-12,
                    max_iter=100,
                )
                result = engine.search("", lexical_seeds=[(ids[2], 1.0)], top_k=2, depth=2)
                got = {int(row.passage_id.rsplit(":", 1)[1]): float(row.ppr_score) for row in result.rankings}
                expected = {0: float(rx[0]), 1: float(rx[1])}
                max_diff = float(max(abs(got[i] - expected[i]) for i in (0, 1))) if set(got) == {0, 1} else float("inf")
                production_detail = {
                    "api": "FusionRetriever.search native extra_nodes",
                    "iterations": result.diagnostics.iterations,
                    "residual": result.diagnostics.residual,
                    "candidate_count": result.diagnostics.candidate_count,
                    "reference_iterations": rd["iterations"],
                    "passage_mass_max_abs_diff": max_diff,
                    "expected_passage_mass": expected,
                    "actual_passage_mass": got,
                }
                check("production-converged", result.diagnostics.converged and result.status == "ok", production_detail)
                check("production-reference-small-graph-agreement", max_diff < 1e-10 and result.diagnostics.candidate_count == 2, production_detail)
                fusion_status = "ok-fusion-retriever-native-extra-nodes"
            else:
                engine = fusion.FusionRetriever(
                    [(ids[i], "") for i in range(4)],
                    edge_rows,
                    damping=0.5,
                    tol=1e-12,
                    max_iter=100,
                )
                result = engine.search("", lexical_seeds=[(ids[2], 1.0)], top_k=4, depth=4)
                production_detail = {
                    "api": "FusionRetriever.search legacy homogeneous fallback",
                    "iterations": result.diagnostics.iterations,
                    "residual": result.diagnostics.residual,
                    "candidate_count": result.diagnostics.candidate_count,
                    "reference_iterations": rd["iterations"],
                    "score_multiset_max_abs_diff": float(max(abs(a - b) for a, b in zip(sorted(r.ppr_score for r in result.rankings), sorted(float(rx[i]) for i in range(4))))),
                }
                check("production-converged", result.diagnostics.converged and result.status == "ok", production_detail)
                check("production-reference-small-graph-agreement", production_detail["score_multiset_max_abs_diff"] < 1e-10, production_detail)
                fusion_status = "ok-fusion-retriever-legacy-homogeneous-adapted"
        else:
            checks.append({"name": "production-fusion-present", "ok": False, "detail": "witness.fusion exposes no supported public PPR API"})
    except ModuleNotFoundError as exc:
        if exc.name in {"witness", "witness.fusion"}:
            checks.append({"name": "production-fusion-present", "ok": False, "detail": "witness.fusion absent; smoke continues for scipy mechanics"})
        else:
            raise

    with tempfile.TemporaryDirectory(dir=str(SCALING_ROOT / "data")) as td:
        path = Path(td) / "roundtrip.jsonl.zst"
        rows = [{"b": 2, "a": "x"}, {"b": 1, "a": "y"}]
        with open_zst_text_write(path) as f:
            for row in rows:
                write_jsonl_row(f, row)
        got = list(iter_jsonl_zst(path))
        check("zstd-jsonl-roundtrip", got == rows, got)

    result = {
        "schema_version": "witness-scaling-smoke-test-v2-native-extra-nodes",
        "ok": True,
        "synthetic_only": True,
        "test_accessed": False,
        "qrels_accessed": False,
        "checks": checks,
        "production_fusion_status": fusion_status,
        "seconds": time.perf_counter() - t0,
    }
    write_json(args.out, result)
    print(json.dumps({"ok": True, "out": args.out, "checks": len(checks), "production_fusion_status": fusion_status}, sort_keys=True))


if __name__ == "__main__":
    main()
