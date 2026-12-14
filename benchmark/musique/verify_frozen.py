#!/usr/bin/env python3
"""Verify frozen MuSiQue retrieval metrics without network, GPU, or large custody artifacts.

Reads only the compact SHA-embedded frozen artifacts in benchmark/musique/frozen plus the
published expected metrics in results/, recomputes every published retrieval number, and
writes a machine-readable pass/fail receipt.
"""
import argparse,hashlib,json,math,time
from pathlib import Path
import numpy as np

ARMS=['dense','lexical','normsum','rrf','random','graph','randomslot','continuation']
COMPARISONS=[('graph','dense'),('graph','normsum'),('graph','rrf'),('graph','randomslot'),('graph','continuation'),('normsum','dense'),('rrf','dense'),('random','dense')]
SENTINEL=65535

def sha256_file(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def embedded_sha(path):
 parts=path.name.split('.')
 for part in parts:
  if len(part)==64 and all(c in '0123456789abcdef' for c in part):return part
 return None

def dcg_binary(got,rel,k):
 return sum(1.0/math.log2(i+2) for i,d in enumerate(got[:k]) if d in rel)
def ndcg(got,rel,k):
 ideal=sum(1.0/math.log2(i+2) for i in range(min(len(rel),k)))
 return dcg_binary(got,rel,k)/ideal if ideal else 0.0
def recall(got,rel,k):return len(set(got[:k])&rel)/len(rel) if rel else 0.0
def chainrecall(got,rel,k):return float(rel and rel <= set(got[:k]))
def means(rows):
 keys=['ndcg10','recall2','recall5','recall10','recall100','chain_recall10','qscoped_f1_k10']
 return {k:sum(r[k] for r in rows)/len(rows) for k in keys}
def wlt(a,b,metric):
 vals=[x[metric]-y[metric] for x,y in zip(a,b)]
 return {'wins':sum(v>0 for v in vals),'losses':sum(v<0 for v in vals),'ties':sum(v==0 for v in vals),'mean_diff':sum(vals)/len(vals)}
def bootstrap_diff(a,b,metric,clu_indices,seed=20261213,reps=2000):
 # Same fixed-seed cluster resampling as the original scorer, vectorized by
 # cluster multiplicity. Concatenation order in the original loop does not affect the mean.
 rng=np.random.default_rng(seed)
 av=np.array([r[metric] for r in a]);bv=np.array([r[metric] for r in b]);obs=float(np.mean(av-bv))
 nclu=len(clu_indices);sizes=np.array([len(x) for x in clu_indices],dtype=np.float64)
 sums=np.array([float(np.sum((av-bv)[np.array(x,dtype=np.int64)])) for x in clu_indices],dtype=np.float64)
 picked=rng.integers(0,nclu,(reps,nclu))
 flat=picked.ravel()+np.repeat(np.arange(reps,dtype=np.int64)*nclu,nclu)
 mult=np.bincount(flat,minlength=reps*nclu).reshape(reps,nclu).astype(np.float64)
 vals=(mult@sums)/(mult@sizes)
 lo,hi=np.percentile(vals,[2.5,97.5])
 return {'observed_diff':obs,'ci95':[float(lo),float(hi)],'reps':reps,'seed':seed}
def close(a,b,tol=2e-10):
 if isinstance(a,(int,float)) and isinstance(b,(int,float)):return abs(float(a)-float(b))<=tol
 return a==b
def compare_value(path,got,exp,errors,tol=2e-10):
 if isinstance(exp,dict):
  if not isinstance(got,dict):errors.append(path+' type');return
  for k,v in exp.items():compare_value(path+'.'+k,got.get(k),v,errors,tol)
 elif isinstance(exp,list):
  if not isinstance(got,list) or len(got)!=len(exp):errors.append(path+' list');return
  for i,(g,e) in enumerate(zip(got,exp)):compare_value(f'{path}[{i}]',g,e,errors,tol)
 elif isinstance(exp,(int,float)):
  if not close(got,exp,tol):errors.append(f'{path}: got {got!r} expected {exp!r}')
 elif got!=exp:errors.append(f'{path}: got {got!r} expected {exp!r}')

def load_frozen(fdir):
 files=list(fdir.glob('*.npz'))
 bykind={}
 for p in files:
  if p.name.startswith('musique-rankings-top100.'):bykind['rankings']=p
  elif p.name.startswith('musique-qrels.'):bykind['qrels']=p
  elif p.name.startswith('musique-question-contexts.'):bykind['contexts']=p
 if sorted(bykind)!=['contexts','qrels','rankings']:raise ValueError('missing frozen npz artifacts')
 hashes={}
 for p in files+[fdir/'query_ids.json',fdir/'corpus_content_ids.txt',fdir/'frozen-export-manifest.json']:
  h=sha256_file(p);emb=embedded_sha(p);hashes[p.name]=h
  if emb and emb!=h:raise ValueError(f'sha embedded filename mismatch {p.name}')
 qids=json.loads((fdir/'query_ids.json').read_text())
 cids=(fdir/'corpus_content_ids.txt').read_text().splitlines()
 zr=np.load(bykind['rankings']);zq=np.load(bykind['qrels']);zc=np.load(bykind['contexts'])
 return qids,cids,zr,zq,zc,hashes

def compute(qids,zr,zq,zc):
 # Materialize compressed npz arrays once; repeated lazy npz member access would otherwise decompress per query.
 ranking_all=zr['ranking_content_index'][:];scores_all=zr['scores'][:];present_all=zr['present'][:];qscoped_arr=zr['qscoped_order'][:];qrels_arr=zq['qrels'][:];cluster_arr=zq['cluster_index'][:];own_arr=zc['own_contexts'][:]
 n=len(qids);relsets=[];ownsets=[]
 for qi in range(n):
  relsets.append({int(x) for x in qrels_arr[qi] if int(x)!=SENTINEL})
  ownsets.append({int(x) for x in own_arr[qi] if int(x)!=SENTINEL})
 pm={}
 for ai,arm in enumerate(ARMS):
  rows=[]
  for qi in range(n):
   valid=present_all[ai,qi]
   got=[int(x) for x in ranking_all[ai,qi][valid] if int(x)!=SENTINEL]
   rel=relsets[qi];own=ownsets[qi]
   filtered=[];seen=set()
   for d in got:
    if d in own and d not in seen:seen.add(d);filtered.append(d)
   qorder=[int(x) for x in qscoped_arr[ai,qi] if int(x)!=SENTINEL]
   pred=set(qorder[:10]);tp=len(pred&rel);p=tp/10;r=tp/len(rel);f=2*p*r/(p+r) if tp else 0.0
   rows.append({'query_id':qids[qi],'ndcg10':ndcg(got,rel,10),'recall2':recall(got,rel,2),'recall5':recall(got,rel,5),'recall10':recall(got,rel,10),'recall100':recall(got,rel,100),'chain_recall10':chainrecall(got,rel,10),'qscoped_f1_k10':f,'support_count':len(rel)})
  pm[arm]=rows
 summary={arm:means(rows) for arm,rows in pm.items()}
 cluster_index=cluster_arr;clu=[];pos={}
 for qi,ci in enumerate(cluster_index):
  ci=int(ci)
  if ci not in pos:pos[ci]=len(clu);clu.append([])
  clu[pos[ci]].append(qi)
 comps=[]
 for x,y in COMPARISONS:
  row={'comparison':f'{x}-{y}','first':x,'second':y,'ndcg10_wlt':wlt(pm[x],pm[y],'ndcg10'),'recall10_wlt':wlt(pm[x],pm[y],'recall10')}
  row['ndcg10_cluster_bootstrap']=bootstrap_diff(pm[x],pm[y],'ndcg10',clu)
  row['recall10_cluster_bootstrap']=bootstrap_diff(pm[x],pm[y],'recall10',clu)
  comps.append(row)
 def poscomp(x,y):
  z=next(r for r in comps if r['first']==x and r['second']==y);return z['ndcg10_cluster_bootstrap']['ci95'][0]>0 and z['ndcg10_wlt']['wins']>z['ndcg10_wlt']['losses']
 def noloss(x,y):
  z=next(r for r in comps if r['first']==x and r['second']==y);return z['recall10_cluster_bootstrap']['ci95'][1]>=0
 broad=poscomp('graph','dense') and poscomp('graph','normsum') and poscomp('graph','rrf') and noloss('graph','normsum')
 specific=poscomp('graph','randomslot') and poscomp('graph','continuation') and noloss('graph','randomslot') and noloss('graph','continuation')
 failures=[]
 for x,y in [('graph','dense'),('graph','normsum'),('graph','rrf'),('graph','randomslot'),('graph','continuation')]:
  z=next(r for r in comps if r['first']==x and r['second']==y)
  nd=z['ndcg10_cluster_bootstrap']['ci95'][0]>0 and z['ndcg10_wlt']['wins']>z['ndcg10_wlt']['losses'];rl=z['recall10_cluster_bootstrap']['ci95'][1]>=0
  if not nd or not rl:failures.append({'comparison':z['comparison'],'ndcg10_positive':nd,'recall10_no_loss':rl,'ndcg10_diff':z['ndcg10_wlt']['mean_diff'],'ndcg10_ci95':z['ndcg10_cluster_bootstrap']['ci95'],'ndcg10_wlt':z['ndcg10_wlt'],'recall10_diff':z['recall10_wlt']['mean_diff'],'recall10_ci95':z['recall10_cluster_bootstrap']['ci95'],'recall10_wlt':z['recall10_wlt']})
 return {'summary':summary,'comparisons':comps,'acceptance':{'broad_retrieval_win':broad,'graph_specific_claim':specific},'failure_ledger':failures,'clusters':{'count':len(clu),'largest_size':max(len(x) for x in clu),'largest_fraction':max(len(x) for x in clu)/n,'degenerate_descriptive_only':max(len(x) for x in clu)/n>0.5}}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--musique-dir',default=str(Path(__file__).resolve().parent));ap.add_argument('--out',required=True);a=ap.parse_args()
 t=time.time();base=Path(a.musique_dir);fdir=base/'frozen';expected=json.loads((base/'results'/'retrieval-metrics.json').read_text())
 qids,cids,zr,zq,zc,hashes=load_frozen(fdir);got=compute(qids,zr,zq,zc)
 errors=[]
 compare_value('summary',got['summary'],expected['summary'],errors)
 compare_value('comparisons',got['comparisons'],expected['comparisons'],errors)
 compare_value('acceptance',got['acceptance'],expected['acceptance'],errors)
 compare_value('failure_ledger',got['failure_ledger'],expected['failure_ledger'],errors)
 compare_value('clusters',got['clusters'],expected['clusters'],errors)
 # Additional custody checks that do not require network or benchmark payload text.
 if len(qids)!=2417:errors.append('query count')
 if len(cids)!=21100:errors.append('corpus count')
 subset=(base/'data'/'answer-subset-150.ids.txt').read_bytes()
 subset_sha=hashlib.sha256(subset).hexdigest()
 if subset_sha!='6b118c6e9c59c22537c83eee7eb946c9abe3b4b394bd2bad5e9b6bc87c966996':errors.append('subset sha')
 receipt={'schema_version':'musique-frozen-verification-v1','status':'pass' if not errors else 'fail','errors':errors,'verified_numbers':['summary','comparisons','acceptance','failure_ledger','clusters'],'artifact_sha256':hashes,'subset_sha256':subset_sha,'seconds':time.time()-t,'network':'not_used','gpu':'not_used','test_access':'none'}
 Path(a.out).parent.mkdir(parents=True,exist_ok=True);Path(a.out).write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'status':receipt['status'],'errors':errors,'out':str(a.out),'seconds':receipt['seconds']},sort_keys=True))
 raise SystemExit(0 if not errors else 1)
if __name__=='__main__':main()
