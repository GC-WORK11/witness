#!/usr/bin/env python3
"""Fail-closed MuSiQue/TreeHop input and row-id validation; no ranking or scoring."""
import argparse,json,time
from pathlib import Path
from musique_common import load_and_validate

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--input-dir',required=True);ap.add_argument('--official-jsonl',required=True);ap.add_argument('--out',required=True);ap.add_argument('--queries-out');a=ap.parse_args()
 t=time.time();data=load_and_validate(a.input_dir,a.official_jsonl)
 r=dict(data['receipt']);r['schema_version']='musique-treehop-input-validation-v1';r['seconds']=time.time()-t;r['ranking_executed']=False;r['test_access']='none'
 Path(a.out).parent.mkdir(parents=True,exist_ok=True);Path(a.out).write_text(json.dumps(r,indent=2,sort_keys=True)+'\n')
 if a.queries_out:
  qrows=[{'query_id':q['id'],'question':q['question']} for q in data['official']]
  with open(a.queries_out,'w',encoding='utf8') as f:
   for x in qrows:f.write(json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True)+'\n')
 print(json.dumps({'valid':r['valid'],'ctx_rows':r['ctx_rows'],'ctx_passage_identity_exact':r['ctx_passage_identity_exact'],'support_refs':r['support_refs'],'title_unique_support_refs':r['title_unique_support_refs'],'ambiguous_title_support_refs':r['ambiguous_title_support_refs']},sort_keys=True))
if __name__=='__main__':main()
