#!/usr/bin/env python3
"""Prepare exact PPR seed masses for the fixed train query workload on each graph.

Preparation is deliberately outside the timed region.  The measurement then times
personalized PageRank propagation itself, not noun-phrase extraction or hash-map
construction.  Queries with no exact normalized-NP node match receive one explicit
deterministic fallback passage seed so every measured call is a valid nonzero PPR
input; fallback counts are disclosed rather than hidden.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from scalinglib import (
    SCALING_ROOT,
    file_record,
    iter_jsonl_zst,
    load_json,
    open_zst_text_write,
    sha256_file,
    stable_int,
    summarize_distribution,
    write_json,
    write_jsonl_row,
)

FALLBACK_DOMAIN = "witness-scaling-ppr-fallback-passage-v1"
DEFAULT_SIZES = [1000, 10000, 50000, 100000]


def prepare_one(size: int, workload_path: Path, graph_root: Path, out_root: Path) -> dict:
    t0 = time.perf_counter()
    graph_dir = graph_root / f"n{size:06d}"
    graph_manifest = load_json(graph_dir / "graph-manifest.json")
    passage_count = int(graph_manifest["counts"]["passage_nodes"])
    phrase_to_node: dict[str, int] = {}
    np_nodes_path = graph_dir / "np-nodes.jsonl.zst"
    for row in iter_jsonl_zst(np_nodes_path):
        phrase_to_node[row["np"]] = int(row["node_index"])
    out_dir = out_root / f"n{size:06d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "query-ppr-seeds.jsonl.zst"
    tmp = out_path.with_name(out_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    stats = {"exact_np": 0, "fallback_passage": 0}
    seed_counts = []
    matched_np_counts = []
    rows_written = 0
    with open_zst_text_write(tmp) as out:
        for q in iter_jsonl_zst(workload_path):
            matched_indices = sorted({phrase_to_node[np] for np in q["nps"] if np in phrase_to_node})
            if matched_indices:
                seed_kind = "exact_np"
                seed_indices = matched_indices
            else:
                seed_kind = "fallback_passage"
                seed_indices = [stable_int(q["query_id"], domain=FALLBACK_DOMAIN) % passage_count]
            # Unit raw masses. Both the scipy reference and production API normalize
            # seed mass internally before propagation.
            seed_mass = {str(i): 1.0 for i in seed_indices}
            row = {
                "fallback_passage_index": seed_indices[0] if seed_kind == "fallback_passage" else None,
                "matched_np_node_count": len(matched_indices),
                "measurement_index": q["measurement_index"],
                "query_id": q["query_id"],
                "role": q["role"],
                "seed_kind": seed_kind,
                "seed_mass": seed_mass,
                "seed_node_count": len(seed_indices),
            }
            write_jsonl_row(out, row)
            rows_written += 1
            stats[seed_kind] += 1
            seed_counts.append(len(seed_indices))
            matched_np_counts.append(len(matched_indices))
    os.replace(tmp, out_path)
    manifest = {
        "schema_version": "witness-scaling-query-ppr-seeds-v1",
        "ok": True,
        "nominal_passages": size,
        "seed_policy": {
            "exact_np": "each distinct normalized query NP that exists as a graph NP node receives raw mass 1.0; mass is normalized inside the PPR implementation",
            "fallback": "if no exact NP node exists, one deterministic passage index stable_int(query_id)%passage_count receives raw mass 1.0",
            "fallback_domain": FALLBACK_DOMAIN,
            "preparation_timed": False,
            "reason": "PPR latency is measured with valid nonzero seeds on a fixed workload; fallback rates are reported and no relevance labels are used",
        },
        "counts": {
            "queries": rows_written,
            "exact_np_queries": stats["exact_np"],
            "fallback_passage_queries": stats["fallback_passage"],
        },
        "seed_node_count": summarize_distribution(seed_counts),
        "matched_np_node_count": summarize_distribution(matched_np_counts),
        "inputs": {
            "workload": file_record(workload_path, root=SCALING_ROOT),
            "graph_manifest": file_record(graph_dir / "graph-manifest.json", root=SCALING_ROOT),
            "np_nodes": file_record(np_nodes_path, root=SCALING_ROOT),
        },
        "output": file_record(out_path, root=SCALING_ROOT),
        "split_policy": {
            "queries": "train only",
            "qrels_accessed": False,
            "test_accessed": False,
        },
        "seconds": time.perf_counter() - t0,
    }
    write_json(out_dir / "query-ppr-seeds-manifest.json", manifest)
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workload", default=str(SCALING_ROOT / "data" / "workload" / "train-query-workload.jsonl.zst"))
    ap.add_argument("--graph-root", default=str(SCALING_ROOT / "data" / "graphs"))
    ap.add_argument("--out-root", default=str(SCALING_ROOT / "data" / "seeds"))
    ap.add_argument("--sizes", type=int, nargs="+", default=DEFAULT_SIZES)
    args = ap.parse_args()
    summaries = []
    for size in args.sizes:
        man = prepare_one(size, Path(args.workload), Path(args.graph_root), Path(args.out_root))
        summaries.append({
            "nominal_passages": size,
            "exact_np_queries": man["counts"]["exact_np_queries"],
            "fallback_passage_queries": man["counts"]["fallback_passage_queries"],
            "queries": man["counts"]["queries"],
        })
        print(json.dumps({"stage": "seeds", **summaries[-1]}, sort_keys=True), flush=True)
    index = {
        "schema_version": "witness-scaling-query-ppr-seeds-index-v1",
        "ok": True,
        "summaries": summaries,
    }
    write_json(Path(args.out_root) / "query-ppr-seeds-index.json", index)
    print(json.dumps({"ok": True, "index": str(Path(args.out_root) / "query-ppr-seeds-index.json")}, sort_keys=True))


if __name__ == "__main__":
    main()
