#!/usr/bin/env python3
"""Extract deterministic noun-phrase sets for every sampled passage."""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time
from pathlib import Path
from typing import Any, Iterable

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


def chunks(rows: Iterable[dict[str, Any]], size: int) -> Iterable[list[dict[str, Any]]]:
    buf: list[dict[str, Any]] = []
    for row in rows:
        buf.append(row)
        if len(buf) == size:
            yield buf
            buf = []
    if buf:
        yield buf


def init_worker() -> None:
    # Load the tagger once per worker and fail early if runtime data is absent.
    from np_extract import extraction_probe

    extraction_probe()


def process_chunk(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from np_extract import extract_passage_noun_phrases

    out = []
    for row in rows:
        nps = extract_passage_noun_phrases(row["title"], row["text"])
        out.append({
            "np_count": len(nps),
            "nps": nps,
            "passage_id": row["passage_id"],
            "sample_rank": row["sample_rank"],
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", default=str(SCALING_ROOT / "data" / "sample" / "passage-sample-100000.jsonl.zst"))
    ap.add_argument("--out-dir", default=str(SCALING_ROOT / "data" / "nps"))
    ap.add_argument("--out-name", default="passage-nps-100000.jsonl.zst")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--chunk-size", type=int, default=128)
    args = ap.parse_args()
    t0 = time.perf_counter()
    sample_path = Path(args.sample)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not sample_path.exists():
        raise FileNotFoundError(sample_path)

    # Validate runtime extraction before forking.
    from np_extract import EXTRACTION_CONFIG, extraction_probe
    import nltk

    probe = extraction_probe()

    out_path = out_dir / args.out_name
    tmp_path = out_path.with_name(out_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    rows_written = 0
    np_counts: list[int] = []
    empty_passages = 0
    unique_nps: set[str] = set()
    extraction_t0 = time.perf_counter()
    ctx = mp.get_context("fork")
    with open_zst_text_write(tmp_path) as out:
        with ctx.Pool(args.workers, initializer=init_worker) as pool:
            work = chunks(iter_jsonl_zst(sample_path), args.chunk_size)
            for chunk_rows in pool.imap(process_chunk, work, chunksize=1):
                for row in chunk_rows:
                    if row["sample_rank"] != rows_written:
                        raise RuntimeError(
                            f"extraction ordering violation: expected sample_rank {rows_written}, got {row['sample_rank']}"
                        )
                    write_jsonl_row(out, row)
                    rows_written += 1
                    np_counts.append(row["np_count"])
                    if row["np_count"] == 0:
                        empty_passages += 1
                    unique_nps.update(row["nps"])
                if rows_written % 10000 < args.chunk_size:
                    print(json.dumps({
                        "stage": "extract",
                        "passages_done": rows_written,
                        "elapsed_seconds": round(time.perf_counter() - extraction_t0, 3),
                    }, sort_keys=True), flush=True)
    os.replace(tmp_path, out_path)
    extraction_seconds = time.perf_counter() - extraction_t0
    if rows_written == 0:
        raise RuntimeError("no passages extracted")

    manifest = {
        "schema_version": "witness-scaling-passage-np-extraction-v1",
        "ok": True,
        "input": file_record(sample_path, root=SCALING_ROOT),
        "output": file_record(out_path, root=SCALING_ROOT),
        "rows_written": rows_written,
        "unique_normalized_nps_observed_in_100k": len(unique_nps),
        "empty_passages": empty_passages,
        "np_count_per_passage": summarize_distribution(np_counts),
        "workers": args.workers,
        "chunk_size": args.chunk_size,
        "nltk_version": nltk.__version__,
        "extraction_config": EXTRACTION_CONFIG,
        "validation_probe": probe,
        "split_policy": {
            "uses_qrels": False,
            "uses_test_split": False,
            "input": "deterministic corpus passage sample only",
        },
        "seconds": {
            "extraction": extraction_seconds,
            "total": time.perf_counter() - t0,
        },
    }
    manifest_path = out_dir / "passage-nps-manifest.json"
    write_json(manifest_path, manifest)
    print(json.dumps({
        "ok": True,
        "rows": rows_written,
        "unique_nps": len(unique_nps),
        "output_sha256": sha256_file(out_path),
        "manifest": str(manifest_path),
        "seconds": manifest["seconds"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
