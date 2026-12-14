#!/usr/bin/env python3
"""Measure CPU ingestion cost for train-only HotpotQA passages.

Writes raw batch- and passage-level timing JSONL plus a measurement config.
Per-passage values for batched methods are explicitly batch-amortized: each
passage in a batch is assigned batch_elapsed / actual_batch_size. This avoids
fabricating per-item isolation inside a joint neural batch.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import platform
import re
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable

# Exact capitalized-phrase reference implementation copied in substance from
# benchmark/hotpotqa/generate_independent_graph.py lines 13-17. It is a
# reference point only; it is not spaCy and omits that script's title-map lookup.
CAPW = r"[A-Z][\w'’.\-]*"
CONN = r"(?:of|the|de|van|von|and|in|for|on|a|an|to|vs)"
PHRASE_RE = re.compile(r"(" + CAPW + r"(?:(?:\s+" + CONN + r")+\s+" + CAPW + r"|\s+" + CAPW + r"){0,7})")
STOP_SINGLE = {'I','A','An','The','In','On','At','It','He','She','His','Her','Its','Their','This','That','These','Those','As','By','For','From','With','After','Before','During','When','Where','While','However','But','And','Or','Not','No','Yes'}
JUNK = {'january','february','march','april','may','june','july','august','september','october','november','december'}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def rss_bytes() -> int | None:
    try:
        with open("/proc/self/statm", "r", encoding="ascii") as f:
            pages = int(f.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE")
    except Exception:
        return None


def now():
    return time.perf_counter(), time.process_time()


def elapsed_since(t0):
    wall = time.perf_counter() - t0[0]
    cpu = time.process_time() - t0[1]
    return wall, cpu


def chunks(items: list, size: int) -> Iterable[list]:
    for start in range(0, len(items), size):
        yield items[start:start + size]


def regex_extract(text: str) -> list[tuple[str, int, int]]:
    out = []
    for mt in PHRASE_RE.finditer(text):
        phr = mt.group(1).strip().rstrip('.,;:')
        if len(phr) < 3 or phr in STOP_SINGLE or phr.lower() in JUNK:
            continue
        out.append((phr, mt.start(1), mt.start(1) + len(phr)))
    return out


def load_sample(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    os.replace(tmp, path)


def command_output(argv: list[str], timeout=10) -> dict:
    try:
        r = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
        return {"argv": argv, "returncode": r.returncode, "stdout": r.stdout.strip(), "stderr": r.stderr.strip()}
    except Exception as e:
        return {"argv": argv, "error": repr(e)}


def base_output_row(passage: dict, method: dict, batch_row: dict, per_wall_s: float, per_cpu_s: float, extra: dict) -> dict:
    row = {
        "schema_version": "witness-ingestion-cost-passage-timing-v1",
        "run_id": method["run_id"],
        "method": method["method"],
        "method_family": method["method_family"],
        "timing_basis": method["timing_basis"],
        "passage_id": passage["passage_id"],
        "content_sha256": passage["content_sha256"],
        "measurement_index": passage["measurement_index"],
        "sample_index": passage["sample_index"],
        "title": passage["title"],
        "char_len": passage["char_len"],
        "utf8_bytes": passage["utf8_bytes"],
        "whitespace_tokens": passage["whitespace_tokens"],
        "batch_id": batch_row["batch_id"],
        "batch_size_actual": batch_row["batch_size_actual"],
        "wall_ms_per_passage": per_wall_s * 1000.0,
        "cpu_ms_per_passage": per_cpu_s * 1000.0,
    }
    row.update(extra)
    return row


def make_batch_row(method: dict, batch_id: int, batch: list[dict], wall_s: float, cpu_s: float, batch_order: str, extra=None) -> dict:
    row = {
        "schema_version": "witness-ingestion-cost-batch-timing-v1",
        "run_id": method["run_id"],
        "method": method["method"],
        "method_family": method["method_family"],
        "batch_id": batch_id,
        "batch_size_actual": len(batch),
        "batch_order": batch_order,
        "wall_seconds_batch": wall_s,
        "cpu_seconds_batch": cpu_s,
        "wall_ms_per_passage_batch_amortized": wall_s * 1000.0 / len(batch),
        "cpu_ms_per_passage_batch_amortized": cpu_s * 1000.0 / len(batch),
        "batch_char_total": sum(int(p["char_len"]) for p in batch),
        "batch_char_max": max(int(p["char_len"]) for p in batch),
        "batch_whitespace_token_total": sum(int(p["whitespace_tokens"]) for p in batch),
    }
    if extra:
        row.update(extra)
    return row


def measure_regex(rows: list[dict], batch_size: int):
    method = {
        "run_id": "regex_capitalized_phrase_reference_batch",
        "method": "regex_capitalized_phrase_reference",
        "method_family": "regex_reference_not_spacy",
        "timing_basis": "batch_amortized_per_passage",
        "batch_size_configured": batch_size,
        "implementation": "exact PHRASE_RE/STOP_SINGLE/JUNK filtering copied in substance from benchmark/hotpotqa/generate_independent_graph.py; title-map lookup and edge emission omitted",
    }
    passage_rows = []
    batch_rows = []
    for batch_id, batch in enumerate(chunks(rows, batch_size)):
        t0 = now()
        outputs = [regex_extract(p["text"]) for p in batch]
        wall, cpu = elapsed_since(t0)
        br = make_batch_row(method, batch_id, batch, wall, cpu, "sample_order")
        batch_rows.append(br)
        for p, out in zip(batch, outputs):
            surfaces = [x[0] for x in out]
            extra = {
                "output_count": len(out),
                "unique_output_count": len(set(surfaces)),
                "output_surface_chars_total": sum(len(x) for x in surfaces),
                "output_mean_surface_chars": (sum(len(x) for x in surfaces) / len(surfaces)) if surfaces else 0.0,
            }
            passage_rows.append(base_output_row(p, method, br, wall / len(batch), cpu / len(batch), extra))
    return method, batch_rows, passage_rows


def spacy_extract_doc(doc) -> list[tuple[str, int, int]]:
    # Materializing noun chunks is part of the measured extraction operation.
    return [(nc.text, nc.start_char, nc.end_char) for nc in doc.noun_chunks]


def spacy_extra(p, out, doc) -> dict:
    surfaces = [x[0] for x in out]
    return {
        "output_count": len(out),
        "unique_output_count": len(set(surfaces)),
        "output_surface_chars_total": sum(len(x) for x in surfaces),
        "output_mean_surface_chars": (sum(len(x) for x in surfaces) / len(surfaces)) if surfaces else 0.0,
        "spacy_token_count": len(doc),
        "spacy_sentence_count": len(list(doc.sents)),
    }


def measure_spacy_pipe(rows: list[dict], nlp, batch_size: int, variant: str):
    method = {
        "run_id": f"spacy_np_{variant}_pipe_batch",
        "method": f"spacy_np_{variant}_pipe",
        "method_family": "spacy_noun_chunks",
        "timing_basis": "batch_amortized_per_passage",
        "batch_size_configured": batch_size,
        "implementation": "spaCy nlp.pipe followed by materializing doc.noun_chunks as (text,start_char,end_char)",
        "spacy_pipe_components": list(nlp.pipe_names),
        "spacy_disabled_components": list(nlp.disabled),
    }
    passage_rows = []
    batch_rows = []
    for batch_id, batch in enumerate(chunks(rows, batch_size)):
        texts = [p["text"] for p in batch]
        t0 = now()
        docs = list(nlp.pipe(texts, batch_size=len(batch), n_process=1))
        outputs = [spacy_extract_doc(doc) for doc in docs]
        wall, cpu = elapsed_since(t0)
        br = make_batch_row(method, batch_id, batch, wall, cpu, "sample_order")
        batch_rows.append(br)
        for p, out, doc in zip(batch, outputs, docs):
            passage_rows.append(base_output_row(p, method, br, wall / len(batch), cpu / len(batch), spacy_extra(p, out, doc)))
    return method, batch_rows, passage_rows


def measure_spacy_single(rows: list[dict], nlp, variant: str):
    method = {
        "run_id": f"spacy_np_{variant}_single_call",
        "method": f"spacy_np_{variant}_single_call",
        "method_family": "spacy_noun_chunks",
        "timing_basis": "individual_passage_wall_and_process_cpu",
        "batch_size_configured": 1,
        "implementation": "one spaCy nlp(text) call per passage followed by materializing doc.noun_chunks as (text,start_char,end_char)",
        "spacy_pipe_components": list(nlp.pipe_names),
        "spacy_disabled_components": list(nlp.disabled),
    }
    passage_rows = []
    batch_rows = []
    for i, p in enumerate(rows):
        t0 = now()
        doc = nlp(p["text"])
        out = spacy_extract_doc(doc)
        wall, cpu = elapsed_since(t0)
        br = make_batch_row(method, i, [p], wall, cpu, "sample_order_single")
        batch_rows.append(br)
        passage_rows.append(base_output_row(p, method, br, wall, cpu, spacy_extra(p, out, doc)))
    return method, batch_rows, passage_rows


def embedding_order(rows: list[dict]) -> list[dict]:
    # SentenceTransformer.encode length-sorts all inputs by descending character
    # count before batching. Reproduce that ordering explicitly so raw batch
    # timings can be assigned honestly to the passages in each joint batch.
    return sorted(rows, key=lambda p: (-int(p["char_len"]), int(p["sample_index"])))


def measure_embedding(rows: list[dict], model, model_spec: dict, batch_size: int):
    method = {
        "run_id": "embedding_" + model_spec["short_name"] + "_sorted_batch",
        "method": "embedding_" + model_spec["short_name"],
        "method_family": "sentence_embedding",
        "timing_basis": "batch_amortized_per_passage",
        "batch_size_configured": batch_size,
        "implementation": "SentenceTransformer.encode on CPU, dynamic padding, length-sorted batches, float32 numpy output; tokenization, model-native pooling/normalization, and numpy conversion included in timed region",
        "model_id": model_spec["model_id"],
        "model_revision": model_spec["revision"],
        "model_path": model_spec["path"],
    }
    ordered = embedding_order(rows)
    passage_rows = []
    batch_rows = []
    for batch_id, batch in enumerate(chunks(ordered, batch_size)):
        texts = [p["text"] for p in batch]
        t0 = now()
        emb = model.encode(
            texts,
            batch_size=len(batch),
            show_progress_bar=False,
            output_value="sentence_embedding",
            precision="float32",
            convert_to_numpy=True,
            convert_to_tensor=False,
            device="cpu",
            normalize_embeddings=False,  # both measured models already end in sentence_transformers Normalize
        )
        wall, cpu = elapsed_since(t0)
        # Tokenize again outside the timed region only to record memory/input
        # statistics. This second tokenization is never included in measurements.
        features = model.preprocess(texts)
        token_counts = [int(x) for x in features["attention_mask"].sum(dim=1).tolist()]
        extra_batch = {
            "embedding_dim": int(emb.shape[1]),
            "embedding_bytes_per_passage_float32": int(emb.shape[1]) * 4,
            "batch_encoder_token_total_including_special_after_truncation": int(sum(token_counts)),
            "batch_encoder_token_max_after_truncation": int(max(token_counts)),
        }
        br = make_batch_row(method, batch_id, batch, wall, cpu, "descending_char_len_then_sample_index", extra_batch)
        batch_rows.append(br)
        for p, token_count, vec in zip(batch, token_counts, emb):
            extra = {
                "output_count": 1,
                "embedding_dim": int(emb.shape[1]),
                "embedding_bytes_float32": int(emb.shape[1]) * 4,
                "encoder_token_count_including_special_after_truncation": int(token_count),
                "embedding_l2_norm": float((vec.astype("float32") ** 2).sum() ** 0.5),
            }
            passage_rows.append(base_output_row(p, method, br, wall / len(batch), cpu / len(batch), extra))
    # Restore sample order within the output rows for convenient joining.
    passage_rows.sort(key=lambda r: int(r["measurement_index"]))
    return method, batch_rows, passage_rows


def warmup_regex(rows: list[dict]) -> None:
    for p in rows:
        regex_extract(p["text"])


def warmup_spacy(rows: list[dict], nlp, batch_size: int) -> None:
    for batch in chunks(rows, batch_size):
        for doc in nlp.pipe([p["text"] for p in batch], batch_size=len(batch), n_process=1):
            spacy_extract_doc(doc)


def warmup_embedding(rows: list[dict], model, batch_size: int) -> None:
    for batch in chunks(embedding_order(rows), batch_size):
        model.encode(
            [p["text"] for p in batch],
            batch_size=len(batch),
            show_progress_bar=False,
            output_value="sentence_embedding",
            precision="float32",
            convert_to_numpy=True,
            convert_to_tensor=False,
            device="cpu",
            normalize_embeddings=False,  # both measured models already end in sentence_transformers Normalize
        )


def collect_environment(torch_mod, versions: dict, args) -> dict:
    env_keys = ["OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "BLIS_NUM_THREADS", "RAYON_NUM_THREADS", "TOKENIZERS_PARALLELISM"]
    affinity = None
    try:
        affinity = sorted(os.sched_getaffinity(0))
    except Exception:
        pass
    return {
        "python": {"executable": sys.executable, "version": sys.version, "implementation": platform.python_implementation()},
        "platform": {"platform": platform.platform(), "machine": platform.machine(), "system": platform.system(), "release": platform.release()},
        "cpu": {
            "lscpu": command_output(["sh", "-c", "lscpu | sed -n '1,40p'"]),
            "os_cpu_count": os.cpu_count(),
            "sched_affinity_cpus": affinity,
            "sched_affinity_count": len(affinity) if affinity else None,
        },
        "memory": {
            "free_h": command_output(["free", "-h"]),
            "process_rss_bytes_at_config_capture": rss_bytes(),
            "process_peak_rss_bytes_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
        },
        "thread_settings": {
            "environment": {k: os.environ.get(k) for k in env_keys},
            "torch_num_threads": torch_mod.get_num_threads(),
            "torch_num_interop_threads": torch_mod.get_num_interop_threads(),
            "torch_threads_requested": args.torch_threads,
            "torch_interop_threads_requested": args.torch_interop_threads,
            "spacy_n_process": 1,
            "measurement_interpretation": (
                "single-process/single-intra-op-thread CPU measurement; process CPU time is also recorded so multithreaded CPU consumption would be visible"
                if args.torch_threads == 1 and args.torch_interop_threads == 1
                else f"single-process measurement with torch_num_threads={args.torch_threads} and torch_num_interop_threads={args.torch_interop_threads}; process CPU time aggregates all threads and can include multithread coordination/waiting as well as useful work"
            ),
        },
        "package_versions": versions,
        "device": "cpu",
    }


def parse_embedding_spec(spec: str) -> dict:
    # short_name|model_id|revision|path
    parts = spec.split("|", 3)
    if len(parts) != 4:
        raise ValueError("embedding spec must be short_name|model_id|revision|path")
    short, mid, rev, path = parts
    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"embedding model snapshot does not exist: {p}")
    return {"short_name": short, "model_id": mid, "revision": rev, "path": str(p)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", required=True)
    ap.add_argument("--sample-manifest", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--run-label", required=True)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--torch-threads", type=int, default=1)
    ap.add_argument("--torch-interop-threads", type=int, default=1)
    ap.add_argument("--max-measurement", type=int, default=0, help="0 means all measurement rows")
    ap.add_argument("--embedding-spec", action="append", required=True, help="short_name|model_id|revision|snapshot_path; repeatable")
    ap.add_argument("--skip-spacy-full", action="store_true")
    ap.add_argument("--skip-spacy-single", action="store_true")
    args = ap.parse_args()

    # Fix numerical-library threading before importing NumPy/PyTorch/spaCy.
    os.environ["OMP_NUM_THREADS"] = str(args.torch_threads)
    os.environ["OPENBLAS_NUM_THREADS"] = str(args.torch_threads)
    os.environ["MKL_NUM_THREADS"] = str(args.torch_threads)
    os.environ["NUMEXPR_NUM_THREADS"] = str(args.torch_threads)
    os.environ["VECLIB_MAXIMUM_THREADS"] = str(args.torch_threads)
    os.environ["BLIS_NUM_THREADS"] = str(args.torch_threads)
    os.environ["RAYON_NUM_THREADS"] = str(args.torch_threads)
    # Force, not merely default: otherwise fast batch tokenization can use a
    # hidden Rayon thread pool and violate the disclosed thread budget.
    os.environ["TOKENIZERS_PARALLELISM"] = "false"

    import numpy as np
    import pyarrow
    import spacy
    import torch
    import transformers
    import sentence_transformers as st_mod
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(args.torch_threads)
    torch.set_num_interop_threads(args.torch_interop_threads)

    started_epoch = time.time()
    sample_path = Path(args.sample)
    manifest_path = Path(args.sample_manifest)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    all_rows = load_sample(sample_path)
    warmup_rows = [r for r in all_rows if r["role"] == "warmup"]
    measurement_rows = [r for r in all_rows if r["role"] == "measurement"]
    measurement_rows.sort(key=lambda r: int(r["measurement_index"]))
    if args.max_measurement and args.max_measurement > 0:
        measurement_rows = measurement_rows[:args.max_measurement]
    if not measurement_rows:
        raise ValueError("no measurement rows")
    if not warmup_rows:
        raise ValueError("no warm-up rows")

    versions = {
        "numpy": np.__version__,
        "pyarrow": pyarrow.__version__,
        "spacy": spacy.__version__,
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "sentence_transformers": st_mod.__version__,
    }

    methods = []
    batch_rows_all = []
    passage_rows_all = []
    load_records = []

    # Regex reference first: tiny compute, no model load.
    regex_rss0 = rss_bytes()
    warmup_regex(warmup_rows)
    method, brs, prs = measure_regex(measurement_rows, args.batch_size)
    method.update({"warmup_passages": len(warmup_rows), "load_seconds": 0.0, "rss_bytes_before_measurement": regex_rss0, "rss_bytes_after_measurement": rss_bytes()})
    methods.append(method); batch_rows_all.extend(brs); passage_rows_all.extend(prs)
    gc.collect()

    # spaCy minimal pipeline: keep only components needed for POS/dependency
    # analysis supporting noun_chunks. NER and lemmatization are not needed for
    # noun chunks and are disabled in the primary extraction measurement.
    tload0 = now()
    nlp_min = spacy.load("en_core_web_sm", disable=["ner", "lemmatizer"])
    load_wall, load_cpu = elapsed_since(tload0)
    spacy_meta = dict(nlp_min.meta)
    load_records.append({"model": "en_core_web_sm", "variant": "minimal_for_noun_chunks", "load_wall_seconds": load_wall, "load_cpu_seconds": load_cpu, "meta": spacy_meta})
    warmup_spacy(warmup_rows, nlp_min, args.batch_size)
    method, brs, prs = measure_spacy_pipe(measurement_rows, nlp_min, args.batch_size, "minimal")
    method.update({"warmup_passages": len(warmup_rows), "load_seconds": load_wall, "spacy_model_meta": spacy_meta, "rss_bytes_after_measurement": rss_bytes()})
    methods.append(method); batch_rows_all.extend(brs); passage_rows_all.extend(prs)

    if not args.skip_spacy_single:
        method, brs, prs = measure_spacy_single(measurement_rows, nlp_min, "minimal")
        method.update({"warmup_passages": len(warmup_rows), "load_seconds": 0.0, "spacy_model_meta": spacy_meta, "rss_bytes_after_measurement": rss_bytes()})
        methods.append(method); batch_rows_all.extend(brs); passage_rows_all.extend(prs)
    del nlp_min
    gc.collect()

    if not args.skip_spacy_full:
        tload0 = now()
        nlp_full = spacy.load("en_core_web_sm")
        load_wall, load_cpu = elapsed_since(tload0)
        full_meta = dict(nlp_full.meta)
        load_records.append({"model": "en_core_web_sm", "variant": "full_default", "load_wall_seconds": load_wall, "load_cpu_seconds": load_cpu, "meta": full_meta})
        warmup_spacy(warmup_rows, nlp_full, args.batch_size)
        method, brs, prs = measure_spacy_pipe(measurement_rows, nlp_full, args.batch_size, "full_default")
        method.update({"warmup_passages": len(warmup_rows), "load_seconds": load_wall, "spacy_model_meta": full_meta, "rss_bytes_after_measurement": rss_bytes()})
        methods.append(method); batch_rows_all.extend(brs); passage_rows_all.extend(prs)
        del nlp_full
        gc.collect()

    # Embedding models. Paths are local snapshots discovered before any download;
    # local_files_only prevents accidental network fetches during measurement.
    for spec_str in args.embedding_spec:
        spec = parse_embedding_spec(spec_str)
        tload0 = now()
        model = SentenceTransformer(spec["path"], device="cpu", local_files_only=True)
        load_wall, load_cpu = elapsed_since(tload0)
        model_facts = {
            "max_seq_length": int(model.max_seq_length),
            "embedding_dimension": int(model.get_embedding_dimension()) if hasattr(model, "get_embedding_dimension") else int(model.get_sentence_embedding_dimension()),
            "modules": [type(m).__name__ for m in model._modules.values()] if hasattr(model, "_modules") else None,
            "device": str(model.device),
        }
        load_records.append({"model": spec["model_id"], "short_name": spec["short_name"], "revision": spec["revision"], "path": spec["path"], "load_wall_seconds": load_wall, "load_cpu_seconds": load_cpu, "facts": model_facts})
        warmup_embedding(warmup_rows, model, args.batch_size)
        method, brs, prs = measure_embedding(measurement_rows, model, spec, args.batch_size)
        method.update({"warmup_passages": len(warmup_rows), "load_seconds": load_wall, "model_facts": model_facts, "rss_bytes_after_measurement": rss_bytes()})
        methods.append(method); batch_rows_all.extend(brs); passage_rows_all.extend(prs)
        del model
        gc.collect()

    passage_path = outdir / "passage-timings.jsonl"
    batch_path = outdir / "batch-timings.jsonl"
    write_jsonl(passage_path, passage_rows_all)
    write_jsonl(batch_path, batch_rows_all)

    config = {
        "schema_version": "witness-ingestion-cost-measurement-config-v1",
        "run_label": args.run_label,
        "started_epoch": started_epoch,
        "finished_epoch": time.time(),
        "argv": sys.argv,
        "sample": {"path": str(sample_path), "sha256": sha256_file(sample_path), "bytes": sample_path.stat().st_size},
        "sample_manifest": {"path": str(manifest_path), "sha256": sha256_file(manifest_path), "bytes": manifest_path.stat().st_size},
        "measurement_passages": len(measurement_rows),
        "warmup_passages_per_method": len(warmup_rows),
        "batch_size": args.batch_size,
        "embedding_batch_order": "descending character length, then sample_index, reproducing SentenceTransformer.encode's length sorting so joint-batch costs can be attributed",
        "extraction_batch_order": "measurement sample order",
        "methods": methods,
        "model_load_records": load_records,
        "outputs": {
            "passage_timings": {"path": str(passage_path), "bytes": passage_path.stat().st_size, "sha256": sha256_file(passage_path), "rows": len(passage_rows_all)},
            "batch_timings": {"path": str(batch_path), "bytes": batch_path.stat().st_size, "sha256": sha256_file(batch_path), "rows": len(batch_rows_all)},
        },
        "environment": collect_environment(torch, versions, args),
        "timing_semantics": {
            "wall_ms_per_passage": "for batch methods, batch wall time divided equally by actual batch size; for single-call methods, individual wall time",
            "cpu_ms_per_passage": "same basis using time.process_time, which aggregates CPU consumed by all threads in the process",
            "excluded": "model/package download, installation, one-time model loading, warm-up input rows, output-file writing, graph edge assembly, index construction, storage serialization, network/API latency",
            "included_spacy": "spaCy tokenization/POS/dependency pipeline required for noun_chunks plus materialization of noun-chunk text and character spans; NER/lemmatizer disabled in minimal variant",
            "included_embedding": "tokenization, CPU forward pass, pooling/normalization, and conversion of float32 embeddings to numpy rows",
        },
        "leakage_controls": {
            "sample_manifest_columns_read": ["context"],
            "test_accessed": False,
            "validation_accessed": False,
            "qrels_accessed": False,
        },
    }
    config_path = outdir / "measurement-config.json"
    atomic_write_text(config_path, json.dumps(config, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "outdir": str(outdir),
        "passage_rows": len(passage_rows_all),
        "batch_rows": len(batch_rows_all),
        "config": str(config_path),
        "config_sha256": sha256_file(config_path),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
