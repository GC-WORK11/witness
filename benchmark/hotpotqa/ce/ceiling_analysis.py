#!/usr/bin/env python3
"""Candidate-pool ceiling analysis: what fraction of gold docs are even present
in the frozen top-100 pools — the upper bound ANY re-ranker can achieve.
This answers 'is in-pool re-ranking an inflated setting' with data."""
import json
import pyarrow.parquet as pq

QRELS = '/home/ubuntu/repos/witness/benchmark/evidence/hotpotqa-frozen-rankings-v1/hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet'
EV = '/home/ubuntu/repos/witness/benchmark/evidence/hotpotqa-frozen-rankings-v1'
ARMS = {
    'dense': f'{EV}/dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl',
    'graph-on': f'{EV}/alpha075-depth1000-graph-on-final-top100.sha256-7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36.jsonl',
}

qrels = {}
for r in pq.read_table(QRELS).to_pylist():
    qrels.setdefault(str(r['query_id']), set()).add(str(r['corpus_id']))

def pool_recall(path):
    pools = {}
    with open(path) as f:
        for line in f:
            d = json.loads(line)
            pools.setdefault(d['query_id'], set()).add(d['doc_id'])
    per_q = []
    for q, rel in qrels.items():
        pool = pools.get(q, set())
        per_q.append(len(rel & pool) / len(rel) if rel else 0.0)
    return sum(per_q) / len(per_q), pools

print(f'qrels queries: {len(qrels)}')
results = {}
allpools = {}
for name, path in ARMS.items():
    r, pools = pool_recall(path)
    results[name] = r
    allpools[name] = pools
    print(f'{name} pool gold-recall@100 ceiling: {r:.4f}')

# union ceiling
per_q = []
for q, rel in qrels.items():
    pool = allpools['dense'].get(q, set()) | allpools['graph-on'].get(q, set())
    per_q.append(len(rel & pool) / len(rel) if rel else 0.0)
print(f'union pool gold-recall@100 ceiling: {sum(per_q)/len(per_q):.4f}')
json.dump({'qrel_total': len(qrels)}, open('/dev/null','w'))
