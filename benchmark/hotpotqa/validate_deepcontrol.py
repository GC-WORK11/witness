#!/usr/bin/env python3
"""Mechanical validation for cardinality-matched deep-control artifacts."""
import sys,json,collections,hashlib

def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def rows(p):
 out=collections.defaultdict(list)
 for line in open(p):
  r=json.loads(line);out[r['query_id']].append(r)
 return out
def main():
 if len(sys.argv)!=6:raise SystemExit('usage: validate_deepcontrol.py BASELINE RANKCONSISTENT EVIDENCE POOL OUT')
 base,rank,evp,poolp,outpath=sys.argv[1:]
 B=rows(base);R=rows(rank);E={};pool=collections.defaultdict(set)
 for line in open(evp):
  r=json.loads(line);E[r['query_id']]=r
 for line in open(poolp):
  r=json.loads(line);pool[r['query_id']].add(r['doc_id'])
 errors=[];counts=collections.Counter();unmatched=0
 if set(B)!=set(R) or set(B)!=set(E):errors.append({'error':'query universe mismatch'})
 for q in sorted(set(B)&set(R)&set(E)):
  br=sorted(B[q],key=lambda x:x['rank']);rr=sorted(R[q],key=lambda x:x['rank']);ev=E[q];counts[ev['status']]+=1
  if [x['rank'] for x in rr]!=list(range(1,101)):errors.append({'error':'noncanonical ranks','query_id':q})
  docs=[x['doc_id'] for x in rr]
  if len(docs)!=len(set(docs)):errors.append({'error':'duplicate docs','query_id':q})
  for x,y in zip(rr,rr[1:]):
   if x['score']<y['score'] or (x['score']==y['score'] and x['doc_id']>y['doc_id']):errors.append({'error':'score/tie order','query_id':q});break
  n=ev['required_substitutions'];ins=ev['inserted_substitutions'];positions=ev['positions']
  expected=[8] if n==1 else ([8,9] if n==2 else [])
  if positions!=expected:errors.append({'error':'bad positions','query_id':q,'positions':positions,'n':n})
  if ins>n or ins!=len(ev['subs']):errors.append({'error':'insertion count inconsistent','query_id':q})
  if n==0 and [x['doc_id'] for x in rr]!=[x['doc_id'] for x in br]:errors.append({'error':'zero-substitution query changed','query_id':q})
  if ev['budget_used']>24:errors.append({'error':'budget exceeded','query_id':q})
  bd={x['doc_id'] for x in br}
  for sub in ev['subs']:
   pos=sub['position']
   if rr[pos]['doc_id']!=sub['target']:errors.append({'error':'target position mismatch','query_id':q,'position':pos})
   if br[pos]['doc_id']!=sub['replaced']:errors.append({'error':'replaced mismatch','query_id':q,'position':pos})
   if sub['target'] not in pool[q]:errors.append({'error':'target not in deep pool','query_id':q,'target':sub['target']})
   if sub['target'] in bd:errors.append({'error':'target already baseline','query_id':q,'target':sub['target']})
  if ev['status'].startswith('unmatched'):unmatched+=1
 out={'schema_version':'ic006-hotpotqa-deepcontrol-mechanical-validation-v1','ok':not errors,'error_count':len(errors),'errors_first20':errors[:20],'counts':dict(counts),'unmatched_queries':unmatched,'sha256':{'baseline':sha(base),'rankconsistent':sha(rank),'evidence':sha(evp),'pool':sha(poolp)}}
 open(outpath,'w').write(json.dumps(out,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'ok':not errors,'error_count':len(errors),'out':outpath},sort_keys=True))
 sys.exit(0 if not errors else 2)
if __name__=='__main__':main()
