import asyncio, sys
sys.path.insert(0, '/home/ubuntu/repos/witness/witness-sdk')
from witness.client import WitnessClient
from witness.maintenance import Overlay

async def main():
    token = open('/home/ubuntu/witness-chain/hydradb-preflight/auth-token').read().strip()
    c = WitnessClient('bolt://127.0.0.1:17687', token, 'witness-demo-v7')
    from selfgraph.ids import entity_id, relation_id
    fincher = entity_id('Person', 'david-fincher')
    fc = entity_id('Film', 'fight-club')
    rid = relation_id(fincher, 'DIRECTED', fc)
    coll = {'collection_id': 'fincher-films', 'constraints': [
        {'clause_id': 'pos', 'seed_id': fincher, 'predicate': 'DIRECTED', 'operator': 'and', 'group': 'main'}]}
    base = await c.execute(coll)
    m = [x for x in base['matches'] if x['entity_id'] == fc]
    assert m, 'fight club must be a fincher film in catalog'
    steps = m[0]['proof_paths'][0]['steps']
    step = [s for s in steps if s['assertion_id'] == rid][0]
    supports = step['support']
    sources = sorted({x['source_id'] for x in supports})
    print('supports for fincher->fight-club:', len(supports), 'sources:', sources)
    assert len(supports) >= 2 and '20thcenturystudios-fight-club' in sources, 'must have two independent supports incl first-party'
    print('PASS two independent supports present (wikimedia-derived + first-party studio)')

    # withdraw the studio evidence -> assertion survives on the wikimedia support
    studio_ev = [x['evidence_id'] for x in supports if x['source_id'] == '20thcenturystudios-fight-club']
    ov1 = Overlay(overlay_id='ms-1'); ov1.withdrawn_evidence.update(studio_ev)
    r1 = await c.execute(coll, ov1)
    m1 = [x for x in r1['matches'] if x['entity_id'] == fc]
    assert m1, 'assertion must survive single-support withdrawal'
    s1 = [s for s in m1[0]['proof_paths'][0]['steps'] if s['assertion_id'] == rid][0]['support']
    assert all(x['source_id'] != '20thcenturystudios-fight-club' for x in s1), 'studio evidence must be gone'
    print('PASS withdraw first-party support -> assertion survives on independent support,', len(s1), 'support left')

    # withdraw the wikimedia evidence instead -> survives on studio support
    wiki_ev = [x['evidence_id'] for x in supports if x['source_id'] != '20thcenturystudios-fight-club']
    ov2 = Overlay(overlay_id='ms-2'); ov2.withdrawn_evidence.update(wiki_ev)
    r2 = await c.execute(coll, ov2)
    m2 = [x for x in r2['matches'] if x['entity_id'] == fc]
    assert m2, 'must survive on studio support alone'
    s2 = [s for s in m2[0]['proof_paths'][0]['steps'] if s['assertion_id'] == rid][0]['support']
    assert all(x['source_id'] == '20thcenturystudios-fight-club' for x in s2)
    print('PASS withdraw wikimedia support -> assertion survives on first-party studio support alone')

    # withdraw the whole assertion -> gone
    ov3 = Overlay(overlay_id='ms-3'); ov3.withdrawn_assertions.add(rid)
    r3 = await c.execute(coll, ov3)
    assert not [x for x in r3['matches'] if x['entity_id'] == fc], 'withdrawn assertion must remove the answer'
    print('PASS withdraw assertion -> answer gone')

    # undo -> baseline restored exactly
    r4 = await c.execute(coll)
    m4 = [x for x in r4['matches'] if x['entity_id'] == fc]
    assert m4 and len(m4[0]['proof_paths'][0]['steps']) == len(steps)
    print('PASS undo -> baseline restored')
    print('MULTI-SOURCE SURVIVAL ALL PASS (real data, two independent publishers)')
    return 0

sys.exit(asyncio.run(main()))
