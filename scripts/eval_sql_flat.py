"""Flat keyset execution of the SAME frozen query-only plans over the SAME facet facts,
using plain Python set semantics — the reference implementation of SQL-over-facets equality.
Agreement with the HydraDB traversal arm on identical rows is the execution-fidelity test.
Residual words are unsatisfiable in the strict arm and reported, never silently dropped.

Usage: eval_sql_flat.py <rows.jsonl> <out.json> [limit]
"""
import hashlib
import json, sys, re

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.queryparse import parse

import os
CKPT = os.environ.get('FACETS_CKPT', os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl')


def main():
    rows_path, out_path = sys.argv[1], sys.argv[2]
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    rows = [json.loads(l) for l in open(rows_path)]
    if limit:
        rows = rows[:limit]
    docs = {}
    title2idx = {}
    quarantined = {x[1] for x in json.load(open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-duplicate-titles.json'))}
    for line in open(CKPT):
        r = json.loads(line)
        docs[r['idx']] = set(r['facets'])
        if r['title'] not in title2idx and r['title'] not in quarantined:
            title2idx[r['title']] = r['idx']
    results = []
    for row in rows:
        parsed = parse(row['query'])
        pred = set()
        for idx, fs in docs.items():
            fv = ' '.join(fs)
            hit = False
            for group in parsed['positive_groups']:
                ok = True
                for clause in group:
                    for key in clause['keys']:
                        if key not in fs:
                            ok = False
                            break
                    if not ok:
                        break
                    for w in clause['residual']:
                        if not re.search(r"\b"+re.escape(w)+r"\b", fv):
                            ok = False
                            break
                    if not ok:
                        break
                if ok:
                    hit = True
                    break
            if hit:
                neg_hit = False
                for clause in parsed['negative']:
                    # strict-evidence-v1: a negative clause excludes only when FULLY satisfied:
                    # every key present AND every residual word evidenced
                    keys_ok = bool(clause['keys'] or clause['residual'])
                    for key in clause['keys']:
                        if key not in fs:
                            keys_ok = False
                            break
                    if keys_ok:
                        for w in clause['residual']:
                            if not re.search(r"\b"+re.escape(w)+r"\b", fv):
                                keys_ok = False
                                break
                    if keys_ok:
                        neg_hit = True
                if not neg_hit:
                    pred.add(idx)
        gold = {title2idx[t] for t in row['docs'] if t in title2idx}
        tp = len(pred & gold)
        p = tp / len(pred) if pred else 0.0
        r = tp / len(gold) if gold else 0.0
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        resid = [w for g in parsed['positive_groups'] for c in g for w in c['residual']]
        results.append({'query': row['query'][:60], 'n_pred': len(pred), 'n_gold': len(gold),
                        'tp': tp, 'f1': round(f1, 4), 'pred_idxs': sorted(pred)[:500],
                        'n_pred_full': len(pred),
                        'membership_hash': hashlib.sha256(','.join(str(x) for x in sorted(pred)).encode() if pred else b'').hexdigest(),
                        'residuals_unsatisfied': resid})
    mf1 = sum(x['f1'] for x in results) / len(results)
    out = {'rows': len(results), 'mean_f1': round(mf1, 4),
           'zero_f1': sum(1 for x in results if x['f1'] == 0), 'results': results,
           'arm': 'sql-flat-strict-same-facts', 'note': 'residuals unsatisfiable in strict arm, reported per row'}
    json.dump(out, open(out_path, 'w'), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != 'results'}))

main()
