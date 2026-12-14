#!/usr/bin/env python3
"""Compute untruncated tokenizer-length and truncation statistics for the sample.

This is analysis metadata, not part of timed embedding cost. It makes the
truncation caveat quantitative instead of leaving it as a vague warning.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import statistics
import sys
import time
from pathlib import Path

from transformers import AutoTokenizer


def quantiles(values):
    xs = sorted(float(x) for x in values)
    if not xs:
        return {"n": 0}
    n = len(xs)

    def q(p):
        if n == 1:
            return xs[0]
        pos = p * (n - 1)
        lo = int(math.floor(pos)); hi = int(math.ceil(pos))
        if lo == hi:
            return xs[lo]
        frac = pos - lo
        return xs[lo] * (1 - frac) + xs[hi] * frac

    return {
        "n": n, "min": xs[0], "p05": q(.05), "p25": q(.25), "p50": q(.5),
        "p75": q(.75), "p95": q(.95), "max": xs[-1], "mean": sum(xs) / n,
        "std_population": statistics.pstdev(xs) if n > 1 else 0.0,
    }


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def parse_spec(spec: str) -> dict:
    parts = spec.split("|", 3)
    if len(parts) != 4:
        raise ValueError("spec must be short_name|model_id|revision|path")
    return {"short_name": parts[0], "model_id": parts[1], "revision": parts[2], "path": os.path.expanduser(parts[3])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--embedding-spec", action="append", required=True)
    args = ap.parse_args()
    rows = []
    with open(args.sample, encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            if row.get("role") == "measurement":
                rows.append(row)
    rows.sort(key=lambda r: int(r["measurement_index"]))
    texts = [r["text"] for r in rows]
    outdir = Path(args.outdir)
    per_passage = {}
    model_stats = []
    # Tokenizer warnings about untruncated overlength inputs are expected; this
    # script intentionally counts those lengths rather than truncating them.
    logging.disable(logging.WARNING)
    for spec_s in args.embedding_spec:
        spec = parse_spec(spec_s)
        tok = AutoTokenizer.from_pretrained(spec["path"], local_files_only=True)
        max_len = int(getattr(tok, "model_max_length", 0) or 0)
        # SentenceTransformer snapshot max_seq_length is authoritative for encode;
        # read it from sentence_bert_config.json when present because HF tokenizer
        # model_max_length can be a very large sentinel in some repositories.
        sbc = Path(spec["path"]) / "sentence_bert_config.json"
        if sbc.exists():
            try:
                max_len = int(json.loads(sbc.read_text()).get("max_seq_length", max_len))
            except Exception:
                pass
        counts = []
        special = int(tok.num_special_tokens_to_add(pair=False))
        for text in texts:
            counts.append(len(tok.tokenize(text)) + special)
        over = [c > max_len for c in counts]
        truncated_counts = [min(c, max_len) for c in counts]
        for row, c, tc, is_over in zip(rows, counts, truncated_counts, over):
            rec = per_passage.setdefault(row["passage_id"], {
                "passage_id": row["passage_id"],
                "measurement_index": row["measurement_index"],
                "char_len": row["char_len"],
                "whitespace_tokens": row["whitespace_tokens"],
                "models": {},
            })
            rec["models"][spec["short_name"]] = {
                "tokens_untruncated_including_special": c,
                "tokens_after_model_truncation_including_special": tc,
                "would_truncate": is_over,
                "tokens_truncated_away": c - tc,
            }
        model_stats.append({
            **spec,
            "max_seq_length_used_by_sentence_transformer": max_len,
            "untruncated_tokens_including_special": quantiles(counts),
            "after_truncation_tokens_including_special": quantiles(truncated_counts),
            "passages_would_truncate": sum(over),
            "passages_would_truncate_fraction": sum(over) / len(over),
            "tokens_truncated_away_total": sum(c - tc for c, tc in zip(counts, truncated_counts)),
        })
    per_path = outdir / "tokenization-per-passage.jsonl"
    per_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = per_path.with_name(per_path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for pid in sorted(per_passage, key=lambda x: int(per_passage[x]["measurement_index"])):
            f.write(json.dumps(per_passage[pid], ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    os.replace(tmp, per_path)
    result = {
        "schema_version": "witness-ingestion-cost-tokenization-stats-v1",
        "created_epoch": time.time(),
        "sample": args.sample,
        "measurement_passages": len(rows),
        "counting_method": "AutoTokenizer.tokenize(text) token count plus tokenizer.num_special_tokens_to_add(pair=False); no truncation; compare with sentence_bert_config max_seq_length",
        "model_stats": model_stats,
        "per_passage_file": str(per_path),
    }
    out = outdir / "tokenization-stats.json"
    atomic_write_text(out, json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"tokenization_stats": str(out), "models": [(m["short_name"], m["passages_would_truncate"]) for m in model_stats]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
