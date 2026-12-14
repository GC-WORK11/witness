#!/usr/bin/env python3
"""IC-003 direct QUEST BM25 retrieval. This process reads inference-only queries only.

Gold is intentionally not an argument and is joined by join_gold_retrieval.py in a
separate scoring process after retrieval artifacts are complete.
"""
import argparse,json,time
from pathlib import Path
import tantivy
import sys
sys.path.insert(0,str(Path(__file__).parent))
from quest_tantivy_bm25 import terms

def run(index_dir,queries_path,out_prefix,limit=128,answer_size=32,mode='stop',title_boost=0.0):
 idx=tantivy.Index.open(index_dir); searcher=idx.searcher(); qs=[json.loads(x)['query'] for x in open(queries_path,encoding='utf8')]
 cases=[];t=time.time();parse_ms=0.0
 for i,q in enumerate(qs):
  ps=time.time();ts=terms(q,stop=(mode=='stop'))
  if not ts:ts=terms(q,False)
  qq,errors=idx.parse_query_lenient(' '.join(ts),['title','text'],field_boosts={'title':title_boost,'text':1.0});parse_ms+=(time.time()-ps)*1000
  res=searcher.search(qq,limit=limit,count=False);hits=[];seen=set()
  for score,addr in res.hits:
   doc=searcher.doc(addr).to_dict();title=doc['title'][0];row_id=doc['row_id'][0]
   if title in seen:continue
   seen.add(title);hits.append({'title':title,'row_id':row_id,'score':score})
  pred=[h['title'] for h in hits[:answer_size]]
  cases.append({'i':i,'query':q,'prediction':pred,'top_hits':hits,'parse_errors':errors,'note':'inference-order retrieval; no gold in this process'})
 total_ms=(time.time()-t)*1000
 result={'schema_version':'ic-003-control-probe','input':queries_path,'rows':len(qs),'candidate_limit':limit,'answer_size':answer_size,'control_label':'direct lexical BM25 control; no reader/dense/reranker/graph/gold in retrieval process','split_custody':'retrieval process reads inference-only queries only; gold belongs to a separate scoring process','title_boost':title_boost,'preprocess':mode,'retrieval_stage':'complete','timing':{'parse_ms':parse_ms,'total_ms':total_ms,'retrieval_ms':max(0.0,total_ms-parse_ms)}}
 Path(str(out_prefix)+'.retrieval.summary.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 Path(str(out_prefix)+'.retrieval.rows.json').write_text(json.dumps(cases,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'rows':len(qs),'retrieval_complete':True},sort_keys=True))

def main():
 ap=argparse.ArgumentParser();ap.add_argument('index_dir');ap.add_argument('queries');ap.add_argument('out_prefix');ap.add_argument('--limit',type=int,default=128);ap.add_argument('--answer-size',type=int,default=32);ap.add_argument('--mode',choices=['raw','stop'],default='stop');ap.add_argument('--title-boost',type=float,default=0.0);a=ap.parse_args();run(a.index_dir,a.queries,a.out_prefix,a.limit,a.answer_size,a.mode,a.title_boost)
if __name__=='__main__':main()
