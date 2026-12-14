#!/usr/bin/env python3
"""Build backward-compatible deep-fusion continuation using first-100 normsum calibration.

This is deliberately not normsum-over-500. Per-query min/max are frozen from the
first-100 dense/BM25 input lists, then applied without clamping to ranks 101..K.
"""
import argparse,json,hashlib,collections,time,os

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def load(path):
 out=collections.defaultdict(list)
 with open(path,encoding='utf8') as f:
  for line in f:
   r=json.loads(line);out[str(r['query_id'])].append((int(r['rank']),str(r['doc_id']),float(r['score'])))
 for q in out:out[q].sort()
 return dict(out)

def validate_topk(rows,k,label):
 bad=[]
 for q,rs in rows.items():
  if len(rs)<k or [x[0] for x in rs[:k]]!=list(range(1,k+1)):bad.append(q)
 if bad:raise ValueError(f'{label} noncanonical first{k} for {len(bad)} queries; first {bad[:3]}')

def norm_params(rows100):
 vals=[s for _,_,s in rows100];return min(vals),max(vals)

def normval(s,lo,hi):
 return 1.0 if hi==lo else (s-lo)/(hi-lo)

def fuse100_exact(dense,bm25,alpha):
 out={}
 for q in sorted(set(dense)&set(bm25)):
  scores=collections.defaultdict(float)
  for rows,w in ((dense[q][:100],alpha),(bm25[q][:100],1-alpha)):
   vals=[s for _,_,s in rows];lo=min(vals);hi=max(vals)
   for rank,d,s in rows:scores[d]+=w*(1.0 if hi==lo else (s-lo)/(hi-lo))
  order=sorted(scores,key=lambda d:(-scores[d],d))[:100]
  out[q]=[(i+1,d,scores[d]) for i,d in enumerate(order)]
 return out

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--dense',required=True);ap.add_argument('--bm25',required=True);ap.add_argument('--frozen-fusion',required=True);ap.add_argument('--frozen-dense');ap.add_argument('--out-prefix',required=True);ap.add_argument('--depth',type=int,default=500);a=ap.parse_args()
 t0=time.perf_counter();dense=load(a.dense);bm25=load(a.bm25);frozen=load(a.frozen_fusion)
 validate_topk(dense,a.depth,'dense');validate_topk(bm25,a.depth,'bm25');validate_topk(frozen,100,'frozen fusion')
 if set(dense)!=set(bm25) or set(dense)!=set(frozen):raise ValueError('query universe mismatch')
 # Validate regenerated dense first100 if frozen dense supplied.
 dense_val={'checked':False}
 if a.frozen_dense:
  fd=load(a.frozen_dense);validate_topk(fd,100,'frozen dense')
  mism=[]
  for q in sorted(fd):
   for rank in range(1,101):
    if fd[q][rank-1][1]!=dense[q][rank-1][1]:mism.append({'query_id':q,'rank':rank,'frozen':fd[q][rank-1][1],'regenerated':dense[q][rank-1][1]})
  dense_val={'checked':True,'doc_order_mismatches':len(mism),'first10':mism[:10]}
 # Exact first100 fusion recheck under original bounded-input semantics.
 recheck=fuse100_exact(dense,bm25,0.75)
 recheck_path=a.out_prefix+'.fusion100-recheck.topk.jsonl'
 with open(recheck_path,'w',encoding='utf8') as w:
  for q in sorted(recheck):
   for rank,d,s in recheck[q]:w.write(json.dumps({'query_id':q,'rank':rank,'doc_id':d,'score':s},separators=(',',':'))+'\n')
 mism=[];max_score_delta=0.0;score_exact=0;score_total=0
 for q in sorted(frozen):
  for rank in range(1,101):
   fd=frozen[q][rank-1];rr=recheck[q][rank-1]
   if fd[1]!=rr[1]:mism.append({'query_id':q,'rank':rank,'frozen':fd[1],'recheck':rr[1]})
   else:
    score_total+=1;score_exact+=int(fd[2]==rr[2]);max_score_delta=max(max_score_delta,abs(fd[2]-rr[2]))
 # Calibrated deep continuation.
 pool_path=a.out_prefix+'.fusion100calibrated-deep500-pool.jsonl'
 full_path=a.out_prefix+'.fusion100calibrated-deep500-full.jsonl'
 stats={};constant_queries=[];neg_queries={};fused_exact_tie_queries={}
 with open(pool_path,'w',encoding='utf8') as wp,open(full_path,'w',encoding='utf8') as wf:
  for q in sorted(dense):
   dlo,dhi=norm_params(dense[q][:100]);blo,bhi=norm_params(bm25[q][:100])
   if dhi==dlo or bhi==blo:constant_queries.append(q)
   scores=collections.defaultdict(float);provenance={};negd=negb=zero_d=zero_b=0
   for rows,w,lo,hi,tag in ((dense[q],0.75,dlo,dhi,'dense'),(bm25[q],0.25,blo,bhi,'bm25')):
    for rank,d,s in rows[:a.depth]:
     nv=normval(s,lo,hi)
     if rank>100:
      if nv<0:
       if tag=='dense':negd+=1
       else:negb+=1
      if nv==0.0:
       if tag=='dense':zero_d+=1
       else:zero_b+=1
     scores[d]+=w*nv
     provenance.setdefault(d,{})[tag]={'rank':rank,'raw_score':s,'normalized':nv}
   order=sorted(scores,key=lambda x:(-scores[x],x))
   # count queries with at least one exact fused-score tie anywhere in the union
   vals=sorted((scores[d] for d in order))
   if any(vals[i]==vals[i-1] for i in range(1,len(vals))):fused_exact_tie_queries[q]=True
   if negd or negb:neg_queries[q]={'dense_negative':negd,'bm25_negative':negb,'dense_zero':zero_d,'bm25_zero':zero_b}
   baseline_ids={d for _,d,_ in frozen[q][:100]}
   for fullrank,d in enumerate(order,1):
    pr=provenance[d]
    wf.write(json.dumps({'query_id':q,'full_deep_rank':fullrank,'doc_id':d,'fused_score':scores[d],'in_frozen_fusion_top100':d in baseline_ids,'dense':pr.get('dense'),'bm25':pr.get('bm25')},separators=(',',':'))+'\n')
   cr=0
   for d in order:
    if d in baseline_ids:continue
    cr+=1;pr=provenance[d]
    wp.write(json.dumps({'query_id':q,'control_rank':cr,'doc_id':d,'fused_score':scores[d],'dense_rank':pr.get('dense',{}).get('rank'),'bm25_rank':pr.get('bm25',{}).get('rank')},separators=(',',':'))+'\n')
   stats[q]={'control_candidates':cr,'dense_negative_extrapolated':negd,'bm25_negative_extrapolated':negb,'dense_zero_extrapolated':zero_d,'bm25_zero_extrapolated':zero_b,'constant_input':q in constant_queries,'has_exact_fused_tie':q in fused_exact_tie_queries}
 validation={
  'schema_version':'ic006-hotpotqa-fusion100calibrated-deep500-validation-v1',
  'seconds':time.perf_counter()-t0,
  'depth':a.depth,'alpha':0.75,
  'dense_first100_vs_frozen':dense_val,
  'fusion100_recheck':{'doc_order_mismatches':len(mism),'first10':mism[:10],'same_doc_score_rows_exact':score_exact,'same_doc_score_rows_total':score_total,'max_abs_score_delta':max_score_delta,'output_sha256':shafile(recheck_path)},
  'negative_extrapolation_queries':len(neg_queries),'negative_extrapolation_first20':dict(list(neg_queries.items())[:20]),
  'constant_input_queries':len(constant_queries),'constant_input_first20':constant_queries[:20],
  'queries_with_exact_fused_ties':len(fused_exact_tie_queries),
  'control_candidate_distribution':dict(collections.Counter(x['control_candidates'] for x in stats.values())),
  'inputs':{'dense_sha256':shafile(a.dense),'bm25_sha256':shafile(a.bm25),'frozen_fusion_sha256':shafile(a.frozen_fusion),'frozen_dense_sha256':shafile(a.frozen_dense) if a.frozen_dense else None},
  'outputs':{'pool_jsonl':{'path':pool_path,'sha256':shafile(pool_path),'bytes':os.path.getsize(pool_path)},'full_deep_jsonl':{'path':full_path,'sha256':shafile(full_path),'bytes':os.path.getsize(full_path)},'fusion100_recheck':{'path':recheck_path,'sha256':shafile(recheck_path)}},
  'script_sha256':shafile(__file__),
 }
 vp=a.out_prefix+'.validation.json';open(vp,'w').write(json.dumps(validation,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'validation':vp,'validation_sha256':shafile(vp),'fusion100_doc_mismatches':len(mism),'pool_sha256':validation['outputs']['pool_jsonl']['sha256'],'control_candidate_distribution':validation['control_candidate_distribution']},indent=2,sort_keys=True))
 if mism:raise SystemExit('fusion first100 recheck failed; refusing to treat control as validated')
if __name__=='__main__':main()
