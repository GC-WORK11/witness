#!/usr/bin/env python3
"""Self-contained mechanics smoke for the train-frozen QUEST cascade scripts.

Uses synthetic tiny data only. This validates wiring and file contracts; it is not a
benchmark performance measurement.
"""
import json,subprocess,sys,tempfile
from pathlib import Path

def write_jsonl(p,rows):
 with open(p,'w') as f:
  for r in rows:f.write(json.dumps(r,sort_keys=True)+'\n')

def main():
 root=Path(__file__).resolve().parent
 with tempfile.TemporaryDirectory() as td:
  d=Path(td)
  docs=[]
  for i in range(40):
   key='type:film' if i%2==0 else 'type:plant'
   docs.append({'idx':i,'title':f'Doc {i:02d}','facets':[key,f'nat:x{i%3}']})
  write_jsonl(d/'facets.jsonl',docs)
  (d/'dups.json').write_text('[]\n')
  def planrow(q):
   c={'keys':['type:film'],'residual':[],'raw':'films'}
   return {'query':q,'plan_id':'smoke-'+q,'plan':{'positive_groups':[[c]],'positive':[c],'negative':[]}}
  def goldrow(q,titles):return {'query':q,'docs':titles,'metadata':{}}
  def candrow(q,titles):return {'query':q,'retrieval':[{'rank':i+1,'score':None,'title':t} for i,t in enumerate(titles)]}
  titles=[x['title'] for x in docs]
  even=[x['title'] for x in docs if x['idx']%2==0]
  trainq=['smoke train query'];valq=['smoke validation query']
  write_jsonl(d/'train-plans.jsonl',[planrow(trainq[0])]);write_jsonl(d/'val-plans.jsonl',[planrow(valq[0])])
  write_jsonl(d/'train-gold.jsonl',[goldrow(trainq[0],even[:2])]);write_jsonl(d/'val-gold.jsonl',[goldrow(valq[0],even[:2])])
  for split,qs in [('train',trainq),('val',valq)]:
   write_jsonl(d/f'{split}-direct.jsonl',[candrow(q,titles) for q in qs])
   write_jsonl(d/f'{split}-logic.jsonl',[candrow(q,list(reversed(titles))) for q in qs])
  out=d/'out'
  cmd=[sys.executable,str(root/'freeze_trainfallback.py'),'--train-direct',str(d/'train-direct.jsonl'),'--train-logic',str(d/'train-logic.jsonl'),'--val-direct',str(d/'val-direct.jsonl'),'--val-logic',str(d/'val-logic.jsonl'),'--train-gold',str(d/'train-gold.jsonl'),'--val-gold',str(d/'val-gold.jsonl'),'--out-prefix',str(out/'fallback'),'--workers','1']
  subprocess.run(cmd,check=True,capture_output=True,text=True)
  cmd=[sys.executable,str(root/'tune_cascade_trainfrozen.py'),'--facets',str(d/'facets.jsonl'),'--duplicates',str(d/'dups.json'),'--train-plans',str(d/'train-plans.jsonl'),'--train-gold',str(d/'train-gold.jsonl'),'--val-plans',str(d/'val-plans.jsonl'),'--val-gold',str(d/'val-gold.jsonl'),'--train-control-rows',str(out/'fallback-trainq.rows.json'),'--val-control-rows',str(out/'fallback-val.rows.json'),'--out-prefix',str(out/'cascade')]
  subprocess.run(cmd,check=True,capture_output=True,text=True)
  fb=json.load(open(out/'fallback.json'));ca=json.load(open(out/'cascade.json'))
  pred=[json.loads(x) for x in open(out/'cascade-val.pred.jsonl')]
  assert len(pred)==1 and pred[0]['query']==valq[0] and isinstance(pred[0]['docs'],list)
  result={'schema_version':'quest-trainfrozen-smoke-v1','valid':True,'fallback_rows':fb['splits']['validation']['rows'],'cascade_rows':ca['splits']['val']['rows'],'synthetic_only':True,'not_benchmark_performance':True}
  print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
