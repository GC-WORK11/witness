#!/usr/bin/env python3
"""Build passage--noun-phrase CSR graphs at nested nominal corpus sizes.

The stored matrix is the CSR transpose of the row-normalized adjacency matrix:
for an undirected passage--NP edge (p,n), entry (p,n) has value 1/degree(n) and
entry (n,p) has value 1/degree(p). Thus y' = M @ y performs one random-walk
mass-propagation step for column vector y. This is exactly the operator consumed
by the scipy CSR PPR measurement path.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from array import array
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import scipy.sparse as sp

from scalinglib import (
    SCALING_ROOT,
    file_record,
    iter_jsonl_zst,
    open_zst_text_write,
    sha256_file,
    summarize_distribution,
    write_json,
    write_jsonl_row,
)

DEFAULT_SIZES = [1000, 10000, 50000, 100000]


def load_np_rows(path: Path, size: int) -> tuple[list[dict[str, Any]], Counter[str], dict[str, int]]:
    passages: list[dict[str, Any]] = []
    freq: Counter[str] = Counter()
    all_nps: set[str] = set()
    for row in iter_jsonl_zst(path):
        if row["sample_rank"] >= size:
            break
        if row["sample_rank"] != len(passages):
            raise RuntimeError(f"non-contiguous sample rank {row['sample_rank']} at position {len(passages)}")
        nps = sorted(set(row["nps"]))
        passages.append({"passage_id": row["passage_id"], "sample_rank": row["sample_rank"], "nps": nps})
        freq.update(nps)
        all_nps.update(nps)
    if len(passages) != size:
        raise RuntimeError(f"loaded {len(passages)} passages for nominal size {size}")
    np_index = {np: i for i, np in enumerate(sorted(all_nps))}
    return passages, freq, np_index


def write_csv_edge_list(path: Path, passages: list[dict[str, Any]], np_index: dict[str, int]) -> int:
    tmp = path.with_name(path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    edge_count = 0
    with open_zst_text_write(tmp) as f:
        f.write("passage_index,np_index\n")
        for p, row in enumerate(passages):
            for phrase in row["nps"]:
                f.write(f"{p},{np_index[phrase]}\n")
                edge_count += 1
    os.replace(tmp, path)
    return edge_count


def build_one(size: int, np_path: Path, out_root: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    passages, freq, np_index = load_np_rows(np_path, size)
    passage_count = len(passages)
    np_count = len(np_index)
    total_nodes = passage_count + np_count
    out_dir = out_root / f"n{size:06d}"
    out_dir.mkdir(parents=True, exist_ok=True)

    edge_path = out_dir / "incidence-edges.csv.zst"
    edge_count = write_csv_edge_list(edge_path, passages, np_index)

    rows = array("i")
    cols = array("i")
    if rows.itemsize != 4:
        raise RuntimeError(f"array('i') is {rows.itemsize} bytes, expected 4 for int32 CSR indices")
    for p, row in enumerate(passages):
        for phrase in row["nps"]:
            nnode = passage_count + np_index[phrase]
            rows.append(p)
            cols.append(nnode)
            rows.append(nnode)
            cols.append(p)
    if len(rows) != 2 * edge_count:
        raise RuntimeError("directed edge array length mismatch")
    row_np = np.frombuffer(rows.tobytes(), dtype=np.int32).copy()
    col_np = np.frombuffer(cols.tobytes(), dtype=np.int32).copy()
    data = np.ones(len(row_np), dtype=np.float64)
    a = sp.coo_matrix((data, (row_np, col_np)), shape=(total_nodes, total_nodes), dtype=np.float64).tocsr()
    a.sum_duplicates()
    a.sort_indices()
    degree = np.diff(a.indptr).astype(np.float64)
    transition = a.copy()
    # A is symmetric. Right-multiplying by inverse degree makes M = A D^-1,
    # the transpose of the row-normalized random-walk adjacency.
    col_degree = degree[transition.indices]
    transition.data = transition.data / col_degree
    if np.any(~np.isfinite(transition.data)):
        raise RuntimeError("non-finite transition weights")
    transition.sort_indices()

    # Deterministic uncompressed NPY arrays. Scipy consumes these arrays without
    # copying when index dtypes are already int32/int64-compatible.  Both raw
    # adjacency and the prenormalized transition transpose are stored: the raw
    # adjacency is the exact public witness.fusion input orientation
    # (row=source, column=target), while the transition transpose supports the
    # harness's steady-state scipy reference loop without per-query normalization.
    matrix_dir = out_dir / "csr-transition-transpose"
    matrix_dir.mkdir(parents=True, exist_ok=True)
    np.save(matrix_dir / "data.npy", transition.data, allow_pickle=False)
    np.save(matrix_dir / "indices.npy", transition.indices, allow_pickle=False)
    np.save(matrix_dir / "indptr.npy", transition.indptr, allow_pickle=False)
    adjacency_dir = out_dir / "csr-adjacency"
    adjacency_dir.mkdir(parents=True, exist_ok=True)
    np.save(adjacency_dir / "data.npy", a.data, allow_pickle=False)
    np.save(adjacency_dir / "indices.npy", a.indices, allow_pickle=False)
    np.save(adjacency_dir / "indptr.npy", a.indptr, allow_pickle=False)

    passage_nodes_path = out_dir / "passage-nodes.jsonl.zst"
    passage_tmp = passage_nodes_path.with_name(passage_nodes_path.name + ".tmp")
    if passage_tmp.exists():
        passage_tmp.unlink()
    with open_zst_text_write(passage_tmp) as f:
        for p, row in enumerate(passages):
            write_jsonl_row(f, {
                "node_index": p,
                "node_type": "passage",
                "np_degree": len(row["nps"]),
                "passage_id": row["passage_id"],
                "sample_rank": row["sample_rank"],
            })
    os.replace(passage_tmp, passage_nodes_path)

    phrases = sorted(np_index, key=np_index.__getitem__)
    np_nodes_path = out_dir / "np-nodes.jsonl.zst"
    np_tmp = np_nodes_path.with_name(np_nodes_path.name + ".tmp")
    if np_tmp.exists():
        np_tmp.unlink()
    with open_zst_text_write(np_tmp) as f:
        for idx, phrase in enumerate(phrases):
            write_jsonl_row(f, {
                "node_index": passage_count + idx,
                "node_type": "noun_phrase",
                "np": phrase,
                "np_index": idx,
                "passage_degree": freq[phrase],
            })
    os.replace(np_tmp, np_nodes_path)

    passage_degrees = [len(row["nps"]) for row in passages]
    np_degrees = [freq[np] for np in phrases]
    top_hubs = sorted(((freq[np], np) for np in phrases), key=lambda x: (-x[0], x[1]))[:20]
    matrix_bytes = int(transition.data.nbytes + transition.indices.nbytes + transition.indptr.nbytes)
    adjacency_bytes = int(a.data.nbytes + a.indices.nbytes + a.indptr.nbytes)
    density = edge_count / float(passage_count * np_count) if passage_count and np_count else 0.0
    manifest: dict[str, Any] = {
        "schema_version": "witness-scaling-passage-np-graph-v1",
        "ok": True,
        "nominal_passages": size,
        "graph_semantics": {
            "node_types": ["passage", "noun_phrase"],
            "edge_semantics": "one undirected bipartite incidence edge for each distinct normalized NP extracted from a passage",
            "matrix": "CSR transition-transpose M=A D^-1; column-vector PPR propagation uses M @ y",
            "dtype": "float64 transition weights, int32 indices",
            "duplicate_policy": "multiple occurrences of the same NP in one passage collapse to one incidence edge",
        },
        "counts": {
            "passage_nodes": passage_count,
            "noun_phrase_nodes": np_count,
            "total_nodes": total_nodes,
            "undirected_incidence_edges": edge_count,
            "directed_csr_nonzeros": int(transition.nnz),
            "bipartite_density": density,
        },
        "degree_stats": {
            "passage_np_degree": summarize_distribution(passage_degrees),
            "np_passage_degree": summarize_distribution(np_degrees),
            "top20_np_hubs": [{"np": phrase, "passage_degree": deg} for deg, phrase in top_hubs],
        },
        "matrix_array_bytes": {
            "transition_transpose": {
                "data": int(transition.data.nbytes),
                "indices": int(transition.indices.nbytes),
                "indptr": int(transition.indptr.nbytes),
                "total": matrix_bytes,
            },
            "raw_adjacency": {
                "data": int(a.data.nbytes),
                "indices": int(a.indices.nbytes),
                "indptr": int(a.indptr.nbytes),
                "total": adjacency_bytes,
            },
            "dtypes": {
                "data": str(transition.data.dtype),
                "indices": str(transition.indices.dtype),
                "indptr": str(transition.indptr.dtype),
            },
        },
        "input": file_record(np_path, root=SCALING_ROOT),
        "artifacts": {
            "incidence_edges_csv_zst": file_record(edge_path, root=SCALING_ROOT),
            "passage_nodes_jsonl_zst": file_record(passage_nodes_path, root=SCALING_ROOT),
            "np_nodes_jsonl_zst": file_record(np_nodes_path, root=SCALING_ROOT),
            "transition_data_npy": file_record(matrix_dir / "data.npy", root=SCALING_ROOT),
            "transition_indices_npy": file_record(matrix_dir / "indices.npy", root=SCALING_ROOT),
            "transition_indptr_npy": file_record(matrix_dir / "indptr.npy", root=SCALING_ROOT),
            "adjacency_data_npy": file_record(adjacency_dir / "data.npy", root=SCALING_ROOT),
            "adjacency_indices_npy": file_record(adjacency_dir / "indices.npy", root=SCALING_ROOT),
            "adjacency_indptr_npy": file_record(adjacency_dir / "indptr.npy", root=SCALING_ROOT),
        },
        "split_policy": {
            "uses_qrels": False,
            "uses_test_split": False,
            "input": "train-independent deterministic corpus passage sample; workload queries are train-only elsewhere",
        },
        "seconds": time.perf_counter() - t0,
    }
    manifest_path = out_dir / "graph-manifest.json"
    write_json(manifest_path, manifest)
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nps", default=str(SCALING_ROOT / "data" / "nps" / "passage-nps-100000.jsonl.zst"))
    ap.add_argument("--out-root", default=str(SCALING_ROOT / "data" / "graphs"))
    ap.add_argument("--sizes", type=int, nargs="+", default=DEFAULT_SIZES)
    args = ap.parse_args()
    np_path = Path(args.nps)
    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    if sorted(args.sizes) != args.sizes or len(set(args.sizes)) != len(args.sizes):
        raise RuntimeError("sizes must be unique and sorted ascending")
    summaries = []
    for size in args.sizes:
        man = build_one(size, np_path, out_root)
        summaries.append({
            "nominal_passages": size,
            "nodes": man["counts"]["total_nodes"],
            "noun_phrase_nodes": man["counts"]["noun_phrase_nodes"],
            "undirected_incidence_edges": man["counts"]["undirected_incidence_edges"],
            "directed_csr_nonzeros": man["counts"]["directed_csr_nonzeros"],
            "matrix_array_bytes": man["matrix_array_bytes"]["transition_transpose"]["total"],
            "raw_adjacency_array_bytes": man["matrix_array_bytes"]["raw_adjacency"]["total"],
            "manifest": man["manifest_path"],
        })
        print(json.dumps({"stage": "graph", **summaries[-1]}, sort_keys=True), flush=True)
    index = {
        "schema_version": "witness-scaling-graph-index-v1",
        "ok": True,
        "sizes": args.sizes,
        "summaries": summaries,
    }
    write_json(out_root / "graph-index.json", index)
    print(json.dumps({"ok": True, "graphs": len(summaries), "index": str(out_root / "graph-index.json")}, sort_keys=True))


if __name__ == "__main__":
    main()
