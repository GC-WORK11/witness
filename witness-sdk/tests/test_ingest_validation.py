import asyncio, sys
sys.path.insert(0, '/home/ubuntu/repos/witness/witness-sdk')
from witness.client import WitnessClient
from witness.extraction import ExtractionResult, ExtractedEntity, ExtractedRelation

async def main():
    token = open('/home/ubuntu/witness-chain/hydradb-preflight/auth-token').read().strip()
    c = WitnessClient('bolt://127.0.0.1:17687', token, 'witness-r8-validation')
    def mkrel(quote='q', so=0, eo=1, props=None):
        return ExtractedRelation('x','Person','WORKS_AT','y','Org',quote=quote,start_offset=so,end_offset=eo,properties=props or {})
    def mkresult(rels):
        return ExtractionResult((ExtractedEntity('Person','x','X'),ExtractedEntity('Org','y','Y')), tuple(rels))
    cases = []
    # empty quote
    try:
        await c.ingest_extraction(mkresult([mkrel(quote='')]), source_id='d1')
        cases.append(('empty quote', False))
    except ValueError as e:
        cases.append(('empty quote', 'empty quote' in str(e)))
    # negative offsets
    try:
        await c.ingest_extraction(mkresult([mkrel(so=-1, eo=2)]), source_id='d1')
        cases.append(('negative offsets', False))
    except ValueError as e:
        cases.append(('negative offsets', 'negative offsets' in str(e)))
    # inverted
    try:
        await c.ingest_extraction(mkresult([mkrel(so=5, eo=2)]), source_id='d1')
        cases.append(('inverted offsets', False))
    except ValueError as e:
        cases.append(('inverted offsets', 'inverted offsets' in str(e)))
    # conflicting same-batch duplicates
    try:
        await c.ingest_extraction(mkresult([mkrel(props={'a':1}), mkrel(props={'a':2})]), source_id='d1')
        cases.append(('conflicting duplicates', False))
    except ValueError as e:
        cases.append(('conflicting duplicates', 'conflicting duplicate' in str(e)))
    # valid ingest still works
    r = await c.ingest_extraction(mkresult([mkrel(quote='x works at y', so=0, eo=11)]), source_id='d1')
    cases.append(('valid ingest', r['relations'] == 1))
    # identical re-ingest idempotent
    r2 = await c.ingest_extraction(mkresult([mkrel(quote='x works at y', so=0, eo=11)]), source_id='d1')
    cases.append(('idempotent re-ingest', r2['relations'] == 1))
    # store-level conflict on differing props (second ingest different props)
    try:
        await c.ingest_extraction(mkresult([mkrel(quote='x works at y', so=0, eo=11, props={'z':9})]), source_id='d1')
        cases.append(('store conflict raises', False))
    except ValueError as e:
        cases.append(('store conflict raises', 'conflict' in str(e)))
    ok = True
    for name, passed in cases:
        print(('PASS' if passed else 'FAIL'), name)
        ok = ok and passed
    print('ROUND-8 VALIDATION', 'ALL PASS' if ok else 'FAILURES')
    return 0 if ok else 1

sys.exit(asyncio.run(main()))
