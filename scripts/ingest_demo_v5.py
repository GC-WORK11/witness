import os
import asyncio,zipfile,json,sys
sys.path.insert(0,'/home/ubuntu/repos/witness')
from witness_engine.extractors import FilmCreditExtractor
from selfgraph import SelfGraph
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph.ids import entity_id
from selfgraph._serde import L_ENTITY
TOKEN=open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip();NS='witness-demo-v5'
IDX={191,1906,2479,3580,562,2223,2574,1560}
async def main():
 docs={}
 with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
  with z.open('tmp/documents.jsonl') as f:
   for i,l in enumerate(f):
    if i in IDX:docs[i]=json.loads(l)
    if i>max(IDX):break
 s=HydraDBStore('bolt://127.0.0.1:17687',auth=('neo4j',TOKEN),database='default')
 g=SelfGraph(store=s,extractor=FilmCreditExtractor(),namespace=NS);await g.initialize()
 for i,o in sorted(docs.items()):
  sid=f'catalog-quest-{i}'
  r=await g.insert.text(o['text'],source_id=sid,metadata={'extractor_source_id':sid,'title':o['title'],'line_index':i,'fixture':'recut-demo-catalog'})
  print(i,o['title'],len(r.entities),len(r.relations),[w.code for w in r.warnings])
 # one corroborating duplicate for Madame Curie, explicitly labeled derived
 o=docs[562];sid='catalog-corroborating-madame'
 r=await g.insert.text(o['text'],source_id=sid,metadata={'extractor_source_id':sid,'title':o['title'],'line_index':562,'fixture':'shared-origin-duplicate-stress-test','independence_note':'derived duplicate for correction mechanics'})
 print('duplicate',len(r.entities),len(r.relations))
 await g.close()
asyncio.run(main())
