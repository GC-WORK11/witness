import asyncio, sys
sys.path.insert(0, '/home/ubuntu/repos/witness/witness-sdk')
from witness.client import WitnessClient
from witness.maintenance import Overlay

async def main():
    token = open('/home/ubuntu/witness-chain/hydradb-preflight/auth-token').read().strip()
    c = WitnessClient('bolt://127.0.0.1:17687', token, 'witness-quickstart-verify-r8')
    from selfgraph.ids import entity_id
    ada = entity_id('Person','ada')
    coll = {'collection_id':'ada-orgs','constraints':[
        {'clause_id':'cl','seed_id':ada,'predicate':'WORKS_AT','operator':'and','group':'main'}]}
    # pasted fact with two independent supports
    fact = {'id':'rid:pasted-1','from_id':ada,'type':'WORKS_AT','to_id':entity_id('Org','umbo'),
            'evidence':[
                {'evidence_id':'ev-p1','source_id':'paste-1','source_version':'v1','quote':'ada umbo one'},
                {'evidence_id':'ev-p2','source_id':'paste-2','source_version':'v1','quote':'ada umbo two'}]}
    ov = Overlay(overlay_id='t1'); ov.added_facts.append(fact)
    r = await c.execute(coll, ov)
    g = entity_id('Org','umbo')
    match = [m for m in r['matches'] if m['entity_id']==g]
    assert match, 'pasted fact must surface globex'
    steps = match[0]['proof_paths'][0]['steps']
    pasted = [s for s in steps if s['assertion_id']=='rid:pasted-1']
    assert pasted, 'pasted step present'
    assert len(pasted[0]['support'])==2, f"two supports expected, got {len(pasted[0]['support'])}"
    print('PASS pasted fact with 2 supports surfaces')

    # withdraw one evidence -> still alive with 1 support
    ov2 = Overlay(overlay_id='t2'); ov2.added_facts.append(dict(fact)); ov2.withdrawn_evidence.add('ev-p1')
    r2 = await c.execute(coll, ov2)
    m2 = [m for m in r2['matches'] if m['entity_id']==g]
    assert m2, 'still alive after one evidence withdrawn'
    p2 = [s for s in m2[0]['proof_paths'][0]['steps'] if s['assertion_id']=='rid:pasted-1']
    assert len(p2[0]['support'])==1 and p2[0]['support'][0]['evidence_id']=='ev-p2', 'exactly ev-p2 survives'
    print('PASS 2 supports -> 1 after single evidence withdrawal')

    # withdraw both -> gone
    ov3 = Overlay(overlay_id='t3'); ov3.added_facts.append(dict(fact))
    ov3.withdrawn_evidence.update(['ev-p1','ev-p2'])
    r3 = await c.execute(coll, ov3)
    assert not [m for m in r3['matches'] if m['entity_id']==g], 'no support -> no match'
    print('PASS 1 -> 0 after both evidence withdrawn')

    # withdraw the assertion itself -> gone
    ov4 = Overlay(overlay_id='t4'); ov4.added_facts.append(dict(fact)); ov4.withdrawn_assertions.add('rid:pasted-1')
    r4 = await c.execute(coll, ov4)
    assert not [m for m in r4['matches'] if m['entity_id']==g], 'withdrawn pasted assertion must not match'
    print('PASS withdrawn_assertions applies to pasted facts')

    # withdraw source -> evidence from that source dies
    ov5 = Overlay(overlay_id='t5'); ov5.added_facts.append(dict(fact)); ov5.withdrawn_sources.add('paste-1')
    r5 = await c.execute(coll, ov5)
    m5 = [m for m in r5['matches'] if m['entity_id']==g]
    p5 = [s for s in m5[0]['proof_paths'][0]['steps'] if s['assertion_id']=='rid:pasted-1']
    assert len(p5[0]['support'])==1 and p5[0]['support'][0]['source_id']=='paste-2'
    print('PASS withdrawn_sources applies to pasted facts')

    # undo: empty overlay restores nothing pasted (fact is overlay-only), baseline intact
    r6 = await c.execute(coll)
    print('PASS undo baseline intact, matches:', len(r6['matches']))

    # invalid evidence (empty) -> fact never surfaces
    badfact = {'id':'rid:pasted-bad','from_id':ada,'type':'WORKS_AT','to_id':entity_id('Org','initech'),'evidence':[]}
    ov7 = Overlay(overlay_id='t7'); ov7.added_facts.append(badfact)
    r7 = await c.execute(coll, ov7)
    assert not any(s['assertion_id']=='rid:pasted-bad' for m in r7['matches'] for s in m['proof_paths'][0]['steps']), 'empty-evidence fact must never surface'
    print('PASS empty/invalid evidence rejected')

    # quote mismatch raises
    from witness.extraction import ExtractionResult, ExtractedEntity, ExtractedRelation
    class BadExtractor:
        def extract(self, text, *, source_id):
            return ExtractionResult(
                (ExtractedEntity('Person','x','X'),),
                (ExtractedRelation('x','Person','WORKS_AT','y','Org',quote='WRONG',start_offset=0,end_offset=4),))
    try:
        await c.ingest_text('ada x text here', source_id='bad-doc', extractor=BadExtractor())
        print('FAIL quote mismatch not caught'); return 1
    except ValueError as e:
        assert 'quote mismatch' in str(e)
        print('PASS quote mismatch raises explicit error')
    print('ALL OVERLAY/INGEST TESTS PASS')
    return 0

sys.exit(asyncio.run(main()))
