#!/usr/bin/env python3
"""Score train-cohort CE cascade: dense baseline vs dense+CE on the 2000 never-touched
train queries. Uses the same validated scorer as dev."""
import json, subprocess, os, sys

HP = os.path.expanduser('~/repos/witness/benchmark/hotpotqa')
VENV = os.path.expanduser('~/repos/witness/benchmark/.venv/bin/python')
QRELS = os.path.expanduser('~/witness-chain/train-eval/qrels-train2000.parquet')
HERE = os.path.expanduser('~/witness-chain/train-eval')

def score(path):
    r = subprocess.run([VENV, f'{HP}/score_pytrec.py', '--qrels', QRELS, '--ranking', path, '--expect-k', '100'],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return {'error': (r.stderr or r.stdout)[-300:]}
    d = json.loads(r.stdout[r.stdout.index('{'):])
    return d['means']

out = {}
dense_base = f'{HERE}/dense-train2000.topk.jsonl'
ce_out = f'{HERE}/dense-train2000-ce.jsonl'

# the dense baseline file is candidate format (query_id, doc_id, score) — check if scorer accepts;
# the scorer consumed the same format for dev dense baseline, so yes if ranks derive from order/score.
for name, path in (('train dense-only', dense_base), ('train dense + CE', ce_out)):
    if not os.path.exists(path):
        out[name] = {'missing': path}
    else:
        out[name] = score(path)
print(json.dumps(out, indent=1))
json.dump(out, open(f'{HERE}/train-ce-analysis.json', 'w'), indent=1)
