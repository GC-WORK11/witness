#!/usr/bin/env python3
"""Validate contiguous rank structure, duplicate IDs, and serialized score ordering/tie policy."""
import json,sys,hashlib,collections
p=sys.argv[1];cur=None;rows=[];errs=[];nq=0;nr=0
def finish(q,rows):
 global errs
 if not rows:return
 if len(rows)!=100:errs.append({'query_id':q,'error':'row_count','count':len(rows)})
 if len({d for _,d,_ in rows})!=len(rows):errs.append({'query_id':q,'error':'duplicate_doc'})
 for i,(rank,d,s) in enumerate(rows,1):
  if rank!=i:errs.append({'query_id':q,'error':'noncontiguous_rank','rank':rank,'expected':i});break
 for a,b in zip(rows,rows[1:]):
  if a[2]<b[2]:errs.append({'query_id':q,'error':'score_order_decrease','ranks':[a[0],b[0]]});break
  if a[2]==b[2] and a[1]>b[1]:errs.append({'query_id':q,'error':'lexical_tie_order','ranks':[a[0],b[0]]});break
for line in open(p):
 r=json.loads(line);q=r['query_id'];tup=(r['rank'],r['doc_id'],r['score']);nr+=1
 if cur is None:cur=q
 if q!=cur:finish(cur,rows);nq+=1;cur=q;rows=[]
 rows.append(tup)
finish(cur,rows);nq+=1
h=hashlib.sha256(open(p,'rb').read()).hexdigest()
out={'schema_version':'ic006-ranking-score-order-validation-v1','path':p,'sha256':h,'queries':nq,'rows':nr,'errors':errs[:20],'error_count':len(errs),'ok':not errs}
print(json.dumps(out,indent=2))
