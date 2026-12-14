#!/usr/bin/env python3
"""Score BEIR HotpotQA JSONL top-k rankings with precommitted retrieval metrics."""
import argparse,json,collections,math,time,random,hashlib,os,sys
import numpy as np
from validate_inputs import load_qrels as validated_load_qrels,load_ranking as validated_load_ranking,HarnessInputError

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def load_qrels(path,positive_per_query=2):
 return validated_load_qrels(path,positive_per_query=positive_per_query)
def load_ranking(path,expect_k=100,expected_qids=None):
 rows=validated_load_ranking(path,expected_qids=expected_qids,expect_k=expect_k)
 return rows,{'validation':'passed','bad_rows_first20':[],'bad_row_count':0,'queries_with_duplicate_docs':0,'rank_count_distribution':{str(expect_k):len(rows)}}
def dcg(rels,ranked,k):
 v=0.0
 for rank,d,s in ranked[:k]:
  rel=rels.get(d,0)
  if rel:v+=rel/math.log2(rank+1)
 return v
def idcg(rels,k):
 vals=sorted(rels.values(),reverse=True)[:k];return sum(rel/math.log2(i+2) for i,rel in enumerate(vals))
def per_query(qrels,ranking):
 rows=[]
 for q,rels in qrels.items():
  ranked=ranking.get(q,[])
  rec={};cov={};nd={}
  for k in [2,10,100]:
   got={d for _,d,_ in ranked[:k] if d in rels}
   rec[k]=len(got)/len(rels) if rels else 0.0
   cov[k]=1.0 if got==set(rels) else 0.0
  for k in [10]:
   ii=idcg(rels,k);nd[k]=dcg(rels,ranked,k)/ii if ii else 0.0
  rows.append({'query_id':q,'ndcg10':nd[10],'recall2':rec[2],'recall10':rec[10],'recall100':rec[100],'coverage2':cov[2],'coverage10':cov[10],'coverage100':cov[100]})
 return rows
def clusters(qrels):
 parent={q:q for q in qrels}
 def find(x):
  while parent[x]!=x:parent[x]=parent[parent[x]];x=parent[x]
  return x
 def union(a,b):
  a=find(a);b=find(b)
  if a!=b:parent[b]=a
 docs=collections.defaultdict(list)
 for q,rels in qrels.items():
  for d in rels:docs[d].append(q)
 for qs in docs.values():
  for q in qs[1:]:union(qs[0],q)
 comp=collections.defaultdict(list)
 for q in qrels:comp[find(q)].append(q)
 return list(comp.values())
def mean(rows,key):return sum(r[key] for r in rows)/len(rows) if rows else 0.0
def bootstrap(rows,comps,keys,boots=2000,seed=20261213):
 byq={r['query_id']:r for r in rows};units=[[byq[q] for q in comp if q in byq] for comp in comps];units=[u for u in units if u]
 rng=np.random.default_rng(seed);out={};counts=np.asarray([len(u) for u in units],dtype=np.float64)
 for key in keys:
  sums=np.asarray([sum(r[key] for r in u) for u in units],dtype=np.float64);vals=[]
  for start in range(0,boots,250):
   b=min(250,boots-start);sam=rng.integers(0,len(units),size=(b,len(units)))
   vals.extend((sums[sam].sum(axis=1)/counts[sam].sum(axis=1)).tolist())
  vals=np.sort(np.asarray(vals));out[key]={'bootstrap_mean':float(vals.mean()),'ci95_low':float(vals[int(.025*len(vals))]),'ci95_high':float(vals[int(.975*len(vals))-1])}
 return out
def paired_bootstrap(rowsa,rowsb,comps,keys,boots=2000,seed=20261213):
 aa={r['query_id']:r for r in rowsa};bb={r['query_id']:r for r in rowsb};units=[]
 for comp in comps:
  us=[q for q in comp if q in aa and q in bb]
  if us:units.append(us)
 rng=np.random.default_rng(seed);out={};counts=np.asarray([len(u) for u in units],dtype=np.float64)
 for key in keys:
  sums=np.asarray([sum(aa[q][key]-bb[q][key] for q in u) for u in units],dtype=np.float64);vals=[]
  for start in range(0,boots,250):
   b=min(250,boots-start);sam=rng.integers(0,len(units),size=(b,len(units)))
   vals.extend((sums[sam].sum(axis=1)/counts[sam].sum(axis=1)).tolist())
  vals=np.sort(np.asarray(vals));lo=float(vals[int(.025*len(vals))]);hi=float(vals[int(.975*len(vals))-1])
  shared=[q for q in aa if q in bb];w=sum(1 for q in shared if aa[q][key]>bb[q][key]);l=sum(1 for q in shared if aa[q][key]<bb[q][key]);t=len(shared)-w-l
  out[key]={'mean_diff':mean(rowsa,key)-mean(rowsb,key),'ci95_low':lo,'ci95_high':hi,'declaration':'inconclusive' if lo<=0<=hi else 'significant','wlt':{'win':w,'loss':l,'tie':t,'semantics':'per-query strictly-greater wins on the shared query set, unclustered raw counts'}}
 return out
def main():
 t_scoring=time.time()
 ap=argparse.ArgumentParser();ap.add_argument('--qrels',required=True);ap.add_argument('--ranking',action='append',required=True);ap.add_argument('--label',action='append');ap.add_argument('--out',required=True);ap.add_argument('--boots',type=int,default=2000);a=ap.parse_args()
 labels=a.label or [os.path.basename(x) for x in a.ranking]
 if len(labels)!=len(a.ranking):raise ValueError('label count mismatch')
 try:qrels=load_qrels(a.qrels)
 except HarnessInputError as e:
  print(json.dumps({'fatal':'invalid_qrels','errors':e.errors[:20],'error_count':len(e.errors)},sort_keys=True),file=sys.stderr);raise SystemExit(2)
 comps=clusters(qrels);keys=['ndcg10','recall2','recall10','recall100','coverage2','coverage10','coverage100']
 arms=[];integrity={}
 for path,label in zip(a.ranking,labels):
  try:ranking,integ=load_ranking(path,expected_qids=qrels.keys())
  except HarnessInputError as e:
   print(json.dumps({'fatal':'invalid_ranking','label':label,'errors':e.errors[:20],'error_count':len(e.errors)},sort_keys=True),file=sys.stderr);raise SystemExit(2)
  rows=per_query(qrels,ranking)
  arms.append({'label':label,'rows':rows,'metrics':{k:mean(rows,k) for k in keys},'ranking_sha256':shafile(path),'integrity':integ})
 comp={'primary_metric':'ndcg10_fraction; multiply by 100 for BEIR percentage convention','precommitment':'primary nDCG@10; secondary recall@2/10/100 and all-gold support coverage@2/10/100; clustered paired intervals','cluster_count':len(comps),'cluster_size_max':max(map(len,comps)),'qrel_queries':len(qrels),'arms':[],'paired':{}}
 for arm in arms:
  comp['arms'].append({'label':arm['label'],'metrics_fraction':arm['metrics'],'metrics_percent':{k:v*100 for k,v in arm['metrics'].items()},'ranking_sha256':arm['ranking_sha256'],'integrity':arm['integrity'],'cluster_bootstrap':bootstrap(arm['rows'],comps,keys,a.boots)})
 for i in range(len(arms)):
  for j in range(i+1,len(arms)):
   comp['paired'][arms[i]['label']+'__minus__'+arms[j]['label']]=paired_bootstrap(arms[i]['rows'],arms[j]['rows'],comps,keys,a.boots)
 comp['seconds']=time.time()-t_scoring;comp['seconds_semantics']='scoring/validation/bootstrap wall time for this scorer process only; retrieval time is measured separately';comp['qrels_sha256']=shafile(a.qrels)
 open(a.out,'w').write(json.dumps(comp,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'out':a.out,'arms':[{x['label']:x['metrics_percent']} for x in comp['arms']]},indent=2,sort_keys=True))
if __name__=='__main__':main()
