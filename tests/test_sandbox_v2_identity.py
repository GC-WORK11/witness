"""Sandbox v2 identity proofs against a live engine. RAW POST outputs only:
facts arrays are concatenated exactly as returned (the browser flatMap contract),
never hand-merged. Run: python tests/test_sandbox_v2_identity.py [port]"""
import json, sys, urllib.request

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8011

def post(path, body, port=PORT):
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=20))

results = []
def check(name, cond, extra=''):
    results.append((name, bool(cond)))
    print(('PASS' if cond else 'FAIL'), name, extra)

WS = 'wsp-joint'

# ---------------------------------------------------------------- conjunction
# Input A contributes ONLY the director fact for the film; input B contributes
# ONLY the actor fact. Both share the workspace label so film keys join.
TA = "Fight Club is a 1999 film directed by David Fincher."
TB = "Brad Pitt starred in Fight Club."
ra = post('/v1/sandbox/ingest', {'text': TA, 'label': WS})
rb = post('/v1/sandbox/ingest', {'text': TB, 'label': WS})
check('distinct source ids per distinct input', ra['extraction']['source_id'] != rb['extraction']['source_id'])

# RAW concatenation — exactly what the browser sends: no merge, no dedupe
overlay = {'overlay_id': 'conj-test', 'added_facts': list(ra['facts']) + list(rb['facts'])}
f_dir = next((f for f in ra['facts'] if f['type'] == 'DIRECTED'), None)
f_star = next((f for f in rb['facts'] if f['type'] == 'APPEARED_IN'), None)
check('extractor: A yields DIRECTED, B yields APPEARED_IN', f_dir and f_star,
      f"types a={[f['type'] for f in ra['facts']]} b={[f['type'] for f in rb['facts']]}")
film = f_dir['to_id']
check('shared workspace film key joins across inputs', f_star['to_id'] == film, film)

def query_conj(ov):
    seeds = [
        {'seed_id': f_dir['from_id'], 'label': 'sb-fincher', 'kind': 'person'},
        {'seed_id': f_star['from_id'], 'label': 'sb-pitt', 'kind': 'person'},
    ]
    clauses = [
        {'seed_id': f_dir['from_id'], 'kind': 'person', 'role': 'directed', 'operator': 'and'},
        {'seed_id': f_star['from_id'], 'kind': 'person', 'role': 'appeared_in', 'operator': 'and'},
    ]
    return post('/v1/query', {'schema_version': 'ic-006', 'mode': 'sandbox', 'overlay': ov,
                              'seeds': seeds, 'clauses': clauses})

base = query_conj(overlay)
mbase = base.get('matches') or []
check('conjunction answers over exactly the two pasted sources', len(mbase) >= 1,
      f"matches={len(mbase)}")
if mbase:
    srcs = set()
    for step in mbase[0]['proof_paths'][0]['steps']:
        for x in step.get('support') or []:
            srcs.add(x['source_id'])
    check('proof carries BOTH input sources', srcs == {ra['extraction']['source_id'], rb['extraction']['source_id']},
          str(sorted(srcs))[:120])

# remove input A entirely -> conjunction must break (no director support)
ov_no_a = {**overlay, 'added_facts': list(rb['facts'])}
check('removing input A breaks the conjunction', len(query_conj(ov_no_a).get('matches') or []) == 0)
# remove input B entirely -> conjunction must break (no actor support)
ov_no_b = {**overlay, 'added_facts': list(ra['facts'])}
check('removing input B breaks the conjunction', len(query_conj(ov_no_b).get('matches') or []) == 0)

# ------------------------------------------------- duplicate assertion inputs
# Both inputs carry the SAME director claim (different surrounding text).
T1 = "Fight Club is a 1999 film directed by David Fincher. Brad Pitt starred in Fight Club."
T2 = "Yes indeed, Fight Club is a 1999 film directed by David Fincher. Brad Pitt starred in Fight Club."
r1 = post('/v1/sandbox/ingest', {'text': T1, 'label': WS})
r2 = post('/v1/sandbox/ingest', {'text': T2, 'label': WS})
d1 = next(f for f in r1['facts'] if f['type'] == 'DIRECTED')
d2 = next(f for f in r2['facts'] if f['type'] == 'DIRECTED')
check('same rid across inputs (shared workspace keys)', d1['id'] == d2['id'])
check('distinct evidence ids across inputs', d1['evidence'][0]['evidence_id'] != d2['evidence'][0]['evidence_id'])

dup_overlay = {'overlay_id': 'dup-test', 'added_facts': list(r1['facts']) + list(r2['facts'])}
seed = d1['from_id']
def query_dir(ov):
    return post('/v1/query', {'schema_version': 'ic-006', 'mode': 'sandbox', 'overlay': ov,
                              'seeds': [{'seed_id': seed, 'label': 'sb-fincher', 'kind': 'person'}],
                              'clauses': [{'seed_id': seed, 'kind': 'person', 'role': 'directed', 'operator': 'and'}]})
q0 = query_dir(dup_overlay)
m0 = q0.get('matches') or []
if m0:
    sup0 = sorted({x['source_id'] for x in m0[0]['proof_paths'][0]['steps'][0]['support']})
    check('duplicate assertion across distinct inputs: 2 independent supports from RAW concatenation', len(sup0) == 2, str(sup0)[:130])
else:
    check('duplicate assertion across distinct inputs: 2 independent supports from RAW concatenation', False, 'no match')

# withdraw input-1 evidence -> survives on input-2, proof CHANGED
w1 = {**dup_overlay, 'withdraw_evidence': [d1['evidence'][0]['evidence_id']]}
q1 = query_dir(w1)
m1 = q1.get('matches') or []
check('withdraw input-1 evidence -> survives on input-2', len(m1) == 1)
if m0 and m1:
    s1s = {x['source_id'] for x in m1[0]['proof_paths'][0]['steps'][0]['support']}
    check('surviving support is exactly input-2 source', s1s == {d2['evidence'][0]['source_id']}, str(s1s)[:90])
    proof0 = json.dumps(m0[0]['proof_paths'][0], sort_keys=True)
    proof1 = json.dumps(m1[0]['proof_paths'][0], sort_keys=True)
    check('proof changed after withdrawal', proof0 != proof1)
# withdraw whole source-1 -> survives
w2 = {**dup_overlay, 'withdraw_sources': [d1['evidence'][0]['source_id']]}
check('withdraw source-1 -> survives on input-2', len(query_dir(w2).get('matches') or []) == 1)
# withdraw both -> gone
w3 = {**dup_overlay, 'withdraw_sources': [d1['evidence'][0]['source_id'], d2['evidence'][0]['source_id']]}
check('withdraw both sources -> answer gone', len(query_dir(w3).get('matches') or []) == 0)

# ----------------------------------------------------- byte-identical re-paste
r1b = post('/v1/sandbox/ingest', {'text': T1, 'label': WS})
check('identical re-paste keeps same source id', r1b['extraction']['source_id'] == r1['extraction']['source_id'])
repaste_overlay = {'overlay_id': 'repaste-test', 'added_facts': list(r1['facts']) + list(r1b['facts'])}
qrp = query_dir(repaste_overlay)
mrp = qrp.get('matches') or []
if mrp:
    evids = [x['evidence_id'] for x in mrp[0]['proof_paths'][0]['steps'][0]['support']]
    check('byte-identical re-paste counts once (no duplicate support rows)', len(evids) == len(set(evids)) == 1,
          f"evids={len(evids)}")
else:
    check('byte-identical re-paste counts once (no duplicate support rows)', False, 'no match')

# ------------------------------------------------------------------- unicode
T3 = "🎬🍿 movies! Fight Club is a 1999 film directed by David Fincher."
r3 = post('/v1/sandbox/ingest', {'text': T3, 'label': 'uni'})
ev = r3['facts'][0]['evidence'][0] if r3['facts'] else None
check('unicode astral chars: offsets exactly slice the posted text',
      ev is not None and T3[ev['start_offset']:ev['end_offset']] == ev['quote'])

ok = all(p for _, p in results)
print('SANDBOX V2', 'ALL PASS' if ok else f'FAILURES: {[n for n, p in results if not p]}')
sys.exit(0 if ok else 1)
