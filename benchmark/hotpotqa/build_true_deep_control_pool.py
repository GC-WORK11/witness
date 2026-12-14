#!/usr/bin/env python3
"""Convert a true full-depth fusion ranking into the locked deep-control pool.

The pool is the full fused order, not a truncated-before-normalization continuation and
not the legacy calibrated extrapolation. Baseline rows remain present because the deep
control adapter itself skips baseline/documents already in the candidate set; preserving
full-rank order makes the locking explicit and byte-verifiable.
"""
import argparse,json,hashlib,time,os,collections

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--full-fusion',required=True);ap.add_argument('--out',required=True);a=ap.parse_args()
 t0=time.perf_counter();counts=collections.Counter();queries=set();bad=[]
 with open(a.full_fusion,encoding='utf8') as f,open(a.out+'.tmp','w',encoding='utf8') as w:
  for ln,line in enumerate(f,1):
   r=json.loads(line);q=str(r['query_id']);rank=int(r['rank']);d=str(r['doc_id']);s=float(r['score'])
   if rank!=counts[q]+1:bad.append({'line':ln,'query_id':q,'expected_rank':counts[q]+1,'actual_rank':rank})
   counts[q]+=1;queries.add(q)
   w.write(json.dumps({'query_id':q,'control_rank':rank,'doc_id':d,'fused_score':s,'dense_rank':None,'bm25_rank':None},separators=(',',':'))+'\n')
 if bad:
  os.unlink(a.out+'.tmp');raise SystemExit('noncanonical full-fusion ranks: '+json.dumps(bad[:5]))
 os.replace(a.out+'.tmp',a.out)
 dist=dict(collections.Counter(counts.values()))
 cfg={'schema_version':'hotpotqa-true-deep-control-pool-v1','seconds':time.perf_counter()-t0,'input_sha256':shafile(a.full_fusion),'output_sha256':shafile(a.out),'queries':len(queries),'rows_per_query_distribution':dist,'semantics':'full true-depth normsum fusion order renamed to control_rank; no truncation before normalization; no calibrated extrapolation','qrels_read':False,'test_accessed':False}
 open(a.out+'.config.json','w').write(json.dumps(cfg,indent=2,sort_keys=True)+'\n')
 print(json.dumps(cfg,indent=2,sort_keys=True))
if __name__=='__main__':main()
