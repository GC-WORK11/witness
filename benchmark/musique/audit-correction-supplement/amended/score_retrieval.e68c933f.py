#!/usr/bin/env python3
"""Separate gold/qrel scoring process for frozen MuSiQue retrieval artifacts."""
import argparse,json,math,time
from pathlib import Path
import numpy as np

from musique_common import load_and_validate,load_jsonl,sha256_file,query_order_key,content_id

ARMS={
 'dense':'dense-bgem3-flatip-d1000.top1000.jsonl',
 'lexical':'lexical-bm25-d1000.top1000.jsonl',
 'normsum':'fusion-normsum-d1000-a075.top1000.jsonl',
 'rrf':'fusion-rrf-d1000-k60-w1-w1.top1000.jsonl',
 'random':'random-d1000.top1000.jsonl',
 'graph':'graph-slot-v5transfer.top100.jsonl',
 'randomslot':'randomslot-matched.top100.jsonl',
 'continuation':'continuation-matched-control.top100.jsonl',
}
COMPARISONS=[
 ('graph','dense'),('graph','normsum'),('graph','rrf'),('graph','randomslot'),('graph','continuation'),('normsum','dense'),('rrf','dense'),('random','dense')
]

def load_rank(path):
 out={}
 for r in load_jsonl(path):out.setdefault(r['query_id'],[]).append((int(r['rank']),r['content_id'],float(r['score'])))
 for q in out:
  out[q].sort();out[q]=[(d,s) for _r,d,s in out[q]]
 return out

def dcg_binary(got,rel,k):
 return sum(1.0/math.log2(i+2) for i,(d,_s) in enumerate(got[:k]) if d in rel)
def ndcg(got,rel,k):
 ideal=sum(1.0/math.log2(i+2) for i in range(min(len(rel),k)))
 return dcg_binary(got,rel,k)/ideal if ideal else 0.0
def recall(got,rel,k):return len({d for d,_s in got[:k]}&rel)/len(rel) if rel else 0.0
def chainrecall(got,rel,k):return float(rel and rel <= {d for d,_s in got[:k]})

def per_query_metrics(run,qrels,official,processed):
 # Precompute each question's own 20-context ids once, then stream one arm at a
 # time to avoid holding all depth-1000 rankings in memory simultaneously.
 ownmap={}
 for o,t in zip(official,processed):
  ownmap[o['id']]={content_id(op['title'],op['paragraph_text']) for op in o['paragraphs']}
 out={}
 for arm,fn in ARMS.items():
  rs=load_rank(Path(run)/fn)
  rows=[]
  for o in official:
   q=o['id'];got=rs[q];rel=qrels[q];own=ownmap[q]
   filtered=[];seen=set()
   for d,sc in got:
    if d in own and d not in seen:seen.add(d);filtered.append((d,sc))
   pred={d for d,_s in filtered[:10]};tp=len(pred&rel);p=tp/10;r=tp/len(rel);f=2*p*r/(p+r) if tp else 0.0
   rows.append({'query_id':q,'ndcg10':ndcg(got,rel,10),'recall2':recall(got,rel,2),'recall5':recall(got,rel,5),'recall10':recall(got,rel,10),'recall100':recall(got,rel,100),'chain_recall10':chainrecall(got,rel,10),'qscoped_f1_k10':f,'support_count':len(rel)})
  out[arm]=rows
  del rs
 return out

def means(rows):
 keys=['ndcg10','recall2','recall5','recall10','recall100','chain_recall10','qscoped_f1_k10']
 return {k:sum(r[k] for r in rows)/len(rows) for k in keys}
def sign(x):
 return 1 if x>0 else (-1 if x<0 else 0)
def wlt(a,b,metric):
 vals=[]
 for x,y in zip(a,b):
  d=x[metric]-y[metric];vals.append(d)
 return {'wins':sum(v>0 for v in vals),'losses':sum(v<0 for v in vals),'ties':sum(v==0 for v in vals),'mean_diff':sum(vals)/len(vals)}
def clusters(official):
 parent={q['id']:q['id'] for q in official}
 def find(x):
  while parent[x]!=x:parent[x]=parent[parent[x]];x=parent[x]
  return x
 def union(a,b):
  ra,rb=find(a),find(b)
  if ra!=rb:parent[rb]=ra
 first={}
 for q in official:
  for h in q['question_decomposition']:
   hid=h['id']
   if hid in first:union(first[hid],q['id'])
   else:first[hid]=q['id']
 comp={}
 for q in official:comp.setdefault(find(q['id']),[]).append(q['id'])
 return list(comp.values())
def bootstrap_diff(a,b,metric,clu,qindex,seed=20261213,reps=2000):
 # a/b rows in official order. qindex maps query id to row index.
 rng=np.random.default_rng(seed);vals=[]
 av=np.array([r[metric] for r in a]);bv=np.array([r[metric] for r in b]);obs=float(np.mean(av-bv))
 clu_indices=[[qindex[q] for q in c] for c in clu]
 for _ in range(reps):
  picked=rng.integers(0,len(clu_indices),len(clu_indices));ids=[]
  for c in picked:ids.extend(clu_indices[int(c)])
  vals.append(float(np.mean(av[ids]-bv[ids])))
 lo,hi=np.percentile(vals,[2.5,97.5])
 return {'observed_diff':obs,'ci95':[float(lo),float(hi)],'reps':reps,'seed':seed}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--run-dir',required=True);ap.add_argument('--input-dir',required=True);ap.add_argument('--official-jsonl',required=True);ap.add_argument('--out',required=True);a=ap.parse_args()
 t=time.time();run=Path(a.run_dir);data=load_and_validate(a.input_dir,a.official_jsonl);official=data['official'];processed=data['processed'];qrels=data['qrels']
 pm=per_query_metrics(run,qrels,official,processed);summary={arm:means(rows) for arm,rows in pm.items()}
 clu=clusters(official);largest=max(len(c) for c in clu);qindex={q['id']:i for i,q in enumerate(official)}
 comps=[]
 for x,y in COMPARISONS:
  row={'comparison':f'{x}-{y}','first':x,'second':y,'ndcg10_wlt':wlt(pm[x],pm[y],'ndcg10'),'recall10_wlt':wlt(pm[x],pm[y],'recall10')}
  row['ndcg10_cluster_bootstrap']=bootstrap_diff(pm[x],pm[y],'ndcg10',clu,qindex)
  row['recall10_cluster_bootstrap']=bootstrap_diff(pm[x],pm[y],'recall10',clu,qindex)
  comps.append(row)
 # Acceptance decision exactly as predeclared.
 def pos(comp):
  z=next(r for r in comps if r['first']==comp[0] and r['second']==comp[1]);return z['ndcg10_cluster_bootstrap']['ci95'][0]>0 and z['ndcg10_wlt']['wins']>z['ndcg10_wlt']['losses']
 def noloss(x,y):
  z=next(r for r in comps if r['first']==x and r['second']==y);return z['recall10_cluster_bootstrap']['ci95'][1]>=0
 broad=pos(('graph','dense')) and pos(('graph','normsum')) and pos(('graph','rrf')) and noloss('graph','normsum')
 specific=pos(('graph','randomslot')) and pos(('graph','continuation')) and noloss('graph','randomslot') and noloss('graph','continuation')
 failures=[]
 for x,y in [('graph','dense'),('graph','normsum'),('graph','rrf'),('graph','randomslot'),('graph','continuation')]:
  z=next(r for r in comps if r['first']==x and r['second']==y)
  ndcg_positive=z['ndcg10_cluster_bootstrap']['ci95'][0]>0 and z['ndcg10_wlt']['wins']>z['ndcg10_wlt']['losses']
  recall_no_loss=z['recall10_cluster_bootstrap']['ci95'][1]>=0
  if not ndcg_positive or not recall_no_loss:
   failures.append({'comparison':z['comparison'],'ndcg10_positive':ndcg_positive,'recall10_no_loss':recall_no_loss,'ndcg10_diff':z['ndcg10_wlt']['mean_diff'],'ndcg10_ci95':z['ndcg10_cluster_bootstrap']['ci95'],'ndcg10_wlt':z['ndcg10_wlt'],'recall10_diff':z['recall10_wlt']['mean_diff'],'recall10_ci95':z['recall10_cluster_bootstrap']['ci95'],'recall10_wlt':z['recall10_wlt']})
 artifact_shas={fn:sha256_file(run/fn) for fn in ARMS.values()}
 out={'schema_version':'musique-retrieval-score-v1','seconds':time.time()-t,'rows':len(official),'task':'pooled dev-context retrieval; not full-Wikipedia retrieval','qrels':'exact paragraph content ids; title sets never used','support_refs':data['receipt']['support_refs'],'title_unique_support_refs':data['receipt']['title_unique_support_refs'],'ambiguous_title_unique_support_refs':data['receipt']['ambiguous_title_unique_support_refs'],'ambiguous_title_exact_support_refs':data['receipt']['ambiguous_title_support_refs'],'summary':summary,'comparisons':comps,'clusters':{'count':len(clu),'largest_size':largest,'largest_fraction':largest/len(official),'degenerate_descriptive_only':largest/len(official)>0.5},'acceptance':{'broad_retrieval_win':broad,'graph_specific_claim':specific},'failure_ledger':failures,'artifact_sha256':artifact_shas,'ranking_input_sha256':{p.name:sha256_file(p) for p in [run/'run-manifest.json'] if p.exists()},'seconds_total':time.time()-t,'test_access':'none'}
 # Per-query rows are machine-readable evidence, but no gold titles/text are emitted.
 pqout=Path(a.out).with_suffix('.perquery.jsonl')
 with open(pqout,'w',encoding='utf8') as f:
  for arm,rows in pm.items():
   for r in rows:
    z=dict(r);z['arm']=arm;f.write(json.dumps(z,sort_keys=True,separators=(',',':'))+'\n')
 out['perquery_sha256']=sha256_file(pqout)
 Path(a.out).write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'broad_retrieval_win':broad,'graph_specific_claim':specific,'largest_cluster_fraction':out['clusters']['largest_fraction'],'out_sha256':sha256_file(a.out)},sort_keys=True))
if __name__=='__main__':main()
