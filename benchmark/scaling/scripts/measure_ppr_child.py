#!/usr/bin/env python3
"""Child-process personalized PageRank latency/memory measurement.

A fresh child is used for every (graph size, implementation) pair so the parent can
measure peak child RSS with /usr/bin/time. Query seed preparation, graph loading,
and import-time setup are outside per-query timing. Per-query timing covers exactly
one call to either:

* the harness's explicit scipy CSR reference loop using the prenormalized
  transition-transpose operator; or
* the production public witness.fusion API available at measurement time. Current
  revisions use FusionRetriever's native heterogeneous ``extra_nodes`` graph support;
  older homogeneous-only revisions are handled only as a clearly labeled fallback.

The production implementation is never copied into this benchmark. The scipy loop
is a reference arm, not a substitute production path.
"""
from __future__ import annotations

import argparse
import inspect
import json
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import scipy.sparse as sp

from scalinglib import (
    REPO_ROOT,
    iter_jsonl_zst,
    load_json,
    open_zst_text_read,
    sha256_file,
    summarize_distribution,
    write_json,
    write_jsonl_row,
)


def load_csr(matrix_dir: Path, shape: tuple[int, int]) -> sp.csr_matrix:
    data = np.load(matrix_dir / "data.npy", allow_pickle=False)
    indices = np.load(matrix_dir / "indices.npy", allow_pickle=False)
    indptr = np.load(matrix_dir / "indptr.npy", allow_pickle=False)
    matrix = sp.csr_matrix((data, indices, indptr), shape=shape, copy=False)
    matrix.sort_indices()
    return matrix


def scipy_reference_ppr(
    transition_transpose: sp.csr_matrix,
    dangling_mask: np.ndarray,
    seed_mass: Mapping[int, float],
    *,
    damping: float,
    tolerance: float,
    max_iterations: int,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Reference power iteration over the prenormalized CSR transition transpose.

    This mirrors the documented production recurrence but amortizes normalization
    in graph setup. It exists to separate steady-state scipy CSR propagation cost
    from production per-call normalization overhead; it is not represented as the
    production implementation.
    """
    total = float(sum(seed_mass.values()))
    if not seed_mass or total <= 0.0 or not np.isfinite(total):
        raise ValueError("seed mass must be nonempty, finite, and positive")
    n = transition_transpose.shape[0]
    r = np.zeros(n, dtype=np.float64)
    for index, mass in sorted(seed_mass.items()):
        r[index] = mass / total
    x = r.copy()
    iterations = 0
    converged = False
    delta = None
    has_dangling = bool(dangling_mask.any())
    for iterations in range(1, max_iterations + 1):
        propagated = transition_transpose @ x
        if has_dangling:
            propagated = propagated + float(x[dangling_mask].sum()) * r
        xn = damping * propagated + (1.0 - damping) * r
        delta = float(np.abs(xn - x).sum())
        x = xn
        if delta < tolerance:
            converged = True
            break
    return x, {
        "iterations": iterations,
        "converged": converged,
        "final_l1_delta": delta,
        "mass_sum": float(x.sum()),
        "dangling_node_count": int(dangling_mask.sum()),
    }


def reference_top_passages(x: np.ndarray, passage_count: int, top_k: int = 10) -> list[dict[str, Any]]:
    """Deterministic top passage masses of a reference PPR vector, normalized for comparison.

    This post-processing is outside the measured timed call. The production API
    normalizes its final stationary vector before ranking; dividing by the reference
    mass sum here makes the public top-row comparison test the same distribution
    without changing the measured scipy iteration itself.
    """
    mass = np.array(x[:passage_count], dtype=np.float64, copy=True)
    total = float(x.sum())
    if total > 0.0:
        mass /= total
    nz = np.nonzero(mass)[0]
    if nz.size:
        order_local = np.argsort(-mass[nz], kind="stable")
        positives = [int(nz[i]) for i in order_local]
    else:
        positives = []
    return [
        {"passage_index": idx, "score": float(mass[idx])}
        for idx in positives[:top_k]
    ]


def import_witness_fusion():
    sdk = str(REPO_ROOT / "witness-sdk")
    if sdk not in sys.path:
        sys.path.insert(0, sdk)
    import witness.fusion as fusion

    return fusion


def synthetic_node_id(passage_count: int, global_index: int) -> str:
    """Map the benchmark's bipartite positional node index to an opaque public-ID string.

    Passage and NP nodes receive distinct typed IDs connected by exactly the same
    undirected incidence edges. Fixed-width zero padding makes lexicographic IDs
    deterministic; IDs are never interpreted as corpus effectiveness labels. In the
    native extra_nodes path, only the ``passage:`` IDs are constructor passages and
    ``np:`` IDs are non-retrievable graph members, matching the benchmark semantics.
    """
    if global_index < passage_count:
        return f"passage:{global_index:012d}"
    return f"np:{global_index - passage_count:012d}"


def construct_fusion_retriever(fusion, graph_dir: Path, graph_manifest: dict, args):
    """Construct the public FusionRetriever over the exact bipartite graph.

    Current witness.fusion natively supports heterogeneous graphs through the public
    ``extra_nodes`` constructor argument. In that preferred path, only real passage
    nodes are constructor passages and every normalized NP is a non-retrievable extra
    node. Both directions of every incidence edge are supplied unchanged. Passage
    texts are empty because this benchmark measures the PPR propagation core with
    explicit caller-supplied seeds; no lexical inverted index is part of the measured
    PPR memory curve. Construction is setup, not per-query timing, but its high-water
    memory is included in the child's GNU-time peak RSS.

    Returns ``(retriever, construction_mode)``. The homogeneous fallback exists only
    so older concurrent revisions fail less mysteriously; final native measurements
    must report ``fusion-retriever-native-extra-nodes-explicit-seeds``.
    """
    counts = graph_manifest["counts"]
    passage_count = int(counts["passage_nodes"])
    total_nodes = int(counts["total_nodes"])
    edge_path = graph_dir / "incidence-edges.csv.zst"

    def native_passage_rows():
        for i in range(passage_count):
            yield (synthetic_node_id(passage_count, i), "")

    def homogeneous_rows():
        for i in range(total_nodes):
            yield (synthetic_node_id(passage_count, i), "")

    def extra_node_rows():
        for i in range(passage_count, total_nodes):
            yield synthetic_node_id(passage_count, i)

    def edge_rows():
        with open_zst_text_read(edge_path) as f:
            header = f.readline()
            if header.strip() != "passage_index,np_index":
                raise RuntimeError(f"unexpected edge CSV header {header!r}")
            for line in f:
                if not line.strip():
                    continue
                p_s, np_s = line.strip().split(",")
                p = int(p_s)
                np_local = int(np_s)
                pid = synthetic_node_id(passage_count, p)
                nid = synthetic_node_id(passage_count, passage_count + np_local)
                yield (pid, nid, 1.0)
                yield (nid, pid, 1.0)

    kwargs = {
        "damping": args.damping,
        "tol": args.tolerance,
        "max_iter": args.max_iterations,
    }
    parameters = inspect.signature(fusion.FusionRetriever.__init__).parameters
    if "extra_nodes" in parameters:
        return (
            fusion.FusionRetriever(
                native_passage_rows(),
                edge_rows(),
                extra_nodes=extra_node_rows(),
                **kwargs,
            ),
            "fusion-retriever-native-extra-nodes-explicit-seeds",
        )
    return (
        fusion.FusionRetriever(homogeneous_rows(), edge_rows(), **kwargs),
        "fusion-retriever-explicit-seeds-heterogeneous-opaque-ids",
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph-dir", required=True)
    ap.add_argument("--seeds", required=True)
    ap.add_argument("--implementation", choices=["scipy-precomputed-csr", "witness-fusion"], required=True)
    ap.add_argument("--damping", type=float, default=0.5)
    ap.add_argument("--tolerance", type=float, default=1e-8)
    ap.add_argument("--max-iterations", type=int, default=100)
    ap.add_argument("--out-perquery", required=True)
    ap.add_argument("--out-summary", required=True)
    args = ap.parse_args()
    t0 = time.perf_counter()
    graph_dir = Path(args.graph_dir)
    graph_manifest = load_json(graph_dir / "graph-manifest.json")
    total_nodes = int(graph_manifest["counts"]["total_nodes"])
    shape = (total_nodes, total_nodes)

    transition = None
    dangling_mask = None
    adjacency = None
    fusion = None
    fusion_metadata: dict[str, Any] = {"used": False}
    setup_t0 = time.perf_counter()
    if args.implementation == "scipy-precomputed-csr":
        transition = load_csr(graph_dir / "csr-transition-transpose", shape)
        # In this bipartite undirected graph a node is dangling exactly when its
        # transition-transpose column is empty/zero. Deriving the mask from the
        # prenormalized operator avoids keeping (or even high-water marking) a
        # second raw adjacency matrix in the reference child.
        column_mass = np.asarray(transition.sum(axis=0)).ravel()
        dangling_mask = column_mass == 0.0
        del column_mass
        matrix_array_bytes = graph_manifest["matrix_array_bytes"]["transition_transpose"]["total"]
    else:
        fusion = import_witness_fusion()
        fusion_path = Path(fusion.__file__).resolve()
        if hasattr(fusion, "personalized_pagerank"):
            production_mode = "direct-personalized-pagerank"
            adjacency = load_csr(graph_dir / "csr-adjacency", shape)
            public_api = "witness.fusion.personalized_pagerank"
            retriever = None
        elif hasattr(fusion, "FusionRetriever"):
            retriever, production_mode = construct_fusion_retriever(fusion, graph_dir, graph_manifest, args)
            public_api = "witness.fusion.FusionRetriever.search with explicit lexical_seeds"
        else:
            raise RuntimeError(
                "witness.fusion is present but exposes neither personalized_pagerank nor FusionRetriever; "
                "no supported production public API adapter exists"
            )
        native_extra_nodes = production_mode == "fusion-retriever-native-extra-nodes-explicit-seeds"
        homogeneous_adaptation = production_mode == "fusion-retriever-explicit-seeds-heterogeneous-opaque-ids"
        fusion_metadata = {
            "used": True,
            "module_file": str(fusion_path),
            "module_sha256": sha256_file(fusion_path),
            "public_api": public_api,
            "production_mode": production_mode,
            "native_heterogeneous_extra_nodes": native_extra_nodes,
            "homogeneous_id_adaptation": homogeneous_adaptation,
            # Backward-compatible field name from the first scaling run: true only when
            # NP nodes were represented as pseudo-passages, false for the native path.
            "heterogeneous_adaptation": homogeneous_adaptation,
            "heterogeneous_adaptation_note": (
                "native extra_nodes semantics: passages are the only constructor passages/retrievable units; "
                "normalized NP nodes are non-retrievable extra graph nodes. Exact bipartite nodes/edges and "
                "explicit seed masses are unchanged."
                if native_extra_nodes else
                "legacy homogeneous-ID fallback: passage and NP nodes are supplied as distinct opaque IDs in "
                "one pseudo-passage namespace while preserving exact bipartite nodes/edges. Empty texts mean "
                "constructor lexical indexing is not part of this PPR-core measurement."
                if homogeneous_adaptation else None
            ),
        }
        matrix_array_bytes = graph_manifest["matrix_array_bytes"]["raw_adjacency"]["total"]
    setup_seconds = time.perf_counter() - setup_t0

    seed_rows = list(iter_jsonl_zst(args.seeds))
    prepared: list[dict[str, Any]] = []
    passage_count = int(graph_manifest["counts"]["passage_nodes"])
    for row in seed_rows:
        mass = {int(k): float(v) for k, v in row["seed_mass"].items()}
        seed_pairs = [(synthetic_node_id(passage_count, idx), weight) for idx, weight in sorted(mass.items())]
        prepared.append({**row, "seed_mass_int": mass, "seed_id_pairs": seed_pairs})

    perquery_path = Path(args.out_perquery)
    perquery_path.parent.mkdir(parents=True, exist_ok=True)
    measured_latencies: list[float] = []
    measured_iterations: list[float] = []
    measured_seed_counts: list[float] = []
    seed_kind_counts: dict[str, int] = {}
    converged_count = 0
    measured_count = 0
    warmup_count = 0
    measurement_t0 = time.perf_counter()
    with open(perquery_path, "w", encoding="utf-8", newline="\n") as out:
        for row in prepared:
            seed_mass = row["seed_mass_int"]
            seed_kind_counts[row["seed_kind"]] = seed_kind_counts.get(row["seed_kind"], 0) + 1
            if args.implementation == "scipy-precomputed-csr":
                def call():
                    return scipy_reference_ppr(
                        transition,  # type: ignore[arg-type]
                        dangling_mask,  # type: ignore[arg-type]
                        seed_mass,
                        damping=args.damping,
                        tolerance=args.tolerance,
                        max_iterations=args.max_iterations,
                    )
            else:
                if production_mode == "direct-personalized-pagerank":
                    def call():
                        return fusion.personalized_pagerank(  # type: ignore[union-attr]
                            adjacency,
                            seed_mass,
                            damping=args.damping,
                            tolerance=args.tolerance,
                            max_iterations=args.max_iterations,
                        )
                else:
                    def call():
                        result = retriever.search(  # type: ignore[union-attr]
                            "",
                            lexical_seeds=row["seed_id_pairs"],
                            top_k=10,
                            depth=100,
                        )
                        diag = result.diagnostics
                        finite_rows = all(np.isfinite(r.score) and np.isfinite(r.ppr_score) for r in result.rankings)
                        return None, {
                            "iterations": diag.iterations,
                            "converged": diag.converged,
                            "final_l1_delta": diag.residual,
                            "mass_sum": None,
                            "candidate_count": diag.candidate_count,
                            "status": result.status,
                            "result_rows_finite": finite_rows,
                            "top_ranked_passages": [
                                {
                                    "passage_id": ranked.passage_id,
                                    "score": float(ranked.score),
                                    "ppr_score": float(ranked.ppr_score),
                                }
                                for ranked in result.rankings
                            ],
                        }

            if row["role"] == "warmup":
                _x, _diag = call()
                warmup_count += 1
                continue
            start = time.perf_counter_ns()
            x, diagnostics = call()
            end = time.perf_counter_ns()
            latency_ms = (end - start) / 1e6
            measured_latencies.append(latency_ms)
            measured_iterations.append(float(diagnostics["iterations"]))
            measured_seed_counts.append(float(len(seed_mass)))
            converged_count += int(bool(diagnostics["converged"]))
            measured_count += 1
            if x is None:
                positive = int(diagnostics.get("candidate_count", 0))
                native_mode = production_mode == "fusion-retriever-native-extra-nodes-explicit-seeds"
                positive_passage = positive if native_mode else None
                positive_np = None
                positive_semantics = (
                    "positive_passage_nodes_public_candidates"
                    if native_mode else "positive_graph_nodes_homogeneous_pseudo_passage_fallback"
                )
                finite = bool(bool(diagnostics.get("result_rows_finite", False)) and bool(np.isfinite(diagnostics["final_l1_delta"])))
                top_rows = []
                for ranked in diagnostics.get("top_ranked_passages", []):
                    try:
                        passage_index = int(ranked["passage_id"].rsplit(":", 1)[1])
                    except (ValueError, IndexError, KeyError):
                        passage_index = None
                    top_rows.append({"passage_index": passage_index, "score": float(ranked["ppr_score"])})
            else:
                positive = int((x > 0.0).sum())
                positive_passage = int((x[:passage_count] > 0.0).sum())
                positive_np = int((x[passage_count:] > 0.0).sum())
                positive_semantics = "all_graph_nodes_reference_vector"
                finite = bool(np.isfinite(x).all())
                top_rows = reference_top_passages(x, passage_count, top_k=10)
            record = {
                "converged": bool(diagnostics["converged"]),
                "final_l1_delta": diagnostics["final_l1_delta"],
                "implementation": args.implementation,
                "iterations": diagnostics["iterations"],
                "latency_ms": latency_ms,
                "mass_sum": diagnostics["mass_sum"],
                "matched_np_node_count": row["matched_np_node_count"],
                "measurement_index": row["measurement_index"],
                "positive_node_count": positive,
                "positive_node_count_semantics": positive_semantics,
                "positive_np_node_count": positive_np,
                "positive_passage_node_count": positive_passage,
                "query_id": row["query_id"],
                "result_finite": finite,
                "retrieval_status": diagnostics.get("status", "vector-returned"),
                "seed_kind": row["seed_kind"],
                "seed_node_count": len(seed_mass),
                "top_ranked_passages": top_rows,
            }
            write_jsonl_row(out, record)
    measurement_seconds = time.perf_counter() - measurement_t0
    if measured_count == 0:
        raise RuntimeError("no measured query rows")
    if any(not np.isfinite(v) for v in measured_latencies):
        raise RuntimeError("nonfinite latency")

    usage = resource.getrusage(resource.RUSAGE_SELF)
    summary = {
        "schema_version": "witness-scaling-ppr-child-summary-v2-native-extra-nodes",
        "ok": True,
        "implementation": args.implementation,
        "implementation_boundary": (
            "scipy reference loop with prenormalized transition transpose; excludes per-query matrix normalization"
            if args.implementation == "scipy-precomputed-csr"
            else (
                "production public witness.fusion.personalized_pagerank; includes its per-query row normalization/transposition and dangling handling"
                if fusion_metadata.get("production_mode") == "direct-personalized-pagerank"
                else (
                    "production public FusionRetriever.search explicit-seed path over the exact native passage/NP extra_nodes bipartite graph; warmup builds/caches transition matrix, per-query timing includes public search seed validation, PPR, positive-passage extraction, and default-depth result construction (depth=100, top_k=10)"
                    if fusion_metadata.get("native_heterogeneous_extra_nodes")
                    else "production public FusionRetriever.search explicit-seed path over exact bipartite nodes/edges using the legacy homogeneous-ID fallback; warmup builds/caches transition matrix, per-query timing includes public search seed validation, PPR, positive-node extraction, and default-depth result construction (depth=100, top_k=10)"
                )
            )
        ),
        "graph": {
            "dir": str(graph_dir),
            "nominal_passages": graph_manifest["nominal_passages"],
            "counts": graph_manifest["counts"],
            "loaded_matrix_array_bytes": matrix_array_bytes,
        },
        "parameters": {
            "damping": args.damping,
            "tolerance": args.tolerance,
            "max_iterations": args.max_iterations,
        },
        "query_workload": {
            "warmup_count": warmup_count,
            "measured_count": measured_count,
            "seed_kind_counts_all_queries": seed_kind_counts,
        },
        "latency_ms": summarize_distribution(measured_latencies),
        "iterations": summarize_distribution(measured_iterations),
        "seed_node_count": summarize_distribution(measured_seed_counts),
        "converged_count": converged_count,
        "not_converged_count": measured_count - converged_count,
        "seconds": {
            "setup_load": setup_seconds,
            "measurement_loop": measurement_seconds,
            "total_child": time.perf_counter() - t0,
        },
        "memory": {
            "child_ru_maxrss_kib_self": int(usage.ru_maxrss),
            "method_note": "self high-water RSS; parent also records GNU time child Maximum resident set size",
        },
        "witness_fusion": fusion_metadata,
    }
    write_json(args.out_summary, summary)
    print(json.dumps({
        "ok": True,
        "implementation": args.implementation,
        "measured_count": measured_count,
        "p50_ms": summary["latency_ms"]["p50"],
        "mean_ms": summary["latency_ms"]["mean"],
        "ru_maxrss_kib": summary["memory"]["child_ru_maxrss_kib_self"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
