#!/usr/bin/env python3
"""Fail-closed verification for exact alpha=.75 depth-1000 reproduction outputs."""
import argparse,hashlib,json,sys,os

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

PINS={
 'dense1000':'0f8c0a8bdc78fe74780d8fdc3cabdcc13b70d24d04a366f52e9e3d645d0d97c2',
 'bm25_1000':'7289a8eaf252fc2991593a1b6e450b364c72d940bd24a1a7e2872c48f99e7c9c',
 'dense_off':'7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0',
 'dense_graph':'df6307ecedefedcc6914f8ed7ffc2437e883b37492807bfa1261f74e6f9bb07c',
 'graph_off':'ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524',
 'graph_on':'7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36',
 'fullfusion1000':'2ee823904c29a13b5fdc9b421870d9a9e63c0b808053f2dd7860523dc07f1f86',
 'control_pool':'eb2cd322fd37098497e46851b69cfc6dbbd92a1b97877e502f8e44062f8b1d54',
 'deepcontrol':'407b324f1caa9816a2f7c4327789fb21704ccc4db915a45811ce833821ff79f8',
}
METRIC_PINS={'graph_off_ndcg10_percent':75.07458921228172,'graph_on_ndcg10_percent':75.78390034416695}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--outdir',required=True);ap.add_argument('--metrics');ap.add_argument('--skip-generation-hashes',action='store_true');a=ap.parse_args()
 rows=[];errors=[]
 def one(name,path,pin):
  if not os.path.exists(path):errors.append({'check':name,'error':'missing','path':path});return
  got=shafile(path);ok=got==pin;rows.append({'check':name,'path':path,'sha256':got,'expected':pin,'pass':ok})
  if not ok:errors.append({'check':name,'error':'sha256 mismatch','expected':pin,'actual':got})
 if not a.skip_generation_hashes:
  one('dense_depth1000_rows',os.path.join(a.outdir,'dense-dev-top1000.topk.jsonl'),PINS['dense1000'])
  one('bm25_depth1000_rows',os.path.join(a.outdir,'bm25-dev-top1000.topk.jsonl'),PINS['bm25_1000'])
 one('dense_graph_off_exactcopy',os.path.join(a.outdir,'intervention/run-rankings-densecohereembedenglishv3top100_baseline_copy.jsonl'),PINS['dense_off'])
 one('dense_graph_on_rankconsistent',os.path.join(a.outdir,'intervention/run-rankings-densecohereembedenglishv3top100_independent_graph.rankconsistent.jsonl'),PINS['dense_graph'])
 one('alpha075_graph_off_exactcopy',os.path.join(a.outdir,'intervention/run-rankings-alpha075d1k_baseline_copy.jsonl'),PINS['graph_off'])
 one('alpha075_graph_on_rankconsistent',os.path.join(a.outdir,'intervention/run-rankings-alpha075d1k_independent_graph.rankconsistent.jsonl'),PINS['graph_on'])
 if not a.skip_generation_hashes:
  one('alpha075_true_depth1000_fusion',os.path.join(a.outdir,'normsum-alpha075-d1000-top1000.topk.jsonl'),PINS['fullfusion1000'])
  one('alpha075_true_depth1000_control_pool',os.path.join(a.outdir,'alpha075-d1000-control-pool.jsonl'),PINS['control_pool'])
  one('alpha075_same_depth_deepcontrol',os.path.join(a.outdir,'intervention/control-rankings-alpha075d1k_deepcontrol.rankconsistent.jsonl'),PINS['deepcontrol'])
 if a.metrics:
  m=json.load(open(a.metrics));arms={x['label']:x for x in m.get('arms',[])}
  for label,key in [('alpha075d1k_graph_off_exactcopy','graph_off_ndcg10_percent'),('alpha075d1k_graph_on','graph_on_ndcg10_percent')]:
   got=(arms.get(label,{}).get('metrics_percent') or {}).get('ndcg10');want=METRIC_PINS[key];ok=got==want
   rows.append({'check':key,'actual':got,'expected':want,'pass':ok})
   if not ok:errors.append({'check':key,'error':'metric mismatch','expected':want,'actual':got})
  expected_wlt={
   'alpha075d1k_graph_on__minus__densecohereembedenglishv3top100_graph_off_exactcopy':{'wins':546,'losses':69,'ties':4832,'net_wins':477,'arm_a_total':3196,'arm_b_total':2719},
   'alpha075d1k_graph_on__minus__alpha075d1k_graph_off_exactcopy':{'wins':224,'losses':20,'ties':5203,'net_wins':204,'arm_a_total':3196,'arm_b_total':2992},
   'densecohereembedenglishv3top100_graph_on__minus__densecohereembedenglishv3top100_graph_off_exactcopy':{'wins':289,'losses':30,'ties':5128,'net_wins':259,'arm_a_total':2978,'arm_b_total':2719},
  }
  for pair,want in expected_wlt.items():
   got=((m.get('paired_outcome_counts') or {}).get(pair) or {}).get('both_at10')
   norm={k:int(round(got.get(k,-999999))) for k in want} if isinstance(got,dict) else {}
   ok=norm==want;rows.append({'check':'both_at10_wlt:'+pair,'actual':got,'expected':want,'pass':ok})
   if not ok:errors.append({'check':'both_at10_wlt:'+pair,'error':'paired BOTH@10 count mismatch','expected':want,'actual':got})
 out={'schema_version':'hotpotqa-alpha075d1k-output-verification-v1','checks':rows,'error_count':len(errors),'errors':errors,'pass':not errors}
 print(json.dumps(out,indent=2,sort_keys=True))
 sys.exit(0 if not errors else 2)
if __name__=='__main__':main()
