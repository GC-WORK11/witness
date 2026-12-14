#!/usr/bin/env python3
"""Build the deterministic nested HotpotQA passage sample used for scaling.

Sample construction is uniform without replacement over the canonical corpus row
universe, using the first N smallest SHA-256 selection keys. The key depends only
on a public domain string and the canonical corpus ordinal, never on labels,
qrels, dev/test queries, or corpus content. Because ranks are assigned by the
same key order, the 1k/10k/50k/100k passage samples are exact nested prefixes.

The scan reads only _id/title/text columns. It does not read embeddings and it
never opens queries/test or any qrels file.
"""
from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import multiprocessing as mp
import os
import time
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from scalinglib import (
    SCALING_ROOT,
    file_record,
    open_zst_text_write,
    sha256_file,
    write_json,
    write_jsonl_row,
)

CORPUS_SHA256 = {
    "0000.parquet": "6462fc6e8349973a744bfd55e297d4f9f7008810cb0f9de918c6360893d624f7",
    "0001.parquet": "177e1ddf749554d9bed2b684fa4a4c224f2af574a5af0ec573eea72a10afa0bd",
    "0002.parquet": "fa91f45cd0658187b820605b027961db9943d84b709c4ff42233e73b3cda224d",
    "0003.parquet": "93004a92651cd257ff61b8f44be2517c2b0277fb5fb32656ea8dc6acfc7a18fc",
    "0004.parquet": "4487d87e34fb28f450dd41d6f359fb55afd392d1d4a5c252ab49263d74d9f9b1",
    "0005.parquet": "48d3181044f29bf4ffecd519851de14f0b3ce60e7c67db5b50889b3747d510f4",
}
SELECTION_DOMAIN = "witness-scaling-hotpotqa-passage-sample-v1"
EXPECTED_CORPUS_ROWS = 5_233_329


def selection_key(ordinal: int) -> bytes:
    h = hashlib.sha256()
    h.update(SELECTION_DOMAIN.encode("utf-8"))
    h.update(b"\0")
    h.update(ordinal.to_bytes(8, "little", signed=False))
    return h.digest()


def corpus_paths(base: Path) -> list[Path]:
    paths = sorted((base / "corpus").glob("*.parquet"))
    if [p.name for p in paths] != sorted(CORPUS_SHA256):
        raise RuntimeError(f"expected corpus shards {sorted(CORPUS_SHA256)}, got {[p.name for p in paths]}")
    return paths


def collect_metadata(base: Path) -> tuple[list[dict[str, Any]], int]:
    tasks: list[dict[str, Any]] = []
    ordinal = 0
    for shard, path in enumerate(corpus_paths(base)):
        pf = pq.ParquetFile(path)
        for rg in range(pf.metadata.num_row_groups):
            rows = pf.metadata.row_group(rg).num_rows
            tasks.append({
                "shard": shard,
                "shard_path": str(path),
                "shard_name": path.name,
                "row_group": rg,
                "global_start": ordinal,
                "rows": rows,
            })
            ordinal += rows
    return tasks, ordinal


def choose_sample_ordinals(total_rows: int, max_passages: int) -> tuple[list[int], dict[int, int]]:
    if max_passages > total_rows:
        raise RuntimeError(f"requested {max_passages} passages from only {total_rows} corpus rows")
    selected = heapq.nsmallest(max_passages, range(total_rows), key=selection_key)
    # nsmallest returns ascending key order. That random-key order is the nested sample order.
    rank_by_ordinal = {ordinal: rank for rank, ordinal in enumerate(selected)}
    return selected, rank_by_ordinal


_SELECTED: dict[int, int] | None = None


def init_worker(selected: dict[int, int]) -> None:
    global _SELECTED
    _SELECTED = selected


def scan_row_group(task: dict[str, Any]) -> dict[str, Any]:
    if _SELECTED is None:
        raise RuntimeError("worker not initialized")
    pf = pq.ParquetFile(task["shard_path"])
    table = pf.read_row_group(task["row_group"], columns=["_id", "title", "text"])
    ids = table.column("_id").to_pylist()
    titles = table.column("title").to_pylist()
    texts = table.column("text").to_pylist()
    rows: list[dict[str, Any]] = []
    null_rows = 0
    for row_in_group, (passage_id, title, text) in enumerate(zip(ids, titles, texts)):
        ordinal = task["global_start"] + row_in_group
        rank = _SELECTED.get(ordinal)
        if rank is None:
            continue
        if not isinstance(passage_id, str) or not isinstance(title, str) or not isinstance(text, str):
            null_rows += 1
            continue
        rows.append({
            "corpus_ordinal": ordinal,
            "passage_id": passage_id,
            "row_group": task["row_group"],
            "row_in_group": row_in_group,
            "sample_rank": rank,
            "shard": task["shard"],
            "text": text,
            "title": title,
        })
    return {
        "rows": rows,
        "row_count": len(ids),
        "selected_count": len(rows),
        "null_selected_rows": null_rows,
        "row_group": task["row_group"],
        "shard": task["shard"],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=str(Path(__file__).resolve().parents[3] / "data" / "beir-cohere" / "hotpotqa-src" / "hotpotqa"))
    ap.add_argument("--out-dir", default=str(SCALING_ROOT / "data" / "sample"))
    ap.add_argument("--max-passages", type=int, default=100_000)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--expected-corpus-rows", type=int, default=EXPECTED_CORPUS_ROWS)
    args = ap.parse_args()
    t0 = time.perf_counter()
    base = Path(args.base)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    metadata_t0 = time.perf_counter()
    tasks, total_rows = collect_metadata(base)
    metadata_seconds = time.perf_counter() - metadata_t0
    if total_rows != args.expected_corpus_rows:
        raise RuntimeError(f"corpus row count {total_rows}; expected {args.expected_corpus_rows}")
    selection_t0 = time.perf_counter()
    selected_ordinals, rank_by_ordinal = choose_sample_ordinals(total_rows, args.max_passages)
    selection_seconds = time.perf_counter() - selection_t0

    scan_t0 = time.perf_counter()
    all_rows: list[dict[str, Any]] = []
    null_selected = 0
    row_groups_done = 0
    ctx = mp.get_context("fork")
    with ctx.Pool(args.workers, initializer=init_worker, initargs=(rank_by_ordinal,)) as pool:
        for result in pool.imap_unordered(scan_row_group, tasks, chunksize=1):
            row_groups_done += 1
            null_selected += result["null_selected_rows"]
            all_rows.extend(result["rows"])
            if row_groups_done % 50 == 0 or row_groups_done == len(tasks):
                print(json.dumps({
                    "stage": "scan",
                    "row_groups_done": row_groups_done,
                    "row_groups_total": len(tasks),
                    "rows_selected": len(all_rows),
                    "elapsed_seconds": round(time.perf_counter() - scan_t0, 3),
                }, sort_keys=True), flush=True)
    scan_seconds = time.perf_counter() - scan_t0
    if null_selected:
        raise RuntimeError(f"{null_selected} selected rows had null/non-string id/title/text")
    if len(all_rows) != args.max_passages:
        raise RuntimeError(f"selected {len(all_rows)} rows; expected {args.max_passages}")
    if len({r["passage_id"] for r in all_rows}) != len(all_rows):
        raise RuntimeError("duplicate passage_id in selected sample")
    if len({r["corpus_ordinal"] for r in all_rows}) != len(all_rows):
        raise RuntimeError("duplicate corpus ordinal in selected sample")
    all_rows.sort(key=lambda r: r["sample_rank"])
    if [r["corpus_ordinal"] for r in all_rows] != selected_ordinals:
        raise RuntimeError("scan rows do not reproduce deterministic selection order")

    sample_path = out_dir / f"passage-sample-{args.max_passages}.jsonl.zst"
    index_path = out_dir / f"passage-sample-index-{args.max_passages}.csv.zst"
    sample_tmp = sample_path.with_name(sample_path.name + ".tmp")
    index_tmp = index_path.with_name(index_path.name + ".tmp")
    for p in (sample_tmp, index_tmp):
        if p.exists():
            p.unlink()
    with open_zst_text_write(sample_tmp) as f:
        for row in all_rows:
            write_jsonl_row(f, row)
    os.replace(sample_tmp, sample_path)
    with open_zst_text_write(index_tmp) as f:
        f.write("sample_rank,corpus_ordinal,passage_id,shard,row_group,row_in_group\n")
        for row in all_rows:
            f.write(
                f"{row['sample_rank']},{row['corpus_ordinal']},{row['passage_id']},"
                f"{row['shard']},{row['row_group']},{row['row_in_group']}\n"
            )
    os.replace(index_tmp, index_path)

    manifest = {
        "schema_version": "witness-scaling-passage-sample-v1",
        "ok": True,
        "selection": {
            "method": "uniform without replacement: first N canonical corpus ordinals ordered by ascending SHA256(domain || NUL || little-endian uint64 ordinal)",
            "domain": SELECTION_DOMAIN,
            "max_passages": args.max_passages,
            "nested_prefix_property": "passages at sample_rank 0..N-1 are the nominal N-passage corpus for every supported N",
            "uses_qrels": False,
            "uses_test_split": False,
            "uses_train_split": False,
            "uses_corpus_passages_only": True,
        },
        "canonical_corpus_order": "shard filename order 0000..0005, then parquet row-group order, then row order",
        "corpus": {
            "base": str(base),
            "rows": total_rows,
            "row_groups": len(tasks),
            "shard_sha256_expected": CORPUS_SHA256,
            "hash_validation": "hashes are the pinned acquisition hashes validated by benchmark/hotpotqa/acquire_hotpotqa_inputs.py before this harness ran; this scan reads the same local paths",
            "columns_read": ["_id", "title", "text"],
            "columns_not_read": ["emb", "metadata"],
        },
        "artifacts": {
            "passage_sample_jsonl_zst": file_record(sample_path, root=SCALING_ROOT),
            "passage_sample_index_csv_zst": file_record(index_path, root=SCALING_ROOT),
        },
        "selected_rows": len(all_rows),
        "unique_passage_ids": len({r["passage_id"] for r in all_rows}),
        "selected_corpus_ordinals_first10": [r["corpus_ordinal"] for r in all_rows[:10]],
        "selected_corpus_ordinals_last10": [r["corpus_ordinal"] for r in all_rows[-10:]],
        "null_selected_rows": null_selected,
        "workers": args.workers,
        "seconds": {
            "metadata": metadata_seconds,
            "selection": selection_seconds,
            "scan": scan_seconds,
            "total_including_write": time.perf_counter() - t0,
        },
    }
    manifest_path = out_dir / "passage-sample-manifest.json"
    write_json(manifest_path, manifest)
    print(json.dumps({
        "ok": True,
        "rows": len(all_rows),
        "sample_sha256": sha256_file(sample_path),
        "manifest": str(manifest_path),
        "seconds": manifest["seconds"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
