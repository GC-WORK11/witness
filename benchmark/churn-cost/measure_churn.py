#!/usr/bin/env python3
"""Churn-cost benchmark: correctness-maintenance cost under fact corrections.

Measures, on any running witness deployment:
  1. witness impact-computation latency for a real correction (withdraw one credit relation)
     against the seeded saved collections
  2. witness scaling with collection count (the honest current limitation: the engine
     re-verifies every requested collection regardless of affectedness)

The vector-RAG comparison is arithmetic on a batch-amortized measured constant: exact dense
retrieval latency per query over the 5.23M-passage HotpotQA corpus on this machine class
(35.5 ms/query retrieval-only in the 2,000-query train-cohort measurement run). Scaling that
constant to N standing answers is a retrieval-only arithmetic estimate, excluding answer
regeneration; it is not a strict universal lower bound or a portable hardware constant.

Usage: python3 measure_churn.py [base_url]   — default http://localhost:8060
The deployment must carry the seeded demo collections (the public demo image does).
Writes churn-measurement.json next to this script's output dir argument or cwd.
"""
import json, sys, time, urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:8060'

def post(path, body, timeout=120):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read())
    return out, (time.perf_counter() - t0) * 1000

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read())

def main():
    cols = get('/v1/collections')['collections']
    ids = [c['collection_id'] for c in cols]
    creds, _ = post('/v1/catalog/credits', {'q': 'Inglourious Basterds'})
    pitt = [c for c in creds['credits'] if 'Pitt' in c['name']][0]
    rid = pitt['relation_ids']['cast']

    result = {'base_url': BASE, 'collections': len(ids), 'target_relation': rid,
              'measurements': {}}

    for n in sorted({1, len(ids)}):
        sel = ids[:n]
        post('/v1/maintenance/impact', {'collection_ids': sel, 'overlay': {'withdraw_assertions': [rid]}})
        lat = []
        affected = None
        for _ in range(4):
            out, ms = post('/v1/maintenance/impact', {'collection_ids': sel, 'overlay': {'withdraw_assertions': [rid]}})
            lat.append(round(ms, 1))
            a = out.get('affected')
            affected = len(a) if isinstance(a, list) else a
        result['measurements'][f'{n}_collections'] = {
            'latencies_ms': lat, 'mean_ms': round(sum(lat)/len(lat), 1), 'affected': affected}

    # irrelevant-fact control: zero collections affected
    creds2, _ = post('/v1/catalog/credits', {'q': 'Pulp Fiction'})
    rid2 = list(creds2['credits'][0]['relation_ids'].values())[0]
    post('/v1/maintenance/impact', {'collection_ids': ids, 'overlay': {'withdraw_assertions': [rid2]}})
    lat = []
    for _ in range(4):
        out, ms = post('/v1/maintenance/impact', {'collection_ids': ids, 'overlay': {'withdraw_assertions': [rid2]}})
        lat.append(round(ms, 1))
    result['measurements']['irrelevant_fact_control'] = {
        'latencies_ms': lat, 'mean_ms': round(sum(lat)/len(lat), 1),
        'affected': len(out.get('affected', [])) if isinstance(out.get('affected'), list) else out.get('affected'),
        'note': 'zero-affected control — isolates per-collection re-verification cost from re-derivation cost'}

    result['vector_rag_comparison'] = {
        'batch_amortized_exact_scan_ms_per_query': 35.5,
        'basis': 'exact dot-product scan of the full 5,233,329-passage HotpotQA corpus, batch-amortized in the train-cohort retrieval run (2000 queries in 71s CPU, retrieval-only)',
        'excludes': 'answer regeneration cost entirely — vector figures are retrieval-only arithmetic estimates, not strict universal lower bounds',
        'revalidation_ms_arithmetic_estimate': {str(n): round(n * 35.5) for n in (100, 1000, 10000)}}
    result['ratios'] = {
        'status': 'not_established',
        'reason': 'the current engine re-verifies requested collections and no 100/1,000/10,000-standing-answer Witness measurement exists; one-collection wall latency cannot be extrapolated',
    }
    result['honest_limitation'] = ('the current engine re-verifies every requested collection regardless of '
        'affectedness; compare the zero-affected control in these measurements. Public wall latency includes '
        'network/deployment overhead, so ratios are environment-specific and not portable server-compute constants. '
        'The asymptotic advantage requires the reverse-dependency index described in README — implemented as '
        'measurement-facing evidence, not yet as production indexing.')

    with open('churn-measurement.json', 'w') as f:
        json.dump(result, f, indent=1)
    print(json.dumps({'vector_rag_revalidation_ms_arithmetic_estimate': result['vector_rag_comparison']['revalidation_ms_arithmetic_estimate'], 'ratios': result['ratios']}, indent=1))
    print('written churn-measurement.json')

if __name__ == '__main__':
    main()
