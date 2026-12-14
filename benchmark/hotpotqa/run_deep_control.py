#!/usr/bin/env python3
"""Cardinality/slot-matched deep retrieval control for frozen v6 replacement semantics.

Uses a line-level copy of pilot_v5.augment_v5 tokenization/coverage/scoring mechanics,
with graph neighborhood enumeration replaced by the locked deep-fusion rank-order pool.
No qrels or test inputs are read.
"""
import sys,json,time,hashlib,pickle,os,collections
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from pilot import content_terms
from pilot_v4 import cov
from pilot_v5 import augment_v5
import pyarrow.parquet as pq

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def load_queries(base):
 t=pq.read_table(os.path.join(base,'queries','dev.parquet'),columns=['_id','text'])
 ids=t.column('_id').to_pylist();txt=t.column('text').to_pylist()
 if len(set(ids))!=len(ids):raise ValueError('bad query universe')
 return dict(zip(ids,txt))

def load_rows(path,maxrank=100):
 c=collections.defaultdict(list)
 for line in open(path,encoding='utf8'):
  r=json.loads(line);rank=int(r.get('rank',r.get('control_rank',0)))
  if rank<=maxrank:c.setdefault(str(r['query_id']),[]).append((rank,str(r['doc_id']),float(r.get('score',r.get('fused_score',0.0)))))
 out={}
 for q,rs in c.items():
  rs.sort()
  if len(rs)!=maxrank or [x[0] for x in rs]!=list(range(1,maxrank+1)):raise ValueError(f'noncanonical {maxrank} rows for {q}')
  out[q]=[(d,s) for _,d,s in rs]
 return out

def load_pool(path):
 c=collections.defaultdict(list)
 for line in open(path,encoding='utf8'):
  r=json.loads(line);c[str(r['query_id'])].append((int(r['control_rank']),str(r['doc_id']),float(r['fused_score'])))
 out={}
 for q,rs in c.items():
  rs.sort()
  if [x[0] for x in rs]!=list(range(1,len(rs)+1)):raise ValueError(f'noncanonical control pool for {q}')
  if len({x[1] for x in rs})!=len(rs):raise ValueError(f'duplicate control candidate for {q}')
  out[q]=[(d,s) for _,d,s in rs]
 return out

def load_evidence(path):
 out={};bad=[]
 for line in open(path,encoding='utf8'):
  r=json.loads(line);subs=r.get('subs',[]);positions=[int(x['position']) for x in subs]
  expected=[8] if len(subs)==1 else ([8,9] if len(subs)==2 else [])
  if positions!=expected:bad.append({'query_id':r['query_id'],'positions':positions,'n':len(subs)})
  out[str(r['query_id'])]={'n':len(subs),'positions':positions,'status':r.get('status'),'subs':subs}
 if bad:raise ValueError('v6 evidence position deviation fail-closed: '+json.dumps(bad[:5]))
 return out

def evaluate_deep_candidates(fetch,qtext,base,pool,budget=24):
 # Exact copied v5 semantics through candidate scoring; only enumeration source is pool order.
 terms=set(content_terms(qtext))
 if not terms:return [],terms,set(),'abstain:no_terms',{'budget_used':0,'fetch_misses':0}
 top10=base[:10]
 texts={d:fetch(d) for d in top10}
 covs={d:cov(terms,t) for d,t in texts.items() if t}
 covered_any=set().union(*covs.values()) if covs else set()
 uncovered=terms-covered_any
 if not uncovered:return [],terms,uncovered,'abstain:top10_covers_all',{'budget_used':0,'fetch_misses':0}
 cand={};examined=0;dense_ids=set(base);seen_t=set();fetch_misses=0
 for tid,_fs in pool:
  if examined>=budget:break
  tid=str(tid)
  if tid in dense_ids or tid in seen_t:continue
  seen_t.add(tid)
  txt=fetch(tid)
  if txt is None:
   fetch_misses+=1
   continue
  examined+=1
  tcov=cov(terms,txt)
  new_unc=tcov&uncovered
  score=2.0*len(new_unc)+0.5*len(tcov)
  if tid not in cand or score>cand[tid][0]:
   cand[tid]=(score,{'target':tid,'via_anchor':'deep_fusion_pool','direction':'deep','surface':None,'new_terms':sorted(new_unc)})
 ranked=sorted(cand.values(),key=lambda x:-x[0])
 eligible=[(s,i) for s,i in ranked if len(i['new_terms'])>=1]
 return eligible,terms,uncovered,'ok',{'budget_used':examined,'fetch_misses':fetch_misses,'candidates_scored':len(cand)}

def write_rankconsistent(src,dst):
 rows=collections.defaultdict(list)
 for line in open(src,encoding='utf8'):
  r=json.loads(line);rows[r['query_id']].append(r)
 with open(dst,'w',encoding='utf8') as w:
  for q in sorted(rows):
   for r in sorted(rows[q],key=lambda x:int(x['rank'])):
    w.write(json.dumps({'query_id':q,'rank':int(r['rank']),'doc_id':r['doc_id'],'score':float(1001-int(r['rank']))},separators=(',',':'))+'\n')

class Fetcher:
 def __init__(self,corpus_path):self.corpus=pickle.load(open(corpus_path,'rb'))
 def fetch(self,d):return self.corpus.get(str(d))

def selftest():
 class V:
  def __init__(self):
   self.corpus={**{f'd{i}':'base common' for i in range(1,101)},'c1':'alpha bridge','c2':'alpha beta bridge','c3':'none'}
   self.fwd={'d1':[('c1','x',0,1),('c2','x',0,1),('c3','x',0,1)]};self.rev={};self._shuffle_map=None
  def fetch(self,d):return self.corpus.get(d)
 v=V();base=[f'd{i}' for i in range(1,101)];rows=[(d,1.0) for d in base]
 # alpha is uncovered; exact routine qualifies c2 then c1 by score.
 rg,ev,st=augment_v5(v,'what alpha beta?',rows,mode='graph')
 pool=[('c2',1.0),('c1',2.0),('c3',3.0)]
 eligible,terms,unc,status,meta=evaluate_deep_candidates(v.fetch,'what alpha beta?',base,pool)
 got=[x[1]['target'] for x in eligible[:2]];want=[x['target'] for x in ev[:2]]
 if got!=want or len(ev)!=2:raise AssertionError(f'adapter equivalence failed got {got} want {want} ev {ev}')
 print('adapter-equivalence PASS',json.dumps({'targets':got,'terms':sorted(terms),'uncovered':sorted(unc)}))

def main():
 if '--selftest' in sys.argv:selftest();return
 ap=sys.argv[1:]
 if len(ap)!=7:raise SystemExit('usage: run_deep_control.py BASE_QUERY_DIR CORPUS_PKL FUSION100 POOL_JSONL V6_EVIDENCE OUT_PREFIX LABEL')
 baseq,corpus_path,fusion_path,pool_path,evidence_path,outprefix,label=ap
 t0=time.perf_counter();queries=load_queries(baseq);fetcher=Fetcher(corpus_path);base_rows=load_rows(fusion_path,100);pool=load_pool(pool_path);match=load_evidence(evidence_path)
 if set(base_rows)!=set(queries) or set(base_rows)!=set(match):raise ValueError('query universe mismatch')
 raw_path=f'{outprefix}-rankings-{label}.raw.jsonl';evout=f'{outprefix}-evidence-{label}.jsonl';ledger=[]
 stats=collections.Counter();substitutions=0;deficit_queries=0
 with open(raw_path,'w',encoding='utf8') as rw,open(evout,'w',encoding='utf8') as ew:
  for qi,qid in enumerate(sorted(base_rows)):
   rows=base_rows[qid];base=[str(d) for d,_ in rows];n=match[qid]['n'];positions=match[qid]['positions']
   eligible,terms,uncovered,status0,meta=evaluate_deep_candidates(fetcher.fetch,queries[qid],base,pool.get(qid,[]),budget=24)
   result=list(base);ev=[];missing_fetch=[]
   if n:
    selected=eligible[:n]
    deficit=n-len(selected)
    if deficit>0:
     deficit_queries+=1;ledger.append({'query_id':qid,'required':n,'eligible':len(eligible),'deficit':deficit,'positions':positions,'budget_used':meta['budget_used'],'fetch_misses':meta['fetch_misses']})
    for j,(s,info) in enumerate(selected):
     pos=positions[j];result[pos]=info['target']
     ev.append(dict(info,score=s,replaced=base[pos],position=pos,control_rank=next((r for r,(d,_fs) in enumerate(pool.get(qid,[]),1) if d==info['target']),None)))
    substitutions+=len(selected)
    status='substituted_deepcontrol' if selected else 'unmatched:no_eligible_deep_candidate'
    if deficit>0:status='unmatched:insufficient_eligible_deep_candidates'
   else:
    deficit=0;status='not_applicable:v6_zero_substitutions'
   stats[status]+=1
   scoremap={str(d):s for d,s in rows}
   for rank,did in enumerate(result[:100],1):rw.write(json.dumps({'query_id':qid,'rank':rank,'doc_id':did,'score':scoremap.get(did,0.0)},separators=(',',':'))+'\n')
   ew.write(json.dumps({'query_id':qid,'status':status,'required_substitutions':n,'inserted_substitutions':len(ev),'positions':positions,'subs':ev,'budget_used':meta.get('budget_used',0),'fetch_misses':meta.get('fetch_misses',0),'candidates_scored':meta.get('candidates_scored',0),'uncovered_terms':sorted(uncovered)},separators=(',',':'))+'\n')
   if (qi+1)%2000==0:print(label,qi+1,round(time.perf_counter()-t0,1),flush=True)
 rc_path=raw_path.replace('.raw.jsonl','.rankconsistent.jsonl');write_rankconsistent(raw_path,rc_path)
 cfg={
  'schema_version':'ic006-hotpotqa-deepcontrol-config-v1','label':label,'seconds':time.perf_counter()-t0,'queries_processed':len(base_rows),'qrels_read':False,'test_accessed':False,
  'locked_semantics':'deep fusion rank-order enumeration; exact v5 tokenization/coverage/scoring; len(new_terms)>=1 eligibility; top N selected for v6 cardinality/positions; replacement not insertion; budget 24 successful non-None fetches',
  'inputs':{'fusion100_sha256':shafile(fusion_path),'pool_sha256':shafile(pool_path),'v6_evidence_sha256':shafile(evidence_path),'corpus_lowered_sha256':shafile(corpus_path)},
  'stats':dict(stats),'substitutions':substitutions,'deficit_queries':deficit_queries,'unmatched_ledger':ledger,
  'outputs':{'raw':{'path':raw_path,'sha256':shafile(raw_path)},'rankconsistent':{'path':rc_path,'sha256':shafile(rc_path)},'evidence':{'path':evout,'sha256':shafile(evout)}},
  'script_sha256':shafile(__file__),'pilot_v5_sha256':shafile(os.path.join(os.path.dirname(os.path.abspath(__file__)),'pilot_v5.py')),
 }
 cp=f'{outprefix}-config-{label}.json';open(cp,'w').write(json.dumps(cfg,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'label':label,'seconds':cfg['seconds'],'stats':cfg['stats'],'substitutions':substitutions,'deficit_queries':deficit_queries,'config_sha256':shafile(cp),'rankconsistent_sha256':cfg['outputs']['rankconsistent']['sha256']},indent=2,sort_keys=True))
if __name__=='__main__':main()
