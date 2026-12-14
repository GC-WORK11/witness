#!/usr/bin/env python3
"""Official-style pytrec_eval scoring cross-check for validated HotpotQA rankings.

The shared validator first proves that serialized ranks are the authoritative order:
exactly k contiguous rows per query, unique docs, finite nonincreasing scores, and
lexical doc-ID ordering inside exact ties. Because pytrec_eval sorts only by score
and exact ties are not portable across implementations, this wrapper passes
synthetic rank-derived scores (k-rank+1) so pytrec_eval deterministically executes
the validated ranking order. It is a metric cross-check, not a reinterpretation of
the original score magnitudes.
"""
import argparse,json,sys
from validate_inputs import load_qrels,load_ranking,HarnessInputError

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--qrels',required=True);ap.add_argument('--ranking',required=True);ap.add_argument('--out');ap.add_argument('--expect-k',type=int,default=100);a=ap.parse_args()
 try:
  qrels=load_qrels(a.qrels);rows=load_ranking(a.ranking,expected_qids=qrels.keys(),expect_k=a.expect_k)
 except HarnessInputError as e:
  print(json.dumps({'fatal':'invalid_pytrec_input','errors':e.errors[:20],'error_count':len(e.errors)},sort_keys=True),file=sys.stderr);raise SystemExit(2)
 try:import pytrec_eval
 except ImportError:raise SystemExit('install pytrec-eval-terrier for this cross-check')
 run={}
 for q,rs in rows.items():
  k=len(rs);run[q]={d:float(k-rank+1) for rank,d,s in rs}
 measured=pytrec_eval.RelevanceEvaluator(qrels,{'ndcg_cut.2,10,100','recall.2,10,100'}).evaluate(run)
 if set(measured)!=set(qrels):
  missing=sorted(set(qrels)-set(measured))[:20];extra=sorted(set(measured)-set(qrels))[:20]
  print(json.dumps({'fatal':'pytrec_query_universe_mismatch','missing_first20':missing,'extra_first20':extra},sort_keys=True),file=sys.stderr);raise SystemExit(2)
 keys=sorted(next(iter(measured.values())).keys()) if measured else []
 res={'schema_version':'ic006-hotpotqa-pytrec-score-v2','queries':len(measured),'means':{k:sum(v[k] for v in measured.values())/len(measured) for k in keys},'rank_execution':'synthetic rank-derived scores after shared validation; exact ties use lexical doc-ID order from the input artifact','input_validation':'passed'}
 txt=json.dumps(res,indent=2,sort_keys=True)+'\n'
 if a.out:open(a.out,'w').write(txt)
 print(txt,end='')
if __name__=='__main__':main()
