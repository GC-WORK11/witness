#!/usr/bin/env python3
"""Acquire the pinned public HotpotQA train query parquet for workload seeds.

This script deliberately acquires only queries/train.parquet. It never downloads,
opens, or references any test split or any qrels file. The raw parquet remains in
benchmark/scaling/data/inputs so this benchmark-owned directory has complete
custody of its input; no SDK or shared benchmark file is modified.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import time
import urllib.request
from pathlib import Path

import pyarrow.parquet as pq

from scalinglib import SCALING_ROOT, sha256_file, write_json

DATASET_REPO = "CohereLabs/beir-embed-english-v3"
DATASET_REVISION = "f018922a46a51388348a307ec2fef28019a33026"
TRAIN_QUERIES_URL = (
    "https://huggingface.co/datasets/CohereLabs/beir-embed-english-v3/resolve/"
    f"{DATASET_REVISION}/hotpotqa/queries/train.parquet"
)
TRAIN_QUERIES_SHA256 = "00ee23b7ded32894a385ee61b6f113a49d1c9ce55ab5540185d1985304542240"


def download_atomic(url: str, dest: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmpname = tempfile.mkstemp(prefix=dest.name + ".", suffix=".tmp", dir=dest.parent)
    os.close(fd)
    try:
        with urllib.request.urlopen(url, timeout=180) as response, open(tmpname, "wb") as out:
            shutil.copyfileobj(response, out, length=1 << 22)
        os.replace(tmpname, dest)
    finally:
        if os.path.exists(tmpname):
            os.unlink(tmpname)
    return sha256_file(dest)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(SCALING_ROOT / "data" / "inputs" / "hotpotqa-queries-train.parquet"))
    ap.add_argument("--manifest", default=str(SCALING_ROOT / "data" / "inputs" / "train-queries-acquisition.json"))
    args = ap.parse_args()
    t0 = time.perf_counter()
    out = Path(args.out)
    if out.exists():
        got = sha256_file(out)
        if got == TRAIN_QUERIES_SHA256:
            action = "reused_exact"
        else:
            raise RuntimeError(f"existing train query parquet sha256 mismatch: expected {TRAIN_QUERIES_SHA256}, got {got}")
    else:
        got = download_atomic(TRAIN_QUERIES_URL, out)
        action = "downloaded_atomic"
        if got != TRAIN_QUERIES_SHA256:
            raise RuntimeError(f"downloaded train query parquet sha256 mismatch: expected {TRAIN_QUERIES_SHA256}, got {got}")

    # Validation intentionally reads only query id/text columns. The file also contains
    # public train embeddings; this harness does not use them for graph generation.
    pf = pq.ParquetFile(out)
    names = pf.schema_arrow.names
    if "_id" not in names or "text" not in names:
        raise RuntimeError(f"train query parquet lacks required columns: {names}")
    rows = pf.metadata.num_rows
    table = pf.read_row_group(0, columns=["_id", "text"]).slice(0, 2)
    probe = table.to_pydict()
    manifest = {
        "schema_version": "witness-scaling-train-query-acquisition-v1",
        "ok": True,
        "dataset": {
            "repo_id": DATASET_REPO,
            "repo_type": "dataset",
            "revision": DATASET_REVISION,
            "config": "hotpotqa",
            "path": "queries/train.parquet",
        },
        "url": TRAIN_QUERIES_URL,
        "output": {
            "path": str(out),
            "bytes": out.stat().st_size,
            "sha256": got,
        },
        "action": action,
        "row_count": rows,
        "columns_present": names,
        "probe_first_ids": probe.get("_id", []),
        "split_policy": {
            "queries_used": "train only",
            "test_accessed": False,
            "qrels_accessed": False,
            "reason": "train query text seeds the latency workload; no labels or relevance judgments are needed",
        },
        "seconds": time.perf_counter() - t0,
    }
    write_json(args.manifest, manifest)
    print(json.dumps({"ok": True, "rows": rows, "sha256": got, "manifest": args.manifest}, sort_keys=True))


if __name__ == "__main__":
    main()
