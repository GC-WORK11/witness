#!/usr/bin/env python3
"""Analyze CE rerank results: score each arm with the validated harness scorer
and emit the comparison evidence JSON. Runs when both CE artifacts exist."""
import json, subprocess, sys, os

QRELS = os.path.expanduser('~/repos/witness/benchmark/evidence/hotpotqa-frozen-rankings-v1/hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet')
HP = os.path.expanduser('~/repos/witness/benchmark/hotpotqa')
VENV = os.path.expanduser('~/repos/witness/benchmark/.venv/bin/python')
EV = os.path.expanduser('~/repos/witness/benchmark/evidence/hotpotqa-frozen-rankings-v1')
RR = os.path.expanduser('~/witness-chain/rerank')

ARMS = {
    'dense-only (published baseline)': f'{EV}/dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl',
    'graph-on (published)': f'{EV}/alpha075-depth1000-graph-on-final-top100.sha256-7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36.jsonl',
    'dense + CE-rerank-v2m3': f'{RR}/hotpotqa-dense-ce-v2m3-top100.jsonl',
    'graph-on + CE-rerank-v2m3': f'{RR}/hotpotqa-graphon-ce-v2m3-top100.jsonl',
}

def score(path):
    r = subprocess.run([VENV, f'{HP}/score_pytrec.py', '--qrels', QRELS, '--ranking', path, '--expect-k', '100'],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return {'error': (r.stderr or r.stdout)[-200:]}
    try:
        d = json.loads(r.stdout)
    except Exception:
        # score.log prints json to stdout
        d = json.loads(r.stdout[r.stdout.index('{'):])
    return d['means']

out = {}
for name, path in ARMS.items():
    if not os.path.exists(path):
        out[name] = {'missing': path}
        continue
    out[name] = score(path)

# union pool arm: merge candidates from both CE artifacts keyed by best CE score
def load(path):
    rows = {}
    with open(path) as f:
        for line in f:
            d = json.loads(line)
            rows.setdefault(d['query_id'], {})[d['doc_id']] = d['score']
    return rows

if all(os.path.exists(ARMS[k]) for k in ('dense + CE-rerank-v2m3', 'graph-on + CE-rerank-v2m3')):
    da = load(ARMS['dense + CE-rerank-v2m3'])
    ga = load(ARMS['graph-on + CE-rerank-v2m3'])
    union_path = f'{RR}/hotpotqa-unionpool-ce-v2m3-top100.jsonl'
    with open(union_path, 'w') as f:
        for q in sorted(set(da) | set(ga)):
            merged = dict(da.get(q, {}))
            for doc, s in ga.get(q, {}).items():
                if doc not in merged or s > merged[doc]:
                    merged[doc] = s
            ordered = sorted(merged.items(), key=lambda x: (-round(x[1], 6), x[0]))
            for rank, (doc, s) in enumerate(ordered, 1):
                f.write(json.dumps({'query_id': q, 'rank': rank, 'doc_id': doc, 'score': s}) + '\n')
    out['union-pool + CE-rerank-v2m3'] = score(union_path)

res = json.dumps(out, indent=1, sort_keys=True)
open(f'{RR}/ce-analysis.json', 'w').write(res + '\n')
print(res)
