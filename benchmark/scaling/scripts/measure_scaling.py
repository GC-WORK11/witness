#!/usr/bin/env python3
"""Run the scaling measurement matrix in fresh child processes.

The parent owns process isolation, GNU-time peak-RSS measurement, environment
capture, production-module polling/stability checks, and fail-open partial-result
reporting. It never extrapolates missing cells.
"""
from __future__ import annotations

import argparse
import csv
import importlib.metadata
import json
import os
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scalinglib import (
    REPO_ROOT,
    SCALING_ROOT,
    file_record,
    load_json,
    sha256_file,
    write_json,
)

DEFAULT_SIZES = [1000, 10000, 50000, 100000]
IMPLEMENTATIONS = ["scipy-precomputed-csr", "witness-fusion"]
FUSION_PATH = REPO_ROOT / "witness-sdk" / "witness" / "fusion.py"


def fusion_state() -> dict[str, Any]:
    if not FUSION_PATH.exists():
        return {"exists": False}
    st = FUSION_PATH.stat()
    return {
        "exists": True,
        "sha256": sha256_file(FUSION_PATH),
        "bytes": st.st_size,
        "mtime_epoch": st.st_mtime,
    }


def wait_for_fusion(timeout_seconds: float, stable_seconds: float, poll_seconds: float) -> dict[str, Any]:
    """Poll for witness-sdk/witness/fusion.py and require hash stability."""
    start = time.monotonic()
    deadline = start + timeout_seconds
    last_state = fusion_state()
    last_change = time.monotonic()
    polls = 1
    while True:
        now = time.monotonic()
        state = fusion_state()
        if state != last_state:
            last_state = state
            last_change = now
        stable_for = now - last_change if state.get("exists") else 0.0
        if state.get("exists") and stable_for >= stable_seconds:
            return {
                "status": "stable",
                "state": state,
                "polls": polls,
                "wait_seconds": now - start,
                "stable_for_seconds": stable_for,
            }
        if now >= deadline:
            return {
                "status": "absent-timeout" if not state.get("exists") else "unstable-timeout",
                "state": state,
                "polls": polls,
                "wait_seconds": now - start,
                "stable_for_seconds": stable_for,
            }
        time.sleep(min(poll_seconds, max(0.1, deadline - now)))
        polls += 1


def first_matching_line(path: Path, prefix: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith(prefix):
                    return line.strip()
    except OSError:
        return None
    return None


def collect_environment() -> dict[str, Any]:
    cpu_model = None
    cpu_count = os.cpu_count()
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu_model = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    mem_total_kib = None
    mem_available_kib = None
    try:
        with open("/proc/meminfo", "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    mem_total_kib = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    mem_available_kib = int(line.split()[1])
    except OSError:
        pass
    loadavg = None
    try:
        loadavg = list(os.getloadavg())
    except OSError:
        pass
    top_processes = []
    try:
        proc = subprocess.run(
            ["ps", "-eo", "pid=,comm=,rss=,pcpu=", "--sort=-rss"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines()[:10]:
                parts = line.split()
                if len(parts) == 4:
                    top_processes.append({
                        "pid": int(parts[0]),
                        "comm": parts[1],
                        "rss_kib": int(parts[2]),
                        "pcpu": float(parts[3]),
                    })
    except Exception:
        top_processes = []
    versions = {}
    for package in ["numpy", "scipy", "pyarrow", "zstandard", "nltk", "witness-graph-sdk", "selfgraph"]:
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    thread_env = {k: os.environ.get(k) for k in [
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "BLIS_NUM_THREADS",
        "PYTHONHASHSEED",
    ]}
    git_head = None
    try:
        proc = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        if proc.returncode == 0:
            git_head = proc.stdout.strip()
    except Exception:
        pass
    return {
        "schema_version": "witness-scaling-environment-v1",
        "captured_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": platform.node(),
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "platform": platform.platform(),
        },
        "cpu": {
            "model": cpu_model,
            "logical_cpus": cpu_count,
            "note": "lscpu in README records socket/core topology; measurement processes use single-thread BLAS environment variables",
        },
        "memory": {"memtotal_kib": mem_total_kib, "memavailable_kib": mem_available_kib},
        "loadavg_1_5_15": loadavg,
        "top_processes_by_rss_at_capture": top_processes,
        "python": {
            "executable": sys.executable,
            "version": sys.version,
            "package_versions": versions,
        },
        "git_head": git_head,
        "thread_env": thread_env,
        "credentials_recorded": False,
    }


def parse_gnu_time_maxrss(stderr_text: str) -> int | None:
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", stderr_text)
    return int(m.group(1)) if m else None


def run_cell(
    size: int,
    implementation: str,
    args: argparse.Namespace,
    environment: dict[str, Any],
) -> dict[str, Any]:
    graph_dir = Path(args.graph_root) / f"n{size:06d}"
    seeds = Path(args.seed_root) / f"n{size:06d}" / "query-ppr-seeds.jsonl.zst"
    out_dir = Path(args.out_root) / f"n{size:06d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    perquery = out_dir / f"{implementation}-perquery.jsonl"
    summary = out_dir / f"{implementation}-summary.json"
    stdout_log = Path(args.log_root) / f"n{size:06d}-{implementation}.stdout.log"
    stderr_log = Path(args.log_root) / f"n{size:06d}-{implementation}.stderr.log"
    stdout_log.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "/usr/bin/time",
        "-v",
        sys.executable,
        str(SCALING_ROOT / "scripts" / "measure_ppr_child.py"),
        "--graph-dir",
        str(graph_dir),
        "--seeds",
        str(seeds),
        "--implementation",
        implementation,
        "--damping",
        str(args.damping),
        "--tolerance",
        str(args.tolerance),
        "--max-iterations",
        str(args.max_iterations),
        "--out-perquery",
        str(perquery),
        "--out-summary",
        str(summary),
    ]
    env = dict(os.environ)
    env.update({
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
        "BLIS_NUM_THREADS": "1",
        "PYTHONHASHSEED": "0",
    })
    started = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=args.cell_timeout_seconds,
    )
    elapsed = time.perf_counter() - started
    stdout_log.write_text(proc.stdout, encoding="utf-8")
    stderr_log.write_text(proc.stderr, encoding="utf-8")
    maxrss = parse_gnu_time_maxrss(proc.stderr)
    cell: dict[str, Any] = {
        "nominal_passages": size,
        "implementation": implementation,
        "command": cmd,
        "returncode": proc.returncode,
        "wall_seconds_parent": elapsed,
        "gnu_time_maxrss_kib": maxrss,
        "stdout_log": str(stdout_log),
        "stderr_log": str(stderr_log),
        "perquery_path": str(perquery),
        "summary_path": str(summary),
    }
    if proc.returncode == 0 and summary.exists():
        child = load_json(summary)
        cell.update({
            "status": "ok",
            "latency_ms": child["latency_ms"],
            "iterations": child["iterations"],
            "seed_node_count": child["seed_node_count"],
            "converged_count": child["converged_count"],
            "not_converged_count": child["not_converged_count"],
            "query_workload": child["query_workload"],
            "graph_counts": child["graph"]["counts"],
            "loaded_matrix_array_bytes": child["graph"]["loaded_matrix_array_bytes"],
            "child_ru_maxrss_kib_self": child["memory"]["child_ru_maxrss_kib_self"],
            "child_seconds": child["seconds"],
            "implementation_boundary": child["implementation_boundary"],
            "witness_fusion": child.get("witness_fusion"),
        })
    else:
        cell.update({
            "status": "failed",
            "error": "child exited nonzero or did not write summary",
            "stderr_tail": proc.stderr[-4000:],
            "stdout_tail": proc.stdout[-4000:],
        })
    return cell


def write_measurement_csv(path: Path, cells: list[dict[str, Any]]) -> None:
    fields = [
        "nominal_passages",
        "implementation",
        "status",
        "total_nodes",
        "noun_phrase_nodes",
        "undirected_incidence_edges",
        "directed_csr_nonzeros",
        "loaded_matrix_array_bytes",
        "gnu_time_maxrss_kib",
        "measured_count",
        "latency_mean_ms",
        "latency_min_ms",
        "latency_p50_ms",
        "latency_p90_ms",
        "latency_p95_ms",
        "latency_p99_ms",
        "latency_max_ms",
        "iterations_mean",
        "converged_count",
        "wall_seconds_parent",
    ]
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for cell in sorted(cells, key=lambda c: (c["nominal_passages"], c["implementation"])):
            counts = cell.get("graph_counts") or {}
            lat = cell.get("latency_ms") or {}
            it = cell.get("iterations") or {}
            workload = cell.get("query_workload") or {}
            writer.writerow({
                "nominal_passages": cell["nominal_passages"],
                "implementation": cell["implementation"],
                "status": cell["status"],
                "total_nodes": counts.get("total_nodes"),
                "noun_phrase_nodes": counts.get("noun_phrase_nodes"),
                "undirected_incidence_edges": counts.get("undirected_incidence_edges"),
                "directed_csr_nonzeros": counts.get("directed_csr_nonzeros"),
                "loaded_matrix_array_bytes": cell.get("loaded_matrix_array_bytes"),
                "gnu_time_maxrss_kib": cell.get("gnu_time_maxrss_kib"),
                "measured_count": workload.get("measured_count"),
                "latency_mean_ms": lat.get("mean"),
                "latency_min_ms": lat.get("min"),
                "latency_p50_ms": lat.get("p50"),
                "latency_p90_ms": lat.get("p90"),
                "latency_p95_ms": lat.get("p95"),
                "latency_p99_ms": lat.get("p99"),
                "latency_max_ms": lat.get("max"),
                "iterations_mean": it.get("mean"),
                "converged_count": cell.get("converged_count"),
                "wall_seconds_parent": cell.get("wall_seconds_parent"),
            })


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph-root", default=str(SCALING_ROOT / "data" / "graphs"))
    ap.add_argument("--seed-root", default=str(SCALING_ROOT / "data" / "seeds"))
    ap.add_argument("--out-root", default=str(SCALING_ROOT / "data" / "results" / "measurements"))
    ap.add_argument("--log-root", default=str(SCALING_ROOT / "logs" / "measurements"))
    ap.add_argument("--results-root", default=str(SCALING_ROOT / "data" / "results"))
    ap.add_argument("--sizes", type=int, nargs="+", default=DEFAULT_SIZES)
    ap.add_argument("--implementations", nargs="+", choices=IMPLEMENTATIONS, default=IMPLEMENTATIONS)
    ap.add_argument("--damping", type=float, default=0.5)
    ap.add_argument("--tolerance", type=float, default=1e-8)
    ap.add_argument("--max-iterations", type=int, default=100)
    ap.add_argument("--fusion-wait-seconds", type=float, default=180.0)
    ap.add_argument("--fusion-stable-seconds", type=float, default=30.0)
    ap.add_argument("--fusion-poll-seconds", type=float, default=5.0)
    ap.add_argument("--cell-timeout-seconds", type=float, default=7200.0)
    args = ap.parse_args()
    t0 = time.perf_counter()
    results_root = Path(args.results_root)
    results_root.mkdir(parents=True, exist_ok=True)
    env = collect_environment()
    write_json(results_root / "environment.json", env)

    fusion_wait = None
    implementations = list(args.implementations)
    if "witness-fusion" in implementations:
        fusion_wait = wait_for_fusion(args.fusion_wait_seconds, args.fusion_stable_seconds, args.fusion_poll_seconds)
        if fusion_wait["status"] != "stable":
            print(json.dumps({"stage": "fusion-wait", **fusion_wait}, sort_keys=True), flush=True)
            implementations = [x for x in implementations if x != "witness-fusion"]
        else:
            print(json.dumps({"stage": "fusion-wait", **fusion_wait}, sort_keys=True), flush=True)

    cells: list[dict[str, Any]] = []
    for size in args.sizes:
        for implementation in implementations:
            print(json.dumps({"stage": "measure-start", "nominal_passages": size, "implementation": implementation}, sort_keys=True), flush=True)
            try:
                cell = run_cell(size, implementation, args, env)
            except subprocess.TimeoutExpired as exc:
                cell = {
                    "nominal_passages": size,
                    "implementation": implementation,
                    "status": "failed",
                    "error": f"cell timeout after {args.cell_timeout_seconds} seconds",
                    "stdout_tail": (exc.stdout or "")[-4000:] if isinstance(exc.stdout, str) else None,
                    "stderr_tail": (exc.stderr or "")[-4000:] if isinstance(exc.stderr, str) else None,
                }
            cells.append(cell)
            print(json.dumps({
                "stage": "measure-end",
                "nominal_passages": size,
                "implementation": implementation,
                "status": cell["status"],
                "p50_ms": (cell.get("latency_ms") or {}).get("p50"),
                "maxrss_kib": cell.get("gnu_time_maxrss_kib"),
            }, sort_keys=True), flush=True)

    # If production was requested but unavailable/unstable, add explicit blocked cells
    # rather than silently omitting that arm.
    if "witness-fusion" in args.implementations and "witness-fusion" not in implementations:
        for size in args.sizes:
            cells.append({
                "nominal_passages": size,
                "implementation": "witness-fusion",
                "status": "blocked",
                "error": "witness.fusion was absent or unstable after polling",
                "fusion_wait": fusion_wait,
            })

    fusion_end_state = fusion_state() if "witness-fusion" in args.implementations else None
    fusion_changed_during_measurement = bool(
        fusion_wait
        and fusion_wait.get("status") == "stable"
        and fusion_end_state
        and fusion_end_state.get("sha256") != fusion_wait.get("state", {}).get("sha256")
    )
    csv_path = results_root / "measurement-summary.csv"
    write_measurement_csv(csv_path, cells)
    artifacts = {"measurement_summary_csv": file_record(csv_path, root=SCALING_ROOT)}
    for cell in cells:
        for key, path_value in [("perquery", cell.get("perquery_path")), ("summary", cell.get("summary_path"))]:
            if path_value and Path(path_value).exists():
                cell.setdefault("artifact_hashes", {})[key] = file_record(path_value, root=SCALING_ROOT)
        for key, path_value in [("stdout_log", cell.get("stdout_log")), ("stderr_log", cell.get("stderr_log"))]:
            if path_value and Path(path_value).exists():
                cell.setdefault("artifact_hashes", {})[key] = file_record(path_value, root=SCALING_ROOT)
    matrix = {
        "schema_version": "witness-scaling-measurement-matrix-v1",
        "parameters": {
            "sizes": args.sizes,
            "implementations_requested": args.implementations,
            "implementations_executed": implementations,
            "damping": args.damping,
            "tolerance": args.tolerance,
            "max_iterations": args.max_iterations,
            "thread_environment_for_children": {
                "OMP_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "NUMEXPR_NUM_THREADS": "1",
                "BLIS_NUM_THREADS": "1",
                "PYTHONHASHSEED": "0",
            },
        },
        "fusion_wait": fusion_wait,
        "fusion_end_state": fusion_end_state,
        "fusion_changed_during_measurement": fusion_changed_during_measurement,
        "environment_artifact": file_record(results_root / "environment.json", root=SCALING_ROOT),
        "memory_methodology": "Each cell is a fresh Python child launched through /usr/bin/time -v. gnu_time_maxrss_kib is the child process maximum resident set size over graph load plus all warmup/measured PPR calls. It is not a steady-state or per-query allocation measurement.",
        "latency_methodology": "Per-query latency uses time.perf_counter_ns around exactly one PPR call after 16 warmup queries. Seed lookup/extraction and graph loading are outside the timed region. Reported distributions are across 128 distinct train queries, not repeated means only.",
        "cells": cells,
        "artifacts": artifacts,
        "split_policy": {
            "queries": "train only",
            "test_accessed": False,
            "qrels_accessed": False,
        },
        "seconds": time.perf_counter() - t0,
    }
    matrix_path = results_root / "measurement-matrix.json"
    write_json(matrix_path, matrix)
    ok_count = sum(1 for c in cells if c["status"] == "ok")
    failed_count = sum(1 for c in cells if c["status"] == "failed")
    blocked_count = sum(1 for c in cells if c["status"] == "blocked")
    print(json.dumps({
        "ok": failed_count == 0,
        "cells_ok": ok_count,
        "cells_failed": failed_count,
        "cells_blocked": blocked_count,
        "matrix": str(matrix_path),
        "csv": str(csv_path),
    }, sort_keys=True))
    raise SystemExit(0 if failed_count == 0 else 2)


if __name__ == "__main__":
    main()
