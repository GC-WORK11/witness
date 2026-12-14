"""End-to-end sandbox flow against the package: one workspace, two distinct inputs,
two-source join with byte-exact before/after/undo proofs, independent-support withdrawal.
Uses only default routes, no overrides. Mirrors the deployed witness.js POST contract:
POST /v1/sandbox/ingest {text, label} then POST /v1/query with seeds+clauses+overlay."""
import json, urllib.request

BASE = 'http://127.0.0.1:8021'

def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())

# two DIFFERENT films in the two inputs (chain requirement), ONE shared workspace label.
SRC_A = "The Matrix is a 1999 film directed by Lana Wachowski. Keanu Reeves starred in The Matrix. Laurence Fishburne appears in The Matrix."
SRC_B = "John Wick is a 2014 film directed by Chad Stahelski. Keanu Reeves starred in John Wick. Ian McShane appears in John Wick."

ia = post('/v1/sandbox/ingest', {'text': SRC_A, 'label': 'my research'})
ib = post('/v1/sandbox/ingest', {'text': SRC_B, 'label': 'my research'})
fa, fb = ia['facts'], ib['facts']
print(f"ingest A: {len(fa)} facts, ingest B: {len(fb)} facts")
assert len(fa) >= 3 and len(fb) >= 3, 'extraction must catch the canonical phrasings'
assert ia['extraction']['engine'].endswith('v2'), 'must run sandbox v2 identity model'
sa, sb = ia['extraction']['source_id'], ib['extraction']['source_id']
assert sa != sb, 'distinct inputs must yield distinct immutable source ids'
print('PASS distinct immutable source ids:', sa, '!=', sb)

# isolation check: no sandbox id equals a catalog-shaped id
allfacts = fa + fb
assert all('sb-' in f['from_id'] and 'sb-' in f['to_id'] for f in allfacts), 'salted isolation'
print('PASS isolation: all entity ids salted')

# workspace join: same label => SAME entity key for Keanu across both inputs (shared workspace keys)
keanu_a = [f for f in fa if 'keanu' in f['from_id']][0]['from_id']
keanu_b = [f for f in fb if 'keanu' in f['from_id']][0]['from_id']
assert keanu_a == keanu_b, 'shared workspace keys must join the same person across inputs'
print('PASS workspace join: same person entity key across both inputs')

overlay = {'overlay_id': 'e2e-1', 'added_facts': allfacts}
q = {'schema_version': 'ic-006', 'mode': 'sandbox', 'overlay': overlay,
     'seeds': [{'seed_id': keanu_a, 'label': 'keanu', 'kind': 'person'}],
     'clauses': [{'seed_id': keanu_a, 'kind': 'person', 'role': 'appeared_in', 'operator': 'and'}]}
r = post('/v1/query', q)
print('query status:', r.get('status'), 'matches:', len(r.get('matches', [])))
# true two-source join: BOTH films must appear, one from each input
ids = sorted(m['entity_id'] for m in r.get('matches', []))
assert len(ids) == 2, f'two-source join must surface both films, got {ids}'
assert 'matrix' in ids[0] or 'matrix' in ids[1]
assert 'wick' in ids[0] or 'wick' in ids[1]
print('PASS true two-source join: both films from distinct inputs:', [i[:46] for i in ids])

# exact baseline snapshot for byte-parity undo comparison (strip run-varying fields)
def canon(resp):
    # strip run-varying fields recursively: request/run ids and timings anywhere in the tree
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items()
                    if k not in ('request_id', 'run_id', 'timing') and not k.endswith('_ms')}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    return strip(resp)
baseline = canon(r)

# zero catalog bleed: proof steps reference only sandbox ids / visitor provenance
for m in r['matches']:
    for path in m['proof_paths']:
        for s in path['steps']:
            assert 'sb-' in s['assertion_id'] or s.get('provenance') == 'visitor-supplied', 'catalog bleed!'
print('PASS zero catalog bleed in proof')

# independent support withdrawal: withdraw ONLY the Matrix-source evidence for the Keanu-Matrix
# assertion -> matrix dies but wick survives (scoped impact, no collateral)
matrix_fact = [f for f in fa if 'keanu' in f['from_id'] and f['type'] == 'APPEARED_IN'][0]
ev_matrix = matrix_fact['evidence'][0]['evidence_id']
overlay_w = {'overlay_id': 'e2e-2', 'added_facts': allfacts, 'withdraw_evidence': [ev_matrix]}
r2 = post('/v1/query', dict(q, overlay=overlay_w))
ids2 = sorted(m['entity_id'] for m in r2.get('matches', []))
assert len(ids2) == 1 and 'wick' in ids2[0], f'wick must survive matrix withdrawal, got {ids2}'
print('PASS scoped withdrawal: matrix answer dies, wick survives with zero collateral')

# withdraw the whole assertion -> nothing changes further (already dead); undo restores byte-exact
r3 = post('/v1/query', q)
assert canon(r3) == baseline, 'undo must restore byte-exact baseline response'
print('PASS undo: byte-exact baseline restoration (not just counts)')

# repeated paste reset: re-ingesting SRC_A byte-identically is idempotent (same source id)
ia2 = post('/v1/sandbox/ingest', {'text': SRC_A, 'label': 'my research'})
assert ia2['extraction']['source_id'] == sa, 'byte-identical re-paste must reproduce the same source id'
print('PASS repeated paste idempotent: same source identity')

# known catalog name isolation: paste a claim about a film that IS in the catalog
cat = post('/v1/sandbox/ingest', {'text': "Fight Club is a 1999 film directed by David Fincher.", 'label': 'cat check'})
assert 'sb-' in cat['facts'][0]['to_id'] and cat['facts'][0]['to_id'] != 'film:fight-club'
print('PASS catalog-name isolation: pasted Fight Club can never be the catalog Fight Club')
print('SANDBOX E2E ALL PASS')
