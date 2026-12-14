#!/usr/bin/env python3
"""Build the train-cohort qrels needed to score the frozen train artifacts.

The cohort selection is exactly: Python random.seed(20261214), then
random.sample(range(85000), 2000) over the pinned HotpotQA train query parquet,
preserving random.sample order.
"""
import argparse, gzip, hashlib, json, random, sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
OUT = ROOT / 'benchmark' / 'benchmark-out' / 'hotpotqa' / 'train-generalization'
SRC = ROOT / 'data' / 'beir-cohere' / 'hotpotqa-src' / 'hotpotqa'
SEED = 20261214
N = 2000


def shafile(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 22), b''):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--queries', default=str(SRC / 'queries' / 'train.parquet'))
    ap.add_argument('--qrels', default=str(SRC / 'qrels' / 'train.parquet'))
    ap.add_argument('--reference-ranking', default=str(HERE / 'dense-train2000.topk.jsonl'))
    ap.add_argument('--out', default=str(OUT / 'qrels-train2000.parquet'))
    a = ap.parse_args()

    queries_path = Path(a.queries)
    qrels_path = Path(a.qrels)
    if shafile(queries_path) != '00ee23b7ded32894a385ee61b6f113a49d1c9ce55ab5540185d1985304542240':
        raise SystemExit('pinned queries/train.parquet missing or sha256 mismatch; run acquire_hotpotqa_inputs.py --train-inputs-only')
    if shafile(qrels_path) != '7f1a975882326fd1fc5cc1c997560b2e745b0e816653976ab48829642d3e5a9b':
        raise SystemExit('pinned qrels/train.parquet missing or sha256 mismatch; run acquire_hotpotqa_inputs.py --train-inputs-only')

    query_rows = pq.read_table(queries_path, columns=['_id']).to_pylist()
    all_ids = [str(r['_id']) for r in query_rows]
    if len(all_ids) != 85000:
        raise SystemExit(f'unexpected train query count {len(all_ids)}')
    random.seed(SEED)
    indices = random.sample(range(len(all_ids)), N)
    selected = [all_ids[i] for i in indices]

    ranking_path = Path(a.reference_ranking)
    open_path = ranking_path
    compressed = ranking_path.with_suffix(ranking_path.suffix + '.gz')
    if not open_path.exists() and compressed.exists():
        open_path = compressed
    if open_path.exists():
        seen = []
        seen_set = set()
        opener = gzip.open if open_path.suffix == '.gz' else open
        with opener(open_path, mode='rt') as f:
            for line in f:
                q = json.loads(line)['query_id']
                if q not in seen_set:
                    seen_set.add(q)
                    seen.append(q)
        if seen != selected:
            raise SystemExit('seed-derived train cohort does not match frozen dense ranking query order')

    qrels_rows = pq.read_table(qrels_path).to_pylist()
    selected_set = set(selected)
    rows = [r for r in qrels_rows if str(r['query_id']) in selected_set]
    by_q = {}
    for r in rows:
        by_q.setdefault(str(r['query_id']), []).append(r)
    if set(by_q) != selected_set or len(rows) != 2 * N or any(len(v) != 2 for v in by_q.values()):
        raise SystemExit('train qrels do not contain exactly two gold rows for each selected query')

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist(rows, schema=pq.read_table(qrels_path).schema)
    tmp = out.with_suffix(out.suffix + '.tmp')
    pq.write_table(table, tmp)
    tmp.replace(out)
    print(json.dumps({
        'ok': True,
        'seed': SEED,
        'selection': 'python random.sample(range(85000), 2000), sample order preserved',
        'queries': N,
        'qrel_rows': len(rows),
        'out': str(out),
        'sha256': shafile(out),
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
