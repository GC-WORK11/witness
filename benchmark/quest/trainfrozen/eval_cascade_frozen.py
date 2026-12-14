#!/usr/bin/env python3
"""Frozen iter-9 witness-cascade evaluator for any authorized split.

Configuration is fixed: weighted witness threshold 0.9, score-ordered cap 29, then exact
fixed-k13 hybrid fallback when no witness document passes. No tuning is performed here.
"""
import argparse,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import witness_scored_iter6 as ws
from witness_scored_iter6_topk import top_order

def load(p):return [json.loads(x) for x in open(p,encoding='utf8')]
def main():
 ap=argparse.ArgumentParser();ap.add_argument('facets');ap.add_argument('duplicates');ap.add_argument('plans');ap.add_argument('goldsplit');ap.add_argument('hybrid_control_rows');ap.add_argument('out_prefix');a=ap.parse_args();t=time.time()
 docs,keydocs,fv=ws.build_store(a.facets,a.duplicates);n=len(docs);titles=[d['title'] for d in docs];plans=load(a.plans);gold=load(a.goldsplit);ctrl=json.load(open(a.hybrid_control_rows))
 if not (len(plans)==len(gold)==len(ctrl)):raise ValueError('row count mismatch')
 terms,pat=ws.compile_residuals([plans]);resdocs=ws.residual_docs(fv,terms,pat);rows=[]
 with open(str(a.out_prefix)+'.pred.jsonl','w',encoding='utf8') as pf:
  for i,(p,g,c) in enumerate(zip(plans,gold,ctrl)):
   if p['query']!=g['query'] or c['query']!=g['query']:raise ValueError(f'query mismatch row {i}')
   sc=ws.score_plan(p['plan'],keydocs,resdocs,n);order=top_order(sc,32);above=[int(x) for x in order[:29] if float(sc[int(x)])>=0.9]
   # top_order only returns 32 rows; because cap is 29, filtering it is exact for cap29.
   fallback=not above;pred=c['prediction'] if fallback else [titles[x] for x in above]
   gs=set(g['docs']);ps=set(pred);tp=len(gs&ps);pr=tp/len(ps) if ps else 0;rc=tp/len(gs) if gs else 0;f=2*pr*rc/(pr+rc) if tp else 0
   rows.append({'i':i,'query':p['query'],'plan_id':p['plan_id'],'prediction':pred,'f1':f,'precision':pr,'recall':rc,'tp':tp,'predicted_count':len(pred),'witness_count':len(above),'fallback_used':fallback,'gold_count':len(g['docs'])})
   pf.write(json.dumps({'query':p['query'],'docs':pred,'metadata':{}},ensure_ascii=False,sort_keys=True)+'\n')
 Path(str(a.out_prefix)+'.rows.json').write_text(json.dumps(rows,indent=2,sort_keys=True)+'\n')
 summary={'schema_version':'ic006-iter9-frozen-cascade-eval-v1','frozen_config':{'threshold':0.9,'cap':29,'fallback':'input hybrid control rows exactly as supplied'},'rows':len(rows),'f1':sum(r['f1'] for r in rows)/len(rows),'precision':sum(r['precision'] for r in rows)/len(rows),'recall':sum(r['recall'] for r in rows)/len(rows),'fallback_rows':sum(r['fallback_used'] for r in rows),'seconds':time.time()-t}
 Path(str(a.out_prefix)+'.summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n');print(json.dumps(summary,sort_keys=True))
if __name__=='__main__':main()
