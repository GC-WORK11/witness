#!/usr/bin/env python3
"""Fail-closed custody validator for the frozen HotpotQA dev ranking artifacts.

This validates exact bytes and structural identity only; it does not regenerate
rankings, create arms, read qrels into generation paths, or touch test inputs.
"""
import argparse,hashlib,json,os,sys
from frozen_blob import materialize
from validate_inputs import load_qrels,load_ranking,HarnessInputError

FILES={
 'dense_cohere_embed_english_v3_dev_top100':('dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl','7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0'),
 'alpha075_depth1000_graph_off_final_top100':('alpha075-depth1000-graph-off-final-top100.sha256-ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524.jsonl','ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524'),
 'alpha075_depth1000_graph_on_final_top100':('alpha075-depth1000-graph-on-final-top100.sha256-7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36.jsonl','7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36'),
 'alpha075_depth1000_true_control_pool':('alpha075-depth1000-true-control-pool.sha256-eb2cd322fd37098497e46851b69cfc6dbbd92a1b97877e502f8e44062f8b1d54.jsonl','eb2cd322fd37098497e46851b69cfc6dbbd92a1b97877e502f8e44062f8b1d54'),
 'hotpotqa_dev_qrels':('hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet','64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439'),
}
def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',default=os.path.dirname(os.path.abspath(__file__)));ap.add_argument('--out');a=ap.parse_args()
 root=os.path.abspath(a.root);errors=[];files={}
 for key,(rel,expect) in FILES.items():
  try:materialize(root,rel)
  except Exception as e:errors.append({"artifact":key,"error":str(e)})
 for key,(rel,expect) in FILES.items():
  p=os.path.join(root,rel);got=shafile(p) if os.path.exists(p) else None
  files[key]={'path':rel,'expected_sha256':expect,'sha256':got,'bytes':os.path.getsize(p) if os.path.exists(p) else None,'pass':got==expect}
  if got!=expect:errors.append({'artifact':key,'error':'missing or sha256 mismatch','expected':expect,'actual':got})
 rankings={}
 try:
  qrels=load_qrels(os.path.join(root,FILES['hotpotqa_dev_qrels'][0]))
  for key in ('dense_cohere_embed_english_v3_dev_top100','alpha075_depth1000_graph_off_final_top100','alpha075_depth1000_graph_on_final_top100'):
   rankings[key]=load_ranking(os.path.join(root,FILES[key][0]),expected_qids=qrels.keys(),expect_k=100)
 except HarnessInputError as e:
  errors.append({'error':'final ranking validation failed','details':e.errors[:20]})
 except Exception as e:
  errors.append({'error':'final ranking validation exception','details':str(e)})
 control={'queries':0,'rows':0,'rank_count_distribution':{},'first100_matches_hybrid':False}
 try:
  hybrid=rankings.get('alpha075_depth1000_graph_off_final_top100') or {}
  per={};bad=[]
  with open(os.path.join(root,FILES['alpha075_depth1000_true_control_pool'][0]),encoding='utf8') as f:
   for ln,line in enumerate(f,1):
    r=json.loads(line);q=str(r.get('query_id'));rank=int(r.get('control_rank'));d=str(r.get('doc_id'));s=float(r.get('fused_score'))
    row=(d,s)
    per.setdefault(q,[]).append((rank,row))
    control['rows']+=1
  mismatch=[]
  for q,rows in per.items():
   rows.sort()
   ranks=[x[0] for x in rows]
   if ranks!=list(range(1,len(rows)+1)):bad.append({'query_id':q,'error':'noncontiguous control_rank'})
   control['rank_count_distribution'][str(len(rows))]=control['rank_count_distribution'].get(str(len(rows)),0)+1
   if hybrid:
    h100=[(d,float(s)) for _,d,s in hybrid.get(q,[])[:100]]
    c100=[x[1] for x in rows[:100]]
    if h100!=c100:mismatch.append(q)
  control['queries']=len(per);control['noncontiguous_examples']=bad[:5];control['first100_mismatch_count']=len(mismatch);control['first100_mismatch_examples']=mismatch[:5]
  control['first100_matches_hybrid']=not mismatch and len(per)==5447 and control['rank_count_distribution']=={'1000':5447}
  if not control['first100_matches_hybrid']:errors.append({'error':'control pool shape or first-100 identity mismatch','control':control})
 except Exception as e:
  errors.append({'error':'control pool validation exception','details':str(e)})
 out={'schema_version':'hotpotqa-frozen-rankings-validation-v1','root':root,'files':files,'final_ranking_shape':'three final top100 rankings validated 5447x100 against dev qrels custody','control_pool':control,'policy':{'test_accessed':False,'qrels_used_for_generation':False,'measurements_regenerated':False,'new_arms_created':False},'errors':errors,'pass':not errors}
 text=json.dumps(out,indent=1,sort_keys=True)+'\n'
 if a.out:
  os.makedirs(os.path.dirname(os.path.abspath(a.out)),exist_ok=True)
  open(a.out,'w').write(text)
 print(text)
 sys.exit(0 if not errors else 2)
if __name__=='__main__':main()
