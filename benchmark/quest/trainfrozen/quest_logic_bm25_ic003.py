#!/usr/bin/env python3
"""IC-003 logic-aware lexical BM25 retrieval using inference-only queries only.

Gold is intentionally not an argument and is joined by join_gold_retrieval.py in a
separate scoring process after retrieval artifacts are complete.
"""
import argparse,hashlib,json,time
from pathlib import Path
import tantivy
import sys
sys.path.insert(0,str(Path(__file__).parent))
from quest_logic_bm25 import parse_query,retrieve_atom,combine

def sha(p):return hashlib.sha256(open(p,'rb').read()).hexdigest()
def load_shared_plans(path):return [json.loads(x) for x in open(path,encoding='utf8')]

def run(index_dir,queries_path,out_prefix,limit=512,answer_size=32,mode='stop',combine_method='sum',title_boost=0.0,shared_plans_path=None):
 idx=tantivy.Index.open(index_dir);searcher=idx.searcher();qs=[json.loads(x)['query'] for x in open(queries_path,encoding='utf8')];shared_plans=load_shared_plans(shared_plans_path) if shared_plans_path else None
 if shared_plans is not None and len(shared_plans)!=len(qs):raise ValueError('shared-plan/query row count mismatch')
 cases=[];t=time.time();parse_ms=0.0
 for i,q in enumerate(qs):
  ps=time.time()
  if shared_plans is not None:
   pr=shared_plans[i]
   if pr.get('query')!=q:raise ValueError(f'shared-plan/query mismatch at row {i}')
   st=pr['plan'];plan_id=pr.get('plan_id')
  else:
   st=parse_query(q);plan_id=None
  parse_ms+=(time.time()-ps)*1000
  atoms=[];parse_errors=[]
  if st['op']=='atom':atomtexts=[st['text']];op='atom'
  else:atomtexts=[c['text'] for c in st['clauses']];op=st['op']
  for atom in atomtexts:
   hits,errs=retrieve_atom(idx,searcher,atom,limit,mode,title_boost);atoms.append(hits);parse_errors.extend(errs)
  if op=='atom':combined=[{'title':h['title'],'combined_score':h['score'],'coverage':1} for h in atoms[0]]
  else:combined=combine(atoms,op,combine_method)
  excluded=[]
  for ex in st.get('exclude',[]):
   hits,errs=retrieve_atom(idx,searcher,ex,limit,mode,title_boost);excluded.append({h['title'] for h in hits});parse_errors.extend(errs)
  if excluded:
   bad=set().union(*excluded);combined=[x for x in combined if x['title'] not in bad]
  pred=[x['title'] for x in combined[:answer_size]]
  cases.append({'i':i,'query':q,'plan_id':plan_id,'parse':st,'atom_count':len(atomtexts),'prediction':pred,'top_combined':combined[:limit],'parse_errors':parse_errors,'note':'inference-order retrieval; no gold in this process'})
 total_ms=(time.time()-t)*1000
 result={'schema_version':'ic-006-control-probe' if shared_plans_path else 'ic-003-control-probe','input':queries_path,'rows':len(qs),'candidate_limit_per_atom':limit,'answer_size':answer_size,'control_label':'explicit-syntax logic-aware lexical BM25 control; no metadata/gold at inference','split_custody':'retrieval process reads inference-only queries only; gold belongs to a separate scoring process','shared_plans':({'path':shared_plans_path,'sha256':sha(shared_plans_path),'required_identical_plan_input':True} if shared_plans_path else {'required_identical_plan_input':False,'warning':'legacy fallback parsed queries locally; controlled traversal comparisons must pass --shared-plans'}),'title_boost':title_boost,'preprocess':mode,'combine_method':combine_method,'retrieval_stage':'complete','timing':{'parse_ms':parse_ms,'total_ms':total_ms,'retrieval_ms':max(0.0,total_ms-parse_ms)}}
 Path(str(out_prefix)+'.retrieval.summary.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 Path(str(out_prefix)+'.retrieval.rows.json').write_text(json.dumps(cases,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'rows':len(qs),'retrieval_complete':True},sort_keys=True))

def main():
 ap=argparse.ArgumentParser();ap.add_argument('index_dir');ap.add_argument('queries');ap.add_argument('out_prefix');ap.add_argument('--limit',type=int,default=512);ap.add_argument('--answer-size',type=int,default=32);ap.add_argument('--mode',choices=['raw','stop'],default='stop');ap.add_argument('--combine',choices=['sum','rrf'],default='sum');ap.add_argument('--title-boost',type=float,default=0.0);ap.add_argument('--shared-plans',help='canonical shared plan JSONL; required for controlled traversal-comparison arms');a=ap.parse_args();run(a.index_dir,a.queries,a.out_prefix,a.limit,a.answer_size,a.mode,a.combine,a.title_boost,a.shared_plans)
if __name__=='__main__':main()
