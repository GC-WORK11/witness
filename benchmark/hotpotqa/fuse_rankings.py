#!/usr/bin/env python3
"""Fuse dense and BM25 HotpotQA rankings at fixed final top-k budget."""
import argparse,json,collections,time,hashlib,os

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def load(path):
 out=collections.defaultdict(list)
 with open(path,encoding='utf8') as f:
  for line in f:
   r=json.loads(line);out[r['query_id']].append((int(r['rank']),r['doc_id'],float(r['score'])))
 return dict(out)
def fuse_rrf(a,b,k,topk):
 qs=sorted(set(a)|set(b));out={}
 for q in qs:
  scores=collections.defaultdict(float)
  for rank,d,s in a.get(q,[]):scores[d]+=1.0/(k+rank)
  for rank,d,s in b.get(q,[]):scores[d]+=1.0/(k+rank)
  order=sorted(scores,key=lambda d:(-scores[d],d))[:topk]
  out[q]=[(i+1,d,scores[d]) for i,d in enumerate(order)]
 return out
def fuse_normsum(a,b,alpha,topk):
 # Per-query min-max normalization within each input list; absent means zero.
 # If a list has constant scores, present items normalize to 1 because presence is evidence.
 qs=sorted(set(a)|set(b));out={}
 for q in qs:
  parts=[]
  for rows,w in [(a.get(q,[]),alpha),(b.get(q,[]),1-alpha)]:
   if not rows:continue
   vals=[s for _,_,s in rows];lo=min(vals);hi=max(vals)
   norm={}
   for rank,d,s in rows:norm[d]=1.0 if hi==lo else (s-lo)/(hi-lo)
   parts.append((norm,w))
  scores=collections.defaultdict(float)
  for norm,w in parts:
   for d,v in norm.items():scores[d]+=w*v
  order=sorted(scores,key=lambda d:(-scores[d],d))[:topk]
  out[q]=[(i+1,d,scores[d]) for i,d in enumerate(order)]
 return out
def write(out,path):
 with open(path,'w',encoding='utf8') as f:
  for q in sorted(out):
   for rank,d,s in out[q]:f.write(json.dumps({'query_id':q,'rank':rank,'doc_id':d,'score':s},separators=(',',':'))+'\n')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--dense',required=True);ap.add_argument('--bm25',required=True);ap.add_argument('--method',choices=['rrf','normsum'],required=True);ap.add_argument('--param',type=float,required=True);ap.add_argument('--topk',type=int,default=100);ap.add_argument('--out-prefix',required=True);a=ap.parse_args()
 t=time.time();dense=load(a.dense);bm25=load(a.bm25)
 if a.method=='rrf':fused=fuse_rrf(dense,bm25,a.param,a.topk);pname='rrf_k'
 else:fused=fuse_normsum(dense,bm25,a.param,a.topk);pname='dense_alpha'
 path=a.out_prefix+'.topk.jsonl';write(fused,path)
 cfg={'schema_version':'ic006-beir-hotpotqa-fusion-config-v1','method':a.method,pname:a.param,'topk':a.topk,'candidate_semantics':'union of dense and BM25 input candidates only; final ranks truncated to topk','tie_policy':'fused score descending then lexical doc_id ascending','seconds':time.time()-t,'dense_sha256':shafile(a.dense),'bm25_sha256':shafile(a.bm25),'output_sha256':shafile(path)}
 open(a.out_prefix+'.config.json','w').write(json.dumps(cfg,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'output':path,'sha256':cfg['output_sha256'],'seconds':cfg['seconds']},indent=2))
if __name__=='__main__':main()
