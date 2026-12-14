#!/usr/bin/env python3
"""Validate B⇄A graph intervention artifacts before scoring."""
import argparse,json,collections,hashlib,sys

def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def load_rows(path):
 rows=[]
 with open(path) as f:
  for ln,line in enumerate(f,1):
   try:r=json.loads(line)
   except Exception as e:rows.append({'__parse_error__':str(e),'__line__':ln});continue
   r['__line__']=ln;rows.append(r)
 return rows
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--dense',required=True);ap.add_argument('--rankings',required=True);ap.add_argument('--evidence',required=True);ap.add_argument('--config');ap.add_argument('--expect-k',type=int,default=100);ap.add_argument('--out');a=ap.parse_args()
 dense=load_rows(a.dense);graph=load_rows(a.rankings);evid=load_rows(a.evidence);errors=[];warn=[]
 dqids={r.get('query_id') for r in dense};gqids={r.get('query_id') for r in graph};eqids={r.get('query_id') for r in evid}
 if dqids!=gqids:errors.append({'error':'dense/graph query-id set mismatch','dense_only':sorted(dqids-gqids)[:10],'graph_only':sorted(gqids-dqids)[:10]})
 if dqids!=eqids:errors.append({'error':'dense/evidence query-id set mismatch','dense_only':sorted(dqids-eqids)[:10],'evidence_only':sorted(eqids-dqids)[:10]})
 byq=collections.defaultdict(list)
 for r in graph:byq[r.get('query_id')].append(r)
 ebyq={r.get('query_id'):r for r in evid}
 dbyq=collections.defaultdict(list)
 for r in dense:dbyq[r.get('query_id')].append((r.get('rank'),r.get('doc_id'),r.get('score')))
 abstain=augmented=badstatus=0
 for q in sorted(gqids):
  rows=sorted(byq[q],key=lambda x:x.get('rank',0));ranks=[r.get('rank') for r in rows]
  if ranks!=list(range(1,a.expect_k+1)):errors.append({'error':'noncontiguous ranks','query_id':q,'first_ranks':ranks[:10],'count':len(rows)})
  docs=[r.get('doc_id') for r in rows]
  if len(docs)!=len(set(docs)):errors.append({'error':'duplicate doc_id within query','query_id':q})
  for x,y in zip(rows,rows[1:]):
   xs=float(x.get('score',0));ys=float(y.get('score',0))
   if xs<ys:errors.append({'error':'score_order_decrease','query_id':q,'ranks':[x.get('rank'),y.get('rank')]});break
   if xs==ys and str(x.get('doc_id'))>str(y.get('doc_id')):errors.append({'error':'lexical_tie_order','query_id':q,'ranks':[x.get('rank'),y.get('rank')]});break
  ev=ebyq.get(q,{});st=ev.get('status')
  if isinstance(st,str) and st.startswith('abstain'):
   abstain+=1
   if not (ev.get('abstain_reason') or (isinstance(st,str) and ':' in st)):warn.append({'warning':'abstain without reason','query_id':q})
   got=[(r.get('rank'),r.get('doc_id')) for r in rows]
   exp=[(rank,doc) for rank,doc,score in sorted(dbyq.get(q,[]))]
   if got!=exp:errors.append({'error':'abstention does not copy dense rank/doc order exactly','query_id':q})
  elif st in ('augmented','substituted'):
   augmented+=1
   if not (ev.get('bridge_chain') or ev.get('subs')):warn.append({'warning':'augmented row without bridge_chain/subs','query_id':q})
  else:badstatus+=1;errors.append({'error':'unknown/missing evidence status','query_id':q,'status':st})
 cfg={}
 if a.config:
  try:cfg=json.load(open(a.config))
  except Exception as e:errors.append({'error':'config unreadable','exception':str(e)})
  if cfg.get('input_dense_rows_sha256') and cfg['input_dense_rows_sha256']!=sha(a.dense):errors.append({'error':'config dense input sha mismatch'})
 res={'schema_version':'ic006-graph-intervention-validation-v2','ok':not errors,'error_count':len(errors),'warning_count':len(warn),'errors_first50':errors[:50],'warnings_first50':warn[:50],'counts':{'dense_rows':len(dense),'graph_rows':len(graph),'evidence_rows':len(evid),'queries_dense':len(dqids),'queries_graph':len(gqids),'augmented':augmented,'abstain':abstain,'bad_status':badstatus},'sha256':{'dense':sha(a.dense),'rankings':sha(a.rankings),'evidence':sha(a.evidence)}}
 txt=json.dumps(res,indent=2,sort_keys=True)+'\n'
 if a.out:open(a.out,'w').write(txt)
 print(txt)
 sys.exit(0 if not errors else 2)
if __name__=='__main__':main()
