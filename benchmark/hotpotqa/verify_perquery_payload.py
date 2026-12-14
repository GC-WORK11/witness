#!/usr/bin/env python3
"""Verify the bundled alpha075-depth1000 per-query payload and recompute its strict score."""
import argparse,hashlib,json,os,subprocess,sys,time
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","evidence","hotpotqa-frozen-rankings-v1"))
from frozen_blob import materialize

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--payload',required=True);ap.add_argument('--python',required=True);ap.add_argument('--out',required=True);ap.add_argument('--boots',type=int,default=2000);a=ap.parse_args()
 root=os.path.abspath(a.payload);man=json.load(open(os.path.join(root,'MANIFEST.json')));errors=[];files=[]
 for item in man.get('files',[]):
  rel=item['path'];p=os.path.join(root,rel)
  if not os.path.exists(p) and os.path.exists(p+'.zst'):
   try:materialize(root,rel,expect=item.get('sha256'))
   except Exception as e:errors.append({'path':rel,'error':str(e)});continue
  if not os.path.exists(p):errors.append({'path':rel,'error':'missing'});continue
  got=shafile(p);ok=got==item.get('sha256');files.append({'path':rel,'sha256':got,'expected':item.get('sha256'),'pass':ok})
  if not ok:errors.append({'path':rel,'error':'sha256 mismatch','expected':item.get('sha256'),'actual':got})
 score_out=a.out+'.recomputed.json';log_out=a.out+'.score.log';os.makedirs(os.path.dirname(a.out) or '.',exist_ok=True)
 # dense-only arm: scored from the frozen-rankings custody evidence (digest enforced by materialize).
 # the dense final top100 is the same row format; custody root is sibling evidence dir.
 frozen_root=os.path.join(os.path.dirname(os.path.abspath(root)),'hotpotqa-frozen-rankings-v1')
 dense_rel='dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl'
 dense_path=None
 try:
  dense_path=materialize(frozen_root,dense_rel)
 except Exception as e:
  errors.append({'error':'dense arm materialization failed','details':str(e)})
 cmd=[a.python,os.path.join(root,'score.py'),'--qrels',os.path.join(root,'hotpotqa-dev-qrels.parquet'),'--out',score_out,'--boots',str(a.boots),
      '--ranking',os.path.join(root,'alpha075-depth1000-graph-off-ranks.jsonl'),'--label','alpha075_depth1000_graph_off',
      '--ranking',os.path.join(root,'alpha075-depth1000-graph-on-ranks.jsonl'),'--label','alpha075_depth1000_graph_on']
 if dense_path:cmd+=['--ranking',dense_path,'--label','dense_cohere_embed_english_v3']
 t=time.perf_counter()
 with open(log_out,'w') as lf:cp=subprocess.run(cmd,cwd=root,stdout=lf,stderr=subprocess.STDOUT)
 if cp.returncode:errors.append({'error':'scorer failed','returncode':cp.returncode,'log':log_out})
 metrics={}
 if os.path.exists(score_out):
  d=json.load(open(score_out));metrics={x['label']:x['metrics_percent']['ndcg10'] for x in d.get('arms',[])}
  expected=man.get('clean_room_proof',{}).get('ndcg10_percent',{})
  for k,want in expected.items():
   got=metrics.get(k)
   if got!=want:errors.append({'error':'metric mismatch','arm':k,'expected':want,'actual':got})
 exp=man.get('expected_metrics_ndcg10_percent') or {}
 for arm,want in exp.items():
  if arm in ('tolerance','semantics'):continue
  got=metrics.get(arm)
  tol=exp.get('tolerance',1e-9)
  if got is None or abs(got-want)>tol:
   errors.append({'error':'metric mismatch vs manifest expectation','arm':arm,'expected':want,'actual':got})
 out={'schema_version':'hotpotqa-alpha075-perquery-payload-verification-v1','payload':root,'seconds':time.perf_counter()-t,'files':files,'metrics_ndcg10_percent':metrics,'score_output_sha256':shafile(score_out) if os.path.exists(score_out) else None,'score_log_sha256':shafile(log_out) if os.path.exists(log_out) else None,'errors':errors,'pass':not errors}
 with open(a.out,'w') as f:json.dump(out,f,indent=2,sort_keys=True);f.write('\n')
 print(json.dumps({'pass':not errors,'errors':errors,'out':a.out,'metrics_ndcg10_percent':metrics},indent=2,sort_keys=True))
 sys.exit(0 if not errors else 2)
if __name__=='__main__':main()
