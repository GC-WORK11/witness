import os
import asyncio, zipfile, json, sys
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.extractors import FilmCreditExtractor
from selfgraph import SelfGraph
from selfgraph.stores.hydradb import HydraDBStore
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip()
NS = 'witness-demo-v7'
IDX = set(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'catalog-quest-expansion-index.json'))))
async def main():
    docs = {}
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, l in enumerate(f):
                if i in IDX:
                    docs[i] = json.loads(l)
                    if len(docs) == len(IDX):
                        break
    print('docs loaded:', len(docs), flush=True)
    s = HydraDBStore(os.environ.get('WITNESS_BOLT', 'bolt://127.0.0.1:7687'), auth=('neo4j', TOKEN), database='default')
    g = SelfGraph(store=s, extractor=FilmCreditExtractor(), namespace=NS)
    await g.initialize()
    done = fail = 0
    for i, o in sorted(docs.items()):
        sid = f'catalog-quest-{i}'
        try:
            r = await g.insert.text(o['text'], source_id=sid, metadata={'extractor_source_id': sid, 'title': o['title'], 'line_index': i, 'fixture': 'recut-demo-catalog-expansion', 'extraction': 'fixed-cast-v1'})
            done += 1
            if done % 20 == 0:
                print('ingested', done, flush=True)
        except Exception as e:
            fail += 1
            print('FAIL', i, str(e)[:100], flush=True)
    await g.close()
    print(f'EXPANSION-DONE ingested={done} failed={fail}', flush=True)
asyncio.run(main())
