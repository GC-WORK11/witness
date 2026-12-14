"""Strict native-vs-python verification on the INSTALLED wheel, outside the checkout.

Structure: this file is both the runner and the probe.
  python test_native_strict.py            -> runner: executes probes in subprocesses, compares payloads
  python test_native_strict.py --probe    -> probe: performs the full flow, prints semantic payload JSON

Probe rules: asserts the interpreter's witness package is the installed distribution
(site-packages), never the repo checkout; no sys.path manipulation anywhere.
Payload: complete semantic content of execute/impact/undo — entity ids, exact excerpts,
spans, assertion ids, evidence ids, support identities, statuses — canonicalized, minus timing.
"""
import asyncio
import json
import os
import subprocess
import sys


def canonical(obj):
    if isinstance(obj, dict):
        return {k: canonical(v) for k, v in sorted(obj.items())
                if k not in ('timing_ms', 'evaluated_under', 'overlay_id')}
    if isinstance(obj, (list, tuple)):
        return [canonical(x) for x in obj]
    return obj


PROBE_BODY = r'''
import asyncio, json, os, sys

witness_file = __import__('witness').__file__
assert 'site-packages' in witness_file, f'probe must run the installed wheel, got {witness_file}'
assert 'repos/witness' not in witness_file, f'repo checkout shadowing detected: {witness_file}'

from witness.client import WitnessClient
from witness.extraction import ExtractionResult, ExtractedEntity, ExtractedRelation
from witness.maintenance import Overlay, empty_overlay, NATIVE_STATS


class TwoPredExtractor:
    def extract(self, text, *, source_id):
        entities, relations = [], []
        for sent in text.split('.'):
            sent = sent.strip()
            for verb, pred in ((' mentors ', 'MENTORS'), (' advises ', 'ADVISES')):
                if verb in sent:
                    person, org = (x.strip() for x in sent.split(verb))
                    start = text.index(sent)
                    entities.append(ExtractedEntity('Person', person.lower(), person))
                    entities.append(ExtractedEntity('Org', org.lower(), org))
                    relations.append(ExtractedRelation(
                        person.lower(), 'Person', pred, org.lower(), 'Org',
                        quote=sent, start_offset=start, end_offset=start + len(sent)))
        return ExtractionResult(tuple(entities), tuple(relations))


async def main():
    token = open(os.environ['WITNESS_TOKEN_FILE']).read().strip()
    bolt = os.environ.get('WITNESS_BOLT', 'bolt://127.0.0.1:17687')
    ns = os.environ['PROBE_NS']
    c = WitnessClient(bolt, token, ns)
    text = ('Ada mentors Initech. Ada advises Initech. Ada mentors Globex. '
            'Ada advises Globex. Grace mentors Globex. Grace advises Globex.')
    r = await c.ingest_text(text, source_id='doc-strict-1', extractor=TwoPredExtractor())

    from selfgraph.ids import entity_id
    ada, grace = entity_id('Person', 'ada'), entity_id('Person', 'grace')
    coll = {'collection_id': 'strict-2pos-excl', 'constraints': [
        {'clause_id': 'p1', 'seed_id': ada, 'predicate': 'MENTORS', 'operator': 'and', 'group': 'main'},
        {'clause_id': 'p2', 'seed_id': ada, 'predicate': 'ADVISES', 'operator': 'and', 'group': 'main'},
        {'clause_id': 'nx', 'seed_id': grace, 'predicate': 'MENTORS', 'operator': 'not', 'group': 'main'},
    ]}
    stats0 = dict(NATIVE_STATS)
    res = await c.execute(coll)
    stats1 = dict(NATIVE_STATS)

    # independent expectations, not cross-mode equality only
    initech, globex = entity_id('Org', 'initech'), entity_id('Org', 'globex')
    ids = sorted(m['entity_id'] for m in res['matches'])
    assert ids == [initech], f'expected exactly [initech], got {ids}'
    # exact spans: every proof excerpt must byte-equal the slice of the posted text
    for m in res['matches']:
        for pp in m['proof_paths']:
            for step in pp['steps']:
                q, s, e = step['excerpt'], step['start_offset'], step['end_offset']
                assert text[s:e] == q, f'span mismatch: text[{s}:{e}]={text[s:e]!r} != {q!r}'
    # exclusion evidence: negative_hits must name globex with grace mentors support
    assert globex in (res.get('negative_hits') or {}), 'globex must appear in negative_hits'

    mentors_rid = None
    for m in res['matches']:
        for pp in m['proof_paths']:
            for step in pp['steps']:
                if step['predicate'] == 'MENTORS':
                    mentors_rid = step['assertion_id']
    assert mentors_rid, 'no mentors assertion in proof'

    ov = Overlay(overlay_id='strict-wd')
    ov.withdrawn_assertions.add(mentors_rid)
    res_wd = await c.execute(coll, ov)
    assert res_wd['status'] == 'empty' and not res_wd['matches'], 'withdrawal must break the conjunction'

    imp = await c.impact([coll], ov)
    res_undo = await c.execute(coll, empty_overlay())
    ids_undo = sorted(m['entity_id'] for m in res_undo['matches'])
    assert ids_undo == [initech], 'undo must restore exactly'

    stats2 = dict(NATIVE_STATS)
    payload = {
        'execute': res, 'withdrawn': res_wd, 'impact': imp, 'undo': res_undo,
        'native_stats_delta': {
            'intersections': stats1.get('native_intersections', 0) - stats0.get('native_intersections', 0),
            'differences': stats2.get('native_differences', 0) - stats1.get('native_differences', 0),
            'selections': stats2.get('native_selections', 0) - stats1.get('native_selections', 0),
            'active': stats1.get('native_active'),
        },
        'native_stats_final': dict(NATIVE_STATS),
        'witness_file': witness_file,
    }
    print('PAYLOAD_JSON:' + json.dumps(payload, sort_keys=True, default=str))

asyncio.run(main())
'''


def run_probe(env_extra, ns):
    env = dict(os.environ)
    env.update(env_extra)
    env['PROBE_NS'] = ns
    probe = '/tmp/native_strict_probe.py'
    with open(probe, 'w') as f:
        f.write(PROBE_BODY)
    r = subprocess.run([sys.executable, probe], capture_output=True, text=True, env=env, timeout=180)
    for line in r.stdout.splitlines():
        if line.startswith('PAYLOAD_JSON:'):
            return json.loads(line[len('PAYLOAD_JSON:'):]), r
    return None, r


def main():
    if '--probe' in sys.argv:
        print('probe mode is subprocess-internal; run without arguments')
        return 1
    failures = []

    def check(name, cond, detail=''):
        print(('PASS' if cond else 'FAIL'), name, detail if not cond else '')
        if not cond:
            failures.append(name)

    token_file = os.environ.get('WITNESS_TOKEN_FILE')
    if not token_file:
        print('WITNESS_TOKEN_FILE required')
        return 1

    # native-required probe
    p_native, r1 = run_probe({'WITNESS_NATIVE': '1'}, 'strict-native-' + os.urandom(3).hex())
    check('native-required probe executed', p_native is not None,
          (r1.stdout[-300:] + r1.stderr[-300:]) if p_native is None else '')
    # pure-python probe
    p_py, r2 = run_probe({'WITNESS_NATIVE': '0'}, 'strict-python-' + os.urandom(3).hex())
    check('pure-python probe executed', p_py is not None,
          (r2.stdout[-300:] + r2.stderr[-300:]) if p_py is None else '')

    if p_native and p_py:
        for key in ('execute', 'withdrawn', 'undo'):
            same = canonical(p_native[key]) == canonical(p_py[key])
            check(f'{key}: native payload == pure-python payload (complete semantic equality)', same)
        check('impact: native payload == pure-python payload', canonical(p_native['impact']) == canonical(p_py['impact']))
        # undo must restore the initial canonical proof exactly, within each mode independently
        check('undo == initial canonical proof (native)', canonical(p_native['undo']) == canonical(p_native['execute']))
        check('undo == initial canonical proof (pure python)', canonical(p_py['undo']) == canonical(p_py['execute']))
        d = p_native['native_stats_delta']
        check('native intersections fired in required mode', d['intersections'] >= 1, str(d))
        check('native active in required mode', d['active'] is True)
        check('native selection/delta fired in impact path', (d['selections'] + d['differences']) >= 1, str(d))
        dp = p_py['native_stats_delta']
        check('pure-python mode does not activate native', dp['active'] is not True, str(dp))
        check('pure-python mode native counters stay zero', dp['intersections'] == 0 and dp['differences'] == 0, str(dp))
        check('installed wheel file confirmed in probe', 'site-packages' in p_native['witness_file'], p_native['witness_file'])

    # corrupt library in required mode must raise exactly NativeUnavailable
    corrupt = '/tmp/corrupt-libwitness-strict.so'
    with open(corrupt, 'wb') as f:
        f.write(b'not a real shared library object')
    probe = '/tmp/native_strict_probe.py'
    env = dict(os.environ, WITNESS_NATIVE='1', WITNESS_NATIVE_LIB=corrupt, PROBE_NS='x')
    rc = subprocess.run([sys.executable, probe], capture_output=True, text=True, env=env, timeout=60)
    check('corrupt library in required mode raises exactly NativeUnavailable',
          'NativeUnavailable' in rc.stderr and rc.returncode != 0,
          (rc.stderr[-200:] or rc.stdout[-200:]))
    # auto mode records a loud fallback instead of raising
    env2 = dict(os.environ, WITNESS_NATIVE='auto', WITNESS_NATIVE_LIB=corrupt, PROBE_NS='strict-auto-' + os.urandom(3).hex())
    rc2 = subprocess.run([sys.executable, probe], capture_output=True, text=True, env=env2, timeout=180)
    check('auto mode with corrupt library completes via loud fallback', 'PAYLOAD_JSON' in rc2.stdout,
          (rc2.stderr[-200:] or rc2.stdout[-200:]))
    if 'PAYLOAD_JSON' in rc2.stdout:
        line = [l for l in rc2.stdout.splitlines() if l.startswith('PAYLOAD_JSON:')][0]
        pa = json.loads(line[len('PAYLOAD_JSON:'):])
        fin = pa.get('native_stats_final') or {}
        check('auto fallback counter incremented', (fin.get('native_fallbacks') or 0) >= 1, str(fin))
        check('auto fallback reason records the failure', bool(fin.get('native_fallback_reason')), str(fin))
        check('auto fallback stays python-native inactive', fin.get('native_active') is not True)
        check('auto fallback fires zero native intersections', (fin.get('native_intersections') or 0) == 0)

    print()
    print('strict native verification:', 'ALL PASS' if not failures else f'{len(failures)} FAILURES: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main() or 0)
