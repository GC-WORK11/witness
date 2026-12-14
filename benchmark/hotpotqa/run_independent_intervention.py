#!/usr/bin/env python3
"""Run frozen v5 graph mechanism over independently generated graph/corpus artifacts.

No qrels are read. Query text/order comes only from pinned dev query parquet or the
canonical no-qrels query-order artifact. The selection routine is the exact frozen
pilot_v5.augment_v5 function.
"""
import sys,json,time,hashlib,os,pickle
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from pilot_v5 import augment_v5
import pyarrow.parquet as pq

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

class IndependentV4:
 def __init__(self,graph_path,corpus_path):
  t0=time.perf_counter()
  e=pickle.load(open(graph_path,'rb'))
  self.fwd,self.rev,self.indeg=e['fwd'],e['rev'],e['indeg']
  self.corpus=pickle.load(open(corpus_path,'rb'))
  self._shuffle_map=None
  print('independent graph/corpus loaded',round(time.perf_counter()-t0,1),flush=True)
 def fetch(self,did):return self.corpus.get(str(did))

def load_queries(base):
 t=pq.read_table(os.path.join(base,'queries','dev.parquet'),columns=['_id','text'])
 ids=t.column('_id').to_pylist();txt=t.column('text').to_pylist()
 if len(set(ids))!=len(ids):raise ValueError('bad dev query universe')
 return dict(zip(ids,txt)),ids

def load_ranking(path,depth=100):
 c={}
 for line in open(path,encoding='utf8'):
  r=json.loads(line);rank=int(r['rank'])
  if rank<=depth:c.setdefault(str(r['query_id']),[]).append((rank,str(r['doc_id']),float(r['score'])))
 out={}
 for q,rows in c.items():
  rows.sort()
  if len(rows)!=depth or [x[0] for x in rows]!=list(range(1,depth+1)):raise ValueError(f'noncanonical rows for {q}')
  out[q]=[(d,s) for _,d,s in rows]
 return out

def write_rankconsistent(src,dst):
 rows={}
 for line in open(src,encoding='utf8'):
  r=json.loads(line);rows.setdefault(r['query_id'],[]).append(r)
 with open(dst,'w',encoding='utf8') as w:
  for q in sorted(rows):
   rs=sorted(rows[q],key=lambda x:int(x['rank']))
   for r in rs:
    w.write(json.dumps({'query_id':q,'rank':int(r['rank']),'doc_id':r['doc_id'],'score':float(1001-int(r['rank']))},separators=(',',':'))+'\n')

def run_one(input_path,label,out_prefix,v4,queries,qorder):
 t0=time.perf_counter();cands=load_ranking(input_path,100)
 if set(cands)!=set(queries):raise ValueError('ranking/query universe mismatch')
 raw_path=f'{out_prefix}-rankings-{label}_independent_graph.raw.jsonl'
 base_path=f'{out_prefix}-rankings-{label}_baseline_copy.jsonl'
 ev_path=f'{out_prefix}-evidence-{label}_independent_graph.jsonl'
 stats={'substituted':0,'abstain:no_terms':0,'abstain:top10_covers_all':0,'abstain:no_qualifying_bridge':0,'other':0,'substitutions':0}
 with open(raw_path,'w',encoding='utf8') as rw,open(base_path,'w',encoding='utf8') as bw,open(ev_path,'w',encoding='utf8') as evf:
  for n,qid in enumerate(sorted(cands.keys())):
   qt=queries[qid];rows=cands[qid];base=[str(d) for d,_ in rows]
   rg,ev,status=augment_v5(v4,qt,rows,mode='graph')
   if status not in stats:stats['other']+=1
   else:stats[status]+=1
   stats['substitutions']+=len(ev)
   scoremap={str(d):s for d,s in rows}
   for rank,did in enumerate(base[:100],1):bw.write(json.dumps({'query_id':qid,'rank':rank,'doc_id':did,'score':scoremap.get(did,0.0)},separators=(',',':'))+'\n')
   for rank,did in enumerate(rg[:100],1):rw.write(json.dumps({'query_id':qid,'rank':rank,'doc_id':did,'score':scoremap.get(did,0.0)},separators=(',',':'))+'\n')
   evf.write(json.dumps({'query_id':qid,'status':status,'subs':ev[:3]},separators=(',',':'))+'\n')
   if (n+1)%2000==0:print(label,n+1,round(time.perf_counter()-t0,1),flush=True)
 rc_path=raw_path.replace('.raw.jsonl','.rankconsistent.jsonl')
 write_rankconsistent(raw_path,rc_path)
 cfg={
  'schema_version':'ic006-hotpotqa-independent-intervention-config-v1','label':label,'input_path':input_path,'input_sha256':shafile(input_path),'queries_processed':len(cands),
  'query_order':'sorted query_id in driver for byte-stable output; query text universe pinned from dev parquet row order separately',
  'mechanism':'exact frozen pilot_v5.augment_v5 replacement semantics; budget=24, margin=1.0, max=2, zero-based slots 8/9',
  'qrels_read':False,'test_accessed':False,'seconds':time.perf_counter()-t0,'stats':stats,
  'artifacts':{
   'baseline_copy':{'path':base_path,'sha256':shafile(base_path)},
   'graph_raw':{'path':raw_path,'sha256':shafile(raw_path)},
   'graph_rankconsistent':{'path':rc_path,'sha256':shafile(rc_path)},
   'evidence':{'path':ev_path,'sha256':shafile(ev_path)},
  },
  'script_sha256':shafile(__file__),'pilot_v5_sha256':shafile(os.path.join(os.path.dirname(os.path.abspath(__file__)),'pilot_v5.py')),
 }
 cp=f'{out_prefix}-config-{label}.json';open(cp,'w').write(json.dumps(cfg,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'label':label,'seconds':cfg['seconds'],'stats':stats,'config':cp,'config_sha256':shafile(cp),'rankconsistent_sha256':cfg['artifacts']['graph_rankconsistent']['sha256']},indent=2,sort_keys=True),flush=True)

def main():
 if len(sys.argv)<5:raise SystemExit('usage: run_independent_intervention.py GRAPH CORPUS BASE OUT_PREFIX INPUT_PATH LABEL [INPUT_PATH LABEL...]')
 graph,corpus,base,outprefix=sys.argv[1:5];triples=sys.argv[5:]
 if len(triples)%2:raise SystemExit('input/label pairs required')
 queries,qorder=load_queries(base);v4=IndependentV4(graph,corpus)
 for i in range(0,len(triples),2):run_one(triples[i],triples[i+1],outprefix,v4,queries,qorder)
if __name__=='__main__':main()
