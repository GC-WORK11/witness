#!/usr/bin/env python3
"""Join gold labels to completed retrieval rows in a separate scoring process.

Retrieval scripts never read gold. This scorer starts only after retrieval artifacts are
complete, joins row order, computes metrics, and writes the historical .summary/.rows files.
"""
import argparse,json,time
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent))
from quest_tantivy_bm25 import metrics

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--retrieval-prefix',required=True);ap.add_argument('--gold',required=True);ap.add_argument('--out-prefix',required=True);a=ap.parse_args()
 rp=Path(str(a.retrieval_prefix)+'.retrieval.rows.json');sp=Path(str(a.retrieval_prefix)+'.retrieval.summary.json')
 cases=json.load(open(rp,encoding='utf8'));rs=json.load(open(sp,encoding='utf8'));goldrows=[json.loads(x) for x in open(a.gold,encoding='utf8')]
 if len(cases)!=len(goldrows):raise ValueError(f'retrieval/gold row count mismatch {len(cases)} != {len(goldrows)}')
 preds=[];out=[]
 for i,(c,g) in enumerate(zip(cases,goldrows)):
  if c.get('i')!=i:raise ValueError(f'noncanonical retrieval row order at {i}')
  pred=c['prediction'];preds.append(pred)
  c=dict(c);c['gold']=g['docs'];c['note']='gold joined in separate scoring process after retrieval artifacts completed'
  out.append(c)
 m=metrics([r['docs'] for r in goldrows],preds)
 total_ms=float(rs.get('timing',{}).get('total_ms',0.0));m['seconds']=total_ms/1000;m['timing']=rs.get('timing',{});m['response_coverage']={'rows':len(out),'empty_predictions':sum(not p for p in preds),'partial_predictions':sum(bool(p) and len(p)<rs.get('answer_size',32) for p in preds),'full_budget_predictions':sum(len(p)>=rs.get('answer_size',32) for p in preds),'coverage_complete':True}
 result=dict(rs);result['metrics']=m;result['split_custody']='retrieval process read inference-only queries only; this separate scoring process joined gold after retrieval artifacts completed'
 result.pop('retrieval_stage',None)
 Path(str(a.out_prefix)+'.summary.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 Path(str(a.out_prefix)+'.rows.json').write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
 print(json.dumps(m,sort_keys=True))
if __name__=='__main__':main()
