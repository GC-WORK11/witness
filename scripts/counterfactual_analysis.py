"""Counterfactual support analysis over proof_paths: which independent supports must fail
for an answer to change. Verified via sandbox overlay replay against authoritative HydraDB.

Classification per (match, assertion):
  fatal        — withdrawing this single assertion removes the match (answer changes)
  proof_shift  — match survives but its proof path set changes (independent support exists)
  redundant    — match survives, proof unchanged apart from the withdrawn step
"""
import os
import json, urllib.request

API = 'http://127.0.0.1:8011'

def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try:
        return json.load(urllib.request.urlopen(req, timeout=30))
    except urllib.error.HTTPError as e:
        return {'http_error': e.code, 'body': e.read()[:200].decode(errors='replace')}

def query(seed_id, seed_label, predicate, overlay):
    body = {
        'raw_input': f'counterfactual probe {seed_label}',
        'mode': 'sandbox',
        'seeds': [{'entity_id': seed_id, 'label': seed_label}],
        'clauses': [{'predicate': predicate, 'seed_id': seed_id, 'operator': 'and'}],
        'overlay': overlay}
    return post('/v1/query', body)

def assertions_of(match):
    out = []
    for path in match.get('proof_paths') or []:
        for step in path.get('steps') or []:
            out.append(step)
    return out

def analyze(seed_id, seed_label, predicate):
    base = query(seed_id, seed_label, predicate, {'overlay_id': 'cf-base'})
    if base.get('status') not in ('ok', 'empty') and not base.get('matches'):
        return {'error': 'baseline failed', 'detail': str(base)[:200]}
    rows = []
    for m in base.get('matches', []):
        steps = assertions_of(m)
        seen = set()
        for step in steps:
            rid = step.get('assertion_id')
            if not rid or rid in seen:
                continue
            seen.add(rid)
            probe = query(seed_id, seed_label, predicate, {'withdraw_assertions': [rid]})
            if probe.get('http_error'):
                rows.append({'match': m['entity_id'], 'assertion': rid, 'class': 'probe_error'})
                continue
            still = next((x for x in probe.get('matches', []) if x['entity_id'] == m['entity_id']), None)
            if not still:
                cls = 'fatal'
            else:
                remaining = {s.get('assertion_id') for s in assertions_of(still)}
                original = {s.get('assertion_id') for s in steps}
                cls = 'proof_shift' if remaining != (original - {rid}) else 'redundant'
            rows.append({'match': m['entity_id'], 'assertion': rid, 'class': cls,
                         'excerpt': (step.get('excerpt') or '')[:80], 'source_id': step.get('source_id')})
    return {'seed': seed_id, 'predicate': predicate, 'n_matches': len(base.get('matches', [])),
            'support_analysis': rows,
            'summary': {'fatal': sum(1 for r in rows if r['class'] == 'fatal'),
                        'proof_shift': sum(1 for r in rows if r['class'] == 'proof_shift'),
                        'redundant': sum(1 for r in rows if r['class'] == 'redundant'),
                        'total_assertions_tested': len(rows)}}

def main():
    out = {}
    out['geena_davis_appeared_in'] = analyze('person:geena-davis', 'Geena Davis', 'APPEARED_IN')
    out['thelma_false_credit'] = analyze('person:thelma', 'Thelma', 'APPEARED_IN')
    out['ridley_scott_directed'] = analyze('person:ridley-scott', 'Ridley Scott', 'DIRECTED')
    json.dump(out, open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/counterfactual-v1.json', 'w'), indent=1)
    for k, v in out.items():
        print(k, '->', v.get('summary'), 'matches:', v.get('n_matches'))
        for r in (v.get('support_analysis') or [])[:6]:
            print('  ', r['class'], r['match'], r['assertion'][:26], '|', (r.get('excerpt') or '')[:50])

if __name__ == '__main__':
    main()
