#!/usr/bin/env python3
"""Transparent non-neural hybrid retrieval control: RRF fusion of independent lexical/statistical candidate lists.

Inputs are candidate-only JSONL files (query + retrieval rows), preserving inference custody.
Gold is joined only after fused predictions are formed. No neural/dense/reranker claim.
"""
import argparse,json,time
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent))
from quest_tantivy_bm25 import metrics

def canon_rows(path):
 out=[]
 for line in open(path,encoding='utf8'):
  r=json.loads(line); rows=[]
  for x in r.get('retrieval',[]): rows.append(x['title'])
  out.append({'query':r['query'],'rows':rows})
 return out

def strip_eval_rows(eval_rows,out_jsonl,depth):
 rows=json.load(open(eval_rows,encoding='utf8'))
 with open(out_jsonl,'w',encoding='utf8') as f:
  for r in rows:
   hits=(r.get('top_hits') or r.get('top_combined') or r.get('fusion') or [])[:depth]
   f.write(json.dumps({'query':r['query'],'retrieval':[{'title':h['title'],'rank':i+1,'score':h.get('score')} for i,h in enumerate(hits)]},sort_keys=True)+'\n')

def rrf(lists,k=60.0):
 score={}; evidence={}
 for li,rows in enumerate(lists):
  for rank,title in enumerate(rows,1):
   score[title]=score.get(title,0)+1/(k+rank); evidence.setdefault(title,[]).append({'list':li,'rank':rank})
 return sorted(score,key=lambda x:(-score[x],x)),score,evidence

def run(inputs,goldsplit,out_prefix,depth=128,answer_size=32,k=60.0):
 arms=[canon_rows(p) for p in inputs]; gold=[json.loads(x) for x in open(goldsplit,encoding='utf8')]
 n=len(gold)
 if any(len(x)!=n for x in arms): raise ValueError('arm/gold row count mismatch')
 preds=[]; out=[]; t=time.time()
 for i in range(n):
  lists=[]
  for arm in arms:
   if arm[i]['query']!=arms[0][i]['query']: raise ValueError('query order mismatch')
   # unique titles preserving rank
   seen=[]
   for x in arm[i]['rows'][:depth]:
    if x not in seen: seen.append(x)
   lists.append(seen)
  fused,scores,evidence=rrf(lists,k)
  pred=[]
  for title in fused:
   if title not in pred: pred.append(title)
   if len(pred)>=answer_size: break
  preds.append(pred); out.append({'i':i,'query':arms[0][i]['query'],'gold':gold[i]['docs'],'prediction':pred,'fusion':[{'title':x,'rrf_score':scores[x],'source_ranks':evidence[x]} for x in fused[:depth]],'note':'gold joined only after fusion'})
 m=metrics([r['docs'] for r in gold],preds); total_ms=(time.time()-t)*1000; m['seconds']=total_ms/1000; m['timing']={'parse_ms':0.0,'total_ms':total_ms,'retrieval_ms':total_ms}; m['response_coverage']={'rows':n,'empty_predictions':sum(not p for p in preds),'partial_predictions':sum(bool(p) and len(p)<answer_size for p in preds),'full_budget_predictions':sum(len(p)>=answer_size for p in preds),'coverage_complete':True}
 result={'schema_version':'ic-003-control-probe','control_label':'transparent non-neural RRF hybrid statistical control; no hosted reranker/dense neural retrieval','inputs':inputs,'rows':n,'candidate_depth_per_arm':depth,'answer_size':answer_size,'rrf_k':k,'metrics':m,'split_custody':'candidate inputs stripped to query+retrieval only; gold joined after fusion'}
 Path(str(out_prefix)+'.summary.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 Path(str(out_prefix)+'.rows.json').write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
 print(json.dumps(m,sort_keys=True))

def main():
 ap=argparse.ArgumentParser(); sub=ap.add_subparsers(dest='cmd',required=True)
 st=sub.add_parser('strip'); st.add_argument('eval_rows'); st.add_argument('out_jsonl'); st.add_argument('--depth',type=int,default=128)
 rn=sub.add_parser('run'); rn.add_argument('goldsplit'); rn.add_argument('out_prefix'); rn.add_argument('inputs',nargs='+'); rn.add_argument('--depth',type=int,default=128); rn.add_argument('--answer-size',type=int,default=32); rn.add_argument('--k',type=float,default=60.0)
 a=ap.parse_args()
 if a.cmd=='strip': strip_eval_rows(a.eval_rows,a.out_jsonl,a.depth)
 else: run(a.inputs,a.goldsplit,a.out_prefix,a.depth,a.answer_size,a.k)
if __name__=='__main__': main()
