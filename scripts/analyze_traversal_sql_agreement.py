"""Agreement analysis: HydraDB traversal-strict vs flat-SQL-strict on identical plans/facts.
Per query: set equality, jaccard, divergence rows. Output artifact closes the same-facts
execution-fidelity test. Usage: analyze_traversal_sql_agreement.py <traversal.json> <sqlflat.json> <out.json>
"""
import json, sys

tv = json.load(open(sys.argv[1]))
sq = json.load(open(sys.argv[2]))
out_path = sys.argv[3]

# positional join: both evals process the same rows file in order; row index is the canonical query id
sq_rows = sq['results']
report = []
agree = 0
total = 0
for qi, t in enumerate(tv['results']):
    if qi >= len(sq_rows):
        break
    s = sq_rows[qi]
    total += 1
    tpred = set(x for x in t.get('pred_idxs', []) if isinstance(x, int))
    # traversal results may not store pred_idxs; fall back to counts
    if 'pred_idxs' not in t:
        report.append({'qid': qi, 'query': t['query'], 'comparable': False, 'reason': 'traversal result lacks pred_idxs'})
        continue
    spred = set(s['pred_idxs'])
    if tpred == spred:
        agree += 1
    jac = len(tpred & spred) / len(tpred | spred) if (tpred | spred) else 1.0
    report.append({'qid': qi, 'query': t['query'], 'comparable': True, 'equal': tpred == spred,
                   'jaccard': round(jac, 4), 'n_traversal': len(tpred), 'n_sql': len(spred),
                   'only_traversal': sorted(tpred - spred)[:10], 'only_sql': sorted(spred - tpred)[:10]})
comparable = [r for r in report if r.get('comparable')]
out = {'queries': total, 'comparable': len(comparable), 'exact_agreement': agree,
       'agreement_rate': round(agree / len(comparable), 4) if comparable else None,
       'divergences': [r for r in comparable if not r['equal']][:40], 'rows': report}
json.dump(out, open(out_path, 'w'), indent=1)
print(json.dumps({k: v for k, v in out.items() if k not in ('rows', 'divergences')}))
