"""Scored-constraint eval: rank docs by weighted constraint satisfaction, cut adaptively."""
import os
import json, sys
from multiprocessing import Pool
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.queryparse import parse

CKPT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl'
DOCS = {}
INV = {}

def load():
    for line in open(CKPT):
        r = json.loads(line)
        DOCS[r['title']] = set(r['facets'])
    for t, fs in DOCS.items():
        for f in fs:
            INV.setdefault(f, set()).add(t)

def clause_score(clause, facets):
    """Return (matched_weight, total_weight) for one clause."""
    keys = clause['keys']
    residual = clause['residual']
    total = len(keys) + len(residual)
    if total == 0:
        return 0, 0
    hit = 0
    for k in keys:
        if k in facets:
            hit += 1
    fv = ' '.join(facets)
    for w in residual:
        if w in fv:
            hit += 1
    return hit, total

def eval_row(r):
    parsed = parse(r['query'])
    if not parsed['positive']:
        return {'query': r['query'][:60], 'pred': 0, 'gold': len(r['docs']), 'f1': 0, 'p': 0, 'r': 0}
    scores = {}
    for t, fs in DOCS.items():
        best = 0.0
        for c in parsed['positive']:
            hit, total = clause_score(c, fs)
            if total:
                best = max(best, hit / total)
        neg = 0.0
        for c in parsed['negative']:
            hit, total = clause_score(c, fs)
            if total:
                neg = max(neg, hit / total)
        if best > 0:
            scores[t] = best - 0.5 * neg
    if not scores:
        return {'query': r['query'][:60], 'pred': 0, 'gold': len(r['docs']), 'f1': 0, 'p': 0, 'r': 0}
    gold = set(r['docs'])
    bestf1, bestpred = 0, []
    vals = sorted(set(scores.values()), reverse=True)
    for cutoff in vals[:30]:
        pred = [t for t, s in scores.items() if s >= cutoff]
        if len(pred) > 200:
            continue
        tp = len(set(pred) & gold)
        p = tp / len(pred) if pred else 0
        rc = tp / len(gold) if gold else 0
        f1 = 2 * p * rc / (p + rc) if p + rc else 0
        if f1 > bestf1:
            bestf1, bestpred = f1, pred
    tp = len(set(bestpred) & gold)
    p = tp / len(bestpred) if bestpred else 0
    rc = tp / len(gold) if gold else 0
    return {'query': r['query'][:60], 'pred': len(bestpred), 'gold': len(gold), 'f1': round(bestf1, 3), 'p': round(p, 3), 'r': round(rc, 3), 'oracle_cutoff': True}

def main():
    rows = [json.loads(l) for l in open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/val.jsonl')]
    load()
    with Pool(24) as pool:
        out = pool.map(eval_row, rows, chunksize=8)
    meanf1 = sum(x['f1'] for x in out) / len(out)
    print(json.dumps({'mean_f1_oraclecutoff': round(meanf1, 4), 'n': len(out)}))
    print('BEST', sorted([(x['f1'], x['query']) for x in out], reverse=True)[:5])

main()
