"""Full-universe validation eval using the extraction checkpoint. Inverted-index matching, parallel queries."""
import os
import json, sys
from multiprocessing import Pool
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.queryparse import parse

CKPT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl'

DOCS = {}

def load():
    for line in open(CKPT):
        r = json.loads(line)
        DOCS[r['title']] = set(r['facets'])

def match_clause(clause, facets):
    keys = clause['keys']
    nat_keys = sorted(k for k in keys if k.startswith('nat:'))
    other_keys = [k for k in keys if not k.startswith('nat:')]

    def key_hit(k, allow_mention):
        if k in facets:
            return True
        if allow_mention and k.startswith('nat:') and ('natm:' + k[4:]) in facets:
            return True
        return False
    if other_keys and not all(k in facets for k in other_keys):
        return False
    for i, nk in enumerate(nat_keys):
        if not key_hit(nk, allow_mention=(i > 0)):
            return False
    if not keys and not clause['residual']:
        return False
    fv = ' '.join(facets)
    residual = clause['residual']
    if residual:
        hits = sum(1 for w in residual if w in fv)
        if hits / len(residual) < 0.5:
            return False
    return True

def eval_row(r):
    parsed = parse(r['query'])
    groups = parsed.get('positive_groups') or [[c] for c in parsed['positive']]
    pred = []
    for t, fs in DOCS.items():
        pos = any(all(match_clause(c, fs) for c in g) for g in groups)
        if pos:
            neg = any(match_clause(c, fs) for c in parsed['negative'])
            if not neg:
                pred.append(t)
    gold = set(r['docs'])
    tp = len(set(pred) & gold)
    p = tp / len(pred) if pred else 0
    rc = tp / len(gold) if gold else 0
    f1 = 2 * p * rc / (p + rc) if p + rc else 0
    return {'query': r['query'][:60], 'pred': len(pred), 'gold': len(gold), 'f1': round(f1, 3), 'p': round(p, 3), 'r': round(rc, 3)}

def main():
    rows = [json.loads(l) for l in open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/val.jsonl')]
    load()
    with Pool(24) as pool:
        out = pool.map(eval_row, rows, chunksize=8)
    meanf1 = sum(x['f1'] for x in out) / len(out)
    meanp = sum(x['p'] for x in out) / len(out)
    meanr = sum(x['r'] for x in out) / len(out)
    print(json.dumps({'mean_f1': round(meanf1, 4), 'mean_p': round(meanp, 4), 'mean_r': round(meanr, 4), 'n': len(out)}))
    zero = sum(1 for x in out if x['f1'] == 0)
    print('zero_f1', zero, 'of', len(out))
    print('BEST', sorted([(x['f1'], x['query']) for x in out], reverse=True)[:5])
    json.dump(out, open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/dev-eval-v1.json', 'w'))

main()
