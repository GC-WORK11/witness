#!/usr/bin/env python3
"""Build the fixed train-only query workload used for PPR latency measurement."""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import pyarrow.parquet as pq

from np_extract import EXTRACTION_CONFIG, extract_noun_phrases, extraction_probe
from scalinglib import (
    SCALING_ROOT,
    file_record,
    open_zst_text_write,
    sha256_file,
    stable_digest,
    summarize_distribution,
    write_json,
    write_jsonl_row,
)

QUERY_SELECTION_DOMAIN = "witness-scaling-hotpotqa-train-query-workload-v1"


def query_key(query_id: str) -> bytes:
    return stable_digest(query_id, domain=QUERY_SELECTION_DOMAIN)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train-queries", default=str(SCALING_ROOT / "data" / "inputs" / "hotpotqa-queries-train.parquet"))
    ap.add_argument("--out-dir", default=str(SCALING_ROOT / "data" / "workload"))
    ap.add_argument("--warmup-count", type=int, default=16)
    ap.add_argument("--measure-count", type=int, default=128)
    args = ap.parse_args()
    t0 = time.perf_counter()
    in_path = Path(args.train_queries)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    total_needed = args.warmup_count + args.measure_count
    table = pq.read_table(in_path, columns=["_id", "text"])
    qids = table.column("_id").to_pylist()
    texts = table.column("text").to_pylist()
    if len(qids) != len(set(qids)):
        raise RuntimeError("duplicate train query ids")
    if len(qids) < total_needed:
        raise RuntimeError(f"only {len(qids)} train queries available for workload of {total_needed}")
    keyed = sorted((query_key(qid), pos, qid, text) for pos, (qid, text) in enumerate(zip(qids, texts)))
    selected = keyed[:total_needed]
    probe = extraction_probe()

    out_path = out_dir / "train-query-workload.jsonl.zst"
    tmp_path = out_path.with_name(out_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    np_counts = []
    with open_zst_text_write(tmp_path) as out:
        for selection_rank, (_key, train_row_order, qid, text) in enumerate(selected):
            nps = extract_noun_phrases(text)
            role = "warmup" if selection_rank < args.warmup_count else "measure"
            measurement_index = selection_rank - args.warmup_count if role == "measure" else selection_rank
            row = {
                "measurement_index": measurement_index,
                "np_count": len(nps),
                "nps": nps,
                "query_id": qid,
                "role": role,
                "selection_rank": selection_rank,
                "text": text,
                "train_row_order": train_row_order,
            }
            write_jsonl_row(out, row)
            np_counts.append(len(nps))
    os.replace(tmp_path, out_path)
    manifest = {
        "schema_version": "witness-scaling-query-workload-v1",
        "ok": True,
        "split_policy": {
            "queries": "train only",
            "test_accessed": False,
            "qrels_accessed": False,
            "qrels_used_for_selection": False,
        },
        "selection": {
            "method": "sort train query ids by SHA256(domain || NUL || query_id), take prefix, execute in that deterministic order",
            "domain": QUERY_SELECTION_DOMAIN,
            "train_rows": len(qids),
            "warmup_count": args.warmup_count,
            "measure_count": args.measure_count,
            "columns_read": ["_id", "text"],
            "columns_not_read": ["emb"],
        },
        "input": file_record(in_path, root=SCALING_ROOT),
        "output": file_record(out_path, root=SCALING_ROOT),
        "np_count_per_query": summarize_distribution(np_counts),
        "nltk_extraction_config": EXTRACTION_CONFIG,
        "validation_probe": probe,
        "seconds": time.perf_counter() - t0,
    }
    manifest_path = out_dir / "train-query-workload-manifest.json"
    write_json(manifest_path, manifest)
    print(json.dumps({
        "ok": True,
        "queries": total_needed,
        "output_sha256": sha256_file(out_path),
        "manifest": str(manifest_path),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
