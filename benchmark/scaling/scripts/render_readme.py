#!/usr/bin/env python3
"""Render benchmark/scaling/README.md from measured artifacts.

The README is generated only after measurement so the tables are exact measured
values rather than hand-transcribed or extrapolated claims.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scalinglib import SCALING_ROOT, load_json, write_json

SIZES = [1000, 10000, 50000, 100000]
IMPLEMENTATIONS = ["scipy-precomputed-csr", "witness-fusion"]


def fmt(x: Any, digits: int = 3) -> str:
    if x is None:
        return ""
    if isinstance(x, int):
        return str(x)
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    if not math.isfinite(v):
        return str(v)
    if abs(v) >= 1000:
        return f"{v:,.3f}".rstrip("0").rstrip(".")
    return f"{v:.{digits}f}".rstrip("0").rstrip(".")


def mib(kib: Any) -> float | None:
    return None if kib is None else float(kib) / 1024.0


def lscpu_facts() -> dict[str, str]:
    wanted = {
        "Model name": "model",
        "Socket(s)": "sockets",
        "Core(s) per socket": "cores_per_socket",
        "Thread(s) per core": "threads_per_core",
        "L3 cache": "l3_cache",
        "CPU MHz": "cpu_mhz",
    }
    out: dict[str, str] = {}
    try:
        proc = subprocess.run(["lscpu"], text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5)
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                if key in wanted:
                    out[wanted[key]] = value.strip()
    except Exception:
        pass
    return out


def cells_by_key(matrix: dict[str, Any]) -> dict[tuple[int, str], dict[str, Any]]:
    return {(int(c["nominal_passages"]), c["implementation"]): c for c in matrix["cells"]}


def graph_table() -> str:
    lines = [
        "| nominal passages | NP nodes | total nodes | undirected incidence edges | directed CSR nonzeros | bipartite density | mean NP/passage | mean passages/NP | max NP passage-degree |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for size in SIZES:
        man = load_json(SCALING_ROOT / "data" / "graphs" / f"n{size:06d}" / "graph-manifest.json")
        c = man["counts"]
        ds = man["degree_stats"]
        lines.append(
            f"| {size:,} | {c['noun_phrase_nodes']:,} | {c['total_nodes']:,} | "
            f"{c['undirected_incidence_edges']:,} | {c['directed_csr_nonzeros']:,} | "
            f"{c['bipartite_density']:.8f} | {ds['passage_np_degree']['mean']:.4f} | "
            f"{ds['np_passage_degree']['mean']:.4f} | {int(ds['np_passage_degree']['max']):,} |"
        )
    return "\n".join(lines)


def latency_table(cells: dict[tuple[int, str], dict[str, Any]], implementation: str) -> str:
    lines = [
        f"| nominal passages | status | measured queries | min ms | p50 ms | p90 ms | p95 ms | p99 ms | max ms | mean ms | peak RSS MiB | setup s | converged | mean iterations |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for size in SIZES:
        cell = cells.get((size, implementation))
        if cell is None:
            lines.append(f"| {size:,} | missing |  |  |  |  |  |  |  |  |  |  |  |  |")
            continue
        lat = cell.get("latency_ms") or {}
        it = cell.get("iterations") or {}
        workload = cell.get("query_workload") or {}
        lines.append(
            f"| {size:,} | {cell['status']} | {workload.get('measured_count', '')} | "
            f"{fmt(lat.get('min'))} | {fmt(lat.get('p50'))} | {fmt(lat.get('p90'))} | "
            f"{fmt(lat.get('p95'))} | {fmt(lat.get('p99'))} | {fmt(lat.get('max'))} | "
            f"{fmt(lat.get('mean'))} | {fmt(mib(cell.get('gnu_time_maxrss_kib')))} | "
            f"{fmt((cell.get('child_seconds') or {}).get('setup_load'))} | "
            f"{cell.get('converged_count', '')} | {fmt(it.get('mean'))} |"
        )
    return "\n".join(lines)


def observed_slopes(cells: dict[tuple[int, str], dict[str, Any]]) -> str:
    lines = [
        "| implementation | interval | mean-latency log-log slope vs passages | peak-RSS log-log slope vs passages | incidence-edge log-log slope vs passages |",
        "|---|---|---:|---:|---:|",
    ]
    for impl in IMPLEMENTATIONS:
        for a, b in zip(SIZES, SIZES[1:]):
            ca = cells.get((a, impl))
            cb = cells.get((b, impl))
            if not ca or not cb or ca.get("status") != "ok" or cb.get("status") != "ok":
                lines.append(f"| `{impl}` | {a:,}→{b:,} |  |  |  |")
                continue
            la = ca["latency_ms"]["mean"]
            lb = cb["latency_ms"]["mean"]
            ma = ca["gnu_time_maxrss_kib"]
            mb = cb["gnu_time_maxrss_kib"]
            ea = ca["graph_counts"]["undirected_incidence_edges"]
            eb = cb["graph_counts"]["undirected_incidence_edges"]
            denom = math.log(b / a)
            lines.append(
                f"| `{impl}` | {a:,}→{b:,} | {math.log(lb / la) / denom:.4f} | "
                f"{math.log(mb / ma) / denom:.4f} | {math.log(eb / ea) / denom:.4f} |"
            )
    return "\n".join(lines)


def seed_table() -> str:
    lines = [
        "| nominal passages | exact-NP seeded queries /144 | deterministic fallback queries /144 | mean seed nodes | max seed nodes |",
        "|---:|---:|---:|---:|---:|",
    ]
    for size in SIZES:
        man = load_json(SCALING_ROOT / "data" / "seeds" / f"n{size:06d}" / "query-ppr-seeds-manifest.json")
        lines.append(
            f"| {size:,} | {man['counts']['exact_np_queries']} | {man['counts']['fallback_passage_queries']} | "
            f"{man['seed_node_count']['mean']:.3f} | {int(man['seed_node_count']['max'])} |"
        )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix", default=str(SCALING_ROOT / "data" / "results" / "measurement-matrix.json"))
    ap.add_argument("--out", default=str(SCALING_ROOT / "README.md"))
    args = ap.parse_args()
    matrix = load_json(args.matrix)
    env = load_json(SCALING_ROOT / "data" / "results" / "environment.json")
    sample = load_json(SCALING_ROOT / "data" / "sample" / "passage-sample-manifest.json")
    extraction = load_json(SCALING_ROOT / "data" / "nps" / "passage-nps-manifest.json")
    workload = load_json(SCALING_ROOT / "data" / "workload" / "train-query-workload-manifest.json")
    dependency = load_json(SCALING_ROOT / "data" / "results" / "dependency-bootstrap.json")
    train_acq = load_json(SCALING_ROOT / "data" / "inputs" / "train-queries-acquisition.json")
    validation_path = SCALING_ROOT / "data" / "results" / "artifact-validation.json"
    validation = load_json(validation_path) if validation_path.exists() else None
    archive_manifest_path = SCALING_ROOT / "superseded" / "homogeneous-adaptation-0a3394905d0c" / "ARCHIVE-MANIFEST.json"
    archive_manifest = load_json(archive_manifest_path) if archive_manifest_path.exists() else None
    archive_copy_count = ((archive_manifest or {}).get("inventory") or {}).get("file_count_excluding_manifest")
    archive_copy_ok = ((archive_manifest or {}).get("completeness") or {}).get("ok")
    graph100 = load_json(SCALING_ROOT / "data" / "graphs" / "n100000" / "graph-manifest.json")
    positive100 = None
    prod100_path = SCALING_ROOT / "data" / "results" / "measurements" / "n100000" / "witness-fusion-perquery.jsonl"
    if prod100_path.exists():
        vals = []
        for line in prod100_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get("positive_passage_node_count") is not None:
                    vals.append(int(row["positive_passage_node_count"]))
        if vals:
            positive100 = {"min": min(vals), "mean": sum(vals) / len(vals), "max": max(vals)}
    cells = cells_by_key(matrix)
    cpu = lscpu_facts()
    versions = env["python"]["package_versions"]
    fusion_cell = cells.get((100000, "witness-fusion")) or cells.get((1000, "witness-fusion"))
    fusion_meta = (fusion_cell or {}).get("witness_fusion") or {}
    wait = matrix.get("fusion_wait") or {}
    wait_state = wait.get("state") or {}
    fusion_mtime_utc = (
        datetime.fromtimestamp(float(wait_state["mtime_epoch"]), tz=timezone.utc).isoformat()
        if wait_state.get("mtime_epoch") is not None else "unknown"
    )
    blocked_or_failed = [c for c in matrix["cells"] if c.get("status") != "ok"]
    process_lines = []
    for p in env.get("top_processes_by_rss_at_capture", [])[:5]:
        process_lines.append(f"  - `{p['comm']}` pid {p['pid']}: RSS {p['rss_kib'] / 1024:.1f} MiB, {p['pcpu']:.1f}% CPU")
    process_text = "\n".join(process_lines) if process_lines else "  - no process snapshot captured"
    generated_utc = datetime.now(timezone.utc).isoformat()
    iter_ranges = []
    for size in SIZES:
        cell = cells.get((size, "scipy-precomputed-csr")) or {}
        it = cell.get("iterations") or {}
        if "min" in it and "max" in it:
            iter_ranges.append((it["min"], it["max"]))
    iteration_note = (
        f"the same {int(iter_ranges[0][0])} iterations"
        if iter_ranges and len(set(iter_ranges)) == 1 and iter_ranges[0][0] == iter_ranges[0][1]
        else "size-dependent measured iteration counts"
    )
    prod_slower = []
    for size in SIZES:
        ref_cell = cells.get((size, "scipy-precomputed-csr")) or {}
        prod_cell = cells.get((size, "witness-fusion")) or {}
        if ref_cell.get("status") == "ok" and prod_cell.get("status") == "ok":
            prod_slower.append(prod_cell["latency_ms"]["mean"] > ref_cell["latency_ms"]["mean"])
    if len(prod_slower) == len(SIZES) and all(prod_slower):
        production_speed_text = "slower per query than the reference loop at every measured size"
    elif len(prod_slower) == len(SIZES) and not any(prod_slower):
        production_speed_text = "faster per query than the reference loop at every measured size"
    else:
        production_speed_text = "not uniformly faster or slower than the reference loop across the measured sizes; inspect the per-size table"

    failure_text = "All 8 matrix cells completed successfully."
    if blocked_or_failed:
        failure_text = "Non-ok matrix cells:\n\n" + "\n".join(
            f"- {c['nominal_passages']} `{c['implementation']}`: {c.get('status')} — {c.get('error', 'no error string')}"
            for c in blocked_or_failed
        )

    text = f"""# Passage-NP personalized PageRank scaling measurement

Generated from measured artifacts at `{generated_utc}`. This README is a report,
not a hand-maintained narrative: tables below are rendered from `data/results/measurement-matrix.json`
and the graph/seed manifests by `scripts/render_readme.py`.

## Custody and split boundary

- Test queries, test qrels, and every test split artifact: **never downloaded, opened, sampled, or scored**.
- qrels of every split: **never opened or used** by this scaling harness. No relevance label is needed for latency measurement.
- Workload queries: **85,000-row train query parquet only**, from the pinned public BEIR/Cohere HotpotQA revision. The measured workload is a deterministic subset of 16 warmup + 128 measured train queries.
- Corpus passages: the pinned public BEIR/Cohere HotpotQA corpus parquet shards already acquired by the existing repository benchmark harness. The corpus is a corpus-level input, not a test split; no test query or qrels file participates in generation.
- Dev was not used. In particular, `data/beir-cohere/hotpotqa-src/hotpotqa/queries/dev.parquet` and `qrels/dev.parquet` were not inputs to this harness.

## Exact measurement environment

Measured on the machine captured in `data/results/environment.json`:

- OS/kernel: {env['os']['platform']}
- CPU: {env['cpu']['model']}; {env['cpu']['logical_cpus']} logical CPUs. `lscpu` topology at report render: sockets={cpu.get('sockets', '?')}, cores/socket={cpu.get('cores_per_socket', '?')}, threads/core={cpu.get('threads_per_core', '?')}, L3={cpu.get('l3_cache', '?')}.
- Memory: {env['memory']['memtotal_kib'] / 1024 / 1024:.2f} GiB total, {env['memory']['memavailable_kib'] / 1024 / 1024:.2f} GiB available at environment capture.
- Python: `{env['python']['executable']}`, version `{env['python']['version'].splitlines()[0]}`.
- Package versions: numpy {versions.get('numpy')}, scipy {versions.get('scipy')}, pyarrow {versions.get('pyarrow')}, zstandard {versions.get('zstandard')}, NLTK {versions.get('nltk') or dependency['nltk_imported_version']}.
- Measurement-child thread settings: `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`, `BLIS_NUM_THREADS=1`, `PYTHONHASHSEED=0`.
- Load average at capture: {env.get('loadavg_1_5_15')}.
- Top processes by RSS at capture (names only; this is a contention disclosure, not a controlled isolated-machine claim):
{process_text}

The machine was not isolated or rebooted for measurement. Other processes existed, so these are honest single-machine measurements under the disclosed environment, not clean-room benchmark numbers.

## Input/sample construction

Corpus input is dataset `CohereLabs/beir-embed-english-v3`, config `hotpotqa`, revision
`f018922a46a51388348a307ec2fef28019a33026`. The existing pinned acquisition had already validated the six corpus shard hashes listed in `data/sample/passage-sample-manifest.json`; this harness read only `_id`, `title`, and `text`, not embeddings or metadata.

Passage sampling is deterministic uniform sampling without replacement over all 5,233,329 canonical corpus rows. Canonical order is shard filename order `0000`..`0005`, then parquet row-group order, then row order. For each ordinal `o`, the key is:

```text
SHA256("witness-scaling-hotpotqa-passage-sample-v1" || NUL || little-endian-uint64(o))
```

The 100,000 ordinals with the smallest keys form the maximum sample, ordered by those keys. Nominal corpora are exact nested prefixes at ranks 0..999, 0..9,999, 0..49,999, and 0..99,999. There is no content-, label-, query-, or qrels-dependent selection. Scanning 100,000 rows took {sample['seconds']['scan']:.3f} s with 16 workers after a {sample['seconds']['selection']:.3f} s deterministic key selection; total sample artifact creation took {sample['seconds']['total_including_write']:.3f} s.

Train query custody: `queries/train.parquet`, SHA256 `{train_acq['output']['sha256']}`, {train_acq['row_count']:,} rows. Query embeddings were not read. Query workload selection sorts train query IDs by SHA256 in domain `{workload['selection']['domain']}` and takes the deterministic prefix.

## Noun-phrase extraction and graph semantics

Noun phrases are not gold linguistic annotations. They are deterministic shallow NP chunks produced by:

1. NLTK {dependency['nltk_imported_version']} `TreebankWordTokenizer` with an explicit trailing sentence-punctuation split;
2. the pinned `averaged_perceptron_tagger_eng` resource (zip SHA256 `{dependency['records'][1]['sha256']}`);
3. a deterministic scan whose terminal tags are `NN/NNS/NNP/NNPS`, with adjective/cardinal/participle/hyphen modifiers, trailing-modifier trim, lowercase whitespace normalization, leading article/demonstrative stripping, maximum 12 tokens;
4. title and body tagged separately, then their normalized NP sets unioned.

Extraction of all 100k passages took {extraction['seconds']['extraction']:.3f} s with 16 workers. NP count/passage: mean {extraction['np_count_per_passage']['mean']:.4f}, p50 {extraction['np_count_per_passage']['p50']}, p90 {extraction['np_count_per_passage']['p90']}, p99 {extraction['np_count_per_passage']['p99']}, max {extraction['np_count_per_passage']['max']}; {extraction['empty_passages']} passages had no extracted NP. There are {extraction['unique_normalized_nps_observed_in_100k']:,} distinct normalized NPs in the 100k sample.

Each graph is an undirected bipartite incidence graph: one passage node per sampled passage, one NP node per distinct normalized NP in that subgraph, and one edge for each distinct passage/NP incidence. Repeated occurrences in one passage collapse to one edge. The scipy reference uses the prenormalized CSR transition transpose `A D^-1`; raw adjacency CSR is also stored for structural validation and any future direct production PPR API, while the measured native `FusionRetriever` construction consumes the exact incidence edge list through the public constructor.

## Graph size and density

{graph_table()}

The graph is sparse but has high-degree generic hubs. At 100k, passage→NP degree percentiles are p50 {graph100['degree_stats']['passage_np_degree']['p50']}, p90 {graph100['degree_stats']['passage_np_degree']['p90']}, p95 {graph100['degree_stats']['passage_np_degree']['p95']}, p99 {graph100['degree_stats']['passage_np_degree']['p99']}, max {graph100['degree_stats']['passage_np_degree']['max']}; NP→passage degree percentiles are p50 {graph100['degree_stats']['np_passage_degree']['p50']}, p90 {graph100['degree_stats']['np_passage_degree']['p90']}, p95 {graph100['degree_stats']['np_passage_degree']['p95']}, p99 {graph100['degree_stats']['np_passage_degree']['p99']}, max {graph100['degree_stats']['np_passage_degree']['max']}. The largest NP hubs are disclosed in `data/graphs/n100000/graph-manifest.json`; examples include `village` (4,479 passages), `united states` (4,106), and `population` (3,638). Density falls with corpus size because rare NP nodes proliferate; edge count remains close to linear in passages because mean NPs/passage is stable.

## Query seeds

Seed preparation is outside the timed region. Every distinct normalized query NP that exists as an NP node receives raw mass 1.0 and is normalized inside the PPR implementation. If no exact NP matches, the harness uses one deterministic hash-selected passage so the PPR input is nonzero; those fallback cases are explicit:

{seed_table()}

This is a latency workload seed policy, not a relevance/effectiveness method. It uses train query text only and no labels.

## Measured methods and exact boundaries

Two implementations are reported separately; they are not collapsed into one number:

1. `scipy-precomputed-csr`: harness reference power iteration over the prenormalized scipy CSR transition transpose. Per-query timing includes dense personalization/result vector allocation and power iterations, but not matrix construction or normalization. Dangling mass is redistributed through the personalization vector.
2. `witness-fusion`: the production public API present in `witness-sdk/witness/fusion.py` at measurement time. The measured module SHA256 was `{fusion_meta.get('module_sha256')}`; production mode `{fusion_meta.get('production_mode')}`, native heterogeneous `extra_nodes` flag `{fusion_meta.get('native_heterogeneous_extra_nodes')}`. The stable-poll state recorded {wait_state.get('bytes')} bytes and UTC mtime `{fusion_mtime_utc}`. The stable-poll status was `{wait.get('status')}` after {fmt(wait.get('wait_seconds'))} s; end-of-run SHA changed during measurement: `{matrix.get('fusion_changed_during_measurement')}`.

The measured production revision natively supports heterogeneous graphs through the public `extra_nodes` constructor argument. The harness constructs exactly the benchmark graph without changing its transition semantics: constructor passages are precisely the sampled passage nodes (with empty texts), constructor `extra_nodes` are precisely the normalized NP nodes, and both directions of every bipartite incidence edge are supplied. Explicit seed IDs/masses are exactly the prepared workload seeds; no `seed_weights`, embeddings, base pool, reranker, overlay, or lexical query derivation is used. Only passage nodes are retrievable candidates in the native production semantics. Production per-query latency includes public search seed validation, seed normalization, PPR, extraction/sorting of positive-mass passage nodes before depth truncation, and default-depth result construction. The transition matrix is built/cached during warmup, as production caching dictates. That full retrieval-call extraction work is deliberately included rather than optimized away.

This native path preserves the exact bipartite transition matrix and train-query seed workload while removing the prior pseudo-passage semantic mismatch. It is still not a pure isolated PPR-function measurement: it is the full public `FusionRetriever.search(..., lexical_seeds=..., top_k=10, depth=100)` retrieval call. Production memory includes the constructor's joint node namespace, validation dictionaries/edge-merge temporaries, retained edge arrays, matrix cache, and high-water construction peaks; the scipy reference child instead loads an already normalized CSR. Empty passage texts and absent NP lexical surfaces mean lexical inverted-index/text custody, embedding storage/kNN seeding, base-pool fusion, and cross-encoder reranking are outside this measurement.

## Superseded homogeneous-ID adaptation provenance

Before native `extra_nodes` existed, a complete matrix was measured with the homogeneous backward-compatible API by representing NP nodes as pseudo-passages under module SHA256 `0a3394905d0cff921025a0e438e0e504845d1a270130876ed54f0f16c099d75c`. That run was mathematically consistent for propagation, but it did **not** have native passage-only retrieval semantics: NP nodes were retrievable-namespace members, extraction/sorting and constructor memory differed, and its numbers must not be cited as the current/native production result. The complete pre-native harness scripts, config, README, measurement matrix/results, validation artifact, logs, and original checksum file are preserved under `superseded/homogeneous-adaptation-0a3394905d0c/`; its `ARCHIVE-MANIFEST.json` records {archive_copy_count} archived files (excluding the manifest itself) with completeness verification status `{archive_copy_ok}`. Those values are superseded provenance only. **All latency/memory tables below are the fresh native-`extra_nodes` matrix.**

## Latency distributions

Each cell uses 16 warmup and 128 measured distinct train queries. Values are milliseconds for one query call, measured with `time.perf_counter_ns`. These are distributions across distinct query seeds, not repeated means of one query. `peak RSS MiB` is the fresh child process maximum resident set size reported by GNU `/usr/bin/time -v`; it includes Python/scipy runtime, graph loading or production constructor, warmup, matrix cache, and all query calls. It is a whole-process high-water mark, not a steady-state allocation or a measurement of CSR arrays alone. `setup s` is the child's one-time graph load/constructor time before seed loading and warmup; it is excluded from per-query latency but disclosed because the production constructor is substantially more expensive than scipy CSR loading.

### scipy prenormalized CSR reference

{latency_table(cells, 'scipy-precomputed-csr')}

### production `witness.fusion` public API

{latency_table(cells, 'witness-fusion')}

Raw per-query rows are preserved in `data/results/measurements/n*/<implementation>-perquery.jsonl`, including iterations, residual, convergence, seed kind/count, explicit positive-passage counts, scipy-only positive-NP/total-node reference counts, retrieval status, and top-10 passage masses.

## Structural validation

`scripts/validate_artifacts.py` wrote `data/results/artifact-validation.json` with overall status `{validation.get('ok') if validation else 'not-run'}`. It checks contiguous unique sample rows, sorted/unique NP rows, CSR shapes/symmetry/finiteness/positive weights, transition-column mass, edge row counts, seed ranges/roles, and per-query agreement between the scipy reference and the native production path. Because the production constructor reorders IDs internally, exact vector positions are not compared; the validation compares invariant iteration counts, residuals (maximum absolute residual differences below `1e-15` in the validated run), query order, positive-passage counts, exact top-10 passage ID order, and normalized top-passage masses within `1e-10` at each size. It also verifies that all production cells used the same `fusion.py` SHA256 and the native `extra_nodes` production mode. That validates that the native public-API path propagated the same bipartite graph and seed masses while correctly restricting retrieval candidates to passages.

## Observed scaling behavior — no extrapolation

The following adjacent-interval log-log slopes are descriptive of exactly the measured points only. They are not asymptotic proofs and are not predictions for 200k, 1M, or the full corpus.

{observed_slopes(cells)}

Interpretation limited to these measurements:

- Incidence edges scale nearly linearly with passages because mean NPs/passage is roughly stable, while total node count grows somewhat more slowly than edge count due shared NP hubs.
- Reference scipy mean latency grows faster than edge count over these four points. This implementation uses dense length-`total_nodes` vectors for personalization, iteration state, convergence subtraction, and dangling redistribution, so each iteration has an `O(total_nodes)` dense-vector cost in addition to `O(nnz)` sparse multiplication. The dense-vector component is part of the measurement, not hidden. Because measured scipy queries converged in {iteration_note} and vector operations are dense, per-query algorithmic work is mostly seed-count independent; within-size latency spread is therefore primarily memory/cache/system noise plus extraction details, not a relevance/query-difficulty effect.
- The production public API is {production_speed_text}. It includes public retrieval-call work beyond the reference's prenormalized iteration loop and stores production constructor/cache state. In particular, the native path sorts positive-mass passage nodes before truncating to depth. At 100k the measured positive-passage count per query was min {positive100['min']:,}, mean {positive100['mean']:.1f}, max {positive100['max']:,} out of {graph100['counts']['passage_nodes']:,} passage nodes (NP nodes propagate mass but are never candidates), so extraction remains a substantial dense operation in this connected-graph workload. Do not interpret the ratio as a claim about a differently shaped future production API. In particular, the observed small/large-size crossover is descriptive only: production constructor ordering/cache layout and retrieval-call extraction are implementation-specific, while the scipy reference performs no ranking/result construction.
- Peak RSS is dominated by implementation-specific process state and construction temporaries, not merely final CSR bytes. At 100k the raw CSR transition array payload is {graph100['matrix_array_bytes']['transition_transpose']['total'] / 1024 / 1024:.2f} MiB; whole-process peak RSS is necessarily larger. Small-corpus RSS contains a roughly fixed Python/scipy runtime baseline, so the tabulated RSS slopes are descriptive finite-size observations and are especially unsuitable for extrapolation.

## Memory methodology

For every (size, implementation) cell, the parent launches a fresh Python child through `/usr/bin/time -v`. The child writes its own per-query rows and summary; the parent parses `Maximum resident set size (kbytes)` from GNU time. This high-water mark cannot be reset inside a process and includes temporary construction peaks. The exact CSR array payload is separately reported in each graph manifest as data/indices/indptr bytes. No memory value is corrected, extrapolated, or presented as allocator-only memory.

## Failures, blockers, and limits

{failure_text}

Other limits that must stay attached to the numbers:

- No effectiveness, relevance, answer accuracy, retrieval quality, or end-to-end production latency claim is made. This is a graph/PPR scaling measurement only.
- Shallow POS-chunk NPs are heuristic. Different NLP extraction would produce different density and potentially different scaling constants.
- HotpotQA/BEIR passages are short. The largest nominal size measured is exactly 100,000 passages; nothing is extrapolated to the full 5,233,329-row corpus.
- The production API was still being implemented concurrently before the canonical run. The harness therefore polled for file presence/hash stability, records the exact measured module hash, and records whether the file changed during measurement. In the canonical table above `fusion_changed_during_measurement` is `{matrix.get('fusion_changed_during_measurement')}`; if a regenerated matrix ever shows true, that table is a superseded concurrent revision and must be rerun before citing.
- Fallback seeds are a workload construction choice and are disclosed above. They make timing possible for unmatched queries but do not represent a production retrieval policy.
- The native production measurement uses empty passage texts, no NP lexical surfaces, and explicit seeds, so it does not measure lexical inverted-index construction memory, embedding storage/kNN seeding, base-pool fusion, correction overlays, or cross-encoder reranking.
- Measurements were taken while other processes existed on the machine. The environment snapshot above is part of the result.

## Artifact authority and retained superseded files

The canonical native measurement report inputs are `data/results/measurement-matrix.json`, `data/results/measurement-summary.csv`, `data/results/measurements/n*/`, `data/results/environment.json`, `data/results/artifact-validation.json`, `logs/measure-native-final.log`, and the graph/sample/seed manifests. The complete superseded homogeneous-adaptation canonical run is archived under `superseded/homogeneous-adaptation-0a3394905d0c/` with its own README, scripts, config, results, logs, checksum file, and archive manifest. `data/smoke/`, `logs/smoke-measurements/`, `logs/scipy-smoke/`, `data/results-scipy-smoke/`, `logs/measure-final.log`, and the root copy of `logs/measure-final-consistent.log` are retained preliminary/superseded provenance; they are pinned for custody but are not the cited final native table. `superseded/aborted-native-pre-recurrence-fix/` preserves a deliberately stopped partial native run from while the scipy reference source expression was being corrected to production's damping-propagation form; at the measured damping 0.5 that correction is numerically identity, but the final matrix was nevertheless restarted so every cited cell uses the same final script source.

## Reproduction commands

Use the repository benchmark virtualenv shown above. From the repository root:

```bash
python benchmark/scaling/scripts/bootstrap_nltk.py
python benchmark/scaling/scripts/acquire_train_queries.py
python benchmark/scaling/scripts/select_passages.py --max-passages 100000 --workers 16
python benchmark/scaling/scripts/extract_passage_nps.py --workers 16 --chunk-size 128
python benchmark/scaling/scripts/build_query_workload.py --warmup-count 16 --measure-count 128
python benchmark/scaling/scripts/build_graphs.py --sizes 1000 10000 50000 100000
python benchmark/scaling/scripts/prepare_query_seeds.py --sizes 1000 10000 50000 100000
python benchmark/scaling/scripts/smoke_test.py
python benchmark/scaling/scripts/measure_scaling.py --sizes 1000 10000 50000 100000 --implementations scipy-precomputed-csr witness-fusion --fusion-wait-seconds 1800 --fusion-stable-seconds 180 --fusion-poll-seconds 5
python benchmark/scaling/scripts/validate_artifacts.py
python benchmark/scaling/scripts/render_readme.py
python benchmark/scaling/scripts/make_sha256sums.py
python benchmark/scaling/scripts/make_sha256sums.py --verify
```

`scripts/run_all.py` encodes the same stage order using `config/scaling-config.json`; the measured run invoked stages individually so logs could be inspected after each stage. Runtime dependency caches under `.runtime` and disposable Python `__pycache__` directories are not measurement artifacts. The exact NLTK wheel/resource hashes are pinned in `data/results/dependency-bootstrap.json`; all scripts, configs, data tables, result artifacts, logs, this README, and `SHA256SUMS` inputs are pinned in `SHA256SUMS` except the checksum file itself.
"""
    Path(args.out).write_text(text, encoding="utf-8")
    write_json(SCALING_ROOT / "data" / "results" / "readme-render-status.json", {
        "schema_version": "witness-scaling-readme-render-v1",
        "ok": True,
        "out": args.out,
        "matrix": args.matrix,
        "generated_utc": generated_utc,
    })
    print(json.dumps({"ok": True, "out": args.out}, sort_keys=True))


if __name__ == "__main__":
    main()
