#!/usr/bin/env python3
"""Vectorized faithful reproduction of witness-dev-scored2 semantics on authoritative iter-6 facets.

This is a witness-scored proxy arm, neither strict SQL nor graph traversal. It consumes the
frozen query-only executable plans and the duplicate-quarantined official key-only facets.
Thresholds are tuned on quarantined train only, then frozen for validation.
"""
import argparse,hashlib,json,re,time,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).parent))
from sql_over_facets_d012bd3 import sha

KEYW={'type':1.0,'year':1.0,'decade':1.0,'nat':1.0,'geo':1.0,'lang':1.0,'country':1.0,'family':1.0,'taxon':1.0,'setting':1.0,'period':1.0,'extinct':1.0,'fossil':1.0,'prehistoric':1.0,'described-year':1.0,'desc':0.7,'topic':0.7,'desc-phrase':0.9}

def load_rows(path):
 return [json.loads(x) for x in open(path,encoding='utf8')]
def build_store(facets_path,dup_path,allow_duplicate_titles=False):
 dup=set(int(x[0]) for x in json.load(open(dup_path)))
 docs=[];keyrows={};fv=[]
 for line in open(facets_path,encoding='utf8'):
  r=json.loads(line)
  if int(r['idx']) in dup:continue
  pos=len(docs);docs.append({'idx':int(r['idx']),'title':r['title'],'facets':sorted(set(r['facets']))})
  text=' '.join(set(r['facets']));fv.append(text)
  for k in set(r['facets']):keyrows.setdefault(k,[]).append(pos)
 titles=[d['title'] for d in docs]
 if not allow_duplicate_titles and len(titles)!=len(set(titles)):raise ValueError('duplicate titles remain after duplicate-row quarantine')
 keydocs={k:np.array(v,dtype=np.int32) for k,v in keyrows.items()}
 return docs,keydocs,fv
def compile_residuals(plans_list):
 terms=sorted(set(x for plans in plans_list for p in plans for c in p['plan']['positive']+p['plan']['negative'] for x in c['residual']))
 return terms,terms
def build_aho(terms):
 goto=[{}];fail=[0];out=[set()]
 for term in terms:
  state=0
  for ch in term:
   if ch not in goto[state]:
    goto[state][ch]=len(goto);goto.append({});fail.append(0);out.append(set())
   state=goto[state][ch]
  out[state].add(term)
 from collections import deque
 q=deque()
 for ch,nxt in goto[0].items():q.append(nxt)
 while q:
  r=q.popleft()
  for ch,nxt in goto[r].items():
   q.append(nxt);state=fail[r]
   while state and ch not in goto[state]:state=fail[state]
   fail[nxt]=goto[state].get(ch,0)
   out[nxt].update(out[fail[nxt]])
 return goto,fail,out
def residual_docs(fv,terms,_unused):
 res={x:[] for x in terms}
 if not terms:return {k:np.array(v,dtype=np.int32) for k,v in res.items()}
 goto,fail,out=build_aho(terms)
 for i,text in enumerate(fv):
  state=0
  for ch in text:
   while state and ch not in goto[state]:state=fail[state]
   state=goto[state].get(ch,0)
   for hit in out[state]:res[hit].append(i)
 return {k:np.array(sorted(set(v)),dtype=np.int32) for k,v in res.items()}
def weighted_hits(clause,keydocs,resdocs,n):
 hits=np.zeros(n,dtype=np.float64);total=0.0
 nats=sorted(k for k in clause['keys'] if k.startswith('nat:'))
 for k in clause['keys']:
  w=KEYW.get(k.split(':',1)[0],0.7);total+=w
  exact=keydocs.get(k)
  if exact is not None and len(exact):hits[exact]+=w
  if k.startswith('nat:'):
   natm=keydocs.get('natm:'+k[4:])
   if natm is not None and len(natm):
    exactset=set(int(x) for x in exact) if exact is not None else set()
    fallback=np.array([x for x in natm if int(x) not in exactset],dtype=np.int32)
    if len(fallback):hits[fallback]+=w*(0.5 if nats.index(k)==0 else 1.0)
 for word in clause['residual']:
  total+=0.5
  arr=resdocs.get(word)
  if arr is not None and len(arr):hits[arr]+=0.5
 return hits/total if total else np.zeros(n,dtype=np.float64)
def score_plan(plan,keydocs,resdocs,n):
 groups=plan.get('positive_groups') or [[c] for c in plan['positive']]
 best=np.zeros(n,dtype=np.float64)
 for g in groups:
  sats=[weighted_hits(c,keydocs,resdocs,n) for c in g]
  if sats:
   gm=sats[0]
   for x in sats[1:]:gm=np.minimum(gm,x)
   best=np.maximum(best,gm)
 neg=np.zeros(n,dtype=np.float64)
 for c in plan.get('negative',[]):neg=np.maximum(neg,weighted_hits(c,keydocs,resdocs,n))
 return best-0.5*neg
def metrics(gold,pred):
 ps=set(pred);gs=set(gold);tp=len(ps&gs);p=tp/len(ps) if ps else 0.0;r=tp/len(gs) if gs else 0.0;f=2*p*r/(p+r) if tp else 0.0
 return p,r,f,tp,len(ps)
def eval_scores_at(scores,positions_by_title,gold,threshold):
 idx=np.flatnonzero(scores>=threshold);pred=[positions_by_title[int(x)] for x in idx]
 return metrics(gold,pred)+(pred,)
def count_metrics_at_sorted(scores,sorted_scores,gold_positions,threshold,gold_total=None):
 pred_count=int(len(scores)-np.searchsorted(sorted_scores,threshold,side='left'))
 gs=np.array(sorted(scores[int(x)] for x in gold_positions),dtype=np.float64)
 tp=int(len(gs)-np.searchsorted(gs,threshold,side='left')) if len(gs) else 0
 den=len(gold_positions) if gold_total is None else gold_total
 p=tp/pred_count if pred_count else 0.0;r=tp/den if den else 0.0;f=2*p*r/(p+r) if tp else 0.0
 return p,r,f,tp,pred_count

def main():
 ap=argparse.ArgumentParser();ap.add_argument('facets');ap.add_argument('duplicates');ap.add_argument('train_plans');ap.add_argument('train_gold');ap.add_argument('val_plans');ap.add_argument('val_gold');ap.add_argument('out_prefix');a=ap.parse_args()
 t0=time.time();docs,keydocs,fv=build_store(a.facets,a.duplicates);n=len(docs);titles=[d['title'] for d in docs];title_to_pos={t:i for i,t in enumerate(titles)}
 trainp=load_rows(a.train_plans);traing=load_rows(a.train_gold);valp=load_rows(a.val_plans);valg=load_rows(a.val_gold)
 terms,pat=compile_residuals([trainp,valp]);resdocs=residual_docs(fv,terms,pat)
 print(json.dumps({'stage':'loaded','docs':n,'unique_keys':len(keydocs),'unique_residuals':len(terms),'seconds':time.time()-t0}),flush=True)
 grid=[x/100 for x in range(10,101,5)]
 tune=[]
 for qi,(p,g) in enumerate(zip(trainp,traing)):
  if p['query']!=g['query']:raise ValueError('train query mismatch')
  sc=score_plan(p['plan'],keydocs,resdocs,n);ss=np.sort(sc);goldpos=[title_to_pos[x] for x in g['docs'] if x in title_to_pos]
  row={'i':qi,'query':p['query'],'thresholds':{}}
  for th in grid:
   p0,r0,f0,tp0,pc0=count_metrics_at_sorted(sc,ss,goldpos,th,len(set(g['docs'])));row['thresholds'][str(th)]={'f1':f0,'precision':p0,'recall':r0,'predicted_count':pc0}
  tune.append(row)
  if (qi+1)%200==0:print(json.dumps({'stage':'train_scored','rows':qi+1,'seconds':time.time()-t0}),flush=True)
 means=[]
 for th in grid:means.append((sum(r['thresholds'][str(th)]['f1'] for r in tune)/len(tune),th))
 bestf,bestth=max(means)
 print(json.dumps({'stage':'threshold_selected','threshold':bestth,'train_f1':bestf,'seconds':time.time()-t0}),flush=True)
 train_rows=[]
 for qi,(p,g) in enumerate(zip(trainp,traing)):
  z=tune[qi]['thresholds'][str(bestth)]
  train_rows.append({'i':qi,'query':p['query'],'plan_id':p['plan_id'],'f1':z['f1'],'precision':z['precision'],'recall':z['recall'],'predicted_count':z['predicted_count'],'gold_count':len(g['docs'])})
 Path(str(a.out_prefix)+'.train.rows.json').write_text(json.dumps(train_rows,indent=2,sort_keys=True)+'\n')
 rows=[];exact=0
 with open(str(a.out_prefix)+'.pred.jsonl','w',encoding='utf8') as pf:
  for qi,(p,g) in enumerate(zip(valp,valg)):
   if p['query']!=g['query']:raise ValueError('validation query mismatch')
   sc=score_plan(p['plan'],keydocs,resdocs,n);m=eval_scores_at(sc,titles,g['docs'],bestth);pred=m[5]
   rows.append({'i':qi,'query':p['query'],'plan_id':p['plan_id'],'prediction':pred,'f1':m[2],'precision':m[0],'recall':m[1],'tp':m[3],'predicted_count':m[4],'gold_count':len(g['docs'])})
   exact+=set(pred)==set(g['docs']);pf.write(json.dumps({'query':p['query'],'docs':pred,'metadata':{}},ensure_ascii=False,sort_keys=True)+'\n')
 Path(str(a.out_prefix)+'.rows.json').write_text(json.dumps(rows,indent=2,sort_keys=True)+'\n')
 tuning={str(th):sum(r['thresholds'][str(th)]['f1'] for r in tune)/len(tune) for th in grid}
 summ={'schema_version':'ic006-witness-scored-iter6-v1','arm':'witness-scored proxy; neither strict SQL nor traversal','semantics_source':'vendor/witness-d012bd3/scripts/dev_eval_scored2.py faithfully vectorized','input_hashes':{'facets_sha256':sha(a.facets),'duplicates_sha256':sha(a.duplicates),'train_plans_sha256':sha(a.train_plans),'validation_plans_sha256':sha(a.val_plans)},'duplicate_row_quarantine':True,'query_overlap_quarantine':'train-quarantined split','documents':n,'unique_keys':len(keydocs),'unique_residuals':len(terms),'threshold_grid':grid,'train_tuning_mean_f1':tuning,'selected_threshold':bestth,'train_selected_mean_f1':bestf,'validation':{'rows':len(rows),'f1':sum(r['f1'] for r in rows)/len(rows),'precision':sum(r['precision'] for r in rows)/len(rows),'recall':sum(r['recall'] for r in rows)/len(rows),'exact_set_accuracy':exact/len(rows),'empty_predictions':sum(r['predicted_count']==0 for r in rows),'mean_predicted_count':sum(r['predicted_count'] for r in rows)/len(rows),'max_predicted_count':max(r['predicted_count'] for r in rows)},'seconds':time.time()-t0,'output_rows_sha256':sha(str(a.out_prefix)+'.rows.json'),'train_rows_sha256':sha(str(a.out_prefix)+'.train.rows.json'),'predictions_sha256':sha(str(a.out_prefix)+'.pred.jsonl')}
 Path(str(a.out_prefix)+'.summary.json').write_text(json.dumps(summ,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'stage':'done','threshold':bestth,'train_f1':bestf,'validation':summ['validation'],'seconds':summ['seconds']},sort_keys=True))
if __name__=='__main__':main()
