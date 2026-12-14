"""Gate 002 concurrent-writer capacity preflight. Not product implementation."""
import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from gate002_capacity import ARCHIVE, TOKEN, CapacityExtractor, choose_sample, load_selected, quantile, scan_metadata  # noqa: E402
from selfgraph import HydraDBStore, SelfGraph  # noqa: E402


def pct(values, q):
    if not values:
        return None
    vals = sorted(values)
    return vals[min(len(vals) - 1, int(q * len(vals)))]


async def worker(name, jobs, out, errors, profile, namespace):
    store = HydraDBStore('bolt://127.0.0.1:17687', auth=('neo4j', TOKEN), database='default')
    extractor = CapacityExtractor(profile)
    async with SelfGraph(store=store, extractor=extractor, namespace=namespace) as graph:
        while True:
            try:
                idx, obj, sid = jobs.get_nowait()
            except asyncio.QueueEmpty:
                return
            t0 = time.perf_counter()
            try:
                result = await graph.insert.text(obj['text'], source_id=sid, metadata={'extractor_source_id': sid, 'title': obj['title'], 'line_index': idx})
                dt = time.perf_counter() - t0
                out.append({'line_index': idx, 'worker': name, 'seconds': dt, 'extract_seconds': extractor.last_extract_seconds, 'write_seconds': max(0.0, dt - extractor.last_extract_seconds), 'entities': len(result.entities), 'relations': len(result.relations), 'chars': len(obj['text'])})
            except Exception as exc:
                errors.append({'line_index': idx, 'worker': name, 'seconds': time.perf_counter() - t0, 'error_type': type(exc).__name__, 'error': str(exc)})
            finally:
                jobs.task_done()


async def run(args):
    meta = scan_metadata()
    sample = choose_sample(meta, args.documents)
    indices = [r['line_index'] for r in sample]
    docs = load_selected(indices)
    rows = []
    for workers in args.worker_counts:
        namespace = f'{args.namespace}w{workers}'
        jobs = asyncio.Queue()
        for idx in indices:
            obj = docs[idx]
            sid = f'gate002-par-{idx}'
            jobs.put_nowait((idx, obj, sid))
        out, errors = [], []
        started = time.perf_counter()
        workers_tasks = [asyncio.create_task(worker(f'w{i}', jobs, out, errors, args.profile, namespace)) for i in range(workers)]
        await asyncio.gather(*workers_tasks)
        total = time.perf_counter() - started
        lat = [r['seconds'] for r in out]
        write_lat = [r['write_seconds'] for r in out]
        rows.append({
            'workers': workers,
            'namespace': namespace,
            'completed': len(out),
            'errors': errors,
            'total_seconds': total,
            'docs_per_second': len(out) / total if total else None,
            'seconds_per_doc': {'p50': pct(lat, .5), 'mean': statistics.mean(lat) if lat else None, 'p95': pct(lat, .95), 'max': max(lat) if lat else None},
            'write_seconds_per_doc': {'p50': pct(write_lat, .5), 'mean': statistics.mean(write_lat) if write_lat else None, 'p95': pct(write_lat, .95), 'max': max(write_lat) if write_lat else None},
            'relations': sum(r['relations'] for r in out),
            'entities': sum(r['entities'] for r in out),
        })
        print(json.dumps(rows[-1], indent=2), flush=True)
    result = {'profile': args.profile, 'documents': args.documents, 'selection': 'same 96-character-length quantile sample as gate002_capacity', 'runs': rows}
    Path(args.out).write_text(json.dumps(result, indent=2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--profile', default='credit', choices=['empty', 'credit', 'stress'])
    ap.add_argument('--namespace', required=True)
    ap.add_argument('--documents', type=int, default=96)
    ap.add_argument('--worker-counts', type=int, nargs='+', default=[1, 2, 4, 8])
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    asyncio.run(run(args))


if __name__ == '__main__':
    main()
