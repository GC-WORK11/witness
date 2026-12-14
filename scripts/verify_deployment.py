"""Post-deployment verification: run the key product proofs against any base URL.
Usage: python scripts/verify_deployment.py https://<deployed-host>  (default http://127.0.0.1:8021)
Exit non-zero on any failure. No credentials required — all endpoints are public-read product paths."""
import json, sys, time, urllib.request, urllib.error

BASE = (sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8021').rstrip('/')

def post(path, body, timeout=30):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=timeout))

def get(path, timeout=20):
    return json.load(urllib.request.urlopen(BASE + path, timeout=timeout))

results = []
def check(name, cond, extra=''):
    results.append((name, bool(cond)))
    print(('PASS' if cond else 'FAIL'), name, extra)

t0 = time.time()
# 1. deployment identity
try:
    meta = get('/v1/deployment-meta')
    check('deployment-meta reachable', meta.get('deployment') == 'vercel-serverless-sidecar', str(meta)[:90])
except Exception as e:
    check('deployment-meta reachable', False, str(e)[:80])

# 2. catalog resolve + credits with multi-source support visibility
try:
    res = post('/v1/catalog/resolve', {'q': 'Fight Club'})
    check('catalog resolve Fight Club', res.get('status') == 'ok' and res.get('matches'))
    cr = post('/v1/catalog/credits', {'entity_id': 'film:fight-club'})
    credits = cr.get('credits') or []
    fincher = next((c for c in credits if 'fincher' in str(c.get('entity_id', '')).lower()), None)
    sup = (fincher or {}).get('support', {})
    dirsup = sup.get('directed') or {}
    check('fincher credit carries 2 independent sources', dirsup.get('independent_sources', 0) >= 2,
          str(dirsup)[:100])
except Exception as e:
    check('catalog credits multi-source', False, str(e)[:90])

# 3. sandbox paste flow end-to-end
try:
    ra = post('/v1/sandbox/ingest', {'text': 'Fight Club is a 1999 film directed by David Fincher.', 'label': 'verifywsp'})
    rb = post('/v1/sandbox/ingest', {'text': 'Brad Pitt starred in Fight Club.', 'label': 'verifywsp'})
    check('sandbox ingest two inputs distinct sources',
          ra['extraction']['source_id'] != rb['extraction']['source_id'])
    fdir = next(f for f in ra['facts'] if f['type'] == 'DIRECTED')
    fstar = next(f for f in rb['facts'] if f['type'] == 'APPEARED_IN')
    overlay = {'overlay_id': 'verify', 'added_facts': list(ra['facts']) + list(rb['facts'])}
    q = {'schema_version': 'ic-006', 'mode': 'sandbox', 'overlay': overlay,
         'seeds': [{'seed_id': fdir['from_id'], 'label': 'f', 'kind': 'person'},
                   {'seed_id': fstar['from_id'], 'label': 'p', 'kind': 'person'}],
         'clauses': [{'seed_id': fdir['from_id'], 'kind': 'person', 'role': 'directed', 'operator': 'and'},
                     {'seed_id': fstar['from_id'], 'kind': 'person', 'role': 'appeared_in', 'operator': 'and'}]}
    qr = post('/v1/query', q)
    check('two-source conjunction answers', len(qr.get('matches') or []) >= 1)
except Exception as e:
    check('sandbox flow', False, str(e)[:90])

# 4. firstcall known example
try:
    fc = post('/v1/firstcall/prerequisites', {'nct_id': 'NCT07105709'}, timeout=45)
    fr = fc.get('registry_freshness') or {}
    check('firstcall known study answers with prerequisites',
          fc.get('status') == 'ok' and len(fc.get('prerequisites') or []) >= 1,
          f"registry_status={fr.get('registry_status')}")
except Exception as e:
    check('firstcall prerequisites', False, str(e)[:90])

# 5. honest failure classes
try:
    bad = post('/v1/firstcall/prerequisites', {'nct_id': 'NCT00000000'}, timeout=30)
    check('bogus id honest failure (not fabricated)', bad.get('status') in ('not_found', 'invalid_id', 'unavailable'), str(bad.get('status')))
except urllib.error.HTTPError as e:
    check('bogus id honest failure (not fabricated)', e.code in (400, 404), f'http {e.code}')
except Exception as e:
    check('bogus id honest failure (not fabricated)', False, str(e)[:80])

print(f'verified against {BASE} in {time.time()-t0:.1f}s')
ok = all(p for _, p in results)
print('DEPLOYMENT VERIFICATION', 'PASS' if ok else 'FAILURES PRESENT')
sys.exit(0 if ok else 1)
