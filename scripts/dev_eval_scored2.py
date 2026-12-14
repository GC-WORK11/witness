"""Production-shaped scored matching: group-aware weighted constraint satisfaction.

Score per doc = max over union groups of (min over conjunct clauses of weighted satisfaction).
Weights: exact facet keys 1.0; nat head exact 1.0 / mention fallback 0.5; residual words 0.5 each.
Negative clauses subtract half their satisfaction.
Threshold tuned ONCE on train split, then applied frozen to validation. Honest protocol:
no test input, no oracle cutoff, no per-query tuning on validation.
"""
import os
import json, sys
from multiprocessing import Pool
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.queryparse import parse

CKPT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl'
DOCS = {}
KEYW = {'type': 1.0, 'year': 1.0, 'decade': 1.0, 'nat': 1.0, 'geo': 1.0, 'lang': 1.0,
        'country': 1.0, 'family': 1.0, 'taxon': 1.0, 'setting': 1.0, 'period': 1.0,
        'extinct': 1.0, 'fossil': 1.0, 'prehistoric': 1.0, 'described-year': 1.0,
        'desc': 0.7, 'topic': 0.7, 'desc-phrase': 0.9}

TITLE2IDX = {}

def load():
    quarantined = {x[1] for x in json.load(open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-duplicate-titles.json'))}
    for line in open(CKPT):
        r = json.loads(line)
        DOCS[r['idx']] = set(r['facets'])
        if r['title'] not in TITLE2IDX and r['title'] not in quarantined:
            TITLE2IDX[r['title']] = r['idx']

def clause_sat(clause, facets):
    """Weighted satisfaction of one clause in [0,1]; 0 if any exact-only key absent."""
    keys = clause['keys']
    residual = clause['residual']
    total = 0.0
    hit = 0.0
    fv = ' '.join(facets)
    nats = sorted(k for k in keys if k.startswith('nat:'))
    for k in keys:
        w = KEYW.get(k.split(':', 1)[0], 0.7)
        total += w
        if k in facets:
            hit += w
        elif k.startswith('nat:'):
            is_head = nats.index(k) == 0
            if ('natm:' + k[4:]) in facets:
                hit += w * (1.0 if not is_head else 0.5)
    for w_ in residual:
        total += 0.5
        if w_ in fv:
            hit += 0.5
    return hit / total if total else 0.0

def doc_score(parsed, facets):
    groups = parsed.get('positive_groups') or [[c] for c in parsed['positive']]
    best = 0.0
    for g in groups:
        sats = [clause_sat(c, facets) for c in g]
        if sats:
            best = max(best, min(sats))
    neg = 0.0
    for c in parsed['negative']:
        neg = max(neg, clause_sat(c, facets))
    return best - 0.5 * neg

def eval_row(r, threshold):
    parsed = parse(r['query'])
    pred = []
    for t, fs in DOCS.items():
        if doc_score(parsed, fs) >= threshold:
            pred.append(t)
    gold = {TITLE2IDX[t] for t in r['docs'] if t in TITLE2IDX}
    tp = len(set(pred) & gold)
    p = tp / len(pred) if pred else 0
    rc = tp / len(gold) if gold else 0
    f1 = 2 * p * rc / (p + rc) if p + rc else 0
    return {'query': r['query'][:60], 'pred': len(pred), 'gold': len(gold), 'f1': round(f1, 3), 'p': round(p, 3), 'r': round(rc, 3)}

def run(rows, threshold):
    with Pool(24) as pool:
        out = pool.starmap(eval_row, [(r, threshold) for r in rows], chunksize=8)
    meanf1 = sum(x['f1'] for x in out) / len(out)
    meanp = sum(x['p'] for x in out) / len(out)
    meanr = sum(x['r'] for x in out) / len(out)
    return meanf1, meanp, meanr, out

def main():
    load()
    train = [json.loads(l) for l in open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/train.jsonl')][:200]
    val = [json.loads(l) for l in open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/val.jsonl')]
    best_t, best_f1 = 0, -1
    tune = {}
    for t in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        f1, p, r, _ = run(train, t)
        tune[t] = round(f1, 4)
        print('train thr', t, 'f1', round(f1, 4), 'p', round(p, 3), 'r', round(r, 3), flush=True)
        if f1 > best_f1:
            best_f1, best_t = f1, t
    print('SELECTED threshold', best_t, 'train f1', round(best_f1, 4))
    f1, p, r, out = run(val, best_t)
    print(json.dumps({'val_mean_f1': round(f1, 4), 'val_mean_p': round(p, 4), 'val_mean_r': round(r, 4), 'threshold': best_t, 'tuning': tune, 'n': len(out)}))
    zero = sum(1 for x in out if x['f1'] == 0)
    print('zero_f1', zero, 'of', len(out))
    print('BEST', sorted([(x['f1'], x['query']) for x in out], reverse=True)[:5])
    json.dump({'threshold': best_t, 'results': out, 'val_mean_f1': f1}, open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/dev-eval-scored2-v1.json', 'w'))

if __name__ == '__main__':
    main()
