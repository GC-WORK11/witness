import os
import asyncio, zipfile, json, sys
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.extractors import FilmCreditExtractor
from selfgraph import SelfGraph
from selfgraph.stores.hydradb import HydraDBStore
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip()
NS = 'witness-demo-v7'
IDX = {181, 4152, 6615}  # Titanic 1997, 1953, 1943 — real colliding editions for the edition flow
async def main():
    docs = {}
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, l in enumerate(f):
                if i in IDX:
                    docs[i] = json.loads(l)
                if i > max(IDX):
                    break
    assert len(docs) == len(IDX), f'missing docs: {IDX - set(docs)}'
    s = HydraDBStore('bolt://127.0.0.1:17687', auth=('neo4j', TOKEN), database='default')
    g = SelfGraph(store=s, extractor=FilmCreditExtractor(), namespace=NS)
    await g.initialize()
    for i, o in sorted(docs.items()):
        sid = f'catalog-quest-{i}'
        r = await g.insert.text(o['text'], source_id=sid, metadata={'extractor_source_id': sid, 'title': o['title'], 'line_index': i, 'fixture': 'recut-demo-catalog', 'edition_note': 'real colliding edition for ambiguity flow'})
        print(i, o['title'][:40], len(r.entities), len(r.relations), flush=True)
    await g.close()
    print('TITANIC-INGEST-DONE', flush=True)
asyncio.run(main())
