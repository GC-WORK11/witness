#!/usr/bin/env python3
import json
import sys
import urllib.request
import urllib.error

BASE = 'http://127.0.0.1:8011'


def call(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, headers={'Content-Type': 'application/json'}, method='POST' if body is not None else 'GET')
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def paired(role):
    return {
        'schema_version': 'ic-006', 'mode': 'live',
        'seeds': [{'label': 'Quentin Tarantino', 'kind': 'person'}, {'label': 'Brad Pitt', 'kind': 'person'}],
        'clauses': [{'seed': 'Quentin Tarantino', 'role': role, 'operator': 'and'}, {'seed': 'Brad Pitt', 'role': 'appeared', 'operator': 'and'}],
        'bounds': {'max_results': 20, 'timeout_ms': 5000},
    }


def main():
    checks = []
    code, health = call('/v1/health')
    checks.append(('health', code == 200 and health['status'] == 'ok'))

    code, directed = call('/v1/query', paired('directed'))
    checks.append(('paired directed finds Inglourious only', code == 200 and [m['entity_id'] for m in directed['matches']] == ['film:inglourious-basterds']))
    proof = directed['matches'][0]['proof_paths'][0]['steps']
    checks.append(('proof quote offsets and provenance', all(s['support'] and all(e['provenance'] == 'catalog' for e in s['support']) for s in proof)))

    changed = paired('wrote')
    code, diff = call('/v1/query/diff', {'schema_version': 'ic-006', 'request_id': 'verify-diff', 'base': paired('directed'), 'changed': changed})
    added = [x['entity_id'] for x in diff['difference']['added']]
    retained = [x['entity_id'] for x in diff['difference']['retained']]
    checks.append(('directed-to-wrote diff', added == ['film:true-romance'] and retained == ['film:inglourious-basterds']))

    ev = proof[0]['support'][0]
    path = f"/v1/sources/{ev['source_id']}/versions/{ev['source_version']}/passage?start={ev['start_offset']}&end={ev['end_offset']}"
    code, passage = call(path)
    checks.append(('source passage exact', code == 200 and passage['passage'] == ev['quote'] and passage['rights']['license'] == 'CC BY-SA 4.0' and passage['rights']['attribution_required'] is True))

    sandbox = paired('directed')
    sandbox['mode'] = 'sandbox'
    sandbox['overlay'] = {'overlay_id': 'verify-replacement', 'replace_sources': [{'source_id': 'catalog-quest-2479', 'title': 'Inglourious Basterds', 'normalized_text': 'Visitor replacement: Inglourious Basterds is a film starring Brad Pitt.', 'provenance': 'visitor-supplied'}]}
    code, overlay = call('/v1/query', sandbox)
    checks.append(('sandbox replacement loses sole support', code == 200 and overlay['status'] == 'empty' and overlay['overlay_applied']))

    bad = paired('directed')
    bad['mode'] = 'sandbox'
    bad['overlay'] = {'replace_sources': [{'source_id': 'catalog-quest-2479', 'normalized_text': 'x' * 20001}]}
    code, badresp = call('/v1/query', bad)
    checks.append(('oversized overlay fails closed', badresp['status'] == 'failed' and badresp['errors'][0]['code'] == 'overlay_invalid'))

    league_probe = {
        'schema_version': 'ic-006', 'mode': 'live',
        'seeds': [{'label': 'Penny Marshall', 'kind': 'person'}],
        'clauses': [{'seed': 'Penny Marshall', 'role': 'directed', 'operator': 'and'}],
    }
    code, league_q = call('/v1/query', league_probe)
    penny_steps = [s for m in league_q['matches'] for p in m['proof_paths'] for s in p['steps'] if s['object_id'] == 'film:a-league-of-their-own' and s['predicate'] == 'DIRECTED']
    penny_rid = penny_steps[0]['assertion_id'] if penny_steps else 'missing'
    impact_body = {'collection_ids': ['league-directed-not-madonna', 'madame-directed-written'], 'overlay': {'overlay_id': 'withdraw-disputed-penny', 'withdraw_assertions': [penny_rid]}}
    code, impact = call('/v1/maintenance/impact', impact_body)
    affected = {x['collection_id']: x for x in impact['affected']}
    checks.append(('assertion withdrawal loses league result', 'league-directed-not-madonna' in affected and any(x['entity_id'] == 'film:a-league-of-their-own' for x in affected['league-directed-not-madonna']['difference']['lost'])))
    checks.append(('dependency index skipped unrelated collection', 'madame-directed-written' in impact['skipped_collections'] and impact['rerun_all_equivalent']))

    madonna_fact = {
        'id': 'overlay:visitor-madonna-league', 'from_id': 'person:madonna', 'type': 'DIRECTED', 'to_id': 'film:a-league-of-their-own',
        'evidence': [{'evidence_id': 'overlay-evidence-madonna', 'source_id': 'visitor-supplied', 'source_version': 'visitor:1', 'chunk_id': None, 'quote': 'directed by Madonna', 'start_offset': 0, 'end_offset': 19, 'provenance': 'visitor-supplied'}]
    }
    code, impact_neg = call('/v1/maintenance/impact', {'collection_ids': ['league-directed-not-madonna'], 'overlay': {'overlay_id': 'false-madonna-credit', 'added_facts': [madonna_fact]}})
    neg_aff = impact_neg['affected'][0] if impact_neg['affected'] else None
    checks.append(('negative clause excludes on added fact', neg_aff is not None and any(x['entity_id'] == 'film:a-league-of-their-own' for x in neg_aff['difference']['lost'])))

    mad_probe = {
        'schema_version': 'ic-006', 'mode': 'live',
        'seeds': [{'label': 'Mervyn LeRoy', 'kind': 'person'}],
        'clauses': [{'seed': 'Mervyn LeRoy', 'role': 'directed', 'operator': 'and'}],
    }
    code, mad_q = call('/v1/query', mad_probe)
    mervyn_evs = [e['evidence_id'] for m in mad_q['matches'] for p in m['proof_paths'] for s in p['steps'] for e in s['support'] if 'catalog-primary' in (e['source_id'] or '') or 'catalog-quest' in (e['source_id'] or '')]
    mervyn_ev = mervyn_evs[0] if mervyn_evs else 'missing'
    code, impact2 = call('/v1/maintenance/impact', {'collection_ids': ['madame-directed-written'], 'overlay': {'overlay_id': 'withdraw-one-citation', 'withdraw_evidence': [mervyn_ev]}})
    diff2 = impact2['affected'][0]['difference'] if impact2['affected'] else {'retained': [], 'lost': []}
    checks.append(('proof changed while membership retained', diff2['retained'] and diff2['retained'][0]['entity_id'] == 'film:madame-curie-film' and diff2['retained'][0]['proof_status'] == 'changed'))

    added_fact = {
        'id': 'overlay:visitor-directed-1', 'from_id': 'person:not-a-real-person', 'type': 'DIRECTED', 'to_id': 'film:madame-curie-film',
        'evidence': [{'evidence_id': 'overlay-evidence-1', 'source_id': 'visitor-supplied', 'source_version': 'visitor:1', 'chunk_id': None, 'quote': 'directed by Not A Real Person', 'start_offset': 0, 'end_offset': 29, 'provenance': 'visitor-supplied'}]
    }
    code, impact3 = call('/v1/maintenance/impact', {'collection_ids': ['previously-empty'], 'overlay': {'overlay_id': 'visitor-credit', 'added_facts': [added_fact]}})
    checks.append(('previously empty collection gains visitor fact', impact3['affected'][0]['difference']['added'][0]['entity_id'] == 'film:madame-curie-film'))

    print(json.dumps({'checks': checks, 'passed': sum(x[1] for x in checks), 'total': len(checks)}, indent=2))
    return 0 if all(x[1] for x in checks) else 1


if __name__ == '__main__':
    sys.exit(main())
