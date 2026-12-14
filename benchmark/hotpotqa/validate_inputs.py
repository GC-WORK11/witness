#!/usr/bin/env python3
"""Fail-closed input validation shared by HotpotQA scoring entry points."""
import json,math,collections

class HarnessInputError(ValueError):
 def __init__(self,errors):
  self.errors=list(errors)
  super().__init__(json.dumps({'error_count':len(self.errors),'first_errors':self.errors[:20]},sort_keys=True))

def _err(errors,code,**kw):
 errors.append({'error':code,**kw})

def load_qrels(path,positive_per_query=2):
 rows=[];errors=[];seen=set()
 try:
  import pyarrow.parquet as pq
  rows=pq.read_table(path).to_pylist()
 except Exception as e:
  raise HarnessInputError([{'error':'qrels_read_failure','detail':str(e)}])
 for i,r in enumerate(rows):
  q=str(r.get('query_id',''));d=str(r.get('corpus_id',''))
  try:s=int(r.get('score'))
  except Exception:
   _err(errors,'qrels_bad_score',row=i,query_id=q,corpus_id=d);continue
  if not q or not d:_err(errors,'qrels_empty_id',row=i,query_id=q,corpus_id=d)
  if (q,d) in seen:_err(errors,'qrels_duplicate_pair',row=i,query_id=q,corpus_id=d)
  seen.add((q,d))
  if s<0:_err(errors,'qrels_negative_score',row=i,query_id=q,corpus_id=d)
 if errors:raise HarnessInputError(errors)
 qrels=collections.defaultdict(dict)
 for r in rows:
  s=int(r['score'])
  if s>0:qrels[str(r['query_id'])][str(r['corpus_id'])]=s
 if positive_per_query is not None:
  for q,rels in qrels.items():
   if len(rels)!=positive_per_query:_err(errors,'qrels_positive_count',query_id=q,expected=positive_per_query,actual=len(rels))
 if errors:raise HarnessInputError(errors)
 return dict(qrels)

def load_ranking(path,expected_qids=None,expect_k=100):
 errors=[];out=collections.defaultdict(list);line_errors=0
 try:f=open(path,encoding='utf8')
 except Exception as e:raise HarnessInputError([{'error':'ranking_read_failure','detail':str(e)}])
 with f:
  for ln,line in enumerate(f,1):
   try:r=json.loads(line)
   except Exception as e:
    line_errors+=1;_err(errors,'ranking_bad_json',line=ln,detail=str(e));continue
   q=str(r.get('query_id',''));d=str(r.get('doc_id',''))
   try:rank=int(r.get('rank'))
   except Exception:rank=None
   try:s=float(r.get('score'))
   except Exception:s=None
   if not q or not d:_err(errors,'ranking_empty_id',line=ln,query_id=q,doc_id=d)
   if rank is None:_err(errors,'ranking_bad_rank',line=ln,query_id=q,doc_id=d)
   if s is None or not math.isfinite(s):_err(errors,'ranking_nonfinite_or_bad_score',line=ln,query_id=q,doc_id=d)
   if rank is not None and s is not None:out[q].append((rank,d,s))
 if expected_qids is not None:
  exp=set(map(str,expected_qids));got=set(out)
  for q in sorted(exp-got)[:20]:_err(errors,'ranking_missing_query',query_id=q)
  for q in sorted(got-exp)[:20]:_err(errors,'ranking_extra_query',query_id=q)
  if len(exp-got)>20 or len(got-exp)>20:_err(errors,'ranking_query_universe_mismatch_count',missing=len(exp-got),extra=len(got-exp))
 for q,rows in out.items():
  if len(rows)!=expect_k:_err(errors,'ranking_bad_row_count',query_id=q,expected=expect_k,actual=len(rows))
  ranks=[x[0] for x in rows]
  if ranks!=list(range(1,len(rows)+1)):_err(errors,'ranking_noncanonical_rank_order',query_id=q,first_ranks=ranks[:20])
  docs=[x[1] for x in rows]
  if len(set(docs))!=len(docs):
   dup=sorted([d for d,c in collections.Counter(docs).items() if c>1])[:10]
   _err(errors,'ranking_duplicate_doc',query_id=q,doc_ids=dup)
  for i in range(len(rows)-1):
   r1,d1,s1=rows[i];r2,d2,s2=rows[i+1]
   if s1<s2:_err(errors,'ranking_score_increases',query_id=q,rank_pair=[r1,r2],doc_pair=[d1,d2],score_pair=[s1,s2])
   elif s1==s2 and d1>d2:_err(errors,'ranking_bad_exact_tie_order',query_id=q,rank_pair=[r1,r2],doc_pair=[d1,d2],score=s1)
 if errors:raise HarnessInputError(errors)
 return dict(out)
